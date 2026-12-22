"""The module contract: what a feature module declares and what it may contribute."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar

if TYPE_CHECKING:
    from tivu.core._container import Container, ServiceCollection


def _check_name(name: str, *, what: str) -> None:
    if not name.isidentifier() or name != name.lower() or not name.isascii():
        raise ValueError(f"{what} must be a lowercase ASCII identifier, got {name!r}")


@dataclass(frozen=True, slots=True, kw_only=True)
class ModuleMeta:
    """Static facts about a module.

    ``depends_on`` names modules that must be in the same composition and start
    first. ``optional_depends_on`` only affects ordering: when the named module is
    present it starts first, and when it is absent nothing fails.
    """

    name: str
    depends_on: tuple[str, ...] = ()
    optional_depends_on: tuple[str, ...] = ()
    version: str = "0.0.0"

    def __post_init__(self) -> None:
        _check_name(self.name, what="module name")
        for dep in (*self.depends_on, *self.optional_depends_on):
            _check_name(dep, what=f"dependency of {self.name!r}")
        if self.name in self.depends_on or self.name in self.optional_depends_on:
            raise ValueError(f"module {self.name!r} cannot depend on itself")
        both = sorted(set(self.depends_on) & set(self.optional_depends_on))
        if both:
            raise ValueError(f"module {self.name!r} lists {both} as both required and optional")


class Module:
    """Base class for tivu modules.

    Subclasses set ``meta`` and override only the hooks they need. The host
    creates module instances and lists them in an
    :class:`~tivu.core.AppComposition`. A module never discovers other modules
    and never keeps state outside its own instance or the container.

    Route registration is a hosting concern; see
    :class:`tivu.hosting.RouteContributor`.
    """

    meta: ClassVar[ModuleMeta]

    @property
    def name(self) -> str:
        """The module's unique name, from ``meta``."""
        return self.meta.name

    def configure_services(self, services: ServiceCollection) -> None:
        """Register this module's services. Runs once, before the container is built."""

    async def on_startup(self, container: Container) -> None:
        """Run after the container is built, in dependency order."""

    async def on_shutdown(self, container: Container) -> None:
        """Run at shutdown, in reverse dependency order."""

    def __repr__(self) -> str:
        meta = getattr(type(self), "meta", None)
        label = meta.name if isinstance(meta, ModuleMeta) else "?"
        return f"<{type(self).__name__} {label!r}>"
