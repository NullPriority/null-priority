"""Tests for the ``p2-b35`` shared-mechanic family."""
from __future__ import annotations

import unittest

from quorune.rules.p2_b35 import (
    FAMILY_CARDS,
    FAMILY_ID,
    IXIDRON_FACE_DOWN_CHARACTERISTICS,
    IntetExileLink,
    P2_B35_SPEC_TABLE,
    apnap_order,
    apply_ixidron_entry,
    can_play_intet_exiled_card,
    is_kaalia_eligible_card,
    ixidron_power_toughness,
    kaalia_attack_trigger_snapshot,
    mark_intet_left_battlefield,
    play_intet_exiled_card,
    project_intet_exiled_card,
    project_ixidron_face_down_permanent,
    resolve_incite_rebellion,
    resolve_intellectual_offering,
    resolve_infernal_offering,
    resolve_intet_trigger,
    resolve_kaalia_trigger,
    resolve_keen_duelist_upkeep,
    state_replay_hash,
)


class P2B35Tests(unittest.TestCase):
    def test_family_metadata(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b35")
        self.assertEqual(len(FAMILY_CARDS), 7)
        self.assertEqual(set(P2_B35_SPEC_TABLE), set(FAMILY_CARDS))
        self.assertEqual(apnap_order(("p1", "p2", "p3"), "p2"), ("p2", "p3", "p1"))

    def test_incite_rebellion_simultaneous_damage_and_draw(self) -> None:
        creatures = [
            {"id": "c1", "controller": "p1", "toughness": 2},
            {"id": "c2", "controller": "p1", "toughness": 3},
            {"id": "c3", "controller": "p2", "toughness": 2},
            {"id": "c4", "controller": "p2", "toughness": 2},
            {"id": "c5", "controller": "p2", "toughness": 5, "indestructible": True},
        ]
        res = resolve_incite_rebellion(
            "incite:1",
            ("p1", "p2", "p3"),
            {"p1": 2, "p2": 3, "p3": 0},
            creatures,
        )
        self.assertTrue(res["simultaneous"])
        self.assertEqual(res["creature_counts"], {"p1": 2, "p2": 3, "p3": 0})
        self.assertEqual(res["updated_life_totals"], {"p1": 0, "p2": 0, "p3": 0})
        self.assertEqual(res["outcome"], "draw")
        # p3 has 0 creatures -> no 0-damage events emitted (CR 120.8)
        self.assertFalse(any(e["target_id"] == "p3" for e in res["damage_events"]))
        self.assertEqual(set(res["lethal_creature_ids"]), {"c1", "c3", "c4"})
        self.assertEqual(state_replay_hash(res), state_replay_hash(res))

    def test_infernal_offering_mandatory_sac_and_sequential_returns(self) -> None:
        creatures = [
            {"id": "c1", "controller": "p1"},
            {"id": "c2", "controller": "p3"},
        ]
        graveyards = {
            "p1": [{"id": "g1", "type_line": "Creature — Zombie"}, {"id": "g2", "type_line": "Instant"}],
            "p2": [],
            "p3": [{"id": "g3", "type_line": "Creature — Demon"}],
        }
        # Different opponents, p2 has no creatures so p2 neither sacrifices nor draws
        res = resolve_infernal_offering(
            "infernal:1",
            "p1",
            ("p1", "p2", "p3"),
            sacrifice_opponent="p2",
            return_opponent="p3",
            battlefield_creatures=creatures,
            graveyards=graveyards,
            sacrifice_choices={"p1": "c1", "p2": None},
            caster_return_choice="g1",
            opponent_return_choice="g3",
        )
        self.assertEqual(res["targets"], [])
        self.assertFalse(res["same_opponent"])
        self.assertEqual(res["draws"], {"p1": 2, "p2": 0})
        self.assertEqual(res["returns"][0], {"order": 1, "seat": "p1", "returned_card_id": "g1", "is_targeted": False})
        self.assertEqual(res["returns"][1], {"order": 2, "seat": "p3", "returned_card_id": "g3", "is_targeted": False})

        # Failing to sacrifice when controlling a creature raises ValueError
        with self.assertRaises(ValueError):
            resolve_infernal_offering(
                "infernal:2",
                "p1",
                ("p1", "p2", "p3"),
                sacrifice_opponent="p3",
                return_opponent="p3",
                battlefield_creatures=creatures,
                graveyards=graveyards,
                sacrifice_choices={"p1": None, "p3": "c2"},
            )

    def test_intellectual_offering_same_or_different_opponents(self) -> None:
        perms = [
            {"id": "l1", "controller": "p1", "type_line": "Land — Island", "tapped": True},
            {"id": "a1", "controller": "p1", "type_line": "Artifact", "tapped": True},
            {"id": "c1", "controller": "p1", "type_line": "Creature — Wizard", "tapped": False},
            {"id": "a2", "controller": "p2", "type_line": "Artifact", "tapped": True},
            {"id": "a3", "controller": "p3", "type_line": "Artifact", "tapped": True},
            {"id": "lc1", "controller": "p3", "type_line": "Land Creature — Dryad", "tapped": True},
        ]
        res = resolve_intellectual_offering(
            "intel:1",
            "p1",
            ("p1", "p2", "p3"),
            draw_opponent="p2",
            untap_opponent="p3",
            battlefield_permanents=perms,
        )
        self.assertEqual(res["targets"], [])
        self.assertFalse(res["same_opponent"])
        self.assertEqual(res["draws"], {"p1": 3, "p2": 3})
        self.assertEqual(res["untapped_ids"], ["a1", "a3"])
        self.assertEqual(res["skipped_land_ids"], ["l1", "lc1"])
        self.assertIn("c1", res["eligible_nonland_ids"])

    def test_intet_privacy_leave_flicker_and_play_once(self) -> None:
        # Does not trigger on non-combat damage or planeswalker
        no_trig = resolve_intet_trigger(
            "intet:1",
            "inst-1",
            "p1",
            is_combat_damage=False,
            damaged_target_kind="player",
            paid_mana=True,
            library_top_card={"id": "x1", "name": "Time Stretch", "type_line": "Sorcery"},
        )
        self.assertFalse(no_trig["triggered"])

        trig = resolve_intet_trigger(
            "intet:1",
            "inst-1",
            "p1",
            is_combat_damage=True,
            damaged_target_kind="player",
            paid_mana=True,
            library_top_card={"id": "x1", "name": "Time Stretch", "type_line": "Sorcery"},
        )
        self.assertTrue(trig["triggered"])
        link = trig["exiled"]
        self.assertIsInstance(link, IntetExileLink)
        self.assertEqual(IntetExileLink.from_dict(link.to_dict()), link)

        # Privacy: controller sees card name, opponent does not
        self.assertEqual(project_intet_exiled_card(link, "p1")["card_name"], "Time Stretch")
        self.assertIsNone(project_intet_exiled_card(link, "p2")["card_name"])

        # Flickered Intet (new instance id) cannot play card exiled by old instance
        self.assertFalse(
            can_play_intet_exiled_card(link, intet_on_battlefield=True, current_intet_instance_id="inst-2")
        )

        # After Intet leaves, controller may still look, but cannot play
        left = mark_intet_left_battlefield(link)
        self.assertTrue(project_intet_exiled_card(left, "p1")["can_look"])
        self.assertEqual(project_intet_exiled_card(left, "p1")["card_name"], "Time Stretch")
        self.assertFalse(
            can_play_intet_exiled_card(left, intet_on_battlefield=True, current_intet_instance_id="inst-1")
        )

        # Play once while original Intet is still on battlefield
        played = play_intet_exiled_card(link, intet_on_battlefield=True, current_intet_instance_id="inst-1")
        self.assertEqual(played["destination"], "stack")
        self.assertTrue(played["without_paying_mana_cost"])
        after_play = played["updated_link"]
        self.assertFalse(
            can_play_intet_exiled_card(after_play, intet_on_battlefield=True, current_intet_instance_id="inst-1")
        )

    def test_ixidron_entry_tokens_same_time_and_privacy(self) -> None:
        perms = [
            {"id": "ix", "name": "Ixidron", "controller": "p1", "type_line": "Creature — Illusion"},
            {"id": "c1", "name": "Soul Warden", "controller": "p2", "type_line": "Creature — Human Cleric"},
            {"id": "t1", "name": "Soldier", "controller": "p2", "type_line": "Creature — Soldier", "is_token": True},
            {"id": "fd1", "name": "Morph", "controller": "p1", "type_line": "Creature", "face_down": True},
            {"id": "st1", "name": "Clone", "controller": "p1", "type_line": "Creature — Shapeshifter"},
            {"id": "a1", "name": "Sol Ring", "controller": "p1", "type_line": "Artifact"},
        ]
        res = apply_ixidron_entry("ix", perms, entering_same_time_ids=("st1",))
        self.assertEqual(res["turned_face_down_ids"], ["c1"])
        self.assertEqual(res["unchanged_face_down_ids"], ["fd1"])
        self.assertEqual(res["skipped_token_ids"], ["t1"])
        self.assertEqual(res["skipped_same_time_ids"], ["st1"])
        self.assertEqual(res["etb_suppressed_for_turned_ids"], ["c1"])
        # 2 face-down creatures: c1 and fd1
        self.assertEqual((res["ixidron_power"], res["ixidron_toughness"]), (2, 2))
        self.assertEqual(ixidron_power_toughness(res["updated_permanents"]), (2, 2))

        turned_c1 = next(p for p in res["updated_permanents"] if p["id"] == "c1")
        self.assertEqual(turned_c1["face_down_characteristics"], IXIDRON_FACE_DOWN_CHARACTERISTICS)
        self.assertEqual(project_ixidron_face_down_permanent(turned_c1, "p2")["name"], "Soul Warden")
        opp_view = project_ixidron_face_down_permanent(turned_c1, "p1")
        self.assertEqual(opp_view["name"], "")
        self.assertTrue(opp_view["diff_label"])

    def test_kaalia_of_the_vast_rules(self) -> None:
        # Does not trigger on planeswalker or battle
        self.assertIsNone(
            kaalia_attack_trigger_snapshot("k1", "p1", defender_kind="planeswalker", defender_id="pw1")
        )
        self.assertIsNone(
            kaalia_attack_trigger_snapshot("k1", "p1", defender_kind="battle", defender_id="b1")
        )

        snap = kaalia_attack_trigger_snapshot("k1", "p1", defender_kind="player", defender_id="p2")
        self.assertIsNotNone(snap)
        hand = [
            {"id": "d1", "name": "Demon", "type_line": "Creature — Demon", "has_defender": True},
            {"id": "h1", "name": "Human", "type_line": "Creature — Human"},
        ]
        self.assertTrue(is_kaalia_eligible_card(hand[0]))
        self.assertFalse(is_kaalia_eligible_card(hand[1]))

        res = resolve_kaalia_trigger(snap, hand, chosen_card_id="d1", active_seats=("p1", "p2", "p3"))
        self.assertTrue(res["put_onto_battlefield"])
        self.assertTrue(res["tapped"])
        self.assertTrue(res["is_attacking"])
        self.assertEqual(res["attacking_player"], "p2")
        self.assertFalse(res["declared_as_attacker"])
        self.assertFalse(res["triggers_attack_declared"])
        self.assertTrue(res["ignored_cant_attack_restrictions"])

        # Defended opponent left the game -> enters tapped, NOT attacking
        gone = resolve_kaalia_trigger(snap, hand, chosen_card_id="d1", active_seats=("p1", "p3"))
        self.assertTrue(gone["put_onto_battlefield"])
        self.assertTrue(gone["tapped"])
        self.assertFalse(gone["is_attacking"])
        self.assertIsNone(gone["attacking_player"])

    def test_keen_duelist_upkeep_and_empty_library(self) -> None:
        res = resolve_keen_duelist_upkeep(
            "kd:1",
            "p1",
            "p2",
            ("p1", "p2"),
            life_totals={"p1": 40, "p2": 40},
            libraries={
                "p1": [{"id": "a1", "name": "Big Spell", "mana_value": 7}],
                "p2": [],
            },
        )
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["life_lost"], {"p1": 0, "p2": 7})
        self.assertEqual(res["updated_life_totals"], {"p1": 40, "p2": 33})
        self.assertEqual(res["to_hand"], {"p1": "a1", "p2": None})
        self.assertTrue(res["simultaneous_life_loss"])
        self.assertTrue(res["revealed"]["p1"]["public"])

        fizzle = resolve_keen_duelist_upkeep(
            "kd:2",
            "p1",
            "p2",
            ("p1", "p2"),
            life_totals={"p1": 40, "p2": 40},
            libraries={},
            target_is_legal=False,
        )
        self.assertTrue(fizzle["fizzled"])


if __name__ == "__main__":
    unittest.main()
