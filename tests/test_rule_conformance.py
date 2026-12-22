from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import tempfile
import unittest
from pathlib import Path

from quorune.rule_conformance import (
    build_rule_conformance,
    discover_unittest_ids,
    inventory_case_errors,
    load_rule_conformance_reviews,
    rule_conformance_coverage,
    validate_rule_conformance,
)
from quorune.rules_corpus import parse_comprehensive_rules

from tests.test_rules_corpus import RULES_FIXTURE


class RuleConformanceTests(unittest.TestCase):
    def test_registered_capabilities_have_unique_resolvable_implementation_owners(self):
        from scripts.rule_owner_audit import OwnerIndex

        root = Path(__file__).resolve().parents[1]
        registry = read_capability_registry_document(root / "quorune/rules/capability-registry.json")
        capabilities = registry["capabilities"]
        self.assertTrue(capabilities)
        index = OwnerIndex(root)
        errors = []
        for row in capabilities:
            references = row["implementation_components"]
            if not references or len(references) != len(set(references)):
                errors.append((row["id"], "missing or duplicate implementation owner"))
            targets = set()
            for reference in references:
                location = index.resolve(reference)
                if not location:
                    errors.append((row["id"], reference))
                    continue
                # A facade may re-export an already cited definition. Different
                # bindings can share a source line, so also compare the symbol.
                target = (location, reference.rsplit(".", 1)[-1])
                if target in targets:
                    errors.append((row["id"], "redundant owner", reference, location))
                targets.add(target)
        self.assertEqual([], errors, "Trace moved bindings to their current owners. This check grants no behavioral credit.")

    def setUp(self) -> None:
        parsed = parse_comprehensive_rules(
            RULES_FIXTURE,
            source_sha256="a" * 64,
        )
        self.rule_index = {
            "effective_date": parsed["effective_date"],
            "source_sha256": "a" * 64,
            "rules": parsed["rules"],
        }

    def test_profile_audit_keeps_citations_separate_from_conformance(self):
        from scripts.audit_format_readiness import rule_rows

        corpus = build_rule_conformance(self.rule_index)
        key = corpus["cases"][0]["rule_id"]
        rows = rule_rows(self.rule_index, corpus, {key: {"example"}}, set())
        self.assertEqual(len(self.rule_index["rules"]), len(rows))
        self.assertEqual(["example"], rows[key]["capabilities"])
        self.assertEqual("unreviewed", rows[key]["status"])
        self.assertIn("review_semantics", rows[key]["tasks"])
        with self.assertRaisesRegex(ValueError, "unindexed"):
            rule_rows(self.rule_index, corpus, {"unknown": {"example"}}, set())
        corpus["source_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "source_sha256"):
            rule_rows(self.rule_index, corpus, {}, set())

    def test_profile_audit_does_not_count_stale_witnesses(self):
        from scripts.audit_format_readiness import evidence_gaps

        tests = {"positive": {"current", "old"}, "negative": {"deleted"}}
        self.assertEqual(
            (["negative", "replay"], ["deleted", "old"]),
            evidence_gaps(["positive", "negative", "replay"], tests, {"current"}),
        )

    def test_discovery_preserves_distinct_evidence_and_conformance_scopes(self):
        from scripts.update_capability_evidence import discover_tests, EvidenceGenerationError

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "tests").mkdir()
            path = root / "tests/test_scope.py"
            body = "class Case:\n    async def test_method(self): pass\n"
            path.write_text("def test_free(): pass\n" + body, encoding="utf-8")
            methods = {"tests.test_scope.Case.test_method"}
            self.assertEqual(methods, discover_unittest_ids(root))
            self.assertEqual(methods | {"tests.test_scope.test_free"}, set(discover_tests(root).values()))
            path.write_text("def test_method(): pass\n" + body, encoding="utf-8")
            with self.assertRaises(EvidenceGenerationError):
                discover_tests(root)

    def test_build_creates_one_honest_inventory_case_per_rule(self):
        corpus = build_rule_conformance(self.rule_index)
        self.assertEqual(11, corpus["case_count"])
        self.assertEqual(
            {rule["rule_id"] for rule in self.rule_index["rules"]},
            {case["rule_id"] for case in corpus["cases"]},
        )
        self.assertTrue(
            all(case["status"] == "unreviewed" for case in corpus["cases"])
        )
        self.assertTrue(
            all(
                case["assertion_kind"] == "inventory_only"
                for case in corpus["cases"]
            )
        )
        self.assertEqual(
            [],
            validate_rule_conformance(corpus, self.rule_index),
        )

    def test_same_rule_hash_preserves_review_but_changed_rule_invalidates_it(
        self,
    ) -> None:
        first = build_rule_conformance(self.rule_index)
        reviewed = first["cases"][1]
        reviewed.update(
            {
                "classification": "behavioral",
                "status": "passing",
                "assertion_kind": "executable_engine",
                "reviewed": True,
                "implementation_components": ["CommanderEngine"],
                "executable_test_ids": [
                    "tests.test_example.ExampleTests.test_rule"
                ],
                "required_scenarios": ["positive", "negative"],
                "covered_scenarios": ["positive", "negative"],
                "blockers": [],
            }
        )
        preserved = build_rule_conformance(
            self.rule_index,
            previous=first,
        )
        self.assertEqual("passing", preserved["cases"][1]["status"])

        changed_index = {
            **self.rule_index,
            "rules": [dict(rule) for rule in self.rule_index["rules"]],
        }
        changed_index["rules"][1]["text_sha256"] = "b" * 64
        invalidated = build_rule_conformance(
            changed_index,
            previous=first,
        )
        self.assertEqual("unreviewed", invalidated["cases"][1]["status"])
        self.assertEqual(
            ["semantic_review_not_completed"],
            invalidated["cases"][1]["blockers"],
        )

    def test_source_pinned_review_overlay_is_loaded_and_applied(self):
        rule = self.rule_index["rules"][1]
        review_case = {
            "rule_id": rule["rule_id"],
            "rule_text_sha256": rule["text_sha256"],
            "classification": "behavioral",
            "status": "blocked",
            "assertion_kind": "unsupported_fail_closed",
            "reviewed": True,
            "implementation_components": ["CommanderEngine"],
            "executable_test_ids": [],
            "required_scenarios": ["positive"],
            "covered_scenarios": [],
            "blockers": ["missing_generic_semantics"],
            "notes": ["Reviewed against the pinned fixture."],
        }
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / "rules" / "conformance-reviews"
            directory.mkdir(parents=True)
            path = directory / "fixture.json"
            path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "effective_date": self.rule_index[
                            "effective_date"
                        ],
                        "source_sha256": self.rule_index[
                            "source_sha256"
                        ],
                        "family": "fixture",
                        "cases": [review_case],
                    }
                ),
                encoding="utf-8",
            )
            reviews, errors = load_rule_conformance_reviews(
                root,
                self.rule_index,
            )
            self.assertEqual([], errors)
            corpus = build_rule_conformance(
                self.rule_index,
                reviews=reviews,
            )
            self.assertEqual(
                "blocked",
                corpus["cases"][1]["status"],
            )

            review_case["rule_text_sha256"] = "f" * 64
            path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "effective_date": self.rule_index[
                            "effective_date"
                        ],
                        "source_sha256": self.rule_index[
                            "source_sha256"
                        ],
                        "family": "fixture",
                        "cases": [review_case],
                    }
                ),
                encoding="utf-8",
            )
            stale_reviews, stale_errors = (
                load_rule_conformance_reviews(
                    root,
                    self.rule_index,
                )
            )
        self.assertEqual({}, stale_reviews)
        self.assertTrue(
            any(
                "points to changed rule text" in error
                for error in stale_errors
            ),
            stale_errors,
        )

    def test_passing_case_requires_real_evidence_and_scenario_coverage(self):
        corpus = build_rule_conformance(self.rule_index)
        case = corpus["cases"][1]
        case.update(
            {
                "classification": "behavioral",
                "status": "passing",
                "assertion_kind": "inventory_only",
                "reviewed": True,
                "blockers": [],
            }
        )
        errors = validate_rule_conformance(corpus, self.rule_index)
        self.assertTrue(
            any(
                "without executable semantics" in error
                for error in errors
            ),
            errors,
        )
        self.assertTrue(
            any("lacks implementation, tests, or scenarios" in error
                for error in errors),
            errors,
        )

    def test_passing_case_cannot_reference_an_unknown_test(self):
        corpus = build_rule_conformance(self.rule_index)
        case = corpus["cases"][1]
        case.update(
            {
                "classification": "behavioral",
                "status": "passing",
                "assertion_kind": "executable_engine",
                "reviewed": True,
                "implementation_components": ["CommanderEngine"],
                "executable_test_ids": ["tests.missing.Case.test_rule"],
                "required_scenarios": ["positive"],
                "covered_scenarios": ["positive"],
                "blockers": [],
            }
        )
        errors = validate_rule_conformance(
            corpus,
            self.rule_index,
            known_test_ids=set(),
        )
        self.assertTrue(
            any("unknown executable tests" in error for error in errors),
            errors,
        )

    def test_blocked_case_requires_review_and_real_test_evidence(self):
        corpus = build_rule_conformance(self.rule_index)
        case = corpus["cases"][1]
        case.update(
            {
                "classification": "behavioral",
                "status": "blocked",
                "assertion_kind": "unsupported_fail_closed",
                "reviewed": False,
                "executable_test_ids": [
                    "tests.missing.Case.test_rule"
                ],
                "blockers": ["missing_generic_semantics"],
            }
        )
        errors = validate_rule_conformance(
            corpus,
            self.rule_index,
            known_test_ids=set(),
        )
        self.assertTrue(
            any("without completed review" in error for error in errors),
            errors,
        )
        self.assertTrue(
            any("unknown reviewed tests" in error for error in errors),
            errors,
        )

    def test_test_id_discovery_uses_fully_qualified_static_methods(self):
        discovered = discover_unittest_ids(
            Path(__file__).resolve().parents[1]
        )
        self.assertIn(
            (
                "tests.test_rule_conformance.RuleConformanceTests."
                "test_build_creates_one_honest_inventory_case_per_rule"
            ),
            discovered,
        )

    def test_coverage_never_counts_inventory_as_semantic_pass(self):
        corpus = build_rule_conformance(self.rule_index)
        coverage = rule_conformance_coverage(corpus)
        self.assertEqual(11, coverage["total_cases"])
        self.assertEqual(11, coverage["inventory_only_cases"])
        self.assertEqual(0, coverage["semantic_passing_cases"])
        self.assertEqual(11, coverage["unreviewed_cases"])
        self.assertFalse(coverage["current_snapshot_complete"])

    def test_inventory_assertion_is_scoped_to_one_pinned_rule(self):
        corpus = build_rule_conformance(self.rule_index)
        rule = self.rule_index["rules"][2]
        case = corpus["cases"][2]
        self.assertEqual(
            [],
            inventory_case_errors(
                case,
                rule,
                effective_date=self.rule_index["effective_date"],
                source_sha256=self.rule_index["source_sha256"],
            ),
        )
        stale = dict(case)
        stale["rule_text_sha256"] = "f" * 64
        self.assertEqual(
            ["rule_text_sha256 does not match the pinned rule"],
            list(
                inventory_case_errors(
                    stale,
                    rule,
                    effective_date=self.rule_index["effective_date"],
                    source_sha256=self.rule_index["source_sha256"],
                )
            ),
        )


class NightlyRuleGateTests(unittest.TestCase):
    def test_raw_creature_types_require_exact_normalized_membership(self):
        line = "205.3m Compound: Time Lord. Singles: Aenar, Jem’Hadar, and Q."
        catalog = frozenset({"time lord", "aenar", "jem'hadar", "q"})
        self.assertEqual(4, self.gate.verify_creature_vocabulary(line, catalog))
        for text, values in (
            ("", catalog), (line + "\n" + line, catalog),
            (line.replace("Aenar", "Jem'Hadar"), catalog - {"aenar"}),
            (line.replace("Time Lord", "Time, Lord"), catalog),
            (line.replace("Aenar", "Two words"), catalog),
            (line, catalog - {"q"}), (line, catalog | {"unknown"}),
        ):
            with self.subTest(text=text, values=values), self.assertRaises(ValueError):
                self.gate.verify_creature_vocabulary(text, values)

    def setUp(self):
        from scripts import nightly_rules as gate
        self.gate = gate
        self.rules = [
            dict(rule_id=k, text_sha256=k, source_sha256="source", dependency_ids=[])
            for k in ("one", "two")
        ]
        self.cases = [
            dict(rule_id="one", case_id="def", rule_text_sha256="one", source_sha256="source",
                 classification="definition_only", status="definition_only", reviewed=True,
                 assertion_kind="static_traceability", blockers=[], executable_test_ids=["trace"],
                 implementation_components=["contract"], dependency_rule_ids=[]),
            dict(rule_id="two", case_id="act", rule_text_sha256="two", source_sha256="source",
                 classification="behavioral", status="passing", reviewed=True,
                 assertion_kind="executable_engine", blockers=[], executable_test_ids=["action"],
                 implementation_components=["engine"], dependency_rule_ids=["one"],
                 required_scenarios=["positive", "negative"], covered_scenarios=["positive", "negative"]),
        ]

    def report(self, tests=("action", "trace")):
        result = self.gate.evaluate(self.rules, self.cases, set(tests), locations={"contract": "c", "engine": "e"})
        result.update(errors=[], raw_verified=True, profile={"reviewed": 2, "gaps": {}}, capability_gaps={})
        return result

    def test_complete_rule_fixture_and_exact_single_omission(self):
        report = self.report()
        self.assertTrue(self.gate.complete(report))
        self.assertEqual({"behavioral": 1, "definition_only": 1}, report["verified_by_type"])
        self.cases.pop()
        result = self.report()
        self.assertFalse(self.gate.complete(result))
        self.assertEqual((1, 2), (result["accounted"], result["inventory"]))
        self.assertEqual(["missing_case"], result["gaps"]["two"])

    def test_rule_gate_rejects_stale_weak_or_missing_evidence(self):
        original = self.cases[1]
        for changes in (
            {"reviewed": False}, {"status": "blocked"}, {"classification": "unclassified"},
            {"assertion_kind": "static_traceability"}, {"covered_scenarios": ["positive"]},
            {"executable_test_ids": ["missing"]}, {"executable_test_ids": ["action", "action"]},
            {"rule_text_sha256": "other"}, {"source_sha256": "other"},
            {"dependency_rule_ids": ["missing"]}, {"dependency_rule_ids": ["two"]},
            {"blockers": ["unsupported"]},
        ):
            with self.subTest(changes=changes):
                self.cases[1] = {**original, **changes}
                self.assertFalse(self.gate.complete(self.report()))
        self.cases[1] = original
        self.assertEqual(0, self.report(["action"])["verified"])
        self.assertEqual(1, self.report(["trace"])["verified"])
        self.cases[0]["reviewed"] = False
        self.assertIn("dependency:one", self.report()["gaps"]["two"])

    def test_rule_gate_rejects_empty_duplicate_or_foreign_rows(self):
        for rules, cases in (([], []), (self.rules * 2, self.cases),
                             (self.rules, self.cases * 2), (self.rules[:1], self.cases)):
            with self.assertRaises(ValueError):
                self.gate.evaluate(rules, cases, set(), locations={})
        with self.assertRaisesRegex(ValueError, "duplicate"):
            json.loads('{"x":1,"x":2}', object_pairs_hook=self.gate.unique)

    def test_rule_gate_profile_unknowns_errors_and_omissions_are_fatal(self):
        for field, value in (("errors", ["failed"]), ("capability_gaps", {"id": {}}),
                             ("profile", {"reviewed": 1, "gaps": {"two": ["unknown"]}})):
            self.assertFalse(self.gate.complete({**self.report(), field: value}))
        doc = dict(source_sha256="source", profile=self.gate.PROFILE, entries=[])
        scope = self.gate.applicability(self.gate.indexed(self.rules, "rule_id"), doc, {}, "source")
        self.assertEqual(0, scope["reviewed"])
        self.assertEqual({"one", "two"}, set(scope["gaps"]))

    def test_contextual_review_is_bound_to_predicate_dependencies_and_pin(self):
        row = dict(rule_id="one", scope="contextual", predicate="reachable_capability",
                   rationale="requires a registered provider", capabilities=["x"],
                   dependencies=[], text_sha256="one", review="approved")
        doc = dict(profile=self.gate.PROFILE, source_sha256="source", entries=[row])
        caps = {"x": {"rules": ["one"], "closure_blockers": []}}

        def evaluate():
            return self.gate.applicability({"one": self.rules[0]}, doc, caps, "source")

        self.assertFalse(self.gate.active(row, {"other"}))
        self.assertTrue(self.gate.active(row, {"x"}))
        self.assertEqual(0, evaluate()["reviewed"])
        row["review"] = self.gate.scope_digest(row, "source")
        self.assertEqual(1, evaluate()["reviewed"])
        self.assertEqual([], evaluate()["roots"])
        row["rationale"] = "changed"
        self.assertEqual(0, evaluate()["reviewed"])
        row["dependencies"] = ["missing"]
        row["review"] = self.gate.scope_digest(row, "source")
        self.assertIn("dependency:missing", evaluate()["gaps"]["one"])

    def test_commander_options_stay_global_without_excluding_shared_rules(self):
        from scripts.nightly_rules import applicability, read, scope_digest

        root = Path(__file__).resolve().parents[1]
        index = read(root / "rules/rule-index.json")
        rules = {row["rule_id"]: row for row in index["rules"]}
        document = read(root / "rules/profile-applicability.json")
        proposals = {row["rule_id"]: row for row in document["entries"]}
        cases = read(root / "rules/conformance-cases.json")["cases"]
        self.assertEqual(set(rules), {case["rule_id"] for case in cases})
        options = {"903.12": "Brawl", "903.13": "Commander Draft"}
        expected = set(options)
        for key, variant in options.items():
            self.assertEqual(["903"], rules[key]["dependency_ids"])
            children = {k for k, r in rules.items() if key in r["dependency_ids"]}
            self.assertTrue(children)
            expected.update(children)
            for child in children | {key}:
                row = proposals[child]
                self.assertEqual(("outside", "never", [], []), (
                    row["scope"], row["predicate"], row["dependencies"], row["capabilities"]))
                self.assertIn(variant, row["rationale"])
        self.assertEqual(expected, {k for k, row in proposals.items()
                                    if rules[k]["section"]["id"] == "903" and row["scope"] == "outside"})
        selection = {**document, "entries": [proposals[k] for k in sorted(expected)]}
        audit = applicability(rules, selection, {}, index["source_sha256"])
        self.assertEqual(expected, set(rules) - set(audit["gaps"]))
        for key in ("103.5c", "704.6c", "903", "903.3", "903.4", "903.5", "903.10a"):
            self.assertIn(key, rules)
            self.assertNotEqual("outside", proposals.get(key, {}).get("scope"))
        # Even a digest over an invalid exclusion must not turn it into an approval.
        for field, value in (("predicate", "always"), ("dependencies", ["903"]),
                             ("capabilities", ["format.commander.damage.physical_identity"])):
            altered = {**proposals["903.12h"], field: value}
            altered["review"] = scope_digest(altered, index["source_sha256"])
            check = applicability(rules, {**document, "entries": [altered]}, {}, index["source_sha256"])
            self.assertIn("invalid_exclusion", check["gaps"]["903.12h"])

    def test_profile_cannot_omit_a_pinned_parent_from_active_scope(self):
        rules = self.gate.indexed(self.rules, "rule_id")
        rules["two"]["dependency_ids"] = ["one"]
        caps = {"root": {"rules": ["one", "two"], "closure_blockers": []}}

        def entry(key, dependencies, scope="universal"):
            row = dict(rule_id=key, text_sha256=key, scope=scope, rationale="fixture",
                       predicate="always", capabilities=["root"], dependencies=dependencies)
            if scope == "contextual":
                row["predicate"] = "reachable_capability"
            row["review"] = self.gate.scope_digest(row, "source")
            return row

        def evaluate(*entries):
            doc = dict(profile=self.gate.PROFILE, source_sha256="source", entries=list(entries))
            return self.gate.applicability(rules, doc, caps, "source")

        parent = entry("one", [])
        for scope in ("universal", "inherited", "contextual"):
            with self.subTest(scope=scope):
                omitted = evaluate(parent, entry("two", [], scope))
                self.assertIn("missing_scope_dependency:one", omitted["gaps"]["two"])
                child = entry("two", ["one"], scope)
                self.assertIn("dependency:one", evaluate(child)["gaps"]["two"])
                self.assertEqual(2, evaluate(parent, child)["reviewed"])

    def test_invalid_implementation_citation_cannot_receive_test_credit(self):
        result = self.gate.evaluate(
            self.rules, self.cases, {"action", "trace"}, locations={"engine": "engine.py:1"}
        )
        self.assertIn("unresolved_owner:contract", result["gaps"]["one"])
        self.assertIn("dependency:one", result["gaps"]["two"])
        self.assertEqual(0, result["verified"])
        self.assertEqual(1, result["direct_behavioral"])

    def test_blocked_owner_links_are_audited_without_granting_credit(self):
        from scripts.audit_format_readiness import audit_owner_references

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "quorune").mkdir()
            (root / "quorune/owner.py").write_text("def existing(): pass\n", encoding="utf8")
            rules = {
                "a": dict(status="blocked", tasks=["resolve_conformance_blockers"],
                          owners=["quorune.owner.existing", "quorune.owner.removed"]),
                "b": dict(status="blocked", tasks=[], owners=[]),
                "c": dict(status="passing", tasks=[], owners=["quorune.owner.existing"]),
            }
            capabilities = {"shared": dict(owners=["quorune.owner.unknown"])}
            locations = audit_owner_references(root, rules, capabilities)
            self.assertEqual("quorune/owner.py:1", locations["quorune.owner.existing"])
            self.assertIsNone(locations["quorune.owner.removed"])
            self.assertEqual(["quorune.owner.removed"], rules["a"]["unresolved_owners"])
            self.assertEqual(["quorune.owner.unknown"], capabilities["shared"]["unresolved_owners"])
            self.assertEqual(["resolve_conformance_blockers", "verify_owner_reference"], rules["a"]["tasks"])
            self.assertEqual(["locate_owner"], rules["b"]["tasks"])
            self.assertEqual([], rules["c"]["tasks"])
            self.assertEqual("blocked", rules["a"]["status"])

    def test_static_owner_lookup_follows_inheritance_and_rejects_ambiguous_names(self):
        from scripts.rule_owner_audit import OwnerIndex

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            package = root / "quorune"
            package.mkdir()
            (package / "base.py").write_text(
                "class Parent:\n    value: int\n    def apply(self): pass\n"
                "def duplicate(): pass\nraise RuntimeError('must not import')\n", encoding="utf-8"
            )
            (package / "facade.py").write_text(
                "from .base import Parent as Base\nclass Child(Base): pass\n"
                "def duplicate(): pass\n", encoding="utf-8"
            )
            owners = OwnerIndex(root)
            self.assertEqual("quorune/base.py:2", owners.resolve("Child.value"))
            self.assertEqual("quorune/base.py:3", owners.resolve("facade.Base.apply"))
            self.assertEqual("quorune/base.py:3", owners.resolve("quorune.facade.Child.apply"))
            for bad in ("duplicate", "Child.deleted", "other.Child.apply", "arbitrary prose"):
                self.assertIsNone(owners.resolve(bad))

    def test_server_boundary_requires_a_unique_explicit_definition(self):
        from scripts.rule_owner_audit import OwnerIndex

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for package in ("quorune", "server"):
                (root / package).mkdir()
            (root / "quorune/core.py").write_text("def gate(): pass\n", encoding="utf8")
            (root / "server/routes.py").write_text(
                "def gate(): pass\nclass Runtime:\n    async def start(self): pass\n"
                "def ambiguous(): pass\ndef ambiguous(): pass\n"
                "from quorune.core import gate as indirect\nraise RuntimeError('no import')\n",
                encoding="utf8",
            )
            owners = OwnerIndex(root)
            self.assertEqual("quorune/core.py:1", owners.resolve("gate"))
            self.assertEqual("server/routes.py:3", owners.resolve("server.routes.Runtime.start"))
            for bad in ("Runtime.start", "server.routes", "server.routes.ambiguous",
                        "server.routes.indirect", "server.routes.Runtime.other"):
                self.assertIsNone(owners.resolve(bad))

    def test_declarative_compiler_owner_requires_an_exact_spec(self):
        from scripts.rule_owner_audit import OwnerIndex

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            spec = root / "quorune/compiler/p2_wire_specs/sa_01_14.json"
            spec.parent.mkdir(parents=True)
            spec.write_text("{}", encoding="utf-8")
            owners = OwnerIndex(root)
            prefix = "quorune.compiler.p2_wire_specs."
            self.assertEqual(spec.relative_to(root).as_posix(), owners.resolve(prefix + "sa_01_14"))
            for bad in ("sa_01", "../sa_01_14", "sa_01_14.json", "sa_01_14.compile"):
                self.assertIsNone(owners.resolve(prefix + bad))

    def test_rust_owner_lookup_is_confined_and_rejects_ambiguous_module_paths(self):
        from scripts.rule_owner_audit import OwnerIndex

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            src = root / "rust/rules-runtime/src"
            src.mkdir(parents=True)
            (src / "counts.rs").write_text("pub struct Count;", encoding="utf-8")
            owners = OwnerIndex(root)
            direct = "rust/rules-runtime/src/counts.rs"
            self.assertEqual(direct, owners.resolve(direct))
            self.assertEqual(direct, owners.resolve("rust.rules-runtime.counts"))
            for bad in ("rust.rules-runtime.unknown", "rust/rules-runtime/src/../counts.rs",
                        "rust/rules-runtime/src/counts.rs:1", "rust.rules-runtime.counts.extra"):
                self.assertIsNone(owners.resolve(bad))
            (src / "counts").mkdir()
            (src / "counts/mod.rs").write_text("pub struct Other;", encoding="utf-8")
            self.assertIsNone(owners.resolve("rust.rules-runtime.counts"))

    def test_capability_owners_are_independent_from_test_and_dependency_credit(self):
        good = dict(owners=["owner"], unresolved_owners=[], closure_blockers=[],
                    missing_static_witness=[], unresolved_test_ids=[])
        self.assertEqual({}, self.gate.capability_gaps({"good": good}))
        for change in ({"owners": []}, {"unresolved_owners": ["owner"]},
                       {"closure_blockers": ["parent"]}, {"missing_static_witness": ["replay"]},
                       {"unresolved_test_ids": ["missing"]}):
            with self.subTest(change=change):
                bad = {**good, **change}
                self.assertEqual({"bad": bad}, self.gate.capability_gaps({"good": good, "bad": bad}))
        with self.assertRaisesRegex(ValueError, "empty capability"):
            self.gate.capability_gaps({})

    def test_witness_teardown_error_invalidates_successful_methods(self):
        from unittest.mock import patch

        class BrokenFixture(unittest.TestCase):
            def runTest(self):
                pass

            @classmethod
            def tearDownClass(cls):
                raise RuntimeError("broken fixture")

        case = BrokenFixture()
        with patch.object(unittest.TestLoader, "loadTestsFromNames", return_value=unittest.TestSuite([case])):
            passed, errors = self.gate.execute_module({case.id()})
        self.assertEqual(set(), passed)
        self.assertTrue(any("broken fixture" in error for error in errors))

    def test_witness_outcomes_exclude_skips_failures_and_unexpected_success(self):
        from unittest.mock import patch

        class Sample(unittest.TestCase):
            def control(self):
                with self.subTest(value=1):
                    self.assertTrue(True)

            def skipped(self):
                self.skipTest("skip")

            def partial(self):
                with self.subTest(value=2):
                    self.skipTest("skip a subtest")

            def broken(self):
                with self.subTest(value=3):
                    self.fail("failure")

            @unittest.expectedFailure
            def expected(self):
                self.fail("expected")

            @unittest.expectedFailure
            def unexpected(self):
                pass

        for name in ("skipped", "partial", "broken", "expected", "unexpected"):
            control, bad = Sample("control"), Sample(name)
            suite = unittest.TestSuite([control, bad])
            with self.subTest(name=name), patch.object(unittest.TestLoader, "loadTestsFromNames", return_value=suite):
                passed, errors = self.gate.execute_module({control.id(), bad.id()})
                self.assertEqual({control.id()}, passed)
                self.assertTrue(errors)

    def test_context_activation_requires_every_alternative_to_cover_prerequisites(self):
        def entry(key, roots, dependencies):
            row = dict(rule_id=key, text_sha256=key, scope="contextual", rationale="fixture",
                       predicate="reachable_capability", capabilities=roots, dependencies=dependencies)
            row["review"] = self.gate.scope_digest(row, "source")
            return row

        doc = dict(profile=self.gate.PROFILE, source_sha256="source", entries=[
            entry("one", ["x"], []), entry("two", ["x", "y"], ["one"]),
        ])
        caps = {k: {"rules": ["one", "two"], "closure_blockers": []} for k in ("x", "y")}
        rules = self.gate.indexed(self.rules, "rule_id")
        rejected = self.gate.applicability(rules, doc, caps, "source")
        self.assertIn("inactive_dependency:one:y", rejected["gaps"]["two"])
        caps["y"]["reachable"] = ["x", "y"]
        self.assertEqual(2, self.gate.applicability(rules, doc, caps, "source")["reviewed"])

    def test_archival_restore_requires_retired_release_and_original_digest(self):
        import hashlib
        from unittest.mock import patch
        from urllib.error import HTTPError
        from quorune.rules_corpus import RulesCorpusError

        payload = b"one\r\ntwo\r\n"
        digest = hashlib.sha256(payload).hexdigest()
        manifest = dict(source_sha256=digest, source_size_bytes=len(payload),
                        source_url="https://media.wizards.com/retired.txt", cached_filename="rules.txt")
        error = RulesCorpusError("source unavailable")
        error.__cause__ = HTTPError(manifest["source_url"], 404, "gone", {}, None)
        with (tempfile.TemporaryDirectory() as folder,
              patch.object(self.gate, "_ARCHIVED_PIN", digest),
              patch("quorune.rules_corpus._download", side_effect=error),
              patch("urllib.request.urlopen") as fetch):
            cache = Path(folder)
            response = fetch.return_value.__enter__.return_value
            response.geturl.return_value = self.gate._ARCHIVE
            response.read.return_value = b"one\ntwo\n"
            self.assertEqual((payload, self.gate._ARCHIVE), self.gate.pinned_source(manifest, cache))
            response.read.return_value = b"one\nbad\n"
            with self.assertRaisesRegex(ValueError, "digest"):
                self.gate.pinned_source(manifest, cache)
            with self.assertRaises(RulesCorpusError):
                self.gate.pinned_source({**manifest, "source_sha256": "a" * 64}, cache)
            (cache / "rules.txt").write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError, "digest"):
                self.gate.pinned_source(manifest, cache)
            self.assertEqual(2, fetch.call_count)

    def test_rule_analysis_error_still_publishes_failure(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as folder, patch.object(self.gate, "OUTPUT", Path(folder)):
            with patch.object(self.gate, "analyze", side_effect=ValueError("broken input")):
                self.assertEqual(1, self.gate.main())
            report = self.gate.read(Path(folder) / "gaps.json")
            self.assertFalse(report["ok"])
            self.assertIn("broken input", report["errors"][0])
            self.assertIn("FAIL", (Path(folder) / "summary.md").read_text(encoding="utf8"))


if __name__ == "__main__":
    unittest.main()
