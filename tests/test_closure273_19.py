import unittest

from quorune.abilities import parse_activated_abilities


class ActivationChecks(unittest.TestCase):
    def parse(self, text):
        ability, = parse_activated_abilities(card_name="Sample", oracle_text=text)
        return ability

    def test_explicit_pair(self):
        for zones in (("hand", "graveyard"), ("graveyard", "hand")):
            line = "{1}: You gain 1 life. Activate only from your %s or your %s." % zones
            self.assertEqual(self.parse(line).zones, zones)

    def test_return_origin(self):
        delayed = "At the beginning of the next end step, return this card from exile to the battlefield."
        self.assertEqual(self.parse("{1}: " + delayed).zones, ("exile",))
        self.assertEqual(self.parse("{1}: Exile this permanent. " + delayed).zones, ("battlefield",))
        back = "Return this card from your graveyard to your hand."
        self.assertEqual(self.parse("Sacrifice another creature: " + back).zones, ("graveyard",))
        self.assertEqual(self.parse("Sacrifice Sample: " + back).zones, ("battlefield",))

    def test_output_owner(self):
        for effect in (
            'This creature gains "Whenever this creature attacks, add {G}."',
            "You gain 1 life and when you do, add {G}.",
            "You gain 1 life, then at the beginning of your next upkeep, add {G}.",
        ):
            self.assertFalse(self.parse("{T}: " + effect).mana_ability)
        self.assertTrue(self.parse("{T}: Add {G}. When you do, you gain 1 life.").mana_ability)
