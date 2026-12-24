from dataclasses import replace
import unittest
from unittest.mock import patch
from quorune.casualty_model import FixedCasualtySpec


class CasualtyModelCompilerTests(unittest.TestCase):
    def test_casualty_payment_is_bound_to_one_instance_at_cast_trigger_and_resolution(self):
        from types import SimpleNamespace
        from quorune.casualty import casualty_trigger_items, validated_casualty_trigger
        from quorune.casualty_model import CASUALTY_FIELD, CASUALTY_SEMANTIC_KEY
        from quorune.errors import StateInvariantError
        from quorune.rules.casting.casualty_costs import casualty_cast_context

        source = FixedCasualtySpec("front:casualty:line:1", 2)
        sibling = FixedCasualtySpec("front:casualty:line:2", 2)
        creature = {"ref": "BODY", "logical_object_id": "before-sacrifice"}
        paid = source.payment_fact(creature)
        option = {"id": f"normal+casualty:{source.instance_id}", "casualty_spec": source.to_dict(), CASUALTY_FIELD: paid}
        self.assertEqual({}, casualty_cast_context({}))
        self.assertEqual({CASUALTY_FIELD: paid}, casualty_cast_context(option))
        self.assertEqual((), casualty_trigger_items(
            None, spell=SimpleNamespace(context={}), card=None, program=None,
        ))
        for incomplete in (
            {"casualty_spec": source.to_dict()}, {CASUALTY_FIELD: paid}, {CASUALTY_FIELD: None},
        ):
            with self.subTest(incomplete=incomplete), self.assertRaises(ValueError):
                casualty_cast_context(incomplete)

        committed = {"card_ref": "BODY", "logical_object_id": "before-sacrifice"}
        template = {"targets": ["first"]}
        item = SimpleNamespace(semantic_key=CASUALTY_SEMANTIC_KEY, context={
            **option, "copy_count": 1, "copy_template": template,
        })
        count, copy = validated_casualty_trigger(item)
        self.assertEqual(1, count)
        copy["targets"][0] = "second"
        self.assertEqual(["first"], template["targets"])
        for wrong in (
            sibling.payment_fact(creature),
            replace(source, minimum_power=3).payment_fact(creature),
            {**paid, "schema_version": True},
            None,
        ):
            with self.subTest(wrong=wrong):
                with self.assertRaises(ValueError):
                    casualty_cast_context({**option, CASUALTY_FIELD: wrong})
                spell = SimpleNamespace(context={
                    CASUALTY_FIELD: wrong, "fixed_cast_lifecycle_cost_objects": [committed],
                })
                with patch("quorune.rules.casting.casualty_costs.compiled_casualty_specs", return_value=(source,)):
                    with self.assertRaises(StateInvariantError):
                        casualty_trigger_items(None, spell=spell, card=None, program=None)
                item.context[CASUALTY_FIELD] = wrong
                with self.assertRaises(StateInvariantError):
                    validated_casualty_trigger(item)
        spell = SimpleNamespace(context={
            CASUALTY_FIELD: paid, "fixed_cast_lifecycle_cost_objects": [
                {**committed, "logical_object_id": "returned"},
            ],
        })
        with patch("quorune.rules.casting.casualty_costs.compiled_casualty_specs", return_value=(source,)):
            with self.assertRaisesRegex(StateInvariantError, "incarnation"):
                casualty_trigger_items(None, spell=spell, card=None, program=None)
        self.assertEqual({CASUALTY_FIELD: paid}, casualty_cast_context(option))
