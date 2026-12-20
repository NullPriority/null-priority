"""Tests for the ``p2-b30-tokens-go-wide`` shared-mechanic family."""
from __future__ import annotations

import unittest

from quorune.rules.p2_b30_tokens_go_wide import (
    DECREE_ANGEL_TOKEN_DEFINITION,
    DECREE_SOLDIER_TOKEN_DEFINITION,
    DRUIDIC_SATCHEL_SAPROLING_TOKEN_DEFINITION,
    FAMILY_CARDS,
    FAMILY_ID,
    cycle_decree_of_justice,
    decree_of_justice_cast_cost,
    eligible_folk_hero_commanders,
    gahiji_trigger_applies,
    is_legal_druid_of_purification_choice,
    resolve_blinkmoth_urn_trigger,
    resolve_decree_of_justice_cast,
    resolve_decree_of_justice_cycling_trigger,
    resolve_druid_of_purification,
    resolve_druidic_satchel,
    resolve_gahiji_attack_triggers,
    shares_creature_type,
    should_trigger_blinkmoth_urn,
    state_replay_hash,
    trigger_folk_hero_on_cast,
)


class P2B30TokensGoWideTests(unittest.TestCase):
    def test_p2_b30_tokens_go_wide_family_metadata(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b30-tokens-go-wide")
        self.assertEqual(len(FAMILY_CARDS), 6)
        self.assertEqual(
            FAMILY_CARDS,
            (
                "Decree of Justice",
                "Blinkmoth Urn",
                "Folk Hero",
                "Gahiji, Honored One",
                "Druid of Purification",
                "Druidic Satchel",
            ),
        )

    def test_decree_of_justice_cast_and_double_x_cost(self) -> None:
        cost = decree_of_justice_cast_cost(3)
        self.assertEqual(cost, {"x": 3, "generic": 8, "W": 2, "total_mana_value": 10})
        self.assertEqual(decree_of_justice_cast_cost(0)["generic"], 2)

        res = resolve_decree_of_justice_cast("doj-1", "p1", 3)
        self.assertEqual(res["quantity"], 3)
        self.assertEqual(res["token"]["name"], DECREE_ANGEL_TOKEN_DEFINITION["name"])
        self.assertEqual(len(res["tokens"]), 3)
        for tok in res["tokens"]:
            self.assertEqual(tok["power"], "4")
            self.assertEqual(tok["toughness"], "4")
            self.assertEqual(tok["colors"], ("W",))
            self.assertEqual(tok["keywords"], ("flying",))
            self.assertTrue(tok["is_token"])

        with self.assertRaises(ValueError):
            decree_of_justice_cast_cost(-1)

    def test_decree_of_justice_cycling_stack_and_optional_trigger(self) -> None:
        cycled = cycle_decree_of_justice("doj-2", "p1")
        self.assertEqual(
            cycled["resolution_order"],
            ("doj-2:cycling_trigger", "doj-2:cycling_draw"),
        )
        self.assertTrue(cycled["draw_independent_of_trigger"])

        declined = resolve_decree_of_justice_cycling_trigger("doj-2", "p1", pay_x=None)
        self.assertFalse(declined["paid"])
        self.assertEqual(declined["quantity"], 0)
        self.assertEqual(declined["tokens"], ())

        paid = resolve_decree_of_justice_cycling_trigger(
            "doj-2", "p1", pay_x=4, available_generic_mana=5
        )
        self.assertTrue(paid["paid"])
        self.assertEqual(paid["mana_paid"], 4)
        self.assertEqual(paid["quantity"], 4)
        self.assertEqual(paid["token"]["name"], DECREE_SOLDIER_TOKEN_DEFINITION["name"])
        self.assertEqual(paid["tokens"][0]["power"], "1")
        self.assertEqual(paid["tokens"][0]["toughness"], "1")
        self.assertEqual(paid["tokens"][0]["keywords"], ())

        with self.assertRaises(ValueError):
            resolve_decree_of_justice_cycling_trigger(
                "doj-2", "p1", pay_x=4, available_generic_mana=3
            )

    def test_blinkmoth_urn_first_main_and_intervening_if(self) -> None:
        self.assertTrue(
            should_trigger_blinkmoth_urn("precombat_main", is_first_main_phase=True, is_untapped=True)
        )
        self.assertFalse(
            should_trigger_blinkmoth_urn("postcombat_main", is_first_main_phase=False, is_untapped=True)
        )
        self.assertFalse(
            should_trigger_blinkmoth_urn("precombat_main", is_first_main_phase=False, is_untapped=True)
        )
        self.assertFalse(
            should_trigger_blinkmoth_urn("precombat_main", is_first_main_phase=True, is_untapped=False)
        )

        board = [
            {"id": "urn", "controller": "p1", "is_artifact": True, "zone": "battlefield"},
            {"id": "sol", "controller": "p1", "is_artifact": True, "zone": "battlefield"},
            {"id": "tr1", "controller": "p2", "is_artifact": True, "zone": "battlefield"},
            {"id": "gy1", "controller": "p1", "is_artifact": True, "zone": "graveyard"},
            {"id": "cr1", "controller": "p1", "is_artifact": False, "zone": "battlefield"},
        ]
        res = resolve_blinkmoth_urn_trigger("urn", "p1", board, urn_is_untapped=True)
        self.assertEqual(res["colorless_mana"], 2)
        self.assertFalse(res["fizzled_intervening_if"])

        res_p2 = resolve_blinkmoth_urn_trigger("urn", "p2", board, urn_is_untapped=True)
        self.assertEqual(res_p2["colorless_mana"], 1)

        fizzled = resolve_blinkmoth_urn_trigger("urn", "p1", board, urn_is_untapped=False)
        self.assertEqual(fizzled["colorless_mana"], 0)
        self.assertTrue(fizzled["fizzled_intervening_if"])

    def test_folk_hero_multiple_commanders_and_once_per_turn(self) -> None:
        self.assertTrue(shares_creature_type(["Human", "Artifact"], ["Human", "Soldier"]))
        self.assertFalse(shares_creature_type(["Artifact", "Equipment"], ["Artifact", "Soldier"]))

        board = [
            {"object_id": "cmd1", "owner": "p1", "controller": "p1", "is_commander": True, "is_creature": True, "subtypes": ("Human", "Warrior")},
            {"object_id": "cmd2", "owner": "p1", "controller": "p1", "is_commander": True, "is_creature": True, "subtypes": ("Elf", "Druid")},
            {"object_id": "bg", "owner": "p1", "controller": "p1", "is_commander": True, "is_creature": False, "subtypes": ("Background",)},
            {"object_id": "opp_cmd", "owner": "p2", "controller": "p1", "is_commander": True, "is_creature": True, "subtypes": ("Human",)},
        ]
        self.assertEqual([c["object_id"] for c in eligible_folk_hero_commanders(board, "p1")], ["cmd1", "cmd2"])

        first = trigger_folk_hero_on_cast(
            folk_hero_controller="p1",
            caster_seat="p1",
            spell_subtypes=("Human", "Elf"),
            permanents=board,
        )
        self.assertEqual(first["triggered_commanders"], ("cmd1", "cmd2"))
        self.assertEqual(first["draw_count"], 2)

        second = trigger_folk_hero_on_cast(
            folk_hero_controller="p1",
            caster_seat="p1",
            spell_subtypes=("Human",),
            permanents=board,
            triggered_source_ids_this_turn=first["updated_triggered_ids"],
        )
        self.assertEqual(second["triggered_commanders"], ())
        self.assertEqual(second["draw_count"], 0)

        # Opponent casting does not trigger p1's commanders.
        opp_cast = trigger_folk_hero_on_cast(
            folk_hero_controller="p1",
            caster_seat="p2",
            spell_subtypes=("Human",),
            permanents=board,
        )
        self.assertEqual(opp_cast["draw_count"], 0)

    def test_gahiji_honored_one_attack_triggers(self) -> None:
        self.assertTrue(gahiji_trigger_applies("p1", defender_seat="p2"))
        self.assertTrue(gahiji_trigger_applies("p1", defender_planeswalker_controller="p3"))
        self.assertFalse(gahiji_trigger_applies("p1", defender_seat="p1"))
        self.assertFalse(gahiji_trigger_applies("p1", defender_planeswalker_controller="p1"))
        self.assertFalse(gahiji_trigger_applies("p1"))

        attacks = [
            {"attacker_id": "a1", "defender_seat": "p2"},
            {"attacker_id": "a2", "defender_planeswalker_controller": "p3"},
            {"attacker_id": "a3", "defender_seat": "p1"},
            {"attacker_id": "a4", "defender_planeswalker_controller": "p1"},
        ]
        res = resolve_gahiji_attack_triggers("gahiji-1", "p1", attacks)
        self.assertEqual(len(res["triggers"]), 2)
        self.assertEqual(res["power_buffs"], {"a1": (2, 0), "a2": (2, 0)})

    def test_druid_of_purification_apnap_non_target_simultaneous(self) -> None:
        board = [
            {"object_id": "own_art", "controller": "p1", "is_artifact": True, "is_enchantment": False},
            {"object_id": "p2_ench", "controller": "p2", "is_artifact": False, "is_enchantment": True, "has_hexproof": True},
            {"object_id": "p3_art", "controller": "p3", "is_artifact": True, "is_enchantment": False},
            {"object_id": "p2_cr", "controller": "p2", "is_artifact": False, "is_enchantment": False},
        ]
        self.assertFalse(is_legal_druid_of_purification_choice(board[0], "p1"))
        self.assertTrue(is_legal_druid_of_purification_choice(board[1], "p1"))
        self.assertFalse(is_legal_druid_of_purification_choice(board[3], "p1"))

        res = resolve_druid_of_purification(
            "dop-1",
            "p1",
            ("p3", "p1", "p2"),
            board,
            {"p1": "p2_ench", "p2": "p3_art", "p3": "p2_ench"},
        )
        self.assertEqual(res["choice_order"], ("p1", "p2", "p3"))
        self.assertEqual(res["unique_destroy_ids"], ("p2_ench", "p3_art"))
        self.assertTrue(res["destroy_simultaneously"])
        self.assertEqual(res["skipped_seats"], ())

        with_skip = resolve_druid_of_purification(
            "dop-2",
            "p1",
            ("p1", "p2", "p3"),
            board,
            {"p1": None, "p2": "p3_art", "p3": None},
        )
        self.assertEqual(with_skip["skipped_seats"], ("p1", "p3"))
        self.assertEqual(with_skip["unique_destroy_ids"], ("p3_art",))

        with self.assertRaises(ValueError):
            resolve_druid_of_purification(
                "dop-3", "p1", ("p1", "p2"), board, {"p1": "own_art", "p2": None}
            )

    def test_druidic_satchel_all_outcomes_and_dryad_arbor(self) -> None:
        empty = resolve_druidic_satchel("ds-0", "p1", ())
        self.assertTrue(empty["empty_library"])
        self.assertEqual(empty["tokens_created"], ())
        self.assertIsNone(empty["put_onto_battlefield"])
        self.assertEqual(empty["life_gained"], 0)

        # Creature only -> Saproling token, card stays on top
        creature_lib = ({"id": "c1", "is_creature": True, "is_land": False}, {"id": "c2"})
        c_res = resolve_druidic_satchel("ds-1", "p1", creature_lib)
        self.assertEqual(len(c_res["tokens_created"]), 1)
        self.assertEqual(c_res["tokens_created"][0]["name"], DRUIDIC_SATCHEL_SAPROLING_TOKEN_DEFINITION["name"])
        self.assertIsNone(c_res["put_onto_battlefield"])
        self.assertEqual(c_res["life_gained"], 0)
        self.assertEqual(c_res["remaining_library"], creature_lib)

        # Land only -> onto battlefield, removed from library
        land_lib = ({"id": "l1", "is_creature": False, "is_land": True}, {"id": "c2"})
        l_res = resolve_druidic_satchel("ds-2", "p1", land_lib)
        self.assertEqual(l_res["tokens_created"], ())
        self.assertEqual(l_res["put_onto_battlefield"], land_lib[0])
        self.assertEqual(l_res["life_gained"], 0)
        self.assertEqual(l_res["remaining_library"], ({"id": "c2"},))

        # Noncreature, nonland -> +2 life, card stays on top
        spell_lib = ({"id": "s1", "is_creature": False, "is_land": False}, {"id": "c2"})
        s_res = resolve_druidic_satchel("ds-3", "p1", spell_lib)
        self.assertEqual(s_res["tokens_created"], ())
        self.assertIsNone(s_res["put_onto_battlefield"])
        self.assertEqual(s_res["life_gained"], 2)
        self.assertEqual(s_res["remaining_library"], spell_lib)

        # Creature land (Dryad Arbor) -> BOTH Saproling token AND battlefield, 0 life
        arbor_lib = ({"id": "da", "is_creature": True, "is_land": True}, {"id": "c2"})
        a_res = resolve_druidic_satchel("ds-4", "p1", arbor_lib)
        self.assertEqual(len(a_res["tokens_created"]), 1)
        self.assertEqual(a_res["put_onto_battlefield"], arbor_lib[0])
        self.assertEqual(a_res["life_gained"], 0)
        self.assertEqual(a_res["remaining_library"], ({"id": "c2"},))

        # Replay hash determinism
        self.assertEqual(state_replay_hash(a_res), state_replay_hash(resolve_druidic_satchel("ds-4", "p1", arbor_lib)))


if __name__ == "__main__":
    unittest.main()
