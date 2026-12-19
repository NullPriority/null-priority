"""Focused unit tests for quorune.rules.p2_charge_storage (p2-charge-ctr family)."""

from __future__ import annotations

import unittest

from quorune.errors import GameRuleError
from quorune.rules.p2_charge_storage import (
    FAMILY_ID,
    P2_CHARGE_STORAGE_CARDS,
    RESTRICTION_DRAGON_SPELL_OR_ABILITY,
    RESTRICTION_UNRESTRICTED,
    RESTRICTION_X_COST_ONLY,
    ashad_casualty_sacrifice_valid,
    ashad_gains_casualty_2,
    ashad_sacrifice_counter_gain,
    charge_storage_land_step,
    elementalists_palette_mana_output,
    elementalists_palette_trigger_counters,
    elena_cast_counter_gain,
    elena_etb_target_valid,
    is_historic,
    mana_spend_allowed,
    remove_storage_counters_mana,
    validate_color_split,
)


class P2ChargeStorageTests(unittest.TestCase):
    def test_family_spec_contains_all_five_cards(self):
        self.assertEqual("p2-charge-ctr", FAMILY_ID)
        expected = {
            "Crucible of the Spirit Dragon",
            "Elementalist's Palette",
            "Elena, Turk Recruit",
            "Mage-Ring Network",
            "Ashad, the Lone Cyberman",
        }
        self.assertEqual(expected, set(P2_CHARGE_STORAGE_CARDS))
        for name, spec in P2_CHARGE_STORAGE_CARDS.items():
            self.assertEqual(name, spec.name)
            self.assertTrue(spec.oracle_id)

    def test_crucible_5color_storage_split_and_dragon_restriction(self):
        counters = charge_storage_land_step(2, mana_available=1, tapped=False)
        self.assertEqual(3, counters)
        with self.assertRaises(GameRuleError):
            charge_storage_land_step(2, mana_available=0, tapped=False)
        with self.assertRaises(GameRuleError):
            charge_storage_land_step(2, mana_available=1, tapped=True)

        out = remove_storage_counters_mana(
            counters,
            3,
            tapped=False,
            allowed="WUBRG",
            allocation={"R": 2, "G": 1},
            restriction=RESTRICTION_DRAGON_SPELL_OR_ABILITY,
        )
        self.assertEqual(0, out.remaining_counters)
        self.assertEqual({"W": 0, "U": 0, "B": 0, "R": 2, "G": 1, "C": 0}, out.mana_pool)
        self.assertTrue(out.tapped)

        # Spend restriction: Dragon spell or ability only.
        self.assertTrue(
            mana_spend_allowed(RESTRICTION_DRAGON_SPELL_OR_ABILITY, is_spell=True, subtypes=("Dragon",))
        )
        self.assertTrue(
            mana_spend_allowed(RESTRICTION_DRAGON_SPELL_OR_ABILITY, is_ability=True, subtypes=("dragon",))
        )
        self.assertFalse(
            mana_spend_allowed(RESTRICTION_DRAGON_SPELL_OR_ABILITY, is_spell=True, subtypes=("Goblin",))
        )
        self.assertFalse(
            mana_spend_allowed(RESTRICTION_DRAGON_SPELL_OR_ABILITY, is_spell=True, is_ability=True, subtypes=("Dragon",))
        )

        # Colorless or mismatched total rejected.
        with self.assertRaises(GameRuleError):
            validate_color_split("WUBRG", 2, {"C": 2})
        with self.assertRaises(GameRuleError):
            validate_color_split("WUBRG", 2, {"R": 1})
        with self.assertRaises(GameRuleError):
            validate_color_split("WUBRG", True, {"R": 1})  # type: ignore[arg-type]

    def test_mage_ring_network_colorless_storage_removal(self):
        out = remove_storage_counters_mana(
            4,
            3,
            tapped=False,
            allowed="C",
            restriction=RESTRICTION_UNRESTRICTED,
        )
        self.assertEqual(1, out.remaining_counters)
        self.assertEqual({"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 3}, out.mana_pool)
        self.assertTrue(mana_spend_allowed(out.restriction, is_spell=True))
        # Removing 0 is legal ("any number").
        zero = remove_storage_counters_mana(4, 0, tapped=False, allowed="C")
        self.assertEqual(4, zero.remaining_counters)
        self.assertEqual(0, sum(zero.mana_pool.values()))
        # Removing more than available or while tapped fails.
        with self.assertRaises(GameRuleError):
            remove_storage_counters_mana(2, 3, tapped=False, allowed="C")
        with self.assertRaises(GameRuleError):
            remove_storage_counters_mana(2, 1, tapped=True, allowed="C")

    def test_elementalists_palette_charge_counters_and_x_restriction(self):
        self.assertEqual(2, elementalists_palette_trigger_counters(0, has_x_in_mana_cost=True, controller_is_caster=True))
        self.assertEqual(0, elementalists_palette_trigger_counters(0, has_x_in_mana_cost=False, controller_is_caster=True))
        self.assertEqual(0, elementalists_palette_trigger_counters(0, has_x_in_mana_cost=True, controller_is_caster=False))

        any_color = elementalists_palette_mana_output(4, mode="any_color", color="U")
        self.assertEqual(4, any_color.remaining_counters)
        self.assertEqual(1, any_color.mana_pool["U"])
        self.assertEqual(RESTRICTION_UNRESTRICTED, any_color.restriction)
        with self.assertRaises(GameRuleError):
            elementalists_palette_mana_output(4, mode="any_color", color="C")

        charge = elementalists_palette_mana_output(4, mode="charge_colorless")
        self.assertEqual(4, charge.mana_pool["C"])
        self.assertEqual(RESTRICTION_X_COST_ONLY, charge.restriction)
        self.assertTrue(mana_spend_allowed(charge.restriction, is_spell=True, has_x_in_cost=True))
        self.assertTrue(mana_spend_allowed(charge.restriction, is_ability=True, has_x_in_cost=True))
        self.assertFalse(mana_spend_allowed(charge.restriction, is_spell=True, has_x_in_cost=False))
        self.assertFalse(mana_spend_allowed(charge.restriction, is_ability=True, has_x_in_cost=False))

    def test_elena_historic_etb_and_cast_counters(self):
        self.assertTrue(is_historic(types=("Artifact",)))
        self.assertTrue(is_historic(supertypes=("Legendary",), types=("Creature",)))
        self.assertTrue(is_historic(types=("Enchantment",), subtypes=("Saga",)))
        self.assertFalse(is_historic(types=("Creature",), subtypes=("Human",)))

        self.assertTrue(
            elena_etb_target_valid(
                owner_is_controller=True,
                in_graveyard=True,
                supertypes=("Legendary",),
                types=("Creature",),
                subtypes=("Human",),
            )
        )
        # Non-Assassin excludes historic Assassins.
        self.assertFalse(
            elena_etb_target_valid(
                owner_is_controller=True,
                in_graveyard=True,
                supertypes=("Legendary",),
                types=("Creature",),
                subtypes=("Human", "Assassin"),
            )
        )
        self.assertFalse(
            elena_etb_target_valid(
                owner_is_controller=False,
                in_graveyard=True,
                types=("Artifact",),
            )
        )
        self.assertEqual(
            1,
            elena_cast_counter_gain(controller_is_caster=True, types=("Artifact",)),
        )
        self.assertEqual(
            0,
            elena_cast_counter_gain(controller_is_caster=False, types=("Artifact",)),
        )
        self.assertEqual(
            0,
            elena_cast_counter_gain(controller_is_caster=True, types=("Sorcery",)),
        )

    def test_ashad_casualty_grant_and_sacrifice_counters(self):
        self.assertTrue(
            ashad_gains_casualty_2(
                controller_is_caster=True,
                is_artifact_spell=True,
                is_legendary=False,
                nonlegendary_artifact_spells_cast_this_turn_before=0,
            )
        )
        self.assertFalse(
            ashad_gains_casualty_2(
                controller_is_caster=True,
                is_artifact_spell=True,
                is_legendary=False,
                nonlegendary_artifact_spells_cast_this_turn_before=1,
            )
        )
        self.assertFalse(
            ashad_gains_casualty_2(
                controller_is_caster=True,
                is_artifact_spell=True,
                is_legendary=True,
                nonlegendary_artifact_spells_cast_this_turn_before=0,
            )
        )
        self.assertTrue(ashad_casualty_sacrifice_valid(controller_is_sacrificer=True, is_creature=True, power=2))
        self.assertFalse(ashad_casualty_sacrifice_valid(controller_is_sacrificer=True, is_creature=True, power=1))
        self.assertFalse(ashad_casualty_sacrifice_valid(controller_is_sacrificer=True, is_creature=False, power=5))

        self.assertEqual(
            1,
            ashad_sacrifice_counter_gain(controller_is_sacrificer=True, is_creature=True, is_ashad_itself=False),
        )
        self.assertEqual(
            0,
            ashad_sacrifice_counter_gain(controller_is_sacrificer=True, is_creature=True, is_ashad_itself=True),
        )
        self.assertEqual(
            0,
            ashad_sacrifice_counter_gain(controller_is_sacrificer=True, is_creature=False, is_ashad_itself=False),
        )


if __name__ == "__main__":
    unittest.main()
