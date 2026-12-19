"""Unit tests for P2 shared-mechanic family ``p2-trample-men``."""

from __future__ import annotations

import random
import unittest

from quorune.rules.p2_trample_menace import (
    ABADDON_NAME,
    ANIKTHEA_NAME,
    BlockerCombatState,
    CAPABILITY_MANIFEST,
    CRIMSON_HONOR_GUARD_NAME,
    FAMILY_CARDS,
    FAMILY_ID,
    HOOK_SPECS,
    KARI_ZEV_NAME,
    MENACE_CARDS,
    MOLDGRAF_MONSTROSITY_NAME,
    RAGAVAN_TOKEN_NAME,
    TRAMPLE_CARDS,
    UMARO_NAME,
    UmaroMode,
    VINCENT_NAME,
    abaddon_grants_cascade,
    abaddon_life_lost_total,
    anikthea_grants_menace,
    assign_trample_damage,
    build_anikthea_token_copy,
    choose_umaro_mode_at_random,
    count_vincent_counter_triggers,
    create_ragavan_token_spec,
    exile_ragavan_at_end_of_combat,
    has_menace,
    has_trample,
    is_legal_anikthea_graveyard_target,
    is_legal_menace_block,
    player_controls_commander,
    resolve_crimson_honor_guard_end_step,
    resolve_moldgraf_monstrosity_dies,
    resolve_umaro_mode,
    resolve_vincent_chaos_trigger,
)


class P2FamilyManifestTests(unittest.TestCase):
    def test_manifest_covers_all_seven_cards(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-trample-men")
        self.assertEqual(len(TRAMPLE_CARDS), 4)
        self.assertEqual(len(MENACE_CARDS), 3)
        self.assertEqual(len(FAMILY_CARDS), 7)
        self.assertEqual(set(CAPABILITY_MANIFEST), set(FAMILY_CARDS))
        self.assertEqual({spec["card"] for spec in HOOK_SPECS}, set(FAMILY_CARDS))
        expected = {
            CRIMSON_HONOR_GUARD_NAME,
            MOLDGRAF_MONSTROSITY_NAME,
            UMARO_NAME,
            ABADDON_NAME,
            KARI_ZEV_NAME,
            VINCENT_NAME,
            ANIKTHEA_NAME,
        }
        self.assertEqual(set(FAMILY_CARDS), expected)


class SharedTrampleAndMenaceTests(unittest.TestCase):
    def test_keyword_helpers(self) -> None:
        self.assertTrue(has_trample(["Trample", "Haste"]))
        self.assertFalse(has_trample(["Menace"]))
        self.assertTrue(has_menace(["First strike", "menace"]))
        self.assertFalse(has_menace(["Trample"]))

    def test_menace_blocking_legality(self) -> None:
        self.assertTrue(is_legal_menace_block(0, has_menace_kw=True))
        self.assertFalse(is_legal_menace_block(1, has_menace_kw=True))
        self.assertTrue(is_legal_menace_block(2, has_menace_kw=True))
        self.assertTrue(is_legal_menace_block(3, has_menace_kw=True))
        self.assertTrue(is_legal_menace_block(1, has_menace_kw=False))
        with self.assertRaises(ValueError):
            is_legal_menace_block(-1)

    def test_trample_damage_assignment(self) -> None:
        unblocked = assign_trample_damage(8, ())
        self.assertEqual(unblocked.blocker_damage, ())
        self.assertEqual(unblocked.excess_to_defender, 8)

        # Single blocker with 3 toughness, 1 already marked => 2 lethal, 6 trample
        res = assign_trample_damage(
            8,
            (BlockerCombatState(ref="b1", toughness=3, marked_damage=1),),
            has_trample_kw=True,
        )
        self.assertEqual(res.blocker_damage, (("b1", 2),))
        self.assertEqual(res.excess_to_defender, 6)
        self.assertEqual(res.total_assigned(), 8)

        # Multiple blockers + deathtouch => 1 lethal each
        dt = assign_trample_damage(
            5,
            (
                BlockerCombatState(ref="b1", toughness=6),
                BlockerCombatState(ref="b2", toughness=4),
            ),
            has_trample_kw=True,
            has_deathtouch_kw=True,
        )
        self.assertEqual(dt.blocker_damage, (("b1", 1), ("b2", 1)))
        self.assertEqual(dt.excess_to_defender, 3)

        # Without trample => no excess rolls over to defender
        no_trample = assign_trample_damage(
            8,
            (BlockerCombatState(ref="b1", toughness=3),),
            has_trample_kw=False,
        )
        self.assertEqual(no_trample.blocker_damage, (("b1", 8),))
        self.assertEqual(no_trample.excess_to_defender, 0)


class CrimsonHonorGuardTests(unittest.TestCase):
    def test_end_step_checks_current_commander_control(self) -> None:
        perms = [
            {"ref": "p1", "zone": "battlefield", "controller": "seat_a", "is_commander": True},
            {"ref": "p2", "zone": "battlefield", "controller": "seat_b", "is_commander": False},
            {"ref": "p3", "zone": "command", "controller": "seat_b", "is_commander": True},
        ]
        self.assertTrue(player_controls_commander(perms, "seat_a"))
        self.assertFalse(player_controls_commander(perms, "seat_b"))

        res_a = resolve_crimson_honor_guard_end_step("seat_a", perms)
        self.assertTrue(res_a.controlled_a_commander)
        self.assertEqual(res_a.damage_dealt, 0)

        res_b = resolve_crimson_honor_guard_end_step("seat_b", perms)
        self.assertFalse(res_b.controlled_a_commander)
        self.assertEqual(res_b.damage_dealt, 4)


class MoldgrafMonstrosityTests(unittest.TestCase):
    def test_exiles_self_and_returns_two_other_creatures(self) -> None:
        gy = [
            {"ref": "moldgraf", "type_line": "Creature — Insect"},
            {"ref": "non_cr", "type_line": "Sorcery"},
            {"ref": "c1", "type_line": "Creature — Elf"},
            {"ref": "c2", "type_line": "Artifact Creature — Golem"},
            {"ref": "c3", "type_line": "Legendary Creature — Dragon"},
        ]
        res = resolve_moldgraf_monstrosity_dies(
            "moldgraf",
            gy,
            choose_indices=lambda n, k: (0, 2),
        )
        self.assertTrue(res.exiled_self)
        self.assertEqual(res.returned_refs, ("c1", "c3"))
        self.assertNotIn("moldgraf", res.returned_refs)

    def test_still_returns_when_already_left_graveyard(self) -> None:
        gy = [{"ref": "only_one", "type_line": "Creature — Bear"}]
        res = resolve_moldgraf_monstrosity_dies("moldgraf", gy, rng=random.Random(42))
        self.assertFalse(res.exiled_self)
        self.assertEqual(res.returned_refs, ("only_one",))

    def test_empty_eligible_graveyard_returns_none(self) -> None:
        gy = [
            {"ref": "moldgraf", "type_line": "Creature — Insect"},
            {"ref": "land", "type_line": "Basic Land — Forest"},
        ]
        res = resolve_moldgraf_monstrosity_dies("moldgraf", gy)
        self.assertTrue(res.exiled_self)
        self.assertEqual(res.returned_refs, ())


class UmaroRagingYetiTests(unittest.TestCase):
    def test_random_mode_selection_and_all_three_modes(self) -> None:
        self.assertIs(choose_umaro_mode_at_random(choose_index=lambda _: 0), UmaroMode.PUMP_TRAMPLE)
        self.assertIs(choose_umaro_mode_at_random(choose_index=lambda _: 1), UmaroMode.WHEEL)
        self.assertIs(choose_umaro_mode_at_random(choose_index=lambda _: 2), UmaroMode.BURN)

        bf = [
            {"ref": "umaro", "controller": "p1", "type_line": "Legendary Creature — Yeti Berserker"},
            {"ref": "ally", "controller": "p1", "type_line": "Creature — Goblin"},
            {"ref": "foe", "controller": "p2", "type_line": "Creature — Knight"},
            {"ref": "rock", "controller": "p1", "type_line": "Artifact"},
        ]
        pump = resolve_umaro_mode(
            UmaroMode.PUMP_TRAMPLE,
            source_ref="umaro",
            controller="p1",
            battlefield_permanents=bf,
        )
        self.assertEqual(pump.buffed_creature_refs, ("ally",))
        self.assertEqual(pump.power_delta, 3)
        self.assertEqual(pump.toughness_delta, 0)
        self.assertEqual(pump.granted_keywords, ("trample",))

        wheel = resolve_umaro_mode(
            UmaroMode.WHEEL,
            source_ref="umaro",
            controller="p1",
            hand_cards=[{"ref": "h1"}, {"ref": "h2"}],
        )
        self.assertEqual(wheel.discarded_hand_refs, ("h1", "h2"))
        self.assertEqual(wheel.draw_count, 4)

        burn = resolve_umaro_mode(
            UmaroMode.BURN,
            source_ref="umaro",
            controller="p1",
            burn_target_ref="foe",
        )
        self.assertEqual(burn.damage_target_ref, "foe")
        self.assertEqual(burn.damage_dealt, 5)

        with self.assertRaises(ValueError):
            resolve_umaro_mode(UmaroMode.BURN, source_ref="umaro", controller="p1")


class AbaddonTheDespoilerTests(unittest.TestCase):
    def test_cascade_grant_conditions(self) -> None:
        life_lost = {"p1": 10, "p2": 3, "p3": 2, "p4": 0}
        self.assertEqual(abaddon_life_lost_total("p1", life_lost), 5)

        self.assertTrue(
            abaddon_grants_cascade(
                abaddon_controller="p1",
                active_seat="p1",
                spell_controller="p1",
                spell_origin="hand",
                spell_mana_value=5,
                life_lost_by_seat=life_lost,
            )
        )
        self.assertFalse(
            abaddon_grants_cascade(
                abaddon_controller="p1",
                active_seat="p1",
                spell_controller="p1",
                spell_origin="hand",
                spell_mana_value=6,
                life_lost_by_seat=life_lost,
            )
        )
        # Non-hand origin (e.g., cascade exile cast) does not get cascade
        self.assertFalse(
            abaddon_grants_cascade(
                abaddon_controller="p1",
                active_seat="p1",
                spell_controller="p1",
                spell_origin="exile",
                spell_mana_value=2,
                life_lost_by_seat=life_lost,
            )
        )
        # Not controller's turn
        self.assertFalse(
            abaddon_grants_cascade(
                abaddon_controller="p1",
                active_seat="p2",
                spell_controller="p1",
                spell_origin="hand",
                spell_mana_value=0,
                life_lost_by_seat=life_lost,
            )
        )
        # Zero life lost still grants cascade to MV 0 spell from hand
        self.assertTrue(
            abaddon_grants_cascade(
                abaddon_controller="p1",
                active_seat="p1",
                spell_controller="p1",
                spell_origin="hand",
                spell_mana_value=0,
                life_lost_by_seat={"p1": 0, "p2": 0},
            )
        )


class KariZevSkyshipRaiderTests(unittest.TestCase):
    def test_ragavan_token_and_end_of_combat_exile(self) -> None:
        ragavan = create_ragavan_token_spec(
            token_ref="tok_rag_1",
            controller="p1",
            attacking_target_ref="p2",
        )
        self.assertEqual(ragavan.name, RAGAVAN_TOKEN_NAME)
        self.assertEqual(ragavan.supertypes, ("Legendary",))
        self.assertEqual(ragavan.types, ("Creature",))
        self.assertEqual(ragavan.subtypes, ("Monkey",))
        self.assertEqual(ragavan.colors, ("R",))
        self.assertEqual((ragavan.power, ragavan.toughness), (2, 1))
        self.assertTrue(ragavan.tapped)
        self.assertTrue(ragavan.attacking)
        self.assertFalse(ragavan.triggers_attack_abilities)
        self.assertTrue(ragavan.exile_at_end_of_combat)

        tokens = [
            {"ref": "tok_rag_1", "name": "Ragavan"},
            {"ref": "tok_other", "name": "Treasure"},
        ]
        exiled, remaining = exile_ragavan_at_end_of_combat("tok_rag_1", tokens)
        self.assertTrue(exiled)
        self.assertEqual(remaining, ({"ref": "tok_other", "name": "Treasure"},))


class VincentVengefulAtonerTests(unittest.TestCase):
    def test_counter_trigger_batches_per_damaged_player(self) -> None:
        events = [
            {"source_controller": "p1", "damaged_player": "p2", "amount": 3, "is_combat_damage": True},
            {"source_controller": "p1", "damaged_player": "p2", "amount": 2, "is_combat_damage": True},
            {"source_controller": "p1", "damaged_player": "p3", "amount": 1, "is_combat_damage": True},
            {"source_controller": "p1", "damaged_player": "p4", "amount": 4, "is_combat_damage": False},
            {"source_controller": "p2", "damaged_player": "p1", "amount": 5, "is_combat_damage": True},
        ]
        self.assertEqual(count_vincent_counter_triggers("p1", events), 2)

    def test_chaos_checks_power_threshold_at_resolution(self) -> None:
        seats = ("p1", "p2", "p3", "p4")
        below = resolve_vincent_chaos_trigger(
            controller="p1",
            damaged_opponent="p2",
            combat_damage_amount=6,
            vincent_power_at_resolution=6,
            all_seats=seats,
        )
        self.assertFalse(below.triggered)
        self.assertEqual(below.damage_by_opponent, ())

        at_threshold = resolve_vincent_chaos_trigger(
            controller="p1",
            damaged_opponent="p2",
            combat_damage_amount=7,
            vincent_power_at_resolution=7,
            all_seats=seats,
        )
        self.assertTrue(at_threshold.triggered)
        self.assertEqual(at_threshold.damage_per_other_opponent, 7)
        self.assertEqual(at_threshold.damage_by_opponent, (("p3", 7), ("p4", 7)))


class AniktheaHandOfErebosTests(unittest.TestCase):
    def test_static_menace_grant_only_other_enchantment_creatures(self) -> None:
        self.assertFalse(
            anikthea_grants_menace(
                anikthea_ref="anik",
                anikthea_controller="p1",
                candidate_permanent={
                    "ref": "anik",
                    "controller": "p1",
                    "type_line": "Legendary Enchantment Creature — Demigod",
                },
            )
        )
        self.assertTrue(
            anikthea_grants_menace(
                anikthea_ref="anik",
                anikthea_controller="p1",
                candidate_permanent={
                    "ref": "tok1",
                    "controller": "p1",
                    "type_line": "Enchantment Creature — Zombie",
                },
            )
        )
        self.assertFalse(
            anikthea_grants_menace(
                anikthea_ref="anik",
                anikthea_controller="p1",
                candidate_permanent={
                    "ref": "plain_ench",
                    "controller": "p1",
                    "type_line": "Enchantment",
                },
            )
        )

    def test_non_aura_graveyard_target_and_token_copy(self) -> None:
        aura = {
            "ref": "g_aura",
            "zone": "graveyard",
            "owner": "p1",
            "type_line": "Enchantment — Aura",
        }
        ench = {
            "ref": "g_ench",
            "name": "Mirari's Wake",
            "zone": "graveyard",
            "owner": "p1",
            "type_line": "Enchantment",
            "oracle_text": "Creatures you control get +1/+1.",
        }
        self.assertFalse(is_legal_anikthea_graveyard_target(aura, controller="p1"))
        self.assertTrue(is_legal_anikthea_graveyard_target(ench, controller="p1"))

        tok = build_anikthea_token_copy(ench, token_ref="tok_wake", controller="p1")
        self.assertTrue(tok["is_token"])
        self.assertEqual(tok["colors"], ("B",))
        self.assertEqual((tok["power"], tok["toughness"]), (3, 3))
        self.assertIn("Creature", tok["types"])
        self.assertIn("Enchantment", tok["types"])
        self.assertIn("Zombie", tok["subtypes"])
        self.assertEqual(tok["copied_from_ref"], "g_ench")

        with self.assertRaises(ValueError):
            build_anikthea_token_copy(aura, token_ref="tok_bad", controller="p1")


if __name__ == "__main__":
    unittest.main()
