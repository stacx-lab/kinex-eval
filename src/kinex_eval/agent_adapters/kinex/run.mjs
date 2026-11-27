// kinex-eval's headless entrypoint; Kinex and Pi retain application and loop ownership.
import { createHash, randomUUID } from 'node:crypto';
import { appendFile, mkdir, readFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const digest = value => createHash('sha256').update(JSON.stringify(value) ?? 'null').digest('hex');
const count = value => Number.isSafeInteger(value) && value >= 0 ? value : null;

export function imageInputs(payload) {
  return (Array.isArray(payload.input) ? payload.input : []).flatMap(item => {
    const parts = item.type === 'function_call_output' ? item.output : item.content;
    return (Array.isArray(parts) ? parts : []).filter(part => part.type === 'input_image')
      .map(part => ({
        source: typeof part.image_url === 'string' && part.image_url.startsWith('data:')
          ? 'inline' : 'reference',
        image_sha256: digest(part.image_url ?? part.file_id ?? null),
        detail: part.detail ?? null,
      }));
  });
}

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
  const audit = process.env.KINEX_EVAL_PROVIDER_AUDIT;
  if (!audit) throw new Error('KINEX_EVAL_PROVIDER_AUDIT is required');
  await mkdir(path.dirname(audit), { recursive: true });
  await appendFile(audit, '', { mode: 0o600 });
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
  let lastStopReason;
  let sequence = 0;
  const emit = event => appendFile(audit, JSON.stringify({ schema: 'kinex-eval/pi-provider-audit/1',
    timestamp: new Date().toISOString(), sequence: ++sequence, ...event }) + '\n', { mode: 0o600 });
  const agent = app.host.session.agent;
  const stream = agent.streamFunction;
  if (config.transport === 'sse') await emit({ event: 'audit.started', usage_source: 'provider-raw',
    transport: 'sse', accounting: config.usage_accounting, max_request_retries: config.max_request_retries });
  agent.streamFunction = async (model, context, options = {}) => {
    if (deadlineReached) throw new Error('Episode wall-time budget exhausted');
    await Promise.all(pending.splice(0));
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
        reasoning_effort: (Array.isArray(effective.input)
          ? effective.input.findLast(item => item?.type === 'configuration_update' && item.reasoning?.effort)?.reasoning.effort
          : undefined) ?? effective.reasoning?.effort ?? null,
        input_images: imageInputs(effective),
        prompt_cache_key_sha256: effective.prompt_cache_key == null ? null : digest(effective.prompt_cache_key),
        prompt_cache_retention: effective.prompt_cache_retention ?? null,
        payload_sha256: digest(effective), request_identity: 'local-stream-call' });
      return effective;
    } });
    // result() observes the terminal message without consuming the SDK's stream.
    pending.push(result.result().then(async message => {
      lastStopReason = message.stopReason;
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
  let deadlineReached = false;
  const deadline = config.episode_timeout_sec == null ? null : setTimeout(() => {
    deadlineReached = true;
    void app.host.session.abort();
  }, config.episode_timeout_sec * 1000);
  try {
    process.exitCode = await runPrintMode(app.host, {
      mode: 'text', initialMessage: (await readFile(promptFile, 'utf8')).trimEnd(),
    });
    if (app.owner.failure) process.exitCode = 1;
  } catch (error) {
    if (!deadlineReached) throw error;
  } finally {
    clearTimeout(deadline);
    process.off('SIGINT', shutdown);
    process.off('SIGTERM', shutdown);
    await app.dispose();
    await Promise.all(pending.splice(0));
    if (auditErrors.length) throw auditErrors[0];
    if (config.usage_accounting === 'successful-responses') {
      if (app.owner.failure || (!deadlineReached && (process.exitCode || !lastStopReason
          || ['error', 'aborted', 'length'].includes(lastStopReason)))) {
        throw new Error('Kinex session did not finish normally; rerun this episode');
      }
      await emit({ event: 'session.completed', reason: deadlineReached ? 'wall_time_limit' : 'finished' });
      if (deadlineReached) process.exitCode = 0;
    }
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try { await main(); }
  catch (error) { console.error(`kinex-eval Kinex: ${error.message}`); process.exitCode = 1; }
}
