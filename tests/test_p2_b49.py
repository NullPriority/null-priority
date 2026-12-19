"""Tests for the ``p2-b49`` batch."""
from __future__ import annotations

import unittest

from quorune.rules.p2_b49 import (
    ACORN_SQUIRREL_TOKEN_DEFINITION,
    FAMILY_CARDS,
    FAMILY_ID,
    AbstractPerformanceState,
    abstract_performance_public_view,
    aces_bat_equip_cost,
    aces_bat_stats_and_keywords,
    can_cast_from_graveyard_via_sarcophagus,
    has_cycling_ability,
    is_valid_doctors_companion_partner,
    resolve_aberrant_return,
    resolve_abstract_performance,
    resolve_ace_nitro9,
    resolve_acolyte_hybrid_attack,
    resolve_acorn_catapult,
    sarcophagus_graveyard_replacement,
    split_abstract_performance_piles,
    state_replay_hash,
    validate_aberrant_return_targets,
    validate_dalek_block_assignment,
)


class P2B49Tests(unittest.TestCase):
    def test_p2_b49_family_metadata(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b49")
        self.assertEqual(
            FAMILY_CARDS,
            (
                "Abandoned Sarcophagus",
                "Aberrant Return",
                "Abstract Performance",
                "Ace's Baseball Bat",
                "Ace, Fearless Rebel",
                "Acolyte Hybrid",
                "Acorn Catapult",
            ),
        )

    def test_abandoned_sarcophagus_casting_and_variants(self) -> None:
        instant_cyc = {"type_line": "Instant", "keywords": ["Cycling"]}
        wizard_cyc = {"type_line": "Creature — Human Wizard", "keywords": ["Wizardcycling"]}
        flash_cyc = {"type_line": "Creature — Beast", "keywords": ["Flash", "Basic landcycling"]}
        land_cyc = {"type_line": "Land", "keywords": ["Cycling"], "is_land": True}
        plain_spell = {"type_line": "Sorcery", "keywords": []}

        self.assertTrue(has_cycling_ability(instant_cyc))
        self.assertTrue(has_cycling_ability(wizard_cyc))
        self.assertTrue(has_cycling_ability(flash_cyc))
        self.assertFalse(has_cycling_ability(plain_spell))

        # Instant can be cast immediately even with stack non-empty / opponent turn.
        res_inst = can_cast_from_graveyard_via_sarcophagus(
            instant_cyc,
            controller="p1",
            owner="p1",
            is_stack_empty=False,
            is_active_turn=False,
            is_main_phase=False,
        )
        self.assertTrue(res_inst["can_cast"])
        self.assertTrue(res_inst["is_instant_speed"])
        self.assertFalse(res_inst["can_cycle_from_graveyard"])

        # Noninstant without flash requires sorcery timing.
        res_sorc_bad = can_cast_from_graveyard_via_sarcophagus(
            wizard_cyc,
            controller="p1",
            owner="p1",
            is_stack_empty=False,
            is_active_turn=True,
            is_main_phase=True,
        )
        self.assertFalse(res_sorc_bad["can_cast"])
        self.assertEqual(res_sorc_bad["reason"], "sorcery_speed_timing_required")

        res_sorc_ok = can_cast_from_graveyard_via_sarcophagus(
            wizard_cyc,
            controller="p1",
            owner="p1",
            is_stack_empty=True,
            is_active_turn=True,
            is_main_phase=True,
        )
        self.assertTrue(res_sorc_ok["can_cast"])

        # Flash creature with cycling variant allowed at instant speed.
        self.assertTrue(
            can_cast_from_graveyard_via_sarcophagus(
                flash_cyc,
                controller="p1",
                owner="p1",
                is_stack_empty=False,
                is_active_turn=False,
                is_main_phase=False,
            )["can_cast"]
        )

        # Lands cannot be cast; opponent graveyard cannot be cast.
        self.assertFalse(
            can_cast_from_graveyard_via_sarcophagus(land_cyc, controller="p1", owner="p1")["can_cast"]
        )
        self.assertFalse(
            can_cast_from_graveyard_via_sarcophagus(instant_cyc, controller="p1", owner="p2")["can_cast"]
        )

    def test_abandoned_sarcophagus_replacement_rulings(self) -> None:
        cyc_card = {"type_line": "Artifact", "keywords": ["Cycling"]}
        cyc_token = {"type_line": "Creature", "keywords": ["Cycling"], "is_token": True}
        lost_cyc_perm = {
            "type_line": "Creature",
            "keywords": ["Cycling"],
            "lost_cycling": True,
        }
        variant_card = {"type_line": "Sorcery", "keywords": ["Basic landcycling"]}

        # Cycled -> graveyard.
        self.assertEqual(
            sarcophagus_graveyard_replacement(cyc_card, controller="p1", owner="p1", from_zone="hand", was_cycled=True),
            {"destination": "graveyard", "replaced": False, "reason": "was_cycled"},
        )
        # Not cycled -> exile.
        self.assertEqual(
            sarcophagus_graveyard_replacement(cyc_card, controller="p1", owner="p1", from_zone="hand", was_cycled=False),
            {"destination": "exile", "replaced": True, "reason": "not_cycled"},
        )
        # Variant not cycled -> exile.
        self.assertEqual(
            sarcophagus_graveyard_replacement(
                variant_card, controller="p1", owner="p1", from_zone="library", was_cycled=False
            )["destination"],
            "exile",
        )
        # Token with cycling -> graveyard (not a card).
        self.assertEqual(
            sarcophagus_graveyard_replacement(
                cyc_token, controller="p1", owner="p1", from_zone="battlefield", was_cycled=False
            ),
            {"destination": "graveyard", "replaced": False, "reason": "token_not_a_card"},
        )
        # Nontoken permanent that lost cycling on battlefield -> graveyard.
        self.assertEqual(
            sarcophagus_graveyard_replacement(
                lost_cyc_perm, controller="p1", owner="p1", from_zone="battlefield", was_cycled=False
            ),
            {"destination": "graveyard", "replaced": False, "reason": "lost_cycling_on_battlefield"},
        )
        # Opponent graveyard unaffected.
        self.assertFalse(
            sarcophagus_graveyard_replacement(cyc_card, controller="p1", owner="p2", from_zone="hand")["replaced"]
        )

    def test_aberrant_return_targets_and_resolution(self) -> None:
        c1 = {"ref": "c1", "zone": "graveyard", "is_creature": True, "owner": "p1"}
        c2 = {"ref": "c2", "zone": "graveyard", "is_creature": True, "owner": "p2", "base_minus_one_counters": 1}
        c3 = {"ref": "c3", "zone": "graveyard", "is_creature": True, "owner": "p3"}
        c4 = {"ref": "c4", "zone": "graveyard", "is_creature": True, "owner": "p4"}

        with self.assertRaises(ValueError):
            validate_aberrant_return_targets([])
        with self.assertRaises(ValueError):
            validate_aberrant_return_targets([c1, c2, c3, c4])
        with self.assertRaises(ValueError):
            validate_aberrant_return_targets([c1, c1])
        with self.assertRaises(ValueError):
            validate_aberrant_return_targets([{"ref": "s1", "zone": "graveyard", "is_creature": False}])

        # Partial fizzle: c1 left graveyard before resolution, c2 remains.
        res = resolve_aberrant_return(
            "ar-1",
            "p1",
            [c1, c2],
            current_graveyard_refs={"c2": c2},
        )
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["illegal_targets"], ["c1"])
        self.assertEqual(len(res["returned"]), 1)
        self.assertEqual(res["returned"][0]["controller"], "p1")
        self.assertEqual(res["returned"][0]["additional_minus_one_counters"], 1)
        self.assertEqual(res["returned"][0]["total_minus_one_counters"], 2)

        # Complete fizzle.
        fizz = resolve_aberrant_return("ar-2", "p1", [c1], current_graveyard_refs={})
        self.assertTrue(fizz["fizzled"])
        self.assertEqual(fizz["returned"], [])

    def test_abstract_performance_privacy_piles_and_free_cast(self) -> None:
        seats = ("p1", "p2", "p3", "p4")
        lib = [{"ref": f"l{i}", "type_line": "Sorcery" if i != 1 else "Land"} for i in range(1, 9)]
        state = split_abstract_performance_piles("ap-1", "p1", seats, "p3", lib)
        self.assertEqual(len(state.face_down_pile), 4)
        self.assertEqual(len(state.face_up_pile), 4)

        # Closed-schema serialization round-trip.
        self.assertEqual(
            state_replay_hash(state.to_dict()),
            state_replay_hash(AbstractPerformanceState.from_dict(state.to_dict()).to_dict()),
        )

        # Before choice, neither controller nor opponent sees face-down pile.
        self.assertIsNone(abstract_performance_public_view(state, "p1")["face_down_cards"])
        self.assertIsNone(abstract_performance_public_view(state, "p3")["face_down_cards"])
        self.assertEqual(len(abstract_performance_public_view(state, "p3")["face_up_cards"]), 4)

        # Opponent chooses face_up -> graveyard; controller may look at face_down and cast 1 nonland spell.
        res = resolve_abstract_performance(state, chosen_pile="face_up", cast_card_ref="l2")
        self.assertEqual(len(res["graveyard_cards"]), 4)
        self.assertEqual(res["cast_card"]["ref"], "l2")
        self.assertTrue(res["cast_without_paying_mana_cost"])
        self.assertTrue(res["ignores_type_timing"])
        self.assertTrue(res["resolves_while_source_on_stack"])
        self.assertEqual([c["ref"] for c in res["hand_cards"]], ["l1", "l3", "l4"])

        updated = AbstractPerformanceState.from_dict(res["state"])
        self.assertIsNotNone(abstract_performance_public_view(updated, "p1")["face_down_cards"])
        self.assertIsNone(abstract_performance_public_view(updated, "p3")["face_down_cards"])

        # Negative rulings: no alt cost, X must be 0, mandatory cost paid, cannot cast land.
        with self.assertRaises(ValueError):
            resolve_abstract_performance(state, chosen_pile="face_up", cast_card_ref="l2", choose_alternative_cost=True)
        with self.assertRaises(ValueError):
            resolve_abstract_performance(state, chosen_pile="face_up", cast_card_ref="l2", chosen_x=2)
        with self.assertRaises(ValueError):
            resolve_abstract_performance(
                state, chosen_pile="face_up", cast_card_ref="l2", mandatory_additional_cost_paid=False
            )
        with self.assertRaises(ValueError):
            resolve_abstract_performance(state, chosen_pile="face_up", cast_card_ref="l1")

        # Fewer than 5 cards in library -> face-up pile is empty.
        short = split_abstract_performance_piles("ap-2", "p1", seats, "p2", lib[:3])
        self.assertEqual(len(short.face_down_pile), 3)
        self.assertEqual(len(short.face_up_pile), 0)

    def test_aces_baseball_bat_equip_stats_and_dalek_lure(self) -> None:
        self.assertEqual(aces_bat_equip_cost({"type_line": "Legendary Creature — Human Rebel"}), "{1}")
        self.assertEqual(aces_bat_equip_cost({"type_line": "Creature — Human"}), "{3}")

        idle = aces_bat_stats_and_keywords(2, 2, is_equipped=True, is_attacking=False)
        self.assertEqual((idle["power"], idle["toughness"]), (5, 2))
        self.assertEqual(idle["granted_keywords"], ())
        self.assertFalse(idle["requires_dalek_blocker"])

        atk = aces_bat_stats_and_keywords(2, 2, is_equipped=True, is_attacking=True)
        self.assertEqual((atk["power"], atk["toughness"]), (5, 2))
        self.assertEqual(atk["granted_keywords"], ("first strike",))
        self.assertTrue(atk["requires_dalek_blocker"])

        dalek1 = {"ref": "d1", "subtypes": ["Dalek"], "is_tapped": False, "can_block": True}
        dalek2 = {"ref": "d2", "subtypes": ["Dalek"], "is_tapped": False, "can_block": True}
        tapped_dalek = {"ref": "d3", "subtypes": ["Dalek"], "is_tapped": True, "can_block": True}
        cost_dalek = {"ref": "d4", "subtypes": ["Dalek"], "requires_blocking_cost": True}

        # Even with 2 bats, only 1 able Dalek is required to block.
        self.assertFalse(
            validate_dalek_block_assignment(
                "ace", bat_count=2, defending_creatures=[dalek1, dalek2], assigned_blockers=[]
            )["satisfied"]
        )
        ok = validate_dalek_block_assignment(
            "ace", bat_count=2, defending_creatures=[dalek1, dalek2], assigned_blockers=["d2"]
        )
        self.assertEqual(ok["required_dalek_blockers"], 1)
        self.assertTrue(ok["satisfied"])

        # No able Daleks (tapped / cost to block) -> requirement satisfied with 0 blockers.
        none_able = validate_dalek_block_assignment(
            "ace", bat_count=1, defending_creatures=[tapped_dalek, cost_dalek], assigned_blockers=[]
        )
        self.assertEqual(none_able["required_dalek_blockers"], 0)
        self.assertTrue(none_able["satisfied"])

    def test_ace_fearless_rebel_nitro9_and_companion(self) -> None:
        # Doctor's companion validation.
        self.assertTrue(
            is_valid_doctors_companion_partner({"type_line": "Legendary Creature — Time Lord Doctor"})
        )
        self.assertFalse(
            is_valid_doctors_companion_partner(
                {"type_line": "Legendary Creature — Time Lord Doctor", "has_changeling": True}
            )
        )
        self.assertFalse(
            is_valid_doctors_companion_partner({"type_line": "Legendary Creature — Human Time Lord Doctor"})
        )

        # Declined sacrifice.
        declined = resolve_ace_nitro9("ace-1", "p1", "p2", sacrifice_artifact_ref=None)
        self.assertFalse(declined["reflexive_triggered"])
        self.assertFalse(declined["counter_added"])

        # Sacrificed with no target -> still gets +1/+1 counter, no fight.
        no_target = resolve_ace_nitro9("ace-1", "p1", "p2", sacrifice_artifact_ref="clue-1")
        self.assertTrue(no_target["counter_added"])
        self.assertEqual(no_target["ace_counters_after"], 1)
        self.assertFalse(no_target["fought"])

        # Sacrificed with target that becomes illegal -> NO counter, NO fight.
        opp_cr = {"ref": "opp-1", "controller": "p2", "is_creature": True, "power": 2}
        fizzled = resolve_ace_nitro9(
            "ace-1",
            "p1",
            "p2",
            sacrifice_artifact_ref="clue-1",
            target_creature=opp_cr,
            target_is_legal_on_resolution=False,
        )
        self.assertTrue(fizzled["fizzled"])
        self.assertFalse(fizzled["counter_added"])
        self.assertEqual(fizzled["ace_counters_after"], 0)
        self.assertFalse(fizzled["fought"])

        # Legal fight: counter added BEFORE fight (2/2 -> 3/3 deals 3 damage).
        fought = resolve_ace_nitro9(
            "ace-1",
            "p1",
            "p2",
            sacrifice_artifact_ref="clue-1",
            target_creature=opp_cr,
            target_is_legal_on_resolution=True,
        )
        self.assertTrue(fought["counter_added"])
        self.assertTrue(fought["fought"])
        self.assertEqual(fought["damage_dealt_by_ace"], 3)
        self.assertEqual(fought["damage_dealt_to_ace"], 2)

    def test_acolyte_hybrid_heavy_rock_cutter(self) -> None:
        self.assertFalse(resolve_acolyte_hybrid_attack("ah-1", target_artifact=None)["destroyed"])

        indestruct = {"ref": "a1", "controller": "p2", "is_artifact": True, "indestructible": True}
        res_ind = resolve_acolyte_hybrid_attack("ah-1", target_artifact=indestruct)
        self.assertFalse(res_ind["destroyed"])
        self.assertEqual(res_ind["draw_count"], 0)

        normal = {"ref": "a2", "controller": "p2", "is_artifact": True}
        res_exiled = resolve_acolyte_hybrid_attack("ah-1", target_artifact=normal, replacement_zone="exile")
        self.assertTrue(res_exiled["destroyed"])
        self.assertEqual(res_exiled["destination_zone"], "exile")
        self.assertEqual(res_exiled["draw_player"], "p2")
        self.assertEqual(res_exiled["draw_count"], 1)

    def test_acorn_catapult_damage_and_squirrel_rulings(self) -> None:
        perm = {"ref": "c1", "kind": "permanent", "controller": "p2"}
        # Normal resolution.
        res = resolve_acorn_catapult("ac-1", target=perm)
        self.assertEqual(res["damage_dealt"], 1)
        self.assertEqual(res["damage_recipient"], "c1")
        self.assertEqual(res["squirrel_recipient"], "p2")
        self.assertEqual(res["squirrel_count"], 1)
        self.assertEqual(res["token"], ACORN_SQUIRREL_TOKEN_DEFINITION)

        # Prevented / redirected damage still gives Squirrel to original target's controller.
        prev = resolve_acorn_catapult("ac-1", target=perm, damage_prevented=True)
        self.assertEqual(prev["damage_dealt"], 0)
        self.assertEqual(prev["squirrel_recipient"], "p2")
        self.assertEqual(prev["squirrel_count"], 1)

        redir = resolve_acorn_catapult("ac-1", target=perm, redirected_to_ref="p3")
        self.assertEqual(redir["damage_recipient"], "p3")
        self.assertEqual(redir["squirrel_recipient"], "p2")
        self.assertEqual(redir["squirrel_count"], 1)

        # Illegal target fizzles -> no Squirrel.
        fizz = resolve_acorn_catapult("ac-1", target=perm, target_is_legal=False)
        self.assertTrue(fizz["fizzled"])
        self.assertEqual(fizz["squirrel_count"], 0)
        self.assertIsNone(fizz["squirrel_recipient"])


if __name__ == "__main__":
    unittest.main()
