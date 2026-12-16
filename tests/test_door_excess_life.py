from types import SimpleNamespace
import unittest

from quorune.compiler.room_bindings import door_excess_life_result, own_door_binding, room_source_material
from quorune.excess_damage import committed_recipient_excess
from quorune.rules.door_excess_life import CAPABILITY, FIELD, committed_life, node_dependencies


class DoorExcessLifeTests(unittest.TestCase):
    def compile_result(self, text):
        binding = own_door_binding(room_source_material(text), "Hall")
        return door_excess_life_result(binding, binding.body)

    def test_only_opposing_creature_and_exact_excess(self):
        text = ("When you unlock this door, this Room deals 6 damage to target creature an opponent controls. "
                "You gain life equal to the excess damage dealt this way.")
        _, (effect,), schema, mechanics = self.compile_result(text)
        self.assertEqual(6, effect["amount"])
        self.assertEqual("opponent", schema["controller_relation"])
        self.assertIn(CAPABILITY, node_dependencies(effect, schema, mechanics))
        self.assertFalse(node_dependencies({**effect, FIELD: True}, schema, mechanics))
        schema["controller_relation"] = "you"
        self.assertFalse(node_dependencies(effect, schema, mechanics))
        for old, new in (("an opponent controls", "you control"), ("excess ", ""), ("6", "0")):
            self.assertIsNone(self.compile_result(text.replace(old, new)))

    def test_gain_uses_committed_excess_after_prevention_and_marked_damage(self):
        card = SimpleNamespace(logical_object_id="target@1", zone="battlefield", marked_damage=1,
                               deathtouch_damage=False, counters={})
        host = SimpleNamespace(state=SimpleNamespace(cards={"target": card}),
                               _effective_card_data=lambda _: {"type_line": "Creature"},
                               _type_parts=lambda _: ({"creature"}, set(), set()),
                               _numeric_stat=lambda *_: 5)
        for dealt, keywords, gain in ((6, (), 2), (5, (), 1), (4, (), 0), (0, (), 0), (6, ("deathtouch",), 5)):
            event = SimpleNamespace(target_kind="permanent", target_object_id="target",
                                    target_logical_object_id="target@1", dealt_amount=dealt, source_keywords=keywords)
            result = SimpleNamespace(excess=committed_recipient_excess(host, (event,)))
            effects = committed_life(result).effects
            self.assertEqual([{"op": "life", "player": "$controller", "delta": gain}] if gain else [],
                             [dict(effect) for effect in effects])
