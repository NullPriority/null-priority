from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""Compiler wiring and Scryfall rulings tests for ``quorune/compiler/p2_wire_b31_chaos_wheel.py``."""

import json
from pathlib import Path
from typing import Any
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b31_chaos_wheel to p2_wire_specs/sb_1.json.
BOOMPILE_NAME = "Boompile"
DANCE_WITH_CALAMITY_NAME = "Dance with Calamity"
EXTRACT_BRAIN_NAME = "Extract Brain"
FIGHT_RIGGING_NAME = "Fight Rigging"
FURIOUS_RISE_NAME = "Furious Rise"
GOGO_MYSTERIOUS_MIME_NAME = "Gogo, Mysterious Mime"
P2_WIRE_B31_CHAOS_WHEEL_ORACLE_IDS: dict[str, str] = {
    BOOMPILE_NAME: "85b8902f-2515-4ded-b28a-a83334f089f1",
    DANCE_WITH_CALAMITY_NAME: "615b4189-e800-408b-99e0-71ae7089b937",
    EXTRACT_BRAIN_NAME: "bb0eb9c2-c26d-452d-9e02-fc0bec2655c4",
    FIGHT_RIGGING_NAME: "117d89b2-b4c0-4421-a631-37810c0e0969",
    FURIOUS_RISE_NAME: "52b3a979-3b93-4441-9237-0c8a754e5523",
    GOGO_MYSTERIOUS_MIME_NAME: "6fdcb563-9279-4365-8a78-26e75fbfd917",
}
BOOMPILE_CAPABILITY = "activation.coin_flip.destroy_all_nonland_permanents"
DANCE_WITH_CALAMITY_CAPABILITY = "spell.library.shuffle_exile_push_luck_free_cast_batch"
EXTRACT_BRAIN_CAPABILITY = "spell.hand.opponent_choose_x_look_free_cast_one"
FIGHT_RIGGING_CAPABILITY = "trigger.combat.counter_power_threshold_linked_hideaway_play"
FURIOUS_RISE_CAPABILITY = "trigger.end_step.intervening_if_power_exile_until_next"
GOGO_MYSTERIOUS_MIME_CAPABILITY = "trigger.combat.temporary_self_copy_name_exception_pump_haste_attack"
P2_WIRE_B31_CHAOS_WHEEL_CAPABILITIES: dict[str, str] = {
    BOOMPILE_NAME: BOOMPILE_CAPABILITY,
    DANCE_WITH_CALAMITY_NAME: DANCE_WITH_CALAMITY_CAPABILITY,
    EXTRACT_BRAIN_NAME: EXTRACT_BRAIN_CAPABILITY,
    FIGHT_RIGGING_NAME: FIGHT_RIGGING_CAPABILITY,
    FURIOUS_RISE_NAME: FURIOUS_RISE_CAPABILITY,
    GOGO_MYSTERIOUS_MIME_NAME: GOGO_MYSTERIOUS_MIME_CAPABILITY,
}
BOOMPILE_TEMPLATE_ID = "boompile-coin-flip-destroy-nonland-v1"
DANCE_WITH_CALAMITY_TEMPLATE_ID = "dance-with-calamity-push-luck-free-cast-v1"
EXTRACT_BRAIN_TEMPLATE_ID = "extract-brain-opponent-choose-x-cast-v1"
FIGHT_RIGGING_COMBAT_TEMPLATE_ID = "fight-rigging-combat-counter-hideaway-play-v1"
FURIOUS_RISE_TEMPLATE_ID = "furious-rise-end-step-power4-impulse-v1"
GOGO_MYSTERIOUS_MIME_TEMPLATE_ID = "gogo-mysterious-mime-combat-copy-pump-haste-v1"
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.p2_b31_chaos_wheel import (
    FuriousRiseState,
    GOGO_NAME,
    can_play_furious_rise_card,
    cast_from_dance_pool,
    cleanup_gogo_eot,
    extract_brain_view,
    fight_rigging_exiled_view,
    grant_fight_rigging_controller_view,
    play_furious_rise_card,
    resolve_boompile,
    resolve_dance_with_calamity,
    resolve_extract_brain,
    resolve_fight_rigging_combat_trigger,
    resolve_fight_rigging_hideaway_etb,
    resolve_furious_rise_trigger,
    resolve_gogo_combat_trigger,
    should_trigger_furious_rise,
)
from common import resolve_pinned_card_db

_DB_PATH = resolve_pinned_card_db()
_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_PROFILES = ["traditional", "commander_duel", "commander_review"]
_ALL_CAPS = tuple(sorted(set(P2_WIRE_B31_CHAOS_WHEEL_CAPABILITIES.values())))
_CAP_DEPS: dict[str, list[str]] = {
    BOOMPILE_CAPABILITY: [],
    DANCE_WITH_CALAMITY_CAPABILITY: [],
    EXTRACT_BRAIN_CAPABILITY: [],
    FIGHT_RIGGING_CAPABILITY: ["trigger.placement.apnap", "zone.exile.linked_hideaway_play"],
    FURIOUS_RISE_CAPABILITY: ["trigger.placement.apnap"],
    GOGO_MYSTERIOUS_MIME_CAPABILITY: [
        "continuous.resolution.temporary_self_copy",
        "trigger.placement.apnap",
    ],
}


def _cap_entry(cap_id: str) -> dict[str, Any]:
    return {
        "id": cap_id,
        "version": 1,
        "status": "trusted",
        "supported_profiles": list(_PROFILES),
        "official_rules": ["603.2", "608.2", "705.1", "707.2"],
        "dependencies": list(_CAP_DEPS.get(cap_id, [])),
        "implementation_components": [
            "quorune.rules.p2_b31_chaos_wheel",
            "quorune.compiler.p2_wire_b31_chaos_wheel",
        ],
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
        "positive_tests": [
            "test_p2_wire_b31_chaos_wheel_all_cards_compile_exact"
        ],
        "negative_tests": [
            "test_p2_wire_b31_chaos_wheel_fail_closed_missing_capability"
        ],
        "interaction_tests": [
            "test_p2_wire_b31_chaos_wheel_all_cards_compile_exact"
        ],
        "multiplayer_tests": [
            "test_p2_wire_b31_chaos_wheel_boompile_rulings"
        ],
        "privacy_tests": [
            "test_p2_wire_b31_chaos_wheel_extract_brain_and_fight_rigging_privacy"
        ],
        "replay_tests": [
            "test_p2_wire_b31_chaos_wheel_all_cards_compile_exact"
        ],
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


class TestP2WireB31ChaosWheelCompiler(unittest.TestCase):
    """Compiler discovery, exact compilation, program generation, and fail-closed tests."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = CardDatabase(_DB_PATH)
        cls.reg_with_caps = _build_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.catalog.close()

    def test_p2_wire_b31_chaos_wheel_handlers_autodiscovered(self) -> None:
        handlers = discover_p2_face_handlers()
        wired_faces: set[str] = set()
        for handler in handlers:
            if handler.source == "p2_wire_b31_chaos_wheel":
                wired_faces.update(handler.face_names)
        self.assertEqual(wired_faces, set(P2_WIRE_B31_CHAOS_WHEEL_ORACLE_IDS.keys()))

    def test_p2_wire_b31_chaos_wheel_all_cards_compile_exact(self) -> None:
        expected_templates = {
            BOOMPILE_NAME: {BOOMPILE_TEMPLATE_ID},
            DANCE_WITH_CALAMITY_NAME: {DANCE_WITH_CALAMITY_TEMPLATE_ID},
            EXTRACT_BRAIN_NAME: {EXTRACT_BRAIN_TEMPLATE_ID},
            FIGHT_RIGGING_NAME: {FIGHT_RIGGING_COMBAT_TEMPLATE_ID},
            FURIOUS_RISE_NAME: {FURIOUS_RISE_TEMPLATE_ID},
            GOGO_MYSTERIOUS_MIME_NAME: {GOGO_MYSTERIOUS_MIME_TEMPLATE_ID},
        }
        for name, oid in P2_WIRE_B31_CHAOS_WHEEL_ORACLE_IDS.items():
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
                            (P2_WIRE_B31_CHAOS_WHEEL_CAPABILITIES[name],),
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

    def test_p2_wire_b31_chaos_wheel_preserves_fight_rigging_hideaway_node(self) -> None:
        record = self.catalog.by_oracle_id(P2_WIRE_B31_CHAOS_WHEEL_ORACLE_IDS[FIGHT_RIGGING_NAME])
        ir = compile_oracle_card(
            record,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact")
        node0 = ir.faces[0].nodes[0]
        self.assertEqual(node0.template_id, "hideaway-private-nonland-5-v1")
        self.assertTrue(node0.exact)
        self.assertTrue(node0.lowerable)

    def test_p2_wire_b31_chaos_wheel_fail_closed_none_registry(self) -> None:
        for name, oid in P2_WIRE_B31_CHAOS_WHEEL_ORACLE_IDS.items():
            cap_id = P2_WIRE_B31_CHAOS_WHEEL_CAPABILITIES[name]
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

    def test_p2_wire_b31_chaos_wheel_fail_closed_missing_capability(self) -> None:
        for name, oid in P2_WIRE_B31_CHAOS_WHEEL_ORACLE_IDS.items():
            cap_id = P2_WIRE_B31_CHAOS_WHEEL_CAPABILITIES[name]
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


class TestP2WireB31ChaosWheelRulings(unittest.TestCase):
    """Official Scryfall rulings behavioral verification for all 6 cards."""

    def test_p2_wire_b31_chaos_wheel_boompile_rulings(self) -> None:
        # Ruling 2016-11-08: Boompile destroys itself along with all other nonlands; no priority window.
        perms = [
            {"id": "bp", "type_line": "Artifact"},
            {"id": "cr", "type_line": "Creature — Bear"},
            {"id": "ind", "type_line": "Creature — God", "indestructible": True},
            {"id": "lnd", "type_line": "Basic Land — Mountain"},
        ]
        res = resolve_boompile(
            "bp",
            "p1",
            ("p1", "p2"),
            perms,
            seed=1,
            instruction_key="bp-1",
            forced_face="heads",
        )
        self.assertTrue(res.won)
        self.assertTrue(res.source_destroyed)
        self.assertTrue(res.no_priority_window_between_flip_and_destroy)
        self.assertEqual(set(res.destroyed_ids), {"bp", "cr"})
        self.assertEqual(res.spared_land_ids, ("lnd",))
        self.assertEqual(res.survived_nonland_ids, ("ind",))

    def test_p2_wire_b31_chaos_wheel_dance_with_calamity_rulings(self) -> None:
        # Ruling 2023-04-14: total MV > 13 locks out all casts; X=0 forced; alt costs forbidden;
        # later spells can't target unresolved permanent spells.
        lib_bust = [
            {"id": "a", "type_line": "Sorcery", "mana_value": 7},
            {"id": "b", "type_line": "Sorcery", "mana_value": 7},
        ]
        bust = resolve_dance_with_calamity("dwc", "p1", lib_bust, lambda _e, _mv: True, seed=0)
        self.assertFalse(bust.may_cast_spells)
        self.assertFalse(cast_from_dance_pool(bust, ["a"]).ok)

        lib_ok = [
            {"id": "x_spell", "type_line": "Sorcery", "mana_cost": "{X}{R}", "mana_value": 1},
            {"id": "cr", "type_line": "Creature — Bear", "mana_value": 2},
            {"id": "aura", "type_line": "Enchantment — Aura", "subtypes": ("Aura",), "mana_value": 2},
        ]
        ok_res = resolve_dance_with_calamity("dwc", "p1", lib_ok, lambda _e, _mv: True, seed=0)
        self.assertTrue(ok_res.may_cast_spells)
        self.assertEqual(
            cast_from_dance_pool(ok_res, ["x_spell"], x_choices={"x_spell": 3}).error,
            "x_must_be_zero",
        )
        self.assertEqual(
            cast_from_dance_pool(ok_res, ["cr"], alternative_cost_cards=("cr",)).error,
            "alternative_cost_forbidden",
        )
        self.assertEqual(
            cast_from_dance_pool(ok_res, ["cr", "aura"], targets_by_card={"aura": ("cr",)}).error,
            "cannot_target_unresolved_permanent_spell",
        )
        cast_ok = cast_from_dance_pool(ok_res, ["x_spell"], x_choices={"x_spell": 0})
        self.assertTrue(cast_ok.ok)
        self.assertEqual(cast_ok.x_values_used, {"x_spell": 0})
        self.assertFalse(cast_ok.remaining_cards_castable_later)

    def test_p2_wire_b31_chaos_wheel_extract_brain_and_fight_rigging_privacy(self) -> None:
        # Extract Brain: private view shows only chosen cards to caster; hides all from third player.
        hand = [
            {"id": "h1", "type_line": "Instant", "mana_value": 2},
            {"id": "h2", "type_line": "Land", "mana_value": 0},
        ]
        eb = resolve_extract_brain(
            "eb",
            "p1",
            {"seat": "p2"},
            hand,
            x_value=1,
            opponent_chooser=lambda _s, _h, _n: ["h1"],
            caster_cast_choice="h1",
        )
        self.assertEqual(eb.status, "resolved")
        self.assertEqual(eb.cast_card_id, "h1")
        self.assertEqual(extract_brain_view(eb, "p1")["looked_at_card_ids"], ["h1"])
        self.assertNotIn("unchosen_hand_card_ids", extract_brain_view(eb, "p1"))
        self.assertNotIn("looked_at_card_ids", extract_brain_view(eb, "p3"))

        # Fight Rigging rulings (2022-04-29): previous and current controllers may look; not a shuffle.
        lib = [
            {"id": f"c{i}", "type_line": "Creature — Bear", "mana_value": 2}
            for i in range(6)
        ]
        _new_lib, state, is_shuffle = resolve_fight_rigging_hideaway_etb(
            "fr-1", "p1", lib, chooser=lambda looked: str(looked[0]["id"])
        )
        self.assertFalse(is_shuffle)
        self.assertIsNotNone(fight_rigging_exiled_view(state, "p1"))
        self.assertNotIn("id", fight_rigging_exiled_view(state, "p2") or {})
        state2 = grant_fight_rigging_controller_view(state, "p2")
        self.assertIn("id", fight_rigging_exiled_view(state2, "p1") or {})
        self.assertIn("id", fight_rigging_exiled_view(state2, "p2") or {})
        combat = resolve_fight_rigging_combat_trigger(
            "fr-1",
            "p2",
            "big",
            [{"id": "big", "controller": "p2", "type_line": "Creature", "power": 6}],
            state2,
            play_exiled=True,
        )
        self.assertTrue(combat.controls_power_7_or_greater)
        self.assertEqual(combat.played_as, "spell")
        self.assertIsNotNone(combat.played_card_id)

    def test_p2_wire_b31_chaos_wheel_furious_rise_rulings(self) -> None:
        # Ruling 2020-06-23: intervening-if, leaving battlefield keeps permission, playing consumes it.
        ok, _ = should_trigger_furious_rise(
            step="end_step", active_seat="p1", controller_seat="p1", controlled_creatures=[]
        )
        self.assertFalse(ok)
        st = FuriousRiseState(source_logical_object_id="fr-1", controller_seat="p1")
        _lib, st, status = resolve_furious_rise_trigger(
            st,
            [{"id": "sorc", "type_line": "Sorcery"}],
            [{"id": "c4", "controller": "p1", "type_line": "Creature", "power": 4}],
        )
        self.assertEqual(status, "exiled")
        can_play, _ = can_play_furious_rise_card(
            st,
            card_id="sorc",
            is_main_phase=True,
            stack_is_empty=True,
            is_active_player=True,
            source_on_battlefield=False,
        )
        self.assertTrue(can_play)
        st_after, played, _err, _lands = play_furious_rise_card(
            st,
            "sorc",
            is_main_phase=True,
            stack_is_empty=True,
            is_active_player=True,
            source_on_battlefield=False,
        )
        self.assertTrue(played)
        self.assertIsNone(st_after.current_playable_card)

    def test_p2_wire_b31_chaos_wheel_gogo_rulings(self) -> None:
        # Ruling 2025-06-06: name stays Gogo, Mysterious Mime so legend rule does not apply.
        gogo = {
            "id": "g1",
            "name": GOGO_NAME,
            "type_line": "Legendary Creature — Wizard",
            "is_legendary": True,
            "power": 2,
            "toughness": 2,
            "controller": "p1",
        }
        target = {
            "id": "t1",
            "name": "Ragavan, Nimble Pilferer",
            "type_line": "Legendary Creature — Monkey Pirate",
            "is_legendary": True,
            "power": 2,
            "toughness": 1,
            "controller": "p1",
        }
        res = resolve_gogo_combat_trigger(gogo, target, controller_seat="p1", accept=True)
        self.assertEqual(res.status, "copied")
        self.assertEqual(res.gogo_state["name"], GOGO_NAME)
        self.assertFalse(res.legend_rule_applies)
        self.assertEqual(res.gogo_state["power_bonus"], 2)
        self.assertIn("haste", res.gogo_state["temp_keywords_eot"])
        self.assertIn("haste", res.target_state["temp_keywords_eot"])
        restored_g, restored_t = cleanup_gogo_eot(res.gogo_state, res.target_state)
        self.assertEqual(restored_g["name"], GOGO_NAME)
        self.assertEqual(restored_t["power_bonus"], 0)
        self.assertNotIn("haste", restored_t["temp_keywords_eot"])


if __name__ == "__main__":
    unittest.main()
