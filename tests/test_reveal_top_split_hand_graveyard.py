"""Focused tests for neutral reveal-top-N split 1 hand / rest graveyard with optional life gain."""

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
from quorune.compiler.reveal_top_split_hand_graveyard_templates import (
    reveal_top_split_hand_graveyard_body_template,
    reveal_top_split_hand_graveyard_template,
    reveal_top_split_hand_graveyard_trigger_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import reveal_top_split_hand_graveyard as owner
from quorune.rules.capabilities import load_default_capability_registry

TARGET_ORACLE_ID = "a07ceaca-9964-4c24-937e-090b6643b327"
EXACT_ETB_LINE = (
    "When this creature enters, reveal the top two cards of your library. "
    "Put one of them into your hand and the other into your graveyard. "
    "If you put an artifact card into your hand this way, you gain 3 life."
)
EXACT_BODY = (
    "Reveal the top two cards of your library. "
    "Put one of them into your hand and the other into your graveyard. "
    "If you put an artifact card into your hand this way, you gain 3 life."
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


class RevealTopSplitHandGraveyardUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_compilation_generalization_and_negative_wordings(self) -> None:
        compiled = reveal_top_split_hand_graveyard_template(EXACT_ETB_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertIn("cr-119-life", mechanics)
        expected_effect = owner.reveal_top_split_hand_graveyard_effect(
            look_count=2,
            controller="$controller",
            bonus_card_type="artifact",
            bonus_life_gain=3,
        )
        self.assertEqual(effects, (expected_effect,))
        self.assertEqual(
            owner.reveal_top_split_hand_graveyard_node_capabilities(effects, target_schema),
            owner.DEPENDENCIES,
        )

        # Body helper matches with or without trailing period / 'of them'
        self.assertEqual(reveal_top_split_hand_graveyard_body_template(EXACT_BODY), compiled)
        self.assertEqual(
            reveal_top_split_hand_graveyard_body_template(
                "Reveal the top two cards of your library. "
                "Put one into your hand and the rest into your graveyard. "
                "If you put an artifact card into your hand this way, you gain 3 life"
            ),
            compiled,
        )

        # Generalized top-N with and without bonus life gain
        top4_no_bonus = reveal_top_split_hand_graveyard_body_template(
            "Reveal the top four cards of your library. Put one of them into your hand and the rest into your graveyard."
        )
        self.assertIsNotNone(top4_no_bonus)
        self.assertEqual(
            top4_no_bonus[1],
            (owner.reveal_top_split_hand_graveyard_effect(look_count=4),),
        )
        self.assertEqual(
            owner.reveal_top_split_hand_graveyard_node_capabilities(top4_no_bonus[1], top4_no_bonus[2]),
            owner.BASE_DEPENDENCIES,
        )
        self.assertNotIn("cr-119-life", top4_no_bonus[3])

        top3_creature = reveal_top_split_hand_graveyard_body_template(
            "Reveal the top 3 cards of your library. Put one of them into your hand and the rest of the cards into your graveyard. "
            "If you put a creature card into your hand this way, you gain 2 life."
        )
        self.assertIsNotNone(top3_creature)
        self.assertEqual(
            top3_creature[1],
            (owner.reveal_top_split_hand_graveyard_effect(look_count=3, bonus_card_type="creature", bonus_life_gain=2),),
        )

        # Trigger binding wrapper accepts battlefield permanent.enter self trigger only
        for good_variant in (None, "self", "source_enters"):
            good_binding = SimpleNamespace(
                event=SimpleNamespace(value="permanent.enter"),
                active_zone="battlefield",
                variant=good_variant,
            )
            self.assertEqual(reveal_top_split_hand_graveyard_trigger_template(good_binding, EXACT_BODY), compiled)

        for bad_binding in (
            SimpleNamespace(event=SimpleNamespace(value="permanent.enter"), active_zone="graveyard", variant="self"),
            SimpleNamespace(event=SimpleNamespace(value="step.begin"), active_zone="battlefield", variant="self"),
            SimpleNamespace(event=SimpleNamespace(value="permanent.enter"), active_zone="battlefield", variant="other"),
            None,
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(reveal_top_split_hand_graveyard_trigger_template(bad_binding, EXACT_BODY))

        # Non-permanent or unknown source_is_permanent fails closed on ETB template
        self.assertIsNone(reveal_top_split_hand_graveyard_template(EXACT_ETB_LINE, source_is_permanent=False))
        self.assertIsNone(reveal_top_split_hand_graveyard_template(EXACT_ETB_LINE, source_is_permanent=None))

        # Negative nearby wordings must all fail closed
        bad_clauses = (
            "",
            "When this creature enters, look at the top two cards of your library. Put one of them into your hand and the other into your graveyard. If you put an artifact card into your hand this way, you gain 3 life.",
            "When this creature enters, reveal the top one card of your library. Put one of them into your hand and the other into your graveyard.",
            "When this creature enters, reveal the top three cards of your library. Put one of them into your hand and the other into your graveyard.",
            "When this creature enters, reveal the top X cards of your library. Put one of them into your hand and the rest into your graveyard.",
            "When this creature enters, reveal the top two cards of your library. Put two of them into your hand and the rest into your graveyard.",
            "When this creature enters, reveal the top two cards of your library. Put one of them into your hand and the other on the bottom of your library.",
            "When this creature enters, reveal the top two cards of your library. Put one of them into your hand and the other into exile.",
            "When this creature enters, reveal the top two cards of your library. You may put one of them into your hand and the other into your graveyard.",
            "When this creature enters, reveal the top two cards of your library. Put one of them into your hand and the other into your graveyard. If you put a artifact card into your hand this way, you gain 3 life.",
            "When this creature enters, reveal the top two cards of your library. Put one of them into your hand and the other into your graveyard. If you put an creature card into your hand this way, you gain 3 life.",
            "When this creature enters, reveal the top two cards of your library. Put one of them into your hand and the other into your graveyard. If you put an artifact card into your graveyard this way, you gain 3 life.",
            "When this creature enters, reveal the top two cards of your library. Put one of them into your hand and the other into your graveyard. If you put an artifact card into your hand this way, you gain 0 life.",
            "When this creature enters, reveal the top two cards of your library. Put one of them into your hand and the other into your graveyard. If you put an artifact card into your hand this way, you lose 3 life.",
            "When this creature enters, reveal the top two cards of your library. Put one of them into your hand and the other into your graveyard. If you put an artifact card into your hand this way, you gain 3 life, then draw a card.",
            "When this creature dies, reveal the top two cards of your library. Put one of them into your hand and the other into your graveyard.",
        )
        for bad in bad_clauses:
            with self.subTest(bad=bad):
                self.assertIsNone(reveal_top_split_hand_graveyard_template(bad, source_is_permanent=True))

    def test_oracle_db_text_matches_template_reveal_top_split_hand_graveyard(self) -> None:
        try:
            record = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Card {TARGET_ORACLE_ID} not present in {self.db_path.name}")
        self.assertIn("Flying", record.keywords)
        lines = [line.strip() for line in record.oracle_text.splitlines() if line.strip()]
        self.assertIn(EXACT_ETB_LINE, lines)
        compiled = reveal_top_split_hand_graveyard_template(EXACT_ETB_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        self.assertEqual(compiled[0], owner.TEMPLATE)
        self.assertEqual(
            owner.reveal_top_split_hand_graveyard_node_capabilities(compiled[1], compiled[2]),
            owner.DEPENDENCIES,
        )

    def test_program_and_spec_invariants(self) -> None:
        effect = owner.reveal_top_split_hand_graveyard_effect(
            look_count=2,
            bonus_card_type="artifact",
            bonus_life_gain=3,
        )
        base_program = {
            "event": "permanent.enter",
            "active_zone": "battlefield",
            "variant": "self",
            "cost_schema": None,
            "target_schema": None,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        self.assertEqual(
            owner.reveal_top_split_hand_graveyard_runtime_dependencies(SimpleNamespace(**base_program)),
            owner.DEPENDENCIES,
        )
        self.assertTrue(owner.is_closed_reveal_top_split_hand_graveyard_program(SimpleNamespace(**base_program)))
        self.assertEqual(
            owner.reveal_top_split_hand_graveyard_runtime_dependencies(
                SimpleNamespace(**{**base_program, "event": "resolve", "active_zone": "stack", "variant": None})
            ),
            owner.DEPENDENCIES,
        )

        for mutation in (
            {"event": "step.begin"},
            {"active_zone": "graveyard"},
            {"variant": "other"},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: 99},)},
            {"effects": (owner.reveal_top_split_hand_graveyard_effect(controller="A"),)},
        ):
            with self.subTest(mutation=mutation):
                self.assertFalse(
                    owner.is_closed_reveal_top_split_hand_graveyard_program(
                        SimpleNamespace(**{**base_program, **mutation})
                    )
                )
                with self.assertRaises(ValueError):
                    owner.reveal_top_split_hand_graveyard_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

        for bad_spec in (
            {"controller": ""},
            {"look_count": 1},
            {"look_count": True},
            {"public_reveal": False},
            {"hand_count": 2},
            {"remainder_destination": "exile"},
            {"bonus_card_type": "tribal"},
            {"bonus_card_type": "artifact", "bonus_life_gain": 0},
            {"bonus_card_type": "artifact", "bonus_life_gain": None},
            {"bonus_card_type": None, "bonus_life_gain": 3},
        ):
            with self.subTest(bad_spec=bad_spec):
                with self.assertRaises(ValueError):
                    owner.RevealTopSplitHandGraveyardSpec(**bad_spec)


class RevealTopSplitHandGraveyardEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Reveal top split hand graveyard",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _clear_library(self, game, seat: str) -> None:
        for oid in tuple(game.state.players[seat].zones["library"]):
            game.engine.move_card(oid, "exile", log=False, semantic_events=False)

    def test_top_two_artifact_to_hand_grants_life_with_public_reveal_and_private_hand(self) -> None:
        game = self.session(80504001)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-split-art-hand")
        secret_hand_a = self.add(game.engine, "Island", seat="A", zone="hand", ref="sentinel-hand-a")
        secret_lib_a = self.add(game.engine, "Swamp", seat="A", zone="library", ref="sentinel-lib-a")
        try:
            gy_card = self.add(game.engine, "Grizzly Bears", seat="A", zone="library", ref="split-second-card")
            art_card = self.add(game.engine, "Sol Ring", seat="A", zone="library", ref="split-top-artifact")
        except KeyError:
            self.skipTest(f"Sol Ring not present in {self.db_path.name}")

        self.checkpoint(game)
        life_before = game.state.players["A"].life
        cursor = len(game.state.events)

        effect = owner.reveal_top_split_hand_graveyard_effect(
            look_count=2,
            bonus_card_type="artifact",
            bonus_life_gain=3,
        )
        result = owner.resolve_reveal_top_split_hand_graveyard(
            game.engine,
            effect,
            actor="A",
            selected_hand_ref=art_card.ref,
            source_card=source,
        )

        self.assertEqual(result.revealed_refs, (art_card.ref, gy_card.ref))
        self.assertEqual(result.revealed_names, ("Sol Ring", "Grizzly Bears"))
        self.assertEqual(result.hand_ref, art_card.ref)
        self.assertTrue(result.hand_in_hand)
        self.assertEqual(result.hand_destination, "hand")
        self.assertEqual(result.graveyard_refs, (gy_card.ref,))
        self.assertEqual(result.graveyard_destinations, ("graveyard",))
        self.assertTrue(result.hand_matched_bonus_type)
        self.assertEqual(result.bonus_life_requested, 3)
        self.assertEqual(result.bonus_life_gained, 3)
        self.assertFalse(result.short_library)

        self.assertEqual(game.state.players["A"].life, life_before + 3)
        self.assertEqual(art_card.zone, "hand")
        self.assertEqual(gy_card.zone, "graveyard")
        self.assertEqual(art_card.revealed_to, [])
        self.assertEqual(art_card.known_to, ["A"])

        new_events = game.state.events[cursor:]
        reveals = [ev for ev in new_events if ev.code == "library.reveal"]
        self.assertEqual(len(reveals), 1)
        all_visibility = set(game.engine._all_visibility())
        self.assertEqual(set(reveals[0].visibility), all_visibility)
        self.assertEqual(
            [entry["name"] for entry in reveals[0].details["cards"]],
            ["Sol Ring", "Grizzly Bears"],
        )
        self.assertFalse(any(ev.code == "card.draw" for ev in new_events))

        selection_events = [ev for ev in new_events if ev.code == "library.selection"]
        self.assertEqual(len(selection_events), 1)
        self.assertNotIn(art_card.ref, json.dumps(selection_events[0].details))

        life_events = [ev for ev in new_events if ev.code == "effect.life"]
        self.assertEqual(len(life_events), 1)
        self.assertEqual(life_events[0].details["player"], "A")
        self.assertEqual(life_events[0].details["delta"], 3)

        # Public reveal names are visible, while unrelated hand and deeper library sentinels stay redacted.
        for principal in ("pilot:B", "spectator"):
            pkt_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            self.assertIn("Sol Ring", pkt_text)
            self.assertIn("Grizzly Bears", pkt_text)
            self.assertNotIn(secret_hand_a.ref, pkt_text)
            self.assertNotIn(secret_lib_a.ref, pkt_text)

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_top_two_nonartifact_to_hand_grants_no_life(self) -> None:
        game = self.session(80504002)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-split-nonart-hand")
        try:
            art_card = self.add(game.engine, "Sol Ring", seat="A", zone="library", ref="split-second-art")
            nonart_card = self.add(game.engine, "Grizzly Bears", seat="A", zone="library", ref="split-top-bear")
        except KeyError:
            self.skipTest(f"Sol Ring not present in {self.db_path.name}")

        self.checkpoint(game)
        life_before = game.state.players["A"].life
        cursor = len(game.state.events)

        effect = owner.reveal_top_split_hand_graveyard_effect(
            look_count=2,
            bonus_card_type="artifact",
            bonus_life_gain=3,
        )
        result = owner.resolve_reveal_top_split_hand_graveyard(
            game.engine,
            effect,
            actor="A",
            selected_hand_ref=nonart_card.ref,
            source_card=source,
        )

        self.assertTrue(result.hand_in_hand)
        self.assertFalse(result.hand_matched_bonus_type)
        self.assertEqual(result.bonus_life_requested, 0)
        self.assertEqual(result.bonus_life_gained, 0)
        self.assertEqual(game.state.players["A"].life, life_before)
        self.assertEqual(nonart_card.zone, "hand")
        self.assertEqual(nonart_card.revealed_to, [])
        self.assertEqual(nonart_card.known_to, ["A"])
        self.assertEqual(art_card.zone, "graveyard")
        self.assertFalse(any(ev.code == "effect.life" for ev in game.state.events[cursor:]))

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_generalized_top_four_split_one_hand_three_graveyard(self) -> None:
        game = self.session(80504003)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-split-top4")
        c4 = self.add(game.engine, "Plains", seat="A", zone="library", ref="split4-card-4")
        c3 = self.add(game.engine, "Island", seat="A", zone="library", ref="split4-card-3")
        c2 = self.add(game.engine, "Swamp", seat="A", zone="library", ref="split4-card-2")
        c1 = self.add(game.engine, "Grizzly Bears", seat="A", zone="library", ref="split4-card-1")

        self.checkpoint(game)
        life_before = game.state.players["A"].life

        effect = owner.reveal_top_split_hand_graveyard_effect(
            look_count=4,
            bonus_card_type="creature",
            bonus_life_gain=2,
        )
        result = owner.resolve_reveal_top_split_hand_graveyard(
            game.engine,
            effect,
            actor="A",
            selected_hand_ref=c1.ref,
            source_card=source,
        )

        self.assertEqual(result.revealed_refs, (c1.ref, c2.ref, c3.ref, c4.ref))
        self.assertEqual(result.graveyard_refs, (c2.ref, c3.ref, c4.ref))
        self.assertEqual(c1.zone, "hand")
        self.assertEqual(c1.revealed_to, [])
        self.assertEqual(c1.known_to, ["A"])
        for gy_card in (c2, c3, c4):
            self.assertEqual(gy_card.zone, "graveyard")
        self.assertEqual(game.state.players["A"].life, life_before + 2)
        self.assertFalse(result.short_library)

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_short_libraries_zero_and_one_card(self) -> None:
        # 0-card library: clean no-op
        game_zero = self.session(80504004)
        source_zero = self.add(game_zero.engine, "Grizzly Bears", seat="A", ref="src-split-zero")
        self._clear_library(game_zero, "A")
        self.checkpoint(game_zero)
        before_zero = authoritative_state_hash(game_zero.state)
        cursor_zero = len(game_zero.state.events)

        effect = owner.reveal_top_split_hand_graveyard_effect(
            look_count=2,
            bonus_card_type="artifact",
            bonus_life_gain=3,
        )
        result_zero = owner.resolve_reveal_top_split_hand_graveyard(
            game_zero.engine,
            effect,
            actor="A",
            source_card=source_zero,
        )
        self.assertTrue(result_zero.short_library)
        self.assertEqual(result_zero.revealed_refs, ())
        self.assertIsNone(result_zero.hand_ref)
        self.assertEqual(result_zero.graveyard_refs, ())
        self.assertEqual(result_zero.bonus_life_gained, 0)
        self.assertEqual(game_zero.state.events[cursor_zero:], [])
        self.assertEqual(authoritative_state_hash(game_zero.state), before_zero)
        replayed_zero = self.replay(game_zero, load=True)
        self.assertEqual(authoritative_state_hash(replayed_zero.state), before_zero)

        # 1-card library: auto-selects lone card to private hand, empty graveyard move, grants life
        game_one = self.session(80504005)
        source_one = self.add(game_one.engine, "Grizzly Bears", seat="A", ref="src-split-one")
        self._clear_library(game_one, "A")
        try:
            only_card = self.add(game_one.engine, "Sol Ring", seat="A", zone="library", ref="split-only-art")
        except KeyError:
            self.skipTest(f"Sol Ring not present in {self.db_path.name}")

        self.checkpoint(game_one)
        life_before = game_one.state.players["A"].life
        result_one = owner.resolve_reveal_top_split_hand_graveyard(
            game_one.engine,
            effect,
            actor="A",
            source_card=source_one,
        )
        self.assertTrue(result_one.short_library)
        self.assertEqual(result_one.revealed_refs, (only_card.ref,))
        self.assertEqual(result_one.hand_ref, only_card.ref)
        self.assertTrue(result_one.hand_in_hand)
        self.assertEqual(result_one.graveyard_refs, ())
        self.assertEqual(result_one.bonus_life_gained, 3)
        self.assertEqual(game_one.state.players["A"].life, life_before + 3)
        self.assertEqual(only_card.zone, "hand")
        self.assertEqual(only_card.revealed_to, [])
        self.assertEqual(only_card.known_to, ["A"])

        self.checkpoint(game_one)
        expected_one = authoritative_state_hash(game_one.state)
        replayed_one = self.replay(game_one, load=True)
        self.assertEqual(authoritative_state_hash(replayed_one.state), expected_one)

    def test_life_prohibition_and_replaced_hand_destination_suppress_bonus_life(self) -> None:
        game = self.session(80504006)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-split-replace")
        try:
            self.add(game.engine, "Platinum Emperion", seat="A", ref="emperion-a")
            gy_card = self.add(game.engine, "Grizzly Bears", seat="A", zone="library", ref="rep-second")
            art_card = self.add(game.engine, "Sol Ring", seat="A", zone="library", ref="rep-top-art")
        except KeyError:
            self.skipTest(f"Required card missing in {self.db_path.name}")

        self.checkpoint(game)
        life_before = game.state.players["A"].life
        effect = owner.reveal_top_split_hand_graveyard_effect(
            look_count=2,
            bonus_card_type="artifact",
            bonus_life_gain=3,
        )
        result = owner.resolve_reveal_top_split_hand_graveyard(
            game.engine,
            effect,
            actor="A",
            selected_hand_ref=art_card.ref,
            source_card=source,
        )
        self.assertTrue(result.hand_in_hand)
        self.assertTrue(result.hand_matched_bonus_type)
        self.assertEqual(result.bonus_life_requested, 3)
        self.assertEqual(result.bonus_life_gained, 0)
        self.assertEqual(game.state.players["A"].life, life_before)
        self.assertEqual(art_card.zone, "hand")
        self.assertEqual(gy_card.zone, "graveyard")

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_wrong_actor_invalid_selection_and_rollback_hash(self) -> None:
        game = self.session(80504007)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-split-rollback")
        self.add(game.engine, "Plains", seat="A", zone="library", ref="rb-second")
        self.add(game.engine, "Island", seat="A", zone="library", ref="rb-top")
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        effect = owner.reveal_top_split_hand_graveyard_effect(
            look_count=2,
            bonus_card_type="artifact",
            bonus_life_gain=3,
        )

        # Wrong actor / mismatched stack controller / empty actor
        with self.assertRaises(GameRuleError):
            owner.resolve_reveal_top_split_hand_graveyard(
                game.engine,
                effect,
                actor="B",
                selected_hand_ref="rb-top",
                source_card=source,
                stack_item=SimpleNamespace(controller="A"),
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        with self.assertRaises(GameRuleError):
            owner.resolve_reveal_top_split_hand_graveyard(
                game.engine,
                effect,
                actor="",
                selected_hand_ref="rb-top",
                source_card=source,
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Missing or out-of-prefix selection on 2-card reveal
        for bad_ref in (None, "not-in-prefix", "sentinel-missing"):
            with self.subTest(bad_ref=bad_ref):
                with self.assertRaises(GameRuleError):
                    owner.resolve_reveal_top_split_hand_graveyard(
                        game.engine,
                        effect,
                        actor="A",
                        selected_hand_ref=bad_ref,
                        source_card=source,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Malformed effect descriptors
        for bad_effect in (
            {**effect, "extra": 1},
            {**effect, owner.FIELD: 99},
            owner.reveal_top_split_hand_graveyard_effect(controller="B"),
        ):
            with self.subTest(bad_effect=bad_effect):
                with self.assertRaises(GameRuleError):
                    owner.resolve_reveal_top_split_hand_graveyard(
                        game.engine,
                        bad_effect,
                        actor="A",
                        selected_hand_ref="rb-top",
                        source_card=source,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)


if __name__ == "__main__":
    unittest.main()
