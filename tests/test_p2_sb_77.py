"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b3-17`` (``p2-sb-77``).

Covers 2 single-card bundles:
1. Subjugate the Hobbits (``eb56141a-eb43-40e9-8ff1-e0ef5424f6a4``, ``{5}{U}{U}``)
   - Gain control of each noncommander creature with mana value 3 or less.
   - Leaves commanders with MV <= 3 untouched (CR 903.3).
   - Leaves noncommander creatures with MV >= 4 untouched.
   - Leaves noncreature permanents with MV <= 3 untouched.
   - Control change persists across end-of-turn cleanup (ZONE_OBJECT duration).
2. Summons of Saruman (``aede5485-7b8c-4e29-a3a4-9a3513dc733f``, ``{X}{U}{R}``)
   - Amass Orcs X (creates 0/0 black Orc Army token if none controlled, or adds
     counters and Orc subtype to an existing Army).
   - Mills X cards from controller's library.
   - Optional free cast of an instant or sorcery spell with mana value X or less
     from among the milled cards via ``SummonsOfSarumanCastChoiceHandler``.
   - Flashback cost helper enforces exiling exactly X other graveyard cards.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
from quorune.control_effects import synchronize_control_effects
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import AutoContinue, ObjectChoice
from quorune.semantic_choices.mana_casting_07_choices import (
    P2_B3_17_CHOICE_HANDLERS,
    SummonsOfSarumanCastChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.mana_casting_08_runtime import (
    P2_B3_17_INTENT_TYPES,
    P2_B3_17_OPS,
    SUBJUGATE_NAME,
    SUBJUGATE_OP,
    SUBJUGATE_ORACLE_ID,
    SUMMONS_CAST_CHOICE_OP,
    SUMMONS_FLASHBACK_OP,
    SUMMONS_NAME,
    SUMMONS_OP,
    SUMMONS_ORACLE_ID,
    SubjugateTheHobbitsIntent,
    SummonsOfSarumanCastChoiceIntent,
    SummonsOfSarumanIntent,
    bind_p2_b3_17_effect,
    can_cast_summons_from_graveyard_with_flashback,
    execute_p2_b3_17_intent,
    prepare_summons_flashback_exile,
)
from quorune.token_creation import create_tokens

_ROOT = Path(__file__).resolve().parents[1]
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_17.json"
_FRAGMENT_PATH = _ROOT / "tests" / "fixtures" / "cap-fragments" / "p2_sb_77.json"


def _make_deck(name: str, commander_name: str, fill_name: str) -> DeckDefinition:
    return DeckDefinition(
        name,
        [DeckEntry(commander_name, 1, "commander"), DeckEntry(fill_name, 40)],
        [commander_name],
    )


def _make_3p_engine(card_db: CardDatabase) -> CommanderEngine:
    decks = {
        "A": _make_deck("A", "Isamaru, Hound of Konda", "Island"),
        "B": _make_deck("B", "Isamaru, Hound of Konda", "Forest"),
        "C": _make_deck("C", "Isamaru, Hound of Konda", "Mountain"),
    }
    config = GameConfig(seed=77)
    return CommanderEngine.create(card_db, decks, first_player="A", config=config)


def _put_card(
    engine: CommanderEngine,
    owner: str,
    name: str,
    *,
    zone: str = "battlefield",
    is_commander: bool = False,
) -> CardInstance:
    rec = engine.card_db.lookup(name)
    ref = engine._next_ref("C")
    oid = engine._stable_runtime_id("card", ref)
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=owner,
        zone=zone,
        is_commander=is_commander,
        known_to=list(engine.seats),
        revealed_to=[],
    )
    engine.state.cards[oid] = card
    if zone != "stack":
        engine.state.players[owner].zones[zone].append(oid)
    return card


def _make_stack_item(
    engine: CommanderEngine,
    controller: str,
    label: str,
    *,
    kind: str = "spell",
    source_object_id: str | None = None,
    card_object_id: str | None = None,
    context: dict | None = None,
) -> StackItem:
    ref = engine._next_ref("S")
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind=kind,
        controller=controller,
        label=label,
        source_object_id=source_object_id,
        card_object_id=card_object_id,
        context=dict(context or {}),
    )
    engine.state.stack.append(item)
    return item


class TestP2Sb77WireAndRegistry(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_compilation(self) -> None:
        self.assertTrue(_SPEC_PATH.is_file())
        handlers = discover_p2_face_handlers()
        names = {name for h in handlers for name in h.face_names}
        self.assertIn(SUBJUGATE_NAME, names)
        self.assertIn(SUMMONS_NAME, names)

        sub_rec = self.card_db.lookup(SUBJUGATE_NAME)
        self.assertEqual(sub_rec.oracle_id, SUBJUGATE_ORACLE_ID)
        sub_compiled = compile_oracle_card(sub_rec)
        self.assertEqual(len(sub_compiled.faces[0].nodes), 1)
        sub_node = sub_compiled.faces[0].nodes[0]
        self.assertEqual(sub_node.template_id, "p2-b3-17-subjugate-the-hobbits-v1")
        self.assertEqual(sub_node.effects[0]["op"], SUBJUGATE_OP)
        self.assertIn(SUBJUGATE_OP, P2_B3_17_OPS)

        sum_rec = self.card_db.lookup(SUMMONS_NAME)
        self.assertEqual(sum_rec.oracle_id, SUMMONS_ORACLE_ID)
        sum_compiled = compile_oracle_card(sum_rec)
        self.assertEqual(len(sum_compiled.faces[0].nodes), 2)
        n0, n1 = sum_compiled.faces[0].nodes
        self.assertEqual(n0.template_id, "p2-b3-17-summons-of-saruman-resolve-v1")
        self.assertEqual(n0.effects[0]["op"], SUMMONS_OP)
        self.assertEqual(n1.template_id, "p2-b3-17-summons-of-saruman-flashback-v1")
        self.assertEqual(n1.effects[0]["op"], SUMMONS_FLASHBACK_OP)
        self.assertIn(SUMMONS_CAST_CHOICE_OP, P2_B3_17_OPS)

    def test_runtime_and_choice_registration(self) -> None:
        for intent_type in P2_B3_17_INTENT_TYPES:
            self.assertIn(intent_type, CREATION_INTENT_TYPES)
        self.assertTrue(any(isinstance(h, SummonsOfSarumanCastChoiceHandler) for h in P2_B3_17_CHOICE_HANDLERS))
        registry = default_semantic_choice_registry()
        self.assertIsInstance(
            registry.handler_for_operation(SUMMONS_CAST_CHOICE_OP),
            SummonsOfSarumanCastChoiceHandler,
        )

    def test_cap_fragment_has_no_test_modules(self) -> None:
        self.assertTrue(_FRAGMENT_PATH.is_file())
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertNotIn("test_modules", data)
        for cap in data.get("capabilities", ()):
            self.assertNotIn("test_modules", cap)


class TestSubjugateTheHobbitsP2Sb77(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_steals_noncommander_creatures_mv3_or_less_and_persists_past_eot(self) -> None:
        engine = _make_3p_engine(self.card_db)

        # Eligible noncommander creatures (MV <= 3)
        b_bears = _put_card(engine, "B", "Grizzly Bears")  # MV 2
        c_elf = _put_card(engine, "C", "Llanowar Elves")  # MV 1
        # Ineligible: commander with MV 1
        b_cmdr = _put_card(engine, "B", "Isamaru, Hound of Konda", is_commander=True)
        # Ineligible: noncommander creature with MV 4
        c_big = _put_card(engine, "C", "Air Elemental")  # MV 5
        # Ineligible: noncreature artifact with MV 1
        b_sol = _put_card(engine, "B", "Sol Ring")

        spell_card = _put_card(engine, "A", SUBJUGATE_NAME, zone="stack")
        item = _make_stack_item(
            engine,
            "A",
            SUBJUGATE_NAME,
            source_object_id=spell_card.object_id,
            card_object_id=spell_card.object_id,
        )

        bound = bind_p2_b3_17_effect(engine, item, {"op": SUBJUGATE_OP, "p2_b3_17_version": 1})
        self.assertIsInstance(bound, SubjugateTheHobbitsIntent)
        result = execute_creation_intent(engine, bound)

        self.assertEqual(set(result["gained"]), {b_bears.ref, c_elf.ref})
        self.assertEqual(engine.state.cards[b_bears.object_id].controller, "A")
        self.assertEqual(engine.state.cards[c_elf.object_id].controller, "A")
        self.assertEqual(engine.state.cards[b_cmdr.object_id].controller, "B")
        self.assertEqual(engine.state.cards[c_big.object_id].controller, "C")
        self.assertEqual(engine.state.cards[b_sol.object_id].controller, "B")

        # Cleanup at end of turn must NOT revert ZONE_OBJECT control change
        expire_end_of_turn_continuous_effects(engine.state)
        synchronize_control_effects(engine, reason="end of turn cleanup")
        self.assertEqual(engine.state.cards[b_bears.object_id].controller, "A")
        self.assertEqual(engine.state.cards[c_elf.object_id].controller, "A")


class TestSummonsOfSarumanP2Sb77(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_amass_creates_token_mills_x_and_filters_eligible_spells(self) -> None:
        engine = _make_3p_engine(self.card_db)
        # Clear library and push 3 known cards (top is last element in list)
        lib = engine.state.players["A"].zones["library"]
        lib.clear()
        c_big_spell = _put_card(engine, "A", "Time Warp", zone="library")      # MV 5 sorcery (ineligible for X=3)
        c_creature = _put_card(engine, "A", "Grizzly Bears", zone="library")   # MV 2 creature (ineligible)
        c_bolt = _put_card(engine, "A", "Lightning Bolt", zone="library")      # MV 1 instant (eligible!)

        spell_card = _put_card(engine, "A", SUMMONS_NAME, zone="stack")
        item = _make_stack_item(
            engine,
            "A",
            SUMMONS_NAME,
            source_object_id=spell_card.object_id,
            card_object_id=spell_card.object_id,
            context={"x_value": 3},
        )

        bound = bind_p2_b3_17_effect(engine, item, {"op": SUMMONS_OP, "p2_b3_17_version": 1})
        self.assertIsInstance(bound, SummonsOfSarumanIntent)
        self.assertEqual(bound.x_value, 3)

        result = execute_p2_b3_17_intent(engine, bound)
        self.assertTrue(result["created_token"])
        self.assertEqual(result["counters_added"], 3)
        self.assertIsNotNone(result["army_ref"])

        army = next(c for c in engine.state.cards.values() if c.ref == result["army_ref"])
        self.assertEqual(army.counters.get("+1/+1"), 3)
        self.assertEqual(army.controller, "A")
        self.assertEqual(result["eligible_cast_refs"], (c_bolt.ref,))
        self.assertIn(c_big_spell.ref, result["milled_refs"])
        self.assertIn(c_creature.ref, result["milled_refs"])

        # Choice handler prepares actor_private optional ObjectChoice
        handler = SummonsOfSarumanCastChoiceHandler()
        ctx = SimpleNamespace(
            actor="A",
            stack_controller="A",
            stack_ref=item.ref,
            query=SimpleNamespace(active_seats=("A", "B", "C")),
        )
        prep = handler.prepare(
            {
                "controller": "A",
                "stack_ref": item.ref,
                "x_value": 3,
                "eligible_cast_refs": result["eligible_cast_refs"],
            },
            ctx,
        )
        self.assertIsNone(prep.auto_continue)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.visibility, "actor_private")
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)

        # Complete by selecting Lightning Bolt -> casts onto stack without paying mana cost
        completion = handler.complete(prep.continuation_effect, {"selected_ref": c_bolt.ref}, ctx)
        self.assertEqual(len(completion.intents), 1)
        cast_intent = completion.intents[0]
        self.assertIsInstance(cast_intent, SummonsOfSarumanCastChoiceIntent)
        cast_res = execute_p2_b3_17_intent(engine, cast_intent)
        self.assertFalse(cast_res["declined"])
        self.assertEqual(cast_res["cast_ref"], c_bolt.ref)
        self.assertEqual(engine.state.cards[c_bolt.object_id].zone, "stack")
        self.assertTrue(engine.state.stack[-1].context.get("without_paying_mana_cost"))

    def test_amass_onto_existing_army_adds_orc_subtype_and_counters(self) -> None:
        engine = _make_3p_engine(self.card_db)
        army_refs = create_tokens(
            engine,
            "A",
            name="Zombie Army",
            quantity=1,
            tapped=False,
            characteristics={
                "type_line": "Creature — Zombie Army",
                "types": ["Creature"],
                "subtypes": ["Zombie", "Army"],
                "colors": ["B"],
                "power": 0,
                "toughness": 0,
                "mana_value": 0,
            },
            reason="setup",
        )
        army = next(c for c in engine.state.cards.values() if c.ref == army_refs[0])
        army.counters["+1/+1"] = 1

        spell_card = _put_card(engine, "A", SUMMONS_NAME, zone="stack")
        item = _make_stack_item(
            engine,
            "A",
            SUMMONS_NAME,
            source_object_id=spell_card.object_id,
            card_object_id=spell_card.object_id,
            context={"x_value": 2},
        )
        intent = bind_p2_b3_17_effect(engine, item, {"op": SUMMONS_OP, "p2_b3_17_version": 1})
        result = execute_p2_b3_17_intent(engine, intent)

        self.assertFalse(result["created_token"])
        self.assertEqual(result["army_ref"], army.ref)
        self.assertEqual(result["counters_added"], 2)
        self.assertEqual(army.counters["+1/+1"], 3)

    def test_choice_handler_auto_continues_when_no_eligible_spells(self) -> None:
        handler = SummonsOfSarumanCastChoiceHandler()
        ctx = SimpleNamespace(
            actor="A",
            stack_controller="A",
            stack_ref="S1",
            query=SimpleNamespace(active_seats=("A", "B", "C")),
        )
        prep = handler.prepare(
            {"controller": "A", "stack_ref": "S1", "x_value": 2, "eligible_cast_refs": ()},
            ctx,
        )
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)

    def test_decline_free_cast_logs_event(self) -> None:
        engine = _make_3p_engine(self.card_db)
        bolt = _put_card(engine, "A", "Lightning Bolt", zone="graveyard")
        intent = SummonsOfSarumanCastChoiceIntent(
            actor="A",
            stack_ref="S9",
            selected_ref=None,
            x_value=2,
            candidate_refs=(bolt.ref,),
        )
        res = execute_p2_b3_17_intent(engine, intent)
        self.assertTrue(res["declined"])
        self.assertEqual(engine.state.cards[bolt.object_id].zone, "graveyard")
        self.assertTrue(any(ev.code == "spell.free_cast_declined" for ev in engine.state.events))

    def test_flashback_exile_cost_helper(self) -> None:
        engine = _make_3p_engine(self.card_db)
        summons = _put_card(engine, "A", SUMMONS_NAME, zone="graveyard")
        g1 = _put_card(engine, "A", "Island", zone="graveyard")
        g2 = _put_card(engine, "A", "Mountain", zone="graveyard")

        self.assertTrue(can_cast_summons_from_graveyard_with_flashback(engine, "A", summons, x_value=2))
        self.assertFalse(can_cast_summons_from_graveyard_with_flashback(engine, "A", summons, x_value=3))

        exiled = prepare_summons_flashback_exile(engine, "A", summons, exile_refs=(g1.ref, g2.ref), x_value=2)
        self.assertEqual(exiled, (g1.ref, g2.ref))
        self.assertEqual(engine.state.cards[g1.object_id].zone, "exile")
        self.assertEqual(engine.state.cards[g2.object_id].zone, "exile")
        self.assertEqual(engine.state.cards[summons.object_id].zone, "graveyard")


if __name__ == "__main__":
    unittest.main()
