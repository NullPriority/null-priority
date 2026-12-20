from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b49 to p2_wire_specs/sb_3.json.
ABANDONED_SARCOPHAGUS_CAST_CAPABILITY = 'static.graveyard.cast_cycling_spells'
ABANDONED_SARCOPHAGUS_CAST_CAPS = ('activation.cycling.hand', 'activation.typecycling.hand', 'casting.permission.command_owned_graveyard', 'static.graveyard.cast_cycling_spells')
ABANDONED_SARCOPHAGUS_REPLACEMENT_CAPABILITY = 'replacement.graveyard.exile_noncycled_cycling_cards'
ABANDONED_SARCOPHAGUS_REPLACEMENT_CAPS = ('activation.cycling.hand', 'activation.typecycling.hand', 'replacement.graveyard.exile_noncycled_cycling_cards', 'zone.change.destination_replacement')
ABERRANT_RETURN_CAPABILITY = 'spell.reanimate.one_to_three_creatures_minus_one_counter'
ABERRANT_RETURN_CAPS = ('spell.reanimate.one_to_three_creatures_minus_one_counter', 'zone.reanimate.entry_counters', 'zone.reanimate.fixed_target_set')
ABSTRACT_PERFORMANCE_CAPABILITY = 'spell.library.face_down_face_up_piles_opponent_choice_free_cast'
ABSTRACT_PERFORMANCE_CAPS = ('casting.permission.one_shot_exile_without_mana', 'library.exile_two_face_down_piles_opponent_choice', 'spell.library.face_down_face_up_piles_opponent_choice_free_cast')
ACES_BASEBALL_BAT_CAPABILITY = 'static.equipped.attacking_first_strike_dalek_lure'
ACES_BASEBALL_BAT_CAPS = ('combat.block.requirement_this_combat', 'continuous.attached.fixed_characteristics', 'static.equipped.attacking_first_strike_dalek_lure')
ACE_FEARLESS_REBEL_CAPABILITY = 'trigger.attack.nitro9_artifact_sac_counter_fight'
ACE_FEARLESS_REBEL_CAPS = ('trigger.attack.nitro9_artifact_sac_counter_fight', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
ACOLYTE_HYBRID_CAPABILITY = 'trigger.attack.destroy_artifact_controller_draw'
ACOLYTE_HYBRID_CAPS = ('permanent.destroy.effect', 'trigger.attack.destroy_artifact_controller_draw', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
ACORN_CATAPULT_CAPABILITY = 'activation.damage.any_target_squirrel_token'
ACORN_CATAPULT_CAPS = ('activation.damage.any_target_squirrel_token', 'token.creation.fixed_definition')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_b49 import (
    FAMILY_CARDS,
    abstract_performance_public_view,
    aces_bat_equip_cost,
    aces_bat_stats_and_keywords,
    can_cast_from_graveyard_via_sarcophagus,
    is_valid_doctors_companion_partner,
    resolve_aberrant_return,
    resolve_abstract_performance,
    resolve_ace_nitro9,
    resolve_acolyte_hybrid_attack,
    resolve_acorn_catapult,
    sarcophagus_graveyard_replacement,
    split_abstract_performance_piles,
    validate_dalek_block_assignment,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Abandoned Sarcophagus",
        ABANDONED_SARCOPHAGUS_CAST_CAPABILITY,
        tuple(c for c in ABANDONED_SARCOPHAGUS_CAST_CAPS if c != ABANDONED_SARCOPHAGUS_CAST_CAPABILITY),
    ),
    (
        "Abandoned Sarcophagus",
        ABANDONED_SARCOPHAGUS_REPLACEMENT_CAPABILITY,
        tuple(
            c
            for c in ABANDONED_SARCOPHAGUS_REPLACEMENT_CAPS
            if c != ABANDONED_SARCOPHAGUS_REPLACEMENT_CAPABILITY
        ),
    ),
    (
        "Aberrant Return",
        ABERRANT_RETURN_CAPABILITY,
        tuple(c for c in ABERRANT_RETURN_CAPS if c != ABERRANT_RETURN_CAPABILITY),
    ),
    (
        "Abstract Performance",
        ABSTRACT_PERFORMANCE_CAPABILITY,
        tuple(c for c in ABSTRACT_PERFORMANCE_CAPS if c != ABSTRACT_PERFORMANCE_CAPABILITY),
    ),
    (
        "Ace's Baseball Bat",
        ACES_BASEBALL_BAT_CAPABILITY,
        tuple(c for c in ACES_BASEBALL_BAT_CAPS if c != ACES_BASEBALL_BAT_CAPABILITY),
    ),
    (
        "Ace, Fearless Rebel",
        ACE_FEARLESS_REBEL_CAPABILITY,
        tuple(c for c in ACE_FEARLESS_REBEL_CAPS if c != ACE_FEARLESS_REBEL_CAPABILITY),
    ),
    (
        "Acolyte Hybrid",
        ACOLYTE_HYBRID_CAPABILITY,
        tuple(c for c in ACOLYTE_HYBRID_CAPS if c != ACOLYTE_HYBRID_CAPABILITY),
    ),
    (
        "Acorn Catapult",
        ACORN_CATAPULT_CAPABILITY,
        tuple(c for c in ACORN_CATAPULT_CAPS if c != ACORN_CATAPULT_CAPABILITY),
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
                    "quorune.compiler.p2_wire_b49",
                    "quorune.rules.p2_b49",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-b49 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-b49 clause"],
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
                "positive_tests": ["test_p2_wire_b49_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_b49_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_b49_preserves_exact_nodes_untouched"],
                "multiplayer_tests": ["test_p2_wire_b49_ruling_abstract_performance_and_ace"],
                "privacy_tests": ["test_p2_wire_b49_ruling_abstract_performance_and_ace"],
                "replay_tests": ["test_p2_wire_b49_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_b49.",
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


class P2WireB49CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_b49_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_b49"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_b49_all_cards_exact_with_caps(self) -> None:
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

    def test_p2_wire_b49_preserves_exact_nodes_untouched(self) -> None:
        bat_ir = compile_oracle_card(
            self.db.lookup("Ace's Baseball Bat"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        bat_nodes = {n.node_id: n for n in bat_ir.faces[0].nodes}
        self.assertEqual(bat_nodes["front:n1"].template_id, "continuous-attached-fixed-characteristics-v1")
        self.assertTrue(bat_nodes["front:n1"].lowerable)
        self.assertEqual(bat_nodes["front:n3"].template_id, "printed-keyword-list-v1")
        self.assertEqual(bat_nodes["front:n4"].template_id, "printed-keyword-list-v1")
        self.assertFalse(bat_nodes["front:n2"].lowerable)
        self.assertEqual(bat_nodes["front:n2"].template_id, "p2-b49-aces-baseball-bat-attacking-v1")

        ace_ir = compile_oracle_card(
            self.db.lookup("Ace, Fearless Rebel"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        ace_nodes = {n.node_id: n for n in ace_ir.faces[0].nodes}
        self.assertEqual(ace_nodes["front:n2"].template_id, "commander-pairing-eligibility-v1")
        self.assertTrue(ace_nodes["front:n2"].lowerable)
        self.assertFalse(ace_nodes["front:n1"].lowerable)
        self.assertEqual(ace_nodes["front:n1"].template_id, "p2-b49-ace-fearless-rebel-nitro9-v1")

    def test_p2_wire_b49_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, cap=cap_id):
                record = self.db.lookup(card_name)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=_registry_without_cap(cap_id),
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_missing.status, "exact")
                blockers_missing = {
                    b for res in ir_missing.material_residuals for b in res.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                blockers_none = {
                    b for res in ir_none.material_residuals for b in res.blockers
                }
                self.assertIn(f"capability:{cap_id}", blockers_none)


class P2WireB49RulingsTests(unittest.TestCase):
    def test_p2_wire_b49_ruling_sarcophagus_and_aberrant_return(self) -> None:
        card_cycle = {"keywords": ["Wizardcycling"], "type_line": "Instant"}
        cast_res = can_cast_from_graveyard_via_sarcophagus(
            card_cycle, controller="p1", owner="p1", is_stack_empty=False
        )
        self.assertTrue(cast_res["can_cast"])
        self.assertFalse(cast_res["can_cycle_from_graveyard"])

        tok = {"keywords": ["Cycling"], "is_token": True}
        self.assertEqual(
            sarcophagus_graveyard_replacement(tok, controller="p1", owner="p1", from_zone="battlefield")["destination"],
            "graveyard",
        )
        lost = {"keywords": ["Cycling"], "lost_cycling": True}
        self.assertEqual(
            sarcophagus_graveyard_replacement(lost, controller="p1", owner="p1", from_zone="battlefield")["destination"],
            "graveyard",
        )

        ab = resolve_aberrant_return(
            "s1",
            "p1",
            [{"ref": "c1", "zone": "graveyard", "is_creature": True, "owner": "p2"}],
        )
        self.assertFalse(ab["fizzled"])
        self.assertEqual(ab["returned"][0]["additional_minus_one_counters"], 1)

    def test_p2_wire_b49_ruling_abstract_performance_and_ace(self) -> None:
        top = [{"ref": f"c{i}", "type_line": "Instant"} for i in range(6)]
        state = split_abstract_performance_piles("s1", "p1", ["p1", "p2", "p3"], "p2", top)
        self.assertEqual(len(state.face_down_pile), 4)
        self.assertEqual(len(state.face_up_pile), 2)
        self.assertIsNone(abstract_performance_public_view(state, "p1")["face_down_cards"])

        res = resolve_abstract_performance(state, chosen_pile="face_up", cast_card_ref="c0")
        self.assertTrue(res["cast_without_paying_mana_cost"])
        self.assertTrue(res["ignores_type_timing"])
        self.assertTrue(res["resolves_while_source_on_stack"])

        self.assertEqual(aces_bat_equip_cost({"type_line": "Legendary Creature — Human"}), "{1}")
        self.assertEqual(aces_bat_equip_cost({"type_line": "Creature — Bear"}), "{3}")
        self.assertIn("first strike", aces_bat_stats_and_keywords(2, 2, is_equipped=True, is_attacking=True)["granted_keywords"])
        self.assertEqual(
            validate_dalek_block_assignment(
                "atk1",
                bat_count=2,
                defending_creatures=[{"ref": "d1", "subtypes": ["Dalek"]}],
                assigned_blockers=["d1"],
            )["required_dalek_blockers"],
            1,
        )

        self.assertTrue(is_valid_doctors_companion_partner({"type_line": "Legendary Creature — Time Lord Doctor"}))
        self.assertFalse(is_valid_doctors_companion_partner({"type_line": "Legendary Creature — Time Lord Doctor", "has_changeling": True}))

        no_target = resolve_ace_nitro9("ace", "p1", "p2", sacrifice_artifact_ref="art1")
        self.assertTrue(no_target["counter_added"])
        self.assertFalse(no_target["fought"])

        fizzled = resolve_ace_nitro9(
            "ace",
            "p1",
            "p2",
            sacrifice_artifact_ref="art1",
            target_creature={"ref": "c2", "controller": "p2", "is_creature": True, "power": 2},
            target_is_legal_on_resolution=False,
        )
        self.assertTrue(fizzled["fizzled"])
        self.assertFalse(fizzled["counter_added"])

    def test_p2_wire_b49_ruling_acolyte_and_acorn(self) -> None:
        ind = resolve_acolyte_hybrid_attack(
            "ah1",
            target_artifact={"ref": "a1", "controller": "p2", "is_artifact": True, "indestructible": True},
        )
        self.assertFalse(ind["destroyed"])
        self.assertEqual(ind["draw_count"], 0)

        exiled = resolve_acolyte_hybrid_attack(
            "ah1",
            target_artifact={"ref": "a1", "controller": "p2", "is_artifact": True},
            replacement_zone="exile",
        )
        self.assertTrue(exiled["destroyed"])
        self.assertEqual(exiled["draw_player"], "p2")
        self.assertEqual(exiled["draw_count"], 1)

        prev = resolve_acorn_catapult(
            "ac1",
            target={"ref": "p2", "kind": "player"},
            damage_prevented=True,
        )
        self.assertEqual(prev["damage_dealt"], 0)
        self.assertEqual(prev["squirrel_recipient"], "p2")
        self.assertEqual(prev["squirrel_count"], 1)

        bad = resolve_acorn_catapult(
            "ac1",
            target={"ref": "p2", "kind": "player"},
            target_is_legal=False,
        )
        self.assertTrue(bad["fizzled"])
        self.assertEqual(bad["squirrel_count"], 0)


if __name__ == "__main__":
    unittest.main()
