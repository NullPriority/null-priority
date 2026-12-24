from __future__ import annotations

import unittest

from quorune.rules.p2_b41 import (
    AttachedPermanentInfo,
    CELL_COUNTER,
    CHARGE_COUNTER,
    CreatureModificationState,
    FAMILY_ID,
    P2B41Error,
    P2_B41_CARDS,
    P2_B41_SPEC_TABLE,
    PLUS_ONE_COUNTER,
    REYHAN_ENTRY_PLUS_ONE_COUNTERS,
    ReyhanTransferTrigger,
    RoseRoomTurnState,
    SEPHIROTH_BASE_POWER,
    SEPHIROTH_BASE_TOUGHNESS,
    SEPHIROTH_REUNION_GENERIC_COST,
    SETZER_TREASURE_COUNT,
    SEVEN_OF_NINE_CHARGE_COUNTERS,
    THE_BLACKJACK_TOKEN_SPEC,
    TREASURE_TOKEN_SPEC,
    activate_the_reunion,
    build_reyhan_death_or_command_trigger,
    can_activate_seven_of_nine,
    compute_layer7_pt,
    has_partner_keyword,
    is_creature_modified,
    record_rose_room_countered_trigger,
    resolve_jenova_cells_attack_trigger,
    resolve_reyhan_transfer,
    resolve_rose_room_alliance,
    resolve_rose_room_reflexive_damage,
    resolve_ruinous_intrusion,
    resolve_scrap_mastery,
    resolve_setzer_coin_flip_win,
    resolve_setzer_etb,
    resolve_setzer_vehicle_combat_damage,
    resolve_seven_of_nine_draw_discard,
    resolve_seven_of_nine_reflexive_trigger,
    reyhan_entry_counters,
    should_trigger_rose_room_alliance,
)


class P2B41MetadataTests(unittest.TestCase):
    def test_metadata_table_matches_cards(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b41")
        self.assertEqual(len(P2_B41_CARDS), 7)
        self.assertEqual(set(P2_B41_SPEC_TABLE.keys()), set(P2_B41_CARDS))
        for card_name, entry in P2_B41_SPEC_TABLE.items():
            self.assertEqual(entry["family"], FAMILY_ID, card_name)
            self.assertTrue(entry["oracle_id"], card_name)
            self.assertTrue(entry["capability_id"], card_name)
            self.assertTrue(entry["official_rules"], card_name)


class ReyhanTests(unittest.TestCase):
    def test_entry_counters_and_partner(self) -> None:
        self.assertEqual(reyhan_entry_counters(), {PLUS_ONE_COUNTER: REYHAN_ENTRY_PLUS_ONE_COUNTERS})
        self.assertEqual(REYHAN_ENTRY_PLUS_ONE_COUNTERS, 3)
        self.assertTrue(has_partner_keyword(("Partner",)))
        self.assertFalse(has_partner_keyword(("Flying",)))

    def test_pre_sba_minus_one_counters_ruling(self) -> None:
        # Ruling 2020-11-10 (#19966): 3 +1/+1 counters and 6 simultaneous -1/-1 counters -> 3.
        trig = build_reyhan_death_or_command_trigger(
            reyhan_controller="p1",
            departed_object_id="reyhan_1",
            departed_logical_object_id="log_reyhan_1",
            departed_controller="p1",
            departed_is_creature=True,
            from_zone="battlefield",
            to_zone="graveyard",
            plus_one_counters_before_sba=3,
        )
        self.assertIsNotNone(trig)
        assert trig is not None
        self.assertEqual(ReyhanTransferTrigger.from_dict(trig.to_dict()), trig)

        res = resolve_reyhan_transfer(
            trig,
            accept=True,
            target_id="bear_1",
            target_logical_object_id="log_bear_1",
            target_is_creature=True,
            target_on_battlefield=True,
        )
        self.assertTrue(res.accepted)
        self.assertFalse(res.fizzled)
        self.assertEqual(res.counters_placed, 3)

    def test_command_zone_decline_and_fizzle(self) -> None:
        trig = build_reyhan_death_or_command_trigger(
            reyhan_controller="p1",
            departed_object_id="cmd_1",
            departed_logical_object_id="log_cmd_1",
            departed_controller="p1",
            departed_is_creature=True,
            from_zone="battlefield",
            to_zone="command",
            plus_one_counters_before_sba=5,
        )
        self.assertIsNotNone(trig)
        assert trig is not None
        declined = resolve_reyhan_transfer(trig, accept=False, target_id="bear_1")
        self.assertFalse(declined.accepted)
        self.assertEqual(declined.counters_placed, 0)

        fizzled_self = resolve_reyhan_transfer(
            trig,
            accept=True,
            target_id="cmd_1",
            target_logical_object_id="log_cmd_1",
        )
        self.assertTrue(fizzled_self.fizzled)
        self.assertEqual(fizzled_self.counters_placed, 0)

        self.assertIsNone(
            build_reyhan_death_or_command_trigger(
                reyhan_controller="p1",
                departed_object_id="x",
                departed_logical_object_id="log_x",
                departed_controller="p1",
                departed_is_creature=True,
                from_zone="battlefield",
                to_zone="graveyard",
                plus_one_counters_before_sba=0,
            )
        )
        self.assertIsNone(
            build_reyhan_death_or_command_trigger(
                reyhan_controller="p1",
                departed_object_id="opp",
                departed_logical_object_id="log_opp",
                departed_controller="p2",
                departed_is_creature=True,
                from_zone="battlefield",
                to_zone="graveyard",
                plus_one_counters_before_sba=2,
            )
        )


class RoseRoomTreasurerTests(unittest.TestCase):
    def test_alliance_counts_resolutions_and_reflexive_damage(self) -> None:
        st = RoseRoomTurnState(turn_number=3, source_object_id="rrt_1", source_controller="p1")
        # Self entering does not trigger.
        self.assertFalse(
            should_trigger_rose_room_alliance(
                st, entering_object_id="rrt_1", entering_controller="p1", entering_is_creature=True
            )
        )
        # 1st resolution -> Treasure.
        r1 = resolve_rose_room_alliance(
            st, entering_object_id="c1", entering_controller="p1", entering_is_creature=True
        )
        self.assertEqual(r1.created_treasure_count, 1)
        self.assertEqual(r1.state.resolved_count, 1)
        # Countered trigger does NOT increment resolved_count.
        after_counter = record_rose_room_countered_trigger(r1.state)
        self.assertEqual(after_counter.resolved_count, 1)
        # 2nd resolution -> still Treasure.
        r2 = resolve_rose_room_alliance(
            after_counter, entering_object_id="c2", entering_controller="p1", entering_is_creature=True
        )
        self.assertEqual(r2.created_treasure_count, 1)
        self.assertEqual(r2.state.resolved_count, 2)
        # 3rd resolution declined -> no reflexive trigger.
        r3_dec = resolve_rose_room_alliance(
            r2.state, entering_object_id="c3", entering_controller="p1", entering_is_creature=True, pay_x=None
        )
        self.assertTrue(r3_dec.offered_x_payment)
        self.assertIsNone(r3_dec.reflexive_trigger)
        # 4th resolution paid X=4 -> reflexive damage trigger with LKI.
        r4 = resolve_rose_room_alliance(
            r3_dec.state, entering_object_id="c4", entering_controller="p1", entering_is_creature=True, pay_x=4
        )
        self.assertIsNotNone(r4.reflexive_trigger)
        assert r4.reflexive_trigger is not None
        self.assertTrue(r4.reflexive_trigger.target_chosen_on_stack)
        dmg = resolve_rose_room_reflexive_damage(
            r4.reflexive_trigger,
            target_id="p2",
            target_legal=True,
            source_still_on_battlefield=False,
        )
        self.assertFalse(dmg.fizzled)
        self.assertTrue(dmg.source_on_battlefield_used_lki)
        self.assertEqual(dmg.damage_dealt, 4)
        self.assertEqual(RoseRoomTurnState.from_dict(r4.state.to_dict()), r4.state)


class RuinousIntrusionTests(unittest.TestCase):
    def test_happy_path_and_partial_legality(self) -> None:
        ok = resolve_ruinous_intrusion(
            caster="p1",
            target_permanent_id="art_1",
            target_permanent_types="Artifact",
            target_permanent_legal=True,
            target_permanent_lki_mana_value=5,
            target_creature_id="elf_1",
            target_creature_controller="p1",
            target_creature_legal=True,
        )
        self.assertFalse(ok.fizzled)
        self.assertEqual(ok.exiled_permanent_id, "art_1")
        self.assertEqual(ok.counters_placed, 5)

        # Illegal creature still exiles the artifact.
        no_creature = resolve_ruinous_intrusion(
            caster="p1",
            target_permanent_id="ench_1",
            target_permanent_types=("Enchantment",),
            target_permanent_legal=True,
            target_permanent_lki_mana_value=3,
            target_creature_id="elf_1",
            target_creature_controller="p1",
            target_creature_legal=False,
        )
        self.assertFalse(no_creature.fizzled)
        self.assertEqual(no_creature.exiled_permanent_id, "ench_1")
        self.assertEqual(no_creature.counters_placed, 0)

        # Replacement prevented exile -> X=0.
        not_exiled = resolve_ruinous_intrusion(
            caster="p1",
            target_permanent_id="art_2",
            target_permanent_types="Artifact",
            target_permanent_legal=True,
            target_permanent_lki_mana_value=6,
            target_creature_id="elf_1",
            target_creature_controller="p1",
            target_creature_legal=True,
            exiled_this_way=False,
        )
        self.assertIsNone(not_exiled.exiled_permanent_id)
        self.assertEqual(not_exiled.counters_placed, 0)

        # Both illegal -> fizzles.
        fizzled = resolve_ruinous_intrusion(
            caster="p1",
            target_permanent_id="art_3",
            target_permanent_types="Artifact",
            target_permanent_legal=False,
            target_permanent_lki_mana_value=4,
            target_creature_id="elf_1",
            target_creature_controller="p1",
            target_creature_legal=False,
        )
        self.assertTrue(fizzled.fizzled)


class ScrapMasteryTests(unittest.TestCase):
    def test_replacement_exile_on_sacrifice_does_not_return(self) -> None:
        # Ruling 2014-11-07 (#31273).
        res = resolve_scrap_mastery(
            active_players=("p1", "p2"),
            graveyard_artifacts_by_player={"p1": ("gy_sol_ring", "gy_signet"), "p2": ("gy_boots",)},
            battlefield_artifacts_by_player={"p1": ("bf_relic", "bf_rock"), "p2": ("bf_sword",)},
            sacrifice_replacement_exiled_ids=("bf_relic",),
            removed_from_exile_before_return_ids=("gy_signet",),
        )
        self.assertEqual(res.exiled_from_graveyard["p1"], ("gy_sol_ring", "gy_signet"))
        self.assertEqual(res.replacement_exiled_on_sacrifice["p1"], ("bf_relic",))
        self.assertEqual(res.sacrificed_artifacts["p1"], ("bf_rock",))
        self.assertEqual(res.returned_to_battlefield["p1"], ("gy_sol_ring",))
        self.assertEqual(res.returned_to_battlefield["p2"], ("gy_boots",))


class SephirothFallenHeroTests(unittest.TestCase):
    def test_modified_rules_per_2025_06_06_rulings(self) -> None:
        # Opponent-controlled Aura does NOT count (#64129).
        self.assertFalse(
            is_creature_modified(
                controller="p1",
                attached_auras=(AttachedPermanentInfo("aura_1", "p2", "aura"),),
            )
        )
        # Own Aura counts.
        self.assertTrue(
            is_creature_modified(
                controller="p1",
                attached_auras=(AttachedPermanentInfo("aura_2", "p1", "aura"),),
            )
        )
        # Opponent-controlled Equipment DOES count (#64130).
        self.assertTrue(
            is_creature_modified(
                controller="p1",
                attached_equipment=(AttachedPermanentInfo("eq_1", "p2", "equipment"),),
            )
        )
        # Any counter counts (#64131).
        self.assertTrue(is_creature_modified(controller="p1", counters={CELL_COUNTER: 1}))

    def test_jenova_cells_layer7_and_reunion(self) -> None:
        c_plain = CreatureModificationState(object_id="plain_1", controller="p1", counters={})
        c_mod = CreatureModificationState(object_id="mod_1", controller="p1", counters={"+1/+1": 1})
        jenova = resolve_jenova_cells_attack_trigger(
            controller="p1",
            creatures=(c_plain, c_mod),
            counter_target_id="plain_1",
            counter_target_legal=True,
        )
        self.assertTrue(jenova.cell_counter_placed)
        self.assertEqual(jenova.affected_modified_creature_ids, ("plain_1", "mod_1"))
        self.assertEqual((jenova.base_power, jenova.base_toughness), (SEPHIROTH_BASE_POWER, SEPHIROTH_BASE_TOUGHNESS))

        # Layer 7b overwrites previous set P/T; Layer 7c and +1/+1 counters still apply (#64132).
        self.assertEqual(
            compute_layer7_pt(
                base_power=1,
                base_toughness=1,
                set_base_pt_effects=((3, 3), (7, 5)),
                pt_modifiers=((2, 0),),
                plus_one_counters=2,
            ),
            (11, 7),
        )

        # The Reunion: fails on unmodified creature or wrong zone, succeeds when modified in graveyard.
        denied_unmod = activate_the_reunion(
            sephiroth_object_id="seph_1",
            sephiroth_zone="graveyard",
            owner="p1",
            activator="p1",
            sacrifice_creature=c_plain,
            generic_mana_available=SEPHIROTH_REUNION_GENERIC_COST,
        )
        self.assertFalse(denied_unmod.activated)

        ok = activate_the_reunion(
            sephiroth_object_id="seph_1",
            sephiroth_zone="graveyard",
            owner="p1",
            activator="p1",
            sacrifice_creature=c_mod,
            generic_mana_available=SEPHIROTH_REUNION_GENERIC_COST,
        )
        self.assertTrue(ok.activated)
        self.assertTrue(ok.returned_tapped)
        self.assertEqual(ok.sacrificed_creature_id, "mod_1")


class SetzerTests(unittest.TestCase):
    def test_etb_blackjack_vehicle_flip_and_treasures(self) -> None:
        etb = resolve_setzer_etb(controller="p1")
        self.assertEqual(etb.token_spec, THE_BLACKJACK_TOKEN_SPEC)
        self.assertFalse(etb.tapped)

        flip_win = resolve_setzer_vehicle_combat_damage(
            setzer_controller="p1",
            damaging_controller="p1",
            damaging_types="Token Legendary Artifact — Vehicle",
            damage_amount=3,
            target_is_player=True,
            flip_outcome="win",
        )
        self.assertTrue(flip_win.triggered)
        self.assertTrue(flip_win.triggers_treasure_ability)

        treasures = resolve_setzer_coin_flip_win(controller="p1", won=True, flip_has_winner=True)
        self.assertIsNotNone(treasures)
        assert treasures is not None
        self.assertEqual(treasures.token_spec, TREASURE_TOKEN_SPEC)
        self.assertEqual(treasures.count, SETZER_TREASURE_COUNT)
        self.assertTrue(treasures.tapped)

        # Ruling 2025-06-06 (#54584): heads/tails-only flips do NOT trigger.
        self.assertIsNone(
            resolve_setzer_coin_flip_win(controller="p1", won=True, flip_has_winner=False)
        )


class SevenOfNineTests(unittest.TestCase):
    def test_activation_loot_and_reflexive_charge_counters(self) -> None:
        ok, err = can_activate_seven_of_nine(on_battlefield=True, tapped=False, summoning_sick=False)
        self.assertTrue(ok)
        self.assertIsNone(err)
        sick, _ = can_activate_seven_of_nine(on_battlefield=True, tapped=False, summoning_sick=True)
        self.assertFalse(sick)

        # Land discard -> no reflexive trigger.
        land_loot = resolve_seven_of_nine_draw_discard(
            source_object_id="seven_1",
            source_controller="p1",
            drawn_card_id="c1",
            discarded_card_id="island_1",
            discarded_card_types="Basic Land — Island",
        )
        self.assertFalse(land_loot.discarded_is_nonland)
        self.assertIsNone(land_loot.reflexive_trigger)

        # Nonland discard -> reflexive trigger (up to one target artifact, 2 charge counters).
        nonland_loot = resolve_seven_of_nine_draw_discard(
            source_object_id="seven_1",
            source_controller="p1",
            drawn_card_id="c2",
            discarded_card_id="opt_1",
            discarded_card_types="Instant",
        )
        self.assertIsNotNone(nonland_loot.reflexive_trigger)
        assert nonland_loot.reflexive_trigger is not None
        self.assertTrue(nonland_loot.reflexive_trigger.target_chosen_on_stack)
        self.assertEqual(nonland_loot.reflexive_trigger.amount, SEVEN_OF_NINE_CHARGE_COUNTERS)

        # Zero targets is valid ("up to one").
        zero = resolve_seven_of_nine_reflexive_trigger(nonland_loot.reflexive_trigger, target_id=None)
        self.assertFalse(zero.fizzled)
        self.assertEqual(zero.counters_placed, 0)

        placed = resolve_seven_of_nine_reflexive_trigger(
            nonland_loot.reflexive_trigger,
            target_id="chalice_1",
            target_is_artifact=True,
            target_on_battlefield=True,
        )
        self.assertFalse(placed.fizzled)
        self.assertEqual(placed.counter_name, CHARGE_COUNTER)
        self.assertEqual(placed.counters_placed, 2)

        with self.assertRaises(P2B41Error):
            resolve_setzer_vehicle_combat_damage(
                setzer_controller="p1",
                damaging_controller="p1",
                damaging_types="Vehicle",
                damage_amount=3,
                target_is_player=True,
                flip_outcome="heads",
            )


if __name__ == "__main__":
    unittest.main()
