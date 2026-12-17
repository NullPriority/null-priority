import unittest

from quorune.carddb import CardRecord
from quorune.oracle_ir import compile_oracle_card


class RepeatTests(unittest.TestCase):
    def nodes(self, text, keywords=()):
        record = CardRecord(
            oracle_id="25000000-0000-4000-8000-000000000285", name="Surveyor",
            mana_cost="{2}", mana_value=2, type_line="Creature — Scout",
            oracle_text=text, power="2", toughness="2", loyalty=None, defense=None,
            colors=(), color_identity=(), keywords=keywords, produced_mana=(),
            layout="normal", released_at="2024-01-01", legalities={}, faces=(), raw={},
        )
        return compile_oracle_card(record).faces[0].nodes

    def test_observer(self):
        text = "Whenever a creature mentors another creature, draw a card."
        node, = self.nodes(text)
        self.assertEqual(node.event, "creature.mentors")
        self.assertIn("trigger.event.creature.mentors", node.capability_dependencies)
        self.assertTrue(node.effects[0]["private"])
        self.assertFalse(node.exact)
        self.assertFalse(any(n.event == node.event for n in self.nodes(text + " Gain 1 life.")))

    def test_repair285_repeat_RepeatTests_instances(self):
        for keyword in ("Ingest", "Provoke", "Afflict", "Frenzy", "Poisonous", "Annihilator"):
            with self.subTest(keyword=keyword):
                bare = keyword in ("Ingest", "Provoke")
                first = keyword if bare else keyword + " 1"
                second = keyword if bare else keyword + " 2"
                text = first + " (Reminder, text.); " + second
                nodes = self.nodes(text, (keyword,))
                self.assertEqual([text[n.span.start:n.span.end] for n in nodes], [first, second])
                self.assertEqual(len({n.node_id for n in nodes}), 2)
                self.assertEqual(nodes, self.nodes(text, (keyword,)))
                for node, clause in zip(nodes, (first, second)):
                    single, = self.nodes(clause, (keyword,))
                    self.assertEqual(node.event, single.event)
                    self.assertEqual(node.effects, single.effects)
                    self.assertEqual(node.target_schema, single.target_schema)
                    self.assertFalse(node.exact)
                self.assertNotEqual(nodes[0].residual_ids, nodes[1].residual_ids)
                bad = self.nodes(first + "; ; " + second, (keyword,))
                self.assertFalse(any(n.template_id == nodes[0].template_id for n in bad))
