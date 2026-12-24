"""Tests for the ``p2-b47`` shared-mechanic precon staple family."""

from __future__ import annotations

import unittest

from quorune.errors import GameRuleError
from quorune.rules.p2_b47 import (
    ALL_CAPABILITIES,
    FAMILY_CARDS,
    FAMILY_ID,
    WEATHERED_SENTINELS_BASE_STATS,
    WOLFCALLERS_HOWL_TOKEN_DEFINITION,
    apnap_order,
    can_weathered_sentinels_attack,
    resolve_veteran_explorer,
    resolve_villainous_wealth,
    resolve_volcanic_offering,
    resolve_volcanic_vision,
    resolve_wave_of_vitriol,
    resolve_weathered_sentinels_attack_trigger,
    resolve_wolfcallers_howl,
    should_trigger_veteran_explorer,
    should_trigger_wolfcallers_howl,
    state_replay_hash,
    validate_volcanic_offering_targets,
)


def _basic(cid: str, name: str = "Forest") -> dict[str, object]:
    return {"id": cid, "name": name, "type_line": "Basic Land — Forest", "is_land": True, "is_basic_land": True}


def _nonbasic(cid: str, name: str = "Command Tower", controller: str = "p2") -> dict[str, object]:
    return {"id": cid, "name": name, "type_line": "Land", "is_land": True, "is_basic_land": False, "controller": controller}


class P2B47Tests(unittest.TestCase):
    def test_p2_b47_family_metadata_and_apnap(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b47")
        self.assertEqual(len(FAMILY_CARDS), 7)
        self.assertEqual(len(ALL_CAPABILITIES), 7)
        self.assertEqual(apnap_order(("p1", "p2", "p3", "p4"), "p3"), ("p3", "p4", "p1", "p2"))
        with self.assertRaises(ValueError):
            apnap_order((), "p1")
        with self.assertRaises(ValueError):
            apnap_order(("p1", "p2"), "p9")

    # ------------------------------------------------------------------
    # Veteran Explorer
    # ------------------------------------------------------------------

    def test_veteran_explorer_trigger_and_apnap_search_then_shuffle(self) -> None:
        self.assertTrue(
            should_trigger_veteran_explorer(
                {"card_id": "ve-1", "from_zone": "battlefield", "to_zone": "graveyard"},
                "ve-1",
            )
        )
        self.assertFalse(
            should_trigger_veteran_explorer(
                {"card_id": "ve-1", "from_zone": "battlefield", "to_zone": "exile"},
                "ve-1",
            )
        )
        self.assertFalse(
            should_trigger_veteran_explorer(
                {"card_id": "other", "from_zone": "battlefield", "to_zone": "graveyard"},
                "ve-1",
            )
        )

        libs = {
            "p1": [_basic("p1-f1"), _basic("p1-f2"), {"id": "p1-s1", "type_line": "Instant"}, {"id": "p1-s2", "type_line": "Creature"}],
            "p2": [_basic("p2-p1", "Plains"), _nonbasic("p2-nb", controller="p2"), {"id": "p2-s1", "type_line": "Sorcery"}],
            "p3": [_basic("p3-m1", "Mountain"), _basic("p3-m2", "Mountain"), _basic("p3-m3", "Mountain"), {"id": "p3-s1", "type_line": "Artifact"}],
        }
        choices = {
            "p1": ("p1-f1", "p1-f2"),
            "p2": None,  # Declines to search -> MUST NOT shuffle
            "p3": (),    # Searches and fails to find -> MUST shuffle
        }
        res1 = resolve_veteran_explorer(
            seats=("p1", "p2", "p3"),
            active_seat="p3",
            libraries=libs,
            choices=choices,
            rng_seed=42,
        )
        res2 = resolve_veteran_explorer(
            seats=("p1", "p2", "p3"),
            active_seat="p3",
            libraries=libs,
            choices=choices,
            rng_seed=42,
        )
        self.assertEqual(state_replay_hash(res1), state_replay_hash(res2))
        self.assertEqual(res1["apnap_order"], ("p3", "p1", "p2"))
        self.assertEqual(res1["search_order"], ("p3", "p1"))
        self.assertEqual(res1["shuffled_players"], ("p3", "p1"))
        # Entered untapped.
        self.assertEqual([c["id"] for c in res1["entered_untapped"]["p1"]], ["p1-f1", "p1-f2"])
        self.assertTrue(all(c["tapped"] is False for c in res1["entered_untapped"]["p1"]))
        # Declining player's library order untouched.
        self.assertEqual([c["id"] for c in res1["libraries"]["p2"]], ["p2-p1", "p2-nb", "p2-s1"])
        # Public summary hides card order in libraries.
        self.assertNotIn("libraries", res1["public_summary"])
        self.assertEqual(res1["public_summary"]["library_counts"], {"p3": 4, "p1": 2, "p2": 3})

    def test_veteran_explorer_rejects_nonbasic_duplicate_or_excess(self) -> None:
        libs = {"p1": [_basic("f1"), _basic("f2"), _basic("f3"), _nonbasic("nb1", controller="p1")]}
        with self.assertRaises(GameRuleError):
            resolve_veteran_explorer(seats=("p1",), active_seat="p1", libraries=libs, choices={"p1": ("nb1",)})
        with self.assertRaises(GameRuleError):
            resolve_veteran_explorer(seats=("p1",), active_seat="p1", libraries=libs, choices={"p1": ("f1", "f1")})
        with self.assertRaises(GameRuleError):
            resolve_veteran_explorer(seats=("p1",), active_seat="p1", libraries=libs, choices={"p1": ("f1", "f2", "f3")})

    # ------------------------------------------------------------------
    # Villainous Wealth
    # ------------------------------------------------------------------

    def test_villainous_wealth_lifo_and_remaining_exile(self) -> None:
        lib = [
            {"id": "c1", "name": "Bear", "type_line": "Creature", "mana_value": 2},
            {"id": "c2", "name": "Fireball", "type_line": "Sorcery", "mana_value": 1, "has_x_in_mana_cost": True},
            {"id": "c3", "name": "Forest", "type_line": "Basic Land — Forest", "is_land": True, "mana_value": 0},
            {"id": "c4", "name": "Titan", "type_line": "Creature", "mana_value": 6},
            {"id": "c5", "name": "Untouched", "type_line": "Instant", "mana_value": 1},
        ]
        res = resolve_villainous_wealth(
            caster_seat="p1",
            target_opponent="p2",
            x_value=4,
            target_library=lib,
            cast_choices=[
                {"id": "c1", "additional_costs_paid": ["kicker"]},
                {"id": "c2", "chosen_x": 0},
            ],
        )
        self.assertFalse(res["fizzled"])
        self.assertEqual([c["id"] for c in res["exiled_cards"]], ["c1", "c2", "c3", "c4"])
        self.assertEqual([c["id"] for c in res["remaining_library"]], ["c5"])
        self.assertEqual([e["id"] for e in res["stack_cast_order"]], ["c1", "c2"])
        # LIFO resolution: last cast resolves first.
        self.assertEqual(res["stack_resolution_order"], ["c2", "c1"])
        self.assertEqual([c["id"] for c in res["remaining_in_exile"]], ["c3", "c4"])
        self.assertEqual(res["stack_cast_order"][0]["additional_costs_paid"], ["kicker"])
        self.assertEqual(res["stack_cast_order"][1]["chosen_x"], 0)

    def test_villainous_wealth_ruling_guards_and_fizzle(self) -> None:
        lib = [
            {"id": "land", "type_line": "Basic Land", "is_land": True, "mana_value": 0},
            {"id": "big", "type_line": "Creature", "mana_value": 5},
            {"id": "xspell", "type_line": "Sorcery", "mana_value": 1, "has_x_in_mana_cost": True},
            {"id": "alt", "type_line": "Instant", "mana_value": 2},
            {"id": "mand", "type_line": "Sorcery", "mana_value": 2, "has_mandatory_additional_cost": True},
            {"id": "combat", "type_line": "Instant", "mana_value": 1},
        ]
        # Cannot target self.
        with self.assertRaises(GameRuleError):
            resolve_villainous_wealth(caster_seat="p1", target_opponent="p1", x_value=3, target_library=lib)
        # Cannot cast land.
        with self.assertRaises(GameRuleError):
            resolve_villainous_wealth(caster_seat="p1", target_opponent="p2", x_value=3, target_library=lib, cast_choices=[{"id": "land"}])
        # Cannot cast MV > X.
        with self.assertRaises(GameRuleError):
            resolve_villainous_wealth(caster_seat="p1", target_opponent="p2", x_value=3, target_library=lib, cast_choices=[{"id": "big"}])
        # Must choose X=0 for {X} spell.
        with self.assertRaises(GameRuleError):
            resolve_villainous_wealth(caster_seat="p1", target_opponent="p2", x_value=3, target_library=lib, cast_choices=[{"id": "xspell", "chosen_x": 3}])
        # No alternative costs.
        with self.assertRaises(GameRuleError):
            resolve_villainous_wealth(caster_seat="p1", target_opponent="p2", x_value=4, target_library=lib, cast_choices=[{"id": "alt", "use_alternative_cost": True}])
        # Mandatory additional cost required.
        with self.assertRaises(GameRuleError):
            resolve_villainous_wealth(caster_seat="p1", target_opponent="p2", x_value=5, target_library=lib, cast_choices=[{"id": "mand", "mandatory_additional_cost_paid": False}])
        # Non-type timing restriction respected.
        with self.assertRaises(GameRuleError):
            resolve_villainous_wealth(caster_seat="p1", target_opponent="p2", x_value=6, target_library=lib, cast_choices=[{"id": "combat", "non_type_timing_ok": False}])
        # Illegal target fizzles cleanly.
        fizzled = resolve_villainous_wealth(caster_seat="p1", target_opponent="p2", x_value=3, target_library=lib, target_is_legal=False)
        self.assertTrue(fizzled["fizzled"])
        self.assertEqual(len(fizzled["remaining_library"]), len(lib))
        # X=0 exiles nothing.
        zero = resolve_villainous_wealth(caster_seat="p1", target_opponent="p2", x_value=0, target_library=lib)
        self.assertEqual(zero["exiled_cards"], [])

    # ------------------------------------------------------------------
    # Volcanic Offering
    # ------------------------------------------------------------------

    def test_volcanic_offering_same_opponent_same_targets_and_partial_fizzle(self) -> None:
        perms = {
            "nb1": _nonbasic("nb1", controller="p2"),
            "nb2": _nonbasic("nb2", controller="p3"),
            "b1": {**_basic("b1"), "controller": "p2"},
            "c1": {"id": "c1", "type_line": "Creature", "is_creature": True, "controller": "p2"},
            "c2": {"id": "c2", "type_line": "Creature", "is_creature": True, "controller": "p3"},
            "my_c": {"id": "my_c", "type_line": "Creature", "is_creature": True, "controller": "p1"},
        }
        # Same opponent and same targets allowed: land destroyed once, creature takes 7 + 7 = 14.
        targets = validate_volcanic_offering_targets(
            caster_seat="p1",
            opponents=("p2", "p3"),
            land_opponent="p2",
            creature_opponent="p2",
            caster_land_target="nb1",
            opponent_land_target="nb1",
            caster_creature_target="c1",
            opponent_creature_target="c1",
            permanents=perms,
        )
        res = resolve_volcanic_offering(targets, perms)
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["destroyed_lands"], ["nb1"])
        self.assertEqual(res["damage_dealt"], {"c1": 14})

        # Partial fizzle keeps legal slots.
        t2 = validate_volcanic_offering_targets(
            caster_seat="p1",
            opponents=("p2", "p3"),
            land_opponent="p2",
            creature_opponent="p3",
            caster_land_target="nb1",
            opponent_land_target="nb2",
            caster_creature_target="c1",
            opponent_creature_target="c2",
            permanents=perms,
        )
        partial = resolve_volcanic_offering(t2, perms, illegal_targets=("nb1", "c1"))
        self.assertFalse(partial["fizzled"])
        self.assertEqual(partial["destroyed_lands"], ["nb2"])
        self.assertEqual(partial["damage_dealt"], {"c2": 7})

        # All illegal fizzles completely.
        all_bad = resolve_volcanic_offering(t2, perms, illegal_targets=("nb1", "nb2", "c1", "c2"))
        self.assertTrue(all_bad["fizzled"])

        # Rejects basic land and own creature.
        with self.assertRaises(GameRuleError):
            validate_volcanic_offering_targets(
                caster_seat="p1",
                opponents=("p2", "p3"),
                land_opponent="p2",
                creature_opponent="p3",
                caster_land_target="b1",
                opponent_land_target="nb2",
                caster_creature_target="c1",
                opponent_creature_target="c2",
                permanents=perms,
            )
        with self.assertRaises(GameRuleError):
            validate_volcanic_offering_targets(
                caster_seat="p1",
                opponents=("p2", "p3"),
                land_opponent="p2",
                creature_opponent="p3",
                caster_land_target="nb1",
                opponent_land_target="nb2",
                caster_creature_target="my_c",
                opponent_creature_target="c2",
                permanents=perms,
            )

    # ------------------------------------------------------------------
    # Volcanic Vision
    # ------------------------------------------------------------------

    def test_volcanic_vision_damage_x_zero_and_fizzle_keeps_in_graveyard(self) -> None:
        gy = [
            {"id": "s1", "name": "Blaze", "type_line": "Sorcery", "mana_value": 5, "x_value_on_stack": 4},
            {"id": "s2", "name": "Wrath", "type_line": "Sorcery", "mana_value": 4},
        ]
        bf = [
            {"id": "mine", "type_line": "Creature", "is_creature": True, "controller": "p1"},
            {"id": "opp1", "type_line": "Creature", "is_creature": True, "controller": "p2"},
            {"id": "opp2", "type_line": "Creature", "is_creature": True, "controller": "p3"},
            {"id": "opp_land", "type_line": "Land", "is_land": True, "controller": "p2"},
        ]
        # {X}{R} with x_value_on_stack=4 has graveyard MV 1.
        res = resolve_volcanic_vision(caster_seat="p1", target_card_id="s1", caster_graveyard=gy, battlefield=bf)
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["returned_card"]["id"], "s1")
        self.assertEqual(res["damage_amount"], 1)
        self.assertEqual(res["damage_dealt"], {"opp1": 1, "opp2": 1})
        self.assertEqual(res["self_destination"], "exile")

        # Fizzled spell returns nothing, deals 0, and goes to graveyard (NOT exile).
        fizz = resolve_volcanic_vision(
            caster_seat="p1",
            target_card_id="s2",
            caster_graveyard=gy,
            battlefield=bf,
            target_is_legal=False,
        )
        self.assertTrue(fizz["fizzled"])
        self.assertIsNone(fizz["returned_card"])
        self.assertEqual(fizz["damage_dealt"], {})
        self.assertEqual(fizz["self_destination"], "graveyard")

    # ------------------------------------------------------------------
    # Wave of Vitriol
    # ------------------------------------------------------------------

    def test_wave_of_vitriol_sacrifices_and_tapped_basic_search(self) -> None:
        bf = [
            {"id": "p1-art", "type_line": "Artifact", "is_artifact": True, "controller": "p1"},
            {"id": "p1-ae", "type_line": "Artifact Enchantment", "is_artifact": True, "is_enchantment": True, "controller": "p1"},
            {"id": "p1-al", "type_line": "Artifact Land", "is_artifact": True, "is_land": True, "is_basic_land": False, "controller": "p1"},
            {**_basic("p1-bl"), "controller": "p1"},
            {"id": "p1-cr", "type_line": "Creature", "is_creature": True, "controller": "p1"},
            _nonbasic("p2-nb1", controller="p2"),
            _nonbasic("p2-nb2", controller="p2"),
            {"id": "p2-en", "type_line": "Enchantment", "is_enchantment": True, "controller": "p2"},
        ]
        libs = {
            "p1": [_basic("p1-f1"), {"id": "p1-s1", "type_line": "Instant"}],
            "p2": [_basic("p2-f1"), _basic("p2-f2"), {"id": "p2-s1", "type_line": "Creature"}],
        }
        res = resolve_wave_of_vitriol(
            seats=("p1", "p2"),
            active_seat="p1",
            battlefield=bf,
            libraries=libs,
            choices={"p1": ("p1-f1",), "p2": ("p2-f1",)},
            rng_seed=99,
        )
        # Artifact land counted once for p1's land quota; basic land and creature survived.
        self.assertEqual(res["land_quotas"], {"p1": 1, "p2": 2})
        self.assertEqual(sorted(p["id"] for p in res["survivors"]), ["p1-bl", "p1-cr"])
        self.assertEqual(res["sacrificed_ids"]["p1"], ["p1-art", "p1-ae", "p1-al"])
        self.assertEqual(res["sacrificed_ids"]["p2"], ["p2-nb1", "p2-nb2", "p2-en"])
        self.assertTrue(all(c["tapped"] is True for c in res["entered_tapped"]["p1"]))
        self.assertTrue(all(c["tapped"] is True for c in res["entered_tapped"]["p2"]))
        self.assertEqual(res["shuffled_players"], ("p1", "p2"))

        # Exceeding land quota rejected.
        with self.assertRaises(GameRuleError):
            resolve_wave_of_vitriol(
                seats=("p1", "p2"),
                active_seat="p1",
                battlefield=bf,
                libraries={"p1": [_basic("a"), _basic("b")], "p2": []},
                choices={"p1": ("a", "b"), "p2": None},
            )

    # ------------------------------------------------------------------
    # Weathered Sentinels
    # ------------------------------------------------------------------

    def test_weathered_sentinels_defender_override_and_attack_trigger(self) -> None:
        self.assertEqual(WEATHERED_SENTINELS_BASE_STATS["power"], 2)
        self.assertEqual(WEATHERED_SENTINELS_BASE_STATS["toughness"], 5)
        self.assertEqual(
            can_weathered_sentinels_attack(controller_seat="p1", defender_seat="p2", attacked_you_last_turn=("p2",)),
            (True, None),
        )
        self.assertEqual(
            can_weathered_sentinels_attack(controller_seat="p1", defender_seat="p3", attacked_you_last_turn=("p2",)),
            (False, "defender_did_not_attack_last_turn"),
        )
        self.assertEqual(
            can_weathered_sentinels_attack(
                controller_seat="p1",
                defender_seat="p2",
                attacked_you_last_turn=("p2",),
                defender_kind="planeswalker",
            ),
            (False, "defender_blocks_nonplayer_attack"),
        )
        self.assertEqual(
            can_weathered_sentinels_attack(
                controller_seat="p1",
                defender_seat="p3",
                attacked_you_last_turn=(),
                has_defender=False,
            ),
            (True, None),
        )

        triggered = resolve_weathered_sentinels_attack_trigger(WEATHERED_SENTINELS_BASE_STATS)
        c = triggered["creature"]
        self.assertEqual((c["power"], c["toughness"]), (5, 8))
        self.assertIn("indestructible", c["keywords"])

    # ------------------------------------------------------------------
    # Wolfcaller's Howl
    # ------------------------------------------------------------------

    def test_wolfcallers_howl_resolution_time_hand_counts(self) -> None:
        self.assertTrue(should_trigger_wolfcallers_howl(step="upkeep", active_seat="p1", controller_seat="p1"))
        self.assertFalse(should_trigger_wolfcallers_howl(step="upkeep", active_seat="p2", controller_seat="p1"))
        self.assertFalse(should_trigger_wolfcallers_howl(step="draw", active_seat="p1", controller_seat="p1"))

        res = resolve_wolfcallers_howl(
            controller_seat="p1",
            hand_sizes_at_resolution={"p1": 7, "p2": 4, "p3": 3, "p4": 6},
        )
        self.assertEqual(res["qualifying_opponents"], ("p2", "p4"))
        self.assertEqual(res["quantity"], 2)
        self.assertEqual(res["token"], WOLFCALLERS_HOWL_TOKEN_DEFINITION)

        zero = resolve_wolfcallers_howl(
            controller_seat="p1",
            hand_sizes_at_resolution={"p1": 7, "p2": 3, "p3": 0},
        )
        self.assertEqual(zero["quantity"], 0)


if __name__ == "__main__":
    unittest.main()
