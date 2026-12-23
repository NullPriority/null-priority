"""CR 701.13, 701.18 and 701.26 using the existing four-seat land fixture."""
import scenario_protocol_fixture as scenario
import unittest

import test_land_play_triggers as lands
from quorune.record import authoritative_state_hash
from quorune.tap_state import set_permanent_tapped


class ActionBoundaryTests(lands.InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(lands.LandPlayTriggerNativeTests.setUpClass.__func__)

    def test_land_and_spell_cannot_trade_actions_or_bypass_stack_and_quota(self):
        game = self.session(2681201)
        first, second = [
            self.add(game.engine, "Mountain", zone="hand", ref=f"boundary-land-{i}")
            for i in range(2)
        ]
        spell = self.add(game.engine, "Ornithopter", zone="hand", ref="boundary-spell")
        scenario.prepare_checkpoint(self, game, actor="A", active="A")

        def offers():
            self.priority(game, "A")
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            return {row["id"] for row in actions}

        def reject(action):
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", {"action_id": action}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))

        initial = offers()
        play, extra = ("play-land:" + card.ref for card in (first, second))
        self.assertTrue({play, extra, "cast:" + spell.ref} <= initial)
        for wrong in ("cast:" + first.ref, "play-land:" + spell.ref):
            self.assertNotIn(wrong, initial)
            reject(wrong)
        self.cast(game, "A", spell)
        self.assertEqual("stack", game.state.cards[spell.object_id].zone)
        self.assertNotIn(play, offers())
        reject(play)
        self.assertIsNone(self.resolve(game))
        self.assertIn(play, offers())
        result = game.act("pilot:A", {"action_id": play})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(game.state.stack)
        self.assertEqual("battlefield", game.state.cards[first.object_id].zone)
        self.assertNotIn(extra, offers())
        reject(extra)
        self.assertEqual("hand", game.state.cards[second.object_id].zone)
        self.replay(game, load=True)

    def test_repeated_orientation_instructions_and_exiled_subject(self):
        game = self.session(2681202)
        land = self.add(game.engine, "Mountain", seat="B", ref="boundary-target")
        self.prepare(game, actor="A", active="A")
        identity = land.logical_object_id
        self.assertFalse(land.tapped)
        start = len(game.state.events)

        def apply(value):
            set_permanent_tapped(game.engine, land.ref, actor="A", tapped=value,
                                 reason="orientation boundary", logical_object_id=identity)

        for value in (False, True, True, False, False):
            apply(value)
            self.assertIs(value, land.tapped)
        game.engine.move_card(land.object_id, "exile", reason="leave battlefield")
        self.assertNotEqual(identity, land.logical_object_id)
        apply(True)
        self.assertFalse(land.tapped)
        self.assertEqual("exile", land.zone)
        self.assertNotIn(land.object_id, game.state.players["B"].zones["battlefield"])
        self.assertIn(land.object_id, game.state.players["B"].zones["exile"])
        self.assertEqual(["permanent.tap", "permanent.untap"], [
            event.code for event in game.state.events[start:]
            if event.code in {"permanent.tap", "permanent.untap"}
        ])
