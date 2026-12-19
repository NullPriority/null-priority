from __future__ import annotations

import unittest
from tests.test_fixed_control_effects import (
    CardDatabase,
    DeckDefinition,
    DeckEntry,
    InheritedNativeFixture,
    Path,
    ROOT,
    authoritative_state_hash,
    build_fixture_database,
    load_default_capability_registry,
    tempfile,
)


class SuspectNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "suspect.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "ability-source-counter-cards.json",
            fixtures / "fixed-evasion-grants.json",
            fixtures / "suspect-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Suspect designation",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    def test_suspect_uses_bound_present_permanent_and_copy_omits_the_designation(self):
        """CR 701.60a, 701.60b, 701.60c."""
        from quorune.permanent_designations import apply_suspect_designation
        from quorune.suspect_model import SuspectIntent

        session = self.session(70160110)
        engine = session.engine
        target = self.add(engine, "Generic Bound Body", seat="C", ref="original-creature")
        intent = SuspectIntent("A", target.ref, False)
        for malformed in (("A", target.ref, True), ("A", None, 1), ("", target.ref, False)):
            with self.assertRaises(ValueError):
                SuspectIntent(*malformed)
        for phased, request in ((False, SuspectIntent("A", target.printed_name, False)), (True, intent)):
            target.phased_out = phased
            before = authoritative_state_hash(session.state)
            self.assertEqual((), apply_suspect_designation(engine, request))
            self.assertEqual(before, authoritative_state_hash(session.state))
        target.phased_out = False
        base = engine._copyable_characteristics(target)
        self.assertEqual((target.ref,), apply_suspect_designation(engine, intent))
        self.assertIsNotNone(target.suspected_at)
        self.assertIn("menace", engine._combat_keywords(target))
        copied = self.add(engine, "Generic Bound Body", seat="B", ref="copied-creature")
        copied.annotations["copy_overrides"] = engine._copyable_characteristics(target)
        self.assertEqual(base, copied.annotations["copy_overrides"])
        self.assertIsNone(copied.suspected_at)
        self.assertNotIn("menace", engine._combat_keywords(copied))
        clear = SuspectIntent("A", None, True)
        target.phased_out = True
        self.assertEqual((), apply_suspect_designation(engine, clear))
        self.assertIsNotNone(target.suspected_at)
        target.phased_out = False
        self.assertEqual((target.ref,), apply_suspect_designation(engine, clear))
        self.assertNotIn("menace", engine._combat_keywords(target))
        self.assertEqual((target.ref,), apply_suspect_designation(engine, intent))
