import unittest
from types import SimpleNamespace as NS

from common import ROOT  # noqa: F401
from quorune.activation_x import activation_x_symbols, chosen_activation_x
from quorune.carddb import CardRecord, _stored_card_raw
from quorune.carddb_characteristics import base_card_characteristics
from quorune.entry_x_amount_model import EntryXAmountSpec, resolve_entry_x_for_occurrence
from quorune.model import CardInstance
from quorune.printed_mana_cost_model import phyrexian_mana_choices
from quorune.ravenous_model import ENTRY_X_FIELD, EntryXInformation
from quorune.rules.stack_controller_payment_cost import _ReferencedManaCost, referenced_cost_x
from quorune.util import pay_mana_from_pool


class SymbolTests(unittest.TestCase):
    def test_icons(self):
        card = CardInstance("obj", "ref", "oracle", "Example", "A", "A", "graveyard")
        for line, icon in zip(("Creature", "Sorcery", "Instant", "Enchantment", "Artifact",
                               "Land", "Artifact Creature", "Land"),
                              ("claw", "flame", "bolt", "sunrise", "chalice", "peaks", "cross", "flame")):
            def read(raw):
                record = CardRecord("oracle", "Example", "", 0, line, "Flashback {R}",
                                    None, None, None, None, (), (), (), (), "normal", "", {}, (),
                                    _stored_card_raw(raw, True))
                return base_card_characteristics(card, record)
            plain = read({})
            self.assertEqual(line, plain["type_line"])
            self.assertEqual("Flashback {R}", plain["executable_oracle_text"])
            self.assertEqual(plain, read({"type_icon": icon}))
            self.assertEqual(plain, read({"tombstone": True}))

    def test_declarations(self):
        ability = NS(chooses_activation_x=True, announced_x_minimum=0)
        for n in (0, 4, 1000000):
            self.assertEqual(n, chosen_activation_x(ability, {"x": n}))
        for bad in (None, {}, {"x": True}, {"x": -1}, {"x": 1.5}):
            with self.assertRaises(ValueError):
                chosen_activation_x(ability, bad)
        ability.chooses_activation_x = False
        self.assertIsNone(chosen_activation_x(ability, {"x": 7}))
        self.assertEqual(2, activation_x_symbols("{X}{X}{10}{G}, {T}"))
        for bad in ("{X}{00}", "{X}{\u0661}", "{X}{Y}", "{X}{H}"):
            self.assertIsNone(activation_x_symbols(bad))

    def test_repair274_symbols_SymbolTests_identity(self):
        card = NS(zone="stack", object_id="card")
        spell = NS(kind="spell_copy", ref="R", stack_id="id", card_object_id="card", x_value=3)
        data = {"mana_cost": "{X}{G}"}
        host = NS(state=NS(cards={"card": card}, stack=[spell]), _effective_card_data=lambda _: data)
        def price():
            return _ReferencedManaCost.read(host, card, spell=spell).ordinary_payment()
        self.assertEqual((3, 1), (price()["GENERIC"], price()["G"]))
        data["mana_cost"] = "{0}"
        self.assertFalse(any(price().values()))
        remaining, paid = pay_mana_from_pool({}, price())
        self.assertFalse(any(remaining.values()) or any(paid.values()))
        data["mana_cost"] = ""
        with self.assertRaises(ValueError):
            price()
        data["mana_cost"] = "{0}"
        other = NS(ref="Q", stack_id="other", kind="activated_ability", x_value=4)
        host.state.stack.append(other)
        self.assertEqual(4, referenced_cost_x(host, ref="Q", stack_id="other"))
        for other.ref, other.stack_id in (("R", "other"), ("Q", "id")):
            with self.assertRaises(ValueError):
                price()
            with self.assertRaises(ValueError):
                referenced_cost_x(host, ref="R", stack_id="id")

    def test_repair274_symbols_SymbolTests_entry(self):
        context = {"event": "permanent.enter", "source_logical_object_id": "obj@1",
                   ENTRY_X_FIELD: EntryXInformation("obj", "obj@1", 3).to_dict(), "x": 99}
        def amount(ctx):
            return resolve_entry_x_for_occurrence(EntryXAmountSpec().to_dict(),
                                                  source_object_id="obj", context=ctx)
        self.assertEqual(3, amount(context))
        for bad in (None, {}, dict(context, source_logical_object_id="obj@2"),
                    {**context, ENTRY_X_FIELD: dict(context[ENTRY_X_FIELD], amount=True)}):
            with self.assertRaises(ValueError):
                amount(bad)

    def test_phyrexian(self):
        for color in "W U B R G W/U U/B B/R R/G G/W W/B U/R B/G R/W G/U".split():
            self.assertTrue(phyrexian_mana_choices(color + "/P"))
        for symbol in ("H", "P", "C/P", "W/W/P", "G"):
            self.assertFalse(phyrexian_mana_choices(symbol))
