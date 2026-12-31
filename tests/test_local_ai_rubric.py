"""Check the paired experiment and scoring independently of pilot strength."""
from collections import Counter
from copy import deepcopy
from types import SimpleNamespace
import unittest

from quorune.choice_forms import build_action_form
from scripts.local_ai_rubric import VARIATIONS, evaluate, questions, sample


class LocalAIRubricTests(unittest.TestCase):
    def test_each_situation_has_a_separate_objective_and_complete_issued_witnesses(self):
        original = list(questions())
        self.assertEqual(24, len({case.name for case in original}))
        for subset in (False, True):
            counts = Counter(case.band for case in original if case.held_out == subset)
            self.assertEqual(4, len(counts))
            self.assertEqual({2 if subset else 4}, set(counts.values()))
        for case in original:
            with self.subTest(case=case.name):
                self.assertLess(len(case.preferred), len(case.legal))
                actions = {row["id"]: row for row in case.decision["legal_actions"]}
                self.assertEqual(set(actions), {action for action, _ in case.legal})
                for action in actions.values():
                    raw = dict(action)
                    form = raw.pop("form", None)
                    self.assertEqual(form, build_action_form(
                        raw, decision_kind=case.decision["kind"], context=case.decision["ctx"],
                    ))
                    if form:
                        self.assertEqual(1, form["v"])
                for ident, answer in case.legal:
                    self.assertEqual("met" if (ident, answer) in case.preferred else "missed",
                                     case.grade(ident, answer))
                    action = actions[ident]
                    if action["action"] == "cast":
                        variants = action["form"]["variants"]
                        self.assertIn(answer["cost_option"], [o["value"] for o in variants["options"]])
                    if "target_schema" in action:
                        group, = action["target_schema"]["groups"]
                        target, = answer["targets"][group["id"]]
                        self.assertIn(target, group["legal_refs"])
                    for field in action.get("form", {}).get("fields", []):
                        if field["name"] not in answer:
                            self.assertFalse(field["required"])
                            continue
                        values = answer[field["name"]]
                        if field["control"] == "assignment_map":
                            domains = {row["value"]: {o["value"] for o in row["options"]} for row in field["rows"]}
                            for source, destination in values.items():
                                self.assertIn(destination, domains[source])
                        if field["control"] in {"refs", "select"}:
                            selected = values if field["control"] == "refs" else [values]
                            self.assertEqual(1, len(selected))
                            self.assertIn(selected[0], [o["value"] for o in field["options"]])

    def test_seat_rotation_and_menu_reversal_do_not_disclose_another_hand_or_the_answer(self):
        normal = list(questions())
        for shift, reverse in VARIATIONS:
            for before, case in zip(normal, questions(shift, reverse), strict=True):
                self.assertEqual(before.name, case.name)
                self.assertEqual(before.objective, case.objective)
                self.assertEqual(len(before.legal), len(case.legal))
                self.assertEqual(len(before.preferred), len(case.preferred))
                decision = case.decision
                actor = decision["actor"]
                self.assertEqual("AB"[shift], actor)
                self.assertEqual("pilot:" + actor, case.observation["principal"])
                self.assertNotIn("preferred", decision)
                self.assertNotIn("objective", case.observation)
                for seat, state in case.observation["state"]["players"].items():
                    self.assertEqual(seat == actor, "hand" in state)
                    self.assertNotIn("library", state)
                if reverse and not shift:
                    self.assertEqual(before.observation, case.observation)
                    self.assertEqual([a["id"] for a in reversed(before.decision["legal_actions"])],
                                     [a["id"] for a in decision["legal_actions"]])

    def test_equivalent_choices_are_successful_and_bad_tactics_are_not_invalid_responses(self):
        cases = {case.name: case for case in questions()}
        for name in ("measured_attack", "surplus"):
            self.assertGreater(len(cases[name].preferred), 1)
            for action, answer in cases[name].preferred:
                self.assertEqual("met", cases[name].grade(action, answer))
        case = cases["finish"]
        action, result = case.preferred[0]
        self.assertEqual("met", case.grade(action, {"targets": result["targets"]["target_0"]}))
        self.assertEqual("missed", case.grade("pass", {}))
        self.assertEqual("invalid", case.grade(action, {"targets": ["unissued"]}))
        self.assertEqual("invalid", case.grade("unknown", {}))

    def test_failed_requests_are_retained_and_pilots_do_not_share_mutated_inputs(self):
        class BrokenPilot:
            def __init__(self, *, difficulty):
                self.level = difficulty

            def decide(self, observation, decision, memory):
                observation.clear()
                decision.clear()
                if self.level == 1:
                    raise ValueError("Injected failure")
                return SimpleNamespace(action_id="unissued", choices={})

        case = next(iter(questions()))
        before = deepcopy(case)
        self.assertEqual("error", sample(case, BrokenPilot(difficulty=1), 0, False)["grade"])
        self.assertEqual(before, case)
        report = evaluate(BrokenPilot, [1, 2])
        for level, field in ((1, "errors"), (2, "invalid")):
            total = report["levels"][level]["total"]
            self.assertEqual(16, total["situations"])
            self.assertEqual(64, total["requests"])
            self.assertEqual(64, total[field])
            self.assertEqual(0, total["met"])
            self.assertEqual(0, total["missed"])
            self.assertNotIn("held-out", report["levels"][level]["by_split"])

    def test_each_local_level_completes_the_development_controls(self):
        from quorune.local_ai_next import NextPilot
        from scripts.local_ai_rubric import pilot_for_level

        self.assertIsInstance(pilot_for_level(difficulty=5), NextPilot)
        self.assertNotIsInstance(pilot_for_level(difficulty=4), NextPilot)
        with self.assertRaises(ValueError):
            pilot_for_level(difficulty=0)
        report = evaluate(pilot_for_level, range(1, 6))
        for level, row in report["levels"].items():
            with self.subTest(level=level):
                self.assertEqual([], [r for r in row["rows"] if r["grade"] in {"error", "invalid"}])
