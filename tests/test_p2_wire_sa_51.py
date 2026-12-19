from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_sa_51 to p2_wire_specs/sa_43_56.json.
import json as _sa_json
from pathlib import Path as _sa_Path

_SA_SPEC_HANDLERS = {h["handler_id"]: h for h in _sa_json.loads((_sa_Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "sa_43_56.json").read_text(encoding="utf-8"))["handlers"]}
AETHERFLUX_ACTIVATE_CAPABILITY = 'activation.tap_pay_fifty_energy.draw_seven_free_cast_hand'
AETHERFLUX_ACTIVATE_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-51-aetherflux-conduit"]["nodes"][1]["capability_deps"])
AETHERFLUX_CAST_ENERGY_CAPABILITY = 'trigger.spell_cast.gain_energy_equal_mana_spent'
AETHERFLUX_CAST_ENERGY_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-51-aetherflux-conduit"]["nodes"][0]["capability_deps"])
TRANSFORMING_FLOURISH_CAPABILITY = 'spell.destroy_opponent_permanent.controller_exile_until_nonland_free_cast'
TRANSFORMING_FLOURISH_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-51-transforming-flourish"]["nodes"][0]["capability_deps"])
VELOMACHUS_CAPABILITY = 'trigger.attack.look_seven_free_cast_instant_or_sorcery_mv_le_power'
VELOMACHUS_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-51-velomachus-lorehold"]["nodes"][0]["capability_deps"])
VORACIOUS_BIBLIOPHILE_CAPABILITY = 'trigger.spell_cast.targets_count_draw'
VORACIOUS_BIBLIOPHILE_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-51-voracious-bibliophile"]["nodes"][0]["capability_deps"])
WELCOME_THE_DEAD_CAPABILITY = 'spell.draw_discard_lose_life.zombie_druid_tokens_from_hand_or_library_gy'
WELCOME_THE_DEAD_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-51-welcome-the-dead"]["nodes"][0]["capability_deps"])
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_51 import (
    ALREADY_EXACT_CARDS,
    FAMILY_CARDS,
    resolve_aetherflux_conduit_activation,
    resolve_aetherflux_conduit_cast_trigger,
    resolve_transforming_flourish_effect,
    resolve_velomachus_attack_trigger,
    resolve_voracious_bibliophile_trigger,
    resolve_welcome_the_dead_effect,
)

_PINNED_DB = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_51_capabilities.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Transforming Flourish",
        TRANSFORMING_FLOURISH_CAPABILITY,
        tuple(c for c in TRANSFORMING_FLOURISH_CAPS if c != TRANSFORMING_FLOURISH_CAPABILITY),
    ),
    (
        "Velomachus Lorehold",
        VELOMACHUS_CAPABILITY,
        tuple(c for c in VELOMACHUS_CAPS if c != VELOMACHUS_CAPABILITY),
    ),
    (
        "Voracious Bibliophile",
        VORACIOUS_BIBLIOPHILE_CAPABILITY,
        tuple(c for c in VORACIOUS_BIBLIOPHILE_CAPS if c != VORACIOUS_BIBLIOPHILE_CAPABILITY),
    ),
    (
        "Welcome the Dead",
        WELCOME_THE_DEAD_CAPABILITY,
        tuple(c for c in WELCOME_THE_DEAD_CAPS if c != WELCOME_THE_DEAD_CAPABILITY),
    ),
    (
        "Aetherflux Conduit",
        AETHERFLUX_CAST_ENERGY_CAPABILITY,
        tuple(c for c in AETHERFLUX_CAST_ENERGY_CAPS if c != AETHERFLUX_CAST_ENERGY_CAPABILITY),
    ),
    (
        "Aetherflux Conduit",
        AETHERFLUX_ACTIVATE_CAPABILITY,
        tuple(c for c in AETHERFLUX_ACTIVATE_CAPS if c != AETHERFLUX_ACTIVATE_CAPABILITY),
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
                    "quorune.compiler.p2_wire_sa_51",
                    "quorune.rules.p2_sa_51",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-51 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-51 clause"],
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
                "positive_tests": ["test_p2_wire_sa_51_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_51_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_51_preserves_exact_nodes_and_cards"],
                "multiplayer_tests": ["test_p2_wire_sa_51_ruling_transforming_flourish"],
                "privacy_tests": ["test_p2_wire_sa_51_ruling_velomachus_attack_look_seven"],
                "replay_tests": ["test_p2_wire_sa_51_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_51.",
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


class P2WireSA51CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_51_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source.startswith("p2_wire_specs.sa_43_56:sa-51-")
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))
        for exact_card in ALREADY_EXACT_CARDS:
            self.assertNotIn(exact_card, claimed)

    def test_p2_wire_sa_51_all_cards_exact_with_caps(self) -> None:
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

    def test_p2_wire_sa_51_preserves_exact_nodes_and_cards(self) -> None:
        default_reg = load_default_capability_registry()
        commence_ir = compile_oracle_card(
            self.db.lookup("Commence the Endgame"),
            capability_registry=default_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(commence_ir.status, "exact")
        self.assertEqual(commence_ir.material_residuals, ())

        tf_ir = compile_oracle_card(
            self.db.lookup("Transforming Flourish"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(
            tf_ir.faces[0].nodes[0].template_id,
            "demonstrate-intrinsic-cast-v1",
        )
        self.assertTrue(tf_ir.faces[0].nodes[0].lowerable)

        velo_ir = compile_oracle_card(
            self.db.lookup("Velomachus Lorehold"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(
            velo_ir.faces[0].nodes[0].template_id,
            "printed-keyword-list-v1",
        )
        self.assertTrue(velo_ir.faces[0].nodes[0].lowerable)

        vb_ir = compile_oracle_card(
            self.db.lookup("Voracious Bibliophile"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(
            vb_ir.faces[0].nodes[0].template_id,
            "printed-keyword-list-v1",
        )
        self.assertTrue(vb_ir.faces[0].nodes[0].lowerable)

        wtd_ir = compile_oracle_card(
            self.db.lookup("Welcome the Dead"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(
            wtd_ir.faces[0].nodes[1].template_id,
            "ordinary-fixed-mana-flashback-v1",
        )
        self.assertTrue(wtd_ir.faces[0].nodes[1].lowerable)

    def test_p2_wire_sa_51_fail_closed_without_caps_or_none(self) -> None:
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

    def test_p2_wire_sa_51_fragment_metadata(self) -> None:
        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["wave"], "sa-51")
        self.assertEqual(fragment["status"], "ready-to-wire")
        self.assertEqual(len(fragment["capabilities"]), 6)
        for entry in fragment["capabilities"]:
            self.assertEqual(entry["status"], "ready-to-wire")
            self.assertEqual(entry["blockers"], [])
            self.assertTrue(entry["official_rules"])
            self.assertTrue(entry["tests"])


class P2WireSA51RulesTests(unittest.TestCase):
    def test_p2_wire_sa_51_ruling_transforming_flourish(self) -> None:
        # Indestructible / not destroyed -> no exile or free cast.
        not_destroyed = resolve_transforming_flourish_effect(
            caster="p1",
            target={"ref": "art-1", "controller": "p2", "type_line": "Artifact"},
            target_controller_library=({"ref": "s1", "type_line": "Sorcery"},),
            destroyed_this_way=False,
            cast_exiled_card=True,
        )
        self.assertFalse(not_destroyed.destroyed)
        self.assertEqual(not_destroyed.exiled_cards, ())
        self.assertFalse(not_destroyed.cast_free)

        # Destroyed -> exiles past lands, casts nonland with X forced to 0.
        cast_res = resolve_transforming_flourish_effect(
            caster="p1",
            target={"ref": "c-1", "controller": "p2", "type_line": "Creature — Bear"},
            target_controller_library=(
                {"ref": "l1", "type_line": "Basic Land — Forest"},
                {"ref": "x1", "type_line": "Sorcery"},
                {"ref": "later", "type_line": "Instant"},
            ),
            destroyed_this_way=True,
            cast_exiled_card=True,
            has_x_in_mana_cost=True,
        )
        self.assertTrue(cast_res.destroyed)
        self.assertEqual(len(cast_res.exiled_cards), 2)
        self.assertEqual(cast_res.discovered_nonland["ref"], "x1")
        self.assertTrue(cast_res.cast_free)
        self.assertEqual(cast_res.forced_x_value, 0)
        self.assertFalse(cast_res.alternative_cost_allowed)
        self.assertTrue(cast_res.additional_costs_allowed)

        # Cannot pick alternative cost while casting without paying mana cost.
        with self.assertRaises(ValueError):
            resolve_transforming_flourish_effect(
                caster="p1",
                target={"ref": "c-1", "controller": "p2", "type_line": "Artifact"},
                target_controller_library=({"ref": "s1", "type_line": "Instant"},),
                cast_exiled_card=True,
                chosen_alternative_cost=True,
            )

    def test_p2_wire_sa_51_ruling_velomachus_attack_look_seven(self) -> None:
        top_cards = (
            {"ref": "c1", "type_line": "Sorcery", "mana_value": 5, "has_x_cost": True},
            {"ref": "c2", "type_line": "Instant", "mana_value": 6},
            {"ref": "c3", "type_line": "Creature — Bear", "mana_value": 2},
            {"ref": "c4", "type_line": "Land", "mana_value": 0},
        )
        cast_res = resolve_velomachus_attack_trigger(
            library_top=top_cards,
            source_power=5,
            cast_ref="c1",
        )
        self.assertTrue(cast_res.free_cast)
        self.assertTrue(cast_res.ignores_timing_restrictions)
        self.assertEqual(cast_res.forced_x_value, 0)
        self.assertTrue(cast_res.bottom_random_order)
        self.assertEqual(len(cast_res.bottom_cards), 3)

        declined = resolve_velomachus_attack_trigger(
            library_top=top_cards,
            source_power=5,
            cast_ref=None,
        )
        self.assertFalse(declined.free_cast)
        self.assertEqual(len(declined.bottom_cards), 4)
        self.assertTrue(declined.bottom_random_order)

        with self.assertRaises(ValueError):
            resolve_velomachus_attack_trigger(
                library_top=top_cards,
                source_power=5,
                cast_ref="c2",
            )

    def test_p2_wire_sa_51_ruling_voracious_bibliophile(self) -> None:
        multi = resolve_voracious_bibliophile_trigger(
            controller="p1",
            caster="p1",
            spell_type_line="Instant",
            targets=("t1", "t2", "t3"),
        )
        self.assertTrue(multi.triggered)
        self.assertEqual(multi.cards_drawn, 3)

        aura = resolve_voracious_bibliophile_trigger(
            controller="p1",
            caster="p1",
            spell_type_line="Enchantment — Aura",
            targets=("c1",),
        )
        self.assertTrue(aura.triggered)
        self.assertEqual(aura.cards_drawn, 1)

        with self.assertRaises(ValueError):
            resolve_voracious_bibliophile_trigger(
                controller="p1",
                caster="p1",
                spell_type_line="Enchantment — Aura",
                targets=(),
            )

        untargeted = resolve_voracious_bibliophile_trigger(
            controller="p1",
            caster="p1",
            spell_type_line="Sorcery",
            targets=(),
        )
        self.assertFalse(untargeted.triggered)
        self.assertEqual(untargeted.cards_drawn, 0)

    def test_p2_wire_sa_51_ruling_welcome_the_dead(self) -> None:
        res = resolve_welcome_the_dead_effect(
            prior_gy_from_hand_or_library_this_turn=3,
            discard_from_hand_count=1,
        )
        self.assertEqual(res.cards_drawn, 2)
        self.assertEqual(res.cards_discarded, 1)
        self.assertEqual(res.life_lost, 2)
        self.assertEqual(res.tokens_created, 4)
        self.assertTrue(res.token_tapped)
        self.assertEqual((res.token_power, res.token_toughness), (2, 2))

    def test_p2_wire_sa_51_ruling_aetherflux_conduit(self) -> None:
        gain = resolve_aetherflux_conduit_cast_trigger(
            controller="p1",
            caster="p1",
            current_energy=10,
            mana_spent=4,
        )
        self.assertTrue(gain.triggered)
        self.assertEqual(gain.energy_gained, 4)
        self.assertEqual(gain.new_energy_total, 14)
        self.assertFalse(gain.is_mana)

        opp = resolve_aetherflux_conduit_cast_trigger(
            controller="p1",
            caster="p2",
            current_energy=10,
            mana_spent=4,
        )
        self.assertFalse(opp.triggered)
        self.assertEqual(opp.new_energy_total, 10)

        act = resolve_aetherflux_conduit_activation(
            current_energy=55,
            is_tapped=False,
            hand_spells_to_cast=(
                {"ref": "h1", "type_line": "Instant"},
                {"ref": "h2", "type_line": "Creature — Dragon"},
            ),
        )
        self.assertEqual(act.energy_paid, 50)
        self.assertEqual(act.remaining_energy, 5)
        self.assertEqual(act.cards_drawn, 7)
        self.assertTrue(act.free_cast)
        self.assertTrue(act.source_tapped)
        self.assertEqual(act.cast_refs, ("h1", "h2"))

        with self.assertRaises(ValueError):
            resolve_aetherflux_conduit_activation(
                current_energy=49,
                is_tapped=False,
            )

        with self.assertRaises(ValueError):
            resolve_aetherflux_conduit_activation(
                current_energy=60,
                is_tapped=False,
                hand_spells_to_cast=({"ref": "land1", "type_line": "Basic Land — Island"},),
            )
