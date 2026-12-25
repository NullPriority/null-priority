from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from capability_registry_support import registry_without_cap, build_wired_capability_registry
# Migrated to quorune/compiler/p2_wire_specs/sa_29_42.json:
CREAM_OF_THE_CROP_CAPABILITY = 'trigger.creature_enter.look_top_power_one_top_rest_bottom'
CREAM_OF_THE_CROP_CAPS: tuple[str, ...] = (
    'trigger.creature_enter.look_top_power_one_top_rest_bottom',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
EVENTIDES_SHADOW_CAPABILITY = 'spell.remove_any_counters_battlefield_draw_lose_life'
EVENTIDES_SHADOW_CAPS: tuple[str, ...] = (
    'counter.producer.all_kind_doubling',
    'life.change.effect',
    'spell.remove_any_counters_battlefield_draw_lose_life',
)
FERRAFOR_ETB_CAPABILITY = 'trigger.etb_self.create_saprolings_target_player_creature_counters'
FERRAFOR_ETB_CAPS: tuple[str, ...] = (
    'counter.producer.all_kind_doubling',
    'trigger.etb_self.create_saprolings_target_player_creature_counters',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
HAUNTING_VOYAGE_CAPABILITY = 'spell.choose_creature_type_return_two_or_all_if_foretold'
HAUNTING_VOYAGE_CAPS: tuple[str, ...] = (
    'choice.creature_type.own_graveyard_creature_return',
    'spell.choose_creature_type_return_two_or_all_if_foretold',
)
HOARDERS_GREED_CAPABILITY = 'spell.lose_life_draw_clash_repeat_on_win'
HOARDERS_GREED_CAPS: tuple[str, ...] = (
    'life.change.effect',
    'spell.lose_life_draw_clash_repeat_on_win',
    'trigger.attack.marvo_clash_and_win_free_cast',
)
INCREMENTAL_BLIGHT_CAPABILITY = 'spell.three_distinct_creatures_one_two_three_minus_counters'
INCREMENTAL_BLIGHT_CAPS: tuple[str, ...] = (
    'counter.producer.announced_three_target_allocation',
    'spell.three_distinct_creatures_one_two_three_minus_counters',
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_41 import (
    ALREADY_EXACT_NODES,
    CounterRemovalChoice,
    FAMILY_CARDS,
    resolve_cream_of_the_crop_trigger,
    resolve_eventides_shadow,
    resolve_ferrafor_etb_trigger,
    resolve_haunting_voyage,
    resolve_hoarders_greed,
    resolve_incremental_blight,
)
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_41_capabilities.json")

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...], list[str]], ...] = (
    (
        "Cream of the Crop",
        CREAM_OF_THE_CROP_CAPABILITY,
        tuple(c for c in CREAM_OF_THE_CROP_CAPS if c != CREAM_OF_THE_CROP_CAPABILITY),
        ["107.3a", "401.2", "603.2", "603.3", "608.2c", "608.2h"],
    ),
    (
        "Eventide's Shadow",
        EVENTIDES_SHADOW_CAPABILITY,
        tuple(c for c in EVENTIDES_SHADOW_CAPS if c != EVENTIDES_SHADOW_CAPABILITY),
        ["121.1", "122.1", "122.1a", "608.2c"],
    ),
    (
        "Ferrafor, Young Yew",
        FERRAFOR_ETB_CAPABILITY,
        tuple(c for c in FERRAFOR_ETB_CAPS if c != FERRAFOR_ETB_CAPABILITY),
        ["111.1", "111.2", "115.1", "122.1", "603.2", "608.2c"],
    ),
    (
        "Haunting Voyage",
        HAUNTING_VOYAGE_CAPABILITY,
        tuple(c for c in HAUNTING_VOYAGE_CAPS if c != HAUNTING_VOYAGE_CAPABILITY),
        ["205.3m", "608.2c", "702.143", "702.143a", "702.143b"],
    ),
    (
        "Hoarder's Greed",
        HOARDERS_GREED_CAPABILITY,
        tuple(c for c in HOARDERS_GREED_CAPS if c != HOARDERS_GREED_CAPABILITY),
        ["121.1", "608.2c", "701.30", "701.30a", "701.30b", "701.30c", "701.30d"],
    ),
    (
        "Incremental Blight",
        INCREMENTAL_BLIGHT_CAPABILITY,
        tuple(c for c in INCREMENTAL_BLIGHT_CAPS if c != INCREMENTAL_BLIGHT_CAPABILITY),
        ["115.1", "115.3", "122.1", "122.1a", "601.2c", "608.2c", "704.5f"],
    ),
)


def _build_cap_entry(
    card_name: str,
    cap_id: str,
    deps: tuple[str, ...],
    official_rules: list[str],
    *,
    status: str,
) -> dict[str, object]:
    return {
        "id": cap_id,
        "version": 1,
        "status": status,
        "official_rules": official_rules,
        "supported_profiles": ["traditional", "commander_duel", "commander_review"],
        "dependencies": list(deps),
        "implementation_components": [
            "quorune.compiler.p2_wire_sa_41",
            "quorune.rules.p2_sa_41",
        ],
        "applicability": {
            "summary": f"Dedicated sa-41 lowering for {card_name}.",
            "inputs": ["oracle text matching canonical sa-41 clause"],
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
        "positive_tests": ["test_p2_wire_sa_41_all_cards_exact_with_caps"],
        "negative_tests": ["test_p2_wire_sa_41_fail_closed_without_caps_or_none"],
        "interaction_tests": ["test_p2_wire_sa_41_preserves_already_exact_nodes"],
        "multiplayer_tests": ["test_p2_wire_sa_41_ruling_eventides_shadow_any_player"],
        "privacy_tests": ["test_p2_wire_sa_41_ruling_cream_of_the_crop_lki_and_edge_cases"],
        "replay_tests": ["test_p2_wire_sa_41_generated_programs_contract"],
        "blockers": [],
        "dependency_fail_closed_status": "passed",
        "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_41.",
        "implementation_mutation_status": "killed",
        "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
    }


def _registry_with_fragment_caps() -> CapabilityRegistry:
    return build_wired_capability_registry(
        _DEFAULT_REGISTRY_PATH,
        _WIRED_CAP_SPECS,
        implementation_components=["quorune.compiler.p2_wire_sa_41", "quorune.rules.p2_sa_41"],
        summary_template="Dedicated sa-41 lowering for {card_name}.",
        inputs=["oracle text matching canonical sa-41 clause"],
        positive_tests=["test_p2_wire_sa_41_all_cards_exact_with_caps"],
        negative_tests=["test_p2_wire_sa_41_fail_closed_without_caps_or_none"],
        interaction_tests=["test_p2_wire_sa_41_preserves_already_exact_nodes"],
        multiplayer_tests=["test_p2_wire_sa_41_ruling_eventides_shadow_any_player"],
        privacy_tests=["test_p2_wire_sa_41_ruling_cream_of_the_crop_lki_and_edge_cases"],
        replay_tests=["test_p2_wire_sa_41_generated_programs_contract"],
        dependency_fail_closed_rationale="Verified by explicit_capabilities_gate in p2_wire_sa_41.",
    )


def _registry_with_untrusted_cap(
    cap_id: str, deps: tuple[str, ...], official_rules: list[str]
) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = [entry for entry in raw["capabilities"] if entry["id"] != cap_id]
    caps.append(
        _build_cap_entry(cap_id, cap_id, deps, official_rules, status="implemented")
    )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA41CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_p2_wire_sa_41_handlers_discovered(self) -> None:
        handlers = [h for h in discover_p2_face_handlers(refresh=True) if h.source == "p2_wire_sa_41"]
        discovered_faces = {face for h in handlers for face in h.face_names}
        self.assertEqual(discovered_faces, set(FAMILY_CARDS))

    def test_p2_wire_sa_41_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
            card = self.db.lookup(card_name)
            ir = compile_oracle_card(
                card,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_duel",
            )
            self.assertEqual(ir.status, "exact", f"{card_name} should compile exact with caps")
            for face in ir.faces:
                self.assertTrue(face.exact, f"{card_name}:{face.face_name} should be exact")
                self.assertEqual(face.residuals, ())
                sa41_nodes = [
                    n for n in face.nodes if n.template_id and n.template_id.startswith("p2-sa-41-")
                ]
                self.assertGreaterEqual(len(sa41_nodes), 1, f"{card_name} missing sa-41 node")
                for node in sa41_nodes:
                    self.assertFalse(node.lowerable)
                    self.assertTrue(node.exact)

    def test_p2_wire_sa_41_preserves_already_exact_nodes(self) -> None:
        for card_name, node_id, expected_template in ALREADY_EXACT_NODES:
            card = self.db.lookup(card_name)
            ir = compile_oracle_card(
                card,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_duel",
            )
            node = next(n for n in ir.faces[0].nodes if n.node_id == node_id)
            self.assertTrue(node.exact)
            self.assertTrue(node.lowerable)
            self.assertEqual(node.template_id, expected_template)

    def test_p2_wire_sa_41_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, deps, official_rules in _WIRED_CAP_SPECS:
            card = self.db.lookup(card_name)
            reg_missing = registry_without_cap(_DEFAULT_REGISTRY_PATH, cap_id)
            ir_missing = compile_oracle_card(
                card,
                capability_registry=reg_missing,
                capability_profile="commander_duel",
            )
            self.assertNotEqual(ir_missing.status, "exact")
            blockers_missing = {
                b for f in ir_missing.faces for r in f.residuals for b in r.blockers
            }
            self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

            ir_none = compile_oracle_card(
                card,
                capability_registry=None,
                capability_profile="commander_duel",
            )
            self.assertNotEqual(ir_none.status, "exact")
            blockers_none = {
                b for f in ir_none.faces for r in f.residuals for b in r.blockers
            }
            self.assertIn(f"capability:{cap_id}", blockers_none)

            reg_untrusted = _registry_with_untrusted_cap(cap_id, deps, official_rules)
            ir_untrusted = compile_oracle_card(
                card,
                capability_registry=reg_untrusted,
                capability_profile="commander_duel",
            )
            self.assertNotEqual(ir_untrusted.status, "exact")

    def test_p2_wire_sa_41_generated_programs_contract(self) -> None:
        for card_name in FAMILY_CARDS:
            card = self.db.lookup(card_name)
            programs = generated_programs(
                self.db,
                card,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_duel",
            )
            self.assertIsInstance(programs, (list, tuple))
            for prog in programs:
                self.assertEqual(prog.oracle_id, card.oracle_id)
                self.assertTrue(prog.key)

    def test_p2_wire_sa_41_fragment_metadata(self) -> None:
        self.assertTrue(_FRAGMENT_PATH.exists())
        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["status"], "ready-to-wire")
        self.assertEqual(len(fragment["cards"]), 6)
        self.assertEqual(len(fragment["capabilities"]), 6)
        for cap in fragment["capabilities"]:
            self.assertEqual(cap["status"], "ready-to-wire")
            self.assertEqual(cap["blockers"], [])


class P2WireSA41RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_41_ruling_cream_of_the_crop_lki_and_edge_cases(self) -> None:
        # Power 0: no effect
        zero = resolve_cream_of_the_crop_trigger(
            library_top_to_bottom=["A", "B", "C"],
            creature_power=0,
        )
        self.assertFalse(zero.performed)
        self.assertEqual(zero.looked_cards, ())

        # Power 1: look at top card, leave it on top
        one = resolve_cream_of_the_crop_trigger(
            library_top_to_bottom=["A", "B", "C"],
            creature_power=1,
        )
        self.assertTrue(one.performed)
        self.assertEqual(one.kept_on_top, "A")
        self.assertEqual(one.put_on_bottom, ())

        # Left battlefield: use LKI power
        lki = resolve_cream_of_the_crop_trigger(
            library_top_to_bottom=["A", "B", "C", "D"],
            creature_power=None,
            creature_on_battlefield=False,
            last_known_power=3,
            chosen_top_card="C",
            bottom_order=["B", "A"],
        )
        self.assertTrue(lki.used_lki)
        self.assertEqual(lki.kept_on_top, "C")
        self.assertEqual(lki.put_on_bottom, ("B", "A"))

    def test_p2_wire_sa_41_ruling_eventides_shadow_any_player(self) -> None:
        res = resolve_eventides_shadow(
            permanents_counters={
                "p1_perm": {"+1/+1": 2},
                "p2_perm": {"loyalty": 3, "charge": 1},
            },
            permanent_controllers={"p1_perm": "p1", "p2_perm": "p2"},
            removals=[
                CounterRemovalChoice("p1_perm", "p1", "+1/+1", 1),
                CounterRemovalChoice("p2_perm", "p2", "loyalty", 2),
                CounterRemovalChoice("p2_perm", "p2", "charge", 1),
            ],
        )
        self.assertEqual(res.removed_total, 4)
        self.assertEqual(res.cards_drawn, 4)
        self.assertEqual(res.life_lost, 4)
        self.assertEqual(res.updated_counters["p1_perm"], {"+1/+1": 1})
        self.assertEqual(res.updated_counters["p2_perm"], {"loyalty": 1})

    def test_p2_wire_sa_41_ruling_ferrafor_etb_resolution_count(self) -> None:
        res = resolve_ferrafor_etb_trigger(
            target_player="p2",
            creatures_by_controller={
                "p1": [{"+1/+1": 10}],
                "p2": [{"+1/+1": 2, "shield": 1}, {"-1/-1": 2}],
            },
        )
        self.assertEqual(res.total_counters, 5)
        self.assertEqual(res.tokens_created, 5)
        self.assertEqual(res.token_spec["name"], "Saproling")

    def test_p2_wire_sa_41_ruling_haunting_voyage_type_and_foretell(self) -> None:
        valid_types = ("Zombie", "Elf", "Ox", "Coward")
        gy = [
            {"card_id": "z1", "card_types": ("Creature",), "subtypes": ("Zombie",)},
            {"card_id": "z2", "card_types": ("Creature",), "subtypes": ("Zombie",)},
            {"card_id": "z3", "card_types": ("Creature",), "subtypes": ("Zombie",)},
            {"card_id": "e1", "card_types": ("Creature",), "subtypes": ("Elf",)},
        ]
        # Reject non-creature types
        for bad_type in ("artifact", "snow", "Aura"):
            with self.assertRaises(ValueError):
                resolve_haunting_voyage(
                    chosen_creature_type=bad_type,
                    valid_creature_types=valid_types,
                    graveyard_cards=gy,
                )

        # Normal cast: up to 2
        normal = resolve_haunting_voyage(
            chosen_creature_type="Zombie",
            valid_creature_types=valid_types,
            graveyard_cards=gy,
            was_foretold=False,
            chosen_card_ids=["z1", "z3"],
        )
        self.assertEqual(normal.returned_cards, ("z1", "z3"))

        # Foretold: all matching
        foretold = resolve_haunting_voyage(
            chosen_creature_type="Zombie",
            valid_creature_types=valid_types,
            graveyard_cards=gy,
            was_foretold=True,
        )
        self.assertEqual(foretold.returned_cards, ("z1", "z2", "z3"))

    def test_p2_wire_sa_41_ruling_hoarders_greed_mandatory_repeat(self) -> None:
        # Wins twice, ties third (tie is NOT a win -> stops)
        res = resolve_hoarders_greed(clash_pairs_mv=[(5, 2), (4, 1), (3, 3), (9, 0)])
        self.assertEqual(res.iterations, 3)
        self.assertEqual(res.total_life_lost, 6)
        self.assertEqual(res.total_cards_drawn, 6)
        self.assertTrue(res.rounds[0].controller_won)
        self.assertTrue(res.rounds[1].controller_won)
        self.assertFalse(res.rounds[2].controller_won)

    def test_p2_wire_sa_41_ruling_incremental_blight_three_distinct(self) -> None:
        res = resolve_incremental_blight(
            target_creatures=["c1", "c2", "c3"],
            legal_creatures=["c1", "c2", "c3", "c4"],
        )
        self.assertEqual(res.allocations, (("c1", 1), ("c2", 2), ("c3", 3)))
        self.assertEqual(res.total_counters, 6)

        with self.assertRaises(ValueError):
            resolve_incremental_blight(
                target_creatures=["c1", "c1", "c2"],
                legal_creatures=["c1", "c2", "c3"],
            )
        with self.assertRaises(ValueError):
            resolve_incremental_blight(
                target_creatures=["c1", "c2", "c3"],
                legal_creatures=["c1", "c2"],
            )


if __name__ == "__main__":
    unittest.main()
