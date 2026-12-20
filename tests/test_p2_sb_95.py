"""Stage B real CommanderEngine tests for P2 Bundle ``p2-b3-35`` (``p2-sb-95``).

Covers 2 cards:
1. Neyam Shai Murad (``9466cfc1-a8fe-44a0-abd2-5d2dfe7110e0``, ``{2}{W}{B}``)
   - Whenever Neyam Shai Murad deals combat damage to a player, you may have that
     player return target permanent card from their graveyard to their hand. If
     you do, that player chooses a permanent card in your graveyard, then you
     put it onto the battlefield under your control.
   - Gatherer rulings: illegal target removes the ability without letting the
     opponent choose; target is chosen on stack placement, opponent's choice on
     resolution.
2. Out of the Tombs (``473a7998-669d-4181-83fe-f178a2e781f0``, ``{2}{B}``)
   - At the beginning of your upkeep, put two eon counters on this enchantment,
     then mill cards equal to the number of eon counters on it.
   - If you would draw a card while your library has no cards in it, instead
     return a creature card from your graveyard to the battlefield. If you can't,
     you lose the game.
   - Gatherer ruling: multi-card draws are processed independently so Out of the
     Tombs applies to each draw attempted while the library is empty.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.p2_reanimate_graveyard_02_choices import (
    NeyamShaiMuradChoiceHandler,
    OutOfTheTombsDrawChoiceHandler,
    P2_B3_35_CHOICE_HANDLERS,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_reanimate_graveyard_02_runtime import (
    NEYAM_SHAI_MURAD_NAME,
    NEYAM_SHAI_MURAD_OP,
    NEYAM_SHAI_MURAD_ORACLE_ID,
    NeyamShaiMuradTradeIntent,
    OUT_OF_THE_TOMBS_COUNTER_KIND,
    OUT_OF_THE_TOMBS_DRAW_OP,
    OUT_OF_THE_TOMBS_NAME,
    OUT_OF_THE_TOMBS_ORACLE_ID,
    OUT_OF_THE_TOMBS_UPKEEP_OP,
    OutOfTheTombsDrawReplacementIntent,
    OutOfTheTombsUpkeepIntent,
    P2_B3_35_INTENT_TYPES,
    P2_B3_35_OPS,
    bind_p2_b3_35_effect,
    execute_p2_b3_35_intent,
    resolve_out_of_the_tombs_multi_draw,
    resolve_out_of_the_tombs_upkeep,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result


def _make_deck(commander: str, fillers: list[tuple[str, int]]) -> DeckDefinition:
    entries = [DeckEntry(commander, 1, "commander")]
    for name, qty in fillers:
        entries.append(DeckEntry(name, qty, "mainboard"))
    return DeckDefinition(
        name=f"deck-{commander.lower().replace(' ', '-')}",
        commanders=(commander,),
        entries=tuple(entries),
    )


def _make_engine(db: CardDatabase, seed: int = 95) -> CommanderEngine:
    p1_deck = _make_deck(
        "Neyam Shai Murad",
        [
            ("Out of the Tombs", 1),
            ("Plains", 49),
            ("Swamp", 49),
        ],
    )
    p2_deck = _make_deck(
        "Isamaru, Hound of Konda",
        [
            ("Plains", 99),
        ],
    )
    return CommanderEngine.create(
        db,
        {"p1": p1_deck, "p2": p2_deck},
        first_player="p1",
        config=GameConfig(seed=seed),
    )


def _find_or_place_card(
    engine: CommanderEngine,
    name: str,
    owner: str,
    zone: str,
    *,
    controller: str | None = None,
    suffix: str = "1",
) -> CardInstance:
    rec = engine.card_db.lookup(name)
    assert rec is not None, f"Card not found in DB: {name}"
    oid = f"test-{owner}-{name.lower().replace(' ', '-')}-{suffix}"
    card = CardInstance(
        object_id=oid,
        ref=oid,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=controller or owner,
        zone=zone,
    )
    engine.state.cards[oid] = card
    zone_list = engine.state.players[owner].zones.setdefault(zone, [])
    if oid not in zone_list:
        zone_list.append(oid)
    return card


def _fake_query(engine: CommanderEngine) -> SimpleNamespace:
    def objects(*, zones=(), owner=None, controller=None):
        rows = []
        for card in engine.state.cards.values():
            if zones and card.zone not in zones:
                continue
            if owner is not None and card.owner != owner:
                continue
            if controller is not None and card.controller != controller:
                continue
            rec = engine.card_db.lookup(card.printed_name)
            rows.append(
                SimpleNamespace(
                    ref=card.ref,
                    object_id=card.object_id,
                    owner=card.owner,
                    controller=card.controller,
                    zone=card.zone,
                    is_token=getattr(card, "is_token", False),
                    object_kind=getattr(card, "object_kind", "card"),
                    type_line=rec.type_line if rec is not None else "",
                )
            )
        return tuple(rows)

    return SimpleNamespace(objects=objects)


class P2Sb95WireSpecTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_loads_and_matches_real_oracle_records(self) -> None:
        spec_path = Path("quorune/compiler/p2_wire_specs/p2_b3_35.json")
        self.assertTrue(spec_path.is_file())
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in data["handlers"]}
        self.assertEqual(
            handler_ids,
            {"p2-b3-35-neyam-shai-murad", "p2-b3-35-out-of-the-tombs"},
        )

        # Real DB oracle_ids match constants.
        neyam = self.db.lookup(NEYAM_SHAI_MURAD_NAME)
        tombs = self.db.lookup(OUT_OF_THE_TOMBS_NAME)
        self.assertIsNotNone(neyam)
        self.assertIsNotNone(tombs)
        self.assertEqual(neyam.oracle_id, NEYAM_SHAI_MURAD_ORACLE_ID)
        self.assertEqual(tombs.oracle_id, OUT_OF_THE_TOMBS_ORACLE_ID)

        # Global face registry discovers both handlers cleanly without collisions.
        discovered = {name for h in discover_p2_face_handlers() for name in h.face_names}
        self.assertIn(NEYAM_SHAI_MURAD_NAME, discovered)
        self.assertIn(OUT_OF_THE_TOMBS_NAME, discovered)

        # Compiled IR picks up our ops.
        neyam_ir = compile_oracle_card(neyam)
        self.assertTrue(neyam_ir.faces)
        tombs_ir = compile_oracle_card(tombs)
        self.assertTrue(tombs_ir.faces)

    def test_hooks_registered(self) -> None:
        for intent_cls in P2_B3_35_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)
        registry = default_semantic_choice_registry()
        for handler in P2_B3_35_CHOICE_HANDLERS:
            self.assertIs(registry.handler_for_operation(handler.operation).__class__, handler.__class__)
        self.assertEqual(
            P2_B3_35_OPS,
            {NEYAM_SHAI_MURAD_OP, OUT_OF_THE_TOMBS_UPKEEP_OP, OUT_OF_THE_TOMBS_DRAW_OP},
        )


class NeyamShaiMuradRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_trade_happy_path_and_bind(self) -> None:
        engine = _make_engine(self.db, seed=9501)
        opp_perm = _find_or_place_card(engine, "Sol Ring", "p2", "graveyard", suffix="opp")
        own_perm = _find_or_place_card(engine, "Grizzly Bears", "p1", "graveyard", suffix="own")

        item = StackItem(
            stack_id="stk-neyam-1",
            ref="stk-neyam-1",
            kind="trigger",
            label="Neyam Shai Murad",
            controller="p1",
            targets=(opp_perm.ref,),
        )
        raw_effect = {
            "op": NEYAM_SHAI_MURAD_OP,
            "p2_b3_35_version": 1,
            "damaged_player": "p2",
            "chosen_card_ref": own_perm.ref,
        }
        bound = bind_p2_b3_35_effect(engine, item, raw_effect)
        self.assertIsInstance(bound, NeyamShaiMuradTradeIntent)
        res = execute_creation_intent(engine, bound)
        self.assertFalse(res["declined"])
        self.assertEqual(res["returned_to_opponent_hand"], opp_perm.ref)
        self.assertEqual(res["put_onto_battlefield"], own_perm.ref)
        self.assertEqual(opp_perm.zone, "hand")
        self.assertEqual(own_perm.zone, "battlefield")
        self.assertEqual(own_perm.controller, "p1")

    def test_declined_may_return_does_nothing(self) -> None:
        engine = _make_engine(self.db, seed=9502)
        opp_perm = _find_or_place_card(engine, "Sol Ring", "p2", "graveyard", suffix="opp")
        own_perm = _find_or_place_card(engine, "Grizzly Bears", "p1", "graveyard", suffix="own")

        intent = NeyamShaiMuradTradeIntent(
            actor="p1",
            damaged_player="p2",
            target_card_ref=opp_perm.ref,
            expected_target_logical_id=opp_perm.logical_object_id,
            may_return=False,
            chosen_card_ref=own_perm.ref,
        )
        res = execute_p2_b3_35_intent(engine, intent)
        self.assertTrue(res["declined"])
        self.assertEqual(opp_perm.zone, "graveyard")
        self.assertEqual(own_perm.zone, "graveyard")

    def test_illegal_target_fizzles_without_reanimating(self) -> None:
        engine = _make_engine(self.db, seed=9503)
        opp_instant = _find_or_place_card(engine, "Lightning Bolt", "p2", "graveyard", suffix="bolt")
        own_perm = _find_or_place_card(engine, "Grizzly Bears", "p1", "graveyard", suffix="own")

        intent = NeyamShaiMuradTradeIntent(
            actor="p1",
            damaged_player="p2",
            target_card_ref=opp_instant.ref,
            may_return=True,
            chosen_card_ref=own_perm.ref,
        )
        res = execute_p2_b3_35_intent(engine, intent)
        self.assertEqual(res.get("skipped"), "target_illegal")
        self.assertEqual(opp_instant.zone, "graveyard")
        self.assertEqual(own_perm.zone, "graveyard")

    def test_choice_handler_two_phase_and_ruling_checks(self) -> None:
        engine = _make_engine(self.db, seed=9504)
        opp_perm = _find_or_place_card(engine, "Sol Ring", "p2", "graveyard", suffix="opp")
        own_a = _find_or_place_card(engine, "Grizzly Bears", "p1", "graveyard", suffix="a")
        own_b = _find_or_place_card(engine, "Out of the Tombs", "p1", "graveyard", suffix="b")

        handler = NeyamShaiMuradChoiceHandler()
        ctx = SimpleNamespace(actor="p1", query=_fake_query(engine))
        effect = {
            "op": NEYAM_SHAI_MURAD_OP,
            "p2_b3_35_version": 1,
            "actor": "p1",
            "damaged_player": "p2",
            "target_card_ref": opp_perm.ref,
            "_phase": "may_return",
        }
        prep1 = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.public_context["responder"], "p1")

        # Declining completes immediately with may_return=False.
        comp_no = handler.complete(SimpleNamespace(effect=prep1.continuation_effect), {"choice": "no"}, ctx.query)
        self.assertEqual(len(comp_no.intents), 1)
        self.assertFalse(comp_no.intents[0].may_return)

        # Accepting transitions to opponent_choose phase with responder=p2.
        comp_yes = handler.complete(SimpleNamespace(effect=prep1.continuation_effect), {"choice": "yes"}, ctx.query)
        self.assertEqual(len(comp_yes.prepend_effects), 1)
        phase2_effect = comp_yes.prepend_effects[0]
        self.assertEqual(phase2_effect["player"], "p2")
        self.assertEqual(phase2_effect["_phase"], "opponent_choose")

        prep2 = handler.prepare(phase2_effect, SimpleNamespace(actor="p2", query=_fake_query(engine)))
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.public_context["responder"], "p2")

        comp2 = handler.complete(
            SimpleNamespace(effect=prep2.continuation_effect),
            {"card": [own_b.ref]},
            ctx.query,
        )
        self.assertEqual(len(comp2.intents), 1)
        res = execute_creation_intent(engine, comp2.intents[0])
        self.assertEqual(res["returned_to_opponent_hand"], opp_perm.ref)
        self.assertEqual(res["put_onto_battlefield"], own_b.ref)
        self.assertEqual(own_a.zone, "graveyard")
        self.assertEqual(own_b.zone, "battlefield")


class OutOfTheTombsRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_upkeep_adds_two_eon_counters_and_mills_equal(self) -> None:
        engine = _make_engine(self.db, seed=9510)
        tombs = _find_or_place_card(engine, "Out of the Tombs", "p1", "battlefield", suffix="bf")
        p1_lib = engine.state.players["p1"].zones["library"]
        start_lib = len(p1_lib)

        # First upkeep: +2 eon counters -> mill 2.
        res1 = resolve_out_of_the_tombs_upkeep(engine, "p1", tombs)
        self.assertEqual(res1["counters_added"], 2)
        self.assertEqual(res1["eon_counters_total"], 2)
        self.assertEqual(res1["milled_count"], 2)
        self.assertEqual(tombs.counters[OUT_OF_THE_TOMBS_COUNTER_KIND], 2)
        self.assertEqual(len(p1_lib), start_lib - 2)

        # Second upkeep: +2 eon counters (total 4) -> mill 4.
        intent2 = OutOfTheTombsUpkeepIntent(actor="p1", source_object_id=tombs.object_id)
        res2 = execute_creation_intent(engine, intent2)
        self.assertEqual(res2["counters_added"], 2)
        self.assertEqual(res2["eon_counters_total"], 4)
        self.assertEqual(res2["milled_count"], 4)
        self.assertEqual(len(p1_lib), start_lib - 6)

    def test_upkeep_source_removed_uses_last_known_counters(self) -> None:
        engine = _make_engine(self.db, seed=9511)
        tombs = _find_or_place_card(engine, "Out of the Tombs", "p1", "graveyard", suffix="gy")
        p1_lib = engine.state.players["p1"].zones["library"]
        start_lib = len(p1_lib)

        res = resolve_out_of_the_tombs_upkeep(engine, "p1", tombs, last_known_eon_counters=3)
        self.assertEqual(res["counters_added"], 0)
        self.assertEqual(res["eon_counters_total"], 3)
        self.assertEqual(res["milled_count"], 3)
        self.assertEqual(len(p1_lib), start_lib - 3)

    def test_draw_replacement_reanimates_or_loses(self) -> None:
        engine = _make_engine(self.db, seed=9512)
        # Non-empty library: skipped.
        res_skip = execute_p2_b3_35_intent(engine, OutOfTheTombsDrawReplacementIntent(actor="p1"))
        self.assertFalse(res_skip["replaced"])
        self.assertEqual(res_skip["skipped"], "library_not_empty")

        # Empty library + creature in graveyard: reanimates.
        engine.state.players["p1"].zones["library"].clear()
        bear = _find_or_place_card(engine, "Grizzly Bears", "p1", "graveyard", suffix="gy1")
        res_reanim = execute_p2_b3_35_intent(engine, OutOfTheTombsDrawReplacementIntent(actor="p1"))
        self.assertTrue(res_reanim["replaced"])
        self.assertFalse(res_reanim["player_lost"])
        self.assertEqual(res_reanim["returned_ref"], bear.ref)
        self.assertEqual(bear.zone, "battlefield")
        self.assertTrue(engine.state.players["p1"].in_game)

        # Empty library + NO creature in graveyard: loses the game.
        engine.state.players["p1"].zones["graveyard"].clear()
        res_lose = execute_p2_b3_35_intent(engine, OutOfTheTombsDrawReplacementIntent(actor="p1"))
        self.assertTrue(res_lose["replaced"])
        self.assertTrue(res_lose["player_lost"])
        self.assertFalse(engine.state.players["p1"].in_game)

    def test_multi_draw_processes_each_draw_independently(self) -> None:
        engine = _make_engine(self.db, seed=9513)
        p1_lib = engine.state.players["p1"].zones["library"]
        # Leave exactly 1 card in library.
        while len(p1_lib) > 1:
            p1_lib.pop()
        bear = _find_or_place_card(engine, "Grizzly Bears", "p1", "graveyard", suffix="gy1")
        engine.state.players["p1"].zones["graveyard"] = [bear.object_id]

        # Draw 3: draw 1st normally -> reanimate bear on 2nd -> lose on 3rd.
        res = resolve_out_of_the_tombs_multi_draw(engine, "p1", 3)
        self.assertEqual(len(res["outcomes"]), 3)
        self.assertFalse(res["outcomes"][0]["replaced"])
        self.assertEqual(res["outcomes"][1]["returned_ref"], bear.ref)
        self.assertTrue(res["outcomes"][2]["player_lost"])
        self.assertTrue(res["player_lost"])
        self.assertFalse(engine.state.players["p1"].in_game)

    def test_draw_choice_handler_prompts_when_two_creatures(self) -> None:
        engine = _make_engine(self.db, seed=9514)
        for oid in engine.state.players["p1"].zones["library"]:
            engine.state.cards[oid].zone = "exile"
        engine.state.players["p1"].zones["library"].clear()
        c1 = _find_or_place_card(engine, "Grizzly Bears", "p1", "graveyard", suffix="c1")
        c2 = _find_or_place_card(engine, "Grizzly Bears", "p1", "graveyard", suffix="c2")
        engine.state.players["p1"].zones["graveyard"] = [c1.object_id, c2.object_id]

        handler = OutOfTheTombsDrawChoiceHandler()
        ctx = SimpleNamespace(actor="p1", query=_fake_query(engine))
        prep = handler.prepare(
            {"op": OUT_OF_THE_TOMBS_DRAW_OP, "p2_b3_35_version": 1, "actor": "p1"},
            ctx,
        )
        self.assertIsNotNone(prep.request)
        comp = handler.complete(
            SimpleNamespace(effect=prep.continuation_effect),
            {"creature": [c2.ref]},
            ctx.query,
        )
        self.assertEqual(len(comp.intents), 1)
        res = execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(res["returned_ref"], c2.ref)
        self.assertEqual(c2.zone, "battlefield")
        self.assertEqual(c1.zone, "graveyard")

    def test_bind_custom_effect_dispatch(self) -> None:
        engine = _make_engine(self.db, seed=9515)
        tombs = _find_or_place_card(engine, "Out of the Tombs", "p1", "battlefield", suffix="bf")
        item = StackItem(
            stack_id="stk-tombs-1",
            ref="stk-tombs-1",
            kind="trigger",
            label="Out of the Tombs",
            controller="p1",
            source_object_id=tombs.object_id,
        )
        bound = _bind_original_occurrence_result(
            engine,
            item,
            {"op": OUT_OF_THE_TOMBS_UPKEEP_OP, "p2_b3_35_version": 1},
        )
        self.assertIsNotNone(bound)
        _, intent = bound
        self.assertIsInstance(intent, OutOfTheTombsUpkeepIntent)
        self.assertEqual(intent.source_object_id, tombs.object_id)


if __name__ == "__main__":
    unittest.main()
