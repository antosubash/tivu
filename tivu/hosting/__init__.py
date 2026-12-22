"""tivu.hosting: build a FastAPI app from an explicit AppComposition.

This is the public API; the underscored modules beside it are private. Import
from ``tivu.hosting``, never from ``tivu.hosting._x``.
"""

from tivu.hosting._app import RouteContributor, TivuApp, create_app
from tivu.hosting._inject import CurrentContext, Inject, container_of
from tivu.hosting._middleware import RequestContextMiddleware

__all__ = [
    "CurrentContext",
    "Inject",
    "RequestContextMiddleware",
    "RouteContributor",
    "TivuApp",
    "container_of",
    "create_app",
]
