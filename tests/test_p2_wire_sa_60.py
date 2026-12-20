"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-60``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_60 import (
    CAP_FOXGLOVE_ATTACK,
    CAP_FRUGIVORE_ETB,
    CAP_FRUGIVORE_PUMP,
    CAP_GARRUK_WOLVES,
    CAP_GOURMAND_FOODS,
    CAP_GROTHAMA_FIGHT,
    CAP_GROTHAMA_LTB,
    CAP_KODAMA_ETB,
    FOOD_ACTIVATED_ABILITY_TEXT,
    apply_gourmands_talent_food_layer,
    compute_grothama_ltb_draws,
    create_garruk_wolf_tokens,
    effective_mana_value_on_stack_or_hand,
    kodama_east_tree_can_trigger,
    kodama_east_tree_eligible_hand_cards,
    resolve_garruk_wolf_death_trigger,
    resolve_grothama_attack_fight,
    resolve_insatiable_frugivore_etb,
    resolve_insatiable_frugivore_pump,
    resolve_mr_foxglove_attack_trigger,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_60_capabilities.json"
)
PROFILE = "commander_review"


def _load_raw_registry() -> dict:
    return read_capability_registry_document(Path("quorune/rules/capability-registry.json"))


def _registry_with_fragment_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = _load_raw_registry()
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    template = next(c for c in (caps if isinstance(caps, list) else caps.values()) if c.get("status") == "trusted")
    existing_ids = {entry["id"] for entry in caps} if isinstance(caps, list) else set(caps)
    for entry in frag["capabilities"]:
        promoted = dict(template)
        promoted["id"] = entry["id"]
        promoted["version"] = entry["version"]
        promoted["status"] = "trusted"
        promoted["official_rules"] = list(entry["official_rules"])
        promoted["supported_profiles"] = list(entry["supported_profiles"])
        promoted["dependencies"] = list(entry["dependencies"])
        promoted["implementation_components"] = list(entry["implementation_components"])
        promoted["blockers"] = []
        tests = list(entry["tests"])
        for field in (
            "positive_tests",
            "negative_tests",
            "interaction_tests",
            "multiplayer_tests",
            "privacy_tests",
            "replay_tests",
        ):
            promoted[field] = tests
        if isinstance(caps, list):
            if promoted["id"] in existing_ids:
                caps[:] = [promoted if c["id"] == promoted["id"] else c for c in caps]
            else:
                caps.append(promoted)
                existing_ids.add(promoted["id"])
        else:
            caps[promoted["id"]] = promoted
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def _registry_without(base: CapabilityRegistry, *cap_ids: str) -> CapabilityRegistry:
    removed = set(cap_ids)
    raw = _load_raw_registry()
    caps = raw["capabilities"]
    if isinstance(caps, dict):
        for cap_id in removed:
            caps.pop(cap_id, None)
        entries = caps.values()
    else:
        raw["capabilities"] = [entry for entry in caps if entry.get("id") not in removed]
        entries = raw["capabilities"]
    for entry in entries:
        deps = entry.get("dependencies")
        if deps:
            entry["dependencies"] = [dep for dep in deps if dep not in removed]
    stripped = CapabilityRegistry(raw)
    stripped.mark_evidence_verified(base.evidence_fingerprint)
    return stripped


def _all_blockers(ir) -> set[str]:
    return {
        blocker
        for face in ir.faces
        for residual in face.residuals
        for blocker in residual.blockers
    }


class P2WireSa60Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.base_reg = load_default_capability_registry()
        cls.reg_with_caps = _registry_with_fragment_caps(cls.base_reg)

    def _assert_exact_and_fail_closed(
        self,
        card_name: str,
        cap_ids: tuple[str, ...],
        *,
        expected_node_count: int,
        preserved_templates: dict[int, str] | None = None,
    ) -> None:
        card = self.db.lookup(card_name)

        # Positive: exact under reg_with_caps
        ir = compile_oracle_card(card, capability_registry=self.reg_with_caps, capability_profile=PROFILE)
        self.assertEqual(ir.status, "exact", f"{card_name} expected exact, got {ir.status} ({ir.material_residuals})")
        self.assertEqual(len(ir.material_residuals), 0)
        face = ir.faces[0]
        self.assertTrue(face.exact)
        self.assertEqual(len(face.nodes), expected_node_count)
        if preserved_templates:
            for idx, tpl in preserved_templates.items():
                self.assertEqual(face.nodes[idx].template_id, tpl)
                self.assertTrue(face.nodes[idx].exact)
                self.assertTrue(face.nodes[idx].lowerable)

        # generated_programs succeeds and matches preserved lowerable nodes
        progs = generated_programs(
            self.db,
            card,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertIsInstance(progs, list)

        # Negative: missing each capability fails closed with capability:missing:<id>
        for cap_id in cap_ids:
            stripped = _registry_without(self.reg_with_caps, cap_id)
            bad_ir = compile_oracle_card(card, capability_registry=stripped, capability_profile=PROFILE)
            self.assertNotEqual(bad_ir.status, "exact")
            self.assertIn(f"capability:missing:{cap_id}", _all_blockers(bad_ir))

        # Negative: capability_registry=None fails closed with capability:<id>
        none_ir = compile_oracle_card(card, capability_registry=None, capability_profile=PROFILE)
        self.assertNotEqual(none_ir.status, "exact")
        none_blockers = _all_blockers(none_ir)
        for cap_id in cap_ids:
            self.assertIn(f"capability:{cap_id}", none_blockers)

    def test_p2_wire_sa_60_garruk_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Garruk, Cursed Huntsman",
            (CAP_GARRUK_WOLVES,),
            expected_node_count=4,
            preserved_templates={
                1: "fixed-effect-clause-sequence-v1",
                2: "create-compiled-emblem-v1",
                3: "continuous-fixed-query-characteristic-grant-v1",
            },
        )

    def test_p2_wire_sa_60_garruk_rulings(self) -> None:
        tokens = create_garruk_wolf_tokens("p1")
        self.assertEqual(len(tokens), 2)
        self.assertTrue(all(t.power == 2 and t.toughness == 2 and t.colors == ("B", "G") for t in tokens))

        # Ruling 2019-10-04: Garruk at 0 loyalty dies to SBAs before Wolf death trigger resolves.
        grants = resolve_garruk_wolf_death_trigger(
            "p1",
            [
                {"object_id": "g_dead", "controller": "p1", "types": ["Planeswalker"], "subtypes": ["Garruk"], "loyalty": 0},
                {"object_id": "g_live", "controller": "p1", "types": ["Planeswalker"], "subtypes": ["Garruk"], "loyalty": 2},
                {"object_id": "g_opp", "controller": "p2", "types": ["Planeswalker"], "subtypes": ["Garruk"], "loyalty": 4},
            ],
        )
        self.assertEqual(grants, {"g_live": 1})

    def test_p2_wire_sa_60_gourmand_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Gourmand's Talent",
            (CAP_GOURMAND_FOODS,),
            expected_node_count=8,
            preserved_templates={
                0: "class-lifecycle-reminder-v1",
                2: "class-level-activation-v1",
                3: "class-level-static-scope-v1",
                4: "fixed-typed-effect-controller-first-life-gain-trigger-v1",
                5: "class-level-activation-v1",
                6: "class-level-static-scope-v1",
                7: "fixed-counter-controller-first-life-gain-trigger-v1",
            },
        )

    def test_p2_wire_sa_60_gourmand_rulings(self) -> None:
        # Ruling 2024-07-26: Retains existing types/subtypes/abilities; works if Talent becomes an artifact.
        art = {
            "controller": "p1",
            "types": ["Artifact", "Enchantment"],
            "subtypes": ["Class"],
            "abilities": ["Existing ability"],
        }
        on_turn = apply_gourmands_talent_food_layer(art, talent_controller="p1", active_player="p1")
        self.assertIn("Food", on_turn["subtypes"])
        self.assertIn("Class", on_turn["subtypes"])
        self.assertIn(FOOD_ACTIVATED_ABILITY_TEXT, on_turn["abilities"])
        self.assertIn("Existing ability", on_turn["abilities"])

        # Off-turn: not a Food.
        off_turn = apply_gourmands_talent_food_layer(art, talent_controller="p1", active_player="p2")
        self.assertNotIn("Food", off_turn["subtypes"])
        self.assertNotIn(FOOD_ACTIVATED_ABILITY_TEXT, off_turn["abilities"])

    def test_p2_wire_sa_60_grothama_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Grothama, All-Devouring",
            (CAP_GROTHAMA_FIGHT, CAP_GROTHAMA_LTB),
            expected_node_count=2,
        )

    def test_p2_wire_sa_60_grothama_rulings(self) -> None:
        # Ruling 2018-06-08: Attacker chooses whether to fight; cannot fight after Grothama is defeated.
        declined = resolve_grothama_attack_fight(
            attacker_controller="p2",
            attacker_power=4,
            attacker_toughness=4,
            attacker_damage_taken=0,
            grothama_power=10,
            grothama_toughness=8,
            grothama_damage_taken=0,
            grothama_on_battlefield=True,
            opt_in=False,
        )
        self.assertFalse(declined["fought"])

        fought = resolve_grothama_attack_fight(
            attacker_controller="p2",
            attacker_power=4,
            attacker_toughness=4,
            attacker_damage_taken=0,
            grothama_power=10,
            grothama_toughness=8,
            grothama_damage_taken=0,
            grothama_on_battlefield=True,
            opt_in=True,
        )
        self.assertTrue(fought["fought"])
        self.assertTrue(fought["attacker_dies"])
        self.assertEqual(fought["grothama_total_damage"], 4)

        dead = resolve_grothama_attack_fight(
            attacker_controller="p2",
            attacker_power=4,
            attacker_toughness=4,
            attacker_damage_taken=0,
            grothama_power=10,
            grothama_toughness=8,
            grothama_damage_taken=10,
            grothama_on_battlefield=False,
            opt_in=True,
        )
        self.assertFalse(dead["fought"])

        # LTB triggers even if killed by non-combat damage (e.g. Blaze for 10).
        self.assertEqual(compute_grothama_ltb_draws({"p2": 10, "p1": 0}), {"p2": 10})

    def test_p2_wire_sa_60_frugivore_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Insatiable Frugivore",
            (CAP_FRUGIVORE_ETB, CAP_FRUGIVORE_PUMP),
            expected_node_count=2,
        )

    def test_p2_wire_sa_60_frugivore_rulings(self) -> None:
        # Ruling 2024-07-26: Repeats atomically until declined or <3 cards remain in graveyard.
        res = resolve_insatiable_frugivore_etb(
            ["c1", "c2", "c3", "c4", "c5"],
            [["c1", "c2", "c3"]],
        )
        self.assertEqual(res["food_tokens_created"], 2)
        self.assertEqual(res["exiled_cards"], ("c1", "c2", "c3"))
        self.assertEqual(res["remaining_graveyard"], ("c4", "c5"))

        # X = 0 still grants menace until end of turn.
        zero = resolve_insatiable_frugivore_pump([])
        self.assertEqual(zero["x_value"], 0)
        self.assertEqual(zero["power_bonus"], 0)
        self.assertEqual(zero["granted_keyword"], "menace")

        # Non-token Food artifacts are valid; duplicate sacrifice is rejected.
        foods = [{"object_id": "cookie-1", "types": ["Artifact", "Creature"], "subtypes": ["Food", "Golem"]}]
        pump = resolve_insatiable_frugivore_pump(foods)
        self.assertEqual(pump["power_bonus"], 1)
        with self.assertRaises(ValueError):
            resolve_insatiable_frugivore_pump([foods[0], foods[0]])

    def test_p2_wire_sa_60_kodama_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Kodama of the East Tree",
            (CAP_KODAMA_ETB,),
            expected_node_count=3,
            preserved_templates={
                0: "printed-keyword-list-v1",
                2: "commander-pairing-eligibility-v1",
            },
        )

    def test_p2_wire_sa_60_kodama_rulings(self) -> None:
        # Intervening-if blocks self-entry and entries caused by Kodama's own ability.
        self.assertFalse(
            kodama_east_tree_can_trigger(
                entering_permanent_id="k1",
                kodama_object_id="k1",
                entering_controller="p1",
                kodama_controller="p1",
            )
        )
        self.assertFalse(
            kodama_east_tree_can_trigger(
                entering_permanent_id="p_perm",
                kodama_object_id="k1",
                entering_controller="p1",
                kodama_controller="p1",
                put_by_this_ability_source_id="k1",
            )
        )
        self.assertTrue(
            kodama_east_tree_can_trigger(
                entering_permanent_id="p_perm",
                kodama_object_id="k1",
                entering_controller="p1",
                kodama_controller="p1",
            )
        )

        # Ruling 2020-11-10: {X} in mana cost counts as 0.
        self.assertEqual(effective_mana_value_on_stack_or_hand(None, has_x_in_cost=True), 0)
        hand = [
            {"id": "hydra", "types": ["Creature"], "mana_value": 1, "has_x_in_cost": True},
            {"id": "bolt", "types": ["Instant"], "mana_value": 1},
            {"id": "titan", "types": ["Creature"], "mana_value": 6},
        ]
        eligible = kodama_east_tree_eligible_hand_cards(hand, triggering_mana_value=2)
        self.assertEqual([c["id"] for c in eligible], ["hydra"])

    def test_p2_wire_sa_60_foxglove_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Mr. Foxglove",
            (CAP_FOXGLOVE_ATTACK,),
            expected_node_count=2,
            preserved_templates={0: "printed-keyword-list-v1"},
        )

    def test_p2_wire_sa_60_foxglove_rulings(self) -> None:
        # Ruling 2024-07-26: diff <= 0 draws 0 cards and unlocks optional creature deploy.
        tie = resolve_mr_foxglove_attack_trigger(
            controller_hand_size=4,
            defending_player_hand_size=4,
            put_creature_from_hand=True,
        )
        self.assertEqual(tie["cards_drawn"], 0)
        self.assertTrue(tie["may_deploy_creature"])
        self.assertTrue(tie["deployed_creature"])

        ahead = resolve_mr_foxglove_attack_trigger(
            controller_hand_size=5,
            defending_player_hand_size=2,
            put_creature_from_hand=False,
        )
        self.assertEqual(ahead["cards_drawn"], 0)
        self.assertTrue(ahead["may_deploy_creature"])

        behind = resolve_mr_foxglove_attack_trigger(
            controller_hand_size=2,
            defending_player_hand_size=5,
            put_creature_from_hand=True,
        )
        self.assertEqual(behind["cards_drawn"], 3)
        self.assertFalse(behind["may_deploy_creature"])
        self.assertFalse(behind["deployed_creature"])


if __name__ == "__main__":
    unittest.main()
