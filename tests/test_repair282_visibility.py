import json
import unittest
from copy import deepcopy

import test_loop_shortcut as loops
import test_repair276_hidden as hidden
from quorune.library_search_control import (
    FIND_FIELD, completed_search_election_control, pending_library_search_control,
)
from quorune.loop_shortcut import LoopIntervention
from quorune.model import Event
from quorune.record import authoritative_state_hash


class SearchTests(hidden.ElectionTests):
    test_retained_election_integrity = None

    def test_bound_election(self):
        game, found = self.open_search(competing=True)
        principal, = game.pending_principals()
        self.chooses(game, principal.removeprefix("pilot:"), [found["A"].ref])
        game = self.replay(game, load=True)
        state = game.state
        decision = state.pending_decision
        self.assertIsNotNone(pending_library_search_control(state, decision, "A"))
        forged = state.pending_decision = deepcopy(decision)
        forged.continuation[FIND_FIELD]["find_refs"][0] = found["C"].ref
        forged.payload_by_actor["A"]["found_card"] = found["C"].ref
        self.assertIsNone(pending_library_search_control(state, forged, "A"))
        state.pending_decision = None
        decision.responses["A"] = {"action": "choose", "choice": decision.payload_by_actor["A"]["options"][0]["id"]}
        self.assertIsNotNone(completed_search_election_control(state, decision, "A"))
        for key in ("actor", "payer"):
            decision.responses["A"][key] = "B"
            self.assertIsNone(completed_search_election_control(state, decision, "A"))
            del decision.responses["A"][key]

    def test_outside_history(self):
        game, _ = self.open_search()
        game.state.players["A"].stats["turn_controlled_by"] = "B"
        event = Event(1, 1, 1, "A", "main", "", "A", "card.look", "Private", {}, ["A"])
        visible = game.projector._activity_event_visible
        self.assertTrue(visible(event, "pilot:B", {"A", "B"}))
        for key in ("from_zone", "to_zone", "source_zone", "destination_zone"):
            for zone in ("outside", "outside_game"):
                event.details = {key: zone}
                self.assertFalse(visible(event, "pilot:B", {"A", "B"}))
                self.assertTrue(visible(event, "pilot:A", {"A"}))


class LoopTests(loops.InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(loops.LoopShortcutTests.setUpClass.__func__)
    demonstrated_loop = loops.LoopShortcutTests.demonstrated_loop
    play_resolved_damage_repeat = loops.LoopShortcutTests.play_resolved_damage_repeat

    def test_named_stop(self):
        game, owner, _, _ = self.demonstrated_loop(response_card="Stifle")
        key = {"id": owner.view(game, "pilot:A")["id"]}
        proposal = owner.respond(game, "pilot:A", {**key, "repeat_count": 3})
        before = authoritative_state_hash(game.state)
        vote = {**key, "pass_repeats": 1, "hold_step": "undying"}
        with self.assertRaisesRegex(ValueError, "verified"):
            owner.respond(game, "pilot:C", vote, intervention=LoopIntervention("held-instant", "pass", True))
        self.assertEqual({}, proposal.responses)
        action = "cast:held-instant"
        owner.respond(game, "pilot:C", vote, intervention=LoopIntervention("held-instant", action, True))
        for seat in "BD":
            owner.respond(game, "pilot:" + seat, {**key, "pass_repeats": 3})
        self.assertEqual(before, authoritative_state_hash(game.state))
        owner.execute_approved(game, proposal, {})
        self.assertEqual((1, "undying", ["pilot:C"]),
                         (proposal.completed_repeats, proposal.reached_step, game.pending_principals()))
        self.assertNotIn("held-instant", json.dumps(game.packet("spectator", full=True)))
        result = game.act("pilot:C", {"action_id": action, "targets": [game.state.stack[-1].ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.replay(game, load=True)
