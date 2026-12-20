"""Stage B tests for P2 batch p2-sb-186 (bundle p2-b5-06).

Cards covered:
1. Common Goal (d4030d30-4c24-458c-87a9-c2f80bb68d27)
2. Dathon and Picard at El-Adrel (76b7e1ee-43f0-4b56-822a-71b064c9201b)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.model import CardInstance, PlayerState, StackItem
from quorune.semantic_choices.defaults import build_default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_b5_06_runtime import (
    COMMON_GOAL_OP,
    COMMON_GOAL_ORACLE_ID,
    COMMON_GOAL_TARGET_OP,
    DATHON_MODE_SHAKA,
    DATHON_MODE_TEMBA,
    DATHON_OP,
    DATHON_ORACLE_ID,
    DATHON_SHAKA_OP,
    DATHON_TEMBA_OP,
    CommonGoalIntent,
    DathonShakaIntent,
    DathonTembaIntent,
    bind_p2_b5_06_effect,
    cleanup_dathon_temba_eot_effects,
    dathon_temba_has_trample,
    dathon_temba_pt_bonus,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_06.json"


def _make_state(turn_order: tuple[str, ...] = ("p1", "p2", "p3")) -> SimpleNamespace:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True)
        for seat in turn_order
    }
    return SimpleNamespace(
        players=players,
        turn_order=list(turn_order),
        active_player=turn_order[0],
        turn_sequence=1,
        cards={},
        events=[],
        annotations=[],
    )


def _add_card(
    state: SimpleNamespace,
    *,
    object_id: str,
    ref: str,
    name: str,
    oracle_id: str,
    type_line: str,
    zone: str,
    owner: str,
    controller: str,
    power: int | None = None,
    toughness: int | None = None,
    is_token: bool = False,
) -> CardInstance:
    annotations: dict[str, object] = {"type_line": type_line}
    if power is not None:
        annotations["power"] = power
    if toughness is not None:
        annotations["toughness"] = toughness
    if is_token:
        annotations["is_token"] = True
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=annotations,
        zone=zone,
        owner=owner,
        controller=controller,
    )
    state.cards[object_id] = card
    zones = state.players[controller].zones
    zones.setdefault(zone, []).append(object_id)
    return card


class TestP2SB186(unittest.TestCase):
    def test_wire_spec_and_registry_registration_p2_sb_186(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = spec["handlers"]
        self.assertEqual(len(handlers), 2)
        for handler in handlers:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        registry = build_default_semantic_choice_registry()
        for op in (
            COMMON_GOAL_OP,
            COMMON_GOAL_TARGET_OP,
            DATHON_OP,
            DATHON_TEMBA_OP,
            DATHON_SHAKA_OP,
        ):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

    def test_common_goal_two_creatures_deal_power_damage_p2_sb_186(self) -> None:
        state = _make_state(("p1", "p2"))
        _add_card(
            state,
            object_id="1",
            ref="own_a",
            name="Grizzly Bears",
            oracle_id="00000000-0000-0000-0000-000000000001",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p1",
            controller="p1",
            power=2,
            toughness=2,
        )
        _add_card(
            state,
            object_id="2",
            ref="own_b",
            name="Hill Giant",
            oracle_id="00000000-0000-0000-0000-000000000002",
            type_line="Creature — Giant",
            zone="battlefield",
            owner="p1",
            controller="p1",
            power=3,
            toughness=3,
        )
        opp = _add_card(
            state,
            object_id="3",
            ref="opp_c",
            name="Craw Wurm",
            oracle_id="00000000-0000-0000-0000-000000000003",
            type_line="Creature — Wurm",
            zone="battlefield",
            owner="p2",
            controller="p2",
            power=6,
            toughness=4,
        )
        _add_card(
            state,
            object_id="4",
            ref="cg_src",
            name="Common Goal",
            oracle_id=COMMON_GOAL_ORACLE_ID,
            type_line="Sorcery",
            zone="stack",
            owner="p1",
            controller="p1",
        )

        registry = build_default_semantic_choice_registry()
        h1 = registry.handler_for_operation(COMMON_GOAL_OP)
        h2 = registry.handler_for_operation(COMMON_GOAL_TARGET_OP)
        ctx = SimpleNamespace(state=state, actor="p1")

        prep1 = h1.prepare(
            {"op": COMMON_GOAL_OP, "p2_b5_06_version": 1, "_actor": "p1", "_source_ref": "cg_src"},
            ctx,
        )
        self.assertIsNotNone(prep1.request)
        comp1 = h1.complete(prep1.continuation_effect, {"source_refs": ["own_a", "own_b"]}, ctx)
        self.assertEqual(comp1.intents, ())
        self.assertEqual(len(comp1.prepend_effects), 1)
        self.assertEqual(comp1.prepend_effects[0]["op"], COMMON_GOAL_TARGET_OP)

        prep2 = h2.prepare(comp1.prepend_effects[0], ctx)
        self.assertIsNotNone(prep2.request)
        comp2 = h2.complete(prep2.continuation_effect, {"target_ref": "opp_c"}, ctx)
        self.assertEqual(len(comp2.intents), 1)
        self.assertIsInstance(comp2.intents[0], CommonGoalIntent)

        actor, details = execute_creation_intent(state, comp2.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["dealt"])
        self.assertEqual(details["total_damage"], 5)
        self.assertEqual(opp.marked_damage, 5)
        self.assertEqual(len(state.events), 1)

    def test_common_goal_one_creature_leaves_other_still_deals_damage_p2_sb_186(self) -> None:
        state = _make_state(("p1", "p2"))
        own_a = _add_card(
            state,
            object_id="1",
            ref="own_a",
            name="Bear",
            oracle_id="00000000-0000-0000-0000-000000000001",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p1",
            controller="p1",
            power=2,
            toughness=2,
        )
        _add_card(
            state,
            object_id="2",
            ref="own_b",
            name="Giant",
            oracle_id="00000000-0000-0000-0000-000000000002",
            type_line="Creature — Giant",
            zone="battlefield",
            owner="p1",
            controller="p1",
            power=4,
            toughness=4,
        )
        opp = _add_card(
            state,
            object_id="3",
            ref="opp_c",
            name="Wurm",
            oracle_id="00000000-0000-0000-0000-000000000003",
            type_line="Creature — Wurm",
            zone="battlefield",
            owner="p2",
            controller="p2",
            power=6,
            toughness=6,
        )
        # own_a leaves battlefield before resolution (CR 608.2b).
        own_a.zone = "graveyard"
        intent = CommonGoalIntent(
            actor="p1",
            source_ref="cg_src",
            source_refs=("own_a", "own_b"),
            target_ref="opp_c",
            turn_sequence=1,
        )
        _, details = execute_creation_intent(state, intent)
        self.assertEqual(details["total_damage"], 4)
        self.assertEqual(opp.marked_damage, 4)

    def test_dathon_temba_mode_grants_pump_trample_and_cleans_up_p2_sb_186(self) -> None:
        state = _make_state(("p1", "p2"))
        creature = _add_card(
            state,
            object_id="10",
            ref="elf_1",
            name="Llanowar Elves",
            oracle_id="00000000-0000-0000-0000-000000000010",
            type_line="Creature — Elf Druid",
            zone="battlefield",
            owner="p1",
            controller="p1",
            power=1,
            toughness=1,
        )
        _add_card(
            state,
            object_id="11",
            ref="dathon_src",
            name="Dathon and Picard at El-Adrel",
            oracle_id=DATHON_ORACLE_ID,
            type_line="Instant",
            zone="stack",
            owner="p1",
            controller="p1",
        )
        registry = build_default_semantic_choice_registry()
        hm = registry.handler_for_operation(DATHON_OP)
        ht = registry.handler_for_operation(DATHON_TEMBA_OP)
        ctx = SimpleNamespace(state=state, actor="p1")

        prep_m = hm.prepare(
            {"op": DATHON_OP, "p2_b5_06_version": 1, "_actor": "p1", "_source_ref": "dathon_src"},
            ctx,
        )
        self.assertIsNotNone(prep_m.request)
        comp_m = hm.complete(prep_m.continuation_effect, {"mode": DATHON_MODE_TEMBA}, ctx)
        self.assertEqual(len(comp_m.prepend_effects), 1)
        self.assertEqual(comp_m.prepend_effects[0]["op"], DATHON_TEMBA_OP)

        prep_t = ht.prepare(comp_m.prepend_effects[0], ctx)
        self.assertIsNotNone(prep_t.request)
        comp_t = ht.complete(prep_t.continuation_effect, {"target_ref": "elf_1"}, ctx)
        self.assertEqual(len(comp_t.intents), 1)
        self.assertIsInstance(comp_t.intents[0], DathonTembaIntent)

        _, details = execute_creation_intent(state, comp_t.intents[0])
        self.assertTrue(details["applied"])
        self.assertEqual(dathon_temba_pt_bonus(state, creature), (3, 3))
        self.assertTrue(dathon_temba_has_trample(state, creature))

        removed = cleanup_dathon_temba_eot_effects(state, turn_sequence=1)
        self.assertEqual(removed, 1)
        self.assertEqual(dathon_temba_pt_bonus(state, creature), (0, 0))
        self.assertFalse(dathon_temba_has_trample(state, creature))

    def test_dathon_shaka_mode_apnap_opponents_sac_nontoken_only_p2_sb_186(self) -> None:
        state = _make_state(("p1", "p2", "p3"))
        state.active_player = "p1"
        _add_card(
            state,
            object_id="20",
            ref="p2_token_art",
            name="Treasure Token",
            oracle_id="00000000-0000-0000-0000-000000000020",
            type_line="Artifact — Treasure",
            zone="battlefield",
            owner="p2",
            controller="p2",
            is_token=True,
        )
        p2_real = _add_card(
            state,
            object_id="21",
            ref="p2_sol_ring",
            name="Sol Ring",
            oracle_id="00000000-0000-0000-0000-000000000021",
            type_line="Artifact",
            zone="battlefield",
            owner="p2",
            controller="p2",
        )
        p3_ench = _add_card(
            state,
            object_id="22",
            ref="p3_study",
            name="Rhystic Study",
            oracle_id="00000000-0000-0000-0000-000000000022",
            type_line="Enchantment",
            zone="battlefield",
            owner="p3",
            controller="p3",
        )
        registry = build_default_semantic_choice_registry()
        hm = registry.handler_for_operation(DATHON_OP)
        hs = registry.handler_for_operation(DATHON_SHAKA_OP)
        ctx = SimpleNamespace(state=state, actor="p1")

        prep_m = hm.prepare(
            {
                "op": DATHON_OP,
                "p2_b5_06_version": 1,
                "_actor": "p1",
                "_source_ref": "dathon_src",
                "mode": DATHON_MODE_SHAKA,
            },
            ctx,
        )
        self.assertIsNone(prep_m.request)
        followups = prep_m.auto_continue.prepend_effects
        self.assertEqual([f["_actor"] for f in followups], ["p2", "p3"])

        # p2 can only sacrifice nontoken Sol Ring, NOT Treasure token.
        prep_p2 = hs.prepare(followups[0], SimpleNamespace(state=state, actor="p2"))
        self.assertEqual(prep_p2.request.choice.legal_refs, ("p2_sol_ring",))
        with self.assertRaises(SemanticChoiceError):
            hs.complete(prep_p2.continuation_effect, {"card_ref": "p2_token_art"}, SimpleNamespace(state=state, actor="p2"))
        comp_p2 = hs.complete(prep_p2.continuation_effect, {"card_ref": "p2_sol_ring"}, SimpleNamespace(state=state, actor="p2"))
        self.assertIsInstance(comp_p2.intents[0], DathonShakaIntent)
        _, det_p2 = execute_creation_intent(state, comp_p2.intents[0])
        self.assertTrue(det_p2["sacrificed"])
        self.assertEqual(p2_real.zone, "graveyard")

        # p3 sacrifices Rhystic Study.
        prep_p3 = hs.prepare(followups[1], SimpleNamespace(state=state, actor="p3"))
        self.assertEqual(prep_p3.request.choice.legal_refs, ("p3_study",))
        comp_p3 = hs.complete(prep_p3.continuation_effect, {"card_ref": "p3_study"}, SimpleNamespace(state=state, actor="p3"))
        _, det_p3 = execute_creation_intent(state, comp_p3.intents[0])
        self.assertTrue(det_p3["sacrificed"])
        self.assertEqual(p3_ench.zone, "graveyard")

    def test_stack_effect_binding_p2_sb_186(self) -> None:
        state = _make_state(("p1", "p2"))
        _add_card(
            state,
            object_id="30",
            ref="cg_card",
            name="Common Goal",
            oracle_id=COMMON_GOAL_ORACLE_ID,
            type_line="Sorcery",
            zone="stack",
            owner="p1",
            controller="p1",
        )
        host = SimpleNamespace(state=state)
        item = StackItem(
            ref="stk_1",
            stack_id="1",
            label="Common Goal",
            kind="spell",
            controller="p1",
            source_object_id="30",
            context={"effects": [{"op": COMMON_GOAL_OP, "p2_b5_06_version": 1}]},
        )
        bound = bind_p2_b5_06_effect(host, item, {"op": COMMON_GOAL_OP, "p2_b5_06_version": 1})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "cg_card")


if __name__ == "__main__":
    unittest.main()
