from __future__ import annotations

import json
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase

from quorune.damage_source import DamageSourceSnapshot
from quorune.decision_completion import dispatch_completed_decision
from quorune.state_based_replacement_coordination import prepare_state_based_execution_or_choice
from quorune.errors import GameRuleError
from quorune.model import CardInstance, DecisionGroup, StackItem
from quorune.rules.sectors import (
    Sector, coordinate_sectors, creatures_in_sector, designation, same_sector,
)
from quorune.rules.stack_damage_sources import SOURCE_DAMAGE_CONTEXT


class _Table:
    active_seats = ("A", "B", "C", "D")

    def __init__(self):
        self.state = SimpleNamespace(
            cards={}, stack=[], active_player="C", priority_player="D",
            players={key: SimpleNamespace(zones={"battlefield": []}) for key in self.active_seats},
        )
        self.permissions = self
        self.pending = None
        self.events = []
        self.priority = []
        self.data = {}

    def add(self, key, seat, *, sculptor=False, creature=True):
        card = CardInstance(key, key.upper(), "oracle-" + key, "Object", seat, seat, "battlefield")
        self.state.cards[key] = card
        self.state.players[seat].zones["battlefield"].append(key)
        self.data[key] = {"keywords": ["Space Sculptor"] if sculptor else [],
                          "type_line": "Creature" if creature else "Planeswalker"}
        return card

    def apnap_order(self):
        return ("C", "D", "A", "B")

    def _effective_card_data(self, card):
        return self.data[card.object_id]

    def _type_parts(self, text):
        return {text.lower()}, set(), set()

    def issue(self, **kwargs):
        if self.pending is not None:
            raise AssertionError("Duplicate sector request")
        self.pending = DecisionGroup(decision_id="D1", **kwargs)

    def _log(self, actor, kind, message, payload, **kwargs):
        self.events.append((actor, kind, payload))

    def _stabilize(self):
        return coordinate_sectors(self)

    def _grant_priority(self, seat):
        self.priority.append(seat)

    def choose(self, value):
        decision = self.pending
        self.pending = None
        actor, = decision.actors
        decision.responses[actor] = {"action": "choose", "choice": value}
        dispatch_completed_decision(self, decision)


class SectorTests(TestCase):
    def test_four_seats_nonholders_first_reload_and_skip_assigned(self):
        table = _Table()
        for seat in table.active_seats:
            table.add(seat, seat, sculptor=seat in ("C", "A"))
        table.add("extra", "D")
        batch = object()
        detected, execution = prepare_state_based_execution_or_choice(table, SimpleNamespace(batch=batch))
        self.assertIs(detected, batch)
        self.assertIsNone(execution)
        table.choose("alpha")
        replay = deepcopy(table)
        replay.pending = DecisionGroup.from_dict(json.loads(json.dumps(table.pending.to_dict())))
        for host in (table, replay):
            for seat, ref in (("D", "EXTRA"), ("B", "B"), ("C", "C"), ("A", "A")):
                self.assertEqual(host.pending.actors, [seat])
                self.assertEqual(set(host.pending.payload_by_actor), {seat})
                self.assertEqual(host.pending.payload_by_actor[seat]["card"], ref)
                host.choose("beta")
            self.assertEqual(host.priority, ["D"])
            self.assertIsNone(host.pending)
            self.assertFalse(host._stabilize())
            self.assertEqual(designation(host.state.cards["D"]), Sector.ALPHA)
        self.assertEqual(table.events, replay.events)
        self.assertEqual(table.state.cards, replay.state.cards)

    def test_no_sculptor_and_ability_only_never_assign(self):
        table = _Table()
        first = table.add("one", "A")
        second = table.add("two", "D")
        self.assertFalse(table._stabilize())
        self.assertFalse(same_sector(first, second))
        source = table.add("walker", "B", sculptor=True, creature=False)
        self.assertTrue(table._stabilize())
        table.choose("gamma")
        table.choose("gamma")
        self.assertTrue(same_sector(first, second))
        facts = DamageSourceSnapshot(ref=source.ref, object_id=source.object_id,
                                     logical_object_id=source.logical_object_id, controller="B",
                                     owner="B", zone="battlefield", keywords=("space sculptor",))
        item = StackItem("s", "S", "activated_ability", "B", "Ability", source_object_id="walker",
                         context={SOURCE_DAMAGE_CONTEXT: facts.to_dict()})
        table.state.stack.append(item)
        source.zone = "graveyard"
        source.zone_change_counter += 1
        table.data["one"]["type_line"] = "Artifact"
        newcomer = table.add("new", "C")
        self.assertFalse(table._stabilize())
        self.assertIsNone(designation(newcomer))
        self.assertTrue(same_sector(first, second))
        table.state.stack.clear()
        self.assertFalse(table._stabilize())
        self.assertIsNone(designation(first))
        self.assertIsNone(designation(second))

    def test_copy_reentry_and_filter(self):
        table = _Table()
        table.add("source", "A", sculptor=True, creature=False)
        original = table.add("first", "B")
        table.add("other", "C")
        table.add("lost", "D")
        self.assertTrue(table._stabilize())
        for _ in range(3):
            table.choose("beta")
        table.data["lost"]["type_line"] = "Artifact"
        copy = table.add("copy", "C")
        copy.annotations = deepcopy(original.annotations)
        self.assertIsNone(designation(copy))
        self.assertTrue(table._stabilize())
        table.choose("alpha")
        self.assertEqual(creatures_in_sector(table, "beta"), ("first", "other"))
        self.assertEqual(creatures_in_sector(table, "alpha"), ("copy",))
        self.assertTrue(same_sector(original, table.state.cards["lost"]))
        original.zone_change_counter += 2
        self.assertIsNone(designation(original))
        self.assertTrue(table._stabilize())
        self.assertEqual(table.pending.actors, ["B"])
        with self.assertRaises(GameRuleError):
            creatures_in_sector(table, "unknown")

    def test_reject_stale_and_malformed_before_writing(self):
        table = _Table()
        table.add("source", "C", sculptor=True, creature=False)
        subject = table.add("one", "D")
        self.assertTrue(table._stabilize())
        for value in (None, True, "Beta", "unknown", {}):
            with self.assertRaises(GameRuleError):
                deepcopy(table).choose(value)
        for change in ("controller", "incarnation", "actor", "payload", "source"):
            host = deepcopy(table)
            card = host.state.cards["one"]
            if change == "controller":
                card.controller = "A"
            elif change == "incarnation":
                card.zone_change_counter += 1
            elif change == "actor":
                host.pending.actors = ["A"]
            elif change == "payload":
                host.pending.payload_by_actor["D"]["card"] = "SOURCE"
            else:
                host.data["source"]["keywords"] = []
            with self.assertRaises(GameRuleError):
                host.choose("beta")
            self.assertEqual(card.annotations, {})
            self.assertFalse(host.events)
            self.assertFalse(host.priority)
        self.assertIsNone(designation(subject))

    def test_loss_of_keyword_and_changed_control(self):
        table = _Table()
        walker = table.add("walker", "B", sculptor=True, creature=False)
        subject = table.add("one", "A")
        self.assertTrue(table._stabilize())
        table.choose("gamma")
        subject.controller = "D"
        self.assertFalse(table._stabilize())
        self.assertEqual(designation(subject), Sector.GAMMA)
        table.data[walker.object_id]["keywords"] = []
        self.assertFalse(table._stabilize())
        self.assertIsNone(designation(subject))
        table.data[walker.object_id]["keywords"] = ["Space sculptor"]
        self.assertTrue(table._stabilize())
        self.assertEqual(table.pending.actors, ["D"])
