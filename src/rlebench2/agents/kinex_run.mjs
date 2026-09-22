// RLE's headless entrypoint; Kinex and Pi retain application and loop ownership.
import { createHash, randomUUID } from 'node:crypto';
import { appendFile, mkdir, readFile } from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const digest = value => createHash('sha256').update(JSON.stringify(value) ?? 'null').digest('hex');
const count = value => Number.isSafeInteger(value) && value >= 0 ? value : null;

function usage(message) {
  const value = message.usage ?? {};
  const inputs = [value.input, value.cacheRead, value.cacheWrite].map(count);
  const measured = inputs.some(v => v > 0) || value.output > 0;
  return {
    input_tokens: measured && !inputs.includes(null) ? inputs.reduce((a, b) => a + b, 0) : null,
    output_tokens: measured ? count(value.output) : null,
    input_tokens_details: { cached_tokens: value.cacheRead > 0 ? value.cacheRead : null,
      cache_write_tokens: value.cacheWrite > 0 ? value.cacheWrite : null },
    output_tokens_details: { reasoning_tokens: value.reasoning > 0 ? value.reasoning : null },
  };
}

async function main() {
  const [runtime, configuration, promptFile] = process.argv.slice(2);
  if (!runtime || !configuration || !promptFile) throw new Error('Expected runtime, configuration and prompt file');
  const config = JSON.parse(await readFile(configuration, 'utf8'));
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
  // Do not activate branch-specific benchmark instrumentation.
  delete process.env.KINEX_PROVIDER_AUDIT;
  const app = await createApplication({ cwd: process.cwd(), model: config.model,
    thinkingLevel: config.effort ?? undefined, mode: 'auto', enableRecording: false,
    report: text => console.log(text) });
  const pending = [];
  const auditErrors = [];
  let sequence = 0;
  const emit = event => appendFile(audit, JSON.stringify({ schema: 'rlebench/pi-provider-audit/1',
    timestamp: new Date().toISOString(), sequence: ++sequence, ...event }) + '\n', { mode: 0o600 });
  const agent = app.host.session.agent;
  const stream = agent.streamFunction;
  agent.streamFunction = async (model, context, options = {}) => {
    const request = randomUUID();
    let preparedCount = 0;
    const result = await stream(model, context, { ...options, onPayload: async (payload, ...args) => {
      let effective = await options.onPayload?.(payload, ...args) ?? payload;
      if (tier != null) {
        if (!['openai', 'openai-codex'].includes(model.provider)) throw new Error('Service tier requires OpenAI');
        effective = { ...effective, service_tier: tier };
      }
      preparedCount++;
      await emit({ event: 'request.prepared', request_id: request, observation: 'pi-on-payload',
        provider: model.provider, model: model.id, service_tier: effective.service_tier ?? null,
        payload_sha256: digest(effective), request_identity: 'local-stream-call' });
      return effective;
    } });
    // result() observes the terminal message without consuming the SDK's stream.
    pending.push(result.result().then(message => emit({
      event: `response.${message.stopReason === 'error' ? 'failed' : ['aborted', 'length'].includes(message.stopReason) ? 'incomplete' : 'completed'}`,
      request_id: request, prepared_count: preparedCount, observation: 'pi-stream-result',
      usage_source: 'pi-normalized', cache_coverage: 'positive-values-only',
      reasoning_coverage: 'positive-values-only',
      response: { id: message.responseId ?? null, model: message.responseModel ?? message.model,
        provider: message.provider, status: message.stopReason, usage: usage(message) },
    })).catch(error => { auditErrors.push(error); }));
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

try { await main(); }
catch (error) { console.error(`RLE Kinex: ${error.message}`); process.exitCode = 1; }
