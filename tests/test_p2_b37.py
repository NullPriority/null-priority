"""Tests for the ``p2-b37`` spell/trigger/library-cast precon family."""
from __future__ import annotations

import unittest

from quorune.rules.p2_b37 import (
    FAMILY_CARDS,
    FAMILY_ID,
    MAGMA_OPUS_ELEMENTAL_TOKEN,
    TREASURE_TOKEN_DEFINITION,
    activate_magma_opus_treasure,
    activate_marshland_bloodcaster,
    apnap_order,
    apply_marshland_bloodcaster_on_cast,
    can_cast_from_top_with_melek,
    melek_public_top_card,
    opponents_in_turn_order,
    resolve_clash,
    resolve_magma_opus,
    resolve_mana_charged_dragon_trigger,
    resolve_manaform_end_step_exile,
    resolve_manaform_hellkite_trigger,
    resolve_manifold_insights,
    resolve_marvo_win_clash_trigger,
    resolve_melek_copy_trigger,
    state_replay_hash,
    validate_magma_opus_targets,
)


class P2B37Tests(unittest.TestCase):
    def test_p2_b37_family_metadata_and_turn_order(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b37")
        self.assertEqual(len(FAMILY_CARDS), 7)
        self.assertEqual(apnap_order(("p1", "p2", "p3", "p4"), "p2"), ("p2", "p3", "p4", "p1"))
        self.assertEqual(opponents_in_turn_order(("p1", "p2", "p3", "p4"), "p2"), ("p3", "p4", "p1"))
        with self.assertRaises(ValueError):
            apnap_order((), "p1")
        with self.assertRaises(ValueError):
            apnap_order(("p1", "p2"), "p9")

    def test_magma_opus_targets_fizzle_and_treasure(self) -> None:
        # Overlapping damage and tap target is allowed; must be 2 distinct tap targets.
        self.assertEqual(
            validate_magma_opus_targets({"c1": 2, "c2": 2}, ("c1", "l1")),
            (True, None),
        )
        self.assertEqual(
            validate_magma_opus_targets({"c1": 3}, ("l1", "l2")),
            (False, "damage_must_total_4"),
        )
        self.assertEqual(
            validate_magma_opus_targets({"c1": 4}, ("l1", "l1")),
            (False, "tap_targets_must_be_distinct"),
        )
        self.assertEqual(
            validate_magma_opus_targets({"c1": 1, "c2": 1, "c3": 1, "c4": 1, "c5": 0}, ("l1", "l2")),
            (False, "too_many_damage_targets"),
        )

        # Partial legality still resolves token and draw 2.
        res = resolve_magma_opus(
            "mo-1",
            "p1",
            {"c1": 3, "c2": 1},
            ("c1", "l1"),
            legal_damage_targets={"c2"},
            legal_tap_targets=(),
        )
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["damage_dealt"], {"c2": 1})
        self.assertEqual(res["tapped_permanents"], [])
        self.assertEqual(res["tokens_created"], [MAGMA_OPUS_ELEMENTAL_TOKEN])
        self.assertEqual(res["cards_drawn"], 2)

        # All targets illegal -> full fizzle (no token, no draw).
        fizz = resolve_magma_opus(
            "mo-2",
            "p1",
            {"c1": 4},
            ("l1", "l2"),
            legal_damage_targets=(),
            legal_tap_targets=(),
        )
        self.assertTrue(fizz["fizzled"])
        self.assertEqual(fizz["tokens_created"], [])
        self.assertEqual(fizz["cards_drawn"], 0)

        # Discard ability from hand with hybrid mana.
        tr = activate_magma_opus_treasure("mo-3", "p1", "hand", ("U", "R"))
        self.assertEqual(tr["tokens_created"], [TREASURE_TOKEN_DEFINITION])
        self.assertEqual(tr["discarded_to"], "graveyard")
        with self.assertRaises(ValueError):
            activate_magma_opus_treasure("mo-3", "p1", "graveyard", ("U", "U"))
        with self.assertRaises(ValueError):
            activate_magma_opus_treasure("mo-3", "p1", "hand", ("B", "R"))

    def test_mana_charged_dragon_join_forces(self) -> None:
        skip = resolve_mana_charged_dragon_trigger(
            "mcd-1", "p1", ("p1", "p2", "p3"), "etb", {"p1": 2}
        )
        self.assertFalse(skip["triggered"])

        res = resolve_mana_charged_dragon_trigger(
            "mcd-1",
            "p2",
            ("p1", "p2", "p3"),
            "attack",
            {"p1": 1, "p2": 3, "p3": 2},
            available_mana={"p1": 2, "p2": 4, "p3": 2},
        )
        self.assertTrue(res["triggered"])
        self.assertEqual(
            [e["seat"] for e in res["payments_in_order"]],
            ["p2", "p3", "p1"],
        )
        self.assertEqual(res["power_bonus"], 6)
        self.assertEqual(res["resulting_power"], 11)
        self.assertEqual(res["resulting_toughness"], 5)

        with self.assertRaises(ValueError):
            resolve_mana_charged_dragon_trigger(
                "mcd-1", "p1", ("p1", "p2"), "block", {"p1": 5}, available_mana={"p1": 2}
            )

    def test_manaform_hellkite_actual_mana_and_end_step_exile(self) -> None:
        # Creature spell does not trigger.
        self.assertFalse(
            resolve_manaform_hellkite_trigger(
                "mh-1", "p1", "p1", {"type_line": "Creature — Elf"}, actual_mana_spent=2
            )["triggered"]
        )
        # Copy (not cast) does not trigger.
        self.assertFalse(
            resolve_manaform_hellkite_trigger(
                "mh-1", "p1", "p1", {"type_line": "Instant"}, actual_mana_spent=2, was_cast=False
            )["triggered"]
        )
        # Free cast makes 0/0 Dragon Illusion.
        zero = resolve_manaform_hellkite_trigger(
            "mh-1", "p1", "p1", {"type_line": "Sorcery", "mana_value": 8}, actual_mana_spent=0, current_turn=3
        )
        self.assertTrue(zero["triggered"])
        self.assertEqual(zero["token"]["characteristics"]["power"], "0")
        self.assertTrue(zero["token"]["dies_to_zero_toughness_sba"])

        # Paid noncreature cast makes X/X flying haste token and exiles at end step.
        three = resolve_manaform_hellkite_trigger(
            "mh-1", "p1", "p1", {"type_line": "Instant"}, actual_mana_spent=3, token_id="tok-3", current_turn=4
        )
        self.assertEqual(three["token"]["characteristics"]["power"], "3")
        self.assertEqual(three["token"]["characteristics"]["keywords"], ["flying", "haste"])
        exile_wait = resolve_manaform_end_step_exile(three["delayed_trigger"], ["tok-3"], "main_2")
        self.assertFalse(exile_wait["fired"])
        exile_ok = resolve_manaform_end_step_exile(three["delayed_trigger"], ["tok-3"], "beginning_of_end_step")
        self.assertTrue(exile_ok["fired"])
        self.assertEqual(exile_ok["exiled_token_id"], "tok-3")

    def test_manifold_insights_turn_order_and_shortage(self) -> None:
        lib = [
            {"id": "l1", "type_line": "Land"},
            {"id": "s1", "type_line": "Instant"},
            {"id": "s2", "type_line": "Creature — Bird"},
            {"id": "s3", "type_line": "Sorcery"},
            {"id": "s4", "type_line": "Artifact"},
            {"id": "l2", "type_line": "Basic Land — Island"},
            {"id": "l3", "type_line": "Land"},
            {"id": "l4", "type_line": "Land"},
            {"id": "l5", "type_line": "Land"},
            {"id": "l6", "type_line": "Land"},
            {"id": "deep1", "type_line": "Land"},
        ]
        res1 = resolve_manifold_insights(
            "mi-1", "p1", ("p1", "p2", "p3", "p4"), lib, {"p2": "s1", "p3": "s2", "p4": "s3"}, rng_seed=42
        )
        res2 = resolve_manifold_insights(
            "mi-1", "p1", ("p1", "p2", "p3", "p4"), lib, {"p2": "s1", "p3": "s2", "p4": "s3"}, rng_seed=42
        )
        self.assertEqual(state_replay_hash(res1), state_replay_hash(res2))
        self.assertEqual(res1["opponent_order"], ["p2", "p3", "p4"])
        self.assertEqual(res1["to_hand_ids"], ["s1", "s2", "s3"])
        self.assertEqual(res1["new_library_ids"][0], "deep1")
        self.assertEqual(len(res1["to_bottom_ids"]), 7)
        self.assertTrue(res1["resolution_atomic"])

        # Cannot choose a land or duplicate.
        with self.assertRaises(ValueError):
            resolve_manifold_insights("mi-2", "p1", ("p1", "p2", "p3"), lib, {"p2": "l1", "p3": "s1"})
        with self.assertRaises(ValueError):
            resolve_manifold_insights("mi-2", "p1", ("p1", "p2", "p3"), lib, {"p2": "s1", "p3": "s1"})

        # Fewer nonlands than opponents -> all nonlands go to hand.
        sparse = [{"id": "l1", "type_line": "Land"}, {"id": "s1", "type_line": "Instant"}]
        res_sparse = resolve_manifold_insights("mi-3", "p1", ("p1", "p2", "p3", "p4"), sparse, {})
        self.assertEqual(res_sparse["to_hand_ids"], ["s1"])
        self.assertEqual(res_sparse["to_bottom_ids"], ["l1"])

    def test_marshland_bloodcaster_one_shot_and_rulings(self) -> None:
        eff = activate_marshland_bloodcaster("mb-1", "p1", turn_number=2)
        # Declining still consumes the window.
        eff2, info_decl = apply_marshland_bloodcaster_on_cast(
            eff, "p1", spell_mana_value=3, current_life=20, use_life_payment=False, turn_number=2
        )
        self.assertFalse(eff2.active)
        self.assertTrue(info_decl["consumed"])
        self.assertFalse(info_decl["applied"])

        # Paying life forces X=0 when {X} is in cost.
        eff3 = activate_marshland_bloodcaster("mb-1", "p1", turn_number=3)
        eff4, info_paid = apply_marshland_bloodcaster_on_cast(
            eff3, "p1", spell_mana_value=4, current_life=10, use_life_payment=True, has_x_in_cost=True, turn_number=3
        )
        self.assertFalse(eff4.active)
        self.assertTrue(info_paid["applied"])
        self.assertEqual(info_paid["life_paid"], 4)
        self.assertEqual(info_paid["remaining_life"], 6)
        self.assertTrue(info_paid["forced_x_zero"])

        # Alternative cost conflict, unpaid mandatory additional cost, and insufficient life fail.
        eff5 = activate_marshland_bloodcaster("mb-1", "p1", turn_number=4)
        with self.assertRaises(ValueError):
            apply_marshland_bloodcaster_on_cast(
                eff5, "p1", 4, 10, use_life_payment=True, using_other_alternative_cost=True, turn_number=4
            )
        with self.assertRaises(ValueError):
            apply_marshland_bloodcaster_on_cast(
                eff5, "p1", 4, 10, use_life_payment=True, additional_cost_paid=False, turn_number=4
            )
        with self.assertRaises(ValueError):
            apply_marshland_bloodcaster_on_cast(
                eff5, "p1", 12, 10, use_life_payment=True, turn_number=4
            )

    def test_marvo_clash_and_free_cast(self) -> None:
        clash = resolve_clash(
            "p1",
            "p2",
            [{"id": "a1", "mana_value": 7}, {"id": "a2", "mana_value": 1}],
            [{"id": "d1", "mana_value": 3}, {"id": "d2", "mana_value": 2}],
            attacker_placement="bottom",
            defender_placement="top",
        )
        self.assertEqual(clash["winner"], "p1")
        self.assertEqual(clash["attacker_library_ids"], ["a2", "a1"])
        self.assertEqual(clash["defender_library_ids"], ["d1", "d2"])

        tie = resolve_clash(
            "p1", "p2", [{"id": "a1", "mana_value": 3}], [{"id": "d1", "mana_value": 3}]
        )
        self.assertIsNone(tie["winner"])

        hand = [
            {"id": "h1", "name": "Big Spell", "type_line": "Sorcery", "mana_value": 8},
            {"id": "h2", "name": "Too Big", "type_line": "Sorcery", "mana_value": 9},
            {"id": "h3", "name": "Island", "type_line": "Basic Land — Island", "mana_value": 0},
        ]
        win = resolve_marvo_win_clash_trigger("marvo-1", "p1", "p1", hand, cast_card_id="h1")
        self.assertTrue(win["triggered"])
        self.assertEqual(win["cards_drawn"], 1)
        self.assertEqual(win["free_cast"]["alternative_cost"], "without_paying_mana_cost")

        with self.assertRaises(ValueError):
            resolve_marvo_win_clash_trigger("marvo-1", "p1", "p1", hand, cast_card_id="h2")
        with self.assertRaises(ValueError):
            resolve_marvo_win_clash_trigger("marvo-1", "p1", "p1", hand, cast_card_id="h3")

        loss = resolve_marvo_win_clash_trigger("marvo-1", "p1", "p2", hand, cast_card_id="h1")
        self.assertFalse(loss["triggered"])
        self.assertEqual(loss["cards_drawn"], 0)

    def test_melek_top_cast_and_copy_trigger(self) -> None:
        lib = [{"id": "t1", "name": "Divination", "type_line": "Sorcery"}]
        self.assertEqual(melek_public_top_card(lib)["id"], "t1")
        self.assertIsNone(melek_public_top_card([]))

        self.assertEqual(
            can_cast_from_top_with_melek(
                lib[0], is_controller_turn=True, phase="main_1", stack_empty=True, has_priority=True
            ),
            (True, None),
        )
        self.assertEqual(
            can_cast_from_top_with_melek(
                lib[0], is_controller_turn=False, phase="main_1", stack_empty=True, has_priority=True
            ),
            (False, "sorcery_requires_own_turn"),
        )
        self.assertEqual(
            can_cast_from_top_with_melek(
                lib[0], is_controller_turn=True, phase="main_1", stack_empty=True, has_priority=True, action="cycle"
            ),
            (False, "not_in_hand_cannot_perform_action"),
        )

        # Does not trigger for spells cast from hand (e.g. miracle).
        self.assertFalse(
            resolve_melek_copy_trigger(
                "melek-1", "p1", {"name": "Thunderous Wrath", "type_line": "Instant"}, cast_from_zone="hand"
            )["triggered"]
        )
        # Copy preserves X, modes, additional costs, and keeps orig target when candidate is illegal.
        copied = resolve_melek_copy_trigger(
            "melek-1",
            "p1",
            {"name": "Comet Storm", "type_line": "Instant"},
            cast_from_zone="library",
            original_targets=("p2", "p3"),
            new_targets=("p4", "illegal"),
            legal_target_set={"p2", "p3", "p4"},
            x_value=5,
            modes=("mode_a",),
            additional_costs_snapshot={"kicked": 1},
        )
        self.assertTrue(copied["triggered"])
        self.assertTrue(copied["copy_created_on_stack"])
        self.assertFalse(copied["copy_is_cast"])
        self.assertEqual(copied["targets"], ["p4", "p3"])
        self.assertEqual(copied["x_value"], 5)
        self.assertEqual(copied["modes"], ["mode_a"])
        self.assertEqual(copied["additional_costs_snapshot"], {"kicked": 1})


if __name__ == "__main__":
    unittest.main()
