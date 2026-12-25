"""Shared test session stack-resolution, card-seeding, and pinned-DB fixture helpers."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from typing import TYPE_CHECKING, Callable

from quorune.model import CardInstance, GameState

if TYPE_CHECKING:
    from quorune.carddb import CardDatabase
    from quorune.deck import DeckDefinition
    from quorune.engine import CommanderEngine
    from quorune.session import CommanderSession


_RECOVERY_FIXTURE_PATH = (
    Path(__file__).resolve().parent / "fixtures" / "functional02-recovery-cards.json"
)
_RECOVERY_TMPDIR = None
_RECOVERY_DB_PATH: Path | None = None


def add_state_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    if zone in state.players[owner].zones:
        state.players[owner].zones[zone].append(object_id)
    return card


def add_engine_card(
    engine: CommanderEngine,
    name_or_oid: str,
    seat: str = "A",
    zone: str = "battlefield",
    *,
    attach_card: Callable[..., CardInstance],
    by_oid: bool = False,
    ref: str | None = None,
    require_record: bool = False,
    **attach_kwargs: object,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    if require_record:
        assert record is not None, f"Card not found: {name_or_oid}"
    if ref is not None:
        attach_kwargs["ref"] = ref
    return attach_card(engine, record, seat, zone, **attach_kwargs)


def all_blockers(card_ir: object) -> set[str]:
    return {
        blocker
        for residual in card_ir.material_residuals  # type: ignore[attr-defined]
        for blocker in residual.blockers
    }


def all_face_blockers(card_ir: object) -> set[str]:
    return {
        blocker
        for face in card_ir.faces  # type: ignore[attr-defined]
        for residual in face.residuals
        for blocker in residual.blockers
    }


def fetch_rulings(
    db_path: Path | str,
    oracle_id: str,
    *,
    read_only: bool = False,
    order_by: str = "id",
) -> list[dict[str, object]]:
    if order_by not in {"id", "published_at, id"}:
        raise ValueError(f"Unsupported rulings order_by: {order_by!r}")
    if read_only:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    else:
        conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            f"SELECT id, published_at, source, comment FROM rulings WHERE oracle_id = ? ORDER BY {order_by}",
            (oracle_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def make_deck(name: str, commander: str, fillers: list[tuple[str, int]]) -> DeckDefinition:
    from quorune.deck import DeckDefinition, DeckEntry

    entries = [DeckEntry(name=commander, quantity=1, board="commander")]
    for card_name, qty in fillers:
        entries.append(DeckEntry(name=card_name, quantity=qty, board="mainboard"))
    return DeckDefinition(name=name, entries=tuple(entries), commanders=(commander,))


def make_filler_deck(
    name: str,
    commander_name: str,
    fill_name: str,
    quantity: int = 40,
) -> DeckDefinition:
    from quorune.deck import DeckDefinition, DeckEntry

    return DeckDefinition(
        name,
        [DeckEntry(commander_name, 1, "commander"), DeckEntry(fill_name, quantity)],
        [commander_name],
    )


def open_recovery_db() -> CardDatabase:
    import atexit
    from tempfile import TemporaryDirectory

    from quorune.carddb import CardDatabase
    from scripts.build_test_database import build_fixture_database

    global _RECOVERY_TMPDIR, _RECOVERY_DB_PATH
    if _RECOVERY_DB_PATH is None:
        _RECOVERY_TMPDIR = TemporaryDirectory(ignore_cleanup_errors=True)
        atexit.register(_RECOVERY_TMPDIR.cleanup)
        _RECOVERY_DB_PATH = Path(_RECOVERY_TMPDIR.name) / "functional02-recovery.sqlite3"
        build_fixture_database([_RECOVERY_FIXTURE_PATH], _RECOVERY_DB_PATH)
    db = CardDatabase(_RECOVERY_DB_PATH)
    atexit.register(db.close)
    return db


def install_pinned_db_lookup(engine, db: CardDatabase) -> None:
    orig_db = engine.card_db
    orig_record = engine.card_record

    def _by_oracle_id(oracle_id: str):
        try:
            return orig_db.by_oracle_id(oracle_id)
        except KeyError:
            return db.by_oracle_id(oracle_id)

    def _require_oracle_id(oracle_id: str):
        try:
            return orig_db.require_oracle_id(oracle_id)
        except KeyError:
            return db.require_oracle_id(oracle_id)

    def _record(card):
        try:
            return orig_record(card)
        except KeyError:
            return db.by_oracle_id(card.oracle_id)

    class _CompositeCardDb:
        def __getattr__(self, name: str):
            return getattr(orig_db, name)

        by_oracle_id = staticmethod(_by_oracle_id)
        require_oracle_id = staticmethod(_require_oracle_id)

    engine.card_db = _CompositeCardDb()
    engine.card_record = _record


def load_card_fixture(db_path: Path | str, name: str) -> dict:
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    row = con.execute("SELECT * FROM cards WHERE name = ? LIMIT 1", (name,)).fetchone()
    con.close()
    cols = set(row.keys())
    card = dict(json.loads(row["raw_json"]))
    for key in (
        "oracle_id",
        "name",
        "mana_cost",
        "type_line",
        "oracle_text",
        "layout",
        "mana_value",
        "cmc",
        "power",
        "toughness",
        "loyalty",
    ):
        if key in cols and row[key] is not None:
            card.setdefault(key, row[key])
    card.setdefault(
        "cmc",
        float(row["mana_value"]) if "mana_value" in cols and row["mana_value"] is not None else 0.0,
    )
    for key in ("colors", "color_identity", "keywords"):
        if key in cols and row[key] is not None:
            val = row[key]
            card.setdefault(key, json.loads(val) if isinstance(val, str) else list(val))
    card.setdefault("produced_mana", [])
    card.setdefault("legalities", {"commander": "legal"})
    return card


def pass_until_choice_or_clear(session: CommanderSession, *, max_steps: int = 40):
    for _ in range(max_steps):
        if not session.state.stack and not session.state.pending_trigger_batches:
            dec = session.state.pending_decision
            if dec is None or dec.kind != "semantic.choice":
                return None
        dec = session.state.pending_decision
        if dec is not None and dec.kind != "priority":
            return dec
        if not session.state.stack:
            return None
        principals = session.pending_principals()
        if not principals:
            return None
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")
    raise AssertionError("Exceeded max steps resolving stack")


def resolve_until_choice_or_clear(session: CommanderSession, max_steps: int = 40) -> None:
    from quorune.trigger_processing import begin_pending_trigger_batch

    engine = session.engine
    for _ in range(max_steps):
        if engine.state.pending_trigger_batches and (
            engine.state.pending_decision is None or engine.state.pending_decision.kind == "priority"
        ):
            begin_pending_trigger_batch(engine)
            if engine.state.pending_decision is not None and engine.state.pending_decision.kind != "priority":
                return
            engine._grant_priority(engine.state.active_player)
        dec = session.state.pending_decision
        if dec is not None and dec.kind != "priority":
            return
        if not engine.state.stack:
            if not engine.state.pending_trigger_batches:
                return
            continue
        principals = session.pending_principals()
        if not principals:
            engine._grant_priority(engine.state.active_player)
            principals = session.pending_principals()
            if not principals:
                return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")
