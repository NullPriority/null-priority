from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Inlined from declarative spec p2_wire_specs/sa_01_14.json
PROMISE_OF_KAHLESS_CAPABILITY = 'spell.reanimate.optional_sac_klingon_or_warrior_return_all_other'
PROMISE_OF_KAHLESS_CAPS = ('spell.reanimate.optional_sac_klingon_or_warrior_return_all_other', 'zone.reanimate.after_mandatory_creature_sacrifice', 'zone.reanimate.fixed_target_set')
SWORD_OF_KAHLESS_CAPABILITY = 'static.equipped.plus2_attack_top5_klingon_or_warrior_to_battlefield'
SWORD_OF_KAHLESS_CAPS = ('continuous.attached.fixed_characteristics', 'static.equipped.plus2_attack_top5_klingon_or_warrior_to_battlefield', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
TRIBBLE_CLUSTER_CAPABILITY = 'trigger.dies.create_x_tribble_tokens_lki_power'
TRIBBLE_CLUSTER_CAPS = ('token.creation.fixed_definition', 'trigger.dies.create_x_tribble_tokens_lki_power', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
TUVOK_CAPABILITY = 'trigger.etb.declare_attackers_reselect_up_to_two'
TUVOK_CAPS = ('combat.attack.reselect_batch_recipients', 'combat.attack.reselect_recipient', 'trigger.etb.declare_attackers_reselect_up_to_two', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
USS_DEFIANT_CAPABILITY = 'trigger.etb.phase_out_self_and_up_to_one_creature'
USS_DEFIANT_CAPS = ('permanent.phasing.fixed_phase_out', 'permanent.phasing.optional_single_creature_entry', 'trigger.etb.phase_out_self_and_up_to_one_creature', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
USS_ENTERPRISE_C_CAPABILITY = 'trigger.etb_or_dies.optional_discard_hand_draw_equal'
USS_ENTERPRISE_C_CAPS = ('choice.hand.optional_apnap_whole_hand_redraw', 'trigger.etb_or_dies.optional_discard_hand_draw_equal', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_10 import (
    FAMILY_CARDS,
    defending_player_target_still_legal,
    resolve_promise_of_kahless,
    resolve_sword_of_kahless_attack_trigger,
    resolve_tribble_cluster_dies_trigger,
    resolve_tuvok_etb_trigger,
    resolve_uss_defiant_etb_trigger,
    resolve_uss_enterprise_c_trigger,
    sword_of_kahless_pump,
)

_PINNED_DB = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_10_capabilities.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "The Promise of Kahless",
        PROMISE_OF_KAHLESS_CAPABILITY,
        tuple(c for c in PROMISE_OF_KAHLESS_CAPS if c != PROMISE_OF_KAHLESS_CAPABILITY),
    ),
    (
        "The Sword of Kahless",
        SWORD_OF_KAHLESS_CAPABILITY,
        tuple(c for c in SWORD_OF_KAHLESS_CAPS if c != SWORD_OF_KAHLESS_CAPABILITY),
    ),
    (
        "Tribble Cluster",
        TRIBBLE_CLUSTER_CAPABILITY,
        tuple(c for c in TRIBBLE_CLUSTER_CAPS if c != TRIBBLE_CLUSTER_CAPABILITY),
    ),
    (
        "Tuvok, Chief Tactical Officer",
        TUVOK_CAPABILITY,
        tuple(c for c in TUVOK_CAPS if c != TUVOK_CAPABILITY),
    ),
    (
        "U.S.S. Defiant, Mirror Migrant",
        USS_DEFIANT_CAPABILITY,
        tuple(c for c in USS_DEFIANT_CAPS if c != USS_DEFIANT_CAPABILITY),
    ),
    (
        "U.S.S. Enterprise-C, Time-Tossed",
        USS_ENTERPRISE_C_CAPABILITY,
        tuple(c for c in USS_ENTERPRISE_C_CAPS if c != USS_ENTERPRISE_C_CAPABILITY),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = json.loads(_DEFAULT_REGISTRY_PATH.read_text(encoding="utf-8"))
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
                "official_rules": ["603.2", "608.2c", "613.1f"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune/compiler/p2_wire_specs/sa_01_14.json",
                    "quorune.rules.p2_sa_10",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-10 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-10 clause"],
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
                "positive_tests": ["test_p2_wire_sa_10_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_10_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_10_preserves_exact_nodes_untouched"],
                "multiplayer_tests": ["test_p2_wire_sa_10_ruling_tuvok_reselect"],
                "privacy_tests": ["test_p2_wire_sa_10_promise_and_sword_of_kahless"],
                "replay_tests": ["test_p2_wire_sa_10_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_specs/sa_01_14.json.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    raw = json.loads(_DEFAULT_REGISTRY_PATH.read_text(encoding="utf-8"))
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != cap_id]
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA10CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_10_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source.startswith("p2_wire_specs.sa_01_14:sa-10-")
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_sa_10_all_cards_exact_with_caps(self) -> None:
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
                    for node in face.nodes:
                        self.assertTrue(node.exact)
                        self.assertEqual(
                            node.capability_dependencies,
                            tuple(sorted(node.capability_dependencies)),
                        )

    def test_p2_wire_sa_10_preserves_exact_nodes_untouched(self) -> None:
        sword_ir = compile_oracle_card(
            self.db.lookup("The Sword of Kahless"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        sword_nodes = {n.node_id: n for n in sword_ir.faces[0].nodes}
        self.assertEqual(sword_nodes["front:n2"].template_id, "printed-keyword-list-v1")
        self.assertTrue(sword_nodes["front:n2"].lowerable)
        self.assertEqual(sword_nodes["front:n1"].template_id, "p2-sa-10-sword-of-kahless-v1")
        self.assertFalse(sword_nodes["front:n1"].lowerable)

        tribble_ir = compile_oracle_card(
            self.db.lookup("Tribble Cluster"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        tribble_nodes = {n.node_id: n for n in tribble_ir.faces[0].nodes}
        self.assertEqual(tribble_nodes["front:n1"].template_id, "fixed-counter-step-trigger-v1")
        self.assertTrue(tribble_nodes["front:n1"].lowerable)
        self.assertEqual(tribble_nodes["front:n2"].template_id, "p2-sa-10-tribble-cluster-dies-v1")
        self.assertFalse(tribble_nodes["front:n2"].lowerable)

        tuvok_ir = compile_oracle_card(
            self.db.lookup("Tuvok, Chief Tactical Officer"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        tuvok_nodes = {n.node_id: n for n in tuvok_ir.faces[0].nodes}
        self.assertEqual(tuvok_nodes["front:n1:flash"].template_id, "printed-flash-cast-permission-v1")
        self.assertTrue(tuvok_nodes["front:n1:flash"].lowerable)
        self.assertEqual(tuvok_nodes["front:n2"].template_id, "p2-sa-10-tuvok-reselect-v1")
        self.assertFalse(tuvok_nodes["front:n2"].lowerable)

        defiant_ir = compile_oracle_card(
            self.db.lookup("U.S.S. Defiant, Mirror Migrant"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        defiant_nodes = {n.node_id: n for n in defiant_ir.faces[0].nodes}
        self.assertEqual(defiant_nodes["front:n1:flash"].template_id, "printed-flash-cast-permission-v1")
        self.assertEqual(defiant_nodes["front:n3"].template_id, "ordinary-station-activation-v1")
        self.assertEqual(defiant_nodes["front:n4"].template_id, "printed-keyword-list-v1")
        self.assertEqual(defiant_nodes["front:station-symbol-scope"].template_id, "station-symbol-scopes-v1")
        self.assertEqual(defiant_nodes["front:n2"].template_id, "p2-sa-10-uss-defiant-phase-out-v1")
        self.assertFalse(defiant_nodes["front:n2"].lowerable)

        enterprise_ir = compile_oracle_card(
            self.db.lookup("U.S.S. Enterprise-C, Time-Tossed"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        enterprise_nodes = {n.node_id: n for n in enterprise_ir.faces[0].nodes}
        self.assertEqual(enterprise_nodes["front:n2"].template_id, "ordinary-station-activation-v1")
        self.assertEqual(enterprise_nodes["front:n3"].template_id, "printed-keyword-list-v1")
        self.assertEqual(enterprise_nodes["front:station-symbol-scope"].template_id, "station-symbol-scopes-v1")
        self.assertEqual(enterprise_nodes["front:n1"].template_id, "p2-sa-10-uss-enterprise-c-wheel-v1")
        self.assertFalse(enterprise_nodes["front:n1"].lowerable)

    def test_p2_wire_sa_10_fail_closed_without_caps_or_none(self) -> None:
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


class P2WireSA10RulesTests(unittest.TestCase):
    def test_p2_wire_sa_10_promise_and_sword_of_kahless(self) -> None:
        bf = [
            {"object_id": "k1", "controller": "p1", "type_line": "Creature — Klingon Soldier"},
            {"object_id": "h1", "controller": "p1", "type_line": "Creature — Human Citizen"},
        ]
        gy = [
            {"object_id": "k1", "owner": "p1", "type_line": "Creature — Klingon Soldier"},
            {"object_id": "w1", "owner": "p1", "type_line": "Creature — Human Warrior"},
            {"object_id": "k2", "owner": "p1", "type_line": "Creature — Klingon Officer"},
            {"object_id": "nonc", "owner": "p1", "type_line": "Kindred Instant — Warrior"},
            {"object_id": "opp", "owner": "p2", "type_line": "Creature — Klingon Warrior"},
        ]
        declined = resolve_promise_of_kahless(bf, gy, controller="p1", sacrifice_id=None)
        self.assertIsNone(declined.sacrificed_id)
        self.assertEqual(declined.returned_ids, ())

        accepted = resolve_promise_of_kahless(bf, gy, controller="p1", sacrifice_id="k1")
        self.assertEqual(accepted.sacrificed_id, "k1")
        self.assertEqual(accepted.returned_ids, ("w1", "k2"))

        with self.assertRaises(ValueError):
            resolve_promise_of_kahless(bf, gy, controller="p1", sacrifice_id="h1")

        self.assertEqual(sword_of_kahless_pump(), (2, 2))
        lib = [
            {"object_id": "c1", "type_line": "Creature — Klingon Warrior"},
            {"object_id": "c2", "type_line": "Instant"},
            {"object_id": "c3", "type_line": "Land"},
            {"object_id": "c4", "type_line": "Creature — Human"},
            {"object_id": "c5", "type_line": "Artifact"},
            {"object_id": "c6", "type_line": "Creature — Klingon"},
        ]
        atk = resolve_sword_of_kahless_attack_trigger(lib, chosen_card_id="c1", rng_seed=7)
        self.assertEqual(len(atk.looked_ids), 5)
        self.assertEqual(atk.put_onto_battlefield_id, "c1")
        self.assertEqual(set(atk.bottom_library_order), {"c2", "c3", "c4", "c5"})
        with self.assertRaises(ValueError):
            resolve_sword_of_kahless_attack_trigger(lib, chosen_card_id="c6", rng_seed=7)

    def test_p2_wire_sa_10_ruling_tribble_cluster_lki_power(self) -> None:
        # Scryfall ruling 9051: use last-known power on battlefield.
        tokens = resolve_tribble_cluster_dies_trigger(last_known_power=4, controller="p1")
        self.assertEqual(len(tokens), 4)
        self.assertTrue(all(t.power == 1 and t.toughness == 1 and not t.can_block for t in tokens))
        self.assertTrue(all(t.colors == ("white",) and t.subtypes == ("tribble",) for t in tokens))

        zero_tokens = resolve_tribble_cluster_dies_trigger(last_known_power=0, controller="p1")
        neg_tokens = resolve_tribble_cluster_dies_trigger(last_known_power=-3, controller="p1")
        self.assertEqual(zero_tokens, ())
        self.assertEqual(neg_tokens, ())

    def test_p2_wire_sa_10_ruling_tuvok_reselect(self) -> None:
        attackers = {
            "a1": {"controller": "p2", "attacking": True, "defending": "p1"},
            "a2": {"controller": "p2", "attacking": True, "defending": "p3"},
        }
        outside = resolve_tuvok_etb_trigger(
            step="main_1",
            attacking_creatures=attackers,
            targets=("a1",),
            new_defenders={"a1": "p4"},
        )
        self.assertFalse(outside.triggered)

        res = resolve_tuvok_etb_trigger(
            step="declare_attackers",
            attacking_creatures=attackers,
            targets=("a1", "a2"),
            new_defenders={"a1": "p3", "a2": "p4"},
        )
        self.assertTrue(res.triggered)
        self.assertEqual(len(res.reselected), 2)
        for item in res.reselected:
            # Rulings 1720, 1721, 1722
            self.assertFalse(item.triggers_attack_abilities)
            self.assertTrue(item.ignores_attack_requirements_restrictions_costs)
            self.assertTrue(item.preserves_declared_defender_history)
        # Ruling 1723: target controlled by old defending player becomes illegal
        self.assertFalse(
            defending_player_target_still_legal(
                attacker_id="a1",
                target_controller="p1",
                original_defender="p1",
                current_defenders=res.defender_map,
            )
        )
        self.assertTrue(
            defending_player_target_still_legal(
                attacker_id="a1",
                target_controller="p3",
                original_defender="p1",
                current_defenders=res.defender_map,
            )
        )
        with self.assertRaises(ValueError):
            resolve_tuvok_etb_trigger(
                step="declare_attackers",
                attacking_creatures=attackers,
                targets=("a1",),
                new_defenders={"a1": "p2"},
            )

    def test_p2_wire_sa_10_ruling_uss_defiant_and_enterprise_c(self) -> None:
        source = {"object_id": "defiant", "controller": "p1", "type_line": "Artifact — Spacecraft"}
        ally = {
            "object_id": "ally1",
            "controller": "p1",
            "type_line": "Creature — Human",
            "attacking": True,
        }
        fizzled = resolve_uss_defiant_etb_trigger(
            source,
            controller="p1",
            target_creature=ally,
            target_still_legal=False,
            attachments_by_id={"defiant": ("equip1",)},
        )
        self.assertTrue(fizzled.fizzled)
        self.assertEqual(fizzled.phased_out_ids, ())

        ok = resolve_uss_defiant_etb_trigger(
            source,
            controller="p1",
            target_creature=ally,
            target_still_legal=True,
            attachments_by_id={"defiant": ("equip1",), "ally1": ("aura1",)},
        )
        self.assertFalse(ok.fizzled)
        self.assertEqual(ok.phased_out_ids, ("defiant", "equip1", "ally1", "aura1"))
        self.assertEqual(ok.removed_from_combat_ids, ("ally1",))
        self.assertFalse(ok.triggers_ltb)
        self.assertFalse(ok.triggers_etb)
        self.assertTrue(ok.preserves_counters)
        self.assertTrue(ok.preserves_etb_choices)

        no_target = resolve_uss_defiant_etb_trigger(source, controller="p1", target_creature=None)
        self.assertEqual(no_target.phased_out_ids, ("defiant",))

        # U.S.S. Enterprise-C ruling: may choose to discard empty hand.
        empty_choice = resolve_uss_enterprise_c_trigger(
            "enters",
            (),
            choose_discard=True,
            library_cards=({"object_id": "lib1"},),
        )
        self.assertTrue(empty_choice.chose_discard)
        self.assertEqual(empty_choice.discarded_ids, ())
        self.assertEqual(empty_choice.drawn_ids, ())

        dies_wheel = resolve_uss_enterprise_c_trigger(
            "dies",
            ({"object_id": "h1"}, {"object_id": "h2"}),
            choose_discard=True,
            library_cards=({"object_id": "l1"}, {"object_id": "l2"}, {"object_id": "l3"}),
        )
        self.assertEqual(dies_wheel.discarded_ids, ("h1", "h2"))
        self.assertEqual(dies_wheel.drawn_ids, ("l1", "l2"))
        self.assertEqual(dies_wheel.shortfall_draws, 0)

    def test_p2_wire_sa_10_fragment_schema(self) -> None:
        self.assertTrue(_FRAGMENT_PATH.exists())
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "ready-to-wire")
        self.assertEqual(len(data["capabilities"]), 6)
        for cap in data["capabilities"]:
            self.assertEqual(cap["status"], "ready-to-wire")
            self.assertEqual(cap["blockers"], [])
            self.assertTrue(cap["tests"])
            self.assertTrue(cap["official_rules"])


if __name__ == "__main__":
    unittest.main()
