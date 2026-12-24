"""NP-FX-011. Retain one of Wyll's dice before Night Shift can modify it."""

from contextlib import ExitStack
import unittest

import test_equipped_attack_die as native
from quorune import CommandEnvelope, GameService, PROTOCOL_VERSION
from quorune.record import authoritative_state_hash
from quorune.rules.night_shift_dice import CONTINUATION_CONTEXT, DieAdjustmentSelection


def build_ignored_scene(stack, samples=(17, 17)):
    class Fixture(native.NightShiftDiceTests):
        pass

    stack.callback(Fixture.doClassCleanups)
    Fixture.setUpClass()
    fixture = Fixture()
    if samples == (3, 17):
        game = fixture.session(706528)
        wyll = fixture.add(game.engine, native.WYLL, ref="NIGHT-SHIFT-WYLL")
        source = fixture.add(game.engine, "Night Shift of the Living Dead", ref="NIGHT-SHIFT")
        wave = fixture.add(game.engine, "Thunderwave", zone="hand", ref="NIGHT-SHIFT-WAVE")
        for card in (wyll, source, wave):
            fixture.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        fixture.prepare(game, mana={"C": 9, "R": 5})
        fixture.checkpoint(game)
        fixture.cast(game, "A", wave)
    else:
        game, *_ = fixture.scene(samples[0], retained_tie=True)
    fixture.assertEqual("semantic.choice", fixture.resolve(game).kind)
    return game


class IgnoredRollTests(unittest.TestCase):
    def rolls(self, service, principal):
        return [row for row in service.event_page(principal, after=0)["events"] if row["code"] == "die.roll"]

    def offer(self, service):
        for principal in ("pilot:A", "pilot:B", "spectator"):
            self.assertEqual([], self.rolls(service, principal))
            if principal != "pilot:A":
                self.assertIsNone(service.observe(principal, full=True)["decision"])
        packet = service.observe("pilot:A", full=True)
        decision = packet["decision"]
        self.assertEqual(("A", "choose_option"), (decision["actor"], decision["ctx"]["operation"]))
        return packet

    def choose(self, service, packet, choice, valid=True):
        decision = packet["decision"]
        action, = decision["legal_actions"]
        envelope = CommandEnvelope.from_mapping({
            "protocol_version": PROTOCOL_VERSION, "game_id": service.session.state.game_id,
            "command_id": "answer-" + choice.replace("+", "plus"), "decision_id": decision["id"],
            "capability": decision["cap"], "action_id": action["id"],
            "expected_view_revision": packet["view_revision"], "choices": {"choice": choice},
        })
        before = authoritative_state_hash(service.session.state)
        result = service.command(envelope, principal="pilot:A")
        self.assertEqual(valid, result.ok, result.summary)
        if not valid:
            self.assertEqual(before, authoritative_state_hash(service.session.state))
        else:
            retry = service.command(envelope, principal="pilot:A")
            self.assertTrue(retry.ok and retry.replayed)
            self.assertEqual(result.event_ids, retry.event_ids)

    def test_retention_precedes_adjustment_and_one_public_result(self):
        for samples, expected in (((17, 17), 18), ((3, 17), 17), ((20, 20), 21)):
            with self.subTest(samples=samples), ExitStack() as stack:
                game = build_ignored_scene(stack, samples)
                service = GameService(game)
                if samples[0] == samples[1]:
                    tie = self.offer(service)
                    ctx = tie["decision"]["ctx"]
                    self.assertIn(f"{samples[0]}, {samples[1]}", ctx["prompt"])
                    self.assertEqual(["die:1", "die:2"], [row["id"] for row in ctx["options"]])
                    self.choose(service, tie, "die:3", valid=False)
                    self.choose(service, tie, "die:2")
                packet = self.offer(service)
                self.assertIn(f"Retained die results: {samples[1]}.", packet["decision"]["ctx"]["prompt"])
                item, = game.state.stack
                receipt = DieAdjustmentSelection.from_dict(item.context[CONTINUATION_CONTEXT])
                self.assertEqual(samples, receipt.occurrence.samples)
                self.assertEqual((0,), receipt.occurrence.ignored_indices)
                self.choose(service, packet, "NIGHT-SHIFT:die:2:+1", valid=False)
                self.choose(service, packet, "decline" if expected == 17 else "NIGHT-SHIFT:die:1:+1")
                event, = self.rolls(service, "pilot:A")
                for viewer in ("pilot:B", "spectator"):
                    self.assertEqual([event], self.rolls(service, viewer))
                result = event["result_v1"]
                self.assertEqual(("die", 20, expected, "committed", "public"),
                                 tuple(result[key] for key in ("kind", "sides", "effective", "stage", "audience")))
                self.assertEqual(f"event:{event['id']}", result["group"])
                self.assertEqual(event["id"], result["event_id"])
                self.assertTrue({"samples", "ignored_indices", "instruction_key", "seed"}.isdisjoint(result))
                if expected == 17:
                    self.assertTrue({"natural", "modifier", "payment"}.isdisjoint(result))
                else:
                    self.assertEqual(samples[1], result["natural"])
                    self.assertEqual(1, result["modifier"])
                    self.assertEqual({"life_paid": 1, "delta": 1}, result["payment"])
