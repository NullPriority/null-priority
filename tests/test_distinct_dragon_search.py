import scenario_protocol_fixture as scenario
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.library_search_model import (
    DISTINCT_DRAGON_EXCLUDED_NAME_FIELD,
    DISTINCT_QUALIFIED_SEARCH_CAPABILITY,
    FixedCountedLibrarySearchTemplate,
)
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.selection.search_predicates import search_leaf_matches


class DistinctDragonSearchTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="distinct-dragon-search.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "distinct-dragon-search-cards.json",
        ),
        deck_name="Distinct Dragon search",
        land="Generic Bound Plains",
    )

    def test_original_native_search_and_typed_constraint_fields_are_required(self):
        record = self.db.lookup("Tiamat", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                trigger, = (node for node in ir.faces[0].nodes if node.event == "permanent.enter.self")
                self.assertIn(DISTINCT_QUALIFIED_SEARCH_CAPABILITY, trigger.capability_dependencies)
                effect, = trigger.effects
                self.assertEqual({"minimum": 0, "maximum": 5}, effect["count"])
                self.assertEqual("Tiamat", effect["selector"]["excluded_name"])
                self.assertEqual(["dragon"], effect["selector"]["subtypes_any"])
                self.assertTrue(effect["different_names"])
                for change in ({"count": {"minimum": 0, "maximum": 4}}, {"reveal": False},
                               {"selector": {"subtypes_any": ["dragon"]}}):
                    with self.subTest(change=change), self.assertRaises(ValueError):
                        FixedCountedLibrarySearchTemplate.from_effect({**effect, **change})
                with patch("quorune.native_rules.native.native_distinct_dragon_search_excluded_name", return_value=None):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_cast_search_uses_distinct_eligible_names_and_reveals_only_selected_cards(self):
        game = self.session(34820001)
        source = self.add(game.engine, "Tiamat", zone="hand")
        excluded = self.add(game.engine, "Tiamat", zone="library", ref="search-excluded-tiamat")
        copies = tuple(self.add(game.engine, "Shivan Dragon", zone="library", ref=f"shivan-dragon-{i}") for i in range(2))
        other = self.add(game.engine, "Hellkite Tyrant", zone="library")
        wrong = self.add(game.engine, "Wind Drake", zone="library")
        self.assert_closed(game, source)
        self.prepare(game, mana={**dict.fromkeys("WUBRG", 1), "C": 2})
        self.checkpoint(game)
        before_shuffles = game.state.players["A"].stats.get("shuffle_count", 0)

        self.cast(game, "A", source)
        self.assertEqual("semantic.search", self.resolve(game).kind)
        schema = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
        self.assertEqual((0, 3), (schema["minimum"], schema["maximum"]))
        self.assertEqual({card.ref for card in (*copies, other)}, set(schema["legal_refs"]))
        private = json.dumps(game.packet("pilot:B", full=True))
        for card in (excluded, *copies, other, wrong):
            self.assertNotIn(card.ref, private)
        before = authoritative_state_hash(game.state)
        for seat, chosen in (("A", copies), ("A", [excluded]), ("A", [wrong]), ("B", [other])):
            result = game.act(f"pilot:{seat}", {"action_id": "choose", "search_cards": [card.ref for card in chosen]})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))

        game = self.replay(game, load=True)
        chosen = (copies[1], other)
        result = game.act("pilot:A", {"action_id": "choose", "search_cards": [card.ref for card in chosen]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(before_shuffles + 1, game.state.players["A"].stats["shuffle_count"])
        revealed = next(event.details for event in reversed(game.state.events) if event.code == "library.search")
        self.assertTrue(revealed["revealed"])
        self.assertEqual({card.ref for card in chosen}, set(revealed["objects"]))
        self.assertTrue(all(game.state.cards[card.object_id].zone == "hand" for card in chosen))
        self.assertTrue(all(game.state.cards[card.object_id].zone == "library" for card in (copies[0], excluded, wrong)))
        self.replay(game, load=True)

    def test_actual_reanimation_does_not_trigger_the_cast_entry_search(self):
        game = self.session(34820002)
        source = self.add(game.engine, "Tiamat", zone="graveyard")
        spell = self.add(game.engine, "Zombify", zone="hand")
        self.add(game.engine, "Shivan Dragon", zone="library")
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "B": 1})
        before = game.state.players["A"].stats.get("shuffle_count", 0)
        self.cast(game, "A", spell, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual(before, game.state.players["A"].stats.get("shuffle_count", 0))
        self.replay(game, load=True)


class DistinctDragonSmartApostropheTests(unittest.TestCase):
    def test_excluded_name_normalizes_right_single_quotation_mark(self):
        query = ObjectQuerySpec(zones=("library",))
        row = SimpleNamespace(zone="library", types=(), subtypes=(), mana_value=0.0)
        record = SimpleNamespace(name="Nicol Bolas's Dragon")
        cases = (
            ("Nicol Bolas\u2019s Dragon", "Nicol Bolas's Dragon", False),
            ("Nicol Bolas's Dragon", "Nicol Bolas\u2019s Dragon", False),
            ("Nicol Bolas\u2019s Dragon", "Nicol Bolas\u2019s Dragon", False),
            ("Shivan Dragon", "Nicol Bolas\u2019s Dragon", True),
        )
        for rules_name, excluded_name, expected in cases:
            with (
                self.subTest(rules_name=rules_name, excluded_name=excluded_name),
                patch("quorune.selection.search_predicates.object_matches_query", return_value=True),
                patch("quorune.carddb_characteristics.library_card_rules_names", return_value=(rules_name,)),
            ):
                self.assertIs(
                    expected,
                    search_leaf_matches(
                        row,
                        record,
                        query,
                        {DISTINCT_DRAGON_EXCLUDED_NAME_FIELD: excluded_name},
                    ),
                )
