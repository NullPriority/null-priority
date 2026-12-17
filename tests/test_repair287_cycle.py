import unittest
from unittest.mock import patch

from common import ROOT
from tests import test_ordinary_cycling as ordinary
from quorune.compiler.keyword_templates import keyword_mechanics
from quorune.rules.activation import commit


class CyclingPayment(ordinary.InheritedNativeFixture, unittest.TestCase):
    fixture = ordinary.SharkTyphoonCyclingTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    cycling_scene = fixture.cycling_scene
    register_for_profile = fixture.register_for_profile
    reject = fixture.reject

    def test_replaced_discard_cannot_be_substituted_before_dispatch(self):
        game, card = self.cycling_scene(702029287, 1, "traditional", redirect=True)
        command = {"action_id": "activate:" + card.ref + ":ab2", "x": 1,
                   "pay": "manual", "payment": {"C": 2, "U": 1}}
        dispatch = commit._dispatch_cycling_event
        observed = []

        def substitute(host, proposal, item, snapshot):
            current = host.state.cards[card.object_id]
            observed.append((snapshot.destination, snapshot.incarnation == current.logical_object_id))
            current.zone_change_counter += 1
            return dispatch(host, proposal, item, snapshot)

        with patch.object(commit, "_dispatch_cycling_event", side_effect=substitute):
            self.reject(game, "A", command)
        self.assertEqual(observed, [("exile", True)])
        self.assertEqual(game.state.cards[card.object_id].zone, "hand")
        self.assertFalse(game.state.stack)
        self.checkpoint(game)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        activation, trigger = game.state.stack
        self.assertEqual(activation.stack_id, trigger.context["event_id"])
        self.assertEqual(activation.x_value, 1)
        self.replay(game, load=True)


class CyclingLabels(unittest.TestCase):
    def test_paired_specific_labels(self):
        text = "Mountaincycling {2}, forestcycling {2}"
        labels = ("Cycling", "Mountaincycling", "Forestcycling")
        self.assertEqual(keyword_mechanics(text, labels), ("cycling", "cycling"))
        self.assertEqual(keyword_mechanics(text, ("Typecycling",)), ("cycling", "cycling"))
        self.assertNotEqual(keyword_mechanics(text, labels[:-1]), ("cycling", "cycling"))
