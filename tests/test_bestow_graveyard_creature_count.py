from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.native_rules import native
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class BestowGraveyardCreatureCountTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "bestow-graveyard-creature-count.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/bestow-graveyard-creature-count-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Bestow counts all creature cards in graveyards", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_native_dual_recipient_count_retains_both_exact_handlers(self):
        record = self.db.lookup("Nighthowler", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                nodes = [node for node in ir.faces[0].nodes if (node.template_id or "").endswith("graveyard-creature-count-v1")]
                self.assertEqual({"continuous", "characteristics.evaluate"}, {node.event for node in nodes})
                self.assertTrue(all(len(node.handlers) == 1 for node in nodes))
                programs = generated_programs(self.db, record, **options)
                self.assertEqual(len(programs), len({program.ability_id for program in programs}))
                with patch.object(native, "AbilityFragmentModels", wraps=native.AbilityFragmentModels) as owner:
                    owner.is_graveyard_creature_dual_recipient_modifier.return_value = False
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_cast_and_bestow_update_from_foreign_graveyards_and_detachment(self):
        for bestow in (False, True):
            with self.subTest(bestow=bestow):
                game = self.session(38380010 + int(bestow))
                source = self.add(game.engine, "Nighthowler", zone="hand")
                bearer = self.add(game.engine, "Grizzly Bears", ref="nighthowler-bearer")
                self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="nighthowler-first-count")
                self.add(game.engine, "Grizzly Bears", seat="D", zone="graveyard", ref="nighthowler-second-count")
                self.add(game.engine, "Plains", seat="C", zone="graveyard", ref="nighthowler-ignored-land")
                victim = self.add(game.engine, "Wind Drake", seat="C", ref="nighthowler-third-count")
                burn = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 2, "B": 2})
                game.state.players["B"].mana_pool.update({"R": 1, "U": 1})
                self.checkpoint(game)

                if bestow:
                    action = self.action(game, "A", source)
                    result = game.act("pilot:A", {"action_id": action["id"], "cost_option": "bestow",
                                                  "targets": [bearer.ref], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                else:
                    self.cast(game, "A", source)
                self.resolve_top(game)

                recipient = bearer if bestow else source
                initial = 4 if bestow else 2
                self.assertEqual(initial, game.engine._numeric_stat(recipient.object_id, "power"))
                self.cast_for(game, "B", burn, [victim.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
                self.assertEqual(initial + 1, game.engine._numeric_stat(recipient.object_id, "power"))
                self.assertEqual(initial + 1, game.engine._numeric_stat(recipient.object_id, "toughness"))

                if bestow:
                    self.cast_for(game, "B", bounce, [bearer.ref])
                    game = self.replay(game, load=True)
                    self.resolve_top(game)
                    self.assertIsNone(game.state.cards[source.object_id].attached_to)
                    self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                    self.assertEqual(3, game.engine._numeric_stat(source.object_id, "power"))
                self.replay(game, load=True)
