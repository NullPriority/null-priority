from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Migrated to quorune/compiler/p2_wire_specs/sa_29_42.json:
BURNING_CURIOSITY_CAPABILITY = 'spell.optional_blight_impulse_exile_play_until_next_turn'
BURNING_CURIOSITY_CAPS: tuple[str, ...] = (
    'casting.additional_cost.fixed_blight',
    'keyword_action.blight.fixed',
    'spell.optional_blight_impulse_exile_play_until_next_turn',
    'zone.impulse_access.declared_count',
)
CAVALIER_DIES_CAPABILITY = 'trigger.dies.may_exile_self_other_graveyard_card_to_top'
CAVALIER_DIES_CAPS: tuple[str, ...] = (
    'trigger.dies.may_exile_self_other_graveyard_card_to_top',
    'trigger.event.normalized_zone_change',
    'trigger.placement.apnap',
)
CAVALIER_ETB_CAPABILITY = 'trigger.etb.reveal_top_five_land_to_bf_rest_graveyard'
CAVALIER_ETB_CAPS: tuple[str, ...] = (
    'trigger.etb.reveal_top_five_land_to_bf_rest_graveyard',
    'trigger.event.normalized_zone_change',
    'trigger.placement.apnap',
)
SHELLSHOCK_CAPABILITY = 'spell.x_damage_per_opponent_creature_mutagen_tokens'
SHELLSHOCK_CAPS: tuple[str, ...] = (
    'spell.x_damage_per_opponent_creature_mutagen_tokens',
    'token.ability.fixed_mutagen',
)
SHREDDER_ATTACK_COPY_CAPABILITY = 'trigger.attack_player.myriad_nonlegendary_self_copy_end_combat_sac'
SHREDDER_ATTACK_COPY_CAPS: tuple[str, ...] = (
    'trigger.attack_player.myriad_nonlegendary_self_copy_end_combat_sac',
    'trigger.event.normalized_self_attack',
    'trigger.placement.apnap',
)
SPECIAL_MOVE_CAPABILITY = 'spell.modal_two_jump_kick_dash_attack_foot_toss'
SPECIAL_MOVE_CAPS: tuple[str, ...] = (
    'choice.modal.fixed_nonrepeating',
    'counter.producer.fixed_effect',
    'permanent.sacrifice.fixed_source',
    'spell.modal_two_jump_kick_dash_attack_foot_toss',
)
SWIFT_DEMISE_CAPABILITY = 'spell.damage_one_then_destroy_damaged_opponents_creatures'
SWIFT_DEMISE_CAPS: tuple[str, ...] = (
    'spell.damage_one_then_destroy_damaged_opponents_creatures',
    'trigger.event.normalized_damage',
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_40 import (
    ALREADY_EXACT_NODES,
    FAMILY_CARDS,
    MUTAGEN_TOKEN_SPEC,
    burning_curiosity_can_play_exiled_land,
    resolve_burning_curiosity_spell,
    resolve_cavalier_dies_trigger,
    resolve_cavalier_etb_trigger,
    resolve_shellshock_spell,
    resolve_shredder_attack_trigger,
    resolve_special_move_spell,
    resolve_swift_demise_spell,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_RULE_INDEX_PATH = Path(__file__).resolve().parent.parent / "rules" / "rule-index.json"
_FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_40_capabilities.json")

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Shellshock",
        SHELLSHOCK_CAPABILITY,
        tuple(c for c in SHELLSHOCK_CAPS if c != SHELLSHOCK_CAPABILITY),
    ),
    (
        "Shredder, Shadow Master",
        SHREDDER_ATTACK_COPY_CAPABILITY,
        tuple(c for c in SHREDDER_ATTACK_COPY_CAPS if c != SHREDDER_ATTACK_COPY_CAPABILITY),
    ),
    (
        "Special Move",
        SPECIAL_MOVE_CAPABILITY,
        tuple(c for c in SPECIAL_MOVE_CAPS if c != SPECIAL_MOVE_CAPABILITY),
    ),
    (
        "Swift Demise",
        SWIFT_DEMISE_CAPABILITY,
        tuple(c for c in SWIFT_DEMISE_CAPS if c != SWIFT_DEMISE_CAPABILITY),
    ),
    (
        "Burning Curiosity",
        BURNING_CURIOSITY_CAPABILITY,
        tuple(c for c in BURNING_CURIOSITY_CAPS if c != BURNING_CURIOSITY_CAPABILITY),
    ),
    (
        "Cavalier of Thorns",
        CAVALIER_ETB_CAPABILITY,
        tuple(c for c in CAVALIER_ETB_CAPS if c != CAVALIER_ETB_CAPABILITY),
    ),
    (
        "Cavalier of Thorns",
        CAVALIER_DIES_CAPABILITY,
        tuple(c for c in CAVALIER_DIES_CAPS if c != CAVALIER_DIES_CAPABILITY),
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
                "official_rules": ["603.2", "608.2c"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_40",
                    "quorune.rules.p2_sa_40",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-40 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-40 clause"],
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
                "positive_tests": ["test_p2_wire_sa_40_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_40_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_40_preserves_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_40_ruling_shellshock_and_shredder"],
                "privacy_tests": ["test_p2_wire_sa_40_ruling_burning_curiosity_and_cavalier"],
                "replay_tests": ["test_p2_wire_sa_40_generated_programs_contract"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_40.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _strip_with_dependents(
    caps: list[dict],
    target_ids: set[str],
) -> list[dict]:
    to_remove = set(target_ids)
    queue = list(target_ids)
    while queue:
        current = queue.pop()
        for entry in caps:
            entry_id = entry["id"]
            if entry_id not in to_remove and current in entry.get("dependencies", ()):
                to_remove.add(entry_id)
                queue.append(entry_id)
    return [entry for entry in caps if entry["id"] not in to_remove]


def _registry_without_caps(cap_ids: tuple[str, ...] | list[str] | set[str]) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    raw["capabilities"] = _strip_with_dependents(list(raw["capabilities"]), set(cap_ids))
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA40CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()
        cls.reg_without_caps = _registry_without_caps(
            tuple(cap_id for _card, cap_id, _deps in _WIRED_CAP_SPECS)
        )

    def test_p2_wire_sa_40_handlers_discovered(self) -> None:
        handlers = [h for h in discover_p2_face_handlers(refresh=True) if h.source == "p2_wire_sa_40"]
        covered = {name for h in handlers for name in h.face_names}
        self.assertEqual(covered, set(FAMILY_CARDS))

    def test_p2_wire_sa_40_all_cards_exact_with_caps(self) -> None:
        for name in FAMILY_CARDS:
            with self.subTest(card=name):
                record = self.db.lookup(name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_duel",
                )
                self.assertEqual(ir.status, "exact")
                self.assertTrue(all(face.exact for face in ir.faces))
                self.assertTrue(all(not face.residuals for face in ir.faces))

    def test_p2_wire_sa_40_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, cap=cap_id):
                record = self.db.lookup(card_name)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=self.reg_without_caps,
                    capability_profile="commander_duel",
                )
                blockers_missing = {
                    b for face in ir_missing.faces for r in face.residuals for b in r.blockers
                }
                self.assertFalse(all(face.exact for face in ir_missing.faces))
                self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_duel",
                )
                blockers_none = {
                    b for face in ir_none.faces for r in face.residuals for b in r.blockers
                }
                self.assertFalse(all(face.exact for face in ir_none.faces))
                self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_sa_40_preserves_exact_nodes(self) -> None:
        for card_name, node_ids in ALREADY_EXACT_NODES.items():
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                ir_with = compile_oracle_card(
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_duel",
                )
                ir_base = compile_oracle_card(
                    record,
                    capability_registry=self.reg_without_caps,
                    capability_profile="commander_duel",
                )
                for node_id in node_ids:
                    n_with = next(n for n in ir_with.faces[0].nodes if n.node_id == node_id)
                    n_base = next(n for n in ir_base.faces[0].nodes if n.node_id == node_id)
                    self.assertTrue(n_with.exact)
                    self.assertTrue(n_with.lowerable)
                    self.assertEqual(n_with.template_id, n_base.template_id)
                    self.assertEqual(n_with.effects, n_base.effects)

    def test_p2_wire_sa_40_generated_programs_contract(self) -> None:
        for name in FAMILY_CARDS:
            with self.subTest(card=name):
                record = self.db.lookup(name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_duel",
                )
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_duel",
                )
                if name in ALREADY_EXACT_NODES:
                    self.assertEqual(len(programs), 1)
                    self.assertEqual(programs[0].oracle_id, record.oracle_id)
                    self.assertTrue(programs[0].key)
                else:
                    self.assertEqual(list(programs), [])

    def test_p2_wire_sa_40_untrusted_cap_fails_closed(self) -> None:
        raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
        caps = _strip_with_dependents(list(raw["capabilities"]), {SHELLSHOCK_CAPABILITY})
        caps.append(
            {
                "id": SHELLSHOCK_CAPABILITY,
                "version": 1,
                "status": "implemented",
                "official_rules": ["111.10", "608.2b"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": ["token.ability.fixed_mutagen"],
                "implementation_components": ["quorune.compiler.p2_wire_sa_40"],
                "applicability": {
                    "summary": "Untrusted test entry.",
                    "inputs": ["shellshock"],
                    "outputs": ["blocked"],
                    "exclusions": ["all"],
                },
                "required_evidence": ["negative"],
                "positive_tests": [],
                "negative_tests": ["test_p2_wire_sa_40_untrusted_cap_fails_closed"],
                "interaction_tests": [],
                "multiplayer_tests": [],
                "privacy_tests": [],
                "replay_tests": [],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Untrusted capability test entry.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Untrusted capability test entry.",
            }
        )
        raw["capabilities"] = caps
        reg_untrusted = CapabilityRegistry(raw, _owns_document=True)
        reg_untrusted.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
        ir = compile_oracle_card(
            self.db.lookup("Shellshock"),
            capability_registry=reg_untrusted,
            capability_profile="commander_duel",
        )
        self.assertFalse(ir.faces[0].exact)
        blockers = {b for r in ir.faces[0].residuals for b in r.blockers}
        self.assertTrue(any(SHELLSHOCK_CAPABILITY in b for b in blockers))


class P2WireSA40RulesTests(unittest.TestCase):
    def test_p2_wire_sa_40_ruling_shellshock_and_shredder(self) -> None:
        # Shellshock 2026-01-27 ruling: all chosen targets illegal -> fizzles, 0 Mutagen tokens.
        fizzled = resolve_shellshock_spell(
            x_value=3,
            controller="p1",
            opponents=("p2", "p3"),
            chosen_targets={"p2": "c2", "p3": "c3"},
            legal_targets={},
        )
        self.assertTrue(fizzled.fizzled)
        self.assertEqual(fizzled.mutagen_tokens_created, 0)

        # Shellshock partial legality + damage prevention.
        partial = resolve_shellshock_spell(
            x_value=2,
            controller="p1",
            opponents=("p2", "p3"),
            chosen_targets={"p2": "c2", "p3": "c3"},
            legal_targets={"c2": "p2", "c3": "p3"},
            prevented_damage={"c3": 2},
        )
        self.assertTrue(partial.resolved)
        self.assertEqual(partial.damage_dealt, (("c2", 2),))
        self.assertEqual(partial.mutagen_tokens_created, 1)
        self.assertEqual(partial.token_spec["subtypes"], MUTAGEN_TOKEN_SPEC["subtypes"])

        # Shredder 2026-01-27 rulings: LKI, copy override, nonlegendary, never declared attacking.
        res_live = resolve_shredder_attack_trigger(
            controller="p1",
            defending_player="p2",
            opponents=("p2", "p3", "p4"),
            source_on_battlefield=True,
            current_copiable_values={
                "name": "Clone Target",
                "supertypes": ("Legendary",),
                "abilities": ("Whenever this creature deals combat damage...",),
            },
        )
        self.assertTrue(res_live.triggered)
        self.assertFalse(res_live.used_lki)
        self.assertEqual([t.defending_player for t in res_live.tokens], ["p3", "p4"])
        for tok in res_live.tokens:
            self.assertEqual(tok.copiable_name, "Clone Target")
            self.assertNotIn("Legendary", tok.copiable_supertypes)
            self.assertTrue(tok.tapped)
            self.assertTrue(tok.attacking)
            self.assertFalse(tok.declared_as_attacking)
            self.assertEqual(tok.delayed_trigger, "end_of_combat_sacrifice")

        res_lki = resolve_shredder_attack_trigger(
            controller="p1",
            defending_player="p2",
            opponents=("p2", "p3"),
            source_on_battlefield=False,
            current_copiable_values={},
            lki_copiable_values={
                "name": "Shredder, Shadow Master",
                "supertypes": ("Legendary",),
                "abilities": ("copy_ability",),
            },
        )
        self.assertTrue(res_lki.used_lki)
        self.assertEqual(res_lki.tokens[0].copiable_name, "Shredder, Shadow Master")

    def test_p2_wire_sa_40_ruling_special_move_and_swift_demise(self) -> None:
        sm = resolve_special_move_spell(
            chosen_modes=("foot_toss", "jump_kick"),
            controller="p1",
            jump_kick_target={"id": "a1", "type_line": "Artifact"},
            foot_toss_source={"id": "c1", "controller": "p1", "power": 4},
            foot_toss_target_id="p2",
        )
        self.assertEqual(sm.modes_in_order, ("jump_kick", "foot_toss"))
        self.assertEqual(sm.destroyed_artifact_id, "a1")
        self.assertEqual(sm.foot_toss_damage, ("c1", "p2", 4))
        self.assertEqual(sm.sacrificed_creature_id, "c1")

        with self.assertRaises(ValueError):
            resolve_special_move_spell(
                chosen_modes=("foot_toss", "jump_kick"),
                controller="p1",
                foot_toss_source={"id": "c1", "controller": "p1", "power": 4},
                foot_toss_target_id="c1",
            )

        sd = resolve_swift_demise_spell(
            controller="p1",
            target_creature_id="c2",
            legal_creatures={
                "c1": {"controller": "p1"},
                "c2": {"controller": "p2"},
                "c3": {"controller": "p3"},
            },
            damaged_this_turn=("c1", "c3"),
        )
        self.assertTrue(sd.resolved)
        self.assertEqual(sd.damage_dealt_to_target, 1)
        self.assertEqual(set(sd.destroyed_creature_ids), {"c2", "c3"})

        sd_fizzle = resolve_swift_demise_spell(
            controller="p1",
            target_creature_id="gone",
            legal_creatures={"c3": {"controller": "p3"}},
            damaged_this_turn=("c3",),
        )
        self.assertTrue(sd_fizzle.fizzled)
        self.assertEqual(sd_fizzle.destroyed_creature_ids, ())

    def test_p2_wire_sa_40_ruling_burning_curiosity_and_cavalier(self) -> None:
        # Burning Curiosity 2025-11-17 rulings: cannot blight without creature; 2 vs 3 exile; land timing.
        with self.assertRaises(ValueError):
            resolve_burning_curiosity_spell(
                pay_blight=True,
                controller="p1",
                controlled_creatures=(),
                blight_target_id="c1",
                library_top_first=("l1", "l2", "l3", "l4"),
            )

        bc_no = resolve_burning_curiosity_spell(
            pay_blight=False,
            controller="p1",
            controlled_creatures=(),
            blight_target_id=None,
            library_top_first=("l1", "l2", "l3", "l4"),
        )
        self.assertFalse(bc_no.blight_paid)
        self.assertEqual(bc_no.exiled_card_ids, ("l1", "l2"))

        bc_yes = resolve_burning_curiosity_spell(
            pay_blight=True,
            controller="p1",
            controlled_creatures=({"id": "c1", "controller": "p1", "toughness": 1},),
            blight_target_id="c1",
            library_top_first=("l1", "l2", "l3", "l4"),
        )
        self.assertTrue(bc_yes.blight_paid)
        self.assertEqual(bc_yes.minus_counters_added, 1)
        self.assertEqual(bc_yes.exiled_card_ids, ("l1", "l2", "l3"))
        self.assertTrue(
            burning_curiosity_can_play_exiled_land(
                is_controllers_turn=True,
                is_main_phase=True,
                stack_empty=True,
                land_plays_remaining=1,
            )
        )
        self.assertFalse(
            burning_curiosity_can_play_exiled_land(
                is_controllers_turn=True,
                is_main_phase=True,
                stack_empty=False,
                land_plays_remaining=1,
            )
        )

        # Cavalier of Thorns ETB + Dies.
        etb = resolve_cavalier_etb_trigger(
            library_top_first=(
                {"id": "k1", "type_line": "Basic Land — Forest"},
                {"id": "k2", "type_line": "Creature — Elf"},
                {"id": "k3", "type_line": "Instant"},
                {"id": "k4", "type_line": "Artifact"},
                {"id": "k5", "type_line": "Land"},
                {"id": "k6", "type_line": "Sorcery"},
            ),
            chosen_land_id="k1",
        )
        self.assertEqual(etb.land_to_battlefield_id, "k1")
        self.assertEqual(etb.cards_to_graveyard_ids, ("k2", "k3", "k4", "k5"))
        self.assertEqual(etb.remaining_library_ids, ("k6",))

        dies = resolve_cavalier_dies_trigger(
            self_card_id="cav",
            choose_exile_self=True,
            target_graveyard_card_id="g1",
            graveyard_card_ids=("cav", "g1"),
        )
        self.assertTrue(dies.exiled_self)
        self.assertEqual(dies.returned_to_top_id, "g1")

        with self.assertRaises(ValueError):
            resolve_cavalier_dies_trigger(
                self_card_id="cav",
                choose_exile_self=True,
                target_graveyard_card_id="cav",
                graveyard_card_ids=("cav", "g1"),
            )

    def test_p2_wire_sa_40_fragment_consistency(self) -> None:
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["status"], "ready-to-wire")
        reg = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
        trusted = {c["id"] for c in reg["capabilities"] if c.get("status") == "trusted"}
        same_frag = {c["id"] for c in frag["capabilities"]}
        ri = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        rule_ids = {r["rule_id"] for r in ri["rules"]}

        for cap in frag["capabilities"]:
            self.assertEqual(cap["status"], "ready-to-wire")
            self.assertEqual(cap["blockers"], [])
            for dep in cap["dependencies"]:
                self.assertIn(dep, trusted | same_frag)
            for rid in cap["official_rules"]:
                self.assertIn(rid, rule_ids)
            for tid in cap["tests"]:
                self.assertIn(".test_p2_wire_sa_40_", tid)
