import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from quorune.commander_cast_counts import command_zone_tax, physical_cast_count
from quorune.draft import Build, DraftSession, Instruction
from quorune.session import CommanderSession
from quorune.variant_setup import Profile
from tests import test_repair276_integrated_commander as physical
from tests.test_draft import Catalog, SEATS, boosters, finish, submit


class Integrated(unittest.TestCase):
    def pending(self):
        profile = Profile.CONSPIRACY_DRAFT
        return submit(submit(DraftSession.open(profile, SEATS, boosters(profile, 3), seed=7,
            instructions=(("1-0-0", Instruction.FACE_UP),
                          ("1-3-1", Instruction.REVEAL_PICK_NUMBER),
                          ("1-0-1", Instruction.REVEAL_PICK_NUMBER)))))

    def test_actions(self):
        draft = self.pending()
        order = ("1-0-0", "1-0-1", "1-3-1")
        votes = tuple((actor, order) for actor in "AB")
        effects = (("A", "1-0-0", True),)
        done = draft.settle(votes, face_up_outcomes=effects)
        self.assertEqual(done.note_sources, order[1:])
        self.assertEqual(done.view()["notes"][0].owner, "B")
        with self.assertRaises(ValueError):
            draft.settle(votes, face_up_outcomes=effects, reveal_positions=(("A", 0),))
        with self.assertRaises(ValueError):
            draft.settle(votes, face_up_outcomes=effects * 2)
        self.assertEqual(draft.settle(votes[:1], face_up_outcomes=effects),
                         draft.settle(face_up_outcomes=effects))

    def test_notes(self):
        draft = self.pending().settle()
        notes = draft.notes
        forged = replace(draft, notes=(notes[0]._replace(number=float(notes[0].number)), notes[1]))
        with self.assertRaises(ValueError):
            replace(draft, notes=(), note_sources=()).view()
        for viewer in (None, *SEATS):
            self.assertEqual(draft.view(viewer)["notes"], notes)
            with self.assertRaises(ValueError):
                forged.view(viewer)

    def test_repair279_integrated_commander_Integrated_registration(self):
        profile = Profile.CONSPIRACY_DRAFT
        draft = finish(DraftSession.open(profile, SEATS, boosters(profile, 2), seed=7))
        builds = tuple(Build(actor, (pile[-1].uid,), ("wastes",) * 39)
                       for actor, pile in zip(SEATS, draft.pools(), strict=True))
        with patch.object(CommanderSession, "create_private_match") as opener:
            CommanderSession.create_private_conspiracy_draft(Catalog(), draft, builds)
            groups = opener.call_args.args[1]
            pool, mains = groups[("A",)]
            self.assertEqual(pool.cards[0], draft.pools()[0][-1].english_name)
            self.assertEqual(pool.added_basics, tuple(range(1, 40)))
            self.assertEqual(mains, (tuple(range(40)),))
            self.assertEqual(opener.call_args.kwargs["conspiracy_draft"], dict.fromkeys(SEATS, ()))
            with self.assertRaises(ValueError):
                CommanderSession.create_private_conspiracy_draft(Catalog(), draft,
                    (replace(builds[0], main=builds[1].main), *builds[1:]))
            opener.assert_called_once()

    def test_commands(self):
        fixture = physical.PhysicalDraft()
        fixture.setUp()
        fixture.db.cards["Lead"] = replace(fixture.db.cards["Lead"], mana_cost="{1}", mana_value=1)

        from quorune.engine import CommanderEngine
        from quorune.model import GameState
        from quorune.session import _state_projector

        base = fixture.open_table()
        snapshot = json.loads(json.dumps(base.state.to_dict()))
        semantics = base.engine.semantics

        def run(commands=None):
            engine = CommanderEngine(fixture.db, GameState.from_dict(json.loads(json.dumps(snapshot))), semantics)
            session = CommanderSession(fixture.db, engine, _state_projector(fixture.db, engine))
            first, second = session.state.players["A"].zones["command"]
            for index, (key, amount) in enumerate(((first, 1), (first, 3), (second, 1))):
                engine.permissions.invalidate_current()
                state = session.state
                state.pending_decision = None
                state.active_player = state.priority_player = "A"
                state.phase, state.step = "precombat_main", "main"
                state.players["A"].mana_pool["C"] = amount
                engine._issue_priority("A")
                card = state.cards[key]
                self.assertEqual(command_zone_tax(state, "A", card), amount - 1)
                principal = "pilot:A"
                response = {"action": "cast", "card": card.ref, "pay": "auto"}
                if commands is not None:
                    row = commands[index]
                    principal = row["principal"]
                    response = {"action": row["action"], **row["normalized_payload"]}
                if index == 1:
                    state.players["A"].mana_pool["C"] = 1
                    self.assertFalse(session.act(principal, response).ok)
                    self.assertEqual(len(session.commands), index)
                    session.state.players["A"].mana_pool["C"] = amount
                result = session.act(principal, response)
                self.assertTrue(result.ok, str(result))
                self.assertEqual(len(session.commands), index + 1)
                self.assertEqual(sum(session.state.players["A"].mana_pool.values()), 0)
                if index < 2:
                    engine._begin_resolve_item(session.state.stack[-1], (), "battlefield")
                    engine.move_card(key, "command", reason="review return")
            self.assertEqual([physical_cast_count(session.state, "A", session.state.cards[k])
                              for k in (first, second)], [2, 1])
            return json.loads(json.dumps(list(session.commands)))

        rows = run()
        replay = run(rows)
        for key in ("action", "normalized_payload", "before_state_hash", "after_state_hash"):
            self.assertEqual([r[key] for r in rows], [r[key] for r in replay])
