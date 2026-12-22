# tivu

A single-package Python modular-monolith framework built to three rules,
enforced in CI by `scripts/check_tivu_rules.py`:

1. **No process-wide mutable state.** No `global`, no module-level mutable
   containers or service instances, and no `functools.cache` singletons.
   Per-app state lives on a `Container`. Per-request state lives on the one
   `RequestContext`, which is `tivu`'s only `ContextVar`.
2. **Explicit wiring.** The host lists its modules in an `AppComposition` and
   passes it to `create_app`. Nothing is discovered through entry points, and
   nothing is looked up on `app.state`.
3. **Strict boundary.** Outside a `tivu` subpackage, code imports only the
   public facade (`tivu.core`, `tivu.hosting`) and never an underscored module.

## Install

```bash
uv add tivu        # or: pip install tivu
```

## Usage

```python
from typing import Annotated

from fastapi import APIRouter
from tivu.core import Module, ModuleMeta, ServiceCollection, compose
from tivu.hosting import CurrentContext, Inject, create_app


class Greeter:
    def greet(self, name: str) -> str:
        return f"hello {name}"


class GreetingModule(Module):
    meta = ModuleMeta(name="greeting")

    def configure_services(self, services: ServiceCollection) -> None:
        services.add_instance(Greeter, Greeter())

    def register_routes(self, router: APIRouter) -> None:
        @router.get("/greet/{name}")
        async def greet(
            name: str,
            greeter: Annotated[Greeter, Inject(Greeter)],
            ctx: CurrentContext,
        ) -> dict[str, str]:
            return {"message": greeter.greet(name), "correlation_id": ctx.correlation_id}


composition = compose(GreetingModule())  # every process imports this one object
app = create_app(composition, title="demo")
```

## Public API

| Import | Contents |
|---|---|
| `tivu.core` | `Module`, `ModuleMeta`, `AppComposition`, `compose`, `ServiceCollection`, `Container`, `Key`, `RequestContext`, `current_context`, `use_context`, `bind_context`, errors |
| `tivu.hosting` | `create_app`, `TivuApp`, `RouteContributor`, `Inject`, `CurrentContext`, `RequestContextMiddleware`, `container_of` |

Everything else under `tivu/` is private.

## Development

```bash
uv sync
uv run ruff format --check .
uv run ruff check .
uv run ty check
uv run python scripts/check_tivu_rules.py
uv run pytest
```

## License

MIT