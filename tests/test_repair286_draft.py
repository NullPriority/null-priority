import unittest
from dataclasses import replace
from unittest.mock import patch

from quorune.deck import CommanderColorDeclaration, DeckDefinition, DeckEntry
from quorune.designated_construction import IdentitySnapshot
from quorune.draft import Build, CommanderBuild, Instruction, Product
from quorune.hidden_agenda import SecretNameCommitment
from quorune.rules.variant_setup import DraftProgram, prepare_draft
from quorune.session import CommanderSession, GameRuleError, SemanticRegistry
from quorune.variant_setup import Profile
from tests import test_repair278_host as fixtures
from fake_runtime_support import make_prismatic_piper_fixture_host
from tests import test_impl255_02 as sealed
from tests.test_draft import SEATS, finish


class Registration(unittest.TestCase):
    def test_repair286_draft_Registration_colors(self):
        piper = make_prismatic_piper_fixture_host(fixtures, include_session_starter=True)
        db, name, record, draft, builds, data, start = (
            piper.db, piper.name, piper.record, piper.draft, piper.builds, piper.data, piper.start
        )
        for bad in (None, data.replace(b'"R"', b'"U"')):
            with self.assertRaises(ValueError):
                start(bad)
        session = start(data)
        first = SEATS[0]
        self.assertEqual(session.engine._commander_identity(first), {"U", "R"})
        with patch.object(type(session.projector), "packet", return_value={}):
            packet = session.packet("pilot:" + first, full=True)
        self.assertEqual([r["color"] for r in packet["commander_colors"]], list("UR") * len(SEATS))
        self.assertNotIn("supplement", str(packet))
        with self.assertRaisesRegex(GameRuleError, "colors"):
            session.save(None)
        state = session.state
        with state.rollback_snapshot() as snapshot:
            self.assertEqual(state._draft_colors, snapshot._draft_colors)
        fact = state._draft_colors[0]
        card = state.cards[fact.object_id]
        card.zone = "exile"
        card.zone_change_counter += 1
        self.assertEqual(session.engine._commander_identity(first), {"U", "R"})
        card.commander_designation_id = state.cards[state._draft_colors[1].object_id].commander_designation_id
        with self.assertRaises(ValueError):
            session.engine._commander_identity(first)

    def test_repair286_draft_Registration_conspiracy(self):
        db = sealed.DraftCatalog()
        programs = (DraftProgram("note", sealed.REVEAL, Instruction.REVEAL_PICK_NUMBER),)
        rows = sealed.manifest("note", "secret")
        draft = sealed.run_draft(prepare_draft(
            db, Profile.CONSPIRACY_DRAFT, sealed.SEATS, rows, seed=2, programs=programs,
        ))
        builds = tuple(Build(s, (), ("land",) * 40, ("1-0-1",) if s == "south" else ())
                       for s in sealed.SEATS)
        secret = SecretNameCommitment("1-0-1", "entry-1", "ability-1", "south", ("Bird",))
        options = dict(sealed_rounds=rows, programs=programs)
        data = draft.checkpoint_conspiracy(db, builds, (secret,), **options)
        self.assertEqual(data, draft.checkpoint_conspiracy(db, builds, (secret,), **options))
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            draft.start_conspiracy_review(db, builds, (replace(secret, names=("Plains",)),),
                shuffle_and_open=lambda *_: self.fail(), checkpoint=data, **options)

        db.by_oracle_id = self.power_play(db.by_oracle_id)
        draft = sealed.run_draft(prepare_draft(
            db, Profile.CONSPIRACY_DRAFT, sealed.SEATS, rows, seed=2, programs=programs,
        ))
        data = draft.checkpoint_conspiracy(db, builds, (), **options)
        with patch.object(CommanderSession, "create_private_match") as opener:
            with self.assertRaises(ValueError):
                CommanderSession.create_private_conspiracy_draft(db, draft, builds, checkpoint=data[:-1], **options)
            opener.assert_not_called()
            session = CommanderSession.create_private_conspiracy_draft(db, draft, builds, checkpoint=data, **options)
            self.assertEqual(opener.call_args.kwargs["first_player"], "south")
            self.assertEqual(session._draft_note_sources, draft.note_sources)
            self.assertEqual(session.draft_notes, draft.notes)

    @staticmethod
    def power_play(lookup):
        def read(key):
            record = lookup(key)
            if key == "secret":
                record.keywords = ()
                record.oracle_text = "You are the starting player."
                record.name = "Power Play"
            return record
        return read

    def test_clash_setup(self):
        from tests import test_repair282_integrated_window as clash
        from quorune.record import authoritative_state_hash

        fixture = clash.WindowTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        engine = fixture.session.engine
        setup = getattr(engine, "main_action_setup", None)

        def request(principal, prompt):
            if isinstance(prompt, tuple):
                return principal, "B"
            self.assertEqual(principal, "pilot:B")
            engine.main_action_setup = object()
            return principal, True

        with self.assertRaisesRegex(GameRuleError, "Invalid private clash response"):
            fixture.play(request=request, finish=self.fail)
        self.assertIs(getattr(engine, "main_action_setup", None), setup)
        self.assertEqual(fixture.before, authoritative_state_hash(engine.state))
