import unittest
from dataclasses import replace
from unittest.mock import patch

from quorune.draft import Build, Instruction
from quorune.rules.variant_setup import DraftProgram, prepare_draft
from quorune.session import CommanderSession
from quorune.schemes import SchemeEngine
from quorune.variant_setup import Profile
from tests import test_repair278_host as opening
from tests.test_impl255_02 import DraftCatalog, REVEAL, SEATS, manifest, run_draft
from tests.test_schemes import table


class SessionRepair(unittest.TestCase):
    def test_repair281_session_SessionRepair_registration(self):
        fixture = opening.Host()
        fixture.setUp()
        host = fixture.open_game(Profile.ARCHENEMY, fixture.plain)
        state, plan = host.state, host.schemes.plan
        self.assertEqual(plan.teams, (("B",), ("A", "C")))
        self.assertEqual(plan.turn_order, ("B", "C", "A"))
        self.assertEqual([state.players[s].life for s in "ABC"], [20, 40, 20])
        for seat, value in (("A", 40), ("B", 20), ("C", 20.0)):
            with patch.object(state.players[seat], "life", value), self.assertRaises(ValueError):
                SchemeEngine(None, state, plan=plan, catalog=host._texts)
        with patch.object(state, "active_player", "C"), self.assertRaises(ValueError):
            SchemeEngine(None, state, plan=plan, catalog=host._texts)
        self.assertEqual(plan, fixture.open_game(Profile.ARCHENEMY, fixture.plain).schemes.plan)

    def test_repair281_session_SessionRepair_ring(self):
        host = table()
        plan = host.schemes.plan
        forged = replace(plan, command=(plan.command[0], *reversed(plan.command[1:])),
                         teams=(("A",), ("D", "C", "B")),
                         life_pools=(plan.life_pools[0], *reversed(plan.life_pools[1:])),
                         hand_sizes=(plan.hand_sizes[0], *reversed(plan.hand_sizes[1:])))
        with patch.object(host.state, "turn_order", list(forged.turn_order)), self.assertRaises(ValueError):
            SchemeEngine(None, host.state, plan=forged, catalog=host._texts)
        config = replace(host.state.config, multiplayer=object())
        with patch.object(host.state, "config", config), self.assertRaises(ValueError):
            SchemeEngine(None, host.state, plan=plan, catalog=host._texts)

    def test_repair281_session_SessionRepair_notes(self):
        db = DraftCatalog()
        programs = (DraftProgram("note", REVEAL, Instruction.REVEAL_PICK_NUMBER),)
        rows = manifest("note")
        draft = run_draft(prepare_draft(db, Profile.CONSPIRACY_DRAFT, SEATS, rows,
                                        seed=2, programs=programs))
        builds = tuple(Build(s, (), ("land",) * 40) for s in SEATS)
        with patch.object(CommanderSession, "create_private_match") as opener:
            with self.assertRaises(ValueError):
                CommanderSession.create_private_conspiracy_draft(db, draft, builds)
            with self.assertRaises(ValueError):
                CommanderSession.create_private_conspiracy_draft(db, draft, builds, sealed_rounds=rows)
            opener.assert_not_called()
            session = CommanderSession.create_private_conspiracy_draft(
                db, draft, builds, sealed_rounds=rows, programs=programs)
            self.assertTrue(session.draft_notes)
            self.assertEqual(session.draft_notes, draft.notes)
            self.assertNotIn("note_sources", opener.call_args.kwargs)
