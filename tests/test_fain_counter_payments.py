"""An arbitrary counter pays Fain's Treasure only from a controlled creature."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.activation.source_counter_choices import SOURCE_COUNTER_PAYMENT_FIELD, source_counter_payment_choices
from quorune.rules.activation_counter_cost import SourceCounterRemovalCost
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.selected_counter_costs import SELECTED_PERMANENT_COUNTER_COST_CAPABILITY
from scripts.build_test_database import build_fixture_database


class FainCounterPaymentsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fain-counter-payments.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fain-counter-payments-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Fain counter payment", [DeckEntry(commander, 1, "commander"),
                                                           DeckEntry("Plains", 30)], [commander])

    def test_original_compiles_with_the_existing_any_counter_payment_authority(self):
        record = self.db.lookup("Fain, the Broker", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = [node for node in ir.faces[0].nodes if SELECTED_PERMANENT_COUNTER_COST_CAPABILITY in node.capability_dependencies]
        self.assertEqual("Treasure Token", node.effects[0]["name"])
        from _quorune_rules_native import ActivationPriceCompiler

        with patch("_quorune_rules_native.ActivationPriceCompiler", wraps=ActivationPriceCompiler) as native:
            native.selected_any_counter_payer.return_value = None
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_live_tap_payment_screens_permanent_and_opposing_creature_and_removes_chosen_counter(self):
        game = self.session(62947500)
        source = self.add(game.engine, "Fain, the Broker", ref="fain-activation-source")
        own = self.add(game.engine, "Grizzly Bears", ref="fain-owned-creature")
        artifact = self.add(game.engine, "Sol Ring", ref="fain-owned-artifact")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="fain-foreign-creature")
        source.acquired_control_turn_count = -1
        own.counters.update({"+1/+1": 1, "charge": 1})
        artifact.counters["charge"] = 1
        foreign.counters["charge"] = 1
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        cost = SourceCounterRemovalCost(None, 1, 2)
        payments = source_counter_payment_choices(own, cost)
        charge, = [payment for payment in payments if payment.removals == (("charge", 1),)]
        artifact_payment, = source_counter_payment_choices(artifact, cost)
        foreign_payment, = source_counter_payment_choices(foreign, cost)
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offered, = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")
                    and SOURCE_COUNTER_PAYMENT_FIELD in row.get("choice_schema", {})]
        schema = offered["choice_schema"][SOURCE_COUNTER_PAYMENT_FIELD]
        self.assertEqual({payment.choice_id for payment in payments}, set(schema["legal_values"]))
        before = authoritative_state_hash(game.state)
        command = {"action_id": offered["id"], "pay": "auto", SOURCE_COUNTER_PAYMENT_FIELD: charge.choice_id}
        for actor, payment in (("A", artifact_payment), ("A", foreign_payment), ("B", charge)):
            refused = game.act("pilot:" + actor, {**command, SOURCE_COUNTER_PAYMENT_FIELD: payment.choice_id})
            self.assertFalse(refused.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(0, game.state.cards[own.object_id].counters.get("charge", 0))
        self.assertEqual(1, game.state.cards[own.object_id].counters["+1/+1"])
        for outside in (artifact, foreign):
            self.assertEqual(1, game.state.cards[outside.object_id].counters["charge"])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        token, = [card for card in game.state.cards.values() if card.is_token and card.controller == "A"]
        self.assertEqual(("Treasure Token", "battlefield"), (token.printed_name, token.zone))
        self.replay(game, load=True)
