import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tracetonne.registry import Registry  # noqa: E402
from tracetonne.sample import load_case  # noqa: E402


@pytest.fixture(scope="session")
def reg():
    return Registry()


@pytest.fixture
def demo():
    return load_case()
