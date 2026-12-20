"""Unit tests for P2 Stage B batch ``p2-sb-280`` (bundle ``p2-b6-40``).

Covers:
1. Tandem Takedown (Instant, {1}{G}{G})
   - Two target creatures you control get +1/+0 until end of turn and deal
     damage equal to their pumped power to another target creature,
     planeswalker, or battle.
   - Zero or one own creature target ("up to two").
   - Cannot target one of the chosen own creatures as the "another target".
   - If all targets become illegal before resolution, spell fizzles cleanly.
   - If only the defender becomes illegal, own creatures still get +1/+0.
   - Planeswalker loses loyalty counters; battle loses defense counters.
2. Porcelain Zealot (Creature — Phyrexian Soldier, {3}{W}, 2/3)
   - Non-toxic creature you control gets +1/+1 until end of turn.
   - Creature with toxic gets +2/+2 instead (NOT +3/+3).
   - Granted toxic keyword until end of turn also triggers the +2/+2 replacement.
   - Target leaving battlefield or changing controller fizzles cleanly.
3. Wire spec & registry integration.
"""

from __future__ import annotations

import json
import pathlib
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.static_control_tandem_porcelain_runtime import (
    PORCELAIN_ZEALOT_CAPABILITY,
    PORCELAIN_ZEALOT_EVENT,
    PORCELAIN_ZEALOT_OP,
    TANDEM_TAKEDOWN_CAPABILITY,
    TANDEM_TAKEDOWN_EVENT,
    TANDEM_TAKEDOWN_OP,
    TANDEM_TAKEDOWN_TARGET_OP,
    PorcelainZealotIntent,
    TandemTakedownIntent,
    _effective_int_stat,
    bind_p2_b6_40_effect,
    card_has_toxic,
)
from tests.common import resolve_pinned_card_db

TANDEM_TAKEDOWN_OID = "e8b0edb8-6a69-4760-9bcd-969c6c898a16"
PORCELAIN_ZEALOT_OID = "4c11bda3-903f-4b7c-9e5e-f6c5c91977cf"
GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
HILL_GIANT_OID = "342199e0-15b6-4824-83da-25caef2592b3"
BLOATED_CONTAMINATOR_OID = "090018e0-4dcb-4b3c-b4e0-7ba62de0484d"
TAMIYO_OID = "021b4745-4a15-462c-a6b0-2dee1dc9d196"
OCCUPATION_OF_KULRATH_OID = "99763d8f-a251-47b9-83e6-153a023628c0"


class _FakeSink:
    """Minimal GameState + CardDatabase host for Stage B intent/choice tests."""

    def __init__(self, card_db: CardDatabase, *, turn_sequence: int = 1) -> None:
        self.card_db = card_db
        p1 = PlayerState(seat="p1", name="p1", in_game=True)
        p2 = PlayerState(seat="p2", name="p2", in_game=True)
        p1.zones.setdefault("battlefield", [])
        p1.zones.setdefault("stack", [])
        p2.zones.setdefault("battlefield", [])
        p2.zones.setdefault("stack", [])
        self.state = GameState(
            game_id="test-p2-sb-280",
            config=GameConfig(seed=42),
            players={"p1": p1, "p2": p2},
            turn_order=["p1", "p2"],
            cards={},
            deck_names={"p1": "d1", "p2": "d2"},
            commander_oracle_ids={"p1": [], "p2": []},
            current_turn=None,
            last_normal_turn_player=None,
        )
        self.state.turn_sequence = turn_sequence
        self.state.active_player = "p1"
        self.state.phase = "main1"
        self.state.step = "main"
        self._event_seq = 0

    def add_card(
        self,
        object_id: str,
        ref: str,
        oracle_id: str,
        printed_name: str,
        *,
        owner: str = "p1",
        controller: str | None = None,
        zone: str = "battlefield",
        counters: dict[str, int] | None = None,
        annotations: dict | None = None,
    ) -> CardInstance:
        ctrl = controller if controller is not None else owner
        card = CardInstance(
            object_id=str(object_id),
            ref=ref,
            oracle_id=oracle_id,
            printed_name=printed_name,
            marked_damage=0,
            annotations=dict(annotations) if annotations is not None else {},
            zone=zone,
            owner=owner,
            controller=ctrl,
        )
        if counters:
            card.counters = dict(counters)
        self.state.cards[str(object_id)] = card
        self.state.players[ctrl].zones.setdefault(zone, []).append(str(object_id))
        return card

    def make_stack_item(
        self,
        ref: str,
        label: str,
        kind: str,
        controller: str,
        source_object_id: str,
        effect: dict,
    ) -> StackItem:
        return StackItem(
            ref=ref,
            stack_id=f"stack_{ref}",
            label=label,
            kind=kind,
            controller=controller,
            source_object_id=source_object_id,
            context={"effects": [effect]},
        )

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self._event_seq += 1
        self.state.events.append(
            Event(
                event_id=self._event_seq,
                revision=self._event_seq,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player,
                phase=self.state.phase,
                step=self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


class TestP2SB280(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_registry_and_wire_spec_p2_sb_280(self) -> None:
        self.assertIn(TANDEM_TAKEDOWN_OP, self.registry.operations)
        self.assertIn(TANDEM_TAKEDOWN_TARGET_OP, self.registry.operations)
        self.assertIn(PORCELAIN_ZEALOT_OP, self.registry.operations)

        for op, cap in (
            (TANDEM_TAKEDOWN_OP, TANDEM_TAKEDOWN_CAPABILITY),
            (TANDEM_TAKEDOWN_TARGET_OP, TANDEM_TAKEDOWN_CAPABILITY),
            (PORCELAIN_ZEALOT_OP, PORCELAIN_ZEALOT_CAPABILITY),
        ):
            handler = self.registry.handler_for_operation(op)
            self.assertEqual(handler.operation, op)
            self.assertEqual(handler.capability, cap)
            self.assertEqual(handler.schema_version, 1)
            self.assertIn(cap, handler.capability_dependencies)

        spec_path = (
            pathlib.Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b6_40.json"
        )
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn("Tandem Takedown", by_name)
        self.assertIn("Porcelain Zealot", by_name)

        for name, oid in (
            ("Tandem Takedown", TANDEM_TAKEDOWN_OID),
            ("Porcelain Zealot", PORCELAIN_ZEALOT_OID),
        ):
            rec = self.card_db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            node = by_name[name]["nodes"][0]
            self.assertEqual(node["match"]["exact_material"], rec.oracle_text)

    def test_tandem_takedown_two_creatures_pump_and_bite_creature_p2_sb_280(self) -> None:
        sink = _FakeSink(self.card_db, turn_sequence=2)
        bear = sink.add_card("1", "bear_1", GRIZZLY_BEARS_OID, "Grizzly Bears", owner="p1")
        giant = sink.add_card("2", "giant_1", HILL_GIANT_OID, "Hill Giant", owner="p1")
        opp = sink.add_card("3", "opp_1", BLOATED_CONTAMINATOR_OID, "Bloated Contaminator", owner="p2")

        item = sink.make_stack_item(
            "tt_1",
            "Tandem Takedown",
            "spell",
            "p1",
            "100",
            {"op": TANDEM_TAKEDOWN_OP, "player": "$controller"},
        )
        bound = bind_p2_b6_40_effect(sink, item, {"op": TANDEM_TAKEDOWN_OP, "player": "$controller"})
        self.assertIsNotNone(bound)

        h1 = self.registry.handler_for_operation(TANDEM_TAKEDOWN_OP)
        prep1 = h1.prepare(sink, item, bound)
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.choice.minimum, 0)
        self.assertEqual(prep1.request.choice.maximum, 2)
        comp1 = h1.complete(sink, item, bound, prep1.request, ["bear_1", "giant_1"])
        self.assertEqual(len(comp1.prepend_effects), 1)

        next_effect = comp1.prepend_effects[0]
        h2 = self.registry.handler_for_operation(TANDEM_TAKEDOWN_TARGET_OP)
        prep2 = h2.prepare(sink, item, next_effect)
        self.assertIsNotNone(prep2.request)
        # Chosen own creatures must be excluded ("another target").
        self.assertNotIn("bear_1", prep2.request.choice.legal_refs)
        self.assertNotIn("giant_1", prep2.request.choice.legal_refs)
        self.assertIn("opp_1", prep2.request.choice.legal_refs)

        with self.assertRaises(SemanticChoiceError):
            h2.complete(sink, item, next_effect, prep2.request, "bear_1")

        comp2 = h2.complete(sink, item, next_effect, prep2.request, "opp_1")
        self.assertEqual(len(comp2.intents), 1)
        intent = comp2.intents[0]
        self.assertIsInstance(intent, TandemTakedownIntent)

        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        # Grizzly Bears: 2+1=3; Hill Giant: 3+1=4 => total 7 damage
        self.assertEqual(_effective_int_stat(sink, bear, "power"), 3)
        self.assertEqual(_effective_int_stat(sink, bear, "toughness"), 2)
        self.assertEqual(_effective_int_stat(sink, giant, "power"), 4)
        self.assertEqual(_effective_int_stat(sink, giant, "toughness"), 3)
        self.assertEqual(opp.marked_damage, 7)
        self.assertEqual(details["total_damage"], 7)
        self.assertEqual(sink.state.events[-1].code, TANDEM_TAKEDOWN_EVENT)

    def test_tandem_takedown_planeswalker_and_battle_damage_p2_sb_280(self) -> None:
        sink = _FakeSink(self.card_db, turn_sequence=3)
        sink.add_card("1", "bear_1", GRIZZLY_BEARS_OID, "Grizzly Bears", owner="p1")
        pw = sink.add_card(
            "2", "pw_1", TAMIYO_OID, "Tamiyo, Compleated Sage", owner="p2", counters={"loyalty": 5}
        )
        battle = sink.add_card(
            "3", "battle_1", OCCUPATION_OF_KULRATH_OID, "Occupation of Kulrath", owner="p2", counters={"defense": 2}
        )

        # Bear (2+1=3) hits planeswalker (5 -> 2 loyalty)
        intent_pw = TandemTakedownIntent(
            controller="p1",
            source_ref="tt_pw",
            own_creature_refs=("bear_1",),
            target_ref="pw_1",
            turn_sequence=3,
        )
        _, details_pw = execute_creation_intent(sink, intent_pw)
        self.assertEqual(details_pw["total_damage"], 3)
        self.assertEqual(pw.counters["loyalty"], 2)

        # Bear (already 3, +1=4) hits battle (2 -> 0 defense)
        intent_battle = TandemTakedownIntent(
            controller="p1",
            source_ref="tt_battle",
            own_creature_refs=("bear_1",),
            target_ref="battle_1",
            turn_sequence=3,
        )
        _, details_battle = execute_creation_intent(sink, intent_battle)
        self.assertEqual(details_battle["total_damage"], 4)
        self.assertEqual(battle.counters["defense"], 0)

    def test_tandem_takedown_zero_own_and_illegal_defender_and_fizzle_p2_sb_280(self) -> None:
        sink = _FakeSink(self.card_db, turn_sequence=1)
        bear = sink.add_card("1", "bear_1", GRIZZLY_BEARS_OID, "Grizzly Bears", owner="p1")
        opp = sink.add_card("2", "opp_1", HILL_GIANT_OID, "Hill Giant", owner="p2")

        # 0 own creatures ("up to two") resolves with 0 damage
        zero_intent = TandemTakedownIntent(
            controller="p1",
            source_ref="tt_zero",
            own_creature_refs=(),
            target_ref="opp_1",
            turn_sequence=1,
        )
        _, zero_details = execute_creation_intent(sink, zero_intent)
        self.assertFalse(zero_details["fizzled"])
        self.assertEqual(zero_details["total_damage"], 0)
        self.assertEqual(opp.marked_damage, 0)

        # Illegal defender: bear still gets +1/+0
        opp.zone = "graveyard"
        partial_intent = TandemTakedownIntent(
            controller="p1",
            source_ref="tt_partial",
            own_creature_refs=("bear_1",),
            target_ref="opp_1",
            turn_sequence=1,
        )
        _, partial_details = execute_creation_intent(sink, partial_intent)
        self.assertFalse(partial_details["fizzled"])
        self.assertFalse(partial_details["target_legal"])
        self.assertEqual(_effective_int_stat(sink, bear, "power"), 3)
        self.assertEqual(partial_details["total_damage"], 0)

        # All targets illegal -> fizzles
        bear.zone = "graveyard"
        fizzle_intent = TandemTakedownIntent(
            controller="p1",
            source_ref="tt_fizzle",
            own_creature_refs=("bear_1",),
            target_ref="opp_1",
            turn_sequence=1,
        )
        _, fizzle_details = execute_creation_intent(sink, fizzle_intent)
        self.assertTrue(fizzle_details["fizzled"])
        self.assertEqual(fizzle_details["total_damage"], 0)

    def test_porcelain_zealot_non_toxic_vs_toxic_p2_sb_280(self) -> None:
        sink = _FakeSink(self.card_db, turn_sequence=4)
        bear = sink.add_card("1", "bear_1", GRIZZLY_BEARS_OID, "Grizzly Bears", owner="p1")
        toxic_beast = sink.add_card(
            "2", "toxic_1", BLOATED_CONTAMINATOR_OID, "Bloated Contaminator", owner="p1"
        )
        self.assertFalse(card_has_toxic(sink, bear))
        self.assertTrue(card_has_toxic(sink, toxic_beast))

        item = sink.make_stack_item(
            "pz_1",
            "Porcelain Zealot",
            "trigger",
            "p1",
            "10",
            {"op": PORCELAIN_ZEALOT_OP, "player": "$controller"},
        )
        handler = self.registry.handler_for_operation(PORCELAIN_ZEALOT_OP)
        bound = bind_p2_b6_40_effect(sink, item, {"op": PORCELAIN_ZEALOT_OP, "player": "$controller"})
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(set(prep.request.choice.legal_refs), {"bear_1", "toxic_1"})

        # Non-toxic gets +1/+1
        comp_bear = handler.complete(sink, item, bound, prep.request, "bear_1")
        _, det_bear = execute_creation_intent(sink, comp_bear.intents[0])
        self.assertFalse(det_bear["has_toxic"])
        self.assertEqual(det_bear["power_delta"], 1)
        self.assertEqual(det_bear["toughness_delta"], 1)
        self.assertEqual(_effective_int_stat(sink, bear, "power"), 3)
        self.assertEqual(_effective_int_stat(sink, bear, "toughness"), 3)

        # Toxic gets +2/+2 instead (NOT +1/+1 + +2/+2)
        comp_toxic = handler.complete(sink, item, bound, prep.request, "toxic_1")
        _, det_toxic = execute_creation_intent(sink, comp_toxic.intents[0])
        self.assertTrue(det_toxic["has_toxic"])
        self.assertEqual(det_toxic["power_delta"], 2)
        self.assertEqual(det_toxic["toughness_delta"], 2)
        self.assertEqual(_effective_int_stat(sink, toxic_beast, "power"), 6)
        self.assertEqual(_effective_int_stat(sink, toxic_beast, "toughness"), 6)
        self.assertEqual(sink.state.events[-1].code, PORCELAIN_ZEALOT_EVENT)

    def test_porcelain_zealot_granted_toxic_and_fizzle_p2_sb_280(self) -> None:
        sink = _FakeSink(self.card_db, turn_sequence=5)
        bear = sink.add_card("1", "bear_1", GRIZZLY_BEARS_OID, "Grizzly Bears", owner="p1")
        sink.state.players["p1"].stats.setdefault("external_grants", []).append(
            {
                "target_ref": "bear_1",
                "granted_keywords": ["toxic 1"],
                "expires": "end_of_turn",
                "turn_sequence": 5,
            }
        )
        self.assertTrue(card_has_toxic(sink, bear))
        intent = PorcelainZealotIntent(
            controller="p1",
            source_ref="pz_2",
            target_ref="bear_1",
            turn_sequence=5,
        )
        _, det = execute_creation_intent(sink, intent)
        self.assertTrue(det["has_toxic"])
        self.assertEqual(det["power_delta"], 2)
        self.assertEqual(_effective_int_stat(sink, bear, "power"), 4)
        self.assertEqual(_effective_int_stat(sink, bear, "toughness"), 4)

        # Fizzles if target leaves battlefield
        bear.zone = "exile"
        _, det_fizzle = execute_creation_intent(sink, intent)
        self.assertTrue(det_fizzle["fizzled"])
        self.assertEqual(det_fizzle["power_delta"], 0)


if __name__ == "__main__":
    unittest.main()
