"""Focused tests for ETB opposing-hand exile until LTB (both wordings).

Covers:
- Exact pinned Oracle text compilation for all four Wave 8B-1 cards (including
  Kitesail Freebooter's sentence-break wording '. You choose').
- Modern single-duration wording (CR 610.3 + Brain Maggot 2014-04-26 / Kitesail
  Freebooter 2020-06-23 rulings): if source leaves before ETB resolves, target
  opponent's hand IS revealed, NO card is exiled.
- Classic linked two-trigger wording (CR 607.2a): exiles PERMANENTLY if LTB
  resolved before ETB.
- Normal ETB->LTB round-trip returns exiled card to owner's hand for both wordings.
- Multiplayer privacy sentinel (non-targeted opponent's hand remains strictly private).
- Rollback hash invariance on rejected illegal choices and fizzle.
- Real CommanderEngine Game Record v3 replay(load=True) hash preservation.
- Semantic choice prepare/complete flow and fail-closed template/export validation.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.etb_hand_exile_until_ltb_templates import (
    etb_hand_exile_linked_body_template,
    etb_hand_exile_linked_template,
    etb_hand_exile_until_ltb_body_template,
    etb_hand_exile_until_ltb_template,
    etb_hand_exile_until_ltb_trigger_template,
    ltb_hand_return_linked_body_template,
    ltb_hand_return_linked_template,
)
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.object_query import ObjectQueryResult
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap
from quorune.rules import etb_hand_exile_until_ltb as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.context import (
    ChoiceStackView,
    SemanticChoiceContext,
    SnapshotSemanticChoiceQuery,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.context import SemanticSourceContext
from quorune.zone_transitions import ZoneTransitionOwner


SENTINEL_CARD_NAME = "Sol Ring"
SENTINEL_CARD_REF = "c-hidden-sentinel-9f3c2a1b"


def _hand_row(
    ref: str,
    *,
    owner_seat: str = "B",
    types: tuple[str, ...] = ("sorcery",),
    logical: str | None = None,
) -> ObjectQueryResult:
    return ObjectQueryResult(
        object_id=f"object:{ref}",
        logical_object_id=logical or f"logical:{ref}",
        ref=ref,
        printed_name=ref,
        owner=owner_seat,
        controller=owner_seat,
        zone="hand",
        types=types,
    )


def _battlefield_row(
    ref: str,
    *,
    owner_seat: str = "A",
    object_id: str = "src:1",
    logical: str = "logical:src:1",
) -> ObjectQueryResult:
    return ObjectQueryResult(
        object_id=object_id,
        logical_object_id=logical,
        ref=ref,
        printed_name=ref,
        owner=owner_seat,
        controller=owner_seat,
        zone="battlefield",
        types=("creature",),
    )


class EtbHandExileUntilLtbUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_capabilities_and_exports_etb_hand_exile_until_ltb(self) -> None:
        self.assertGreaterEqual(len(owner.DEPENDENCIES), 1)
        for cap_id in owner.DEPENDENCIES:
            with self.subTest(capability=cap_id):
                entry = self.registry.capability(cap_id)
                self.assertIsNotNone(entry, f"Expected existing capability {cap_id}")
                self.assertEqual(entry["status"], "trusted")
        for sym in owner.__all__:
            with self.subTest(export=sym):
                self.assertTrue(hasattr(owner, sym), f"Missing __all__ export: {sym}")

    def test_templates_both_wordings_and_fail_closed_etb_hand_exile_until_ltb(self) -> None:
        linked_etb = (
            "When this creature enters, target opponent reveals their hand and you choose "
            "a nonland card from it. Exile that card."
        )
        linked_ltb = "When this creature leaves the battlefield, return the exiled card to its owner's hand."
        compiled_etb = etb_hand_exile_linked_template(linked_etb, source_is_permanent=True)
        self.assertIsNotNone(compiled_etb)
        self.assertEqual(compiled_etb[0], owner.TEMPLATE_LINKED_EXILE)
        self.assertEqual(
            owner.etb_hand_exile_node_capabilities(compiled_etb[1], compiled_etb[2]),
            owner.DEPENDENCIES,
        )
        compiled_ltb = ltb_hand_return_linked_template(linked_ltb, source_is_permanent=True)
        self.assertIsNotNone(compiled_ltb)
        self.assertEqual(compiled_ltb[0], owner.TEMPLATE_LINKED_RETURN)
        self.assertEqual(
            owner.ltb_hand_return_node_capabilities(compiled_ltb[1], compiled_ltb[2]),
            owner.DEPENDENCIES,
        )

        # Validate ltb_hand_return_runtime_dependencies matches exact LTB trigger program
        ltb_prog = SimpleNamespace(
            event="permanent.leave.self",
            active_zone="battlefield",
            target_schema=None,
            cost_schema=None,
            trigger_limit=None,
            handlers=(),
            effects=compiled_ltb[1],
        )
        self.assertEqual(owner.ltb_hand_return_runtime_dependencies(ltb_prog), owner.DEPENDENCIES)

        single_nonland = (
            "When this enchantment enters, target opponent reveals their hand and you choose "
            "a nonland card from it. Exile that card until this enchantment leaves the battlefield."
        )
        compiled_single_1 = etb_hand_exile_until_ltb_template(single_nonland, source_is_permanent=True)
        self.assertIsNotNone(compiled_single_1)
        self.assertEqual(compiled_single_1[0], owner.TEMPLATE_SINGLE_DURATION)
        self.assertEqual(
            compiled_single_1[1][0][owner.SPEC_FIELD]["quality"],
            owner.HandExileQuality.NONLAND.value,
        )

        # Kitesail Freebooter sentence-break wording: ". You choose"
        single_period_break = (
            "When this creature enters, target opponent reveals their hand. You choose "
            "a noncreature, nonland card from it. Exile that card until this creature leaves the battlefield."
        )
        compiled_single_2 = etb_hand_exile_until_ltb_template(single_period_break, source_is_permanent=True)
        self.assertIsNotNone(compiled_single_2)
        self.assertEqual(
            compiled_single_2[1][0][owner.SPEC_FIELD]["quality"],
            owner.HandExileQuality.NONCREATURE_NONLAND.value,
        )

        self.assertEqual(
            etb_hand_exile_until_ltb_body_template(
                "target opponent reveals their hand and you choose a nonland card from it. "
                "Exile that card until this enchantment leaves the battlefield.",
                source_is_permanent=True,
            ),
            compiled_single_1,
        )
        self.assertEqual(
            etb_hand_exile_linked_body_template(
                "target opponent reveals their hand and you choose a nonland card from it. "
                "Exile that card.",
                source_is_permanent=True,
            ),
            compiled_etb,
        )
        self.assertEqual(
            ltb_hand_return_linked_body_template(
                "return the exiled card to its owner's hand.",
                source_is_permanent=True,
            ),
            compiled_ltb,
        )

        etb_binding = SimpleNamespace(
            event=SimpleNamespace(value="permanent.enter.self"), active_zone="battlefield"
        )
        ltb_binding = SimpleNamespace(
            event=SimpleNamespace(value="permanent.leave.self"), active_zone="battlefield"
        )
        self.assertEqual(
            etb_hand_exile_until_ltb_trigger_template(
                etb_binding,
                "target opponent reveals their hand and you choose a nonland card from it. "
                "Exile that card until this creature leaves the battlefield.",
            ),
            compiled_single_1,
        )
        self.assertEqual(
            etb_hand_exile_until_ltb_trigger_template(
                ltb_binding,
                "return the exiled card to its owner's hand.",
            ),
            compiled_ltb,
        )

        # Fail-closed checks
        rejections = [
            (linked_etb, False),
            (single_nonland, None),
            (
                "When this creature enters, target opponent reveals their hand and you choose "
                "a nonlandcard from it. Exile that card.",
                True,
            ),
            (
                "When this creature enters, target opponent reveals their hand and you choose "
                "a nonland card from it. Discard that card.",
                True,
            ),
            (
                "When this creature enters, each opponent reveals their hand and you choose "
                "a nonland card from it. Exile that card.",
                True,
            ),
            (
                "When this creature enters, target opponent reveals their hand and you choose "
                "a nonland card from it. Exile that card until this enchantment leaves the battlefield.",
                True,
            ),
        ]
        for text, is_perm in rejections:
            with self.subTest(text=text, is_perm=is_perm):
                self.assertIsNone(etb_hand_exile_until_ltb_template(text, source_is_permanent=is_perm))
                self.assertIsNone(etb_hand_exile_linked_template(text, source_is_permanent=is_perm))

    def test_semantic_choice_prepare_and_complete_etb_hand_exile_until_ltb(self) -> None:
        effect = owner.etb_hand_exile_effect(
            mode=owner.EtbHandExileMode.SINGLE_DURATION,
            quality=owner.HandExileQuality.NONCREATURE_NONLAND,
        )
        rows = (
            _battlefield_row("src:ref:1"),
            _hand_row("b:ref:land", types=("land",)),
            _hand_row("b:ref:creature", types=("creature",)),
            _hand_row("b:ref:sorcery", types=("sorcery",)),
        )
        stack_row = ChoiceStackView(
            ref="stack:1",
            controller="A",
            label="ETB hand exile",
            semantic_key="",
            targets=("B",),
            modes=(),
        )
        source_ctx = SemanticSourceContext(
            stack_ref="stack:1",
            object_id="src:1",
            logical_object_id="logical:src:1",
            card_ref="src:ref:1",
        )
        query = SnapshotSemanticChoiceQuery(
            seat_order=("A", "B", "C", "D"),
            active_order=("A", "B", "C", "D"),
            apnap_order=("A", "B", "C", "D"),
            object_rows=rows,
            resolution_source=source_ctx,
            stack_rows=(stack_row,),
        )
        ctx = SemanticChoiceContext(
            actor="A",
            stack_ref="stack:1",
            stack_controller="A",
            stack_label="ETB hand exile",
            query=query,
            semantic_program_id=owner.TEMPLATE_SINGLE_DURATION,
            semantic_program_version=1,
            source_ref="src:ref:1",
            card_ref="src:ref:1",
        )
        prep = owner.prepare_etb_hand_exile(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("b:ref:sorcery",))
        # Public context reveals the FULL target hand, not just legal cards!
        self.assertEqual(
            [row["id"] for row in prep.request.public_context["objects"]],
            ["b:ref:creature", "b:ref:land", "b:ref:sorcery"],
        )
        self.assertEqual(
            tuple(prep.request.public_context["revealed_refs"]),
            ("b:ref:creature", "b:ref:land", "b:ref:sorcery"),
        )
        self.assertEqual(tuple(prep.request.public_context["legal_refs"]), ("b:ref:sorcery",))

        continuation = SimpleNamespace(
            effect=prep.continuation_effect,
            semantic_frame=SimpleNamespace(controller="A"),
            stack_ref="stack:1",
        )
        with self.assertRaises(SemanticChoiceError):
            owner.complete_etb_hand_exile(continuation, {"cards": ["b:ref:creature"]}, query)

        completion = owner.complete_etb_hand_exile(continuation, {"cards": ["b:ref:sorcery"]}, query)
        self.assertTrue(completion.intents)
        self.assertEqual(completion.intents[0].operation, owner.OPERATION)

        # Single duration with source gone -> auto-continues AND emits reveal-only intent!
        query_gone = SnapshotSemanticChoiceQuery(
            seat_order=("A", "B", "C", "D"),
            active_order=("A", "B", "C", "D"),
            apnap_order=("A", "B", "C", "D"),
            object_rows=rows[1:],
            resolution_source=source_ctx,
            stack_rows=(stack_row,),
        )
        ctx_gone = SemanticChoiceContext(
            actor="A",
            stack_ref="stack:1",
            stack_controller="A",
            stack_label="ETB hand exile",
            query=query_gone,
            semantic_program_id=owner.TEMPLATE_SINGLE_DURATION,
            semantic_program_version=1,
            source_ref="src:ref:1",
            card_ref="src:ref:1",
        )
        prep_gone = owner.prepare_etb_hand_exile(effect, ctx_gone)
        self.assertIsNone(prep_gone.request)
        self.assertIsNotNone(prep_gone.auto_continue)
        self.assertEqual(len(prep_gone.preparation_intents), 1)
        self.assertEqual(prep_gone.preparation_intents[0].operation, owner.OPERATION)
        self.assertIsNone(prep_gone.preparation_intents[0].effect["selected_ref"])
        self.assertEqual(prep_gone.preparation_intents[0].effect["target_player"], "B")
        gone_completion = owner.complete_etb_hand_exile(continuation, {"cards": ()}, query_gone)
        self.assertTrue(gone_completion.intents)
        self.assertIsNone(gone_completion.intents[0].effect["selected_ref"])

        # Empty legal pool (opponent holds only lands) -> auto-continues AND emits reveal-only intent!
        query_lands = SnapshotSemanticChoiceQuery(
            seat_order=("A", "B", "C", "D"),
            active_order=("A", "B", "C", "D"),
            apnap_order=("A", "B", "C", "D"),
            object_rows=(_battlefield_row("src:ref:1"), _hand_row("b:ref:land", types=("land",))),
            resolution_source=source_ctx,
            stack_rows=(stack_row,),
        )
        ctx_lands = SemanticChoiceContext(
            actor="A",
            stack_ref="stack:1",
            stack_controller="A",
            stack_label="ETB hand exile",
            query=query_lands,
            semantic_program_id=owner.TEMPLATE_SINGLE_DURATION,
            semantic_program_version=1,
            source_ref="src:ref:1",
            card_ref="src:ref:1",
        )
        prep_lands = owner.prepare_etb_hand_exile(effect, ctx_lands)
        self.assertIsNone(prep_lands.request)
        self.assertIsNotNone(prep_lands.auto_continue)
        self.assertEqual(len(prep_lands.preparation_intents), 1)
        self.assertEqual(prep_lands.preparation_intents[0].operation, owner.OPERATION)
        self.assertIsNone(prep_lands.preparation_intents[0].effect["selected_ref"])
        self.assertEqual(prep_lands.preparation_intents[0].effect["target_player"], "B")

        # Linked two-trigger with source gone -> STILL prompts!
        linked_effect = owner.etb_hand_exile_effect(
            mode=owner.EtbHandExileMode.LINKED_TWO_TRIGGER,
            quality=owner.HandExileQuality.NONLAND,
        )
        prep_linked_gone = owner.prepare_etb_hand_exile(linked_effect, ctx_gone)
        self.assertIsNotNone(prep_linked_gone.request)
        self.assertEqual(
            prep_linked_gone.request.choice.legal_refs,
            ("b:ref:creature", "b:ref:sorcery"),
        )


class EtbHandExileUntilLtbEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        env = os.environ.get("MTG_CARD_DB")
        cls.db_path = Path(env) if env else resolve_pinned_card_db()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "ETB hand exile until LTB",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _setup_table(self, seed: int):
        game = self.session(seed)
        engine = game.engine
        source = self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="src-bearer")
        source_id = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
        land = self.add(engine, "Island", seat="B", zone="hand", ref="b-hand-land")
        creature = self.add(engine, "Grizzly Bears", seat="B", zone="hand", ref="b-hand-creature")
        sorcery = self.add(engine, "Divination", seat="B", zone="hand", ref="b-hand-sorcery")
        sentinel = self.add(engine, SENTINEL_CARD_NAME, seat="C", zone="hand", ref=SENTINEL_CARD_REF)
        sentinel.known_to = ["C"]
        self.checkpoint(game)
        return game, engine, source, source_id, land, creature, sorcery, sentinel

    def test_pinned_oracle_lines_compile_etb_hand_exile_until_ltb(self) -> None:
        cases = (
            ("Tidehollow Sculler", owner.EtbHandExileMode.LINKED_TWO_TRIGGER, owner.HandExileQuality.NONLAND, True),
            ("Mesmeric Fiend", owner.EtbHandExileMode.LINKED_TWO_TRIGGER, owner.HandExileQuality.NONLAND, True),
            ("Brain Maggot", owner.EtbHandExileMode.SINGLE_DURATION, owner.HandExileQuality.NONLAND, False),
            ("Kitesail Freebooter", owner.EtbHandExileMode.SINGLE_DURATION, owner.HandExileQuality.NONCREATURE_NONLAND, False),
        )
        for name, mode, quality, has_ltb in cases:
            with self.subTest(card=name):
                try:
                    rec = self.db.lookup(name)
                except KeyError:
                    self.skipTest(f"{name} is not present in compact fixture database")
                lines = [ln.strip() for ln in rec.oracle_text.splitlines() if ln.strip()]
                etb_line = next(ln for ln in lines if ln.startswith("When this creature enters,"))
                if mode is owner.EtbHandExileMode.SINGLE_DURATION:
                    compiled = etb_hand_exile_until_ltb_template(etb_line, source_is_permanent=True)
                    self.assertIsNotNone(compiled, f"Failed single-duration compile for {name}: {etb_line!r}")
                else:
                    compiled = etb_hand_exile_linked_template(etb_line, source_is_permanent=True)
                    self.assertIsNotNone(compiled, f"Failed linked compile for {name}: {etb_line!r}")
                spec = compiled[1][0][owner.SPEC_FIELD]
                self.assertEqual(spec["mode"], mode.value)
                self.assertEqual(spec["quality"], quality.value)
                if has_ltb:
                    ltb_line = next(ln for ln in lines if ln.startswith("When this creature leaves the battlefield,"))
                    self.assertIsNotNone(ltb_hand_return_linked_template(ltb_line, source_is_permanent=True))

    def test_single_duration_ltb_before_etb_reveals_without_exile_etb_hand_exile_until_ltb(self) -> None:
        """CR 610.3 + Brain Maggot (2014-04-26) / Kitesail Freebooter (2020-06-23):
        if source leaves before ETB resolves, target opponent reveals hand, NO card is exiled."""
        game, engine, source, source_id, _land, _creature, sorcery, sentinel = self._setup_table(80607001)
        effect = owner.etb_hand_exile_effect(
            mode=owner.EtbHandExileMode.SINGLE_DURATION,
            quality=owner.HandExileQuality.NONLAND,
        )
        ZoneTransitionOwner(engine).move_card(source.object_id, "graveyard", reason="removal_in_response")
        result = owner.resolve_etb_hand_exile(
            engine,
            effect,
            actor="A",
            target_player="B",
            source_identity=source_id,
            selected_ref="b-hand-sorcery",
        )
        self.assertTrue(result.skipped_source_left)
        self.assertFalse(result.applied)
        self.assertIsNone(result.exiled_ref)
        self.assertEqual(
            set(result.revealed_refs),
            {game.state.cards[oid].ref for oid in game.state.players["B"].zones["hand"]},
        )
        self.assertTrue({"b-hand-creature", "b-hand-land", "b-hand-sorcery"}.issubset(set(result.revealed_refs)))
        self.assertEqual(game.state.cards[sorcery.object_id].zone, "hand")
        # Non-targeted opponent C's privacy sentinel remains strictly hidden.
        self.assertEqual(game.state.cards[sentinel.object_id].known_to, ["C"])
        events_json = json.dumps([ev.details for ev in game.state.events])
        self.assertNotIn(SENTINEL_CARD_REF, events_json)
        self.checkpoint(game)
        self.assertTrue(self.replay(game, load=True))

    def test_two_trigger_ltb_before_etb_exiles_permanently_etb_hand_exile_until_ltb(self) -> None:
        """CR 607.2a: if LTB trigger resolves before ETB, ETB STILL exiles permanently."""
        game, engine, source, source_id, _land, _creature, sorcery, sentinel = self._setup_table(80607002)
        etb_effect = owner.etb_hand_exile_effect(
            mode=owner.EtbHandExileMode.LINKED_TWO_TRIGGER,
            quality=owner.HandExileQuality.NONLAND,
        )
        ltb_effect = owner.ltb_hand_return_effect()

        ZoneTransitionOwner(engine).move_card(source.object_id, "graveyard", reason="removal_in_response")
        ltb_result = owner.resolve_ltb_linked_hand_return(
            engine,
            ltb_effect,
            actor="A",
            source_identity=source_id,
        )
        self.assertTrue(ltb_result.no_linked_exile)
        self.assertFalse(ltb_result.applied)
        self.assertEqual(ltb_result.returned_refs, ())

        etb_result = owner.resolve_etb_hand_exile(
            engine,
            etb_effect,
            actor="A",
            target_player="B",
            source_identity=source_id,
            selected_ref="b-hand-sorcery",
        )
        self.assertTrue(etb_result.applied)
        self.assertTrue(etb_result.permanent_exile)
        self.assertFalse(etb_result.skipped_source_left)
        self.assertEqual(etb_result.exiled_ref, "b-hand-sorcery")
        self.assertEqual(game.state.cards[sorcery.object_id].zone, "exile")
        self.assertEqual(game.state.cards[sentinel.object_id].known_to, ["C"])
        self.checkpoint(game)
        self.assertTrue(self.replay(game, load=True))

    def test_normal_roundtrip_both_wordings_etb_hand_exile_until_ltb(self) -> None:
        # 1. Single-duration round-trip
        game1, engine1, src1, src1_id, _l1, _c1, sorcery1, _s1 = self._setup_table(80607003)
        single_effect = owner.etb_hand_exile_effect(
            mode=owner.EtbHandExileMode.SINGLE_DURATION,
            quality=owner.HandExileQuality.NONCREATURE_NONLAND,
        )
        res1 = owner.resolve_etb_hand_exile(
            engine1,
            single_effect,
            actor="A",
            target_player="B",
            source_identity=src1_id,
            selected_ref="b-hand-sorcery",
        )
        self.assertTrue(res1.applied)
        self.assertFalse(res1.permanent_exile)
        self.assertEqual(game1.state.cards[sorcery1.object_id].zone, "exile")
        ZoneTransitionOwner(engine1).move_card(src1.object_id, "graveyard", reason="destroyed")
        # CR 610.3: departure hook returns the single-duration exiled card automatically.
        self.assertEqual(game1.state.cards[sorcery1.object_id].zone, "hand")
        ret1 = owner.resolve_single_duration_hand_departure(
            engine1,
            actor="A",
            source_identity=src1_id,
        )
        self.assertTrue(ret1.no_linked_exile)
        self.assertFalse(ret1.applied)
        self.assertEqual(ret1.returned_refs, ())
        self.assertEqual(game1.state.cards[sorcery1.object_id].zone, "hand")
        self.checkpoint(game1)
        self.assertTrue(self.replay(game1, load=True))

        # 2. Classic two-trigger round-trip
        game2, engine2, src2, src2_id, _l2, creature2, _s2, _sen2 = self._setup_table(80607004)
        linked_effect = owner.etb_hand_exile_effect(
            mode=owner.EtbHandExileMode.LINKED_TWO_TRIGGER,
            quality=owner.HandExileQuality.NONLAND,
        )
        ltb_effect = owner.ltb_hand_return_effect()
        res2 = owner.resolve_etb_hand_exile(
            engine2,
            linked_effect,
            actor="A",
            target_player="B",
            source_identity=src2_id,
            selected_ref="b-hand-creature",
        )
        self.assertTrue(res2.applied)
        self.assertEqual(game2.state.cards[creature2.object_id].zone, "exile")
        ZoneTransitionOwner(engine2).move_card(src2.object_id, "graveyard", reason="destroyed")
        ret2 = owner.resolve_ltb_linked_hand_return(
            engine2,
            ltb_effect,
            actor="A",
            source_identity=src2_id,
        )
        self.assertTrue(ret2.applied)
        self.assertEqual(ret2.returned_refs, ("b-hand-creature",))
        self.assertEqual(game2.state.cards[creature2.object_id].zone, "hand")
        self.checkpoint(game2)
        self.assertTrue(self.replay(game2, load=True))

    def test_multiplayer_privacy_sentinel_and_rollback_hash_etb_hand_exile_until_ltb(self) -> None:
        game, engine, _src, src_id, _land, creature, _sorcery, sentinel = self._setup_table(80607005)
        effect = owner.etb_hand_exile_effect(
            mode=owner.EtbHandExileMode.SINGLE_DURATION,
            quality=owner.HandExileQuality.NONCREATURE_NONLAND,
        )
        before_hash = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            owner.resolve_etb_hand_exile(
                engine,
                effect,
                actor="A",
                target_player="B",
                source_identity=src_id,
                selected_ref="b-hand-creature",
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        self.assertEqual(game.state.cards[creature.object_id].zone, "hand")
        self.assertEqual(game.state.cards[sentinel.object_id].known_to, ["C"])
        events_json = json.dumps([ev.details for ev in game.state.events])
        self.assertNotIn(SENTINEL_CARD_REF, events_json)

        # Fizzle when targeting inactive/eliminated seat leaves hash unchanged.
        game.state.players["D"].in_game = False
        before_fizzle = authoritative_state_hash(game.state)
        fizzled = owner.resolve_etb_hand_exile(
            engine,
            effect,
            actor="A",
            target_player="D",
            source_identity=src_id,
            selected_ref="b-hand-sorcery",
        )
        self.assertTrue(fizzled.fizzled)
        self.assertEqual(authoritative_state_hash(game.state), before_fizzle)

        # Verify FrozenMap compatibility for semantic_runtime immutability.
        frozen = FrozenMap(effect)
        parsed = owner.parse_etb_hand_exile_effect(frozen, expected_controller="$controller")
        self.assertEqual(parsed.mode, owner.EtbHandExileMode.SINGLE_DURATION)
        self.assertEqual(parsed.quality, owner.HandExileQuality.NONCREATURE_NONLAND)

    def test_e2e_catalog_action_and_privacy_etb_hand_exile_until_ltb(self) -> None:
        try:
            self.db.lookup("Tidehollow Sculler")
        except KeyError:
            self.skipTest("Tidehollow Sculler is not present in compact fixture database")

        game = self.session(80607006)
        engine = game.engine
        self.add(engine, "Plains", seat="A", zone="battlefield", ref="a-plains-e2e")
        self.add(engine, "Swamp", seat="A", zone="battlefield", ref="a-swamp-e2e")
        self.add(engine, "Plains", seat="A", zone="battlefield", ref="a-plains-stp-e2e")
        sculler = self.add(engine, "Tidehollow Sculler", seat="A", zone="hand", ref="a-sculler-e2e")
        stp = self.add(engine, "Swords to Plowshares", seat="A", zone="hand", ref="a-stp-e2e")
        b_land = self.add(engine, "Island", seat="B", zone="hand", ref="b-land-e2e")
        b_sorc = self.add(engine, "Divination", seat="B", zone="hand", ref="b-sorc-e2e")
        c_sentinel = self.add(engine, SENTINEL_CARD_NAME, seat="C", zone="hand", ref=SENTINEL_CARD_REF)
        c_sentinel.known_to = ["C"]
        self.prepare(game, actor="A")
        self.priority(game, "A")

        # Real catalog cast action from packet()["decision"]["ctx"]["legal"]["actions"] -> game.act(...)
        pkt_a = game.packet("pilot:A", full=True)["decision"]
        cast_act = next(
            act for act in pkt_a["ctx"]["legal"]["actions"]
            if act.get("id") == f"cast:{sculler.ref}"
        )
        cast_res = game.act("pilot:A", {"action_id": cast_act["id"], "card": cast_act["card"], "auto_pay": True})
        self.assertTrue(cast_res.ok, cast_res)

        for _ in range(20):
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority":
                break
            res = game.act(f"pilot:{dec.actors[0]}", {"action": "pass"})
            self.assertTrue(res.ok, res)

        # ETB target prompt: target opponent B.
        dec_target = game.state.pending_decision
        self.assertIsNotNone(dec_target)
        self.assertEqual(dec_target.kind, "semantic.target")
        self.assertEqual(tuple(dec_target.actors), ("A",))
        tgt_res = game.act("pilot:A", {"action": "choose", "targets": ["B"]})
        self.assertTrue(tgt_res.ok, tgt_res)

        for _ in range(20):
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority":
                break
            res = game.act(f"pilot:{dec.actors[0]}", {"action": "pass"})
            self.assertTrue(res.ok, res)

        # Choice prompt exposes B's FULL hand in public_context["objects"], while legal_refs is nonland only!
        dec_pick = game.state.pending_decision
        self.assertIsNotNone(dec_pick)
        self.assertEqual(dec_pick.kind, "semantic.choice")
        self.assertEqual(tuple(dec_pick.actors), ("A",))
        pkt_pick = game.packet("pilot:A", full=True)
        ctx_pick = pkt_pick["decision"]["ctx"]
        b_full_hand_refs = sorted(
            game.state.cards[oid].ref for oid in game.state.players["B"].zones["hand"]
        )
        shown_ids = [row["id"] for row in ctx_pick["objects"]]
        self.assertEqual(sorted(shown_ids), b_full_hand_refs)
        self.assertIn(b_land.ref, shown_ids)
        self.assertIn(b_sorc.ref, shown_ids)
        self.assertEqual(ctx_pick["revealed_refs"], b_full_hand_refs)
        self.assertIn(b_sorc.ref, ctx_pick["legal_actions"][0]["choice_schema"]["legal_refs"])
        self.assertNotIn(b_land.ref, ctx_pick["legal_actions"][0]["choice_schema"]["legal_refs"])

        # Other opponent C's hand sentinel remains strictly hidden from A, B, and D!
        self.assertNotIn(SENTINEL_CARD_REF, json.dumps(pkt_pick))
        self.assertNotIn(SENTINEL_CARD_REF, json.dumps(game.packet("pilot:B", full=True)))
        self.assertNotIn(SENTINEL_CARD_REF, json.dumps(game.packet("pilot:D", full=True)))
        self.assertIn(SENTINEL_CARD_REF, json.dumps(game.packet("pilot:C", full=True)))

        # Negative rollback hash check on rejected illegal selections.
        before_hash = authoritative_state_hash(game.state)
        for bad_ref in (b_land.ref, SENTINEL_CARD_REF):
            with self.subTest(bad_ref=bad_ref):
                rejected = game.act("pilot:A", {"action": "choose", "cards": [bad_ref]})
                self.assertFalse(rejected.ok)
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Choose b_sorc -> exiled; b_land revealed to all seats; C sentinel untouched.
        pick_res = game.act("pilot:A", {"action": "choose", "cards": [b_sorc.ref]})
        self.assertTrue(pick_res.ok, pick_res)
        self.assertEqual(game.state.cards[b_sorc.object_id].zone, "exile")
        self.assertEqual(set(game.state.cards[b_land.object_id].known_to), {"A", "B", "C", "D"})
        self.assertEqual(game.state.cards[c_sentinel.object_id].known_to, ["C"])
        self.assertNotIn(SENTINEL_CARD_REF, json.dumps(game.packet("pilot:A", full=True)))
        self.assertNotIn(SENTINEL_CARD_REF, json.dumps(game.packet("pilot:B", full=True)))
        self.assertNotIn(SENTINEL_CARD_REF, json.dumps(game.packet("pilot:D", full=True)))

        # Real catalog removal (Swords to Plowshares) triggers Sculler's LTB return!
        pkt_rm = game.packet("pilot:A", full=True)["decision"]
        stp_act = next(
            act for act in pkt_rm["ctx"]["legal"]["actions"]
            if act.get("id") == f"cast:{stp.ref}"
        )
        stp_res = game.act(
            "pilot:A",
            {"action_id": stp_act["id"], "card": stp_act["card"], "targets": [sculler.ref], "auto_pay": True},
        )
        self.assertTrue(stp_res.ok, stp_res)
        for _ in range(25):
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority" or not game.state.stack:
                break
            res = game.act(f"pilot:{dec.actors[0]}", {"action": "pass"})
            self.assertTrue(res.ok, res)
        self.assertEqual(game.state.cards[sculler.object_id].zone, "exile")
        self.assertEqual(game.state.cards[b_sorc.object_id].zone, "hand")

        self.checkpoint(game)
        committed_hash = authoritative_state_hash(game.state)
        self.assertTrue(self.replay(game, load=True))
        self.assertEqual(authoritative_state_hash(game.state), committed_hash)

    def _run_e2e_single_duration(
        self,
        *,
        seed: int,
        card_name: str,
        lands: tuple[str, ...],
        disallowed_card: str,
        disallowed_ref: str,
        allowed_card: str,
        allowed_ref: str,
        sentinel_ref: str,
    ) -> None:
        try:
            self.db.lookup(card_name)
        except KeyError:
            self.skipTest(f"{card_name} is not present in compact fixture database")

        game = self.session(seed)
        engine = game.engine
        for idx, land_name in enumerate(lands):
            self.add(engine, land_name, seat="A", zone="battlefield", ref=f"sd-land-{seed}-{idx}")
        self.add(engine, "Plains", seat="A", zone="battlefield", ref=f"sd-plains-stp-{seed}")
        source_card = self.add(engine, card_name, seat="A", zone="hand", ref=f"sd-src-{seed}")
        stp = self.add(engine, "Swords to Plowshares", seat="A", zone="hand", ref=f"sd-stp-{seed}")
        b_land = self.add(engine, "Island", seat="B", zone="hand", ref=f"sd-b-land-{seed}")
        b_bad = self.add(engine, disallowed_card, seat="B", zone="hand", ref=disallowed_ref)
        b_good = self.add(engine, allowed_card, seat="B", zone="hand", ref=allowed_ref)
        c_sentinel = self.add(engine, SENTINEL_CARD_NAME, seat="C", zone="hand", ref=sentinel_ref)
        c_sentinel.known_to = ["C"]
        self.prepare(game, actor="A")
        self.priority(game, "A")

        # Real catalog cast offer from packet()["decision"]["ctx"]["legal"]["actions"] -> game.act(...)
        pkt_a = game.packet("pilot:A", full=True)["decision"]
        cast_act = next(
            act for act in pkt_a["ctx"]["legal"]["actions"]
            if act.get("id") == f"cast:{source_card.ref}"
        )
        cast_res = game.act(
            "pilot:A",
            {"action_id": cast_act["id"], "card": cast_act["card"], "auto_pay": True},
        )
        self.assertTrue(cast_res.ok, cast_res)

        for _ in range(20):
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority":
                break
            res = game.act(f"pilot:{dec.actors[0]}", {"action": "pass"})
            self.assertTrue(res.ok, res)

        # ETB target prompt: target opponent B.
        dec_target = game.state.pending_decision
        self.assertIsNotNone(dec_target)
        self.assertEqual(dec_target.kind, "semantic.target")
        self.assertEqual(tuple(dec_target.actors), ("A",))
        tgt_res = game.act("pilot:A", {"action": "choose", "targets": ["B"]})
        self.assertTrue(tgt_res.ok, tgt_res)

        for _ in range(20):
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority":
                break
            res = game.act(f"pilot:{dec.actors[0]}", {"action": "pass"})
            self.assertTrue(res.ok, res)

        # Choice prompt exposes B's full hand; legal_refs excludes disallowed quality.
        dec_pick = game.state.pending_decision
        self.assertIsNotNone(dec_pick)
        self.assertEqual(dec_pick.kind, "semantic.choice")
        self.assertEqual(tuple(dec_pick.actors), ("A",))
        pkt_pick = game.packet("pilot:A", full=True)
        ctx_pick = pkt_pick["decision"]["ctx"]
        legal_refs = ctx_pick["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertIn(b_good.ref, legal_refs)
        self.assertNotIn(b_bad.ref, legal_refs)
        self.assertNotIn(b_land.ref, legal_refs)

        # Privacy check: C's hand sentinel remains hidden from A, B, and D.
        self.assertNotIn(sentinel_ref, json.dumps(pkt_pick))
        self.assertNotIn(sentinel_ref, json.dumps(game.packet("pilot:B", full=True)))
        self.assertNotIn(sentinel_ref, json.dumps(game.packet("pilot:D", full=True)))
        self.assertIn(sentinel_ref, json.dumps(game.packet("pilot:C", full=True)))

        # Negative rollback hash checks for disallowed selection & hidden opponent card.
        before_hash = authoritative_state_hash(game.state)
        for bad_ref in (b_bad.ref, sentinel_ref):
            with self.subTest(bad_ref=bad_ref):
                rejected = game.act("pilot:A", {"action": "choose", "cards": [bad_ref]})
                self.assertFalse(rejected.ok)
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Exile allowed card; verify non-exiled card revealed and C sentinel untouched.
        pick_res = game.act("pilot:A", {"action": "choose", "cards": [b_good.ref]})
        self.assertTrue(pick_res.ok, pick_res)
        self.assertEqual(game.state.cards[b_good.object_id].zone, "exile")
        self.assertEqual(set(game.state.cards[b_land.object_id].known_to), {"A", "B", "C", "D"})
        self.assertEqual(game.state.cards[c_sentinel.object_id].known_to, ["C"])

        # Real catalog removal (Swords to Plowshares) triggers AUTOMATIC CR 610.3 return (no LTB trigger!).
        pkt_rm = game.packet("pilot:A", full=True)["decision"]
        stp_act = next(
            act for act in pkt_rm["ctx"]["legal"]["actions"]
            if act.get("id") == f"cast:{stp.ref}"
        )
        stp_res = game.act(
            "pilot:A",
            {"action_id": stp_act["id"], "card": stp_act["card"], "targets": [source_card.ref], "auto_pay": True},
        )
        self.assertTrue(stp_res.ok, stp_res)
        for _ in range(25):
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority" or not game.state.stack:
                break
            res = game.act(f"pilot:{dec.actors[0]}", {"action": "pass"})
            self.assertTrue(res.ok, res)
        self.assertEqual(game.state.cards[source_card.object_id].zone, "exile")
        self.assertEqual(game.state.cards[b_good.object_id].zone, "hand")
        self.assertNotIn(sentinel_ref, json.dumps(game.packet("pilot:A", full=True)))
        self.assertNotIn(sentinel_ref, json.dumps(game.packet("pilot:B", full=True)))
        self.assertNotIn(sentinel_ref, json.dumps(game.packet("pilot:D", full=True)))

        self.checkpoint(game)
        committed_hash = authoritative_state_hash(game.state)
        self.assertTrue(self.replay(game, load=True))
        self.assertEqual(authoritative_state_hash(game.state), committed_hash)

    def test_e2e_catalog_action_brain_maggot_auto_return_privacy_replay_and_rollback(self) -> None:
        self._run_e2e_single_duration(
            seed=80607011,
            card_name="Brain Maggot",
            lands=("Swamp", "Plains"),
            disallowed_card="Island",
            disallowed_ref="bm-b-land-80607011",
            allowed_card="Grizzly Bears",
            allowed_ref="bm-b-creature-80607011",
            sentinel_ref="sentinel-bm-c-hand-4f92a",
        )

    def test_e2e_catalog_action_kitesail_freebooter_auto_return_privacy_replay_and_rollback(self) -> None:
        self._run_e2e_single_duration(
            seed=80607012,
            card_name="Kitesail Freebooter",
            lands=("Swamp", "Plains"),
            disallowed_card="Grizzly Bears",
            disallowed_ref="kf-b-creature-80607012",
            allowed_card="Divination",
            allowed_ref="kf-b-sorcery-80607012",
            sentinel_ref="sentinel-kf-c-hand-7d83c",
        )


if __name__ == "__main__":
    unittest.main()
