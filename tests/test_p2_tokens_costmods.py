"""Unit tests for the P2 shared-mechanic family `p2-tok-costmod`."""
from __future__ import annotations

import unittest

from quorune.rules.p2_tokens_costmods import (
    ADVANCED_RECONSTRUCTION_L3_COST_REDUCTION,
    ALISTAIR_TOKEN_SPEC,
    COBRA_TRAP_TOKEN_SPEC,
    EMET_SELCH_COST_REDUCTION,
    FAMILY_ID,
    KITT_KANTO_TOKEN_SPEC,
    P2_TOK_COSTMOD_CARD_SPECS,
    RUKARUMEL_TOKEN_SPEC,
    AdvancedReconstructionState,
    DestructionEvent,
    EmetSelchTurnState,
    FixedTokenSpec,
    GenericCostReductionSpec,
    advance_reconstruction_level,
    advanced_reconstruction_active_reductions,
    advanced_reconstruction_graveyard_leave_trigger,
    advanced_reconstruction_main_phase_effect,
    alistair_attack_anthem_resolution,
    alistair_historic_cast_trigger,
    apply_generic_cost_reduction,
    cast_cobra_trap,
    cobra_trap_alternative_cost_available,
    compute_total_spell_cost,
    emet_selch_opponent_life_loss_trigger,
    instantiate_fixed_tokens,
    is_historic,
    kitt_kanto_combat_trigger,
    kitt_kanto_etb_effect,
    mana_value_of,
    rukarumel_activated_token_effect,
    rukarumel_effective_subtypes,
    token_creation_effect,
    validate_chosen_creature_type,
)


class TestSharedTokenAndCostPrimitives(unittest.TestCase):
    def test_family_registry_contains_all_six_cards(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-tok-costmod")
        self.assertEqual(len(P2_TOK_COSTMOD_CARD_SPECS), 6)

    def test_fixed_token_spec_validation_and_instantiation(self) -> None:
        with self.assertRaises(ValueError):
            FixedTokenSpec("Bad", 0, ("G",), ("creature",), ("Snake",), 1, 1)
        with self.assertRaises(ValueError):
            FixedTokenSpec("Bad", 1, ("X",), ("creature",), ("Snake",), 1, 1)
        with self.assertRaises(ValueError):
            FixedTokenSpec("Bad", 1, ("G",), (), ("Snake",), 1, 1)

        tokens = instantiate_fixed_tokens(COBRA_TRAP_TOKEN_SPEC, controller="p1", id_prefix="snk")
        self.assertEqual(len(tokens), 4)
        self.assertEqual(tokens[0]["object_id"], "snk-1")
        self.assertEqual(tokens[3]["object_id"], "snk-4")
        self.assertTrue(all(t["is_token"] and t["colors"] == ("G",) and t["subtypes"] == ("Snake",) for t in tokens))

    def test_generic_cost_reduction_clamps_at_zero_and_preserves_colored(self) -> None:
        result = apply_generic_cost_reduction({"GENERIC": 2, "U": 1, "B": 1}, (2, 2))
        self.assertEqual(result["GENERIC"], 0)
        self.assertEqual(result["U"], 1)
        self.assertEqual(result["B"], 1)

    def test_generic_cost_reduction_spec_validation(self) -> None:
        with self.assertRaises(ValueError):
            GenericCostReductionSpec("Bad", 0, allowed_zones=("graveyard",))
        with self.assertRaises(ValueError):
            GenericCostReductionSpec("Bad", 1, allowed_zones=("graveyard",), excluded_zones=("hand",))

    def test_emet_selch_and_advanced_reconstruction_stack_from_graveyard(self) -> None:
        # Casting {4}{U}{B} from graveyard with both Emet-Selch and Advanced Reconstruction L3 => {U}{B}
        pricing = compute_total_spell_cost(
            "{4}{U}{B}",
            reduction_specs=(EMET_SELCH_COST_REDUCTION, ADVANCED_RECONSTRUCTION_L3_COST_REDUCTION),
            origin_zone="graveyard",
        )
        self.assertEqual(pricing["mana_value"], 6)
        self.assertEqual(pricing["total_generic_reduction"], 4)
        self.assertEqual(pricing["total_cost"]["GENERIC"], 0)
        self.assertEqual(pricing["total_cost"]["U"], 1)
        self.assertEqual(pricing["total_cost"]["B"], 1)

    def test_zone_reduction_from_hand_vs_exile(self) -> None:
        from_hand = compute_total_spell_cost(
            "{3}{R}",
            reduction_specs=(EMET_SELCH_COST_REDUCTION, ADVANCED_RECONSTRUCTION_L3_COST_REDUCTION),
            origin_zone="hand",
        )
        self.assertEqual(from_hand["total_cost"]["GENERIC"], 3)

        from_exile = compute_total_spell_cost(
            "{3}{R}",
            reduction_specs=(EMET_SELCH_COST_REDUCTION, ADVANCED_RECONSTRUCTION_L3_COST_REDUCTION),
            origin_zone="exile",
        )
        self.assertEqual(from_exile["total_cost"]["GENERIC"], 1)


class TestCobraTrap(unittest.TestCase):
    def test_alternative_cost_requires_opponent_destroy_of_noncreature(self) -> None:
        valid = DestructionEvent("p1", True, "destroy", "p2", 3)
        self.assertTrue(
            cobra_trap_alternative_cost_available([valid], caster="p1", current_turn=3, opponents=("p2", "p3"))
        )
        # Reject wrong verb (exile/sacrifice/SBA), creature, self-destroy, wrong turn
        negatives = [
            DestructionEvent("p1", True, "exile", "p2", 3),
            DestructionEvent("p1", True, "sacrifice", "p2", 3),
            DestructionEvent("p1", True, "sba_loyalty", "p2", 3),
            DestructionEvent("p1", False, "destroy", "p2", 3),
            DestructionEvent("p1", True, "destroy", "p1", 3),
            DestructionEvent("p1", True, "destroy", "p2", 2),
        ]
        for event in negatives:
            self.assertFalse(
                cobra_trap_alternative_cost_available([event], caster="p1", current_turn=3, opponents=("p2", "p3"))
            )

    def test_cast_cobra_trap_alt_cost_with_tax_and_mv_preserved(self) -> None:
        event = DestructionEvent("p1", True, "destroy", "p2", 4)
        cast_res = cast_cobra_trap(
            caster="p1",
            events=[event],
            current_turn=4,
            opponents=("p2",),
            use_alternative_cost=True,
            generic_increases=(1,),
        )
        self.assertTrue(cast_res["alternative_available"])
        self.assertEqual(cast_res["pricing"]["mana_value"], 6)
        self.assertTrue(cast_res["pricing"]["used_alternative_cost"])
        self.assertEqual(cast_res["pricing"]["total_cost"]["GENERIC"], 1)
        self.assertEqual(cast_res["pricing"]["total_cost"]["G"], 1)
        self.assertEqual(cast_res["effect"]["quantity"], 4)

    def test_cast_cobra_trap_normal_cost_allowed_even_when_alt_available(self) -> None:
        event = DestructionEvent("p1", True, "destroy", "p2", 4)
        cast_res = cast_cobra_trap(
            caster="p1",
            events=[event],
            current_turn=4,
            opponents=("p2",),
            use_alternative_cost=False,
        )
        self.assertTrue(cast_res["alternative_available"])
        self.assertEqual(cast_res["pricing"]["total_cost"]["GENERIC"], 4)
        self.assertEqual(cast_res["pricing"]["total_cost"]["G"], 2)

    def test_cast_cobra_trap_rejects_unmet_alt_cost(self) -> None:
        with self.assertRaises(ValueError):
            cast_cobra_trap(
                caster="p1",
                events=[],
                current_turn=4,
                opponents=("p2",),
                use_alternative_cost=True,
            )


class TestKittKanto(unittest.TestCase):
    def test_etb_creates_green_white_citizen(self) -> None:
        effect = kitt_kanto_etb_effect()
        self.assertEqual(effect, token_creation_effect(KITT_KANTO_TOKEN_SPEC))
        self.assertEqual(effect["characteristics"]["colors"], ["G", "W"])
        self.assertEqual(effect["characteristics"]["subtypes"], ["Citizen"])

    def test_combat_reflexive_trigger_taps_two_and_goads(self) -> None:
        c1 = {"object_id": "c1", "controller": "p1", "tapped": False, "types": ("creature",)}
        c2 = {"object_id": "c2", "controller": "p1", "tapped": False, "types": ("creature",)}
        target = {"object_id": "opp1", "controller": "p2", "types": ("creature",)}
        res = kitt_kanto_combat_trigger(
            controller="p1",
            active_player="p2",
            creatures_to_tap=[c1, c2],
            target_creature=target,
            pay_cost=True,
        )
        self.assertTrue(res["paid"])
        self.assertTrue(res["reflexive_triggered"])
        self.assertEqual(res["power_bonus"], 2)
        self.assertEqual(res["toughness_bonus"], 2)
        self.assertEqual(res["granted_keywords"], ("trample",))
        self.assertEqual(res["goaded_by"], "p1")

    def test_combat_trigger_declined_and_invalid_payments(self) -> None:
        declined = kitt_kanto_combat_trigger(
            controller="p1", active_player="p2", creatures_to_tap=[], pay_cost=False
        )
        self.assertFalse(declined["paid"])
        self.assertFalse(declined["reflexive_triggered"])

        c1 = {"object_id": "c1", "controller": "p1", "tapped": False, "types": ("creature",)}
        tapped = {"object_id": "c2", "controller": "p1", "tapped": True, "types": ("creature",)}
        with self.assertRaises(ValueError):
            kitt_kanto_combat_trigger(controller="p1", active_player="p2", creatures_to_tap=[c1])
        with self.assertRaises(ValueError):
            kitt_kanto_combat_trigger(controller="p1", active_player="p2", creatures_to_tap=[c1, tapped])
        with self.assertRaises(ValueError):
            kitt_kanto_combat_trigger(controller="p1", active_player="p2", creatures_to_tap=[c1, c1])


class TestRukarumel(unittest.TestCase):
    def test_validate_chosen_creature_type_rules(self) -> None:
        self.assertEqual(validate_chosen_creature_type("Sliver"), "Sliver")
        for bad in ("", "Vampire Knight", "artifact", "Jace", "Vehicle", "Treasure"):
            with self.assertRaises(ValueError):
                validate_chosen_creature_type(bad)

    def test_layer4_type_addition_scope(self) -> None:
        sliver_token = {
            "zone": "battlefield",
            "controller": "p1",
            "owner": "p1",
            "is_token": True,
            "types": ("creature",),
            "subtypes": ("Sliver",),
        }
        soldier_token = {
            "zone": "battlefield",
            "controller": "p1",
            "owner": "p1",
            "is_token": True,
            "types": ("creature",),
            "subtypes": ("Soldier",),
        }
        nontoken_creature = {
            "zone": "battlefield",
            "controller": "p1",
            "owner": "p1",
            "is_token": False,
            "types": ("creature",),
            "subtypes": ("Bear",),
        }
        creature_spell = {
            "zone": "stack",
            "controller": "p1",
            "owner": "p1",
            "types": ("creature",),
            "subtypes": ("Elf",),
        }
        owned_gy_card = {
            "zone": "graveyard",
            "controller": "p1",
            "owner": "p1",
            "types": ("creature",),
            "subtypes": ("Goblin",),
        }
        opp_creature = {
            "zone": "battlefield",
            "controller": "p2",
            "owner": "p2",
            "is_token": False,
            "types": ("creature",),
            "subtypes": ("Human",),
        }

        self.assertEqual(rukarumel_effective_subtypes(sliver_token, chosen_type="Wizard", source_controller="p1"), ("Sliver", "Wizard"))
        # Non-Sliver tokens are excluded!
        self.assertEqual(rukarumel_effective_subtypes(soldier_token, chosen_type="Wizard", source_controller="p1"), ("Soldier",))
        self.assertEqual(rukarumel_effective_subtypes(nontoken_creature, chosen_type="Wizard", source_controller="p1"), ("Bear", "Wizard"))
        self.assertEqual(rukarumel_effective_subtypes(creature_spell, chosen_type="Wizard", source_controller="p1"), ("Elf", "Wizard"))
        self.assertEqual(rukarumel_effective_subtypes(owned_gy_card, chosen_type="Wizard", source_controller="p1"), ("Goblin", "Wizard"))
        self.assertEqual(rukarumel_effective_subtypes(opp_creature, chosen_type="Wizard", source_controller="p1"), ("Human",))

    def test_activated_sliver_token_effect(self) -> None:
        effect = rukarumel_activated_token_effect()
        self.assertEqual(effect, token_creation_effect(RUKARUMEL_TOKEN_SPEC))
        self.assertEqual(effect["characteristics"]["colors"], [])


class TestAlistair(unittest.TestCase):
    def test_historic_definition_and_cast_trigger(self) -> None:
        artifact = {"types": ("artifact",)}
        legendary = {"supertypes": ("legendary",), "types": ("creature",)}
        saga = {"types": ("enchantment",), "subtypes": ("Saga",)}
        vanilla = {"types": ("creature",), "subtypes": ("Bear",)}
        for obj in (artifact, legendary, saga):
            self.assertTrue(is_historic(obj))
            self.assertEqual(alistair_historic_cast_trigger(obj, caster="p1", controller="p1"), token_creation_effect(ALISTAIR_TOKEN_SPEC))
        self.assertFalse(is_historic(vanilla))
        self.assertIsNone(alistair_historic_cast_trigger(vanilla, caster="p1", controller="p1"))
        self.assertIsNone(alistair_historic_cast_trigger(artifact, caster="p2", controller="p1"))

    def test_attack_anthem_resolution(self) -> None:
        perms = [
            {"types": ("artifact",)},
            {"supertypes": ("legendary",), "types": ("creature",)},
            {"types": ("enchantment",), "subtypes": ("Saga",)},
            {"types": ("land",)},
        ]
        res = alistair_attack_anthem_resolution(permanents_you_control=perms, pay_eight=True, available_mana=8)
        self.assertTrue(res["paid"])
        self.assertEqual(res["bonus"], 3)
        declined = alistair_attack_anthem_resolution(permanents_you_control=perms, pay_eight=False, available_mana=0)
        self.assertFalse(declined["paid"])
        self.assertEqual(declined["bonus"], 0)
        with self.assertRaises(ValueError):
            alistair_attack_anthem_resolution(permanents_you_control=perms, pay_eight=True, available_mana=7)


class TestEmetSelch(unittest.TestCase):
    def test_life_loss_trigger_once_per_turn_and_resets_next_turn(self) -> None:
        state = EmetSelchTurnState(turn_number=1)
        gy_instant = {"object_id": "s1", "owner": "p1", "zone": "graveyard", "types": ("instant",)}
        state2, res1 = emet_selch_opponent_life_loss_trigger(
            state,
            current_turn=1,
            opponents_who_lost_life=("p2", "p3"),
            target_card=gy_instant,
            controller="p1",
            cast_now=True,
        )
        self.assertTrue(res1["cast"])
        self.assertEqual(res1["replacement_destination_from_stack"], "exile")
        self.assertTrue(res1["ignore_timing_restrictions"])
        self.assertTrue(state2.used_this_turn)

        # Second trigger on same turn does not fire again
        state3, res2 = emet_selch_opponent_life_loss_trigger(
            state2,
            current_turn=1,
            opponents_who_lost_life=("p2",),
            target_card=gy_instant,
            controller="p1",
            cast_now=True,
        )
        self.assertFalse(res2["triggered"])
        self.assertTrue(state3.used_this_turn)

        # Resets on next turn
        state4, res3 = emet_selch_opponent_life_loss_trigger(
            state3,
            current_turn=2,
            opponents_who_lost_life=("p2",),
            target_card=gy_instant,
            controller="p1",
            cast_now=True,
        )
        self.assertTrue(res3["cast"])
        self.assertEqual(state4.turn_number, 2)

    def test_rejects_non_instant_sorcery_target(self) -> None:
        state = EmetSelchTurnState(turn_number=1)
        creature_card = {"object_id": "c1", "owner": "p1", "zone": "graveyard", "types": ("creature",)}
        with self.assertRaises(ValueError):
            emet_selch_opponent_life_loss_trigger(
                state,
                current_turn=1,
                opponents_who_lost_life=("p2",),
                target_card=creature_card,
                controller="p1",
                cast_now=True,
            )


class TestAdvancedReconstruction(unittest.TestCase):
    def test_level_advancement_and_cumulative_abilities(self) -> None:
        l1 = AdvancedReconstructionState(level=1, controller="p1")
        self.assertIsNone(
            advanced_reconstruction_graveyard_leave_trigger(l1, cards_left_graveyard=("a", "b"), opponents=("p2", "p3"))
        )
        self.assertEqual(advanced_reconstruction_active_reductions(l1), ())

        l1_after, mp = advanced_reconstruction_main_phase_effect(l1, library=("top1", "top2"), graveyard=("g1",), random_index=0)
        self.assertEqual(mp["milled"], "top1")
        self.assertEqual(mp["exiled"], "g1")
        self.assertTrue(mp["playable_this_turn"])
        self.assertIn("g1", l1_after.exiled_playable_ids)

        l2 = advance_reconstruction_level(
            l1_after,
            is_active_player_turn=True,
            is_main_phase=True,
            stack_empty=True,
            available_red_mana=1,
            available_generic_mana=1,
        )
        self.assertEqual(l2.level, 2)
        dmg = advanced_reconstruction_graveyard_leave_trigger(l2, cards_left_graveyard=("a", "b"), opponents=("p2", "p3"))
        self.assertIsNotNone(dmg)
        self.assertEqual(dmg["trigger_count"], 1)
        self.assertEqual(dmg["damage_by_player"], {"p2": 2, "p3": 2})

        l3 = advance_reconstruction_level(
            l2,
            is_active_player_turn=True,
            is_main_phase=True,
            stack_empty=True,
            available_red_mana=2,
            available_generic_mana=0,
        )
        self.assertEqual(l3.level, 3)
        self.assertEqual(advanced_reconstruction_active_reductions(l3), (ADVANCED_RECONSTRUCTION_L3_COST_REDUCTION,))

        with self.assertRaises(ValueError):
            advance_reconstruction_level(
                l3,
                is_active_player_turn=True,
                is_main_phase=True,
                stack_empty=True,
                available_red_mana=2,
                available_generic_mana=0,
            )

    def test_mana_value_helper(self) -> None:
        self.assertEqual(mana_value_of("{4}{G}{G}"), 6)
        self.assertEqual(mana_value_of("{W}{U}{B}{R}{G}"), 5)


if __name__ == "__main__":
    unittest.main()
