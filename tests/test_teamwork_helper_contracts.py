"""Fixed expectations for Teamwork declarations, context and payment routing."""
from __future__ import annotations

from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock

from quorune.rules.activation_costs import FixedTapCostCandidate
from quorune.rules.casting.additional_tap_costs import TeamworkDeclaration
from quorune.semantic_runtime import (
    bounce_exile_murdock_pick_runtime,
    combat_triggers_15_runtime,
    damage_removal_05_runtime,
    mana_casting_04_runtime,
    static_control_13_runtime,
)
from quorune.semantic_runtime.bounce_exile_murdock_pick_runtime import (
    _extract_teamwork_context,
    build_teamwork_declaration,
)
from quorune.semantic_runtime.context import SemanticNodeError


_TEAMWORK_CONSUMERS = (
    bounce_exile_murdock_pick_runtime,
    combat_triggers_15_runtime,
    damage_removal_05_runtime,
    mana_casting_04_runtime,
    static_control_13_runtime,
)


class _ObservedPaymentHost:
    def __init__(self, events, *, unavailable=None, card_db_error=None):
        self.events = events
        self.unavailable = unavailable
        self.card_db_error = card_db_error
        self.state = object()

    def __getattr__(self, name):
        if name in ("_effective_card_data", "_type_parts", "_numeric_stat"):
            self.events.append(name)
            return None if name == self.unavailable else self._unexpected_read
        if name == "card_db":
            self.events.append("card_db")
            if self.card_db_error is not None:
                raise self.card_db_error
            return None
        raise AttributeError(name)

    def _unexpected_read(self, *_):
        raise AssertionError("Teamwork host selection must only check that readers are callable")


class TeamworkHelperContractTests(unittest.TestCase):
    def test_construction_preserves_selection_order_identity_and_repeated_refs(self):
        first = SimpleNamespace(object_id="id1", ref="ref1", logical_object_id="id1@2", tapped=False)
        second = SimpleNamespace(object_id="id2", ref="ref2", tapped=True)
        state = SimpleNamespace(cards={"id1": first, "id2": second})
        declaration = build_teamwork_declaration(state, "p1", 4, ("ref2", "id1", "ref2"))
        self.assertEqual(declaration, TeamworkDeclaration(4, True, (
            FixedTapCostCandidate("id2", "ref2", "id2"),
            FixedTapCostCandidate("id1", "ref1", "id1@2"),
            FixedTapCostCandidate("id2", "ref2", "id2"),
        )))
        self.assertFalse(first.tapped)
        self.assertTrue(second.tapped)

    def test_empty_declaration_and_unknown_reference_keep_their_original_results(self):
        state = SimpleNamespace(cards={})
        self.assertEqual(build_teamwork_declaration(state, "p1", 0, (None, "", 0, False)),
                         TeamworkDeclaration(0, False, ()))
        with self.assertRaises(ValueError) as caught:
            build_teamwork_declaration(state, "p1", 4, ("missing",))
        self.assertEqual(str(caught.exception), "Unknown teamwork creature: missing")

    def test_typed_raw_declaration_returns_object_ids_before_reading_item_context(self):
        identity = FixedTapCostCandidate("id1", "ref1", "id1@2")
        raw = {"teamwork_declaration": TeamworkDeclaration(4, True, (identity,)),
               "teamwork_already_paid": True}
        item = SimpleNamespace(context={"teamwork_declaration": TeamworkDeclaration(9, False, ())})
        self.assertEqual(_extract_teamwork_context(item, raw, 4), (True, ("id1",), True))

    def test_untyped_item_context_overrides_only_present_fields(self):
        raw = {"used_teamwork": False, "teamwork_refs": ("raw",), "teamwork_already_paid": False}
        item = SimpleNamespace(context={"used_teamwork": True, "teamwork_refs": ("context",),
                                        "teamwork_already_paid": True})
        self.assertEqual(_extract_teamwork_context(item, raw, 4), (True, ("context",), True))
        item.context = {"teamwork_refs": ()}
        self.assertEqual(_extract_teamwork_context(item, raw, 4), (False, ("raw",), False))
        self.assertEqual(raw["teamwork_refs"], ("raw",))

    def test_typed_context_threshold_mismatch_preserves_error_class_and_text(self):
        item = SimpleNamespace(context={"teamwork_declaration": TeamworkDeclaration(6, False, ())})
        with self.assertRaises(SemanticNodeError) as caught:
            _extract_teamwork_context(item, {"used_teamwork": True}, 4)
        self.assertEqual(str(caught.exception), "TeamworkDeclaration threshold mismatch: expected 4, got 6")

    def test_untyped_coercion_and_nonmapping_context_keep_their_existing_boundaries(self):
        raw = {"used_teamwork": "yes", "teamwork_refs": (None, "", 5), "teamwork_already_paid": []}
        self.assertEqual(_extract_teamwork_context(SimpleNamespace(context=[]), raw, 4),
                         (True, ("5",), False))
        mocked = MagicMock(spec=dict)
        mocked.__contains__.return_value = True
        mocked.__getitem__.return_value = True
        mocked.get.return_value = None
        self.assertEqual(_extract_teamwork_context(SimpleNamespace(context=mocked), {}, 4),
                         (False, (), False))
        self.assertEqual(_extract_teamwork_context(None, {}, 4), (False, (), False))

    def test_declined_payment_skips_host_probes_and_payment(self):
        for module in _TEAMWORK_CONSUMERS:
            with self.subTest(runtime=module.__name__):
                events = []
                host = _ObservedPaymentHost(events)
                payment = MagicMock()
                declaration = SimpleNamespace(declared=False, payment=payment)
                self.assertEqual(module.validate_teamwork_payment(host, "p1", object(), declaration), ())
                self.assertEqual(events, [])
                payment.assert_not_called()

    def test_declared_payment_preserves_probe_order_and_fallback_class(self):
        cases = (
            (None, ["_effective_card_data", "_type_parts", "_numeric_stat"]),
            ("_effective_card_data", ["_effective_card_data", "card_db"]),
            ("_type_parts", ["_effective_card_data", "_type_parts", "card_db"]),
            ("_numeric_stat", ["_effective_card_data", "_type_parts", "_numeric_stat", "card_db"]),
        )
        selected = ("second", "first")
        source = object()
        for module in _TEAMWORK_CONSUMERS:
            for unavailable, expected_events in cases:
                with self.subTest(runtime=module.__name__, unavailable=unavailable):
                    events = []
                    host = _ObservedPaymentHost(events, unavailable=unavailable)
                    payment = MagicMock(return_value=selected)
                    declaration = SimpleNamespace(declared=True, payment=payment)
                    result = module.validate_teamwork_payment(host, "p1", source, declaration)
                    self.assertIs(result, selected)
                    self.assertEqual(events, expected_events)
                    payment.assert_called_once()
                    read_host = payment.call_args.args[0]
                    payment.assert_called_once_with(read_host, "p1", source)
                    if unavailable is None:
                        self.assertIs(read_host, host)
                    else:
                        self.assertIs(type(read_host), module._TeamworkReadHostAdapter)
                        self.assertIs(read_host.state, host.state)

    def test_payment_fallback_preserves_constructor_exception(self):
        for module in _TEAMWORK_CONSUMERS:
            with self.subTest(runtime=module.__name__):
                events = []
                error = RuntimeError("cannot read fallback card database")
                host = _ObservedPaymentHost(
                    events, unavailable="_effective_card_data", card_db_error=error,
                )
                payment = MagicMock()
                declaration = SimpleNamespace(declared=True, payment=payment)
                with self.assertRaises(RuntimeError) as caught:
                    module.validate_teamwork_payment(host, "p1", object(), declaration)
                self.assertIs(caught.exception, error)
                self.assertEqual(events, ["_effective_card_data", "card_db"])
                payment.assert_not_called()


if __name__ == "__main__":
    unittest.main()
