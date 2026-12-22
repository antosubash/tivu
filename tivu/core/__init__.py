"""tivu.core: composition, services and request context. Standard library only.

This is the public API; the underscored modules beside it are private and may
change without notice. Import from ``tivu.core``, never from ``tivu.core._x``.
"""

from tivu.core._composition import AppComposition, compose
from tivu.core._container import Closer, Container, Factory, Resolver, ServiceCollection
from tivu.core._context import (
    RequestContext,
    bind_context,
    current_context,
    has_context,
    use_context,
)
from tivu.core._errors import (
    CompositionError,
    ContainerClosedError,
    DuplicateServiceError,
    MissingServiceError,
    ServiceCycleError,
    TivuError,
)
from tivu.core._keys import Key, ServiceKey
from tivu.core._module import Module, ModuleMeta

__all__ = [
    "AppComposition",
    "Closer",
    "CompositionError",
    "Container",
    "ContainerClosedError",
    "DuplicateServiceError",
    "Factory",
    "Key",
    "MissingServiceError",
    "Module",
    "ModuleMeta",
    "RequestContext",
    "Resolver",
    "ServiceCollection",
    "ServiceCycleError",
    "ServiceKey",
    "TivuError",
    "bind_context",
    "compose",
    "current_context",
    "has_context",
    "use_context",
]
