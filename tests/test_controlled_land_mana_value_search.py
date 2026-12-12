"""Private search resolution uses the original controller's live land count."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.controlled_land_mana_value_search import (
    CAPABILITY, FIELD, TEMPLATE, ControlledLandManaValueSearch, controlled_land_mana_value_capabilities,
)
from scripts.build_test_database import build_fixture_database


BESEECH = "Beseech the Queen"


class ControlledLandManaValueSearchTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "controlled-land-mana-value-search-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            document["cards"] = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in document["cards"]}
            ids = {card["oracle_id"] for card in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "controlled-land-search.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(BESEECH, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_beseech_the_queen_uses_live_control_and_reveals_only_the_selected_card(self):
        game = self.session(311397)
        spell = self.add(game.engine, BESEECH, zone="hand", ref="beseech-spell")
        answer = self.add(game.engine, "Boomerang", seat="B", zone="hand", ref="beseech-answer")
        self.add(game.engine, "Generic Bound Plains", ref="beseech-retained-land")
        removed = self.add(game.engine, "Generic Bound Plains", ref="beseech-bounced-land")
        self.add(game.engine, "Generic Bound Plains", seat="B", ref="beseech-opponent-land")
        eligible = self.add(game.engine, "Giant Growth", zone="library", ref="beseech-eligible")
        higher = self.add(game.engine, "Grizzly Bears", zone="library", ref="beseech-too-expensive")
        self.assert_closed(game, spell)
        self.assert_closed(game, answer)
        self.prepare(game, mana={"B": 3})
        game.state.players["B"].mana_pool.update({"U": 2})
        self.checkpoint(game)
        offer = self.action(game, "A", spell)
        price, = (row for row in offer["cost_options"] if row["requirements"].get("B", 0) == 3
                  and row["requirements"].get("GENERIC", 0) == 0)
        cast = game.act("pilot:A", {"action_id": offer["id"], "cost_option": price["id"], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.cast_for(game, "B", answer, [removed.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[removed.object_id].zone)
        self.assertEqual("semantic.search", self.resolve(game).kind)
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual({"mana_value": {"maximum": 1}}, ctx["search_spec"]["selector"])
        schema = ctx["legal_actions"][0]["choice_schema"]
        self.assertIn(eligible.ref, schema["legal_refs"])
        self.assertNotIn(higher.ref, schema["legal_refs"])
        for seat in "BCD":
            packet = game.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(eligible.ref, json.dumps(packet))
            self.assertNotIn(higher.ref, json.dumps(packet))
        before = authoritative_state_hash(game.state)
        for seat, invalid in (("B", eligible), ("A", higher)):
            result = game.act("pilot:" + seat, {"action_id": "choose", "search_cards": [invalid.ref]})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        shuffles = game.state.players["A"].stats.get("shuffle_count", 0)
        result = game.act("pilot:A", {"action_id": "choose", "search_cards": [eligible.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[eligible.object_id].zone)
        self.assertEqual("library", game.state.cards[higher.object_id].zone)
        self.assertEqual(shuffles + 1, game.state.players["A"].stats["shuffle_count"])
        public_search = next(event for event in reversed(game.state.events) if event.code == "library.search")
        self.assertTrue(public_search.details["revealed"])
        self.assertEqual([eligible.ref], list(public_search.details["objects"]))
        self.replay(game, load=True)

    def test_beseech_the_queen_kills_grammar_and_wire_mutations(self):
        original = self.db.lookup(BESEECH, fuzzy=False)

        def compile_record(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_record(original)
        self.assertEqual("exact", ir.status)
        node, = ir.faces[0].nodes
        self.assertEqual(TEMPLATE, node.template_id)
        self.assertIn(CAPABILITY, node.capability_dependencies)
        self.assertNotEqual("exact", compile_record(replace(
            original, oracle_text=original.oracle_text.replace("lands you control", "lands you own"),
        )).status)
        with patch("_quorune_rules_native.native_controlled_land_mana_value_search", return_value=False):
            self.assertNotEqual("exact", compile_record(original).status)
        raw = ControlledLandManaValueSearch().effect()
        for mutated in ({**raw, FIELD: True}, {**raw, "destination": "battlefield"}, {**raw, "reveal": False}):
            self.assertEqual((), controlled_land_mana_value_capabilities(mutated, None))
