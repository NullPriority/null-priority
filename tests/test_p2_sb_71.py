"""Stage B live CommanderEngine E2E tests for P2 Bundle ``p2-b3-11`` (``p2-sb-71``).

Covers 2 cards:
1. Sparkshaper Visionary (``5e674793-6586-44a4-b936-a71203c5850a``, ``{2}{U}``)
2. Archivist of Gondor (``a086f7a5-1319-4c5d-b23f-41bec2f81027``, ``{2}{U}``)
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, SemanticChoiceError
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.p2_b3_11_runtime import (
    ARCHIVIST_DRAW_CAPABILITY,
    ARCHIVIST_DRAW_OP,
    ARCHIVIST_MONARCH_CAPABILITY,
    ARCHIVIST_MONARCH_OP,
    ARCHIVIST_NAME,
    ARCHIVIST_ORACLE_ID,
    P2_B3_11_CAPABILITIES,
    P2_B3_11_OPS,
    SPARKSHAPER_ANIMATE_CAPABILITY,
    SPARKSHAPER_ANIMATE_OP,
    SPARKSHAPER_NAME,
    SPARKSHAPER_ORACLE_ID,
    SPARKSHAPER_SCRY_PROGRAM_KEY,
    ArchivistCommanderMonarchIntent,
    ArchivistMonarchEndStepDrawIntent,
    SparkshaperVisionaryAnimateIntent,
    bind_p2_b3_11_effect,
    execute_p2_b3_11_intent,
)
from quorune.semantic_runtime.context import SemanticSourceContext, semantic_source_context

_ROOT = Path(__file__).resolve().parents[1]
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_11.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_71.json"


def _make_engine(seats: tuple[str, ...] = ("A", "B")) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    # Resolve a real planeswalker and basic land from the catalog.
    pw_rec = db.by_oracle_id("cc2b6e58-2d6f-495e-95f3-9496105c4cba")  # Jace Beleren
    island_rec = db.by_oracle_id("b2c6aa39-2d2a-459c-a555-fb48ba993373")  # Island
    decks = {
        seat: DeckDefinition(
            name=f"deck-{seat}",
            commanders=(DeckEntry(name=pw_rec.name, count=1, oracle_id=pw_rec.oracle_id),),
            mainboard=(DeckEntry(name=island_rec.name, count=99, oracle_id=island_rec.oracle_id),),
        )
        for seat in seats
    }
    config = GameConfig(seats=seats, decks=decks)
    engine = CommanderEngine(db, config)
    return engine


def _place_card_on_battlefield(
    engine: CommanderEngine,
    *,
    seat: str,
    oracle_id: str,
    ref: str,
) -> CardInstance:
    rec = engine.card_db.by_oracle_id(oracle_id)
    oid = f"obj-{ref}"
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        known_to=list(engine.seats),
        revealed_to=list(engine.seats),
    )
    engine.state.cards[oid] = card
    engine.state.players[seat].zones["battlefield"].append(oid)
    return card


def _push_resolving_trigger(
    engine: CommanderEngine,
    *,
    controller: str,
    ref: str,
    label: str,
    source_object_id: str | None = None,
    context: dict | None = None,
) -> StackItem:
    item = StackItem(
        stack_id=f"stack-{ref}",
        ref=ref,
        kind="triggered_ability",
        controller=controller,
        label=label,
        card_object_id=None,
        source_object_id=source_object_id,
        visibility=list(engine.seats),
        context={"currently_resolving": True, **(context or {})},
    )
    engine.state.stack.append(item)
    return item


class P2Sb71WireAndRegistryTests(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_71(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        for handler in spec["handlers"]:
            for node in handler["nodes"]:
                self.assertNotIn("oracle_id", handler)
                self.assertNotIn("oracle_text_hash", handler)
                self.assertTrue(node["lowerable"])

        spark_rec = db.by_oracle_id(SPARKSHAPER_ORACLE_ID)
        spark_ir = compile_oracle_card(spark_rec)
        self.assertEqual(spark_rec.name, SPARKSHAPER_NAME)
        self.assertEqual(len(spark_ir.faces[0].nodes), 1)
        snode = spark_ir.faces[0].nodes[0]
        self.assertEqual(snode.template_id, "p2-b3-11-sparkshaper-visionary-animate-v1")
        self.assertEqual(snode.event, "step.begin")

        arch_rec = db.by_oracle_id(ARCHIVIST_ORACLE_ID)
        arch_ir = compile_oracle_card(arch_rec)
        self.assertEqual(arch_rec.name, ARCHIVIST_NAME)
        self.assertEqual(len(arch_ir.faces[0].nodes), 2)
        self.assertEqual(arch_ir.faces[0].nodes[0].event, "damage.dealt")
        self.assertEqual(arch_ir.faces[0].nodes[1].event, "step.begin")

        hreg = default_semantic_handler_registry()
        for op in (ARCHIVIST_MONARCH_OP, ARCHIVIST_DRAW_OP):
            self.assertIsNotNone(hreg.describe(op))

        creg = default_semantic_choice_registry()
        self.assertIsNotNone(creg.handler_for_operation(SPARKSHAPER_ANIMATE_OP))

        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        frag_ids = {c["id"] for c in fragment["capabilities"]}
        self.assertEqual(frag_ids, set(P2_B3_11_CAPABILITIES))


class P2Sb71SparkshaperVisionaryEngineTests(unittest.TestCase):
    def test_sparkshaper_animates_planeswalker_and_grants_flying_hexproof_scry_p2_sb_71(self) -> None:
        engine = _make_engine(("A", "B"))
        spark = _place_card_on_battlefield(engine, seat="A", oracle_id=SPARKSHAPER_ORACLE_ID, ref="SV1")
        jace = _place_card_on_battlefield(engine, seat="A", oracle_id="cc2b6e58-2d6f-495e-95f3-9496105c4cba", ref="JACE1")
        item = _push_resolving_trigger(
            engine,
            controller="A",
            ref="S1",
            label="Sparkshaper Visionary trigger",
            source_object_id=spark.object_id,
            context={"source_logical_object_id": spark.logical_object_id},
        )
        raw_effect = {
            "op": SPARKSHAPER_ANIMATE_OP,
            "p2_b3_11_version": 1,
            "power": 3,
            "toughness": 3,
            "colors": ["U"],
            "card_types": ["Creature"],
            "subtypes": ["Bird"],
            "keywords": ["Flying", "Hexproof"],
            "scry_count": 1,
        }
        bound = bind_p2_b3_11_effect(engine, item, raw_effect)
        self.assertEqual(bound["_source_object_id"], spark.object_id)

        intent = SparkshaperVisionaryAnimateIntent(
            actor="A",
            stack_ref=item.ref,
            source_object_id=spark.object_id,
            source_logical_object_id=spark.logical_object_id,
            target_refs=(jace.ref,),
            power=3,
            toughness=3,
            colors=("U",),
            card_types=("Creature",),
            subtypes=("Bird",),
            keywords=("Flying", "Hexproof"),
            scry_count=1,
            reason="Sparkshaper Visionary",
        )
        actor, refs = execute_p2_b3_11_intent(engine, intent)
        self.assertEqual(actor, "A")
        self.assertEqual(refs, (jace.ref,))

        eff = engine._effective_characteristics(jace)
        types, subtypes, _ = engine._effective_type_parts(jace)
        self.assertIn("creature", types)
        self.assertNotIn("planeswalker", types)
        self.assertIn("bird", subtypes)
        self.assertEqual(eff.get("power"), 3)
        self.assertEqual(eff.get("toughness"), 3)
        self.assertIn("U", {str(c).upper() for c in eff.get("colors", ())})
        keywords_cf = {str(k).casefold() for k in eff.get("keywords", ())}
        self.assertIn("flying", keywords_cf)
        self.assertIn("hexproof", keywords_cf)
        self.assertIsNotNone(engine.semantics.get(SPARKSHAPER_SCRY_PROGRAM_KEY))

        # Projection must not leak opponent hidden hand contents.
        pkt = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        self.assertIn("hand_n", pkt["state"]["players"]["B"])
        self.assertIsInstance(authoritative_state_hash(engine.state), str)

    def test_sparkshaper_rejects_opponent_planeswalker_and_allows_zero_targets_p2_sb_71(self) -> None:
        engine = _make_engine(("A", "B"))
        spark = _place_card_on_battlefield(engine, seat="A", oracle_id=SPARKSHAPER_ORACLE_ID, ref="SV2")
        opp_pw = _place_card_on_battlefield(engine, seat="B", oracle_id="cc2b6e58-2d6f-495e-95f3-9496105c4cba", ref="JACE_B")
        item = _push_resolving_trigger(
            engine,
            controller="A",
            ref="S2",
            label="Sparkshaper Visionary trigger",
            source_object_id=spark.object_id,
            context={"source_logical_object_id": spark.logical_object_id},
        )
        intent_empty = SparkshaperVisionaryAnimateIntent(
            actor="A",
            stack_ref=item.ref,
            source_object_id=spark.object_id,
            source_logical_object_id=spark.logical_object_id,
            target_refs=(),
            power=3,
            toughness=3,
            colors=("U",),
            card_types=("Creature",),
            subtypes=("Bird",),
            keywords=("Flying", "Hexproof"),
            scry_count=1,
            reason="Sparkshaper Visionary",
        )
        _, refs = execute_p2_b3_11_intent(engine, intent_empty)
        self.assertEqual(refs, ())

        # Opponent's planeswalker is ignored even if passed in target_refs.
        intent_opp = SparkshaperVisionaryAnimateIntent(
            actor="A",
            stack_ref=item.ref,
            source_object_id=spark.object_id,
            source_logical_object_id=spark.logical_object_id,
            target_refs=(opp_pw.ref,),
            power=3,
            toughness=3,
            colors=("U",),
            card_types=("Creature",),
            subtypes=("Bird",),
            keywords=("Flying", "Hexproof"),
            scry_count=1,
            reason="Sparkshaper Visionary",
        )
        _, refs_opp = execute_p2_b3_11_intent(engine, intent_opp)
        self.assertEqual(refs_opp, ())
        types_b, _, _ = engine._effective_type_parts(opp_pw)
        self.assertIn("planeswalker", types_b)


class P2Sb71ArchivistOfGondorEngineTests(unittest.TestCase):
    def test_archivist_commander_becomes_monarch_when_none_p2_sb_71(self) -> None:
        engine = _make_engine(("A", "B"))
        arch = _place_card_on_battlefield(engine, seat="A", oracle_id=ARCHIVIST_ORACLE_ID, ref="AG1")
        self.assertIsNone(engine.state.monarch)
        item = _push_resolving_trigger(
            engine,
            controller="A",
            ref="S10",
            label="Archivist of Gondor commander trigger",
            source_object_id=arch.object_id,
            context={
                "combat": True,
                "target_kind": "player",
                "source_is_commander": True,
                "source_owner": "A",
            },
        )
        raw = {"op": ARCHIVIST_MONARCH_OP, "p2_b3_11_version": 1, "player": "$controller"}
        bound = bind_p2_b3_11_effect(engine, item, raw)
        self.assertIsNone(bound["_skip_reason"])

        intent = ArchivistCommanderMonarchIntent(
            actor="A",
            stack_ref=item.ref,
            skip_reason=bound["_skip_reason"],
            reason="Archivist of Gondor",
        )
        actor, result = execute_p2_b3_11_intent(engine, intent)
        self.assertEqual(actor, "A")
        self.assertEqual(result, "A")
        self.assertEqual(engine.state.monarch, "A")

    def test_archivist_commander_does_not_steal_existing_monarch_p2_sb_71(self) -> None:
        engine = _make_engine(("A", "B"))
        arch = _place_card_on_battlefield(engine, seat="A", oracle_id=ARCHIVIST_ORACLE_ID, ref="AG2")
        engine.become_monarch("B", reason="prior effect")
        self.assertEqual(engine.state.monarch, "B")
        item = _push_resolving_trigger(
            engine,
            controller="A",
            ref="S11",
            label="Archivist of Gondor commander trigger",
            source_object_id=arch.object_id,
            context={
                "combat": True,
                "target_kind": "player",
                "source_is_commander": True,
                "source_owner": "A",
            },
        )
        raw = {"op": ARCHIVIST_MONARCH_OP, "p2_b3_11_version": 1, "player": "$controller"}
        bound = bind_p2_b3_11_effect(engine, item, raw)
        self.assertEqual(bound["_skip_reason"], "monarch_already_exists")

        intent = ArchivistCommanderMonarchIntent(
            actor="A",
            stack_ref=item.ref,
            skip_reason=bound["_skip_reason"],
            reason="Archivist of Gondor",
        )
        _, result = execute_p2_b3_11_intent(engine, intent)
        self.assertIsNone(result)
        self.assertEqual(engine.state.monarch, "B")

    def test_archivist_monarch_draws_on_monarch_end_step_only_p2_sb_71(self) -> None:
        engine = _make_engine(("A", "B"))
        arch = _place_card_on_battlefield(engine, seat="A", oracle_id=ARCHIVIST_ORACLE_ID, ref="AG3")
        engine.become_monarch("B", reason="setup")
        hand_before_b = len(engine.state.players["B"].zones["hand"])

        # On A's end step (A is NOT monarch): skip.
        item_a = _push_resolving_trigger(
            engine,
            controller="A",
            ref="S20",
            label="Archivist end step A",
            source_object_id=arch.object_id,
            context={"step": "end_step", "player": "A"},
        )
        raw = {"op": ARCHIVIST_DRAW_OP, "p2_b3_11_version": 1, "count": 1}
        bound_a = bind_p2_b3_11_effect(engine, item_a, raw)
        self.assertEqual(bound_a["_skip_reason"], "not_monarchs_end_step")
        _, drawn_a = execute_p2_b3_11_intent(
            engine,
            ArchivistMonarchEndStepDrawIntent(
                actor="A",
                stack_ref=item_a.ref,
                monarch=bound_a["_monarch"],
                count=1,
                skip_reason=bound_a["_skip_reason"],
                reason="Archivist of Gondor",
            ),
        )
        self.assertEqual(drawn_a, [])
        self.assertEqual(len(engine.state.players["B"].zones["hand"]), hand_before_b)

        # On B's end step (B IS monarch): B draws 1 card!
        engine.state.stack.pop()
        item_b = _push_resolving_trigger(
            engine,
            controller="A",
            ref="S21",
            label="Archivist end step B",
            source_object_id=arch.object_id,
            context={"step": "end_step", "player": "B"},
        )
        bound_b = bind_p2_b3_11_effect(engine, item_b, raw)
        self.assertIsNone(bound_b["_skip_reason"])
        self.assertEqual(bound_b["_monarch"], "B")
        _, drawn_b = execute_p2_b3_11_intent(
            engine,
            ArchivistMonarchEndStepDrawIntent(
                actor="A",
                stack_ref=item_b.ref,
                monarch=bound_b["_monarch"],
                count=1,
                skip_reason=bound_b["_skip_reason"],
                reason="Archivist of Gondor",
            ),
        )
        self.assertEqual(len(drawn_b), 1)
        self.assertEqual(len(engine.state.players["B"].zones["hand"]), hand_before_b + 1)


if __name__ == "__main__":
    unittest.main()
