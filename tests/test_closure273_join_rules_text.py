import unittest

from quorune.compiler.case_context_nodes import SolvedChild, case_scope
from quorune.compiler.oracle_source_text import material_source_lines, without_ability_word_label
from quorune.compiler.keyword_event_effect_nodes import (
    FixedKeywordEventEffectSpec, fixed_keyword_event_effect_mechanics,
)
from quorune.compiler.multi_keyword_nodes import multi_keyword_nodes
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.runtime_templates import _continuous_static_runtime_template


class RulesTextTests(unittest.TestCase):
    def test_annotations(self):
        body = "Whenever a land you control enters, draw a card."
        text = ""
        for label in ("Landfall", "River Watch", "River Watch", "New Horizons"):
            text += f"  {label} — {body} (Reminder (nested).)\r\n"
        rows = tuple(material_source_lines(text))
        self.assertEqual(len(rows), 4)
        for raw, material, span in rows:
            self.assertEqual(text[span.start:span.end], raw)
            self.assertEqual(without_ability_word_label(material), body)
        for label in ("Visit", "Max speed", "If you control a land", "Unless you pay", "While tapped"):
            self.assertIsNone(without_ability_word_label(f"{label} — {body}"))

    def test_words(self):
        words = "adamant, addendum, alliance, battalion, battlefront, bloodrush, celebration, channel, chroma, cohort, constellation, converge, council’s dilemma, coven, delirium, descend 4, descend 8, disappear, domain, eerie, eminence, enrage, fateful hour, fathomless descent, federation, ferocious, flurry, formidable, grandeur, hellbent, heroic, imprint, infusion, inspired, join forces, kinship, landfall, lieutenant, magecraft, metalcraft, morbid, opus, pack tactics, paradox, parley, radiance, raid, rally, renew, repartee, revolt, rulebreaker, secret council, seek out, spell mastery, strange new worlds, strive, survival, sweep, tempting offer, threshold, undergrowth, valiant, vivid, void, will of the council".split(", ")
        for word in words:
            line = word.title() + " — Draw a card."
            self.assertEqual(without_ability_word_label(line), "Draw a card.", word)

    def test_case(self):
        for kind in SolvedChild:
            line = "Solved — " + kind.value
            pair = "To solve — You have 20 or more life.\n" + line
            self.assertEqual(case_scope(pair).child, kind)
            self.assertIsNone(case_scope(line))
            self.assertIsNone(case_scope(pair + " Draw a card."))
            self.assertIsNone(without_ability_word_label(line))
        for prefix in ("To solve", "Solved", "If you control a land", "Visit"):
            self.assertIsNone(_continuous_static_runtime_template(
                prefix + " — Creatures you control get +1/+1.",
                source_name="Trial", source_is_class=False))

    def test_instances(self):
        for keyword, line in (("ingest", "Ingest, ingest"), ("provoke", "Provoke, provoke"),
                              ("afflict", "Afflict 2, afflict 3")):
            mechanics = fixed_keyword_event_effect_mechanics(line, [keyword])
            self.assertEqual(mechanics, (keyword, keyword))
            raw = line.replace(",", " (ingest, provoke, afflict 3),")
            from quorune.compiler.oracle_source_text import without_parenthetical_reminder
            material = without_parenthetical_reminder(raw)
            nodes = multi_keyword_nodes(
                node_id="example", line=raw, material_line=material,
                span=SourceSpan(5, 5 + len(raw), 2), mechanics=mechanics,
                capability_registry=None, capability_profile="traditional", residuals=[])
            self.assertEqual(len(nodes), 2)
            self.assertNotEqual(nodes[0].node_id, nodes[1].node_id)
            for node, clause in zip(nodes, line.split(", ")):
                self.assertEqual(raw[node.span.start - 5:node.span.end - 5], clause)
            self.assertEqual(nodes[1].span.start, 5 + raw.rindex(line.split(", ")[1]))
            if keyword == "afflict":
                self.assertEqual([node.effects[0]["amount"] for node in nodes], [2, 3])
            self.assertIsNone(fixed_keyword_event_effect_mechanics(line + ", unknown", [keyword]))
        for keyword in ("ingest", "provoke"):
            with self.assertRaises(ValueError):
                FixedKeywordEventEffectSpec(keyword, 2)
