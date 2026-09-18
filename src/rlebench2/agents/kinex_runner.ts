// Composes Kinex's session APIs; simulation and benchmark policy stay outside.
import fs from "node:fs/promises"
import { Session } from "./src/session/index.ts"
import { createRunner } from "./src/session/runner.ts"
import { createBus } from "./src/bus/index.ts"
import { parseModel } from "./src/provider/models.ts"
import { preparePython } from "./src/python/environment.ts"
import { CalibrationStore } from "./src/calibration/store.ts"
import { activateDevice } from "./src/device/dispatch.ts"
import { Recorder } from "./src/record/recorder.ts"

const config = await Bun.file(process.argv[2]!).json()
const directory: string = config.workspace
if (config.models) {
  await Bun.write(process.env.KINEX_CONFIG_DIR + "/kinex.json", JSON.stringify({ models: config.models }))
}
await preparePython(directory)
const session = await Session.create(directory)
const bus = createBus()
Recorder.attach(bus)
const runner = createRunner(bus)
const { providerID, modelID } = parseModel(config.model)
const events = await fs.open(config.output + "/events.jsonl", "w")
bus.subscribe((event) => { void events.write(JSON.stringify(event) + "\n") })
const cancel = () => { void runner.cancel(session.id) }
process.once("SIGTERM", cancel)
process.once("SIGINT", cancel)
let failed: string | undefined
try {
  for (const device of await CalibrationStore.listDevices(directory)) {
    if (device.loaded) await activateDevice(directory, device)
  }
  await runner.submit(session.id, {
    directory, providerID, model: modelID, effort: config.effort,
    ask: async () => {},
    questions: async () => { throw new Error("Benchmark sessions cannot interview an operator") },
  }, config.instruction)
  await runner.wait(session.id)
} catch (error) {
  failed = String(error)
} finally {
  await runner.cancel(session.id)
  await Recorder.stop({ endedBy: "stop" })
  const messages = await Session.messages(session.id)
  await fs.writeFile(config.output + "/trace.json", JSON.stringify({ info: session, messages }, null, 2))
  await fs.writeFile(config.output + "/execution.json", JSON.stringify({
    session: session.id, model: config.model, effort: config.effort ?? null,
    error: failed ?? null,
  }, null, 2))
  await events.close()
}
process.exit(failed ? 1 : 0)
