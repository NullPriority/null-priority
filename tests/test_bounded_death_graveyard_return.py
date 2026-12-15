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
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class BoundedDeathGraveyardReturnTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "bounded-death-graveyard-return.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/bounded-death-graveyard-return-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Bounded death graveyard return", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_exact_death_requires_native_recognition_and_the_other_owned_creature_filter(self):
        record = self.db.lookup("Gixian Puppeteer", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = (node for node in ir.faces[0].nodes if node.event == "creature.dies.self")
                self.assertEqual({
                    "zones": ["graveyard"], "categories": ["card"], "owner_relation": "you", "types_any": ["creature"],
                    "mana_value_max": 3, "source_exclusion": True, "count": 1,
                }, node.target_schema)
                with patch.object(native, "GraveyardReturnChoiceCompiler", wraps=native.GraveyardReturnChoiceCompiler) as owner:
                    owner.is_bounded_other_creature_death_return_text.return_value = False
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_second_draw_and_death_return_use_separate_typed_results(self):
        game = self.session(35530001)
        source = self.add(game.engine, "Gixian Puppeteer")
        draw = self.add(game.engine, "Divination", zone="hand")
        removal = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        creature = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="puppeteer-owned")
        foreign = self.add(game.engine, "Grizzly Bears", seat="C", zone="graveyard", ref="puppeteer-foreign")
        high = self.add(game.engine, "Shivan Dragon", zone="graveyard")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 2, "U": 1})
        game.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(game)
        initial = tuple(game.state.players[seat].life for seat in "ABCD")

        self.cast(game, "A", draw)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((initial[0] + 2, *(life - 2 for life in initial[1:])),
                         tuple(game.state.players[seat].life for seat in "ABCD"))

        self.cast_for(game, "B", removal, [source.ref])
        decision = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        before = authoritative_state_hash(game.state)
        for ref in (foreign.ref, high.ref, game.state.cards[source.object_id].ref):
            result = game.act("pilot:A", {"action_id": "choose", "targets": [ref]})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", [creature.ref])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[creature.object_id].zone)
        self.assertFalse(game.state.cards[creature.object_id].tapped)
        self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in (source, foreign, high)))
        self.replay(game, load=True)
