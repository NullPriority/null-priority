"""Unit tests for ``quorune.rules.p2_b29_counter_eng`` (6-card counter/engine family).

Covers:
- Arixmethes, Slumbering Isle
- Bespoke Battlewagon
- Empowered Autogenerator
- Fractal Harness
- Gavel of the Righteous
- Hamletback Goliath
"""

from __future__ import annotations

import unittest

from quorune.errors import GameRuleError
from quorune.rules.crew_capability_shapes import SELF_VEHICLE_ANIMATION_MECHANIC
from quorune.rules.p2_b29_counter_eng import (
    FAMILY_ID,
    FRACTAL_TOKEN_DEFINITION,
    GAVEL_DOUBLE_STRIKE_CONDITION_KIND,
    GAVEL_DOUBLE_STRIKE_THRESHOLD,
    P2_B29_COUNTER_ENG_CARDS,
    arixmethes_can_attack,
    arixmethes_cast_trigger,
    arixmethes_effective_characteristics,
    arixmethes_enter_state,
    arixmethes_tap_for_mana,
    bespoke_battlewagon_animate_energy,
    bespoke_battlewagon_animation_contract,
    bespoke_battlewagon_crew,
    bespoke_battlewagon_draw,
    bespoke_battlewagon_gain_energy,
    bespoke_battlewagon_tap_creature,
    empowered_autogenerator_activate,
    empowered_autogenerator_enter_state,
    fractal_harness_double_counters,
    fractal_harness_equip,
    fractal_harness_etb,
    gavel_beginning_of_combat_trigger,
    gavel_equip,
    gavel_static_buff,
    hamletback_goliath_etb_trigger,
)


class TestP2B29CounterEngine(unittest.TestCase):
    def test_family_spec_contains_all_six_cards(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b29-counter-eng")
        expected = {
            "Arixmethes, Slumbering Isle",
            "Bespoke Battlewagon",
            "Empowered Autogenerator",
            "Fractal Harness",
            "Gavel of the Righteous",
            "Hamletback Goliath",
        }
        self.assertEqual(set(P2_B29_COUNTER_ENG_CARDS), expected)

    # ------------------------------------------------------------------
    # Arixmethes, Slumbering Isle
    # ------------------------------------------------------------------

    def test_arixmethes_enter_state_and_layer4_replacement(self) -> None:
        etb = arixmethes_enter_state()
        self.assertTrue(etb["tapped"])
        self.assertEqual(etb["counters"], {"slumber": 5})
        self.assertFalse(etb["can_be_played_as_land"])
        self.assertEqual(etb["replacement_sees_types"], ("Creature",))
        self.assertEqual(etb["etb_triggers_see_types"], ("Land",))

        # With slumber counter: Land (not Creature), overwrites earlier Artifact type (e.g. Phyrexian Metamorph).
        land_state = arixmethes_effective_characteristics(3, extra_types=("Artifact",))
        self.assertTrue(land_state["is_land"])
        self.assertFalse(land_state["is_creature"])
        self.assertEqual(land_state["types"], ("Land",))
        self.assertEqual(land_state["subtypes"], ())
        self.assertEqual(land_state["supertypes"], ("Legendary",))
        self.assertEqual(land_state["colors"], ("G", "U"))
        self.assertEqual(land_state["mana_value"], 4)
        self.assertEqual(land_state["overwrites_earlier_extra_types"], ("Artifact",))

        # With 0 slumber counters: 12/12 Legendary Creature — Kraken.
        kraken_state = arixmethes_effective_characteristics(0, extra_types=("Artifact",))
        self.assertFalse(kraken_state["is_land"])
        self.assertTrue(kraken_state["is_creature"])
        self.assertEqual(kraken_state["types"], ("Creature", "Artifact"))
        self.assertEqual(kraken_state["subtypes"], ("Kraken",))
        self.assertEqual(kraken_state["power"], 12)
        self.assertEqual(kraken_state["toughness"], 12)

    def test_arixmethes_cast_trigger_and_mana_and_attack(self) -> None:
        # Controller casts a spell, countered -> still removes a counter before spell resolves.
        res = arixmethes_cast_trigger(
            1, controller_is_caster=True, choose_remove=True, spell_countered=True
        )
        self.assertTrue(res["triggered"])
        self.assertTrue(res["resolves_before_spell"])
        self.assertTrue(res["unaffected_by_counter"])
        self.assertEqual(res["removed"], 1)
        self.assertEqual(res["remaining_slumber_counters"], 0)
        self.assertTrue(res["is_creature_now"])

        # Declining or opponent casting does not remove counters.
        self.assertEqual(
            arixmethes_cast_trigger(2, controller_is_caster=True, choose_remove=False)["removed"],
            0,
        )
        self.assertFalse(
            arixmethes_cast_trigger(2, controller_is_caster=False, choose_remove=True)["triggered"]
        )

        # Mana ability works on turn it enters while a land (if untapped).
        mana = arixmethes_tap_for_mana(tapped=False, slumber_counters=5, has_summoning_sickness=True)
        self.assertTrue(mana["tapped"])
        self.assertEqual(mana["mana_pool"]["G"], 1)
        self.assertEqual(mana["mana_pool"]["U"], 1)
        self.assertTrue(mana["is_mana_ability"])
        self.assertFalse(mana["uses_stack"])

        # As a creature with summoning sickness, cannot tap for mana without haste.
        with self.assertRaises(GameRuleError):
            arixmethes_tap_for_mana(tapped=False, slumber_counters=0, has_summoning_sickness=True)
        with self.assertRaises(GameRuleError):
            arixmethes_tap_for_mana(tapped=True, slumber_counters=5)

        # Attacking requires 0 slumber counters, untapped, and controlled since turn began (or haste).
        self.assertFalse(arixmethes_can_attack(slumber_counters=1, controlled_since_turn_began=True))
        self.assertFalse(arixmethes_can_attack(slumber_counters=0, controlled_since_turn_began=False))
        self.assertTrue(arixmethes_can_attack(slumber_counters=0, controlled_since_turn_began=True))
        self.assertTrue(
            arixmethes_can_attack(slumber_counters=0, controlled_since_turn_began=False, has_haste=True)
        )

    # ------------------------------------------------------------------
    # Bespoke Battlewagon
    # ------------------------------------------------------------------

    def test_bespoke_battlewagon_abilities_and_summoning_sickness(self) -> None:
        contract = bespoke_battlewagon_animation_contract()
        self.assertEqual(contract["mechanic_id"], SELF_VEHICLE_ANIMATION_MECHANIC)
        self.assertEqual(contract["template_id"], "self-vehicle-animation-v1")

        # Non-creature Vehicle ignores summoning sickness for {T} abilities (ruling 2024-06-07).
        gained = bespoke_battlewagon_gain_energy(1, is_creature=False, has_summoning_sickness=True)
        self.assertEqual(gained, {"tapped": True, "energy": 3})

        # Creature Vehicle IS subject to summoning sickness unless it has haste.
        with self.assertRaises(GameRuleError):
            bespoke_battlewagon_gain_energy(1, is_creature=True, has_summoning_sickness=True)
        self.assertEqual(
            bespoke_battlewagon_gain_energy(
                1, is_creature=True, has_summoning_sickness=True, has_haste=True
            )["energy"],
            3,
        )

        # Tap target creature costs {E}{E}.
        tapped = bespoke_battlewagon_tap_creature(2, target_is_creature=True)
        self.assertEqual(tapped, {"tapped": True, "energy": 0, "target_tapped": True})
        with self.assertRaises(GameRuleError):
            bespoke_battlewagon_tap_creature(1, target_is_creature=True)
        with self.assertRaises(GameRuleError):
            bespoke_battlewagon_tap_creature(2, target_is_creature=False)

        # Draw costs {E}{E}{E}.
        drawn = bespoke_battlewagon_draw(3)
        self.assertEqual(drawn, {"tapped": True, "energy": 0, "cards_drawn": 1})
        with self.assertRaises(GameRuleError):
            bespoke_battlewagon_draw(2)

        # Animate via {E}{E}{E}{E}.
        anim = bespoke_battlewagon_animate_energy(4)
        self.assertEqual(anim["energy"], 0)
        self.assertEqual(anim["types_eot"], ("Artifact", "Creature"))
        self.assertEqual((anim["power"], anim["toughness"]), (5, 6))
        with self.assertRaises(GameRuleError):
            bespoke_battlewagon_animate_energy(3)

        # Crew 4.
        crew_ok = bespoke_battlewagon_crew(
            [{"id": "c1", "power": 2}, {"id": "c2", "power": 2}]
        )
        self.assertTrue(crew_ok["crewed"])
        self.assertEqual(crew_ok["tapped_creature_ids"], ("c1", "c2"))
        with self.assertRaises(GameRuleError):
            bespoke_battlewagon_crew([{"id": "c1", "power": 3}])
        with self.assertRaises(GameRuleError):
            bespoke_battlewagon_crew([{"id": "self", "power": 5, "is_self": True}])

    # ------------------------------------------------------------------
    # Empowered Autogenerator
    # ------------------------------------------------------------------

    def test_empowered_autogenerator_increment_before_mana(self) -> None:
        etb = empowered_autogenerator_enter_state()
        self.assertTrue(etb["tapped"])
        self.assertEqual(etb["counters"], {"charge": 0})

        first = empowered_autogenerator_activate(0, "g")
        self.assertEqual(first["charge_counters"], 1)
        self.assertEqual(first["mana_added"], 1)
        self.assertEqual(first["mana_color"], "G")
        self.assertEqual(first["mana_pool"]["G"], 1)
        self.assertTrue(first["is_mana_ability"])
        self.assertFalse(first["uses_stack"])

        second = empowered_autogenerator_activate(1, "U")
        self.assertEqual(second["charge_counters"], 2)
        self.assertEqual(second["mana_pool"]["U"], 2)

        with self.assertRaises(GameRuleError):
            empowered_autogenerator_activate(1, "R", tapped=True)
        with self.assertRaises(GameRuleError):
            empowered_autogenerator_activate(1, "C")

    # ------------------------------------------------------------------
    # Fractal Harness
    # ------------------------------------------------------------------

    def test_fractal_harness_etb_double_and_equip(self) -> None:
        etb_x3 = fractal_harness_etb(3, cast=True)
        self.assertEqual(etb_x3["token_definition"], FRACTAL_TOKEN_DEFINITION)
        self.assertEqual(etb_x3["plus_one_counters"], 3)
        self.assertTrue(etb_x3["attached"])
        self.assertFalse(etb_x3["dies_to_sba"])

        # X=0 or put onto battlefield without casting -> 0/0 dies to SBAs unless boosted.
        self.assertTrue(fractal_harness_etb(0, cast=True)["dies_to_sba"])
        self.assertTrue(fractal_harness_etb(5, cast=False)["dies_to_sba"])
        self.assertFalse(fractal_harness_etb(0, cast=True, external_toughness_bonus=1)["dies_to_sba"])

        # Doubling interacts with counter-placement replacement effects on the added delta.
        self.assertEqual(
            fractal_harness_double_counters(3),
            {"base_added": 3, "added": 3, "new_total": 6},
        )
        # Hardened Scales (+1 to added delta): 3 + (3+1) = 7.
        self.assertEqual(
            fractal_harness_double_counters(3, extra_counter_bonus=1),
            {"base_added": 3, "added": 4, "new_total": 7},
        )
        # Doubling Season (x2 to added delta): 3 + (3*2) = 9.
        self.assertEqual(
            fractal_harness_double_counters(3, counter_multiplier=2),
            {"base_added": 3, "added": 6, "new_total": 9},
        )
        # Zero counters -> adds 0 even with replacement modifiers.
        self.assertEqual(
            fractal_harness_double_counters(0, extra_counter_bonus=1, counter_multiplier=2),
            {"base_added": 0, "added": 0, "new_total": 0},
        )

        # Equip {2}.
        self.assertTrue(
            fractal_harness_equip(
                mana_available=2, target_is_creature=True, target_controlled_by_you=True
            )["attached"]
        )
        with self.assertRaises(GameRuleError):
            fractal_harness_equip(
                mana_available=1, target_is_creature=True, target_controlled_by_you=True
            )
        with self.assertRaises(GameRuleError):
            fractal_harness_equip(
                mana_available=2, target_is_creature=True, target_controlled_by_you=False
            )

    # ------------------------------------------------------------------
    # Gavel of the Righteous
    # ------------------------------------------------------------------

    def test_gavel_trigger_static_buff_and_equip_modes(self) -> None:
        self.assertEqual(
            gavel_beginning_of_combat_trigger({"charge": 1}, is_your_turn=True),
            {"charge": 2},
        )
        self.assertEqual(
            gavel_beginning_of_combat_trigger({"charge": 1}, is_your_turn=False),
            {"charge": 1},
        )

        buff_3 = gavel_static_buff({"charge": 2, "oil": 1})
        self.assertEqual(buff_3["total_counters"], 3)
        self.assertEqual(buff_3["power_bonus"], 3)
        self.assertEqual(buff_3["toughness_bonus"], 3)
        self.assertFalse(buff_3["double_strike"])
        self.assertEqual(buff_3["condition_kind"], GAVEL_DOUBLE_STRIKE_CONDITION_KIND)
        self.assertEqual(buff_3["condition_threshold"], GAVEL_DOUBLE_STRIKE_THRESHOLD)

        buff_4 = gavel_static_buff({"charge": 3, "oil": 1})
        self.assertTrue(buff_4["double_strike"])

        # Equip via mana {3}.
        eq_mana = gavel_equip({"charge": 2}, mode="mana", mana_available=3)
        self.assertEqual(eq_mana["mana_spent"], 3)
        self.assertEqual(eq_mana["counters"], {"charge": 2})

        # Equip via removing a counter.
        eq_ctr = gavel_equip({"charge": 1}, mode="remove_counter", counter_kind="charge")
        self.assertEqual(eq_ctr["mana_spent"], 0)
        self.assertEqual(eq_ctr["removed_counter"], "charge")
        self.assertEqual(eq_ctr["counters"], {})

        with self.assertRaises(GameRuleError):
            gavel_equip({}, mode="remove_counter", counter_kind="charge")
        with self.assertRaises(GameRuleError):
            gavel_equip({}, mode="mana", mana_available=2)

    # ------------------------------------------------------------------
    # Hamletback Goliath
    # ------------------------------------------------------------------

    def test_hamletback_goliath_trigger_and_lki(self) -> None:
        # Normal other creature enters.
        res = hamletback_goliath_etb_trigger(
            2, entering_is_self=False, entering_is_creature=True, entering_power=4
        )
        self.assertEqual(
            res, {"triggered": True, "used_lki": False, "added": 4, "new_total": 6}
        )

        # Does not trigger for itself or non-creatures.
        self.assertFalse(
            hamletback_goliath_etb_trigger(
                2, entering_is_self=True, entering_is_creature=True, entering_power=6
            )["triggered"]
        )
        self.assertFalse(
            hamletback_goliath_etb_trigger(
                2, entering_is_self=False, entering_is_creature=False, entering_power=0
            )["triggered"]
        )

        # Ruling 2012-07-01: uses LKI power if entering creature left battlefield.
        lki = hamletback_goliath_etb_trigger(
            1,
            entering_is_self=False,
            entering_is_creature=True,
            entering_power=0,
            left_battlefield_lki_power=7,
        )
        self.assertEqual(
            lki, {"triggered": True, "used_lki": True, "added": 7, "new_total": 8}
        )

        # Negative/zero power adds 0 counters; declining adds 0 counters.
        self.assertEqual(
            hamletback_goliath_etb_trigger(
                3, entering_is_self=False, entering_is_creature=True, entering_power=-2
            )["added"],
            0,
        )
        self.assertEqual(
            hamletback_goliath_etb_trigger(
                3,
                entering_is_self=False,
                entering_is_creature=True,
                entering_power=5,
                choose_put=False,
            )["added"],
            0,
        )


if __name__ == "__main__":
    unittest.main()
