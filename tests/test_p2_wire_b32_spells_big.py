"""Compiler wiring and Scryfall rulings tests for ``quorune/compiler/p2_wire_b32_spells_big.py``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import random
from typing import Any
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b32_spells_big to p2_wire_specs/sb_1.json.
CLAN_DEFIANCE_NAME = "Clan Defiance"
CLEANSING_BEAM_NAME = "Cleansing Beam"
CLOUDS_LIMIT_BREAK_NAME = "Cloud's Limit Break"
COLLECTIVE_VOYAGE_NAME = "Collective Voyage"
COMMANDERS_INSIGHT_NAME = "Commander's Insight"
DIVINE_RECKONING_NAME = "Divine Reckoning"
HEAVEN_NAME = "Heaven"
EARTH_NAME = "Earth"
HEAVEN_EARTH_NAME = "Heaven // Earth"
CLAN_DEFIANCE_CAPABILITY = "spell.modal.clan_defiance_shared_x_damage"
CLEANSING_BEAM_CAPABILITY = "spell.radiance.cleansing_beam_two_damage"
CLOUDS_LIMIT_BREAK_CAPABILITY = "spell.tiered.clouds_limit_break_destroy_tapped"
COLLECTIVE_VOYAGE_CAPABILITY = "spell.join_forces.collective_voyage_basic_ramp"
COMMANDERS_INSIGHT_CAPABILITY = "spell.draw.commanders_insight_x_plus_casts"
DIVINE_RECKONING_CAPABILITY = "spell.wipe.divine_reckoning_apnap_keep_one"
HEAVEN_EARTH_CAPABILITY = "spell.aftermath.heaven_earth_split_x_damage"
P2_B32_SPELLS_BIG_CAPABILITIES: dict[str, str] = {
    CLAN_DEFIANCE_NAME: CLAN_DEFIANCE_CAPABILITY,
    CLEANSING_BEAM_NAME: CLEANSING_BEAM_CAPABILITY,
    CLOUDS_LIMIT_BREAK_NAME: CLOUDS_LIMIT_BREAK_CAPABILITY,
    COLLECTIVE_VOYAGE_NAME: COLLECTIVE_VOYAGE_CAPABILITY,
    COMMANDERS_INSIGHT_NAME: COMMANDERS_INSIGHT_CAPABILITY,
    DIVINE_RECKONING_NAME: DIVINE_RECKONING_CAPABILITY,
    HEAVEN_EARTH_NAME: HEAVEN_EARTH_CAPABILITY,
}
P2_B32_SPELLS_BIG_ORACLE_IDS: dict[str, str] = {
    CLAN_DEFIANCE_NAME: "abcf5e77-88fc-4b76-a1e8-907a5b27d612",
    CLEANSING_BEAM_NAME: "5c208258-f987-4d41-8eee-62e188d47ffb",
    CLOUDS_LIMIT_BREAK_NAME: "93df61b5-6abe-4603-9a6e-cba90a834173",
    COLLECTIVE_VOYAGE_NAME: "00f82f84-81a5-45e5-9c35-9d627a180950",
    COMMANDERS_INSIGHT_NAME: "54d7d7f8-22cd-4859-b203-924d248b422b",
    DIVINE_RECKONING_NAME: "15d8b339-7520-43c9-b2dc-4a936357042b",
    HEAVEN_EARTH_NAME: "03d3fee8-f7de-4152-8c18-6d279cc6c125",
}
CLAN_DEFIANCE_HEADER_TEMPLATE_ID = "clan-defiance-modal-header-v1"
CLAN_DEFIANCE_MODE_FLYING_TEMPLATE_ID = "clan-defiance-mode-flying-v1"
CLAN_DEFIANCE_MODE_NONFLYING_TEMPLATE_ID = "clan-defiance-mode-nonflying-v1"
CLAN_DEFIANCE_MODE_PLAYER_PW_TEMPLATE_ID = "clan-defiance-mode-player-pw-v1"
CLEANSING_BEAM_TEMPLATE_ID = "cleansing-beam-radiance-damage-v1"
CLOUDS_LIMIT_BREAK_TIERED_TEMPLATE_ID = "clouds-limit-break-tiered-keyword-v1"
CLOUDS_LIMIT_BREAK_CROSS_SLASH_TEMPLATE_ID = "clouds-limit-break-cross-slash-v1"
CLOUDS_LIMIT_BREAK_BLADE_BEAM_TEMPLATE_ID = "clouds-limit-break-blade-beam-v1"
CLOUDS_LIMIT_BREAK_OMNISLASH_TEMPLATE_ID = "clouds-limit-break-omnislash-v1"
COLLECTIVE_VOYAGE_TEMPLATE_ID = "collective-voyage-join-forces-ramp-v1"
COMMANDERS_INSIGHT_TEMPLATE_ID = "commanders-insight-x-plus-casts-draw-v1"
DIVINE_RECKONING_TEMPLATE_ID = "divine-reckoning-apnap-keep-one-wipe-v1"
HEAVEN_TEMPLATE_ID = "heaven-split-flying-x-damage-v1"
EARTH_TEMPLATE_ID = "earth-aftermath-nonflying-x-damage-v1"
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.p2_b32_spells_big import (
    CLAN_DEFIANCE_MODES,
    CLOUDS_LIMIT_BREAK_MANA_VALUE,
    DIVINE_RECKONING_FLASHBACK_COST,
    DIVINE_RECKONING_MANA_VALUE,
    can_cast_heaven_earth_face,
    clouds_limit_break_total_cost,
    divine_reckoning_cast_info,
    heaven_earth_characteristics,
    resolve_clan_defiance,
    resolve_cleansing_beam,
    resolve_clouds_limit_break,
    resolve_collective_voyage,
    resolve_commanders_insight,
    resolve_divine_reckoning,
    resolve_heaven_earth,
)
from common import resolve_pinned_card_db

_DB_PATH = resolve_pinned_card_db()
_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_PROFILES = ["traditional", "commander_duel", "commander_review"]
_ALL_CAPS = tuple(sorted(set(P2_B32_SPELLS_BIG_CAPABILITIES.values())))
_CAP_DEPS: dict[str, list[str]] = {
    CLOUDS_LIMIT_BREAK_CAPABILITY: ["casting.additional_cost.tiered_fixed_modes"],
    HEAVEN_EARTH_CAPABILITY: ["casting.aftermath.selected_half"],
}


def _cap_entry(cap_id: str) -> dict[str, Any]:
    return {
        "id": cap_id,
        "version": 1,
        "status": "trusted",
        "supported_profiles": list(_PROFILES),
        "official_rules": ["101.4", "107.3", "608.2b", "700.2", "702.34a", "702.127a", "702.183a"],
        "dependencies": list(_CAP_DEPS.get(cap_id, [])),
        "implementation_components": ["quorune.rules.p2_b32_spells_big"],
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
        "positive_tests": ["test_p2_wire_b32_spells_big_all_cards_compile_exact"],
        "negative_tests": ["test_p2_wire_b32_spells_big_fail_closed_missing_capability"],
        "interaction_tests": ["test_p2_wire_b32_spells_big_preserved_exact_nodes"],
        "multiplayer_tests": ["test_p2_wire_b32_spells_big_collective_voyage_and_divine_reckoning_rulings"],
        "privacy_tests": ["test_p2_wire_b32_spells_big_all_cards_compile_exact"],
        "replay_tests": ["test_p2_wire_b32_spells_big_heaven_earth_aftermath_rulings"],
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


class TestP2WireB32SpellsBigCompiler(unittest.TestCase):
    """Compiler discovery, exact compilation, program generation, and fail-closed tests."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = CardDatabase(_DB_PATH)
        cls.reg_with_caps = _build_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.catalog.close()

    def test_p2_wire_b32_spells_big_handlers_autodiscovered(self) -> None:
        handlers = discover_p2_face_handlers()
        wired_faces: set[str] = set()
        for handler in handlers:
            if handler.source == "p2_wire_b32_spells_big":
                wired_faces.update(handler.face_names)
        expected_faces = {
            CLAN_DEFIANCE_NAME,
            CLEANSING_BEAM_NAME,
            CLOUDS_LIMIT_BREAK_NAME,
            COLLECTIVE_VOYAGE_NAME,
            COMMANDERS_INSIGHT_NAME,
            DIVINE_RECKONING_NAME,
            HEAVEN_NAME,
            EARTH_NAME,
        }
        self.assertEqual(wired_faces, expected_faces)

    def test_p2_wire_b32_spells_big_all_cards_compile_exact(self) -> None:
        expected_templates = {
            CLAN_DEFIANCE_NAME: {
                CLAN_DEFIANCE_HEADER_TEMPLATE_ID,
                CLAN_DEFIANCE_MODE_FLYING_TEMPLATE_ID,
                CLAN_DEFIANCE_MODE_NONFLYING_TEMPLATE_ID,
                CLAN_DEFIANCE_MODE_PLAYER_PW_TEMPLATE_ID,
            },
            CLEANSING_BEAM_NAME: {CLEANSING_BEAM_TEMPLATE_ID},
            CLOUDS_LIMIT_BREAK_NAME: {
                CLOUDS_LIMIT_BREAK_TIERED_TEMPLATE_ID,
                CLOUDS_LIMIT_BREAK_CROSS_SLASH_TEMPLATE_ID,
                CLOUDS_LIMIT_BREAK_BLADE_BEAM_TEMPLATE_ID,
                CLOUDS_LIMIT_BREAK_OMNISLASH_TEMPLATE_ID,
            },
            COLLECTIVE_VOYAGE_NAME: {COLLECTIVE_VOYAGE_TEMPLATE_ID},
            COMMANDERS_INSIGHT_NAME: {COMMANDERS_INSIGHT_TEMPLATE_ID},
            DIVINE_RECKONING_NAME: {DIVINE_RECKONING_TEMPLATE_ID},
            HEAVEN_EARTH_NAME: {HEAVEN_TEMPLATE_ID, EARTH_TEMPLATE_ID},
        }
        for name, oid in P2_B32_SPELLS_BIG_ORACLE_IDS.items():
            record = self.catalog.by_oracle_id(oid)
            ir = compile_oracle_card(
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertEqual(ir.status, "exact", msg=f"{name}: {ir.material_residuals}")
            self.assertEqual(ir.material_residuals, (), msg=name)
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
                            (P2_B32_SPELLS_BIG_CAPABILITIES[name],),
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
                self.assertIsInstance(prog.key, str)
                self.assertIsInstance(prog.label, str)
                self.assertIsInstance(prog.active_zone, str)
                self.assertIsInstance(prog.event, str)

    def test_p2_wire_b32_spells_big_preserved_exact_nodes(self) -> None:
        dr_record = self.catalog.by_oracle_id(P2_B32_SPELLS_BIG_ORACLE_IDS[DIVINE_RECKONING_NAME])
        dr_ir = compile_oracle_card(
            dr_record,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        dr_fb = dr_ir.faces[0].nodes[1]
        self.assertEqual(dr_fb.template_id, "ordinary-fixed-mana-flashback-v1")
        self.assertTrue(dr_fb.exact)
        self.assertTrue(dr_fb.lowerable)

        he_record = self.catalog.by_oracle_id(P2_B32_SPELLS_BIG_ORACLE_IDS[HEAVEN_EARTH_NAME])
        he_ir = compile_oracle_card(
            he_record,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        earth_aftermath = he_ir.faces[1].nodes[0]
        self.assertEqual(earth_aftermath.template_id, "fixed-public-cast-lifecycle-v1")
        self.assertTrue(earth_aftermath.exact)
        self.assertTrue(earth_aftermath.lowerable)

    def test_p2_wire_b32_spells_big_fail_closed_none_registry(self) -> None:
        for name, oid in P2_B32_SPELLS_BIG_ORACLE_IDS.items():
            cap_id = P2_B32_SPELLS_BIG_CAPABILITIES[name]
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

    def test_p2_wire_b32_spells_big_fail_closed_missing_capability(self) -> None:
        for name, oid in P2_B32_SPELLS_BIG_ORACLE_IDS.items():
            cap_id = P2_B32_SPELLS_BIG_CAPABILITIES[name]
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


class TestP2WireB32SpellsBigRulings(unittest.TestCase):
    """Official Scryfall rulings behavioral verification for all 7 cards."""

    def test_p2_wire_b32_spells_big_clan_defiance_and_cleansing_beam_rulings(self) -> None:
        candidates = {
            "flyer": {"is_creature": True, "has_flying": True},
            "ground": {"is_creature": True, "has_flying": False},
            "p2": {"is_player": True},
            "pw": {"is_planeswalker": True},
        }
        cd = resolve_clan_defiance(
            "cd-1",
            x_value=4,
            chosen_modes=CLAN_DEFIANCE_MODES,
            targets_by_mode={
                "creature_with_flying": "flyer",
                "creature_without_flying": "ground",
                "player_or_planeswalker": "p2",
            },
            candidates=candidates,
        )
        self.assertEqual(cd["damage_dealt"], {"flyer": 4, "ground": 4, "p2": 4})
        partial = resolve_clan_defiance(
            "cd-2",
            x_value=3,
            chosen_modes=("creature_with_flying", "player_or_planeswalker"),
            targets_by_mode={"creature_with_flying": "flyer", "player_or_planeswalker": "pw"},
            candidates=candidates,
            legal_target_ids=("pw",),
        )
        self.assertEqual((partial["status"], partial["damage_dealt"]), ("resolved", {"pw": 3}))

        creatures = {
            "gw": {"colors": ("G", "W"), "controller": "p1"},
            "g": {"colors": ("G",), "controller": "p2"},
            "rw": {"colors": ("R", "W"), "controller": "p1"},
            "cl1": {"colors": (), "controller": "p1"},
            "cl2": {"colors": (), "controller": "p2"},
        }
        self.assertEqual(resolve_cleansing_beam("cb-1", "gw", creatures)["damage_dealt"], {"gw": 2, "g": 2, "rw": 2})
        self.assertEqual(resolve_cleansing_beam("cb-2", "cl1", creatures)["damage_dealt"], {"cl1": 2})
        self.assertEqual(
            resolve_cleansing_beam("cb-3", "gw", creatures, legal_target_ids=("g",))["status"],
            "fizzled_target_illegal",
        )

    def test_p2_wire_b32_spells_big_clouds_limit_break_rulings(self) -> None:
        free_omni = clouds_limit_break_total_cost("omnislash", without_paying_mana_cost=True)
        self.assertEqual(free_omni["mana_value"], CLOUDS_LIMIT_BREAK_MANA_VALUE)
        self.assertEqual((free_omni["total_generic"], free_omni["total_white"]), (3, 1))
        board = {
            "a": {"tapped": True, "controller": "p2"},
            "b": {"tapped": True, "controller": "p2"},
            "c": {"tapped": True, "controller": "p3", "indestructible": True},
        }
        bb = resolve_clouds_limit_break("clb-1", mode="blade_beam", creatures=board, targets=("a", "c"))
        self.assertEqual(bb["destroyed_ids"], ("a",))
        self.assertEqual(bb["indestructible_survived_ids"], ("c",))
        with self.assertRaises(ValueError):
            resolve_clouds_limit_break("clb-bad", mode="blade_beam", creatures=board, targets=("a", "b"))

    def test_p2_wire_b32_spells_big_collective_voyage_and_divine_reckoning_rulings(self) -> None:
        libs = {
            "p1": [{"id": "f1", "is_basic_land": True}],
            "p2": [{"id": "p2a", "is_basic_land": True}],
        }
        cv = resolve_collective_voyage(
            "cv-1",
            ("p1", "p2"),
            "p2",
            {"p2": 1, "p1": 0},
            libs,
            {"p1": ("f1",), "p2": ()},
            rng=random.Random(7),
        )
        self.assertEqual(cv["payment_order"], ("p2", "p1"))
        self.assertEqual(cv["shuffled_seats"], ("p2", "p1"))
        self.assertTrue(all(c["tapped"] for c in cv["entered_tapped"]["p1"]))

        ci = resolve_commanders_insight(
            "ci-1",
            "p2",
            x_value=2,
            commander_casts_by_player={"p1": 4, "p2": 1},
            libraries={"p2": [{"id": f"c{i}"} for i in range(5)]},
        )
        self.assertEqual(ci["draw_requested"], 3)

        fb = divine_reckoning_cast_info(from_zone="graveyard", via_flashback=True)
        self.assertEqual(fb["mana_value"], DIVINE_RECKONING_MANA_VALUE)
        self.assertEqual(fb["cost_paid"], DIVINE_RECKONING_FLASHBACK_COST)
        self.assertEqual(fb["destination_on_leave_stack"], "exile")

        dr = resolve_divine_reckoning(
            "dr-1",
            ("p1", "p2"),
            "p2",
            {"a1": {"controller": "p1"}, "b1": {"controller": "p2"}, "b2": {"controller": "p2"}},
            {"p2": "b1", "p1": "a1"},
        )
        self.assertEqual(dr["choice_order"], ("p2", "p1"))
        self.assertEqual(dr["destroyed_ids"], ("b2",))

    def test_p2_wire_b32_spells_big_heaven_earth_aftermath_rulings(self) -> None:
        self.assertEqual(heaven_earth_characteristics(zone="graveyard")["mana_value"], 3)
        self.assertEqual(
            heaven_earth_characteristics(zone="stack", active_face="Heaven", x_value=3)["mana_value"],
            4,
        )
        self.assertEqual(
            heaven_earth_characteristics(zone="stack", active_face="Earth", x_value=3)["mana_value"],
            5,
        )
        self.assertEqual(
            can_cast_heaven_earth_face("Earth", from_zone="hand"),
            (False, "aftermath_only_from_graveyard"),
        )
        board = {"bird": {"has_flying": True}, "bear": {"has_flying": False}}
        h = resolve_heaven_earth("he-1", face="Heaven", x_value=2, creatures=board, from_zone="hand")
        self.assertEqual((h["damage_dealt"], h["destination_on_leave_stack"]), ({"bird": 2}, "graveyard"))
        e = resolve_heaven_earth("he-2", face="Earth", x_value=4, creatures=board, from_zone="graveyard")
        self.assertEqual((e["damage_dealt"], e["destination_on_leave_stack"]), ({"bear": 4}, "exile"))


if __name__ == "__main__":
    unittest.main()
