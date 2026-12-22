"""The service container: a write-once ServiceCollection and an immutable Container.

This replaces ``app.state`` as a service locator. Every service an app uses is
registered once, built once by :meth:`ServiceCollection.build`, and read through
the resulting :class:`Container`. Nothing is stored at module level.
"""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Protocol, cast

from tivu.core._errors import (
    ContainerClosedError,
    DuplicateServiceError,
    MissingServiceError,
    ServiceCycleError,
    TivuError,
)
from tivu.core._keys import ServiceKey


class Resolver(Protocol):
    """What a service factory receives: read access to other services."""

    def get[T](self, key: ServiceKey[T]) -> T: ...

    def get_optional[T](self, key: ServiceKey[T]) -> T | None: ...


type Factory[T] = Callable[[Resolver], T]
type Closer[T] = Callable[[T], Awaitable[None] | None]


@dataclass(frozen=True, slots=True)
class _Registration:
    factory: Factory[Any]
    close: Closer[Any] | None


class ServiceCollection:
    """Collects service registrations, then builds one :class:`Container`.

    Register with :meth:`add_instance` (a ready object) or :meth:`add_factory`
    (built from other services). A key may be registered only once. ``close``
    runs when the container is closed, in reverse build order, and may be async.
    """

    __slots__ = ("_built", "_registrations")

    def __init__(self) -> None:
        self._registrations: dict[object, _Registration] = {}
        self._built = False

    def add_instance[T](
        self, key: ServiceKey[T], value: T, *, close: Closer[T] | None = None
    ) -> None:
        """Register an already-built service."""
        self.add_factory(key, lambda _resolver: value, close=close)

    def add_factory[T](
        self, key: ServiceKey[T], factory: Factory[T], *, close: Closer[T] | None = None
    ) -> None:
        """Register a service built from other services when the container is built."""
        if self._built:
            raise TivuError("cannot register services after build()")
        if key in self._registrations:
            raise DuplicateServiceError(key)
        self._registrations[key] = _Registration(factory=factory, close=close)

    def __contains__(self, key: object) -> bool:
        return key in self._registrations

    def build(self) -> Container:
        """Build every registered service, in dependency order, exactly once.

        Raises :class:`MissingServiceError` or :class:`ServiceCycleError` on bad
        wiring. Can only be called once per collection.
        """
        if self._built:
            raise TivuError("build() was already called on this ServiceCollection")
        self._built = True
        return _Builder(self._registrations).build()


class _Builder:
    """Resolves factories recursively, detecting cycles. Lives only during build()."""

    __slots__ = ("_built", "_closers", "_registrations", "_stack")

    def __init__(self, registrations: Mapping[object, _Registration]) -> None:
        self._registrations = registrations
        self._built: dict[object, object] = {}
        self._closers: list[tuple[object, Closer[Any]]] = []
        self._stack: list[object] = []

    def get[T](self, key: ServiceKey[T]) -> T:
        return cast(T, self._resolve(key))

    def _resolve(self, key: object) -> object:
        if key in self._built:
            return self._built[key]
        registration = self._registrations.get(key)
        if registration is None:
            requested_by = self._stack[-1] if self._stack else None
            raise MissingServiceError(key, requested_by=requested_by)
        if key in self._stack:
            start = self._stack.index(key)
            raise ServiceCycleError((*self._stack[start:], key))
        self._stack.append(key)
        try:
            value = registration.factory(self)
        finally:
            self._stack.pop()
        self._built[key] = value
        if registration.close is not None:
            self._closers.append((value, registration.close))
        return value

    def get_optional[T](self, key: ServiceKey[T]) -> T | None:
        return self.get(key) if key in self._registrations else None

    def build(self) -> Container:
        for key in self._registrations:
            self._resolve(key)
        return Container(self._built, self._closers)


class Container:
    """Read-only access to an app's services.

    Built by :meth:`ServiceCollection.build`; owned by one app (or one worker or
    CLI process). Close it with :meth:`aclose` when that owner shuts down.
    """

    __slots__ = ("_closed", "_closers", "_services")

    def __init__(
        self,
        services: Mapping[object, object],
        closers: Iterable[tuple[object, Closer[Any]]] = (),
    ) -> None:
        self._services: Mapping[object, object] = MappingProxyType(dict(services))
        self._closers: tuple[tuple[object, Closer[Any]], ...] = tuple(closers)
        self._closed = False

    @property
    def closed(self) -> bool:
        """True once :meth:`aclose` has run."""
        return self._closed

    def get[T](self, key: ServiceKey[T]) -> T:
        """Return the service for ``key``; raise :class:`MissingServiceError` if absent."""
        if self._closed:
            raise ContainerClosedError("this container has been closed")
        try:
            return cast(T, self._services[key])
        except KeyError:
            raise MissingServiceError(key) from None

    def get_optional[T](self, key: ServiceKey[T]) -> T | None:
        """Return the service for ``key``, or None when it was never registered."""
        return self.get(key) if key in self._services else None

    def __contains__(self, key: object) -> bool:
        return key in self._services

    def keys(self) -> tuple[object, ...]:
        """Every registered key, in build order."""
        return tuple(self._services)

    async def aclose(self) -> None:
        """Run every ``close`` callback in reverse build order. Safe to call twice.

        All callbacks run even if some fail; failures are raised together as an
        :class:`ExceptionGroup`.
        """
        if self._closed:
            return
        self._closed = True
        errors: list[Exception] = []
        for value, close in reversed(self._closers):
            try:
                result = close(value)
                if inspect.isawaitable(result):
                    await result
            except Exception as exc:
                errors.append(exc)
        if errors:
            raise ExceptionGroup("errors while closing tivu services", errors)
