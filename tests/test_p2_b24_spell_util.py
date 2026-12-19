"""Tests for the ``p2-b24-spell-util`` shared-mechanic family."""
from __future__ import annotations

import random
import unittest

from quorune.rules.p2_b24_spell_util import (
    BENEVOLENT_OFFERING_TOKEN_DEFINITION,
    FAMILY_CARDS,
    FAMILY_ID,
    FRESH_MEAT_TOKEN_DEFINITION,
    aetherspouts_public_view,
    apnap_order,
    can_cast_illusionists_gambit,
    can_gambit_creature_attack,
    cast_from_apex_window,
    fresh_meat_beast_count,
    gambit_attack_required,
    is_legal_unexpectedly_absent_target,
    is_spell_mastery_active,
    madness_discard_to_exile,
    resolve_aetherspouts,
    resolve_animists_awakening,
    resolve_apex_of_power,
    resolve_avacyns_judgment,
    resolve_bathe_in_light,
    resolve_benevolent_offering,
    resolve_fresh_meat,
    resolve_illusionists_gambit,
    resolve_unexpectedly_absent,
    shares_color,
    state_replay_hash,
    validate_damage_division,
)


class P2B24SpellUtilTests(unittest.TestCase):
    def test_p2_b24_spell_util_family_metadata_and_apnap(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b24-spell-util")
        self.assertEqual(len(FAMILY_CARDS), 9)
        self.assertEqual(apnap_order(("p1", "p2", "p3", "p4"), "p3"), ("p3", "p4", "p1", "p2"))
        with self.assertRaises(ValueError):
            apnap_order((), "p1")
        with self.assertRaises(ValueError):
            apnap_order(("p1", "p2"), "p9")

    def test_fresh_meat_counts_owned_creatures_and_tokens(self) -> None:
        events = [
            # Owned creature controlled by caster dies -> counted
            {"is_creature": True, "from_zone": "battlefield", "to_zone": "graveyard", "owner": "p1", "controller": "p1"},
            # Owned creature token dies -> counted
            {"is_creature": True, "from_zone": "battlefield", "to_zone": "graveyard", "owner": "p1", "is_token": True},
            # Owned nontoken creature controlled by opponent dies -> counted
            {"is_creature": True, "from_zone": "battlefield", "to_zone": "graveyard", "owner": "p1", "controller": "p2"},
            # Opponent's creature dies -> excluded
            {"is_creature": True, "from_zone": "battlefield", "to_zone": "graveyard", "owner": "p2", "controller": "p1"},
            # Milled creature (not from battlefield) -> excluded
            {"is_creature": True, "from_zone": "library", "to_zone": "graveyard", "owner": "p1"},
            # Non-creature destroyed -> excluded
            {"is_creature": False, "from_zone": "battlefield", "to_zone": "graveyard", "owner": "p1"},
        ]
        self.assertEqual(fresh_meat_beast_count(events, "p1"), 3)
        res = resolve_fresh_meat("fm-1", "p1", events)
        self.assertEqual(res["quantity"], 3)
        self.assertEqual(res["controller"], "p1")
        self.assertEqual(res["token"]["name"], FRESH_MEAT_TOKEN_DEFINITION["name"])
        self.assertEqual(res["token"]["characteristics"]["power"], "3")
        self.assertEqual(res["token"]["characteristics"]["toughness"], "3")
        self.assertEqual(res["token"]["characteristics"]["colors"], ["G"])

    def test_illusionists_gambit_timing_removal_and_forced_attack(self) -> None:
        self.assertEqual(
            can_cast_illusionists_gambit(step="declare_blockers", active_seat="p2", caster_seat="p1"),
            (True, None),
        )
        self.assertEqual(
            can_cast_illusionists_gambit(step="declare_attackers", active_seat="p2", caster_seat="p1"),
            (False, "not_declare_blockers_step"),
        )
        self.assertEqual(
            can_cast_illusionists_gambit(step="declare_blockers", active_seat="p1", caster_seat="p1"),
            (False, "not_opponents_turn"),
        )

        board = [
            {"id": "c1", "attacking": True, "tapped": True},
            {"id": "c2", "attacking": False, "tapped": False},
        ]
        updated, directive = resolve_illusionists_gambit("ig-1", board, "p1")
        self.assertEqual(directive.affected_attacker_ids, ("c1",))
        self.assertTrue(directive.additional_combat_phase)
        self.assertFalse(updated[0]["attacking"])
        self.assertFalse(updated[0]["tapped"])

        # Affected creature cannot attack caster or caster's planeswalkers.
        self.assertFalse(can_gambit_creature_attack(directive, "c1", defender_seat="p1"))
        self.assertFalse(can_gambit_creature_attack(directive, "c1", defending_planeswalker_controller="p1"))
        self.assertTrue(can_gambit_creature_attack(directive, "c1", defender_seat="p3"))
        # Non-attacking creature c2 may attack anyone and is not forced.
        self.assertTrue(can_gambit_creature_attack(directive, "c2", defender_seat="p1"))
        self.assertFalse(gambit_attack_required(directive, "c2"))

        # Attack obligation rulings.
        self.assertTrue(gambit_attack_required(directive, "c1"))
        self.assertFalse(gambit_attack_required(directive, "c1", is_tapped=True))
        self.assertFalse(gambit_attack_required(directive, "c1", has_summoning_sickness=True, has_haste=False))
        self.assertTrue(gambit_attack_required(directive, "c1", has_summoning_sickness=True, has_haste=True))
        self.assertFalse(gambit_attack_required(directive, "c1", cant_attack_effect=True))
        self.assertFalse(gambit_attack_required(directive, "c1", has_attack_cost=True))

    def test_unexpectedly_absent_tuck_depths_and_legality(self) -> None:
        libs = {"p2": [{"id": "l0"}, {"id": "l1"}, {"id": "l2"}]}
        perm = {"id": "art", "owner": "p2", "controller": "p3", "is_land": False}

        # X = 0 puts on top.
        libs0, idx0, status0 = resolve_unexpectedly_absent(perm, libs, x_value=0, caster_seat="p1")
        self.assertEqual((idx0, status0), (0, "tucked"))
        self.assertEqual([c["id"] for c in libs0["p2"]], ["art", "l0", "l1", "l2"])

        # X = 2 puts beneath top 2 cards.
        libs2, idx2, status2 = resolve_unexpectedly_absent(perm, libs, x_value=2, caster_seat="p1")
        self.assertEqual((idx2, status2), (2, "tucked"))
        self.assertEqual([c["id"] for c in libs2["p2"]], ["l0", "l1", "art", "l2"])

        # X > library size puts on bottom.
        libs9, idx9, status9 = resolve_unexpectedly_absent(perm, libs, x_value=9, caster_seat="p1")
        self.assertEqual((idx9, status9), (3, "tucked"))
        self.assertEqual([c["id"] for c in libs9["p2"]], ["l0", "l1", "l2", "art"])

        # Land / hexproof / shroud rejected.
        self.assertEqual(is_legal_unexpectedly_absent_target({"is_land": True}), (False, "target_is_land"))
        self.assertEqual(
            is_legal_unexpectedly_absent_target({"is_land": False, "hexproof": True, "controller": "p2"}, caster_seat="p1"),
            (False, "target_has_hexproof"),
        )
        self.assertEqual(
            is_legal_unexpectedly_absent_target({"is_land": False, "shroud": True}),
            (False, "target_has_shroud"),
        )

    def test_aetherspouts_apnap_and_privacy_safe_view(self) -> None:
        seats = ("p1", "p2", "p3")
        attackers = [
            {"id": "a1", "owner": "p2", "attacking": True},
            {"id": "a2", "owner": "p2", "attacking": True},
            {"id": "a3", "owner": "p3", "attacking": True},
        ]
        libs = {
            "p1": (),
            "p2": ({"id": "m2"},),
            "p3": ({"id": "m3"},),
        }
        order_seen: list[str] = []

        def chooser(owner: str, owned: tuple) -> list[tuple[str, str]]:
            order_seen.append(owner)
            if owner == "p2":
                return [("a2", "top"), ("a1", "top")]
            return [("a3", "bottom")]

        new_libs, resolution = resolve_aetherspouts("ae-1", seats, "p2", attackers, libs, chooser)
        self.assertEqual(order_seen, ["p2", "p3"])
        self.assertEqual([c["id"] for c in new_libs["p2"]], ["a2", "a1", "m2"])
        self.assertEqual([c["id"] for c in new_libs["p3"]], ["m3", "a3"])

        # Owner sees order_index; opponent does not.
        p2_view = aetherspouts_public_view(resolution, "p2")
        p1_view = aetherspouts_public_view(resolution, "p1")
        p2_entries = {e["card_id"]: e for e in p2_view["entries"]}
        p1_entries = {e["card_id"]: e for e in p1_view["entries"]}
        self.assertIn("order_index", p2_entries["a1"])
        self.assertNotIn("order_index", p1_entries["a1"])
        self.assertNotIn("order_index", p2_entries["a3"])

    def test_animists_awakening_spell_mastery_and_no_shuffle(self) -> None:
        lib = [
            {"id": "land1", "types": ["Land"]},
            {"id": "cr1", "types": ["Creature"]},
            {"id": "land2", "types": ["Basic", "Land"]},
            {"id": "cr2", "types": ["Creature"]},
            {"id": "tail", "types": ["Sorcery"]},
        ]
        gy_one = [
            {"id": "inst1", "types": ["Instant"]},
            {"id": "self_aa", "types": ["Sorcery"]},  # on stack, must NOT count
        ]
        self.assertFalse(is_spell_mastery_active(gy_one, stack_card_id="self_aa"))

        res_no_sm = resolve_animists_awakening(
            "aa-1", lib, gy_one, x_value=4, stack_card_id="self_aa", rng=random.Random(7)
        )
        self.assertFalse(res_no_sm.spell_mastery)
        self.assertFalse(res_no_sm.is_shuffle_event)
        self.assertTrue(all(land["tapped"] for land in res_no_sm.lands_entered))
        self.assertEqual({c["id"] for c in res_no_sm.lands_entered}, {"land1", "land2"})
        self.assertEqual(res_no_sm.remaining_library[0]["id"], "tail")
        self.assertEqual({c["id"] for c in res_no_sm.bottomed_cards}, {"cr1", "cr2"})

        gy_two = gy_one + [{"id": "sorc2", "types": ["Sorcery"]}]
        res_sm = resolve_animists_awakening(
            "aa-2", lib, gy_two, x_value=4, stack_card_id="self_aa", rng=random.Random(7)
        )
        self.assertTrue(res_sm.spell_mastery)
        self.assertTrue(all(not land["tapped"] for land in res_sm.lands_entered))

    def test_apex_of_power_hand_mana_and_exile_window(self) -> None:
        lib = [{"id": f"c{i}"} for i in range(9)]
        rem, win = resolve_apex_of_power("ap-1", "p1", lib, cast_from_hand=True, chosen_color="r")
        self.assertEqual(len(win.exiled_cards), 7)
        self.assertEqual(len(rem), 2)
        self.assertEqual(win.mana_added, 10)
        self.assertEqual(win.mana_color, "R")

        # Copy / cast from exile gives no mana.
        _, win_copy = resolve_apex_of_power("ap-2", "p1", lib, cast_from_hand=False)
        self.assertEqual(win_copy.mana_added, 0)
        self.assertIsNone(win_copy.mana_color)

        # Land cannot be cast; sorcery obeys timing; cast removes from window.
        win, ok, reason = cast_from_apex_window(win, "c0", is_land=True)
        self.assertEqual((ok, reason), (False, "cannot_cast_land"))
        win, ok, reason = cast_from_apex_window(win, "c1", timing_ok=False)
        self.assertEqual((ok, reason), (False, "illegal_timing"))
        win, ok, reason = cast_from_apex_window(win, "c1", timing_ok=True)
        self.assertEqual((ok, reason), (True, None))
        win, ok, reason = cast_from_apex_window(win, "c1", timing_ok=True)
        self.assertEqual((ok, reason), (False, "not_in_exile_window"))

    def test_avacyns_judgment_madness_and_partial_fizzle(self) -> None:
        self.assertEqual(validate_damage_division(("t1", "t2"), {"t1": 1, "t2": 1}, 2), (True, None))
        self.assertEqual(validate_damage_division(("t1", "t2"), {"t1": 2, "t2": 0}, 2), (False, "target_must_receive_at_least_one"))
        self.assertEqual(validate_damage_division(("t1",), {"t1": 3}, 2), (False, "division_sum_mismatch"))

        # Normal cast with 1 of 2 targets illegal keeps original split.
        res = resolve_avacyns_judgment(
            "aj-1", ("t1", "t2"), {"t1": 1, "t2": 1}, legal_target_ids=("t2",)
        )
        self.assertEqual(res["status"], "resolved")
        self.assertEqual(res["damage_dealt"], {"t2": 1})

        # Madness X=5 with all targets illegal fizzles.
        res_fizz = resolve_avacyns_judgment(
            "aj-2", ("t1", "t2"), {"t1": 3, "t2": 2}, madness_paid=True, x_value=5, legal_target_ids=()
        )
        self.assertEqual(res_fizz["status"], "fizzled")
        self.assertEqual(res_fizz["damage_dealt"], {})

        md = madness_discard_to_exile("aj-card", "p1", cast_via_madness=True)
        self.assertTrue(md["counts_as_discarded"])
        self.assertEqual(md["initial_zone"], "exile")
        self.assertTrue(md["ignores_card_type_timing"])
        self.assertEqual(md["destination"], "stack")

    def test_bathe_in_light_radiance_and_colorless(self) -> None:
        self.assertFalse(shares_color((), ()))
        self.assertFalse(shares_color(("W",), ()))
        self.assertTrue(shares_color(("G", "W"), ("R", "W")))

        creatures = {
            "target_gw": {"colors": ["G", "W"]},
            "ally_g": {"colors": ["G"]},
            "opp_rw": {"colors": ["R", "W"]},
            "opp_u": {"colors": ["U"]},
            "colorless_a": {"colors": []},
        }
        updated, status, affected = resolve_bathe_in_light("bl-1", "target_gw", creatures, "b")
        self.assertEqual(status, "resolved")
        self.assertEqual(set(affected), {"target_gw", "ally_g", "opp_rw"})
        self.assertIn("protection_from_B", updated["opp_rw"]["granted_abilities_eot"])
        self.assertNotIn("granted_abilities_eot", updated["opp_u"])

        # Colorless target affects only itself.
        _, status_c, affected_c = resolve_bathe_in_light(
            "bl-2", "colorless_a", {"colorless_a": {"colors": []}, "colorless_b": {"colors": []}}, "R"
        )
        self.assertEqual(status_c, "resolved")
        self.assertEqual(affected_c, ("colorless_a",))

        # Illegal target fizzles entire spell.
        _, status_f, affected_f = resolve_bathe_in_light("bl-3", "target_gw", creatures, "W", legal_target_ids=())
        self.assertEqual(status_f, "fizzled_target_illegal")
        self.assertEqual(affected_f, ())

    def test_benevolent_offering_non_target_and_no_mid_resolution_sba(self) -> None:
        res = resolve_benevolent_offering(
            "bo-1",
            "p1",
            ("p1", "p2", "p3"),
            {"p1": 1, "p2": 2, "p3": 0},
            token_opponent="p2",
            life_opponent="p2",
        )
        self.assertEqual(res["targeted_players"], ())
        self.assertEqual(res["tokens_created"], {"p1": 3, "p2": 3})
        self.assertEqual(res["token_definition"]["name"], BENEVOLENT_OFFERING_TOKEN_DEFINITION["name"])
        # Includes the 3 newly created Spirits for both p1 and p2.
        self.assertEqual(res["life_gained"], {"p1": 8, "p2": 10})

        # Different opponents allowed; replay hash deterministic.
        res_diff = resolve_benevolent_offering(
            "bo-2",
            "p1",
            ("p1", "p2", "p3"),
            {"p1": 0, "p2": 1, "p3": 2},
            token_opponent="p2",
            life_opponent="p3",
        )
        self.assertEqual(res_diff["life_gained"], {"p1": 6, "p3": 4})
        self.assertEqual(state_replay_hash(res_diff), state_replay_hash(res_diff))

        with self.assertRaises(ValueError):
            resolve_benevolent_offering(
                "bo-3",
                "p1",
                ("p1", "p2"),
                {"p1": 0, "p2": 0},
                token_opponent="p1",
                life_opponent="p2",
            )


if __name__ == "__main__":
    unittest.main()
