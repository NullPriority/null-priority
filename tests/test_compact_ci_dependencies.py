from __future__ import annotations

from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from common import ROOT
from quorune.util import stable_json
from scripts import build_test_database as database_builder
from scripts.compact_ci_report import (
    COMPACT_CI_REPORT_MARKDOWN_PATH,
    COMPACT_CI_REPORT_PATH,
    build_dependency_report,
    dependency_report_bytes,
    dependency_report_json,
    load_dependency_report,
    report_markdown,
    store_dependency_artifact,
)
from scripts import update_compact_ci_dependencies as compact_writer
from scripts.finalize_generated import check_all, write_until_stable
from scripts.generated_artifacts import load_manifest
from scripts.generated_owner_cache import GeneratedOwnerCacheError, repository_owner_cache_root


def card(name: str, oracle_id: str, *, text: str = "") -> dict[str, object]:
    return {
        "oracle_id": oracle_id,
        "name": name,
        "mana_cost": "{1}",
        "cmc": 1.0,
        "type_line": "Creature — Test",
        "oracle_text": text,
        "power": "1",
        "toughness": "1",
        "loyalty": None,
        "defense": None,
        "colors": [],
        "color_identity": [],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    }


class TemporaryDependencyRepository:
    def __init__(
        self,
        root: Path,
        *,
        cards: list[dict[str, object]],
        source: str,
        declarations: list[dict[str, object]] | None = None,
        exclusions: list[dict[str, str]] | None = None,
        extra_fixtures: dict[str, list[dict[str, object]]] | None = None,
    ):
        self.root = root
        (root / "tests/fixtures").mkdir(parents=True)
        (root / "platform").mkdir()
        (root / "examples").mkdir()
        (root / "tests/test_fixture.py").write_text(source, encoding="utf-8")
        fixtures = {"tests/fixtures/cards.json": cards}
        fixtures.update(extra_fixtures or {})
        for relative, fixture_cards in fixtures.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "fixture_kind": "public_test_card_data",
                        "cards": fixture_cards,
                        "rulings": [],
                    }
                )
                + "\n",
                encoding="utf-8",
            )
        (root / "tests/fixtures/compact-ci-fixtures.json").write_text(
            json.dumps(
                {
                    "schema_version": 2,
                    "fixture_kind": "compact_ci_card_database_inputs",
                    "fixtures": ["tests/fixtures/cards.json"],
                    "dynamic_requirements": declarations or [],
                    "full_database_only": exclusions or [],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        (root / "platform/test-shards.json").write_text(
            json.dumps(
                {
                    "schema_version": 2,
                    "execution_order": ["generated-validation"],
                    "primary_shards": {"generated-validation": ["test_fixture"]},
                    "overlay_suites": {"windows-compat": ["test_fixture"]},
                }
            )
            + "\n",
            encoding="utf-8",
        )

    def report(self) -> dict[str, object]:
        return build_dependency_report(
            root=self.root,
            source_fingerprint="0" * 64,
        )


class CompactDiscoveryReuseTests(unittest.TestCase):
    """A local producer can reuse discovery. Fixture resolution is always current."""

    def setUp(self):
        from scripts.compact_discovery import DiscoveryIndex

        self.index_type = DiscoveryIndex
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.tests = self.root / "tests"
        self.output = self.root / "verified-report.json.gz"
        self.cache = self.root / "host-cache"
        self.primary = self.tests / "test_fixture.py"
        self.manifest = self.tests / "fixtures/compact-ci-fixtures.json"
        self.repo = TemporaryDependencyRepository(
            self.root, cards=[card("Forest", "00000000-0000-4000-8000-000000000001")],
            source="class Checks:\n    def test_f(self):\n        self.db.lookup('Forest')\n",
        )

    def scan(self, *, publish=True):
        index = self.index_type(self.cache, self.output, self.root)
        report = build_dependency_report(root=self.root, source_fingerprint="0" * 64, discovery=index)
        index.validate()
        expected = self.repo.report()
        self.assertEqual(expected, report)
        self.assertEqual(dependency_report_bytes(expected), dependency_report_bytes(report))
        self.assertEqual(report_markdown(expected), report_markdown(report))
        if publish and report["closed"]:
            compressed = dependency_report_bytes(report)
            self.output.write_bytes(compressed)
            self.assertTrue(index.publish(compressed))
        return index, report

    def second_module(self):
        other = self.tests / "test_second.py"
        other.write_bytes(self.primary.read_bytes())
        path = self.root / "platform/test-shards.json"
        shards = json.loads(path.read_bytes())
        shards["primary_shards"]["generated-validation"].append("test_second")
        path.write_text(json.dumps(shards), encoding="utf-8")
        return other

    def test_unchanged_and_narrow_edits_reuse_only_unchanged_modules(self):
        other = self.second_module()
        cold, _ = self.scan()
        self.assertEqual((0, 2), (cold.hits, cold.misses))
        warm, _ = self.scan()
        self.assertEqual((2, 0), (warm.hits, warm.misses))
        before = other.stat()
        other.write_bytes(other.read_bytes().replace(b"Forest", b"Absent"))
        os.utime(other, ns=(before.st_atime_ns, before.st_mtime_ns))
        narrow, report = self.scan()
        self.assertEqual((1, 1), (narrow.hits, narrow.misses))
        self.assertFalse(report["closed"])
        self.assertEqual(["Absent"], [row["value"] for row in report["missing_cards"]])

    def test_shared_helpers_and_new_import_candidates_invalidate_all_readers(self):
        self.primary.write_text("import shared\n", encoding="utf-8")
        self.second_module()
        helper = self.tests / "shared.py"
        helper.write_text("import optional_support\n", encoding="utf-8")
        self.scan()
        index, _ = self.scan()
        self.assertEqual(2, index.hits)
        added = self.tests / "optional_support.py"
        added.write_text("class Helper:\n    def call(self):\n        self.db.lookup('Forest')\n", encoding="utf-8")
        index, _ = self.scan()
        self.assertEqual(2, index.misses)
        added.write_text("class Helper:\n    def call(self):\n        self.db.lookup('Absent')\n", encoding="utf-8")
        index, report = self.scan()
        self.assertEqual(2, index.misses)
        self.assertFalse(report["closed"])
        helper.unlink()
        index, _ = self.scan()
        self.assertEqual(2, index.misses)

    def test_imported_data_and_policy_changes_require_discovery(self):
        data = self.root / "quorune" / "names.py"
        data.parent.mkdir()
        data.write_text("NAME = 'Forest'\n", encoding="utf-8")
        self.primary.write_text("from quorune.names import NAME\nclass Example:\n"
                                "    def method(self):\n        self.db.lookup(NAME)\n", encoding="utf-8")
        self.scan()
        self.assertEqual(1, self.scan()[0].hits)
        with mock.patch("scripts.compact_discovery._implementation", return_value="a" * 64):
            self.assertEqual(1, self.scan(publish=False)[0].misses)
        data.write_text("NAME = 'Absent'\n", encoding="utf-8")
        updated, report = self.scan()
        self.assertEqual(1, updated.misses)
        self.assertFalse(report["closed"])

    def test_fixture_edits_are_resolved_again_without_reusing_a_verdict(self):
        self.scan()
        fixture = self.tests / "fixtures/cards.json"
        fixture.write_bytes(fixture.read_bytes().replace(b"Forest", b"Island"))
        warm, report = self.scan()
        self.assertEqual(1, warm.hits)
        self.assertFalse(report["closed"])
        self.assertEqual("Forest", report["missing_cards"][0]["value"])

    def test_only_verified_matching_bytes_can_supply_prior_rows(self):
        index, _ = self.scan()
        prior = self.output.read_bytes()
        for changed in (prior + b"!", b"invalid"):
            self.output.write_bytes(changed)
            self.assertEqual(1, self.scan(publish=False)[0].misses)
        self.output.write_bytes(prior)
        broken = json.loads(index.path.read_bytes())
        broken["data"]["modules"].clear()
        index.path.write_text(json.dumps(broken), encoding="utf-8")
        self.assertEqual(1, self.scan()[0].misses)
        index.path.write_bytes(b"{")
        self.assertEqual(1, self.scan()[0].misses)

    def test_input_change_during_generation_and_hosted_reuse_are_rejected(self):
        from scripts.compact_discovery import local_discovery

        index, _ = self.scan()
        self.primary.write_bytes(self.primary.read_bytes().replace(b"Forest", b"Island"))
        with self.assertRaisesRegex(ValueError, "inputs changed"):
            index.validate()
        for key in ("GITHUB_ACTIONS", "CI", "QUORUNE_COLD_DISCOVERY"):
            with mock.patch.dict(os.environ, {key: "1"}, clear=True):
                self.assertIsNone(local_discovery(self.root, self.output))

    def test_cached_dynamic_site_uses_current_declaration_contents(self):
        self.primary.write_text("import os\nclass Example:\n    def method(self):\n"
                                "        self.db.lookup(os.environ['FAKE'])\n", encoding="utf-8")
        document = json.loads(self.manifest.read_bytes())
        declaration = {
            "source": "tests/test_fixture.py", "symbol": "Example.method", "card_names": ["Forest"],
            "oracle_ids": [], "deck_files": [], "fixture_files": [], "rationale": "Fixture input.",
        }
        document["dynamic_requirements"] = [declaration]
        self.manifest.write_text(json.dumps(document), encoding="utf-8")
        self.assertTrue(self.scan()[1]["closed"])
        index, report = self.scan()
        self.assertEqual(1, index.hits)
        self.assertTrue(report["closed"])
        declaration["card_names"] = ["Absent"]
        self.manifest.write_text(json.dumps(document), encoding="utf-8")
        index, report = self.scan()
        self.assertEqual(1, index.hits)
        self.assertFalse(report["closed"])
        self.assertEqual("Absent", report["missing_cards"][0]["value"])
        document["dynamic_requirements"] = []
        self.manifest.write_text(json.dumps(document), encoding="utf-8")
        index, report = self.scan()
        self.assertEqual(1, index.misses)
        self.assertEqual(1, len(report["dynamic_unresolved_requirements"]))

    def test_discovery_misses_new_dynamic_calls_and_check_stays_independent(self):
        self.scan()
        self.primary.write_text("import os\nclass Example:\n    def method(self):\n"
                                "        self.db.lookup(os.environ['FAKE'])\n", encoding="utf-8")
        index, report = self.scan()
        self.assertFalse(report["closed"])
        self.assertEqual(1, index.misses)
        self.assertEqual(1, len(report["dynamic_unresolved_requirements"]))
        with mock.patch("scripts.compact_discovery.DiscoveryIndex.discover", side_effect=AssertionError):
            self.assertEqual(report, self.repo.report())


class ChangedModuleLookupTests(unittest.TestCase):
    def scan(self, expression, *, declared=False):
        from scripts.quick_gate import changed_compact_lookups

        declaration = {
            "source": "tests/test_fixture.py", "symbol": "FixtureTests.test_card",
            "card_names": ["Absent Card"], "oracle_ids": [], "deck_files": [],
            "fixture_files": [], "rationale": "Exercise the exact dynamic site.",
        }
        with tempfile.TemporaryDirectory() as folder:
            repo = TemporaryDependencyRepository(
                Path(folder), cards=[card("Forest", "00000000-0000-4000-8000-000000000001")],
                source="import os\nclass FixtureTests:\n    def test_card(self):\n        " + expression + "\n",
                declarations=[declaration] if declared else [],
            )
            result = changed_compact_lookups(
                ["tests/test_fixture.py", "tests\\test_fixture.py", "tests/not_a_shard.py"], root=repo.root,
            )
            self.assertEqual(1, result["modules_checked"])
            self.assertFalse(result["closure_checked"])
            return result

    def test_unknown_lookup_is_reported_by_site_without_values(self):
        result = self.scan("self.db.lookup(os.environ['PRIVATE_NAME'])")
        self.assertFalse(result["ok"])
        self.assertEqual([{"source": "tests/test_fixture.py", "symbol": "FixtureTests.test_card", "line": 4}],
                         result["unresolved"])
        self.assertNotIn("PRIVATE_NAME", json.dumps(result))

    def test_declared_and_literal_lookups_do_not_claim_inventory_closure(self):
        for code, declared in (("self.db.lookup('Forest')", False),
                               ("self.db.lookup(os.environ['PRIVATE_NAME'])", True)):
            with self.subTest(declared=declared):
                result = self.scan(code, declared=declared)
                self.assertTrue(result["ok"])
                self.assertEqual([], result["unresolved"])

    def test_discovery_error_blocks_the_preflight(self):
        result = self.scan("broken(")
        self.assertFalse(result["ok"])
        self.assertGreater(result["discovery_errors"], 0)


class StaticBuilderDependencyTests(unittest.TestCase):
    def test_source_constants_and_scoped_lookup_comprehensions(self):
        from scripts.compact_ci_dependencies import discover_module_requirements

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tests").mkdir()
            (root / "quorune").mkdir()
            (root / "quorune/cards.py").write_text(
                'CARD_ID = "a"\nraise AssertionError("must not import")\n', encoding="utf-8")
            (root / "tests/test_constants.py").write_text("""
from quorune.cards import CARD_ID as FIRST
IDS = (FIRST, "b")
def records(db):
    return [db.by_oracle_id(oid) for oid in IDS]
def unresolved(db, FIRST):
    return [db.by_oracle_id(oid) for oid in FIRST]
""", encoding="utf-8")
            static, dynamic, errors = discover_module_requirements("test_constants", root=root)
        self.assertFalse(errors)
        self.assertEqual({"a", "b"}, {row.value for row in static})
        self.assertEqual({"unresolved"}, {row.symbol for row in dynamic})

    def test_fixture_pair_requires_the_matching_output_path(self):
        from scripts.compact_ci_dependencies import discover_module_requirements

        source = """
def pair():
    build_fixture_database([], local_path)
    db = CardDatabase(PATH)
    return db, deck
class Example:
    def setUpClass(cls):
        cls.db, cls.deck = pair()
    def check(self):
        self.db.lookup("Example")
"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tests").mkdir()
            for variable, expected in (("local_path", set()), ("DB_PATH", {"Example"})):
                (root / "tests/test_pair.py").write_text(source.replace("(PATH)", f"({variable})"), encoding="utf-8")
                static, dynamic, errors = discover_module_requirements("test_pair", root=root)
                self.assertFalse(errors or dynamic)
                self.assertEqual(expected, {row.value for row in static})

    def test_lookup_switch_uses_only_proven_boolean_branches(self):
        from scripts.compact_ci_dependencies import discover_module_requirements

        source = """
def find(engine, value, *, by_oid=False):
    card = engine.card_db.by_oracle_id(value) if by_oid else engine.card_db.lookup(value)
    return card

def check(engine, flag, kwargs):
    find(engine, 'Forest')
    find(engine, 'Swamp', by_oid=False)
    find(engine, 'identifier', by_oid=True)
    find(engine, 'unknown', by_oid=flag)
    find(engine, 'unpacked', **kwargs)
"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tests").mkdir()
            (root / "tests/test_switch.py").write_text(source, encoding="utf-8")
            static, dynamic, errors = discover_module_requirements("test_switch", root=root)
        self.assertFalse(errors)
        self.assertFalse(dynamic)
        self.assertEqual({"Forest", "Swamp", "unknown", "unpacked"},
                         {row.value for row in static if row.kind == "card_name"})
        self.assertEqual({"identifier", "unknown", "unpacked"},
                         {row.value for row in static if row.kind == "oracle_id"})

    def test_lookup_wrapper_keeps_the_database_boundary_at_its_caller(self):
        from scripts.compact_ci_dependencies import discover_module_requirements

        source = """
def register_card(db, name):
    "Perform the first lookup on the caller's database."
    return db.lookup(name)

def register_on_another_database(db, name):
    db = another_database()
    return db.lookup(name)

class Local:
    def setUpClass(cls):
        build_fixture_database([ROOT / "tests/fixtures/local.json"], local_path)
        cls.db = CardDatabase(local_path)
    def select(self, name):
        return register_card(self.db, name)
    def rebound(self, name):
        return register_on_another_database(self.db, name)

class Shared:
    def setUpClass(cls):
        cls.db = CardDatabase(DB_PATH)
    def select(self):
        return register_card(name="Pinned Card", db=self.db)
    def unresolved(self, name):
        return register_card(self.db, name)
"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tests/fixtures").mkdir(parents=True)
            (root / "tests/fixtures/local.json").write_text("{}", encoding="utf-8")
            (root / "tests/test_lookup_wrapper.py").write_text(source, encoding="utf-8")
            static, dynamic, errors = discover_module_requirements("test_lookup_wrapper", root=root)
            _, requested, requested_errors = discover_module_requirements(
                "test_lookup_wrapper",
                root=root / "tests" / "..",
                declared_sites=frozenset({
                    ("tests/test_lookup_wrapper.py", "Local.select"),
                    ("tests/test_lookup_wrapper.py", "Local.absent"),
                }),
            )

        self.assertFalse(errors)
        self.assertFalse(requested_errors)
        self.assertEqual(
            {"Local.select", "Local.rebound", "Shared.unresolved"},
            {row.symbol for row in requested},
        )
        self.assertEqual(
            {("local_fixture_file", "tests/fixtures/local.json", "Local.setUpClass"),
             ("card_name", "Pinned Card", "Shared.select")},
            {(row.kind, row.value, row.provenance.symbol) for row in static},
        )
        self.assertEqual(
            {("card_name", "Local.rebound"), ("card_name", "Shared.unresolved")},
            {(row.kind, row.symbol) for row in dynamic},
        )

    def test_shared_compact_deck_entries_resolve_without_treating_local_decks_as_inputs(self):
        from scripts.compact_ci_dependencies import discover_module_requirements

        source = """
COMMANDER = "Pinned Commander"
class Shared:
    def setUpClass(cls):
        cls.db = CardDatabase(DB_PATH)
    def session(self, unresolved):
        return [DeckEntry(COMMANDER), DeckEntry(name="Pinned Card"), DeckEntry(unresolved)]
    def shadowed(self, COMMANDER):
        return DeckEntry(COMMANDER)
class Local:
    def setUpClass(cls):
        cls.db = CardDatabase(own_fixture_path)
    def session(self):
        return [DeckEntry("Local Only")]
"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tests").mkdir()
            (root / "tests/test_deck_entries.py").write_text(source, encoding="utf-8")
            static, dynamic, errors = discover_module_requirements("test_deck_entries", root=root)

        self.assertFalse(errors)
        self.assertFalse(dynamic)
        self.assertEqual(
            {("card_name", "Pinned Commander", "Shared.session"), ("card_name", "Pinned Card", "Shared.session")},
            {(row.kind, row.value, row.provenance.symbol) for row in static},
        )

    def test_local_builder_keeps_checked_in_fixture_paths_with_independent_static_provenance(self):
        from scripts.compact_ci_dependencies import discover_module_requirements

        source = """
FIXTURE = ROOT / "tests/fixtures/pinned.json"
class Local:
    def setUpClass(cls):
        local_fixtures = ROOT / "tests/fixtures"
        build_fixture_database([FIXTURE, temp_generated], output)
        build_fixture_database([local_fixtures / name for name in ("first.json", "second.json")], output)
        build_fixture_database([ROOT / "outside.json", local_fixtures / "missing.json"], output)
"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tests/fixtures").mkdir(parents=True)
            for relative in ("tests/fixtures/pinned.json", "tests/fixtures/first.json",
                             "tests/fixtures/second.json", "outside.json"):
                (root / relative).write_text("{}", encoding="utf-8")
            (root / "tests/test_local_builder.py").write_text(source, encoding="utf-8")
            static, dynamic, errors = discover_module_requirements("test_local_builder", root=root)

        self.assertFalse(errors)
        self.assertFalse(dynamic)
        self.assertEqual(
            {("local_fixture_file", f"tests/fixtures/{name}", "Local.setUpClass")
             for name in ("pinned.json", "first.json", "second.json")},
            {(row.kind, row.value, row.provenance.symbol) for row in static},
        )


    def test_local_builder_does_not_require_shared_compact_fixture_membership(self):
        fixture = "tests/fixtures/local-only.json"
        with tempfile.TemporaryDirectory() as directory:
            repository = TemporaryDependencyRepository(
                Path(directory),
                cards=[card("Shared Card", "00000000-0000-4000-8000-000000000001")],
                source=f'build_fixture_database([ROOT / "{fixture}"], output)\n',
                extra_fixtures={fixture: []},
            )
            result = repository.report()

        self.assertTrue(result["closed"])
        self.assertEqual(1, result["fixture_count"])
        self.assertEqual([], result["missing_fixture_requirements"])
        local, = result["requirement_provenance"]
        self.assertEqual("local_fixture_file", local["kind"])
        self.assertEqual({"fixture_file": fixture}, local["resolution"])


    def native_factory_discovery(self, source):
        from scripts.compact_ci_dependencies import discover_module_requirements

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tests/fixtures").mkdir(parents=True)
            for relative in ("fixtures/first.json", "fixtures/second.json", "outside.json"):
                (root / "tests" / relative).write_text("{}", encoding="utf-8")
            (root / "tests/test_native_factory.py").write_text(source, encoding="utf-8")
            return discover_module_requirements("test_native_factory", root=root)

    def test_native_fixture_factory_import_aliases_keep_local_ownership_and_provenance(self):
        imports = (
            ("from native_database_fixture import native_database_setup", "native_database_setup"),
            ("from tests.native_database_fixture import native_database_setup as setup", "setup"),
            ("import native_database_fixture as owner", "owner.native_database_setup"),
            ("import tests.native_database_fixture", "tests.native_database_fixture.native_database_setup"),
            ("from tests import native_database_fixture as owner", "owner.native_database_setup"),
            ("from native_database_fixture import bound_native_database_setup", "bound_native_database_setup"),
            ("from tests.native_database_fixture import bound_native_database_setup as setup", "setup"),
            ("import native_database_fixture as owner", "owner.bound_native_database_setup"),
            ("import tests.native_database_fixture", "tests.native_database_fixture.bound_native_database_setup"),
            ("from tests import native_database_fixture as owner", "owner.bound_native_database_setup"),
        )
        for import_line, factory in imports:
            with self.subTest(import_line=import_line):
                source = f'''{import_line}
class Local:
    setUpClass = {factory}(filename="local.sqlite3", sources=("second.json", "first.json"), deck_name="Local")
    def pick(self):
        return self.db.lookup("Local Only")
class Child(Local):
    def pick(self):
        return self.db.lookup("Inherited Local Only")
class Shared:
    def setUpClass(cls):
        cls.db = CardDatabase(DB_PATH)
    def pick(self):
        return self.db.lookup("Shared Card")
'''
                static, dynamic, errors = self.native_factory_discovery(source)
                self.assertFalse(dynamic + errors)
                self.assertEqual({
                    ("local_fixture_file", "tests/fixtures/first.json", "Local.setUpClass"),
                    ("local_fixture_file", "tests/fixtures/second.json", "Local.setUpClass"),
                    ("card_name", "Shared Card", "Shared.pick"),
                }, {(row.kind, row.value, row.provenance.symbol) for row in static})
                self.assertEqual({"test_native_factory"}, {row.provenance.module for row in static})
                self.assertEqual({"tests/test_native_factory.py"}, {row.provenance.source for row in static})
                self.assertEqual({3}, {row.provenance.line for row in static if row.kind == "local_fixture_file"})

    def test_native_factory_function_imports_do_not_leak_into_shadowed_or_sibling_scopes(self):
        source = '''from native_database_fixture import native_database_setup as setup
import native_database_fixture as owner
private_owner = unrelated
def genuine():
    import native_database_fixture as local_owner
    class Nested:
        setUpClass = local_owner.native_database_setup(filename="local.sqlite3", sources=("first.json",), deck_name="Local")
def parameter_shadow(setup):
    class ParameterShadow:
        setUpClass = setup(sources=("second.json",))
        def pick(self): return self.db.lookup("Parameter Card")
def local_shadow():
    owner = unrelated
    class LocalShadow:
        setUpClass = owner.native_database_setup(sources=("second.json",))
        def pick(self): return self.db.lookup("Local Shadow Card")
def sibling(local_owner):
    class SiblingShadow:
        setUpClass = local_owner.native_database_setup(sources=("second.json",))
        def pick(self): return self.db.lookup("Sibling Card")
class Container:
    import native_database_fixture as private_owner
    def method(self):
        class MethodShadow:
            setUpClass = private_owner.native_database_setup(sources=("second.json",))
            def pick(self): return self.db.lookup("Class Scope Card")
'''
        static, dynamic, errors = self.native_factory_discovery(source)
        self.assertFalse(dynamic + errors)
        self.assertEqual({("tests/fixtures/first.json", "genuine.Nested.setUpClass")},
                         {(row.value, row.provenance.symbol) for row in static if row.kind == "local_fixture_file"})
        self.assertEqual({"Parameter Card", "Local Shadow Card", "Sibling Card", "Class Scope Card"},
                         {row.value for row in static if row.kind == "card_name"})

    def test_unrelated_same_named_factory_does_not_make_a_compact_class_local(self):
        source = '''from unrelated import native_database_setup as setup
class Compact:
    def setUpClass(cls): cls.db = CardDatabase(DB_PATH)
class Unrelated(Compact):
    setUpClass = setup(sources=("first.json",))
    def pick(self): return self.db.lookup("Compact Card")
'''
        static, dynamic, errors = self.native_factory_discovery(source)
        self.assertFalse(dynamic + errors)
        self.assertEqual({("card_name", "Compact Card")}, {(row.kind, row.value) for row in static})

    def test_native_factory_ambiguous_bindings_and_unsupported_aliases_fail_closed(self):
        cases = (
            ("from native_database_fixture import native_database_setup as setup\nsetup = other", "setup", ""),
            ("from native_database_fixture import native_database_setup as setup\nalias = setup", "alias", ""),
            ("import native_database_fixture as owner\nalias = owner", "alias.native_database_setup", ""),
            ("import tests.native_database_fixture\ntests.native_database_fixture = other", "tests.native_database_fixture.native_database_setup", ""),
            ("from native_database_fixture import native_database_setup as setup\n[(setup := other) for item in items]", "setup", ""),
            ("from native_database_fixture import native_database_setup as setup", "setup", "    setup = other\n"),
            ("from native_database_fixture import *", "native_database_setup", ""),
            ("from native_database_fixture import bound_native_database_setup as setup\nsetup = other", "setup", ""),
            ("from native_database_fixture import bound_native_database_setup as setup\nalias = setup", "alias", ""),
            ("import native_database_fixture as owner\nowner.bound_native_database_setup = other",
             "owner.bound_native_database_setup", ""),
        )
        for prefix, factory, trailing in cases:
            with self.subTest(prefix=prefix, trailing=trailing):
                source = f'''{prefix}
class Compact:
    def setUpClass(cls): cls.db = CardDatabase(DB_PATH)
class Candidate(Compact):
    setUpClass = {factory}(sources=("first.json",))
{trailing}    def pick(self): return self.db.lookup("Still Compact")
'''
                static, dynamic, errors = self.native_factory_discovery(source)
                self.assertFalse(dynamic)
                self.assertTrue(errors)
                self.assertTrue(all("native fixture" in error for error in errors))
                self.assertEqual({("card_name", "Still Compact")}, {(row.kind, row.value) for row in static})

        source = '''from native_database_fixture import native_database_setup as setup
def outer():
    setUpClass = None
    class Candidate:
        nonlocal setUpClass
        setUpClass = setup(sources=("first.json",))
'''
        static, dynamic, errors = self.native_factory_discovery(source)
        self.assertFalse(static + dynamic)
        self.assertTrue(any("not assigned in the class namespace" in error for error in errors))

    def test_annotation_only_names_do_not_shadow_the_native_factory_value(self):
        source = '''from native_database_fixture import native_database_setup as setup
setup: object
class Local:
    setup: object
    setUpClass = setup(sources=("first.json",))
'''
        static, dynamic, errors = self.native_factory_discovery(source)
        self.assertFalse(dynamic + errors)
        self.assertEqual({("local_fixture_file", "tests/fixtures/first.json", "Local.setUpClass")},
                         {(row.kind, row.value, row.provenance.symbol) for row in static})

    def test_native_factory_unknown_sources_cannot_close_a_dependency_report(self):
        for factory in ("native_database_setup", "bound_native_database_setup"):
            for arguments in (
                'sources=("local-only.json", unknown)',
                'sources=choose_sources()',
                'sources=("local-only.json",), **extra',
                'filename="local.sqlite3"',
            ):
                with self.subTest(factory=factory, arguments=arguments), tempfile.TemporaryDirectory() as directory:
                    repository = TemporaryDependencyRepository(
                        Path(directory),
                        cards=[card("Shared Card", "00000000-0000-4000-8000-000000000001")],
                        source=f'from native_database_fixture import {factory}\n'
                               f'class Local:\n    setUpClass = {factory}({arguments})\n',
                        extra_fixtures={"tests/fixtures/local-only.json": []},
                    )
                    result = repository.report()
                    self.assertFalse(result["closed"])
                    self.assertTrue(result["discovery_errors"])
                    self.assertTrue(all("literal string tuple or list" in error for error in result["discovery_errors"]))
                    self.assertEqual([], result["requirement_provenance"])

    def test_native_factory_local_inputs_keep_the_existing_path_filter(self):
        source = '''import native_database_fixture as owner
class Local:
    setUpClass = owner.native_database_setup(sources=("first.json", "missing.json", "../outside.json"))
'''
        static, dynamic, errors = self.native_factory_discovery(source)
        self.assertFalse(dynamic + errors)
        self.assertEqual({("local_fixture_file", "tests/fixtures/first.json")},
                         {(row.kind, row.value) for row in static})

    def test_native_factory_local_input_does_not_require_compact_manifest_membership(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = TemporaryDependencyRepository(
                Path(directory),
                cards=[card("Shared Card", "00000000-0000-4000-8000-000000000001")],
                source='from native_database_fixture import native_database_setup\n'
                       'class Local:\n'
                       '    setUpClass = native_database_setup(sources=("local-only.json",))\n'
                       '    def pick(self): return self.db.lookup("Local Only")\n',
                extra_fixtures={"tests/fixtures/local-only.json": [
                    card("Local Only", "00000000-0000-4000-8000-000000000002"),
                ]},
            )
            result = repository.report()
        self.assertTrue(result["closed"])
        self.assertEqual([], result["missing_fixture_requirements"])
        local, = result["requirement_provenance"]
        self.assertEqual("local_fixture_file", local["kind"])
        self.assertEqual("Local.setUpClass", local["provenance"]["symbol"])
        self.assertEqual({"fixture_file": "tests/fixtures/local-only.json"}, local["resolution"])

    def test_native_factory_fallback_preserves_an_explicit_compact_database_override(self):
        source = '''from native_database_fixture import native_database_setup
class UsesCompactOverride:
    setUpClass = native_database_setup(sources=("first.json",))
    def setUp(self): self.db = CardDatabase(DB_PATH)
    def pick(self): return self.db.lookup("Compact Override")
'''
        static, dynamic, errors = self.native_factory_discovery(source)
        self.assertFalse(dynamic + errors)
        self.assertEqual({("local_fixture_file", "tests/fixtures/first.json"), ("card_name", "Compact Override")},
                         {(row.kind, row.value) for row in static})

    def test_native_resource_tail_keeps_builder_inputs_and_local_lookup_ownership(self):
        for import_line, finish in (
            ("import native_database_fixture as owner", "owner.finish_native_database"),
            ("from tests.native_database_fixture import finish_native_database as finish", "finish"),
            ("import native_database_fixture as owner", "owner.finish_bound_native_database"),
            ("from tests.native_database_fixture import finish_bound_native_database as finish", "finish"),
        ):
            with self.subTest(import_line=import_line):
                source = f'''{import_line}
class Local:
    @classmethod
    def setUpClass(cls):
        build_fixture_database([ROOT / "tests/fixtures/first.json"], path)
        {finish}(cls, path, deck_name="Local")
    def pick(self): return self.db.lookup("Local Only")
class Shared:
    def setUpClass(cls): cls.db = CardDatabase(DB_PATH)
    def pick(self): return self.db.lookup("Compact Card")
'''
                static, dynamic, errors = self.native_factory_discovery(source)
                self.assertFalse(dynamic + errors)
                self.assertEqual({
                    ("local_fixture_file", "tests/fixtures/first.json", "Local.setUpClass", 5),
                    ("card_name", "Compact Card", "Shared.pick", 10),
                }, {(row.kind, row.value, row.provenance.symbol, row.provenance.line) for row in static})

    def test_native_resource_tail_impostors_and_rebound_receivers_do_not_hide_compact_requirements(self):
        for import_line, rebind, expect_error in (
            ("from unrelated import finish_native_database as finish", "", False),
            ("from native_database_fixture import finish_native_database as finish", "", True),
            ("from native_database_fixture import finish_native_database as finish", "        cls = other\n", True),
            ("from native_database_fixture import finish_native_database as finish",
             '        build_fixture_database([ROOT / "tests/fixtures/first.json"], path)\n        path = DB_PATH\n', True),
            ("from native_database_fixture import finish_native_database as finish\nfinish = other", "", True),
            ("from unrelated import finish_bound_native_database as finish", "", False),
            ("from native_database_fixture import finish_bound_native_database as finish", "", True),
            ("from native_database_fixture import finish_bound_native_database as finish", "        cls = other\n", True),
            ("from native_database_fixture import finish_bound_native_database as finish\nfinish = other", "", True),
        ):
            with self.subTest(import_line=import_line, rebind=rebind):
                source = f'''{import_line}
class Compact:
    def setUpClass(cls): cls.db = CardDatabase(DB_PATH)
class Candidate(Compact):
    @classmethod
    def setUpClass(cls):
{rebind}        finish(cls, path)
    def pick(self): return self.db.lookup("Still Compact")
'''
                static, dynamic, errors = self.native_factory_discovery(source)
                self.assertFalse(dynamic)
                self.assertEqual(expect_error, bool(errors))
                expected = {("card_name", "Still Compact")}
                if "build_fixture_database" in rebind:
                    expected.add(("local_fixture_file", "tests/fixtures/first.json"))
                self.assertEqual(expected, {(row.kind, row.value) for row in static})


class CompactDependencyArtifactTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name).resolve()
        self.root = folder / "repository"
        self.root.mkdir()
        self.artifact = folder / "artifact"
        TemporaryDependencyRepository(
            self.root,
            cards=[card("Fixture Card", "00000000-0000-4000-8000-000000000001")],
            source='db.lookup("Fixture Card")\n',
        )

        manifest = json.loads((ROOT / "platform/generated-artifacts.json").read_bytes())
        by_id = {row["id"]: row for row in manifest["generators"]}
        compact = by_id["compact-ci-card-dependencies"]
        upstream = by_id["ci-escape-report"]
        self.upstream = self.root / "coverage/upstream.json"
        compact["depends_on"] = [upstream["id"]]
        upstream["outputs"] = ["coverage/upstream.json"]
        manifest["generators"] = [upstream, compact]
        (self.root / "platform/generated-artifacts.json").write_text(
            json.dumps(manifest), encoding="utf-8",
        )
        self.source = self.root / "README.md"
        self.source.write_text("Original tracked source\n", encoding="utf-8")
        (self.root / ".gitattributes").write_text(
            "*.json text eol=lf\n*.md text eol=lf\n", encoding="utf-8",
        )
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(
            ["git", "-c", "core.safecrlf=false", "add", "."],
            cwd=self.root, check=True,
        )
        self.json_output = self.root / COMPACT_CI_REPORT_PATH
        self.markdown_output = self.root / COMPACT_CI_REPORT_MARKDOWN_PATH
        self.json_output.parent.mkdir()
        for path in (self.json_output, self.markdown_output, self.upstream):
            path.write_text("{}\n", encoding="utf-8")

        self.report = build_dependency_report(root=self.root)
        self.assertTrue(self.report["closed"])
        self.json_output.write_bytes(dependency_report_bytes(self.report))
        self.markdown_output.write_text(report_markdown(self.report), encoding="utf-8", newline="\n")

    def cli(self, *arguments):
        argv = ["build_test_database.py", "validate-ci-dependencies", *arguments]
        output = StringIO()
        with (
            mock.patch.object(database_builder, "ROOT", self.root),
            mock.patch.object(sys, "argv", argv),
            redirect_stdout(output),
        ):
            self.assertEqual(0, database_builder.main())
        return json.loads(output.getvalue())

    def test_shared_resolutions_preserve_every_requirement_and_legacy_reports(self):
        requirement = self.report["requirement_provenance"][0]
        resolution = {
            **requirement["resolution"],
            "fixture_owners": [f"tests/fixtures/example-{index}.json" for index in range(25)],
        }
        requirements = [
            {**requirement, "provenance": {**requirement["provenance"], "line": index + 1},
             "resolution": resolution}
            for index in range(100)
        ]
        requirements.append({**requirement, "resolution": None})
        report = {**self.report, "requirement_provenance": requirements}
        legacy = stable_json(report) + "\n"
        historical_path = self.json_output.with_suffix("")
        historical_path.write_text(legacy, encoding="utf-8", newline="\n")
        self.assertEqual(report, load_dependency_report(historical_path))

        packed = dependency_report_json(report)
        stored = json.loads(packed)
        self.assertEqual([resolution], stored["requirement_resolutions"])
        self.assertLess(len(packed), len(legacy) // 2)
        historical_path.write_text(packed, encoding="utf-8", newline="\n")
        self.assertEqual(report, load_dependency_report(historical_path))
        compressed = dependency_report_bytes(report)
        self.assertLess(len(compressed), len(packed))
        self.json_output.write_bytes(compressed)
        self.assertEqual(report, load_dependency_report(self.json_output))
        self.assertEqual(compressed, dependency_report_bytes(load_dependency_report(self.json_output)))

        for bad_reference in (True, -1, 1):
            with self.subTest(reference=bad_reference):
                stored["requirement_provenance"][0]["resolution"] = bad_reference
                historical_path.write_text(stable_json(stored), encoding="utf-8", newline="\n")
                with self.assertRaisesRegex(ValueError, "Invalid compact dependency resolution reference"):
                    load_dependency_report(historical_path)
        self.json_output.write_bytes(compressed[:-1])
        with self.assertRaisesRegex(ValueError, "Invalid gzip compact dependency report"):
            load_dependency_report(self.json_output)

    def test_compact_artifact_cli_checks_contents_and_preserves_consumer_line_endings(self):
        self.assertEqual(
            self.cli(), self.cli("--emit-artifact", str(self.artifact)),
        )
        converted = {
            self.json_output: self.json_output.read_bytes(),
            self.markdown_output: self.markdown_output.read_bytes().replace(b"\n", b"\r\n"),
        }
        self.markdown_output.write_bytes(converted[self.markdown_output])
        with mock.patch.object(
            database_builder, "build_dependency_report",
            side_effect=AssertionError("A verified artifact must avoid the full audit"),
        ):
            summary = self.cli("--verify-artifact", str(self.artifact))
        self.assertTrue(summary["closed"])
        self.assertEqual(1, summary["fixture_count"])
        self.assertEqual(converted, {path: path.read_bytes() for path in converted})

    def test_finalizer_accepts_only_the_exact_downloaded_compact_receipt(self):
        from scripts import finalize_generated as finalizer
        from scripts.compact_ci_report import current_dependency_report_receipt

        self.cli("--emit-artifact", str(self.artifact))
        expected = current_dependency_report_receipt(root=self.root)
        specs = load_manifest(self.root / "platform/generated-artifacts.json", root=self.root)
        argv = ["finalize_generated.py", "--check", "--compact-artifact", str(self.artifact)]
        output = StringIO()
        with (
            mock.patch.object(finalizer, "ROOT", self.root),
            mock.patch.object(finalizer, "load_manifest", return_value=specs),
            mock.patch.object(sys, "argv", argv),
            mock.patch.object(finalizer, "check_all", return_value=()) as checks,
            redirect_stdout(output),
        ):
            self.assertEqual(0, finalizer.main())
            checks.assert_called_once_with(specs, compact_receipt=expected, tracked_only=False)
            checks.reset_mock()
            corrupt = self.artifact / COMPACT_CI_REPORT_MARKDOWN_PATH
            corrupt.write_text("Corrupt cached output\n", encoding="utf-8")
            self.assertEqual(1, finalizer.main())
            checks.assert_not_called()
        self.assertIn("artifact output is corrupt", output.getvalue())

    def test_pre_push_reuses_only_exact_compact_bundle_evidence(self):
        from scripts.compact_ci_report import (
            current_dependency_report_receipt,
            remember_bundled_dependency_artifact,
        )

        complete = current_dependency_report_receipt(root=self.root)
        remember_bundled_dependency_artifact(root=self.root, input_fingerprint="0" * 64)
        cache = repository_owner_cache_root(root=self.root) / "compact-ci-card-dependencies"
        self.assertFalse(cache.exists())
        with mock.patch.object(
            database_builder, "build_dependency_report", wraps=build_dependency_report,
        ) as audit:
            self.assertTrue(self.cli("--reuse-local-artifact")["closed"])
            audit.assert_called_once_with(root=self.root)

        remember_bundled_dependency_artifact(root=self.root, input_fingerprint=complete.input_fingerprint)
        with mock.patch.object(
            database_builder, "build_dependency_report",
            side_effect=AssertionError("Exact receipt should perform verification only"),
        ):
            self.assertTrue(self.cli("--reuse-local-artifact")["closed"])

        artifact = cache / complete.input_fingerprint
        stored = artifact / COMPACT_CI_REPORT_PATH
        stored.write_bytes(stored.read_bytes() + b"\n")
        with mock.patch.object(
            database_builder, "build_dependency_report", wraps=build_dependency_report,
        ) as audit:
            self.assertTrue(self.cli("--reuse-local-artifact")["closed"])
            audit.assert_called_once_with(root=self.root)

    def test_pre_push_reuses_verified_legacy_compact_cache(self):
        from scripts.compact_ci_report import current_dependency_report_receipt, remember_bundled_dependency_artifact

        complete = current_dependency_report_receipt(root=self.root)
        remember_bundled_dependency_artifact(root=self.root, input_fingerprint=complete.input_fingerprint)
        shared = repository_owner_cache_root(root=self.root) / "compact-ci-card-dependencies" / complete.input_fingerprint
        legacy = self.root / "local/generated-owner-cache/compact-ci-card-dependencies" / complete.input_fingerprint
        legacy.parent.mkdir(parents=True)
        shared.rename(legacy)
        with mock.patch.object(database_builder, "build_dependency_report", side_effect=AssertionError("Verified legacy artifact should be reused")):
            self.assertTrue(self.cli("--reuse-local-artifact")["closed"])

    def test_stale_local_report_falls_back_before_cache_key_resolution(self):
        from scripts import compact_ci_report

        current = compact_ci_report.current_dependency_report_receipt(root=self.root)
        compact_ci_report.remember_bundled_dependency_artifact(
            root=self.root, input_fingerprint=current.input_fingerprint,
        )
        self.source.write_text("Changed tracked source\n", encoding="utf-8")
        with (
            mock.patch.object(
                compact_ci_report, "_dependency_artifact_owner",
                side_effect=AssertionError("Stale report reached owner-key resolution"),
            ),
            mock.patch.object(
                database_builder, "build_dependency_report", wraps=build_dependency_report,
            ) as audit,
        ):
            self.assertTrue(self.cli("--reuse-local-artifact")["closed"])
            audit.assert_called_once_with(root=self.root)

    def test_compact_artifact_rejects_changed_declared_inputs_and_upstream_outputs(self):
        self.cli("--emit-artifact", str(self.artifact))
        for path in (self.root / "tests/test_fixture.py", self.upstream):
            with self.subTest(path=path.name):
                original = path.read_bytes()
                path.write_bytes(original + b"\n")
                try:
                    with self.assertRaisesRegex(GeneratedOwnerCacheError, "stale"):
                        self.cli("--verify-artifact", str(self.artifact))
                finally:
                    path.write_bytes(original)

    def test_compact_artifact_rejects_corrupt_output_and_missing_files(self):
        self.cli("--emit-artifact", str(self.artifact))
        archived = self.artifact / COMPACT_CI_REPORT_PATH
        archived.write_bytes(archived.read_bytes() + b"\n")
        with self.assertRaisesRegex(GeneratedOwnerCacheError, "corrupt"):
            self.cli("--verify-artifact", str(self.artifact))
        receipt_path = self.artifact / "_owner_receipt.json"
        receipt = json.loads(receipt_path.read_bytes())
        output = receipt["outputs"][COMPACT_CI_REPORT_PATH.as_posix()]
        output["raw_sha256"] = sha256(archived.read_bytes()).hexdigest()
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        with self.assertRaisesRegex(GeneratedOwnerCacheError, "corrupt"):
            self.cli("--verify-artifact", str(self.artifact))
        archived.unlink()
        with self.assertRaises(FileNotFoundError):
            self.cli("--verify-artifact", str(self.artifact))
        (self.artifact / "_owner_receipt.json").unlink()
        with self.assertRaisesRegex(GeneratedOwnerCacheError, "missing or malformed"):
            self.cli("--verify-artifact", str(self.artifact))

    def test_compact_artifact_requires_current_source_beyond_the_owner_input_groups(self):
        self.cli("--emit-artifact", str(self.artifact))
        self.source.write_text("Changed tracked source\n", encoding="utf-8")
        with self.assertRaisesRegex(GeneratedOwnerCacheError, "current source tree"):
            self.cli("--verify-artifact", str(self.artifact))
        with self.assertRaisesRegex(GeneratedOwnerCacheError, "current source tree"):
            store_dependency_artifact(
                self.report, artifact_dir=self.artifact, root=self.root,
            )

    def test_compact_artifact_producer_rejects_stale_generated_report(self):
        self.markdown_output.write_text("Stale report\n", encoding="utf-8")
        with self.assertRaisesRegex(GeneratedOwnerCacheError, "open or stale"):
            self.cli("--emit-artifact", str(self.artifact))
        self.assertFalse(self.artifact.exists())


    def run_finalization(self, change_second_pass=None, before_check=None, *, reuse=True):
        manifest = self.root / "platform/generated-artifacts.json"
        specs = load_manifest(manifest, root=self.root)
        calls = []

        def runner(owner, command):
            mode = command[-1]
            calls.append((owner, mode))
            if owner == "ci-escape-report" and mode == "--write":
                count = calls.count((owner, mode))
                if count == 1:
                    self.upstream.write_text('{"revision": 1}\n', encoding="utf-8")
                elif count == 2 and change_second_pass is not None:
                    change_second_pass()
                return 0
            if owner == "compact-ci-card-dependencies":
                with (
                    mock.patch.object(compact_writer, "ROOT", self.root),
                    mock.patch.object(compact_writer, "JSON_OUTPUT", self.json_output),
                    mock.patch.object(compact_writer, "MARKDOWN_OUTPUT", self.markdown_output),
                    mock.patch.object(sys, "argv", ["update_compact_ci_dependencies.py", mode]),
                    redirect_stdout(StringIO()),
                ):
                    return compact_writer.main()
            return 0

        with redirect_stdout(StringIO()):
            result = write_until_stable(
                specs, database=None, include_manual=False,
                max_passes=3, root=self.root, runner=runner,
            )
            if before_check is not None:
                before_check()
            failures = check_all(
                specs, runner=runner, root=self.root,
                compact_receipt=result.compact_receipt if reuse else None,
            )
        return result, calls, failures

    def test_generated_finalization_reuses_a_stable_compact_write_with_full_freshness_check(self):
        self.markdown_output.write_text("Stale report\n", encoding="utf-8")
        result, calls, failures = self.run_finalization()
        self.assertEqual((), failures)
        self.assertEqual(2, result.passes)
        self.assertEqual(1, calls.count(("compact-ci-card-dependencies", "--write")))
        self.assertNotIn("compact-ci-card-dependencies", result.executed_by_pass[1])
        self.assertNotIn(("compact-ci-card-dependencies", "--check"), calls)
        self.assertIn(("ci-escape-report", "--check"), calls)

        next_run, next_calls, failures = self.run_finalization(reuse=False)
        self.assertEqual((), failures)
        self.assertEqual(1, next_run.passes)
        self.assertEqual(1, next_calls.count(("compact-ci-card-dependencies", "--write")))
        self.assertIn(("compact-ci-card-dependencies", "--check"), next_calls)

    def test_compact_freshness_rechecks_when_source_or_output_drifts_after_write(self):
        for path in (self.source, self.upstream, self.markdown_output, self.json_output):
            with self.subTest(path=path.name):
                original = path.read_bytes()
                def mutate():
                    path.write_bytes(b"Changed after the writer finished\n")

                try:
                    _, calls, failures = self.run_finalization(before_check=mutate)
                    self.assertIn(("compact-ci-card-dependencies", "--check"), calls)
                    expected_failures = [] if path == self.upstream else ["compact-ci-card-dependencies"]
                    self.assertEqual(expected_failures, [failure["check"] for failure in failures])
                finally:
                    path.write_bytes(original)

    def test_generated_finalization_reruns_compact_write_after_upstream_changes(self):
        def mutate():
            self.upstream.write_text('{"revision": 2}\n', encoding="utf-8")

        result, calls, failures = self.run_finalization(mutate)
        self.assertEqual((), failures)
        self.assertEqual(3, result.passes)
        self.assertEqual(2, calls.count(("compact-ci-card-dependencies", "--write")))

    def test_generated_finalization_reruns_compact_write_after_report_corruption(self):
        def mutate():
            self.markdown_output.write_text("Corrupt report\n", encoding="utf-8")

        result, calls, failures = self.run_finalization(mutate)
        self.assertEqual((), failures)
        self.assertEqual(2, result.passes)
        self.assertEqual(2, calls.count(("compact-ci-card-dependencies", "--write")))
        self.assertEqual(report_markdown(self.report), self.markdown_output.read_text(encoding="utf-8"))

    def test_generated_finalization_reruns_compact_write_after_other_tracked_source_changes(self):
        def mutate():
            self.source.write_text("Different tracked source\n", encoding="utf-8")

        result, calls, failures = self.run_finalization(mutate)
        self.assertEqual((), failures)
        self.assertEqual(3, result.passes)
        self.assertEqual(2, calls.count(("compact-ci-card-dependencies", "--write")))
        updated = load_dependency_report(self.json_output)
        self.assertNotEqual(self.report["source_tree_fingerprint"], updated["source_tree_fingerprint"])


class DependencySyntaxScopeTests(unittest.TestCase):
    def sources(self, root):
        tests = root / 'tests'
        tests.mkdir()
        helper = tests / 'support.py'
        helper.write_text('def pick(db, name="Default Card"):\n    return db.lookup(name)\n', encoding='utf-8')
        (tests / 'test_first.py').write_text('from support import pick\ndef test_case(db):\n    pick(db, "First Card")\n', encoding='utf-8')
        (tests / 'test_second.py').write_text('import support as alias\ndef test_case(db):\n    alias.pick(db, name="Second Card")\n', encoding='utf-8')
        return helper

    def test_one_build_shares_syntax_but_keeps_wrapper_and_provenance_contexts(self):
        import ast
        from scripts import compact_ci_dependencies as owner

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            self.sources(root)
            scope = owner.DependencySourceScope()
            parse = ast.parse
            inventory = owner._function_inventory
            with (
                mock.patch('scripts.source_syntax.ast.parse', wraps=parse) as parser,
                mock.patch.object(owner, '_function_inventory', wraps=inventory) as functions,
                mock.patch.object(owner, '_wrapper_inventory', wraps=owner._wrapper_inventory) as wrappers,
            ):
                first, first_dynamic, first_errors = owner.discover_module_requirements('test_first', root=root, sources=scope)
                second, second_dynamic, second_errors = owner.discover_module_requirements('test_second', root=root, sources=scope)
                self.assertEqual(3, parser.call_count)
                self.assertEqual(3, functions.call_count)
                self.assertEqual(3, wrappers.call_count)
            self.assertEqual([], list(first_errors + second_errors))
            self.assertEqual([], list(first_dynamic + second_dynamic))
            self.assertEqual({'First Card'}, {row.value for row in first})
            self.assertEqual({'Second Card'}, {row.value for row in second})
            self.assertEqual({'test_first'}, {row.provenance.module for row in first})
            self.assertEqual({'test_second'}, {row.provenance.module for row in second})

    def test_builder_functions_are_shared_without_changing_receiver_context(self):
        from scripts import compact_ci_dependencies as owner

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            helper = self.sources(root)
            extension = """\

def outer():
    async def nested():
        builders.build_card_database()

class Factory:
    def make(self):
        return builders.build_fixture_database(())

handle = Factory.make()

def local_only():
    return Factory.make().lookup("Local Card")
"""
            helper.write_text(helper.read_text(encoding='utf-8') + extension, encoding='utf-8')
            scope = owner.DependencySourceScope()
            with (
                mock.patch.object(
                    owner, '_database_builder_functions', wraps=owner._database_builder_functions,
                ) as classify,
                mock.patch.object(owner, '_assignment_mode', wraps=owner._assignment_mode) as assignment_mode,
                mock.patch.object(owner, '_receiver_mode', wraps=owner._receiver_mode) as receiver_mode,
            ):
                for module, expected in (('test_first', 'First Card'), ('test_second', 'Second Card')):
                    rows, dynamic, errors = owner.discover_module_requirements(module, root=root, sources=scope)
                    self.assertFalse(dynamic + errors)
                    self.assertEqual(
                        {(expected, module)}, {(row.value, row.provenance.module) for row in rows},
                    )
                    source = scope.files.read(root / 'tests' / f'{module}.py')
                    self.assertEqual((), scope.builder_functions(source.tree, syntax=source.syntax))
                parsed = scope.files.read(helper)
                builders = scope.builder_functions(parsed.tree, syntax=parsed.syntax)
                self.assertIsInstance(builders, tuple)
                self.assertEqual(('outer', 'nested', 'make'), tuple(node.name for node in builders))
                self.assertEqual(3, classify.call_count)
                self.assertEqual(3, len({call.args[0] for call in classify.call_args_list}))

            bare_names = {'outer', 'nested', 'make'}
            method_names = ('self.make', 'cls.make', 'Factory.make')
            nested_names = ('self.nested', 'cls.nested', 'outer.nested')
            self.assertIn(
                frozenset({*bare_names, *method_names, *nested_names}),
                [call.kwargs.get('local_builders') for call in assignment_mode.call_args_list],
            )
            self.assertIn(
                frozenset({*bare_names, method_names, nested_names}),
                [call.kwargs.get('local_builders') for call in receiver_mode.call_args_list],
            )

            helper.write_text(
                helper.read_text(encoding='utf-8').replace('builders.build_fixture_database', 'builders.other'),
                encoding='utf-8',
            )
            rows, dynamic, errors = owner.discover_module_requirements('test_first', root=root)
            self.assertFalse(dynamic + errors)
            self.assertEqual({'First Card', 'Local Card'}, {row.value for row in rows})

    def test_new_scope_rereads_helper_and_preserves_malformed_missing_and_unreadable_errors(self):
        from scripts import compact_ci_dependencies as owner

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            helper = self.sources(root)
            first, _, errors = owner.discover_module_requirements('test_first', root=root)
            self.assertFalse(errors)
            self.assertEqual({'First Card'}, {row.value for row in first})
            helper.write_text('def pick(db, name="Default Card"):\n    return db.lookup("Changed Card")\n', encoding='utf-8')
            changed, _, errors = owner.discover_module_requirements('test_first', root=root)
            self.assertFalse(errors)
            self.assertEqual({'Changed Card'}, {row.value for row in changed})
            helper.write_text('def (\n', encoding='utf-8')
            self.assertIn('Cannot parse', owner.discover_module_requirements('test_first', root=root)[2][0])
            helper.write_text('def pick(db, name):\n    return db.lookup(name)\n', encoding='utf-8')
            with mock.patch.object(Path, 'read_text', side_effect=PermissionError('unreadable helper')):
                self.assertIn('unreadable helper', owner.discover_module_requirements('test_first', root=root)[2][0])
            (root / 'tests/test_first.py').unlink()
            self.assertIn('Missing test source', owner.discover_module_requirements('test_first', root=root)[2][0])

    def test_shared_helper_keeps_each_consumers_inherited_database_mode(self):
        from scripts import compact_ci_dependencies as owner

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve(); tests = root / 'tests'; tests.mkdir()
            (tests / 'compact_base.py').write_text(
                'class Fixture:\n @classmethod\n def setUpClass(cls):\n  cls.db=CardDatabase(DB_PATH)\n', encoding='utf-8')
            local = tests / 'local_base.py'
            local.write_text('class Fixture:\n @classmethod\n def setUpClass(cls):\n'
                '  build_fixture_database([], path)\n  cls.db=CardDatabase(path)\n', encoding='utf-8')
            (tests / 'shared.py').write_text(
                'class Shared(Fixture):\n def pick(self,name):\n  return self.db.lookup(name)\n', encoding='utf-8')
            for module, base, name in [('test_first', 'compact_base', 'First Card'),
                    ('test_second', 'local_base', 'Second Card')]:
                (tests / (module + '.py')).write_text(f'from {base} import Fixture\nfrom shared import Shared\n'
                    f'class Use(Shared):\n def test_case(self):\n  self.pick("{name}")\n', encoding='utf-8')
            scope = owner.DependencySourceScope()
            first, dynamic, errors = owner.discover_module_requirements('test_first', root=root, sources=scope)
            self.assertFalse(dynamic + errors); self.assertEqual({'First Card'}, {r.value for r in first})
            second, dynamic, errors = owner.discover_module_requirements('test_second', root=root, sources=scope)
            self.assertFalse(dynamic + errors); self.assertFalse(second)
            self.assertEqual({'test_first'}, {r.provenance.module for r in first})
            # The next build must see a changed receiver mode in that same helper.
            local.write_text('class Fixture:\n @classmethod\n def setUpClass(cls):\n'
                '  cls.db=CardDatabase(DB_PATH)\n', encoding='utf-8')
            changed, dynamic, errors = owner.discover_module_requirements('test_second', root=root)
            self.assertFalse(dynamic + errors); self.assertEqual({'Second Card'}, {r.value for r in changed})

    def test_cached_source_facts_are_immutable_and_root_dependent_values_stay_separate(self):
        from scripts import compact_ci_dependencies as owner

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve(); helper = self.sources(root)
            scope = owner.DependencySourceScope(); parsed = scope.files.read(helper)
            environments = scope.environments(parsed, root=root)
            with self.assertRaises(TypeError): environments['new'] = {}
            with self.assertRaises(TypeError): environments['<module>']['ROOT'] = ('polluted',)
            modes = scope.database_modes(parsed)
            with self.assertRaises(TypeError): modes[0]['Injected'] = 'local'
            with self.assertRaises(TypeError): modes[1][('pick', 'db')] = 'local'
            other = scope.environments(parsed, root=root / 'other')
            self.assertEqual((root.as_posix(),), environments['<module>']['ROOT'])
            self.assertEqual(((root / 'other').as_posix(),), other['<module>']['ROOT'])
            first, _, errors = owner.discover_module_requirements('test_first', root=root, sources=scope)
            self.assertFalse(errors); self.assertEqual({'First Card'}, {r.value for r in first})

    def test_fresh_scope_observes_import_additions_removals_and_cycles(self):
        from scripts import compact_ci_dependencies as owner

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve(); tests = root / 'tests'; tests.mkdir()
            (tests / 'test_case.py').write_text('from extra import pick\ndef test_case(db):\n'
                ' pick(db,"New Card")\n', encoding='utf-8')
            self.assertFalse(owner.discover_module_requirements('test_case', root=root)[0])
            helper = tests / 'extra.py'
            helper.write_text('import middle\ndef pick(db,name):\n return db.lookup(name)\n', encoding='utf-8')
            (tests / 'middle.py').write_text('import extra\n', encoding='utf-8')
            rows, dynamic, errors = owner.discover_module_requirements('test_case', root=root)
            self.assertFalse(dynamic + errors); self.assertEqual({'New Card'}, {r.value for r in rows})
            helper.unlink()
            self.assertFalse(owner.discover_module_requirements('test_case', root=root)[0])
            helper.write_text('def (\n', encoding='utf-8')
            self.assertIn('Cannot parse', owner.discover_module_requirements('test_case', root=root)[2][0])


class FixtureAliasPriorityTests(unittest.TestCase):
    def test_shared_fixture_cards_keep_order_data_ownership_and_independent_rows(self):
        from scripts.compact_ci_dependencies import (
            CompactCIDependencyError,
            index_fixture_ownership,
            read_card_fixture,
        )

        first = card("Controlled Fixture", "first")
        second = card("Other Fixture", "second")
        ruling = {"oracle_id": "first", "published_at": "2026-01-01", "comment": "Example"}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = root / "cards.json"
            direct = root / "expanded.json"
            pool = root / "shared-card-records.json"
            pool.write_text(json.dumps({"schema_version": 1, "cards": {"First": first}}), encoding="utf-8")
            raw = {"schema_version": 1, "cards": [first, second, first], "rulings": [ruling, ruling]}
            direct.write_text(json.dumps(raw), encoding="utf-8")
            reference = {"fixture_card": "First"}
            fixture.write_text(
                json.dumps({**raw, "cards": [reference, second, reference]}), encoding="utf-8",
            )
            expanded = read_card_fixture(fixture)
            self.assertEqual(expanded, raw)
            expanded["cards"][0]["legalities"]["commander"] = "banned"
            self.assertEqual(expanded["cards"][2], first)
            self.assertEqual(
                database_builder._collect_fixture_records([fixture]),
                database_builder._collect_fixture_records([direct]),
            )
            original = index_fixture_ownership([fixture], root=root)
            direct.replace(fixture)
            self.assertEqual(index_fixture_ownership([fixture], root=root), original)

            fixture.write_text(json.dumps({**raw, "cards": [{"fixture_card": "Missing"}]}), encoding="utf-8")
            with self.assertRaisesRegex(CompactCIDependencyError, "Unknown shared fixture card"):
                read_card_fixture(fixture)

    def index(self, root, cards):
        from scripts.compact_ci_dependencies import index_fixture_ownership
        fixture = root / 'cards.json'
        fixture.write_text(json.dumps({'schema_version': 1, 'cards': cards, 'rulings': []}), encoding='utf-8')
        return index_fixture_ownership([fixture], root=root)

    def test_canonical_names_beat_preparation_insets_in_either_fixture_order(self):
        from scripts.build_test_database import build_fixture_database
        from quorune.carddb import CardDatabase
        standalone = card('Seething Song', '00000000-0000-4000-8000-000000000001')
        preparation = card('Blazing Firesinger // Seething Song', '00000000-0000-4000-8000-000000000002')
        preparation.update(layout='prepare', card_faces=[{'name': 'Blazing Firesinger'}, {'name': 'Seething Song'}])
        for ordered in ([standalone, preparation], [preparation, standalone]):
            with self.subTest(first=ordered[0]['name']), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                indexed = self.index(root, ordered)
                self.assertEqual([], indexed['conflicts'])
                self.assertEqual(standalone['oracle_id'], indexed['oracle_by_normalized_name']['seething song'])
                self.assertEqual(preparation['oracle_id'], indexed['oracle_by_normalized_name']['blazing firesinger'])
                build_fixture_database(root / 'cards.json', root / 'cards.sqlite3')
                with CardDatabase(root / 'cards.sqlite3') as db:
                    self.assertEqual(db.lookup('Seething Song', fuzzy=False).oracle_id,
                                     indexed['oracle_by_normalized_name']['seething song'])
                    self.assertEqual(db.lookup('Blazing Firesinger', fuzzy=False).oracle_id,
                                     indexed['oracle_by_normalized_name']['blazing firesinger'])
                    self.assertEqual(db.lookup('Blazing Firesinger // Seething Song', fuzzy=False).oracle_id,
                                     indexed['oracle_by_normalized_name']['blazing firesinger // seething song'])

    def test_game_card_alias_precedes_art_series_in_either_fixture_order(self):
        from scripts.build_test_database import build_fixture_database
        from quorune.carddb import CardDatabase

        original = json.loads((ROOT / "tests/fixtures/deck-alias-collision-cards.json").read_bytes())["cards"]
        playable, art = original
        another = {
            **art, "oracle_id": "00000000-0000-4891-8060-00000000da03",
            "name": "Boundary Gate // Boundary Artwork",
        }
        for cards in ((playable, art, another), (art, another, playable)):
            with self.subTest(first=cards[0]["layout"]), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                indexed = self.index(root, cards)
                self.assertEqual([], indexed["conflicts"])
                self.assertEqual(playable["oracle_id"], indexed["oracle_by_normalized_name"]["boundary gate"])
                database = root / "cards.sqlite3"
                build_fixture_database(root / "cards.json", database)
                with CardDatabase(database) as db:
                    self.assertEqual(playable["oracle_id"], db.lookup("Boundary Gate", fuzzy=False).oracle_id)

    def test_duplicate_canonical_names_still_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            indexed = self.index(Path(directory), [card('Same Name', 'first'), card('Same Name', 'second')])
            self.assertTrue(indexed['conflicts'])
            self.assertEqual('normalized_name', indexed['conflicts'][0]['kind'])

    def test_equal_priority_face_aliases_still_fail_closed(self):
        first = card('First // Shared', 'first')
        second = card('Second // Shared', 'second')
        for value in (first, second):
            value['card_faces'] = [{'name': value['name'].split(' // ')[0]}, {'name': 'Shared'}]
        with tempfile.TemporaryDirectory() as directory:
            indexed = self.index(Path(directory), [first, second])
            self.assertTrue(indexed['conflicts'])
            self.assertEqual('alias', indexed['conflicts'][0]['kind'])


class CompactCIDependencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("QUORUNE_VERIFY_ASSEMBLED_COMPACT") == "1":
            # The generated job just assembled this exact producer output.
            # Require the source commit, output hashes and current tree fingerprint.
            from scripts.cloud_generated_artifacts import _owner_receipt_inventory
            from scripts.compact_ci_report import _require_current_dependency_report

            # Receipt identity includes upstream outputs resolved through the full manifest.
            receipts = _owner_receipt_inventory(load_manifest(), required=True)
            if "compact-ci-card-dependencies" not in receipts:
                raise GeneratedOwnerCacheError("Missing compact validation receipt")
            cls.current = load_dependency_report(ROOT / COMPACT_CI_REPORT_PATH)
            _require_current_dependency_report(cls.current, root=ROOT)
        else:
            cls.current = build_dependency_report(root=ROOT)

    def temporary(
        self,
        *,
        cards: list[dict[str, object]],
        source: str,
        declarations: list[dict[str, object]] | None = None,
        exclusions: list[dict[str, str]] | None = None,
        extra_fixtures: dict[str, list[dict[str, object]]] | None = None,
    ):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return TemporaryDependencyRepository(
            Path(temporary.name),
            cards=cards,
            source=source,
            declarations=declarations,
            exclusions=exclusions,
            extra_fixtures=extra_fixtures,
        )

    def test_policy_line_endings_preserve_report_identity_and_content_changes_remain_visible(self):
        repository = self.temporary(
            cards=[card("Fixture Card", "00000000-0000-4000-8000-000000000001")],
            source='db.lookup("Fixture Card")\n',
            extra_fixtures={"tests/fixtures/extra.json": [
                card("Additional Card", "00000000-0000-4000-8000-000000000002"),
            ]},
        )
        policies = (
            repository.root / "tests/fixtures/compact-ci-fixtures.json",
            repository.root / "platform/test-shards.json",
        )
        lf_bytes = {path: path.read_bytes().replace(b"\r\n", b"\n") for path in policies}
        for path, content in lf_bytes.items():
            path.write_bytes(content)
        lf_report = repository.report()
        self.assertTrue(lf_report["closed"])
        for path, content in lf_bytes.items():
            path.write_bytes(content.replace(b"\n", b"\r\n"))
        self.assertEqual(lf_report, repository.report())

        manifest = json.loads(policies[0].read_text(encoding="utf-8"))
        manifest["fixtures"].append("tests/fixtures/extra.json")
        policies[0].write_text(json.dumps(manifest) + "\n", encoding="utf-8")
        changed_report = repository.report()
        self.assertTrue(changed_report["closed"])
        self.assertEqual(2, changed_report["card_count"])
        self.assertNotEqual(lf_report["compact_fixture_manifest_fingerprint"],
                            changed_report["compact_fixture_manifest_fingerprint"])

    def test_current_compact_shards_are_closed_with_echo_and_amass_witnesses(self):
        self.assertTrue(self.current["closed"], self.current)
        self.assertEqual([], self.current["dynamic_unresolved_requirements"])
        requirements = {
            row["value"]: row for row in self.current["requirement_provenance"]
        }
        for name in (
            "Karmic Guide",
            "Shah of Naar Isle",
            "Tippy-Toe, Terrific Partner",
        ):
            with self.subTest(name=name):
                self.assertIn(name, requirements)
                self.assertIsNotNone(requirements[name]["resolution"])

    def test_missing_karmic_guide_fails_before_the_echo_shard(self):
        repository = self.temporary(
            cards=[card("Shah of Naar Isle", "00000000-0000-4000-8000-000000000002")],
            source='db.lookup("Karmic Guide")\n',
        )
        report = repository.report()
        self.assertFalse(report["closed"])
        self.assertEqual("Karmic Guide", report["missing_cards"][0]["value"])

    def test_missing_shah_of_naar_isle_fails_before_the_echo_shard(self):
        repository = self.temporary(
            cards=[card("Karmic Guide", "00000000-0000-4000-8000-000000000001")],
            source='db.lookup("Shah of Naar Isle")\n',
        )
        report = repository.report()
        self.assertFalse(report["closed"])
        self.assertEqual("Shah of Naar Isle", report["missing_cards"][0]["value"])

    def test_removed_amass_witness_is_reported(self):
        repository = self.temporary(
            cards=[card("Karmic Guide", "00000000-0000-4000-8000-000000000001")],
            source='db.lookup("Tippy-Toe, Terrific Partner")\n',
        )
        report = repository.report()
        self.assertFalse(report["closed"])
        self.assertEqual(
            "Tippy-Toe, Terrific Partner", report["missing_cards"][0]["value"]
        )

    def test_new_literal_lookup_without_provider_is_reported(self):
        repository = self.temporary(
            cards=[card("Karmic Guide", "00000000-0000-4000-8000-000000000001")],
            source='database.lookup("Unprovided Card")\n',
        )
        report = repository.report()
        self.assertFalse(report["closed"])
        self.assertEqual("Unprovided Card", report["missing_cards"][0]["value"])

    def test_dynamic_lookup_requires_an_exact_declaration(self):
        repository = self.temporary(
            cards=[card("Karmic Guide", "00000000-0000-4000-8000-000000000001")],
            source=(
                "import os\n"
                "class FixtureTests:\n"
                "    def test_dynamic(self):\n"
                "        self.db.lookup(os.environ['CARD'])\n"
            ),
        )
        report = repository.report()
        self.assertFalse(report["closed"])
        self.assertEqual(1, len(report["dynamic_unresolved_requirements"]))

    def test_declared_card_must_resolve(self):
        repository = self.temporary(
            cards=[card("Karmic Guide", "00000000-0000-4000-8000-000000000001")],
            source=(
                "import os\n"
                "class FixtureTests:\n"
                "    def test_dynamic(self):\n"
                "        self.db.lookup(os.environ['CARD'])\n"
            ),
            declarations=[
                {
                    "source": "tests/test_fixture.py",
                    "symbol": "FixtureTests.test_dynamic",
                    "card_names": ["Unprovided Card"],
                    "oracle_ids": [],
                    "deck_files": [],
                    "fixture_files": [],
                    "rationale": "The environment value is the test input.",
                }
            ],
        )
        report = repository.report()
        self.assertFalse(report["closed"])
        self.assertEqual([], report["dynamic_unresolved_requirements"])
        self.assertEqual("Unprovided Card", report["missing_cards"][0]["value"])

    def test_referenced_deck_with_missing_card_is_reported(self):
        repository = self.temporary(
            cards=[card("Karmic Guide", "00000000-0000-4000-8000-000000000001")],
            source=(
                "from pathlib import Path\n"
                "from quorune.deck import DeckLoader\n"
                "ROOT = Path(__file__).resolve().parents[1]\n"
                "DeckLoader(db).load(ROOT / 'examples' / 'fixture.txt')\n"
            ),
        )
        (repository.root / "examples/fixture.txt").write_text(
            "Commander:\n1 Karmic Guide\n\nMainboard:\n1 Missing Deck Card\n",
            encoding="utf-8",
        )
        report = repository.report()
        self.assertFalse(report["closed"])
        self.assertIn("Missing Deck Card", report["missing_deck_entries"][0]["error"])

    def test_conflicting_oracle_identity_is_reported(self):
        oracle_id = "00000000-0000-4000-8000-000000000001"
        repository = self.temporary(
            cards=[card("Karmic Guide", oracle_id)],
            source='db.lookup("Karmic Guide")\n',
            extra_fixtures={
                "tests/fixtures/conflict.json": [card("Different Card", oracle_id)]
            },
        )
        manifest_path = repository.root / "tests/fixtures/compact-ci-fixtures.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["fixtures"].append("tests/fixtures/conflict.json")
        manifest["fixtures"].sort()
        manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")
        report = repository.report()
        self.assertFalse(report["closed"])
        self.assertEqual("oracle_id", report["conflicting_fixture_identities"][0]["kind"])

    def test_full_database_only_module_cannot_remain_in_a_compact_shard(self):
        repository = self.temporary(
            cards=[card("Karmic Guide", "00000000-0000-4000-8000-000000000001")],
            source='db.lookup("Karmic Guide")\n',
            exclusions=[
                {
                    "module": "test_fixture",
                    "reason": "This mutation proves compact assignment fails closed.",
                }
            ],
        )
        report = repository.report()
        self.assertFalse(report["closed"])
        self.assertEqual(
            ["test_fixture"],
            report["full_database_only_modules_assigned_to_compact_shards"],
        )

    def test_required_fixture_must_be_owned_by_the_canonical_manifest(self):
        repository = self.temporary(
            cards=[card("Karmic Guide", "00000000-0000-4000-8000-000000000001")],
            source=(
                "import os\n"
                "class FixtureTests:\n"
                "    def test_dynamic(self):\n"
                "        self.db.lookup(os.environ['CARD'])\n"
            ),
            declarations=[
                {
                    "source": "tests/test_fixture.py",
                    "symbol": "FixtureTests.test_dynamic",
                    "card_names": ["Karmic Guide"],
                    "oracle_ids": [],
                    "deck_files": [],
                    "fixture_files": ["tests/fixtures/orphan.json"],
                    "rationale": "The dynamic witness is owned by the orphan fixture.",
                }
            ],
            extra_fixtures={
                "tests/fixtures/orphan.json": [
                    card("Orphan", "00000000-0000-4000-8000-000000000099")
                ]
            },
        )
        report = repository.report()
        self.assertFalse(report["closed"])
        self.assertEqual(
            "tests/fixtures/orphan.json",
            report["missing_fixture_requirements"][0]["fixture_file"],
        )


class CompactWriterDiagnosticTests(unittest.TestCase):
    def report(self, source, declarations=None):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        return TemporaryDependencyRepository(
            Path(directory),
            cards=[card("Fixture Card", "00000000-0000-4000-8000-000000000001")],
            source=source,
            declarations=declarations,
        ).report()

    def error(self, report):
        self.assertFalse(report["closed"])
        with mock.patch.object(compact_writer, "build_dependency_report", return_value=report) as build:
            with self.assertRaises(ValueError) as raised:
                compact_writer.render()
        build.assert_called_once_with(root=compact_writer.ROOT)
        message = str(raised.exception)
        self.assertTrue(message.startswith(
            "Compact CI card/deck dependency coverage is open; run "
            "scripts/build_test_database.py validate-ci-dependencies for details"
        ))
        return message

    def test_unresolved_sites_are_bounded_and_deterministic(self):
        report = self.report(
            "import os\nclass FixtureTests:\n"
            + "".join(
                f"    def test_dynamic_{i}(self):\n        self.db.lookup(os.environ['PRIVATE_INPUT'])\n"
                for i in range(6)
            )
        )
        message = self.error(report)
        self.assertIn("dynamic=6", message)
        self.assertIn("open_shards=2", message)
        self.assertIn("tests/test_fixture.py:4::FixtureTests.test_dynamic_0", message)
        self.assertEqual(4, message.count("tests/test_fixture.py:"))
        self.assertNotIn("test_dynamic_4", message)
        self.assertNotIn("PRIVATE_INPUT", message)
        self.assertEqual(message, self.error(report))

    def test_missing_and_stale_inputs_show_locations_without_values(self):
        report = self.report('db.lookup("Confidential Card")\n', declarations=[{
            "source": "tests/test_fixture.py", "symbol": "FixtureTests.test_removed",
            "card_names": ["Old Card"], "oracle_ids": [], "deck_files": [],
            "fixture_files": [], "rationale": "Removed test input.",
        }])
        message = self.error(report)
        self.assertIn("stale=1 cards=1", message)
        self.assertIn("tests/test_fixture.py::FixtureTests.test_removed", message)
        self.assertIn("tests/test_fixture.py:1::<module>", message)
        self.assertNotIn("Confidential Card", message)
        self.assertNotIn("Old Card", message)

    def test_free_text_and_unsafe_locations_are_never_printed(self):
        report = self.report('db.lookup("Fixture Card")\n')
        self.assertTrue(report["closed"])
        with mock.patch.object(compact_writer, "build_dependency_report", return_value=report):
            self.assertEqual((dependency_report_bytes(report), report_markdown(report)), compact_writer.render())
        secret = "private-input"
        report.update(
            closed=False,
            dynamic_unresolved_requirements=[
                {"source": f"/home/{secret}/tests/test_x.py", "symbol": "test_x", "line": 3},
                {"source": "tests/test_x.py", "symbol": f"test_x\n{secret}", "line": 4},
                {"source": "tests/test_x.py", "symbol": "x" * 500, "line": 5},
            ],
            discovery_errors=[secret],
            conflicting_fixture_identities=[{"identity": secret}],
            full_database_only_modules_assigned_to_compact_shards=[secret],
            missing_deck_entries=[{"deck_file": secret, "error": secret}],
            missing_fixture_requirements=[{"fixture_file": secret, "error": secret}],
        )
        message = self.error(report)
        self.assertIn("decks=1 fixtures=1 conflicts=1 discovery=1 excluded=1", message)
        self.assertNotIn("sites=", message)
        self.assertNotIn(secret, message)


if __name__ == "__main__":
    unittest.main()
