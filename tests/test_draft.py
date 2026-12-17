from contextlib import nullcontext
from dataclasses import replace
from random import Random
from types import SimpleNamespace
import unittest

from quorune.draft import Booster, Build, DraftSession, Instruction, Note, Pick, Product
from quorune.variant_setup import Card, Kind, Profile


SEATS = ("A", "B", "C", "D")


def boosters(profile, count):
    def pack(r, i):
        product = Product.COMMANDER_LEGENDS if profile is Profile.COMMANDER else (
            Product.CONSPIRACY if i % 2 else Product.TAKE_THE_CROWN
        )
        prefix = f"{r}-{i}"
        cards = tuple(
            Card(f"{prefix}-{j}", f"name-{prefix}-{j}", Kind.ORDINARY)
            for j in range(count)
        )
        return Booster(prefix, product, cards)

    return tuple(tuple(pack(r, i) for i in range(4)) for r in range(1, 4))


def decision(session, actor):
    view = session.view(actor)
    width = 2 if session.profile is Profile.COMMANDER else 1
    return Pick(actor, view["pack"], view["step"], tuple(c[0] for c in view["cards"][:width]))


def submit(session, actors=SEATS):
    for actor in actors:
        session = session.pick(decision(session, actor))
    return session


def finish(session):
    while session.packs:
        session = session.settle() if session.revealed else submit(session)
    return session


class DraftPassTests(unittest.TestCase):
    def test_four_seat_pass_vectors_and_replay(self):
        # Fixed seat-zero observations distinguish both directions, including
        # the third round and a pack circling back with a stale step.
        for profile, width in ((Profile.COMMANDER, 2), (Profile.CONSPIRACY_DRAFT, 1)):
            with self.subTest(profile=profile):
                rounds = boosters(profile, 5 * width)
                state = replay = DraftSession.open(profile, SEATS, rounds, seed=3)
                first = decision(state, "A")
                expected = []
                for r, owners in enumerate(((0, 3, 2, 1, 0), (0, 1, 2, 3, 0), (0, 3, 2, 1, 0)), 1):
                    for step, owner in enumerate(owners, 1):
                        view = state.view("A")
                        self.assertEqual((view["round"], view["step"], view["pack"]), (r, step, f"{r}-{owner}"))
                        self.assertEqual(len(view["cards"]), (6 - step) * width)
                        self.assertEqual([uid for uid, _ in view["picked"]], expected)
                        if r == 1 and step == 5:
                            with self.assertRaises(ValueError):
                                state.pick(replace(first, cards=decision(state, "A").cards))
                        expected.extend(f"{r}-{owner}-{j}" for j in range((step - 1) * width, step * width))
                        state = submit(state)
                        replay = submit(replay, reversed(SEATS))
                        self.assertEqual(state, replay)
                        for viewer in (*SEATS, None):
                            self.assertEqual(state.view(viewer), replay.view(viewer))
                self.assertTrue(state.view()["complete"])
                self.assertEqual([c.uid for c in state.pools()[0]], expected)
                self.assertEqual(len({c.uid for pile in state.pools() for c in pile}), 60 * width)
                with self.assertRaises(ValueError):
                    state.pick(first)
                if profile is Profile.COMMANDER:
                    setup = state.prepare_commander()
                    self.assertTrue(setup.uses_commander_rules)
                    self.assertCountEqual(setup.turn_order, SEATS)
                    self.assertEqual(setup, replay.prepare_commander())
                else:
                    with self.assertRaises(ValueError):
                        state.prepare_commander()

    def test_rejected_commands_keep_submissions_private_and_recoverable(self):
        for profile in (Profile.COMMANDER, Profile.CONSPIRACY_DRAFT):
            start = DraftSession.open(profile, SEATS, boosters(profile, 4), seed=5)
            first = decision(start, "A")
            pending = start.pick(first)
            self.assertEqual(pending.view("B"), start.view("B"))
            self.assertEqual(pending.view(), start.view())
            self.assertIsNone(pending.view("A")["pack"])
            self.assertEqual(pending.view("A")["submitted"], first.cards)
            self.assertNotIn("name-", repr(pending))
            self.assertNotIn("name-1-0", repr(pending.view("B")))
            self.assertNotIn("name-2", repr(start.view("A")))
            self.assertNotIn("name-", repr(start.view()))
            good = decision(pending, "B")
            wrong = ("1-1-0",) if profile is Profile.COMMANDER else ("1-1-0", "1-1-1")
            for bad in (
                first, replace(good, pack=first.pack), replace(good, step=True),
                replace(good, cards=wrong), replace(good, cards=first.cards),
                replace(good, cards=("1-1-0", "1-1-0")), replace(good, actor="E"),
                replace(good, cards=()), replace(good, cards=list(good.cards)),
            ):
                with self.assertRaises(ValueError):
                    pending.pick(bad)
                self.assertEqual(pending, start.pick(first))
            with self.assertRaises(TypeError):
                pending.pick(good, reveal=True)
            with self.assertRaises(ValueError):
                pending.view("E")
            with self.assertRaises(ValueError):
                pending.pools()
            with self.assertRaises(ValueError):
                pending.prepare_commander()
            after = submit(pending, SEATS[1:])
            self.assertEqual(after, submit(start))
            self.assertNotIn("name-1-0", repr(after.view("C")))
            self.assertNotIn("name-1-0-0", repr(after.view("B")))
            self.assertNotIn("name-1-0-3", repr(after.view("A")))

    def test_commander_instructed_reveal_masks_other_pick_and_expires(self):
        rows = boosters(Profile.COMMANDER, 4)
        session = DraftSession.open(
            Profile.COMMANDER, SEATS, rows, seed=2,
            instructions=(("1-0-1", Instruction.REVEAL),),
        )
        window = submit(session)
        self.assertEqual(window.view()["revealed"], (("A", "name-1-0-1"),))
        self.assertNotIn("name-1-0-0", repr(window.view("D")))
        self.assertEqual(len(window.view("A")["picked"]), 2)
        with self.assertRaises(ValueError):
            window.settle((("A", ("A",)),))
        after = window.settle()
        self.assertEqual(after.view()["revealed"], ())
        self.assertEqual(after.view()["notes"], ())
        self.assertNotIn("name-1-0-1", repr(after.view("B")))
        self.assertEqual(len(after.view("A")["picked"]), 2)

    def test_only_default_products_and_distinct_physical_inputs(self):
        rows = boosters(Profile.COMMANDER, 4)
        first = rows[0][0]
        for profile, seats, rounds in (
            (Profile.CONSTRUCTED, SEATS, rows),
            (Profile.CONSPIRACY_DRAFT, SEATS, rows),
            (Profile.COMMANDER, SEATS[:2], tuple(row[:2] for row in rows)),
            (Profile.COMMANDER, ("A", "B", "C", "C"), rows),
            (Profile.COMMANDER, SEATS, rows[:2]),
            (Profile.COMMANDER, SEATS, boosters(Profile.COMMANDER, 3)),
            (Profile.COMMANDER, SEATS, (rows[0], rows[1], rows[0])),
        ):
            with self.assertRaises(ValueError):
                DraftSession.open(profile, seats, rounds, seed=1)
        for pack in (
            replace(first, cards=()), replace(first, cards=first.cards[:2]),
            replace(first, cards=(first.cards[0],) * 4),
            replace(first, product=Product.TAKE_THE_CROWN),
            replace(first, uid=rows[0][1].uid),
        ):
            with self.assertRaises(ValueError):
                DraftSession.open(Profile.COMMANDER, SEATS, ((pack, *rows[0][1:]), *rows[1:]), seed=1)
        with self.assertRaises(ValueError):
            DraftSession.open(Profile.COMMANDER, SEATS, rows, seed=1,
                              instructions=((first.cards[0].uid, Instruction.FACE_UP),))


class Catalog:
    def pinned_reads(self):
        return nullcontext()

    def by_oracle_id(self, oracle_id):
        type_line = {
            "snow": "Basic Snow Land — Island", "other": "Land — Plains",
            "false": "Basic Creature — Island", "wastes": "Basic Land",
        }[oracle_id]
        return SimpleNamespace(name=oracle_id.title(), type_line=type_line, oracle_id=oracle_id)


class ConspiracyTests(unittest.TestCase):
    def open(self, instructions, seed=11):
        return DraftSession.open(
            Profile.CONSPIRACY_DRAFT, SEATS, boosters(Profile.CONSPIRACY_DRAFT, 2),
            seed=seed, instructions=instructions,
        )

    def test_reveal_waits_for_all_picks_and_order_is_unanimous_or_seeded(self):
        actions = tuple((f"1-{i}-0", Instruction.REVEAL_PICK_NUMBER) for i in range(4))
        observed = set()
        for seed in range(6):
            start = self.open(actions, seed)
            partial = submit(start, SEATS[:3])
            self.assertEqual(partial.view()["revealed"], ())
            pending = submit(partial, ("D",))
            self.assertEqual(pending.view()["revealed"], tuple(
                (owner, f"name-1-{i}-0") for i, owner in enumerate(SEATS)
            ))
            self.assertEqual(pending.view("A")["picked"], ())
            self.assertEqual(pending.view("B")["cards"], ())
            with self.assertRaises(ValueError):
                pending.pick(decision(start, "D"))
            for votes in (
                (("A", SEATS), ("A", SEATS)), (("E", SEATS),),
                (("A", ("A", "A", "C", "D")),), (("A", SEATS[:3]),),
            ):
                with self.assertRaises(ValueError):
                    pending.settle(votes)
                self.assertEqual(pending, submit(start))
            agreed = ("D", "B", "A", "C")
            accepted = pending.settle(tuple((s, agreed) for s in SEATS))
            self.assertEqual(tuple(n.owner for n in accepted.notes), agreed)
            self.assertEqual(accepted.view()["revealed"], ())
            self.assertEqual(accepted.view("A")["picked"], (("1-0-0", "name-1-0-0"),))
            self.assertNotIn("1-0-0", [uid for uid, _ in accepted.view("B")["picked"]])
            self.assertEqual(accepted.view("B")["notes"], accepted.notes)
            conflict = tuple((s, SEATS if s == "A" else agreed) for s in SEATS)
            random_result = pending.settle(conflict)
            order = list(SEATS)
            Random(f"{seed}|draft|1|1").shuffle(order)
            self.assertEqual([n.owner for n in random_result.notes], order)
            observed.add(tuple(order))
            self.assertEqual(random_result, submit(start, reversed(SEATS)).settle())
            with self.assertRaises(ValueError):
                random_result.settle()
        self.assertGreater(len(observed), 1)

    def test_face_up_expiry_and_pile_exit(self):
        start = self.open(tuple((f"1-{i}-0", Instruction.FACE_UP) for i in range(3)))
        shown = submit(start)
        self.assertEqual(shown.view("D")["face_up"], (
            ("A", "name-1-0-0"), ("B", "name-1-1-0"), ("C", "name-1-2-0"),
        ))
        self.assertNotIn("name-1-3-0", repr(shown.view()))
        for owner, uid in (("B", "1-0-0"), ("D", "1-3-0"), ("A", "unknown")):
            with self.assertRaises(ValueError):
                shown.resolve_face_up_effect(owner, uid, leaves_pile=True)
        down = shown.resolve_face_up_effect("A", "1-0-0", leaves_pile=False)
        self.assertTrue(down.view("A")["picked"])
        self.assertNotIn("name-1-0-0", repr(down.view()))
        left = down.resolve_face_up_effect("B", "1-1-0", leaves_pile=True)
        self.assertEqual(left.view("B")["picked"], ())
        self.assertEqual(left.view()["face_up"], (("C", "name-1-2-0"),))
        self.assertEqual(submit(left).view()["face_up"], left.view()["face_up"])
        end = finish(left)
        self.assertEqual(end.view()["face_up"], ())
        self.assertEqual(tuple(map(len, end.pools())), (6, 5, 6, 6))

    def test_last_reveal_blocks_pool_and_notes_survive_setup(self):
        state = self.open((("3-3-1", Instruction.REVEAL_PICK_NUMBER),))
        for _ in range(6):
            state = submit(state)
        builds = tuple(Build(s, (f"1-{i}-0",), ("snow",) * 38 + ("wastes",)) for i, s in enumerate(SEATS))
        with self.assertRaises(ValueError):
            state.prepare_conspiracy(Catalog(), builds)
        final = state.settle()
        plan = final.prepare_conspiracy(Catalog(), builds)
        self.assertEqual(plan.notes, (Note("A", "name-3-3-1", 2),))
        self.assertEqual(plan.setup.profile, Profile.CONSPIRACY_DRAFT)
        self.assertEqual(plan.libraries[0], ("name-1-0-0",) + ("Snow",) * 38 + ("Wastes",))
        self.assertEqual(len(plan.setup.command[0].remaining_sideboard), 5)
        self.assertIsNone(plan.setup.view("D")["command"][0]["sideboard"])
        for build in (
            replace(builds[0], main=("1-1-0",)),
            replace(builds[0], main=("1-0-0", "1-0-0")),
            replace(builds[0], basics=("snow",) * 38),
            replace(builds[0], basics=("other",) * 39),
            replace(builds[0], basics=("false",) * 39),
            replace(builds[0], basics=("unknown",) * 39),
            replace(builds[0], selected=("1-0-0",)),
        ):
            with self.assertRaises(ValueError):
                final.prepare_conspiracy(Catalog(), (build, *builds[1:]))
            self.assertEqual(plan, final.prepare_conspiracy(Catalog(), builds))

    def test_postdraft_exchange_or_decline_before_pool_lock(self):
        state = finish(self.open((("1-0-0", Instruction.FACE_UP_TRADE),)))
        self.assertEqual(state.view()["after"], ("A",))
        self.assertEqual(state.view()["face_up"], ())
        self.assertFalse(state.view()["complete"])
        with self.assertRaises(ValueError):
            state.pools()
        for actor, trade in (
            ("D", None), ("A", ("A", "1-0-0", "1-3-1")),
            ("A", ("B", "1-0-0", "1-2-0")), ("A", ("B", "1-2-0", "1-1-0")),
        ):
            with self.assertRaises(ValueError):
                state.resolve_trade(actor, "1-0-0", trade)
            self.assertEqual(state.view()["after"], ("A",))
        declined = state.resolve_trade("A", "1-0-0", None)
        self.assertEqual(declined.pools()[0][0].uid, "1-0-0")
        result = state.resolve_trade("A", "1-0-0", ("B", "1-0-0", "1-1-0"))
        self.assertTrue(result.view()["complete"])
        self.assertEqual(result.pools()[0][-1].uid, "1-1-0")
        self.assertEqual(result.pools()[1][-1].uid, "1-0-0")
        with self.assertRaises(ValueError):
            result.resolve_trade("A", "1-0-0", None)
