from __future__ import annotations

import unittest

from quorune.rules.p2_b48 import (
    FAMILY_CARDS,
    FAMILY_ID,
    WRECK_AND_REBUILD_MANA_VALUE,
    XYRIS_SNAKE_TOKEN_DEFINITION,
    activate_yuna_grand_summon,
    can_activate_ability_under_prison_term,
    can_activate_yuffie_ninjutsu,
    can_attach_equipment_to_yuffie,
    can_cast_wreck_and_rebuild_flashback,
    consume_yuna_creature_cast_bonus,
    is_valid_wreck_and_rebuild_target,
    is_valid_yuffie_artifact_target,
    power_matches_parity,
    prison_term_restrictions,
    resolve_court_hussar_look_etb,
    resolve_court_hussar_sacrifice_etb,
    resolve_prison_term_etb_move,
    resolve_wreck_and_rebuild,
    resolve_xyris_combat_damage_trigger,
    resolve_yuffie_etb,
    resolve_yuffie_ninjutsu,
    resolve_yuna_death_trigger,
    resolve_zimones_hypothesis,
    should_xyris_trigger_on_draw,
    state_replay_hash,
    wreck_and_rebuild_leave_stack_zone,
    wreck_and_rebuild_total_cost,
    yuffie_control_effect_active,
)


class P2B48Tests(unittest.TestCase):
    def test_p2_b48_family_metadata(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b48")
        self.assertEqual(
            FAMILY_CARDS,
            (
                "Wreck and Rebuild",
                "Xyris, the Writhing Storm",
                "Yuffie, Materia Hunter",
                "Yuna, Grand Summoner",
                "Zimone's Hypothesis",
                "Court Hussar",
                "Prison Term",
            ),
        )

    # ------------------------------------------------------------------
    # Wreck and Rebuild
    # ------------------------------------------------------------------

    def test_wreck_and_rebuild_flashback_timing_and_cost(self) -> None:
        self.assertTrue(
            can_cast_wreck_and_rebuild_flashback(
                zone="graveyard",
                is_active_player=True,
                is_main_phase=True,
                stack_empty=True,
            )
        )
        self.assertFalse(
            can_cast_wreck_and_rebuild_flashback(
                zone="graveyard",
                is_active_player=False,
                is_main_phase=True,
                stack_empty=True,
            )
        )
        self.assertFalse(
            can_cast_wreck_and_rebuild_flashback(
                zone="hand",
                is_active_player=True,
                is_main_phase=True,
                stack_empty=True,
            )
        )
        self.assertTrue(
            can_cast_wreck_and_rebuild_flashback(
                zone="graveyard",
                is_active_player=False,
                is_main_phase=False,
                stack_empty=False,
                has_sorcery_flash=True,
            )
        )

        cost = wreck_and_rebuild_total_cost(
            use_flashback=True,
            cost_increases=1,
            cost_reductions=2,
        )
        self.assertEqual(cost["base_cost"], "{3}{R}{G}")
        self.assertEqual(cost["total_cost"], "{2}{R}{G}")
        self.assertEqual(cost["mana_value"], WRECK_AND_REBUILD_MANA_VALUE)

        self.assertEqual(
            wreck_and_rebuild_leave_stack_zone(use_flashback=True, leave_reason="resolved"),
            "exile",
        )
        self.assertEqual(
            wreck_and_rebuild_leave_stack_zone(use_flashback=True, leave_reason="countered"),
            "exile",
        )
        self.assertEqual(
            wreck_and_rebuild_leave_stack_zone(use_flashback=False, leave_reason="resolved"),
            "graveyard",
        )

    def test_wreck_and_rebuild_destroy_mode(self) -> None:
        artifact = {"ref": "a1", "zone": "battlefield", "type_line": "Artifact"}
        creature = {"ref": "c1", "zone": "battlefield", "type_line": "Creature — Bear"}
        indestructible = {
            "ref": "e1",
            "zone": "battlefield",
            "type_line": "Enchantment",
            "keywords": ["Indestructible"],
        }
        self.assertTrue(is_valid_wreck_and_rebuild_target(artifact))
        self.assertFalse(is_valid_wreck_and_rebuild_target(creature))

        res = resolve_wreck_and_rebuild(
            source_ref="wr1",
            caster_seat="p1",
            mode="destroy_artifact_or_enchantment",
            target_permanent=artifact,
            use_flashback=True,
        )
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["destroyed_ref"], "a1")
        self.assertEqual(res["destination_zone"], "exile")

        res_ind = resolve_wreck_and_rebuild(
            source_ref="wr2",
            caster_seat="p1",
            mode="destroy_artifact_or_enchantment",
            target_permanent=indestructible,
        )
        self.assertIsNone(res_ind["destroyed_ref"])
        self.assertTrue(res_ind["prevented_by_indestructible"])

        res_fizzle = resolve_wreck_and_rebuild(
            source_ref="wr3",
            caster_seat="p1",
            mode="destroy_artifact_or_enchantment",
            target_permanent=creature,
        )
        self.assertTrue(res_fizzle["fizzled"])

    def test_wreck_and_rebuild_mill_and_return_land(self) -> None:
        library = [
            {"ref": "l1", "type_line": "Creature — Elf"},
            {"ref": "l2", "type_line": "Basic Land — Forest"},
            {"ref": "l3", "type_line": "Instant"},
            {"ref": "l4", "type_line": "Artifact"},
            {"ref": "l5", "type_line": "Sorcery"},
            {"ref": "l6", "type_line": "Land"},
        ]
        res = resolve_wreck_and_rebuild(
            source_ref="wr4",
            caster_seat="p1",
            mode="mill_five_return_land",
            library=library,
            graveyard=[{"ref": "g0", "type_line": "Instant"}],
            chosen_land_ref="l2",
        )
        self.assertEqual(res["milled_refs"], ["l1", "l2", "l3", "l4", "l5"])
        self.assertEqual(len(res["remaining_library"]), 1)
        self.assertEqual(res["returned_land"]["ref"], "l2")
        self.assertTrue(res["returned_land"]["tapped"])
        self.assertEqual(res["returned_land"]["zone"], "battlefield")
        self.assertNotIn("l2", [c["ref"] for c in res["graveyard"]])

        with self.assertRaises(ValueError):
            resolve_wreck_and_rebuild(
                source_ref="wr5",
                caster_seat="p1",
                mode="mill_five_return_land",
                library=library,
                chosen_land_ref="l1",  # not a land
            )

    # ------------------------------------------------------------------
    # Xyris, the Writhing Storm
    # ------------------------------------------------------------------

    def test_xyris_draw_trigger_conditions(self) -> None:
        # Opponent's first draw in their own draw step is skipped.
        self.assertFalse(
            should_xyris_trigger_on_draw(
                xyris_controller="p1",
                drawing_player="p2",
                is_actual_draw=True,
                is_drawing_players_draw_step=True,
                draws_already_in_this_draw_step=0,
            )
        )
        # Opponent's second draw in their own draw step triggers.
        self.assertTrue(
            should_xyris_trigger_on_draw(
                xyris_controller="p1",
                drawing_player="p2",
                is_actual_draw=True,
                is_drawing_players_draw_step=True,
                draws_already_in_this_draw_step=1,
            )
        )
        # Putting card into hand without "draw" does not trigger.
        self.assertFalse(
            should_xyris_trigger_on_draw(
                xyris_controller="p1",
                drawing_player="p2",
                is_actual_draw=False,
                is_drawing_players_draw_step=False,
                draws_already_in_this_draw_step=0,
            )
        )
        # Controller's own draw does not trigger.
        self.assertFalse(
            should_xyris_trigger_on_draw(
                xyris_controller="p1",
                drawing_player="p1",
                is_actual_draw=True,
                is_drawing_players_draw_step=False,
                draws_already_in_this_draw_step=0,
            )
        )

    def test_xyris_combat_damage_rulings(self) -> None:
        normal = resolve_xyris_combat_damage_trigger(
            source_ref="x1",
            xyris_controller="p1",
            damaged_player="p2",
            damage=3,
            controller_library_size=10,
            damaged_player_library_size=10,
            damaged_player_life_after_damage=17,
        )
        self.assertEqual(normal["controller_draws"], 3)
        self.assertEqual(normal["opponent_draws"], 3)
        self.assertEqual(normal["snake_tokens_created"], 3)
        self.assertEqual(normal["token"], XYRIS_SNAKE_TOKEN_DEFINITION)
        self.assertEqual(normal["game_result"], "ongoing")

        # Lethal combat damage kills opponent before draw trigger resolves.
        lethal = resolve_xyris_combat_damage_trigger(
            source_ref="x2",
            xyris_controller="p1",
            damaged_player="p2",
            damage=3,
            controller_library_size=1,
            damaged_player_library_size=1,
            damaged_player_life_after_damage=0,
            other_players_remaining=0,
        )
        self.assertFalse(lethal["resolved"])
        self.assertEqual(lethal["controller_draws"], 0)
        self.assertEqual(lethal["game_result"], "controller_wins")

        # Simultaneous deck-out is a draw with no other players remaining.
        simultaneous = resolve_xyris_combat_damage_trigger(
            source_ref="x3",
            xyris_controller="p1",
            damaged_player="p2",
            damage=3,
            controller_library_size=1,
            damaged_player_library_size=2,
            damaged_player_life_after_damage=10,
            other_players_remaining=0,
        )
        self.assertEqual(simultaneous["losing_players"], ["p1", "p2"])
        self.assertEqual(simultaneous["game_result"], "draw")

    # ------------------------------------------------------------------
    # Yuffie, Materia Hunter
    # ------------------------------------------------------------------

    def test_yuffie_ninjutsu_rules(self) -> None:
        self.assertFalse(
            can_activate_yuffie_ninjutsu(
                zone="hand",
                combat_step="declare_attackers",
                attacker_is_unblocked=True,
                attacker_controller="p1",
                activating_player="p1",
            )
        )
        self.assertTrue(
            can_activate_yuffie_ninjutsu(
                zone="hand",
                combat_step="declare_blockers",
                attacker_is_unblocked=True,
                attacker_controller="p1",
                activating_player="p1",
            )
        )
        self.assertTrue(
            can_activate_yuffie_ninjutsu(
                zone="hand",
                combat_step="first_strike_combat_damage",
                attacker_is_unblocked=True,
                attacker_controller="p1",
                activating_player="p1",
            )
        )

        # Leaves hand before resolution -> does not enter.
        missed = resolve_yuffie_ninjutsu(
            yuffie_ref="yf1",
            activating_player="p1",
            still_in_hand=False,
            returned_attacker_ref="atk1",
            attacking_target_ref="p2",
            combat_step="declare_blockers",
        )
        self.assertFalse(missed["entered"])

        entered = resolve_yuffie_ninjutsu(
            yuffie_ref="yf2",
            activating_player="p1",
            still_in_hand=True,
            returned_attacker_ref="atk1",
            attacking_target_ref="pw1",
            combat_step="first_strike_combat_damage",
        )
        self.assertTrue(entered["entered"])
        self.assertTrue(entered["tapped"])
        self.assertTrue(entered["attacking"])
        self.assertFalse(entered["declared_as_attacker"])
        self.assertEqual(entered["attacking_target_ref"], "pw1")
        self.assertTrue(entered["deals_regular_combat_damage"])

    def test_yuffie_etb_theft_and_equipment_attach(self) -> None:
        eq = {
            "ref": "eq1",
            "zone": "battlefield",
            "type_line": "Artifact — Equipment",
            "controller": "p2",
        }
        art_creature = {"ref": "ac1", "zone": "battlefield", "type_line": "Artifact Creature"}
        self.assertTrue(is_valid_yuffie_artifact_target(eq))
        self.assertFalse(is_valid_yuffie_artifact_target(art_creature))

        # Fizzling target prevents attaching any equipment.
        fizzled = resolve_yuffie_etb(
            yuffie_ref="yf1",
            yuffie_controller="p1",
            yuffie_on_battlefield=True,
            yuffie_current_controller="p1",
            target_artifact=art_creature,
            chosen_equipment={"ref": "eq2", "zone": "battlefield", "type_line": "Artifact — Equipment", "controller": "p1"},
        )
        self.assertTrue(fizzled["fizzled"])
        self.assertIsNone(fizzled["attached_equipment_ref"])

        # Losing control of Yuffie before resolution prevents gaining control of artifact.
        lost_ctrl = resolve_yuffie_etb(
            yuffie_ref="yf1",
            yuffie_controller="p1",
            yuffie_on_battlefield=True,
            yuffie_current_controller="p2",
            target_artifact=eq,
        )
        self.assertFalse(lost_ctrl["fizzled"])
        self.assertIsNone(lost_ctrl["gained_control_ref"])

        # Stealing an Equipment allows attaching that newly stolen Equipment to Yuffie.
        stolen = resolve_yuffie_etb(
            yuffie_ref="yf1",
            yuffie_controller="p1",
            yuffie_on_battlefield=True,
            yuffie_current_controller="p1",
            target_artifact=eq,
            chosen_equipment=eq,
        )
        self.assertEqual(stolen["gained_control_ref"], "eq1")
        self.assertEqual(stolen["attached_equipment_ref"], "eq1")
        self.assertFalse(
            can_attach_equipment_to_yuffie(
                {"ref": "eq3", "zone": "battlefield", "type_line": "Artifact — Equipment", "controller": "p1"},
                yuffie_controller="p1",
                yuffie_protected_from=["artifacts"],
            )
        )
        self.assertFalse(
            yuffie_control_effect_active(
                original_controller="p1",
                yuffie_on_battlefield=False,
                yuffie_current_controller="p1",
            )
        )

    # ------------------------------------------------------------------
    # Yuna, Grand Summoner
    # ------------------------------------------------------------------

    def test_yuna_grand_summon_and_death_trigger(self) -> None:
        act1 = activate_yuna_grand_summon(
            controller="p1",
            chosen_color="g",
            is_tapped=False,
            has_summoning_sickness=False,
        )
        self.assertEqual(act1["mana_added"], {"G": 1})
        self.assertEqual(act1["pending_creature_counters"], 2)

        act2 = activate_yuna_grand_summon(
            controller="p1",
            chosen_color="u",
            is_tapped=False,
            has_summoning_sickness=False,
            existing_pending_bonus=act1["pending_creature_counters"],
        )
        self.assertEqual(act2["pending_creature_counters"], 4)

        # Noncreature spell does not consume the delayed bonus.
        added, rem = consume_yuna_creature_cast_bonus(
            spell_types=["instant"],
            pending_creature_counters=act2["pending_creature_counters"],
        )
        self.assertEqual((added, rem), (0, 4))

        added, rem = consume_yuna_creature_cast_bonus(
            spell_types=["creature"],
            pending_creature_counters=rem,
        )
        self.assertEqual((added, rem), (4, 0))

        # Death trigger counts ALL counters, not just +1/+1 counters.
        dying = {
            "ref": "perm1",
            "controller": "p1",
            "from_zone": "battlefield",
            "to_zone": "graveyard",
            "counters": {"+1/+1": 2, "shield": 1, "stun": 2},
        }
        target = {"ref": "cr1", "zone": "battlefield", "type_line": "Creature — Bird"}
        death_res = resolve_yuna_death_trigger(
            yuna_ref="yuna1",
            yuna_controller="p1",
            dying_permanent=dying,
            target_creature=target,
        )
        self.assertTrue(death_res["triggered"])
        self.assertEqual(death_res["counters_added"], 5)
        self.assertEqual(death_res["counter_type"], "+1/+1")

        # Yuna herself dying does not trigger ("another permanent").
        self_die = resolve_yuna_death_trigger(
            yuna_ref="yuna1",
            yuna_controller="p1",
            dying_permanent={**dying, "ref": "yuna1"},
            target_creature=target,
        )
        self.assertFalse(self_die["triggered"])

    # ------------------------------------------------------------------
    # Zimone's Hypothesis
    # ------------------------------------------------------------------

    def test_zimones_hypothesis_parity_and_non_targeting(self) -> None:
        self.assertTrue(power_matches_parity(0, "even"))
        self.assertTrue(power_matches_parity(-2, "even"))
        self.assertTrue(power_matches_parity(-1, "odd"))
        self.assertFalse(power_matches_parity(0, "odd"))

        creatures = [
            {"ref": "c0", "power": 0, "owner": "p1", "controller": "p2"},
            {"ref": "c2", "power": 2, "owner": "p1", "controller": "p1", "hexproof": True},
            {"ref": "c3", "power": 3, "owner": "p2", "controller": "p2"},
        ]
        # Putting the +1/+1 counter on c2 (hexproof allowed!) shifts its power from 2 to 3 (odd).
        res = resolve_zimones_hypothesis(
            source_ref="zh1",
            creatures=creatures,
            chosen_parity="even",
            counter_creature_ref="c2",
        )
        self.assertFalse(res["priority_window_after_choice"])
        self.assertEqual(res["counter_applied_to"], "c2")
        self.assertEqual(res["bounced_refs"], ["c0"])
        self.assertEqual(res["bounced"][0]["destination_owner"], "p1")
        self.assertEqual(res["remaining_refs"], ["c2", "c3"])

    # ------------------------------------------------------------------
    # Court Hussar
    # ------------------------------------------------------------------

    def test_court_hussar_look_and_sacrifice_etb(self) -> None:
        library = [
            {"ref": "k1"},
            {"ref": "k2"},
            {"ref": "k3"},
            {"ref": "k4"},
        ]
        res = resolve_court_hussar_look_etb(
            source_ref="ch1",
            library=library,
            hand_choice_ref="k2",
            bottom_order_refs=("k3", "k1"),
        )
        self.assertEqual(res["put_into_hand"]["ref"], "k2")
        self.assertEqual([c["ref"] for c in res["library"]], ["k4", "k3", "k1"])

        # Reanimated / blinked -> sacrificed.
        self.assertTrue(
            resolve_court_hussar_sacrifice_etb(
                source_ref="ch1", was_cast=False, white_mana_spent=0
            )["sacrificed"]
        )
        # Cast without {W} -> sacrificed.
        self.assertTrue(
            resolve_court_hussar_sacrifice_etb(
                source_ref="ch1", was_cast=True, white_mana_spent=0
            )["sacrificed"]
        )
        # Cast with {W} -> kept.
        self.assertTrue(
            resolve_court_hussar_sacrifice_etb(
                source_ref="ch1", was_cast=True, white_mana_spent=1
            )["kept"]
        )

    # ------------------------------------------------------------------
    # Prison Term
    # ------------------------------------------------------------------

    def test_prison_term_restrictions_and_etb_move(self) -> None:
        restr = prison_term_restrictions("cr1")
        self.assertFalse(restr["can_attack"])
        self.assertFalse(restr["can_block"])
        self.assertFalse(restr["can_activate_abilities"])
        self.assertFalse(restr["can_activate_mana_abilities"])
        self.assertTrue(restr["triggered_abilities_work"])

        self.assertFalse(
            can_activate_ability_under_prison_term(
                is_enchanted_by_prison_term=True,
                ability_text="{T}: Add {G}.",
            )
        )
        self.assertTrue(
            can_activate_ability_under_prison_term(
                is_enchanted_by_prison_term=True,
                ability_text="Whenever this creature becomes tapped, gain 1 life.",
            )
        )

        # Cannot trigger if Prison Term is not on battlefield.
        not_bf = resolve_prison_term_etb_move(
            aura_ref="pt1",
            aura_controller="p1",
            aura_on_battlefield=False,
            current_enchanted_ref=None,
            entering_permanent={"ref": "op1", "type_line": "Creature", "controller": "p2"},
        )
        self.assertFalse(not_bf["triggered"])

        # Can move onto opponent's creature even with hexproof/shroud.
        moved = resolve_prison_term_etb_move(
            aura_ref="pt1",
            aura_controller="p1",
            aura_on_battlefield=True,
            current_enchanted_ref="old1",
            entering_permanent={
                "ref": "op1",
                "type_line": "Creature — Troll",
                "controller": "p2",
                "hexproof": True,
            },
            move_aura=True,
        )
        self.assertTrue(moved["moved"])
        self.assertEqual(moved["enchanted_ref"], "op1")

        # Protection from white blocks attachment.
        prot = resolve_prison_term_etb_move(
            aura_ref="pt1",
            aura_controller="p1",
            aura_on_battlefield=True,
            current_enchanted_ref="old1",
            entering_permanent={
                "ref": "op2",
                "type_line": "Creature — Knight",
                "controller": "p2",
                "protected_from": ["white"],
            },
            move_aura=True,
        )
        self.assertFalse(prot["moved"])
        self.assertEqual(prot["enchanted_ref"], "old1")

    def test_state_replay_hash_deterministic(self) -> None:
        payload = {"cards": list(FAMILY_CARDS), "family": FAMILY_ID}
        self.assertEqual(state_replay_hash(payload), state_replay_hash(dict(payload)))


if __name__ == "__main__":
    unittest.main()
