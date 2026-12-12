"""CR 115.3 and 608.2b/c. Two target occurrences precede an untargeted draw."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class OrderedPlayerDamageDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "ordered.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/independent-target-clause-cards.json",
            ROOT / "tests/fixtures/ordered-player-damage-draw-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Ordered results", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_exact_spans_and_roles_exclude_optional_and_foreign_source(self):
        source = self.db.lookup("Inspired Ultimatum")
        kwargs = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(source, **kwargs)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(
            ["Target player gains 5 life", "Inspired Ultimatum deals 5 damage to any target",
             "you draw five cards."],
            [source.oracle_text[node.span.start:node.span.end] for node in ir.faces[0].nodes],
        )
        program, = generated_programs(self.db, source, **kwargs, trust_level="trusted")
        gain, damage, draw = program.effects
        self.assertEqual("$target_group.clause_0.0", gain["player"])
        self.assertEqual("$target_group.clause_1.0", damage["target"])
        self.assertEqual("$controller", draw["player"])
        for old, new in (("you draw", "you may draw"), (source.name, "Someone Else"),
                         ("any target", "another target"), ("five cards.", "five cards unless you pay {2}.")):
            with self.subTest(new=new):
                changed = replace(source, oracle_text=source.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(changed, **kwargs).status)

    def test_cast_rejects_inverted_domains_and_replays_legal_and_blinked_targets(self):
        for mode in ("different", "same", "blink"):
            with self.subTest(mode=mode):
                game = self.session(60822000 + len(mode))
                spell = self.add(game.engine, "Inspired Ultimatum", zone="hand")
                body = self.add(game.engine, "Phyrexian Walker", seat="B")
                blink = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
                self.add(game.engine, "Plains", seat="B")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"W": 2, "U": 2, "R": 3})
                self.checkpoint(game)
                before = authoritative_state_hash(game.state)
                result = game.act("pilot:A", {"action_id": "cast:" + spell.ref,
                                             "targets": [body.ref, "A"], "pay": "auto"})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                second = {"different": "C", "same": "A", "blink": body.ref}[mode]
                self.cast(game, "A", spell, ["A", second])
                if mode == "blink":
                    self.cast(game, "B", blink, [body.ref])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                hand = set(game.state.players["A"].zones["hand"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(40 if mode == "same" else 45, game.state.players["A"].life)
                self.assertEqual(35 if mode == "different" else 40, game.state.players["C"].life)
                drawn = set(game.state.players["A"].zones["hand"]) - hand
                self.assertEqual(5, len(drawn))
                if mode == "blink":
                    self.assertEqual("battlefield", game.state.cards[body.object_id].zone)
                packet = json.dumps(game.packet("pilot:D", full=True))
                for card in drawn:
                    self.assertNotIn(game.state.cards[card].ref, packet)
                self.replay(game, load=True)
