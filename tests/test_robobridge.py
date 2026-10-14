"""Native family contracts and owner evidence, independent of GPU dependencies."""

import copy
import json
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
    assert benchmark.protocol.task_seeds == previous['protocol'].get('task_seeds', {})
    expected_protocol = copy.deepcopy(previous['protocol'])
    expected_environment = copy.deepcopy(previous['environment'])
    if new == 8:
        expected_environment['max_steps'] -= 5
        expected_protocol['task_step_limits'] = {
            task_id: limit - 5 for task_id, limit in expected_protocol['task_step_limits'].items()}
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
    family.validate_task(generated)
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
    native = {'control_steps': 1, 'horizon': 2, 'done': success, 'success': success}
    task = {'id': 'libero/example', 'seed': 0, 'instruction': 'Move.',
            'backend_kwargs': {'suite': 'libero_10', 'task_id': 0, 'max_steps': 2}}
    verdict = {'episode_id': 'session', 'valid': True, 'phase': 'terminal' if success else 'active',
               'action_calls': 1, 'native': native}
    events = [
        {'kind': 'reset_requested', 'seed': 0, 'options': {}},
        {'kind': 'initialized', 'native_status': {**native, 'control_steps': 0}},
        {'kind': 'action_requested', 'call': 1, 'action': np.zeros(7)},
        {'kind': 'action_completed', 'call': 1, 'native_status': native},
        {'kind': 'finalized', 'verdict': verdict},
    ]
    for event in events:
        event['episode_id'] = 'session'
    evidence = {'config': task, 'sources': {'sources': {'pinned': 'revision'}},
                'resolved_config': {'horizon': 2, 'backend_kwargs': task['backend_kwargs']},
                'specification': {'task_id': task['id'], 'episode_id': 'session'},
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


@pytest.mark.parametrize('damage', ['seed', 'limit', 'failed', 'pending', 'reset', 'unstable',
                                   'journal', 'truncated', 'sources', 'terminal'])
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


def test_robobridge_recording_exports_videos_without_frames(tmp_path):
    import tarfile

    from rlebench2.recording import export_evidence

    folder = tmp_path / 'evidence/recording/episode-id'
    (folder / 'view-00').mkdir(parents=True)
    (folder / 'view-00/00000000.png').write_bytes(b'png')
    (folder / 'view-00.mp4').write_bytes(b'video')
    write_json(folder / 'manifest.json', {
        'schema': 'robobridge/recording/2', 'episode_id': 'episode-id', 'complete': True,
        'views': [{'name': 'view-00', 'observation_path': 'agentview_image', 'fps': 20.0,
                   'frame_count': 1, 'video': 'view-00.mp4'}]})
    out = tmp_path / 'out'
    out.mkdir()
    result = export_evidence(tmp_path, out, recording=True)
    assert result['recording']['complete'] is True
    assert result['recording']['videos'][0]['path'] == 'recording/episode-id/view-00.mp4'
    with tarfile.open(out / 'evidence.tar.gz') as archive:
        names = archive.getnames()
    assert 'episode/evidence/recording/episode-id/view-00.mp4' in names
    assert not any(name.endswith('.png') for name in names)
