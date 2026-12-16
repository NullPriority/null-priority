import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.committed_zombie import CAPABILITY
from quorune.rules.destruction_result_model import DestructionFollowup
from scripts.build_test_database import build_fixture_database

SPELL = "Necromantic Selection"
OID = "b48a149c-aead-43b2-a99e-c964d6d28aa0"


class CommittedZombieTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        db = Path(cls.temporary.name) / "selection.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "precons-finish-cards.json", "source-attack-alone-cards.json", "bound-effect-program-cards.json",
        )], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(SPELL, [DeckEntry(commander, 1, "commander"),
                                         DeckEntry("Generic Bound Plains", 30)], [commander])

    def test_committed_zombie_withdrawal_and_mutation(self):
        import _quorune_rules_native as native

        ir = self.assert_requires_capability(OID, CAPABILITY)
        effect, = ir.faces[0].nodes[0].effects
        self.assertTrue(DestructionFollowup.from_destruction_effect(effect).uses_zombie_return)
        with self.assertRaises(ValueError):
            DestructionFollowup.from_destruction_effect({**effect, "regeneration_prohibited": True})
        card = self.db.by_oracle_id(OID)
        compiler = native.DestructionCompiler
        self.assertFalse(compiler.committed_zombie_text(card.oracle_text.replace("battlefield", "hand"), SPELL))
        self.assertFalse(compiler.committed_zombie_text(card.oracle_text, "Other spell"))

        class Withdraw:
            def __getattr__(self, key):
                return getattr(compiler, key)

            def committed_zombie_text(self, text, source):
                return False

        with patch.object(native, "DestructionCompiler", Withdraw()):
            self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=self.registry,
                                                              capability_profile="commander_review").status)

    def test_committed_zombie_opponent_rollback_replay(self):
        game = self.session(761399)
        source = self.add(game.engine, SPELL, zone="hand", ref="selection")
        own = self.add(game.engine, "Grizzly Bears", ref="own")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="foreign")
        old = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="old")
        hidden = self.add(game.engine, "Grizzly Bears", seat="C", zone="hand", ref="private-bear")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 4, "B": 3})
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "semantic.choice")
        game = self.replay(game, load=True)
        packet = game.packet("pilot:A", full=True)
        self.assertNotIn(hidden.ref, str(packet))
        self.assertCountEqual([own.ref, foreign.ref], [r["id"] for r in packet["decision"]["ctx"]["options"]])
        before = authoritative_state_hash(game.state)
        for seat, ref in (("B", foreign.ref), ("A", old.ref)):
            self.assertFalse(game.act("pilot:" + seat, {"action_id": "choose", "choice": ref}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": "choose", "choice": foreign.ref})
        self.assertTrue(result.ok, result.summary)
        self.settle(game)
        card = game.state.cards[foreign.object_id]
        self.assertEqual(("B", "A", "battlefield"), (card.owner, card.controller, card.zone))
        data = game.engine._effective_card_data(card)
        self.assertTrue({"B", "G"}.issubset(data["colors"]))
        for subtype in ("bear", "zombie"):
            self.assertIn(subtype, data["type_line"].lower())
        self.assertEqual("graveyard", game.state.cards[own.object_id].zone)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

    def test_committed_zombie_empty_exile(self):
        game = self.session(761400)
        source = self.add(game.engine, SPELL, zone="hand", ref="empty-selection")
        self.prepare(game, mana={"C": 4, "B": 3})
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.settle(game)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)
