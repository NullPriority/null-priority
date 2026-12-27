"""CR 701.30 engine-level scenarios and declared-defender trigger scenarios."""

from copy import deepcopy
from dataclasses import replace
import json
import unittest
import scenario_protocol_fixture as scenario
from inherited_composition_fixture import InheritedNativeFixture
from common import resolve_pinned_card_db
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.clash import (
    CLASH_CAPABILITY, ClashOutcome, clash_runtime_dependencies, clash_win_instructions,
    declared_clash_defender, defender_clash_effect, validate_defender_clash,
)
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


class ClashTests(InheritedNativeFixture, unittest.TestCase):
    name = "Marvo, Deep Operative"
    oracle = "317ab0b3-1163-4893-a881-4c397feb213d"

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    @classmethod
    def setUpClass(cls):
        cls.assets = load_assets()
        cls.addClassCleanup(cls.assets[0].close)
        cls.prepared = {}
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Clash", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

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

    def test_committed_opposing_win_is_delivered_once(self):
        from quorune.rules.event_subscriptions import publish_clash_win

        host = self.game()
        self.place(host, "B", "Seedborn Muse")
        self.place(host, "D", "Arcane Signet")
        dispatch = host._dispatch_semantic_event
        with patch.object(host, "_dispatch_semantic_event", wraps=dispatch) as events:
            result = self.pair(host, lambda prompt: True)
            self.assertEqual(result.winner, "B")
            receipt = next(e for e in reversed(host.state.events) if e.code == "clash.result")
            calls = [c.args for c in events.call_args_list if c.args[0] == "clash.won"]
            self.assertEqual(calls, [("clash.won", {"player": "B", "clash_event_id": receipt.event_id})])
            before = authoritative_state_hash(host.state)
            with self.assertRaises(GameRuleError):
                publish_clash_win(host, result)
            self.assertEqual(authoritative_state_hash(host.state), before)

    def test_clash_tie_does_not_publish_and_repeated_rounds_are_distinct(self):
        host = self.game()
        self.place(host, "B", "Arcane Signet")
        self.place(host, "D", "Arcane Signet")
        self.assertIsNone(self.pair(host, lambda prompt: False).winner)
        self.assertFalse(any(row.get("kind") == "clash.win_discovery" for row in host.state.annotations))
        self.place(host, "B", "Seedborn Muse")
        for _ in range(2):
            self.assertEqual(self.pair(host, lambda prompt: False).winner, "B")
        receipts = [row["clash_event_id"] for row in host.state.annotations if row.get("kind") == "clash.win_discovery"]
        self.assertEqual(len(set(receipts)), 2)
        self.assertEqual(len(receipts), 2)

    def test_win_discovery_fault_restores_both_libraries_and_events(self):
        host = self.game()
        self.place(host, "B", "Seedborn Muse")
        self.place(host, "D", "Arcane Signet")
        before = authoritative_state_hash(host.state)
        original = host._dispatch_semantic_event

        def interrupt(event, context, **kwargs):
            if event == "clash.won":
                raise GameRuleError("interrupted win discovery")
            return original(event, context, **kwargs)

        with patch.object(host, "_dispatch_semantic_event", side_effect=interrupt):
            with self.assertRaisesRegex(GameRuleError, "interrupted win discovery"):
                self.pair(host, lambda prompt: True)
        self.assertEqual(authoritative_state_hash(host.state), before)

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
            with self.subTest(value=repr(value)), patch.object(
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
            with self.subTest(actor=actor, placements=replay.placements,
                              order=tuple(row.player for row in replay.revealed)), self.assertRaises(GameRuleError):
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

    def _table(self, *, own="Serra Angel", rival="Grizzly Bears", opponent_source=False):
        game = self.session(731029)
        source = self.add(game.engine, self.name, ref="clashing-attacker")
        source.acquired_control_turn_count = -1
        if opponent_source:
            self.add(game.engine, self.name, seat="B", ref="clashing-defender")
        for seat, name in (("A", own), ("B", rival)):
            if name is None:
                self.empty(game.engine, seat)
            else:
                self.add(game.engine, name, seat=seat, zone="library", ref=f"revealed-{seat}")
        return game, source

    def _declare(self, game, source, defender="B", *, others=()):
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, defender), *others])
        self.assertEqual(1, self.trigger_count(game, source))
        ability = game.state.stack[-1]
        self.assertEqual(("triggered_ability", [], "creature.attacks"),
                         (ability.kind, ability.targets, ability.context["event"]))
        return ability

    def _accept(self, game, seat, command):
        return scenario.accepted_action(self, game.act, "pilot:" + seat, command)

    def _deny(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:" + seat, command)
        self.assertEqual(before, authoritative_state_hash(game.state))

    @staticmethod
    def _placement(where):
        return {"action_id": "choose", "cards": [where]}

    def _answer(self, game, seat, where):
        decision = game.state.pending_decision
        self.assertEqual(("choice.apnap", [seat]), (decision.kind, decision.actors))
        self._accept(game, seat, self._placement(where))

    def _round(self, game, source, first="top", second="top"):
        self._declare(game, source)
        self.resolve(game)
        self._answer(game, "A", first)
        self._answer(game, "B", second)
        return self._clash_outcome(game)

    @staticmethod
    def _clash_outcome(game):
        event = next(event for event in reversed(game.state.events) if event.code == "clash.result")
        return ClashOutcome.restore(event.to_dict()["details"]["replay"])

    def _offer(self, game, seat="A"):
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", [seat]), (decision.kind, decision.actors))
        return game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["cast_options"]

    @staticmethod
    def _cast_command(option, **fields):
        return {"action_id": "choose", "choice": "cast", "cast": {
            "card": option["card"], "cost_option": option["id"], **fields,
        }}

    def test_marvo_default_binding_complete_face(self):
        card = self.db.by_oracle_id(self.oracle)
        self.assertEqual((self.name, "{3}{U}{B}", "1", "8", {"B", "U"}, "normal"),
                         (card.name, card.mana_cost, card.power, card.toughness, set(card.colors), card.layout))
        self.assertEqual("Legendary Creature — Octopus Rogue", card.type_line)
        self.assertFalse(self.db.rulings(card))
        self.assertFalse(card.faces)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        face, = ir.faces
        attack, win = (node for node in face.nodes if node.event in {"creature.attacks", "clash.won"})
        self.assertLessEqual(attack.span.end, win.span.start)
        self.assertIn("Marvo attacks", card.oracle_text[attack.span.start:attack.span.end])
        self.assertIn("you win a clash", card.oracle_text[win.span.start:win.span.end])
        self.assertEqual(("battlefield", "battlefield"), (attack.active_zone, win.active_zone))
        self.assertEqual(("creature.attacks", "clash.won"), (attack.event, win.event))
        self.assertEqual((defender_clash_effect(),), tuple(attack.effects))
        self.assertEqual(clash_win_instructions(), tuple(win.effects))
        for node in (attack, win):
            self.assertIn(CLASH_CAPABILITY, node.capability_closure)
            self.assertIsNone(node.target_schema)
        game = self.session(731030)
        source = self.add(game.engine, self.name, zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 3, "U": 1, "B": 1})
        self.cast(game, "A", source, [])
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game, load=True)

    def test_marvo_malformed_sibling_and_dependency_controls(self):
        card = self.db.by_oracle_id(self.oracle)
        for original, changed in (
            ("Marvo attacks", "Marvo blocks"), ("Marvo attacks", "another creature attacks"),
            ("defending player", "an opponent"), ("you win", "an opponent wins"),
            ("draw a card. Then", "draw two cards. Then"), ("your hand", "your graveyard"),
            ("8 or less", "9 or less"), ("without paying its mana cost", "for {1}"),
            ("mana cost.", "mana cost. Untap it."),
        ):
            with self.subTest(changed=changed):
                altered = replace(card, oracle_text=card.oracle_text.replace(original, changed))
                ir = compile_oracle_card(altered, capability_registry=self.registry)
                self.assertNotEqual("exact", ir.status)
        self.assertNotEqual("exact", compile_oracle_card(card).status)
        self.assert_requires_capability(self.oracle, CLASH_CAPABILITY)

    def test_marvo_declared_defender_multiplayer(self):
        game, source = self._table()
        other = self.add(game.engine, "Grizzly Bears", ref="other-attacker")
        other.acquired_control_turn_count = -1
        ability = self._declare(game, source, others=[(other, "C")])
        self.assertEqual("B", declared_clash_defender(ability))
        for field in ("defender", "defending_player", "card", "event_id"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                declared_clash_defender(replace(ability, context={**ability.context, field: "C"}))
        self.resolve(game)
        self._answer(game, "A", "top")
        self._answer(game, "B", "bottom")
        self.assertEqual(("A", "B"), self._clash_outcome(game).participants)
        self.replay(game, load=True)

        game, source = self._table(own="Grizzly Bears")
        assault = self.add(game.engine, "Relentless Assault", zone="hand")
        for n in range(4):
            self.add(game.engine, "Mountain", ref=f"extra-mana-{n}")
        self.assertIsNone(self._round(game, source).winner)
        first = game.state.combat.damage_sequence_id
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.cast(game, "A", assault)
        self.resolve_top(game)
        self.attack(game, [(source, "C")])
        self.assertNotEqual(first, game.state.combat.damage_sequence_id)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual("C", declared_clash_defender(game.state.stack[-1]))
        self.replay(game, load=True)

    def test_marvo_planeswalker_and_battle(self):
        for battle in (False, True):
            with self.subTest(battle=battle):
                game, source = self._table()
                if battle:
                    target = self.add(game.engine, "Invasion of Zendikar // Awakened Skyclave", seat="C")
                    target.counters["defense"], target.battle_protector = 3, "B"
                else:
                    target = self.add(game.engine, "Jace Beleren", seat="B")
                    target.counters["loyalty"] = 3
                ability = self._declare(game, source, target.ref)
                self.assertEqual("B", declared_clash_defender(ability))
                self.resolve(game)
                self._answer(game, "A", "top")
                self._answer(game, "B", "top")
                self.assertEqual(("A", "B"), self._clash_outcome(game).participants)

    def test_marvo_no_attack_false_positives(self):
        game, source = self._table()
        other = self.add(game.engine, "Grizzly Bears", ref="other-attacker")
        other.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(other, "B")])
        self.until(game, lambda current: current.state.players["B"].life < 40)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertFalse(any(e.code.startswith("clash.") for e in game.state.events))

    def test_marvo_attack_lifetime_and_departure(self):
        game, source = self._table()
        self._declare(game, source)
        self.priority(game, "B")
        self._accept(game, "B", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertFalse(game.state.players["B"].in_game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.resolve(game)
        self._answer(game, "A", "top")
        self.assertEqual(("A",), self._clash_outcome(game).participants)
        self.assertEqual("A", self._clash_outcome(game).winner)
        self.replay(game, load=True)

    def test_marvo_fixed_pair_public_reveal(self):
        game, source = self._table()
        self._declare(game, source)
        before = {s: list(self.library(game.engine, s)) for s in "ABCD"}
        self.resolve(game)
        event = next(e for e in game.state.events if e.code == "clash.preview")
        self.assertEqual(["A", "B"], list(event.details["players"]))
        self.assertEqual(["Serra Angel", "Grizzly Bears"], [r["name"] for r in event.details["cards"]])
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            page = StateProjector(game.engine.card_db, game.state).event_page(viewer, after=event.event_id - 1)
            for name in ("Serra Angel", "Grizzly Bears"):
                self.assertIn(name, str(page))
            self.assertNotIn(game.state.cards[before["C"][-1]].ref, str(page))
        self._answer(game, "A", "bottom")
        self._answer(game, "B", "top")
        for seat in "BCD":
            self.assertEqual(before[seat], self.library(game.engine, seat))
        self.assertEqual(before["A"][-1:] + before["A"][:-1], self.library(game.engine, "A"))

    def test_marvo_apnap_placement_order(self):
        game, source = self._table()
        self._declare(game, source)
        self.resolve(game)
        before = list(self.library(game.engine, "A"))
        self._deny(game, "B", self._placement("top"))
        self._answer(game, "A", "bottom")
        self.assertEqual(before, self.library(game.engine, "A"))
        context = game.packet("pilot:B", full=True)["decision"]["ctx"]
        self.assertEqual({"A": "bottom"}, context["prior_public_choices"])
        self._answer(game, "B", "bottom")
        self.assertEqual((("A", True), ("B", True)), self._clash_outcome(game).placements)
        self.assertEqual("A", self._clash_outcome(game).winner)

    def test_marvo_forged_and_stale_placements(self):
        game, source = self._table()
        self._declare(game, source)
        self.resolve(game)
        for cards in ([], ["middle"], ["bottom", "top"], ["revealed-B"], [True]):
            self._deny(game, "A", {"action_id": "choose", "cards": cards})
        self._deny(game, "D", self._placement("bottom"))
        self._answer(game, "A", "top")
        order = self.library(game.engine, "A")
        order[-1], order[-2] = order[-2], order[-1]
        self._deny(game, "B", self._placement("top"))

    def test_marvo_revealed_values_and_ties(self):
        for name, value, winner in (
            ("Wear // Tear", 3, "A"), ("Jwari Disruption // Jwari Ruins", 2, None),
            ("Stonecoil Serpent", 0, "B"),
        ):
            with self.subTest(name=name):
                game, source = self._table(own=name)
                outcome = self._round(game, source, "bottom", "bottom")
                self.assertEqual([value, 2], [r.mana_value for r in outcome.revealed])
                self.assertEqual(winner, outcome.winner)
                self.assertEqual(int(winner == "A"), self.trigger_count(game, source))

    def test_marvo_empty_libraries_and_zero(self):
        for own, rival, winner in (("Island", None, "A"), (None, "Island", "B"), (None, None, None)):
            with self.subTest(winner=winner):
                game, source = self._table(own=own, rival=rival)
                self._declare(game, source)
                self.resolve(game)
                if winner:
                    self._answer(game, winner, "top")
                outcome = self._clash_outcome(game)
                self.assertEqual(winner, outcome.winner)
                self.assertEqual(((winner, False),) if winner else (), outcome.placements)
                self.assertEqual([0] if winner else [], [row.mana_value for row in outcome.revealed])

    def test_marvo_missing_characteristics(self):
        game, source = self._table()
        self._declare(game, source)
        host = game.engine
        before = authoritative_state_hash(game.state)
        with patch.object(host, "card_record", return_value=None), self.assertRaises(GameRuleError):
            ClashRound.with_defender(host, "A", "B")
        self.assertEqual(before, authoritative_state_hash(game.state))
        with self.assertRaises(GameRuleError):
            resolve_clash(host, ClashInstruction.WITH_DEFENDER, "A", defending_player="B",
                          choose_opponent=self.fail, choose_bottom=self.fail)
        self.configure_clash(host, format_name="two_headed_giant",
                             giant_teams={"A": "x", "B": "x", "C": "y", "D": "y"})
        for invalid in ("A", "B", "Z", None):
            with self.assertRaises(GameRuleError):
                ClashRound.with_defender(host, "A", invalid)

    def test_marvo_opposing_and_unrelated_clashes(self):
        game, source = self._table(own="Grizzly Bears", rival="Serra Angel", opponent_source=True)
        self.assertEqual("B", self._round(game, source).winner)
        win, = game.state.stack
        self.assertEqual(("B", "clash.won", "B"), (win.controller, win.context["event"], win.context["player"]))
        self.assertEqual(0, self.trigger_count(game, source))
        options = self._offer(game, "B")
        self.assertTrue(any(option["card"] == "revealed-B" for option in options))
        self._accept(game, "B", {"action_id": "choose", "choice": "decline"})
        self.replay(game, load=True)

        game, source = self._table()
        scenario.prepare_checkpoint(self, game, source)
        outcome = resolve_clash(game.engine, ClashInstruction.WITH_OPPONENT, "B",
                                choose_opponent=lambda *_: "A", choose_bottom=lambda _: False)
        self.assertEqual("A", outcome.winner)
        self.assertTrue(any(a.get("kind") == "clash.win_discovery" and a.get("player") == "A"
                            for a in game.state.annotations))
        self.assertTrue(self.trigger_count(game, source) or game.state.pending_trigger_batches)

    def test_marvo_simultaneous_wins_and_copies(self):
        game, source = self._table()
        resonator = self.add(game.engine, "Strionic Resonator")
        for n in range(2):
            self.add(game.engine, "Plains", ref=f"resonator-mana-{n}")
        self._round(game, source)
        win, = game.state.stack
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activate, = (a for a in actions if a["id"].startswith(f"activate:{resonator.ref}:"))
        self._accept(game, "A", {"action_id": activate["id"], "targets": [win.ref], "pay": "auto"})
        self.resolve_top(game)
        self.assertEqual(2, len(game.state.stack))
        self.assertEqual(win.ref, game.state.stack[-1].context["copied_from_stack"])
        before = len(game.state.players["A"].zones["hand"])
        for n in (1, 2):
            self._offer(game)
            self.assertEqual(before + n, len(game.state.players["A"].zones["hand"]))
            self._accept(game, "A", {"action_id": "choose", "choice": "decline"})
        self.assertEqual(1, sum(a.get("kind") == "clash.win_discovery" for a in game.state.annotations))
        self.replay(game, load=True)

        game, source = self._table()
        self.add(game.engine, "Mirror Gallery")
        other = self.add(game.engine, self.name, ref="second-clash-observer")
        self._round(game, source)
        decision = game.state.pending_decision
        self.assertEqual(("trigger.order", ["A"]), (decision.kind, decision.actors))
        group, = game.state.pending_trigger_batches[0].groups
        self.assertEqual({source.object_id, other.object_id}, {item.source_object_id for item in group.items})
        self._accept(game, "A", {"action_id": "order", "triggers": [item.ref for item in group.items]})
        for permanent in (source, other):
            self.assertEqual(1, self.trigger_count(game, permanent))
        self.replay(game, load=True)

    def test_marvo_win_source_lifetime(self):
        for before_win in (True, False):
            with self.subTest(before_win=before_win):
                game, source = self._table()
                answer = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B")
                self._declare(game, source)
                if not before_win:
                    self.resolve(game)
                    self._answer(game, "A", "top")
                    self._answer(game, "B", "top")
                self.cast(game, "B", answer, [source.ref])
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[source.object_id].zone)
                if before_win:
                    self.resolve(game)
                    self._answer(game, "A", "top")
                    self._answer(game, "B", "top")
                    self.assertEqual(0, self.trigger_count(game, source))
                else:
                    self.assertTrue(self._offer(game))
                    self._accept(game, "A", {"action_id": "choose", "choice": "decline"})
                self.assertEqual("A", self._clash_outcome(game).winner)
                self.replay(game, load=True)

    def test_marvo_duplicate_and_forged_winner(self):
        from quorune.rules.event_subscriptions import publish_clash_win

        game, source = self._table()
        result = self._round(game, source)
        before = authoritative_state_hash(game.state)
        for bad in (result, replace(result, actor="C"), {"winner": "D"}):
            with self.assertRaises(GameRuleError):
                publish_clash_win(game.engine, bad)
        with self.assertRaises(GameRuleError):
            ClashOutcome.restore({**result.record(), "winner": "C"})
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_marvo_draw_then_updated_hand(self):
        game, source = self._table(own="Divination")
        self._round(game, source)
        self.assertEqual("library", game.state.cards["fixture:revealed-A"].zone)
        before = len(game.state.players["A"].zones["hand"])
        options = self._offer(game)
        self.assertEqual(before + 1, len(game.state.players["A"].zones["hand"]))
        drawn, = (o for o in options if o["card"] == "revealed-A")
        self._accept(game, "A", self._cast_command(drawn))
        self.assertEqual("stack", game.state.cards["fixture:revealed-A"].zone)
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.resolve_top(game)
        self.assertEqual(before + 2, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_marvo_draw_replacement_and_empty_library(self):
        for empty in (False, True):
            with self.subTest(empty=empty):
                game, source = self._table()
                child = self.add(game.engine, "Grizzly Bears", zone="hand")
                if empty:
                    # Leave the winning card on top. Draw it in response so the replay
                    # retains the declaration, committed clash and outstanding win trigger.
                    for oid in tuple(self.library(game.engine, "A"))[:-1]:
                        game.engine.move_card(oid, "graveyard", reason="Prepare a one-card library")
                    response = self.add(game.engine, "Revitalize", zone="hand")
                    for n in range(2):
                        self.add(game.engine, "Plains", ref=f"last-draw-mana-{n}")
                else:
                    self.add(game.engine, "Notion Thief", seat="B")
                self.assertEqual("A", self._round(game, source).winner)
                if empty:
                    win, = game.state.stack
                    self.cast(game, "A", response)
                    self.resolve_top(game)
                    self.assertEqual([win.ref], [item.ref for item in game.state.stack])
                    self.assertFalse(self.library(game.engine, "A"))
                    self.assertEqual("hand", game.state.cards["fixture:revealed-A"].zone)
                    game = self.replay(game, load=True)
                before = {s: len(game.state.players[s].zones["hand"]) for s in "AB"}
                options = self._offer(game)
                self.assertTrue(game.state.players["A"].in_game)
                self.assertTrue(any(o["card"] == child.ref for o in options))
                self.assertEqual(before["A"], len(game.state.players["A"].zones["hand"]))
                self.assertEqual(before["B"] + int(not empty), len(game.state.players["B"].zones["hand"]))
                self._accept(game, "A", {"action_id": "choose", "choice": "decline"})
                self.assertEqual(not empty, game.state.players["A"].in_game)
                self.replay(game, load=True)

        game, source = self._table()
        limiter = self.add(game.engine, "Narset, Parter of Veils", seat="B")
        limiter.counters["loyalty"] = 5
        earlier = self.add(game.engine, "Revitalize", zone="hand")
        child = self.add(game.engine, "Hill Giant", zone="hand")
        self.add(game.engine, "Serra Angel", zone="library", ref="earlier-draw")
        scenario.prepare_checkpoint(self, game, source, limiter, earlier, mana={"C": 1, "W": 1})
        self.cast(game, "A", earlier)
        self.resolve_top(game)
        self.attack(game, [(source, "B")])
        self.resolve(game)
        self._answer(game, "A", "top")
        self._answer(game, "B", "top")
        before = len(game.state.players["A"].zones["hand"])
        self.assertTrue(any(o["card"] == child.ref for o in self._offer(game)))
        self.assertEqual(before, len(game.state.players["A"].zones["hand"]))
        self.assertEqual("library", game.state.cards["fixture:revealed-A"].zone)
        self.replay(game, load=True)

    def test_marvo_decline_and_current_hand(self):
        game, source = self._table()
        kept = self.add(game.engine, "Hill Giant", zone="hand")
        self._round(game, source, "bottom")
        before = len(game.state.players["A"].zones["hand"])
        options = self._offer(game)
        self.assertEqual({kept.ref}, {o["card"] for o in options})
        command = {"action_id": "choose", "choice": "decline"}
        self._accept(game, "A", command)
        self.assertEqual(before + 1, len(game.state.players["A"].zones["hand"]))
        self.assertFalse(game.state.stack)
        self._deny(game, "A", command)
        self.replay(game, load=True)

    def test_marvo_proposed_spell_value_and_faces(self):
        game, source = self._table()
        for name, ref in (("Scaled Wurm", "eight"), ("Plague Wind", "nine"),
                          ("Stonecoil Serpent", "zero"), ("Wear // Tear", "split"),
                          ("Jwari Disruption // Jwari Ruins", "no-spell-target"),
                          ("Bala Ged Recovery // Bala Ged Sanctuary", "modal"), ("Island", "land")):
            self.add(game.engine, name, ref=ref, zone="hand")
        self.add(game.engine, "Plains", ref="recovery-target", zone="graveyard")
        self.add(game.engine, "Sol Ring", seat="B")
        self.add(game.engine, "Impact Tremors", seat="B")
        self._round(game, source)
        options = self._offer(game)
        self.assertEqual({"eight", "zero", "split", "modal", "revealed-A"}, {o["card"] for o in options})
        # Jwari Disruption needs a spell target. Only the win trigger is on the stack.
        self.assertFalse(any(o["card"] == "no-spell-target" for o in options))
        self.assertEqual({"Bala Ged Recovery"}, {o["face"] for o in options if o["card"] == "modal"})
        split = [o for o in options if o["card"] == "split"]
        self.assertEqual({"Wear", "Tear"}, {o["face"] for o in split if o["cast_method"] is None})
        self.assertTrue(any(o["cast_method"] == "fuse" for o in split))
        exact, = (o for o in options if o["card"] == "eight")
        self._accept(game, "A", self._cast_command(exact))
        self.assertEqual("stack", game.state.cards["fixture:eight"].zone)
        self.replay(game, load=True)

    def test_marvo_unauthorized_hand_and_expired_permission(self):
        game, source = self._table()
        foreign = self.add(game.engine, "Hill Giant", seat="C", zone="hand")
        grave = self.add(game.engine, "Lightning Bolt", zone="graveyard")
        self._round(game, source)
        only, = self._offer(game)
        for card in (foreign, grave):
            self._deny(game, "A", self._cast_command(only, card=card.ref))
        self._deny(game, "A", self._cast_command(only, **{"from": "exile"}))
        command = self._cast_command(only)
        saved = self.replay(game, load=True)
        game.state.cards["fixture:revealed-A"].zone_change_counter += 1
        self._deny(game, "A", command)
        game = saved
        self._accept(game, "A", command)
        self._deny(game, "A", command)
        self.resolve_top(game)
        self._deny(game, "A", command)
        self.replay(game, load=True)

    def test_marvo_x_and_alternative_costs(self):
        game, source = self._table()
        serpent = self.add(game.engine, "Stonecoil Serpent", zone="hand")
        rift = self.add(game.engine, "Cyclonic Rift", zone="hand")
        self.add(game.engine, "Sol Ring", seat="C")
        self._round(game, source)
        options = self._offer(game)
        zero, = (o for o in options if o["card"] == serpent.ref)
        normal, = (o for o in options if o["card"] == rift.ref)
        self.assertNotEqual("overload", normal["kind"])
        self._deny(game, "A", self._cast_command(normal, cost_option="overload"))
        self._deny(game, "A", self._cast_command(zero, x=1))
        self._accept(game, "A", self._cast_command(zero, x=0))
        self.assertEqual(0, game.state.stack[-1].x_value)
        self.replay(game, load=True)

    def test_marvo_free_cast_taxes_and_costs(self):
        for mana in (0, 1):
            with self.subTest(mana=mana):
                game, source = self._table()
                self.add(game.engine, "Thalia, Guardian of Thraben", seat="C")
                spell = self.add(game.engine, "Giant Growth", zone="hand")
                if mana:
                    self.add(game.engine, "Plains", ref="tax-mana")
                self._round(game, source)
                offers = [o for o in self._offer(game) if o["card"] == spell.ref]
                self.assertEqual(mana, len(offers))
                if mana:
                    self.assertEqual(1, sum(offers[0]["requirements"].values()))
                    self._deny(game, "A", self._cast_command(offers[0], cost_option="free", targets=[source.ref]))
                    self._accept(game, "A", self._cast_command(offers[0], targets=[source.ref]))
                    self.assertTrue(game.state.cards["fixture:tax-mana"].tapped)
                    self.replay(game, load=True)
        game, source = self._table()
        spell = self.add(game.engine, "Into the Roil", zone="hand")
        for n in range(2):
            self.add(game.engine, "Island", ref=f"kicker-{n}")
        self._round(game, source)
        kicker, = (o for o in self._offer(game) if o["card"] == spell.ref and o["kind"] == "kicker")
        self.assertEqual(2, sum(kicker["requirements"].values()))
        self._accept(game, "A", self._cast_command(kicker, targets=[source.ref]))
        self.assertTrue(all(game.state.cards[f"fixture:kicker-{n}"].tapped for n in range(2)))
        self.replay(game, load=True)

    def test_marvo_cast_restrictions_stack_and_responses(self):
        game, source = self._table(own="Lightning Bolt", rival="Island")
        response = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        for n in range(2):
            self.add(game.engine, "Island", seat="B", ref=f"blue-{n}")
        self._round(game, source)
        bolt, = self._offer(game)
        self._deny(game, "A", self._cast_command(bolt, targets=[]))
        self._deny(game, "A", self._cast_command(bolt, targets=["missing"]))
        self._accept(game, "A", self._cast_command(bolt, targets=["C"]))
        child, = game.state.stack
        self.assertEqual(("spell", ["C"]), (child.kind, child.targets))
        self.cast(game, "B", response, [child.ref])
        self.resolve_top(game)
        self.assertEqual(40, game.state.players["C"].life)
        self.assertEqual("graveyard", game.state.cards["fixture:revealed-A"].zone)
        self.replay(game, load=True)

    def test_marvo_authority_and_privacy(self):
        game, source = self._table()
        private = self.add(game.engine, "Hill Giant", ref="unrevealed-child", zone="hand")
        self._round(game, source)
        option, = (o for o in self._offer(game) if o["card"] == private.ref)
        command = self._cast_command(option)
        for seat in "BCD":
            self._deny(game, seat, command)
        self._deny(game, "A", self._cast_command(option, cost_option="forged"))
        self._deny(game, "A", self._cast_command(option, free=True))
        self._deny(game, "A", {"action_id": "choose", "choice": "cast", "cast": {"card": private.ref}})
        self._accept(game, "A", command)
        self.assertEqual("stack", game.state.cards[private.object_id].zone)
        self.replay(game, load=True)

    def test_marvo_public_and_private_observations(self):
        game, source = self._table()
        hidden = self.add(game.engine, "Hill Giant", ref="hidden-choice", zone="hand")
        self._declare(game, source)
        viewers = ("pilot:B", "pilot:C", "pilot:D", "spectator")
        for viewer in viewers:
            self.assertNotIn(hidden.ref, json.dumps(game.packet(viewer, full=True)))
        self.resolve(game)
        self._answer(game, "A", "top")
        self._answer(game, "B", "top")
        option, = (o for o in self._offer(game) if o["card"] == hidden.ref)
        for viewer in viewers:
            packet = game.packet(viewer, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(option["id"], json.dumps(packet))
            self.assertNotIn(hidden.ref, json.dumps(packet))
        self._accept(game, "A", {"action_id": "choose", "choice": "decline"})
        for viewer in viewers:
            packet = json.dumps(game.packet(viewer, full=True))
            self.assertNotIn(hidden.ref, packet)
            self.assertNotIn(option["id"], packet)
        self.replay(game, load=True)

    def test_marvo_interrupted_resume_and_duplicate_commands(self):
        game, source = self._table()
        self._declare(game, source)
        self.resolve(game)
        game = self.replay(game, load=True)
        self._answer(game, "A", "top")
        game = self.replay(game, load=True)
        self._deny(game, "A", self._placement("top"))
        self._answer(game, "B", "bottom")
        self._deny(game, "B", self._placement("bottom"))
        only, = self._offer(game)
        game = self.replay(game, load=True)
        command = self._cast_command(only)
        self._accept(game, "A", command)
        self._deny(game, "A", command)
        self.assertEqual(1, len(game.state.stack))
        self.assertEqual(1, sum(e.code == "clash.result" for e in game.state.events))
        self.replay(game, load=True)

    def test_marvo_source_and_dependency_controls(self):
        from quorune.rules.bounded_hand_cast import bounded_hand_cast_options
        from quorune.bounded_hand_cast_model import BoundedHandCastSpec, BOUNDED_HAND_CAST_CAPABILITY
        from quorune.mana_value_limit import ManaValueLimitSpec

        from quorune.rules.capabilities import capability_covered_mechanics, capability_dependencies_for_node
        from quorune.rules.clash import CLASH_MECHANIC

        common = {CLASH_CAPABILITY, "trigger.event.normalized_public_action",
                  "trigger.effect.fixed_event", "trigger.placement.apnap"}
        self.assertIn(CLASH_MECHANIC, capability_covered_mechanics(common))
        for missing in common:
            with self.subTest(missing=missing):
                self.assertNotIn(CLASH_MECHANIC, capability_covered_mechanics(common - {missing}))
        # A mechanic label alone must never authorize a clash.
        self.assertNotIn(CLASH_CAPABILITY, capability_dependencies_for_node(
            effects=(), target_schema=None, mechanic_ids=(CLASH_MECHANIC,),
        ))
        self.assert_requires_capability(self.oracle, BOUNDED_HAND_CAST_CAPABILITY)
        for change in ({"defender": "B"}, {"player": "B"}, {"defender_clash": True}, {"winner": "A"}):
            with self.assertRaises(ValueError):
                validate_defender_clash({**defender_clash_effect(), **change})
        game, source = self._table()
        self._round(game, source)
        self._offer(game)
        item = game.state.stack[-1]
        program = game.engine.semantics.get(item.semantic_key)
        self.assertIn(CLASH_CAPABILITY, clash_runtime_dependencies(program))
        for changes in ({"event": "creature.attacks"}, {"effects": tuple(reversed(program.effects))},
                        {"active_zone": "graveyard"}, {"event_condition": {}}):
            with self.assertRaises(ValueError):
                clash_runtime_dependencies(replace(program, **changes))
        forged = {**BoundedHandCastSpec(ManaValueLimitSpec(9)).effect(), "player": "A"}
        with self.assertRaises(GameRuleError):
            bounded_hand_cast_options(game.engine, item=item, actor="A", effect=forged)

    def test_marvo_rollback_and_replay(self):
        game, source = self._table()
        self._declare(game, source)
        self.resolve(game)
        self._answer(game, "A", "bottom")
        original = game.engine._log
        moved = []

        def fail_first_movement(actor, code, *args, **kwargs):
            if code == "clash.result":
                moved.append(self.library(game.engine, "A")[0])
                raise GameRuleError("Injected clash movement failure")
            return original(actor, code, *args, **kwargs)

        with patch.object(game.engine, "_log", side_effect=fail_first_movement):
            self._deny(game, "B", self._placement("top"))
        self.assertEqual(["fixture:revealed-A"], moved)
        self.assertEqual("fixture:revealed-A", self.library(game.engine, "A")[-1])
        game = self.replay(game, load=True)
        self._answer(game, "B", "top")
        self.assertEqual("fixture:revealed-A", self.library(game.engine, "A")[0])
        self.assertEqual(1, self.trigger_count(game, source))
        self.replay(game, load=True)

    def test_marvo_transactional_faults(self):
        import quorune.rules.bounded_hand_cast as casts

        game, source = self._table()
        child = self.add(game.engine, "Cathartic Reunion", zone="hand")
        spares = [self.add(game.engine, "Island", ref=f"discard-{n}", zone="hand") for n in range(2)]
        self._round(game, source)
        observed = []

        def fail_offer(*args, **kwargs):
            observed.append(game.state.cards["fixture:revealed-A"].zone)
            raise GameRuleError("Injected after draw")

        with patch.object(casts, "bounded_hand_cast_options", side_effect=fail_offer):
            for _ in range(8):
                before = authoritative_state_hash(game.state)
                response = game.act(game.pending_principals()[0], {"action_id": "pass"})
                if not response.ok:
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    break
        self.assertTrue(observed)
        self.assertEqual({"hand"}, set(observed))
        self.assertEqual("library", game.state.cards["fixture:revealed-A"].zone)
        option, = (o for o in self._offer(game) if o["card"] == child.ref)
        command = self._cast_command(option, discard_cards=[c.ref for c in spares])
        original = casts.commit_resolving_cast
        partial = []

        def fail_payment(*args, **kwargs):
            original(*args, **kwargs)
            partial.append(tuple(game.state.cards[c.object_id].zone for c in (*spares, child)))
            raise GameRuleError("Injected after mandatory discard cost")

        with patch.object(casts, "commit_resolving_cast", side_effect=fail_payment):
            self._deny(game, "A", command)
        self.assertEqual([("graveyard", "graveyard", "stack")], partial)
        game = self.replay(game, load=True)
        self._accept(game, "A", command)
        self.assertEqual("stack", game.state.cards[child.object_id].zone)
        self.replay(game, load=True)
