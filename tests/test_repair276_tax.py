import unittest
from dataclasses import replace
from types import SimpleNamespace

from quorune.commander import commander_designation_id
from quorune.commander_cast_counts import (
    command_zone_tax, controller_commander_cast_count, physical_cast_count, record_commander_cast,
)
from quorune.draft import Build, CommanderBuild, DraftSession, Instruction
from quorune.model import CardInstance, GameConfig, GameState, PlayerState
from quorune.variant_setup import Profile
from tests.test_draft import Catalog, SEATS, boosters, finish, submit


class DraftReview(unittest.TestCase):
    def test_duplicate(self):
        state = SimpleNamespace(players={s: PlayerState(s, s) for s in SEATS},
                                commander_oracle_ids={"A": ["same", "same"]})
        first, second = (CardInstance(str(i), str(i), "same", "Piper", "A", "A", "command",
                                      is_commander=True, commander_designation_id=commander_designation_id("A", i))
                         for i in (1, 2))
        record_commander_cast(state, "A", first)
        record_commander_cast(state, "A", replace(first, object_id="returned"))
        record_commander_cast(state, "A", second)
        self.assertEqual([command_zone_tax(state, "A", c) for c in (first, second)], [4, 2])
        self.assertEqual(command_zone_tax(state, "B", first), 0)
        self.assertEqual(physical_cast_count(state, "A", replace(second, zone="stack")), 1)
        self.assertEqual(controller_commander_cast_count(state, "A"), 3)
        before = dict(state.players["A"].commander_casts)
        with self.assertRaises(ValueError):
            record_commander_cast(state, "A", replace(first, commander_designation_id=None))
        self.assertEqual(before, state.players["A"].commander_casts)
        state.players["A"].commander_casts["same"] = 2
        with self.assertRaises(ValueError):
            command_zone_tax(state, "A", second)

    def test_supplements(self):
        draft = finish(DraftSession.open(Profile.COMMANDER, SEATS, boosters(Profile.COMMANDER, 2), seed=4))
        db = Catalog()
        db.lookup = lambda name, fuzzy: SimpleNamespace(name=name, oracle_id=name)
        builds = tuple(CommanderBuild(s, None, ("The Prismatic Piper",) * 2) for s in SEATS)
        policies = draft._commander_policies(db, builds, draft.pools())
        self.assertEqual(policies["A"].additions, builds[0].additions)
        for bad in (("Faceless One",), builds[0].additions * 2):
            with self.assertRaises(ValueError):
                draft._commander_policies(db, (replace(builds[0], additions=bad), *builds[1:]), draft.pools())
        with self.assertRaises(ValueError):
            replace(draft, history=(("pick", ()),) + draft.history).prepare_commander()

    def test_mixed(self):
        profile = Profile.CONSPIRACY_DRAFT
        state = submit(DraftSession.open(profile, SEATS, boosters(profile, 2), seed=5, instructions=(
            ("1-0-0", Instruction.REVEAL_PICK_NUMBER), ("1-1-0", Instruction.FACE_UP))))
        effect = (("B", "1-1-0", True),)
        with self.assertRaises(ValueError):
            state.settle(face_up_outcomes=(("C", "1-1-0", True),))
        self.assertIn("1-1-0", state.face_up)
        agreed = (("B", ("B", "A")), ("A", ("B", "A")))
        done = finish(state.settle(agreed, face_up_outcomes=effect))
        self.assertEqual(done.pools(), finish(state.settle(face_up_outcomes=effect)).pools())
        self.assertFalse(any(c.uid == "1-1-0" for c in done.pools()[1]))
        self.assertEqual(done.note_sources, ("1-0-0",))
        self.assertNotIn("note_sources", done.view())
        with self.assertRaises(ValueError):
            replace(done, note_sources=("1-1-0",)).pools()

    def test_repair276_tax_DraftReview_opening(self):
        profile = Profile.CONSPIRACY_DRAFT
        draft = finish(DraftSession.open(profile, SEATS, boosters(profile, 2), seed=5))
        builds = tuple(Build(s, (), ("wastes",) * 40) for s in SEATS)
        config = GameConfig(format_name=profile.value, starting_life=20, seed=5)

        def opener(plan, sources):
            self.assertFalse(sources)
            players = {s: PlayerState(s, s, life=20) for s in SEATS}
            cards = {}
            for seat, names in zip(SEATS, plan.libraries, strict=True):
                for i, name in enumerate(names):
                    uid = f"{seat}{i}"
                    zone = "hand" if i < 7 else "library"
                    players[seat].zones[zone].append(uid)
                    cards[uid] = CardInstance(uid, uid, "wastes", name, seat, seat, zone)
            return GameState("draft", config, players, cards, {}, {}, list(plan.setup.turn_order),
                             None, None, started=True)

        for issue in ("life", "hand", "privacy"):
            def broken(plan, sources):
                state = opener(plan, sources)
                if issue == "life":
                    state.players["A"].life = 40
                elif issue == "hand":
                    state.players["B"].zones["hand"].pop()
                else:
                    state.cards["A0"].known_to = ["B"]
                return state
            with self.assertRaises(ValueError):
                draft.start_conspiracy_review(Catalog(), builds, (), shuffle_and_open=broken)
        table = draft.start_conspiracy_review(Catalog(), builds, (), shuffle_and_open=opener)
        self.assertTrue(table.started)
        self.assertNotIn("Wastes", str(table.view()))
