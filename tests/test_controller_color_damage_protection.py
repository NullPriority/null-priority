"""Exercise independent hexproof and colored damage prevention through the same spell."""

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
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.controller_color_damage_protection import (
    CAPABILITY, TEMPLATE, controller_color_damage_protection_node_capabilities,
)
from scripts.build_test_database import build_fixture_database


SURGE = "Surge of Salvation"


class ControllerColorDamageProtectionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "controller-color-damage-protection-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            document["cards"] = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in document["cards"]}
            ids = {card["oracle_id"] for card in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "controller-color-damage-protection.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(SURGE, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_surge_of_salvation_grants_hexproof_and_prevents_nontargeted_red_damage_to_its_creatures(self):
        game = self.session(311671)
        surge = self.add(game.engine, SURGE, zone="hand", ref="surge-source")
        sweep = self.add(game.engine, "Pyroclasm", seat="B", zone="hand", ref="surge-sweep")
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="surge-bolt")
        mountain = self.add(game.engine, "Mountain", seat="B", ref="surge-response-mana")
        our_creature = self.add(game.engine, "Grizzly Bears", ref="surge-protected-creature")
        other_creature = self.add(game.engine, "Grizzly Bears", seat="C", ref="surge-unprotected-creature")
        self.assert_closed(game, surge)
        self.prepare(game, actor="B", active="B", mana={"C": 1, "R": 1})
        game.state.players["A"].mana_pool["W"] = 1
        self.checkpoint(game)
        self.cast_for(game, "B", sweep)
        self.cast_for(game, "A", surge)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertIn("Hexproof", game.engine._effective_card_data(game.state.cards[our_creature.object_id])["keywords"])
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        mana, = (row for row in actions if mountain.ref in row["id"] and row.get("mana_ability"))
        tapped = game.act("pilot:B", {"action_id": mana["id"], "pay": "auto"})
        self.assertTrue(tapped.ok, tapped.summary)
        offer = self.action(game, "B", bolt)
        before = authoritative_state_hash(game.state)
        for target in ("A", our_creature.ref):
            result = game.act("pilot:B", {"action_id": offer["id"], "targets": [target], "pay": "auto"})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[our_creature.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[other_creature.object_id].zone)
        self.replay(game, load=True)

    def test_surge_of_salvation_kills_modified_scope_and_order(self):
        row = self.db.lookup(SURGE, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(row)
        self.assertEqual("exact", ir.status)
        node, = ir.faces[0].nodes
        self.assertEqual(TEMPLATE, node.template_id)
        self.assertIn(CAPABILITY, node.capability_dependencies)
        changed = replace(row, oracle_text=row.oracle_text.replace("black and/or red", "black and/or blue"))
        self.assertNotEqual("exact", compile_card(changed).status)
        player, permanents, shield = node.effects
        for effects in ((permanents, player, shield), (player, permanents, {**shield, "subject": "$target.0"})):
            self.assertFalse(controller_color_damage_protection_node_capabilities(
                effects=effects, target_schema=None, mechanic_ids=node.mechanics,
            ))
