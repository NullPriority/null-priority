import json
import unittest
from unittest.mock import patch

from quorune.record import authoritative_state_hash


class RestrictedNames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import test_entry_card_name_static_restrictions as fixture

        class Catalog(fixture.EntryCardNameStaticRestrictionsTests):
            pass

        build = fixture.build_fixture_database

        def with_pair(paths, database):
            # Neither constituent is a planeswalker. Only one is an artifact.
            cards = [
                ("Urza, Lord Protector", "Legendary Creature — Human Artificer"),
                ("The Mightstone and Weakstone", "Legendary Artifact — Powerstone"),
                ("Urza, Planeswalker", "Legendary Planeswalker — Urza"),
            ]
            path = database.with_name("meld.json")
            path.write_text(json.dumps({
                "schema_version": 1, "rulings": [],
                "cards": [
                    dict(name=name, layout="meld", type_line=line, oracle_id=f"meld-urza-{i}")
                    for i, (name, line) in enumerate(cards)
                ],
            }), encoding="utf-8")
            return build([*paths, path], database)

        with patch.object(fixture, "build_fixture_database", with_pair):
            Catalog.setUpClass()
        cls.addClassCleanup(Catalog.tearDownClass)
        cls.fixture = Catalog()

    def check_prompt(self, seed, traits, accepted, denied, canonical=None):
        from test_semantic_choice_characterization import SemanticChoiceCharacterizationTests

        game = self.fixture.session(seed)
        game.engine.permissions.invalidate_current()
        game.state.priority_player = None
        SemanticChoiceCharacterizationTests._begin_choice(self, game, {
            "op": "choose_card_name", "player": "A", "required_types": traits,
        })
        before = authoritative_state_hash(game.state)
        command = {"action_id": "choose", "card_name": accepted.lower()}
        self.assertFalse(game.act("pilot:B", command).ok)
        for value in denied:
            with self.subTest(ineligible=value):
                self.assertFalse(game.act("pilot:A", dict(command, card_name=value)).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual([canonical or accepted], [
            e.details["card_name"] for e in game.state.events if e.code == "card.name.chosen"
        ])

    def test_repair279_choice_RestrictedNames_flip(self):
        self.check_prompt(27901, ["Legendary", "Creature"], "Stabwhisker the Odious",
                          ["Nezumi Shortfang", "Island"])

    def test_repair279_choice_RestrictedNames_meld(self):
        front, stone, back = "Urza, Lord Protector", "The Mightstone and Weakstone", "Urza, Planeswalker"
        self.check_prompt(27902, ["Planeswalker"], back, [front, stone])
        self.check_prompt(27903, ["Artifact"], stone, [back, front])
        self.check_prompt(27904, ["Creature"], front, [back, stone])

    def test_insets(self):
        for i, (spell, main) in enumerate((
            ("Zoological Study", "Monster Manual"),
            ("Charring Bite", "Twinmaw Stormbrood"),
            ("Pest Friend", "Lluwen, Exchange Student"),
        )):
            self.check_prompt(27905+i, ["Sorcery"], spell, [main, main + " // " + spell])

    def test_interchangeable(self):
        self.check_prompt(27908, ["Legendary", "Creature"], "Rick, Steadfast Leader",
                          ["Rick, Steadfast Leaders", "Nezumi Shortfang"], "Greymond, Avacyn's Stalwart")
