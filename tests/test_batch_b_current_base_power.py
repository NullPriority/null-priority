"""Original independent attack-power witnesses; execution belongs to the lead."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace

from _quorune_rules_native import CurrentBasePowerCounters

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class ControllerCurrentBasePowerWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "current-base-power.json"
        common = {"layout": "normal", "released_at": "2026-01-01",
                  "legalities": {"commander": "legal"}, "colors": [], "color_identity": [],
                  "mana_cost": "{1}", "cmc": 1, "oracle_text": ""}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000903113", "name": "Watchful Canopy Regent",
             "type_line": "Creature — Cat Noble", "power": "3", "toughness": "4",
             "oracle_text": "Whenever Watchful Canopy Regent attacks, for each creature you control with power greater than that creature's base power, put a number of +1/+1 counters on that creature equal to the difference."},
            {"oracle_id": "00000000-0000-4000-8000-000000904113", "name": "Cedar Ward",
             "type_line": "Creature — Bear", "power": "2", "toughness": "2"},
            {"oracle_id": "00000000-0000-4000-8000-000000905113", "name": "Cedar Tower",
             "type_line": "Creature — Giant", "power": "5", "toughness": "5"},
            {"oracle_id": "00000000-0000-4000-8000-000000906113", "name": "Canopy Multiplier",
             "type_line": "Enchantment",
             "oracle_text": "If an effect would put one or more counters on a permanent you control, it puts twice that many of those counters on that permanent instead."},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        database = folder / "current-base-power.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Power comparison", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_each_controlled_creature_uses_its_own_current_power_and_replays(self):
        game = self.session(903113)
        source = self.add(game.engine, "Watchful Canopy Regent")
        first = self.add(game.engine, "Cedar Ward", ref="FIRST")
        second = self.add(game.engine, "Cedar Tower", ref="SECOND")
        untouched = self.add(game.engine, "Cedar Ward", ref="UNTOUCHED")
        foreign = self.add(game.engine, "Cedar Ward", seat="B", ref="FOREIGN")
        source.acquired_control_turn_count = -1
        first.counters["+1/+1"] = 2
        second.counters["+1/+1"] = 1
        foreign.counters["+1/+1"] = 3
        for card in (source, first, second, untouched, foreign):
            self.assert_closed(game, card)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(source, "C")])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(4, game.state.cards[first.object_id].counters.get("+1/+1", 0))
        self.assertEqual(2, game.state.cards[second.object_id].counters.get("+1/+1", 0))
        self.assertEqual(0, game.state.cards[untouched.object_id].counters.get("+1/+1", 0))
        self.assertEqual(3, game.state.cards[foreign.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)

    def test_compiled_instruction_and_sealed_shares_reject_mutation(self):
        game = self.session(904113)
        source = self.add(game.engine, "Watchful Canopy Regent")
        self.assert_closed(game, source)
        program = next(p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                       if p.event == "creature.attacks")
        effect, = program.effects
        variants = [replace(program, effects=(changed,))
                    for changed in ({**effect, "schema_version": True}, {**effect, "extra": 1})]
        variants.append(replace(program, coverage=tuple(value for value in program.coverage
                                                        if value != "current_ability_fragment_required")))
        for variant in variants:
            binding = bind_semantic_program_runtime(variant, capability_registry=self.registry,
                                                   profile="commander_review")
            self.assertFalse(binding["strict"], binding)
        for shares, refs in (({"one": 1}, ("one", "one")), ({"one": True}, ("one",)),
                             ({"one": 0}, ("one",)), ({"other": 2}, ("one",))):
            with self.subTest(shares=shares, refs=refs), self.assertRaises(ValueError):
                CurrentBasePowerCounters.shares(shares, refs, "+1/+1", 1, len(refs), 2)

    def test_planner_snapshots_distinct_amounts_without_mutating_state(self):
        game = self.session(905113)
        first = self.add(game.engine, "Cedar Ward", ref="FIRST")
        second = self.add(game.engine, "Cedar Tower", ref="SECOND")
        phased = self.add(game.engine, "Cedar Ward", ref="PHASED")
        foreign = self.add(game.engine, "Cedar Ward", seat="B", ref="FOREIGN")
        first.counters["+1/+1"] = 2
        second.counters["+1/+1"] = 1
        phased.counters["+1/+1"] = 3
        phased.phased_out = True
        foreign.counters["+1/+1"] = 3
        self.prepare(game)
        before = authoritative_state_hash(game.state)
        requests = CurrentBasePowerCounters.plan(game.engine, "A", "stack-witness")
        self.assertEqual({first.object_id: 2, second.object_id: 1},
                         {request.subject_id: request.amount for request in requests})
        self.assertTrue(all(request.placing_player == "A" and request.source_ref == "stack-witness"
                            and request.counter_name == "+1/+1" for request in requests))
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_source_departure_does_not_freeze_resolution_time_creature_set(self):
        game = self.session(906113)
        source = self.add(game.engine, "Watchful Canopy Regent")
        old = self.add(game.engine, "Cedar Ward", ref="OLD")
        old.counters["+1/+1"] = 1
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(source, "C")])
        game.engine.move_card(source.object_id, "graveyard", reason="Remove the trigger source")
        late = self.add(game.engine, "Cedar Tower", ref="LATE")
        late.counters["+1/+1"] = 2
        self.checkpoint(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.cards[old.object_id].counters["+1/+1"])
        self.assertEqual(4, game.state.cards[late.object_id].counters["+1/+1"])
        self.replay(game, load=True)

    def test_one_batch_runs_normal_counter_quantity_replacements(self):
        game = self.session(907113)
        source = self.add(game.engine, "Watchful Canopy Regent")
        doubler = self.add(game.engine, "Canopy Multiplier")
        first = self.add(game.engine, "Cedar Ward", ref="FIRST")
        second = self.add(game.engine, "Cedar Tower", ref="SECOND")
        first.counters["+1/+1"] = 2
        second.counters["+1/+1"] = 1
        source.acquired_control_turn_count = -1
        for card in (source, doubler):
            self.assert_closed(game, card)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(source, "B")])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(6, game.state.cards[first.object_id].counters["+1/+1"])
        self.assertEqual(3, game.state.cards[second.object_id].counters["+1/+1"])
        self.replay(game, load=True)
