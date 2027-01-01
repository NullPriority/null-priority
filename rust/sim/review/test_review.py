"""A tiny synthetic actor view and negative controls. No game or model required."""

import contextlib
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

if __package__:
    from . import review
else:
    import review


def sample():
    policy = "bounded-combat-v7"
    header = dict(type="trial", format=2, catalog="demo", schema=6, actions=2,
                  observation=2, seed=17, first=1, budget=2, decks=["private deck", "other"],
                  policies=["bounded-combinations-v6", policy], evaluation="actor-coach-v1",
                  evaluation_role="shadow", privacy="private_actor_commands")
    # Offer 0 has the highest strategic score, but cannot be selected. Equal
    # score and tie key on 1/2 must retain the simulator's stable order.
    ranked = [
        dict(index=i, score=s, rank=rank, tie_break=key, status=status, reason="tested")
        for i, (s, rank, key, status) in enumerate([
            (25, 0, 4, "unselectable"), (0, 1, 2**64-1, "chosen"),
            (0, 2, 2**64-1, "untried"), (None, None, None, "excluded"),
        ])
    ]
    ranked[0]["priority"] = dict(total=25, reason="tested", base=15, benefit=13,
                                 mana_penalty=2, objects_penalty=1, source_penalty=0)
    trace = dict(version=1, chosen_index=1, quote_calls=1, details=[], offers=ranked)
    logits = [11, 0, 5, -10]
    shadow = dict(
        version="actor-coach-v1", logits=logits, seat_values=[0, 0],
        offers=[dict(index=i, logit=v, terms=[dict(reason="value", points=v)])
                for i, v in enumerate(logits)],
        seats=[dict(relative_index=i, points=0, value=0, eliminated=False, terms=[])
               for i in range(2)],
    )
    ids = [10, 4, 3, 5]
    kinds = ["Cast", "Pass", "Activate", "Concede"]
    context = dict(
        players=[dict(seat=i) for i in range(2)], seats_actor_first=[1, 0],
        offers=[dict(id=i, action=dict(kind=k.lower()), slots=[], source_name="private source")
                for i, k in zip(ids, kinds)],
    )
    cmd = dict(pilot=1, expected_revision=0, decision_id=1, offer_id=4,
               selection=dict(choices=[]))
    decision = dict(
        type="decision", index=0, turn=1, step="PrecombatMain", actor=1, revision=0,
        after=1, events=0, decision_id=1, policy=policy, chosen_index=1, offer_kinds=kinds,
        offer_ids=ids, command=cmd, policy_trace=trace, review=context, shadow=shadow,
        shadow_values_actor_first=[0, 0], shadow_logits=list(logits), replay_verified=True,
    )
    finish = dict(type="result", decisions=1, replay_verified=True,
                  stop="terminal", outcome={"winner": 1})
    return header, decision, finish


def legacy():
    h, r, end = sample()
    h.update(format=1, observation=1, actions=1, evaluation="cpu-reference-v1 (shadow only)")
    for k in ("offer_ids", "policy_trace", "shadow", "review", "policy", "replay_verified"):
        del r[k]
    return h, r, end


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.trace = Path(tmp.name) / "trial.jsonl"
        self.sheet = Path(tmp.name) / "private.csv"

    def write(self, rows):
        self.trace.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf8")

    def run_cli(self, *args, valid=True):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = review.main([str(self.trace), *map(str, args)])
        if not valid:
            self.assertEqual(status, 1)
            self.assertTrue(err.getvalue())
            self.assertFalse(out.getvalue())
            return
        self.assertEqual(status, 0, err.getvalue())
        return json.loads(out.getvalue())

    def test_actor_only_inspection_and_independent_assessments(self):
        self.write(sample())
        public = self.run_cli()
        self.assertTrue(public["issued_offer_ids_checked"])
        self.assertNotIn("private", json.dumps(public))
        total = public["total"]
        self.assertEqual(total["shadow_disagreement_status"], {"unselectable": 1})
        self.assertEqual(total["policy_fallbacks"], 1)
        self.assertEqual(total["tied_with_next_untried"], 1)
        self.assertIsNone(total["human_mean_0_to_4"])
        private = self.run_cli("--inspect", 0)
        self.assertEqual(private["offers"][0]["actor_view"]["source_name"], "private source")
        self.assertEqual(private["offers"][1]["offer_id"], 4)
        self.assertEqual(private["offers"][0]["heuristic"]["priority"]["total"], 25)
        self.assertEqual(private["offers"][0]["shadow_logit"], 11)
        self.run_cli("--inspect", 1, valid=False)

    def test_labels_visible_in_reviews_do_not_change_commands_or_worksheets(self):
        header, decision, end = sample()
        self.write((header, decision, end))
        original_bytes = self.trace.read_bytes()
        alias = review.deck_aliases(header["decks"])[header["decks"][decision["actor"]]]
        summary = self.run_cli()
        self.assertEqual(summary["by_deck"], {alias: summary["total"]})
        self.assertNotIn("private deck", json.dumps(summary))
        self.assertEqual(self.run_cli("--queue", 1)[0]["deck_alias"], alias)
        self.assertEqual(self.run_cli("--inspect", 0)["decision"]["deck_alias"], alias)
        self.run_cli("--export", self.sheet)
        with self.sheet.open(encoding="utf8", newline="") as stream:
            row = next(csv.DictReader(stream))
        self.assertEqual(row["deck_alias"], alias)
        # The trace digest and command identity still bind a legacy worksheet.
        row.pop("deck_alias")
        row["reviewer_grade"] = "3"
        with self.sheet.open("w", encoding="utf8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(row))
            writer.writeheader()
            writer.writerow(row)
        report = self.run_cli("--grades", self.sheet)
        self.assertEqual(report["by_deck"][alias]["human_graded"], 1)
        self.assertEqual(original_bytes, self.trace.read_bytes())

    def test_v1_never_infers_policy_reason_or_offer_id(self):
        self.write(legacy())
        public = self.run_cli()
        self.assertFalse(public["issued_offer_ids_checked"])
        self.assertNotIn("policy_fallbacks", public["total"])
        self.assertNotIn("heuristic", self.run_cli("--inspect", 0)["offers"][0])

    def test_queue_prioritizes_diversity_and_skips_completed_rows(self):
        h, r, _ = sample()
        first = review.project(h, r)
        rows = [first, dict(first, index=1), dict(first, index=2, selected="Activate")]
        self.assertEqual([x["index"] for x in review.queue(rows, {}, 3)], [0, 2, 1])
        short = review.queue(rows, {0: ("uncertain", "")}, 1)
        self.assertEqual(short[0]["index"], 1)
        self.assertIn("higher_rank_unselectable", short[0]["flags"])
        self.write(sample())
        self.run_cli("--queue", 0, valid=False)

    def test_draw_and_budget_are_separate(self):
        h, r, end = sample()
        end.update(outcome="draw")
        self.write((h, r, end))
        self.assertEqual(self.run_cli()["stop"], "terminal")
        h.update(budget=1)
        end.update(stop="budget", outcome=None)
        self.write((h, r, end))
        self.assertEqual(self.run_cli()["stop"], "budget")
        h.update(budget=2)
        self.write((h, r, end))
        self.run_cli(valid=False)

    def test_tied_shadow_maximum_is_agreement(self):
        h, r, end = legacy()
        r["shadow_logits"][1] = 11
        self.write((h, r, end))
        self.assertEqual(self.run_cli()["total"]["shadow_disagreements"], 0)

    def test_fail_closed_before_any_export(self):
        h, r, end = sample()
        for rows in [(), (h,), (h, r), (h, dict(type="fault")), (h, r, end, end),
                     (h, r, dict(end, outcome=None)), (h, r, dict(end, replay_verified=False)),
                     (h, r, dict(end, outcome={"winner": 2})), (h, r, dict(end, decisions=2))]:
            self.write(rows)
            self.run_cli("--export", self.sheet, valid=False)
            self.assertFalse(self.sheet.exists())

    def test_trailing_fault_and_benchmark_are_never_decision_records(self):
        h, r, end = sample()
        for rows in [(dict(h, type="benchmark"), r, end), (h, r, end, dict(type="fault"))]:
            self.write(rows)
            self.run_cli("--inspect", 0, valid=False)
        self.trace.write_text('{"type":"trial","type":"result"}', encoding="utf8")
        self.run_cli(valid=False)

    def test_submitted_slots_match_private_actor_choices(self):
        h, r, end = sample()
        value = {"kind": "target", "target": {"kind": "player", "seat": 0}}
        r["offer_kinds"][1] = "Activate"
        offer = r["review"]["offers"][1]
        offer["action"]["kind"] = "activate"
        slot = dict(id="target", selected=[dict(value=value)], options=[dict(value=value)])
        offer["slots"] = [slot]
        r["command"]["selection"]["choices"] = [dict(slot="target", values=[value])]
        self.write((h, r, end))
        self.assertEqual(self.run_cli()["total"]["with_slot_choices"], 1)
        self.assertEqual(self.run_cli("--inspect", 0)["offers"][1]["actor_view"], offer)
        slot["selected"] = []
        self.write((h, r, end))
        self.run_cli(valid=False)

    def test_trace_cannot_claim_a_different_scored_choice(self):
        header, row, result = sample()
        choice = dict(kind="number", value=1)
        row["review"]["offers"][1]["slots"] = [
            dict(id="test", options=[dict(value=choice)], selected=[dict(value=choice)])
        ]
        row["command"]["selection"]["choices"] = [dict(slot="test", values=[choice])]
        detail = dict(slot=0, candidate=0, stage="target", score=9, reason="preferred", selected=True)
        row["policy_trace"]["details"] = [detail]
        self.write([header, row, result])
        self.run_cli()
        for change in [dict(candidate=1), dict(slot=1), dict(selected=False)]:
            row["policy_trace"]["details"] = [{**detail, **change}]
            self.write([header, row, result])
            self.run_cli(valid=False)

    def test_identity_evidence_and_policy_order_tampering(self):
        for mutate in [
            lambda r: r.update(chosen_index=True),
            lambda r: r.update(replay_verified=False),
            lambda r: r.update(policy="bounded-aggro-v1"),
            lambda r: r.update(revision=7, after=8),
            lambda r: r["command"].update(offer_id=1),
            lambda r: r["command"].update(pilot=0),
            lambda r: r["command"].update(decision_id=2),
            lambda r: r["offer_ids"].__setitem__(3, 4),
            lambda r: r["policy_trace"]["offers"][2].update(status="unselectable"),
            lambda r: r["policy_trace"]["offers"][0].update(tie_break=-1),
            lambda r: r["policy_trace"]["offers"][0]["priority"].update(base=1),
            lambda r: r["policy_trace"]["offers"][1].update(tie_break=0),
            lambda r: r["policy_trace"]["offers"][3].update(rank=3),
            lambda r: r["policy_trace"].update(chosen_index=2),
            lambda r: r["shadow_logits"].__setitem__(0, float("nan")),
            lambda r: r["shadow"]["offers"][0]["terms"][0].update(points=0),
            lambda r: r["shadow"]["seats"][0].update(value=1),
            lambda r: r["review"].update(seats_actor_first=[0, 1]),
            lambda r: r["review"]["offers"][2].update(id=1),
        ]:
            with self.subTest(mutate=mutate.__code__.co_firstlineno):
                h, r, end = sample()
                mutate(r)
                self.write((h, r, end))
                self.run_cli(valid=False)

    def test_csv_bound_to_input_and_explicit_grades(self):
        self.write(sample())
        self.run_cli("--export", self.sheet)
        self.run_cli("--export", self.sheet, valid=False)
        with self.sheet.open(encoding="utf8", newline="") as stream:
            row = next(csv.DictReader(stream))
        row.update(reviewer_grade="1", tag="combat", alternative="2", review_note="private note")

        def replace(*records):
            with self.sheet.open("w", encoding="utf8", newline="") as stream:
                w = csv.DictWriter(stream, fieldnames=list(row))
                w.writeheader()
                w.writerows(records)

        replace(row)
        report = self.run_cli("--grades", self.sheet)
        self.assertNotIn("private note", json.dumps(report))
        self.assertEqual(report["total"]["human_mean_0_to_4"], 1)
        self.assertEqual(report["total"]["review_tags"], {"combat": 1})
        self.assertEqual(self.run_cli("--grades", self.sheet, "--queue", 3), [])
        replace(dict(row, reviewer_grade="uncertain", alternative=""))
        self.assertIsNone(self.run_cli("--grades", self.sheet)["total"]["human_mean_0_to_4"])
        for bad in ["7", "-1", "unknown"]:
            replace(dict(row, reviewer_grade=bad))
            self.run_cli("--grades", self.sheet, valid=False)
        replace(dict(row, deck_alias="Wrong Deck"))
        self.run_cli("--grades", self.sheet, valid=False)
        replace(row, row)
        self.run_cli("--grades", self.sheet, valid=False)
        replace(dict(row, alternative="1"))
        self.run_cli("--grades", self.sheet, valid=False)
        replace(row)
        h, r, end = sample()
        h["seed"] += 1
        self.write((h, r, end))
        self.run_cli("--grades", self.sheet, valid=False)


if __name__ == "__main__":
    unittest.main()
