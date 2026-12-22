"""RequestContext: the one piece of ambient, per-request state tivu allows.

Tenant, user, auth kind, token id and correlation id travel together in a single
immutable :class:`RequestContext`. It is bound by pipeline middleware (or a job
runner) with :func:`use_context` / :func:`bind_context` and read with
:func:`current_context`. This module holds tivu's only ``ContextVar``; the tivu
rules reject one anywhere else.
"""

from __future__ import annotations

from collections.abc import Generator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any


@dataclass(frozen=True, slots=True, kw_only=True)
class RequestContext:
    """Who and what the current request or job is about. Immutable.

    ``attributes`` carries extra values a module needs per request. They are
    frozen on construction; add more with :meth:`with_attributes`.
    """

    correlation_id: str = ""
    tenant_id: str | None = None
    user_id: str | None = None
    auth_kind: str | None = None
    token_id: str | None = None
    attributes: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "attributes", MappingProxyType(dict(self.attributes)))

    def evolve(self, **changes: Any) -> RequestContext:
        """Return a copy with the given fields replaced."""
        return replace(self, **changes)

    def with_attributes(self, **attributes: object) -> RequestContext:
        """Return a copy with ``attributes`` merged over the existing ones."""
        return replace(self, attributes={**self.attributes, **attributes})


_current: ContextVar[RequestContext | None] = ContextVar("tivu_request_context", default=None)


def current_context() -> RequestContext:
    """Return the bound context, or an empty one outside any request or job."""
    ctx = _current.get()
    return ctx if ctx is not None else RequestContext()


def has_context() -> bool:
    """True when a context is bound in the current task or thread."""
    return _current.get() is not None


@contextmanager
def use_context(ctx: RequestContext) -> Generator[RequestContext]:
    """Bind ``ctx`` for the duration of the ``with`` block, then restore the previous one."""
    token = _current.set(ctx)
    try:
        yield ctx
    finally:
        _current.reset(token)


@contextmanager
def bind_context(**changes: Any) -> Generator[RequestContext]:
    """Layer field changes over the current context for the ``with`` block.

    Used by middleware further down the pipeline, for example to add the tenant
    once it is resolved: ``with bind_context(tenant_id=tenant.id): ...``.
    """
    with use_context(current_context().evolve(**changes)) as ctx:
        yield ctx
