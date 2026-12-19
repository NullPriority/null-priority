import unittest
from contextlib import nullcontext
from dataclasses import replace
from unittest.mock import patch

from common import load_assets, keep_all
from quorune.commander import commander_designation_id
from quorune.deck import CommanderColorDeclaration, DeckDefinition, DeckEntry
from quorune.designated_construction import IdentitySnapshot
from quorune.draft import CommanderBuild, Product
from quorune.life_state import LifeChange, commit_life_changes, plan_life_changes
from quorune.rules.variant_setup import PhysicalCopy, SealedPack, prepare_draft
from quorune.schemes import SchemeText
from quorune.session import ArchenemyCommanderPreparation, CommanderSession, PlanechasePreparation, SemanticRegistry
from quorune.state_based_actions import player_loss_seats
from quorune.variant_setup import Card, Kind, Profile, Seat
from tests import test_impl248_20 as fixtures
from tests.test_draft import SEATS, boosters, finish
from tests.test_impl242_33 import schemes


class Host(unittest.TestCase):
    def setUp(self):
        self.db = db = fixtures.DraftConstructionTests()
        db.setUp()
        db.pinned_reads = nullcontext
        db.cards["Wastes"] = replace(db.cards["Spell"], name="Wastes", oracle_id="wastes",
                                     type_line="Basic Land")
        db.by_oracle_id = lambda key: db.cards[key.title()]
        self.rounds = tuple(tuple(SealedPack(pack.uid, tuple(
            PhysicalCopy(c.uid, "lead") for c in pack.cards
        )) for pack in row) for row in boosters(Profile.COMMANDER, 2))
        self.plain = dict.fromkeys("ABC", DeckDefinition("Deck", [DeckEntry("Wastes", 60)], []))

    def test_manifest(self):
        draft = finish(prepare_draft(self.db, Profile.COMMANDER, SEATS, self.rounds, seed=9))
        builds = tuple(CommanderBuild(s, DeckDefinition(s, [
            DeckEntry("Lead", board="commander"), DeckEntry("Wastes", 59),
        ], []), basics=("wastes",) * 59) for s in SEATS)

        def start(rounds):
            with patch("quorune.session._compile_session_rules", return_value=SemanticRegistry()):
                return CommanderSession.create_private_commander_draft(
                    self.db, draft, builds, sealed_rounds=rounds,
                ).state

        first, again = start(self.rounds), start(self.rounds)
        for seat in SEATS:
            def hand(state):
                return [state.cards[k].ref for k in state.players[seat].zones["hand"]]
            self.assertEqual(len(hand(first)), 7)
            self.assertEqual(hand(first), hand(again))
            self.assertEqual(len(first.players[seat].zones["command"]), 1)
        with self.assertRaisesRegex(ValueError, "sealed manifest"):
            start(tuple(tuple(replace(p, product=Product.COMMANDER_MASTERS) for p in row)
                        for row in self.rounds))

    def test_dual(self):
        name = "The Prismatic Piper"
        leader = self.db.cards[name] = replace(
            self.db.cards["Lead"], name=name, oracle_id="piper",
            oracle_text="If this is your commander, choose a color before the game begins.",
        )
        rounds = tuple(tuple(replace(p, product=Product.COMMANDER_MASTERS)
                             for p in row) for row in self.rounds)
        draft = finish(prepare_draft(self.db, Profile.COMMANDER, SEATS, rounds, seed=9))

        def build(seat):
            colors = tuple(CommanderColorDeclaration(
                IdentitySnapshot.declare(leader, commander_designation_id(seat, n), color), color,
            ) for n, color in enumerate("UR", 1))
            return CommanderBuild(seat, DeckDefinition(seat, [
                DeckEntry(name, 2, board="commander"), DeckEntry("Wastes", 58),
            ], []), (name, name), ("wastes",) * 58, colors)

        builds = tuple(map(build, SEATS))
        self.assertEqual(draft.prepare_commander(self.db, builds), draft.prepare_commander())
        colors = builds[0].preview_declarations
        for bad in (colors[::-1], colors[:1], builds[1].preview_declarations):
            with self.assertRaises(ValueError):
                draft.prepare_commander(self.db, (replace(builds[0], preview_declarations=bad), *builds[1:]))
        with self.assertRaisesRegex(ValueError, "Preview declarations"):
            draft.start_commander_review(self.db, builds)

    def open_game(self, profile, decks, *, missing=False):
        role = None if profile is Profile.RUMBLE else "B"
        seats = tuple(Seat(s, schemes(s, commander=profile is Profile.ARCHENEMY_COMMANDER)
                           if role in (None, s) else ()) for s in decks)
        catalog = {card.uid: SchemeText(False, ()) for seat in seats for card in seat.supplement}
        if missing:
            catalog.popitem()
        with patch("quorune.session._compile_session_rules", return_value=SemanticRegistry()):
            return ArchenemyCommanderPreparation.open_engine(
                self.db, decks, seats, seed=11, profile=profile, archenemy=role, catalog=catalog,
            )

    def test_repair278_host_Host_scheme(self):
        for profile in (Profile.ARCHENEMY, Profile.RUMBLE):
            host = self.open_game(profile, self.plain)
            plan = host.schemes.plan
            self.assertEqual(plan, self.open_game(profile, self.plain).schemes.plan)
            self.assertEqual(tuple(host.state.turn_order), plan.turn_order)
            self.assertEqual(plan.villains, ("B",) if profile is Profile.ARCHENEMY else tuple("ABC"))
            if profile is Profile.ARCHENEMY:
                self.assertEqual(plan.first, "B")
            for seat, p in host.state.players.items():
                self.assertEqual(p.life, 40 if seat in plan.villains else 20)
                self.assertEqual(len(p.zones["hand"]), 7)
                self.assertNotIn("scheme-0", repr(host.scheme_view(seat)))
            with self.assertRaises(ValueError):
                self.open_game(profile, self.plain, missing=True)

    def test_overlay(self):
        self.db, first, second = load_assets()
        self.addCleanup(self.db.close)
        host = self.open_game(Profile.ARCHENEMY_COMMANDER, {"A": first, "B": second, "C": first})
        self.assertTrue(all(host.state.commander_oracle_ids.values()))
        self.assertEqual(host.state.turn_order, list("BCA"))
        self.assertTrue(all(p.life == 60 for p in host.state.players.values()))
        with self.assertRaisesRegex(RuntimeError, "rollback"):
            with host.transaction():
                commit_life_changes(host, plan_life_changes(host, (LifeChange("A", -3),)))
                self.assertEqual([host.state.players[s].life for s in "ABC"], [57, 60, 57])
                for seat in "ABC":
                    p = host.state.players[seat]
                    p.poison = 9
                    self.assertFalse(set(player_loss_seats(host.state, host.active_seats)))
                    p.poison = 10
                    self.assertEqual(set(player_loss_seats(host.state, host.active_seats)), {seat})
                    p.poison = 0
                raise RuntimeError("rollback")
        self.assertTrue(all(p.life == 60 for p in host.state.players.values()))

    def test_planar(self):
        seats = tuple(Seat(s, tuple(Card(s+str(i), str(i), Kind.PLANE, True)
                                    for i in range(10))) for s in self.plain)
        with patch("quorune.session._compile_session_rules", return_value=SemanticRegistry()):
            host = PlanechasePreparation.open_engine(
                self.db, self.plain, seats, seed=4, die=("planeswalker", "chaos") + ("blank",) * 4,
            )
        self.assertIsNone(host.state.planar_table)
        keep_all(CommanderSession._from_opening(self.db, self.plain, host))
        self.assertIsNotNone(host.state.planar_table)
