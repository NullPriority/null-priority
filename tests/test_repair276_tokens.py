import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from quorune.copy_value_types import CopySnapshot
from quorune.entry_copy import COPIABLE_ORACLE_FIELD
from quorune.token_creation import _token_specification_inputs
from quorune.token_creation_identity import (
    _new_token_definition, _preview_token_object, TokenCreationError,
)
from quorune.token_copy_runtime import _recipe_snapshot
from quorune.token_copy_recipes import TokenCopyExceptionSpec


class TokenProjectionTests(unittest.TestCase):
    def setUp(self):
        player = SimpleNamespace(zones={"battlefield": []})
        self.host = SimpleNamespace(
            state=SimpleNamespace(players={"A": player}, predefined_token_name_version=1),
            seats=["A", "B", "C"], card_db=Mock(),
            _type_parts=lambda line: (set(line.lower().split()), set(), set()),
        )
        self.raw = dict(oracle_id="base", printed_name="Model", annotations={},
                        characteristics={"type_line": "Creature", "colors": ["U"]})

    def plan(self, zone="battlefield", overrides=None):
        return _token_specification_inputs(
            self.host, "A", name="", quantity=1, tapped=False, attacking=None,
            attacking_groups=(), battle_protector=None, copy_of="old",
            copy_source_zone=zone, copy_snapshot=self.raw, characteristics=overrides,
            temporary_keywords=(), aura_target_ref=None,
        )[0]

    def test_projection(self):
        for key in ("flipped", "face_down", "phased_out", "phasing_record"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                CopySnapshot({COPIABLE_ORACLE_FIELD: "base", key: False})
            with self.assertRaises(TokenCreationError):
                self.plan(overrides={key: False})
            self.raw["annotations"] = {"copy_overrides": {key: False}}
            with self.assertRaises(TokenCreationError):
                self.plan()
            with self.assertRaises(TokenCreationError):
                _recipe_snapshot(self.host, self.raw, TokenCopyExceptionSpec())
            self.raw["annotations"] = {}
        first, = self.plan("exile")
        second, = self.plan("exile")
        self.assertEqual(first, second)
        first["copy_snapshot"]["characteristics"]["colors"].clear()
        self.assertEqual(["U"], second["copy_snapshot"]["characteristics"]["colors"])

    def test_repair276_tokens_TokenProjectionTests_preview(self):
        spec, = self.plan("graveyard")
        preview = _preview_token_object(self.host, "B", spec)
        self.assertEqual("B", preview.controller)
        self.assertFalse(preview.tapped or preview.face_down or preview.phased_out)
        with self.assertRaises(TokenCreationError):
            _preview_token_object(self.host, "B", dict(spec, copy_snapshot=[]))

    def test_repair276_tokens_TokenProjectionTests_types(self):
        for line in ("Artifact", "Battle", "Creature", "Enchantment", "Planeswalker", "Land"):
            self.raw["characteristics"]["type_line"] = line
            self.assertTrue(self.plan())
            self.assertEqual(line != "Land", bool(self.plan("stack")))
        for line in ("Kindred", "Artifact Instant", "Battle Sorcery"):
            self.raw["characteristics"]["type_line"] = line
            self.assertFalse(self.plan(overrides={"type_line": "Creature"}))
        self.raw["characteristics"]["type_line"] = ""
        self.assertFalse(self.plan("stack"))
        self.assertTrue(self.plan())

    def test_repair276_tokens_TokenProjectionTests_names(self):
        lookup = self.host.card_db.lookup
        _, _, data = _new_token_definition(self.host, "Treasure", {})
        self.assertTrue(data["copy_overrides"]["activated_abilities"])
        lookup.assert_not_called()
        lookup.return_value = SimpleNamespace(name="Tarmogoyf", oracle_id="goyf")
        self.assertEqual("goyf", _new_token_definition(self.host, "Tarmogoyf", {})[0])
        self.assertIsNone(_new_token_definition(self.host, "Tarmogoyf", {"power": "1"})[0])
        lookup.assert_called_once_with("Tarmogoyf", fuzzy=False, prefer_deck_cards=False)
