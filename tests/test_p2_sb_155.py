"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-155`` (``p2-b4-35``).

Covers 2 cards:
1. Wall of Stolen Identity (``92c58354-e106-402f-8348-6c7cdb67c6df``)
   - ``You may have this creature enter as a copy of any creature on the
     battlefield, except it's a Wall in addition to its other types and has
     defender. When you do, tap the copied creature and it doesn't untap during
     its controller's untap step for as long as you control this creature.``
2. Gyrus, Waker of Corpses (``2deae472-3cfe-4d7b-b9cf-a045f07a002e``)
   - ``Gyrus enters with a number of +1/+1 counters on it equal to the amount
     of mana spent to cast it.``
   - ``Whenever Gyrus attacks, you may exile target creature card with lesser
     power from your graveyard. If you do, create a token that's a copy of that
     card and that's tapped and attacking. Exile the token at end of combat.``
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    ObjectChoice,
    SemanticChoiceError,
)
from quorune.semantic_choices.static_control_08_choices import (
    GyrusAttackReanimateChoiceHandler,
    GyrusEtbCountersChoiceHandler,
    WallOfStolenIdentityChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.static_control_wall_gyrus_runtime import (
    GYRUS_ATTACK_CAPABILITY,
    GYRUS_ATTACK_EVENT,
    GYRUS_ATTACK_OP,
    GYRUS_ATTACK_TEMPLATE_ID,
    GYRUS_DELAYED_EXILE_STATS_KEY,
    GYRUS_END_OF_COMBAT_EXILE_EVENT,
    GYRUS_ETB_CAPABILITY,
    GYRUS_ETB_EVENT,
    GYRUS_ETB_OP,
    GYRUS_ETB_TEMPLATE_ID,
    GYRUS_NAME,
    GYRUS_ORACLE_ID,
    P2_B4_35_INTENT_TYPES,
    P2_B4_35_OPS,
    WALL_OF_STOLEN_IDENTITY_CAPABILITY,
    WALL_OF_STOLEN_IDENTITY_DECLINED_EVENT,
    WALL_OF_STOLEN_IDENTITY_EVENT,
    WALL_OF_STOLEN_IDENTITY_LOCK_STATS_KEY,
    WALL_OF_STOLEN_IDENTITY_NAME,
    WALL_OF_STOLEN_IDENTITY_OP,
    WALL_OF_STOLEN_IDENTITY_ORACLE_ID,
    WALL_OF_STOLEN_IDENTITY_TEMPLATE_ID,
    GyrusAttackReanimateIntent,
    GyrusEtbCountersIntent,
    WallOfStolenIdentityCloneIntent,
    bind_p2_b4_35_effect,
    card_prevented_from_untapping,
    cleanup_wall_of_stolen_identity_locks,
    execute_p2_b4_35_intent,
    legal_copy_targets_for_wall,
    legal_gyrus_graveyard_targets,
    resolve_gyrus_end_of_combat_exile,
    wall_of_stolen_identity_copied_profile,
)
from quorune.semantic_runtime.stack_effect_binding import (
    _bind_original_occurrence_result,
)
from session_fixture_support import make_deck as _make_deck
from tests.engine_card_fixture_support import place_zone_card


class TestP2Sb155(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _create_engine(self) -> CommanderEngine:
        d1 = _make_deck(
            "P1",
            GYRUS_NAME,
            [
                ("Forest", 97),
                (WALL_OF_STOLEN_IDENTITY_NAME, 1),
                ("Grizzly Bears", 1),
            ],
        )
        d2 = _make_deck(
            "P2",
            "Talrand, Sky Summoner",
            [("Island", 98), ("Llanowar Elves", 1)],
        )
        return CommanderEngine.create(
            self.db,
            {"p1": d1, "p2": d2},
            first_player="p1",
            config=GameConfig(seed=155),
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
        return place_zone_card(engine.state, card, seat=owner)

    def test_wiring_and_registration_p2_sb_155(self) -> None:
        # Wire spec loads cleanly with expected handlers & no forbidden keys.
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_35.json"
        )
        raw_spec = json.loads(spec_path.read_text(encoding="utf-8"))
        for handler in raw_spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        handlers = load_p2_wire_spec_handlers()
        sources = {getattr(h, "source", "") for h in handlers}
        self.assertIn(
            "p2_wire_specs.p2_b4_35:p2-b4-35-wall-of-stolen-identity",
            sources,
        )
        self.assertIn(
            "p2_wire_specs.p2_b4_35:p2-b4-35-gyrus-waker-of-corpses",
            sources,
        )

        # Compiled oracle IR wires all 3 nodes.
        wall_rec = self.db.lookup(WALL_OF_STOLEN_IDENTITY_NAME)
        self.assertEqual(wall_rec.oracle_id, WALL_OF_STOLEN_IDENTITY_ORACLE_ID)
        wall_ir = compile_oracle_card(wall_rec)
        wall_nodes = wall_ir.faces[0].nodes
        self.assertEqual(len(wall_nodes), 1)
        self.assertTrue(wall_nodes[0].lowerable)
        self.assertEqual(wall_nodes[0].template_id, WALL_OF_STOLEN_IDENTITY_TEMPLATE_ID)
        self.assertIn(WALL_OF_STOLEN_IDENTITY_CAPABILITY, wall_nodes[0].capability_dependencies)

        gyrus_rec = self.db.lookup(GYRUS_NAME)
        self.assertEqual(gyrus_rec.oracle_id, GYRUS_ORACLE_ID)
        gyrus_ir = compile_oracle_card(gyrus_rec)
        gyrus_nodes = gyrus_ir.faces[0].nodes
        self.assertEqual(len(gyrus_nodes), 2)
        from quorune.rules.capabilities import load_default_capability_registry
        from wire_assertion_support import dispatch_unclaimed_nodes

        self.assertTrue(gyrus_nodes[0].lowerable)
        self.assertEqual(gyrus_nodes[0].template_id, "dynamic-self-entry-counter-v1")
        registry = load_default_capability_registry()
        production = compile_oracle_card(gyrus_rec, capability_registry=registry, capability_profile="commander_review")
        entry = production.faces[0].nodes[0]
        self.assertTrue(entry.exact and entry.lowerable)
        self.assertEqual(entry.template_id, gyrus_nodes[0].template_id)
        self.assertEqual(
            set(entry.capability_dependencies),
            {"casting.payment.mana_unit_counts", "counter.producer.dynamic_self_entry"},
        )
        legacy = dispatch_unclaimed_nodes(gyrus_ir.faces[0], (0, 1), registry=None, profile="commander_review")
        self.assertTrue(legacy.nodes[0].lowerable)
        self.assertEqual(legacy.nodes[0].template_id, GYRUS_ETB_TEMPLATE_ID)
        self.assertIn(GYRUS_ETB_CAPABILITY, legacy.nodes[0].capability_dependencies)
        self.assertEqual(legacy.nodes[1].template_id, GYRUS_ATTACK_TEMPLATE_ID)
        self.assertIn(GYRUS_ATTACK_CAPABILITY, legacy.nodes[1].capability_dependencies)
        self.assertTrue(legacy.nodes[1].lowerable)
        self.assertFalse(gyrus_nodes[0].exact)
        self.assertTrue(gyrus_nodes[0].residual_ids)
        self.assertFalse(gyrus_nodes[1].exact)
        self.assertFalse(gyrus_nodes[1].lowerable)
        self.assertIsNone(gyrus_nodes[1].template_id)
        attack = production.faces[0].nodes[1]
        self.assertTrue(attack.lowerable)
        self.assertEqual(attack.template_id, GYRUS_ATTACK_TEMPLATE_ID)
        self.assertIn(GYRUS_ATTACK_CAPABILITY, attack.capability_dependencies)
        self.assertFalse(attack.exact)
        self.assertIn(
            "capability:missing:" + GYRUS_ATTACK_CAPABILITY,
            {b for r in production.material_residuals for b in r.blockers},
        )

        # Choice registry & creation intent registry contain all 3 handlers/intents.
        reg = default_semantic_choice_registry()
        for op in P2_B4_35_OPS:
            self.assertIsNotNone(reg.handler_for_operation(op))
        for intent_cls in P2_B4_35_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_wall_of_stolen_identity_copy_tap_and_lock_p2_sb_155(self) -> None:
        engine = self._create_engine()
        wall = self._put_card(
            engine,
            owner="p1",
            zone="battlefield",
            ref="obj:wall_1",
            object_id="oid_wall_1",
            name=WALL_OF_STOLEN_IDENTITY_NAME,
        )
        # Target creature with hexproof (Wall does NOT target!).
        target = self._put_card(
            engine,
            owner="p2",
            zone="battlefield",
            ref="obj:target_1",
            object_id="oid_target_1",
            name="Grizzly Bears",
            annotations={"keywords": ["hexproof"]},
        )
        target.tapped = False

        legal = legal_copy_targets_for_wall(engine, wall.ref)
        self.assertIn(target.ref, legal)
        self.assertNotIn(wall.ref, legal)

        handler = WallOfStolenIdentityChoiceHandler()
        effect = {
            "op": WALL_OF_STOLEN_IDENTITY_OP,
            "p2_b4_35_version": 1,
            "_actor": "p1",
            "_source_ref": wall.ref,
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)

        # Reject illegal target ref.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(effect, {"chosen_ref": "obj:nonexistent"}, engine)

        comp = handler.complete(effect, {"chosen_ref": target.ref}, engine)
        self.assertEqual(len(comp.intents), 1)
        intent = comp.intents[0]
        self.assertIsInstance(intent, WallOfStolenIdentityCloneIntent)

        actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(details["cloned"])
        self.assertTrue(target.tapped)

        profile = wall_of_stolen_identity_copied_profile(engine, wall.ref)
        self.assertIsNotNone(profile)
        self.assertEqual(profile["name"], "Grizzly Bears")
        self.assertIn("Wall", profile["type_line"])
        self.assertIn("defender", profile["keywords"])
        self.assertEqual(profile["power"], 2)
        self.assertEqual(profile["toughness"], 2)

        # Untap lock is active while p1 controls Wall on battlefield.
        self.assertTrue(card_prevented_from_untapping(engine, target))
        self.assertTrue(
            any(ev.code == WALL_OF_STOLEN_IDENTITY_EVENT for ev in engine.state.events)
        )

        # Control change breaks the untap lock immediately.
        wall.controller = "p2"
        self.assertFalse(card_prevented_from_untapping(engine, target))
        removed = cleanup_wall_of_stolen_identity_locks(engine)
        self.assertEqual(removed, 1)
        self.assertEqual(
            engine.state.players["p1"].stats.get(WALL_OF_STOLEN_IDENTITY_LOCK_STATS_KEY),
            [],
        )

    def test_wall_of_stolen_identity_decline_and_leave_bf_p2_sb_155(self) -> None:
        engine = self._create_engine()
        wall = self._put_card(
            engine,
            owner="p1",
            zone="battlefield",
            ref="obj:wall_2",
            object_id="oid_wall_2",
            name=WALL_OF_STOLEN_IDENTITY_NAME,
        )
        # No other creatures -> auto-continue without copying.
        handler = WallOfStolenIdentityChoiceHandler()
        prep = handler.prepare(
            {
                "op": WALL_OF_STOLEN_IDENTITY_OP,
                "p2_b4_35_version": 1,
                "_actor": "p1",
                "_source_ref": wall.ref,
            },
            engine,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        actor, details = execute_p2_b4_35_intent(engine, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertFalse(details["cloned"])
        self.assertTrue(
            any(ev.code == WALL_OF_STOLEN_IDENTITY_DECLINED_EVENT for ev in engine.state.events)
        )

        # Now add a creature, clone it, then move Wall off the battlefield (CR 400.7).
        target = self._put_card(
            engine,
            owner="p2",
            zone="battlefield",
            ref="obj:target_2",
            object_id="oid_target_2",
            name="Llanowar Elves",
        )
        execute_p2_b4_35_intent(
            engine,
            WallOfStolenIdentityCloneIntent(
                actor="p1",
                source_ref=wall.ref,
                chosen_ref=target.ref,
                turn_sequence=1,
            ),
        )
        self.assertTrue(card_prevented_from_untapping(engine, target))
        wall.zone = "graveyard"
        self.assertFalse(card_prevented_from_untapping(engine, target))

    def test_gyrus_etb_counters_mana_spent_p2_sb_155(self) -> None:
        engine = self._create_engine()
        gyrus = self._put_card(
            engine,
            owner="p1",
            zone="battlefield",
            ref="obj:gyrus_1",
            object_id="oid_gyrus_1",
            name=GYRUS_NAME,
            annotations={"mana_spent_to_cast": 5},
        )
        handler = GyrusEtbCountersChoiceHandler()
        prep = handler.prepare(
            {
                "op": GYRUS_ETB_OP,
                "p2_b4_35_version": 1,
                "_actor": "p1",
                "_source_ref": gyrus.ref,
            },
            engine,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        intent = prep.preparation_intents[0]
        self.assertIsInstance(intent, GyrusEtbCountersIntent)
        self.assertEqual(intent.mana_spent, 5)

        actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(details["counters_added"], 5)
        self.assertEqual(gyrus.counters.get("+1/+1"), 5)
        self.assertTrue(any(ev.code == GYRUS_ETB_EVENT for ev in engine.state.events))

        # Put onto battlefield without casting -> 0 counters.
        gyrus_free = self._put_card(
            engine,
            owner="p1",
            zone="battlefield",
            ref="obj:gyrus_free",
            object_id="oid_gyrus_free",
            name=GYRUS_NAME,
        )
        prep_free = handler.prepare(
            {
                "op": GYRUS_ETB_OP,
                "p2_b4_35_version": 1,
                "_actor": "p1",
                "_source_ref": gyrus_free.ref,
            },
            engine,
        )
        _, details_free = execute_p2_b4_35_intent(engine, prep_free.preparation_intents[0])
        self.assertEqual(details_free["counters_added"], 0)
        self.assertEqual(gyrus_free.counters.get("+1/+1", 0), 0)

    def test_gyrus_attack_reanimate_and_end_of_combat_exile_p2_sb_155(self) -> None:
        engine = self._create_engine()
        gyrus = self._put_card(
            engine,
            owner="p1",
            zone="battlefield",
            ref="obj:gyrus_2",
            object_id="oid_gyrus_2",
            name=GYRUS_NAME,
        )
        gyrus.counters["+1/+1"] = 3  # effective power = 3

        # Legal: Llanowar Elves (1/1 < 3) in p1 graveyard.
        elves = self._put_card(
            engine,
            owner="p1",
            zone="graveyard",
            ref="obj:elves_gy",
            object_id="oid_elves_gy",
            name="Llanowar Elves",
        )
        # Illegal: Grizzly Bears (2/2 < 3 IS legal, let's check both!)
        bears = self._put_card(
            engine,
            owner="p1",
            zone="graveyard",
            ref="obj:bears_gy",
            object_id="oid_bears_gy",
            name="Grizzly Bears",
        )
        # Illegal: Forest (land, not creature).
        land = self._put_card(
            engine,
            owner="p1",
            zone="graveyard",
            ref="obj:forest_gy",
            object_id="oid_forest_gy",
            name="Forest",
        )
        # Illegal: opponent graveyard creature.
        opp_elves = self._put_card(
            engine,
            owner="p2",
            zone="graveyard",
            ref="obj:opp_elves_gy",
            object_id="oid_opp_elves_gy",
            name="Llanowar Elves",
        )

        legal = legal_gyrus_graveyard_targets(engine, "p1", gyrus.ref)
        self.assertIn(elves.ref, legal)
        self.assertIn(bears.ref, legal)
        self.assertNotIn(land.ref, legal)
        self.assertNotIn(opp_elves.ref, legal)

        handler = GyrusAttackReanimateChoiceHandler()
        effect = {
            "op": GYRUS_ATTACK_OP,
            "p2_b4_35_version": 1,
            "_actor": "p1",
            "_source_ref": gyrus.ref,
            "defending_player": "p2",
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)

        # Reject illegal target.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(effect, {"target_ref": opp_elves.ref}, engine)

        comp = handler.complete(effect, {"target_ref": elves.ref}, engine)
        intent = comp.intents[0]
        self.assertIsInstance(intent, GyrusAttackReanimateIntent)

        actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(details["reanimated"])
        self.assertEqual(elves.zone, "exile")

        token_oid = details["token_object_id"]
        token = engine.state.cards[token_oid]
        self.assertEqual(token.zone, "battlefield")
        self.assertTrue(token.tapped)
        self.assertTrue(token.annotations.get("attacking"))
        self.assertEqual(token.annotations.get("defending_player"), "p2")
        self.assertEqual(token.printed_name, "Llanowar Elves")
        self.assertTrue(any(ev.code == GYRUS_ATTACK_EVENT for ev in engine.state.events))

        # Delayed trigger rider is registered.
        riders = engine.state.players["p1"].stats.get(GYRUS_DELAYED_EXILE_STATS_KEY)
        self.assertEqual(len(riders), 1)
        self.assertEqual(riders[0]["token_object_id"], token_oid)

        # End of combat exiles the token and clears the rider.
        exiled_refs = resolve_gyrus_end_of_combat_exile(engine, controller="p1")
        self.assertEqual(exiled_refs, [details["token_ref"]])
        self.assertEqual(token.zone, "exile")
        self.assertEqual(
            engine.state.players["p1"].stats.get(GYRUS_DELAYED_EXILE_STATS_KEY),
            [],
        )
        self.assertTrue(
            any(ev.code == GYRUS_END_OF_COMBAT_EXILE_EVENT for ev in engine.state.events)
        )

    def test_stack_effect_binder_p2_sb_155(self) -> None:
        engine = self._create_engine()
        gyrus = self._put_card(
            engine,
            owner="p1",
            zone="battlefield",
            ref="obj:gyrus_bind",
            object_id="oid_gyrus_bind",
            name=GYRUS_NAME,
        )
        item = SimpleNamespace(
            controller="p1",
            source_object_id=gyrus.object_id,
            card_object_id=None,
            context={"x_value": 2, "defending_player": "p2"},
        )
        raw_etb = {"op": GYRUS_ETB_OP, "p2_b4_35_version": 1}
        bound_etb = bind_p2_b4_35_effect(engine, item, raw_etb)
        self.assertIsNotNone(bound_etb)
        self.assertEqual(bound_etb["_actor"], "p1")
        self.assertEqual(bound_etb["_source_ref"], gyrus.ref)
        self.assertEqual(bound_etb["mana_spent"], 5)

        _, bound_via_host = _bind_original_occurrence_result(
            engine,
            item,
            {"op": GYRUS_ATTACK_OP, "p2_b4_35_version": 1},
        )
        self.assertEqual(bound_via_host["_source_ref"], gyrus.ref)
        self.assertEqual(bound_via_host["defending_player"], "p2")


if __name__ == "__main__":
    unittest.main()
