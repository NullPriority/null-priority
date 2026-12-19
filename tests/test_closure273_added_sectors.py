from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase

from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.rules.sectors import creatures_in_sector, designation, same_sector
from quorune.rules.stack_damage_sources import pin_stack_damage_departures
from quorune.state_based_replacement_coordination import prepare_state_based_execution_or_choice
from tests.test_702_sectors import _Table


class SectorConnections(TestCase):
    def test_order_replay_and_frame_types(self):
        host = _Table()
        for key in host.active_seats:
            host.add(key, key, sculptor=key in ("A", "C"))
        batch = object()
        self.assertEqual(prepare_state_based_execution_or_choice(
            host, SimpleNamespace(batch=batch)), (batch, None))
        forged = deepcopy(host)
        forged.pending.continuation["sector"]["permanents"][0][2] = 1
        with self.assertRaises(GameRuleError):
            forged.choose("alpha")
        self.assertFalse(forged.events)
        self.assertTrue(all(designation(c) is None for c in forged.state.cards.values()))
        replay = deepcopy(host)
        for table in (host, replay):
            for actor, value in zip("DBCA", ("beta", "beta", "gamma", "gamma")):
                self.assertEqual(list(table.pending.payload_by_actor), [actor])
                table.choose(value)
            self.assertEqual(table.priority, ["D"])
            self.assertFalse(table._stabilize())
        self.assertEqual(host.events, replay.events)
        self.assertEqual(host.state.cards, replay.state.cards)

    def test_live_membership_and_pairs(self):
        host = _Table()
        a, b, c, d = [host.add(k, k, sculptor=k == "A") for k in host.active_seats]
        self.assertFalse(same_sector(a, b))
        self.assertTrue(host._stabilize())
        for value in ("gamma", "beta", "beta", "gamma"):
            host.choose(value)
        self.assertTrue(same_sector(a, c))
        self.assertFalse(same_sector(a, b))
        self.assertEqual(creatures_in_sector(host, "beta"), ("B", "D"))
        self.assertEqual(creatures_in_sector(host, "alpha"), ())
        host.data["B"]["type_line"] = "Artifact"
        self.assertTrue(same_sector(b, d))
        self.assertEqual(creatures_in_sector(host, "beta"), ("D",))
        d.zone_change_counter += 2
        self.assertFalse(same_sector(b, d))
        self.assertEqual(creatures_in_sector(host, "beta"), ())
        c.annotations = deepcopy(a.annotations)
        self.assertFalse(same_sector(a, c))
        c.annotations["sector_designation"] = {}
        with self.assertRaises(GameRuleError):
            same_sector(d, c)

    def test_nondamage_departure_and_stack_expiry(self):
        for kind in ("activated_ability", "triggered_ability"):
            host = _Table()
            host.state.pending_trigger_batches = []
            host.state.delayed_triggers = []
            walker = host.add("walker", "A", sculptor=True, creature=False)
            body = host.add("body", "C")
            self.assertTrue(host._stabilize())
            host.choose("gamma")
            item = StackItem("s", "S", kind, "A", "Ability", source_object_id="walker",
                             context={"source_logical_object_id": walker.logical_object_id})
            host.state.stack.append(item)
            pin_stack_damage_departures(host, [walker])
            walker.zone_change_counter += 1
            walker.zone = "graveyard"
            host.data["body"]["type_line"] = "Artifact"
            host.add("late", "D")
            for table in (host, deepcopy(host)):
                self.assertFalse(table._stabilize())
                self.assertEqual(designation(table.state.cards["body"]), "gamma")
                self.assertIsNone(designation(table.state.cards["late"]))
                table.state.stack.clear()
                self.assertFalse(table._stabilize())
                self.assertIsNone(designation(table.state.cards["body"]))
            item.context["source_logical_object_id"] = walker.logical_object_id
            host.state.stack.append(item)
            body.annotations["sector_designation"] = {
                "subject": body.logical_object_id, "sector": "gamma"}
            with self.assertRaises(GameRuleError):
                host._stabilize()
            self.assertEqual(designation(body), "gamma")
