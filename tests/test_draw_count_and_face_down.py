"""History-based mana and live face-down target qualification."""

import unittest

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.compiler.direct_target import direct_permanent_target_spec
from quorune.record import authoritative_state_hash


class DrawCountAndFaceDownTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "draw-count-and-face-down-cards.json"

    def test_drawn_cards_fund_exact_colorless_output_after_load(self):
        game = self.session(605901)
        source = self.add(game.engine, "Kydele, Chosen of Kruphix")
        source.acquired_control_turn_count = -1
        spell = self.add(game.engine, "Divination", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 2, "U": 1})
        self.checkpoint(game)
        ability, = [a for a in game.engine._activated_abilities(source) if a.mana_ability]
        action = f"activate:{source.ref}:{ability.ability_id}"
        self.play(game, "cast:" + spell.ref, pay="manual", payment={"C": 2, "U": 1})
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        self.priority(game, "A")
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": action, "mana_output": {"G": 2}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.play(game, action)
        self.assertEqual(2, game.state.players["A"].mana_pool["C"])
        self.replay(game, load=True)

    def test_sacrificing_source_requires_a_face_down_creature_and_replays(self):
        game = self.session(605902)
        source = self.add(game.engine, "Nosy Goblin")
        source.acquired_control_turn_count = -1
        target = self.add(game.engine, "Lumithread Field", zone="hand")
        ordinary = self.add(game.engine, "Grizzly Bears", seat="C")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 3})
        self.checkpoint(game)
        self.play(game, "cast-morph:" + target.ref)
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        self.assertTrue(game.state.cards[target.object_id].face_down)
        self.assertNotIn("Lumithread Field", str(game.packet("pilot:B", full=True)))
        ability, = game.engine._activated_abilities(game.state.cards[source.object_id])
        action = f"activate:{source.ref}:{ability.ability_id}"
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": action, "targets": [ordinary.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.play(game, action, targets=[target.ref])
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.replay(game, load=True)

    def test_face_down_qualification_stays_creature_only(self):
        self.assertIsNone(direct_permanent_target_spec("target face-down artifact"))
        self.assertIsNone(direct_permanent_target_spec("target creature turned face down this turn"))
