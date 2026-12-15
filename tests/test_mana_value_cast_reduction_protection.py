"""Thryx lowers the qualifying price and protects that committed cast."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CARD = "Thryx, the Sudden Storm"


class ManaValueCastReductionProtectionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "mana-value-cast-reduction-protection.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/mana-value-cast-reduction-protection-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Mana-value cast protection", [DeckEntry(commander, 1, "commander"),
                                                                 DeckEntry("Plains", 30)], [commander])

    def test_complete_native_line_has_independent_price_and_counter_components(self):
        record = self.db.lookup(CARD, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        programs = generated_programs(self.db, record, **options)
        self.assertEqual(len(programs), len({program.ability_id for program in programs}))
        declared = {capability for program in programs for capability in program.capability_dependencies}
        self.assertTrue({"casting.cost.modifier.fixed_query", "stack.counter.prohibition.fixed_query_static"} <= declared)
        with patch("quorune.native_rules.native.native_cast_value_five_reduction_and_protection", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_original_mana_value_five_cast_gets_both_results_and_small_spell_gets_neither(self):
        for protected in (False, True):
            with self.subTest(protected=protected):
                game = self.session(62948100 + int(protected))
                source = self.add(game.engine, CARD, ref="storm-cast-protection")
                cast = self.add(game.engine, "Jace's Ingenuity" if protected else "Divination",
                                zone="hand", ref="storm-protected-spell")
                counter = self.add(game.engine, "Counterspell", seat="B", zone="hand", ref="storm-opposing-counter")
                for card in (source, cast, counter):
                    self.assert_closed(game, card)
                self.prepare(game, mana={"C": 2, "U": 2})
                game.state.players["B"].mana_pool["U"] = 2
                self.checkpoint(game)

                action = self.action(game, "A", cast)
                option, = [row for row in action["cost_options"] if row["id"] == "normal"]
                self.assertEqual(2, option["requirements"]["GENERIC"])
                self.cast(game, "A", cast)
                item = next(row for row in game.state.stack if row.card_object_id == cast.object_id)
                self.cast_for(game, "B", counter, [item.ref])
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual("stack" if protected else "graveyard", game.state.cards[cast.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[counter.object_id].zone)
                if protected:
                    hand_count = len(game.state.players["A"].zones["hand"])
                    self.resolve_top(game)
                    self.assertEqual(hand_count + 3, len(game.state.players["A"].zones["hand"]))
                self.replay(game, load=True)
