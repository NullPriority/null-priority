"""CR 702.106a–f. Private variant actions, independent of Commander admission."""
import json
import unittest
from dataclasses import replace

from quorune.hidden_agenda import ConspiracyAgenda, SecretNameCommitment
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup


def _setup(double=True):
    a = Seat("A", sideboard=(
        Card("opaque:a", "Twin Plans" if double else "Single Plan",
             Kind.CONSPIRACY, hidden_agenda=True),
        Card("opaque:b", "Second Plan", Kind.CONSPIRACY, hidden_agenda=True),
        Card("open", "Visible Plan", Kind.CONSPIRACY),
        Card("bench", "Not Selected", Kind.CONSPIRACY, hidden_agenda=True),
    ), selected=("open", "opaque:b", "opaque:a"))
    b = Seat("B", sideboard=(
        Card("opaque:c", "Opponent Plan", Kind.CONSPIRACY, hidden_agenda=True),
    ), selected=("opaque:c",))
    return VariantSetup.resolve(Profile.CONSPIRACY_DRAFT, (a, b, Seat("C"), Seat("D")), 71)


def _notes(double=True):
    return (
        SecretNameCommitment("opaque:a", "a@3", "linked:1", "A",
                             ("Forest", "Plains") if double else ("Forest",), double),
        SecretNameCommitment("opaque:b", "b@0", "linked:1", "A", ("Island",)),
        SecretNameCommitment("opaque:c", "c@0", "linked:2", "B", ("Mountain",)),
    )


class AgendaTests(unittest.TestCase):
    def setUp(self):
        self.plan = _setup()
        self.notes = _notes()
        self.start = ConspiracyAgenda.seal(self.plan, self.notes)

    def test_owner_note_and_indistinguishable_public_envelope(self):
        # 702.106a, b, f. Use distinct card titles to catch identity leaks too.
        single = ConspiracyAgenda.seal(_setup(False), _notes(False))
        private = self.start.view("A")
        self.assertEqual(private["command"][0]["placed"],
                         ("Visible Plan", "Second Plan", "Twin Plans"))
        self.assertEqual(tuple(row["names"] for row in private["agendas"]),
                         (("Island",), ("Forest", "Plains"), None))
        self.assertNotIn("Mountain", json.dumps(private))
        self.assertTrue(all(row["face_down"] for row in private["agendas"]))
        for viewer in ("B", "C", "D", None):
            with self.subTest(viewer=viewer):
                visible = self.start.view(viewer)
                self.assertEqual(visible, single.view(viewer))
                self.assertEqual(visible["command"][0]["placed"], ("Visible Plan", None, None))
                self.assertEqual(visible["agenda_history"], ())
                self.assertEqual(visible["agendas"][2]["names"],
                                 ("Mountain",) if viewer == "B" else None)
                for secret in ("Forest", "Island", "Plains", "Twin Plans", "opaque:",
                               "linked:", "Not Selected", "a@3"):
                    self.assertNotIn(secret, json.dumps(visible))
        with self.assertRaises(ValueError):
            self.start.view("outsider")
        self.assertNotIn("Forest", repr((self.notes, self.start)))

    def test_seal_rejects_partial_foreign_or_reused_notes(self):
        # 702.106a, b. Selection order, not submission order, determines slots.
        a, b, c = self.notes
        before = self.plan.view("A")
        for invalid in (
            (a, b), (a, b, c, c), (replace(a, owner="B"), b, c),
            (a, replace(b, incarnation=a.incarnation), c),
            (replace(a, uid="open"), b, c), (replace(a, uid="bench"), b, c),
            [a, b, c], (a, b, None),
        ):
            with self.assertRaises(ValueError):
                ConspiracyAgenda.seal(self.plan, invalid)
            self.assertEqual(self.plan.view("A"), before)
        retry = ConspiracyAgenda.seal(self.plan, (c, a, b))
        self.assertEqual(retry, self.start)
        ordinary = VariantSetup.resolve(Profile.COMMANDER, (Seat("A"), Seat("B")), 9)
        with self.assertRaises(ValueError):
            ConspiracyAgenda.seal(ordinary, ())

    def test_controller_priority_and_atomic_pair_publication(self):
        # 702.106c, f. No zone, deck, turn or other command-card change.
        original = self.start.view()
        for args in (
            ("A", None, "opaque:a", "a@3"), ("A", "C", "opaque:a", "a@3"),
            ("C", "C", "opaque:a", "a@3"), ("A", "A", "opaque:a", "a@4"),
            ("A", "A", "open", "open@0"), ("A", "A", "bench", "bench@0"),
        ):
            with self.assertRaises(ValueError):
                self.start.reveal(*args)
            self.assertEqual(self.start.view(), original)
        flipped = self.start.reveal("A", "A", "opaque:a", "a@3")
        self.assertIs(flipped.setup, self.plan)
        self.assertEqual(self.start.view(), original)
        event = {
            "kind": "reveal", "actor": "A", "publications": ({
                "owner": "A", "slot": 2, "card": "Twin Plans",
                "names": ("Forest", "Plains"),
            },),
        }
        for viewer in ("A", "B", "C", "D", None):
            visible = flipped.view(viewer)
            self.assertEqual(visible["agenda_history"], (event,))
            self.assertEqual(visible["command"][0]["placed"][2], "Twin Plans")
            self.assertEqual(visible["agendas"][1]["names"], ("Forest", "Plains"))
            self.assertFalse(visible["agendas"][1]["face_down"])
            self.assertTrue(visible["agendas"][0]["face_down"])
        with self.assertRaises(ValueError):
            flipped.reveal("A", "A", "opaque:a", "a@3")
        self.assertEqual(flipped.view()["agenda_history"], (event,))

    def test_slot_dispatch_preserves_priority_and_resolves_own_index(self):
        # 702.106c. Slot zero is public for A and face down for B.
        before = self.start.view()
        for actor, priority, slot in (
            ("A", "A", 0), ("A", None, 1), ("A", "B", 2), ("B", "B", 2),
            ("B", "B", False), ("A", "A", True), ("A", "A", 1.0),
            ("A", "A", -1), ("A", "A", "1"), ("C", "C", 0),
        ):
            with self.assertRaises(ValueError):
                self.start.reveal_slot(actor, priority, slot)
            self.assertEqual(self.start.view(), before)
        first = self.start.reveal_slot("B", "B", 0)
        self.assertEqual(first, self.start.reveal("B", "B", "opaque:c", "c@0"))
        self.assertEqual(first.view()["command"][0]["placed"], ("Visible Plan", None, None))
        self.assertEqual(first.view()["command"][1]["placed"], ("Opponent Plan",))
        with self.assertRaises(ValueError):
            first.reveal_slot("B", "B", 0)
        second = first.reveal_slot("A", "A", 2)
        self.assertEqual(second, first.reveal("A", "A", "opaque:a", "a@3"))
        self.assertEqual(second.reveal_slot("A", "A", 1).linked_names(
            "opaque:b", "b@0", "linked:1",
        ), ("Island",))

    def test_linked_ability_is_scoped_to_current_source(self):
        # 702.106d. Two effects have the same local key and different sources.
        a = ("opaque:a", "a@3", "linked:1")
        b = ("opaque:b", "b@0", "linked:1")
        self.assertEqual(self.start.linked_names(*a), ())
        first = self.start.reveal("A", "A", *a[:2])
        self.assertEqual(first.linked_names(*a), ("Forest", "Plains"))
        self.assertEqual(first.linked_names(*b), ())
        both = first.reveal("A", "A", *b[:2])
        self.assertEqual(both.linked_names(*b), ("Island",))
        self.assertEqual(both.linked_names(*a), ("Forest", "Plains"))
        self.assertEqual(both.linked_names(a[0], b[1], a[2]), ())
        self.assertEqual(both.linked_names(a[0], a[1], "linked:2"), ())
        self.assertEqual(both.depart("A").linked_names(*a), ())
        self.assertEqual(both.finish().linked_names(*b), ())

    def test_departure_and_end_disclose_once_in_placement_order(self):
        # 702.106e. A forced exposure does not activate an ability.
        left = self.start.depart("A")
        self.assertEqual(left.departed, frozenset({"A"}))
        expected = (
            {"owner": "A", "slot": 1, "card": "Second Plan", "names": ("Island",)},
            {"owner": "A", "slot": 2, "card": "Twin Plans", "names": ("Forest", "Plains")},
        )
        for viewer in ("A", "B", "C", "D", None):
            visible = left.view(viewer)
            self.assertEqual(visible["agenda_history"], ({
                "kind": "departure", "actor": "A", "publications": expected,
            },))
            self.assertEqual(visible["command"][0]["placed"],
                             ("Visible Plan", "Second Plan", "Twin Plans"))
            if viewer != "B":
                self.assertNotIn("Mountain", json.dumps(visible))
                self.assertNotIn("Opponent Plan", json.dumps(visible))
        self.assertEqual(left.linked_names("opaque:b", "b@0", "linked:1"), ())
        with self.assertRaises(ValueError):
            left.depart("A")
        with self.assertRaises(ValueError):
            left.reveal("A", "A", "opaque:a", "a@3")
        ended = left.finish()
        self.assertTrue(ended.ended)
        for viewer in ("A", "B", "C", "D", None):
            final = ended.view(viewer)
            self.assertEqual(final["agenda_history"][-1], {
                "kind": "end", "actor": None, "publications": ({
                    "owner": "B", "slot": 0, "card": "Opponent Plan", "names": ("Mountain",),
                },),
            })
        with self.assertRaises(ValueError):
            ended.finish()
        with self.assertRaises(ValueError):
            ended.depart("B")
        with self.assertRaises(ValueError):
            ended.reveal("B", "B", "opaque:c", "c@0")

    def test_disclosure_does_not_flip_or_republish(self):
        # 702.106e. A seat with no notes may leave before all remaining
        # players disclose simultaneously. Previously turned cards stay up.
        left = self.start.depart("C")
        self.assertEqual(left.view()["agenda_history"][0]["publications"], ())
        self.assertEqual(left.view()["command"], self.start.view()["command"])
        ended = left.finish().view()
        self.assertEqual(
            [(p["owner"], p["slot"]) for p in ended["agenda_history"][-1]["publications"]],
            [("A", 1), ("A", 2), ("B", 0)],
        )
        self.assertTrue(all(row["face_down"] for row in ended["agendas"]))
        self.assertEqual([row["names"] for row in ended["agendas"]],
                         [("Island",), ("Forest", "Plains"), ("Mountain",)])
        all_up = left.reveal_slot("B", "B", 0).reveal_slot("A", "A", 1).reveal_slot("A", "A", 2)
        finished = all_up.depart("A").finish().view()
        self.assertFalse(any(row["face_down"] for row in finished["agendas"]))
        self.assertEqual([row["publications"] for row in finished["agenda_history"][-2:]],
                         [(), ()])

    def test_replay_retry_and_projection_isolation(self):
        def play(plan):
            flipped = plan.reveal("A", "A", "opaque:a", "a@3")
            left = flipped.depart("A")
            return flipped, left, left.finish()

        original = play(self.start)
        retried = play(ConspiracyAgenda.seal(_setup(), tuple(reversed(_notes()))))
        self.assertEqual(original, retried)
        for step, replay in zip(original, retried, strict=True):
            for viewer in (None, "A", "B", "C", "D"):
                visible = step.view(viewer)
                self.assertEqual(json.dumps(visible), json.dumps(replay.view(viewer)))
                visible["command"][0]["placed"] = ()
                visible["agenda_history"][0]["publications"][0].clear()
                visible["agendas"][0].clear()
                self.assertEqual(step.view(viewer), replay.view(viewer))
        history = original[-1].view()["agenda_history"]
        self.assertEqual([event["kind"] for event in history], ["reveal", "departure", "end"])
        self.assertEqual([p["names"] for event in history for p in event["publications"]],
                         [("Forest", "Plains"), ("Island",), ("Mountain",)])
