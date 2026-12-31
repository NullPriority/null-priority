"""Private-ledger behavior exercised with synthetic records only."""
import json
from pathlib import Path
import tempfile
import unittest

from campaign_view import monitor, role_packet, usage_summary


class LedgerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "phase.jsonl"
        self.path.touch()

    def add(self, phase, **fields):
        with self.path.open("ab") as stream:
            stream.write(json.dumps(dict(phase=phase, **fields)).encode() + b"\r\n")

    def test_cursor_rejects_changed_prefix_truncated_tail_and_scope(self):
        self.add("queued", wave_id="a", oracle_ids=["one"], note="private" * 50000)
        first = monitor(self.path)
        self.assertNotIn("private", json.dumps(first))
        cursor = first["cursor"]
        self.assertEqual(cursor["offset"], self.path.stat().st_size)
        unchanged = monitor(self.path, cursor=cursor)
        self.assertFalse(unchanged["wake"])
        self.assertFalse(unchanged["changed"])
        self.assertEqual(unchanged["delta"], {})
        with self.assertRaises(ValueError):
            monitor(self.path, cursor=cursor, wave_id="a")
        original = self.path.read_bytes()
        for corrupt in (original.replace(b"one", b"two"), original[:-1], b"",
                        original + b'{"phase":"test"}', original + b'{"phase":"x","phase":"y"}\n'):
            self.path.write_bytes(corrupt)
            with self.assertRaises(ValueError):
                monitor(self.path, cursor=cursor)

    def test_polls_only_wake_for_work_or_deadline(self):
        self.add("reserved", execution_id="j")
        first = monitor(self.path)
        self.add("usage", response_id="r", usage={"input_tokens": 4})
        second = monitor(self.path, cursor=first["cursor"])
        self.assertFalse(second["wake"])
        self.assertEqual(second["status"]["jobs"], {"reserved": 1})
        self.add("verification_end", execution_id="j", code=1)
        third = monitor(self.path, cursor=second["cursor"])
        self.assertTrue(third["wake"])
        self.assertEqual(third["status"]["failures"], {"verification": 1})
        due = monitor(self.path, cursor=third["cursor"], now=10, deadline=9)
        self.assertEqual(due["reasons"], ["deadline"])
        self.assertFalse(monitor(self.path, cursor=due["cursor"], now=11, deadline=9)["wake"])

    def test_status_does_not_promote_publication_or_confuse_ci_revisions(self):
        self.add("reconciled", cohort_complete_current_target=True, local_only_ids=["a"])
        self.add("published", oracle_ids=["a"], commit="pin", hosted_run="run")
        self.add("ci_verified", oracle_ids=["a"], commit="other", hosted_run="run",
                 success=True, proof="a"*64)
        result = monitor(self.path)["status"]
        self.assertEqual((1, 0, None), (result["local_only"], result["ci_backed"], result["net"]))
        self.add("ci_verified", oracle_ids=["a"], commit="pin", hosted_run="run",
                 success=True, proof="a"*64)
        self.add("accepted", oracle_ids=["a", "a"])
        self.add("invalidated", oracle_ids=["old"])
        view = monitor(self.path, baseline=["old"])["status"]
        self.assertEqual((1, 1, 1, 0), (view["ci_backed"], view["gains"], view["regressions"], view["net"]))

    def test_live_controller_fields_are_bounded_and_separate(self):
        snap = dict(holds=["pause", "repair"], jobs=[dict(job_id="j", state="active",
                    secret="hidden")], candidate={"commit": "head"}, next_actions=["check"])
        result = monitor(self.path, snapshot=snap, max_items=1)
        self.assertNotIn("hidden", json.dumps(result))
        self.assertEqual(result["status"]["live"]["holds"]["items"], ["pause"])
        self.assertEqual(result["status"]["live"]["holds"]["count"], 2)
        snap["holds"].pop()
        self.assertEqual(monitor(self.path, snapshot=snap, cursor=result["cursor"],
                                 max_items=1)["reasons"], ["holds"])


class UsageAndPacketTests(unittest.TestCase):
    def test_duplicate_response_subsets_conflicts_and_coverage(self):
        row = dict(response_id="r", observed_at="2026-01-01T00:00:00Z", usage={
            "input_tokens": 9, "cached_input_tokens": 5, "output_tokens": 3,
            "reasoning_output_tokens": 2})
        other = dict(response_id="s", usage={"input_tokens": 6,
            "input_tokens_details": {"cached_tokens": 3}, "output_tokens": 2})
        report = usage_summary([row, row, other, {}], net=0)
        self.assertEqual((7, 8, 5, 20), tuple(report[k] for k in (
            "uncached_input_tokens", "cached_input_tokens", "output_tokens", "total_tokens")))
        self.assertEqual((2, 1, 1), (report["responses"], report["duplicates"],
                                     report["missing_response_ids"]))
        self.assertIsNone(report["tokens_per_net_gain"])
        self.assertIsNone(usage_summary([dict(response_id="r", usage={"input_tokens": 9})])[
            "uncached_input_tokens"])
        for change in ({"cached_input_tokens": 10}, {"output_tokens": -1},
                       {"reasoning_output_tokens": 4}, {"input_tokens": True}, {"total_tokens": 16}):
            with self.assertRaises(ValueError):
                usage_summary([dict(row, usage={**row["usage"], **change})])
        with self.assertRaisesRegex(ValueError, "conflicting"):
            usage_summary([row, dict(other, response_id="r")])

    def test_packet_overruns_soft_limit_without_losing_coverage(self):
        contract = dict(source="pin", claims=["path"], included_ids=["a", "b"])
        cards = [dict(oracle_id=k, faces=["front"*2000, "back"], rulings=["r"],
                      material_clauses=["x","y"], required_tests=["one", "two"]) for k in ("a","b")]
        evidence = [{"path":"proof.json", "sha256":"a"*64}]
        packet = role_packet("certifier", contract, cards, evidence=evidence,
                             findings=["extra"], max_chars=60)
        self.assertEqual(packet["cards"], cards)
        self.assertEqual(packet["evidence"], evidence)
        self.assertTrue(packet["budget_exceeded"])
        self.assertEqual(packet["omitted_findings"], 1)
        with self.assertRaises(ValueError):
            role_packet("reviewer", contract, cards[:1], evidence=evidence)
        with self.assertRaises(ValueError):
            role_packet("author", dict(contract, assigned_ids=["a","b"]), cards,
                        evidence=[dict(evidence[0], path="../outside")])
