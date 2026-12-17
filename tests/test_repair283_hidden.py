import unittest
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.replacement.immutable import FrozenMap
from quorune.rules.surveil_nonland_return import recovery_surveil_effect
from quorune.semantic_choices.context import ChoiceObjectView, SemanticChoiceContext, SnapshotSemanticChoiceQuery
from quorune.semantic_choices.counter_coordination import _continue_completed_choice_resolution
from quorune.semantic_choices.manifest import ManifestChoiceHandler
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.surveil import SurveilChoiceHandler
from quorune.semantic_runtime import action_permissions as ap


class HiddenTests(unittest.TestCase):
    def setUp(self):
        self.cards = tuple(ChoiceObjectView(r, r, r, "A", "A", "library", logical_object_id=r+"@0")
                           for r in "xyz")
        self.grant = ChoiceObjectView("g", "g", "Grant", "B", "A", "battlefield",
                                     logical_object_id="g@0",
                                     keywords=("Look at two additional cards while you surveil",))
        self.query = SnapshotSemanticChoiceQuery(
            ("A", "B", "C"), ("A", "B", "C"), (*self.cards, self.grant),
            libraries_by_seat=FrozenMap({"A": ["z", "y", "x"]}),
        )
        self.ctx = SemanticChoiceContext("A", "S1", "A", "Look", None, None, "look", None, self.query)

    def test_staging(self):
        state = NS(game_id="g", players={"A": NS(zones={"library": ["y", "x"]})},
                   cards={r.ref: r for r in self.cards})
        staged = deepcopy(state)
        staged.players["A"].zones["library"].pop()
        other = deepcopy(staged)
        other.game_id = "different"
        public = ap.LibraryTopVisibility.PUBLIC
        grant = NS(kind=ap.ActionPermissionKind.LIBRARY_TOP_VISIBILITY, visibility=public)
        with patch.object(ap, "controller_action_permissions", return_value=(grant,)):
            with ap.hold_library_tops(state), ap.hold_library_tops(staged):
                for viewer in "ABC":
                    self.assertIsNone(ap.library_top_visibility(NS(state=staged), "A", viewer))
                self.assertIs(public, ap.library_top_visibility(NS(state=other), "A", "B"))
                ap.finish_special_action_visibility(staged)
                self.assertIs(public, ap.library_top_visibility(NS(state=state), "A", "B"))
                self.assertIs(public, ap.library_top_visibility(NS(state=staged), "A", "B"))

    def test_recovery(self):
        handler = SurveilChoiceHandler()
        offer = handler.prepare(recovery_surveil_effect("A"), self.ctx)
        self.assertEqual(("x", "y", "z"), offer.request.choice.legal_refs)
        self.assertEqual("A", offer.preparation_intents[0].viewer)
        response = {"cards": {"top": ["z"], "graveyard": ["y", "x"]}}
        continuation = NS(effect=offer.continuation_effect)
        intent, = handler.complete(continuation, response, self.query).intents
        self.assertEqual(("y", "x"), intent.arrangement.graveyard_refs)
        self.assertEqual(1, intent.requested_count)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, response, replace(self.query, object_rows=self.cards))

    def test_repair283_hidden_HiddenTests_dread(self):
        handler = ManifestChoiceHandler()
        offer = handler.prepare({"op": "manifest_card", "mode": "dread", "player": "A"}, self.ctx)
        continuation = NS(effect=offer.continuation_effect, note="Look", stack_ref="S1",
                          remaining=(), destination=None, semantic_frame=NS(instruction_pointer=0))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, {"card": "y"}, replace(
                self.query, libraries_by_seat=FrozenMap({"A": ["z", "x", "y"]})))
        completion = handler.complete(continuation, {"card": "y"}, self.query)
        self.assertEqual(2, len(completion.intents))
        events = []
        host = NS(state=NS(stack=[NS(ref="S1")]),
                  _dispatch_semantic_event=lambda event, data: events.append((event, data)),
                  _continue_resolution=lambda **kwargs: events.append("resume"))
        _continue_completed_choice_resolution(host, continuation, completion)
        self.assertEqual([("player.manifests_dread", {"player": "A"}), "resume"], events)
