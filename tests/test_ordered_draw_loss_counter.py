"""CR 608.2b. An optional counter recipient does not own the player effects."""

from dataclasses import replace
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


class OrderedDrawLossCounterTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "optional-counter.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/independent-target-clause-cards.json",
            ROOT / "tests/fixtures/ordered-draw-loss-counter-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Optional counter", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_loss_shares_draw_target_and_foreign_loss_stays_residual(self):
        source = self.db.lookup("Cost of Brilliance")
        kwargs = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(source, **kwargs)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(source.oracle_text, " ".join(node.text for node in ir.faces[0].nodes))
        program, = generated_programs(self.db, source, **kwargs, trust_level="trusted")
        draw, loss, counters = program.effects
        self.assertEqual("$target_group.clause_0.0", draw["player"])
        self.assertEqual(draw["player"], loss["player"])
        self.assertEqual("$target_group.clause_1", counters["cards"])
        self.assertEqual([(1, 1), (0, 1)], [(g["min"], g["max"]) for g in program.target_schema["groups"]])
        changed = replace(source, oracle_text=source.oracle_text.replace("loses", "another player loses"))
        self.assertNotEqual("exact", compile_oracle_card(changed, **kwargs).status)

    def test_optional_creature_may_be_opposing_omitted_or_blinked(self):
        for mode in ("opposing", "omit", "blink"):
            with self.subTest(mode=mode):
                game = self.session(60823000 + len(mode))
                spell = self.add(game.engine, "Cost of Brilliance", zone="hand")
                body = self.add(game.engine, "Phyrexian Walker", seat="B")
                blink = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
                self.add(game.engine, "Plains", seat="B")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"B": 1, "C": 2})
                self.checkpoint(game)
                self.priority(game, "A")
                player = {"group": "clause_0", "ref": "C"}
                command = {"action_id": "cast:" + spell.ref, "pay": "auto"}
                before = authoritative_state_hash(game.state)
                result = game.act("pilot:A", {**command, "targets": [player, {"group": "clause_1", "ref": "B"}]})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                targets = [player] if mode == "omit" else [player, {"group": "clause_1", "ref": body.ref}]
                result = game.act("pilot:A", {**command, "targets": targets})
                self.assertTrue(result.ok, result.summary)
                if mode == "blink":
                    self.cast(game, "B", blink, [body.ref])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                hand = len(game.state.players["C"].zones["hand"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(hand + 2, len(game.state.players["C"].zones["hand"]))
                self.assertEqual(38, game.state.players["C"].life)
                self.assertEqual(40, game.state.players["A"].life)
                self.assertEqual(int(mode == "opposing"), game.state.cards[body.object_id].counters.get("+1/+1", 0))
                self.replay(game, load=True)
