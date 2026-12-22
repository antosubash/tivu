"""FastAPI dependencies that read from the app's container and the request context."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Depends
from starlette.requests import HTTPConnection

from tivu.core import Container, RequestContext, ServiceKey, current_context
from tivu.hosting._app import TivuApp


def container_of(connection: HTTPConnection) -> Container:
    """Return the container of the app serving ``connection``."""
    app = connection.app
    if not isinstance(app, TivuApp):
        raise RuntimeError("tivu dependencies need an app built by tivu.hosting.create_app()")
    return app.container


def Inject[T](key: ServiceKey[T]) -> Any:  # noqa: N802 - mirrors FastAPI's Depends
    """Depend on a service from the app's container.

    Use it the way you use ``Depends``::

        @router.get("/users")
        async def list_users(users: Annotated[UserService, Inject(UserService)]): ...
    """

    def resolve(connection: HTTPConnection) -> T:
        return container_of(connection).get(key)

    return Depends(resolve)


def _request_context() -> RequestContext:
    return current_context()


CurrentContext = Annotated[RequestContext, Depends(_request_context)]
"""Endpoint parameter type for the bound :class:`~tivu.core.RequestContext`."""
