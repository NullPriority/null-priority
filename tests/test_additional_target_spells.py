"""A second target can join one destruction or own a later exile clause."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class AdditionalSpellTargetTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "additional.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/independent-target-clause-cards.json",
            ROOT / "tests/fixtures/additional-target-spells.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Additional targets", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def reject(self, game, spell, targets):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:A", {"action_id": "cast:" + spell.ref, "targets": targets, "pay": "auto"})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_same_domain_has_one_batch_and_a_nonempty_lower_bound(self):
        card = self.db.lookup("Relic Crush")
        kwargs = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(card, **kwargs)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((1, 2), (node.target_schema["min"], node.target_schema["max"]))
        self.assertEqual("destroy_targets", node.effects[0]["op"])
        changed = replace(card, oracle_text=card.oracle_text.replace("other target artifact or enchantment",
                                                                    "other target creature"))
        self.assertNotEqual("exact", compile_oracle_card(changed, **kwargs).status)

    def test_destroy_one_or_two_distinct_targets(self):
        for both in (True, False):
            with self.subTest(both=both):
                game = self.session(60831000 + both)
                spell = self.add(game.engine, "Relic Crush", zone="hand")
                artifact = self.add(game.engine, "Sol Ring", seat="B")
                enchantment = self.add(game.engine, "Glorious Anthem", seat="D")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"G": 1, "C": 4})
                self.checkpoint(game)
                self.reject(game, spell, [])
                self.reject(game, spell, [artifact.ref, artifact.ref])
                self.cast(game, "A", spell, [artifact.ref, enchantment.ref] if both else [artifact.ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[artifact.object_id].zone)
                self.assertEqual("graveyard" if both else "battlefield", game.state.cards[enchantment.object_id].zone)
                self.replay(game, load=True)

    def test_optional_public_graveyard_instant_and_learn_after_creature_exile(self):
        for include in (True, False):
            with self.subTest(include=include):
                game = self.session(60831002 + include)
                spell = self.add(game.engine, "Rise of Extus", zone="hand")
                body = self.add(game.engine, "Grizzly Bears", seat="B")
                instant = self.add(game.engine, "Counterspell", seat="D", zone="graveyard")
                land = self.add(game.engine, "Plains", seat="D", zone="graveyard")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"W": 2, "C": 4})
                self.checkpoint(game)
                self.priority(game, "A")
                targets = [{"group": "clause_0", "ref": body.ref}]
                self.reject(game, spell, [*targets, {"group": "clause_1", "ref": land.ref}])
                if include:
                    targets.append({"group": "clause_1", "ref": instant.ref})
                result = game.act("pilot:A", {"action_id": "cast:" + spell.ref, "targets": targets, "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                game = self.replay(game, load=True)
                self.resolve(game)
                self.assertEqual("exile", game.state.cards[body.object_id].zone)
                self.assertEqual("exile" if include else "graveyard", game.state.cards[instant.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
                declined = game.act("pilot:A", {"action_id": "choose", "cards": []})
                self.assertTrue(declined.ok, declined.summary)
                self.assertIsNone(self.resolve(game))
                self.replay(game, load=True)
