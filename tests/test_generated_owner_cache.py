from __future__ import annotations

from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest import mock
from zipfile import ZipFile

from scripts.generated_artifacts import (
    GeneratedArtifactInputGroups,
    GeneratorSpec,
    ROOT,
    load_input_groups,
    load_manifest,
)
from scripts.generated_cache_identity import _DATABASE_BUILDER_INPUTS
from scripts.generated_owner_cache import (
    database_builder_input_fingerprint,
    pinned_database_identity,
    GeneratedOwnerCacheError,
    OwnerCacheBusy,
    _python_import_closure,
    _ref_text_cache,
    affected_owner_plan,
    propagated_affected_owner_ids,
    compiler_identity_status,
    owner_input_identity,
    owner_cache_directory,
    owner_cache_lease,
    repository_owner_cache_root,
    revalidate_owner_receipt,
    build_owner_receipt,
    resolved_worktree_inputs,
    restore_owner_artifact,
    store_owner_artifact,
)
from scripts.cloud_generated_artifacts import (
    CloudGeneratedArtifactError,
    read_bundle_reports,
    run_owner,
)
from scripts.find_reusable_workflow_artifact import find_reusable_run
from scripts.source_tree_fingerprint import tracked_ref_source_fingerprint


class GeneratedOwnerCacheTests(unittest.TestCase):
    def test_read_bundle_reports_binds_base_and_keeps_candidate_files(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._repository(root)
            report_path = "coverage/report.json"
            manifest_path = root / "platform" / "generated-artifacts.json"
            manifest_path.parent.mkdir()
            manifest = json.loads(
                (ROOT / "platform" / "generated-artifacts.json").read_text(encoding="utf-8")
            )
            artifact_owner = next(
                row for row in manifest["generators"] if row["id"] == "protocol-reference"
            )
            manifest["generators"] = [{**artifact_owner, "outputs": [report_path]}]
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            subprocess.run(["git", "add", "platform"], cwd=root, check=True)
            subprocess.run(["git", "commit", "-qm", "base"], cwd=root, check=True)
            base = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
            (root / "candidate.txt").write_text("candidate source\n", encoding="utf-8")
            subprocess.run(["git", "add", "candidate.txt"], cwd=root, check=True)
            subprocess.run(["git", "commit", "-qm", "candidate"], cwd=root, check=True)

            candidate_report = root / report_path
            candidate_report.parent.mkdir()
            candidate_report.write_bytes(b"candidate report")
            archive = root / "base.zip"
            base_bytes = b"base report"
            receipt = {
                "schema_version": 2,
                "kind": "generated_bundle",
                "source_commit": base,
                "source_tree_fingerprint": tracked_ref_source_fingerprint(root, base),
                "artifact_outputs": [report_path],
                "tracked_outputs": [],
                "outputs": {report_path: hashlib.sha256(base_bytes).hexdigest()},
            }

            def write_archive(receipt, raw):
                with ZipFile(archive, "w") as bundle:
                    bundle.writestr("local/cloud-receipts/bundle.json", json.dumps(receipt))
                    bundle.writestr(report_path, raw)

            write_archive(receipt, base_bytes)
            args = {
                "root": root,
                "expected_commit": base,
                "expected_sha256": dict(receipt["outputs"]),
                "archive": archive,
            }
            self.assertEqual({report_path: base_bytes}, read_bundle_reports(**args))
            with self.assertRaisesRegex(CloudGeneratedArtifactError, "outside the committed generated manifest"):
                read_bundle_reports(**{**args, "expected_sha256": {"coverage/unknown.json": "a" * 64}})
            for bad_receipt, payload, error in (
                ({**receipt, "source_commit": "a" * 40}, base_bytes, "different source commit"),
                ({**receipt, "source_tree_fingerprint": "a" * 64}, base_bytes, "committed source"),
                ({**receipt, "artifact_outputs": []}, base_bytes, "committed source"),
                (receipt, b"corrupt", "Generated report is corrupt"),
                (
                    {**receipt, "outputs": {report_path: hashlib.sha256(b"fake base").hexdigest()}},
                    b"fake base",
                    "contradicts its committed identity",
                ),
            ):
                with self.subTest(error=error):
                    write_archive(bad_receipt, payload)
                    with self.assertRaisesRegex(CloudGeneratedArtifactError, error):
                        read_bundle_reports(**args)
            self.assertEqual(b"candidate report", candidate_report.read_bytes())
            self.assertNotEqual(
                base, subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
            )

    def test_read_bundle_reports_rejects_wrong_download_digest(self):
        with mock.patch(
            "scripts.cloud_generated_artifacts._download_bundle_archive",
            return_value=({"digest": "sha256:" + "0" * 64}, b"unverified archive"),
        ):
            with self.assertRaisesRegex(CloudGeneratedArtifactError, "archive digest"):
                read_bundle_reports(
                    root=ROOT,
                    expected_commit="a" * 40,
                    expected_sha256={"coverage/report.json": "a" * 64},
                    repository="owner/repository",
                )

    def test_batched_compiler_sentinel_preserves_base_and_removed_imports(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            self._repository(root)
            sources = {
                "scripts/generate.py": "from quorune import oracle_ir\n",
                "quorune/__init__.py": "",
                "quorune/oracle_ir.py": (
                    "from . import leaf\nORACLE_COMPILER_VERSION = 'oracle-ir-v1'\n"
                    "ORACLE_IR_SCHEMA_VERSION = 1\n"
                ),
                "quorune/leaf.py": "VALUE = 1\n",
                "quorune/card_programs/model.py": "CARD_PROGRAM_SCHEMA_VERSION = 2\n",
            }
            for relative, text in sources.items():
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "commit", "-qm", "fixture"], cwd=root, check=True)
            spec = GeneratorSpec(
                id="compiler-corpus-coverage", depends_on=(), outputs=(),
                check=("generate.py", "--check"), write=None,
                write_with_database=None, write_policy="database",
                implementation_inputs=("scripts/generate.py",),
                implementation_import_policy="semantic_imports",
            )
            with mock.patch("scripts.generated_owner_cache.load_manifest", return_value=(spec,)), mock.patch(
                "scripts.generated_owner_cache._manifest_at_ref", return_value=((spec,), None)
            ), mock.patch(
                "scripts.generated_owner_cache._ref_text_cache", wraps=_ref_text_cache
            ) as batch:
                unchanged = compiler_identity_status(base_ref="HEAD", root=root)
                self.assertFalse(unchanged["semantic_compiler_changed"])
                self.assertTrue(unchanged["ok"])
                batch.assert_called_once()
                (root / "quorune/leaf.py").write_text("VALUE = 2\n", encoding="utf-8")
                changed = compiler_identity_status(base_ref="HEAD", root=root)
                self.assertTrue(changed["semantic_compiler_changed"])
                self.assertFalse(changed["ok"])
                (root / "quorune/oracle_ir.py").write_text(
                    "ORACLE_COMPILER_VERSION = 'oracle-ir-v1'\nORACLE_IR_SCHEMA_VERSION = 1\n",
                    encoding="utf-8",
                )
                (root / "quorune/leaf.py").unlink()
                self.assertFalse(compiler_identity_status(base_ref="HEAD", root=root)["ok"])
                (root / "quorune/oracle_ir.py").write_text(
                    "ORACLE_COMPILER_VERSION = 'oracle-ir-v2'\nORACLE_IR_SCHEMA_VERSION = 1\n",
                    encoding="utf-8",
                )
                self.assertTrue(compiler_identity_status(base_ref="HEAD", root=root)["ok"])
                with mock.patch("scripts.generated_owner_cache._run_git", return_value=b"truncated"):
                    with self.assertRaisesRegex(GeneratedOwnerCacheError, "incomplete.*source batch"):
                        _ref_text_cache(root, "HEAD", ("quorune/oracle_ir.py",))

    def test_repeated_import_analysis_keeps_live_membership_and_exact_text(self):
        from scripts.generated_owner_cache import _parsed_import_candidates

        _parsed_import_candidates.cache_clear()
        self.addCleanup(_parsed_import_candidates.cache_clear)
        s, other = "scripts/a/source.py", "scripts/b/source.py"
        x, y, sibling = "scripts/a/x.py", "scripts/a/y.py", "scripts/b/x.py"
        content = {s: "from . import x", other: "from . import x", x: "", y: "", sibling: ""}

        def dependencies(entry, *available):
            return _python_import_closure(
                {entry}, available={entry, *available}, read_text=content.__getitem__,
            )

        self.assertEqual({s, x}, dependencies(s, x, y))
        self.assertEqual({s}, dependencies(s, y))
        self.assertGreater(_parsed_import_candidates.cache_info().hits, 0)
        self.assertEqual({other, sibling}, dependencies(other, x, sibling))
        content[s] = "from . import y"
        self.assertEqual({s, y}, dependencies(s, x, y))
        content[s] = "from ("
        with self.assertRaises(GeneratedOwnerCacheError):
            dependencies(s, x, y)

    def test_cached_import_candidates_follow_exact_source_and_available_modules(self):
        cache = {}
        root = "scripts/generate.py"
        prior = "quorune/prior.py"
        current = "quorune/current.py"

        def closure(source, available):
            texts = {root: source, prior: "", current: ""}
            return _python_import_closure(
                {root}, available=available, read_text=texts.__getitem__,
                content_import_cache=cache,
            )

        prior_import = "from quorune import prior\n"
        current_import = "from quorune import current\n"
        self.assertEqual({root, prior}, closure(prior_import, {root, prior}))
        self.assertEqual({root}, closure(prior_import, {root, current}))
        self.assertEqual(
            {root, current}, closure(current_import, {root, prior, current})
        )
        with self.assertRaisesRegex(GeneratedOwnerCacheError, "unable to parse"):
            closure("from quorune import (", {root, prior, current})

    def test_validation_only_owner_change_fans_out_only_when_output_changes(self):
        capability = GeneratorSpec(
            id="capability",
            depends_on=(),
            outputs=("capability.json",),
            check=("check",),
            write=("write",),
            write_with_database=None,
            write_policy="automatic",
            dependent_change_policy="outputs",
        )
        corpus = GeneratorSpec(
            id="corpus",
            depends_on=("capability",),
            outputs=("corpus.json",),
            check=("check",),
            write=("write",),
            write_with_database=None,
            write_policy="automatic",
        )
        self.assertEqual(
            ("capability",),
            propagated_affected_owner_ids(
                (capability, corpus),
                directly_affected={"capability"},
                output_changed=set(),
            ),
        )
        self.assertEqual(
            ("capability", "corpus"),
            propagated_affected_owner_ids(
                (capability, corpus),
                directly_affected={"capability"},
                output_changed={"capability"},
            ),
        )

    def _repository(self, root: Path) -> None:
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        subprocess.run(
            ["git", "config", "user.email", "owner-cache@example.invalid"],
            cwd=root,
            check=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Owner Cache Test"],
            cwd=root,
            check=True,
        )

    def _fixture(self, root: Path):
        (root / "src").mkdir()
        (root / "scripts").mkdir()
        (root / "src" / "value.py").write_text("VALUE = 1\n", encoding="utf-8")
        (root / "scripts" / "generate.py").write_text(
            "from __future__ import annotations\n",
            encoding="utf-8",
        )
        (root / "output.txt").write_text("generated\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "fixture"], cwd=root, check=True)
        spec = GeneratorSpec(
            id="fixture-owner",
            depends_on=(),
            outputs=("output.txt",),
            check=("scripts/generate.py", "--check"),
            write=("scripts/generate.py", "--write"),
            write_with_database=None,
            write_policy="automatic",
            input_groups=("source",),
            implementation_inputs=("scripts/generate.py",),
            database_identity="none",
            execution_class="foundation",
            reuse_policy="safe",
        )
        groups = GeneratedArtifactInputGroups(
            groups=(("source", ("src/**/*.py",)),)
        )
        return spec, groups

    def _pinned_database_sources(self, root: Path) -> None:
        self._repository(root)
        for relative in _DATABASE_BUILDER_INPUTS:
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(relative + "\n", encoding="utf-8")

    def test_pinned_database_key_tracks_builder_sources_and_excludes_planning(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            self._pinned_database_sources(root)
            planner = root / "scripts/generated_owner_cache.py"
            planner.write_text("plan = 1\n", encoding="utf-8")
            baseline = database_builder_input_fingerprint(root=root)
            planner.write_text("plan = 2\n", encoding="utf-8")
            self.assertEqual(baseline, database_builder_input_fingerprint(root=root))
            for source in ("rules/manifest.json", "quorune/carddb.py", "scripts/generated_cache_identity.py"):
                with self.subTest(source=source):
                    path = root / source
                    original = path.read_bytes()
                    path.write_bytes(original + b"changed\n")
                    self.assertNotEqual(baseline, database_builder_input_fingerprint(root=root))
                    path.write_bytes(original)

    def test_pinned_database_requires_exact_snapshot_provenance_and_counts(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            self._pinned_database_sources(root)
            snapshot = {
                "available": True,
                "database_schema_version": "2",
                "oracle_bulk": {
                    "download_uri": "https://data.scryfall.io/oracle-test.jsonl.gz",
                    "sha256": "1" * 64, "oracle_id_count": 1,
                },
                "rulings_bulk": {
                    "download_uri": "https://data.scryfall.io/rulings-test.jsonl.gz",
                    "sha256": "2" * 64, "ruling_count": 0,
                },
            }
            (root / "rules/manifest.json").write_text(
                json.dumps({"card_data_snapshot": snapshot}), encoding="utf-8"
            )
            path = root / "pinned copy #1.sqlite3"
            with closing(sqlite3.connect(path)) as db:
                db.executescript(
                    "CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);"
                    "CREATE TABLE cards(id TEXT PRIMARY KEY);"
                    "CREATE TABLE rulings(id TEXT PRIMARY KEY);"
                    "INSERT INTO cards VALUES ('fixture');"
                )
                db.executemany("INSERT INTO metadata VALUES (?, ?)", (
                    ("schema_version", "2"), ("oracle_source_sha256", "1" * 64),
                    ("rulings_source_sha256", "2" * 64), ("card_count", "1"), ("ruling_count", "0"),
                ))
                db.commit()
                identity = pinned_database_identity(path, root=root)
                self.assertRegex(identity, r"^[0-9a-f]{64}$")
                for field in ("oracle_source_sha256", "rulings_source_sha256", "schema_version"):
                    with self.subTest(field=field):
                        value = db.execute("SELECT value FROM metadata WHERE key=?", (field,)).fetchone()[0]
                        db.execute("UPDATE metadata SET value='mismatched' WHERE key=?", (field,))
                        db.commit()
                        with self.assertRaisesRegex(GeneratedOwnerCacheError, field):
                            pinned_database_identity(path, root=root)
                        db.execute("UPDATE metadata SET value=? WHERE key=?", (value, field))
                        db.commit()
                db.execute("INSERT INTO rulings VALUES ('fixture')")
                db.commit()
                with self.assertRaisesRegex(GeneratedOwnerCacheError, "row counts differ"):
                    pinned_database_identity(path, root=root)

    def test_owner_input_identity_is_content_bound_not_commit_bound(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            self._repository(root)
            spec, groups = self._fixture(root)
            first = owner_input_identity(
                spec,
                specs=(spec,),
                input_groups=groups,
                root=root,
                database=None,
            )
            subprocess.run(
                ["git", "commit", "--allow-empty", "-qm", "metadata only"],
                cwd=root,
                check=True,
            )
            second = owner_input_identity(
                spec,
                specs=(spec,),
                input_groups=groups,
                root=root,
                database=None,
            )
            self.assertEqual(first.fingerprint, second.fingerprint)

            (root / "src" / "value.py").write_text(
                "VALUE = 2\n", encoding="utf-8"
            )
            changed = owner_input_identity(
                spec,
                specs=(spec,),
                input_groups=groups,
                root=root,
                database=None,
            )
            self.assertNotEqual(first.fingerprint, changed.fingerprint)

    def test_owner_artifact_round_trip_fails_closed_on_corruption(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            self._repository(root)
            spec, groups = self._fixture(root)
            identity = owner_input_identity(
                spec,
                specs=(spec,),
                input_groups=groups,
                root=root,
                database=None,
            )
            artifact = root / "cache" / identity.fingerprint
            stored = store_owner_artifact(
                spec,
                identity,
                artifact_dir=artifact,
                root=root,
            )
            (root / "output.txt").write_text("stale\n", encoding="utf-8")
            restored = restore_owner_artifact(
                spec,
                identity,
                artifact_dir=artifact,
                root=root,
            )
            self.assertEqual(stored, restored)
            self.assertEqual("generated\n", (root / "output.txt").read_text(encoding="utf-8"))

            (artifact / "output.txt").write_text("corrupt\n", encoding="utf-8")
            with self.assertRaisesRegex(
                GeneratedOwnerCacheError,
                "missing or corrupt",
            ):
                restore_owner_artifact(
                    spec,
                    identity,
                    artifact_dir=artifact,
                    root=root,
                )

    def test_common_cache_restores_identical_inputs_in_another_worktree(self):
        with TemporaryDirectory() as raw:
            root = Path(raw) / "main"
            root.mkdir()
            self._repository(root)
            spec, groups = self._fixture(root)
            other = Path(raw) / "worktree"
            subprocess.run(["git", "worktree", "add", "--detach", "-q", str(other), "HEAD"], cwd=root, check=True)
            identity = owner_input_identity(spec, specs=(spec,), input_groups=groups, root=root, database=None)
            other_identity = owner_input_identity(spec, specs=(spec,), input_groups=groups, root=other, database=None)
            shared = repository_owner_cache_root(root=root)
            self.assertEqual(shared, repository_owner_cache_root(root=other))
            self.assertEqual(identity, other_identity)
            artifact = owner_cache_directory(shared, identity)
            store_owner_artifact(spec, identity, artifact_dir=artifact, root=root)
            (other / "output.txt").write_text("stale\n", encoding="utf-8")
            restore_owner_artifact(spec, other_identity, artifact_dir=artifact, root=other)
            self.assertEqual("generated\n", (other / "output.txt").read_text(encoding="utf-8"))
            (other / "src/value.py").write_text("VALUE = 2\n", encoding="utf-8")
            changed = owner_input_identity(spec, specs=(spec,), input_groups=groups, root=other, database=None)
            with self.assertRaisesRegex(GeneratedOwnerCacheError, "receipt is stale"):
                restore_owner_artifact(spec, changed, artifact_dir=artifact, root=other)

    def test_interrupted_publication_never_exposes_a_partial_cache_key(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            self._repository(root)
            spec, groups = self._fixture(root)
            identity = owner_input_identity(spec, specs=(spec,), input_groups=groups, root=root, database=None)
            artifact = owner_cache_directory(repository_owner_cache_root(root=root), identity)
            with mock.patch("scripts.generated_owner_cache.shutil.copyfile", side_effect=OSError("interrupted copy")):
                with self.assertRaisesRegex(OSError, "interrupted copy"):
                    store_owner_artifact(spec, identity, artifact_dir=artifact, root=root)
            self.assertFalse(artifact.exists())
            self.assertEqual([], list(artifact.parent.iterdir()))
            self.assertEqual("generated\n", (root / "output.txt").read_text(encoding="utf-8"))

    def test_same_key_concurrent_publication_is_immutable(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            self._repository(root)
            spec, groups = self._fixture(root)
            identity = owner_input_identity(spec, specs=(spec,), input_groups=groups, root=root, database=None)
            artifact = owner_cache_directory(repository_owner_cache_root(root=root), identity)
            with ThreadPoolExecutor(max_workers=2) as workers:
                results = [workers.submit(store_owner_artifact, spec, identity, artifact_dir=artifact, root=root) for _ in range(2)]
                self.assertEqual(results[0].result(), results[1].result())
            (root / "output.txt").write_text("different result\n", encoding="utf-8")
            with self.assertRaisesRegex(GeneratedOwnerCacheError, "contradicts immutable cache"):
                store_owner_artifact(spec, identity, artifact_dir=artifact, root=root)
            self.assertEqual("generated\n", (artifact / "output.txt").read_text(encoding="utf-8"))

    def test_publication_guard_refuses_inputs_changed_during_cache_copy(self):
        import shutil

        with TemporaryDirectory() as raw:
            root = Path(raw)
            self._repository(root)
            spec, groups = self._fixture(root)
            identity = owner_input_identity(spec, specs=(spec,), input_groups=groups, root=root, database=None)
            artifact = owner_cache_directory(repository_owner_cache_root(root=root), identity)
            copyfile = shutil.copyfile

            def change_during_copy(source, destination):
                result = copyfile(source, destination)
                (root / "src/value.py").write_text("VALUE = 2\n", encoding="utf-8")
                return result

            def unchanged_inputs():
                current = owner_input_identity(spec, specs=(spec,), input_groups=groups, root=root, database=None)
                if current != identity:
                    raise GeneratedOwnerCacheError("inputs changed before publication")

            with mock.patch("scripts.generated_owner_cache.shutil.copyfile", side_effect=change_during_copy):
                with self.assertRaisesRegex(GeneratedOwnerCacheError, "inputs changed before publication"):
                    store_owner_artifact(spec, identity, artifact_dir=artifact, root=root, before_publish=unchanged_inputs)
            self.assertFalse(artifact.exists())
            self.assertEqual([], list(artifact.parent.iterdir()))

    def test_corrupt_later_payload_does_not_install_earlier_payload(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            self._repository(root)
            spec, groups = self._fixture(root)
            spec = replace(spec, outputs=("first.txt", "second.txt"))
            for name in spec.outputs:
                (root / name).write_text("generated\n", encoding="utf-8")
            identity = owner_input_identity(spec, specs=(spec,), input_groups=groups, root=root, database=None)
            artifact = root / "cache"
            store_owner_artifact(spec, identity, artifact_dir=artifact, root=root)
            for name in spec.outputs:
                (root / name).write_text("keep candidate\n", encoding="utf-8")
            (artifact / "second.txt").write_text("corrupt\n", encoding="utf-8")
            with self.assertRaisesRegex(GeneratedOwnerCacheError, "missing or corrupt"):
                restore_owner_artifact(spec, identity, artifact_dir=artifact, root=root)
            self.assertEqual(["keep candidate\n"] * 2, [(root / name).read_text(encoding="utf-8") for name in spec.outputs])

    def test_git_normalization_mismatch_is_rejected_before_install(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            self._repository(root)
            spec, groups = self._fixture(root)
            identity = owner_input_identity(spec, specs=(spec,), input_groups=groups, root=root, database=None)
            artifact = root / "cache"
            store_owner_artifact(spec, identity, artifact_dir=artifact, root=root)
            receipt_path = artifact / "_owner_receipt.json"
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            receipt["outputs"]["output.txt"]["git_blob_oid"] = "f" * 40
            receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
            (root / "output.txt").write_text("keep candidate\n", encoding="utf-8")
            with self.assertRaisesRegex(GeneratedOwnerCacheError, "normalization changed"):
                restore_owner_artifact(spec, identity, artifact_dir=artifact, root=root)
            self.assertEqual("keep candidate\n", (root / "output.txt").read_text(encoding="utf-8"))

    def test_cache_restore_rejects_redirected_output_destination(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            self._repository(root)
            spec, groups = self._fixture(root)
            if os.name == "nt":
                spec = replace(spec, outputs=("redirect/output.txt",))
                (root / "redirect").mkdir()
                (root / "output.txt").rename(root / spec.outputs[0])
            identity = owner_input_identity(spec, specs=(spec,), input_groups=groups, root=root, database=None)
            artifact = root / "cache"
            store_owner_artifact(spec, identity, artifact_dir=artifact, root=root)
            outside = root / "unrelated" / "output.txt"
            outside.parent.mkdir()
            outside.write_text("keep unrelated\n", encoding="utf-8")
            target = root / spec.outputs[0]
            target.unlink()
            if os.name == "nt":
                import _winapi
                target.parent.rmdir()
                _winapi.CreateJunction(str(outside.parent), str(target.parent))
            else:
                target.symlink_to(outside)
            self.assertEqual(outside.resolve(), target.resolve())
            with self.assertRaisesRegex(GeneratedOwnerCacheError, "destination is redirected"):
                restore_owner_artifact(spec, identity, artifact_dir=artifact, root=root)
            self.assertEqual("keep unrelated\n", outside.read_text(encoding="utf-8"))

    def test_corrupt_matching_cache_is_not_overwritten_by_publication(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            self._repository(root)
            spec, groups = self._fixture(root)
            identity = owner_input_identity(spec, specs=(spec,), input_groups=groups, root=root, database=None)
            artifact = root / "cache"
            store_owner_artifact(spec, identity, artifact_dir=artifact, root=root)
            (artifact / "output.txt").write_text("corrupt\n", encoding="utf-8")
            with self.assertRaisesRegex(GeneratedOwnerCacheError, "missing or corrupt"):
                store_owner_artifact(spec, identity, artifact_dir=artifact, root=root)
            self.assertEqual("corrupt\n", (artifact / "output.txt").read_text(encoding="utf-8"))

    def test_cache_lease_is_bounded_never_stolen_by_age_and_released_on_error(self):
        with TemporaryDirectory() as raw:
            artifact = Path(raw) / "owner" / ("a" * 64)
            lease = artifact.with_name(f".{artifact.name}.lease")
            with owner_cache_lease(artifact):
                os.utime(lease, (1, 1))
                with self.assertRaises(OwnerCacheBusy):
                    with owner_cache_lease(artifact):
                        self.fail("A held lease must not be stolen")
            self.assertFalse(lease.exists())
            with self.assertRaisesRegex(RuntimeError, "failed producer"):
                with owner_cache_lease(artifact):
                    raise RuntimeError("failed producer")
            self.assertFalse(lease.exists())
            for timeout in (-1, 31):
                with self.assertRaises(ValueError):
                    with owner_cache_lease(artifact, timeout_seconds=timeout):
                        self.fail("Unbounded lease waits are invalid")

    def test_cache_lease_does_not_remove_a_replaced_lease(self):
        with TemporaryDirectory() as raw:
            artifact = Path(raw) / ("a" * 64)
            lease = artifact.with_name(f".{artifact.name}.lease")
            with owner_cache_lease(artifact):
                lease.write_text("different owner\n", encoding="utf-8")
            self.assertEqual("different owner\n", lease.read_text(encoding="utf-8"))

    def test_receipt_rebind_rejects_dirty_source_at_the_same_head(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            self._repository(root)
            spec, groups = self._fixture(root)
            identity = owner_input_identity(spec, specs=(spec,), input_groups=groups, root=root, database=None)
            receipt = build_owner_receipt(spec, identity, root=root)
            self.assertEqual(identity, revalidate_owner_receipt(spec, receipt, specs=(spec,), input_groups=groups, root=root))
            (root / "src/value.py").write_text("VALUE = 2\n", encoding="utf-8")
            with self.assertRaisesRegex(GeneratedOwnerCacheError, "receipt is stale"):
                revalidate_owner_receipt(spec, receipt, specs=(spec,), input_groups=groups, root=root)

    def test_receipt_rebind_requires_current_database_builder_attestation(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            self._repository(root)
            spec, groups = self._fixture(root)
            for relative in _DATABASE_BUILDER_INPUTS:
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                if not path.exists():
                    path.write_text(relative + "\n", encoding="utf-8")
            spec = replace(spec, database_identity="pinned-card-database")
            with mock.patch("scripts.generated_owner_cache.pinned_database_identity", return_value="b" * 64):
                identity = owner_input_identity(spec, specs=(spec,), input_groups=groups, root=root, database=root / "pinned.sqlite3")
            receipt = build_owner_receipt(spec, identity, root=root)
            attestation = database_builder_input_fingerprint(root=root)
            self.assertEqual(identity, revalidate_owner_receipt(spec, receipt, specs=(spec,), input_groups=groups, root=root, attested_database_builder_fingerprint=attestation))
            with self.assertRaisesRegex(GeneratedOwnerCacheError, "attestation is missing or stale"):
                revalidate_owner_receipt(spec, receipt, specs=(spec,), input_groups=groups, root=root)
            (root / "rules/manifest.json").write_text("changed pin\n", encoding="utf-8")
            with self.assertRaisesRegex(GeneratedOwnerCacheError, "attestation is missing or stale"):
                revalidate_owner_receipt(spec, receipt, specs=(spec,), input_groups=groups, root=root, attested_database_builder_fingerprint=attestation)
            with mock.patch("scripts.generated_owner_cache.pinned_database_identity", return_value="c" * 64):
                with self.assertRaisesRegex(GeneratedOwnerCacheError, "receipt is stale"):
                    revalidate_owner_receipt(spec, receipt, specs=(spec,), input_groups=groups, root=root, database=root / "pinned.sqlite3")

    def test_repository_manifest_declares_safe_input_closures(self):
        specs = load_manifest()
        groups = load_input_groups()
        cacheable = [spec for spec in specs if spec.reuse_policy == "safe"]

        self.assertGreaterEqual(len(cacheable), 10)
        self.assertTrue(groups.groups)
        for spec in cacheable:
            self.assertTrue(spec.input_groups or spec.input_paths)
            self.assertTrue(spec.implementation_inputs)
            self.assertNotEqual("manual", spec.execution_class)
        architecture = next(
            spec for spec in specs if spec.id == "architecture-audit"
        )
        compact_dependencies = next(
            spec
            for spec in specs
            if spec.id == "compact-ci-card-dependencies"
        )
        compiler_corpus = next(
            spec for spec in specs if spec.id == "compiler-corpus-coverage"
        )
        ci_escape = next(
            spec for spec in specs if spec.id == "ci-escape-report"
        )
        self.assertIn(
            "quorune/semantic_packs/**/*.json",
            groups.patterns("rules-source"),
        )
        self.assertIn("rules-source", architecture.input_groups)
        self.assertIn("rules-source", compiler_corpus.input_groups)
        self.assertEqual(
            "semantic_imports",
            compiler_corpus.implementation_import_policy,
        )
        compiler_inputs = set(
            resolved_worktree_inputs(
                compiler_corpus,
                specs=specs,
                input_groups=groups,
                root=ROOT,
            )
        )
        self.assertIn("quorune/oracle_ir.py", compiler_inputs)
        # Target/effect assurance follows live trigger and observer owners.
        self.assertIn(
            "quorune/characteristic_evaluation_host.py",
            compiler_inputs,
        )
        self.assertNotIn("server/app.py", compiler_inputs)
        self.assertIn("tests-source", architecture.input_groups)
        self.assertIn("tests/**/*.json", groups.patterns("tests-source"))
        self.assertIn("tests-source", compact_dependencies.input_groups)
        self.assertIn("web/tests/**/*.ts", architecture.input_paths)
        architecture_inputs = set(
            resolved_worktree_inputs(
                architecture,
                specs=specs,
                input_groups=groups,
                root=ROOT,
            )
        )
        self.assertIn(
            "scripts/work_selection_cohort_measurements.py",
            architecture_inputs,
        )
        self.assertIn("web-source", architecture.input_groups)
        self.assertIn("web/src/**/*.tsx", groups.patterns("web-source"))
        self.assertIn(
            "platform/ci-escape-source.json",
            ci_escape.input_paths,
        )
        self.assertIn(
            "platform/ci-escape-source.json",
            resolved_worktree_inputs(
                ci_escape,
                specs=specs,
                input_groups=groups,
                root=ROOT,
            ),
        )

    def test_automatic_plan_inherits_unchanged_owner_without_generation(self):
        selected = GeneratorSpec(
            id="selected-owner",
            depends_on=(),
            outputs=("selected.txt",),
            check=("selected.py", "--check"),
            write=("selected.py", "--write"),
            write_with_database=None,
            write_policy="automatic",
            input_groups=("source",),
            implementation_inputs=("selected.py",),
            database_identity="none",
            execution_class="foundation",
            reuse_policy="safe",
        )
        identity = mock.Mock(fingerprint="a" * 64)
        artifact_receipt = mock.Mock(outputs=(("selected.txt", "hash", "blob"),))
        artifact_receipt.to_dict.return_value = {"owner": "selected-owner"}
        local = ROOT / "local"
        local.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=local) as raw, mock.patch(
            "scripts.cloud_generated_artifacts.load_manifest",
            return_value=(selected,),
        ), mock.patch(
            "scripts.cloud_generated_artifacts._owner_identity",
            return_value=identity,
        ), mock.patch(
            "scripts.cloud_generated_artifacts.owner_cache_directory",
            return_value=Path(raw) / "cache-miss",
        ), mock.patch(
            "scripts.cloud_generated_artifacts.store_owner_artifact",
            return_value=artifact_receipt,
        ), mock.patch(
            "scripts.cloud_generated_artifacts._run"
        ) as runner, mock.patch(
            "scripts.cloud_generated_artifacts._copy_outputs",
            return_value={"selected.txt": "hash"},
        ), mock.patch(
            "scripts.cloud_generated_artifacts._source_commit",
            return_value="b" * 40,
        ), mock.patch(
            "scripts.cloud_generated_artifacts.tracked_worktree_source_fingerprint",
            return_value="source",
        ), mock.patch(
            "scripts.cloud_generated_artifacts._snapshot_metadata",
            return_value={},
        ):
            receipt = run_owner(
                "selected-owner",
                str(Path(raw) / "stage"),
                None,
                affected_owners_json="[]",
            )

        self.assertEqual("inherited", receipt["execution"])
        self.assertEqual(
            ["check:selected-owner"],
            [call.args[0] for call in runner.call_args_list],
        )

    def test_automatic_plan_regenerates_stale_inherited_owner(self):
        selected = GeneratorSpec(
            id="selected-owner",
            depends_on=(),
            outputs=("selected.txt",),
            check=("selected.py", "--check"),
            write=("selected.py", "--write"),
            write_with_database=None,
            write_policy="automatic",
            input_groups=("source",),
            implementation_inputs=("selected.py",),
            database_identity="none",
            execution_class="foundation",
            reuse_policy="safe",
        )
        identity = mock.Mock(fingerprint="a" * 64)
        artifact_receipt = mock.Mock(outputs=(("selected.txt", "hash", "blob"),))
        artifact_receipt.to_dict.return_value = {"owner": "selected-owner"}
        local = ROOT / "local"
        local.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=local) as raw, mock.patch(
            "scripts.cloud_generated_artifacts.load_manifest",
            return_value=(selected,),
        ), mock.patch(
            "scripts.cloud_generated_artifacts._owner_identity",
            return_value=identity,
        ), mock.patch(
            "scripts.cloud_generated_artifacts.owner_cache_directory",
            return_value=Path(raw) / "cache-miss",
        ), mock.patch(
            "scripts.cloud_generated_artifacts.store_owner_artifact",
            return_value=artifact_receipt,
        ), mock.patch(
            "scripts.cloud_generated_artifacts._run",
            side_effect=(
                CloudGeneratedArtifactError("inherited output is stale"),
                None,
                None,
            ),
        ) as runner, mock.patch(
            "scripts.cloud_generated_artifacts._copy_outputs",
            return_value={"selected.txt": "hash"},
        ), mock.patch(
            "scripts.cloud_generated_artifacts._source_commit",
            return_value="b" * 40,
        ), mock.patch(
            "scripts.cloud_generated_artifacts.tracked_worktree_source_fingerprint",
            return_value="source",
        ), mock.patch(
            "scripts.cloud_generated_artifacts._snapshot_metadata",
            return_value={},
        ):
            receipt = run_owner(
                "selected-owner",
                str(Path(raw) / "stage"),
                None,
                affected_owners_json="[]",
            )

        self.assertEqual("generated", receipt["execution"])
        self.assertEqual(
            ["check:selected-owner", "selected-owner", "check:selected-owner"],
            [call.args[0] for call in runner.call_args_list],
        )

    def test_migration_plan_and_compiler_sentinel_fail_conservatively(self):
        with mock.patch(
            "scripts.generated_owner_cache._manifest_at_ref",
            side_effect=GeneratedOwnerCacheError(
                "legacy manifest has no input closure"
            ),
        ):
            plan = affected_owner_plan(base_ref="origin/main", root=ROOT)
        sentinel = compiler_identity_status(base_ref="origin/main", root=ROOT)

        self.assertEqual(
            "base-manifest-has-no-input-closure",
            plan["reason"],
        )
        self.assertTrue(plan["database_required"])
        self.assertIn("compiler-corpus-coverage", plan["owners"])
        self.assertTrue(sentinel["ok"], json.dumps(sentinel, sort_keys=True))

    def test_compiler_semantic_closure_does_not_follow_package_exports(self):
        sources = {
            "scripts/generate.py": (
                "from quorune.compiler.worker import compile_card\n"
            ),
            "quorune/compiler/worker.py": "from quorune import public_api\n",
            "quorune/__init__.py": "from quorune.runtime import execute\n",
            "quorune/runtime.py": "def execute(): pass\n",
        }
        available = set(sources)

        owner_closure = _python_import_closure(
            {"scripts/generate.py"},
            available=available,
            read_text=sources.__getitem__,
        )
        semantic_closure = _python_import_closure(
            {"scripts/generate.py"},
            available=available,
            read_text=sources.__getitem__,
            traverse_package_initializers=False,
        )

        self.assertIn("quorune/runtime.py", owner_closure)
        self.assertIn("quorune/__init__.py", semantic_closure)
        self.assertNotIn("quorune/runtime.py", semantic_closure)

        sources["quorune/compiler/worker.py"] = (
            "from quorune.runtime import execute\n"
        )
        direct_semantic_closure = _python_import_closure(
            {"scripts/generate.py"},
            available=available,
            read_text=sources.__getitem__,
            traverse_package_initializers=False,
        )
        self.assertIn("quorune/runtime.py", direct_semantic_closure)

    def test_owner_identity_applies_declared_semantic_import_policy(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            self._repository(root)
            for directory in (
                root / "scripts",
                root / "src",
                root / "quorune" / "compiler",
            ):
                directory.mkdir(parents=True, exist_ok=True)
            (root / "scripts" / "generate.py").write_text(
                "from quorune.compiler.worker import compile_card\n",
                encoding="utf-8",
            )
            (root / "quorune" / "compiler" / "worker.py").write_text(
                "from quorune import public_api\n",
                encoding="utf-8",
            )
            (root / "quorune" / "public_api.py").write_text(
                "VALUE = 1\n",
                encoding="utf-8",
            )
            (root / "quorune" / "__init__.py").write_text(
                "from quorune.runtime import execute\n",
                encoding="utf-8",
            )
            (root / "quorune" / "runtime.py").write_text(
                "def execute(): pass\n",
                encoding="utf-8",
            )
            (root / "src" / "policy.txt").write_text(
                "policy\n",
                encoding="utf-8",
            )
            (root / "output.txt").write_text(
                "generated\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(
                ["git", "commit", "-qm", "semantic closure fixture"],
                cwd=root,
                check=True,
            )
            spec = GeneratorSpec(
                id="compiler-fixture",
                depends_on=(),
                outputs=("output.txt",),
                check=("scripts/generate.py", "--check"),
                write=("scripts/generate.py", "--write"),
                write_with_database=None,
                write_policy="automatic",
                input_groups=("source",),
                implementation_inputs=("scripts/generate.py",),
                implementation_import_policy="semantic_imports",
                database_identity="none",
                execution_class="corpus",
                reuse_policy="safe",
            )
            groups = GeneratedArtifactInputGroups(
                groups=(("source", ("src/**/*.txt",)),)
            )
            semantic = resolved_worktree_inputs(
                spec,
                specs=(spec,),
                input_groups=groups,
                root=root,
            )
            runtime = resolved_worktree_inputs(
                replace(spec, implementation_import_policy="runtime_imports"),
                specs=(spec,),
                input_groups=groups,
                root=root,
            )
        self.assertIn("quorune/__init__.py", semantic)
        self.assertNotIn("quorune/runtime.py", semantic)
        self.assertIn("quorune/runtime.py", runtime)

    def test_remote_reuse_requires_completed_same_repository_workflow(self):
        responses = {
            "repos/acme/quorune/actions/artifacts?name=owner-key&per_page=100": {
                "artifacts": [
                    {
                        "created_at": "2026-08-21T03:00:00Z",
                        "expired": False,
                        "workflow_run": {"id": 30},
                    },
                    {
                        "created_at": "2026-08-21T02:00:00Z",
                        "expired": False,
                        "workflow_run": {"id": 20},
                    },
                    {
                        "created_at": "2026-08-21T01:00:00Z",
                        "expired": False,
                        "workflow_run": {"id": 10},
                    },
                ]
            },
            "repos/acme/quorune/actions/runs/30": {
                "status": "in_progress",
                "conclusion": None,
                "path": ".github/workflows/generated-artifacts.yml",
                "head_repository": {"full_name": "acme/quorune"},
            },
            "repos/acme/quorune/actions/runs/20": {
                "status": "completed",
                "conclusion": "success",
                "path": ".github/workflows/generated-artifacts.yml",
                "head_repository": {"full_name": "fork/quorune"},
            },
            "repos/acme/quorune/actions/runs/10": {
                "status": "completed",
                "conclusion": "failure",
                "path": ".github/workflows/generated-artifacts.yml",
                "head_repository": {"full_name": "acme/quorune"},
            },
        }

        self.assertEqual(
            10,
            find_reusable_run(
                artifact_name="owner-key",
                repository="acme/quorune",
                fetch_json=responses.__getitem__,
            ),
        )

    def test_reusable_artifact_lookup_accepts_ci_caller_referencing_generator(self):
        from scripts.find_reusable_workflow_artifact import find_reusable_run

        responses = {
            "repos/acme/quorune/actions/artifacts?name=owner-key&per_page=100": {
                "artifacts": [
                    {"created_at": "2026-08-21T05:00:00Z", "expired": False, "workflow_run": {"id": 50}},
                    {"created_at": "2026-08-21T04:00:00Z", "expired": False, "workflow_run": {"id": 40}},
                    {"created_at": "2026-08-21T03:00:00Z", "expired": False, "workflow_run": {"id": 30}},
                    {"created_at": "2026-08-21T02:00:00Z", "expired": False, "workflow_run": {"id": 20}},
                ]
            },
            "repos/acme/quorune/actions/runs/50": {
                "status": "completed", "conclusion": "success",
                "path": ".github/workflows/other.yml",
                "referenced_workflows": [{"path": ".github/workflows/generated-artifacts.yml"}],
                "head_repository": {"full_name": "acme/quorune"},
            },
            "repos/acme/quorune/actions/runs/40": {
                "status": "completed", "conclusion": "success",
                "path": ".github/workflows/ci.yml",
                "referenced_workflows": [],
                "head_repository": {"full_name": "acme/quorune"},
            },
            "repos/acme/quorune/actions/runs/30": {
                "status": "completed", "conclusion": "success",
                "path": ".github/workflows/ci.yml",
                "referenced_workflows": [{"path": "acme/quorune/.github/workflows/generated-artifacts.yml@refs/heads/main"}],
                "head_repository": {"full_name": "fork/quorune"},
            },
            "repos/acme/quorune/actions/runs/20": {
                "status": "completed", "conclusion": "success",
                "path": ".github/workflows/ci.yml",
                "referenced_workflows": [{"path": "acme/quorune/.github/workflows/generated-artifacts.yml@refs/heads/main"}],
                "head_repository": {"full_name": "acme/quorune"},
            },
        }
        self.assertEqual(
            20,
            find_reusable_run(
                artifact_name="owner-key",
                repository="acme/quorune",
                fetch_json=responses.__getitem__,
            ),
        )

    def test_owner_input_identity_excludes_local_receipts_and_native_binaries(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            self._repository(root)
            spec, _groups = self._fixture(root)
            broad_spec = replace(spec, input_groups=(), input_paths=("*", "**/*"))
            empty_groups = GeneratedArtifactInputGroups(groups=(("empty", ("nonexistent/*.py",)),))
            baseline = owner_input_identity(
                broad_spec, specs=(broad_spec,), input_groups=empty_groups, root=root, database=None,
            )
            (root / "local" / "cloud-receipts" / "owners").mkdir(parents=True)
            (root / "local" / "cloud-receipts" / "owners" / "fixture-owner.json").write_text("{}\n", encoding="utf-8")
            (root / "_cloud" / "owners").mkdir(parents=True)
            (root / "_cloud" / "owners" / "old.json").write_text("{}\n", encoding="utf-8")
            (root / "_quorune_rules_native.cp312-win_amd64.pyd").write_bytes(b"binary")
            (root / "_quorune_rules_native.cpython-312-x86_64-linux-gnu.so").write_bytes(b"so")
            after = owner_input_identity(
                broad_spec, specs=(broad_spec,), input_groups=empty_groups, root=root, database=None,
            )
            self.assertEqual(baseline.fingerprint, after.fingerprint)


if __name__ == "__main__":
    unittest.main()
