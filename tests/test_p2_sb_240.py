"""Tests for P2 Stage B batch ``p2-sb-240`` (``p2-b5-60``):
- Band Together (``a8631e87-bfc3-463b-bdd1-974ea1d79ae4``)
- Time to Feed (``59642d6f-8a25-4f79-9e81-643eac775658``)
"""

from __future__ import annotations

import json
import pathlib
import unittest
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_band_time_runtime import (
    BAND_TOGETHER_ATTACKERS_OP,
    BAND_TOGETHER_CAPABILITY,
    BAND_TOGETHER_EVENT,
    BAND_TOGETHER_NAME,
    BAND_TOGETHER_OP,
    BAND_TOGETHER_ORACLE_ID,
    TIME_TO_FEED_CAPABILITY,
    TIME_TO_FEED_DEATH_EVENT,
    TIME_TO_FEED_EVENT,
    TIME_TO_FEED_FIGHTER_OP,
    TIME_TO_FEED_LIFE_GAIN,
    TIME_TO_FEED_NAME,
    TIME_TO_FEED_OP,
    TIME_TO_FEED_ORACLE_ID,
    TIME_TO_FEED_STATS_KEY,
    BandTogetherIntent,
    TimeToFeedIntent,
    bind_p2_b5_60_effect,
    trigger_time_to_feed_riders_for_death,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

_WIRE_SPEC_PATH = (
    pathlib.Path(__file__).resolve().parent.parent
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b5_60.json"
)


class _HarnessSink:
    """Minimal GameState sink matching CommanderEngine logging and lookup contracts."""

    def __init__(self, card_db: CardDatabase, *, turn_sequence: int = 1) -> None:
        self.card_db = card_db
        players = {
            "p1": PlayerState(seat="p1", name="p1", in_game=True, life=40),
            "p2": PlayerState(seat="p2", name="p2", in_game=True, life=40),
        }
        self.state = GameState(
            game_id="test-p2-sb-240",
            config=GameConfig(seed=240),
            turn_order=["p1", "p2"],
            players=players,
            cards={},
            deck_names={"p1": "D1", "p2": "D2"},
            commander_oracle_ids={"p1": [], "p2": []},
            current_turn=None,
            last_normal_turn_player=None,
        )
        self.state.turn_sequence = turn_sequence
        self.state.active_player = "p1"
        self.state.phase = "main"
        self.state.events = []
        self._next_event_id = 1

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        ev = Event(
            event_id=self._next_event_id,
            revision=self._next_event_id,
            turn_sequence=self.state.turn_sequence,
            active_player=self.state.active_player,
            phase=self.state.phase,
            step="",
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
        self._next_event_id += 1
        self.state.events.append(ev)

    def add_creature(
        self,
        *,
        object_id: str,
        ref: str,
        name: str,
        oracle_id: str,
        controller: str,
        owner: str | None = None,
        power: int = 2,
        toughness: int = 2,
        zone: str = "battlefield",
        keywords: tuple[str, ...] = (),
        counters: dict[str, int] | None = None,
    ) -> CardInstance:
        card_owner = owner or controller
        annotations: dict[str, Any] = {
            "type_line": "Creature",
            "power": power,
            "toughness": toughness,
            "keywords": list(keywords),
        }
        card = CardInstance(
            object_id=str(object_id),
            ref=ref,
            oracle_id=oracle_id,
            printed_name=name,
            marked_damage=0,
            annotations=annotations,
            zone=zone,
            owner=card_owner,
            controller=controller,
        )
        if counters:
            card.counters = dict(counters)
        self.state.cards[str(object_id)] = card
        self.state.players[card_owner].zones.setdefault(zone, []).append(str(object_id))
        return card


class TestP2Sb240(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_matches_db_p2_sb_240(self) -> None:
        spec = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(by_name), {BAND_TOGETHER_NAME, TIME_TO_FEED_NAME})

        for name, oracle_id, cap in (
            (BAND_TOGETHER_NAME, BAND_TOGETHER_ORACLE_ID, BAND_TOGETHER_CAPABILITY),
            (TIME_TO_FEED_NAME, TIME_TO_FEED_ORACLE_ID, TIME_TO_FEED_CAPABILITY),
        ):
            rec = self.card_db.lookup(name)
            self.assertEqual(rec.oracle_id, oracle_id)
            handler = by_name[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            self.assertEqual(len(handler["nodes"]), 1)
            node = handler["nodes"][0]
            self.assertTrue(node["lowerable"])
            self.assertIn(cap, node["capability_deps"])
            self.assertNotIn("(", node["match"]["exact_material"])
            self.assertIn(node["match"]["exact_material"], rec.oracle_text)

    def test_registry_and_stack_binding_p2_sb_240(self) -> None:
        registry = default_semantic_choice_registry()
        for op in (
            BAND_TOGETHER_OP,
            BAND_TOGETHER_ATTACKERS_OP,
            TIME_TO_FEED_OP,
            TIME_TO_FEED_FIGHTER_OP,
        ):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        item = StackItem(
            ref="stk_1",
            stack_id="1",
            label=BAND_TOGETHER_NAME,
            kind="spell",
            controller="p1",
            source_object_id="100",
            context={"effects": [{"op": BAND_TOGETHER_OP}]},
        )
        bound = bind_p2_b5_60_effect(None, item, {"op": BAND_TOGETHER_OP})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["source_ref"], "stk_1")

        # Verify 3-arg _bind_original_occurrence_result is importable and callable.
        self.assertTrue(callable(_bind_original_occurrence_result))

    def test_band_together_two_attackers_and_counters_p2_sb_240(self) -> None:
        sink = _HarnessSink(self.card_db)
        a1 = sink.add_creature(
            object_id="1",
            ref="obj_a1",
            name="Elf One",
            oracle_id=BAND_TOGETHER_ORACLE_ID,
            controller="p1",
            power=3,
            toughness=3,
        )
        a2 = sink.add_creature(
            object_id="2",
            ref="obj_a2",
            name="Elf Two",
            oracle_id=BAND_TOGETHER_ORACLE_ID,
            controller="p1",
            power=2,
            toughness=2,
            counters={"+1/+1": 1},
            keywords=("deathtouch",),
        )
        target = sink.add_creature(
            object_id="3",
            ref="obj_target",
            name="Ogre",
            oracle_id=TIME_TO_FEED_ORACLE_ID,
            controller="p2",
            power=4,
            toughness=6,
        )

        registry = default_semantic_choice_registry()
        h1 = registry.handler_for_operation(BAND_TOGETHER_OP)
        h2 = registry.handler_for_operation(BAND_TOGETHER_ATTACKERS_OP)
        item = StackItem(
            ref="stk_bt",
            stack_id="10",
            label=BAND_TOGETHER_NAME,
            kind="spell",
            controller="p1",
            source_object_id="101",
            context={"effects": [{"op": BAND_TOGETHER_OP}]},
        )

        prep1 = h1.prepare(sink, item, {"op": BAND_TOGETHER_OP, "controller": "p1", "source_ref": "stk_bt"})
        self.assertIsNotNone(prep1.request)
        comp1 = h1.complete(sink, item, prep1.continuation_effect, prep1.request, target.ref)
        self.assertEqual(len(comp1.prepend_effects), 1)

        eff2 = comp1.prepend_effects[0]
        prep2 = h2.prepare(sink, item, eff2)
        self.assertIsNotNone(prep2.request)
        # Target itself must not be selectable as one of the "other" creatures you control.
        self.assertNotIn(target.ref, prep2.request.choice.legal_refs)
        self.assertEqual(prep2.request.choice.minimum, 0)
        self.assertEqual(prep2.request.choice.maximum, 2)

        comp2 = h2.complete(sink, item, prep2.continuation_effect, prep2.request, [a1.ref, a2.ref])
        self.assertEqual(len(comp2.intents), 1)
        actor, details = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        # 3 (a1) + 3 (a2: 2 base + 1 counter) = 6 total damage
        self.assertEqual(target.marked_damage, 6)
        self.assertTrue(getattr(target, "deathtouch_damage", False))
        self.assertEqual(details["total_damage"], 6)
        self.assertEqual(sink.state.events[-1].code, BAND_TOGETHER_EVENT)

    def test_band_together_rejects_self_target_and_over_two_p2_sb_240(self) -> None:
        sink = _HarnessSink(self.card_db)
        a1 = sink.add_creature(object_id="1", ref="obj_a1", name="C1", oracle_id=BAND_TOGETHER_ORACLE_ID, controller="p1", power=2)
        a2 = sink.add_creature(object_id="2", ref="obj_a2", name="C2", oracle_id=BAND_TOGETHER_ORACLE_ID, controller="p1", power=2)
        a3 = sink.add_creature(object_id="3", ref="obj_a3", name="C3", oracle_id=BAND_TOGETHER_ORACLE_ID, controller="p1", power=2)

        registry = default_semantic_choice_registry()
        h2 = registry.handler_for_operation(BAND_TOGETHER_ATTACKERS_OP)
        item = StackItem(
            ref="stk_bt2",
            stack_id="11",
            label=BAND_TOGETHER_NAME,
            kind="spell",
            controller="p1",
            source_object_id="102",
            context={},
        )
        eff = {"op": BAND_TOGETHER_ATTACKERS_OP, "controller": "p1", "source_ref": "stk_bt2", "target_creature_ref": a1.ref}
        prep = h2.prepare(sink, item, eff)
        self.assertNotIn(a1.ref, prep.request.choice.legal_refs)

        with self.assertRaises(SemanticChoiceError):
            h2.complete(sink, item, prep.continuation_effect, prep.request, [a1.ref])
        with self.assertRaises(SemanticChoiceError):
            h2.complete(sink, item, prep.continuation_effect, prep.request, [a2.ref, a2.ref])
        with self.assertRaises(SemanticChoiceError):
            h2.complete(sink, item, prep.continuation_effect, prep.request, [a2.ref, a3.ref, a1.ref])

        # Zero attackers is legal ("up to two").
        comp_zero = h2.complete(sink, item, prep.continuation_effect, prep.request, [])
        _, details = execute_creation_intent(sink, comp_zero.intents[0])
        self.assertEqual(details["total_damage"], 0)
        self.assertFalse(details["fizzled"])

    def test_band_together_partial_and_full_fizzle_p2_sb_240(self) -> None:
        sink = _HarnessSink(self.card_db)
        a1 = sink.add_creature(object_id="1", ref="obj_a1", name="C1", oracle_id=BAND_TOGETHER_ORACLE_ID, controller="p1", power=3)
        a2 = sink.add_creature(object_id="2", ref="obj_a2", name="C2", oracle_id=BAND_TOGETHER_ORACLE_ID, controller="p1", power=4, zone="graveyard")
        target = sink.add_creature(object_id="3", ref="obj_t", name="T", oracle_id=TIME_TO_FEED_ORACLE_ID, controller="p2", power=1, toughness=5)

        _, details = execute_creation_intent(
            sink,
            BandTogetherIntent(
                controller="p1",
                source_ref="stk_p",
                target_creature_ref=target.ref,
                attacker_refs=(a1.ref, a2.ref),
            ),
        )
        self.assertFalse(details["fizzled"])
        self.assertEqual(target.marked_damage, 3)

        target.zone = "graveyard"
        _, fizz = execute_creation_intent(
            sink,
            BandTogetherIntent(
                controller="p1",
                source_ref="stk_f",
                target_creature_ref=target.ref,
                attacker_refs=(a1.ref,),
            ),
        )
        self.assertTrue(fizz["fizzled"])
        self.assertEqual(fizz["total_damage"], 0)

    def test_time_to_feed_fight_and_delayed_death_trigger_p2_sb_240(self) -> None:
        sink = _HarnessSink(self.card_db, turn_sequence=4)
        own = sink.add_creature(
            object_id="10",
            ref="obj_own",
            name="Beast",
            oracle_id=BAND_TOGETHER_ORACLE_ID,
            controller="p1",
            power=4,
            toughness=4,
        )
        opp = sink.add_creature(
            object_id="11",
            ref="obj_opp",
            name="Scout",
            oracle_id=TIME_TO_FEED_ORACLE_ID,
            controller="p2",
            power=2,
            toughness=3,
        )

        registry = default_semantic_choice_registry()
        h1 = registry.handler_for_operation(TIME_TO_FEED_OP)
        h2 = registry.handler_for_operation(TIME_TO_FEED_FIGHTER_OP)
        item = StackItem(
            ref="stk_ttf",
            stack_id="20",
            label=TIME_TO_FEED_NAME,
            kind="spell",
            controller="p1",
            source_object_id="200",
            context={"effects": [{"op": TIME_TO_FEED_OP}]},
        )

        prep1 = h1.prepare(sink, item, {"op": TIME_TO_FEED_OP, "controller": "p1", "source_ref": "stk_ttf"})
        self.assertEqual(prep1.request.choice.legal_refs, (opp.ref,))
        comp1 = h1.complete(sink, item, prep1.continuation_effect, prep1.request, opp.ref)

        prep2 = h2.prepare(sink, item, comp1.prepend_effects[0])
        self.assertEqual(prep2.request.choice.legal_refs, (own.ref,))
        comp2 = h2.complete(sink, item, prep2.continuation_effect, prep2.request, own.ref)

        actor, details = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["rider_created"])
        self.assertTrue(details["fought"])
        self.assertEqual(opp.marked_damage, 4)
        self.assertEqual(own.marked_damage, 2)
        self.assertEqual(sink.state.events[-1].code, TIME_TO_FEED_EVENT)

        # Wrong creature dying this turn does not trigger.
        self.assertEqual(trigger_time_to_feed_riders_for_death(sink, target_ref=own.ref, turn_sequence=4), 0)
        self.assertEqual(sink.state.players["p1"].life, 40)

        # Wrong turn does not trigger.
        self.assertEqual(trigger_time_to_feed_riders_for_death(sink, target_ref=opp.ref, turn_sequence=5), 0)
        self.assertEqual(sink.state.players["p1"].life, 40)

        # Matching creature dying this turn grants 3 life exactly once.
        gained = trigger_time_to_feed_riders_for_death(sink, target_ref=opp.ref, turn_sequence=4)
        self.assertEqual(gained, TIME_TO_FEED_LIFE_GAIN)
        self.assertEqual(sink.state.players["p1"].life, 43)
        self.assertEqual(sink.state.events[-1].code, TIME_TO_FEED_DEATH_EVENT)

        # Duplicate death notification does not re-trigger.
        self.assertEqual(trigger_time_to_feed_riders_for_death(sink, target_ref=opp.ref, turn_sequence=4), 0)
        self.assertEqual(sink.state.players["p1"].life, 43)

    def test_time_to_feed_rider_created_even_if_own_leaves_p2_sb_240(self) -> None:
        sink = _HarnessSink(self.card_db, turn_sequence=2)
        own = sink.add_creature(
            object_id="20",
            ref="obj_own_gone",
            name="Beast",
            oracle_id=BAND_TOGETHER_ORACLE_ID,
            controller="p1",
            power=5,
            toughness=5,
            zone="graveyard",
        )
        opp = sink.add_creature(
            object_id="21",
            ref="obj_opp_alive",
            name="Bear",
            oracle_id=TIME_TO_FEED_ORACLE_ID,
            controller="p2",
            power=2,
            toughness=2,
        )

        _, details = execute_creation_intent(
            sink,
            TimeToFeedIntent(
                controller="p1",
                source_ref="stk_ttf2",
                opponent_creature_ref=opp.ref,
                own_creature_ref=own.ref,
                turn_sequence=2,
            ),
        )
        self.assertTrue(details["rider_created"])
        self.assertFalse(details["fought"])
        self.assertEqual(opp.marked_damage, 0)
        self.assertEqual(len(sink.state.players["p1"].stats[TIME_TO_FEED_STATS_KEY]), 1)

        # Even without fighting, if the opponent's creature dies this turn, gain 3 life.
        self.assertEqual(trigger_time_to_feed_riders_for_death(sink, target_object_id=opp.object_id, turn_sequence=2), 3)
        self.assertEqual(sink.state.players["p1"].life, 43)

    def test_time_to_feed_fizzles_when_both_illegal_p2_sb_240(self) -> None:
        sink = _HarnessSink(self.card_db, turn_sequence=3)
        own = sink.add_creature(object_id="30", ref="obj_o", name="A", oracle_id=BAND_TOGETHER_ORACLE_ID, controller="p1", zone="graveyard")
        opp = sink.add_creature(object_id="31", ref="obj_p", name="B", oracle_id=TIME_TO_FEED_ORACLE_ID, controller="p2", zone="exile")

        _, details = execute_creation_intent(
            sink,
            TimeToFeedIntent(
                controller="p1",
                source_ref="stk_ttf3",
                opponent_creature_ref=opp.ref,
                own_creature_ref=own.ref,
                turn_sequence=3,
            ),
        )
        self.assertTrue(details["fizzled"])
        self.assertFalse(details["rider_created"])
        self.assertFalse(details["fought"])
        self.assertNotIn(TIME_TO_FEED_STATS_KEY, sink.state.players["p1"].stats)


if __name__ == "__main__":
    unittest.main()
