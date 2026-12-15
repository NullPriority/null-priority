from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.native_rules import native
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CARD = "Traxos, Scourge of Kroog"


class TappedHistoricUntapTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "tapped-historic-untap.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/tapped-historic-untap-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Historic untap and ordinary untap prohibition", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_compound_static_and_historic_result_have_independent_native_bindings(self):
        record = self.db.lookup(CARD, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertTrue({"zone.change", "untap.step", "spell.cast"} <=
                                {node.event for node in ir.faces[0].nodes})
                for method in ("tapped_and_untap_step_source", "historic_source_untap_subject"):
                    with patch.object(native, "EntryCharacteristicPlans", wraps=native.EntryCharacteristicPlans) as owner:
                        getattr(owner, method).return_value = None
                        self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_cast_enters_tapped_and_only_historic_cast_untaps_it(self):
        game = self.session(34680001)
        source = self.add(game.engine, CARD, zone="hand")
        plain = self.add(game.engine, "Grizzly Bears", zone="hand")
        historic = self.add(game.engine, "Darksteel Myr", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 8, "G": 1})
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.cast(game, "A", plain)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.cast(game, "A", historic)
        self.assertEqual(1, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_normal_untap_step_keeps_the_source_tapped_and_untaps_another_permanent(self):
        game = self.session(34680002)
        source = self.add(game.engine, CARD)
        other = self.add(game.engine, "Grizzly Bears", ref="traxos-ordinary-untapper")
        source.tapped = other.tapped = True
        self.assert_closed(game, source)
        self.prepare(game, actor="D", active="D")
        game.state.last_normal_turn_player = "D"
        self.checkpoint(game)

        def a_upkeep(current):
            return current.state.active_player == "A" and current.state.step == "upkeep"

        self.until(game, lambda current: a_upkeep(current)
                   or getattr(current.state.pending_decision, "kind", None) == "cleanup.discard")
        if not a_upkeep(game):
            decision = game.state.pending_decision
            self.assertEqual(["D"], decision.actors)
            offered = decision.payload_by_actor["D"]
            cards = [row["id"] for row in offered["hand"][:offered["count"]]]
            result = game.act("pilot:D", {"action_id": "discard", "cards": cards})
            self.assertTrue(result.ok, result.summary)
            self.until(game, a_upkeep)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(game.state.cards[other.object_id].tapped)
        self.replay(game, load=True)
