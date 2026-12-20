"""Unit tests for P2 Stage B batch ``p2-sb-156`` (``p2-b4-36``):
- Moonlight Bargain (``444dea65-9be7-4b64-afd1-eebe44b285be``)
- Myth Unbound (``83e047ac-aaa9-4bd8-9ea0-49761d39139c``)
"""

from __future__ import annotations

import json
import pathlib
import unittest

from quorune.carddb import CardDatabase
from quorune.commander_cast_counts import record_commander_cast
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine, GameConfig
from quorune.model import CardInstance, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.p2_b4_36_choices import (
    MoonlightBargainChoiceHandler,
    MythUnboundDrawChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_b4_36_runtime import (
    MOONLIGHT_BARGAIN_EVENT,
    MOONLIGHT_BARGAIN_NAME,
    MOONLIGHT_BARGAIN_OP,
    MOONLIGHT_BARGAIN_ORACLE_ID,
    MYTH_UNBOUND_DRAW_EVENT,
    MYTH_UNBOUND_DRAW_OP,
    MYTH_UNBOUND_NAME,
    MYTH_UNBOUND_ORACLE_ID,
    P2_B4_36_INTENT_TYPES,
    P2_B4_36_OPS,
    MoonlightBargainIntent,
    MythUnboundDrawIntent,
    bind_p2_b4_36_effect,
    effective_commander_tax_after_myth_unbound,
    myth_unbound_command_zone_triggers,
    myth_unbound_commander_cost_reduction,
    top_library_refs,
)
from tests.common import resolve_pinned_card_db


class _DummyContext:
    def __init__(self, query):
        self.query = query


def _make_engine(seed: int = 156):
    db = CardDatabase(resolve_pinned_card_db())
    deck_a = DeckDefinition(
        name="p2-sb-156-a",
        entries=[
            DeckEntry("Meren of Clan Nel Toth", 1, "commander"),
            DeckEntry("Moonlight Bargain", 1, "mainboard"),
            DeckEntry("Myth Unbound", 1, "mainboard"),
            DeckEntry("Swamp", 10, "mainboard"),
            DeckEntry("Forest", 10, "mainboard"),
        ],
        commanders=("Meren of Clan Nel Toth",),
    )
    deck_b = DeckDefinition(
        name="p2-sb-156-b",
        entries=[
            DeckEntry("Meren of Clan Nel Toth", 1, "commander"),
            DeckEntry("Forest", 10, "mainboard"),
        ],
        commanders=("Meren of Clan Nel Toth",),
    )
    return CommanderEngine.create(
        db,
        {"P1": deck_a, "P2": deck_b},
        first_player="P1",
        config=GameConfig(seed=seed),
    )


def _find_commander(engine, seat: str) -> CardInstance:
    return next(
        c
        for c in engine.state.cards.values()
        if c.owner == seat and getattr(c, "is_commander", False)
    )


def _place_myth_unbound(engine, *, object_id: str, ref: str, controller: str, zone: str = "battlefield") -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=MYTH_UNBOUND_ORACLE_ID,
        printed_name=MYTH_UNBOUND_NAME,
        marked_damage=0,
        annotations={"type_line": "Enchantment"},
        zone=zone,
        owner=controller,
        controller=controller,
    )
    engine.state.cards[object_id] = card
    zone_list = engine.state.players[controller].zones.setdefault(zone, [])
    if object_id not in zone_list:
        zone_list.append(object_id)
    return card


def _place_moonlight_bargain(engine, *, object_id: str, ref: str, controller: str, zone: str = "stack") -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=MOONLIGHT_BARGAIN_ORACLE_ID,
        printed_name=MOONLIGHT_BARGAIN_NAME,
        marked_damage=0,
        annotations={"type_line": "Instant"},
        zone=zone,
        owner=controller,
        controller=controller,
    )
    engine.state.cards[object_id] = card
    return card


class TestP2Sb156(unittest.TestCase):
    def test_wire_spec_and_registration_p2_sb_156(self) -> None:
        spec_path = (
            pathlib.Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_36.json"
        )
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(by_name), {MOONLIGHT_BARGAIN_NAME, MYTH_UNBOUND_NAME})
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertTrue(node["lowerable"])
                self.assertTrue(node["capability_deps"])

        registry = default_semantic_choice_registry()
        for op in P2_B4_36_OPS:
            self.assertIsNotNone(registry.handler_for_operation(op), f"Missing choice handler for {op}")
        for intent_type in P2_B4_36_INTENT_TYPES:
            self.assertIn(intent_type, CREATION_INTENT_TYPES)

    def test_moonlight_bargain_five_cards_pay_two_gy_three_p2_sb_156(self) -> None:
        engine = _make_engine()
        src = _place_moonlight_bargain(
            engine,
            object_id="mb-src-1",
            ref="mb-src-ref-1",
            controller="P1",
        )
        item = StackItem(
            stack_id="stack-mb-1",
            kind="spell",
            controller="P1",
            source_object_id=src.object_id,
            card_object_id=src.object_id,
            description=MOONLIGHT_BARGAIN_NAME,
            context={"effects": [{"op": MOONLIGHT_BARGAIN_OP, "p2_b4_36_version": 1, "player": "$controller"}]},
        )
        bound = bind_p2_b4_36_effect(engine, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        looked = top_library_refs(engine, "P1", 5)
        self.assertEqual(len(looked), 5)
        self.assertEqual(bound["_looked_refs"], looked)

        handler = MoonlightBargainChoiceHandler()
        start_life = engine.state.players["P1"].life
        decisions = ("pay_life", "graveyard", "pay_life", "graveyard", "graveyard")
        cur_effect = bound
        final_intent = None
        for idx, decision in enumerate(decisions):
            prep = handler.prepare(cur_effect, _DummyContext(engine))
            self.assertIsNotNone(prep.request)
            self.assertEqual(prep.request.visibility, "actor_private")
            self.assertEqual(prep.request.public_context["current_card_ref"], looked[idx])
            comp = handler.complete(prep.continuation_effect, {"decision": decision}, engine)
            if idx < 4:
                self.assertEqual(comp.intents, ())
                self.assertEqual(len(comp.prepend_effects), 1)
                cur_effect = comp.prepend_effects[0]
            else:
                self.assertEqual(len(comp.intents), 1)
                final_intent = comp.intents[0]

        self.assertIsInstance(final_intent, MoonlightBargainIntent)
        self.assertEqual(final_intent.pay_refs, (looked[0], looked[2]))
        self.assertEqual(final_intent.graveyard_refs, (looked[1], looked[3], looked[4]))

        actor, details = execute_creation_intent(engine, final_intent)
        self.assertEqual(actor, "P1")
        self.assertEqual(details["life_paid"], 4)
        self.assertEqual(engine.state.players["P1"].life, start_life - 4)
        self.assertEqual(set(details["hand_refs"]), {looked[0], looked[2]})
        self.assertEqual(set(details["graveyard_refs"]), {looked[1], looked[3], looked[4]})
        self.assertTrue(any(e.get("kind") == MOONLIGHT_BARGAIN_EVENT for e in engine.state.events))

    def test_moonlight_bargain_low_life_auto_graveyard_p2_sb_156(self) -> None:
        engine = _make_engine()
        engine.state.players["P1"].life = 3
        looked = top_library_refs(engine, "P1", 5)
        self.assertEqual(len(looked), 5)

        handler = MoonlightBargainChoiceHandler()
        effect = {
            "op": MOONLIGHT_BARGAIN_OP,
            "p2_b4_36_version": 1,
            "player": "P1",
            "_actor": "P1",
            "_source_ref": "mb-low-life",
            "_looked_refs": looked,
            "_index": 0,
            "_pay_refs": (),
            "_graveyard_refs": (),
        }
        prep = handler.prepare(effect, _DummyContext(engine))
        self.assertIsNotNone(prep.request)
        comp = handler.complete(prep.continuation_effect, {"decision": "pay_life"}, engine)
        self.assertEqual(len(comp.intents), 1)
        intent = comp.intents[0]
        self.assertEqual(intent.pay_refs, (looked[0],))
        self.assertEqual(intent.graveyard_refs, looked[1:])

        # Life == 1 cannot pay 2 life at all.
        engine.state.players["P1"].life = 1
        prep_zero = handler.prepare(effect, _DummyContext(engine))
        self.assertIsNone(prep_zero.request)
        self.assertIsNotNone(prep_zero.auto_continue)

        # Direct rejection if attempting to pay with insufficient life.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(effect, {"decision": "pay_life"}, engine)

    def test_moonlight_bargain_empty_library_and_exec_fail_closed_p2_sb_156(self) -> None:
        engine = _make_engine()
        looked = top_library_refs(engine, "P1", 2)
        engine.state.players["P1"].life = 2
        intent = MoonlightBargainIntent(
            actor="P1",
            source_ref="mb-fc",
            pay_refs=looked,
            graveyard_refs=(),
        )
        _actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(details["life_paid"], 2)
        self.assertEqual(engine.state.players["P1"].life, 0)
        self.assertEqual(details["hand_refs"], (looked[0],))
        self.assertEqual(details["graveyard_refs"], (looked[1],))

        # Empty library auto-continues cleanly.
        engine.state.players["P1"].zones["library"] = []
        handler = MoonlightBargainChoiceHandler()
        prep = handler.prepare(
            {"op": MOONLIGHT_BARGAIN_OP, "p2_b4_36_version": 1, "player": "P1", "_actor": "P1"},
            _DummyContext(engine),
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

    def test_myth_unbound_cost_reduction_and_stacking_p2_sb_156(self) -> None:
        engine = _make_engine()
        cmd = _find_commander(engine, "P1")
        _place_myth_unbound(engine, object_id="mu-1", ref="mu-ref-1", controller="P1")

        self.assertEqual(myth_unbound_commander_cost_reduction(engine, cmd), 0)
        self.assertEqual(effective_commander_tax_after_myth_unbound(engine, cmd), 0)

        record_commander_cast(engine.state, "P1", cmd)
        self.assertEqual(myth_unbound_commander_cost_reduction(engine, cmd), 1)
        self.assertEqual(effective_commander_tax_after_myth_unbound(engine, cmd), 1)

        record_commander_cast(engine.state, "P1", cmd)
        self.assertEqual(myth_unbound_commander_cost_reduction(engine, cmd), 2)
        self.assertEqual(effective_commander_tax_after_myth_unbound(engine, cmd), 2)

        # Ruling 2018-12-07: applies even when another player casts your commander.
        self.assertEqual(myth_unbound_commander_cost_reduction(engine, cmd, caster="P2"), 2)

        # Ruling 2018-07-13: applies even when casting from a zone other than command zone.
        old_zone = cmd.zone
        cmd.zone = "graveyard"
        self.assertEqual(myth_unbound_commander_cost_reduction(engine, cmd), 2)
        cmd.zone = old_zone

        # Multiple copies stack.
        _place_myth_unbound(engine, object_id="mu-2", ref="mu-ref-2", controller="P1")
        self.assertEqual(myth_unbound_commander_cost_reduction(engine, cmd), 4)
        self.assertEqual(effective_commander_tax_after_myth_unbound(engine, cmd), 0)

    def test_myth_unbound_command_zone_draw_trigger_p2_sb_156(self) -> None:
        engine = _make_engine()
        cmd = _find_commander(engine, "P1")
        mu = _place_myth_unbound(engine, object_id="mu-trig-1", ref="mu-trig-ref-1", controller="P1")

        # Moving from command zone to command zone does not trigger.
        self.assertEqual(
            myth_unbound_command_zone_triggers(
                engine,
                moved_card_ref=cmd.ref,
                owner="P1",
                from_zone="command",
                destination_zone="command",
            ),
            (),
        )

        # Simultaneous leaves-the-battlefield excludes Myth Unbound (ruling 2018-07-13).
        self.assertEqual(
            myth_unbound_command_zone_triggers(
                engine,
                moved_card_ref=cmd.ref,
                owner="P1",
                from_zone="battlefield",
                destination_zone="command",
                myth_unbound_left_simultaneously_refs=(mu.ref,),
            ),
            (),
        )

        # Normal command-zone entry builds trigger StackItem with card_object_id=None.
        items = myth_unbound_command_zone_triggers(
            engine,
            moved_card_ref=cmd.ref,
            owner="P1",
            from_zone="graveyard",
            destination_zone="command",
        )
        self.assertEqual(len(items), 1)
        trigger_item = items[0]
        self.assertIsNone(trigger_item.card_object_id)
        self.assertEqual(trigger_item.source_object_id, mu.object_id)

        bound = bind_p2_b4_36_effect(engine, trigger_item, trigger_item.context["effects"][0])
        self.assertIsNotNone(bound)
        handler = MythUnboundDrawChoiceHandler()
        prep = handler.prepare(bound, _DummyContext(engine))
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        comp = handler.complete(bound, {}, engine)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], MythUnboundDrawIntent)

        hand_before = len(engine.state.players["P1"].zones["hand"])
        lib_before = len(engine.state.players["P1"].zones["library"])
        actor, details = execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(actor, "P1")
        self.assertEqual(details["drawn_count"], 1)
        self.assertEqual(len(engine.state.players["P1"].zones["hand"]), hand_before + 1)
        self.assertEqual(len(engine.state.players["P1"].zones["library"]), lib_before - 1)
        self.assertTrue(any(e.get("kind") == MYTH_UNBOUND_DRAW_EVENT for e in engine.state.events))


if __name__ == "__main__":
    unittest.main()
