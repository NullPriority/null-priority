"""Native cache contracts, with a tiny Cargo regression when Rust 1.101 is installed."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from rust.migration import build_native as native


ROOT = Path(__file__).resolve().parents[2]
PROFILE_HELPER = ROOT / ".agents/skills/native-migration/scripts/prepare_game_profiles.py"


def load_profiles():
    spec = importlib.util.spec_from_file_location("native_build_test_profiles", PROFILE_HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NativeBuildTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name).resolve()
        self.repo = self.workspace(self.directory / "repo")
        self.output = self.directory / "output"
        self.commands = []
        self.addCleanup(patch.stopall)
        patch.dict(os.environ, {}, clear=True).start()

    def workspace(self, root):
        root.mkdir()
        (root / "Cargo.toml").write_text(
            '[workspace]\nresolver = "3"\n'
            'members = ["rust/python", "rust/rules-runtime", "rust/mana", "rust/lowering", "rust/unrelated", "rust/game-api", "rust/native-cli", "rust/ai"]\n'
            '[workspace.dependencies]\n'
            'engine = { package = "np-rules-native", path = "rust/rules-runtime" }\n'
            'mana = { package = "np-mana", path = "rust/mana" }\n', encoding="utf-8",
        )
        (root / "Cargo.lock").write_text("version = 4\n", encoding="utf-8")
        self.crate(root, "python", '[dependencies]\nengine.workspace = true\n')
        self.crate(root, "rules-runtime", '[dependencies]\nmana.workspace = true\n')
        self.crate(root, "native-cli", '[dependencies]\nengine.workspace = true\n')
        self.crate(root, "ai", '[dependencies]\nengine.workspace = true\n')
        self.crate(root, "mana")
        self.crate(root, "lowering", '[dependencies]\nengine.workspace = true\n')
        self.crate(root, "unrelated")
        self.crate(root, "game-api", '[dependencies]\nengine.workspace = true\n')
        helper = root / "rust/migration/build_native.py"
        helper.parent.mkdir()
        shutil.copyfile(native.__file__, helper)
        return root

    def crate(self, root, name, dependencies=""):
        directory = root / "rust" / name
        (directory / "src").mkdir(parents=True)
        package = {"python": "np-python", "rules-runtime": "np-rules-native",
                   "mana": "np-mana", "lowering": "np-lowering",
                   "native-cli": "np-native-cli", "ai": "np-ai"}.get(name, name)
        (directory / "Cargo.toml").write_text(
            f'[package]\nname = "{package}"\nversion = "0.1.0"\n' + dependencies,
            encoding="utf-8",
        )
        (directory / "src/lib.rs").write_text("pub fn value() -> u8 { 1 }\n", encoding="utf-8")
        return directory

    def input_digests(self):
        return native.source_digests(self.repo, self.repo / "rust/python")

    def fake_build(self, command, *, cwd, check, env):
        self.commands.append((command, env))
        if command[1] == "clean":
            return
        target = Path(command[command.index("--target-dir") + 1])
        profile = "release" if "--release" in command else "debug"
        library = (native.standalone_binary_name(command[command.index("--bin") + 1])
                   if "--bin" in command else native.native_library_names()[0])
        if "--target" in command:
            target /= command[command.index("--target") + 1]
        path = target / profile / library
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(json.dumps(native.source_digests(cwd, cwd / "rust/python"), sort_keys=True).encode())

    def mock_compiler(self):
        patch.object(native.shutil, "which", return_value="test-cargo").start()
        patch.object(native, "command_output", return_value="cargo test-toolchain").start()
        patch.object(native, "git_head", return_value="a" * 40).start()
        patch.object(native, "git_tree", return_value="b" * 40).start()
        patch.object(native, "host_target_triple", return_value="test-host").start()
        patch.object(native.subprocess, "run", side_effect=self.fake_build).start()

    def build_adapter(self, repo=None, *, native_game=True):
        return native.native_build(repo or self.repo, self.output, True, native_game=native_game)

    def test_closure_includes_renamed_inherited_and_transitive_dependencies(self):
        files = self.input_digests()
        self.assertIn("rust/rules-runtime/src/lib.rs", files)
        self.assertIn("rust/mana/src/lib.rs", files)
        self.assertIn("rust/mana/Cargo.toml", files)
        self.assertFalse(any("unrelated" in name for name in files))
        before = files.copy()
        path = self.repo / "rust/mana/src/lib.rs"
        stamp = path.stat()
        path.write_text("pub fn value() -> u8 { 2 }\n", encoding="utf-8")
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.assertNotEqual(self.input_digests(), before)
        extra = path.with_name("new.rs")
        extra.write_text("// new dependency input\n", encoding="utf-8")
        with_extra = self.input_digests()
        self.assertIn("rust/mana/src/new.rs", with_extra)
        extra.unlink()
        self.assertNotEqual(self.input_digests(), with_extra)

    def test_optional_target_build_dev_and_patch_paths_are_included(self):
        for name in ("optional", "windows", "generator", "test-support", "patched"):
            self.crate(self.repo, name)
        manifest = self.repo / "rust/mana/Cargo.toml"
        manifest.write_text(manifest.read_text(encoding="utf-8") +
            '[dependencies]\noptional = { path = "../optional", optional = true }\n'
            '[target.\'cfg(windows)\'.dependencies]\nwindows = { path = "../windows" }\n'
            '[build-dependencies]\ngenerator = { path = "../generator" }\n'
            '[dev-dependencies]\ntest-support = { path = "../test-support" }\n', encoding="utf-8")
        root = self.repo / "Cargo.toml"
        root.write_text(root.read_text(encoding="utf-8") +
            '[patch.crates-io]\npatched = { path = "rust/patched" }\n', encoding="utf-8")
        files = self.input_digests()
        for name in ("optional", "windows", "generator", "test-support", "patched"):
            self.assertIn(f"rust/{name}/src/lib.rs", files)

    def test_missing_or_external_dependency_fails_closed(self):
        manifest = self.repo / "rust/mana/Cargo.toml"
        manifest.unlink()
        with self.assertRaises(FileNotFoundError):
            self.input_digests()
        manifest.write_text('[dependencies]\noutside = { path = "../../../outside" }\n', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "external native input"):
            self.input_digests()

    def test_redirected_source_is_rejected(self):
        path = self.repo / "rust/mana/src/lib.rs"
        path.unlink()
        try:
            path.symlink_to(self.repo / "rust/python/src/lib.rs")
        except OSError as error:
            self.skipTest(f"symlink unavailable: {error}")
        with self.assertRaisesRegex(ValueError, "redirected"):
            self.input_digests()

    def test_changed_dependency_reuses_cargo_cache_but_not_installed_receipt(self):
        self.mock_compiler()
        first = self.build_adapter()
        first_bytes = Path(first["library"]).read_bytes()
        (self.repo / "rust/mana/src/lib.rs").write_text("pub fn changed() {}\n", encoding="utf-8")
        second = self.build_adapter()
        self.assertEqual(first["cargo_target_dir"], second["cargo_target_dir"])
        self.assertNotEqual(first["build_input_sha256"], second["build_input_sha256"])
        self.assertNotEqual(first["binary_sha256"], second["binary_sha256"])
        self.assertEqual(Path(first["library"]).read_bytes(), first_bytes)
        self.assertTrue(Path(first["receipt_path"]).is_file())
        self.assertTrue(Path(second["receipt_path"]).is_file())

    def test_preserved_mtime_refreshes_only_the_changed_local_package(self):
        self.mock_compiler()
        first = self.build_adapter()
        path = self.repo / "rust/mana/src/lib.rs"
        stamp = path.stat()
        path.write_text("pub fn value() -> u8 { 2 }\n", encoding="utf-8")
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        second = self.build_adapter()
        clean, = [command for command, _ in self.commands if command[1] == "clean"]
        self.assertEqual(clean[-2:], ["--package", "np-mana"])
        self.assertIn("--offline", clean)
        self.assertNotIn("--workspace", clean)
        self.assertEqual(first["cargo_target_dir"], second["cargo_target_dir"])
        self.assertEqual(path.stat().st_mtime_ns, stamp.st_mtime_ns)
        witness, = Path(second["cargo_target_dir"]).glob("native-inputs-*.json")
        self.assertEqual(json.loads(witness.read_text(encoding="utf-8"))["sources"], self.input_digests())

    def test_populated_explicit_target_gets_one_local_refresh_then_reuses(self):
        self.mock_compiler()
        target = self.directory / "caller-target"
        (target / "release").mkdir(parents=True)
        sentinel = target / "release/other-package-cache"
        sentinel.write_text("keep", encoding="utf-8")
        with patch.dict(os.environ, {"CARGO_TARGET_DIR": str(target)}):
            first = self.build_adapter()
            second = self.build_adapter()
        clean, = [command for command, _ in self.commands if command[1] == "clean"]
        packages = {clean[index + 1] for index, arg in enumerate(clean) if arg == "--package"}
        self.assertEqual(packages, {"np-python", "np-rules-native", "np-mana"})
        self.assertEqual(first["cargo_target_dir"], str(target))
        self.assertEqual(first["binary_sha256"], second["binary_sha256"])
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep")

    def test_explicit_target_selection_switch_does_not_resurrect_old_witness(self):
        self.mock_compiler()
        target = self.directory / "caller-target"
        with patch.dict(os.environ, {"CARGO_TARGET_DIR": str(target)}):
            self.build_adapter(native_game=True)
            self.build_adapter(native_game=False)
            self.build_adapter(native_game=True)
        self.assertEqual(len([command for command, _ in self.commands if command[1] == "clean"]), 2)
        self.assertEqual(len(list(target.glob("native-inputs-*.json"))), 1)

    def test_smaller_binary_selection_does_not_treat_unused_sources_as_deleted(self):
        self.mock_compiler()
        native.standalone_build(self.repo, self.output)
        native.standalone_build(self.repo, self.output, bins=("np_native",))
        self.assertFalse(any(command[1] == "clean" for command, _ in self.commands))

    def test_helper_target_lock_rejects_overlap_and_releases_after_error(self):
        target = native.native_target(self.output, "a" * 64)
        with self.assertRaisesRegex(ValueError, "Another native helper"):
            with native.locked_native_target(target):
                with native.locked_native_target(target):
                    self.fail("Overlapping helpers must not clean each other's artifacts")
        with native.locked_native_target(target):
            pass

    def test_newer_unused_input_keeps_normal_cargo_freshness(self):
        self.mock_compiler()
        first = self.build_adapter()
        target = Path(first["cargo_target_dir"])
        witness, = target.glob("native-inputs-*.json")
        validated = json.loads(witness.read_text(encoding="utf-8"))["validated_at_ns"]
        unused = self.repo / "rust/mana/src/unused.rs"
        unused.write_text("// conservatively hashed but not a compiled module\n", encoding="utf-8")
        os.utime(unused, ns=(validated + 1_000_000_000, validated + 1_000_000_000))
        self.build_adapter()
        self.assertFalse(any(command[1] == "clean" for command, _ in self.commands))

    def test_failed_build_invalidates_witness_without_publishing_a_receipt(self):
        self.mock_compiler()
        first = self.build_adapter()
        target = Path(first["cargo_target_dir"])
        receipts = set(self.output.rglob("receipt-*.json"))
        with patch.object(native.subprocess, "run", side_effect=subprocess.CalledProcessError(1, ["cargo", "build"])):
            with self.assertRaises(subprocess.CalledProcessError):
                self.build_adapter()
        self.assertFalse(list(target.glob("native-inputs-*.json")))
        self.assertEqual(set(self.output.rglob("receipt-*.json")), receipts)
        self.assertEqual(list(target.glob(".native-inputs-*.tmp")), [])

    def test_default_cache_isolates_worktrees_and_features(self):
        self.mock_compiler()
        first = self.build_adapter()
        other = self.build_adapter(self.workspace(self.directory / "second-worktree"))
        stock = self.build_adapter(native_game=False)
        self.assertEqual(len({first["cargo_target_dir"], other["cargo_target_dir"], stock["cargo_target_dir"]}), 3)

    def test_changed_inputs_during_compile_do_not_get_a_receipt(self):
        self.mock_compiler()

        def changing_build(*args, **kwargs):
            self.fake_build(*args, **kwargs)
            (self.repo / "rust/mana/src/lib.rs").write_text("// concurrent edit\n", encoding="utf-8")

        with patch.object(native.subprocess, "run", side_effect=changing_build):
            with self.assertRaisesRegex(ValueError, "sources or their Git head changed"):
                self.build_adapter()
        self.assertFalse((self.output / "modules").exists())
        self.assertFalse(list(self.output.rglob("native-inputs-*.json")))

    def test_explicit_target_override_is_preserved(self):
        target = self.directory / "explicit-target"
        with patch.dict(os.environ, {"CARGO_TARGET_DIR": str(target)}):
            self.assertEqual(native.native_target(self.output, "a" * 64), target)

    def test_cache_lane_marker_mismatch_is_rejected(self):
        target = native.native_target(self.output, "a" * 64)
        (target / "native-build-lane").write_text("different", encoding="ascii")
        with self.assertRaisesRegex(ValueError, "lane identity mismatch"):
            native.native_target(self.output, "a" * 64)

    def test_debug_build_uses_profile_incremental_default_and_strips_python(self):
        self.mock_compiler()
        with patch.dict(os.environ, {"PYTHONPATH": "unused", "PYO3_PYTHON": "unused"}):
            receipt = native.standalone_build(self.repo, self.output, bins=("np_native",), release=False)
        command, env = self.commands[-1]
        self.assertNotIn("--release", command)
        self.assertNotIn("CARGO_INCREMENTAL", env)
        self.assertNotIn("PYTHONPATH", env)
        self.assertNotIn("PYO3_PYTHON", env)
        self.assertIsNone(receipt["cargo_incremental"])
        with patch.dict(os.environ, {"CARGO_INCREMENTAL": "1"}):
            self.assertEqual(native.cargo_build_env(standalone=True)["CARGO_INCREMENTAL"], "1")
        with patch.dict(os.environ, {"CARGO_INCREMENTAL": "0"}):
            self.assertEqual(native.cargo_build_env()["CARGO_INCREMENTAL"], "0")

    def test_profile_sources_use_the_same_dependency_closure(self):
        tests = self.repo / "rust/mana/tests"
        tests.mkdir()
        (tests / "regression.rs").write_text("// dependency regression\n", encoding="utf-8")
        files = load_profiles().cargo_sources(self.repo)
        self.assertIn(self.repo / "rust/mana/src/lib.rs", files)
        self.assertIn(tests / "regression.rs", files)

    def test_adapter_verifier_accepts_current_feature_and_source_contract(self):
        self.mock_compiler()
        built = self.build_adapter()
        profiles = load_profiles()
        evidence = self.directory / "evidence"
        evidence.mkdir()
        prepared = {"source_commit": "a" * 40, "stock_extension": {"path": str(self.directory / "stock.so")}}

        def stage(repo, output, label, command, env):
            (output / f"{label}.log").write_text("verified test fixture\n", encoding="utf-8")
            return 0

        with patch.object(profiles, "run_stage", side_effect=stage):
            report = profiles.run_adapter(self.repo, evidence, {}, Path(built["receipt_path"]), prepared)
            self.assertEqual(report["returncode"], 0)
            (self.repo / "rust/mana/src/lib.rs").write_text("// changed after build\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "inputs differ"):
                profiles.run_adapter(self.repo, evidence, {}, Path(built["receipt_path"]), prepared)

    def test_ci_dirty_guard_includes_extracted_dependency(self):
        from scripts import ci_native

        with patch.object(ci_native, "ROOT", self.repo), \
                patch.object(ci_native.sys, "platform", "linux"), \
                patch.object(ci_native.platform, "machine", return_value="x86_64"), \
                patch.object(ci_native, "run_git", return_value="source" * 8) as run_git, \
                patch.object(ci_native.subprocess, "check_output", return_value="test toolchain"):
            ci_native.identity()
        guard = run_git.call_args_list[0].args
        self.assertEqual(guard[1:4], ("diff", "--quiet", "HEAD"))
        self.assertIn("rust/mana", guard)
        self.assertIn("rust/rules-runtime", guard)
        self.assertIn("rust/python", guard)


class RealCargoFreshnessTests(unittest.TestCase):
    """Small local crates only; no engine compilation or registry downloads."""

    def test_restored_mtime_cannot_relabel_a_stale_binary(self):
        cargo = shutil.which("cargo")
        rustup = shutil.which("rustup")
        if not cargo or not rustup or not shutil.which("git"):
            self.skipTest("Cargo, rustup and Git are required for the tiny compiler regression")
        installed = subprocess.check_output([rustup, "toolchain", "list"], text=True)
        if not any(line.startswith("1.101.0") for line in installed.splitlines()):
            self.skipTest("Rust 1.101.0 is not installed; this test never installs a toolchain")
        with tempfile.TemporaryDirectory() as raw:
            directory = Path(raw).resolve()
            repo = directory / "repo"
            repo.mkdir()
            (repo / "Cargo.toml").write_text(
                '[workspace]\nresolver = "3"\n'
                'members = ["rust/rules-runtime", "rust/native-cli", "rust/mana", "rust/unrelated"]\n'
                '[workspace.dependencies]\nnp-mana = { path = "rust/mana" }\n'
                '[profile.release]\nopt-level = 0\n', encoding="utf-8")
            (repo / "rust-toolchain.toml").write_text(
                '[toolchain]\nchannel = "1.101.0"\nprofile = "minimal"\n', encoding="utf-8")
            for name, package, source, extra in (
                ("native-cli", "np-native-cli", 'fn main() { println!("{}", np_mana::value()); }\n',
                 '[features]\nnative-game = []\n[dependencies]\nnp-mana.workspace = true\n'
                 '[[bin]]\nname = "np_native"\npath = "src/main.rs"\n'),
                ("rules-runtime", "np-rules-native", "pub fn runtime() {}\n", ""),
                ("mana", "np-mana", "pub fn value() -> u8 { 1 }\n", ""),
                ("unrelated", "unrelated", "pub fn unrelated() {}\n", ""),
            ):
                root = repo / "rust" / name
                (root / "src").mkdir(parents=True)
                (root / "Cargo.toml").write_text(
                    f'[package]\nname = "{package}"\nversion = "0.1.0"\nedition = "2024"\n' + extra,
                    encoding="utf-8")
                (root / "src" / ("main.rs" if name == "native-cli" else "lib.rs")).write_text(source, encoding="utf-8")
            for command in (
                [cargo, "generate-lockfile", "--offline"],
                ["git", "init", "-q"],
                ["git", "add", "."],
                ["git", "-c", "user.name=Native cache test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "Tiny local fixture"],
            ):
                subprocess.run(command, cwd=repo, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            target = directory / "caller-target"
            subprocess.run(
                [cargo, "build", "--release", "--offline", "--locked", "-p", "unrelated",
                 "--target-dir", str(target)], cwd=repo, check=True,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            unrelated = target / "release/libunrelated.rlib"
            unrelated_stat = unrelated.stat()
            commands = []
            actual_run = subprocess.run

            def recorded_run(command, *args, **kwargs):
                commands.append(command)
                kwargs.setdefault("stdout", subprocess.PIPE)
                kwargs.setdefault("stderr", subprocess.PIPE)
                return actual_run(command, *args, **kwargs)

            with patch.dict(os.environ, {"CARGO_TARGET_DIR": str(target)}), \
                    patch.object(native.subprocess, "run", side_effect=recorded_run):
                first = native.standalone_build(repo, directory / "out", bins=("np_native",))
                built_binary = target / "release" / native.standalone_binary_name("np_native")
                first_value = subprocess.check_output([first["binary"]], text=True).strip()
                self.assertEqual(native.digest(built_binary), first["binary_sha256"])
                if os.name != "nt":
                    self.assertEqual(stat.S_IMODE(Path(first["binary"]).stat().st_mode),
                                     stat.S_IMODE(built_binary.stat().st_mode))
                unchanged = native.standalone_build(repo, directory / "out", bins=("np_native",))
                self.assertEqual(first["binary_sha256"], unchanged["binary_sha256"])
                source = repo / "rust/mana/src/lib.rs"
                stamp = source.stat()
                source.write_text("pub fn value() -> u8 { 2 }\n", encoding="utf-8")
                os.utime(source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
                second = native.standalone_build(repo, directory / "out", bins=("np_native",))
                self.assertEqual(native.digest(built_binary), second["binary_sha256"])
            cleans = [command for command in commands if len(command) > 1 and command[1] == "clean"]
            self.assertEqual(len(cleans), 2)  # one initial refresh, one old-mtime dependency refresh
            self.assertEqual(cleans[-1][-2:], ["--package", "np-mana"])
            self.assertEqual(first_value, "1")
            self.assertEqual(subprocess.check_output([second["binary"]], text=True).strip(), "2")
            self.assertEqual(native.digest(Path(first["binary"])), first["binary_sha256"])
            self.assertEqual(source.stat().st_mtime_ns, stamp.st_mtime_ns)
            self.assertEqual(unrelated.stat().st_mtime_ns, unrelated_stat.st_mtime_ns)
            self.assertEqual(first["cargo_target_dir"], str(target))


if __name__ == "__main__":
    unittest.main()
