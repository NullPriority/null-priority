from __future__ import annotations

"""CR 117.1b, 301.5, 603.3a, 608.2h and 702.6a.

The current controller may Equip with priority during an opponent's turn.
Target, price and reconfigure restrictions remain. The controller-upkeep
trigger counts current Equipment attached to its source at resolution. The
pinned Kemba ruling uses the count immediately before the source left. An
attached Equipment with a foreign controller counts, but an Aura does not.
"""

from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from quorune.attachments import attach_objects
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.query_effect_amount_model import (
    SOURCE_EQUIPMENT_COUNT_CAPABILITY, SOURCE_EQUIPMENT_COUNT_QUANTITY,
    PublicQueryAmountSpec,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.source_equipment_quantity import SOURCE_EQUIPMENT_CONTEXT
from quorune.semantic_runtime.action_permissions import ANY_TURN_EQUIP_INSTANT_CAPABILITY
from scripts.build_test_database import build_fixture_database
import test_bound_effect_programs as compiler_fixture
import test_compiled_reviewed_trigger_consumers as runtime_fixture
import test_life_gain_prohibitions as private_fixture
import test_source_attack_alone as stack_fixture


class SourceEquipmentQuantityTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = runtime_fixture.CompiledReviewedTriggerConsumerTests.session
    add = runtime_fixture.CompiledReviewedTriggerConsumerTests.add
    prepare = runtime_fixture.CompiledReviewedTriggerConsumerTests.prepare
    checkpoint = runtime_fixture.CompiledReviewedTriggerConsumerTests.checkpoint
    priority = runtime_fixture.CompiledReviewedTriggerConsumerTests.priority
    actions = runtime_fixture.CompiledReviewedTriggerConsumerTests.actions
    binding = runtime_fixture.CompiledReviewedTriggerConsumerTests.binding
    reject = runtime_fixture.CompiledReviewedTriggerConsumerTests.reject
    settle = runtime_fixture.CompiledReviewedTriggerConsumerTests.settle
    replay = runtime_fixture.CompiledReviewedTriggerConsumerTests.replay
    cast = runtime_fixture.CompiledReviewedTriggerConsumerTests.cast
    advance = runtime_fixture.CompiledReviewedTriggerConsumerTests.advance
    resolve_top = stack_fixture.SourceAttackAloneNativeTests.resolve_top
    private_replay = private_fixture.LifeGainProhibitionRuntimeTests.private_replay

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "source-equipment-quantity.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/source-equipment-quantity-cards.json",
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Source Equipment quantity", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def compile(self, card):
        return compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")

    def test_original_equip_permission_and_upkeep_amount_compile_exactly(self):
        for name, capability in (
            ("Leonin Shikari", ANY_TURN_EQUIP_INSTANT_CAPABILITY),
            ("Kemba, Kha Regent", SOURCE_EQUIPMENT_COUNT_CAPABILITY),
        ):
            with self.subTest(name=name):
                ir = self.compile(self.db.lookup(name))
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertIn(capability, node.capability_dependencies)
        node, = self.compile(self.db.lookup("Kemba, Kha Regent")).faces[0].nodes
        self.assertEqual("step.begin", node.event)
        self.assertEqual("create_token", node.effects[0]["op"])
        self.assertEqual(
            SOURCE_EQUIPMENT_COUNT_QUANTITY,
            PublicQueryAmountSpec.from_dict(node.effects[0]["quantity"]).quantity,
        )

    def test_timing_and_equipment_count_grammar_boundaries(self):
        for text in (
            "You may activate reconfigure abilities any time you could cast an instant.",
            "You may activate equip abilities of an opponent's Equipment any time you could cast an instant.",
            "At the beginning of your upkeep, create a 2/2 white Cat creature token for each Equipment attached to another creature.",
        ):
            with self.subTest(text=text):
                self.assertNotEqual("exact", self.compile(compiler_fixture.record(text, "Creature — Cat")).status)
        amount = PublicQueryAmountSpec(SOURCE_EQUIPMENT_COUNT_QUANTITY).to_dict()
        for mutation in ({"coefficient": -1}, {"schema_version": True}):
            with self.assertRaises(ValueError):
                PublicQueryAmountSpec.from_dict({**amount, **mutation})

    def _action(self, session, source, seat="A"):
        prefix = "activate:" + source.ref + ":"
        return next((row for row in self.actions(session, seat) if row["id"].startswith(prefix)), None)

    def _activate(self, session, source, seat="A", target=None):
        self.priority(session, seat)
        offer = self._action(session, source, seat)
        self.assertIsNotNone(offer, source.printed_name)
        command = {"action_id": offer["id"], "pay": "auto"}
        if target is not None:
            command["targets"] = [target.ref]
        result = session.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def _equip_response(self, seed):
        session = self.session(seed)
        shikari = self.add(session.engine, "Leonin Shikari")
        sword = self.add(session.engine, "Short Sword")
        rabbit = self.add(session.engine, "Rabbit Battery")
        own = self.add(session.engine, "Generic Bound Body")
        foreign = self.add(session.engine, "Generic Bound Body", seat="D", ref="other-defending-body")
        foreign_sword = self.add(session.engine, "Short Sword", seat="B", ref="foreign-response-sword")
        response = self.add(session.engine, "Unsummon", seat="B", zone="hand")
        private = self.add(session.engine, "Generic Bound Growth", seat="C", zone="hand")
        self.prepare(session, active="B", mana={})
        session.state.players["A"].mana_pool.update(C=1, R=1)
        session.state.players["B"].mana_pool.update(C=1, U=1)
        self.checkpoint(session)
        self.assertTrue(self.binding(session, shikari)["strict_capability_ready"])
        self.cast(session, response, [foreign.ref], seat="B")
        self.priority(session, "A")
        return session, sword, rabbit, own, foreign, foreign_sword, private

    def test_shikari_offturn_priority_uses_controller_cost_and_target_with_replay(self):
        session, sword, rabbit, own, foreign, foreign_sword, private = self._equip_response(968_110)
        self.assertEqual("B", session.state.active_player)
        self.assertEqual(1, len(session.state.stack))
        offer = self._action(session, sword)
        self.assertIsNotNone(offer)
        self.assertIsNone(self._action(session, rabbit))
        self.assertIsNone(self._action(session, foreign_sword))
        command = {"action_id": offer["id"], "targets": [own.ref], "pay": "auto"}
        self.reject(session, command, seat="D")
        self.reject(session, {**command, "targets": [foreign.ref]})
        self.reject(session, {**command, "equip_payment": "zero"})
        self._activate(session, sword, target=own)
        self.assertEqual(2, len(session.state.stack))
        # The generic equip price may spend either available mana type.
        self.assertEqual(1, sum(session.state.players["A"].mana_pool.values()))
        session = self.replay(session, load=True)
        self.assertIsNone(self.settle(session))
        self.assertEqual(own.object_id, session.state.cards[sword.object_id].attached_to)
        self.assertEqual("hand", session.state.cards[foreign.object_id].zone)
        self.private_replay(session, private)

    def test_withdrawing_native_equip_timing_changes_offturn_offer(self):
        session, sword, *_ = self._equip_response(968_111)
        self.assertIsNotNone(self._action(session, sword))
        declined = SimpleNamespace(ActivationPriceCompiler=SimpleNamespace(equip_instant_timing=lambda *_: False))
        with patch("quorune.rules.activation.equip_permissions.native", declined):
            session, sword, *_ = self._equip_response(968_112)
            self.assertIsNone(self._action(session, sword))

    def _attach(self, session, attachment, subject):
        attach_objects(session.state.cards, attachment, subject, source_timestamp=attachment.zone_timestamp)

    def _upkeep_response(self, seed, *, departure=False, zero=False):
        session = self.session(seed)
        kemba = self.add(session.engine, "Kemba, Kha Regent")
        self.add(session.engine, "Kemba, Kha Regent", seat="B", ref="opponent-upkeep-source")
        shikari = self.add(session.engine, "Leonin Shikari")
        private = self.add(session.engine, "Generic Bound Growth", seat="C", zone="hand")
        if not zero:
            sword = self.add(session.engine, "Short Sword")
            self._attach(session, sword, shikari)
            mana = self.add(session.engine, "Generic Bound Plains")
            aura = self.add(session.engine, "Rancor")
            self._attach(session, aura, kemba)
        if departure:
            foreign = self.add(session.engine, "Short Sword", seat="B", ref="foreign-attached-sword")
            self._attach(session, foreign, kemba)
            island = self.add(session.engine, "Island", seat="B")
            bounce = self.add(session.engine, "Unsummon", seat="B", zone="hand")
        self.prepare(session, active="D", mana={})
        self.checkpoint(session)
        self.assertTrue(self.binding(session, kemba)["strict_capability_ready"])
        self.advance(session, lambda s: s.state.active_player == "A" and s.state.step == "upkeep"
                     and any(item.source_object_id == kemba.object_id for item in s.state.stack))
        self.assertEqual([kemba.object_id], [item.source_object_id for item in session.state.stack])
        self.assertIsNone(self._departure_count(session))
        if not zero:
            self._activate(session, mana)
            self._activate(session, sword, target=kemba)
            self.resolve_top(session)
        if departure:
            self._activate(session, island, seat="B")
            self.cast(session, bounce, [kemba.ref], seat="B")
            self.resolve_top(session)
            self.assertEqual("hand", session.state.cards[kemba.object_id].zone)
            self.assertIsNone(session.state.cards[foreign.object_id].attached_to)
        return session, private

    def _departure_count(self, session):
        item, = (item for item in session.state.stack if SOURCE_EQUIPMENT_CONTEXT in item.context)
        return item.context[SOURCE_EQUIPMENT_CONTEXT]["last_known"]

    def _cats(self, session, expected):
        tokens = [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(expected, len(tokens))
        for token in tokens:
            self.assertEqual("A", token.controller)
            effective = session.engine._effective_card_data(token)
            self.assertEqual({"W"}, set(effective["colors"]))
            self.assertEqual({"cat"}, session.engine._type_parts(effective["type_line"])[1])
            self.assertEqual((2, 2), tuple(session.engine._numeric_stat(token.object_id, stat)
                                          for stat in ("power", "toughness")))

    def test_kemba_counts_current_equipment_or_departure_for_locked_controller(self):
        for index, (departure, zero, total) in enumerate(((False, True, 0), (False, False, 1), (True, False, 2))):
            with self.subTest(departure=departure, zero=zero):
                session, private = self._upkeep_response(968_120 + index, departure=departure, zero=zero)
                if departure:
                    self.assertEqual(2, self._departure_count(session))
                session = self.replay(session, load=True)
                self.assertIsNone(self.settle(session))
                self._cats(session, total)
                self.private_replay(session, private)

    def test_withdrawing_native_equipment_quantity_changes_departure_result(self):
        session, _ = self._upkeep_response(968_123, departure=True)
        self.assertEqual(2, self._departure_count(session))
        removed = SimpleNamespace(native_source_equipment_count=lambda *_: 0)
        with patch("quorune.rules.source_equipment_quantity.native", removed):
            session, _ = self._upkeep_response(968_124, departure=True)
            self.assertEqual(0, self._departure_count(session))
