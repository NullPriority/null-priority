"""Eidolon counts creatures and Auras in both of its battlefield forms."""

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


CARD = "Eidolon of Countless Battles"


class BestowDualContinuousCountTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "bestow-dual-continuous-count.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bestow-dual-continuous-count-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Dual continuous count", [DeckEntry(commander, 1, "commander"),
                                                             DeckEntry("Plains", 30)], [commander])

    def test_exact_native_rule_retains_two_separately_typed_recipients(self):
        from _quorune_rules_native import AbilityFragmentModels

        record = self.db.lookup(CARD, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        groups = [node for node in ir.faces[0].nodes if "creature-and-aura-counts-v1" in node.template_id]
        self.assertEqual({"characteristics.evaluate", "continuous"}, {node.event for node in groups})
        self.assertEqual([2, 2], [len(node.handlers) for node in groups])
        programs = generated_programs(self.db, record, **options)
        self.assertEqual(len(programs), len({program.ability_id for program in programs}))
        with patch("_quorune_rules_native.AbilityFragmentModels", wraps=AbilityFragmentModels) as native:
            native.is_controlled_creature_and_aura_dual_recipient_modifier.return_value = False
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_ordinary_cast_and_bestow_count_current_creatures_and_auras_through_zone_changes(self):
        for bestow in (False, True):
            with self.subTest(bestow=bestow):
                game = self.session(62948000 + int(bestow))
                source = self.add(game.engine, CARD, zone="hand", ref="bestow-count-source")
                bearer = self.add(game.engine, "Grizzly Bears", ref="bestow-count-ours")
                foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="bestow-count-theirs")
                peace = self.add(game.engine, "Pacifism", zone="hand", ref="bestow-count-extra-aura")
                remove_aura = self.add(game.engine, "Naturalize", zone="hand", seat="B", ref="bestow-count-remove-aura")
                destroy_bearer = self.add(game.engine, "Murder", zone="hand", seat="B", ref="bestow-count-remove-bearer")
                for card in (source, peace, remove_aura, destroy_bearer):
                    self.assert_closed(game, card)
                self.prepare(game, mana={"C": 3, "W": 3})
                game.state.players["B"].mana_pool.update({"C": 2, "G": 1, "B": 2})
                self.checkpoint(game)
                self.cast(game, "A", peace, [foreign.ref])
                self.resolve_top(game)

                def stats(card):
                    return tuple(game.engine._numeric_stat(card.object_id, key) for key in ("power", "toughness"))

                if bestow:
                    action = self.action(game, "A", source)
                    cast = game.act("pilot:A", {"action_id": action["id"], "cost_option": "bestow",
                                                 "targets": [bearer.ref], "pay": "auto"})
                    self.assertTrue(cast.ok, cast.summary)
                else:
                    self.cast(game, "A", source)
                self.resolve_top(game)
                self.assertEqual((5, 5) if bestow else (2, 2), stats(bearer))
                if bestow:
                    self.assertEqual(bearer.object_id, game.state.cards[source.object_id].attached_to)
                else:
                    self.assertEqual((3, 3), stats(source))
                self.assertEqual((2, 2), stats(foreign))

                self.cast_for(game, "B", remove_aura, [peace.ref])
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual((4, 4) if bestow else (2, 2), stats(bearer))
                if not bestow:
                    self.assertEqual((2, 2), stats(source))
                self.cast_for(game, "B", destroy_bearer, [bearer.ref])
                self.resolve_top(game)
                self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                self.assertIsNone(game.state.cards[source.object_id].attached_to)
                self.assertEqual((1, 1), stats(source))
                self.replay(game, load=True)
