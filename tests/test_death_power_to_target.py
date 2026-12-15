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
from scripts.build_test_database import build_fixture_database


class DeathPowerToTargetTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "death-power-to-target.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/death-power-to-target-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Death power counters", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_scalar_is_the_departed_creatures_power_and_not_the_new_targets(self):
        record = self.db.lookup("Death's Presence", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        effect, = node.effects
        self.assertEqual("$target.0", effect["card"])
        self.assertEqual("power", effect["amount"]["characteristic"])
        self.assertEqual("event_object_characteristic", effect["amount"]["origin"])
        for before, after in (("the creature that died", "all creatures that died"),
                              ("creature you control dies", "creature you control enters")):
            with self.subTest(after=after):
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after, 1))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_death_captures_last_known_modified_power_and_requires_a_controlled_target(self):
        game = self.session(181771)
        source = self.add(game.engine, "Death's Presence")
        victim = self.add(game.engine, "Rumbling Baloth")
        victim.counters["+1/+1"] = 1
        recipient = self.add(game.engine, "Grizzly Bears")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="foreign-recipient")
        spell = self.add(game.engine, "Murder", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"B": 3})
        self.checkpoint(game)
        self.cast(game, "A", spell, [victim.ref])
        decision = self.resolve(game)
        self.assertEqual("semantic.target", decision.kind)
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [foreign.ref]}).ok)
        self.target(game, "A", [recipient.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(5, game.state.cards[recipient.object_id].counters.get("+1/+1"))
        self.assertFalse(game.state.cards[foreign.object_id].counters)
        self.replay(game, load=True)
