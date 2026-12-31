"""Focused stdlib-only unit tests for scripts.tooling_io."""

from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.tooling_io import read_json, run_git, sha256_file, write_json


class ToolingIoTests(unittest.TestCase):
    def test_write_and_read_json_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "nested" / "payload.json"
            payload = {"b": 1, "a": "caf\u00e9"}

            write_json(target, payload, indent=2, sort_keys=True, trailing_newline=True)

            text = target.read_text(encoding="utf-8")
            self.assertEqual(text, '{\n  "a": "caf\\u00e9",\n  "b": 1\n}\n')
            self.assertEqual(read_json(target), payload)

    def test_write_json_atomic_and_no_trailing_newline(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "atomic.json"
            write_json(
                target,
                {"z": 1, "a": 2},
                indent=2,
                sort_keys=False,
                atomic=True,
                trailing_newline=False,
                ensure_ascii=False,
            )

            text = target.read_text(encoding="utf-8")
            self.assertEqual(text, '{\n  "z": 1,\n  "a": 2\n}')
            self.assertEqual(list(Path(tmpdir).iterdir()), [target])

    def test_sha256_file_matches_hashlib(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "sample.bin"
            data = b"null-priority-tooling-io" * 10
            target.write_bytes(data)

            self.assertEqual(sha256_file(target), hashlib.sha256(data).hexdigest())

    def test_run_git_text_strip_and_check_false(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            version = run_git(root, "--version", text=True, strip=True)
            self.assertTrue(version.startswith("git version "))

            failed = run_git(
                root,
                "rev-parse",
                "--verify",
                "HEAD",
                check=False,
                return_result=True,
                text=True,
            )
            self.assertIsInstance(failed, subprocess.CompletedProcess)
            self.assertNotEqual(failed.returncode, 0)

    def test_run_git_max_stdout_bytes_with_input_bytes_and_return_result(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            blob = b"hello tooling_io\n"
            result = run_git(
                root,
                "hash-object",
                "--stdin",
                input_bytes=blob,
                max_stdout_bytes=1024,
                return_result=True,
                text=True,
            )
            self.assertIsInstance(result, subprocess.CompletedProcess)
            self.assertEqual(result.returncode, 0)
            expected = hashlib.sha1(
                f"blob {len(blob)}\0".encode("ascii") + blob
            ).hexdigest()
            self.assertEqual(result.stdout.strip(), expected)

            with self.assertRaises(ValueError):
                run_git(
                    root,
                    "hash-object",
                    "--stdin",
                    input_bytes=blob,
                    max_stdout_bytes=8,
                )


if __name__ == "__main__":
    unittest.main()
