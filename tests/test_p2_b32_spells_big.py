"""Tests for the ``p2-b32-spells-big`` instant/sorcery family."""
from __future__ import annotations

import random
import unittest

from quorune.rules.p2_b32_spells_big import (
    CLAN_DEFIANCE_MODES,
    CLOUDS_LIMIT_BREAK_MANA_VALUE,
    CLOUDS_LIMIT_BREAK_MODES,
    DIVINE_RECKONING_FLASHBACK_COST,
    DIVINE_RECKONING_MANA_VALUE,
    EXISTING_OWNERS,
    FAMILY_CARDS,
    FAMILY_ID,
    can_cast_heaven_earth_face,
    clouds_limit_break_total_cost,
    divine_reckoning_cast_info,
    heaven_earth_characteristics,
    resolve_clan_defiance,
    resolve_cleansing_beam,
    resolve_clouds_limit_break,
    resolve_collective_voyage,
    resolve_commanders_insight,
    resolve_divine_reckoning,
    resolve_heaven_earth,
)


class P2B32SpellsBigTests(unittest.TestCase):
    def test_p2_b32_spells_big_family_metadata_and_reused_owners(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b32-spells-big")
        self.assertEqual(len(FAMILY_CARDS), 7)
        self.assertIn("shares_color", EXISTING_OWNERS)
        self.assertIn("tiered_702_183a", EXISTING_OWNERS)
        self.assertIn("flashback_702_34a", EXISTING_OWNERS)
        self.assertIn("aftermath_702_127a", EXISTING_OWNERS)

    def test_clan_defiance_modes_shared_x_and_partial_fizzle(self) -> None:
        candidates = {
            "flyer": {"is_creature": True, "has_flying": True},
            "ground": {"is_creature": True, "has_flying": False},
            "p2": {"is_player": True},
            "pw": {"is_planeswalker": True},
        }
        # All three modes share X = 4.
        res = resolve_clan_defiance(
            "cd-1",
            x_value=4,
            chosen_modes=CLAN_DEFIANCE_MODES,
            targets_by_mode={
                "creature_with_flying": "flyer",
                "creature_without_flying": "ground",
                "player_or_planeswalker": "p2",
            },
            candidates=candidates,
        )
        self.assertEqual(res["status"], "resolved")
        self.assertEqual(res["damage_dealt"], {"flyer": 4, "ground": 4, "p2": 4})

        # Partial fizzle keeps damage on legal targets.
        partial = resolve_clan_defiance(
            "cd-2",
            x_value=3,
            chosen_modes=("creature_with_flying", "player_or_planeswalker"),
            targets_by_mode={
                "creature_with_flying": "flyer",
                "player_or_planeswalker": "pw",
            },
            candidates=candidates,
            legal_target_ids=("pw",),
        )
        self.assertEqual(partial["status"], "resolved")
        self.assertEqual(partial["illegal_modes"], ("creature_with_flying",))
        self.assertEqual(partial["damage_dealt"], {"pw": 3})

        # All targets illegal -> fizzles.
        fizzled = resolve_clan_defiance(
            "cd-3",
            x_value=5,
            chosen_modes=("creature_with_flying",),
            targets_by_mode={"creature_with_flying": "flyer"},
            candidates=candidates,
            legal_target_ids=(),
        )
        self.assertEqual(fizzled["status"], "fizzled")
        self.assertEqual(fizzled["damage_dealt"], {})

        # Reject duplicate modes and empty mode list.
        with self.assertRaises(ValueError):
            resolve_clan_defiance("cd-bad", x_value=1, chosen_modes=(), targets_by_mode={}, candidates=candidates)
        with self.assertRaises(ValueError):
            resolve_clan_defiance(
                "cd-bad2",
                x_value=1,
                chosen_modes=("creature_with_flying", "creature_with_flying"),
                targets_by_mode={"creature_with_flying": "flyer"},
                candidates=candidates,
            )

    def test_cleansing_beam_radiance_and_colorless_ruling(self) -> None:
        creatures = {
            "gw": {"colors": ("G", "W"), "controller": "p1"},
            "g": {"colors": ("G",), "controller": "p2"},
            "rw": {"colors": ("R", "W"), "controller": "p1"},
            "u": {"colors": ("U",), "controller": "p2"},
            "cl1": {"colors": (), "controller": "p1"},
            "cl2": {"colors": (), "controller": "p2"},
        }
        # Targets green-white: hits gw, g, and rw (including own creatures).
        res = resolve_cleansing_beam("cb-1", "gw", creatures)
        self.assertEqual(res["status"], "resolved")
        self.assertEqual(res["damage_dealt"], {"gw": 2, "g": 2, "rw": 2})

        # Colorless shares a color with nothing, not even other colorless creatures.
        cl_res = resolve_cleansing_beam("cb-2", "cl1", creatures)
        self.assertEqual(cl_res["damage_dealt"], {"cl1": 2})

        # Illegal target fizzles entire spell — no other creature takes damage.
        fizz = resolve_cleansing_beam("cb-3", "gw", creatures, legal_target_ids=("g",))
        self.assertEqual(fizz["status"], "fizzled_target_illegal")
        self.assertEqual(fizz["damage_dealt"], {})

    def test_clouds_limit_break_tiered_costs_and_modes(self) -> None:
        self.assertEqual(set(CLOUDS_LIMIT_BREAK_MODES), {"cross_slash", "blade_beam", "omnislash"})
        # Mana value is always 2 regardless of mode or free-cast.
        for mode in CLOUDS_LIMIT_BREAK_MODES:
            info = clouds_limit_break_total_cost(mode)
            self.assertEqual(info["mana_value"], CLOUDS_LIMIT_BREAK_MANA_VALUE)
        free_omni = clouds_limit_break_total_cost("omnislash", without_paying_mana_cost=True)
        self.assertEqual((free_omni["total_generic"], free_omni["total_white"]), (3, 1))
        self.assertEqual(free_omni["mana_value"], 2)

        board = {
            "a": {"tapped": True, "controller": "p2"},
            "b": {"tapped": True, "controller": "p2"},
            "c": {"tapped": True, "controller": "p3", "indestructible": True},
            "d": {"tapped": False, "controller": "p2"},
        }
        cs = resolve_clouds_limit_break("clb-1", mode="cross_slash", creatures=board, targets=("a",))
        self.assertEqual(cs["destroyed_ids"], ("a",))

        bb = resolve_clouds_limit_break("clb-2", mode="blade_beam", creatures=board, targets=("a", "c"))
        self.assertEqual(bb["destroyed_ids"], ("a",))
        self.assertEqual(bb["indestructible_survived_ids"], ("c",))

        # Blade Beam rejects two creatures with the same controller.
        with self.assertRaises(ValueError):
            resolve_clouds_limit_break("clb-bad", mode="blade_beam", creatures=board, targets=("a", "b"))

        # Blade Beam allows 0 targets.
        bb0 = resolve_clouds_limit_break("clb-0", mode="blade_beam", creatures=board, targets=())
        self.assertEqual((bb0["status"], bb0["destroyed_ids"]), ("resolved", ()))

        # Omnislash destroys all tapped creatures regardless of controller.
        omni = resolve_clouds_limit_break("clb-3", mode="omnislash", creatures=board)
        self.assertEqual(omni["destroyed_ids"], ("a", "b"))
        self.assertEqual(omni["indestructible_survived_ids"], ("c",))

    def test_collective_voyage_join_forces_and_mandatory_shuffle(self) -> None:
        libs = {
            "p1": [{"id": "f1", "is_basic_land": True}, {"id": "s1", "is_basic_land": False}, {"id": "f2", "is_basic_land": True}],
            "p2": [{"id": "p2a", "is_basic_land": True}, {"id": "p2b", "is_basic_land": True}],
            "p3": [{"id": "p3s", "is_basic_land": False}],
        }
        res = resolve_collective_voyage(
            "cv-1",
            ("p1", "p2", "p3"),
            "p2",
            {"p2": 1, "p3": 0, "p1": 1},
            libs,
            {"p1": ("f1", "f2"), "p2": (), "p3": ()},
            rng=random.Random(42),
        )
        self.assertEqual(res["payment_order"], ("p2", "p3", "p1"))
        self.assertEqual(res["total_x"], 2)
        self.assertEqual(res["shuffled_seats"], ("p2", "p3", "p1"))
        self.assertEqual([c["id"] for c in res["entered_tapped"]["p1"]], ["f1", "f2"])
        self.assertTrue(all(c["tapped"] for c in res["entered_tapped"]["p1"]))

        # Non-basic selection or exceeding X raises.
        with self.assertRaises(ValueError):
            resolve_collective_voyage(
                "cv-bad1", ("p1",), "p1", {"p1": 1}, libs, {"p1": ("s1",)}
            )
        with self.assertRaises(ValueError):
            resolve_collective_voyage(
                "cv-bad2", ("p1",), "p1", {"p1": 1}, libs, {"p1": ("f1", "f2")}
            )

    def test_commanders_insight_uses_target_players_cast_count(self) -> None:
        libs = {"p2": [{"id": f"c{i}"} for i in range(6)]}
        res = resolve_commanders_insight(
            "ci-1",
            "p2",
            x_value=2,
            commander_casts_by_player={"p1": 5, "p2": 3},
            libraries=libs,
        )
        self.assertEqual(res["status"], "resolved")
        self.assertEqual(res["draw_requested"], 5)
        self.assertEqual(len(res["cards_drawn"]), 5)
        self.assertFalse(res["drew_from_empty_library"])

        empty = resolve_commanders_insight(
            "ci-2",
            "p2",
            x_value=5,
            commander_casts_by_player={"p2": 2},
            libraries=libs,
        )
        self.assertTrue(empty["drew_from_empty_library"])
        self.assertEqual(len(empty["cards_drawn"]), 6)

    def test_divine_reckoning_apnap_and_flashback(self) -> None:
        fb = divine_reckoning_cast_info(from_zone="graveyard", via_flashback=True, leaves_stack_to="graveyard")
        self.assertEqual(fb["mana_value"], DIVINE_RECKONING_MANA_VALUE)
        self.assertEqual(fb["cost_paid"], DIVINE_RECKONING_FLASHBACK_COST)
        self.assertEqual(fb["destination_on_leave_stack"], "exile")

        board = {
            "a1": {"controller": "p1"},
            "a2": {"controller": "p1", "indestructible": True},
            "b1": {"controller": "p2"},
            "b2": {"controller": "p2"},
        }
        res = resolve_divine_reckoning(
            "dr-1",
            ("p1", "p2", "p3"),
            "p2",
            board,
            {"p2": "b1", "p3": None, "p1": "a1"},
        )
        self.assertEqual(res["choice_order"], ("p2", "p3", "p1"))
        self.assertEqual(res["choice_transcript"], (("p2", "b1"), ("p3", None), ("p1", "a1")))
        self.assertEqual(set(res["kept_ids"]), {"a1", "b1"})
        self.assertEqual(res["destroyed_ids"], ("b2",))
        self.assertEqual(res["indestructible_survived_ids"], ("a2",))

    def test_heaven_earth_aftermath_characteristics_and_damage(self) -> None:
        gy = heaven_earth_characteristics(zone="graveyard")
        self.assertEqual(gy["colors"], ("G", "R"))
        self.assertEqual(gy["card_types"], ("Instant", "Sorcery"))
        self.assertEqual(gy["mana_value"], 3)

        h_stack = heaven_earth_characteristics(zone="stack", active_face="Heaven", x_value=4)
        self.assertEqual((h_stack["colors"], h_stack["card_types"], h_stack["mana_value"]), (("G",), ("Instant",), 5))
        e_stack = heaven_earth_characteristics(zone="stack", active_face="Earth", x_value=2)
        self.assertEqual((e_stack["colors"], e_stack["card_types"], e_stack["mana_value"]), (("R",), ("Sorcery",), 4))

        self.assertEqual(can_cast_heaven_earth_face("Earth", from_zone="hand"), (False, "aftermath_only_from_graveyard"))
        self.assertEqual(can_cast_heaven_earth_face("Earth", from_zone="graveyard"), (True, None))
        self.assertEqual(can_cast_heaven_earth_face("Heaven", from_zone="hand"), (True, None))

        board = {
            "bird": {"has_flying": True},
            "bear": {"has_flying": False},
        }
        h = resolve_heaven_earth("he-1", face="Heaven", x_value=3, creatures=board, from_zone="hand")
        self.assertEqual(h["damage_dealt"], {"bird": 3})
        self.assertEqual(h["destination_on_leave_stack"], "graveyard")

        e = resolve_heaven_earth("he-2", face="Earth", x_value=5, creatures=board, from_zone="graveyard")
        self.assertEqual(e["damage_dealt"], {"bear": 5})
        self.assertEqual(e["destination_on_leave_stack"], "exile")


if __name__ == "__main__":
    unittest.main()
