"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-105`` (``p2-b3-45``).

Covers 2 cards:
1. Denry Klin, Editor in Chief (``ba477a45-84cc-4a85-98e4-50dca3e58788``, NCC)
   - ``Denry Klin enters with your choice of a +1/+1, first strike, or
     vigilance counter on it.``
   - ``Whenever a nontoken creature you control enters, if Denry Klin has
     counters on it, put the same number of each kind of counter on that
     creature.``
2. Exotic Pets (``497cb281-e057-42fc-937d-512855b74159``, SNC)
   - ``Create two 1/1 blue Fish creature tokens with "This token can't be
     blocked." Then for each kind of counter among creatures you control, put
     a counter of that kind on either of those tokens.``
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.p2_b3_45_runtime import (
    DENRY_KLIN_COUNTER_CHOICES,
    DENRY_KLIN_COUNTERS_COPIED_EVENT,
    DENRY_KLIN_ENTERS_WITH_CAPABILITY,
    DENRY_KLIN_ENTERS_WITH_EVENT,
    DENRY_KLIN_ENTERS_WITH_OP,
    DENRY_KLIN_ETB_TRIGGER_CAPABILITY,
    DENRY_KLIN_ETB_TRIGGER_OP,
    DENRY_KLIN_NAME,
    DENRY_KLIN_ORACLE_ID,
    EXOTIC_PETS_CAPABILITY,
    EXOTIC_PETS_EVENT,
    EXOTIC_PETS_NAME,
    EXOTIC_PETS_OP,
    EXOTIC_PETS_ORACLE_ID,
    DenryKlinEntersWithIntent,
    DenryKlinEtbTriggerIntent,
    ExoticPetsIntent,
    P2_B3_45_OPS,
    bind_p2_b3_45_effect,
    execute_p2_b3_45_intent,
)
from quorune.semantics import SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_45.json"
_TARGET_ORACLE_IDS = (DENRY_KLIN_ORACLE_ID, EXOTIC_PETS_ORACLE_ID)


def _cloned_registry_with_sb105_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (
        DENRY_KLIN_ENTERS_WITH_CAPABILITY,
        DENRY_KLIN_ETB_TRIGGER_CAPABILITY,
        EXOTIC_PETS_CAPABILITY,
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
    seats: tuple[str, ...] = ("A", "B"),
    seed: int = 10501,
) -> CommanderEngine:
    deck = DeckDefinition(
        "P2 SB105 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ("Isamaru, Hound of Konda",),
    )
    decks = {seat: deck for seat in seats}
    trusted_reg = _cloned_registry_with_sb105_trusted()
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
    type_line: str = "Creature — Cat Advisor",
    is_token: bool = False,
    counters: dict[str, int] | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    oid_num = max(engine.state.cards.keys(), default=0) + 1
    ann = dict(annotations or {})
    ann.setdefault("type_line", type_line)
    if is_token:
        ann["is_token"] = True
    card = CardInstance(
        object_id=oid_num,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        owner=owner,
        controller=ctrl,
        zone=zone,
    )
    card.annotations = ann
    if is_token:
        card.is_token = True
    if counters:
        for k, v in counters.items():
            card.counters[k] = int(v)
    engine.state.cards[card.object_id] = card
    engine.state.players[ctrl].zones.setdefault(zone, []).append(card.object_id)
    return card


class _FakeQuery:
    def __init__(self, engine: CommanderEngine) -> None:
        self._engine = engine

    def objects(self, *, zones: tuple[str, ...] = ("battlefield",), controller: str | None = None):
        rows = []
        for card in self._engine.state.cards.values():
            if card.zone not in zones:
                continue
            if controller is not None and card.controller != controller:
                continue
            ann = getattr(card, "annotations", {}) or {}
            rows.append(
                SimpleNamespace(
                    ref=card.ref,
                    controller=card.controller,
                    type_line=ann.get("type_line", ""),
                    counters=dict(card.counters),
                    annotations=ann,
                )
            )
        return rows


class TestP2Sb105(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_choice_registry_p2_sb_105(self) -> None:
        raw = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        self.assertNotIn("oracle_id", _WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertNotIn("oracle_text_hash", _WIRE_SPEC_PATH.read_text(encoding="utf-8"))

        handlers = load_p2_wire_spec_handlers()
        covered_faces = {fn for h in handlers for fn in h.face_names}
        self.assertIn(DENRY_KLIN_NAME, covered_faces)
        self.assertIn(EXOTIC_PETS_NAME, covered_faces)

        reg = default_semantic_choice_registry()
        ops = set(reg.operations)
        for op in P2_B3_45_OPS:
            self.assertIn(op, ops)

    def test_denry_klin_enters_with_counter_choice_p2_sb_105(self) -> None:
        engine = _build_engine(self.db)
        denry = _add_card(
            engine,
            ref="denry-1",
            oracle_id=DENRY_KLIN_ORACLE_ID,
            printed_name=DENRY_KLIN_NAME,
            owner="A",
            type_line="Legendary Creature — Cat Advisor",
        )
        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(DENRY_KLIN_ENTERS_WITH_OP)
        ctx = SimpleNamespace(actor="A", query=_FakeQuery(engine))
        effect = {
            "op": DENRY_KLIN_ENTERS_WITH_OP,
            "p2_b3_45_version": 1,
            "_actor": "A",
            "_source_ref": denry.ref,
        }
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        self.assertEqual(prep.request.choice.legal_values, DENRY_KLIN_COUNTER_CHOICES)

        cont = SimpleNamespace(effect=prep.continuation_effect)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"counter_kind": "flying"}, ctx.query)

        for choice in DENRY_KLIN_COUNTER_CHOICES:
            comp = handler.complete(cont, {"counter_kind": choice}, ctx.query)
            self.assertEqual(len(comp.intents), 1)
            self.assertIsInstance(comp.intents[0], DenryKlinEntersWithIntent)
            actor, result = execute_p2_b3_45_intent(engine, comp.intents[0])
            self.assertEqual(actor, "A")
            self.assertTrue(result["placed"])
            self.assertEqual(denry.counters[choice], 1)

        events = [e.code for e in engine.state.events if e.code == DENRY_KLIN_ENTERS_WITH_EVENT]
        self.assertEqual(len(events), 3)

    def test_denry_klin_etb_trigger_copies_all_counters_and_skips_tokens_p2_sb_105(self) -> None:
        engine = _build_engine(self.db)
        denry = _add_card(
            engine,
            ref="denry-1",
            oracle_id=DENRY_KLIN_ORACLE_ID,
            printed_name=DENRY_KLIN_NAME,
            owner="A",
            type_line="Legendary Creature — Cat Advisor",
            counters={"+1/+1": 2, "vigilance": 1, "shield": 1},
        )
        ally = _add_card(
            engine,
            ref="ally-nontoken",
            oracle_id=DENRY_KLIN_ORACLE_ID,
            printed_name="Ally Creature",
            owner="A",
            type_line="Creature — Human",
        )
        token = _add_card(
            engine,
            ref="ally-token",
            oracle_id=DENRY_KLIN_ORACLE_ID,
            printed_name="Soldier Token",
            owner="A",
            type_line="Token Creature — Soldier",
            is_token=True,
        )
        opp_creature = _add_card(
            engine,
            ref="opp-creature",
            oracle_id=DENRY_KLIN_ORACLE_ID,
            printed_name="Opponent Creature",
            owner="B",
            type_line="Creature — Elf",
        )

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(DENRY_KLIN_ETB_TRIGGER_OP)
        ctx = SimpleNamespace(actor="A", query=_FakeQuery(engine))

        # Nontoken creature controlled by A receives the exact same count of every counter kind.
        prep = handler.prepare(
            {
                "op": DENRY_KLIN_ETB_TRIGGER_OP,
                "p2_b3_45_version": 1,
                "_actor": "A",
                "_source_ref": denry.ref,
                "_target_creature_ref": ally.ref,
            },
            ctx,
        )
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        _, result = execute_p2_b3_45_intent(engine, prep.preparation_intents[0])
        self.assertEqual(result["copied"], {"+1/+1": 2, "shield": 1, "vigilance": 1})
        self.assertEqual(ally.counters, {"+1/+1": 2, "shield": 1, "vigilance": 1})

        # Token creature is skipped.
        _, tok_res = execute_p2_b3_45_intent(
            engine,
            DenryKlinEtbTriggerIntent(actor="A", source_ref=denry.ref, target_creature_ref=token.ref),
        )
        self.assertEqual(tok_res["skipped_reason"], "is_token")
        self.assertEqual(token.counters, {})

        # Opponent's creature is skipped.
        _, opp_res = execute_p2_b3_45_intent(
            engine,
            DenryKlinEtbTriggerIntent(actor="A", source_ref=denry.ref, target_creature_ref=opp_creature.ref),
        )
        self.assertEqual(opp_res["skipped_reason"], "wrong_controller")
        self.assertEqual(opp_creature.counters, {})

        # Self is skipped.
        _, self_res = execute_p2_b3_45_intent(
            engine,
            DenryKlinEtbTriggerIntent(actor="A", source_ref=denry.ref, target_creature_ref=denry.ref),
        )
        self.assertEqual(self_res["skipped_reason"], "self")

        copied_events = [e for e in engine.state.events if e.code == DENRY_KLIN_COUNTERS_COPIED_EVENT]
        self.assertEqual(len(copied_events), 1)

    def test_exotic_pets_no_counters_creates_two_unblockable_fish_p2_sb_105(self) -> None:
        engine = _build_engine(self.db)
        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(EXOTIC_PETS_OP)
        ctx = SimpleNamespace(actor="A", query=_FakeQuery(engine))

        prep = handler.prepare(
            {"op": EXOTIC_PETS_OP, "p2_b3_45_version": 1, "_actor": "A"},
            ctx,
        )
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        _, result = execute_p2_b3_45_intent(engine, prep.preparation_intents[0])
        self.assertEqual(len(result["token_refs"]), 2)
        self.assertEqual(result["counters_placed"], ())

        for ref in result["token_refs"]:
            tok = next(c for c in engine.state.cards.values() if c.ref == ref)
            self.assertTrue(tok.annotations.get("cant_be_blocked"))
            self.assertEqual(tok.annotations.get("oracle_text"), "This token can't be blocked.")
            self.assertEqual(tok.counters, {})

        self.assertTrue(any(e.code == EXOTIC_PETS_EVENT for e in engine.state.events))

    def test_exotic_pets_distributes_distinct_counter_kinds_slot_mode_p2_sb_105(self) -> None:
        engine = _build_engine(self.db)
        # Player A controls creatures with +1/+1 and flying counters (and a duplicate +1/+1).
        _add_card(
            engine,
            ref="a-c1",
            oracle_id=DENRY_KLIN_ORACLE_ID,
            printed_name="Ally One",
            owner="A",
            type_line="Creature — Human",
            counters={"+1/+1": 3, "flying": 1},
        )
        _add_card(
            engine,
            ref="a-c2",
            oracle_id=DENRY_KLIN_ORACLE_ID,
            printed_name="Ally Two",
            owner="A",
            type_line="Creature — Elf",
            counters={"+1/+1": 1},
        )
        # Opponent counter must be ignored.
        _add_card(
            engine,
            ref="b-c1",
            oracle_id=DENRY_KLIN_ORACLE_ID,
            printed_name="Opp Creature",
            owner="B",
            type_line="Creature — Goblin",
            counters={"deathtouch": 1},
        )
        # Noncreature permanent counter must be ignored.
        _add_card(
            engine,
            ref="a-art",
            oracle_id=DENRY_KLIN_ORACLE_ID,
            printed_name="Charge Artifact",
            owner="A",
            type_line="Artifact",
            counters={"charge": 4},
        )

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(EXOTIC_PETS_OP)
        ctx = SimpleNamespace(actor="A", query=_FakeQuery(engine))

        # First prompt: "+1/+1" -> choose "fish_1"
        prep1 = handler.prepare(
            {"op": EXOTIC_PETS_OP, "p2_b3_45_version": 1, "_actor": "A"},
            ctx,
        )
        self.assertIsNotNone(prep1.request)
        self.assertIsInstance(prep1.request.choice, ScalarChoice)
        self.assertEqual(prep1.request.public_context["counter_kind"], "+1/+1")
        comp1 = handler.complete(
            SimpleNamespace(effect=prep1.continuation_effect),
            {"token_slot": "fish_1"},
            ctx.query,
        )
        self.assertEqual(len(comp1.follow_up_effects), 1)

        # Second prompt: "flying" -> choose "fish_2"
        prep2 = handler.prepare(comp1.follow_up_effects[0], ctx)
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.public_context["counter_kind"], "flying")
        comp2 = handler.complete(
            SimpleNamespace(effect=prep2.continuation_effect),
            {"token_slot": "fish_2"},
            ctx.query,
        )
        self.assertEqual(len(comp2.intents), 1)
        self.assertIsInstance(comp2.intents[0], ExoticPetsIntent)

        _, result = execute_p2_b3_45_intent(engine, comp2.intents[0])
        ref1, ref2 = result["token_refs"]
        tok1 = next(c for c in engine.state.cards.values() if c.ref == ref1)
        tok2 = next(c for c in engine.state.cards.values() if c.ref == ref2)
        self.assertEqual(tok1.counters, {"+1/+1": 1})
        self.assertEqual(tok2.counters, {"flying": 1})

    def test_exotic_pets_object_choice_mode_and_binder_p2_sb_105(self) -> None:
        engine = _build_engine(self.db)
        f1 = _add_card(
            engine,
            ref="fish-a",
            oracle_id=EXOTIC_PETS_ORACLE_ID,
            printed_name="Fish Token",
            owner="A",
            type_line="Token Creature — Fish",
            is_token=True,
        )
        f2 = _add_card(
            engine,
            ref="fish-b",
            oracle_id=EXOTIC_PETS_ORACLE_ID,
            printed_name="Fish Token",
            owner="A",
            type_line="Token Creature — Fish",
            is_token=True,
        )
        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(EXOTIC_PETS_OP)
        ctx = SimpleNamespace(actor="A", query=_FakeQuery(engine))
        prep = handler.prepare(
            {
                "op": EXOTIC_PETS_OP,
                "p2_b3_45_version": 1,
                "_actor": "A",
                "_token_refs": (f1.ref, f2.ref),
                "_remaining_counter_kinds": ("vigilance",),
            },
            ctx,
        )
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        comp = handler.complete(
            SimpleNamespace(effect=prep.continuation_effect),
            {"token": [f2.ref]},
            ctx.query,
        )
        _, result = execute_p2_b3_45_intent(engine, comp.intents[0])
        self.assertEqual(f1.counters, {})
        self.assertEqual(f2.counters, {"vigilance": 1})
        self.assertEqual(len(result["counters_placed"]), 1)

        # Binder attaches _actor and _source_ref / _target_creature_ref.
        fake_item = SimpleNamespace(
            controller="A",
            source_ref="denry-1",
            event_details={"card_ref": "ally-1"},
        )
        bound = bind_p2_b3_45_effect(
            engine,
            fake_item,
            {"op": DENRY_KLIN_ETB_TRIGGER_OP, "p2_b3_45_version": 1},
        )
        self.assertEqual(bound["_actor"], "A")
        self.assertEqual(bound["_source_ref"], "denry-1")
        self.assertEqual(bound["_target_creature_ref"], "ally-1")
