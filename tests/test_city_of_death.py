"""City of Death copies only a current, controlled non-Saga token."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.direct_target import controlled_non_saga_token_target_spec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CITY = "City of Death"
COMMANDER = "Generic Bound Commander"
FILLER = "Generic Bound Plains"


class CityOfDeathTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        support["cards"] = [row for row in support["cards"] if row["name"] in {COMMANDER, FILLER}]
        support["rulings"] = []
        filtered = folder / "bound-support.json"
        filtered.write_text(json.dumps(support), encoding="utf-8")
        db = folder / "city-of-death.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/city-of-death-cards.json", filtered], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(CITY, [DeckEntry(COMMANDER, 1, "commander"),
                                         DeckEntry(FILLER, 30)], [COMMANDER])

    def _treasures(self, game, seat):
        return [card.ref for card in game.state.cards.values()
                if card.zone == "battlefield" and card.is_token and card.controller == seat
                and "treasure" in game.engine._type_parts(game.engine._effective_card_data(card)["type_line"])[1]]

    def test_city_copies_its_chapter_one_treasure_and_excludes_saga_and_foreign_tokens(self):
        game = self.session(7193827)
        city = self.add(game.engine, CITY, zone="hand", ref="city-of-death-source")
        proliferate = self.add(game.engine, "Contentious Plan", zone="hand", ref="city-of-death-proliferate")
        foreign, = game.engine.create_token("B", name="Foreign Artifact Token",
            characteristics={"type_line": "Token Artifact", "colors": [], "keywords": []})
        saga_template = self.add(game.engine, CITY, seat="C", ref="city-of-death-copy-template")
        saga, = game.engine.create_token("A", name="", copy_of=saga_template.ref)
        self.assert_closed(game, city)
        self.assert_closed(game, proliferate)
        self.prepare(game, mana={"C": 6, "G": 3, "U": 3})
        self.checkpoint(game)
        self.settle(game)
        earlier_treasures = set(self._treasures(game, "A"))
        self.cast_for(game, "A", city, reserve={"U": 1})
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, city))
        self.resolve_top(game)
        treasure, = set(self._treasures(game, "A")) - earlier_treasures
        self.assertEqual(1, game.state.cards[city.object_id].counters["lore"])

        self.cast_for(game, "A", proliferate)
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        result = game.act("pilot:A", {"action_id": "choose", "objects": [game.state.cards[city.object_id].ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, game.state.cards[city.object_id].counters["lore"])
        self.until(game, lambda state: state.state.pending_decision is not None
                   and state.state.pending_decision.kind == "semantic.target")
        before = authoritative_state_hash(game.state)
        for illegal in (saga, foreign, city.ref):
            result = game.act("pilot:A", {"action_id": "choose", "targets": [illegal]})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.target(game, "A", [treasure])
        self.settle(game)
        copies = self._treasures(game, "A")
        self.assertIn(treasure, copies)
        self.assertEqual(len(earlier_treasures) + 2, len(copies))
        self.replay(game, load=True)

    def test_city_all_five_copy_chapters_require_the_narrow_native_target_owner(self):
        card = self.db.lookup(CITY, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        copy_chapters = [node for node in ir.faces[0].nodes if node.event in
                         {f"saga.chapter.{chapter}" for chapter in range(2, 7)}]
        self.assertEqual(5, len(copy_chapters))
        target = controlled_non_saga_token_target_spec().to_target_schema()
        self.assertTrue(all(node.target_schema == target for node in copy_chapters))
        self.assertEqual(["saga"], target["subtypes_none"])
        self.assertTrue(target["token"])
        self.assertEqual("you", target["controller_relation"])
        with patch("quorune.compiler.direct_target.controlled_non_saga_token_target_spec", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
