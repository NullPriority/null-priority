"""Unit tests for P2 shared-mechanic family ``p2-sac-source``."""

from __future__ import annotations

import unittest

from quorune.rules.p2_sac_source import (
    BALANCE_STEPS,
    P2_SAC_SOURCE_CARDS,
    P2_SAC_SOURCE_SPECS,
    CreatureSnapshot,
    apply_aeon_engine_reversal,
    apply_tyrite_god_grant,
    apply_tyrite_indestructible_counter,
    grant_protection_from_opponents,
    is_legal_god_target,
    is_legal_legendary_creature_target,
    is_legal_nonbasic_land_target,
    next_seat_in_order,
    opponent_land_threshold_met,
    plan_balance_step,
    protection_blocks_action,
    resolve_balance_step,
    resolve_coin_of_fate_split,
    resolve_surveyor_scope,
    reverse_turn_order,
    snapshot_whisperwood_grant,
    surveyor_scope_max_search_count,
    validate_coin_of_fate_exile_cost,
)


class TestP2SacSourceSpecs(unittest.TestCase):
    def test_all_eight_cards_present(self):
        self.assertEqual(len(P2_SAC_SOURCE_CARDS), 8)
        self.assertEqual(set(P2_SAC_SOURCE_SPECS.keys()), set(P2_SAC_SOURCE_CARDS))
        self.assertTrue(P2_SAC_SOURCE_SPECS["Tectonic Edge"].existing_exact_in_registry)
        self.assertTrue(P2_SAC_SOURCE_SPECS["Tyrite Sanctum"].existing_exact_in_registry)


class TestAeonEngine(unittest.TestCase):
    def test_four_player_reversal_changes_direction_preserving_active_seat(self):
        order = ("A", "B", "C", "D")
        receipt = apply_aeon_engine_reversal(order, active_seat="B")
        self.assertEqual(receipt["new_order"], ("D", "C", "B", "A"))
        self.assertEqual(receipt["previous_next_seat"], "C")
        self.assertEqual(receipt["new_next_seat"], "A")
        self.assertTrue(receipt["direction_changed"])
        # Reversing twice restores original direction.
        second = apply_aeon_engine_reversal(receipt["new_order"], active_seat="B")
        self.assertEqual(second["new_next_seat"], "C")

    def test_two_player_reversal_is_not_direction_change(self):
        receipt = apply_aeon_engine_reversal(("A", "B"), active_seat="A")
        self.assertEqual(receipt["new_next_seat"], "B")
        self.assertFalse(receipt["direction_changed"])

    def test_validation_errors(self):
        with self.assertRaises(ValueError):
            reverse_turn_order(())
        with self.assertRaises(ValueError):
            reverse_turn_order(("A", "A"))
        with self.assertRaises(ValueError):
            next_seat_in_order(("A", "B"), "Z")


class TestCliffsideRescuer(unittest.TestCase):
    def test_grants_protection_from_each_opponent_until_cleanup(self):
        grant = grant_protection_from_opponents(
            target_object_id="perm-1",
            target_controller="A",
            activator="A",
            opponents=("B", "C", "D"),
        )
        self.assertEqual(grant.expires_step, "cleanup")
        self.assertEqual(grant.protected_from_players, frozenset({"B", "C", "D"}))
        self.assertFalse(grant.protects_from("A"))
        for action in ("damage", "enchant", "equip", "fortify", "block", "target"):
            self.assertTrue(protection_blocks_action(grant, source_controller="B", action_kind=action))
            self.assertFalse(protection_blocks_action(grant, source_controller="A", action_kind=action))

    def test_rejects_opponent_controlled_target(self):
        with self.assertRaises(ValueError):
            grant_protection_from_opponents(
                target_object_id="perm-b",
                target_controller="B",
                activator="A",
                opponents=("B", "C"),
            )


class TestCoinOfFate(unittest.TestCase):
    def test_exile_cost_validation(self):
        gy = {"c1": frozenset({"Creature"}), "c2": frozenset({"Artifact", "Creature"}), "i1": frozenset({"Instant"})}
        self.assertEqual(validate_coin_of_fate_exile_cost(("c1", "c2"), gy), ("c1", "c2"))
        with self.assertRaises(ValueError):
            validate_coin_of_fate_exile_cost(("c1", "i1"), gy)
        with self.assertRaises(ValueError):
            validate_coin_of_fate_exile_cost(("c1", "c1"), gy)
        with self.assertRaises(ValueError):
            validate_coin_of_fate_exile_cost(("c1",), gy)

    def test_resolution_splits_cards_and_transfers_monarch(self):
        res = resolve_coin_of_fate_split(
            remaining_exiled_ids=("c1", "c2"),
            opponent_chosen_for_bottom="c1",
            activator="A",
            previous_monarch="B",
        )
        self.assertEqual(res.bottom_card_id, "c1")
        self.assertEqual(res.battlefield_card_id, "c2")
        self.assertTrue(res.battlefield_tapped)
        self.assertEqual(res.new_monarch, "A")
        self.assertTrue(res.monarch_changed)

    def test_do_as_much_as_you_can_when_exiled_cards_gone(self):
        res_one = resolve_coin_of_fate_split(
            remaining_exiled_ids=("c2",),
            opponent_chosen_for_bottom="c2",
            activator="A",
            previous_monarch="A",
        )
        self.assertEqual(res_one.bottom_card_id, "c2")
        self.assertIsNone(res_one.battlefield_card_id)
        self.assertFalse(res_one.battlefield_tapped)
        self.assertFalse(res_one.monarch_changed)

        res_none = resolve_coin_of_fate_split(
            remaining_exiled_ids=(),
            opponent_chosen_for_bottom=None,
            activator="A",
            previous_monarch=None,
        )
        self.assertIsNone(res_none.bottom_card_id)
        self.assertIsNone(res_none.battlefield_card_id)
        self.assertEqual(res_none.new_monarch, "A")
        self.assertTrue(res_none.monarch_changed)


class TestMagusOfTheBalance(unittest.TestCase):
    def test_equalizes_lands_hands_creatures(self):
        self.assertEqual(BALANCE_STEPS, ("lands", "hand", "creatures"))
        lands = {"A": ("l1", "l2", "l3", "l4"), "B": ("b1", "b2"), "C": ("c1", "c2", "c3")}
        plan = plan_balance_step(step="lands", object_ids_by_player=lands, apnap_order=("A", "B", "C"))
        self.assertEqual(plan.minimum_count, 2)
        self.assertEqual(plan.remove_counts, {"A": 2, "B": 0, "C": 1})

        removed = resolve_balance_step(
            step="lands",
            object_ids_by_player=lands,
            kept_by_player={"A": ("l1", "l3"), "C": ("c2", "c3")},
            apnap_order=("A", "B", "C"),
        )
        self.assertEqual(removed, {"A": ("l2", "l4"), "B": (), "C": ("c1",)})

    def test_rejects_wrong_keep_count_or_foreign_object(self):
        hands = {"A": ("h1", "h2", "h3"), "B": ("b1",)}
        with self.assertRaises(ValueError):
            resolve_balance_step(step="hand", object_ids_by_player=hands, kept_by_player={"A": ("h1", "h2")}, apnap_order=("A", "B"))
        with self.assertRaises(ValueError):
            resolve_balance_step(step="hand", object_ids_by_player=hands, kept_by_player={"A": ("b1",)}, apnap_order=("A", "B"))


class TestSurveyorsScope(unittest.TestCase):
    def test_counts_only_players_with_at_least_two_more_lands_and_shuffles(self):
        counts = {"A": 2, "B": 3, "C": 4, "D": 6}
        self.assertEqual(surveyor_scope_max_search_count(counts, "A"), 2)
        supers = {
            "p1": frozenset({"Basic"}),
            "p2": frozenset({"Basic"}),
            "nb": frozenset(),
        }
        types = {
            "p1": frozenset({"Land"}),
            "p2": frozenset({"Land"}),
            "nb": frozenset({"Land"}),
        }
        res = resolve_surveyor_scope(
            land_counts_by_player=counts,
            activator="A",
            selected_card_ids=("p1", "p2"),
            library_supertypes=supers,
            library_types=types,
        )
        self.assertEqual(res["max_count"], 2)
        self.assertEqual(res["to_battlefield"], ("p1", "p2"))
        self.assertFalse(res["tapped"])
        self.assertTrue(res["shuffled"])

        with self.assertRaises(ValueError):
            resolve_surveyor_scope(
                land_counts_by_player=counts,
                activator="A",
                selected_card_ids=("nb",),
                library_supertypes=supers,
                library_types=types,
            )

    def test_zero_search_still_shuffles(self):
        res = resolve_surveyor_scope(
            land_counts_by_player={"A": 4, "B": 5},
            activator="A",
            selected_card_ids=(),
            library_supertypes={},
            library_types={},
        )
        self.assertEqual(res["max_count"], 0)
        self.assertEqual(res["to_battlefield"], ())
        self.assertTrue(res["shuffled"])


class TestTectonicEdgeAndTyriteSanctum(unittest.TestCase):
    def test_tectonic_edge_threshold_and_nonbasic_target(self):
        self.assertFalse(opponent_land_threshold_met({"A": 5, "B": 3, "C": 2}, activator="A", opponents=("B", "C")))
        self.assertTrue(opponent_land_threshold_met({"A": 2, "B": 4, "C": 1}, activator="A", opponents=("B", "C")))
        self.assertTrue(is_legal_nonbasic_land_target(supertypes=frozenset(), types=frozenset({"Land"})))
        self.assertFalse(is_legal_nonbasic_land_target(supertypes=frozenset({"Basic"}), types=frozenset({"Land"})))

    def test_tyrite_sanctum_god_grant_and_indestructible_counter(self):
        self.assertTrue(is_legal_legendary_creature_target(supertypes=frozenset({"Legendary"}), types=frozenset({"Creature"})))
        self.assertFalse(is_legal_legendary_creature_target(supertypes=frozenset(), types=frozenset({"Creature"})))

        updated = apply_tyrite_god_grant(
            supertypes=frozenset({"Legendary"}),
            types=frozenset({"Creature"}),
            subtypes=frozenset({"Dog"}),
            counters={},
        )
        self.assertIn("God", updated["subtypes"])
        self.assertIn("Dog", updated["subtypes"])
        self.assertEqual(updated["counters"]["+1/+1"], 1)

        self.assertTrue(is_legal_god_target(subtypes=updated["subtypes"]))
        after_ind = apply_tyrite_indestructible_counter(
            subtypes=updated["subtypes"],
            counters=updated["counters"],
        )
        self.assertEqual(after_ind["indestructible"], 1)

        with self.assertRaises(ValueError):
            apply_tyrite_indestructible_counter(subtypes=frozenset({"Dog"}), counters={})


class TestWhisperwoodElemental(unittest.TestCase):
    def test_snapshot_includes_only_face_up_nontoken_controlled_creatures(self):
        bf = (
            CreatureSnapshot("c-ok", "A", is_creature=True, is_face_up=True, is_token=False),
            CreatureSnapshot("c-facedown", "A", is_creature=True, is_face_up=False, is_token=False),
            CreatureSnapshot("c-token", "A", is_creature=True, is_face_up=True, is_token=True),
            CreatureSnapshot("c-noncreature", "A", is_creature=False, is_face_up=True, is_token=False),
            CreatureSnapshot("c-opponent", "B", is_creature=True, is_face_up=True, is_token=False),
        )
        grant = snapshot_whisperwood_grant(activator="A", battlefield=bf)
        self.assertEqual(grant.affected_object_ids, frozenset({"c-ok"}))
        self.assertTrue(grant.triggers_for_death("c-ok"))
        self.assertFalse(grant.triggers_for_death("c-facedown"))
        self.assertFalse(grant.triggers_for_death("c-token"))
        self.assertFalse(grant.triggers_for_death("c-later-etb"))


if __name__ == "__main__":
    unittest.main()
