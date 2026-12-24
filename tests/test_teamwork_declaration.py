"""CR 702.194b. Intention is fixed before any creatures tap for payment."""
from copy import deepcopy
import unittest

from quorune.declared_cast_cost_model import (
    DECLARED_CAST_COSTS_FIELD as FIELD,
    DeclaredCastCostKind,
    declared_cost_copy_fields,
)
from quorune.declared_cost_conditions import DeclaredCastCostCondition
from quorune.declared_cost_reductions import DeclaredCostReductionSpec
from quorune.model import CardInstance
from quorune.zone_object_state import (
    ZoneObjectStateError, mark_declared_cast_costs, stack_entry_cast_facts,
)


def announcement(chosen):
    return {"schema_version": 1, "choices": [
        {"kind": "teamwork", "instance_id": "line:1", "chosen": chosen},
        {"kind": "bargain", "instance_id": "line:2", "chosen": not chosen},
    ]}


class TeamworkDeclarationTests(unittest.TestCase):
    def setUp(self):
        self.condition = DeclaredCastCostCondition(DeclaredCastCostKind.TEAMWORK, "line:1")
        self.spell = CardInstance("spell", "spell:1", "oracle", "Spell", "A", "A", "stack")

    def test_intention_before_payment_and_after_control_change(self):
        for chosen in (True, False):
            with self.subTest(chosen=chosen):
                facts = announcement(chosen)
                self.assertIs(self.condition.matches(facts), chosen)
                # A payment selection for a different price cannot supply the declaration.
                context = {FIELD: facts, "selected_additional_costs": [] if chosen else [
                    {"operation": "tap", "object_id": "other"}
                ]}
                copied = declared_cost_copy_fields(context)
                self.assertEqual({FIELD: announcement(chosen)}, copied)
                spell = deepcopy(self.spell)
                mark_declared_cast_costs(spell, context)
                spell.controller = "C"
                facts["choices"][0]["chosen"] = not chosen
                restored = stack_entry_cast_facts(spell)[FIELD]
                self.assertIs(self.condition.matches(restored), chosen)
                self.assertEqual(copied[FIELD], restored)
                copied[FIELD]["choices"].clear()
                self.assertEqual(announcement(chosen), stack_entry_cast_facts(spell)[FIELD])
                spell.zone = "graveyard"
                self.assertNotIn(FIELD, stack_entry_cast_facts(spell))

    def test_only_linked_intention_and_no_overwrite(self):
        mark_declared_cast_costs(self.spell, {FIELD: announcement(True)})
        before = deepcopy(self.spell.annotations)
        mark_declared_cast_costs(self.spell, {FIELD: announcement(True)})
        with self.assertRaises(ZoneObjectStateError):
            mark_declared_cast_costs(self.spell, {FIELD: announcement(False)})
        self.assertEqual(before, self.spell.annotations)
        for changes in ({"kind": "bargain"}, {"instance_id": "line:3"},
                        {"chosen": 1}, {"chosen": None}, {"paid": True}):
            with self.subTest(changes=changes):
                raw = announcement(True)
                raw["choices"][0].update(changes)
                with self.assertRaises(ValueError):
                    self.condition.matches(raw)
        duplicate = announcement(False)
        duplicate["choices"].append(announcement(True)["choices"][0])
        with self.assertRaises(ValueError):
            mark_declared_cast_costs(self.spell, {FIELD: duplicate})
        self.assertEqual(before, self.spell.annotations)

    def test_status_cannot_authorize_cost_program_or_bargain_trigger(self):
        self.assertEqual(self.condition, DeclaredCastCostCondition.from_dict(self.condition.to_dict()))
        with self.assertRaises(ValueError):
            DeclaredCostReductionSpec.from_dict({
                "schema_version": 1, "condition": self.condition.to_dict(), "generic_reduction": 1,
            })
        from test_zone_trigger_events import occurrence
        from quorune.zone_trigger_events import normalized_zone_trigger_events

        for chosen in (True, False):
            event = occurrence(origin="stack", declared_cast_costs=announcement(chosen))
            entry = next(row for row in normalized_zone_trigger_events(event) if row.kind == "permanent.enter")
            self.assertEqual(() if chosen else ("line:2",),
                             entry.context["declared_cast_cost_instances"])
