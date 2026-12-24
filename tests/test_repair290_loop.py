from types import SimpleNamespace
from unittest import TestCase

from common import load_assets
from quorune.commander import initial_commander_state
from quorune.engine import CommanderEngine
from quorune.game_frame import GameFrame, Position, RestartInstruction
from quorune.model import GameConfig, StackItem
from quorune.record import authoritative_state_hash
from quorune.session import CommanderSession
from quorune.variant_setup import Profile, Seat, VariantSetup


class ReplacementTests(TestCase):
    def setUp(self):
        db, one, two = load_assets()
        self.addCleanup(db.close)
        decks = dict(A=one, B=two, C=one, D=two)
        state = initial_commander_state(
            db, decks, config=GameConfig(seed=16, auto_pass_empty_priority=False))
        basic = db.lookup("Forest")
        for seat, player in state.players.items():
            library = player.zones["library"]
            size = 6 if seat == "A" else 7
            for uid in library[size:]:
                del state.cards[uid]
            del library[size:]
            for uid in library:
                card = state.cards[uid]
                card.printed_name, card.oracle_id, card.printing = basic.name, basic.oracle_id, None
                from quorune.designated_construction import IdentitySnapshot
                card.initial_identity = IdentitySnapshot.capture(basic)
        state.stack.append(StackItem("saved", "S1", "ability", "B", "Resolving",
                                     context={"currently_resolving": True}))
        self.setup_plan = VariantSetup.resolve(Profile.COMMANDER, tuple(Seat(s) for s in decks), 16)
        self.session = CommanderSession(db, CommanderEngine(db, state), SimpleNamespace())

    def keep(self, host, again=False):
        for seat in list(host.state.turn_order) + (["A"] if again else []):
            principal = host.permissions.pilot_principal(seat)
            cap = host.permissions.capability_for(principal)
            host.submit(principal=principal, token=cap.token,
                        action="mulligan" if again and seat == "A" else "keep")
            if seat == "A":
                again = False

    def test_repair290_loop_ReplacementTests_upkeep(self):
        frame = GameFrame.begin(Position(self.session.state, self.setup_plan),
                                stack_id="saved", revision=0, seed=25, restart=True)
        def tail(host, item, reserved):
            self.assertFalse(host.state.started)
            self.assertTrue(host.state.players["A"].in_game)
            host.state.players["A"].attempted_empty_draw = False
        host = frame.deal(self.session.card_db, tail=tail)
        self.keep(host, True)
        self.assertEqual(host.state.step, "upkeep")
        self.assertFalse(host.state.players["A"].in_game)
        self.assertTrue(host.state.players["B"].in_game)

    def test_child_replacement(self):
        parent = self.session.state
        original = authoritative_state_hash(parent)
        for stale in (True, False):
            calls = []
            def tail(host, item, reserved):
                self.assertEqual(item.controller, "D")
                self.assertIsNone(host.state.priority_player)
                for seat in "ACD":
                    host.state.players[seat].life = 0

            def drive(host):
                self.assertEqual(authoritative_state_hash(parent), original)
                state = host.state
                calls.append(state.game_id)
                if len(calls) == 1:
                    # Stage a resolving instruction at a private engine boundary.
                    state.pending_decision = None
                    state.capabilities.clear()
                    state.stack.append(StackItem("replace", "S2", "ability", "D", "Resolving",
                                                 context={"currently_resolving": True}))
                    return RestartInstruction("replace", state.revision + int(stale), 91, tail=tail)
                self.assertEqual(state.turn_order, ["D", "A", "B", "C"])
                self.assertNotEqual(calls[0], calls[1])
                self.keep(host)
                self.assertTrue(state.game_over)

            def finish(state, item, winner):
                self.assertEqual((item.stack_id, winner), ("saved", "B"))
                state.stack.pop()

            def run():
                self.session._resolve_subgame(self.setup_plan, stack_id="saved", seed=25,
                                              drive=drive, finish=finish, release=lambda _: None)
            if stale:
                with self.assertRaisesRegex(ValueError, "Stale frame revision"):
                    run()
                self.assertEqual(authoritative_state_hash(self.session.state), original)
                self.assertFalse(self.session._subgame_active)
            else:
                run()
                self.assertEqual(len(calls), 2)
                self.assertFalse(self.session.state.stack)
                self.assertTrue(all(p.in_game for p in self.session.state.players.values()))
