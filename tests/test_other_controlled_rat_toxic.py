from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.damage_source import represented_toxic_value
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CARD = "Karumonix, the Rat King"


class OtherControlledRatToxicTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "other-controlled-rat-toxic.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/other-controlled-rat-toxic-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Other Rats gain toxic", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_printed_grant_requires_native_scope_and_a_typed_toxic_ability(self):
        record = self.db.lookup(CARD, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                grant, = (node for node in ir.faces[0].nodes if node.template_id == "continuous-fixed-query-keyword-grant-v2")
                descriptor, = grant.handlers
                self.assertEqual(["rat"], descriptor["condition"]["predicate"]["subtypes_all"])
                self.assertTrue(descriptor["condition"]["exclude_source"])
                self.assertIn("damage.result.toxic", grant.capability_dependencies)
                with patch("quorune.native_rules.native.is_other_controlled_rat_toxic_one_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_combat_reads_the_live_other_rat_grant_and_removing_its_source_ends_it(self):
        for stays in (False, True):
            with self.subTest(stays=stays):
                game = self.session(34710001 + int(stays))
                source = self.add(game.engine, CARD)
                rat = self.add(game.engine, "Typhoid Rats", ref="karumonix-friendly-rat")
                other = self.add(game.engine, "Grizzly Bears", ref="karumonix-nonrat")
                foreign = self.add(game.engine, "Typhoid Rats", seat="D", ref="karumonix-foreign-rat")
                foreign.tapped = True
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B")
                for attacker in (source, rat, other):
                    attacker.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)

                def toxicity(card):
                    return represented_toxic_value(game.engine._effective_card_data(game.state.cards[card.object_id]))

                self.assertEqual((1, 1, 0, 0), tuple(toxicity(card) for card in (source, rat, other, foreign)))
                self.attack(game, [(rat, "B"), (source, "C"), (other, "D")])
                if not stays:
                    self.cast_for(game, "B", bounce, [source.ref])
                    game = self.replay(game, load=True)
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                    self.assertEqual(0, toxicity(rat))
                self.until(game, lambda current: current.state.phase == "postcombat_main")
                self.assertEqual((1, 1, 0) if stays else (0, 0, 0),
                                 tuple(game.state.players[seat].poison for seat in "BCD"))
                self.assertEqual((39, 38), (game.state.players["B"].life, game.state.players["D"].life))
                self.replay(game, load=True)
