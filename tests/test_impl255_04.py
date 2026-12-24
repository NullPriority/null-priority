import unittest

from common import load_assets
from quorune.commander import initial_commander_state
from quorune.game_frame import GameFrame, Position
from quorune.model import GameConfig, StackItem
from quorune.state_based_actions import player_loss_seats
from quorune.variant_setup import Profile, Seat, VariantSetup
from native_database_fixture import native_database_teardown


class OpeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_six_and_seven_through_real_opening_draw_and_mulligan(self):
        decks = {s: self.mishra if s in "AC" else self.zimone for s in "ABCD"}
        state = initial_commander_state(
            self.db, decks, config=GameConfig(seed=16, auto_pass_empty_priority=False),
        )
        basic = self.db.lookup("Forest")
        for seat, count in (("A", 6), ("B", 7), ("C", 10), ("D", 10)):
            library = state.players[seat].zones["library"]
            for uid in library[count:]:
                del state.cards[uid]
            del library[count:]
            for uid in library:
                card = state.cards[uid]
                card.printed_name, card.oracle_id, card.printing = basic.name, basic.oracle_id, None
                from quorune.designated_construction import IdentitySnapshot
                card.initial_identity = IdentitySnapshot.capture(basic)
        state.stack.append(StackItem(
            "start", "S1", "ability", "B", "Resolving",
            context={"currently_resolving": True},
        ))
        setup = VariantSetup.resolve(Profile.COMMANDER, tuple(Seat(s) for s in decks), 16)
        for restart in (False, True):
            with self.subTest(restart=restart):
                frame = GameFrame.begin(
                    Position(state, setup), stack_id="start", seed=25, revision=0, restart=restart,
                )
                engine = frame.deal(self.db)
                child = engine.state
                self.assertEqual(len(child.players["A"].zones["hand"]), 6)
                self.assertEqual(len(child.players["B"].zones["hand"]), 7)
                self.assertTrue(child.players["A"].attempted_empty_draw)
                self.assertFalse(child.players["B"].attempted_empty_draw)
                for _ in child.turn_order:
                    seat = child.pending_decision.actors[0]
                    capability = engine.permissions.capability_for(f"pilot:{seat}")
                    engine.submit(
                        principal=f"pilot:{seat}", token=capability.token,
                        action="mulligan" if seat == "A" else "keep",
                    )
                self.assertEqual(child.players["A"].mulligans_taken, 1)
                self.assertTrue(child.players["A"].in_game)
                self.assertEqual(player_loss_seats(child, child.active_seats()), ("A",))
                cap = engine.permissions.capability_for("pilot:A")
                engine.submit(principal="pilot:A", token=cap.token, action="keep")
                self.assertTrue(child.started)
                self.assertFalse(child.players["A"].in_game)
                self.assertTrue(child.players["B"].in_game)
                self.assertFalse(state.players["A"].attempted_empty_draw)
                self.assertTrue(state.players["A"].in_game)
                self.assertEqual(len(state.players["A"].zones["library"]), 6)
