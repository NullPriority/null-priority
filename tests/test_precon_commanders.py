"""Commander substitutions preserve the original MTGJSON inventory and printings."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from quorune.deck import DeckEntry
from quorune.mtgjson_precons import parse_mtgjson_deck_payload, resolve_precon_cards, save_precon_cache
from server.precon_catalog import PreconCatalog
from server.precon_commanders import alternate_commanders, select_precon_commander
from test_mtgjson_precons import _create_mini_scryfall_db, _sample_colorless_deck_payload


class PreconCommanderTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = _create_mini_scryfall_db(Path(folder.name) / "cards.sqlite3")
        self.addCleanup(self.db.close)
        payload = _sample_colorless_deck_payload()
        data = payload["data"]
        data["mainBoard"][0]["count"] = 98
        data["mainBoard"].append({
            "name": "Display alias", "count": 1, "setCode": "CMM", "number": "10",
            "identifiers": {"scryfallOracleId": "11111111-1111-1111-1111-111111111111"},
        })
        data["tokens"] = [{"name": "Goblin", "count": 1, "identifiers": {}}]
        precon = parse_mtgjson_deck_payload(
            payload, file_name="ConstructLegion_BRO",
            source_url="https://mtgjson.com/api/v5/decks/ConstructLegion_BRO.json",
        )
        self.assertIsNotNone(precon)
        self.precon = precon
        self.deck = resolve_precon_cards(precon, self.db).deck

    def test_catalog_selection_does_not_change_future_play_or_copy(self):
        cache = self.db.path.parent / "precons"
        save_precon_cache(cache, [self.precon])
        catalog = PreconCatalog(cache, self.db)
        key = self.precon.precon_id
        before = catalog.precon_detail(key)
        self.assertEqual(["Partner One"], before["alternate_commanders"])
        selected = catalog.deck_for_play(key, "Partner One")
        self.assertEqual(["Partner One"], selected.commanders)
        self.assertEqual(["Colorless Construct"], catalog.deck_for_play(key).commanders)
        self.assertEqual(["Colorless Construct"], catalog.clone_for_player(key).commanders)
        self.assertEqual(before, catalog.precon_detail(key))

    def test_split_printings_share_a_list_but_count_and_zone_changes_do_not(self):
        from server.precon_catalog import _precon_cardset_fingerprint
        original = resolve_precon_cards(self.precon, self.db)
        split = deepcopy(original)
        row = next(e for e in split.deck.entries if e.name == "Wastes")
        row.quantity -= 2
        split.deck.entries.append(DeckEntry("Wastes", quantity=2))
        expected = _precon_cardset_fingerprint(original, self.db)
        self.assertEqual(expected, _precon_cardset_fingerprint(split, self.db))
        split.deck.entries[-1].quantity = 1
        self.assertNotEqual(expected, _precon_cardset_fingerprint(split, self.db))
        split.deck.entries[-1].quantity = 2
        split.deck.entries[-1].board = "commander"
        self.assertNotEqual(expected, _precon_cardset_fingerprint(split, self.db))

    def test_snapshot_requires_matching_release_and_catalog(self):
        from server import precon_snapshot as snapshot

        root = self.db.path.parent
        cache = root / "precons"
        save_precon_cache(cache, [self.precon])
        path = root / "snapshot.json"
        stamp = root / ".quorune-build"
        stamp.write_text("first", encoding="ascii")
        with patch.object(snapshot, "_ROOT", root), patch.object(snapshot, "_SNAPSHOT", path):
            rows = {self.precon.precon_id: ["partial", {}, []]}
            path.write_text(json.dumps({"key": snapshot._key(cache, self.db), "rows": rows}), encoding="utf8")
            self.assertIn(self.precon.precon_id, snapshot.read_snapshot(cache, self.db))
            stamp.write_text("second", encoding="ascii")
            self.assertEqual({}, snapshot.read_snapshot(cache, self.db))
            stamp.write_text("first", encoding="ascii")
            (cache / "catalog.json").write_text("{}", encoding="utf8")
            self.assertEqual({}, snapshot.read_snapshot(cache, self.db))

    def test_banned_card_cannot_be_selected_even_with_matching_identity(self):
        self.assertEqual(["Partner One"], alternate_commanders(self.db, self.deck))
        # Change only the test-local catalog to verify revalidation at selection.
        with self.db.connection as connection:
            connection.execute(
                "UPDATE cards SET legalities_json = ? WHERE name = ?",
                ('{"commander":"banned"}', "Partner One"),
            )
        self.assertEqual([], alternate_commanders(self.db, self.deck))
        with self.assertRaises(ValueError):
            select_precon_commander(self.db, self.deck, "Partner One")

    def test_resolved_identity_only_swaps_board_markers(self):
        before = deepcopy(self.deck.to_dict())
        self.assertEqual(["Partner One"], alternate_commanders(self.db, self.deck))
        result = select_precon_commander(self.db, self.deck, "Partner One")
        self.assertEqual(["Partner One"], result.commanders)
        self.assertEqual(100, result.total_cards())
        self.assertEqual(["Partner One"], [row.name for row in result.entries if row.board == "commander"])
        self.assertIn("Colorless Construct", result.expanded(("mainboard",)))
        self.assertEqual(self.deck.expanded(), result.expanded())
        self.assertEqual([e.printing for e in self.deck.entries], [e.printing for e in result.entries])
        self.assertEqual([e for e in self.deck.entries if e.board == "tokens"],
                         [e for e in result.entries if e.board == "tokens"])
        result.entries[0].tags.append("local")
        result.metadata["precon_source"]["code"] = "changed"
        self.assertEqual(before, self.deck.to_dict())

    def test_default_preserves_original_designations_and_is_independent(self):
        for name in (None, "Colorless Construct"):
            with self.subTest(commander=name):
                result = select_precon_commander(self.db, self.deck, name)
                self.assertEqual(self.deck.to_dict(), result.to_dict())
                self.assertIsNot(self.deck.entries[0], result.entries[0])

    def test_external_alias_and_token_names_do_not_resolve_as_alternates(self):
        for name in ("", "Display alias", "Partner", "Goblin", "Island", "Wastes", "Background One"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                select_precon_commander(self.db, self.deck, name)

    def test_card_eligibility_color_identity_and_copy_limits(self):
        for other in ("Forest", "Partner One", "Unknown Spell"):
            with self.subTest(other=other):
                changed = deepcopy(self.deck)
                next(e for e in changed.entries if e.name == "Wastes").quantity -= 1
                changed.entries.append(DeckEntry(other))
                self.assertEqual([], alternate_commanders(self.db, changed))
                with self.assertRaises(ValueError):
                    select_precon_commander(self.db, changed, "Partner One")
        changed = deepcopy(self.deck)
        next(e for e in changed.entries if e.name == "Partner One").name = "Unsupported Relic"
        self.assertEqual([], alternate_commanders(self.db, changed))
        with self.assertRaises(ValueError):
            select_precon_commander(self.db, changed, "Unsupported Relic")
