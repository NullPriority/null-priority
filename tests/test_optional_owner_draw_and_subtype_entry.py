"""Exercise real Saga placement, private zone choice, movement and replay."""
import scenario_protocol_fixture as scenario
from copy import deepcopy
import json
import unittest

from common import (
    assert_fixture_replays, find_fixture_card, load_assets, make_rules_fixture_session,
    pass_current, pass_fixture_stack, prepare_fixture_main_phase,
)
from quorune.engine import TURN_STEPS
from quorune.record import authoritative_state_hash, checkpoint_envelope
from native_database_fixture import native_database_teardown


class OptionalOwnerDrawAndSubtypeEntryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.first, cls.second = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def game(self, *, spacecraft_zone):
        first, second = deepcopy(self.first), deepcopy(self.second)
        for deck, names in ((first, ("Unification", "U.S.S. Defiant, Mirror Migrant")),
                            (second, ("Grizzly Bears",))):
            entries = [row for row in deck.entries if row.board == "mainboard"]
            for row, name in zip(entries, names):
                row.name = name
        game = make_rules_fixture_session(self.db, first, second, seed=731930, players=3)
        engine = game.engine
        saga = find_fixture_card(engine, "A", "Unification")
        ship = find_fixture_card(engine, "A", "U.S.S. Defiant, Mirror Migrant")
        bear = find_fixture_card(engine, "B", "Grizzly Bears")
        for card, zone in ((saga, "hand"), (ship, spacecraft_zone)):
            if card.zone != zone:
                engine.move_card(card.object_id, zone, log=False)
        engine.move_card(bear.object_id, "battlefield", controller="C", log=False)
        game.state.players["A"].mana_pool.update(C=3, W=1, U=1)
        prepare_fixture_main_phase(game, "A")
        game.initial_checkpoint = checkpoint_envelope(game.state)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "cast:" + saga.ref, "pay": "auto"})
        self.until_decision(game, "semantic.target")
        return game, saga, ship, bear

    def until_decision(self, game, kind):
        for _ in range(12):
            if game.state.pending_decision.kind == kind:
                self.assertEqual(["pilot:A"], list(game.pending_principals()))
                return game.state.pending_decision.payload_by_actor["A"]
            pass_current(game)
        self.fail("Expected " + kind)

    def choose(self, game, **answer):
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", **answer})

    def chapter_two(self, game, saga, ship):
        engine = game.engine
        engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_passes = []
        game.state.phase_index = TURN_STEPS.index(("beginning", "draw"))
        game.state.phase, game.state.step = "beginning", "draw"
        engine._grant_priority("A")
        engine.pump()
        game.initial_checkpoint = checkpoint_envelope(game.state)
        game.commands.clear()
        game.decisions.clear()
        payload = self.until_decision(game, "semantic.choice")
        self.assertEqual(2, game.state.cards[saga.object_id].counters["lore"])
        self.assertEqual([ship.ref], list(payload["legal_actions"][0]["choice_schema"]["legal_refs"]))
        self.assertNotIn(ship.ref, json.dumps(game.packet("pilot:B", full=True).get("decision")))
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:B", {"action_id": "choose", "card": ship.ref})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.choose(game, card=ship.ref)
        current = game.state.cards[ship.object_id]
        self.assertEqual(("battlefield", "A"), (current.zone, current.controller))
        assert_fixture_replays(self, game, self.db, "optional-spacecraft-entry")

    def test_owner_draws_before_shuffle_and_graveyard_entry(self):
        game, saga, ship, bear = self.game(spacecraft_zone="graveyard")
        expected = game.state.players["B"].zones["library"][-2:]
        hands = {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABC"}
        self.choose(game, targets=[bear.ref])
        pass_fixture_stack(game)
        self.assertEqual("library", game.state.cards[bear.object_id].zone)
        self.assertTrue(set(expected) <= set(game.state.players["B"].zones["hand"]))
        for seat in "ABC":
            self.assertEqual(hands[seat] + (2 if seat == "B" else 0), len(game.state.players[seat].zones["hand"]))
        assert_fixture_replays(self, game, self.db, "target-owner-draw")
        self.chapter_two(game, saga, ship)

    def test_no_target_means_no_draw_and_private_hand_entry(self):
        game, saga, ship, bear = self.game(spacecraft_zone="hand")
        hands = {seat: tuple(game.state.players[seat].zones["hand"]) for seat in "ABC"}
        self.choose(game, targets=[])
        pass_fixture_stack(game)
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        self.assertEqual(hands, {seat: tuple(game.state.players[seat].zones["hand"]) for seat in "ABC"})
        self.chapter_two(game, saga, ship)
