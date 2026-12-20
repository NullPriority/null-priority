from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_sa_55 to p2_wire_specs/sa_43_56.json.
import json as _sa_json
from pathlib import Path as _sa_Path

_SA_SPEC_HANDLERS = {h["handler_id"]: h for h in _sa_json.loads((_sa_Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "sa_43_56.json").read_text(encoding="utf-8"))["handlers"]}
BARBFLARE_GREMLIN_CAPABILITY = 'trigger.mana_ability.tapped_land_bonus_mana_and_damage'
BARBFLARE_GREMLIN_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-55-barbflare-gremlin"]["nodes"][0]["capability_deps"])
CARRION_GRUB_CAPABILITY = 'static.pump.self_greatest_graveyard_creature_power'
CARRION_GRUB_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-55-carrion-grub"]["nodes"][0]["capability_deps"])
CONVERT_TO_SLIME_CAPABILITY = 'spell.destroy_up_to_three_types_delirium_ooze_token'
CONVERT_TO_SLIME_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-55-convert-to-slime"]["nodes"][0]["capability_deps"])
DEMONIC_COVENANT_CAPABILITY = 'trigger.end_step.demon_token_mill_two_shared_types_sacrifice'
DEMONIC_COVENANT_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-55-demonic-covenant"]["nodes"][0]["capability_deps"])
PLAZA_OF_HARMONY_CAPABILITY = 'mana.activated.any_type_controlled_gate_could_produce'
PLAZA_OF_HARMONY_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-55-plaza-of-harmony"]["nodes"][0]["capability_deps"])
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_55 import (
    ALREADY_EXACT_CARDS,
    FAMILY_CARDS,
    card_type_signature,
    cards_share_all_card_types,
    carrion_grub_power_bonus,
    is_barbflare_gremlin_mana_ability,
    plaza_of_harmony_producible_types,
    project_carrion_grub_stats,
    resolve_barbflare_gremlin_mana_trigger,
    resolve_convert_to_slime,
    resolve_demonic_covenant_end_step,
    resolve_plaza_of_harmony_mana,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Plaza of Harmony",
        PLAZA_OF_HARMONY_CAPABILITY,
        tuple(c for c in PLAZA_OF_HARMONY_CAPS if c != PLAZA_OF_HARMONY_CAPABILITY),
    ),
    (
        "Barbflare Gremlin",
        BARBFLARE_GREMLIN_CAPABILITY,
        tuple(c for c in BARBFLARE_GREMLIN_CAPS if c != BARBFLARE_GREMLIN_CAPABILITY),
    ),
    (
        "Carrion Grub",
        CARRION_GRUB_CAPABILITY,
        tuple(c for c in CARRION_GRUB_CAPS if c != CARRION_GRUB_CAPABILITY),
    ),
    (
        "Convert to Slime",
        CONVERT_TO_SLIME_CAPABILITY,
        tuple(c for c in CONVERT_TO_SLIME_CAPS if c != CONVERT_TO_SLIME_CAPABILITY),
    ),
    (
        "Demonic Covenant",
        DEMONIC_COVENANT_CAPABILITY,
        tuple(c for c in DEMONIC_COVENANT_CAPS if c != DEMONIC_COVENANT_CAPABILITY),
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
                "official_rules": ["603.2", "605.1b", "608.2"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_55",
                    "quorune.rules.p2_sa_55",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-55 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-55 clause"],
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
                "positive_tests": ["test_p2_wire_sa_55_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_55_fail_closed_missing_cap_and_none_registry"],
                "interaction_tests": ["test_p2_wire_sa_55_all_cards_exact_with_caps"],
                "multiplayer_tests": ["test_p2_wire_sa_55_convert_to_slime_rulings"],
                "privacy_tests": ["test_p2_wire_sa_55_demonic_covenant_rulings"],
                "replay_tests": ["test_p2_wire_sa_55_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_55.",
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


class P2WireSa55CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_55_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source.startswith("p2_wire_specs.sa_43_56:sa-55-")
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))
        for exact_card in ALREADY_EXACT_CARDS:
            self.assertNotIn(exact_card, claimed)

    def test_p2_wire_sa_55_all_cards_exact_with_caps(self) -> None:
        for card_name in (*FAMILY_CARDS, *ALREADY_EXACT_CARDS):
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
                    self.assertEqual(prog.oracle_id, record.oracle_id)
                    self.assertTrue(bool(prog.key))

    def test_p2_wire_sa_55_fail_closed_missing_cap_and_none_registry(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, mode="missing_cap"):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=_registry_without_cap(cap_id),
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertIn(f"capability:missing:{cap_id}", blockers)

            with self.subTest(card=card_name, mode="none_registry"):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertIn(f"capability:{cap_id}", blockers)


class P2WireSa55RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_55_plaza_of_harmony_rulings(self) -> None:
        # Checks all Gate mana abilities ignoring tapped state, plus added land types & gained abilities.
        gates = [
            {"ref": "g1", "type_line": "Land — Gate", "produced_mana": ["W", "U"], "tapped": True},
            {"ref": "g2", "type_line": "Land — Gate", "produced_mana": ["C"], "gained_mana_types": ["G"]},
            {"ref": "m1", "type_line": "Basic Land — Mountain", "produced_mana": ["R"]},
        ]
        producible = plaza_of_harmony_producible_types(
            gates,
            land_type_additions={"g1": ["Swamp"]},
        )
        self.assertEqual(producible, ("B", "C", "G", "U", "W"))
        self.assertEqual(
            resolve_plaza_of_harmony_mana("G", gates, land_type_additions={"g1": ["Swamp"]}),
            {"G": 1},
        )
        with self.assertRaises(ValueError):
            resolve_plaza_of_harmony_mana("R", gates, land_type_additions={"g1": ["Swamp"]})

    def test_p2_wire_sa_55_barbflare_gremlin_rulings(self) -> None:
        self.assertTrue(is_barbflare_gremlin_mana_ability())
        # Intervening-if: does not trigger when Barbflare Gremlin is untapped.
        untapped = resolve_barbflare_gremlin_mana_trigger(
            source_tapped=False,
            player="p1",
            land_ref="land-1",
            produced_types=("R",),
        )
        self.assertFalse(untapped.triggered)
        self.assertFalse(untapped.uses_stack)

        # Mana ability: does not use the stack, land deals 1 damage to player.
        res = resolve_barbflare_gremlin_mana_trigger(
            source_tapped=True,
            player="p1",
            land_ref="land-1",
            produced_types=("R", "G"),
            chosen_type="G",
        )
        self.assertTrue(res.triggered)
        self.assertFalse(res.uses_stack)
        self.assertEqual(res.mana_added, {"G": 1})
        self.assertEqual(res.damage_source, "land-1")
        self.assertEqual(res.damage_target, "p1")
        self.assertEqual(res.damage_amount, 1)

        with self.assertRaises(ValueError):
            resolve_barbflare_gremlin_mana_trigger(
                source_tapped=True,
                player="p1",
                land_ref="land-1",
                produced_types=("R",),
                chosen_type="U",
            )

    def test_p2_wire_sa_55_carrion_grub_rulings(self) -> None:
        gy = [
            {"type_line": "Instant", "power": 9},
            {"type_line": "Creature — Bear", "power": 2, "counters_on_battlefield": 5},
            {"type_line": "Artifact Creature — Golem", "power": 6},
        ]
        # Applies only on battlefield; ignores counters/EOT effects and non-creature cards.
        self.assertEqual(carrion_grub_power_bonus(gy, zone="battlefield"), 6)
        self.assertEqual(project_carrion_grub_stats(gy, zone="battlefield"), (6, 5))
        self.assertEqual(carrion_grub_power_bonus(gy, zone="graveyard"), 0)
        self.assertEqual(project_carrion_grub_stats(gy, zone="library"), (0, 5))
        self.assertEqual(carrion_grub_power_bonus([], zone="battlefield"), 0)

    def test_p2_wire_sa_55_convert_to_slime_rulings(self) -> None:
        # Destroying own permanents puts them into graveyard in time for delirium.
        res = resolve_convert_to_slime(
            targets={
                "artifact": {"ref": "a1", "owner": "p1", "type_line": "Artifact", "mana_value": 2},
                "creature": {"ref": "c1", "owner": "p1", "type_line": "Creature — Elf", "mana_value": 3},
                "enchantment": {"ref": "e1", "owner": "p2", "type_line": "Enchantment", "mana_value": 4},
            },
            controller="p1",
            graveyard_cards=[
                {"type_line": "Instant"},
                {"type_line": "Land"},
            ],
        )
        self.assertEqual(res.destroyed_refs, ("a1", "c1", "e1"))
        self.assertEqual(res.total_mana_value, 9)
        self.assertTrue(res.delirium_active)
        self.assertEqual(res.ooze_token["power"], 9)
        self.assertEqual(res.ooze_token["toughness"], 9)

        # Indestructible permanent is not destroyed and does not contribute MV or delirium.
        ind = resolve_convert_to_slime(
            targets={
                "artifact": {"ref": "a1", "owner": "p1", "type_line": "Artifact", "mana_value": 5},
                "creature": None,
                "enchantment": None,
            },
            controller="p1",
            graveyard_cards=[{"type_line": "Instant"}, {"type_line": "Land"}],
            indestructible_refs=("a1",),
        )
        self.assertEqual(ind.destroyed_refs, ())
        self.assertEqual(ind.total_mana_value, 0)
        self.assertFalse(ind.delirium_active)
        self.assertIsNone(ind.ooze_token)

    def test_p2_wire_sa_55_demonic_covenant_rulings(self) -> None:
        # Supertypes and subtypes ignored; exact combination of card types required.
        self.assertEqual(
            card_type_signature("Legendary Enchantment Creature — Demon"),
            frozenset({"enchantment", "creature"}),
        )
        self.assertTrue(
            cards_share_all_card_types(
                {"type_line": "Legendary Creature — Horror"},
                {"type_line": "Creature — Elf"},
            )
        )
        self.assertFalse(
            cards_share_all_card_types(
                {"type_line": "Artifact Creature — Construct"},
                {"type_line": "Creature — Elf"},
            )
        )
        sac = resolve_demonic_covenant_end_step(
            library_top_two=[
                {"type_line": "Basic Land — Swamp"},
                {"type_line": "Snow Land"},
            ]
        )
        self.assertTrue(sac.sacrifice_self)
        self.assertEqual(sac.demon_token["power"], 5)
        self.assertEqual(sac.demon_token["keywords"], ("Flying",))

        keep = resolve_demonic_covenant_end_step(
            library_top_two=[
                {"type_line": "Enchantment — Room"},
                {"type_line": "Artifact Enchantment"},
            ]
        )
        self.assertFalse(keep.sacrifice_self)


if __name__ == "__main__":
    unittest.main()
