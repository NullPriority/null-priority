from quorune.replacement.model import ReplaceableEvent
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.semantic_runtime.entry_admission import BattlefieldEntryAdmission
from quorune.errors import GameRuleError
from quorune.rules.single_object_zone_transition import (
    SingleObjectDestination, SingleObjectZoneTransitionError,
    commit_prevalidated_single_object_zone_transition,
    prepare_single_object_zone_transition, request_for_card,
)
from quorune.semantic_runtime.zone_replacement_model import PreparedZoneChange
from quorune.zone_transitions import ZoneTransitionOwner


class MovementTests(unittest.TestCase):
    def setUp(self):
        self.card = SimpleNamespace(object_id="p", logical_object_id="p:1", ref="Sol Ring",
                                    owner="A", controller="B", zone="battlefield", phased_out=False)
        self.host = SimpleNamespace(state=SimpleNamespace(cards={"p": self.card}, revision=3),
                                    card_record=lambda card: None, move_card=Mock())

    def test_attempt_requires_current_revision_and_controller(self):
        self.card.zone = "graveyard"
        self.card.controller = "A"
        plan = PreparedZoneChange(
            object_id="p", logical_object_id="p:1", origin="graveyard", destination="graveyard",
            entry_admission=BattlefieldEntryAdmission(ContinuousObjectIdentity("p", "p:1"), "graveyard", False, True),
            requested_destination="battlefield", destination_controller="B", entry_face_id="front",
            state_revision=3, event_sequence=1,
            event=ReplaceableEvent("p", "zone.change", "B", {"destination": "graveyard"}),
        )
        owner = ZoneTransitionOwner(self.host)

        def validate(attempt):
            owner._validate_batch_replacement("p", "battlefield", attempt, {"p": "B"}, {}, {})

        validate(plan)
        for stale in (replace(plan, state_revision=2), replace(plan, destination_controller="A"),
                      replace(plan, entry_face_id="other")):
            with self.assertRaises(GameRuleError):
                validate(stale)
        self.host.move_card.assert_not_called()

    def test_commit_rechecks_identity_and_reports_replacement(self):
        plan = prepare_single_object_zone_transition(
            self.host, request_for_card(self.card), actor="B", reason="return",
            requested_destination=SingleObjectDestination.OWNER_HAND,
        )
        for field, value in (("object_id", "q"), ("logical_object_id", "p:3"),
                             ("controller", "A"), ("phased_out", True)):
            old = getattr(self.card, field)
            setattr(self.card, field, value)
            with self.assertRaises(SingleObjectZoneTransitionError):
                commit_prevalidated_single_object_zone_transition(self.host, plan)
            setattr(self.card, field, old)
        self.host.move_card.assert_not_called()
        self.host.move_card.return_value = SimpleNamespace(object_id="p", zone="exile", logical_object_id="p:2")
        result = commit_prevalidated_single_object_zone_transition(self.host, plan)
        self.assertEqual((result.actual_destination, result.logical_object_id), ("exile", "p:2"))
        self.assertEqual((result.owner, result.origin_controller), ("A", "B"))
        self.host.move_card.assert_called_once()
