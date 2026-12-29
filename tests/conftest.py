import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def no_systemd_scopes(monkeypatch, request):
    """Commands read the same on every machine; tests/test_scope.py tests scopes itself."""
    from agent_desk import scope

    if request.module.__name__ != "test_scope":
        monkeypatch.setattr(scope, "available", lambda: False)
