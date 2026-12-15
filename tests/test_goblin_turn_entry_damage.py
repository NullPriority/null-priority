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
from quorune.public_history_query_model import CONTROLLED_SUBTYPE_ENTRY_CAPABILITY, controlled_subtype_entry_query
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CARD = "Hobgoblin Bandit Lord"
ENTRY = "the number of Goblins that entered the battlefield under your control this turn"


class GoblinTurnEntryDamageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "goblin-turn-entry-damage.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/goblin-turn-entry-damage-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Goblin turn entries", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_original_activation_requires_the_typed_controlled_entry_owner(self):
        card = self.db.lookup(CARD, fuzzy=False)
        from quorune.compiler import scalar_effect_amounts as scalar

        original = scalar._compiler

        def without_entry(text, *args):
            if ENTRY in text:
                return None
            return original.scalar_effect_amount_template(text, *args)

        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(card, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                ability, = (node for node in ir.faces[0].nodes if node.event == "activate")
                self.assertIn(CONTROLLED_SUBTYPE_ENTRY_CAPABILITY, ability.capability_dependencies)
                self.assertEqual(controlled_subtype_entry_query("goblin").to_dict(),
                                 ability.effects[0]["amount"]["history_count"])
                for old, new in (("Goblins", "other Goblins"), ("under your control", "under their owners’ control")):
                    changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
                    self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)
                with patch.object(scalar, "_compiler", wraps=original) as adapter:
                    adapter.scalar_effect_amount_template.side_effect = without_entry
                    self.assertNotEqual("exact", compile_oracle_card(card, **options).status)

    def test_paid_activation_counts_source_tokens_and_kindred_entries_under_the_original_actor(self):
        game = self.session(31060012)
        engine = game.engine
        source = self.add(engine, CARD, zone="hand")
        kindred = self.add(engine, "Boggart Shenanigans", zone="hand")
        token_spell = self.add(engine, "Dragon Fodder", zone="hand")
        foreign = self.add(engine, "Goblin Motivator", seat="B", zone="hand")
        self.add(engine, "Vedalken Orrery", seat="A", ref="hobgoblin-friendly-flash")
        self.add(engine, "Vedalken Orrery", seat="B", ref="hobgoblin-foreign-flash")
        self.add(engine, "Fervor")
        self.add(engine, "Mountain", seat="B")
        self.add(engine, "Grizzly Bears")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 4, "R": 5})
        self.checkpoint(game)

        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "A", token_spell)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, sum(card.is_token and card.controller == "A" and card.zone == "battlefield"
                                for card in game.state.cards.values()))

        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = (row for row in rows if row["id"].startswith(f"activate:{source.ref}:"))
        accepted = game.act("pilot:A", {"action_id": activation["id"], "targets": ["D"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertTrue(game.state.cards[source.object_id].tapped)

        self.cast_for(game, "B", foreign)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[foreign.object_id].zone)
        self.cast_for(game, "A", kindred)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[kindred.object_id].zone)
        self.assertEqual(40, game.state.players["D"].life)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual((40, 40, 36), tuple(game.state.players[seat].life for seat in "BCD"))
        self.replay(game, load=True)
