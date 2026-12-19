import unittest
from unittest.mock import patch

import test_time_travel as travel
from inherited_composition_fixture import InheritedNativeFixture
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash


class RoutedTravel(InheritedNativeFixture, unittest.TestCase):
    scene = travel.TimeTravelTests.scene
    counts = travel.TimeTravelTests.counts

    @classmethod
    def setUpClass(cls):
        travel.TimeTravelTests.setUpClass.__func__(cls)

    def test_counter_retry(self):
        host = self.scene()
        effect = dict(op="time_travel", player="A", revision=host.state.revision,
                      event_sequence=host.state.event_sequence, decisions={"clock": "add", "future": "remove"})
        digest = authoritative_state_hash(host.state)
        with self.assertRaisesRegex(GameRuleError, "without an applicable"):
            host.apply_effect(dict(effect, _replacement_selections=["nonexistent"]), actor="A")
        self.assertEqual(digest, authoritative_state_hash(host.state))
        host.apply_effect(dict(effect, _replacement_selections=[]), actor="A")
        self.assertEqual((3, 1), self.counts(host))


class RoutedCompletion(unittest.TestCase):
    def observe(self, case, expected, check):
        dispatch = CommanderEngine._dispatch_semantic_event
        seen = []

        def capture(engine, event, context, **kwargs):
            if event == expected:
                check(engine.state, context)
                seen.append((engine.state, engine.state.event_sequence))
            return dispatch(engine, event, context, **kwargs)

        result = unittest.TestResult()
        with patch.object(CommanderEngine, "_dispatch_semantic_event", capture):
            unittest.TestSuite([case]).run(result)
        self.assertTrue(result.wasSuccessful(), result.errors + result.failures)
        self.assertTrue(seen)
        self.assertEqual(len(seen), len({(id(state), seq) for state, seq in seen}))

    def test_repair288_keywords_RoutedCompletion_dread(self):
        from test_manifest import ManifestEntryOwnerTests

        def check(state, context):
            self.assertEqual({"player": "A"}, context)
            zones = {card.ref: card.zone for card in state.cards.values()}
            self.assertEqual("graveyard", zones["dread-first"])
            self.assertEqual("battlefield", zones["dread-second"])

        self.observe(ManifestEntryOwnerTests(
            "test_original_manifest_dread_privately_selects_then_moves_remainder_and_replays"),
            "player.manifests_dread", check)

    def test_amass(self):
        from test_amass_rules import AmassRuntimeTests

        def check(state, context):
            self.assertEqual("A", context["player"])
            self.assertEqual("keyword_action.amass.completed", state.events[-1].code)
            card = state.cards[context["army_object_id"]]
            self.assertEqual(context["army_logical_object_id"], card.logical_object_id)
            self.assertGreater(card.counters.get("+1/+1", 0), 0)

        self.observe(AmassRuntimeTests(
            "test_amass_token_and_counter_replacements_suspend_in_rule_order_and_replay"),
            "player.amasses", check)
