"""Exact alias lookup for internal consumers that discard missing-name errors."""
from typing import Protocol, TypeVar


_Record = TypeVar("_Record", covariant=True)


class AliasCatalog(Protocol[_Record]):
    def lookup(self, name: str, *, fuzzy: bool, prefer_deck_cards: bool) -> _Record: ...


def lookup_runtime_alias(db: AliasCatalog[_Record], name: str) -> _Record | None:
    """Use historical alias precedence without constructing spelling suggestions."""
    try:
        return db.lookup(name, fuzzy=False, prefer_deck_cards=False)
    except KeyError:
        return None
