from __future__ import annotations

import unittest
import test_target_pair_private_search as fixture
from inherited_composition_fixture import InheritedNativeFixture
from quorune.record import authoritative_state_hash


class TargetPairPrivateLibrarySearchTests(InheritedNativeFixture, unittest.TestCase):
    _fixture = fixture.TargetPairPrivateLibrarySearchTests
    setUpClass = classmethod(_fixture.setUpClass.__func__)
    scene = _fixture.scene
    prepare_cast = _fixture.prepare_cast
    looks = _fixture.looks
    chooses = _fixture.chooses

    def test_expired_search_control_does_not_reissue_private_choice_to_searcher(self):
        from quorune.library_search_control import CONTROL_FIELD
        from quorune.permissions import PermissionDenied

        game, source, found = self.scene(70123111)
        agent = self.add(game.engine, "Opposition Agent", seat="D", ref="temporary-search-controller")
        self.assert_closed(game, agent)
        self.prepare_cast(game)
        self.cast_for(game, "A", source, ["C", "A"])
        self.resolve(game)
        self.assertIn(found["A"].ref, self.looks(game, actor="A", principal="D"))
        manager = game.engine.permissions
        decision = game.state.pending_decision
        from quorune.projection import StateProjector
        view = StateProjector(self.db, game.state)
        stats = game.state.players["A"].stats
        self.assertNotIn("turn_controlled_by", stats)
        stats["turn_controlled_by"] = "B"
        self.assertNotIn("A", view._view_seats_for("pilot:B"))
        self.assertIn("A", view._view_seats_for("pilot:D"))
        self.assertIn("A", view._view_seats_for("pilot:A"))
        self.assertNotIn("A", view._view_seats_for("spectator"))
        del stats["turn_controlled_by"]
        original = decision.continuation[CONTROL_FIELD]
        card = game.state.cards[agent.object_id]
        initial = card.zone_timestamp
        prior = manager.capability_for("pilot:D")
        self.assertEqual("A", prior.actor)
        card.zone_timestamp += 1
        stale = authoritative_state_hash(game.state)
        self.assertFalse(list(manager.pending_capabilities()))
        with self.assertRaises(PermissionDenied):
            manager.authorize(token=prior.token, principal="pilot:D", action="choose",
                              payload={"search_cards": [found["A"].ref]})
        self.assertFalse(prior.consumed)
        self.assertEqual(stale, authoritative_state_hash(game.state))
        manager.reissue_pending()
        self.assertFalse(list(manager.pending_capabilities()))
        card.zone_timestamp = initial
        for invalid in (None, {}, dict(original, schema_version=True), dict(original, stack="expired")):
            with self.subTest(malformed=invalid):
                decision.continuation[CONTROL_FIELD] = invalid
                manager.reissue_pending()
                self.assertFalse(list(manager.pending_capabilities()))
        decision.continuation[CONTROL_FIELD] = original
        manager.reissue_pending()
        self.assertIsNone(manager.capability_for("pilot:A"))
        self.assertIn(found["A"].ref, self.looks(game, actor="A", principal="D"))
        self.chooses(game, "D", [found["A"].ref])
        self.chooses(game, "D", [found["C"].ref])
        self.priority(game, "A")
        self.assertIsNone(manager.capability_for("pilot:D"))
        self.replay(game, load=True)
