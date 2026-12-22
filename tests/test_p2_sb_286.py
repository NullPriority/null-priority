"""Unit tests for P2 Stage B batch ``p2-sb-286`` (bundle ``p2-b6-46``).

Cards covered:
1. Miraculous Recovery (``cea73a4b-e10a-4517-a92b-24a08321009f``)
2. Ob Nixilis's Cruelty (``c638957f-88bf-40c2-834c-2be39d73bf41``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.reanimate_graveyard_miraculous_ob_runtime import (
    MIRACULOUS_RECOVERY_CAPABILITY,
    MIRACULOUS_RECOVERY_EVENT,
    MIRACULOUS_RECOVERY_NAME,
    MIRACULOUS_RECOVERY_OP,
    MIRACULOUS_RECOVERY_ORACLE_ID,
    OB_NIXILISS_CRUELTY_CAPABILITY,
    OB_NIXILISS_CRUELTY_EVENT,
    OB_NIXILISS_CRUELTY_EXILED_EVENT,
    OB_NIXILISS_CRUELTY_NAME,
    OB_NIXILISS_CRUELTY_OP,
    OB_NIXILISS_CRUELTY_ORACLE_ID,
    MiraculousRecoveryIntent,
    ObNixilissCrueltyIntent,
    bind_p2_b6_46_effect,
    effective_creature_stats_with_b6_46,
    has_ob_nixiliss_cruelty_exile_replacement,
    legal_battlefield_creatures,
    legal_own_graveyard_creatures,
    replace_death_with_exile_if_cruel,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_46.json"
FRAGMENT_PATH = ROOT / "tests" / "fixtures" / "cap-fragments" / "p2_sb_286.json"


class _FakeSink:
    """Minimal GameState + event sink mirroring engine contract."""

    def __init__(self, card_db: CardDatabase | None = None) -> None:
        self.card_db = card_db
        p1 = PlayerState(seat="p1", name="p1", in_game=True)
        p2 = PlayerState(seat="p2", name="p2", in_game=True)
        for p in (p1, p2):
            for z in ("library", "hand", "battlefield", "graveyard", "exile", "command", "stack"):
                p.zones.setdefault(z, [])
        self.state = GameState(
            game_id="test_p2_sb_286",
            config=GameConfig(seed=42),
            players={"p1": p1, "p2": p2},
            turn_order=["p1", "p2"],
            cards={},
            deck_names={"p1": "D1", "p2": "D2"},
            commander_oracle_ids={"p1": [], "p2": []},
            current_turn=None,
            last_normal_turn_player=None,
        )
        self.state.turn_sequence = 3
        self.state.active_player = "p1"
        self.state.phase = "main1"
        self.state.stack = []
        self._event_seq = 0
        self._revision = 0

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any],
    ) -> None:
        self._event_seq += 1
        self._revision += 1
        self.state.events.append(
            Event(
                event_id=self._event_seq,
                revision=self._revision,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player,
                phase=self.state.phase,
                step="main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )

    def add_card(
        self,
        *,
        object_id: str,
        ref: str,
        oracle_id: str,
        printed_name: str,
        zone: str,
        owner: str,
        controller: str | None = None,
        type_line: str = "Creature — Human",
        power: int = 2,
        toughness: int = 2,
        is_token: bool = False,
    ) -> CardInstance:
        ctrl = controller or owner
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=oracle_id,
            printed_name=printed_name,
            marked_damage=0,
            annotations={
                "type_line": type_line,
                "power": power,
                "toughness": toughness,
            },
            zone=zone,
            owner=owner,
            controller=ctrl,
            is_token=is_token,
        )
        self.state.cards[object_id] = card
        zone_owner = ctrl if zone == "battlefield" else owner
        self.state.players[zone_owner].zones.setdefault(zone, []).append(object_id)
        return card

    def make_stack_item(
        self,
        *,
        ref: str,
        label: str,
        controller: str,
        op: str,
        source_object_id: str = "900",
    ) -> StackItem:
        return StackItem(
            ref=ref,
            stack_id=str(ref),
            label=label,
            kind="spell",
            controller=controller,
            source_object_id=source_object_id,
            context={"effects": [{"op": op, "player": "$controller"}]},
        )


class TestP2SB286(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_fragment_match_db_p2_sb_286(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        expected = {
            MIRACULOUS_RECOVERY_NAME: (
                MIRACULOUS_RECOVERY_ORACLE_ID,
                MIRACULOUS_RECOVERY_OP,
                MIRACULOUS_RECOVERY_CAPABILITY,
            ),
            OB_NIXILISS_CRUELTY_NAME: (
                OB_NIXILISS_CRUELTY_ORACLE_ID,
                OB_NIXILISS_CRUELTY_OP,
                OB_NIXILISS_CRUELTY_CAPABILITY,
            ),
        }
        seen_caps: set[str] = set()
        for handler in spec["handlers"]:
            name = handler["card_name"]
            self.assertIn(name, expected)
            oid, op, cap = expected[name]
            rec = self.card_db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            self.assertEqual(rec.name, name)
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            node = handler["nodes"][0]
            self.assertEqual(node["match"]["exact_material"], rec.oracle_text)
            self.assertEqual(node["effects"][0]["op"], op)
            self.assertIn(cap, node["capability_deps"])
            seen_caps.add(cap)

        frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["schema_version"], 1)
        self.assertEqual(frag["batch_id"], "p2-sb-286")
        self.assertNotIn("test_modules", frag)
        self.assertEqual(set(frag["capabilities"]), seen_caps)
        frag_oids = {c["name"]: c["oracle_id"] for c in frag["cards"]}
        self.assertEqual(frag_oids[MIRACULOUS_RECOVERY_NAME], MIRACULOUS_RECOVERY_ORACLE_ID)
        self.assertEqual(frag_oids[OB_NIXILISS_CRUELTY_NAME], OB_NIXILISS_CRUELTY_ORACLE_ID)

    def test_registry_and_stack_binding_p2_sb_286(self) -> None:
        registry = default_semantic_choice_registry()
        self.assertIn(MIRACULOUS_RECOVERY_OP, registry.operations)
        self.assertIn(OB_NIXILISS_CRUELTY_OP, registry.operations)
        h_mr = registry.handler_for_operation(MIRACULOUS_RECOVERY_OP)
        h_on = registry.handler_for_operation(OB_NIXILISS_CRUELTY_OP)
        self.assertEqual(h_mr.capability, MIRACULOUS_RECOVERY_CAPABILITY)
        self.assertEqual(h_on.capability, OB_NIXILISS_CRUELTY_CAPABILITY)
        self.assertEqual(h_mr.schema_version, 1)
        self.assertEqual(h_on.schema_version, 1)

        sink = _FakeSink(self.card_db)
        item = sink.make_stack_item(
            ref="stack_mr_1",
            label=MIRACULOUS_RECOVERY_NAME,
            controller="p1",
            op=MIRACULOUS_RECOVERY_OP,
        )
        bound = bind_p2_b6_46_effect(sink, item, {"op": MIRACULOUS_RECOVERY_OP, "player": "$controller"})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["source_ref"], "stack_mr_1")
        self.assertIsNone(_bind_original_occurrence_result(sink, item, {"op": "unrelated_op"}))

    def test_miraculous_recovery_reanimates_and_adds_counter_p2_sb_286(self) -> None:
        sink = _FakeSink(self.card_db)
        gy_creature = sink.add_card(
            object_id="10",
            ref="obj_gy_bear",
            oracle_id=MIRACULOUS_RECOVERY_ORACLE_ID,
            printed_name="Grizzly Bears",
            zone="graveyard",
            owner="p1",
            type_line="Creature — Bear",
            power=2,
            toughness=2,
        )
        sink.add_card(
            object_id="11",
            ref="obj_opp_gy",
            oracle_id=MIRACULOUS_RECOVERY_ORACLE_ID,
            printed_name="Opponent Bear",
            zone="graveyard",
            owner="p2",
            type_line="Creature — Bear",
            power=2,
            toughness=2,
        )
        sink.add_card(
            object_id="12",
            ref="obj_gy_land",
            oracle_id=MIRACULOUS_RECOVERY_ORACLE_ID,
            printed_name="Plains",
            zone="graveyard",
            owner="p1",
            type_line="Basic Land — Plains",
        )
        self.assertEqual(legal_own_graveyard_creatures(sink, "p1"), ("obj_gy_bear",))

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MIRACULOUS_RECOVERY_OP)
        item = sink.make_stack_item(
            ref="stack_mr_2",
            label=MIRACULOUS_RECOVERY_NAME,
            controller="p1",
            op=MIRACULOUS_RECOVERY_OP,
        )
        effect = {"op": MIRACULOUS_RECOVERY_OP, "controller": "p1", "source_ref": "stack_mr_2"}
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("obj_gy_bear",))
        self.assertEqual(prep.request.choice.zones, ("graveyard",))
        self.assertEqual(prep.request.choice.maximum, 1)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, effect, prep.request, "obj_opp_gy")

        completion = handler.complete(sink, item, effect, prep.request, "obj_gy_bear")
        self.assertEqual(len(completion.intents), 1)
        intent = completion.intents[0]
        self.assertIsInstance(intent, MiraculousRecoveryIntent)

        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(details["returned"])
        self.assertEqual(details["counters_added"], 1)
        self.assertEqual(gy_creature.zone, "battlefield")
        self.assertEqual(gy_creature.controller, "p1")
        self.assertIn("10", sink.state.players["p1"].zones["battlefield"])
        self.assertNotIn("10", sink.state.players["p1"].zones["graveyard"])
        self.assertEqual(gy_creature.counters.get("+1/+1"), 1)
        self.assertEqual(effective_creature_stats_with_b6_46(sink, gy_creature), (3, 3))
        self.assertEqual(sink.state.events[-1].code, MIRACULOUS_RECOVERY_EVENT)

    def test_miraculous_recovery_no_targets_and_fizzle_p2_sb_286(self) -> None:
        sink = _FakeSink(self.card_db)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MIRACULOUS_RECOVERY_OP)
        item = sink.make_stack_item(
            ref="stack_mr_3",
            label=MIRACULOUS_RECOVERY_NAME,
            controller="p1",
            op=MIRACULOUS_RECOVERY_OP,
        )
        prep = handler.prepare(
            sink,
            item,
            {"op": MIRACULOUS_RECOVERY_OP, "controller": "p1", "source_ref": "stack_mr_3"},
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertFalse(prep.continuation_effect)

        actor, details = execute_creation_intent(
            sink,
            MiraculousRecoveryIntent(
                controller="p1",
                source_ref="stack_mr_3",
                target_ref="missing_ref",
            ),
        )
        self.assertEqual(actor, "p1")
        self.assertTrue(details["fizzled"])
        self.assertFalse(details["returned"])

    def test_ob_nixiliss_cruelty_shrink_and_exile_on_death_p2_sb_286(self) -> None:
        sink = _FakeSink(self.card_db)
        titan = sink.add_card(
            object_id="20",
            ref="obj_opp_titan",
            oracle_id=OB_NIXILISS_CRUELTY_ORACLE_ID,
            printed_name="Primeval Titan",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Giant",
            power=6,
            toughness=6,
        )
        self.assertEqual(legal_battlefield_creatures(sink), ("obj_opp_titan",))

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(OB_NIXILISS_CRUELTY_OP)
        item = sink.make_stack_item(
            ref="stack_on_1",
            label=OB_NIXILISS_CRUELTY_NAME,
            controller="p1",
            op=OB_NIXILISS_CRUELTY_OP,
        )
        effect = {"op": OB_NIXILISS_CRUELTY_OP, "controller": "p1", "source_ref": "stack_on_1"}
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("obj_opp_titan",))

        completion = handler.complete(sink, item, effect, prep.request, "obj_opp_titan")
        intent = completion.intents[0]
        self.assertIsInstance(intent, ObNixilissCrueltyIntent)

        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["power_delta"], -5)
        self.assertEqual(details["toughness_delta"], -5)
        self.assertTrue(details["exile_replacement_active"])
        self.assertEqual(sink.state.events[-1].code, OB_NIXILISS_CRUELTY_EVENT)

        # Stats are 1/1 this turn, back to 6/6 on the next turn.
        self.assertEqual(effective_creature_stats_with_b6_46(sink, titan), (1, 1))
        self.assertEqual(effective_creature_stats_with_b6_46(sink, titan, turn_sequence=4), (6, 6))

        # Replacement does not apply next turn, does apply this turn.
        self.assertIsNone(has_ob_nixiliss_cruelty_exile_replacement(sink, titan, turn_sequence=4))
        self.assertEqual(has_ob_nixiliss_cruelty_exile_replacement(sink, titan), "p1")
        self.assertFalse(replace_death_with_exile_if_cruel(sink, titan, turn_sequence=4))
        self.assertEqual(titan.zone, "battlefield")

        # Dying for any reason this turn exiles instead.
        self.assertTrue(replace_death_with_exile_if_cruel(sink, titan))
        self.assertEqual(titan.zone, "exile")
        self.assertIn("20", sink.state.players["p2"].zones["exile"])
        self.assertNotIn("20", sink.state.players["p2"].zones["battlefield"])
        self.assertEqual(sink.state.events[-1].code, OB_NIXILISS_CRUELTY_EXILED_EVENT)

    def test_ob_nixiliss_cruelty_no_targets_and_fizzle_p2_sb_286(self) -> None:
        sink = _FakeSink(self.card_db)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(OB_NIXILISS_CRUELTY_OP)
        item = sink.make_stack_item(
            ref="stack_on_2",
            label=OB_NIXILISS_CRUELTY_NAME,
            controller="p1",
            op=OB_NIXILISS_CRUELTY_OP,
        )
        prep = handler.prepare(
            sink,
            item,
            {"op": OB_NIXILISS_CRUELTY_OP, "controller": "p1", "source_ref": "stack_on_2"},
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertFalse(prep.continuation_effect)

        actor, details = execute_creation_intent(
            sink,
            ObNixilissCrueltyIntent(
                controller="p1",
                source_ref="stack_on_2",
                target_ref="missing_creature",
                turn_sequence=3,
            ),
        )
        self.assertEqual(actor, "p1")
        self.assertTrue(details["fizzled"])
        self.assertFalse(details["exile_replacement_active"])


if __name__ == "__main__":
    unittest.main()
