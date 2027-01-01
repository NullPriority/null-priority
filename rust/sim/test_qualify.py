import copy
import unittest

from qualify import qualify


class DeckEvidence(unittest.TestCase):
    def setUp(self):
        card = {
            "id": "source", "name": "test", "keywords": ["first_strike"],
            "source": {"commander_legal": True},
            "abilities": [{"id": "a", "kind": {"kind": "spell"},
                           "instructions": [{"op": "life"}]}],
        }
        other = dict(copy.deepcopy(card), id="land", name="land")
        self.pack = {
            "cards": [card, other],
            "provenance": {"profile": "commander_review"},
            "decks": [{"name": "test", "commander": "source",
                       "main": [{"card": "land", "quantity": 99}]}],
            "fingerprint": "fixture",
        }
        self.row = {
            "oracle_id": "source", "name": "test", "status": "lowered",
            "commander_legal": True, "strict_issues": [], "card_issue": None,
            "findings": [
                {"status": "lowered", "key": "a", "native_kind": "spell", "native_ops": ["life"]},
                {"status": "lowered", "key": "b", "native_kind": "printed_keywords",
                 "keywords": ["first strike"]},
            ],
        }
        self.land = dict(copy.deepcopy(self.row), oracle_id="land", name="land")

    def run_check(self, holds=()):
        return qualify(self.pack, [self.row, self.land], ["test"] * 4, set(holds))

    def test_no_false_credit(self):
        result = self.run_check()
        self.assertEqual(result["distinct_cards"], 2)
        self.assertEqual(result["gameplay_credit"], 0)

    def test_held_or_blocked_commander(self):
        with self.assertRaisesRegex(ValueError, "flag"):
            self.run_check(["source"])
        self.row["status"] = "blocked_native"
        with self.assertRaisesRegex(ValueError, "strictly"):
            self.run_check()

    def test_keyword_drift(self):
        self.pack["cards"][0]["keywords"].clear()
        with self.assertRaisesRegex(ValueError, "keyword"):
            self.run_check()

    def test_wrong_op_or_unresolved_ability(self):
        self.land["findings"][0]["native_ops"] = ["different"]
        with self.assertRaisesRegex(ValueError, "instruction"):
            self.run_check()
        self.land["findings"][0]["key"] = "wrong"
        with self.assertRaisesRegex(ValueError, "unresolved"):
            self.run_check()

    def test_no_blank_deck_or_duplicate_card(self):
        self.pack["decks"][0]["main"][0]["quantity"] = 0
        with self.assertRaisesRegex(ValueError, "quantity"):
            self.run_check()
        self.pack["cards"].append(self.pack["cards"][0])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.run_check()


if __name__ == "__main__":
    unittest.main()
