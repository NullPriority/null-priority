from copy import deepcopy
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from quorune.composition_departure_batch import PreparedCompositionDepartureBatch
from quorune.composition_face_changes import current_face_up_subject, commit_face_up_status
from quorune.errors import GameRuleError
from quorune.face_down_characteristics_model import reveal_face_down_results
from quorune.manifest import library_face_down_annotations
from tests import test_repair278_face as face


class Snapshot(TestCase):
    setUp = face.FaceTests.setUp

    def test_repair280_snapshot_Snapshot_payment(self):
        subject = current_face_up_subject(self.host.state, self.card)
        self.assertEqual(subject, current_face_up_subject(self.host.state, self.card))
        self.card.annotations = library_face_down_annotations(cloaked=True)
        self.assertNotEqual(subject, current_face_up_subject(self.host.state, self.card))

    def test_repair280_snapshot_Snapshot_preview(self):
        def suspend(host, card, *, preview, selections):
            preview.known_to.append("C")
            preview.revealed_to.append("C")
            raise GameRuleError("pending")

        before = deepcopy(self.card.to_dict())
        with patch("quorune.semantic_runtime.entry_copy.resolve_face_up_copy", suspend):
            with self.assertRaisesRegex(GameRuleError, "pending"):
                commit_face_up_status(self.owner, self.card, viewers=("A", "B"))
        self.assertEqual(before, self.card.to_dict())

    def test_components(self):
        state = self.host.state
        state.face_down_departure_reveal_version = 1
        events = []
        self.host._log = lambda *args, **kwargs: events.append(args[3])
        part = deepcopy(self.card)
        part.object_id, part.ref, part.printed_name = "p", "rp", "Part"
        self.card.permanent_composition = NS(validate_carrier=lambda root: None, parts=(part,),
                                             topology=NS(components=(part,)))
        with patch("quorune.composition_departure_commit._physical_cards", return_value={"p": part}):
            reveal_face_down_results(self.host, departing=("B",))
            self.assertEqual([], events)
            reveal_face_down_results(self.host, departing=("A",))
            self.assertEqual(["Part"], [event["card"] for event in events])
            events.clear()
            duplicate = deepcopy(part)
            duplicate.object_id = "q"
            state.cards["q"] = duplicate
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                reveal_face_down_results(self.host, departing=("A",))
            self.assertEqual([], events)

    def test_repair280_snapshot_Snapshot_batch(self):
        group = NS(subject=NS(card_state=deepcopy(self.card.to_dict())), plan=NS(card=self.card),
                   departure=NS(logical_object_id=self.card.logical_object_id), storage=None)
        batch = NS(groups=(group,))
        validate = PreparedCompositionDepartureBatch.validate_roots
        validate(batch, self.owner)
        self.card.is_commander = True
        with self.assertRaises(GameRuleError):
            validate(batch, self.owner)
        self.card.is_commander = False
        group.plan.card = deepcopy(self.card)
        with self.assertRaisesRegex(GameRuleError, "detached"):
            validate(batch, self.owner)
