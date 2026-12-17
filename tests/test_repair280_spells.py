import unittest
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.rules.casting import proposal as cast, commit
from quorune.cast_timing import SURCHARGE_FLASH_OPTION_FIELD


class Spells(unittest.TestCase):
    def test_role(self):
        source = NS(ref="c", logical_object_id="v")
        request = cast.CastProposalRequest.from_submission("A", {"card": "c"})
        seats = ("A", "B", "C")
        plan = (("modes", False), ("modes", True))
        role = cast.AnnouncementRole.begin(request, source, "k", seats[1:], plan)
        self.assertEqual(role.prompt("A", active=("A", "C")), ("opponent", ("C",)))
        role = role.answer("A", role.cursor, seats, "opponent", "C")
        self.assertIsNone(role.prompt("C"))
        role = role.answer("A", role.cursor, seats, "modes", ["first"])
        self.assertEqual(role.prompt("C"), ("modes", ()))
        for change in (dict(steps=plan[::-1]), dict(eligible=("C", "C")),
                       dict(answers=(cast.freeze_json([True]),))):
            with self.assertRaises(ValueError):
                replace(role, **change).prompt("C")
        with self.assertRaises(ValueError):
            role.prompt("C", active=("A", "B"))
        done = role.answer("C", role.cursor, seats, "modes", ["second"])
        self.assertEqual(done.bind(request, source, "k", seats).modes, ("first", "second"))

    def test_repair280_spells_Spells_placement(self):
        card = NS(object_id="o", logical_object_id="v", zone="stack")
        item = NS(controller="A", stack_id="s", card_object_id="o", semantic_key="k",
                  targets=["B"], modes=["a"], x_value=1, chosen_face=None,
                  ref="S1", kind="spell", context={"cost_option": "normal",
                  "target_groups": {"g": ["B"]}, "announced_cascade_grants": {"instances": 1},
                  "announced_damage_allocation": [1], "cast_origin": "hand",
                  "announced_counter_protection": 1})
        host = NS(state=NS(cards={"o": card}, stack=[item]))
        placed = commit._PlacedSpell(item, "v", "s", commit._PlacedSpell.capture(item))
        item.context["mana_spent_total"] = 2
        placed.validate(host, card)
        for key in tuple(item.context):
            if key != "mana_spent_total":
                old = item.context.pop(key)
                with self.assertRaises(cast.CastProposalError):
                    placed.validate(host, card)
                item.context[key] = old
        for key, value in (("ref", "S2"), ("kind", "ability"), ("y_value", 0)):
            old = getattr(item, key, None)
            setattr(item, key, value)
            with self.assertRaises(cast.CastProposalError):
                placed.validate(host, card)
            setattr(item, key, old)

    def test_repair280_spells_Spells_variables(self):
        cast._validate_spell_variables({"x": 0})
        for key in ("y", "y_value"):
            with self.assertRaises(cast.CastProposalError):
                cast._validate_spell_variables({"x": 2, key: 3})

    def test_bestow(self):
        line = "Enchantment - Aura"
        def option(extra):
            return NS(to_dict=lambda: {"bestow_fingerprint": "f", "cast_type_line": line, **extra})
        unpaid = option({})
        paid = option({SURCHARGE_FLASH_OPTION_FIELD: {"generic": 1}})
        def rules(*args, selected_price, **kwargs):
            return None, cast._paid_timing_sources(selected_price)
        def timing(state, seat, line, permissions, **kwargs):
            return False if permissions["include_surcharge"] else None
        with patch.object(cast, "_bestow_rule_face", return_value={"type_line": line}), (
            patch("quorune.rules.casting.turn_cast_grants._bestow_type", return_value=line)
        ), patch.object(cast, "_static_cast_rule_state", side_effect=rules), (
            patch.object(cast, "commander_target_cast_requirement", side_effect=timing)
        ):
            args = (NS(state=None), "A", None, None, (unpaid, paid), None)
            self.assertEqual(cast._branch_prices(*args, masked=False, ignore=False), (paid,))
            self.assertEqual(cast._branch_prices(*args, masked=True, ignore=False), ())
