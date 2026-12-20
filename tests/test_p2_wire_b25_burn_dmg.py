from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""Compiler wiring and Scryfall rulings tests for ``quorune/compiler/p2_wire_b25_burn_dmg.py``."""

import json
from pathlib import Path
import random
from typing import Any
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.compiler.p2_wire_b25_burn_dmg import (
    THEATER_OF_HORRORS_NAME,
    THEATER_PLAY_TEMPLATE_ID,
    THEATER_UPKEEP_TEMPLATE_ID,
)
# Constants migrated from p2_wire_b25_burn_dmg to p2_wire_specs/sb_1.json (except Theater of Horrors).
WILDFIRE_DEVILS_NAME = "Wildfire Devils"
BITTER_FEUD_NAME = "Bitter Feud"
ENCHANTERS_BANE_NAME = "Enchanter's Bane"
EVERLASTING_TORMENT_NAME = "Everlasting Torment"
FLAMEBLAST_DRAGON_NAME = "Flameblast Dragon"
WILDFIRE_DEVILS_TEMPLATE_ID = "wildfire-devils-random-exile-copy-free-cast-v1"
BITTER_FEUD_CHOOSE_TEMPLATE_ID = "bitter-feud-as-enters-choose-two-players-v1"
BITTER_FEUD_DOUBLE_TEMPLATE_ID = "bitter-feud-symmetric-damage-double-v1"
ENCHANTERS_BANE_TEMPLATE_ID = "enchanters-bane-end-step-damage-or-sac-v1"
EVERLASTING_TORMENT_WITHER_TEMPLATE_ID = "everlasting-torment-all-damage-wither-v1"
FLAMEBLAST_DRAGON_TEMPLATE_ID = "flameblast-dragon-attack-pay-xr-damage-v1"
P2_B25_BURN_DMG_WIRED_ORACLE_IDS: dict[str, str] = {
    THEATER_OF_HORRORS_NAME: "b391a4ce-52ce-4a8c-bbe5-6053951ee1d4",
    WILDFIRE_DEVILS_NAME: "b446b485-c10b-4175-bb49-16ac2f9e7718",
    BITTER_FEUD_NAME: "e4add901-3f2b-4f92-bb26-7f599e288802",
    ENCHANTERS_BANE_NAME: "1f0548f8-5dec-44b5-b5a9-e55fa4366e08",
    EVERLASTING_TORMENT_NAME: "de41081e-713c-4005-90f7-65d9426208f1",
    FLAMEBLAST_DRAGON_NAME: "3180ee4f-66d7-4b73-bc10-9ee0c790ec18",
}
P2_B25_BURN_DMG_CAPABILITIES: dict[str, str] = {
    THEATER_OF_HORRORS_NAME: "zone.exile.upkeep_top_play_if_opponent_lost_life",
    WILDFIRE_DEVILS_NAME: "trigger.etb_upkeep.random_player_exile_copy_free_cast",
    BITTER_FEUD_NAME: "replacement.damage.chosen_two_players_double",
    ENCHANTERS_BANE_NAME: "trigger.end_step.target_enchantment_damage_unless_sacrifice",
    EVERLASTING_TORMENT_NAME: "damage.static.all_damage_as_wither",
    FLAMEBLAST_DRAGON_NAME: "trigger.attack.optional_pay_xr_damage_any_target",
}
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_b25_burn_dmg import (
    TheaterOfHorrorsState,
    apply_damage_modifiers_in_order,
    apply_life_change_under_torment,
    apply_life_gain_replacement_under_torment,
    bitter_feud_applies,
    can_pay_life_gain_cost,
    can_play_from_theater,
    create_bitter_feud,
    legal_enchanters_bane_targets,
    must_target_self_enchanters_bane,
    play_from_theater,
    resolve_damage_under_torment,
    resolve_enchanters_bane_trigger,
    resolve_flameblast_dragon_trigger,
    resolve_terra_ravager_attack_trigger,
    resolve_theater_activated_damage,
    resolve_wildfire_devils_trigger,
    set_life_total_under_torment,
    theater_end_turn,
    theater_record_damage_to_player,
    theater_record_player_left,
    theater_upkeep_exile,
    trigger_flameblast_dragon,
)
from common import resolve_pinned_card_db

_DB_PATH = resolve_pinned_card_db()
_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_PROFILES = ["traditional", "commander_duel", "commander_review"]
_ALL_CAPS = tuple(sorted(set(P2_B25_BURN_DMG_CAPABILITIES.values())))
_TERRA_RAVAGER_ORACLE_ID = "c7686204-0433-48cf-bbfb-5d32b6a25cc3"


def _cap_entry(cap_id: str, dependencies: list[str] | None = None) -> dict[str, Any]:
    return {
        "id": cap_id,
        "version": 1,
        "status": "trusted",
        "supported_profiles": list(_PROFILES),
        "official_rules": ["603.2", "614.1", "702.80"],
        "dependencies": list(dependencies or []),
        "implementation_components": ["quorune.rules.p2_b25_burn_dmg"],
        "applicability": {
            "summary": f"Bounded contract for {cap_id}.",
            "inputs": ["card state"],
            "outputs": ["updated state"],
            "exclusions": ["unsupported variants"],
        },
        "required_evidence": [
            "positive",
            "negative",
            "interaction",
            "multiplayer",
            "privacy",
            "replay",
        ],
        "positive_tests": ["test_p2_wire_b25_burn_dmg_all_cards_compile_exact"],
        "negative_tests": ["test_p2_wire_b25_burn_dmg_fail_closed_missing_capability"],
        "interaction_tests": ["test_p2_wire_b25_burn_dmg_all_cards_compile_exact"],
        "multiplayer_tests": ["test_p2_wire_b25_burn_dmg_theater_rulings"],
        "privacy_tests": ["test_p2_wire_b25_burn_dmg_all_cards_compile_exact"],
        "replay_tests": ["test_p2_wire_b25_burn_dmg_all_cards_compile_exact"],
        "implementation_mutation_status": "killed",
        "implementation_mutation_rationale": "Fail-closed capability gate verified by negative tests.",
        "dependency_fail_closed_status": "passed",
        "dependency_fail_closed_rationale": "Missing capabilities emit capability:missing blockers.",
        "blockers": [],
    }


def _build_registry(*, include_caps: tuple[str, ...] = _ALL_CAPS) -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    keep = set(include_caps)
    existing = [c for c in raw["capabilities"] if c["id"] not in set(_ALL_CAPS)]
    added = [_cap_entry(cid) for cid in _ALL_CAPS if cid in keep]
    raw["capabilities"] = existing + added
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified("0" * 64)
    return reg


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    return _build_registry(include_caps=tuple(c for c in _ALL_CAPS if c != cap_id))


class TestP2WireB25BurnDmgCompiler(unittest.TestCase):
    """Compiler discovery, exact compilation, program generation, and fail-closed tests."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = CardDatabase(_DB_PATH)
        cls.reg_with_caps = _build_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.catalog.close()

    def test_p2_wire_b25_burn_dmg_handlers_autodiscovered(self) -> None:
        handlers = discover_p2_face_handlers()
        wired_faces: set[str] = set()
        for handler in handlers:
            if handler.source == "p2_wire_b25_burn_dmg":
                wired_faces.update(handler.face_names)
        self.assertEqual(wired_faces, set(P2_B25_BURN_DMG_WIRED_ORACLE_IDS.keys()))

    def test_p2_wire_b25_burn_dmg_all_cards_compile_exact(self) -> None:
        expected_templates = {
            THEATER_OF_HORRORS_NAME: {THEATER_UPKEEP_TEMPLATE_ID, THEATER_PLAY_TEMPLATE_ID},
            WILDFIRE_DEVILS_NAME: {WILDFIRE_DEVILS_TEMPLATE_ID},
            BITTER_FEUD_NAME: {BITTER_FEUD_CHOOSE_TEMPLATE_ID, BITTER_FEUD_DOUBLE_TEMPLATE_ID},
            ENCHANTERS_BANE_NAME: {ENCHANTERS_BANE_TEMPLATE_ID},
            EVERLASTING_TORMENT_NAME: {EVERLASTING_TORMENT_WITHER_TEMPLATE_ID},
            FLAMEBLAST_DRAGON_NAME: {FLAMEBLAST_DRAGON_TEMPLATE_ID},
        }
        # Terra Ravager is already exact natively via fixed-typed-effect-source-attacks-trigger-v1.
        terra_rec = self.catalog.by_oracle_id(_TERRA_RAVAGER_ORACLE_ID)
        terra_ir = compile_oracle_card(
            terra_rec,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(terra_ir.status, "exact", msg=str(terra_ir.material_residuals))
        self.assertEqual(terra_ir.material_residuals, ())

        for name, oid in P2_B25_BURN_DMG_WIRED_ORACLE_IDS.items():
            record = self.catalog.by_oracle_id(oid)
            ir = compile_oracle_card(
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertEqual(ir.status, "exact", msg=f"{name}: {ir.material_residuals}")
            self.assertEqual(ir.material_residuals, (), msg=name)
            if name == THEATER_OF_HORRORS_NAME:
                # Preserves native exact lowerable linked-exile-play nodes.
                self.assertTrue(ir.faces[0].nodes[0].exact and ir.faces[0].nodes[0].lowerable)
                self.assertTrue(ir.faces[0].nodes[1].exact and ir.faces[0].nodes[1].lowerable)
            else:
                templates = {
                    node.template_id
                    for face in ir.faces
                    for node in face.nodes
                    if node.template_id in expected_templates[name]
                }
                self.assertEqual(templates, expected_templates[name], msg=name)
                for face in ir.faces:
                    self.assertTrue(face.exact, msg=name)
                    self.assertEqual(face.residuals, (), msg=name)
                    for node in face.nodes:
                        if node.template_id in expected_templates[name]:
                            self.assertFalse(node.lowerable, msg=f"{name}: {node.template_id}")
                            self.assertTrue(node.exact, msg=f"{name}: {node.template_id}")
                            self.assertEqual(
                                node.capability_dependencies,
                                (P2_B25_BURN_DMG_CAPABILITIES[name],),
                                msg=name,
                            )
            programs = generated_programs(
                self.catalog,
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertIsInstance(programs, list)
            for prog in programs:
                self.assertEqual(prog.oracle_id, oid)
                self.assertTrue(prog.key)

    def test_p2_wire_b25_burn_dmg_preserves_native_exact_nodes(self) -> None:
        theater_ir = compile_oracle_card(
            self.catalog.by_oracle_id(P2_B25_BURN_DMG_WIRED_ORACLE_IDS[THEATER_OF_HORRORS_NAME]),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(
            theater_ir.faces[0].nodes[2].template_id, "damage-opponent-or-planeswalker-v1"
        )
        torment_ir = compile_oracle_card(
            self.catalog.by_oracle_id(P2_B25_BURN_DMG_WIRED_ORACLE_IDS[EVERLASTING_TORMENT_NAME]),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(
            torment_ir.faces[0].nodes[0].template_id, "static-life-gain-prohibition-any-v1"
        )
        self.assertEqual(
            torment_ir.faces[0].nodes[1].template_id, "static-unpreventable-damage-global-v1"
        )
        dragon_ir = compile_oracle_card(
            self.catalog.by_oracle_id(P2_B25_BURN_DMG_WIRED_ORACLE_IDS[FLAMEBLAST_DRAGON_NAME]),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(dragon_ir.faces[0].nodes[0].template_id, "printed-keyword-list-v1")

    def test_p2_wire_b25_burn_dmg_fail_closed_none_registry(self) -> None:
        for name, oid in P2_B25_BURN_DMG_WIRED_ORACLE_IDS.items():
            cap_id = P2_B25_BURN_DMG_CAPABILITIES[name]
            record = self.catalog.by_oracle_id(oid)
            ir = compile_oracle_card(
                record,
                capability_registry=None,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir.status, "exact", msg=name)
            blockers = {
                b
                for face in ir.faces
                for res in face.residuals
                for b in res.blockers
            }
            self.assertTrue(
                f"capability:missing:{cap_id}" in blockers or f"capability:{cap_id}" in blockers,
                msg=f"{name}: {blockers}",
            )

    def test_p2_wire_b25_burn_dmg_fail_closed_missing_capability(self) -> None:
        from quorune.rules.linked_exile_play import LINKED_EXILE_PLAY_CAPABILITY

        for name, oid in P2_B25_BURN_DMG_WIRED_ORACLE_IDS.items():
            if name == THEATER_OF_HORRORS_NAME:
                raw = read_capability_registry_document(
                    Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"
                )
                removed = {LINKED_EXILE_PLAY_CAPABILITY}
                changed = True
                while changed:
                    changed = False
                    for entry in raw["capabilities"]:
                        if entry["id"] not in removed and removed.intersection(entry.get("dependencies", ())):
                            removed.add(entry["id"])
                            changed = True
                raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] not in removed]
                reg_missing = CapabilityRegistry(raw, _owns_document=True)
                reg_missing.mark_evidence_verified(load_default_capability_registry().evidence_fingerprint)
                cap_id = LINKED_EXILE_PLAY_CAPABILITY
            else:
                cap_id = P2_B25_BURN_DMG_CAPABILITIES[name]
                reg_missing = _registry_without_cap(cap_id)
            record = self.catalog.by_oracle_id(oid)
            ir = compile_oracle_card(
                record,
                capability_registry=reg_missing,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir.status, "exact", msg=name)
            blockers = {
                b
                for face in ir.faces
                for res in face.residuals
                for b in res.blockers
            }
            self.assertTrue(
                f"capability:missing:{cap_id}" in blockers or f"capability:{cap_id}" in blockers,
                msg=f"{name}: {blockers}",
            )


class TestP2WireB25BurnDmgRulings(unittest.TestCase):
    """Official Scryfall rulings behavioral verification for all 7 cards."""

    def test_p2_wire_b25_burn_dmg_terra_ravager_rulings(self) -> None:
        # Ruling 2013-10-17: count defending player's lands at resolution.
        creature = {"id": "tr1", "power": 0, "toughness": 4}
        perms = [
            {"id": "l1", "controller": "p2", "type_line": "Basic Land — Mountain", "zone": "battlefield"},
            {"id": "l2", "controller": "p2", "type_line": "Land", "zone": "battlefield"},
            {"id": "l3", "controller": "p2", "type_line": "Land", "zone": "battlefield", "phased_out": True},
            {"id": "l4", "controller": "p1", "type_line": "Land", "zone": "battlefield"},
        ]
        updated, result = resolve_terra_ravager_attack_trigger("tr1", creature, "p2", perms)
        self.assertEqual(result["x_value"], 2)
        self.assertEqual(updated["power"], 2)

    def test_p2_wire_b25_burn_dmg_theater_rulings(self) -> None:
        # Rulings 2019-01-25: normal timing, leaves exile once played, damage causes life loss,
        # opponent leaving after losing life keeps flag True.
        st = TheaterOfHorrorsState(source_ref="toh", controller="p1")
        lib = [
            {"id": "c_sorc", "type_line": "Sorcery"},
            {"id": "c_land", "type_line": "Land"},
        ]
        lib, st, _ = theater_upkeep_exile(st, lib)
        _, st, _ = theater_upkeep_exile(st, lib)
        ok, reason = can_play_from_theater(st, "c_sorc", current_turn_owner="p1")
        self.assertFalse(ok)
        self.assertEqual(reason, "no_opponent_lost_life_this_turn")

        st, ping = resolve_theater_activated_damage(
            st, target={"kind": "player", "id": "p2"}, opponents=("p2", "p3")
        )
        self.assertEqual(ping["damage_dealt"], 1)
        st = theater_record_player_left(st, "p2")
        self.assertTrue(st.opponent_lost_life_this_turn)

        # Sorcery timing respected.
        ok_inst, _ = can_play_from_theater(
            st, "c_sorc", current_turn_owner="p1", is_main_phase=False, stack_empty=False
        )
        self.assertFalse(ok_inst)
        # Land requires available land play.
        ok_land, _ = can_play_from_theater(
            st, "c_land", current_turn_owner="p1", land_plays_remaining=0
        )
        self.assertFalse(ok_land)
        # Casting removes from exile so it cannot be reused.
        st, played, _, _ = play_from_theater(st, "c_sorc", current_turn_owner="p1")
        self.assertTrue(played)
        ok_again, reason_again = can_play_from_theater(st, "c_sorc", current_turn_owner="p1")
        self.assertFalse(ok_again)
        self.assertEqual(reason_again, "not_in_exile")
        # End turn clears flag.
        st = theater_record_damage_to_player(st, player="p3", damage=2, opponents=("p3",))
        st = theater_end_turn(st, next_turn_owner="p3")
        self.assertFalse(st.opponent_lost_life_this_turn)

    def test_p2_wire_b25_burn_dmg_wildfire_devils_rulings(self) -> None:
        # Rulings 2019-08-23: no repick if empty, cast from exile ignoring sorcery timing,
        # X forced to 0, no alt cost, mandatory additional cost required.
        gys = {
            "p1": [{"id": "s1", "type_line": "Sorcery", "mana_cost": "{X}{R}"}],
            "p2": [],
        }
        _, res_empty = resolve_wildfire_devils_trigger(
            "wd", "p1", ("p2",), gys, rng=random.Random(0)
        )
        self.assertEqual(res_empty["status"], "no_eligible_card")
        self.assertFalse(res_empty["cast"])

        updated_gys, res_cast = resolve_wildfire_devils_trigger(
            "wd", "p1", ("p1",), gys, rng=random.Random(0), requested_x=5
        )
        self.assertEqual(res_cast["status"], "cast_copy")
        self.assertEqual(res_cast["cast_from_zone"], "exile")
        self.assertTrue(res_cast["ignores_sorcery_timing"])
        self.assertEqual(res_cast["x_value"], 0)
        self.assertEqual(updated_gys["p1"], [])

        _, res_alt = resolve_wildfire_devils_trigger(
            "wd", "p1", ("p1",), gys, chosen_alternative_cost="overload"
        )
        self.assertEqual(res_alt["status"], "illegal_alternative_cost")
        self.assertTrue(res_alt["copy_ceased_to_exist"])

        _, res_mand = resolve_wildfire_devils_trigger(
            "wd", "p1", ("p1",), gys, mandatory_additional_cost_paid=False
        )
        self.assertEqual(res_mand["status"], "unpaid_mandatory_additional_cost")
        self.assertTrue(res_mand["copy_ceased_to_exist"])

    def test_p2_wire_b25_burn_dmg_bitter_feud_rulings(self) -> None:
        # Rulings 2014-11-07: player-ordered replacement stacking, double Bitter Feud = 4x.
        feud1 = create_bitter_feud("bf1", "p1", "p2", seats=("p1", "p2", "p3"))
        feud2 = create_bitter_feud("bf2", "p1", "p2", seats=("p1", "p2", "p3"))
        self.assertTrue(bitter_feud_applies(feud1, source_controller="p1", target_player="p2"))
        self.assertFalse(bitter_feud_applies(feud1, source_controller="p1", target_player="p3"))
        mods = [{"kind": "prevent", "amount": 1}, {"kind": "double", "source_ref": "bf1"}]
        self.assertEqual(apply_damage_modifiers_in_order(3, mods, order=(0, 1)), 4)
        self.assertEqual(apply_damage_modifiers_in_order(3, mods, order=(1, 0)), 5)
        self.assertEqual(
            apply_damage_modifiers_in_order(
                3,
                [{"kind": "double", "source_ref": feud1.source_ref}, {"kind": "double", "source_ref": feud2.source_ref}],
            ),
            12,
        )

    def test_p2_wire_b25_burn_dmg_enchanters_bane_rulings(self) -> None:
        # Ruling 2018-07-13: must target self if no other legal enchantments exist.
        only_self = [{"id": "eb", "type_line": "Enchantment", "controller": "p1", "mana_value": 2}]
        self.assertTrue(must_target_self_enchanters_bane(only_self, "eb", caster_seat="p1"))
        self.assertEqual(len(legal_enchanters_bane_targets(only_self, caster_seat="p1")), 1)
        dmg = resolve_enchanters_bane_trigger("eb", only_self[0], controller_sacrifices=False)
        self.assertEqual(dmg["damage_dealt"], 2)
        self.assertEqual(dmg["damage_source_id"], "eb")
        sac = resolve_enchanters_bane_trigger("eb", only_self[0], controller_sacrifices=True)
        self.assertTrue(sac["sacrificed"])
        self.assertEqual(sac["damage_dealt"], 0)

    def test_p2_wire_b25_burn_dmg_everlasting_torment_rulings(self) -> None:
        # Rulings 2008-05-01: no life gain, set life total blocked up/allowed down,
        # life-gain costs unpayable, replacement does nothing, damage unpreventable + wither.
        self.assertEqual(apply_life_change_under_torment(10, 5), 10)
        self.assertEqual(apply_life_change_under_torment(10, -3), 7)
        self.assertEqual(set_life_total_under_torment(10, 20), 10)
        self.assertEqual(set_life_total_under_torment(20, 10), 10)
        ok, _ = can_pay_life_gain_cost(3)
        self.assertFalse(ok)
        self.assertEqual(
            apply_life_gain_replacement_under_torment(4)["life_gained"], 0
        )
        res = resolve_damage_under_torment(
            4, target_kind="creature", prevention_amount=4, is_protection_prevention=True
        )
        self.assertEqual(res["damage_dealt"], 4)
        self.assertEqual(res["prevented"], 0)
        self.assertEqual(res["minus_one_counters"], 4)

    def test_p2_wire_b25_burn_dmg_flameblast_dragon_rulings(self) -> None:
        # Ruling 2008-10-01: target chosen on trigger; X paid on resolution; no response window.
        trig = trigger_flameblast_dragon("fd", "p1", {"id": "p2", "kind": "player"})
        self.assertTrue(trig.target_chosen_at_trigger)
        res = resolve_flameblast_dragon_trigger(
            trig, pay_x=4, available_red=2, available_generic=3
        )
        self.assertEqual(res["status"], "resolved")
        self.assertEqual(res["damage_dealt"], 4)
        self.assertFalse(res["response_window_opened"])


if __name__ == "__main__":
    unittest.main()
