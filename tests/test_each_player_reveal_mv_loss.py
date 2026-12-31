"""Focused tests for neutral APNAP reveal-top mana-value life loss to hand."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.each_player_reveal_mv_loss_templates import (
    each_player_reveal_mv_loss_body_template,
    each_player_reveal_mv_loss_template,
    each_player_reveal_mv_loss_trigger_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import each_player_reveal_mv_loss as owner
from quorune.rules.capabilities import load_default_capability_registry

TARGET_ORACLE_ID = "d8d9c7e2-8ae7-4e1c-9859-bb3b85a48117"
EXACT_UPKEEP_LINE = (
    "At the beginning of your upkeep, each player reveals the top card of their library, "
    "loses life equal to that card's mana value, then puts it into their hand."
)
EXACT_BODY = (
    "each player reveals the top card of their library, "
    "loses life equal to that card's mana value, then puts it into their hand."
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


class EachPlayerRevealMvLossUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_compilation_and_negative_wordings_each_player_reveal_mv_loss(self) -> None:
        compiled = each_player_reveal_mv_loss_template(EXACT_UPKEEP_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertEqual(effects, (owner.each_player_reveal_mv_loss_effect(controller="$controller"),))
        self.assertEqual(
            owner.each_player_reveal_mv_loss_node_capabilities(effects, target_schema),
            owner.DEPENDENCIES,
        )

        # Body helper matches exact body and curly apostrophe / no trailing period
        self.assertEqual(
            each_player_reveal_mv_loss_body_template(EXACT_BODY, source_is_permanent=True),
            compiled,
        )
        curly = (
            "At the beginning of your upkeep, each player reveals the top card of their library, "
            "loses life equal to that card\u2019s mana value, then puts it into their hand"
        )
        self.assertEqual(each_player_reveal_mv_loss_template(curly, source_is_permanent=True), compiled)

        # Trigger binding wrapper accepts battlefield step.begin 'your upkeep' only
        good_binding = SimpleNamespace(
            event=SimpleNamespace(value="step.begin"),
            active_zone="battlefield",
            variant="your upkeep",
        )
        self.assertEqual(each_player_reveal_mv_loss_trigger_template(good_binding, EXACT_BODY), compiled)
        for bad_binding in (
            SimpleNamespace(event=SimpleNamespace(value="step.begin"), active_zone="battlefield", variant="each upkeep"),
            SimpleNamespace(event=SimpleNamespace(value="step.begin"), active_zone="battlefield", variant="your end step"),
            SimpleNamespace(event=SimpleNamespace(value="permanent.enter"), active_zone="battlefield", variant="your upkeep"),
            SimpleNamespace(event=SimpleNamespace(value="step.begin"), active_zone="graveyard", variant="your upkeep"),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(each_player_reveal_mv_loss_trigger_template(bad_binding, EXACT_BODY))

        # Non-permanent / unknown source_is_permanent must fail closed
        self.assertIsNone(each_player_reveal_mv_loss_template(EXACT_UPKEEP_LINE, source_is_permanent=False))
        self.assertIsNone(each_player_reveal_mv_loss_template(EXACT_UPKEEP_LINE, source_is_permanent=None))
        self.assertIsNone(each_player_reveal_mv_loss_body_template(EXACT_BODY, source_is_permanent=False))
        self.assertIsNone(each_player_reveal_mv_loss_body_template(EXACT_BODY, source_is_permanent=None))

        # Negative nearby wording must all fail closed
        bad_clauses = (
            "",
            "At the beginning of each player's upkeep, each player reveals the top card of their library, loses life equal to that card's mana value, then puts it into their hand.",
            "At the beginning of your end step, each player reveals the top card of their library, loses life equal to that card's mana value, then puts it into their hand.",
            "At the beginning of your upkeep, each opponent reveals the top card of their library, loses life equal to that card's mana value, then puts it into their hand.",
            "At the beginning of your upkeep, each player looks at the top card of their library, loses life equal to that card's mana value, then puts it into their hand.",
            "At the beginning of your upkeep, each player reveals the top card of their library, loses life equal to that card's power, then puts it into their hand.",
            "At the beginning of your upkeep, each player reveals the top card of their library, loses life equal to that card's converted mana cost, then puts it into their hand.",
            "At the beginning of your upkeep, each player reveals the top card of their library, loses life equal to that card's mana value, then draws it.",
            "At the beginning of your upkeep, each player reveals the top card of their library, loses life equal to that card's mana value, then puts it into their graveyard.",
            "At the beginning of your upkeep, each player reveals the top card of their library, loses life equal to that card's mana value, then puts it into your hand.",
            "At the beginning of your upkeep, you may have each player reveal the top card of their library, lose life equal to that card's mana value, then put it into their hand.",
            "At the beginning of your upkeep, each player reveals the top card of their library, loses life equal to that card's mana value, then puts it into their hand, then draws a card.",
        )
        for bad in bad_clauses:
            with self.subTest(bad=bad):
                self.assertIsNone(each_player_reveal_mv_loss_template(bad, source_is_permanent=True))

    def test_oracle_db_text_matches_template_each_player_reveal_mv_loss(self) -> None:
        try:
            record = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Card {TARGET_ORACLE_ID} not present in {self.db_path.name}")
        self.assertIn("Flying", record.keywords)
        lines = [line.strip() for line in record.oracle_text.splitlines() if line.strip()]
        self.assertIn(EXACT_UPKEEP_LINE, lines)
        compiled = each_player_reveal_mv_loss_template(EXACT_UPKEEP_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        self.assertEqual(compiled[0], owner.TEMPLATE)
        self.assertEqual(
            owner.each_player_reveal_mv_loss_node_capabilities(compiled[1], compiled[2]),
            owner.DEPENDENCIES,
        )

    def test_program_and_spec_invariants_each_player_reveal_mv_loss(self) -> None:
        effect = owner.each_player_reveal_mv_loss_effect()
        base_program = {
            "event": "step.begin",
            "active_zone": "battlefield",
            "ability_id": "test:upkeep-each-player-reveal-mv-loss",
            "event_condition": {"field": "step", "op": "eq", "value": "upkeep"},
            "cost_schema": None,
            "target_schema": None,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        self.assertEqual(
            owner.each_player_reveal_mv_loss_runtime_dependencies(SimpleNamespace(**base_program)),
            owner.DEPENDENCIES,
        )
        for mutation in (
            {"event": "permanent.enter"},
            {"active_zone": "graveyard"},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: 99},)},
            {"effects": (owner.each_player_reveal_mv_loss_effect(controller="A"),)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.each_player_reveal_mv_loss_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

        for bad_spec in (
            {"order": "seat"},
            {"public_reveal": False},
            {"destination": "graveyard"},
            {"controller": ""},
        ):
            with self.subTest(bad_spec=bad_spec):
                with self.assertRaises(ValueError):
                    owner.EachPlayerRevealMvLossSpec(**bad_spec)


class EachPlayerRevealMvLossEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Each player reveal MV loss",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _clear_library(self, game, seat: str) -> None:
        for oid in tuple(game.state.players[seat].zones["library"]):
            game.engine.move_card(oid, "exile", log=False, semantic_events=False)

    def test_four_player_apnap_order_land_zero_split_x_and_privacy(self) -> None:
        game = self.session(80503001)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-upkeep-reveal")

        # Stage unrelated secret hand and deeper library cards for privacy checks
        secret_hand_a = self.add(game.engine, "Island", seat="A", zone="hand", ref="sentinel-hand-a")
        secret_lib_a = self.add(game.engine, "Swamp", seat="A", zone="library", ref="sentinel-lib-a")
        secret_lib_b = self.add(game.engine, "Swamp", seat="B", zone="library", ref="sentinel-lib-b")
        secret_lib_c = self.add(game.engine, "Swamp", seat="C", zone="library", ref="sentinel-lib-c")
        secret_lib_d = self.add(game.engine, "Swamp", seat="D", zone="library", ref="sentinel-lib-d")

        # Stage known top cards: A=land (MV 0), B=creature (MV 2), C=split (MV 4) or fallback, D=X card (MV 1) or fallback
        top_a = self.add(game.engine, "Plains", seat="A", zone="library", ref="top-reveal-a")
        top_b = self.add(game.engine, "Grizzly Bears", seat="B", zone="library", ref="top-reveal-b")
        try:
            top_c = self.add(game.engine, "Fire // Ice", seat="C", zone="library", ref="top-reveal-c")
            expected_c_mv = 4
            expected_c_name = "Fire // Ice"
        except KeyError:
            self.skipTest(f"Fire // Ice not present in {self.db_path.name}")
        try:
            top_d = self.add(game.engine, "Feral Hydra", seat="D", zone="library", ref="top-reveal-d")
            expected_d_mv = 1
            expected_d_name = "Feral Hydra"
        except KeyError:
            self.skipTest(f"Feral Hydra not present in {self.db_path.name}")

        # Set active player to C so APNAP order is (C, D, A, B)
        game.state.active_player = "C"
        self.checkpoint(game)
        life_before = {seat: game.state.players[seat].life for seat in "ABCD"}
        cursor = len(game.state.events)

        effect = owner.each_player_reveal_mv_loss_effect()
        result = owner.resolve_each_player_reveal_mv_loss(
            game.engine,
            effect,
            actor="A",
            source_card=source,
        )

        # Verify exact 4-player APNAP order
        self.assertEqual(result.apnap_order, ("C", "D", "A", "B"))
        self.assertEqual(
            result.life_lost_by_player,
            {"C": expected_c_mv, "D": expected_d_mv, "A": 0, "B": 2},
        )
        for seat, expected_loss in (("A", 0), ("B", 2), ("C", expected_c_mv), ("D", expected_d_mv)):
            self.assertEqual(game.state.players[seat].life, life_before[seat] - expected_loss)

        # Verify event order: reveals in APNAP order, each reveal before its life loss, no draws, no A life event
        new_events = game.state.events[cursor:]
        reveals = [ev for ev in new_events if ev.code == "library.top.reveal"]
        self.assertEqual(
            [(ev.details["player"], ev.details["card"]) for ev in reveals],
            [
                ("C", expected_c_name),
                ("D", expected_d_name),
                ("A", "Plains"),
                ("B", "Grizzly Bears"),
            ],
        )
        all_visibility = set(game.engine._all_visibility())
        self.assertTrue(all(set(ev.visibility) == all_visibility for ev in reveals))
        self.assertFalse(any(ev.code == "card.draw" for ev in new_events))

        life_events = [ev for ev in new_events if ev.code == "effect.life"]
        self.assertEqual([ev.details["player"] for ev in life_events], ["C", "D", "B"])
        for seat in ("C", "D", "B"):
            rev_idx = next(i for i, ev in enumerate(new_events) if ev.code == "library.top.reveal" and ev.details["player"] == seat)
            life_idx = next(i for i, ev in enumerate(new_events) if ev.code == "effect.life" and ev.details["player"] == seat)
            self.assertLess(rev_idx, life_idx)

        # Verify cards moved to each owner's hand and are HIDDEN in hand (no retained revealed_to)
        for seat, card in (("A", top_a), ("B", top_b), ("C", top_c), ("D", top_d)):
            self.assertEqual(card.zone, "hand")
            self.assertIn(card.object_id, game.state.players[seat].zones["hand"])
            self.assertEqual(card.revealed_to, [])
            self.assertEqual(card.known_to, [seat])

        # Privacy: revealed card names are publicly logged, while hand refs & unrelated cards stay redacted
        for principal, own_seat in (("pilot:B", "B"), ("spectator", None)):
            pkt_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            self.assertIn(expected_c_name, pkt_text)
            self.assertIn(expected_d_name, pkt_text)
            for seat, card in (("A", top_a), ("B", top_b), ("C", top_c), ("D", top_d)):
                if seat != own_seat:
                    self.assertNotIn(card.ref, pkt_text)
            for sentinel in (secret_hand_a, secret_lib_a, secret_lib_b, secret_lib_c, secret_lib_d):
                if sentinel.owner != own_seat:
                    self.assertNotIn(sentinel.ref, pkt_text)

        # Re-checkpoint after direct helper invocation so record v3 replay(load=True) checks serialized snapshot integrity
        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_empty_library_clean_noop_and_life_replacement_and_zero_life_sba_timing(self) -> None:
        game = self.session(80503002)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-edge-cases")
        try:
            self.add(game.engine, "Platinum Emperion", seat="B", ref="emperion-b")
        except KeyError:
            self.skipTest(f"Platinum Emperion not present in {self.db_path.name}")

        # Seat C has an empty library -> clean no-op
        self._clear_library(game, "C")
        # Seat A drops to <= 0 life during resolution but still receives card in hand
        game.state.players["A"].life = 1
        top_a = self.add(game.engine, "Grizzly Bears", seat="A", zone="library", ref="edge-top-a")
        top_b = self.add(game.engine, "Grizzly Bears", seat="B", zone="library", ref="edge-top-b")
        top_d = self.add(game.engine, "Grizzly Bears", seat="D", zone="library", ref="edge-top-d")

        game.state.active_player = "A"
        self.checkpoint(game)
        cursor = len(game.state.events)

        effect = owner.each_player_reveal_mv_loss_effect()
        result = owner.resolve_each_player_reveal_mv_loss(
            game.engine,
            effect,
            actor="A",
            source_card=source,
        )

        by_seat = {entry.player: entry for entry in result.outcomes}
        self.assertEqual(result.apnap_order, ("A", "B", "C", "D"))

        # Empty library C skipped cleanly
        self.assertTrue(by_seat["C"].empty_library)
        self.assertFalse(by_seat["C"].moved_to_hand)
        self.assertEqual(by_seat["C"].life_lost, 0)
        self.assertEqual(game.state.players["C"].life, 40)

        # Life replacement B prevented loss, still revealed and moved to hand
        self.assertEqual(by_seat["B"].mana_value, 2)
        self.assertEqual(by_seat["B"].life_lost, 0)
        self.assertTrue(by_seat["B"].moved_to_hand)
        self.assertEqual(game.state.players["B"].life, 40)
        self.assertEqual(top_b.zone, "hand")

        # Seat A fell to -1 mid-resolution yet still received card and D still resolved
        self.assertEqual(game.state.players["A"].life, -1)
        self.assertTrue(game.state.players["A"].in_game)
        self.assertEqual(top_a.zone, "hand")
        self.assertEqual(game.state.players["D"].life, 38)
        self.assertEqual(top_d.zone, "hand")

        reveals = [ev.details["player"] for ev in game.state.events[cursor:] if ev.code == "library.top.reveal"]
        self.assertEqual(reveals, ["A", "B", "D"])

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_wrong_actor_invalid_effect_and_rollback_hash(self) -> None:
        game = self.session(80503003)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-rollback")
        self.add(game.engine, "Grizzly Bears", seat="A", zone="library", ref="rb-top-a")
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        effect = owner.each_player_reveal_mv_loss_effect()

        # Wrong actor / mismatched stack controller rejected with state hash preserved
        with self.assertRaises(GameRuleError):
            owner.resolve_each_player_reveal_mv_loss(
                game.engine,
                effect,
                actor="B",
                source_card=source,
                stack_item=SimpleNamespace(controller="A"),
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        with self.assertRaises(GameRuleError):
            owner.resolve_each_player_reveal_mv_loss(
                game.engine,
                effect,
                actor="",
                source_card=source,
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        for bad_effect in (
            {**effect, "extra": 1},
            {**effect, owner.FIELD: 99},
            owner.each_player_reveal_mv_loss_effect(controller="B"),
        ):
            with self.subTest(bad_effect=bad_effect):
                with self.assertRaises(GameRuleError):
                    owner.resolve_each_player_reveal_mv_loss(
                        game.engine,
                        bad_effect,
                        actor="A",
                        source_card=source,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)


if __name__ == "__main__":
    unittest.main()
