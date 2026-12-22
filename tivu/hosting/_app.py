"""create_app: the composition root that turns an AppComposition into a FastAPI app."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any, Protocol, runtime_checkable

from fastapi import APIRouter, FastAPI

from tivu.core import AppComposition, Container, Module, ServiceCollection
from tivu.hosting._middleware import RequestContextMiddleware


@runtime_checkable
class RouteContributor(Protocol):
    """A module that adds HTTP routes.

    :func:`create_app` gives each contributing module a fresh ``APIRouter``, so
    routers are never module-level globals. Use :func:`tivu.hosting.Inject` in
    the endpoints to reach services.
    """

    def register_routes(self, router: APIRouter) -> None: ...


class TivuApp(FastAPI):
    """A FastAPI app that owns exactly one composition and one container.

    Both are plain typed attributes: there is no ``app.state`` lookup. Build it
    with :func:`create_app`.
    """

    def __init__(self, *, composition: AppComposition, container: Container, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.composition = composition
        self.container = container


def create_app(
    composition: AppComposition,
    *,
    services: ServiceCollection | None = None,
    correlation_header: str = "X-Correlation-ID",
    **fastapi_kwargs: Any,
) -> TivuApp:
    """Build a FastAPI app from an explicit module list.

    1. The composition itself is registered as a service, then each module's
       ``configure_services`` runs in start order. Pass ``services`` to add
       host-level services (settings, a database) before the modules see it.
    2. The container is built once; wiring mistakes fail here, at boot.
    3. Each :class:`RouteContributor` module fills its own ``APIRouter``.
    4. Module ``on_startup`` / ``on_shutdown`` hooks run in the app lifespan,
       and the container is closed after the last shutdown hook.

    Every other FastAPI argument passes through, except ``lifespan``.
    """
    if "lifespan" in fastapi_kwargs:
        raise TypeError("create_app() owns the lifespan; use Module.on_startup/on_shutdown")
    collection = services if services is not None else ServiceCollection()
    collection.add_instance(AppComposition, composition)
    for module in composition.modules:
        module.configure_services(collection)
    container = collection.build()

    app = TivuApp(
        composition=composition, container=container, lifespan=_lifespan, **fastapi_kwargs
    )
    app.add_middleware(RequestContextMiddleware, header=correlation_header)
    for module in composition.modules:
        if isinstance(module, RouteContributor):
            router = APIRouter()
            module.register_routes(router)
            app.include_router(router)
    return app


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncGenerator[None]:
    if not isinstance(app, TivuApp):
        raise TypeError("the tivu lifespan only runs on a TivuApp built by create_app()")
    container = app.container
    started: list[Module] = []
    try:
        for module in app.composition.modules:
            await module.on_startup(container)
            started.append(module)
        yield
    finally:
        await _shutdown(started, container)


async def _shutdown(started: list[Module], container: Container) -> None:
    """Run every started module's shutdown hook, then close the container."""
    errors: list[Exception] = []
    for module in reversed(started):
        try:
            await module.on_shutdown(container)
        except Exception as exc:
            errors.append(exc)
    try:
        await container.aclose()
    except Exception as exc:
        errors.append(exc)
    if errors:
        raise ExceptionGroup("errors during tivu shutdown", errors)
