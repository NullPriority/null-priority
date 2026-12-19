import unittest
from unittest.mock import Mock

from quorune.attack_transition_model import AttackObjectIdentity, AttackTransitionError
from quorune.compiler.keyword_event_effect_nodes import fixed_keyword_event_effect_spec as parse
from quorune.compiler.repeated_keyword_event_nodes import numeric_keyword_clause_parts
from quorune.mentor import MentorTriggerOccurrence, mentor_trigger_stack_item, dispatch_resolved_mentor


class TriggerTests(unittest.TestCase):
    def test_frenzy(self):
        spec = parse("Frenzy 3")
        self.assertEqual(spec.event, "creature.unblocked")
        self.assertEqual(spec.event_condition["all"][1]["value"], "$source.logical_object_id")
        self.assertEqual(spec.effects, ({"op": "modify_stats_until_end_of_turn",
            "power": 3, "toughness": 0, "card": "$source.zone_object"},))
        self.assertIsNone(parse("Frenzy 3 if blocked"))

    def test_poisonous(self):
        spec = parse("Poisonous 2")
        self.assertEqual(spec.event, "damage.dealt.self")
        self.assertEqual(spec.event_condition["all"], [
            {"field": "target_kind", "op": "eq", "value": "player"},
            {"field": "combat", "op": "truthy", "value": True}])
        self.assertEqual(spec.effects[0]["target"], "$context.target")
        self.assertEqual(spec.effects[0]["amount"], 2)
        self.assertEqual(spec.effects[0]["counter"], "poison")
        self.assertIsNone(parse("Poisonous X"))

    def test_repair275_trigger_TriggerTests_instances(self):
        for keyword in ("Poisonous", "Frenzy", "Annihilator"):
            text = f"{keyword} 1, {keyword} 2, {keyword} 1"
            parts = numeric_keyword_clause_parts(text)
            self.assertEqual([p[3].amount for p in parts], [1, 2, 1])
            self.assertEqual(len({p[1] for p in parts}), 3)
            self.assertEqual(parts, numeric_keyword_clause_parts(text))
            self.assertIsNone(numeric_keyword_clause_parts(text + ", unknown"))
        self.assertEqual(parse("Annihilator 1").event_condition,
                         {"field": "card", "op": "eq", "value": "$source.ref"})

    def test_mentor(self):
        occurrence = MentorTriggerOccurrence.create(transition_id="attack", controller="A",
            source=AttackObjectIdentity("one", "incarnation", "C1"), source_power=4, instance_index=0)
        item = mentor_trigger_stack_item(occurrence, ref="S1", stack_id="stack1", visibility=["A", "B"])
        host = Mock()
        with self.assertRaises(AttackTransitionError):
            dispatch_resolved_mentor(host, item)
        host._dispatch_semantic_event.assert_not_called()
        item.targets = ["C2"]
        dispatch_resolved_mentor(host, item)
        host._dispatch_semantic_event.assert_called_once_with("creature.mentors",
            {"card": "C1", "card_object_identity": "incarnation", "target": "C2",
             "controller": "A", "resolved_ability": "S1"},
            sources=host._semantic_event_sources.return_value)
