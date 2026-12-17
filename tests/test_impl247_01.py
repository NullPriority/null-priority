from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.card_printing import CardPrinting
from quorune.carddb import CardRecord
from quorune.commander_pairing import validated_commander_counts
from quorune.deck import DeckDefinition, DeckEntry, DeckLoader, CommanderDeckConstraints
from quorune.designated_construction import printed_identity


class ConstructionTests(unittest.TestCase):
    def setUp(self):
        self.card = CardRecord(
            oracle_id="leader", name="Leader", mana_cost="", mana_value=0,
            type_line="Legendary Creature — Wizard", oracle_text="", power="1",
            toughness="1", loyalty=None, defense=None, colors=(), color_identity=(),
            keywords=(), produced_mana=(), layout="normal", released_at="2020-01-01",
            legalities={"commander": "legal"}, faces=(), raw={},
        )
        self.db = SimpleNamespace(lookup=lambda name: self.card)
        self.deck = DeckDefinition("Deck", [DeckEntry("Leader", board="commander")], ["Leader"])

    def test_face_identity_ignores_labels_and_obeys_indicator_order(self):
        front = {"name": "Leader {B}", "mana_cost": "{W/U}", "oracle_text": "Extort ({W/B})"}
        back = {"name": "Other", "oracle_text": "{G/P}: Add {C}."}
        raw = {"card_faces": [{"name": "Leader"}, {"name": "Other", "color_indicator": ["R"]}]}
        card = replace(self.card, faces=(front, back), layout="transform", raw=raw,
                       oracle_text="Leader {B}: Extort ({W/B})\n//\nOther: {G/P}: Add {C}.")
        self.assertEqual(printed_identity(card), frozenset("WUGR"))
        constraints = CommanderDeckConstraints.from_commanders([card])
        self.assertTrue(constraints.permits_identity(replace(self.card, mana_cost="{R}")))
        self.assertFalse(constraints.permits_identity(replace(self.card, mana_cost="{B}")))
        raw["card_faces"].reverse()
        self.assertEqual(printed_identity(card), frozenset("WUG"))
        self.assertEqual(constraints.colors, frozenset("WUGR"))

    def test_cost_and_text_cannot_form_one_symbol(self):
        card = replace(self.card, mana_cost="{W", oracle_text="} Red and green.", color_identity=("U",))
        self.assertEqual(printed_identity(card), frozenset("U"))

    def test_unregistered_pregame_choice_fails_review_and_setup(self):
        text = "If Leader is your commander, choose a color before the game begins."
        self.card = replace(self.card, oracle_text=text)
        self.deck.metadata["commander_color"] = "R"
        issues = DeckLoader(self.db).validate_commander_deck(self.deck, expected_size=1)
        self.assertTrue(any("pregame commander color" in issue for issue in issues))
        with self.assertRaisesRegex(ValueError, "pregame commander color"):
            validated_commander_counts(self.db, None, self.deck)
        self.card = replace(self.card, oracle_text=f"({text})")
        self.assertEqual(validated_commander_counts(self.db, None, self.deck), {"Leader": 1})

    def test_forbidden_slots_precede_snapshot_approval(self):
        for line in ("Dungeon", "Plane — Test", "Phenomenon", "Kindred — Elf", "Kindred // Instant"):
            self.card = replace(self.card, type_line=line)
            with self.subTest(line=line):
                with self.assertRaises(ValueError):
                    validated_commander_counts(self.db, None, self.deck)
                for board in ("mainboard", "commander", "companion", "sideboard"):
                    deck = DeckDefinition("Deck", [DeckEntry("Leader", board=board)], [])
                    issues = DeckLoader(self.db).commander_legality_issues(deck)
                    self.assertEqual([item["code"] for item in issues], ["commander_invalid_card_type"])
        for line in ("Planeswalker — Test", "Creature — Dungeon", "Kindred Instant", "Kindred Enchantment"):
            self.card = replace(self.card, type_line=line)
            self.assertEqual(DeckLoader(self.db).commander_legality_issues(self.deck), [])

    def test_printings_cannot_override_oracle_legality(self):
        for code in ("abc", "xyz"):
            self.deck.entries[0].printing = CardPrinting(set_code=code, collector_number="101")
            for status in ("legal", "banned", "unknown"):
                self.card = replace(self.card, legalities={"commander": status})
                issues = DeckLoader(self.db).commander_legality_issues(self.deck)
                self.assertEqual([issue["legality"] for issue in issues], [] if status == "legal" else [status])
                self.assertFalse(any(issue["confirmable"] for issue in issues))

    def test_archenemy_commander_uses_two_life_owners(self):
        from quorune.commander import StartingLife
        from quorune.model import GameConfig

        config = GameConfig(format_name="archenemy_commander", archenemy_seat="C")
        plan = StartingLife.resolve(config, "DCBA")
        self.assertEqual(plan, StartingLife.resolve(config, "ABCD"))
        self.assertEqual(plan.totals, (("A", 60), ("C", 60)))
        self.assertEqual([plan.for_player(seat) for seat in "ABCD"], [60] * 4)
        for role in (None, "E"):
            with self.assertRaises(ValueError):
                StartingLife.resolve(replace(config, archenemy_seat=role), "ABCD")

    def test_deck_grant_does_not_change_identity_or_copy_limit(self):
        from quorune.designated_construction import ConstructionGrant, DesignatedConstructionSpec

        constraints = CommanderDeckConstraints(
            frozenset("U"), (DesignatedConstructionSpec(ConstructionGrant.SHARED_SPELL_COLOR),)
        )
        spell = replace(self.card, type_line="Instant", mana_cost="{R}")
        other = replace(spell, mana_cost="{G}")
        self.assertEqual(constraints.invalid_inclusions([spell]), ())
        self.assertFalse(constraints.permits_identity(spell))
        self.assertEqual(constraints.invalid_inclusions([spell, other]), (spell, other))
        self.assertEqual(constraints.colors, frozenset("U"))
        self.assertIsNotNone(constraints.copy_issue(spell, 2))
        self.assertIsNone(constraints.copy_issue(replace(spell, type_line="Basic Land — Island"), 2))

    def test_variant_setup_projects_life_in_seating_order(self):
        from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup

        schemes = tuple(Card(str(i), f"Scheme {i}", Kind.SCHEME, nontraditional=True) for i in range(20))
        seats = (Seat("D"), Seat("C", schemes), Seat("A"), Seat("B"))
        plan = VariantSetup.resolve(Profile.ARCHENEMY_COMMANDER, seats, 12, archenemy="C")
        self.assertEqual(plan.life_pools, ((("C",), 60), (("D", "A", "B"), 60)))
        self.assertEqual(plan, VariantSetup.resolve(Profile.ARCHENEMY_COMMANDER, seats, 12, archenemy="C"))
        ordinary = VariantSetup.resolve(Profile.ARCHENEMY, seats, 12, archenemy="C")
        self.assertEqual(ordinary.life_pools, ((("D",), 20), (("C",), 40), (("A",), 20), (("B",), 20)))
        for profile, total in ((Profile.COMMANDER, 40), (Profile.CONSTRUCTED, 20)):
            game = VariantSetup.resolve(profile, (Seat("Z"), Seat("A")), 1)
            self.assertEqual(game.life_pools, ((("Z",), total), (("A",), total)))
