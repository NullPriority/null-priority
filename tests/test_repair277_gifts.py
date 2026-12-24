import unittest
from dataclasses import replace
from types import SimpleNamespace as Row

from quorune import continuous_effect_state as journal
from quorune.gift_card_model import GIFT_CARD_COST_FIELD, GIFT_CARD_PRICE, GiftKind, GiftCardPromise
from quorune.rules.casting.gift_card_costs import expand_gift_card_costs, validate_gift_commit
from quorune.rules.gift_card_spells import bind_gift_stack_schema, gift_protection_effects, deliver_gift
from quorune.rules.gift_fish_spells import (
    GIFT_FISH_TEMPLATE, gift_bounce_effect, gift_fish_cost_schema, gift_fish_target_schema,
)
from quorune.rules.mutate_resolution import _redirect_spell_effects
from tests import test_impl247_22 as fixtures


class GiftChecks(unittest.TestCase):
    def setUp(self):
        case = fixtures.GiftSpellBoundaryTests()
        case.setUp()
        self.program, self.host, self.item = case.program, case.host, case.item

    def test_fish_branch_and_lost_cost(self):
        p = self.program
        p.provenance = {"template_id": GIFT_FISH_TEMPLATE}
        p.cost_schema = gift_fish_cost_schema()
        p.effects = [gift_bounce_effect()]
        p.target_schema = gift_fish_target_schema(False)
        for recipient in (None, "C"):
            self.item.context["gift_card_promise"] = GiftCardPromise(recipient).to_dict()
            expected = gift_fish_target_schema(recipient is not None)
            self.assertEqual(expected, bind_gift_stack_schema(p, self.item, None))
        p.cost_schema = {}
        with self.assertRaises(ValueError):
            bind_gift_stack_schema(p, self.item, expected)

    def test_untargeted_commit(self):
        p = self.program
        p.cost_schema = {GIFT_CARD_COST_FIELD: GIFT_CARD_PRICE}
        p.effects = list(gift_protection_effects())
        p.target_schema = None
        options = expand_gift_card_costs(self.host, "A", p, [{"id": "normal"}], suppress_source_costs=False)
        self.assertEqual([None, "B", "C"], [o["gift_card_promise"]["recipient"] for o in options])
        for option in options:
            validate_gift_commit(self.host, "A", p, option)
            with self.assertRaises(ValueError):
                validate_gift_commit(self.host, "A", p, dict(option, target_schema={"count": 1}))

    def test_departure_and_unknown_token_recipient(self):
        self.host.active_seats = ("A", "B")
        for kind in (GiftKind.FOOD, GiftKind.TREASURE, GiftKind.OCTOPUS):
            self.assertEqual([], deliver_gift(self.host, GiftCardPromise("C"), kind))
            with self.assertRaises(ValueError):
                deliver_gift(self.host, GiftCardPromise("D"), kind)
            token, = deliver_gift(self.host, GiftCardPromise("B"), kind)
            self.assertEqual(("B", 1), (token["controller"], token["quantity"]))

    def test_merge_multiple_locked_recipients(self):
        source = Row(object_id="spell", logical_object_id="cast")
        root = Row(object_id="root", logical_object_id="present")
        identity = journal.ContinuousObjectIdentity
        current, target = identity("spell", "cast"), identity("root", "present")
        other = identity("other", "same")
        effect = journal.ContinuousEffect(
            effect_id="paid", source_id="spell", layer=journal.Layer.ABILITY,
            sublayer="6", timestamp=1, operations=journal._PAID_HASTE_OPERATIONS,
            origin=journal.ContinuousEffectOrigin.RESOLUTION,
            duration=journal.ContinuousEffectDuration.UNTIL_END_OF_TURN,
            applies=journal.ObjectQuerySpec(zones=("stack", "battlefield")),
            locked_objects=(current, other, target))
        narrow = replace(effect, effect_id="only", applies=journal.ObjectQuerySpec(zones=("stack",)))
        state = Row(continuous_effects=[effect, narrow])
        _redirect_spell_effects(state, source, root)
        self.assertEqual([replace(effect, locked_objects=(target, other)), narrow], state.continuous_effects)
        root.logical_object_id = "blink"
        self.assertFalse(journal.active_resolution_effects(state, root))
