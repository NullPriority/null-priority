"""Display aliases never participate in game state or accepted commands."""

import copy
import unittest

if __package__:
    from . import aliases
else:
    import aliases


class AliasTests(unittest.TestCase):
    def test_frozen_benchmark_slots(self):
        names = ["Armory", "Sky patrol", "Cinder line", "Wing guard"]
        expected = ["Early Tram", "Noisy Workshop", "Sleepy Otter", "Local Baker"]
        self.assertEqual([aliases.deck_alias(name) for name in names], expected)
        self.assertEqual(aliases.legend(dict(type="benchmark", decks=names)),
                         [dict(input_slot=i, deck_alias=label)
                          for i, label in enumerate(expected)])

    def test_seat_rotation_repeated_pilots_and_game_metadata(self):
        names = ["a", "b", "a", "c"]
        header = dict(type="trial", decks=names, seed=121, policies=["old"] * 4)
        original = copy.deepcopy(header)
        table = aliases.legend(header)
        self.assertEqual(header, original)
        self.assertEqual(table[0]["deck_alias"], table[2]["deck_alias"])
        rotated = dict(header, decks=names[1:] + names[:1], seed=123, policies=["new"] * 4)
        self.assertEqual([r["deck_alias"] for r in aliases.legend(rotated)],
                         [r["deck_alias"] for r in table[1:] + table[:1]])

    def test_distinct_labels_even_on_hash_collisions(self):
        names = [f"deck-{i}" for i in range(len(aliases._LABELS))]
        self.assertLess(len(set(map(aliases.deck_alias, names))), len(names))
        assigned = aliases.deck_aliases(names)
        self.assertEqual(assigned, aliases.deck_aliases(reversed(names)))
        self.assertEqual(len(set(assigned.values())), len(names))
        for name in assigned.values():
            self.assertRegex(name, r"^[A-Z][a-z]+ [A-Z][a-z]+$")
        with self.assertRaisesRegex(ValueError, "too many"):
            aliases.deck_aliases([*names, "one more"])

    def test_untrusted_labels_are_never_echoed(self):
        header = dict(type="trial", decks=["=example()", "Café ☕"])
        self.assertEqual([row["seat"] for row in aliases.legend(header)], [0, 1])
        for row in aliases.legend(header):
            self.assertRegex(row["deck_alias"], r"^[A-Z][a-z]+ [A-Z][a-z]+$")
        for invalid in ["", "  ", "two\nlines", None, True, []]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                aliases.deck_alias(invalid)
        for kind, names in (("fault", ["a", "b"]), ("benchmark", []), ("trial", "a")):
            with self.assertRaises(ValueError):
                aliases.legend(dict(type=kind, decks=names))


if __name__ == "__main__":
    unittest.main()
