"""CR 724.2. Opposition Agent controls only the actual search instruction."""

import scenario_protocol_fixture as scenario
from copy import deepcopy
import json
import unittest

from bargain_fixture import BargainFixture
import test_bargain_private_search as bargain
from inherited_composition_fixture import InheritedNativeFixture
import test_target_pair_private_search as target_pair
from quorune.library_search_control import CONTROL_FIELD, pending_library_search_control
from quorune.permissions import CapabilityManager, PermissionDenied
from quorune.record import authoritative_state_hash


class SearchDurationTests(InheritedNativeFixture, unittest.TestCase):
    # Reuse the actual card database and session helpers without collecting the
    # fixture's unrelated test cases a second time.
    setUpClass = classmethod(target_pair.TargetPairPrivateLibrarySearchTests.setUpClass.__func__)
    scene = target_pair.TargetPairPrivateLibrarySearchTests.scene
    prepare_cast = target_pair.TargetPairPrivateLibrarySearchTests.prepare_cast
    looks = target_pair.TargetPairPrivateLibrarySearchTests.looks
    chooses = target_pair.TargetPairPrivateLibrarySearchTests.chooses
    rejects = target_pair.TargetPairPrivateLibrarySearchTests.rejects

    def open_search(self, *, competing=False):
        game, source, found = self.scene(724201)
        self.add(game.engine, "Opposition Agent", seat="B", ref="first-agent")
        if competing:
            self.add(game.engine, "Opposition Agent", seat="D", ref="other-agent")
        self.prepare_cast(game)
        self.cast_for(game, "A", source, ["C", "A"])
        self.resolve(game)
        return game, found

    def test_search_reissues_for_pilot_only_then_expires_before_priority(self):
        game, found = self.open_search()
        ref = found["A"].ref
        manager = CapabilityManager(game.state)
        old = manager.capability_for("pilot:B")
        self.assertEqual(("A", ["choose"]), (old.actor, old.allowed_actions))
        self.assertIn(ref, self.looks(game, actor="A", principal="B"))
        self.assertNotIn(ref, json.dumps(game.packet("pilot:D", full=True)))
        self.rejects(game, "A", {"action_id": "choose", "search_cards": [ref]})
        game = self.replay(game, load=True)
        manager = CapabilityManager(game.state)
        fresh = manager.capability_for("pilot:B")
        self.assertNotEqual(old.token, fresh.token)
        self.assertIn(ref, self.looks(game, actor="A", principal="B"))
        before = authoritative_state_hash(game.state)
        with self.assertRaises(PermissionDenied):
            manager.authorize(token=old.token, principal="pilot:B", action="choose", payload={})
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertFalse(fresh.consumed)
        previous = game.state.pending_decision
        self.chooses(game, "B", [ref])
        self.assertIsNone(pending_library_search_control(game.state, previous, "A"))
        self.assertIn(found["C"].ref, self.looks(game, actor="C", principal="B"))
        self.chooses(game, "B", [found["C"].ref])
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertEqual({"pilot:A"}, set(game.pending_principals()))
        self.assertIsNone(CapabilityManager(game.state).capability_for("pilot:B"))
        self.replay(game, load=True)

    def test_live_source_does_not_delegate_unrelated_or_changed_decisions(self):
        game, found = self.open_search()
        state = game.state
        original = state.pending_decision
        self.assertIsNotNone(pending_library_search_control(state, original, "A"))
        self.assertIsNone(pending_library_search_control(state, deepcopy(original), "A"))
        for change in ("phase", "actor", "revision", "frame", "library", "simultaneous", "actions"):
            with self.subTest(change=change):
                state.pending_decision = original
                CapabilityManager(state).reissue_pending()
                self.assertEqual(["pilot:B"], game.pending_principals())
                decision = state.pending_decision = deepcopy(original)
                selection = decision.continuation["selection"]
                if change == "phase":
                    decision.kind = "semantic.choice"
                    decision.continuation = {
                        CONTROL_FIELD: original.continuation[CONTROL_FIELD],
                        "stack_ref": selection["stack_ref"],
                        "effect": {"op": "transmute_artifact", "stage": "sacrifice"},
                    }
                elif change == "actor":
                    selection["actor"] = "C"
                elif change == "revision":
                    selection["state_revision"] += 1
                elif change == "frame":
                    selection["payload"]["semantic_frame"]["pending_choice_id"] = "previous"
                elif change == "library":
                    selection["payload"]["effect"]["library_player"] = "D"
                elif change == "simultaneous":
                    decision.simultaneous = True
                else:
                    decision.allowed_actions.append("concede")
                self.assertIsNone(pending_library_search_control(state, decision, "A"))
                self.assertIsNone(CapabilityManager(state).capability_for("pilot:B"))
                CapabilityManager(state).reissue_pending()
                self.assertEqual([], game.pending_principals())
                self.assertNotIn(found["A"].ref, json.dumps(game.packet("pilot:B", full=True)))
        state.pending_decision = original

    def test_election_must_retain_the_controlled_search_across_reload(self):
        game, found = self.open_search(competing=True)
        principal, = game.pending_principals()
        self.chooses(game, principal.removeprefix("pilot:"), [found["A"].ref])
        game = self.replay(game, load=True)
        decision = game.state.pending_decision
        self.assertEqual("search.exile_replacement", decision.kind)
        self.assertIsNotNone(pending_library_search_control(game.state, decision, "A"))
        self.assertNotIn(found["A"].ref, json.dumps(game.packet("pilot:C", full=True)))
        election = decision.continuation["found_search_election"]
        election["search"]["selection"]["stack_ref"] = "unrelated"
        self.assertIsNone(pending_library_search_control(game.state, decision, "A"))
        self.assertIsNone(CapabilityManager(game.state).capability_for(principal))

    def test_departed_agent_cannot_fall_back_to_turn_control(self):
        game, _ = self.open_search()
        state = game.state
        state.players["A"].stats["turn_controlled_by"] = "D"
        manager = CapabilityManager(state)
        manager.reissue_pending()
        self.assertEqual(["pilot:B"], game.pending_principals())
        token = manager.capability_for("pilot:B").token
        state.players["B"].in_game = False
        with self.assertRaises(PermissionDenied):
            manager.authorize(token=token, principal="pilot:B", action="choose", payload={})
        self.assertFalse(state.capabilities[token].consumed)
        manager.reissue_pending()
        self.assertEqual([], game.pending_principals())
        self.assertEqual({}, state.capabilities)


class RegisteredSearchDurationTests(BargainFixture, unittest.TestCase):
    setUpClass = classmethod(bargain.BargainPrivateSearchNativeTests.setUpClass.__func__)

    def test_registered_sacrifice_cannot_reuse_same_stack_search_scope(self):
        game = self.session(724202)
        spell = self.add(game.engine, "Transmute Artifact", zone="hand")
        sacrifice = self.add(game.engine, "Sol Ring")
        self.add(game.engine, "Panharmonicon", zone="library")
        self.add(game.engine, "Opposition Agent", seat="B")
        scenario.prepare_checkpoint(self, game, mana={"U": 2, "C": 2})
        self.cast(game, "A", spell)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        earlier = deepcopy(game.state)
        self.choose_as(game, "A", card=sacrifice.ref)
        self.assertEqual(["pilot:B"], game.pending_principals())
        search = game.state.pending_decision
        before = earlier.pending_decision
        self.assertEqual(before.continuation["stack_ref"], search.continuation["stack_ref"])
        before.continuation[CONTROL_FIELD] = deepcopy(search.continuation[CONTROL_FIELD])
        manager = CapabilityManager(earlier)
        manager.reissue_pending()
        self.assertIsNone(pending_library_search_control(earlier, before, "A"))
        self.assertEqual([], list(manager.pending_capabilities()))
        self.assertIsNotNone(pending_library_search_control(game.state, search, "A"))
