"""CR 701.9b chooser, incarnation, and private boundary checks."""

import json
import random
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from quorune.errors import GameRuleError
from quorune.random_discard import DiscardChoicePlan, RandomDiscardIntent, resolve_random_discard
from quorune.semantic_choices.apnap_commit import APNAP_OBJECT_COMMIT_OPERATION, _intents
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.zone_trigger_events import ZoneTransitionKind


class DiscardChooserTests(unittest.TestCase):
    def setUp(self):
        self.host = self.make_host()
        self.scope = dict(actor="A", affected="B", count=1, instruction="stack:3|2")
        self.commit = Mock(side_effect=self.commit_refs)

    @staticmethod
    def make_host():
        cards = {}
        players = {}
        for seat in "ABC":
            hand = []
            for n in (3, 1, 2):
                oid = f"{seat}:{n}"
                hand.append(oid)
                cards[oid] = SimpleNamespace(
                    object_id=oid, logical_object_id=f"{oid}@1", ref=f"private:{oid}",
                    zone="hand", owner=seat,
                )
            players[seat] = SimpleNamespace(zones={"hand": hand})
        state = SimpleNamespace(cards=cards, players=players, config=SimpleNamespace(seed=17))
        return SimpleNamespace(state=state, active_seats=list(players))

    @staticmethod
    def commit_refs(refs, **overrides):
        effect = dict(
            op=APNAP_OBJECT_COMMIT_OPERATION, actor="A", object_refs=refs,
            expected_zones=("hand",), destination="graveyard", event_code="choice.discard",
            reason="Discard a card", message="A card was discarded",
        )
        return _intents({**effect, **overrides})

    def resolve(self, plan, **overrides):
        request = dict(responder="B", instruction="stack:3|2", refs=["private:B:1"],
                       commit_batch=self.commit)
        return plan.resolve_choice(self.host, **{**request, **overrides})

    def test_default_affected_seat_and_selected_only_commit(self):
        plan = DiscardChoicePlan.for_choice(self.host, **self.scope)
        self.assertEqual(("private:B:3", "private:B:1", "private:B:2"), plan.options_for("B"))
        for viewer in ("A", "C", None):
            self.assertEqual((), plan.options_for(viewer))
        with self.assertRaises(GameRuleError):
            self.resolve(plan, responder="A")
        self.commit.assert_not_called()
        move, record = self.resolve(plan)
        self.assertEqual(("private:B:1",), move.object_refs)
        self.assertEqual(ZoneTransitionKind.DISCARD, move.transition_kind)
        self.assertEqual(("hand",), move.expected_zones)
        self.assertEqual("graveyard", move.destination)
        self.assertEqual(("private:B:1",), record.changed_object_refs)

    def test_explicit_seat_receives_only_authorized_subset_and_replays(self):
        allowed = ["private:B:1", "private:B:3"]
        scope = dict(self.scope, chooser="C", authorized_refs=allowed)
        plan = DiscardChoicePlan.for_choice(self.host, **scope)
        restored = DiscardChoicePlan.for_choice(self.make_host(), **json.loads(json.dumps(scope)))
        allowed.clear()
        self.assertEqual(("private:B:1", "private:B:3"), plan.options_for("C"))
        self.assertEqual((), plan.options_for("A"))
        self.assertEqual((), plan.options_for("B"))
        self.assertNotIn("private:", repr(plan))
        for response in (dict(responder="B"), dict(responder="C", refs=["private:B:2"]),
                         dict(responder="C", refs=["private:C:1"])):
            with self.assertRaises(GameRuleError):
                self.resolve(plan, **response)
        self.commit.assert_not_called()
        original = self.resolve(plan, responder="C")
        self.host = self.make_host()
        self.assertEqual(original, self.resolve(restored, responder="C"))
        for secret in ("private:B:2", "private:B:3"):
            self.assertNotIn(secret, repr(original))

    def test_rejects_stale_incarnations_departure_and_bad_response_before_commit(self):
        plan = DiscardChoicePlan.for_choice(self.host, **self.scope)
        for response in (dict(instruction="stack:4|2"), dict(refs=[]),
                         dict(refs="private:B:1"), dict(refs=["private:B:1"] * 2)):
            with self.assertRaises(GameRuleError):
                self.resolve(plan, **response)
        for oid in ("B:1", "B:3"):
            self.host = self.make_host()
            self.host.state.cards[oid].logical_object_id += ":returned"
            before = repr(self.host)
            with self.assertRaises(GameRuleError):
                self.resolve(plan)
            self.assertEqual(before, repr(self.host))
        self.host = self.make_host()
        self.host.active_seats.remove("B")
        with self.assertRaises(GameRuleError):
            self.resolve(plan)
        self.commit.assert_not_called()

    def test_authority_must_be_explicit_and_members_unique(self):
        for options in (None, ["private:A:1"], ["private:B:3"] * 2, "private:B:3"):
            with self.assertRaises(GameRuleError):
                DiscardChoicePlan.for_choice(self.host, **self.scope, chooser="C", authorized_refs=options)
        scope = dict(self.scope, count=2)
        plan = DiscardChoicePlan.for_choice(self.host, **scope)
        with self.assertRaises(GameRuleError):
            self.resolve(plan, refs=["private:B:1"] * 2)
        self.commit.assert_not_called()
        empty = DiscardChoicePlan.for_choice(self.host, **scope, chooser="C", authorized_refs=[])
        self.assertEqual((), self.resolve(empty, responder="C", refs=[]))
        self.commit.assert_not_called()

    def test_random_bypasses_choice_and_keeps_per_seat_seed_and_exclusions(self):
        intent = RandomDiscardIntent("A", ("B", "C"), 1, "stack:3|2", "Discard at random")
        with patch.object(DiscardChoicePlan, "for_choice", side_effect=AssertionError):
            result = resolve_random_discard(self.host, intent, commit_batch=self.commit,
                                            exclude_object_ids=("B:2",))
        expected = tuple(random.Random(f"17|stack:3|2|random-discard|{seat}").sample(
            [f"private:{seat}:{n}" for n in indices], 1)[0]
            for seat, indices in (("B", (1, 3)), ("C", (1, 2, 3))))
        self.commit.assert_called_once_with(expected)
        self.assertEqual(expected, result[0].object_refs)

    def test_commit_rejects_scalar_and_redirected_discard(self):
        with self.assertRaises(SemanticChoiceError):
            self.commit_refs("abc")
        for override in (dict(expected_zones=("battlefield",)), dict(destination="exile"),
                         dict(expected_zones=("hand", "library"))):
            with self.assertRaises(SemanticChoiceError):
                self.commit_refs(("private:B:1",), **override)
