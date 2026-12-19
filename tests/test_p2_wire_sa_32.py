from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Migrated to quorune/compiler/p2_wire_specs/sa_29_42.json:
AUGUSTA_CAPABILITY = 'trigger.attack.each_player_exile_gy_reflexive_nonland_counters'
AUGUSTA_CAPS: tuple[str, ...] = (
    'trigger.attack.each_player_exile_gy_reflexive_nonland_counters',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
BRAINGEYSER_CAPABILITY = 'spell.draw.target_player_x_cards'
BRAINGEYSER_CAPS: tuple[str, ...] = (
    'spell.draw.target_player_x_cards',
)
BRASS_INFINISCOPE_CAPABILITY = 'mana.activated.colorless_two_delayed_next_x_spell_draw_half_x_life'
BRASS_INFINISCOPE_CAPS: tuple[str, ...] = (
    'mana.activated.colorless_two_delayed_next_x_spell_draw_half_x_life',
    'mana.activated.fixed_output',
    'trigger.event.first_x_cost_spell_cast',
    'trigger.placement.apnap',
)
CHANGING_LOYALTY_CAPABILITY = 'casting.additional_cost.replicate_fixed_mana_aura'
CHANGING_LOYALTY_CAPS: tuple[str, ...] = (
    'casting.additional_cost.replicate_fixed_mana',
    'casting.additional_cost.replicate_fixed_mana_aura',
    'trigger.placement.apnap',
)
DIRGUR_FOCUSMAGE_CAPABILITY = 'trigger.spell_cast.hand_mv5_instant_sorcery_becomes_prepared'
DIRGUR_FOCUSMAGE_CAPS: tuple[str, ...] = (
    'casting.cost.modifier.fixed_query',
    'trigger.event.normalized_spell_cast',
    'trigger.placement.apnap',
    'trigger.spell_cast.hand_mv5_instant_sorcery_becomes_prepared',
)
GROVES_BOUNTY_CAPABILITY = 'spell.adventure.distribute_x_plus1_counters_controlled'
GROVES_BOUNTY_CAPS: tuple[str, ...] = (
    'casting.lifecycle.adventure',
    'spell.adventure.distribute_x_plus1_counters_controlled',
)
TURN_STONES_CAPABILITY = 'spell.token.each_opponent_pest_death_gain_life'
TURN_STONES_CAPS: tuple[str, ...] = (
    'life.gain.fixed_public_scope',
    'spell.token.each_opponent_pest_death_gain_life',
    'token.creation.fixed_distributed',
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_32 import (
    ALREADY_EXACT_FACES,
    FAMILY_CARDS,
    RESIDUAL_FACES,
    braingeyser_draw_amount,
    resolve_augusta_attack_exile,
    resolve_brass_infiniscope_activation,
    resolve_changing_loyalty_replicate,
    resolve_dirgur_focusmage_prepare_trigger,
    resolve_groves_bounty_distribution,
    resolve_turn_stones_pest_tokens,
)

_PINNED_DB = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_RULE_INDEX_PATH = (
    Path(__file__).resolve().parent.parent / "rules" / "rule-index.json"
)
_FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_32_capabilities.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Augusta, Order Returned",
        AUGUSTA_CAPABILITY,
        tuple(c for c in AUGUSTA_CAPS if c != AUGUSTA_CAPABILITY),
    ),
    (
        "Brass Infiniscope",
        BRASS_INFINISCOPE_CAPABILITY,
        tuple(c for c in BRASS_INFINISCOPE_CAPS if c != BRASS_INFINISCOPE_CAPABILITY),
    ),
    (
        "Changing Loyalty",
        CHANGING_LOYALTY_CAPABILITY,
        tuple(c for c in CHANGING_LOYALTY_CAPS if c != CHANGING_LOYALTY_CAPABILITY),
    ),
    (
        "Dirgur Focusmage // Braingeyser",
        DIRGUR_FOCUSMAGE_CAPABILITY,
        tuple(c for c in DIRGUR_FOCUSMAGE_CAPS if c != DIRGUR_FOCUSMAGE_CAPABILITY),
    ),
    (
        "Dirgur Focusmage // Braingeyser",
        BRAINGEYSER_CAPABILITY,
        tuple(c for c in BRAINGEYSER_CAPS if c != BRAINGEYSER_CAPABILITY),
    ),
    (
        "Eccentric Pestfinder // Turn Stones",
        TURN_STONES_CAPABILITY,
        tuple(c for c in TURN_STONES_CAPS if c != TURN_STONES_CAPABILITY),
    ),
    (
        "Elusive Otter // Grove's Bounty",
        GROVES_BOUNTY_CAPABILITY,
        tuple(c for c in GROVES_BOUNTY_CAPS if c != GROVES_BOUNTY_CAPABILITY),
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
                    "quorune.compiler.p2_wire_sa_32",
                    "quorune.rules.p2_sa_32",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-32 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-32 clause"],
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
                "positive_tests": ["test_p2_wire_sa_32_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_32_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_32_preserves_exact_nodes_and_faces"],
                "multiplayer_tests": ["test_p2_wire_sa_32_ruling_augusta_apnap_and_reflexive"],
                "privacy_tests": ["test_p2_wire_sa_32_ruling_augusta_apnap_and_reflexive"],
                "replay_tests": ["test_p2_wire_sa_32_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_32.",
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


class P2WireSA32CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_32_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_sa_32"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(RESIDUAL_FACES))
        for exact_face in ALREADY_EXACT_FACES:
            self.assertNotIn(exact_face, claimed)

    def test_p2_wire_sa_32_all_cards_exact_with_caps(self) -> None:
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

    def test_p2_wire_sa_32_preserves_exact_nodes_and_faces(self) -> None:
        aug_ir = compile_oracle_card(
            self.db.lookup("Augusta, Order Returned"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        aug_nodes = {n.node_id: n for n in aug_ir.faces[0].nodes}
        self.assertEqual(aug_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(aug_nodes["front:n1"].lowerable)
        self.assertEqual(aug_nodes["front:n2"].template_id, "p2-sa-32-augusta-attack-exile-reflexive-v1")
        self.assertFalse(aug_nodes["front:n2"].lowerable)

        cl_ir = compile_oracle_card(
            self.db.lookup("Changing Loyalty"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        cl_nodes = {n.node_id: n for n in cl_ir.faces[0].nodes}
        self.assertEqual(cl_nodes["front:n1:flash"].template_id, "printed-flash-cast-permission-v1")
        self.assertTrue(cl_nodes["front:n1:flash"].lowerable)
        self.assertEqual(cl_nodes["front:n2"].template_id, "p2-sa-32-changing-loyalty-replicate-aura-v1")
        self.assertFalse(cl_nodes["front:n2"].lowerable)
        self.assertEqual(cl_nodes["front:n3"].template_id, "printed-keyword-list-v1")
        self.assertTrue(cl_nodes["front:n3"].lowerable)
        self.assertEqual(cl_nodes["front:n4"].template_id, "fixed-typed-effect-public-zone-trigger-v1")
        self.assertTrue(cl_nodes["front:n4"].lowerable)

        df_ir = compile_oracle_card(
            self.db.lookup("Dirgur Focusmage // Braingeyser"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        df_front = {n.node_id: n for n in df_ir.faces[0].nodes}
        self.assertEqual(df_front["Dirgur Focusmage:n1"].template_id, "public-fixed-spell-cost-modifier-v1")
        self.assertTrue(df_front["Dirgur Focusmage:n1"].lowerable)
        self.assertEqual(df_front["Dirgur Focusmage:n2"].template_id, "p2-sa-32-dirgur-focusmage-prepare-trigger-v1")
        self.assertFalse(df_front["Dirgur Focusmage:n2"].lowerable)

        ep_ir = compile_oracle_card(
            self.db.lookup("Eccentric Pestfinder // Turn Stones"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertTrue(ep_ir.faces[0].exact)
        self.assertEqual(ep_ir.faces[0].face_name, "Eccentric Pestfinder")
        self.assertTrue(all(n.lowerable for n in ep_ir.faces[0].nodes))

        eo_ir = compile_oracle_card(
            self.db.lookup("Elusive Otter // Grove's Bounty"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertTrue(eo_ir.faces[0].exact)
        self.assertEqual(eo_ir.faces[0].face_name, "Elusive Otter")
        self.assertTrue(all(n.lowerable for n in eo_ir.faces[0].nodes))

    def test_p2_wire_sa_32_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _ in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, cap=cap_id):
                record = self.db.lookup(card_name)
                reg_missing = _registry_without_cap(cap_id)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=reg_missing,
                    capability_profile="commander_review",
                )
                blockers_missing = {
                    b for r in ir_missing.material_residuals for b in r.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                blockers_none = {
                    b for r in ir_none.material_residuals for b in r.blockers
                }
                self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_sa_32_ruling_augusta_apnap_and_reflexive(self) -> None:
        res = resolve_augusta_attack_exile(
            ("p1", "p2", "p3"),
            {
                "p1": ({"card_ref": "c1", "type_line": "Creature — Elf"},),
                "p2": ({"card_ref": "c2", "type_line": "Basic Land — Forest"},),
                "p3": (),
            },
            {"p1": "c1", "p2": "c2", "p3": None},
        )
        self.assertEqual(res.nonland_exiled_count, 1)
        self.assertTrue(res.reflexive_trigger_fired)
        self.assertFalse(res.target_chosen_on_attack_trigger)
        self.assertTrue(res.exiled_simultaneously)

        only_lands = resolve_augusta_attack_exile(
            ("p1",),
            {"p1": ({"card_ref": "l1", "type_line": "Land"},)},
            {"p1": "l1"},
        )
        self.assertEqual(only_lands.nonland_exiled_count, 0)
        self.assertFalse(only_lands.reflexive_trigger_fired)

    def test_p2_wire_sa_32_ruling_brass_infiniscope_delayed_x(self) -> None:
        # Ruling 77996: double {X} still only gains half X rounded down.
        res = resolve_brass_infiniscope_activation("{X}{X}{R}", stack_x_value=5)
        self.assertEqual(res.mana_added, ("{C}", "{C}"))
        self.assertTrue(res.delayed_trigger_fired)
        self.assertEqual(res.draw_count, 1)
        self.assertEqual(res.life_gain, 2)
        self.assertTrue(res.resolves_before_spell)

        # Ruling 77995: countered spell still uses last-known X.
        countered = resolve_brass_infiniscope_activation(
            "{X}{U}{U}",
            stack_x_value=None,
            spell_left_stack=True,
            last_known_x=4,
        )
        self.assertTrue(countered.delayed_trigger_fired)
        self.assertEqual(countered.life_gain, 2)

        # Already consumed delayed trigger does not fire again.
        second = resolve_brass_infiniscope_activation(
            "{X}{G}", stack_x_value=6, already_consumed=True
        )
        self.assertFalse(second.delayed_trigger_fired)

    def test_p2_wire_sa_32_ruling_changing_loyalty_replicate(self) -> None:
        # Rulings 65270, 65272, 65273.
        res = resolve_changing_loyalty_replicate(
            2,
            original_on_stack=False,
            targets_for_copies=("c1", "c2"),
        )
        self.assertEqual(res.copies_created, 2)
        self.assertFalse(res.copies_are_cast)
        self.assertTrue(res.copies_become_tokens)
        self.assertFalse(res.original_counter_affects_copies)
        self.assertEqual(res.copy_targets, ("c1", "c2"))

        # Ruling 65271: countering the replicate trigger creates no copies.
        countered = resolve_changing_loyalty_replicate(2, replicate_countered=True)
        self.assertEqual(countered.copies_created, 0)

    def test_p2_wire_sa_32_ruling_dirgur_focusmage_prepare_and_braingeyser(self) -> None:
        # Rulings 32041, 32043, 32052: base MV 5 counts even if reduced/countered.
        res = resolve_dirgur_focusmage_prepare_trigger(
            "Instant", 5, cast_zone="hand", spell_countered=True
        )
        self.assertTrue(res.triggered)
        self.assertTrue(res.becomes_prepared)
        self.assertTrue(res.creates_exile_copy)

        # Ruling 32044: already prepared cannot become prepared a second time.
        dup = resolve_dirgur_focusmage_prepare_trigger(
            "Sorcery", 6, cast_zone="hand", already_prepared=True
        )
        self.assertTrue(dup.triggered)
        self.assertFalse(dup.becomes_prepared)
        self.assertFalse(dup.creates_exile_copy)

        # Non-hand cast does not trigger.
        gy = resolve_dirgur_focusmage_prepare_trigger("Sorcery", 6, cast_zone="graveyard")
        self.assertFalse(gy.triggered)

        self.assertEqual(braingeyser_draw_amount(4), 4)
        with self.assertRaises(ValueError):
            braingeyser_draw_amount(-1)

    def test_p2_wire_sa_32_ruling_turn_stones_pest_tokens(self) -> None:
        tokens = resolve_turn_stones_pest_tokens(3)
        self.assertEqual(len(tokens), 3)
        for tok in tokens:
            self.assertEqual(tok["name"], "Pest")
            self.assertEqual((tok["power"], tok["toughness"]), (1, 1))
            self.assertEqual(tok["colors"], ("B", "G"))
            self.assertIn("When this token dies, you gain 1 life.", tok["triggered_abilities"])

    def test_p2_wire_sa_32_ruling_groves_bounty_distribute_adventure(self) -> None:
        # Ruling 26815: illegal target counters are lost, not redistributed.
        res = resolve_groves_bounty_distribution(
            4, {"c1": 2, "c2": 2}, legal_targets=("c1",)
        )
        self.assertEqual(res.applied_counters, (("c1", 2),))
        self.assertEqual(res.lost_counters, 2)
        self.assertTrue(res.exile_as_adventure)

        # Ruling 26817: all targets illegal -> no Adventure exile.
        fizzled = resolve_groves_bounty_distribution(
            2, {"c1": 2}, legal_targets=()
        )
        self.assertEqual(fizzled.applied_counters, ())
        self.assertEqual(fizzled.lost_counters, 2)
        self.assertFalse(fizzled.exile_as_adventure)

        # Ruling 26816: each target must receive at least 1 counter.
        with self.assertRaises(ValueError):
            resolve_groves_bounty_distribution(2, {"c1": 2, "c2": 0}, legal_targets=("c1", "c2"))

    def test_p2_wire_sa_32_fragment_schema_and_rules_valid(self) -> None:
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["status"], "ready-to-wire")
        rule_index = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        valid_rules = {r["rule_id"] for r in rule_index["rules"]}
        default_reg = json.loads(_DEFAULT_REGISTRY_PATH.read_text(encoding="utf-8"))
        trusted_ids = {c["id"] for c in default_reg["capabilities"] if c["status"] == "trusted"}
        frag_ids = {c["id"] for c in frag["capabilities"]}
        for cap in frag["capabilities"]:
            self.assertEqual(cap["status"], "ready-to-wire")
            self.assertEqual(cap["blockers"], [])
            for rule_id in cap["official_rules"]:
                self.assertIn(rule_id, valid_rules)
            for dep in cap["dependencies"]:
                self.assertTrue(dep in trusted_ids or dep in frag_ids)
