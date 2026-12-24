import unittest

from quorune.abilities import ActivatedAbility, parse_activated_abilities


def parse(text):
    return parse_activated_abilities(card_name="Workshop", oracle_text=text)


class AbilityJoinTests(unittest.TestCase):
    def test_closure273_join_abilities_AbilityJoinTests_scope(self):
        for text, zones in (
            ("{1}: Gain 1 life.", ("battlefield",)),
            ("Discard this card: Gain 1 life.", ("hand",)),
            ("Discard a card: Gain 1 life.", ("battlefield",)),
            ("{1}: Gain 1 life. Activate only from exile or your graveyard.", ("exile", "graveyard")),
            ("{1}: Gain 1 life. This ability functions only in your graveyard.", ("graveyard",)),
            ("{1}: You gain 1 life. At the beginning of the next end step, return this card from exile to the battlefield.", ("exile",)),
            ("{1}: Exile this permanent. Return this card from exile to the battlefield.", ("battlefield",)),
        ):
            with self.subTest(text=text):
                ability, = parse(text)
                self.assertEqual(zones, ability.zones)
        ability, = parse("{1}: Gain 1 life. This ability does not function in your graveyard.")
        self.assertNotIn("graveyard", ability.zones)
        self.assertTrue({"outside_game", "pregame", "battlefield"} <= set(ability.zones))

    def test_combined(self):
        for cost, delta in (("+2, -1", 1), ("-2, +2", 0), ("+1, -2, -1", -2)):
            ability, = parse(cost + ": Add {G}.")
            self.assertEqual(delta, ActivatedAbility.from_dict(ability.to_dict()).loyalty_delta)
            self.assertTrue(ability.compiled_cost)
            self.assertFalse(ability.mana_ability)

    def test_mana(self):
        for line, expected in (
            ("{T}: Add {G}. At the beginning of your next upkeep, if you control a Forest, draw a card.", True),
            ("{T}: Add {G}. If you control a Forest, draw a card instead.", False),
            ("{T}: Add {G}. Untap target land.", False),
            ("Mill two cards: Add {G}.", False),
            ("{T}: Add {G}.", True),
        ):
            with self.subTest(line=line):
                ability, = parse(line)
                self.assertIs(expected, ability.mana_ability)

    def test_routes(self):
        routes = parse("Craft with artifact and a creature {2}")
        self.assertEqual(4, len({a.ability_id for a in routes}))
        self.assertEqual(
            [(x, y) for x in ("battlefield", "graveyard") for y in ("battlefield", "graveyard")],
            [tuple(c.zone for c in a.choices) for a in routes],
        )
        for ability in routes:
            restored = ActivatedAbility.from_dict(ability.to_dict())
            self.assertTrue(restored.sorcery_speed and restored.exile_source)
            self.assertEqual(["artifact", "creature"], [c.card_type for c in restored.choices])
            for choice in restored.choices:
                self.assertEqual(choice.another, choice.zone == "battlefield")
        self.assertFalse(parse("Craft with artifact and a goblinsmith {2}"))
