// RLE's headless entrypoint; Kinex and Pi retain application and loop ownership.
import { createHash, randomUUID } from 'node:crypto';
import { appendFile, mkdir, readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const digest = value => createHash('sha256').update(JSON.stringify(value) ?? 'null').digest('hex');
const count = value => Number.isSafeInteger(value) && value >= 0 ? value : null;

// Observe the bytes delivered to Pi without storing prompts, images or credentials.
// Pi also uses the agent's stream function for compaction and branch summaries.
export function auditFetch(fetch, emit, request, attempts) {
  return async (...args) => {
    const attempt = { id: randomUUID(), terminal: false, rejected: false };
    attempts.push(attempt);
    const record = event => emit({ request_id: request, attempt_id: attempt.id, ...event });
    await record({ event: 'request.started', observation: 'http-fetch' });
    let response;
    try { response = await fetch(...args); }
    catch (error) {
      await record({ event: 'request.unresolved', reason: 'fetch_failed', error_type: error.name });
      throw error;
    }
    if (!response.ok) {
      // An HTTP rejection has no accepted streamed response. Server errors remain uncertain.
      attempt.rejected = response.status >= 400 && response.status < 500;
      await record({ event: attempt.rejected ? 'request.rejected' : 'request.unresolved',
        status: response.status });
      // Codex can discard the HTTP status when parsing an opaque error body.
      // Keep it in the error so Pi's existing bounded retry can recognize 5xx.
      if (response.status >= 500) {
        throw new Error(`HTTP ${response.status}: ${await response.text()}`);
      }
      return response;
    }
    if (!response.body) {
      await record({ event: 'request.unresolved', reason: 'missing_response_body' });
      return response;
    }
    const decoder = new TextDecoder();
    let buffer = '';
    const parse = async final => {
      if (final) buffer += '\n\n';
      let boundary;
      while ((boundary = /\r?\n\r?\n/.exec(buffer))) {
        const frame = buffer.slice(0, boundary.index);
        buffer = buffer.slice(boundary.index + boundary[0].length);
        const data = frame.split(/\r?\n/).filter(line => line.startsWith('data:'))
          .map(line => line.slice(5).trimStart()).join('\n');
        if (!data || data === '[DONE]') continue;
        const event = JSON.parse(data);
        const value = event.response;
        if (event.type === 'response.created' && value?.id) {
          await record({ event: 'response.created', response: { id: value.id } });
        }
        if (!['response.completed', 'response.done', 'response.incomplete', 'response.failed'].includes(event.type)) continue;
        await record({ event: event.type === 'response.done' ? 'response.completed' : event.type,
          usage_source: 'provider-raw', observation: 'http-sse', response: {
            id: value?.id ?? null, model: value?.model ?? null, status: value?.status ?? null,
            service_tier: value?.service_tier ?? null, usage: value?.usage ?? null } });
        attempt.terminal = Boolean(value?.id && count(value?.usage?.input_tokens) !== null
          && count(value?.usage?.output_tokens) !== null
          && count(value?.usage?.input_tokens_details?.cached_tokens) !== null
          && count(value?.usage?.input_tokens_details?.cache_write_tokens) !== null
          && count(value?.usage?.output_tokens_details?.reasoning_tokens) !== null);
      }
    };
    const body = response.body.pipeThrough(new TransformStream({
      async transform(chunk, controller) {
        buffer += decoder.decode(chunk, { stream: true });
        await parse(false);
        controller.enqueue(chunk);
      },
      async flush() { buffer += decoder.decode(); await parse(true); },
    }));
    return new Response(body, { status: response.status, statusText: response.statusText,
      headers: response.headers });
  };
}

// Send Pi's Anthropic Messages requests to Claude on Vertex AI. This wraps the process
// fetch, so compaction, cache warming and every other Pi call path are routed alike.
// Any other Anthropic API path fails rather than reaching Anthropic with the placeholder key.
export function vertexFetch(fetch, { project, region }, token) {
  const host = region === 'global' ? 'aiplatform.googleapis.com' : `${region}-aiplatform.googleapis.com`;
  const models = `https://${host}/v1/projects/${project}/locations/${region}/publishers/anthropic/models`;
  return async (input, init) => {
    const request = new Request(input, init);
    const url = new URL(request.url);
    if (url.origin !== 'https://api.anthropic.com') return fetch(input, init);
    const counting = url.pathname === '/v1/messages/count_tokens';
    if (!counting && url.pathname !== '/v1/messages') {
      throw new Error(`Anthropic API path unsupported on Vertex AI: ${url.pathname}`);
    }
    const { model, ...body } = JSON.parse(await request.text());
    const headers = new Headers(request.headers);
    headers.delete('x-api-key');
    headers.set('authorization', `Bearer ${await token()}`);
    const target = counting ? `${models}/count-tokens:rawPredict`
      : `${models}/${model}:${body.stream ? 'streamRawPredict' : 'rawPredict'}`;
    return fetch(target, { method: 'POST', headers, signal: request.signal,
      body: JSON.stringify(counting ? { model, ...body } : { anthropic_version: 'vertex-2023-10-16', ...body }) });
  };
}

// Gemini on Vertex AI where Pi 1.1.0's request does not match the model's API (gemini-4-argon): the model
// accepts only a discrete thinking level and rejects thinkingBudget, and its VALIDATED function-calling mode
// rejects some Kinex tool schemas (top-level oneOf), so tools are called in the default AUTO mode instead.
// Only Vertex AI generateContent requests for that model are touched.
export function geminiVertexFetch(fetch, model, { thinkingLevel, autoToolMode }) {
  const pattern = new RegExp(`/publishers/google/models/${model.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}:(stream)?[gG]enerateContent`);
  return async (input, init) => {
    const request = new Request(input, init);
    if (!pattern.test(new URL(request.url).pathname)) return fetch(input, init);
    const body = JSON.parse(await request.text());
    const thinking = body.generationConfig?.thinkingConfig;
    if (thinking && thinkingLevel) {
      delete thinking.thinkingBudget;
      thinking.thinkingLevel = thinkingLevel;
    }
    if (autoToolMode && body.toolConfig?.functionCallingConfig?.mode === 'VALIDATED') {
      delete body.toolConfig.functionCallingConfig.mode;
      if (!Object.keys(body.toolConfig.functionCallingConfig).length) delete body.toolConfig.functionCallingConfig;
      if (!Object.keys(body.toolConfig).length) delete body.toolConfig;
    }
    if (process.env.RLEBENCH_DEBUG_REQUESTS) {
      await appendFile(process.env.RLEBENCH_DEBUG_REQUESTS, JSON.stringify({ url: request.url, body }) + '\n');
    }
    return fetch(request.url, { method: request.method, headers: request.headers, signal: request.signal,
      body: JSON.stringify(body) });
  };
}

function usage(message) {
  const value = message.usage ?? {};
  const inputs = [value.input, value.cacheRead, value.cacheWrite].map(count);
  return {
    input_tokens: !inputs.includes(null) ? inputs.reduce((a, b) => a + b, 0) : null,
    output_tokens: count(value.output),
    input_tokens_details: { cached_tokens: count(value.cacheRead),
      cache_write_tokens: count(value.cacheWrite) },
    output_tokens_details: { reasoning_tokens: count(value.reasoning) },
  };
}

async function main() {
  const [runtime, configuration, promptFile] = process.argv.slice(2);
  if (!runtime || !configuration || !promptFile) throw new Error('Expected runtime, configuration and prompt file');
  const config = JSON.parse(await readFile(configuration, 'utf8'));
  if (config.transport != null && !['sse', 'auto'].includes(config.transport)) throw new Error('Invalid transport');
  if (config.strict_usage && config.transport !== 'sse') throw new Error('Strict usage requires SSE');
  const tier = config.service_tier;
  if (tier != null && !['default', 'priority'].includes(tier)) throw new Error('Invalid service tier');
  const pi = path.join(runtime, 'node_modules/@earendil-works/pi-coding-agent');
  const metadata = JSON.parse(await readFile(path.join(pi, 'package.json'), 'utf8'));
  const { runPrintMode } = await import(pathToFileURL(path.join(pi, metadata.exports['.'].import)));
  const { createApplication } = await import(pathToFileURL(path.join(runtime, 'dist/application.js')));
  const audit = process.env.RLEBENCH_PROVIDER_AUDIT;
  if (!audit) throw new Error('RLEBENCH_PROVIDER_AUDIT is required');
  await mkdir(path.dirname(audit), { recursive: true });
  await appendFile(audit, '', { mode: 0o600 });
  if (config.gemini_vertex_compat) {
    globalThis.fetch = geminiVertexFetch(globalThis.fetch, config.model.split('/').slice(1).join('/'), {
      thinkingLevel: config.gemini_vertex_compat.thinking_level,
      autoToolMode: config.gemini_vertex_compat.auto_tool_mode });
  }
  if (config.vertex && config.model.startsWith('anthropic/')) {
    // The runtime's own Google auth library reads GOOGLE_APPLICATION_CREDENTIALS and refreshes tokens.
    const { GoogleAuth } = createRequire(path.join(runtime, 'package.json'))('google-auth-library');
    const auth = new GoogleAuth({ scopes: ['https://www.googleapis.com/auth/cloud-platform'] });
    globalThis.fetch = vertexFetch(globalThis.fetch, config.vertex, async () => {
      const token = await auth.getAccessToken();
      if (!token) throw new Error('Vertex AI credentials produced no access token');
      return token;
    });
  }
  // Do not activate branch-specific benchmark instrumentation.
  delete process.env.KINEX_PROVIDER_AUDIT;
  const app = await createApplication({ cwd: process.cwd(), model: config.model,
    thinkingLevel: config.effort ?? undefined, mode: 'auto', enableRecording: false,
    report: text => console.log(text) });
  // Let Pi retry in the same session; avoid multiplying retries in the provider.
  app.host.services.settingsManager.applyOverrides({
    retry: { enabled: true, maxRetries: config.max_request_retries, provider: { maxRetries: 0 } },
  });
  const pending = [];
  const auditErrors = [];
  let sequence = 0;
  const emit = event => appendFile(audit, JSON.stringify({ schema: 'rlebench/pi-provider-audit/1',
    timestamp: new Date().toISOString(), sequence: ++sequence, ...event }) + '\n', { mode: 0o600 });
  const agent = app.host.session.agent;
  const stream = agent.streamFunction;
  if (config.transport === 'sse') await emit({ event: 'audit.started', usage_source: 'provider-raw',
    transport: 'sse', accounting: config.usage_accounting, max_request_retries: config.max_request_retries });
  agent.streamFunction = async (model, context, options = {}) => {
    await Promise.all(pending);
    if (config.strict_usage && auditErrors.length) throw auditErrors[0];
    const request = randomUUID();
    const attempts = [];
    let preparedCount = 0;
    if (config.transport === 'sse' && !['openai-responses', 'openai-codex-responses'].includes(model.api)) {
      throw new Error('Raw usage audit requires an OpenAI Responses provider');
    }
    const result = await stream(model, context, { ...options,
      ...(config.transport ? { transport: config.transport } : {}),
      ...(config.transport === 'sse' ? { fetch: auditFetch(options.fetch ?? globalThis.fetch, emit, request, attempts) } : {}),
      onPayload: async (payload, ...args) => {
      let effective = await options.onPayload?.(payload, ...args) ?? payload;
      if (tier != null) {
        if (!['openai', 'openai-codex'].includes(model.provider)) throw new Error('Service tier requires OpenAI');
        effective = { ...effective, service_tier: tier };
      }
      preparedCount++;
      await emit({ event: 'request.prepared', request_id: request, observation: 'pi-on-payload',
        provider: model.provider, model: model.id, service_tier: effective.service_tier ?? null,
        reasoning_effort: effective.reasoning?.effort ?? null,
        prompt_cache_key_sha256: effective.prompt_cache_key == null ? null : digest(effective.prompt_cache_key),
        prompt_cache_retention: effective.prompt_cache_retention ?? null,
        payload_sha256: digest(effective), request_identity: 'local-stream-call' });
      return effective;
    } });
    // result() observes the terminal message without consuming the SDK's stream.
    pending.push(result.result().then(async message => {
      await emit({
      event: `${config.transport === 'sse' ? 'message' : 'response'}.${message.stopReason === 'error' ? 'failed' : ['aborted', 'length'].includes(message.stopReason) ? 'incomplete' : 'completed'}`,
      request_id: request, prepared_count: preparedCount, observation: 'pi-stream-result',
      usage_source: 'pi-normalized', cache_coverage: 'normalized-values',
      reasoning_coverage: 'normalized-values',
      response: { id: message.responseId ?? null, model: message.responseModel ?? message.model,
        provider: message.provider, status: message.stopReason, usage: usage(message) },
      });
      if (config.transport === 'sse') {
        const unresolved = attempts.filter(attempt => !attempt.terminal && !attempt.rejected);
        const failed = ['error', 'aborted'].includes(message.stopReason) || attempts.at(-1)?.terminal;
        for (const attempt of unresolved) await emit({ event: failed ? 'request.failed' : 'request.unresolved',
          request_id: request, attempt_id: attempt.id, reason: 'terminal_usage_missing' });
        // Failed requests without usage are outside the accounting scope. A
        // successful response must still supply its own authoritative usage.
        if ((!attempts.length || unresolved.length) && !failed) {
          throw new Error('Provider usage incomplete');
        }
      }
    }).catch(error => {
      auditErrors.push(error);
      if (config.strict_usage) void app.host.session.abort();
    }));
    return result;
  };
  const shutdown = () => { void app.host.session.abort(); };
  process.on('SIGINT', shutdown);
  process.on('SIGTERM', shutdown);
  try {
    process.exitCode = await runPrintMode(app.host, {
      mode: 'text', initialMessage: (await readFile(promptFile, 'utf8')).trimEnd(),
    });
    if (app.owner.failure) process.exitCode = 1;
  } finally {
    process.off('SIGINT', shutdown);
    process.off('SIGTERM', shutdown);
    await app.dispose();
    await Promise.all(pending);
    if (auditErrors.length) throw auditErrors[0];
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try { await main(); }
  catch (error) { console.error(`RLE Kinex: ${error.message}`); process.exitCode = 1; }
}
