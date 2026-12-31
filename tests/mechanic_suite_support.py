"""Shared helpers for Null Priority mechanic E2E and unit test suites.

Centralizes database resolution, compact-DB presence guards, unique privacy
sentinels, rollback-hash assertions, replay(load=True) verification, and
lightweight card/host helpers so new 3-5 card mechanic suites avoid repeating
fixture boilerplate.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping
import unittest

from common import resolve_pinned_card_db
from quorune.carddb import CardDatabase
from quorune.model import CardInstance
from quorune.record import authoritative_state_hash


COMPACT_ORACLE_PREFIX = "compact"
DEFAULT_COMPACT_DB_NAMES = (
    "compact-f6.sqlite3",
    "scryfall-20260728-compact.sqlite3",
)


def active_card_db_path() -> Path:
    """Return the active card DB path from MTG_CARD_DB / QUORUNE_PINNED_CARD_DB."""
    for env_key in ("MTG_CARD_DB", "QUORUNE_PINNED_CARD_DB"):
        raw = os.environ.get(env_key)
        if raw:
            return Path(raw)
    return resolve_pinned_card_db()


def is_compact_profile(db_path: Path | None = None) -> bool:
    """Return True when the active test database is a compact CI fixture DB."""
    path = db_path if db_path is not None else active_card_db_path()
    name = path.name.casefold()
    return (
        COMPACT_ORACLE_PREFIX in name
        or name in DEFAULT_COMPACT_DB_NAMES
    )


def require_catalog_card(
    testcase: unittest.TestCase,
    db: CardDatabase,
    name: str,
) -> Any:
    """Load a catalog card by exact name; skip cleanly only on compact DB misses."""
    try:
        return db.lookup(name)
    except KeyError:
        if is_compact_profile():
            testcase.skipTest(f"Compact CI database omits {name!r}")
        raise


def require_catalog_cards(
    testcase: unittest.TestCase,
    db: CardDatabase,
    names: Iterable[str],
) -> dict[str, Any]:
    """Load every required catalog card by exact name; skip cleanly on compact misses."""
    return {name: require_catalog_card(testcase, db, name) for name in names}


def make_unique_sentinel(slug: str, tag: str = "hand") -> str:
    """Return a deterministic unique privacy sentinel ref (never a generic name/zeroes)."""
    clean_slug = "".join(ch if ch.isalnum() else "-" for ch in slug.casefold()).strip("-")
    clean_tag = "".join(ch if ch.isalnum() else "-" for ch in tag.casefold()).strip("-")
    return f"sentinel-{clean_slug}-{clean_tag}-9a7f3c2e"


def assert_sentinel_hidden(
    testcase: unittest.TestCase,
    game: Any,
    sentinel: str,
    hidden_from_principals: Iterable[str],
) -> None:
    """Assert ``sentinel`` does not appear in any listed principal's packet."""
    for principal in hidden_from_principals:
        packet = game.packet(principal)
        testcase.assertNotIn(
            sentinel,
            repr(packet),
            f"Privacy sentinel {sentinel!r} leaked into packet for {principal!r}",
        )


def assert_rollback_unchanged(
    testcase: unittest.TestCase,
    game: Any,
    action: Callable[[], Any],
    *,
    expected_exception: type[BaseException] | None = None,
) -> None:
    """Run an illegal action and verify authoritative_state_hash is completely unchanged."""
    before = authoritative_state_hash(game.state)
    if expected_exception is not None:
        with testcase.assertRaises(expected_exception):
            action()
    else:
        result = action()
        if hasattr(result, "ok"):
            testcase.assertFalse(result.ok, f"Expected failure, got ok=True: {result!r}")
    after = authoritative_state_hash(game.state)
    testcase.assertEqual(
        after,
        before,
        "Authoritative state hash mutated after rejected/rolled-back action",
    )


def assert_replay_hash_match(
    testcase: unittest.TestCase,
    fixture: Any,
    game: Any,
) -> Any:
    """Checkpoint and verify replay(load=True) yields the exact authoritative_state_hash."""
    fixture.checkpoint(game)
    reloaded = fixture.replay(game, load=True)
    testcase.assertEqual(
        authoritative_state_hash(reloaded.state),
        authoritative_state_hash(game.state),
        "replay(load=True) authoritative_state_hash mismatch",
    )
    return reloaded


def find_legal_action(
    packet: Mapping[str, Any],
    *,
    prefix: str | None = None,
    action_id: str | None = None,
    predicate: Callable[[Mapping[str, Any]], bool] | None = None,
) -> dict[str, Any] | None:
    """Return the first matching action dict from packet['decision']['ctx']['legal']['actions']."""
    decision = packet.get("decision") or {}
    ctx = decision.get("ctx") or {}
    legal = ctx.get("legal") or {}
    for entry in legal.get("actions") or ():
        if not isinstance(entry, Mapping):
            continue
        eid = str(entry.get("id") or "")
        if action_id is not None and eid != action_id:
            continue
        if prefix is not None and not eid.startswith(prefix):
            continue
        if predicate is not None and not predicate(entry):
            continue
        return dict(entry)
    return None


def make_card(
    object_id: str,
    ref: str,
    *,
    owner_seat: str = "A",
    controller: str | None = None,
    zone: str = "battlefield",
    printed_name: str | None = None,
    oracle_id: str | None = None,
    phased_out: bool = False,
    zone_change_counter: int = 1,
    annotations: Mapping[str, Any] | None = None,
) -> CardInstance:
    """Construct a CardInstance using only valid dataclass slots."""
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id or f"fixture:{object_id}",
        printed_name=printed_name or f"Constructed {object_id}",
        owner=owner_seat,
        controller=controller or owner_seat,
        zone=zone,
        phased_out=phased_out,
        zone_change_counter=zone_change_counter,
    )
    if annotations:
        card.annotations.update(annotations)
    return card


__all__ = [
    "active_card_db_path",
    "assert_replay_hash_match",
    "assert_rollback_unchanged",
    "assert_sentinel_hidden",
    "find_legal_action",
    "is_compact_profile",
    "make_card",
    "make_unique_sentinel",
    "require_catalog_card",
    "require_catalog_cards",
]
