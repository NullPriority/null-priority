from copy import deepcopy
from types import SimpleNamespace
import unittest

from quorune.announced_counter_allocation import (
    ANNOUNCED_COUNTER_CONTEXT, COUNTER_ALLOCATION_FIELD,
    announce_target_allocations, announced_counter_target_schema,
)
from quorune.errors import GameRuleError
from quorune.mandatory_loop_model import MandatoryLinkedLoopWatch
from quorune.rules.modal_selection import optional_trigger_mode_capability
from quorune.stack_counter import counter_stack_item
from quorune.trigger_targeting import (
    begin_pending_trigger_target_selection, remove_declined_optional_trigger,
)
from tests.test_trigger_targeting import _Host, _item


def begin(host):
    return begin_pending_trigger_target_selection(host, decision_role="pilot", log_reason_field="reason")


def optional_program():
    schema = {"modes": {"first": {"groups": []}}, "min_modes": 0, "max_modes": 1}
    return SimpleNamespace(event="trigger.test", target_schema=schema,
                           capability_dependencies=(optional_trigger_mode_capability(schema),))


class PlacementTests(unittest.TestCase):
    def test_empty_modes_removed_before_next_private_prompt(self):
        def replay():
            empty = _item("S1", "empty")
            empty.modes = []
            next_item = _item("S2", "next")
            host = _Host([empty, next_item], {"empty": {"legal_modes": []},
                                              "next": {"legal_modes": ["first"]}})
            host.active_seats = ["A", "B", "C", "D"]
            program = optional_program()
            host.semantics = SimpleNamespace(get=lambda key: program)
            self.assertTrue(begin(host))
            self.assertEqual([next_item], host.state.stack)
            self.assertEqual({"stack": "S1", "reason": "no_modes_chosen"}, host.logs[0][0][3])
            issued, = host.permissions.issued
            self.assertEqual({"B"}, set(issued["payload_by_actor"]))
            self.assertEqual(["B"], issued["actors"])
            self.assertEqual("S2", issued["continuation"]["selection"]["stack_ref"])
            self.assertEqual(["first"], issued["payload_by_actor"]["B"]["target_schema"]["legal_modes"])
            return host.logs, issued

        self.assertEqual(replay(), replay())

    def test_no_mandatory_mode_and_stale_decline(self):
        empty = _item("S1", "empty")
        empty.modes = []
        host = _Host([empty], {"empty": {"legal_modes": []}})
        watch, _ = MandatoryLinkedLoopWatch().observe("a" * 64, "S0")
        host.state.mandatory_linked_loop = watch
        stale = deepcopy(empty)
        with self.assertRaises(GameRuleError):
            remove_declined_optional_trigger(host, stale, optional_program())
        self.assertIs(empty, host.state.stack[0])
        self.assertFalse(host.logs)
        self.assertEqual(watch, host.state.mandatory_linked_loop)
        self.assertFalse(begin(host))
        self.assertIsNone(host.state.mandatory_linked_loop.cursor)
        self.assertEqual([], host.state.stack)
        self.assertFalse(host.permissions.issued)
        self.assertEqual("no_legal_targets", host.logs[0][0][3]["reason"])

    def test_counter_restriction_attaches_to_stack_item(self):
        protected = _item("S1", "protected")
        protected.stack_id = "trigger-1"
        protected.context["cant_be_countered"] = True
        host = _Host([protected], {})
        before = deepcopy(host.state.stack)
        self.assertIs(protected, counter_stack_item(host, "trigger-1", countered_by="D"))
        self.assertEqual(before, host.state.stack)
        self.assertEqual("stack.counter.failed", host.logs[0][0][1])
        self.assertEqual("S1", host.logs[0][0][3]["stack"])

    def test_division_bound_to_original_order_before_priority(self):
        schema = announced_counter_target_schema()
        targets = ["P2", "P1"]

        def allocate(shares, creation=True):
            return announce_target_allocations(
                schema, targets, {COUNTER_ALLOCATION_FIELD: shares}, trigger_creation=creation,
            )

        valid = {"P1": 1, "P2": 2}
        self.assertEqual([2, 1], allocate(valid)[ANNOUNCED_COUNTER_CONTEXT]["shares"])
        for invalid in ({"P1": 1, "P2": 1}, {"P1": 0, "P2": 3},
                        {"P1": True, "P2": 2}, {"P1": 2, "P3": 1}):
            with self.assertRaises(ValueError):
                allocate(invalid)
        with self.assertRaises(ValueError):
            allocate(valid, False)
        self.assertEqual(["P2", "P1"], targets)

    def test_only_available_modes_can_be_announced(self):
        from quorune.selection.targeting import TargetSelectionOwnerMixin

        class Host(_Host, TargetSelectionOwnerMixin):
            _public_target_schema = TargetSelectionOwnerMixin._public_target_schema

            def _target_candidate_map(self, controller, plan, **kwargs):
                return {group.group_id: [] for group in plan.groups}

            def _increment_optimization(self, *args):
                pass

        item = _item("S1", "modal")
        schema = {
            "modes": {
                "creature": {"groups": [{"zones": ["battlefield"], "categories": ["permanent"],
                                         "types_any": ["creature"], "min": 1, "max": 1}]},
                "draw": {"groups": []},
            },
            "min_modes": 1, "max_modes": 1,
        }
        item.context["target_schema_override"] = schema
        host = Host([item], {})
        host.state.players = dict.fromkeys("ABCD")
        self.assertTrue(begin(host))
        issued, = host.permissions.issued
        offered = issued["payload_by_actor"]["B"]["target_schema"]
        self.assertEqual(["draw"], offered["legal_modes"])
        self.assertNotIn("creature", offered["mode_schemas"])
        before = deepcopy(host.state)
        for modes, targets in ((["creature"], ["P1"]), ([], []), (["draw", "draw"], [])):
            with self.assertRaises(GameRuleError):
                host._validate_semantic_targets("B", None, targets, modes=modes, target_schema=schema)
            self.assertEqual(before, host.state)
        self.assertEqual(([], {}), host._validate_semantic_targets(
            "B", None, [], modes=["draw"], target_schema=schema,
        ))
