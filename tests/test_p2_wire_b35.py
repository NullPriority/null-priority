from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b35 handlers to p2_wire_specs/sb_2.json.
INCITE_REBELLION_CAPABILITY = 'spell.damage.each_player_and_their_creatures_equal_creature_count'
INCITE_REBELLION_CAPS = ('damage.amount.positive', 'spell.damage.each_player_and_their_creatures_equal_creature_count')
INFERNAL_OFFERING_CAPABILITY = 'spell.offering.choose_opponents_sacrifice_draw_sequential_reanimate'
INFERNAL_OFFERING_CAPS = ('choice.affected_player.fixed_sacrifice', 'spell.offering.choose_opponents_sacrifice_draw_sequential_reanimate', 'zone.reanimate.fixed_target')
INTELLECTUAL_OFFERING_CAPABILITY = 'spell.offering.choose_opponents_draw_three_untap_nonlands'
INTELLECTUAL_OFFERING_CAPS = ('permanent.untap.effect', 'spell.offering.choose_opponents_draw_three_untap_nonlands')
INTET_THE_DREAMER_CAPABILITY = 'trigger.combat_damage.pay_exile_top_face_down_linked_free_play'
INTET_THE_DREAMER_CAPS = ('trigger.combat_damage.pay_exile_top_face_down_linked_free_play', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'zone.exile.linked_library_face_down')
IXIDRON_CAPABILITY = 'replacement.etb.turn_other_nontoken_creatures_face_down'
IXIDRON_CAPS = ('replacement.etb.turn_other_nontoken_creatures_face_down', 'state_query.permanent.face_down_creature', 'zone.change.destination_replacement')
KAALIA_OF_THE_VAST_CAPABILITY = 'trigger.attack_opponent.optional_angel_demon_dragon_hand_attacking'
KAALIA_OF_THE_VAST_CAPS = ('trigger.attack_opponent.optional_angel_demon_dragon_hand_attacking', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
KEEN_DUELIST_CAPABILITY = 'trigger.upkeep.mutual_reveal_top_cross_mana_value_life_loss_hand'
KEEN_DUELIST_CAPS = ('library.reveal.top_mana_value_opponent_life', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'trigger.upkeep.mutual_reveal_top_cross_mana_value_life_loss_hand')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_b35 import (
    FAMILY_CARDS,
    apply_ixidron_entry,
    can_play_intet_exiled_card,
    kaalia_attack_trigger_snapshot,
    mark_intet_left_battlefield,
    play_intet_exiled_card,
    project_intet_exiled_card,
    project_ixidron_face_down_permanent,
    resolve_incite_rebellion,
    resolve_infernal_offering,
    resolve_intellectual_offering,
    resolve_intet_trigger,
    resolve_kaalia_trigger,
    resolve_keen_duelist_upkeep,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Incite Rebellion",
        INCITE_REBELLION_CAPABILITY,
        tuple(c for c in INCITE_REBELLION_CAPS if c != INCITE_REBELLION_CAPABILITY),
    ),
    (
        "Infernal Offering",
        INFERNAL_OFFERING_CAPABILITY,
        tuple(c for c in INFERNAL_OFFERING_CAPS if c != INFERNAL_OFFERING_CAPABILITY),
    ),
    (
        "Intellectual Offering",
        INTELLECTUAL_OFFERING_CAPABILITY,
        tuple(c for c in INTELLECTUAL_OFFERING_CAPS if c != INTELLECTUAL_OFFERING_CAPABILITY),
    ),
    (
        "Intet, the Dreamer",
        INTET_THE_DREAMER_CAPABILITY,
        tuple(c for c in INTET_THE_DREAMER_CAPS if c != INTET_THE_DREAMER_CAPABILITY),
    ),
    (
        "Ixidron",
        IXIDRON_CAPABILITY,
        tuple(c for c in IXIDRON_CAPS if c != IXIDRON_CAPABILITY),
    ),
    (
        "Kaalia of the Vast",
        KAALIA_OF_THE_VAST_CAPABILITY,
        tuple(c for c in KAALIA_OF_THE_VAST_CAPS if c != KAALIA_OF_THE_VAST_CAPABILITY),
    ),
    (
        "Keen Duelist",
        KEEN_DUELIST_CAPABILITY,
        tuple(c for c in KEEN_DUELIST_CAPS if c != KEEN_DUELIST_CAPABILITY),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": ["603.2", "608.2", "614.1"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_b35",
                    "quorune.rules.p2_b35",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-b35 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-b35 clause"],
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
                "positive_tests": ["test_p2_wire_b35_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_b35_fail_closed_without_caps_or_none"],
                "interaction_tests": [
                    "test_p2_wire_b35_preserves_exact_nodes_and_marks_wired_non_lowerable"
                ],
                "multiplayer_tests": ["test_p2_wire_b35_ruling_offerings_and_incite_rebellion"],
                "privacy_tests": ["test_p2_wire_b35_ruling_intet_and_ixidron_privacy"],
                "replay_tests": ["test_p2_wire_b35_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_b35.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != cap_id]
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireB35CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_b35_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_b35"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_b35_all_cards_exact_with_caps(self) -> None:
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
                    self.assertTrue(prog.label)
                    self.assertTrue(prog.oracle_id)
                    self.assertTrue(prog.ability_id)
                    self.assertTrue(prog.active_zone)
                    self.assertTrue(prog.event)
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertTrue(node.exact)
                        self.assertEqual(
                            node.capability_dependencies,
                            tuple(sorted(node.capability_dependencies)),
                        )

    def test_p2_wire_b35_preserves_exact_nodes_and_marks_wired_non_lowerable(self) -> None:
        intet_ir = compile_oracle_card(
            self.db.lookup("Intet, the Dreamer"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(intet_ir.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(intet_ir.faces[0].nodes[0].lowerable)
        self.assertFalse(intet_ir.faces[0].nodes[1].lowerable)

        ixidron_ir = compile_oracle_card(
            self.db.lookup("Ixidron"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertFalse(ixidron_ir.faces[0].nodes[0].lowerable)
        self.assertEqual(
            ixidron_ir.faces[0].nodes[1].template_id,
            "continuous-query-power-toughness-definition-v1",
        )
        self.assertTrue(ixidron_ir.faces[0].nodes[1].lowerable)

        kaalia_ir = compile_oracle_card(
            self.db.lookup("Kaalia of the Vast"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(kaalia_ir.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(kaalia_ir.faces[0].nodes[0].lowerable)
        self.assertFalse(kaalia_ir.faces[0].nodes[1].lowerable)

    def test_p2_wire_b35_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, mode="missing_cap"):
                reg_missing = _registry_without_cap(cap_id)
                ir = compile_oracle_card(
                    self.db.lookup(card_name),
                    capability_registry=reg_missing,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertIn(f"capability:missing:{cap_id}", blockers)

            with self.subTest(card=card_name, mode="none_registry"):
                ir_none = compile_oracle_card(
                    self.db.lookup(card_name),
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                blockers_none = {b for r in ir_none.material_residuals for b in r.blockers}
                self.assertIn(f"capability:{cap_id}", blockers_none)


class P2WireB35RulingsTests(unittest.TestCase):
    def test_p2_wire_b35_ruling_offerings_and_incite_rebellion(self) -> None:
        incite = resolve_incite_rebellion(
            "incite-1",
            ("p1", "p2"),
            {"p1": 2, "p2": 3},
            [
                {"id": "c1", "controller": "p1", "toughness": 2},
                {"id": "c2", "controller": "p1", "toughness": 2},
                {"id": "c3", "controller": "p2", "toughness": 3},
                {"id": "c4", "controller": "p2", "toughness": 3},
                {"id": "c5", "controller": "p2", "toughness": 3},
            ],
        )
        self.assertTrue(incite["simultaneous"])
        self.assertEqual(incite["outcome"], "draw")

        infernal = resolve_infernal_offering(
            "inf-1",
            "p1",
            ("p1", "p2", "p3"),
            sacrifice_opponent="p2",
            return_opponent="p3",
            battlefield_creatures=[{"id": "a1", "controller": "p1"}],
            graveyards={
                "p1": [{"id": "g1", "type_line": "Creature"}],
                "p3": [{"id": "g2", "type_line": "Creature"}],
            },
            sacrifice_choices={"p1": "a1"},
            caster_return_choice="g1",
            opponent_return_choice="g2",
        )
        self.assertEqual(infernal["targets"], [])
        self.assertFalse(infernal["same_opponent"])
        self.assertEqual(infernal["draws"], {"p1": 2, "p2": 0})
        self.assertEqual([r["order"] for r in infernal["returns"]], [1, 2])

        intellectual = resolve_intellectual_offering(
            "int-1",
            "p1",
            ("p1", "p2", "p3"),
            draw_opponent="p2",
            untap_opponent="p2",
            battlefield_permanents=[
                {"id": "l1", "controller": "p1", "type_line": "Land", "tapped": True},
                {"id": "m1", "controller": "p2", "type_line": "Artifact", "tapped": True},
            ],
        )
        self.assertTrue(intellectual["same_opponent"])
        self.assertEqual(intellectual["untapped_ids"], ["m1"])
        self.assertEqual(intellectual["skipped_land_ids"], ["l1"])

    def test_p2_wire_b35_ruling_intet_and_ixidron_privacy(self) -> None:
        trig = resolve_intet_trigger(
            "intet-src",
            "intet-inst-1",
            "p1",
            is_combat_damage=True,
            damaged_target_kind="player",
            paid_mana=True,
            library_top_card={"id": "x1", "name": "Time Stretch", "type_line": "Sorcery"},
        )
        link = trig["exiled"]
        self.assertEqual(project_intet_exiled_card(link, "p1")["card_name"], "Time Stretch")
        self.assertIsNone(project_intet_exiled_card(link, "p2")["card_name"])
        left = mark_intet_left_battlefield(link)
        self.assertTrue(project_intet_exiled_card(left, "p1")["can_look"])
        self.assertFalse(
            can_play_intet_exiled_card(
                left, intet_on_battlefield=True, current_intet_instance_id="intet-inst-2"
            )
        )
        played = play_intet_exiled_card(
            link, intet_on_battlefield=True, current_intet_instance_id="intet-inst-1"
        )
        self.assertEqual(played["destination"], "stack")
        self.assertFalse(
            can_play_intet_exiled_card(
                played["updated_link"],
                intet_on_battlefield=True,
                current_intet_instance_id="intet-inst-1",
            )
        )

        ix = apply_ixidron_entry(
            "ix-1",
            [
                {"id": "ix-1", "controller": "p1", "type_line": "Creature — Illusion"},
                {"id": "c1", "controller": "p2", "type_line": "Creature", "name": "Grizzly Bears"},
                {"id": "t1", "controller": "p2", "type_line": "Creature", "is_token": True},
                {"id": "s1", "controller": "p1", "type_line": "Creature"},
            ],
            entering_same_time_ids=("s1",),
        )
        self.assertEqual(ix["turned_face_down_ids"], ["c1"])
        self.assertEqual(ix["skipped_token_ids"], ["t1"])
        self.assertEqual(ix["skipped_same_time_ids"], ["s1"])
        self.assertEqual((ix["ixidron_power"], ix["ixidron_toughness"]), (1, 1))
        fd = next(p for p in ix["updated_permanents"] if p["id"] == "c1")
        self.assertEqual(project_ixidron_face_down_permanent(fd, "p2")["name"], "Grizzly Bears")
        self.assertEqual(project_ixidron_face_down_permanent(fd, "p1")["name"], "")

    def test_p2_wire_b35_ruling_kaalia_and_keen_duelist(self) -> None:
        self.assertIsNone(
            kaalia_attack_trigger_snapshot(
                "k1", "p1", defender_kind="planeswalker", defender_id="pw1"
            )
        )
        snap = kaalia_attack_trigger_snapshot(
            "k1", "p1", defender_kind="player", defender_id="p2"
        )
        assert snap is not None
        res_out = resolve_kaalia_trigger(
            snap,
            [{"id": "a1", "name": "Serra Angel", "type_line": "Creature — Angel"}],
            chosen_card_id="a1",
            active_seats=("p1", "p3"),
        )
        self.assertTrue(res_out["tapped"])
        self.assertFalse(res_out["is_attacking"])
        self.assertFalse(res_out["triggers_attack_declared"])

        kd = resolve_keen_duelist_upkeep(
            "kd-1",
            "p1",
            "p2",
            ("p1", "p2"),
            life_totals={"p1": 20, "p2": 20},
            libraries={
                "p1": [{"id": "l1", "name": "Spell", "mana_value": 5}],
                "p2": [],
            },
        )
        self.assertEqual(kd["life_lost"], {"p1": 0, "p2": 5})
        self.assertEqual(kd["to_hand"], {"p1": "l1", "p2": None})
