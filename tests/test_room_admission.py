"""Server-side approvals are exact, revocable and limited to clean Commander checks."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune.deck import DeckLoader, parse_deck_text
from server.room_admission import CommanderAdmission
from server.room_deck_routes import _validate_upload
from server.store import StoreConflict


class AdmissionTests(TestCase):
    def setUp(self):
        self.file = Path(self.enterContext(TemporaryDirectory())) / "catalog"
        self.file.write_bytes(b"catalog")
        self.meta = {"version": "one"}
        self.db = SimpleNamespace(path=self.file, connection=SimpleNamespace(in_transaction=False),
                                  lookup=lambda name, **kwargs: name, metadata=lambda: self.meta.copy())
        self.loader = DeckLoader(self.db)
        self.deck = parse_deck_text("99 Swamp", name="Review", commander="Yargle and Multani")
        self.revision = ("player", "first")
        self.versions = ("commander_review", ("rules", "evidence"), (("pack", "a"),))
        self.checks = CommanderAdmission(self.db, lambda: self.versions, capacity=2)
        self.validate = self.enterContext(patch("server.room_admission.commander_issues", return_value=([], [])))

    def submit(self, deck=None, revision=None):
        return _validate_upload(self.loader, deck or self.deck, self.checks, revision or self.revision)

    def test_revision_owner_exact_contents_and_release_are_all_required(self):
        self.submit()
        self.submit(deepcopy(self.deck))
        self.assertEqual(1, self.validate.call_count)
        self.assertFalse(self.checks.current(("other", "first"), self.deck))
        self.assertFalse(self.checks.current(("player", "second"), self.deck))
        for edit in ("quantity", "commander", "board", "format", "tags"):
            changed = deepcopy(self.deck)
            if edit == "quantity":
                changed.entries[-1].quantity += 1
            elif edit == "commander":
                changed.commanders[0] = "Other"
            elif edit == "board":
                changed.entries[-1].board = "sideboard"
            elif edit == "format":
                changed.metadata["format"] = "draft"
            else:
                changed.entries[-1].tags.append("altered")
            self.assertFalse(self.checks.current(self.revision, changed), edit)
        for name, versions in (("review", ("another", *self.versions[1:])),
                               ("registry", ("commander_review", ("new", "evidence"), self.versions[2])),
                               ("evidence", ("commander_review", ("rules", "new"), self.versions[2])),
                               ("packs", (*self.versions[:2], (("pack", "b"),))), ("unavailable", None)):
            with patch.object(self, "versions", versions):
                self.assertFalse(self.checks.current(self.revision, self.deck), name)
        with patch("server.room_admission.ENGINE_VERSION", "new"):
            self.assertFalse(self.checks.current(self.revision, self.deck))
        with patch.object(DeckLoader, "commander_legality_issues", return_value=[]):
            self.assertFalse(self.checks.current(self.revision, self.deck))
        self.meta["version"] = "two"
        self.assertFalse(self.checks.current(self.revision, self.deck))
        self.submit()
        self.assertEqual(2, self.validate.call_count)
        self.submit(revision=("other", "first"))
        self.submit(revision=("player", "second"))
        self.assertEqual(4, self.validate.call_count)
        self.assertFalse(self.checks.current(self.revision, self.deck))

    def test_custom_instance_does_not_borrow_a_stock_approval(self):
        self.submit()
        with patch.object(self.loader, "validate_commander_deck", return_value=["custom limitation"]):
            issues, _ = self.checks.check(self.loader, self.deck, self.revision, strict=True)
            self.assertEqual(["custom limitation"], issues)
        self.assertTrue(self.checks.current(self.revision, self.deck))

    def test_blockers_previews_and_overrides_never_issue_a_pass(self):
        self.validate.return_value = (["Too few cards"], [])
        with self.assertRaisesRegex(StoreConflict, "Too few cards"):
            self.submit()
        self.validate.return_value = ([], [{"confirmable": False, "message": "Banned card"}])
        with self.assertRaisesRegex(StoreConflict, "Banned card"):
            self.submit()
        self.validate.return_value = ([], [{"confirmable": True, "message": "Preview"}])
        self.assertEqual("Preview", self.submit()[0]["message"])
        self.assertEqual("Preview", self.submit()[0]["message"])
        self.assertFalse(self.checks.current(self.revision, self.deck))
        self.validate.return_value = ([], [])
        self.deck.metadata["format_legality"] = {"status": "preview_override_confirmed"}
        self.submit()
        self.assertFalse(self.checks.current(self.revision, self.deck))

    def test_two_concurrent_checks_share_only_one_clean_result(self):
        started, release = Event(), Event()
        def pause(*args):
            started.set()
            self.assertTrue(release.wait(5))
            return [], []
        self.validate.side_effect = pause
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.submit)
            self.assertTrue(started.wait(5))
            second = pool.submit(self.submit, deepcopy(self.deck))
            release.set()
            self.assertEqual([], first.result())
            self.assertEqual([], second.result())
        self.assertEqual(1, self.validate.call_count)

    def test_transactions_changed_catalog_and_unresolved_names_fall_back(self):
        with patch.object(self.db, "lookup", side_effect=KeyError("No such name")):
            self.submit()
        self.assertFalse(self.checks.current(self.revision, self.deck))
        with patch.object(self.db.connection, "in_transaction", True):
            self.submit()
        self.assertFalse(self.checks.current(self.revision, self.deck))
        self.submit()
        self.assertTrue(self.checks.current(self.revision, self.deck))
        with patch.object(self.db.connection, "in_transaction", True):
            self.assertFalse(self.checks.current(self.revision, self.deck))
        self.file.with_name("catalog-wal").write_bytes(b"pending")
        self.assertFalse(self.checks.current(self.revision, self.deck))
        self.file.write_bytes(b"replacement")
        self.file.with_name("catalog-wal").unlink()
        self.assertFalse(self.checks.current(self.revision, self.deck))
