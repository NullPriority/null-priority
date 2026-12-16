import unittest

from common import ROOT  # noqa: F401
from quorune.compiler.turn_cast_grants import turn_cast_grant_handler
from quorune.semantic_runtime.turn_cast_grants import GrantedEscapeHandler, SemanticNodeError
from quorune.rules.casting.escape_grants import _escape_scope_matches
import test_underworld_breach_native as breach


TEXT = ("Each enchantment card in your graveyard has escape. The escape cost is equal to "
        "the card's mana cost plus exile three other cards from your graveyard.")


class GrantedEscapeScopeTests(unittest.TestCase):
    def test_closed_scope_and_price(self):
        _, descriptor, _ = turn_cast_grant_handler(TEXT)
        self.assertEqual(GrantedEscapeHandler().validate(descriptor).exile_count, 3)
        with self.assertRaises(SemanticNodeError):
            GrantedEscapeHandler().validate(dict(descriptor, required_card_type="artifact"))
        self.assertIsNone(turn_cast_grant_handler(TEXT.replace("three", "two")))

    def test_live_graveyard_characteristics(self):
        fixture = breach.UnderworldBreachNativeTests()
        type(fixture).setUpClass()
        self.addCleanup(type(fixture).tearDownClass)
        game = fixture.start(70213812)
        eligible = fixture.add(game.engine, "Impact Tremors", zone="graveyard")
        artifact = fixture.add(game.engine, "Sol Ring", zone="graveyard")
        _, descriptor, _ = turn_cast_grant_handler(TEXT)
        self.assertTrue(_escape_scope_matches(game.engine, eligible, descriptor))
        self.assertFalse(_escape_scope_matches(game.engine, artifact, descriptor))
        _, original, _ = turn_cast_grant_handler(TEXT.replace("enchantment", "nonland"))
        self.assertTrue(_escape_scope_matches(game.engine, artifact, original))
