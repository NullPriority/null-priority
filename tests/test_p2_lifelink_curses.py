"""Unit tests for the P2 Lifelink & Curse Auras shared-mechanic module."""

from __future__ import annotations

import unittest

from quorune.rules.p2_lifelink_curses import (
    AttackDeclaration,
    CAPABILITIES,
    DiscardedCard,
    FAMILY_CARDS,
    FAMILY_ID,
    GraveyardCard,
    archnemesis_reattach_candidates,
    become_the_pilot_static_effects,
    blood_token_spec,
    can_activate_glass_cast_heart_vampire,
    can_block_piloted_creature,
    committed_spell_mana_value,
    graveyard_card_mana_value,
    is_blood_artifact_token,
    is_legal_archnemesis_enchant_target,
    is_legal_become_the_pilot_target,
    krile_valid_targets,
    lifelink_vampire_token_spec,
    resolve_archnemesis_attack,
    resolve_curse_of_vitality,
    resolve_glass_cast_heart_drain,
    resolve_graha_tia_trigger,
    resolve_krile_trigger,
    resolve_mog_dance,
    should_trigger_archnemesis_attack,
    should_trigger_curse_of_vitality,
    should_trigger_glass_cast_heart,
    should_trigger_graha_tia,
    should_trigger_mog_dance,
)


class P2LifelinkCursesTests(unittest.TestCase):
    def test_family_metadata_is_complete(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-lifelink-crs")
        self.assertEqual(len(FAMILY_CARDS), 7)
        self.assertEqual(len(CAPABILITIES), 10)

    # --- G'raha Tia, Scion Reborn ---

    def test_graha_tia_trigger_and_once_per_turn_gate(self) -> None:
        self.assertTrue(
            should_trigger_graha_tia(
                caster="A",
                source_controller="A",
                spell_types=("Instant",),
                already_used_this_turn=False,
            )
        )
        self.assertFalse(
            should_trigger_graha_tia(
                caster="A",
                source_controller="A",
                spell_types=("Artifact", "Creature"),
                already_used_this_turn=False,
            )
        )
        self.assertFalse(
            should_trigger_graha_tia(
                caster="B",
                source_controller="A",
                spell_types=("Sorcery",),
                already_used_this_turn=False,
            )
        )
        declined = resolve_graha_tia_trigger(
            spell_mana_value=4,
            controller_life=20,
            already_used_this_turn=False,
            choose_to_pay=False,
        )
        self.assertTrue(declined.triggered)
        self.assertFalse(declined.turn_limit_consumed)
        self.assertIsNone(declined.token)

        paid = resolve_graha_tia_trigger(
            spell_mana_value=4.0,
            controller_life=20,
            already_used_this_turn=False,
            choose_to_pay=True,
        )
        self.assertEqual(paid.life_paid, 4)
        self.assertTrue(paid.turn_limit_consumed)
        self.assertIsNotNone(paid.token)
        assert paid.token is not None
        self.assertEqual(paid.token.name, "Hero")
        self.assertEqual(paid.token.colors, ())
        self.assertEqual(paid.token.counters, {"+1/+1": 4})

        insufficient = resolve_graha_tia_trigger(
            spell_mana_value=5,
            controller_life=4,
            already_used_this_turn=False,
            choose_to_pay=True,
        )
        self.assertIsNone(insufficient.token)
        self.assertFalse(insufficient.turn_limit_consumed)

        zero_mv = resolve_graha_tia_trigger(
            spell_mana_value=0,
            controller_life=1,
            already_used_this_turn=False,
            choose_to_pay=True,
        )
        self.assertEqual(zero_mv.life_paid, 0)
        self.assertTrue(zero_mv.turn_limit_consumed)
        self.assertEqual(zero_mv.token.counters if zero_mv.token else None, {})

        with self.assertRaises(ValueError):
            committed_spell_mana_value(-1)

    # --- Glass-Cast Heart ---

    def test_glass_cast_heart_batch_vampire_and_blood_drain(self) -> None:
        self.assertTrue(
            should_trigger_glass_cast_heart(
                source_controller="A",
                attacking_permanents=[
                    {"controller": "A", "subtypes": ("Vampire", "Knight")},
                    {"controller": "A", "subtypes": ("Vampire",)},
                ],
            )
        )
        self.assertFalse(
            should_trigger_glass_cast_heart(
                source_controller="A",
                attacking_permanents=[
                    {"controller": "B", "subtypes": ("Vampire",)},
                    {"controller": "A", "subtypes": ("Human",)},
                ],
            )
        )
        self.assertEqual(blood_token_spec().subtypes, ("Blood",))
        self.assertEqual(lifelink_vampire_token_spec().keywords, ("Lifelink",))
        self.assertTrue(
            can_activate_glass_cast_heart_vampire(
                is_tapped=False, controller_life=1, has_black_mana=True
            )[0]
        )
        self.assertFalse(
            can_activate_glass_cast_heart_vampire(
                is_tapped=False, controller_life=0, has_black_mana=True
            )[0]
        )
        self.assertTrue(
            is_blood_artifact_token(
                {"is_token": True, "types": ("Artifact", "Creature"), "subtypes": ("Blood", "Clue")}
            )
        )
        self.assertFalse(
            is_blood_artifact_token(
                {"is_token": False, "types": ("Artifact",), "subtypes": ("Blood",)}
            )
        )

        bloods = [
            {"id": f"b{i}", "controller": "A", "is_token": True, "types": ("Artifact",), "subtypes": ("Blood",)}
            for i in range(13)
        ]
        ids = [b["id"] for b in bloods]
        result = resolve_glass_cast_heart_drain(
            is_tapped=False,
            has_double_black=True,
            source_on_battlefield=True,
            source_controller="A",
            controlled_permanents=bloods,
            selected_blood_ids=ids,
            opponents=("B", "C", "D"),
        )
        self.assertEqual(result["life_loss"], {"B": 13, "C": 13, "D": 13})
        self.assertEqual(result["life_gain"], {"A": 13})

        with self.assertRaises(ValueError):
            resolve_glass_cast_heart_drain(
                is_tapped=False,
                has_double_black=True,
                source_on_battlefield=True,
                source_controller="A",
                controlled_permanents=bloods,
                selected_blood_ids=ids[:12] + [ids[0]],
                opponents=("B",),
            )

    # --- Krile Baldesion ---

    def test_krile_baldesion_graveyard_x_is_zero_and_revalidates(self) -> None:
        self.assertEqual(graveyard_card_mana_value("{X}{W}{U}"), 2)
        self.assertEqual(graveyard_card_mana_value("{2/W}{B}"), 3)
        hydra = GraveyardCard("c1", "A", ("Creature",), mana_cost="{X}{G}")
        bear = GraveyardCard("c2", "A", ("Creature",), mana_cost="{1}{G}")
        sorc = GraveyardCard("c3", "A", ("Sorcery",), mana_cost="{G}")
        opp_card = GraveyardCard("c4", "B", ("Creature",), mana_cost="{G}")
        targets = krile_valid_targets(owner="A", graveyard=(hydra, bear, sorc, opp_card), spell_mana_value=1)
        self.assertEqual(tuple(t.card_id for t in targets), ("c1",))

        ok = resolve_krile_trigger(
            owner="A",
            spell_mana_value=1,
            target_card=hydra,
            still_in_graveyard=True,
            already_used_this_turn=False,
            accept=True,
        )
        self.assertEqual(ok.returned_card_id, "c1")
        self.assertTrue(ok.turn_limit_consumed)

        fizzled = resolve_krile_trigger(
            owner="A",
            spell_mana_value=1,
            target_card=hydra,
            still_in_graveyard=False,
            already_used_this_turn=False,
            accept=True,
        )
        self.assertIsNone(fizzled.returned_card_id)
        self.assertFalse(fizzled.turn_limit_consumed)

    # --- Mog, Moogle Warrior ---

    def test_mog_dance_boolean_flags_and_counter_includes_new_token(self) -> None:
        self.assertTrue(should_trigger_mog_dance(active_player="A", source_controller="A", step="end_step"))
        self.assertFalse(should_trigger_mog_dance(active_player="B", source_controller="A", step="end_step"))

        res = resolve_mog_dance(
            player_order=("A", "B", "C"),
            discards={
                "A": DiscardedCard("A", "d1", ("Creature",)),
                "B": DiscardedCard("B", "d2", ("Creature",)),
                "C": DiscardedCard("C", "d3", ("Instant",)),
            },
            existing_moogle_ids=("mog-1",),
            new_moogle_token_id="moogle-new",
        )
        self.assertEqual(res.draws_by_player, {"A": 1, "B": 1, "C": 1})
        self.assertIsNotNone(res.created_moogle_token)
        assert res.created_moogle_token is not None
        self.assertEqual(res.created_moogle_token.power, 1)
        self.assertEqual(res.created_moogle_token.toughness, 2)
        self.assertEqual(res.created_moogle_token.keywords, ("Lifelink",))
        self.assertEqual(res.moogle_ids_receiving_counter, ("mog-1", "moogle-new"))

    # --- Curse of Vitality ---

    def test_curse_of_vitality_direct_attack_and_empty_resolution(self) -> None:
        pw_attack = AttackDeclaration("a1", "A", "planeswalker", "jace", "B")
        self.assertFalse(should_trigger_curse_of_vitality(enchanted_player="B", declarations=[pw_attack]))

        direct_a1 = AttackDeclaration("a1", "A", "player", "B")
        direct_a2 = AttackDeclaration("a2", "A", "player", "B")
        self.assertTrue(should_trigger_curse_of_vitality(enchanted_player="B", declarations=[direct_a1, direct_a2]))
        self.assertEqual(
            resolve_curse_of_vitality(
                curse_controller="C",
                enchanted_player="B",
                current_attack_declarations=[direct_a1, direct_a2],
                opponent_seats=("A", "B", "D"),
            ),
            {"C": 2, "A": 2},
        )
        # If attackers left before resolution, only controller gains 2.
        self.assertEqual(
            resolve_curse_of_vitality(
                curse_controller="C",
                enchanted_player="B",
                current_attack_declarations=[],
                opponent_seats=("A", "B", "D"),
            ),
            {"C": 2},
        )

    # --- Archnemesis ---

    def test_archnemesis_enchant_opponent_attack_and_reattach(self) -> None:
        self.assertFalse(is_legal_archnemesis_enchant_target(aura_controller="A", candidate_player="A"))
        self.assertTrue(is_legal_archnemesis_enchant_target(aura_controller="A", candidate_player="B"))
        decls = [AttackDeclaration("a1", "A", "player", "B")]
        self.assertTrue(should_trigger_archnemesis_attack(aura_controller="A", enchanted_player="B", declarations=decls))
        self.assertEqual(
            resolve_archnemesis_attack(aura_controller="A", enchanted_player="B"),
            {"life_loss": {"B": 2}, "draw": {"A": 1}, "life_gain": {"A": 2}},
        )
        incoming = [
            AttackDeclaration("c1", "C", "player", "A"),
            AttackDeclaration("c2", "C", "player", "A"),
            AttackDeclaration("d1", "D", "planeswalker", "pw1", "A"),
        ]
        self.assertEqual(archnemesis_reattach_candidates(aura_controller="A", declarations=incoming), ("C",))

    # --- Become the Pilot ---

    def test_become_the_pilot_noncommander_and_owner_only_blocking(self) -> None:
        self.assertTrue(is_legal_become_the_pilot_target(card_types=("Creature",), is_commander=False))
        self.assertFalse(is_legal_become_the_pilot_target(card_types=("Creature",), is_commander=True))
        self.assertFalse(is_legal_become_the_pilot_target(card_types=("Artifact",), is_commander=False))
        stats = become_the_pilot_static_effects(aura_controller="A", base_power=3, base_toughness=4)
        self.assertEqual(stats["controller"], "A")
        self.assertEqual((stats["power"], stats["toughness"]), (5, 6))

        self.assertTrue(
            can_block_piloted_creature(
                creature_owner="B",
                declaration=AttackDeclaration("c1", "A", "player", "B"),
            )
        )
        self.assertTrue(
            can_block_piloted_creature(
                creature_owner="B",
                declaration=AttackDeclaration("c1", "A", "planeswalker", "pw1", "B"),
            )
        )
        self.assertFalse(
            can_block_piloted_creature(
                creature_owner="B",
                declaration=AttackDeclaration("c1", "A", "player", "C"),
            )
        )


if __name__ == "__main__":
    unittest.main()
