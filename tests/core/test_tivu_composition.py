"""AppComposition: validation, start order and selection."""

from __future__ import annotations

import pytest

from tivu.core import AppComposition, CompositionError, Module, ModuleMeta, compose


def make_module(name: str, *, deps: tuple[str, ...] = (), optional: tuple[str, ...] = ()) -> Module:
    meta = ModuleMeta(name=name, depends_on=deps, optional_depends_on=optional)
    cls = type(f"{name.title()}Module", (Module,), {"meta": meta})
    return cls()


def test_listed_order_is_kept_without_dependencies() -> None:
    comp = compose(make_module("c"), make_module("a"), make_module("b"))
    assert comp.names() == ("c", "a", "b")


def test_dependencies_start_first() -> None:
    comp = compose(make_module("users", deps=("auth",)), make_module("auth"))
    assert comp.names() == ("auth", "users")


def test_optional_dependency_orders_only_when_present() -> None:
    present = compose(make_module("mail", optional=("settings",)), make_module("settings"))
    assert present.names() == ("settings", "mail")
    absent = compose(make_module("mail", optional=("settings",)))
    assert absent.names() == ("mail",)


def test_sort_is_stable_for_independent_branches() -> None:
    comp = compose(
        make_module("b2", deps=("b1",)),
        make_module("a1"),
        make_module("b1"),
        make_module("a2", deps=("a1",)),
    )
    assert comp.names() == ("a1", "b1", "b2", "a2")


def test_duplicate_names_are_rejected() -> None:
    with pytest.raises(CompositionError, match="'auth' is used by both"):
        compose(make_module("auth"), make_module("auth"))


def test_missing_required_dependency_is_rejected() -> None:
    with pytest.raises(CompositionError, match=r"depends on \['auth'\]"):
        compose(make_module("users", deps=("auth",)))


def test_cycles_are_rejected() -> None:
    with pytest.raises(CompositionError, match="cycle"):
        compose(make_module("a", deps=("b",)), make_module("b", deps=("a",)))


def test_non_modules_and_missing_meta_are_rejected() -> None:
    with pytest.raises(CompositionError, match=r"not a tivu\.core\.Module"):
        AppComposition((object(),))  # ty: ignore[invalid-argument-type]

    class NoMeta(Module):
        pass

    with pytest.raises(CompositionError, match="has no ModuleMeta"):
        compose(NoMeta())


def test_select_filters_case_insensitively_and_keeps_order() -> None:
    comp = compose(make_module("auth"), make_module("users", deps=("auth",)), make_module("mail"))
    assert comp.select(["USERS", " auth "]).names() == ("auth", "users")


def test_select_rejects_unknown_and_unsatisfied() -> None:
    comp = compose(make_module("auth"), make_module("users", deps=("auth",)))
    with pytest.raises(CompositionError, match="unknown modules"):
        comp.select(["nope"])
    with pytest.raises(CompositionError, match="depends on"):
        comp.select(["users"])


def test_lookup_helpers() -> None:
    auth = make_module("auth")
    comp = compose(auth)
    assert comp.get("auth") is auth
    assert "auth" in comp
    assert "users" not in comp
    assert list(comp) == [auth]
    assert len(comp) == 1
    with pytest.raises(CompositionError, match="no module named"):
        comp.get("users")


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"name": "Auth"}, "lowercase ASCII identifier"),
        ({"name": "my-module"}, "lowercase ASCII identifier"),
        ({"name": "a", "depends_on": ("a",)}, "cannot depend on itself"),
        ({"name": "a", "depends_on": ("b",), "optional_depends_on": ("b",)}, "both required"),
    ],
)
def test_module_meta_validation(kwargs: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        ModuleMeta(**kwargs)  # ty: ignore[invalid-argument-type]


def test_module_name_and_repr() -> None:
    module = make_module("auth")
    assert module.name == "auth"
    assert repr(module) == "<AuthModule 'auth'>"
