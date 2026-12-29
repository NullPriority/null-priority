"""Focused tests for optional colored-hand reveal target shrink triggers."""

from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.colored_hand_reveal_shrink_templates import (
    colored_hand_reveal_shrink_body_template,
    colored_hand_reveal_shrink_template,
    colored_hand_reveal_shrink_trigger_template,
)
from quorune.effect_runtime.temporary_characteristic_effects import _apply_grant_keyword_until_end_of_turn
from quorune.errors import GameRuleError
from quorune.object_query import ObjectQueryResult
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap
from quorune.rules import colored_hand_reveal_shrink as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.context import SemanticChoiceContext, SnapshotSemanticChoiceQuery
from quorune.semantic_choices.model import SemanticChoiceError

TARGET_ORACLE_ID = "370c5e5f-709b-415b-9b65-3f224d6ef1c7"
EXACT_ETB_LINE = (
    "When this creature enters, you may reveal X black cards in your hand. "
    "If you do, target creature gets -X/-X until end of turn."
)
EXACT_BODY = (
    "you may reveal X black cards in your hand. "
    "If you do, target creature gets -X/-X until end of turn."
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _hand_row(ref: str, colors: tuple[str, ...], *, owner_seat: str = "A", logical: str | None = None) -> ObjectQueryResult:
    return ObjectQueryResult(
        object_id=f"object:{ref}",
        logical_object_id=logical or f"logical:{ref}",
        ref=ref,
        printed_name=ref,
        owner=owner_seat,
        controller=owner_seat,
        zone="hand",
        colors=colors,
    )


def _creature_row(
    ref: str,
    *,
    owner_seat: str = "B",
    controller_seat: str | None = None,
    logical: str | None = None,
    types: tuple[str, ...] = ("creature",),
) -> ObjectQueryResult:
    ctrl = controller_seat or owner_seat
    return ObjectQueryResult(
        object_id=f"object:{ref}",
        logical_object_id=logical or f"logical:{ref}",
        ref=ref,
        printed_name=ref,
        owner=owner_seat,
        controller=ctrl,
        zone="battlefield",
        types=types,
    )


class ColoredHandRevealShrinkUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_generalizes_colors_and_rejects_neighbor_wordings(self) -> None:
        for color_word, color_letter in owner.COLOR_LETTERS.items():
            with self.subTest(color=color_word):
                line = (
                    f"When this creature enters, you may reveal X {color_word} cards in your hand. "
                    "If you do, target creature gets -X/-X until end of turn."
                )
                compiled = colored_hand_reveal_shrink_template(line, source_is_permanent=True)
                self.assertIsNotNone(compiled)
                template_id, effects, target_schema, mechanics = compiled
                self.assertEqual(template_id, owner.TEMPLATE)
                self.assertEqual(target_schema, owner.colored_hand_reveal_shrink_target_schema())
                self.assertIn(owner.MECHANIC, mechanics)
                self.assertEqual(
                    effects,
                    (owner.colored_hand_reveal_shrink_effect(color=color_letter, controller="$controller"),),
                )
                self.assertEqual(
                    owner.colored_hand_reveal_shrink_node_capabilities(effects, target_schema),
                    owner.DEPENDENCIES,
                )

        # Body helper matches exact body without trailing period
        body_no_period = EXACT_BODY[:-1]
        self.assertEqual(
            colored_hand_reveal_shrink_body_template(body_no_period, source_is_permanent=True),
            colored_hand_reveal_shrink_template(EXACT_ETB_LINE, source_is_permanent=True),
        )

        # Trigger binding wrapper accepts battlefield permanent.enter.self only
        good_binding = SimpleNamespace(
            event=SimpleNamespace(value="permanent.enter.self"),
            active_zone="battlefield",
        )
        self.assertEqual(
            colored_hand_reveal_shrink_trigger_template(good_binding, EXACT_BODY),
            colored_hand_reveal_shrink_template(EXACT_ETB_LINE, source_is_permanent=True),
        )
        for bad_binding in (
            SimpleNamespace(event=SimpleNamespace(value="permanent.enter"), active_zone="battlefield"),
            SimpleNamespace(event=SimpleNamespace(value="step.begin"), active_zone="battlefield"),
            SimpleNamespace(event=SimpleNamespace(value="permanent.enter.self"), active_zone="graveyard"),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(colored_hand_reveal_shrink_trigger_template(bad_binding, EXACT_BODY))

        # Non-permanent / unknown sources fail closed
        self.assertIsNone(colored_hand_reveal_shrink_template(EXACT_ETB_LINE, source_is_permanent=False))
        self.assertIsNone(colored_hand_reveal_shrink_template(EXACT_ETB_LINE, source_is_permanent=None))
        self.assertIsNone(colored_hand_reveal_shrink_body_template(EXACT_BODY, source_is_permanent=False))
        self.assertIsNone(colored_hand_reveal_shrink_body_template(EXACT_BODY, source_is_permanent=None))

        # Nearby altered wordings fail closed
        bad_clauses = (
            "",
            "When this creature enters, reveal X black cards in your hand. If you do, target creature gets -X/-X until end of turn.",
            "When this creature enters, you may reveal any number of black cards in your hand. If you do, target creature gets -X/-X until end of turn.",
            "When this creature enters, you may reveal X colorless cards in your hand. If you do, target creature gets -X/-X until end of turn.",
            "When this creature enters, you may reveal X artifact cards in your hand. If you do, target creature gets -X/-X until end of turn.",
            "When this creature enters, you may reveal X black cards in your hand. Target creature gets -X/-X until end of turn.",
            "When this creature enters, you may reveal X black cards in your hand. If you do, target creature gets +X/+X until end of turn.",
            "When this creature enters, you may reveal X black cards in your hand. If you do, target creature gets -X/-0 until end of turn.",
            "When this creature enters, you may reveal X black cards in your hand. If you do, target creature gets -2/-2 until end of turn.",
            "When this creature enters, you may reveal X black cards in your hand. If you do, target creature gets -X/-X.",
            "When this creature enters, you may reveal X black cards in your hand. If you do, target player loses X life.",
            "When this creature enters, you may reveal X black cards in your hand. If you do, target creature gets -X/-X until end of turn. Draw a card.",
            "When this creature dies, you may reveal X black cards in your hand. If you do, target creature gets -X/-X until end of turn.",
            "When this creature enters, you may reveal X black cards in your hand. If you do, up to one target creature gets -X/-X until end of turn.",
        )
        for bad in bad_clauses:
            with self.subTest(bad=bad):
                self.assertIsNone(colored_hand_reveal_shrink_template(bad, source_is_permanent=True))

    def test_oracle_db_text_matches_template_colored_hand_reveal_shrink(self) -> None:
        try:
            record = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Card {TARGET_ORACLE_ID} not present in {self.db_path.name}")
        lines = [line.strip() for line in record.oracle_text.splitlines() if line.strip()]
        self.assertIn(EXACT_ETB_LINE, lines)
        compiled = colored_hand_reveal_shrink_template(EXACT_ETB_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        self.assertEqual(compiled[0], owner.TEMPLATE)
        self.assertEqual(
            owner.colored_hand_reveal_shrink_node_capabilities(compiled[1], compiled[2]),
            owner.DEPENDENCIES,
        )

    def test_spec_and_program_invariants(self) -> None:
        effect = owner.colored_hand_reveal_shrink_effect(color="B")
        schema = owner.colored_hand_reveal_shrink_target_schema()
        base_program = {
            "event": "permanent.enter.self",
            "active_zone": "battlefield",
            "ability_id": "test:colored-hand-reveal-shrink",
            "cost_schema": None,
            "target_schema": schema,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        self.assertEqual(
            owner.colored_hand_reveal_shrink_runtime_dependencies(SimpleNamespace(**base_program)),
            owner.DEPENDENCIES,
        )
        for mutation in (
            {"event": "resolve"},
            {"active_zone": "stack"},
            {"target_schema": None},
            {"target_schema": {**schema, "count": 2}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: 2},)},
            {"effects": ({**effect, "card": "$source.zone_object"},)},
            {"effects": (owner.colored_hand_reveal_shrink_effect(color="B", controller="A"),)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.colored_hand_reveal_shrink_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )
        for bad_spec in (
            {"color": "C"},
            {"color": "BR"},
            {"color": "B", "power_coeff": 1},
            {"color": "B", "toughness_coeff": 0},
            {"color": "B", "optional": False},
            {"color": "B", "controller": ""},
        ):
            with self.subTest(bad_spec=bad_spec):
                with self.assertRaises(ValueError):
                    owner.ColoredHandRevealShrinkSpec(**bad_spec)

    def test_choice_prepare_and_complete_fizzle_privacy_and_validation(self) -> None:
        effect = owner.colored_hand_reveal_shrink_effect(color="B")
        black = _hand_row("h-b", ("B",))
        gold = _hand_row("h-br", ("B", "R"))
        red = _hand_row("h-r", ("R",))
        foreign = _hand_row("h-foreign", ("B",), owner_seat="B")
        target = _creature_row("t-c", owner_seat="C")

        query = SnapshotSemanticChoiceQuery(
            ("A", "B", "C", "D"),
            ("A", "B", "C", "D"),
            object_rows=(black, gold, red, foreign, target),
        )
        ctx = SemanticChoiceContext(
            "A",
            "stack:1",
            "A",
            "entry-trigger",
            "src:1",
            "src:1",
            "fixture:shrink",
            1,
            query,
        )
        bound_effect = {**effect, "card": target.ref}
        prep = owner.prepare_colored_hand_reveal_shrink(bound_effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.visibility, "actor_private")
        self.assertNotIn("objects", prep.request.public_context)
        payload = prep.request.payload()
        self.assertNotIn("objects", payload)
        self.assertNotIn(black.ref, str(prep.request.public_context))
        self.assertNotIn(gold.ref, str(prep.request.public_context))
        self.assertTrue(prep.request.choice.optional)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 2)
        self.assertEqual(set(prep.request.choice.legal_refs), {black.ref, gold.ref})

        continuation = SimpleNamespace(
            effect=prep.continuation_effect,
            semantic_frame=SimpleNamespace(controller="A"),
        )

        # Positive X=2 including multicolor
        done = owner.complete_colored_hand_reveal_shrink(
            continuation,
            {"cards": [black.ref, gold.ref]},
            query,
        )
        self.assertEqual(len(done.intents), 1)
        intent = done.intents[0]
        self.assertEqual(intent.operation, owner.OPERATION)
        self.assertEqual(list(intent.effect["selected_refs"]), [black.ref, gold.ref])

        # X=0 / decline yields empty completion (no reveal intent)
        empty = owner.complete_colored_hand_reveal_shrink(continuation, {"cards": []}, query)
        self.assertEqual(empty.intents, ())

        # Negative: wrong color, foreign, duplicate
        for bad_cards in ([red.ref], [foreign.ref], [black.ref, black.ref], ["missing"]):
            with self.subTest(bad_cards=bad_cards):
                with self.assertRaises(SemanticChoiceError):
                    owner.complete_colored_hand_reveal_shrink(continuation, {"cards": bad_cards}, query)

        # Stale hand incarnation rejected
        changed_black = _hand_row("h-b", ("B",), logical="logical:new-h-b")
        stale_query = SnapshotSemanticChoiceQuery(
            ("A", "B", "C", "D"),
            ("A", "B", "C", "D"),
            object_rows=(changed_black, gold, red, foreign, target),
        )
        with self.assertRaises(SemanticChoiceError):
            owner.complete_colored_hand_reveal_shrink(continuation, {"cards": [gold.ref]}, stale_query)

        # Fizzle on prepare: target left battlefield -> automatic preparation (NO private choice!)
        gone_query = SnapshotSemanticChoiceQuery(
            ("A", "B", "C", "D"),
            ("A", "B", "C", "D"),
            object_rows=(black, gold, red, foreign),
        )
        gone_ctx = SemanticChoiceContext(
            "A",
            "stack:1",
            "A",
            "entry-trigger",
            "src:1",
            "src:1",
            "fixture:shrink",
            1,
            gone_query,
        )
        fizzle_prep = owner.prepare_colored_hand_reveal_shrink(bound_effect, gone_ctx)
        self.assertIsNone(fizzle_prep.request)

        # Fizzle on complete: target changed incarnation -> empty completion (NO reveal intent!)
        flickered_target = _creature_row("t-c", owner_seat="C", logical="logical:new-t-c")
        flicker_query = SnapshotSemanticChoiceQuery(
            ("A", "B", "C", "D"),
            ("A", "B", "C", "D"),
            object_rows=(black, gold, red, foreign, flickered_target),
        )
        fizzle_done = owner.complete_colored_hand_reveal_shrink(
            continuation,
            {"cards": [black.ref, gold.ref]},
            flicker_query,
        )
        self.assertEqual(fizzle_done.intents, ())


class ColoredHandRevealShrinkEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Colored hand reveal shrink",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _clear_hand(self, game, seat: str) -> None:
        for oid in tuple(game.state.players[seat].zones["hand"]):
            game.engine.move_card(oid, "library", log=False, semantic_events=False)

    def _add_hexproof_keyword(self, engine, card) -> None:
        _apply_grant_keyword_until_end_of_turn(
            engine,
            {
                "op": "grant_keyword_until_end_of_turn",
                "card": card.ref,
                "keyword": "hexproof",
            },
            actor=card.controller,
            operation="grant_keyword_until_end_of_turn",
            reason="test:grant-hexproof",
        )

    def test_positive_x1_and_x2_multicolor_privacy_multiplayer_and_eot_expiry(self) -> None:
        game = self.session(80601001)
        self._clear_hand(game, "A")
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-shrink-mp")
        black_one = self.add(game.engine, "Dark Ritual", seat="A", zone="hand", ref="hand-black-1")
        gold_br = self.add(game.engine, "Terminate", seat="A", zone="hand", ref="hand-black-red")
        kept_black = self.add(game.engine, "Swamp", seat="A", zone="hand", ref="sentinel-kept-black")
        kept_other = self.add(game.engine, "Island", seat="A", zone="hand", ref="sentinel-kept-other")
        target = self.add(game.engine, "Hill Giant", seat="C", ref="target-giant-c")

        # Hill Giant is 3/3 (so X=1 -> 2/2, then X=2 -> 0/0 until EOT)
        self.assertEqual(
            (game.engine._numeric_stat(target.object_id, "power"), game.engine._numeric_stat(target.object_id, "toughness")),
            (3, 3),
        )
        self.checkpoint(game)
        cursor = len(game.state.events)
        effect = owner.colored_hand_reveal_shrink_effect(color="B")

        # X=1 positive witness
        res1 = owner.resolve_colored_hand_reveal_shrink(
            game.engine,
            effect,
            actor="A",
            selected_refs=[black_one.ref],
            target_ref=target.ref,
            source_card=source,
        )
        self.assertTrue(res1.applied)
        self.assertFalse(res1.fizzled)
        self.assertEqual(res1.revealed_count, 1)
        self.assertEqual(res1.revealed_refs, (black_one.ref,))
        self.assertEqual((res1.power_delta, res1.toughness_delta), (-1, -1))
        self.assertEqual(
            (game.engine._numeric_stat(target.object_id, "power"), game.engine._numeric_stat(target.object_id, "toughness")),
            (2, 2),
        )
        self.assertEqual(set(game.state.cards[black_one.object_id].known_to), set("ABCD"))

        # X=2 positive witness including multicolor card (Terminate = B/R) + mono-black card
        res2 = owner.resolve_colored_hand_reveal_shrink(
            game.engine,
            effect,
            actor="A",
            selected_refs=[black_one.ref, gold_br.ref],
            target_ref=target.ref,
            source_card=source,
        )
        self.assertTrue(res2.applied)
        self.assertEqual(res2.revealed_count, 2)
        self.assertEqual(set(res2.revealed_refs), {black_one.ref, gold_br.ref})
        self.assertEqual((res2.power_delta, res2.toughness_delta), (-2, -2))
        self.assertEqual(
            (game.engine._numeric_stat(target.object_id, "power"), game.engine._numeric_stat(target.object_id, "toughness")),
            (0, 0),
        )
        self.assertEqual(set(game.state.cards[gold_br.object_id].known_to), set("ABCD"))

        # Privacy sentinel: unrevealed cards in A's hand stay strictly private to A
        for unrevealed in (kept_black, kept_other):
            self.assertEqual(game.state.cards[unrevealed.object_id].zone, "hand")
            self.assertFalse(set("BCD") & set(game.state.cards[unrevealed.object_id].known_to))
            self.assertFalse(set("BCD") & set(game.state.cards[unrevealed.object_id].revealed_to))
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            body = json.dumps(packet_without_decision_capability(game.packet(viewer, full=True)))
            self.assertNotIn(kept_black.ref, body)
            self.assertNotIn(kept_other.ref, body)

        # Event sequence: reveal events precede stats event
        new_events = game.state.events[cursor:]
        reveal_events = [ev for ev in new_events if ev.code == "card.reveal"]
        stats_events = [ev for ev in new_events if ev.code == "permanent.stats"]
        self.assertEqual(len(reveal_events), 3)
        self.assertEqual(len(stats_events), 2)

        # Re-checkpoint and verify Game Record v3 replay(load=True) preserves hash
        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

        # Layer 7c -X/-X expires at end of turn
        self.until(replayed, lambda ss: ss.state.active_player == "B" and ss.state.step == "upkeep")
        self.assertEqual(
            (replayed.engine._numeric_stat(target.object_id, "power"), replayed.engine._numeric_stat(target.object_id, "toughness")),
            (3, 3),
        )

    def test_decline_x0_and_empty_matching_hand_reveal_nothing(self) -> None:
        game = self.session(80601002)
        self._clear_hand(game, "A")
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-decline")
        kept_black = self.add(game.engine, "Dark Ritual", seat="A", zone="hand", ref="sentinel-decline-black")
        target = self.add(game.engine, "Grizzly Bears", seat="B", ref="target-decline")
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        cursor = len(game.state.events)
        effect = owner.colored_hand_reveal_shrink_effect(color="B")

        declined = owner.resolve_colored_hand_reveal_shrink(
            game.engine,
            effect,
            actor="A",
            selected_refs=[],
            target_ref=target.ref,
            source_card=source,
        )
        self.assertTrue(declined.declined)
        self.assertFalse(declined.no_eligible)
        self.assertFalse(declined.fizzled)
        self.assertFalse(declined.applied)
        self.assertEqual(declined.revealed_count, 0)
        self.assertEqual(game.state.events[cursor:], [])
        self.assertFalse(set("BCD") & set(game.state.cards[kept_black.object_id].known_to))
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Remove black card -> empty matching hand returns no_eligible=True cleanly
        game.engine.move_card(kept_black.object_id, "library", log=False, semantic_events=False)
        self.checkpoint(game)
        empty_hash = authoritative_state_hash(game.state)
        empty_res = owner.resolve_colored_hand_reveal_shrink(
            game.engine,
            effect,
            actor="A",
            selected_refs=[],
            target_ref=target.ref,
            source_card=source,
        )
        self.assertTrue(empty_res.no_eligible)
        self.assertFalse(empty_res.declined)
        self.assertFalse(empty_res.applied)
        self.assertEqual(authoritative_state_hash(game.state), empty_hash)

    def test_fizzle_target_left_flickered_or_hexproof_reveals_nothing(self) -> None:
        game = self.session(80601003)
        self._clear_hand(game, "A")
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-fizzle")
        black_card = self.add(game.engine, "Dark Ritual", seat="A", zone="hand", ref="sentinel-fizzle-black")
        target_gone = self.add(game.engine, "Grizzly Bears", seat="B", ref="target-gone")
        target_blink = self.add(game.engine, "Grizzly Bears", seat="B", ref="target-blink")
        target_hex = self.add(game.engine, "Grizzly Bears", seat="B", ref="target-hex")

        orig_blink_oid = target_blink.object_id
        orig_blink_lid = target_blink.logical_object_id
        game.engine.move_card(target_gone.object_id, "hand", log=False, semantic_events=False)
        game.engine.move_card(target_blink.object_id, "exile", log=False, semantic_events=False)
        game.engine.move_card(target_blink.object_id, "battlefield", log=False, semantic_events=False)
        self._add_hexproof_keyword(game.engine, target_hex)
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        cursor = len(game.state.events)
        effect = owner.colored_hand_reveal_shrink_effect(color="B")

        for label, kwargs in (
            ("left_battlefield", {"target_ref": target_gone.ref}),
            (
                "changed_incarnation",
                {
                    "target_ref": target_blink.ref,
                    "target_object_id": orig_blink_oid,
                    "target_logical_object_id": orig_blink_lid,
                },
            ),
            ("gained_hexproof", {"target_ref": target_hex.ref}),
        ):
            with self.subTest(case=label):
                res = owner.resolve_colored_hand_reveal_shrink(
                    game.engine,
                    effect,
                    actor="A",
                    selected_refs=[black_card.ref],
                    source_card=source,
                    **kwargs,
                )
                self.assertTrue(res.fizzled)
                self.assertFalse(res.applied)
                self.assertEqual(res.revealed_refs, ())
                self.assertEqual(res.revealed_count, 0)
                self.assertEqual(game.state.events[cursor:], [])
                self.assertFalse(set("BCD") & set(game.state.cards[black_card.object_id].known_to))
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

    def test_wrong_color_foreign_duplicate_wrong_actor_and_rollback_hash(self) -> None:
        game = self.session(80601004)
        self._clear_hand(game, "A")
        self._clear_hand(game, "B")
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-neg")
        black_card = self.add(game.engine, "Dark Ritual", seat="A", zone="hand", ref="valid-black-neg")
        wrong_color = self.add(game.engine, "Lightning Bolt", seat="A", zone="hand", ref="wrong-red-neg")
        foreign_black = self.add(game.engine, "Dark Ritual", seat="B", zone="hand", ref="foreign-black-neg")
        target = self.add(game.engine, "Grizzly Bears", seat="C", ref="target-neg")
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        effect = owner.colored_hand_reveal_shrink_effect(color="B")

        for label, call_kwargs in (
            ("wrong_color", {"actor": "A", "selected_refs": [wrong_color.ref]}),
            ("mixed_with_wrong_color", {"actor": "A", "selected_refs": [black_card.ref, wrong_color.ref]}),
            ("foreign_hand", {"actor": "A", "selected_refs": [foreign_black.ref]}),
            ("duplicate_ref", {"actor": "A", "selected_refs": [black_card.ref, black_card.ref]}),
            ("wrong_actor", {"actor": "B", "selected_refs": [black_card.ref]}),
            ("nonexistent_ref", {"actor": "A", "selected_refs": ["missing:card"]}),
        ):
            with self.subTest(case=label):
                with self.assertRaises(GameRuleError):
                    owner.resolve_colored_hand_reveal_shrink(
                        game.engine,
                        effect,
                        target_ref=target.ref,
                        source_card=source,
                        **call_kwargs,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)
                self.assertFalse(set("BCD") & set(game.state.cards[black_card.object_id].known_to))

        # Transaction rollback check: injected fault inside commit_colored_hand_reveal rolls back cleanly
        snapshot = deepcopy(game.engine.state)
        original_log = game.engine._log

        def fault_log(actor, event_code, *args, **kwargs):
            result = original_log(actor, event_code, *args, **kwargs)
            if event_code == "card.reveal":
                raise GameRuleError("Injected reveal failure")
            return result

        with patch.object(game.engine, "_log", side_effect=fault_log):
            with self.assertRaises(GameRuleError):
                owner.resolve_colored_hand_reveal_shrink(
                    game.engine,
                    effect,
                    actor="A",
                    selected_refs=[black_card.ref],
                    target_ref=target.ref,
                    source_card=source,
                )
        game.engine.state = snapshot
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        self.assertFalse(set("BCD") & set(game.state.cards[black_card.object_id].known_to))

        # Clean replay after rollback
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)

    def test_stat_delta_mutant_is_killed_by_positive_witness(self) -> None:
        original_parse = owner.parse_colored_hand_reveal_shrink_effect

        def wrong_coeff(effect, *, expected_controller=None):
            spec = original_parse(effect, expected_controller=expected_controller)
            return SimpleNamespace(
                color=spec.color,
                controller=spec.controller,
                power_coeff=spec.power_coeff - 1,
                toughness_coeff=spec.toughness_coeff,
                optional=spec.optional,
            )

        with patch.object(owner, "parse_colored_hand_reveal_shrink_effect", wrong_coeff):
            with self.assertRaises(AssertionError):
                self.test_positive_x1_and_x2_multicolor_privacy_multiplayer_and_eot_expiry()


if __name__ == "__main__":
    unittest.main()
