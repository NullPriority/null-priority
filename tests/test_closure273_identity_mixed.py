"""CR 903.4f at the Equipment characteristic boundary."""

import unittest
from unittest.mock import patch

import test_commander_complement_protection as plate_cases
from inherited_composition_fixture import InheritedNativeFixture
from quorune.designated_construction import IdentitySnapshot
from quorune.semantic_runtime.context import SemanticNodeError


class MixedIdentityTests(InheritedNativeFixture, unittest.TestCase):
    scene = plate_cases.CommanderComplementProtectionTests.make_scene
    protections = plate_cases.CommanderComplementProtectionTests.protections
    equip = plate_cases.CommanderComplementProtectionTests.equip
    action_named = plate_cases.CommanderComplementProtectionTests.action_named

    @classmethod
    def setUpClass(cls):
        plate_cases.CommanderComplementProtectionTests.setUpClass.__func__(cls)

    def check_identity(self, absent, expected):
        game, plate, bearer, *_ = self.scene(903406)
        for card in game.state.cards.values():
            if card.owner == "A" and card.is_commander:
                if absent:
                    card.commander_designation_id = None
                    card.is_commander = False
                else:
                    card.initial_identity = IdentitySnapshot(card.oracle_id, ())
        if absent:
            game.state.commander_oracle_ids["A"] = []
        self.checkpoint(game)
        self.equip(game, plate, bearer, ability=3, generic=5)
        for current in (game, self.replay(game, load=True)):
            for stat in ("power", "toughness"):
                self.assertEqual(5, current.engine._numeric_stat(bearer.object_id, stat))
            self.assertEqual(expected, self.protections(current, bearer))
            self.assertEqual(set(), current.engine._commander_identity("A"))

    def test_absent_commander_preserves_only_stats(self):
        self.check_identity(True, set())

    def test_defined_colorless_protects_from_all_colors(self):
        self.check_identity(False, set("WUBRG"))

    def test_missing_or_invalid_resolver_is_not_absence(self):
        for resolver in (None, lambda seat: frozenset({"C"}), lambda seat: []):
            game, plate, bearer, *_ = self.scene(903407)
            plate.attached_to = bearer.object_id
            with self.subTest(resolver=resolver), patch.object(
                type(game.engine), "_registered_commander_identity", new=(
                    None if resolver is None else staticmethod(resolver)
                ),
            ), self.assertRaises(SemanticNodeError):
                self.protections(game, bearer)
