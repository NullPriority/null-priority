"""Stage B E2E tests for P2 spoke ``p2-sb-67`` (``p2-b3-07``).

Cards verified against real ``CommanderEngine`` and SQLite catalog:
1. ``Gylwain, Casting Director`` (``e7dfe47f-41fc-4071-9ad3-96cd8d9be52e``)
2. ``Retether`` (``b693c24f-07d9-40fa-aa4a-8f7ba61f3452``)
"""

from __future__ import annotations

import os
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.control_history import CONTROL_HISTORY_VERSION
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem, TurnEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor, StateProjector
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.tokens_counters_04_choices import (
    GylwainRoleChoiceHandler,
    RetetherAuraAttachChoiceHandler,
)
from quorune.semantic_runtime.tokens_counters_gylwain_retether_runtime import (
    GYLWAIN_ETB_HANDLER_ID,
    GYLWAIN_ETB_OP,
    GYLWAIN_NAME,
    GYLWAIN_ORACLE_ID,
    GYLWAIN_ROLE_OPTIONS,
    GYLWAIN_TEMPLATE_ID,
    RETETHER_HANDLER_ID,
    RETETHER_NAME,
    RETETHER_OP,
    RETETHER_ORACLE_ID,
    RETETHER_TEMPLATE_ID,
    GylwainEtbRoleIntent,
    RetetherReturnAurasIntent,
    bind_p2_b3_07_effect,
    execute_p2_b3_07_intent,
    is_aura_type_line,
    is_creature_type_line,
    queue_gylwain_etb_triggers,
    retether_aura_candidates,
    retether_can_enchant_creature,
    role_token_characteristics,
)

CARD_DB_PATH = os.environ.get(
    "MTG_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


def _make_engine(seats: tuple[str, ...] = ("A", "B")) -> CommanderEngine:
    db = CardDatabase(CARD_DB_PATH)
    config = GameConfig(seed=67)
    players = {seat: PlayerState(seat=seat, name=f"Player {seat}") for seat in seats}
    state = GameState(
        game_id="p2-sb-67-test",
        config=config,
        players=players,
        cards={},
        deck_names={seat: f"Deck {seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        turn_order=list(seats),
        current_turn=TurnEntry(turn_id="turn-1", player=seats[0], extra=False),
        last_normal_turn_player=seats[0],
        control_history_version=CONTROL_HISTORY_VERSION,
        active_player=seats[0],
        priority_player=seats[0],
        turn_sequence=1,
        phase="main1",
        step="main1",
        started=True,
    )
    return CommanderEngine(db, state)


def _add_card(
    engine: CommanderEngine,
    *,
    object_id: str,
    printed_name: str,
    owner: str,
    controller: str | None = None,
    zone: str,
    type_line: str,
    oracle_text: str = "",
    oracle_id: str | None = None,
    is_token: bool = False,
    tapped: bool = False,
) -> CardInstance:
    ctrl = controller or owner
    visible = zone in {"battlefield", "graveyard", "exile"}
    seats = list(engine.state.turn_order)
    card = CardInstance(
        object_id=object_id,
        ref=object_id,
        oracle_id=oracle_id or f"test-{object_id}",
        printed_name=printed_name,
        owner=owner,
        controller=ctrl,
        zone=zone,
        is_token=is_token,
        tapped=tapped,
        zone_timestamp=1,
        entered_battlefield_turn_sequence=engine.state.turn_sequence if zone == "battlefield" else 0,
        known_to=seats if visible else [owner],
        revealed_to=seats if visible else [],
        annotations={
            "type_line": type_line,
            "oracle_text": oracle_text,
        },
    )
    engine.state.cards[object_id] = card
    engine.state.players[owner if zone != "battlefield" else ctrl].zones[zone].append(object_id)
    return card


def _push_resolving_item(
    engine: CommanderEngine,
    *,
    stack_id: str,
    controller: str,
    kind: str,
    label: str,
    source_object_id: str | None,
    semantic_key: str,
    extra_context: dict | None = None,
) -> StackItem:
    ctx = {"currently_resolving": True, "source_logical_object_id": source_object_id or ""}
    if extra_context:
        ctx.update(extra_context)
    item = StackItem(
        stack_id=stack_id,
        ref=stack_id,
        controller=controller,
        kind=kind,
        label=label,
        source_object_id=source_object_id,
        card_object_id=None if kind == "triggered_ability" else source_object_id,
        semantic_key=semantic_key,
        context=ctx,
    )
    engine.state.stack.append(item)
    return item


class _MockQuery:
    def __init__(self, engine: CommanderEngine) -> None:
        self.state = engine.state
        self.card_db = engine.card_db
        self.active_seats = tuple(engine.state.turn_order)

    def object(self, ref: str, *, zones: tuple[str, ...] = ()) -> CardInstance | None:
        card = self.state.cards.get(ref)
        if card is None:
            return None
        if zones and card.zone not in zones:
            return None
        ann = getattr(card, "annotations", None) or {}
        tl = str(ann.get("type_line") or "")
        return SimpleNamespace(
            object_id=card.object_id,
            ref=card.ref,
            controller=card.controller,
            zone=card.zone,
            type_line=tl,
            phased_out=bool(getattr(card, "phased_out", False)),
        )


class P2Sb67Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(CARD_DB_PATH)

    def test_wire_spec_and_choice_registry(self) -> None:
        sources = {h.source for h in discover_p2_face_handlers()}
        self.assertTrue(any("p2-b3-07-gylwain-casting-director" in s for s in sources))
        self.assertTrue(any("p2-b3-07-retether" in s for s in sources))

        choices = default_semantic_choice_registry()
        self.assertEqual(choices.handler_for_operation(GYLWAIN_ETB_OP).handler_id, GYLWAIN_ETB_HANDLER_ID)
        self.assertEqual(choices.handler_for_operation(RETETHER_OP).handler_id, RETETHER_HANDLER_ID)
        self.assertEqual(choices.describe(GYLWAIN_ETB_OP)["operation"], GYLWAIN_ETB_OP)
        self.assertEqual(choices.describe(RETETHER_OP)["operation"], RETETHER_OP)

        gylwain_rec = self.db.by_oracle_id(GYLWAIN_ORACLE_ID)
        self.assertIsNotNone(gylwain_rec)
        gylwain_ir = compile_oracle_card(gylwain_rec)
        self.assertEqual(len(gylwain_ir.faces[0].nodes), 4)
        self.assertEqual(gylwain_ir.faces[0].nodes[0].template_id, GYLWAIN_TEMPLATE_ID)
        self.assertTrue(gylwain_ir.faces[0].nodes[0].lowerable)

        retether_rec = self.db.by_oracle_id(RETETHER_ORACLE_ID)
        self.assertIsNotNone(retether_rec)
        retether_ir = compile_oracle_card(retether_rec)
        self.assertEqual(len(retether_ir.faces[0].nodes), 1)
        self.assertEqual(retether_ir.faces[0].nodes[0].template_id, RETETHER_TEMPLATE_ID)
        self.assertTrue(retether_ir.faces[0].nodes[0].lowerable)

    def test_gylwain_etb_trigger_self_and_nontoken_creature(self) -> None:
        engine = _make_engine()
        gylwain = _add_card(
            engine,
            object_id="g1",
            printed_name=GYLWAIN_NAME,
            owner="A",
            zone="battlefield",
            type_line="Legendary Creature — Human Bard",
            oracle_id=GYLWAIN_ORACLE_ID,
        )
        # Triggers for Gylwain itself entering
        self_ids = queue_gylwain_etb_triggers(
            engine,
            entering_ref=gylwain.object_id,
            entering_controller="A",
            entering_is_token=False,
            entering_type_line="Legendary Creature — Human Bard",
        )
        self.assertEqual(len(self_ids), 1)
        self.assertEqual(len(engine.state.pending_trigger_batches), 1)

        # Does NOT trigger for a token creature entering
        tok_ids = queue_gylwain_etb_triggers(
            engine,
            entering_ref="tok_c",
            entering_controller="A",
            entering_is_token=True,
            entering_type_line="Token Creature — Elf",
        )
        self.assertEqual(tok_ids, [])

        # Does NOT trigger for an opponent's creature entering
        opp_ids = queue_gylwain_etb_triggers(
            engine,
            entering_ref="opp_c",
            entering_controller="B",
            entering_is_token=False,
            entering_type_line="Creature — Bear",
        )
        self.assertEqual(opp_ids, [])

        # Triggers for another nontoken creature controlled by A
        bear = _add_card(
            engine,
            object_id="c1",
            printed_name="Grizzly Bears",
            owner="A",
            zone="battlefield",
            type_line="Creature — Bear",
        )
        bear_ids = queue_gylwain_etb_triggers(
            engine,
            entering_ref=bear.object_id,
            entering_controller="A",
            entering_is_token=False,
            entering_type_line="Creature — Bear",
        )
        self.assertEqual(len(bear_ids), 1)

    def test_gylwain_choice_and_role_token_creation_and_cr704_5z_timestamps(self) -> None:
        engine = _make_engine()
        gylwain = _add_card(
            engine,
            object_id="g1",
            printed_name=GYLWAIN_NAME,
            owner="A",
            zone="battlefield",
            type_line="Legendary Creature — Human Bard",
            oracle_id=GYLWAIN_ORACLE_ID,
        )
        bear = _add_card(
            engine,
            object_id="c1",
            printed_name="Grizzly Bears",
            owner="A",
            zone="battlefield",
            type_line="Creature — Bear",
        )
        item = _push_resolving_item(
            engine,
            stack_id="S1",
            controller="A",
            kind="triggered_ability",
            label=GYLWAIN_NAME,
            source_object_id=gylwain.object_id,
            semantic_key=GYLWAIN_TEMPLATE_ID,
            extra_context={"entering_ref": bear.object_id, "entering_logical_object_id": bear.object_id},
        )
        bound = bind_p2_b3_07_effect(engine, item, {"op": GYLWAIN_ETB_OP, "p2_b3_07_version": 1})
        self.assertIsNotNone(bound)
        handler = GylwainRoleChoiceHandler()
        query = _MockQuery(engine)

        # Wrong actor rejected
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(bound, SimpleNamespace(actor="B", stack_controller="A", query=query))

        prep = handler.prepare(bound, SimpleNamespace(actor="A", stack_controller="A", query=query))
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, GYLWAIN_ROLE_OPTIONS)

        # Invalid role rejected
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"role": "Wicked"}, query)

        comp = handler.complete(prep.continuation_effect, {"role": "Royal"}, query)
        seat, res = execute_p2_b3_07_intent(engine, comp.intents[0])
        self.assertEqual(seat, "A")
        self.assertEqual(res["attached_to"], "c1")
        self.assertEqual(res["role_name"], "Royal")
        t1_id = res["created_token"]
        t1 = engine.state.cards[t1_id]
        self.assertTrue(t1.is_token)
        self.assertEqual(t1.printed_name, "Royal Role")
        self.assertEqual(t1.attached_to, "c1")
        self.assertEqual(t1.annotations["token_characteristics"], role_token_characteristics("Royal"))

        # Second Role token on the same creature gets a strictly newer timestamp (CR 704.5z)
        item2 = _push_resolving_item(
            engine,
            stack_id="S2",
            controller="A",
            kind="triggered_ability",
            label=GYLWAIN_NAME,
            source_object_id=gylwain.object_id,
            semantic_key=GYLWAIN_TEMPLATE_ID,
            extra_context={"entering_ref": bear.object_id, "entering_logical_object_id": bear.object_id},
        )
        bound2 = bind_p2_b3_07_effect(engine, item2, {"op": GYLWAIN_ETB_OP, "p2_b3_07_version": 1})
        comp2 = handler.complete(bound2, {"role": "Monster"}, query)
        _, res2 = execute_p2_b3_07_intent(engine, comp2.intents[0])
        t2 = engine.state.cards[res2["created_token"]]
        self.assertEqual(t2.printed_name, "Monster Role")
        self.assertGreater(t2.zone_timestamp, t1.zone_timestamp)

    def test_gylwain_target_left_before_resolution_creates_no_token(self) -> None:
        engine = _make_engine()
        gylwain = _add_card(
            engine,
            object_id="g1",
            printed_name=GYLWAIN_NAME,
            owner="A",
            zone="battlefield",
            type_line="Legendary Creature — Human Bard",
            oracle_id=GYLWAIN_ORACLE_ID,
        )
        item = _push_resolving_item(
            engine,
            stack_id="S1",
            controller="A",
            kind="triggered_ability",
            label=GYLWAIN_NAME,
            source_object_id=gylwain.object_id,
            semantic_key=GYLWAIN_TEMPLATE_ID,
            extra_context={"entering_ref": "gone_creature", "entering_logical_object_id": "gone_creature"},
        )
        bound = bind_p2_b3_07_effect(engine, item, {"op": GYLWAIN_ETB_OP, "p2_b3_07_version": 1})
        handler = GylwainRoleChoiceHandler()
        query = _MockQuery(engine)
        prep = handler.prepare(bound, SimpleNamespace(actor="A", stack_controller="A", query=query))
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        _, res = execute_p2_b3_07_intent(engine, prep.preparation_intents[0])
        self.assertIsNone(res["created_token"])

    def test_retether_returns_legal_auras_and_leaves_noncreature_auras_in_gy(self) -> None:
        engine = _make_engine()
        _add_card(engine, object_id="c1", printed_name="Savannah Lions", owner="A", zone="battlefield", type_line="Creature — Cat")
        _add_card(engine, object_id="c2", printed_name="Grizzly Bears", owner="A", zone="battlefield", type_line="Creature — Bear")
        _add_card(engine, object_id="l1", printed_name="Plains", owner="A", zone="battlefield", type_line="Basic Land — Plains")

        # Legal creature Auras
        a_rancor = _add_card(
            engine,
            object_id="a1",
            printed_name="Rancor",
            owner="A",
            zone="graveyard",
            type_line="Enchantment — Aura",
            oracle_text="Enchant creature\nEnchanted creature gets +2/+0 and has trample.",
        )
        a_own = _add_card(
            engine,
            object_id="a2",
            printed_name="Holy Strength",
            owner="A",
            zone="graveyard",
            type_line="Enchantment — Aura",
            oracle_text="Enchant creature\nEnchanted creature gets +1/+2.",
        )
        # Cannot enchant a plain creature — must stay in graveyard!
        a_land = _add_card(
            engine,
            object_id="a3",
            printed_name="Utopia Sprawl",
            owner="A",
            zone="graveyard",
            type_line="Enchantment — Aura",
            oracle_text="Enchant Forest",
        )
        a_opp_only = _add_card(
            engine,
            object_id="a4",
            printed_name="Pacifism Copy",
            owner="A",
            zone="graveyard",
            type_line="Enchantment — Aura",
            oracle_text="Enchant creature an opponent controls",
        )
        # Non-Aura enchantment — must stay in graveyard!
        _add_card(
            engine,
            object_id="e1",
            printed_name="Glorious Anthem",
            owner="A",
            zone="graveyard",
            type_line="Enchantment",
            oracle_text="Creatures you control get +1/+1.",
        )

        # Verify pure helpers
        self.assertTrue(is_aura_type_line("Enchantment — Aura"))
        self.assertFalse(is_aura_type_line("Enchantment"))
        self.assertTrue(is_creature_type_line("Artifact Creature — Construct"))
        self.assertTrue(
            retether_can_enchant_creature(
                "Enchant creature",
                aura_controller="A",
                creature_controller="B",
                creature_type_line="Creature — Goblin",
            )
        )
        self.assertFalse(
            retether_can_enchant_creature(
                "Enchant land",
                aura_controller="A",
                creature_controller="A",
                creature_type_line="Creature — Cat",
            )
        )

        candidates = retether_aura_candidates(engine.state, engine.card_db, "A")
        self.assertEqual([a for a, _ in candidates], [a_rancor.object_id, a_own.object_id])

        item = _push_resolving_item(
            engine,
            stack_id="S10",
            controller="A",
            kind="spell",
            label=RETETHER_NAME,
            source_object_id="retether_spell",
            semantic_key=RETETHER_TEMPLATE_ID,
        )
        bound = bind_p2_b3_07_effect(engine, item, {"op": RETETHER_OP, "p2_b3_07_version": 1})
        handler = RetetherAuraAttachChoiceHandler()
        query = _MockQuery(engine)
        prep = handler.prepare(bound, SimpleNamespace(actor="A", stack_controller="A", query=query))
        self.assertIsNotNone(prep.request)

        # Reject missing aura assignment
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"assignments": {"a1": "c1"}}, query)

        # Reject illegal target (land l1 is not a creature)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"assignments": {"a1": "l1", "a2": "c2"}}, query)

        comp = handler.complete(prep.continuation_effect, {"assignments": {"a1": "c1", "a2": "c2"}}, query)
        seat, res = execute_p2_b3_07_intent(engine, comp.intents[0])
        self.assertEqual(seat, "A")
        self.assertEqual(len(res["returned_auras"]), 2)
        self.assertEqual(a_rancor.zone, "battlefield")
        self.assertEqual(a_rancor.attached_to, "c1")
        self.assertEqual(a_own.zone, "battlefield")
        self.assertEqual(a_own.attached_to, "c2")
        self.assertEqual(a_land.zone, "graveyard")
        self.assertEqual(a_opp_only.zone, "graveyard")
        self.assertIn("e1", engine.state.players["A"].zones["graveyard"])

        # Projection does not leak opponent's hand
        _add_card(engine, object_id="opp_h", printed_name="Secret Card", owner="B", zone="hand", type_line="Sorcery")
        pkt = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        opp_view = pkt["state"]["players"]["B"]
        self.assertNotIn("zones", opp_view)
        self.assertEqual(opp_view["hand_n"], 1)
        self.assertIn("gy", pkt["state"]["players"]["A"])

    def test_retether_no_creatures_or_unique_creature_autocontinues(self) -> None:
        engine = _make_engine()
        _add_card(
            engine,
            object_id="a1",
            printed_name="Rancor",
            owner="A",
            zone="graveyard",
            type_line="Enchantment — Aura",
            oracle_text="Enchant creature",
        )
        item = _push_resolving_item(
            engine,
            stack_id="S20",
            controller="A",
            kind="spell",
            label=RETETHER_NAME,
            source_object_id="retether_spell",
            semantic_key=RETETHER_TEMPLATE_ID,
        )
        bound = bind_p2_b3_07_effect(engine, item, {"op": RETETHER_OP, "p2_b3_07_version": 1})
        handler = RetetherAuraAttachChoiceHandler()
        query = _MockQuery(engine)

        # No creatures -> AutoContinue, Aura stays in graveyard
        prep0 = handler.prepare(bound, SimpleNamespace(actor="A", stack_controller="A", query=query))
        self.assertIsNone(prep0.request)
        self.assertIsNotNone(prep0.auto_continue)
        execute_p2_b3_07_intent(engine, prep0.preparation_intents[0])
        self.assertEqual(engine.state.cards["a1"].zone, "graveyard")

        # Exactly one creature -> AutoContinue attaches automatically
        _add_card(engine, object_id="only_c", printed_name="Bear", owner="A", zone="battlefield", type_line="Creature — Bear")
        prep1 = handler.prepare(bound, SimpleNamespace(actor="A", stack_controller="A", query=query))
        self.assertIsNone(prep1.request)
        self.assertIsNotNone(prep1.auto_continue)
        execute_p2_b3_07_intent(engine, prep1.preparation_intents[0])
        self.assertEqual(engine.state.cards["a1"].zone, "battlefield")
        self.assertEqual(engine.state.cards["a1"].attached_to, "only_c")


if __name__ == "__main__":
    unittest.main()
