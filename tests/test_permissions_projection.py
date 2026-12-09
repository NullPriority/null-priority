from __future__ import annotations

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

    def test_packet_detaches_a_cached_view_and_keeps_principal_and_capability_boundaries(self):
        from copy import deepcopy
        from quorune.protocol import apply_json_patch

        card = SimpleNamespace(oracle_id="aaaaaaaa-private")
        state = SimpleNamespace(revision=1, event_sequence=0, cards={"object": card})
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

    def test_visible_definition_scan_resolves_each_prefix_once_in_registry_order(self):
        class CardRegistry(dict):
            scans = 0

            def values(self):
                self.scans += 1
                return super().values()

        oracles = ("00000000-hidden", "aaaaaaaa-first", "aaaaaaaa-later", "bbbbbbbb-selected")
        cards = CardRegistry({oid: SimpleNamespace(oracle_id=oid) for oid in oracles})
        projector = StateProjector(None, SimpleNamespace(cards=cards))
        snapshot = {"rows": [{"cid": "aaaaaaaa"}] * 800}
        previews = [{"cid": "bbbbbbbb-selected"}, {"n": "?"}]
        self.assertEqual(
            {"aaaaaaaa-first", "bbbbbbbb-selected"},
            projector._visible_oracles(snapshot, previews),
        )
        self.assertEqual(1, cards.scans)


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
        state = SimpleNamespace(players={"A": None, "B": None}, cards={}, stack=[],
                                events=[scry, private, surveil, invalid], event_sequence=4,
                                pending_decision=None, capabilities={})
        projector = StateProjector(None, state)
        rows = projector.event_page("spectator")["events"]
        self.assertEqual([1, 3], [row["id"] for row in rows])
        self.assertEqual("Seat A scried. Kept 1 on top and put 1 on the bottom.", rows[0]["summary"])
        self.assertEqual("Seat B surveilled. Kept 2 on top and chose 1 for the graveyard.", rows[1]["summary"])
        latest = projector._events("spectator", 0)
        self.assertEqual([1, 3], [row["id"] for row in latest])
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

    def test_nontargeted_damage_activity_names_the_source_and_each_actual_recipient(self):
        commander = CardInstance("source", "D16", "7e5a7a1d-source", "Commodore Guff", "D", "D", "battlefield")
        events = [
            Event(1, 5, 2, "D", "precombat_main", "main", "D", "effect.damage", "Each opponent was dealt damage.",
                  {"damage_events": [
                      {"source": "D16", "target": "A", "amount": 3, "assigned_amount": 3},
                      {"source": "D16", "target": "B", "amount": 0, "assigned_amount": 3},
                      {"source": "D16", "target": "C", "amount": 3, "assigned_amount": 3},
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
        self.assertEqual("No damage was dealt.", prevented["summary"])
        self.assertEqual(hit["summary"], projector._events("pilot:A", 0)[0]["s"])

    def test_state_based_activity_names_tokens_from_public_creation_evidence(self):
        def event(index, code, details, *, public=True, changed=(), summary="Generic event.", actor=None):
            return Event(index, 5, 2, "A", "combat", "combat_damage", actor, code, summary,
                         details, changed_objects=list(changed), importance=2,
                         visibility=["A", "B", "spectator"] if public else ["A", "analyst"])

        wizard = CardInstance("wizard", "T5", "custom-token", "Wizard Token", "A", "A", "outside", is_token=True)
        hidden = CardInstance("hidden", "T6", "custom-token", "Hidden Token", "A", "A", "outside",
                              is_token=True, known_to=["A", "B"])
        events = [
            event(1, "token.create", {"base_name": wizard.printed_name, "objects": ["T5"]}, changed=["wizard"]),
            event(2, "token.create", {"base_name": hidden.printed_name, "objects": ["T6"]}, public=False, changed=["hidden"]),
            event(3, "permanent.characteristics", {"objects": ["T5"]}, changed=["wizard"],
                  summary="Fixed characteristics changed until your next turn.", actor="A"),
            event(4, "state.creatures_died", {"objects": ["T5"], "put_in_graveyard": ["T5"]}, changed=["wizard"]),
            event(5, "state.objects_ceased", {"objects": [{"object": "T5", "kind": "token", "zone": "graveyard"}]}, changed=["wizard"]),
            event(6, "state.creatures_died", {"objects": ["T6"], "put_in_graveyard": ["T6"]}, changed=["hidden"]),
            event(7, "state.objects_ceased", {"objects": [{"object": "T6", "kind": "token", "zone": "exile"}]}, changed=["hidden"]),
        ]
        state = GameState("ceased-log", GameConfig(), {seat: PlayerState(seat, seat) for seat in "AB"},
                          {"wizard": wizard, "hidden": hidden}, {}, {}, list("AB"), None, None,
                          events=events, event_sequence=7)
        projector = StateProjector(None, state)
        history = {row["id"]: row["summary"] for row in projector.event_page("spectator")["events"]}
        self.assertEqual("Wizard Token changed characteristics until Seat A's next turn.", history[3])
        self.assertEqual("Wizard Token went to the graveyard as a state-based action.", history[4])
        self.assertEqual("Wizard Token ceased to exist.", history[5])
        self.assertEqual("State-based actions applied to an object.", history[6])
        self.assertEqual("A token ceased to exist.", history[7])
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

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_stack_trace_exports_only_public_paid_facts_for_the_matching_item(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=61720)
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
        session = make_session(self.db, self.mishra, self.zimone, seed=21)
        cap = session.engine.permissions.capability_for("pilot:A")
        result = session.engine.try_submit(token=cap.token, principal="pilot:B", action="keep", payload={})
        self.assertFalse(result.ok)
        self.assertIn("not issued", result.summary)
        self.assertFalse(cap.consumed)

    def test_pilot_cannot_submit_arbiter_or_state_mutation_action(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=22)
        result = session.act("pilot:A", {"a": "resolve", "effects": [{"op": "draw"}]})
        self.assertFalse(result.ok)
        self.assertIn("outside capability scope", result.summary)

    def test_private_hands_are_seat_projected(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=23)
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
        session = make_session(self.db, self.mishra, self.zimone, players=2, seed=seed)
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
        session = make_session(self.db, self.mishra, self.zimone, seed=231)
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

    def test_public_battlefield_stats_include_counters_and_report_damage_separately(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=232)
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

        for principal in ("pilot:A", "pilot:B", "spectator"):
            with self.subTest(principal=principal):
                packet = session.packet(principal, full=True)
                projected, = packet["state"]["players"]["A"]["bf"]
                self.assertEqual(commander.ref, projected["id"])
                self.assertEqual((6, 5), (projected["p"], projected["q"]))
                self.assertEqual(2, projected["dmg"])

    def test_public_spell_on_stack_includes_visible_card_definition(self):
        from quorune.model import StackItem

        session = make_session(self.db, self.mishra, self.zimone, seed=230)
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
        session = make_session(self.db, self.mishra, self.zimone, seed=24)
        first = session.packet("pilot:A", full=True)
        second = session.packet("pilot:A")
        self.assertEqual(first["decision"]["cap"], second["decision"]["cap"])
        self.assertEqual("delta", second["mode"])

    def test_delta_packet_is_smaller_than_bootstrap(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=25)
        full = session.packet("pilot:A", full=True)
        delta = session.packet("pilot:A")
        full_size = session.projector.measure(full)["compact_chars"]
        delta_size = session.projector.measure(delta)["compact_chars"]
        self.assertLess(delta_size, full_size * 0.55)

    def test_rules_lookup_accepts_object_refs(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=26)
        ref = session.state.cards[session.state.players["A"].zones["hand"][0]].ref
        digest = session.rules([ref], max_rulings_per_card=1)
        self.assertIn("### ", digest)
        self.assertIn(session.state.cards[session.state.players["A"].zones["hand"][0]].printed_name, digest)

    def test_service_checks_game_and_capability(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=27)
        service = GameService(session)
        cap = session.engine.permissions.capability_for("pilot:A")
        decision = session.state.pending_decision
        bad = service.command(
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
        self.assertFalse(bad.ok)
        good = service.command(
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
        self.assertTrue(good.ok)

    def test_save_and_load_preserves_cursor_and_state(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=28)
        session.packet("pilot:A", full=True)
        with tempfile.TemporaryDirectory() as tmp:
            session.save(tmp)
            loaded = CommanderSession.load(self.db, tmp)
            self.assertEqual(session.state.game_id, loaded.state.game_id)
            self.assertEqual(1, loaded.cursors["pilot:A"].packet_no)
            self.assertEqual(session.cursors["pilot:A"].view_hash, loaded.cursors["pilot:A"].view_hash)
            self.assertEqual(session.state.event_sequence, loaded.state.event_sequence)

    def test_client_reducer_reconstructs_delta_and_rejects_wrong_base(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=281)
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
        session = make_session(self.db, self.mishra, self.zimone, seed=282)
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

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_arbiter_projection_does_not_receive_private_hands(self):
        from quorune.model import StackItem
        import uuid
        session = make_session(self.db, self.mishra, self.zimone, seed=290)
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
        session = make_session(self.db, self.mishra, self.zimone, seed=292)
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
        session = make_session(self.db, self.mishra, self.zimone, seed=291)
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
