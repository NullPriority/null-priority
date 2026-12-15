from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.noncreature_cast_damage import validate_scope
from scripts.build_test_database import build_fixture_database


class NoncreatureCastDamageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "noncreature-cast-damage.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/ability-source-counter-cards.json",
            ROOT / "tests/fixtures/noncreature-cast-damage-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Noncreature cast damage", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_scope_requires_the_original_caster_and_noncreature_history(self):
        record = self.db.lookup("Magebane Lizard", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (node for node in ir.faces[0].nodes if node.event == "spell.cast")
        self.assertIn("condition.history.fixed_public_query", node.capability_dependencies)
        self.assertEqual("$context.player", node.effects[0]["target"])
        for before, after in (("a noncreature spell", "a creature spell"),
                              ("number of noncreature spells", "number of artifact spells"),
                              ("this turn", "this game")):
            with self.subTest(after=after):
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_response_and_prior_cast_count_for_the_caster_even_after_source_returns_to_hand(self):
        game = self.session(885991)
        stone = self.add(game.engine, "Mind Stone", zone="hand")
        source = self.add(game.engine, "Magebane Lizard", zone="hand")
        body = self.add(game.engine, "Grizzly Bears", zone="hand")
        ring = self.add(game.engine, "Sol Ring", zone="hand")
        bounce = self.add(game.engine, "Unsummon", zone="hand")
        self.assert_closed(game, source)
        program, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id) if p.event == "spell.cast")
        with self.assertRaises(ValueError):
            validate_scope(replace(program, event_condition=None))
        self.prepare(game, mana={"C": 9, "U": 1, "G": 1, "R": 1})
        self.checkpoint(game)
        before = {seat: game.state.players[seat].life for seat in "ABCD"}
        for card in (stone, source, body):
            self.cast(game, "A", card)
            self.assertEqual(0, self.trigger_count(game, source))
            self.assertIsNone(self.resolve(game))
        self.cast(game, "A", ring)
        self.assertEqual(1, self.trigger_count(game, source))
        self.cast_for(game, "A", bounce, [source.ref])
        self.assertEqual(2, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(before["A"] - 3, game.state.players["A"].life)
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(game))
        before["A"] -= 6
        self.assertEqual(before, {seat: game.state.players[seat].life for seat in "ABCD"})
        self.replay(game, load=True)

    def test_opponents_cast_is_counted_only_against_that_opponent(self):
        game = self.session(885992)
        source = self.add(game.engine, "Magebane Lizard", seat="B")
        ring = self.add(game.engine, "Sol Ring", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 1})
        self.checkpoint(game)
        before = {seat: game.state.players[seat].life for seat in "ABCD"}
        self.cast(game, "A", ring)
        self.assertIsNone(self.resolve(game))
        before["A"] -= 1
        self.assertEqual(before, {seat: game.state.players[seat].life for seat in "ABCD"})
        self.replay(game, load=True)
