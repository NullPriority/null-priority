"""Unit tests for scripts/validate_mechanic_ownership.py."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import validate_mechanic_ownership as validator  # noqa: E402


def _write_minimal_repo(root: Path, index_data: dict, files: dict[str, str] | None = None) -> None:
    (root / "platform").mkdir(parents=True, exist_ok=True)
    (root / "platform" / "mechanic-ownership.json").write_text(
        json.dumps(index_data, indent=2),
        encoding="utf-8",
    )
    for rel, content in (files or {}).items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _base_index(modules: list[dict]) -> dict:
    return {
        "schema_version": 2,
        "kind": "mechanic_ownership_index",
        "base_commit": "06e77beaed88b8b6496af16bbb7a4a1a0233da24",
        "authoritative_source_note": "Contributor metadata only; never used as runtime dispatch.",
        "retired_count": len(modules),
        "modules": modules,
    }


def _sample_module(**overrides: object) -> dict:
    base: dict = {
        "retired_source": "rust/lowering/src/lowering/w9_sample.rs",
        "disposition": "single-duty candidate",
        "actual_homes": ["rust/lowering/src/lowering/sample/home.rs"],
        "subdomain": "lowering.sample",
        "mechanism": "Sample mechanic lowering",
        "current_path": "rust/lowering/src/lowering/sample/home.rs",
        "current_symbols": ["lower_sample"],
        "ownership": {
            "schema": None,
            "lowering": "rust/lowering/src/lowering/sample/home.rs",
            "admission": None,
            "execution": None,
        },
        "test_selector": "cargo test -p null-priority-lowering --lib sample",
        "permitted_dependencies": ["lowering"],
        "review_status": "migrated_verified_refactor",
    }
    base.update(overrides)
    return base


class TestMechanicOwnershipValidator(unittest.TestCase):
    def test_real_repo_passes(self) -> None:
        errors, stats = validator.validate_repo(REPO_ROOT)
        self.assertEqual(errors, [], msg="\n".join(errors))
        self.assertEqual(stats["modules"], 93)
        self.assertGreater(stats["verified_symbols"], 0)

    def test_extract_rust_symbols_handles_const_fn(self) -> None:
        src = (
            "pub(crate) const fn is_binding_admitted_for_frame() -> bool { true }\n"
            "pub const fn merge_untap_policies() -> u8 { 0 }\n"
            "const CATALOG_HANDLER_ID: &str = \"x\";\n"
            "pub async fn fetch_thing() {}\n"
        )
        syms = validator.extract_rust_symbols(src)
        self.assertIn("is_binding_admitted_for_frame", syms)
        self.assertIn("merge_untap_policies", syms)
        self.assertIn("CATALOG_HANDLER_ID", syms)
        self.assertIn("fetch_thing", syms)
        self.assertNotIn("fn", syms)

    def test_dead_path_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mod = _sample_module(
                actual_homes=["rust/lowering/src/lowering/sample/missing.rs"],
                current_path="rust/lowering/src/lowering/sample/missing.rs",
                ownership={
                    "schema": None,
                    "lowering": "rust/lowering/src/lowering/sample/missing.rs",
                    "admission": None,
                    "execution": None,
                },
            )
            _write_minimal_repo(root, _base_index([mod]))
            errors, _ = validator.validate_repo(root)
            self.assertTrue(any("dead path" in e or "dead current_path" in e for e in errors), errors)

    def test_missing_symbol_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mod = _sample_module(current_symbols=["does_not_exist"])
            _write_minimal_repo(
                root,
                _base_index([mod]),
                {"rust/lowering/src/lowering/sample/home.rs": "pub fn lower_sample() {}\n"},
            )
            errors, _ = validator.validate_repo(root)
            self.assertTrue(any("missing symbol" in e for e in errors), errors)

    def test_empty_source_file_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mod = _sample_module(current_symbols=["lower_sample"])
            _write_minimal_repo(
                root,
                _base_index([mod]),
                {"rust/lowering/src/lowering/sample/home.rs": ""},
            )
            errors, _ = validator.validate_repo(root)
            self.assertTrue(
                any("missing symbol" in e and "lower_sample" in e for e in errors),
                errors,
            )

    def test_symbol_assigned_to_wrong_primary_owner_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mod = _sample_module(
                actual_homes=[
                    "rust/lowering/src/lowering/sample/home.rs",
                    "rust/lowering/src/lowering/sample/other.rs",
                ],
                current_path="rust/lowering/src/lowering/sample/home.rs",
                current_symbols=["only_in_other"],
            )
            _write_minimal_repo(
                root,
                _base_index([mod]),
                {
                    "rust/lowering/src/lowering/sample/home.rs": "pub fn lower_sample() {}\n",
                    "rust/lowering/src/lowering/sample/other.rs": "pub fn only_in_other() {}\n",
                },
            )
            errors, _ = validator.validate_repo(root)
            self.assertTrue(
                any("not defined in primary owner" in e and "only_in_other" in e for e in errors),
                errors,
            )

    def test_duplicate_owner_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mod_a = _sample_module(retired_source="rust/lowering/src/lowering/w9_a.rs")
            mod_b = _sample_module(retired_source="rust/lowering/src/lowering/w9_b.rs")
            _write_minimal_repo(
                root,
                _base_index([mod_a, mod_b]),
                {"rust/lowering/src/lowering/sample/home.rs": "pub fn lower_sample() {}\n"},
            )
            errors, _ = validator.validate_repo(root)
            self.assertTrue(any("duplicate owner" in e for e in errors), errors)
            self.assertTrue(any("duplicate primary owner" in e for e in errors), errors)

    def test_numbered_w9_new_module_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mod = _sample_module()
            _write_minimal_repo(
                root,
                _base_index([mod]),
                {
                    "rust/lowering/src/lowering/sample/home.rs": "pub fn lower_sample() {}\n",
                    "rust/lowering/src/lowering/w9_new.rs": "pub fn nope() {}\n",
                },
            )
            errors, _ = validator.validate_repo(root)
            self.assertTrue(any("w9_new.rs" in e for e in errors), errors)

    def test_non_test_owner_with_only_cfg_test_symbols_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mod = _sample_module(current_symbols=["lower_sample"])
            test_only_src = (
                "#[cfg(test)]\n"
                "mod tests {\n"
                "    const HELPER: u32 = 1;\n"
                "    pub fn lower_sample() {}\n"
                "}\n"
            )
            _write_minimal_repo(
                root,
                _base_index([mod]),
                {"rust/lowering/src/lowering/sample/home.rs": test_only_src},
            )
            prod_syms = validator.extract_rust_symbols(test_only_src, include_tests=False)
            self.assertEqual(prod_syms, set())
            errors, _ = validator.validate_repo(root)
            self.assertTrue(
                any("production symbol" in e and "home.rs" in e for e in errors),
                errors,
            )

    def test_forbidden_keys_and_private_paths_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mod = _sample_module()
            data = _base_index([mod])
            data["cards_total"] = 12345
            data["evidence"] = "artifacts/native-1230/private.json"
            _write_minimal_repo(
                root,
                data,
                {"rust/lowering/src/lowering/sample/home.rs": "pub fn lower_sample() {}\n"},
            )
            errors, _ = validator.validate_repo(root)
            self.assertTrue(any("cards_total" in e for e in errors), errors)
            self.assertTrue(any("artifacts/native-1230" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
