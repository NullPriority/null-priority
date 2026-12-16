import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.spell_cast_events import SHORTFALL_CAPABILITY, SHORTFALL_LAST_VALUE
from scripts.build_test_database import build_fixture_database


class ShortfallGameTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        cards = json.loads((fixtures / "cast-mana-spent-power-threshold-cards.json").read_bytes())
        support = json.loads((fixtures / "activation-paid-result-slot-cards.json").read_bytes())
        cards["cards"].append(next(row for row in support["cards"] if row["name"] == "Counterspell"))
        cards["cards"].append({
            "oracle_id": "b8510b34-0e5f-4639-9db1-1ba40d84b800", "name": "Ancient Cellarspawn",
            "mana_cost": "{1}{B}{B}", "cmc": 3.0, "type_line": "Enchantment Creature — Horror",
            "oracle_text": "Each spell you cast that's a Demon, Horror, or Nightmare costs {1} less to cast.\n"
                           "Whenever you cast a spell, if the amount of mana spent to cast it was less than its mana value, target opponent loses life equal to the difference.",
            "colors": ["B"], "color_identity": ["B"], "layout": "normal", "keywords": [],
            "power": "3", "toughness": "3", "legalities": {"commander": "legal"},
        })
        fixture = root / "witness.json"
        fixture.write_text(json.dumps(cards), encoding="utf-8")
        build_fixture_database([fixture], root / "witness.sqlite3")
        cls.db = CardDatabase(root / "witness.sqlite3")
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Shortfall witness", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def position(self, name="Ancient Cellarspawn"):
        game = self.session(92060475)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Ancient Cellarspawn", ref="shortfall-observer")
        spell = self.add(game.engine, name, zone="hand", ref="shortfall-spell")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        self.add(game.engine, "Plains", seat="D", zone="hand", ref="hidden-shortfall-witness")
        self.assert_closed(game, source)
        game.state.players["B"].mana_pool["U"] = 2
        self.prepare(game, mana={"B": 2})
        self.checkpoint(game)
        return game, source, spell, counter

    def witness(self, countered):
        game, source, spell, counter = self.position()
        life = {seat: game.state.players[seat].life for seat in "ABCD"}
        hidden = game.state.cards[game.state.players["D"].zones["hand"][-1]].ref
        self.cast_for(game, "A", spell)
        self.target(game, "A", ["C"])
        original, trigger = game.state.stack
        self.assertEqual(2, original.context["mana_spent_total"])
        self.assertEqual(source.object_id, trigger.source_object_id)
        self.assertEqual(["C"], list(trigger.targets))
        if countered:
            self.cast_for(game, "B", counter, [original.ref])
            self.until(game, lambda g: len(g.state.stack) == 1)
            self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
            self.assertEqual(3, game.state.stack[-1].context[SHORTFALL_LAST_VALUE])
        self.assertNotIn(hidden, json.dumps(game.packet("pilot:A", full=True)))
        game = self.replay(game, load=True)
        self.until(game, lambda g: len(g.state.stack) == (0 if countered else 1))
        life["C"] -= 1
        self.assertEqual(life, {seat: game.state.players[seat].life for seat in "ABCD"})
        if not countered:
            self.assertEqual("stack", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_discounted_horror_loses_life_before_resolution(self):
        self.witness(False)

    def test_countered_horror_retains_shortfall(self):
        self.witness(True)

    def test_full_price_artifact_has_no_trigger(self):
        game, source, spell, _ = self.position("Mind Stone")
        self.cast_for(game, "A", spell)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertEqual(2, game.state.stack[-1].context["mana_spent_total"])
        self.replay(game, load=True)

    def test_shortfall_dependency_and_target_mutations(self):
        game, source, _, _ = self.position()
        self.assert_requires_capability(source.oracle_id, SHORTFALL_CAPABILITY)
        program, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if SHORTFALL_CAPABILITY in p.capability_dependencies)
        for changed in (
            replace(program, target_schema={**program.target_schema, "player_relation": "any"}),
            replace(program, effects=({**program.effects[0], "amount": 1},)),
            replace(program, event_condition={**program.event_condition, "value": 1}),
        ):
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile="commander_review",
            )["strict"])

    def test_shortfall_implementation_mutation(self):
        with patch("_quorune_rules_native.controlled_cast_shortfall_native", return_value=2):
            self.assert_mutation_detected(type(self)("test_discounted_horror_loses_life_before_resolution"))
