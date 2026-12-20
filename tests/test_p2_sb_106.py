"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-106`` (``p2-b3-46``).

Covers 2 cards:
1. Family's Favor (``7f5bebfd-faf3-485f-b906-aa96d621d499``, NCC)
   - ``Whenever you attack, put a shield counter on target attacking creature.
     Until end of turn, it gains "Whenever this creature deals combat damage
     to a player, remove a shield counter from it. If you do, draw a card."``
2. Identity Thief (``a200daec-983c-4ea6-ae98-1c963b50fbb1``, EMN)
   - ``Whenever this creature attacks, you may exile another target nontoken
     creature. If you do, this creature becomes a copy of that creature until
     end of turn. Return the exiled card to the battlefield under its owner's
     control at the beginning of the next end step.``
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
    SemanticChoiceError,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_combat_triggers_01_runtime import (
    FAMILYS_FAVOR_ATTACK_OP,
    FAMILYS_FAVOR_CAPABILITY,
    FAMILYS_FAVOR_COMBAT_DAMAGE_OP,
    FAMILYS_FAVOR_GRANTED_KEY,
    FAMILYS_FAVOR_NAME,
    FAMILYS_FAVOR_ORACLE_ID,
    IDENTITY_THIEF_ATTACK_OP,
    IDENTITY_THIEF_CAPABILITY,
    IDENTITY_THIEF_COPY_KEY,
    IDENTITY_THIEF_DELAYED_RETURN_KIND,
    IDENTITY_THIEF_NAME,
    IDENTITY_THIEF_ORACLE_ID,
    IDENTITY_THIEF_RETURN_OP,
    P2_B3_46_INTENT_TYPES,
    P2_B3_46_OPS,
    SHIELD_COUNTER_NAME,
    FamilysFavorAttackIntent,
    FamilysFavorCombatDamageIntent,
    IdentityThiefAttackIntent,
    IdentityThiefReturnIntent,
    bind_p2_b3_46_effect,
    cleanup_p2_b3_46_end_of_turn,
    execute_p2_b3_46_intent,
    legal_familys_favor_targets,
    legal_identity_thief_targets,
    resolve_familys_favor_combat_damage,
    trigger_identity_thief_end_step_returns,
)

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_46.json"
_TARGET_ORACLE_IDS = (FAMILYS_FAVOR_ORACLE_ID, IDENTITY_THIEF_ORACLE_ID)


def _cloned_registry_with_sb106_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (FAMILYS_FAVOR_CAPABILITY, IDENTITY_THIEF_CAPABILITY):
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
    seed: int = 10601,
) -> CommanderEngine:
    deck = DeckDefinition(
        "P2 SB106 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ("Isamaru, Hound of Konda",),
    )
    decks = {seat: deck for seat in seats}
    return CommanderEngine.create(db, decks, first_player=seats[0], config=GameConfig(seed=seed))


def _place_on_battlefield(
    engine: CommanderEngine,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str | None = None,
    is_token: bool = False,
    attacking: bool = False,
    annotations: dict | None = None,
    counters: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        owner=owner,
        controller=ctrl,
        zone="battlefield",
        is_token=is_token,
        attacking=attacking,
        marked_damage=0,
        annotations=dict(annotations or {}),
        counters=dict(counters or {}),
    )
    engine.state.cards[object_id] = card
    bf = engine.state.players[ctrl].zones.setdefault("battlefield", [])
    if object_id not in bf:
        bf.append(object_id)
    return card


class TestP2SB106(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.favor_rec = cls.db.by_oracle_id(FAMILYS_FAVOR_ORACLE_ID)
        cls.thief_rec = cls.db.by_oracle_id(IDENTITY_THIEF_ORACLE_ID)
        cls.bear_rec = cls.db.lookup("Grizzly Bears")
        cls.isamaru_rec = cls.db.lookup("Isamaru, Hound of Konda")

    def test_wire_spec_and_registry_hooks(self) -> None:
        spec = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handler_names = {h["card_name"] for h in spec["handlers"]}
        self.assertEqual(handler_names, {FAMILYS_FAVOR_NAME, IDENTITY_THIEF_NAME})

        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        loaded = load_p2_wire_spec_handlers()
        loaded_face_names = {
            name for h in loaded for name in getattr(h, "face_names", ())
        }
        self.assertIn(FAMILYS_FAVOR_NAME, loaded_face_names)
        self.assertIn(IDENTITY_THIEF_NAME, loaded_face_names)

        # Ensure exact_material matches real DB text with reminder text stripped.
        self.assertIsNotNone(self.favor_rec)
        self.assertIsNotNone(self.thief_rec)
        favor_spec_text = spec["handlers"][0]["nodes"][0]["match"]["exact_material"]
        thief_spec_text = spec["handlers"][1]["nodes"][0]["match"]["exact_material"]
        self.assertIn(favor_spec_text, self.favor_rec.oracle_text)
        self.assertNotIn("(If a creature with a shield counter", favor_spec_text)
        self.assertEqual(thief_spec_text, self.thief_rec.oracle_text)

        choice_reg = default_semantic_choice_registry()
        self.assertIsNotNone(choice_reg.handler_for_operation(FAMILYS_FAVOR_ATTACK_OP))
        self.assertIsNotNone(choice_reg.handler_for_operation(IDENTITY_THIEF_ATTACK_OP))
        for intent_cls in P2_B3_46_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        trusted_reg = _cloned_registry_with_sb106_trusted()
        self.assertEqual(trusted_reg.capability(FAMILYS_FAVOR_CAPABILITY)["status"], "trusted")
        self.assertEqual(trusted_reg.capability(IDENTITY_THIEF_CAPABILITY)["status"], "trusted")

    def test_familys_favor_attack_shield_and_combat_damage_draw(self) -> None:
        engine = _build_engine(self.db, seed=10602)
        favor = _place_on_battlefield(
            engine,
            object_id="ff-1",
            ref="obj:ff-1",
            oracle_id=FAMILYS_FAVOR_ORACLE_ID,
            printed_name=FAMILYS_FAVOR_NAME,
            owner="A",
        )
        attacker = _place_on_battlefield(
            engine,
            object_id="atk-1",
            ref="obj:atk-1",
            oracle_id=self.bear_rec.oracle_id,
            printed_name=self.bear_rec.name,
            owner="A",
            attacking=True,
        )
        non_attacker = _place_on_battlefield(
            engine,
            object_id="idle-1",
            ref="obj:idle-1",
            oracle_id=self.isamaru_rec.oracle_id,
            printed_name=self.isamaru_rec.name,
            owner="A",
            attacking=False,
        )
        self.assertEqual(legal_familys_favor_targets(engine, "A"), (attacker.ref,))
        self.assertNotIn(non_attacker.ref, legal_familys_favor_targets(engine, "A"))

        choice_reg = default_semantic_choice_registry()
        handler = choice_reg.handler_for_operation(FAMILYS_FAVOR_ATTACK_OP)
        effect = {
            "op": FAMILYS_FAVOR_ATTACK_OP,
            "p2_b3_46_version": 1,
            "_actor": "A",
            "_source_ref": favor.ref,
            "_source_object_id": favor.object_id,
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, (attacker.ref,))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_ref": non_attacker.ref}, engine)

        completion = handler.complete(
            prep.continuation_effect, {"target_ref": attacker.ref}, engine
        )
        self.assertEqual(len(completion.intents), 1)
        actor, res = execute_creation_intent(engine, completion.intents[0])
        self.assertEqual(actor, "A")
        self.assertTrue(res["granted"])
        self.assertEqual(res["shield_after"], 1)
        self.assertEqual(attacker.counters.get(SHIELD_COUNTER_NAME), 1)
        self.assertTrue(attacker.annotations.get(FAMILYS_FAVOR_GRANTED_KEY))

        hand_before = len(engine.state.players["A"].zones["hand"])
        dmg_results = resolve_familys_favor_combat_damage(
            engine, attacker.ref, damaged_player="B"
        )
        self.assertEqual(len(dmg_results), 1)
        self.assertTrue(dmg_results[0]["removed"])
        self.assertTrue(dmg_results[0]["drew"])
        self.assertEqual(attacker.counters.get(SHIELD_COUNTER_NAME, 0), 0)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)

        # Without a shield counter remaining, "If you do" does not draw a card.
        no_draw_results = resolve_familys_favor_combat_damage(
            engine, attacker.ref, damaged_player="B"
        )
        self.assertEqual(len(no_draw_results), 1)
        self.assertFalse(no_draw_results[0]["removed"])
        self.assertFalse(no_draw_results[0]["drew"])
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)

    def test_familys_favor_no_attackers_and_end_of_turn_cleanup(self) -> None:
        engine = _build_engine(self.db, seed=10603)
        favor = _place_on_battlefield(
            engine,
            object_id="ff-2",
            ref="obj:ff-2",
            oracle_id=FAMILYS_FAVOR_ORACLE_ID,
            printed_name=FAMILYS_FAVOR_NAME,
            owner="A",
        )
        handler = default_semantic_choice_registry().handler_for_operation(FAMILYS_FAVOR_ATTACK_OP)
        prep = handler.prepare(
            {
                "op": FAMILYS_FAVOR_ATTACK_OP,
                "p2_b3_46_version": 1,
                "_actor": "A",
                "_source_ref": favor.ref,
                "_source_object_id": favor.object_id,
            },
            engine,
        )
        self.assertIsInstance(prep.auto_continue, AutoContinue)

        attacker = _place_on_battlefield(
            engine,
            object_id="atk-2",
            ref="obj:atk-2",
            oracle_id=self.bear_rec.oracle_id,
            printed_name=self.bear_rec.name,
            owner="A",
            attacking=True,
        )
        execute_p2_b3_46_intent(
            engine,
            FamilysFavorAttackIntent(
                actor="A",
                target_ref=attacker.ref,
                source_ref=favor.ref,
                source_object_id=favor.object_id,
            ),
        )
        self.assertEqual(attacker.counters.get(SHIELD_COUNTER_NAME), 1)
        changed = cleanup_p2_b3_46_end_of_turn(engine.state)
        self.assertGreaterEqual(changed, 1)
        self.assertNotIn(FAMILYS_FAVOR_GRANTED_KEY, attacker.annotations)

        # Grant expired — combat damage does not consume shield or draw.
        hand_before = len(engine.state.players["A"].zones["hand"])
        res = resolve_familys_favor_combat_damage(engine, attacker.ref, damaged_player="B")
        self.assertEqual(res, [])
        self.assertEqual(attacker.counters.get(SHIELD_COUNTER_NAME), 1)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before)

    def test_identity_thief_exile_copy_and_delayed_end_step_return(self) -> None:
        engine = _build_engine(self.db, seed=10604)
        thief = _place_on_battlefield(
            engine,
            object_id="it-1",
            ref="obj:it-1",
            oracle_id=IDENTITY_THIEF_ORACLE_ID,
            printed_name=IDENTITY_THIEF_NAME,
            owner="A",
            attacking=True,
        )
        bear = _place_on_battlefield(
            engine,
            object_id="bear-1",
            ref="obj:bear-1",
            oracle_id=self.bear_rec.oracle_id,
            printed_name=self.bear_rec.name,
            owner="B",
        )
        token = _place_on_battlefield(
            engine,
            object_id="tok-1",
            ref="obj:tok-1",
            oracle_id=self.isamaru_rec.oracle_id,
            printed_name="Soldier",
            owner="B",
            is_token=True,
        )
        legal = legal_identity_thief_targets(engine, "A", thief.object_id)
        self.assertEqual(legal, (bear.ref,))
        self.assertNotIn(thief.ref, legal)
        self.assertNotIn(token.ref, legal)

        handler = default_semantic_choice_registry().handler_for_operation(IDENTITY_THIEF_ATTACK_OP)
        effect = {
            "op": IDENTITY_THIEF_ATTACK_OP,
            "p2_b3_46_version": 1,
            "_actor": "A",
            "_source_ref": thief.ref,
            "_source_object_id": thief.object_id,
            "_source_logical_object_id": str(getattr(thief, "logical_object_id", "") or thief.object_id),
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)

        # Declining does nothing.
        decline = handler.complete(prep.continuation_effect, {"target_ref": []}, engine)
        _, decline_res = execute_creation_intent(engine, decline.intents[0])
        self.assertFalse(decline_res["exiled"])
        self.assertFalse(decline_res["became_copy"])
        self.assertEqual(bear.zone, "battlefield")

        # Accepting exiles bear, copies its characteristics, and registers delayed return.
        accept = handler.complete(prep.continuation_effect, {"target_ref": bear.ref}, engine)
        _, accept_res = execute_creation_intent(engine, accept.intents[0])
        self.assertTrue(accept_res["exiled"])
        self.assertTrue(accept_res["became_copy"])
        self.assertTrue(accept_res["delayed_return_registered"])
        self.assertEqual(bear.zone, "exile")
        self.assertIn("copy_overrides", thief.annotations)
        self.assertEqual(thief.annotations["copy_overrides"]["name"], self.bear_rec.name)
        self.assertIn(IDENTITY_THIEF_COPY_KEY, thief.annotations)

        pending = [
            entry
            for entry in engine.state.annotations
            if isinstance(entry, dict) and entry.get("kind") == IDENTITY_THIEF_DELAYED_RETURN_KIND
        ]
        self.assertEqual(len(pending), 1)

        # Official 2016-07-13 ruling: at beginning of next end step, exiled card returns
        # under its owner's control while Identity Thief is STILL a copy.
        ret_results = trigger_identity_thief_end_step_returns(engine)
        self.assertEqual(len(ret_results), 1)
        self.assertTrue(ret_results[0]["returned"])
        self.assertEqual(bear.zone, "battlefield")
        self.assertEqual(bear.controller, "B")
        self.assertIn("copy_overrides", thief.annotations)
        self.assertEqual(thief.annotations["copy_overrides"]["name"], self.bear_rec.name)

        # Cleanup ends the copy effect.
        cleanup_p2_b3_46_end_of_turn(engine.state)
        self.assertNotIn("copy_overrides", thief.annotations)
        self.assertNotIn(IDENTITY_THIEF_COPY_KEY, thief.annotations)

    def test_bind_p2_b3_46_effect_all_ops(self) -> None:
        engine = _build_engine(self.db, seed=10605)
        favor = _place_on_battlefield(
            engine,
            object_id="ff-b",
            ref="obj:ff-b",
            oracle_id=FAMILYS_FAVOR_ORACLE_ID,
            printed_name=FAMILYS_FAVOR_NAME,
            owner="A",
        )
        item = SimpleNamespace(
            controller="A",
            source_object_id=favor.object_id,
            context={"source_ref": favor.ref, "source_logical_object_id": favor.object_id},
        )
        for op in P2_B3_46_OPS:
            bound = bind_p2_b3_46_effect(engine, item, {"op": op, "p2_b3_46_version": 1})
            self.assertIsNotNone(bound)
            self.assertEqual(bound["_actor"], "A")
            self.assertEqual(bound["_source_object_id"], favor.object_id)
            self.assertEqual(bound["_source_ref"], favor.ref)


if __name__ == "__main__":
    unittest.main()
