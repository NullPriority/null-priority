"""Stdlib-only coverage of the opt-in discovery boundary."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import discovery as cache


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.private = Path(tmp.name).resolve()
        self.repo = self.private / "repo"
        self.artifact = self.private / "verified.json"
        self.pins = dict(commit="1" * 40, tree="2" * 40, artifact=self.artifact)
        self.test = self.repo / "tests/test_sample.py"
        self.write("tests/test_sample.py", b"class Demo:\r\n    async def test_right(self): pass\r\n")
        for rel in cache.ANALYZERS:
            self.write(rel, b"# reviewed\n")
        self.refresh()
        self.git = self.enterContext(patch.object(cache, "_git", side_effect=self.git_bytes))
        self.owner = self.enterContext(patch.object(cache, "_discover", side_effect=self.discover))
        self.expected = {"test_right": "tests.test_sample.Demo.test_right"}

    def write(self, rel, data):
        path = self.repo / rel
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
        return path

    def refresh(self):
        self.tracked = b"".join(
            f"100644 blob {cache._blob(p.read_bytes())}\t{p.relative_to(self.repo).as_posix()}\0".encode()
            for p in self.repo.rglob("*.py")
        )

    def git_bytes(self, root, command, *args):
        self.assertEqual(self.repo, root)
        return {
            "ls-tree": self.tracked,
            "rev-parse": f"{self.repo}\n{'1' * 40}\n{'2' * 40}\n".encode(),
            "status": b"",
        }[command]

    def discover(self, root, frozen):
        self.assertEqual(root, self.repo)
        self.assertFalse(frozen.is_relative_to(root))
        self.assertEqual((frozen / "tests/test_sample.py").read_bytes(), self.test.read_bytes())
        return self.expected.copy()

    def publish(self):
        receipt = cache.prepare(self.repo, **self.pins)
        self.assertEqual(receipt["path"], str(self.artifact))
        return dict(self.pins, sha256=receipt["sha256"])

    def test_independent_pinned_read_without_rerunning_owner(self):
        pins = self.publish()
        cache.verified_tests(self.repo, **pins).clear()
        self.assertEqual(cache.verified_tests(self.repo, **pins), self.expected)
        self.owner.assert_called_once()

    def test_existing_destination_is_immutable(self):
        pins = self.publish()
        with self.assertRaises(cache.DiscoveryError):
            self.publish()
        self.assertEqual(cache.verified_tests(self.repo, **pins), self.expected)

    def test_reject_missing_tampered_or_unpinned_bytes_without_rebuild(self):
        pins = self.publish()
        with self.assertRaises(cache.DiscoveryError):
            cache.verified_tests(self.repo, **dict(pins, sha256=""))
        self.artifact.write_bytes(self.artifact.read_bytes() + b" ")
        with self.assertRaisesRegex(cache.DiscoveryError, "digest"):
            cache.verified_tests(self.repo, **pins)
        self.artifact.unlink()
        with self.assertRaises(FileNotFoundError):
            cache.verified_tests(self.repo, **pins)
        self.owner.assert_called_once()

    def test_duplicate_names_and_malformed_payload_are_rejected(self):
        pins = self.publish()
        body = json.loads(self.artifact.read_bytes())
        body["entries"] *= 2
        for data in (cache._raw(body), b'{"entries":[],"entries":[],"key":{}}'):
            self.artifact.write_bytes(data)
            with self.assertRaises(cache.DiscoveryError):
                cache.verified_tests(self.repo, **dict(pins, sha256=cache._sha(data)))

    def test_same_size_and_timestamp_cannot_hide_edit(self):
        pins = self.publish()
        old = self.test.stat()
        self.test.write_bytes(self.test.read_bytes().replace(b"right", b"wrong"))
        os.utime(self.test, ns=(old.st_atime_ns, old.st_mtime_ns))
        with self.assertRaisesRegex(cache.DiscoveryError, "Bytes differ"):
            cache.verified_tests(self.repo, **pins)

    def test_added_removed_or_renamed_test_never_reuses(self):
        pins = self.publish()
        added = self.write("tests/test_added.py", b"def test_right(): pass")
        with self.assertRaises(cache.DiscoveryError):
            cache.verified_tests(self.repo, **pins)
        added.unlink()
        other = self.test.rename(self.test.with_name("test_renamed.py"))
        with self.assertRaises(cache.DiscoveryError):
            cache.verified_tests(self.repo, **pins)
        other.unlink()
        with self.assertRaises(cache.DiscoveryError):
            cache.verified_tests(self.repo, **pins)

    def test_analyzer_runtime_and_revision_bindings(self):
        pins = self.publish()
        for key in ("commit", "tree"):
            with self.assertRaises(cache.DiscoveryError):
                cache.verified_tests(self.repo, **dict(pins, **{key: "3" * 40}))
        runtime = cache._runtime()
        for key in ("magic", "cache_tag", "version", "utility", "ast"):
            with patch.object(cache, "_runtime", return_value={**runtime, key: "different"}):
                with self.assertRaisesRegex(cache.DiscoveryError, "Stale"):
                    cache.verified_tests(self.repo, **pins)
        for rel in cache.ANALYZERS:
            self.write(rel, b"# modified\n")
            with self.assertRaises(cache.DiscoveryError):
                cache.verified_tests(self.repo, **pins)
            self.write(rel, b"# reviewed\n")

    def test_dirty_or_redirected_source_is_rejected(self):
        self.git.side_effect = lambda root, command, *args: (
            b" M tests/test_sample.py" if command == "status" else self.git_bytes(root, command, *args)
        )
        with self.assertRaises(cache.DiscoveryError):
            self.publish()
        self.owner.assert_not_called()
        self.git.side_effect = self.git_bytes
        with self.assertRaises(cache.DiscoveryError):
            cache.prepare(self.repo, **dict(self.pins, artifact=self.repo / "artifact.json"))
        self.owner.assert_not_called()

    def test_parent_or_private_source_drift_prevents_publication(self):
        def change(root, frozen):
            self.test.write_bytes(b"def test_bad(: pass")
            return self.expected

        self.owner.side_effect = change
        old = self.test.read_bytes()
        with self.assertRaises(cache.DiscoveryError):
            self.publish()
        self.test.write_bytes(old)

        def modify_private(root, frozen):
            (frozen / "tests/test_sample.py").write_text("pass", encoding="utf-8")
            return self.expected

        self.owner.side_effect = modify_private
        with self.assertRaisesRegex(cache.DiscoveryError, "Private snapshot"):
            self.publish()
        self.assertFalse(self.artifact.exists())

    def test_owner_failure_never_publishes(self):
        for error in (SyntaxError("invalid test"), ValueError("duplicate test")):
            self.owner.side_effect = error
            with self.assertRaises(type(error)):
                self.publish()
            self.assertFalse(self.artifact.exists())

    def test_read_drift_and_concurrent_publisher(self):
        pins = self.publish()
        original = cache._rows

        def drift(entries):
            self.test.write_bytes(b"pass")
            return original(entries)

        with patch.object(cache, "_rows", side_effect=drift):
            with self.assertRaises(cache.DiscoveryError):
                cache.verified_tests(self.repo, **pins)
        self.artifact.unlink()
        self.refresh()

        def race(root, frozen):
            self.artifact.write_bytes(b"other publisher")
            return self.discover(root, frozen)

        self.owner.side_effect = race
        with self.assertRaises(FileExistsError):
            self.publish()
        self.assertEqual(self.artifact.read_bytes(), b"other publisher")

    def test_cli_check_requires_out_of_band_digest(self):
        argv = ["--root", str(self.repo)]
        for key, value in self.pins.items():
            argv.extend(["--" + key, str(value)])
        with redirect_stdout(StringIO()) as receipt:
            cache.main(["prepare", *argv])
        with redirect_stdout(StringIO()) as result:
            cache.main(["check", *argv, "--sha256", json.loads(receipt.getvalue())["sha256"]])
        self.assertEqual(json.loads(result.getvalue())["count"], 1)


if __name__ == "__main__":
    unittest.main()
