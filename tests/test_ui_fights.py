"""Assign the original Beasts from Ezuri's Predation through the pilot service."""

from contextlib import ExitStack
import unittest

import test_simultaneous_creature_self_damage as native
from quorune import CommandEnvelope, GameService, PROTOCOL_VERSION
from quorune.record import authoritative_state_hash


def build_fights_scene(stack):
    class FightFixture(native.CreatedTokenFightNativeTests):
        pass

    FightFixture.setUpClass()
    stack.callback(FightFixture.tearDownClass)
    fixture = FightFixture()
    game = fixture.session(7011401)
    fixture.add(game.engine, "Parallel Lives", ref="predation-doubler")
    fixture.add(game.engine, "Vampire Nighthawk", seat="B", ref="predation-lifelink")
    fixture.add(game.engine, "Generic Bound Body", seat="C", ref="predation-other")
    fixture.start(game)
    fixture.assertEqual("choice.apnap", fixture.resolve(game).kind)
    return game


class FightPairServiceTests(unittest.TestCase):
    def test_only_original_fighters_and_distinct_opponents(self):
        game = build_fights_scene(self.enterContext(ExitStack()))
        service = GameService(game)
        packet = service.observe("pilot:A", full=True)
        decision = packet["decision"]
        self.assertEqual("choice.apnap", decision["kind"])
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertIsNone(service.observe(viewer, full=True)["decision"])

        fighters = decision["ctx"]["fighters"]
        opponents = decision["ctx"]["opponents"]
        self.assertCountEqual(["predation-lifelink", "predation-other"], opponents)
        beasts = native.CreatedTokenFightNativeTests.beasts(game)
        extras = [card.ref for card in beasts if card.ref not in fighters]
        self.assertEqual(2, len(extras))
        action, = decision["legal_actions"]
        self.assertEqual({
            "field": "fight_pairs", "shape": "object_map", "legal_refs": fighters,
            "required": 2, "legal_values": opponents,
        }, action["choice_schema"])
        field, = action["form"]["fields"]
        self.assertEqual(("fight_pairs", "object_map", fighters, 2),
                         (field["name"], field["control"], field["keys"], field["minimum"]))
        self.assertEqual(2, field["maximum"])
        self.assertIs(field["distinct_options"], True)
        self.assertEqual(opponents, [option["value"] for option in field["options"]])

        def envelope(index, pairs):
            return CommandEnvelope.from_mapping({
                "protocol_version": PROTOCOL_VERSION, "game_id": game.state.game_id,
                "command_id": f"fight-{index}", "decision_id": decision["id"],
                "capability": decision["cap"], "action_id": action["id"],
                "expected_view_revision": packet["view_revision"], "choices": {"fight_pairs": pairs},
            })

        first, second = fighters
        left, right = opponents
        valid = {first: right, second: left}
        before = authoritative_state_hash(game.state)
        for index, pairs in enumerate((
            {first: left}, {first: left, second: left}, {first: left, second: first},
            {extras[0]: left, second: right}, {**valid, extras[0]: left},
        )):
            with self.subTest(pairs=pairs):
                rejected = service.command(envelope(index, pairs), principal="pilot:A")
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))

        command = envelope("complete", valid)
        result = service.command(command, principal="pilot:A")
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(game.state.stack)
        remaining = {card.ref for card in native.CreatedTokenFightNativeTests.beasts(game)}
        self.assertEqual({*extras, first}, remaining)
        players = service.observe("pilot:A", full=True)["state"]["players"]
        self.assertEqual([], players["B"]["bf"])
        self.assertEqual(["predation-lifelink"], [card["id"] for card in players["B"]["gy"]])
        self.assertEqual([], players["C"]["gy"])
        body, = players["C"]["bf"]
        self.assertEqual(("predation-other", 2, 6, 4), (body["id"], body["p"], body["q"], body["dmg"]))
        retry = service.command(command, principal="pilot:A")
        self.assertTrue(retry.ok and retry.replayed)
        self.assertEqual(result.event_ids, retry.event_ids)
