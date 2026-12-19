from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Migrated to quorune/compiler/p2_wire_specs/sa_29_42.json:
EXSANGUINATE_CAPABILITY = 'spell.each_opponent_loses_x_life_gain_life_lost'
EXSANGUINATE_CAPS: tuple[str, ...] = (
    'life.change.effect',
    'quantity_expression.scalar_effect_amount',
    'spell.each_opponent_loses_x_life_gain_life_lost',
)
RENEGADE_BULL_ATTACK_CAPABILITY = 'trigger.attack.exile_graveyard_instant_sorcery_copy_free_cast'
RENEGADE_BULL_ATTACK_CAPS: tuple[str, ...] = (
    'copy.card.retained_snapshot',
    'target.revalidate_resolution',
    'trigger.attack.exile_graveyard_instant_sorcery_copy_free_cast',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
ROOTHA_COMBAT_TOKEN_CAPABILITY = 'trigger.begin_combat.if_cast_instant_sorcery_create_x_elemental'
ROOTHA_COMBAT_TOKEN_CAPS: tuple[str, ...] = (
    'combat.attack.haste',
    'combat.block.flying',
    'quantity_expression.cast_spell_mana_value',
    'trigger.begin_combat.if_cast_instant_sorcery_create_x_elemental',
    'trigger.placement.apnap',
)
RUN_THE_PLAY_CAPABILITY = 'spell.up_to_x_targets_counter_flying_draw'
RUN_THE_PLAY_CAPS: tuple[str, ...] = (
    'combat.block.flying',
    'counter.producer.fixed_effect',
    'spell.up_to_x_targets_counter_flying_draw',
    'target.revalidate_resolution',
    'zone.draw.library_to_hand',
)
SPIRIT_OF_RESILIENCE_CAPABILITY = 'trigger.leave_graveyard.counter_optional_copy_artifact_or_creature'
SPIRIT_OF_RESILIENCE_CAPS: tuple[str, ...] = (
    'copy.card.retained_snapshot',
    'counter.producer.fixed_effect',
    'trigger.event.normalized_public_action',
    'trigger.leave_graveyard.counter_optional_copy_artifact_or_creature',
    'trigger.placement.apnap',
)
STENSIAN_SANGUINIST_CAPABILITY = 'trigger.attack.target_deathtouch_delayed_combat_damage_prepare'
STENSIAN_SANGUINIST_CAPS: tuple[str, ...] = (
    'card.preparation.source_result',
    'combat.damage.assignment.deathtouch',
    'target.revalidate_resolution',
    'trigger.attack.target_deathtouch_delayed_combat_damage_prepare',
    'trigger.event.normalized_damage',
    'trigger.placement.apnap',
)
TANAZIR_QUANDRIX_ATTACK_CAPABILITY = 'trigger.attack.may_set_other_creatures_base_pt_to_source'
TANAZIR_QUANDRIX_ATTACK_CAPS: tuple[str, ...] = (
    'continuous.resolution.derived_base_power_toughness',
    'trigger.attack.may_set_other_creatures_base_pt_to_source',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_36 import (
    ALREADY_EXACT_FACES,
    FAMILY_CARDS,
    FAMILY_FACE_NAMES,
    resolve_exsanguinate_spell,
    resolve_renegade_bull_attack_trigger,
    resolve_rootha_combat_trigger,
    resolve_run_the_play_spell,
    resolve_spirit_of_resilience_trigger,
    resolve_stensian_delayed_prepare,
    resolve_stensian_sanguinist_attack_trigger,
    resolve_tanazir_quandrix_attack_trigger,
)

_PINNED_DB = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_36_capabilities.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Renegade Bull",
        RENEGADE_BULL_ATTACK_CAPABILITY,
        tuple(c for c in RENEGADE_BULL_ATTACK_CAPS if c != RENEGADE_BULL_ATTACK_CAPABILITY),
    ),
    (
        "Rootha, Mastering the Moment",
        ROOTHA_COMBAT_TOKEN_CAPABILITY,
        tuple(c for c in ROOTHA_COMBAT_TOKEN_CAPS if c != ROOTHA_COMBAT_TOKEN_CAPABILITY),
    ),
    (
        "Spirit of Resilience",
        SPIRIT_OF_RESILIENCE_CAPABILITY,
        tuple(c for c in SPIRIT_OF_RESILIENCE_CAPS if c != SPIRIT_OF_RESILIENCE_CAPABILITY),
    ),
    (
        "Stensian Sanguinist // Exsanguinate",
        STENSIAN_SANGUINIST_CAPABILITY,
        tuple(c for c in STENSIAN_SANGUINIST_CAPS if c != STENSIAN_SANGUINIST_CAPABILITY),
    ),
    (
        "Stensian Sanguinist // Exsanguinate",
        EXSANGUINATE_CAPABILITY,
        tuple(c for c in EXSANGUINATE_CAPS if c != EXSANGUINATE_CAPABILITY),
    ),
    (
        "Striding Shotcaller // Run the Play",
        RUN_THE_PLAY_CAPABILITY,
        tuple(c for c in RUN_THE_PLAY_CAPS if c != RUN_THE_PLAY_CAPABILITY),
    ),
    (
        "Tanazir Quandrix",
        TANAZIR_QUANDRIX_ATTACK_CAPABILITY,
        tuple(c for c in TANAZIR_QUANDRIX_ATTACK_CAPS if c != TANAZIR_QUANDRIX_ATTACK_CAPABILITY),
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
                    "quorune.compiler.p2_wire_sa_36",
                    "quorune.rules.p2_sa_36",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-36 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-36 clause"],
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
                "positive_tests": ["test_p2_wire_sa_36_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_36_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_36_preserves_exact_nodes_and_faces"],
                "multiplayer_tests": ["test_p2_wire_sa_36_ruling_exsanguinate_multiplayer"],
                "privacy_tests": ["test_p2_wire_sa_36_ruling_renegade_bull_attack_copy"],
                "replay_tests": ["test_p2_wire_sa_36_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_36.",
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


class P2WireSA36CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_36_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_sa_36"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_FACE_NAMES))
        for exact_face in ALREADY_EXACT_FACES:
            self.assertNotIn(exact_face, claimed)

    def test_p2_wire_sa_36_all_cards_exact_with_caps(self) -> None:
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

    def test_p2_wire_sa_36_preserves_exact_nodes_and_faces(self) -> None:
        default_reg = load_default_capability_registry()
        shotcaller_ir = compile_oracle_card(
            self.db.lookup("Striding Shotcaller // Run the Play"),
            capability_registry=default_reg,
            capability_profile="commander_review",
        )
        sc_faces = {f.face_name: f for f in shotcaller_ir.faces}
        self.assertTrue(sc_faces["Striding Shotcaller"].exact)
        self.assertEqual(sc_faces["Striding Shotcaller"].residuals, ())

        bull_ir = compile_oracle_card(
            self.db.lookup("Renegade Bull"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        bull_nodes = {n.node_id: n for n in bull_ir.faces[0].nodes}
        self.assertEqual(bull_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(bull_nodes["front:n1"].lowerable)
        self.assertEqual(
            bull_nodes["front:n2"].template_id,
            "fixed-typed-effect-controller-spell-cast-trigger-v1",
        )
        self.assertTrue(bull_nodes["front:n2"].lowerable)
        self.assertEqual(
            bull_nodes["front:n3"].template_id,
            "p2-sa-36-renegade-bull-attack-copy-free-cast-v1",
        )
        self.assertFalse(bull_nodes["front:n3"].lowerable)

        tanazir_ir = compile_oracle_card(
            self.db.lookup("Tanazir Quandrix"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        tanazir_nodes = {n.node_id: n for n in tanazir_ir.faces[0].nodes}
        self.assertEqual(tanazir_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(tanazir_nodes["front:n1"].lowerable)
        self.assertEqual(
            tanazir_nodes["front:n2"].template_id,
            "named-counter-doubling-place-fixed-counter-target-creature-you-v1",
        )
        self.assertTrue(tanazir_nodes["front:n2"].lowerable)
        self.assertEqual(
            tanazir_nodes["front:n3"].template_id,
            "p2-sa-36-tanazir-attack-base-pt-v1",
        )
        self.assertFalse(tanazir_nodes["front:n3"].lowerable)

    def test_p2_wire_sa_36_fail_closed_without_caps_or_none(self) -> None:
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

    def test_p2_wire_sa_36_fragment_manifest_well_formed(self) -> None:
        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["wave"], "sa-36")
        self.assertEqual(fragment["status"], "ready-to-wire")
        cap_ids = {cap["id"] for cap in fragment["capabilities"]}
        expected_ids = {spec[1] for spec in _WIRED_CAP_SPECS}
        self.assertEqual(cap_ids, expected_ids)
        for cap in fragment["capabilities"]:
            self.assertEqual(cap["status"], "ready-to-wire")
            self.assertEqual(cap["blockers"], [])
            self.assertTrue(cap["tests"])


class P2WireSA36RulesTests(unittest.TestCase):
    def test_p2_wire_sa_36_ruling_renegade_bull_attack_copy(self) -> None:
        # Declining target (up to one) is legal.
        res_none = resolve_renegade_bull_attack_trigger(controller="p1", target_card=None)
        self.assertFalse(res_none.copy_created)

        # Casting a copy of an X-spell without paying mana cost forces X=0.
        x_spell = {"id": "gy1", "owner": "p1", "zone": "graveyard", "type_line": "Sorcery"}
        res_x = resolve_renegade_bull_attack_trigger(
            controller="p1",
            target_card=x_spell,
            cast_copy=True,
            has_x_in_cost=True,
            chosen_x=0,
        )
        self.assertTrue(res_x.copy_created)
        self.assertTrue(res_x.cast_copy)
        self.assertEqual(res_x.chosen_x, 0)
        self.assertEqual(res_x.cast_window, "during_resolution")
        self.assertFalse(res_x.alternative_cost_allowed)
        self.assertTrue(res_x.mandatory_additional_costs_required)

        with self.assertRaises(ValueError):
            resolve_renegade_bull_attack_trigger(
                controller="p1",
                target_card=x_spell,
                cast_copy=True,
                has_x_in_cost=True,
                chosen_x=3,
            )

        with self.assertRaises(ValueError):
            resolve_renegade_bull_attack_trigger(
                controller="p1",
                target_card=x_spell,
                cast_copy=True,
                choose_alternative_cost=True,
            )

        # Declining to cast leaves copy to cease to exist on SBAs.
        res_decline = resolve_renegade_bull_attack_trigger(
            controller="p1",
            target_card=x_spell,
            cast_copy=False,
        )
        self.assertTrue(res_decline.copy_created)
        self.assertTrue(res_decline.copy_ceases_to_exist)

        # Rejects non-instant/sorcery or opponent's graveyard.
        creature = {"id": "gy2", "owner": "p1", "zone": "graveyard", "type_line": "Creature — Bear"}
        with self.assertRaises(ValueError):
            resolve_renegade_bull_attack_trigger(controller="p1", target_card=creature)
        opp_spell = {"id": "gy3", "owner": "p2", "zone": "graveyard", "type_line": "Instant"}
        with self.assertRaises(ValueError):
            resolve_renegade_bull_attack_trigger(controller="p1", target_card=opp_spell)

    def test_p2_wire_sa_36_ruling_rootha_combat_token(self) -> None:
        # Intervening-if fails when no instant/sorcery was cast this turn.
        res_empty = resolve_rootha_combat_trigger(
            is_controllers_turn=True,
            cast_instant_sorcery_mana_values=(),
        )
        self.assertFalse(res_empty.triggered)
        self.assertIsNone(res_empty.token)

        # Does not trigger on opponent's turn.
        res_opp = resolve_rootha_combat_trigger(
            is_controllers_turn=False,
            cast_instant_sorcery_mana_values=(4,),
        )
        self.assertFalse(res_opp.triggered)

        # Uses greatest mana value (including chosen X).
        res_ok = resolve_rootha_combat_trigger(
            is_controllers_turn=True,
            cast_instant_sorcery_mana_values=(2, 7, 3),
        )
        self.assertTrue(res_ok.triggered)
        assert res_ok.token is not None
        self.assertEqual((res_ok.token.power, res_ok.token.toughness), (7, 7))
        self.assertEqual(res_ok.token.colors, ("U", "R"))
        self.assertEqual(res_ok.token.subtypes, ("Elemental",))
        self.assertEqual(res_ok.token.keywords, ("flying", "haste"))

    def test_p2_wire_sa_36_ruling_spirit_of_resilience_batch_copy(self) -> None:
        batch = (
            {"id": "c1", "owner": "p1", "type_line": "Artifact Creature — Construct", "has_x_in_cost": True},
            {"id": "c2", "owner": "p1", "type_line": "Sorcery"},
        )
        res = resolve_spirit_of_resilience_trigger(
            controller="p1",
            cards_left_graveyard=batch,
            chosen_copy_card_id="c1",
        )
        self.assertEqual(res.trigger_count, 1)
        self.assertEqual(res.counters_added, 1)
        self.assertEqual(res.copied_card_id, "c1")
        self.assertTrue(res.copied_printed_values_only)
        self.assertFalse(res.triggers_etb_or_ltb)
        self.assertEqual(res.copy_x_value, 0)
        self.assertEqual(res.duration, "until_end_of_turn")

        # Cannot copy a sorcery card from the batch.
        with self.assertRaises(ValueError):
            resolve_spirit_of_resilience_trigger(
                controller="p1",
                cards_left_graveyard=batch,
                chosen_copy_card_id="c2",
            )

    def test_p2_wire_sa_36_ruling_stensian_delayed_prepare(self) -> None:
        atk = resolve_stensian_sanguinist_attack_trigger(
            target_creature_id="c9",
            combat_id="combat-1",
        )
        self.assertEqual(atk.granted_keyword, "deathtouch")
        self.assertEqual(atk.duration, "until_end_of_turn")

        ok = resolve_stensian_delayed_prepare(
            expected_creature_id="c9",
            dealing_creature_id="c9",
            expected_combat_id="combat-1",
            current_combat_id="combat-1",
            is_combat_damage=True,
            damaged_is_player=True,
            already_prepared=False,
        )
        self.assertTrue(ok.becomes_prepared)
        self.assertTrue(ok.copy_created_in_exile)

        # Already prepared cannot become prepared a second time.
        already = resolve_stensian_delayed_prepare(
            expected_creature_id="c9",
            dealing_creature_id="c9",
            expected_combat_id="combat-1",
            current_combat_id="combat-1",
            is_combat_damage=True,
            damaged_is_player=True,
            already_prepared=True,
        )
        self.assertFalse(already.becomes_prepared)
        self.assertFalse(already.copy_created_in_exile)

        # Non-combat damage or different combat does not prepare.
        diff_combat = resolve_stensian_delayed_prepare(
            expected_creature_id="c9",
            dealing_creature_id="c9",
            expected_combat_id="combat-1",
            current_combat_id="combat-2",
            is_combat_damage=True,
            damaged_is_player=True,
            already_prepared=False,
        )
        self.assertFalse(diff_combat.becomes_prepared)

    def test_p2_wire_sa_36_ruling_exsanguinate_multiplayer(self) -> None:
        res = resolve_exsanguinate_spell(
            x=5,
            opponents=("p2", "p3", "p4"),
            actual_loss_override={"p3": 2},
        )
        self.assertEqual(res.opponent_losses, (("p2", 5), ("p3", 2), ("p4", 5)))
        self.assertEqual(res.controller_life_gained, 12)

        with self.assertRaises(ValueError):
            resolve_exsanguinate_spell(x=-1, opponents=("p2",))

    def test_p2_wire_sa_36_ruling_run_the_play_targets_and_draw(self) -> None:
        res_zero = resolve_run_the_play_spell(x=0, target_creature_ids=())
        self.assertEqual(res_zero.counter_recipients, ())
        self.assertEqual(res_zero.flying_recipients, ())
        self.assertEqual(res_zero.cards_drawn, 1)

        res_two = resolve_run_the_play_spell(x=3, target_creature_ids=("c1", "c2"))
        self.assertEqual(res_two.counter_recipients, ("c1", "c2"))
        self.assertEqual(res_two.flying_duration, "until_end_of_turn")
        self.assertEqual(res_two.cards_drawn, 1)

        with self.assertRaises(ValueError):
            resolve_run_the_play_spell(x=1, target_creature_ids=("c1", "c2"))

    def test_p2_wire_sa_36_ruling_tanazir_snapshot_base_pt(self) -> None:
        res = resolve_tanazir_quandrix_attack_trigger(
            accept=True,
            source_id="tanazir",
            source_actual_power=8,
            source_actual_toughness=8,
            controlled_creature_ids=("tanazir", "c1", "c2"),
        )
        self.assertTrue(res.accepted)
        self.assertEqual(res.affected_creature_ids, ("c1", "c2"))
        self.assertEqual((res.base_power, res.base_toughness), (8, 8))
        self.assertTrue(res.locked_at_resolution)
        self.assertEqual(res.duration, "until_end_of_turn")

        declined = resolve_tanazir_quandrix_attack_trigger(
            accept=False,
            source_id="tanazir",
            source_actual_power=8,
            source_actual_toughness=8,
            controlled_creature_ids=("tanazir", "c1"),
        )
        self.assertFalse(declined.accepted)
        self.assertEqual(declined.affected_creature_ids, ())
