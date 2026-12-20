"""Tests for the ``p2-b23-combat-util`` shared-mechanic family."""
from __future__ import annotations

import unittest

from quorune.rules.p2_b23_combat_util import (
    FAMILY_CARDS,
    FAMILY_ID,
    StalkingLeoninState,
    TardisTurnGrant,
    activate_and_resolve_stalking_leonin,
    can_activate_stalking_leonin,
    can_crew_tardis,
    can_pay_battle_screech_flashback,
    consume_tardis_cascade_grant,
    count_equipped_creatures_controlled,
    record_stalking_leonin_entry_choice,
    resolve_barret_wallace_attack_trigger,
    resolve_battle_screech,
    resolve_cascade_exile,
    resolve_shadrix_trigger,
    resolve_tardis_attack_trigger,
    resolve_wrexial_cast,
    stalking_leonin_public_view,
    state_replay_hash,
    validate_shadrix_modes,
    validate_wrexial_target,
    wrexial_can_be_blocked,
)


class P2B23CombatUtilTests(unittest.TestCase):
    def test_p2_b23_combat_util_family_metadata(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b23-combat-util")
        self.assertEqual(
            FAMILY_CARDS,
            (
                "Stalking Leonin",
                "Shadrix Silverquill",
                "TARDIS",
                "Wrexial, the Risen Deep",
                "Barret Wallace",
                "Battle Screech",
            ),
        )

    def test_stalking_leonin_privacy_once_only_and_exile_rules(self) -> None:
        seats = ("p1", "p2", "p3", "p4")
        state = record_stalking_leonin_entry_choice("sl-1", "p1", seats, "p3")

        # Privacy: controller sees choice; opponents do not before reveal.
        self.assertEqual(stalking_leonin_public_view(state, "p1")["chosen_opponent"], "p3")
        opp_view = stalking_leonin_public_view(state, "p2")
        self.assertTrue(opp_view["has_secret_choice"])
        self.assertIsNone(opp_view["chosen_opponent"])

        # Negative: cannot choose self, duplicate/closed schema validation.
        with self.assertRaises(ValueError):
            record_stalking_leonin_entry_choice("sl-bad", "p1", seats, "p1")
        roundtrip = StalkingLeoninState.from_dict(state.to_dict())
        self.assertEqual(roundtrip, state)
        self.assertEqual(state_replay_hash(roundtrip.to_dict()), state_replay_hash(state.to_dict()))
        bad_dict = state.to_dict()
        bad_dict["extra"] = True
        with self.assertRaises(ValueError):
            StalkingLeoninState.from_dict(bad_dict)

        # Attacking a planeswalker does not count as attacking controller.
        ok, reason = can_activate_stalking_leonin(state, {"controller": "p3", "attacking_player": "p1_pw"})
        self.assertFalse(ok)
        self.assertEqual(reason, "not_attacking_controller")

        # Activating against wrong opponent still reveals and spends the once-only activation.
        spent, outcome = activate_and_resolve_stalking_leonin(
            state, {"controller": "p2", "attacking_player": "p1"}
        )
        self.assertEqual(outcome, "wrong_controller")
        self.assertTrue(spent.activated)
        self.assertTrue(spent.revealed)
        self.assertEqual(stalking_leonin_public_view(spent, "p2")["chosen_opponent"], "p3")
        _, second = activate_and_resolve_stalking_leonin(
            spent, {"controller": "p3", "attacking_player": "p1"}
        )
        self.assertEqual(second, "already_activated")

        # Fresh object exiles attacking creature controlled by chosen opponent.
        state2 = record_stalking_leonin_entry_choice("sl-2", "p1", seats, "p3")
        spent2, outcome2 = activate_and_resolve_stalking_leonin(
            state2, {"controller": "p3", "attacking_player": "p1"}
        )
        self.assertEqual(outcome2, "exiled")
        self.assertTrue(spent2.activated)
        self.assertTrue(spent2.revealed)

        # Copy/stolen Leonin with no chosen opponent cannot activate.
        no_choice = StalkingLeoninState(source_ref="sl-copy", controller="p2", chosen_opponent=None)
        ok_nc, reason_nc = can_activate_stalking_leonin(
            no_choice, {"controller": "p3", "attacking_player": "p2"}
        )
        self.assertFalse(ok_nc)
        self.assertEqual(reason_nc, "no_chosen_opponent")

    def test_shadrix_silverquill_modal_constraints_and_resolution(self) -> None:
        seats = ("p1", "p2", "p3", "p4")

        # 0 modes allowed (decline).
        ok, status, res = resolve_shadrix_trigger(seats, ())
        self.assertTrue(ok)
        self.assertEqual(status, "declined")
        self.assertEqual(res["outcomes"], [])

        # 1 mode illegal; duplicate mode illegal; same target illegal.
        self.assertEqual(validate_shadrix_modes(seats, (("inkling", "p1"),)), (False, "must_choose_zero_or_two_modes"))
        self.assertEqual(
            validate_shadrix_modes(seats, (("inkling", "p1"), ("inkling", "p2"))),
            (False, "duplicate_mode"),
        )
        self.assertEqual(
            validate_shadrix_modes(seats, (("inkling", "p1"), ("draw_lose_life", "p1"))),
            (False, "targets_must_be_different_players"),
        )

        # Valid 2 distinct modes targeting distinct players (including 0-creature counters target).
        ok, status, res = resolve_shadrix_trigger(
            seats,
            (("draw_lose_life", "p2"), ("counters", "p3")),
            life_totals={"p1": 40, "p2": 40, "p3": 40},
            creature_counts={"p3": 0},
        )
        self.assertTrue(ok)
        self.assertEqual(status, "resolved")
        self.assertEqual(res["life_totals"]["p2"], 39)
        self.assertEqual(res["outcomes"][1]["creatures_getting_counter"], 0)

        # Inkling mode creates a 2/1 W/B flying Inkling.
        ok, _, res_ink = resolve_shadrix_trigger(seats, (("inkling", "p1"), ("draw_lose_life", "p4")))
        self.assertTrue(ok)
        tok = res_ink["outcomes"][0]["created_token"]
        self.assertEqual((tok["power"], tok["toughness"], tok["colors"], tok["keywords"]), (2, 1, ("W", "B"), ("Flying",)))

    def test_tardis_crew_intervening_if_planeswalk_and_cascade(self) -> None:
        creatures = {
            "c1": {"controller": "p1", "power": 1, "tapped": False, "subtypes": ("Human",)},
            "c2": {"controller": "p1", "power": 1, "tapped": False, "subtypes": ("Time Lord", "Doctor")},
            "c3": {"controller": "p1", "power": 2, "tapped": True, "subtypes": ("Robot",)},
        }
        self.assertEqual(can_crew_tardis(creatures, ("c1",), "p1"), (False, "insufficient_crew_power"))
        self.assertEqual(can_crew_tardis(creatures, ("c3",), "p1"), (False, "crew_already_tapped"))
        self.assertEqual(can_crew_tardis(creatures, ("c1", "c2"), "p1"), (True, None))

        # No Time Lord -> intervening-if fails.
        grant_fail, fired, reason = resolve_tardis_attack_trigger(
            controller="p1",
            turn_number=3,
            battlefield=(creatures["c1"],),
            planechase_enabled=True,
            choose_planeswalk=True,
        )
        self.assertFalse(fired)
        self.assertEqual(reason, "intervening_if_failed_no_time_lord")
        self.assertFalse(grant_fail.cascade_pending)
        self.assertFalse(grant_fail.planeswalked_on_resolve)

        # Time Lord present, Planechase disabled -> planeswalk is a no-op, cascade granted.
        grant_ok, fired, _ = resolve_tardis_attack_trigger(
            controller="p1",
            turn_number=3,
            battlefield=(creatures["c2"],),
            planechase_enabled=False,
            choose_planeswalk=True,
        )
        self.assertTrue(fired)
        self.assertTrue(grant_ok.cascade_pending)
        self.assertFalse(grant_ok.planeswalked_on_resolve)

        # Planechase enabled -> planeswalks on resolution.
        grant_pc, fired, _ = resolve_tardis_attack_trigger(
            controller="p1",
            turn_number=3,
            battlefield=(creatures["c2"],),
            planechase_enabled=True,
            choose_planeswalk=True,
        )
        self.assertTrue(fired)
        self.assertTrue(grant_pc.planeswalked_on_resolve)

        # Grant consumed on first spell this turn, expires on next turn.
        after_first, gained = consume_tardis_cascade_grant(grant_pc, current_turn=3)
        self.assertTrue(gained)
        self.assertFalse(after_first.cascade_pending)
        _, gained_second = consume_tardis_cascade_grant(after_first, current_turn=3)
        self.assertFalse(gained_second)
        expired = TardisTurnGrant(controller="p1", turn_number=3, cascade_pending=True)
        _, gained_next_turn = consume_tardis_cascade_grant(expired, current_turn=4)
        self.assertFalse(gained_next_turn)

        # Cascade skips lands and equal/higher MV; enforces post-2021 resulting spell MV check.
        lib = [
            {"id": "l1", "is_land": True, "mana_value": 0},
            {"id": "s5", "is_land": False, "mana_value": 5},
            {"id": "s2", "is_land": False, "mana_value": 2},
            {"id": "rest", "is_land": False, "mana_value": 4},
        ]
        res = resolve_cascade_exile(lib, spell_mana_value=4)
        self.assertEqual(res["hit_card"]["id"], "s2")
        self.assertEqual(res["cast_card"]["id"], "s2")
        self.assertEqual(res["x_value"], 0)
        self.assertFalse(res["alternative_cost_allowed"])
        self.assertEqual([c["id"] for c in res["library_after"]], ["rest", "l1", "s5"])

        # Resulting spell MV >= cascade spell MV disallowed (e.g. MDFC/Adventure back side).
        res_mdfc = resolve_cascade_exile(lib, spell_mana_value=4, resulting_spell_mana_value=6)
        self.assertEqual(res_mdfc["hit_card"]["id"], "s2")
        self.assertFalse(res_mdfc["cast_allowed"])
        self.assertIsNone(res_mdfc["cast_card"])

    def test_wrexial_landwalk_free_cast_and_exile_replacement(self) -> None:
        self.assertTrue(wrexial_can_be_blocked(("Plains", "Mountain")))
        self.assertFalse(wrexial_can_be_blocked(("Island",)))
        self.assertFalse(wrexial_can_be_blocked(("Swamp",)))

        good_sorcery = {"zone": "graveyard", "owner": "p2", "types": ("Sorcery",)}
        bad_creature = {"zone": "graveyard", "owner": "p2", "types": ("Creature",)}
        wrong_owner = {"zone": "graveyard", "owner": "p3", "types": ("Instant",)}

        self.assertEqual(validate_wrexial_target(good_sorcery, damaged_player="p2"), (True, None))
        self.assertEqual(validate_wrexial_target(bad_creature, damaged_player="p2"), (False, "not_instant_or_sorcery"))
        self.assertEqual(validate_wrexial_target(wrong_owner, damaged_player="p2"), (False, "wrong_graveyard_owner"))

        # Free cast ignores sorcery timing, disallows alt cost, allows additional cost, exiles on resolve/counter.
        res_ok = resolve_wrexial_cast(good_sorcery, damaged_player="p2", leave_stack_reason="resolved")
        self.assertTrue(res_ok["cast"])
        self.assertTrue(res_ok["ignored_type_timing"])
        self.assertFalse(res_ok["alternative_cost_allowed"])
        self.assertTrue(res_ok["additional_cost_allowed"])
        self.assertEqual(res_ok["x_value"], 0)
        self.assertEqual(res_ok["destination"], "exile")

        res_countered = resolve_wrexial_cast(good_sorcery, damaged_player="p2", leave_stack_reason="countered")
        self.assertEqual(res_countered["destination"], "exile")

        # No legal targets -> remains in graveyard.
        res_no_target = resolve_wrexial_cast(good_sorcery, damaged_player="p2", has_legal_targets=False)
        self.assertFalse(res_no_target["cast"])
        self.assertEqual(res_no_target["destination"], "graveyard")

    def test_barret_wallace_counts_equipped_at_resolution(self) -> None:
        board = [
            {"controller": "p1", "is_creature": True, "attached_equipment_count": 2},
            {"controller": "p1", "is_creature": True, "is_equipped": True},
            {"controller": "p1", "is_creature": True, "attached_equipment_count": 0},
            {"controller": "p2", "is_creature": True, "attached_equipment_count": 1},
            {"controller": "p1", "is_creature": False, "is_equipped": True},
        ]
        self.assertEqual(count_equipped_creatures_controlled(board, "p1"), 2)
        res = resolve_barret_wallace_attack_trigger(board, controller="p1", defending_player="p2")
        self.assertEqual(res["damage"], 2)
        self.assertEqual(res["defending_player"], "p2")
        self.assertEqual(res["counted_at"], "resolution")

    def test_battle_screech_tokens_and_flashback_rules(self) -> None:
        creatures = {
            "w1": {"controller": "p1", "colors": ("W",), "tapped": False, "summoning_sick": True},
            "w2": {"controller": "p1", "colors": ("W", "U"), "tapped": False, "summoning_sick": True},
            "w3": {"controller": "p1", "colors": ("W",), "tapped": False, "summoning_sick": False},
            "r1": {"controller": "p1", "colors": ("R",), "tapped": False},
            "wt": {"controller": "p1", "colors": ("W",), "tapped": True},
        }
        # Summoning sickness does NOT prevent tapping for flashback (2022-12-08 ruling).
        self.assertEqual(can_pay_battle_screech_flashback(creatures, ("w1", "w2", "w3"), "p1"), (True, None))
        self.assertEqual(can_pay_battle_screech_flashback(creatures, ("w1", "w2"), "p1"), (False, "must_tap_exactly_three_creatures"))
        self.assertEqual(can_pay_battle_screech_flashback(creatures, ("w1", "w2", "r1"), "p1"), (False, "creature_not_white"))
        self.assertEqual(can_pay_battle_screech_flashback(creatures, ("w1", "w2", "wt"), "p1"), (False, "creature_already_tapped"))

        # Normal cast -> 2 Bird flyers, goes to graveyard.
        normal = resolve_battle_screech(caster="p1", from_flashback=False)
        self.assertTrue(normal["cast"])
        self.assertEqual(len(normal["tokens"]), 2)
        self.assertEqual(normal["destination"], "graveyard")

        # Flashback countered -> 0 tokens, STILL exiled.
        fb_countered = resolve_battle_screech(
            caster="p1",
            from_flashback=True,
            creatures=creatures,
            tap_ids=("w1", "w2", "w3"),
            leave_stack_reason="countered",
        )
        self.assertTrue(fb_countered["cast"])
        self.assertEqual(fb_countered["tokens"], [])
        self.assertEqual(fb_countered["destination"], "exile")

        # Flashback requires sorcery timing.
        fb_instant = resolve_battle_screech(
            caster="p1",
            from_flashback=True,
            creatures=creatures,
            tap_ids=("w1", "w2", "w3"),
            stack_empty=False,
        )
        self.assertFalse(fb_instant["cast"])
        self.assertEqual(fb_instant["reason"], "sorcery_timing_required")


if __name__ == "__main__":
    unittest.main()
