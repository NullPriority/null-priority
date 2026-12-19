import unittest
from types import SimpleNamespace as NS

from quorune.abilities import parse_activated_abilities
from quorune.continuous_effects import (
    CharacteristicState, ContinuousEffect, ContinuousObjectIdentity as Identity,
    ContinuousOperation, Layer, OracleNameIndex, evaluate_continuous_effects,
)
from quorune.rules.zone_exchange import ZoneExchangePlan


def change(op, value):
    operation = ContinuousOperation.from_dict(ContinuousOperation(op, value).to_dict())
    return ContinuousEffect("edit", "source", Layer.TEXT, "3", 1, (operation,))


class TextRepairTests(unittest.TestCase):
    def test_repair275_text_TextRepairTests_names(self):
        rows = [("1", "Absent", "Creature"), ("2", "Hero", "Legendary Creature"),
                ("3", "Place", "Land")]
        index = OracleNameIndex(rows)
        self.assertEqual(index, OracleNameIndex(reversed(rows)))
        effect = change("add_oracle_names", index.digest)
        view = evaluate_continuous_effects(CharacteristicState("Original"), [effect],
                                           context={"oracle_name_index": index}).characteristics
        self.assertEqual((view["name"], view["additional_rules_names"]), ("Original", ["Absent"]))
        with self.assertRaises(ValueError):
            evaluate_continuous_effects(CharacteristicState("Original"), [effect],
                                        context={"oracle_name_index": OracleNameIndex(rows[:1])})

    def test_transfer(self):
        a, b = Identity("a", "a1"), Identity("b", "b1")
        left = CharacteristicState("Left", text="First", power=2)
        right = CharacteristicState("Right", text="Second", power=5, mana_cost="{3}")
        subjects = {a: left, b: right}

        def read(key, mode, visible):
            from copy import deepcopy
            op = change("transfer_text", dict(mode=mode, recipient=a.to_dict(), donor=b.to_dict()))
            context = dict(key.to_dict(), visible_text_subjects=visible)
            return evaluate_continuous_effects(deepcopy(subjects[key]), [op], context=context).characteristics

        for key, expected in ((a, "Second"), (b, "First")):
            result = read(key, "exchange_boxes", subjects)
            self.assertEqual((result["name"], result["power"], result["text"]),
                             (subjects[key].name, subjects[key].power, expected))
        self.assertEqual(read(a, "exchange_boxes", {a: left, Identity("b", "b2"): right})["text"], "First")
        full = read(a, "full_text", subjects)
        self.assertEqual((full["name"], full["mana_cost"], full["power"]), ("Right", "{3}", 5))
        self.assertEqual(read(b, "full_text", subjects)["text"], "Second")
        self.assertEqual(left.text, "First")

    def test_rebind(self):
        text = "{T}: Create a 1/1 Goblin creature token named King of the Goblin."
        models = parse_activated_abilities(card_name="Maker", oracle_text=text)
        state = CharacteristicState("Maker", text=text + "\nGoblin", executable_text=text,
                                    subtypes={"Goblin"}, activated_abilities=list(models))
        evaluate_continuous_effects(state, [change("replace_text", {"from": "Goblin", "to": "Elf"})])
        expected = text.replace("Goblin creature", "Elf creature")
        self.assertEqual(state.text, expected + "\nGoblin")
        self.assertEqual(state.activated_abilities[0].oracle_line, expected)
        self.assertEqual(state.subtypes, {"Elf"})
        self.assertEqual(models[0].oracle_line, text)

    def test_repair275_text_TextRepairTests_zones(self):
        zones = dict(hand=["h"], library=[], exile=[], battlefield=["b"])
        cards = {key: NS(owner="A", zone=zone, is_card_object=True, attached_to=None,
                         logical_object_id=key, phased_out=False)
                 for zone, group in zones.items() for key in group}
        state = NS(cards=cards, players={"A": NS(zones=zones)})
        host = NS(active_seats=["A"], state=state)
        hand = ZoneExchangePlan.hand_and_exile(state, "A", ["h"], [])
        whole = ZoneExchangePlan.whole_hand_and_library(state, "A")
        pair = ZoneExchangePlan.battlefield_pair(state, "A", Identity("b", "b"), Identity("h", "h"))
        self.assertEqual(hand._changes(host), (("h", "exile"),))
        self.assertEqual(whole._changes(host), (("h", "library"),))
        self.assertEqual(pair._changes(host), (("h", "battlefield"), ("b", "hand")))
        cards["b"].attached_to = "x"
        self.assertFalse(pair._changes(host))
        zones["hand"].append("h")
        self.assertFalse(hand._changes(host))
        self.assertFalse(whole._changes(host))
