"""RoboBridge catalog validation without importing simulator dependencies."""

import shutil
from pathlib import Path

import yaml

from .benchmark_config import Benchmark
from .instructions import validate_bindings


def inventory(source):
    from robobridge.tasks import validate

    result = {}
    for path in sorted(Path(source).rglob('task.yaml')):
        task = validate(yaml.safe_load(path.read_text()))
        if task['id'] in result:
            raise ValueError(f"Duplicate task ID: {task['id']}")
        result[task['id']] = task, path
    return result


def catalog(source, benchmark, identifiers=None):
    available = inventory(source)
    for field in ('task_step_limits', 'task_seeds', 'instruction_overrides', 'instruction_bindings'):
        if set(getattr(benchmark.protocol, field)) - available.keys():
            raise ValueError(f'Unknown task in {field}')
    for task, _ in available.values():
        if task['id'].split('/')[0] != benchmark.backend:
            raise ValueError('Catalog backend mismatch')
        bindings = benchmark.protocol.instruction_bindings.get(task['id'], {})
        validate_bindings(task['instruction'], bindings)
        # RoboBridge binds placeholders by name before publishing the instruction.
        if any(path != name for name, path in bindings.items()):
            raise ValueError(f"RoboBridge placeholders must bind to their own names: {task['id']}")
    selected = identifiers if identifiers is not None else benchmark.selection
    if selected != 'all' and set(selected) - available.keys():
        raise ValueError('Unknown task selection')
    return [entry for key, entry in available.items() if selected == 'all' or key in selected]


def configuration(directory, backend, path=None):
    benchmark = Benchmark.load(path or Path(directory) / 'manifest.yaml', backend)
    if benchmark.provider != 'robobridge':
        raise ValueError('Native families require provider: robobridge')
    catalog(Path(directory) / 'catalog', benchmark)
    return benchmark


def native_identity(task):
    backend = task['id'].split('/')[0]
    kw = task['backend_kwargs']
    return (backend, kw['suite'], kw['task_id']) if backend == 'libero' else (backend, kw['task_name'])


def validate_tasks(directory, available):
    owned = inventory(Path(directory) / 'catalog')
    supported = {native_identity(task) for task, _ in inventory(available).values()}
    for task, _ in owned.values():
        if native_identity(task) not in supported:
            raise ValueError(f"Prepared RoboBridge does not support {task['id']}")
    configuration(directory, next(iter(owned.values()))[0]['id'].split('/')[0])
    return owned


def prepare_tasks(directory, output, *, available):
    validate_tasks(directory, available)
    target = Path(output) / 'source/tasks'
    shutil.copytree(Path(directory) / 'catalog', target)
    return {'source': str(target)}
