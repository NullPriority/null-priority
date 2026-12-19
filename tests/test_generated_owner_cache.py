from __future__ import annotations

from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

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
    _python_import_closure,
    _ref_text_cache,
    affected_owner_plan,
    propagated_affected_owner_ids,
    compiler_identity_status,
    owner_input_identity,
    resolved_worktree_inputs,
    restore_owner_artifact,
    store_owner_artifact,
)
from scripts.cloud_generated_artifacts import (
    CloudGeneratedArtifactError,
    run_owner,
)
from scripts.find_reusable_workflow_artifact import find_reusable_run


class GeneratedOwnerCacheTests(unittest.TestCase):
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
        artifact_receipt = mock.Mock()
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
        artifact_receipt = mock.Mock()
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
