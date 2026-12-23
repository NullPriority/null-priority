"""Production offers, hidden choices and committed effects for tap activations."""
from __future__ import annotations

import scenario_protocol_fixture as scenario
from copy import deepcopy
from dataclasses import replace
import json
import unittest

from common import (
    assert_fixture_replays, find_fixture_card, load_assets, make_rules_fixture_session,
    pass_current, pass_fixture_stack, set_fixture_turn,
)
from quorune.record import authoritative_state_hash, checkpoint_envelope
from native_database_fixture import native_database_teardown

REVEAL = "B'Elanna Torres, Scrapper"
CAST = "Cmdr. Troi, Outgoing Empath"
COUNTERS = "Guinan, Ancient Advisor"


class ConditionalActivationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.first, cls.second = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def game(self, name, *, allies=0):
        first, second = deepcopy(self.first), deepcopy(self.second)
        for deck, names in ((first, (name, "Sol Ring", "Grizzly Bears", "Runeclaw Bear")),
                            (second, ("Lightning Bolt", "Grizzly Bears"))):
            entries = [e for e in deck.entries if e.board == "mainboard"]
            for entry, replacement in zip(entries, names):
                entry.name = replacement
        game = make_rules_fixture_session(self.db, first, second, seed=193276, players=3)
        engine, state = game.engine, game.state
        set_fixture_turn(engine, 3)
        source = find_fixture_card(engine, "A", name)
        engine.move_card(source.object_id, "battlefield", controller="A", tapped=False, log=False)
        state.players["A"].turns_begun = 2
        source.acquired_control_turn_count = 1
        source.entered_battlefield_turn_sequence = 2
        state.players["A"].mana_pool["C"] = 2
        if name == REVEAL:
            ring = find_fixture_card(engine, "A", "Sol Ring")
            if ring.zone == "library":
                engine.move_card(ring.object_id, "hand", log=False)
            engine.move_card(ring.object_id, "library", position="top", log=False)
            ring.known_to = ring.revealed_to = list(engine.seats)
        if name == CAST:
            bolt = find_fixture_card(engine, "B", "Lightning Bolt")
            if bolt.zone != "hand":
                engine.move_card(bolt.object_id, "hand", log=False)
        if name == COUNTERS:
            for owner, creature in [("B", "Grizzly Bears"), ("A", "Grizzly Bears"),
                                    ("A", "Runeclaw Bear")][:allies + 1]:
                card = find_fixture_card(engine, owner, creature)
                engine.move_card(card.object_id, "battlefield", controller=owner, log=False)
        state.started = True
        state.active_player = "B" if name == CAST else "A"
        state.phase, state.step = "precombat_main", "main"
        engine._grant_priority("A")
        engine.pump()
        game.initial_checkpoint = checkpoint_envelope(state)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        line = 1 if name == COUNTERS else 2
        action_id = f"activate:{source.ref}:ab{line}"
        self.assertIn(action_id, [a["id"] for a in actions])
        action = next(a for a in actions if a["id"] == action_id)
        command = {"action_id": action_id}
        if name == CAST:
            self.assertEqual(["B"], action["target_schema"]["legal_refs"])
            before = authoritative_state_hash(state)
            denied = scenario.rejected_action_without_message(self, game.act, "pilot:A", {**command, "targets": ["C"]})
            self.assertEqual(before, authoritative_state_hash(game.state))
            command["targets"] = ["B"]
        self.act(game, "A", **command)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        return game, source.object_id

    def act(self, game, seat, **command):
        result = scenario.accepted_action(self, game.act, f"pilot:{seat}", command)

    def choice(self, game, seat):
        for _ in range(8):
            if game.state.pending_decision.kind == "semantic.choice":
                self.assertEqual([f"pilot:{seat}"], list(game.pending_principals()))
                return game.state.pending_decision.payload_by_actor[seat]["legal_actions"][0]["choice_schema"]
            pass_current(game)
        self.fail("Expected a resolving choice")

    def test_surveil_decline_visible_artifact_or_draw(self):
        for reveal in (False, True):
            with self.subTest(reveal=reveal):
                game, source_id = self.game(REVEAL)
                self.choice(game, "A")
                library = game.state.players["A"].zones["library"]
                ring_id, other = library[-1], library[-2]
                hand = len(game.state.players["A"].zones["hand"])
                self.act(game, "A", action_id="choose", cards={
                    "top": [game.state.cards[ring_id].ref], "graveyard": [game.state.cards[other].ref]})
                self.choice(game, "A")
                self.act(game, "A", action_id="choose", choice="reveal" if reveal else "decline")
                self.assertEqual("graveyard", game.state.cards[other].zone)
                self.assertEqual("hand" if reveal else "library", game.state.cards[ring_id].zone)
                self.assertEqual(hand + int(reveal), len(game.state.players["A"].zones["hand"]))
                self.assertEqual(0 if reveal else 2, game.state.cards[source_id].counters.get("+1/+1", 0))
                assert_fixture_replays(self, game, self.db, "surveil-reveal")

    def test_only_active_opponent_can_cast_or_decline(self):
        game, _ = self.game(CAST)
        hand = len(game.state.players["A"].zones["hand"])
        schema = self.choice(game, "B")
        self.assertIn("cast", schema["legal_values"])
        self.assertNotIn("cast_options", json.dumps(game.packet("pilot:C", full=True).get("decision")))
        before = authoritative_state_hash(game.state)
        stale = game.act("pilot:B", {"action_id": "choose", "choice": "cast",
                                     "cast": {"cost_option": "expired"}})
        self.assertFalse(stale.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.act(game, "B", action_id="choose", choice="decline")
        self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
        self.assertFalse(game.state.stack)
        assert_fixture_replays(self, game, self.db, "decline-hand-spell")

    def test_replacement_identity_preserves_exact_cast_response(self):
        from quorune.replacement.immutable import FrozenMap
        from quorune.semantic_choices.intent_replacement import (
            semantic_intent_identity, validate_semantic_intent_identity, with_replacement_selections,
        )
        from quorune.semantic_choices.model import SemanticChoiceError
        from quorune.semantic_runtime.conditional_activations import HandCastIntent

        intent = HandCastIntent("B", "stack:1", "a" * 64,
                                FrozenMap({"card": "card:1", "targets": ["C"]}))
        kind, identity = semantic_intent_identity(intent)
        self.assertEqual(identity, validate_semantic_intent_identity(kind, identity))
        resumed = with_replacement_selections(intent, ("cost-replacement",))
        self.assertEqual((kind, identity), semantic_intent_identity(resumed))
        with self.assertRaises(SemanticChoiceError):
            validate_semantic_intent_identity(kind, {**identity, "options_fingerprint": ""})

    def test_free_cast_and_copy_with_new_targets(self):
        game, _ = self.game(CAST)
        from quorune.compiler.conditional_activations import is_closed_conditional_activation
        program = game.engine.semantics.get(game.state.stack[-1].semantic_key)
        self.assertTrue(is_closed_conditional_activation(program))
        self.assertFalse(is_closed_conditional_activation(replace(
            program, target_schema={**program.target_schema, "controller_relation": "any"})))
        self.assertFalse(is_closed_conditional_activation(replace(
            program, cost_schema={**program.cost_schema, "tap_source": False})))
        schema = self.choice(game, "B")
        bolt = find_fixture_card(game.engine, "B", "Lightning Bolt")
        option = next(row for row in schema["cast_options"] if row["card"] == bolt.ref)
        self.act(game, "B", action_id="choose", choice="cast",
                 cast={"card": bolt.ref, "cost_option": option["id"], "targets": ["A"]})
        self.choice(game, "A")
        self.act(game, "A", action_id="choose", targets=["B"])
        self.assertEqual([("B", ["A"]), ("A", ["B"])],
                         [(row.controller, row.targets) for row in game.state.stack])
        pass_fixture_stack(game)
        self.assertEqual([37, 37, 40], [game.state.players[s].life for s in "ABC"])
        assert_fixture_replays(self, game, self.db, "copy-hand-spell")

    def test_count_only_counters_placed_on_new_creatures(self):
        for allies in (1, 2):
            with self.subTest(allies=allies):
                game, source_id = self.game(COUNTERS, allies=allies)
                before = len(game.state.players["A"].zones["hand"])
                pass_fixture_stack(game)
                self.assertEqual(before + (allies == 2), len(game.state.players["A"].zones["hand"]))
                self.assertFalse(game.state.cards[source_id].counters)
                self.assertFalse(find_fixture_card(game.engine, "B", "Grizzly Bears").counters)
                for name in ("Grizzly Bears", "Runeclaw Bear")[:allies]:
                    self.assertEqual(1, find_fixture_card(game.engine, "A", name).counters["+1/+1"])
                assert_fixture_replays(self, game, self.db, "entered-this-turn")
