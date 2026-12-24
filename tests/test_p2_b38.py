"""Unit tests for quorune.rules.p2_b38 (7-card commander/utility batch)."""

from __future__ import annotations

import unittest

from quorune.rules.p2_b38 import (
    FAMILY_CARDS,
    FAMILY_ID,
    OCCULT_EPIPHANY_SPIRIT_TOKEN,
    apply_observed_stasis_static,
    can_cast_mirror_match,
    can_declare_attacker_with_nils_tax,
    can_enchant_observed_stasis,
    compute_nils_attack_tax,
    extract_card_types,
    o_kagachi_trigger_eligible,
    record_declared_attack,
    resolve_merciful_mandate,
    resolve_mirror_match,
    resolve_mirror_match_end_of_combat,
    resolve_new_blood,
    resolve_nils_end_step_trigger,
    resolve_o_kagachi_exile_trigger,
    resolve_observed_stasis_etb,
    resolve_occult_epiphany,
    state_replay_hash,
    total_counters_on,
    validate_new_blood_cost,
    validate_new_blood_creature_type,
)


class P2B38Tests(unittest.TestCase):
    def test_p2_b38_family_metadata(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b38")
        self.assertEqual(len(FAMILY_CARDS), 7)

    # ------------------------------------------------------------------
    # 1. Merciful Mandate
    # ------------------------------------------------------------------

    def test_merciful_mandate_untaps_only_own_and_can_decline_end_combat(self) -> None:
        creatures = [
            {"ref": "p1_a", "controller": "p1", "tapped": True},
            {"ref": "p1_b", "controller": "p1", "tapped": False},
            {"ref": "p2_a", "controller": "p2", "tapped": True},
        ]
        res = resolve_merciful_mandate(
            "p1",
            creatures,
            current_phase="combat",
            current_step="declare_attackers",
            choose_end_combat=False,
            stack_items=[{"ref": "s1"}],
            combat_refs=["p2_a"],
        )
        self.assertEqual(res.untapped_refs, ("p1_a",))
        self.assertFalse(res.combat_ended)
        self.assertEqual(res.exiled_stack_refs, ())
        self.assertEqual(res.next_phase, "combat")

    def test_merciful_mandate_outside_combat_ignores_end_combat(self) -> None:
        res = resolve_merciful_mandate(
            "p1",
            [{"ref": "p1_a", "controller": "p1", "tapped": True}],
            current_phase="main_1",
            choose_end_combat=True,
            stack_items=[{"ref": "s1"}],
        )
        self.assertEqual(res.untapped_refs, ("p1_a",))
        self.assertFalse(res.combat_ended)
        self.assertEqual(res.next_phase, "main_1")

    def test_merciful_mandate_ends_combat_exiles_stack_and_skips_phases(self) -> None:
        res = resolve_merciful_mandate(
            "p1",
            [{"ref": "p1_a", "controller": "p1", "tapped": True}],
            current_phase="combat",
            current_step="declare_blockers",
            choose_end_combat=True,
            stack_items=[{"ref": "uncounterable_spell"}, {"ref": "merciful_mandate"}],
            combat_refs=["p2_atk", "p1_blk"],
            skipped_phases=("main_2", "end"),
            pending_triggers=("t1",),
        )
        self.assertTrue(res.combat_ended)
        self.assertEqual(res.exiled_stack_refs, ("uncounterable_spell", "merciful_mandate"))
        self.assertFalse(res.stack_items_countered)
        self.assertEqual(res.removed_from_combat_refs, ("p2_atk", "p1_blk"))
        self.assertTrue(res.run_state_based_actions)
        self.assertTrue(res.expire_until_end_of_combat)
        self.assertTrue(res.end_of_combat_step_skipped)
        self.assertEqual(res.next_phase, "cleanup")
        self.assertEqual(res.queued_triggers, ("t1",))

    def test_merciful_mandate_during_end_of_combat_does_not_skip_eoc(self) -> None:
        res = resolve_merciful_mandate(
            "p1",
            (),
            current_phase="combat",
            current_step="end_of_combat",
            choose_end_combat=True,
        )
        self.assertTrue(res.combat_ended)
        self.assertFalse(res.end_of_combat_step_skipped)
        self.assertEqual(res.next_phase, "main_2")

    # ------------------------------------------------------------------
    # 2. Mirror Match
    # ------------------------------------------------------------------

    def test_mirror_match_timing_restriction(self) -> None:
        self.assertTrue(can_cast_mirror_match("declare_blockers"))
        self.assertFalse(can_cast_mirror_match("declare_attackers"))
        self.assertFalse(can_cast_mirror_match("combat_damage"))

    def test_mirror_match_copies_copiable_values_and_handles_evasion_and_multiplier(self) -> None:
        attackers = [
            {
                "ref": "atk_me",
                "defending": "p1",
                "tapped": True,
                "counters": {"+1/+1": 3},
                "printed": {
                    "name": "Hydra",
                    "type_line": "Creature — Hydra",
                    "mana_cost": "{X}{G}{G}",
                    "power": "0",
                    "toughness": "0",
                    "colors": ["G"],
                    "keywords": ["menace", "unblockable"],
                    "oracle_text": "Enters with X +1/+1 counters.",
                },
            },
            {
                "ref": "atk_pw",
                "defending": "pw1",
                "printed": {
                    "name": "Manland",
                    "type_line": "Land",
                    "mana_cost": "",
                    "colors": [],
                    "keywords": [],
                    "oracle_text": "",
                },
            },
            {
                "ref": "atk_other",
                "defending": "p3",
                "printed": {
                    "name": "Bear",
                    "type_line": "Creature — Bear",
                    "mana_cost": "{1}{G}",
                    "power": "2",
                    "toughness": "2",
                },
            },
        ]
        tokens = resolve_mirror_match(
            "p1",
            attackers,
            controlled_planeswalkers=("pw1",),
            token_multiplier=2,
        )
        # 2 qualifying attackers * multiplier 2 = 4 tokens
        self.assertEqual(len(tokens), 4)
        hydra_tok = tokens[0]
        self.assertFalse(hydra_tok.tapped)
        self.assertEqual(hydra_tok.characteristics["x_value"], 0)
        self.assertTrue(hydra_tok.is_blocking)
        self.assertEqual(hydra_tok.blocking_target_ref, "atk_me")
        self.assertFalse(hydra_tok.declared_as_blocker)
        self.assertFalse(hydra_tok.blocking_costs_applied)
        self.assertTrue(hydra_tok.etb_triggers_enabled)
        self.assertTrue(hydra_tok.as_enters_applies)

        land_tok = tokens[2]
        self.assertFalse(land_tok.is_blocking)
        self.assertIsNone(land_tok.blocking_target_ref)

        # End-of-combat delayed trigger exiles all surviving tokens regardless of originals.
        exiled = resolve_mirror_match_end_of_combat(tokens, [tokens[0].token_ref, tokens[3].token_ref])
        self.assertEqual(exiled, (tokens[0].token_ref, tokens[3].token_ref))

    # ------------------------------------------------------------------
    # 3. New Blood
    # ------------------------------------------------------------------

    def test_new_blood_cost_validation(self) -> None:
        self.assertTrue(
            validate_new_blood_cost(
                "p1",
                {"controller": "p1", "tapped": False, "subtypes": ["Vampire"], "summoning_sick": True},
            )
        )
        self.assertFalse(
            validate_new_blood_cost("p1", {"controller": "p1", "tapped": True, "subtypes": ["Vampire"]})
        )
        self.assertFalse(
            validate_new_blood_cost("p1", {"controller": "p2", "tapped": False, "subtypes": ["Vampire"]})
        )
        self.assertFalse(
            validate_new_blood_cost("p1", {"controller": "p1", "tapped": False, "subtypes": ["Human"]})
        )

    def test_new_blood_type_validation_and_text_change(self) -> None:
        with self.assertRaises(ValueError):
            validate_new_blood_creature_type("Cat Warrior")
        with self.assertRaises(ValueError):
            validate_new_blood_creature_type("artifact")
        with self.assertRaises(ValueError):
            validate_new_blood_creature_type("legendary")

        target = {
            "ref": "c1",
            "name": "Rat King",
            "subtypes": ["Rat", "Noble"],
            "oracle_text": "Other Rats get +1/+1. Non-Rat creatures can't block Rat King.",
            "granted_abilities": ["Protection from Rats"],
        }
        res = resolve_new_blood("p1", target, "Rat")
        self.assertEqual(res.new_controller, "p1")
        self.assertEqual(res.subtypes, ("Vampire", "Noble"))
        self.assertTrue(res.became_vampire)
        self.assertEqual(
            res.rules_text,
            "Other Vampires get +1/+1. Non-Vampire creatures can't block Rat King.",
        )
        self.assertEqual(res.granted_abilities, ("Protection from Rats",))

    def test_new_blood_unmatched_type_does_not_add_vampire(self) -> None:
        target = {
            "ref": "c2",
            "name": "Grizzly Bears",
            "subtypes": ["Bear"],
            "oracle_text": "",
        }
        res = resolve_new_blood("p1", target, "Goblin")
        self.assertEqual(res.new_controller, "p1")
        self.assertEqual(res.subtypes, ("Bear",))
        self.assertFalse(res.became_vampire)

    # ------------------------------------------------------------------
    # 4. Nils, Discipline Enforcer
    # ------------------------------------------------------------------

    def test_nils_end_step_and_attack_tax(self) -> None:
        creatures = [
            {"ref": "a1", "controller": "p1", "counters": {"+1/+1": 1, "shield": 2}},
            {"ref": "b1", "controller": "p2", "counters": {}},
        ]
        added = resolve_nils_end_step_trigger(
            ("p1", "p2", "p3"),
            {"p1": "a1", "p2": None, "p3": "a1"},  # p3 illegal target (wrong controller)
            creatures,
        )
        self.assertEqual(added, {"a1": 1})
        self.assertEqual(total_counters_on(creatures[0]), 3)
        self.assertEqual(
            compute_nils_attack_tax(creatures[0], "p2", "p2"),
            3,
        )
        self.assertEqual(
            compute_nils_attack_tax(creatures[0], "p2", "pw_p2", defending_target_controller="p2"),
            3,
        )
        self.assertEqual(
            compute_nils_attack_tax(creatures[0], "p2", "p3"),
            0,
        )
        self.assertFalse(can_declare_attacker_with_nils_tax(3, 10, chooses_to_pay=False))
        self.assertFalse(can_declare_attacker_with_nils_tax(3, 2, chooses_to_pay=True))
        self.assertTrue(can_declare_attacker_with_nils_tax(3, 3, chooses_to_pay=True))

    # ------------------------------------------------------------------
    # 5. O-Kagachi, Vengeful Kami
    # ------------------------------------------------------------------

    def test_o_kagachi_history_and_exile_rules(self) -> None:
        history: dict[tuple[str, str], set[str]] = {}
        # Attacking planeswalker / put onto battlefield attacking / reselected do NOT count.
        self.assertFalse(
            record_declared_attack(history, attacker_player="p2", defending_player="p1", turn_id="t2", target_kind="planeswalker")
        )
        self.assertFalse(
            record_declared_attack(history, attacker_player="p2", defending_player="p1", turn_id="t2", declared_as_attacker=False)
        )
        self.assertFalse(
            record_declared_attack(history, attacker_player="p2", defending_player="p1", turn_id="t2", reselected=True)
        )
        self.assertFalse(
            o_kagachi_trigger_eligible(
                history,
                damaged_player="p2",
                o_kagachi_controller="p1",
                last_turn_id_of_damaged_player="t2",
                combat_damage_amount=6,
            )
        )
        # Valid declared attack against player.
        self.assertTrue(
            record_declared_attack(history, attacker_player="p2", defending_player="p1", turn_id="t2")
        )
        self.assertTrue(
            o_kagachi_trigger_eligible(
                history,
                damaged_player="p2",
                o_kagachi_controller="p1",
                last_turn_id_of_damaged_player="t2",
                combat_damage_amount=6,
            )
        )
        # Land or dead blocker cannot be exiled.
        self.assertIsNone(
            resolve_o_kagachi_exile_trigger(
                history,
                damaged_player="p2",
                o_kagachi_controller="p1",
                last_turn_id_of_damaged_player="t2",
                combat_damage_amount=6,
                target_permanent={"ref": "land1", "controller": "p2", "type_line": "Basic Land — Forest", "on_battlefield": True},
            )
        )
        self.assertIsNone(
            resolve_o_kagachi_exile_trigger(
                history,
                damaged_player="p2",
                o_kagachi_controller="p1",
                last_turn_id_of_damaged_player="t2",
                combat_damage_amount=6,
                target_permanent={"ref": "blk1", "controller": "p2", "type_line": "Creature — Bear", "on_battlefield": False},
            )
        )
        self.assertEqual(
            resolve_o_kagachi_exile_trigger(
                history,
                damaged_player="p2",
                o_kagachi_controller="p1",
                last_turn_id_of_damaged_player="t2",
                combat_damage_amount=6,
                target_permanent={"ref": "art1", "controller": "p2", "type_line": "Artifact", "on_battlefield": True},
            ),
            "art1",
        )

    # ------------------------------------------------------------------
    # 6. Observed Stasis
    # ------------------------------------------------------------------

    def test_observed_stasis_enchant_etb_and_static(self) -> None:
        own = {"ref": "own", "controller": "p1", "type_line": "Creature — Bear"}
        opp = {"ref": "opp", "controller": "p2", "type_line": "Creature — Dragon", "tapped": True, "keywords": ["flying"], "abilities": ["firebreathing"]}
        opp_tapped = {"ref": "opp2", "controller": "p2", "type_line": "Creature — Elf", "tapped": True}
        opp_untapped = {"ref": "opp3", "controller": "p2", "type_line": "Creature — Elf", "tapped": False}

        self.assertFalse(can_enchant_observed_stasis(own, "p1"))
        self.assertTrue(can_enchant_observed_stasis(opp, "p1"))

        etb = resolve_observed_stasis_etb("opp", [opp, opp_tapped, opp_untapped], combat_refs=["opp"])
        self.assertTrue(etb.removed_from_combat)
        self.assertTrue(etb.remained_tapped)
        self.assertEqual(etb.cards_to_draw, 2)

        static = apply_observed_stasis_static(opp)
        self.assertEqual(static["abilities"], ())
        self.assertEqual(static["keywords"], ())
        self.assertTrue(static["loses_all_abilities"])
        self.assertFalse(static["can_attack"])
        self.assertFalse(static["can_block"])

    # ------------------------------------------------------------------
    # 7. Occult Epiphany
    # ------------------------------------------------------------------

    def test_occult_epiphany_card_types_exclude_supertypes_and_subtypes(self) -> None:
        self.assertEqual(
            extract_card_types("Legendary Snow Artifact Creature — Human Equipment"),
            frozenset({"artifact", "creature"}),
        )

    def test_occult_epiphany_draw_discard_and_tokens(self) -> None:
        library = [
            {"ref": "l1", "type_line": "Instant"},
            {"ref": "l2", "type_line": "Legendary Enchantment — Aura"},
        ]
        hand = [
            {"ref": "h1", "type_line": "Artifact Creature — Construct"},
        ]
        res = resolve_occult_epiphany(3, library, hand, ["l1", "l2", "h1"])
        self.assertTrue(res.empty_library_draw)
        self.assertEqual(res.drawn_refs, ("l1", "l2"))
        self.assertEqual(res.discarded_refs, ("l1", "l2", "h1"))
        self.assertEqual(res.discarded_card_types, ("artifact", "creature", "enchantment", "instant"))
        self.assertEqual(res.spirit_token_count, 4)
        self.assertEqual(res.spirit_token_definition, OCCULT_EPIPHANY_SPIRIT_TOKEN)
        self.assertEqual(len(state_replay_hash(res.to_dict())), 64)


if __name__ == "__main__":
    unittest.main()
