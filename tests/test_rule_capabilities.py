from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import ast
from dataclasses import replace
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import jsonschema

from common import DB_PATH
from quorune.carddb import CardDatabase, CardRecord
from quorune.oracle_ir import (
    compile_oracle_card,
    generated_programs,
)
from quorune.rules.capabilities import (
    CapabilityRegistry,
    CapabilityRegistryError,
    capability_dependencies_for_node,
    load_default_capability_registry,
)
from quorune.rules.component_resolution import (
    component_resolution_snapshot,
    implementation_component_resolves,
)
from quorune.semantics import SemanticProgram


ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = (
    ROOT
    / "quorune"
    / "rules"
    / "capability-registry.json"
)


def _registry_value() -> dict:
    return read_capability_registry_document(REGISTRY_PATH)


def _lightning_bolt_record() -> CardRecord:
    """Return a compiler fixture independent of the selected card database."""

    return CardRecord(
        oracle_id="00000000-0000-4000-8000-00000000b017",
        name="Lightning Bolt",
        mana_cost="{R}",
        mana_value=1.0,
        type_line="Instant",
        oracle_text="Lightning Bolt deals 3 damage to any target.",
        power=None,
        toughness=None,
        loyalty=None,
        defense=None,
        colors=("R",),
        color_identity=("R",),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="1993-08-05",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


class CapabilityValidationSnapshotTests(unittest.TestCase):
    def test_fresh_batches_follow_default_registry_and_evidence_path_changes(self):
        from copy import deepcopy
        from quorune.rules import capabilities, evidence
        from quorune.rules.evidence import _capability_validation_snapshot, CapabilityEvidenceError
        from quorune.rules.evidence_storage import read_evidence_document, write_evidence_document

        registry_doc = read_capability_registry_document(REGISTRY_PATH)
        evidence_doc = read_evidence_document(evidence.DEFAULT_CAPABILITY_EVIDENCE)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            valid_registry, changed_registry = root / "original-registry.json", root / "changed-registry.json"
            valid_evidence, changed_evidence = root / "original-evidence.json", root / "changed-evidence.json"
            capabilities.write_capability_registry_document(valid_registry, registry_doc)
            write_evidence_document(valid_evidence, evidence_doc)
            replacement = deepcopy(registry_doc)
            replacement["registry_version"] += 1
            capabilities.write_capability_registry_document(changed_registry, replacement)
            bad_evidence = deepcopy(evidence_doc)
            bad_evidence["fingerprint"] = "0" * 64
            write_evidence_document(changed_evidence, bad_evidence)

            def load(registry_path, evidence_path):
                with patch.object(capabilities, "DEFAULT_CAPABILITY_REGISTRY", registry_path), patch.object(
                    evidence, "DEFAULT_CAPABILITY_EVIDENCE", evidence_path
                ), _capability_validation_snapshot():
                    return load_default_capability_registry()

            first = load(valid_registry, valid_evidence)
            with self.assertRaisesRegex(CapabilityEvidenceError, "registry fingerprint is stale"):
                load(changed_registry, valid_evidence)
            with self.assertRaisesRegex(CapabilityEvidenceError, "fingerprint does not match"):
                load(valid_registry, changed_evidence)
            recovered = load(valid_registry, valid_evidence)
            self.assertIsNot(first, recovered)
            self.assertEqual(first.fingerprint, recovered.fingerprint)
            self.assertEqual(first.evidence_fingerprint, recovered.evidence_fingerprint)

    def test_separate_batches_reread_same_metadata_registry_and_evidence_edits(self):
        from quorune.rules import capabilities, evidence
        from quorune.rules.evidence import _capability_validation_snapshot, CapabilityEvidenceError
        from quorune.rules.evidence_storage import read_evidence_document, write_evidence_document

        registry_doc = read_capability_registry_document(REGISTRY_PATH)
        evidence_doc = read_evidence_document(evidence.DEFAULT_CAPABILITY_EVIDENCE)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "registry.json"
            index = root / "evidence.json"
            capabilities.write_capability_registry_document(source, registry_doc)
            write_evidence_document(index, evidence_doc)
            registry_text = source.read_text(encoding="utf-8")
            evidence_text = index.read_text(encoding="utf-8")
            with patch.object(capabilities, "DEFAULT_CAPABILITY_REGISTRY", source), patch.object(
                evidence, "DEFAULT_CAPABILITY_EVIDENCE", index
            ):
                with _capability_validation_snapshot():
                    load_default_capability_registry()
                timestamp = source.stat().st_mtime_ns
                version = str(registry_doc["registry_version"])
                changed_version = version[:-1] + ("1" if version[-1] != "1" else "2")
                changed, edits = re.subn(
                    rf'("registry_version"\s*:\s*){version}\b',
                    lambda match: match[1] + changed_version,
                    registry_text, count=1,
                )
                self.assertEqual(edits, 1)
                self.assertEqual(len(registry_text.encode()), len(changed.encode()))
                source.write_text(changed, encoding="utf-8")
                os.utime(source, ns=(timestamp,timestamp))
                with self.assertRaisesRegex(CapabilityEvidenceError, "registry fingerprint is stale"):
                    with _capability_validation_snapshot():
                        load_default_capability_registry()
                source.write_text(registry_text, encoding="utf-8")
                timestamp = index.stat().st_mtime_ns
                changed, edits = re.subn(
                    rf'("fingerprint"\s*:\s*"){evidence_doc["fingerprint"]}"',
                    lambda match: match[1] + "0" * 64 + '"',
                    evidence_text, count=1,
                )
                self.assertEqual(edits, 1)
                self.assertEqual(len(evidence_text.encode()), len(changed.encode()))
                index.write_text(changed, encoding="utf-8")
                os.utime(index, ns=(timestamp,timestamp))
                with self.assertRaisesRegex(CapabilityEvidenceError, "fingerprint does not match"):
                    with _capability_validation_snapshot():
                        load_default_capability_registry()

    def test_read_only_batch_reuses_validated_inputs_and_later_calls_are_fresh(self):
        from quorune.rules.evidence import _capability_validation_snapshot, _VALIDATION_REGISTRY

        with patch.object(CapabilityRegistry, "from_path", wraps=CapabilityRegistry.from_path) as loader:
            with _capability_validation_snapshot():
                first = load_default_capability_registry()
                row = first.capability("damage.result.player_life")
                row["status"] = "blocked"
                with _capability_validation_snapshot():
                    self.assertIs(first, load_default_capability_registry())
                self.assertEqual("trusted", first.capability("damage.result.player_life")["status"])
                self.assertIsNotNone(first.evidence_fingerprint)
                self.assertEqual(1, loader.call_count)
            self.assertIsNone(_VALIDATION_REGISTRY.get())
            self.assertIsNot(first, load_default_capability_registry())
            self.assertEqual(2, loader.call_count)
            with _capability_validation_snapshot():
                self.assertIsNot(first, load_default_capability_registry())
            self.assertEqual(3, loader.call_count)
            with self.assertRaisesRegex(RuntimeError, "batch failed"):
                with _capability_validation_snapshot():
                    load_default_capability_registry()
                    raise RuntimeError("batch failed")
            self.assertIsNone(_VALIDATION_REGISTRY.get())

    def test_new_batch_rejects_changed_implementation_and_evidence(self):
        from quorune.rules.evidence import _capability_validation_snapshot
        from quorune.rules.evidence import CapabilityEvidenceError

        with _capability_validation_snapshot():
            load_default_capability_registry()
        with patch("quorune.rules.capabilities.implementation_component_resolves", return_value=False):
            with self.assertRaisesRegex(CapabilityRegistryError, "resolvable implementation"):
                with _capability_validation_snapshot():
                    load_default_capability_registry()
        with patch("quorune.rules.evidence.validate_capability_evidence_index",
                   side_effect=CapabilityEvidenceError("changed evidence")):
            with self.assertRaisesRegex(CapabilityEvidenceError, "changed evidence"):
                with _capability_validation_snapshot():
                    load_default_capability_registry()
        self.assertIsNotNone(load_default_capability_registry().evidence_fingerprint)


class ComponentResolutionTests(unittest.TestCase):
    def test_registry_working_set_reuses_exact_source_exports_across_passes(self):
        from quorune.rules.component_resolution import _cached_module_exports, _module_exports

        # A full registry validation reads more than 1,024 implementation modules.
        sources = [(f"def export_{index}(): pass\n", f"export_{index}") for index in range(1104)]
        _cached_module_exports.cache_clear()
        self.addCleanup(_cached_module_exports.cache_clear)
        with patch("quorune.rules.component_resolution.ast.parse", wraps=ast.parse) as parse:
            for _ in range(2):
                for source, name in sources:
                    self.assertEqual(frozenset({name}), _module_exports(source))
            self.assertEqual(len(sources), parse.call_count)

    def test_new_snapshot_rereads_root_module_precedence_and_exact_source_bytes(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            absent, present = root / "first" / "quorune", root / "second" / "quorune"
            for package in (absent, present):
                (package / "rules").mkdir(parents=True)
            package = present / "witness"
            package.mkdir()
            (package / "__init__.py").write_text("class PackageExport: pass\n", encoding="utf-8")
            module = present / "witness.py"
            module.write_text("class ModuleExport: pass\n", encoding="utf-8")
            stamp = module.stat()
            resolver = "quorune.rules.component_resolution.__file__"
            old, new = (str(path / "rules" / "component_resolution.py") for path in (absent, present))
            with patch(resolver, old), component_resolution_snapshot():
                self.assertFalse(implementation_component_resolves("quorune.witness.ModuleExport"))
                with patch(resolver, new), component_resolution_snapshot():
                    self.assertFalse(implementation_component_resolves("quorune.witness.ModuleExport"))

            with patch(resolver, new):
                with component_resolution_snapshot():
                    self.assertTrue(implementation_component_resolves("quorune.witness.ModuleExport"))
                    self.assertFalse(implementation_component_resolves("quorune.witness.PackageExport"))
                    module.write_text("class HiddenExport: pass\n", encoding="utf-8")
                    os.utime(module, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
                    self.assertEqual(stamp.st_size, module.stat().st_size)
                    self.assertEqual(stamp.st_mtime_ns, module.stat().st_mtime_ns)
                    self.assertTrue(implementation_component_resolves("quorune.witness.ModuleExport"))
                with component_resolution_snapshot():
                    self.assertFalse(implementation_component_resolves("quorune.witness.ModuleExport"))
                    self.assertTrue(implementation_component_resolves("quorune.witness.HiddenExport"))
                module.unlink()
                with component_resolution_snapshot():
                    self.assertTrue(implementation_component_resolves("quorune.witness.PackageExport"))

    def test_absent_parent_probes_share_only_the_current_validation_snapshot(self):
        with TemporaryDirectory() as directory:
            package = Path(directory) / "quorune"
            rules = package / "rules"
            rules.mkdir(parents=True)
            module = package / "witness.py"
            module.write_text("class First: pass\nclass Second: pass\n", encoding="utf-8")
            absent = package.resolve() / "witness"
            checked_directories = []
            checked_files = []
            original_is_dir, original_is_file = Path.is_dir, Path.is_file

            def is_dir(path):
                checked_directories.append(path)
                return original_is_dir(path)

            def is_file(path):
                checked_files.append(path)
                return original_is_file(path)

            resolver_path = rules / "component_resolution.py"
            with (
                patch("quorune.rules.component_resolution.__file__", str(resolver_path)),
                patch.object(Path, "is_dir", is_dir),
                patch.object(Path, "is_file", is_file),
            ):
                with component_resolution_snapshot():
                    self.assertTrue(implementation_component_resolves("quorune.witness.First"))
                    self.assertTrue(implementation_component_resolves("quorune.witness.Second"))
                    self.assertFalse(implementation_component_resolves("quorune.witness.Missing"))
                self.assertEqual(1, checked_directories.count(absent))
                self.assertFalse(any(absent in path.parents for path in checked_files))

                absent.mkdir()
                (absent / "child.py").write_text("class Nested: pass\n", encoding="utf-8")
                with component_resolution_snapshot():
                    self.assertTrue(implementation_component_resolves("quorune.witness.child.Nested"))
                    self.assertTrue(implementation_component_resolves("quorune.witness.First"))
                self.assertEqual(2, checked_directories.count(absent))
                self.assertIn(absent / "child.py", checked_files)

    def test_registry_component_snapshot_reads_module_once_and_refreshes(self):
        with TemporaryDirectory() as directory:
            package = Path(directory) / "quorune"
            rules = package / "rules"
            rules.mkdir(parents=True)
            module = package / "witness.py"
            module.write_text("First = 1\nSecond = 2\n", encoding="utf-8")
            with patch("quorune.rules.component_resolution.__file__", str(rules / "component_resolution.py")):
                with component_resolution_snapshot():
                    self.assertTrue(implementation_component_resolves("quorune.witness.First"))
                    module.write_text("First = 1\n", encoding="utf-8")
                    self.assertTrue(implementation_component_resolves("quorune.witness.Second"))
                self.assertFalse(implementation_component_resolves("quorune.witness.Second"))

    def test_registry_snapshot_reuses_a_module_read_and_refreshes_next_time(self):
        from quorune.rules.component_resolution import _component_source_snapshot

        prefix = "quorune.rules.component_resolution."
        source = "class First: pass\nclass Other: pass\n"
        with patch.object(Path, "read_text", return_value=source) as read:
            with _component_source_snapshot():
                self.assertTrue(implementation_component_resolves(prefix + "First"))
                self.assertTrue(implementation_component_resolves(prefix + "Other"))
                self.assertFalse(implementation_component_resolves(prefix + "Absent"))
                read.assert_called_once()
            read.return_value = source.replace("First", "Gone_")
            with _component_source_snapshot():
                self.assertFalse(implementation_component_resolves(prefix + "First"))
                self.assertTrue(implementation_component_resolves(prefix + "Other"))
            self.assertEqual(2, read.call_count)

    def test_identical_source_reuses_exports_without_importing_the_module(self):
        source = (
            "raise RuntimeError('component validation must not execute source')\n"
            "class ComponentResolutionWitness: pass\n"
            "def regular(): pass\n"
            "async def asynchronous(): pass\n"
            "assigned = 1\nannotated: int = 2\n"
        )
        component = "quorune.rules.component_resolution."
        with patch.object(Path, "read_text", return_value=source), patch(
            "quorune.rules.component_resolution.ast.parse", wraps=ast.parse
        ) as parse:
            for name in (
                "ComponentResolutionWitness", "regular", "asynchronous",
                "assigned", "annotated",
            ):
                self.assertTrue(implementation_component_resolves(component + name))
            self.assertFalse(implementation_component_resolves(component + "missing"))
            self.assertEqual(1, parse.call_count)

    def test_same_size_same_timestamp_edits_and_deletion_cannot_reuse_trust(self):
        with TemporaryDirectory() as directory:
            package = Path(directory) / "quorune"
            rules = package / "rules"
            rules.mkdir(parents=True)
            implementation = rules / "witness.py"
            component = "quorune.rules.witness.Export"
            implementation.write_text("class Export: pass\n", encoding="utf-8")
            original = implementation.stat()
            timestamp = original.st_mtime_ns
            resolver_path = rules / "component_resolution.py"
            with patch("quorune.rules.component_resolution.__file__", str(resolver_path)):
                self.assertTrue(implementation_component_resolves(component))
                implementation.write_text("class Absent: pass\n", encoding="utf-8")
                os.utime(implementation, ns=(timestamp, timestamp))
                changed = implementation.stat()
                self.assertEqual(original.st_size, changed.st_size)
                self.assertEqual(timestamp, changed.st_mtime_ns)
                self.assertFalse(implementation_component_resolves(component))
                implementation.write_text("class Export: pass\n", encoding="utf-8")
                self.assertTrue(implementation_component_resolves(component))
                implementation.unlink()
                self.assertFalse(implementation_component_resolves(component))

    def test_malformed_and_unreadable_replacements_fail_closed_then_recover(self):
        component = "quorune.rules.component_resolution.RepairedWitness"
        with patch.object(Path, "read_text", return_value="class RepairedWitness: pass\n"):
            self.assertTrue(implementation_component_resolves(component))
        for replacement in ("class RepairedWitness(:\n", "\x00"):
            with self.subTest(replacement=replacement), patch.object(
                Path, "read_text", return_value=replacement
            ):
                self.assertFalse(implementation_component_resolves(component))
        for failure in (OSError("unreadable"), UnicodeError("invalid encoding")):
            with self.subTest(failure=failure), patch.object(Path, "read_text", side_effect=failure):
                self.assertFalse(implementation_component_resolves(component))
        with patch.object(Path, "read_text", return_value="class RepairedWitness: pass\n"):
            self.assertTrue(implementation_component_resolves(component))

    def test_package_exports_and_missing_names_keep_existing_resolution_boundaries(self):
        with TemporaryDirectory() as directory:
            package = Path(directory) / "quorune"
            rules = package / "rules"
            rules.mkdir(parents=True)
            child = package / "witness"
            child.mkdir()
            initializer = child / "__init__.py"
            initializer.write_text(
                "from elsewhere import Imported\n"
                "class Export: pass\n"
                "def outer():\n    class Nested: pass\n"
                "left, right = (1, 2)\n",
                encoding="utf-8",
            )
            with patch("quorune.rules.component_resolution.__file__", str(rules / "component_resolution.py")):
                self.assertTrue(implementation_component_resolves("quorune.witness"))
                self.assertTrue(implementation_component_resolves("quorune.witness.Export"))
                for name in ("Imported", "Nested", "left", "missing"):
                    self.assertFalse(implementation_component_resolves("quorune.witness." + name))
                self.assertFalse(implementation_component_resolves("other.witness.Export"))
                self.assertFalse(implementation_component_resolves("quorune.absent.Export"))


class CapabilityRegistryTests(unittest.TestCase):
    def test_registry_matches_schema_rules_snapshot_and_test_evidence(self):
        value = _registry_value()
        schema = json.loads(
            (
                ROOT
                / "schemas"
                / "rule-capability-registry.schema.json"
            ).read_text(encoding="utf-8")
        )
        jsonschema.Draft202012Validator(schema).validate(value)
        rule_index = json.loads(
            (ROOT / "rules" / "rule-index.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(
            rule_index["effective_date"], value["effective_date"]
        )
        self.assertEqual(
            rule_index["source_sha256"], value["source_sha256"]
        )
        known_rules = {row["rule_id"] for row in rule_index["rules"]}
        from scripts.update_capability_evidence import discover_tests

        tests = discover_tests(ROOT)
        known_tests = {*tests, *tests.values()}
        for capability in value["capabilities"]:
            with self.subTest(capability["id"]):
                self.assertFalse(
                    set(capability["official_rules"]) - known_rules
                )
                evidence = {
                    test_id
                    for field in (
                        "positive_tests",
                        "negative_tests",
                        "interaction_tests",
                        "multiplayer_tests",
                        "privacy_tests",
                        "replay_tests",
                    )
                    for test_id in capability[field]
                }
                self.assertFalse(evidence - known_tests)

    def test_broad_damage_aggregate_stays_blocked(self):
        registry = load_default_capability_registry()
        closure = registry.aggregate_closure(
            "cr-120-damage", profile="commander_duel"
        )
        self.assertTrue(closure.trusted)
        self.assertEqual((), closure.blockers)

        for blocked_id in ("damage.replacement.order", "damage.trigger.noncombat"):
            with self.subTest(blocked_id=blocked_id):
                value = _registry_value()
                entry = next(
                    row
                    for row in value["capabilities"]
                    if row["id"] == blocked_id
                )
                entry["status"] = "blocked"
                entry["blockers"] = [f"mutation check: {blocked_id}"]
                demoted = CapabilityRegistry(value).aggregate_closure(
                    "cr-120-damage", profile="commander_duel"
                )
                self.assertFalse(demoted.trusted)
                self.assertTrue(
                    any(
                        blocked_id in blocker
                        for blocker in demoted.blockers
                    )
                )

    def test_bounded_combat_capabilities_are_not_broad_mechanic_aggregates(self):
        registry = load_default_capability_registry()
        for mechanic_id in ("trample", "first-strike", "double-strike"):
            with self.subTest(mechanic_id):
                with self.assertRaisesRegex(
                    CapabilityRegistryError,
                    "Unknown mechanic aggregate",
                ):
                    registry.aggregate_closure(
                        mechanic_id,
                        profile="commander_duel",
                    )

    def test_untap_all_dependency_fails_closed(self):
        value = _registry_value()
        single = next(
            row
            for row in value["capabilities"]
            if row["id"] == "permanent.untap.effect"
        )
        aggregate = next(
            row
            for row in value["capabilities"]
            if row["id"] == "permanent.untap.all_creatures"
        )
        aggregate["status"] = "trusted"
        aggregate["blockers"] = []
        single["status"] = "blocked"
        single["blockers"] = ["dependency mutation"]

        closure = CapabilityRegistry(value).closure(
            ["permanent.untap.all_creatures"],
            profile="commander_review",
        )

        self.assertFalse(closure.trusted)
        self.assertTrue(
            any(
                "status:permanent.untap.effect:blocked" in blocker
                for blocker in closure.blockers
            )
        )

    def test_match_withdrawal_reaches_ambient_and_contextual_roots(self):
        from unittest.mock import patch
        from quorune.card_programs import trust

        profile = "commander_review"
        root, dependency = "combat.block.flying", "combat.block.reach"
        control = "zone.draw.library_to_hand"
        verified = load_default_capability_registry()
        raw = _registry_value()
        row = next(row for row in raw["capabilities"] if row["id"] == dependency)
        row.update(status="blocked", blockers=["withdrawal test"])
        withdrawn = CapabilityRegistry(raw)

        def match(registry, ambient, dynamic):
            with (patch.dict(trust.FORMAT_PROFILE_CAPABILITIES, {profile: (ambient,)}),
                  patch.dict(trust.FORMAT_INVENTORY_PINS, {profile: trust._hash([ambient])})):
                return trust.compute_match_trust_closure(
                    [], registry=registry, profile=profile, dynamic_capabilities=dynamic
                )

        blocker = f"status:{dependency}:blocked"
        for ambient, dynamic in ((root, ()), (control, (root,))):
            with self.subTest(ambient=ambient):
                baseline = match(verified, ambient, dynamic)
                self.assertTrue(baseline["strict_capability_ready"])
                denied = match(withdrawn, ambient, dynamic)
                self.assertFalse(denied["strict_capability_ready"])
                self.assertFalse(denied["compatible_ready"])
                self.assertIn(blocker, denied["compatibility_blockers"])
                self.assertIn(blocker, denied["blockers"])
                self.assertEqual(baseline, match(verified, ambient, dynamic))
        unrelated = match(withdrawn, control, ())
        self.assertNotIn(blocker, unrelated["blockers"])
        self.assertIn("evidence_index:unverified", unrelated["blockers"])

    def test_flying_dependency_fails_closed_when_reach_is_blocked(self):
        registry = load_default_capability_registry()
        trusted = registry.closure(
            ["combat.block.flying"],
            profile="commander_review",
        )
        self.assertTrue(trusted.trusted)
        self.assertIn("combat.block.reach", trusted.reachable)

        value = _registry_value()
        reach = next(
            row
            for row in value["capabilities"]
            if row["id"] == "combat.block.reach"
        )
        reach["status"] = "blocked"
        reach["blockers"] = ["dependency mutation"]
        closure = CapabilityRegistry(value).closure(
            ["combat.block.flying"],
            profile="commander_review",
        )

        self.assertFalse(closure.trusted)
        self.assertTrue(
            any(
                "status:combat.block.reach:blocked" in blocker
                for blocker in closure.blockers
            )
        )

    def test_hexproof_dependency_fails_closed_without_target_revalidation(self):
        registry = load_default_capability_registry()
        trusted = registry.closure(
            ["target.protection.hexproof_permanent"],
            profile="commander_review",
        )
        self.assertTrue(trusted.trusted)
        self.assertIn("target.revalidate_resolution", trusted.reachable)

        value = _registry_value()
        revalidation = next(
            row
            for row in value["capabilities"]
            if row["id"] == "target.revalidate_resolution"
        )
        revalidation["status"] = "blocked"
        revalidation["blockers"] = ["dependency mutation"]
        closure = CapabilityRegistry(value).closure(
            ["target.protection.hexproof_permanent"],
            profile="commander_review",
        )

        self.assertFalse(closure.trusted)
        self.assertTrue(
            any(
                "status:target.revalidate_resolution:blocked" in blocker
                for blocker in closure.blockers
            )
        )

    def test_shroud_dependency_fails_closed_without_target_revalidation(self):
        registry = load_default_capability_registry()
        trusted = registry.closure(
            ["target.protection.shroud_permanent"],
            profile="commander_review",
        )
        self.assertTrue(trusted.trusted)
        self.assertIn("target.revalidate_resolution", trusted.reachable)

        value = _registry_value()
        revalidation = next(
            row
            for row in value["capabilities"]
            if row["id"] == "target.revalidate_resolution"
        )
        revalidation["status"] = "blocked"
        revalidation["blockers"] = ["dependency mutation"]
        closure = CapabilityRegistry(value).closure(
            ["target.protection.shroud_permanent"],
            profile="commander_review",
        )

        self.assertFalse(closure.trusted)
        self.assertTrue(
            any(
                "status:target.revalidate_resolution:blocked" in blocker
                for blocker in closure.blockers
            )
        )

    def test_draw_subcapabilities_fail_closed_without_base(self):
        registry = load_default_capability_registry()
        for capability_id in (
            "zone.draw.reveal_as_drawn",
            "zone.draw.result_generated_ordering",
            "zone.draw.specifically_drawn_card_actions",
        ):
            with self.subTest(capability_id=capability_id):
                trusted = registry.closure(
                    [capability_id], profile="commander_review"
                )
                self.assertTrue(trusted.trusted)
                self.assertIn(
                    "zone.draw.library_to_hand", trusted.reachable
                )

        value = _registry_value()
        base = next(
            row
            for row in value["capabilities"]
            if row["id"] == "zone.draw.library_to_hand"
        )
        base["status"] = "blocked"
        base["blockers"] = ["dependency mutation"]
        mutated = CapabilityRegistry(value)
        for capability_id in (
            "zone.draw.reveal_as_drawn",
            "zone.draw.result_generated_ordering",
            "zone.draw.specifically_drawn_card_actions",
        ):
            with self.subTest(mutated=capability_id):
                closure = mutated.closure(
                    [capability_id], profile="commander_review"
                )
                self.assertFalse(closure.trusted)
                self.assertTrue(
                    any(
                        "status:zone.draw.library_to_hand:blocked"
                        in blocker
                        for blocker in closure.blockers
                    )
                )

    def test_canonical_damage_assignment_fails_closed_without_strike_steps(
        self,
    ):
        value = _registry_value()
        strike_steps = next(
            row
            for row in value["capabilities"]
            if row["id"] == "combat.damage.participation.strike_steps"
        )
        strike_steps["status"] = "blocked"
        strike_steps["blockers"] = ["dependency mutation"]

        closure = CapabilityRegistry(value).closure(
            ["combat.damage.assignment.canonical"],
            profile="commander_review",
        )

        self.assertFalse(closure.trusted)
        self.assertTrue(
            any(
                "status:combat.damage.participation.strike_steps:blocked"
                in blocker
                for blocker in closure.blockers
            )
        )

    def test_closure_is_transitive_deterministic_and_profile_scoped(self):
        registry = load_default_capability_registry()
        first = registry.closure(
            [
                "damage.result.multitype_permanent",
                "damage.result.player_life",
                "damage.source.stack_current_or_lki",
                "target.public.player_or_damageable_permanent",
            ],
            profile="commander_review",
        )
        second = registry.closure(
            reversed(first.requested), profile="commander_review"
        )
        self.assertTrue(first.trusted)
        self.assertEqual(first, second)
        self.assertIn("damage.amount.positive", first.reachable)
        self.assertIn("target.revalidate_resolution", first.reachable)
        self.assertNotIn("damage.result.infect", first.reachable)
        self.assertNotIn("damage.result.wither", first.reachable)
        self.assertNotIn("damage.replacement.order", first.reachable)
        with self.assertRaisesRegex(
            CapabilityRegistryError, "Unknown capability profile"
        ):
            registry.closure(first.requested, profile="vintage-chaos")

    def test_registry_rejects_cycles_and_incomplete_trust_evidence(self):
        value = _registry_value()
        target_revalidation = next(
            row
            for row in value["capabilities"]
            if row["id"] == "target.revalidate_resolution"
        )
        target_revalidation["dependencies"] = [
            "target.public.player_or_damageable_permanent"
        ]
        target_revalidation["dependency_fail_closed_status"] = "passed"
        target_revalidation["dependency_fail_closed_rationale"] = ""
        with self.assertRaisesRegex(
            CapabilityRegistryError, "dependency cycle"
        ):
            CapabilityRegistry(value)

        value = _registry_value()
        target_revalidation = next(
            row
            for row in value["capabilities"]
            if row["id"] == "target.revalidate_resolution"
        )
        target_revalidation["negative_tests"] = []
        with self.assertRaisesRegex(
            CapabilityRegistryError, "requires negative_tests"
        ):
            CapabilityRegistry(value)

    def test_registry_rejects_schema_drift_and_type_coercion(self):
        value = _registry_value()
        value["future_trust_switch"] = True
        with self.assertRaisesRegex(
            CapabilityRegistryError, "unknown fields"
        ):
            CapabilityRegistry(value)

        value = _registry_value()
        value["capabilities"][0]["version"] = "1"
        with self.assertRaisesRegex(
            CapabilityRegistryError, "version must be positive"
        ):
            CapabilityRegistry(value)

    def test_registry_validates_string_lists_and_owns_nested_applicability(self):
        value = _registry_value()
        row = value["capabilities"][0]
        inputs = row["applicability"]["inputs"]
        registry = CapabilityRegistry(value)
        applicable_inputs = inputs.copy()
        inputs.append("external mutation")
        result = registry.capability(row["id"])
        self.assertEqual(applicable_inputs, result["applicability"]["inputs"])
        result["applicability"]["inputs"].append("returned mutation")
        self.assertEqual(
            applicable_inputs, registry.capability(row["id"])["applicability"]["inputs"]
        )

        for malformed in ("not a list", [1], ["\u2003"], ["duplicate", "duplicate"]):
            with self.subTest(malformed=malformed):
                row["applicability"]["inputs"] = malformed
                with self.assertRaisesRegex(CapabilityRegistryError, r"applicability\.inputs"):
                    CapabilityRegistry(value)

    def test_unreviewed_node_shape_has_no_capability_mapping(self):
        self.assertEqual(
            (),
            capability_dependencies_for_node(
                effects=[{"op": "damage", "target": "$controller"}],
                target_schema=None,
                mechanic_ids=["cr-120-damage"],
            ),
        )

    def test_damage_aftermath_shape_requires_its_narrow_capability(self):
        dependencies = capability_dependencies_for_node(
            effects=[
                {
                    "op": "choose_damage_source",
                    "shield": {
                        "op": "create_damage_prevention_shield",
                        "aftermath": [{"kind": "deal_damage"}],
                    },
                }
            ],
            target_schema=None,
            mechanic_ids=["cr-615-prevention-effects"],
        )

        self.assertIn("damage.prevention.persistent_amount", dependencies)
        self.assertIn("damage.prevention.aftermath.damage", dependencies)


class GeneratedCapabilityTrustTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(DB_PATH)
        cls.registry = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_generated_bolt_uses_exact_trusted_capability_closure(self):
        record = _lightning_bolt_record()
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_duel",
        )
        self.assertEqual("exact", ir.status)
        node = ir.faces[0].nodes[0]
        self.assertEqual(
            (
                "damage.amount.positive",
                "damage.result.multitype_permanent",
                "damage.result.player_life",
                "damage.source.stack_current_or_lki",
                "target.public.player_or_damageable_permanent",
            ),
            node.capability_dependencies,
        )
        self.assertIn("damage.result.battle_defense", node.capability_closure)
        self.assertNotIn("damage.result.infect", node.capability_closure)
        self.assertIsNotNone(node.capability_fingerprint)

        program = generated_programs(
            self.db,
            record,
            trust_level="trusted",
            capability_registry=self.registry,
            capability_profile="commander_duel",
        )[0]
        self.assertEqual("trusted", program.trust_level)
        self.assertFalse(program.requires_arbiter)
        self.assertEqual(
            list(node.capability_dependencies),
            program.capability_dependencies,
        )
        self.assertTrue(program.capability_closure["trusted"])
        self.assertEqual(
            "capability_closure_verified",
            program.provenance["dependency_trust"],
        )
        self.assertEqual(
            "capability_closure_verified",
            program.provenance["review_status"],
        )
        self.assertEqual(
            self.registry.fingerprint,
            program.provenance["capability_registry_fingerprint"],
        )
        self.assertEqual(
            program.to_dict(),
            SemanticProgram.from_dict(program.to_dict()).to_dict(),
        )
        semantic_schema = json.loads(
            (
                ROOT / "schemas" / "semantic-program.schema.json"
            ).read_text(encoding="utf-8")
        )
        jsonschema.Draft202012Validator(semantic_schema).validate(
            program.to_dict()
        )
        tampered = program.to_dict()
        tampered["capability_closure"]["trusted"] = False
        tampered["capability_closure"]["blockers"] = ["tampered"]
        with self.assertRaisesRegex(
            ValueError, "trusted unblocked capability closure"
        ):
            SemanticProgram.from_dict(tampered)

    def test_mutated_dependency_fails_closed_without_broad_family_wait(self):
        value = _registry_value()
        result = next(
            row
            for row in value["capabilities"]
            if row["id"] == "damage.result.player_life"
        )
        result["status"] = "blocked"
        result["blockers"] = ["test mutation"]
        mutated = CapabilityRegistry(value)
        record = _lightning_bolt_record()
        ir = compile_oracle_card(
            record,
            capability_registry=mutated,
            capability_profile="commander_duel",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(ir.material_residuals)
        self.assertTrue(
            any(
                "damage.result.player_life" in blocker
                for blocker in ir.material_residuals[0].blockers
            )
        )
        with self.assertRaisesRegex(
            ValueError, "material Oracle residuals remain"
        ):
            generated_programs(
                self.db,
                record,
                trust_level="trusted",
                capability_registry=mutated,
                capability_profile="commander_duel",
            )

    def test_damage_aftermath_dependency_fails_closed(self):
        value = _registry_value()
        aftermath = next(
            row
            for row in value["capabilities"]
            if row["id"] == "damage.prevention.aftermath.damage"
        )
        aftermath["status"] = "blocked"
        aftermath["blockers"] = ["test mutation"]
        mutated = CapabilityRegistry(value)

        ir = compile_oracle_card(
            self.db.lookup("Deflecting Palm"),
            capability_registry=mutated,
            capability_profile="commander_review",
        )

        self.assertNotEqual("exact", ir.status)
        self.assertTrue(
            any(
                "damage.prevention.aftermath.damage" in blocker
                for residual in ir.material_residuals
                for blocker in residual.blockers
            )
        )

    def test_unrecognized_text_remains_residual_with_capability_registry(self):
        record = _lightning_bolt_record()
        changed = replace(
            record,
            oracle_text=record.oracle_text + " Then copy this spell.",
        )
        ir = compile_oracle_card(
            changed,
            capability_registry=self.registry,
            capability_profile="commander_duel",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(ir.material_residuals)

    def test_capability_profile_is_validated_even_for_textless_card(self):
        with self.assertRaisesRegex(ValueError, "Unknown capability profile"):
            compile_oracle_card(
                replace(_lightning_bolt_record(), oracle_text=""),
                capability_registry=self.registry,
                capability_profile="unknown-profile",
            )


if __name__ == "__main__":
    unittest.main()
