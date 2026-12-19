"""Unit tests for the ``p2-b40`` card family rules module."""

from __future__ import annotations

import unittest

from quorune.rules.p2_b40 import (
    FAMILY_CARDS,
    FAMILY_ID,
    FAMILY_ORACLE_IDS,
    ProgenitorsIconState,
    activate_primordial_mist_exile,
    activate_progenitors_icon_flash,
    activate_progenitors_icon_mana,
    can_play_primordial_mist_exiled_card,
    can_turn_manifested_face_up,
    choose_progenitors_icon_type,
    consume_progenitors_icon_flash_grant,
    evaluate_professor_hojo_draw_trigger,
    evaluate_reapers_scythe_equipped_static,
    opponent_turn_order_after,
    professor_hojo_ability_discount,
    project_manifested_permanent,
    reapers_scythe_equip_spec,
    reset_professor_hojo_turn,
    resolve_primordial_mist_manifest,
    resolve_reapers_scythe_end_step,
    resolve_reapers_scythe_job_select,
    resolve_reef_worm_zone_change,
    resolve_reign_of_the_pit,
    resolve_rejoin_the_fight,
    should_trigger_primordial_mist_end_step,
    state_replay_hash,
    turn_order_from,
)


class FamilyMetadataTests(unittest.TestCase):
    def test_family_constants(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b40")
        self.assertEqual(
            FAMILY_CARDS,
            (
                "Primordial Mist",
                "Professor Hojo",
                "Progenitor's Icon",
                "Reaper's Scythe",
                "Reef Worm",
                "Reign of the Pit",
                "Rejoin the Fight",
            ),
        )
        self.assertEqual(set(FAMILY_ORACLE_IDS.keys()), set(FAMILY_CARDS))

    def test_turn_order_and_replay_hash(self) -> None:
        seats = ("p1", "p2", "p3", "p4")
        self.assertEqual(turn_order_from(seats, "p3"), ("p3", "p4", "p1", "p2"))
        self.assertEqual(turn_order_from(seats, "p3", eliminated=("p4",)), ("p3", "p1", "p2"))
        self.assertEqual(opponent_turn_order_after(seats, "p2"), ("p3", "p4", "p1"))
        self.assertEqual(
            opponent_turn_order_after(seats, "p2", eliminated=("p3",)),
            ("p4", "p1"),
        )
        payload = {"a": 1, "b": [2, 3]}
        self.assertEqual(state_replay_hash(payload), state_replay_hash({"b": [2, 3], "a": 1}))


class PrimordialMistTests(unittest.TestCase):
    def test_end_step_trigger_gate(self) -> None:
        self.assertTrue(
            should_trigger_primordial_mist_end_step(
                active_seat="p1", controller_seat="p1", step="end_step"
            )
        )
        self.assertFalse(
            should_trigger_primordial_mist_end_step(
                active_seat="p2", controller_seat="p1", step="end_step"
            )
        )
        self.assertFalse(
            should_trigger_primordial_mist_end_step(
                active_seat="p1", controller_seat="p1", step="upkeep"
            )
        )

    def test_manifest_privacy_and_turn_face_up(self) -> None:
        lib = [
            {
                "object_id": "c1",
                "owner": "p1",
                "name": "Grizzly Bears",
                "types": ["Creature"],
                "mana_cost": {"generic": 1, "G": 1},
                "oracle_id": "oid-bears",
            },
            {
                "object_id": "c2",
                "owner": "p1",
                "name": "Lightning Bolt",
                "types": ["Instant"],
                "mana_cost": {"R": 1},
            },
        ]
        # Decline optional
        declined, unchanged = resolve_primordial_mist_manifest(
            controller_seat="p1", library_top_to_bottom=lib, accept_optional=False
        )
        self.assertIsNone(declined)
        self.assertEqual(len(unchanged), 2)

        # Accept optional
        perm, rest = resolve_primordial_mist_manifest(
            controller_seat="p1", library_top_to_bottom=lib, accept_optional=True
        )
        assert perm is not None
        self.assertEqual(len(rest), 1)
        self.assertTrue(can_turn_manifested_face_up(perm))

        # Controller sees hidden front; opponent does not
        ctrl_view = project_manifested_permanent(perm, "p1")
        opp_view = project_manifested_permanent(perm, "p2")
        self.assertEqual(ctrl_view["hidden_front"]["name"], "Grizzly Bears")
        self.assertNotIn("hidden_front", opp_view)
        self.assertEqual(opp_view["power"], 2)
        self.assertEqual(opp_view["toughness"], 2)
        self.assertEqual(opp_view["colors"], [])
        self.assertEqual(opp_view["name"], "")

        # Instant cannot be turned face up via manifest special action
        bolt_perm, _ = resolve_primordial_mist_manifest(
            controller_seat="p1", library_top_to_bottom=rest, accept_optional=True
        )
        assert bolt_perm is not None
        self.assertFalse(can_turn_manifested_face_up(bolt_perm))

        # Empty library does nothing
        empty_perm, empty_rest = resolve_primordial_mist_manifest(
            controller_seat="p1", library_top_to_bottom=(), accept_optional=True
        )
        self.assertIsNone(empty_perm)
        self.assertEqual(empty_rest, ())

    def test_exile_play_permission_and_token_edge(self) -> None:
        lib_land = [
            {
                "object_id": "land1",
                "owner": "p1",
                "name": "Island",
                "types": ["Land"],
                "mana_cost": {},
            }
        ]
        perm, _ = resolve_primordial_mist_manifest(
            controller_seat="p1", library_top_to_bottom=lib_land, accept_optional=True
        )
        assert perm is not None
        res = activate_primordial_mist_exile(activator_seat="p1", permanent=perm, turn_number=4)
        self.assertFalse(res["triggers_turned_face_up"])
        self.assertTrue(res["exiled_face_up"])
        permission = res["permission"]
        self.assertTrue(
            can_play_primordial_mist_exiled_card(
                permission,
                player_seat="p1",
                current_turn=4,
                timing="sorcery",
                has_land_play=True,
            )
        )
        # No land play available
        self.assertFalse(
            can_play_primordial_mist_exiled_card(
                permission,
                player_seat="p1",
                current_turn=4,
                timing="sorcery",
                has_land_play=False,
            )
        )
        # Wrong turn / wrong player
        self.assertFalse(
            can_play_primordial_mist_exiled_card(
                permission,
                player_seat="p1",
                current_turn=5,
                timing="sorcery",
                has_land_play=True,
            )
        )
        self.assertFalse(
            can_play_primordial_mist_exiled_card(
                permission,
                player_seat="p2",
                current_turn=4,
                timing="sorcery",
                has_land_play=True,
            )
        )

        # Face-down token can be exiled but cannot be cast
        tok_perm, _ = resolve_primordial_mist_manifest(
            controller_seat="p1",
            library_top_to_bottom=[
                {"object_id": "t1", "owner": "p1", "name": "Saproling", "types": ["Creature"], "is_token": True}
            ],
            accept_optional=True,
        )
        assert tok_perm is not None
        tok_res = activate_primordial_mist_exile(activator_seat="p1", permanent=tok_perm, turn_number=4)
        self.assertTrue(tok_res["was_token"])
        self.assertFalse(tok_res["permission"].can_play)

        # Opponent cannot exile your face-down permanent
        with self.assertRaises(ValueError):
            activate_primordial_mist_exile(activator_seat="p2", permanent=perm, turn_number=4)


class ProfessorHojoTests(unittest.TestCase):
    def test_first_targeted_ability_discount_rules(self) -> None:
        st = reset_professor_hojo_turn(1)

        # Opponent's turn -> no discount, does not consume
        cost, applied = professor_hojo_ability_discount(
            st,
            controller_seat="p1",
            activator_seat="p1",
            active_seat="p2",
            target_controllers=["p1"],
            activation_cost={"generic": 3, "G": 1},
        )
        self.assertFalse(applied)
        self.assertEqual(cost, {"generic": 3, "G": 1})
        self.assertFalse(st.discount_used)

        # Targeting opponent's creature only -> no discount
        cost, applied = professor_hojo_ability_discount(
            st,
            controller_seat="p1",
            activator_seat="p1",
            active_seat="p1",
            target_controllers=["p2"],
            activation_cost={"generic": 2},
        )
        self.assertFalse(applied)
        self.assertEqual(cost, {"generic": 2})

        # Colored-only cost still consumes the first-ability discount without reducing colored mana
        cost, applied = professor_hojo_ability_discount(
            st,
            controller_seat="p1",
            activator_seat="p1",
            active_seat="p1",
            target_controllers=["p1"],
            activation_cost={"G": 1},
        )
        self.assertTrue(applied)
        self.assertEqual(cost, {"G": 1, "generic": 0})
        self.assertTrue(st.discount_used)

        # Second ability same turn -> no discount
        cost, applied = professor_hojo_ability_discount(
            st,
            controller_seat="p1",
            activator_seat="p1",
            active_seat="p1",
            target_controllers=["p1"],
            activation_cost={"generic": 2},
        )
        self.assertFalse(applied)
        self.assertEqual(cost, {"generic": 2})

        # Next turn resets and reduces generic by up to 2
        st2 = reset_professor_hojo_turn(2)
        cost, applied = professor_hojo_ability_discount(
            st2,
            controller_seat="p1",
            activator_seat="p1",
            active_seat="p1",
            target_controllers=["p1", "p2"],
            activation_cost={"generic": 3, "W": 1},
        )
        self.assertTrue(applied)
        self.assertEqual(cost, {"generic": 1, "W": 1})

    def test_draw_trigger_once_per_turn(self) -> None:
        st = reset_professor_hojo_turn(3)
        # Non-activated ability (spell/trigger) does not fire
        self.assertFalse(
            evaluate_professor_hojo_draw_trigger(
                st,
                controller_seat="p1",
                is_activated_ability=False,
                targeted_creature_controllers=["p1"],
            )
        )
        # Two controlled creatures targeted at once -> triggers ONCE
        self.assertTrue(
            evaluate_professor_hojo_draw_trigger(
                st,
                controller_seat="p1",
                is_activated_ability=True,
                targeted_creature_controllers=["p1", "p1"],
            )
        )
        # Second event same turn does not trigger again
        self.assertFalse(
            evaluate_professor_hojo_draw_trigger(
                st,
                controller_seat="p1",
                is_activated_ability=True,
                targeted_creature_controllers=["p1"],
            )
        )


class ProgenitorsIconTests(unittest.TestCase):
    def test_mana_and_flash_grant(self) -> None:
        icon = choose_progenitors_icon_type("p1", "dragon")
        self.assertEqual(icon.chosen_type, "dragon")
        mana = activate_progenitors_icon_mana(icon, "r")
        self.assertEqual(mana, {"R": 1})
        self.assertTrue(icon.tapped)
        with self.assertRaises(ValueError):
            activate_progenitors_icon_mana(icon, "G")

        icon.tapped = False
        self.assertTrue(activate_progenitors_icon_flash(icon, turn_number=5))
        # Wrong subtype does not consume
        self.assertFalse(
            consume_progenitors_icon_flash_grant(
                icon, caster_seat="p1", turn_number=5, spell_subtypes=("Elf",)
            )
        )
        self.assertEqual(icon.flash_grants_remaining, 1)
        # Changeling matches and consumes
        self.assertTrue(
            consume_progenitors_icon_flash_grant(
                icon, caster_seat="p1", turn_number=5, spell_subtypes=(), has_changeling=True
            )
        )
        self.assertEqual(icon.flash_grants_remaining, 0)

    def test_no_chosen_type_ruling(self) -> None:
        icon = ProgenitorsIconState(controller="p1", chosen_type=None)
        self.assertFalse(activate_progenitors_icon_flash(icon, turn_number=1))
        self.assertEqual(icon.flash_grants_remaining, 0)


class ReapersScytheTests(unittest.TestCase):
    def test_equip_spec_and_job_select(self) -> None:
        spec = reapers_scythe_equip_spec()
        self.assertEqual(spec.cost_text, "{2}")

        # Doubling Season creates 2 Hero tokens; attaches to only one
        doubled = resolve_reapers_scythe_job_select(
            equipment_id="scythe-1",
            controller_seat="p1",
            equipment_on_battlefield=True,
            token_multiplier=2,
            attach_token_index=1,
        )
        self.assertEqual(len(doubled["tokens_created"]), 2)
        self.assertEqual(doubled["attached_to"], "scythe-1:hero:1")

        # Departed equipment still creates unattached 1/1 Hero
        departed = resolve_reapers_scythe_job_select(
            equipment_id="scythe-2",
            controller_seat="p1",
            equipment_on_battlefield=False,
        )
        self.assertEqual(len(departed["tokens_created"]), 1)
        self.assertIsNone(departed["attached_to"])

    def test_end_step_soul_counters_and_static(self) -> None:
        wrong_step = resolve_reapers_scythe_end_step(
            active_seat="p2",
            controller_seat="p1",
            step="end_step",
            players_who_lost_life_this_turn=["p1", "p2"],
            current_soul_counters=1,
        )
        self.assertFalse(wrong_step["triggered"])
        self.assertEqual(wrong_step["total_soul_counters"], 1)

        res = resolve_reapers_scythe_end_step(
            active_seat="p1",
            controller_seat="p1",
            step="end_step",
            players_who_lost_life_this_turn=["p1", "p2", "p2", "p3"],
            current_soul_counters=2,
        )
        self.assertTrue(res["triggered"])
        self.assertEqual(res["counters_added"], 3)
        self.assertEqual(res["total_soul_counters"], 5)

        buffed = evaluate_reapers_scythe_equipped_static(
            base_power=1,
            base_toughness=1,
            base_subtypes=("Hero",),
            soul_counters=5,
            is_equipped=True,
        )
        self.assertEqual(buffed["power"], 6)
        self.assertEqual(buffed["toughness"], 6)
        self.assertEqual(buffed["subtypes"], ("Hero", "assassin"))


class ReefWormTests(unittest.TestCase):
    def test_full_death_chain_and_non_death_zones(self) -> None:
        fish = resolve_reef_worm_zone_change(
            stage=0, from_zone="battlefield", to_zone="graveyard", controller_seat="p1"
        )
        assert fish is not None
        self.assertEqual((fish["name"], fish["power"], fish["toughness"], fish["stage"]), ("Fish", 3, 3, 1))

        whale = resolve_reef_worm_zone_change(
            stage=1, from_zone="battlefield", to_zone="graveyard", controller_seat="p2"
        )
        assert whale is not None
        self.assertEqual((whale["name"], whale["power"], whale["toughness"], whale["stage"]), ("Whale", 6, 6, 2))
        self.assertEqual(whale["controller"], "p2")

        kraken = resolve_reef_worm_zone_change(
            stage=2, from_zone="battlefield", to_zone="graveyard", controller_seat="p2"
        )
        assert kraken is not None
        self.assertEqual((kraken["name"], kraken["power"], kraken["toughness"], kraken["stage"]), ("Kraken", 9, 9, 3))
        self.assertFalse(kraken["has_death_trigger"])

        self.assertIsNone(
            resolve_reef_worm_zone_change(
                stage=3, from_zone="battlefield", to_zone="graveyard", controller_seat="p2"
            )
        )
        # Exile does not trigger
        self.assertIsNone(
            resolve_reef_worm_zone_change(
                stage=0, from_zone="battlefield", to_zone="exile", controller_seat="p1"
            )
        )


class ReignOfThePitTests(unittest.TestCase):
    def test_negative_power_ruling_and_empty_seat(self) -> None:
        # Exact ruling 2014-05-29 example: 3/3 + 5/5 + 0/4 + (-2)/2 = 6/6
        creatures = [
            {"object_id": "a", "controller": "p1", "power": 3},
            {"object_id": "b", "controller": "p2", "power": 5},
            {"object_id": "c", "controller": "p3", "power": 0},
            {"object_id": "d", "controller": "p4", "power": -2},
        ]
        res = resolve_reign_of_the_pit(
            seats=("p1", "p2", "p3", "p4"),
            caster_seat="p1",
            battlefield_creatures=creatures,
            choices_by_seat={"p1": "a", "p2": "b", "p3": "c", "p4": "d"},
        )
        self.assertEqual(res["total_power"], 6)
        self.assertEqual(res["token"]["power"], 6)
        self.assertEqual(res["token"]["toughness"], 6)
        self.assertEqual(res["token"]["keywords"], ("flying",))
        self.assertFalse(res["token"]["dies_to_zero_toughness_sba"])

        # Seat with no creatures sacrifices nothing
        res2 = resolve_reign_of_the_pit(
            seats=("p1", "p2"),
            caster_seat="p1",
            battlefield_creatures=[],
            choices_by_seat={"p1": None, "p2": None},
        )
        self.assertEqual(res2["total_power"], 0)
        self.assertTrue(res2["token"]["dies_to_zero_toughness_sba"])


class RejoinTheFightTests(unittest.TestCase):
    def test_mill_distinct_opponent_choices_and_reanimate(self) -> None:
        lib = [
            {"object_id": "m1", "owner": "p1", "types": ["Creature"], "name": "Milled Dragon"},
            {"object_id": "m2", "owner": "p1", "types": ["Instant"], "name": "Opt"},
            {"object_id": "m3", "owner": "p1", "types": ["Creature"], "name": "Milled Elf"},
            {"object_id": "m4", "owner": "p1", "types": ["Land"], "name": "Swamp"},
        ]
        gy = [
            {"object_id": "g1", "owner": "p1", "types": ["Creature"], "name": "GY Zombie"},
            {"object_id": "g2", "owner": "p2", "types": ["Creature"], "name": "Not Mine"},
        ]
        res = resolve_rejoin_the_fight(
            seats=("p1", "p2", "p3", "p4"),
            caster_seat="p1",
            library_top_to_bottom=lib,
            existing_graveyard=gy,
            opponent_choices={"p2": "m1", "p3": "m3", "p4": "g1"},
        )
        self.assertEqual(len(res["milled_cards"]), 3)
        self.assertEqual(len(res["remaining_library"]), 1)
        self.assertEqual(res["opponent_order"], ("p2", "p3", "p4"))
        self.assertEqual(
            [c["object_id"] for c in res["returned_to_battlefield"]],
            ["m1", "m3", "g1"],
        )
        for card in res["returned_to_battlefield"]:
            self.assertEqual(card["controller"], "p1")
            self.assertEqual(card["zone"], "battlefield")

        # Duplicate choice rejected
        with self.assertRaises(ValueError):
            resolve_rejoin_the_fight(
                seats=("p1", "p2", "p3"),
                caster_seat="p1",
                library_top_to_bottom=lib,
                existing_graveyard=gy,
                opponent_choices={"p2": "m1", "p3": "m1"},
            )


if __name__ == "__main__":
    unittest.main()
