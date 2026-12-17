"""Gift branch integrity at the instruction and observer boundaries."""

import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

from quorune.gift_card_model import GiftCardPromise, GiftKind
from quorune.rules.gift_card_spells import bind_gift_stack_schema, deliver_gift
from quorune.rules.gift_occurrence import dispatch_resolving_spell_gift
from quorune.rules.gift_fish_spells import (
    bind_gift_fish_stack_schema, gift_fish_cost_schema, gift_fish_target_schema,
)
from tests import test_impl247_22 as fixtures


class GiftIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.GiftSpellBoundaryTests()
        self.case.setUp()

    def test_changed_branch_cannot_release_or_notify(self):
        case = self.case
        case.item.context["target_schema_override"] = case.options[0]["target_schema"]
        prior = deepcopy(case.item.context)
        with self.assertRaises(ValueError):
            case.prepare()
        with patch("quorune.rules.gift_occurrence.event_has_capability_subscriber", return_value=True):
            with self.assertRaises(ValueError):
                dispatch_resolving_spell_gift(case.host, case.item)
        case.host._dispatch_semantic_event.assert_not_called()
        self.assertEqual(case.item.context, prior)
        case.item.context["target_schema_override"] = case.options[2]["target_schema"]
        self.assertEqual(case.prepare()[0], {"op": "draw", "count": 1, "player": "C", "private": True})

    def test_fish_schema_parity(self):
        program, item = self.case.program, self.case.item
        program.cost_schema = gift_fish_cost_schema()
        program.effects = [{"op": "bounce", "card": "$target.0"}]
        program.target_schema = gift_fish_target_schema(False)
        for recipient in (None, "C"):
            item.context["gift_card_promise"] = GiftCardPromise(recipient).to_dict()
            expected = gift_fish_target_schema(recipient is not None)
            self.assertEqual(bind_gift_stack_schema(program, item, None), expected)
            self.assertEqual(bind_gift_fish_stack_schema(program, item, expected), expected)

    def test_token_delivery_replay_requires_typed_promise(self):
        host = self.case.host
        fake = SimpleNamespace(active_recipient=lambda host: "A")
        for kind in (GiftKind.FOOD, GiftKind.TREASURE, GiftKind.OCTOPUS, GiftKind.FISH):
            with self.assertRaises(ValueError):
                deliver_gift(host, fake, kind)
            promise = GiftCardPromise("C")
            first, = deliver_gift(host, promise, kind)
            saved = deepcopy(first)
            first["characteristics"].clear()
            self.assertEqual(deliver_gift(host, GiftCardPromise.from_dict(promise.to_dict()), kind), [saved])
            self.assertEqual((saved["quantity"], saved["controller"]), (1, "C"))
            self.assertEqual(deliver_gift(host, GiftCardPromise(None), kind), [])
