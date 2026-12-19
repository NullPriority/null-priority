import unittest
from dataclasses import replace

from quorune.draft import Build, DraftSession, Instruction, Product
from quorune.model import CardInstance, GameConfig, GameState, PlayerState
from quorune.rules.variant_setup import DraftProgram, prepare_draft
from quorune.variant_setup import Profile
from tests import test_closure273_added_hidden as hidden
from tests.test_impl255_02 import DraftCatalog, REVEAL, SEATS, manifest, run_draft


class Handoff(unittest.TestCase):
    def test_repair281_draft_Handoff_manifest(self):
        db = DraftCatalog()
        for profile, other in ((Profile.COMMANDER, Product.COMMANDER_MASTERS),
                               (Profile.CONSPIRACY_DRAFT, Product.TAKE_THE_CROWN)):
            rows = manifest()
            draft = run_draft(prepare_draft(db, profile, SEATS, rows, seed=8))
            draft.validate_manifest(db, rows)
            changed = ((replace(rows[0][0], product=other), *rows[0][1:]), *rows[1:])
            with self.assertRaisesRegex(ValueError, "sealed manifest"):
                draft.validate_manifest(db, changed)

    def test_source_vote(self):
        draft = DraftSession.open(Profile.CONSPIRACY_DRAFT, SEATS,
                                  prepare_draft(DraftCatalog(), Profile.CONSPIRACY_DRAFT,
                                                SEATS, manifest(), seed=2).rounds,
                                  seed=2, instructions=tuple(
                                      (uid, Instruction.REVEAL_PICK_NUMBER)
                                      for uid in ("1-0-0", "1-1-0")))
        from quorune.draft import Pick
        for i, seat in enumerate(SEATS):
            draft = draft.pick(Pick(seat, f"1-{i}", 1, (f"1-{i}-0",)))
        order = ("1-1-0", "1-0-0")
        votes = tuple((s, order) for s in SEATS[:2])
        with self.assertRaises(ValueError):
            draft.settle(((SEATS[0], ("1-1-0", "stale")),))
        result = run_draft(draft.settle(votes))
        self.assertEqual(result.note_sources, order)
        self.assertEqual(result.pools(), run_draft(draft.settle(votes[::-1])).pools())

    def test_retry(self):
        fixture = hidden.DraftCommandTests()
        fixture.setUp()
        table = fixture.table
        with self.assertRaises(ValueError):
            table.start((fixture.note,), shuffle_and_open=lambda *_: None)
        with self.assertRaisesRegex(ValueError, "Cannot change"):
            table.start((replace(fixture.note, names=("Island",)),), shuffle_and_open=fixture.opening)
        self.assertFalse(fixture.calls)
        fixture.start()
        self.assertTrue(table.started)

    def test_repair281_draft_Handoff_open(self):
        profile = Profile.CONSPIRACY_DRAFT
        db = DraftCatalog()
        programs = (DraftProgram("note", REVEAL, Instruction.REVEAL_PICK_NUMBER),)
        rows = manifest("note")
        draft = run_draft(prepare_draft(db, profile, SEATS, rows, seed=2, programs=programs))
        draft.validate_manifest(db, rows, programs)
        with self.assertRaises(ValueError):
            draft.validate_manifest(db, rows)
        builds = tuple(Build(s, (), ("land",) * 40) for s in SEATS)

        def opener(plan, sources):
            players = {s: PlayerState(s, s, life=20) for s in SEATS}
            cards = {}
            for seat in SEATS:
                for i in range(40):
                    key = f"{seat}{i}"
                    zone = "hand" if i < 7 else "library"
                    players[seat].zones[zone].append(key)
                    cards[key] = CardInstance(key, key, "land", "Plains", seat, seat, zone)
            if issue == "ref":
                cards["east1"].ref = "west1"
            if issue == "seat":
                players["east"].seat = "west"
            config = GameConfig(format_name=profile.value, starting_life=20, seed=2)
            return GameState("draft", config, players, cards, {}, {}, list(plan.setup.turn_order),
                             None, None, started=True)

        for issue in ("seat", "ref"):
            with self.assertRaises(ValueError):
                draft.start_conspiracy_review(db, builds, (), shuffle_and_open=opener)
        issue = None
        table = draft.start_conspiracy_review(db, builds, (), shuffle_and_open=opener)
        for viewer in (*SEATS, None):
            self.assertEqual(table.view(viewer)["draft_notes"], draft.notes)
            self.assertNotIn("1-0-0", str(table.view(viewer)["draft_notes"]))
