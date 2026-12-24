"""Tests for the ``p2-b31-chaos-wheel`` shared-mechanic card batch."""

from __future__ import annotations

import scenario_protocol_fixture as scenario
import random
import unittest

from quorune.haste import HASTE_KEYWORD
from quorune.hideaway_model import HIDEAWAY_DESTINATION, HIDEAWAY_PAIR
from quorune.rules.p2_b31_chaos_wheel import (
    DANCE_MAX_TOTAL_MANA_VALUE,
    FAMILY_CARDS,
    FAMILY_ID,
    FIGHT_RIGGING_HIDEAWAY_SELECTION,
    GOGO_COPY_EXCEPTION,
    GOGO_NAME,
    REUSED_OWNERS,
    FuriousRiseState,
    boompile_nonland_destroy_effect,
    can_activate_boompile,
    can_play_furious_rise_card,
    cast_from_dance_pool,
    cleanup_gogo_eot,
    dance_with_calamity_pile_key,
    extract_brain_view,
    fight_rigging_exiled_view,
    fight_rigging_hideaway_effect,
    gogo_copy_effect_descriptor,
    grant_fight_rigging_controller_view,
    is_legal_extract_brain_target,
    is_legal_gogo_target,
    play_furious_rise_card,
    resolve_boompile,
    resolve_dance_with_calamity,
    resolve_extract_brain,
    resolve_fight_rigging_combat_trigger,
    resolve_fight_rigging_hideaway_etb,
    resolve_furious_rise_trigger,
    resolve_gogo_combat_trigger,
    should_trigger_furious_rise,
)


class P2B31ChaosWheelTests(unittest.TestCase):
    def test_p2_b31_chaos_wheel_family_metadata_and_reused_owners(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b31-chaos-wheel")
        self.assertEqual(len(FAMILY_CARDS), 6)
        self.assertEqual(set(REUSED_OWNERS.keys()), set(FAMILY_CARDS))
        self.assertEqual(DANCE_MAX_TOTAL_MANA_VALUE, 13)
        self.assertEqual(FIGHT_RIGGING_HIDEAWAY_SELECTION.look_count, 5)
        self.assertTrue(FIGHT_RIGGING_HIDEAWAY_SELECTION.nonland)
        self.assertEqual(GOGO_COPY_EXCEPTION.name, GOGO_NAME)

    # ------------------------------------------------------------------
    # Boompile
    # ------------------------------------------------------------------
    def test_boompile_win_destroys_all_nonlands_including_self_spares_lands(self) -> None:
        self.assertEqual(can_activate_boompile(is_tapped=False), (True, None))
        self.assertEqual(can_activate_boompile(is_tapped=True), (False, "already_tapped"))
        self.assertEqual(can_activate_boompile(is_tapped=False, is_on_battlefield=False), (False, "not_on_battlefield"))

        permanents = [
            {"id": "boompile-1", "types": ("artifact",)},
            {"id": "land-1", "types": ("land",)},
            {"id": "manland-1", "types": ("land", "creature")},
            {"id": "indestr-1", "types": ("artifact", "creature"), "indestructible": True},
            {"id": "regen-1", "types": ("creature",), "regeneration_shield": True},
            {"id": "ench-1", "types": ("enchantment",)},
            {"id": "grave-1", "types": ("creature",), "zone": "graveyard"},
        ]
        res = resolve_boompile(
            "boompile-1",
            "p1",
            ("p1", "p2"),
            permanents,
            seed=42,
            instruction_key="bp-1",
            forced_face="heads",
        )
        self.assertTrue(res.won)
        self.assertTrue(res.source_destroyed)
        self.assertTrue(res.no_priority_window_between_flip_and_destroy)
        self.assertEqual(res.destroyed_ids, ("boompile-1", "ench-1"))
        self.assertEqual(res.spared_land_ids, ("land-1", "manland-1"))
        self.assertEqual(res.regenerated_ids, ("regen-1",))
        self.assertEqual(res.survived_nonland_ids, ("indestr-1", "regen-1"))
        self.assertEqual(res.effect_descriptor["op"], "destroy_all")
        self.assertEqual(boompile_nonland_destroy_effect()["op"], "destroy_all")

        # Deterministic replay hash
        res2 = resolve_boompile(
            "boompile-1",
            "p1",
            ("p1", "p2"),
            permanents,
            seed=42,
            instruction_key="bp-1",
            forced_face="heads",
        )
        self.assertEqual(res.replay_hash, res2.replay_hash)

    def test_boompile_loss_destroys_nothing(self) -> None:
        permanents = [{"id": "boompile-1", "types": ("artifact",)}, {"id": "c1", "types": ("creature",)}]
        res = resolve_boompile(
            "boompile-1",
            "p1",
            ("p1", "p2"),
            permanents,
            seed=42,
            instruction_key="bp-2",
            forced_face="tails",
        )
        self.assertFalse(res.won)
        self.assertFalse(res.source_destroyed)
        self.assertEqual(res.destroyed_ids, ())

        # Other player winning the flip also destroys nothing.
        other_win = resolve_boompile(
            "boompile-1",
            "p1",
            ("p1", "p2"),
            permanents,
            seed=42,
            instruction_key="bp-3",
            forced_winner="p2",
        )
        self.assertFalse(other_win.won)
        self.assertEqual(other_win.destroyed_ids, ())

    # ------------------------------------------------------------------
    # Dance with Calamity
    # ------------------------------------------------------------------
    def test_dance_with_calamity_pile_key_and_under_13_casts(self) -> None:
        key = dance_with_calamity_pile_key("obj-1", "obj-1@1", "p1")
        self.assertEqual(key.pile_id, "dance-with-calamity")

        library = [
            {"id": "bolt", "types": ("instant",), "mana_value": 2, "can_target_spell": True},
            {"id": "twincast", "types": ("instant",), "mana_value": 2, "can_target_spell": True},
            {"id": "bear", "types": ("creature",), "mana_value": 2},
            {"id": "aura", "types": ("enchantment",), "subtypes": ("Aura",), "mana_value": 3},
            {"id": "mtn", "types": ("land",), "mana_value": 0},
            {"id": "xspell", "types": ("sorcery",), "mana_cost": "{X}{R}", "mana_value": 1},
            {"id": "extra", "types": ("sorcery",), "mana_value": 3},
        ]
        # Exile all cards with deterministic RNG (total MV = 13).
        result = resolve_dance_with_calamity(
            "dwc-1",
            "p1",
            library,
            lambda exiled, mv: len(exiled) < len(library),
            rng=random.Random(1),
        )
        self.assertTrue(result.is_shuffle_event)
        self.assertEqual(result.total_mana_value, 13)
        self.assertTrue(result.may_cast_spells)
        self.assertNotIn("mtn", result.castable_card_ids)
        self.assertEqual(len(result.remaining_library), 0)

        # Twincast targeting Lightning Strike on stack succeeds.
        batch = scenario.accepted_action_without_message(self, cast_from_dance_pool,
            result,
            ["bolt", "twincast", "xspell"],
            x_choices={"xspell": 0},
            targets_by_card={"twincast": ["bolt"]},
        )
        self.assertEqual(batch.cast_order, ("bolt", "twincast", "xspell"))
        self.assertEqual(batch.x_values_used, {"xspell": 0})
        self.assertTrue(batch.ignores_card_type_timing)
        self.assertFalse(batch.permanent_spells_resolved_yet)
        self.assertFalse(batch.remaining_cards_castable_later)
        self.assertIn("mtn", batch.remaining_exile_ids)

        # Aura cannot target creature spell cast in same batch.
        aura_fail = scenario.rejected_action_without_message(self, cast_from_dance_pool,
            result,
            ["bear", "aura"],
            targets_by_card={"aura": ["bear"]},
        )
        self.assertEqual(aura_fail.error, "cannot_target_unresolved_permanent_spell")

        # X != 0, land cast, alternative cost, mandatory additional cost failures.
        self.assertEqual(cast_from_dance_pool(result, ["xspell"], x_choices={"xspell": 4}).error, "x_must_be_zero")
        self.assertEqual(cast_from_dance_pool(result, ["mtn"]).error, "cannot_cast_land")
        self.assertEqual(
            cast_from_dance_pool(result, ["bolt"], alternative_cost_cards=["bolt"]).error,
            "alternative_cost_forbidden",
        )
        self.assertEqual(
            cast_from_dance_pool(result, ["extra"], mandatory_additional_costs={"extra": "discard"}).error,
            "mandatory_additional_cost_unpaid",
        )

    def test_dance_with_calamity_over_13_locks_out_all_casts(self) -> None:
        library = [
            {"id": "big1", "types": ("creature",), "mana_value": 7},
            {"id": "big2", "types": ("creature",), "mana_value": 7},
        ]
        result = resolve_dance_with_calamity(
            "dwc-2",
            "p1",
            library,
            lambda exiled, mv: mv < 14,
            rng=random.Random(0),
        )
        self.assertEqual(result.total_mana_value, 14)
        self.assertFalse(result.may_cast_spells)
        self.assertEqual(result.castable_card_ids, frozenset())
        batch = scenario.rejected_action_without_message(self, cast_from_dance_pool, result, ["big1"])
        self.assertEqual(batch.error, "total_mana_value_exceeds_13")

    # ------------------------------------------------------------------
    # Extract Brain
    # ------------------------------------------------------------------
    def test_extract_brain_privacy_cast_and_limits(self) -> None:
        opp = {"seat": "p2"}
        self.assertEqual(is_legal_extract_brain_target(opp, caster_seat="p1"), (True, None))
        self.assertEqual(is_legal_extract_brain_target({"seat": "p1"}, caster_seat="p1"), (False, "target_must_be_opponent"))
        self.assertEqual(is_legal_extract_brain_target({"seat": "p2", "hexproof": True}, caster_seat="p1"), (False, "target_has_hexproof"))

        hand = [
            {"id": "h1", "types": ("sorcery",), "mana_value": 5},
            {"id": "h2", "types": ("land",), "mana_value": 0},
            {"id": "h3", "types": ("creature",), "mana_value": 4},
        ]
        res = resolve_extract_brain(
            "eb-1",
            "p1",
            opp,
            hand,
            x_value=2,
            opponent_chooser=lambda seat, cards, n: [str(cards[0]["id"]), str(cards[1]["id"])],
            caster_cast_choice="h1",
        )
        self.assertEqual(res.status, "resolved")
        self.assertEqual(res.cast_card_id, "h1")
        self.assertEqual([c["id"] for c in res.remaining_opponent_hand], ["h2", "h3"])

        # Privacy checks
        opp_view = extract_brain_view(res, "p2")
        self.assertEqual(opp_view["looked_at_card_ids"], ["h1", "h2"])
        self.assertEqual(opp_view["unchosen_hand_card_ids"], ["h3"])

        caster_view = extract_brain_view(res, "p1")
        self.assertEqual(caster_view["looked_at_card_ids"], ["h1", "h2"])
        self.assertNotIn("unchosen_hand_card_ids", caster_view)

        spectator_view = extract_brain_view(res, "p3")
        self.assertEqual(spectator_view["chosen_count"], 2)
        self.assertNotIn("looked_at_card_ids", spectator_view)
        self.assertNotIn("unchosen_hand_card_ids", spectator_view)

        # X greater than hand size clamps to hand size.
        res_all = resolve_extract_brain(
            "eb-2",
            "p1",
            opp,
            hand,
            x_value=10,
            opponent_chooser=lambda seat, cards, n: [str(c["id"]) for c in cards],
            caster_cast_choice="h2",  # cannot cast land
        )
        self.assertIsNone(res_all.cast_card_id)
        self.assertEqual(res_all.cast_error, "cannot_cast_land")
        self.assertEqual(len(res_all.looked_at_cards), 3)

        # Fizzled target
        fizz = resolve_extract_brain(
            "eb-3",
            "p1",
            {"seat": "p2", "shroud": True},
            hand,
            x_value=2,
            opponent_chooser=lambda seat, cards, n: [],
        )
        self.assertEqual(fizz.status, "fizzled:target_has_shroud")
        self.assertEqual(fizz.looked_at_cards, ())

    # ------------------------------------------------------------------
    # Fight Rigging
    # ------------------------------------------------------------------
    def test_fight_rigging_hideaway_5_view_grant_and_power_7_play(self) -> None:
        eff = fight_rigging_hideaway_effect()
        self.assertEqual(eff["look_count"], 5)
        self.assertEqual(eff["selected_destination"], HIDEAWAY_DESTINATION)
        self.assertTrue(eff["nonland_source"])

        lib = [{"id": f"c{i}", "types": ("sorcery",) if i != 2 else ("land",)} for i in range(7)]
        new_lib, state, is_shuffle = resolve_fight_rigging_hideaway_etb(
            "fr-1@1",
            "p1",
            lib,
            chooser=lambda looked: "c1",
            rng=random.Random(7),
        )
        self.assertFalse(is_shuffle)
        self.assertEqual(state.ability_pair, HIDEAWAY_PAIR)
        self.assertEqual(len(new_lib), 6)
        # First 2 cards of new_lib are the unlooked tail (c5, c6).
        self.assertEqual([c["id"] for c in new_lib[:2]], ["c5", "c6"])
        # Privacy: controller sees card, opponent sees face-down only until controlling it.
        self.assertEqual(fight_rigging_exiled_view(state, "p1")["id"], "c1")
        self.assertEqual(fight_rigging_exiled_view(state, "p2"), {"face_down": True, "linked_to": "fr-1@1"})

        shared = grant_fight_rigging_controller_view(state, "p2")
        self.assertEqual(fight_rigging_exiled_view(shared, "p1")["id"], "c1")
        self.assertEqual(fight_rigging_exiled_view(shared, "p2")["id"], "c1")
        self.assertEqual(fight_rigging_exiled_view(shared, "p3"), {"face_down": True, "linked_to": "fr-1@1"})

        # Power 6 creature gets +1/+1 counter -> power 7 -> plays exiled spell free!
        creatures = [{"id": "dork", "controller": "p1", "types": ("creature",), "power": 6, "toughness": 6}]
        res = resolve_fight_rigging_combat_trigger(
            "fr-1@1",
            "p1",
            "dork",
            creatures,
            state,
            play_exiled=True,
        )
        self.assertEqual(res.status, "resolved")
        self.assertTrue(res.counter_added)
        self.assertTrue(res.controls_power_7_or_greater)
        self.assertEqual(res.played_card_id, "c1")
        self.assertEqual(res.played_as, "spell")
        self.assertIsNone(res.hideaway_state.exiled_card)

        # Illegal target fizzles (no counter, no play).
        fizz = resolve_fight_rigging_combat_trigger(
            "fr-1@1",
            "p1",
            "dork",
            [{"id": "dork", "controller": "p2", "types": ("creature",), "power": 10}],
            state,
            play_exiled=True,
        )
        self.assertEqual(fizz.status, "fizzled:target_not_controlled")
        self.assertFalse(fizz.counter_added)
        self.assertIsNone(fizz.played_card_id)

        # Flickered source logical_object_id breaks hideaway link.
        stale = resolve_fight_rigging_combat_trigger(
            "fr-1@2",
            "p1",
            "dork",
            creatures,
            state,
            play_exiled=True,
        )
        self.assertEqual(stale.play_error, "stale_hideaway_link")

        # Hideaway land respects land plays available.
        _, land_state, _ = resolve_fight_rigging_hideaway_etb(
            "fr-2@1", "p1", lib, chooser=lambda looked: "c2", rng=random.Random(3)
        )
        no_land_play = resolve_fight_rigging_combat_trigger(
            "fr-2@1", "p1", "dork", creatures, land_state, play_exiled=True, land_plays_available=0
        )
        self.assertEqual(no_land_play.play_error, "no_land_plays_available")
        ok_land_play = resolve_fight_rigging_combat_trigger(
            "fr-2@1", "p1", "dork", creatures, land_state, play_exiled=True, land_plays_available=1
        )
        self.assertEqual((ok_land_play.played_card_id, ok_land_play.played_as, ok_land_play.remaining_land_plays), ("c2", "land", 0))

    # ------------------------------------------------------------------
    # Furious Rise
    # ------------------------------------------------------------------
    def test_furious_rise_intervening_if_replacement_and_persistence(self) -> None:
        big = [{"id": "ogre", "controller": "p1", "types": ("creature",), "power": 4}]
        small = [{"id": "goblin", "controller": "p1", "types": ("creature",), "power": 2}]
        self.assertEqual(
            should_trigger_furious_rise(step="end_step", active_seat="p1", controller_seat="p1", controlled_creatures=big),
            (True, None),
        )
        self.assertEqual(
            should_trigger_furious_rise(step="end_step", active_seat="p1", controller_seat="p1", controlled_creatures=small),
            (False, "no_creature_power_4_or_greater"),
        )
        self.assertEqual(
            should_trigger_furious_rise(step="end_step", active_seat="p2", controller_seat="p1", controlled_creatures=big),
            (False, "not_controllers_turn"),
        )

        lib = [
            {"id": "sorc1", "types": ("sorcery",)},
            {"id": "land1", "types": ("land",)},
        ]
        state0 = FuriousRiseState(source_logical_object_id="rise@1", controller_seat="p1")
        # Condition fails on resolution -> no effect.
        lib_unchanged, state_noop, status_noop = resolve_furious_rise_trigger(state0, lib, small)
        self.assertEqual(status_noop, "no_effect_condition_unmet")
        self.assertEqual(len(lib_unchanged), 2)

        # Exile first card (even with two 4+ creatures, only 1 card is exiled).
        two_big = big + [{"id": "beast", "controller": "p1", "types": ("creature",), "power": 5}]
        lib1, state1, status1 = resolve_furious_rise_trigger(state0, lib, two_big)
        self.assertEqual(status1, "exiled")
        self.assertEqual(len(lib1), 1)
        self.assertEqual(state1.current_playable_card["id"], "sorc1")

        # Permission persists if Furious Rise leaves the battlefield, but timing is normal!
        self.assertEqual(
            can_play_furious_rise_card(
                state1,
                card_id="sorc1",
                is_instant_speed=False,
                is_main_phase=False,
                stack_is_empty=True,
                is_active_player=True,
                source_on_battlefield=False,
            ),
            (False, "illegal_sorcery_timing"),
        )
        self.assertEqual(
            can_play_furious_rise_card(
                state1,
                card_id="sorc1",
                is_instant_speed=False,
                is_main_phase=True,
                stack_is_empty=True,
                is_active_player=True,
                source_on_battlefield=False,
            ),
            (True, None),
        )

        # Failed re-trigger does NOT revoke sorc1 permission.
        _, state1_keep, _ = resolve_furious_rise_trigger(state1, lib1, small)
        self.assertEqual(state1_keep.current_playable_card["id"], "sorc1")

        # Exiling land1 revokes sorc1.
        lib2, state2, _ = resolve_furious_rise_trigger(state1, lib1, big)
        self.assertEqual(len(lib2), 0)
        self.assertEqual(state2.last_revoked_card_id, "sorc1")
        self.assertEqual(
            can_play_furious_rise_card(
                state2,
                card_id="sorc1",
                is_main_phase=True,
                stack_is_empty=True,
                is_active_player=True,
            ),
            (False, "not_current_playable_card"),
        )
        # Playing land1 requires available land play and consumes it.
        _, played_ok, _, rem_lands = play_furious_rise_card(
            state2,
            "land1",
            is_main_phase=True,
            stack_is_empty=True,
            is_active_player=True,
            land_plays_available=1,
        )
        self.assertTrue(played_ok)
        self.assertEqual(rem_lands, 0)

    # ------------------------------------------------------------------
    # Gogo, Mysterious Mime
    # ------------------------------------------------------------------
    def test_gogo_copies_legendary_without_legend_rule_and_cleans_up(self) -> None:
        desc = gogo_copy_effect_descriptor()
        self.assertEqual(desc["copy_exception"]["name"], GOGO_NAME)
        self.assertEqual(desc["granted_keyword_eot"], HASTE_KEYWORD)

        gogo = {
            "id": "gogo-1",
            "name": GOGO_NAME,
            "controller": "p1",
            "types": ("creature",),
            "subtypes": ("Wizard",),
            "is_legendary": True,
            "power": 2,
            "toughness": 2,
            "mana_cost": "{3}{R}",
            "mana_value": 4,
            "tapped": False,
        }
        self.assertEqual(is_legal_gogo_target(gogo, gogo, controller_seat="p1"), (False, "cannot_target_self"))

        # Target is a legendary creature with non-copy pump (+3/+3) and counters — copy ignores non-copy mods!
        legend = {
            "id": "leg-1",
            "name": "Krenko, Mob Boss",
            "controller": "p1",
            "types": ("creature",),
            "subtypes": ("Goblin", "Warrior"),
            "is_legendary": True,
            "power": 3,
            "toughness": 3,
            "mana_cost": "{X}{R}{R}",
            "mana_value": 2,
            "tapped": True,
            "power_bonus": 3,
            "counters": {"+1/+1": 2},
            "printed_characteristics": {
                "name": "Krenko, Mob Boss",
                "mana_cost": "{X}{R}{R}",
                "mana_value": 2,
                "type_line": "Legendary Creature — Goblin Warrior",
                "types": ("creature",),
                "subtypes": ("Goblin", "Warrior"),
                "colors": ("R",),
                "power": 3,
                "toughness": 3,
                "keywords": (),
                "is_legendary": True,
            },
        }
        res = resolve_gogo_combat_trigger(gogo, legend, controller_seat="p1", accept=True)
        self.assertEqual(res.status, "copied")
        self.assertFalse(res.legend_rule_applies)
        self.assertEqual(res.gogo_state["name"], GOGO_NAME)
        self.assertTrue(res.gogo_state["is_legendary"])
        self.assertTrue(res.gogo_state["x_value_as_zero"])
        # Gogo didn't copy tapped or counters or non-copy +3/+3 bonus!
        self.assertFalse(res.gogo_state["tapped"])
        self.assertNotIn("counters", res.gogo_state)
        self.assertEqual(res.gogo_state["power"], 3)
        self.assertEqual(res.gogo_state["power_bonus"], 2)
        self.assertEqual(res.target_state["power_bonus"], 5)
        self.assertIn(HASTE_KEYWORD, res.gogo_state["temp_keywords_eot"])
        self.assertIn(HASTE_KEYWORD, res.target_state["temp_keywords_eot"])
        self.assertTrue(res.gogo_state["attack_requirements_eot"])
        self.assertTrue(res.target_state["attack_requirements_eot"])

        # Declining does nothing.
        declined = resolve_gogo_combat_trigger(gogo, legend, controller_seat="p1", accept=False)
        self.assertEqual(declined.status, "declined")
        self.assertEqual(declined.gogo_state["power"], 2)
        self.assertEqual(declined.gogo_state.get("power_bonus", 0), 0)

        # End-of-turn cleanup reverts Gogo and strips bonuses from both while preserving combat tap.
        attacked_gogo = dict(res.gogo_state)
        attacked_gogo["tapped"] = True
        restored_gogo, restored_target = cleanup_gogo_eot(attacked_gogo, res.target_state)
        self.assertEqual(restored_gogo["power"], 2)
        self.assertEqual(restored_gogo["name"], GOGO_NAME)
        self.assertTrue(restored_gogo["tapped"])
        self.assertEqual(restored_target["power_bonus"], 3)
        self.assertNotIn(HASTE_KEYWORD, restored_target["temp_keywords_eot"])
        self.assertEqual(restored_target["attack_requirements_eot"], [])

    def test_gogo_copies_transitive_copy_values(self) -> None:
        gogo = {"id": "g1", "name": GOGO_NAME, "controller": "p1", "types": ("creature",), "power": 2, "toughness": 2}
        clone = {
            "id": "clone-1",
            "name": "Shivan Dragon",
            "controller": "p1",
            "types": ("creature",),
            "power": 5,
            "toughness": 5,
            "copy_of_values": {
                "name": "Shivan Dragon",
                "mana_cost": "{4}{R}{R}",
                "mana_value": 6,
                "type_line": "Creature — Dragon",
                "types": ("creature",),
                "subtypes": ("Dragon",),
                "colors": ("R",),
                "power": 5,
                "toughness": 5,
                "keywords": ("flying",),
                "is_legendary": False,
            },
        }
        res = resolve_gogo_combat_trigger(gogo, clone, controller_seat="p1", accept=True)
        self.assertEqual(res.gogo_state["name"], GOGO_NAME)
        self.assertEqual(res.gogo_state["power"], 5)
        self.assertEqual(res.gogo_state["keywords"], ("flying",))


if __name__ == "__main__":
    unittest.main()
