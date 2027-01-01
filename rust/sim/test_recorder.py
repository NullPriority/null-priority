"""Opt-in full session regression for the release simulator and pinned pod.

The second child gets no stdout reader until the game has finished. Even a
slow writer must not monopolize the engine thread. Uses a real OS pipe.
"""
import json
import os
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor

from roster_cases import PACK, ROSTER, check_file
from pathlib import Path


@unittest.skipUnless(os.environ.get("NP_SIM_BIN") and os.environ.get("NP_SIM_ROSTER_PACK"),
                     "requires the local np-sim binary and reviewed roster pack")
class Recorder(unittest.TestCase):
    def setUp(self):
        pack = Path(os.environ["NP_SIM_ROSTER_PACK"])
        check_file(pack, PACK)
        self.command = [os.environ["NP_SIM_BIN"], str(pack), "101", "0", "4000",
                        "bounded-combat-v7", *ROSTER]
        self.env = {**os.environ, "NP_SIM_TIMING": "1"}

    def test_blocked_output_does_not_block_play(self):
        normal = subprocess.run(self.command, env=self.env, capture_output=True,
                                timeout=60, check=True)
        self.assertGreater(len(normal.stdout), 1 << 20)
        with ThreadPoolExecutor(max_workers=1) as pool, subprocess.Popen(
                self.command, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            try:
                play = json.loads(pool.submit(child.stderr.readline).result(timeout=30))
                self.assertEqual(play["type"], "play_finished")
                self.assertTrue(play["terminal"])
                recorded, tail = child.communicate(timeout=60)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
        self.assertEqual(child.returncode, 0)
        self.assertEqual(json.loads(tail)["type"], "verification_finished")
        self.assertEqual(normal.stdout, recorded)
        final = json.loads(recorded.splitlines()[-1])
        self.assertTrue(final["replay_verified"])
        self.assertEqual(play["decisions"], final["decisions"])

    def test_unrecorded_game_reproduces_the_recorded_winner(self):
        recorded = subprocess.run(self.command, timeout=60, check=True, capture_output=True)
        result = json.loads(recorded.stdout.splitlines()[-1])
        measured = subprocess.run([self.command[0], "measure", *self.command[1:]],
                                  timeout=60, check=True, capture_output=True)
        trial = json.loads(measured.stdout)
        self.assertFalse(trial["instrumented"])
        self.assertIsNone(trial["timing"])
        self.assertTrue(result["replay_verified"])
        for key in ("outcome", "stop", "decisions"):
            self.assertEqual(trial[key], result[key])

    def opening(self, seed, policy, *, actor=1, seats=4):
        command = self.command.copy()
        command[2], command[5] = str(seed), policy
        command = command[:6 + seats]
        run = subprocess.run(command, env={**self.env, "NP_SIM_REVIEW_POSITION": "1"},
                             capture_output=True, timeout=60, check=True)
        lines = run.stdout.splitlines()
        result = json.loads(lines[-1])
        self.assertTrue(result["replay_verified"])
        self.assertEqual(result["stop"], "terminal")
        return [r for r in map(json.loads, lines[1:12])
                if r.get("actor") == actor and "Mulligan" in r.get("offer_kinds", [])]

    def test_development_changes_only_the_free_multiplayer_redraw(self):
        reference = "bounded-curve-v15"
        candidate = "bounded-development-v16"
        for seed, actor, why in [(101, 0, "free_redraw_low_material"),
                                 (101, 3, "free_redraw_thin_curve"),
                                 (103, 2, "free_redraw_no_board")]:
            control = self.opening(seed, reference, actor=actor)[0]
            changed = self.opening(seed, candidate, actor=actor)[0]
            hand = lambda r: next(p["hand"] for p in r["review"]["position"]["players"]
                                  if p["seat"] == actor)
            self.assertEqual(hand(control), hand(changed))
            self.assertEqual(control["offer_kinds"][control["chosen_index"]], "Keep")
            self.assertEqual(changed["offer_kinds"][changed["chosen_index"]], "Mulligan")
            self.assertEqual(changed["policy_trace"]["offers"][changed["chosen_index"]]["reason"], why)
        old = self.opening(101, reference, actor=0, seats=2)
        new = self.opening(101, candidate, actor=0, seats=2)
        self.assertEqual([r["command"] for r in old], [r["command"] for r in new])
        self.assertTrue(old)

    def test_opening_curve_redraws_a_slow_two_land_hand(self):
        old = self.opening(136, "bounded-adaptive-v13")[0]
        new = self.opening(136, "bounded-curve-v15")[0]
        self.assertEqual(old["review"]["position"], new["review"]["position"])
        self.assertEqual(old["offer_kinds"][old["chosen_index"]], "Keep")
        self.assertEqual(new["offer_kinds"][new["chosen_index"]], "Mulligan")
        self.assertEqual(new["policy_trace"]["offers"][new["chosen_index"]]["reason"],
                         "no_early_development")
        hands = {p["seat"]: p["hand"] for p in new["review"]["position"]["players"]}
        self.assertEqual(sum("land" in c["types"] for c in hands[1]), 2)
        self.assertFalse(any(cards for seat, cards in hands.items() if seat != 1))

    def test_second_redraw_bottoms_one_excess_land(self):
        attempts = self.opening(157, "bounded-curve-v15")
        self.assertEqual([r["offer_kinds"][r["chosen_index"]] for r in attempts],
                         ["Mulligan", "Mulligan", "Keep"])
        hands = [next(p["hand"] for p in r["review"]["position"]["players"]
                      if p["seat"] == r["actor"]) for r in attempts]
        self.assertEqual([sum("land" in c["types"] for c in h) for h in hands], [1, 1, 5])
        choice, = attempts[-1]["command"]["selection"]["choices"]
        self.assertEqual(choice["slot"], "bottom")
        value, = choice["values"]
        self.assertIn(value["target"]["object"], [c["object"] for c in hands[-1]
                                                   if "land" in c["types"]])

    def test_four_seat_cleanup_discard_reaches_terminal(self):
        self.command[2:4] = ["104", "1"]
        run = subprocess.run(self.command, env=self.env, capture_output=True, timeout=60, check=True)
        records = [json.loads(line) for line in run.stdout.splitlines()]
        self.assertTrue(any(row.get("step") == "Cleanup" and any(
            slot["slot"] == "discard" for slot in row["command"]["selection"]["choices"]
        ) for row in records))
        self.assertEqual(records[-1]["stop"], "terminal")
        self.assertTrue(records[-1]["replay_verified"])


if __name__ == "__main__":
    unittest.main()
