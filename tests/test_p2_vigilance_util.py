from __future__ import annotations

import unittest

from quorune.rules.p2_vigilance_util import (
    AdarkarDelayedReturnRecord,
    CAPABILITY_ID,
    FAMILY_ID,
    P2VigilanceError,
    RONSO_RAGE_ABILITY_TEXT,
    RidersOfGavonyProtection,
    VIGILANCE_FAMILY_CARDS,
    build_kimahri_copy_characteristics,
    can_block_with_riders_protection,
    can_target_with_riders_protection,
    create_adarkar_delayed_return,
    has_protection_from_source,
    has_vigilance_keyword,
    is_nonland_card,
    is_odd_mana_value,
    is_valid_creature_type,
    prevents_damage_with_riders_protection,
    resolve_adarkar_death_event,
    resolve_parley_combat_trigger,
    resolve_ronso_rage_trigger,
    resolve_tariel_ability,
    resolve_yennett_attack_trigger,
    vigilance_can_attack_and_activate_tap,
)


class P2VigilanceSharedTests(unittest.TestCase):
    def test_family_metadata_and_keywords(self) -> None:
        self.assertEqual(CAPABILITY_ID, "combat.attack.vigilance")
        self.assertEqual(FAMILY_ID, "p2-vigilance")
        self.assertEqual(
            VIGILANCE_FAMILY_CARDS,
            (
                "Adarkar Valkyrie",
                "Ambassador K'Ehleyr",
                "Kimahri, Valiant Guardian",
                "Riders of Gavony",
                "Tariel, Reckoner of Souls",
                "Yennett, Cryptic Sovereign",
            ),
        )
        self.assertTrue(has_vigilance_keyword(("Flying", "Vigilance")))
        self.assertTrue(has_vigilance_keyword(["vigilance", "vigilance"]))
        self.assertFalse(has_vigilance_keyword(("Flying", "Menace")))

    def test_vigilance_attack_then_tap_interaction(self) -> None:
        self.assertTrue(
            vigilance_can_attack_and_activate_tap(("Flying", "Vigilance"), tapped=False)
        )
        self.assertFalse(
            vigilance_can_attack_and_activate_tap(("Flying",), tapped=False)
        )
        self.assertFalse(
            vigilance_can_attack_and_activate_tap(("Vigilance",), tapped=True)
        )
        self.assertFalse(
            vigilance_can_attack_and_activate_tap(
                ("Vigilance",), tapped=False, summoning_sick=True
            )
        )

    def test_shared_validators_fail_closed(self) -> None:
        with self.assertRaises(P2VigilanceError):
            has_vigilance_keyword("vigilance")  # type: ignore[arg-type]
        with self.assertRaises(P2VigilanceError):
            vigilance_can_attack_and_activate_tap(("Vigilance",), tapped="no")  # type: ignore[arg-type]
        with self.assertRaises(P2VigilanceError):
            is_nonland_card([123])  # type: ignore[list-item]


class AdarkarValkyrieTests(unittest.TestCase):
    def test_delayed_return_happy_path_and_serialization(self) -> None:
        record = create_adarkar_delayed_return(
            controller="p1",
            source_id="valk_1",
            target_object_id="bear_1",
            target_logical_object_id="log_bear_1",
            target_zone="battlefield",
            target_types="Creature — Bear",
            target_is_token=False,
            turn_number=4,
        )
        restored = AdarkarDelayedReturnRecord.from_dict(record.to_dict())
        self.assertEqual(restored, record)

        updated, action = resolve_adarkar_death_event(
            restored,
            event_turn=4,
            died_logical_object_id="log_bear_1",
            to_zone="graveyard",
        )
        self.assertTrue(updated.consumed)
        self.assertIsNotNone(action)
        self.assertEqual(
            action,
            {
                "op": "return_to_battlefield",
                "card_logical_object_id": "log_bear_1",
                "from_zone": "graveyard",
                "controller": "p1",
                "source_id": "valk_1",
            },
        )
        # One-shot: second event does not trigger again.
        again, no_action = resolve_adarkar_death_event(
            updated,
            event_turn=4,
            died_logical_object_id="log_bear_1",
            to_zone="graveyard",
        )
        self.assertIsNone(no_action)
        self.assertEqual(again, updated)

    def test_token_target_legal_but_does_not_return(self) -> None:
        record = create_adarkar_delayed_return(
            controller="p1",
            source_id="valk_1",
            target_object_id="tok_1",
            target_logical_object_id="log_tok_1",
            target_zone="battlefield",
            target_types=("Creature", "Token"),
            target_is_token=True,
            turn_number=5,
        )
        updated, action = resolve_adarkar_death_event(
            record,
            event_turn=5,
            died_logical_object_id="log_tok_1",
            to_zone="graveyard",
        )
        self.assertTrue(updated.consumed)
        self.assertIsNone(action)

    def test_wrong_turn_or_non_death_zone_or_self_target(self) -> None:
        with self.assertRaises(P2VigilanceError):
            create_adarkar_delayed_return(
                controller="p1",
                source_id="valk_1",
                target_object_id="valk_1",
                target_logical_object_id="log_valk_1",
                target_zone="battlefield",
                target_types="Snow Creature — Angel",
                target_is_token=False,
                turn_number=2,
            )
        record = create_adarkar_delayed_return(
            controller="p1",
            source_id="valk_1",
            target_object_id="c2",
            target_logical_object_id="log_c2",
            target_zone="battlefield",
            target_types="Creature — Elf",
            target_is_token=False,
            turn_number=2,
        )
        u_exile, a_exile = resolve_adarkar_death_event(
            record, event_turn=2, died_logical_object_id="log_c2", to_zone="exile"
        )
        self.assertFalse(u_exile.consumed)
        self.assertIsNone(a_exile)

        u_late, a_late = resolve_adarkar_death_event(
            record, event_turn=3, died_logical_object_id="log_c2", to_zone="graveyard"
        )
        self.assertFalse(u_late.consumed)
        self.assertIsNone(a_late)


class AmbassadorKEhleyrParleyTests(unittest.TestCase):
    def test_four_player_parley_counts_nonlands_and_handles_empty_library(self) -> None:
        res = resolve_parley_combat_trigger(
            controller="p1",
            source_id="kehleyr_1",
            active_seats=("p1", "p2", "p3", "p4"),
            top_cards_by_player={
                "p1": {"card_id": "c1", "type_line": "Creature — Human"},
                "p2": {"card_id": "c2", "type_line": "Basic Land — Forest"},
                "p3": {"card_id": "c3", "type_line": "Instant"},
                "p4": None,
            },
        )
        self.assertEqual(res.nonland_count, 2)
        self.assertEqual(res.counters_to_add, 2)
        self.assertEqual([e.drawn for e in res.reveals], [True, True, True, False])
        self.assertEqual(res.to_dict()["nonland_count"], 2)

    def test_source_left_battlefield_still_reveals_and_draws(self) -> None:
        res = resolve_parley_combat_trigger(
            controller="p1",
            source_id="kehleyr_1",
            active_seats=("p1", "p2"),
            top_cards_by_player={
                "p1": {"card_id": "c1", "type_line": "Artifact"},
                "p2": {"card_id": "c2", "type_line": "Enchantment Creature — Nymph"},
            },
            source_on_battlefield=False,
        )
        self.assertEqual(res.nonland_count, 2)
        self.assertEqual(res.counters_to_add, 0)
        self.assertTrue(all(e.drawn for e in res.reveals))


class KimahriRonsoRageTests(unittest.TestCase):
    def test_legal_resolution_with_copy_and_x_zero(self) -> None:
        res = resolve_ronso_rage_trigger(
            controller="p1",
            source_on_battlefield=True,
            target_id="hydra_1",
            target_controller="p2",
            target_on_battlefield=True,
            target_types="Creature — Hydra",
            target_copiable_values={
                "name": "Protean Hydra",
                "mana_cost": "{X}{G}",
                "mana_value": 1,
                "type_line": "Creature — Hydra",
                "colors": ["G"],
                "power": 0,
                "toughness": 0,
                "keywords": ["Trample"],
                "abilities": ["Counters rule"],
                "tapped": True,
                "counters": {"+1/+1": 5},
            },
            choose_to_copy=True,
        )
        self.assertTrue(res.resolved)
        self.assertEqual(res.counters_added, 1)
        self.assertEqual(res.tapped_target_id, "hydra_1")
        self.assertTrue(res.became_copy)
        assert res.copy_characteristics is not None
        self.assertEqual(res.copy_characteristics["name"], "Kimahri, Valiant Guardian")
        self.assertEqual(res.copy_characteristics["x_value"], 0)
        self.assertIn("Vigilance", res.copy_characteristics["keywords"])
        self.assertIn(RONSO_RAGE_ABILITY_TEXT, res.copy_characteristics["abilities"])
        self.assertNotIn("tapped", res.copy_characteristics)
        self.assertNotIn("counters", res.copy_characteristics)

    def test_illegal_target_fizzles_no_counter_no_copy(self) -> None:
        res = resolve_ronso_rage_trigger(
            controller="p1",
            source_on_battlefield=True,
            target_id="opp_gone",
            target_controller="p2",
            target_on_battlefield=False,
            target_types="Creature — Wolf",
            target_copiable_values={"name": "Wolf"},
            choose_to_copy=True,
        )
        self.assertFalse(res.resolved)
        self.assertEqual(res.counters_added, 0)
        self.assertIsNone(res.tapped_target_id)
        self.assertFalse(res.became_copy)
        self.assertIsNone(res.copy_characteristics)

    def test_decline_copy_still_puts_counter_and_taps(self) -> None:
        res = resolve_ronso_rage_trigger(
            controller="p1",
            source_on_battlefield=True,
            target_id="elf_1",
            target_controller="p2",
            target_on_battlefield=True,
            target_types="Creature — Elf",
            target_copiable_values={"name": "Llanowar Elves"},
            choose_to_copy=False,
        )
        self.assertTrue(res.resolved)
        self.assertEqual(res.counters_added, 1)
        self.assertEqual(res.tapped_target_id, "elf_1")
        self.assertFalse(res.became_copy)
        self.assertIsNone(res.copy_characteristics)

    def test_build_copy_preserves_vigilance_without_duplicate(self) -> None:
        chars = build_kimahri_copy_characteristics(
            {"name": "Serra Angel", "keywords": ["Flying", "Vigilance"], "mana_cost": "{3}{W}{W}", "mana_value": 5}
        )
        self.assertEqual(
            [k.casefold() for k in chars["keywords"]].count("vigilance"), 1
        )


class RidersOfGavonyTests(unittest.TestCase):
    def test_valid_and_invalid_creature_type_choices(self) -> None:
        self.assertTrue(is_valid_creature_type("Zombie"))
        self.assertTrue(is_valid_creature_type("Warrior", known_creature_types=("Zombie", "Warrior")))
        self.assertFalse(is_valid_creature_type("Artifact"))
        self.assertFalse(is_valid_creature_type("Creature"))
        self.assertFalse(is_valid_creature_type(""))
        with self.assertRaises(P2VigilanceError):
            RidersOfGavonyProtection(controller="p1", source_id="rog_1", chosen_creature_type="artifact")

    def test_protection_scope_block_damage_target_and_kindred_exclusion(self) -> None:
        riders = RidersOfGavonyProtection(
            controller="p1", source_id="rog_1", chosen_creature_type="Goblin"
        )
        self.assertFalse(
            can_block_with_riders_protection(
                attacker_controller="p1",
                attacker_types="Creature — Human Knight",
                blocker_types="Creature — Goblin",
                riders=riders,
            )
        )
        self.assertTrue(
            prevents_damage_with_riders_protection(
                recipient_controller="p1",
                recipient_types="Creature — Human Soldier",
                damage_source_types="Creature — Goblin Wizard",
                riders=riders,
            )
        )
        self.assertFalse(
            can_target_with_riders_protection(
                target_controller="p1",
                target_types="Creature — Human",
                source_types="Creature — Goblin Shaman",
                riders=riders,
            )
        )
        # Non-creature Kindred Goblin spell is NOT blocked.
        self.assertFalse(
            has_protection_from_source(
                protected_controller="p1",
                protected_types="Creature — Human",
                source_types="Kindred Instant — Goblin",
                riders=riders,
            )
        )
        # Non-Human creature or opponent Human is NOT protected.
        self.assertFalse(
            has_protection_from_source(
                protected_controller="p1",
                protected_types="Creature — Angel",
                source_types="Creature — Goblin",
                riders=riders,
            )
        )
        self.assertFalse(
            has_protection_from_source(
                protected_controller="p2",
                protected_types="Creature — Human",
                source_types="Creature — Goblin",
                riders=riders,
            )
        )


class TarielTests(unittest.TestCase):
    def test_deterministic_random_reanimation_and_empty_graveyard(self) -> None:
        gy = (
            {"card_id": "land_1", "type_line": "Basic Land — Swamp"},
            {"card_id": "cr_1", "type_line": "Creature — Zombie"},
            {"card_id": "cr_2", "type_line": "Creature — Demon"},
            {"card_id": "inst_1", "type_line": "Instant"},
        )
        r1 = resolve_tariel_ability(
            controller="p1",
            target_opponent="p2",
            active_seats=("p1", "p2", "p3"),
            graveyard_cards=gy,
            seed="replay-seed-42",
        )
        r2 = resolve_tariel_ability(
            controller="p1",
            target_opponent="p2",
            active_seats=("p1", "p2", "p3"),
            graveyard_cards=gy,
            seed="replay-seed-42",
        )
        self.assertEqual(r1, r2)
        self.assertEqual(r1.candidate_count, 2)
        self.assertIn(r1.chosen_card_id, ("cr_1", "cr_2"))
        self.assertTrue(r1.put_onto_battlefield)

        empty = resolve_tariel_ability(
            controller="p1",
            target_opponent="p2",
            active_seats=("p1", "p2"),
            graveyard_cards=({"card_id": "sol_ring", "type_line": "Artifact"},),
            seed=1,
        )
        self.assertFalse(empty.put_onto_battlefield)
        self.assertIsNone(empty.chosen_card_id)

    def test_cannot_target_self_or_inactive_seat(self) -> None:
        with self.assertRaises(P2VigilanceError):
            resolve_tariel_ability(
                controller="p1",
                target_opponent="p1",
                active_seats=("p1", "p2"),
                graveyard_cards=(),
            )
        with self.assertRaises(P2VigilanceError):
            resolve_tariel_ability(
                controller="p1",
                target_opponent="p9",
                active_seats=("p1", "p2"),
                graveyard_cards=(),
            )


class YennettTests(unittest.TestCase):
    def test_odd_mana_value_free_cast_and_x_zero(self) -> None:
        self.assertTrue(is_odd_mana_value(1))
        self.assertTrue(is_odd_mana_value(7.0))
        self.assertFalse(is_odd_mana_value(0))
        self.assertFalse(is_odd_mana_value(4))
        with self.assertRaises(P2VigilanceError):
            is_odd_mana_value(True)

        res = resolve_yennett_attack_trigger(
            top_card={
                "card_id": "spell_odd",
                "mana_value": 3,
                "mana_cost": "{X}{2}{B}",
                "type_line": "Sorcery",
            },
            choose_to_cast=True,
        )
        self.assertTrue(res.eligible_for_free_cast)
        self.assertTrue(res.cast_without_paying)
        self.assertFalse(res.drew_card)
        self.assertEqual(res.x_value, 0)
        self.assertFalse(res.allow_alternative_cost)

    def test_even_land_declined_or_empty_library_draws_card(self) -> None:
        even = resolve_yennett_attack_trigger(
            top_card={"card_id": "c_even", "mana_value": 4, "type_line": "Creature — Sphinx"},
            choose_to_cast=True,
        )
        self.assertFalse(even.eligible_for_free_cast)
        self.assertFalse(even.cast_without_paying)
        self.assertTrue(even.drew_card)

        declined = resolve_yennett_attack_trigger(
            top_card={"card_id": "c_odd", "mana_value": 5, "type_line": "Instant"},
            choose_to_cast=False,
        )
        self.assertTrue(declined.eligible_for_free_cast)
        self.assertFalse(declined.cast_without_paying)
        self.assertTrue(declined.drew_card)

        land = resolve_yennett_attack_trigger(
            top_card={"card_id": "c_land", "mana_value": 1, "type_line": "Land"},
            choose_to_cast=True,
        )
        self.assertFalse(land.eligible_for_free_cast)
        self.assertTrue(land.drew_card)

        empty = resolve_yennett_attack_trigger(top_card=None, choose_to_cast=True)
        self.assertFalse(empty.cast_without_paying)
        self.assertTrue(empty.drew_card)


if __name__ == "__main__":
    unittest.main()
