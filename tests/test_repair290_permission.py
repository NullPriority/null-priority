import unittest
from unittest.mock import patch
from types import SimpleNamespace

from tests import test_suspend_rules as suspend
from tests import test_fixed_zone_cast_lifecycles as zone
from quorune.cast_lifecycles import compile_fixed_cast_lifecycle
from quorune.rules import staged_cast_lifecycles as staged
import json
from quorune.cast_lifecycles import was_foretold
from quorune.errors import GameRuleError
from quorune.model import StackItem


class PermissionTests(unittest.TestCase):
    def fixture(self, cls):
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        return cls()

    def test_suspend(self):
        fx = self.fixture(suspend.SuspendRuntimeTests)
        session = fx.session(290062, players=4)
        engine = session.engine
        card = fx.add_card(session, name="Suspend Bolt Fixture", ref="BOLT")
        engine.state.players["A"].mana_pool.update({"R": 1})
        fx.prepare_priority(session, active="B")
        action = fx.suspend_action(session, card)
        with patch("quorune.rules.cross_zone_characteristics.prospective_cross_zone_spell_type_line",
                   return_value="Land Creature"):
            before = suspend.authoritative_state_hash(session.state)
            self.assertIsNone(suspend.build_suspend_offer(engine, "A", card))
            with self.assertRaises(suspend.GameRuleError):
                suspend.commit_suspend(engine, seat="A", response={
                    "card": card.ref, "ability": action["ability"]})
            self.assertEqual(before, suspend.authoritative_state_hash(session.state))
        self.assertIsNotNone(suspend.build_suspend_offer(engine, "A", card))

    def test_repair290_permission_PermissionTests_plot(self):
        fx = self.fixture(zone.FixedZoneCastLifecycleRuntimeTests)
        session = fx.session(290170, players=3)
        engine = session.engine
        card = fx.add_card(session, name="Plot Lifecycle Fixture", ref="PL", zone="graveyard")
        engine.state.players["A"].mana_pool.update({"C": 2, "R": 1})
        fx.prepare_main(session)
        grant = staged.PlotOrigin("A", card.logical_object_id, card.zone,
                                  engine.state.turn_sequence, "fixture")
        original = staged.compiled_fixed_cast_lifecycle_specs
        specs = staged.compiled_fixed_cast_lifecycle_specs(engine, card)
        line = "Foretell {4}"
        other = compile_fixed_cast_lifecycle(material_line=line, oracle_line=line, line_index=2)
        with patch.object(type(engine.turn_priority), "plot_origins", create=True, return_value=(grant,)), \
                patch.object(staged, "compiled_fixed_cast_lifecycle_specs",
                             side_effect=lambda h, c: (*specs, other) if c is card else original(h, c)):
            fx.prepare_main(session)
            action = fx.action(engine, card=card, action="stage_cast_lifecycle")
            result = session.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual("exile", card.zone)

    def test_escape(self):
        from quorune.cast_lifecycles import (
            FIXED_CAST_LIFECYCLE_CONTEXT_FIELD, FIXED_CAST_LIFECYCLE_STACK_ANNOTATION,
        )
        from quorune.entry_counter_model import (
            DynamicEntryCounterAmountSpec, DynamicEntryCounterCalculation,
            DynamicEntryCounterValueSource,
        )
        from quorune.entry_counters import dynamic_entry_counter_amount

        line = "Escape\u2014{5}{G}{G}, Exile four other cards from your graveyard."
        spec = compile_fixed_cast_lifecycle(material_line=line, oracle_line=line, line_index=0)
        card = SimpleNamespace(object_id="entry", zone="stack",
                               annotations={FIXED_CAST_LIFECYCLE_STACK_ANNOTATION: spec.to_dict()})
        item = SimpleNamespace(kind="spell", card_object_id="entry", context={"cast_origin": "graveyard"})
        host = SimpleNamespace(state=SimpleNamespace(stack=[item]))
        amount = DynamicEntryCounterAmountSpec(DynamicEntryCounterValueSource.ESCAPED,
            DynamicEntryCounterCalculation.FIXED_IF_AT_LEAST, coefficient=3, minimum=1)
        with self.assertRaisesRegex(ValueError, "designation"):
            dynamic_entry_counter_amount(host, card=card, destination_controller="B", amount_spec=amount)
        item.context[FIXED_CAST_LIFECYCLE_CONTEXT_FIELD] = spec.to_dict()
        self.assertEqual(3, dynamic_entry_counter_amount(
            host, card=card, destination_controller="B", amount_spec=amount))


class TestRepair290Permission(unittest.TestCase):
    def test_original_spell_history(self):
        item = StackItem("s", "ref", "spell", "A", "Spell", card_object_id="card")
        self.assertFalse(was_foretold(item))
        item.context["was_foretold"] = 1
        self.assertFalse(was_foretold(item))
        item.context["was_foretold"] = True
        self.assertTrue(was_foretold(item))
        item.kind = "spell_copy"
        self.assertFalse(was_foretold(item))

    def test_paid_special_actions_separate_mana_results_from_the_current_card(self):
        from quorune.rules.special_action_journal import special_action_zone_selections

        journal = {
            "life.mana:payment:land:0:0": ["life"],
            "damage.mana:payment:artifact:1": ["prevent"],
            "zone.change:42:7:card:01": ["exile", "redirect"],
        }
        response = {"_mana_payment_id": "payment", "_mana_replacement_selections": journal}
        before = json.dumps(response, sort_keys=True)
        self.assertEqual(
            ("exile", "redirect"), special_action_zone_selections(response, card_ref="card:01"),
        )
        self.assertEqual(before, json.dumps(response, sort_keys=True))
        for key in (
            "zone.change:42:7:01", "zone.change:42:7:other:card:01",
            "zone.change:042:7:card:01", "zone.change:42:-1:card:01",
            "zone.change:bad:7:card:01", "zone.change:42:７:card:01",
        ):
            with self.subTest(event=key), self.assertRaises(GameRuleError):
                special_action_zone_selections(
                    {"_mana_replacement_selections": {key: ["x"]}}, card_ref="card:01",
                )
        with self.assertRaises(GameRuleError):
            special_action_zone_selections({**response, "_mana_payment_id": "other"}, card_ref="card:01")
        del journal["zone.change:42:7:card:01"]
        self.assertEqual((), special_action_zone_selections(response, card_ref="card:01"))
