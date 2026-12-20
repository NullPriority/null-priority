"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-109`` (``p2-b3-49``).

Covers 2 cards:
1. Obscura Charm (``884eaa3f-b6af-4f0e-b0e7-cd40666986ce``, SNC)
   - Choose one: return multicolored permanent card (MV<=3) from graveyard tapped;
     counter instant or sorcery spell; or destroy creature or planeswalker (MV<=3).
2. Parnesse, the Subtle Brush (``c6040e8d-dac3-4bed-8d1d-d7d44aa10c86``, NCC)
   - Whenever you or a permanent you control becomes the target of a spell or
     ability an opponent controls, counter that spell or ability unless that
     player pays 4 life.
   - Whenever you copy a spell, up to one target opponent may also copy that
     spell. They may choose new targets for that copy.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.p2_modal_spells_01_runtime import (
    OBSCURA_CHARM_NAME,
    OBSCURA_CHARM_OP,
    OBSCURA_CHARM_ORACLE_ID,
    OBSCURA_MODE_COUNTER,
    OBSCURA_MODE_DESTROY,
    OBSCURA_MODE_RETURN,
    PARNESSE_COPY_OP,
    PARNESSE_LIFE_TAX,
    PARNESSE_NAME,
    PARNESSE_ORACLE_ID,
    PARNESSE_TAX_OP,
    ObscuraCharmIntent,
    ParnesseCopyIntent,
    ParnesseTaxIntent,
    bind_p2_b3_49_effect,
    collect_obscura_counter_targets,
    collect_obscura_destroy_targets,
    collect_obscura_return_targets,
    execute_p2_b3_49_intent,
)


class _DummyContinuation:
    def __init__(self, effect: dict) -> None:
        self.effect = effect


def _make_deck(name: str, commander: str, filler: str = "Island") -> DeckDefinition:
    return DeckDefinition(
        name=name,
        commanders=(commander,),
        entries=(
            DeckEntry(commander, 1, "commander"),
            DeckEntry(filler, 99, "mainboard"),
        ),
    )


def _create_engine(db: CardDatabase) -> CommanderEngine:
    decks = {
        "p1": _make_deck("P1", PARNESSE_NAME, "Island"),
        "p2": _make_deck("P2", "Isamaru, Hound of Konda", "Plains"),
    }
    return CommanderEngine.create(
        db,
        decks,
        first_player="p1",
        config=GameConfig(seed=109),
    )


def _add_card(
    engine: CommanderEngine,
    db: CardDatabase,
    *,
    card_name: str,
    owner: str,
    zone: str,
    ref: str,
    object_id: str | None = None,
    tapped: bool = False,
    extra_annotations: dict | None = None,
) -> CardInstance:
    rec = db.lookup(card_name)
    assert rec is not None, f"Card not found in DB: {card_name}"
    oid = object_id or ref
    ann: dict = {
        "type_line": rec.type_line,
        "mana_value": rec.mana_value,
        "colors": list(rec.colors),
    }
    if extra_annotations:
        ann.update(extra_annotations)
    inst = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=owner,
        zone=zone,
        tapped=tapped,
        marked_damage=0,
        annotations=ann,
    )
    engine.state.cards[oid] = inst
    engine.state.players[owner].zones.setdefault(zone, []).append(oid)
    return inst


class TestP2Sb109WireAndRegistry(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_oracle_ids_match_db_p2_sb_109(self) -> None:
        obscura = self.db.lookup(OBSCURA_CHARM_NAME)
        parnesse = self.db.lookup(PARNESSE_NAME)
        self.assertIsNotNone(obscura)
        self.assertIsNotNone(parnesse)
        self.assertEqual(obscura.oracle_id, OBSCURA_CHARM_ORACLE_ID)
        self.assertEqual(parnesse.oracle_id, PARNESSE_ORACLE_ID)

    def test_wire_spec_loads_without_oracle_hash_p2_sb_109(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b3_49.json"
        )
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        for handler_doc in raw["handlers"]:
            self.assertNotIn("oracle_id", handler_doc)
            self.assertNotIn("oracle_text_hash", handler_doc)

        handlers = load_p2_wire_spec_handlers()
        face_names: set[str] = set()
        for h in handlers:
            face_names.update(h.face_names)
        self.assertIn(OBSCURA_CHARM_NAME, face_names)
        self.assertIn(PARNESSE_NAME, face_names)

    def test_choice_registry_has_all_ops_p2_sb_109(self) -> None:
        registry = default_semantic_choice_registry()
        for op in (OBSCURA_CHARM_OP, PARNESSE_TAX_OP, PARNESSE_COPY_OP):
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing handler for op {op}")

    def test_cap_fragment_has_no_test_modules_p2_sb_109(self) -> None:
        frag_path = (
            Path(__file__).resolve().parent.parent
            / "local"
            / "cap-fragments"
            / "p2_sb_109.json"
        )
        if frag_path.exists():
            data = json.loads(frag_path.read_text(encoding="utf-8"))
            self.assertNotIn("test_modules", data)
            for cap in data.get("capabilities", []):
                self.assertNotIn("test_modules", cap)


class TestObscuraCharmP2Sb109(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_mode_return_multicolored_permanent_tapped_p2_sb_109(self) -> None:
        engine = _create_engine(self.db)
        # Legal: multicolored permanent MV<=3 (e.g. "Baleful Strix", UB, Artifact Creature, MV 2)
        legal = _add_card(
            engine, self.db, card_name="Baleful Strix", owner="p1", zone="graveyard", ref="gy_legal"
        )
        # Illegal: monocolored (MV 1)
        _add_card(
            engine, self.db, card_name="Isamaru, Hound of Konda", owner="p1", zone="graveyard", ref="gy_mono"
        )
        # Illegal: instant/sorcery
        _add_card(
            engine, self.db, card_name="Obscura Charm", owner="p1", zone="graveyard", ref="gy_inst"
        )
        # Illegal: multicolored MV > 3
        _add_card(
            engine, self.db, card_name=PARNESSE_NAME, owner="p1", zone="graveyard", ref="gy_big"
        )

        targets = collect_obscura_return_targets(engine, "p1")
        self.assertEqual(targets, ("gy_legal",))

        result = execute_p2_b3_49_intent(
            engine,
            ObscuraCharmIntent(
                actor="p1",
                controller="p1",
                mode=OBSCURA_MODE_RETURN,
                target_ref="gy_legal",
            ),
        )
        self.assertEqual(result["outcome"], "returned_tapped")
        self.assertIn(legal.object_id, engine.state.players["p1"].zones["battlefield"])
        self.assertNotIn(legal.object_id, engine.state.players["p1"].zones["graveyard"])
        self.assertTrue(getattr(legal, "tapped", False))

    def test_mode_counter_instant_or_sorcery_only_p2_sb_109(self) -> None:
        engine = _create_engine(self.db)
        bolt_card = _add_card(
            engine, self.db, card_name="Lightning Bolt", owner="p2", zone="stack", ref="stk_bolt"
        )
        bolt_item = StackItem(
            ref="stk_bolt",
            stack_id="stk_bolt",
            label="Lightning Bolt",
            kind="spell",
            controller="p2",
        )
        ability_item = StackItem(
            ref="stk_ab",
            stack_id="stk_ab",
            label="Triggered Ability",
            kind="triggered_ability",
            controller="p2",
        )
        charm_item = StackItem(
            ref="stk_self",
            stack_id="stk_self",
            label=OBSCURA_CHARM_NAME,
            kind="spell",
            controller="p1",
        )
        engine.state.stack.extend([bolt_item, ability_item, charm_item])

        targets = collect_obscura_counter_targets(engine, exclude_ref="stk_self")
        self.assertEqual(targets, ("stk_bolt",))

        result = execute_p2_b3_49_intent(
            engine,
            ObscuraCharmIntent(
                actor="p1",
                controller="p1",
                mode=OBSCURA_MODE_COUNTER,
                target_ref="stk_bolt",
                source_ref="stk_self",
            ),
        )
        self.assertEqual(result["outcome"], "countered")
        self.assertNotIn(bolt_item, engine.state.stack)
        self.assertIn(bolt_card.object_id, engine.state.players["p2"].zones["graveyard"])

    def test_mode_destroy_creature_or_pw_respects_mv_and_indestructible_p2_sb_109(self) -> None:
        engine = _create_engine(self.db)
        small = _add_card(
            engine, self.db, card_name="Isamaru, Hound of Konda", owner="p2", zone="battlefield", ref="bf_small"
        )
        indestr = _add_card(
            engine,
            self.db,
            card_name="Baleful Strix",
            owner="p2",
            zone="battlefield",
            ref="bf_ind",
            extra_annotations={"indestructible": True},
        )
        _add_card(
            engine, self.db, card_name=PARNESSE_NAME, owner="p2", zone="battlefield", ref="bf_big"
        )

        targets = collect_obscura_destroy_targets(engine)
        self.assertEqual(set(targets), {"bf_small", "bf_ind"})

        res1 = execute_p2_b3_49_intent(
            engine,
            ObscuraCharmIntent(
                actor="p1",
                controller="p1",
                mode=OBSCURA_MODE_DESTROY,
                target_ref="bf_small",
            ),
        )
        self.assertEqual(res1["outcome"], "destroyed")
        self.assertIn(small.object_id, engine.state.players["p2"].zones["graveyard"])

        res2 = execute_p2_b3_49_intent(
            engine,
            ObscuraCharmIntent(
                actor="p1",
                controller="p1",
                mode=OBSCURA_MODE_DESTROY,
                target_ref="bf_ind",
            ),
        )
        self.assertEqual(res2["outcome"], "protected_indestructible")
        self.assertIn(indestr.object_id, engine.state.players["p2"].zones["battlefield"])

    def test_choice_handler_two_step_flow_p2_sb_109(self) -> None:
        engine = _create_engine(self.db)
        _add_card(
            engine, self.db, card_name="Isamaru, Hound of Konda", owner="p2", zone="battlefield", ref="bf_isamaru"
        )
        handler = default_semantic_choice_registry().handler_for_operation(OBSCURA_CHARM_OP)
        effect = {"op": OBSCURA_CHARM_OP, "p2_b3_49_version": 1, "_actor": "p1"}
        ctx = SimpleNamespace(actor="p1", query=engine)

        prep1 = handler.prepare(effect, ctx)
        self.assertIsInstance(prep1.request.choice, ScalarChoice)
        self.assertIn(OBSCURA_MODE_DESTROY, prep1.request.choice.legal_values)

        comp1 = handler.complete(_DummyContinuation(dict(prep1.continuation_effect)), {"mode": OBSCURA_MODE_DESTROY}, engine)
        self.assertEqual(len(comp1.prepend_effects), 1)

        prep2 = handler.prepare(comp1.prepend_effects[0], ctx)
        self.assertIsInstance(prep2.request.choice, ObjectChoice)
        self.assertEqual(prep2.request.choice.legal_refs, ("bf_isamaru",))

        comp2 = handler.complete(_DummyContinuation(dict(prep2.continuation_effect)), {"target_ref": "bf_isamaru"}, engine)
        self.assertEqual(len(comp2.intents), 1)
        self.assertIsInstance(comp2.intents[0], ObscuraCharmIntent)
        self.assertEqual(comp2.intents[0].target_ref, "bf_isamaru")


class TestParnesseTheSubtleBrushP2Sb109(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_tax_trigger_pay_4_life_keeps_spell_p2_sb_109(self) -> None:
        engine = _create_engine(self.db)
        start_life = int(engine.state.players["p2"].life)
        spell = StackItem(
            ref="stk_bolt_1",
            stack_id="stk_bolt_1",
            label="Lightning Bolt",
            kind="spell",
            controller="p2",
        )
        engine.state.stack.append(spell)

        result = execute_p2_b3_49_intent(
            engine,
            ParnesseTaxIntent(
                actor="p2",
                controller="p1",
                opponent_id="p2",
                spell_or_ability_ref="stk_bolt_1",
                paid=True,
            ),
        )
        self.assertTrue(result["paid"])
        self.assertFalse(result["countered"])
        self.assertEqual(engine.state.players["p2"].life, start_life - PARNESSE_LIFE_TAX)
        self.assertIn(spell, engine.state.stack)

    def test_tax_trigger_decline_or_low_life_counters_p2_sb_109(self) -> None:
        engine = _create_engine(self.db)
        engine.state.players["p2"].life = 3
        bolt_card = _add_card(
            engine, self.db, card_name="Lightning Bolt", owner="p2", zone="stack", ref="stk_bolt_low"
        )
        spell = StackItem(
            ref="stk_bolt_low",
            stack_id="stk_bolt_low",
            label="Lightning Bolt",
            kind="spell",
            controller="p2",
        )
        engine.state.stack.append(spell)

        handler = default_semantic_choice_registry().handler_for_operation(PARNESSE_TAX_OP)
        effect = {
            "op": PARNESSE_TAX_OP,
            "p2_b3_49_version": 1,
            "_actor": "p1",
            "_opponent_id": "p2",
            "_spell_or_ability_ref": "stk_bolt_low",
        }
        prep = handler.prepare(effect, SimpleNamespace(actor="p1", query=engine))
        self.assertEqual(prep.request.choice.legal_values, ("decline",))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                _DummyContinuation(dict(prep.continuation_effect)),
                {"decision": "pay_life"},
                engine,
            )

        comp = handler.complete(
            _DummyContinuation(dict(prep.continuation_effect)),
            {"decision": "decline"},
            engine,
        )
        result = execute_p2_b3_49_intent(engine, comp.intents[0])
        self.assertFalse(result["paid"])
        self.assertTrue(result["countered"])
        self.assertNotIn(spell, engine.state.stack)
        self.assertIn(bolt_card.object_id, engine.state.players["p2"].zones["graveyard"])

    def test_copy_trigger_share_accept_and_decline_p2_sb_109(self) -> None:
        engine = _create_engine(self.db)
        orig = StackItem(
            ref="stk_opt",
            stack_id="stk_opt",
            label="Opt",
            kind="spell",
            controller="p1",
        )
        engine.state.stack.append(orig)

        handler = default_semantic_choice_registry().handler_for_operation(PARNESSE_COPY_OP)
        effect = {
            "op": PARNESSE_COPY_OP,
            "p2_b3_49_version": 1,
            "_actor": "p1",
            "_copied_spell_ref": "stk_opt",
        }
        ctx = SimpleNamespace(actor="p1", query=engine)
        prep1 = handler.prepare(effect, ctx)
        self.assertIn("p2", prep1.request.choice.legal_values)
        self.assertIn("none", prep1.request.choice.legal_values)

        # Opponent accepts
        comp1 = handler.complete(_DummyContinuation(dict(prep1.continuation_effect)), {"opponent_id": "p2"}, engine)
        prep2 = handler.prepare(comp1.prepend_effects[0], ctx)
        comp2 = handler.complete(
            _DummyContinuation(dict(prep2.continuation_effect)),
            {"decision": "copy", "new_targets": ["p1"]},
            engine,
        )
        res_acc = execute_p2_b3_49_intent(engine, comp2.intents[0])
        self.assertTrue(res_acc["copied"])
        self.assertEqual(len(engine.state.stack), 2)
        self.assertEqual(engine.state.stack[-1].controller, "p2")
        self.assertEqual(engine.state.stack[-1].kind, "spell_copy")

        # Decline via 'none'
        comp_none = handler.complete(_DummyContinuation(dict(prep1.continuation_effect)), {"opponent_id": "none"}, engine)
        res_none = execute_p2_b3_49_intent(engine, comp_none.intents[0])
        self.assertFalse(res_none["copied"])
        self.assertEqual(len(engine.state.stack), 2)

    def test_bind_p2_b3_49_effect_p2_sb_109(self) -> None:
        item = SimpleNamespace(
            controller="p1",
            source_ref="src_parnesse",
            ref="trg_1",
            event_details={"opponent_id": "p2", "spell_or_ability_ref": "stk_x"},
        )
        bound = bind_p2_b3_49_effect(
            None,
            item,
            {"op": PARNESSE_TAX_OP, "p2_b3_49_version": 1},
        )
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_opponent_id"], "p2")
        self.assertEqual(bound["_spell_or_ability_ref"], "stk_x")


if __name__ == "__main__":
    unittest.main()
