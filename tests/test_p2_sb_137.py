"""Focused unit tests for P2 Stage B batch ``p2-sb-137`` (``p2-b4-17``).

Covers:
1. Ride the Avalanche (``d49c94fa-712a-47c0-b571-4db7e064a590``)
2. Song of Inspiration (``bdb80d7b-672c-4e2a-b93b-9b96721b93f2``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, ScalarChoice, SemanticChoiceError
from quorune.semantic_choices.p2_tokens_counters_07_choices import (
    RideTheAvalancheChoiceHandler,
    RideTheAvalancheTriggerChoiceHandler,
    SongOfInspirationChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES, execute_creation_intent
from quorune.semantic_runtime.p2_tokens_counters_06_runtime import (
    P2_B4_17_INTENT_TYPES,
    RIDE_THE_AVALANCHE_ANNOTATION,
    RIDE_THE_AVALANCHE_EVENT,
    RIDE_THE_AVALANCHE_HANDLER_ID,
    RIDE_THE_AVALANCHE_NAME,
    RIDE_THE_AVALANCHE_OP,
    RIDE_THE_AVALANCHE_ORACLE_ID,
    RIDE_THE_AVALANCHE_RIDER_KEY,
    RIDE_THE_AVALANCHE_TRIGGER_EVENT,
    RIDE_THE_AVALANCHE_TRIGGER_HANDLER_ID,
    RIDE_THE_AVALANCHE_TRIGGER_OP,
    SONG_OF_INSPIRATION_EVENT,
    SONG_OF_INSPIRATION_HANDLER_ID,
    SONG_OF_INSPIRATION_NAME,
    SONG_OF_INSPIRATION_OP,
    SONG_OF_INSPIRATION_ORACLE_ID,
    RideTheAvalancheIntent,
    RideTheAvalancheTriggerIntent,
    SongOfInspirationIntent,
    bind_p2_b4_17_effect,
    can_cast_with_ride_the_avalanche_flash,
    consume_ride_the_avalanche_on_cast,
    deterministic_d20_roll,
    graveyard_permanent_refs,
)


def _make_engine(seed: int = 137) -> tuple[CommanderEngine, CardDatabase]:
    db = CardDatabase(resolve_pinned_card_db())
    deck_a = DeckDefinition(
        name="DeckA",
        entries=[
            DeckEntry(RIDE_THE_AVALANCHE_NAME, 1, "mainboard"),
            DeckEntry(SONG_OF_INSPIRATION_NAME, 1, "mainboard"),
            DeckEntry("Llanowar Elves", 1, "mainboard"),
            DeckEntry("Grizzly Bears", 1, "mainboard"),
            DeckEntry("Hill Giant", 1, "mainboard"),
            DeckEntry("Forest", 10, "mainboard"),
            DeckEntry("Island", 10, "mainboard"),
        ],
        commanders=[],
    )
    deck_b = DeckDefinition(
        name="DeckB",
        entries=[
            DeckEntry("Grizzly Bears", 1, "mainboard"),
            DeckEntry("Forest", 20, "mainboard"),
        ],
        commanders=[],
    )
    engine = CommanderEngine.create(
        db,
        {"seat_a": deck_a, "seat_b": deck_b},
        first_player="seat_a",
        config=GameConfig(seed=seed),
    )
    return engine, db


def _make_card(
    db: CardDatabase,
    *,
    object_id: str,
    ref: str,
    name: str,
    owner: str,
    controller: str,
    zone: str,
) -> CardInstance:
    rec = db.lookup(name)
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=controller,
        zone=zone,
        marked_damage=0,
        annotations={},
    )


def _place_card(engine: CommanderEngine, card: CardInstance) -> CardInstance:
    engine.state.cards[card.object_id] = card
    zone_list = engine.state.players[card.owner if card.zone in ("graveyard", "hand", "library") else card.controller].zones[card.zone]
    if card.object_id not in zone_list:
        zone_list.append(card.object_id)
    return card


def _make_sink(engine: CommanderEngine, db: CardDatabase) -> SimpleNamespace:
    def _card_record(card: CardInstance):
        return db.lookup(card.printed_name)

    def _add_counters(object_id: str, kind: str, amount: int, *, reason: str = "") -> None:
        card = engine.state.cards[object_id]
        card.counters[kind] = int(card.counters.get(kind, 0)) + int(amount)

    def _move_card(object_id: str, destination: str, *, controller: str | None = None, reason: str = "") -> None:
        engine.move_card(object_id, destination, controller=controller, reason=reason)

    def _gain_life(seat: str, amount: int, *, reason: str = "") -> None:
        engine.state.players[seat].life += int(amount)

    def _log(actor: str, code: str, summary: str, details: dict) -> None:
        engine.state.events.append(
            SimpleNamespace(
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=engine.state.turn_sequence,
            )
        )

    return SimpleNamespace(
        state=engine.state,
        card_db=db,
        card_record=_card_record,
        add_counters=_add_counters,
        move_card=_move_card,
        gain_life=_gain_life,
        _log=_log,
    )


class TestP2SB137(unittest.TestCase):
    def test_wire_spec_and_registration_p2_sb_137(self) -> None:
        spec_path = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_17.json"
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(RIDE_THE_AVALANCHE_NAME, by_name)
        self.assertIn(SONG_OF_INSPIRATION_NAME, by_name)

        db = CardDatabase(resolve_pinned_card_db())
        for name, expected_oid in (
            (RIDE_THE_AVALANCHE_NAME, RIDE_THE_AVALANCHE_ORACLE_ID),
            (SONG_OF_INSPIRATION_NAME, SONG_OF_INSPIRATION_ORACLE_ID),
        ):
            rec = db.lookup(name)
            self.assertEqual(rec.oracle_id, expected_oid)
            handler = by_name[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            self.assertEqual(handler["nodes"][0]["match"]["exact_material"], rec.oracle_text)
            self.assertTrue(handler["nodes"][0]["lowerable"])

        registry = default_semantic_choice_registry()
        self.assertIsNotNone(registry.handler_for_operation(RIDE_THE_AVALANCHE_OP))
        self.assertIsNotNone(registry.handler_for_operation(RIDE_THE_AVALANCHE_TRIGGER_OP))
        self.assertIsNotNone(registry.handler_for_operation(SONG_OF_INSPIRATION_OP))
        for cls in P2_B4_17_INTENT_TYPES:
            self.assertIn(cls, CREATION_INTENT_TYPES)

    def test_ride_the_avalanche_rider_flash_and_trigger_counters_p2_sb_137(self) -> None:
        engine, db = _make_engine(seed=137)
        sink = _make_sink(engine, db)
        bear = _place_card(
            engine,
            _make_card(db, object_id="c_bear", ref="obj:c_bear", name="Grizzly Bears", owner="seat_a", controller="seat_a", zone="battlefield"),
        )
        rta_item = StackItem(
            ref="stack:rta_1",
            stack_id="rta_1",
            label=RIDE_THE_AVALANCHE_NAME,
            kind="spell",
            controller="seat_a",
            source_object_id="obj_rta",
            card_object_id="obj_rta",
            context={"effects": [{"op": RIDE_THE_AVALANCHE_OP, "p2_b4_17_version": 1, "player": "$controller"}]},
        )
        bound = bind_p2_b4_17_effect(sink, rta_item, rta_item.context["effects"][0])
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "seat_a")

        handler = RideTheAvalancheChoiceHandler()
        prep = handler.prepare(bound, sink)
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        comp = handler.complete(prep.continuation_effect, {"confirm": "resolve"}, sink)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], RideTheAvalancheIntent)

        actor, res = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "seat_a")
        self.assertEqual(res["active_riders"], 1)
        self.assertTrue(can_cast_with_ride_the_avalanche_flash(sink, "seat_a"))
        self.assertFalse(can_cast_with_ride_the_avalanche_flash(sink, "seat_b"))
        self.assertIn(RIDE_THE_AVALANCHE_RIDER_KEY, engine.state.players["seat_a"].stats)
        self.assertTrue(any(a.get("kind") == RIDE_THE_AVALANCHE_ANNOTATION for a in engine.state.annotations))
        self.assertTrue(any(ev.code == RIDE_THE_AVALANCHE_EVENT for ev in engine.state.events))

        # Casting the next spell consumes the rider and queues the delayed trigger
        created_refs = consume_ride_the_avalanche_on_cast(
            sink,
            "seat_a",
            cast_spell_object_id="obj_hill_giant",
            cast_spell_mana_value=4,
        )
        self.assertEqual(len(created_refs), 1)
        self.assertFalse(can_cast_with_ride_the_avalanche_flash(sink, "seat_a"))
        trig_item = engine.state.stack[-1]
        self.assertIsNone(trig_item.card_object_id)
        self.assertEqual(trig_item.kind, "triggered_ability")

        trig_effect = bind_p2_b4_17_effect(sink, trig_item, trig_item.context["effects"][0])
        trig_handler = RideTheAvalancheTriggerChoiceHandler()
        trig_prep = trig_handler.prepare(trig_effect, sink)
        self.assertIsInstance(trig_prep.request.choice, ObjectChoice)
        self.assertEqual(trig_prep.request.choice.minimum, 0)
        self.assertEqual(trig_prep.request.choice.maximum, 1)
        self.assertIn(bear.ref, trig_prep.request.choice.legal_refs)

        trig_comp = trig_handler.complete(trig_prep.continuation_effect, {"target_refs": [bear.ref]}, sink)
        self.assertIsInstance(trig_comp.intents[0], RideTheAvalancheTriggerIntent)
        _t_actor, t_res = execute_creation_intent(sink, trig_comp.intents[0])
        self.assertEqual(t_res["counters_added"], 4)
        self.assertEqual(bear.counters.get("+1/+1"), 4)
        self.assertTrue(any(ev.code == RIDE_THE_AVALANCHE_TRIGGER_EVENT for ev in engine.state.events))

    def test_ride_the_avalanche_trigger_optional_and_turn_expiry_p2_sb_137(self) -> None:
        engine, db = _make_engine(seed=138)
        sink = _make_sink(engine, db)
        intent = RideTheAvalancheIntent(
            actor="seat_a",
            source_object_id="obj_rta",
            stack_ref="stack:rta_2",
            reason="test",
        )
        execute_creation_intent(sink, intent)
        self.assertTrue(can_cast_with_ride_the_avalanche_flash(sink, "seat_a"))

        # Next turn expires the rider
        engine.state.turn_sequence += 1
        self.assertFalse(can_cast_with_ride_the_avalanche_flash(sink, "seat_a"))
        self.assertEqual(
            consume_ride_the_avalanche_on_cast(
                sink,
                "seat_a",
                cast_spell_object_id="obj_late_spell",
                cast_spell_mana_value=3,
            ),
            (),
        )

        # Trigger with no creatures on battlefield auto-continues cleanly
        trig_handler = RideTheAvalancheTriggerChoiceHandler()
        prep = trig_handler.prepare(
            {
                "op": RIDE_THE_AVALANCHE_TRIGGER_OP,
                "p2_b4_17_version": 1,
                "player": "seat_a",
                "_actor": "seat_a",
                "_source_object_id": "obj_rta",
                "_stack_ref": "stack:rta_trig_empty",
                "_mana_value": 5,
            },
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

    def test_song_of_inspiration_filters_nonpermanents_and_tier_low_p2_sb_137(self) -> None:
        engine, db = _make_engine(seed=139)
        sink = _make_sink(engine, db)
        elf = _place_card(
            engine,
            _make_card(db, object_id="g_elf", ref="obj:g_elf", name="Llanowar Elves", owner="seat_a", controller="seat_a", zone="graveyard"),
        )
        bear = _place_card(
            engine,
            _make_card(db, object_id="g_bear", ref="obj:g_bear", name="Grizzly Bears", owner="seat_a", controller="seat_a", zone="graveyard"),
        )
        _place_card(
            engine,
            _make_card(db, object_id="g_rta", ref="obj:g_rta", name=RIDE_THE_AVALANCHE_NAME, owner="seat_a", controller="seat_a", zone="graveyard"),
        )

        candidates = graveyard_permanent_refs(sink, "seat_a")
        self.assertEqual(set(candidates), {elf.ref, bear.ref})

        life_before = engine.state.players["seat_a"].life
        handler = SongOfInspirationChoiceHandler()
        prep = handler.prepare(
            {
                "op": SONG_OF_INSPIRATION_OP,
                "p2_b4_17_version": 1,
                "player": "seat_a",
                "_actor": "seat_a",
                "_source_object_id": "obj_song",
                "_stack_ref": "stack:song_low",
                "_d20_override": 10,  # 10 + (1 + 2) = 13 -> 1-14 tier
            },
            sink,
        )
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 2)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_refs": ["obj:g_rta"]}, sink)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_refs": [elf.ref, elf.ref]}, sink)

        comp = handler.complete(prep.continuation_effect, {"target_refs": [elf.ref, bear.ref]}, sink)
        self.assertIsInstance(comp.intents[0], SongOfInspirationIntent)
        _actor, res = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(res["total_mana_value"], 3)
        self.assertEqual(res["total_result"], 13)
        self.assertEqual(res["tier"], "1-14")
        self.assertEqual(res["life_gained"], 0)
        self.assertEqual(elf.zone, "hand")
        self.assertEqual(bear.zone, "hand")
        self.assertEqual(engine.state.players["seat_a"].life, life_before)
        self.assertTrue(any(ev.code == SONG_OF_INSPIRATION_EVENT for ev in engine.state.events))

    def test_song_of_inspiration_tier_high_gains_life_p2_sb_137(self) -> None:
        engine, db = _make_engine(seed=140)
        sink = _make_sink(engine, db)
        giant = _place_card(
            engine,
            _make_card(db, object_id="g_giant", ref="obj:g_giant", name="Hill Giant", owner="seat_a", controller="seat_a", zone="graveyard"),
        )
        bear = _place_card(
            engine,
            _make_card(db, object_id="g_bear2", ref="obj:g_bear2", name="Grizzly Bears", owner="seat_a", controller="seat_a", zone="graveyard"),
        )

        life_before = engine.state.players["seat_a"].life
        handler = SongOfInspirationChoiceHandler()
        prep = handler.prepare(
            {
                "op": SONG_OF_INSPIRATION_OP,
                "p2_b4_17_version": 1,
                "player": "seat_a",
                "_actor": "seat_a",
                "_source_object_id": "obj_song2",
                "_stack_ref": "stack:song_high",
                "_d20_override": 9,  # 9 + (4 + 2) = 15 -> 15+ tier
            },
            sink,
        )
        comp = handler.complete(prep.continuation_effect, {"target_refs": [giant.ref, bear.ref]}, sink)
        _actor, res = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(res["total_mana_value"], 6)
        self.assertEqual(res["total_result"], 15)
        self.assertEqual(res["tier"], "15+")
        self.assertEqual(res["life_gained"], 6)
        self.assertEqual(giant.zone, "hand")
        self.assertEqual(bear.zone, "hand")
        self.assertEqual(engine.state.players["seat_a"].life, life_before + 6)

    def test_song_of_inspiration_empty_graveyard_and_determinism_p2_sb_137(self) -> None:
        engine, db = _make_engine(seed=141)
        sink = _make_sink(engine, db)
        r1 = deterministic_d20_roll(sink, source_object_id="obj_s", stack_ref="stack:s1")
        r2 = deterministic_d20_roll(sink, source_object_id="obj_s", stack_ref="stack:s1")
        self.assertEqual(r1, r2)
        self.assertTrue(1 <= r1 <= 20)

        handler = SongOfInspirationChoiceHandler()
        prep = handler.prepare(
            {
                "op": SONG_OF_INSPIRATION_OP,
                "p2_b4_17_version": 1,
                "player": "seat_a",
                "_actor": "seat_a",
                "_source_object_id": "obj_s",
                "_stack_ref": "stack:s1",
            },
            sink,
        )
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        comp = handler.complete(prep.continuation_effect, {"confirm": "resolve"}, sink)
        _actor, res = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(res["roll"], r1)
        self.assertEqual(res["total_mana_value"], 0)
        self.assertEqual(res["returned_refs"], ())
        self.assertEqual(res["life_gained"], 0)


if __name__ == "__main__":
    unittest.main()
