"""Original multiplayer occurrence witness for combat-recipient goad."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class CombatRecipientGoadWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "combat-recipient-goad.json"
        common = {"layout": "normal", "released_at": "2026-01-01",
                  "legalities": {"commander": "legal"}, "colors": [], "color_identity": [],
                  "mana_cost": "{1}", "cmc": 1, "oracle_text": ""}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000903134", "name": "Wildcourt Instigator",
             "type_line": "Creature — Cat Warrior", "power": "3", "toughness": "3",
             "oracle_text": "Your opponents can't cast spells during combat.\nWhenever a creature you control deals combat damage to a player, goad each creature that player controls."},
            {"oracle_id": "00000000-0000-4000-8000-000000904134", "name": "Wildcourt Runner",
             "type_line": "Creature — Cat", "power": "2", "toughness": "2"},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        database = folder / "combat-recipient-goad.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Two damaged players", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_each_damage_occurrence_goads_only_its_players_current_creatures_and_replays(self):
        game = self.session(903134)
        source = self.add(game.engine, "Wildcourt Instigator")
        first = self.add(game.engine, "Wildcourt Runner", ref="FIRST")
        second = self.add(game.engine, "Wildcourt Runner", ref="SECOND")
        b_creature = self.add(game.engine, "Wildcourt Runner", seat="B", ref="B-CREATURE")
        c_creature = self.add(game.engine, "Wildcourt Runner", seat="C", ref="C-CREATURE")
        d_creature = self.add(game.engine, "Wildcourt Runner", seat="D", ref="D-CREATURE")
        for card in (first, second):
            card.acquired_control_turn_count = -1
        for card in (b_creature, c_creature):
            card.tapped = True
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(first, "B"), (second, "C")])
        self.until(game, lambda s: self.trigger_count(s, source) == 2)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        for card in (b_creature, c_creature):
            self.assertEqual(["A"], [entry.player for entry in game.state.cards[card.object_id].goaded_by])
        self.assertEqual([], game.state.cards[d_creature.object_id].goaded_by)
        self.assertEqual([], game.state.cards[first.object_id].goaded_by)
        self.replay(game, load=True)

    def test_goad_requires_a_creature_combat_occurrence_and_exact_recipient(self):
        game = self.session(904134)
        source = self.add(game.engine, "Wildcourt Instigator")
        self.assert_closed(game, source)
        program = next(p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                       if p.event == "damage.dealt")
        effect, = program.effects
        condition = program.event_condition
        weakened = {"all": [row for row in condition["all"] if row.get("field") != "source_types"]}
        wrong_recipient = {**effect, "predicate": {**effect["predicate"], "controller": "$controller"}}
        for variant in (replace(program, event_condition=weakened), replace(program, effects=(wrong_recipient,)),
                        replace(program, effects=({**effect, "schema_version": True},)),
                        replace(program, coverage=tuple(value for value in program.coverage
                                                        if value != "current_ability_fragment_required"))):
            binding = bind_semantic_program_runtime(variant, capability_registry=self.registry,
                                                   profile="commander_review")
            self.assertFalse(binding["strict"], binding)

    def test_departed_source_keeps_trigger_and_new_recipient_creature_joins_cohort(self):
        game = self.session(905134)
        source = self.add(game.engine, "Wildcourt Instigator")
        attacker = self.add(game.engine, "Wildcourt Runner", ref="ATTACKER")
        target = self.add(game.engine, "Wildcourt Runner", seat="B", ref="OLD")
        other = self.add(game.engine, "Wildcourt Runner", seat="C", ref="OTHER")
        attacker.acquired_control_turn_count = -1
        target.tapped = True
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(attacker, "B")])
        self.until(game, lambda session: self.trigger_count(session, source) == 1)
        game.engine.move_card(source.object_id, "graveyard", reason="Remove the original trigger source")
        late = self.add(game.engine, "Wildcourt Runner", seat="B", ref="LATE")
        self.checkpoint(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        for card in (target, late):
            self.assertEqual(["A"], [entry.player for entry in game.state.cards[card.object_id].goaded_by])
        self.assertEqual([], game.state.cards[other.object_id].goaded_by)
        self.replay(game, load=True)
