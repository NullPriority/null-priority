import json
import unittest

from tests import test_morph_rules as morph
from quorune.state_based_execution import (
    OutcomeRoster, commit_game_draw, commit_effect_outcomes, StateBasedExecutionError,
)


class TerminalTests(unittest.TestCase):
    fixture = morph.FixedManaMorphRuntimeTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    session = fixture.session
    add_card = fixture.add_card

    def staged(self, *, resolve=False):
        session = self.session(7089278)
        engine = session.engine
        card = self.add_card(session, name="Lumithread Field", ref="TERMINAL")
        self.add_card(session, name="Zoetic Cavern", ref="PRIVATE278", seat="C")
        engine.state.players["B"].mana_pool["C"] = 3
        self.fixture.prepare_priority(session)
        action = next(a for a in engine._priority_action_hints("B")["actions"]
                      if a["id"] == f"cast-morph:{card.ref}")
        engine.permissions.invalidate_current()
        engine._cast("B", action)
        if resolve:
            engine.state.priority_player = None
            engine._prepare_stack_resolution()
        self.assertTrue(card.face_down)
        self.assertEqual("battlefield" if resolve else "stack", card.zone)
        self.assertNotIn(card.printed_name, json.dumps(session.packet("pilot:D", full=True)))
        return session, card

    def reasons(self, session, card):
        return [event.details["reason"] for event in session.state.events
                if event.code == "card.reveal" and event.details.get("object") == card.ref]

    def test_owner_departure(self):
        session, card = self.staged(resolve=True)
        engine = session.engine
        engine._eliminate_players(["A"], reason="concession")
        self.assertEqual([], self.reasons(session, card))
        engine._eliminate_players(["B"], reason="concession")
        self.assertEqual(["face_down_owner_left"], self.reasons(session, card))
        self.assertFalse(session.state.game_over)
        packet = json.dumps(session.packet("pilot:D", full=True))
        self.assertIn(card.printed_name, packet)
        self.assertNotIn("PRIVATE278", packet)

    def test_terminal_stack(self):
        session, card = self.staged()
        engine = session.engine
        roster = OutcomeRoster.current(engine)
        commit_game_draw(engine, reason="terminal")
        commit_game_draw(engine, reason="repeat")
        self.assertEqual(["face_down_game_end"], self.reasons(session, card))
        self.assertIsNone(session.state.priority_player)
        with self.assertRaises(StateBasedExecutionError):
            commit_effect_outcomes(engine, roster, wins=("A",), reason="late")
        for seat in "AD":
            packet = json.dumps(session.packet(f"pilot:{seat}", full=True))
            self.assertIn(card.printed_name, packet)
            self.assertNotIn("PRIVATE278", packet)

    def test_legacy_terminal(self):
        session, card = self.staged()
        session.state.face_down_departure_reveal_version = None
        commit_game_draw(session.engine, reason="legacy")
        self.assertEqual([], self.reasons(session, card))

    def test_loss_collision(self):
        session, _ = self.staged()
        engine = session.engine
        result = commit_effect_outcomes(engine, OutcomeRoster.current(engine),
                                        losses=("B",), wins=("B",), reason="collision")
        self.assertEqual((("B",), ()), (result.losses, result.winners))
        self.assertNotIn("B", engine.active_seats)
        self.assertFalse(engine.state.game_over)

    def test_draw_scope_union(self):
        for order in (("A", "C"), ("C", "A")):
            session, _ = self.staged()
            engine = session.engine
            seats = tuple(engine.state.turn_order)
            scopes = tuple((seat, frozenset({"B"}) if seat in order else frozenset()) for seat in seats)
            roster = OutcomeRoster(seats, tuple(engine.active_seats), ranges=scopes)
            result = commit_effect_outcomes(engine, roster, draw_controllers=order, reason="draw")
            self.assertEqual(tuple(s for s in seats if s != "D"), result.draws)
            self.assertEqual("D", engine.state.winner)

    def test_global_draw(self):
        session, card = self.staged()
        engine = session.engine
        result = commit_effect_outcomes(engine, OutcomeRoster.current(engine),
                                        draw_controllers=("A",), reason="draw")
        self.assertTrue(result.game_draw)
        self.assertTrue(engine.state.draw)
        self.assertIsNone(engine.state.winner)
        self.assertEqual(["face_down_owner_left"], self.reasons(session, card))

    def test_dual_destruction(self):
        session, card = self.staged(resolve=True)
        card.regeneration_shields = 2
        card.marked_damage = 2
        card.deathtouch_damage = True
        session.engine._stabilize()
        self.assertEqual("battlefield", card.zone)
        self.assertEqual(1, card.regeneration_shields)
        self.assertEqual(0, card.marked_damage)
        self.assertFalse(card.deathtouch_damage)
        session.engine._stabilize()
        self.assertEqual(1, card.regeneration_shields)
