"""Coppercoat's same-recipient anthem and Ward through normal actions."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CARD = "Coppercoat Vanguard"
COMMANDER = "Generic Bound Commander"


class CoppercoatVanguardTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "coppercoat.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [fixtures / "bound-effect-program-cards.json", fixtures / "coppercoat-vanguard-cards.json"],
            database,
        )
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Coppercoat Vanguard",
            [DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [COMMANDER],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_original_uses_both_trusted_layers_and_requires_the_native_compound(self):
        card = self.db.lookup(CARD, fuzzy=False)

        def compile_original():
            return compile_oracle_card(
                card, capability_registry=self.registry, capability_profile="commander_review",
            )

        exact = compile_original()
        self.assertEqual("exact", exact.status, exact.material_residuals)
        self.assertEqual(
            {
                "continuous.power_toughness.fixed_anthem",
                "continuous.ability.fixed_query_keyword_grant",
                "trigger.keyword.ward.fixed_generic",
            },
            set(exact.faces[0].nodes[0].capability_dependencies),
        )
        with patch("_quorune_rules_native.native_anthem_ward_clauses", return_value=None):
            self.assertTrue(compile_original().material_residuals)

    def test_only_other_controlled_humans_gain_power_and_ward_in_targeting_replay(self):
        game = self.session(9223564)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, CARD, ref="coppercoat-source")
        ally = self.add(game.engine, "Elite Vanguard", ref="coppercoat-ally")
        foreign = self.add(game.engine, "Elite Vanguard", seat="B", ref="coppercoat-foreign")
        bear = self.add(game.engine, "Grizzly Bears", ref="coppercoat-bear")
        spells = [
            self.add(game.engine, "Unsummon", seat="B", zone="hand", ref=f"coppercoat-bounce-{i}")
            for i in range(3)
        ]
        for card in (source, *spells):
            self.assert_closed(game, card)
        self.assertEqual(
            [(2, 2), (3, 1), (2, 1), (2, 2)],
            [(game.engine._numeric_stat(card.object_id, "power"),
              game.engine._numeric_stat(card.object_id, "toughness"))
             for card in (source, ally, foreign, bear)],
        )
        self.prepare(game)
        game.state.players["B"].mana_pool.update(U=3, C=1)
        self.checkpoint(game)

        self.cast_for(game, "B", spells[0], [foreign.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[foreign.object_id].zone)

        self.cast_for(game, "B", spells[1], [ally.ref])
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (pending.kind, pending.actors))
        self.assertTrue(pending.payload_by_actor["B"]["payable"])
        game = self.replay(game, load=True)
        decline = {"action_id": "choose", "pay": False, "plan": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", decline).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:B", decline)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[ally.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[spells[1].object_id].zone)

        self.cast_for(game, "B", spells[2], [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual(2, game.engine._numeric_stat(ally.object_id, "power"))
        self.replay(game, load=True)
