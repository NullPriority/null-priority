"""Unit tests for P2 Stage B batch ``p2-sb-316`` (``p2-b7-16``).

Cards covered:
1. Wizard's Spellbook (740fe41a-16bb-4c97-a03c-f678f15a0a0c)
2. Oblivion's Hunger (517be4da-9aa0-4a83-a559-962df0450f2c)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_reanimate_graveyard_03_runtime import (
    OBLIVIONS_HUNGER_CAPABILITY,
    OBLIVIONS_HUNGER_OP,
    OBLIVIONS_HUNGER_STATS_KEY,
    WIZARDS_SPELLBOOK_BRANCH_ALL_FREE,
    WIZARDS_SPELLBOOK_BRANCH_NORMAL,
    WIZARDS_SPELLBOOK_BRANCH_PAY_1,
    WIZARDS_SPELLBOOK_CAPABILITY,
    WIZARDS_SPELLBOOK_COPIES_KEY,
    WIZARDS_SPELLBOOK_EXILED_KEY,
    WIZARDS_SPELLBOOK_OP,
    WIZARDS_SPELLBOOK_STATS_KEY,
    wizards_spellbook_branch,
    wizards_spellbook_roll,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

WIZARDS_SPELLBOOK_OID = "740fe41a-16bb-4c97-a03c-f678f15a0a0c"
OBLIVIONS_HUNGER_OID = "517be4da-9aa0-4a83-a559-962df0450f2c"
# Common real DB cards used for targets / library / graveyard fixtures
LIGHTNING_BOLT_OID = "4457ed35-7c10-48c8-9776-456485fdf070"
GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
ISLAND_OID = "b2c6aa39-2d2a-459c-a555-fb48ba993373"


def _make_card(
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    *,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "",
    counters: dict[str, int] | None = None,
) -> CardInstance:
    ann: dict[str, object] = {}
    if type_line:
        ann["type_line"] = type_line
    card = CardInstance(
        object_id=str(object_id),
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=controller or owner,
    )
    if counters:
        card.counters.update(counters)
    return card


def _make_sink(
    cards: list[CardInstance],
    *,
    card_db: CardDatabase | None = None,
    mana_pool_p1: dict[str, int] | None = None,
) -> SimpleNamespace:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    for p in (p1, p2):
        for z in ("library", "hand", "battlefield", "graveyard", "exile", "stack"):
            p.zones.setdefault(z, [])
    if mana_pool_p1 is not None:
        p1.mana_pool = dict(mana_pool_p1)

    players = {"p1": p1, "p2": p2}
    card_map: dict[str, CardInstance] = {}
    for card in cards:
        card_map[card.object_id] = card
        owner = players[card.owner]
        owner.zones.setdefault(card.zone, []).append(card.object_id)

    state = GameState(
        game_id="test-p2-sb-316",
        config=GameConfig(),
        players=players,
        turn_order=["p1", "p2"],
        cards=card_map,
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = 1

    def _log(actor: str, code: str, summary: str, details: dict[str, object]) -> None:
        state.events.append(
            Event(
                event_id=len(state.events) + 1,
                revision=0,
                turn_sequence=state.turn_sequence,
                active_player="p1",
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )

    return SimpleNamespace(state=state, card_db=card_db, _log=_log)


class TestP2Sb316(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registry_registration_p2_sb_316(self) -> None:
        spec_path = Path("quorune/compiler/p2_wire_specs/p2_b7_16.json")
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        names = [h["card_name"] for h in spec["handlers"]]
        self.assertEqual(names, ["Wizard's Spellbook", "Oblivion's Hunger"])

        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        sb_handler = self.registry.handler_for_operation(WIZARDS_SPELLBOOK_OP)
        oh_handler = self.registry.handler_for_operation(OBLIVIONS_HUNGER_OP)
        self.assertIsNotNone(sb_handler)
        self.assertIsNotNone(oh_handler)
        self.assertEqual(sb_handler.capability, WIZARDS_SPELLBOOK_CAPABILITY)
        self.assertEqual(oh_handler.capability, OBLIVIONS_HUNGER_CAPABILITY)
        self.assertEqual(sb_handler.schema_version, 1)
        self.assertEqual(oh_handler.schema_version, 1)

        sb_rec = self.card_db.by_oracle_id(WIZARDS_SPELLBOOK_OID)
        oh_rec = self.card_db.by_oracle_id(OBLIVIONS_HUNGER_OID)
        self.assertEqual(sb_rec.name, "Wizard's Spellbook")
        self.assertEqual(oh_rec.name, "Oblivion's Hunger")

    def test_wizards_spellbook_d20_helper_and_branches_p2_sb_316(self) -> None:
        self.assertEqual(wizards_spellbook_branch(1), WIZARDS_SPELLBOOK_BRANCH_NORMAL)
        self.assertEqual(wizards_spellbook_branch(9), WIZARDS_SPELLBOOK_BRANCH_NORMAL)
        self.assertEqual(wizards_spellbook_branch(10), WIZARDS_SPELLBOOK_BRANCH_PAY_1)
        self.assertEqual(wizards_spellbook_branch(19), WIZARDS_SPELLBOOK_BRANCH_PAY_1)
        self.assertEqual(wizards_spellbook_branch(20), WIZARDS_SPELLBOOK_BRANCH_ALL_FREE)

        sink = _make_sink([], card_db=self.card_db)
        occ1 = wizards_spellbook_roll(sink, actor="p1", source_ref="sb-1", stack_ref="st-1")
        occ2 = wizards_spellbook_roll(sink, actor="p1", source_ref="sb-1", stack_ref="st-1")
        self.assertEqual(occ1.sides, 20)
        self.assertEqual(occ1.results, occ2.results)
        self.assertEqual(len(occ1.results), 1)
        self.assertTrue(1 <= occ1.results[0] <= 20)

    def test_wizards_spellbook_roll_1_to_9_copies_and_casts_p2_sb_316(self) -> None:
        spellbook = _make_card(
            "1", "sb-1", WIZARDS_SPELLBOOK_OID, "Wizard's Spellbook",
            zone="battlefield", owner="p1", type_line="Artifact — Book",
        )
        bolt = _make_card(
            "2", "bolt-1", LIGHTNING_BOLT_OID, "Lightning Bolt",
            zone="graveyard", owner="p2", type_line="Instant",
        )
        sink = _make_sink([spellbook, bolt], card_db=self.card_db)
        item = StackItem(
            ref="st-sb-1",
            stack_id="101",
            label="Wizard's Spellbook",
            kind="activated_ability",
            controller="p1",
            source_object_id="1",
            context={"effects": [{"op": WIZARDS_SPELLBOOK_OP}], "target_card_ref": "bolt-1", "d20_roll_override": 5},
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": WIZARDS_SPELLBOOK_OP, "source_ref": "sb-1"}
        )
        handler = self.registry.handler_for_operation(WIZARDS_SPELLBOOK_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("bolt-1",))
        self.assertEqual(prep.request.public_context["alt_cost"], "normal")

        completion = handler.complete(sink, item, prep.continuation_effect, prep.request, ["bolt-1"])
        self.assertEqual(len(completion.intents), 1)
        actor, details = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(bolt.zone, "exile")
        self.assertEqual(details["branch"], WIZARDS_SPELLBOOK_BRANCH_NORMAL)
        self.assertEqual(details["cast_refs"], ["bolt-1"])
        self.assertEqual(details["alt_cost"], "normal")
        self.assertEqual(
            sink.state.players["p1"].stats[WIZARDS_SPELLBOOK_EXILED_KEY]["sb-1"],
            ["bolt-1"],
        )

    def test_wizards_spellbook_roll_10_to_19_pays_one_mana_p2_sb_316(self) -> None:
        spellbook = _make_card(
            "1", "sb-1", WIZARDS_SPELLBOOK_OID, "Wizard's Spellbook",
            zone="battlefield", owner="p1", type_line="Artifact — Book",
        )
        bolt = _make_card(
            "2", "bolt-1", LIGHTNING_BOLT_OID, "Lightning Bolt",
            zone="graveyard", owner="p1", type_line="Instant",
        )
        sink = _make_sink([spellbook, bolt], card_db=self.card_db, mana_pool_p1={"C": 1})
        item = StackItem(
            ref="st-sb-2",
            stack_id="102",
            label="Wizard's Spellbook",
            kind="activated_ability",
            controller="p1",
            source_object_id="1",
            context={"effects": [{"op": WIZARDS_SPELLBOOK_OP}], "target_card_ref": "bolt-1", "d20_roll_override": 15},
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": WIZARDS_SPELLBOOK_OP, "source_ref": "sb-1"}
        )
        handler = self.registry.handler_for_operation(WIZARDS_SPELLBOOK_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertEqual(prep.request.public_context["alt_cost"], "pay_1")
        completion = handler.complete(sink, item, prep.continuation_effect, prep.request, {"cast_copy_refs": ["bolt-1"]})
        _, details = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(details["branch"], WIZARDS_SPELLBOOK_BRANCH_PAY_1)
        self.assertEqual(details["cast_refs"], ["bolt-1"])
        self.assertEqual(details["mana_paid_count"], 1)
        self.assertEqual(sink.state.players["p1"].mana_pool["C"], 0)

    def test_wizards_spellbook_roll_20_copies_all_exiled_free_p2_sb_316(self) -> None:
        spellbook = _make_card(
            "1", "sb-1", WIZARDS_SPELLBOOK_OID, "Wizard's Spellbook",
            zone="battlefield", owner="p1", type_line="Artifact — Book",
        )
        old_bolt = _make_card(
            "2", "bolt-old", LIGHTNING_BOLT_OID, "Lightning Bolt",
            zone="exile", owner="p1", type_line="Instant",
        )
        new_bolt = _make_card(
            "3", "bolt-new", LIGHTNING_BOLT_OID, "Lightning Bolt",
            zone="graveyard", owner="p2", type_line="Instant",
        )
        sink = _make_sink([spellbook, old_bolt, new_bolt], card_db=self.card_db)
        sink.state.players["p1"].stats[WIZARDS_SPELLBOOK_EXILED_KEY] = {"sb-1": ["bolt-old"]}

        item = StackItem(
            ref="st-sb-3",
            stack_id="103",
            label="Wizard's Spellbook",
            kind="activated_ability",
            controller="p1",
            source_object_id="1",
            context={"effects": [{"op": WIZARDS_SPELLBOOK_OP}], "target_card_ref": "bolt-new", "d20_roll_override": 20},
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": WIZARDS_SPELLBOOK_OP, "source_ref": "sb-1"}
        )
        handler = self.registry.handler_for_operation(WIZARDS_SPELLBOOK_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertEqual(prep.request.choice.legal_refs, ("bolt-old", "bolt-new"))
        self.assertEqual(prep.request.public_context["alt_cost"], "free")

        completion = handler.complete(
            sink, item, prep.continuation_effect, prep.request, ["bolt-old", "bolt-new"]
        )
        _, details = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(new_bolt.zone, "exile")
        self.assertEqual(details["branch"], WIZARDS_SPELLBOOK_BRANCH_ALL_FREE)
        self.assertEqual(details["copied_refs"], ["bolt-old", "bolt-new"])
        self.assertEqual(details["cast_refs"], ["bolt-old", "bolt-new"])
        self.assertEqual(len(sink.state.players["p1"].stats[WIZARDS_SPELLBOOK_COPIES_KEY]), 2)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, ["illegal-ref"])

    def test_wizards_spellbook_illegal_target_auto_continues_p2_sb_316(self) -> None:
        spellbook = _make_card(
            "1", "sb-1", WIZARDS_SPELLBOOK_OID, "Wizard's Spellbook",
            zone="battlefield", owner="p1", type_line="Artifact — Book",
        )
        bear = _make_card(
            "2", "bear-1", GRIZZLY_BEARS_OID, "Grizzly Bears",
            zone="graveyard", owner="p1", type_line="Creature — Bear",
        )
        sink = _make_sink([spellbook, bear], card_db=self.card_db)
        item = StackItem(
            ref="st-sb-4",
            stack_id="104",
            label="Wizard's Spellbook",
            kind="activated_ability",
            controller="p1",
            source_object_id="1",
            context={"effects": [{"op": WIZARDS_SPELLBOOK_OP}], "target_card_ref": "bear-1"},
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": WIZARDS_SPELLBOOK_OP, "source_ref": "sb-1"}
        )
        handler = self.registry.handler_for_operation(WIZARDS_SPELLBOOK_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        _, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(details["reason"], "target_illegal")
        self.assertEqual(bear.zone, "graveyard")
        self.assertEqual(len(sink.state.players["p1"].stats[WIZARDS_SPELLBOOK_STATS_KEY]), 1)

    def test_oblivions_hunger_with_and_without_counter_p2_sb_316(self) -> None:
        bear_with = _make_card(
            "1", "bear-with", GRIZZLY_BEARS_OID, "Grizzly Bears",
            zone="battlefield", owner="p1", type_line="Creature — Bear",
            counters={"+1/+1": 1},
        )
        bear_without = _make_card(
            "2", "bear-without", GRIZZLY_BEARS_OID, "Grizzly Bears",
            zone="battlefield", owner="p1", type_line="Creature — Bear",
        )
        top_card = _make_card(
            "3", "island-1", ISLAND_OID, "Island",
            zone="library", owner="p1", type_line="Basic Land — Island",
        )
        sink = _make_sink([bear_with, bear_without, top_card], card_db=self.card_db)
        handler = self.registry.handler_for_operation(OBLIVIONS_HUNGER_OP)

        # Without +1/+1 counter: gains indestructible, does not draw
        item1 = StackItem(
            ref="st-oh-1",
            stack_id="201",
            label="Oblivion's Hunger",
            kind="spell",
            controller="p1",
            source_object_id=None,
            context={"effects": [{"op": OBLIVIONS_HUNGER_OP}], "target_creature_ref": "bear-without"},
        )
        _, bound1 = _bind_original_occurrence_result(
            sink, item1, {"op": OBLIVIONS_HUNGER_OP, "source_ref": "oh-1"}
        )
        prep1 = handler.prepare(sink, item1, bound1)
        self.assertIsNone(prep1.request)
        self.assertIsNotNone(prep1.auto_continue)
        _, details1 = execute_creation_intent(sink, prep1.preparation_intents[0])
        self.assertTrue(details1["gained_indestructible"])
        self.assertFalse(details1["has_plus_one_counter"])
        self.assertFalse(details1["drew_card"])
        self.assertIn("indestructible", bear_without.annotations["eot_keywords"])
        self.assertEqual(top_card.zone, "library")

        # With +1/+1 counter: gains indestructible and draws a card
        item2 = StackItem(
            ref="st-oh-2",
            stack_id="202",
            label="Oblivion's Hunger",
            kind="spell",
            controller="p1",
            source_object_id=None,
            context={"effects": [{"op": OBLIVIONS_HUNGER_OP}], "target_creature_ref": "bear-with"},
        )
        _, bound2 = _bind_original_occurrence_result(
            sink, item2, {"op": OBLIVIONS_HUNGER_OP, "source_ref": "oh-2"}
        )
        prep2 = handler.prepare(sink, item2, bound2)
        _, details2 = execute_creation_intent(sink, prep2.preparation_intents[0])
        self.assertTrue(details2["gained_indestructible"])
        self.assertTrue(details2["has_plus_one_counter"])
        self.assertTrue(details2["drew_card"])
        self.assertIn("indestructible", bear_with.annotations["eot_keywords"])
        self.assertEqual(top_card.zone, "hand")
        self.assertEqual(len(sink.state.players["p1"].stats[OBLIVIONS_HUNGER_STATS_KEY]), 2)

    def test_oblivions_hunger_rejects_opponent_creature_p2_sb_316(self) -> None:
        opp_bear = _make_card(
            "1", "opp-bear", GRIZZLY_BEARS_OID, "Grizzly Bears",
            zone="battlefield", owner="p2", controller="p2", type_line="Creature — Bear",
            counters={"+1/+1": 1},
        )
        top_card = _make_card(
            "2", "island-1", ISLAND_OID, "Island",
            zone="library", owner="p1", type_line="Basic Land — Island",
        )
        sink = _make_sink([opp_bear, top_card], card_db=self.card_db)
        handler = self.registry.handler_for_operation(OBLIVIONS_HUNGER_OP)
        item = StackItem(
            ref="st-oh-3",
            stack_id="203",
            label="Oblivion's Hunger",
            kind="spell",
            controller="p1",
            source_object_id=None,
            context={"effects": [{"op": OBLIVIONS_HUNGER_OP}], "target_creature_ref": "opp-bear"},
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": OBLIVIONS_HUNGER_OP, "source_ref": "oh-3"}
        )
        prep = handler.prepare(sink, item, bound)
        _, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertFalse(details["gained_indestructible"])
        self.assertFalse(details["drew_card"])
        self.assertEqual(details["reason"], "target_illegal")
        self.assertEqual(top_card.zone, "library")


if __name__ == "__main__":
    unittest.main()
