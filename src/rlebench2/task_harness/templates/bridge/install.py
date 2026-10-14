"""Prepare pinned standalone native checkouts and export their task inventory."""

import json
import os
import subprocess
import sys
from pathlib import Path

import yaml
from robobridge.catalog import discover
from robobridge.provisioning import prepare
from robobridge.sources import patches, selected

root = Path('/opt/robobridge')
backend = sys.argv[1]
if sys.argv[-1] == "sources":
    for item in selected(root, [backend]).values():
        path = root / item['path']
        path.mkdir(parents=True, exist_ok=True)
        def git(*args):
            subprocess.run(['git', '-C', str(path), *args], check=True,
                           env={**os.environ, 'GIT_LFS_SKIP_SMUDGE': '1'})
        git('init')
        git('remote', 'add', 'origin', item['url'])
        git('fetch', '--depth=1', 'origin', item['revision'])
        git('checkout', '--detach', 'FETCH_HEAD')
        for patch in patches(root, item):
            git('apply', str(patch))
    raise SystemExit(0)
if backend == "robotwin":
    # Image builds have no GPU; still compile native point-cloud CUDA operators.
    os.environ["FORCE_CUDA"] = "1"
report = prepare(root, backend)
if not report['ready_for_boot']:
    raise RuntimeError(report)
prefix = root / '.venv-sim' / backend
Path('/opt/sim-env').symlink_to(prefix, target_is_directory=True)
output = Path('/opt/rlebench-export')
(output / 'source/tasks').mkdir(parents=True)
(output / 'catalog').mkdir()
for i, task in enumerate(discover(root, backend)):
    target = output / 'source/tasks' / f'{i:04d}'
    target.mkdir()
    (target / 'task.yaml').write_text(yaml.safe_dump({
        'id': task['id'], 'seed': 0, 'backend_kwargs': task['backend_kwargs']}))
(output / 'preparation.json').write_text(json.dumps(report, indent=2))
(output / 'catalog/inventory.json').write_text(json.dumps(discover(root, backend), indent=2))
