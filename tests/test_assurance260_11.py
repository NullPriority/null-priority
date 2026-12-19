"""CR 106.4b, 117.3d and 500.11 at live turn boundaries."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT, load_assets, make_rules_fixture_session
from inherited_composition_fixture import InheritedNativeFixture
import test_qualified_public_history as history
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from quorune.turn_step_owner import TURN_STEPS
from scripts.build_test_database import build_fixture_database


class LivePassTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.addClassCleanup(cls.db.close)

    def test_public_pool_is_visible_before_handoff(self):
        for automatic in (False, True):
            with self.subTest(automatic=automatic):
                session = make_rules_fixture_session(
                    self.db, self.mishra, self.zimone, players=3, seed=10604,
                )
                engine = session.engine
                state = engine.state
                state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
                engine._enter_step()
                state.players["B"].in_game = False
                state.players["C"].mana_pool.update(R=9)
                state.players["A"].mana_pool.update(C=6, B=3, W=1, G=5, R=4, U=2)
                start = state.event_sequence
                at_publication = []
                log = engine._log

                def observe(actor, code, summary, *args, **kwargs):
                    result = log(actor, code, summary, *args, **kwargs)
                    if code == "priority.pass":
                        at_publication.append((state.priority_player, actor, summary))
                    return result

                expected = "A passed priority. Unspent mana: 1 W, 2 U, 3 B, 4 R, 5 G, 6 C."
                with patch.object(engine, "_log", side_effect=observe):
                    engine._pass_priority("A", automatic=automatic)
                self.assertEqual([("A", "A", expected)], at_publication)
                self.assertEqual("C", state.priority_player)
                self.assertEqual(["A"], state.priority_passes)
                self.assertEqual([1, 2, 3, 4, 5, 6],
                                 [state.players["A"].mana_pool[k] for k in "WUBRGC"])
                # A second seat's residual mana cannot change A's snapshot.
                engine._pass_priority("C", automatic=automatic)
                for viewer in ("spectator", "pilot:A", "pilot:C"):
                    rows = [row for row in session.projector._events(viewer, start)
                            if row["c"] == "priority.pass"]
                    self.assertEqual(
                        [("A", expected, True), ("C", "C passed priority. Unspent mana: 9 R.", True)],
                        [(row["a"], row["s"], row.get("pub")) for row in rows],
                    )
                    for row in rows:
                        self.assertTrue({"d", "cards", "detail"}.isdisjoint(row))


class DrawBoundaryTests(InheritedNativeFixture, unittest.TestCase):
    until = history.QualifiedPublicHistoryNativeTests.until

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "draw-boundary.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures" / name for name in (
                "bound-effect-program-cards.json", "scheduled-turn-skip-cards.json",
                "additional-draw-step-cards.json",
            )
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Draw boundary", [DeckEntry("Generic Bound Commander", 1, "commander"),
                              DeckEntry("Generic Bound Plains", 32)], ["Generic Bound Commander"],
        )

    def test_fatigue_suppresses_mine_only_for_the_skipped_draw(self):
        game = self.session(50011062)
        mine = self.add(game.engine, "Howling Mine")
        fatigue = self.add(game.engine, "Fatigue", zone="hand")
        for card in (mine, fatigue):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 1, "U": 1})
        self.checkpoint(game)
        self.cast(game, "A", fatigue, ["B"])
        self.assertIsNone(self.resolve(game))
        start = game.state.event_sequence
        hands = {seat: len(game.state.players[seat].zones["hand"]) for seat in "BC"}

        # Stop on a spurious trigger even if its resolution would otherwise
        # hide the bug by removing the stack item before the next main phase.
        self.until(game, lambda g: self.trigger_count(g, mine) or (
            g.state.active_player == "B" and g.state.phase == "precombat_main"))
        self.assertEqual(0, self.trigger_count(game, mine))
        self.assertFalse(game.state.scheduled_turn_skips)
        self.assertEqual(hands["B"], len(game.state.players["B"].zones["hand"]))
        self.assertFalse(any(
            e.event_id > start and e.active_player == "B" and e.code == "step.begin"
            and e.step == "draw" for e in game.state.events
        ))
        self.until(game, lambda g: g.state.active_player == "C" and g.state.step == "draw")
        self.assertEqual(1, self.trigger_count(game, mine))
        self.assertEqual(hands["C"] + 1, len(game.state.players["C"].zones["hand"]))
        self.until(game, lambda g: g.state.active_player == "C" and g.state.phase == "precombat_main")
        self.assertEqual(hands["C"] + 2, len(game.state.players["C"].zones["hand"]))
        self.replay(game, load=True)
