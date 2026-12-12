"""CR 608.2c. The affected player chooses only after the random discard commits."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class RandomThenChosenDiscardTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "discard.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/random-then-chosen-discard-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Sequential discard", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_mixed_discard_preserves_order_and_rejects_unrelated_siblings(self):
        card = self.db.lookup("Stupor")
        opts = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(card, **opts)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(["discard_random_cards", "choose_cards_apnap"], [e["op"] for e in node.effects])
        self.assertEqual("opponent", node.target_schema["player_relation"])
        changed = replace(card, oracle_text=card.oracle_text.replace("then discards", "then may discard"))
        self.assertNotEqual("exact", compile_oracle_card(changed, **opts).status)

    def test_choice_is_private_and_cannot_reuse_the_random_discard_after_reload(self):
        game = self.session(60833000)
        spell = self.add(game.engine, "Stupor", zone="hand")
        self.assert_closed(game, spell)
        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
        reversed_program = replace(program, effects=tuple(reversed(program.effects)))
        self.assertFalse(bind_semantic_program_runtime(
            reversed_program, capability_registry=self.registry, profile="commander_review",
        )["strict"])
        self.prepare(game, mana={"B": 1, "C": 2})
        self.checkpoint(game)
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:A", {"action_id": "cast:" + spell.ref, "targets": ["A"], "pay": "auto"})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        initial = set(game.state.players["B"].zones["hand"])
        self.cast(game, "A", spell, ["B"])
        self.assertEqual("choice.apnap", self.resolve(game).kind)
        hand = game.state.players["B"].zones["hand"]
        random_id, = initial - set(hand)
        self.assertIn(random_id, game.state.players["B"].zones["graveyard"])
        chosen = hand[0]
        game = self.replay(game, load=True)
        for viewer in "ACD":
            self.assertNotIn(game.state.cards[chosen].ref, json.dumps(game.packet("pilot:" + viewer, full=True)))
        before = authoritative_state_hash(game.state)
        for actor, uid in (("A", chosen), ("B", random_id)):
            result = game.act("pilot:" + actor, {"action_id": "choose", "cards": [game.state.cards[uid].ref]})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:B", {"action_id": "choose", "cards": [game.state.cards[chosen].ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({random_id, chosen}, initial - set(game.state.players["B"].zones["hand"]))
        self.replay(game, load=True)
