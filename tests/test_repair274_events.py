"""CR 700 event granularity, identity, party and printed modal limits."""
from dataclasses import replace
import json
from types import SimpleNamespace
import unittest

from common import ROOT
from test_qualified_zone_event_queries import query_record
from quorune.activation_usage import commit_activation_usage, permanent_activated_this_turn
from quorune.compiler.public_history_conditions import fixed_public_history_condition
from quorune.errors import GameRuleError
from quorune.model import TurnHistory, TurnHistoryEvent
from quorune.oracle_ir import compile_oracle_card
from quorune.pawprint_modes import PAWPRINT_FIELD, PawprintModeBudget
from quorune.public_history_query_model import public_history_query_value
from quorune.rules.capabilities import load_default_capability_registry
from quorune.self_cast_reductions import PartyRoles, SelfCastReductionError
from quorune.turn_history import reset_turn_history
from quorune.zone_trigger_events import (
    ZoneChangeOccurrence, ZoneTransitionKind, normalized_transition_kind_map,
    normalized_zone_trigger_events,
)


def move(oid, origin, destination):
    return ZoneChangeOccurrence(
        object_id=oid, card_ref=oid, owner="A", origin=origin, destination=destination,
        previous_controller="B", current_controller="A", previous_logical_object_id=oid+"@0",
        current_logical_object_id=oid+"@1", zone_change_counter=1, token=False,
        card_object=True, previous_characteristics={"type_line": "Creature"},
        current_characteristics={"type_line": "Creature"},
    )


class Events(unittest.TestCase):
    def test_batch(self):
        changes = [("x", "graveyard"), ("y", "graveyard")]
        kinds = {"x": ZoneTransitionKind.SACRIFICE}
        self.assertEqual(kinds, normalized_transition_kind_map(changes, kinds))
        for bad in ([], list(kinds.items()) * 2, {"z": ZoneTransitionKind.SACRIFICE}):
            with self.assertRaises(GameRuleError):
                normalized_transition_kind_map(changes, bad)
        events = [event for oid, dest in changes
                  for event in normalized_zone_trigger_events(move(oid, "battlefield", dest))
                  if event.kind == "creature.dies"]
        self.assertEqual(["x@0", "y@0"], [e.context["card_object_identity"] for e in events])

    def test_descent(self):
        query = fixed_public_history_condition("you descended two or more times this turn")
        self.assertEqual(2, query.amount)
        self.assertEqual(fixed_public_history_condition("you descended this turn").history_query,
                         query.history_query)
        self.assertIsNone(fixed_public_history_condition("you descended two times this turn"))
        history = TurnHistory(turn_sequence=1, arrival_history_version=1, graveyard_type_history_version=1,
            events=[TurnHistoryEvent("card_arrived_graveyard", actor=actor, origin="library",
                    object_incarnation=oid, types=(kind,)) for actor, oid, kind in (
                        ("A", "x@1", "land"), ("A", "x@3", "land"),
                        ("B", "y@2", "creature"), ("A", "z@1", "instant"))])
        state = SimpleNamespace(turn_history=TurnHistory.from_dict(history.to_dict()), turn_sequence=1,
                                players={s: SimpleNamespace(in_game=True) for s in "ABC"}, cards={})
        self.assertEqual(2, public_history_query_value(state, "A", query.history_query))
        state.turn_history = reset_turn_history(history, 2)
        state.turn_sequence = 2
        self.assertEqual(0, public_history_query_value(state, "A", query.history_query))

    def test_repair274_events_Events_entry(self):
        registry = load_default_capability_registry()
        for subject in ("this creature enters", "this creature enters the battlefield", "this land enters"):
            text = (f"When {subject}, if an opponent controls more lands than you, "
                    "you may search your library for a Plains card and put it onto the battlefield tapped. "
                    "Then if an opponent controls more lands than you, repeat this process once. "
                    "If you search your library this way, shuffle.")
            ir = compile_oracle_card(query_record(text), capability_registry=registry)
            self.assertEqual("permanent.enter.self", ir.faces[0].nodes[0].event)
        for destination in ("battlefield", "exile"):
            events = normalized_zone_trigger_events(move("x", "hand", destination))
            self.assertEqual(destination == "battlefield", any(e.kind == "permanent.enter" for e in events))

    def test_budget(self):
        cards = json.loads((ROOT / "tests/fixtures/pawprint-mode-cards.json").read_text(encoding="utf8"))["cards"]
        text = next(c["oracle_text"] for c in cards if c["name"] == "Season of the Burrow")
        registry = load_default_capability_registry()
        for word, limit in (("three", 3), ("five", 5)):
            card = replace(query_record(text.replace("up to five", "up to "+word)),
                           type_line="Sorcery", power=None, toughness=None)
            ir = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
            budget = PawprintModeBudget.from_dict(ir.faces[0].nodes[0].cost[PAWPRINT_FIELD])
            self.assertEqual(limit, budget.printed_limit)
            self.assertEqual(1 if limit == 5 else 2, budget.schema_version)
            self.assertEqual((), budget.selection(()))
            budget.selection(("mode_1",) * limit)
            with self.assertRaises(ValueError):
                budget.selection(("mode_1",) * (limit+1))

    def test_party(self):
        roles = ("cleric", "rogue", "wizard", "warrior")
        self.assertTrue(PartyRoles(tuple((r, frozenset((r,))) for r in roles)).full)
        self.assertFalse(PartyRoles(tuple((r, frozenset(("cleric",))) for r in roles)).full)
        host = SimpleNamespace(state=SimpleNamespace(players={
            s: SimpleNamespace(in_game=True, zones={"battlefield": []}) for s in "AB"}))
        for seat in "AB":
            self.assertEqual((), PartyRoles.choose(host, seat, ()))
            with self.assertRaises(SelfCastReductionError):
                PartyRoles.choose(host, seat, (("rogue", "opponent@0"),))

    def test_repair274_events_Events_activation(self):
        source = SimpleNamespace(zone="battlefield", logical_object_id="x@0", annotations={}, controller="A")
        commit_activation_usage(source, ability_id="draw", limit=None, turn_sequence=7)
        source.controller = "B"
        self.assertTrue(permanent_activated_this_turn(source, turn_sequence=7))
        self.assertFalse(permanent_activated_this_turn(source, turn_sequence=8))
        source.logical_object_id = "x@2"
        self.assertFalse(permanent_activated_this_turn(source, turn_sequence=7))
