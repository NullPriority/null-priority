"""Unit tests for Mark for Death and Structural Collapse semantic runtime,
choice handlers, wire specs, and binder.
"""
from __future__ import annotations

import unittest
from dataclasses import dataclass, field
from typing import Any

from quorune.characteristic_evaluation import type_parts
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.opponent_cant_block_and_artifact_land_sacrifice_burn import (
    OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_CHOICE_HANDLERS,
    MarkForDeathChoiceHandler,
    StructuralCollapseChoiceHandler,
)
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.opponent_cant_block_and_artifact_land_sacrifice_burn import (
    MARK_FOR_DEATH_NAME,
    MARK_FOR_DEATH_OP,
    MARK_FOR_DEATH_STATS_KEY,
    OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_INTENT_TYPES,
    OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_OPS,
    STRUCTURAL_COLLAPSE_DAMAGE,
    STRUCTURAL_COLLAPSE_NAME,
    STRUCTURAL_COLLAPSE_OP,
    STRUCTURAL_COLLAPSE_STATS_KEY,
    MarkForDeathIntent,
    StructuralCollapseIntent,
    bind_opponent_cant_block_and_artifact_land_sacrifice_burn_effect,
    can_pair_distinct_artifact_and_land,
    eligible_artifact_refs_for_distinct_pair,
    execute_opponent_cant_block_and_artifact_land_sacrifice_burn_intent,
    is_valid_sacrifice_selection,
    sacrifice_plan_for,
)
from stub_state_support import StubPlayer as _StubPlayer, StubStackItem, StubTurnState as _StubState, TupleLogHost
from stub_state_support import StubCard




class _StubHost(TupleLogHost):
    def _effective_card_data(self, card: StubCard) -> dict[str, Any]:
        return {
            "name": card.printed_name,
            "type_line": card.type_line,
            "keywords": list(card.keywords),
        }

    def _type_parts(self, card: StubCard) -> tuple[set[str], set[str], set[str]]:
        return type_parts(card.type_line)


_StubStackItem = StubStackItem


def _make_host(
    seats: tuple[str, ...] = ("p1", "p2"),
    cards: tuple[StubCard, ...] = (),
    turn_sequence: int = 3,
) -> _StubHost:
    players = {s: _StubPlayer(seat=s) for s in seats}
    card_map = {c.object_id: c for c in cards}
    return _StubHost(_StubState(players=players, cards=card_map, turn_sequence=turn_sequence))


def _make_spell_item(
    name: str,
    controller: str = "p1",
    targets: tuple[str, ...] = (),
) -> _StubStackItem:
    return _StubStackItem(
        stack_id="stk-1",
        ref="spell:1",
        kind="spell",
        controller=controller,
        label=name,
        card_object_id="obj-spell-1",
        source_object_id="obj-spell-1",
        targets=targets,
        context={},
    )


class OpponentCantBlockAndArtifactLandSacrificeBurnTests(unittest.TestCase):
    def test_cantblock_sac_burn_registry_and_wire_specs(self) -> None:
        registry = SemanticChoiceRegistry(())
        for handler in OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_CHOICE_HANDLERS:
            registry.register(handler)

        self.assertIsNotNone(registry.handler_for_operation(MARK_FOR_DEATH_OP))
        self.assertIsNotNone(registry.handler_for_operation(STRUCTURAL_COLLAPSE_OP))
        self.assertEqual(
            OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_OPS,
            frozenset({MARK_FOR_DEATH_OP, STRUCTURAL_COLLAPSE_OP}),
        )
        self.assertEqual(
            OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_INTENT_TYPES,
            (MarkForDeathIntent, StructuralCollapseIntent),
        )

        handlers = load_p2_wire_spec_handlers()
        face_names = {
            name for h in handlers for name in getattr(h, "face_names", ())
        }
        self.assertIn(MARK_FOR_DEATH_NAME, face_names)
        self.assertIn(STRUCTURAL_COLLAPSE_NAME, face_names)

    def test_cantblock_sac_burn_binder_preserves_targets_and_defaults(self) -> None:
        host = _make_host(seats=("p1", "p2"), turn_sequence=5)
        mfd_item = _make_spell_item(MARK_FOR_DEATH_NAME, controller="p1", targets=("c2",))
        bound_mfd = bind_opponent_cant_block_and_artifact_land_sacrifice_burn_effect(
            host, mfd_item, {"op": MARK_FOR_DEATH_OP}
        )
        self.assertEqual(bound_mfd["target_ref"], "c2")
        self.assertEqual(bound_mfd["turn_sequence"], 5)

        sc_item = _make_spell_item(STRUCTURAL_COLLAPSE_NAME, controller="p1", targets=("p2",))
        bound_sc = bind_opponent_cant_block_and_artifact_land_sacrifice_burn_effect(
            host, sc_item, {"op": STRUCTURAL_COLLAPSE_OP}
        )
        self.assertEqual(bound_sc["target_player"], "p2")
        self.assertEqual(bound_sc["damage_amount"], STRUCTURAL_COLLAPSE_DAMAGE)

    # ------------------------------------------------------------------
    # Mark for Death
    # ------------------------------------------------------------------

    def test_mark_for_death_untaps_forces_block_and_restricts_others_multiplayer(self) -> None:
        c_p1 = StubCard(object_id="o1", ref="c1", printed_name="Ally Bear", owner="p1", controller="p1", type_line="Creature — Bear")
        c_p2_tapped = StubCard(object_id="o2", ref="c2", printed_name="Marked Goblin", owner="p2", controller="p2", type_line="Creature — Goblin", tapped=True)
        c_p2_other = StubCard(object_id="o3", ref="c3", printed_name="Other Elf", owner="p2", controller="p2", type_line="Creature — Elf")
        c_p3 = StubCard(object_id="o4", ref="c4", printed_name="Third Player Beast", owner="p3", controller="p3", type_line="Creature — Beast")
        a_p2 = StubCard(object_id="o5", ref="a2", printed_name="Sol Ring", owner="p2", controller="p2", type_line="Artifact")
        host = _make_host(
            seats=("p1", "p2", "p3"),
            cards=(c_p1, c_p2_tapped, c_p2_other, c_p3, a_p2),
            turn_sequence=4,
        )

        handler = MarkForDeathChoiceHandler()
        item = _make_spell_item(MARK_FOR_DEATH_NAME, controller="p1")
        prep = handler.prepare(host, item, {"op": MARK_FOR_DEATH_OP, "controller": "p1", "source_ref": "spell:1"})
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("c2", "c3", "c4"))
        self.assertEqual(prep.request.choice.visibility, "public")

        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, prep.request, prep.continuation_effect, {"target_ref": "c1"})

        comp = handler.complete(host, prep.request, prep.continuation_effect, {"target_ref": "c2"})
        self.assertEqual(len(comp.intents), 1)
        result = execute_opponent_cant_block_and_artifact_land_sacrifice_burn_intent(
            host, comp.intents[0]
        )

        self.assertFalse(c_p2_tapped.tapped)
        self.assertTrue(c_p2_tapped.annotations["must_block_this_turn"])
        self.assertTrue(c_p2_tapped.annotations["must_block_optional_costs_not_required"])
        self.assertTrue(c_p2_tapped.annotations["must_block_controller_chooses_attacker"])
        self.assertTrue(c_p2_tapped.annotations["must_block_noop_if_cant_block"])
        self.assertTrue(c_p2_other.annotations["cant_block_this_turn"])
        self.assertFalse(c_p1.annotations.get("cant_block_this_turn", False))
        self.assertFalse(c_p3.annotations.get("cant_block_this_turn", False))
        self.assertFalse(c_p2_tapped.annotations.get("cant_block_this_turn", False))
        self.assertEqual(result["other_cant_block_refs"], ("c3",))
        self.assertEqual(len(host.state.players["p2"].stats[MARK_FOR_DEATH_STATS_KEY]), 1)

    def test_mark_for_death_no_targets_and_fizzle_on_resolution(self) -> None:
        c_p1 = StubCard(object_id="o1", ref="c1", printed_name="Ally Bear", owner="p1", controller="p1", type_line="Creature — Bear")
        host = _make_host(seats=("p1", "p2"), cards=(c_p1,))
        handler = MarkForDeathChoiceHandler()
        item = _make_spell_item(MARK_FOR_DEATH_NAME, controller="p1")

        prep = handler.prepare(host, item, {"op": MARK_FOR_DEATH_OP, "controller": "p1", "source_ref": "spell:1"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        res = execute_opponent_cant_block_and_artifact_land_sacrifice_burn_intent(
            host, prep.preparation_intents[0]
        )
        self.assertFalse(res["resolved"])
        self.assertEqual(res["reason"], "no_target")

        # Illegal target on resolution (moved to graveyard before resolve).
        dead = StubCard(object_id="o2", ref="c2", printed_name="Gone Goblin", owner="p2", controller="p2", zone="graveyard", type_line="Creature — Goblin")
        other = StubCard(object_id="o3", ref="c3", printed_name="Safe Elf", owner="p2", controller="p2", type_line="Creature — Elf")
        host2 = _make_host(seats=("p1", "p2"), cards=(dead, other))
        fizz = execute_opponent_cant_block_and_artifact_land_sacrifice_burn_intent(
            host2, MarkForDeathIntent(controller="p1", source_ref="spell:1", target_ref="c2")
        )
        self.assertFalse(fizz["resolved"])
        self.assertEqual(fizz["reason"], "illegal_target")
        self.assertFalse(other.annotations.get("cant_block_this_turn", False))

    # ------------------------------------------------------------------
    # Structural Collapse
    # ------------------------------------------------------------------

    def test_structural_collapse_standard_pair_and_hexproof_allowed(self) -> None:
        art = StubCard(object_id="oa", ref="art1", printed_name="Hexproof Relic", owner="p2", controller="p2", type_line="Artifact", keywords=("hexproof",))
        land = StubCard(object_id="ol", ref="land1", printed_name="Mountain", owner="p2", controller="p2", type_line="Basic Land — Mountain")
        p3_land = StubCard(object_id="ol3", ref="land3", printed_name="Island", owner="p3", controller="p3", type_line="Basic Land — Island")
        host = _make_host(seats=("p1", "p2", "p3"), cards=(art, land, p3_land))
        handler = StructuralCollapseChoiceHandler()
        item = _make_spell_item(STRUCTURAL_COLLAPSE_NAME, controller="p1")

        # Stage 1: choose target player
        prep1 = handler.prepare(host, item, {"op": STRUCTURAL_COLLAPSE_OP, "controller": "p1", "source_ref": "spell:1"})
        self.assertEqual(prep1.request.choice.field_name, "target_player")
        comp1 = handler.complete(host, prep1.request, prep1.continuation_effect, {"target_player": "p2"})
        self.assertEqual(len(comp1.prepend_effects), 1)

        # Stage 2a: target player chooses artifact
        prep2 = handler.prepare(host, item, comp1.prepend_effects[0])
        self.assertEqual(prep2.request.simultaneous_actors, ("p2",))
        self.assertEqual(prep2.request.choice.legal_refs, ("art1",))
        comp2 = handler.complete(host, prep2.request, prep2.continuation_effect, {"artifact_ref": "art1"})
        self.assertEqual(len(comp2.prepend_effects), 1)

        # Stage 2b: target player chooses land
        prep3 = handler.prepare(host, item, comp2.prepend_effects[0])
        self.assertEqual(prep3.request.choice.legal_refs, ("land1",))
        comp3 = handler.complete(host, prep3.request, prep3.continuation_effect, {"land_ref": "land1"})
        res = execute_opponent_cant_block_and_artifact_land_sacrifice_burn_intent(
            host, comp3.intents[0]
        )

        self.assertEqual(art.zone, "graveyard")
        self.assertEqual(land.zone, "graveyard")
        self.assertIn("oa", host.state.players["p2"].zones["graveyard"])
        self.assertIn("ol", host.state.players["p2"].zones["graveyard"])
        self.assertEqual(host.state.players["p2"].life, 18)
        self.assertEqual(host.state.players["p3"].life, 20)
        self.assertEqual(p3_land.zone, "battlefield")
        self.assertEqual(res["sacrificed_refs"], ("art1", "land1"))
        self.assertEqual(len(host.state.players["p2"].stats[STRUCTURAL_COLLAPSE_STATS_KEY]), 1)

    def test_structural_collapse_ruling_70305_no_permanents_still_deals_damage(self) -> None:
        host = _make_host(seats=("p1", "p2"), cards=())
        handler = StructuralCollapseChoiceHandler()
        item = _make_spell_item(STRUCTURAL_COLLAPSE_NAME, controller="p1", targets=("p2",))
        prep = handler.prepare(host, item, {"op": STRUCTURAL_COLLAPSE_OP, "controller": "p1", "source_ref": "spell:1"})
        self.assertIsNone(prep.request)
        res = execute_opponent_cant_block_and_artifact_land_sacrifice_burn_intent(
            host, prep.preparation_intents[0]
        )
        self.assertEqual(res["sacrificed_refs"], ())
        self.assertEqual(host.state.players["p2"].life, 18)

    def test_structural_collapse_ruling_70306_artifact_land_plus_normal_land(self) -> None:
        al = StubCard(object_id="oal", ref="al1", printed_name="Great Furnace", owner="p2", controller="p2", type_line="Artifact Land")
        land = StubCard(object_id="ol", ref="l1", printed_name="Mountain", owner="p2", controller="p2", type_line="Basic Land — Mountain")
        host = _make_host(seats=("p1", "p2"), cards=(al, land))
        handler = StructuralCollapseChoiceHandler()
        item = _make_spell_item(STRUCTURAL_COLLAPSE_NAME, controller="p1", targets=("p2",))

        prep_a = handler.prepare(host, item, {"op": STRUCTURAL_COLLAPSE_OP, "controller": "p1", "source_ref": "spell:1"})
        self.assertEqual(prep_a.request.choice.legal_refs, ("al1",))
        comp_a = handler.complete(host, prep_a.request, prep_a.continuation_effect, {"artifact_ref": "al1"})

        prep_l = handler.prepare(host, item, comp_a.prepend_effects[0])
        # Cannot re-select al1 for land!
        self.assertEqual(prep_l.request.choice.legal_refs, ("l1",))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, prep_l.request, prep_l.continuation_effect, {"land_ref": "al1"})

        comp_l = handler.complete(host, prep_l.request, prep_l.continuation_effect, {"land_ref": "l1"})
        execute_opponent_cant_block_and_artifact_land_sacrifice_burn_intent(host, comp_l.intents[0])
        self.assertEqual(al.zone, "graveyard")
        self.assertEqual(land.zone, "graveyard")
        self.assertEqual(host.state.players["p2"].life, 18)

    def test_structural_collapse_ruling_70306_artifact_land_plus_normal_artifact(self) -> None:
        al = StubCard(object_id="oal", ref="al1", printed_name="Great Furnace", owner="p2", controller="p2", type_line="Artifact Land")
        art = StubCard(object_id="oa", ref="a1", printed_name="Sol Ring", owner="p2", controller="p2", type_line="Artifact")
        host = _make_host(seats=("p1", "p2"), cards=(al, art))
        handler = StructuralCollapseChoiceHandler()
        item = _make_spell_item(STRUCTURAL_COLLAPSE_NAME, controller="p1", targets=("p2",))

        prep_a = handler.prepare(host, item, {"op": STRUCTURAL_COLLAPSE_OP, "controller": "p1", "source_ref": "spell:1"})
        # al1 MUST be excluded from artifact choices because it is the only land.
        self.assertEqual(prep_a.request.choice.legal_refs, ("a1",))
        comp_a = handler.complete(host, prep_a.request, prep_a.continuation_effect, {"artifact_ref": "a1"})

        prep_l = handler.prepare(host, item, comp_a.prepend_effects[0])
        self.assertEqual(prep_l.request.choice.legal_refs, ("al1",))
        comp_l = handler.complete(host, prep_l.request, prep_l.continuation_effect, {"land_ref": "al1"})
        execute_opponent_cant_block_and_artifact_land_sacrifice_burn_intent(host, comp_l.intents[0])
        self.assertEqual(art.zone, "graveyard")
        self.assertEqual(al.zone, "graveyard")
        self.assertEqual(host.state.players["p2"].life, 18)

    def test_structural_collapse_ruling_70306_single_artifact_land_only(self) -> None:
        al = StubCard(object_id="oal", ref="al1", printed_name="Great Furnace", owner="p2", controller="p2", type_line="Artifact Land")
        host = _make_host(seats=("p1", "p2"), cards=(al,))
        handler = StructuralCollapseChoiceHandler()
        item = _make_spell_item(STRUCTURAL_COLLAPSE_NAME, controller="p1", targets=("p2",))

        prep = handler.prepare(host, item, {"op": STRUCTURAL_COLLAPSE_OP, "controller": "p1", "source_ref": "spell:1"})
        self.assertIsNone(prep.request)
        res = execute_opponent_cant_block_and_artifact_land_sacrifice_burn_intent(
            host, prep.preparation_intents[0]
        )
        self.assertEqual(res["sacrificed_refs"], ("al1",))
        self.assertEqual(al.zone, "graveyard")
        self.assertEqual(host.state.players["p2"].life, 18)

    def test_structural_collapse_rejects_duplicate_artifact_land_when_distinct_exists(self) -> None:
        al1 = StubCard(object_id="oal1", ref="al1", printed_name="Great Furnace", owner="p2", controller="p2", type_line="Artifact Land")
        al2 = StubCard(object_id="oal2", ref="al2", printed_name="Seat of the Synod", owner="p2", controller="p2", type_line="Artifact Land")
        host = _make_host(seats=("p1", "p2"), cards=(al1, al2))

        self.assertTrue(can_pair_distinct_artifact_and_land(("al1", "al2"), ("al1", "al2")))
        self.assertEqual(sacrifice_plan_for(("al1", "al2"), ("al1", "al2")), "distinct_pair")
        self.assertEqual(
            eligible_artifact_refs_for_distinct_pair(("al1", "al2"), ("al1", "al2")),
            ("al1", "al2"),
        )
        self.assertFalse(is_valid_sacrifice_selection("al1", "al1", ("al1", "al2"), ("al1", "al2")))

        with self.assertRaises(SemanticNodeError):
            execute_opponent_cant_block_and_artifact_land_sacrifice_burn_intent(
                host,
                StructuralCollapseIntent(
                    controller="p1",
                    source_ref="spell:1",
                    target_player="p2",
                    artifact_ref="al1",
                    land_ref="al1",
                ),
            )
        self.assertEqual(al1.zone, "battlefield")
        self.assertEqual(host.state.players["p2"].life, 20)

    def test_structural_collapse_artifact_only_and_land_only_plans(self) -> None:
        art = StubCard(object_id="oa", ref="a1", printed_name="Sol Ring", owner="p2", controller="p2", type_line="Artifact")
        host_a = _make_host(seats=("p1", "p2"), cards=(art,))
        handler = StructuralCollapseChoiceHandler()
        item = _make_spell_item(STRUCTURAL_COLLAPSE_NAME, controller="p1", targets=("p2",))
        prep_a = handler.prepare(host_a, item, {"op": STRUCTURAL_COLLAPSE_OP, "controller": "p1", "source_ref": "spell:1"})
        comp_a = handler.complete(host_a, prep_a.request, prep_a.continuation_effect, {"artifact_ref": "a1"})
        execute_opponent_cant_block_and_artifact_land_sacrifice_burn_intent(host_a, comp_a.intents[0])
        self.assertEqual(art.zone, "graveyard")
        self.assertEqual(host_a.state.players["p2"].life, 18)

        land = StubCard(object_id="ol", ref="l1", printed_name="Mountain", owner="p2", controller="p2", type_line="Basic Land — Mountain")
        host_l = _make_host(seats=("p1", "p2"), cards=(land,))
        prep_l = handler.prepare(host_l, item, {"op": STRUCTURAL_COLLAPSE_OP, "controller": "p1", "source_ref": "spell:1"})
        comp_l = handler.complete(host_l, prep_l.request, prep_l.continuation_effect, {"land_ref": "l1"})
        execute_opponent_cant_block_and_artifact_land_sacrifice_burn_intent(host_l, comp_l.intents[0])
        self.assertEqual(land.zone, "graveyard")
        self.assertEqual(host_l.state.players["p2"].life, 18)


if __name__ == "__main__":
    unittest.main()
