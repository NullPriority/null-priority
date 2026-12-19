import unittest
from types import SimpleNamespace
from unittest.mock import patch

from quorune import engine
from quorune.model import CardInstance, DelayedTrigger
from quorune.object_query import ObjectQueryError, contextual_you
from quorune.rules.activation import proposal as activation
from quorune.rules.casting import proposal as cast


class IntegratedActorTests(unittest.TestCase):
    def test_explicit_attempt(self):
        card = CardInstance("id", "ref", "oracle", "Name", "A", "C", "graveyard")
        delayed = DelayedTrigger("id", "ref", "C", "label", None, "event", {}, {})
        self.assertEqual(contextual_you(delayed), "C")
        with self.assertRaises(ObjectQueryError):
            contextual_you(delayed, attempting_player="B")
        self.assertEqual(cast._cast_actor(card, "B"), "B")
        with self.assertRaises(cast.CastProposalError):
            cast._cast_actor(card, None)
        self.assertEqual(contextual_you(card), "A")

    def test_player_before_lookup(self):
        host = SimpleNamespace(state=SimpleNamespace(players={"A": object()}))
        for actor in (None, "B", [], " "):
            request = SimpleNamespace(actor=actor)
            with self.assertRaises(engine.GameRuleError):
                engine.CommanderEngine._play_land(host, actor, {})
            for build, error in (
                (cast.build_cast_proposal, cast.CastProposalError),
                (activation.build_activation_proposal, activation.ActivationProposalError),
            ):
                with self.assertRaises(error) as caught:
                    build(host, request)
                self.assertEqual(caught.exception.reason, "invalid_actor")

    def test_foreign_land_permission(self):
        card = CardInstance("id", "ref", "oracle", "Name", "A", "C", "graveyard")
        seen = []
        host = SimpleNamespace(
            state=SimpleNamespace(players={"B": object()}),
            _check_priority=lambda seat: None,
            _resolve_object=lambda *args, **kwargs: card,
            card_record=lambda obj: object(),
            _land_play_faces=lambda record: [None],
            _compiled_land_play_permission=lambda seat, obj, **kw: seen.append((seat, obj)),
        )
        with patch.object(engine, "land_play_timing_window", return_value=True), patch.object(
                engine, "selected_land_play_permission"), patch.object(
                engine, "land_play_timing_matches", return_value=True):
            with self.assertRaisesRegex(engine.GameRuleError, "compiled zone permission"):
                engine.CommanderEngine._play_land(host, "B", {"from": "graveyard", "card": "ref"})
        self.assertEqual(seen, [("B", card)])
        self.assertEqual((card.owner, card.controller, card.zone), ("A", "C", "graveyard"))
