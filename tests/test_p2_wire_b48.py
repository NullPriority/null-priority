from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b48 to p2_wire_specs/sb_3.json.
PRISON_TERM_ETB_MOVE_CAPABILITY = 'trigger.etb.opponent_creature_optional_aura_move'
PRISON_TERM_ETB_MOVE_CAPS = ('attachment.action.optional_entry_aura_reattachment', 'trigger.etb.opponent_creature_optional_aura_move', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
WRECK_AND_REBUILD_CAPABILITY = 'spell.modal.destroy_artifact_enchantment_or_mill_five_return_land'
WRECK_AND_REBUILD_CAPS = ('casting.flashback.fixed_mana', 'permanent.destroy.effect', 'spell.modal.destroy_artifact_enchantment_or_mill_five_return_land', 'zone.return.own_graveyard_tapped_land_choice')
XYRIS_COMBAT_DAMAGE_DRAW_CAPABILITY = 'trigger.combat_damage.mutual_draw_damage'
XYRIS_COMBAT_DAMAGE_DRAW_CAPS = ('trigger.combat_damage.mutual_draw_damage', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'zone.draw.library_to_hand')
XYRIS_EXTRA_DRAW_CAPABILITY = 'trigger.opponent_draw.extra_snake_token'
XYRIS_EXTRA_DRAW_CAPS = ('token.creation.fixed_definition', 'trigger.event.normalized_public_action', 'trigger.opponent_draw.extra_snake_token', 'trigger.placement.apnap')
YUFFIE_ETB_CAPABILITY = 'trigger.etb.steal_noncreature_artifact_optional_equip'
YUFFIE_ETB_CAPS = ('attachment.action.optional_equipment_set', 'continuous.control.fixed_resolution', 'trigger.etb.steal_noncreature_artifact_optional_equip', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
YUNA_DEATH_TRANSFER_CAPABILITY = 'trigger.death.transfer_all_counters_as_plus_one'
YUNA_DEATH_TRANSFER_CAPS = ('counter.producer.departure_snapshot_transfer', 'trigger.death.transfer_all_counters_as_plus_one', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
YUNA_GRAND_SUMMON_CAPABILITY = 'mana.activated.any_color_next_creature_two_counters'
YUNA_GRAND_SUMMON_CAPS = ('counter.producer.fixed_effect', 'mana.activated.any_color_next_creature_two_counters', 'mana.activated.fixed_output')
ZIMONES_HYPOTHESIS_CAPABILITY = 'spell.bounce.optional_counter_then_power_parity'
ZIMONES_HYPOTHESIS_CAPS = ('counter.producer.fixed_effect', 'spell.bounce.optional_counter_then_power_parity', 'zone.move.private_hand_collection')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_b48 import (
    FAMILY_CARDS,
    activate_yuna_grand_summon,
    can_activate_ability_under_prison_term,
    can_activate_yuffie_ninjutsu,
    can_cast_wreck_and_rebuild_flashback,
    consume_yuna_creature_cast_bonus,
    prison_term_restrictions,
    resolve_court_hussar_look_etb,
    resolve_court_hussar_sacrifice_etb,
    resolve_prison_term_etb_move,
    resolve_wreck_and_rebuild,
    resolve_xyris_combat_damage_trigger,
    resolve_yuffie_etb,
    resolve_yuffie_ninjutsu,
    resolve_yuna_death_trigger,
    resolve_zimones_hypothesis,
    should_xyris_trigger_on_draw,
    wreck_and_rebuild_leave_stack_zone,
    wreck_and_rebuild_total_cost,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Wreck and Rebuild",
        WRECK_AND_REBUILD_CAPABILITY,
        tuple(c for c in WRECK_AND_REBUILD_CAPS if c != WRECK_AND_REBUILD_CAPABILITY),
    ),
    (
        "Xyris, the Writhing Storm",
        XYRIS_EXTRA_DRAW_CAPABILITY,
        tuple(c for c in XYRIS_EXTRA_DRAW_CAPS if c != XYRIS_EXTRA_DRAW_CAPABILITY),
    ),
    (
        "Xyris, the Writhing Storm",
        XYRIS_COMBAT_DAMAGE_DRAW_CAPABILITY,
        tuple(c for c in XYRIS_COMBAT_DAMAGE_DRAW_CAPS if c != XYRIS_COMBAT_DAMAGE_DRAW_CAPABILITY),
    ),
    (
        "Yuffie, Materia Hunter",
        YUFFIE_ETB_CAPABILITY,
        tuple(c for c in YUFFIE_ETB_CAPS if c != YUFFIE_ETB_CAPABILITY),
    ),
    (
        "Yuna, Grand Summoner",
        YUNA_GRAND_SUMMON_CAPABILITY,
        tuple(c for c in YUNA_GRAND_SUMMON_CAPS if c != YUNA_GRAND_SUMMON_CAPABILITY),
    ),
    (
        "Yuna, Grand Summoner",
        YUNA_DEATH_TRANSFER_CAPABILITY,
        tuple(c for c in YUNA_DEATH_TRANSFER_CAPS if c != YUNA_DEATH_TRANSFER_CAPABILITY),
    ),
    (
        "Zimone's Hypothesis",
        ZIMONES_HYPOTHESIS_CAPABILITY,
        tuple(c for c in ZIMONES_HYPOTHESIS_CAPS if c != ZIMONES_HYPOTHESIS_CAPABILITY),
    ),
    (
        "Prison Term",
        PRISON_TERM_ETB_MOVE_CAPABILITY,
        tuple(c for c in PRISON_TERM_ETB_MOVE_CAPS if c != PRISON_TERM_ETB_MOVE_CAPABILITY),
    ),
)


def _registry_with_fragment_caps(*, cap_status: str = "trusted") -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    by_id = {entry["id"]: idx for idx, entry in enumerate(caps)}
    for card_name, cap_id, deps in _WIRED_CAP_SPECS:
        if cap_id in by_id:
            idx = by_id[cap_id]
            caps[idx] = {**caps[idx], "status": cap_status}
            continue
        by_id[cap_id] = len(caps)
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": cap_status,
                "official_rules": ["603.2", "608.2", "613.1"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_b48",
                    "quorune.rules.p2_b48",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-b48 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-b48 clause"],
                    "outputs": ["exact non-lowerable OracleNode gated on capability closure"],
                    "exclusions": ["non-matching oracle text or untrusted capability"],
                },
                "required_evidence": [
                    "positive",
                    "negative",
                    "interaction",
                    "multiplayer",
                    "privacy",
                    "replay",
                ],
                "positive_tests": ["test_p2_wire_b48_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_b48_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_b48_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_b48_ruling_xyris_and_yuffie"],
                "privacy_tests": ["test_p2_wire_b48_all_cards_exact_with_caps"],
                "replay_tests": ["test_p2_wire_b48_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_b48.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_without_cap(missing_cap_id: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    dropped = {missing_cap_id}
    changed = True
    while changed:
        changed = False
        for row in raw["capabilities"]:
            cid = row["id"]
            if cid not in dropped and dropped.intersection(row.get("dependencies", ())):
                dropped.add(cid)
                changed = True
    raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in dropped]
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireB48CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.default_reg = load_default_capability_registry()
        cls.reg_with_caps = _registry_with_fragment_caps(cap_status="trusted")
        cls.reg_implemented = _registry_with_fragment_caps(cap_status="implemented")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_b48_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_b48"
            for name in handler.face_names
        }
        self.assertEqual(
            claimed,
            {
                "Wreck and Rebuild",
                "Xyris, the Writhing Storm",
                "Yuffie, Materia Hunter",
                "Yuna, Grand Summoner",
                "Zimone's Hypothesis",
                "Prison Term",
            },
        )

    def test_p2_wire_b48_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact")
                self.assertEqual(ir.material_residuals, ())
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertIsInstance(programs, list)
                for prog in programs:
                    self.assertTrue(prog.key)
                    self.assertTrue(prog.oracle_id)
                for face in ir.faces:
                    self.assertTrue(face.exact)
                    for node in face.nodes:
                        self.assertTrue(node.exact)

    def test_p2_wire_b48_preserves_already_exact_nodes(self) -> None:
        cases = (
            ("Wreck and Rebuild", {"front:n4": "ordinary-fixed-mana-flashback-v1"}),
            ("Xyris, the Writhing Storm", {"front:n1": "printed-keyword-list-v1"}),
            ("Yuffie, Materia Hunter", {"front:n1": "fixed-ninjutsu-activation-v1"}),
            (
                "Court Hussar",
                {
                    "front:n1": "printed-keyword-list-v1",
                    "front:n2": "fixed-library-selection-v1",
                    "front:n3": "source-entry-sacrifice-unless-paid-v1",
                },
            ),
            (
                "Prison Term",
                {
                    "front:n1": "printed-keyword-list-v1",
                    "front:n2": "static-attached-restraint-rules-v2",
                },
            ),
        )
        for card_name, expected in cases:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                nodes_by_id = {node.node_id: node for node in ir.faces[0].nodes}
                for node_id, template_id in expected.items():
                    self.assertEqual(nodes_by_id[node_id].template_id, template_id)
                    self.assertTrue(nodes_by_id[node_id].lowerable)
                    self.assertTrue(nodes_by_id[node_id].exact)

    def test_p2_wire_b48_fail_closed_without_caps_or_none(self) -> None:
        cap_by_card = (
            ("Wreck and Rebuild", WRECK_AND_REBUILD_CAPABILITY),
            ("Xyris, the Writhing Storm", XYRIS_EXTRA_DRAW_CAPABILITY),
            ("Yuffie, Materia Hunter", YUFFIE_ETB_CAPABILITY),
            ("Yuna, Grand Summoner", YUNA_GRAND_SUMMON_CAPABILITY),
            ("Zimone's Hypothesis", ZIMONES_HYPOTHESIS_CAPABILITY),
            ("Prison Term", PRISON_TERM_ETB_MOVE_CAPABILITY),
        )
        for card_name, cap_id in cap_by_card:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=_registry_without_cap(cap_id),
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_missing.status, "exact")
                missing_blockers = {
                    b for r in ir_missing.material_residuals for b in r.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", missing_blockers)

                ir_impl = compile_oracle_card(
                    record,
                    capability_registry=self.reg_implemented,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_impl.status, "exact")

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                none_blockers = {
                    b for r in ir_none.material_residuals for b in r.blockers
                }
                self.assertIn(f"capability:{cap_id}", none_blockers)


class P2WireB48RulingsTests(unittest.TestCase):
    def test_p2_wire_b48_ruling_wreck_and_rebuild_flashback(self) -> None:
        self.assertTrue(
            can_cast_wreck_and_rebuild_flashback(
                zone="graveyard",
                is_active_player=True,
                is_main_phase=True,
                stack_empty=True,
            )
        )
        self.assertFalse(
            can_cast_wreck_and_rebuild_flashback(
                zone="graveyard",
                is_active_player=False,
                is_main_phase=True,
                stack_empty=True,
            )
        )
        cost = wreck_and_rebuild_total_cost(use_flashback=True, cost_increases=1, cost_reductions=2)
        self.assertEqual(cost["total_cost"], "{2}{R}{G}")
        self.assertEqual(cost["mana_value"], 3)
        self.assertEqual(wreck_and_rebuild_leave_stack_zone(use_flashback=True, leave_reason="countered"), "exile")
        res = resolve_wreck_and_rebuild(
            source_ref="wr1",
            caster_seat="p1",
            mode="mill_five_return_land",
            use_flashback=True,
            library=[{"ref": "l1", "type_line": "Basic Land — Forest"}],
            chosen_land_ref="l1",
        )
        self.assertEqual(res["destination_zone"], "exile")
        self.assertTrue(res["returned_land"]["tapped"])

    def test_p2_wire_b48_ruling_xyris_and_yuffie(self) -> None:
        self.assertFalse(
            should_xyris_trigger_on_draw(
                xyris_controller="p1",
                drawing_player="p2",
                is_actual_draw=False,
                is_drawing_players_draw_step=False,
                draws_already_in_this_draw_step=0,
            )
        )
        self.assertFalse(
            should_xyris_trigger_on_draw(
                xyris_controller="p1",
                drawing_player="p2",
                is_actual_draw=True,
                is_drawing_players_draw_step=True,
                draws_already_in_this_draw_step=0,
            )
        )
        lethal = resolve_xyris_combat_damage_trigger(
            source_ref="xy1",
            xyris_controller="p1",
            damaged_player="p2",
            damage=5,
            controller_library_size=2,
            damaged_player_library_size=10,
            damaged_player_life_after_damage=0,
        )
        self.assertEqual(lethal["game_result"], "controller_wins")
        self.assertEqual(lethal["controller_draws"], 0)
        both_decked = resolve_xyris_combat_damage_trigger(
            source_ref="xy1",
            xyris_controller="p1",
            damaged_player="p2",
            damage=5,
            controller_library_size=2,
            damaged_player_library_size=4,
            damaged_player_life_after_damage=10,
        )
        self.assertEqual(both_decked["game_result"], "draw")

        self.assertFalse(
            can_activate_yuffie_ninjutsu(
                zone="hand",
                combat_step="declare_attackers",
                attacker_is_unblocked=True,
                attacker_controller="p1",
                activating_player="p1",
            )
        )
        nin = resolve_yuffie_ninjutsu(
            yuffie_ref="yu1",
            activating_player="p1",
            still_in_hand=False,
            returned_attacker_ref="a1",
            attacking_target_ref="p2",
            combat_step="declare_blockers",
        )
        self.assertFalse(nin["entered"])
        etb = resolve_yuffie_etb(
            yuffie_ref="yu1",
            yuffie_controller="p1",
            yuffie_on_battlefield=True,
            yuffie_current_controller="p1",
            target_artifact={"ref": "art1", "type_line": "Artifact", "hexproof": True},
            chosen_equipment={"ref": "eq1", "type_line": "Artifact — Equipment", "controller": "p1"},
        )
        self.assertTrue(etb["fizzled"])
        self.assertIsNone(etb["attached_equipment_ref"])

    def test_p2_wire_b48_ruling_yuna_zimone_hussar_prison_term(self) -> None:
        mana = activate_yuna_grand_summon(
            controller="p1",
            chosen_color="g",
            is_tapped=False,
            has_summoning_sickness=False,
        )
        self.assertEqual(mana["pending_creature_counters"], 2)
        self.assertEqual(consume_yuna_creature_cast_bonus(spell_types=("instant",), pending_creature_counters=2), (0, 2))
        self.assertEqual(consume_yuna_creature_cast_bonus(spell_types=("creature",), pending_creature_counters=2), (2, 0))
        death = resolve_yuna_death_trigger(
            yuna_ref="yn1",
            yuna_controller="p1",
            dying_permanent={
                "ref": "p1",
                "controller": "p1",
                "from_zone": "battlefield",
                "to_zone": "graveyard",
                "counters": {"+1/+1": 1, "shield": 2},
            },
            target_creature={"ref": "c1", "type_line": "Creature — Elf"},
        )
        self.assertEqual(death["counters_added"], 3)

        zim = resolve_zimones_hypothesis(
            source_ref="zh1",
            creatures=[
                {"ref": "c0", "power": 0, "owner": "p2"},
                {"ref": "c1", "power": 1, "owner": "p2"},
            ],
            chosen_parity="even",
            counter_creature_ref="c1",
        )
        self.assertFalse(zim["priority_window_after_choice"])
        self.assertEqual(set(zim["bounced_refs"]), {"c0", "c1"})

        self.assertTrue(
            resolve_court_hussar_sacrifice_etb(
                source_ref="ch1", was_cast=False, white_mana_spent=1
            )["sacrificed"]
        )
        self.assertEqual(
            resolve_court_hussar_look_etb(
                source_ref="ch1",
                library=[{"ref": "a"}, {"ref": "b"}, {"ref": "c"}, {"ref": "d"}],
                hand_choice_ref="b",
                bottom_order_refs=("c", "a"),
            )["bottom_refs"],
            ["c", "a"],
        )

        self.assertFalse(prison_term_restrictions("c1")["can_activate_mana_abilities"])
        self.assertFalse(
            can_activate_ability_under_prison_term(
                is_enchanted_by_prison_term=True, ability_text="{T}: Add {G}."
            )
        )
        self.assertFalse(
            resolve_prison_term_etb_move(
                aura_ref="pt1",
                aura_controller="p1",
                aura_on_battlefield=False,
                current_enchanted_ref=None,
                entering_permanent={"ref": "c2", "type_line": "Creature", "controller": "p2"},
            )["moved"]
        )
