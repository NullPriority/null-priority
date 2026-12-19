import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from quorune.model import CardInstance
from quorune.object_query import contextual_you
from quorune.rules.casting import proposal as cast


class AttemptTests(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance("id", "ref", "oracle", "Name", "A", "C", "graveyard")
        self.request = cast.CastProposalRequest("B", "ref", ("graveyard",), ignore_priority=True)
        self.host = SimpleNamespace(state=SimpleNamespace(), _resolve_object=lambda *a, **kw: self.card,
                                    card_record=lambda card: None)

    def test_foreign_cast(self):
        self.assertEqual(contextual_you(self.card), "A")
        self.assertEqual(cast._cast_actor(self.card, "B"), "B")
        with patch.object(cast, "cast_view_zone_permission", return_value=True), patch.object(
                cast, "selected_cast_card_view", return_value=self.card), patch.object(
                cast, "face_down_library_top_cast_permission", return_value=False):
            for seat, reason in (("B", "custom_token"), (" ", "invalid_actor")):
                with self.assertRaises(cast.CastProposalError) as caught:
                    cast.build_cast_proposal(self.host, replace(self.request, actor=seat))
                self.assertEqual(caught.exception.reason, reason)
        self.assertEqual((self.card.owner, self.card.controller), ("A", "C"))

    def test_permission_expiry(self):
        identity = cast._cast_identity(self.card)
        with patch.object(cast, "selected_cast_card_view", return_value=self.card), patch.object(
                cast, "face_down_library_top_cast_permission", return_value=False), patch.object(
                cast, "cast_view_zone_permission", side_effect=[True, False, True]):
            cast._recheck_cast_source(self.host, self.request, identity)
            with self.assertRaises(cast.CastProposalError) as caught:
                cast._recheck_cast_source(self.host, self.request, identity)
            self.assertEqual(caught.exception.reason, "zone_permission")
            self.card.zone_change_counter += 1
            with self.assertRaises(cast.CastProposalError) as caught:
                cast._recheck_cast_source(self.host, self.request, identity)
            self.assertEqual(caught.exception.reason, "stale_source")

    def test_checkpoint(self):
        active = ("A", "B", "C")
        role = cast.AnnouncementRole.begin(self.request, self.card, "v", ("A", "C"),
                                           (("targets", False), ("targets", True)))
        self.assertIsNone(role.prompt("C", active=active))
        role = role.answer("B", role.cursor, active, "opponent", "C")
        role = role.answer("B", role.cursor, active, "targets", {"first": ["one"]})
        role = role.answer("C", role.cursor, active, "targets", {"second": ["two"]})
        args = self.request, self.card, "v", active
        self.assertEqual(role.bind(*args).response()["targets"], {"first": ["one"], "second": ["two"]})
        for bad in (replace(role, answers=role.answers[:1] * 2), replace(role, eligible=("A",))):
            with self.assertRaises(ValueError):
                bad.bind(*args)
