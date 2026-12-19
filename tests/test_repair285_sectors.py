from unittest import TestCase

from quorune.compiler.oracle_source_text import without_ability_word_label
from quorune.damage_source import DamageSourceSnapshot
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.rules.sectors import (
    SCULPTOR_LKI, creatures_in_sector, designation, same_sector,
)
from quorune.rules.stack_damage_sources import SOURCE_DAMAGE_CONTEXT, pin_stack_damage_departures
from tests.test_702_sectors import _Table


class SectorRepair(TestCase):
    def test_repair285_sectors_SectorRepair_departure(self):
        table = _Table()
        table.state.pending_trigger_batches = []
        source = table.add("walker", "B", sculptor=True, creature=False)
        first = table.add("one", "D")
        second = table.add("two", "A")
        self.assertTrue(table._stabilize())
        table.choose("gamma")
        table.choose("gamma")
        self.assertTrue(same_sector(first, second))
        self.assertEqual(set(creatures_in_sector(table, "gamma")), {"one", "two"})
        facts = DamageSourceSnapshot(ref=source.ref, object_id="walker",
            logical_object_id=source.logical_object_id, controller="B", owner="B",
            zone="battlefield", keywords=())
        item = StackItem("s", "S", "activated_ability", "B", "Ability",
                         source_object_id="walker", context={SOURCE_DAMAGE_CONTEXT: facts.to_dict()})
        table.state.stack.append(item)
        pin_stack_damage_departures(table, [source], phase_out=True)
        source.phased_out = True
        self.assertFalse(table._stabilize())
        self.assertTrue(same_sector(first, second))
        item.context[SCULPTOR_LKI][1] = "stale"
        with self.assertRaises(GameRuleError):
            table._stabilize()
        self.assertTrue(same_sector(first, second))
        table.state.stack.clear()
        self.assertFalse(table._stabilize())
        self.assertIsNone(designation(first))
        self.assertFalse(same_sector(first, second))
        self.assertEqual(creatures_in_sector(table, "gamma"), ())

    def test_repair285_sectors_SectorRepair_labels(self):
        for child in ("Creatures you control get +1/+1.", "At the beginning of your upkeep, draw a card.",
                      "{2}: Draw a card."):
            self.assertEqual(without_ability_word_label("Flavor — " + child), child)
            for prefix in ("Solved — ", "Flavor — Solved — ", "Flavor — To solve — "):
                self.assertIsNone(without_ability_word_label(prefix + child))
