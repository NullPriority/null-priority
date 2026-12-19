"""Tests for the ``p2-b25-burn-dmg`` burn/damage shared-mechanic family."""
from __future__ import annotations

import random
import unittest

from quorune.rules.p2_b25_burn_dmg import (
    FAMILY_CARDS,
    FAMILY_ID,
    TheaterOfHorrorsState,
    apply_damage_modifiers_in_order,
    apply_damage_pipeline,
    apply_life_change_under_torment,
    apply_life_gain_replacement_under_torment,
    bitter_feud_applies,
    can_pay_life_gain_cost,
    can_play_from_theater,
    create_bitter_feud,
    is_instant_or_sorcery,
    legal_enchanters_bane_targets,
    must_target_self_enchanters_bane,
    play_from_theater,
    resolve_damage_under_torment,
    resolve_enchanters_bane_trigger,
    resolve_flameblast_dragon_trigger,
    resolve_terra_ravager_attack_trigger,
    resolve_theater_activated_damage,
    resolve_wildfire_devils_trigger,
    set_life_total_under_torment,
    state_replay_hash,
    terra_ravager_land_count,
    theater_end_turn,
    theater_public_view,
    theater_record_damage_to_player,
    theater_record_life_loss,
    theater_record_player_left,
    theater_upkeep_exile,
    trigger_flameblast_dragon,
)


class P2B25BurnDmgTests(unittest.TestCase):
    def test_p2_b25_burn_dmg_family_metadata_and_replay_hash(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b25-burn-dmg")
        self.assertEqual(len(FAMILY_CARDS), 7)
        self.assertEqual(
            set(FAMILY_CARDS),
            {
                "Terra Ravager",
                "Theater of Horrors",
                "Wildfire Devils",
                "Bitter Feud",
                "Enchanter's Bane",
                "Everlasting Torment",
                "Flameblast Dragon",
            },
        )
        self.assertEqual(state_replay_hash({"a": 1, "b": 2}), state_replay_hash({"b": 2, "a": 1}))

    def test_terra_ravager_counts_lands_at_resolution(self) -> None:
        creature = {"id": "tr-1", "power": 0, "toughness": 4}
        board_at_resolution = [
            {"id": "l1", "controller": "p2", "type_line": "Basic Land — Mountain"},
            {"id": "l2", "controller": "p2", "types": ["Artifact", "Land"]},
            {"id": "l3", "controller": "p2", "type_line": "Land", "phased_out": True},
            {"id": "l4", "controller": "p2", "type_line": "Land", "zone": "graveyard"},
            {"id": "l5", "controller": "p1", "type_line": "Basic Land — Plains"},
            {"id": "c1", "controller": "p2", "type_line": "Creature — Bear"},
        ]
        self.assertEqual(terra_ravager_land_count(board_at_resolution, "p2"), 2)
        updated, res = resolve_terra_ravager_attack_trigger("tr-1", creature, "p2", board_at_resolution)
        self.assertEqual(res["x_value"], 2)
        self.assertEqual(updated["power"], 2)
        self.assertEqual(updated["toughness"], 4)
        self.assertEqual(res["duration"], "end_of_turn")

        # Defending player left the game -> X = 0.
        updated0, res0 = resolve_terra_ravager_attack_trigger("tr-1", creature, None, board_at_resolution)
        self.assertEqual(res0["x_value"], 0)
        self.assertEqual(updated0["power"], 0)

    def test_theater_of_horrors_exile_timing_and_multiplayer_departure(self) -> None:
        state = TheaterOfHorrorsState(source_ref="toh-1", controller="p1", active_turn_owner="p1")
        library = [
            {"id": "s1", "type_line": "Sorcery"},
            {"id": "ld1", "type_line": "Basic Land — Swamp"},
            {"id": "in1", "type_line": "Instant"},
        ]
        lib, state, _ = theater_upkeep_exile(state, library)
        lib, state, _ = theater_upkeep_exile(state, lib)
        lib, state, _ = theater_upkeep_exile(state, lib)
        self.assertEqual(len(lib), 0)
        self.assertEqual(len(state.exiled_cards), 3)

        # Cannot play before an opponent loses life this turn.
        self.assertEqual(
            can_play_from_theater(state, "in1", current_turn_owner="p1"),
            (False, "no_opponent_lost_life_this_turn"),
        )

        # Ping opponent with {3}{R} -> records life loss.
        state, ping = resolve_theater_activated_damage(
            state,
            target={"id": "p2", "kind": "player"},
            opponents=("p2", "p3"),
            mana_paid_3r=True,
        )
        self.assertEqual(ping["damage_dealt"], 1)
        self.assertTrue(state.opponent_lost_life_this_turn)

        # Opponent leaves the game -> still playable during controller's turn.
        state = theater_record_player_left(state, "p2")
        self.assertTrue(state.opponent_lost_life_this_turn)

        # Sorcery obeys main phase + empty stack; not playable on opponent's turn.
        self.assertEqual(
            can_play_from_theater(state, "s1", current_turn_owner="p3"),
            (False, "not_your_turn"),
        )
        self.assertEqual(
            can_play_from_theater(state, "s1", current_turn_owner="p1", is_main_phase=False),
            (False, "illegal_timing"),
        )
        self.assertEqual(
            can_play_from_theater(state, "s1", current_turn_owner="p1", is_main_phase=True, stack_empty=False),
            (False, "illegal_timing"),
        )

        # Instant works with non-empty stack in combat.
        state, ok, reason, played = play_from_theater(
            state, "in1", current_turn_owner="p1", is_main_phase=False, stack_empty=False
        )
        self.assertTrue(ok)
        self.assertIsNone(reason)
        self.assertEqual(played["id"], "in1")

        # Cannot cast the same exiled card twice.
        state, ok2, reason2, _ = play_from_theater(state, "in1", current_turn_owner="p1")
        self.assertFalse(ok2)
        self.assertEqual(reason2, "not_in_exile")

        # Land requires available land play.
        self.assertEqual(
            can_play_from_theater(state, "ld1", current_turn_owner="p1", land_plays_remaining=0),
            (False, "no_land_plays_remaining"),
        )
        self.assertEqual(
            can_play_from_theater(state, "ld1", current_turn_owner="p1", land_plays_remaining=1),
            (True, None),
        )

        # Illegal targets rejected on {3}{R} activation.
        _, bad = resolve_theater_activated_damage(
            state, target={"id": "p1", "kind": "player"}, opponents=("p2", "p3")
        )
        self.assertEqual(bad["status"], "illegal_target")
        _, pw = resolve_theater_activated_damage(
            state, target={"id": "pw1", "kind": "planeswalker"}, opponents=("p2", "p3")
        )
        self.assertEqual(pw["damage_dealt"], 1)

        # Face-down privacy view hides contents from opponents.
        hidden = TheaterOfHorrorsState(
            source_ref="toh-2",
            controller="p1",
            exiled_cards=({"id": "h1", "face_down": True, "name": "Secret"},),
        )
        self.assertNotIn("name", theater_public_view(hidden, "p2")["exiled_cards"][0])
        self.assertEqual(theater_public_view(hidden, "p1")["exiled_cards"][0]["name"], "Secret")

        # End of turn resets flag.
        ended = theater_end_turn(state, next_turn_owner="p3")
        self.assertFalse(ended.opponent_lost_life_this_turn)
        self.assertFalse(
            theater_record_life_loss(ended, player="p1", amount=2, opponents=("p2", "p3")).opponent_lost_life_this_turn
        )
        self.assertTrue(
            theater_record_damage_to_player(ended, player="p3", damage=2, opponents=("p2", "p3")).opponent_lost_life_this_turn
        )

    def test_wildfire_devils_rulings(self) -> None:
        self.assertTrue(is_instant_or_sorcery({"type_line": "Instant"}))
        self.assertTrue(is_instant_or_sorcery({"types": ["Sorcery"]}))
        self.assertFalse(is_instant_or_sorcery({"type_line": "Creature — Goblin"}))

        gys = {
            "p1": [],
            "p2": [
                {"id": "cr1", "type_line": "Creature"},
                {"id": "fb", "type_line": "Sorcery", "mana_cost": "{X}{R}"},
                {"id": "opt", "type_line": "Instant", "mana_cost": "{U}"},
            ],
        }

        # Pick a seed that selects p2.
        seed_p2 = next(s for s in range(20) if random.Random(s).choice(["p1", "p2"]) == "p2")
        new_gys, res = resolve_wildfire_devils_trigger(
            "wd-1",
            "p1",
            ("p1", "p2"),
            gys,
            choose_card=lambda _player, _cards: "fb",
            rng=random.Random(seed_p2),
            requested_x=5,
            optional_additional_costs=("kicker",),
        )
        self.assertEqual(res["status"], "cast_copy")
        self.assertEqual(res["chosen_player"], "p2")
        self.assertEqual(res["exiled_card_id"], "fb")
        self.assertEqual(res["copy_zone"], "exile")
        self.assertEqual(res["cast_from_zone"], "exile")
        self.assertTrue(res["ignores_sorcery_timing"])
        self.assertTrue(res["without_paying_mana_cost"])
        self.assertEqual(res["x_value"], 0)
        self.assertEqual(res["optional_additional_costs"], ("kicker",))
        self.assertEqual([c["id"] for c in new_gys["p2"]], ["cr1", "opt"])

        # Seed selecting empty GY does nothing and does NOT repick.
        seed_p1 = next(s for s in range(20) if random.Random(s).choice(["p1", "p2"]) == "p1")
        _, res_empty = resolve_wildfire_devils_trigger("wd-2", "p1", ("p1", "p2"), gys, rng=random.Random(seed_p1))
        self.assertEqual(res_empty["status"], "no_eligible_card")
        self.assertEqual(res_empty["chosen_player"], "p1")

        # Declining, alternative cost, missing legal targets, unpaid mandatory cost -> copy ceases to exist.
        _, declined = resolve_wildfire_devils_trigger(
            "wd-3", "p1", ("p1", "p2"), gys, rng=random.Random(seed_p2), want_to_cast=False
        )
        self.assertTrue(declined["copy_ceased_to_exist"])
        _, alt = resolve_wildfire_devils_trigger(
            "wd-4", "p1", ("p1", "p2"), gys, rng=random.Random(seed_p2), chosen_alternative_cost="overload"
        )
        self.assertEqual(alt["status"], "illegal_alternative_cost")
        self.assertTrue(alt["copy_ceased_to_exist"])
        _, no_tgt = resolve_wildfire_devils_trigger(
            "wd-5", "p1", ("p1", "p2"), gys, rng=random.Random(seed_p2), legal_target_available=False
        )
        self.assertEqual(no_tgt["status"], "no_legal_targets")
        _, unpaid = resolve_wildfire_devils_trigger(
            "wd-6", "p1", ("p1", "p2"), gys, rng=random.Random(seed_p2), mandatory_additional_cost_paid=False
        )
        self.assertEqual(unpaid["status"], "unpaid_mandatory_additional_cost")

    def test_bitter_feud_symmetry_stacking_and_ordering(self) -> None:
        with self.assertRaises(ValueError):
            create_bitter_feud("bf-bad", "p1", "p1", ("p1", "p2"))
        feud1 = create_bitter_feud("bf-1", "p1", "p2", ("p1", "p2", "p3"))
        feud2 = create_bitter_feud("bf-2", "p1", "p2", ("p1", "p2", "p3"))

        self.assertTrue(bitter_feud_applies(feud1, source_controller="p1", target_player="p2"))
        self.assertTrue(bitter_feud_applies(feud1, source_controller="p2", target_permanent_controller="p1"))
        self.assertFalse(bitter_feud_applies(feud1, source_controller="p1", target_player="p1"))
        self.assertFalse(bitter_feud_applies(feud1, source_controller="p1", target_player="p3"))
        self.assertFalse(bitter_feud_applies(feud1, source_controller="p3", target_player="p1"))

        # Decorated Griffin ruling example: base 3, prevent 1, double.
        mods = [{"kind": "prevent", "amount": 1}, {"kind": "double"}]
        self.assertEqual(apply_damage_modifiers_in_order(3, mods, order=[0, 1]), 4)
        self.assertEqual(apply_damage_modifiers_in_order(3, mods, order=[1, 0]), 5)

        # Two Bitter Feuds stack multiplicatively (x4).
        stacked = apply_damage_pipeline(
            3,
            target_kind="player",
            source_controller="p1",
            target_player="p2",
            feuds=(feud1, feud2),
        )
        self.assertEqual(stacked["damage_dealt"], 12)

    def test_enchanters_bane_self_target_and_sacrifice(self) -> None:
        bane = {"id": "eb-1", "controller": "p1", "type_line": "Enchantment", "mana_value": 2}
        self.assertTrue(must_target_self_enchanters_bane([bane], "eb-1", caster_seat="p1"))

        other = {"id": "enc-2", "controller": "p2", "type_line": "Enchantment", "mana_value": 5}
        hexproof_opp = {"id": "enc-3", "controller": "p2", "type_line": "Enchantment", "mana_value": 4, "hexproof": True}
        targets = legal_enchanters_bane_targets([bane, other, hexproof_opp], caster_seat="p1")
        self.assertEqual([t["id"] for t in targets], ["eb-1", "enc-2"])
        self.assertFalse(must_target_self_enchanters_bane([bane, other], "eb-1", caster_seat="p1"))

        # Damage source is the target enchantment itself, not Enchanter's Bane.
        dmg = resolve_enchanters_bane_trigger("eb-1", other, controller_sacrifices=False)
        self.assertEqual(dmg["status"], "dealt_damage")
        self.assertEqual(dmg["damage_source_id"], "enc-2")
        self.assertEqual(dmg["damage_dealt"], 5)
        self.assertEqual(dmg["target_controller"], "p2")

        sac = resolve_enchanters_bane_trigger("eb-1", other, controller_sacrifices=True)
        self.assertEqual(sac["status"], "sacrificed")
        self.assertEqual(sac["damage_dealt"], 0)

        fizz = resolve_enchanters_bane_trigger("eb-1", None)
        self.assertEqual(fizz["status"], "fizzled")

    def test_everlasting_torment_life_prevention_and_wither(self) -> None:
        self.assertEqual(apply_life_change_under_torment(10, 5), 10)
        self.assertEqual(apply_life_change_under_torment(10, -3), 7)
        self.assertEqual(set_life_total_under_torment(10, 20), 10)
        self.assertEqual(set_life_total_under_torment(20, 10), 10)
        self.assertEqual(can_pay_life_gain_cost(3), (False, "cant_gain_life"))
        self.assertEqual(
            apply_life_gain_replacement_under_torment(4),
            {"life_gained": 0, "replacement_triggered": False},
        )

        # Prevention (including protection) is ignored; redirection works; wither on creatures.
        res = resolve_damage_under_torment(
            4,
            target_kind="creature",
            prevention_amount=4,
            is_protection_prevention=True,
            redirect_to="c-other",
            torment_active=True,
        )
        self.assertEqual(res["damage_dealt"], 4)
        self.assertEqual(res["prevented"], 0)
        self.assertEqual(res["minus_one_counters"], 4)
        self.assertEqual(res["redirected_to"], "c-other")

        # Combined Bitter Feud + Everlasting Torment on a creature.
        feud = create_bitter_feud("bf-1", "p1", "p2", ("p1", "p2"))
        combo = apply_damage_pipeline(
            3,
            target_kind="creature",
            source_controller="p1",
            target_permanent_controller="p2",
            feuds=(feud,),
            prevention_amount=2,
            torment_active=True,
        )
        self.assertEqual(combo["damage_dealt"], 6)
        self.assertEqual(combo["prevented"], 0)
        self.assertEqual(combo["minus_one_counters"], 6)

    def test_flameblast_dragon_target_on_trigger_x_on_resolution(self) -> None:
        trig = trigger_flameblast_dragon("fd-1", "p1", {"id": "p2", "kind": "player"})
        self.assertTrue(trig.target_chosen_at_trigger)

        # Declined payment deals 0 damage.
        decl = resolve_flameblast_dragon_trigger(trig, pay_x=None)
        self.assertEqual(decl["status"], "declined")
        self.assertEqual(decl["damage_dealt"], 0)

        # Insufficient mana (missing {R}).
        no_red = resolve_flameblast_dragon_trigger(trig, pay_x=3, available_red=0, available_generic=5)
        self.assertEqual(no_red["status"], "insufficient_mana")

        # Paid {3}{R} deals 3 damage with no response window opened.
        paid = resolve_flameblast_dragon_trigger(trig, pay_x=3, available_red=2, available_generic=2)
        self.assertEqual(paid["status"], "resolved")
        self.assertEqual(paid["damage_dealt"], 3)
        self.assertEqual(paid["mana_paid"], "{3}{R}")
        self.assertFalse(paid["response_window_opened"])

        # Illegal target at resolution fizzles.
        fizz = resolve_flameblast_dragon_trigger(trig, target_still_legal=False, pay_x=2, available_red=3)
        self.assertEqual(fizz["status"], "fizzled")


if __name__ == "__main__":
    unittest.main()
