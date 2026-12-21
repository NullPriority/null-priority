"""NP-FX-010. Delina offers another d20 only after the first copy enters."""

from contextlib import ExitStack
import unittest

import test_single_d20_draw as native
from quorune import CommandEnvelope, GameService, PROTOCOL_VERSION


def build_repeat_scene(stack, seed=706005):
    class Fixture(native.SingleD20DrawTests):
        pass

    stack.callback(Fixture.doClassCleanups)
    Fixture.setUpClass()
    fixture = Fixture()
    game, _, _ = fixture.delina_attack(seed)
    fixture.assertEqual("semantic.choice", fixture.resolve(game).kind)
    fixture.choose_delina_token_destination(game, "C")
    return game


class RepeatRollTests(unittest.TestCase):
    def test_repeat_or_stop(self):
        for answer, seed, face in (("apply", 706026, 20), ("decline", 706005, 15)):
            with self.subTest(answer=answer), ExitStack() as stack:
                game = build_repeat_scene(stack, seed)
                service = GameService(game)
                packet = service.observe("pilot:A", full=True)
                decision = packet["decision"]
                self.assertEqual("offer_optional_effect", decision["ctx"]["operation"])
                self.assertIsNone(service.observe("spectator", full=True)["decision"])
                action, = decision["legal_actions"]
                field, = action["form"]["fields"]
                self.assertEqual({"apply", "decline"}, {row["value"] for row in field["options"]})
                command = CommandEnvelope.from_mapping({
                    "protocol_version": PROTOCOL_VERSION, "game_id": game.state.game_id,
                    "command_id": f"repeat-{answer}", "decision_id": decision["id"],
                    "capability": decision["cap"], "action_id": action["id"],
                    "expected_view_revision": packet["view_revision"], "choices": {"choice": answer},
                })
                accepted = service.command(command, principal="pilot:A")
                self.assertTrue(accepted.ok, accepted.summary)
                retry = service.command(command, principal="pilot:A")
                self.assertTrue(retry.ok and retry.replayed)
                self.assertEqual(accepted.event_ids, retry.event_ids)
                rolls = [event.details["result"] for event in game.state.events if event.code == "die.roll"]
                self.assertEqual(2 if answer == "apply" else 1, len(rolls))
                self.assertEqual(face, rolls[0])
                self.assertEqual(1, sum(card.is_token and card.zone == "battlefield"
                                        for card in game.state.cards.values()))
                if answer == "apply":
                    next_choice = service.observe("pilot:A", full=True)["decision"]
                    self.assertEqual("choose_fixed_attacking_token_destinations", next_choice["ctx"]["operation"])

    def test_lower_band_stops_after_one_copy(self):
        for seed, face in ((706020, 1), (706006, 14)):
            with self.subTest(face=face), ExitStack() as stack:
                game = build_repeat_scene(stack, seed)
                packet = GameService(game).observe("pilot:A", full=True)
                self.assertNotEqual("semantic.choice", game.state.pending_decision.kind)
                self.assertNotEqual("offer_optional_effect", (packet.get("decision") or {}).get("ctx", {}).get("operation"))
                self.assertEqual([face], [event.details["result"] for event in game.state.events
                                          if event.code == "die.roll"])
                self.assertEqual(1, sum(card.is_token and card.zone == "battlefield"
                                        for card in game.state.cards.values()))
