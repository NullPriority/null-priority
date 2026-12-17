"""Import and Commander admission checks only. No Planechase gameplay credit."""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quorune.deck import DeckDefinition, DeckLoader, fetch_moxfield_deck, parse_moxfield_json


def board():
    return {
        "name": "Azami",
        "commanders": [{"name": "Azami, Lady of Scrolls", "quantity": 1}],
        "mainboard": [{"name": "Island", "quantity": 99}],
    }


class PlanarFormatImportTests(unittest.TestCase):
    def test_optional_labels_preserve_inner_board_and_identifiers(self):
        leaf = {**board(), "id": 11, "publicId": "deck-id", "format": "Commander"}
        direct = parse_moxfield_json(leaf, source="original")
        for value in (None, "", "   ", "Commander"):
            with self.subTest(value=value):
                root = {"data": {"deck": leaf}, "id": 99, "format": value}
                imported = parse_moxfield_json(root, source="original")
                self.assertEqual(direct.to_dict(), imported.to_dict())
                self.assertIsNone(imported.commander_format_issue())
        unlabeled = parse_moxfield_json({"data": {"deck": board()}})
        self.assertNotIn("format", unlabeled.metadata)
        self.assertIsNone(unlabeled.commander_format_issue())

    def test_each_enclosing_declaration_survives_repeated_import(self):
        for wrapper, nested in (("deck", "data"), ("data", "deck")):
            for value in (" Planechase ", "Commander+Planechase", False, 0, [], {}):
                for level in range(3):
                    with self.subTest(wrapper=wrapper, value=value, level=level):
                        leaf = {**board(), "format": "Commander"}
                        middle = {nested: leaf, "format": " Commander "}
                        root = {wrapper: middle, "format": "commander"}
                        (root, middle, leaf)[level]["format"] = value
                        before = deepcopy(root)
                        parsed = parse_moxfield_json(root, source="private-source")
                        wire = json.loads(json.dumps(parsed.to_dict()))
                        replay = DeckDefinition.from_dict({**wire, "format": "Commander"})
                        self.assertEqual(before, root)
                        self.assertEqual(wire, replay.to_dict())
                        self.assertEqual(value, replay.metadata["format"])
                        self.assertIs(type(value), type(replay.metadata["format"]))
                        self.assertEqual(100, replay.total_cards())
                        issue = replay.commander_format_issue()
                        self.assertIn("declares format" if isinstance(value, str) else "wrong type", issue)
                        self.assertNotIn("private-source", issue)
                        self.assertNotIn("Azami", issue)

    def test_serialized_outer_label_cannot_be_discarded_or_clear_inner_conflict(self):
        base = parse_moxfield_json(board()).to_dict()
        for outer, inner in (
            ("Planechase", "Commander"),
            ("Commander", "Planechase"),
            ("Planechase", None),
            ("  ", "Planechase"),
            (None, "Planechase"),
        ):
            with self.subTest(outer=outer, inner=inner):
                raw = {**base, "metadata": {"format": inner, "id": "kept"}, "format": outer}
                before = deepcopy(raw)
                restored = DeckDefinition.from_dict(raw)
                self.assertEqual(before, raw)
                self.assertEqual({"format": "Planechase", "id": "kept"}, restored.metadata)
                self.assertIn("planechase", restored.commander_format_issue())
                self.assertEqual(restored, DeckDefinition.from_dict(restored.to_dict()))

    def test_cached_and_fresh_moxfield_declarations_match_without_text_fallback(self):
        payload = {"format": "Planechase", "data": {"deck": board()}}
        with tempfile.TemporaryDirectory() as directory:
            with patch("quorune.deck._read_public_deck_export",
                       return_value=(json.dumps(payload), "application/json")) as fetch:
                fresh = fetch_moxfield_deck("PlanarDeckProbe", cache_dir=directory)
                cached = fetch_moxfield_deck("PlanarDeckProbe", cache_dir=directory)
                fetch.assert_called_once()
            self.assertIn("planechase", fresh.commander_format_issue())
            self.assertEqual(fresh.commander_format_issue(), cached.commander_format_issue())
            self.assertEqual(fresh.entries, cached.entries)


class PlanarAdmissionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import load_assets

        cls.db, _, _ = load_assets()
        cls.addClassCleanup(cls.db.close)
        cls.loader = DeckLoader(cls.db)

    def test_upload_validation_and_session_share_the_imported_format(self):
        from quorune.commander import validate_commander_configuration
        from quorune.model import GameConfig
        from quorune.session import CommanderSession
        from server.room_deck_routes import StoreConflict, _validate_upload

        with tempfile.TemporaryDirectory() as directory:
            good = Path(directory) / "standard.json"
            good.write_text(json.dumps({"format": " Commander ", "deck": board()}), encoding="utf-8")
            valid = self.loader.load(good)
            self.assertEqual(" Commander ", valid.metadata["format"])
            self.assertEqual([], _validate_upload(self.loader, valid))
            for schema, payload in (
                ("nested", {"data": {"format": "Planechase", "deck": board()}}),
                ("saved", {**valid.to_dict(), "format": "Planechase"}),
            ):
                with self.subTest(schema=schema):
                    bad = Path(directory) / "private.json"
                    bad.write_text(json.dumps(payload), encoding="utf-8")
                    blocked = self.loader.load(bad)
                    self.assertEqual(valid.entries, blocked.entries)
                    before = deepcopy(blocked.to_dict())
                    with self.assertRaisesRegex(StoreConflict, "declares format 'planechase'") as error:
                        _validate_upload(self.loader, blocked)
                    self.assertNotIn("private.json", str(error.exception))
                    self.assertNotIn("Azami", str(error.exception))
                    for seats, profile in (("AB", "commander_duel"), ("ABCD", "commander_multiplayer")):
                        sources = {seat: good for seat in seats}
                        sources[seats[-1]] = bad
                        config = GameConfig(seed=901, semantic_policy="trusted_only")
                        decks = {seat: valid for seat in seats}
                        self.assertEqual(profile, validate_commander_configuration(config, decks))
                        decks[seats[-1]] = blocked
                        original = deepcopy(config)
                        with patch.object(CommanderSession, "create") as create:
                            with self.assertRaisesRegex(ValueError, f"{seats[-1]} deck validation failed: .*planechase"):
                                CommanderSession.from_sources(self.db, sources, config=config, seed=902)
                            create.assert_not_called()
                        with patch("quorune.session.load_default_capability_registry") as registry:
                            with self.assertRaisesRegex(ValueError, "declares format 'planechase'"):
                                CommanderSession.create(
                                    self.db, decks, first_player="A", config=config, seed=902,
                                )
                            registry.assert_not_called()
                        self.assertEqual(original, config)
                    self.assertEqual(before, blocked.to_dict())

    def test_unchanged_card_list_cannot_reuse_prepared_rules_after_format_change(self):
        from quorune.commander import initial_commander_state
        from quorune.commander_pairing import validated_commander_counts
        from quorune.model import GameConfig
        from quorune.session import CommanderSession, PreparedSessionRules
        from unittest.mock import create_autospec

        valid = parse_moxfield_json({"format": "Commander", "deck": board()})
        self.assertEqual({"Azami, Lady of Scrolls": 1}, validated_commander_counts(self.db, None, valid))
        altered = DeckDefinition.from_dict({**valid.to_dict(), "format": "Planechase"})
        self.assertEqual(valid.entries, altered.entries)
        with self.assertRaisesRegex(ValueError, "declares format 'planechase'"):
            validated_commander_counts(self.db, None, altered)
        decks = {"A": valid, "B": altered}
        prepared = create_autospec(PreparedSessionRules, instance=True)
        for policy in ("arbitrate_or_pause", "trusted_only"):
            with self.subTest(policy=policy):
                config = GameConfig(seed=9901, semantic_policy=policy)
                before = deepcopy(config)
                with self.assertRaisesRegex(ValueError, "declares format 'planechase'"):
                    initial_commander_state(self.db, decks, config=config)
                self.assertEqual(before, config)
                with self.assertRaisesRegex(ValueError, "declares format 'planechase'"):
                    CommanderSession.create(
                        self.db, decks, first_player="B", config=config, seed=9902,
                        prepared_rules=prepared,
                    )
                prepared._copy_for.assert_not_called()
                self.assertEqual(before, config)
