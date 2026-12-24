import test_repair276_hidden as hidden
from quorune.model import Event
from quorune.permissions import CapabilityManager, PermissionDenied
from quorune.semantic_runtime.action_permissions import hold_library_tops
from quorune.zone_object_state import mark_library_card_exiled_face_down


class Control(hidden.ElectionTests):
    test_retained_election_integrity = None

    def test_repair288_control_Control_election(self):
        game, found = self.open_search(competing=True)
        principal, = game.pending_principals()
        self.chooses(game, principal.removeprefix("pilot:"), [found["A"].ref])
        game = self.replay(game, load=True)
        principal, = game.pending_principals()
        manager = CapabilityManager(game.state)
        grant = manager.capability_for(principal)
        decision = game.state.pending_decision
        offered = decision.payload_by_actor["A"]["options"][0]["id"]
        for payload in ({"choice": "pass"}, {"choice": []}, {}, {"choice": offered, "payer": "B"}):
            with self.assertRaises(PermissionDenied):
                manager.authorize(token=grant.token, principal=principal, action="choose", payload=payload)
            self.assertFalse(grant.consumed)
        self.assertTrue(game.act(principal, {"action_id": "choose", "choice": offered}).ok)
        self.assertNotEqual(decision.decision_id, game.state.pending_decision.decision_id)

    def test_repair288_control_Control_history(self):
        game, _ = self.open_search()
        game.state.players["A"].stats["turn_controlled_by"] = "B"
        event = Event(1, 1, 1, "A", "main", "", "A", "card.look", "Private", {}, ["A"])
        for visible in (game.projector._event_visible, game.projector._activity_event_visible):
            for origin in ("hand", "outside_game", "outside"):
                event.details = {"changes": [{"origin": origin}]}
                self.assertEqual(origin == "hand", visible(event, "pilot:B"))
                self.assertTrue(visible(event, "pilot:A"))
                self.assertFalse(visible(event, "spectator"))

    def test_knowledge(self):
        game, _ = self.open_search()
        state = game.state
        library = state.players["A"].zones["library"]
        view = game.projector
        top = state.cards[library[-1]]
        top.known_to = []
        top.revealed_to = []
        for principal in ("pilot:A", "pilot:B"):
            self.assertFalse(view._card_visible(top, principal))
        top.known_to = ["A"]
        self.assertTrue(view._card_visible(top, "pilot:B"))
        with hold_library_tops(state):
            library.pop()
            try:
                self.assertFalse(view._card_visible(top, "pilot:B"))
            finally:
                library.append(top.object_id)
        self.assertTrue(view._card_visible(top, "pilot:B"))

    def test_repair288_control_Control_exile(self):
        game, _ = self.open_search()
        state = game.state
        zones = state.players["A"].zones
        card = state.cards[zones["library"].pop()]
        zones["exile"].append(card.object_id)
        card.zone = "exile"
        mark_library_card_exiled_face_down(card, viewer="A")
        view = game.projector
        for principal in ("pilot:A", "pilot:B"):
            self.assertIn("cid", view._zone([card.object_id], principal)[0])
        for principal in ("pilot:C", "spectator"):
            self.assertNotIn("cid", view._zone([card.object_id], principal)[0])
        card.known_to = []
        self.assertNotIn("cid", view._zone([card.object_id], "pilot:B")[0])
