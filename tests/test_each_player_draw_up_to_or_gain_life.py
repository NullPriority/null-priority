"""Focused tests for neutral APNAP optional draw-up-to or gain-life effects."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.each_player_draw_up_to_or_gain_life_templates import (
    each_player_draw_up_to_or_gain_life_template,
)
from quorune.errors import GameRuleError
from quorune.rules import each_player_draw_up_to_or_gain_life as owner
from quorune.rules.capabilities import load_default_capability_registry

TARGET_ORACLE_IDS = (
    "fe4aa72b-f176-461a-aca0-1519721609b2",
    "ffe6371c-d137-4062-8c6e-6e9794ab25bc",
)
EXACT_TEXT = (
    "Each player may draw up to two cards. "
    "For each card less than two a player draws this way, that player gains 2 life."
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


class EachPlayerDrawUpToOrGainLifeUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_compilation_and_parameters_each_player_draw_up_to_or_gain_life(self) -> None:
        compiled = each_player_draw_up_to_or_gain_life_template(EXACT_TEXT)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertEqual(
            effects,
            (
                owner.each_player_draw_up_to_or_gain_life_effect(
                    controller="$controller",
                    max_draws=2,
                    life_per_skipped=2,
                ),
            ),
        )
        self.assertEqual(
            owner.each_player_draw_up_to_or_gain_life_node_capabilities(effects, target_schema),
            ("zone.draw.library_to_hand", "life.change.effect"),
        )

        # Parameterized variant (different draw cap and life per skipped card)
        alt = each_player_draw_up_to_or_gain_life_template(
            "Each player may draw up to three cards. "
            "For each card less than three a player draws this way, that player gains 4 life."
        )
        self.assertIsNotNone(alt)
        self.assertEqual(
            alt[1],
            (
                owner.each_player_draw_up_to_or_gain_life_effect(
                    controller="$controller",
                    max_draws=3,
                    life_per_skipped=4,
                ),
            ),
        )

        # Negative nearby wording must fail closed
        bad_clauses = (
            "",
            "Each opponent may draw up to two cards. For each card less than two a player draws this way, that player gains 2 life.",
            "Each player may draw up to two cards. For each card less than three a player draws this way, that player gains 2 life.",
            "Each player may draw up to zero cards. For each card less than zero a player draws this way, that player gains 2 life.",
            "Each player may draw up to two cards. For each card less than two a player draws this way, that player gains 0 life.",
            "Each player may draw up to two cards. For each card less than two a player draws this way, that player loses 2 life.",
            "Each player may draw up to two cards. For each card less than two a player draws this way, that player may gain 2 life.",
            "Each player draws two cards. For each card less than two a player draws this way, that player gains 2 life.",
            EXACT_TEXT + " Then shuffle.",
        )
        for bad in bad_clauses:
            with self.subTest(bad=bad):
                self.assertIsNone(each_player_draw_up_to_or_gain_life_template(bad))

    def test_oracle_db_text_matches_template_each_player_draw_up_to_or_gain_life(self) -> None:
        matched = 0
        for oid in TARGET_ORACLE_IDS:
            try:
                record = self.db.by_oracle_id(oid)
            except KeyError:
                continue
            matched += 1
            text = " ".join(line.strip() for line in record.oracle_text.splitlines() if line.strip())
            self.assertEqual(text, EXACT_TEXT)
            compiled = each_player_draw_up_to_or_gain_life_template(text)
            self.assertIsNotNone(compiled)
            self.assertEqual(compiled[0], owner.TEMPLATE)
        if matched == 0:
            self.skipTest(f"Target oracle IDs not present in {self.db_path.name}")

    def test_program_and_spec_invariants_each_player_draw_up_to_or_gain_life(self) -> None:
        effect = owner.each_player_draw_up_to_or_gain_life_effect()
        base_program = {
            "cost_schema": None,
            "target_schema": None,
            "handlers": (),
            "effects": (effect,),
        }
        self.assertEqual(
            owner.each_player_draw_up_to_or_gain_life_runtime_dependencies(
                SimpleNamespace(**base_program)
            ),
            owner.DEPENDENCIES,
        )
        for mutation in (
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"handlers": ("extra",)},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: 99},)},
            {"effects": (owner.each_player_draw_up_to_or_gain_life_effect(controller="A"),)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.each_player_draw_up_to_or_gain_life_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

        for bad_spec in (
            {"controller": ""},
            {"max_draws": 0},
            {"max_draws": True},
            {"life_per_skipped": 0},
            {"life_per_skipped": -2},
            {"order": "seat"},
        ):
            with self.subTest(bad_spec=bad_spec):
                with self.assertRaises(ValueError):
                    owner.EachPlayerDrawUpToOrGainLifeSpec(**bad_spec)


class EachPlayerDrawUpToOrGainLifeEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Each player draw up to or gain life",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _clear_library(self, game, seat: str) -> None:
        for oid in tuple(game.state.players[seat].zones["library"]):
            game.engine.move_card(oid, "exile", log=False, semantic_events=False)

    def test_four_player_apnap_draw_choices_and_empty_library_each_player_draw_up_to_or_gain_life(self) -> None:
        game = self.session(80504001)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-draw-or-life")

        # Give C one card, D zero cards, A and B at least two cards
        self._clear_library(game, "C")
        self.add(game.engine, "Plains", seat="C", zone="library", ref="only-card-c")
        self._clear_library(game, "D")

        # Set active player to C so APNAP order is (C, D, A, B)
        game.state.active_player = "C"
        self.checkpoint(game)
        life_before = {seat: game.state.players[seat].life for seat in "ABCD"}
        hand_before = {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABCD"}

        effect = owner.each_player_draw_up_to_or_gain_life_effect(
            max_draws=2,
            life_per_skipped=2,
        )
        result = owner.resolve_each_player_draw_up_to_or_gain_life(
            game.engine,
            effect,
            actor="A",
            draw_counts_by_player={"C": 2, "D": 2, "A": 1, "B": 0},
            source_card=source,
        )

        self.assertIsNone(result.pending_player)
        self.assertEqual(result.apnap_order, ("C", "D", "A", "B"))
        # C requested 2 with 1 card -> drew 1, gained 2
        # D requested 2 with 0 cards -> drew 0, gained 4
        # A requested 1 with >=2 cards -> drew 1, gained 2
        # B requested 0 -> drew 0, gained 4
        self.assertEqual(result.cards_drawn_by_player, {"C": 1, "D": 0, "A": 1, "B": 0})
        self.assertEqual(result.life_gained_by_player, {"C": 2, "D": 4, "A": 2, "B": 4})
        for seat in "ABCD":
            self.assertEqual(
                game.state.players[seat].life,
                life_before[seat] + result.life_gained_by_player[seat],
            )
            self.assertEqual(
                len(game.state.players[seat].zones["hand"]),
                hand_before[seat] + result.cards_drawn_by_player[seat],
            )

    def test_invalid_inputs_fail_closed_each_player_draw_up_to_or_gain_life(self) -> None:
        game = self.session(80504002)
        effect = owner.each_player_draw_up_to_or_gain_life_effect()
        with self.assertRaises(GameRuleError):
            owner.resolve_each_player_draw_up_to_or_gain_life(
                game.engine,
                effect,
                actor="Z",
            )
        with self.assertRaises(GameRuleError):
            owner.resolve_each_player_draw_up_to_or_gain_life(
                game.engine,
                effect,
                actor="A",
                draw_counts_by_player={"A": 3},
            )
        with self.assertRaises(GameRuleError):
            owner.resolve_each_player_draw_up_to_or_gain_life(
                game.engine,
                effect,
                actor="A",
                draw_counts_by_player={"A": -1},
            )
        with self.assertRaises(GameRuleError):
            owner.resolve_each_player_draw_up_to_or_gain_life(
                game.engine,
                effect,
                actor="A",
                stack_item=SimpleNamespace(controller="B"),
            )

    def test_apnap_prepare_complete_loop_each_player_draw_up_to_or_gain_life(self) -> None:
        from quorune.semantic_choices.model import SemanticChoiceError

        game = self.session(80504003)
        effect = owner.each_player_draw_up_to_or_gain_life_effect(max_draws=2, life_per_skipped=2)
        apnap = tuple(game.engine.apnap_order())
        self.assertGreaterEqual(len(apnap), 2)
        query = SimpleNamespace(
            active_seats=tuple(game.engine.active_seats),
            apnap_order=lambda: apnap,
        )
        ctx = SimpleNamespace(
            actor="A",
            query=query,
            stack_label="Truce",
            source=SimpleNamespace(ref="S-truce"),
        )
        current_effect = effect
        chosen = {seat: idx % 3 for idx, seat in enumerate(apnap)}
        intent = None
        for idx, seat in enumerate(apnap):
            prep = owner.prepare_each_player_draw_up_to_or_gain_life(current_effect, ctx)
            self.assertIsNotNone(prep.request)
            self.assertEqual((), prep.request.simultaneous_actors)
            self.assertEqual(seat, prep.continuation_effect["player"])
            schema = prep.request.choice.choice_schema()
            self.assertEqual("draw_count", schema["field"])
            self.assertEqual(0, schema["minimum"])
            self.assertEqual(2, schema["maximum"])
            for bad in (-1, 3, True, "1"):
                with self.subTest(bad=bad, seat=seat):
                    with self.assertRaises(SemanticChoiceError):
                        owner.complete_each_player_draw_up_to_or_gain_life(
                            SimpleNamespace(effect=prep.continuation_effect),
                            {"draw_count": bad},
                            query,
                        )
            with self.assertRaises(SemanticChoiceError):
                owner.complete_each_player_draw_up_to_or_gain_life(
                    SimpleNamespace(effect=prep.continuation_effect),
                    {"draw_count": 0},
                    SimpleNamespace(active_seats=()),
                )
            completion = owner.complete_each_player_draw_up_to_or_gain_life(
                SimpleNamespace(effect=prep.continuation_effect),
                {"draw_count": chosen[seat]},
                query,
            )
            if idx < len(apnap) - 1:
                self.assertEqual((), completion.intents)
                self.assertIsNotNone(completion.repeat_effect)
                current_effect = completion.repeat_effect
            else:
                (intent,) = completion.intents
        assert intent is not None
        self.assertEqual(owner.OPERATION, intent.operation)
        self.assertEqual(chosen, intent.effect["draw_counts_by_player"])

        empty_ctx = SimpleNamespace(
            actor="A",
            query=SimpleNamespace(active_seats=(), apnap_order=lambda: ()),
            stack_label="Truce",
            source=SimpleNamespace(ref="S-truce"),
        )
        auto_prep = owner.prepare_each_player_draw_up_to_or_gain_life(effect, empty_ctx)
        self.assertIsNone(auto_prep.request)
        self.assertIsNotNone(auto_prep.auto_continue)
        self.assertEqual({}, auto_prep.preparation_intents[0].effect["draw_counts_by_player"])

    def _add_or_skip(self, game, name: str, **kwargs):
        try:
            return self.add(game.engine, name, **kwargs)
        except KeyError:
            self.skipTest(f"{name} is not present in compact fixture database")

    def _find_cast_action(self, game, seat: str, card_ref: str) -> dict:
        packet = game.packet(f"pilot:{seat}", full=True)
        decision = packet.get("decision") or {}
        actions = (decision.get("ctx") or {}).get("legal", {}).get("actions") or []
        match = next(
            (action for action in actions if action.get("action") == "cast" and action.get("card") == card_ref),
            None,
        )
        self.assertIsNotNone(match, f"Expected legal cast action for {card_ref!r} in {actions!r}")
        return match

    def test_e2e_catalog_action_apnap_choices_privacy_and_rollback_each_player_draw_up_to_or_gain_life(self) -> None:
        import json
        from common import packet_without_decision_capability
        from quorune.record import authoritative_state_hash

        cases = (
            ("Truce", ("Plains", "Plains", "Plains"), 8060211, "sentinel-draw-truce-a-8c2a"),
            ("Temporary Truce", ("Plains", "Plains"), 8060212, "sentinel-draw-temp-a-8c2b"),
        )
        for card_name, lands, seed, sentinel_ref in cases:
            with self.subTest(card=card_name):
                game = self.session(seed)
                for idx, land in enumerate(lands):
                    self.add(game.engine, land, seat="A", ref=f"e2e-tr-land-{seed}-{idx}")
                # Seat C has 1 card, Seat D has 0 cards, A has a unique sentinel on top, B has >=2 cards.
                self._clear_library(game, "C")
                self.add(game.engine, "Plains", seat="C", zone="library", ref=f"e2e-tr-c-only-{seed}")
                self._clear_library(game, "D")
                self.add(game.engine, "Plains", seat="A", zone="library", ref=f"e2e-tr-a-below-{seed}")
                self.add(game.engine, "Plains", seat="A", zone="library", ref=sentinel_ref)
                spell = self._add_or_skip(game, card_name, seat="A", zone="hand", ref=f"e2e-tr-spell-{seed}")
                self.prepare(game)

                programs = game.engine.semantics.programs_for_oracle(spell.oracle_id)
                self.assertEqual(len(programs), 1)
                self.assertEqual(programs[0].trust_level, "trusted")
                self.assertFalse(programs[0].requires_arbiter)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(programs[0]))

                life_before = {seat: game.state.players[seat].life for seat in "ABCD"}
                hand_before = {
                    seat: len(game.state.players[seat].zones["hand"]) - (1 if seat == "A" else 0)
                    for seat in "ABCD"
                }

                cast_action = self._find_cast_action(game, "A", spell.ref)
                cast_res = game.act(
                    "pilot:A",
                    {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True},
                )
                self.assertTrue(cast_res.ok, cast_res.summary)

                # Pass priority until the first APNAP semantic.choice opens.
                for _ in range(10):
                    principals = list(game.pending_principals())
                    dec = game.packet(principals[0], full=True)["decision"]
                    if dec["kind"] != "priority":
                        break
                    pass_res = game.act(principals[0], {"a": "pass"})
                    self.assertTrue(pass_res.ok, pass_res.summary)

                # A=2 (draws 2 incl. sentinel, gains 0), B=1 (draws 1, gains 2),
                # C=2 with 1-card lib (draws 1, gains 2), D=2 with 0-card lib (draws 0, gains 4).
                requested = {"A": 2, "B": 1, "C": 2, "D": 2}
                expected_order = list(game.engine.apnap_order())
                observed_order = []
                for idx, expected_seat in enumerate(expected_order):
                    principals = list(game.pending_principals())
                    self.assertEqual(principals, [f"pilot:{expected_seat}"])
                    dec = game.packet(principals[0], full=True)["decision"]
                    self.assertEqual(dec["kind"], "semantic.choice")
                    self.assertEqual(dec["ctx"]["operation"], owner.OPERATION)
                    self.assertEqual(dec["ctx"]["deciding_player"], expected_seat)
                    observed_order.append(expected_seat)

                    # Negative rollback checks on the first responder: wrong seat and out-of-range draw_count.
                    if idx == 0:
                        before_hash = authoritative_state_hash(game.state)
                        other_seat = expected_order[1]
                        for bad_principal, bad_payload in (
                            (f"pilot:{other_seat}", {"a": "choose", "draw_count": 0}),
                            (f"pilot:{expected_seat}", {"a": "choose", "draw_count": 3}),
                            (f"pilot:{expected_seat}", {"a": "choose", "draw_count": -1}),
                        ):
                            with self.subTest(bad_principal=bad_principal, bad_payload=bad_payload):
                                bad_res = game.act(bad_principal, bad_payload)
                                self.assertFalse(bad_res.ok)
                                self.assertEqual(authoritative_state_hash(game.state), before_hash)

                    choose_res = game.act(principals[0], {"a": "choose", "draw_count": requested[expected_seat]})
                    self.assertTrue(choose_res.ok, choose_res.summary)

                self.assertEqual(observed_order, expected_order)
                expected_life = {"A": 0, "B": 2, "C": 2, "D": 4}
                expected_in_game = {"A": True, "B": True, "C": False, "D": False}
                expected_hands = {
                    "A": hand_before["A"] + 2,
                    "B": hand_before["B"] + 1,
                    # CR 704.5b: requesting 2 draws from a 1-card or 0-card library loses on SBA.
                    "C": 0,
                    "D": 0,
                }
                for seat in "ABCD":
                    self.assertEqual(game.state.players[seat].life, life_before[seat] + expected_life[seat])
                    self.assertEqual(seat in game.engine.active_seats, expected_in_game[seat])
                    self.assertEqual(len(game.state.players[seat].zones["hand"]), expected_hands[seat])
                self.assertEqual(game.state.cards[spell.object_id].zone, "graveyard")

                # Privacy sentinel drawn by A must stay hidden from all non-actor seats.
                for non_actor in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    pkt_text = json.dumps(packet_without_decision_capability(game.packet(non_actor, full=True)))
                    self.assertNotIn(sentinel_ref, pkt_text)
                a_pkt_text = json.dumps(packet_without_decision_capability(game.packet("pilot:A", full=True)))
                self.assertIn(sentinel_ref, a_pkt_text)

                self.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)


if __name__ == "__main__":
    unittest.main()
