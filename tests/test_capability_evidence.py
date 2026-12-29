from __future__ import annotations

from copy import copy, deepcopy
import hashlib
import json
import os
from pathlib import Path
import pickle
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from quorune.rules import capabilities as capability_owner, evidence as evidence_owner
from scripts import update_capability_evidence as evidence_generator

from quorune.rules.capabilities import (
    CapabilityRegistry,
    CapabilityRegistryError,
    load_default_capability_registry,
)
from quorune.rules.evidence import (
    CapabilityEvidenceError,
    capability_evidence_fingerprint,
    load_capability_evidence_index,
    validate_capability_evidence_index,
)
from scripts.update_capability_evidence import (
    DECLARATIONS_PATH,
    EvidenceGenerationError,
    REGISTRY_PATH,
    ROOT,
    build_index,
    discover_tests,
)
from quorune.rules.evidence_storage import read_evidence_document


class EvidenceTestDiscoveryTests(unittest.TestCase):
    def test_evidence_test_discovery_reuses_only_current_source_contents(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            tests = root / "tests"
            tests.mkdir()
            source = tests / "test_controls.py"
            original = "class Case:\n    async def test_left(self):\n        pass\n"
            source.write_text(original, encoding="utf-8", newline="\n")
            timestamp = source.stat()

            with patch.object(evidence_generator.ast, "parse",
                              wraps=evidence_generator.ast.parse) as parse:
                first = discover_tests(root)
                self.assertEqual({"test_left": "tests.test_controls.Case.test_left"}, first)
                first.clear()
                self.assertEqual({"test_left": "tests.test_controls.Case.test_left"}, discover_tests(root))
                self.assertEqual(1, parse.call_count)

            renamed = original.replace("test_left", "test_next")
            source.write_text(renamed, encoding="utf-8", newline="\n")
            os.utime(source, ns=(timestamp.st_atime_ns, timestamp.st_mtime_ns))
            self.assertEqual(timestamp.st_size, source.stat().st_size)
            self.assertEqual(timestamp.st_mtime_ns, source.stat().st_mtime_ns)
            expected = {"test_next": "tests.test_controls.Case.test_next"}
            self.assertEqual(expected, discover_tests(root))

            duplicate = tests / "test_other.py"
            duplicate.write_text(renamed, encoding="utf-8")
            with self.assertRaisesRegex(EvidenceGenerationError, "requires unique test names"):
                discover_tests(root)
            duplicate.unlink()
            self.assertEqual(expected, discover_tests(root))

            source.write_text(renamed.replace("):", ") "), encoding="utf-8", newline="\n")
            os.utime(source, ns=(timestamp.st_atime_ns, timestamp.st_mtime_ns))
            with self.assertRaises(SyntaxError):
                discover_tests(root)
            source.unlink()
            self.assertEqual({}, discover_tests(root))


class CapabilityEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry_value = capability_owner.read_capability_registry_document(
            REGISTRY_PATH
        )
        cls.declaration_source = read_evidence_document(DECLARATIONS_PATH)
        cls.discovered = discover_tests(ROOT)

    def test_default_registry_is_bound_to_current_generated_evidence(self):
        registry = load_default_capability_registry()
        value, fingerprint = load_capability_evidence_index(
            registry=registry
        )
        self.assertEqual(fingerprint, registry.evidence_fingerprint)
        self.assertEqual(fingerprint, value["fingerprint"])
        closure = registry.closure(
            ["damage.result.player_life"], profile="commander_duel"
        )
        self.assertTrue(closure.trusted)
        self.assertEqual(fingerprint, closure.evidence_fingerprint)

    def test_unverified_registry_fails_closed(self):
        registry = CapabilityRegistry(self.registry_value)
        closure = registry.closure(
            ["damage.result.player_life"], profile="commander_duel"
        )
        self.assertFalse(closure.trusted)
        self.assertIn("evidence_index:unverified", closure.blockers)

    def test_evidence_validation_reuses_one_defensive_capability_snapshot(self):
        registry = CapabilityRegistry(self.registry_value)
        value = read_evidence_document(ROOT / "quorune/rules/capability-evidence.json")
        with patch.object(registry, "capabilities", wraps=registry.capabilities) as snapshot, patch.object(
            registry, "capability", side_effect=AssertionError("repeated per-declaration copy")
        ):
            self.assertEqual(value["fingerprint"], validate_capability_evidence_index(value, registry=registry))
            snapshot.assert_called_once_with()
        changed = deepcopy(value)
        changed["declarations"][0]["capability_id"] = "missing.capability"
        with self.assertRaisesRegex(CapabilityEvidenceError, "Unknown capability evidence target"):
            validate_capability_evidence_index(changed, registry=registry)
        stale_registry = CapabilityRegistry({**self.registry_value, "registry_version": self.registry_value["registry_version"] + 1})
        with self.assertRaisesRegex(CapabilityEvidenceError, "registry fingerprint is stale"):
            validate_capability_evidence_index(value, registry=stale_registry)

    def test_verified_strings_rechecks_an_edited_list_and_preserves_field_errors(self):
        verified = {}
        strings = ["400.7", "113.7a"]
        verify = evidence_owner._verified_strings
        self.assertEqual(("400.7", "113.7a"), verify(strings, field="rules", verified=verified))
        self.assertEqual(("400.7", "113.7a"), verify(strings.copy(), field="rules", verified=verified))
        for edited, message in (
            (["400.7", " "], "profiles must be a list of nonempty strings"),
            (["400.7", {}], "profiles must be a list of nonempty strings"),
            (["400.7", True], "profiles must be a list of nonempty strings"),
            (["400.7", "400.7"], "profiles must contain unique values"),
        ):
            with self.subTest(edited=edited):
                strings[:] = edited
                with self.assertRaisesRegex(CapabilityEvidenceError, message):
                    verify(strings, field="profiles", verified=verified)
        self.assertEqual({("400.7", "113.7a"): ("400.7", "113.7a")}, verified)

    def test_removed_or_renamed_test_invalidates_declaration(self):
        source = deepcopy(self.declaration_source)
        source["declarations"][0]["test_id"] += "_renamed"
        with self.assertRaisesRegex(
            EvidenceGenerationError, "Removed or renamed evidence test"
        ):
            build_index(
                registry_value=self.registry_value,
                declaration_source=source,
                discovered_test_ids=set(self.discovered.values()),
            )

    def test_registry_validation_test_cannot_substitute_for_behavior(self):
        source = deepcopy(self.declaration_source)
        source["declarations"][0]["test_id"] = (
            "tests.test_rule_capabilities.CapabilityRegistryTests."
            "test_registry_matches_schema_rules_snapshot_and_test_evidence"
        )
        with self.assertRaisesRegex(
            EvidenceGenerationError,
            "Registry-validation tests cannot be behavioral evidence",
        ):
            build_index(
                registry_value=self.registry_value,
                declaration_source=source,
                discovered_test_ids=set(self.discovered.values()),
            )

    def test_duplicate_and_wrong_rule_declarations_fail(self):
        registry = CapabilityRegistry(self.registry_value)
        source = deepcopy(self.declaration_source)
        index = build_index(
            registry_value=self.registry_value,
            declaration_source=source,
            discovered_test_ids=set(self.discovered.values()),
        )
        duplicate = deepcopy(index)
        duplicate["declarations"].append(
            deepcopy(duplicate["declarations"][0])
        )
        with self.assertRaisesRegex(
            CapabilityEvidenceError, "Duplicate capability evidence"
        ):
            validate_capability_evidence_index(
                duplicate, registry=registry
            )

        source = deepcopy(self.declaration_source)
        source["declarations"][0]["official_rule_ids"] = ["999.999"]
        with self.assertRaisesRegex(
            EvidenceGenerationError, "unknown official rule"
        ):
            build_index(
                registry_value=self.registry_value,
                declaration_source=source,
                discovered_test_ids=set(self.discovered.values()),
            )

    def test_trusted_status_rejects_conflated_or_surviving_mutation(self):
        value = deepcopy(self.registry_value)
        row = next(
            item
            for item in value["capabilities"]
            if item["id"] == "damage.result.player_life"
        )
        row["implementation_mutation_status"] = "survived"
        with self.assertRaisesRegex(
            CapabilityRegistryError, "killed implementation mutation"
        ):
            CapabilityRegistry(value)

        value = deepcopy(self.registry_value)
        row = next(
            item
            for item in value["capabilities"]
            if item["id"] == "damage.result.player_life"
        )
        row["dependency_fail_closed_status"] = "not_run"
        with self.assertRaisesRegex(
            CapabilityRegistryError, "passed dependency fail-closed"
        ):
            CapabilityRegistry(value)

    def test_minimum_trusted_evidence_cannot_be_waived_by_registry_row(self):
        target_id = "damage.result.player_life"
        registry = CapabilityRegistry(self.registry_value)
        index = build_index(
            registry_value=self.registry_value,
            declaration_source=self.declaration_source,
            discovered_test_ids=set(self.discovered.values()),
        )
        for evidence_class in ("positive", "negative", "replay", "mutation"):
            with self.subTest(evidence_class=evidence_class):
                changed = deepcopy(index)
                changed["declarations"] = [
                    row
                    for row in changed["declarations"]
                    if not (
                        row["capability_id"] == target_id
                        and row["evidence_class"] == evidence_class
                    )
                ]
                changed["fingerprint"] = capability_evidence_fingerprint(
                    changed
                )
                with self.assertRaisesRegex(
                    CapabilityEvidenceError,
                    rf"{target_id} lacks explicit evidence:.*{evidence_class}",
                ):
                    validate_capability_evidence_index(
                        changed, registry=registry
                    )

    def test_required_evidence_empty_and_unresolvable_component_fail_trust(self):
        value = deepcopy(self.registry_value)
        row = next(
            item
            for item in value["capabilities"]
            if item["id"] == "damage.result.player_life"
        )
        row["required_evidence"] = []
        with self.assertRaisesRegex(
            CapabilityRegistryError, "must require minimum evidence"
        ):
            CapabilityRegistry(value)

        value = deepcopy(self.registry_value)
        row = next(
            item
            for item in value["capabilities"]
            if item["id"] == "damage.result.player_life"
        )
        row["implementation_components"] = ["missing.module.Symbol"]
        with self.assertRaisesRegex(
            CapabilityRegistryError, "resolvable implementation component"
        ):
            CapabilityRegistry(value)

    def test_required_evidence_must_cover_every_supported_profile(self):
        registry = CapabilityRegistry(self.registry_value)
        index = build_index(
            registry_value=self.registry_value,
            declaration_source=self.declaration_source,
            discovered_test_ids=set(self.discovered.values()),
        )
        target_id = "damage.result.player_life"
        changed = deepcopy(index)
        for row in changed["declarations"]:
            if (
                row["capability_id"] == target_id
                and row["evidence_class"] == "positive"
            ):
                row["supported_profiles"] = ["commander_duel"]
        changed["fingerprint"] = capability_evidence_fingerprint(changed)
        with self.assertRaisesRegex(
            CapabilityEvidenceError,
            "positive evidence does not cover supported profiles",
        ):
            validate_capability_evidence_index(changed, registry=registry)

import tempfile
from quorune.rules import evidence, evidence_storage


class VerifiedEvidenceFingerprintCacheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.rules.capabilities import read_capability_registry_document
        cls.registry_value = read_capability_registry_document("quorune/rules/capability-registry.json")
        cls.evidence_value = evidence_storage.read_evidence_document(evidence.DEFAULT_CAPABILITY_EVIDENCE)
        cls.base = Path(tempfile.gettempdir()).resolve()

    def setUp(self):
        from quorune.rules.capabilities import write_capability_registry_document
        self.directory = tempfile.TemporaryDirectory(prefix="quorune-evidence-cache-")
        self.root = Path(self.directory.name).resolve()
        self.registry_path = self.root / "registry.json"
        self.evidence_path = self.root / "evidence.json"
        write_capability_registry_document(self.registry_path, self.registry_value)
        evidence_storage.write_evidence_document(self.evidence_path, self.evidence_value)
        self.registry = CapabilityRegistry.from_path(self.registry_path)
        self.cache = evidence._VerifiedEvidenceFingerprintCache()

    def tearDown(self):
        self.assertTrue(self.root.is_relative_to(self.base))
        self.assertTrue(self.root.name.startswith('quorune-evidence-cache-'))
        self.directory.cleanup()

    def test_identical_content_reuses_only_the_actual_validation_fingerprint(self):
        original = evidence.validate_capability_evidence_index
        with patch.object(evidence, "validate_capability_evidence_index", wraps=original) as validate:
            first = self.cache.fingerprint(self.registry, self.evidence_path)
            second = self.cache.fingerprint(self.registry, self.evidence_path)
        self.assertEqual(first, second)
        self.assertEqual(1, validate.call_count)
        self.assertIsInstance(first, str)

    def test_owned_decoded_document_preserves_validation_and_its_input(self):
        document = deepcopy(self.evidence_value)
        original = deepcopy(document)
        expected = document["fingerprint"]
        self.assertEqual(expected, evidence.validate_capability_evidence_index(
            document, registry=self.registry, _owns_document=True,
        ))
        self.assertEqual(original, document)
        # Python mapping callers keep the JSON normalization of their inputs.
        legacy = {**document, "declarations": tuple(document["declarations"])}
        self.assertEqual(expected, evidence.validate_capability_evidence_index(legacy, registry=self.registry))
        document["declarations"][0]["applicability_note"] += " "
        with self.assertRaisesRegex(evidence.CapabilityEvidenceError, "not canonically ordered"):
            evidence.validate_capability_evidence_index(document, registry=self.registry, _owns_document=True)
        self.assertEqual(expected, self.cache.fingerprint(self.registry, self.evidence_path))
        with patch.object(evidence, "_checked_evidence_declarations",
                          side_effect=evidence.CapabilityEvidenceError("envelope policy withheld")):
            with self.assertRaisesRegex(evidence.CapabilityEvidenceError, "envelope policy withheld"):
                self.cache.fingerprint(self.registry, self.evidence_path)

    def test_same_size_and_mtime_changed_content_cannot_reuse_trust(self):
        fingerprint = self.cache.fingerprint(self.registry, self.evidence_path)
        evidence_text = self.evidence_path.read_text(encoding="utf-8")
        stat = self.evidence_path.stat()
        self.assertEqual(1, evidence_text.count(fingerprint))
        changed = evidence_text.replace(fingerprint, "0" * len(fingerprint), 1)
        self.evidence_path.write_text(changed, encoding="utf-8", newline="\n")
        os.utime(self.evidence_path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(stat.st_size, self.evidence_path.stat().st_size)
        self.assertEqual(stat.st_mtime_ns, self.evidence_path.stat().st_mtime_ns)
        with self.assertRaises(evidence.CapabilityEvidenceError):
            self.cache.fingerprint(self.registry, self.evidence_path)

    def test_changed_registry_cannot_borrow_the_other_registry_certificate(self):
        self.cache.fingerprint(self.registry, self.evidence_path)
        value = deepcopy(self.registry_value)
        value["registry_version"] += 1
        other = CapabilityRegistry(value)
        self.assertNotEqual(self.registry.fingerprint, other.fingerprint)
        with self.assertRaises(evidence.CapabilityEvidenceError):
            self.cache.fingerprint(other, self.evidence_path)

    def test_invalid_content_is_never_cached_and_restoring_valid_content_works(self):
        fingerprint = self.cache.fingerprint(self.registry, self.evidence_path)
        original_manifest = self.evidence_path.read_text(encoding="utf-8")
        self.evidence_path.write_text("{malformed", encoding="utf-8")
        for _ in range(2):
            with self.assertRaises(evidence_storage.EvidenceStorageError):
                self.cache.fingerprint(self.registry, self.evidence_path)
        self.evidence_path.write_text(original_manifest, encoding="utf-8", newline="\n")
        self.assertEqual(fingerprint, self.cache.fingerprint(self.registry, self.evidence_path))

    def test_current_validator_and_decoder_replacements_do_not_hit_old_certificates(self):
        self.cache.fingerprint(self.registry, self.evidence_path)
        with patch.object(evidence, "validate_capability_evidence_index",
                          side_effect=evidence.CapabilityEvidenceError("policy withheld")) as validate:
            with self.assertRaises(evidence.CapabilityEvidenceError):
                self.cache.fingerprint(self.registry, self.evidence_path)
            self.assertEqual(1, validate.call_count)
        with patch.object(evidence_storage, "unpack_evidence_document", side_effect=ValueError("codec withheld")):
            with self.assertRaises(ValueError):
                self.cache.fingerprint(self.registry, self.evidence_path)

    def test_deleted_source_is_not_hidden_by_a_warm_certificate(self):
        self.cache.fingerprint(self.registry, self.evidence_path)
        self.evidence_path.unlink()
        with self.assertRaises(FileNotFoundError):
            self.cache.fingerprint(self.registry, self.evidence_path)

    def test_nested_field_validation_policy_changes_do_not_reuse_old_certificates(self):
        self.cache.fingerprint(self.registry, self.evidence_path)
        with patch.object(evidence, "_exact_fields",
                          side_effect=evidence.CapabilityEvidenceError("field policy withheld")) as validate:
            with self.assertRaises(evidence.CapabilityEvidenceError):
                self.cache.fingerprint(self.registry, self.evidence_path)
            self.assertEqual(1, validate.call_count)

    def test_bounded_eviction_revalidates_old_content(self):
        cache = evidence._VerifiedEvidenceFingerprintCache(capacity=2)
        paths = [self.root / (str(i) + ".json") for i in range(3)]
        for path in paths:
            evidence_storage.write_evidence_document(path, self.evidence_value)
        original = evidence.validate_capability_evidence_index
        with patch.object(evidence, "validate_capability_evidence_index", wraps=original) as validate:
            for path in paths:
                cache.fingerprint(self.registry, path)
            self.assertEqual(3, validate.call_count)
            cache.fingerprint(self.registry, paths[0])
            self.assertEqual(4, validate.call_count)

    def test_default_wrapper_keeps_distinct_registries_and_existing_nested_snapshot(self):
        with patch.object(evidence, "_DEFAULT_EVIDENCE_FINGERPRINT_CACHE", self.cache), \
                patch.object(evidence, "DEFAULT_CAPABILITY_EVIDENCE", self.evidence_path):
            first = evidence._load_verified_default_capability_registry(self.registry_path)
            expected = first.evidence_fingerprint
            first._evidence_fingerprint = None
            second = evidence._load_verified_default_capability_registry(self.registry_path)
            self.assertIsNot(first, second)
            self.assertIsNone(first.evidence_fingerprint)
            self.assertEqual(expected, second.evidence_fingerprint)
            with evidence._capability_validation_snapshot():
                nested = evidence._load_verified_default_capability_registry(self.registry_path)
                self.assertIs(nested, evidence._load_verified_default_capability_registry(self.registry_path))

    def test_string_rule_policy_changes_do_not_reuse_a_warm_fingerprint(self):
        self.cache.fingerprint(self.registry, self.evidence_path)
        with patch.object(evidence, "_strings", side_effect=CapabilityEvidenceError("rules withheld")):
            with self.assertRaisesRegex(CapabilityEvidenceError, "rules withheld"):
                self.cache.fingerprint(self.registry, self.evidence_path)

    def test_test_identity_policy_changes_do_not_reuse_a_warm_fingerprint(self):
        import re
        self.cache.fingerprint(self.registry, self.evidence_path)
        with patch.object(evidence, "_TEST_ID", re.compile(r"never-valid")):
            with self.assertRaisesRegex(CapabilityEvidenceError, "test_id"):
                self.cache.fingerprint(self.registry, self.evidence_path)

    def test_registry_accessor_policy_changes_cannot_reuse_an_old_result(self):
        self.cache.fingerprint(self.registry, self.evidence_path)
        with patch.object(type(self.registry), "capabilities", side_effect=CapabilityEvidenceError("registry withheld")):
            with self.assertRaisesRegex(CapabilityEvidenceError, "registry withheld"):
                self.cache.fingerprint(self.registry, self.evidence_path)

    def test_in_place_validator_code_change_cannot_reuse_a_warm_fingerprint(self):
        self.cache.fingerprint(self.registry, self.evidence_path)
        def withheld(value, *, registry, _owns_document=False):
            raise CapabilityEvidenceError('validator code withheld')
        validator = evidence.validate_capability_evidence_index
        original_code = validator.__code__
        try:
            validator.__code__ = withheld.__code__
            with self.assertRaisesRegex(CapabilityEvidenceError, 'validator code withheld'):
                self.cache.fingerprint(self.registry, self.evidence_path)
        finally:
            validator.__code__ = original_code


class VerifiedRegistryBackingTests(unittest.TestCase):
    CAPABILITY = "fixture.static.effect"

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        package = root / "quorune"
        (package / "rules").mkdir(parents=True)
        (package / "witness").mkdir()
        self.origin = "class Export: pass\n"
        self.module = package / "witness" / "__init__.py"
        self.module.write_text(self.origin, encoding="utf-8", newline="\n")
        self.shadow = package / "witness.py"
        self.path = root / "registry.json"
        self.index = root / "evidence.json"
        self.cache = evidence._VerifiedRegistryBackingCache()
        self.enterContext(patch("quorune.rules.component_resolution.__file__", str(package / "rules" / "resolver.py")))
        self.enterContext(patch.object(evidence, "_DEFAULT_REGISTRY_BACKING_CACHE", self.cache))
        self.enterContext(patch.object(evidence, "DEFAULT_CAPABILITY_EVIDENCE", self.index))

        row = {
            "id": self.CAPABILITY, "version": 1, "official_rules": ["613.1"],
            "supported_profiles": ["commander_review"],
            "applicability": {"summary": "Synthetic static effect", "inputs": [], "outputs": [], "exclusions": []},
            "dependencies": [], "implementation_components": ["quorune.witness.Export"],
            "required_evidence": ["positive", "negative", "replay"],
            "dependency_fail_closed_status": "not_applicable", "dependency_fail_closed_rationale": "No dependencies",
            "implementation_mutation_status": "killed", "implementation_mutation_rationale": "Fixture",
            "blockers": [], "status": "trusted",
        }
        for kind, field in (('positive', 'positive_tests'), ('negative', 'negative_tests'), ('replay', 'replay_tests'),
                            ('interaction', 'interaction_tests'), ('multiplayer', 'multiplayer_tests'), ('privacy', 'privacy_tests')):
            row[field] = ["test_fixture"] if kind in row["required_evidence"] else []
        value = {
            "schema_version": 1, "registry_version": 1, "effective_date": "2026-08-07", "source_sha256": "0" * 64,
            "profiles": ["commander_review"], "aggregates": [], "capabilities": [row],
        }
        capability_owner.write_capability_registry_document(self.path, value)
        reference = CapabilityRegistry.from_path(self.path)
        index = {
            "schema_version": 1, "registry_fingerprint": reference.fingerprint,
            "declaration_source_fingerprint": "0" * 64,
            "declarations": [
                {"capability_id": self.CAPABILITY, "evidence_class": name, "test_id": "tests.test_fixture.test_witness",
                 "official_rule_ids": ["613.1"], "supported_profiles": ["commander_review"], "applicability_note": "Fixture"}
                for name in ("mutation", "negative", "positive", "replay")
            ],
        }
        index["fingerprint"] = capability_evidence_fingerprint(index)
        evidence_storage.write_evidence_document(self.index, index)
        self.registry = reference
        self.evidence = index

    def load(self):
        return evidence._load_verified_default_capability_registry(self.path)

    def test_packed_evidence_matches_canonical_utf8_and_ordinal_order(self):
        document = deepcopy(self.evidence)
        for number, row in enumerate(document["declarations"]):
            row["applicability_note"] = 'Quoted "text" Ω 🃏\nline ' + str(number % 2)
            row["test_id"] += "_" + str(number)
        document["fingerprint"] = capability_evidence_fingerprint(document)
        expected = validate_capability_evidence_index(document, registry=self.registry)
        for count in (1, 2, 4):
            with self.subTest(shards=count):
                evidence_storage.write_evidence_document(self.index, document, shard_count=count)
                manifest, entries = evidence_storage._read_evidence_bundle(self.index)
                if hasattr(evidence._native, "packed_evidence_rows"):
                    self.assertEqual(expected, evidence._packed_fingerprint(self.registry, manifest, entries))
                self.assertEqual(expected, self.load().evidence_fingerprint)
                public, fingerprint = load_capability_evidence_index(self.index, registry=self.registry)
                self.assertEqual((document, expected), (public, fingerprint))

    def test_packed_evidence_rejects_malformed_references_with_original_diagnostics(self):
        evidence_storage.write_evidence_document(self.index, self.evidence, shard_count=1)
        manifest = json.loads(self.index.read_bytes())
        entry = manifest["shards"][0]
        path = self.index.parent / entry["path"]
        original = json.loads(path.read_bytes())
        cache = evidence._VerifiedEvidenceFingerprintCache()
        expected = self.evidence["fingerprint"]
        self.assertEqual(expected, cache.fingerprint(self.registry, self.index))
        encode = getattr(evidence._native, "packed_evidence_rows", None)
        if encode is not None:
            one = deepcopy(original["groups"])
            one[0]["references"] = one[0]["references"][:1]
            self.assertIsNotNone(encode(one, original["test_ids"], 1))
            for count in (True, 1.0, -1, 2**100):
                self.assertIsNone(encode(one, original["test_ids"], count))

        def changed_shards():
            for column, value in ((0, False), (0, 0.0), (0, -1), (0, 1), (0, 4), (0, 2**100),
                                  (1, False), (1, "unknown"), (1, "negative"),
                                  (2, False), (2, 0.0), (2, -1), (2, 1), (2, 2**100)):
                shard = deepcopy(original)
                shard["groups"][0]["references"][0][column] = value
                yield ("reference", column, value), shard
            for table in ([], [True], ["bad-id"], original["test_ids"] * 2,
                          [*original["test_ids"], "tests.test_unused.test_unused"]):
                yield ("test_ids", table), {**original, "test_ids": table}
            for field, value in (("storage_schema_version", True), ("storage_schema_version", 2.0),
                                 ("document", {"extra": True}), ("groups", []), ("extra", None)):
                yield (field, value), {**original, field: value}
            for name, value in (("capability_id", "missing"), ("applicability_note", " "),
                                ("official_rule_ids", ["404"]), ("supported_profiles", ["other"]),
                                ("official_rule_ids", ["613.1", "613.1"]), ("test_id", "extra")):
                shard = deepcopy(original)
                shard["groups"][0]["common"][name] = value
                yield (name, value), shard

        for case, changed in changed_shards():
            with self.subTest(case=case):
                payload = json.dumps(changed).encode()
                path.write_bytes(payload)
                entry["sha256"] = hashlib.sha256(payload).hexdigest()
                self.index.write_text(json.dumps(manifest), encoding="utf-8")
                with self.assertRaises(ValueError) as reference:
                    load_capability_evidence_index(self.index, registry=self.registry)
                with self.assertRaises(type(reference.exception)) as actual:
                    cache.fingerprint(self.registry, self.index)
                self.assertEqual(str(reference.exception), str(actual.exception))
                self.assertEqual(1, len(cache._entries))

    def test_packed_evidence_rejects_stale_bytes_cross_shard_order_and_missing_coverage(self):
        cache = evidence._VerifiedEvidenceFingerprintCache()
        self.assertEqual(self.evidence["fingerprint"], cache.fingerprint(self.registry, self.index))
        manifest = json.loads(self.index.read_bytes())
        entry = manifest["shards"][0]
        shard = self.index.parent / entry["path"]
        stamp = shard.stat()
        shard.write_bytes(shard.read_bytes().replace(b"Fixture", b"Changed"))
        os.utime(shard, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.assertEqual(stamp.st_size, shard.stat().st_size)
        with self.assertRaisesRegex(evidence_storage.EvidenceStorageError, "sha256 mismatch"):
            cache.fingerprint(self.registry, self.index)
        rows = self.evidence["declarations"]
        for case, declarations, reason in (
            ("duplicate", [rows[0], *rows], "Duplicate"),
            ("order", list(reversed(rows)), "canonically ordered"),
            ("missing", rows[1:], "lacks explicit evidence"),
        ):
            with self.subTest(case=case):
                document = {**self.evidence, "declarations": declarations}
                document["fingerprint"] = capability_evidence_fingerprint(document)
                evidence_storage.write_evidence_document(self.index, document)
                with self.assertRaisesRegex(CapabilityEvidenceError, reason):
                    cache.fingerprint(self.registry, self.index)

    def test_packed_evidence_never_supersedes_replaced_validation_policy(self):
        cache = evidence._VerifiedEvidenceFingerprintCache()
        expected = cache.fingerprint(self.registry, self.index)
        for name in ("_validate_evidence_declaration_row", "_verify_trusted_capability_coverage", "_hash"):
            with self.subTest(name=name), patch.object(
                evidence, name, side_effect=CapabilityEvidenceError("policy withheld"),
            ) as check:
                with self.assertRaisesRegex(CapabilityEvidenceError, "policy withheld"):
                    cache.fingerprint(self.registry, self.index)
                check.assert_called_once()
        with patch.object(self.registry, "capabilities", side_effect=CapabilityEvidenceError("private policy")):
            with self.assertRaisesRegex(CapabilityEvidenceError, "private policy"):
                cache.fingerprint(self.registry, self.index)
        self.assertEqual(expected, cache.fingerprint(self.registry, self.index))

    def test_warm_backing_is_shared_but_capability_rows_and_verification_are_isolated(self):
        first = self.load()
        entry = self.cache._entry
        self.assertIsNotNone(entry)
        expected = first.closure([self.CAPABILITY], profile="commander_review").to_dict()
        self.assertTrue(expected["trusted"])
        first._evidence_fingerprint = None
        first._capabilities[self.CAPABILITY]["applicability"]["inputs"].append("local change")
        with evidence._capability_validation_snapshot():
            second = self.load()
            with evidence._capability_validation_snapshot():
                self.assertIs(second, self.load())
        self.assertIs(entry, self.cache._entry)
        self.assertIsNot(first, second)
        self.assertEqual([], second.capability(self.CAPABILITY)["applicability"]["inputs"])
        self.assertEqual(expected, second.closure([self.CAPABILITY], profile="commander_review").to_dict())

    def test_warm_graph_pins_closure_and_detaches_first_mutable_access(self):
        cold = self.load()
        normal = self.load()
        untouched = self.load()
        edited = self.load()
        requested = [self.CAPABILITY, "fixture.unknown"]
        profile = "commander_review"
        expected = cold.closure(requested, profile=profile)

        for registry in (normal, untouched):
            self.assertEqual(expected, registry.closure(requested, profile=profile))
            self.assertNotIn("_capability_rows", vars(registry))
        graphs = capability_owner._NATIVE_CAPABILITY_GRAPHS
        self.assertIs(graphs[normal], graphs[untouched])

        edited._capabilities[self.CAPABILITY]["status"] = "blocked"
        changed = edited.closure(requested, profile=profile)
        self.assertIn(f"status:{self.CAPABILITY}:blocked", changed.blockers)
        self.assertNotIn(edited, graphs)
        self.assertEqual(expected, untouched.closure(requested, profile=profile))

        # Cold and warm wrappers both abandon their graph when mutable rows escape.
        for registry in (cold, normal):
            row = registry._capabilities[self.CAPABILITY]
            self.assertNotIn(registry, graphs)
            row["version"] = 2
            row["status"] = "blocked"
            self.assertEqual(changed.blockers, registry.closure(requested, profile=profile).blockers)
            row["dependencies"].append("fixture.extra")
            self.assertEqual(
                ("missing:fixture.extra", "missing:fixture.unknown", f"status:{self.CAPABILITY}:blocked"),
                registry.closure(requested, profile=profile).blockers,
            )
            self.assertNotIn(registry, graphs)

    def test_detached_public_reads_keep_native_graph_and_custom_encoder_exposes_rows(self):
        cold = self.load()
        warm = self.load()
        profile = "commander_review"
        requested = [self.CAPABILITY]
        graphs = capability_owner._NATIVE_CAPABILITY_GRAPHS
        for registry in (cold, warm):
            original = registry.closure(requested, profile=profile)
            graph = graphs[registry]
            registry.capability(self.CAPABILITY)["status"] = "blocked"
            registry.capabilities()[0]["dependencies"].append("fixture.external")
            self.assertNotIn("_capability_rows_exposed", vars(registry))
            self.assertEqual(original, registry.closure(requested, profile=profile))
            self.assertIs(graph, graphs[registry])

        encode = json.dumps

        def alter_row(row):
            row["status"] = "blocked"
            return encode(row)

        with patch.object(json, "dumps", side_effect=alter_row):
            self.assertEqual("blocked", warm.capability(self.CAPABILITY)["status"])
        self.assertNotIn(warm, graphs)
        self.assertIn(f"status:{self.CAPABILITY}:blocked", warm.closure(requested, profile=profile).blockers)
        self.assertTrue(cold.closure(requested, profile=profile).trusted)

    def test_subclass_reference_reader_stays_authoritative(self):
        reads = []

        class CustomRegistry(CapabilityRegistry):
            def _reference_members(self, requested_ids, profile):
                reads.append((requested_ids, profile))
                return super()._reference_members(requested_ids, profile)

        registry = CustomRegistry.from_path(self.path)
        requested = [self.CAPABILITY]
        profile = "commander_review"
        registry.closure(requested, profile=profile)
        registry._capabilities[self.CAPABILITY]["status"] = "blocked"
        self.assertIn(f"status:{self.CAPABILITY}:blocked", registry.closure(requested, profile=profile).blockers)
        self.assertEqual([(tuple(requested), profile)] * 2, reads)
        self.assertNotIn(registry, capability_owner._NATIVE_CAPABILITY_GRAPHS)

    def test_graph_lifetime_and_evidence_certificates_are_independent(self):
        self.load()
        first = self.load()
        unopened = self.load()
        profile = "commander_review"
        requested = [self.CAPABILITY]
        previous = first.closure(requested, profile=profile)
        previous_graph = capability_owner._NATIVE_CAPABILITY_GRAPHS[first]

        index = evidence_storage.read_evidence_document(self.index)
        index["declarations"][0]["applicability_note"] = "New fixture evidence"
        evidence_storage.write_evidence_document(self.index, index)
        with self.assertRaises(CapabilityEvidenceError):
            self.load()
        index["fingerprint"] = capability_evidence_fingerprint(index)
        evidence_storage.write_evidence_document(self.index, index)
        refreshed = self.load()
        second = self.load()
        changed = second.closure(requested, profile=profile)
        self.assertTrue(changed.trusted)
        self.assertEqual(refreshed.evidence_fingerprint, changed.evidence_fingerprint)
        self.assertNotEqual(previous.evidence_fingerprint, changed.evidence_fingerprint)
        self.assertIs(previous_graph, capability_owner._NATIVE_CAPABILITY_GRAPHS[second])
        self.assertEqual(previous, first.closure(requested, profile=profile))
        second._evidence_fingerprint = None
        self.assertIn("evidence_index:unverified", second.closure(requested, profile=profile).blockers)

        self.module.write_text(self.origin + "# replacement proof\n", encoding="utf-8")
        self.load()
        replacement = self.load()
        self.assertEqual(changed, replacement.closure(requested, profile=profile))
        self.assertIsNot(previous_graph, capability_owner._NATIVE_CAPABILITY_GRAPHS[replacement])
        self.assertIs(previous_graph, capability_owner._NATIVE_CAPABILITY_GRAPHS[first])
        self.assertEqual(previous, unopened.closure(requested, profile=profile))
        self.assertIs(previous_graph, capability_owner._NATIVE_CAPABILITY_GRAPHS[unopened])
        self.assertEqual(previous, first.closure(requested, profile=profile))

    def test_shallow_deep_and_pickled_warm_wrappers_preserve_detached_state(self):
        self.load()
        for clone in (copy, deepcopy, lambda value: pickle.loads(pickle.dumps(value))):
            original = self.load()
            self.assertNotIn("_capability_rows", vars(original))
            duplicate = clone(original)
            self.assertIsNot(original, duplicate)
            self.assertNotIn("_verified_backing", vars(duplicate))
            self.assertEqual(original.evidence_fingerprint, duplicate.evidence_fingerprint)
            duplicate._capabilities[self.CAPABILITY]["version"] = 2
            self.assertEqual(2 if clone is copy else 1, original.capability(self.CAPABILITY)["version"])
            self.assertEqual(1, self.load().capability(self.CAPABILITY)["version"])

    def test_missing_source_manifest_and_reference_closure_follow_original_paths(self):
        expected = self.load().closure([self.CAPABILITY], profile="commander_review")
        with patch.object(evidence, "_SOURCE_MANIFEST_TYPE", None):
            ordinary = self.load()
        self.assertIn("_capability_rows", vars(ordinary))
        self.assertNotIn("_verified_backing", vars(ordinary))
        self.assertEqual(expected, ordinary.closure([self.CAPABILITY], profile="commander_review"))

    def test_same_size_restored_timestamp_and_new_shadow_cannot_reuse_backing(self):
        expected = self.load().fingerprint
        entry = self.cache._entry
        stamp = self.module.stat()
        self.module.write_text(self.origin.replace("Export", "Absent"), encoding="utf-8", newline="\n")
        os.utime(self.module, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.assertEqual(stamp.st_size, self.module.stat().st_size)
        self.assertEqual(stamp.st_mtime_ns, self.module.stat().st_mtime_ns)
        with self.assertRaisesRegex(CapabilityRegistryError, "resolvable implementation"):
            self.load()
        self.module.write_text(self.origin, encoding="utf-8", newline="\n")
        self.assertEqual(expected, self.load().fingerprint)
        self.assertIs(entry, self.cache._entry)
        self.shadow.write_text("class Absent: pass\n", encoding="utf-8")
        with self.assertRaisesRegex(CapabilityRegistryError, "resolvable implementation"):
            self.load()
        self.shadow.unlink()
        self.module.unlink()
        with self.assertRaisesRegex(CapabilityRegistryError, "resolvable implementation"):
            self.load()

    def test_changed_registry_decoder_and_in_place_row_validator_use_original_authority(self):
        expected = self.load().fingerprint
        with patch.object(json._default_decoder, "decode", side_effect=ValueError("decoder changed")):
            with self.assertRaisesRegex(ValueError, "decoder changed"):
                self.load()

        def withheld(self, row, *, index):
            raise CapabilityRegistryError("row validator changed")

        validate = CapabilityRegistry._validate_capability
        original = validate.__code__
        try:
            validate.__code__ = withheld.__code__
            with self.assertRaisesRegex(CapabilityRegistryError, "row validator changed"):
                self.load()
        finally:
            validate.__code__ = original
        self.assertEqual(expected, self.load().fingerprint)


class PersistedComponentExportCacheTests(unittest.TestCase):
    def test_persisted_export_cache_reuses_and_fails_closed_on_invalidation(self):
        from quorune.rules import component_resolution

        with TemporaryDirectory() as directory:
            root = Path(directory)
            package = root / "quorune"
            (package / "rules").mkdir(parents=True)
            (package / "witness").mkdir()
            module = package / "witness" / "__init__.py"
            shadow = package / "witness.py"
            origin = "class Export: pass\n"
            module.write_text(origin, encoding="utf-8", newline="\n")
            stamp = module.stat()
            resolver = str(package / "rules" / "resolver.py")
            cache_file = component_resolution._export_cache_path(package)
            component = "quorune.witness.Export"

            with patch("quorune.rules.component_resolution.__file__", resolver):
                component_resolution._reset_persisted_export_cache()
                component_resolution._cached_module_exports.cache_clear()
                with component_resolution._component_source_snapshot(capture_bytes=True):
                    self.assertTrue(component_resolution.implementation_component_resolves(component))
                self.assertTrue(cache_file.is_file())

                # Simulated cold restart: zero in-process caches; hits persisted JSON without ast.parse.
                component_resolution._reset_persisted_export_cache()
                component_resolution._cached_module_exports.cache_clear()
                with patch.object(component_resolution, "_module_exports", side_effect=AssertionError("should hit disk cache")):
                    with component_resolution._component_source_snapshot(capture_bytes=True):
                        self.assertTrue(component_resolution.implementation_component_resolves(component))

                # Same-size edit with restored mtime_ns MUST miss persisted cache on cold restart.
                module.write_text(origin.replace("Export", "Absent"), encoding="utf-8", newline="\n")
                os.utime(module, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
                self.assertEqual(stamp.st_size, module.stat().st_size)
                self.assertEqual(stamp.st_mtime_ns, module.stat().st_mtime_ns)
                component_resolution._reset_persisted_export_cache()
                component_resolution._cached_module_exports.cache_clear()
                with component_resolution._component_source_snapshot(capture_bytes=True):
                    self.assertFalse(component_resolution.implementation_component_resolves(component))

                # Restore valid module, then introduce a shadow module that overrides the package.
                module.write_text(origin, encoding="utf-8", newline="\n")
                component_resolution._reset_persisted_export_cache()
                component_resolution._cached_module_exports.cache_clear()
                with component_resolution._component_source_snapshot(capture_bytes=True):
                    self.assertTrue(component_resolution.implementation_component_resolves(component))
                shadow.write_text("class Absent: pass\n", encoding="utf-8", newline="\n")
                component_resolution._reset_persisted_export_cache()
                component_resolution._cached_module_exports.cache_clear()
                with component_resolution._component_source_snapshot(capture_bytes=True):
                    self.assertFalse(component_resolution.implementation_component_resolves(component))
                shadow.unlink()

                # Corrupt cache payloads fail closed and rebuild cleanly.
                valid_payload = json.loads(cache_file.read_text(encoding="utf-8"))
                bad_payloads = [
                    "{not json",
                    json.dumps({**valid_payload, "schema_version": True}),
                    json.dumps({**valid_payload, "python_version": [0, 0]}),
                    json.dumps({**valid_payload, "root": str(root / "moved")}),
                    json.dumps({**valid_payload, "entries": {"witness/__init__.py": [1, "badhex", ["Export"]]}}),
                    json.dumps({**valid_payload, "entries": {"witness/__init__.py": [1, "0" * 64, [123]]}}),
                    json.dumps({**valid_payload, "extra": 1}),
                ]
                for payload in bad_payloads:
                    cache_file.write_text(payload, encoding="utf-8")
                    self.assertEqual({}, component_resolution._load_persisted_exports(package))
                    component_resolution._reset_persisted_export_cache()
                    component_resolution._cached_module_exports.cache_clear()
                    with component_resolution._component_source_snapshot(capture_bytes=True):
                        self.assertTrue(component_resolution.implementation_component_resolves(component))

                # Missing cache file works and SyntaxError modules are never persisted.
                cache_file.unlink()
                syntax_mod = package / "broken.py"
                syntax_mod.write_text("def broken(:\n", encoding="utf-8", newline="\n")
                component_resolution._reset_persisted_export_cache()
                component_resolution._cached_module_exports.cache_clear()
                with component_resolution._component_source_snapshot(capture_bytes=True):
                    self.assertTrue(component_resolution.implementation_component_resolves(component))
                    self.assertFalse(component_resolution.implementation_component_resolves("quorune.broken.broken"))
                persisted = json.loads(cache_file.read_text(encoding="utf-8"))
                self.assertNotIn("broken.py", persisted["entries"])

                # Moved root cannot reuse a copied cache file.
                moved = root / "moved_copy"
                moved_pkg = moved / "quorune"
                (moved_pkg / "rules").mkdir(parents=True)
                (moved_pkg / "witness").mkdir()
                (moved_pkg / "witness" / "__init__.py").write_text(origin, encoding="utf-8", newline="\n")
                moved_cache = component_resolution._export_cache_path(moved_pkg)
                moved_cache.parent.mkdir(parents=True, exist_ok=True)
                moved_cache.write_bytes(cache_file.read_bytes())
                self.assertEqual({}, component_resolution._load_persisted_exports(moved_pkg))
                component_resolution._reset_persisted_export_cache()




class AssuranceSchemaVersionBoundaryTests(unittest.TestCase):
    def registry_value(self):
        # No capabilities or gameplay claims are needed to test a format marker.
        return {'schema_version':1,'registry_version':1,'effective_date':'2026-08-07',
            'source_sha256':'0'*64,'profiles':['commander_review'],'aggregates':[],'capabilities':[]}

    def index(self,version,registry):
        value={'schema_version':version,'registry_fingerprint':registry.fingerprint,
            'declaration_source_fingerprint':'0'*64,'declarations':[]}
        value['fingerprint']=evidence_owner.capability_evidence_fingerprint(value)
        return value

    def test_index_rejects_boolean_versions_and_retains_existing_numeric_v1(self):
        registry=CapabilityRegistry(self.registry_value())
        for version in (1,1.0):
            with self.subTest(valid_version=version):
                value=self.index(version,registry)
                self.assertEqual(value['fingerprint'],evidence_owner.validate_capability_evidence_index(value,registry=registry))
        for version in (True,False,2,'1'):
            with self.subTest(invalid_version=version):
                value=self.index(version,registry)
                with self.assertRaisesRegex(evidence_owner.CapabilityEvidenceError,'schema_version'):
                    evidence_owner.validate_capability_evidence_index(value,registry=registry)

    def test_generator_rejects_boolean_versions_and_retains_existing_numeric_v1(self):
        for version in (1,1.0):
            with self.subTest(valid_version=version):
                result=evidence_generator.build_index(registry_value=self.registry_value(),
                    declaration_source={'schema_version':version,'declarations':[]},discovered_test_ids=set())
                self.assertIs(type(result['schema_version']),int)
                self.assertEqual(1,result['schema_version'])
        for version in (True,False,2,'1'):
            with self.subTest(invalid_version=version):
                with self.assertRaisesRegex(evidence_generator.EvidenceGenerationError,'schema_version'):
                    evidence_generator.build_index(registry_value=self.registry_value(),
                        declaration_source={'schema_version':version,'declarations':[]},discovered_test_ids=set())


if __name__ == "__main__":
    unittest.main()
