from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import validate_repository as repository


class RepositoryHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.git('init', '--quiet', '--initial-branch=checked')
        self.git('config', 'user.name', 'Repository fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')
        self.git('config', 'commit.gpgSign', 'false')
        self.git('config', 'core.hooksPath', str(self.root/'no-hooks'))
        (self.root/'source.py').write_text('value = 1\n', encoding='utf-8')
        self.commit('Create checked source')
        self.patch = patch.object(repository, 'ROOT', self.root)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def git(self, *args):
        return subprocess.check_output(['git', *args], cwd=self.root,
            text=True, encoding='utf-8', stderr=subprocess.PIPE).strip()

    def commit(self, message):
        self.git('add', '--force', '--all')
        self.git('commit', '--quiet', '-m', message)

    def oversized(self):
        path = self.root/'oversized.json'
        with path.open('wb') as stream:
            stream.seek(10*1024*1024)
            stream.write(b'0')
        return path

    def test_byte_prefilter_preserves_all_scanner_branches_and_custom_rules(self):
        import re

        examples = {
            "GitHub token": [b"gh" + bytes([ch]) + b"_" + b"a" * 10 for ch in b"pousr"]
                            + [b"github_pat_" + b"9" * 10],
            "OpenAI-style key": [b"sk-" + b"z" * 20],
            "AWS access key": [b"AKIA" + b"7" * 16],
            "private key": [b"-----BEGIN " + algo + b"PRIVATE KEY-----"
                            for algo in (b"", b"EC ", b"RSA ", b"OPENSSH ")],
            "raw capability": [q + b"c_" + b"b" * 8 + e for q in (b"'", b'"') for e in (b"'", b'"')],
        }
        self.assertEqual(set(repository.SECRET_PATTERNS), set(examples))
        for label, values in examples.items():
            for value in values:
                self.assertEqual([label], list(repository._secret_labels(b"\0" + value + b"\xff")))
                self.assertEqual([], list(repository._secret_labels(value[:-1])))
        with patch.dict(repository.SECRET_PATTERNS, {"new rule": re.compile(b"sample")}):
            self.assertEqual(["new rule"], list(repository._secret_labels(b"sample")))

    def test_fast_push_rechecks_mutated_bytes_and_non_ascii_tracked_paths(self):
        path = self.root / "élève.txt"
        path.write_bytes(b"." * 36)
        self.git("add", path.name)
        self.assertEqual(repository.validate_tracked_files(scan_history=False)[0], 2)
        before = path.stat()
        path.write_bytes(b"sk-" + b"p" * 33)
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        with self.assertRaisesRegex(ValueError, "OpenAI-style key"):
            repository.validate_tracked_files(scan_history=False)
        path.write_bytes(b"." * 36)
        self.assertEqual(repository.validate_tracked_files(scan_history=False)[0], 2)

    def test_fast_push_preserves_git_path_bytes_including_carriage_return(self):
        raw = b"source.py\0fixture\rcase.py\0"
        # Exercise the same path conversion on Windows, where CR is not a valid filename.
        with patch.object(repository, "_run_git", return_value=raw) as git, \
                patch.object(Path, "read_bytes", autospec=True, return_value=b"example") as read:
            self.assertEqual(repository.validate_tracked_files(scan_history=False), (2, 14))
        git.assert_called_once_with(self.root, "ls-files", "-z")
        self.assertEqual(["source.py", "fixture\rcase.py"], [c.args[0].name for c in read.call_args_list])

    def test_unrelated_branch_artifacts_cannot_change_checked_revision_result(self):
        before = repository.validate_tracked_files()
        self.git('checkout', '--quiet', '-b', 'unrelated')
        self.oversized()
        path = self.root/'local'/'cache.json'
        path.parent.mkdir()
        path.write_text('{}\n', encoding='utf-8')
        self.commit('Add unrelated forbidden and oversized artifacts')
        self.git('checkout', '--quiet', 'checked')
        self.assertEqual(before, repository.validate_tracked_files())

    def test_deleted_oversized_blob_in_checked_ancestry_still_fails(self):
        path = self.oversized()
        self.commit('Add oversized history')
        path.unlink()
        self.commit('Remove oversized current file')
        with self.assertRaisesRegex(ValueError, 'historical blob exceeds 10 MiB: oversized.json'):
            repository.validate_tracked_files()

    def test_deleted_forbidden_path_in_checked_ancestry_still_fails(self):
        path = self.root/'local'/'cache.json'
        path.parent.mkdir()
        path.write_text('{}\n', encoding='utf-8')
        self.commit('Add forbidden history')
        path.unlink()
        self.commit('Remove forbidden current file')
        with self.assertRaisesRegex(ValueError, 'forbidden artifact remains in history: local/cache.json'):
            repository.validate_tracked_files()

    def test_uncommitted_oversized_tracked_source_still_fails(self):
        self.oversized()
        self.git('add', 'oversized.json')
        with self.assertRaisesRegex(ValueError, 'tracked file exceeds 10 MiB: oversized.json'):
            repository.validate_tracked_files()

    def test_tracked_only_cli_checks_real_artifacts_without_generated_work(self):
        output = io.StringIO()
        with patch('sys.argv', ['validate_repository.py', '--tracked-only']), \
                patch.object(repository, 'validate_python_runtime', return_value='fixture'), \
                patch.object(repository, 'validate_schemas', side_effect=AssertionError('generated work')), \
                patch.object(repository.subprocess, 'run', side_effect=repository.subprocess.run) as run, \
                redirect_stdout(output):
            self.assertEqual(0, repository.main())
        report = json.loads(output.getvalue())
        self.assertEqual(1, report['tracked_files_checked'])
        self.assertEqual('pass', report['history_artifact_scan'])
        self.assertEqual('pass', report['secret_and_capability_scan'])
        self.assertTrue(all(call.args[0][0] == 'git' for call in run.call_args_list))

    def test_tracked_only_cli_rejects_oversized_history_before_generated_work(self):
        path = self.oversized()
        self.commit('Add oversized history')
        path.unlink()
        self.commit('Remove current oversized file')
        with patch('sys.argv', ['validate_repository.py', '--tracked-only']), \
                patch.object(repository, 'validate_python_runtime', return_value='fixture'), \
                patch.object(repository, 'validate_schemas', side_effect=AssertionError('generated work')):
            with self.assertRaisesRegex(ValueError, 'historical blob exceeds 10 MiB: oversized.json'):
                repository.main()

    def test_source_contracts_keep_schemas_replay_and_history_separate_from_generated_checks(self):
        output = io.StringIO()
        with (
            patch("sys.argv", ["validate_repository.py", "--source-contracts"]),
            patch.object(repository, "validate_python_runtime", return_value="fixture"),
            patch.object(repository, "validate_schemas", return_value=4) as schemas,
            patch.object(repository, "validate_public_fixture") as replay,
            patch.object(repository, "validate_generated_architecture_audit",
                         side_effect=AssertionError("repeated generated check")),
            redirect_stdout(output),
        ):
            self.assertEqual(0, repository.main())
        schemas.assert_called_once_with()
        replay.assert_called_once_with()
        report = json.loads(output.getvalue())
        self.assertEqual(4, report["schemas_checked"])
        self.assertEqual("pass", report["public_replay_fixture"])
        self.assertEqual("pass", report["history_artifact_scan"])
        self.assertNotIn("architecture_policy", report)


if __name__ == '__main__':
    unittest.main()
