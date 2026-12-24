import unittest
from types import SimpleNamespace as NS

from quorune.model import StackItem, DelayedTrigger
from quorune.errors import GameRuleError


class LinkedCosts(unittest.TestCase):
    def test_delayed(self):
        from tests.test_repair279_delayed import ReceiptTests

        for kind, value in (("spell", 0), ("spell_copy", 3)):
            f = ReceiptTests()
            f.setUp()
            f.source.is_spell_copy = kind == "spell_copy"
            item = StackItem("one", "P", kind, "B", "Parent", card_object_id="oid",
                             context={"currently_resolving": True})
            f.state.stack.append(item)
            template = {"context": {"dynamic_effects": [{"op": "draw", "count": "$x"}]}}
            for item.x_value in (True, None, -1):
                with self.assertRaises(GameRuleError):
                    f.apply(stack=template)
            f.host._next_ref.assert_not_called()
            item.x_value = value
            f.apply(stack=template)
            item.x_value = 7
            f.state.stack.clear()
            f.state.cards.clear()
            row = DelayedTrigger.from_dict(f.state.delayed_triggers[0].to_dict())
            result = f.owner.materialize_delayed_trigger(row)
            self.assertEqual(value, result.context["dynamic_effects"][0]["count"])

    def test_repair284_costs_LinkedCosts_copy(self):
        from quorune.storm import spell_copy_template
        from quorune.declared_cast_cost_model import declared_cost_copy_fields
        from quorune.multikicker_model import FixedManaMultikickerSpec, MultikickerEntrySpec
        from quorune.rules.casting.multikicker_costs import multikicker_cast_context

        mana = dict.fromkeys(("GENERIC", *"WUBRGC"), 0)
        mana["R"] = 1
        cost = FixedManaMultikickerSpec("a:1", mana)
        fact = cost.payment_fact(3)
        context = multikicker_cast_context({"id": "base+multikicker:a:1", "multikicker_paid": fact})
        context["mana_spent_total"] = 8
        spell = StackItem("s", "S", "spell", "A", "Original", card_object_id="o", context=context)
        template = spell_copy_template(NS(_stack_target_schema=lambda *_: None), spell, None)
        context["multikicker_paid"]["count"] = True
        with self.assertRaises(ValueError):
            declared_cost_copy_fields(context)
        frozen = declared_cost_copy_fields(template)
        self.assertNotIn("mana_spent_total", frozen)
        self.assertEqual(3, MultikickerEntrySpec(cost, "charge").paid_count(frozen["multikicker_paid"]))
        other = FixedManaMultikickerSpec("a:2", mana)
        with self.assertRaises(ValueError):
            MultikickerEntrySpec(other, "charge").paid_count(frozen["multikicker_paid"])

    def test_repair284_costs_LinkedCosts_link(self):
        from quorune.declared_cost_conditions import DeclaredCastCostCondition, validate_declared_cost_instruction
        from quorune.declared_cast_cost_model import DeclaredCastCostKind, declared_cost_copy_fields
        from quorune.resolution_conditions import RESOLUTION_CONDITION_OPERATION

        facts = {"schema_version": 1, "choices": [
            dict(kind="bargain", instance_id="A", chosen=False),
            dict(kind="bargain", instance_id="B", chosen=True)]}
        saved = declared_cost_copy_fields({"declared_cast_costs": facts})["declared_cast_costs"]
        facts["choices"].pop()
        for slot, expected in (("A", False), ("B", True)):
            condition = DeclaredCastCostCondition(DeclaredCastCostKind.BARGAIN, slot)
            self.assertIs(condition.matches(saved), expected)
        with self.assertRaisesRegex(ValueError, "instance is unavailable"):
            validate_declared_cost_instruction(dict(
                op=RESOLUTION_CONDITION_OPERATION, schema_version=12, player="p",
                condition=condition.to_dict(), cast_fact=facts, effects=[], mechanic_ids=[],
                otherwise_effects=[], otherwise_mechanic_ids=[]))

    def test_repair284_costs_LinkedCosts_entry(self):
        from tests.test_repair280_entry import EntryTests, Source, EntryCounterError

        f = EntryTests()
        f.setUp()
        f.item.ref, f.item.stack_id = "S", "s"
        f.host.state.cards = {"o": f.card}
        self.assertEqual(3, f.amount(Source.CAST_X))
        self.assertEqual(2, f.amount(Source.MANA_COLORS_SPENT))
        f.host.state.stack.append(NS(kind="activated_ability", ref="S", stack_id="other"))
        for source in (Source.CAST_X, Source.MANA_COLORS_SPENT):
            with self.assertRaises(EntryCounterError):
                f.amount(source)
        f.card.zone = "graveyard"
        self.assertEqual(0, f.amount(Source.CAST_X))

    def test_repair284_costs_LinkedCosts_activation(self):
        from quorune.activation_x import chosen_activation_x

        ability = NS(chooses_activation_x=False, announced_x_minimum=0)
        self.assertIsNone(chosen_activation_x(ability, {"x": 5}))
        ability.chooses_activation_x = True
        self.assertEqual(2, chosen_activation_x(ability, {"x": 2}))
        with self.assertRaises(ValueError):
            chosen_activation_x(ability, {"x": True})
