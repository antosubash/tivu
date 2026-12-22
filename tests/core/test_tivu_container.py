"""ServiceCollection and Container: registration, build order, errors and closing."""

from __future__ import annotations

import pytest

from tivu.core import (
    ContainerClosedError,
    DuplicateServiceError,
    Key,
    MissingServiceError,
    Resolver,
    ServiceCollection,
    ServiceCycleError,
    TivuError,
)


class Settings:
    def __init__(self, url: str) -> None:
        self.url = url


class Database:
    def __init__(self, settings: Settings) -> None:
        self.url = settings.url


def test_factories_resolve_dependencies_once() -> None:
    calls: list[str] = []

    def make_db(r: Resolver) -> Database:
        calls.append("db")
        return Database(r.get(Settings))

    services = ServiceCollection()
    services.add_factory(Database, make_db)
    services.add_instance(Settings, Settings("sqlite://"))
    container = services.build()

    assert container.get(Database).url == "sqlite://"
    assert container.get(Database) is container.get(Database)
    assert calls == ["db"]
    assert container.keys() == (Settings, Database)


def test_named_keys_allow_one_type_twice() -> None:
    primary = Key("primary", Settings)
    replica = Key("replica", Settings)
    services = ServiceCollection()
    services.add_instance(primary, Settings("pg://primary"))
    services.add_instance(replica, Settings("pg://replica"))
    container = services.build()
    assert container.get(primary).url == "pg://primary"
    assert container.get(replica).url == "pg://replica"
    assert repr(primary) == "Key('primary', Settings)"


def test_key_is_read_only_and_named() -> None:
    key = Key("k", int)
    with pytest.raises(AttributeError, match="read-only"):
        key.name = "other"
    with pytest.raises(ValueError, match="must not be empty"):
        Key("", int)


def test_duplicate_registration_fails() -> None:
    services = ServiceCollection()
    services.add_instance(Settings, Settings("a"))
    with pytest.raises(DuplicateServiceError, match="already registered"):
        services.add_instance(Settings, Settings("b"))


def test_missing_dependency_names_the_requester() -> None:
    services = ServiceCollection()
    services.add_factory(Database, lambda r: Database(r.get(Settings)))
    with pytest.raises(
        MissingServiceError, match=r"Settings is not registered \(needed by .*Database\)"
    ):
        services.build()


def test_cycles_are_reported_with_the_path() -> None:
    a, b = Key("a", int), Key("b", int)
    services = ServiceCollection()
    services.add_factory(a, lambda r: r.get(b))
    services.add_factory(b, lambda r: r.get(a))
    with pytest.raises(
        ServiceCycleError, match=r"Key\('a', int\) -> Key\('b', int\) -> Key\('a', int\)"
    ):
        services.build()


def test_get_optional_and_contains() -> None:
    services = ServiceCollection()
    services.add_factory(Database, lambda r: Database(r.get_optional(Settings) or Settings("none")))
    container = services.build()
    assert container.get(Database).url == "none"
    assert container.get_optional(Settings) is None
    assert Database in container
    assert Settings not in container
    with pytest.raises(MissingServiceError):
        container.get(Settings)


def test_collection_is_write_once() -> None:
    services = ServiceCollection()
    services.build()
    with pytest.raises(TivuError, match="already called"):
        services.build()
    with pytest.raises(TivuError, match="after build"):
        services.add_instance(Settings, Settings("late"))


async def test_aclose_runs_closers_in_reverse_and_is_idempotent() -> None:
    closed: list[str] = []

    async def close_db(db: Database) -> None:
        closed.append("db")

    services = ServiceCollection()
    services.add_instance(Settings, Settings("x"), close=lambda s: closed.append("settings"))
    services.add_factory(Database, lambda r: Database(r.get(Settings)), close=close_db)
    container = services.build()

    await container.aclose()
    await container.aclose()
    assert closed == ["db", "settings"]
    assert container.closed
    with pytest.raises(ContainerClosedError):
        container.get(Settings)


async def test_aclose_runs_every_closer_and_groups_failures() -> None:
    closed: list[str] = []

    def boom(_: object) -> None:
        raise RuntimeError("boom")

    services = ServiceCollection()
    services.add_instance(Settings, Settings("x"), close=lambda s: closed.append("settings"))
    services.add_instance(Database, Database(Settings("y")), close=boom)
    container = services.build()

    with pytest.raises(ExceptionGroup) as excinfo:
        await container.aclose()
    assert closed == ["settings"]
    assert [str(e) for e in excinfo.value.exceptions] == ["boom"]
