"""Tests for scripts/check_tivu_rules.py."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.check_tivu_rules import check_source

FORBIDDEN = frozenset({"users", "auth", "host"})
CORE_FILE = Path("tivu/core/_sample.py")
CONTEXT_FILE = Path("tivu/core/_context.py")
HOSTING_FILE = Path("tivu/hosting/_sample.py")
OUTSIDE_FILE = Path("modules/users/users/example.py")


def codes(path: Path, source: str) -> list[str]:
    return [v.code for v in check_source(path, source, FORBIDDEN)]


def test_clean_tivu_module_passes() -> None:
    source = """
from __future__ import annotations
import logging
from tivu.core._keys import Key

LOG = logging.getLogger(__name__)
TOKEN = Key("token", str)
ALLOWED = ("a", "b")
__all__ = ["TOKEN"]
"""
    assert codes(CORE_FILE, source) == []


def test_global_statement_is_rejected() -> None:
    source = "def f():\n    global x\n    x = 1\n"
    assert codes(CORE_FILE, source) == ["TIVU001"]


@pytest.mark.parametrize(
    "source",
    [
        "CACHE = {}\n",
        "ITEMS: list[str] = []\n",
        "SEEN = set()\n",
        "SERVICE = object()\n",
    ],
)
def test_module_level_mutable_state_is_rejected(source: str) -> None:
    assert codes(CORE_FILE, source) == ["TIVU002"]


def test_contextvar_only_allowed_in_context_file() -> None:
    source = 'from contextvars import ContextVar\n_v = ContextVar("v", default=None)\n'
    assert codes(CONTEXT_FILE, source) == []
    assert codes(CORE_FILE, source) == ["TIVU003"]


def test_contextvar_inside_function_is_rejected_everywhere() -> None:
    source = 'from contextvars import ContextVar\ndef make():\n    return ContextVar("v")\n'
    assert codes(CONTEXT_FILE, source) == ["TIVU003"]


@pytest.mark.parametrize(
    "source",
    [
        "from functools import cache\n@cache\ndef f(): return 1\n",
        "import functools\n@functools.lru_cache(maxsize=1)\ndef f(): return 1\n",
    ],
)
def test_cache_decorators_are_rejected(source: str) -> None:
    assert codes(CORE_FILE, source) == ["TIVU004"]


def test_mutable_class_attribute_is_rejected() -> None:
    source = "class Registry:\n    items = []\n"
    assert codes(CORE_FILE, source) == ["TIVU005"]


@pytest.mark.parametrize(
    "source",
    [
        "import simple_module_core\n",
        "from simple_module_hosting.boot import app_builder\n",
        "from users.models import User\n",
        "import host.main\n",
        'import importlib\nimportlib.import_module("simple_module_db")\n',
        'import importlib\nimportlib.import_module("auth.module")\n',
    ],
)
def test_forbidden_imports_are_rejected(source: str) -> None:
    assert codes(CORE_FILE, source) == ["TIVU006"]


def test_private_tivu_imports_allowed_within_same_subpackage_only() -> None:
    assert codes(CORE_FILE, "from tivu.core._keys import Key\n") == []
    assert codes(HOSTING_FILE, "from tivu.core import Key\n") == []
    assert codes(HOSTING_FILE, "from tivu.core._keys import Key\n") == ["TIVU007"]
    assert codes(OUTSIDE_FILE, "from tivu.core._container import Container\n") == ["TIVU007"]
    assert codes(OUTSIDE_FILE, "from tivu.core import _errors\n") == ["TIVU007"]


def test_suppression_requires_a_reason() -> None:
    assert codes(CORE_FILE, "CACHE = {}  # tivu: allow\n") == ["TIVU002"]
    assert codes(CORE_FILE, "CACHE = {}  # tivu: allow documented exception\n") == []
