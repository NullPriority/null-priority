from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
MBAKU_ATTACK_MONARCH_CAPABILITY = 'trigger.attack_opponent.if_monarch_pump_plus1_trample'
MBAKU_ATTACK_MONARCH_CAPS: tuple[str, ...] = ('combat.damage.assignment.trample', 'trigger.attack_opponent.if_monarch_pump_plus1_trample', 'trigger.event.normalized_monarch_change', 'trigger.placement.apnap')
MBAKU_END_STEP_CAPABILITY = 'trigger.end_step.if_no_monarch_target_opponent_becomes_monarch'
MBAKU_END_STEP_CAPS: tuple[str, ...] = ('monarch.become_controller', 'trigger.end_step.if_no_monarch_target_opponent_becomes_monarch', 'trigger.event.normalized_monarch_change', 'trigger.placement.apnap')
MISTER_FANTASTIC_CAPABILITY = 'activated.copy_target_triggered_ability_twice'
MISTER_FANTASTIC_CAPS: tuple[str, ...] = ('activated.copy_target_triggered_ability_twice', 'stack.copy.announced_controlled_abilities')
MOLECULE_MAN_CAPABILITY = 'static.hand_nonland_cards_have_miracle_zero'
MOLECULE_MAN_CAPS: tuple[str, ...] = ('casting.miracle.fixed_mana', 'static.hand_nonland_cards_have_miracle_zero')
MOONSTONE_CAPABILITY = 'trigger.discard.may_exile_from_graveyard_play_until_next_turn'
MOONSTONE_CAPS: tuple[str, ...] = ('trigger.discard.may_exile_from_graveyard_play_until_next_turn', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'zone.impulse_access.declared_count')
NYAMI_MOTHER_SHIP_CAPABILITY = 'trigger.combat_damage_player.look_top_permanent_to_bf_or_hand'
NYAMI_MOTHER_SHIP_CAPS: tuple[str, ...] = ('trigger.combat_damage_player.look_top_permanent_to_bf_or_hand', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_25 import (
    ALREADY_EXACT_CARDS,
    FAMILY_CARDS,
    molecule_man_grants_miracle,
    molecule_man_miracle_cost,
    resolve_mbaku_attack_trigger,
    resolve_mbaku_end_step_trigger,
    resolve_mister_fantastic_copy_ability,
    resolve_moonstone_discard_trigger,
    resolve_nyami_combat_damage_trigger,
)

_PINNED_DB = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_25_capabilities.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "M'Baku, Jabari Chieftain",
        MBAKU_END_STEP_CAPABILITY,
        tuple(c for c in MBAKU_END_STEP_CAPS if c != MBAKU_END_STEP_CAPABILITY),
    ),
    (
        "M'Baku, Jabari Chieftain",
        MBAKU_ATTACK_MONARCH_CAPABILITY,
        tuple(c for c in MBAKU_ATTACK_MONARCH_CAPS if c != MBAKU_ATTACK_MONARCH_CAPABILITY),
    ),
    (
        "Mister Fantastic",
        MISTER_FANTASTIC_CAPABILITY,
        tuple(c for c in MISTER_FANTASTIC_CAPS if c != MISTER_FANTASTIC_CAPABILITY),
    ),
    (
        "Molecule Man",
        MOLECULE_MAN_CAPABILITY,
        tuple(c for c in MOLECULE_MAN_CAPS if c != MOLECULE_MAN_CAPABILITY),
    ),
    (
        "Moonstone, Harsh Mistress",
        MOONSTONE_CAPABILITY,
        tuple(c for c in MOONSTONE_CAPS if c != MOONSTONE_CAPABILITY),
    ),
    (
        "N'Yami-Class Mother Ship",
        NYAMI_MOTHER_SHIP_CAPABILITY,
        tuple(c for c in NYAMI_MOTHER_SHIP_CAPS if c != NYAMI_MOTHER_SHIP_CAPABILITY),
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
                    "quorune.compiler.p2_wire_sa_25",
                    "quorune.rules.p2_sa_25",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-25 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-25 clause"],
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
                "positive_tests": ["test_p2_wire_sa_25_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_25_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_25_preserves_exact_nodes_and_cards"],
                "multiplayer_tests": ["test_p2_wire_sa_25_ruling_mbaku_monarch_triggers"],
                "privacy_tests": ["test_p2_wire_sa_25_ruling_nyami_look_top_card"],
                "replay_tests": ["test_p2_wire_sa_25_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_25.",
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


class P2WireSA25CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_25_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_sa_25"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))
        for exact_card in ALREADY_EXACT_CARDS:
            self.assertNotIn(exact_card, claimed)

    def test_p2_wire_sa_25_all_cards_exact_with_caps(self) -> None:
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

    def test_p2_wire_sa_25_preserves_exact_nodes_and_cards(self) -> None:
        # Nakia, Wakandan Operative stays exact with the unmodified default registry.
        default_reg = load_default_capability_registry()
        nakia_ir = compile_oracle_card(
            self.db.lookup("Nakia, Wakandan Operative"),
            capability_registry=default_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(nakia_ir.status, "exact")
        self.assertEqual(nakia_ir.material_residuals, ())

        mf_ir = compile_oracle_card(
            self.db.lookup("Mister Fantastic"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        mf_nodes = {n.node_id: n for n in mf_ir.faces[0].nodes}
        self.assertEqual(mf_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(mf_nodes["front:n1"].lowerable)
        self.assertEqual(mf_nodes["front:n2"].template_id, "fixed-typed-effect-step-trigger-v1")
        self.assertTrue(mf_nodes["front:n2"].lowerable)
        self.assertEqual(mf_nodes["front:n3"].template_id, "p2-sa-25-mister-fantastic-copy-twice-v1")
        self.assertFalse(mf_nodes["front:n3"].lowerable)

        ms_ir = compile_oracle_card(
            self.db.lookup("Moonstone, Harsh Mistress"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        ms_nodes = {n.node_id: n for n in ms_ir.faces[0].nodes}
        self.assertEqual(ms_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(ms_nodes["front:n1"].lowerable)
        self.assertEqual(ms_nodes["front:n2"].template_id, "p2-sa-25-moonstone-discard-impulse-v1")
        self.assertFalse(ms_nodes["front:n2"].lowerable)

        nyami_ir = compile_oracle_card(
            self.db.lookup("N'Yami-Class Mother Ship"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        nyami_nodes = {n.node_id: n for n in nyami_ir.faces[0].nodes}
        self.assertEqual(nyami_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(nyami_nodes["front:n1"].lowerable)
        self.assertEqual(nyami_nodes["front:n3"].template_id, "ordinary-crew-activation-v1")
        self.assertTrue(nyami_nodes["front:n3"].lowerable)
        self.assertEqual(nyami_nodes["front:n2"].template_id, "p2-sa-25-nyami-combat-look-top-v1")
        self.assertFalse(nyami_nodes["front:n2"].lowerable)

    def test_p2_wire_sa_25_fail_closed_without_caps_or_none(self) -> None:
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

    def test_p2_wire_sa_25_fragment_manifest_well_formed(self) -> None:
        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["wave"], "sa-25")
        self.assertEqual(fragment["status"], "ready-to-wire")
        cap_ids = {cap["id"] for cap in fragment["capabilities"]}
        expected_ids = {spec[1] for spec in _WIRED_CAP_SPECS}
        self.assertEqual(cap_ids, expected_ids)
        for cap in fragment["capabilities"]:
            self.assertEqual(cap["status"], "ready-to-wire")
            self.assertEqual(cap["blockers"], [])
            self.assertTrue(cap["tests"])


class P2WireSA25RulesTests(unittest.TestCase):
    def test_p2_wire_sa_25_ruling_mbaku_monarch_triggers(self) -> None:
        res_ok = resolve_mbaku_end_step_trigger(
            current_monarch=None,
            controller="p1",
            target_opponent="p2",
            legal_opponents=("p2", "p3"),
        )
        self.assertTrue(res_ok.triggered)
        self.assertEqual(res_ok.new_monarch, "p2")

        res_has_monarch = resolve_mbaku_end_step_trigger(
            current_monarch="p3",
            controller="p1",
            target_opponent="p2",
            legal_opponents=("p2", "p3"),
        )
        self.assertFalse(res_has_monarch.triggered)
        self.assertEqual(res_has_monarch.new_monarch, "p3")

        with self.assertRaises(ValueError):
            resolve_mbaku_end_step_trigger(
                current_monarch=None,
                controller="p1",
                target_opponent="p1",
                legal_opponents=("p2", "p3"),
            )

        # Opponents' creatures attacking another opponent who is the monarch still trigger.
        atk_ok = resolve_mbaku_attack_trigger(
            controller="p1",
            defending_player="p2",
            current_monarch="p2",
            attacking_creature_id="c9",
        )
        self.assertTrue(atk_ok.triggered)
        self.assertEqual((atk_ok.power_delta, atk_ok.toughness_delta), (1, 1))
        self.assertEqual(atk_ok.granted_keywords, ("trample",))

        atk_self = resolve_mbaku_attack_trigger(
            controller="p1",
            defending_player="p1",
            current_monarch="p1",
            attacking_creature_id="c9",
        )
        self.assertFalse(atk_self.triggered)

    def test_p2_wire_sa_25_ruling_mister_fantastic_copy_twice(self) -> None:
        trig = {
            "ability_id": "t1",
            "kind": "triggered_ability",
            "controller": "p1",
            "targets": ("c1",),
        }
        copied = resolve_mister_fantastic_copy_ability(
            controller="p1",
            target_ability=trig,
            new_targets_list=(("c2",), None),
        )
        self.assertEqual(copied.copied_count, 2)
        self.assertEqual(copied.copies[0].targets, ("c2",))
        self.assertEqual(copied.copies[1].targets, ("c1",))

        with self.assertRaises(ValueError):
            resolve_mister_fantastic_copy_ability(
                controller="p1",
                target_ability={**trig, "kind": "activated_ability"},
            )
        with self.assertRaises(ValueError):
            resolve_mister_fantastic_copy_ability(
                controller="p1",
                target_ability={**trig, "controller": "p2"},
            )

    def test_p2_wire_sa_25_ruling_molecule_man_miracle(self) -> None:
        spell = {"type_line": "Sorcery"}
        land = {"type_line": "Basic Land — Island"}
        self.assertTrue(
            molecule_man_grants_miracle(spell, controller="p1", owner="p1", zone="hand")
        )
        self.assertFalse(
            molecule_man_grants_miracle(land, controller="p1", owner="p1", zone="hand")
        )
        self.assertFalse(
            molecule_man_grants_miracle(spell, controller="p1", owner="p1", zone="library")
        )
        self.assertEqual(
            molecule_man_miracle_cost(
                spell, controller="p1", owner="p1", zone="hand", cards_drawn_this_turn=1
            ),
            "{0}",
        )
        self.assertIsNone(
            molecule_man_miracle_cost(
                spell, controller="p1", owner="p1", zone="hand", cards_drawn_this_turn=2
            )
        )

    def test_p2_wire_sa_25_ruling_moonstone_discard_impulse(self) -> None:
        own_turn = resolve_moonstone_discard_trigger(
            controller="p1",
            discarded_card_id="g1",
            graveyard_ids=("g1", "g2"),
            choose_exile=True,
            active_player="p1",
        )
        self.assertTrue(own_turn.play_permission_granted)
        self.assertEqual(own_turn.exiled_card_id, "g1")
        self.assertEqual(own_turn.remaining_controller_end_steps, 2)

        opp_turn = resolve_moonstone_discard_trigger(
            controller="p1",
            discarded_card_id="g1",
            graveyard_ids=("g1",),
            choose_exile=True,
            active_player="p2",
        )
        self.assertTrue(opp_turn.play_permission_granted)
        self.assertEqual(opp_turn.remaining_controller_end_steps, 1)

        gone = resolve_moonstone_discard_trigger(
            controller="p1",
            discarded_card_id="g1",
            graveyard_ids=("g2",),
            choose_exile=True,
            active_player="p1",
        )
        self.assertFalse(gone.play_permission_granted)
        self.assertIsNone(gone.exiled_card_id)

    def test_p2_wire_sa_25_ruling_nyami_look_top_card(self) -> None:
        perm = {"object_id": "top1", "type_line": "Artifact Creature — Construct"}
        inst = {"object_id": "top2", "type_line": "Instant"}

        put_bf = resolve_nyami_combat_damage_trigger(
            library_top_to_bottom=(perm, inst),
            put_onto_battlefield=True,
        )
        self.assertEqual(put_bf.destination, "battlefield")
        self.assertEqual(put_bf.looked_card_id, "top1")
        self.assertEqual(put_bf.remaining_library_ids, ("top2",))

        declined = resolve_nyami_combat_damage_trigger(
            library_top_to_bottom=(perm, inst),
            put_onto_battlefield=False,
        )
        self.assertEqual(declined.destination, "hand")

        nonperm = resolve_nyami_combat_damage_trigger(
            library_top_to_bottom=(inst,),
            put_onto_battlefield=True,
        )
        self.assertEqual(nonperm.destination, "hand")
