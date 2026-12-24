"""First-turn and free-for-all witnesses through existing private engine hosts."""
import scenario_protocol_fixture as scenario
import unittest
from dataclasses import replace

from common import load_assets
from inherited_composition_fixture import InheritedNativeFixture
import test_source_attack_alone as native
from test_impl242_33 import schemes
from quorune.errors import GameRuleError
from quorune.model import GameConfig, GameState, PlayerState
from quorune.record import authoritative_state_hash
from quorune.schemes import SchemeEngine, SchemeText
from quorune.session import ArchenemyCommanderPreparation, CommanderSession
from quorune.team import TeamLedger
from quorune.variant_setup import Profile, Seat, VariantSetup


class FirstTurnTests(unittest.TestCase):
    def test_nonfirst_archenemy_starts_both_variants(self):
        db, one, two = load_assets()
        self.addCleanup(db.close)
        decks = {"A": one, "B": two, "C": one, "D": two}

        def play(profile, role):
            overlay = profile is Profile.ARCHENEMY_COMMANDER
            seats = tuple(Seat(n, schemes(n, commander=overlay) if n == role else ())
                          for n in decks)
            if overlay:
                prepared = ArchenemyCommanderPreparation.prepare(
                    db, decks, seats, archenemy=role, seed=10301,
                )
                plan = prepared.plan
                state = prepared.commander
                state.config = replace(state.config, format_name=profile.value, archenemy_seat=role)
            else:
                plan = VariantSetup.resolve(profile, seats, 10301, archenemy=role)
                state = GameState(
                    "first-turn", GameConfig(format_name=profile.value, archenemy_seat=role, seed=10301),
                    {n: PlayerState(n, n, life=40 if n == role else 20) for n in decks},
                    {}, {}, {}, list(plan.turn_order), None, None,
                )
            catalog = {c.uid: SchemeText(False, ()) for z in plan.command for c in z.deck}
            for player in state.players.values():
                player.mulligan_status = "kept"
            host = SchemeEngine(db, state, plan=plan, catalog=catalog)
            # Enter at the post-opening boundary. No random first-seat choice is allowed.
            host.turn_steps.start_first_turn()
            self.assertEqual(role, state.current_turn.player)
            self.assertEqual(role, state.active_player)
            self.assertFalse(state.current_turn.extra)
            self.assertEqual({n: int(n == role) for n in decks},
                             {n: p.turns_begun for n, p in state.players.items()})
            before = authoritative_state_hash(state)
            with self.assertRaises(GameRuleError):
                host.turn_steps.start_first_turn()
            self.assertEqual(before, authoritative_state_hash(state))
            return plan, state.current_turn, state.turn_order

        for profile in (Profile.ARCHENEMY, Profile.ARCHENEMY_COMMANDER):
            for role in ("C", "D"):
                with self.subTest(profile=profile, role=role):
                    self.assertEqual(play(profile, role), play(profile, role))


class CommanderTableTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(native.SourceAttackAloneNativeTests.setUpClass.__func__)

    def test_default_duel_and_opponents(self):
        game = CommanderSession.create(
            self.db, {"A": self.deck, "B": self.deck}, first_player="B", seed=90302,
        )
        self.assertEqual(["B", "A"], game.state.turn_order)
        ledger = TeamLedger.read(game.state)
        self.assertTrue(ledger.are_opponents("B", "A"))
        self.assertFalse(ledger.are_opponents("B", "B"))

    def test_every_other_seat_can_be_attacked_together(self):
        game = self.session(90303)
        ledger = TeamLedger.read(game.state)
        self.assertEqual(list("ABCD"), game.state.turn_order)
        for first in "ABCD":
            for second in "ABCD":
                self.assertEqual(first != second, ledger.are_opponents(first, second))
        bears = [self.add(game.engine, "Grizzly Bears", ref="bear-" + seat) for seat in "BCD"]
        self.add(game.engine, "Fervor")
        scenario.prepare_checkpoint(self, game)
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "combat.attackers")
        assignments = list(zip(bears, "BCD", strict=True))
        before = authoritative_state_hash(game.state)
        illegal = {card.ref: seat for card, seat in assignments}
        illegal[bears[-1].ref] = "A"
        result = game.act("pilot:A", {"action_id": "attack", "attackers": illegal})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.attack(game, assignments)
        expected = {card.object_id: seat for card, seat in assignments}
        self.assertEqual(expected, game.state.combat.attackers)
        game = self.replay(game, load=True)
        self.assertEqual(expected, game.state.combat.attackers)
        life = {n: p.life for n, p in game.state.players.items()}
        self.until(game, lambda s: s.state.players["C"].life < life["C"])
        self.assertEqual({"A": 0, "B": 2, "C": 2, "D": 2},
                         {n: life[n] - p.life for n, p in game.state.players.items()})
        self.replay(game, load=True)
