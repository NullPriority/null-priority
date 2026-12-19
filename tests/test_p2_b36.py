"""Unit tests for the ``p2-b36`` shared-mechanic card batch.

Covers all 7 cards and their official rulings from ``candidate287``:
- Kefka, Dancing Mad
- Kirri, Talented Sprout
- Kynaios and Tiro of Meletis
- Lazotep Quarry
- Legions to Ashes
- Loamcrafter Faun
- Loaming Shaman
"""

from __future__ import annotations

import unittest

from quorune.errors import GameRuleError
from quorune.rules.p2_b36 import (
    FAMILY_CARDS,
    FAMILY_ID,
    P2_B36_SPEC_TABLE,
    apnap_order,
    build_lazotep_zombie_copy_token,
    is_legal_kirri_regrow_target,
    is_legal_legions_to_ashes_target,
    kefka_exile_random_from_graveyards,
    kefka_has_indestructible,
    kirri_power_toughness_bonus,
    lazotep_quarry_any_color_mana,
    lazotep_quarry_can_activate_eternalize,
    lazotep_quarry_colorless_mana,
    resolve_kefka_end_step_casts,
    resolve_kirri_postcombat_regrow,
    resolve_kynaios_and_tiro_end_step,
    resolve_lazotep_quarry_eternalize,
    resolve_legions_to_ashes,
    resolve_loamcrafter_faun_etb,
    resolve_loamcrafter_reflexive_trigger,
    resolve_loaming_shaman_etb,
    state_replay_hash,
    validate_loamcrafter_reflexive_targets,
    validate_loaming_shaman_targets,
)


class P2B36MetadataTests(unittest.TestCase):
    def test_spec_table_covers_all_seven_cards(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b36")
        self.assertEqual(len(FAMILY_CARDS), 7)
        self.assertEqual(set(P2_B36_SPEC_TABLE.keys()), set(FAMILY_CARDS))
        for name, spec in P2_B36_SPEC_TABLE.items():
            self.assertEqual(spec["family"], FAMILY_ID, name)
            self.assertTrue(spec["capability_id"], name)
            self.assertTrue(spec["official_rules"], name)

    def test_apnap_order_rotates_from_active_seat(self) -> None:
        self.assertEqual(apnap_order(["p1", "p2", "p3", "p4"], "p3"), ("p3", "p4", "p1", "p2"))
        with self.assertRaises(ValueError):
            apnap_order([], "p1")
        with self.assertRaises(ValueError):
            apnap_order(["p1", "p2"], "p9")


class KefkaDancingMadTests(unittest.TestCase):
    def test_indestructible_only_on_controllers_turn(self) -> None:
        self.assertTrue(kefka_has_indestructible("p1", "p1"))
        self.assertFalse(kefka_has_indestructible("p1", "p2"))

    def test_random_exile_deterministic_and_skips_empty_graveyards(self) -> None:
        gys = {
            "p2": [{"id": "a1", "name": "Bolt", "type_line": "Instant", "mana_value": 1}],
            "p3": [],
            "p4": [
                {"id": "b1", "name": "Sol Ring", "type_line": "Artifact", "mana_value": 1},
                {"id": "b2", "name": "Wrath", "type_line": "Sorcery", "mana_value": 4},
            ],
        }
        e1, rem1 = kefka_exile_random_from_graveyards(gys, rng_seed=42, seat_order=["p2", "p3", "p4"])
        e2, rem2 = kefka_exile_random_from_graveyards(gys, rng_seed=42, seat_order=["p2", "p3", "p4"])
        self.assertEqual(state_replay_hash(e1), state_replay_hash(e2))
        self.assertEqual(state_replay_hash(rem1), state_replay_hash(rem2))
        self.assertEqual(len(e1), 2)
        self.assertEqual([x["owner"] for x in e1], ["p2", "p4"])

    def test_cast_order_lifo_life_loss_and_uncast_remain_in_exile(self) -> None:
        exiled = [
            {"owner": "p2", "card": {"id": "c1", "name": "Bolt", "type_line": "Instant", "mana_value": 1}},
            {"owner": "p2", "card": {"id": "c2", "name": "Fireball", "type_line": "Sorcery", "mana_value": 3, "has_x_in_cost": True}},
            {"owner": "p3", "card": {"id": "c3", "name": "Forest", "type_line": "Basic Land — Forest", "mana_value": 0}},
            {"owner": "p4", "card": {"id": "c4", "name": "Titan", "type_line": "Creature — Giant", "mana_value": 6}},
        ]
        plan = resolve_kefka_end_step_casts(exiled, ["c1", "c2"])
        self.assertEqual([c["id"] for c in plan.cast_in_order], ["c1", "c2"])
        self.assertEqual([c["id"] for c in plan.stack_resolution_order], ["c2", "c1"])
        self.assertEqual(plan.cast_in_order[1]["x_value"], 0)
        self.assertEqual(plan.owner_life_loss, {"p2": 4})
        self.assertEqual([e["card"]["id"] for e in plan.remaining_in_exile], ["c3", "c4"])
        self.assertTrue(plan.timing_restrictions_ignored)
        self.assertFalse(plan.alternative_costs_allowed)

    def test_rejects_land_alt_cost_and_unpaid_mandatory_cost(self) -> None:
        exiled = [
            {"owner": "p2", "card": {"id": "l1", "name": "Plains", "type_line": "Basic Land — Plains", "mana_value": 0}},
            {"owner": "p2", "card": {"id": "s1", "name": "Overload Spell", "type_line": "Sorcery", "mana_value": 2}},
            {
                "owner": "p3",
                "card": {
                    "id": "m1",
                    "name": "Village Rites",
                    "type_line": "Instant",
                    "mana_value": 1,
                    "has_mandatory_additional_cost": True,
                },
            },
        ]
        with self.assertRaises(GameRuleError):
            resolve_kefka_end_step_casts(exiled, ["l1"])
        with self.assertRaises(GameRuleError):
            resolve_kefka_end_step_casts(exiled, ["s1"], attempted_alternative_cost_ids=["s1"])
        with self.assertRaises(GameRuleError):
            resolve_kefka_end_step_casts(exiled, ["m1"])
        ok = resolve_kefka_end_step_casts(exiled, ["m1"], paid_mandatory_additional_costs={"m1": True})
        self.assertEqual(ok.owner_life_loss, {"p3": 1})


class KirriTalentedSproutTests(unittest.TestCase):
    def test_lord_bonus_excludes_self_and_does_not_stack_for_dual_type(self) -> None:
        kirri = {"id": "k1", "controller": "p1", "type_line": "Legendary Creature — Plant Druid"}
        both = {"id": "c1", "controller": "p1", "type_line": "Creature — Plant Treefolk"}
        treefolk = {"id": "c2", "controller": "p1", "type_line": "Creature — Treefolk Shaman"}
        opp_plant = {"id": "c3", "controller": "p2", "type_line": "Creature — Plant"}
        human = {"id": "c4", "controller": "p1", "type_line": "Creature — Human"}
        noncreature_plant = {"id": "c5", "controller": "p1", "type_line": "Kindred Enchantment — Plant"}

        self.assertEqual(kirri_power_toughness_bonus(kirri, kirri_id="k1", kirri_controller="p1"), (0, 0))
        self.assertEqual(kirri_power_toughness_bonus(both, kirri_id="k1", kirri_controller="p1"), (2, 0))
        self.assertEqual(kirri_power_toughness_bonus(treefolk, kirri_id="k1", kirri_controller="p1"), (2, 0))
        self.assertEqual(kirri_power_toughness_bonus(opp_plant, kirri_id="k1", kirri_controller="p1"), (0, 0))
        self.assertEqual(kirri_power_toughness_bonus(human, kirri_id="k1", kirri_controller="p1"), (0, 0))
        self.assertEqual(kirri_power_toughness_bonus(noncreature_plant, kirri_id="k1", kirri_controller="p1"), (0, 0))

    def test_regrow_target_and_resolution(self) -> None:
        land = {"id": "l1", "owner": "p1", "type_line": "Land — Forest"}
        plant = {"id": "p1_card", "owner": "p1", "type_line": "Creature — Plant"}
        instant = {"id": "i1", "owner": "p1", "type_line": "Instant"}
        self.assertTrue(is_legal_kirri_regrow_target(land, controller_seat="p1", card_owner="p1", zone="graveyard"))
        self.assertTrue(is_legal_kirri_regrow_target(plant, controller_seat="p1", card_owner="p1", zone="graveyard"))
        self.assertFalse(is_legal_kirri_regrow_target(instant, controller_seat="p1", card_owner="p1", zone="graveyard"))
        self.assertFalse(is_legal_kirri_regrow_target(land, controller_seat="p1", card_owner="p2", zone="graveyard"))
        self.assertFalse(is_legal_kirri_regrow_target(land, controller_seat="p1", card_owner="p1", zone="exile"))

        ok, new_gy, new_hand = resolve_kirri_postcombat_regrow([land, instant], [], "l1", controller_seat="p1")
        self.assertTrue(ok)
        self.assertEqual([c["id"] for c in new_gy], ["i1"])
        self.assertEqual([c["id"] for c in new_hand], ["l1"])

        fizzled, gy2, hand2 = resolve_kirri_postcombat_regrow([instant], [], "i1", controller_seat="p1")
        self.assertFalse(fizzled)
        self.assertEqual(len(gy2), 1)
        self.assertEqual(len(hand2), 0)


class KynaiosAndTiroTests(unittest.TestCase):
    def test_controller_can_drop_newly_drawn_land_and_non_dropping_opponents_draw(self) -> None:
        result = resolve_kynaios_and_tiro_end_step(
            controller_seat="p1",
            seat_order=["p1", "p2", "p3", "p4"],
            libraries={
                "p1": [{"id": "p1_draw_land", "type_line": "Basic Land — Plains"}],
                "p2": [{"id": "p2_lib", "type_line": "Instant"}],
                "p3": [{"id": "p3_lib", "type_line": "Creature — Bear"}],
                "p4": [{"id": "p4_lib", "type_line": "Sorcery"}],
            },
            hands={
                "p1": [],
                "p2": [{"id": "p2_land", "type_line": "Basic Land — Island"}],
                "p3": [{"id": "p3_spell", "type_line": "Instant"}],
                "p4": [],
            },
            chosen_land_ids={
                "p1": "p1_draw_land",
                "p2": "p2_land",
                "p3": None,
                "p4": None,
            },
        )
        self.assertTrue(result.controller_drew_initial)
        self.assertEqual(result.choice_order, ("p1", "p2", "p3", "p4"))
        self.assertEqual(set(result.lands_entered_simultaneously.keys()), {"p1", "p2"})
        self.assertEqual(result.opponents_who_drew, ("p3", "p4"))
        self.assertEqual([c["id"] for c in result.hands["p3"]], ["p3_spell", "p3_lib"])
        self.assertEqual([c["id"] for c in result.hands["p4"]], ["p4_lib"])

    def test_controller_does_not_draw_bonus_card_when_declining_land(self) -> None:
        result = resolve_kynaios_and_tiro_end_step(
            controller_seat="p1",
            seat_order=["p1", "p2"],
            libraries={
                "p1": [{"id": "p1_a", "type_line": "Instant"}, {"id": "p1_b", "type_line": "Sorcery"}],
                "p2": [{"id": "p2_a", "type_line": "Instant"}],
            },
            hands={"p1": [], "p2": []},
            chosen_land_ids={"p1": None, "p2": None},
        )
        self.assertEqual([c["id"] for c in result.hands["p1"]], ["p1_a"])
        self.assertEqual(result.opponents_who_drew, ("p2",))

    def test_rejects_nonland_choice(self) -> None:
        with self.assertRaises(GameRuleError):
            resolve_kynaios_and_tiro_end_step(
                controller_seat="p1",
                seat_order=["p1", "p2"],
                libraries={"p1": [], "p2": []},
                hands={"p1": [{"id": "s1", "type_line": "Sorcery"}], "p2": []},
                chosen_land_ids={"p1": "s1"},
            )


class LazotepQuarryTests(unittest.TestCase):
    def test_mana_abilities(self) -> None:
        self.assertEqual(lazotep_quarry_colorless_mana(), "C")
        self.assertEqual(lazotep_quarry_any_color_mana("g"), "G")
        with self.assertRaises(GameRuleError):
            lazotep_quarry_any_color_mana("C")

    def test_eternalize_validation_and_sorcery_speed(self) -> None:
        desert = {"id": "lq", "type_line": "Land — Desert"}
        non_desert = {"id": "pl", "type_line": "Basic Land — Plains"}
        target = {"id": "cr", "type_line": "Creature — Elf Druid", "mana_value": 3}

        ok, err = lazotep_quarry_can_activate_eternalize(
            is_controllers_turn=True,
            is_main_phase=True,
            stack_is_empty=True,
            source_is_tapped=False,
            sacrificed_desert=desert,
            target_graveyard_card=target,
            x_value=3,
        )
        self.assertTrue(ok)
        self.assertIsNone(err)

        bad_timing, _ = lazotep_quarry_can_activate_eternalize(
            is_controllers_turn=False,
            is_main_phase=True,
            stack_is_empty=True,
            source_is_tapped=False,
            sacrificed_desert=desert,
            target_graveyard_card=target,
            x_value=3,
        )
        self.assertFalse(bad_timing)

        bad_desert, _ = lazotep_quarry_can_activate_eternalize(
            is_controllers_turn=True,
            is_main_phase=True,
            stack_is_empty=True,
            source_is_tapped=False,
            sacrificed_desert=non_desert,
            target_graveyard_card=target,
            x_value=3,
        )
        self.assertFalse(bad_desert)

        bad_mv, _ = lazotep_quarry_can_activate_eternalize(
            is_controllers_turn=True,
            is_main_phase=True,
            stack_is_empty=True,
            source_is_tapped=False,
            sacrificed_desert=desert,
            target_graveyard_card=target,
            x_value=2,
        )
        self.assertFalse(bad_mv)

    def test_zombie_copy_token_overrides_copiable_values(self) -> None:
        printed = {
            "id": "hydra",
            "name": "Legendary Hydra",
            "mana_cost": "{X}{G}{G}",
            "mana_value": 2,
            "type_line": "Legendary Artifact Creature — Hydra Beast",
            "colors": ["G"],
            "power": "0",
            "toughness": "0",
            "oracle_text": "When this creature enters, draw a card.",
            "keywords": ["trample"],
            "has_x_in_cost": True,
            "counters": {"+1/+1": 5},
        }
        tok = build_lazotep_zombie_copy_token(printed, controller_seat="p1", token_id="tok1")
        self.assertTrue(tok["is_token"])
        self.assertEqual(tok["colors"], ["B"])
        self.assertEqual(tok["power"], "4")
        self.assertEqual(tok["toughness"], "4")
        self.assertEqual(tok["type_line"], "Token Legendary Artifact Creature — Zombie")
        self.assertEqual(tok["copied_x_value"], 0)
        self.assertNotIn("counters", tok)
        self.assertIn("draw a card", tok["oracle_text"])

        ok, new_gy, new_exile, created = resolve_lazotep_quarry_eternalize(
            controller_seat="p1",
            graveyard=[printed],
            exile=[],
            target_card_id="hydra",
            x_value=2,
            token_id="tok2",
        )
        self.assertTrue(ok)
        self.assertEqual(new_gy, [])
        self.assertEqual([c["id"] for c in new_exile], ["hydra"])
        self.assertIsNotNone(created)


class LegionsToAshesTests(unittest.TestCase):
    def test_exiles_target_and_only_same_controller_same_name_tokens(self) -> None:
        bf = [
            {"id": "t1", "name": "Treasure", "type_line": "Artifact", "controller": "p2", "is_token": False},
            {"id": "t2", "name": "Treasure", "type_line": "Artifact", "controller": "p2", "is_token": True},
            {"id": "t3", "name": "Treasure", "type_line": "Artifact", "controller": "p2", "is_token": False},
            {"id": "t4", "name": "Treasure", "type_line": "Artifact", "controller": "p3", "is_token": True},
            {"id": "t5", "name": "Clue", "type_line": "Artifact", "controller": "p2", "is_token": True},
        ]
        self.assertTrue(is_legal_legions_to_ashes_target(bf[0], caster_seat="p1"))
        ok, new_bf, new_exile, exiled_ids = resolve_legions_to_ashes(
            caster_seat="p1",
            battlefield=bf,
            exile=[],
            target_permanent_id="t1",
        )
        self.assertTrue(ok)
        self.assertEqual(exiled_ids, ("t1", "t2"))
        self.assertEqual([c["id"] for c in new_bf], ["t3", "t4", "t5"])
        self.assertEqual([c["id"] for c in new_exile], ["t1", "t2"])

    def test_fizzles_when_target_illegal_even_if_tokens_exist(self) -> None:
        bf = [
            {"id": "l1", "name": "Forest", "type_line": "Basic Land — Forest", "controller": "p2", "is_token": False},
            {"id": "t2", "name": "Forest", "type_line": "Artifact", "controller": "p2", "is_token": True},
        ]
        ok, new_bf, new_exile, exiled_ids = resolve_legions_to_ashes(
            caster_seat="p1",
            battlefield=bf,
            exile=[],
            target_permanent_id="l1",
        )
        self.assertFalse(ok)
        self.assertEqual(exiled_ids, ())
        self.assertEqual(len(new_bf), 2)
        self.assertEqual(new_exile, [])


class LoamcrafterFaunTests(unittest.TestCase):
    def test_decline_creates_no_reflexive_trigger(self) -> None:
        trig, hand, gy = resolve_loamcrafter_faun_etb(
            controller_seat="p1",
            hand=[{"id": "l1", "type_line": "Basic Land — Forest"}],
            graveyard=[],
            discard_land_ids=[],
        )
        self.assertIsNone(trig)
        self.assertEqual(len(hand), 1)
        self.assertEqual(len(gy), 0)

    def test_reflexive_trigger_target_validation_and_partial_fizzle(self) -> None:
        hand = [
            {"id": "l1", "type_line": "Basic Land — Forest"},
            {"id": "l2", "type_line": "Land — Mountain"},
            {"id": "s1", "type_line": "Sorcery"},
        ]
        gy = [
            {"id": "c1", "type_line": "Creature — Bear"},
            {"id": "a1", "type_line": "Artifact"},
            {"id": "gl1", "type_line": "Basic Land — Swamp"},
            {"id": "i1", "type_line": "Instant"},
        ]
        with self.assertRaises(GameRuleError):
            resolve_loamcrafter_faun_etb(
                controller_seat="p1",
                hand=hand,
                graveyard=gy,
                discard_land_ids=["s1"],
            )
        trig, new_hand, new_gy = resolve_loamcrafter_faun_etb(
            controller_seat="p1",
            hand=hand,
            graveyard=gy,
            discard_land_ids=["l1", "l2"],
        )
        self.assertIsNotNone(trig)
        assert trig is not None
        self.assertEqual(trig.max_targets, 2)
        self.assertEqual(len(new_hand), 1)

        with self.assertRaises(GameRuleError):
            validate_loamcrafter_reflexive_targets(trig, new_gy, ["gl1"])
        with self.assertRaises(GameRuleError):
            validate_loamcrafter_reflexive_targets(trig, new_gy, ["i1"])
        with self.assertRaises(GameRuleError):
            validate_loamcrafter_reflexive_targets(trig, new_gy, ["c1", "a1", "l1"])

        targets = validate_loamcrafter_reflexive_targets(trig, new_gy, ["c1", "a1"])
        self.assertEqual(targets, ("c1", "a1"))

        # Simulate c1 leaving graveyard before resolution -> partial fizzle still returns a1.
        reduced_gy = [c for c in new_gy if c["id"] != "c1"]
        ok, final_gy, final_hand, returned = resolve_loamcrafter_reflexive_trigger(
            graveyard=reduced_gy,
            hand=new_hand,
            target_ids=targets,
        )
        self.assertTrue(ok)
        self.assertEqual(returned, ("a1",))
        self.assertIn("a1", [c["id"] for c in final_hand])
        self.assertNotIn("a1", [c["id"] for c in final_gy])


class LoamingShamanTests(unittest.TestCase):
    def test_zero_cards_targeted_still_shuffles(self) -> None:
        player, card_ids = validate_loaming_shaman_targets(
            target_player="p2",
            legal_players=["p1", "p2"],
            target_player_graveyard=[{"id": "g1"}],
            target_card_ids=[],
        )
        self.assertEqual(player, "p2")
        self.assertEqual(card_ids, ())
        resolved, shuffled, gy, lib, moved = resolve_loaming_shaman_etb(
            target_player="p2",
            legal_players_on_resolution=["p1", "p2"],
            graveyard=[{"id": "g1"}],
            library=[{"id": f"k{i}"} for i in range(10)],
            target_card_ids=[],
            rng_seed=7,
        )
        self.assertTrue(resolved)
        self.assertTrue(shuffled)
        self.assertEqual(moved, ())
        self.assertEqual(len(gy), 1)
        self.assertEqual(len(lib), 10)

    def test_illegal_target_cards_still_shuffle_but_illegal_player_does_nothing(self) -> None:
        lib_in = [{"id": f"k{i}"} for i in range(6)]
        # All target cards already left graveyard -> still shuffles library.
        r1, s1, gy1, lib1, m1 = resolve_loaming_shaman_etb(
            target_player="p2",
            legal_players_on_resolution=["p1", "p2"],
            graveyard=[{"id": "other"}],
            library=lib_in,
            target_card_ids=["gone1", "gone2"],
            rng_seed=99,
        )
        self.assertTrue(r1)
        self.assertTrue(s1)
        self.assertEqual(m1, ())
        self.assertEqual([c["id"] for c in gy1], ["other"])
        self.assertEqual(len(lib1), 6)

        # Target player illegal on resolution -> no effect, no shuffle.
        r2, s2, gy2, lib2, m2 = resolve_loaming_shaman_etb(
            target_player="p2",
            legal_players_on_resolution=["p1"],
            graveyard=[{"id": "g1"}],
            library=lib_in,
            target_card_ids=["g1"],
            rng_seed=99,
        )
        self.assertFalse(r2)
        self.assertFalse(s2)
        self.assertEqual(m2, ())
        self.assertEqual([c["id"] for c in gy2], ["g1"])
        self.assertEqual(lib2, lib_in)


if __name__ == "__main__":
    unittest.main()
