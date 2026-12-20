"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A sa-61."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_61 import (
    CAPABILITY_MS_BUMBLEFLOWER_SPELL_CAST,
    CAPABILITY_PYRESWIPE_HAWK_EXPEND,
    CAPABILITY_RAPID_AUGMENTER_BASE_POWER_HASTE,
    CAPABILITY_RAPID_AUGMENTER_UNCAST_ENTRY,
    CAPABILITY_SKYFISHER_SPIDER_DIES,
    CAPABILITY_SWORD_OF_THE_SQUEAK_STATIC,
    CreaturePTCharacteristics,
    MS_BUMBLEFLOWER_NAME,
    OCTOMANCER_NAME,
    PYRESWIPE_HAWK_NAME,
    RAPID_AUGMENTER_NAME,
    SKYFISHER_SPIDER_NAME,
    SWORD_OF_THE_SQUEAK_NAME,
    check_pyreswipe_hawk_expend_6,
    compute_base_power_and_toughness,
    compute_sword_of_the_squeak_bonus,
    resolve_ms_bumbleflower_spell_trigger,
    resolve_pyreswipe_hawk_gain_control,
    resolve_rapid_augmenter_base_power_trigger,
    resolve_rapid_augmenter_uncast_trigger,
    resolve_skyfisher_spider_dies_trigger,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_61_capabilities.json"
)
PROFILE = "commander_review"


def _load_raw_registry() -> dict:
    src = Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"
    return read_capability_registry_document(src)


def _promote_entry(template: dict, entry: dict) -> dict:
    promoted = dict(template)
    promoted["id"] = entry["id"]
    promoted["version"] = entry.get("version", 1)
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
    return promoted


def _registry_with_fragment_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = _load_raw_registry()
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    template = next(c for c in caps if c.get("status") == "trusted")
    existing = {c["id"] for c in caps}
    for cap in frag["capabilities"]:
        promoted = _promote_entry(template, cap)
        if promoted["id"] in existing:
            caps[:] = [promoted if c["id"] == promoted["id"] else c for c in caps]
        else:
            caps.append(promoted)
            existing.add(promoted["id"])
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def _registry_without_cap(base: CapabilityRegistry, cap_id: str) -> CapabilityRegistry:
    raw = _load_raw_registry()
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = [c for c in raw["capabilities"] if c["id"] != cap_id]
    template = next(c for c in caps if c.get("status") == "trusted")
    existing = {c["id"] for c in caps}
    for cap in frag["capabilities"]:
        if cap["id"] == cap_id or cap["id"] in existing:
            continue
        caps.append(_promote_entry(template, cap))
        existing.add(cap["id"])
    raw["capabilities"] = caps
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def _compile(db: CardDatabase, name: str, registry: CapabilityRegistry | None):
    return compile_oracle_card(
        db.lookup(name),
        capability_registry=registry,
        capability_profile=PROFILE,
    )


def _all_blockers(ir) -> set[str]:
    out: set[str] = set()
    for res in ir.material_residuals:
        out.update(res.blockers)
    return out


class P2WireSa61Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.base_reg = load_default_capability_registry()
        cls.reg_with_caps = _registry_with_fragment_caps(cls.base_reg)

    def _assert_wired_exact_and_fail_closed(self, card_name: str, cap_ids: tuple[str, ...]) -> None:
        record = self.db.lookup(card_name)
        pos = compile_oracle_card(
            record,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertEqual(pos.status, "exact", f"{card_name} should be exact: {pos.material_residuals}")
        self.assertEqual(pos.material_residuals, ())
        programs = generated_programs(
            self.db,
            record,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertIsInstance(programs, list)

        for cap_id in cap_ids:
            missing_reg = _registry_without_cap(self.base_reg, cap_id)
            neg_missing = _compile(self.db, card_name, missing_reg)
            self.assertNotEqual(neg_missing.status, "exact")
            self.assertIn(f"capability:missing:{cap_id}", _all_blockers(neg_missing))

            neg_none = _compile(self.db, card_name, None)
            self.assertNotEqual(neg_none.status, "exact")
            self.assertIn(f"capability:{cap_id}", _all_blockers(neg_none))

    def test_p2_wire_sa_61_ms_bumbleflower_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            MS_BUMBLEFLOWER_NAME,
            (CAPABILITY_MS_BUMBLEFLOWER_SPELL_CAST,),
        )

    def test_p2_wire_sa_61_ms_bumbleflower_rulings(self) -> None:
        first = resolve_ms_bumbleflower_spell_trigger(
            resolutions_this_turn_before=0,
            trigger_spell_countered=True,
            target_opponent_id="p2",
            target_creature_id="c1",
        )
        self.assertTrue(first["resolves_before_trigger_spell"])
        self.assertTrue(first["resolved_despite_countered_spell"])
        self.assertEqual(first["target_opponent_draws"], 1)
        self.assertEqual(first["plus_one_counters_added"], 1)
        self.assertEqual(first["granted_keyword_eot"], "flying")
        self.assertEqual(first["controller_draws"], 0)

        second = resolve_ms_bumbleflower_spell_trigger(
            resolutions_this_turn_before=1,
            trigger_spell_countered=False,
            target_opponent_id="p2",
            target_creature_id="c1",
        )
        self.assertEqual(second["resolution_number_this_turn"], 2)
        self.assertEqual(second["controller_draws"], 2)

        third = resolve_ms_bumbleflower_spell_trigger(
            resolutions_this_turn_before=2,
            trigger_spell_countered=False,
            target_opponent_id="p2",
            target_creature_id="c1",
        )
        self.assertEqual(third["controller_draws"], 0)

    def test_p2_wire_sa_61_octomancer_already_exact(self) -> None:
        ir = _compile(self.db, OCTOMANCER_NAME, self.base_reg)
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.material_residuals, ())

    def test_p2_wire_sa_61_pyreswipe_hawk_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            PYRESWIPE_HAWK_NAME,
            (CAPABILITY_PYRESWIPE_HAWK_EXPEND,),
        )

    def test_p2_wire_sa_61_pyreswipe_hawk_rulings(self) -> None:
        triggers, total = check_pyreswipe_hawk_expend_6(
            mana_spent_before_spell=4,
            actual_mana_spent_on_spell=2,
            already_triggered_this_turn=False,
        )
        self.assertTrue(triggers)
        self.assertEqual(total, 6)

        again, total_again = check_pyreswipe_hawk_expend_6(
            mana_spent_before_spell=6,
            actual_mana_spent_on_spell=6,
            already_triggered_this_turn=True,
        )
        self.assertFalse(again)
        self.assertEqual(total_again, 12)

        missed_pre_entry, _ = check_pyreswipe_hawk_expend_6(
            mana_spent_before_spell=6,
            actual_mana_spent_on_spell=1,
            already_triggered_this_turn=False,
        )
        self.assertFalse(missed_pre_entry)

        left_bf = resolve_pyreswipe_hawk_gain_control(
            hawk_still_controlled_on_battlefield=False,
            target_artifact_id="art-1",
            controller_id="p1",
        )
        self.assertFalse(left_bf["control_changed"])

        ok = resolve_pyreswipe_hawk_gain_control(
            hawk_still_controlled_on_battlefield=True,
            target_artifact_id="art-1",
            controller_id="p1",
        )
        self.assertTrue(ok["control_changed"])
        self.assertEqual(ok["new_controller_id"], "p1")

    def test_p2_wire_sa_61_rapid_augmenter_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            RAPID_AUGMENTER_NAME,
            (
                CAPABILITY_RAPID_AUGMENTER_BASE_POWER_HASTE,
                CAPABILITY_RAPID_AUGMENTER_UNCAST_ENTRY,
            ),
        )

    def test_p2_wire_sa_61_rapid_augmenter_rulings(self) -> None:
        buffed_one = CreaturePTCharacteristics(
            object_id="c1",
            printed_power=1,
            printed_toughness=2,
            non_setting_power_bonus=2,
        )
        self.assertEqual(compute_base_power_and_toughness(buffed_one), (1, 2))
        res_one = resolve_rapid_augmenter_base_power_trigger(
            source_id="src",
            entering_creature=buffed_one,
            entering_controller_id="p1",
            source_controller_id="p1",
        )
        self.assertTrue(res_one["granted_haste_eot"])

        zero_zero_bonus = CreaturePTCharacteristics(
            object_id="c2",
            printed_power=0,
            printed_toughness=0,
            non_setting_power_bonus=1,
            non_setting_toughness_bonus=1,
        )
        res_zero = resolve_rapid_augmenter_base_power_trigger(
            source_id="src",
            entering_creature=zero_zero_bonus,
            entering_controller_id="p1",
            source_controller_id="p1",
        )
        self.assertFalse(res_zero["triggered"])

        cda_one = CreaturePTCharacteristics(
            object_id="c3",
            printed_power=0,
            printed_toughness=0,
            cda_power=1,
            cda_toughness=1,
        )
        res_cda = resolve_rapid_augmenter_base_power_trigger(
            source_id="src",
            entering_creature=cda_one,
            entering_controller_id="p1",
            source_controller_id="p1",
        )
        self.assertTrue(res_cda["granted_haste_eot"])

        uncast = resolve_rapid_augmenter_uncast_trigger(
            source_id="src",
            entering_creature_id="tok-1",
            entering_controller_id="p1",
            source_controller_id="p1",
            was_cast=False,
        )
        self.assertEqual(uncast["plus_one_counters_on_source"], 1)
        self.assertTrue(uncast["source_cant_be_blocked_this_turn"])

        cast = resolve_rapid_augmenter_uncast_trigger(
            source_id="src",
            entering_creature_id="c4",
            entering_controller_id="p1",
            source_controller_id="p1",
            was_cast=True,
        )
        self.assertFalse(cast["triggered"])

    def test_p2_wire_sa_61_skyfisher_spider_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            SKYFISHER_SPIDER_NAME,
            (CAPABILITY_SKYFISHER_SPIDER_DIES,),
        )

    def test_p2_wire_sa_61_skyfisher_spider_rulings(self) -> None:
        gy = [
            {"card_types": ("Creature",)},
            {"card_types": ("Artifact", "Creature")},
            {"card_types": ("Instant",)},
        ]
        declined = resolve_skyfisher_spider_dies_trigger(
            choose_to_gain_life=False,
            graveyard_cards=gy,
        )
        self.assertEqual(declined["life_gained"], 0)
        self.assertFalse(declined["exiled_source_from_graveyard"])

        accepted = resolve_skyfisher_spider_dies_trigger(
            choose_to_gain_life=True,
            graveyard_cards=gy,
            source_in_graveyard=True,
        )
        self.assertEqual(accepted["life_gained"], 2)
        self.assertTrue(accepted["exiled_source_from_graveyard"])

    def test_p2_wire_sa_61_sword_of_the_squeak_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            SWORD_OF_THE_SQUEAK_NAME,
            (CAPABILITY_SWORD_OF_THE_SQUEAK_STATIC,),
        )

    def test_p2_wire_sa_61_sword_of_the_squeak_rulings(self) -> None:
        creatures = [
            CreaturePTCharacteristics("a", 1, 1, non_setting_power_bonus=3, non_setting_toughness_bonus=3),
            CreaturePTCharacteristics("b", 4, 4, set_base_power=1, set_base_toughness=1),
            CreaturePTCharacteristics("c", 0, 0, cda_power=2, cda_toughness=1),
            CreaturePTCharacteristics("d", 0, 0, non_setting_power_bonus=1, non_setting_toughness_bonus=1),
            CreaturePTCharacteristics("e", 3, 2),
        ]
        self.assertEqual(compute_sword_of_the_squeak_bonus(creatures), (3, 3))


if __name__ == "__main__":
    unittest.main()
