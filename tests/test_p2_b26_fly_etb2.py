"""Tests for the ``p2-b26-fly-etb2`` shared-mechanic flying/ETB/token family."""
from __future__ import annotations

import random
import unittest

from quorune.bloodthirst import BloodthirstError, BloodthirstSpec
from quorune.rules.p2_b26_fly_etb2 import (
    BLOODLORD_BLOODTHIRST,
    FAMILY_CARDS,
    FAMILY_ID,
    FELISA_INKLING_TOKEN_DEFINITION,
    GUARDIAN_SCALELORD_PRINTED_BELOW_BACKUP,
    MENTOR_CAPABILITY,
    PARTY_TYPES,
    REUSED_CAPABILITIES,
    EsixTurnState,
    apnap_order,
    bloodlord_grants_bloodthirst,
    can_apply_esix_replacement,
    celes_graveyard_entry_triggers,
    ebony_fly_entry_state,
    estinien_noncreature_cast_triggers,
    estinien_second_main_count,
    felisa_mentor_can_target,
    felisa_total_counters,
    is_legal_ebony_fly_attack_target,
    is_legal_scalelord_reanimate_target,
    record_token_created_before_esix,
    resolve_bloodlord_bloodthirst_entry,
    resolve_celes_counter_trigger,
    resolve_celes_etb,
    resolve_ebony_fly_animate,
    resolve_ebony_fly_attack_trigger,
    resolve_esix_token_creation,
    resolve_estinien_cast_trigger,
    resolve_estinien_second_main,
    resolve_felisa_death_trigger,
    resolve_felisa_mentor,
    resolve_guardian_scalelord_backup,
    resolve_harper_recruiter_attack,
    resolve_scalelord_attack_reanimate,
    snapshot_guardian_scalelord_backup,
    state_replay_hash,
    validate_harper_recruiter_picks,
)
from quorune.rules.p2_flyers_a import COMBAT_CALLIGRAPHER_TOKEN_DEFINITION
from quorune.rules.temporary_ability_grant import BACKUP_CAPABILITY


class P2B26FlyEtb2Tests(unittest.TestCase):
    def test_p2_b26_fly_etb2_family_metadata_and_reused_owners(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b26-fly-etb2")
        self.assertEqual(len(FAMILY_CARDS), 8)
        self.assertEqual(BLOODLORD_BLOODTHIRST, BloodthirstSpec(3))
        self.assertEqual(FELISA_INKLING_TOKEN_DEFINITION, COMBAT_CALLIGRAPHER_TOKEN_DEFINITION)
        self.assertIn(BACKUP_CAPABILITY, REUSED_CAPABILITIES)
        self.assertIn(MENTOR_CAPABILITY, REUSED_CAPABILITIES)
        self.assertEqual(apnap_order(("p1", "p2", "p3", "p4"), "p2"), ("p2", "p3", "p4", "p1"))
        self.assertEqual(PARTY_TYPES, ("cleric", "rogue", "warrior", "wizard"))

    def test_bloodlord_of_vaasgoth_grant_filters_and_cumulative_bloodthirst(self) -> None:
        # Vampire creature spell cast by controller -> granted
        self.assertTrue(
            bloodlord_grants_bloodthirst(
                "p1",
                {"controller": "p1", "cast": True, "is_token": False, "is_creature": True, "types": ["Creature"], "subtypes": ["Vampire"]},
            )
        )
        # Phantasmal Image (copy-on-entry Illusion) -> NOT a Vampire creature spell
        self.assertFalse(
            bloodlord_grants_bloodthirst(
                "p1",
                {"controller": "p1", "cast": True, "is_token": False, "is_creature": True, "types": ["Creature"], "subtypes": ["Illusion"], "may_copy_vampire": True},
            )
        )
        # Token or non-cast entry -> NOT granted
        self.assertFalse(
            bloodlord_grants_bloodthirst(
                "p1",
                {"controller": "p1", "cast": False, "is_token": False, "types": ["Creature"], "subtypes": ["Vampire"]},
            )
        )
        self.assertFalse(
            bloodlord_grants_bloodthirst(
                "p1",
                {"controller": "p1", "cast": True, "is_token": True, "types": ["Creature"], "subtypes": ["Vampire"]},
            )
        )
        # Cumulative: printed bloodthirst 1 + Bloodlord bloodthirst 3 = 4 counters
        res = resolve_bloodlord_bloodthirst_entry("bl-1", (BloodthirstSpec(1),), opponent_damaged=True, bloodlord_grants=1)
        self.assertEqual(res["counters_placed"], 4)
        self.assertEqual(res["instances"], (1, 3))
        # No opponent damaged this turn -> 0 counters
        res_none = resolve_bloodlord_bloodthirst_entry("bl-2", (BloodthirstSpec(1),), opponent_damaged=False, bloodlord_grants=1)
        self.assertEqual(res_none["counters_placed"], 0)
        # Invalid bloodthirst value rejected
        with self.assertRaises((BloodthirstError, ValueError)):
            resolve_bloodlord_bloodthirst_entry("bl-3", (0,), opponent_damaged=True)

    def test_celes_etb_discard_any_including_zero_and_batch_graveyard_trigger(self) -> None:
        hand = [{"id": "h1"}, {"id": "h2"}, {"id": "h3"}]
        lib = [{"id": "l1"}, {"id": "l2"}, {"id": "l3"}, {"id": "l4"}]
        # Zero discards -> draw 1
        res0 = resolve_celes_etb("celes-1", hand, (), lib)
        self.assertEqual(len(res0.discarded_cards), 0)
        self.assertEqual([c["id"] for c in res0.drawn_cards], ["l1"])
        self.assertEqual(res0.failed_draws, 0)

        # Two discards -> draw 3
        res2 = resolve_celes_etb("celes-2", hand, ("h1", "h3"), lib)
        self.assertEqual([c["id"] for c in res2.discarded_cards], ["h1", "h3"])
        self.assertEqual([c["id"] for c in res2.drawn_cards], ["l1", "l2", "l3"])
        self.assertEqual([c["id"] for c in res2.remaining_hand], ["h2", "l1", "l2", "l3"])

        # Short library reports failed_draws
        res_short = resolve_celes_etb("celes-3", hand, ("h1", "h2"), [{"id": "only"}])
        self.assertEqual(res_short.draw_attempted, 3)
        self.assertEqual(res_short.failed_draws, 2)

        # Batch trigger excludes Celes itself, fires once for mixed batch containing a graveyard entrant
        self.assertEqual(
            celes_graveyard_entry_triggers(
                "celes",
                "p1",
                [{"id": "celes", "controller": "p1", "types": ["Creature"], "from_zone": "graveyard"}],
            ),
            (False, ()),
        )
        fires, qids = celes_graveyard_entry_triggers(
            "celes",
            "p1",
            [
                {"id": "c1", "controller": "p1", "types": ["Creature"], "from_zone": "hand"},
                {"id": "c2", "controller": "p1", "types": ["Creature"], "from_zone": "graveyard"},
                {"id": "c3", "controller": "p1", "types": ["Creature"], "from_zone": "stack", "cast_from_zone": "graveyard"},
                {"id": "opp", "controller": "p2", "types": ["Creature"], "from_zone": "graveyard"},
            ],
        )
        self.assertTrue(fires)
        self.assertEqual(qids, ("c2", "c3"))

        updated, affected = resolve_celes_counter_trigger(
            "celes-trig",
            "p1",
            [
                {"id": "celes", "controller": "p1", "types": ["Creature"], "counters": {}},
                {"id": "c1", "controller": "p1", "types": ["Creature"], "counters": {"+1/+1": 1}},
                {"id": "opp", "controller": "p2", "types": ["Creature"], "counters": {}},
            ],
        )
        self.assertEqual(affected, ("celes", "c1"))
        self.assertEqual(updated[0]["counters"]["+1/+1"], 1)
        self.assertEqual(updated[1]["counters"]["+1/+1"], 2)
        self.assertEqual(updated[2]["counters"], {})

    def test_ebony_fly_entry_roll_modification_decline_and_attack_grant(self) -> None:
        entered = ebony_fly_entry_state({"id": "fly", "types": ["Artifact"], "tapped": False})
        self.assertTrue(entered["tapped"])

        accepted = resolve_ebony_fly_animate(
            "fly-anim",
            "p1",
            seed="seed-b26",
            instruction_key="ebony-fly:1",
            permanent=entered,
            accept_animate=True,
            extra_rolls=1,
            ignore_lowest=1,
            result_modifier=2,
        )
        self.assertTrue(accepted.became_creature)
        self.assertEqual(len(accepted.roll.samples), 2)
        self.assertEqual(len(accepted.roll.ignored_indices), 1)
        self.assertEqual(accepted.modified_result, accepted.natural_result + 2)
        self.assertEqual(accepted.updated_permanent["base_power"], accepted.modified_result)
        self.assertEqual(accepted.updated_permanent["base_toughness"], accepted.modified_result)
        self.assertIn("Insect", accepted.updated_permanent["subtypes"])
        self.assertIn("Flying", accepted.updated_permanent["granted_keywords_eot"])
        self.assertFalse(accepted.priority_window_after_roll)
        self.assertFalse(accepted.can_animate_later_without_reactivating)

        # Deterministic replay check
        replay = resolve_ebony_fly_animate(
            "fly-anim",
            "p1",
            seed="seed-b26",
            instruction_key="ebony-fly:1",
            permanent=entered,
            accept_animate=True,
            extra_rolls=1,
            ignore_lowest=1,
            result_modifier=2,
        )
        self.assertEqual(state_replay_hash(accepted.updated_permanent), state_replay_hash(replay.updated_permanent))

        # Declining does not animate and cannot be reversed later without reactivating
        declined = resolve_ebony_fly_animate(
            "fly-anim-2",
            "p1",
            seed="seed-b26",
            instruction_key="ebony-fly:2",
            permanent=entered,
            accept_animate=False,
        )
        self.assertFalse(declined.became_creature)
        self.assertNotIn("creature", [t.lower() for t in declined.updated_permanent["types"]])

        # Attack trigger targets another attacking creature only
        self.assertEqual(
            is_legal_ebony_fly_attack_target("fly", {"id": "fly", "types": ["Creature"], "attacking": True}),
            (False, "cannot_target_self"),
        )
        self.assertEqual(
            is_legal_ebony_fly_attack_target("fly", {"id": "c1", "types": ["Creature"], "attacking": False}),
            (False, "target_not_attacking"),
        )
        board, status = resolve_ebony_fly_attack_trigger(
            "fly",
            "c2",
            {
                "fly": {"id": "fly", "types": ["Artifact", "Creature"], "attacking": True},
                "c2": {"id": "c2", "types": ["Creature"], "attacking": True},
            },
        )
        self.assertEqual(status, "resolved")
        self.assertIn("Flying", board["c2"]["granted_keywords_eot"])

    def test_esix_first_time_replacement_treasure_legendary_decline_and_late_entry(self) -> None:
        state = EsixTurnState(controller_seat="p1", turn_number=3)
        treasure = {"name": "Treasure", "types": ["Artifact"], "subtypes": ["Treasure"], "is_token": True}
        legend = {
            "id": "koma",
            "name": "Koma, Cosmos Serpent",
            "type_line": "Legendary Creature — Serpent",
            "supertypes": ["Legendary"],
            "types": ["Creature"],
            "subtypes": ["Serpent"],
            "colors": ["G", "U"],
            "power": 6,
            "toughness": 6,
            "keywords": [],
        }

        # Accepting replaces noncreature Treasure tokens with legendary copies before entry modifiers
        res = resolve_esix_token_creation(
            state,
            active_seat="p1",
            creator_seat="p1",
            token_quantity=2,
            original_token=treasure,
            esix_id="esix",
            chosen_creature=legend,
            accept=True,
        )
        self.assertTrue(res["applied"])
        self.assertTrue(res["applies_before_entry_modifiers"])
        self.assertTrue(res["legend_rule_check_required"])
        self.assertEqual(len(res["tokens"]), 2)
        self.assertTrue(all(t["is_legendary"] and t["is_token"] and t["name"] == "Koma, Cosmos Serpent" for t in res["tokens"]))
        # Second token creation on same turn cannot trigger Esix again
        self.assertFalse(can_apply_esix_replacement(res["state"], active_seat="p1", creator_seat="p1", token_quantity=1))

        # Declining consumes the turn's window too
        declined = resolve_esix_token_creation(
            state,
            active_seat="p1",
            creator_seat="p1",
            token_quantity=1,
            original_token=treasure,
            esix_id="esix",
            accept=False,
        )
        self.assertTrue(declined["offered"])
        self.assertFalse(declined["applied"])
        self.assertFalse(can_apply_esix_replacement(declined["state"], active_seat="p1", creator_seat="p1", token_quantity=1))

        # Cannot copy Esix itself
        with self.assertRaises(ValueError):
            resolve_esix_token_creation(
                state,
                active_seat="p1",
                creator_seat="p1",
                token_quantity=1,
                original_token=treasure,
                esix_id="esix",
                chosen_creature={"id": "esix", "types": ["Creature"], "is_creature": True},
                accept=True,
            )

        # Tokens created before Esix entered block it for the rest of that turn
        blocked = record_token_created_before_esix(state, active_seat="p1", creator_seat="p1", token_quantity=1)
        self.assertFalse(can_apply_esix_replacement(blocked, active_seat="p1", creator_seat="p1", token_quantity=1))

    def test_estinien_noncreature_cast_and_second_main_combat_damage_count(self) -> None:
        self.assertTrue(estinien_noncreature_cast_triggers("p1", {"controller": "p1", "types": ["Instant"]}))
        self.assertFalse(estinien_noncreature_cast_triggers("p1", {"controller": "p1", "types": ["Creature", "Artifact"]}))
        cast_res = resolve_estinien_cast_trigger(
            "est-1",
            {"id": "est", "counters": {}, "granted_keywords_eot": []},
            triggering_spell_countered=True,
        )
        self.assertTrue(cast_res["resolves_before_spell"])
        self.assertTrue(cast_res["triggering_spell_countered"])
        self.assertEqual(cast_res["updated_permanent"]["counters"]["+1/+1"], 1)
        self.assertIn("Flying", cast_res["updated_permanent"]["granted_keywords_eot"])

        events = [
            # Estinien hits p2 twice -> counts once
            {"is_combat": True, "amount": 3, "target_player": "p2", "source_id": "est", "source_subtypes": ["Elf", "Warrior"]},
            {"is_combat": True, "amount": 4, "target_player": "p2", "source_id": "est", "source_subtypes": ["Elf", "Warrior"]},
            # Dragon hits p3 -> counts
            {"is_combat": True, "amount": 5, "target_player": "p3", "source_id": "d1", "source_subtypes": ["Dragon"]},
            # Noncombat Dragon damage to p4 -> excluded
            {"is_combat": False, "amount": 5, "target_player": "p4", "source_id": "d1", "source_subtypes": ["Dragon"]},
            # Self-damage -> excluded
            {"is_combat": True, "amount": 2, "target_player": "p1", "source_id": "d1", "source_subtypes": ["Dragon"]},
        ]
        count, hit = estinien_second_main_count("est", "p1", ("p1", "p2", "p3", "p4"), events)
        self.assertEqual(count, 2)
        self.assertEqual(hit, ("p2", "p3"))
        main2 = resolve_estinien_second_main("est-m2", "est", "p1", "p1", "second_main", ("p1", "p2", "p3", "p4"), events)
        self.assertTrue(main2["triggered"])
        self.assertEqual(main2["draw_cards"], 2)
        self.assertEqual(main2["lose_life"], 2)
        main1 = resolve_estinien_second_main("est-m1", "est", "p1", "p1", "first_main", ("p1", "p2", "p3", "p4"), events)
        self.assertFalse(main1["triggered"])

    def test_felisa_mentor_last_known_and_all_counter_kinds_inkling_tokens(self) -> None:
        self.assertEqual(
            felisa_mentor_can_target("felisa", 3, {"id": "c1", "types": ["Creature"], "attacking": True, "power": 3}),
            (False, "target_power_not_less"),
        )
        # Source left battlefield (mentor_current_power=None) -> uses last-known power 3
        updated, status, meta = resolve_felisa_mentor(
            "fel-m1",
            "felisa",
            mentor_current_power=None,
            mentor_last_known_power=3,
            target_creature={"id": "c1", "types": ["Creature"], "attacking": True, "power": 2, "counters": {}},
        )
        self.assertEqual(status, "resolved")
        self.assertTrue(meta["used_last_known_power"])
        self.assertEqual(updated["counters"]["+1/+1"], 1)

        # Second mentor sees boosted power 3 -> does nothing
        _, status2, _ = resolve_felisa_mentor(
            "fel-m2",
            "m2",
            mentor_current_power=3,
            mentor_last_known_power=3,
            target_creature={"id": "c1", "types": ["Creature"], "attacking": True, "power": 3, "counters": {"+1/+1": 1}},
        )
        self.assertEqual(status2, "fizzled:target_power_not_less")

        # Counts ALL counter kinds (+1/+1, shield, flying)
        dying = {"id": "n1", "controller": "p1", "types": ["Creature"], "is_token": False, "counters": {"+1/+1": 2, "shield": 1, "flying": 1}}
        self.assertEqual(felisa_total_counters(dying), 4)
        death_res = resolve_felisa_death_trigger("fel-d1", "p1", dying)
        self.assertTrue(death_res["triggered"])
        self.assertEqual(death_res["quantity"], 4)
        self.assertTrue(death_res["tapped"])
        self.assertEqual(death_res["token"]["name"], "Inkling Token")
        self.assertEqual(death_res["token"]["characteristics"]["colors"], ["W", "B"])

        # Token dying does NOT trigger Felisa
        tok_res = resolve_felisa_death_trigger(
            "fel-d2",
            "p1",
            {"id": "t1", "controller": "p1", "types": ["Creature"], "is_token": True, "counters": {"+1/+1": 3}},
        )
        self.assertFalse(tok_res["triggered"])

    def test_guardian_scalelord_backup_snapshot_and_reanimate(self) -> None:
        snap = snapshot_guardian_scalelord_backup("gs", gained_abilities_ignored=("Haste", "Deathtouch"))
        self.assertEqual(snap.printed_abilities, GUARDIAN_SCALELORD_PRINTED_BELOW_BACKUP)
        self.assertEqual(snap.capability, BACKUP_CAPABILITY)

        # Self target -> counter only, no extra granted abilities
        self_u, self_added = resolve_guardian_scalelord_backup(snap, {"id": "gs", "counters": {}})
        self.assertEqual(self_u["counters"]["+1/+1"], 1)
        self.assertEqual(self_added, ())

        # Other creature -> counter + printed abilities only (no Haste/Deathtouch)
        other_u, other_added = resolve_guardian_scalelord_backup(snap, {"id": "c1", "counters": {}})
        self.assertEqual(other_u["counters"]["+1/+1"], 1)
        self.assertEqual(other_added, GUARDIAN_SCALELORD_PRINTED_BELOW_BACKUP)

        gy = [
            {"id": "land1", "owner": "p1", "zone": "graveyard", "types": ["Land"], "mana_value": 0},
            {"id": "big1", "owner": "p1", "zone": "graveyard", "types": ["Creature"], "mana_value": 5},
            {"id": "art1", "owner": "p1", "zone": "graveyard", "types": ["Artifact"], "mana_value": 4},
        ]
        self.assertEqual(is_legal_scalelord_reanimate_target(gy[0], attacker_power=4, owner_seat="p1"), (False, "target_is_land"))
        self.assertEqual(is_legal_scalelord_reanimate_target(gy[1], attacker_power=4, owner_seat="p1"), (False, "mana_value_exceeds_power"))
        rean = resolve_scalelord_attack_reanimate("gs-atk", "gs", attacker_power=4, owner_seat="p1", graveyard=gy, target_card_id="art1")
        self.assertEqual(rean["status"], "resolved")
        self.assertEqual(rean["returned_card"]["zone"], "battlefield")
        self.assertEqual(rean["returned_card"]["controller"], "p1")

    def test_harper_recruiter_party_picks_and_non_shuffle_bottom(self) -> None:
        lib = [
            {"id": "c1", "subtypes": ["Human", "Cleric"]},
            {"id": "c2", "subtypes": ["Human", "Cleric", "Rogue"]},
            {"id": "c3", "subtypes": ["Elf", "Warrior"]},
            {"id": "c4", "subtypes": ["Goblin"]},
            {"id": "c5", "subtypes": ["Land"]},
        ]
        # Cannot use the same card for two party slots
        self.assertEqual(
            validate_harper_recruiter_picks(lib[:4], {"cleric": "c2", "rogue": "c2"})[0],
            False,
        )
        # Multi-type card fills Rogue slot while Cleric slot takes c1, Warrior takes c3
        res = resolve_harper_recruiter_attack(
            "hr-1",
            lib,
            {"cleric": "c1", "rogue": "c2", "warrior": "c3"},
            rng=random.Random(7),
        )
        self.assertEqual([c["id"] for c in res.revealed_to_hand], ["c1", "c2", "c3"])
        self.assertEqual([c["id"] for c in res.bottomed_cards], ["c4"])
        self.assertEqual([c["id"] for c in res.remaining_library], ["c5", "c4"])
        self.assertFalse(res.is_shuffle_event)


if __name__ == "__main__":
    unittest.main()
