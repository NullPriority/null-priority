"""Unit tests for P2 Stage B batch ``p2-sb-165`` (``p2-b4-45``).

Cards covered:
1. Blatant Thievery (``8bb51dd2-cc62-48ea-ae8e-52351073a8c9``)
2. Firemind's Foresight (``bf5765e0-def0-4ddf-9cd7-083feae71660``)
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.draw_library_03_choices import (
    BlatantThieveryChoiceHandler,
    FiremindsForesightChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.draw_library_blatant_firemind_runtime import (
    BLATANT_THIEVERY_EVENT,
    BLATANT_THIEVERY_OP,
    BLATANT_THIEVERY_ORACLE_ID,
    BLATANT_THIEVERY_STATS_KEY,
    FIREMIND_EVENT,
    FIREMIND_OP,
    FIREMIND_ORACLE_ID,
    FIREMIND_STATS_KEY,
    BlatantThieveryIntent,
    FiremindsForesightIntent,
    bind_p2_b4_45_effect,
    cleanup_blatant_thievery_control_changes,
    legal_blatant_thievery_opponents,
    legal_blatant_thievery_targets_by_opponent,
    legal_fireminds_foresight_targets_by_mv,
)


def _make_engine(seed: int = 165) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    deck = DeckDefinition(
        name="Test Deck",
        entries=(
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Plains", 99, "mainboard"),
        ),
        commanders=("Isamaru, Hound of Konda",),
    )
    return CommanderEngine.create(
        db,
        {
            "p1": deck,
            "p2": deck,
            "p3": deck,
        },
        first_player="p1",
        config=GameConfig(seed=seed),
    )


def _add_card(
    engine: CommanderEngine,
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
    ctrl = controller or owner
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
    engine.state.cards[object_id] = card
    zone_list = engine.state.players[owner].zones.get(zone)
    if isinstance(zone_list, list) and object_id not in zone_list:
        zone_list.append(object_id)
    return card


def _ctx(engine: CommanderEngine, actor: str = "p1") -> SimpleNamespace:
    return SimpleNamespace(state=engine.state, actor=actor, card_db=engine.card_db)


class TestP2Sb165(unittest.TestCase):
    def test_wire_spec_and_registration_p2_sb_165(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_45.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(len(data["handlers"]), 2)
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertTrue(node["lowerable"])

        registry = default_semantic_choice_registry()
        self.assertIsNotNone(registry.handler_for_operation(BLATANT_THIEVERY_OP))
        self.assertIsNotNone(registry.handler_for_operation(FIREMIND_OP))
        self.assertIn(BlatantThieveryIntent, CREATION_INTENT_TYPES)
        self.assertIn(FiremindsForesightIntent, CREATION_INTENT_TYPES)

    def test_blatant_thievery_steals_one_per_opponent_p2_sb_165(self) -> None:
        engine = _make_engine(101)
        bt = _add_card(
            engine,
            object_id="bt_1",
            ref="obj:bt_1",
            oracle_id=BLATANT_THIEVERY_ORACLE_ID,
            printed_name="Blatant Thievery",
            zone="stack",
            owner="p1",
        )
        p2_perm = _add_card(
            engine,
            object_id="perm_p2_a",
            ref="obj:perm_p2_a",
            oracle_id="perm-oid-1",
            printed_name="Sol Ring",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Artifact"},
        )
        _add_card(
            engine,
            object_id="perm_p2_hex",
            ref="obj:perm_p2_hex",
            oracle_id="perm-oid-2",
            printed_name="Hexproof Bear",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Bear", "hexproof": True},
        )
        p3_perm = _add_card(
            engine,
            object_id="perm_p3_a",
            ref="obj:perm_p3_a",
            oracle_id="perm-oid-3",
            printed_name="Rhystic Study",
            zone="battlefield",
            owner="p3",
            annotations={"type_line": "Enchantment"},
        )

        opps = legal_blatant_thievery_opponents(engine, "p1")
        self.assertEqual(set(opps), {"p2", "p3"})

        by_opp = legal_blatant_thievery_targets_by_opponent(engine, "p1")
        self.assertEqual(by_opp["p2"], (p2_perm.ref,))
        self.assertEqual(by_opp["p3"], (p3_perm.ref,))

        item = StackItem(
            stack_id="1",
            ref="stack:1",
            kind="spell",
            controller="p1",
            label="Blatant Thievery",
            source_object_id=bt.object_id,
            card_object_id=bt.object_id,
            context={"effects": [{"op": BLATANT_THIEVERY_OP, "p2_b4_45_version": 1}]},
        )
        bound = bind_p2_b4_45_effect(engine, item, item.context["effects"][0])
        self.assertIsNotNone(bound)

        handler = BlatantThieveryChoiceHandler()
        prep = handler.prepare(bound, _ctx(engine, "p1"))
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 2)
        self.assertEqual(prep.request.choice.maximum, 2)

        completion = handler.complete(
            prep.continuation_effect,
            {"target_refs": [p2_perm.ref, p3_perm.ref]},
            _ctx(engine, "p1"),
        )
        self.assertEqual(len(completion.intents), 1)
        actor, details = execute_creation_intent(engine, completion.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["stolen_count"], 2)
        self.assertEqual(p2_perm.controller, "p1")
        self.assertEqual(p3_perm.controller, "p1")
        self.assertTrue(
            any(ev.code == BLATANT_THIEVERY_EVENT for ev in engine.state.events)
        )
        riders = engine.state.players["p1"].stats[BLATANT_THIEVERY_STATS_KEY]
        self.assertEqual(len(riders), 2)

        # CR 400.7 cleanup: removing one permanent from battlefield prunes its rider.
        p2_perm.zone = "graveyard"
        removed = cleanup_blatant_thievery_control_changes(engine)
        self.assertEqual(removed, 1)
        self.assertEqual(
            len(engine.state.players["p1"].stats[BLATANT_THIEVERY_STATS_KEY]), 1
        )

    def test_blatant_thievery_rejects_duplicate_opponent_and_partial_resolve_p2_sb_165(
        self,
    ) -> None:
        engine = _make_engine(102)
        p2_a = _add_card(
            engine,
            object_id="p2_a",
            ref="obj:p2_a",
            oracle_id="oid-a",
            printed_name="Perm A",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Artifact"},
        )
        p2_b = _add_card(
            engine,
            object_id="p2_b",
            ref="obj:p2_b",
            oracle_id="oid-b",
            printed_name="Perm B",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Artifact"},
        )
        p3_a = _add_card(
            engine,
            object_id="p3_a",
            ref="obj:p3_a",
            oracle_id="oid-c",
            printed_name="Perm C",
            zone="battlefield",
            owner="p3",
            annotations={"type_line": "Artifact"},
        )
        handler = BlatantThieveryChoiceHandler()
        effect = {
            "op": BLATANT_THIEVERY_OP,
            "p2_b4_45_version": 1,
            "_actor": "p1",
            "_source_ref": "obj:bt_2",
        }
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                effect, {"target_refs": [p2_a.ref, p2_b.ref]}, _ctx(engine, "p1")
            )

        # Partial resolution (CR 608.2b): p2_a leaves battlefield before resolution.
        intent = BlatantThieveryIntent(
            actor="p1",
            source_ref="obj:bt_2",
            target_refs=(p2_a.ref, p3_a.ref),
            turn_sequence=1,
        )
        p2_a.zone = "exile"
        _, details = execute_creation_intent(engine, intent)
        self.assertEqual(details["stolen_count"], 1)
        self.assertEqual(len(details["skipped_targets"]), 1)
        self.assertEqual(p3_a.controller, "p1")

    def test_fireminds_foresight_finds_3_2_1_and_shuffles_p2_sb_165(self) -> None:
        engine = _make_engine(103)
        ff = _add_card(
            engine,
            object_id="ff_1",
            ref="obj:ff_1",
            oracle_id=FIREMIND_ORACLE_ID,
            printed_name="Firemind's Foresight",
            zone="stack",
            owner="p1",
        )
        inst3 = _add_card(
            engine,
            object_id="inst_3",
            ref="obj:inst_3",
            oracle_id="oid-inst-3",
            printed_name="Fact or Fiction Fake",
            zone="library",
            owner="p1",
            annotations={"type_line": "Instant", "mana_value": 3},
        )
        inst2 = _add_card(
            engine,
            object_id="inst_2",
            ref="obj:inst_2",
            oracle_id="oid-inst-2",
            printed_name="Counterspell",
            zone="library",
            owner="p1",
            annotations={"type_line": "Instant", "mana_value": 2},
        )
        inst1 = _add_card(
            engine,
            object_id="inst_1",
            ref="obj:inst_1",
            oracle_id="oid-inst-1",
            printed_name="Brainstorm",
            zone="library",
            owner="p1",
            annotations={"type_line": "Instant", "mana_value": 1},
        )
        _add_card(
            engine,
            object_id="sorc_2",
            ref="obj:sorc_2",
            oracle_id="oid-sorc-2",
            printed_name="Demonic Tutor",
            zone="library",
            owner="p1",
            annotations={"type_line": "Sorcery", "mana_value": 2},
        )

        by_mv = legal_fireminds_foresight_targets_by_mv(engine, "p1")
        self.assertEqual(by_mv[3], (inst3.ref,))
        self.assertEqual(by_mv[2], (inst2.ref,))
        self.assertEqual(by_mv[1], (inst1.ref,))

        item = StackItem(
            stack_id="2",
            ref="stack:2",
            kind="spell",
            controller="p1",
            label="Firemind's Foresight",
            source_object_id=ff.object_id,
            card_object_id=ff.object_id,
            context={"effects": [{"op": FIREMIND_OP, "p2_b4_45_version": 1}]},
        )
        bound = bind_p2_b4_45_effect(engine, item, item.context["effects"][0])
        handler = FiremindsForesightChoiceHandler()
        prep = handler.prepare(bound, _ctx(engine, "p1"))
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 3)

        completion = handler.complete(
            prep.continuation_effect,
            {"chosen_refs": [inst3.ref, inst2.ref, inst1.ref]},
            _ctx(engine, "p1"),
        )
        _, details = execute_creation_intent(engine, completion.intents[0])
        self.assertEqual(details["found_count"], 3)
        self.assertTrue(details["shuffled"])
        self.assertEqual(
            [c["mana_value"] for c in details["found_cards"]], [3, 2, 1]
        )
        self.assertEqual(inst3.zone, "hand")
        self.assertEqual(inst2.zone, "hand")
        self.assertEqual(inst1.zone, "hand")
        self.assertTrue(
            any(ev.code == FIREMIND_EVENT for ev in engine.state.events)
        )
        self.assertEqual(
            len(engine.state.players["p1"].stats[FIREMIND_STATS_KEY]), 1
        )

    def test_fireminds_foresight_fail_to_find_and_validation_p2_sb_165(self) -> None:
        engine = _make_engine(104)
        inst2_a = _add_card(
            engine,
            object_id="inst_2_a",
            ref="obj:inst_2_a",
            oracle_id="oid-2a",
            printed_name="Counterspell",
            zone="library",
            owner="p1",
            annotations={"type_line": "Instant", "mana_value": 2},
        )
        inst2_b = _add_card(
            engine,
            object_id="inst_2_b",
            ref="obj:inst_2_b",
            oracle_id="oid-2b",
            printed_name="Negate",
            zone="library",
            owner="p1",
            annotations={"type_line": "Instant", "mana_value": 2},
        )
        handler = FiremindsForesightChoiceHandler()
        effect = {
            "op": FIREMIND_OP,
            "p2_b4_45_version": 1,
            "_actor": "p1",
            "_source_ref": "obj:ff_2",
        }
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                effect, {"chosen_refs": [inst2_a.ref, inst2_b.ref]}, _ctx(engine, "p1")
            )

        # Fail to find (CR 701.19b) still shuffles (CR 701.20).
        completion = handler.complete(effect, {"decline": True}, _ctx(engine, "p1"))
        _, details = execute_creation_intent(engine, completion.intents[0])
        self.assertEqual(details["found_count"], 0)
        self.assertEqual(details["missed_mana_values"], [3, 2, 1])
        self.assertTrue(details["shuffled"])


if __name__ == "__main__":
    unittest.main()
