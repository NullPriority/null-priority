"""A cast trigger consumes the committed spell value, even after it leaves the stack."""

import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class CastManaValueSourceGrowthTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "cast-mana-value-source-growth.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "cast-mana-value-source-growth-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Cast mana value", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_cicada_uses_announced_mana_value_and_grants_trample_for_zero(self):
        game = self.session(60367800)
        source = self.add(game.engine, "Skittering Cicada")
        colored = self.add(game.engine, "Grizzly Bears", zone="hand")
        zero = self.add(game.engine, "Ornithopter", zone="hand")
        variable = self.add(game.engine, "Walking Ballista", zone="hand")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 5, "G": 1})
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        self.cast_for(game, "A", colored)
        self.resolve_top(game)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertNotIn("trample", game.engine._combat_keywords(game.state.cards[source.object_id]))

        self.cast_for(game, "A", zero)
        self.assertEqual(1, self.trigger_count(game, source))
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertEqual(2, game.engine._numeric_stat(source.object_id, "power"))
        self.assertIn("trample", game.engine._combat_keywords(game.state.cards[source.object_id]))

        self.priority(game, "A")
        row = self.action(game, "A", variable)
        result = game.act("pilot:A", {"action_id": row["id"], "x": 2, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(1, self.trigger_count(game, source))
        spell, = (item for item in game.state.stack if item.kind == "spell")
        self.cast_for(game, "B", counter, [spell.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[variable.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual((6, 6), tuple(
            game.engine._numeric_stat(source.object_id, stat) for stat in ("power", "toughness")
        ))
        self.assertIn("trample", game.engine._combat_keywords(game.state.cards[source.object_id]))
        turn = game.state.turn_sequence
        self.until(game, lambda session: session.state.turn_sequence > turn
                   and session.state.pending_decision is not None
                   and session.state.pending_decision.kind == "priority")
        self.assertEqual(2, game.engine._numeric_stat(source.object_id, "power"))
        self.assertNotIn("trample", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.replay(game, load=True)
