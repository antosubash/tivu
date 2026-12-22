"""Enforce tivu's architecture rules with an AST scan.

Inside the tivu package (``tivu/``):

* TIVU001  no ``global`` statements.
* TIVU002  no module-level mutable state: no list/dict/set literals or
           comprehensions, and no calls other than the immutable constructors
           in ``ALLOWED_MODULE_CALLS`` (``__all__`` is exempt).
* TIVU003  ``ContextVar`` only in ``tivu/core/_context.py`` (the one RequestContext).
* TIVU004  no ``functools.cache`` / ``lru_cache`` (hidden process-wide singletons).
* TIVU005  no mutable list/dict/set literals in class bodies (shared by all instances).
* TIVU006  no imports of ``simple_module_*`` packages, feature modules or the host,
           including ``importlib.import_module("...")`` with a literal name.

Everywhere in the repository:

* TIVU007  an underscored tivu module or name (``tivu.core._container``,
           ``from tivu.core import _x``) may only be imported from inside that
           same tivu subpackage. Everyone else uses the public facade.

Suppress a single line with ``# tivu: allow <reason>``; the reason is required.

Usage:
    uv run python scripts/check_tivu_rules.py
"""

from __future__ import annotations

import argparse
import ast
import subprocess
import sys
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

TIVU_SOURCE = Path("tivu")
CONTEXT_FILE = TIVU_SOURCE / "core" / "_context.py"
ALLOWED_MODULE_CALLS = frozenset(
    {
        "Key",
        "NewType",
        "ParamSpec",
        "TypeVar",
        "TypeVarTuple",
        "frozenset",
        "getLogger",
        "logging.getLogger",
        "MappingProxyType",
        "tuple",
    }
)
CACHE_DECORATORS = frozenset({"cache", "lru_cache", "functools.cache", "functools.lru_cache"})
MUTABLE_NODES = (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)
SUPPRESS_MARKER = "# tivu: allow"


@dataclass(frozen=True, slots=True)
class Violation:
    path: Path
    line: int
    code: str
    message: str

    def render(self) -> str:
        return f"{self.path.as_posix()}:{self.line}: {self.code} {self.message}"


def dotted_name(node: ast.expr) -> str:
    """Return ``a.b.c`` for a Name/Attribute chain, or '' for anything else."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = dotted_name(node.value)
        return f"{base}.{node.attr}" if base else ""
    return ""


def is_private(segment: str) -> bool:
    return segment.startswith("_") and not (segment.startswith("__") and segment.endswith("__"))


def module_name_for(path: Path) -> str | None:
    """Return the dotted module name of a file inside the tivu package, else None."""
    if not path.is_relative_to(TIVU_SOURCE):
        return None
    parts = list(path.with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def resolve_relative(module: str | None, level: int, current: str | None, is_pkg: bool) -> str:
    if level == 0 or current is None:
        return module or ""
    base = current.split(".") if is_pkg else current.split(".")[:-1]
    base = base[: len(base) - (level - 1)] if level > 1 else base
    return ".".join([*base, module] if module else base)


def tivu_subpackage(module: str) -> str | None:
    parts = module.split(".")
    return ".".join(parts[:2]) if parts[0] == "tivu" and len(parts) > 1 else None


def imported_modules(
    tree: ast.Module, current: str | None, is_pkg: bool
) -> Iterator[tuple[int, str, list[str]]]:
    """Yield (line, absolute module, imported names) for every import in ``tree``."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name, []
        elif isinstance(node, ast.ImportFrom):
            target = resolve_relative(node.module, node.level, current, is_pkg)
            yield node.lineno, target, [a.name for a in node.names]


def check_private_imports(path: Path, tree: ast.Module) -> Iterator[Violation]:
    """TIVU007: underscored tivu modules/names only from inside the same subpackage."""
    current = module_name_for(path)
    is_pkg = path.name == "__init__.py"
    own_sub = tivu_subpackage(current) if current else None
    for line, target, names in imported_modules(tree, current, is_pkg):
        if not target.startswith("tivu"):
            continue
        parts = target.split(".")
        private = any(is_private(p) for p in parts) or any(is_private(n) for n in names)
        if private and tivu_subpackage(target) != own_sub:
            yield Violation(
                path, line, "TIVU007", f"private tivu import {target!r}; use the public facade"
            )


def module_level_statements(body: Iterable[ast.stmt]) -> Iterator[ast.stmt]:
    """Statements executed at import time, descending into if/try/with but not defs."""
    for stmt in body:
        yield stmt
        if isinstance(stmt, ast.If | ast.With | ast.For | ast.While):
            yield from module_level_statements(stmt.body)
            yield from module_level_statements(
                stmt.orelse if not isinstance(stmt, ast.With) else []
            )
        elif isinstance(stmt, ast.Try):
            for block in (stmt.body, stmt.orelse, stmt.finalbody):
                yield from module_level_statements(block)
            for handler in stmt.handlers:
                yield from module_level_statements(handler.body)


def assignment_parts(stmt: ast.stmt) -> tuple[list[ast.expr], ast.expr | None]:
    if isinstance(stmt, ast.Assign):
        return stmt.targets, stmt.value
    if isinstance(stmt, ast.AnnAssign | ast.AugAssign):
        return [stmt.target], stmt.value
    return [], None


def check_module_state(path: Path, tree: ast.Module) -> Iterator[Violation]:
    """TIVU002/TIVU003 at module level, TIVU005 in class bodies."""
    is_context_file = path == CONTEXT_FILE
    for stmt in module_level_statements(tree.body):
        targets, value = assignment_parts(stmt)
        if value is None or any(dotted_name(t) == "__all__" for t in targets):
            continue
        if isinstance(value, MUTABLE_NODES):
            yield Violation(path, stmt.lineno, "TIVU002", "module-level mutable container")
        elif isinstance(value, ast.Call):
            callee = dotted_name(value.func)
            if callee.rsplit(".", 1)[-1] == "ContextVar":
                if not is_context_file:
                    yield Violation(
                        path, stmt.lineno, "TIVU003", "ContextVar outside tivu/core/_context.py"
                    )
            elif callee not in ALLOWED_MODULE_CALLS:
                yield Violation(
                    path,
                    stmt.lineno,
                    "TIVU002",
                    f"module-level instance from {callee or 'a call'}()",
                )
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for stmt in node.body:
                _targets, value = assignment_parts(stmt)
                if isinstance(value, MUTABLE_NODES):
                    yield Violation(
                        path, stmt.lineno, "TIVU005", f"mutable class attribute in {node.name}"
                    )


def check_functions(path: Path, tree: ast.Module) -> Iterator[Violation]:
    """TIVU001 global statements, TIVU003 nested ContextVar, TIVU004 cache decorators."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Global):
            yield Violation(
                path, node.lineno, "TIVU001", f"global statement ({', '.join(node.names)})"
            )
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            for deco in node.decorator_list:
                target = deco.func if isinstance(deco, ast.Call) else deco
                if dotted_name(target) in CACHE_DECORATORS:
                    yield Violation(
                        path, deco.lineno, "TIVU004", f"cache decorator on {node.name}()"
                    )
            for inner in ast.walk(node):
                if isinstance(inner, ast.Call) and dotted_name(inner.func).endswith("ContextVar"):
                    yield Violation(
                        path, inner.lineno, "TIVU003", "ContextVar created inside a function"
                    )


def check_forbidden_imports(
    path: Path, tree: ast.Module, forbidden: frozenset[str]
) -> Iterator[Violation]:
    """TIVU006: tivu must not depend on legacy packages, feature modules or a host."""
    current = module_name_for(path)
    is_pkg = path.name == "__init__.py"

    def banned(name: str) -> bool:
        top = name.split(".", 1)[0]
        return top.startswith("simple_module_") or top in forbidden

    for line, target, _names in imported_modules(tree, current, is_pkg):
        if banned(target):
            yield Violation(path, line, "TIVU006", f"tivu must not import {target!r}")
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and dotted_name(node.func).rsplit(".", 1)[-1] in {"import_module", "__import__"}
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
            and banned(node.args[0].value)
        ):
            yield Violation(
                path, node.lineno, "TIVU006", f"tivu must not import {node.args[0].value!r}"
            )


def suppressed(lines: Sequence[str], violation: Violation) -> bool:
    if not 0 < violation.line <= len(lines):
        return False
    _, marker, reason = lines[violation.line - 1].partition(SUPPRESS_MARKER)
    return bool(marker) and bool(reason.strip())


def check_source(path: Path, text: str, forbidden: frozenset[str]) -> list[Violation]:
    """Return the violations in ``text``; the repo-relative ``path`` picks the rules."""
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError as exc:
        return [Violation(path, exc.lineno or 0, "TIVU000", f"cannot parse: {exc.msg}")]
    found = list(check_private_imports(path, tree))
    if path.is_relative_to(TIVU_SOURCE):
        found += check_module_state(path, tree)
        found += check_functions(path, tree)
        found += check_forbidden_imports(path, tree, forbidden)
    lines = text.splitlines()
    return [v for v in found if not suppressed(lines, v)]


def feature_module_names(root: Path) -> frozenset[str]:
    """Import names of any feature modules (``modules/<name>/pyproject.toml``) plus host."""
    names = {"host", "host_cli"}
    modules_dir = root / "modules"
    if modules_dir.is_dir():
        names.update(p.name for p in modules_dir.iterdir() if (p / "pyproject.toml").is_file())
    return frozenset(names)


def candidate_files(root: Path) -> list[Path]:
    """Tracked plus untracked-but-not-ignored ``.py`` files, relative to ``root``."""
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "*.py"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    paths = [Path(line) for line in result.stdout.splitlines() if line]
    return [p for p in paths if (root / p).is_file()]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="repo root (default: cwd)")
    args = parser.parse_args(argv)
    root: Path = args.root
    forbidden = feature_module_names(root)
    violations = [
        violation
        for rel in candidate_files(root)
        for violation in check_source(rel, (root / rel).read_text(encoding="utf-8"), forbidden)
    ]
    if not violations:
        print("OK: tivu rules hold.")
        return 0
    print(f"FAIL: {len(violations)} tivu rule violation(s):")
    for v in sorted(violations, key=lambda v: (v.path.as_posix(), v.line)):
        print(f"  {v.render()}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
