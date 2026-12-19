"""November CR 605, 702.167 and 113.6 activation boundaries."""
import unittest
from types import SimpleNamespace

from quorune.abilities import ActivatedAbility, parse_activated_abilities
from quorune.rules.activation_costs import activation_choice_candidates


def parse(text):
    return parse_activated_abilities(card_name="Workshop", oracle_text=text)


class ActivationBoundaryTests(unittest.TestCase):
    def test_resolution_output_is_distinct_from_delayed_output(self):
        for effect, expected in (
            ("At the beginning of your next upkeep, add {G}.", False),
            ("You gain 1 life. When you do, add {R}.", False),
            ("Add {U}. At the beginning of your next upkeep, draw a card.", True),
            ("Add {W}. When you do, tap target creature.", True),
            ("Add {C}. Untap target creature.", False),
            ("Add {G}. If you control a Forest, instead draw a card.", False),
            ("Add {G}. If you control a Forest, instead add {R}.", True),
        ):
            with self.subTest(effect=effect):
                ability, = parse("{T}: " + effect)
                self.assertIs(expected, ability.mana_ability)
                self.assertIs(expected, ActivatedAbility.from_dict(ability.to_dict()).mana_ability)

    def test_source_zone_requires_source_instruction(self):
        for text, zone in (
            ("{B}: Return this card from your graveyard to the battlefield tapped.", "graveyard"),
            ("{1}: Return this card from exile to the battlefield.", "exile"),
            ("{1}: Return target card from exile to its owner's hand. Activate only as a sorcery.", "battlefield"),
            ("{1}: You gain 1 life. Activate only from exile.", "exile"),
            ("{1}: You gain 1 life. Activate only if this card is in your hand.", "hand"),
            ("{1}: Exile this permanent. Return this card from exile to the battlefield.", "battlefield"),
            ("Sacrifice this permanent: Return this card from your graveyard to the battlefield.", "battlefield"),
        ):
            with self.subTest(text=text):
                ability, = parse(text)
                self.assertEqual((zone,), ability.zones)

    def test_craft_exact_subtype_rechecks_both_zones(self):
        field, grave = parse("Craft with Goblin {2}")
        cards = {
            key: SimpleNamespace(
                object_id=key, ref=key, controller="A", owner="A", phased_out=False, subtype=subtype,
            )
            for key, subtype in (
                ("source", "goblin"), ("other", "goblin"), ("wrong", "goblinsmith"), ("dead", "goblin"),
            )
        }
        zones = {"battlefield": ["source", "other", "wrong"], "graveyard": ["dead"]}
        host = SimpleNamespace(
            state=SimpleNamespace(cards=cards, players={"A": SimpleNamespace(zones=zones)}),
            _effective_card_data=lambda card: {"type_line": card.subtype},
            _type_parts=lambda subtype: ({"creature"}, {subtype}, set()),
        )

        def candidates(ability):
            choice, = ActivatedAbility.from_dict(ability.to_dict()).choices
            return activation_choice_candidates(host, "A", cards["source"], choice, ability=ability)

        self.assertEqual(("other",), candidates(field))
        self.assertEqual(("dead",), candidates(grave))
        cards["other"].controller = "B"
        cards["dead"].owner = "C"
        self.assertEqual((), candidates(field))
        self.assertEqual((), candidates(grave))

    def test_craft_material_vocabulary_is_shared_with_reminders(self):
        for kind in ("Equipment", "Goblin", "Vehicle", "InventedKind"):
            bare = f"Craft with {kind} {{1}}"
            reminder = (
                f" ({{1}}, Exile this artifact, Exile another {kind} you control or a {kind} card "
                "from your graveyard: Return this card transformed under its owner's control.)"
            )
            with self.subTest(kind=kind):
                expected = () if kind == "InventedKind" else (kind.casefold(),) * 2
                for text in (bare, bare + reminder):
                    self.assertEqual(expected, tuple(a.choices[0].card_type for a in parse(text)))
