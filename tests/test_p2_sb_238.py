"""Focused Stage B unit tests for P2 Batch 5 ``p2-sb-238`` (``p2-b5-58``):

1. Judgment Bolt (``aad9f9f2-4c6b-48d0-80bd-77b73a9ea5f1``)
2. Sahagin (``24310f49-2156-4c0d-b3b1-40ca3182474f``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.static_control_judgment_sahagin_runtime import (
    JUDGMENT_BOLT_CAPABILITY,
    JUDGMENT_BOLT_EVENT,
    JUDGMENT_BOLT_NAME,
    JUDGMENT_BOLT_OP,
    JUDGMENT_BOLT_ORACLE_ID,
    P2_B5_58_ORACLE_IDS,
    SAHAGIN_CAPABILITY,
    SAHAGIN_EVENT,
    SAHAGIN_NAME,
    SAHAGIN_OP,
    SAHAGIN_ORACLE_ID,
    JudgmentBoltIntent,
    SahaginTriggerIntent,
    count_controlled_equipment,
    is_sahagin_unblockable,
    legal_creature_targets,
    sahagin_trigger_qualifies,
)
from tests.common import resolve_pinned_card_db


class _FakeSink:
    """Minimal host/sink matching GameState + CardDatabase + _log."""

    def __init__(self, card_db: CardDatabase, seats: tuple[str, ...] = ("p1", "p2")) -> None:
        self.card_db = card_db
        players = {
            seat: PlayerState(seat=seat, name=seat, in_game=True)
            for seat in seats
        }
        self.state = GameState(
            game_id="test_p2_sb_238",
            config=GameConfig(seed=238),
            turn_order=list(seats),
            players=players,
            cards={},
            deck_names={seat: f"deck_{seat}" for seat in seats},
            commander_oracle_ids={seat: [] for seat in seats},
            current_turn=None,
            last_normal_turn_player=None,
        )
        self.events: list[tuple[str, str, str, dict[str, Any]]] = []
        self._next_id = 1

    def add_card(
        self,
        *,
        name: str,
        oracle_id: str,
        owner: str,
        controller: str | None = None,
        zone: str = "battlefield",
        type_line: str = "",
        ref: str | None = None,
    ) -> CardInstance:
        oid = str(self._next_id)
        self._next_id += 1
        ctrl = controller if controller is not None else owner
        card_ref = ref or f"obj_{oid}"
        annotations: dict[str, Any] = {}
        if type_line:
            annotations["type_line"] = type_line
        card = CardInstance(
            object_id=oid,
            ref=card_ref,
            oracle_id=oracle_id,
            printed_name=name,
            marked_damage=0,
            annotations=annotations,
            zone=zone,
            owner=owner,
            controller=ctrl,
        )
        self.state.cards[oid] = card
        self.state.players[ctrl].zones.setdefault(zone, []).append(oid)
        return card

    def make_stack_item(
        self,
        *,
        label: str,
        controller: str,
        source_object_id: str,
        op: str,
        kind: str = "spell",
        context_extra: dict[str, Any] | None = None,
    ) -> StackItem:
        sid = str(self._next_id)
        self._next_id += 1
        ctx: dict[str, Any] = {"effects": [{"op": op, "player": "$controller"}]}
        if context_extra:
            ctx.update(context_extra)
        return StackItem(
            ref=f"stack_{sid}",
            stack_id=sid,
            label=label,
            kind=kind,
            controller=controller,
            source_object_id=source_object_id,
            card_object_id=None if kind == "trigger" else source_object_id,
            context=ctx,
        )

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.events.append((actor, code, summary, dict(details)))


class TestP2Sb238(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registry_p2_sb_238(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b5_58.json"
        )
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            record = self.card_db.lookup(handler["card_name"])
            self.assertEqual(record.oracle_id, P2_B5_58_ORACLE_IDS[handler["card_name"]])
            self.assertEqual(handler["nodes"][0]["match"]["exact_material"], record.oracle_text)

        self.assertIn(JUDGMENT_BOLT_OP, self.registry.operations)
        self.assertIn(SAHAGIN_OP, self.registry.operations)
        jb_handler = self.registry.handler_for_operation(JUDGMENT_BOLT_OP)
        sg_handler = self.registry.handler_for_operation(SAHAGIN_OP)
        self.assertEqual(jb_handler.capability, JUDGMENT_BOLT_CAPABILITY)
        self.assertEqual(sg_handler.capability, SAHAGIN_CAPABILITY)

    def test_judgment_bolt_deals_5_and_x_per_equipment_p2_sb_238(self) -> None:
        sink = _FakeSink(self.card_db)
        target = sink.add_card(
            name="Opponent Creature",
            oracle_id="00000000-0000-0000-0000-000000000001",
            owner="p2",
            type_line="Creature — Goblin",
            ref="opp_creature",
        )
        sink.add_card(
            name="Sword One",
            oracle_id="00000000-0000-0000-0000-000000000002",
            owner="p1",
            type_line="Artifact — Equipment",
            ref="eq_1",
        )
        sink.add_card(
            name="Sword Two",
            oracle_id="00000000-0000-0000-0000-000000000003",
            owner="p1",
            type_line="Artifact — Equipment",
            ref="eq_2",
        )
        # Non-equipment artifact should not be counted.
        sink.add_card(
            name="Plain Artifact",
            oracle_id="00000000-0000-0000-0000-000000000004",
            owner="p1",
            type_line="Artifact",
            ref="art_plain",
        )
        # Opponent's equipment should not be counted.
        sink.add_card(
            name="Enemy Sword",
            oracle_id="00000000-0000-0000-0000-000000000005",
            owner="p2",
            type_line="Artifact — Equipment",
            ref="eq_opp",
        )
        self.assertEqual(count_controlled_equipment(sink, "p1"), 2)
        self.assertEqual(legal_creature_targets(sink), ("opp_creature",))

        p2_life_before = sink.state.players["p2"].life
        bolt = sink.add_card(
            name=JUDGMENT_BOLT_NAME,
            oracle_id=JUDGMENT_BOLT_ORACLE_ID,
            owner="p1",
            zone="stack",
            type_line="Instant",
            ref="bolt_1",
        )
        item = sink.make_stack_item(
            label=JUDGMENT_BOLT_NAME,
            controller="p1",
            source_object_id=bolt.object_id,
            op=JUDGMENT_BOLT_OP,
        )
        handler = self.registry.handler_for_operation(JUDGMENT_BOLT_OP)
        effect = {"op": JUDGMENT_BOLT_OP, "controller": "p1", "source_ref": bolt.ref}
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        completion = handler.complete(sink, item, effect, prep.request, "opp_creature")
        self.assertEqual(len(completion.intents), 1)
        self.assertIsInstance(completion.intents[0], JudgmentBoltIntent)

        actor, details = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["creature_damage"], 5)
        self.assertEqual(details["equipment_count"], 2)
        self.assertEqual(details["controller_damage"], 2)
        self.assertEqual(details["target_controller"], "p2")
        self.assertEqual(target.marked_damage, 5)
        self.assertEqual(sink.state.players["p2"].life, p2_life_before - 2)
        self.assertEqual(sink.events[-1][1], JUDGMENT_BOLT_EVENT)

    def test_judgment_bolt_zero_equipment_and_no_targets_p2_sb_238(self) -> None:
        sink = _FakeSink(self.card_db)
        handler = self.registry.handler_for_operation(JUDGMENT_BOLT_OP)
        bolt = sink.add_card(
            name=JUDGMENT_BOLT_NAME,
            oracle_id=JUDGMENT_BOLT_ORACLE_ID,
            owner="p1",
            zone="stack",
            type_line="Instant",
            ref="bolt_2",
        )
        item = sink.make_stack_item(
            label=JUDGMENT_BOLT_NAME,
            controller="p1",
            source_object_id=bolt.object_id,
            op=JUDGMENT_BOLT_OP,
        )
        effect = {"op": JUDGMENT_BOLT_OP, "controller": "p1", "source_ref": bolt.ref}
        prep = handler.prepare(sink, item, effect)
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.reason, "no_legal_targets")

        target = sink.add_card(
            name="Own Creature",
            oracle_id="00000000-0000-0000-0000-000000000006",
            owner="p1",
            type_line="Creature — Bear",
            ref="own_creature",
        )
        p1_life_before = sink.state.players["p1"].life
        prep2 = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep2.request)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, effect, prep2.request, "nonexistent_ref")
        completion = handler.complete(sink, item, effect, prep2.request, {"target_creature_ref": "own_creature"})
        _, details = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(target.marked_damage, 5)
        self.assertEqual(details["equipment_count"], 0)
        self.assertEqual(details["controller_damage"], 0)
        self.assertEqual(sink.state.players["p1"].life, p1_life_before)

    def test_sahagin_triggers_on_noncreature_with_four_mana_spent_p2_sb_238(self) -> None:
        sink = _FakeSink(self.card_db)
        sahagin = sink.add_card(
            name=SAHAGIN_NAME,
            oracle_id=SAHAGIN_ORACLE_ID,
            owner="p1",
            type_line="Creature — Merfolk Warrior",
            ref="sahagin_1",
        )
        item = sink.make_stack_item(
            label=SAHAGIN_NAME,
            controller="p1",
            source_object_id=sahagin.object_id,
            op=SAHAGIN_OP,
            kind="trigger",
            context_extra={
                "spell_controller": "p1",
                "spell_type_line": "Instant",
                "mana_spent": 4,
                "spell_ref": "cast_spell_1",
            },
        )
        effect = {
            "op": SAHAGIN_OP,
            "controller": "p1",
            "source_ref": sahagin.ref,
            "spell_controller": "p1",
            "spell_type_line": "Instant",
            "mana_spent": 4,
            "spell_ref": "cast_spell_1",
        }
        self.assertTrue(sahagin_trigger_qualifies(sink, "p1", effect, item))
        handler = self.registry.handler_for_operation(SAHAGIN_OP)
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        completion = handler.complete(sink, item, effect, prep.request, "resolve")
        self.assertEqual(len(completion.intents), 1)
        self.assertIsInstance(completion.intents[0], SahaginTriggerIntent)

        actor, details = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertTrue(details["counter_added"])
        self.assertEqual(details["plus_one_counters"], 1)
        self.assertEqual(sahagin.counters.get("+1/+1"), 1)
        self.assertTrue(is_sahagin_unblockable(sink, sahagin))
        self.assertFalse(is_sahagin_unblockable(sink, sahagin, turn_sequence=99))
        self.assertEqual(sink.events[-1][1], SAHAGIN_EVENT)

    def test_sahagin_intervening_if_rejects_under_four_mana_or_creature_spell_p2_sb_238(self) -> None:
        sink = _FakeSink(self.card_db)
        sahagin = sink.add_card(
            name=SAHAGIN_NAME,
            oracle_id=SAHAGIN_ORACLE_ID,
            owner="p1",
            type_line="Creature — Merfolk Warrior",
            ref="sahagin_2",
        )
        handler = self.registry.handler_for_operation(SAHAGIN_OP)

        # Case 1: noncreature spell with only 3 mana spent.
        effect_3 = {
            "op": SAHAGIN_OP,
            "controller": "p1",
            "source_ref": sahagin.ref,
            "spell_controller": "p1",
            "spell_type_line": "Sorcery",
            "mana_spent": 3,
        }
        item_3 = sink.make_stack_item(
            label=SAHAGIN_NAME,
            controller="p1",
            source_object_id=sahagin.object_id,
            op=SAHAGIN_OP,
            kind="trigger",
            context_extra=effect_3,
        )
        prep_3 = handler.prepare(sink, item_3, effect_3)
        self.assertIsNone(prep_3.request)
        self.assertEqual(prep_3.auto_continue.reason, "intervening_if_not_met")

        # Case 2: creature spell with 5 mana spent.
        effect_creature = {
            "op": SAHAGIN_OP,
            "controller": "p1",
            "source_ref": sahagin.ref,
            "spell_controller": "p1",
            "spell_type_line": "Artifact Creature — Golem",
            "mana_spent": 5,
        }
        item_creature = sink.make_stack_item(
            label=SAHAGIN_NAME,
            controller="p1",
            source_object_id=sahagin.object_id,
            op=SAHAGIN_OP,
            kind="trigger",
            context_extra=effect_creature,
        )
        prep_creature = handler.prepare(sink, item_creature, effect_creature)
        self.assertIsNone(prep_creature.request)
        self.assertEqual(prep_creature.auto_continue.reason, "intervening_if_not_met")

        # Case 3: opponent casts noncreature spell with 4 mana spent.
        effect_opp = {
            "op": SAHAGIN_OP,
            "controller": "p1",
            "source_ref": sahagin.ref,
            "spell_controller": "p2",
            "spell_type_line": "Enchantment",
            "mana_spent": 4,
        }
        item_opp = sink.make_stack_item(
            label=SAHAGIN_NAME,
            controller="p1",
            source_object_id=sahagin.object_id,
            op=SAHAGIN_OP,
            kind="trigger",
            context_extra=effect_opp,
        )
        self.assertFalse(sahagin_trigger_qualifies(sink, "p1", effect_opp, item_opp))


if __name__ == "__main__":
    unittest.main()
