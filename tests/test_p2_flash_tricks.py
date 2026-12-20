"""Unit tests for the P2 flash combat-trick & trigger-disruptor family."""
from __future__ import annotations

import unittest

from quorune.ability_fragments import ProtectionQualityKind
from quorune.rules.p2_flash_tricks import (
    ABOLETH_SPAWN_CAPABILITY,
    ALMS_COLLECTOR_CAPABILITY,
    FAMILY_CARDS,
    FAMILY_ID,
    PORTAL_MAGE_CAPABILITY,
    SEHTS_TIGER_CAPABILITY,
    AbolethSpawnTriggerSpec,
    AlmsCollectorSource,
    DrawInstruction,
    apply_alms_collector_replacement,
    build_aboleth_spawn_copy_plan,
    build_portal_mage_reselection_plan,
    eligible_alms_collectors,
    expire_eot_protections,
    grant_sehts_tiger_protection,
    is_declare_attackers_entry_window,
    normalize_protection_color,
    protection_blocks_action,
    resolve_multi_player_multidraw,
    should_trigger_aboleth_spawn,
    should_trigger_portal_mage,
    validate_portal_mage_oracle_line,
)


class FamilyMetadataTests(unittest.TestCase):
    def test_family_contains_all_four_cards(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-flash-trick")
        self.assertEqual(
            set(FAMILY_CARDS.keys()),
            {"Aboleth Spawn", "Alms Collector", "Portal Mage", "Seht's Tiger"},
        )
        self.assertEqual(FAMILY_CARDS["Aboleth Spawn"]["capability"], ABOLETH_SPAWN_CAPABILITY)
        self.assertEqual(FAMILY_CARDS["Alms Collector"]["capability"], ALMS_COLLECTOR_CAPABILITY)
        self.assertEqual(FAMILY_CARDS["Portal Mage"]["capability"], PORTAL_MAGE_CAPABILITY)
        self.assertEqual(FAMILY_CARDS["Seht's Tiger"]["capability"], SEHTS_TIGER_CAPABILITY)


class AbolethSpawnTests(unittest.TestCase):
    def _spec(self, **overrides) -> AbolethSpawnTriggerSpec:
        data = {
            "spawn_object_id": "spawn-1",
            "spawn_controller": "p1",
            "entering_creature_id": "opp-etb-1",
            "entering_controller": "p2",
            "ability_source_id": "opp-etb-1",
            "stack_item_id": "stack-1",
            "is_triggered_ability": True,
            "is_entry_replacement_only": False,
            "modes": ("mode-a",),
            "targets": ("p1", "creature-9"),
        }
        data.update(overrides)
        return AbolethSpawnTriggerSpec(**data)

    def test_triggers_for_opponent_entering_creature_own_trigger(self) -> None:
        self.assertTrue(should_trigger_aboleth_spawn(self._spec()))

    def test_ignores_own_creature_entering(self) -> None:
        self.assertFalse(should_trigger_aboleth_spawn(self._spec(entering_controller="p1")))

    def test_ignores_other_permanent_trigger_watching_entry(self) -> None:
        self.assertFalse(should_trigger_aboleth_spawn(self._spec(ability_source_id="other-perm-1")))

    def test_ignores_entry_replacement_modification(self) -> None:
        self.assertFalse(
            should_trigger_aboleth_spawn(
                self._spec(is_triggered_ability=False, is_entry_replacement_only=True)
            )
        )

    def test_decline_does_not_create_copy(self) -> None:
        plan = build_aboleth_spawn_copy_plan(self._spec(), copy_accepted=False)
        self.assertTrue(plan.triggered)
        self.assertFalse(plan.copy_created)

    def test_copy_preserves_modes_resolves_first_and_keeps_illegal_unchanged(self) -> None:
        def legal(index: int, target: str) -> bool:
            return index == 0 and target == "p2"

        plan = build_aboleth_spawn_copy_plan(
            self._spec(),
            copy_accepted=True,
            chosen_targets={0: "p2", 1: "hexproof-creature"},
            legal_target_fn=legal,
        )
        self.assertTrue(plan.triggered)
        self.assertTrue(plan.copy_created)
        self.assertEqual(plan.copy_controller, "p1")
        self.assertEqual(plan.modes, ("mode-a",))
        self.assertEqual(plan.stack_placement, "above_original")
        self.assertTrue(plan.resolves_before_original)
        self.assertEqual(plan.targets, ("p2", "creature-9"))
        self.assertEqual(plan.unchanged_target_indices, (1,))


class AlmsCollectorTests(unittest.TestCase):
    def test_replaces_opponent_draw_two_or_more(self) -> None:
        draw = DrawInstruction(event_id="ev-1", player="p2", count=3)
        collector = AlmsCollectorSource(object_id="ac-1", controller="p1", timestamp=1)
        result = apply_alms_collector_replacement(draw, (collector,))
        self.assertTrue(result.replaced)
        self.assertFalse(result.requires_choice)
        self.assertEqual(result.applied_collector_id, "ac-1")
        self.assertTrue(result.applied_before_per_card_replacements)
        self.assertEqual(
            [(e.player, e.count) for e in result.events],
            [("p1", 1), ("p2", 1)],
        )
        for event in result.events:
            self.assertIn("ac-1", event.already_replaced_by)
            self.assertEqual(eligible_alms_collectors(event, (collector,)), ())

    def test_ignores_single_draw_self_draw_and_non_draw(self) -> None:
        collector = AlmsCollectorSource(object_id="ac-1", controller="p1", timestamp=1)
        single = DrawInstruction(event_id="e1", player="p2", count=1)
        self_draw = DrawInstruction(event_id="e2", player="p1", count=2)
        non_draw = DrawInstruction(event_id="e3", player="p2", count=3, is_draw_instruction=False)
        for inst in (single, self_draw, non_draw):
            res = apply_alms_collector_replacement(inst, (collector,))
            self.assertFalse(res.replaced)
            self.assertEqual(res.events, (inst,))

    def test_two_player_mirror_each_draws_two(self) -> None:
        collectors = (
            AlmsCollectorSource(object_id="ac-a", controller="p1", timestamp=1),
            AlmsCollectorSource(object_id="ac-b", controller="p2", timestamp=2),
        )
        instructions = (
            DrawInstruction(event_id="d1", player="p1", count=3),
            DrawInstruction(event_id="d2", player="p2", count=3),
        )
        totals = resolve_multi_player_multidraw(instructions, collectors)
        self.assertEqual(totals, {"p1": 2, "p2": 2})

    def test_three_player_affected_player_chooses_collector(self) -> None:
        collectors = (
            AlmsCollectorSource(object_id="ac-a", controller="p1", timestamp=1),
            AlmsCollectorSource(object_id="ac-b", controller="p2", timestamp=2),
        )
        draw = DrawInstruction(event_id="d3", player="p3", count=2)
        pending = apply_alms_collector_replacement(draw, collectors)
        self.assertFalse(pending.replaced)
        self.assertTrue(pending.requires_choice)
        self.assertEqual(pending.eligible_collector_ids, ("ac-a", "ac-b"))

        totals = resolve_multi_player_multidraw((draw,), collectors, choices={"d3": "ac-b"})
        self.assertEqual(totals, {"p2": 1, "p3": 1})


class PortalMageTests(unittest.TestCase):
    def test_oracle_line_matches_creature_and_artifact(self) -> None:
        self.assertTrue(
            validate_portal_mage_oracle_line(
                "When this creature enters during the declare attackers step, you may reselect "
                "which player or permanent target attacking creature is attacking."
            )
        )
        self.assertTrue(
            validate_portal_mage_oracle_line(
                "When this artifact enters during the declare attackers step, you may reselect "
                "which player or permanent target attacking creature is attacking."
            )
        )

    def test_only_triggers_during_declare_attackers(self) -> None:
        self.assertTrue(is_declare_attackers_entry_window("combat", "declare_attackers"))
        self.assertTrue(should_trigger_portal_mage("combat", "declare attackers"))
        self.assertFalse(should_trigger_portal_mage("combat", "declare_blockers"))
        self.assertFalse(should_trigger_portal_mage("main", "precombat"))

    def test_outside_window_does_not_trigger(self) -> None:
        plan = build_portal_mage_reselection_plan(
            phase="combat",
            step="declare_blockers",
            attacker_id="atk-1",
            attacker_controller="p2",
            current_recipient="p1",
            candidate_recipient="p3",
        )
        self.assertFalse(plan.triggered)
        self.assertFalse(plan.reselected)
        self.assertEqual(plan.new_recipient, "p1")

    def test_reselect_changes_recipient_without_retriggering_attacks(self) -> None:
        plan = build_portal_mage_reselection_plan(
            phase="combat",
            step="declare_attackers",
            attacker_id="atk-1",
            attacker_controller="p2",
            current_recipient="p1",
            candidate_recipient="p3",
            attacker_controller_permanents=("pw-p2",),
            accept=True,
        )
        self.assertTrue(plan.triggered)
        self.assertTrue(plan.reselected)
        self.assertEqual(plan.original_recipient, "p1")
        self.assertEqual(plan.new_recipient, "p3")
        self.assertFalse(plan.triggers_attack_abilities)
        self.assertTrue(plan.still_considered_attacked_original)
        self.assertTrue(plan.ignores_attack_requirements)
        self.assertTrue(plan.ignores_attack_restrictions)
        self.assertTrue(plan.ignores_attack_costs)

    def test_cannot_reselect_controller_or_their_permanent(self) -> None:
        for bad in ("p2", "pw-p2"):
            with self.assertRaises(ValueError):
                build_portal_mage_reselection_plan(
                    phase="combat",
                    step="declare_attackers",
                    attacker_id="atk-1",
                    attacker_controller="p2",
                    current_recipient="p1",
                    candidate_recipient=bad,
                    attacker_controller_permanents=("pw-p2",),
                )


class SehtsTigerTests(unittest.TestCase):
    def test_normalize_color_names_and_symbols(self) -> None:
        self.assertEqual(normalize_protection_color("red"), "R")
        self.assertEqual(normalize_protection_color("u"), "U")
        with self.assertRaises(ValueError):
            normalize_protection_color("purple")

    def test_protection_blocks_matching_color_until_end_of_turn(self) -> None:
        grant = grant_sehts_tiger_protection(
            "p1", "red", source_object_id="tiger-1", turn_number=4
        )
        self.assertEqual(grant.color, "R")
        self.assertEqual(grant.protection_spec.quality_kind, ProtectionQualityKind.COLOR)
        self.assertEqual(grant.protection_spec.quality, "R")
        self.assertEqual(grant.duration, "until_end_of_turn")

        for action in ("target", "damage", "enchant", "attach"):
            self.assertTrue(
                protection_blocks_action(
                    grant, action_kind=action, source_colors=("R",), current_turn=4
                )
            )
            self.assertTrue(
                protection_blocks_action(
                    grant, action_kind=action, source_colors=("W", "R"), current_turn=4
                )
            )
            self.assertFalse(
                protection_blocks_action(
                    grant, action_kind=action, source_colors=("U",), current_turn=4
                )
            )
        # Expires on next turn
        self.assertFalse(
            protection_blocks_action(
                grant, action_kind="damage", source_colors=("R",), current_turn=5
            )
        )
        self.assertEqual(expire_eot_protections((grant,), ending_turn=4), ())


if __name__ == "__main__":
    unittest.main()
