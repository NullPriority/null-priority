from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

import test_impl247_11 as wording
from tests.test_impl241_30 import _Host, _item, begin
from quorune.announced_counter_allocation import (
    COUNTER_ALLOCATION_FIELD, announce_target_allocations, announced_counter_target_schema,
)
from quorune.compiler.life_templates import fixed_life_effect_template
from quorune.errors import GameRuleError
from quorune.semantic_choices.engine_coordination import SemanticChoiceCoordinationMixin


class TargetTests(TestCase):
    def test_gain(self):
        case = wording.PlayerWordingTests("test_you_draw_under_shroud_but_target_player_cannot_be_you")
        self.addCleanup(case.doCleanups)
        ready = case.ready
        seen = []

        def inspect(game, *args, **kwargs):
            action = ready(game, *args, **kwargs)
            own = fixed_life_effect_template("You gain 3 life.")
            other = fixed_life_effect_template("Target player gains 3 life.")
            self.assertIsNone(own.target_schema)
            self.assertEqual({**own.effect, "player": "$target.0"}, other.effect)
            validate = game.engine._validate_semantic_targets
            self.assertEqual([], validate("A", None, [], target_schema=own.target_schema)[0])
            with self.assertRaises(GameRuleError):
                validate("A", None, ["A"], target_schema=other.target_schema, record_optimization=False)
            self.assertEqual(["C"], validate("A", None, ["C"], target_schema=other.target_schema)[0])
            seen.append(True)
            return action

        with patch.object(case, "ready", inspect):
            case.test_you_draw_under_shroud_but_target_player_cannot_be_you()
        self.assertEqual(2, len(seen))

    def test_division(self):
        bad, good = _item("S1", "bad"), _item("S2", "good")
        schema = announced_counter_target_schema()
        broken = deepcopy(schema)
        broken[COUNTER_ALLOCATION_FIELD]["total"] = 0
        bad.context["target_schema_override"] = broken
        good.context["target_schema_override"] = schema
        host = _Host([bad, good], {})
        host._public_target_schema = lambda controller, schema, **kw: schema
        self.assertTrue(begin(host))
        self.assertEqual([good], host.state.stack)
        self.assertEqual(["B"], host.permissions.issued[0]["actors"])
        reply = {COUNTER_ALLOCATION_FIELD: {"x": 3}}
        with self.assertRaises(ValueError):
            announce_target_allocations(schema, ["x"], {**reply, "damage_allocation": {}}, trigger_creation=True)
        self.assertTrue(announce_target_allocations(schema, ["x"], reply, trigger_creation=True))

    def test_masked_copy(self):
        schema = {"groups": [{"id": name, "selector": "opponent"} for name in ("z", "a")]}
        host = wording.Host(schema, ["B", "A"], {"a": ["A"], "z": ["B"]})
        host.item.targets[0] = None
        host.item.context["targets_revalidated"] = True
        effect = {"op": "copy_stack_item", "stack": host.item.ref}
        facts = SemanticChoiceCoordinationMixin._semantic_choice_target_facts
        before = deepcopy(host.item)
        reply = {"targets": [{"retain": 0}, {"ref": "C"}]}
        offer, chosen = facts(host, "B", effect, reply)
        self.assertEqual(offer, facts(host, "B", effect, None)[0])
        self.assertEqual(["B", "C"], chosen["B:stack-one"]["targets"])
        self.assertEqual(before, host.item)
        host.item.targets[1] = "C"
        with self.assertRaisesRegex(GameRuleError, "disagree"):
            facts(host, "B", effect, reply)
