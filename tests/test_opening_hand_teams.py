"""CR 103.6c with native opening commands and the shared-pair ledger."""

import json
import unittest

import test_opening_hand_battlefield as battlefield
import test_opening_hand_reveal as fixtures
from quorune.errors import GameRuleError
from quorune.opening_hand_model import OpeningHandFrame, OpeningOrder


class OpeningTeamTests(unittest.TestCase):
    fixture = fixtures.OpeningRevealRuntimeTests

    @classmethod
    def setUpClass(cls):
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def setUp(self):
        self.fx = self.fixture()

    def game(self, hands, first="A", *, fixture=None):
        # Exercise the setup owner below format admission. No supported
        # Commander profile is changed to admit a shared-turn variant.
        owner = self.fx if fixture is None else fixture
        game = owner.session(103644, hands, first=first)
        config = game.state.config
        config.format_name = "two_headed_giant"
        config.giant_teams = {"A": "red", "C": "red", "B": "blue", "D": "blue"}
        # Re-open the mulligan declaration round under the team order so
        # OpeningOrder.validate_round checks the actual 2HG seating.
        game.engine.permissions.invalidate_current()
        game.state.mulligan_round = 0
        game.engine._issue_mulligan_declaration()
        owner.checkpoint(game)
        while (decision := game.state.pending_decision) is not None and decision.kind == "mulligan.declare":
            result = game.act("pilot:" + decision.actors[0], {"action_id": "keep"})
            self.assertTrue(result.ok, result.summary)
        return game

    def assert_actor(self, game, seat):
        decision = game.state.pending_decision
        self.assertFalse(game.state.started)
        self.assertEqual("opening.hand", decision.kind)
        self.assertEqual([seat], decision.actors)
        self.assertEqual(["pilot:" + seat], game.pending_principals())

    def finish(self, game, seat):
        self.assert_actor(game, seat)
        self.fx.action(game, "Finish opening actions", actor=seat)

    def test_each_team_can_reverse_without_changing_turn_order(self):
        for red in ("AC", "CA"):
            for blue in ("BD", "DB"):
                with self.subTest(red=red, blue=blue):
                    game = self.game({s: ["Leyline of Sanctity"] for s in "ABCD"})
                    for representative, sequence in (("A", red), ("B", blue)):
                        self.assert_actor(game, representative)
                        self.fx.action(game, sequence[0] + " first", actor=representative)
                        for actor in sequence:
                            self.assert_actor(game, actor)
                            source = self.fx.card(game, "Leyline of Sanctity", actor)
                            self.fx.action(game, "Begin with Leyline of Sanctity", actor=actor)
                            self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                            self.assertEqual(list("ABCD"), list(game.state.turn_order))
                    self.assertTrue(game.state.started)
                    self.fx.replay(game, load=True)

    def test_empty_hands_pass_privately_and_resume_from_rotated_start(self):
        game = self.game({}, first="B")
        self.assert_actor(game, "B")
        self.fx.action(game, "D first", actor="B")
        self.finish(game, "D")
        game = self.fx.replay(game, load=True)
        self.finish(game, "B")
        self.assert_actor(game, "C")
        self.fx.action(game, "A first", actor="C")
        self.finish(game, "A")
        self.finish(game, "C")
        self.assertTrue(game.state.started)
        self.assertEqual(list("BCDA"), list(game.state.turn_order))
        self.fx.replay(game, load=True)

    def test_private_order_rejects_intrusion_and_stale_selection_atomically(self):
        game = self.game({"C": ["Sphinx of Foresight", "Leyline of Sanctity"]})
        private = self.fx.card(game, "Leyline of Sanctity", "C")
        prompt = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual(["first:A", "first:C"], [o["id"] for o in prompt["options"]])
        self.assertNotIn(private.ref, json.dumps(prompt))
        for viewer in "BD":
            packet = game.packet("pilot:" + viewer, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn("Consult your teammate", json.dumps(packet))
            self.assertNotIn(private.ref, json.dumps(packet))
        self.fx.reject(game, "choose", "B", opening_action="first:C")
        self.fx.reject(game, "choose", "A", opening_action="first:B")
        self.fx.action(game, "C first", actor="A")
        self.fx.reject(game, "choose", "A", opening_action="first:C")
        used = self.fx.action(game, "Reveal Sphinx of Foresight", actor="C")
        self.fx.reject(game, "choose", "C", opening_action=used)
        self.fx.reject(game, "choose", "B", opening_action="finish")
        self.assert_actor(game, "C")
        self.assertEqual(1, len(game.state.delayed_triggers))
        game = self.fx.replay(game, load=True)
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.finish(game, "C")
        self.finish(game, "A")
        sphinx = self.fx.card(game, "Sphinx of Foresight", "C")
        self.assertEqual(set("ABCD"), set(sphinx.revealed_to))
        self.fx.action(game, "B first", actor="B")
        self.finish(game, "B")
        self.finish(game, "D")
        self.assertTrue(game.state.started)
        self.assertFalse(game.state.cards[sphinx.object_id].revealed_to)
        self.assertEqual("hand", game.state.cards[private.object_id].zone)

    def test_restore_rejects_interleaving_and_topology_drift(self):
        game = self.game({})
        order = OpeningOrder.read(game.state)
        self.assertEqual((("A", "C"), ("B", "D")), order.blocks)
        for invalid in ("ABCD", "BDAC", "CAD", "CBAD"):
            with self.subTest(invalid=invalid), self.assertRaises(GameRuleError):
                OpeningHandFrame(tuple(invalid), (), version=2).validate_state(game.engine)
        self.fx.action(game, "C first", actor="A")
        game.state.config.giant_teams.update(B="red", C="blue")
        self.fx.reject(game, "choose", "C", opening_action="finish")
        self.assert_actor(game, "C")
        game.state.config.giant_teams["D"] = "red"
        with self.assertRaises(GameRuleError):
            OpeningOrder.read(game.state)

    def test_an_unconsulted_team_cannot_be_preordered_in_a_saved_frame(self):
        game = self.game({"A": ["Leyline of Sanctity"]})
        opening = game.state.pending_decision.continuation["opening_order"]
        self.assertEqual(["A", "C", "B", "D"], opening["seats"])
        opening["seats"] = ["C", "A", "B", "D"]
        self.fx.reject(game, "choose", "A", opening_action="first:A")
        game.state.pending_decision.continuation["opening_order"]["seats"] = list("ACBD")
        self.fx.action(game, "A first", actor="A")
        raw = game.state.pending_decision.continuation["opening_hand"]
        raw["seats"] = list("ACDB")
        self.fx.reject(game, "choose", "A", opening_action="finish")
        self.assert_actor(game, "A")
        self.assertEqual("hand", self.fx.card(game, "Leyline of Sanctity").zone)

    def test_ordinary_opening_keeps_legacy_ref_choice_and_exact_seat_order(self):
        game = self.fx.session(103645, {"C": ["Leyline of Sanctity"]})
        self.fx.keep(game)
        self.assert_actor(game, "C")
        raw = game.state.pending_decision.continuation["opening_hand"]
        self.assertEqual(1, raw["schema_version"])
        self.assertEqual(list("ABCD"), raw["seats"])
        self.assertEqual(2, raw["index"])
        with self.assertRaises(GameRuleError):
            OpeningHandFrame(tuple("ACBD"), ()).validate_state(game.engine)
        card = self.fx.card(game, "Leyline of Sanctity", "C")
        self.fx.reject(game, "choose", "A", choices={"refs": [card.ref]})
        result = game.act("pilot:C", {"action_id": "choose", "choices": {"refs": [card.ref]}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
        self.assertTrue(game.state.started)
        self.fx.replay(game, load=True)

    def test_last_partner_can_place_and_reveal_before_the_next_order_prompt(self):
        for reveal_first in (True, False):
            with self.subTest(reveal_first=reveal_first):
                game = self.game({"C": ["Sphinx of Foresight", "Leyline of Sanctity"]})
                self.fx.action(game, "A first", actor="A")
                self.finish(game, "A")
                labels = ("Reveal Sphinx of Foresight", "Begin with Leyline of Sanctity")
                first, second = labels if reveal_first else labels[::-1]
                self.fx.action(game, first, actor="C")
                self.assert_actor(game, "C")
                self.fx.reject(game, "choose", "B", opening_action="first:D")
                game = self.fx.replay(game, load=True)
                self.fx.action(game, second, actor="C")
                self.assert_actor(game, "B")
                self.assertEqual({"opening_order"}, set(game.state.pending_decision.continuation))
                sphinx = self.fx.card(game, "Sphinx of Foresight", "C")
                self.assertEqual(set("ABCD"), set(sphinx.revealed_to))
                self.assertEqual(1, len(game.state.delayed_triggers))
                leyline = self.fx.card(game, "Leyline of Sanctity", "C", zone="battlefield")
                self.assertEqual("C", leyline.controller)
                self.fx.action(game, "D first", actor="B")
                self.finish(game, "D")
                self.finish(game, "B")
                self.assertTrue(game.state.started)
                self.assertFalse(game.state.cards[sphinx.object_id].revealed_to)
                self.fx.replay(game, load=True)

    def test_starting_pair_excludes_luck_and_nonstarter_resumes_private_exile(self):
        runtime = battlefield.OpeningHandBattlefieldRuntimeTests
        runtime.setUpClass()
        self.addCleanup(runtime.tearDownClass)
        fx = runtime()
        game = self.game({
            "A": ["Gemstone Caverns"],
            "C": ["Gemstone Caverns"],
            "D": ["Gemstone Caverns", "Leyline of Sanctity"],
        }, fixture=fx)
        fx._choose_opening_label(game, "A", "C first")
        for starter in "CA":
            self.assert_actor(game, starter)
            prompt = game.packet("pilot:" + starter, full=True)["decision"]["ctx"]
            self.assertEqual(["finish"], [option["id"] for option in prompt["options"]])
            fx._choose_opening_label(game, starter, "Finish opening actions")
        fx._choose_opening_label(game, "B", "D first")
        land = fx.card(game, "Gemstone Caverns", "D")
        exiled = fx.card(game, "Leyline of Sanctity", "D")
        fx._choose_opening_label(game, "D", "Begin with Gemstone Caverns")
        self.assert_actor(game, "D")
        self.assertEqual({"luck": 1}, game.state.cards[land.object_id].counters)
        self.assertEqual({"opening_luck_exile"}, set(game.state.pending_decision.continuation))
        for viewer in "AC":
            packet = game.packet("pilot:" + viewer, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(exiled.ref, json.dumps(packet))
        game = fx.replay(game, load=True)
        fx.reject(game, "choose", "B", refs=[exiled.ref])
        fx.choose(game, [exiled.ref], actor="D")
        self.assertEqual("exile", game.state.cards[exiled.object_id].zone)
        self.assert_actor(game, "B")
        fx._choose_opening_label(game, "B", "Finish opening actions")
        self.assertTrue(game.state.started)
        for starter in "AC":
            self.assertEqual("hand", fx.card(game, "Gemstone Caverns", starter).zone)
        fx.replay(game, load=True)
