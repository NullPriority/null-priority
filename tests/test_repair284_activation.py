import unittest
from dataclasses import replace
from types import SimpleNamespace

from quorune.abilities import ActivatedAbility, activation_origin_allowed, parse_activated_abilities
from quorune.rules.activation.availability import activation_availability


def parse(text):
    ability, = parse_activated_abilities(card_name="Cache", oracle_text=text)
    return ActivatedAbility.from_dict(ability.to_dict())


class ActivationOrigins(unittest.TestCase):
    def reject_widened(self, ability, zone):
        stale = replace(ability, zones=(*ability.zones, zone))
        host = SimpleNamespace(state=SimpleNamespace(players={"A": None}))
        card = SimpleNamespace(zone=zone)
        self.assertEqual(("unavailable", "wrong_zone"), activation_availability(host, "A", card, stale))

    def test_alternative_origins(self):
        ability = parse("{1}, Exile this card from your hand or graveyard: Draw a card.")
        self.assertTrue(ability.compiled_cost and ability.exile_source)
        self.assertEqual(("hand", "graveyard"), ability.zones)
        for zone in ability.zones:
            self.assertTrue(activation_origin_allowed(ability, zone))
        self.reject_widened(ability, "battlefield")
        self.assertEqual(("battlefield",), parse("Discard a card: Draw a card.").zones)
        self.reject_widened(parse("Discard this card: Draw a card."), "graveyard")

    def test_inclusion(self):
        ability = parse("{1}: Draw a card. This ability functions only while in your graveyard.")
        self.assertEqual(("graveyard",), ability.zones)
        self.reject_widened(ability, "hand")

    def test_exclusion(self):
        ability = parse("{1}: Draw a card. This ability does not function in your graveyard.")
        self.assertTrue({"pregame", "outside_game"} <= set(ability.zones))
        self.reject_widened(ability, "graveyard")
        cost = "Exile this card from your hand or graveyard: Draw a card."
        self.assertEqual(("hand",), parse(cost + " This ability does not function in your graveyard.").zones)

    def test_repair284_activation_ActivationOrigins_movement(self):
        ability = parse("{1}: Scry 1. At the beginning of the next end step, return this card from your graveyard to the battlefield tapped.")
        self.assertEqual(("graveyard",), ability.zones)
        self.reject_widened(ability, "battlefield")
        self.assertEqual(("battlefield",), parse("Sacrifice this permanent: Return this card from your graveyard to the battlefield.").zones)
