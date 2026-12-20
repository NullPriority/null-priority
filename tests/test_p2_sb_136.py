"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-136`` (``p2-b4-16``).

Covers 2 cards:
1. Reckless Endeavor (``928bf0d9-89be-462d-aeb7-74a65e95535c``)
   - ``Roll two d12 and choose one result. Reckless Endeavor deals damage
     equal to that result to each creature. Then create a number of Treasure
     tokens equal to the other result.``
2. Revivify (``55eb3c21-6834-4c62-8ab9-54b901531fed``)
   - ``Roll a d20 and add the number of creature cards in your graveyard that
     were put there from the battlefield this turn.
     1—14 | Return all creature cards in your graveyard that were put there
     from the battlefield this turn to your hand.
     15+ | Return those cards from your graveyard to the battlefield.``
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, TurnHistory, TurnHistoryEvent
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES
from quorune.semantic_runtime.p2_b4_16_runtime import (
    P2_B4_16_INTENT_TYPES,
    P2_B4_16_OPS,
    RECKLESS_ENDEAVOR_CAPABILITY,
    RECKLESS_ENDEAVOR_DIE_ROLLED_EVENT,
    RECKLESS_ENDEAVOR_EVENT,
    RECKLESS_ENDEAVOR_NAME,
    RECKLESS_ENDEAVOR_OP,
    RECKLESS_ENDEAVOR_ORACLE_ID,
    REVIVIFY_CAPABILITY,
    REVIVIFY_DIE_ROLLED_EVENT,
    REVIVIFY_EVENT,
    REVIVIFY_NAME,
    REVIVIFY_OP,
    REVIVIFY_ORACLE_ID,
    RecklessEndeavorIntent,
    RevivifyIntent,
    bind_p2_b4_16_effect,
    execute_p2_b4_16_intent,
    revivify_eligible_creatures,
    roll_reckless_endeavor_dice,
    roll_revivify_d20,
)
from quorune.semantics import SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_16.json"
_TARGET_ORACLE_IDS = (RECKLESS_ENDEAVOR_ORACLE_ID, REVIVIFY_ORACLE_ID)


def _cloned_registry_with_sb136_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (RECKLESS_ENDEAVOR_CAPABILITY, REVIVIFY_CAPABILITY):
        row = copy.deepcopy(tmpl)
        row.update(
            id=cap_id,
            dependencies=[],
            dependency_fail_closed_status="passed",
            dependency_fail_closed_rationale="",
            status="trusted",
            blockers=[],
        )
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _make_engine(seed: int = 42) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    deck = DeckDefinition(
        name="Test Deck",
        entries=[
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Plains", 49, "mainboard"),
            DeckEntry("Mountain", 48, "mainboard"),
            DeckEntry(RECKLESS_ENDEAVOR_NAME, 1, "mainboard"),
            DeckEntry(REVIVIFY_NAME, 1, "mainboard"),
        ],
        commanders=("Isamaru, Hound of Konda",),
    )
    decks = {"p1": deck, "p2": deck}
    return CommanderEngine.create(
        db,
        decks,
        first_player="p1",
        config=GameConfig(seed=seed),
    )


def _add_card(
    engine: CommanderEngine,
    *,
    object_id: str,
    owner: str,
    zone: str,
    name: str,
    oracle_id: str,
    type_line: str,
    controller: str | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=f"ref:{object_id}",
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=controller or owner,
        zone=zone,
        marked_damage=0,
        annotations={"type_line": type_line},
    )
    engine.state.cards[object_id] = card
    engine.state.players[owner].zones.setdefault(zone, []).append(object_id)
    return card


def _record_died_this_turn(
    engine: CommanderEngine,
    *,
    turn_sequence: int,
    object_incarnation: str,
    origin: str = "battlefield",
    seat: str = "p1",
) -> None:
    history = getattr(engine.state, "turn_history", None)
    if history is None:
        history = TurnHistory(schema_version=1, turn_sequence=turn_sequence)
        engine.state.turn_history = history
    if turn_sequence != history.turn_sequence:
        return
    event = TurnHistoryEvent(
        kind="card_arrived_graveyard",
        actor=seat,
        object_incarnation=object_incarnation,
        origin=origin,
    )
    history.events.append(event)


class TestP2Sb136(unittest.TestCase):
    def test_wire_spec_and_registration_p2_sb_136(self) -> None:
        raw_spec = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw_spec["schema_version"], 1)
        self.assertEqual(len(raw_spec["handlers"]), 2)
        for handler in raw_spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        handlers = load_p2_wire_spec_handlers()
        loaded_faces = set().union(*(h.face_names for h in handlers))
        self.assertIn(RECKLESS_ENDEAVOR_NAME, loaded_faces)
        self.assertIn(REVIVIFY_NAME, loaded_faces)

        db = CardDatabase(resolve_pinned_card_db())
        sem_reg = SemanticRegistry()
        cap_reg = _cloned_registry_with_sb136_trusted()
        report = register_generated_programs(
            db,
            sem_reg,
            capability_registry=cap_reg,
            oracle_ids=_TARGET_ORACLE_IDS,
        )
        self.assertTrue(report is not None)
        for oid in _TARGET_ORACLE_IDS:
            card = db.by_oracle_id(oid)
            self.assertIsNotNone(card)

        choice_reg = default_semantic_choice_registry()
        for op in P2_B4_16_OPS:
            handler = choice_reg.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing choice handler for {op}")

        for intent_type in P2_B4_16_INTENT_TYPES:
            self.assertIn(intent_type, CREATION_INTENT_TYPES)

    def test_bind_effect_p2_sb_136(self) -> None:
        engine = _make_engine()
        item = SimpleNamespace(
            controller="p1",
            card_object_id=None,
            source_ref="ref:src1",
            ref="stack:1",
        )
        bound_re = bind_p2_b4_16_effect(
            engine,
            item,
            {"op": RECKLESS_ENDEAVOR_OP, "p2_b4_16_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound_re)
        assert bound_re is not None
        self.assertEqual(bound_re["_actor"], "p1")
        self.assertEqual(bound_re["_source_ref"], "ref:src1")

        bound_rv = bind_p2_b4_16_effect(
            engine,
            item,
            {"op": REVIVIFY_OP, "p2_b4_16_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound_rv)
        assert bound_rv is not None
        self.assertEqual(bound_rv["_actor"], "p1")

        self.assertIsNone(bind_p2_b4_16_effect(engine, item, {"op": "other_op"}))

    def test_reckless_endeavor_choice_and_execution_p2_sb_136(self) -> None:
        engine = _make_engine(seed=101)
        c1 = _add_card(
            engine,
            object_id="9001",
            owner="p1",
            zone="battlefield",
            name="Test Bear",
            oracle_id="00000000-0000-0000-0000-000000000001",
            type_line="Creature — Bear",
        )
        c2 = _add_card(
            engine,
            object_id="9002",
            owner="p2",
            zone="battlefield",
            name="Opponent Elf",
            oracle_id="00000000-0000-0000-0000-000000000002",
            type_line="Creature — Elf",
        )
        non_creature = _add_card(
            engine,
            object_id="9003",
            owner="p1",
            zone="battlefield",
            name="Test Relic",
            oracle_id="00000000-0000-0000-0000-000000000003",
            type_line="Artifact",
        )

        # Deterministic d12 roll sanity check
        pair_a = roll_reckless_endeavor_dice(engine, seat="p1", source_ref="ref:re")
        pair_b = roll_reckless_endeavor_dice(engine, seat="p1", source_ref="ref:re")
        self.assertEqual(pair_a, pair_b)
        self.assertTrue(all(1 <= v <= 12 for v in pair_a))

        handler = default_semantic_choice_registry().handler_for_operation(RECKLESS_ENDEAVOR_OP)
        assert handler is not None

        effect = {
            "op": RECKLESS_ENDEAVOR_OP,
            "p2_b4_16_version": 1,
            "_actor": "p1",
            "_source_ref": "ref:re",
            "_die_results": [3, 9],
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        assert prep.request is not None
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        self.assertEqual(prep.request.choice.legal_values, (0, 1))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, engine, {"chosen_index": 2})

        completion = handler.complete(prep.continuation_effect, engine, {"chosen_index": 0})
        self.assertEqual(len(completion.intents), 1)
        intent = completion.intents[0]
        self.assertIsInstance(intent, RecklessEndeavorIntent)

        actor, details = execute_p2_b4_16_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(details["damage_amount"], 3)
        self.assertEqual(details["treasure_count"], 9)
        self.assertEqual(c1.marked_damage, 3)
        self.assertEqual(c2.marked_damage, 3)
        self.assertEqual(non_creature.marked_damage, 0)
        self.assertEqual(len(details["treasure_tokens"]), 9)

        event_codes = [ev.code for ev in engine.state.events]
        self.assertIn(RECKLESS_ENDEAVOR_DIE_ROLLED_EVENT, event_codes)
        self.assertIn(RECKLESS_ENDEAVOR_EVENT, event_codes)

    def test_reckless_endeavor_doubles_auto_continue_p2_sb_136(self) -> None:
        engine = _make_engine(seed=202)
        handler = default_semantic_choice_registry().handler_for_operation(RECKLESS_ENDEAVOR_OP)
        assert handler is not None
        effect = {
            "op": RECKLESS_ENDEAVOR_OP,
            "p2_b4_16_version": 1,
            "_actor": "p1",
            "_source_ref": "ref:re-doubles",
            "_die_results": [6, 6],
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        actor, details = execute_p2_b4_16_intent(engine, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["damage_amount"], 6)
        self.assertEqual(details["treasure_count"], 6)

    def test_revivify_low_roll_returns_to_hand_p2_sb_136(self) -> None:
        engine = _make_engine(seed=303)
        turn_seq = int(getattr(engine.state, "turn_sequence", 0))
        died = _add_card(
            engine,
            object_id="9101",
            owner="p1",
            zone="graveyard",
            name="Fallen Bear",
            oracle_id="00000000-0000-0000-0000-000000000011",
            type_line="Creature — Bear",
        )
        milled = _add_card(
            engine,
            object_id="9102",
            owner="p1",
            zone="graveyard",
            name="Milled Bear",
            oracle_id="00000000-0000-0000-0000-000000000012",
            type_line="Creature — Bear",
        )
        non_creature = _add_card(
            engine,
            object_id="9103",
            owner="p1",
            zone="graveyard",
            name="Broken Relic",
            oracle_id="00000000-0000-0000-0000-000000000013",
            type_line="Artifact",
        )
        _record_died_this_turn(
            engine,
            turn_sequence=turn_seq,
            object_incarnation=died.object_id,
            origin="battlefield",
        )
        _record_died_this_turn(
            engine,
            turn_sequence=turn_seq,
            object_incarnation=milled.object_id,
            origin="library",
        )
        _record_died_this_turn(
            engine,
            turn_sequence=turn_seq,
            object_incarnation=non_creature.object_id,
            origin="battlefield",
        )

        eligible = revivify_eligible_creatures(engine, "p1")
        self.assertEqual([c.object_id for c in eligible], [died.object_id])

        handler = default_semantic_choice_registry().handler_for_operation(REVIVIFY_OP)
        assert handler is not None
        effect = {
            "op": REVIVIFY_OP,
            "p2_b4_16_version": 1,
            "_actor": "p1",
            "_source_ref": "ref:rv-low",
            "_natural_roll": 10,
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        intent = prep.preparation_intents[0]
        self.assertIsInstance(intent, RevivifyIntent)

        actor, details = execute_p2_b4_16_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(details["total"], 11)
        self.assertEqual(details["destination"], "hand")
        self.assertEqual(died.zone, "hand")
        self.assertEqual(milled.zone, "graveyard")
        self.assertEqual(non_creature.zone, "graveyard")

        event_codes = [ev.code for ev in engine.state.events]
        self.assertIn(REVIVIFY_DIE_ROLLED_EVENT, event_codes)
        self.assertIn(REVIVIFY_EVENT, event_codes)

    def test_revivify_high_total_returns_to_battlefield_p2_sb_136(self) -> None:
        engine = _make_engine(seed=404)
        turn_seq = int(getattr(engine.state, "turn_sequence", 0))
        d1 = _add_card(
            engine,
            object_id="9201",
            owner="p1",
            zone="graveyard",
            name="Fallen One",
            oracle_id="00000000-0000-0000-0000-000000000021",
            type_line="Creature — Knight",
        )
        d2 = _add_card(
            engine,
            object_id="9202",
            owner="p1",
            zone="graveyard",
            name="Fallen Two",
            oracle_id="00000000-0000-0000-0000-000000000022",
            type_line="Creature — Angel",
        )
        _record_died_this_turn(
            engine, turn_sequence=turn_seq, object_incarnation=d1.object_id
        )
        _record_died_this_turn(
            engine, turn_sequence=turn_seq, object_incarnation=d2.object_id
        )

        # Deterministic d20 sanity check
        r1 = roll_revivify_d20(engine, seat="p1", source_ref="ref:rv-hi")
        r2 = roll_revivify_d20(engine, seat="p1", source_ref="ref:rv-hi")
        self.assertEqual(r1, r2)
        self.assertTrue(1 <= r1 <= 20)

        # Natural 13 + 2 died this turn == 15 -> battlefield!
        intent = RevivifyIntent(actor="p1", source_ref="ref:rv-hi", natural_roll=13)
        actor, details = execute_p2_b4_16_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(details["died_this_turn_count"], 2)
        self.assertEqual(details["total"], 15)
        self.assertEqual(details["destination"], "battlefield")
        self.assertEqual(len(details["returned_card_refs"]), 2)
        self.assertEqual(d1.zone, "battlefield")
        self.assertEqual(d2.zone, "battlefield")


if __name__ == "__main__":
    unittest.main()
