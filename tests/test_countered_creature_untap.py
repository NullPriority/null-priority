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
from quorune.turn_step_owner import TURN_STEPS
from scripts.build_test_database import build_fixture_database


class CounteredCreatureUntapTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "countered-creature-untap.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/countered-creature-untap-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Creatures with a counter", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_controller_and_any_counter_scope_are_required(self):
        record = self.db.lookup("The Thirteenth Doctor", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (node for node in ir.faces[0].nodes if node.event == "step.begin")
        self.assertIn("state_query.permanent.any_counter", node.capability_dependencies)
        self.assertEqual(1, node.effects[0]["set"]["query"]["state_predicate"]["minimum_total_counter_count"])
        for after in ("with exactly one counter on it", "with a counter removed this turn"):
            changed = replace(record, oracle_text=record.oracle_text.replace("with a counter on it", after))
            self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_end_step_untaps_only_controlled_creatures_with_counters_including_the_source(self):
        game = self.session(880191)
        source = self.add(game.engine, "The Thirteenth Doctor")
        own = self.add(game.engine, "Grizzly Bears", ref="own")
        plain = self.add(game.engine, "Grizzly Bears", ref="plain")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="foreign")
        land = self.add(game.engine, "Forest")
        self.assert_closed(game, source)
        for card in (source, own, plain, foreign, land):
            card.tapped = True
        source.counters["+1/+1"] = 1
        own.counters["charge"] = 2
        foreign.counters["+1/+1"] = 1
        land.counters["charge"] = 1
        self.prepare(game)
        game.state.phase, game.state.step = "postcombat_main", "main"
        game.state.phase_index = TURN_STEPS.index(("postcombat_main", "main"))
        self.checkpoint(game)
        self.until(game, lambda current: self.trigger_count(current, source) == 1)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        for card in (source, own):
            self.assertFalse(game.state.cards[card.object_id].tapped)
        for card in (plain, foreign, land):
            self.assertTrue(game.state.cards[card.object_id].tapped)
        self.replay(game, load=True)
