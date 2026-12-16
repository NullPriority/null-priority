import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.committed_quantity_followups import CommittedQuantityFollowup
from quorune.rules.door_excess_life import CAPABILITY
from scripts.build_test_database import build_fixture_database
import test_nonmodal_face_mana_value as rooms


ORACLE = "1e847d69-e527-4bb9-a624-17c25ac4fed4"
NAME = "Cramped Vents // Access Maze"
REMINDER = ("\n(You may cast either half. That door unlocks on the battlefield. As a sorcery, you may "
            "pay the mana cost of a locked door to unlock it.)")


class DoorCommittedLifeTests(InheritedNativeFixture, unittest.TestCase):
    room_unlock_offer = rooms.NonmodalFaceManaValueRuntimeTests.room_unlock_offer

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "committed-door-life.sqlite3"
        fixture = path.with_suffix(".json")
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [{
            "name": NAME, "oracle_id": ORACLE, "layout": "split", "mana_cost": "{3}{B} // {5}{B}{B}",
            "cmc": 11, "type_line": "Enchantment — Room // Enchantment — Room",
            "colors": ["B"], "color_identity": ["B"], "keywords": [],
            "released_at": "2024-09-27", "legalities": {"commander": "legal"},
            "card_faces": [
                {"name": "Cramped Vents", "mana_cost": "{3}{B}", "type_line": "Enchantment — Room",
                 "colors": [], "oracle_text": "When you unlock this door, this Room deals 6 damage to target "
                 "creature an opponent controls. You gain life equal to the excess damage dealt this way." + REMINDER},
                {"name": "Access Maze", "mana_cost": "{5}{B}{B}", "type_line": "Enchantment — Room",
                 "colors": [], "oracle_text": "Once during each of your turns, you may cast a spell from your hand "
                 "by paying life equal to its mana value rather than paying its mana cost." + REMINDER},
            ],
        }], "rulings": []}), encoding="utf-8")
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "bottle-cap-blast-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Committed door life", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                  DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_own_door_excess_requires_complete_rider(self):
        self.assert_requires_capability(ORACLE, CAPABILITY)

    def cast_door(self, game, room, door, **payment):
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(row for row in actions if row.get("card") == room.ref and row.get("face") == door)
        result = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto", **payment})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)

    def test_own_door_excess_cast_targets_only_opponents_and_replays(self):
        game = self.session(762893)
        room = self.add(game.engine, NAME, zone="hand")
        friendly = self.add(game.engine, "Grizzly Bears", ref="door-friendly")
        target = self.add(game.engine, "Grizzly Bears", seat="C", ref="door-opponent")
        self.add(game.engine, "Grizzly Bears", seat="B", ref="door-second-opponent")
        self.assert_closed(game, room)
        self.prepare(game, mana={"C": 3, "B": 1})
        self.checkpoint(game)
        self.cast_door(game, room, "Cramped Vents")
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [friendly.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", [target.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.assertEqual(44, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_paid_door_excess_uses_damage_after_prevention(self):
        game = self.session(762894)
        room = self.add(game.engine, NAME, zone="hand")
        target = self.add(game.engine, "Grizzly Bears", seat="B")
        protection = self.add(game.engine, "Mending Hands", seat="B", zone="hand")
        self.add(game.engine, "Generic Bound Plains", seat="B", ref="door-prevention-mana")
        self.prepare(game, mana={"C": 8, "B": 3})
        self.checkpoint(game)
        self.cast_door(game, room, "Access Maze", reserve={"C": 3, "B": 1})
        self.assertIsNone(self.resolve(game))
        offer = self.room_unlock_offer(game, game.state.cards[room.object_id], "Cramped Vents")
        result = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.target(game, "A", [target.ref])
        self.cast_for(game, "B", protection, [target.ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.assertEqual(40, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_own_door_excess_unlocks_without_legal_targets(self):
        game = self.session(762895)
        room = self.add(game.engine, NAME, zone="hand")
        self.add(game.engine, "Grizzly Bears")
        self.prepare(game, mana={"C": 3, "B": 1})
        self.checkpoint(game)
        self.cast_door(game, room, "Cramped Vents")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("Cramped Vents",), game.state.cards[room.object_id].shared_type_doors.unlocked)
        self.assertEqual(40, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_missing_own_door_excess_life_is_detected(self):
        case = type(self)("test_own_door_excess_cast_targets_only_opponents_and_replays")
        with patch("quorune.rules.door_excess_life.committed_life", return_value=CommittedQuantityFollowup(())):
            self.assert_mutation_detected(case)
