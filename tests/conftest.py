from pathlib import Path

import pytest

from rlebench2.families import load

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def family():
    return load(ROOT, "task01")


@pytest.fixture
def roboenv_project():
    import os

    path = Path(os.environ.get("ROBOENV_PROJECT", ROOT.parent / "harness/RoboEnv"))
    if not (path / "tests/fixtures/native-toy").is_dir():
        pytest.skip("RoboEnv checkout is required for native CPU integration")
    return path.resolve()
