"""Original Room quotes and payment through the common special-action path."""

from dataclasses import replace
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
from quorune.replacement.immutable import freeze_value, thaw_value
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.room_unlock import build_room_unlock_offers
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.shared_type_doors import SharedTypeDoors
from scripts.build_test_database import build_fixture_database


class RoomUnlockDiscountWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "cooperage.json"
        common = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "keywords": [], "colors": [], "color_identity": []}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000901110", "name": "Door Accountant",
             "mana_cost": "{2}", "cmc": 2, "type_line": "Creature — Artificer", "power": "1", "toughness": "1",
             "oracle_text": "Unlock costs you pay cost {2} less."},
            {"oracle_id": "00000000-0000-4000-8000-000000901210", "name": "Timber Hall // Kiln Annex", "layout": "split",
             "type_line": "Enchantment — Room // Enchantment — Room", "mana_cost": "{1} // {3}{R}", "cmc": 5,
             "colors": ["R"], "color_identity": ["R"], "card_faces": [
                {"name": "Timber Hall", "type_line": "Enchantment — Room", "mana_cost": "{1}", "colors": [], "oracle_text": ""},
                {"name": "Kiln Annex", "type_line": "Enchantment — Room", "mana_cost": "{3}{R}", "colors": ["R"], "oracle_text": ""}]},
            {"oracle_id": "00000000-0000-4000-8000-000000901211", "name": "Unrelated Workbench",
             "mana_cost": "{1}", "cmc": 1, "type_line": "Artifact", "oracle_text": "{3}: Add {C}."},
            {"oracle_id": "00000000-0000-4000-8000-000000901212", "name": "Unrelated Chores",
             "mana_cost": "{3}{R}", "cmc": 4, "type_line": "Sorcery", "colors": ["R"], "color_identity": ["R"],
             "oracle_text": "Draw a card."},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        path = folder / "cooperage.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Door Accountant", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _world(self, undo, *, count, foreign=True):
        game = self.session(901110 + count + undo)
        installed = self.add(game.engine, "Timber Hall // Kiln Annex", ref="CURRENT-ROOM")
        installed.shared_type_doors = SharedTypeDoors(("Timber Hall", "Kiln Annex"), ("Timber Hall",))
        fresh = self.add(game.engine, "Timber Hall // Kiln Annex", zone="hand", ref="FRESH-ROOM")
        ordinary = self.add(game.engine, "Unrelated Chores", zone="hand")
        activate = self.add(game.engine, "Unrelated Workbench")
        sources = [self.add(game.engine, "Door Accountant", ref=f"DISCOUNT-{index}") for index in range(count)]
        if foreign:
            other = self.add(game.engine, "Door Accountant", seat="B", ref="OTHER-SOURCE")
            self.assert_closed(game, other)
        for card in (installed, ordinary, activate, *sources):
            self.assert_closed(game, card)
        self.prepare(game, mana={"R": 1} if undo else {"C": 3, "R": 1})
        self.checkpoint(game)
        return game, installed, fresh, ordinary, activate, sources

    def test_room_price_keeps_color_and_controller_filters_and_replays(self):
        for count, expected in ((0, (3, "{3}{R}")), (1, (1, "{1}{R}")), (2, (0, "{R}"))):
            with self.subTest(providers=count):
                game, room, _, _, _, _ = self._world(False, count=count)
                quote, = build_room_unlock_offers(game.engine, "A", room)
                payload = quote.to_dict()
                self.assertEqual((expected[0], 1, expected[1]), (payload["requirements"]["GENERIC"], payload["requirements"]["R"], payload["cost"]))
                self.assertEqual(f"Unlock Kiln Annex for {expected[1]}", payload["label"])
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", {"action_id": payload["id"], "pay": "auto"}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", {"action_id": payload["id"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                current = game.state.cards[room.object_id]
                self.assertFalse(current.shared_type_doors.locked)
                self.assertEqual((3 - expected[0], 0), (game.state.players["A"].mana_pool["C"], game.state.players["A"].mana_pool["R"]))
                self.replay(game, load=True)

    def test_discount_does_not_apply_to_ordinary_ability_or_cast(self):
        game, room, fresh, ordinary, activate, _ = self._world(True, count=2)
        offer, = build_room_unlock_offers(game.engine, "A", room)
        self.assertEqual(0, offer.to_dict()["requirements"]["GENERIC"])
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse(any(row["id"].startswith(f"activate:{activate.ref}:") for row in actions))
        self.assertFalse(any(row.get("card") == ordinary.ref for row in actions))
        self.assertFalse(any(row.get("card") == fresh.ref and row.get("face") == "Kiln Annex" for row in actions))

    def test_malformed_room_modifier_and_stale_reducer_cannot_discount_a_new_quote(self):
        game, room, _, _, _, sources = self._world(True, count=2)
        before = build_room_unlock_offers(game.engine, "A", room)
        self.assertEqual(1, len(before))
        source = sources[0]
        program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        corrupted, = thaw_value(freeze_value(program.handlers))
        corrupted["modifier"]["controller_relation"] = "any"
        with self.assertRaisesRegex(SemanticNodeError, "Room unlock applies only to the controller"):
            replace(program, handlers=(corrupted,))
        source.phased_out = True
        self.assertEqual((), build_room_unlock_offers(game.engine, "A", room))

    def test_mutation_dropping_the_current_provider_removes_the_real_discount_offer(self):
        game, room, _, _, _, _ = self._world(True, count=2)
        self.assertEqual(1, len(build_room_unlock_offers(game.engine, "A", room)))
        with patch("quorune.semantic_runtime.current_ability_components.program_is_current_on_source", return_value=False) as changed:
            self.assertEqual((), build_room_unlock_offers(game.engine, "A", room))
        self.assertGreater(changed.call_count, 0)
