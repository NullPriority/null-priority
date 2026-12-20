"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-138`` (``p2-b4-18``).

Covers 2 cards:
1. Valiant Endeavor (``4ba1f2c5-6456-4809-a563-fd5bd311869a``, AFC)
   - ``Roll two d6 and choose one result. Destroy each creature with power
     greater than or equal to that result. Then create a number of 2/2 white
     Knight creature tokens with vigilance equal to the other result.``
2. Vrondiss, Rage of Ancients (``2160c837-342b-409f-a1db-0ec5ac023ccf``, AFC)
   - ``Enrage — Whenever Vrondiss is dealt damage, you may create a 5/4 red
     and green Dragon Spirit creature token with "When this token deals damage,
     sacrifice it."``
   - ``Whenever you roll one or more dice, you may have Vrondiss deal 1 damage
     to itself.``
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
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES
from quorune.semantic_runtime.p2_b4_18_runtime import (
    P2_B4_18_INTENT_TYPES,
    P2_B4_18_OPS,
    VALIANT_ENDEAVOR_CAPABILITY,
    VALIANT_ENDEAVOR_DIE_ROLLED_EVENT,
    VALIANT_ENDEAVOR_EVENT,
    VALIANT_ENDEAVOR_NAME,
    VALIANT_ENDEAVOR_OP,
    VALIANT_ENDEAVOR_ORACLE_ID,
    VRONDISS_DICE_ROLL_CAPABILITY,
    VRONDISS_DICE_ROLL_EVENT,
    VRONDISS_DICE_ROLL_OP,
    VRONDISS_DRAGON_SPIRIT_SAC_EVENT,
    VRONDISS_DRAGON_SPIRIT_TAG,
    VRONDISS_ENRAGE_CAPABILITY,
    VRONDISS_ENRAGE_EVENT,
    VRONDISS_ENRAGE_OP,
    VRONDISS_NAME,
    VRONDISS_ORACLE_ID,
    ValiantEndeavorIntent,
    VrondissDiceRollIntent,
    VrondissDragonSpiritSacrificeIntent,
    VrondissEnrageIntent,
    bind_p2_b4_18_effect,
    execute_p2_b4_18_intent,
    roll_valiant_endeavor_dice,
)
from quorune.semantics import SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_18.json"
_TARGET_ORACLE_IDS = (VALIANT_ENDEAVOR_ORACLE_ID, VRONDISS_ORACLE_ID)


def _cloned_registry_with_sb138_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (
        VALIANT_ENDEAVOR_CAPABILITY,
        VRONDISS_ENRAGE_CAPABILITY,
        VRONDISS_DICE_ROLL_CAPABILITY,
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


def _make_engine(seed: int = 138) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    deck = DeckDefinition(
        "P2 SB138 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ("Isamaru, Hound of Konda",),
    )
    decks = {"P1": deck, "P2": deck}
    return CommanderEngine.create(db, decks, first_player="P1", config=GameConfig(seed=seed))


def _place_creature_on_battlefield(
    engine: CommanderEngine,
    seat: str,
    oid: str,
    ref: str,
    name: str = "Grizzly Bears",
    *,
    power: int | None = None,
    toughness: int | None = None,
    indestructible: bool = False,
) -> CardInstance:
    db = engine.card_db
    rec = db.lookup(name)
    ann: dict[str, object] = {"type_line": rec.type_line}
    if power is not None:
        ann["power"] = power
    elif rec.power is not None:
        ann["power"] = int(rec.power)
    if toughness is not None:
        ann["toughness"] = toughness
    elif rec.toughness is not None:
        ann["toughness"] = int(rec.toughness)
    if indestructible:
        ann["indestructible"] = True
        ann["keywords"] = ["Indestructible"]
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        annotations=ann,
    )
    engine.state.cards[oid] = card
    engine.state.players[seat].zones["battlefield"].append(oid)
    return card


class TestP2Sb138WireAndRuntime(unittest.TestCase):
    def test_wire_spec_schema_and_loader_p2_sb_138(self) -> None:
        doc = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(doc["schema_version"], 1)
        handlers = doc["handlers"]
        self.assertEqual(len(handlers), 2)
        for handler in handlers:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        loaded = load_p2_wire_spec_handlers()
        loaded_faces = set().union(*(h.face_names for h in loaded))
        self.assertIn(VALIANT_ENDEAVOR_NAME, loaded_faces)
        self.assertIn(VRONDISS_NAME, loaded_faces)

    def test_registrations_and_binder_p2_sb_138(self) -> None:
        choice_registry = default_semantic_choice_registry()
        for op in P2_B4_18_OPS:
            handler = choice_registry.handler_for_operation(op)
            self.assertIsNotNone(handler)

        for intent_type in P2_B4_18_INTENT_TYPES:
            self.assertIn(intent_type, CREATION_INTENT_TYPES)

        engine = _make_engine()
        item = SimpleNamespace(
            controller="P1", card_object_id=None, source_ref="src-138", ref="stk-138"
        )
        bound = bind_p2_b4_18_effect(
            engine,
            item,
            {"op": VALIANT_ENDEAVOR_OP, "p2_b4_18_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "P1")
        self.assertEqual(bound["_source_ref"], "src-138")

    def test_program_generation_against_pinned_db_p2_sb_138(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        cap_reg = _cloned_registry_with_sb138_trusted()
        sem_reg = SemanticRegistry()
        records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
        register_generated_programs(
            db,
            sem_reg,
            records,
            trust_level="provisional",
            capability_registry=cap_reg,
            capability_profile="commander_review",
        )
        for oid in _TARGET_ORACLE_IDS:
            self.assertTrue(
                sem_reg.programs_for_oracle(oid), f"No programs registered for {oid}"
            )

    def test_valiant_endeavor_choice_destroy_then_create_knights_p2_sb_138(self) -> None:
        engine = _make_engine(seed=138)
        choice_registry = default_semantic_choice_registry()
        handler = choice_registry.handler_for_operation(VALIANT_ENDEAVOR_OP)

        # Place creatures with power 1, 2, 4, and an indestructible power 5.
        small = _place_creature_on_battlefield(
            engine, "P1", "c-small", "ref-small", "Grizzly Bears", power=1, toughness=1
        )
        med = _place_creature_on_battlefield(
            engine, "P2", "c-med", "ref-med", "Grizzly Bears", power=2, toughness=2
        )
        big = _place_creature_on_battlefield(
            engine, "P2", "c-big", "ref-big", "Grizzly Bears", power=4, toughness=4
        )
        indestr = _place_creature_on_battlefield(
            engine,
            "P2",
            "c-ind",
            "ref-ind",
            "Grizzly Bears",
            power=5,
            toughness=5,
            indestructible=True,
        )

        # Pre-seed rolls (2, 5): choose index 0 -> destroy power >= 2, create 5 Knights.
        effect = {
            "op": VALIANT_ENDEAVOR_OP,
            "p2_b4_18_version": 1,
            "_actor": "P1",
            "_source_ref": "ve-1",
            "_roll_results": [2, 5],
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        self.assertEqual(prep.request.choice.legal_values, (0, 1))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, engine, {"chosen_index": 2})

        completion = handler.complete(
            prep.continuation_effect, engine, {"chosen_index": 0}
        )
        self.assertEqual(len(completion.intents), 1)
        intent = completion.intents[0]
        self.assertIsInstance(intent, ValiantEndeavorIntent)
        self.assertEqual(intent.destroy_threshold, 2)
        self.assertEqual(intent.token_count, 5)

        actor, details = execute_p2_b4_18_intent(engine, intent)
        self.assertEqual(actor, "P1")
        self.assertEqual(details["outcome"], "resolved")
        self.assertEqual(details["destroy_threshold"], 2)
        self.assertEqual(details["token_count"], 5)

        # Small (power 1) survives; medium (2) and big (4) are destroyed; indestructible (5) survives.
        self.assertEqual(engine.state.cards[small.object_id].zone, "battlefield")
        self.assertEqual(engine.state.cards[med.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[big.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[indestr.object_id].zone, "battlefield")
        self.assertIn(indestr.ref, details["skipped_indestructible_refs"])

        # All 5 newly created 2/2 Knights are on the battlefield (NOT destroyed by step 1).
        self.assertEqual(len(details["created_token_refs"]), 5)
        for tref in details["created_token_refs"]:
            tok = next(c for c in engine.state.cards.values() if c.ref == tref)
            self.assertEqual(tok.zone, "battlefield")
            self.assertEqual(tok.controller, "P1")

        codes = {ev.code for ev in engine.state.events}
        self.assertIn(VALIANT_ENDEAVOR_DIE_ROLLED_EVENT, codes)
        self.assertIn(VALIANT_ENDEAVOR_EVENT, codes)

    def test_valiant_endeavor_doubles_auto_continue_p2_sb_138(self) -> None:
        engine = _make_engine(seed=138)
        choice_registry = default_semantic_choice_registry()
        handler = choice_registry.handler_for_operation(VALIANT_ENDEAVOR_OP)

        prep = handler.prepare(
            {
                "op": VALIANT_ENDEAVOR_OP,
                "p2_b4_18_version": 1,
                "_actor": "P1",
                "_source_ref": "ve-doubles",
                "_roll_results": [4, 4],
            },
            engine,
        )
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        intent = prep.preparation_intents[0]
        self.assertIsInstance(intent, ValiantEndeavorIntent)
        self.assertEqual(intent.destroy_threshold, 4)
        self.assertEqual(intent.token_count, 4)

    def test_valiant_endeavor_deterministic_rolls_and_validation_p2_sb_138(self) -> None:
        engine1 = _make_engine(seed=777)
        engine2 = _make_engine(seed=777)
        occ1 = roll_valiant_endeavor_dice(engine1, seat="P1", source_ref="ve-det")
        occ2 = roll_valiant_endeavor_dice(engine2, seat="P1", source_ref="ve-det")
        self.assertEqual(occ1.results, occ2.results)
        self.assertEqual(len(occ1.results), 2)
        for v in occ1.results:
            self.assertTrue(1 <= v <= 6)

    def test_vrondiss_enrage_create_and_decline_and_token_sacrifice_p2_sb_138(self) -> None:
        engine = _make_engine(seed=138)
        choice_registry = default_semantic_choice_registry()
        handler = choice_registry.handler_for_operation(VRONDISS_ENRAGE_OP)

        effect = {
            "op": VRONDISS_ENRAGE_OP,
            "p2_b4_18_version": 1,
            "_actor": "P1",
            "_source_ref": "vrondiss-1",
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, engine, {"create_token": "yes"})

        # Decline path
        decline_comp = handler.complete(
            prep.continuation_effect, engine, {"create_token": False}
        )
        _, decline_details = execute_p2_b4_18_intent(engine, decline_comp.intents[0])
        self.assertEqual(decline_details["outcome"], "declined")
        self.assertEqual(decline_details["created_token_refs"], [])

        # Accept path
        accept_comp = handler.complete(
            prep.continuation_effect, engine, {"create_token": True}
        )
        intent = accept_comp.intents[0]
        self.assertIsInstance(intent, VrondissEnrageIntent)
        actor, details = execute_p2_b4_18_intent(engine, intent)
        self.assertEqual(actor, "P1")
        self.assertEqual(details["outcome"], "created_token")
        self.assertEqual(len(details["created_token_refs"]), 1)

        token_ref = details["created_token_refs"][0]
        token = next(c for c in engine.state.cards.values() if c.ref == token_ref)
        self.assertEqual(token.zone, "battlefield")
        self.assertTrue(token.annotations.get(VRONDISS_DRAGON_SPIRIT_TAG))

        # Trigger token's sacrifice-on-damage ability
        _, sac_details = execute_p2_b4_18_intent(
            engine,
            VrondissDragonSpiritSacrificeIntent(actor="P1", token_ref=token_ref),
        )
        self.assertEqual(sac_details["outcome"], "sacrificed")
        self.assertEqual(engine.state.cards[token.object_id].zone, "graveyard")

        codes = {ev.code for ev in engine.state.events}
        self.assertIn(VRONDISS_ENRAGE_EVENT, codes)
        self.assertIn(VRONDISS_DRAGON_SPIRIT_SAC_EVENT, codes)

    def test_vrondiss_dice_roll_self_damage_decline_and_fizzle_p2_sb_138(self) -> None:
        engine = _make_engine(seed=138)
        choice_registry = default_semantic_choice_registry()
        handler = choice_registry.handler_for_operation(VRONDISS_DICE_ROLL_OP)

        vrondiss = _place_creature_on_battlefield(
            engine,
            "P1",
            "vrondiss-oid",
            "vrondiss-ref",
            VRONDISS_NAME,
            power=5,
            toughness=4,
        )
        effect = {
            "op": VRONDISS_DICE_ROLL_OP,
            "p2_b4_18_version": 1,
            "_actor": "P1",
            "_source_ref": vrondiss.ref,
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)

        # Decline -> no damage
        dec = handler.complete(prep.continuation_effect, engine, {"deal_damage": False})
        _, dec_details = execute_p2_b4_18_intent(engine, dec.intents[0])
        self.assertEqual(dec_details["outcome"], "declined")
        self.assertEqual(vrondiss.marked_damage, 0)

        # Accept -> deals 1 damage to itself
        acc = handler.complete(prep.continuation_effect, engine, {"deal_damage": True})
        self.assertIsInstance(acc.intents[0], VrondissDiceRollIntent)
        _, acc_details = execute_p2_b4_18_intent(engine, acc.intents[0])
        self.assertEqual(acc_details["outcome"], "dealt_self_damage")
        self.assertEqual(acc_details["damage_dealt"], 1)
        self.assertEqual(vrondiss.marked_damage, 1)

        # Fizzle when Vrondiss is missing
        _, fiz_details = execute_p2_b4_18_intent(
            engine,
            VrondissDiceRollIntent(
                actor="P1", source_ref="missing-vrondiss", deal_damage=True
            ),
        )
        self.assertEqual(fiz_details["outcome"], "fizzled")
        self.assertTrue(any(ev.code == VRONDISS_DICE_ROLL_EVENT for ev in engine.state.events))


if __name__ == "__main__":
    unittest.main()
