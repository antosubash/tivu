"""Errors raised by tivu's composition and container."""

from __future__ import annotations

from tivu.core._keys import Key


def describe_key(key: object) -> str:
    """Return a readable name for a service key (a type or a :class:`Key`)."""
    if isinstance(key, Key):
        return repr(key)
    if isinstance(key, type):
        return f"{key.__module__}.{key.__qualname__}"
    return repr(key)


class TivuError(Exception):
    """Base class for every error tivu raises on purpose."""


class CompositionError(TivuError):
    """The module list is invalid: a duplicate name, a missing dependency or a cycle."""


class DuplicateServiceError(TivuError):
    """A service key was registered twice."""

    def __init__(self, key: object) -> None:
        super().__init__(f"service {describe_key(key)} is already registered")
        self.key = key


class MissingServiceError(TivuError, LookupError):
    """A service key was requested but never registered."""

    def __init__(self, key: object, *, requested_by: object | None = None) -> None:
        message = f"service {describe_key(key)} is not registered"
        if requested_by is not None:
            message += f" (needed by {describe_key(requested_by)})"
        super().__init__(message)
        self.key = key
        self.requested_by = requested_by


class ServiceCycleError(TivuError):
    """Service factories depend on each other in a loop."""

    def __init__(self, path: tuple[object, ...]) -> None:
        chain = " -> ".join(describe_key(k) for k in path)
        super().__init__(f"service dependency cycle: {chain}")
        self.path = path


class ContainerClosedError(TivuError):
    """The container was used after :meth:`tivu.core.Container.aclose`."""
