from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

import test_impl244_10 as rides
from test_702_sectors import _Table
from test_qualified_zone_event_queries import query_record
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.rules.attractions import partition_attractions
from quorune.rules.sectors import SCULPTOR_LKI, creatures_in_sector, designation, same_sector


class Integrity(TestCase):
    def game(self):
        g = rides.AttractionInstructionTests()
        g.setUp()
        return g

    def test_partition(self):
        main = query_record("")
        ride = rides.printing(4)
        for mode in ("constructed", "limited"):
            self.assertEqual(partition_attractions("A", mode, (main, ride))[0], (main,))
            for bad in (replace(main, raw={"id": ride.reference.printing_id}),
                        replace(main, oracle_id=ride.reference.oracle_id)):
                with self.assertRaises(ValueError):
                    partition_attractions("A", mode, (bad, ride))
        with self.assertRaises(ValueError):
            partition_attractions("A", "unknown", (ride,))

    def test_binding(self):
        g = self.game()
        self.assertEqual(rides.AttractionTable("table", ()).copies, ())
        with self.assertRaises(ValueError):
            replace(g.table, copies=g.table.copies[::-1])
        bottom = g.cards[g.ids["A"][0]]
        bottom.face_down = 1
        with self.assertRaises(ValueError):
            g.run_action()
        self.assertFalse(g.host.moves)
        bottom.face_down = True
        self.assertEqual(g.run_action()[1], (g.ids["A"][-1] + "@1",))

    def test_repair277_sectors_Integrity_entry(self):
        g = self.game()
        move = g.host.move_card

        def drift(*args, **kwargs):
            card = move(*args, **kwargs)
            card.oracle_id = "changed"
            return card

        with patch.object(g.host, "move_card", new=drift), self.assertRaises(ValueError):
            g.run_action()
        self.assertFalse(g.host.events)
        self.assertFalse(g.item.context)
        g = self.game()
        g.host.destination = "command"
        self.assertEqual(g.run_action(), (None, ()))
        g.host.destination = "battlefield"
        self.assertEqual(g.run_action(pointer=1)[1], (g.ids["A"][-2] + "@1",))
        self.assertEqual(len(g.host.events), 1)

    def test_repair277_sectors_Integrity_visit(self):
        g = self.game()
        g.enter_all()
        oid = g.ids["A"][0]
        g.host.state.players["B"].zones["command"].append(oid)
        with self.assertRaises(ValueError):
            g.run_action("Roll to visit your Attractions.")
        self.assertFalse(g.host.logs)
        g.host.state.players["B"].zones["command"].remove(oid)
        self.assertEqual(len(g.table.visit_subjects(g.host, "A")), 3)
        self.assertIsNone(rides.attraction_instruction("Visit — Claim the prize.\nPrize — Draw a card."))

    def test_repair277_sectors_Integrity_order(self):
        host = _Table()
        host.add("walker", "C", sculptor=True, creature=False)
        a = host.add("one", "D")
        b = host.add("two", "A")
        with patch.object(host, "apnap_order", return_value=("C", "A", "A", "B")):
            with self.assertRaises(GameRuleError):
                host._stabilize()
        self.assertIsNone(host.pending)
        host._stabilize()
        host.choose("beta")
        host.choose("beta")
        self.assertTrue(same_sector(a, b))
        self.assertEqual(set(creatures_in_sector(host, "beta")), {"one", "two"})
        host.state.players["B"].zones["battlefield"].append("one")
        with self.assertRaises(GameRuleError):
            creatures_in_sector(host, "beta")

    def test_repair277_sectors_Integrity_retention(self):
        host = _Table()
        body = host.add("body", "A")
        body.annotations["sector_designation"] = {"subject": body.logical_object_id, "sector": "beta"}
        for index, flag in enumerate((True, 1)):
            host.state.stack.append(StackItem(str(index), str(index), "triggered_ability",
                "B", "Ability", source_object_id="gone", context={
                    "source_logical_object_id": "gone@0", SCULPTOR_LKI: ["gone", "gone@0", flag]}))
        with self.assertRaises(GameRuleError):
            host._stabilize()
        host.state.stack.pop()
        host._stabilize()
        self.assertEqual(designation(body), "beta")
        host.state.stack.clear()
        host._stabilize()
        self.assertIsNone(designation(body))
