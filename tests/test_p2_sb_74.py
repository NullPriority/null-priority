"""Stage B real CommanderEngine E2E tests for P2 spoke ``p2-sb-74`` (``p2-b3-14``).

Covers:
1. ``Galadriel, Elven-Queen`` (``b97a11c2-7119-4399-9565-bf69520d3988``)
   - Will of the council at beginning of combat with intervening-if for another Elf ETB.
   - Non-secret vote starting with controller; dominion wins -> Ring tempts + +1/+1 counter
     on Ring-bearer; guidance wins or tie -> draw a card.
2. ``Gandalf, Westward Voyager`` (``4563ae4b-6226-4cc9-abde-582d0ab83433``)
   - Cast MV >= 5 spell trigger; each opponent reveals top card of library.
   - Shared card type -> copy spell ONCE (permanent copy marked becomes_token_on_resolve),
     each opponent draws a card. Otherwise -> controller draws a card.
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
from quorune.projection import ProjectionCursor, StateProjector
from quorune.semantics import SemanticRegistry
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.draw_library_galadriel_gandalf_choices import GaladrielWillOfTheCouncilChoiceHandler
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES, execute_creation_intent
from quorune.semantic_runtime.draw_library_05_runtime import (
    GALADRIEL_HANDLER_ID,
    GALADRIEL_NAME,
    GALADRIEL_OP,
    GALADRIEL_ORACLE_ID,
    GANDALF_HANDLER_ID,
    GANDALF_NAME,
    GANDALF_OP,
    GANDALF_ORACLE_ID,
    GaladrielDominionCompleteIntent,
    GaladrielDrawIntent,
    GandalfRevealCopyIntent,
    GandalfWestwardVoyagerHandler,
    P2_B3_14_INTENT_TYPES,
    P2_B3_14_OPS,
    apnap_order,
    bind_p2_b3_14_effect,
    galadriel_outcome,
    is_elf_type_line,
    queue_galadriel_beginning_of_combat_trigger,
    queue_gandalf_cast_trigger,
    tally_galadriel_votes,
)

_ROOT = Path(__file__).resolve().parents[1]
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_14.json"
_FRAGMENT_PATH = _ROOT / "tests" / "fixtures" / "cap-fragments" / "p2_sb_74.json"


def _make_engine(seats: tuple[str, ...] = ("A", "B", "C", "D"), seed: int = 74) -> tuple[CommanderEngine, CardDatabase]:
    db = CardDatabase(resolve_pinned_card_db())
    deck = DeckDefinition(
        "P2 SB74 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Forest", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {s: deck for s in seats}
    cfg = GameConfig(seed=seed)
    engine = CommanderEngine.create(
        db,
        decks,
        first_player=seats[0],
        config=cfg,
        semantics=SemanticRegistry(),
    )
    return engine, db


_CARD_SEQ = 0


def _add_card(
    engine: CommanderEngine,
    *,
    seat: str,
    zone: str,
    name: str,
    oracle_id: str,
    type_line: str,
    entered_turn: int | None = None,
    position: str = "append",
) -> CardInstance:
    global _CARD_SEQ
    state = engine.state
    _CARD_SEQ += 1
    oid = f"obj_sb74_{_CARD_SEQ}"
    ref = f"c:sb74:{_CARD_SEQ}"
    ann: dict[str, object] = {"type_line": type_line}
    if entered_turn is not None:
        ann["entered_turn"] = entered_turn
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        owner=seat,
        controller=seat,
        zone=zone,
        known_to=[seat] if zone == "hand" else [],
        revealed_to=[],
        annotations=ann,
    )
    state.cards[oid] = card
    if zone in state.players[seat].zones:
        target_zone = state.players[seat].zones[zone]
        if position == "top":
            target_zone.insert(0, oid)
        else:
            target_zone.append(oid)
    return card


def _fake_query(engine: CommanderEngine, active_seats: tuple[str, ...]):
    from quorune.ring_state import pending_ring_choice_plan

    return SimpleNamespace(
        active_seats=active_seats,
        ring_choice_plan=lambda player: pending_ring_choice_plan(engine, player),
    )


class TestP2SB74WireSpecAndRegistry(unittest.TestCase):
    def test_wire_spec_shape_and_oracle_compilation(self) -> None:
        spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for h in spec["handlers"]:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        handlers = load_p2_wire_spec_handlers()
        sources = {h.source for h in handlers}
        self.assertIn("p2_wire_specs.p2_b3_14:p2-b3-14-galadriel-elven-queen", sources)
        self.assertIn("p2_wire_specs.p2_b3_14:p2-b3-14-gandalf-westward-voyager", sources)

        db = CardDatabase(resolve_pinned_card_db())
        gal = compile_oracle_card(db.by_oracle_id(GALADRIEL_ORACLE_ID))
        gal_node = gal.faces[0].nodes[0]
        self.assertTrue(gal_node.lowerable)
        self.assertEqual(gal_node.event, "step.beginning_of_combat")
        self.assertEqual(gal_node.effects[0]["op"], GALADRIEL_OP)

        gan = compile_oracle_card(db.by_oracle_id(GANDALF_ORACLE_ID))
        gan_node = gan.faces[0].nodes[0]
        self.assertTrue(gan_node.lowerable)
        self.assertEqual(gan_node.event, "spell.cast")
        self.assertEqual(gan_node.effects[0]["op"], GANDALF_OP)

    def test_registry_and_intent_hooks(self) -> None:
        rt_reg = default_semantic_handler_registry()
        gandalf_desc = rt_reg.describe(GANDALF_OP)
        self.assertIsNotNone(gandalf_desc)
        self.assertEqual(gandalf_desc["handler_id"], GANDALF_HANDLER_ID)
        self.assertEqual(gandalf_desc["operation"], GANDALF_OP)

        ch_reg = default_semantic_choice_registry()
        gal_h = ch_reg.handler_for_operation(GALADRIEL_OP)
        self.assertIsInstance(gal_h, GaladrielWillOfTheCouncilChoiceHandler)
        self.assertEqual(ch_reg.describe(GALADRIEL_OP)["handler_id"], GALADRIEL_HANDLER_ID)

        for intent_cls in P2_B3_14_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        self.assertTrue(_FRAGMENT_PATH.exists())
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["spoke"], "p2-sb-74")


class TestGaladrielElvenQueen(unittest.TestCase):
    def test_pure_helpers(self) -> None:
        self.assertTrue(is_elf_type_line("Legendary Creature — Elf Noble"))
        self.assertTrue(is_elf_type_line("Creature — Elf Druid"))
        self.assertFalse(is_elf_type_line("Creature — Human Wizard"))
        self.assertEqual(apnap_order(("A", "B", "C", "D"), "C"), ("C", "D", "A", "B"))
        self.assertEqual(galadriel_outcome([("A", "dominion"), ("B", "guidance")]), "guidance")
        self.assertEqual(galadriel_outcome([("A", "dominion"), ("B", "dominion"), ("C", "guidance")]), "dominion")
        self.assertEqual(tally_galadriel_votes([("A", "dominion"), ("B", "guidance")]), {"dominion": 1, "guidance": 1})

    def test_intervening_if_blocks_without_another_elf(self) -> None:
        engine, _db = _make_engine()
        engine.state.turn_sequence = 3
        gal = _add_card(
            engine,
            seat="A",
            zone="battlefield",
            name=GALADRIEL_NAME,
            oracle_id=GALADRIEL_ORACLE_ID,
            type_line="Legendary Creature — Elf Noble",
            entered_turn=3,  # Self entering does NOT count as "another Elf"
        )
        item = queue_galadriel_beginning_of_combat_trigger(engine, gal, active_seat="A")
        self.assertIsNone(item)

    def test_dominion_wins_ring_tempts_and_counter(self) -> None:
        engine, _db = _make_engine(seats=("A", "B", "C"))
        engine.state.turn_sequence = 4
        gal = _add_card(
            engine,
            seat="A",
            zone="battlefield",
            name=GALADRIEL_NAME,
            oracle_id=GALADRIEL_ORACLE_ID,
            type_line="Legendary Creature — Elf Noble",
        )
        elf = _add_card(
            engine,
            seat="A",
            zone="battlefield",
            name="Llanowar Elves",
            oracle_id="68954295-54e3-4303-a6bc-fc4547a4e3a3",
            type_line="Creature — Elf Druid",
            entered_turn=4,
        )
        item = queue_galadriel_beginning_of_combat_trigger(engine, gal, active_seat="A")
        self.assertIsNotNone(item)
        bound = bind_p2_b3_14_effect(engine, item, {"op": GALADRIEL_OP, "controller": "$controller"})
        self.assertIsNotNone(bound)

        handler = GaladrielWillOfTheCouncilChoiceHandler()
        query = _fake_query(engine, ("A", "B", "C"))

        # Cast 3 sequential non-secret votes: A=dominion, B=dominion, C=guidance
        cur_effect = bound
        for seat, vote in (("A", "dominion"), ("B", "dominion"), ("C", "guidance")):
            ctx = SimpleNamespace(actor=seat, stack_controller="A", stack_ref=item.ref, query=query)
            prep = handler.prepare(cur_effect, ctx)
            self.assertIsNotNone(prep.request)
            cont = SimpleNamespace(effect=prep.continuation_effect)
            comp = handler.complete(cont, {"vote": vote}, query)
            for intent in comp.intents:
                execute_creation_intent(engine, intent)
            if comp.prepend_effects:
                cur_effect = comp.prepend_effects[0]

        # Next stage is ring_choose for A
        ctx_ring = SimpleNamespace(actor="A", stack_controller="A", stack_ref=item.ref, query=query)
        prep_ring = handler.prepare(cur_effect, ctx_ring)
        self.assertIsNotNone(prep_ring.request)
        cont_ring = SimpleNamespace(effect=prep_ring.continuation_effect)
        comp_ring = handler.complete(cont_ring, {"objects": [elf.ref]}, query)
        self.assertEqual(len(comp_ring.intents), 1)
        self.assertIsInstance(comp_ring.intents[0], GaladrielDominionCompleteIntent)
        _actor, summary = execute_creation_intent(engine, comp_ring.intents[0])
        self.assertEqual(summary["outcome"], "dominion")
        self.assertEqual(summary["temptation_count"], 1)
        self.assertTrue(summary["counter_placed"])
        self.assertEqual(elf.counters.get("+1/+1"), 1)

        pkt = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        self.assertIn("A", pkt["state"]["players"])

    def test_tie_vote_draws_card_no_ring(self) -> None:
        engine, _db = _make_engine(seats=("A", "B"))
        engine.state.turn_sequence = 2
        gal = _add_card(
            engine,
            seat="A",
            zone="battlefield",
            name=GALADRIEL_NAME,
            oracle_id=GALADRIEL_ORACLE_ID,
            type_line="Legendary Creature — Elf Noble",
        )
        _add_card(
            engine,
            seat="A",
            zone="battlefield",
            name="Llanowar Elves",
            oracle_id="68954295-54e3-4303-a6bc-fc4547a4e3a3",
            type_line="Creature — Elf Druid",
            entered_turn=2,
        )
        hand_before = len(engine.state.players["A"].zones["hand"])
        item = queue_galadriel_beginning_of_combat_trigger(engine, gal, active_seat="A")
        self.assertIsNotNone(item)
        bound = bind_p2_b3_14_effect(engine, item, {"op": GALADRIEL_OP, "controller": "$controller"})

        handler = GaladrielWillOfTheCouncilChoiceHandler()
        query = _fake_query(engine, ("A", "B"))

        # A votes dominion, B votes guidance -> 1-1 tie -> draw a card
        prep_a = handler.prepare(bound, SimpleNamespace(actor="A", stack_controller="A", stack_ref=item.ref, query=query))
        comp_a = handler.complete(SimpleNamespace(effect=prep_a.continuation_effect), {"vote": "dominion"}, query)
        prep_b = handler.prepare(comp_a.prepend_effects[0], SimpleNamespace(actor="B", stack_controller="A", stack_ref=item.ref, query=query))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(SimpleNamespace(effect=prep_b.continuation_effect), {"vote": "invalid"}, query)
        comp_b = handler.complete(SimpleNamespace(effect=prep_b.continuation_effect), {"vote": "guidance"}, query)
        self.assertIsInstance(comp_b.intents[0], GaladrielDrawIntent)
        _actor, summary = execute_creation_intent(engine, comp_b.intents[0])
        self.assertEqual(summary["outcome"], "guidance")
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)


class TestGandalfWestwardVoyager(unittest.TestCase):
    def test_mv_under_5_does_not_trigger(self) -> None:
        engine, _db = _make_engine(seats=("A", "B"))
        gandalf = _add_card(
            engine,
            seat="A",
            zone="battlefield",
            name=GANDALF_NAME,
            oracle_id=GANDALF_ORACLE_ID,
            type_line="Legendary Creature — Avatar Wizard",
        )
        small_spell = StackItem(
            stack_id="stk:900",
            ref="s:900",
            kind="spell",
            controller="A",
            card_object_id=None,
            label="Small Spell",
            context={"mana_value": 4, "type_line": "Sorcery"},
        )
        self.assertIsNone(queue_gandalf_cast_trigger(engine, gandalf, small_spell))

    def test_shared_type_copies_once_and_opponents_draw(self) -> None:
        engine, _db = _make_engine(seats=("A", "B", "C"))
        gandalf = _add_card(
            engine,
            seat="A",
            zone="battlefield",
            name=GANDALF_NAME,
            oracle_id=GANDALF_ORACLE_ID,
            type_line="Legendary Creature — Avatar Wizard",
        )
        # Put matching Creature cards on top of BOTH opponents' libraries to verify only ONE copy
        top_b = _add_card(
            engine,
            seat="B",
            zone="library",
            name="Test Elf B",
            oracle_id="68954295-54e3-4303-a6bc-fc4547a4e3a3",
            type_line="Creature — Elf Druid",
            position="top",
        )
        top_c = _add_card(
            engine,
            seat="C",
            zone="library",
            name="Test Elf C",
            oracle_id="68954295-54e3-4303-a6bc-fc4547a4e3a3",
            type_line="Creature — Elf Druid",
            position="top",
        )
        big_spell_card = _add_card(
            engine,
            seat="A",
            zone="stack",
            name="Big Creature",
            oracle_id=GANDALF_ORACLE_ID,
            type_line="Legendary Creature — Avatar Wizard",
        )
        big_spell = StackItem(
            stack_id="stk:901",
            ref="s:901",
            kind="spell",
            controller="A",
            card_object_id=big_spell_card.object_id,
            label="Big Creature",
            context={"mana_value": 5, "type_line": "Legendary Creature — Avatar Wizard"},
        )
        engine.state.stack.append(big_spell)
        trig = queue_gandalf_cast_trigger(engine, gandalf, big_spell)
        self.assertIsNotNone(trig)
        bound = bind_p2_b3_14_effect(engine, trig, {"op": GANDALF_OP, "controller": "$controller"})
        self.assertIsNotNone(bound)

        hand_a_before = len(engine.state.players["A"].zones["hand"])
        hand_b_before = len(engine.state.players["B"].zones["hand"])
        hand_c_before = len(engine.state.players["C"].zones["hand"])
        stack_before = len(engine.state.stack)

        intent = GandalfRevealCopyIntent(
            actor="A",
            stack_ref=bound["stack_ref"],
            spell_ref=bound["spell_ref"],
            spell_object_id=bound["spell_object_id"],
            spell_label=bound["spell_label"],
            spell_type_line=bound["spell_type_line"],
            spell_mana_value=bound["spell_mana_value"],
            spell_targets=bound["spell_targets"],
            spell_card_oracle_id=bound["spell_card_oracle_id"],
        )
        _actor, details = execute_creation_intent(engine, intent)
        self.assertTrue(details["matched"])
        self.assertTrue(details["becomes_token_on_resolve"])
        # Exactly one copy placed on the stack
        self.assertEqual(len(engine.state.stack), stack_before + 1)
        copy_item = engine.state.stack[-1]
        self.assertEqual(copy_item.kind, "spell_copy")
        self.assertTrue(copy_item.context["is_copy"])
        self.assertTrue(copy_item.context["becomes_token_on_resolve"])
        # Each opponent drew 1 card; controller did not
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_a_before)
        self.assertEqual(len(engine.state.players["B"].zones["hand"]), hand_b_before + 1)
        self.assertEqual(len(engine.state.players["C"].zones["hand"]), hand_c_before + 1)
        # Revealed cards recorded as list[str]
        self.assertIsInstance(top_b.revealed_to, list)
        self.assertIn("A", top_b.revealed_to)
        self.assertIn("A", top_c.revealed_to)

        pkt = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        self.assertIn("hand_n", pkt["state"]["players"]["B"])

    def test_no_shared_type_controller_draws(self) -> None:
        engine, _db = _make_engine(seats=("A", "B"))
        gandalf = _add_card(
            engine,
            seat="A",
            zone="battlefield",
            name=GANDALF_NAME,
            oracle_id=GANDALF_ORACLE_ID,
            type_line="Legendary Creature — Avatar Wizard",
        )
        # Opponent top card is a Land; spell is Sorcery -> no shared card type
        _add_card(
            engine,
            seat="B",
            zone="library",
            name="Forest",
            oracle_id="b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6",
            type_line="Basic Land — Forest",
            position="top",
        )
        sorcery = StackItem(
            stack_id="stk:902",
            ref="s:902",
            kind="spell",
            controller="A",
            card_object_id=None,
            label="Big Sorcery",
            context={"mana_value": 6, "type_line": "Sorcery"},
        )
        trig = queue_gandalf_cast_trigger(engine, gandalf, sorcery)
        self.assertIsNotNone(trig)
        bound = bind_p2_b3_14_effect(engine, trig, {"op": GANDALF_OP, "controller": "$controller"})

        hand_a_before = len(engine.state.players["A"].zones["hand"])
        hand_b_before = len(engine.state.players["B"].zones["hand"])
        stack_before = len(engine.state.stack)

        intent = GandalfRevealCopyIntent(
            actor="A",
            stack_ref=bound["stack_ref"],
            spell_ref=bound["spell_ref"],
            spell_object_id=bound["spell_object_id"],
            spell_label=bound["spell_label"],
            spell_type_line=bound["spell_type_line"],
            spell_mana_value=bound["spell_mana_value"],
            spell_targets=bound["spell_targets"],
            spell_card_oracle_id=bound["spell_card_oracle_id"],
        )
        _actor, details = execute_creation_intent(engine, intent)
        self.assertFalse(details["matched"])
        self.assertIsNone(details["copied_ref"])
        self.assertEqual(len(engine.state.stack), stack_before)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_a_before + 1)
        self.assertEqual(len(engine.state.players["B"].zones["hand"]), hand_b_before)


if __name__ == "__main__":
    unittest.main()
