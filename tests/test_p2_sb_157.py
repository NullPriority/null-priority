"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-157`` (``p2-b4-37``).

Covers 2 cards:
1. Predict (``72a7faa0-cb0c-4841-84f3-e340b19fe045``)
   - ``Choose a card name, then target player mills a card. If a card with the
     chosen name was milled this way, you draw two cards. Otherwise, you draw a
     card.``
2. Arahbo, Roar of the World (``66944a11-40a1-4f3a-9f83-52324e0edfef``)
   - ``Eminence — At the beginning of combat on your turn, if Arahbo is in the
     command zone or on the battlefield, another target Cat you control gets
     +3/+3 until end of turn.``
   - ``Whenever another Cat you control attacks, you may pay {1}{G}{W}. If you
     do, it gains trample and gets +X/+X until end of turn, where X is its
     power.``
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
from quorune.model import CardInstance, GameConfig
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_choices.p2_combat_triggers_02_choices import (
    ArahboAttackChoiceHandler,
    ArahboEminenceChoiceHandler,
    PredictChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_combat_triggers_07_runtime import (
    ARAHBO_ATTACK_CAPABILITY,
    ARAHBO_ATTACK_DECLINED_EVENT,
    ARAHBO_ATTACK_EVENT,
    ARAHBO_ATTACK_OP,
    ARAHBO_ATTACK_TEMPLATE_ID,
    ARAHBO_EMINENCE_CAPABILITY,
    ARAHBO_EMINENCE_EVENT,
    ARAHBO_EMINENCE_OP,
    ARAHBO_EMINENCE_TEMPLATE_ID,
    ARAHBO_NAME,
    ARAHBO_ORACLE_ID,
    P2_B4_37_INTENT_TYPES,
    P2_B4_37_OPS,
    PREDICT_CAPABILITY,
    PREDICT_EVENT,
    PREDICT_NAME,
    PREDICT_OP,
    PREDICT_ORACLE_ID,
    PREDICT_TEMPLATE_ID,
    ArahboAttackIntent,
    ArahboEminenceIntent,
    PredictIntent,
    arahbo_eminence_condition_met,
    arahbo_eot_bonus,
    bind_p2_b4_37_effect,
    cleanup_arahbo_eot_effects,
    execute_p2_b4_37_intent,
    legal_cats_for_arahbo_eminence,
)
from quorune.semantic_runtime.stack_effect_binding import (
    _bind_original_occurrence_result,
)


def _make_deck(name: str, commander: str, fillers: list[tuple[str, int]]) -> DeckDefinition:
    entries = [DeckEntry(name=commander, quantity=1, board="commander")]
    for card_name, qty in fillers:
        entries.append(DeckEntry(name=card_name, quantity=qty, board="mainboard"))
    return DeckDefinition(name=name, entries=tuple(entries), commanders=(commander,))


class TestP2Sb157(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _create_engine(self) -> CommanderEngine:
        d1 = _make_deck(
            "P1",
            ARAHBO_NAME,
            [
                ("Forest", 49),
                ("Plains", 48),
                ("Savannah Lions", 1),
                ("Grizzly Bears", 1),
            ],
        )
        d2 = _make_deck(
            "P2",
            "Talrand, Sky Summoner",
            [("Island", 98), (PREDICT_NAME, 1)],
        )
        return CommanderEngine.create(
            self.db,
            {"p1": d1, "p2": d2},
            first_player="p1",
            config=GameConfig(seed=157),
        )

    def _put_card(
        self,
        engine: CommanderEngine,
        *,
        owner: str,
        controller: str | None = None,
        zone: str,
        ref: str,
        object_id: str,
        name: str,
        annotations: dict | None = None,
    ) -> CardInstance:
        rec = self.db.lookup(name)
        assert rec is not None, f"Card not found in pinned DB: {name}"
        ctrl = controller or owner
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=rec.oracle_id,
            printed_name=rec.name,
            marked_damage=0,
            annotations=dict(annotations or {}),
            zone=zone,
            owner=owner,
            controller=ctrl,
        )
        engine.state.cards[object_id] = card
        engine.state.players[owner].zones.setdefault(zone, []).append(object_id)
        return card

    def test_wiring_and_registration_p2_sb_157(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_37.json"
        )
        raw_spec = json.loads(spec_path.read_text(encoding="utf-8"))
        for handler in raw_spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        handlers = load_p2_wire_spec_handlers()
        sources = {getattr(h, "source", "") for h in handlers}
        self.assertIn("p2_wire_specs.p2_b4_37:p2-b4-37-predict", sources)
        self.assertIn("p2_wire_specs.p2_b4_37:p2-b4-37-arahbo-roar-of-the-world", sources)

        predict_rec = self.db.lookup(PREDICT_NAME)
        self.assertEqual(predict_rec.oracle_id, PREDICT_ORACLE_ID)
        predict_ir = compile_oracle_card(predict_rec)
        predict_nodes = predict_ir.faces[0].nodes
        self.assertEqual(len(predict_nodes), 1)
        self.assertTrue(predict_nodes[0].lowerable)
        self.assertEqual(predict_nodes[0].template_id, PREDICT_TEMPLATE_ID)
        self.assertIn(PREDICT_CAPABILITY, predict_nodes[0].capability_dependencies)

        arahbo_rec = self.db.lookup(ARAHBO_NAME)
        self.assertEqual(arahbo_rec.oracle_id, ARAHBO_ORACLE_ID)
        arahbo_ir = compile_oracle_card(arahbo_rec)
        arahbo_nodes = arahbo_ir.faces[0].nodes
        self.assertEqual(len(arahbo_nodes), 2)
        self.assertTrue(arahbo_nodes[0].lowerable)
        self.assertEqual(arahbo_nodes[0].template_id, ARAHBO_EMINENCE_TEMPLATE_ID)
        self.assertIn(ARAHBO_EMINENCE_CAPABILITY, arahbo_nodes[0].capability_dependencies)
        self.assertTrue(arahbo_nodes[1].lowerable)
        self.assertEqual(arahbo_nodes[1].template_id, ARAHBO_ATTACK_TEMPLATE_ID)
        self.assertIn(ARAHBO_ATTACK_CAPABILITY, arahbo_nodes[1].capability_dependencies)

        reg = default_semantic_choice_registry()
        for op in P2_B4_37_OPS:
            self.assertIsNotNone(reg.handler_for_operation(op))
        for intent_cls in P2_B4_37_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_predict_match_draws_two_and_miss_draws_one_p2_sb_157(self) -> None:
        engine = self._create_engine()
        p2_hand_before = len(engine.state.players["p2"].zones["hand"])

        # Put a known card on top of p1's library.
        top_match = self._put_card(
            engine,
            owner="p1",
            zone="library",
            ref="obj:predict_top_1",
            object_id="oid_predict_top_1",
            name="Forest",
        )
        handler = PredictChoiceHandler()
        effect = {
            "op": PREDICT_OP,
            "p2_b4_37_version": 1,
            "_actor": "p2",
            "_source_ref": "obj:predict_src_1",
            "target_player": "p1",
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(effect, {"chosen_name": "   "}, engine)

        comp = handler.complete(effect, {"chosen_name": "forest"}, engine)
        intent = comp.intents[0]
        self.assertIsInstance(intent, PredictIntent)

        actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "p2")
        self.assertTrue(details["matched"])
        self.assertEqual(details["milled_ref"], top_match.ref)
        self.assertEqual(top_match.zone, "graveyard")
        self.assertEqual(details["cards_drawn"], 2)
        self.assertEqual(len(engine.state.players["p2"].zones["hand"]), p2_hand_before + 2)
        self.assertTrue(any(ev.code == PREDICT_EVENT for ev in engine.state.events))

        # Miss: name does not match top card -> draw 1.
        top_miss = self._put_card(
            engine,
            owner="p1",
            zone="library",
            ref="obj:predict_top_2",
            object_id="oid_predict_top_2",
            name="Plains",
        )
        p2_hand_mid = len(engine.state.players["p2"].zones["hand"])
        comp_miss = handler.complete(effect, {"chosen_name": "Island"}, engine)
        _, details_miss = execute_p2_b4_37_intent(engine, comp_miss.intents[0])
        self.assertFalse(details_miss["matched"])
        self.assertEqual(details_miss["milled_ref"], top_miss.ref)
        self.assertEqual(top_miss.zone, "graveyard")
        self.assertEqual(details_miss["cards_drawn"], 1)
        self.assertEqual(len(engine.state.players["p2"].zones["hand"]), p2_hand_mid + 1)

    def test_arahbo_eminence_from_command_and_battlefield_p2_sb_157(self) -> None:
        engine = self._create_engine()
        arahbo = self._put_card(
            engine,
            owner="p1",
            zone="command",
            ref="obj:arahbo_cmd",
            object_id="oid_arahbo_cmd",
            name=ARAHBO_NAME,
        )
        cat = self._put_card(
            engine,
            owner="p1",
            zone="battlefield",
            ref="obj:lion_1",
            object_id="oid_lion_1",
            name="Savannah Lions",
        )
        bear = self._put_card(
            engine,
            owner="p1",
            zone="battlefield",
            ref="obj:bear_1",
            object_id="oid_bear_1",
            name="Grizzly Bears",
        )

        self.assertTrue(arahbo_eminence_condition_met(engine, arahbo.ref))
        legal = legal_cats_for_arahbo_eminence(engine, "p1", arahbo.ref)
        self.assertEqual(legal, (cat.ref,))
        self.assertNotIn(bear.ref, legal)

        handler = ArahboEminenceChoiceHandler()
        effect = {
            "op": ARAHBO_EMINENCE_OP,
            "p2_b4_37_version": 1,
            "_actor": "p1",
            "_source_ref": arahbo.ref,
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(effect, {"target_ref": bear.ref}, engine)

        comp = handler.complete(effect, {"target_ref": cat.ref}, engine)
        intent = comp.intents[0]
        self.assertIsInstance(intent, ArahboEminenceIntent)

        actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(details["pumped"])
        p_delta, t_delta, kws = arahbo_eot_bonus(engine, cat)
        self.assertEqual((p_delta, t_delta, kws), (3, 3, ()))
        self.assertTrue(any(ev.code == ARAHBO_EMINENCE_EVENT for ev in engine.state.events))

        # Moving Arahbo to graveyard disables Eminence intervening-if (CR 603.4).
        arahbo.zone = "graveyard"
        self.assertFalse(arahbo_eminence_condition_met(engine, arahbo.ref))
        prep_off = handler.prepare(effect, engine)
        self.assertIsNone(prep_off.request)
        self.assertIsNotNone(prep_off.auto_continue)

        # Cleanup clears EOT pump.
        removed = cleanup_arahbo_eot_effects(engine)
        self.assertGreaterEqual(removed, 1)
        self.assertEqual(arahbo_eot_bonus(engine, cat), (0, 0, ()))

    def test_arahbo_attack_pay_doubles_power_and_grants_trample_p2_sb_157(self) -> None:
        engine = self._create_engine()
        arahbo = self._put_card(
            engine,
            owner="p1",
            zone="battlefield",
            ref="obj:arahbo_bf",
            object_id="oid_arahbo_bf",
            name=ARAHBO_NAME,
        )
        cat = self._put_card(
            engine,
            owner="p1",
            zone="battlefield",
            ref="obj:lion_atk",
            object_id="oid_lion_atk",
            name="Savannah Lions",
        )
        # Apply Eminence +3/+3 first -> Savannah Lions (2/1) is now 5/4 effective!
        execute_p2_b4_37_intent(
            engine,
            ArahboEminenceIntent(
                actor="p1",
                source_ref=arahbo.ref,
                target_ref=cat.ref,
                turn_sequence=1,
            ),
        )
        # Fund {1}{G}{W}.
        engine.state.players["p1"].mana_pool = {"G": 1, "W": 1, "C": 1}

        handler = ArahboAttackChoiceHandler()
        effect = {
            "op": ARAHBO_ATTACK_OP,
            "p2_b4_37_version": 1,
            "_actor": "p1",
            "_source_ref": arahbo.ref,
            "attacker_ref": cat.ref,
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)

        comp = handler.complete(effect, {"pay_mana": True}, engine)
        intent = comp.intents[0]
        self.assertIsInstance(intent, ArahboAttackIntent)

        actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(details["paid"])
        self.assertTrue(details["pumped"])
        self.assertEqual(details["x_power"], 5)
        self.assertEqual(sum(engine.state.players["p1"].mana_pool.values()), 0)

        p_delta, t_delta, kws = arahbo_eot_bonus(engine, cat)
        self.assertEqual(p_delta, 8)  # +3 from Eminence + +5 from attack trigger
        self.assertEqual(t_delta, 8)
        self.assertIn("trample", kws)
        self.assertTrue(any(ev.code == ARAHBO_ATTACK_EVENT for ev in engine.state.events))

        # Declining does not spend mana or pump.
        _, decl = execute_p2_b4_37_intent(
            engine,
            ArahboAttackIntent(
                actor="p1",
                source_ref=arahbo.ref,
                attacker_ref=cat.ref,
                pay_mana=False,
                mana_already_paid=False,
                turn_sequence=1,
            ),
        )
        self.assertFalse(decl["paid"])
        self.assertFalse(decl["pumped"])
        self.assertTrue(
            any(ev.code == ARAHBO_ATTACK_DECLINED_EVENT for ev in engine.state.events)
        )

    def test_stack_effect_binder_p2_sb_157(self) -> None:
        engine = self._create_engine()
        arahbo = self._put_card(
            engine,
            owner="p1",
            zone="battlefield",
            ref="obj:arahbo_bind",
            object_id="oid_arahbo_bind",
            name=ARAHBO_NAME,
        )
        item = SimpleNamespace(
            controller="p1",
            source_object_id=arahbo.object_id,
            card_object_id=None,
            targets=(),
            context={"attacker_ref": "obj:lion_bind", "pay_mana": True},
        )
        bound = bind_p2_b4_37_effect(
            engine,
            item,
            {"op": ARAHBO_ATTACK_OP, "p2_b4_37_version": 1},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], arahbo.ref)
        self.assertEqual(bound["attacker_ref"], "obj:lion_bind")
        self.assertTrue(bound["pay_mana"])

        _, bound_via_host = _bind_original_occurrence_result(
            engine,
            item,
            {"op": ARAHBO_EMINENCE_OP, "p2_b4_37_version": 1},
        )
        self.assertEqual(bound_via_host["_source_ref"], arahbo.ref)


if __name__ == "__main__":
    unittest.main()
