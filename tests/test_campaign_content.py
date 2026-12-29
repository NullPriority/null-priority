"""Fast chapter data and conversion contracts. Full card certification is a separate pinned run."""
from contextlib import nullcontext
from copy import deepcopy
import json
import unittest
from uuid import UUID

from common import minimal_card_record
from scripts.campaign_content_audit import configurations
from server.campaign_content import DATA, catalog, check_deck, deck_definition, enemy_deck, load_content


class _IdentityFixture:
    """Exercise the authored graph without requiring the entire Oracle corpus in compact CI."""

    def __init__(self):
        self.names = {}
        for filename in ("cards.json", "starter_cards.json"):
            for name, (oid, role, _) in json.loads((DATA / filename).read_text(encoding="utf-8")).items():
                self.names[oid] = name, role

    def pinned_reads(self):
        return nullcontext()

    def by_oracle_id(self, oid):
        name, role = self.names[oid]
        basic = name in ("Plains", "Island", "Swamp", "Mountain", "Forest", "Wastes")
        # Synthetic identity-only rows carry no real Oracle text or support claims.
        type_line = "Basic Land" if basic else "Land" if role == "land" else "Artifact"
        return minimal_card_record(oracle_id=oid, name=name, type_line=type_line,
                                   mana_cost="", mana_value=0, oracle_text="")


class CampaignContentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.content = load_content(_IdentityFixture())

    def test_catalog_is_detached_and_does_not_publish_private_assembly(self):
        view = catalog(self.content)
        self.assertNotIn("enemy_bases", view)
        self.assertEqual(view, json.loads(json.dumps(view)))
        for key, card in view["cards"].items():
            self.assertEqual(str(UUID(key)), card["id"])
        view["enemies"]["boss"]["packages"].clear()
        self.assertEqual(set(self.content["towns"]), set(self.content["enemies"]["boss"]["packages"]))

    def test_starter_collection_and_acquisition_are_distinct(self):
        pool = self.content["rewards"]
        self.assertTrue(180 <= len(set(pool)) == len(pool) <= 240)
        self.assertFalse(set(pool).intersection(self.content["basics"]))
        self.assertEqual(set(self.content["initial_starters"]), {
            "sram", "goreclaw", "talrand", "ayara", "torbran", "tatyova", "alandra", "kemba",
            "konrad", "adeline", "feldon", "krenko", "rishkar",
        })
        starters = self.content["starters"]
        self.assertEqual(len({starters[k]["archetype"] for k in self.content["initial_starters"]}), 13)
        for key in self.content["initial_starters"]:
            starter = starters[key]
            submitted = deck_definition(self.content, starter["deck"])
            self.assertEqual(submitted.total_cards(), 100)
            self.assertEqual(len(submitted.expanded(("mainboard",))), 99)
            self.assertEqual(submitted.expanded(("commander",)), submitted.commanders)
            self.assertEqual(len(set(starter["reserves"])), 12)
            inventory = set(starter["deck"]["cards"]).union(starter["reserves"])
            self.assertFalse(inventory.intersection(pool))
            reserve_roles = {self.content["cards"][key]["role"] for key in starter["reserves"]}
            self.assertGreaterEqual(len(reserve_roles), 2)

    def test_allies_add_two_options_per_mono_start_and_preserve_the_original_dual(self):
        first = set(self.content["initial_starters"])
        allies = self.content["allies"]
        self.assertEqual(first & set(allies), {"tatyova"})
        for origin in first - {"tatyova"}:
            self.assertEqual(sum(origin in row["origins"] for row in allies.values()), 2)
        self.assertEqual(set(self.content["starters"]), first | set(allies))
        for key, ally in allies.items():
            self.assertEqual(ally["deck"], self.content["starters"][key]["deck"])
            self.assertEqual(deck_definition(self.content, ally["deck"]).total_cards(), 100)
            self.assertFalse(set(ally["deck"]["cards"]).intersection(self.content["rewards"]))
            if key not in first:
                self.assertFalse(ally["reserves"])

    def test_every_doctrine_changes_only_its_three_named_slots(self):
        for enemy, subset, deck in configurations(self.content):
            with self.subTest(enemy=enemy, subset=subset):
                base = self.content["enemy_bases"][enemy]
                before, after = set(base["cards"]), set(deck["cards"])
                packages = self.content["enemies"][enemy]["packages"]
                self.assertEqual(before - after, {v for k in subset for v in packages[k]["out"]})
                self.assertEqual(after - before, {v for k in subset for v in packages[k]["in"]})
                self.assertEqual(len(after - before), 3 * len(subset))
                self.assertEqual(deck_definition(self.content, deck).total_cards(), 100)
                self.assertEqual(deck, enemy_deck(self.content, enemy, reversed(subset)))
                self.assertEqual(base["commander"], deck["commander"])

    def test_boss_is_bounded_and_returned_decks_are_detached(self):
        rows = [deck for key, _, deck in configurations(self.content) if key == "boss"]
        self.assertEqual(len(rows), 16)
        self.assertEqual(len({frozenset(row["cards"].items()) for row in rows}), 16)
        baseline = enemy_deck(self.content, "boss")
        occupied = enemy_deck(self.content, "boss", self.content["towns"])
        self.assertEqual(len(set(baseline["cards"]) - set(occupied["cards"])), 12)
        occupied["cards"].clear()
        self.assertEqual(enemy_deck(self.content, "boss"), baseline)

    def test_liberation_practice_and_ordinary_reinforcement_caps(self):
        for enemy, selected in [
            ("liberation", ["archive"]), ("practice", ["crossroads"]),
            ("foundry", ["archive", "sanctuary"]), ("boss", ["archive", "archive"]),
            ("boss", ["unknown"]),
        ]:
            with self.subTest(enemy=enemy), self.assertRaises(ValueError):
                enemy_deck(self.content, enemy, selected)

    def test_bad_submissions_fail_without_changing_the_starter(self):
        saved = self.content["starters"]["sram"]["deck"]
        basic = next(k for k in saved["cards"] if k in self.content["basics"])
        single = next(k for k in saved["cards"] if k != basic)
        for cards in (
            {basic: 98}, {basic: 100}, {basic: 98, single: True},
            {basic: 97, single: 2}, {basic: 98, "unknown": 1}, {basic: 98, saved["commander"]: 1},
        ):
            with self.subTest(cards=cards), self.assertRaises(ValueError):
                check_deck(self.content, {**saved, "cards": cards})
        check_deck(self.content, saved)
        self.assertIsNone(self.content["cards"][basic]["limit"])

    def test_color_and_card_specific_limits_apply_to_library_counts(self):
        source = deepcopy(self.content)
        starter = source["starters"]["sram"]
        deck = starter["deck"]
        basic = next(k for k in deck["cards"] if k in source["basics"])
        alternative = starter["reserves"][0]
        source["cards"][deck["commander"]]["colors"] = ["W"]
        source["cards"][alternative].update(colors=["U"], limit=7)
        deck["cards"] = {basic: 92, alternative: 7}
        with self.assertRaises(ValueError):
            check_deck(source, deck)
        source["cards"][alternative]["colors"] = ["W"]
        check_deck(source, deck)
        deck["cards"] = {basic: 91, alternative: 8}
        with self.assertRaises(ValueError):
            check_deck(source, deck)

    def test_canonical_conversion_is_invariant_to_saved_json_key_order(self):
        deck = self.content["starters"]["talrand"]["deck"]
        other = dict(deck, cards=dict(reversed(list(deck["cards"].items()))))
        self.assertEqual(deck_definition(self.content, deck), deck_definition(self.content, other))

    def test_new_and_pinned_chapters_never_substitute_one_anothers_lists(self):
        from server.campaign_content import edition
        from server.review_brackets import bracket_issues
        old = edition(self.content, "ember-march-v1")
        self.assertIn("isamaru", old["starters"])
        self.assertNotIn("isamaru", self.content["initial_starters"])
        self.assertEqual("Isamaru, Hound of Konda", old["cards"][old["enemies"]["sanctuary"]["commander"]]["name"])
        self.assertNotEqual(old["enemy_bases"]["boss"], self.content["enemy_bases"]["boss"])
        self.assertNotIn("previous", catalog(self.content))
        with self.assertRaises(ValueError):
            edition(self.content, "future")
        for name in self.content["initial_starters"]:
            if name == "tatyova":
                continue
            kit = self.content["starters"][name]
            self.assertIn(kit["bracket"], (1, 2))
            self.assertEqual(3, len(set(kit["signatures"])))
            self.assertTrue(set(kit["signatures"]).issubset(kit["deck"]["cards"]))
            names = [self.content["cards"][ref]["name"] for ref in kit["deck"]["cards"]]
            self.assertFalse(bracket_issues(names, kit["bracket"]))

    def test_oracle_name_mismatch_cannot_replace_a_card(self):
        db = _IdentityFixture()
        key = next(iter(db.names))
        db.names[key] = "Changed card", "draw"
        with self.assertRaisesRegex(ValueError, "catalog mismatch"):
            load_content(db)
