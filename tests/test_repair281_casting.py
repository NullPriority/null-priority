import unittest
from dataclasses import replace
from types import SimpleNamespace as NS

from quorune.rules.casting import proposal as cast, commit, costs
from quorune.rules.casting_additional_cost_groups import FixedLifePaymentAdditionalCost
from quorune.rules.random_discard_additional_cost import (
    FixedRandomDiscardAdditionalCost, select_random_spell_cost,
)


class Casting(unittest.TestCase):
    def test_repair281_casting_Casting_grant(self):
        card = NS(object_id="o", logical_object_id="v", zone="stack")
        item = NS(controller="A", stack_id="s", card_object_id="o", semantic_key="k",
                  targets=["B"], modes=["a"], x_value=1, chosen_face=None,
                  context={"cast_method": "morph", "cast_option_effects": [{"amount": 1}],
                           "targets_revalidated": False, "aura_spell": True})
        host = NS(state=NS(cards={"o": card}, stack=[item]))
        option = {"id": "same", "provider": {"ref": "c"}, "requirements": {"generic": 2}}
        response = {"x": 1}
        owner = commit._PlacedSpell
        placed = owner(item, "v", "s", owner.capture(item), owner.payment_key(option, response))
        placed.validate(host, card, option, response)
        for key, val in (("provider", {"ref": "d"}), ("requirements", {"generic": 0})):
            with self.assertRaises(cast.CastProposalError):
                placed.validate(host, card, {**option, key: val}, response)
        with self.assertRaises(cast.CastProposalError):
            placed.validate(host, card, option, {"x": True})
        for key in tuple(item.context):
            val = item.context.pop(key)
            with self.assertRaises(cast.CastProposalError):
                placed.validate(host, card, option, response)
            item.context[key] = val

    def test_repair281_casting_Casting_random(self):
        host = NS(state=NS(players={"A": NS(zones={"hand": ["c", "d"]})}))
        rows = [FixedLifePaymentAdditionalCost(2).to_descriptor(),
                FixedRandomDiscardAdditionalCost().to_descriptor()]
        ok, selection = select_random_spell_cost(host, "A", NS(object_id="c"), rows, {},
                                                 position=1, choice_schema={})
        self.assertTrue(ok)
        option = {"additional_costs": rows, "selected_additional_costs": [selection]}
        self.assertIs(commit._validate_random_leaf, costs._validate_random_leaf)
        commit._validate_random_leaf(option)
        for bad in ([], [None], [dict(selection, cost_position=True)], [selection, selection]):
            with self.assertRaises(cast.CastProposalError):
                costs._validate_random_leaf(dict(option, selected_additional_costs=bad))

    def test_repair281_casting_Casting_joint(self):
        source = NS(ref="c", logical_object_id="v")
        request = cast.CastProposalRequest.from_submission("A", {"card": "c"})
        plan = (("modes", False), ("modes", True))
        role = cast.AnnouncementRole.begin(request, source, "k", ("B", "C"), plan)
        seats = ("A", "B", "C")
        for bad in ("ABC", ("A", "B", "B")):
            with self.assertRaises(ValueError):
                role.prompt("A", active=bad)
        role = role.answer("A", role.cursor, iter(seats), "opponent", "B")
        role = role.answer("A", role.cursor, iter(seats), "modes", ["first"])
        with self.assertRaises(ValueError):
            replace(role, answers=(["first"],)).prompt("B", active=seats)
        role = role.answer("B", role.cursor, iter(seats), "modes", ["second"])
        host = NS(active_seats=iter(seats), pending_announcement=lambda *_: (role, "k"))
        bound = cast.bind_announcement(host, request, source, cast.CastProposalError)
        self.assertEqual(bound.modes, ("first", "second"))
