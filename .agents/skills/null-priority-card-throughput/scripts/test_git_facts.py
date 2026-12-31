"""Private temporary commit graph, without changing refs or the working tree."""

import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import git_facts as gf


class GitFactsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="Test",
                   GIT_AUTHOR_EMAIL="a@example.invalid", GIT_COMMITTER_NAME="Test",
                   GIT_COMMITTER_EMAIL="a@example.invalid")
        isolated = patch.dict(os.environ, env, clear=True)
        isolated.start()
        cls.addClassCleanup(isolated.stop)

        def git(*args, data=b""):
            return subprocess.check_output(["git", *args], cwd=cls.root, input=data)

        def oid(*args, data=b""):
            return git(*args, data=data).decode("ascii").strip()

        def tree(*names):
            rows = []
            for name, content in names:
                blob = oid("hash-object", "-w", "--stdin", data=content)
                rows.append(f"100644 blob {blob}\t{name}\0")
            return oid("mktree", "-z", data="".join(rows).encode())

        def commit(message, files, *parents):
            return oid("commit-tree", files, *(i for p in parents for i in ("-p", p)), "-m", message)

        git("init", "--quiet", "--object-format=sha1")
        before = tree(("old", b"text\n"))
        after = tree(("new", b"text\n"), ("caf\u00e9\ttab", b"\0binary\xff\n"))
        cls.base = commit("base", before)
        cls.author = commit("author", after, cls.base)
        cls.empty = commit("same content", before, cls.base)
        cls.mapped = commit("integrated", after, cls.empty)
        cls.other = commit("other", after, cls.empty)
        cls.target = commit("merge", after, cls.empty, cls.mapped)

        def direct(parent, sha):
            paths = git("diff", "--no-renames", "--name-only", "-z", parent, sha, "--")
            delta = git("diff", "--no-renames", "--binary", parent, sha, "--")
            return dict(base=parent, commit=sha, tree=after, files=paths.decode().split("\0")[:-1],
                        patch_sha256=hashlib.sha256(delta).hexdigest())

        cls.row = direct(cls.base, cls.author)
        linked = direct(cls.empty, cls.mapped)
        cls.mapping = dict(pinned_input=cls.author, commit=cls.mapped, base=cls.empty, tree=after,
                           paths=linked["files"], diff_sha256=linked["patch_sha256"])
        cls.other_mapping = {**cls.mapping, "commit": cls.other}
        with patch.object(gf, "_git", wraps=gf._git) as spy:
            cls.facts = gf.GitFacts(cls.root, cls.base, cls.target, [cls.author, cls.empty],
                                    [cls.mapping, cls.other_mapping])
            cls.calls = spy.call_count
        cls.noop = dict(commit=cls.empty, tree=before, base=cls.base, files=[],
                        patch_sha256=hashlib.sha256(b"").hexdigest())

    def test_exact_deltas_and_paths_match_independent_git(self):
        self.assertEqual(self.calls, 5)
        original = self.facts.submission(self.row)
        mapped = self.facts.integration(self.mapping)
        self.assertEqual(original.patch_sha256, mapped.patch_sha256)
        self.assertEqual(sorted(original.paths), ["caf\u00e9\ttab", "new", "old"])
        self.assertEqual(self.facts.submission(self.noop).paths, ())

    def test_true_edges_include_second_parent_and_exclude_siblings(self):
        self.assertTrue(self.facts.ancestor(self.mapped, self.target))
        self.assertTrue(self.facts.ancestor(self.empty, self.mapped))
        self.assertFalse(self.facts.ancestor(self.author, self.mapped))
        self.assertFalse(self.facts.ancestor(self.other, self.target))
        self.assertTrue(self.facts.ancestor(self.base, self.author))
        with self.assertRaises(ValueError):
            self.facts.integration(self.other_mapping)
        with self.assertRaises(ValueError):
            self.facts.ancestor("0" * 40, self.target)

    def test_both_receipts_reject_changed_metadata_and_paths(self):
        for verify, row, files, digest in (
            (self.facts.submission, self.row, "files", "patch_sha256"),
            (self.facts.integration, self.mapping, "paths", "diff_sha256"),
        ):
            for name, value in (("base", self.other), ("tree", self.base), (digest, "f" * 64),
                                (files, ["new"]), (files, row[files] + ["new"])):
                with self.subTest(key=name, row=row["commit"]), self.assertRaises(ValueError):
                    verify({**row, name: value})

    def test_missing_non_commit_abbreviation_root_merge_and_unrelated_base(self):
        for wrong in (self.author[:8], "0" * 40, self.row["tree"], self.base, self.target):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                gf.GitFacts(self.root, self.base, self.target, [wrong], [])
        with self.assertRaises(ValueError):
            gf.GitFacts(self.root, self.other, self.target, [self.author], [])

    def test_incomplete_walk_resolves_real_ancestry_and_propagates_git_errors(self):
        real = gf._git

        def partial(root, *args, **kwargs):
            if args[0] == "rev-list":
                return real(root, *args, **kwargs).splitlines(keepends=True)[0]
            return real(root, *args, **kwargs)

        with patch.object(gf, "_git", side_effect=partial):
            facts = gf.GitFacts(self.root, self.base, self.target, [self.author], [self.mapping])
        self.assertTrue(facts.ancestor(self.base, self.target))
        self.assertFalse(facts.ancestor(self.author, self.target))
        with self.assertRaises(subprocess.CalledProcessError):
            gf._git(self.root, "merge-base", "--is-ancestor", "0" * 40, self.target, ancestry=True)

    def test_stream_integrity_before_any_receipt_can_be_used(self):
        real = gf._git

        def corrupt(root, *args, **kwargs):
            raw = real(root, *args, **kwargs)
            if "-p" in args:
                return raw.replace(self.author.encode(), self.other.encode(), 1)
            return raw

        with patch.object(gf, "_git", side_effect=corrupt), self.assertRaises(ValueError):
            gf.GitFacts(self.root, self.base, self.target, [self.author], [])


if __name__ == "__main__":
    unittest.main()
