from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.source_death_power_rad import CAPABILITY, runtime_dependencies
from scripts.build_test_database import build_fixture_database


class SourceDeathPowerRadTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "source-death-power-rad.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/source-death-power-rad-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Source death power rad counters", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_original_death_trigger_needs_native_matcher_and_exact_rad_scope(self):
        game = self.session(35470000)
        source = self.add(game.engine, "Feral Ghoul")
        record = self.db.lookup(source.printed_name, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = (node for node in ir.faces[0].nodes if node.event == "creature.dies.self")
                self.assertIn(CAPABILITY, node.capability_dependencies)
                with patch("quorune.native_rules.native.native_source_death_power_rad_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

        program, = (program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if program.event == "creature.dies.self")
        for changed in ({"subjects": "controller"}, {"counter": "energy"}, {"amount": 2}):
            with self.assertRaisesRegex(ValueError, "original untargeted death"):
                runtime_dependencies(replace(program, effects=({**program.effects[0], **changed},)))

    def test_actual_buffed_or_zero_power_death_resolves_only_for_opponents(self):
        for power in (5, 0):
            with self.subTest(power=power):
                game = self.session(35470010 + power)
                source = self.add(game.engine, "Feral Ghoul")
                modifier = self.add(game.engine, "Giant Growth" if power else "Disfigure", zone="hand")
                removal = self.add(game.engine, "Murder", seat="B", zone="hand")
                self.assert_closed(game, source)
                self.prepare(game, mana={"G": 1, "B": 1})
                game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
                self.checkpoint(game)

                self.cast(game, "A", modifier, [source.ref])
                self.resolve_top(game)
                if power:
                    self.assertEqual(power, game.engine._numeric_stat(source.object_id, "power"))
                    self.cast_for(game, "B", removal, [source.ref])
                    self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertTrue(all(game.state.players[seat].counters.get("rad", 0) == 0 for seat in "ABCD"))

                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual((0, power, power, power),
                                 tuple(game.state.players[seat].counters.get("rad", 0) for seat in "ABCD"))
                self.replay(game, load=True)
