"""Focused tests for P2 Stage B batch ``p2-sb-281`` (``p2-b6-41``).

Cards:
1. Anoint with Affliction
2. Compleat Devotion
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.draw_library_anoint_compleat_runtime import (
    ANOINT_CAPABILITY,
    ANOINT_OP,
    ANOINT_STATS_KEY,
    COMPLEAT_CAPABILITY,
    COMPLEAT_OP,
    COMPLEAT_PUMP_ANNOTATION,
    COMPLEAT_STATS_KEY,
    AnointWithAfflictionIntent,
    CompleatDevotionIntent,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item
from tests.engine_card_fixture_support import _build_card_instance, make_gamestate, place_zone_card, seat_for_zone

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SPEC_PATH = _REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_41.json"

_ANOINT_OID = "402c3afe-7041-41a3-8fcd-64a060c12d4a"
_COMPLEAT_OID = "c2a6cfb7-e5bd-49c8-aa51-fd5203eca8b8"


class _Host:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def draw_cards(self, seat: str, count: int = 1, *, reason: str = "") -> list[str]:
        pstate = self.state.players.get(seat)
        if pstate is None:
            return []
        lib = pstate.zones.setdefault("library", [])
        hand = pstate.zones.setdefault("hand", [])
        drawn: list[str] = []
        for _ in range(max(0, int(count))):
            if not lib:
                break
            oid = lib.pop(0)
            card = self.state.cards.get(oid)
            if card is not None:
                card.zone = "hand"
                card.controller = seat
            hand.append(oid)
            drawn.append(oid)
        return drawn


def _make_state(
    card_db: CardDatabase,
    *,
    p2_poison: int = 0,
) -> tuple[_Host, GameState]:
    state = make_gamestate(
        game_id="test-p2-sb-281",
        seats=("p1", "p2"),
        player_poison={"p2": p2_poison},
        seed=42,
        turn_order_as_tuple=True,
    )
    return _Host(state, card_db), state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str,
    annotations: dict | None = None,
) -> CardInstance:
    card = _build_card_instance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        zone=zone,
        owner=owner,
        controller=controller,
        annotations=dict(annotations or {}),
    )
    return place_zone_card(state, card, seat=seat_for_zone(card.owner, card.controller, card.zone, 'bf_controller'))


def _make_stack_item(ref: str, controller: str, op: str) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id=f"stack_{ref}",
        label=op,
        kind="instant",
        controller=controller,
        source_object_id=f"src_{ref}",
        op=op,
    )


class TestP2Sb281(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_registration_p2_sb_281(self) -> None:
        spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)

        anoint_rec = self.card_db.by_oracle_id(_ANOINT_OID)
        compleat_rec = self.card_db.by_oracle_id(_COMPLEAT_OID)
        self.assertIsNotNone(anoint_rec)
        self.assertIsNotNone(compleat_rec)

        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(
            by_name["Anoint with Affliction"]["nodes"][0]["match"]["exact_material"],
            anoint_rec.oracle_text,
        )
        self.assertEqual(
            by_name["Compleat Devotion"]["nodes"][0]["match"]["exact_material"],
            compleat_rec.oracle_text,
        )

        registry = default_semantic_choice_registry()
        self.assertIn(ANOINT_OP, registry.operations)
        self.assertIn(COMPLEAT_OP, registry.operations)
        self.assertEqual(
            registry.handler_for_operation(ANOINT_OP).capability, ANOINT_CAPABILITY
        )
        self.assertEqual(
            registry.handler_for_operation(COMPLEAT_OP).capability, COMPLEAT_CAPABILITY
        )

    def test_anoint_targets_any_creature_and_exiles_mv_le_3_p2_sb_281(self) -> None:
        host, state = _make_state(self.card_db, p2_poison=0)
        small_rec = self.card_db.lookup("Grizzly Bears")
        big_rec = self.card_db.lookup("Craw Wurm")
        small = _add_card(
            state,
            object_id="obj_small",
            ref="ref_small",
            oracle_id=small_rec.oracle_id,
            printed_name=small_rec.name,
            zone="battlefield",
            owner="p2",
            controller="p2",
            annotations={"type_line": "Creature — Bear", "mana_value": 2},
        )
        big = _add_card(
            state,
            object_id="obj_big",
            ref="ref_big",
            oracle_id=big_rec.oracle_id,
            printed_name=big_rec.name,
            zone="battlefield",
            owner="p2",
            controller="p2",
            annotations={"type_line": "Creature — Wurm", "mana_value": 6},
        )
        item = _make_stack_item("stk_anoint_1", "p1", ANOINT_OP)
        _, bound = _bind_original_occurrence_result(host, item, {"op": ANOINT_OP})
        handler = default_semantic_choice_registry().handler_for_operation(ANOINT_OP)
        prep = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep.request)
        # Both MV<=3 and MV>3 creatures are legal targets.
        self.assertEqual(set(prep.request.choice.legal_refs), {"ref_small", "ref_big"})

        comp = handler.complete(host, item, prep.continuation_effect, prep.request, "ref_small")
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], AnointWithAfflictionIntent)
        _, details = execute_creation_intent(host, comp.intents[0])
        self.assertTrue(details["exiled"])
        self.assertEqual(details["reason"], "mv_le_3")
        self.assertEqual(small.zone, "exile")
        self.assertEqual(big.zone, "battlefield")
        self.assertEqual(len(state.players["p1"].stats[ANOINT_STATS_KEY]), 1)

    def test_anoint_mv_gt_3_does_not_exile_without_corrupted_p2_sb_281(self) -> None:
        host, state = _make_state(self.card_db, p2_poison=2)
        big_rec = self.card_db.lookup("Craw Wurm")
        big = _add_card(
            state,
            object_id="obj_big",
            ref="ref_big",
            oracle_id=big_rec.oracle_id,
            printed_name=big_rec.name,
            zone="battlefield",
            owner="p2",
            controller="p2",
            annotations={"type_line": "Creature — Wurm", "mana_value": 6},
        )
        item = _make_stack_item("stk_anoint_2", "p1", ANOINT_OP)
        handler = default_semantic_choice_registry().handler_for_operation(ANOINT_OP)
        prep = handler.prepare(host, item, {"op": ANOINT_OP, "controller": "p1", "source_ref": item.ref})
        comp = handler.complete(host, item, prep.continuation_effect, prep.request, "ref_big")
        _, details = execute_creation_intent(host, comp.intents[0])
        self.assertFalse(details["exiled"])
        self.assertFalse(details["corrupted"])
        self.assertEqual(details["reason"], "mv_gt_3_and_not_corrupted")
        self.assertEqual(big.zone, "battlefield")

    def test_anoint_mv_gt_3_exiles_with_corrupted_p2_sb_281(self) -> None:
        host, state = _make_state(self.card_db, p2_poison=3)
        big_rec = self.card_db.lookup("Craw Wurm")
        big = _add_card(
            state,
            object_id="obj_big",
            ref="ref_big",
            oracle_id=big_rec.oracle_id,
            printed_name=big_rec.name,
            zone="battlefield",
            owner="p2",
            controller="p2",
            annotations={"type_line": "Creature — Wurm", "mana_value": 6},
        )
        item = _make_stack_item("stk_anoint_3", "p1", ANOINT_OP)
        handler = default_semantic_choice_registry().handler_for_operation(ANOINT_OP)
        prep = handler.prepare(host, item, {"op": ANOINT_OP, "controller": "p1", "source_ref": item.ref})
        comp = handler.complete(host, item, prep.continuation_effect, prep.request, "ref_big")
        _, details = execute_creation_intent(host, comp.intents[0])
        self.assertTrue(details["exiled"])
        self.assertTrue(details["corrupted"])
        self.assertEqual(details["reason"], "corrupted")
        self.assertEqual(big.zone, "exile")

    def test_compleat_devotion_pumps_only_without_toxic_p2_sb_281(self) -> None:
        host, state = _make_state(self.card_db)
        bear_rec = self.card_db.lookup("Grizzly Bears")
        bear = _add_card(
            state,
            object_id="obj_bear",
            ref="ref_bear",
            oracle_id=bear_rec.oracle_id,
            printed_name=bear_rec.name,
            zone="battlefield",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Creature — Bear"},
        )
        opp_bear = _add_card(
            state,
            object_id="obj_opp_bear",
            ref="ref_opp_bear",
            oracle_id=bear_rec.oracle_id,
            printed_name=bear_rec.name,
            zone="battlefield",
            owner="p2",
            controller="p2",
            annotations={"type_line": "Creature — Bear"},
        )
        lib_card = _add_card(
            state,
            object_id="obj_lib_1",
            ref="ref_lib_1",
            oracle_id=bear_rec.oracle_id,
            printed_name=bear_rec.name,
            zone="library",
            owner="p1",
            controller="p1",
        )
        item = _make_stack_item("stk_compleat_1", "p1", COMPLEAT_OP)
        _, bound = _bind_original_occurrence_result(host, item, {"op": COMPLEAT_OP})
        handler = default_semantic_choice_registry().handler_for_operation(COMPLEAT_OP)
        prep = handler.prepare(host, item, bound)
        self.assertEqual(prep.request.choice.legal_refs, ("ref_bear",))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, item, prep.continuation_effect, prep.request, opp_bear.ref)

        comp = handler.complete(host, item, prep.continuation_effect, prep.request, bear.ref)
        self.assertIsInstance(comp.intents[0], CompleatDevotionIntent)
        _, details = execute_creation_intent(host, comp.intents[0])
        self.assertTrue(details["pumped"])
        self.assertFalse(details["has_toxic"])
        self.assertFalse(details["drew_card"])
        self.assertEqual(bear.annotations["power_bonus"], 2)
        self.assertEqual(bear.annotations["toughness_bonus"], 2)
        self.assertEqual(len(bear.annotations[COMPLEAT_PUMP_ANNOTATION]), 1)
        self.assertEqual(lib_card.zone, "library")
        self.assertEqual(len(state.players["p1"].stats[COMPLEAT_STATS_KEY]), 1)

    def test_compleat_devotion_pumps_and_draws_with_toxic_p2_sb_281(self) -> None:
        host, state = _make_state(self.card_db)
        bear_rec = self.card_db.lookup("Grizzly Bears")
        toxic_creature = _add_card(
            state,
            object_id="obj_toxic",
            ref="ref_toxic",
            oracle_id=bear_rec.oracle_id,
            printed_name="Toxic Bear",
            zone="battlefield",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Creature — Phyrexian Bear", "keywords": ["Toxic 1"]},
        )
        lib_card = _add_card(
            state,
            object_id="obj_lib_2",
            ref="ref_lib_2",
            oracle_id=bear_rec.oracle_id,
            printed_name=bear_rec.name,
            zone="library",
            owner="p1",
            controller="p1",
        )
        item = _make_stack_item("stk_compleat_2", "p1", COMPLEAT_OP)
        handler = default_semantic_choice_registry().handler_for_operation(COMPLEAT_OP)
        prep = handler.prepare(host, item, {"op": COMPLEAT_OP, "controller": "p1", "source_ref": item.ref})
        comp = handler.complete(host, item, prep.continuation_effect, prep.request, toxic_creature.ref)
        _, details = execute_creation_intent(host, comp.intents[0])
        self.assertTrue(details["pumped"])
        self.assertTrue(details["has_toxic"])
        self.assertTrue(details["drew_card"])
        self.assertEqual(details["drawn_object_id"], "obj_lib_2")
        self.assertEqual(toxic_creature.annotations["power_bonus"], 2)
        self.assertEqual(toxic_creature.annotations["toughness_bonus"], 2)
        self.assertEqual(lib_card.zone, "hand")
        self.assertIn("obj_lib_2", state.players["p1"].zones["hand"])


if __name__ == "__main__":
    unittest.main()
