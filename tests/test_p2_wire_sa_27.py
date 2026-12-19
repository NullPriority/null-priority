from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
PUPPET_MASTER_CAPABILITY = 'trigger.combat_damage_opponent.one_or_more_goaded_create_treasure'
PUPPET_MASTER_CAPS: tuple[str, ...] = ('combat.goad.fixed_instruction', 'trigger.combat_damage_opponent.one_or_more_goaded_create_treasure', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
RESCUE_PEPPER_POTTS_CAPABILITY = 'trigger.etb.bounce_up_to_one_other_artifact_or_creature_counter_if_artifact'
RESCUE_PEPPER_POTTS_CAPS: tuple[str, ...] = ('trigger.etb.bounce_up_to_one_other_artifact_or_creature_counter_if_artifact', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
SCARLET_WITCH_CAPABILITY = 'trigger.combat_damage_player.exile_top_two_face_down_cast_hero_or_noncreature_free'
SCARLET_WITCH_CAPS: tuple[str, ...] = ('trigger.combat_damage_player.exile_top_two_face_down_cast_hero_or_noncreature_free', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'zone.exile.linked_library_face_down')
SHANG_CHI_DRAW_COUNTER_CAPABILITY = 'trigger.draw.put_plus1_counter_on_self'
SHANG_CHI_DRAW_COUNTER_CAPS: tuple[str, ...] = ('trigger.draw.put_plus1_counter_on_self', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
SHANG_CHI_TENTH_COUNTER_CAPABILITY = 'trigger.tenth_plus1_counter.draw_five_gain_five'
SHANG_CHI_TENTH_COUNTER_CAPS: tuple[str, ...] = ('trigger.event.normalized_public_action', 'trigger.placement.apnap', 'trigger.tenth_plus1_counter.draw_five_gain_five')
SHE_HULK_BLOCKED_CAPABILITY = 'trigger.hero_becomes_blocked.plus1_counters_per_blocker'
SHE_HULK_BLOCKED_CAPS: tuple[str, ...] = ('combat.damage.assignment.trample', 'trigger.event.normalized_public_action', 'trigger.hero_becomes_blocked.plus1_counters_per_blocker', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_27 import (
    ALREADY_EXACT_CARDS,
    FAMILY_CARDS,
    resolve_puppet_master_goaded_damage_trigger,
    resolve_rescue_etb_trigger,
    resolve_scarlet_witch_combat_damage_trigger,
    resolve_shang_chi_draw_trigger,
    resolve_shang_chi_tenth_counter_trigger,
    resolve_she_hulk_blocked_trigger,
)

_PINNED_DB = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_27_capabilities.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Puppet Master, String Puller",
        PUPPET_MASTER_CAPABILITY,
        tuple(c for c in PUPPET_MASTER_CAPS if c != PUPPET_MASTER_CAPABILITY),
    ),
    (
        "Rescue, Pepper Potts",
        RESCUE_PEPPER_POTTS_CAPABILITY,
        tuple(c for c in RESCUE_PEPPER_POTTS_CAPS if c != RESCUE_PEPPER_POTTS_CAPABILITY),
    ),
    (
        "Scarlet Witch, Chaotic Avenger",
        SCARLET_WITCH_CAPABILITY,
        tuple(c for c in SCARLET_WITCH_CAPS if c != SCARLET_WITCH_CAPABILITY),
    ),
    (
        "Shang-Chi and the Ten Rings",
        SHANG_CHI_DRAW_COUNTER_CAPABILITY,
        tuple(c for c in SHANG_CHI_DRAW_COUNTER_CAPS if c != SHANG_CHI_DRAW_COUNTER_CAPABILITY),
    ),
    (
        "Shang-Chi and the Ten Rings",
        SHANG_CHI_TENTH_COUNTER_CAPABILITY,
        tuple(c for c in SHANG_CHI_TENTH_COUNTER_CAPS if c != SHANG_CHI_TENTH_COUNTER_CAPABILITY),
    ),
    (
        "She-Hulk, Wallbreaker",
        SHE_HULK_BLOCKED_CAPABILITY,
        tuple(c for c in SHE_HULK_BLOCKED_CAPS if c != SHE_HULK_BLOCKED_CAPABILITY),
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
                "official_rules": ["603.2", "608.2c"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_27",
                    "quorune.rules.p2_sa_27",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-27 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-27 clause"],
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
                "positive_tests": ["test_p2_wire_sa_27_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_27_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_27_preserves_exact_nodes_and_cards"],
                "multiplayer_tests": ["test_p2_wire_sa_27_ruling_puppet_master_goaded_damage"],
                "privacy_tests": ["test_p2_wire_sa_27_ruling_scarlet_witch_face_down_exile"],
                "replay_tests": ["test_p2_wire_sa_27_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_27.",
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


class P2WireSA27CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_27_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_sa_27"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))
        for exact_card in ALREADY_EXACT_CARDS:
            self.assertNotIn(exact_card, claimed)

    def test_p2_wire_sa_27_all_cards_exact_with_caps(self) -> None:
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

    def test_p2_wire_sa_27_preserves_exact_nodes_and_cards(self) -> None:
        default_reg = load_default_capability_registry()
        recurring_ir = compile_oracle_card(
            self.db.lookup("Recurring Insight"),
            capability_registry=default_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(recurring_ir.status, "exact")
        self.assertEqual(recurring_ir.material_residuals, ())

        puppet_ir = compile_oracle_card(
            self.db.lookup("Puppet Master, String Puller"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(
            puppet_ir.faces[0].nodes[0].template_id,
            "fixed-typed-effect-public-attack-trigger-v1",
        )
        self.assertTrue(puppet_ir.faces[0].nodes[0].lowerable)

        rescue_ir = compile_oracle_card(
            self.db.lookup("Rescue, Pepper Potts"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(
            rescue_ir.faces[0].nodes[0].template_id,
            "printed-flash-cast-permission-v1",
        )
        self.assertEqual(
            rescue_ir.faces[0].nodes[1].template_id,
            "printed-keyword-list-v1",
        )

        she_hulk_ir = compile_oracle_card(
            self.db.lookup("She-Hulk, Wallbreaker"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(
            she_hulk_ir.faces[0].nodes[1].template_id,
            "continuous-fixed-query-keyword-grant-v2",
        )
        self.assertTrue(she_hulk_ir.faces[0].nodes[1].lowerable)

    def test_p2_wire_sa_27_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, cap=cap_id):
                record = self.db.lookup(card_name)
                reg_missing = _registry_without_cap(cap_id)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=reg_missing,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_missing.status, "exact")
                missing_blockers = {
                    b for res in ir_missing.material_residuals for b in res.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", missing_blockers)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                none_blockers = {
                    b for res in ir_none.material_residuals for b in res.blockers
                }
                self.assertIn(f"capability:{cap_id}", none_blockers)

    def test_p2_wire_sa_27_fragment_metadata(self) -> None:
        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["wave"], "sa-27")
        self.assertEqual(fragment["status"], "ready-to-wire")
        self.assertEqual(len(fragment["capabilities"]), 6)
        for entry in fragment["capabilities"]:
            self.assertEqual(entry["status"], "ready-to-wire")
            self.assertEqual(entry["blockers"], [])
            self.assertTrue(entry["official_rules"])
            self.assertTrue(entry["tests"])


class P2WireSA27RulesTests(unittest.TestCase):
    def test_p2_wire_sa_27_ruling_puppet_master_goaded_damage(self) -> None:
        res = resolve_puppet_master_goaded_damage_trigger(
            controller="p1",
            legal_opponents=("p2", "p3"),
            damage_events=(
                {"is_combat": True, "is_goaded": True, "amount": 2, "recipient": "p2"},
                {"is_combat": True, "is_goaded": True, "amount": 3, "recipient": "p2"},
                {"is_combat": True, "is_goaded": True, "amount": 1, "recipient": "p3"},
                {"is_combat": False, "is_goaded": True, "amount": 4, "recipient": "p3"},
                {"is_combat": True, "is_goaded": False, "amount": 5, "recipient": "p2"},
                {"is_combat": True, "is_goaded": True, "amount": 2, "recipient": "p1"},
            ),
        )
        self.assertTrue(res.triggered)
        self.assertEqual(res.treasure_count, 2)
        self.assertEqual(res.damaged_opponents, ("p2", "p3"))

        empty = resolve_puppet_master_goaded_damage_trigger(
            controller="p1",
            legal_opponents=("p2",),
            damage_events=(
                {"is_combat": True, "is_goaded": False, "amount": 4, "recipient": "p2"},
            ),
        )
        self.assertFalse(empty.triggered)
        self.assertEqual(empty.treasure_count, 0)

    def test_p2_wire_sa_27_ruling_rescue_etb_bounce(self) -> None:
        declined = resolve_rescue_etb_trigger(
            controller="p1",
            source_ref="rescue-1",
            target=None,
        )
        self.assertFalse(declined.returned)
        self.assertEqual(declined.counters_added, 0)

        bounced_artifact = resolve_rescue_etb_trigger(
            controller="p1",
            source_ref="rescue-1",
            target={"ref": "sol-ring", "controller": "p1", "type_line": "Artifact"},
        )
        self.assertTrue(bounced_artifact.returned)
        self.assertEqual(bounced_artifact.counters_added, 1)

        bounced_creature = resolve_rescue_etb_trigger(
            controller="p1",
            source_ref="rescue-1",
            target={"ref": "bear-1", "controller": "p1", "type_line": "Creature — Bear"},
        )
        self.assertTrue(bounced_creature.returned)
        self.assertEqual(bounced_creature.counters_added, 0)

        bounced_artifact_creature = resolve_rescue_etb_trigger(
            controller="p1",
            source_ref="rescue-1",
            target={"ref": "myr-1", "controller": "p1", "type_line": "Artifact Creature — Myr"},
        )
        self.assertEqual(bounced_artifact_creature.counters_added, 1)

        illegal = resolve_rescue_etb_trigger(
            controller="p1",
            source_ref="rescue-1",
            target={"ref": "sol-ring", "controller": "p1", "type_line": "Artifact"},
            target_still_legal=False,
        )
        self.assertFalse(illegal.returned)
        self.assertEqual(illegal.counters_added, 0)

        with self.assertRaises(ValueError):
            resolve_rescue_etb_trigger(
                controller="p1",
                source_ref="rescue-1",
                target={"ref": "rescue-1", "controller": "p1", "type_line": "Artifact Creature — Human Hero"},
            )

    def test_p2_wire_sa_27_ruling_scarlet_witch_face_down_exile(self) -> None:
        res = resolve_scarlet_witch_combat_damage_trigger(
            library_top=(
                {"ref": "c1", "type_line": "Creature — Human Hero"},
                {"ref": "c2", "type_line": "Creature — Bear"},
            ),
            previously_exiled=(
                {"ref": "old-spell", "type_line": "Sorcery", "face_down": True},
            ),
            cast_ref="c1",
        )
        self.assertEqual(len(res.newly_exiled), 2)
        self.assertTrue(all(card["face_down"] for card in res.newly_exiled))
        self.assertTrue(res.free_cast)
        self.assertEqual(res.cast_card["ref"], "c1")
        self.assertEqual(len(res.linked_exile_pool), 2)

        with self.assertRaises(ValueError):
            resolve_scarlet_witch_combat_damage_trigger(
                library_top=({"ref": "bear", "type_line": "Creature — Bear"},),
                cast_ref="bear",
            )

    def test_p2_wire_sa_27_ruling_shang_chi_counters(self) -> None:
        d9 = resolve_shang_chi_draw_trigger(current_counters=8, cards_drawn=1)
        self.assertEqual(d9.new_counters, 9)
        self.assertFalse(d9.reached_tenth)

        d10 = resolve_shang_chi_draw_trigger(current_counters=9, cards_drawn=1)
        self.assertEqual(d10.new_counters, 10)
        self.assertTrue(d10.reached_tenth)

        t_hit = resolve_shang_chi_tenth_counter_trigger(previous_counters=9, new_counters=10)
        self.assertTrue(t_hit.triggered)
        self.assertEqual((t_hit.cards_drawn, t_hit.life_gained), (5, 5))

        t_skip = resolve_shang_chi_tenth_counter_trigger(previous_counters=9, new_counters=11)
        self.assertTrue(t_skip.triggered)

        t_miss = resolve_shang_chi_tenth_counter_trigger(previous_counters=10, new_counters=11)
        self.assertFalse(t_miss.triggered)
        self.assertEqual((t_miss.cards_drawn, t_miss.life_gained), (0, 0))

    def test_p2_wire_sa_27_ruling_she_hulk_hero_blocked(self) -> None:
        res = resolve_she_hulk_blocked_trigger(
            controller="p1",
            attacking_creature={"controller": "p1", "type_line": "Creature — Gamma Hero"},
            blocker_count=3,
        )
        self.assertTrue(res.triggered)
        self.assertEqual(res.counters_added, 3)

        non_hero = resolve_she_hulk_blocked_trigger(
            controller="p1",
            attacking_creature={"controller": "p1", "type_line": "Creature — Bear"},
            blocker_count=2,
        )
        self.assertFalse(non_hero.triggered)
        self.assertEqual(non_hero.counters_added, 0)

        unblocked = resolve_she_hulk_blocked_trigger(
            controller="p1",
            attacking_creature={"controller": "p1", "type_line": "Creature — Gamma Hero"},
            blocker_count=0,
        )
        self.assertFalse(unblocked.triggered)
