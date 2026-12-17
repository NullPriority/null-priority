import unittest
from copy import deepcopy
from unittest.mock import patch

from common import load_assets
from quorune import CommanderSession, GameConfig
from quorune.commander import validate_commander_configuration


class ExplicitCommanderProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.first, cls.second = load_assets()
        cls.addClassCleanup(cls.db.close)

    def test_explicit_profile_matches_starting_seats(self):
        for seats, profile in (("AB", "commander_duel"), ("ABC", "commander_multiplayer")):
            with self.subTest(seats=seats):
                decks = dict.fromkeys(seats, self.first)
                config = GameConfig(profile=profile)
                self.assertEqual(profile, validate_commander_configuration(config, decks))

    def test_mismatch_rejected_before_seed_or_rules_load(self):
        for seats, profile in (("ABC", "commander_duel"), ("ABCDEF", "commander_duel"),
                               ("AB", "commander_multiplayer")):
            with self.subTest(seats=seats):
                decks = dict.fromkeys(seats, self.second)
                config = GameConfig(profile=profile, seed=19)
                before = deepcopy(config)
                message = "^Commander profile does not match starting player count$"
                with self.assertRaisesRegex(ValueError, message):
                    validate_commander_configuration(config, decks)
                with patch("quorune.session.load_default_capability_registry") as load:
                    with self.assertRaisesRegex(ValueError, message):
                        CommanderSession.create(self.db, decks, first_player="A", seed=20, config=config)
                    load.assert_not_called()
                self.assertEqual(before, config)
