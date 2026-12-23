"""Orcrist chooses an actual creature type after its equipped attacker hits."""

import scenario_protocol_fixture as scenario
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
from quorune.resolution_characteristic_model import CHOSEN_CREATURE_TYPE_TREASURE_CAPABILITY
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


ORCRIST = "Orcrist, Goblin-cleaver"


class OrcristGoblinCleaverTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "orcrist-goblin-cleaver-cards.json"]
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
        path = folder / "orcrist-goblin-cleaver.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(ORCRIST, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_orcrist_chooses_after_actual_equipped_combat_and_counts_only_controlled_matching_creatures(self):
        game = self.session(2053004)
        equipment = self.add(game.engine, ORCRIST, ref="orcrist-equipment")
        bearer = self.add(game.engine, "Grizzly Bears", ref="orcrist-bearer")
        self.add(game.engine, "Grizzly Bears", ref="orcrist-other-bear")
        self.add(game.engine, "Grizzly Bears", seat="C", ref="orcrist-opposing-bear")
        self.add(game.engine, "Giant Spider", ref="orcrist-nonmatching-spider")
        bearer.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, equipment, mana={"C": 3})
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        equip, = (row for row in actions if row["id"].startswith(f"activate:{equipment.ref}:"))
        result = game.act("pilot:A", {"action_id": equip["id"], "targets": [bearer.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.attack(game, [(bearer, "B")])
        self.until(game, lambda current: self.trigger_count(current, equipment) == 1)
        self.assertEqual(36, game.state.players["B"].life)
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        before = authoritative_state_hash(game.state)
        for principal, selected in (("pilot:B", "Bear"), ("pilot:A", "artifact")):
            self.assertFalse(game.act(principal, {"action_id": "choose", "creature_type": selected}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "creature_type": "Bear"})
        self.assertTrue(result.ok, result.summary)
        treasure = tuple(card for card in game.state.cards.values()
                         if card.zone == "battlefield" and card.is_token and "treasure" in game.engine._effective_type_parts(card)[1])
        self.assertEqual(("A", "A"), tuple(card.controller for card in treasure))
        self.replay(game, load=True)

    def test_orcrist_rejects_changed_attachment_damage_or_treasure_scope(self):
        card = self.db.lookup(ORCRIST, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status)
        node, = (node for node in ir.faces[0].nodes if CHOSEN_CREATURE_TYPE_TREASURE_CAPABILITY in node.capability_dependencies)
        self.assertEqual("damage.dealt", node.event)
        self.assertIsNone(node.target_schema)
        changed_event = compile_oracle_card(replace(card, oracle_text=card.oracle_text.replace(
            "combat damage to a player", "damage to a creature",
        )), **options)
        self.assertFalse(any(ability.event_condition == node.event_condition
                             and CHOSEN_CREATURE_TYPE_TREASURE_CAPABILITY in ability.capability_dependencies
                             for face in changed_event.faces for ability in face.nodes))
        for old, new in (("a Treasure token", "a Gold token"), ("each creature you control", "each permanent you control")):
            changed = compile_oracle_card(replace(card, oracle_text=card.oracle_text.replace(old, new)), **options)
            self.assertFalse(any(CHOSEN_CREATURE_TYPE_TREASURE_CAPABILITY in ability.capability_dependencies
                                 for face in changed.faces for ability in face.nodes))
