import json
import unittest

import test_closure273_join_ordering as fixture
from common import assert_fixture_replays, find_fixture_card
from quorune.chosen_counter_removal_model import ChosenCounterRemovalSpec
from quorune.model import StackItem
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.zone_transitions import ZoneTransitionOwner


class OrderTests(unittest.TestCase):
    setUpClass = classmethod(fixture.OrderingTests.setUpClass.__func__)
    game = fixture.OrderingTests.game
    issue = fixture.OrderingTests.issue
    pick = fixture.OrderingTests.pick

    def test_private_departure_order(self):
        projections = []
        for reverse in (False, True):
            game = self.game()
            zones = game.state.players["A"].zones
            ids = list(zones["hand"][:2])
            for oid in ids:
                game.engine.move_card(oid, "graveyard", log=False)
            ZoneTransitionOwner(game.engine).order_library_arrivals(
                [(oid, "library") for oid in ids], position=3, reason="third position",
            )
            game.initial_checkpoint = checkpoint_envelope(game.state)
            self.assertEqual(["A"], game.state.pending_decision.actors)
            refs = [game.state.cards[oid].ref for oid in ids]
            before = authoritative_state_hash(game.state)
            for actor, values in (("B", refs), ("A", refs[:1]), ("A", refs[:1] * 2)):
                result = game.act("pilot:" + actor, {"a": "choose", "cs": values})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
            result = game.act("pilot:A", {"a": "choose", "cs": refs[::-1] if reverse else refs})
            self.assertTrue(result.ok, result.summary)
            library = game.state.players["A"].zones["library"]
            self.assertEqual(ids[::-1] if reverse else ids, library[-3:-5:-1])
            projections.append(game.packet("pilot:B", full=True)["events"])
            assert_fixture_replays(self, game, self.assets[0], "library-arrivals")
        self.assertEqual(*projections)

    def test_exile_restarts_and_respects_order(self):
        rows = [{"id": s, "seat": s} for s in "ABC"]
        rows += [{"id": name, "seat": "A", "after": "B"} for name in ("first", "second")]
        for fixed in (True, False):
            game = self.issue("ABC", then="exile", exile_obligations=rows, fixed_order=fixed)
            first = self.pick(game, "A")
            self.assertNotIn(first, json.dumps(game.packet("pilot:B", full=True)["decision"]["ctx"]))
            self.pick(game, "B")
            self.pick(game, "A", "second", ok=not fixed)
            self.assertIn("first" if fixed else "second",
                          game.state.pending_decision.payload_by_actor["A"]["prompt"])
            self.pick(game, "A", first, ok=False)
            self.pick(game, "A")
            self.pick(game, "A")
            self.pick(game, "C")
            self.assertEqual(3, len(game.state.players["A"].zones["exile"]))
            assert_fixture_replays(self, game, self.assets[0], "exile-restart")

    def test_counterless_continuation_draw(self):
        for version in (1, 2):
            game = self.game()
            card = find_fixture_card(game.engine, "A", "Island")
            game.engine.move_card(card.object_id, "battlefield", log=False)
            item = StackItem("skip", "S-skip", "spell", "A", "Skip",
                             visibility=list("ABC"))
            game.state.stack.append(item)
            before = len(game.state.players["A"].zones["hand"])
            game.engine._continue_resolution(
                stack_ref=item.ref, destination=None, note="impossible counter removal",
                effects=[{**ChosenCounterRemovalSpec(version).instruction(),
                          "card": card.ref, "source": card.ref},
                         {"op": "draw", "player": "A", "count": 1, "private": True}],
            )
            self.assertEqual(before + 1, len(game.state.players["A"].zones["hand"]))
            self.assertFalse(card.counters)
