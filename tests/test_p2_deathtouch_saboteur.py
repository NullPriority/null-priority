"""Unit tests for the isolated P2 shared-mechanic module ``p2_deathtouch_saboteur``.

Covers all six cards in family ``p2-deathtouch``:
- Damia, Sage of Stone
- Liliana's Reaver
- Shadow, Mysterious Assassin
- Silas Renn, Seeker Adept
- Anhelo, the Painter
- Ashnod the Uncaring
"""

from __future__ import annotations

import unittest

from quorune.errors import GameRuleError
from quorune.rules.p2_deathtouch_saboteur import (
    ANHELO_CASUALTY_SPEC,
    ANHELO_ORACLE_ID,
    ASHNOD_ORACLE_ID,
    CAPABILITY_ANHELO_FIRST_SPELL_CASUALTY,
    CAPABILITY_ASHNOD_SACRIFICE_ABILITY_COPY,
    CAPABILITY_DAMIA_UPKEEP_REFILL,
    CAPABILITY_SHADOW_THROW,
    CAPABILITY_SILAS_GRAVEYARD_ARTIFACT_CAST,
    DAMIA_ORACLE_ID,
    FAMILY_ID,
    FAMILY_ORACLE_IDS,
    LILIANAS_REAVER_ORACLE_ID,
    REAVER_ZOMBIE_TOKEN_PROFILE,
    SHADOW_ORACLE_ID,
    SILAS_RENN_ORACLE_ID,
    anhelo_spell_qualifies_for_casualty,
    apnap_order,
    ashnod_trigger_qualifies,
    consume_silas_cast_permission,
    damia_skips_draw_step,
    evaluate_anhelo_casualty_payment,
    evaluate_damia_upkeep_trigger,
    grant_silas_artifact_cast_permission,
    has_deathtouch,
    is_combat_damage_to_player_hit,
    is_deathtouch_saboteur_hit,
    replay_digest,
    resolve_ashnod_ability_copy,
    resolve_damia_upkeep_refill,
    resolve_reaver_combat_damage_trigger,
    resolve_shadow_throw_trigger,
    shadow_sacrifice_candidates,
    silas_target_candidates,
)


class P2DeathtouchSaboteurTests(unittest.TestCase):
    def test_family_metadata_and_capabilities(self):
        self.assertEqual(FAMILY_ID, "p2-deathtouch")
        self.assertEqual(len(FAMILY_ORACLE_IDS), 6)
        self.assertEqual(FAMILY_ORACLE_IDS["Damia, Sage of Stone"], DAMIA_ORACLE_ID)
        self.assertEqual(FAMILY_ORACLE_IDS["Liliana's Reaver"], LILIANAS_REAVER_ORACLE_ID)
        self.assertEqual(FAMILY_ORACLE_IDS["Shadow, Mysterious Assassin"], SHADOW_ORACLE_ID)
        self.assertEqual(FAMILY_ORACLE_IDS["Silas Renn, Seeker Adept"], SILAS_RENN_ORACLE_ID)
        self.assertEqual(FAMILY_ORACLE_IDS["Anhelo, the Painter"], ANHELO_ORACLE_ID)
        self.assertEqual(FAMILY_ORACLE_IDS["Ashnod the Uncaring"], ASHNOD_ORACLE_ID)
        self.assertTrue(CAPABILITY_DAMIA_UPKEEP_REFILL)
        self.assertTrue(CAPABILITY_SHADOW_THROW)
        self.assertTrue(CAPABILITY_SILAS_GRAVEYARD_ARTIFACT_CAST)
        self.assertTrue(CAPABILITY_ANHELO_FIRST_SPELL_CASUALTY)
        self.assertTrue(CAPABILITY_ASHNOD_SACRIFICE_ABILITY_COPY)

    def test_deathtouch_and_saboteur_helpers(self):
        perm = {"keywords": ["Deathtouch", "Partner"]}
        non_dt = {"keywords": ["Flying"]}
        hit = {"is_combat_damage": True, "damage_amount": 2, "target_kind": "player", "target_player": "B"}
        noncombat = {"is_combat_damage": False, "damage_amount": 2, "target_kind": "player", "target_player": "B"}
        zero_hit = {"is_combat_damage": True, "damage_amount": 0, "target_kind": "player", "target_player": "B"}
        creature_hit = {"is_combat_damage": True, "damage_amount": 2, "target_kind": "creature", "target_player": None}

        self.assertTrue(has_deathtouch(perm))
        self.assertFalse(has_deathtouch(non_dt))
        self.assertTrue(is_combat_damage_to_player_hit(hit))
        self.assertTrue(is_deathtouch_saboteur_hit(perm, hit))
        self.assertFalse(is_deathtouch_saboteur_hit(non_dt, hit))
        self.assertFalse(is_deathtouch_saboteur_hit(perm, noncombat))
        self.assertFalse(is_deathtouch_saboteur_hit(perm, zero_hit))
        self.assertFalse(is_deathtouch_saboteur_hit(perm, creature_hit))
        self.assertEqual(apnap_order(["A", "B", "C", "D"], "C", eliminated=["D"]), ("C", "A", "B"))

    def test_damia_draw_step_skip_and_intervening_upkeep_refill(self):
        self.assertTrue(damia_skips_draw_step(True))
        self.assertFalse(damia_skips_draw_step(False))

        self.assertFalse(evaluate_damia_upkeep_trigger(7).should_trigger)
        self.assertFalse(evaluate_damia_upkeep_trigger(9).should_trigger)
        self.assertTrue(evaluate_damia_upkeep_trigger(6).should_trigger)

        res_refill = resolve_damia_upkeep_refill(4)
        self.assertEqual(res_refill.cards_to_draw, 3)

        # Intervening-if re-check at resolution: hand grew to 7 -> draws 0.
        res_empty = resolve_damia_upkeep_refill(7)
        self.assertEqual(res_empty.cards_to_draw, 0)
        self.assertFalse(res_empty.should_trigger)

        # Draw replacement multiplier (e.g. Thought Reflection)
        res_doubled = resolve_damia_upkeep_refill(4, draw_multiplier=2)
        self.assertEqual(res_doubled.cards_to_draw, 6)

    def test_lilianas_reaver_discard_and_empty_hand_token(self):
        res_nonempty = resolve_reaver_combat_damage_trigger(
            source_object_id="reaver-1",
            controller="A",
            damaged_player="B",
            damaged_player_hand=["c1", "c2"],
            chosen_discard_id="c2",
        )
        self.assertEqual(res_nonempty.discarded_card_id, "c2")
        self.assertEqual(res_nonempty.created_token_profile, REAVER_ZOMBIE_TOKEN_PROFILE)
        self.assertTrue(res_nonempty.token_tapped)

        # Ruling 2013-07-01: empty hand still yields tapped 2/2 black Zombie.
        res_empty = resolve_reaver_combat_damage_trigger(
            source_object_id="reaver-1",
            controller="A",
            damaged_player="B",
            damaged_player_hand=[],
        )
        self.assertIsNone(res_empty.discarded_card_id)
        self.assertEqual(res_empty.created_token_profile, REAVER_ZOMBIE_TOKEN_PROFILE)
        self.assertTrue(res_empty.token_tapped)

        with self.assertRaises(GameRuleError):
            resolve_reaver_combat_damage_trigger(
                source_object_id="reaver-1",
                controller="A",
                damaged_player="B",
                damaged_player_hand=["c1"],
                chosen_discard_id="not-in-hand",
            )

    def test_shadow_throw_candidates_and_lki_life_loss(self):
        perms = [
            {"object_id": "shadow-1", "controller": "A", "card_types": ["creature"]},
            {"object_id": "land-1", "controller": "A", "card_types": ["land"]},
            {"object_id": "art-land-1", "controller": "A", "card_types": ["artifact", "land"]},
            {"object_id": "relic-1", "controller": "A", "card_types": ["artifact"], "lki_mana_value": 5},
            {"object_id": "opp-1", "controller": "B", "card_types": ["creature"], "mana_value": 3},
        ]
        self.assertEqual(shadow_sacrifice_candidates(perms, controller="A", source_object_id="shadow-1"), ("relic-1",))

        declined = resolve_shadow_throw_trigger(
            source_object_id="shadow-1",
            controller="A",
            active_seats=["A", "B", "C", "D"],
            active_player="A",
            sacrificed_permanent=None,
        )
        self.assertFalse(declined.did_sacrifice)
        self.assertEqual(declined.cards_drawn, 0)
        self.assertEqual(declined.opponent_life_loss, ())

        accepted = resolve_shadow_throw_trigger(
            source_object_id="shadow-1",
            controller="A",
            active_seats=["A", "B", "C", "D"],
            active_player="A",
            sacrificed_permanent=perms[3],
            eliminated=["D"],
        )
        self.assertTrue(accepted.did_sacrifice)
        self.assertEqual(accepted.cards_drawn, 2)
        self.assertEqual(accepted.sacrificed_mana_value, 5)
        self.assertEqual(accepted.opponent_life_loss, (("B", 5), ("C", 5)))

        # Reject sacrificing self or a land.
        with self.assertRaises(GameRuleError):
            resolve_shadow_throw_trigger(
                source_object_id="shadow-1",
                controller="A",
                active_seats=["A", "B"],
                active_player="A",
                sacrificed_permanent=perms[0],
            )
        with self.assertRaises(GameRuleError):
            resolve_shadow_throw_trigger(
                source_object_id="shadow-1",
                controller="A",
                active_seats=["A", "B"],
                active_player="A",
                sacrificed_permanent=perms[2],
            )

    def test_silas_renn_graveyard_artifact_cast_permission(self):
        gy = [
            {"object_id": "sol-ring", "owner": "A", "zone": "graveyard", "card_types": ["artifact"], "incarnation_id": "sol-1"},
            {"object_id": "swamp", "owner": "A", "zone": "graveyard", "card_types": ["land"]},
            {"object_id": "opp-art", "owner": "B", "zone": "graveyard", "card_types": ["artifact"]},
            {"object_id": "art-land", "owner": "A", "zone": "graveyard", "card_types": ["artifact", "land"], "incarnation_id": "al-1"},
        ]
        self.assertEqual(silas_target_candidates(gy, owner="A"), ("sol-ring", "art-land"))

        perm = grant_silas_artifact_cast_permission(
            source_object_id="silas-1",
            controller="A",
            target_card=gy[0],
            turn_number=4,
        )
        self.assertTrue(perm.persists_after_source_leaves)
        self.assertFalse(perm.changes_timing)

        # Timing enforced when no flash
        with self.assertRaises(GameRuleError):
            consume_silas_cast_permission(
                perm,
                current_turn=4,
                current_zone="graveyard",
                current_incarnation_id="sol-1",
                card_types=["artifact"],
                is_main_phase_empty_stack=False,
                has_flash=False,
            )

        consumed = consume_silas_cast_permission(
            perm,
            current_turn=4,
            current_zone="graveyard",
            current_incarnation_id="sol-1",
            card_types=["artifact"],
            is_main_phase_empty_stack=True,
        )
        self.assertTrue(consumed.consumed)

        # Single-use: cannot cast twice.
        with self.assertRaises(GameRuleError):
            consume_silas_cast_permission(
                consumed,
                current_turn=4,
                current_zone="graveyard",
                current_incarnation_id="sol-1",
                card_types=["artifact"],
                is_main_phase_empty_stack=True,
            )

        # Cannot play artifact land via cast permission (ruling 2020-11-10).
        land_perm = grant_silas_artifact_cast_permission(
            source_object_id="silas-1",
            controller="A",
            target_card=gy[3],
            turn_number=4,
        )
        with self.assertRaises(GameRuleError):
            consume_silas_cast_permission(
                land_perm,
                current_turn=4,
                current_zone="graveyard",
                current_incarnation_id="al-1",
                card_types=["artifact", "land"],
                is_main_phase_empty_stack=True,
            )

    def test_anhelo_first_spell_casualty_2(self):
        self.assertEqual(ANHELO_CASUALTY_SPEC.minimum_power, 2)
        self.assertTrue(
            anhelo_spell_qualifies_for_casualty(
                spell_types=["instant"],
                spell_controller="A",
                anhelo_controller="A",
                prior_instant_or_sorcery_casts_this_turn=0,
            )
        )
        self.assertFalse(
            anhelo_spell_qualifies_for_casualty(
                spell_types=["sorcery"],
                spell_controller="A",
                anhelo_controller="A",
                prior_instant_or_sorcery_casts_this_turn=1,
            )
        )
        self.assertFalse(
            anhelo_spell_qualifies_for_casualty(
                spell_types=["creature"],
                spell_controller="A",
                anhelo_controller="A",
                prior_instant_or_sorcery_casts_this_turn=0,
            )
        )

        paid = evaluate_anhelo_casualty_payment(
            spell_types=["instant"],
            spell_controller="A",
            anhelo_controller="A",
            prior_instant_or_sorcery_casts_this_turn=0,
            sacrificed_creature={"object_id": "bear-1", "controller": "A", "card_types": ["creature"], "power": 2},
            new_targets=["player:C"],
        )
        self.assertTrue(paid.paid_casualty)
        self.assertEqual(paid.copy_count, 1)
        self.assertTrue(paid.resolves_before_original)
        self.assertFalse(paid.copy_is_cast)
        self.assertEqual(paid.new_targets, ("player:C",))

        # Power 1 creature cannot pay casualty 2.
        with self.assertRaises(GameRuleError):
            evaluate_anhelo_casualty_payment(
                spell_types=["sorcery"],
                spell_controller="A",
                anhelo_controller="A",
                prior_instant_or_sorcery_casts_this_turn=0,
                sacrificed_creature={"object_id": "tok-1", "controller": "A", "card_types": ["creature"], "power": 1},
            )

        # Second instant/sorcery cannot pay Anhelo's granted casualty 2.
        with self.assertRaises(GameRuleError):
            evaluate_anhelo_casualty_payment(
                spell_types=["instant"],
                spell_controller="A",
                anhelo_controller="A",
                prior_instant_or_sorcery_casts_this_turn=1,
                sacrificed_creature={"object_id": "bear-1", "controller": "A", "card_types": ["creature"], "power": 3},
            )

    def test_ashnod_uncaring_direct_sacrifice_only(self):
        qualifying_event = {
            "ability_id": "ab-1",
            "activator": "A",
            "source_types": ["artifact"],
            "is_mana_ability": False,
            "direct_permanent_sacrifices": ["clue-1", "clue-2"],
        }
        treasure_mana_only = {
            "ability_id": "ab-2",
            "activator": "A",
            "source_types": ["artifact"],
            "is_mana_ability": False,
            "direct_permanent_sacrifices": [],
            "mana_ability_sacrifices": ["treasure-1"],
        }
        mana_ability_event = {
            "ability_id": "ab-3",
            "activator": "A",
            "source_types": ["artifact"],
            "is_mana_ability": True,
            "direct_permanent_sacrifices": ["treasure-1"],
        }
        enchantment_event = {
            "ability_id": "ab-4",
            "activator": "A",
            "source_types": ["enchantment"],
            "is_mana_ability": False,
            "direct_permanent_sacrifices": ["enchantment-1"],
        }

        self.assertTrue(ashnod_trigger_qualifies(qualifying_event, ashnod_controller="A"))
        self.assertFalse(ashnod_trigger_qualifies(treasure_mana_only, ashnod_controller="A"))
        self.assertFalse(ashnod_trigger_qualifies(mana_ability_event, ashnod_controller="A"))
        self.assertFalse(ashnod_trigger_qualifies(enchantment_event, ashnod_controller="A"))

        copied = resolve_ashnod_ability_copy(
            qualifying_event,
            ashnod_controller="A",
            accept_copy=True,
            new_targets=["player:B"],
        )
        self.assertTrue(copied.triggered)
        self.assertTrue(copied.accepted_copy)
        # Multiple sacrificed permanents still yield exactly 1 copy.
        self.assertEqual(copied.copy_count, 1)
        self.assertTrue(copied.resolves_before_original)
        self.assertEqual(copied.new_targets, ("player:B",))

        declined = resolve_ashnod_ability_copy(qualifying_event, ashnod_controller="A", accept_copy=False)
        self.assertTrue(declined.triggered)
        self.assertFalse(declined.accepted_copy)
        self.assertEqual(declined.copy_count, 0)

    def test_p2_deathtouch_saboteur_replay_digest_determinism(self):
        events = [{"type": "shadow_throw", "mv": 4}, {"type": "ashnod_copy", "copies": 1}]
        state = {"life": {"A": 40, "B": 36}, "hand": {"A": 5}}
        self.assertEqual(replay_digest(events, state), replay_digest(events, dict(reversed(list(state.items())))))


if __name__ == "__main__":
    unittest.main()
