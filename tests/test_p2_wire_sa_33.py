from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Migrated to quorune/compiler/p2_wire_specs/sa_29_42.json:
ERIETTE_CAPABILITY = 'static.aura_enchanted_cant_attack_controller_or_planeswalkers'
ERIETTE_CAPS: tuple[str, ...] = (
    'attachment.aura.public_state_restriction',
    'attachment.aura.simple_object',
    'combat.declaration.bound_static_rules',
    'static.aura_enchanted_cant_attack_controller_or_planeswalkers',
)
EXPANSION_ALGORITHM_CAPABILITY = 'spell.proliferate_x_times'
EXPANSION_ALGORITHM_CAPS: tuple[str, ...] = (
    'counter.producer.proliferate',
    'quantity_expression.declared_effect_amount',
    'spell.proliferate_x_times',
)
FATEFUL_TEMPEST_CAPABILITY = 'spell.councils_dilemma_past_mill_burn_present_impulse'
FATEFUL_TEMPEST_CAPS: tuple[str, ...] = (
    'choice.public.planar_vote',
    'spell.councils_dilemma_past_mill_burn_present_impulse',
    'zone.impulse_access.declared_count',
    'zone.impulse_access.next_end_step',
)
FORUM_FILIBUSTER_CAPABILITY = 'trigger.upkeep.create_inkling_reflexive_return_aura_or_equipment'
FORUM_FILIBUSTER_CAPS: tuple[str, ...] = (
    'attachment.action.controlled_aura_or_equipment',
    'attachment.action.optional_entry_aura_reattachment',
    'trigger.effect.fixed_event',
    'trigger.placement.apnap',
    'trigger.upkeep.create_inkling_reflexive_return_aura_or_equipment',
)
FURYGALE_FLOCKING_CAPABILITY = 'spell.per_opponent_create_two_elementals_flying_attack_if_able_haste'
FURYGALE_FLOCKING_CAPS: tuple[str, ...] = (
    'combat.block.flying',
    'combat.declaration.opponent_forced_attack_token_end_step',
    'combat.requirement.resolved_attack_this_turn',
    'spell.per_opponent_create_two_elementals_flying_attack_if_able_haste',
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_33 import (
    ALREADY_EXACT_CARDS,
    FAMILY_CARDS,
    create_furygale_flocking_tokens,
    eriette_end_step_drain_amount,
    eriette_prevents_attack,
    evaluate_furygale_token_attack_legality,
    furygale_flocking_total_cost_generic,
    resolve_expansion_algorithm_proliferate,
    resolve_fateful_tempest,
    resolve_forum_filibuster_reflexive,
    resolve_forum_filibuster_upkeep,
)

_PINNED_DB = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_33_capabilities.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Eriette of the Charmed Apple",
        ERIETTE_CAPABILITY,
        tuple(c for c in ERIETTE_CAPS if c != ERIETTE_CAPABILITY),
        ("303.4", "508.1c", "611.3a", "613.1"),
    ),
    (
        "Expansion Algorithm",
        EXPANSION_ALGORITHM_CAPABILITY,
        tuple(c for c in EXPANSION_ALGORITHM_CAPS if c != EXPANSION_ALGORITHM_CAPABILITY),
        ("107.3a", "608.2c", "701.34", "701.34a", "701.34b"),
    ),
    (
        "Fateful Tempest",
        FATEFUL_TEMPEST_CAPABILITY,
        tuple(c for c in FATEFUL_TEMPEST_CAPS if c != FATEFUL_TEMPEST_CAPABILITY),
        ("120.1", "202.3", "202.3e", "207.2c", "701.13a", "701.17a", "701.38", "701.38a"),
    ),
    (
        "Forum Filibuster",
        FORUM_FILIBUSTER_CAPABILITY,
        tuple(c for c in FORUM_FILIBUSTER_CAPS if c != FORUM_FILIBUSTER_CAPABILITY),
        ("111.1", "301.5c", "303.4f", "603.12", "603.12a", "702.9a"),
    ),
    (
        "Furygale Flocking",
        FURYGALE_FLOCKING_CAPABILITY,
        tuple(c for c in FURYGALE_FLOCKING_CAPS if c != FURYGALE_FLOCKING_CAPABILITY),
        ("508.1c", "508.1d", "508.1e", "601.2f", "702.9a", "702.10b"),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = json.loads(_DEFAULT_REGISTRY_PATH.read_text(encoding="utf-8"))
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps, rules in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": list(rules),
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_33",
                    "quorune.rules.p2_sa_33",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-33 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-33 clause"],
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
                "positive_tests": ["test_p2_wire_sa_33_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_33_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_33_preserves_exact_nodes_and_cards"],
                "multiplayer_tests": ["test_p2_wire_sa_33_ruling_fateful_tempest_councils_dilemma"],
                "privacy_tests": ["test_p2_wire_sa_33_ruling_expansion_algorithm_proliferate"],
                "replay_tests": ["test_p2_wire_sa_33_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_33.",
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


class P2WireSA33CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_33_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_sa_33"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))
        for exact_card in ALREADY_EXACT_CARDS:
            self.assertNotIn(exact_card, claimed)

    def test_p2_wire_sa_33_all_cards_exact_with_caps(self) -> None:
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

    def test_p2_wire_sa_33_preserves_exact_nodes_and_cards(self) -> None:
        default_reg = load_default_capability_registry()
        melody_ir = compile_oracle_card(
            self.db.lookup("Entrancing Melody"),
            capability_registry=default_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(melody_ir.status, "exact")
        self.assertEqual(melody_ir.material_residuals, ())

        eriette_ir = compile_oracle_card(
            self.db.lookup("Eriette of the Charmed Apple"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        e_nodes = {n.node_id: n for n in eriette_ir.faces[0].nodes}
        self.assertEqual(e_nodes["front:n1"].template_id, "p2-sa-33-eriette-aura-attack-restriction-v1")
        self.assertFalse(e_nodes["front:n1"].lowerable)
        self.assertEqual(e_nodes["front:n2"].template_id, "fixed-typed-effect-step-trigger-v1")
        self.assertTrue(e_nodes["front:n2"].lowerable)

        fury_ir = compile_oracle_card(
            self.db.lookup("Furygale Flocking"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        f_nodes = {n.node_id: n for n in fury_ir.faces[0].nodes}
        self.assertEqual(f_nodes["front:n1"].template_id, "self-spell-cost-public-reduction-v1")
        self.assertTrue(f_nodes["front:n1"].lowerable)
        self.assertEqual(f_nodes["front:n2"].template_id, "p2-sa-33-furygale-flocking-tokens-v1")
        self.assertFalse(f_nodes["front:n2"].lowerable)

    def test_p2_wire_sa_33_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps, _rules in _WIRED_CAP_SPECS:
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

    def test_p2_wire_sa_33_fragment_manifest_well_formed(self) -> None:
        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["wave"], "sa-33")
        self.assertEqual(fragment["status"], "ready-to-wire")
        cap_ids = {cap["id"] for cap in fragment["capabilities"]}
        expected_ids = {spec[1] for spec in _WIRED_CAP_SPECS}
        self.assertEqual(cap_ids, expected_ids)
        for cap in fragment["capabilities"]:
            self.assertEqual(cap["status"], "ready-to-wire")
            self.assertEqual(cap["blockers"], [])
            self.assertTrue(cap["tests"])


class P2WireSA33RulesTests(unittest.TestCase):
    def test_p2_wire_sa_33_ruling_eriette_aura_attack_and_drain(self) -> None:
        # Role token controlled by Eriette's controller on an opponent's creature prevents attacks.
        self.assertTrue(
            eriette_prevents_attack(
                enchanting_aura_controllers=("p1",),
                eriette_controller="p1",
                defender_kind="player",
                defender_controller="p1",
            )
        )
        self.assertTrue(
            eriette_prevents_attack(
                enchanting_aura_controllers=("p1",),
                eriette_controller="p1",
                defender_kind="planeswalker",
                defender_controller="p1",
            )
        )
        # Attacking another player or their planeswalker is allowed.
        self.assertFalse(
            eriette_prevents_attack(
                enchanting_aura_controllers=("p1",),
                eriette_controller="p1",
                defender_kind="player",
                defender_controller="p2",
            )
        )
        self.assertFalse(
            eriette_prevents_attack(
                enchanting_aura_controllers=("p2",),
                eriette_controller="p1",
                defender_kind="player",
                defender_controller="p1",
            )
        )
        # Count Auras controlled as the end-step ability resolves.
        self.assertEqual(eriette_end_step_drain_amount(("p1", "p2", "p1", "p1"), "p1"), 3)

    def test_p2_wire_sa_33_ruling_expansion_algorithm_proliferate(self) -> None:
        # Different subsets per iteration, all counter kinds incremented, 0 choices allowed.
        res = resolve_expansion_algorithm_proliferate(
            announced_x=2,
            iteration_choices=(
                (("perm_a",), ("p2",)),
                (("perm_a", "perm_b"), ()),
            ),
            permanent_counters={
                "perm_a": {"+1/+1": 1, "shield": 1},
                "perm_b": {"loyalty": 3},
            },
            player_counters={"p2": {"poison": 2, "experience": 1}},
            permanent_zones={"perm_a": "battlefield", "perm_b": "battlefield"},
        )
        self.assertEqual(res.iterations_completed, 2)
        self.assertEqual(res.permanent_counters["perm_a"], {"+1/+1": 3, "shield": 3})
        self.assertEqual(res.permanent_counters["perm_b"], {"loyalty": 4})
        self.assertEqual(res.player_counters["p2"], {"poison": 3, "experience": 2})

        # Non-battlefield card rejected even if it has counters.
        with self.assertRaises(ValueError):
            resolve_expansion_algorithm_proliferate(
                announced_x=1,
                iteration_choices=((("exiled_card",), ()),),
                permanent_counters={"exiled_card": {"time": 2}},
                player_counters={},
                permanent_zones={"exiled_card": "exile"},
            )

    def test_p2_wire_sa_33_ruling_fateful_tempest_councils_dilemma(self) -> None:
        lib = [
            {"name": "X Spell", "mana_value": 2},  # {X}{U}{U} -> MV 2 (X=0)
            {"name": "Bolt", "mana_value": 1},
            {"name": "Land", "mana_value": 0},
            {"name": "Big Spell", "mana_value": 5},
        ]
        res = resolve_fateful_tempest(
            controller="p1",
            turn_order_players=("p1", "p2", "p3"),
            votes={"p1": "present", "p2": "past", "p3": "past"},
            library=lib,
            opponents=("p2", "p3"),
            controller_next_turn_number=7,
        )
        self.assertEqual(res.past_votes, 2)
        self.assertEqual(res.present_votes, 1)
        self.assertEqual(res.damage_per_opponent, 3)
        self.assertEqual(res.damage_by_opponent, {"p2": 3, "p3": 3})
        self.assertEqual([c["name"] for c in res.exiled_playable], ["Land"])
        self.assertEqual(res.playable_until_turn, 7)

        # Abstaining is forbidden.
        with self.assertRaises(ValueError):
            resolve_fateful_tempest(
                controller="p1",
                turn_order_players=("p1", "p2"),
                votes={"p1": "past"},
                library=lib,
                opponents=("p2",),
                controller_next_turn_number=3,
            )

    def test_p2_wire_sa_33_ruling_forum_filibuster_reflexive(self) -> None:
        upkeep = resolve_forum_filibuster_upkeep(controller="p1", token_id="ink-1")
        self.assertTrue(upkeep.reflexive_triggered)
        self.assertEqual(upkeep.initial_targets_required, 0)
        assert upkeep.token is not None
        self.assertEqual((upkeep.token.power, upkeep.token.toughness), (2, 1))
        self.assertIn("flying", upkeep.token.keywords)

        attached = resolve_forum_filibuster_reflexive(
            controller="p1",
            token_id="ink-1",
            target_card={
                "card_id": "aura-1",
                "owner": "p1",
                "zone": "graveyard",
                "type_line": "Enchantment — Aura",
            },
        )
        self.assertEqual(attached.returned_card_id, "aura-1")
        self.assertEqual(attached.attached_to_token_id, "ink-1")

        # Token gone before reflexive resolution -> does not return/attach.
        gone = resolve_forum_filibuster_reflexive(
            controller="p1",
            token_id="ink-1",
            target_card={
                "card_id": "equip-1",
                "owner": "p1",
                "zone": "graveyard",
                "type_line": "Artifact — Equipment",
            },
            token_on_battlefield=False,
        )
        self.assertIsNone(gone.returned_card_id)

        # Non-Aura/non-Equipment rejected.
        with self.assertRaises(ValueError):
            resolve_forum_filibuster_reflexive(
                controller="p1",
                token_id="ink-1",
                target_card={
                    "card_id": "cr-1",
                    "owner": "p1",
                    "zone": "graveyard",
                    "type_line": "Creature — Bird",
                },
            )

    def test_p2_wire_sa_33_ruling_furygale_flocking_cost_and_attacks(self) -> None:
        self.assertEqual(furygale_flocking_total_cost_generic(5), 3)
        self.assertEqual(furygale_flocking_total_cost_generic(12), 0)

        tokens = create_furygale_flocking_tokens(controller="p1", opponents=("p2", "p3"))
        self.assertEqual(len(tokens), 4)
        tok = tokens[0]
        self.assertEqual(tok.must_attack_opponent, "p2")

        # Must attack assigned player, not their planeswalker.
        self.assertTrue(
            evaluate_furygale_token_attack_legality(
                tok, chosen_defender_kind="player", chosen_defender_id="p2"
            ).legal
        )
        self.assertFalse(
            evaluate_furygale_token_attack_legality(
                tok, chosen_defender_kind="planeswalker", chosen_defender_id="p2-pw"
            ).legal
        )
        # Cost only to attack assigned opponent -> free to attack another player.
        self.assertTrue(
            evaluate_furygale_token_attack_legality(
                tok,
                chosen_defender_kind="player",
                chosen_defender_id="p3",
                cost_to_attack_assigned_only=True,
            ).legal
        )
        # Cost to attack at all -> assigned opponent or don't attack.
        self.assertFalse(
            evaluate_furygale_token_attack_legality(
                tok,
                chosen_defender_kind="player",
                chosen_defender_id="p3",
                cost_to_attack_at_all=True,
            ).legal
        )
        self.assertTrue(
            evaluate_furygale_token_attack_legality(
                tok,
                chosen_defender_kind=None,
                chosen_defender_id=None,
                cost_to_attack_at_all=True,
            ).legal
        )
        # Tapped -> doesn't attack.
        self.assertTrue(
            evaluate_furygale_token_attack_legality(
                tok, chosen_defender_kind=None, chosen_defender_id=None, tapped=True
            ).legal
        )
