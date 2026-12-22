"""create_app: services, routes, Inject, CurrentContext and lifecycle hooks."""

from __future__ import annotations

from typing import Annotated

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request

from tivu.core import (
    AppComposition,
    Container,
    Module,
    ModuleMeta,
    ServiceCollection,
    compose,
)
from tivu.hosting import CurrentContext, Inject, TivuApp, container_of, create_app


class Greeter:
    def __init__(self, greeting: str) -> None:
        self.greeting = greeting


class Events:
    """Records lifecycle calls; registered by the test, so nothing is global."""

    def __init__(self) -> None:
        self.calls: list[str] = []


class CoreModule(Module):
    meta = ModuleMeta(name="core_mod")

    def configure_services(self, services: ServiceCollection) -> None:
        services.add_factory(Greeter, lambda r: Greeter("hello"))

    async def on_startup(self, container: Container) -> None:
        container.get(Events).calls.append("start core_mod")

    async def on_shutdown(self, container: Container) -> None:
        container.get(Events).calls.append("stop core_mod")


class WebModule(Module):
    meta = ModuleMeta(name="web_mod", depends_on=("core_mod",))

    async def on_startup(self, container: Container) -> None:
        container.get(Events).calls.append("start web_mod")

    async def on_shutdown(self, container: Container) -> None:
        container.get(Events).calls.append("stop web_mod")

    def register_routes(self, router: APIRouter) -> None:
        @router.get("/greet/{name}")
        async def greet(
            name: str,
            greeter: Annotated[Greeter, Inject(Greeter)],
            ctx: CurrentContext,
        ) -> dict[str, str]:
            return {"message": f"{greeter.greeting} {name}", "cid": ctx.correlation_id}

        @router.get("/sync-context")
        def sync_context(ctx: CurrentContext) -> dict[str, str]:
            return {"cid": ctx.correlation_id}

        @router.get("/composition")
        async def composition(request: Request) -> list[str]:
            return list(container_of(request).get(AppComposition).names())


def build(events: Events) -> TivuApp:
    services = ServiceCollection()
    services.add_instance(Events, events)
    return create_app(compose(WebModule(), CoreModule()), services=services, title="test")


def test_routes_get_services_and_context() -> None:
    app = build(Events())
    with TestClient(app) as client:
        resp = client.get("/greet/ada", headers={"X-Correlation-ID": "req-1"})
        assert resp.json() == {"message": "hello ada", "cid": "req-1"}
        assert resp.headers["X-Correlation-ID"] == "req-1"
        assert client.get("/composition").json() == ["core_mod", "web_mod"]


def test_sync_endpoints_see_the_request_context() -> None:
    with TestClient(build(Events())) as client:
        resp = client.get("/sync-context", headers={"X-Correlation-ID": "sync-1"})
        assert resp.json() == {"cid": "sync-1"}


def test_unsafe_or_missing_correlation_ids_are_replaced() -> None:
    with TestClient(build(Events())) as client:
        generated = client.get("/greet/x").json()["cid"]
        assert len(generated) == 32
        unsafe = client.get("/greet/x", headers={"X-Correlation-ID": "bad id\x7f"}).json()["cid"]
        assert unsafe not in {"bad id\x7f", generated}
        too_long = client.get("/greet/x", headers={"X-Correlation-ID": "a" * 129}).json()["cid"]
        assert too_long != "a" * 129


def test_lifecycle_hooks_run_in_order_and_close_the_container() -> None:
    events = Events()
    app = build(events)
    with TestClient(app):
        assert events.calls == ["start core_mod", "start web_mod"]
    assert events.calls[2:] == ["stop web_mod", "stop core_mod"]
    assert app.container.closed


def test_two_apps_in_one_process_are_isolated() -> None:
    first, second = Events(), Events()
    app_one, app_two = build(first), build(second)
    assert app_one.container.get(Greeter) is not app_two.container.get(Greeter)
    with TestClient(app_one):
        pass
    assert first.calls and not second.calls


def test_wiring_errors_fail_at_create_app() -> None:
    class NeedsMissing(Module):
        meta = ModuleMeta(name="needs_missing")

        def configure_services(self, services: ServiceCollection) -> None:
            services.add_factory(Greeter, lambda r: Greeter(r.get(str)))

    with pytest.raises(LookupError, match="str is not registered"):
        create_app(compose(NeedsMissing()))


def test_lifespan_argument_is_rejected() -> None:
    with pytest.raises(TypeError, match="owns the lifespan"):
        create_app(compose(CoreModule()), lifespan=None)


def test_inject_outside_a_tivu_app_fails_clearly() -> None:
    plain = FastAPI()

    @plain.get("/")
    async def index(greeter: Annotated[Greeter, Inject(Greeter)]) -> str:
        return greeter.greeting

    with (
        TestClient(plain, raise_server_exceptions=True) as client,
        pytest.raises(RuntimeError, match=r"built by tivu\.hosting\.create_app"),
    ):
        client.get("/")


def test_shutdown_errors_are_grouped_and_the_container_still_closes() -> None:
    class Broken(Module):
        meta = ModuleMeta(name="broken")

        async def on_shutdown(self, container: Container) -> None:
            raise RuntimeError("shutdown failed")

    app = create_app(compose(Broken()))
    with pytest.raises(ExceptionGroup, match="errors during tivu shutdown"), TestClient(app):
        pass
    assert app.container.closed
