"""Tests for P1-5 Unfinity CR 123 sticker sheets and honest IR lowering."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.abilities import _parse_activated_line
from quorune.carddb import CardDatabase
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.name_stickers import Marker, MarkerKind
from quorune.rules.stickers import (
    available_reviewed_sheet_ids,
    is_sticker_sheet_type_line,
    is_sticker_slot_line,
    parse_sticker_sheet_text,
    parse_sticker_slot_line,
    resolve_slot_marker,
    sheet_slot_coverage,
    sticker_sheet_spec,
    validate_outside_the_game_sheet,
)

P1_5_SHEETS = (
    "Playable Delusionary Hydra",
    "Ancestral Hot Dog Minotaur",
    "Deep-Fried Plague Myr",
    "Eldrazi Guacamole Tightrope",
    "Misunderstood Trapeze Elf",
    "Narrow-Minded Baloney Fireworks",
    "Phyrexian Midway Bamboozle",
    "Unassuming Gelatinous Serpent",
    "Unglued Pea-Brained Dinosaur",
    "Unsanctioned Ancient Juggler",
)

EXPECTED_GRANT_SHEETS = {
    "Ancestral Hot Dog Minotaur": (1, 3, "Flying"),
    "Eldrazi Guacamole Tightrope": (0, 2, "Haste"),
    "Misunderstood Trapeze Elf": (1, 3, "Hexproof"),
    "Narrow-Minded Baloney Fireworks": (1, 3, "Vigilance, reach"),
    "Unsanctioned Ancient Juggler": (1, 4, "Indestructible"),
}

CARD_DB_PATH = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    os.environ.get(
        "MTG_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    ),
)


class StickerSheetUnitTests(unittest.TestCase):
    def test_type_line_and_prefix_detection(self) -> None:
        self.assertTrue(is_sticker_sheet_type_line("Stickers"))
        self.assertTrue(is_sticker_sheet_type_line("  stickers  "))
        self.assertFalse(is_sticker_sheet_type_line("Creature — Goblin Guest"))
        self.assertFalse(is_sticker_sheet_type_line(""))
        self.assertTrue(is_sticker_slot_line("{TK}{TK} — {T}: Draw a card, then discard a card."))
        self.assertTrue(is_sticker_slot_line("{TK}{TK}{TK} — 4/4"))
        self.assertFalse(is_sticker_slot_line("{W}, {T}: You get {TK}."))
        self.assertFalse(is_sticker_slot_line("Landfall — Draw a card."))

    def test_parse_slot_line_positive_and_fail_closed(self) -> None:
        ability = parse_sticker_slot_line("{TK}{TK} — {T}: Draw a card, then discard a card.")
        self.assertEqual(ability.kind, MarkerKind.ABILITY)
        self.assertEqual(ability.ticket_cost, 2)
        self.assertEqual(ability.body, "{T}: Draw a card, then discard a card.")
        self.assertIsNone(ability.power)
        self.assertIsNone(ability.toughness)

        stats = parse_sticker_slot_line("{TK}{TK}{TK}{TK}{TK} — 6/9")
        self.assertEqual(stats.kind, MarkerKind.STATS)
        self.assertEqual(stats.ticket_cost, 5)
        self.assertEqual((stats.power, stats.toughness), (6, 9))

        for bad in (
            "",
            "{T}: Draw a card.",
            "{TK}{TK} - 1/4",
            "{TK}{TK} — ",
            "{TK}{E} — Flying",
            "{TK} — Flying",
            "1/4",
            "Flying",
        ):
            with self.subTest(bad=bad):
                if bad == "{TK} — Flying":
                    parsed = parse_sticker_slot_line(bad)
                    self.assertEqual(parsed.ticket_cost, 1)
                else:
                    with self.assertRaises(ValueError):
                        parse_sticker_slot_line(bad)

    def test_parse_sheet_text_requires_two_abilities_then_two_stats(self) -> None:
        valid = (
            "{TK}{TK} — Haste\n"
            "{TK}{TK}{TK}{TK}{TK} — Draw a card.\n"
            "{TK}{TK} — 1/4\n"
            "{TK}{TK}{TK} — 5/3"
        )
        abilities, stats = parse_sticker_sheet_text(valid)
        self.assertEqual(len(abilities), 2)
        self.assertEqual(len(stats), 2)

        reordered = (
            "{TK}{TK} — 1/4\n"
            "{TK}{TK} — Haste\n"
            "{TK}{TK}{TK}{TK}{TK} — Draw a card.\n"
            "{TK}{TK}{TK} — 5/3"
        )
        with self.assertRaises(ValueError):
            parse_sticker_sheet_text(reordered)

        with self.assertRaises(ValueError):
            parse_sticker_sheet_text("{TK}{TK} — Haste\n{TK}{TK} — 1/4")

    def test_activated_parser_ignores_sticker_slot_prefixes(self) -> None:
        self.assertEqual(
            _parse_activated_line(
                "{TK}{TK} — {T}: Draw a card, then discard a card.",
                0,
                "Playable Delusionary Hydra",
                (),
            ),
            (),
        )
        self.assertEqual(
            _parse_activated_line(
                "{TK}{TK} — {T}: Add {2}. Spend this mana only to cast creature spells.",
                0,
                "Unglued Pea-Brained Dinosaur",
                (),
            ),
            (),
        )
        normal = _parse_activated_line(
            "{W}, {T}: You may put a sticker on a creature you own that entered this turn.",
            0,
            "Park Bleater",
            (),
        )
        self.assertEqual(len(normal), 1)
        self.assertEqual(normal[0].cost_text, "{W}, {T}")

    def test_reviewed_sheet_ids_count(self) -> None:
        self.assertEqual(len(available_reviewed_sheet_ids()), 10)


@unittest.skipUnless(os.path.exists(CARD_DB_PATH), "Pinned card DB unavailable")
class StickerSheetPinnedCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(CARD_DB_PATH)
        cls.registry = load_default_capability_registry()

    def test_all_ten_p1_5_sheets_validated_and_rejected_as_game_cards(self) -> None:
        total_supported = 0
        total_unimplemented = 0
        for name in P1_5_SHEETS:
            with self.subTest(sheet=name):
                record = self.db.lookup(name, fuzzy=False)
                self.assertEqual(record.type_line, "Stickers")
                self.assertEqual(record.legalities.get("commander"), "legal")
                with self.assertRaises(GameRuleError):
                    validate_outside_the_game_sheet(record)

                spec = sticker_sheet_spec(record)
                self.assertTrue(spec.reviewed)
                self.assertEqual(spec.name, name)
                self.assertEqual(len(spec.name_stickers), 3)
                self.assertEqual(len(spec.ability_slots), 2)
                self.assertEqual(len(spec.stats_slots), 2)
                self.assertEqual(len(spec.coverage), 4)

                # Every stats slot yields a real Marker.
                for idx in range(2):
                    marker = resolve_slot_marker(record.oracle_id, MarkerKind.STATS, idx)
                    self.assertIsInstance(marker, Marker)
                    self.assertEqual(marker.tickets, spec.stats_slots[idx].ticket_cost)
                    self.assertEqual(
                        marker.stats,
                        (spec.stats_slots[idx].power, spec.stats_slots[idx].toughness),
                    )

                # All 20 printed ability slots are runtime-supported via _GRANTS or sticker_ability_grants.
                for entry in sheet_slot_coverage(record.oracle_id):
                    if entry.kind is not MarkerKind.ABILITY:
                        continue
                    if entry.runtime_supported:
                        total_supported += 1
                        marker = resolve_slot_marker(
                            record.oracle_id, MarkerKind.ABILITY, entry.slot
                        )
                        self.assertEqual(marker.key, entry.marker_key)
                        self.assertEqual(marker.tickets, entry.tickets)
                        self.assertEqual(marker.keyword, entry.text)
                        if name in EXPECTED_GRANT_SHEETS and entry.slot == EXPECTED_GRANT_SHEETS[name][0]:
                            expected_slot, expected_cost, expected_text = EXPECTED_GRANT_SHEETS[name]
                            self.assertEqual(
                                (entry.slot, entry.tickets, entry.text),
                                (expected_slot, expected_cost, expected_text),
                            )
                    else:
                        total_unimplemented += 1
                        self.assertIsNone(entry.marker_key)
                        with self.assertRaises(ValueError):
                            resolve_slot_marker(
                                record.oracle_id, MarkerKind.ABILITY, entry.slot
                            )

        self.assertEqual(total_supported, 20)
        self.assertEqual(total_unimplemented, 0)

    def test_drifted_printed_sheet_fails_closed(self) -> None:
        record = self.db.lookup("Playable Delusionary Hydra", fuzzy=False)
        drifted = replace(
            record,
            oracle_text=record.oracle_text.replace("{TK}{TK} — 1/5", "{TK} — 1/5"),
        )
        with self.assertRaises(GameRuleError):
            sticker_sheet_spec(drifted)

        ir = compile_oracle_card(
            drifted,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        data = ir.to_dict()
        self.assertEqual(data["material_residual_count"], 4)
        self.assertTrue(
            all(r["kind"] == "malformed_sticker_slot" for r in data["faces"][0]["residuals"])
        )

    def test_compile_oracle_card_all_ten_sheets_honest_outside_game(self) -> None:
        represented_residuals = 0
        unimplemented_residuals = 0
        for name in P1_5_SHEETS:
            with self.subTest(sheet=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                data = ir.to_dict()
                self.assertEqual(data["material_residual_count"], 4)
                self.assertEqual(data["status"], "unresolved")
                face = data["faces"][0]
                self.assertFalse(face["exact"])
                self.assertEqual(len(face["nodes"]), 4)
                for node in face["nodes"]:
                    self.assertEqual(node["kind"], "static_ability")
                    self.assertEqual(node["active_zone"], "outside_the_game")
                    self.assertEqual(node["event"], "sticker_placement")
                    self.assertFalse(node["lowerable"])
                    self.assertFalse(node["exact"])
                    self.assertIn("cr-123-sticker-sheet-outside-game", node["mechanics"])
                    self.assertEqual(len(node["residual_ids"]), 1)

                counts: dict[str, int] = {}
                for residual in face["residuals"]:
                    counts[residual["kind"]] = counts.get(residual["kind"], 0) + 1
                self.assertEqual(counts.get("sticker_slot_outside_game", 0), 4)
                self.assertEqual(counts.get("sticker_ability_unimplemented", 0), 0)
                represented_residuals += counts.get("sticker_slot_outside_game", 0)
                unimplemented_residuals += counts.get("sticker_ability_unimplemented", 0)

        self.assertEqual(represented_residuals, 40)
        self.assertEqual(unimplemented_residuals, 0)

    def test_unreviewed_sticker_sheet_fails_closed(self) -> None:
        record = self.db.lookup("Carnival Elephant Meteor", fuzzy=False)
        spec = sticker_sheet_spec(record)
        self.assertFalse(spec.reviewed)
        self.assertEqual(spec.coverage, ())

        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        data = ir.to_dict()
        self.assertEqual(data["material_residual_count"], 4)
        self.assertTrue(
            all(
                r["kind"] == "unreviewed_sticker_sheet"
                for r in data["faces"][0]["residuals"]
            )
        )


if __name__ == "__main__":
    unittest.main()
