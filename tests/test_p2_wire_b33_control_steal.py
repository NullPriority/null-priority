from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b33_control_steal to p2_wire_specs/sb_1.json.
_SB1_B33_HANDLERS = {h["handler_id"]: h for h in json.loads((Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "sb_1.json").read_text(encoding="utf-8"))["handlers"]}
VEDALKEN_HUMILIATOR_CAPABILITY = "trigger.attack.metalcraft_opponents_creatures_humiliate"
CONFISCATION_COUP_CAPABILITY = "spell.energy.gain_four_pay_mv_gain_control"
DISORDER_IN_THE_COURT_CAPABILITY = "spell.exile_x.investigate_x_delayed_tapped_return"
DOMINEERING_WILL_CAPABILITY = "spell.control.target_player_three_nonattacking_untap_block"
ESPERS_TO_MAGICITE_CAPABILITY = "spell.graveyard_exile.reflexive_artifact_only_copy_token"
VEDALKEN_HUMILIATOR_CAPS: tuple[str, ...] = tuple(_SB1_B33_HANDLERS["b33-vedalken-humiliator"]["nodes"][0]["capability_deps"])
CONFISCATION_COUP_CAPS: tuple[str, ...] = tuple(_SB1_B33_HANDLERS["b33-confiscation-coup"]["nodes"][0]["capability_deps"])
DISORDER_IN_THE_COURT_CAPS: tuple[str, ...] = tuple(_SB1_B33_HANDLERS["b33-disorder-in-the-court"]["nodes"][0]["capability_deps"])
DOMINEERING_WILL_CAPS: tuple[str, ...] = tuple(_SB1_B33_HANDLERS["b33-domineering-will"]["nodes"][0]["capability_deps"])
ESPERS_TO_MAGICITE_CAPS: tuple[str, ...] = tuple(_SB1_B33_HANDLERS["b33-espers-to-magicite"]["nodes"][0]["capability_deps"])
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_b33_control_steal import (
    FAMILY_CARDS,
    apply_humiliator_layer_pt,
    can_be_forced_to_block,
    confiscation_coup_energy_cost,
    handle_multiplayer_departure_control,
    resolve_confiscation_coup,
    resolve_disorder_end_step_return,
    resolve_disorder_in_the_court,
    resolve_domineering_will,
    resolve_espers_to_magicite_exile,
    resolve_espers_to_magicite_reflexive,
    resolve_vedalken_humiliator,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Vedalken Humiliator",
        VEDALKEN_HUMILIATOR_CAPABILITY,
        tuple(c for c in VEDALKEN_HUMILIATOR_CAPS if c != VEDALKEN_HUMILIATOR_CAPABILITY),
    ),
    (
        "Confiscation Coup",
        CONFISCATION_COUP_CAPABILITY,
        tuple(c for c in CONFISCATION_COUP_CAPS if c != CONFISCATION_COUP_CAPABILITY),
    ),
    (
        "Disorder in the Court",
        DISORDER_IN_THE_COURT_CAPABILITY,
        tuple(c for c in DISORDER_IN_THE_COURT_CAPS if c != DISORDER_IN_THE_COURT_CAPABILITY),
    ),
    (
        "Domineering Will",
        DOMINEERING_WILL_CAPABILITY,
        tuple(c for c in DOMINEERING_WILL_CAPS if c != DOMINEERING_WILL_CAPABILITY),
    ),
    (
        "Espers to Magicite",
        ESPERS_TO_MAGICITE_CAPABILITY,
        tuple(c for c in ESPERS_TO_MAGICITE_CAPS if c != ESPERS_TO_MAGICITE_CAPABILITY),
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
                "official_rules": ["603.2", "608.2", "613.1"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_b33_control_steal",
                    "quorune.rules.p2_b33_control_steal",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-b33-control-steal lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-b33-control-steal clause"],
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
                "positive_tests": ["test_p2_wire_b33_control_steal_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_b33_control_steal_fail_closed_without_caps_or_none"],
                "interaction_tests": [
                    "test_p2_wire_b33_control_steal_preserves_dreamborn_muse_and_marks_wired_non_lowerable"
                ],
                "multiplayer_tests": ["test_p2_wire_b33_control_steal_ruling_confiscation_coup_multiplayer_and_energy"],
                "privacy_tests": ["test_p2_wire_b33_control_steal_all_cards_exact_with_caps"],
                "replay_tests": ["test_p2_wire_b33_control_steal_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_b33_control_steal.",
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


class P2WireB33ControlStealCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_b33_control_steal_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_b33_control_steal"
            for name in handler.face_names
        }
        self.assertEqual(
            claimed,
            {
                "Vedalken Humiliator",
                "Confiscation Coup",
                "Disorder in the Court",
                "Domineering Will",
                "Espers to Magicite",
            },
        )

    def test_p2_wire_b33_control_steal_all_cards_exact_with_caps(self) -> None:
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

    def test_p2_wire_b33_control_steal_preserves_dreamborn_muse_and_marks_wired_non_lowerable(self) -> None:
        muse_ir = compile_oracle_card(
            self.db.lookup("Dreamborn Muse"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(muse_ir.status, "exact")
        muse_node = muse_ir.faces[0].nodes[0]
        self.assertEqual(muse_node.template_id, "fixed-typed-effect-step-trigger-v1")
        self.assertTrue(muse_node.lowerable)

        for card_name, cap_id, _ in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name):
                ir = compile_oracle_card(
                    self.db.lookup(card_name),
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                node = ir.faces[0].nodes[0]
                self.assertTrue(node.exact)
                self.assertFalse(node.lowerable)
                self.assertIn(cap_id, node.capability_dependencies)

    def test_p2_wire_b33_control_steal_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _ in _WIRED_CAP_SPECS:
            record = self.db.lookup(card_name)
            with self.subTest(card=card_name, mode="without_cap"):
                reg_without = _registry_without_cap(cap_id)
                ir = compile_oracle_card(
                    record,
                    capability_registry=reg_without,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                self.assertTrue(ir.material_residuals)
                all_blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertIn(f"capability:missing:{cap_id}", all_blockers)

            with self.subTest(card=card_name, mode="none_registry"):
                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                self.assertTrue(ir_none.material_residuals)
                none_blockers = {b for r in ir_none.material_residuals for b in r.blockers}
                self.assertIn(f"capability:{cap_id}", none_blockers)


class P2WireB33ControlStealRulingsTests(unittest.TestCase):
    def test_p2_wire_b33_control_steal_ruling_vedalken_humiliator_snapshot_and_layers(self) -> None:
        # Scryfall rulings 2018-07-13: intervening-if recheck, all opponents' creatures snapshot,
        # layer 7b overwrite + 7c/7d modifiers apply on top of 1/1.
        board = [
            {"id": "a1", "controller": "p1", "type_line": "Artifact", "zone": "battlefield"},
            {"id": "a2", "controller": "p1", "type_line": "Artifact", "zone": "battlefield"},
            {"id": "a3", "controller": "p1", "type_line": "Artifact", "zone": "battlefield"},
            {"id": "p2_c", "controller": "p2", "type_line": "Creature — Dragon", "zone": "battlefield"},
            {"id": "p3_c", "controller": "p3", "type_line": "Creature — Angel", "zone": "battlefield"},
        ]
        eff = resolve_vedalken_humiliator("vh-1", "p1", board, timestamp=10)
        self.assertIsNotNone(eff)
        assert eff is not None
        self.assertEqual(eff.affected_creature_ids, ("p2_c", "p3_c"))
        self.assertEqual(apply_humiliator_layer_pt(eff, "p2_c", 5, 5, pt_modifiers=(2, 2), counters_pt=(1, 0)), (4, 3))
        self.assertEqual(apply_humiliator_layer_pt(eff, "late_c", 4, 4), (4, 4))
        self.assertIsNone(resolve_vedalken_humiliator("vh-2", "p1", board[1:]))

    def test_p2_wire_b33_control_steal_ruling_confiscation_coup_multiplayer_and_energy(self) -> None:
        # Scryfall rulings 2016-09-20: illegal target fizzles with 0 energy; token non-copy MV=0;
        # multiplayer leave-game semantics.
        fizz = resolve_confiscation_coup(
            "cc-1", "p1", {"id": "l1", "type_line": "Land", "zone": "battlefield"}, starting_energy=2
        )
        self.assertTrue(fizz["fizzled"])
        self.assertEqual(fizz["energy_gained"], 0)
        self.assertEqual(fizz["ending_energy"], 2)

        tok = {"id": "t1", "type_line": "Artifact", "zone": "battlefield", "is_token": True, "is_copy": False, "mana_value": 6, "controller": "p2", "owner": "p2"}
        self.assertEqual(confiscation_coup_energy_cost(tok), 0)
        ok = resolve_confiscation_coup("cc-2", "p1", tok, starting_energy=0, pay_energy=True)
        self.assertTrue(ok["gained_control"])
        self.assertEqual(ok["energy_paid"], 0)
        self.assertEqual(ok["ending_energy"], 4)

        self.assertEqual(handle_multiplayer_departure_control("p2", "p1", "p2"), "leaves_game")
        self.assertEqual(handle_multiplayer_departure_control("p2", "p1", "p1"), "revert_to_owner")
        self.assertEqual(handle_multiplayer_departure_control("p2", "p1", "p3"), "unchanged")

    def test_p2_wire_b33_control_steal_ruling_disorder_partial_fizzle_and_return(self) -> None:
        c1 = {"id": "c1", "type_line": "Creature", "zone": "battlefield", "owner": "p2", "is_token": False}
        dead = {"id": "c2", "type_line": "Creature", "zone": "graveyard", "owner": "p2", "is_token": False}
        res = resolve_disorder_in_the_court("dc-1", "p1", 2, [c1, dead])
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["clues_created"], 2)
        returned = resolve_disorder_end_step_return(res["return_at_end_step"], ["c1"])
        self.assertEqual(returned, [{"id": "c1", "zone": "battlefield", "controller": "p2", "owner": "p2", "tapped": True}])

    def test_p2_wire_b33_control_steal_ruling_domineering_will_must_block_and_no_haste(self) -> None:
        # Scryfall ruling 2014-11-07: no haste; forced block only when able.
        c_ok = {"id": "c1", "type_line": "Creature", "zone": "battlefield", "attacking": False}
        res = resolve_domineering_will("dw-1", "p1", [c_ok])
        self.assertFalse(res["grants_haste"])
        self.assertFalse(can_be_forced_to_block({"tapped": True}, attackers_targeting_controller_or_pw=1))
        self.assertFalse(can_be_forced_to_block({}, attackers_targeting_controller_or_pw=0))
        self.assertFalse(can_be_forced_to_block({}, attackers_targeting_controller_or_pw=1, has_blocking_cost=True))

    def test_p2_wire_b33_control_steal_ruling_espers_loses_creature_subtypes(self) -> None:
        # Scryfall rulings 2025-06-06 + CR 205.3d: artifact-only copy loses creature subtypes.
        gys = {
            "p2": [
                {
                    "id": "op_c",
                    "name": "Bahamut",
                    "type_line": "Legendary Creature — Dragon",
                    "supertypes": ("Legendary",),
                    "subtypes": ("Dragon",),
                    "mana_cost": "{6}{W}",
                    "mana_value": 7,
                    "colors": ["W"],
                    "abilities": ["When this enters, draw a card."],
                },
            ],
        }
        step1 = resolve_espers_to_magicite_exile("em-1", "p1", gys)
        ok = resolve_espers_to_magicite_reflexive("em-1", "p1", step1["exiled_cards"], "op_c")
        self.assertTrue(ok["token_created"])
        self.assertEqual(ok["token"]["types"], ("Artifact",))
        self.assertEqual(ok["token"]["subtypes"], ())
        self.assertEqual(ok["token"]["supertypes"], ("Legendary",))
        self.assertEqual(ok["token"]["type_line"], "Legendary Token Artifact")
        self.assertEqual(ok["token"]["copiable_type_override"], ("Artifact",))


if __name__ == "__main__":
    unittest.main()
