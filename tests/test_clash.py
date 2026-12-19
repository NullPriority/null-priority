"""CR 701.30 engine-level scenarios without adding a card to the allowlist."""

from copy import deepcopy
import unittest
from unittest.mock import Mock, patch

from common import load_assets, make_rules_fixture_session
from quorune.compiler.clash import compile_clash
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.model import GameState
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.clash import ClashInstruction, ClashRound
from quorune.rules.library_partition import commit_ordered_library_partition
from quorune.semantic_choices.clash import resolve_clash


class ClashTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assets = load_assets()
        cls.addClassCleanup(cls.assets[0].close)
        cls.prepared = {}

    def game(self):
        return make_rules_fixture_session(
            *self.assets, players=4, seed=301, prepared_rules_by_players=self.prepared,
        ).engine

    @staticmethod
    def clone(host):
        return CommanderEngine(
            host.card_db, GameState.from_dict(deepcopy(host.state.to_dict())), host.semantics,
        )

    @staticmethod
    def library(host, seat):
        return host.state.players[seat].zones["library"]

    def place(self, host, seat, name):
        card, = (c for c in host.state.cards.values() if c.owner == seat and c.printed_name == name)
        if card.zone == "hand":
            host.move_card(card.object_id, "library", log=False)
        self.assertEqual(card.zone, "library")
        commit_ordered_library_partition(self.library(host, seat), top_top_first=(card.object_id,))
        return card

    def empty(self, host, seat):
        for oid in tuple(self.library(host, seat)):
            host.move_card(oid, "hand", log=False)

    def pair(self, host, decide, opponent="B"):
        def select(actor, options):
            self.assertEqual((actor, options), ("D", ("A", "B")))
            return opponent

        # C is allied with D. A is eligible but unchosen.
        teams = Mock(spec=["members"])
        teams.members.return_value = ("C", "D")
        return resolve_clash(
            host, compile_clash("Clash with an opponent."), "D",
            opponents=("B", "C", "A"), teams=teams, choose_opponent=select, choose_bottom=decide,
        )

    def test_closed_instruction_and_opponent_scope(self):
        self.assertIs(compile_clash(" Clash. "), ClashInstruction.SOLO)
        self.assertIsNone(compile_clash("Clash of the Eikons"))
        self.assertIsNone(compile_clash("Clash with an opponent. If you win, draw a card."))
        host = self.game()
        before = authoritative_state_hash(host.state)
        for choice in ("C", "D", "Z", None, ("A", "B")):
            with self.subTest(choice=choice), self.assertRaises(GameRuleError):
                self.pair(host, self.fail, choice)
            self.assertEqual(authoritative_state_hash(host.state), before)

    def test_simultaneous_public_reveal_apnap_and_replay(self):
        base = self.game()
        first_id = self.place(base, "B", "Seedborn Muse").object_id
        second_id = self.place(base, "D", "Arcane Signet").object_id

        def play(answers):
            host = self.clone(base)
            first = host.state.cards[first_id]
            second = host.state.cards[second_id]
            before = {seat: list(self.library(host, seat)) for seat in host.seats}
            visibility = [(list(c.known_to), list(c.revealed_to)) for c in (first, second)]
            prompts = []
            start = len(host.state.events)

            def decide(prompt):
                self.assertEqual({s: self.library(host, s) for s in host.seats}, before)
                self.assertEqual(len(host.state.events), start + 1)
                event = host.state.events[-1]
                self.assertEqual(event.code, "clash.reveal")
                self.assertTrue({"A", "B", "C", "D", "spectator"} <= set(event.visibility))
                self.assertEqual([row["ref"] for row in event.details["cards"]], [first.ref, second.ref])
                self.assertEqual([(r.player, r.name, r.mana_value) for r in prompt.revealed],
                                 [("B", "Seedborn Muse", 5), ("D", "Arcane Signet", 2)])
                for seat in host.seats:
                    hidden = before[seat][-2 if seat in ("B", "D") else -1]
                    self.assertNotIn(host.state.cards[hidden].ref, str(event.details))
                projector = StateProjector(host.card_db, host.state)
                for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                    page = projector.event_page(viewer, after=event.event_id - 1)
                    projected, = page["events"]
                    self.assertIn("B revealed Seedborn Muse (5)", projected["summary"])
                    self.assertIn("D revealed Arcane Signet (2)", projected["summary"])
                    self.assertNotIn("details", projected)
                    for seat in ("A", "C"):
                        self.assertNotIn(host.state.cards[before[seat][-1]].ref, str(projected))
                prompts.append(prompt)
                return answers[prompt.player]

            result = self.pair(host, decide)
            self.assertEqual([p.player for p in prompts], ["B", "D"])
            self.assertEqual(prompts[0].earlier_choices, ())
            self.assertEqual(prompts[1].earlier_choices, (("B", True),))
            self.assertEqual(result.winner, "B")
            for seat, old in before.items():
                expected = old[-1:] + old[:-1] if seat in ("B", "D") else old
                self.assertEqual(self.library(host, seat), expected)
            self.assertEqual([(c.known_to, c.revealed_to) for c in (first, second)], visibility)
            return result, prompts, authoritative_state_hash(host.state)

        original = play({"B": True, "D": True})
        self.assertEqual(play(dict(original[0].placements)), original)

    def test_tied_fives_and_decline(self):
        host = self.game()
        self.place(host, "B", "Seedborn Muse")
        second = self.place(host, "D", "Seedborn Muse")
        old = list(self.library(host, "B"))
        result = self.pair(host, lambda prompt: prompt.player == "D")
        self.assertEqual([r.mana_value for r in result.revealed], [5, 5])
        self.assertIsNone(result.winner)
        self.assertEqual(self.library(host, "B"), old)
        self.assertEqual(self.library(host, "D")[0], second.object_id)

    def test_empty_library_is_absent_even_against_zero(self):
        host = self.game()
        self.empty(host, "B")
        self.place(host, "D", "Island")
        result = self.pair(host, lambda prompt: False)
        self.assertEqual(result.participants, ("B", "D"))
        self.assertEqual(result.placements, (("D", False),))
        self.assertEqual(result.revealed[0].mana_value, 0)
        self.assertEqual(result.winner, "D")
        self.empty(host, "D")
        start = len(host.state.events)
        result = self.pair(host, self.fail)
        self.assertEqual(result.revealed, ())
        self.assertIsNone(result.winner)
        self.assertEqual([e.code for e in host.state.events[start:]], ["clash.result"])

    def test_solo_uses_same_placement(self):
        host = self.game()
        old = list(self.library(host, "A"))
        result = resolve_clash(host, compile_clash("Clash."), "A", choose_bottom=lambda p: True)
        self.assertEqual(result.placements, (("A", True),))
        self.assertEqual(self.library(host, "A"), old[-1:] + old[:-1])

    def test_stale_top_and_incarnation_rollback(self):
        host = self.game()
        before = authoritative_state_hash(host.state)
        for change in ("order", "incarnation", "invalid"):
            def decide(prompt):
                if prompt.player == "D":
                    library = self.library(host, "B")
                    if change == "order":
                        library.reverse()
                    elif change == "incarnation":
                        host.state.cards[library[-1]].zone_change_counter += 1
                    else:
                        return 1
                return True

            with self.subTest(change=change), self.assertRaises(GameRuleError):
                self.pair(host, decide)
            self.assertEqual(authoritative_state_hash(host.state), before)

    def test_fault_after_batch_rolls_back_events_and_orders(self):
        host = self.game()
        before = authoritative_state_hash(host.state)
        original = host._log

        def fail_result(actor, code, *args, **kwargs):
            if code == "clash.result":
                raise RuntimeError("result unavailable")
            return original(actor, code, *args, **kwargs)

        with patch.object(host, "_log", side_effect=fail_result):
            with self.assertRaisesRegex(RuntimeError, "result unavailable"):
                self.pair(host, lambda prompt: True)
        self.assertEqual(authoritative_state_hash(host.state), before)

    def test_no_out_of_turn_or_incomplete_commit(self):
        host = self.game()
        current = ClashRound.begin(host, "D", "B")
        with self.assertRaises(GameRuleError):
            current.decide("D", True)
        with self.assertRaises(GameRuleError):
            current.decide("B", False).commit(host)

    def test_invalid_mana_values_never_become_zero(self):
        host = self.game()
        before = authoritative_state_hash(host.state)
        for value in (None, True, -1, float("nan"), float("inf")):
            with self.subTest(value=value), patch.object(
                host, "_effective_card_data", return_value={"mana_value": value},
            ):
                with self.assertRaisesRegex(GameRuleError, "mana value"):
                    self.pair(host, self.fail)
            self.assertEqual(authoritative_state_hash(host.state), before)

    def test_new_top_in_initially_empty_library_aborts_round(self):
        host = self.game()
        self.empty(host, "B")
        before = authoritative_state_hash(host.state)

        def introduce_top(prompt):
            self.assertEqual(prompt.player, "D")
            host.move_card(host.state.players["B"].zones["hand"][-1], "library", log=False)
            return True

        with self.assertRaisesRegex(GameRuleError, "Game changed during clash placement"):
            self.pair(host, introduce_top)
        self.assertEqual(authoritative_state_hash(host.state), before)

    @staticmethod
    def configure_clash(host, **changes):
        from dataclasses import replace

        host.state.config = replace(host.state.config, **changes)

    def test_opposition_comes_from_live_giant_pairs(self):
        host = self.game()
        self.configure_clash(
            host, format_name="two_headed_giant",
            giant_teams={"A": "x", "B": "x", "C": "y", "D": "y"},
        )
        before = authoritative_state_hash(host.state)
        # An external scope can remove an opponent but cannot add an ally.
        teams = Mock(spec=["members"])
        teams.members.return_value = ("D",)
        with self.assertRaises(GameRuleError):
            resolve_clash(
                host, "Clash with an opponent.", "D", opponents=("C", "B"),
                teams=teams, choose_opponent=lambda *_: "C", choose_bottom=self.fail,
            )
        with self.assertRaises(GameRuleError):
            ClashRound.begin(host, "D", "C")
        self.assertEqual(authoritative_state_hash(host.state), before)

        def select(actor, options):
            self.assertEqual((actor, options), ("D", ("A", "B")))
            return "A"

        result = resolve_clash(
            host, "Clash with an opponent.", "D",
            choose_opponent=select, choose_bottom=lambda prompt: False,
        )
        self.assertEqual(result.participants, ("A", "D"))
        self.assertEqual(result.actor, "D")

    def test_ordinary_archenemy_opposition_is_not_life_membership(self):
        host = self.game()
        self.configure_clash(host, format_name="archenemy", archenemy_seat="B")
        # Exercise the shared ledger contract even on the older implementation
        # that only supports Giant pairs.
        ledger = Mock(spec=["members", "are_opponents"])
        ledger.members.side_effect = lambda player: (player,)
        ledger.are_opponents.side_effect = lambda a, b: (a == "B") != (b == "B")

        def select(actor, options):
            self.assertEqual((actor, options), ("D", ("B",)))
            return "B"

        with patch("quorune.rules.clash.TeamLedger.read", return_value=ledger):
            result = resolve_clash(
                host, "Clash with an opponent.", "D",
                choose_opponent=select, choose_bottom=lambda prompt: False,
            )
        self.assertEqual(result.participants, ("B", "D"))
        ledger.members.assert_not_called()

    def test_live_round_replays_with_same_reveals_orders_and_events(self):
        host = self.game()
        self.place(host, "B", "Arcane Signet")
        self.place(host, "D", "Seedborn Muse")
        other = self.clone(host)
        result = resolve_clash(
            host, "  Clash with an opponent.  ", "D",
            choose_opponent=lambda *_: "B", choose_bottom=lambda p: p.player == "D",
        )
        self.assertEqual(result.placements, (("B", False), ("D", True)))
        self.assertEqual(result.winner, "D")
        self.assertEqual(resolve_clash(
            other, ClashInstruction.WITH_OPPONENT, "D", replay=result,
        ), result)
        self.assertEqual(authoritative_state_hash(other.state), authoritative_state_hash(host.state))
        for seat in host.seats:
            self.assertEqual(self.library(other, seat), self.library(host, seat))

    def test_replay_rejects_stale_or_wrong_authority_before_commit(self):
        from dataclasses import replace

        result = self.pair(self.game(), lambda prompt: True)
        host = self.game()
        before = authoritative_state_hash(host.state)
        for actor, replay in (
            ("B", result),
            ("D", replace(result, placements=result.placements[::-1])),
            ("D", replace(result, placements=result.placements[:1])),
            ("D", replace(result, placements=(("B", True), ("D", 1)))),
            ("D", replace(result, revealed=result.revealed[::-1])),
            ("D", replace(result, placements=(("B", False), ("D",)))),
            ("D", replace(result, placements=None)),
        ):
            with self.subTest(actor=actor, replay=replay), self.assertRaises(GameRuleError):
                resolve_clash(host, "Clash with an opponent.", actor, replay=replay)
            self.assertEqual(authoritative_state_hash(host.state), before)

        with self.assertRaises(GameRuleError):
            resolve_clash(host, "Clash with an opponent.", "D", replay=result, opponents=("A",))
        with self.assertRaises(GameRuleError):
            resolve_clash(host, "Clash with an opponent.", "D", replay=result, choose_bottom=self.fail)
        self.assertEqual(authoritative_state_hash(host.state), before)

        self.library(host, "D").reverse()
        stale = authoritative_state_hash(host.state)
        with self.assertRaises(GameRuleError):
            resolve_clash(host, "Clash with an opponent.", "D", replay=result)
        self.assertEqual(authoritative_state_hash(host.state), stale)

    def test_same_ref_changed_characteristics_abort_before_second_choice(self):
        host = self.game()
        before = authoritative_state_hash(host.state)
        original = host._effective_card_data
        seen = []

        def decide(prompt):
            seen.append(prompt.player)
            return True

        def effective(card):
            data = original(card)
            if seen:
                return {**data, "mana_value": data["mana_value"] + 1}
            return data

        with patch.object(host, "_effective_card_data", side_effect=effective):
            with self.assertRaisesRegex(GameRuleError, "characteristics changed"):
                self.pair(host, decide)
        self.assertEqual(seen, ["B"])
        self.assertEqual(authoritative_state_hash(host.state), before)

    def test_empty_solo_replays_without_revealing_or_prompting(self):
        host = self.game()
        self.empty(host, "A")
        start = len(host.state.events)
        result = resolve_clash(host, "Clash.", "A", choose_bottom=self.fail)
        self.assertIsNone(result.winner)
        self.assertEqual(result.placements, ())
        self.assertEqual(resolve_clash(host, "Clash.", "A", replay=result), result)
        self.assertEqual([e.code for e in host.state.events[start:]], ["clash.result"] * 2)
        with self.assertRaises(GameRuleError):
            resolve_clash(host, "Clash. Draw a card.", "A", replay=result)

    def test_team_change_during_placement_aborts_before_any_library_moves(self):
        host = self.game()
        self.configure_clash(
            host, format_name="two_headed_giant",
            giant_teams={"A": "x", "B": "x", "C": "y", "D": "y"},
        )
        before = {seat: list(self.library(host, seat)) for seat in host.seats}
        events = len(host.state.events)
        answers = []

        def change_team(prompt):
            answers.append(prompt.player)
            host.state.config.giant_teams = {"A": "x", "C": "x", "B": "y", "D": "y"}
            return True

        with self.assertRaisesRegex(GameRuleError, "Game changed during clash placement"):
            resolve_clash(
                host, "Clash with an opponent.", "D",
                choose_opponent=lambda *_: "B", choose_bottom=change_team,
            )
        self.assertEqual(answers, ["B"])
        self.assertEqual({seat: self.library(host, seat) for seat in host.seats}, before)
        self.assertEqual(len(host.state.events), events)

    def test_invalid_giant_configuration_never_offers_fallback_seats(self):
        host = self.game()
        self.configure_clash(
            host, format_name="two_headed_giant",
            giant_teams={"A": "x", "B": "x", "D": "y"},
        )
        with self.assertRaisesRegex(GameRuleError, "team configuration"):
            resolve_clash(
                host, "Clash with an opponent.", "D", choose_opponent=self.fail,
                choose_bottom=self.fail,
            )

    def test_no_eligible_opponent_cannot_fall_back_to_solo(self):
        host = self.game()
        teams = Mock(spec=["members"])
        teams.members.return_value = ("C", "D")
        before = authoritative_state_hash(host.state)
        for invalid in ((), ("C",), ("A", "A"), ("D",), ("Z",), "AB"):
            with self.subTest(invalid=invalid), self.assertRaises(GameRuleError):
                resolve_clash(
                    host, ClashInstruction.WITH_OPPONENT, "D",
                    opponents=invalid, teams=teams, choose_opponent=lambda *_: self.fail(),
                    choose_bottom=self.fail,
                )
            self.assertEqual(authoritative_state_hash(host.state), before)
