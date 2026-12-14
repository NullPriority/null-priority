from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.preflight import semantic_preflight
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


BATTLE = "Invasion of Zendikar"
RECORD = BATTLE + " // Awakened Skyclave"


class AwakenedLandTypeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "awakened-land-type.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/awakened-land-type-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Battlefield land type", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_printed_back_face_is_exact_and_admitted_to_a_legal_commander_deck(self):
        card = self.db.lookup(RECORD, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(card, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = (node for node in ir.faces[1].nodes if node.event == "characteristics.evaluate")
                handler, = node.handlers
                self.assertEqual("source", handler["target"]["kind"])
                self.assertEqual(["battlefield"], handler["target"]["predicate"]["zones"])
                self.assertEqual([{"op": "add_types", "field": "card_types", "values": ["Land"]}],
                                 handler["modifier"]["type_operations"])

        with patch("quorune.native_rules.native.is_battlefield_source_additional_land_text", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(
                card, capability_registry=self.registry, capability_profile="commander_review",
            ).status)

        commander = "Goreclaw, Terror of Qal Sisma"
        deck = DeckDefinition("Registered Siege and land type", [
            DeckEntry(commander, 1, "commander"), DeckEntry(RECORD, 1), DeckEntry("Forest", 98),
        ], [commander])

        def row():
            return next(item for item in semantic_preflight(self.db, deck)["cards"] if item["name"] == RECORD)

        self.assertEqual("fully_playable", row()["status"])
        with patch("quorune.preflight._has_intrinsic_siege_creature_cast", return_value=False):
            self.assertIn("keyword:transform", row()["unresolved"])

    def test_draw_front_only_defense_does_not_request_battlefield_counters(self):
        game = self.session(31090124)
        siege = self.add(game.engine, RECORD, zone="library")
        self.assertIsNone(self.db.lookup(RECORD).defense)
        self.assertEqual("3", self.db.lookup(RECORD).faces[0]["defense"])
        game.engine.draw("A", 1)
        self.assertEqual("hand", siege.zone)
        self.assertNotIn("defense", siege.counters)

    def test_defeated_siege_casts_a_creature_and_adds_land_only_after_entry(self):
        game = self.session(31090123)
        battle = self.add(game.engine, BATTLE, ref="awakened-battle")
        dragon = self.add(game.engine, "Shivan Dragon", ref="awakened-battle-attacker")
        dragon.acquired_control_turn_count = -1
        battle.battle_protector = "B"
        battle.counters["defense"] = 3
        self.assert_closed(game, battle)
        self.prepare(game)
        self.checkpoint(game)
        self.assertEqual({"battle"}, set(game.engine._effective_type_parts(battle)[0]))
        self.attack(game, [(dragon, battle.ref)])
        self.until(game, lambda current: current.state.pending_decision.kind == "battle.siege_defeated")
        self.assertEqual("exile", game.state.cards[battle.object_id].zone)
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
        cast, = (action for action in options if action.get("choice") == "cast")
        result = game.act("pilot:A", {"action_id": cast["id"], "choice": "cast"})
        self.assertTrue(result.ok, result.summary)
        transformed = game.state.cards[battle.object_id]
        self.assertEqual(("stack", "Awakened Skyclave"), (transformed.zone, transformed.active_face))
        self.assertEqual({"creature"}, set(game.engine._effective_type_parts(transformed)[0]))
        self.resolve_top(game)
        transformed = game.state.cards[battle.object_id]
        self.assertEqual("battlefield", transformed.zone)
        types, subtypes, _ = game.engine._effective_type_parts(transformed)
        self.assertEqual({"creature", "land"}, set(types))
        self.assertIn("elemental", subtypes)
        self.assertEqual({"creature"}, set(game.engine._effective_type_parts(game.state.cards[dragon.object_id])[0]))
        self.assertTrue({"haste", "vigilance"} <= set(game.engine._combat_keywords(transformed)))

        self.priority(game, "A")
        ability, = [ability for ability in game.engine._activated_abilities(transformed) if ability.mana_ability]
        gain = game.act("pilot:A", {
            "action_id": f"activate:{transformed.ref}:{ability.ability_id}", "mana_choice": "R", "pay": "auto",
        })
        self.assertTrue(gain.ok, gain.summary)
        self.assertEqual(1, game.state.players["A"].mana_pool["R"])
        self.assertTrue(game.state.cards[battle.object_id].tapped)
        self.replay(game, load=True)
