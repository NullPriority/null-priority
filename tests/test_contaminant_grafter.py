import scenario_protocol_fixture as scenario
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules import aggregated_arrival_counters
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.one_or_more_combat_proliferate import CAPABILITY
from scripts.build_test_database import build_fixture_database


class ContaminantGrafterTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="contaminant-grafter.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "contaminant-grafter-cards.json",
        ),
        deck_name="Contaminant Grafter",
        commander="Generic Bound Commander",
        land="Generic Bound Plains",
    )

    def test_grafter_proliferates_once_for_the_entire_combat_damage_step(self):
        for combat in (False, True):
            with self.subTest(combat=combat):
                game = self.session(50820341 + combat)
                grafter = self.add(game.engine, "Contaminant Grafter")
                shock = self.add(game.engine, "Shock", zone="hand")
                attackers = tuple(self.add(game.engine, "Grizzly Bears", ref=f"grafter-attacker-{i}") for i in range(2))
                for attacker in attackers:
                    attacker.acquired_control_turn_count = -1
                for seat in "BC":
                    game.state.players[seat].poison = 1
                scenario.prepare_checkpoint(self, game, grafter, mana={"R": 1})
                if combat:
                    self.attack(game, list(zip(attackers, "BC", strict=True)))
                    self.until(game, lambda s: s.state.players["B"].life == s.state.players["C"].life == 38)
                else:
                    self.cast_for(game, "A", shock, ["B"])
                    self.resolve_top(game)
                self.assertEqual(int(combat), self.trigger_count(game, grafter))
                if combat:
                    pending = self.resolve(game)
                    self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                    game = self.replay(game, load=True)
                    command = {"action_id": "choose", "objects": ["B", "C"]}
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:B", command).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    result = game.act("pilot:A", command)
                    self.assertTrue(result.ok, result.summary)
                self.assertEqual([2, 2] if combat else [1, 1], [game.state.players[seat].poison for seat in "BC"])
                self.replay(game, load=True)

    def test_grafter_requires_the_whole_damage_step_capability(self):
        self.assert_requires_capability("ba922414-878f-4261-9bce-500c5c9e9506", CAPABILITY)

    def test_grafter_per_defender_aggregation_mutation_is_detected(self):
        original = aggregated_arrival_counters.capture_trigger_aggregation_context

        def add_recipient(stack_context, program, source, event, context):
            original(stack_context, program, source, event, context)
            if CAPABILITY in program.capability_dependencies:
                stack_context["one_or_more_aggregation_id"] += str(context["player"])

        test = type(self)("test_grafter_proliferates_once_for_the_entire_combat_damage_step")
        with patch.object(aggregated_arrival_counters, "capture_trigger_aggregation_context", add_recipient):
            self.assert_mutation_detected(test)
