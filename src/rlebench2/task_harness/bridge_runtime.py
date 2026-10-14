"""RoboBridge lifecycle and evidence adapter for the shared benchmark harness."""

import math
import os
import signal
import subprocess
import time
from pathlib import Path

from rlebench2.io import read_json, write_json

from .backends import BACKENDS
from .instructions import resolve_instruction

NATIVE_ACCESS = """Use `from robobridge import obs, act, describe, calibration, status`.
The SDK and `robobridge` CLI read the current episode connection automatically.
`obs()` returns the cached camera and robot proprioception snapshot; values, arrays
and units are native, and privileged simulator state is omitted. `act(action,
**kwargs)` advances one control interval and returns None; read the result with
`obs()`. Use `describe(format='dict')` for action/observation schemas, control
cadence and the step limit, and `calibration()` for camera and robot geometry.
The endpoint normally uses port 8123. For explicit remote access use
`Client(endpoint, token=token)` or CLI `--endpoint` and `--token`; `--port` selects
a worker on localhost. Do not retry an action after an uncertain transport failure.
Owner reset, finalization, evidence, and shutdown are reserved for the benchmark.
"""


class Worker:
    def __init__(self, process, directory, log):
        self.process, self.directory, self.log = process, directory, log
        self.owner = None

    def close(self):
        try:
            if self.process.poll() is None and self.owner is not None:
                try:
                    self.owner.close()
                except Exception:
                    self.process.terminate()
            elif self.process.poll() is None:
                self.process.terminate()
            try:
                self.process.wait(timeout=60)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        finally:
            try:
                os.killpg(self.process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            self.log.close()


def start(coordinator):
    from robobridge.client import OwnerClient
    from robobridge.codec import pack

    spec = coordinator.config['episodes'][coordinator.index]
    backend = spec['task']['id'].split('/')[0]
    directory = coordinator.private / 'runs' / f'episode_{coordinator.index + 1:02d}'
    directory.parent.mkdir(parents=True, exist_ok=True)
    log = (directory.parent / f'{directory.name}.log').open('wb')
    port = coordinator.config.get('port', 8123)
    command = [coordinator.config['interpreter'], '-m', 'robobridge_runtime.worker',
               '--config', spec['yaml'], '--session-dir', str(directory),
               '--host', '0.0.0.0', '--port', str(port)]
    if coordinator.config.get('recording', False):
        command += ['--record-spectator', '--defer-recording-encode']
    process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                               env={**os.environ, 'ROBOBRIDGE_ROOT': coordinator.config['runtime_root'],
                                    'PYTHONUTF8': '1'})
    running = Worker(process, directory, log)
    coordinator.running = running
    try:
        deadline = time.monotonic() + BACKENDS[backend].startup_timeout_s
        instruction_path = directory / 'instruction.md'
        while True:
            if process.poll() is not None:
                raise RuntimeError(f'RoboBridge startup failed; see {log.name}')
            if instruction_path.is_file() and instruction_path.stat().st_size > 0:
                break
            if time.monotonic() >= deadline:
                raise TimeoutError('RoboBridge startup timed out')
            time.sleep(.1)
        credential = read_json(directory / 'owner.json')
        owner = running.owner = OwnerClient(credential['endpoint'], token=credential['token'], timeout=900)
        status = owner.status()
        if status['native']['horizon'] != spec['max_steps'] or status['action_calls'] != 0:
            raise ValueError('RoboBridge initialized with the wrong native budget')
        initial = owner.evidence()
        if spec.get('source_identities') is not None and initial['sources'] != spec['source_identities']:
            raise ValueError('RoboBridge source identities differ from the prepared image')
        if initial['config'] != spec['task']:
            raise ValueError('RoboBridge task configuration differs from the protocol')
        (directory / 'initialization.msgpack').write_bytes(pack(initial))
        description = owner.describe(format='dict')
        # RoboBridge binds scene-language placeholders privately; only the result is public.
        public_task = {'task': {'id': description['task_id'], 'instruction': description['instruction'],
                               'native_instruction': description.get('native_instruction', description['instruction'])}}
        instruction = resolve_instruction(spec, public_task)
        number = coordinator.index + 1
        public = coordinator.public / f'episode_{number:02d}'
        public.mkdir()
        write_json(public / 'instruction.json', instruction)
        write_json(directory / 'instruction.json', instruction)
        harness = owner.describe() + '\n' + NATIVE_ACCESS
        (public / 'harness.md').write_text(harness)
        agent = read_json(directory / 'agent.json')
        agent['endpoint'] = f"http://{coordinator.config.get('advertise_host', 'sim')}:{port}"
        write_json(public / 'connection.json', agent)
        # Replace the single public pointer atomically for SDK/CLI clients each episode.
        temporary = coordinator.public / '.connection.json'
        write_json(temporary, agent)
        temporary.replace(coordinator.public / 'connection.json')
        write_json(coordinator.public / 'current.json', {
            'provider': 'robobridge', 'episode': number, 'episodes': len(coordinator.config['episodes']),
            'directory': public.name, 'max_steps': spec['max_steps'],
        })
        coordinator.initializations.append(initial)
        coordinator.index = number
    except BaseException:
        running.close()
        coordinator.running = None
        raise


def finish(coordinator, number):
    from robobridge.codec import pack

    running = coordinator.running
    spec = coordinator.config['episodes'][number - 1]
    report = {'episode': number, 'seed': spec['seed'], 'valid': False}
    try:
        verdict = running.owner.finalize()
        evidence = running.owner.evidence()
        (running.directory / 'evidence.msgpack').write_bytes(pack(evidence))
        report.update(valid=True, session=verdict['episode_id'], terminal=verdict)
    except (OSError, ValueError, RuntimeError) as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        running.close()
        coordinator.running = None
    target = coordinator.private / f'episode_{number:02d}'
    target.mkdir()
    # Export evidence only: never archive bearer tokens or connection registries.
    destination = target / 'evidence'
    destination.mkdir()
    for name in ('evidence.msgpack', 'journal.msgpack', 'initialization.msgpack', 'instruction.json',
                 'recording', 'failure.txt'):
        source = running.directory / name
        if source.exists():
            source.rename(destination / name)
    write_json(target / 'result.json', report)
    coordinator.records.append(report)
    write_json(coordinator.private / 'episodes.json', coordinator.records)
    # Native outcome is durable and the simulator has exited before video encoding.
    for capture in sorted((destination / 'recording').glob('*/capture.json')):
        encode_recording(coordinator.config['interpreter'], capture.parent)
    return report


def encode_recording(interpreter, folder):
    """Bound the whole encoder process group without changing the native report."""
    try:
        with (folder / 'encoding.log').open('wb') as log:
            process = subprocess.Popen(
                [interpreter, '-m', 'robobridge_runtime.recording', str(folder), '--timeout', '600'],
                stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                env={**os.environ, 'PYTHONUTF8': '1'})
            try:
                code = process.wait(timeout=610)
                if code:
                    raise RuntimeError(f'Recording encoder exited {code}; see encoding.log')
            finally:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        (folder / 'encoding-error.txt').write_text(f'{type(exc).__name__}: {exc}\n', encoding='utf-8')


def read_journal(path):
    from robobridge.codec import unpack

    events = []
    with Path(path).open('rb') as stream:
        while header := stream.read(8):
            if len(header) != 8:
                raise ValueError('Truncated RoboBridge journal header')
            length = int.from_bytes(header, 'big')
            if not 0 < length <= 256 * 1024 * 1024:
                raise ValueError('Invalid journal event size')
            payload = stream.read(length)
            if len(payload) != length:
                raise ValueError('Truncated RoboBridge journal event')
            events.append(unpack(payload))
    return events


def validate_episode(record, *, spec, journal):
    from robobridge.codec import pack, unpack

    evidence = unpack(Path(journal).with_name('evidence.msgpack').read_bytes())
    initial = unpack(Path(journal).with_name('initialization.msgpack').read_bytes())
    verdict = evidence['verdict']
    specification = evidence.get('specification', {})
    if (evidence.get('final_observation') is None
            or specification.get('task_id') != spec['task']['id']
            or specification.get('episode_id') != verdict['episode_id']):
        raise ValueError('Missing or mismatched final native snapshot')
    resolved = evidence['resolved_config']
    if (resolved.get('backend_kwargs') != spec['task']['backend_kwargs']
            or resolved.get('horizon') != spec['max_steps']):
        raise ValueError('Effective native configuration differs from the task')
    if (record.get('valid') is not True or record.get('seed') != spec['seed']
            or evidence['config'] != spec['task'] or initial['config'] != spec['task']
            or record.get('session') != verdict['episode_id'] or record.get('terminal') != verdict
            or verdict.get('valid') is not True or verdict['native'].get('unstable', False)):
        raise ValueError('Invalid or mismatched RoboBridge owner evidence')
    if spec.get('source_identities') is not None and evidence['sources'] != spec['source_identities']:
        raise ValueError('Source identities differ from the protocol')
    if not evidence.get('sources') or pack(evidence['sources']) != pack(initial.get('sources')):
        raise ValueError('Missing or changed source identities')
    if pack(evidence['resolved_config']) != pack(initial['resolved_config']):
        raise ValueError('Native configuration changed during the episode')
    events = read_journal(journal)
    if pack(events) != pack(evidence['events']):
        raise ValueError('Journal differs from sealed evidence')
    kinds = [event['kind'] for event in events]
    if len(events) < 3 or kinds[:2] != ['reset_requested', 'initialized'] or kinds[-1] != 'finalized':
        raise ValueError('Incomplete episode journal')
    if events[0].get('seed') != spec['seed'] or events[0].get('options') != {}:
        raise ValueError('Unexpected reset selection')
    if any(event.get('episode_id') != verdict['episode_id'] for event in events):
        raise ValueError('Journal crosses episode identities')
    if events[-1]['verdict'] != verdict:
        raise ValueError('Journal verdict mismatch')
    actions = events[2:-1]
    if len(actions) % 2:
        raise ValueError('Unresolved native action')
    for index in range(0, len(actions), 2):
        requested, completed = actions[index:index + 2]
        call = index // 2 + 1
        if (requested['kind'] != 'action_requested' or completed['kind'] != 'action_completed'
                or requested['call'] != call or completed['call'] != call):
            raise ValueError('Failed, repeated or unexpected native operation')
    if verdict['action_calls'] != len(actions) // 2:
        raise ValueError('Bridge action count differs from journal')
    native = verdict['native']
    backend = spec['task']['id'].split('/')[0]
    counter = 'control_steps' if backend == 'libero' else 'action_frames'
    used = native[counter]
    if (type(used) is not int or used < 0 or used > spec['max_steps']
            or native['horizon'] != spec['max_steps']
            or type(native['success']) is not bool):
        raise ValueError('Invalid native budget or success')
    frequency = specification['timing']['control_frequency_hz']
    if type(frequency) not in (int, float) or not math.isfinite(frequency) or frequency <= 0:
        raise ValueError('Invalid native control frequency')
    previous = events[1]['native_status'][counter]
    if previous != 0 or events[1]['native_status']['simulation_time_s'] != 0:
        raise ValueError('Native control counter must start at zero')
    for call, completed in enumerate(actions[1::2], 1):
        current = completed['native_status']
        if (current['horizon'] != spec['max_steps'] or current[counter] != previous + 1
                or current[counter] > spec['max_steps']
                or not math.isclose(current['simulation_time_s'], call / frequency,
                                    rel_tol=0, abs_tol=1e-6)):
            raise ValueError('Native accounting changed or exceeded the horizon')
        previous = current[counter]
    if used != previous:
        raise ValueError('Final counter differs from journal')
    terminal_status = actions[-1]['native_status'] if actions else events[1]['native_status']
    if terminal_status != native:
        raise ValueError('Final native status differs from journal')
    if verdict['phase'] not in {'active', 'terminal'}:
        raise ValueError('Invalid final phase')
    return {'success': native['success'], 'native_reward': float(native['success']),
            'reason': 'success' if native['success'] else 'step_limit' if used == spec['max_steps']
            else 'native_done' if native['done'] else 'stopped',
            'steps': used, 'step_limit': spec['max_steps'], 'action_calls': verdict['action_calls'],
            'provider': 'robobridge', 'simulation_time_s': native['simulation_time_s'],
            'physics_steps': native.get('physics_steps'),
            'control_frequency_hz': frequency,
            'initialization': {'initialization_frames': 0, 'control_frequency_hz': frequency}}
