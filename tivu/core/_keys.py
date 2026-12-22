"""Service keys: a type, or a named :class:`Key` when one type is registered twice."""

from __future__ import annotations


class Key[T]:
    """A named, typed service key.

    Use a class as the key when there is one service of that type. Use a ``Key``
    when the same type is registered more than once::

        PRIMARY_DB = Key("primary_db", Database)
        services.add_instance(PRIMARY_DB, Database(url))
        db = container.get(PRIMARY_DB)  # typed as Database

    Keys compare by identity, so two ``Key("x", int)`` objects are different keys.
    A ``Key`` is immutable, which is why a module-level ``Key(...)`` constant is
    allowed by the tivu rules.
    """

    __slots__ = ("name", "type")

    def __init__(self, name: str, type_: type[T]) -> None:
        if not name:
            raise ValueError("Key name must not be empty")
        self.name = name
        self.type = type_

    def __setattr__(self, attr: str, value: object) -> None:
        if hasattr(self, attr):
            raise AttributeError(f"Key.{attr} is read-only")
        object.__setattr__(self, attr, value)

    def __repr__(self) -> str:
        return f"Key({self.name!r}, {self.type.__qualname__})"


type ServiceKey[T] = type[T] | Key[T]
