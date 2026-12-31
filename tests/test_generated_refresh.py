from __future__ import annotations

from dataclasses import replace
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from scripts import refresh_generated_cache as refresh
from scripts.generated_artifacts import GeneratorSpec, GeneratedArtifactInputGroups
from scripts.generated_owner_cache import (
    GeneratedOwnerCacheError, build_owner_receipt, owner_cache_directory, owner_cache_lease,
    owner_input_identity, repository_owner_cache_root, store_owner_artifact,
)


class GeneratedRefreshTests(unittest.TestCase):
    """Exercise controller boundaries with real Git, payloads and cache storage."""

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        for args in (("init", "-q"), ("config", "user.email", "refresh@example.invalid"),
                     ("config", "user.name", "Refresh fixture")):
            self.git(*args)
        (self.root / "src").mkdir()
        (self.root / "scripts").mkdir()
        (self.root / "src/value.py").write_text("VALUE = 1\n", encoding="utf-8")
        (self.root / "scripts/generate.py").write_text("# fixture producer\n", encoding="utf-8")
        (self.root / ".gitignore").write_text("local/\ncoverage/\ndata/\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")
        self.git("checkout", "--detach", "-q")
        self.head = self.git("rev-parse", "HEAD")
        self.spec = GeneratorSpec(
            id="fixture-owner", depends_on=(), outputs=("coverage/report.json",),
            check=("scripts/generate.py", "--check"), write=("scripts/generate.py", "--write"),
            write_with_database=None, write_policy="automatic", input_groups=("source",),
            implementation_inputs=("scripts/generate.py",), reuse_policy="safe", storage="artifact",
        )
        self.groups = GeneratedArtifactInputGroups(groups=(("source", ("src/**/*.py",)),))
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(refresh, "ROOT", self.root).start()
        self.manifest = mock.patch.object(refresh, "load_manifest", side_effect=lambda path: (self.spec,)).start()
        self.warmer = mock.patch("scripts.finalize_generated.warm_cache", side_effect=self.warm).start()

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True, stderr=subprocess.PIPE).strip()

    def warm(self, *, database, **kwargs):
        # Only the expensive producer is substituted. Cache identity, atomic
        # storage, payload checks, checkout guards and refresh state are real.
        report = self.root / self.spec.outputs[0]
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text((self.root / "src/value.py").read_text(encoding="utf-8"), encoding="utf-8")
        # Match run_owner: a process-wide database is only an input to owners that declare it.
        owner_db = database if self.spec.database_identity == "pinned-card-database" else None
        identity = owner_input_identity(self.spec, specs=(self.spec,), input_groups=self.groups,
                                        root=self.root, database=owner_db)
        self.artifact = owner_cache_directory(repository_owner_cache_root(root=self.root), identity)
        receipt = store_owner_artifact(self.spec, identity, artifact_dir=self.artifact, root=self.root)
        envelope = self.root / "local/cloud-receipts/owners" / f"{self.spec.id}.json"
        envelope.parent.mkdir(parents=True, exist_ok=True)
        envelope.write_text(json.dumps({"source_commit": self.head, "artifact_receipt": receipt.to_dict()}), encoding="utf-8")
        return {"ok": True, "acceptance": "not_performed", "owners": [{"owner": self.spec.id}]}

    def run_refresh(self, **kwargs):
        return refresh.refresh(expected_head=kwargs.pop("expected_head", self.head),
                               database=kwargs.pop("database", None), **kwargs)

    def state_paths(self):
        return list(repository_owner_cache_root(root=self.root).glob("_refresh/*/last_complete.json"))

    def test_unchanged_refresh_runs_zero_owners_and_keeps_git_clean(self):
        self.assertEqual("warmed", self.run_refresh()["status"])
        state_before = self.state_paths()[0].read_bytes()
        result = self.run_refresh()
        self.assertEqual("unchanged", result["status"])
        self.assertEqual(0, result["owners_executed"])
        self.assertEqual("not_performed", result["acceptance"])
        self.assertEqual(1, self.warmer.call_count)
        self.assertEqual(state_before, self.state_paths()[0].read_bytes())
        self.assertEqual("", self.git("status", "--porcelain"))
        self.assertFalse((self.root / "local/generated-finalization-receipt.json").exists())

    def test_wrong_head_dirty_branch_and_pending_git_operation_defer(self):
        self.assertEqual("deferred", self.run_refresh(expected_head="0" * 40)["status"])
        source = self.root / "src/value.py"
        source.write_text("local edits\n", encoding="utf-8")
        self.assertEqual("deferred", self.run_refresh()["status"])
        self.git("checkout", "--", "src/value.py")
        self.git("switch", "-c", "integration-hold")
        self.assertEqual("deferred", self.run_refresh()["status"])
        self.git("checkout", "--detach", "-q")
        pending = self.root / ".git/CHERRY_PICK_HEAD"
        pending.write_text(self.head, encoding="utf-8")
        self.assertEqual("deferred", self.run_refresh()["status"])
        self.warmer.assert_not_called()

    def test_new_untracked_source_defers_before_warming(self):
        (self.root / "uncommitted.py").write_text("VALUE = 3\n", encoding="utf-8")
        self.assertEqual("deferred", self.run_refresh()["status"])
        self.warmer.assert_not_called()

    def test_changed_commit_invalidates_operational_snapshot(self):
        self.run_refresh()
        (self.root / "src/value.py").write_text("VALUE = 2\n", encoding="utf-8")
        self.git("add", "src/value.py")
        self.git("commit", "-qm", "changed source")
        self.head = self.git("rev-parse", "HEAD")
        self.assertEqual("warmed", self.run_refresh()["status"])
        self.assertEqual(2, self.warmer.call_count)
        self.assertEqual("VALUE = 2\n", (self.root / self.spec.outputs[0]).read_text(encoding="utf-8"))

    def test_missing_output_is_restored_instead_of_false_unchanged(self):
        self.run_refresh()
        (self.root / self.spec.outputs[0]).unlink()
        self.assertEqual("warmed", self.run_refresh()["status"])
        self.assertEqual(2, self.warmer.call_count)

    def test_missing_cache_is_recreated_even_when_outputs_still_exist(self):
        self.run_refresh()
        shutil.rmtree(self.artifact)
        self.assertEqual("warmed", self.run_refresh()["status"])
        self.assertTrue(self.artifact.is_dir())
        self.assertEqual(2, self.warmer.call_count)

    def test_corrupt_cache_cannot_be_reported_current(self):
        self.run_refresh()
        before = self.state_paths()[0].read_bytes()
        (self.artifact / self.spec.outputs[0]).write_text("corrupt", encoding="utf-8")
        with self.assertRaisesRegex(GeneratedOwnerCacheError, "missing or corrupt"):
            self.run_refresh()
        self.assertEqual(before, self.state_paths()[0].read_bytes())

    def test_tracked_newline_equivalence_preserves_current_bytes(self):
        (self.root / ".gitattributes").write_text("*.json text eol=lf\n", encoding="utf-8")
        self.git("add", ".gitattributes")
        self.git("commit", "-qm", "declared newline normalization")
        self.spec = replace(self.spec, storage="tracked")
        output = self.root / self.spec.outputs[0]
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b'{"value": 1}\n')
        identity = owner_input_identity(self.spec, specs=(self.spec,), input_groups=self.groups,
                                        root=self.root, database=None)
        cache_root = repository_owner_cache_root(root=self.root)
        artifact = owner_cache_directory(cache_root, identity)
        store_owner_artifact(self.spec, identity, artifact_dir=artifact, root=self.root)
        output.write_bytes(b'{"value": 1}\r\n')
        receipt = build_owner_receipt(self.spec, identity, root=self.root)
        refresh._verify_cached_owners(
            {self.spec.id: receipt.to_dict()}, (self.spec,), root=self.root,
            cache_root=cache_root, database_fingerprint=None,
            output_hashes=refresh._hash_outputs((self.spec,), self.root),
        )
        self.assertEqual(b'{"value": 1}\r\n', output.read_bytes())
        output.write_bytes(b'{"value": 2}\r\n')
        receipt = build_owner_receipt(self.spec, identity, root=self.root)
        with self.assertRaisesRegex(GeneratedOwnerCacheError, "Cached payloads differ"):
            refresh._verify_cached_owners(
                {self.spec.id: receipt.to_dict()}, (self.spec,), root=self.root,
                cache_root=cache_root, database_fingerprint=None,
                output_hashes=refresh._hash_outputs((self.spec,), self.root),
            )

    def test_incomplete_warm_never_writes_a_completed_checkpoint(self):
        self.warmer.side_effect = None
        self.warmer.return_value = {"ok": False, "deferred": [self.spec.id], "acceptance": "not_performed"}
        self.assertEqual("incomplete", self.run_refresh(max_owners=1)["status"])
        self.assertEqual([], self.state_paths())

    def test_source_change_during_warm_prevents_completed_checkpoint(self):
        def concurrent_edit(**kwargs):
            result = self.warm(**kwargs)
            (self.root / "src/value.py").write_text("concurrent local edit\n", encoding="utf-8")
            return result
        self.warmer.side_effect = concurrent_edit
        self.assertEqual("deferred", self.run_refresh()["status"])
        self.assertEqual([], self.state_paths())
        self.assertEqual("concurrent local edit\n", (self.root / "src/value.py").read_text(encoding="utf-8"))

    def test_report_change_after_owner_completion_cannot_be_checkpointed(self):
        def concurrent_report_edit(**kwargs):
            result = self.warm(**kwargs)
            (self.root / self.spec.outputs[0]).write_text("unverified report\n", encoding="utf-8")
            return result
        self.warmer.side_effect = concurrent_report_edit
        with self.assertRaisesRegex(GeneratedOwnerCacheError, "differ from the warm owner receipt"):
            self.run_refresh()
        self.assertEqual([], self.state_paths())

    def test_concurrent_refresh_is_deferred_without_wait_or_lease_theft(self):
        key = hashlib.sha256(os.fsencode(str(self.root))).hexdigest()
        lease_target = repository_owner_cache_root(root=self.root) / "_refresh" / key
        with owner_cache_lease(lease_target):
            result = self.run_refresh()
        self.assertEqual("deferred", result["status"])
        self.assertIn("lease is held", result["reason"])
        self.warmer.assert_not_called()

    def test_database_change_invalidates_completed_snapshot(self):
        self.spec = replace(self.spec, database_identity="pinned-card-database")
        with (
            mock.patch.object(refresh, "pinned_database_identity", return_value="1" * 64) as db,
            mock.patch("scripts.generated_owner_cache.pinned_database_identity", return_value="1" * 64) as owner_db,
        ):
            database = self.root / "data/cards.sqlite3"
            self.assertEqual("warmed", self.run_refresh(database=database)["status"])
            self.assertEqual("unchanged", self.run_refresh(database=database)["status"])
            db.return_value = owner_db.return_value = "2" * 64
            self.assertEqual("warmed", self.run_refresh(database=database)["status"])
        self.assertEqual(2, self.warmer.call_count)

    def test_database_mutation_during_fast_verification_is_deferred(self):
        self.spec = replace(self.spec, database_identity="pinned-card-database")
        with (
            mock.patch.object(refresh, "pinned_database_identity", return_value="1" * 64) as db,
            mock.patch("scripts.generated_owner_cache.pinned_database_identity", return_value="1" * 64),
        ):
            database = self.root / "data/cards.sqlite3"
            self.run_refresh(database=database)
            db.side_effect = ("1" * 64, "2" * 64)
            self.assertEqual("deferred", self.run_refresh(database=database)["status"])
        self.assertEqual(1, self.warmer.call_count)

    def test_owner_selection_uses_dependency_closure_and_rejects_manual_targets(self):
        prerequisite = replace(self.spec, id="tracked", reuse_policy="noncacheable", storage="tracked")
        consumer = replace(self.spec, depends_on=("tracked",))
        requested, selected = refresh.reusable_owner_selection((prerequisite, consumer), (consumer.id,))
        self.assertEqual((consumer.id,), requested)
        self.assertEqual((prerequisite, consumer), selected)
        for owner in ("unknown", "tracked"):
            with self.assertRaises(ValueError):
                refresh.reusable_owner_selection((prerequisite, consumer), (owner,))

    def test_cli_writes_structured_result_separately_from_logs(self):
        result_path = self.root / "local/controller/result.json"
        database = self.root / "data/test-ci.sqlite3"
        with (
            mock.patch.dict(os.environ, {"MTG_CARD_DB": str(database)}),
            mock.patch("sys.argv", ["refresh_generated_cache.py", "--expected-head", self.head,
                                   "--result-file", str(result_path)]),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(0, refresh.main())
        self.assertEqual(database, self.warmer.call_args.kwargs["database"])
        checkpoint, = self.state_paths()
        self.assertIsNone(json.loads(checkpoint.read_text(encoding="utf-8"))["database_fingerprint"])
        result = json.loads(result_path.read_text(encoding="utf-8"))
        self.assertEqual("generated_cache_refresh", result["kind"])
        self.assertEqual(self.head, result["expected_head"])
        self.assertEqual("not_performed", result["acceptance"])
        self.assertEqual("warmed", result["status"])

    def test_cli_result_destination_cannot_escape_local_storage(self):
        result_path = self.root / "unrelated.json"
        with mock.patch("sys.argv", ["refresh_generated_cache.py", "--expected-head", self.head,
                                    "--result-file", str(result_path)]), redirect_stdout(io.StringIO()):
            self.assertEqual(1, refresh.main())
        self.assertFalse(result_path.exists())
        self.warmer.assert_not_called()

    def test_cli_reports_native_import_failure_without_stamping_a_checkpoint(self):
        self.warmer.side_effect = ImportError("native runtime unavailable")
        result_path = self.root / "local/controller/result.json"
        with mock.patch("sys.argv", ["refresh_generated_cache.py", "--expected-head", self.head,
                                    "--result-file", str(result_path)]), redirect_stdout(io.StringIO()):
            self.assertEqual(1, refresh.main())
        result = json.loads(result_path.read_text(encoding="utf-8"))
        self.assertEqual("failed", result["status"])
        self.assertEqual("not_performed", result["acceptance"])
        self.assertEqual([], self.state_paths())


if __name__ == "__main__":
    unittest.main()
