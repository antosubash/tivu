"""RequestContext: immutability, binding, layering and isolation between tasks."""

from __future__ import annotations

import asyncio
import dataclasses

import pytest

from tivu.core import RequestContext, bind_context, current_context, has_context, use_context


def test_outside_a_request_the_context_is_empty() -> None:
    assert not has_context()
    assert current_context() == RequestContext()


def test_context_is_immutable_including_attributes() -> None:
    ctx = RequestContext(tenant_id="t1", attributes={"plan": "pro"})
    with pytest.raises(dataclasses.FrozenInstanceError):
        ctx.tenant_id = "t2"  # ty: ignore[invalid-assignment]
    with pytest.raises(TypeError):
        ctx.attributes["plan"] = "free"  # ty: ignore[invalid-assignment]


def test_evolve_and_with_attributes_return_copies() -> None:
    base = RequestContext(correlation_id="c1", attributes={"a": 1})
    changed = base.evolve(user_id="u1").with_attributes(b=2)
    assert changed.user_id == "u1"
    assert dict(changed.attributes) == {"a": 1, "b": 2}
    assert base.user_id is None
    assert dict(base.attributes) == {"a": 1}


def test_use_context_restores_the_previous_value() -> None:
    with use_context(RequestContext(correlation_id="outer")):
        with use_context(RequestContext(correlation_id="inner")):
            assert current_context().correlation_id == "inner"
        assert current_context().correlation_id == "outer"
    assert not has_context()


def test_bind_context_layers_over_the_current_context() -> None:
    with use_context(RequestContext(correlation_id="c1")):
        with bind_context(tenant_id="t1") as ctx:
            assert ctx == current_context()
            assert (ctx.correlation_id, ctx.tenant_id) == ("c1", "t1")
        assert current_context().tenant_id is None


async def test_concurrent_tasks_do_not_see_each_other() -> None:
    seen: dict[str, str | None] = {}
    both_bound = asyncio.Barrier(2)

    async def handle(tenant: str) -> None:
        with bind_context(tenant_id=tenant):
            await both_bound.wait()
            seen[tenant] = current_context().tenant_id

    await asyncio.gather(handle("t1"), handle("t2"))
    assert seen == {"t1": "t1", "t2": "t2"}
