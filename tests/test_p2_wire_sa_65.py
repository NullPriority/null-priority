"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-65``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_65 import (
    CAP_GARRUK_EMBLEM,
    CAP_GENERATORIUM_DRAW,
    CAP_GENERATORIUM_REPLACE,
    CAP_HELLKITE_CAST,
    CAP_HOURGLASS_MANA,
    CAP_HOURGLASS_REANIMATE,
    CAP_TASKMASTER_CAST,
    CAP_THRINAX_ETB,
    GARRUK_EMBLEM_ABILITY_TEXT,
    GarrukEmblemSpec,
    SaprolingTokenSpec,
    apply_izzet_generatorium_energy_replacement,
    can_activate_izzet_generatorium_draw,
    create_garruk_opponent_emblem,
    graveyard_card_mana_value,
    resolve_garruk_emblem_attack_trigger,
    resolve_gluttonous_hellkite_cast_trigger,
    resolve_hideous_taskmaster_cast_trigger,
    resolve_hourglass_mana_ability,
    resolve_hourglass_reanimate_ability,
    resolve_infested_thrinax_death_trigger,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_65_capabilities.json"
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
    else:
        caps[:] = [c for c in caps if c["id"] not in removed]
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def _registry_untrusted(base: CapabilityRegistry, *cap_ids: str) -> CapabilityRegistry:
    targets = set(cap_ids)
    raw = _load_raw_registry()
    caps = raw["capabilities"]
    items = caps.values() if isinstance(caps, dict) else caps
    for entry in items:
        if entry["id"] in targets:
            entry["status"] = "implemented"
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


class P2WireSa65Tests(unittest.TestCase):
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

        progs = generated_programs(
            self.db,
            card,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertIsInstance(progs, list)

        # Fail-closed when any required capability is missing
        missing_reg = _registry_without(self.base_reg, *cap_ids)
        ir_missing = compile_oracle_card(card, capability_registry=missing_reg, capability_profile=PROFILE)
        self.assertNotEqual(ir_missing.status, "exact")
        blockers = {b for r in ir_missing.material_residuals for b in r.blockers}
        for cap_id in cap_ids:
            self.assertIn(f"capability:missing:{cap_id}", blockers)

        # Fail-closed when registry is None
        ir_none = compile_oracle_card(card, capability_registry=None, capability_profile=PROFILE)
        self.assertNotEqual(ir_none.status, "exact")
        none_blockers = {b for r in ir_none.material_residuals for b in r.blockers}
        for cap_id in cap_ids:
            self.assertIn(f"capability:{cap_id}", none_blockers)

        # Fail-closed when capability is present but untrusted ("implemented")
        untrusted_reg = _registry_untrusted(self.reg_with_caps, *cap_ids)
        ir_untrusted = compile_oracle_card(card, capability_registry=untrusted_reg, capability_profile=PROFILE)
        self.assertNotEqual(ir_untrusted.status, "exact")

    def test_p2_wire_sa_65_garruk_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Garruk, Apex Predator",
            (CAP_GARRUK_EMBLEM,),
            expected_node_count=4,
            preserved_templates={
                0: "destroy-target-planeswalker-another-v2",
                1: "create-fixed-creature-token-v2",
                2: "fixed-effect-clause-sequence-v1",
            },
        )

    def test_p2_wire_sa_65_garruk_rulings(self) -> None:
        emblem = create_garruk_opponent_emblem("p1", "p2")
        self.assertIsInstance(emblem, GarrukEmblemSpec)
        self.assertEqual(emblem.owner, "p2")
        self.assertEqual(emblem.controller, "p2")
        self.assertEqual(emblem.ability_text, GARRUK_EMBLEM_ABILITY_TEXT)

        # Triggers when attacking the emblem's controller (player)
        pump = resolve_garruk_emblem_attack_trigger(
            emblem,
            defending_target_kind="player",
            defending_player="p2",
            attacker_id="c1",
        )
        self.assertIsNotNone(pump)
        assert pump is not None
        self.assertEqual(pump["power_bonus"], 5)
        self.assertEqual(pump["toughness_bonus"], 5)
        self.assertEqual(pump["granted_keywords"], ("trample",))

        # Ruling: does NOT trigger when a creature attacks a planeswalker
        self.assertIsNone(
            resolve_garruk_emblem_attack_trigger(
                emblem,
                defending_target_kind="planeswalker",
                defending_player="p2",
                attacker_id="c1",
            )
        )
        # Does NOT trigger when attacking another player
        self.assertIsNone(
            resolve_garruk_emblem_attack_trigger(
                emblem,
                defending_target_kind="player",
                defending_player="p3",
                attacker_id="c1",
            )
        )
        with self.assertRaises(ValueError):
            create_garruk_opponent_emblem("p1", "p1")

    def test_p2_wire_sa_65_hellkite_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Gluttonous Hellkite",
            (CAP_HELLKITE_CAST,),
            expected_node_count=2,
            preserved_templates={1: "printed-keyword-list-v1"},
        )

    def test_p2_wire_sa_65_hellkite_rulings(self) -> None:
        # Ruling: uses actual sacrificed count, not X
        res = resolve_gluttonous_hellkite_cast_trigger(
            x_value=3,
            player_creature_counts={"p1": 1, "p2": 3, "p3": 0},
        )
        self.assertEqual(res["sacrificed_by_player"], {"p1": 1, "p2": 3, "p3": 0})
        self.assertEqual(res["total_sacrificed"], 4)
        self.assertEqual(res["etb_plus_one_counters"], 8)

        # Ruling: trigger resolves even if Hellkite left the stack (no counters placed)
        countered = resolve_gluttonous_hellkite_cast_trigger(
            x_value=2,
            player_creature_counts={"p1": 2, "p2": 2},
            spell_still_on_stack=False,
        )
        self.assertEqual(countered["total_sacrificed"], 4)
        self.assertEqual(countered["etb_plus_one_counters"], 0)

    def test_p2_wire_sa_65_taskmaster_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Hideous Taskmaster",
            (CAP_TASKMASTER_CAST,),
            expected_node_count=5,
            preserved_templates={
                0: "devoid-colorless-characteristic-definition-v1",
                2: "printed-keyword-list-v1",
                3: "printed-keyword-list-v1",
                4: "fixed-keyword-annihilator-event-effect-v1",
            },
        )

    def test_p2_wire_sa_65_taskmaster_rulings(self) -> None:
        # Up to one target per opponent; resolves even if Taskmaster leaves the stack
        res = resolve_hideous_taskmaster_cast_trigger(
            "p1",
            {"p2": "c2", "p3": None},
            opponent_creatures={"p2": ("c2", "c9"), "p3": ("c3",)},
            spell_still_on_stack=False,
        )
        self.assertEqual(len(res["gained_creatures"]), 1)
        gained = res["gained_creatures"][0]
        self.assertEqual(gained["creature_id"], "c2")
        self.assertEqual(gained["new_controller"], "p1")
        self.assertTrue(gained["untap"])
        self.assertEqual(gained["granted_keywords"], ("trample", "haste", "annihilator 1"))

        with self.assertRaises(ValueError):
            resolve_hideous_taskmaster_cast_trigger(
                "p1",
                {"p2": "illegal"},
                opponent_creatures={"p2": ("c2",)},
            )

    def test_p2_wire_sa_65_hourglass_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Hourglass of the Lost",
            (CAP_HOURGLASS_MANA, CAP_HOURGLASS_REANIMATE),
            expected_node_count=2,
        )

    def test_p2_wire_sa_65_hourglass_rulings(self) -> None:
        mana = resolve_hourglass_mana_ability(1)
        self.assertEqual(mana["mana_added"], "{W}")
        self.assertEqual(mana["new_time_counters"], 2)

        # Ruling: {X} in graveyard is 0 (CR 202.3e)
        self.assertEqual(graveyard_card_mana_value(1, has_x_in_cost=True), 1)
        graveyard = (
            {"id": "x_creature", "types": ("creature",), "mana_value": 1, "has_x_in_cost": True},
            {"id": "land_1", "types": ("land",), "mana_value": 0},
            {"id": "sorcery_1", "types": ("sorcery",), "mana_value": 1},
            {"id": "enchant_2", "types": ("enchantment",), "mana_value": 2},
        )
        reanim = resolve_hourglass_reanimate_ability(
            x_value=1,
            current_time_counters=2,
            graveyard_cards=graveyard,
            can_activate_as_sorcery=True,
        )
        self.assertEqual(reanim["returned_card_ids"], ("x_creature",))
        self.assertEqual(reanim["new_time_counters"], 1)
        self.assertTrue(reanim["exile_source"])

        with self.assertRaises(ValueError):
            resolve_hourglass_reanimate_ability(1, 2, graveyard, can_activate_as_sorcery=False)
        with self.assertRaises(ValueError):
            resolve_hourglass_reanimate_ability(3, 2, graveyard, can_activate_as_sorcery=True)

    def test_p2_wire_sa_65_thrinax_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Infested Thrinax",
            (CAP_THRINAX_ETB,),
            expected_node_count=2,
            preserved_templates={0: "printed-flash-cast-permission-v1"},
        )

    def test_p2_wire_sa_65_thrinax_rulings(self) -> None:
        # Ruling: uses LKI power of the dying nontoken creature you control
        tokens = resolve_infested_thrinax_death_trigger(
            "p1",
            dying_controller="p1",
            is_token=False,
            last_known_power=4,
            delayed_trigger_active=True,
        )
        self.assertEqual(len(tokens), 4)
        self.assertIsInstance(tokens[0], SaprolingTokenSpec)
        self.assertEqual(tokens[0].colors, ("G",))
        self.assertEqual(tokens[0].subtypes, ("Saproling",))

        # Tokens, opponent creatures, negative power, or inactive delayed trigger make 0
        self.assertEqual(
            resolve_infested_thrinax_death_trigger(
                "p1", dying_controller="p1", is_token=True, last_known_power=3
            ),
            (),
        )
        self.assertEqual(
            resolve_infested_thrinax_death_trigger(
                "p1", dying_controller="p2", is_token=False, last_known_power=3
            ),
            (),
        )
        self.assertEqual(
            resolve_infested_thrinax_death_trigger(
                "p1", dying_controller="p1", is_token=False, last_known_power=-2
            ),
            (),
        )
        self.assertEqual(
            resolve_infested_thrinax_death_trigger(
                "p1",
                dying_controller="p1",
                is_token=False,
                last_known_power=3,
                delayed_trigger_active=False,
            ),
            (),
        )

    def test_p2_wire_sa_65_generatorium_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Izzet Generatorium",
            (CAP_GENERATORIUM_REPLACE, CAP_GENERATORIUM_DRAW),
            expected_node_count=2,
        )

    def test_p2_wire_sa_65_generatorium_rulings(self) -> None:
        # Ruling: 0 stays 0; multiple Generatoriums stack additively
        self.assertEqual(apply_izzet_generatorium_energy_replacement(0, generatorium_count=2), 0)
        self.assertEqual(apply_izzet_generatorium_energy_replacement(2, generatorium_count=1), 3)
        self.assertEqual(apply_izzet_generatorium_energy_replacement(2, generatorium_count=2), 4)
        self.assertEqual(apply_izzet_generatorium_energy_replacement(2, generatorium_count=3), 5)

        # Draw activation requires paid + lost >= 4 this turn
        self.assertFalse(can_activate_izzet_generatorium_draw(2, 1))
        self.assertTrue(can_activate_izzet_generatorium_draw(3, 1))
        self.assertTrue(can_activate_izzet_generatorium_draw(0, 4))


if __name__ == "__main__":
    unittest.main()
