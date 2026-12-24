from contextlib import nullcontext
from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.draft import Build, Instruction, Pick, Product
from quorune.hidden_agenda import SecretNameCommitment
from quorune.rules.variant_setup import DraftProgram, PhysicalCopy, SealedPack, prepare_draft
from quorune.variant_setup import Profile


SEATS = ("east", "south", "west", "north")
REVEAL = "Reveal this as you draft it and note its pick number."


class DraftCatalog:
    def pinned_reads(self):
        return nullcontext()

    def by_oracle_id(self, oracle_id):
        name, type_line, keywords, text = {
            "ordinary": ("Bird", "Creature — Bird", (), "Flying"),
            "note": ("Signal", "Instant", (), REVEAL),
            "secret": ("Secret", "Conspiracy", ("Hidden agenda",), "Hidden agenda"),
            "land": ("Plains", "Basic Land — Plains", (), ""),
        }[oracle_id]
        return SimpleNamespace(
            oracle_id=oracle_id, type_line=type_line, oracle_text=text, keywords=keywords,
            name=name, layout="normal",
        )


def manifest(first="ordinary", second="ordinary"):
    def make_pack(r, i):
        uid = f"{r}-{i}"
        ids = (first, second) if i == 0 and r == 1 else ("ordinary", "ordinary")
        return SealedPack(uid, tuple(PhysicalCopy(f"{uid}-{n}", key) for n, key in enumerate(ids)))

    return tuple(tuple(make_pack(r, i) for i in range(4)) for r in range(1, 4))


def run_draft(session):
    while session.packs:
        for seat in SEATS:
            view = session.view(seat)
            width = 2 if session.profile is Profile.COMMANDER else 1
            cards = tuple(uid for uid, _ in view["cards"][:width])
            session = session.pick(Pick(seat, view["pack"], view["step"], cards))
        if session.revealed:
            session = session.settle()
    return session


class SealedSetupTests(unittest.TestCase):
    def test_catalog_dispatch_defaults_and_strict_product_scope(self):
        rows = manifest()
        for profile, product in (
            (Profile.COMMANDER, Product.COMMANDER_LEGENDS),
            (Profile.CONSPIRACY_DRAFT, Product.CONSPIRACY),
        ):
            session = prepare_draft(DraftCatalog(), profile, SEATS, rows, seed=7)
            self.assertIs(session.packs[0].product, product)
            self.assertEqual(session.instructions, ())
            self.assertEqual(tuple(map(len, run_draft(session).pools())), (6,) * 4)
        mixed = ((replace(rows[0][0], product=Product.TAKE_THE_CROWN), *rows[0][1:]), *rows[1:])
        session = prepare_draft(DraftCatalog(), Profile.CONSPIRACY_DRAFT, SEATS, mixed, seed=7)
        self.assertIs(session.packs[0].product, Product.TAKE_THE_CROWN)
        for profile, bad in (
            (Profile.COMMANDER, mixed), (Profile.CONSTRUCTED, rows),
            (Profile.COMMANDER, manifest("secret")), (Profile.CONSPIRACY_DRAFT, manifest("unknown")),
        ):
            with self.assertRaises(ValueError):
                prepare_draft(DraftCatalog(), profile, SEATS, bad, seed=7)

    def test_program_binding_and_hidden_placement_share_the_finished_pool(self):
        program = DraftProgram("note", REVEAL, Instruction.REVEAL_PICK_NUMBER)
        rows = manifest("note", "secret")
        database = DraftCatalog()
        for programs in (
            (), (replace(program, text="obsolete"),), (program, program),
            (program, DraftProgram("ordinary", "Flying", Instruction.FACE_UP)),
        ):
            with self.assertRaises(ValueError):
                prepare_draft(database, Profile.CONSPIRACY_DRAFT, SEATS, rows, seed=2, programs=programs)

        def prepare():
            session = prepare_draft(
                database, Profile.CONSPIRACY_DRAFT, SEATS, rows, seed=2, programs=(program,),
            )
            self.assertEqual(session.instructions, (("1-0-0", Instruction.REVEAL_PICK_NUMBER),))
            end = run_draft(session)
            # The second card in seat zero's first pack passes left to seat one.
            builds = tuple(
                Build(seat, (), ("land",) * 40, ("1-0-1",) if i == 1 else ())
                for i, seat in enumerate(SEATS)
            )
            with self.assertRaises(ValueError):
                end.prepare_conspiracy(database, (replace(builds[0], selected=("1-0-1",)), *builds[1:]))
            with self.assertRaises(ValueError):
                end.prepare_conspiracy(database, (
                    builds[0], replace(builds[1], main=("1-0-1",), selected=()), *builds[2:],
                ))
            return end.prepare_conspiracy(database, builds)

        plan = prepare()
        self.assertEqual(plan.notes[0].number, 1)
        self.assertEqual(plan.notes[0].owner, "east")
        self.assertEqual(plan.setup.view()["command"][1]["placed"], (None,))
        self.assertEqual(plan.setup.view("south")["command"][1]["placed"], ("Secret",))
        with self.assertRaises(ValueError):
            plan.seal(())
        choices = (SecretNameCommitment("1-0-1", "entry-1", "ability-1", "south", ("Bird",)),)
        game = plan.seal(choices)
        self.assertFalse(game.started)
        self.assertEqual(game.view()["draft_notes"], plan.notes)
        self.assertEqual(game.view(), prepare().seal(choices).view())
        self.assertNotIn("Bird", repr(game.view("east")["agendas"]))
        self.assertIn("Bird", repr(game.view("south")["agendas"]))
