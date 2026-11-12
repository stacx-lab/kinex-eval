"""Native family contracts and owner evidence, independent of GPU dependencies."""

import copy
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import pytest
import yaml
from robobridge.codec import pack

from rlebench2.family_loader import load
from rlebench2.io import write_json
from rlebench2.prepare import simulator_owner, simulator_receipt
from rlebench2.task_harness import RUNTIME_SCHEMA
from rlebench2.task_harness.bridge_catalog import catalog, inventory
from rlebench2.task_harness.bridge_runtime import validate_episode

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('old,new,count,total', [(2, 8, 40, 40), (3, 9, 50, 50), (4, 10, 42, 42)])
def test_native_catalog_preserves_selection_and_explicit_budgets(old, new, count, total):
    family = load(ROOT, f'task{new:02d}')
    benchmark = family.configuration()
    previous = yaml.safe_load((ROOT / f'tasks/task{old:02d}/manifest.yaml').read_text())
    assert benchmark.provider == 'robobridge'
    assert benchmark.selection == previous['selection']
    expected_protocol = copy.deepcopy(previous['protocol'])
    expected_environment = copy.deepcopy(previous['environment'])
    if new == 8:
        expected_environment['max_steps'] -= 5
        expected_protocol['task_step_limits'] = {
            task_id: limit - 5 for task_id, limit in expected_protocol['task_step_limits'].items()}
    if new == 9:
        expected_protocol['task_seeds'].update({
            'robotwin/put-object-cabinet-aloha-agilex': [37],
            'robotwin/place-bread-skillet-aloha-agilex': [1],
            'robotwin/place-object-basket-aloha-agilex': [2],
        })
    # RoboBridge binds scene placeholders by name and publishes only the result.
    if 'instruction_bindings' in expected_protocol:
        expected_protocol['instruction_bindings'] = {
            task_id: {name: name for name in bindings}
            for task_id, bindings in expected_protocol['instruction_bindings'].items()}
    assert benchmark.as_dict()['protocol'] == expected_protocol
    assert benchmark.environment == expected_environment
    assert len(catalog(family.task_source(), benchmark)) == count
    assert len(inventory(family.task_source())) == total
    for task, path in inventory(family.task_source()).values():
        before = yaml.safe_load((ROOT / f'tasks/task{old:02d}/catalog' / path.parent.name / 'task.yaml').read_text())
        assert task['instruction'] == before['instruction']
        episode = benchmark.episode(task, 0)
        assert set(episode) == {'id', 'instruction', 'seed', 'backend_kwargs'}
        assert episode['seed'] == task['seed']
        limit = 600 if new == 8 else previous['protocol']['task_step_limits'][task['id']]
        assert episode['backend_kwargs']['max_steps'] == limit == task['backend_kwargs']['max_steps']
        assert 'allow_seed_substitution' not in episode['backend_kwargs']
    assert simulator_owner(family) != simulator_owner(load(ROOT, f'task{old:02d}'))
    assert simulator_receipt(ROOT, family) != simulator_receipt(ROOT, load(ROOT, f'task{old:02d}'))


@pytest.mark.parametrize('number', [8, 9, 10])
def test_native_generation_has_no_device_or_owner_inputs(tmp_path, number):
    family = load(ROOT, f'task{number:02d}')
    benchmark = family.configuration()
    task = catalog(family.task_source(), benchmark)[0][0]
    deployment = tmp_path / 'deployment.json'
    write_json(deployment, {'schema': 'robobridge/deployment/1', 'backend': benchmark.backend,
                           'image': 'sha256:' + 'a' * 64, 'legacy_tree_required': False,
                           'mounts': [], 'benchmark_runtime': RUNTIME_SCHEMA})
    out = tmp_path / 'tasks'
    entries = family.generate(benchmark, family.task_source(), tmp_path, deployment, out,
                              agent_image='sha256:' + 'b' * 64, identifiers=[task['id']])
    generated = out / entries[0]['path']
    loaded = family.validate_task(generated)
    assert loaded.config.steps[0].verifier.timeout_sec == loaded.config.verifier.timeout_sec == 1800
    instruction = (generated / 'steps/episode_01/instruction.md').read_text()
    assert 'from robobridge import' in instruction
    assert 'device(' not in instruction and 'roboenv' not in instruction.lower()
    assert 'owner.json' not in instruction and 'seed:' not in instruction
    compose = yaml.safe_load((generated / 'environment/docker-compose.yaml').read_text())
    assert compose['services']['main']['environment'] == {
        'ROBOBRIDGE_CONNECTION_FILE': '/run/rlebench/public/connection.json'}
    spec = json.loads((generated / 'tests/protocol.json').read_text())['episode_specs'][0]
    assert spec['provider'] == 'robobridge'
    assert spec['task']['backend_kwargs']['max_steps'] == spec['max_steps']


def sample_evidence(tmp_path, *, success=False):
    native = {'control_steps': 1, 'horizon': 2, 'done': success, 'success': success,
              'simulation_time_s': .05}
    task = {'id': 'libero/example', 'seed': 0, 'instruction': 'Move.',
            'backend_kwargs': {'suite': 'libero_10', 'task_id': 0, 'max_steps': 2}}
    verdict = {'episode_id': 'session', 'valid': True, 'phase': 'terminal' if success else 'active',
               'action_calls': 1, 'native': native}
    events = [
        {'kind': 'reset_requested', 'seed': 0, 'options': {}},
        {'kind': 'initialized', 'native_status': {**native, 'control_steps': 0, 'simulation_time_s': 0}},
        {'kind': 'action_requested', 'call': 1, 'action': np.zeros(7)},
        {'kind': 'action_completed', 'call': 1, 'native_status': native},
        {'kind': 'finalized', 'verdict': verdict},
    ]
    for event in events:
        event['episode_id'] = 'session'
    evidence = {'config': task, 'sources': {'sources': {'pinned': 'revision'}},
                'resolved_config': {'horizon': 2, 'backend_kwargs': task['backend_kwargs']},
                'specification': {'task_id': task['id'], 'episode_id': 'session',
                                  'timing': {'control_frequency_hz': 20}},
                'final_observation': {'image': np.zeros((2, 2, 3), dtype=np.uint8)},
                'verdict': verdict, 'events': events}
    spec = {'task': task, 'provider': 'robobridge', 'seed': 0, 'max_steps': 2}
    record = {'valid': True, 'seed': 0, 'session': 'session', 'terminal': verdict}
    save_evidence(tmp_path, evidence)
    (tmp_path / 'initialization.msgpack').write_bytes(pack(evidence))
    return spec, record, evidence


def save_evidence(path, evidence):
    (path / 'evidence.msgpack').write_bytes(pack(evidence))
    (path / 'journal.msgpack').write_bytes(b''.join(
        len(pack(event)).to_bytes(8, 'big') + pack(event) for event in evidence['events']))


@pytest.mark.parametrize('success', [False, True])
def test_native_verifier_uses_owner_success(tmp_path, success):
    spec, record, _ = sample_evidence(tmp_path, success=success)
    result = validate_episode(record, spec=spec, journal=tmp_path / 'journal.msgpack')
    assert result['success'] is success
    assert result['steps'] == result['action_calls'] == 1
    assert result['initialization']['initialization_frames'] == 0
    assert result['simulation_time_s'] == .05 and result['control_frequency_hz'] == 20


@pytest.mark.parametrize('damage', ['seed', 'limit', 'failed', 'pending', 'reset', 'unstable',
                                   'journal', 'truncated', 'sources', 'terminal', 'counter', 'clock'])
def test_native_verifier_rejects_invalid_evidence(tmp_path, damage):
    spec, record, evidence = sample_evidence(tmp_path)
    evidence = copy.deepcopy(evidence)
    if damage == 'seed':
        evidence['config']['seed'] = 1
    elif damage == 'limit':
        evidence['verdict']['native']['horizon'] = 3
    elif damage == 'failed':
        evidence['events'][3]['kind'] = 'action_failed'
    elif damage == 'pending':
        del evidence['events'][3]
    elif damage == 'reset':
        evidence['events'][2]['kind'] = 'reset_requested'
    elif damage == 'unstable':
        evidence['verdict']['native']['unstable'] = True
    elif damage == 'sources':
        evidence['sources'] = {}
    elif damage == 'terminal':
        evidence['verdict']['native']['success'] = True
    elif damage in {'counter', 'clock'}:
        field, value = ('control_steps', 0) if damage == 'counter' else ('simulation_time_s', .1)
        evidence['verdict']['native'][field] = value
        evidence['events'][3]['native_status'][field] = value
        record['terminal'] = evidence['verdict']
    save_evidence(tmp_path, evidence)
    if damage in {'journal', 'truncated'}:
        with (tmp_path / 'journal.msgpack').open('ab') as stream:
            stream.write(b'bad')
    with pytest.raises((ValueError, KeyError)):
        validate_episode(record, spec=spec, journal=tmp_path / 'journal.msgpack')


def test_native_kinex_keeps_native_documentation(tmp_path):
    from rlebench2.agent_adapters.kinex.workspace import prepare

    public, workspace = tmp_path / 'public', tmp_path / 'workspace'
    export = public / 'episode_01'
    export.mkdir(parents=True)
    workspace.mkdir()
    write_json(public / 'current.json', {'directory': 'episode_01', 'provider': 'robobridge'})
    (export / 'harness.md').write_text('Native observations and actions.')
    (workspace / 'instruction.md').write_text('Use robobridge.')
    prepare(public, workspace)
    assert (workspace / 'harness.md').read_text() == 'Native observations and actions.'
    assert not (workspace / '.kinex/devices').exists()
    assert 'device' not in (workspace / 'instruction.md').read_text()


def test_native_port_is_harness_configuration_not_action_configuration(tmp_path):
    family = load(ROOT, 'task08')
    manifest = yaml.safe_load((ROOT / 'tasks/task08/manifest.yaml').read_text())
    manifest['environment']['port'] = 8124
    path = tmp_path / 'manifest.yaml'
    path.write_text(yaml.safe_dump(manifest))
    benchmark = family.configuration(path)
    task = catalog(family.task_source(), benchmark)[0][0]
    assert 'port' not in benchmark.episode(task, 0)['backend_kwargs']
    manifest['environment']['port'] = 0
    path.write_text(yaml.safe_dump(manifest))
    with pytest.raises(ValueError, match='port'):
        family.configuration(path)


def test_kinex_prompt_does_not_append_device_guidance_for_native_tasks():
    from rlebench2.agent_adapters.kinex.instructions import adapt_instruction
    from rlebench2.task_harness.bridge_runtime import NATIVE_ACCESS

    result = adapt_instruction(NATIVE_ACCESS)
    assert 'roboenv' not in result and '.kinex/devices' not in result


def test_native_family_import_does_not_require_roboenv():
    import subprocess
    import sys

    script = '''
import importlib.abc
import sys
from pathlib import Path
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        if fullname == 'roboenv' or fullname.startswith('roboenv.'):
            raise ImportError('RoboEnv must not load for native families')
sys.meta_path.insert(0, Block())
from rlebench2.family_loader import load
for name in ('task08', 'task09', 'task10'):
    assert load(Path.cwd(), name).configuration().provider == 'robobridge'
'''
    subprocess.run([sys.executable, '-c', script], cwd=ROOT, check=True)


def test_image_build_rejects_insufficient_local_storage(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from rlebench2.task_harness import bridge_images

    monkeypatch.delenv('DOCKER_HOST', raising=False)
    monkeypatch.setattr(bridge_images.subprocess, 'check_output', lambda *a, **k: str(tmp_path))
    monkeypatch.setattr(bridge_images.shutil, 'disk_usage', lambda p: SimpleNamespace(free=1024))
    with pytest.raises(ValueError, match='Insufficient Docker storage'):
        bridge_images.require_build_space([tmp_path])

    monkeypatch.setattr(bridge_images.shutil, 'disk_usage',
                        lambda p: SimpleNamespace(free=20 * 1024**3))
    bridge_images.require_build_space([tmp_path])
    with pytest.raises(ValueError, match='Insufficient Docker storage'):
        bridge_images.require_build_space([tmp_path], overhead_bytes=40 * 1024**3)


def test_native_instruction_uses_provider_bound_text_without_context():
    from rlebench2.agent_adapters.instructions import MARKER
    from rlebench2.task_harness.instructions import resolve_instruction

    goal = 'Pick up the {bottle_description} toward the {side} edge'
    spec = {'task': {'id': 'robotwin/adjust', 'instruction': goal},
            'instruction_template': {'bindings': {'bottle_description': 'bottle_description', 'side': 'side'},
                                     'policy': 'modified', 'prompt': MARKER + goal}}
    bound = 'Pick up the red bottle toward the left edge'
    result = resolve_instruction(spec, {'task': {'id': 'robotwin/adjust', 'instruction': bound}})
    assert result['bindings'] == {'bottle_description': 'red bottle', 'side': 'left'}
    assert result['instruction'] == bound and result['context'] == {}
    with pytest.raises(ValueError, match='does not match'):
        resolve_instruction(spec, {'task': {'id': 'robotwin/adjust', 'instruction': 'Lift the bottle.'}})
    with pytest.raises(ValueError, match='Invalid public instruction binding'):
        resolve_instruction(spec, {'task': {'id': 'robotwin/adjust', 'instruction': goal}})
    spec['instruction_template']['bindings']['side'] = 'target_side'
    with pytest.raises(ValueError, match='same name'):
        resolve_instruction(spec, {'task': {'id': 'robotwin/adjust', 'instruction': bound}})


def test_native_access_describes_none_returning_control_steps():
    from rlebench2.task_harness.bridge_runtime import NATIVE_ACCESS

    assert 'returns None' in NATIVE_ACCESS and 'one control interval' in NATIVE_ACCESS


def camera_evidence(tmp_path, *, backend="libero"):
    from types import SimpleNamespace

    from robobridge_runtime.recording import Recorder

    evidence = tmp_path / 'episode/evidence'
    recorder = Recorder(evidence / 'recording', backend)
    recorder.begin('episode-id')
    recorder.renderer = SimpleNamespace(capture=lambda: [
        ({'role': 'third_person', 'source_camera': 'agentview'},
         np.full((720, 960, 3), 123, dtype=np.uint8))], close=lambda: None)
    for call in range(3):
        rgb = np.zeros((32, 48, 3), dtype=np.uint8)
        rgb[:16] = [220, call * 40, 30]
        rgb[16:] = [30, call * 40, 220]
        observation = {
            'libero': {'agentview_image': rgb, 'robot0_eye_in_hand_image': rgb[:, ::-1]},
            'robotwin': {'observation': {'head_camera': {'rgb': rgb}, 'left_camera': {'rgb': rgb[:, ::-1]}}},
            'robodojo': {'vision': {'cam_head': {'color': rgb}, 'cam_left_wrist': {'color': rgb[:, ::-1]}}},
        }[backend]
        recorder.capture(observation,
                         action_call=call, snapshot_id=call + 1, simulation_time_s=call / 20,
                         timing={'control_frequency_hz': 20}, geometry={'cameras': {
                             'agentview': {'image_convention': 'opengl'},
                             'robot0_eye_in_hand': {'image_convention': 'opengl'}}})
    recorder.finish()
    terminal = {'episode_id': 'episode-id', 'action_calls': 2, 'recording': recorder.manifest,
                'native': {'simulation_time_s': .1}}
    (evidence / 'evidence.msgpack').write_bytes(pack({
        'verdict': terminal, 'final_observation': observation,
        'specification': {'episode_id': 'episode-id', 'snapshot_id': 3, 'task_id': backend + '/test',
                          'timing': {'control_frequency_hz': 20}},
        'config': {'id': backend + '/test'}, 'sources': {'revision': 'test'},
        'events': [{'kind': 'finalized', 'verdict': terminal}]}))
    recorder.close()
    return evidence, recorder.folder


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'), reason='Requires FFmpeg')
@pytest.mark.parametrize('backend', ['libero', 'robotwin', 'robodojo'])
def test_robobridge_recording_exports_only_final_media_and_keeps_agent_images(tmp_path, backend):
    import tarfile

    from rlebench2.recording import export_evidence

    evidence, folder = camera_evidence(tmp_path, backend=backend)
    assert not list(folder.rglob('*.png'))
    (folder / 'view-00').mkdir()
    (folder / 'view-00/00000000.png').write_bytes(b'stray source frame')
    (folder / 'view-00.tmp.mp4').write_bytes(b'incomplete video')
    (folder / 'spool.bin').write_bytes(b'raw buffer')
    (evidence / 'agent-observation.png').write_bytes(b'agent screenshot')
    out = tmp_path / 'out'
    out.mkdir()
    result = export_evidence(evidence.parent, out, recording=True)
    assert result['recording']['complete'] is True
    assert result['recording']['videos'][0]['path'] == 'recording/episode-id/view-00.mp4'
    assert result['recording']['source_samples_complete'] is True
    assert result['recording']['terminal_frame_retained'] is True
    assert [v['channel'] for v in result['recording']['videos']] == ['agent', 'agent', 'spectator']
    assert result['recording']['videos'][-1]['observation_path'] is None
    assert result['recording']['manifest']['spectator_requested'] is True
    assert result['terminal_evidence']['complete'] is True
    with tarfile.open(out / 'evidence.tar.gz') as archive:
        names = archive.getnames()
    assert 'episode/evidence/recording/episode-id/view-00.mp4' in names
    assert [name for name in names if name.endswith('.png')] == ['episode/evidence/agent-observation.png']
    assert not any(name.endswith(('.tmp.mp4', 'spool.bin')) for name in names)


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'), reason='Requires FFmpeg')
@pytest.mark.parametrize('damage', ['video', 'frame_index', 'received', 'encoded', 'checksum', 'capture', 'sample_gap', 'timestamp', 'count',
                                   'episode', 'terminal', 'error', 'fps', 'resolution'])
def test_bridge_recording_rejects_incomplete_or_unbound_media(tmp_path, damage):
    from robobridge.codec import unpack

    from rlebench2.recording import recording_status

    evidence, folder = camera_evidence(tmp_path)
    manifest = json.loads((folder / 'manifest.json').read_text())
    samples = [json.loads(line) for line in (folder / 'samples.jsonl').read_text().splitlines()]
    if damage == 'video':
        (folder / 'view-00.mp4').write_bytes(b'not a video')
    elif damage == 'frame_index':
        samples[3]['frame_index'] = 0
    elif damage == 'received':
        manifest['encoding']['received_samples'] -= 1
    elif damage == 'encoded':
        manifest['encoding']['views'][0]['encoded_frames'] -= 1
    elif damage == 'checksum':
        manifest['encoding']['views'][0]['sha256'] = '0' * 64
    elif damage == 'capture':
        with (folder / 'capture.json').open('a') as output:
            output.write('\n')
    elif damage == 'sample_gap':
        samples.pop(2)
    elif damage == 'timestamp':
        samples[2]['simulation_time_s'] += .02
    elif damage == 'count':
        manifest['sample_count'] -= 1
    elif damage in {'episode', 'terminal'}:
        owner = unpack((evidence / 'evidence.msgpack').read_bytes())
        if damage == 'episode':
            owner['verdict']['episode_id'] = 'different-episode'
        else:
            owner['verdict']['action_calls'] += 1
        (evidence / 'evidence.msgpack').write_bytes(pack(owner))
    elif damage == 'error':
        manifest['error'] = 'encoder failed'
    elif damage in {'fps', 'resolution'}:
        # Keep owner and index self-consistent to exercise actual video validation.
        if damage == 'fps':
            for view in manifest['views']:
                view['fps'] = 25
            for sample in samples:
                sample['simulation_time_s'] = sample['action_call'] / 25
        else:
            for view in manifest['views']:
                view['resolution_hw'] = [64, 48]
        capture = json.loads((folder / 'capture.json').read_text())
        capture['views'] = [{**v, 'video': None} for v in manifest['views']]
        index = ''.join(json.dumps(s) + '\n' for s in samples).encode()
        capture['samples_sha256'] = manifest['samples_sha256'] = hashlib.sha256(index).hexdigest()
        write_json(folder / 'capture.json', capture)
        digest = hashlib.sha256((folder / 'capture.json').read_bytes()).hexdigest()
        manifest['capture_sha256'] = digest
        owner = unpack((evidence / 'evidence.msgpack').read_bytes())
        owner['verdict']['recording'] = {**capture, 'capture_sha256': digest}
        owner['verdict']['native']['simulation_time_s'] = samples[-1]['simulation_time_s']
        owner['specification']['timing']['control_frequency_hz'] = manifest['views'][0]['fps']
        (evidence / 'evidence.msgpack').write_bytes(pack(owner))
    write_json(folder / 'manifest.json', manifest)
    (folder / 'samples.jsonl').write_text(''.join(json.dumps(s) + '\n' for s in samples))
    result = recording_status(evidence)
    assert result['complete'] is False and result['error']
    if damage in {'fps', 'resolution'}:
        assert 'video differs from source samples' in result['error']


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'), reason='Requires FFmpeg')
@pytest.mark.parametrize('version', [2, 3])
def test_legacy_bridge_recording_remains_readable_and_requires_source_frames(tmp_path, version):
    import subprocess

    from robobridge.codec import unpack

    from rlebench2.recording import recording_status

    evidence, folder = camera_evidence(tmp_path)
    manifest = json.loads((folder / 'manifest.json').read_text())
    manifest['schema'] = f'robobridge/recording/{version}'
    for key in ('encoding', 'captured_samples', 'accepted_samples'):
        manifest.pop(key)
    samples = [json.loads(line) for line in (folder / 'samples.jsonl').read_text().splitlines()]
    for view in manifest['views']:
        (folder / view['name']).mkdir()
        subprocess.run(['ffmpeg', '-v', 'error', '-threads', '1', '-i', str(folder / view['video']),
                        '-threads', '1', '-start_number', '0',
                        str(folder / view['name'] / '%08d.png')], check=True)
    for sample in samples:
        sample['file'] = f"{sample['view']}/{sample.pop('frame_index'):08d}.png"
        sample['sha256'] = hashlib.sha256((folder / sample['file']).read_bytes()).hexdigest()
    index = ''.join(json.dumps(sample) + '\n' for sample in samples).encode()
    (folder / 'samples.jsonl').write_bytes(index)
    if version == 2:
        for key in ('spectator_requested', 'samples_sha256', 'capture_sha256'):
            manifest.pop(key)
        for view in manifest['views']:
            view.pop('channel')
            view.pop('key')
        sealed = manifest
    else:
        manifest['samples_sha256'] = hashlib.sha256(index).hexdigest()
        capture = {**manifest, 'views': [{**view, 'video': None} for view in manifest['views']]}
        capture.pop('capture_sha256')
        write_json(folder / 'capture.json', capture)
        manifest['capture_sha256'] = hashlib.sha256((folder / 'capture.json').read_bytes()).hexdigest()
        sealed = {**capture, 'capture_sha256': manifest['capture_sha256']}
    write_json(folder / 'manifest.json', manifest)
    owner = unpack((evidence / 'evidence.msgpack').read_bytes())
    owner['verdict']['recording'] = sealed
    (evidence / 'evidence.msgpack').write_bytes(pack(owner))
    assert recording_status(evidence)['complete']
    frame = folder / samples[0]['file']
    if version == 3:
        frame.write_bytes(b'altered frame')
        assert not recording_status(evidence)['complete']
    frame.unlink()
    assert not recording_status(evidence)['complete']


def test_bridge_worker_deadline_reaps_process_and_owned_group(tmp_path, monkeypatch):
    import signal
    import subprocess
    from types import SimpleNamespace

    from rlebench2.task_harness import bridge_runtime

    waits, killed = [], []

    def wait(timeout=None):
        waits.append(timeout)
        if timeout is not None:
            raise subprocess.TimeoutExpired('worker', timeout)
        return -9

    process = SimpleNamespace(pid=12345, poll=lambda: None, wait=wait,
                              terminate=lambda: killed.append('terminate'),
                              kill=lambda: killed.append('kill'))
    monkeypatch.setattr(bridge_runtime.os, 'killpg', lambda pid, sig: killed.append((pid, sig)))
    log = (tmp_path / 'worker.log').open('wb')
    bridge_runtime.Worker(process, tmp_path, log).close()
    assert waits == [60, None]
    assert killed == ['terminate', 'kill', (12345, signal.SIGKILL)] and log.closed


def test_bridge_empty_verdict_is_not_complete_terminal_evidence(tmp_path):
    from rlebench2.recording import terminal_evidence_status

    (tmp_path / 'evidence.msgpack').write_bytes(pack({'verdict': {}}))
    result = terminal_evidence_status(tmp_path, tmp_path)
    assert result['available'] is True and result['complete'] is False


@pytest.mark.parametrize('backend', ['libero', 'robotwin', 'robodojo'])
@pytest.mark.parametrize('recording', [True, False])
def test_bridge_start_rejects_partial_instruction_and_enables_utf8(tmp_path, monkeypatch, backend, recording):
    from types import SimpleNamespace

    from rlebench2.task_harness import bridge_runtime
    from rlebench2.task_harness.coordinator import Coordinator

    def failed_worker(command, **kwargs):
        assert kwargs['env']['PYTHONUTF8'] == '1'
        assert ('--record' in command) == recording
        assert '--record-spectator' not in command
        assert '--defer-recording-encode' not in command
        directory = Path(command[command.index('--session-dir') + 1])
        directory.mkdir()
        (directory / 'instruction.md').touch()
        return SimpleNamespace(poll=lambda: 1)

    monkeypatch.setenv('PYTHONUTF8', '0')
    monkeypatch.setattr(bridge_runtime.subprocess, 'Popen', failed_worker)
    monkeypatch.setattr(bridge_runtime.Worker, 'close', lambda self: self.log.close())
    coordinator = Coordinator({'interpreter': 'python', 'runtime_root': str(tmp_path),
                               'recording': recording,
                               'episodes': [{'task': {'id': f'{backend}/test'}, 'yaml': 'task.yaml'}]}, tmp_path)
    with pytest.raises(RuntimeError, match='RoboBridge startup failed'):
        bridge_runtime.start(coordinator)
    assert coordinator.running is None


def test_recording_status_preserves_export_deadline(tmp_path, monkeypatch):
    from rlebench2 import recording

    folder = tmp_path / 'recording/episode-id'
    folder.mkdir(parents=True)
    (folder / 'manifest.json').write_text('{}')

    def expired(*args):
        raise TimeoutError('Evidence export exceeded deadline')

    monkeypatch.setattr(recording, 'bridge_recording_status', expired)
    with pytest.raises(TimeoutError, match='deadline'):
        recording.recording_status(tmp_path)


def test_corrupt_capture_still_excludes_v4_spools_from_evidence(tmp_path):
    import tarfile

    from rlebench2.recording import export_evidence

    episode = tmp_path / 'episode'
    folder = episode / 'evidence/recording/interrupted'
    folder.mkdir(parents=True)
    write_json(folder / 'manifest.json', {'schema': 'robobridge/recording/4', 'views': []})
    (folder / 'capture.json').write_text('truncated')
    (folder / 'samples.jsonl').touch()
    (folder / '00000000.png').write_bytes(b'frame')
    (folder / 'view-00.tmp.mp4').write_bytes(b'partial')
    (episode / 'evidence/failure.txt').write_text('Native failure details')
    out = tmp_path / 'out'
    out.mkdir()
    result = export_evidence(episode, out, recording=True)
    assert result['evidence']['complete'] and not result['recording']['complete']
    with tarfile.open(out / 'evidence.tar.gz') as archive:
        names = archive.getnames()
    assert 'episode/evidence/failure.txt' in names
    assert 'episode/evidence/recording/interrupted/capture.json' in names
    assert not any(name.endswith(('.png', '.tmp.mp4')) for name in names)


@pytest.mark.parametrize('filename', ['capture.json', 'manifest.json'])
def test_v4_metadata_read_preserves_real_export_deadline(tmp_path, monkeypatch, filename):
    import signal
    import time

    from rlebench2 import recording

    episode = tmp_path / 'episode'
    folder = episode / 'evidence/recording/interrupted'
    folder.mkdir(parents=True)
    for name in ('capture.json', 'manifest.json'):
        write_json(folder / name, {'schema': 'robobridge/recording/4', 'views': []})
    output = tmp_path / 'out'
    output.mkdir()
    original_read = recording.read_json

    def slow_read(path):
        if path == folder / filename:
            time.sleep(1)
        return original_read(path)

    monkeypatch.setattr(recording, 'terminal_evidence_status', lambda *a: {'complete': True})
    monkeypatch.setattr(recording, 'recording_status', lambda *a: {'complete': False})
    monkeypatch.setattr(recording, 'read_json', slow_read)
    previous = signal.getsignal(signal.SIGALRM)
    result = recording.export_evidence(episode, output, recording=True, timeout=.1)
    assert not result['evidence']['complete']
    assert 'TimeoutError' in result['evidence']['error']
    assert not (output / 'evidence.tar.gz').exists()
    assert signal.getsignal(signal.SIGALRM) == previous
    assert signal.getitimer(signal.ITIMER_REAL) == (0, 0)


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'), reason='Requires FFmpeg')
def test_partial_bridge_videos_are_archived_as_incomplete_diagnostics(tmp_path):
    import tarfile

    from rlebench2.recording import export_evidence

    evidence, folder = camera_evidence(tmp_path)
    sealed = (evidence / 'evidence.msgpack').read_bytes()
    capture = (folder / 'capture.json').read_bytes()
    manifest = json.loads((folder / 'manifest.json').read_text())
    view = manifest['views'][0]
    partial = folder / f"{view['name']}.partial.mp4"
    (folder / view['video']).rename(partial)
    view['video'] = None
    manifest.update(complete=False, error='Encoder interrupted')
    write_json(folder / 'manifest.json', manifest)
    (folder / 'encoder.log').write_text('Encoder interrupted\n')
    (folder / 'unlisted.partial.mp4').write_bytes(b'unrelated media')
    (folder / 'view-00.tmp.mp4').write_bytes(b'obsolete staging')
    (folder / 'spool.bin').write_bytes(b'raw buffer')
    (folder / '00000000.png').write_bytes(b'raw frame')
    output = tmp_path / 'out'
    output.mkdir()
    result = export_evidence(evidence.parent, output, recording=True)
    assert result['evidence']['complete']
    assert result['terminal_evidence']['complete']
    assert not result['recording']['complete'] and not result['recording']['video_available']
    assert result['recording']['partial_videos'] == [
        {'path': f'recording/episode-id/{partial.name}', 'bytes': partial.stat().st_size}]
    assert (evidence / 'evidence.msgpack').read_bytes() == sealed
    assert (folder / 'capture.json').read_bytes() == capture
    with tarfile.open(output / 'evidence.tar.gz') as archive:
        names = archive.getnames()
    prefix = 'episode/evidence/recording/episode-id/'
    assert prefix + partial.name in names and prefix + 'encoder.log' in names
    assert prefix + 'unlisted.partial.mp4' not in names
    assert not any(name.endswith(('.png', '.tmp.mp4', 'spool.bin')) for name in names)
