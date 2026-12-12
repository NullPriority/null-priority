"""Expensive Taste gives only its caster the original private top-exile play grants."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.opponent_library_exile_model import TARGET_OPPONENT_PRIVATE_TOP_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.opponent_library_exile_triggers import library_exile_trigger_node_capabilities
from quorune.rules.private_opponent_top_exile import current_private_top_exile_permission
from scripts.build_test_database import build_fixture_database


SOURCE = "Decadent Dragon // Expensive Taste"
ADVENTURE = "Expensive Taste"


class DecadentDragonTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "decadent-dragon-cards.json"]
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
        path = folder / "decadent-dragon.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(SOURCE, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_expensive_taste_only_lets_the_caster_play_hidden_land_and_spell_using_normal_mana(self):
        game = self.session(4060307)
        source = self.add(game.engine, SOURCE, zone="hand", ref="taste-source")
        land = self.add(game.engine, "Forest", seat="B", zone="library", ref="taste-hidden-land")
        spell = self.add(game.engine, "Grizzly Bears", seat="B", zone="library", ref="taste-hidden-spell")
        self.assert_closed(game, source)
        self.prepare(game, mana={"B": 1, "C": 5})
        owner_library = game.state.players["B"].zones["library"]
        for card in (land, spell):
            owner_library.remove(card.object_id)
            owner_library.append(card.object_id)
        self.checkpoint(game)
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row.get("card") == source.ref and row.get("face") == ADVENTURE)
        command = {"action_id": offer["id"], "face": ADVENTURE, "targets": ["B"], "pay": "auto", "reserve": {"C": 1}}
        if offer.get("cost_options"):
            command["cost_option"] = offer["cost_options"][0]["id"]
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertEqual("A", game.state.cards[source.object_id].annotations["adventure_cast_permission"]["player"])
        for original in (land, spell):
            card = game.state.cards[original.object_id]
            self.assertEqual(("exile", True, ["A"]), (card.zone, card.face_down, card.known_to))
            permission = current_private_top_exile_permission(game.state, "A", card)
            self.assertTrue(permission["allow_spell"] and permission["allow_land"])
            self.assertFalse(permission.get("allow_any_mana_type", False))
            self.assertIsNone(current_private_top_exile_permission(game.state, "B", card))
        owner_view = json.dumps(game.packet("pilot:B", full=True))
        spectator_view = json.dumps(game.packet("spectator", full=True))
        for private_name in ("Forest", "Grizzly Bears"):
            self.assertNotIn(private_name, owner_view)
            self.assertNotIn(private_name, spectator_view)

        game = self.replay(game, load=True)
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse(any(row.get("card") == spell.ref and row["id"].startswith("cast:") for row in actions))
        play, = (row for row in actions if row["id"] == f"play-land:{land.ref}")
        result = game.act("pilot:A", {"action_id": play["id"]})
        self.assertTrue(result.ok, result.summary)
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        mana, = (row for row in actions if row.get("mana_ability") and land.ref in row["id"])
        result = game.act("pilot:A", {"action_id": mana["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.cast_for(game, "A", spell)
        self.resolve_top(game)
        live = game.state.cards[spell.object_id]
        self.assertEqual(("battlefield", "B", "A", False), (live.zone, live.owner, live.controller, live.face_down))
        self.assertNotIn("private_top_exile_play", live.annotations)
        self.replay(game, load=True)

    def test_expensive_taste_kills_public_exile_and_target_scope_mutations(self):
        card = self.db.lookup(SOURCE, fuzzy=False)
        opts = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **opts)
        self.assertEqual("exact", ir.status)
        node, = (node for face in ir.faces for node in face.nodes if TARGET_OPPONENT_PRIVATE_TOP_CAPABILITY in node.capability_dependencies)
        for altered in ({**node.target_schema, "player_relation": "any"}, {**node.target_schema, "count": 2}):
            self.assertEqual((), library_exile_trigger_node_capabilities(
                effects=node.effects, target_schema=altered, mechanic_ids=node.mechanics, cost_schema=None,
            ))
        adventure = card.faces[1]
        text = adventure["oracle_text"]
        for old, new in (("two cards", "three cards"), (" face down", ""), ("target opponent", "target player")):
            mutation = replace(card, faces=(card.faces[0], {**adventure, "oracle_text": text.replace(old, new)}))
            result = compile_oracle_card(mutation, **opts)
            self.assertFalse(any(TARGET_OPPONENT_PRIVATE_TOP_CAPABILITY in ability.capability_dependencies
                                 for face in result.faces for ability in face.nodes))
