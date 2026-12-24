"""November CR 300.1 and 311.3–315.4 at the public characteristic boundary."""
import unittest

from quorune.characteristic_evaluation import type_parts
from quorune.type_subtype_vocabulary import (
    CARD_TYPES, CARD_TYPE_SUBTYPES, CORRELATED_CARD_TYPE_SUBTYPES, correlated_subtypes,
)


class PrintedFamilyTests(unittest.TestCase):
    def test_complete_type_inventory_without_extending_compiler(self):
        expected = (
            "artifact battle conspiracy creature dungeon enchantment instant kindred land "
            "phenomenon plane planeswalker scheme sorcery vanguard"
        ).split()
        self.assertCountEqual(expected, CARD_TYPES)
        self.assertCountEqual(expected, CORRELATED_CARD_TYPE_SUBTYPES)
        for kind in expected:
            with self.subTest(kind=kind):
                self.assertEqual(({kind}, set(), set()), type_parts(kind.title()))
        self.assertEqual((set(), set(), set()), type_parts("Equipment"))
        self.assertNotIn("equipment", CORRELATED_CARD_TYPE_SUBTYPES)
        self.assertTrue(set(CARD_TYPE_SUBTYPES).isdisjoint({
            "plane", "dungeon", "phenomenon", "vanguard", "scheme", "conspiracy",
        }))

    def test_plane_has_one_whole_known_phrase(self):
        for suffix, expected in (
            ("Serra’s   Realm", "serra's realm"),
            ("Alfava Metraxis", "alfava metraxis"),
            ("Outside Mutter's Spiral", "outside mutter's spiral"),
            ("The Dalek Asylum", "the dalek asylum"),
        ):
            with self.subTest(suffix=suffix):
                types, terms, supers = type_parts(f"Plane — {suffix}")
                self.assertEqual(({"plane"}, {expected}, set()), (types, terms, supers))
                self.assertEqual(terms, correlated_subtypes(terms | {"realm", "metraxis"}, types))
                terms.clear()
                self.assertEqual({expected}, type_parts(f"Plane — {suffix}")[1])
        for suffix in ("Realm", "Metraxis", "Alara Ravnica", "Serra’s Realm — Time"):
            with self.subTest(suffix=suffix), self.assertRaisesRegex(ValueError, "planar subtype"):
                type_parts(f"Plane — {suffix}")

    def test_planar_inventory_round_trips_as_whole_terms(self):
        names = (
            "The Abyss, Alara, Alfava Metraxis, Amonkhet, Androzani Minor, Antausia, Apalapucia, "
            "Arcavios, Arkhos, Avishkar, Azgol, Belenon, Bolas’s Meditation Realm, Capenna, Cridhe, "
            "The Dalek Asylum, Darillium, Dominaria, Earth, Echoir, Eldraine, Equilor, Ergamon, "
            "Fabacin, Fiora, Gallifrey, Gargantikar, Gobakhan, Horsehead Nebula, Ikoria, Innistrad, "
            "Iquatana, Ir, Ixalan, Kaldheim, Kamigawa, Kandoka, Karsus, Kephalai, Kinshala, Kolbahan, "
            "Kylem, Kyneth, The Library, Lorwyn, Luvion, Mars, Mercadia, Mirrodin, Moag, Mongseng, "
            "Moon, Muraganda, Necros, New Earth, New Phyrexia, Outside Mutter’s Spiral, Phyrexia, "
            "Pyrulea, Rabiah, Rath, Ravnica, Regatha, Segovia, Serra’s Realm, Shadowmoor, Shandalar, "
            "Shenmeng, Skaro, Spacecraft, Tarkir, Theros, Time, Trenzalore, Ulgrotha, Unknown Planet, "
            "Valla, Vryn, Wildfire, Xerex, Zendikar, Zhalfir"
        ).split(", ")
        terms = [name.lower().replace("’", "'") for name in names]
        self.assertCountEqual(terms, CORRELATED_CARD_TYPE_SUBTYPES["plane"])
        for name, term in zip(names, terms):
            with self.subTest(name=name):
                self.assertEqual(({"plane"}, {term}, set()), type_parts(f"Plane — {name}"))

    def test_dungeon_domain_is_optional_and_exact(self):
        self.assertEqual({"undercity"}, CORRELATED_CARD_TYPE_SUBTYPES["dungeon"])
        with self.assertRaisesRegex(ValueError, "dungeon subtype"):
            type_parts("Dungeon — Siege")

    def test_empty_families_reject_suffixes_before_combining_faces(self):
        for line, kind, supers, forbidden in (
            ("Phenomenon", "phenomenon", set(), "New Earth"),
            ("Vanguard", "vanguard", set(), "Avatar"),
            ("Ongoing Scheme", "scheme", {"ongoing"}, "Ongoing"),
            ("Conspiracy", "conspiracy", set(), "Hidden agenda"),
        ):
            with self.subTest(kind=kind):
                self.assertEqual(frozenset(), CORRELATED_CARD_TYPE_SUBTYPES[kind])
                self.assertEqual(({kind}, set(), supers), type_parts(line))
                for other_face in ("", " // Creature — Avatar"):
                    with self.assertRaisesRegex(ValueError, "no subtypes"):
                        type_parts(f"{line} — {forbidden}{other_face}")
                self.assertEqual(set(), correlated_subtypes({"Siege", forbidden}, {kind}))
                self.assertEqual({"Siege"}, correlated_subtypes({"Siege"}, {"battle", kind}))
        self.assertEqual(
            ({"scheme", "creature"}, {"time lord"}, {"ongoing"}),
            type_parts("Ongoing Scheme // Creature — Time Lord"),
        )
