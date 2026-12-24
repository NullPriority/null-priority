from dataclasses import replace
import unittest

from test_qualified_zone_event_queries import query_record
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry


class KeywordGrantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def compile(self, text):
        record = replace(query_record(text), type_line="Artifact — Equipment", keywords=())
        return compile_oracle_card(record, capability_registry=self.registry)

    def test_independent_grants(self):
        for body, event in (
            ("ingest and ingest", "damage.dealt.self"),
            ("afflict 1, afflict 3", "creature.becomes_blocked"),
            ("annihilator 2; annihilator 1", "creature.attacks"),
            ("provoke and provoke", "creature.attacks"),
            ("frenzy 1 and frenzy 2", "creature.unblocked"),
            ("poisonous 1 and poisonous 2", "damage.dealt.self"),
        ):
            text = "Creatures you control have " + body + "."
            ir = self.compile(text)
            self.assertEqual("exact", ir.status, text)
            nodes = [n for face in ir.faces for n in face.nodes]
            inner = [n for n in nodes if n.kind == "granted_triggered_ability"]
            outer = [n for n in nodes if n.kind == "static_ability"]
            self.assertEqual([event, event], [n.event for n in inner])
            self.assertEqual(2, len(outer))
            self.assertNotEqual(outer[0].handlers, outer[1].handlers)
            self.assertEqual(4, len({n.node_id for n in nodes}))
            self.assertEqual([text, text], [n.text for n in outer])
            self.assertEqual(ir.faces, self.compile(text).faces)

    def test_no_partial_grant(self):
        for body in ("ingest and ingest twice", "afflict 2 and afflict 21",
                     "provoke;; provoke", "afflict 1 and annihilator 2"):
            ir = self.compile("Creatures you control have " + body + ".")
            self.assertNotEqual("exact", ir.status, body)


class FortifyKeywordTests(unittest.TestCase):
    def test_fixed_price_requires_metadata(self):
        from quorune.compiler.keyword_templates import keyword_mechanics

        known = ("Fortify",)
        self.assertEqual(("fortify",), keyword_mechanics("Fortify {1}{G}", known))
        self.assertIsNone(keyword_mechanics("Fortify {1}{G}", ()))
        for text in ("Fortify", "Fortify {X}", "Fortify planeswalker {2}",
                     "Flying, Fortify", "Fortify {2} twice"):
            self.assertIsNone(keyword_mechanics(text, known), text)
        self.assertEqual(("equip",), keyword_mechanics("Equip {2}", known))
