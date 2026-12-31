from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
import uuid
from unittest.mock import patch

from quorune import (
    CommandEnvelope,
    CommanderSession,
    GameService,
    PROTOCOL_VERSION,
    ProjectedClientView,
    ProtocolError,
)
from common import keep_all, load_assets, make_session
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash, replay_record
from session_fixture_support import teardown_prepared_rules_cls


class ProjectionCollectionTests(unittest.TestCase):
    def test_cold_display_merge_preserves_face_order_layering_and_detached_lists(self):
        from quorune import projection as owner

        record = SimpleNamespace(
            name="Front", layout="transform", mana_cost="{2}", mana_value=2, type_line="Creature",
            oracle_text="Printed front", power="2", toughness="2", keywords=(), colors=(),
            faces=({"name": "Front"}, {"name": "Back", "type_line": "Creature", "oracle_text": "Printed back",
                                      "power": "3", "toughness": "4"}),
        )
        card = CardInstance("card", "incarnation", "oracle", "Front", "A", "A", "battlefield", active_face="Back")
        effective = {"name": "Back", "mana_cost": "", "mana_value": 2, "type_line": "Creature",
                     "oracle_text": "Printed back", "display_oracle_text": "Layered display", "power": "5",
                     "toughness": "4", "keywords": ["Haste"], "colors": ("R",)}
        projector = StateProjector(
            SimpleNamespace(by_oracle_id=lambda _key: record), SimpleNamespace(),
            characteristic_resolver=lambda _card: (effective, {"p": 2}),
        )
        with patch.object(owner, "_NATIVE_MERGE_DISPLAY", None):
            fallback = projector._effective(card)
        current = projector._effective(card)
        self.assertEqual(json.dumps(fallback), json.dumps(current))
        self.assertEqual((1, "Layered display", "5", {"p": 2}),
                         (current["face"], current["o"], current["p"], current["temporary_pt"]))
        self.assertTrue(current["_characteristic_override"])
        current["k"].clear()
        current["colors"].append("G")
        self.assertEqual(["Haste"], effective["keywords"])
        self.assertEqual(("R",), effective["colors"])
        effective.pop("keywords")
        effective.pop("colors")
        empty = projector._effective(card)
        self.assertEqual(([], []), (empty["k"], empty["colors"]))

    def test_display_merge_preserves_custom_evaluation_comparison(self):
        from quorune import projection as owner

        calls = []

        class Name(str):
            def __ne__(self, other):
                calls.append(other)
                return super().__ne__(other)

        class MissingCatalog:
            def by_oracle_id(self, _key):
                raise KeyError("synthetic token")

        card = CardInstance("card", "incarnation", "custom-token:fixture", "Printed", "A", "A", "battlefield")
        effective = {"name": Name("Effective"), "mana_cost": "", "mana_value": 0, "type_line": "Token",
                     "oracle_text": "", "power": None, "toughness": None, "keywords": []}
        projector = StateProjector(MissingCatalog(), SimpleNamespace(), characteristic_resolver=lambda _card: effective)
        with patch.object(owner, "_NATIVE_MERGE_DISPLAY", None):
            fallback = projector._effective(card)
        self.assertEqual(["Printed"], calls)
        calls.clear()
        self.assertEqual(json.dumps(fallback), json.dumps(projector._effective(card)))
        self.assertEqual(["Printed"], calls)

    def test_token_display_keeps_rules_without_duplicating_complete_wire_text(self):
        from quorune.card_inspection_projection import build_card_inspection

        token = CardInstance("token", "ref", "custom-token:fixture", "Clue", "A", "A", "battlefield", is_token=True)
        current = "{2}, Sacrifice this token: Draw a card."
        effective = {"k": [], "o": current}
        self.assertEqual(
            {"text_mode": "override", "text": current},
            build_card_inspection(token, effective, {}, lambda _: None),
        )
        self.assertEqual({}, build_card_inspection(token, effective, {"o": current}, lambda _: None))

    def test_packet_detaches_a_cached_view_and_keeps_principal_and_capability_boundaries(self):
        from copy import deepcopy
        from quorune.protocol import apply_json_patch

        card = SimpleNamespace(oracle_id="aaaaaaaa-private")
        state = SimpleNamespace(revision=1, event_sequence=0, cards={"object": card}, players={}, stack=[], turn_history=None, pending_decision=None)
        projector = StateProjector(None, state)
        visible = {"cid": "aaaaaaaa", "labels": ["private"]}
        projector._snapshot = lambda principal: {
            "rev": state.revision, "event": state.event_sequence,
            "rows": [visible] if principal == "pilot:A" else [],
        }
        capability = {"cap": "opaque", "ctx": {}}
        projector._decision = lambda principal: capability if principal == "pilot:A" else None
        projector._events = lambda principal, after: []
        projector._definition = lambda oracle_id: {"cid": oracle_id[:8]}

        epoch = object()
        cursor = ProjectionCursor()
        full = projector.packet("pilot:A", cursor, observation_epoch=epoch)
        original = deepcopy(full["state"])
        self.assertEqual([{"cid": "aaaaaaaa"}], full["defs"])
        full["state"]["rows"][0]["labels"].append("packet mutation")
        self.assertEqual(original, cursor.snapshot)
        self.assertEqual(["private"], visible["labels"])

        capability = None
        unchanged = projector.packet("pilot:A", cursor, observation_epoch=epoch)
        self.assertEqual([], unchanged["patch"])
        self.assertEqual(full["view"], unchanged["view"])
        self.assertIsNone(unchanged["decision"])

        epoch = object()
        state.revision = 2
        visible["labels"].append("new epoch")
        delta = projector.packet("pilot:A", cursor, observation_epoch=epoch)
        self.assertEqual(original["rows"][0]["labels"], ["private"])
        self.assertEqual(cursor.snapshot, apply_json_patch(original, delta["patch"]))
        current = deepcopy(cursor.snapshot)
        changed_card, = [row["value"] for row in delta["patch"] if type(row.get("value")) is dict]
        changed_card.clear()
        self.assertEqual(current, cursor.snapshot)

        public = projector.packet("spectator", cursor, observation_epoch=epoch)
        self.assertEqual("full", public["mode"])
        self.assertEqual([], public["state"]["rows"])
        self.assertIsNone(public["decision"])
        self.assertNotIn("defs", public)

    def test_visible_definition_scan_rejects_collisions_and_reuses_observation_index(self):
        class CardRegistry(dict):
            scans = 0

            def values(self):
                self.scans += 1
                return super().values()

        oracles = ("00000000-hidden", "aaaaaaaa-first", "aaaaaaaa-later", "bbbbbbbb-selected",
                   "bbbbbbbb-selected", "cccccccc-only-instance")
        cards = CardRegistry({index: SimpleNamespace(oracle_id=oid) for index, oid in enumerate(oracles)})
        catalog = SimpleNamespace(ambiguous_projection_prefixes=lambda keys: keys & {"cccccccc"})
        projector = StateProjector(catalog, SimpleNamespace(cards=cards))
        snapshot = {"rows": [{"cid": "aaaaaaaa"}] * 800}
        previews = [{"cid": "bbbbbbbb"}, {"cid": "cccccccc"}, {"n": "?"}]
        expected = ({"bbbbbbbb-selected"}, {"aaaaaaaa", "cccccccc"})
        self.assertEqual(expected, projector._visible_oracles(snapshot, previews))
        self.assertEqual(1, cards.scans)
        projector._sharing_observation_inputs = True
        self.assertEqual(expected, projector._visible_oracles(snapshot, previews))
        self.assertEqual(expected, projector._visible_oracles(snapshot, previews))
        self.assertEqual(2, cards.scans)

    def test_ambiguous_definition_clears_cached_metadata_in_delta_and_reconnect(self):
        visible = SimpleNamespace(oracle_id="aaaaaaaa-public")
        other = SimpleNamespace(oracle_id="aaaaaaaa-other")
        state = SimpleNamespace(
            revision=1, event_sequence=0, cards={"public": visible}, players={}, stack=[], turn_history=None, pending_decision=None,
        )
        projector = StateProjector(None, state)
        projector._snapshot = lambda _: {
            "rev": state.revision, "event": state.event_sequence,
            "rows": [{"id": key, "cid": "aaaaaaaa"} for key in sorted(state.cards)],
        }
        projector._decision = lambda _: None
        projector._events = lambda *_: []
        projector._definition = lambda oracle_id: {"cid": oracle_id[:8], "o": oracle_id}
        client = ProjectedClientView("spectator")
        cursor = ProjectionCursor()
        first = projector.packet("spectator", cursor, observation_epoch=object())
        client.ingest(first)
        self.assertEqual("aaaaaaaa-public", client.definitions["aaaaaaaa"]["o"])

        state.cards["other"] = other
        state.revision += 1
        epoch = object()
        delta = projector.packet("spectator", cursor, observation_epoch=epoch)
        self.assertEqual("delta", delta["mode"])
        self.assertEqual([{"cid": "aaaaaaaa"}], delta["defs"])
        client.ingest(delta)
        self.assertEqual({"cid": "aaaaaaaa"}, client.definitions["aaaaaaaa"])
        self.assertNotIn("defs", projector.packet("spectator", cursor, observation_epoch=epoch))
        reconnected = projector.packet("spectator", ProjectionCursor())
        self.assertEqual(delta["defs"], reconnected["defs"])
        self.assertEqual(delta["view"], reconnected["view"])
        client.ingest(first)
        client.ingest(reconnected)
        self.assertEqual({"cid": "aaaaaaaa"}, client.definitions["aaaaaaaa"])

    def test_live_combat_motion_projects_only_authorized_committed_endpoints(self):
        attacker = CardInstance("source-object", "A10", "source-oracle", "Visible attacker", "A", "A", "battlefield")
        hidden = CardInstance("hidden-object", "A11", "hidden-oracle", "Hidden source", "A", "A", "battlefield", face_down=True)
        blocker = CardInstance("target-object", "B10", "target-oracle", "Visible blocker", "B", "B", "battlefield")
        concealed = CardInstance("concealed-object", "B11", "concealed-oracle", "Hidden recipient", "B", "B", "battlefield", face_down=True)
        cards = {card.object_id: card for card in (attacker, hidden, blocker, concealed)}

        def hit(source, target, amount, *, step=2):
            seat = isinstance(target, str)
            return {
                "source": source.ref, "source_object_id": source.object_id,
                "source_logical_object_id": source.logical_object_id, "source_zone": "battlefield",
                "target": target if seat else target.ref, "target_kind": "player" if seat else "permanent",
                "target_object_id": None if seat else target.object_id,
                "target_logical_object_id": None if seat else target.logical_object_id,
                "player": target if seat else None, "amount": amount, "combat": True,
                "damage_step": step, "first_strike_step": step == 1,
            }

        def event(index, rows, *, step=2, code="combat.damage", visibility=None):
            return Event(index, 7, 3, "A", "combat", "combat_damage", None, code, "Damage batch.",
                         {"damage_step": step, "first_strike_step": step == 1, "damage_events": rows},
                         importance=2, changed_players=["B"], changed_objects=[blocker.object_id, concealed.object_id],
                         visibility=visibility or [])

        rows = [
            hit(attacker, blocker, 1), hit(attacker, "B", 3), hit(hidden, "B", 2), hit(attacker, concealed, 1),
            hit(attacker, "B", 0), {**hit(attacker, "B", 8), "target": "A", "player": "A"},
            {**hit(attacker, blocker, 5), "target_object_id": "stale-target"},
        ]
        events = [
            event(1, [hit(attacker, "B", 1, step=1)], step=1), event(2, rows),
            event(3, [hit(attacker, "B", 1)], code="effect.damage"),
            event(4, [hit(attacker, "B", 1)], visibility=["A", "analyst"]),
            event(5, [hit(attacker, "B", 0)]), event(6, [hit(attacker, "B", 1)] * 33),
            event(7, [hit(attacker, "B", 1, step=1)]),
        ]
        state = GameState("motion-fixture", GameConfig(), {seat: PlayerState(seat, seat) for seat in "AB"},
                          cards, {}, {}, list("AB"), None, None, events=events, event_sequence=7)
        projector = StateProjector(None, state)
        before = authoritative_state_hash(state)
        seat_b = {"kind": "seat", "ref": "B"}
        source_a = {"kind": "card", "ref": "A10"}
        expected = {
            1: {"v": 1, "kind": "hits", "turn": 3, "step": 1, "firstStrike": True,
                "hits": [{"source": source_a, "recipient": seat_b, "amount": 1}]},
            2: {"v": 1, "kind": "hits", "turn": 3, "step": 2, "firstStrike": False, "hits": [
                {"source": source_a, "recipient": {"kind": "card", "ref": "B10"}, "amount": 1},
                {"source": source_a, "recipient": seat_b, "amount": 3},
                {"recipient": seat_b, "amount": 2},
            ]},
        }
        for principal in ("pilot:A", "pilot:B", "spectator", "analyst"):
            with self.subTest(principal=principal):
                live = projector._events(principal, 0)
                self.assertEqual(expected, {row["id"]: row["motion"] for row in live if "motion" in row})
                self.assertTrue(all("d" not in row for row in live))
                self.assertTrue(all("motion" not in row for row in projector.event_page(principal)["events"]))
        self.assertEqual(before, authoritative_state_hash(state))
        hidden.zone = "library"
        del state.cards[blocker.object_id]
        (row,) = [row for row in projector._events("spectator", 0) if row["id"] == 2]
        self.assertEqual(expected[2]["hits"][1:], row["motion"]["hits"])

    def test_zone_activity_uses_public_causes_and_conceals_hidden_combat_sources(self):
        def card(ref, name, zone, *, face_down=False):
            return CardInstance(ref, ref, f"{len(ref):08d}-{ref}", name, "A", "A", zone,
                                face_down=face_down)

        source = card("A01", "Public attacker", "outside")
        source.known_to = ["A", "B"]
        other_source = card("A002", "Hidden blocker", "battlefield", face_down=True)
        victim = card("A0003", "Defending creature", "graveyard")
        def event(number, code, details, summary="fixture"):
            return Event(number, 5, 2, "A", "combat", "combat_damage", None,
                         code, summary, details, importance=2)

        hits = event(1, "combat.damage", {"damage_events": [
            {"source": source.ref, "target": victim.ref, "amount": 3},
            {"source": other_source.ref, "target": victim.ref, "amount": 1},
        ]})
        death = event(2, "permanent.destroyed", {
            "object": victim.ref, "destination": "graveyard", "cause": "state_based_action",
        })
        zone = event(3, "state.commander_zone", {
            "commander": victim.ref, "origin": "graveyard", "choice": "command",
        })
        private = event(4, "zone.move.private", {"object": other_source.ref}, "Hidden blocker")
        private.visibility = ["A", "analyst"]
        departing = card("A005", "Previously named card", "outside")
        departing.annotations["hidden_after_owner_left"] = True
        move = event(5, "zone.move", {"object": departing.ref, "from": "battlefield", "to": "graveyard"},
                     f"{departing.ref} {departing.printed_name}: battlefield \u2192 graveyard.")
        attack = event(6, "combat.attack", {"attackers": {source.ref: "B", other_source.ref: "B"}})
        state = SimpleNamespace(
            players={seat: SimpleNamespace(stats={}) for seat in "AB"}, events=[hits, death, zone, private, move, attack], event_sequence=6,
            pending_decision=None, capabilities={}, stack=[],
            cards={card.ref: card for card in (source, other_source, victim, departing)},
        )
        projector = StateProjector(None, state)
        public = projector.event_page("spectator")["events"]
        self.assertEqual([1, 2, 3, 5, 6], [entry["id"] for entry in public])
        self.assertIn("Defending creature was destroyed after taking combat damage", public[1]["summary"])
        self.assertIn("3 from Public attacker", public[1]["summary"])
        self.assertIn("the graveyard", public[1]["summary"])
        self.assertEqual(["Defending creature", "Public attacker"], [row["n"] for row in public[1]["cards"]])
        self.assertNotIn("Hidden blocker", json.dumps(public))
        self.assertEqual("Defending creature moved from the graveyard to the command zone.", public[2]["summary"])
        self.assertEqual("Previously named card", public[3]["cards"][0]["n"])
        self.assertEqual("Attacked Seat B with 2 creatures.", public[4]["summary"])
        self.assertEqual(["Public attacker → Seat B", "an object → Seat B"], public[4]["detail"].splitlines())
        self.assertEqual(["Public attacker"], [row["n"] for row in public[4]["cards"]])
        newest = projector.event_page("spectator", newest=True, limit=2)
        self.assertEqual([6, 5], [entry["id"] for entry in newest["events"]])
        self.assertEqual(5, newest["next_before"])
        self.assertTrue(newest["has_more"])
        older = projector.event_page("spectator", newest=True, before=5, limit=3)
        self.assertEqual([3, 2, 1], [entry["id"] for entry in older["events"]])
        self.assertFalse(older["has_more"])
        self.assertIsNone(projector.event_page("spectator", newest=True, before=1)["next_before"])

    def test_activity_describes_committed_block_assignments_and_mana_production(self):
        goblin = CardInstance("attacker", "A1", "goblin", "Raging Goblin", "A", "A", "battlefield")
        drake = CardInstance("attacker-2", "A2", "drake", "Wind Drake", "A", "A", "battlefield")
        flyer = CardInstance("blocker", "B1", "flying", "Ornithopter", "B", "B", "battlefield")
        hidden = CardInstance("blocker-2", "B2", "hidden", "Hidden blocker", "B", "B", "battlefield", face_down=True)

        def row(index, actor, code, summary, details):
            return Event(index, 6, 2, "A", "combat", "declare_blockers", actor, code, summary, details)

        journal = [
            row(1, "A", "combat.attack", "Declared 1 attacker.", {"attackers": {"A1": "B"}}),
            row(2, "B", "combat.block", "Declared 2 blockers.", {"blocks": {"B1": "A1", "B2": "A1"}}),
            row(3, "B", "combat.block", "Declared 1 blocker.", {"blocks": {"B1": ["A1", "A2"]}}),
            row(4, "B", "combat.block", "Declared 0 blockers.", {"blocks": {}}),
            row(5, "B", "mana.produce", "B activated B1 for a bundle.", {"source": "B1", "bundle": {"C": 1, "U": 2}}),
            row(6, "B", "mana.undo", "B undid B1's mana activation.", {"source": "B1", "bundle": {"C": 1, "U": 2}}),
        ]
        cards = {card.object_id: card for card in (goblin, drake, flyer, hidden)}
        state = GameState("activity-events", GameConfig(), {seat: PlayerState(seat, seat) for seat in "AB"},
                          cards, {}, {}, list("AB"), None, None, events=journal, event_sequence=len(journal))
        projector = StateProjector(None, state)
        history = projector.event_page("spectator")["events"]
        expected = [
            "Raging Goblin attacked Seat B.",
            "Ornithopter and an object blocked Raging Goblin.",
            "Blocked 2 attacking creatures.",
            "Declared no blockers.",
            "Activated Ornithopter for 2 blue and 1 colorless mana.",
            "Undid mana from Ornithopter.",
        ]
        self.assertEqual(expected, [event["summary"] for event in history])
        self.assertEqual(["Ornithopter", "Raging Goblin"], [card["n"] for card in history[1]["cards"]])
        self.assertEqual("Ornithopter blocked Raging Goblin.\nOrnithopter blocked Wind Drake.", history[2]["detail"])
        self.assertNotIn("Hidden blocker", json.dumps(history))
        live = projector._events("spectator", 0)
        self.assertEqual(expected, [event["s"] for event in live])

    def test_activity_shows_library_placement_counts_without_exposing_looked_at_cards(self):
        def event(event_id, code, actor, details, visibility):
            return Event(event_id, 5, 2, "A", "precombat_main", "main", actor, code,
                         "Private card name", details, visibility=visibility, importance=3)

        scry = event(1, "library.scry", "A", {
            "count": 2, "bottom_count": 1, "objects": ["Private card name"],
        }, ["A", "analyst"])
        private = event(2, "library.look", "A", {"player": "A", "count": 2}, ["A", "analyst"])
        surveil = event(3, "library.surveil", "B", {
            "player": "B", "count": 3, "looked_count": 3, "graveyard_count": 1,
        }, ["spectator"])
        invalid = event(4, "library.scry", "A", {"count": 1, "bottom_count": 2}, ["A"])
        kept = event(5, "library.surveil", "B", {
            "player": "B", "looked_count": 1, "graveyard_count": 0, "objects": ["Private card name"],
        }, ["spectator"])
        bottom = event(6, "library.scry", "A", {"count": 1, "bottom_count": 1}, ["A"])
        state = SimpleNamespace(players={"A": None, "B": None}, cards={}, stack=[],
                                events=[scry, private, surveil, invalid, kept, bottom], event_sequence=6,
                                pending_decision=None, capabilities={})
        projector = StateProjector(None, state)
        rows = projector.event_page("spectator")["events"]
        self.assertEqual([1, 3, 5, 6], [row["id"] for row in rows])
        self.assertEqual("Seat A scried. Kept 1 on top and put 1 on the bottom.", rows[0]["summary"])
        self.assertEqual("Seat B surveilled. Kept 2 on top and chose 1 for the graveyard.", rows[1]["summary"])
        latest = projector._events("spectator", 0)
        self.assertEqual([1, 3, 5, 6], [row["id"] for row in latest])
        self.assertEqual("Seat B surveilled. Kept 1 on top.", rows[2]["summary"])
        self.assertEqual("Seat A scried. Put 1 on the bottom.", rows[3]["summary"])
        self.assertEqual([row["summary"] for row in rows], [row["s"] for row in latest])
        self.assertTrue(all(row["pub"] and "d" not in row and "cards" not in row for row in latest))
        self.assertNotIn("Private card name", json.dumps([rows, latest]))

    def test_activity_records_committed_targets_after_the_stack_and_cards_have_moved(self):
        def event(index, code, summary, details, *, public=True, actor="A"):
            return Event(index, 5, 2, "A", "precombat_main", "main", actor, code, summary, details,
                         importance=3, visibility=["spectator"] if public else ["A", "analyst"])

        hidden = CardInstance("concealed", "B88", "22222222-private", "Unseen target", "B", "B", "hand")
        events = [
            event(1, "zone.move", "B12 Known Relic: battlefield \u2192 graveyard.",
                  {"from": "battlefield", "to": "graveyard", "object": "B12"}),
            event(2, "stack.cast", "B cast S1 Exposed spell.", {"stack": "S1", "targets": []}, actor="B"),
            event(3, "stack.activate", "A activated S2: Marker.", {"stack": "S2", "targets": ["B12", "B"]}),
            event(4, "stack.copy", "A copied S1 as S3.", {"source_stack": "S1", "copy_stack": "S3", "targets": ["B12"]}),
            event(5, "stack.trigger", "Queued S4: Public trigger.", {"stack": "S4"}),
            event(6, "decision.response", "Private choice.", {"action": "choose", "decision": "D4"}, public=False),
            event(7, "stack.trigger", "Queued S5: Hidden ability.", {"stack": "S5"}, public=False),
            event(8, "decision.response", "Another private choice.", {"action": "choose", "decision": "D5"}, public=False),
            event(9, "stack.retarget", "A chose targets for S2.", {"stack": "S2", "targets": ["S1"]}),
        ]
        state = GameState("target-log", GameConfig(), {seat: PlayerState(seat, seat) for seat in "AB"},
                          {hidden.object_id: hidden}, {}, {}, list("AB"), None, None, events=events, event_sequence=9)
        decisions = [
            {"decision_id": "D4", "actor": "A", "action": "choose", "kind": "semantic.target", "accepted": True,
             "decision_context": {"stack": "S4", "legal_actions": ["Unseen target"]},
             "payload": {"targets": {"exact": ["S1", "B12", "B88"]}}},
            {"decision_id": "D5", "actor": "A", "action": "choose", "kind": "semantic.target", "accepted": True,
             "decision_context": {"stack": "S5"}, "payload": {"targets": ["B12"]}},
        ]
        projector = StateProjector(None, state)
        projector.activity_decisions = lambda: decisions
        history = {row["id"]: row for row in projector.event_page("spectator")["events"]}
        recent = {row["id"]: row for row in projector._events("pilot:B", 5)}
        self.assertEqual("A activated S2: Marker targeting Known Relic, Seat B.", history[3]["summary"])
        self.assertIn("targeting Known Relic", history[4]["summary"])
        self.assertEqual("stack.targets", history[6]["code"])
        self.assertEqual("A chose Exposed spell, Known Relic, an object as targets for Public trigger.", history[6]["summary"])
        self.assertEqual(history[6]["summary"], recent[6]["s"])
        self.assertTrue(recent[6]["pub"])
        self.assertNotIn("d", recent[6])
        self.assertNotIn("Unseen target", json.dumps([history, recent]))
        self.assertNotIn(8, history)
        self.assertEqual("A changed the targets of Marker to Exposed spell.", history[9]["summary"])

    def test_mass_damage_motion_requires_public_consecutive_incarnations(self):
        from quorune.event_log_projection import (
            PublicSpellPosition, PublicZonePosition, attach_resolved_damage,
        )

        spell = PublicSpellPosition("real-spell", "A05", "A", 2)
        before = {
            key: PublicZonePosition(ref, "B", "battlefield", 4)
            for key, ref in (("survived", "B01"), ("died", "B02"), ("hidden", "B03"),
                             ("returned", "B04"), ("stale", "B05"), ("missing-depart", "B06"))
        }
        after = {
            "survived": before["survived"],
            "died": PublicZonePosition("B02", "B", "graveyard", 5),
            "returned": PublicZonePosition("B04", "B", "battlefield", 6),
            "stale": before["stale"],
            "missing-depart": PublicZonePosition("B06", "B", "graveyard", 5),
        }
        batch = [{
            "source": spell.ref, "source_object_id": spell.object_id,
            "source_logical_object_id": "real-spell@2", "source_zone": "stack",
            "target_kind": "permanent", "target": position.ref, "target_object_id": key,
            "target_logical_object_id": key + ("@3" if key == "stale" else "@4"),
            "combat": False, "damage_step": None, "first_strike_step": False,
            "amount": 1 if key == "survived" else 2, "assigned_amount": 2,
        } for key, position in before.items()]
        event = Event(1, 5, 2, "A", "precombat_main", "main", "A", "effect.damage.fixed_set", "Damage",
                      {"damage_events": batch}, changed_objects=list(before),
                      visibility=["A", "B", "spectator"], importance=2)
        state = GameState("damage-visual", GameConfig(), {seat: PlayerState(seat, seat) for seat in "AB"},
                          {}, {}, {}, list("AB"), None, None, events=[event], event_sequence=1, revision=5)
        rows = [
            {"id": 1, "c": event.code, "pub": True},
            {"id": 2, "c": "stack.resolve", "pub": True, "motion": {
                "v": 1, "kind": "stack", "ref": "S1",
                "arrival": {"ref": spell.ref, "zone": "gy", "seat": "A"},
            }},
            {"id": 3, "c": "permanent.destroyed", "pub": True, "motion": {
                "v": 1, "kind": "depart", "ref": "B02", "seat": "B", "to": "gy",
            }},
        ]

        def read(*, events=rows, spells=None):
            projected = [dict(row) for row in events]
            attach_resolved_damage(state, projected, before, after,
                                   {"S1": spell} if spells is None else spells)
            return projected[0].get("motion")

        expected = {"v": 1, "kind": "effect_damage", "hits": [
            {"recipient": {"kind": "card", "ref": "B01"}, "amount": 1},
            {"recipient": {"kind": "card", "ref": "B02"}, "amount": 2},
        ]}
        self.assertEqual(expected, read())
        self.assertEqual(expected["hits"][:1], read(events=rows[:2])["hits"])
        self.assertIsNone(read(spells={}))
        self.assertIsNone(read(spells={"S1": spell._replace(counter=1)}))
        self.assertIsNone(read(events=[{**rows[0], "pub": False}, *rows[1:]]))
        self.assertIsNone(read(events=[rows[0], {**rows[1], "pub": False}, rows[2]]))
        self.assertIsNone(read(events=[{**rows[0], "id": 7}, *rows[1:]]))
        # Neither the source object nor any hidden or stale reference is public.
        self.assertNotIn("real-spell", json.dumps(expected))
        self.assertNotIn("A05", json.dumps(expected))
        self.assertEqual(expected, read())

    def test_public_storm_batch_tracks_each_confirmed_copy_without_exposing_targets(self):
        from quorune.event_log_projection import TargetActivity, public_stack_motion

        seats = ["A", "B", "C", "D", "spectator"]
        refs = [f"S{i}" for i in range(63, 83)]
        def index(copies, public=True):
            batch = Event(12, 4, 29, "A", "precombat_main", "main", "A", "stack.storm.copy", "Storm",
                          {"source_trigger": "S62", "copies": copies, "targets": [["hidden"]] * len(copies)},
                          visibility=seats if public else ["A"])
            state = GameState("storm", GameConfig(), {s: PlayerState(s, s) for s in "ABCD"},
                              {}, {}, {}, list("ABCD"), None, None, events=[batch], event_sequence=12, revision=4)
            activity = TargetActivity()
            activity.refresh(state.events, (), {}, is_public=lambda event: "spectator" in event.visibility)

            def motion(ref, code="stack.resolve"):
                end = Event(13, 5, 29, "A", "precombat_main", "main", "A", code, "Left stack",
                            {"stack": ref}, visibility=seats)
                return public_stack_motion(state, end, {}, activity.stack_commit, lambda _: True)
            return motion

        committed = index(refs)
        for ref in reversed(refs):
            self.assertEqual({"v": 1, "kind": "stack", "ref": ref}, committed(ref))
        self.assertEqual("S63", committed("S63", "stack.counter")["ref"])
        self.assertIsNone(committed("S62"))
        self.assertIsNone(index(refs, public=False)("S63"))
        for malformed in (["S63", "S63"], ["S63", None], ["S63", "invalid"], ["S63", "S62"]):
            self.assertIsNone(index(malformed)("S63"))

    def test_copy_resolution_only_links_public_damage_by_exact_incarnation(self):
        from quorune.event_log_projection import PublicSpellPosition, attach_resolved_damage

        copy = PublicSpellPosition("private-copy-key", "O11", "A", 2, copied=True)
        hit = {
            "source": "O11", "source_object_id": copy.object_id, "source_zone": "stack",
            "source_logical_object_id": "private-copy-key@2", "target_kind": "player",
            "target": "B", "player": "B", "amount": 3, "combat": False, "first_strike_step": False,
        }
        def read(*, details=None, public=True, previous=True, actor="A", stack="S11", revision=5):
            seats = ["A", "B", "spectator"]
            damage = Event(12, 5, 2, "A", "precombat_main", "main", "A", "effect.damage", "Damage",
                           {"damage_event": details or hit}, changed_players=["B"], visibility=seats)
            resolve = Event(13, revision, 2, "A", "precombat_main", "main", actor, "stack.resolve", "Resolved",
                            {"stack": stack}, visibility=seats if public else ["A"])
            state = GameState("copy", GameConfig(), {s: PlayerState(s, s) for s in "AB"},
                              {}, {}, {}, list("AB"), None, None, events=[damage, resolve],
                              event_sequence=13, revision=5)
            rows = [{"id": 12, "c": "effect.damage", "pub": True},
                    {"id": 13, "c": "stack.resolve", "pub": True,
                     "motion": {"v": 1, "kind": "stack", "ref": "S11"}}]
            attach_resolved_damage(state, rows, {}, {}, {"S11": copy} if previous else {})
            return rows

        linked = read()
        self.assertEqual([12], linked[1]["motion"].get("damage_events"))
        self.assertEqual({"v": 1, "kind": "effect_damage",
                          "hits": [{"amount": 3, "recipient": {"kind": "seat", "ref": "B"}}]}, linked[0]["motion"])
        self.assertNotIn("private-copy-key", json.dumps(linked))
        self.assertNotIn("O11", json.dumps(linked))
        for rows in (read(public=False), read(previous=False), read(actor="B"), read(stack="S12"),
                     read(revision=4), read(details={**hit, "source_logical_object_id": "private-copy-key@3"}),
                     read(details={**hit, "source": "O10"}), read(details={**hit, "amount": 0})):
            self.assertNotIn("damage_events", rows[1]["motion"])

    def test_opponent_motion_uses_public_actual_amounts_without_inventing_damage_or_gain(self):
        def event(index, code, details, public=True):
            return Event(index, 5, 2, "A", "precombat_main", "main", "A", code, "Public change",
                         details, changed_players=["A", "B", "C"],
                         visibility=list("ABC") + ["spectator"] if public else ["A"], importance=1)

        hit = {"combat": False, "damage_step": None, "first_strike_step": False, "amount": 1,
               "target_kind": "player", "target": "B", "player": "B"}
        direct = {"damage_events": [hit]}
        transfer = {"players": ["B", "C"], "resolved_losses": {"B": 4, "C": 0}, "source": "secret"}
        events = [
            event(1, "effect.damage", direct),
            event(2, "effect.damage", {**direct, "opponents": ["B", "C"]}),
            event(3, "effect.life", transfer),
            event(4, "effect.life", {"opponents": ["B", "C"], "deltas": {"A": 1, "B": -1, "C": -1}}),
            event(5, "effect.life", transfer, False),
            event(6, "effect.life", {"player": "B", "delta": -3}),
            event(7, "effect.life", {"players": ["B"], "resolved_losses": {"B": True}}),
        ]
        state = GameState("opponents", GameConfig(), {seat: PlayerState(seat, seat) for seat in "ABC"},
                          {}, {}, {}, list("ABC"), None, None, events=events, event_sequence=7, turn_sequence=2)
        for principal in ("pilot:A", "spectator"):
            rows = StateProjector(None, state)._events(principal, 0)
            cues = {row["id"]: row["motion"] for row in rows if "motion" in row}
            self.assertEqual({1, 2, 3, 4}, set(cues))
            self.assertNotIn("each_opponent", cues[1])
            self.assertEqual({**cues[1], "each_opponent": True}, cues[2])
            self.assertEqual({"v": 1, "kind": "opponent_loss", "losses": {"B": 4}}, cues[3])
            self.assertEqual({"v": 1, "kind": "opponent_loss", "losses": {"B": 1, "C": 1}}, cues[4])
            self.assertNotIn("secret", json.dumps(cues))

    def test_effect_damage_motion_exports_dealt_amounts_without_sources_or_combat(self):
        def permanent(obj, ref, **kwargs):
            return CardInstance(obj, ref, "11" * 16, obj, "A", "A", "battlefield",
                                zone_change_counter=2, **kwargs)

        walker, hidden = permanent("walker", "A11"), permanent("concealed", "A12", face_down=True)
        seat = {"target": "B", "player": "B", "target_kind": "player"}
        card = {"target": walker.ref, "target_object_id": walker.object_id, "target_kind": "permanent",
                "target_logical_object_id": walker.logical_object_id}
        hidden_target = {**card, "target": hidden.ref, "target_object_id": hidden.object_id,
                         "target_logical_object_id": hidden.logical_object_id}

        def hit(recipient, **kwargs):
            return {"combat": False, "damage_step": None, "first_strike_step": False,
                    "amount": 2, "assigned_amount": 4, "source": "secret-origin", **recipient, **kwargs}

        def event(index, details, code="effect.damage", visibility=("A", "B", "spectator")):
            return Event(index, 5, 2, "A", "combat", "declare_blockers", "A", code, "Damage",
                         details, changed_players=["B"], changed_objects=[walker.object_id, hidden.object_id],
                         visibility=list(visibility), importance=2)

        events = [
            event(1, {"damage_event": hit(seat)}),
            event(2, {"damage_events": [hit(seat, amount=0), hit(card, amount=1), hit(hidden_target),
                                         hit(card, target_logical_object_id="walker@1")]}),
            event(3, {"damage_event": hit(seat, amount=0)}, "effect.damage.prevented"),
            event(4, {"damage_event": hit(seat, combat=True)}),
            event(5, {"damage_event": hit(seat)}, visibility=("A", "analyst")),
            event(6, {"damage_events": [hit(seat)] * 33}),
            event(7, {"damage_event": hit({**seat, "target": "A", "player": "A"})}),
        ]
        state = GameState("effect-cues", GameConfig(), {seat: PlayerState(seat, seat) for seat in "AB"},
                          {card.object_id: card for card in (walker, hidden)}, {}, {}, list("AB"),
                          None, None, events=events, event_sequence=7, turn_sequence=2)
        before = authoritative_state_hash(state)
        projector = StateProjector(None, state)
        for principal in ("pilot:A", "pilot:B", "spectator", "analyst"):
            with self.subTest(principal=principal):
                live = projector._events(principal, 0)
                motion = {row["id"]: row["motion"] for row in live if "motion" in row}
                self.assertEqual({
                    1: {"v": 1, "kind": "effect_damage", "hits": [{"recipient": {"kind": "seat", "ref": "B"}, "amount": 2}]},
                    2: {"v": 1, "kind": "effect_damage", "hits": [{"recipient": {"kind": "card", "ref": "A11"}, "amount": 1}]},
                }, motion)
                self.assertNotIn("secret-origin", json.dumps(live))
                self.assertNotIn("motion", json.dumps(projector.event_page("spectator")))
        self.assertEqual(before, authoritative_state_hash(state))

    def test_life_motion_only_reports_resolved_public_amounts(self):
        players = {seat: PlayerState(seat, seat) for seat in "ABC"}
        gain = {"player": "A", "requested_gain": 3, "resolved_gain": 6, "resolved_loss": 0}
        loss = {"player": "B", "requested_loss": 7, "resolved_loss": 2, "resolved_gain": 0}
        prevented = {"player": "C", "requested_loss": 3, "resolved_gain": 0, "resolved_loss": 0}

        def life(index, rows, changed="AB", private=False, code="effect.life"):
            return Event(index, 6, 2, "A", "precombat_main", "main", "A", code, "Life changed.",
                         {"life_players": rows, "private": "hidden-origin"}, importance=2,
                         changed_players=list(changed), visibility=["A"] if private else [*players, "spectator"])

        events = [life(1, [gain, loss, prevented]), life(2, [prevented]), life(3, [gain, gain]),
                  life(4, [gain], private=True), life(5, [gain], changed="B"),
                  life(6, [dict(gain, resolved_gain=True)]), life(7, [dict(loss, resolved_loss=-1)]),
                  life(8, [gain], code="life.pay"), life(9, [dict(gain, player="unknown")])]
        state = GameState("life", GameConfig(), players, {}, {}, {}, list(players), None, None,
                          turn_sequence=2, revision=6, events=events, event_sequence=len(events))
        projector = StateProjector(None, state)
        for principal in ("pilot:A", "pilot:B", "spectator", "analyst"):
            with self.subTest(principal=principal):
                live = projector._events(principal, 0)
                self.assertEqual({1: {"v": 1, "gains": {"A": 6}, "losses": {"B": 2}}},
                                 {row["id"]: row["life_cues"] for row in live if "life_cues" in row})
                self.assertNotIn("hidden-origin", json.dumps(live))

    def test_public_shuffle_motion_names_only_the_confirmed_library(self):
        players = {seat: PlayerState(seat, seat) for seat in "AB"}

        def shuffle(index, changed, visibility=("A", "B", "spectator")):
            return Event(index, 6, 2, "A", "precombat_main", "main", "A", "library.shuffle",
                         "hidden-summary", {"reason": "hidden-input", "count": 994},
                         importance=0, changed_players=changed, visibility=list(visibility))

        events = [shuffle(1, ["B"]), shuffle(2, ["A"]), shuffle(3, ["B"], ("A",)),
                  shuffle(4, []), shuffle(5, ["A", "B"]), shuffle(6, ["unknown"])]
        state = GameState("shuffle", GameConfig(), players, {}, {}, {}, list(players), None, None,
                          turn_sequence=2, revision=6, events=events, event_sequence=len(events))
        before = authoritative_state_hash(state)
        projector = StateProjector(None, state)
        for principal in ("pilot:A", "pilot:B", "spectator", "analyst"):
            with self.subTest(principal=principal):
                live = projector._events(principal, 0)
                self.assertEqual([1, 2], [row["id"] for row in live])
                self.assertEqual([{"v": 1, "kind": "shuffle", "seat": seat} for seat in "BA"],
                                 [row["motion"] for row in live])
                self.assertEqual(["A", "A"], [row["a"] for row in live])
                self.assertTrue(all(row["pub"] for row in live))
                self.assertNotIn("hidden", json.dumps(live))
                self.assertNotIn("994", json.dumps(live))
                self.assertEqual(live[1:], projector._events(principal, 1))
        self.assertEqual(before, authoritative_state_hash(state))

    def test_library_exile_motion_hides_order_and_requires_a_public_destination(self):
        from quorune.event_motion_projection import PublicZonePosition, attach_public_zone_transfers

        players = {seat: PlayerState(seat, seat) for seat in "AB"}
        events = [
            Event(i, 6, 2, "A", "precombat_main", "main", "A", "zone.move", "Moved",
                  {"object": f"B{i}", "from": "library", "to": "exile"},
                  changed_objects=[f"physical-{i}"], changed_players=["B"], visibility=["A", "B", "spectator"])
            for i in range(1, 6)
        ]
        state = GameState("exile", GameConfig(), players, {}, {}, {}, list(players), None, None,
                          turn_sequence=2, revision=6, events=events, event_sequence=5)
        rows = [{"id": i, "c": "zone.move", "pub": i != 4} for i in range(1, 6)]
        after = {f"physical-{i}": PublicZonePosition(f"B{i}", "B", "exile", 1) for i in (1, 2, 4)}
        after["physical-5"] = PublicZonePosition("B5", "B", "graveyard", 2)
        attach_public_zone_transfers(state, rows, {}, after)
        sleeve = {"v": 1, "kind": "pile_move", "from": "lib", "to": "ex", "seat": "B"}
        self.assertEqual([sleeve, sleeve, None, None, None], [row.get("motion") for row in rows])

    def test_batch_library_motion_emits_only_correlated_counts_and_no_cards(self):
        from quorune.event_motion_projection import PublicZonePosition, attach_public_zone_transfers

        players = {seat: PlayerState(seat, seat) for seat in "ABC"}
        players["A"].zones["hand"].append("private-result")
        moves = [
            ("library.opponents_exile_top", {"count": 2, "objects": ["B1", "C1"]}, ["physical-B", "physical-C"]),
            ("library.search", {"count": 1, "destination": "hand"}, ["private-result"]),
            ("library.search", {"count": 1, "destination": "hand", "searched_zones": ["library", "graveyard"]},
             ["private-result"]),
            ("library.opponents_exile_top", {"count": 1, "objects": []}, []),
        ]
        events = [Event(i, 6, 2, "A", "precombat_main", "main", "A", code, "Moved", details,
                        changed_objects=objects, changed_players=list(players))
                  for i, (code, details, objects) in enumerate(moves, 1)]
        state = GameState("batch", GameConfig(), players, {}, {}, {}, list(players), None, None,
                          turn_sequence=2, revision=6, events=events, event_sequence=len(events))
        after = {"physical-" + seat: PublicZonePosition(seat + "1", seat, "exile", 1) for seat in "BC"}
        rows = [{"id": event.event_id, "c": event.code, "pub": True} for event in events]
        attach_public_zone_transfers(state, rows, {}, after)
        self.assertEqual([
            {"v": 1, "kind": "library_exile", "counts": {"B": 1, "C": 1}},
            {"v": 1, "kind": "pile_move", "from": "lib", "to": "hand", "count": 1, "seat": "A"},
            None, None,
        ], [row.get("motion") for row in rows])

    def test_control_motion_requires_the_same_public_battlefield_incarnation(self):
        from quorune.event_motion_projection import PublicZonePosition, attach_public_zone_transfers

        players = {seat: PlayerState(seat, seat) for seat in "AB"}
        event = Event(1, 6, 2, "A", "precombat_main", "main", None, "control.change", "Moved",
                      {"object": "A1", "from": "A", "to": "B"}, changed_objects=["card"], changed_players=["A", "B"])
        state = GameState("control", GameConfig(), players, {}, {}, {}, list(players), None, None,
                          turn_sequence=2, revision=6, events=[event], event_sequence=1)
        before = {"card": PublicZonePosition("A1", "A", "battlefield", 1)}
        after = PublicZonePosition("A1", "B", "battlefield", 1)
        for destination in (after, after._replace(counter=2), after._replace(seat="A"), after._replace(zone="exile")):
            row = {"id": 1, "c": event.code, "pub": True}
            attach_public_zone_transfers(state, [row], before, {"card": destination})
            self.assertEqual(destination == after, "motion" in row)

    def test_graveyard_exile_set_only_animates_public_cards_committed_to_the_same_seat(self):
        from quorune.event_motion_projection import PublicZonePosition, attach_public_zone_transfers

        players = {seat: PlayerState(seat, seat) for seat in "AB"}
        ids = ["shown", "hidden", "replaced", "moved-twice"]
        event = Event(1, 6, 2, "A", "precombat_main", "main", "A", "effect.public_zone_move_set", "Moved",
                      {"origin": "graveyard", "requested_destination": "exile", "affected_count": len(ids)},
                      changed_objects=ids, changed_players=["B"], visibility=["A", "B", "spectator"], importance=2)
        state = GameState("bog", GameConfig(), players, {}, {}, {}, list(players), None, None,
                          turn_sequence=2, revision=6, events=[event], event_sequence=1)
        before = {oid: PublicZonePosition("B" + str(i), "B", "graveyard", 1) for i, oid in enumerate(ids)}
        after = {"shown": PublicZonePosition("B0", "B", "exile", 2),
                 "replaced": PublicZonePosition("B2", "B", "command", 2),
                 "moved-twice": PublicZonePosition("B3", "B", "exile", 3)}
        row = {"id": 1, "c": event.code, "pub": True}
        attach_public_zone_transfers(state, [row], before, after)
        self.assertEqual({"v": 1, "kind": "transfer_set", "from": "gy", "to": "ex",
                          "cards": [{"ref": "B0", "seat": "B"}]}, row["motion"])

    def test_public_set_motion_checks_both_cursors_and_the_committed_destination(self):
        db, _, _ = load_assets()
        print_record = db.lookup("Memnite", fuzzy=False)
        players = {seat: PlayerState(seat, seat) for seat in "AB"}
        state = GameState("bulk-exile", GameConfig(), players, {}, {}, {}, list(players),
                          None, None, turn_sequence=2, revision=5)

        def fixture(index, zone="battlefield", **kwargs):
            ref = f"A{index:02d}"
            card = CardInstance("physical-" + ref, ref, print_record.oracle_id, print_record.name,
                                "A", "A", zone, zone_change_counter=2, **kwargs)
            state.cards[card.object_id] = card
            players["A"].zones[zone].append(card.object_id)
            return card

        moved = [fixture(i) for i in range(1, 37)]
        before_hidden = fixture(41, face_down=True)
        hidden = fixture(42)
        phased = fixture(43, phased_out=True)
        blink = fixture(44)
        replaced = fixture(45)
        untouched = fixture(46)
        projector = StateProjector(db, state)
        cursors = {p: ProjectionCursor() for p in ("pilot:A", "pilot:B", "spectator")}
        for principal, cursor in cursors.items():
            projector.packet(principal, cursor)

        before_hidden.face_down = False
        hidden.face_down = True
        phased.phased_out = False
        for card in [*moved, before_hidden, hidden, phased, blink, replaced]:
            players["A"].zones["battlefield"].remove(card.object_id)
            card.zone = "graveyard" if card is replaced else "exile"
            card.zone_change_counter += 2 if card is blink else 1
            players["A"].zones[card.zone].append(card.object_id)
        state.revision = 6
        changed = list(state.cards)
        state.events.append(Event(
            1, 6, 2, "A", "precombat_main", "main", "A", "effect.public_zone_move_set",
            "Move set", {"origin": "battlefield", "requested_destination": "exile", "affected_count": len(changed)},
            changed_objects=changed, changed_players=["A"], visibility=["A", "B", "spectator"], importance=2,
        ))
        state.event_sequence = 1
        expected = [{"ref": card.ref, "seat": "A", "to": "ex"} for card in moved]
        digest = authoritative_state_hash(state)
        for principal, cursor in cursors.items():
            with self.subTest(principal=principal):
                live = projector.packet(principal, cursor)
                self.assertEqual([{"v": 1, "cards": expected}],
                                 [row["departure_cues"] for row in live["events"] if "departure_cues" in row])
                self.assertNotIn("physical-", json.dumps(live["events"]))
                self.assertNotIn("departure_cues", json.dumps(projector.packet(principal, cursor)))
        self.assertNotIn("departure_cues", json.dumps(projector.packet("spectator", ProjectionCursor())))
        self.assertNotIn("departure_cues", json.dumps(projector.event_page("spectator")))
        self.assertEqual(digest, authoritative_state_hash(state))
        self.assertEqual("battlefield", untouched.zone)

    def test_entry_cues_use_only_fresh_committed_battlefield_history(self):
        from quorune.model import TurnHistory, TurnHistoryEvent

        db, _, _ = load_assets()
        print_record = db.lookup("Memnite", fuzzy=False)
        players = {seat: PlayerState(seat, seat) for seat in "AB"}
        history = TurnHistory(turn_sequence=2)
        state = GameState("entry-cues", GameConfig(), players, {}, {}, {}, list(players),
                          None, None, turn_sequence=2, revision=5, turn_history=history)

        def fixture_permanent(ref, zone, **kwargs):
            obj = CardInstance("physical-" + ref, ref, print_record.oracle_id, print_record.name, "A", "A",
                               zone, zone_change_counter=2, **kwargs)
            state.cards[obj.object_id] = obj
            players["A"].zones[zone].append(obj.object_id)
            return obj

        def mark(obj, kind="permanent_entered"):
            history.events.append(TurnHistoryEvent(kind, actor="A", object_incarnation=obj.logical_object_id,
                                                  types=("artifact",)))

        old = fixture_permanent("A01", "battlefield")
        phased = fixture_permanent("A02", "battlefield", phased_out=True)
        concealed = fixture_permanent("A03", "battlefield", face_down=True)
        blink = fixture_permanent("A04", "battlefield")
        stale = fixture_permanent("A05", "battlefield")
        bounced = fixture_permanent("B08", "battlefield")
        bounced.owner = "B"
        found = fixture_permanent("A06", "library")
        hidden_entry = fixture_permanent("A07", "library", face_down=True)
        for prior in (old, phased, concealed, blink, stale):
            mark(prior)
        projector = StateProjector(db, state)
        cursors = {principal: ProjectionCursor() for principal in ("pilot:A", "pilot:B", "spectator")}
        for principal, cursor in cursors.items():
            self.assertNotIn("entry_cues", json.dumps(projector.packet(principal, cursor)))

        state.revision = 6
        phased.phased_out = False
        concealed.face_down = False
        mark(blink, "permanent_left")
        blink.zone_change_counter += 2
        mark(blink)
        stale.zone_change_counter += 2
        mark(stale)  # Its earlier battlefield departure is unproved.
        for obj in (found, hidden_entry):
            players["A"].zones[obj.zone].remove(obj.object_id)
            obj.zone, obj.zone_change_counter = "battlefield", 3
            players["A"].zones[obj.zone].append(obj.object_id)
            mark(obj)
        mark(bounced, "permanent_left")
        players["A"].zones["battlefield"].remove(bounced.object_id)
        bounced.zone, bounced.controller, bounced.zone_change_counter = "hand", "B", 3
        bounced.known_to = ["A", "B"]
        players["B"].zones["hand"].append(bounced.object_id)
        token = fixture_permanent("T01", "battlefield", is_token=True, object_kind="token")
        mark(token)
        state.events.extend([
            Event(1, 6, 2, "A", "precombat_main", "main", "A", "zone.move", "Entered battlefield",
                  {"object": found.ref, "from": "library", "to": "battlefield"},
                  changed_objects=[found.object_id], changed_players=["A"], visibility=["A", "B", "spectator"]),
            Event(2, 6, 2, "A", "precombat_main", "main", "A", "token.create", "A created 1 token",
                  {"objects": [token.ref], "count": 1}, changed_objects=[token.object_id],
                  changed_players=["A"], visibility=["A", "B", "spectator"]),
        ])
        state.event_sequence = 2
        stable = authoritative_state_hash(state)
        for principal, cursor in cursors.items():
            with self.subTest(principal=principal):
                live = projector.packet(principal, cursor)
                self.assertEqual(
                    [{"v": 1, "cards": [{"ref": "A04", "seat": "A"}, {"ref": "A06", "seat": "A", "from": "lib"},
                                         {"ref": "T01", "seat": "A"}]}],
                    [row["entry_cues"] for row in live["events"] if "entry_cues" in row],
                )
                self.assertEqual([{"v": 1, "cards": [{"ref": "B08", "seat": "B"}]}],
                                 [row["return_cues"] for row in live["events"] if "return_cues" in row])
                self.assertNotIn("physical-", json.dumps(live))
                self.assertNotIn("entry_cues", json.dumps(projector.packet(principal, cursor)))
        self.assertNotIn("entry_cues", json.dumps(projector.packet("spectator", ProjectionCursor())))
        self.assertNotIn("entry_cues", json.dumps(projector.event_page("spectator")))
        self.assertEqual(stable, authoritative_state_hash(state))

    def test_stack_arrivals_require_a_public_physical_spell_and_its_exact_destination(self):
        db, _, _ = load_assets()
        players = {seat: PlayerState(seat, seat) for seat in "AB"}
        state = GameState("stack-arrivals", GameConfig(), players, {}, {}, {}, list(players),
                          None, None, turn_sequence=2, revision=5)
        audience = ["A", "B", "spectator"]

        def spell(index, *, face_down=False, kind="spell", visibility=audience):
            definition = db.lookup("Sol Ring", fuzzy=False)
            card = CardInstance(f"physical-{index}", f"A{index:02}", definition.oracle_id, definition.name,
                                "A", "A", "stack", zone_change_counter=2, face_down=face_down)
            item = StackItem(f"item-{index}", f"S{index}", kind, "A", definition.name,
                             card_object_id=card.object_id, visibility=visibility)
            state.cards[card.object_id] = card
            state.stack.append(item)
            add_event(item, "stack.copy" if kind == "spell_copy" else "stack.cast", visibility=visibility)
            return card, item

        def add_event(item, code, *, actor="A", visibility=audience, **details):
            index = state.event_sequence + 1
            key = "copy_stack" if code == "stack.copy" else "stack"
            state.events.append(Event(index, state.revision, 2, "A", "precombat_main", "main",
                                      actor, code, code, {key: item.ref, **details},
                                      changed_players=[actor], visibility=list(visibility), importance=2))
            state.event_sequence = index

        def move(pair, destination, *, code="stack.resolve", changes=None, actor="A", **details):
            card, item = pair
            state.stack.remove(item)
            card.zone, card.face_down = destination, False
            card.zone_change_counter += 1 if changes is None else changes
            players["A"].zones[destination].append(card.object_id)
            add_event(item, code, actor=actor, **details)

        resolved = spell(1)
        countered = spell(2)
        illegal = spell(3)
        hidden = spell(4, face_down=True)
        jumped = spell(5)
        copy = spell(6, kind="spell_copy")
        private = spell(7, visibility=["A", "analyst"])
        shuffled = spell(8)
        shifted_control = spell(9)
        projector = StateProjector(db, state)
        cursors = {principal: ProjectionCursor() for principal in ("pilot:A", "pilot:B", "spectator")}
        for principal, cursor in cursors.items():
            full = projector.packet(principal, cursor)
            self.assertNotIn("physical-1", json.dumps(full))
            self.assertEqual(set("S" + str(value) for value in (1, 2, 3, 5, 8, 9)),
                             set(cursor.public_spell_positions))

        state.revision = 6
        move(resolved, "battlefield")
        move(countered, "exile", code="stack.counter", actor="B")
        move(illegal, "graveyard", code="stack.counter", reason="all targets illegal on resolution")
        move(hidden, "battlefield")
        move(jumped, "battlefield", changes=3)
        move(copy, "graveyard")
        move(private, "graveyard")
        move(shuffled, "library")
        move(shifted_control, "battlefield", actor="B")
        move(spell(10), "graveyard")  # The full stack visit was between two deliveries.
        before = authoritative_state_hash(state)
        for principal, cursor in cursors.items():
            with self.subTest(principal=principal):
                packet = projector.packet(principal, cursor)
                rows = {row["motion"]["ref"]: row["motion"] for row in packet["events"] if "motion" in row}
                self.assertEqual({
                    "S1": {"ref": "A01", "seat": "A", "zone": "bf"},
                    "S2": {"ref": "A02", "seat": "A", "zone": "ex"},
                    "S3": {"ref": "A03", "seat": "A", "zone": "gy"},
                }, {ref: motion["arrival"] for ref, motion in rows.items() if "arrival" in motion})
                self.assertTrue(rows["S3"]["did_not_resolve"])
                self.assertNotIn("did_not_resolve", rows["S2"])
                self.assertNotIn("physical-", json.dumps(packet))
                self.assertNotIn("events", projector.packet(principal, cursor))
        new_view = projector.packet("spectator", ProjectionCursor())
        self.assertFalse(any("arrival" in row.get("motion", {}) for row in new_view["events"]))
        self.assertNotIn('"arrival"', json.dumps(projector.event_page("spectator")))
        self.assertEqual(before, authoritative_state_hash(state))

    def test_public_transfers_require_one_visible_incarnation_change_and_an_exact_delta(self):
        db, _, _ = load_assets()
        def transfer_fixture_card(object_id, ref, name, zone, **kwargs):
            definition = db.lookup(name, fuzzy=False)
            return CardInstance(object_id, ref, definition.oracle_id, name, "A", "A", zone,
                                zone_change_counter=2, **kwargs)

        restored = transfer_fixture_card("object-restored", "A11", "Memnite", "graveyard")
        commander = transfer_fixture_card("object-commander", "A12", "Mishra, Eminent One", "graveyard", is_commander=True)
        known = transfer_fixture_card("object-known", "A13", "Memnite", "exile")
        hidden = transfer_fixture_card("object-hidden", "A14", "Memnite", "exile", face_down=True)
        bounced = transfer_fixture_card("object-bounced", "A15", "Memnite", "graveyard")
        stale = transfer_fixture_card("object-stale", "A16", "Memnite", "graveyard")
        players = {seat: PlayerState(seat, seat) for seat in "AB"}
        cards = (restored, commander, known, hidden, bounced, stale)
        state = GameState("transfer-cues", GameConfig(), players, {item.object_id: item for item in cards},
                          {}, {}, list(players), None, None, turn_sequence=2, revision=5)
        for item in cards:
            players[item.owner].zones[item.zone].append(item.object_id)

        projector = StateProjector(db, state)
        cursors = {principal: ProjectionCursor() for principal in ("pilot:A", "pilot:B", "spectator")}
        initial = {principal: projector.packet(principal, cursor) for principal, cursor in cursors.items()}
        self.assertNotIn(hidden.object_id, cursors["pilot:A"].public_zone_positions)
        self.assertNotIn("public_zone_positions", json.dumps(initial))

        def move(item, destination, *, code="zone.move", controller="A", changes=1, log_ref=None):
            from_zone = item.zone
            players[item.controller].zones[from_zone].remove(item.object_id)
            item.zone, item.controller, item.face_down = destination, controller, False
            item.zone_change_counter += changes
            players[controller].zones[destination].append(item.object_id)
            index = state.event_sequence + 1
            details = ({"choice": "command", "commander": item.ref, "origin": from_zone, "destination": destination}
                       if code == "state.commander_zone"
                       else {"object": log_ref or item.ref, "from": from_zone, "to": destination})
            state.events.append(Event(index, state.revision, 2, "A", "precombat_main", "main", "A", code,
                                      code, details, changed_objects=[item.object_id], changed_players=["A", controller],
                                      visibility=["A", "B", "spectator"], importance=2))
            state.event_sequence = index

        state.revision = 6
        move(restored, "battlefield", controller="B")
        move(commander, "command", code="state.commander_zone")
        move(known, "graveyard")
        move(hidden, "battlefield")
        move(bounced, "battlefield", changes=3)
        move(stale, "battlefield", log_ref=restored.ref)
        before = authoritative_state_hash(state)
        for principal, cursor in cursors.items():
            with self.subTest(principal=principal):
                packet = projector.packet(principal, cursor)
                self.assertEqual("delta", packet["mode"])
                self.assertEqual({
                    1: {"v": 1, "kind": "transfer", "ref": "A11", "from": {"seat": "A", "zone": "gy"},
                        "to": {"seat": "B", "zone": "bf"}},
                    2: {"v": 1, "kind": "transfer", "ref": "A12", "from": {"seat": "A", "zone": "gy"},
                        "to": {"seat": "A", "zone": "cmd"}},
                    3: {"v": 1, "kind": "transfer", "ref": "A13", "from": {"seat": "A", "zone": "ex"},
                        "to": {"seat": "A", "zone": "gy"}},
                }, {row["id"]: row["motion"] for row in packet["events"] if "motion" in row})
                self.assertNotIn("object-hidden", json.dumps(packet))
                self.assertNotIn("events", projector.packet(principal, cursor))
        self.assertFalse(any("motion" in row for row in projector.packet("spectator", ProjectionCursor())["events"]))
        self.assertNotIn('"motion"', json.dumps(projector.event_page("spectator")))
        self.assertFalse(any("motion" in row for row in projector.packet("spectator", ProjectionCursor(
            snapshot=initial["spectator"]["state"], view_hash=initial["spectator"]["view"], packet_no=1,
            observation_principal="pilot:A"))["events"]))
        self.assertEqual(before, authoritative_state_hash(state))

        state.revision = 8
        move(known, "exile")
        skipped = projector.packet("spectator", cursors["spectator"])
        self.assertFalse(any("motion" in row for row in skipped["events"]))

    def test_live_departure_motion_corroborates_visible_destinations_and_omits_hidden_ones(self):
        gone = CardInstance("moved", "A11", "11111111-moved", "Relic", "A", "A", "graveyard",
                            zone_change_counter=2)
        exiled = CardInstance("exiled", "A12", "22222222-exiled", "Exiled Relic", "B", "B", "exile",
                              zone_change_counter=3)
        hidden = CardInstance("hidden", "A13", "33333333-hidden", "Concealed Relic", "A", "A", "exile",
                              zone_change_counter=4, face_down=True)
        stale = CardInstance("stale", "A14", "44444444-stale", "Stale Relic", "A", "A", "graveyard",
                             zone_change_counter=4)
        returned = CardInstance("returned", "A16", "55555555-returned", "Returned Relic", "A", "A", "battlefield",
                                zone_change_counter=3)

        def event(index, code, details, subject=None):
            return Event(index, 6, 2, "A", "precombat_main", "main", "B", code, code, details,
                         changed_objects=[subject] if subject else [],
                         changed_players=["A", "B"], visibility=["A", "B", "spectator"], importance=2)

        events = [
            event(1, "permanent.destroyed", {"object": "A11", "destination": "graveyard"}, "moved"),
            event(2, "zone.move", {"object": "A12", "from": "battlefield", "to": "exile"}, "exiled"),
            event(3, "permanent.destroyed", {"object": "A13", "destination": "exile"}, "hidden"),
            event(4, "permanent.destroyed", {"object": "A14", "destination": "graveyard"}, "stale"),
            event(5, "permanent.destroyed", {"object": "A15", "destination": "graveyard"}, "former-token"),
            event(6, "permanent.destroy.regenerated", {"object": "A11"}, "moved"),
            event(7, "zone.move", {"from": "battlefield", "to": "exile"}, "hidden"),
            event(8, "card.mill", {"player": "A", "count": 2, "objects": ["A11", "A13"]}),
            event(9, "zone.move", {"object": "A16", "from": "battlefield", "to": "exile"}, "returned"),
            event(10, "permanent.exile", {"object": "A12", "requested_destination": "exile", "destination": "exile"}, "exiled"),
            event(11, "permanent.exile", {"object": "A13", "requested_destination": "exile", "destination": "exile"}, "hidden"),
            event(12, "permanent.exile", {"object": "A11", "requested_destination": "exile", "destination": "graveyard"}, "moved"),
        ]
        from quorune.model import TurnHistory, TurnHistoryEvent

        history = TurnHistory(turn_sequence=2, departure_history_version=1, events=[
            TurnHistoryEvent("permanent_left", actor="A", types=("artifact",), object_incarnation=ref)
            for ref in ("moved@1", "exiled@2", "hidden@3", "stale@1", "former-token@1", "returned@1")
        ])
        state = GameState("departure-cues", GameConfig(), {seat: PlayerState(seat, seat) for seat in "AB"},
                          {card.object_id: card for card in (gone, exiled, hidden, stale, returned)}, {}, {}, list("AB"),
                          None, None, events=events, event_sequence=12, turn_sequence=2, turn_history=history)
        before = authoritative_state_hash(state)
        projector = StateProjector(None, state)
        for principal in ("pilot:A", "pilot:B", "spectator"):
            with self.subTest(principal=principal):
                motion = {row["id"]: row["motion"] for row in projector._events(principal, 0) if "motion" in row}
                self.assertEqual({
                    1: {"v": 1, "kind": "depart", "ref": "A11", "to": "gy", "seat": "A"},
                    2: {"v": 1, "kind": "depart", "ref": "A12", "to": "ex", "seat": "B"},
                    3: {"v": 1, "kind": "depart", "ref": "A13"},
                    5: {"v": 1, "kind": "depart", "ref": "A15"},
                    8: {"v": 1, "kind": "mill", "count": 2, "seat": "A"},
                    9: {"v": 1, "kind": "depart", "ref": "A16"},
                    10: {"v": 1, "kind": "depart", "ref": "A12", "to": "ex", "seat": "B"},
                }, motion)
                # A hidden exile is not a public destruction. Suppress the
                # destination, object and face rather than issuing a bare cue.
                self.assertNotIn(11, motion)
                self.assertNotIn(12, motion)
                hidden_row = next(row for row in projector._events(principal, 0) if row["id"] == 11)
                self.assertNotIn("Concealed Relic", json.dumps(hidden_row))
        self.assertEqual(before, authoritative_state_hash(state))

    def test_live_draw_and_land_motion_reduce_proof_to_per_viewer_card_refs(self):
        drawn = CardInstance("drawn", "A11", "11111111-drawn", "Private draw", "A", "A", "hand")
        land = CardInstance("land", "A12", "11111111-land", "Public land", "A", "A", "battlefield")
        returned = CardInstance("returned", "A13", "11111111-returned", "Returned land", "A", "A", "battlefield",
                                zone_change_counter=3)

        def event(index, code, details, obj=None, *, audience=("A", "B", "spectator"), importance=2, actor="A"):
            return Event(index, 5, 2, "A", "precombat_main", "main", actor, code, code, details,
                         changed_objects=[obj] if obj else [], visibility=list(audience), importance=importance)

        events = [
            event(1, "card.draw", {"count": 1}),
            event(2, "card.draw.private", {"objects": ["A11"], "cards": ["Private draw"]}, "drawn",
                  audience=("A", "analyst"), importance=0),
            event(3, "card.draw", {"count": 1}),
            event(4, "card.draw.private", {"objects": ["A13"], "cards": ["returned"]}, "returned",
                  audience=("A", "analyst"), importance=0),
            event(5, "land.play", {"object": "A12"}, "land"),
            event(6, "land.play", {"object": "A13"}, "returned"),
            event(7, "card.draw", {"count": 1}, actor="B"),
        ]
        from quorune.model import TurnHistory, TurnHistoryEvent

        state = GameState("motion-zones", GameConfig(), {seat: PlayerState(seat, seat) for seat in "AB"},
                          {card.object_id: card for card in (drawn, land, returned)}, {}, {}, list("AB"),
                          None, None, events=events, event_sequence=7, turn_sequence=2,
                          turn_history=TurnHistory(turn_sequence=2, draw_identity_history_version=1,
                                                   land_play_history_version=1, events=[
                              TurnHistoryEvent("card_drawn", actor="A", object_incarnation=drawn.logical_object_id),
                              TurnHistoryEvent("land_played", actor="A", object_incarnation=land.logical_object_id),
                              TurnHistoryEvent("land_played", actor="A", object_incarnation="returned@1"),
                          ]))
        projector = StateProjector(None, state)
        before = authoritative_state_hash(state)
        common = {1: {"v": 1, "kind": "draw", "count": 1}, 3: {"v": 1, "kind": "draw", "count": 1},
                  5: {"v": 1, "kind": "land", "ref": "A12"}, 7: {"v": 1, "kind": "draw", "count": 1}}
        for principal in ("pilot:A", "pilot:B", "spectator", "analyst"):
            with self.subTest(principal=principal):
                live = projector._events(principal, 0)
                expected = {**common, 1: {**common[1], "ref": "A11"}} if principal == "pilot:A" else common
                self.assertEqual(expected, {row["id"]: row["motion"] for row in live if "motion" in row})
                self.assertFalse(any(row["c"] == "card.draw.private" for row in live))
                self.assertNotIn("Private draw", json.dumps(live))
        self.assertEqual(before, authoritative_state_hash(state))

    def test_live_stack_motion_uses_committed_public_stack_refs_without_exporting_private_details(self):
        public = CardInstance("visible", "A11", "11111111-public", "Public spell", "A", "A", "stack")
        hidden = CardInstance("concealed", "A12", "22222222-hidden", "Hidden spell", "A", "A", "stack",
                              face_down=True)
        stack = [
            StackItem("cast", "S1", "spell", "A", public.printed_name, card_object_id=public.object_id),
            StackItem("hidden", "S2", "spell", "A", hidden.printed_name, card_object_id=hidden.object_id),
            StackItem("trigger", "S3", "triggered_ability", "A", "Trigger"),
            StackItem("copy", "S4", "spell_copy", "A", "Copy"),
            StackItem("private", "S9", "triggered_ability", "A", "Private", visibility=["A"]),
            StackItem("activation", "S10", "activated_ability", "A", "Activated ability"),
        ]

        def event(index, code, ref, *, audience=("A", "B", "spectator"), actor="A"):
            key = "copy_stack" if code == "stack.copy" else "stack"
            return Event(index, 5, 2, "A", "precombat_main", "main", actor, code, code,
                         {key: ref, "private_proof": "never-send"}, visibility=list(audience), importance=2)

        events = [
            event(1, "stack.cast", "S1"),
            event(2, "stack.cast", "S2"),
            event(3, "stack.trigger", "S3"),
            event(4, "stack.copy", "S4"),
            event(5, "stack.activate", "S5"),
            event(6, "stack.resolve", "S5"),
            event(7, "stack.cast", "S6"),
            event(8, "stack.counter", "S6", actor="B"),
            event(9, "stack.trigger", "S7", audience=("A", "analyst")),
            event(10, "stack.resolve", "S7"),
            event(11, "stack.counter", "S1", actor="B"),  # The same public item is still on the stack.
            event(12, "stack.resolve", "S8"),             # No public commit.
            event(13, "stack.trigger", "S9"),             # The live item has a restricted audience.
            event(14, "stack.activate", "S10"),
            event(15, "stack.retarget", "S1"),            # Still the same stack item.
        ]
        state = GameState("stack-motion", GameConfig(), {seat: PlayerState(seat, seat) for seat in "AB"},
                          {card.object_id: card for card in (public, hidden)}, {}, {}, list("AB"), None, None,
                          stack=stack, events=events, event_sequence=15)
        projector = StateProjector(None, state)
        before = authoritative_state_hash(state)
        journal = [row.to_dict() for row in events]
        for principal in ("pilot:A", "pilot:B", "spectator", "analyst"):
            with self.subTest(principal=principal):
                rows = projector._events(principal, 0)
                motion = {row["id"]: row["motion"] for row in rows if "motion" in row}
                self.assertEqual({event_id: {"v": 1, "kind": "stack", "ref": ref} for event_id, ref in
                                  ((1, "S1"), (3, "S3"), (4, "S4"), (6, "S5"), (8, "S6"), (14, "S10"))}, motion)
                self.assertNotIn("never-send", json.dumps(rows))
        self.assertFalse(any("motion" in row for row in projector.event_page("spectator")["events"]))
        self.assertEqual(before, authoritative_state_hash(state))
        self.assertEqual(journal, [row.to_dict() for row in events])

    def test_damage_activity_names_only_one_proven_public_source_in_both_feeds(self):
        attacker = CardInstance("dealer", "A10", "dealer-oracle", "Raging Goblin", "A", "A", "battlefield")
        other = CardInstance("other", "A11", "other-oracle", "Other Goblin", "A", "A", "battlefield")
        hidden = CardInstance("secret", "A12", "private-oracle", "Concealed source", "A", "A", "battlefield", face_down=True)
        spell = CardInstance("spell", "A13", "spell-oracle", "Lightning Bolt", "A", "A", "graveyard")

        def hit(card, target="B", amount=1, **fields):
            return {"source": card.ref, "source_zone": "battlefield", "source_object_id": card.object_id,
                    "source_logical_object_id": card.logical_object_id, "target": target, "amount": amount, **fields}

        def event(number, *hits, code="combat.damage", private=False):
            return Event(number, 4, 2, "A", "combat", "combat_damage", None, code, code,
                         {"damage_events": list(hits)}, importance=2, visibility=["A"] if private else [])

        cast = Event(9, 3, 2, "A", "combat", "combat_damage", "A", "stack.cast", "A cast S1 Lightning Bolt.",
                     {"stack": "S1", "object": spell.ref}, changed_objects=[spell.object_id], importance=2)
        resolved = Event(11, 4, 2, "A", "combat", "combat_damage", "A", "stack.resolve", "Resolved S1 Lightning Bolt.",
                         {"stack": "S1"}, importance=2)
        events = [
            event(1, hit(attacker), hit(attacker, "C", 2), hit(other, amount=0)),
            event(2, hit(attacker), hit(other)),
            event(3, hit(hidden, source_oracle_id=hidden.oracle_id)),
            event(4, hit(attacker, source_logical_object_id="dealer@99")),
            event(5, hit(attacker), hit(attacker, source_object_id=other.object_id)),
            event(6, hit(attacker, amount=0)),
            event(7, hit(attacker), private=True),
            event(8, hit(attacker), code="effect.damage"),
            cast, event(10, hit(spell, source_zone="stack"), code="effect.damage"), resolved,
            event(12, hit(spell, source_zone="stack"), code="effect.damage"),
        ]
        state = GameState("source-activity", GameConfig(), {seat: PlayerState(seat, seat) for seat in "ABC"},
                          {card.object_id: card for card in (attacker, other, hidden, spell)}, {}, {}, list("ABC"),
                          None, None, events=events, event_sequence=len(events))
        projector = StateProjector(None, state)
        before = authoritative_state_hash(state)
        for principal in ("pilot:A", "pilot:B", "spectator", "analyst"):
            for feed in (projector._events(principal, 0), projector.event_page(principal)["events"]):
                with self.subTest(principal=principal, history="code" in feed[0]):
                    rows = {row["id"]: row for row in feed}
                    for index in (1, 8):
                        self.assertEqual({"v": 1, "kind": "permanent", "label": "Raging Goblin"}, rows[index]["source"])
                    self.assertEqual({"v": 1, "kind": "spell", "label": "Lightning Bolt"}, rows[10]["source"])
                    self.assertEqual({"v": 1, "kind": "spell"}, rows[12]["source"])
                    self.assertNotIn("source", rows[2])
                    self.assertNotIn("source", rows[6])
                    self.assertNotIn("source", rows.get(7, {}))
                    for index in (3, 4, 5):
                        self.assertEqual({"v": 1, "kind": "permanent"}, rows[index]["source"])
                    self.assertNotIn(hidden.printed_name, json.dumps(feed))
                    self.assertNotIn(hidden.oracle_id, json.dumps(feed))
        self.assertEqual(before, authoritative_state_hash(state))

        from quorune.record import event_for_trace, event_from_record

        for level in ("standard", "minimal"):
            with self.subTest(trace=level):
                state.events = [event_from_record(event_for_trace(row, level)) for row in events]
                recorded = StateProjector(None, state).event_page("spectator")["events"]
                self.assertEqual("Raging Goblin", recorded[0]["source"]["label"])
                self.assertEqual("Lightning Bolt", next(row for row in recorded if row["id"] == 10)["source"]["label"])
        for field, value in (("source_object_id", "another-card"), ("source", attacker.ref),
                             ("source_logical_object_id", ""), ("amount", False)):
            with self.subTest(mismatched_field=field):
                invalid = hit(spell, source_zone="stack")
                invalid[field] = value
                state.events = [cast, event(10, invalid, code="effect.damage"), resolved]
                entry = StateProjector(None, state).event_page("spectator")["events"][1]
                self.assertNotIn("label", entry.get("source", {}))
        state.events = events
        attacker.zone_change_counter += 1
        self.assertNotIn("label", projector.event_page("spectator")["events"][0]["source"])

    def test_nontargeted_damage_activity_names_the_source_and_each_actual_recipient(self):
        commander = CardInstance("source", "D16", "7e5a7a1d-source", "Commodore Guff", "D", "D", "battlefield")
        events = [
            Event(1, 5, 2, "D", "precombat_main", "main", "D", "effect.damage", "Each opponent was dealt damage.",
                  {"damage_events": [
                      {"source": "D16", "source_zone": "battlefield", "target": "A", "amount": 3, "assigned_amount": 3},
                      {"source": "D16", "source_zone": "battlefield", "target": "B", "amount": 0, "assigned_amount": 3},
                      {"source": "D16", "source_zone": "battlefield", "target": "C", "amount": 3, "assigned_amount": 3},
                  ]}, visibility=[*list("ABCD"), "spectator"], importance=2),
            Event(2, 5, 2, "D", "precombat_main", "main", "D", "effect.damage", "Each opponent was dealt damage.",
                  {"damage_events": [], "dealt_amount": 0}, visibility=[*list("ABCD"), "spectator"], importance=2),
        ]
        state = GameState("damage-log", GameConfig(), {seat: PlayerState(seat, seat) for seat in "ABCD"},
                          {commander.object_id: commander}, {}, {}, list("ABCD"), None, None, events=events,
                          event_sequence=2)
        projector = StateProjector(None, state)
        hit, prevented = projector.event_page("spectator")["events"]
        self.assertEqual("Commodore Guff dealt 3 damage each to Seat A and Seat C.", hit["summary"])
        self.assertEqual(["Commodore Guff"], [card["n"] for card in hit["cards"]])
        self.assertEqual({"v": 1, "kind": "permanent"}, hit["source"])
        self.assertEqual("No damage was dealt.", prevented["summary"])
        self.assertNotIn("source", prevented)
        self.assertEqual(hit["summary"], projector._events("pilot:A", 0)[0]["s"])

    def test_activity_attribution_uses_typed_public_evidence_and_withholds_hidden_names(self):
        visible = CardInstance("visible-spell", "A1", "11111111-visible", "Visible spell", "A", "A", "stack")
        hidden = CardInstance("hidden-card", "A2", "22222222-hidden", "Hidden spell", "A", "A", "stack", face_down=True)
        land = CardInstance("played-land", "A3", "33333333-land", "Played land", "A", "A", "battlefield")
        stack = [
            StackItem("public", "S1", "spell", "A", visible.printed_name, card_object_id=visible.object_id),
            StackItem("hidden", "S2", "spell", "A", hidden.printed_name, card_object_id=hidden.object_id),
        ]

        def event(index, code, details, *, audience=("A", "B", "spectator"), changed=()):
            return Event(index, 5, 2, "A", "precombat_main", "main", None if code == "zone.move" else "A",
                         code, code, details, visibility=list(audience), changed_objects=list(changed), importance=2)

        events = [
            event(1, "stack.cast", {"stack": "S1", "object": visible.ref}, changed=(visible.object_id,)),
            event(2, "stack.cast", {"stack": "S2", "object": hidden.ref}, changed=(hidden.object_id,)),
            event(3, "stack.activate", {"stack": "S3", "source": hidden.ref}),
            event(4, "stack.resolve", {"stack": "S3"}),
            event(5, "stack.trigger", {"stack": "S4", "source": hidden.ref}, audience=("A", "analyst")),
            event(6, "stack.resolve", {"stack": "S4"}),
            event(7, "zone.move", {"from": "hand", "to": "battlefield", "object": land.ref}, changed=(land.object_id,)),
            event(8, "zone.move", {"from": "library", "to": "exile"}, changed=(hidden.object_id,)),
            event(9, "hand.reveal", {"player": "B", "source_event": {
                "schema_version": 999, "stack_ref": "S2", "kind": "spell", "controller": "A",
                "name": hidden.printed_name, "card": {"ref": hidden.ref, "name": hidden.printed_name,
                                                     "oracle_id": hidden.oracle_id},
            }}),
        ]
        state = GameState("activity-source", GameConfig(), {seat: PlayerState(seat, seat) for seat in "AB"},
                          {card.object_id: card for card in (visible, hidden, land)}, {}, {}, list("AB"), None, None,
                          stack=stack, events=events, event_sequence=len(events))
        projector = StateProjector(None, state)
        before = authoritative_state_hash(state)
        journal = [event.to_dict() for event in state.events]
        history = {row["id"]: row for row in projector.event_page("spectator", newest=True)["events"]}
        expected = {1: {"v": 1, "kind": "spell", "label": visible.printed_name},
                    2: {"v": 1, "kind": "spell"}, 3: {"v": 1, "kind": "ability"},
                    4: {"v": 1, "kind": "ability"}, 7: {"v": 1, "kind": "permanent", "label": land.printed_name}}
        self.assertEqual(expected, {key: row["source"] for key, row in history.items() if "source" in row})
        self.assertEqual(authoritative_state_hash(state), before)
        self.assertEqual(journal, [event.to_dict() for event in state.events])
        self.assertNotIn(5, history)
        self.assertNotIn(hidden.printed_name, json.dumps(history))
        self.assertNotIn(hidden.oracle_id, json.dumps(history))
        self.assertEqual("Cast Visible spell.", history[1]["summary"])
        self.assertEqual("Cast a spell.", history[2]["summary"])
        self.assertEqual("Activated an ability.", history[3]["summary"])
        self.assertEqual("Resolved a spell or ability.", history[4]["summary"])
        for principal in ("pilot:A", "pilot:B", "spectator", "analyst"):
            with self.subTest(principal=principal):
                live = {row["id"]: row for row in projector._events(principal, 0)}
                self.assertEqual(expected, {key: row["source"] for key, row in live.items() if "source" in row})
                self.assertEqual(principal in {"pilot:A", "analyst"}, 5 in live)

    def test_activity_reports_committed_outcomes_and_public_causes_in_both_feeds(self):
        creature = CardInstance("creature", "A1", "public-oracle", "Carrion Feeder", "A", "A", "battlefield")

        def event(index, code, summary, *, actor="A", revision=11, private=False, **details):
            return Event(index, revision, 2, "A", "precombat_main", "main", actor, code, summary, details,
                         visibility=["A", "analyst"] if private else ["A", "B", "spectator"], importance=2)

        events = [
            event(1, "stack.cast", "A cast S1 Lightning Helix.", stack="S1"),
            event(2, "effect.life", "Life changed for the selected players.", cause="Lightning Helix", life_players=[
                {"player": "A", "requested_gain": 3, "resolved_gain": 6, "resolved_loss": 0},
                {"player": "B", "requested_loss": 2, "resolved_gain": 0, "resolved_loss": 2},
            ]),
            event(3, "stack.resolve", "Resolved S1 Lightning Helix.", stack="S1"),
            event(4, "stack.activate", "A activated S2: Carrion Feeder.", stack="S2", source=creature.ref),
            event(5, "counter.add", "Put counters on A1.", object=creature.ref, counter="+1/+1", placed=2,
                  requested=1, source="S2"),
            event(6, "stack.resolve", "Resolved S2 Carrion Feeder.", stack="S2"),
            event(7, "stack.cast", "A cast S3 a face-down spell.", stack="S3"),
            event(8, "card.draw", "A drew 1 card(s).", count=1, reason="Concealed Name"),
            event(9, "card.draw.private", "A drew Concealed Name.", private=True),
            event(10, "stack.resolve", "Resolved S3 a face-down spell.", stack="S3"),
            event(11, "effect.life", "Life changed.", revision=12, cause="Lightning Helix", life_players=[
                {"player": "A", "requested_gain": 3, "resolved_gain": 0, "resolved_loss": 0},
            ]),
        ]
        state = GameState("outcome-activity", GameConfig(), {seat: PlayerState(seat, seat) for seat in "AB"},
                          {creature.object_id: creature}, {}, {}, list("AB"), None, None,
                          events=events, event_sequence=len(events))
        projector = StateProjector(None, state)
        history = {row["id"]: row for row in projector.event_page("spectator")["events"]}
        live = {row["id"]: row for row in projector._events("pilot:B", 0)}
        self.assertEqual("Seat A gained 6 life. Seat B lost 2 life.", history[2]["summary"])
        self.assertEqual("Put 2 +1/+1 counters on Carrion Feeder.", history[5]["summary"])
        self.assertEqual("No life changed.", history[11]["summary"])
        self.assertEqual({"v": 1, "kind": "spell", "label": "Lightning Helix"}, history[2]["source"])
        self.assertEqual({"v": 1, "kind": "ability", "label": "Carrion Feeder"}, history[5]["source"])
        self.assertNotIn("source", history[8])
        self.assertNotIn("source", history[11])
        for index in (1, 2, 3, 4, 5, 6, 7, 8, 10, 11):
            self.assertEqual(history[index]["summary"], live[index]["s"])
            self.assertEqual(history[index].get("source"), live[index].get("source"))
        self.assertNotIn("Concealed Name", json.dumps(history))
        self.assertNotIn("Concealed Name", json.dumps(live))
        self.assertNotIn(9, history)
        self.assertNotIn(9, live)

    def test_state_based_activity_names_tokens_from_public_creation_evidence(self):
        def event(index, code, details, *, public=True, changed=(), summary="Generic event.", actor=None):
            return Event(index, 5, 2, "A", "combat", "combat_damage", actor, code, summary,
                         details, changed_objects=list(changed), importance=2,
                         visibility=["A", "B", "spectator"] if public else ["A", "analyst"])

        wizard = CardInstance("wizard", "T5", "custom-token", "Wizard Token", "A", "A", "outside", is_token=True)
        hidden = CardInstance("hidden", "T6", "custom-token", "Hidden Token", "A", "A", "outside",
                              is_token=True, known_to=["A", "B"])
        events = [
            event(1, "token.create", {"base_name": wizard.printed_name, "objects": ["T5"],
                                    "base_quantity": 1, "replacement_count": 0}, changed=["wizard"]),
            event(2, "token.create", {"base_name": hidden.printed_name, "objects": ["T6"],
                                    "base_quantity": 1, "replacement_count": 0}, public=False, changed=["hidden"]),
            event(3, "permanent.characteristics", {"objects": ["T5"]}, changed=["wizard"],
                  summary="Fixed characteristics changed until your next turn.", actor="A"),
            event(4, "state.creatures_died", {"objects": ["T5"], "put_in_graveyard": ["T5"]}, changed=["wizard"]),
            event(5, "state.objects_ceased", {"objects": [{"object": "T5", "kind": "token", "zone": "graveyard"}]}, changed=["wizard"]),
            event(6, "state.creatures_died", {"objects": ["T6"], "put_in_graveyard": ["T6"]}, changed=["hidden"]),
            event(7, "state.objects_ceased", {"objects": [{"object": "T6", "kind": "token", "zone": "exile"}]}, changed=["hidden"]),
            event(8, "token.create", {"base_name": "Treasure Token", "objects": ["T7", "T8", "T9"], "base_quantity": 1,
                                    "replacement_count": 2, "replacement_components": [{"operation": "replace"}]},
                  summary="Created 3 tokens."),
        ]
        state = GameState("ceased-log", GameConfig(), {seat: PlayerState(seat, seat) for seat in "AB"},
                          {"wizard": wizard, "hidden": hidden}, {}, {}, list("AB"), None, None,
                          events=events, event_sequence=8)
        projector = StateProjector(None, state)
        history = {row["id"]: row["summary"] for row in projector.event_page("spectator")["events"]}
        self.assertEqual("Created 1 Wizard token.", history[1])
        self.assertEqual("Wizard Token changed characteristics until Seat A's next turn.", history[3])
        self.assertEqual("Wizard Token went to the graveyard as a state-based action.", history[4])
        self.assertEqual("Wizard Token ceased to exist.", history[5])
        self.assertEqual("State-based actions applied to an object.", history[6])
        self.assertEqual("A token ceased to exist.", history[7])
        self.assertEqual("Created 3 tokens.", history[8])
        self.assertNotIn("Hidden Token", json.dumps(history))

    def test_elimination_activity_explains_public_loss_facts(self):
        reasons = [
            (SimpleNamespace(life=0, poison=0, attempted_empty_draw=False, commander_damage_received={}), "reaching 0 life"),
            (SimpleNamespace(life=9, poison=10, attempted_empty_draw=False, commander_damage_received={}), "10 poison counters"),
            (SimpleNamespace(life=9, poison=0, attempted_empty_draw=True, commander_damage_received={}), "empty library"),
        ]
        for player, expected in reasons:
            with self.subTest(expected=expected):
                player.in_game = False
                loss = Event(1, 5, 2, "A", "combat", "combat_damage", "B",
                             "player.eliminated", "B left the game: state-based loss.",
                             {"reason": "state-based loss"}, importance=3)
                state = SimpleNamespace(
                    players={"A": None, "B": player}, cards={}, stack=[], events=[loss], event_sequence=1,
                    config=SimpleNamespace(poison_to_lose=10, commander_damage_to_lose=21),
                )
                (public,) = StateProjector(None, state).event_page("spectator")["events"]
                self.assertIn(expected, public["summary"])

    def test_reveal_and_hidden_discard_log_keep_the_original_viewer_boundary(self):
        visible = CardInstance("shown", "B01", "11111111-public", "Known card", "B", "B", "library")
        hidden = CardInstance("hidden", "B02", "22222222-private", "Hidden card", "B", "B", "library")

        def event(number, code, details, *, actor=None, visibility=None, changed=None):
            return Event(number, 5, 2, "A", "beginning", "upkeep", actor, code, code,
                         details=details, visibility=visibility or [], changed_objects=changed or [])

        events = [
            event(1, "hand.look", {"player": "B", "count": 2, "objects": ["B01", "B02"]},
                  actor="A", visibility=["A", "analyst"], changed=["shown", "hidden"]),
            event(2, "hand.reveal", {"player": "B", "count": 1, "objects": ["B01"]},
                  actor="A", changed=["shown"]),
            event(3, "zone.move", {"from": "hand", "to": "library", "discard": {"player": "B"}}),
            event(4, "zone.move.private", {"from": "hand", "to": "library", "discard": {
                "player": "B", "public_move": 3,
                "card": {"ref": "B02", "name": "Hidden card", "oracle_id": "22222222-private"},
            }}, visibility=["B", "analyst"]),
        ]
        state = GameState(
            "story", GameConfig(), {seat: PlayerState(seat, seat) for seat in "ABCD"},
            {entry.object_id: entry for entry in (visible, hidden)}, {}, {}, list("ABCD"), None, None,
            events=events, event_sequence=4,
        )
        projector = StateProjector(None, state)
        for principal in ("pilot:C", "pilot:D", "spectator"):
            with self.subTest(principal=principal):
                public = projector._events(principal, 0)
                self.assertEqual([2, 3], [row["id"] for row in public])
                self.assertEqual("Seat B revealed their hand (Known card).", public[0]["s"])
                self.assertEqual("Seat B discarded a card into their library.", public[1]["s"])
                self.assertEqual(["Known card"], [card["n"] for card in public[0]["cards"]])
                self.assertNotIn("Hidden card", json.dumps(public))
                self.assertNotIn("B01", json.dumps(public))
                self.assertNotIn("B02", json.dumps(public))
        viewer = projector._events("pilot:A", 0)
        self.assertEqual("Seat A looked privately at Seat B’s hand.", viewer[0]["s"])
        self.assertNotIn("pub", viewer[0])
        self.assertNotIn("Hidden card", json.dumps(viewer))
        owner = projector._events("pilot:B", 0)
        self.assertEqual([2, 4], [row["id"] for row in owner])
        self.assertEqual("Seat B discarded Hidden card into their library.", owner[1]["s"])
        self.assertEqual(3, owner[1]["replaces"])
        self.assertNotIn("pub", owner[1])
        public_page = projector.event_page("spectator", newest=True)
        self.assertEqual([3, 2], [row["id"] for row in public_page["events"]])
        self.assertNotIn("Hidden card", json.dumps(public_page))


class PermissionProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls._prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        teardown_prepared_rules_cls(cls)

    def test_stack_trace_exports_only_public_paid_facts_for_the_matching_item(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=61720, prepared_rules_by_players=self._prepared_rules_by_players)
        hand = session.state.players["A"].zones["hand"]
        public_card_id, hidden_card_id, private_event_card_id = hand[:3]
        # This projection fixture supplies already-placed spell objects and their receipts.
        for card_id in (public_card_id, hidden_card_id, private_event_card_id):
            hand.remove(card_id)
            session.state.cards[card_id].zone = "stack"
        hidden_card = session.state.cards[hidden_card_id]
        hidden_card.face_down = True
        session.state.stack.extend([
            StackItem("trace-paid", "S-trace-paid", "spell", "A", "Paid spell", card_object_id=public_card_id),
            StackItem("trace-copy", "S-trace-copy", "spell_copy", "A", "Copied spell",
                      context={"copied_from_stack": "S-trace-paid"}),
            StackItem("trace-hidden", "S-trace-hidden", "spell", "A", "Hidden spell", card_object_id=hidden_card_id),
            StackItem("trace-private-event", "S-trace-private-event", "spell", "A", "Private receipt",
                      card_object_id=private_event_card_id),
            StackItem("trace-unknown", "S-trace-unknown", "activated_ability", "A", "Unrecorded ability"),
        ])
        for index, ref in enumerate(("S-trace-paid", "S-trace-hidden", "S-trace-private-event"), start=1):
            session.state.events.append(Event(
                session.state.event_sequence + index, 5, 2, "A", "precombat_main", "main", "A",
                "stack.cast", "Fixture committed cast", {
                    "stack": ref, "from": "hand", "payment": {"R": 2, "U": 0},
                    "requirements": {"PRIVATE-UNANNOUNCED": 9},
                    "additional_cost_objects": ["PRIVATE-PAID-CARD"],
                    "tap_cost_objects": ["PRIVATE-FACEDOWN-TAP"],
                    "mana_sources": [{"source": "PRIVATE-POOL-SOURCE", "bundle": {"R": 2}}],
                },
                visibility=["A"] if ref == "S-trace-private-event" else [], importance=2,
            ))

        for principal in ("pilot:A", "pilot:B", "spectator"):
            rows = session.packet(principal, full=True)["state"]["stack"]
            traces = {row["id"]: row.get("trace") for row in rows}
            self.assertEqual({
                "origin": "hand", "paid": {"mana": {"R": 2}, "objects": 1, "taps": 1},
            }, traces["S-trace-paid"])
            self.assertTrue(traces["S-trace-copy"]["copied"])
            self.assertEqual("S-trace-paid", traces["S-trace-copy"]["source"]["ref"])
            self.assertNotIn("paid", traces["S-trace-copy"])
            for ref in ("S-trace-hidden", "S-trace-private-event", "S-trace-unknown"):
                self.assertIsNone(traces[ref])
            self.assertNotIn("PRIVATE-", json.dumps(traces))

    def test_wrong_principal_cannot_use_capability(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=21, prepared_rules_by_players=self._prepared_rules_by_players)
        cap = session.engine.permissions.capability_for("pilot:A")
        result = session.engine.try_submit(token=cap.token, principal="pilot:B", action="keep", payload={})
        self.assertFalse(result.ok)
        self.assertIn("not issued", result.summary)
        self.assertFalse(cap.consumed)

    def test_pilot_cannot_submit_arbiter_or_state_mutation_action(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=22, prepared_rules_by_players=self._prepared_rules_by_players)
        result = session.act("pilot:A", {"a": "resolve", "effects": [{"op": "draw"}]})
        self.assertFalse(result.ok)
        self.assertIn("outside capability scope", result.summary)

    def test_private_hands_are_seat_projected(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=23, prepared_rules_by_players=self._prepared_rules_by_players)
        packet = session.packet("pilot:A", full=True)
        self.assertIn("hand", packet["state"]["players"]["A"])
        self.assertNotIn("hand", packet["state"]["players"]["B"])
        self.assertEqual(7, packet["state"]["players"]["B"]["hand_n"])
        self.assertNotIn("known_top", packet["state"]["players"]["A"])
        b_names = {session.state.cards[oid].printed_name for oid in session.state.players["B"].zones["hand"]}
        a_names = {session.state.cards[oid].printed_name for oid in session.state.players["A"].zones["hand"]}
        unique = b_names - a_names
        if unique:
            serialized = json.dumps(packet)
            self.assertTrue(all(name not in serialized for name in unique))

    def test_game_created_projection_keeps_shuffle_seed_in_its_record(self):
        seed = 20261129
        session = make_session(self.db, self.mishra, self.zimone, players=2, seed=seed, prepared_rules_by_players=self._prepared_rules_by_players)
        public_details = {
            "decks": {"A": self.mishra.name, "B": self.zimone.name},
            "turn_order": ["A", "B"],
        }
        for principal in ("pilot:A", "pilot:B", "spectator", "arbiter", "analyst", "admin"):
            with self.subTest(principal=principal):
                packet = session.packet(principal, full=True)
                created, = (event for event in packet["events"] if event["c"] == "game.created")
                self.assertTrue(created["pub"])
                self.assertEqual(public_details, created["d"])

        authoritative_details = {**public_details, "seed": seed}
        created, = (event for event in session.state.events if event.code == "game.created")
        self.assertEqual(authoritative_details, created.details)
        self.assertTrue(session.act("pilot:A", {"a": "keep"}).ok)
        expected_hash = authoritative_state_hash(session.state)

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            session.save(directory, include_review=False)
            manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(seed, manifest["seed"])
            restored = CommanderSession.load(self.db, directory, verify_rules=True)
            self.assertEqual(seed, restored.state.config.seed)
            saved_event, = (event for event in restored.state.events if event.code == "game.created")
            self.assertEqual(authoritative_details, saved_event.details)
            restored_packet = restored.packet("spectator", full=True, cursor_key="reopened")
            projected_event, = (event for event in restored_packet["events"] if event["c"] == "game.created")
            self.assertEqual(public_details, projected_event["d"])
            replay = replay_record(directory, self.db, verify=True)
            self.assertTrue(replay["ok"])
            self.assertEqual(1, replay["commands"])
            self.assertEqual(expected_hash, replay["final_state_hash"])
            self.assertEqual(expected_hash, authoritative_state_hash(restored.state))

    def test_commander_damage_is_public_and_names_its_source(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=231, prepared_rules_by_players=self._prepared_rules_by_players)
        commander = next(
            card
            for card in session.state.cards.values()
            if card.owner == "A" and card.is_commander
        )
        session.state.players["B"].commander_damage_received[
            commander.commander_designation_id
        ] = 18

        for principal in ("pilot:A", "pilot:B", "spectator"):
            packet = session.packet(principal, full=True)
            damage = packet["state"]["players"]["B"]["cmd_dmg"]
            self.assertEqual(
                [
                    {
                        "cid": commander.commander_designation_id,
                        "n": commander.printed_name,
                        "owner": "A",
                        "amount": 18,
                    }
                ],
                damage,
            )

    def test_damage_inspection_reconciles_public_marks_and_never_reveals_hidden_sources(self):
        from types import SimpleNamespace
        from quorune.projection import StateProjector

        target = SimpleNamespace(object_id="target", logical_object_id="target:3", marked_damage=2)
        source = SimpleNamespace(object_id="origin", ref="B10", zone="graveyard")
        hit = dict(target_kind="permanent", target_object_id="target", target_logical_object_id="target:3",
                   amount=2, source_controller="B", source="B10", source_object_id="origin",
                   source_zone="battlefield", combat=True)
        event = SimpleNamespace(turn_sequence=4, code="combat.damage", details={"damage_events": [hit]})
        state = SimpleNamespace(turn_sequence=4, players={"A": {}, "B": {}}, events=[event], cards={"origin":source})
        owner = SimpleNamespace(state=state, _event_visible=lambda *_: True,
                                _inspection_source=lambda _: {"source": "Goblin Piker", "source_ref": "B10"})
        read = lambda: StateProjector._marked_damage_sources(owner, target)
        self.assertEqual(read(), [dict(operation="damage", seat="B", amount=2, combat=True,
                                      source="Goblin Piker", source_ref="B10")])
        source.zone = "hand"
        self.assertNotIn("source", read()[0])
        owner._event_visible = lambda *_: False
        self.assertEqual(read(), [])
        owner._event_visible = lambda *_: True
        target.marked_damage = 0
        self.assertEqual(read(), [])
        target.marked_damage = 2
        target.logical_object_id = "target:4"
        self.assertEqual(read(), [])

    def test_live_activation_inspection_is_private_and_tracks_ability_loss(self):
        from quorune.continuous_effect_model import ContinuousOperation, Layer
        from quorune.continuous_effect_state import (
            create_resolution_continuous_effect, expire_end_of_turn_continuous_effects, resolution_effect_source,
        )

        session = make_session(self.db, self.mishra, self.zimone, seed=232, prepared_rules_by_players=self._prepared_rules_by_players)
        commander = next(card for card in session.state.cards.values() if card.owner == "B" and card.is_commander)
        session.engine._remove_from_zone(commander)
        session.engine._reset_zone_change(commander, "battlefield")
        commander.zone = "battlefield"
        session.state.players["B"].zones["battlefield"].append(commander.object_id)

        def project(principal):
            client = ProjectedClientView(principal)
            return client.ingest(session.packet(principal, full=True))["players"]["B"]["bf"][0]

        initial = authoritative_state_hash(session.state)
        own = project("pilot:B")
        self.assertEqual(commander.zone_change_counter, own["incarnation"])
        row, = own["activation_rows"]
        self.assertIn("Sacrifice", row["cost"])
        self.assertIn("Draw", row["effect"])
        self.assertEqual(session.engine._activated_abilities(commander)[0].ability_id, row["ref"])
        for principal in ("pilot:A", "spectator"):
            public = project(principal)
            self.assertNotIn("activation_rows", public)
            self.assertNotIn("incarnation", public)
        self.assertEqual(initial, authoritative_state_hash(session.state))
        create_resolution_continuous_effect(
            session.engine, source=resolution_effect_source(session.engine, {}, fallback_card=commander),
            targets=(commander,), layer=Layer.ABILITY, sublayer="6",
            operations=(ContinuousOperation("remove_all_abilities", None),),
        )
        self.assertNotIn("activation_rows", project("pilot:B"))
        expire_end_of_turn_continuous_effects(session.state)
        self.assertEqual([row], project("pilot:B")["activation_rows"])

    def test_public_battlefield_stats_include_counters_and_report_damage_separately(self):
        from quorune.continuous_effect_model import ContinuousOperation, Layer
        from quorune.continuous_effect_state import (
            create_resolution_continuous_effect, expire_end_of_turn_continuous_effects, resolution_effect_source,
        )

        session = make_session(self.db, self.mishra, self.zimone, seed=232, prepared_rules_by_players=self._prepared_rules_by_players)
        commander = next(
            card for card in session.state.cards.values()
            if card.owner == "A" and card.is_commander
        )
        session.engine._remove_from_zone(commander)
        session.engine._reset_zone_change(commander, "battlefield")
        commander.zone = "battlefield"
        session.state.players["A"].zones["battlefield"].append(commander.object_id)
        commander.counters["+1/+1"] = 1
        commander.marked_damage = 2
        source = resolution_effect_source(session.engine, {}, fallback_card=commander)
        unshown = session.state.cards[session.state.players["B"].zones["hand"][0]]
        private_source = resolution_effect_source(session.engine, {}, fallback_card=unshown)
        create_resolution_continuous_effect(
            session.engine, source=source, targets=(commander,), layer=Layer.POWER_TOUGHNESS,
            sublayer="7c", operations=(ContinuousOperation("modify_power_toughness", (2, 3)),),
        )
        create_resolution_continuous_effect(
            session.engine, source=private_source, targets=(commander,), layer=Layer.POWER_TOUGHNESS,
            sublayer="7c", operations=(ContinuousOperation("modify_power_toughness", (0, 1)),),
        )
        printed = self.db.by_oracle_id(commander.oracle_id).oracle_text
        original_word = "artifact"
        self.assertIn(original_word, printed)
        replacement = "enchantment" + "\nThis sentence must remain readable in the card viewer." * 12
        create_resolution_continuous_effect(
            session.engine, source=source, targets=(commander,), layer=Layer.TEXT,
            sublayer="3", operations=(ContinuousOperation("replace_text", {"from": original_word, "to": replacement}),),
        )
        long_rules = printed.replace(original_word, replacement)
        self.assertGreater(len(long_rules), 520)
        client = ProjectedClientView("spectator")
        before_inspection = authoritative_state_hash(session.state)
        full = session.packet("spectator", full=True, cursor_key="display-proof")
        changed, = client.ingest(full)["players"]["A"]["bf"]
        self.assertEqual(("override", long_rules), (changed["display_v1"]["text_mode"], changed["display_v1"]["text"]))
        self.assertEqual("replace_text", changed["display_v1"]["changes"][0]["operation"])
        self.assertEqual(commander.ref, changed["display_v1"]["changes"][0]["source_ref"])
        self.assertLessEqual(len(changed["o"]), 520)
        self.assertEqual(before_inspection, authoritative_state_hash(session.state))
        create_resolution_continuous_effect(
            session.engine, source=source, targets=(commander,), layer=Layer.ABILITY,
            sublayer="6", operations=(ContinuousOperation("remove_all_abilities"),),
        )

        for principal in ("pilot:A", "pilot:B", "spectator"):
            with self.subTest(principal=principal):
                packet = session.packet(principal, full=True)
                projected, = packet["state"]["players"]["A"]["bf"]
                self.assertEqual(commander.ref, projected["id"])
                self.assertEqual((8, 9), (projected["p"], projected["q"]))
                self.assertEqual(2, projected["dmg"])
                display = projected["display_v1"]
                self.assertEqual(("override", "", []), (display["text_mode"], display["text"], display["keywords"]))
                self.assertEqual(["5", "4"], display["stats"]["base"])
                self.assertEqual([{"operation": "remove_all_abilities", "source": commander.printed_name,
                                   "source_ref": commander.ref, "duration": "until_end_of_turn",
                                   "origin": "resolution"}], display["changes"])
                self.assertIn({
                    "operation": "modify_power_toughness", "p": 2, "q": 3,
                    "duration": "until_end_of_turn", "source": commander.printed_name, "source_ref": commander.ref,
                }, display["stats"]["reasons"])
                self.assertIn({
                    "operation": "modify_power_toughness", "p": 0, "q": 1, "duration": "until_end_of_turn",
                }, display["stats"]["reasons"])
                self.assertIn({"operation": "counters", "p": 1, "q": 1}, display["stats"]["reasons"])

        removed = session.packet("spectator", cursor_key="display-proof")
        blank, = client.ingest(removed)["players"]["A"]["bf"]
        self.assertEqual(("delta", full["view"]), (removed["mode"], removed["base"]))
        self.assertEqual(([], ""), (blank["display_v1"]["keywords"], blank["display_v1"]["text"]))
        self.assertEqual(4, expire_end_of_turn_continuous_effects(session.state))
        expired = session.packet("spectator", cursor_key="display-proof")
        restored, = client.ingest(expired)["players"]["A"]["bf"]
        self.assertEqual(expired["view"], client.current_hash)
        self.assertEqual((6, 5), (restored["p"], restored["q"]))
        self.assertNotIn("text_mode", restored["display_v1"])
        self.assertNotIn("keywords", restored["display_v1"])
        self.assertEqual([{"operation": "counters", "p": 1, "q": 1}], restored["display_v1"]["stats"]["reasons"])

    def test_public_spell_on_stack_includes_visible_card_definition(self):
        from quorune.model import StackItem

        session = make_session(self.db, self.mishra, self.zimone, seed=230, prepared_rules_by_players=self._prepared_rules_by_players)
        object_id = session.state.players["A"].zones["hand"][0]
        card = session.state.cards[object_id]
        session.engine._remove_from_zone(card)
        session.engine._reset_zone_change(card, "stack")
        card.zone = "stack"
        session.state.stack.append(
            StackItem(
                uuid.uuid4().hex,
                "S-visible-card",
                "spell",
                "A",
                card.printed_name,
                card_object_id=object_id,
                visibility=list("ABCD"),
            )
        )

        packet = session.packet("pilot:B", full=True)
        projected = packet["state"]["stack"][0]
        self.assertEqual(card.printed_name, projected["n"])
        self.assertEqual(card.oracle_id[:8], projected["cid"])
        self.assertIn(projected["cid"], {row["cid"] for row in packet["defs"]})

    def test_live_capability_is_repeated_in_delta_packets(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=24, prepared_rules_by_players=self._prepared_rules_by_players)
        first = session.packet("pilot:A", full=True)
        second = session.packet("pilot:A")
        self.assertEqual(first["decision"]["cap"], second["decision"]["cap"])
        self.assertEqual("delta", second["mode"])

    def test_delta_packet_is_smaller_than_bootstrap(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=25, prepared_rules_by_players=self._prepared_rules_by_players)
        full = session.packet("pilot:A", full=True)
        delta = session.packet("pilot:A")
        full_size = session.projector.measure(full)["compact_chars"]
        delta_size = session.projector.measure(delta)["compact_chars"]
        self.assertLess(delta_size, full_size * 0.55)

    def test_rules_lookup_accepts_object_refs(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=26, prepared_rules_by_players=self._prepared_rules_by_players)
        ref = session.state.cards[session.state.players["A"].zones["hand"][0]].ref
        digest = session.rules([ref], max_rulings_per_card=1)
        self.assertIn("### ", digest)
        self.assertIn(session.state.cards[session.state.players["A"].zones["hand"][0]].printed_name, digest)

    def test_service_checks_game_and_capability(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=27, prepared_rules_by_players=self._prepared_rules_by_players)
        service = GameService(session)
        cap = session.engine.permissions.capability_for("pilot:A")
        decision = session.state.pending_decision
        bad = scenario.rejected_action_without_message(self, service.command,
            CommandEnvelope(
                PROTOCOL_VERSION,
                "wrong",
                "wrong-game-1",
                decision.decision_id,
                "keep",
                cap.token,
                session.state.revision,
                {},
            ),
            principal="pilot:A",
        )
        good = scenario.accepted_action_without_message(self, service.command,
            CommandEnvelope(
                PROTOCOL_VERSION,
                session.state.game_id,
                "valid-1",
                decision.decision_id,
                "keep",
                cap.token,
                session.state.revision,
                {},
            ),
            principal="pilot:A",
        )

    def test_save_and_load_preserves_cursor_and_state(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=28, prepared_rules_by_players=self._prepared_rules_by_players)
        session.packet("pilot:A", full=True)
        with tempfile.TemporaryDirectory() as tmp:
            session.save(tmp)
            loaded = CommanderSession.load(self.db, tmp)
            self.assertEqual(session.state.game_id, loaded.state.game_id)
            self.assertEqual(1, loaded.cursors["pilot:A"].packet_no)
            self.assertEqual(session.cursors["pilot:A"].view_hash, loaded.cursors["pilot:A"].view_hash)
            self.assertEqual(session.state.event_sequence, loaded.state.event_sequence)

    def test_client_reducer_reconstructs_delta_and_rejects_wrong_base(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=281, prepared_rules_by_players=self._prepared_rules_by_players)
        client = ProjectedClientView("pilot:A")
        full = session.packet("pilot:A", full=True)
        first_state = client.ingest(full)
        self.assertEqual(7, first_state["players"]["A"]["hand_n"])

        # A simultaneous keep changes decision metadata and event history but
        # leaves the projected rules state hash-valid.
        self.assertTrue(session.act("pilot:A", {"a": "keep"}).ok)
        delta = session.packet("pilot:A")
        reconstructed = client.ingest(delta)
        self.assertEqual(delta["view"], client.current_hash)
        self.assertEqual(session.projector._snapshot("pilot:A"), reconstructed)

        bad = dict(delta)
        bad["pkt"] = delta["pkt"] + 1
        bad["base"] = "not-the-current-hash"
        with self.assertRaises(ProtocolError):
            client.ingest(bad)

    def test_client_full_resync_starts_a_new_packet_stream(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=282, prepared_rules_by_players=self._prepared_rules_by_players)
        client = ProjectedClientView("pilot:A")
        first_cursor = "network:pilot:A:first"
        reconnect_cursor = "network:pilot:A:reconnect"

        first = session.packet(
            "pilot:A", full=True, cursor_key=first_cursor
        )
        client.ingest(first)
        self.assertTrue(session.act("pilot:A", {"a": "keep"}).ok)
        delta = session.packet("pilot:A", cursor_key=first_cursor)
        client.ingest(delta)
        self.assertEqual(2, client.packet_no)

        reconnect = session.packet(
            "pilot:A", full=True, cursor_key=reconnect_cursor
        )
        self.assertEqual(1, reconnect["pkt"])
        expected_events = list(reconnect.get("events") or [])[-64:]
        state = client.ingest(reconnect)

        self.assertEqual(1, client.packet_no)
        self.assertEqual(reconnect["view"], client.current_hash)
        self.assertEqual(reconnect["state"], state)
        self.assertEqual(expected_events, client.recent_events)

        with self.assertRaisesRegex(ProtocolError, "stale or duplicated"):
            client.ingest(reconnect | {"mode": "delta", "patch": []})


if __name__ == "__main__":
    unittest.main()

# Additional least-privilege and semantic-cache tests are defined separately so
# unittest discovery still sees them when this module is imported.
class ArbiterBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls._prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        teardown_prepared_rules_cls(cls)

    def test_arbiter_projection_does_not_receive_private_hands(self):
        from quorune.model import StackItem
        import uuid
        session = make_session(self.db, self.mishra, self.zimone, seed=290, prepared_rules_by_players=self._prepared_rules_by_players)
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.priority_player = None
        engine.state.stack.append(StackItem(uuid.uuid4().hex, "S-unknown", "triggered_ability", "A", "Unknown test ability", semantic_key="unknown:test", visibility=list("ABCD")))
        engine._prepare_stack_resolution()
        packet = session.packet("arbiter", full=True)
        self.assertEqual("arbiter.resolve", packet["decision"]["kind"])
        for seat in "ABCD":
            self.assertNotIn("hand", packet["state"]["players"][seat])
            self.assertEqual(7, packet["state"]["players"][seat]["hand_n"])

    def test_arbiter_does_not_learn_face_down_public_object_identity(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=292, prepared_rules_by_players=self._prepared_rules_by_players)
        engine = session.engine
        object_id = session.state.players["A"].zones["hand"][0]
        engine.move_card(object_id, "battlefield", log=False)
        session.state.cards[object_id].face_down = True
        packet = session.packet("arbiter", full=True)
        projected = packet["state"]["players"]["A"]["bf"]
        face_down = next(obj for obj in projected if obj["id"] == session.state.cards[object_id].ref)
        self.assertEqual("?", face_down["n"])
        self.assertNotIn("cid", face_down)

    def test_cached_semantics_resolve_runtime_target_placeholders(self):
        from quorune.model import StackItem
        from quorune.semantics import SemanticProgram
        import uuid
        session = make_session(self.db, self.mishra, self.zimone, seed=291, prepared_rules_by_players=self._prepared_rules_by_players)
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.priority_player = None
        engine.semantics.put(SemanticProgram(key="test:bolt", label="Test bolt", effects=[{"op": "damage", "target": "$target.0", "amount": 3}]))
        engine.state.stack.append(StackItem(uuid.uuid4().hex, "S-bolt", "triggered_ability", "A", "Test bolt", semantic_key="test:bolt", targets=["B"], visibility=list("ABCD")))
        engine._prepare_stack_resolution()
        self.assertEqual(37, engine.state.players["B"].life)
        self.assertFalse(engine.state.stack)
        self.assertEqual("A", engine.state.priority_player)
