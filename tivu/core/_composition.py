"""AppComposition: the explicit, validated, ordered list of modules an app runs."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from tivu.core._errors import CompositionError
from tivu.core._module import Module, ModuleMeta


@dataclass(frozen=True, slots=True)
class AppComposition:
    """The modules an app is made of, validated and sorted by dependency.

    Build it with :func:`compose` (or the constructor). Construction fails with
    :class:`CompositionError` on a duplicate name, a missing required dependency
    or a dependency cycle. ``modules`` is then in start order: dependencies
    first, otherwise the order you listed them.

    The same composition object is meant to be imported by every process (web,
    worker, CLI, migrations) so they all run the same modules.
    """

    modules: tuple[Module, ...]

    def __post_init__(self) -> None:
        modules = tuple(self.modules)
        _check_modules(modules)
        object.__setattr__(self, "modules", _start_order(modules))

    def names(self) -> tuple[str, ...]:
        """Module names in start order."""
        return tuple(m.name for m in self.modules)

    def get(self, name: str) -> Module:
        """Return the module called ``name``; raise :class:`CompositionError` if absent."""
        for module in self.modules:
            if module.name == name:
                return module
        raise CompositionError(f"no module named {name!r} in this composition")

    def select(self, enabled: Iterable[str]) -> AppComposition:
        """Return a composition with only the ``enabled`` modules (names, case-insensitive).

        Unknown names and enabled modules whose required dependency is not
        enabled raise :class:`CompositionError`.
        """
        wanted = {name.strip().lower() for name in enabled if name.strip()}
        unknown = sorted(wanted - set(self.names()))
        if unknown:
            raise CompositionError(f"cannot enable unknown modules {unknown}")
        return AppComposition(tuple(m for m in self.modules if m.name in wanted))

    def __contains__(self, name: object) -> bool:
        return any(m.name == name for m in self.modules)

    def __iter__(self) -> Iterator[Module]:
        return iter(self.modules)

    def __len__(self) -> int:
        return len(self.modules)


def compose(*modules: Module) -> AppComposition:
    """Build an :class:`AppComposition` from module instances, in the order given."""
    return AppComposition(modules)


def _check_modules(modules: tuple[Module, ...]) -> None:
    seen: dict[str, Module] = {}
    for module in modules:
        if not isinstance(module, Module):
            raise CompositionError(f"{module!r} is not a tivu.core.Module instance")
        meta = getattr(type(module), "meta", None)
        if not isinstance(meta, ModuleMeta):
            raise CompositionError(f"{type(module).__qualname__} has no ModuleMeta `meta`")
        if meta.name in seen:
            raise CompositionError(
                f"module name {meta.name!r} is used by both {seen[meta.name]!r} and {module!r}"
            )
        seen[meta.name] = module
    for module in modules:
        missing = [dep for dep in module.meta.depends_on if dep not in seen]
        if missing:
            raise CompositionError(
                f"module {module.name!r} depends on {missing}, which are not in the composition"
            )


def _start_order(modules: tuple[Module, ...]) -> tuple[Module, ...]:
    """Stable topological sort: dependencies first, ties broken by listed order."""
    position = {m.name: i for i, m in enumerate(modules)}
    pending: dict[str, tuple[str, ...]] = {
        m.name: tuple(
            dep for dep in (*m.meta.depends_on, *m.meta.optional_depends_on) if dep in position
        )
        for m in modules
    }
    started: set[str] = set()
    ordered: list[Module] = []
    while pending:
        ready = [name for name, deps in pending.items() if started.issuperset(deps)]
        if not ready:
            raise CompositionError(f"module dependency cycle among {sorted(pending)}")
        name = min(ready, key=position.__getitem__)
        ordered.append(modules[position[name]])
        started.add(name)
        del pending[name]
    return tuple(ordered)
