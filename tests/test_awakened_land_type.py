from dataclasses import replace
import json
from quorune.preflight import _has_intrinsic_siege_creature_cast
from quorune.record import authoritative_state_hash
from quorune.rules.invasion_of_gobakhan import gobakhan_exile_play_permission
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


GOBAKHAN_FRONT = "Invasion of Gobakhan"
GOBAKHAN_BACK = "Lightshield Array"
GOBAKHAN_NAME = GOBAKHAN_FRONT + " // " + GOBAKHAN_BACK


class SiegeHandExileTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "siege.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "inherited-rule-composition-cards.json",
            "pinned-ci-backfill-part-01-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Siege", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_only_supported_permanent_backs_use_intrinsic_siege_coverage(self):
        record = self.db.lookup(GOBAKHAN_NAME)
        self.assertTrue(_has_intrinsic_siege_creature_cast(record))
        front, back = record.faces
        for shape in ({"mana_cost": "{W}"}, {"type_line": "Enchantment — Aura"}, {"type_line": "Sorcery"}):
            self.assertFalse(_has_intrinsic_siege_creature_cast(replace(record, faces=(front, {**back, **shape}))))

    def inspect(self, seed):
        game = self.session(seed)
        battle = self.add(game.engine, GOBAKHAN_NAME, zone="hand")
        victim = self.add(game.engine, "Grizzly Bears", seat="C")
        land = self.add(game.engine, "Plains", seat="B", zone="hand", ref="concealed-hand-land")
        spell = self.add(game.engine, "Murder", seat="B", zone="hand", ref="concealed-hand-instant")
        self.assert_closed(game, battle)
        self.assert_closed(game, spell)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 1, "W": 1})
        game.state.players["B"].mana_pool.update({"C": 3, "B": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", battle)
        self.assertEqual("battle.enter_protector", self.resolve(game).kind)
        self.reject(game, "A", {"action_id": "choose", "protector": "A"})
        response = game.act("pilot:A", {"action_id": "choose", "protector": "C"})
        self.assertTrue(response.ok, response.summary)
        self.target(game, "A", ["B"])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        packet = game.packet("pilot:A", full=True)["decision"]
        self.assertIn(land.ref, json.dumps(packet))
        self.assertIn(spell.ref, json.dumps(packet))
        for seat in "CD":
            self.assertNotIn("concealed-hand", json.dumps(game.packet("pilot:" + seat, full=True)))
        self.reject(game, "A", {"action_id": "choose", "cards": [land.ref]})
        self.reject(game, "B", {"action_id": "choose", "cards": [spell.ref]})
        return self.replay(game, load=True), spell, victim

    def test_inspection_decline_keeps_the_whole_hand(self):
        game, spell, _ = self.inspect(42501)
        result = game.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("hand", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_inspection_grants_only_owner_a_taxed_spell_from_exile(self):
        game, spell, victim = self.inspect(42513)
        result = game.act("pilot:A", {"action_id": "choose", "cards": [spell.ref]})
        self.assertTrue(result.ok, result.summary)
        current = game.state.cards[spell.object_id]
        self.assertEqual("exile", current.zone)
        self.assertIsNone(gobakhan_exile_play_permission(current, "A"))
        self.assertIsNotNone(gobakhan_exile_play_permission(current, "B"))
        self.cast_for(game, "B", current, [victim.ref])
        self.assertEqual(0, sum(game.state.players["B"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        self.assertIsNone(gobakhan_exile_play_permission(game.state.cards[spell.object_id], "B"))
        self.replay(game, load=True)

    def test_defeat_casts_back_then_counts_attacker_and_sacrifices_for_protection(self):
        game = self.session(42517)
        battle = self.add(game.engine, GOBAKHAN_NAME, ref="defeated-siege")
        attacker = self.add(game.engine, "Air Elemental")
        idle = self.add(game.engine, "Grizzly Bears")
        foe = self.add(game.engine, "Grizzly Bears", seat="D", ref="unprotected-bear")
        attacker.acquired_control_turn_count = -1
        battle.battle_protector = "B"
        battle.counters["defense"] = 3
        self.assert_closed(game, battle)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(attacker, battle.ref)])
        self.until(game, lambda s: s.state.pending_decision.kind == "battle.siege_defeated")
        self.assertEqual("exile", game.state.cards[battle.object_id].zone)
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
        cast, = (row for row in options if row.get("choice") == "cast")
        result = game.act("pilot:A", {"action_id": cast["id"], "choice": "cast"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        transformed = game.state.cards[battle.object_id]
        self.assertEqual(("battlefield", GOBAKHAN_BACK), (transformed.zone, transformed.active_face))
        self.until(game, lambda s: bool(s.state.stack) and s.state.stack[-1].source_object_id == battle.object_id)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[attacker.object_id].counters.get("+1/+1"))
        self.assertNotIn("+1/+1", game.state.cards[idle.object_id].counters)
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = (row["id"] for row in actions if row["id"].startswith(f"activate:{transformed.ref}:"))
        result = game.act("pilot:A", {"action_id": action})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", game.state.cards[battle.object_id].zone)
        self.assertIsNone(self.resolve(game))
        for card in (attacker, idle):
            self.assertTrue({"hexproof", "indestructible"} <= set(game.engine._combat_keywords(game.state.cards[card.object_id])))
        self.assertNotIn("hexproof", game.engine._combat_keywords(game.state.cards[foe.object_id]))
        self.replay(game, load=True)
