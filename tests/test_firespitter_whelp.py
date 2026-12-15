"""Firespitter Whelp observes one controller cast and one disjunctive qualification."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


WHELP = "Firespitter Whelp"
COMMANDER = "Isamaru, Hound of Konda"


class FirespitterWhelpTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {COMMANDER},
            "artifact-or-dragon-library-search-cards.json": {"Nameless Inversion", "Shivan Dragon"},
            "activation-result-views-cards.json": {"Memnite"},
            "fixed-stack-spell-copy-cards.json": {"Shock"},
        }
        files = [ROOT / "tests/fixtures/firespitter-whelp-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            cards = [row for row in data["cards"] if row["name"] in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "firespitter-whelp.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(WHELP, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_firespitter_qualifies_each_branch_once_from_the_controllers_real_cast(self):
        game = self.session(324077)
        source = self.add(game.engine, WHELP, ref="whelp-observer")
        ordinary = self.add(game.engine, "Memnite", zone="hand", ref="whelp-ordinary-creature")
        dragon = self.add(game.engine, "Shivan Dragon", zone="hand", ref="whelp-dragon")
        both = self.add(game.engine, "Nameless Inversion", zone="hand", ref="whelp-kindred-spell")
        noncreature = self.add(game.engine, "Shock", zone="hand", ref="whelp-noncreature")
        foreign = self.add(game.engine, "Shock", seat="B", zone="hand", ref="whelp-foreign-spell")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 5, "R": 3, "B": 1})
        game.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(game)
        life = {seat: game.state.players[seat].life for seat in "BCD"}
        self.cast_for(game, "A", ordinary, reserve={"C": 5, "R": 3, "B": 1})
        self.assertEqual(0, self.trigger_count(game, source))
        self.settle(game)
        self.cast_for(game, "A", dragon, reserve={"C": 1, "R": 1, "B": 1})
        self.assertEqual(1, self.trigger_count(game, source))
        self.settle(game)
        self.cast_for(game, "A", both, [ordinary.ref], reserve={"R": 1})
        self.assertEqual(1, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.settle(game)
        self.cast_for(game, "A", noncreature, ["A"])
        self.assertEqual(1, self.trigger_count(game, source))
        self.cast_for(game, "B", foreign, ["A"])
        self.assertEqual(1, self.trigger_count(game, source))
        self.settle(game)
        self.assertEqual({seat: baseline - 3 for seat, baseline in life.items()},
                         {seat: game.state.players[seat].life for seat in "BCD"})
        self.replay(game, load=True)

    def test_firespitter_requires_the_exact_disjunctive_cast_head(self):
        import _quorune_rules_native as native

        card = self.db.lookup(WHELP, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "spell.cast")
        self.assertEqual({"all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"any": [{"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
                     {"field": "subtypes", "op": "contains_any", "value": ["dragon"]}]},
        ]}, trigger.event_condition)
        matcher = native.native_controller_noncreature_or_dragon_cast_body
        self.assertIsNone(matcher(card.oracle_text.splitlines()[1].replace(" or Dragon", " and Dragon")))
        with patch.object(native, "native_controller_noncreature_or_dragon_cast_body", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
