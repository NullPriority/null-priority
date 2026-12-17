from dataclasses import replace
import unittest

from quorune.draft import DraftSession, Instruction
from quorune.variant_setup import Profile
from tests.test_draft import SEATS, boosters, decision, submit


class DraftProjectionTests(unittest.TestCase):
    def test_private_handles(self):
        for profile in (Profile.COMMANDER, Profile.CONSPIRACY_DRAFT):
            rounds = boosters(profile, 4)
            pack = replace(rounds[0][0], uid=rounds[-1][-1].cards[-1].uid)
            with self.assertRaises(ValueError):
                DraftSession.open(profile, SEATS, ((pack, *rounds[0][1:]), *rounds[1:]), seed=1)
            state = DraftSession.open(profile, SEATS, rounds, seed=1)
            pending = state.pick(decision(state, "A"))
            self.assertEqual(state.view("B"), pending.view("B"))
            wrong = replace(decision(state, "A"), cards=decision(state, "B").cards)
            with self.assertRaises(ValueError):
                replace(state, submitted=(wrong,)).view("A")
            self.assertEqual(pending.view("A")["submitted"], decision(state, "A").cards)

    def test_instruction_scope(self):
        for profile, instruction in (
            (Profile.COMMANDER, Instruction.REVEAL),
            (Profile.CONSPIRACY_DRAFT, Instruction.REVEAL_PICK_NUMBER),
        ):
            rounds = boosters(profile, 4)
            state = DraftSession.open(profile, SEATS, rounds, seed=4,
                                      instructions=(("1-0-0", instruction),))
            window = submit(state)
            self.assertEqual(window.view()["revealed"], (("A", "name-1-0-0"),))
            hidden = window.piles[1][0]
            for invalid in (replace(window, revealed=(("B", hidden),)),
                            replace(window, face_up=frozenset({hidden.uid}))):
                with self.assertRaises(ValueError):
                    invalid.view("C")
            self.assertEqual(window.settle().view()["revealed"], ())
            self.assertEqual(window.settle(), submit(state, SEATS[::-1]).settle())
