"""Private CR 315.5 and 905.4-5 boundary tests. No variant admission."""
import unittest

from quorune.command_sources import Ability
from quorune.conspiracies import ConspiracyTable
from quorune.draft import DraftPreparation
from quorune.model import GameConfig, GameState, PlayerState
from tests.test_conspiracies import _prepare, SEATS


class DraftCommandTests(unittest.TestCase):
    def setUp(self):
        plan, self.note = _prepare()
        self.libraries = tuple(("Island",) * 40 for _ in SEATS)
        self.table = ConspiracyTable(DraftPreparation(plan, self.libraries, ()))
        self.state = GameState(
            "draft", GameConfig(format_name="conspiracy_draft"),
            {s: PlayerState(s, s) for s in SEATS}, {}, {}, {},
            list(plan.setup.turn_order), None, None, started=True,
        )
        self.calls = []

    def opening(self, libraries, sources):
        self.assertEqual(libraries, self.libraries)
        self.calls.append(tuple((s.controller, s.slot) for s in sources))
        with self.assertRaises(ValueError):
            self.table.start((self.note,), shuffle_and_open=self.opening)
        return self.state

    def start(self):
        self.table.start((self.note,), shuffle_and_open=self.opening)

    def test_seal_before_open_and_no_reentry(self):
        with self.assertRaises(ValueError):
            self.table.start((), shuffle_and_open=self.opening)
        self.assertFalse(self.calls)
        self.state.config = GameConfig()
        with self.assertRaises(ValueError):
            self.start()
        with self.assertRaises(ValueError):
            self.table.view()
        self.state.config = GameConfig(format_name="conspiracy_draft")
        self.start()
        with self.assertRaises(ValueError):
            self.start()
        self.assertEqual(self.calls, [(("B", 0), ("B", 2))] * 2)

    def test_priority_and_live_sources(self):
        self.start()
        before = [self.table.view(s) for s in (*SEATS, None)]
        for actor, priority in (("A", "A"), ("B", "A"), ("B", None)):
            self.state.priority_player = priority
            with self.assertRaises(ValueError):
                self.table.reveal(actor, 1)
            self.assertEqual(before, [self.table.view(s) for s in (*SEATS, None)])
        for ability in (Ability.STATIC, Ability.TRIGGERED):
            self.assertEqual([s.slot for s in self.table.sources(ability)], [0, 2])
        self.assertNotIn("Unexpected Potential", str(before[-1]))
        self.state.priority_player = "B"
        self.table.reveal("B", 1)
        self.assertEqual(self.calls, [(("B", 0), ("B", 2))])
        for ability in (Ability.STATIC, Ability.TRIGGERED):
            sources = self.table.sources(ability)
            self.assertEqual([s.slot for s in sources], [0, 1, 2])
            self.assertEqual((sources[1].owner, sources[1].controller), ("B", "B"))
            self.assertEqual(sources[1].card.uid, self.note.uid)
        self.assertFalse(self.table.sources(Ability.ACTIVATED))
        with self.assertRaises(ValueError):
            self.table.reveal("B", 1)
        self.assertEqual(len(self.table.view()["agenda_history"]), 1)
        self.state.players["B"].in_game = False
        self.assertFalse(self.table.sources(Ability.STATIC))

    def test_end_discloses_without_activation(self):
        self.start()
        self.state.game_over = True
        self.assertIn("Unexpected Potential", str(self.table.view()))
        self.assertFalse(self.table.sources(Ability.TRIGGERED))
        self.assertTrue(self.table.view()["ended"])
