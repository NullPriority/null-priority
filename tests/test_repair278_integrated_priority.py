import unittest
from unittest.mock import patch

from tests import test_repair276_priority as priority
from quorune.rules import land_play_permissions as lands


class SharedTurns(unittest.TestCase):
    def test_dispatch(self):
        from tests import test_draw_step_rules as draws
        case = draws.DrawStepRuleTests()
        case.setUpClass()
        self.addCleanup(case.tearDownClass)
        for giant, inserted, version, expected in (
            (True, False, 1, "main"), (False, False, 1, "draw"),
            (True, True, 1, "draw"), (True, False, None, "draw"),
        ):
            with self.subTest(giant=giant, inserted=inserted, version=version):
                session = case.make_session(10381)
                case.prepare_draw_step(session, turn_sequence=1)
                engine = session.engine
                state = engine.state
                state.config.opening_draw_step_version = version
                if giant:
                    state.config.format_name = "two_headed_giant"
                    state.config.giant_teams = dict(zip("ABCD", "xxyy"))
                if inserted:
                    state.annotations.append(dict(kind="turn.insert_steps", turn=1,
                                                  anchor="upkeep", entered=True, pending=[]))
                before = len(state.events)
                with patch.object(engine, "_enter_step") as callback:
                    engine.turn_steps.enter_step()
                callback.assert_called_once()
                self.assertEqual(expected, callback.call_args.kwargs["step"])
                self.assertEqual(expected, state.step)
                starts = [e for e in state.events[before:] if e.code == "step.begin"]
                self.assertEqual(1, len(starts))

    def test_land(self):
        case = priority.TeamPriorityTests()
        case.setUp()
        state = case.state
        state.turn_sequence = 2
        def catalog(seat):
            return {"timing": lands.land_play_timing_window(state, seat),
                    "quota": lands.current_land_play_options(case.host, seat)}
        case.host._priority_action_hints = catalog
        with patch.object(lands, "land_play_permission_options",
                          side_effect=lambda host, seat: () if seat == "A" else (seat,)):
            decision = case.owner.issue_priority("A")
            self.assertEqual((), decision.payload_by_actor["A"]["legal"]["quota"])
            self.assertEqual({"timing": "ordinary", "quota": ("B",)},
                             decision.payload_by_actor["B"]["legal"])
            self.assertEqual({"timing": None, "quota": ()}, catalog("C"))
            self.assertEqual("A", state.priority_player)
            self.assertEqual("A", state.active_player)
