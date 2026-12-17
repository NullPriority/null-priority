import unittest
from dataclasses import replace
from types import SimpleNamespace

from quorune.abilities import ActivatedAbility, activation_origin_allowed, parse_activated_abilities
from quorune.rules.activation.availability import activation_availability


def parse(text):
    ability, = parse_activated_abilities(card_name="Cache", oracle_text=text)
    return ActivatedAbility.from_dict(ability.to_dict())


class AbilityScope(unittest.TestCase):
    def reject(self, ability, zone):
        stale = replace(ability, zones=(*ability.zones, zone))
        host = SimpleNamespace(state=SimpleNamespace(players={"A": None}))
        self.assertEqual(("unavailable", "wrong_zone"), activation_availability(
            host, "A", SimpleNamespace(zone=zone), stale))

    def test_paragraphs(self):
        text = ("{T}: Add {G}.\nChoose one of the following: Draw a card.\n"
                "Whenever this attacks, choose one of the following: Draw a card.\n{T}: Add {G}.")
        abilities = parse_activated_abilities(card_name="Cache", oracle_text=text)
        self.assertEqual(["ab1", "ab4"], [item.ability_id for item in abilities])

    def test_zone_scope(self):
        ability = parse("{1}: Draw a card. Activate only while this card is in your graveyard.")
        self.assertEqual(("graveyard",), ability.zones)
        self.reject(ability, "battlefield")
        excluded = parse("{1}: Draw a card. This ability doesn't function while this card is in your hand.")
        self.assertTrue({"outside_game", "pregame", "graveyard"} <= set(excluded.zones))
        self.reject(excluded, "hand")

    def test_repair286_ability_AbilityScope_payment(self):
        price = "Exile this card from your hand or graveyard"
        self.assertTrue(activation_origin_allowed(parse(price + ": Draw a card."), "hand"))
        for second in (price, "Discard this card"):
            with self.assertRaises(ValueError):
                parse(price + ", " + second + ": Draw a card.")

    def test_repair286_ability_AbilityScope_order(self):
        move = "shuffle this card from your graveyard into your library."
        ability = parse("{1}: Scry 1, then " + move)
        self.assertEqual(("graveyard",), ability.zones)
        self.reject(ability, "battlefield")
        self.assertEqual(("battlefield",), parse("Sacrifice this permanent: " + move).zones)

    def test_repair286_ability_AbilityScope_mana(self):
        self.assertTrue(parse("{T}: Add {G}. At the beginning of the next end step, if you control a Forest, untap target creature.").mana_ability)
        self.assertFalse(parse("{T}: Add {G}. Untap target creature.").mana_ability)
