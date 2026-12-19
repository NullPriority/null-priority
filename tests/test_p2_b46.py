"""Tests for the ``p2-b46`` shared-mechanic family."""
from __future__ import annotations

import unittest

from quorune.rules.p2_b46 import (
    CAZUR_NAME,
    FAMILY_CARDS,
    FAMILY_ID,
    ManifestedPermanent,
    TimotharBatToken,
    TrenzaloreClocktowerState,
    activate_clocktower_mana,
    activate_clocktower_wheel,
    can_cast_from_top_with_thundermane,
    can_manifest_dfc_transform,
    cast_from_top_with_thundermane,
    copy_timothar_bat_token,
    exile_manifested_on_controller_leave,
    manifest_top_card,
    manifested_public_view,
    resolve_thieving_amalgam_death_trigger,
    resolve_thieving_amalgam_upkeep,
    resolve_thundercloud_shaman_etb,
    resolve_timothar_bat_combat_damage,
    resolve_timothar_vampire_dies,
    resolve_timothar_ward,
    resolve_ugins_mastery_attack_trigger,
    resolve_ugins_mastery_cast_trigger,
    resolve_ukkima_ltb_trigger,
    resolve_ukkima_partner_with_etb,
    reveal_face_down_on_departure,
    state_replay_hash,
    thundermane_top_library_view,
    turn_face_up_manifested,
    ukkima_can_be_blocked,
)


class P2B46Tests(unittest.TestCase):
    def test_p2_b46_family_metadata(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b46")
        self.assertEqual(
            FAMILY_CARDS,
            (
                "Thieving Amalgam",
                "Thundercloud Shaman",
                "Thundermane Dragon",
                "Timothar, Baron of Bats",
                "Trenzalore Clocktower",
                "Ugin's Mastery",
                "Ukkima, Stalking Shadow",
            ),
        )

    def test_manifested_permanent_schema_privacy_and_turn_face_up(self) -> None:
        lib = [
            {
                "object_ref": "c1",
                "name": "Grizzly Bears",
                "types": ("Creature",),
                "mana_cost": "{1}{G}",
                "is_double_faced": True,
            },
            {
                "object_ref": "c2",
                "name": "Lightning Bolt",
                "types": ("Instant",),
                "mana_cost": "{R}",
            },
        ]
        perm, rest = manifest_top_card(lib, owner="p2", controller="p1", manifest_order=1)
        self.assertIsNotNone(perm)
        assert perm is not None
        self.assertEqual(len(rest), 1)
        self.assertFalse(can_manifest_dfc_transform(perm))

        # Closed schema roundtrip & replay hash stability.
        roundtrip = ManifestedPermanent.from_dict(perm.to_dict())
        self.assertEqual(roundtrip, perm)
        self.assertEqual(state_replay_hash(roundtrip.to_dict()), state_replay_hash(perm.to_dict()))
        bad = perm.to_dict()
        bad["extra"] = 1
        with self.assertRaises(ValueError):
            ManifestedPermanent.from_dict(bad)

        # Privacy: controller sees identity; owner (p2) and other opponents cannot.
        ctrl_view = manifested_public_view(perm, "p1")
        owner_view = manifested_public_view(perm, "p2")
        self.assertFalse(ctrl_view["hidden_identity"])
        self.assertEqual(ctrl_view["true_name"], "Grizzly Bears")
        self.assertTrue(owner_view["hidden_identity"])
        self.assertIsNone(owner_view["true_name"])
        self.assertEqual(owner_view["power"], 2)
        self.assertEqual(owner_view["toughness"], 2)
        self.assertEqual(owner_view["mana_value"], 0)
        self.assertEqual(owner_view["colors"], ())

        # Turning face up preserves tapped state and never fires ETB.
        tapped_perm = ManifestedPermanent.from_dict({**perm.to_dict(), "tapped": True})
        turned, outcome = turn_face_up_manifested(tapped_perm, via_special_action=True)
        self.assertEqual(outcome["status"], "turned_face_up")
        self.assertFalse(turned.face_down)
        self.assertTrue(turned.tapped)
        self.assertFalse(outcome["triggers_etb"])
        self.assertFalse(outcome["uses_stack"])
        self.assertTrue(can_manifest_dfc_transform(turned))

        # Instant revealed by effect remains face down and does not trigger face-up.
        inst, _ = manifest_top_card(rest, owner="p1", controller="p1", manifest_order=2)
        assert inst is not None
        still_down, inst_out = turn_face_up_manifested(inst, via_special_action=False)
        self.assertTrue(still_down.face_down)
        self.assertTrue(inst_out["revealed"])
        self.assertTrue(inst_out["remains_face_down"])
        self.assertFalse(inst_out["triggered_face_up"])

        # Departure reveals face-down permanent.
        dep = reveal_face_down_on_departure(inst)
        self.assertTrue(dep["revealed"])
        self.assertEqual(dep["revealed_name"], "Lightning Bolt")

    def test_thieving_amalgam_upkeep_death_and_multiplayer_leave(self) -> None:
        opp_lib = [{"object_ref": "o1", "name": "Sol Ring", "types": ("Artifact",), "mana_cost": "{1}"}]
        # Does not trigger on own upkeep.
        none_perm, same_lib, own_out = resolve_thieving_amalgam_upkeep(
            amalgam_controller="p1",
            active_player="p1",
            active_player_library=opp_lib,
        )
        self.assertIsNone(none_perm)
        self.assertFalse(own_out["triggered"])
        self.assertEqual(len(same_lib), 1)

        # Opponent upkeep manifests opponent's top card under p1's control.
        perm, rem, up_out = resolve_thieving_amalgam_upkeep(
            amalgam_controller="p1",
            active_player="p2",
            active_player_library=opp_lib,
            manifest_order=3,
        )
        self.assertTrue(up_out["manifested"])
        assert perm is not None
        self.assertEqual(perm.owner, "p2")
        self.assertEqual(perm.controller, "p1")
        self.assertEqual(rem, ())

        # Owner still cannot peek at their manifested card.
        self.assertTrue(manifested_public_view(perm, "p2")["hidden_identity"])

        # Empty library does not error.
        empty_perm, _, empty_out = resolve_thieving_amalgam_upkeep(
            amalgam_controller="p1",
            active_player="p2",
            active_player_library=(),
        )
        self.assertIsNone(empty_perm)
        self.assertEqual(empty_out["reason"], "empty_library")

        # Death drain: owned creature does not trigger; non-owned triggers even if owner left.
        dying_owned = {"object_ref": "a1", "owner": "p1", "controller": "p1", "types": ("Creature",)}
        self.assertFalse(
            resolve_thieving_amalgam_death_trigger(
                amalgam_controller="p1",
                dying_permanent=dying_owned,
                active_players=("p1", "p2"),
            )["triggered"]
        )
        dying_stolen = {"object_ref": "o1", "owner": "p2", "controller": "p1", "types": ("Creature",)}
        drain_live = resolve_thieving_amalgam_death_trigger(
            amalgam_controller="p1",
            dying_permanent=dying_stolen,
            active_players=("p1", "p2"),
        )
        self.assertEqual(drain_live["owner_life_loss"], 2)
        self.assertEqual(drain_live["controller_life_gain"], 2)

        drain_owner_gone = resolve_thieving_amalgam_death_trigger(
            amalgam_controller="p1",
            dying_permanent=dying_stolen,
            active_players=("p1", "p3"),
        )
        self.assertEqual(drain_owner_gone["owner_life_loss"], 0)
        self.assertEqual(drain_owner_gone["controller_life_gain"], 2)

        # Simultaneous SBA loss prevents trigger from saving controller.
        drain_sba = resolve_thieving_amalgam_death_trigger(
            amalgam_controller="p1",
            dying_permanent=dying_stolen,
            active_players=("p1", "p2"),
            controller_lost_sba=True,
        )
        self.assertFalse(drain_sba["resolved"])
        self.assertEqual(drain_sba["controller_life_gain"], 0)

        # Leaving player exiles manifested permanents they control or own.
        kept, exiled = exile_manifested_on_controller_leave((perm,), "p1")
        self.assertEqual(kept, ())
        self.assertEqual(exiled, ("o1",))

    def test_thundercloud_shaman_etb_resolution_count(self) -> None:
        board = [
            {"object_ref": "ts", "controller": "p1", "types": ("Creature",), "subtypes": ("Giant", "Shaman")},
            {"object_ref": "g2", "controller": "p1", "types": ("Creature",), "subtypes": ("Giant",)},
            {"object_ref": "ch", "controller": "p2", "types": ("Creature",), "subtypes": (), "has_changeling": True},
            {"object_ref": "elf1", "controller": "p1", "types": ("Creature",), "subtypes": ("Elf",)},
            {"object_ref": "gob1", "controller": "p2", "types": ("Creature",), "subtypes": ("Goblin",)},
            {"object_ref": "art1", "controller": "p2", "types": ("Artifact",), "subtypes": ()},
        ]
        res = resolve_thundercloud_shaman_etb(
            source_ref="ts",
            controller="p1",
            battlefield_at_resolution=board,
        )
        self.assertEqual(res["giant_count_at_resolution"], 2)
        self.assertEqual(
            res["damage_events"],
            [
                {"source_ref": "ts", "target_ref": "elf1", "amount": 2},
                {"source_ref": "ts", "target_ref": "gob1", "amount": 2},
            ],
        )

        # Zero Giants at resolution deals no damage.
        res_zero = resolve_thundercloud_shaman_etb(
            source_ref="ts",
            controller="p1",
            battlefield_at_resolution=[board[3]],
        )
        self.assertEqual(res_zero["giant_count_at_resolution"], 0)
        self.assertEqual(res_zero["damage_events"], [])

    def test_thundermane_dragon_top_look_and_cast(self) -> None:
        big = {"object_ref": "d1", "name": "Inferno", "types": ("Creature",), "power": 4, "keywords": ()}
        flash_big = {"object_ref": "d2", "name": "Ambush", "types": ("Creature",), "power": 5, "has_flash": True}
        small = {"object_ref": "d3", "name": "Piker", "types": ("Creature",), "power": 3}

        # Privacy and mid-action look restriction.
        self.assertTrue(thundermane_top_library_view(controller="p1", viewer="p1", library=[big])["can_look"])
        self.assertFalse(thundermane_top_library_view(controller="p1", viewer="p2", library=[big])["can_look"])
        self.assertEqual(
            thundermane_top_library_view(controller="p1", viewer="p1", library=[big], in_progress_action=True)["reason"],
            "action_in_progress",
        )

        # Power and timing checks.
        self.assertEqual(
            can_cast_from_top_with_thundermane(small, is_controller_main_phase=True, stack_is_empty=True),
            (False, "power_less_than_4"),
        )
        self.assertEqual(
            can_cast_from_top_with_thundermane(big, is_controller_main_phase=False, stack_is_empty=True),
            (False, "timing_restriction"),
        )
        self.assertEqual(
            can_cast_from_top_with_thundermane(flash_big, is_controller_main_phase=False, stack_is_empty=False),
            (True, "ok"),
        )

        # Cast grants haste until end of turn and forbids peeking next top during cast.
        spell, rem, out = cast_from_top_with_thundermane(
            [big, small],
            is_controller_main_phase=True,
            stack_is_empty=True,
        )
        assert spell is not None
        self.assertTrue(out["cast"])
        self.assertEqual(spell["granted_keywords_until_eot"], ("Haste",))
        self.assertFalse(spell["can_peek_next_top_during_cast"])
        self.assertEqual(len(rem), 1)

    def test_timothar_ward_linked_bats_copies_and_missing_exile(self) -> None:
        self.assertTrue(resolve_timothar_ward(opponent_has_card_to_discard=True, opponent_discards=False)["countered"])
        self.assertTrue(resolve_timothar_ward(opponent_has_card_to_discard=True, opponent_discards=True)["paid"])

        # Foreign nontoken Vampire dies -> allowed to exile and make 2 Bats via replacement.
        vamp = {
            "object_ref": "v-opp",
            "owner": "p2",
            "controller": "p1",
            "subtypes": ("Vampire",),
            "is_token": False,
        }
        tokens, out = resolve_timothar_vampire_dies(
            timothar_ref="tim-1",
            timothar_controller="p1",
            dying_permanent=vamp,
            card_still_in_graveyard=True,
            pay_one_mana=True,
            token_refs=("bat-1", "bat-2"),
        )
        self.assertTrue(out["exiled"])
        self.assertEqual(len(tokens), 2)
        self.assertEqual(tokens[0].linked_exiled_card_ref, "v-opp")
        self.assertEqual(tokens[1].linked_exiled_card_ref, "v-opp")
        self.assertEqual(TimotharBatToken.from_dict(tokens[0].to_dict()), tokens[0])

        # Card moved out of graveyard before resolution -> cannot pay or create token.
        no_tok, miss_out = resolve_timothar_vampire_dies(
            timothar_ref="tim-1",
            timothar_controller="p1",
            dying_permanent=vamp,
            card_still_in_graveyard=False,
            pay_one_mana=True,
        )
        self.assertEqual(no_tok, ())
        self.assertEqual(miss_out["reason"], "card_not_in_graveyard")

        # Copy of Bat token has no linked ability.
        bat_copy = copy_timothar_bat_token(tokens[0], "bat-copy")
        self.assertFalse(
            resolve_timothar_bat_combat_damage(
                bat_copy,
                is_combat_damage=True,
                damaged_is_player=True,
                exile_zone=("v-opp",),
            )["triggered"]
        )

        # Control-changed Bat returns exiled card tapped under Bat's current controller.
        stolen_bat = TimotharBatToken.from_dict({**tokens[0].to_dict(), "controller": "p3"})
        hit = resolve_timothar_bat_combat_damage(
            stolen_bat,
            is_combat_damage=True,
            damaged_is_player=True,
            exile_zone=("v-opp",),
        )
        self.assertEqual(hit["sacrifice_token_ref"], "bat-1")
        self.assertEqual(hit["returned_card_ref"], "v-opp")
        self.assertEqual(hit["returned_controller"], "p3")
        self.assertTrue(hit["returned_tapped"])

        # Exiled card missing -> still sacrifices Bat.
        hit_missing = resolve_timothar_bat_combat_damage(
            tokens[0],
            is_combat_damage=True,
            damaged_is_player=True,
            exile_zone=(),
        )
        self.assertEqual(hit_missing["sacrifice_token_ref"], "bat-1")
        self.assertIsNone(hit_missing["returned_card_ref"])
        self.assertTrue(hit_missing["exiled_card_missing"])

    def test_trenzalore_clocktower_mana_and_wheel(self) -> None:
        state = TrenzaloreClocktowerState(source_ref="tc-1", controller="p1")
        state1, mana_out = activate_clocktower_mana(state)
        self.assertTrue(mana_out["activated"])
        self.assertEqual(mana_out["mana_added"], "U")
        self.assertEqual(state1.time_counters, 1)
        self.assertTrue(state1.tapped)
        self.assertEqual(TrenzaloreClocktowerState.from_dict(state1.to_dict()), state1)

        # Reject wheel without 12 counters or without Time Lord.
        _, no_tl = activate_clocktower_wheel(
            TrenzaloreClocktowerState(source_ref="tc-1", controller="p1", time_counters=12),
            controls_time_lord=False,
            can_pay_1u=True,
            hand=("h1",),
            graveyard=("g1",),
            library=("l1",),
        )
        self.assertEqual(no_tl["reason"], "no_time_lord")

        _, low = activate_clocktower_wheel(
            TrenzaloreClocktowerState(source_ref="tc-1", controller="p1", time_counters=11),
            controls_time_lord=True,
            can_pay_1u=True,
            hand=("h1",),
            graveyard=("g1",),
            library=("l1",),
        )
        self.assertEqual(low["reason"], "insufficient_time_counters")

        # Valid activation shuffles hand + graveyard + library, draws 7, exiles source.
        ready = TrenzaloreClocktowerState(source_ref="tc-1", controller="p1", time_counters=12)
        hand = ("h1", "h2")
        gy = ("g1", "g2")
        lib = ("l1", "l2", "l3", "l4", "l5")
        after, w_out = activate_clocktower_wheel(
            ready,
            controls_time_lord=True,
            can_pay_1u=True,
            hand=hand,
            graveyard=gy,
            library=lib,
            seed=42,
        )
        self.assertTrue(w_out["activated"])
        self.assertTrue(after.exiled)
        self.assertEqual(after.time_counters, 0)
        self.assertEqual(len(w_out["drawn"]), 7)
        self.assertEqual(len(w_out["remaining_library"]), 2)
        self.assertEqual(
            set(w_out["drawn"]).union(w_out["remaining_library"]),
            set(hand) | set(gy) | set(lib),
        )

    def test_ugins_mastery_cast_and_attack_triggers(self) -> None:
        lib = [{"object_ref": "m1", "name": "Eldrazi", "types": ("Creature",), "mana_cost": "{6}"}]
        # Colored creature does not trigger.
        _, _, colored_out = resolve_ugins_mastery_cast_trigger(
            mastery_controller="p1",
            caster="p1",
            spell={"types": ("Creature",), "colors": ("G",)},
            library=lib,
        )
        self.assertFalse(colored_out["triggered"])

        # Colorless creature triggers manifest.
        perm, rem, cast_out = resolve_ugins_mastery_cast_trigger(
            mastery_controller="p1",
            caster="p1",
            spell={"types": ("Creature",), "colors": ()},
            library=lib,
            manifest_order=1,
        )
        self.assertTrue(cast_out["manifested"])
        assert perm is not None
        self.assertEqual(rem, ())

        # Attack power 5 does not trigger.
        unchanged, low_atk = resolve_ugins_mastery_attack_trigger(
            mastery_controller="p1",
            attackers=({"controller": "p1", "power": 5},),
            target_face_down=perm,
        )
        self.assertFalse(low_atk["triggered"])
        assert unchanged is not None
        self.assertTrue(unchanged.face_down)

        # Attack power 6 turns face up.
        turned, ok_atk = resolve_ugins_mastery_attack_trigger(
            mastery_controller="p1",
            attackers=({"controller": "p1", "power": 4}, {"controller": "p1", "power": 2}),
            target_face_down=perm,
        )
        self.assertTrue(ok_atk["turned_face_up"])
        assert turned is not None
        self.assertFalse(turned.face_down)

    def test_ukkima_unblockable_partner_and_ltb(self) -> None:
        self.assertFalse(ukkima_can_be_blocked({"keywords": ("Flying", "Reach")}))

        etb_found = resolve_ukkima_partner_with_etb(
            target_player_valid=True,
            accept_search=True,
            target_library=("Forest", CAZUR_NAME, "Swamp"),
            seed=7,
        )
        self.assertTrue(etb_found["found"])
        self.assertTrue(etb_found["shuffled"])
        self.assertEqual(etb_found["hand_added"], CAZUR_NAME)
        self.assertNotIn(CAZUR_NAME, etb_found["remaining_library"])

        # LTB positive, negative, fizzle, and simultaneous SBA loss.
        pos = resolve_ukkima_ltb_trigger(last_known_power=5, target_player_legal=True)
        self.assertEqual((pos["damage"], pos["life_gain"]), (5, 5))

        neg = resolve_ukkima_ltb_trigger(last_known_power=-3, target_player_legal=True)
        self.assertEqual((neg["damage"], neg["life_gain"]), (0, 0))

        fizzle = resolve_ukkima_ltb_trigger(last_known_power=5, target_player_legal=False)
        self.assertFalse(fizzle["resolved"])
        self.assertEqual((fizzle["damage"], fizzle["life_gain"]), (0, 0))

        sba = resolve_ukkima_ltb_trigger(
            last_known_power=5,
            target_player_legal=True,
            controller_lost_sba=True,
        )
        self.assertFalse(sba["went_on_stack"])
        self.assertEqual((sba["damage"], sba["life_gain"]), (0, 0))


if __name__ == "__main__":
    unittest.main()
