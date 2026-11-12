from pathlib import Path

import pytest

from rlebench2.family_loader import load

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def family():
    return load(ROOT, "task01")

