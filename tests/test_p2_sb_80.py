"""Stage B real CommanderEngine E2E tests for P2 Batch 3 ``p2-sb-80`` (``p2-b3-20``).

Covers 2 cards:
1. Brimaz, Blight of Oreskos (``a6e7cbfc-6d5a-4a67-9dad-d512d3c97bda``, MOC)
   - ``Whenever you cast a Phyrexian creature or artifact creature spell,
     incubate X, where X is that spell's mana value.``
   - ``At the beginning of each end step, if a Phyrexian died under your
     control this turn, proliferate.``
2. Dromoka's Command (``3bd8ea71-cbcc-4659-b9a8-88cf27ee12d8``, 2X2)
   - ``Choose two —``
     - Prevent all damage target instant or sorcery spell would deal this turn.
     - Target player sacrifices an enchantment of their choice.
     - Put a +1/+1 counter on target creature.
     - Target creature you control fights target creature you don't control.
"""

from __future__ import annotations

import copy
from dataclasses import replace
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
from quorune.model import CardInstance, Event, GameConfig, StackItem
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.modal_spells_brimaz_dromoka_runtime import (
    BRIMAZ_INCUBATE_CAPABILITY,
    BRIMAZ_INCUBATE_OP,
    BRIMAZ_NAME,
    BRIMAZ_ORACLE_ID,
    BRIMAZ_PROLIFERATE_CAPABILITY,
    BRIMAZ_PROLIFERATE_OP,
    BrimazIncubateIntent,
    BrimazProliferateIntent,
    DROMOKAS_COMMAND_CAPABILITY,
    DROMOKAS_COMMAND_MODAL_OP,
    DROMOKAS_COMMAND_NAME,
    DROMOKAS_COMMAND_ORACLE_ID,
    DROMOKAS_MODE_COUNTER,
    DROMOKAS_MODE_FIGHT,
    DROMOKAS_MODE_PREVENT,
    DROMOKAS_MODE_SACRIFICE,
    DromokasCommandIntent,
    P2_B3_20_OPS,
    bind_p2_b3_20_effect,
    execute_p2_b3_20_intent,
    is_phyrexian_or_artifact_creature_spell,
    phyrexian_died_under_control_this_turn,
)
from quorune.semantics import SemanticProgram, SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_20.json"
_TARGET_ORACLE_IDS = (BRIMAZ_ORACLE_ID, DROMOKAS_COMMAND_ORACLE_ID)


def _cloned_registry_with_sb80_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (
        BRIMAZ_INCUBATE_CAPABILITY,
        BRIMAZ_PROLIFERATE_CAPABILITY,
        DROMOKAS_COMMAND_CAPABILITY,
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


def _is_sb80_program(prog: SemanticProgram) -> bool:
    return any(hasattr(e, "get") and e.get("op") in P2_B3_20_OPS for e in (prog.effects or ()))


def _build_engine(
    db: CardDatabase,
    *,
    seats: tuple[str, ...] = ("A", "B"),
    seed: int = 8001,
) -> CommanderEngine:
    deck = DeckDefinition(
        "P2 SB80 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {seat: deck for seat in seats}
    trusted_reg = _cloned_registry_with_sb80_trusted()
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
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if _is_sb80_program(prog):
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(
                    replace(
                        prog,
                        trust_level="trusted",
                        requires_arbiter=False,
                        capability_closure=closure,
                    )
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
    db: CardDatabase,
    *,
    name: str,
    seat: str,
    zone: str = "battlefield",
    ref: str | None = None,
) -> CardInstance:
    rec = db.lookup(name)
    obj_id = ref or f"test:{seat}:{name.replace(' ', '_').lower()}:{len(engine.state.cards) + 1}"
    card = CardInstance(
        object_id=obj_id,
        ref=obj_id,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone=zone,
    )
    engine.state.cards[card.object_id] = card
    zone_ids = engine.state.players[seat].zones.setdefault(zone, [])
    if card.object_id not in zone_ids:
        zone_ids.append(card.object_id)
    return card


class P2Sb80WireAndFragmentTests(unittest.TestCase):
    def test_wire_spec_and_registry_registration_p2_sb_80(self) -> None:
        raw_spec = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw_spec["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in raw_spec["handlers"]}
        self.assertIn("p2-b3-20-brimaz-blight-of-oreskos", handler_ids)
        self.assertIn("p2-b3-20-dromokas-command", handler_ids)

        loaded = load_p2_wire_spec_handlers()
        loaded_faces = set().union(*(h.face_names for h in loaded))
        self.assertIn(BRIMAZ_NAME, loaded_faces)
        self.assertIn(DROMOKAS_COMMAND_NAME, loaded_faces)

        choices = default_semantic_choice_registry()
        for op in (BRIMAZ_INCUBATE_OP, BRIMAZ_PROLIFERATE_OP, DROMOKAS_COMMAND_MODAL_OP):
            self.assertIsNotNone(choices.handler_for_operation(op))

        db = CardDatabase(resolve_pinned_card_db())
        self.assertEqual(db.lookup(BRIMAZ_NAME).oracle_id, BRIMAZ_ORACLE_ID)
        self.assertEqual(db.lookup(DROMOKAS_COMMAND_NAME).oracle_id, DROMOKAS_COMMAND_ORACLE_ID)


class P2Sb80BrimazTests(unittest.TestCase):
    def test_brimaz_spell_type_predicate_rejects_non_matching_spells_p2_sb_80(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        self.assertTrue(
            is_phyrexian_or_artifact_creature_spell(db.lookup("Brimaz, Blight of Oreskos"))
        )
        self.assertTrue(
            is_phyrexian_or_artifact_creature_spell(db.lookup("Solemn Simulacrum"))
        )
        self.assertFalse(
            is_phyrexian_or_artifact_creature_spell(db.lookup("Isamaru, Hound of Konda"))
        )
        self.assertFalse(
            is_phyrexian_or_artifact_creature_spell(db.lookup("Sol Ring"))
        )

    def test_brimaz_incubates_mana_value_for_phyrexian_and_artifact_creature_p2_sb_80(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        engine = _build_engine(db)
        brimaz = _add_card(engine, db, name=BRIMAZ_NAME, seat="A", zone="battlefield")
        before_tokens = {
            cid for cid, c in engine.state.cards.items() if getattr(c, "is_token", False)
        }
        actor, res = execute_p2_b3_20_intent(
            engine,
            BrimazIncubateIntent(
                actor="A",
                amount=4,
                source_ref=brimaz.ref,
                reason=BRIMAZ_NAME,
            ),
        )
        self.assertEqual(actor, "A")
        self.assertTrue(res["incubated"])
        self.assertEqual(res["amount"], 4)
        after_tokens = {
            cid for cid, c in engine.state.cards.items() if getattr(c, "is_token", False)
        }
        new_tokens = [engine.state.cards[cid] for cid in after_tokens - before_tokens]
        self.assertEqual(len(new_tokens), 1)
        token = new_tokens[0]
        self.assertEqual(token.controller, "A")
        self.assertEqual(token.counters.get("+1/+1"), 4)

    def test_brimaz_end_step_proliferate_when_phyrexian_died_p2_sb_80(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        engine = _build_engine(db)
        brimaz = _add_card(engine, db, name=BRIMAZ_NAME, seat="A", zone="battlefield")
        brimaz.counters["+1/+1"] = 1
        engine.state.turn_sequence = 3
        engine.state.events.append(
            Event(
                event_id=len(engine.state.events) + 1,
                revision=engine.state.revision,
                turn_sequence=3,
                active_player="A",
                phase="main1",
                step="main1",
                actor="A",
                code="permanent.died",
                summary="Phyrexian died",
                details={"controller": "A", "subtypes": ["Phyrexian", "Cat"]},
            )
        )
        self.assertTrue(
            phyrexian_died_under_control_this_turn(engine.state, "A", card_db=db)
        )
        actor, res = execute_p2_b3_20_intent(
            engine,
            BrimazProliferateIntent(
                actor="A",
                permanent_refs=(brimaz.ref,),
                reason=BRIMAZ_NAME,
            ),
        )
        self.assertEqual(actor, "A")
        self.assertEqual(res["proliferated_permanents"], [brimaz.ref])
        self.assertEqual(brimaz.counters["+1/+1"], 2)

    def test_brimaz_end_step_condition_false_when_no_phyrexian_died_p2_sb_80(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        engine = _build_engine(db)
        self.assertFalse(
            phyrexian_died_under_control_this_turn(engine.state, "A", card_db=db)
        )


class P2Sb80DromokasCommandTests(unittest.TestCase):
    def test_dromokas_command_rejects_duplicate_or_invalid_modes_p2_sb_80(self) -> None:
        with self.assertRaises(SemanticNodeError):
            DromokasCommandIntent(
                actor="A",
                modes=(DROMOKAS_MODE_COUNTER, DROMOKAS_MODE_COUNTER),
            )
        with self.assertRaises(SemanticNodeError):
            DromokasCommandIntent(actor="A", modes=(DROMOKAS_MODE_COUNTER,))

    def test_dromokas_command_counter_then_fight_order_p2_sb_80(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        engine = _build_engine(db)
        own = _add_card(engine, db, name="Isamaru, Hound of Konda", seat="A", zone="battlefield")
        opp = _add_card(engine, db, name="Isamaru, Hound of Konda", seat="B", zone="battlefield")
        # Intentionally pass fight before counter; intent must sort into printed order.
        intent = DromokasCommandIntent(
            actor="A",
            modes=(DROMOKAS_MODE_FIGHT, DROMOKAS_MODE_COUNTER),
            counter_creature_ref=own.ref,
            fight_own_creature_ref=own.ref,
            fight_opposing_creature_ref=opp.ref,
        )
        self.assertEqual(intent.modes, (DROMOKAS_MODE_COUNTER, DROMOKAS_MODE_FIGHT))
        actor, res = execute_p2_b3_20_intent(engine, intent)
        self.assertEqual(actor, "A")
        self.assertEqual(own.counters.get("+1/+1"), 1)
        # Isamaru is 2/2; after +1/+1 counter it deals 3 damage, taking 2.
        self.assertEqual(res[DROMOKAS_MODE_FIGHT]["own_power"], 3)
        self.assertEqual(res[DROMOKAS_MODE_FIGHT]["opp_power"], 2)
        self.assertEqual(getattr(opp, "marked_damage", 0), 3)
        self.assertEqual(getattr(own, "marked_damage", 0), 2)

    def test_dromokas_command_prevent_spell_and_sacrifice_enchantment_p2_sb_80(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        engine = _build_engine(db)
        bolt_item = StackItem(
            stack_id="stack:bolt:1",
            ref="stack:bolt:1",
            kind="spell",
            controller="B",
            label="Lightning Bolt",
        )
        engine.state.stack.append(bolt_item)
        ench = _add_card(engine, db, name="Pacifism", seat="B", zone="battlefield")

        intent = DromokasCommandIntent(
            actor="A",
            modes=(DROMOKAS_MODE_PREVENT, DROMOKAS_MODE_SACRIFICE),
            prevent_spell_stack_id="stack:bolt:1",
            sacrifice_player="B",
            sacrifice_enchantment_ref=ench.ref,
        )
        before_shields = len(engine.state.damage_prevention_shields)
        _, res = execute_p2_b3_20_intent(engine, intent)
        self.assertTrue(res[DROMOKAS_MODE_PREVENT]["prevented"])
        self.assertEqual(len(engine.state.damage_prevention_shields), before_shields + 1)
        self.assertTrue(res[DROMOKAS_MODE_SACRIFICE]["sacrificed"])
        self.assertEqual(engine.state.cards[ench.object_id].zone, "graveyard")

    def test_bind_p2_b3_20_effect_shape_p2_sb_80(self) -> None:
        item = SimpleNamespace(
            controller="A",
            ref="stack:brimaz:1",
            source_object_id="brimaz-1",
            context={"spell_mana_value": 5},
        )
        bound = bind_p2_b3_20_effect(None, item, {"op": BRIMAZ_INCUBATE_OP, "p2_b3_20_version": 1})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_mana_value"], 5)
        self.assertEqual(bound["_actor"], "A")
