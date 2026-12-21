"""Stage B unit tests for P2 Batch 3 ``p2-sb-96`` (``p2-b3-36``).

Cards tested:
1. The Horus Heresy (``fc315174-d063-41dd-9379-11d95c5fd4ed``)
   - Chapter I: gain control of up to one nonlegendary creature per opponent
     for as long as the Saga remains on the battlefield (CR 611.2b / Layer 2).
   - Chapter II: draw a card for each creature you control but don't own.
   - Chapter III: starting with controller, each player chooses a creature in
     APNAP order, then destroy all distinct chosen creatures simultaneously.
2. The Red Terror (``557bd3c9-1c60-480d-9650-30c317506097``)
   - Advanced Species: once per distinct red source you control that deals
     positive damage in a batch, put a +1/+1 counter on The Red Terror.
"""

from __future__ import annotations

import os
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, SemanticChoiceError
from quorune.semantic_choices.tokens_counters_12_choices import (
    HorusHeresyChapter1ChoiceHandler,
    HorusHeresyChapter3ChoiceHandler,
    P2_B3_36_CHOICE_HANDLERS,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.tokens_counters_11_runtime import (
    HORUS_HERESY_CH1_OP,
    HORUS_HERESY_CH1_TEMPLATE_ID,
    HORUS_HERESY_CH2_OP,
    HORUS_HERESY_CH2_TEMPLATE_ID,
    HORUS_HERESY_CH3_OP,
    HORUS_HERESY_CH3_TEMPLATE_ID,
    HORUS_HERESY_NAME,
    HORUS_HERESY_ORACLE_ID,
    HorusHeresyChapter1Intent,
    HorusHeresyChapter2Intent,
    HorusHeresyChapter3Intent,
    P2_B3_36_INTENT_TYPES,
    P2_B3_36_OPS,
    RED_TERROR_NAME,
    RED_TERROR_OP,
    RED_TERROR_ORACLE_ID,
    RED_TERROR_TEMPLATE_ID,
    RedTerrorCounterIntent,
    bind_p2_b3_36_effect,
    count_red_terror_triggers,
    count_unowned_creatures,
    execute_p2_b3_36_intent,
)


def _card_db() -> CardDatabase:
    path = os.environ.get(
        "MTG_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
    return CardDatabase(path)


def _make_decks(p1_card: str = "Mountain", p2_card: str = "Forest") -> list[DeckDefinition]:
    def _deck(name: str, cmd: str, filler: str) -> DeckDefinition:
        return DeckDefinition(
            name=name,
            commanders=(cmd,),
            entries=(
                DeckEntry(cmd, 1, "commander"),
                DeckEntry(filler, 99, "mainboard"),
            ),
        )

    return [
        _deck("P1", "Sol Ring" if p1_card == "Mountain" else p1_card, "Mountain"),
        _deck("P2", "Sol Ring" if p2_card == "Forest" else p2_card, "Forest"),
    ]


class _FakeQuery:
    def __init__(self, rows: list[Any]):
        self._rows = list(rows)

    def objects(self, zones=("battlefield",), controller=None):
        out = []
        for r in self._rows:
            if getattr(r, "zone", "battlefield") not in zones:
                continue
            if controller is not None and getattr(r, "controller", None) != controller:
                continue
            out.append(r)
        return out


class TestP2Sb96SpecAndWiring(unittest.TestCase):
    def test_cards_compile_cleanly_p2_sb_96(self):
        db = _card_db()
        face_names = {name for h in discover_p2_face_handlers() for name in h.face_names}
        self.assertIn(HORUS_HERESY_NAME, face_names)
        self.assertIn(RED_TERROR_NAME, face_names)

        hh_rec = db.lookup(HORUS_HERESY_NAME)
        self.assertEqual(hh_rec.oracle_id, HORUS_HERESY_ORACLE_ID)
        hh_ir = compile_oracle_card(hh_rec)
        hh_nodes = hh_ir.faces[0].nodes
        self.assertEqual(len(hh_nodes), 3)
        self.assertEqual(
            [n.template_id for n in hh_nodes],
            [
                HORUS_HERESY_CH1_TEMPLATE_ID,
                HORUS_HERESY_CH2_TEMPLATE_ID,
                HORUS_HERESY_CH3_TEMPLATE_ID,
            ],
        )
        self.assertEqual(
            [n.event for n in hh_nodes],
            ["saga.chapter.1", "saga.chapter.2", "saga.chapter.3"],
        )
        self.assertEqual([True, False, True], [n.lowerable for n in hh_nodes])
        self.assertIn("requires_effect_lowering", hh_nodes[1].runtime_coverage)

        rt_rec = db.lookup(RED_TERROR_NAME)
        self.assertEqual(rt_rec.oracle_id, RED_TERROR_ORACLE_ID)
        rt_ir = compile_oracle_card(rt_rec)
        rt_nodes = rt_ir.faces[0].nodes
        self.assertEqual(len(rt_nodes), 1)
        self.assertEqual(rt_nodes[0].template_id, RED_TERROR_TEMPLATE_ID)
        self.assertEqual(rt_nodes[0].event, "damage.dealt.batch")
        self.assertFalse(rt_nodes[0].lowerable)
        self.assertIn("requires_effect_lowering", rt_nodes[0].runtime_coverage)

    def test_intents_and_choice_handlers_registered_p2_sb_96(self):
        for intent_cls in P2_B3_36_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)
        self.assertEqual(len(P2_B3_36_CHOICE_HANDLERS), 2)
        registered_ops = set(default_semantic_choice_registry().operations)
        self.assertIn(HORUS_HERESY_CH1_OP, registered_ops)
        self.assertIn(HORUS_HERESY_CH3_OP, registered_ops)
        self.assertEqual(
            P2_B3_36_OPS,
            {HORUS_HERESY_CH1_OP, HORUS_HERESY_CH2_OP, HORUS_HERESY_CH3_OP, RED_TERROR_OP},
        )


class TestHorusHeresyP2Sb96(unittest.TestCase):
    def _make_engine(self) -> CommanderEngine:
        db = _card_db()
        decks = {
            "P1": DeckDefinition(
                name="P1",
                commanders=(HORUS_HERESY_NAME,),
                entries=(DeckEntry(HORUS_HERESY_NAME, 1, "commander"), DeckEntry("Mountain", 99, "mainboard")),
            ),
            "P2": DeckDefinition(
                name="P2",
                commanders=(RED_TERROR_NAME,),
                entries=(DeckEntry(RED_TERROR_NAME, 1, "commander"), DeckEntry("Forest", 99, "mainboard")),
            ),
        }
        return CommanderEngine.create(db, decks, first_player="P1", config=GameConfig(seed=96))

    def _spawn_permanent(
        self,
        engine: CommanderEngine,
        owner: str,
        name: str,
        type_line: str,
        *,
        controller: str | None = None,
        colors: tuple[str, ...] = (),
        power: str = "2",
        toughness: str = "2",
    ) -> CardInstance:
        ref = engine._next_ref("OBJ")
        oid = f"oid-{ref}"
        rec = engine.card_db.lookup(name)
        card = CardInstance(
            object_id=oid,
            ref=ref,
            oracle_id=rec.oracle_id,
            printed_name=rec.name,
            owner=owner,
            controller=controller or owner,
            zone="battlefield",
            annotations={
                "name": rec.name,
                "type_line": type_line or rec.type_line,
                "colors": list(colors) if colors else list(rec.colors),
                "power": power,
                "toughness": toughness,
            },
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[card.controller].zones["battlefield"].append(card.object_id)
        return card

    def test_ch1_choice_handler_filters_nonlegendary_and_skips_empty_p2_sb_96(self):
        handler = HorusHeresyChapter1ChoiceHandler()
        rows = [
            SimpleNamespace(ref="r_leg", logical_object_id="l_leg", zone="battlefield", controller="P2", type_line="Legendary Creature — Human", phased_out=False),
            SimpleNamespace(ref="r_non", logical_object_id="l_non", zone="battlefield", controller="P2", type_line="Creature — Goblin", phased_out=False),
            SimpleNamespace(ref="r_art", logical_object_id="l_art", zone="battlefield", controller="P3", type_line="Artifact", phased_out=False),
        ]
        ctx = SimpleNamespace(actor="P1", players=("P1", "P2", "P3"), query=_FakeQuery(rows))
        prep = handler.prepare({"op": HORUS_HERESY_CH1_OP, "p2_b3_36_version": 1, "_actor": "P1"}, ctx)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, ("r_non",))
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)

        # Completing with invalid (legendary) ref must fail
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, ("r_leg",), ctx)

        # Completing with valid nonlegendary ref advances to auto-continue (P3 has no creatures)
        comp = handler.complete(prep.continuation_effect, ("r_non",), ctx)
        self.assertEqual(len(comp.prepend_effects), 1)
        prep2 = handler.prepare(comp.prepend_effects[0], ctx)
        self.assertIsNone(prep2.request)
        self.assertIsNotNone(prep2.auto_continue)
        sels = prep2.auto_continue.prepend_effects[0]["_selections"]
        self.assertEqual(len(sels), 1)
        self.assertEqual(sels[0]["ref"], "r_non")

    def test_ch1_skips_when_saga_left_battlefield_p2_sb_96(self):
        engine = self._make_engine()
        target = self._spawn_permanent(engine, "P2", "Grizzly Bears", "Creature — Bear")
        intent = HorusHeresyChapter1Intent(
            actor="P1",
            source_object_id="missing-saga",
            source_logical_object_id="missing-saga-lid",
            selections=(("P2", target.ref, target.logical_object_id),),
        )
        res = execute_creation_intent(engine, intent)
        self.assertEqual(res["gained"], ())
        self.assertEqual(target.controller, "P2")

    def test_ch1_gains_control_while_saga_present_p2_sb_96(self):
        engine = self._make_engine()
        saga = self._spawn_permanent(engine, "P1", HORUS_HERESY_NAME, "Enchantment — Saga")
        target = self._spawn_permanent(engine, "P2", "Grizzly Bears", "Creature — Bear")
        legend = self._spawn_permanent(engine, "P2", "Thalia, Guardian of Thraben", "Legendary Creature — Human Soldier")
        intent = HorusHeresyChapter1Intent(
            actor="P1",
            source_object_id=saga.object_id,
            source_logical_object_id=saga.logical_object_id,
            selections=(
                ("P2", target.ref, target.logical_object_id),
                ("P2", legend.ref, legend.logical_object_id),
            ),
        )
        res = execute_p2_b3_36_intent(engine, intent)
        self.assertEqual(res["gained"], (target.ref,))
        self.assertTrue(len(engine.state.continuous_effects) >= 1)

    def test_ch2_draws_for_unowned_creatures_only_p2_sb_96(self):
        engine = self._make_engine()
        # 1 owned creature (does NOT count)
        self._spawn_permanent(engine, "P1", "Elvish Mystic", "Creature — Elf Druid", controller="P1")
        # 2 unowned creatures controlled by P1 (count)
        self._spawn_permanent(engine, "P2", "Grizzly Bears", "Creature — Bear", controller="P1")
        self._spawn_permanent(engine, "P2", "Runeclaw Bear", "Creature — Bear", controller="P1")
        # 1 unowned noncreature artifact controlled by P1 (does NOT count)
        self._spawn_permanent(engine, "P2", "Sol Ring", "Artifact", controller="P1")
        self.assertEqual(count_unowned_creatures(engine, "P1"), 2)

        hand_before = len(engine.state.players["P1"].zones["hand"])
        res = execute_p2_b3_36_intent(engine, HorusHeresyChapter2Intent(actor="P1"))
        self.assertEqual(res["unowned_count"], 2)
        self.assertEqual(res["drawn"], 2)
        self.assertEqual(len(engine.state.players["P1"].zones["hand"]), hand_before + 2)

    def test_ch3_apnap_choices_then_simultaneous_destroy_p2_sb_96(self):
        handler = HorusHeresyChapter3ChoiceHandler()
        rows = [
            SimpleNamespace(ref="c1", zone="battlefield", controller="P1", type_line="Creature — Elf", phased_out=False),
            SimpleNamespace(ref="c2", zone="battlefield", controller="P2", type_line="Creature — Bear", phased_out=False),
        ]
        ctx = SimpleNamespace(actor="P1", players=("P1", "P2"), query=_FakeQuery(rows))
        p1_prep = handler.prepare({"op": HORUS_HERESY_CH3_OP, "p2_b3_36_version": 1, "_actor": "P1"}, ctx)
        self.assertEqual(p1_prep.request.public_context["current_player"], "P1")
        self.assertEqual(p1_prep.request.choice.legal_refs, ("c1", "c2"))

        comp1 = handler.complete(p1_prep.continuation_effect, ("c2",), ctx)
        p2_prep = handler.prepare(comp1.prepend_effects[0], ctx)
        self.assertEqual(p2_prep.request.public_context["current_player"], "P2")

        # Both players can choose the same creature
        comp2 = handler.complete(p2_prep.continuation_effect, ("c2",), ctx)
        final_prep = handler.prepare(comp2.prepend_effects[0], ctx)
        self.assertIsNone(final_prep.request)
        self.assertEqual(final_prep.auto_continue.prepend_effects[0]["_chosen_refs"], ("c2", "c2"))

        # Execution destroys deduplicated creatures
        engine = self._make_engine()
        c1 = self._spawn_permanent(engine, "P1", "Elvish Mystic", "Creature — Elf")
        c2 = self._spawn_permanent(engine, "P2", "Grizzly Bears", "Creature — Bear")
        res = execute_p2_b3_36_intent(
            engine,
            HorusHeresyChapter3Intent(actor="P1", target_refs=(c2.ref, c2.ref)),
        )
        self.assertEqual(res["chosen_refs"], (c2.ref,))
        bf_refs = {
            engine.state.cards[oid].ref
            for p in engine.state.players.values()
            for oid in p.zones["battlefield"]
            if oid in engine.state.cards
        }
        self.assertIn(c1.ref, bf_refs)
        self.assertNotIn(c2.ref, bf_refs)


class TestTheRedTerrorP2Sb96(unittest.TestCase):
    def _make_engine(self) -> CommanderEngine:
        db = _card_db()
        decks = {
            "P1": DeckDefinition(
                name="P1",
                commanders=(RED_TERROR_NAME,),
                entries=(DeckEntry(RED_TERROR_NAME, 1, "commander"), DeckEntry("Mountain", 99, "mainboard")),
            ),
            "P2": DeckDefinition(
                name="P2",
                commanders=(HORUS_HERESY_NAME,),
                entries=(DeckEntry(HORUS_HERESY_NAME, 1, "commander"), DeckEntry("Forest", 99, "mainboard")),
            ),
        }
        return CommanderEngine.create(db, decks, first_player="P1", config=GameConfig(seed=96))

    def test_count_red_terror_triggers_batch_rules_p2_sb_96(self):
        # Single red source hitting 3 recipients in one batch => 1 trigger
        events_single = [
            {"source_object_id": "s1", "source_controller": "P1", "source_colors": ("R",), "amount": 2},
            {"source_object_id": "s1", "source_controller": "P1", "source_colors": ("R",), "amount": 2},
            {"source_object_id": "s1", "source_controller": "P1", "source_colors": ("R",), "amount": 3},
        ]
        self.assertEqual(count_red_terror_triggers("P1", events_single), 1)

        # Two distinct red sources in one batch => 2 triggers
        # Plus non-red source (0), opponent red source (0), prevented (0), zero damage (0)
        events_mixed = [
            {"source_object_id": "s1", "source_controller": "P1", "source_colors": ("R",), "amount": 1},
            {"source_object_id": "s2", "source_controller": "P1", "source_colors": ("R", "G"), "amount": 4},
            {"source_object_id": "s3", "source_controller": "P1", "source_colors": ("G",), "amount": 5},
            {"source_object_id": "s4", "source_controller": "P2", "source_colors": ("R",), "amount": 3},
            {"source_object_id": "s5", "source_controller": "P1", "source_colors": ("R",), "amount": 2, "prevented": True},
            {"source_object_id": "s6", "source_controller": "P1", "source_colors": ("R",), "amount": 0},
        ]
        self.assertEqual(count_red_terror_triggers("P1", events_mixed), 2)

    def test_red_terror_counter_placement_and_source_left_p2_sb_96(self):
        engine = self._make_engine()
        ref = engine._next_ref("OBJ")
        rt = CardInstance(
            object_id="rt-oid",
            ref=ref,
            oracle_id=RED_TERROR_ORACLE_ID,
            printed_name=RED_TERROR_NAME,
            owner="P1",
            controller="P1",
            zone="battlefield",
            annotations={
                "name": RED_TERROR_NAME,
                "type_line": "Legendary Creature — Tyranid",
                "colors": ["R"],
                "power": "4",
                "toughness": "3",
            },
        )
        engine.state.cards[rt.object_id] = rt
        engine.state.players["P1"].zones["battlefield"].append(rt.object_id)

        item = StackItem(stack_id=1, ref="STK-1", label="Advanced Species", kind="trigger", controller="P1")
        bound = bind_p2_b3_36_effect(
            engine,
            item,
            {
                "op": RED_TERROR_OP,
                "p2_b3_36_version": 1,
                "_actor": "P1",
                "_source_object_id": rt.object_id,
                "_source_logical_object_id": rt.logical_object_id,
                "count": 2,
            },
        )
        self.assertIsInstance(bound, RedTerrorCounterIntent)
        res = execute_p2_b3_36_intent(engine, bound)
        self.assertEqual(res["placed"], 2)
        self.assertEqual(rt.counters.get("+1/+1"), 2)

        # If The Red Terror left the battlefield before resolution, no counter is placed
        engine.state.players["P1"].zones["battlefield"].remove(rt.object_id)
        res_gone = execute_p2_b3_36_intent(engine, bound)
        self.assertEqual(res_gone["placed"], 0)


if __name__ == "__main__":
    unittest.main()
