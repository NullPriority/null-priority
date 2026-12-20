"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-129`` (``p2-b4-09``).

Covers 2 cards:
1. Ghouls' Night Out (``cc9f9f14-a11c-4e33-9e11-8bf6ef13cf2b``)
   - ``For each player, choose a creature card in that player's graveyard.
     Put those cards onto the battlefield under your control. They're black
     Zombies in addition to their other colors and types and they gain
     decayed.``
2. Hour of Eternity (``6fbaac3b-37ec-4815-a4ea-544c547e90b1``)
   - ``Exile X target creature cards from your graveyard. For each card exiled
     this way, create a token that's a copy of that card, except it's a 4/4
     black Zombie.``
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.characteristic_evaluation import type_parts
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
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.reanimate_graveyard_ghouls_hour_runtime import (
    GHOULS_NIGHT_OUT_CAPABILITY,
    GHOULS_NIGHT_OUT_DECAYED_ANNOTATION,
    GHOULS_NIGHT_OUT_EVENT,
    GHOULS_NIGHT_OUT_NAME,
    GHOULS_NIGHT_OUT_OP,
    GHOULS_NIGHT_OUT_ORACLE_ID,
    HOUR_OF_ETERNITY_CAPABILITY,
    HOUR_OF_ETERNITY_EVENT,
    HOUR_OF_ETERNITY_NAME,
    HOUR_OF_ETERNITY_OP,
    HOUR_OF_ETERNITY_ORACLE_ID,
    P2_B4_09_OPS,
    GhoulsNightOutIntent,
    HourOfEternityIntent,
    bind_p2_b4_09_effect,
    execute_p2_b4_09_intent,
)
from quorune.semantics import SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_09.json"


def _cloned_registry_with_sb129_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (GHOULS_NIGHT_OUT_CAPABILITY, HOUR_OF_ETERNITY_CAPABILITY):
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


def _make_engine(seed: int = 129) -> tuple[CardDatabase, CommanderEngine]:
    db = CardDatabase(resolve_pinned_card_db())
    seats = ("P1", "P2", "P3", "P4")
    deck = DeckDefinition(
        "P2 SB129 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ("Isamaru, Hound of Konda",),
    )
    decks = {seat: deck for seat in seats}
    trusted_reg = _cloned_registry_with_sb129_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in (GHOULS_NIGHT_OUT_ORACLE_ID, HOUR_OF_ETERNITY_ORACLE_ID)]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=trusted_reg,
        capability_profile="commander_review",
    )
    engine = CommanderEngine.create(
        db,
        decks,
        first_player=seats[0],
        config=GameConfig(seed=seed),
        semantics=sem,
    )
    return db, engine


def _put_card_in_graveyard(
    engine: CommanderEngine,
    db: CardDatabase,
    seat: str,
    card_name: str,
) -> CardInstance:
    rec = db.lookup(card_name)
    oid = f"oid-{seat}-{card_name.replace(' ', '-').replace(',', '')}-{len(engine.state.cards)}"
    ref = f"ref-{oid}"
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone="graveyard",
        marked_damage=0,
        annotations={},
    )
    engine.state.cards[oid] = card
    engine.state.players[seat].zones["graveyard"].append(oid)
    return card


def _ctx(engine: CommanderEngine, actor: str) -> SimpleNamespace:
    return SimpleNamespace(actor=actor, query=engine, state=engine.state)


class TestP2SB129(unittest.TestCase):
    def test_wire_spec_and_handlers_registered_p2_sb_129(self) -> None:
        raw = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        self.assertEqual(len(raw["handlers"]), 2)
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        loaded = load_p2_wire_spec_handlers()
        by_name = {name: h for h in loaded for name in h.face_names}
        self.assertIn(GHOULS_NIGHT_OUT_NAME, by_name)
        self.assertIn(HOUR_OF_ETERNITY_NAME, by_name)

        choice_reg = default_semantic_choice_registry()
        for op in P2_B4_09_OPS:
            handler = choice_reg.handler_for_operation(op)
            self.assertIsNotNone(handler)

        db = CardDatabase(resolve_pinned_card_db())
        self.assertEqual(db.lookup(GHOULS_NIGHT_OUT_NAME).oracle_id, GHOULS_NIGHT_OUT_ORACLE_ID)
        self.assertEqual(db.lookup(HOUR_OF_ETERNITY_NAME).oracle_id, HOUR_OF_ETERNITY_ORACLE_ID)

        cap_reg = _cloned_registry_with_sb129_trusted()
        self.assertIsNotNone(cap_reg.capability(GHOULS_NIGHT_OUT_CAPABILITY))
        self.assertIsNotNone(cap_reg.capability(HOUR_OF_ETERNITY_CAPABILITY))

        sem_reg = SemanticRegistry()
        records = [db.by_oracle_id(oid) for oid in (GHOULS_NIGHT_OUT_ORACLE_ID, HOUR_OF_ETERNITY_ORACLE_ID)]
        generated = register_generated_programs(
            db,
            sem_reg,
            records,
            trust_level="provisional",
            capability_registry=cap_reg,
            capability_profile="commander_review",
        )
        self.assertGreaterEqual(len(generated), 2)

    def test_ghouls_night_out_empty_graveyards_auto_continues_p2_sb_129(self) -> None:
        _, engine = _make_engine(seed=101)
        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(GHOULS_NIGHT_OUT_OP)
        effect = {
            "op": GHOULS_NIGHT_OUT_OP,
            "p2_b4_09_version": 1,
            "player": "P1",
            "_actor": "P1",
            "_source_ref": "S1",
        }
        prep = handler.prepare(effect, _ctx(engine, "P1"))
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)

    def test_ghouls_night_out_reanimates_across_players_with_zombie_black_decayed_p2_sb_129(self) -> None:
        db, engine = _make_engine(seed=102)
        c_p1 = _put_card_in_graveyard(engine, db, "P1", "Grizzly Bears")
        c_p3 = _put_card_in_graveyard(engine, db, "P3", "Hill Giant")

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(GHOULS_NIGHT_OUT_OP)
        effect = {
            "op": GHOULS_NIGHT_OUT_OP,
            "p2_b4_09_version": 1,
            "player": "P1",
            "_actor": "P1",
            "_source_ref": "S-GNO",
        }

        # P1 has Grizzly Bears -> prompted first (P2 empty, skipped).
        prep1 = handler.prepare(effect, _ctx(engine, "P1"))
        self.assertIsNotNone(prep1.request)
        self.assertIsInstance(prep1.request.choice, ObjectChoice)
        self.assertEqual(prep1.request.choice.legal_refs, (c_p1.ref,))
        self.assertEqual(prep1.request.public_context["current_player"], "P1")

        comp1 = handler.complete(prep1.continuation_effect, {"card_ref": c_p1.ref}, engine)
        self.assertEqual(len(comp1.prepend_effects), 1)
        self.assertEqual(len(comp1.intents), 0)

        # Next step skips P2 (empty) and prompts for P3 (Hill Giant).
        prep2 = handler.prepare(comp1.prepend_effects[0], _ctx(engine, "P1"))
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.public_context["current_player"], "P3")
        self.assertEqual(prep2.request.choice.legal_refs, (c_p3.ref,))

        # Invalid card rejected.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep2.continuation_effect, {"card_ref": c_p1.ref}, engine)

        comp2 = handler.complete(prep2.continuation_effect, {"card_ref": c_p3.ref}, engine)
        self.assertEqual(len(comp2.intents), 1)
        intent = comp2.intents[0]
        self.assertIsInstance(intent, GhoulsNightOutIntent)

        actor, details = execute_p2_b4_09_intent(engine, intent)
        self.assertEqual(actor, "P1")
        self.assertEqual(details["outcome"], "reanimated")
        self.assertEqual(details["count"], 2)

        bf_cards = [
            c for c in engine.state.cards.values()
            if c.zone == "battlefield" and c.controller == "P1"
        ]
        names = {c.printed_name for c in bf_cards}
        self.assertIn("Grizzly Bears", names)
        self.assertIn("Hill Giant", names)

        # Check decayed annotations and event log.
        decayed_anns = [
            a for a in engine.state.annotations
            if isinstance(a, dict) and a.get("kind") == GHOULS_NIGHT_OUT_DECAYED_ANNOTATION
        ]
        self.assertEqual(len(decayed_anns), 2)
        gno_events = [e for e in engine.state.events if e.code == GHOULS_NIGHT_OUT_EVENT]
        self.assertEqual(len(gno_events), 1)
        self.assertEqual(gno_events[0].details["count"], 2)

    def test_hour_of_eternity_zero_x_auto_continues_p2_sb_129(self) -> None:
        db, engine = _make_engine(seed=103)
        _put_card_in_graveyard(engine, db, "P1", "Grizzly Bears")
        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(HOUR_OF_ETERNITY_OP)
        effect = {
            "op": HOUR_OF_ETERNITY_OP,
            "p2_b4_09_version": 1,
            "player": "P1",
            "_actor": "P1",
            "_source_ref": "S-HOE0",
            "_x_value": 0,
        }
        prep = handler.prepare(effect, _ctx(engine, "P1"))
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)

    def test_hour_of_eternity_exiles_and_creates_4_4_black_zombie_copies_p2_sb_129(self) -> None:
        db, engine = _make_engine(seed=104)
        bears = _put_card_in_graveyard(engine, db, "P1", "Grizzly Bears")
        isamaru = _put_card_in_graveyard(engine, db, "P1", "Isamaru, Hound of Konda")

        item = StackItem(
            ref="S-HOE",
            stack_id="S-HOE",
            label=HOUR_OF_ETERNITY_NAME,
            kind="spell",
            controller="P1",
            context={"chosen_x": 2},
        )
        bound = bind_p2_b4_09_effect(
            engine,
            item,
            {
                "op": HOUR_OF_ETERNITY_OP,
                "p2_b4_09_version": 1,
                "player": "$controller",
            },
        )
        self.assertEqual(bound["_x_value"], 2)

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(HOUR_OF_ETERNITY_OP)
        prep = handler.prepare(bound, _ctx(engine, "P1"))
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.minimum, 2)
        self.assertEqual(prep.request.choice.maximum, 2)
        self.assertEqual(set(prep.request.choice.legal_refs), {bears.ref, isamaru.ref})

        # Duplicate targets rejected.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_refs": [bears.ref, bears.ref]}, engine)

        comp = handler.complete(prep.continuation_effect, {"target_refs": [bears.ref, isamaru.ref]}, engine)
        self.assertEqual(len(comp.intents), 1)
        intent = comp.intents[0]
        self.assertIsInstance(intent, HourOfEternityIntent)

        actor, details = execute_p2_b4_09_intent(engine, intent)
        self.assertEqual(actor, "P1")
        self.assertEqual(details["x_value"], 2)
        self.assertEqual(len(details["exiled_refs"]), 2)
        self.assertEqual(len(details["created_token_refs"]), 2)

        # Original cards are now in exile.
        exile_oids = list(engine.state.players["P1"].zones["exile"])
        self.assertEqual(len(exile_oids), 2)

        # Check created tokens: 4/4 black Zombies preserving Legendary on Isamaru.
        tokens = [
            c for c in engine.state.cards.values()
            if c.ref in set(details["created_token_refs"])
        ]
        self.assertEqual(len(tokens), 2)
        for tok in tokens:
            self.assertEqual(tok.zone, "battlefield")
            self.assertEqual(tok.controller, "P1")
            data = engine._effective_card_data(tok)
            self.assertEqual(str(data.get("power")), "4")
            self.assertEqual(str(data.get("toughness")), "4")
            colors = tuple(data.get("colors") or ())
            self.assertEqual(colors, ("B",))
            types, subtypes, supertypes = type_parts(data.get("type_line", ""))
            self.assertIn("creature", types)
            self.assertIn("zombie", subtypes)
            if tok.printed_name == "Isamaru, Hound of Konda":
                self.assertIn("legendary", supertypes)

        hoe_events = [e for e in engine.state.events if e.code == HOUR_OF_ETERNITY_EVENT]
        self.assertEqual(len(hoe_events), 1)
        self.assertEqual(len(hoe_events[0].details["created_token_refs"]), 2)

    def test_hour_of_eternity_pre_targeted_confirmation_and_fizzle_skip_p2_sb_129(self) -> None:
        db, engine = _make_engine(seed=105)
        bears = _put_card_in_graveyard(engine, db, "P1", "Grizzly Bears")
        item = StackItem(
            ref="S-HOE-PRE",
            stack_id="S-HOE-PRE",
            label=HOUR_OF_ETERNITY_NAME,
            kind="spell",
            controller="P1",
            targets=(bears.ref, "nonexistent-ref"),
        )
        bound = bind_p2_b4_09_effect(
            engine,
            item,
            {
                "op": HOUR_OF_ETERNITY_OP,
                "p2_b4_09_version": 1,
                "player": "$controller",
            },
        )
        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(HOUR_OF_ETERNITY_OP)
        prep = handler.prepare(bound, _ctx(engine, "P1"))
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        comp = handler.complete(prep.continuation_effect, {"confirm": "resolve"}, engine)
        _, details = execute_p2_b4_09_intent(engine, comp.intents[0])
        self.assertEqual(len(details["exiled_refs"]), 1)
        self.assertEqual(len(details["created_token_refs"]), 1)


if __name__ == "__main__":
    unittest.main()
