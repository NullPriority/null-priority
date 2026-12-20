"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-147`` (``p2-b4-27``).

Covers 2 cards:
1. Curious Herd (``e6f2e363-e361-4571-af37-6c63da04bdbf``)
   - ``Choose target opponent. You create X 3/3 green Beast creature tokens,
     where X is the number of artifacts that player controls.``
2. Decoy Gambit (``94d9878e-9786-438c-8b33-c1dff730b748``)
   - ``For each opponent, choose up to one target creature that player controls,
     then return that creature to its owner's hand unless its controller has
     you draw a card.``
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
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_choices.tokens_counters_10_choices import (
    CuriousHerdChoiceHandler,
    DecoyGambitChoiceHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.tokens_counters_curious_decoy_runtime import (
    CURIOUS_HERD_CAPABILITY,
    CURIOUS_HERD_EVENT,
    CURIOUS_HERD_HANDLER_ID,
    CURIOUS_HERD_NAME,
    CURIOUS_HERD_OP,
    CURIOUS_HERD_ORACLE_ID,
    CURIOUS_HERD_STATS_KEY,
    CURIOUS_HERD_TEMPLATE_ID,
    DECOY_GAMBIT_CAPABILITY,
    DECOY_GAMBIT_EVENT,
    DECOY_GAMBIT_HANDLER_ID,
    DECOY_GAMBIT_NAME,
    DECOY_GAMBIT_OP,
    DECOY_GAMBIT_ORACLE_ID,
    DECOY_GAMBIT_STATS_KEY,
    DECOY_GAMBIT_TEMPLATE_ID,
    P2_B4_27_INTENT_TYPES,
    P2_B4_27_OPS,
    CuriousHerdIntent,
    DecoyGambitIntent,
    bind_p2_b4_27_effect,
)


def _make_deck(name: str, commander: str, fillers: list[tuple[str, int]]) -> DeckDefinition:
    entries = [DeckEntry(name=commander, quantity=1, board="commander")]
    for card_name, qty in fillers:
        entries.append(DeckEntry(name=card_name, quantity=qty, board="mainboard"))
    return DeckDefinition(name=name, entries=tuple(entries), commanders=(commander,))


class TestP2Sb147(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _create_engine(self) -> CommanderEngine:
        d1 = _make_deck(
            "P1",
            "Tromokratis",
            [("Forest", 48), ("Island", 49), (CURIOUS_HERD_NAME, 1), (DECOY_GAMBIT_NAME, 1)],
        )
        d2 = _make_deck("P2", "Tromokratis", [("Forest", 99)])
        d3 = _make_deck("P3", "Tromokratis", [("Island", 99)])
        return CommanderEngine.create(
            self.db,
            {"p1": d1, "p2": d2, "p3": d3},
            first_player="p1",
            config=GameConfig(seed=147),
        )

    def _place_card(
        self,
        engine: CommanderEngine,
        *,
        obj_id: str,
        name: str,
        oracle_id: str,
        type_line: str,
        controller: str,
        owner: str | None = None,
        zone: str = "battlefield",
    ) -> CardInstance:
        real_owner = owner or controller
        card = CardInstance(
            object_id=obj_id,
            ref=obj_id,
            oracle_id=oracle_id,
            printed_name=name,
            zone=zone,
            owner=real_owner,
            controller=controller,
            annotations={"type_line": type_line},
        )
        engine.state.cards[obj_id] = card
        engine.state.players[controller].zones.setdefault(zone, []).append(obj_id)
        return card

    def _oracle_id_for(self, card_name: str) -> str:
        row = self.db.lookup(card_name)
        return str(row.oracle_id) if row is not None else CURIOUS_HERD_ORACLE_ID

    def test_registration_and_wire_specs_p2_sb_147(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_27.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        by_name = {h["card_name"]: h for h in data["handlers"]}
        self.assertIn(CURIOUS_HERD_NAME, by_name)
        self.assertIn(DECOY_GAMBIT_NAME, by_name)
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        registry = default_semantic_choice_registry()
        self.assertEqual(registry.handler_for_operation(CURIOUS_HERD_OP).handler_id, CURIOUS_HERD_HANDLER_ID)
        self.assertEqual(registry.handler_for_operation(DECOY_GAMBIT_OP).handler_id, DECOY_GAMBIT_HANDLER_ID)
        for intent_cls in P2_B4_27_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)
        self.assertEqual(P2_B4_27_OPS, frozenset({CURIOUS_HERD_OP, DECOY_GAMBIT_OP}))

        # Verify wire spec loader sees both cards cleanly
        loaded = [
            h
            for h in load_p2_wire_spec_handlers()
            if h.face_names & {CURIOUS_HERD_NAME, DECOY_GAMBIT_NAME}
        ]
        self.assertEqual(len(loaded), 2)

        # Verify compile_oracle_card produces lowered nodes for both cards
        ch_row = self.db.lookup(CURIOUS_HERD_NAME)
        dg_row = self.db.lookup(DECOY_GAMBIT_NAME)
        self.assertIsNotNone(ch_row)
        self.assertIsNotNone(dg_row)
        self.assertEqual(ch_row.oracle_id, CURIOUS_HERD_ORACLE_ID)
        self.assertEqual(dg_row.oracle_id, DECOY_GAMBIT_ORACLE_ID)
        ch_nodes = compile_oracle_card(ch_row).faces[0].nodes
        dg_nodes = compile_oracle_card(dg_row).faces[0].nodes
        self.assertTrue(ch_nodes[0].lowerable)
        self.assertEqual(ch_nodes[0].template_id, CURIOUS_HERD_TEMPLATE_ID)
        self.assertIn(CURIOUS_HERD_CAPABILITY, by_name[CURIOUS_HERD_NAME]["nodes"][0]["capability_deps"])
        self.assertTrue(dg_nodes[0].lowerable)
        self.assertEqual(dg_nodes[0].template_id, DECOY_GAMBIT_TEMPLATE_ID)
        self.assertIn(DECOY_GAMBIT_CAPABILITY, by_name[DECOY_GAMBIT_NAME]["nodes"][0]["capability_deps"])

    def test_curious_herd_choice_and_resolution_p2_sb_147(self) -> None:
        engine = self._create_engine()
        handler = CuriousHerdChoiceHandler()
        sol_oid = self._oracle_id_for("Sol Ring")
        forest_oid = self._oracle_id_for("Forest")

        # p2 controls 2 artifacts and 1 land; p3 controls 1 artifact; p1 controls 1 artifact
        self._place_card(engine, obj_id="art_p2_1", name="Sol Ring", oracle_id=sol_oid, type_line="Artifact", controller="p2")
        self._place_card(engine, obj_id="art_p2_2", name="Mana Vault", oracle_id=sol_oid, type_line="Artifact Creature — Golem", controller="p2")
        self._place_card(engine, obj_id="land_p2_1", name="Forest", oracle_id=forest_oid, type_line="Basic Land — Forest", controller="p2")
        self._place_card(engine, obj_id="art_p3_1", name="Arcane Signet", oracle_id=sol_oid, type_line="Artifact", controller="p3")
        self._place_card(engine, obj_id="art_p1_1", name="Mind Stone", oracle_id=sol_oid, type_line="Artifact", controller="p1")

        ctx = SimpleNamespace(state=engine.state, actor="p1")
        effect = {"op": CURIOUS_HERD_OP, "p2_b4_27_version": 1, "_actor": "p1", "_source_ref": "ch_src_1"}
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        self.assertEqual(set(prep.request.choice.legal_values), {"p2", "p3"})

        comp = handler.complete(prep.continuation_effect, {"target_opponent": "p2"}, ctx)
        self.assertEqual(len(comp.intents), 1)
        intent = comp.intents[0]
        self.assertIsInstance(intent, CuriousHerdIntent)
        self.assertEqual(intent.target_opponent, "p2")

        actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(details["artifact_count"], 2)
        self.assertEqual(details["tokens_created"], 2)
        self.assertEqual(len(details["token_refs"]), 2)

        for tok_ref in details["token_refs"]:
            tok = engine.state.cards[tok_ref]
            self.assertEqual(tok.zone, "battlefield")
            self.assertEqual(tok.controller, "p1")
            self.assertTrue(tok.is_token)
            self.assertEqual(tok.annotations["power"], 3)
            self.assertEqual(tok.annotations["toughness"], 3)
            self.assertEqual(tok.annotations["colors"], ["G"])
            self.assertIn("Beast", tok.annotations["type_line"])

        self.assertTrue(any(ev.code == CURIOUS_HERD_EVENT for ev in engine.state.events))
        self.assertEqual(len(engine.state.players["p1"].stats[CURIOUS_HERD_STATS_KEY]), 1)

    def test_curious_herd_preset_and_version_guard_p2_sb_147(self) -> None:
        engine = self._create_engine()
        handler = CuriousHerdChoiceHandler()
        ctx = SimpleNamespace(state=engine.state, actor="p1")

        # Preset target auto-continues with 0 artifacts -> 0 tokens
        prep = handler.prepare(
            {"op": CURIOUS_HERD_OP, "p2_b4_27_version": 1, "_actor": "p1", "_source_ref": "ch_src_2", "target_opponent": "p3"},
            ctx,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        _actor, details = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertEqual(details["tokens_created"], 0)

        with self.assertRaises(SemanticChoiceError):
            handler.prepare({"op": CURIOUS_HERD_OP, "p2_b4_27_version": 99}, ctx)

    def test_decoy_gambit_choice_and_bounce_unless_draw_p2_sb_147(self) -> None:
        engine = self._create_engine()
        handler = DecoyGambitChoiceHandler()
        bear_oid = self._oracle_id_for("Tromokratis")

        c_p2_a = self._place_card(engine, obj_id="cr_p2_a", name="Bear A", oracle_id=bear_oid, type_line="Creature — Bear", controller="p2")
        c_p2_b = self._place_card(engine, obj_id="cr_p2_b", name="Bear B", oracle_id=bear_oid, type_line="Creature — Bear", controller="p2")
        c_p3_a = self._place_card(engine, obj_id="cr_p3_a", name="Bear C", oracle_id=bear_oid, type_line="Creature — Bear", controller="p3")
        self._place_card(engine, obj_id="cr_p1_a", name="Own Bear", oracle_id=bear_oid, type_line="Creature — Bear", controller="p1")

        ctx = SimpleNamespace(state=engine.state, actor="p1")
        effect = {"op": DECOY_GAMBIT_OP, "p2_b4_27_version": 1, "_actor": "p1", "_source_ref": "dg_src_1"}
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 2)
        self.assertNotIn("cr_p1_a", prep.request.choice.legal_refs)

        # Selecting two creatures from p2 keeps only the first per opponent, plus one from p3.
        comp = handler.complete(
            prep.continuation_effect,
            {
                "target_refs": [c_p2_a.ref, c_p2_b.ref, c_p3_a.ref],
                "controller_draw_choices": {c_p2_a.ref: False, c_p3_a.ref: True},
            },
            ctx,
        )
        intent = comp.intents[0]
        self.assertIsInstance(intent, DecoyGambitIntent)
        self.assertEqual(intent.target_refs, (c_p2_a.ref, c_p3_a.ref))

        hand_before = len(engine.state.players["p1"].zones["hand"])
        actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(details["bounced_refs"], (c_p2_a.ref,))
        self.assertEqual(len(details["drawn_refs"]), 1)
        self.assertEqual(c_p2_a.zone, "hand")
        self.assertEqual(c_p2_b.zone, "battlefield")
        self.assertEqual(c_p3_a.zone, "battlefield")
        self.assertEqual(len(engine.state.players["p1"].zones["hand"]), hand_before + 1)

        self.assertTrue(any(ev.code == DECOY_GAMBIT_EVENT for ev in engine.state.events))
        self.assertEqual(len(engine.state.players["p1"].stats[DECOY_GAMBIT_STATS_KEY]), 1)

    def test_decoy_gambit_empty_library_bounces_p2_sb_147(self) -> None:
        engine = self._create_engine()
        bear_oid = self._oracle_id_for("Tromokratis")
        c_p2 = self._place_card(engine, obj_id="cr_p2_empty", name="Bear E", oracle_id=bear_oid, type_line="Creature — Bear", controller="p2")
        engine.state.players["p1"].zones["library"].clear()

        intent = DecoyGambitIntent(
            actor="p1",
            source_ref="dg_src_empty",
            target_refs=(c_p2.ref,),
            controller_draw_choices=((c_p2.ref, True),),
        )
        _actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(details["drawn_refs"], ())
        self.assertEqual(details["bounced_refs"], (c_p2.ref,))
        self.assertEqual(c_p2.zone, "hand")

    def test_stack_effect_binding_p2_sb_147(self) -> None:
        engine = self._create_engine()
        item = StackItem(
            ref="stk_b4_27_1",
            stack_id="1",
            label=CURIOUS_HERD_NAME,
            kind="spell",
            controller="p1",
            source_object_id="ch_src_bind",
            context={"target_opponent": "p2", "effects": []},
        )
        bound = bind_p2_b4_27_effect(
            engine,
            item,
            {"op": CURIOUS_HERD_OP, "p2_b4_27_version": 1},
        )
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "ch_src_bind")
        self.assertEqual(bound["target_opponent"], "p2")

        with self.assertRaises(SemanticNodeError):
            bind_p2_b4_27_effect(
                engine,
                item,
                {"op": CURIOUS_HERD_OP, "p2_b4_27_version": 2},
            )


if __name__ == "__main__":
    unittest.main()
