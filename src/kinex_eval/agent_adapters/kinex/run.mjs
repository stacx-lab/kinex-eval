// kinex-eval's headless entrypoint; Kinex and Pi retain application and loop ownership.
import { createHash, randomUUID } from 'node:crypto';
import { appendFile, mkdir, readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const digest = value => createHash('sha256').update(JSON.stringify(value) ?? 'null').digest('hex');
const count = value => Number.isSafeInteger(value) && value >= 0 ? value : null;
// A request payload without the tools named in denied, whichever layout declares them.
export function withoutTools(payload, denied) {
  if (!denied.size || !Array.isArray(payload.tools)) return payload;
  const tools = payload.tools.filter(tool => !denied.has(tool.name ?? tool.function?.name));
  return tools.length === payload.tools.length ? payload : { ...payload, tools };
}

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

// Codex can discard the HTTP status when it parses an opaque error body. Keep a server error's status in the
// error, so that Pi's own bounded retry recognizes it.
export function statusFetch(fetch) {
  return async (...args) => {
    const response = await fetch(...args);
    if (response.status >= 500) throw new Error(`HTTP ${response.status}: ${await response.text()}`);
    return response;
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
  const tier = config.service_tier;
  if (tier != null && !['default', 'priority'].includes(tier)) throw new Error('Invalid service tier');
  const pi = path.join(runtime, 'node_modules/@earendil-works/pi-coding-agent');
  // A closed-book episode's one route out is its egress proxy (HTTPS_PROXY): fetch and WebSocket follow the
  // proxy environment through undici, as they do under Pi's own CLI, which Kinex does not start.
  if (config.closed_book) {
    const undici = createRequire(path.join(pi, 'package.json'))('undici');
    undici.setGlobalDispatcher(new undici.EnvHttpProxyAgent({ allowH2: false, proxyTunnel: true }));
    undici.install?.();
  }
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
  // What such a session goes without: its tool set holds none of these tools from before its first turn, and no
  // request declares one, whatever activates it again.
  const denied = new Set(config.denied_tools ?? []);
  const deny = () => {
    const active = app.host.session.getActiveToolNames();
    if (active.some(name => denied.has(name))) {
      app.host.session.setActiveToolsByName(active.filter(name => !denied.has(name)));
    }
  };
  deny();
  // Let Pi retry in the same session; avoid multiplying retries in the provider.
  app.host.services.settingsManager.applyOverrides({
    retry: { enabled: true, maxRetries: config.max_request_retries, provider: { maxRetries: 0 } },
  });
  // Devices that start loaded are ready before the agent's first turn, as before Kinex's own /exec: a program
  // run in the session's first seconds otherwise finds a slow device's operations missing. One that cannot
  // start fails the session.
  try {
    if (app.owner.runtime) {
      await Promise.all((await app.owner.runtime.devices.warmLoaded()).map(activation => activation.ready));
    }
  } catch (error) {
    await app.dispose();
    throw new Error(`A device that starts loaded did not become ready: ${error?.message ?? error}`);
  }
  const pending = [];
  const auditErrors = [];
  let lastStopReason;
  let sequence = 0;
  let calls = 0;
  let callLimitReached = false;
  const emit = event => appendFile(audit, JSON.stringify({ schema: 'kinex-eval/pi-provider-audit/1',
    timestamp: new Date().toISOString(), sequence: ++sequence, ...event }) + '\n', { mode: 0o600 });
  const agent = app.host.session.agent;
  const stream = agent.streamFunction;
  // Usage is Pi's own: the session holds every message's counters. This log only says what each request was
  // (payload hash, effort, tier), how it ended and whether the session finished.
  await emit({ event: 'session.started', usage_source: 'pi-normalized', accounting: config.usage_accounting ?? null,
    max_request_retries: config.max_request_retries, max_model_calls_per_trial: config.max_model_calls_per_trial,
    ...(config.closed_book ? { closed_book: true, denied_tools: [...denied] } : {}) });
  agent.streamFunction = async (model, context, options = {}) => {
    if (deadlineReached) throw new Error('Episode wall-time budget exhausted');
    await Promise.all(pending.splice(0));
    if (config.max_model_calls_per_trial != null && calls >= config.max_model_calls_per_trial) {
      callLimitReached = true;
      throw new Error('Episode model-call budget exhausted');
    }
    calls++;
    deny();
    const request = randomUUID();
    let preparedCount = 0;
    const result = await stream(model, context, { ...options,
      ...(['openai-responses', 'openai-codex-responses'].includes(model.api)
        ? { fetch: statusFetch(options.fetch ?? globalThis.fetch) } : {}),
      onPayload: async (payload, ...args) => {
      let effective = await options.onPayload?.(payload, ...args) ?? payload;
      if (tier != null) {
        if (!['openai', 'openai-codex'].includes(model.provider)) throw new Error('Service tier requires OpenAI');
        effective = { ...effective, service_tier: tier };
      }
      effective = withoutTools(effective, denied);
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
      event: `response.${message.stopReason === 'error' ? 'failed' : ['aborted', 'length'].includes(message.stopReason) ? 'incomplete' : 'completed'}`,
      request_id: request, prepared_count: preparedCount, observation: 'pi-stream-result',
      usage_source: 'pi-normalized', cache_coverage: 'normalized-values',
      reasoning_coverage: 'normalized-values',
      response: { id: message.responseId ?? null, model: message.responseModel ?? message.model,
        provider: message.provider, status: message.stopReason, usage: usage(message) },
      error: typeof message.errorMessage === 'string' ? message.errorMessage.slice(0, 300) : null,
      });
    }).catch(error => {
      auditErrors.push(error);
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
    if (!deadlineReached && !callLimitReached) throw error;
  } finally {
    clearTimeout(deadline);
    process.off('SIGINT', shutdown);
    process.off('SIGTERM', shutdown);
    await app.dispose();
    await Promise.all(pending.splice(0));
    if (auditErrors.length) throw auditErrors[0];
    if (callLimitReached) {
      await emit({ event: 'session.completed', reason: 'model_call_limit', calls });
      process.exitCode = 0;
    } else if (config.usage_accounting === 'successful-responses') {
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
