"""Synthetic owner orchestration witnesses; no application or native runtime."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager, redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
import json
import shutil
import sys
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from scripts import cloud_generated_artifacts as cloud
from scripts import finalize_generated as finalizer
from scripts import generated_owner_cache as owner_cache
from scripts.generated_artifacts import GeneratedArtifactInputGroups, GeneratorSpec
from scripts.generated_owner_cache import GeneratedOwnerCacheError
from scripts.tooling_io import write_json


def spec(name, dependencies=(), *, storage="artifact", outputs=None):
    return GeneratorSpec(id=name, depends_on=dependencies,
        outputs=outputs or (f"coverage/{name}.txt",),
        check=("producer.py", name, "--check"), write=("producer.py", name, "--write"),
        write_with_database=None, write_policy="automatic", input_paths=("source.txt",),
        implementation_inputs=("producer.py",), reuse_policy="safe", storage=storage)


class GeneratedExecutionTests(unittest.TestCase):
    @staticmethod
    def timings(root, operation="owner"):
        folder = root / "local/generated-owner-timing"
        rows = [json.loads(path.read_bytes()) for path in folder.glob("*.json")]
        return [row for row in rows if row["operation"] == operation]

    def test_phase_sidecar_links_validation_without_changing_receipt(self):
        with self.repository((spec("first"),)) as (root, _):
            result = cloud.run_owner("first", "local/stage/first", None)
            path = root / "local/stage/first" / cloud._RECEIPT_RELATIVE_ROOT / "owners/first.json"
            receipt = json.loads(path.read_bytes())
            row, = self.timings(root)
            self.assertEqual("success", row["status"])
            self.assertFalse(row["authoritative"])
            self.assertEqual(result["timing"]["execution_id"], row["execution_id"])
            self.assertEqual({"first": receipt["validation"]["execution_id"]}, row["validation_ids"])
            self.assertEqual(receipt["source_commit"], row["source_commit"])
            self.assertEqual(receipt["input_fingerprint"], row["input_fingerprint"])
            self.assertNotIn("timing", receipt)
            self.assertGreater(row["calls"]["identity"], 0)
            self.assertGreater(row["bytes"]["staged"], 0)

    def test_phase_sidecar_preserves_failures_interruptions_and_missing_termination(self):
        from scripts import generated_owner_timing as timing

        with self.repository((spec("first"),)) as (root, _):
            for status, error in (("failed", ValueError("private-token")), ("interrupted", KeyboardInterrupt())):
                with mock.patch.object(cloud, "_owner_identity", side_effect=error), self.assertRaises(
                    type(error),
                ) as caught:
                    cloud.run_owner("first", "local/stage/first", None)
                self.assertIs(error, caught.exception)
                row, = [row for row in self.timings(root) if row["status"] == status]
                self.assertNotIn("private-token", json.dumps(row))
                self.assertEqual(type(error).__name__, row["reason"])
            write = timing.write_json

            def lose_terminal(path, row, **kwargs):
                if row["status"] == "unknown":
                    write(path, row, **kwargs)
                else:
                    raise OSError("telemetry unavailable")

            with mock.patch.object(timing, "write_json", side_effect=lose_terminal):
                result = cloud.run_owner("first", "local/stage/first", None)
                with mock.patch.object(cloud, "_run", side_effect=ValueError("original")), self.assertRaisesRegex(
                    ValueError, "original",
                ):
                    cloud.run_owner("first", "local/stage/first", None)
            unknown = [row for row in self.timings(root) if row["status"] == "unknown"]
            self.assertEqual(2, len(unknown))
            self.assertIn(result["timing"]["execution_id"], {row["execution_id"] for row in unknown})
            self.assertTrue(all(row["finished_ns"] is None for row in unknown))
            self.assertTrue(all(row["wall_seconds"] is None for row in unknown))
            self.assertIsNone(timing._CURRENT.get())

    def test_phase_sidecar_tracks_deferred_and_interrupted_history_refresh(self):
        from scripts.generated_receipt_refresh import refresh_history_receipts

        with self.history_repository() as (root, owners, receipt, _, _):
            before = receipt.read_bytes()
            finalizer._run_local_owner(owners[2], None, {}, validate_only=False)
            with mock.patch.object(cloud, "_check_reused_owner", side_effect=KeyboardInterrupt()), self.assertRaises(
                KeyboardInterrupt,
            ):
                refresh_history_receipts(owners, root=root, database=None)
            self.assertEqual(before, receipt.read_bytes())
            self.assertEqual(("unrelated",), refresh_history_receipts(owners, root=root, database=None))
            self.assertEqual((), refresh_history_receipts(owners, root=root, database=None))
            rows = {row["status"]: row for row in self.timings(root, "history_refresh")}
            self.assertEqual({"success", "deferred", "interrupted"}, set(rows))
            self.assertEqual("history_owner_check", rows["interrupted"]["failure_phase"])
            success = rows["success"]
            self.assertEqual({"unrelated": json.loads(receipt.read_bytes())["validation"]["execution_id"]},
                             success["validation_ids"])
            self.assertGreaterEqual(success["wall_seconds"], success["phase_seconds"]["history_preflight"])
            self.assertEqual(1, success["calls"]["history_owner_check"])

    def test_phase_sidecar_records_dependencies_skipped_before_dispatch(self):
        owners = (spec("first"), spec("second"), spec("third", ("second",)))
        with self.repository(owners) as (root, _):
            result = finalizer.warm_cache(database=None, max_owners=1)
            rows = {row["owner"]: row for row in self.timings(root)}
            self.assertEqual({"second", "third"}, set(result["deferred"]))
            for owner in result["deferred"]:
                self.assertEqual("deferred", rows[owner]["status"])
            self.assertEqual("upstream_owner_deferred", rows["third"]["reason"])

    @contextmanager
    def repository(self, specs):
        with TemporaryDirectory() as raw, ExitStack() as patches:
            root = Path(raw) / "repository"
            root.mkdir()
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            for key, value in (("user.name", "Fixture"), ("user.email", "fixture@example.invalid"), ("core.autocrlf", "false")):
                subprocess.run(["git", "-C", str(root), "config", key, value], check=True)
            (root / ".gitignore").write_text("local/\ncoverage/\n", encoding="utf-8")
            (root / "source.txt").write_text("version one\n", encoding="utf-8")
            (root / "producer.py").write_text("# synthetic owner\n", encoding="utf-8")
            (root / "rules").mkdir()
            (root / "rules/manifest.json").write_text("{}\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "."], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-qm", "fixture"], check=True)
            groups = GeneratedArtifactInputGroups(groups=())
            for module in (cloud, finalizer):
                patches.enter_context(mock.patch.object(module, "ROOT", root))
                patches.enter_context(mock.patch.object(module, "load_manifest", return_value=specs))
            patches.enter_context(mock.patch.object(cloud, "_LOCAL_ROOT", root / "local"))
            patches.enter_context(mock.patch.object(cloud, "load_input_groups", return_value=groups))
            patches.enter_context(mock.patch.dict("os.environ", {"CLOUD_GENERATED_SOURCE_SHA": "", "GITHUB_SHA": "", "GITHUB_ACTIONS": "false"}))
            calls = []
            by_id = {item.id: item for item in specs}

            def run(label, command, *, environment=None):
                calls.append(label)
                owner = label.removeprefix("check:")
                item = by_id[owner]
                current = cloud.ROOT
                expected = (current / "source.txt").read_bytes()
                if label.startswith("check:"):
                    for relative in item.outputs:
                        if not (current / relative).is_file() or (current / relative).read_bytes() != expected:
                            raise cloud.CloudGeneratedArtifactError("Fixture output is stale")
                    return
                for relative in item.outputs:
                    output = current / relative
                    output.parent.mkdir(parents=True, exist_ok=True)
                    output.write_bytes(expected)
                if environment and "QUORUNE_SHARED_FRONTIER_PATH" in environment:
                    destination = Path(environment["QUORUNE_SHARED_FRONTIER_PATH"])
                    for relative in by_id["card-unlock-frontier"].outputs:
                        (destination / Path(relative).name).write_bytes(expected)

            patches.enter_context(mock.patch.object(cloud, "_run", side_effect=run))
            yield root, calls

    def test_local_finalizer_cold_then_warm_uses_same_owner_cache(self):
        owners = (spec("first"), spec("second", ("first",)))
        with self.repository(owners) as (root, calls):
            options = dict(database=None, include_manual=False, max_passes=3, root=root,
                           owner_runner=finalizer._run_local_owner)
            first = finalizer.write_until_stable(owners, **options)
            self.assertEqual(1, calls.count("first"))
            self.assertEqual(1, calls.count("second"))
            second = finalizer.write_until_stable(owners, **options)
            self.assertEqual(1, calls.count("first"))
            self.assertEqual(1, calls.count("second"))
            self.assertTrue(all(row["cache_hit"] for row in second.owner_results))
            self.assertEqual(set(cloud._owner_receipt_inventory(owners, required=True)), {"first", "second"})
            self.assertGreater(first.passes, 1)

    def test_matching_new_worktree_reuses_common_cache(self):
        owners = (spec("first"),)
        with self.repository(owners) as (root, calls):
            cloud.run_owner("first", "local/stage/first", None)
            linked = root.parent / "linked"
            subprocess.run(["git", "-C", str(root), "worktree", "add", "--detach", "-q", str(linked)], check=True)
            with mock.patch.object(cloud, "ROOT", linked), mock.patch.object(cloud, "_LOCAL_ROOT", linked / "local"):
                receipt = cloud.run_owner("first", "local/stage/first", None)
                self.assertTrue(receipt["cache_hit"])
                self.assertEqual((root / "source.txt").read_bytes(), (linked / "coverage/first.txt").read_bytes())
            self.assertEqual(1, calls.count("first"))

    def test_forced_recompute_rejects_corrupted_immutable_payload(self):
        with self.repository((spec("first"),)) as (_root, calls):
            receipt = cloud.run_owner("first", "local/stage/first", None)
            cached = Path(receipt["cache_path"]) / "coverage/first.txt"
            cached.write_bytes(b"corrupted")
            with self.assertRaisesRegex(GeneratedOwnerCacheError, "output is missing or corrupt"):
                cloud.run_owner("first", "local/stage/first", None, force_reason="Verify determinism")
            self.assertEqual(2, calls.count("first"))
            self.assertEqual(b"corrupted", cached.read_bytes())

    def test_ci_cache_root_preserves_existing_upload_location(self):
        with self.repository((spec("first"),)) as (root, _calls):
            expected = root / "local/generated-owner-cache"
            with mock.patch.dict("os.environ", {"GITHUB_ACTIONS": "true"}), mock.patch.object(
                cloud, "_DEFAULT_CACHE_ROOT", expected,
            ):
                receipt = cloud.run_owner("first", "local/stage/first", None)
            self.assertTrue(Path(receipt["cache_path"]).is_relative_to(expected))
            self.assertFalse(Path(receipt["cache_path"]).is_relative_to(root / ".git"))

    @contextmanager
    def history_repository(self, *, other_output=False):
        history = replace(spec("harvest-outcome-history", storage="tracked",
                               outputs=("coverage/harvest-outcome-history.json",)),
                          write=None, write_policy="manual", execution_class="manual", reuse_policy="noncacheable")
        stable = spec("unrelated")
        consumer = spec("rules-scheduler", (history.id,))
        owners = (stable, history, consumer)
        with self.repository(owners) as (root, calls):
            path = root / history.outputs[0]
            path.parent.mkdir()
            write_json(path, {"history": []})
            subprocess.run(["git", "-C", str(root), "add", "-f", history.outputs[0]], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-qm", "tracked history"], check=True)
            receipt = root / cloud._RECEIPT_RELATIVE_ROOT / "owners" / "unrelated.json"
            for owner in (stable, consumer):
                finalizer._run_local_owner(owner, None, {}, validate_only=False)
            before = cloud._owner_receipt_inventory(owners, required=True)
            parent = cloud._source_commit()
            write_json(path, {"history": [{"generation": 1}]})
            if other_output:
                (root / "coverage/other.txt").write_bytes(b"unrelated tracked output")
                subprocess.run(["git", "-C", str(root), "add", "-f", "coverage/other.txt"], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-qam", "next revision"], check=True)
            self.assertNotEqual(parent, cloud._source_commit())
            self.assertEqual(parent, json.loads(receipt.read_bytes())["source_commit"])
            calls.clear()
            yield root, owners, receipt, before, calls

    def history_cli(self, root, owners, *args, after_checks=None):
        from functools import partial

        checked = []

        def check(owner_id, command):
            checked.append(owner_id)
            if owner_id == "harvest-outcome-history":
                self.assertEqual({"history": [{"generation": 1}]},
                                 json.loads((root / "coverage/harvest-outcome-history.json").read_bytes()))
            elif owner_id in {o.id for o in owners}:
                cloud._run("check:" + owner_id, command)
            elif after_checks and owner_id == finalizer.POST_CHECKS[-1][0]:
                after_checks()
            return 0

        with ExitStack() as stack:
            stack.enter_context(mock.patch.dict("os.environ", {"MTG_CARD_DB": ""}))
            stack.enter_context(mock.patch("sys.argv", ["finalize_generated.py", *args]))
            stack.enter_context(mock.patch.object(finalizer, "write_until_stable",
                                                  partial(finalizer.write_until_stable, root=root)))
            for name in ("check_all", "check_assembled"):
                stack.enter_context(mock.patch.object(finalizer, name,
                                                      partial(getattr(finalizer, name), runner=check)))
            captured = stack.enter_context(redirect_stdout(StringIO()))
            result = finalizer.main()
            return result, checked, captured.getvalue()

    def test_history_only_resume_renews_unchanged_owner_without_wide_checks(self):
        with self.history_repository() as (root, owners, receipt, before, calls):
            stable, history, consumer = owners
            old = receipt.read_bytes()
            payload = owner_cache.OwnerArtifactReceipt.from_dict(json.loads(old)["artifact_receipt"])
            valid = owner_cache.revalidate_owner_receipt(
                stable, payload, specs=owners, input_groups=cloud.load_input_groups(), root=root,
            )
            self.assertEqual(before[stable.id], valid.fingerprint)
            cache = Path(json.loads(old)["cache_path"])
            self.assertEqual(payload, owner_cache.verify_owner_artifact(stable, valid, artifact_dir=cache, root=root))
            self.assertEqual((root / "source.txt").read_bytes(), (root / stable.outputs[0]).read_bytes())
            rejected, checks, output = self.history_cli(root, owners, "--assemble")
            self.assertEqual(1, rejected, output)
            self.assertIn("receipt is stale: unrelated", output)
            self.assertEqual([], checks)
            self.assertEqual(old, receipt.read_bytes())
            result, checks, output = self.history_cli(root, owners, "--write", "--resume-from", history.id)
            self.assertEqual(0, result, output)
            self.assertEqual(1, calls.count(consumer.id))
            self.assertNotIn(stable.id, calls)
            self.assertEqual(1, calls.count("check:" + stable.id))
            self.assertIn(mock.call("check:" + stable.id, cloud._fast_check_command(stable)),
                          cloud._run.call_args_list)
            self.assertNotIn("owner_receipt_fallback", output)
            self.assertEqual([history.id, *(name for name, _ in finalizer.POST_CHECKS)], checks)
            refreshed = json.loads(receipt.read_bytes())
            self.assertEqual(cloud._source_commit(), refreshed["source_commit"])
            self.assertEqual(payload, owner_cache.OwnerArtifactReceipt.from_dict(refreshed["artifact_receipt"]))
            current = cloud._owner_receipt_inventory(owners, required=True)
            self.assertEqual(current[stable.id], before[stable.id])
            self.assertNotEqual(current[consumer.id], before[consumer.id])
            finalizer.verify_finalization_receipt(owners, root=root, database=None)
            accepted = receipt.read_bytes()
            code, checks, report = self.history_cli(root, owners, "--assemble")
            self.assertEqual(0, code, report)
            self.assertEqual([history.id, *(name for name, _ in finalizer.POST_CHECKS)], checks)
            self.assertEqual(accepted, receipt.read_bytes())

    def test_history_check_failure_does_not_renew_or_finalize(self):
        with self.history_repository() as (root, owners, receipt, _, calls):
            original = cloud._run.side_effect
            before = receipt.read_bytes()

            def fail_check(label, command, *, environment=None):
                original(label, command, environment=environment)
                if label == "check:unrelated":
                    raise cloud.CloudGeneratedArtifactError("source-sensitive check denied")

            with mock.patch.object(cloud, "_run", side_effect=fail_check), mock.patch.object(
                finalizer, "write_finalization_receipt",
            ) as acceptance:
                rc, checks, report = self.history_cli(root, owners, "--write", "--resume-from", owners[1].id)
            self.assertEqual(1, rc, report)
            self.assertIn("History owner check failed", report)
            self.assertEqual(1, calls.count("check:unrelated"))
            self.assertFalse(checks)
            acceptance.assert_not_called()
            self.assertEqual(before, receipt.read_bytes())

    def test_history_guard_rechecks_cache_database_and_installed_inputs(self):
        from scripts.generated_receipt_refresh import refresh_history_receipts

        with self.history_repository() as (root, owners, receipt, _, _):
            stable, _, consumer = owners
            finalizer._run_local_owner(consumer, None, {}, validate_only=False)
            database = root / "local/db.sqlite3"
            database.write_bytes(b"fixture database stamp")
            before = receipt.read_bytes()
            cache = Path(json.loads(before)["cache_path"]) / stable.outputs[0]
            original = cloud._run.side_effect
            for path in (root / "source.txt", root / stable.outputs[0], cache, database, receipt):
                with self.subTest(drift=path.name):
                    saved = path.read_bytes()

                    def change_after_check(label, command, *, environment=None):
                        original(label, command, environment=environment)
                        path.write_bytes(saved + b"changed")

                    try:
                        with mock.patch.object(cloud, "_run", side_effect=change_after_check), self.assertRaises(
                            GeneratedOwnerCacheError,
                        ):
                            refresh_history_receipts(owners, root=root, database=database)
                        self.assertEqual(before + (b"changed" if path == receipt else b""), receipt.read_bytes())
                    finally:
                        path.write_bytes(saved)

    def test_history_provenance_cannot_be_stripped_or_redirected(self):
        from scripts.generated_receipt_refresh import refresh_history_receipts

        with self.history_repository() as (root, owners, receipt, _, _):
            finalizer._run_local_owner(owners[2], None, {}, validate_only=False)
            original = receipt.read_bytes()
            forged = json.loads(original)
            forged.pop("validation")
            forged["source_commit"] = cloud._source_commit()
            write_json(receipt, forged)
            with self.assertRaises(GeneratedOwnerCacheError):
                cloud._owner_receipt_inventory(owners, required=True)
            receipt.write_bytes(original)
            self.assertEqual((owners[0].id,), refresh_history_receipts(owners, root=root, database=None))
            renewed = receipt.read_bytes()
            record = json.loads(renewed)
            prior = record["prior_envelope"]
            retained = receipt.parent.parent / "prior-owners" / (prior["sha256"] + ".json")
            self.assertEqual(original, retained.read_bytes())
            for damage in (None, b"{}", original + b" "):
                if damage is None:
                    retained.unlink()
                else:
                    retained.write_bytes(damage)
                with self.assertRaises(GeneratedOwnerCacheError):
                    cloud._owner_receipt_inventory(owners, required=True)
            retained.write_bytes(original)
            prior["source"] = "f" * 40
            write_json(receipt, record)
            with self.assertRaises(GeneratedOwnerCacheError):
                cloud._owner_receipt_inventory(owners, required=True)
            receipt.write_bytes(renewed)
            self.assertEqual(2, len(cloud._owner_receipt_inventory(owners, required=True)))

    def test_finalization_rejects_late_source_and_report_drift(self):
        from scripts.generated_finalization_receipt import finalization_receipt_path

        with self.history_repository() as (root, owners, _, _, _):
            for relative in ("source.txt", owners[0].outputs[0], owners[1].outputs[0]):
                with self.subTest(path=relative):
                    path = root / relative
                    before = path.read_bytes()
                    try:
                        rc, checked, report = self.history_cli(
                            root, owners, "--write", "--resume-from", owners[1].id,
                            after_checks=lambda: path.write_bytes(before + b"drift"),
                        )
                        self.assertEqual(1, rc, report)
                        self.assertIn("changed during final validation", report)
                        self.assertIn(owners[1].id, checked)
                        self.assertFalse(finalization_receipt_path(root).is_file())
                    finally:
                        path.write_bytes(before)

    def test_tracked_only_never_issues_a_final_receipt(self):
        from contextlib import redirect_stderr

        with self.history_repository() as (_, owners, receipt, _, _):
            receipt.unlink()
            for mode in (["--write", "--resume-from", owners[1].id], ["--assemble"]):
                with mock.patch("sys.argv", ["finalize_generated.py", *mode, "--tracked-only"]), \
                        mock.patch.object(finalizer, "write_until_stable") as writer, \
                        mock.patch.object(finalizer, "write_finalization_receipt") as acceptance, \
                        redirect_stderr(StringIO()), self.assertRaises(SystemExit) as denied:
                    finalizer.main()
                self.assertEqual(2, denied.exception.code)
                writer.assert_not_called()
                acceptance.assert_not_called()

    def test_history_resume_never_repairs_missing_malformed_or_contradictory_evidence(self):
        with self.history_repository() as (root, owners, receipt, _, calls):
            stable, history, _ = owners
            original = receipt.read_bytes()
            envelope = json.loads(original)
            payload = Path(envelope["cache_path"]) / stable.outputs[0]
            output = root / stable.outputs[0]
            for case, path, damaged in (
                ("missing envelope", receipt, None),
                ("malformed envelope", receipt, b"{"),
                ("wrong owner", receipt, json.dumps({**envelope, "owner": "different"}).encode()),
                ("wrong source", receipt, json.dumps({**envelope, "source_commit": "0" * 40}).encode()),
                ("untrusted cache", payload, b"changed cache payload"),
                ("changed output", output, b"contradictory installed output"),
            ):
                with self.subTest(case=case):
                    before = path.read_bytes()
                    try:
                        if damaged is None:
                            path.unlink()
                        else:
                            path.write_bytes(damaged)
                        code, checks, report = self.history_cli(root, owners, "--write", "--resume-from", history.id)
                        self.assertEqual(int(path == output), code, report)
                        self.assertIn(stable.id, checks)
                        self.assertNotIn(stable.id, calls)
                        self.assertEqual(damaged, path.read_bytes() if path.exists() else None)
                        if path != receipt:
                            self.assertEqual(original, receipt.read_bytes())
                    finally:
                        path.write_bytes(before)

    def test_history_resume_never_renews_dirty_or_nonhistory_changes(self):
        for other_output in (False, True):
            with self.subTest(other_output=other_output), self.history_repository(
                other_output=other_output,
            ) as (root, owners, receipt, _, _):
                stable, history, _ = owners
                if not other_output:
                    (root / "producer.py").write_bytes(b"# uncommitted implementation change\n")
                before = receipt.read_bytes()
                code, checks, report = self.history_cli(root, owners, "--write", "--resume-from", history.id)
                self.assertEqual(0, code, report)
                self.assertIn(stable.id, checks)
                self.assertEqual(before, receipt.read_bytes())

    def test_assembly_rejects_same_head_dirty_source(self):
        owners = (spec("first"),)
        with self.repository(owners) as (root, _calls):
            finalizer._run_local_owner(owners[0], None, {}, validate_only=False)
            (root / "source.txt").write_text("new dirty source\n", encoding="utf-8")
            with self.assertRaises(GeneratedOwnerCacheError):
                cloud._owner_receipt_inventory(owners, required=True)

    def test_stale_optional_write_envelope_runs_every_canonical_check(self):
        owners = (spec("first"),)
        with self.repository(owners) as (root, _calls):
            finalizer._run_local_owner(owners[0], None, {}, validate_only=False)
            (root / "source.txt").write_text("changed source\n", encoding="utf-8")
            write = finalizer.StableWrite(1, ((),), ((),), None)
            failure = ({"check": "fixture-current-source", "returncode": 29},)
            with mock.patch("sys.argv", ["finalize_generated.py", "--write"]), mock.patch.object(
                finalizer, "_database", return_value=None,
            ), mock.patch.object(finalizer, "write_until_stable", return_value=write), mock.patch.object(
                finalizer, "check_all", return_value=failure,
            ) as canonical, mock.patch.object(finalizer, "check_assembled") as assembled, mock.patch.object(
                finalizer, "write_finalization_receipt",
            ) as acceptance, redirect_stdout(StringIO()):
                self.assertEqual(1, finalizer.main())
            canonical.assert_called_once()
            assembled.assert_not_called()
            acceptance.assert_not_called()

    def test_noncacheable_only_resume_uses_full_canonical_checks(self):
        owners = (replace(spec("first"), reuse_policy="noncacheable"),
                  replace(spec("unrelated"), reuse_policy="noncacheable"))
        with self.repository(owners), mock.patch("sys.argv", [
            "finalize_generated.py", "--write", "--resume-from", "first",
        ]), mock.patch.object(finalizer, "_database", return_value=None), mock.patch.object(
            finalizer, "write_until_stable", return_value=finalizer.StableWrite(1, ((),), ((),), None),
        ) as writer, mock.patch.object(finalizer, "check_all", return_value=["unrelated"]) as canonical, mock.patch.object(
            finalizer, "check_assembled",
        ) as assembled, mock.patch.object(finalizer, "write_finalization_receipt") as acceptance, redirect_stdout(StringIO()):
            self.assertEqual(1, finalizer.main())
            self.assertEqual(frozenset({"first"}), writer.call_args.kwargs["initial_selected_ids"])
            canonical.assert_called_once_with(owners, compact_receipt=None, tracked_only=False)
            assembled.assert_not_called()
            acceptance.assert_not_called()

    def test_history_refresh_verifies_consumers_before_reissuing_parent_envelopes(self):
        from scripts.generated_receipt_refresh import refresh_history_receipts

        with self.history_repository() as (root, owners, receipt, before, _):
            stable, history, consumer = owners
            parent = receipt.read_bytes()
            # The scheduler still binds the old ledger even though its installed bytes match.
            with self.assertRaises(GeneratedOwnerCacheError):
                refresh_history_receipts(owners, root=root, database=None)
            self.assertEqual(parent, receipt.read_bytes())
            finalizer._run_local_owner(consumer, None, {}, validate_only=False)
            consumer_path = receipt.with_name(consumer.id + ".json")
            current = consumer_path.read_bytes()
            pinned = replace(stable, database_identity="pinned-card-database")
            with self.assertRaisesRegex(GeneratedOwnerCacheError, "database"):
                refresh_history_receipts((pinned, history, consumer), root=root, database=None)
            self.assertEqual(parent, receipt.read_bytes())
            self.assertEqual((stable.id,), refresh_history_receipts(owners, root=root, database=None))
            self.assertEqual(current, consumer_path.read_bytes())
            renewed = receipt.read_bytes()
            self.assertEqual((), refresh_history_receipts(owners, root=root, database=None))
            self.assertEqual(renewed, receipt.read_bytes())
            inventory = cloud._owner_receipt_inventory(owners, required=True)
            self.assertEqual(before[stable.id], inventory[stable.id])
            self.assertNotEqual(before[consumer.id], inventory[consumer.id])

    def test_stabilization_cache_miss_preserves_derived_command_and_database_identity(self):
        owner = replace(spec("first"), database_identity="pinned-card-database",
            write=("producer.py", "first", "--repack"),
            write_with_database=("producer.py", "first", "--write", "--db", "{db}"))
        owners = (owner,)
        with self.repository(owners) as (root, _calls), mock.patch.object(
            owner_cache, "pinned_database_identity", return_value="d" * 64,
        ), mock.patch.object(cloud, "database_builder_input_fingerprint", return_value="b" * 64):
            results = []
            finalizer._write_pass(owners, database=None, include_manual=False, selected_ids=None,
                runner=lambda *_args: 0, root=root, compact_receipt=None,
                identity_database=root / "local/fixture.sqlite3", owner_runner=finalizer._run_local_owner,
                owner_results=results)
            writes = [call for call in cloud._run.call_args_list if call.args[0] == "first"]
            self.assertEqual(1, len(writes))
            self.assertIn("--repack", writes[0].args[1])
            self.assertNotIn("--db", writes[0].args[1])
            self.assertEqual("d" * 64, results[0]["artifact_receipt"]["database_fingerprint"])

    def test_changed_inputs_during_writer_are_not_published_to_cache(self):
        owners = (spec("first"),)
        with self.repository(owners) as (root, _calls):
            original = cloud._run.side_effect

            def changing_writer(label, command, *, environment=None):
                original(label, command, environment=environment)
                if label == "check:first":
                    (root / "source.txt").write_text("changed during generation\n", encoding="utf-8")

            with mock.patch.object(cloud, "_run", side_effect=changing_writer):
                with self.assertRaisesRegex(cloud.CloudGeneratedArtifactError, "inputs changed"):
                    cloud.run_owner("first", "local/stage/first", None)
            self.assertEqual([], list((root / ".git/generated-owner-cache").rglob("_owner_receipt.json")))

    def test_warm_mode_validates_tracked_and_never_writes_manual_history(self):
        tracked = spec("tracked", storage="tracked")
        manual = replace(spec("harvest-outcome-history"), reuse_policy="never", write_policy="manual")
        owners = (tracked, spec("consumer", ("tracked",)), manual,
                  spec("blocked", ("harvest-outcome-history",)))
        with self.repository(owners) as (root, calls):
            output = root / tracked.outputs[0]
            output.parent.mkdir(parents=True)
            output.write_bytes((root / "source.txt").read_bytes())
            result = finalizer.warm_cache(database=None)
            self.assertFalse(result["ok"])
            self.assertEqual("not_performed", result["acceptance"])
            self.assertEqual({"harvest-outcome-history", "blocked"}, set(result["deferred"]))
            self.assertNotIn("tracked", calls)
            self.assertIn("check:tracked", calls)
            self.assertNotIn("harvest-outcome-history", calls)
            self.assertNotIn("check:harvest-outcome-history", calls)
            self.assertEqual(1, calls.count("consumer"))
            rows = {row["owner"]: row for row in result["owners"]}
            self.assertIsInstance(rows["consumer"]["artifact_receipt"], dict)
            self.assertFalse((root / "local/generated-finalization-receipt.json").exists())

    def test_stale_tracked_prerequisite_defers_consumer_without_repairing_it(self):
        owners = (spec("tracked", storage="tracked"), spec("consumer", ("tracked",)))
        with self.repository(owners) as (root, calls):
            output = root / owners[0].outputs[0]
            output.parent.mkdir(parents=True)
            output.write_text("stale\n", encoding="utf-8")
            result = finalizer.warm_cache(database=None, owner_ids=("consumer",))
            self.assertEqual({"tracked", "consumer"}, set(result["deferred"]))
            self.assertEqual("stale\n", output.read_text(encoding="utf-8"))
            self.assertEqual(["check:tracked"], calls)

    def test_warm_budget_counts_generation_and_advances_on_next_invocation(self):
        owners = (spec("first"), spec("second", ("first",)))
        with self.repository(owners) as (_root, calls):
            first = finalizer.warm_cache(database=None, max_owners=1)
            self.assertEqual(["second"], first["deferred"])
            self.assertEqual(1, first["generated_owners"])
            second = finalizer.warm_cache(database=None, max_owners=1)
            self.assertTrue(second["ok"])
            self.assertEqual(1, second["generated_owners"])
            self.assertEqual(1, calls.count("first"))
            self.assertEqual(1, calls.count("second"))

    def test_local_census_frontier_transfer_avoids_second_writer(self):
        owners = (spec("compiler-corpus-coverage"),
                  spec("card-unlock-frontier", ("compiler-corpus-coverage",)))
        with self.repository(owners) as (_root, calls):
            result = finalizer.warm_cache(database=None)
            self.assertTrue(result["ok"])
            self.assertEqual(1, calls.count("compiler-corpus-coverage"))
            self.assertNotIn("card-unlock-frontier", calls)
            self.assertIn("check:card-unlock-frontier", calls)
            rows = {row["owner"]: row for row in result["owners"]}
            self.assertEqual("validated_shared_census", rows["card-unlock-frontier"]["cache_reason"])

    def test_local_frontier_rejects_tampered_transfer_before_installing(self):
        owners = (spec("compiler-corpus-coverage"),
                  spec("card-unlock-frontier", ("compiler-corpus-coverage",)))
        with self.repository(owners) as (root, _calls):
            producer = cloud.run_owner("compiler-corpus-coverage", "local/stage/corpus", None,
                frontier_directory="local/shared-frontier")
            transfer = producer["shared_frontier"]
            (Path(transfer["directory"]) / "card-unlock-frontier.txt").write_text("tampered\n", encoding="utf-8")
            with self.assertRaisesRegex(cloud.CloudGeneratedArtifactError, "bytes changed"):
                cloud.run_owner("card-unlock-frontier", "local/stage/frontier", None,
                    frontier_transfer=transfer)
            self.assertFalse((root / owners[1].outputs[0]).exists())

    def test_local_frontier_rejects_redirected_destination(self):
        owners = (spec("compiler-corpus-coverage"),
                  spec("card-unlock-frontier", ("compiler-corpus-coverage",),
                       outputs=("coverage/redirect/card-unlock-frontier.txt",)))
        with self.repository(owners) as (root, _calls):
            producer = cloud.run_owner("compiler-corpus-coverage", "local/stage/corpus", None,
                frontier_directory="local/shared-frontier")
            outside = root.parent / "external" / "card-unlock-frontier.txt"
            outside.parent.mkdir()
            outside.write_text("preserve me\n", encoding="utf-8")
            destination = root / owners[1].outputs[0]
            if sys.platform == "win32":
                # A real redirected ancestor exercises the same containment check
                # without requiring permission to create Windows file symlinks.
                import _winapi
                _winapi.CreateJunction(str(outside.parent), str(destination.parent))
            else:
                destination.parent.mkdir()
                destination.symlink_to(outside)
            self.assertEqual(outside, destination.resolve())
            with self.assertRaisesRegex(cloud.CloudGeneratedArtifactError, "destination is redirected"):
                cloud.run_owner("card-unlock-frontier", "local/stage/frontier", None,
                    frontier_transfer=producer["shared_frontier"])
            self.assertEqual("preserve me\n", outside.read_text(encoding="utf-8"))

    def test_verified_bundle_promotes_keys_without_running_generators(self):
        owners = (spec("first"), spec("second", ("first",)))
        with self.repository(owners) as (root, calls):
            for owner in owners:
                finalizer._run_local_owner(owner, None, {}, validate_only=False)
            bundle = root / "local/bundle"
            receipt = cloud.stage_bundle(str(bundle), require_owner_receipts=True)
            shutil.rmtree(owner_cache.repository_owner_cache_root(root=root))
            for owner in owners:
                (root / owner.outputs[0]).unlink()
            result = cloud.install_bundle(str(bundle), receipt["source_commit"])
            self.assertEqual(["promoted", "promoted"], [row["status"] for row in result["cache_promotions"]])
            for owner in owners:
                warmed = cloud.run_owner(owner.id, "local/stage/" + owner.id, None)
                self.assertTrue(warmed["cache_hit"])
            self.assertEqual(1, calls.count("first"))
            self.assertEqual(1, calls.count("second"))

    def test_bundle_mismatched_key_is_not_promoted_and_no_receipt_mode_does_not_promote(self):
        owners = (spec("first"),)
        with self.repository(owners) as (root, _calls):
            finalizer._run_local_owner(owners[0], None, {}, validate_only=False)
            bundle = root / "local/bundle"
            receipt = cloud.stage_bundle(str(bundle), require_owner_receipts=True)
            shutil.rmtree(owner_cache.repository_owner_cache_root(root=root))
            with mock.patch.object(cloud, "_promote_bundle_owners") as promote:
                result = cloud.install_bundle(str(bundle), receipt["source_commit"], write_receipt=False)
            promote.assert_not_called()
            self.assertIsNone(result["finalization_receipt"])
            receipt["owner_input_fingerprints"]["first"] = "0" * 64
            write_json(bundle / "local/cloud-receipts/bundle.json", receipt)
            result = cloud.install_bundle(str(bundle), receipt["source_commit"])
            self.assertEqual("deferred", result["cache_promotions"][0]["status"])
            self.assertIn("do_not_match", result["cache_promotions"][0]["reason"])
            self.assertFalse(owner_cache.repository_owner_cache_root(root=root).exists())

    def test_bundle_checks_every_payload_before_installing_any_output(self):
        owners = (spec("first"), spec("second"))
        with self.repository(owners) as (root, _calls):
            for owner in owners:
                finalizer._run_local_owner(owner, None, {}, validate_only=False)
            bundle = root / "local/bundle"
            receipt = cloud.stage_bundle(str(bundle), require_owner_receipts=True)
            (root / "coverage/first.txt").write_text("local edit\n", encoding="utf-8")
            (bundle / "coverage/second.txt").write_text("corrupt\n", encoding="utf-8")
            with self.assertRaisesRegex(cloud.CloudGeneratedArtifactError, "missing or corrupt"):
                cloud.install_bundle(str(bundle), receipt["source_commit"], write_receipt=False)
            self.assertEqual("local edit\n", (root / "coverage/first.txt").read_text(encoding="utf-8"))

    def test_bundle_database_promotion_requires_supplied_validated_identity(self):
        owner = replace(spec("database-owner"), database_identity="pinned-card-database")
        with self.repository((owner,)) as (root, _calls), mock.patch.object(
            owner_cache, "pinned_database_identity", return_value="d" * 64,
        ) as database_validator, mock.patch.object(
            cloud, "database_builder_input_fingerprint", return_value="b" * 64,
        ), mock.patch.object(owner_cache, "database_builder_input_fingerprint", return_value="b" * 64):
            database = root / "local/fixture.sqlite3"
            finalizer._run_local_owner(owner, database, {}, validate_only=False)
            bundle = root / "local/bundle"
            receipt = cloud.stage_bundle(str(bundle), require_owner_receipts=True)
            shutil.rmtree(owner_cache.repository_owner_cache_root(root=root))
            result = cloud.install_bundle(str(bundle), receipt["source_commit"])
            self.assertEqual("pinned_database_required_for_owner_promotion", result["cache_promotions"][0]["reason"])
            database_validator.return_value = "e" * 64
            result = cloud.install_bundle(str(bundle), receipt["source_commit"], database=database)
            self.assertEqual("current_inputs_do_not_match_bundle_owner_key", result["cache_promotions"][0]["reason"])
            self.assertFalse(owner_cache.repository_owner_cache_root(root=root).exists())
            database_validator.return_value = "d" * 64
            database_validator.reset_mock()
            result = cloud.install_bundle(str(bundle), receipt["source_commit"], database=database)
            self.assertEqual("promoted", result["cache_promotions"][0]["status"])
            self.assertGreater(database_validator.call_count, 0)

    def test_bundle_corrupt_matching_cache_never_writes_acceptance_receipt(self):
        owners = (spec("first"),)
        with self.repository(owners) as (root, _calls):
            owner_result = finalizer._run_local_owner(owners[0], None, {}, validate_only=False)
            bundle = root / "local/bundle"
            receipt = cloud.stage_bundle(str(bundle), require_owner_receipts=True)
            cached = Path(owner_result["cache_path"]) / owners[0].outputs[0]
            cached.write_text("corrupt\n", encoding="utf-8")
            with mock.patch.object(cloud, "write_finalization_receipt") as acceptance:
                with self.assertRaisesRegex(cloud.CloudGeneratedArtifactError, "cache promotion failed"):
                    cloud.install_bundle(str(bundle), receipt["source_commit"])
            acceptance.assert_not_called()

    def test_bundle_publication_failure_never_writes_acceptance_receipt(self):
        owners = (spec("first"),)
        with self.repository(owners) as (root, _calls):
            finalizer._run_local_owner(owners[0], None, {}, validate_only=False)
            bundle = root / "local/bundle"
            receipt = cloud.stage_bundle(str(bundle), require_owner_receipts=True)
            shutil.rmtree(owner_cache.repository_owner_cache_root(root=root))
            with mock.patch.object(cloud, "store_owner_artifact", side_effect=OSError("fixture store failure")), mock.patch.object(
                cloud, "write_finalization_receipt",
            ) as acceptance:
                with self.assertRaisesRegex(cloud.CloudGeneratedArtifactError, "fixture store failure"):
                    cloud.install_bundle(str(bundle), receipt["source_commit"])
            acceptance.assert_not_called()

    def test_bundle_dirty_source_is_rejected_before_any_output_changes(self):
        owners = (spec("first"),)
        with self.repository(owners) as (root, _calls):
            finalizer._run_local_owner(owners[0], None, {}, validate_only=False)
            bundle = root / "local/bundle"
            receipt = cloud.stage_bundle(str(bundle), require_owner_receipts=True)
            (root / "source.txt").write_text("dirty source\n", encoding="utf-8")
            (root / owners[0].outputs[0]).write_text("preserve local output\n", encoding="utf-8")
            with mock.patch.object(cloud, "write_finalization_receipt") as acceptance:
                with self.assertRaisesRegex(cloud.CloudGeneratedArtifactError, "local source tree"):
                    cloud.install_bundle(str(bundle), receipt["source_commit"])
            acceptance.assert_not_called()
            self.assertEqual("preserve local output\n", (root / owners[0].outputs[0]).read_text(encoding="utf-8"))

    def test_bundle_can_repair_only_its_declared_generated_source(self):
        owners = (spec("generated-source", storage="tracked", outputs=("generated.py",)),)
        with self.repository(owners) as (root, _calls):
            finalizer._run_local_owner(owners[0], None, {}, validate_only=False)
            subprocess.run(["git", "-C", str(root), "add", "generated.py"], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-qm", "generated source"], check=True)
            finalizer._run_local_owner(owners[0], None, {}, validate_only=False)
            bundle = root / "local/bundle"
            receipt = cloud.stage_bundle(str(bundle), require_owner_receipts=True)
            (root / "generated.py").write_text("stale generated source\n", encoding="utf-8")
            result = cloud.install_bundle(str(bundle), receipt["source_commit"], write_receipt=False)
            self.assertTrue(result["ok"])
            self.assertEqual((root / "source.txt").read_bytes(), (root / "generated.py").read_bytes())


if __name__ == "__main__":
    unittest.main()
