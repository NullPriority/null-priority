"""River Kelpie watches all graveyards through the normalized entry event."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


KELPIE = "River Kelpie"


class RiverKelpieTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "river-kelpie-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            cards = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in cards}
            ids = {card["oracle_id"] for card in cards}
            document["cards"] = cards
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "river-kelpie.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(KELPIE, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_river_kelpie_draws_for_its_own_return_and_an_opponents_graveyard_but_not_hand_entry(self):
        game = self.session(6040602)
        source = self.add(game.engine, KELPIE, zone="graveyard", ref="kelpie-original")
        from_hand = self.add(game.engine, "Grizzly Bears", zone="hand", ref="kelpie-bear-hand")
        from_graveyard = self.add(game.engine, "Grizzly Bears", seat="C", zone="graveyard", ref="kelpie-bear-graveyard")
        artifact = self.add(game.engine, "Sol Ring", zone="graveyard", ref="kelpie-artifact-graveyard")
        reanimates = tuple(self.add(game.engine, "Reanimate", zone="hand", ref=f"kelpie-return-{index}")
                           for index in range(2))
        refurbish = self.add(game.engine, "Refurbish", zone="hand", ref="kelpie-return-artifact")
        spells = (*reanimates, refurbish)
        for card in (source, from_hand, *spells):
            self.assert_closed(game, card)
        self.prepare(game, mana={"B": 2, "C": 4, "G": 1, "W": 1})
        self.checkpoint(game)
        for spell, entrant in zip(spells, (source, from_graveyard, artifact), strict=True):
            self.cast_for(game, "A", spell, [game.state.cards[entrant.object_id].ref])
            self.resolve_top(game)
            obj = game.state.cards[entrant.object_id]
            trigger, = tuple(game.state.stack)
            self.assertEqual(("battlefield", "A"), (obj.zone, obj.controller))
            self.assertEqual((source.object_id, "A", "graveyard"),
                             (trigger.source_object_id, trigger.controller, trigger.context["from"]))
            drawn = len(game.state.players["A"].zones["hand"])
            game = self.replay(game, load=True)
            self.resolve_top(game)
            self.assertEqual(drawn + 1, len(game.state.players["A"].zones["hand"]))
        self.cast_for(game, "A", from_hand)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[from_hand.object_id].zone)
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game, load=True)

    def test_river_kelpie_retains_the_exact_unrestricted_origin_and_original_sibling_nodes(self):
        card = self.db.lookup(KELPIE, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(card)
        self.assertEqual("exact", ir.status)
        entry, = (node for node in ir.faces[0].nodes if node.event == "permanent.enter")
        self.assertEqual({"field": "from", "op": "eq", "value": "graveyard"}, entry.event_condition)
        self.assertEqual(({"op": "draw", "player": "$controller", "count": 1, "private": True},), entry.effects)
        self.assertIsNone(entry.target_schema)
        self.assertIn("trigger.event.qualified_zone_change", entry.capability_dependencies)
        self.assertIn("spell.cast", {node.event for node in ir.faces[0].nodes})
        for old, new in (("from a graveyard", "from exile"), ("another permanent", "another spell")):
            mutation = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_card(mutation).status)
