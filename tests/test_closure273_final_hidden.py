"""Private sealed draft entry point through the authoritative host."""
import unittest

from quorune.command_sources import Ability
from quorune.draft import DraftPreparation
from quorune.model import GameConfig, GameState, PlayerState
from tests.test_conspiracies import _prepare, SEATS


class SealedTableTests(unittest.TestCase):
    def setUp(self):
        placement, self.note = _prepare()
        self.plan = DraftPreparation(placement, tuple(("Island",) * 40 for _ in SEATS), ())
        self.table = self.plan.seal((self.note,))
        self.state = GameState(
            "draft", GameConfig(format_name="conspiracy_draft"),
            {s: PlayerState(s, s) for s in SEATS}, {}, {}, {},
            list(placement.setup.turn_order), None, None, started=True,
        )

    def opening(self, libraries, sources):
        self.assertEqual(libraries, self.plan.libraries)
        self.assertEqual([(s.controller, s.slot) for s in sources], [("B", 0), ("B", 2)])
        return self.state

    def test_sealed_retry(self):
        before = self.table.view()
        self.assertNotIn("Unexpected Potential", str(before))
        with self.assertRaises(ValueError):
            self.table.start((self.note,), shuffle_and_open=self.fail)
        with self.assertRaises(ValueError):
            self.table.reveal("B", 1)
        with self.assertRaises(ValueError):
            self.table.start(shuffle_and_open=lambda *_: None)
        self.assertEqual(self.table.view(), before)
        self.assertFalse(self.table.started)
        self.table.start(shuffle_and_open=self.opening)
        self.assertTrue(self.table.started)
        with self.assertRaises(ValueError):
            self.table.start(shuffle_and_open=self.fail)

    def test_live_priority_and_replay(self):
        snapshots = []
        for table in (self.table, self.plan.seal((self.note,))):
            self.state.priority_player = "A"
            table.start(shuffle_and_open=self.opening)
            with self.assertRaises(TypeError):
                table.reveal("B", "B", 1)
            with self.assertRaises(ValueError):
                table.reveal("B", 1)
            self.assertNotIn("Unexpected Potential", str(table.view("A")))
            self.state.priority_player = "B"
            table.reveal("B", 1)
            self.assertIn("Unexpected Potential", str(table.view()))
            for ability in (Ability.STATIC, Ability.TRIGGERED):
                self.assertEqual([(s.controller, s.slot) for s in table.sources(ability)],
                                 [("B", 0), ("B", 1), ("B", 2)])
            snapshots.append(table.view())
        self.assertEqual(*snapshots)
