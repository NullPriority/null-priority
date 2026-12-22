import unittest

import test_fixed_zone_cast_lifecycles as fixture
from quorune.cast_lifecycles import compile_fixed_cast_lifecycle
from quorune.model import GameState
from quorune.state_based_execution import _commit_terminal, StateBasedExecutionError
from quorune.zone_object_state import mark_fixed_zone_cast_designation



class TerminalTests(unittest.TestCase):
    setUpClass = classmethod(fixture.FixedZoneCastLifecycleRuntimeTests.setUpClass.__func__)
    tearDownClass = classmethod(fixture.FixedZoneCastLifecycleRuntimeTests.tearDownClass.__func__)
    session = fixture.FixedZoneCastLifecycleRuntimeTests.session
    add_card = fixture.FixedZoneCastLifecycleRuntimeTests.add_card

    def test_draw_reveal_order_and_replay(self):
        session = self.session(27304, players=3)
        host = session.engine
        line = "Foretell {1}{U}"
        spec = compile_fixed_cast_lifecycle(material_line=line, oracle_line=line, line_index=0)
        for owner, ref in (("B", "F1"), ("A", "F3"), ("A", "F2"), ("C", "F4")):
            card = self.add_card(session, name="Island", ref=ref, seat=owner,
                                 zone="exile", register=False)
            host.state.timestamp_sequence = card.zone_timestamp
            if owner != "C":
                mark_fixed_zone_cast_designation(
                    card, spec=spec, turn_sequence=host.state.turn_sequence, viewers=host.seats,
                )
        start = len(host.state.events)
        with self.assertRaises(StateBasedExecutionError):
            _commit_terminal(host, ("absent",), reason="invalid")
        self.assertFalse(host.state.game_over)
        self.assertEqual(start, len(host.state.events))
        _commit_terminal(host, (), reason="draw")
        _commit_terminal(host, ("B",), reason="duplicate")
        for state in (host.state, GameState.from_dict(host.state.to_dict())):
            events = list(state.events)[start:]
            self.assertEqual(["card.reveal", "card.reveal", "game.draw"],
                             [event.code for event in events])
            self.assertEqual(
                [("A", ["F3", "F2"]), ("B", ["F1"])],
                [(event.actor, [card["ref"] for card in event.details["cards"]])
                 for event in events[:2]],
            )
