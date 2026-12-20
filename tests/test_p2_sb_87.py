"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-87`` (``p2-b3-27``).

Covers 2 cards:
1. Enter the God-Eternals (``67ee7c8b-afcc-4f09-a184-3db01f2ab175``, WAR)
   - ``Enter the God-Eternals deals 4 damage to target creature and you gain
     life equal to the damage dealt this way. Target player mills four cards.
     Amass Zombies 4.``
2. Explosion of Riches (``ffd469b4-413d-49f5-a873-e3f654240b31``, CMR)
   - ``Draw a card, then each other player may draw a card. Whenever a card is
     drawn this way, Explosion of Riches deals 5 damage to target opponent
     chosen at random from among your opponents.``
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    SemanticChoiceError,
    SemanticChoiceRequest,
)
from quorune.semantic_runtime.damage_removal_enter_explosion_runtime import (
    ENTER_THE_GOD_ETERNALS_CAPABILITY,
    ENTER_THE_GOD_ETERNALS_EVENT,
    ENTER_THE_GOD_ETERNALS_NAME,
    ENTER_THE_GOD_ETERNALS_OP,
    ENTER_THE_GOD_ETERNALS_ORACLE_ID,
    EXPLOSION_OF_RICHES_CAPABILITY,
    EXPLOSION_OF_RICHES_DRAWS_EVENT,
    EXPLOSION_OF_RICHES_NAME,
    EXPLOSION_OF_RICHES_OP,
    EXPLOSION_OF_RICHES_OPPONENT_CHOSEN_EVENT,
    EXPLOSION_OF_RICHES_ORACLE_ID,
    EXPLOSION_OF_RICHES_TRIGGER_OP,
    EnterTheGodEternalsIntent,
    P2_B3_27_OPS,
    bind_p2_b3_27_effect,
    execute_p2_b3_27_intent,
)
from quorune.semantics import SemanticProgram, SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_27.json"
_TARGET_ORACLE_IDS = (ENTER_THE_GOD_ETERNALS_ORACLE_ID, EXPLOSION_OF_RICHES_ORACLE_ID)


def _cloned_registry_with_sb87_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (
        ENTER_THE_GOD_ETERNALS_CAPABILITY,
        EXPLOSION_OF_RICHES_CAPABILITY,
    ):
        row = copy.deepcopy(tmpl)
        row.update(
            id=cap_id,
            dependencies=[],
            dependency_fail_closed_status="passed",
            dependency_fail_closed_rationale="",
            status="trusted",
            blockers=[],
        )
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _build_engine(
    db: CardDatabase,
    *,
    seats: tuple[str, ...] = ("A", "B", "C", "D"),
    seed: int = 8701,
) -> CommanderEngine:
    deck = DeckDefinition(
        "P2 SB87 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {seat: deck for seat in seats}
    trusted_reg = _cloned_registry_with_sb87_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=trusted_reg,
        capability_profile="commander_review",
    )
    return CommanderEngine.create(
        db,
        decks,
        first_player=seats[0],
        config=GameConfig(seed=seed),
        semantics=sem,
    )


def _add_card(
    engine: CommanderEngine,
    *,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    annotations: dict | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=ref,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        owner=owner,
        controller=controller or owner,
        zone=zone,
        annotations=dict(annotations or {}),
    )
    engine.state.cards[card.object_id] = card
    return card


class _FakeQueryRow:
    def __init__(self, card: CardInstance, type_line: str = "") -> None:
        self.ref = card.ref
        self.logical_object_id = card.logical_object_id
        self.owner = card.owner
        self.controller = card.controller
        self.zone = card.zone
        self.phased_out = getattr(card, "phased_out", False)
        self.type_line = type_line
        self.subtypes = tuple(
            s.strip()
            for s in (type_line.split("—", 1)[1].split() if "—" in type_line else [])
        )


class _FakeQuery:
    def __init__(
        self,
        engine: CommanderEngine,
        type_lines: dict[str, str] | None = None,
    ) -> None:
        self._engine = engine
        self._type_lines = type_lines or {}

    @property
    def active_seats(self) -> tuple[str, ...]:
        return tuple(
            s for s in self._engine.state.turn_order if self._engine.state.players[s].in_game
        )

    @property
    def apnap_order(self) -> tuple[str, ...]:
        return tuple(self._engine.state.turn_order)

    def objects(
        self,
        *,
        zones: tuple[str, ...] = (),
        controller: str | None = None,
        owner: str | None = None,
    ) -> list[_FakeQueryRow]:
        out: list[_FakeQueryRow] = []
        for card in self._engine.state.cards.values():
            if zones and card.zone not in zones:
                continue
            if controller is not None and card.controller != controller:
                continue
            if owner is not None and card.owner != owner:
                continue
            out.append(_FakeQueryRow(card, self._type_lines.get(card.ref, "")))
        return out


class _FakeContext:
    def __init__(self, actor: str, query: _FakeQuery) -> None:
        self.actor = actor
        self.query = query


class _FakeContinuation:
    def __init__(self, effect: dict) -> None:
        self.effect = effect


class P2Sb87WireAndRegistryTests(unittest.TestCase):
    def test_wire_spec_and_choice_registry_registration_p2_sb_87(self) -> None:
        payload = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(payload["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in payload["handlers"]}
        self.assertEqual(
            handler_ids,
            {
                "p2-b3-27-enter-the-god-eternals",
                "p2-b3-27-explosion-of-riches",
            },
        )
        for h in payload["handlers"]:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)
            for node in h["nodes"]:
                self.assertTrue(node["lowerable"])
                self.assertNotIn("(", node["match"]["exact_material"])

        loaded = load_p2_wire_spec_handlers()
        loaded_sources = {h.source for h in loaded}
        self.assertIn("p2_wire_specs.p2_b3_27:p2-b3-27-enter-the-god-eternals", loaded_sources)
        self.assertIn("p2_wire_specs.p2_b3_27:p2-b3-27-explosion-of-riches", loaded_sources)

        reg = default_semantic_choice_registry()
        for op in P2_B3_27_OPS:
            self.assertIsNotNone(reg.handler_for_operation(op))


class P2Sb87EnterTheGodEternalsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_enter_the_god_eternals_damage_gain_mill_create_army_p2_sb_87(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B"), seed=8710)
        isamaru = self.db.lookup("Isamaru, Hound of Konda")
        target = _add_card(
            engine,
            ref="target-bear",
            oracle_id=isamaru.oracle_id,
            printed_name=isamaru.name,
            owner="B",
            controller="B",
            zone="battlefield",
        )
        a_life_before = engine.state.players["A"].life
        b_lib_before = sum(
            1 for c in engine.state.cards.values() if c.owner == "B" and c.zone == "library"
        )
        b_gy_before = sum(
            1 for c in engine.state.cards.values() if c.owner == "B" and c.zone == "graveyard"
        )

        item = StackItem(
            ref="stack-etge-1",
            stack_id="stack-etge-1",
            kind="spell",
            label=ENTER_THE_GOD_ETERNALS_NAME,
            controller="A",
            targets=[target.ref, "B"],
        )
        bound = bind_p2_b3_27_effect(
            engine,
            item,
            {"op": ENTER_THE_GOD_ETERNALS_OP, "p2_b3_27_version": 1},
        )
        self.assertIsNotNone(bound)
        handler = default_semantic_choice_registry().handler_for_operation(ENTER_THE_GOD_ETERNALS_OP)
        prep = handler.prepare(bound, _FakeContext("A", _FakeQuery(engine)))
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)

        actor, result = execute_p2_b3_27_intent(engine, prep.preparation_intents[0])
        self.assertEqual(actor, "A")
        self.assertFalse(result["fizzled"])
        self.assertEqual(result["damage_dealt"], 4)
        self.assertEqual(result["life_gained"], 4)
        self.assertEqual(target.marked_damage, 4)
        self.assertEqual(engine.state.players["A"].life, a_life_before + 4)

        b_lib_after = sum(
            1 for c in engine.state.cards.values() if c.owner == "B" and c.zone == "library"
        )
        b_gy_after = sum(
            1 for c in engine.state.cards.values() if c.owner == "B" and c.zone == "graveyard"
        )
        self.assertEqual(b_lib_after, b_lib_before - 4)
        self.assertEqual(b_gy_after, b_gy_before + 4)
        self.assertEqual(len(result["milled_refs"]), 4)

        self.assertTrue(result["token_created"])
        self.assertIsNotNone(result["army_ref"])
        army = next(c for c in engine.state.cards.values() if c.ref == result["army_ref"])
        self.assertEqual(army.controller, "A")
        self.assertEqual(army.counters.get("+1/+1"), 4)
        self.assertTrue(any(e.code == ENTER_THE_GOD_ETERNALS_EVENT for e in engine.state.events))

    def test_enter_the_god_eternals_fizzles_when_all_targets_illegal_p2_sb_87(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B"), seed=8711)
        a_life_before = engine.state.players["A"].life
        intent = EnterTheGodEternalsIntent(
            actor="A",
            target_creature_ref="nonexistent-creature",
            expected_creature_logical_id="missing-id",
            target_player="Z",
            chosen_army_ref=None,
            source_object_id=None,
            source_logical_object_id=None,
        )
        _, result = execute_p2_b3_27_intent(engine, intent)
        self.assertTrue(result["fizzled"])
        self.assertEqual(result["damage_dealt"], 0)
        self.assertEqual(result["life_gained"], 0)
        self.assertFalse(result["token_created"])
        self.assertEqual(engine.state.players["A"].life, a_life_before)

    def test_enter_the_god_eternals_choose_among_multiple_armies_p2_sb_87(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B"), seed=8712)
        isamaru = self.db.lookup("Isamaru, Hound of Konda")
        army_1 = _add_card(
            engine,
            ref="army-1",
            oracle_id=isamaru.oracle_id,
            printed_name="Army One",
            owner="A",
            controller="A",
            zone="battlefield",
            annotations={"type_line": "Creature — Army", "extra_subtypes": ("Army",)},
        )
        army_2 = _add_card(
            engine,
            ref="army-2",
            oracle_id=isamaru.oracle_id,
            printed_name="Army Two",
            owner="A",
            controller="A",
            zone="battlefield",
            annotations={"type_line": "Creature — Army", "extra_subtypes": ("Army",)},
        )
        query = _FakeQuery(
            engine,
            type_lines={
                army_1.ref: "Creature — Army",
                army_2.ref: "Creature — Army",
            },
        )
        handler = default_semantic_choice_registry().handler_for_operation(ENTER_THE_GOD_ETERNALS_OP)
        effect = {
            "op": ENTER_THE_GOD_ETERNALS_OP,
            "p2_b3_27_version": 1,
            "_actor": "A",
            "_target_creature_ref": None,
            "_target_creature_logical_id": None,
            "_target_player": "B",
        }
        prep = handler.prepare(effect, _FakeContext("A", query))
        self.assertIsInstance(prep.request, SemanticChoiceRequest)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                _FakeContinuation(dict(prep.continuation_effect)),
                {"army": ("not-an-army",)},
                query,
            )
        comp = handler.complete(
            _FakeContinuation(dict(prep.continuation_effect)),
            {"army": (army_2.ref,)},
            query,
        )
        _, result = execute_p2_b3_27_intent(engine, comp.intents[0])
        self.assertFalse(result["token_created"])
        self.assertEqual(result["army_ref"], army_2.ref)
        self.assertEqual(army_2.counters.get("+1/+1"), 4)
        self.assertEqual(army_1.counters.get("+1/+1", 0), 0)
        self.assertIn("Zombie", army_2.annotations.get("extra_subtypes", ()))


class P2Sb87ExplosionOfRichesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_explosion_of_riches_caster_draw_then_opponents_apnap_p2_sb_87(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B", "C", "D"), seed=8720)
        item = StackItem(
            ref="stack-eor-1",
            stack_id="stack-eor-1",
            kind="spell",
            label=EXPLOSION_OF_RICHES_NAME,
            controller="A",
        )
        bound = bind_p2_b3_27_effect(
            engine,
            item,
            {"op": EXPLOSION_OF_RICHES_OP, "p2_b3_27_version": 1},
        )
        self.assertEqual(bound["_phase"], "caster_draw")
        self.assertEqual(bound["_order"], ("B", "C", "D"))

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(EXPLOSION_OF_RICHES_OP)
        query = _FakeQuery(engine)

        # Phase 1: controller draw auto-continues with draw + opponents_decide
        prep0 = handler.prepare(bound, _FakeContext("A", query))
        self.assertIsNone(prep0.request)
        self.assertIsInstance(prep0.auto_continue, AutoContinue)
        self.assertEqual(prep0.auto_continue.prepend_effects[0]["op"], "draw")
        self.assertEqual(prep0.auto_continue.prepend_effects[0]["player"], "A")
        next_eff = dict(prep0.auto_continue.prepend_effects[1])
        self.assertEqual(next_eff["_phase"], "opponents_decide")

        # Phase 2: B draws, C declines, D draws -> 3 total draws (A, B, D)
        prep_b = handler.prepare(next_eff, _FakeContext("B", query))
        self.assertIsInstance(prep_b.request, SemanticChoiceRequest)
        comp_b = handler.complete(
            _FakeContinuation(dict(prep_b.continuation_effect)),
            {"choice": "draw"},
            query,
        )
        eff_c = dict(comp_b.prepend_effects[0])
        self.assertEqual(eff_c["player"], "C")

        prep_c = handler.prepare(eff_c, _FakeContext("C", query))
        comp_c = handler.complete(
            _FakeContinuation(dict(prep_c.continuation_effect)),
            {"choice": "decline"},
            query,
        )
        eff_d = dict(comp_c.prepend_effects[0])
        self.assertEqual(eff_d["player"], "D")

        prep_d = handler.prepare(eff_d, _FakeContext("D", query))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                _FakeContinuation(dict(prep_d.continuation_effect)),
                {"choice": "invalid"},
                query,
            )
        comp_d = handler.complete(
            _FakeContinuation(dict(prep_d.continuation_effect)),
            {"choice": "draw"},
            query,
        )
        self.assertEqual(comp_d.intents[0].event_code, EXPLOSION_OF_RICHES_DRAWS_EVENT)
        prepended_ops = [dict(e)["op"] for e in comp_d.prepend_effects]
        self.assertEqual(
            prepended_ops,
            [
                "draw",
                "draw",
                EXPLOSION_OF_RICHES_TRIGGER_OP,
                EXPLOSION_OF_RICHES_TRIGGER_OP,
                EXPLOSION_OF_RICHES_TRIGGER_OP,
            ],
        )

    def test_explosion_of_riches_trigger_deterministic_random_opponent_p2_sb_87(self) -> None:
        engine1 = _build_engine(self.db, seats=("A", "B", "C", "D"), seed=8721)
        engine2 = _build_engine(self.db, seats=("A", "B", "C", "D"), seed=8721)
        item1 = StackItem(
            ref="stack-eor-trig",
            stack_id="stack-eor-trig",
            kind="trigger",
            label=EXPLOSION_OF_RICHES_NAME,
            controller="A",
        )
        item2 = StackItem(
            ref="stack-eor-trig",
            stack_id="stack-eor-trig",
            kind="trigger",
            label=EXPLOSION_OF_RICHES_NAME,
            controller="A",
        )
        raw = {
            "op": EXPLOSION_OF_RICHES_TRIGGER_OP,
            "p2_b3_27_version": 1,
            "draw_index": 0,
        }
        bound1 = bind_p2_b3_27_effect(engine1, item1, raw)
        bound2 = bind_p2_b3_27_effect(engine2, item2, raw)
        self.assertIn(bound1["chosen_opponent"], ("B", "C", "D"))
        self.assertEqual(bound1["chosen_opponent"], bound2["chosen_opponent"])

        trig_handler = default_semantic_choice_registry().handler_for_operation(
            EXPLOSION_OF_RICHES_TRIGGER_OP
        )
        prep = trig_handler.prepare(bound1, _FakeContext("A", _FakeQuery(engine1)))
        self.assertIsNone(prep.request)
        self.assertEqual(prep.preparation_intents[0].event_code, EXPLOSION_OF_RICHES_OPPONENT_CHOSEN_EVENT)
        dmg = dict(prep.auto_continue.prepend_effects[0])
        self.assertEqual(dmg["op"], "damage_fixed_set")
        self.assertEqual(dmg["amount"], 5)
        self.assertEqual(dmg["groups"][0]["target"], bound1["chosen_opponent"])
