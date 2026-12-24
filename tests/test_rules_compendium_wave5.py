"""Wave 5 rules compendium verification: CR 100-123 closure."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import load_assets, make_session
from quorune.record import replay_record
from scripts.nightly_rules import applicability, read
from scripts.update_rules_derived import profile_applicability
from native_database_fixture import native_database_teardown


class RulesCompendiumWave5Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_wave5_cr103_1c_power_play_outside_exclusion_is_signed_and_clean(self):
        root = Path(__file__).resolve().parents[1]
        index = read(root / "rules/rule-index.json")
        source = read(root / "platform/profile-reviews.json")
        generated = read(root / "rules/profile-applicability.json")
        self.assertEqual(profile_applicability(source, index), generated)

        rules = {row["rule_id"]: row for row in index["rules"]}
        entries = {row["rule_id"]: row for row in generated["entries"]}
        row = entries["103.1c"]
        self.assertEqual("outside", row["scope"])
        self.assertEqual("never", row["predicate"])
        self.assertEqual([], row["capabilities"])
        self.assertEqual([], row["dependencies"])

        audit = applicability(rules, {**generated, "entries": [row]}, {}, index["source_sha256"])
        self.assertEqual(1, audit["reviewed"])

        mutated = {**row, "predicate": "always"}
        bad = applicability(rules, {**generated, "entries": [mutated]}, {}, index["source_sha256"])
        self.assertEqual(0, bad["reviewed"])

    def test_wave5_definitions_and_zero_unreviewed_in_100_123(self):
        root = Path(__file__).resolve().parents[1]
        index = read(root / "rules/rule-index.json")
        generated = read(root / "rules/profile-applicability.json")
        review = read(root / "rules/conformance-reviews/cr-wave5-100-123.json")
        cases_doc = read(root / "rules/conformance-cases.json")

        self.assertEqual(index["source_sha256"], review["source_sha256"])
        rules = {row["rule_id"]: row for row in index["rules"]}
        outside = {row["rule_id"] for row in generated["entries"] if row["scope"] == "outside"}
        cases = {row["rule_id"]: row for row in cases_doc["cases"]}

        for row in review["cases"]:
            rid = row["rule_id"]
            with self.subTest(rule=rid):
                self.assertEqual(rules[rid]["text_sha256"], row["rule_text_sha256"])
                self.assertTrue(row["reviewed"])
                self.assertEqual(row["status"], cases[rid]["status"])

        unrev_100_123 = [
            rid for rid, row in rules.items()
            if row["section"]["id"].isdigit()
            and 100 <= int(row["section"]["id"]) <= 123
            and rid not in outside
            and cases[rid]["status"] == "unreviewed"
        ]
        self.assertEqual([], unrev_100_123)

    def test_wave5_cr103_4c_commander_starting_life_40_and_replay(self):
        # Positive + Multiplayer: every seat starts at 40 life in Commander
        session = make_session(self.db, self.mishra, self.zimone, players=4, seed=10340)
        for seat in "ABCD":
            self.assertEqual(40, session.state.players[seat].life)
        # Negative: malformed starting action fails closed without altering life
        self.assertFalse(session.act("pilot:B", {"a": "keep"}).ok)
        for seat in "ABCD":
            self.assertEqual(40, session.state.players[seat].life)
        # Interaction + Replay: advancing past keeps preserves 40 starting life and verifies replay
        self.assertTrue(session.act("pilot:A", {"a": "keep"}).ok)
        for seat in "BCD":
            self.assertTrue(session.act(f"pilot:{seat}", {"a": "keep"}).ok)
        self.assertEqual(("beginning", "upkeep"), (session.state.phase, session.state.step))
        self.assertEqual({40}, {session.state.players[s].life for s in "ABCD"})
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "cr103_4c"
            session.save(target)
            self.assertTrue(replay_record(target, self.db, verify=True)["ok"])


if __name__ == "__main__":
    unittest.main()
