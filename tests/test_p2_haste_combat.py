"""Unit tests for the p2-haste-atk shared-mechanic module (quorune.rules.p2_haste_combat)."""

from __future__ import annotations

import unittest

from quorune.extra_combat_model import EXTRA_COMBAT_FOLLOWUP_FIELD
from quorune.rules.p2_haste_combat import (
    ELEMENTAL_SHAMAN_TOKEN_SPEC,
    LIGHTNING_RUNNER_ENERGY_COST,
    LIGHTNING_RUNNER_ENERGY_GAIN,
    P2_HASTE_ATK_CARDS,
    P2_HASTE_ATK_FAMILY,
    TREASURE_TOKEN_SPEC,
    GarnaReturnCandidate,
    chaos_dragon_attack_constraints,
    chaos_dragon_can_attack_recipient,
    choose_territorial_hellkite_opponent,
    count_equipped_attacking_creatures,
    evaluate_hostility_damage_prevention,
    evaluate_hostility_graveyard_shuffle,
    garna_grants_haste,
    hellkite_attack_requirement,
    lightning_runner_extra_combat_effect,
    resolve_chaos_dragon_d20_roll,
    resolve_cloud_attack_trigger,
    resolve_lightning_runner_attack_trigger,
    resolve_skullbriar_combat_damage,
    resolve_skullbriar_zone_change_counters,
    select_garna_return_cards,
    skullbriar_effective_pt,
    validate_equipment_attach_to_creature,
    validate_hellkite_attack_choice,
)


class FamilyMetadataTests(unittest.TestCase):
    def test_family_contains_all_seven_cards(self) -> None:
        self.assertEqual(P2_HASTE_ATK_FAMILY, "p2-haste-atk")
        self.assertEqual(
            P2_HASTE_ATK_CARDS,
            frozenset({
                "Territorial Hellkite",
                "Chaos Dragon",
                "Cloud, Ex-SOLDIER",
                "Garna, the Bloodflame",
                "Hostility",
                "Lightning Runner",
                "Skullbriar, the Walking Grave",
            }),
        )

    def test_token_specs_match_printed_text(self) -> None:
        self.assertEqual(ELEMENTAL_SHAMAN_TOKEN_SPEC["power"], 3)
        self.assertEqual(ELEMENTAL_SHAMAN_TOKEN_SPEC["toughness"], 1)
        self.assertEqual(ELEMENTAL_SHAMAN_TOKEN_SPEC["colors"], ("R",))
        self.assertEqual(ELEMENTAL_SHAMAN_TOKEN_SPEC["subtypes"], ("Elemental", "Shaman"))
        self.assertIn("haste", ELEMENTAL_SHAMAN_TOKEN_SPEC["keywords"])
        self.assertEqual(TREASURE_TOKEN_SPEC["name"], "Treasure")
        self.assertIn("Artifact", TREASURE_TOKEN_SPEC["types"])


class TerritorialHellkiteTests(unittest.TestCase):
    def test_excludes_last_combat_opponent_and_is_deterministic(self) -> None:
        c1 = choose_territorial_hellkite_opponent(
            controller="A",
            active_opponents=("B", "C", "D"),
            attacked_last_combat=("B",),
            seed="seed-1",
            instruction_key="hellkite-1|0",
        )
        c2 = choose_territorial_hellkite_opponent(
            controller="A",
            active_opponents=("D", "C", "B"),
            attacked_last_combat=("B",),
            seed="seed-1",
            instruction_key="hellkite-1|0",
        )
        self.assertEqual(c1, c2)
        self.assertEqual(c1.eligible_opponents, ("C", "D"))
        self.assertIn(c1.chosen_opponent, ("C", "D"))
        self.assertFalse(c1.tap_self)

    def test_taps_self_when_no_eligible_opponent(self) -> None:
        choice = choose_territorial_hellkite_opponent(
            controller="A",
            active_opponents=("B",),
            attacked_last_combat=("B",),
            seed="seed-1",
            instruction_key="hellkite-2|0",
        )
        self.assertTrue(choice.tap_self)
        self.assertIsNone(choice.chosen_opponent)
        self.assertIsNone(hellkite_attack_requirement("hk-1", choice))

    def test_did_not_attack_last_combat_allows_any_opponent(self) -> None:
        choice = choose_territorial_hellkite_opponent(
            controller="A",
            active_opponents=("B", "C"),
            attacked_last_combat=(),
            seed="seed-2",
            instruction_key="hellkite-3|0",
        )
        self.assertEqual(choice.eligible_opponents, ("B", "C"))
        self.assertFalse(choice.tap_self)

    def test_requirement_targets_player_not_planeswalker(self) -> None:
        choice = choose_territorial_hellkite_opponent(
            controller="A",
            active_opponents=("B",),
            attacked_last_combat=(),
            seed="seed-3",
            instruction_key="hellkite-4|0",
        )
        req = hellkite_attack_requirement("hk-1", choice)
        assert req is not None
        self.assertEqual(req.option, "player:B")
        self.assertTrue(req.satisfied_by({"hk-1": "player:B"}))
        self.assertFalse(req.satisfied_by({"hk-1": "pw:B-jace"}))

    def test_attack_choice_rulings_2017_08_25(self) -> None:
        choice = choose_territorial_hellkite_opponent(
            controller="A",
            active_opponents=("B",),
            attacked_last_combat=(),
            seed="s",
            instruction_key="k",
        )
        # Normal: must attack B directly, not B's planeswalker, not C, not skip.
        self.assertTrue(validate_hellkite_attack_choice(choice, declared_player="B").is_legal)
        self.assertFalse(
            validate_hellkite_attack_choice(
                choice, declared_player="B", declared_is_planeswalker=True
            ).is_legal
        )
        self.assertFalse(validate_hellkite_attack_choice(choice, declared_player="C").is_legal)
        self.assertFalse(validate_hellkite_attack_choice(choice, declared_player=None).is_legal)
        # Can't attack B -> free to attack C or not attack.
        self.assertTrue(
            validate_hellkite_attack_choice(
                choice, declared_player="C", can_attack_chosen_player=False
            ).is_legal
        )
        self.assertTrue(
            validate_hellkite_attack_choice(
                choice, declared_player=None, can_attack_chosen_player=False
            ).is_legal
        )
        # Cost specific to attacking B -> free to attack C or B's planeswalker.
        self.assertTrue(
            validate_hellkite_attack_choice(
                choice, declared_player="C", cost_to_attack_chosen_player=True
            ).is_legal
        )
        # Cost to attack at all -> must attack B directly OR not attack.
        self.assertTrue(
            validate_hellkite_attack_choice(
                choice, declared_player=None, cost_to_attack_at_all=True
            ).is_legal
        )
        self.assertFalse(
            validate_hellkite_attack_choice(
                choice, declared_player="C", cost_to_attack_at_all=True
            ).is_legal
        )


class ChaosDragonTests(unittest.TestCase):
    def test_controller_strict_highest_has_no_restriction(self) -> None:
        res = resolve_chaos_dragon_d20_roll(
            controller="A",
            active_players=("A", "B", "C"),
            seed="s",
            instruction_key="cd-1",
            roll_overrides={"A": 18, "B": 12, "C": 7},
        )
        self.assertEqual(res.highest, 18)
        self.assertEqual(res.prohibited_players, ())
        self.assertFalse(res.has_restriction)
        self.assertTrue(chaos_dragon_can_attack_recipient(res, defending_player="B"))
        self.assertTrue(chaos_dragon_can_attack_recipient(res, defending_player="C"))

    def test_opponents_tied_for_highest_all_prohibited(self) -> None:
        res = resolve_chaos_dragon_d20_roll(
            controller="A",
            active_players=("A", "B", "C", "D"),
            seed="s",
            instruction_key="cd-2",
            roll_overrides={"A": 15, "B": 15, "C": 15, "D": 4},
        )
        # Controller tied with B and C -> B and C both had the highest result.
        self.assertEqual(res.prohibited_players, ("B", "C"))
        self.assertFalse(chaos_dragon_can_attack_recipient(res, defending_player="B"))
        self.assertFalse(
            chaos_dragon_can_attack_recipient(res, defending_player="B", is_planeswalker=True)
        )
        self.assertFalse(chaos_dragon_can_attack_recipient(res, defending_player="C"))
        self.assertTrue(chaos_dragon_can_attack_recipient(res, defending_player="D"))
        self.assertFalse(chaos_dragon_can_attack_recipient(res, defending_player="A"))

    def test_constraints_filter_out_prohibited_players_and_planeswalkers(self) -> None:
        res = resolve_chaos_dragon_d20_roll(
            controller="A",
            active_players=("A", "B", "C"),
            seed="s",
            instruction_key="cd-3",
            roll_overrides={"A": 5, "B": 19, "C": 11},
        )
        legal, req = chaos_dragon_attack_constraints(
            "dragon-1",
            res,
            [("p:B", "B"), ("pw:B-lilliana", "B"), ("p:C", "C"), ("pw:C-chandra", "C")],
        )
        self.assertEqual(legal, ("p:C", "pw:C-chandra"))
        assert req is not None
        self.assertTrue(req.satisfied_by({"dragon-1": "p:C"}))
        self.assertTrue(req.satisfied_by({"dragon-1": "pw:C-chandra"}))
        self.assertFalse(req.satisfied_by({"dragon-1": "p:B"}))

    def test_natural_roll_without_overrides_is_deterministic_in_range(self) -> None:
        r1 = resolve_chaos_dragon_d20_roll(
            controller="A", active_players=("A", "B"), seed="seed-x", instruction_key="k-1"
        )
        r2 = resolve_chaos_dragon_d20_roll(
            controller="A", active_players=("A", "B"), seed="seed-x", instruction_key="k-1"
        )
        self.assertEqual(r1, r2)
        for _, val in r1.rolls:
            self.assertGreaterEqual(val, 1)
            self.assertLessEqual(val, 20)


class CloudExSoldierTests(unittest.TestCase):
    def test_equipment_attachment_legality(self) -> None:
        # "up to one" -> None is legal
        self.assertTrue(validate_equipment_attach_to_creature(controller="A", equipment_id=None))
        # Legal Equipment controlled by A
        self.assertTrue(
            validate_equipment_attach_to_creature(
                controller="A",
                equipment_id="eq-1",
                equipment_controller="A",
                is_equipment=True,
                can_legally_attach=True,
            )
        )
        # Illegal: can't legally attach (e.g. protection from artifacts)
        self.assertFalse(
            validate_equipment_attach_to_creature(
                controller="A",
                equipment_id="eq-1",
                equipment_controller="A",
                is_equipment=True,
                can_legally_attach=False,
            )
        )
        # Illegal: opponent's equipment or not an equipment
        self.assertFalse(
            validate_equipment_attach_to_creature(
                controller="A",
                equipment_id="eq-2",
                equipment_controller="B",
                is_equipment=True,
                can_legally_attach=True,
            )
        )
        self.assertFalse(
            validate_equipment_attach_to_creature(
                controller="A",
                equipment_id="aura-1",
                equipment_controller="A",
                is_equipment=False,
                can_legally_attach=True,
            )
        )

    def test_attack_trigger_draws_and_treasure_threshold(self) -> None:
        creatures = [
            {"controller": "A", "attacking": True, "equipped": True},
            {"controller": "A", "attacking": True, "equipped": True},
            {"controller": "A", "attacking": True, "equipped": False},
            {"controller": "A", "attacking": False, "equipped": True},
            {"controller": "B", "attacking": True, "equipped": True},
            {"controller": "A", "attacking": True, "equipped": True, "phased_out": True},
        ]
        self.assertEqual(count_equipped_attacking_creatures(creatures, controller="A"), 2)

        below = resolve_cloud_attack_trigger(controller="A", cloud_power=6, creatures=creatures)
        self.assertEqual(below.draw_count, 2)
        self.assertEqual(below.treasure_count, 0)

        at_threshold = resolve_cloud_attack_trigger(
            controller="A", cloud_power=7, creatures=creatures
        )
        self.assertEqual(at_threshold.draw_count, 2)
        self.assertEqual(at_threshold.treasure_count, 2)


class GarnaBloodflameTests(unittest.TestCase):
    def test_grants_haste_only_to_other_controlled_creatures(self) -> None:
        # Other creature controlled by A -> True
        self.assertTrue(
            garna_grants_haste(
                source_object_id="garna",
                source_controller="A",
                candidate_object_id="goblin",
                candidate_controller="A",
                candidate_is_creature=True,
            )
        )
        # Garna itself -> False
        self.assertFalse(
            garna_grants_haste(
                source_object_id="garna",
                source_controller="A",
                candidate_object_id="garna",
                candidate_controller="A",
                candidate_is_creature=True,
            )
        )
        # Opponent's creature -> False
        self.assertFalse(
            garna_grants_haste(
                source_object_id="garna",
                source_controller="A",
                candidate_object_id="elf",
                candidate_controller="B",
                candidate_is_creature=True,
            )
        )
        # Noncreature permanent -> False
        self.assertFalse(
            garna_grants_haste(
                source_object_id="garna",
                source_controller="A",
                candidate_object_id="sol-ring",
                candidate_controller="A",
                candidate_is_creature=False,
            )
        )

    def test_returns_this_turn_graveyard_creatures_including_self(self) -> None:
        candidates = [
            GarnaReturnCandidate("garna-1", "A", True, False, "graveyard", 5),
            GarnaReturnCandidate("milled-cr", "A", True, False, "graveyard", 5),
            GarnaReturnCandidate("old-cr", "A", True, False, "graveyard", 4),
            GarnaReturnCandidate("spell-1", "A", False, False, "graveyard", 5),
            GarnaReturnCandidate("token-1", "A", True, True, "graveyard", 5),
            GarnaReturnCandidate("opp-cr", "B", True, False, "graveyard", 5),
            GarnaReturnCandidate("exiled-cr", "A", True, False, "exile", 5),
        ]
        self.assertEqual(
            select_garna_return_cards(candidates, owner="A", current_turn=5),
            ("garna-1", "milled-cr"),
        )


class HostilityTests(unittest.TestCase):
    def test_prevents_controlled_spell_damage_to_opponent_and_creates_tokens(self) -> None:
        res = evaluate_hostility_damage_prevention(
            hostility_controller="A",
            source_controller="A",
            is_spell=True,
            recipient_player="B",
            damage_amount=5,
        )
        self.assertTrue(res.applies)
        self.assertEqual(res.prevented_amount, 5)
        self.assertEqual(res.remaining_damage, 0)
        self.assertEqual(res.tokens_to_create, 5)
        assert res.token_spec is not None
        self.assertEqual(res.token_spec["power"], 3)
        self.assertEqual(res.token_spec["toughness"], 1)

    def test_ignores_non_spell_self_creature_or_unpreventable_damage(self) -> None:
        # Combat/ability damage
        r_ability = evaluate_hostility_damage_prevention(
            hostility_controller="A",
            source_controller="A",
            is_spell=False,
            recipient_player="B",
            damage_amount=4,
        )
        self.assertFalse(r_ability.applies)
        self.assertEqual(r_ability.remaining_damage, 4)
        # Self damage
        r_self = evaluate_hostility_damage_prevention(
            hostility_controller="A",
            source_controller="A",
            is_spell=True,
            recipient_player="A",
            damage_amount=3,
        )
        self.assertFalse(r_self.applies)
        # Creature recipient (None player)
        r_cr = evaluate_hostility_damage_prevention(
            hostility_controller="A",
            source_controller="A",
            is_spell=True,
            recipient_player=None,
            damage_amount=3,
        )
        self.assertFalse(r_cr.applies)
        # Unpreventable damage (CR 615.12)
        r_unprev = evaluate_hostility_damage_prevention(
            hostility_controller="A",
            source_controller="A",
            is_spell=True,
            recipient_player="B",
            damage_amount=3,
            damage_preventable=False,
        )
        self.assertFalse(r_unprev.applies)
        self.assertEqual(r_unprev.tokens_to_create, 0)
        self.assertEqual(r_unprev.remaining_damage, 3)

    def test_graveyard_shuffle_rulings_2007_10_01(self) -> None:
        # Normal entry into graveyard
        normal = evaluate_hostility_graveyard_shuffle(entered_graveyard=True)
        self.assertTrue(normal.triggered)
        self.assertTrue(normal.move_card_to_library)
        self.assertTrue(normal.shuffle_library)
        # Replaced before hitting graveyard (e.g. Rest in Peace)
        replaced = evaluate_hostility_graveyard_shuffle(entered_graveyard=False)
        self.assertFalse(replaced.triggered)
        self.assertFalse(replaced.shuffle_library)
        # Lost ability in graveyard (e.g. Yixlid Jailer)
        jailer = evaluate_hostility_graveyard_shuffle(
            entered_graveyard=True, has_ability_in_graveyard=False
        )
        self.assertFalse(jailer.triggered)
        # Removed before resolution: stays in new zone, owner still shuffles
        exiled_mid = evaluate_hostility_graveyard_shuffle(
            entered_graveyard=True, still_in_graveyard_at_resolution=False
        )
        self.assertTrue(exiled_mid.triggered)
        self.assertFalse(exiled_mid.move_card_to_library)
        self.assertTrue(exiled_mid.shuffle_library)


class LightningRunnerTests(unittest.TestCase):
    def test_gains_energy_without_paying(self) -> None:
        res = resolve_lightning_runner_attack_trigger(
            controller="A",
            current_energy=3,
            pay_energy=False,
            controlled_creature_ids=("lr-1", "bear-1"),
        )
        self.assertEqual(res.energy_after_gain, 3 + LIGHTNING_RUNNER_ENERGY_GAIN)
        self.assertFalse(res.paid_energy)
        self.assertEqual(res.energy_final, 5)
        self.assertEqual(res.untap_creature_ids, ())
        self.assertEqual(res.extra_combat_phases_added, 0)

    def test_pays_eight_untaps_all_controlled_and_adds_extra_combat(self) -> None:
        res = resolve_lightning_runner_attack_trigger(
            controller="A",
            current_energy=6,
            pay_energy=True,
            controlled_creature_ids=("lr-1", "non-attacker-1", "mana-dork"),
        )
        self.assertEqual(res.energy_after_gain, LIGHTNING_RUNNER_ENERGY_COST)
        self.assertTrue(res.paid_energy)
        self.assertEqual(res.energy_final, 0)
        self.assertEqual(res.untap_creature_ids, ("lr-1", "mana-dork", "non-attacker-1"))
        self.assertEqual(res.extra_combat_phases_added, 1)

    def test_cannot_pay_more_energy_than_available(self) -> None:
        with self.assertRaises(ValueError):
            resolve_lightning_runner_attack_trigger(
                controller="A",
                current_energy=5,
                pay_energy=True,
                controlled_creature_ids=("lr-1",),
            )

    def test_links_to_canonical_extra_combat_model(self) -> None:
        eff = lightning_runner_extra_combat_effect()
        self.assertEqual(eff["op"], "set_public_tap_state")
        self.assertFalse(eff["tapped"])
        self.assertIn(EXTRA_COMBAT_FOLLOWUP_FIELD, eff)
        self.assertTrue(eff[EXTRA_COMBAT_FOLLOWUP_FIELD]["controlled_creatures"])


class SkullbriarTests(unittest.TestCase):
    def test_combat_damage_grants_single_plus_one_counter(self) -> None:
        self.assertEqual(
            resolve_skullbriar_combat_damage(
                is_combat_damage=True, recipient_is_player=True, damage_amount=7
            ),
            1,
        )
        self.assertEqual(
            resolve_skullbriar_combat_damage(
                is_combat_damage=False, recipient_is_player=True, damage_amount=3
            ),
            0,
        )
        self.assertEqual(
            resolve_skullbriar_combat_damage(
                is_combat_damage=True, recipient_is_player=False, damage_amount=5
            ),
            0,
        )

    def test_retains_all_counters_across_non_hand_library_zones(self) -> None:
        counters = {"+1/+1": 3, "flying": 1, "deathtouch": 1}
        for dest in ("graveyard", "exile", "command", "battlefield"):
            res = resolve_skullbriar_zone_change_counters(
                origin_zone="battlefield",
                destination_zone=dest,
                counters=counters,
            )
            self.assertTrue(res.counters_retained)
            self.assertFalse(res.counts_as_placed)
            self.assertTrue(res.retains_on_future_moves)
            self.assertEqual(res.counter_dict(), counters)

    def test_loses_counters_moving_to_hand_or_library(self) -> None:
        for dest in ("hand", "library"):
            res = resolve_skullbriar_zone_change_counters(
                origin_zone="battlefield",
                destination_zone=dest,
                counters={"+1/+1": 4},
            )
            self.assertFalse(res.counters_retained)
            self.assertEqual(res.counter_dict(), {})

    def test_yixlid_jailer_and_copy_rulings_2011_09_22(self) -> None:
        # Origin zone lacks ability (e.g. Yixlid Jailer in graveyard)
        jailer = resolve_skullbriar_zone_change_counters(
            origin_zone="graveyard",
            destination_zone="battlefield",
            counters={"+1/+1": 2},
            has_ability_in_origin_zone=False,
        )
        self.assertFalse(jailer.counters_retained)
        # Copy keeps counters leaving battlefield, then stops being a copy
        copy_move = resolve_skullbriar_zone_change_counters(
            origin_zone="battlefield",
            destination_zone="graveyard",
            counters={"+1/+1": 2, "shield": 1},
            is_copy=True,
        )
        self.assertTrue(copy_move.counters_retained)
        self.assertFalse(copy_move.retains_on_future_moves)
        self.assertEqual(copy_move.counter_dict(), {"+1/+1": 2, "shield": 1})

    def test_effective_pt_in_any_zone(self) -> None:
        self.assertEqual(skullbriar_effective_pt(1, 1, {"+1/+1": 3, "-1/-1": 1}), (3, 3))
        self.assertEqual(skullbriar_effective_pt(1, 1, {"flying": 1}), (1, 1))


if __name__ == "__main__":
    unittest.main()
