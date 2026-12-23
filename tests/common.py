from __future__ import annotations

from dataclasses import asdict
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import tempfile

from quorune import CardDatabase, CommanderSession, DeckLoader, GameConfig
from quorune.carddb import CardRecord
from quorune.counter_removal import (
    commit_counter_removal_effect,
    CounterRemoval,
    plan_counter_removal_effect,
)
from quorune.model import CardInstance, TurnHistory
from quorune.record import authoritative_state_hash, replay_record
from quorune.semantics import SemanticProgram
from quorune.util import stable_json

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.environ.get("MTG_CARD_DB", ROOT / "data" / "scryfall-20260728-compact.sqlite3"))


def resolve_pinned_card_db() -> Path:
    """Resolve the pinned card database path from environment or default DB_PATH."""
    return Path(
        os.environ.get("QUORUNE_PINNED_CARD_DB")
        or os.environ.get("MTG_CARD_DB")
        or DB_PATH
    )


def minimal_card_record(
    *,
    oracle_id: str,
    name: str,
    mana_cost: str,
    mana_value: float,
    type_line: str,
    oracle_text: str,
    **fields,
) -> CardRecord:
    """Build a synthetic record with fresh metadata and explicit card semantics.

    Callers retain their own identity, text, type and mana values. Extra fields
    override only fixture defaults and are passed through without conversion.
    """
    defaults = {
        "power": None,
        "toughness": None,
        "loyalty": None,
        "defense": None,
        "colors": (),
        "color_identity": (),
        "keywords": (),
        "produced_mana": (),
        "layout": "normal",
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
        "faces": (),
        "raw": {},
    }
    return CardRecord(
        oracle_id=oracle_id,
        name=name,
        mana_cost=mana_cost,
        mana_value=mana_value,
        type_line=type_line,
        oracle_text=oracle_text,
        **(defaults | fields),
    )


# Include Node startup and TypeScript loading under the four-worker CI shards.
NODE_CHOICE_VALIDATION_TIMEOUT_SECONDS = 60


def packet_without_decision_capability(packet):
    """Copy a full packet, omitting only its opaque decision authorization token."""
    result = dict(packet)
    if isinstance(packet.get('decision'), dict):
        result['decision'] = {key:value for key,value in packet['decision'].items() if key!='cap'}
    return result


def register_current_fixture_programs(db, semantics, records, *, capability_registry=None, profile="commander_review"):
    """Use normal source admission for original cards seeded outside deck setup."""
    from quorune.oracle_ir import register_generated_programs
    from quorune.rules.capabilities import load_default_capability_registry

    registry = capability_registry if capability_registry is not None else load_default_capability_registry()
    return register_generated_programs(
        db, semantics, tuple(records), capability_registry=registry,
        capability_profile=profile, promote_exact_runtime_handlers=True,
        promote_exact_trigger_programs=True, promote_exact_effect_programs=True,
        promote_exact_capability_declarations=True,
    )


def current_fixture_program_for_templates(test_case, engine, source, template_ids):
    """Select a normally registered current view without replacing its graph."""
    programs = [
        program for program in engine.semantics.programs_for_oracle(source.oracle_id)
        if program.provenance.get("template_id") in template_ids
    ]
    test_case.assertEqual(1, len(programs))
    test_case.assertTrue(engine.semantic_program_is_current_trusted(programs[0]))
    return programs[0]


@contextmanager
def without_direct_resolution_compiler(name: str):
    """Remove a live leaf route, not an alias captured before patching."""
    from unittest.mock import patch
    from quorune.compiler import resolution_effect_templates as owner
    compiler = getattr(owner, name)
    routes = owner._DIRECT_RESOLUTION_EFFECT_COMPILERS
    remaining = tuple(route for route in routes if route is not compiler)
    if len(remaining) != len(routes)-1:
        raise AssertionError(f"Expected one live direct compiler route for {name}")
    with patch.object(owner, "_DIRECT_RESOLUTION_EFFECT_COMPILERS", remaining):
        yield


def load_fixture_decks(db: CardDatabase):
    loader = DeckLoader(db)
    return (
        loader.load(
            ROOT / "examples" / "mishra-eminent-one.txt",
            commander="Mishra, Eminent One",
            deck_name="Mishra",
        ),
        loader.load(
            ROOT / "examples" / "zimone-and-dina.txt",
            commander="Zimone and Dina",
            deck_name="Zimone",
        ),
    )


def load_assets():
    db = CardDatabase(DB_PATH)
    mishra, zimone = load_fixture_decks(db)
    return db, mishra, zimone


def make_session(
    db, mishra, zimone, *, players=4, seed=1, auto_pass_empty=False,
    prepared_rules_by_players=None,
):
    """Create a game, optionally reusing checked rules from a caller-owned cache."""
    seats = [chr(ord("A") + i) for i in range(players)]
    decks = {seat: (mishra if i % 2 == 0 else zimone) for i, seat in enumerate(seats)}
    config = GameConfig(seed=seed, auto_pass_empty_priority=auto_pass_empty)
    rules_options = {}
    if prepared_rules_by_players is not None:
        if players not in prepared_rules_by_players:
            prepared_rules_by_players[players] = CommanderSession.prepare_rules(
                db, decks, review_profile=config.review_profile,
            )
        rules_options["prepared_rules"] = prepared_rules_by_players[players]
    return CommanderSession.create(
        db,
        decks,
        first_player="A",
        seed=seed,
        config=config,
        **rules_options,
    )


def keep_all(session):
    while session.state.pending_decision and session.state.pending_decision.kind == "mulligan.declare":
        for principal in list(session.pending_principals()):
            result = session.act(principal, {"a": "keep"})
            assert result.ok, result.summary


def make_rules_fixture_session(db, mishra, zimone, *, seed: int, players: int, **session_options):
    """Keep each opening hand and clear priority before placing test objects."""
    session = make_session(
        db, mishra, zimone, players=players, seed=seed, auto_pass_empty=False, **session_options,
    )
    keep_all(session)
    return reset_rules_fixture_session(session)





def find_fixture_card(engine, owner: str, name: str):
    return next(
        card
        for card in engine.state.cards.values()
        if card.owner == owner and card.is_card_object and card.printed_name == name
    )


def prepare_fixture_main_phase(session, seat: str) -> None:
    engine = session.engine
    engine.state.active_player = seat
    engine.state.started = True
    engine.state.phase = "precombat_main"
    engine.state.step = "main"
    engine.state.stack.clear()
    engine.state.priority_passes = []
    engine.state.pending_decision = None
    engine.state.priority_player = None
    engine.permissions.invalidate_current()
    engine._grant_priority(seat)
    engine.pump()


def pass_fixture_stack(session):
    while session.state.stack:
        principals = session.pending_principals()
        if not principals:
            raise AssertionError("Stack resolution stopped without priority")
        result = session.act(principals[0], {"action_id": "pass"})
        if not result.ok:
            raise AssertionError(result.summary)



def assert_saved_fixture_replay(test_case, session, label: str):
    """Save a temporary record, close its directory, and check verified replay."""
    with tempfile.TemporaryDirectory() as temporary:
        record_dir = Path(temporary) / label
        session.save(record_dir)
        replay = replay_record(record_dir, test_case.db, verify=True)
    test_case.assertTrue(replay["ok"], replay)
    return replay

def assert_fixture_replays(test_case, session, db, label: str) -> None:
    expected_hash = authoritative_state_hash(session.state)
    with tempfile.TemporaryDirectory() as temporary:
        record_dir = Path(temporary) / label
        session.save(record_dir)
        replay = replay_record(record_dir, db, verify=True)
    test_case.assertTrue(replay["ok"], replay)
    test_case.assertEqual(expected_hash, replay["final_state_hash"])


def add_fixture_permanent(engine, db, *, seat: str, name: str, ref: str) -> CardInstance:
    record = db.lookup(name)
    register_current_fixture_programs(
        db, engine.semantics, (record,), profile=engine.state.config.review_profile,
    )
    card = CardInstance(
        object_id=f"fixture:{ref}",
        ref=ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        zone_timestamp=engine.state.event_sequence + 1,
        known_to=list(engine.seats),
        revealed_to=list(engine.seats),
    )
    engine.state.cards[card.object_id] = card
    engine.state.players[seat].zones["battlefield"].append(card.object_id)
    return card


def pass_current(session, *, yield_mode=None):
    principals = session.pending_principals()
    assert principals
    principal = principals[0]
    response = {"a": "pass"}
    if yield_mode:
        response["y"] = yield_mode
    result = session.act(principal, response)
    assert result.ok, result.summary
    return principal


def register_token_quantity_multiplier(
    db,
    engine,
    source,
    capability_registry,
):
    """Register the generic trusted runtime fixture without Oracle admission."""

    capability_id = "token.creation.quantity_replacement"
    closure = capability_registry.closure(
        (capability_id,),
        profile="commander_review",
    )
    assert closure.trusted, closure.blockers
    record = db.by_oracle_id(source.oracle_id)
    oracle_hash = hashlib.sha256(
        record.oracle_text.encode("utf-8")
    ).hexdigest()
    rulings_hash = hashlib.sha256(
        stable_json(
            sorted(
                (asdict(ruling) for ruling in db.rulings(record)),
                key=lambda row: (
                    str(row["published_at"]),
                    str(row["source"]),
                    str(row["comment"]),
                    str(row["oracle_id"]),
                ),
            )
        ).encode("utf-8")
    ).hexdigest()
    program = SemanticProgram(
        key=f"fixture:{record.oracle_id}:token-quantity-replacement",
        label="Generic token quantity replacement",
        oracle_id=record.oracle_id,
        ability_id="replacement:front:token-quantity",
        active_zone="battlefield",
        event="token.create",
        trust_level="trusted",
        provenance={
            "compiler_version": "generic-runtime-fixture-v1",
            "authored_by": "test fixture",
            "face_id": "front",
            "review_status": "focused runtime fixture",
            "source_oracle_hash": oracle_hash,
            "source_rulings_hash": rulings_hash,
            "template_id": "generic-token-quantity-runtime-fixture-v1",
        },
        handlers=[
            {
                "handler_id": "replacement.token.quantity.v1",
                "schema_version": 1,
                "event": "token.create",
                "condition": {
                    "event_controller": "source_controller",
                },
                "multiplier": 2,
            }
        ],
        tests=["generic token quantity replacement runtime fixture"],
        capability_dependencies=[capability_id],
        capability_closure=closure.to_dict(),
    )
    engine.semantics.put(program)
    assert engine.semantic_program_is_current_trusted(program)
    return program


def set_fixture_turn(engine, turn_sequence: int) -> None:
    """Move a directly seeded rules fixture to a clean turn boundary."""

    engine.state.turn_sequence = int(turn_sequence)
    if engine.state.turn_history is not None:
        engine.state.turn_history = TurnHistory(
            turn_sequence=engine.state.turn_sequence,
            departure_history_version=engine.state.turn_history.departure_history_version,
        )


def advance_fixture_turn(engine, count: int = 1) -> None:
    set_fixture_turn(engine, engine.state.turn_sequence + int(count))


def change_permanent_counter(engine, card, name: str, delta: int) -> tuple[int, int]:
    """Apply a negative fixture delta through the production removal owner."""

    if type(delta) is not int or delta >= 0:
        raise ValueError("Fixture counter removal requires a negative integer")
    result = commit_counter_removal_effect(
        engine,
        plan_counter_removal_effect(
            engine,
            CounterRemoval(
                card.object_id,
                name,
                -delta,
                expected_zone=card.zone,
                expected_logical_object_id=card.logical_object_id,
            ),
        ),
    )
    if result.counter_name == "defense" and result.before and not result.after:
        engine._queue_siege_defeated_trigger(card)
    return result.before, result.after

def registry_without_capability(capability_id: str, *additional_ids: str):
    """Exercise a real omission even after a capability ships in the default registry."""
    from quorune.rules.capabilities import (
        DEFAULT_CAPABILITY_REGISTRY, CapabilityRegistry, read_capability_registry_document,
    )

    document = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
    rows = document["capabilities"]
    for omitted in (capability_id, *additional_ids):
        rows.remove(next(row for row in rows if row["id"] == omitted))
    from quorune.rules.capabilities import load_default_capability_registry
    registry = CapabilityRegistry(document)
    registry.mark_evidence_verified(load_default_capability_registry().evidence_fingerprint)
    return registry


def reset_rules_fixture_session(session):
    """Clear opening decisions and logs while retaining stack and trigger state."""
    engine = session.engine
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None
    engine.state.priority_player = None
    engine.state.priority_passes = []
    session.commands.clear()
    session.decisions.clear()
    return session


def reset_rules_fixture_session_with_empty_stack(session):
    """Clear opening decisions, stack, and logs while retaining pending triggers."""
    engine = session.engine
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None
    engine.state.priority_player = None
    engine.state.priority_passes = []
    engine.state.stack.clear()
    session.commands.clear()
    session.decisions.clear()
    return session


def reset_rules_fixture_session_with_empty_triggers(session):
    """Clear opening decisions, pending triggers, stack, and logs in that order."""
    engine = session.engine
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None
    engine.state.priority_player = None
    engine.state.priority_passes = []
    engine.state.pending_trigger_batches.clear()
    engine.state.stack.clear()
    session.commands.clear()
    session.decisions.clear()
    return session
