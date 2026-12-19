import unittest
from types import SimpleNamespace

from common import ROOT  # noqa: F401
from quorune.compiler.keyword_templates import keyword_mechanics, keyword_query_qualifier
from quorune.compiler.public_state_queries import fixed_battlefield_query_subject
from quorune.rules.combat_keyword_share import shared_creature_keywords


class AddedKeywords(unittest.TestCase):
    def test_variable_definition_belongs_to_one_ward(self):
        live = "Ward {X}, where X is the number of experience counters you have"
        self.assertEqual(("ward", "ward"), keyword_mechanics(live + ", Ward {2}", ("Ward",)))
        for suffix in ("Ward {X}", "Ward {X} where X is its power"):
            self.assertIsNone(keyword_mechanics(live + ", " + suffix, ("Ward", suffix)))

    def test_compact_type_variants_reach_share(self):
        text = "Hexproof from artifacts,creatures,and enchantments, shroud"
        labels = keyword_mechanics(text, ("Hexproof",))
        self.assertEqual(("hexproof from artifacts", "hexproof from creatures",
                          "hexproof from enchantments", "shroud"), labels)
        host = SimpleNamespace(_effective_card_data=lambda values, **kw: {"keywords": values})
        shared = shared_creature_keywords(host, (labels, labels))
        self.assertCountEqual(labels[:-1], (value.casefold() for value in shared))
        self.assertIsNone(keyword_mechanics(text.replace("creatures", "players"), ("Hexproof",)))

    def test_wrapped_qualifiers_require_exact_terms(self):
        exact = fixed_battlefield_query_subject("creature with hexproof from black")
        self.assertIsNotNone(exact)
        self.assertEqual(exact, fixed_battlefield_query_subject(
            "creature that has a hexproof from black ability"))
        for term in ("ward {2}", "hexproof from black 2", "\u0131nfect"):
            with self.assertRaises(ValueError):
                keyword_query_qualifier(f"creature with a {term} ability")
