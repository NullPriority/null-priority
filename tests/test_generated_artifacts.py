from __future__ import annotations

import copy
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from scripts.finalize_generated import (
    GeneratedFinalizationError,
    POST_CHECKS,
    check_all,
    check_assembled,
    changed_generated_outputs,
    stabilization_ids,
    write_until_stable,
)
from scripts.cloud_generated_artifacts import (
    CloudGeneratedArtifactError,
    _git_blob_oid,
    install_bundle,
    run_owner,
    stage_bundle,
)
from scripts.update_compiler_corpus_coverage import (
    CompilerCorpusCoverageError,
    validate_reports,
    validate_trigger_contracts,
)
from scripts.update_rules_derived import _normalized_generated_bytes
from scripts.generated_artifacts import (
    GeneratedArtifactDiscoverySpec,
    GeneratedArtifactManifestError,
    GeneratorSpec,
    ROOT,
    all_outputs,
    artifact_outputs,
    discover_tracked_generated_artifacts,
    load_manifest,
    parse_discovery,
    parse_manifest,
    topological_order,
    tracked_outputs,
    validate_manifest_completeness,
)
from scripts.demo_four_player_protocol import validate_protocol_output
from scripts.install_dev_hooks import (
    HookInstallationError,
    check as check_hooks,
    install as install_hooks,
)
from scripts.validate_generated_web_types import validate as validate_web_types
from quorune.oracle_ir import ORACLE_COMPILER_VERSION
from quorune.compiler.target_effect_corpus_assurance import (
    SEQUENCE_TEMPLATE_ID,
    STANDALONE_TEMPLATE_ID,
    TargetEffectCorpusCollector,
)
from quorune.rules.capabilities import load_default_capability_registry


class SharedCompilerCensusTests(unittest.TestCase):
    def test_parallel_census_preserves_order_and_rejects_wrong_authority(self):
        from scripts import update_compiler_corpus_coverage as updater

        registry = load_default_capability_registry()
        samples = tuple(self.database().iter_cards())
        records = tuple(replace(samples[i % len(samples)], oracle_id=f"ordered-{i}") for i in range(34))
        before = list(updater._ordered_irs(iter(records), registry, 1))
        after = list(updater._ordered_irs(iter(records), registry, 2))
        self.assertEqual(before, after)
        with self.assertRaisesRegex(CompilerCorpusCoverageError, "authority"):
            updater._compile_group(records, ("wrong", registry.fingerprint, registry.evidence_fingerprint))
        for value in (0, -1, True, 9):
            with self.assertRaises(ValueError):
                list(updater._ordered_irs(records, registry, value))

    def test_paired_contract_generation_and_validation_remain_independent(self):
        from quorune.compiler import target_effect_corpus_assurance as assurance
        from scripts import update_compiler_corpus_coverage as updater

        with mock.patch.object(updater, "CardDatabase", return_value=self.database()), mock.patch.object(
            assurance, "synthetic_target_effect_contract", wraps=assurance.synthetic_target_effect_contract,
        ) as contract:
            reports = updater._generate(Path("unused"))
            self.assertEqual(1, contract.call_count)
            full = reports["oracle_full"]["target_effect_corpus_assurance"]
            legal = reports["oracle_commander"]["target_effect_corpus_assurance"]
            self.assertIsNot(full["synthetic_contract"], legal["synthetic_contract"])
            validate_reports(reports)
            self.assertEqual(2, contract.call_count)
            legal["synthetic_contract"].clear()
            legal["fingerprint"] = assurance._sha256({k: v for k, v in legal.items() if k != "fingerprint"})
            with self.assertRaisesRegex(CompilerCorpusCoverageError, "contract is stale"):
                validate_reports(reports)
            self.assertEqual(3, contract.call_count)

    def test_shared_assurance_parses_each_body_once_and_rechecks_changes(self):
        from quorune.compiler import target_effect_corpus_assurance as assurance
        from quorune.compiler.corpus_reporting import _OracleCoverageCollector
        from quorune.oracle_ir import compile_oracle_card

        registry = load_default_capability_registry()
        profile = "commander_review"
        db = self.database()

        def collector(scope=profile):
            return _OracleCoverageCollector(capability_registry=registry, capability_profile=scope)

        full, legal, independent, independent_legal = (collector() for _ in range(4))
        record = replace(next(db.iter_cards()), oracle_text="Target creature gets +3/+3 until end of turn.")
        excluded = replace(record, oracle_id="fixture:excluded", legalities={"commander": "banned"})
        for card in (excluded, record):
            ir = compile_oracle_card(card, capability_registry=registry, capability_profile=profile)
            independent.observe(card, ir)
            if card is record:
                independent_legal.observe(card, ir)
            with mock.patch.object(assurance, "_compiled_source_template",
                                   wraps=assurance._compiled_source_template) as parse:
                full.observe(card, ir, also=legal if card is record else None)
                self.assertEqual(1, parse.call_count)
        for combined, separate, is_legal in ((full, independent, False), (legal, independent_legal, True)):
            self.assertEqual(separate.report(db, commander_legal_only=is_legal),
                             combined.report(db, commander_legal_only=is_legal))
        self.assertEqual(2, len(full.target_effect_assurance._observations))
        self.assertEqual(1, len(legal.target_effect_assurance._observations))
        with self.assertRaises(ValueError):
            full.observe(record, ir, also=collector("traditional"))
        face, = ir.faces
        node, = face.nodes
        for altered in (replace(node, effects=()), replace(node, capability_dependencies=())):
            changed = replace(ir, faces=(replace(face, nodes=(altered,)),))
            with self.assertRaises(assurance.TargetEffectAssuranceError):
                full.observe(record, changed, also=legal)
        self.assertEqual(1, len(legal.target_effect_assurance._observations))

    def test_printed_trigger_scopes_reject_changed_events_and_lost_instructions(self):
        from quorune.oracle_ir import compile_oracle_card

        base = next(self.database().iter_cards())
        registry = load_default_capability_registry()
        for head, result, mutation in (
            ("Whenever you attack", "draw a card.", {"runtime_coverage": ()}),
            ("Whenever this creature deals combat damage to a player", "draw a card.",
             {"event_condition": {"any": [{"field": "combat", "op": "eq", "value": True},
                                          {"field": "target_kind", "op": "eq", "value": "player"}]}}),
            ("Whenever this creature deals combat damage to an opponent", "draw a card.",
             {"event_condition": {"all": [{"field": "combat", "op": "eq", "value": True},
                                          {"field": "target_kind", "op": "eq", "value": "player"}]}}),
            ("Whenever you draw a card", "you gain 1 life. This ability triggers only once each turn.",
             {"trigger_limit": None}),
            ("Whenever a source an opponent controls deals damage to you",
             "you may put that many +1/+1 counters on this creature.", {"event": "damage.received"}),
            ("Whenever you're dealt damage", "you may put that many +1/+1 counters on this creature.",
             {"event": "damage.dealt"}),
        ):
            with self.subTest(head=head):
                record = replace(base, type_line="Creature — Bear", power="2", toughness="2",
                                 oracle_text=f"{head}, {result}")
                ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                validate_trigger_contracts(ir)
                face, = ir.faces
                node, = face.nodes
                with self.assertRaisesRegex(CompilerCorpusCoverageError, record.oracle_id):
                    validate_trigger_contracts(replace(ir, faces=(replace(face, nodes=(replace(node, **mutation),)),)))
                if head == "Whenever you attack":
                    condition = {"field": "player", "op": "eq", "value": "$source.controller"}
                    declaration = replace(node, event="player.attacks", event_condition=condition, runtime_coverage=())
                    validate_trigger_contracts(replace(ir, faces=(replace(face, nodes=(declaration,)),)))
                    for invalid in (None, dict(condition, field="controller"), dict(condition, op="ne"),
                                    {"any": [condition, dict(condition, value="B")]}):
                        with self.assertRaisesRegex(CompilerCorpusCoverageError, "once"):
                            wrong = replace(declaration, event_condition=invalid)
                            validate_trigger_contracts(replace(ir, faces=(replace(face, nodes=(wrong,)),)))
                if node.event == "damage.received":
                    for nodes in ((), (replace(node, effects=()),), (replace(node, exact=False),)):
                        with self.assertRaisesRegex(CompilerCorpusCoverageError, "lost optional damage counters"):
                            validate_trigger_contracts(replace(ir, faces=(replace(face, nodes=nodes),)))

    def test_report_finalization_does_not_mutate_status_counter_identity(self):
        from quorune.compiler.corpus_reporting import _OracleCoverageCollector

        collector = _OracleCoverageCollector(capability_registry=None, capability_profile="traditional")
        collector.statuses["unresolved"] = 1
        first = collector.report(self.database())
        self.assertEqual(first, collector.report(self.database()))
        self.assertEqual({"unresolved":1}, dict(collector.statuses))

    def database(self):
        from quorune.carddb import CardRecord

        base = CardRecord(oracle_id="fixture:0", name="Census Witness", mana_cost="{U}",
            mana_value=1, type_line="Instant", oracle_text="Draw a card.",
            power=None, toughness=None, loyalty=None, defense=None, colors=("U",),
            color_identity=("U",), keywords=(), produced_mana=(), layout="normal",
            released_at="2026-01-01", legalities={"commander":"legal"}, faces=(), raw={})
        records = (
            base,
            replace(base, oracle_id="fixture:1", oracle_text="You gain 2 life.", legalities={"commander":"banned"}),
            replace(base, oracle_id="fixture:2", oracle_text="Draw a card.\nThe moon remembers this spell."),
            replace(base, oracle_id="fixture:3", layout="modal_dfc", faces=(
                {"name":"Census Front", "mana_cost":"{U}", "type_line":"Instant", "oracle_text":"Draw a card."},
                {"name":"Census Back", "mana_cost":"{U}", "type_line":"Instant", "oracle_text":"You gain 1 life."},
            )),
        )
        class Database:
            def __enter__(self): return self
            def __exit__(self, *_args): return None
            def iter_cards(self, *, commander_legal_only=False, limit=None):
                return iter([r for r in records if not commander_legal_only or r.legalities["commander"]=="legal"][:limit])
            def metadata(self):
                return {"schema_version":2,"card_count":4,"ruling_count":0,
                        "oracle_source_sha256":"a"*64,"rulings_source_sha256":"b"*64}
            def rulings(self, _record): return ()
        return Database()

    def test_four_census_views_share_one_parse_and_preserve_scope_and_faces(self):
        from scripts import update_compiler_corpus_coverage as updater

        database = self.database()
        with mock.patch.object(updater, "CardDatabase", return_value=database), mock.patch.object(
            updater, "compile_oracle_card", wraps=updater.compile_oracle_card
        ) as compiler:
            reports = updater._generate(Path("unused"))
        self.assertEqual(4, compiler.call_count)
        self.assertEqual(4, reports["oracle_full"]["total_oracle_ids"])
        self.assertEqual(3, reports["oracle_commander"]["total_oracle_ids"])
        self.assertEqual(5, reports["oracle_full"]["total_faces"])
        self.assertEqual({"exact":3,"partial":1}, reports["oracle_full"]["status_counts"])
        self.assertEqual(4, reports["program_full"]["cards_considered"])
        self.assertEqual(3, reports["program_commander"]["cards_considered"])
        self.assertEqual([], reports["program_full"]["failures"])
        self.assertGreater(reports["oracle_commander"]["material_residuals"], 0)
        self.assertFalse(reports["oracle_full"]["current_snapshot_complete"])
        validate_reports(reports)

    def test_shared_frontier_matches_standalone_bytes_without_recompiling(self):
        from quorune.compiler import unlock_frontier
        from scripts import update_card_unlock_frontier as owner
        from scripts import update_compiler_corpus_coverage as updater

        original = updater._compile_best_available_card_program_from_ir

        def compile_program(db, record, ir, **kwargs):
            if record.oracle_id in ("fixture:1", "fixture:2"):
                raise ValueError("construction boundary diagnostic")
            return original(db, record, ir, **kwargs)

        with TemporaryDirectory() as raw:
            root = Path(raw)
            shared = root / "frontier"
            outputs = {key: root / path.name for key, path in updater.OUTPUTS.items()}
            with (
                mock.patch.object(owner, "CardDatabase", return_value=self.database()),
                mock.patch.object(unlock_frontier, "_compile_best_available_card_program_from_ir", compile_program),
            ):
                expected = owner._build(Path("unused"), limit=None)
            with (
                mock.patch.object(os, "environ", dict(os.environ, QUORUNE_SHARED_FRONTIER_PATH=str(shared))),
                mock.patch("sys.argv", ["coverage", "--write", "--db", "unused"]),
                mock.patch.object(updater, "OUTPUTS", outputs),
                mock.patch.object(updater, "CardDatabase", return_value=self.database()),
                mock.patch.object(updater, "compile_oracle_card", wraps=updater.compile_oracle_card) as compiler,
                mock.patch.object(updater, "_compile_best_available_card_program_from_ir",
                                  side_effect=compile_program) as lower,
                mock.patch.object(unlock_frontier, "compile_oracle_card", side_effect=AssertionError),
                mock.patch.object(unlock_frontier, "_compile_best_available_card_program_from_ir",
                                  side_effect=AssertionError),
            ):
                self.assertEqual(0, updater.main())
                validate_reports(updater._load())
            self.assertEqual(4, compiler.call_count)
            self.assertEqual(4, lower.call_count)
            self.assertEqual(3, expected["cards_considered"])
            self.assertEqual(["fixture:2"], [r["oracle_id"] for r in expected["hard_construction_failures"]])
            self.assertEqual(owner._canonical_gzip(owner._canonical_report_bytes(expected)),
                             (shared / owner.JSON_GZIP_OUTPUT.name).read_bytes())
            self.assertEqual(owner.render_card_unlock_frontier_markdown(expected).encode("utf-8"),
                             (shared / owner.MARKDOWN_OUTPUT.name).read_bytes())

    def test_shared_frontier_rejects_census_drift_before_writing(self):
        from quorune.compiler.unlock_frontier import CardUnlockFrontierCollector
        from scripts import update_compiler_corpus_coverage as updater

        with TemporaryDirectory() as raw, mock.patch.object(
            updater, "CardDatabase", return_value=self.database()
        ), mock.patch.object(CardUnlockFrontierCollector, "observe"):
            with self.assertRaisesRegex(ValueError, "Oracle card count is stale"):
                updater._generate(Path("unused"), frontier_dir=Path(raw))
            self.assertEqual([], list(Path(raw).iterdir()))

    def test_compilation_errors_stay_in_their_selected_scope_and_do_not_erase_oracle_evidence(self):
        from scripts import update_compiler_corpus_coverage as updater

        original = updater._compile_best_available_card_program_from_ir
        for failing_id, commander_failures in (("fixture:1",0),("fixture:2",1)):
            def compile_program(db, record, ir, **kwargs):
                if record.oracle_id == failing_id:
                    raise ValueError("construction boundary diagnostic")
                return original(db, record, ir, **kwargs)
            with self.subTest(failing_id=failing_id), mock.patch.object(
                updater, "CardDatabase", return_value=self.database()
            ), mock.patch.object(updater, "_compile_best_available_card_program_from_ir", side_effect=compile_program):
                reports = updater._generate(Path("unused"))
                self.assertEqual(1, reports["program_full"]["status_counts"]["failed"])
                self.assertEqual(commander_failures, reports["program_commander"]["status_counts"].get("failed",0))
                self.assertEqual(failing_id, reports["program_full"]["failures"][0]["oracle_id"])
                self.assertEqual(4, reports["oracle_full"]["total_oracle_ids"])
                validate_reports(reports)


class GeneratedArtifactFinalizationTests(unittest.TestCase):
    def test_database_finalization_rejects_stale_transition_before_corpus_writer(self):
        with TemporaryDirectory() as raw:
            root = Path(raw);database = root / 'cards.sqlite3';database.write_bytes(b'fixture')
            spec = GeneratorSpec(id='corpus', depends_on=(), outputs=('corpus.txt',), check=('unused.py', '--check'), write=('unused.py', '--derived'),
                write_with_database=('unused.py', '--write', '--db', '{db}'), write_policy='database')
            calls = []
            def runner(identifier, command):
                calls.append(identifier)
                if identifier == 'pre-corpus-semantic-transition':return 1
                (root / 'corpus.txt').write_text('generated\n', encoding='utf-8');return 0
            with self.assertRaisesRegex(GeneratedFinalizationError, 'semantic.transition'):
                write_until_stable((spec,), database=database, include_manual=False, max_passes=3, root=root, runner=runner)
            self.assertEqual(['pre-corpus-semantic-transition'], calls)
            self.assertFalse((root / 'corpus.txt').exists())

    def test_rules_derived_rebuilds_stale_cached_index_metadata(self):
        from scripts import update_rules_derived as writer
        from quorune.rules_corpus import _json_hash
        original_load = writer._load
        pinned = original_load('rules/manifest.json')
        stale = copy.deepcopy(pinned)
        stale['mechanic_count'] = 0
        stale['derived_hashes']['rule-index.json'] = '0' * 64
        stale['derived_hashes']['mechanic-index.json'] = '0' * 64
        def load(relative):
            return copy.deepcopy(stale) if relative == 'rules/manifest.json' else original_load(relative)
        with mock.patch.object(writer, '_load', side_effect=load):
            outputs = writer.expected_outputs()
        result = json.loads(outputs['rules/manifest.json'])
        for name in ('rule-index.json', 'mechanic-index.json', 'glossary-index.json', 'dependency-graph.json'):
            self.assertEqual(_json_hash(original_load('rules/' + name)), result['derived_hashes'][name])
        self.assertEqual(len(original_load('rules/mechanic-index.json')['mechanics']), result['mechanic_count'])
        for key in ('source_sha256', 'source_url', 'effective_date', 'generated_at', 'card_data_snapshot'):
            self.assertEqual(pinned[key], result[key])

    def test_rules_derived_rejects_cross_snapshot_index_metadata(self):
        from scripts import update_rules_derived as writer
        manifest = writer._load('rules/manifest.json')
        documents = {name: writer._load('rules/' + name) for name in (
            'rule-index.json', 'mechanic-index.json', 'glossary-index.json', 'dependency-graph.json',
        )}
        for key, value in (('source_sha256', '0' * 64), ('effective_date', '2000-01-01')):
            invalid = copy.deepcopy(documents)
            invalid['mechanic-index.json'][key] = value
            with self.subTest(key=key), self.assertRaisesRegex(writer.RulesDerivedError, 'different pinned rules snapshot'):
                writer._pinned_manifest_metadata(manifest, invalid)

    def test_rules_derived_normalizes_platform_line_endings(self):
        with TemporaryDirectory() as raw:
            output = Path(raw) / "generated.json"
            output.write_bytes(b'{"ok":true}\r\n')

            self.assertEqual(
                b'{"ok":true}\n',
                _normalized_generated_bytes(output),
            )

    def test_cloud_installer_compares_git_normalized_line_endings(self):
        local = ROOT / "local"
        local.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=local) as raw:
            directory = Path(raw)
            lf = directory / "lf.json"
            crlf = directory / "crlf.json"
            lf.write_bytes(b'{"ok":true}\n')
            crlf.write_bytes(b'{"ok":true}\r\n')

            self.assertNotEqual(lf.read_bytes(), crlf.read_bytes())
            self.assertEqual(
                _git_blob_oid(lf, "coverage/mechanics-coverage.json"),
                _git_blob_oid(crlf, "coverage/mechanics-coverage.json"),
            )

    def test_cloud_owner_relies_on_dag_without_broad_dependency_checks(self):
        dependency = GeneratorSpec(
            id="manual-upstream",
            depends_on=(),
            outputs=("upstream.txt",),
            check=("upstream.py", "--check"),
            write=None,
            write_with_database=None,
            write_policy="manual",
        )
        selected = GeneratorSpec(
            id="selected-owner",
            depends_on=("manual-upstream",),
            outputs=("selected.txt",),
            check=("selected.py", "--check"),
            write=("selected.py", "--write"),
            write_with_database=None,
            write_policy="automatic",
        )
        local = ROOT / "local"
        local.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=local) as raw, mock.patch(
            "scripts.cloud_generated_artifacts.load_manifest",
            return_value=(dependency, selected),
        ), mock.patch(
            "scripts.cloud_generated_artifacts._run"
        ) as runner, mock.patch(
            "scripts.cloud_generated_artifacts._copy_outputs",
            return_value={"selected.txt": "hash"},
        ), mock.patch(
            "scripts.cloud_generated_artifacts._source_commit",
            return_value="a" * 40,
        ), mock.patch(
            "scripts.cloud_generated_artifacts.tracked_worktree_source_fingerprint",
            return_value="source-fingerprint",
        ), mock.patch(
            "scripts.cloud_generated_artifacts._snapshot_metadata",
            return_value={},
        ):
            receipt = run_owner(
                "selected-owner",
                str(Path(raw) / "selected"),
                None,
            )

        self.assertEqual(
            ["selected-owner", "check:selected-owner"],
            [call.args[0] for call in runner.call_args_list],
        )
        self.assertEqual("selected-owner", receipt["owner"])

    def test_cloud_bundle_round_trip_is_hash_and_commit_bound(self):
        from scripts import cloud_generated_artifacts as cloud

        with TemporaryDirectory() as raw:
            root = Path(raw)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.email", "bundle@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.name", "Bundle Test"], check=True)
            (root / "rules").mkdir()
            (root / "coverage").mkdir()
            (root / "local").mkdir()
            (root / "rules" / "manifest.json").write_text(
                json.dumps({"effective_date": "2026-11-06", "source_sha256": "a" * 64}),
                encoding="utf-8",
            )
            (root / "coverage" / "tracked.json").write_text('{"ok": true}\n', encoding="utf-8")
            (root / "coverage" / "artifact.json").write_text('{"report": true}\n', encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "rules/manifest.json", "coverage/tracked.json"], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-qm", "init"], check=True)
            specs = (
                GeneratorSpec(
                    id="tracked-owner", depends_on=(), outputs=("coverage/tracked.json",),
                    check=("unused.py", "--check"), write=("unused.py", "--write"),
                    write_with_database=None, write_policy="automatic", storage="tracked",
                ),
                GeneratorSpec(
                    id="artifact-owner", depends_on=(), outputs=("coverage/artifact.json",),
                    check=("unused.py", "--check"), write=("unused.py", "--write"),
                    write_with_database=None, write_policy="automatic", storage="artifact",
                ),
            )
            stage = root / "local" / "bundle"
            with (
                mock.patch.object(cloud, "os", environ={"GITHUB_SHA": subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], cwd=root, text=True,
                ).strip()}),
                mock.patch.object(cloud, "ROOT", root),
                mock.patch.object(cloud, "_LOCAL_ROOT", (root / "local").resolve()),
                mock.patch.object(cloud, "load_manifest", return_value=specs),
                mock.patch.object(cloud, "tracked_worktree_source_fingerprint", return_value="f" * 64),
            ):
                receipt = cloud.stage_bundle(str(stage))
                self.assertEqual(["coverage/tracked.json"], receipt["tracked_outputs"])
                self.assertEqual(["coverage/artifact.json"], receipt["artifact_outputs"])
                self.assertTrue((stage / "local" / "cloud-receipts" / "bundle.json").is_file())
                installed = cloud.install_bundle(
                    str(stage),
                    str(receipt["source_commit"]),
                    write_receipt=False,
                )
                self.assertEqual(2, receipt["output_count"])
                self.assertEqual([], installed["changed_outputs"])

                # Legacy _cloud/bundle.json fallback stays readable.
                legacy_path = stage / "_cloud" / "bundle.json"
                legacy_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(stage / "local" / "cloud-receipts" / "bundle.json"), str(legacy_path))
                legacy = cloud.install_bundle(str(stage), str(receipt["source_commit"]), write_receipt=False)
                self.assertTrue(legacy["ok"])

                receipt_path = root / "local" / "imported-receipt.json"
                with mock.patch.object(
                    cloud, "write_finalization_receipt", return_value=(receipt_path, object()),
                ) as writer:
                    imported = cloud.install_bundle(str(stage), str(receipt["source_commit"]))
                writer.assert_called_once()
                self.assertEqual(str(receipt_path), imported["finalization_receipt"])

                (stage / "coverage" / "artifact.json").write_bytes(b"corrupt")
                with self.assertRaisesRegex(CloudGeneratedArtifactError, "missing or corrupt"):
                    cloud.install_bundle(str(stage), str(receipt["source_commit"]), write_receipt=False)

    def test_cloud_bundle_staging_refuses_paths_outside_local(self):
        with TemporaryDirectory() as outside, mock.patch(
            "scripts.cloud_generated_artifacts._owner_receipt_inventory"
        ) as inventory:
            with self.assertRaisesRegex(
                CloudGeneratedArtifactError,
                "below local",
            ):
                stage_bundle(str(Path(outside) / "bundle"))
            inventory.assert_not_called()

    def test_compiler_corpus_reports_fail_closed_on_stale_source_or_counts(self):
        capabilities = load_default_capability_registry()
        snapshot = {"oracle_source_sha256": "a" * 64}

        def oracle(commander_only: bool, count: int) -> dict:
            return {
                "compiler_version": ORACLE_COMPILER_VERSION,
                "capability_profile": "commander_review",
                "capability_registry_fingerprint": capabilities.fingerprint,
                "capability_evidence_fingerprint": (
                    capabilities.evidence_fingerprint
                ),
                "card_data_snapshot": snapshot,
                "commander_legal_only": commander_only,
                "total_oracle_ids": count,
                "status_counts": {"exact": count},
                "target_effect_corpus_assurance": (
                    TargetEffectCorpusCollector().report(
                        compiler_version=ORACLE_COMPILER_VERSION,
                        capability_registry=capabilities,
                        capability_profile="commander_review",
                        card_data_snapshot=snapshot,
                        commander_legal_only=commander_only,
                    )
                ),
            }

        def program(commander_only: bool, count: int) -> dict:
            return {
                "compiler_version": ORACLE_COMPILER_VERSION,
                "profile": "commander_review",
                "capability_registry_fingerprint": capabilities.fingerprint,
                "capability_evidence_fingerprint": (
                    capabilities.evidence_fingerprint
                ),
                "card_data_snapshot": snapshot,
                "commander_legal_only": commander_only,
                "cards_considered": count,
                "status_counts": {"trusted": count},
            }

        reports = {
            "oracle_full": oracle(False, 4),
            "oracle_commander": oracle(True, 3),
            "program_full": program(False, 4),
            "program_commander": program(True, 3),
        }
        validate_reports(reports)

        stale = copy.deepcopy(reports)
        stale["program_commander"]["compiler_version"] = "oracle-ir-stale"
        with self.assertRaisesRegex(
            CompilerCorpusCoverageError, "compiler version is stale"
        ):
            validate_reports(stale)

        mismatched = copy.deepcopy(reports)
        mismatched["program_commander"]["cards_considered"] = 2
        with self.assertRaisesRegex(
            CompilerCorpusCoverageError, "card counts are inconsistent"
        ):
            validate_reports(mismatched)

        stale_assurance = copy.deepcopy(reports)
        stale_assurance["oracle_commander"][
            "target_effect_corpus_assurance"
        ]["grammar_source_fingerprint"] = "0" * 64
        with self.assertRaisesRegex(
            CompilerCorpusCoverageError,
            "fingerprint is stale",
        ):
            validate_reports(stale_assurance)

        from scripts.update_compiler_corpus_coverage import validate_commander_zero_failures

        failing_commander = copy.deepcopy(reports["program_commander"])
        failing_commander["status_counts"] = {
            **failing_commander.get("status_counts", {}),
            "failed": 1,
        }
        failing_commander["failures"] = [
            {
                "card_name": "Coming Attraction",
                "oracle_id": "5d9c7ca4-f735-4bee-b03f-4c0c76ee48ed",
                "error": "Unsupported semantic effect operation 'attraction_instruction'",
            }
        ]
        with self.assertRaisesRegex(
            CompilerCorpusCoverageError,
            r"Coming Attraction \(5d9c7ca4-f735-4bee-b03f-4c0c76ee48ed\)",
        ):
            validate_commander_zero_failures(failing_commander)
        validate_commander_zero_failures(reports["program_commander"])

    def test_download_bundle_binds_exact_commit_and_rejects_unsafe_archives(self):
        import io
        import zipfile
        from scripts import cloud_generated_artifacts as cloud

        sha = "a" * 40
        other = "b" * 40
        payload = {
            "artifacts": [
                {
                    "id": 10,
                    "name": f"generated-reports-{sha}",
                    "expired": True,
                    "archive_download_url": "https://example.invalid/expired",
                    "workflow_run": {"head_sha": sha},
                },
                {
                    "id": 20,
                    "name": f"generated-reports-{sha}",
                    "expired": False,
                    "archive_download_url": "https://example.invalid/wrong-sha",
                    "workflow_run": {"head_sha": other},
                },
                {
                    "id": 30,
                    "name": f"generated-reports-{sha}",
                    "expired": False,
                    "archive_download_url": "https://example.invalid/older",
                    "workflow_run": {"head_sha": sha},
                },
                {
                    "id": 40,
                    "name": f"generated-reports-{sha}",
                    "expired": False,
                    "archive_download_url": "https://example.invalid/newest",
                    "workflow_run": {"head_sha": sha},
                },
            ]
        }
        chosen = cloud.select_generated_bundle_artifact(payload, expected_commit=sha)
        self.assertEqual(40, chosen["id"])
        self.assertIsNone(
            cloud.select_generated_bundle_artifact(
                {"artifacts": payload["artifacts"][:2]}, expected_commit=sha
            )
        )

        for unsafe_name in ("../escape.json", "/abs.json", "C:/abs.json"):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as zf:
                info = zipfile.ZipInfo("safe.json")
                info.filename = unsafe_name
                zf.writestr(info, "{}")
            with TemporaryDirectory() as raw, self.assertRaises(
                cloud.CloudGeneratedArtifactError
            ):
                cloud._extract_bundle_archive(buf.getvalue(), Path(raw))

        # Verify backslash guard directly (zipfile writer normalizes \ on Windows).
        bs_buf = io.BytesIO()
        with zipfile.ZipFile(bs_buf, "w") as zf:
            zf.writestr("safe.json", "{}")
        bs_info = zipfile.ZipInfo("safe.json")
        bs_info.filename = "sub\\escape.json"
        with TemporaryDirectory() as raw, mock.patch.object(
            zipfile.ZipFile, "infolist", return_value=[bs_info]
        ), self.assertRaises(cloud.CloudGeneratedArtifactError):
            cloud._extract_bundle_archive(bs_buf.getvalue(), Path(raw))

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            info = zipfile.ZipInfo("link")
            info.external_attr = 0o120777 << 16
            zf.writestr(info, "target")
        with TemporaryDirectory() as raw, self.assertRaises(
            cloud.CloudGeneratedArtifactError
        ):
            cloud._extract_bundle_archive(buf.getvalue(), Path(raw))

        good = io.BytesIO()
        with zipfile.ZipFile(good, "w") as zf:
            zf.writestr("coverage/oracle-coverage.json", "{}")
        with TemporaryDirectory() as raw, mock.patch.object(
            cloud, "ROOT", Path(raw)
        ), mock.patch.object(
            cloud, "_LOCAL_ROOT", (Path(raw) / "local").resolve()
        ), mock.patch(
            "scripts.certification_receipt._github_json", return_value=payload
        ), mock.patch(
            "scripts.certification_receipt._github_request", return_value=good.getvalue()
        ), mock.patch.object(
            cloud, "install_bundle", return_value={"ok": True, "source_commit": sha}
        ) as install:
            result = cloud.download_bundle(
                repository="NullPriority/null-priority",
                expected_commit=sha,
                bundle_dir="local/cloud-download/bundle",
                token="tok",
                write_receipt=False,
            )
        self.assertEqual(40, result["artifact_id"])
        install.assert_called_once_with(
            str((Path(raw) / "local/cloud-download/bundle").resolve()),
            sha,
            write_receipt=False,
            database=None,
        )

    def test_tracked_target_effect_assurance_is_corpus_derived_and_nonempty(self):
        report_path = ROOT / "coverage" / "oracle-coverage-commander.json"
        if not report_path.is_file():
            specs = {spec.id: spec for spec in load_manifest()}
            self.assertEqual("artifact", specs["compiler-corpus-coverage"].storage)
            self.skipTest("Artifact-delivered oracle-coverage-commander.json is produced by generated-artifacts.yml")
        report = json.loads(report_path.read_text(encoding="utf-8"))
        assurance = report["target_effect_corpus_assurance"]
        dimensions = assurance["dimensions"]

        self.assertGreater(assurance["total_nodes"], 0)
        self.assertGreater(assurance["shape_count"], 0)
        self.assertEqual(
            {STANDALONE_TEMPLATE_ID, SEQUENCE_TEMPLATE_ID},
            set(dimensions["templates"]),
        )
        self.assertEqual(
            assurance["total_nodes"],
            sum(dimensions["templates"].values()),
        )
        self.assertEqual(
            assurance["total_nodes"],
            sum(shape["count"] for shape in assurance["shapes"]),
        )
        self.assertTrue(
            all(shape["representative_identities"] for shape in assurance["shapes"])
        )

    def test_generated_manifest_has_one_owner_and_dependency_order(self):
        specs = load_manifest()
        ordered = [spec.id for spec in topological_order(specs)]
        outputs = all_outputs(specs)

        self.assertEqual(len(outputs), len(set(outputs)))
        self.assertTrue(
            {
                "architecture-audit",
                "browser-protocol-bindings",
                "capability-evidence",
                "card-unlock-frontier",
                "ci-escape-report",
                "compiler-corpus-coverage",
                "continuous-effect-performance",
                "module-classifications",
                "pinned-rules-snapshot",
                "platform-status",
                "protocol-reference",
                "protocol-smoke-fixture",
                "reusable-pieces",
                "rules-derived",
                "rules-scheduler",
                "work-selection-cohort-measurements",
            }.issubset({spec.id for spec in specs})
        )
        self.assertLess(
            ordered.index("pinned-rules-snapshot"),
            ordered.index("rules-derived"),
        )
        self.assertLess(
            ordered.index("rules-derived"),
            ordered.index("rules-scheduler"),
        )
        self.assertLess(
            ordered.index("rules-derived"),
            ordered.index("compact-ci-card-dependencies"),
        )
        self.assertLess(
            ordered.index("rules-derived"),
            ordered.index("platform-status"),
        )
        self.assertLess(
            ordered.index("compiler-corpus-coverage"),
            ordered.index("card-unlock-frontier"),
        )
        self.assertLess(
            ordered.index("card-unlock-frontier"),
            ordered.index("work-selection-cohort-measurements"),
        )
        self.assertLess(
            ordered.index("work-selection-cohort-measurements"),
            ordered.index("rules-scheduler"),
        )
        self.assertLess(
            ordered.index("compiler-corpus-coverage"),
            ordered.index("platform-status"),
        )
        self.assertLess(
            ordered.index("platform-status"),
            ordered.index("architecture-audit"),
        )
        self.assertLess(
            ordered.index("module-classifications"),
            ordered.index("architecture-audit"),
        )
        self.assertLess(
            ordered.index("reusable-pieces"),
            ordered.index("architecture-audit"),
        )
        rules_owner = next(spec for spec in specs if spec.id == "rules-derived")
        self.assertIn("rules/conformance-cases.json", rules_owner.outputs)
        self.assertIn("mechanics/registry.json", rules_owner.outputs)
        self.assertIn("coverage/rules-coverage.md", rules_owner.outputs)
        architecture_owner = next(
            spec for spec in specs if spec.id == "architecture-audit"
        )
        self.assertNotIn(
            "platform/card-name-hash-index.json", architecture_owner.outputs
        )
        self.assertIsNone(architecture_owner.write_with_database)

    def test_every_discovered_generated_artifact_has_one_existing_owner(self):
        manifest = json.loads(
            (ROOT / "platform" / "generated-artifacts.json").read_text(
                encoding="utf-8"
            )
        )
        specs = parse_manifest(manifest)
        discovery = parse_discovery(manifest["discovery"])
        report = validate_manifest_completeness(
            specs,
            discovery,
            root=ROOT,
        )
        owners = dict(report.owners)

        self.assertEqual(
            report.discovered,
            discover_tracked_generated_artifacts(ROOT, discovery),
        )
        self.assertEqual(set(report.discovered), set(tracked_outputs(specs)))
        self.assertEqual(len(owners), len(all_outputs(specs)))
        self.assertEqual(
            set(all_outputs(specs)),
            set(tracked_outputs(specs)) | set(artifact_outputs(specs)),
        )
        self.assertFalse(set(tracked_outputs(specs)) & set(artifact_outputs(specs)))
        self.assertIn("coverage/rules-delta.json", report.discovered)
        self.assertIn("demo/pilot-a-bootstrap.json", report.discovered)
        self.assertIn("rules/rule-index.json", report.discovered)
        self.assertIn(
            "web/src/generated/decision-packet.ts",
            report.discovered,
        )

    def test_marker_discovery_reads_only_the_existing_prefix(self):
        marker = b"automatically generated"
        status = b"status: generated\n"
        files = {
            "early.txt": b"x" * (4096 - len(marker)) + marker + b"trailer",
            "late.txt": b"x" * 4096 + marker,
            "status.md": status + b"x" * 8192,
            "cut-utf8.md": status + b"x" * (4095 - len(status)) + bytes((0xC3, 0xA9)),
        }
        discovery = GeneratedArtifactDiscoverySpec(
            path_prefixes=(),
            path_globs=(),
            explicit_paths=(),
            markdown_statuses=("generated",),
            content_markers=("automatically generated",),
        )
        with TemporaryDirectory() as raw:
            root = Path(raw)
            for name, data in files.items():
                (root / name).write_bytes(data)
            with mock.patch(
                "scripts.generated_artifacts._tracked_paths",
                return_value=tuple(sorted(files)),
            ), mock.patch.object(Path, "read_bytes", side_effect=AssertionError("whole-file read")):
                self.assertEqual(
                    ("early.txt", "status.md"),
                    discover_tracked_generated_artifacts(root, discovery),
                )

    def test_generated_completeness_rejects_unowned_tracked_artifact(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            coverage = root / "coverage"
            coverage.mkdir()
            (coverage / "owned.json").write_text("{}\n", encoding="utf-8")
            (coverage / "unowned.json").write_text("{}\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            spec = GeneratorSpec(
                id="owned",
                depends_on=(),
                outputs=("coverage/owned.json",),
                check=("unused.py", "--check"),
                write=("unused.py", "--write"),
                write_with_database=None,
                write_policy="automatic",
            )
            discovery = GeneratedArtifactDiscoverySpec(
                path_prefixes=("coverage/",),
                path_globs=("rules/*.json",),
                explicit_paths=("platform/module-classifications.json",),
                markdown_statuses=("generated",),
                content_markers=("automatically generated",),
            )

            with self.assertRaisesRegex(
                GeneratedArtifactManifestError,
                "coverage/unowned.json",
            ):
                validate_manifest_completeness(
                    (spec,),
                    discovery,
                    root=root,
                )

    def test_generated_completeness_rejects_missing_registered_output(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            spec = GeneratorSpec(
                id="missing",
                depends_on=(),
                outputs=("coverage/missing.json",),
                check=("unused.py", "--check"),
                write=("unused.py", "--write"),
                write_with_database=None,
                write_policy="automatic",
            )
            discovery = GeneratedArtifactDiscoverySpec(
                path_prefixes=("coverage/",),
                path_globs=("rules/*.json",),
                explicit_paths=("platform/module-classifications.json",),
                markdown_statuses=("generated",),
                content_markers=("automatically generated",),
            )

            with self.assertRaisesRegex(
                GeneratedArtifactManifestError,
                "registered tracked generated outputs do not exist",
            ):
                validate_manifest_completeness(
                    (spec,),
                    discovery,
                    root=root,
                )

    def test_generated_completeness_rejects_tracked_artifact_output(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            coverage = root / "coverage"
            coverage.mkdir()
            (coverage / "derived.json").write_text("{}\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            spec = GeneratorSpec(
                id="derived",
                depends_on=(),
                outputs=("coverage/derived.json",),
                check=("unused.py", "--check"),
                write=("unused.py", "--write"),
                write_with_database=None,
                write_policy="automatic",
                storage="artifact",
            )
            discovery = GeneratedArtifactDiscoverySpec(
                path_prefixes=("coverage/",),
                path_globs=(),
                explicit_paths=(),
                markdown_statuses=("generated",),
                content_markers=("automatically generated",),
            )
            with self.assertRaisesRegex(
                GeneratedArtifactManifestError,
                "artifact-delivered generated outputs must not be tracked",
            ):
                validate_manifest_completeness((spec,), discovery, root=root)

    def test_validate_repository_fast_push_skips_history_scan_but_enforces_tracked_safety(self):
        from scripts import validate_repository as repo_check

        with TemporaryDirectory() as raw:
            root = Path(raw)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / "ok.txt").write_text("clean\n", encoding="utf-8")
            subprocess.run(["git", "add", "ok.txt"], cwd=root, check=True)
            with mock.patch.object(repo_check, "ROOT", root):
                count, _bytes = repo_check.validate_tracked_files(scan_history=False)
                self.assertEqual(1, count)
                (root / "bad.pem").write_text("secret\n", encoding="utf-8")
                subprocess.run(["git", "add", "bad.pem"], cwd=root, check=True)
                with self.assertRaisesRegex(ValueError, "forbidden tracked artifact: bad.pem"):
                    repo_check.validate_tracked_files(scan_history=False)

    def test_rules_scheduler_check_history_tracked_only_and_owner_split(self):
        specs = {spec.id: spec for spec in load_manifest()}
        self.assertEqual("manual", specs["harvest-outcome-history"].write_policy)
        self.assertEqual("tracked", specs["harvest-outcome-history"].storage)
        self.assertEqual("artifact", specs["rules-scheduler"].storage)
        self.assertNotIn(
            "coverage/harvest-outcome-history.json",
            specs["rules-scheduler"].outputs,
        )
        self.assertIn(
            "harvest-outcome-history",
            specs["rules-scheduler"].depends_on,
        )
        import sys

        result = subprocess.run(
            [
                sys.executable,
                "scripts/update_rules_scheduler.py",
                "--check-history",
                "--tracked-only",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(0, result.returncode, result.stderr)

    def test_generated_completeness_rejects_untracked_registered_output(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            coverage = root / "coverage"
            coverage.mkdir()
            (coverage / "owned.json").write_text("{}\n", encoding="utf-8")
            spec = GeneratorSpec(
                id="owned",
                depends_on=(),
                outputs=("coverage/owned.json",),
                check=("unused.py", "--check"),
                write=("unused.py", "--write"),
                write_with_database=None,
                write_policy="automatic",
            )
            discovery = GeneratedArtifactDiscoverySpec(
                path_prefixes=("coverage/",),
                path_globs=("rules/*.json",),
                explicit_paths=("platform/module-classifications.json",),
                markdown_statuses=("generated",),
                content_markers=("automatically generated",),
            )

            with self.assertRaisesRegex(
                GeneratedArtifactManifestError,
                "not tracked by Git",
            ):
                validate_manifest_completeness(
                    (spec,),
                    discovery,
                    root=root,
                )

    def test_generated_completeness_rejects_owner_without_discovery_signal(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            notes = root / "notes"
            notes.mkdir()
            (notes / "owned.json").write_text("{}\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            spec = GeneratorSpec(
                id="owned",
                depends_on=(),
                outputs=("notes/owned.json",),
                check=("unused.py", "--check"),
                write=("unused.py", "--write"),
                write_with_database=None,
                write_policy="automatic",
            )
            discovery = GeneratedArtifactDiscoverySpec(
                path_prefixes=("coverage/",),
                path_globs=("rules/*.json",),
                explicit_paths=("platform/module-classifications.json",),
                markdown_statuses=("generated",),
                content_markers=("automatically generated",),
            )

            with self.assertRaisesRegex(
                GeneratedArtifactManifestError,
                "no independent discovery signal",
            ):
                validate_manifest_completeness(
                    (spec,),
                    discovery,
                    root=root,
                )

    def test_separately_generated_protocol_assets_retain_their_sources(self):
        browser = validate_web_types()
        demo = validate_protocol_output(ROOT / "demo")

        self.assertEqual(
            ["web/src/generated/command-envelope.ts", "web/src/generated/decision-packet.ts",
             "web/src/generated/outcome.ts"],
            browser["outputs"],
        )
        self.assertEqual("absent", demo["raw_capabilities"])

    def test_generated_manifest_rejects_duplicate_output_and_cycle(self):
        manifest = json.loads(
            (ROOT / "platform" / "generated-artifacts.json").read_text(
                encoding="utf-8"
            )
        )
        duplicate = copy.deepcopy(manifest)
        duplicate["generators"][1]["outputs"].append(
            duplicate["generators"][0]["outputs"][0]
        )
        with self.assertRaisesRegex(
            GeneratedArtifactManifestError, "multiple owners"
        ):
            parse_manifest(duplicate)

        cycle = copy.deepcopy(manifest)
        cycle["generators"][0]["depends_on"] = [
            cycle["generators"][-1]["id"]
        ]
        with self.assertRaisesRegex(GeneratedArtifactManifestError, "cycle"):
            parse_manifest(cycle)

    def test_generated_manifest_rejects_paths_outside_repository(self):
        manifest = json.loads(
            (ROOT / "platform" / "generated-artifacts.json").read_text(
                encoding="utf-8"
            )
        )
        escaped = copy.deepcopy(manifest)
        escaped["generators"][0]["outputs"] = ["../outside.json"]

        with self.assertRaisesRegex(
            GeneratedArtifactManifestError,
            "repository-relative POSIX path",
        ):
            parse_manifest(escaped)

    def test_generated_change_detection_uses_git_visible_content(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(
                ["git", "config", "user.email", "test@example.invalid"],
                cwd=root,
                check=True,
            )
            subprocess.run(
                ["git", "config", "user.name", "Generated Test"],
                cwd=root,
                check=True,
            )
            subprocess.run(
                ["git", "config", "core.autocrlf", "true"],
                cwd=root,
                check=True,
            )
            output = root / "generated.json"
            output.write_bytes(b'{"ok": true}\n')
            subprocess.run(["git", "add", "generated.json"], cwd=root, check=True)
            subprocess.run(
                ["git", "commit", "-q", "-m", "fixture"],
                cwd=root,
                check=True,
            )
            output.write_bytes(b'{"ok": true}\r\n')
            spec = GeneratorSpec(
                id="generated",
                depends_on=(),
                outputs=("generated.json",),
                check=("unused.py", "--check"),
                write=("unused.py", "--write"),
                write_with_database=None,
                write_policy="automatic",
            )

            self.assertEqual((), changed_generated_outputs((spec,), root=root))

    def test_generated_change_detection_includes_worktree_index_and_untracked(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(
                ["git", "config", "user.email", "test@example.invalid"],
                cwd=root,
                check=True,
            )
            subprocess.run(
                ["git", "config", "user.name", "Generated Test"],
                cwd=root,
                check=True,
            )
            for name in ("worktree.json", "staged.json"):
                (root / name).write_text("old\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(
                ["git", "commit", "-q", "-m", "fixture"],
                cwd=root,
                check=True,
            )
            (root / "worktree.json").write_text("new\n", encoding="utf-8")
            (root / "staged.json").write_text("new\n", encoding="utf-8")
            (root / "untracked.json").write_text("new\n", encoding="utf-8")
            subprocess.run(["git", "add", "staged.json"], cwd=root, check=True)
            specs = tuple(
                GeneratorSpec(
                    id=name.removesuffix(".json"),
                    depends_on=(),
                    outputs=(name,),
                    check=("unused.py", "--check"),
                    write=("unused.py", "--write"),
                    write_with_database=None,
                    write_policy="automatic",
                )
                for name in (
                    "worktree.json",
                    "staged.json",
                    "untracked.json",
                )
            )

            self.assertEqual(
                ("staged.json", "untracked.json", "worktree.json"),
                changed_generated_outputs(specs, root=root),
            )

    def test_generated_finalizer_reaches_a_bounded_fixed_point(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            specs = (
                GeneratorSpec(
                    id="first",
                    depends_on=(),
                    outputs=("first.txt",),
                    check=("unused.py", "--check"),
                    write=("unused.py", "--write"),
                    write_with_database=None,
                    write_policy="automatic",
                ),
                GeneratorSpec(
                    id="second",
                    depends_on=("first",),
                    outputs=("second.txt",),
                    check=("unused.py", "--check"),
                    write=("unused.py", "--write"),
                    write_with_database=None,
                    write_policy="automatic",
                ),
            )
            calls: list[str] = []

            def runner(generator_id: str, _command: tuple[str, ...]) -> int:
                calls.append(generator_id)
                if generator_id == "first":
                    (root / "first.txt").write_text("first\n", encoding="utf-8")
                else:
                    value = (root / "first.txt").read_text(encoding="utf-8")
                    (root / "second.txt").write_text(value + "second\n", encoding="utf-8")
                return 0

            result = write_until_stable(
                specs,
                database=None,
                include_manual=False,
                max_passes=3,
                root=root,
                runner=runner,
            )

        self.assertEqual(2, result.passes)
        self.assertEqual(["first", "second", "first", "second"], calls)
        self.assertEqual(
            ("first.txt", "second.txt"),
            result.changed_by_pass[0],
        )
        self.assertEqual((), result.changed_by_pass[1])

    def test_finalizer_detects_probe_drift_before_writing_without_database(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            platform = root / "platform"
            platform.mkdir()
            (platform / "rules-subsystems.json").write_text(
                json.dumps({"work_selection": {"coverage_family": {"candidate_bundles": [
                    {"bundle_id": "bundle:fixture", "measurement_probe_id": "probe-v2"},
                ]}}}),
                encoding="utf-8",
            )
            specs = (
                GeneratorSpec(
                    id="upstream",
                    depends_on=(),
                    outputs=("upstream.txt",),
                    check=("unused.py", "--check"),
                    write=("unused.py", "--write"),
                    write_with_database=None,
                    write_policy="automatic",
                ),
                GeneratorSpec(
                    id="work-selection-cohort-measurements",
                    depends_on=("upstream",),
                    outputs=("cohorts.json",),
                    check=("measure.py", "--check"),
                    write=None,
                    write_with_database=("measure.py", "--write", "--db", "{db}"),
                    write_policy="database",
                ),
            )
            report = root / "cohorts.json"

            def write_probe(probe_id: str) -> None:
                report.write_text(
                    json.dumps({"measurements": [{"bundle_id": "bundle:fixture", "probe_id": probe_id}]}),
                    encoding="utf-8",
                )

            runner = mock.Mock(return_value=0)
            options = dict(include_manual=False, max_passes=2, root=root, runner=runner)
            write_probe("probe-v1")
            with self.assertRaisesRegex(GeneratedFinalizationError, "changed probe IDs in bundle:fixture"):
                write_until_stable(specs, database=None, **options)
            runner.assert_not_called()

            write_probe("probe-v2")
            write_until_stable(specs, database=None, **options)
            self.assertEqual(["upstream"], [call.args[0] for call in runner.call_args_list])

            write_probe("probe-v1")
            runner.reset_mock()
            write_until_stable(specs, database=root / "pinned.sqlite3", **options)
            self.assertEqual(
                ["upstream", "pre-corpus-semantic-transition", "work-selection-cohort-measurements"],
                [call.args[0] for call in runner.call_args_list],
            )

    def test_generated_finalizer_rebuilds_database_corpus_only_once(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            database = root / "cards.sqlite3"
            database.write_bytes(b"fixture")
            spec = GeneratorSpec(
                id="corpus",
                depends_on=(),
                outputs=("corpus.txt",),
                check=("unused.py", "--check"),
                write=("unused.py", "--refresh-derived"),
                write_with_database=(
                    "unused.py",
                    "--write",
                    "--db",
                    "{db}",
                ),
                write_policy="database",
            )
            commands: list[tuple[str, ...]] = []
            preflights: list[tuple[str, ...]] = []

            def runner(_generator_id: str, command: tuple[str, ...]) -> int:
                if _generator_id == 'pre-corpus-semantic-transition':
                    preflights.append(command)
                    return 0
                commands.append(command)
                (root / "corpus.txt").write_text("stable\n", encoding="utf-8")
                return 0

            result = write_until_stable(
                (spec,),
                database=database,
                include_manual=False,
                max_passes=3,
                root=root,
                runner=runner,
            )

        self.assertEqual(2, result.passes)
        self.assertIn("--write", commands[0])
        self.assertIn(str(database), commands[0])
        self.assertIn("--refresh-derived", commands[1])
        self.assertNotIn(str(database), commands[1])
        self.assertEqual(1, len(preflights))
        self.assertIn('--validate-policy', preflights[0])

    def test_stabilization_reruns_only_changed_owners_and_descendants(self):
        specs = (
            GeneratorSpec(
                id="source",
                depends_on=(),
                outputs=("source.txt",),
                check=("unused.py", "--check"),
                write=("unused.py", "--write"),
                write_with_database=None,
                write_policy="automatic",
            ),
            GeneratorSpec(
                id="consumer",
                depends_on=("source",),
                outputs=("consumer.txt",),
                check=("unused.py", "--check"),
                write=("unused.py", "--write"),
                write_with_database=None,
                write_policy="automatic",
            ),
            GeneratorSpec(
                id="unrelated",
                depends_on=(),
                outputs=("unrelated.txt",),
                check=("unused.py", "--check"),
                write=("unused.py", "--write"),
                write_with_database=None,
                write_policy="automatic",
            ),
        )

        self.assertEqual(
            frozenset({"source", "consumer"}),
            stabilization_ids(specs, ("source.txt",)),
        )

    def test_failed_owner_resume_skips_unrelated_upstream_writers(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            specs = (
                GeneratorSpec(
                    id="expensive-upstream",
                    depends_on=(),
                    outputs=("upstream.txt",),
                    check=("unused.py", "--check"),
                    write=("unused.py", "--write"),
                    write_with_database=None,
                    write_policy="automatic",
                ),
                GeneratorSpec(
                    id="failed-owner",
                    depends_on=("expensive-upstream",),
                    outputs=("failed.txt",),
                    check=("unused.py", "--check"),
                    write=("unused.py", "--refresh-derived"),
                    write_with_database=(
                        "unused.py",
                        "--write",
                        "--db",
                        "{db}",
                    ),
                    write_policy="database",
                ),
            )
            database = root / "cards.sqlite3"
            database.write_bytes(b"fixture")
            calls: list[str] = []

            def runner(generator_id: str, _command: tuple[str, ...]) -> int:
                calls.append(generator_id)
                if generator_id == 'pre-corpus-semantic-transition':return 0
                (root / "failed.txt").write_text("stable\n", encoding="utf-8")
                return 0

            result = write_until_stable(
                specs,
                database=database,
                include_manual=False,
                max_passes=3,
                initial_selected_ids=stabilization_ids(
                    specs,
                    specs[1].outputs,
                ),
                root=root,
                runner=runner,
            )

        self.assertEqual(2, result.passes)
        self.assertEqual(['pre-corpus-semantic-transition', "failed-owner", "failed-owner"], calls)

    def test_finalizer_resumes_disjoint_owners_and_checks_the_entire_manifest(self):
        from scripts import finalize_generated as finalizer

        first = GeneratorSpec(
            id="first", depends_on=(), outputs=("first.txt",),
            check=("unused.py", "--check"), write=("unused.py", "--write"),
            write_with_database=None, write_policy="automatic",
        )
        specs = (
            first,
            replace(first, id="second", outputs=("second.txt",)),
            replace(first, id="consumer", depends_on=("second",), outputs=("consumer.txt",)),
            replace(first, id="unrelated", outputs=("unrelated.txt",)),
        )
        cases = (
            (["--resume-from", "first"], {"first"}, "first"),
            (["--resume-from", "first", "--resume-from", "second", "--resume-from", "first"],
             {"first", "second", "consumer"}, ["first", "second"]),
        )
        for flags, selected, expected in cases:
            with (
                self.subTest(flags=flags),
                mock.patch.object(finalizer, "load_manifest", return_value=specs),
                mock.patch.object(finalizer, "_database", return_value=None),
                mock.patch.object(
                    finalizer, "write_until_stable",
                    return_value=finalizer.StableWrite(1, ((),), ((),), None),
                ) as write,
                mock.patch.object(finalizer, "check_all", return_value=["unrelated"]) as check,
                mock.patch.object(finalizer.sys, "argv", ["finalize_generated.py", "--write", *flags]),
                mock.patch("builtins.print") as printed,
            ):
                self.assertEqual(1, finalizer.main())
                self.assertEqual(frozenset(selected), write.call_args.kwargs["initial_selected_ids"])
                check.assert_called_once_with(specs, compact_receipt=None, tracked_only=False)
                receipt = json.loads(printed.call_args.args[0])
                self.assertEqual(expected, receipt["resume_from"])
                self.assertEqual(["unrelated"], receipt["failures"])

    def test_broad_generated_ci_uses_the_canonical_finalizer_only(self):
        workflow_dir = ROOT / ".github" / "workflows"
        workflows = {
            path.name: path.read_text(encoding="utf-8")
            for path in workflow_dir.glob("*.yml")
        }
        for name in ("main-broad.yml", "nightly.yml"):
            self.assertIn(
                "python scripts/finalize_generated.py --check --tracked-only",
                workflows[name],
            )
        self.assertIn(
            "uses: ./.github/workflows/generated-artifacts.yml",
            workflows["ci.yml"],
        )
        self.assertIn(
            "python scripts/finalize_generated.py --assemble",
            workflows["generated-artifacts.yml"],
        )
        self.assertNotIn(
            "python scripts/finalize_generated.py --check",
            workflows["main-smoke.yml"],
        )
        self.assertIn(
            "python scripts/certification_receipt.py verify-main",
            workflows["main-smoke.yml"],
        )
        plan = workflows["ci.yml"].split("\n  plan:\n", 1)[1].split("\n  python:\n", 1)[0]
        self.assertNotIn("update_compiler_corpus_coverage.py --check", plan)
        self.assertNotIn("update_architecture_audit.py --check-source-readiness", plan)
        combined = "\n".join(workflows.values())
        for spec in load_manifest():
            command = "python " + " ".join(spec.check)
            self.assertNotIn(command, combined)

    def test_shared_frontier_requires_matching_digest_and_exact_outputs(self):
        from scripts import cloud_generated_artifacts as cloud

        outputs = ("coverage/cards.gz", "coverage/cards.md")
        with TemporaryDirectory() as base, mock.patch.object(cloud, "ROOT", Path(base)), mock.patch.object(
            os, "environ", {**os.environ, "GITHUB_ACTIONS": "true", "QUORUNE_FRONTIER_EXPECTED": "a"*64,
                         "QUORUNE_FRONTIER_RECEIVED": "b"*64}
        ):
            folder = Path(base) / "local/shared-frontier"
            folder.mkdir(parents=True)
            (Path(base) / "coverage").mkdir()
            install = cloud._install_shared_frontier
            self.assertFalse(install("platform-status", outputs))
            with self.assertRaisesRegex(cloud.CloudGeneratedArtifactError, "digest"):
                install("card-unlock-frontier", outputs)
            os.environ["QUORUNE_FRONTIER_RECEIVED"] = "a"*64
            (folder / "cards.gz").write_bytes(b"compressed")
            with self.assertRaisesRegex(cloud.CloudGeneratedArtifactError, "Incomplete"):
                install("card-unlock-frontier", outputs)
            self.assertFalse((Path(base) / outputs[0]).exists())
            (folder / "cards.md").write_bytes(b"report")
            self.assertTrue(install("card-unlock-frontier", outputs))
            self.assertEqual((Path(base) / outputs[1]).read_bytes(), b"report")
            os.environ["QUORUNE_FRONTIER_EXPECTED"] = ""
            self.assertFalse(install("card-unlock-frontier", outputs))

    def test_generated_pre_push_hook_uses_worktree_python_and_stops_on_changes(self):
        hook = (ROOT / ".githooks" / "pre-push").read_text(
            encoding="utf-8"
        )
        self.assertIn(".venv/bin/python", hook)
        self.assertIn(".venv/Scripts/python.exe", hook)
        self.assertIn("validate_push_refs.py", hook)
        self.assertIn("validate_repository.py", hook)
        self.assertIn("--fast-push", hook)
        self.assertNotIn("--source-checkpoint", hook)
        self.assertNotIn("--verify-receipt", hook)
        self.assertNotIn("--check-source-readiness", hook)
        self.assertNotIn("--write", hook)
        workflow = (ROOT / ".github/workflows/generated-artifacts.yml").read_text(encoding="utf-8")
        self.assertLess(workflow.index("--phase pre-corpus"), workflow.index("  corpus:"))
        self.assertIn("--owner compact-ci-card-dependencies", workflow)

    def _run_pre_push_fixture(self, *, safety=0):
        shell=shutil.which('sh')
        if shell is None and (git:=shutil.which('git')) is not None:
            bundled=Path(git).resolve().parent.parent/'usr/bin/sh.exe'
            if bundled.is_file():shell=str(bundled)
        if shell is None:self.skipTest('A POSIX shell is required to execute the tracked hook')
        with TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True)
            subprocess.run(
                ["git", "-C", str(root), "-c", "user.name=Hook fixture",
                 "-c", "user.email=hook@example.invalid", "-c", "commit.gpgsign=false",
                 "commit", "-q", "--allow-empty", "-m", "Hook fixture"],
                check=True, capture_output=True,
            )
            head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
            update = f"HEAD {head} refs/heads/publisher {'0' * len(head)}\n"
            python=root/'.venv/bin/python';python.parent.mkdir(parents=True)
            python.write_text(
                "#!/bin/sh\n"
                "printf '%s\\n' \"$*\" >> hook-calls.txt\n"
                "case \"$*\" in\n"
                f"  *\"--fast-push\"*) exit {safety} ;;\n"
                "esac\n",
                encoding="utf-8",
                newline="\n",
            )
            python.chmod(0o755)
            result=subprocess.run([shell,(ROOT/'.githooks/pre-push').as_posix()],cwd=root,
                input=update, env=dict(os.environ), capture_output=True, text=True, encoding='utf-8')
            calls=(root/'hook-calls.txt').read_text(encoding='utf-8').splitlines()
        return result, calls

    def test_pre_push_never_bypasses_repository_safety(self):
        result, calls = self._run_pre_push_fixture(safety=79)
        self.assertEqual(result.returncode, 79, result.stderr)
        self.assertTrue(any("--fast-push" in call for call in calls))
        self.assertFalse(any("finalize_generated.py" in call for call in calls))

    def test_pre_push_checks_receipts_without_writing_or_starting_tests(self):
        result, calls = self._run_pre_push_fixture(safety=0)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(any("validate_push_refs.py" in call for call in calls))
        self.assertTrue(any("--fast-push" in call for call in calls))
        self.assertFalse(any("--write" in call or "quick_gate.py" in call or "--verify-receipt" in call or "--check-source-readiness" in call for call in calls))

    def test_finalizer_checks_the_architecture_policy_before_publication(self):
        self.assertIn(
            (
                "architecture-policy",
                ("scripts/validate_architecture.py", "--check"),
            ),
            POST_CHECKS,
        )

        observed: list[tuple[str, tuple[str, ...]]] = []

        def runner(check_id, command):
            observed.append((check_id, tuple(command)))
            return 1 if check_id == "architecture-policy" else 0

        failures = check_all((), runner=runner)
        self.assertIn("architecture-policy", {row[0] for row in observed})
        self.assertEqual(
            ["architecture-policy"],
            [str(row["check"]) for row in failures],
        )

    def test_assembled_finalizer_skips_receipted_owner_checks(self):
        cacheable = GeneratorSpec(
            id="cacheable",
            depends_on=(),
            outputs=("cacheable.txt",),
            check=("cacheable.py", "--check"),
            write=("cacheable.py", "--write"),
            write_with_database=None,
            write_policy="automatic",
            reuse_policy="safe",
        )
        manual = GeneratorSpec(
            id="manual",
            depends_on=("cacheable",),
            outputs=("manual.txt",),
            check=("manual.py", "--check"),
            write=None,
            write_with_database=None,
            write_policy="manual",
            reuse_policy="noncacheable",
        )
        observed: list[str] = []

        failures = check_assembled(
            (cacheable, manual),
            runner=lambda check_id, _command: observed.append(check_id) or 0,
        )

        self.assertEqual((), failures)
        self.assertNotIn("cacheable", observed)
        self.assertIn("manual", observed)
        self.assertTrue(
            {check_id for check_id, _command in POST_CHECKS}
            <= set(observed)
        )

    def test_finalizer_rejects_staged_and_unstaged_whitespace_before_publication(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "--quiet", str(root)], check=True, capture_output=True)
            path = root/"source.py"
            path.write_text("value = 1\n\n", encoding="utf-8", newline="\n")
            subprocess.run(["git", "add", "source.py"], cwd=root, check=True, capture_output=True)

            def runner(_check_id, command):
                if command[0] != "git":
                    return 0
                return subprocess.run(command, cwd=root, capture_output=True).returncode

            self.assertEqual(["staged-diff-hygiene"], [row["check"] for row in check_all((), runner=runner)])
            path.write_text("value = 1\n", encoding="utf-8", newline="\n")
            subprocess.run(["git", "add", "source.py"], cwd=root, check=True, capture_output=True)
            self.assertEqual((), check_all((), runner=runner))
            path.write_text("value = 1\n\n", encoding="utf-8", newline="\n")
            self.assertEqual(["diff-hygiene"], [row["check"] for row in check_all((), runner=runner)])

    def test_generated_hook_installer_is_idempotent_and_preserves_foreign_policy(self):
        with TemporaryDirectory() as raw:
            root = Path(raw)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            tracked = root / ".githooks" / "pre-push"
            tracked.parent.mkdir()
            shutil.copy2(ROOT / ".githooks" / "pre-push", tracked)

            install_hooks(root)
            install_hooks(root)
            check_hooks(root)
            configured = subprocess.check_output(
                ["git", "config", "--local", "--get", "core.hooksPath"],
                cwd=root,
                text=True,
                encoding="utf-8",
            ).strip()
            self.assertEqual(".githooks", configured)

            subprocess.run(
                ["git", "config", "--local", "core.hooksPath", "custom-hooks"],
                cwd=root,
                check=True,
            )
            with self.assertRaisesRegex(
                HookInstallationError, "refusing to replace"
            ):
                install_hooks(root)


if __name__ == "__main__":
    unittest.main()
