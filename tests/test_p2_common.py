from __future__ import annotations

"""Unit tests for ``quorune.rules.p2_common`` shared helpers."""

from types import SimpleNamespace
import unittest

from quorune.external_entry_state_model import PERMANENT_CARD_TYPES
from quorune.model import CardInstance
from quorune.rules.p2_common import (
    PERMANENT_TYPES,
    apnap_order,
    card_subtypes,
    card_types,
    has_subtype,
    is_creature,
    is_instant_or_sorcery,
    is_land,
    non_empty_str,
    normalize_tokens,
    normalize_types,
    primary_types,
    require_nonneg_int,
    split_type_line,
    state_replay_hash,
)


class _StrSub(str):
    pass


class _IntSub(int):
    pass


class TestP2Common(unittest.TestCase):
    def test_p2c_permanent_types_reexports_core(self) -> None:
        self.assertIs(PERMANENT_TYPES, PERMANENT_CARD_TYPES)
        self.assertEqual(
            PERMANENT_TYPES,
            frozenset({"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}),
        )

    def test_p2c_normalize_tokens_casefold_and_filtering(self) -> None:
        self.assertEqual(
            normalize_tokens(["  Creature ", "", "   ", "ELF", 123, None, "Straße"]),
            frozenset({"creature", "elf", "strasse"}),
        )
        self.assertEqual(normalize_tokens(None), frozenset())
        self.assertEqual(normalize_tokens(()), frozenset())

    def test_p2c_normalize_tokens_rejects_bare_str_and_bytes(self) -> None:
        for bad in ("creature", b"creature", bytearray(b"abc")):
            with self.assertRaises(TypeError):
                normalize_tokens(bad)  # type: ignore[arg-type]

    def test_p2c_normalize_types_handles_iterables_and_type_lines(self) -> None:
        self.assertEqual(
            normalize_types(["Legendary", "  Creature ", ""]),
            frozenset({"legendary", "creature"}),
        )
        self.assertEqual(
            normalize_types("Legendary Creature — Elf Druid"),
            frozenset({"legendary", "creature"}),
        )
        self.assertEqual(
            normalize_types("Artifact -- Clue"),
            frozenset({"artifact"}),
        )
        self.assertEqual(normalize_types(None), frozenset())
        with self.assertRaises(TypeError):
            normalize_types(b"creature")  # type: ignore[arg-type]

    def test_p2c_split_type_line_separators_and_precedence(self) -> None:
        self.assertEqual(
            split_type_line("Legendary Creature — Elf Druid"),
            (frozenset({"legendary", "creature"}), frozenset({"elf", "druid"})),
        )
        self.assertEqual(
            split_type_line("Creature – Human Soldier"),
            (frozenset({"creature"}), frozenset({"human", "soldier"})),
        )
        self.assertEqual(
            split_type_line("Creature -- Goblin Shaman"),
            (frozenset({"creature"}), frozenset({"goblin", "shaman"})),
        )
        self.assertEqual(
            split_type_line("Creature - Wizard"),
            (frozenset({"creature"}), frozenset({"wizard"})),
        )
        self.assertEqual(
            split_type_line("Creature-Elf"),
            (frozenset({"creature"}), frozenset({"elf"})),
        )
        # Hyphenated subtypes stay intact when a stronger separator is present.
        self.assertEqual(
            split_type_line("Artifact Creature — Assembly-Worker"),
            (frozenset({"artifact", "creature"}), frozenset({"assembly-worker"})),
        )
        self.assertEqual(
            split_type_line("Artifact Creature -- Assembly-Worker"),
            (frozenset({"artifact", "creature"}), frozenset({"assembly-worker"})),
        )
        self.assertEqual(
            split_type_line("Artifact Creature - Assembly-Worker"),
            (frozenset({"artifact", "creature"}), frozenset({"assembly-worker"})),
        )

    def test_p2c_split_type_line_empty_split_cards_and_non_str(self) -> None:
        self.assertEqual(split_type_line("Instant"), (frozenset({"instant"}), frozenset()))
        self.assertEqual(split_type_line(""), (frozenset(), frozenset()))
        self.assertEqual(split_type_line("   "), (frozenset(), frozenset()))
        self.assertEqual(split_type_line(None), (frozenset(), frozenset()))
        self.assertEqual(split_type_line(42), (frozenset(), frozenset()))  # type: ignore[arg-type]
        self.assertEqual(
            split_type_line("Instant — Adventure // Creature — Human"),
            (frozenset({"instant", "creature"}), frozenset({"adventure", "human"})),
        )
        # Pure syntactic split does not reject non-vocabulary subtypes.
        self.assertEqual(
            split_type_line("Plane — Custom Realm"),
            (frozenset({"plane"}), frozenset({"custom", "realm"})),
        )

    def test_p2c_primary_types_inputs(self) -> None:
        self.assertEqual(
            primary_types("Basic Snow Land — Forest"),
            frozenset({"basic", "snow", "land"}),
        )
        self.assertEqual(
            primary_types({"type_line": "Legendary Artifact — Equipment"}),
            frozenset({"legendary", "artifact"}),
        )
        self.assertEqual(
            primary_types(SimpleNamespace(type_line="Sorcery — Arcane")),
            frozenset({"sorcery"}),
        )
        self.assertEqual(primary_types(None), frozenset())

    def test_p2c_card_types_precedence_and_object_kinds(self) -> None:
        # Mapping: card_types > types > type_line, including explicit empty list.
        self.assertEqual(
            card_types({"card_types": ["Creature"], "types": ["Land"], "type_line": "Instant"}),
            frozenset({"creature"}),
        )
        self.assertEqual(
            card_types({"types": ("Sorcery",), "type_line": "Instant"}),
            frozenset({"sorcery"}),
        )
        self.assertEqual(
            card_types({"card_types": [], "type_line": "Creature — Elf"}),
            frozenset(),
        )
        self.assertEqual(
            card_types({"card_types": "Legendary Enchantment — Aura"}),
            frozenset({"legendary", "enchantment"}),
        )
        self.assertEqual(
            card_types({"type_line": "Creature — Goblin"}),
            frozenset({"creature"}),
        )
        self.assertEqual(
            card_types(SimpleNamespace(card_types=("Artifact", "Land"))),
            frozenset({"artifact", "land"}),
        )
        self.assertEqual(
            card_types(SimpleNamespace(type_line="Planeswalker — Jace")),
            frozenset({"planeswalker"}),
        )
        self.assertEqual(card_types("Instant — Lesson"), frozenset({"instant"}))
        # Real CardInstance has no type_line/card_types/types fields; returns empty cleanly.
        inst = CardInstance(
            object_id="obj-1",
            ref="p1:1",
            oracle_id="ora-1",
            printed_name="Grizzly Bears",
            owner="p1",
            controller="p1",
            zone="battlefield",
        )
        self.assertEqual(card_types(inst), frozenset())
        self.assertEqual(card_types(None), frozenset())

    def test_p2c_card_subtypes_and_has_subtype(self) -> None:
        self.assertEqual(card_subtypes("Creature — Elf Druid"), frozenset({"elf", "druid"}))
        self.assertEqual(
            card_subtypes({"subtypes": ["Goblin", "SHAMAN"], "type_line": "Creature — Elf"}),
            frozenset({"goblin", "shaman"}),
        )
        self.assertEqual(
            card_subtypes({"subtypes": [], "type_line": "Creature — Elf"}),
            frozenset(),
        )
        self.assertEqual(
            card_subtypes({"subtypes": "Swamp Forest"}),
            frozenset({"swamp", "forest"}),
        )
        self.assertEqual(
            card_subtypes(SimpleNamespace(type_line="Artifact — Vehicle")),
            frozenset({"vehicle"}),
        )
        self.assertEqual(card_subtypes(None), frozenset())

        self.assertTrue(has_subtype("Creature — Elf Druid", "  elf "))
        self.assertTrue(has_subtype({"subtypes": ["Treasure"]}, "TREASURE"))
        self.assertFalse(has_subtype("Creature — Elf", "Goblin"))
        self.assertFalse(has_subtype("Creature — Elf", "   "))
        self.assertFalse(has_subtype("Creature — Elf", ""))

    def test_p2c_is_creature_exact_tokens_and_bool_flag(self) -> None:
        self.assertTrue(is_creature("Legendary Creature — Elf"))
        self.assertTrue(is_creature({"type_line": "Artifact Creature — Golem"}))
        self.assertTrue(is_creature({"is_creature": True, "type_line": "Artifact"}))
        self.assertFalse(is_creature({"is_creature": False, "type_line": "Creature — Elf"}))
        # Non-bool flag falls through to type extraction.
        self.assertTrue(is_creature({"is_creature": 1, "type_line": "Creature — Elf"}))
        self.assertFalse(is_creature({"is_creature": 1, "type_line": "Artifact"}))
        # Substring trap: "creature" only after dash or inside another word must be False.
        self.assertFalse(is_creature("Artifact — Creature"))
        self.assertFalse(is_creature("Noncreature"))
        self.assertTrue(is_creature(SimpleNamespace(type_line="Creature — Bear")))

    def test_p2c_is_land_exact_tokens_and_bool_flag(self) -> None:
        self.assertTrue(is_land("Basic Land — Forest"))
        self.assertTrue(is_land({"type_line": "Artifact Land"}))
        self.assertTrue(is_land({"is_land": True}))
        self.assertFalse(is_land({"is_land": False, "type_line": "Land"}))
        self.assertFalse(is_land("Enchantment — Landform"))
        self.assertFalse(is_land("Instant — Land"))
        self.assertTrue(is_land(SimpleNamespace(card_types=["Land", "Creature"])))

    def test_p2c_is_instant_or_sorcery(self) -> None:
        self.assertTrue(is_instant_or_sorcery("Instant"))
        self.assertTrue(is_instant_or_sorcery("Kindred Sorcery — Goblin"))
        self.assertTrue(is_instant_or_sorcery({"card_types": ["INSTANT"]}))
        self.assertTrue(is_instant_or_sorcery("Instant — Adventure // Creature — Human"))
        self.assertFalse(is_instant_or_sorcery("Creature — Human"))
        self.assertFalse(is_instant_or_sorcery("Artifact — Instant"))
        self.assertFalse(is_instant_or_sorcery(None))

    def test_p2c_non_empty_str_validation(self) -> None:
        self.assertEqual(non_empty_str("hello", "name"), "hello")
        self.assertEqual(non_empty_str("  keep spaces  ", "name"), "  keep spaces  ")
        self.assertEqual(non_empty_str("   ", "name", strip=False), "   ")
        for bad in ("", "   ", "\t\n", None, 123, _StrSub("ok")):
            with self.assertRaises(ValueError):
                non_empty_str(bad, "field_x")
        with self.assertRaises(ValueError):
            non_empty_str("", "field_x", strip=False)

    def test_p2c_require_nonneg_int_rejects_bool_and_subclasses(self) -> None:
        self.assertEqual(require_nonneg_int(0, "count"), 0)
        self.assertEqual(require_nonneg_int(42, "count"), 42)
        for bad in (-1, -100, True, False, 1.0, "0", None, _IntSub(1)):
            with self.assertRaises(ValueError):
                require_nonneg_int(bad, "count")

    def test_p2c_state_replay_hash_deterministic(self) -> None:
        h1 = state_replay_hash({"b": 2, "a": [1, "x"]})
        h2 = state_replay_hash({"a": [1, "x"], "b": 2})
        h3 = state_replay_hash({"a": [1, "y"], "b": 2})
        self.assertEqual(h1, h2)
        self.assertNotEqual(h1, h3)
        self.assertEqual(len(h1), 64)

    def test_p2c_apnap_order_rotation_and_errors(self) -> None:
        self.assertEqual(apnap_order(["p1", "p2", "p3", "p4"], "p3"), ("p3", "p4", "p1", "p2"))
        self.assertEqual(apnap_order(("p1", "p2"), "p1"), ("p1", "p2"))
        with self.assertRaises(ValueError):
            apnap_order([], "p1")
        with self.assertRaises(ValueError):
            apnap_order(["p1", "p2"], "p9")


if __name__ == "__main__":
    unittest.main()
