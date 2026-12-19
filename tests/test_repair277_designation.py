import unittest
from contextlib import nullcontext
from dataclasses import replace

from quorune.commander import commander_designation_id
from quorune.deck import CommanderColorDeclaration, DeckDefinition, DeckEntry
from quorune.designated_construction import IdentitySnapshot
from quorune.draft import Build, CommanderBuild, DraftSession, Instruction, Product
from quorune.model import CardInstance, GameConfig, GameState, PlayerState
from quorune.rules.variant_setup import PhysicalCopy, SealedPack, prepare_draft
from quorune.variant_setup import Profile
from tests import test_impl248_20 as construction
from tests.test_draft import Catalog, SEATS, boosters, finish, submit


class Designation(unittest.TestCase):
    def test_repair277_designation_Designation_preview(self):
        db = construction.DraftConstructionTests()
        db.setUp()
        db.pinned_reads = nullcontext
        db.cards["Wastes"] = replace(db.cards["Spell"], name="Wastes",
                                     oracle_id="wastes", type_line="Basic Land")
        db.by_oracle_id = lambda key: db.cards[key.title()]
        rounds = tuple(tuple(SealedPack(pack.uid, tuple(
            PhysicalCopy(c.uid, "mate") for c in pack.cards
        )) for pack in row) for row in boosters(Profile.COMMANDER, 2))
        for product, name in ((None, "The Prismatic Piper"), (Product.BALDURS_GATE, "Faceless One")):
            packs = tuple(tuple(replace(pack, product=product) for pack in row) for row in rounds)
            draft = finish(prepare_draft(db, Profile.COMMANDER, SEATS, packs, seed=13))
            self.assertEqual(draft.rounds[0][0].product, product or Product.COMMANDER_LEGENDS)
            leader = db.cards[name] = replace(
                db.cards["Lead"], name=name, oracle_id=name,
                oracle_text="If this is your commander, choose a color before the game begins.",
            )

            def build(actor, color):
                binding = IdentitySnapshot.declare(leader, commander_designation_id(actor, 1), color)
                deck = DeckDefinition(actor, [
                    DeckEntry(name, board="commander"), DeckEntry("Mate"), DeckEntry("Wastes", 58),
                ], [], color_declaration=CommanderColorDeclaration(binding, color))
                return CommanderBuild(actor, deck, (name,), ("wastes",) * 58)

            builds = tuple(build(s, "U") for s in SEATS)
            self.assertEqual(draft.prepare_commander(db, builds), draft.prepare_commander())
            for bad in (build("A", "R"), replace(builds[0], deck=builds[1].deck),
                        replace(builds[0], additions=())):
                with self.assertRaises(ValueError):
                    draft.prepare_commander(db, (bad, *builds[1:]))
            with self.assertRaisesRegex(ValueError, "pregame commander color"):
                draft.start_commander_review(db, builds)

    def test_repair277_designation_Designation_mixed(self):
        profile = Profile.CONSPIRACY_DRAFT
        draft = DraftSession.open(profile, SEATS, boosters(profile, 4), seed=13, instructions=(
            ("1-0-0", Instruction.FACE_UP), ("1-3-1", Instruction.FACE_UP),
            ("1-2-2", Instruction.REVEAL_PICK_NUMBER),
        ))
        pending = submit(submit(submit(draft)))
        actions = (("A", "1-0-0", False), ("A", "1-3-1", True))
        with self.assertRaises(ValueError):
            pending.settle(face_up_outcomes=actions + actions)
        self.assertEqual(len(pending.face_up), 2)
        done = finish(pending.settle(face_up_outcomes=actions))
        self.assertEqual(done.notes[0].number, 3)
        self.assertEqual(done.note_sources, ("1-2-2",))
        self.assertNotIn("note_sources", done.view())
        self.assertEqual(len(done.pools()[0]), 11)
        self.assertEqual(done.pools(), finish(pending.settle(face_up_outcomes=actions[::-1])).pools())

    def test_repair277_designation_Designation_open(self):
        profile = Profile.CONSPIRACY_DRAFT
        draft = finish(DraftSession.open(profile, SEATS, boosters(profile, 2), seed=13))
        builds = tuple(Build(s, (), ("wastes",) * 40) for s in SEATS)

        def opener(plan, sources):
            players = {s: PlayerState(s, s, life=20) for s in SEATS}
            cards = {}
            for s in SEATS:
                for i in range(40):
                    uid = f"{s}{i}"
                    zone = "hand" if i < 7 else "library"
                    players[s].zones[zone].append(uid)
                    cards[uid] = CardInstance(uid, uid, "wastes", "Wastes", s, s, zone)
            config = GameConfig(format_name=profile.value, starting_life=20, seed=13)
            state = GameState("draft", config, players, cards, {}, {}, list(plan.setup.turn_order),
                              None, None, started=True)
            if issue == "extra":
                cards["extra"] = replace(cards["A0"], object_id="extra", ref="extra")
            if issue == "alias":
                players["C"].zones["graveyard"].append("A0")
            if issue == "control":
                cards["A0"].controller = "D"
            return state

        for issue in ("extra", "alias", "control"):
            with self.assertRaises(ValueError):
                draft.start_conspiracy_review(Catalog(), builds, (), shuffle_and_open=opener)
        issue = None
        table = draft.start_conspiracy_review(Catalog(), builds, (), shuffle_and_open=opener)
        self.assertTrue(table.started)
        self.assertNotIn("Wastes", str(table.view()))

    def test_repair277_designation_Designation_color(self):
        profile = Profile.CONSPIRACY_DRAFT
        pending = submit(DraftSession.open(profile, SEATS, boosters(profile, 2), seed=7,
                                           instructions=(("1-0-0", Instruction.REVEAL_COLOR),)))
        for choices in ((), (("1-0-0", "C"),), (("1-0-1", "B"),)):
            with self.assertRaises(ValueError):
                pending.settle(colors=choices)
        draft = finish(pending.settle(colors=(("1-0-0", "B"),)))
        self.assertEqual(draft.view()["notes"][0].color, "B")
        plan = draft.prepare_conspiracy(Catalog(), tuple(Build(s, (), ("wastes",) * 40) for s in SEATS))
        self.assertEqual(plan.seal(()).view()["draft_notes"], draft.notes)
        with self.assertRaises(ValueError):
            replace(draft, notes=()).pools()

    def test_repair277_designation_Designation_limited(self):
        from quorune.conspiracies import ConspiracyPlacement
        from quorune.command_sources import Ability
        from quorune.variant_setup import Card, Kind, Seat

        card = Card("source", "Plan", Kind.CONSPIRACY)
        seats = (Seat("A", sideboard=(card,), selected=("source",)), Seat("B"))
        game = ConspiracyPlacement.place(seats, 3, profile=Profile.LIMITED).seal(())
        for ability in (Ability.STATIC, Ability.TRIGGERED):
            self.assertEqual([source.card for source in game.sources(ability)], [card])
        with self.assertRaises(ValueError):
            ConspiracyPlacement.place(seats, 3, profile=Profile.CONSTRUCTED)

    def test_repair277_designation_Designation_slots(self):
        from quorune.deck import CommanderDeckInventory

        db = construction.DraftConstructionTests()
        db.setUp()
        CommanderDeckInventory.resolve(db, db.deck)
        db.cards["Spell"] = replace(db.cards["Spell"], type_line="Conspiracy")
        with self.assertRaises(ValueError):
            CommanderDeckInventory.resolve(db, db.deck)
