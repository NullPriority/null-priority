"""CR 107.1, 107.1b and 107.2 at declaration and continuation boundaries."""
from copy import deepcopy
import json
from types import SimpleNamespace as Row
import unittest
from unittest.mock import patch

from quorune.activation_x import chosen_activation_x
from quorune.characteristic_evaluation import _printed_stat
from quorune.current_life_effect_amount_model import CurrentLifeEffectAmountSpec
from quorune.query_effect_amount_model import PublicQueryAmountError
from quorune.rules.casting_additional_costs import AdditionalCostError, announced_cost_x
from quorune.rules.current_life_effect_amounts import resolve_current_life_effect_amount


class NumberBoundaryTests(unittest.TestCase):
    def test_unknown_printed_operand_and_invalid_player_input_are_distinct(self):
        # Only an undetermined characteristic gets zero in this calculation.
        for printed, expected in (("*", 0), ("*+2", 2), ("2+*", 2), ("*-2", -2), ("-3+*+2", -1)):
            with self.subTest(printed=printed):
                self.assertEqual(expected, _printed_stat(printed))
        self.assertIsNone(_printed_stat("not a characteristic"))
        ability = Row(chooses_activation_x=True, announced_x_minimum=0)
        for wire in ('true', 'false', '2.0', '2.5', '-1', '"*"', '"*+2"', '"2"', '[]', '{}'):
            response = json.loads('{"x":' + wire + '}')
            before = deepcopy(response)
            with self.subTest(wire=wire):
                with self.assertRaises(ValueError):
                    chosen_activation_x(ability, response)
                with self.assertRaises(AdditionalCostError):
                    announced_cost_x(response["x"])
                self.assertEqual(before, response)
        for number in (2, 2**130 + 1):
            response = json.loads(json.dumps({"x": number}))
            self.assertEqual(number, chosen_activation_x(ability, response))
            self.assertEqual(number, announced_cost_x(response["x"]))

    def test_null_life_cache_cannot_be_rebound_to_a_new_total(self):
        host = Row(state=Row(players={"A": Row(life=17)}))
        wire = CurrentLifeEffectAmountSpec("shared").to_dict()
        for cache in (None, False, [], 0, {"shared": None}, {"shared": {
                "schema_version": 1, "controller": "A", "value": 2.0}}):
            context = {"declared_current_life_amounts": cache}
            before = deepcopy(context)
            item = Row(controller="A", ref="spell", context=context)
            with self.subTest(cache=cache), self.assertRaises(PublicQueryAmountError):
                resolve_current_life_effect_amount(host, wire, item)
            self.assertEqual(before, context)

    def test_invalid_fresh_magnitude_cannot_poison_a_continuation(self):
        item = Row(controller="B", ref="spell", context={"other": 7})
        wire = CurrentLifeEffectAmountSpec("shared", coefficient=-1).to_dict()
        for invalid in (False, 2.0, 2.5, "4", None, -2):
            with self.subTest(invalid=invalid), patch(
                "quorune.rules.current_life_effect_amounts.current_modifier_quantity",
                return_value=invalid,
            ), self.assertRaises(PublicQueryAmountError):
                resolve_current_life_effect_amount(None, wire, item)
            self.assertEqual({"other": 7}, item.context)

    def test_signed_siblings_share_only_the_locked_public_magnitude(self):
        total = 2**131 + 5
        players = {"A": Row(life=-2), "B": Row(life=total), "C": Row(life=13)}
        host = Row(state=Row(players=players))
        item = Row(controller="B", ref="spell", context={})
        wire = CurrentLifeEffectAmountSpec("shared", coefficient=-1).to_dict()
        self.assertEqual(-total, resolve_current_life_effect_amount(host, wire, item))
        self.assertEqual({"declared_current_life_amounts": {"shared": {
            "schema_version": 1, "controller": "B", "value": total,
        }}}, item.context)
        saved = json.dumps(item.context, sort_keys=True)
        players["B"].life = -5
        item.context = json.loads(saved)
        self.assertEqual(total, resolve_current_life_effect_amount(host, wire | {"coefficient": 1}, item))
        item.controller = "C"
        with self.assertRaises(PublicQueryAmountError):
            resolve_current_life_effect_amount(host, wire, item)
        self.assertEqual(saved, json.dumps(item.context, sort_keys=True))
        item.controller = "A"
        self.assertEqual(0, resolve_current_life_effect_amount(host, wire | {"binding_id": "new"}, item))


class NativeScalarDeclarationTests(unittest.TestCase):
    @staticmethod
    def fixture(power):
        from test_scalar_effect_amounts import ScalarEffectAmountValueTests
        from quorune.scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec

        host, item, _, data, _ = ScalarEffectAmountValueTests().host_and_item(power)
        spec = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, characteristic="power", binding_id="x")
        return host, item, data, spec.to_dict()

    def test_null_rows_never_recapture_after_a_change_of_power(self):
        from quorune.scalar_effect_amounts import resolve_scalar_effect_amount

        host, item, data, wire = self.fixture(5)
        self.assertEqual(5, resolve_scalar_effect_amount(host, wire, item))
        data["power"] = "9"
        key = "declared_scalar_amounts"
        saved = json.loads(json.dumps(item.context))
        previous = saved[key]["x"]
        for invalid in (None, [], {"x": None}, {"x": False}, {"x": previous | {"value": True}},
                        {"x": previous | {"value": 5.0}}, {"x": previous | {"value": -1}}):
            item.context = deepcopy(saved | {key: invalid})
            before = deepcopy(item.context)
            with self.subTest(cache=invalid), self.assertRaises(PublicQueryAmountError):
                resolve_scalar_effect_amount(host, wire, item)
            self.assertEqual(before, item.context)
        item.context = saved
        self.assertEqual(5, resolve_scalar_effect_amount(host, wire, item))
        self.assertEqual(9, resolve_scalar_effect_amount(host, wire | {"binding_id": "next"}, item))

    def test_failed_first_read_leaves_no_empty_declaration_then_retry_freezes_zero(self):
        from quorune.scalar_effect_amounts import resolve_scalar_effect_amount

        host, item, data, wire = self.fixture(3)
        data["power"] = "*"
        before = deepcopy(item.context)
        with self.assertRaises(PublicQueryAmountError):
            resolve_scalar_effect_amount(host, wire, item)
        self.assertEqual(before, item.context)
        data["power"] = "-2"
        self.assertEqual(0, resolve_scalar_effect_amount(host, wire, item))
        self.assertEqual(0, item.context["declared_scalar_amounts"]["x"]["value"])
        data["power"] = "4"
        item.context = json.loads(json.dumps(item.context))
        self.assertEqual(0, resolve_scalar_effect_amount(host, wire, item))
        self.assertEqual(-4, resolve_scalar_effect_amount(
            host, wire | {"binding_id": None, "coefficient": -1}, item,
        ))

    def test_cached_cast_magnitude_must_match_exact_committed_number(self):
        from test_cast_spell_mana_values import cast_amount, cast_item
        from quorune.scalar_effect_amounts import resolve_scalar_effect_amount
        from quorune.semantic_runtime.context import SemanticNodeError
        from quorune.semantic_runtime.values import resolve_semantic_value

        item = cast_item(mana_value=1.0)
        wire = cast_amount(binding_id="cast", coefficient=2).to_dict()
        # The historical cast event has a float field. Its normalized
        # integer magnitude must remain distinct from the signed result.
        self.assertEqual(2, resolve_scalar_effect_amount(None, wire, item))
        saved = json.dumps(item.context)
        for field, changed in (("value", 2), ("value", 0), ("identity", True), ("identity", 1.0)):
            item.context = json.loads(saved)
            record = item.context["declared_scalar_amounts"]["cast"]
            self.assertIs(type(record["identity"]["cast_spell"]["mana_value"]), int)
            self.assertEqual(1, record["value"])
            if field == "value":
                record["value"] = changed
            else:
                record["identity"]["cast_spell"]["mana_value"] = changed
            before = json.dumps(item.context)
            with self.subTest(field=field, changed=changed), self.assertRaises(SemanticNodeError):
                resolve_semantic_value(None, wire, item)
            self.assertEqual(before, json.dumps(item.context))
        item.context = json.loads(saved)
        self.assertEqual(1, resolve_semantic_value(None, wire | {"coefficient": 1}, item))
        self.assertEqual(saved, json.dumps(item.context))


class NumericActivationReplayTests(unittest.TestCase):
    def test_fractional_x_cannot_spend_mana_or_create_a_stack_object(self):
        from test_announced_activation_x import AnnouncedActivationXRuntimeTests as Fixture
        from quorune.record import authoritative_state_hash

        Fixture.setUpClass()
        self.addCleanup(Fixture.tearDownClass)
        game = Fixture()
        session = game.session(1071001)
        source = game.add(session.engine, "Generic Double X Life")
        private = game.add(session.engine, "Generic Bound Growth", seat="C", zone="hand")
        game.prepare(session, mana={"C": 6})
        game.checkpoint(session)
        action = game.action(session, source)
        before = authoritative_state_hash(session.state)
        command = {"action_id": action["id"], "pay": "auto"}
        for token in ("2.5", "2.0", "true", "-1", '"2"', "null"):
            result = session.act("pilot:A", command | {"x": json.loads(token)})
            with self.subTest(token=token):
                self.assertFalse(result.ok, result.summary)
                self.assertEqual(before, authoritative_state_hash(session.state))
                self.assertFalse(session.state.stack)
                self.assertEqual(6, session.state.players["A"].mana_pool["C"])
        accepted = session.act("pilot:A", command | {"x": 2})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(2, session.state.players["A"].mana_pool["C"])
        resumed = game.private_replay(session, private)
        item, = resumed.state.stack
        self.assertIs(type(item.x_value), int)
        self.assertEqual(2, item.x_value)
        self.assertIsNone(game.resolve(resumed))
        self.assertEqual(42, resumed.state.players["A"].life)
        self.assertEqual(40, resumed.state.players["B"].life)
        game.private_replay(resumed, private)
