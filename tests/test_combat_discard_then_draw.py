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
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database


class CombatDiscardThenDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "combat-discard-then-draw.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/combat-discard-then-draw-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Combat discard then draw", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_order_is_specific_to_the_combat_player_recipient(self):
        record = self.db.lookup("Dimir Cutpurse", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        discard, draw = node.effects
        self.assertEqual(["$context.target"], discard["players"])
        self.assertEqual("discard", discard["then"])
        self.assertEqual({"op": "draw", "player": "$controller", "count": 1, "private": True}, draw)
        group = replace(record, oracle_text=record.oracle_text.replace("that player", "each opponent"))
        group_ir = compile_oracle_card(group, **options)
        self.assertEqual("exact", group_ir.status, group_ir.material_residuals)
        group_discard, group_draw = group_ir.faces[0].nodes[0].effects
        self.assertEqual("opponents", group_discard["players"])
        self.assertEqual(draw, group_draw)
        self.assertNotIn("trigger.result.fixed_context_player_discard", group_ir.faces[0].nodes[0].capability_dependencies)
        for before, after in (("combat damage", "damage"), ("that player", "each other opponent"),
                              ("a card and", "two cards and"), ("you draw a card", "that player draws a card")):
            with self.subTest(after=after):
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_private_discard_must_finish_before_the_controller_draws(self):
        from quorune.rules.discard_result_shapes import event_player_discard_result_runtime_dependencies

        game = self.session(1800609)
        source = self.add(game.engine, "Dimir Cutpurse")
        source.acquired_control_turn_count = -1
        victim = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand")
        self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.assert_closed(game, source)
        program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        with self.assertRaises(ValueError):
            event_player_discard_result_runtime_dependencies(replace(program, effects=tuple(reversed(program.effects))))
        self.prepare(game)
        self.checkpoint(game)
        before = {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABCD"}
        self.attack(game, [(source, "B")])
        self.until(game, lambda current: self.trigger_count(current, source) == 1)
        decision = self.resolve(game)
        self.assertEqual(["B"], decision.actors)
        self.assertEqual(before["A"], len(game.state.players["A"].zones["hand"]))
        self.assertIsNone(game.packet("pilot:C", full=True)["decision"])
        game = self.replay(game, load=True)
        command = {"action_id": "choose", "cards": [victim.ref]}
        snapshot = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(snapshot, authoritative_state_hash(game.state))
        accepted = game.act("pilot:B", command)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        self.assertEqual({**before, "A": before["A"] + 1, "B": before["B"] - 1},
                         {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABCD"})
        self.replay(game, load=True)
