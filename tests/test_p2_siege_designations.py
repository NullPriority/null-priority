"""Tests for the shared 5-card Khans/Dragons Siege designation owner."""

from __future__ import annotations

from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
import unittest

from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.carddb import CardDatabase
from quorune.entry_designations import (
    ENTRY_DESIGNATION_CAPABILITY,
    ENTRY_DESIGNATION_HANDLER_ID,
    ENTRY_FACTION_CAPABILITY,
    KHANS_DRAGONS_FACTIONS,
    EntryDesignationKind,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.faction_trigger_model import FACTION_CONDITION_FIELD
from quorune.rules.khans_dragons_faction import FACTION_COVERAGE, khans_dragons_runtime_dependencies
from quorune.rules.p2_siege_designations import (
    SIEGE_CYCLE,
    SIEGE_CYCLE_NAMES,
    SIEGE_ENTRY_CAPABILITIES,
    match_siege_card,
    siege_branch_condition_matches,
    siege_cycle_capability_gaps,
    siege_decision_privacy_projection,
    siege_entry_annotation_state,
    siege_entry_descriptor,
    siege_runtime_dependencies,
    siege_state_digest,
    validate_siege_faction_choice,
)


PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)
PROFILE = "commander_review"


@dataclass(frozen=True)
class _FakeProgram:
    active_zone: str
    event: str
    event_condition: object
    effects: tuple
    target_schema: object
    handlers: tuple
    cost_schema: object = None
    trigger_limit: object = None
    coverage: tuple = (CURRENT_ABILITY_FRAGMENT_COVERAGE, FACTION_COVERAGE)


def _fake_program(branch, *, coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, FACTION_COVERAGE)):
    return _FakeProgram(
        active_zone=branch.active_zone,
        event=branch.event,
        event_condition=branch.event_condition,
        effects=branch.effects,
        target_schema=branch.target_schema,
        handlers=branch.handlers,
        coverage=coverage,
    )


class P2SiegeDesignationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(Path(PINNED_DB)) if Path(PINNED_DB).exists() else None

    def test_all_five_sieges_share_one_entry_owner_and_match_pinned_db(self) -> None:
        expected_names = (
            "Citadel Siege",
            "Frontier Siege",
            "Monastery Siege",
            "Outpost Siege",
            "Palace Siege",
        )
        self.assertEqual(expected_names, SIEGE_CYCLE_NAMES)
        self.assertEqual(
            (ENTRY_DESIGNATION_CAPABILITY, ENTRY_FACTION_CAPABILITY),
            SIEGE_ENTRY_CAPABILITIES,
        )
        expected_descriptor = {
            "handler_id": ENTRY_DESIGNATION_HANDLER_ID,
            "schema_version": 1,
            "event": "zone.change",
            "designation": EntryDesignationKind.KHANS_DRAGONS_FACTION.value,
        }
        self.assertEqual(expected_descriptor, siege_entry_descriptor())
        for name in SIEGE_CYCLE_NAMES:
            spec = SIEGE_CYCLE[name]
            self.assertEqual(expected_descriptor, spec.entry_descriptor())
            self.assertEqual(SIEGE_ENTRY_CAPABILITIES, spec.entry_dependencies())
            self.assertEqual(name == "Outpost Siege", spec.implemented_in_native)
            if self.db is not None:
                record = self.db.lookup(name, fuzzy=False)
                self.assertEqual(spec.mana_cost, record.mana_cost, name)
                self.assertEqual(spec.type_line, record.type_line, name)
                matched = match_siege_card(record.name, record.oracle_text)
                self.assertIs(spec, matched, name)

    def test_runtime_dependencies_validate_all_ten_branches(self) -> None:
        for name in SIEGE_CYCLE_NAMES:
            spec = SIEGE_CYCLE[name]
            for faction in KHANS_DRAGONS_FACTIONS:
                branch = spec.branch(faction)
                program = _fake_program(branch)
                deps = siege_runtime_dependencies(program)
                self.assertEqual(branch.capability_dependencies, deps, (name, faction))
                self.assertIn(ENTRY_DESIGNATION_CAPABILITY, deps)
                self.assertIn(ENTRY_FACTION_CAPABILITY, deps)
                if spec.implemented_in_native:
                    self.assertEqual(khans_dragons_runtime_dependencies(program), deps)

    def test_capability_gap_audit_has_no_missing_or_untrusted_referenced_caps(self) -> None:
        report = siege_cycle_capability_gaps(self.registry)
        self.assertEqual(list(SIEGE_CYCLE_NAMES), report["cycle"])
        self.assertEqual([], report["missing_capabilities"], json.dumps(report, indent=2))
        for name, card_report in report["cards"].items():
            self.assertEqual([], card_report["missing"], name)
            self.assertEqual([], card_report["untrusted"], name)

    def test_condition_matching_positive_and_negative_across_cycle(self) -> None:
        citadel = SIEGE_CYCLE["Citadel Siege"]
        self.assertTrue(
            siege_branch_condition_matches(
                citadel.khans, controller="A", chosen_faction="Khans",
                event="step.begin", context={"player": "A", "step": "beginning_of_combat"},
            )
        )
        self.assertFalse(
            siege_branch_condition_matches(
                citadel.khans, controller="A", chosen_faction="Khans",
                event="step.begin", context={"player": "B", "step": "beginning_of_combat"},
            )
        )
        self.assertTrue(
            siege_branch_condition_matches(
                citadel.dragons, controller="A", chosen_faction="Dragons",
                event="step.begin", context={"player": "B", "step": "beginning_of_combat"},
            )
        )
        self.assertFalse(
            siege_branch_condition_matches(
                citadel.dragons, controller="A", chosen_faction="Dragons",
                event="step.begin", context={"player": "A", "step": "beginning_of_combat"},
            )
        )

        frontier = SIEGE_CYCLE["Frontier Siege"]
        for phase in ("precombat_main", "postcombat_main"):
            self.assertTrue(
                siege_branch_condition_matches(
                    frontier.khans, controller="A", chosen_faction="Khans",
                    event="phase.begin", context={"player": "A", "phase": phase},
                )
            )
        self.assertFalse(
            siege_branch_condition_matches(
                frontier.khans, controller="A", chosen_faction="Khans",
                event="phase.begin", context={"player": "A", "phase": "combat"},
            )
        )
        self.assertTrue(
            siege_branch_condition_matches(
                frontier.dragons, controller="A", chosen_faction="Dragons",
                event="permanent.enter",
                context={"types": ["creature"], "controller": "A", "keywords": ["Flying"]},
            )
        )
        self.assertFalse(
            siege_branch_condition_matches(
                frontier.dragons, controller="A", chosen_faction="Dragons",
                event="permanent.enter",
                context={"types": ["creature"], "controller": "A", "keywords": ["Trample"]},
            )
        )

        monastery = SIEGE_CYCLE["Monastery Siege"]
        self.assertTrue(
            siege_branch_condition_matches(
                monastery.khans, controller="A", chosen_faction="Khans",
                event="step.begin", context={"player": "A", "step": "draw"},
            )
        )
        self.assertTrue(
            siege_branch_condition_matches(
                monastery.dragons, controller="A", chosen_faction="Dragons",
                event="continuous", context={},
            )
        )
        self.assertFalse(
            siege_branch_condition_matches(
                monastery.dragons, controller="A", chosen_faction="Khans",
                event="continuous", context={},
            )
        )

        palace = SIEGE_CYCLE["Palace Siege"]
        for faction in ("Khans", "Dragons"):
            self.assertTrue(
                siege_branch_condition_matches(
                    palace.branch(faction), controller="A", chosen_faction=faction,
                    event="step.begin", context={"player": "A", "step": "upkeep"},
                )
            )
            self.assertFalse(
                siege_branch_condition_matches(
                    palace.branch(faction), controller="A", chosen_faction=faction,
                    event="step.begin", context={"player": "B", "step": "upkeep"},
                )
            )

    def test_negative_validation_rejects_invalid_factions_text_and_mutated_programs(self) -> None:
        for bad in ("Mardu", "Jeskai", "Temur", "Brotherhood", "", None, 123):
            with self.assertRaises(ValueError):
                validate_siege_faction_choice(bad)

        citadel = SIEGE_CYCLE["Citadel Siege"]
        swapped = "\n".join(
            (
                "As this enchantment enters, choose Dragons or Khans.",
                citadel.khans.printed_line,
                citadel.dragons.printed_line,
            )
        )
        self.assertIsNone(match_siege_card("Citadel Siege", swapped))
        self.assertIsNone(match_siege_card("Citadel Siege", citadel.khans.printed_line))
        self.assertIsNone(match_siege_card("Unknown Siege", "\n".join(citadel.expected_lines())))

        program = _fake_program(citadel.khans)
        mutated_cases = (
            replace(program, active_zone="graveyard"),
            replace(program, cost_schema={"mana": "{1}"}),
            replace(program, trigger_limit={"per_turn": 1}),
            replace(program, effects=({"op": "put_counters", "target": "$target.0", "counter_type": "+1/+1", "amount": 3},)),
            replace(program, event_condition={"all": [{"field": FACTION_CONDITION_FIELD, "op": "eq", "value": "Dragons"}]}),
        )
        for bad_program in mutated_cases:
            with self.assertRaises(ValueError):
                siege_runtime_dependencies(bad_program)

    def test_multiplayer_privacy_and_zone_change_reset(self) -> None:
        # While pending on the stack, only controller A sees the decision packet.
        actor_view = siege_decision_privacy_projection(actor="A", viewer="A", chosen_faction=None, zone="stack")
        self.assertIsNotNone(actor_view["decision"])
        self.assertEqual(["Khans", "Dragons"], actor_view["decision"]["options"])
        self.assertIsNone(actor_view["public_chosen_faction"])
        for opponent in ("B", "C", "D"):
            opp_view = siege_decision_privacy_projection(actor="A", viewer=opponent, chosen_faction=None, zone="stack")
            self.assertIsNone(opp_view["decision"])
            self.assertIsNone(opp_view["public_chosen_faction"])

        # Once committed on the battlefield, the designation is public to all seats.
        for viewer in ("A", "B", "C", "D"):
            view = siege_decision_privacy_projection(actor="A", viewer=viewer, chosen_faction="Dragons", zone="battlefield")
            self.assertIsNone(view["decision"])
            self.assertEqual("Dragons", view["public_chosen_faction"])

        # CR 400.7: leaving the battlefield clears the active designation.
        annotations = {"chosen_faction": "Khans"}
        self.assertEqual("Khans", siege_entry_annotation_state(annotations, zone="battlefield"))
        for off_zone in ("hand", "library", "stack", "graveyard", "exile"):
            self.assertIsNone(siege_entry_annotation_state(annotations, zone=off_zone))

    def test_replay_hash_determinism_and_outpost_siege_oracle_ir(self) -> None:
        digests = set()
        for name in SIEGE_CYCLE_NAMES:
            spec = SIEGE_CYCLE[name]
            for faction in KHANS_DRAGONS_FACTIONS:
                first = siege_state_digest(spec, chosen_faction=faction, controller="A")
                second = siege_state_digest(spec, chosen_faction=faction, controller="A")
                self.assertEqual(first, second)
                self.assertEqual(64, len(first))
                digests.add(first)
                moved = siege_state_digest(spec, chosen_faction=faction, controller="A", active_zone="exile")
                self.assertNotEqual(first, moved)
                other_ctrl = siege_state_digest(spec, chosen_faction=faction, controller="B")
                self.assertNotEqual(first, other_ctrl)
        self.assertEqual(10, len(digests))

        if self.db is not None:
            outpost = self.db.lookup("Outpost Siege", fuzzy=False)
            ir = compile_oracle_card(outpost, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertEqual("exact", ir.status)
            self.assertEqual((), tuple(ir.material_residuals))


if __name__ == "__main__":
    unittest.main()
