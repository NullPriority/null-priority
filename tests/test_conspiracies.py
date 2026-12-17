"""CR 905.4, 905.4a and 905.5 in the private draft host."""
import json
import unittest
from dataclasses import replace
from random import getstate
from types import SimpleNamespace

from quorune.conspiracies import ConspiracyPlacement
from quorune.hidden_agenda import SecretNameCommitment
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup


SEATS = ("A", "B", "C", "D")
EMPTY = tuple(Seat(name) for name in SEATS)
BOARD = (
    Card("private:land", "Island", Kind.ORDINARY),
    Card("private:x", "Unexpected Potential", Kind.CONSPIRACY, hidden_agenda=True),
    Card("private:y", "Backup Plan", Kind.CONSPIRACY),
    Card("private:z", "Backup Plan", Kind.CONSPIRACY),
)


def _prepare(owner="B", seed=73):
    seats = tuple(
        Seat(name, sideboard=BOARD, selected=("private:z", "private:x", "private:y"))
        if name == owner else Seat(name) for name in SEATS
    )
    note = SecretNameCommitment("private:x", "private:instance", "linked", owner, ("Opt",))
    return ConspiracyPlacement.place(seats, seed), note


def _zone(view, owner):
    return next(zone for zone in view["command"] if zone["owner"] == owner)


class ConspiracyTests(unittest.TestCase):
    def test_zero_many_and_ordered_physical_copies(self):
        empty = ConspiracyPlacement.place(EMPTY, 73).seal(())
        self.assertTrue(all(not z.placed for z in empty.setup.command))
        plan, note = _prepare()
        state = plan.seal((note,))
        zone = state.setup.command[1]
        self.assertEqual(zone.placed, (BOARD[3], BOARD[1], BOARD[2]))
        self.assertEqual(zone.remaining_sideboard, (BOARD[0],))
        self.assertEqual(_zone(state.view("B"), "B")["sideboard"], ("Island",))
        self.assertEqual(_zone(state.view(), "B")["placed"], ("Backup Plan", None, "Backup Plan"))
        self.assertEqual(_zone(state.view(), "B")["controllers"], ("B", "B", "B"))
        for slot in range(3):
            self.assertEqual(state.controller("B", slot), "B")
        for owner, slot in (("A", 0), ("B", -1), ("B", 3), ("B", True)):
            with self.assertRaises(ValueError):
                state.controller(owner, slot)

    def test_invalid_sideboard_or_commitment_is_atomic(self):
        for selected in (("private:land",), ("private:x", "private:x"), ("absent",)):
            seats = (Seat("A", sideboard=BOARD, selected=selected), *EMPTY[1:])
            with self.assertRaises(ValueError):
                ConspiracyPlacement.place(seats, 73)
        for seat in (Seat("B", selected=("private:x",)), Seat("B", sideboard=(BOARD[1],))):
            with self.assertRaises(ValueError):
                ConspiracyPlacement.place((Seat("A", sideboard=BOARD), seat, *EMPTY[2:]), 73)
        plan, note = _prepare()
        before = plan.setup.view("B")
        for notes in ((), (note, note), (replace(note, owner="A"),)):
            with self.assertRaises(ValueError):
                plan.seal(notes)
            self.assertEqual(plan.setup.view("B"), before)
        self.assertFalse(plan.seal((note,)).started)
        limited = VariantSetup.resolve(Profile.LIMITED, EMPTY, 73)
        with self.assertRaises(ValueError):
            ConspiracyPlacement(limited).seal(())

    def test_starting_seat_has_no_authority_and_priority_is_required(self):
        first = ConspiracyPlacement.place(EMPTY, 73).setup.first
        owner = next(name for name in SEATS if name != first)
        plan, note = _prepare(owner)
        sealed = plan.seal((note,))
        self.assertEqual(sealed.setup.first, first)
        with self.assertRaises(ValueError):
            sealed.reveal(owner, owner, 1)
        live = sealed.start()
        with self.assertRaises(ValueError):
            live.start()
        # The action surface closes at sealing. A running game cannot be
        # passed back to placement as either raw seats or a prepared setup.
        with self.assertRaises(ValueError):
            ConspiracyPlacement.place(live, 73)
        with self.assertRaises(ValueError):
            ConspiracyPlacement(live)
        self.assertFalse(hasattr(live, "place"))
        before = tuple(live.view(v) for v in (*SEATS, None)), getstate()
        for attempt in (
            (first, first, 1), (owner, first, 1), (owner, None, 1), (owner, owner, 0),
            (owner, owner, True), (owner, owner, -2), (owner, owner, 3),
        ):
            with self.assertRaises(ValueError):
                live.reveal(*attempt)
            self.assertEqual((tuple(live.view(v) for v in (*SEATS, None)), getstate()), before)
        shown = live.reveal(owner, owner, 1)
        self.assertEqual(shown.controller(owner, 1), owner)
        with self.assertRaises(ValueError):
            shown.reveal(owner, owner, 1)

    def test_four_seat_replay_preserves_public_and_private_prefixes(self):
        def replay():
            plan, note = _prepare()
            state = plan.seal((note,)).start()
            shown = state.reveal("B", "B", 1)
            for viewer in (*SEATS, None):
                before = state.view(viewer)
                after = shown.view(viewer)
                self.assertNotIn("private:", json.dumps((before, after)))
                if viewer != "B":
                    for secret in ("Unexpected Potential", "Opt", "Island"):
                        self.assertNotIn(secret, json.dumps(before))
                    self.assertIsNone(_zone(before, "B")["sideboard"])
                else:
                    self.assertEqual(before["agendas"][0]["names"], ("Opt",))
                self.assertEqual(_zone(after, "B")["placed"][1], "Unexpected Potential")
                self.assertEqual(after["agendas"][0]["names"], ("Opt",))
                self.assertTrue(before["agendas"][0]["face_down"])
                self.assertFalse(after["agendas"][0]["face_down"])
                self.assertEqual(before["agenda_history"], ())
                self.assertEqual(len(after["agenda_history"]), 1)
            return tuple(
                step.view(viewer) for step in (state, shown, shown.finish())
                for viewer in (*SEATS, None)
            )

        self.assertEqual(replay(), replay())

    def test_same_slot_is_relative_to_authenticated_actor(self):
        seats = tuple(
            Seat(name, sideboard=(
                Card(f"id-{name}", f"Agenda {name}", Kind.CONSPIRACY, hidden_agenda=True),
            ), selected=(f"id-{name}",))
            for name in SEATS
        )
        notes = tuple(
            SecretNameCommitment(f"id-{name}", f"source-{name}", "link", name, (word,))
            for name, word in zip(SEATS, ("Opt", "Island", "Mountain", "Plains"))
        )
        game = ConspiracyPlacement.place(seats, 16).seal(notes[::-1]).start()
        for actor in reversed(SEATS):
            shown = game.reveal(actor, actor, 0)
            for viewer in (*SEATS, None):
                view = shown.view(viewer)
                for note in notes:
                    visible = note.owner in (viewer, actor)
                    zone = _zone(view, note.owner)
                    self.assertEqual(zone["controllers"], (note.owner,))
                    self.assertEqual(zone["placed"], (f"Agenda {note.owner}" if visible else None,))
                    agenda = next(item for item in view["agendas"] if item["owner"] == note.owner)
                    self.assertEqual(agenda["names"], note.names if visible else None)
                self.assertEqual(len(view["agenda_history"][0]["publications"]), 1)

    def test_public_draft_notes_survive_private_commitment(self):
        from quorune.draft import Note

        plan, note = _prepare()
        public = (Note("A", "Garbage Fire", 3),)
        game = plan.seal((note,), notes=public)
        for step in (game, game.start().reveal("B", "B", 1), game.finish()):
            for viewer in (*SEATS, None):
                self.assertEqual(step.view(viewer)["draft_notes"], public)
        for invalid in (
            [public[0]], (note,), (Note("stranger", "Garbage Fire", 2),),
            (Note("A", "Garbage Fire", True),), (Note("A", "", 1),),
        ):
            with self.assertRaises(ValueError):
                plan.seal((note,), notes=invalid)
        self.assertNotIn("Unexpected Potential", json.dumps(game.view()))

    def test_authenticated_submission_resolves_only_own_command_slot(self):
        plan, _ = _prepare()

        class Catalog:
            def lookup(self, name, *, fuzzy, nameable_only=False):
                if name == "Unexpected Potential" and not fuzzy and not nameable_only:
                    return SimpleNamespace(
                        name=name, type_line="Conspiracy", keywords=("Hidden agenda",),
                    )
                if name == "opt" and nameable_only and not fuzzy:
                    return SimpleNamespace(name="Opt", type_line="Instant", faces=())
                raise KeyError(name)

        def choose(actor, slot):
            return plan.choose(
                Catalog(), actor=actor, slot=slot, incarnation="entry",
                ability="linked", submitted=("opt",),
            )

        for wrong in (("A", 1), ("B", 0), ("B", True), ("B", -2)):
            with self.assertRaises(ValueError):
                choose(*wrong)
        live = plan.seal((choose("B", 1),)).start()
        self.assertIsNone(live.view()["agendas"][0]["names"])
        shown = live.reveal("B", "B", 1)
        self.assertEqual(shown.agenda.linked_names("private:x", "entry", "linked"), ("Opt",))

    def test_rejected_second_reveal_preserves_prior_commit_and_future_choice(self):
        hidden = Card("other", "Brago's Favor", Kind.CONSPIRACY, hidden_agenda=True)
        seat = Seat("A", sideboard=(BOARD[1], hidden), selected=("private:x", "other"))
        plan = ConspiracyPlacement.place((seat, *EMPTY[1:]), 4)
        notes = (
            SecretNameCommitment("private:x", "one", "linked", "A", ("Opt",)),
            SecretNameCommitment("other", "two", "linked", "A", ("Ponder",)),
        )
        live = plan.seal(notes).start()
        first = live.reveal("A", "A", 0)
        snapshot = first.view()
        self.assertEqual(_zone(snapshot, "A")["placed"], ("Unexpected Potential", None))
        for args in (("A", "A", 0), ("A", "B", 1), ("A", None, 1)):
            with self.assertRaises(ValueError):
                first.reveal(*args)
            self.assertEqual(first.view(), snapshot)
            self.assertNotIn("Ponder", json.dumps(first.view("B")))
        second = first.reveal("A", "A", 1)
        replay = plan.seal(notes).start().reveal("A", "A", 0).reveal("A", "A", 1)
        self.assertEqual(replay, second)
        self.assertEqual(second.view()["agendas"][1]["names"], ("Ponder",))
        self.assertEqual(first.view(), snapshot)

    def test_departure_and_end_close_reveal(self):
        plan, note = _prepare()
        live = plan.seal((note,)).start()
        left = live.depart("B")
        self.assertEqual(_zone(left.view(), "B")["controllers"], (None,) * 3)
        for final in (left, live.finish()):
            self.assertEqual(_zone(final.view(), "B")["placed"][1], "Unexpected Potential")
            with self.assertRaises(ValueError):
                final.reveal("B", "B", 1)
