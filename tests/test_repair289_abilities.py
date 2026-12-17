import unittest
from dataclasses import replace
from types import SimpleNamespace

from quorune.abilities import ActivatedAbility, parse_activated_abilities, activation_origin_allowed
from quorune.rules.activation.availability import activation_availability


def parse(text):
    ability, = parse_activated_abilities(card_name="Cache", oracle_text=text)
    return ActivatedAbility.from_dict(ability.to_dict())


class AbilityRoutes(unittest.TestCase):
    def scope(self, text, good, bad):
        ability = parse(text)
        self.assertTrue(activation_origin_allowed(ability, good))
        self.assertNotIn(bad, ability.zones)
        host = SimpleNamespace(state=SimpleNamespace(players={"A": None}))
        restored = replace(ability, zones=(*ability.zones, bad))
        self.assertEqual(("unavailable", "wrong_zone"), activation_availability(
            host, "A", SimpleNamespace(zone=bad), restored))

    def test_repair289_abilities_AbilityRoutes_heading(self):
        text = ("Landfall — Whenever a land enters, choose one: Draw a card.\n"
                "Choose one or more: Draw a card.\n{1}: Choose one: Draw a card.")
        self.assertEqual("ab3", parse(text).ability_id)

    def test_repair289_abilities_AbilityRoutes_scope(self):
        self.scope("{1}: Draw a card. Activate only if this permanent is on the battlefield.",
                   "battlefield", "graveyard")
        self.scope("{1}: Draw a card. This ability functions in all zones except your graveyard.",
                   "pregame", "graveyard")
        self.scope("{1}: Draw a card. This ability functions everywhere except in your graveyard.",
                   "outside_game", "graveyard")

    def test_repair289_abilities_AbilityRoutes_payment(self):
        self.scope("Discard this card: Draw a card.", "hand", "battlefield")
        self.scope("Discard a card: Draw a card.", "battlefield", "hand")
        for cost in ("Discard Cache, discard this card", "Sacrifice this permanent, exile Cache"):
            with self.assertRaisesRegex(ValueError, "Repeated source movement"):
                parse(cost + ": Draw a card.")

    def test_move(self):
        move = "Return this card from your graveyard to its owner's hand."
        self.scope("{1}: " + move, "graveyard", "hand")
        self.assertEqual(("battlefield",), parse("Sacrifice this permanent: " + move).zones)

    def test_repair289_abilities_AbilityRoutes_mana(self):
        delayed = "When you attack, if you control a Forest, untap target creature."
        self.assertTrue(parse("{T}: Add {G}. " + delayed).mana_ability)
        self.assertFalse(parse("{T}: Add {G}. Tap target creature. " + delayed).mana_ability)

    def test_craft_plural(self):
        routes = parse_activated_abilities(card_name="Cache", oracle_text="Craft with two Goblins {2}")
        self.assertEqual(4, len(routes))
        self.assertEqual([("battlefield", "goblin"), ("graveyard", "goblin")],
                         [(choice.zone, choice.card_type) for choice in routes[1].choices])
        for material in ("Goblin", "Unknowns", "Goblins and an artifact"):
            self.assertEqual((), parse_activated_abilities(
                card_name="Cache", oracle_text=f"Craft with two {material} {{2}}"))

    def test_fortify(self):
        ability = parse("Flying\nFortify {1}{G}")
        self.assertEqual("ab2", ability.ability_id)
        self.assertEqual("builtin:fortify", ability.builtin_semantic_key)
        self.assertEqual(["land"], ability.to_dict()["target_schema"]["types_all"])
        self.assertTrue(ability.sorcery_speed)
        self.assertEqual("builtin:equip", parse("Equip {2}").builtin_semantic_key)
        for text in ("Fortify {X}", "Fortify planeswalker {1}", "Fortify {1} or {2}",
                     "Solved — {2}: Draw a card."):
            self.assertEqual((), parse_activated_abilities(card_name="Cache", oracle_text=text))
