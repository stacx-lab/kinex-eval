#!/usr/bin/env node
// kinex-eval's headless entrypoint; Kinex and Pi retain application and loop ownership.
import { appendFile, mkdir, readFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

// Codex can discard the HTTP status when it parses an opaque error body. Keep a server error's status in the
// error, so that Pi's own bounded retry recognizes it.
export function statusFetch(fetch) {
  return async (...args) => {
    const response = await fetch(...args);
    if (response.status >= 500) throw new Error(`HTTP ${response.status}: ${await response.text()}`);
    return response;
  };
}

async function main() {
  const standalone = process.env.KINEX_PI_ROOT;
  const [runtime, configuration, promptFile] = process.argv.slice(2);
  if (!runtime || !configuration || !promptFile) throw new Error('Expected runtime, configuration and prompt file');
  const config = JSON.parse(await readFile(configuration, 'utf8'));
  const tier = config.service_tier;
  if (tier != null && !['default', 'priority'].includes(tier)) throw new Error('Invalid service tier');
  const pi = path.join(standalone || runtime, 'node_modules/@earendil-works/pi-coding-agent');
  const metadata = JSON.parse(await readFile(path.join(pi, 'package.json'), 'utf8'));
  const sdk = await import(pathToFileURL(path.join(pi, metadata.exports['.'].import)));
  const { runPrintMode } = sdk;
  const events = path.join(process.env.KINEX_DATA_DIR, 'session-events.jsonl');
  await mkdir(path.dirname(events), { recursive: true });
  const emit = event => appendFile(events, JSON.stringify(event) + '\n', { mode: 0o600 });
  // Do not activate branch-specific benchmark instrumentation.
  delete process.env.KINEX_PROVIDER_AUDIT;
  const entry = standalone ? path.join(standalone, 'application.mjs') : path.join(runtime, 'dist/application.js');
  const { createApplication } = await import(pathToFileURL(entry));
  const app = await createApplication({
    cwd: process.cwd(), model: config.model, report: text => console.log(text),
    ...(standalone
      ? { python: path.join(runtime, '.venv/bin/python'), thinking: config.effort ?? undefined,
          auto: true, yolo: false, recording: false, allow: [], record: [] }
      : { thinkingLevel: config.effort ?? undefined, mode: 'auto', enableRecording: false }),
  });
  // Let Pi retry in the same session; avoid multiplying retries in the provider.
  app.host.services.settingsManager.applyOverrides({
    retry: { enabled: true, maxRetries: config.max_request_retries, provider: { maxRetries: 0 } },
  });
  // Pi's session owns usage. Keep only a terminal status and an opt-in first prompt.
  let attempts = 0;
  let lastResult;
  let capture = config.capture_initial_request;
  await emit({ event: 'session.started', accounting: config.usage_accounting });
  const agent = app.host.session.agent;
  const stream = agent.streamFunction;
  agent.streamFunction = async (model, context, options = {}) => {
    if (deadlineReached) throw new Error('Episode wall-time budget exhausted');
    attempts++;
    const result = await stream(model, context, { ...options,
      ...(['openai-responses', 'openai-codex-responses'].includes(model.api)
        ? { fetch: statusFetch(options.fetch ?? globalThis.fetch) } : {}),
      onPayload: async (payload, ...args) => {
        const effective = await options.onPayload?.(payload, ...args) ?? payload;
        if (capture) {
          capture = false;
          const input = Array.isArray(effective.input) ? effective.input : [];
          await emit({ event: 'session.initial_request', instructions: effective.instructions ?? null,
            tools: effective.tools ?? input.findLast(item => item.role === 'developer' && item.tools)?.tools ?? [],
            input: input.filter(m => ['system', 'developer', 'user'].includes(m.role)).map(m => ({
              role: m.role, text: typeof m.content === 'string' ? m.content :
                (m.content ?? []).filter(p => p.type === 'input_text').map(p => p.text).join('\n'),
            })) });
        }
        if (tier == null) return effective;
        if (!['openai', 'openai-codex'].includes(model.provider)) throw new Error('Service tier requires OpenAI');
        return { ...effective, service_tier: tier };
      },
    });
    lastResult = result;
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
    if (app.owner?.failure) process.exitCode = 1;
  } catch (error) {
    if (!deadlineReached) { process.exitCode = 1; throw error; }
  } finally {
    clearTimeout(deadline);
    process.off('SIGINT', shutdown);
    process.off('SIGTERM', shutdown);
    await app.dispose();
    const last = await lastResult?.result();
    const strict = config.usage_accounting === 'successful-responses';
    const interrupted = process.exitCode || !last || ['error', 'aborted', 'length'].includes(last.stopReason);
    if (app.owner?.failure || (interrupted && !deadlineReached)) {
      await emit({ event: 'session.failed', attempts });
      process.exitCode = 1;
    } else {
      await emit({ event: 'session.completed', attempts, reason: deadlineReached ? 'wall_time_limit' : 'finished' });
      if (deadlineReached && strict) process.exitCode = 0;
    }
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try { await main(); }
  catch (error) { console.error(`kinex-eval Kinex: ${error.message}`); process.exitCode = 1; }
}
