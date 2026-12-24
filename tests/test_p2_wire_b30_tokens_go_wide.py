from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""Compiler wiring and Scryfall rulings tests for ``quorune/compiler/p2_wire_b30_tokens_go_wide.py``."""

import json
from pathlib import Path
from typing import Any
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b30_tokens_go_wide to p2_wire_specs/sb_1.json.
DECREE_OF_JUSTICE_NAME = "Decree of Justice"
BLINKMOTH_URN_NAME = "Blinkmoth Urn"
FOLK_HERO_NAME = "Folk Hero"
GAHIJI_HONORED_ONE_NAME = "Gahiji, Honored One"
DRUID_OF_PURIFICATION_NAME = "Druid of Purification"
DRUIDIC_SATCHEL_NAME = "Druidic Satchel"
DECREE_OF_JUSTICE_ORACLE_ID = "67a98359-6f02-4556-ad47-c01b643686d6"
BLINKMOTH_URN_ORACLE_ID = "08497e8f-3521-48e4-a1e7-c192b485d891"
FOLK_HERO_ORACLE_ID = "c5126d6e-969c-4034-98e3-f8653163346f"
GAHIJI_HONORED_ONE_ORACLE_ID = "110d5d45-7174-4d1b-9e9c-e1ccd950ee3b"
DRUID_OF_PURIFICATION_ORACLE_ID = "5bb32efd-9e58-4021-bbda-4ffccfa1d601"
DRUIDIC_SATCHEL_ORACLE_ID = "75a4ddf5-1b3c-4dde-a6e4-4346e46cebf1"
P2_B30_TOKENS_GO_WIDE_ORACLE_IDS: dict[str, str] = {
    DECREE_OF_JUSTICE_NAME: DECREE_OF_JUSTICE_ORACLE_ID,
    BLINKMOTH_URN_NAME: BLINKMOTH_URN_ORACLE_ID,
    FOLK_HERO_NAME: FOLK_HERO_ORACLE_ID,
    GAHIJI_HONORED_ONE_NAME: GAHIJI_HONORED_ONE_ORACLE_ID,
    DRUID_OF_PURIFICATION_NAME: DRUID_OF_PURIFICATION_ORACLE_ID,
    DRUIDIC_SATCHEL_NAME: DRUIDIC_SATCHEL_ORACLE_ID,
}
DECREE_OF_JUSTICE_CAPABILITY = "trigger.cycle.optional_pay_x_create_soldier_tokens"
BLINKMOTH_URN_CAPABILITY = "trigger.step.first_main_untapped_artifact_count_colorless_mana"
FOLK_HERO_CAPABILITY = "static.background.owned_commanders_shared_creature_type_cast_draw_opt"
GAHIJI_HONORED_ONE_CAPABILITY = "trigger.attack.opponent_or_pw_power_pump"
DRUID_OF_PURIFICATION_CAPABILITY = "trigger.etb.apnap_optional_nontarget_artifact_enchantment_destroy"
DRUIDIC_SATCHEL_CAPABILITY = "activated.reveal_top.creature_token_land_battlefield_else_life"
P2_B30_TOKENS_GO_WIDE_CAPABILITIES: dict[str, str] = {
    DECREE_OF_JUSTICE_NAME: DECREE_OF_JUSTICE_CAPABILITY,
    BLINKMOTH_URN_NAME: BLINKMOTH_URN_CAPABILITY,
    FOLK_HERO_NAME: FOLK_HERO_CAPABILITY,
    GAHIJI_HONORED_ONE_NAME: GAHIJI_HONORED_ONE_CAPABILITY,
    DRUID_OF_PURIFICATION_NAME: DRUID_OF_PURIFICATION_CAPABILITY,
    DRUIDIC_SATCHEL_NAME: DRUIDIC_SATCHEL_CAPABILITY,
}
DECREE_CYCLING_TRIGGER_TEMPLATE_ID = "decree-of-justice-cycling-trigger-v1"
BLINKMOTH_URN_TEMPLATE_ID = "blinkmoth-urn-first-main-mana-v1"
FOLK_HERO_TEMPLATE_ID = "folk-hero-background-cast-draw-v1"
GAHIJI_TEMPLATE_ID = "gahiji-honored-one-attack-pump-v1"
DRUID_OF_PURIFICATION_TEMPLATE_ID = "druid-of-purification-etb-apnap-destroy-v1"
DRUIDIC_SATCHEL_TEMPLATE_ID = "druidic-satchel-reveal-top-v1"
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.p2_b30_tokens_go_wide import (
    cycle_decree_of_justice,
    decree_of_justice_cast_cost,
    eligible_folk_hero_commanders,
    gahiji_trigger_applies,
    is_legal_druid_of_purification_choice,
    resolve_blinkmoth_urn_trigger,
    resolve_decree_of_justice_cast,
    resolve_decree_of_justice_cycling_trigger,
    resolve_druid_of_purification,
    resolve_druidic_satchel,
    resolve_gahiji_attack_triggers,
    should_trigger_blinkmoth_urn,
    trigger_folk_hero_on_cast,
)
from common import resolve_pinned_card_db

_DB_PATH = resolve_pinned_card_db()
_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_PROFILES = ["traditional", "commander_duel", "commander_review"]
_ALL_CAPS = tuple(sorted(set(P2_B30_TOKENS_GO_WIDE_CAPABILITIES.values())))

_EXPECTED_TEMPLATES: dict[str, tuple[str, ...]] = {
    DECREE_OF_JUSTICE_NAME: (
        "create-fixed-creature-token-v2",
        "ordinary-cycling-activation-v1",
        DECREE_CYCLING_TRIGGER_TEMPLATE_ID,
    ),
    BLINKMOTH_URN_NAME: (BLINKMOTH_URN_TEMPLATE_ID,),
    FOLK_HERO_NAME: (FOLK_HERO_TEMPLATE_ID,),
    GAHIJI_HONORED_ONE_NAME: (GAHIJI_TEMPLATE_ID,),
    DRUID_OF_PURIFICATION_NAME: (DRUID_OF_PURIFICATION_TEMPLATE_ID,),
    DRUIDIC_SATCHEL_NAME: (DRUIDIC_SATCHEL_TEMPLATE_ID,),
}


def _cap_entry(cap_id: str, dependencies: list[str] | None = None) -> dict[str, Any]:
    return {
        "id": cap_id,
        "version": 1,
        "status": "trusted",
        "supported_profiles": list(_PROFILES),
        "official_rules": ["101.4", "505.1", "602.1", "603.2", "603.4", "702.29"],
        "dependencies": list(dependencies or []),
        "implementation_components": ["quorune.rules.p2_b30_tokens_go_wide"],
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
        "positive_tests": ["test_p2_wire_b30_tokens_go_wide_all_cards_compile_exact"],
        "negative_tests": ["test_p2_wire_b30_tokens_go_wide_fail_closed_missing_capability"],
        "interaction_tests": ["test_p2_wire_b30_tokens_go_wide_all_cards_compile_exact"],
        "multiplayer_tests": ["test_p2_wire_b30_tokens_go_wide_druid_of_purification_rulings"],
        "privacy_tests": ["test_p2_wire_b30_tokens_go_wide_druidic_satchel_rulings"],
        "replay_tests": ["test_p2_wire_b30_tokens_go_wide_all_cards_compile_exact"],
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


class TestP2WireB30TokensGoWideCompiler(unittest.TestCase):
    """Auto-discovery, exact IR lowering, and fail-closed gating for all 6 cards."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = CardDatabase(_DB_PATH)
        cls.reg_with_caps = _build_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.catalog.close()

    def test_p2_wire_b30_tokens_go_wide_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        sources = {h.source for h in handlers}
        self.assertIn("p2_wire_b30_tokens_go_wide", sources)
        registered_faces = {
            name
            for h in handlers
            if h.source == "p2_wire_b30_tokens_go_wide"
            for name in h.face_names
        }
        self.assertEqual(registered_faces, set(P2_B30_TOKENS_GO_WIDE_ORACLE_IDS.keys()))

    def test_p2_wire_b30_tokens_go_wide_all_cards_compile_exact(self) -> None:
        for name, oid in P2_B30_TOKENS_GO_WIDE_ORACLE_IDS.items():
            record = self.catalog.by_oracle_id(oid)
            ir = compile_oracle_card(
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertEqual(ir.status, "exact", msg=name)
            self.assertEqual(ir.material_residuals, (), msg=name)
            self.assertEqual(len(ir.faces), 1, msg=name)
            face = ir.faces[0]
            self.assertTrue(face.exact, msg=name)
            self.assertEqual(
                tuple(n.template_id for n in face.nodes),
                _EXPECTED_TEMPLATES[name],
                msg=name,
            )
            for node in face.nodes:
                self.assertTrue(node.exact, msg=f"{name}:{node.node_id}")
            if name == DECREE_OF_JUSTICE_NAME:
                self.assertTrue(face.nodes[0].lowerable)
                self.assertTrue(face.nodes[1].lowerable)
                self.assertFalse(face.nodes[2].lowerable)
            programs = generated_programs(
                self.catalog,
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertIsInstance(programs, list)
            for prog in programs:
                self.assertEqual(prog.oracle_id, oid)
                self.assertTrue(bool(prog.key))

    def test_p2_wire_b30_tokens_go_wide_fail_closed_none_registry(self) -> None:
        for name, oid in P2_B30_TOKENS_GO_WIDE_ORACLE_IDS.items():
            cap_id = P2_B30_TOKENS_GO_WIDE_CAPABILITIES[name]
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

    def test_p2_wire_b30_tokens_go_wide_fail_closed_missing_capability(self) -> None:
        for name, oid in P2_B30_TOKENS_GO_WIDE_ORACLE_IDS.items():
            cap_id = P2_B30_TOKENS_GO_WIDE_CAPABILITIES[name]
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


class TestP2WireB30TokensGoWideRulings(unittest.TestCase):
    """Official Scryfall rulings behavioral verification for all 6 cards."""

    def test_p2_wire_b30_tokens_go_wide_decree_of_justice_rulings(self) -> None:
        # Ruling 2018-03-16: {X}{X} pays twice X; X=3 costs {8}{W}{W}.
        cost = decree_of_justice_cast_cost(3)
        self.assertEqual(cost, {"x": 3, "generic": 8, "W": 2, "total_mana_value": 10})
        cast_res = resolve_decree_of_justice_cast("decree-1", "p1", 3)
        self.assertEqual(cast_res["quantity"], 3)
        self.assertEqual(cast_res["tokens"][0]["name"], "Angel")

        # Rulings 2022-12-08: cycling goes on stack first, trigger on top and resolves first,
        # and draw is independent of trigger resolution.
        cycled = cycle_decree_of_justice("decree-1", "p1")
        self.assertEqual(
            cycled["stack_bottom_to_top"],
            ("decree-1:cycling_draw", "decree-1:cycling_trigger"),
        )
        self.assertEqual(
            cycled["resolution_order"],
            ("decree-1:cycling_trigger", "decree-1:cycling_draw"),
        )
        self.assertTrue(cycled["draw_independent_of_trigger"])

        skipped = resolve_decree_of_justice_cycling_trigger("decree-1", "p1", pay_x=None)
        self.assertFalse(skipped["paid"])
        self.assertEqual(skipped["quantity"], 0)

        paid = resolve_decree_of_justice_cycling_trigger(
            "decree-1", "p1", pay_x=4, available_generic_mana=5
        )
        self.assertTrue(paid["paid"])
        self.assertEqual(paid["quantity"], 4)
        self.assertEqual(paid["tokens"][0]["name"], "Soldier")

    def test_p2_wire_b30_tokens_go_wide_blinkmoth_urn_rulings(self) -> None:
        # Rulings 2004-10-04 / 2004-12-01: only precombat (first) main phase counts;
        # intervening-if checks untapped status on both trigger and resolution.
        self.assertTrue(
            should_trigger_blinkmoth_urn("precombat_main", is_first_main_phase=True, is_untapped=True)
        )
        self.assertFalse(
            should_trigger_blinkmoth_urn("postcombat_main", is_first_main_phase=False, is_untapped=True)
        )
        self.assertFalse(
            should_trigger_blinkmoth_urn("precombat_main", is_first_main_phase=True, is_untapped=False)
        )

        perms = (
            {"zone": "battlefield", "controller": "p1", "is_artifact": True},
            {"zone": "battlefield", "controller": "p1", "is_artifact": True},
            {"zone": "battlefield", "controller": "p2", "is_artifact": True},
            {"zone": "graveyard", "controller": "p1", "is_artifact": True},
        )
        ok = resolve_blinkmoth_urn_trigger("urn-1", "p1", perms, urn_is_untapped=True)
        self.assertEqual(ok["colorless_mana"], 2)
        self.assertFalse(ok["fizzled_intervening_if"])

        fizzled = resolve_blinkmoth_urn_trigger("urn-1", "p1", perms, urn_is_untapped=False)
        self.assertEqual(fizzled["colorless_mana"], 0)
        self.assertTrue(fizzled["fizzled_intervening_if"])

    def test_p2_wire_b30_tokens_go_wide_folk_hero_rulings(self) -> None:
        # Rulings 2022-06-10: each owned commander creature gets the ability;
        # non-creature Background does not qualify unless animated into a creature.
        perms = (
            {
                "object_id": "cmd-1",
                "owner": "p1",
                "controller": "p1",
                "is_commander": True,
                "is_creature": True,
                "subtypes": ("Human", "Knight"),
            },
            {
                "object_id": "cmd-2",
                "owner": "p1",
                "controller": "p1",
                "is_commander": True,
                "is_creature": True,
                "subtypes": ("Human", "Wizard"),
            },
            {
                "object_id": "bg-1",
                "owner": "p1",
                "controller": "p1",
                "is_commander": True,
                "is_creature": False,
                "subtypes": ("Background",),
            },
        )
        eligible = eligible_folk_hero_commanders(perms, "p1")
        self.assertEqual(tuple(p["object_id"] for p in eligible), ("cmd-1", "cmd-2"))

        first = trigger_folk_hero_on_cast(
            folk_hero_controller="p1",
            caster_seat="p1",
            spell_subtypes=("Human",),
            permanents=perms,
        )
        self.assertEqual(first["draw_count"], 2)
        self.assertEqual(first["triggered_commanders"], ("cmd-1", "cmd-2"))

        second = trigger_folk_hero_on_cast(
            folk_hero_controller="p1",
            caster_seat="p1",
            spell_subtypes=("Human",),
            permanents=perms,
            triggered_source_ids_this_turn=first["updated_triggered_ids"],
        )
        self.assertEqual(second["draw_count"], 0)

    def test_p2_wire_b30_tokens_go_wide_gahiji_attack_triggers(self) -> None:
        self.assertTrue(gahiji_trigger_applies("p1", defender_seat="p2"))
        self.assertFalse(gahiji_trigger_applies("p1", defender_seat="p1"))
        self.assertTrue(gahiji_trigger_applies("p1", defender_planeswalker_controller="p3"))
        self.assertFalse(gahiji_trigger_applies("p1", defender_planeswalker_controller="p1"))

        res = resolve_gahiji_attack_triggers(
            "gahiji-1",
            "p1",
            (
                {"attacker_id": "a1", "defender_seat": "p2"},
                {"attacker_id": "a2", "defender_seat": "p1"},
                {"attacker_id": "a3", "defender_planeswalker_controller": "p3"},
            ),
        )
        self.assertEqual(res["power_buffs"], {"a1": (2, 0), "a3": (2, 0)})

    def test_p2_wire_b30_tokens_go_wide_druid_of_purification_rulings(self) -> None:
        # Ruling 2021-07-23: sequential visible choices in turn order; may choose
        # already-chosen permanent; simultaneous destruction. Non-targeting (shroud ok).
        perms = (
            {"object_id": "own-art", "controller": "p1", "is_artifact": True},
            {"object_id": "p2-art", "controller": "p2", "is_artifact": True, "shroud": True},
            {"object_id": "p3-enc", "controller": "p3", "is_enchantment": True},
        )
        self.assertFalse(is_legal_druid_of_purification_choice(perms[0], "p1"))
        self.assertTrue(is_legal_druid_of_purification_choice(perms[1], "p1"))
        res = resolve_druid_of_purification(
            "druid-1",
            "p1",
            ("p1", "p2", "p3"),
            perms,
            {"p1": "p2-art", "p2": "p2-art", "p3": "p3-enc"},
        )
        self.assertEqual(res["choice_order"], ("p1", "p2", "p3"))
        self.assertEqual(res["unique_destroy_ids"], ("p2-art", "p3-enc"))
        self.assertTrue(res["destroy_simultaneously"])

    def test_p2_wire_b30_tokens_go_wide_druidic_satchel_rulings(self) -> None:
        # Rulings 2011-09-22: nonland stays on top; creature+land (Dryad Arbor)
        # creates Saproling AND puts land onto battlefield with 0 life gain.
        creature = {"object_id": "c1", "is_creature": True, "is_land": False}
        dryad_arbor = {"object_id": "da1", "is_creature": True, "is_land": True}
        spell = {"object_id": "s1", "is_creature": False, "is_land": False}

        r_creature = resolve_druidic_satchel("satchel-1", "p1", (creature,))
        self.assertEqual(len(r_creature["tokens_created"]), 1)
        self.assertIsNone(r_creature["put_onto_battlefield"])
        self.assertEqual(r_creature["life_gained"], 0)
        self.assertEqual(r_creature["remaining_library"], (creature,))

        r_arbor = resolve_druidic_satchel("satchel-1", "p1", (dryad_arbor,))
        self.assertEqual(len(r_arbor["tokens_created"]), 1)
        self.assertEqual(r_arbor["put_onto_battlefield"], dryad_arbor)
        self.assertEqual(r_arbor["life_gained"], 0)
        self.assertEqual(r_arbor["remaining_library"], ())

        r_spell = resolve_druidic_satchel("satchel-1", "p1", (spell,))
        self.assertEqual(r_spell["tokens_created"], ())
        self.assertIsNone(r_spell["put_onto_battlefield"])
        self.assertEqual(r_spell["life_gained"], 2)
        self.assertEqual(r_spell["remaining_library"], (spell,))


if __name__ == "__main__":
    unittest.main()
