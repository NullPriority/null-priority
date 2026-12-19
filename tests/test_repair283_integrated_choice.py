import unittest
from unittest.mock import patch

from common import keep_all, load_assets, make_session
from quorune.engine import GameRuleError
from quorune.model import StackItem
from quorune.rules.influence import ChoiceKind, InfluenceChoice
from quorune.rules.influence_snapshot import InfluenceSnapshot


class IntegratedChoiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assets = load_assets()
        cls.addClassCleanup(cls.assets[0].close)
        cls.prepared = {}

    def setUp(self):
        game = make_session(*self.assets, players=4, seed=10403, auto_pass_empty=False,
                            prepared_rules_by_players=self.prepared)
        keep_all(game)
        self.host = game.engine
        self.host.permissions.invalidate_current()

    def test_nontarget(self):
        host = self.host
        item = StackItem("source", "S99", "triggered_ability", "C", "Choose")
        effect = {"op": "choose_objects", "selector": {"zones": ["graveyard"]}}
        refs = {}
        for seat in "AC":
            zones = host.state.players[seat].zones
            oid = zones["hand"].pop()
            zones["graveyard"].append(oid)
            card = host.state.cards[oid]
            card.zone = "graveyard"
            refs[seat] = card.ref
        seen = []
        authorize = InfluenceChoice.authorize

        def observe(choice, snapshot, subject):
            seen.append(choice)
            return authorize(choice, snapshot, subject)

        ring = InfluenceSnapshot(tuple("ABCD"), (1,) * 4)
        with patch("quorune.rules.influence_snapshot.influence_snapshot", return_value=ring), \
                patch.object(InfluenceChoice, "authorize", observe):
            for actor in "AC":
                result = host._semantic_choice_candidates(actor, effect, None, stack_item=item)
                self.assertIn(refs[actor], result)
                self.assertNotIn(refs["C" if actor == "A" else "A"], result)
                self.assertIn(InfluenceChoice("C", actor, ChoiceKind.OBJECT), seen)

    def test_repair283_integrated_choice_IntegratedChoiceTests_departures(self):
        host = self.host
        item = StackItem("source", "S99", "triggered_ability", "A", "Exchange",
                         context={"trigger_target_selection_pending": True})
        host.state.stack.append(item)
        schema = {"entry_exchange_target": {"controller": "D", "types": ["artifact"]}}
        with patch.object(host, "_stack_target_schema", return_value=schema), \
                patch.object(host, "_public_target_schema", return_value={"legal_refs": ["T1"]}), \
                patch("quorune.trigger_targeting.stack_targeting_source", return_value=None):
            self.assertTrue(host._begin_pending_trigger_target_selection())
            self.assertEqual(host.state.pending_decision.actors, ["D"])
            host._eliminate_players(["D"], reason="conceded")
            decision = host.permissions.close_decision()
            self.assertEqual(decision.kind, "trigger.nominate")
            self.assertEqual(decision.actors, ["A"])
            decision.responses["A"] = {"action": "choose", "player": "C"}
            host._dispatch_completed_decision(decision)
            self.assertEqual(host.state.pending_decision.actors, ["C"])
            host._eliminate_players(["C"], reason="conceded")
            self.assertEqual(host.state.pending_decision.actors, ["B"])
            self.assertNotIn("exchange_nomination", item.context)
            with self.assertRaises(GameRuleError):
                host._dispatch_completed_decision(decision)

    def test_turn_successor(self):
        host = self.host
        host.state.turn_order = list("ACDB")
        host._eliminate_players(["C", "D"], reason="conceded")
        self.assertEqual(host._next_active_after("C"), "B")
        with self.assertRaises(GameRuleError):
            host._next_active_after("missing")
