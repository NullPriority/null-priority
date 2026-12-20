from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b40 handlers to p2_wire_specs/sb_2.json.
PRIMORDIAL_MIST_CAPABILITY = 'permanent.manifest.end_step_optional_and_exile_play'
PRIMORDIAL_MIST_CAPS = ('keyword_action.manifest.card', 'permanent.exile.effect', 'permanent.manifest.end_step_optional_and_exile_play', 'trigger.placement.apnap', 'zone.change.destination_replacement')
PROFESSOR_HOJO_CAPABILITY = 'creature.activated_target.first_discount_and_once_turn_draw'
PROFESSOR_HOJO_CAPS = ('creature.activated_target.first_discount_and_once_turn_draw', 'trigger.placement.apnap')
PROGENITORS_ICON_CAPABILITY = 'artifact.chosen_type.next_spell_flash_grant'
PROGENITORS_ICON_CAPS = ('artifact.chosen_type.next_spell_flash_grant', 'casting.permission.classic_flash_cleanup')
REAPERS_SCYTHE_CAPABILITY = 'equipment.end_step.soul_counter_per_player_life_loss'
REAPERS_SCYTHE_CAPS = ('equipment.end_step.soul_counter_per_player_life_loss', 'trigger.placement.apnap')
REEF_WORM_CAPABILITY = 'trigger.death.token_chain_fish_whale_kraken'
REEF_WORM_CAPS = ('token.creation.fixed_definition', 'trigger.death.token_chain_fish_whale_kraken', 'trigger.placement.apnap')
REIGN_OF_THE_PIT_CAPABILITY = 'spell.sacrifice.each_player_creature_demon_token_lki_power'
REIGN_OF_THE_PIT_CAPS = ('spell.sacrifice.each_player_creature_demon_token_lki_power', 'token.creation.fixed_definition', 'zone.change.destination_replacement')
REJOIN_THE_FIGHT_CAPABILITY = 'spell.mill.opponent_distinct_graveyard_creature_return'
REJOIN_THE_FIGHT_CAPS = ('spell.mill.opponent_distinct_graveyard_creature_return', 'zone.change.destination_replacement')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_b40 import (
    FAMILY_CARDS,
    ManifestedPermanent,
    activate_primordial_mist_exile,
    activate_progenitors_icon_flash,
    can_play_primordial_mist_exiled_card,
    can_turn_manifested_face_up,
    choose_progenitors_icon_type,
    consume_progenitors_icon_flash_grant,
    evaluate_professor_hojo_draw_trigger,
    evaluate_reapers_scythe_equipped_static,
    professor_hojo_ability_discount,
    project_manifested_permanent,
    reapers_scythe_equip_spec,
    reset_professor_hojo_turn,
    resolve_primordial_mist_manifest,
    resolve_reapers_scythe_end_step,
    resolve_reapers_scythe_job_select,
    resolve_reef_worm_zone_change,
    resolve_reign_of_the_pit,
    resolve_rejoin_the_fight,
    should_trigger_primordial_mist_end_step,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Primordial Mist",
        PRIMORDIAL_MIST_CAPABILITY,
        tuple(c for c in PRIMORDIAL_MIST_CAPS if c != PRIMORDIAL_MIST_CAPABILITY),
    ),
    (
        "Professor Hojo",
        PROFESSOR_HOJO_CAPABILITY,
        tuple(c for c in PROFESSOR_HOJO_CAPS if c != PROFESSOR_HOJO_CAPABILITY),
    ),
    (
        "Progenitor's Icon",
        PROGENITORS_ICON_CAPABILITY,
        tuple(c for c in PROGENITORS_ICON_CAPS if c != PROGENITORS_ICON_CAPABILITY),
    ),
    (
        "Reaper's Scythe",
        REAPERS_SCYTHE_CAPABILITY,
        tuple(c for c in REAPERS_SCYTHE_CAPS if c != REAPERS_SCYTHE_CAPABILITY),
    ),
    (
        "Reef Worm",
        REEF_WORM_CAPABILITY,
        tuple(c for c in REEF_WORM_CAPS if c != REEF_WORM_CAPABILITY),
    ),
    (
        "Reign of the Pit",
        REIGN_OF_THE_PIT_CAPABILITY,
        tuple(c for c in REIGN_OF_THE_PIT_CAPS if c != REIGN_OF_THE_PIT_CAPABILITY),
    ),
    (
        "Rejoin the Fight",
        REJOIN_THE_FIGHT_CAPABILITY,
        tuple(c for c in REJOIN_THE_FIGHT_CAPS if c != REJOIN_THE_FIGHT_CAPABILITY),
    ),
)


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    removed = {cap_id}
    changed = True
    while changed:
        changed = False
        for entry in raw["capabilities"]:
            if entry["id"] not in removed and removed.intersection(entry.get("dependencies", ())):
                removed.add(entry["id"])
                changed = True
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] not in removed]
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_with_fragment_caps(*, cap_status: str = "trusted") -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = [dict(entry) for entry in raw["capabilities"]]
    by_id = {entry["id"]: entry for entry in caps}
    existing_ids = set(by_id)
    for card_name, cap_id, deps in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            if cap_status != "trusted":
                by_id[cap_id]["status"] = cap_status
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": cap_status,
                "official_rules": ["603.2", "608.2", "701.40"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_b40",
                    "quorune.rules.p2_b40",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-b40 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-b40 clause"],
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
                "positive_tests": ["test_p2_wire_b40_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_b40_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_b40_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_b40_ruling_reign_of_the_pit_and_rejoin"],
                "privacy_tests": ["test_p2_wire_b40_ruling_primordial_mist"],
                "replay_tests": ["test_p2_wire_b40_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_b40.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireB40CompilerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(_PINNED_DB)
        self.reg_with_caps = _registry_with_fragment_caps(cap_status="trusted")
        self.reg_untrusted = _registry_with_fragment_caps(cap_status="implemented")
        self.reg_default = load_default_capability_registry()

    def test_p2_wire_b40_handlers_auto_discovered(self) -> None:
        handlers = [h for h in discover_p2_face_handlers(refresh=True) if h.source == "p2_wire_b40"]
        claimed = {name for h in handlers for name in h.face_names}
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_b40_all_cards_exact_with_caps(self) -> None:
        for card_name, cap_id, _ in _WIRED_CAP_SPECS:
            card = self.db.lookup(card_name)
            ir = compile_oracle_card(
                card,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertEqual(ir.status, "exact", f"{card_name} expected exact, got {ir.status}")
            self.assertEqual(ir.material_residuals, (), f"{card_name} had material residuals")
            self.assertTrue(all(face.exact for face in ir.faces))
            self.assertTrue(
                any(cap_id in node.capability_dependencies for face in ir.faces for node in face.nodes),
                f"{card_name} missing {cap_id} in capability_dependencies",
            )
            programs = generated_programs(
                self.db,
                card,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            for prog in programs:
                self.assertTrue(prog.key)
                self.assertEqual(prog.oracle_id, card.oracle_id)

    def test_p2_wire_b40_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _ in _WIRED_CAP_SPECS:
            card = self.db.lookup(card_name)

            ir_missing = compile_oracle_card(
                card,
                capability_registry=_registry_without_cap(cap_id),
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir_missing.status, "exact", f"{card_name} should fail closed without cap")
            missing_blockers = {b for r in ir_missing.material_residuals for b in r.blockers}
            self.assertIn(f"capability:missing:{cap_id}", missing_blockers)

            ir_untrusted = compile_oracle_card(
                card,
                capability_registry=self.reg_untrusted,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir_untrusted.status, "exact", f"{card_name} should fail closed when implemented")

            ir_none = compile_oracle_card(
                card,
                capability_registry=None,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir_none.status, "exact", f"{card_name} should fail closed with None registry")
            none_blockers = {b for r in ir_none.material_residuals for b in r.blockers}
            self.assertIn(f"capability:{cap_id}", none_blockers)

    def test_p2_wire_b40_preserves_already_exact_nodes(self) -> None:
        icon_card = self.db.lookup("Progenitor's Icon")
        icon_ir = compile_oracle_card(
            icon_card,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        icon_nodes = icon_ir.faces[0].nodes
        self.assertEqual(len(icon_nodes), 3)
        self.assertEqual(icon_nodes[0].template_id, "intrinsic-entry-designation-v1")
        self.assertEqual(icon_nodes[1].template_id, "activated-mana-fixed-output-v1")
        self.assertEqual(icon_nodes[2].template_id, "p2-b40-progenitors-icon-flash-grant-v1")
        self.assertFalse(icon_nodes[2].lowerable)

        scythe_card = self.db.lookup("Reaper's Scythe")
        scythe_ir = compile_oracle_card(
            scythe_card,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        scythe_nodes = scythe_ir.faces[0].nodes
        self.assertEqual(len(scythe_nodes), 4)
        self.assertEqual(scythe_nodes[0].template_id, "create-attached-equipment-token-v2")
        self.assertEqual(scythe_nodes[1].template_id, "p2-b40-reapers-scythe-soul-counters-v1")
        self.assertFalse(scythe_nodes[1].lowerable)
        self.assertEqual(scythe_nodes[2].template_id, "continuous-attached-fixed-characteristics-v1")
        self.assertEqual(scythe_nodes[3].template_id, "printed-keyword-list-v1")


class P2WireB40RulingsTests(unittest.TestCase):
    def test_p2_wire_b40_ruling_primordial_mist(self) -> None:
        self.assertTrue(
            should_trigger_primordial_mist_end_step(
                active_seat="p1",
                controller_seat="p1",
                step="end_step",
            )
        )
        self.assertFalse(
            should_trigger_primordial_mist_end_step(
                active_seat="p2",
                controller_seat="p1",
                step="end_step",
            )
        )
        manifested, rest = resolve_primordial_mist_manifest(
            controller_seat="p1",
            library_top_to_bottom=[
                {"object_id": "c1", "name": "Island", "types": ["Land"], "mana_cost": {}},
            ],
            accept_optional=True,
        )
        assert manifested is not None
        self.assertEqual(rest, ())
        self.assertFalse(can_turn_manifested_face_up(manifested))
        opp_view = project_manifested_permanent(manifested, "p2")
        self.assertNotIn("hidden_front", opp_view)
        self.assertEqual(opp_view["power"], 2)
        self.assertEqual(opp_view["toughness"], 2)
        self.assertEqual(opp_view["mana_value"], 0)
        ctrl_view = project_manifested_permanent(manifested, "p1")
        self.assertIn("hidden_front", ctrl_view)

        exiled = activate_primordial_mist_exile(
            activator_seat="p1",
            permanent=manifested,
            turn_number=3,
        )
        self.assertFalse(exiled["triggers_turned_face_up"])
        perm = exiled["permission"]
        self.assertTrue(
            can_play_primordial_mist_exiled_card(
                perm, player_seat="p1", current_turn=3, timing="sorcery", has_land_play=True
            )
        )
        self.assertFalse(
            can_play_primordial_mist_exiled_card(
                perm, player_seat="p1", current_turn=3, timing="sorcery", has_land_play=False
            )
        )

        token_fd = ManifestedPermanent(
            object_id="t1",
            controller="p1",
            owner="p1",
            is_token=True,
            front_name="Saproling",
            front_types=("Creature",),
            front_mana_cost={},
        )
        token_exiled = activate_primordial_mist_exile(
            activator_seat="p1",
            permanent=token_fd,
            turn_number=3,
        )
        self.assertFalse(token_exiled["permission"].can_play)

    def test_p2_wire_b40_ruling_professor_hojo_and_progenitors_icon(self) -> None:
        state = reset_professor_hojo_turn(1)
        new_cost, applied = professor_hojo_ability_discount(
            state,
            controller_seat="p1",
            activator_seat="p1",
            active_seat="p1",
            target_controllers=["p1"],
            activation_cost={"generic": 2, "G": 1},
        )
        self.assertTrue(applied)
        self.assertEqual(new_cost, {"generic": 0, "G": 1})
        self.assertTrue(
            evaluate_professor_hojo_draw_trigger(
                state,
                controller_seat="p1",
                is_activated_ability=True,
                targeted_creature_controllers=["p1"],
            )
        )
        self.assertFalse(
            evaluate_professor_hojo_draw_trigger(
                state,
                controller_seat="p1",
                is_activated_ability=True,
                targeted_creature_controllers=["p1"],
            )
        )

        icon = choose_progenitors_icon_type("p1", "Elf")
        self.assertTrue(activate_progenitors_icon_flash(icon, turn_number=2))
        self.assertTrue(
            consume_progenitors_icon_flash_grant(
                icon, caster_seat="p1", turn_number=2, spell_subtypes=["Elf"]
            )
        )
        self.assertFalse(
            consume_progenitors_icon_flash_grant(
                icon, caster_seat="p1", turn_number=2, spell_subtypes=["Elf"]
            )
        )

    def test_p2_wire_b40_ruling_reapers_scythe_and_reef_worm(self) -> None:
        self.assertEqual(reapers_scythe_equip_spec().cost_text, "{2}")
        job = resolve_reapers_scythe_job_select(
            equipment_id="eq1",
            controller_seat="p1",
            equipment_on_battlefield=True,
            token_multiplier=2,
            attach_token_index=0,
        )
        self.assertEqual(len(job["tokens_created"]), 2)
        self.assertEqual(job["attached_to"], "eq1:hero:0")
        self.assertTrue(job["enters_as_one_one_before_attach"])

        end_res = resolve_reapers_scythe_end_step(
            active_seat="p1",
            controller_seat="p1",
            step="end_step",
            players_who_lost_life_this_turn=["p2", "p2", "p3"],
            current_soul_counters=1,
        )
        self.assertEqual(end_res["counters_added"], 2)
        self.assertEqual(end_res["total_soul_counters"], 3)

        static = evaluate_reapers_scythe_equipped_static(
            base_power=1,
            base_toughness=1,
            base_subtypes=("Hero",),
            soul_counters=3,
            is_equipped=True,
        )
        self.assertEqual((static["power"], static["toughness"]), (4, 4))
        self.assertIn("assassin", {s.lower() for s in static["subtypes"]})

        fish = resolve_reef_worm_zone_change(
            stage=0, from_zone="battlefield", to_zone="graveyard", controller_seat="p1"
        )
        whale = resolve_reef_worm_zone_change(
            stage=1, from_zone="battlefield", to_zone="graveyard", controller_seat="p1"
        )
        kraken = resolve_reef_worm_zone_change(
            stage=2, from_zone="battlefield", to_zone="graveyard", controller_seat="p1"
        )
        nothing = resolve_reef_worm_zone_change(
            stage=3, from_zone="battlefield", to_zone="graveyard", controller_seat="p1"
        )
        self.assertEqual((fish["name"], whale["name"], kraken["name"]), ("Fish", "Whale", "Kraken"))
        self.assertIsNone(nothing)

    def test_p2_wire_b40_ruling_reign_of_the_pit_and_rejoin(self) -> None:
        reign = resolve_reign_of_the_pit(
            seats=("p1", "p2", "p3", "p4"),
            caster_seat="p1",
            battlefield_creatures=[
                {"object_id": "a", "controller": "p1", "power": 3},
                {"object_id": "b", "controller": "p2", "power": 5},
                {"object_id": "c", "controller": "p3", "power": 0},
                {"object_id": "d", "controller": "p4", "power": -2},
            ],
            choices_by_seat={"p1": "a", "p2": "b", "p3": "c", "p4": "d"},
        )
        self.assertEqual(reign["total_power"], 6)
        self.assertEqual(reign["token"]["power"], 6)
        self.assertEqual(reign["token"]["toughness"], 6)

        rejoin = resolve_rejoin_the_fight(
            seats=("p1", "p2", "p3"),
            caster_seat="p1",
            library_top_to_bottom=[
                {"object_id": "m1", "owner": "p1", "types": ["Creature"]},
                {"object_id": "m2", "owner": "p1", "types": ["Land"]},
                {"object_id": "m3", "owner": "p1", "types": ["Creature"]},
            ],
            existing_graveyard=[],
            opponent_choices={"p2": "m1", "p3": "m3"},
        )
        self.assertEqual(rejoin["opponent_order"], ("p2", "p3"))
        self.assertEqual(
            [c["object_id"] for c in rejoin["returned_to_battlefield"]],
            ["m1", "m3"],
        )


if __name__ == "__main__":
    unittest.main()
