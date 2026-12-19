"""Unit tests for the ``p2-b43`` card batch."""
from __future__ import annotations

import unittest

from quorune.rules.p2_b43 import (
    FAMILY_CARDS,
    FAMILY_ID,
    PARTY_TYPES,
    STRAGO_END_STEP_SACRIFICE_TEXT,
    StoneshockGiantState,
    apnap_order,
    can_activate_strago_and_relm,
    can_creature_block_under_stoneshock,
    cast_from_stolen_goods_window,
    cast_from_stolen_strategy_window,
    creature_party_roles,
    expire_stolen_goods_window,
    expire_stolen_strategy_window,
    is_legal_stolen_goods_target,
    is_strago_relm_hit,
    resolve_stick_together,
    resolve_stitcher_geralf,
    resolve_stolen_goods,
    resolve_stolen_strategy_upkeep,
    resolve_stoneshock_monstrosity_3,
    resolve_storm_of_souls,
    resolve_strago_and_relm,
    state_replay_hash,
    validate_party_choice,
)


class P2B43Tests(unittest.TestCase):
    def test_p2_b43_family_metadata_and_apnap(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b43")
        self.assertEqual(len(FAMILY_CARDS), 7)
        self.assertEqual(PARTY_TYPES, ("Cleric", "Rogue", "Warrior", "Wizard"))
        self.assertEqual(apnap_order(("p1", "p2", "p3"), "p2"), ("p2", "p3", "p1"))
        self.assertEqual(len(state_replay_hash({"cards": list(FAMILY_CARDS)})), 64)

    def test_stick_together_party_roles_and_simultaneous_sacrifice(self) -> None:
        creatures = {
            "p1": [
                {"id": "c1", "types": ["Creature"], "subtypes": ["Cleric", "Wizard"]},
                {"id": "c2", "types": ["Creature"], "subtypes": ["Wizard"]},
                {"id": "c3", "types": ["Creature"], "subtypes": ["Goblin"]},
                {"id": "c4", "types": ["Creature"], "keywords": ["Changeling"]},
            ],
            "p2": [
                {"id": "d1", "types": ["Creature"], "subtypes": ["Beast"]},
            ],
        }
        self.assertEqual(creature_party_roles(creatures["p1"][0]), ("Cleric", "Wizard"))
        self.assertEqual(creature_party_roles(creatures["p1"][3]), PARTY_TYPES)

        # Cannot reuse same creature for two roles.
        self.assertEqual(
            validate_party_choice(creatures["p1"], {"Cleric": "c1", "Wizard": "c1"}),
            (False, "creature_reused_in_party:c1"),
        )
        # Cannot assign creature lacking role.
        self.assertEqual(
            validate_party_choice(creatures["p1"], {"Warrior": "c3"}),
            (False, "creature_lacks_role:c3:Warrior"),
        )

        seen_order: list[str] = []

        def chooser(seat: str, owned: tuple) -> dict[str, str]:
            seen_order.append(seat)
            if seat == "p1":
                return {"Cleric": "c1", "Wizard": "c2", "Rogue": "c4"}
            return {}

        res = resolve_stick_together("st-1", ("p1", "p2"), "p2", creatures, chooser)
        self.assertEqual(seen_order, ["p2", "p1"])
        self.assertTrue(res["simultaneous_sacrifice"])
        self.assertEqual([c["id"] for c in res["kept_by_player"]["p1"]], ["c1", "c2", "c4"])
        self.assertEqual([c["id"] for c in res["sacrificed_by_player"]["p1"]], ["c3"])
        self.assertEqual(res["kept_by_player"]["p2"], ())
        self.assertEqual([c["id"] for c in res["sacrificed_by_player"]["p2"]], ["d1"])

    def test_stitcher_geralf_mill_exile_and_replacement_effect(self) -> None:
        libs = {
            "p1": [
                {"id": "p1_a", "types": ["Creature"], "power": 4},
                {"id": "p1_b", "types": ["Instant"]},
                {"id": "p1_c", "types": ["Creature"], "power": 1},
            ],
            "p2": [
                {"id": "p2_a", "types": ["Creature"], "power": 6},
                {"id": "p2_b", "types": ["Land"]},
            ],
        }
        res = resolve_stitcher_geralf("sg-1", "p1", ("p1", "p2"), "p1", libs, {"p1": [], "p2": []}, ["p1_a", "p2_a"])
        self.assertEqual(res["x_value"], 10)
        self.assertEqual(res["token_created"]["characteristics"]["power"], "10")
        self.assertEqual(res["token_created"]["characteristics"]["toughness"], "10")
        self.assertEqual(res["token_created"]["characteristics"]["colors"], ["U"])
        self.assertFalse(res["dies_to_sba_without_boost"])
        self.assertEqual(len(res["exiled_by_ability"]), 2)

        # Replacement effect sending p1's mill to exile prevents selecting p1_a.
        with self.assertRaises(ValueError):
            resolve_stitcher_geralf(
                "sg-2", "p1", ("p1", "p2"), "p1", libs, {"p1": [], "p2": []}, ["p1_a"],
                replaced_to_exile_seats=("p1",),
            )

        # When both players have replacement exile, X = 0 still creates 0/0 Zombie that dies to SBA.
        res0 = resolve_stitcher_geralf(
            "sg-3", "p1", ("p1", "p2"), "p1", libs, {"p1": [], "p2": []}, [],
            replaced_to_exile_seats=("p1", "p2"),
        )
        self.assertEqual(res0["x_value"], 0)
        self.assertEqual(res0["token_created"]["characteristics"]["power"], "0")
        self.assertTrue(res0["dies_to_sba_without_boost"])
        self.assertEqual(len(res0["replacement_exiled"]), 5)

        # Cannot exile more than 2 cards or non-creature cards.
        with self.assertRaises(ValueError):
            resolve_stitcher_geralf(
                "sg-4", "p1", ("p1", "p2"), "p1", libs, {"p1": [], "p2": []}, ["p1_a", "p1_c", "p2_a"],
            )
        with self.assertRaises(ValueError):
            resolve_stitcher_geralf(
                "sg-5", "p1", ("p1", "p2"), "p1", libs, {"p1": [], "p2": []}, ["p1_b"],
            )

    def test_stolen_goods_exile_until_nonland_and_cast_rulings(self) -> None:
        self.assertEqual(is_legal_stolen_goods_target("p1", "p1", ("p1", "p2")), (False, "target_must_be_opponent"))
        self.assertEqual(is_legal_stolen_goods_target("p2", "p1", ("p1", "p2"), has_hexproof=True), (False, "target_has_hexproof"))

        lib = [
            {"id": "l1", "types": ["Land"]},
            {"id": "l2", "types": ["Land"]},
            {"id": "s1", "types": ["Sorcery"]},
            {"id": "c1", "types": ["Creature"]},
        ]
        rem, win = resolve_stolen_goods("sg-1", "p1", "p2", lib)
        self.assertEqual([c["id"] for c in win.exiled_lands], ["l1", "l2"])
        self.assertEqual(win.castable_card["id"], "s1")
        self.assertEqual([c["id"] for c in rem], ["c1"])

        # Enforces normal timing, no alternative cost, X=0, mandatory additional cost.
        _, ok, err = cast_from_stolen_goods_window(win, timing_ok=False)
        self.assertEqual((ok, err), (False, "illegal_timing"))
        _, ok, err = cast_from_stolen_goods_window(win, alternative_cost_chosen=True)
        self.assertEqual((ok, err), (False, "alternative_cost_forbidden"))
        _, ok, err = cast_from_stolen_goods_window(win, has_x_cost=True, x_value=2)
        self.assertEqual((ok, err), (False, "x_must_be_zero"))
        _, ok, err = cast_from_stolen_goods_window(win, mandatory_additional_costs_paid=False)
        self.assertEqual((ok, err), (False, "mandatory_additional_cost_unpaid"))

        win, ok, err = cast_from_stolen_goods_window(
            win, has_x_cost=True, x_value=0, optional_additional_costs_paid=True
        )
        self.assertEqual((ok, err), (True, None))
        _, ok, err = cast_from_stolen_goods_window(win)
        self.assertEqual((ok, err), (False, "already_cast"))

        # All-lands library exiles all cards with no castable card.
        rem_empty, win_empty = resolve_stolen_goods("sg-2", "p1", "p2", [{"id": "l1", "types": ["Land"]}])
        self.assertEqual(rem_empty, ())
        self.assertIsNone(win_empty.castable_card)
        win_exp = expire_stolen_goods_window(win_empty)
        _, ok, err = cast_from_stolen_goods_window(win_exp)
        self.assertEqual((ok, err), (False, "window_expired"))

    def test_stolen_strategy_upkeep_and_any_color_mana(self) -> None:
        libs = {
            "p1": [{"id": "own"}],
            "p2": [{"id": "o2_spell", "types": ["Instant"]}, {"id": "o2_next"}],
            "p3": [{"id": "o3_land", "types": ["Land"]}],
            "p4": [],
        }
        # Does not trigger on non-upkeep or opponent's upkeep.
        _, none_win = resolve_stolen_strategy_upkeep("ss-1", "p1", ("p1", "p2", "p3", "p4"), "p2", "upkeep", 1, libs)
        self.assertIsNone(none_win)

        new_libs, win = resolve_stolen_strategy_upkeep("ss-1", "p1", ("p1", "p2", "p3", "p4"), "p1", "upkeep", 1, libs)
        assert win is not None
        self.assertTrue(win.mana_as_any_color)
        self.assertEqual(set(win.available_card_ids), {"o2_spell", "o3_land"})
        self.assertEqual([c["id"] for c in new_libs["p1"]], ["own"])

        # Cannot play land.
        win, ok, err = cast_from_stolen_strategy_window(win, "o3_land")
        self.assertEqual((ok, err), (False, "cannot_cast_land"))
        # Normal timing and mana total enforced.
        win, ok, err = cast_from_stolen_strategy_window(win, "o2_spell", timing_ok=False)
        self.assertEqual((ok, err), (False, "illegal_timing"))
        win, ok, err = cast_from_stolen_strategy_window(win, "o2_spell", mana_value_required=3, mana_paid_total=2)
        self.assertEqual((ok, err), (False, "insufficient_mana"))
        # Valid cast removes from window so it cannot be cast twice.
        win, ok, err = cast_from_stolen_strategy_window(win, "o2_spell", mana_value_required=3, mana_paid_total=3)
        self.assertEqual((ok, err), (True, None))
        win, ok, err = cast_from_stolen_strategy_window(win, "o2_spell")
        self.assertEqual((ok, err), (False, "not_in_exile_window"))

        exp = expire_stolen_strategy_window(win)
        _, ok, err = cast_from_stolen_strategy_window(exp, "o3_land")
        self.assertEqual((ok, err), (False, "window_expired"))

    def test_stoneshock_giant_monstrosity_and_block_rules(self) -> None:
        state = StoneshockGiantState(source_ref="ssg-1", controller_seat="p1")
        self.assertEqual((state.current_power, state.current_toughness), (5, 4))

        # Not on battlefield -> no counters, no trigger.
        off = StoneshockGiantState(source_ref="ssg-1", controller_seat="p1", on_battlefield=False)
        same, no_rest = resolve_stoneshock_monstrosity_3(off, turn_number=5)
        self.assertIsNone(no_rest)
        self.assertFalse(same.is_monstrous)

        # First resolution -> +3/+3 counters, monstrous, restriction active.
        monstrous, rest = resolve_stoneshock_monstrosity_3(state, turn_number=5)
        assert rest is not None
        self.assertTrue(monstrous.is_monstrous)
        self.assertEqual((monstrous.current_power, monstrous.current_toughness), (8, 7))

        # Already monstrous -> nothing happens.
        again, rest2 = resolve_stoneshock_monstrosity_3(monstrous, turn_number=5)
        self.assertIsNone(rest2)
        self.assertEqual(again.plus_one_counters, 3)

        # Block restriction checks current flying dynamically & respects already-declared blockers.
        self.assertEqual(
            can_creature_block_under_stoneshock(rest, {"controller": "p2", "has_flying": False}),
            (False, "cannot_block_without_flying"),
        )
        self.assertEqual(
            can_creature_block_under_stoneshock(rest, {"controller": "p2", "has_flying": True}),
            (True, None),
        )
        self.assertEqual(
            can_creature_block_under_stoneshock(
                rest, {"controller": "p2", "has_flying": False}, blocker_already_declared=True
            ),
            (True, "already_declared"),
        )
        self.assertEqual(
            can_creature_block_under_stoneshock(rest, {"controller": "p1", "has_flying": False}),
            (True, None),
        )

    def test_storm_of_souls_reanimates_as_1_1_spirit_flyers_and_exiles_self(self) -> None:
        gy = [
            {"id": "c1", "types": ["Creature"], "subtypes": ["Angel"], "keywords": ["Flying"], "power": "5", "toughness": "5"},
            {"id": "c2", "types": ["Creature"], "subtypes": ["Bear"], "keywords": [], "power": "2", "toughness": "2"},
            {"id": "i1", "types": ["Instant"]},
        ]
        res = resolve_storm_of_souls("sos-1", "p1", gy)
        self.assertEqual(res["storm_of_souls_destination"], "exile")
        self.assertEqual(len(res["returned_permanents"]), 2)
        self.assertEqual([c["id"] for c in res["remaining_graveyard"]], ["i1"])

        p1, p2 = res["returned_permanents"]
        self.assertEqual((p1["power"], p1["toughness"]), ("1", "1"))
        self.assertEqual(p1["subtypes"], ["Angel", "Spirit"])
        self.assertEqual(p1["keywords"], ["Flying"])  # no duplicate Flying
        self.assertEqual((p2["power"], p2["toughness"]), ("1", "1"))
        self.assertEqual(p2["subtypes"], ["Bear", "Spirit"])
        self.assertEqual(p2["keywords"], ["Flying"])

    def test_strago_and_relm_activation_and_sketch_and_lore(self) -> None:
        self.assertEqual(
            can_activate_strago_and_relm(
                is_active_player=True, phase="main1", stack_empty=True, is_tapped=False
            ),
            (True, None),
        )
        self.assertEqual(
            can_activate_strago_and_relm(
                is_active_player=False, phase="main1", stack_empty=True, is_tapped=False
            ),
            (False, "not_active_player"),
        )
        self.assertEqual(
            can_activate_strago_and_relm(
                is_active_player=True, phase="combat", stack_empty=True, is_tapped=False
            ),
            (False, "not_main_phase"),
        )
        self.assertEqual(
            can_activate_strago_and_relm(
                is_active_player=True, phase="main1", stack_empty=False, is_tapped=False
            ),
            (False, "stack_not_empty"),
        )
        self.assertEqual(
            can_activate_strago_and_relm(
                is_active_player=True, phase="main1", stack_empty=True, is_tapped=False,
                has_summoning_sickness=True, has_haste=False,
            ),
            (False, "summoning_sick"),
        )

        self.assertFalse(is_strago_relm_hit({"types": ["Artifact"]}))
        self.assertTrue(is_strago_relm_hit({"types": ["Instant"]}))
        self.assertTrue(is_strago_relm_hit({"types": ["Sorcery"]}))
        self.assertTrue(is_strago_relm_hit({"types": ["Creature"]}))

        lib = [
            {"id": "l1", "types": ["Land"]},
            {"id": "e1", "types": ["Enchantment"]},
            {"id": "cr1", "types": ["Creature"]},
            {"id": "tail", "types": ["Instant"]},
        ]
        res = resolve_strago_and_relm("sr-1", "p1", "p2", lib, cast_now=True)
        self.assertTrue(res["timing_restrictions_ignored"])
        self.assertTrue(res["cast_succeeded"])
        self.assertFalse(res["hit_remains_in_exile"])
        self.assertEqual([c["id"] for c in res["exiled_skipped"]], ["l1", "e1"])
        self.assertEqual([c["id"] for c in res["remaining_library"]], ["tail"])
        self.assertEqual(res["creature_grant"]["gains_haste"], True)
        self.assertEqual(res["creature_grant"]["end_step_sacrifice_trigger"], True)
        self.assertEqual(res["creature_grant"]["sacrifice_text"], STRAGO_END_STEP_SACRIFICE_TEXT)

        # Declining cast leaves hit in exile with no creature grant.
        res_decline = resolve_strago_and_relm("sr-2", "p1", "p2", lib, cast_now=False)
        self.assertFalse(res_decline["cast_succeeded"])
        self.assertTrue(res_decline["hit_remains_in_exile"])
        self.assertIsNone(res_decline["creature_grant"])

        # Alternative cost / non-zero X rejected.
        res_alt = resolve_strago_and_relm("sr-3", "p1", "p2", lib, cast_now=True, alternative_cost_chosen=True)
        self.assertEqual(res_alt["cast_error"], "alternative_cost_forbidden")
        res_x = resolve_strago_and_relm("sr-4", "p1", "p2", lib, cast_now=True, has_x_cost=True, x_value=3)
        self.assertEqual(res_x["cast_error"], "x_must_be_zero")


if __name__ == "__main__":
    unittest.main()
