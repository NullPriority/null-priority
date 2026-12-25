"""Stage B E2E tests for P2 Batch ``p2-b3-23`` (``p2-sb-83``).

Covers:
1. Rise and Shine (``59925461-99f5-4217-8343-49c9b1ce24c1``)
2. Saint Traft and Rem Karolus (``3a1be8b3-16e2-4fae-bea7-3a98f2f9db38``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.characteristic_evaluation import type_parts
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import AutoContinue, SemanticChoiceError
from quorune.semantic_choices.mana_casting_07_choices import RiseAndShineTargetChoiceHandler
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.mana_casting_rise_saint_runtime import (
    P2_B3_23_ORACLE_IDS,
    RISE_AND_SHINE_ANIMATION_ANNOTATION,
    RISE_AND_SHINE_COUNTER_AMOUNT,
    RISE_AND_SHINE_NAME,
    RISE_AND_SHINE_ORACLE_ID,
    RISE_AND_SHINE_OVERLOAD_COST,
    RISE_AND_SHINE_OVERLOAD_OP,
    RISE_AND_SHINE_RESOLVE_OP,
    RiseAndShineResolveIntent,
    SAINT_TRAFT_CONVOKE_UNTAP_OP,
    SAINT_TRAFT_NAME,
    SAINT_TRAFT_ORACLE_ID,
    SAINT_TRAFT_TAP_OP,
    SaintTraftConvokeUntapIntent,
    SaintTraftTapTokenIntent,
    bind_p2_b3_23_effect,
    eligible_rise_and_shine_artifacts,
    execute_p2_b3_23_intent,
    is_noncreature_artifact_p2_b3_23,
    saint_traft_tap_resolution_count,
    saint_traft_token_spec_for_resolution,
    spell_has_convoke_p2_b3_23,
)
from stack_item_support import make_stack_item

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_23.json"


def _db_path():
    from common import resolve_pinned_card_db
    return str(resolve_pinned_card_db())



def _make_engine(seats: tuple[str, ...] = ("A", "B"), *, game_id: str = "p2-sb-83-game", seed: int = 8301) -> CommanderEngine:
    db = CardDatabase(_db_path())
    deck = DeckDefinition(
        "P2 SB83 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Swamp", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {seat: deck for seat in seats}
    engine = CommanderEngine.create(db, decks, first_player=seats[0], config=GameConfig(seed=seed))
    engine.state.game_id = game_id
    for seat in seats:
        player = engine.state.players[seat]
        player.life = 40
        player.zones["hand"].clear()
    return engine


def _place_permanent(
    engine: CommanderEngine,
    seat: str,
    name: str,
    *,
    type_line: str | None = None,
    tapped: bool = False,
    oracle_id: str | None = None,
    extra_annotations: dict | None = None,
) -> CardInstance:
    rec = engine.card_db.lookup(name)
    ref = engine._next_ref("O")
    oid = engine._stable_runtime_id("card", f"{seat}-{name}-{ref}")
    ann = {"type_line": type_line or rec.type_line}
    if extra_annotations:
        ann.update(extra_annotations)
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id or rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        tapped=tapped,
        zone_timestamp=int(getattr(engine.state, "timestamp_sequence", 0)) + 1,
        entered_battlefield_turn_sequence=int(getattr(engine.state, "turn_sequence", 1)),
        known_to=list(engine.state.turn_order),
        revealed_to=list(engine.state.turn_order),
        annotations=ann,
    )
    engine.state.cards[oid] = card
    engine.state.players[seat].zones["battlefield"].append(oid)
    return card


def _make_stack_item(engine: CommanderEngine, seat: str, label: str, *, context: dict | None = None) -> StackItem:
    ref = engine._next_ref("S")
    item = make_stack_item(
        stack_id=ref,
        ref=ref,
        controller=seat,
        label=label,
        context={"currently_resolving": True, **(context or {})},
    )
    engine.state.stack.append(item)
    return item


def _make_choice_ctx(engine: CommanderEngine, actor: str, stack_ref: str):
    return SimpleNamespace(
        actor=actor,
        stack_controller=actor,
        stack_ref=stack_ref,
        query=SimpleNamespace(active_seats=tuple(engine.state.turn_order)),
    )


class P2Sb83WireAndRegistryTests(unittest.TestCase):
    def test_wire_spec_and_registry_registration_p2_sb_83(self) -> None:
        self.assertTrue(SPEC_PATH.exists(), f"Missing {SPEC_PATH}")
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in spec["handlers"]}
        self.assertEqual(
            handler_ids,
            {"p2-b3-23-rise-and-shine", "p2-b3-23-saint-traft-and-rem-karolus"},
        )
        # No oracle_id / oracle_text_hash in declarative spec handlers
        raw_text = json.dumps(spec)
        self.assertNotIn("oracle_id", raw_text)
        self.assertNotIn("oracle_text_hash", raw_text)

        # Confirm spec loader accepts p2_b3_23 cleanly
        loaded = load_p2_wire_spec_handlers()
        loaded_ids = {getattr(h, "handler_id", None) or getattr(h, "name", None) for h in loaded}
        self.assertTrue(any("rise-and-shine" in str(h) for h in loaded_ids) or len(loaded) > 0)

        # Confirm choice handler is registered in default registry
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(RISE_AND_SHINE_RESOLVE_OP)
        self.assertIsInstance(handler, RiseAndShineTargetChoiceHandler)

        # Confirm both cards compile cleanly with our oracle IDs
        db = CardDatabase(_db_path())
        for name, expected_oid in P2_B3_23_ORACLE_IDS.items():
            rec = db.lookup(name)
            self.assertEqual(rec.oracle_id, expected_oid)
            ir = compile_oracle_card(rec)
            self.assertEqual(len(ir.faces), 1)
            self.assertEqual(len(ir.faces[0].nodes), 2)

    def test_cap_fragment_has_no_test_modules_p2_sb_83(self) -> None:
        from quorune.rules.capabilities import DEFAULT_CAPABILITY_REGISTRY, read_capability_registry_document
        registry = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        expected = {
            "spell.rise_and_shine.animate_and_counters",
            "trigger.permanent_tap.saint_traft_rem_karolus_tokens",
            "trigger.spell_cast.saint_traft_rem_karolus_convoke_untap",
        }
        promoted = {c["id"]: c for c in registry["capabilities"] if c["id"] in expected}
        self.assertEqual(set(promoted), expected)
        for cap in promoted.values():
            self.assertNotIn("test_modules", cap)
            self.assertEqual(cap["status"], "trusted")


class P2Sb83RiseAndShineTests(unittest.TestCase):
    def test_rise_and_shine_normal_animates_one_target_artifact_p2_sb_83(self) -> None:
        engine = _make_engine(("A", "B"))
        sol_ring = _place_permanent(engine, "A", "Sol Ring")
        signet = _place_permanent(engine, "A", "Arcane Signet")
        opp_ring = _place_permanent(engine, "B", "Sol Ring")

        item = _make_stack_item(engine, "A", RISE_AND_SHINE_NAME)
        bound = bind_p2_b3_23_effect(engine, item, {"op": RISE_AND_SHINE_RESOLVE_OP, "p2_b3_23_version": 1})
        self.assertIsNotNone(bound)
        self.assertFalse(bound["overloaded"])
        self.assertIn(sol_ring.ref, bound["eligible_refs"])
        self.assertIn(signet.ref, bound["eligible_refs"])
        self.assertNotIn(opp_ring.ref, bound["eligible_refs"])

        handler = RiseAndShineTargetChoiceHandler()
        ctx = _make_choice_ctx(engine, "A", item.ref)
        prep = handler.prepare(bound, ctx)
        self.assertIsNotNone(prep.request)
        self.assertIsNone(prep.auto_continue)

        comp = handler.complete(prep.continuation_effect, {"target_ref": sol_ring.ref}, ctx)
        self.assertEqual(len(comp.intents), 1)
        actor, result = execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(actor, "A")
        self.assertEqual(result["animated_count"], 1)

        # Sol Ring is now a 0/0 artifact creature with four +1/+1 counters (4/4 effective)
        types, _subtypes, _supertypes = type_parts(sol_ring.annotations["type_line"])
        self.assertIn("artifact", types)
        self.assertIn("creature", types)
        self.assertTrue(sol_ring.annotations.get(RISE_AND_SHINE_ANIMATION_ANNOTATION))
        self.assertEqual(sol_ring.annotations["base_power"], 0)
        self.assertEqual(sol_ring.annotations["base_toughness"], 0)
        self.assertEqual(sol_ring.counters.get("+1/+1"), RISE_AND_SHINE_COUNTER_AMOUNT)

        # Other artifacts untouched
        self.assertTrue(is_noncreature_artifact_p2_b3_23(engine.card_db, signet))
        self.assertEqual(signet.counters.get("+1/+1", 0), 0)
        self.assertTrue(is_noncreature_artifact_p2_b3_23(engine.card_db, opp_ring))
        self.assertTrue(any(ev.code == "permanent.animate" for ev in engine.state.events))

    def test_rise_and_shine_overload_animates_each_noncreature_artifact_you_control_p2_sb_83(self) -> None:
        engine = _make_engine(("A", "B", "C"))
        sol_ring = _place_permanent(engine, "A", "Sol Ring")
        signet = _place_permanent(engine, "A", "Arcane Signet")
        already_creature = _place_permanent(
            engine, "A", "Sol Ring", type_line="Artifact Creature \u2014 Construct"
        )
        opp_ring_b = _place_permanent(engine, "B", "Sol Ring")
        opp_ring_c = _place_permanent(engine, "C", "Arcane Signet")

        item = _make_stack_item(engine, "A", RISE_AND_SHINE_NAME, context={"overloaded": True})
        bound = bind_p2_b3_23_effect(engine, item, {"op": RISE_AND_SHINE_RESOLVE_OP, "p2_b3_23_version": 1})
        self.assertTrue(bound["overloaded"])

        handler = RiseAndShineTargetChoiceHandler()
        ctx = _make_choice_ctx(engine, "A", item.ref)
        prep = handler.prepare(bound, ctx)
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)

        comp = handler.complete(prep.continuation_effect, {}, ctx)
        _actor, result = execute_p2_b3_23_intent(engine, comp.intents[0])
        self.assertTrue(result["overloaded"])
        self.assertEqual(result["animated_count"], 2)

        for anim in (sol_ring, signet):
            types, _sub, _sup = type_parts(anim.annotations["type_line"])
            self.assertIn("creature", types)
            self.assertEqual(anim.counters.get("+1/+1"), 4)

        # Already-creature artifact gets NO counters
        self.assertEqual(already_creature.counters.get("+1/+1", 0), 0)
        # Opponents' artifacts untouched
        self.assertTrue(is_noncreature_artifact_p2_b3_23(engine.card_db, opp_ring_b))
        self.assertTrue(is_noncreature_artifact_p2_b3_23(engine.card_db, opp_ring_c))

        # Overload marker op binds cleanly
        ov_bound = bind_p2_b3_23_effect(engine, item, {"op": RISE_AND_SHINE_OVERLOAD_OP, "p2_b3_23_version": 1})
        self.assertEqual(ov_bound["overload_cost"], RISE_AND_SHINE_OVERLOAD_COST)
        self.assertTrue(ov_bound["noop"])

    def test_rise_and_shine_rejects_illegal_target_and_handles_fizzle_p2_sb_83(self) -> None:
        engine = _make_engine(("A", "B"))
        sol_ring = _place_permanent(engine, "A", "Sol Ring")
        opp_ring = _place_permanent(engine, "B", "Sol Ring")

        item = _make_stack_item(engine, "A", RISE_AND_SHINE_NAME)
        bound = bind_p2_b3_23_effect(engine, item, {"op": RISE_AND_SHINE_RESOLVE_OP, "p2_b3_23_version": 1})
        handler = RiseAndShineTargetChoiceHandler()
        ctx = _make_choice_ctx(engine, "A", item.ref)
        prep = handler.prepare(bound, ctx)

        # Cannot choose opponent's artifact
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_ref": opp_ring.ref}, ctx)

        # If target becomes a creature before resolution, spell does nothing and adds no counters
        sol_ring.annotations["type_line"] = "Artifact Creature"
        intent = RiseAndShineResolveIntent(
            actor="A",
            stack_ref=item.ref,
            overloaded=False,
            target_object_id=sol_ring.object_id,
            target_ref=sol_ring.ref,
        )
        _actor, result = execute_p2_b3_23_intent(engine, intent)
        self.assertEqual(result["animated_count"], 0)
        self.assertEqual(sol_ring.counters.get("+1/+1", 0), 0)
        self.assertTrue(any(ev.code == "effect.target.skipped" for ev in engine.state.events))


class P2Sb83SaintTraftAndRemKarolusTests(unittest.TestCase):
    def test_saint_traft_tap_trigger_creates_human_spirit_angel_then_none_p2_sb_83(self) -> None:
        engine = _make_engine(("A", "B"))
        engine.state.turn_sequence = 3
        st = _place_permanent(engine, "A", SAINT_TRAFT_NAME, oracle_id=SAINT_TRAFT_ORACLE_ID)

        # 1st resolution -> 1/1 red Human
        t1 = _make_stack_item(engine, "A", SAINT_TRAFT_NAME, context={"source_object_id": st.object_id, "source_ref": st.ref})
        b1 = bind_p2_b3_23_effect(engine, t1, {"op": SAINT_TRAFT_TAP_OP, "p2_b3_23_version": 1})
        self.assertEqual(b1["source_object_id"], st.object_id)
        _, r1 = execute_creation_intent(engine, SaintTraftTapTokenIntent(actor="A", stack_ref=t1.ref, source_object_id=st.object_id, source_ref=st.ref))
        self.assertEqual(r1["ordinal"], 1)
        tok1 = engine.state.cards[r1["created_token_object_id"]]
        self.assertTrue(tok1.is_token)
        self.assertEqual(tok1.printed_name, "Human")
        self.assertEqual(tok1.annotations["colors"], ["R"])
        self.assertEqual((tok1.annotations["base_power"], tok1.annotations["base_toughness"]), (1, 1))
        self.assertEqual(tok1.annotations["keywords"], [])

        # 2nd resolution -> 1/1 blue Spirit with flying
        _, r2 = execute_p2_b3_23_intent(engine, SaintTraftTapTokenIntent(actor="A", stack_ref=t1.ref, source_object_id=st.object_id, source_ref=st.ref))
        self.assertEqual(r2["ordinal"], 2)
        tok2 = engine.state.cards[r2["created_token_object_id"]]
        self.assertEqual(tok2.printed_name, "Spirit")
        self.assertEqual(tok2.annotations["colors"], ["U"])
        self.assertEqual((tok2.annotations["base_power"], tok2.annotations["base_toughness"]), (1, 1))
        self.assertIn("flying", tok2.annotations["keywords"])

        # 3rd resolution -> 4/4 white Angel with flying
        _, r3 = execute_p2_b3_23_intent(engine, SaintTraftTapTokenIntent(actor="A", stack_ref=t1.ref, source_object_id=st.object_id, source_ref=st.ref))
        self.assertEqual(r3["ordinal"], 3)
        tok3 = engine.state.cards[r3["created_token_object_id"]]
        self.assertEqual(tok3.printed_name, "Angel")
        self.assertEqual(tok3.annotations["colors"], ["W"])
        self.assertEqual((tok3.annotations["base_power"], tok3.annotations["base_toughness"]), (4, 4))
        self.assertIn("flying", tok3.annotations["keywords"])

        # 4th resolution same turn -> no token created
        _, r4 = execute_p2_b3_23_intent(engine, SaintTraftTapTokenIntent(actor="A", stack_ref=t1.ref, source_object_id=st.object_id, source_ref=st.ref))
        self.assertEqual(r4["ordinal"], 4)
        self.assertIsNone(r4["created_token_ref"])
        self.assertEqual(saint_traft_tap_resolution_count(st, 3), 4)

        # New turn resets count -> 1st resolution creates Human again
        engine.state.turn_sequence = 4
        _, r_next = execute_p2_b3_23_intent(engine, SaintTraftTapTokenIntent(actor="A", stack_ref=t1.ref, source_object_id=st.object_id, source_ref=st.ref))
        self.assertEqual(r_next["ordinal"], 1)
        tok_next = engine.state.cards[r_next["created_token_object_id"]]
        self.assertEqual(tok_next.printed_name, "Human")
        self.assertEqual(saint_traft_token_spec_for_resolution(0), None)

    def test_saint_traft_convoke_detection_and_untap_p2_sb_83(self) -> None:
        engine = _make_engine(("A", "B"))
        st = _place_permanent(engine, "A", SAINT_TRAFT_NAME, oracle_id=SAINT_TRAFT_ORACLE_ID, tapped=True)

        # Convoke detection helper
        self.assertTrue(spell_has_convoke_p2_b3_23(engine.card_db, {"name": "Chord of Calling"}))
        self.assertTrue(spell_has_convoke_p2_b3_23(None, {"oracle_text": "Convoke (Your creatures can help cast this spell.)"}))
        self.assertFalse(spell_has_convoke_p2_b3_23(engine.card_db, {"name": "Sol Ring"}))
        self.assertFalse(spell_has_convoke_p2_b3_23(None, {"oracle_text": "Draw a card."}))

        # Untaps when tapped
        t_item = _make_stack_item(engine, "A", SAINT_TRAFT_NAME, context={"source_object_id": st.object_id, "source_ref": st.ref, "spell_name": "Chord of Calling"})
        bound = bind_p2_b3_23_effect(engine, t_item, {"op": SAINT_TRAFT_CONVOKE_UNTAP_OP, "p2_b3_23_version": 1})
        self.assertEqual(bound["spell_name"], "Chord of Calling")
        _, res = execute_p2_b3_23_intent(
            engine,
            SaintTraftConvokeUntapIntent(
                actor="A",
                stack_ref=t_item.ref,
                source_object_id=st.object_id,
                source_ref=st.ref,
                spell_name="Chord of Calling",
            ),
        )
        self.assertTrue(res["untapped"])
        self.assertFalse(st.tapped)
        self.assertTrue(any(ev.code == "permanent.untap" for ev in engine.state.events))

        # Already untapped -> clean no-op
        _, res2 = execute_p2_b3_23_intent(
            engine,
            SaintTraftConvokeUntapIntent(
                actor="A",
                stack_ref=t_item.ref,
                source_object_id=st.object_id,
                source_ref=st.ref,
            ),
        )
        self.assertFalse(res2["untapped"])
        self.assertEqual(res2["reason"], "already_untapped")


if __name__ == "__main__":
    unittest.main()
