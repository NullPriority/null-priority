"""Physical insert identity and price checks at the placement boundary."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

import test_source_name_sticker as fixture
import test_impl248_30 as composite
from inherited_composition_fixture import InheritedNativeFixture
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules.name_stickers import (
    ACCESS, Marker, MarkerKind, NameSticker, StickerInstruction, StickerMove, access,
    limited_registration, placement_choices, printed_grants, registration, resolve_sticker,
    revealed_sheets, stickered, unused_slots,
)

SHEET = "366e0a62-ff95-48d1-bc63-7995a393bc34"


class InsertTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(fixture.SourceNameStickerTests.setUpClass.__func__)
    make_deck = staticmethod(fixture.SourceNameStickerTests.make_deck)

    def test_catalog_drift(self):
        original = self.db.by_oracle_id(SHEET)
        for text in (original.oracle_text.replace("{TK}{TK}{TK} — Vigilance", "{TK} — Vigilance"),
                     original.oracle_text.replace("reach", "flying"), original.oracle_text.replace("2/4", "4/2")):
            changed = replace(original, oracle_text=text)
            catalog = SimpleNamespace(lookup=lambda name, fuzzy: changed if name == original.name
                                      else self.db.lookup(name, fuzzy=fuzzy))
            with self.assertRaisesRegex(GameRuleError, "Printed sticker"):
                registration(catalog, self.deck, seed=1, seat="A")

    def test_inserts(self):
        private = fixture.HOT_DOG_SLOT.split(":")[0]
        pool = [SHEET, private, SHEET]
        for bad in ([SHEET] * 3, pool + [private], [fixture.MYR_SLOT.split(":")[0]]):
            with self.assertRaises(GameRuleError):
                limited_registration(opened=pool, chosen=bad)
        data = limited_registration(opened=pool, chosen=[SHEET, SHEET])
        player = SimpleNamespace(stats={ACCESS: data})
        self.assertNotIn(private, str(access(player)))
        self.assertEqual(2, len(revealed_sheets(player)["chosen"]))
        state = SimpleNamespace(players={"A": player}, cards={})
        slots = unused_slots(state, "A")
        self.assertEqual(len(slots), len({slot.key for slot in slots}))
        for slot in slots:
            self.assertEqual(slot, type(slot).parse(slot.key))
        for key in (SHEET + "~1:0", SHEET + "~4:0"):
            with self.assertRaises(ValueError):
                NameSticker.parse(key)
        data["schema_version"] = 2
        with self.assertRaises(ValueError):
            access(player)

    def test_paid_grants(self):
        game = self.session(74234331)
        player = game.state.players["A"]
        player.stats[ACCESS] = limited_registration(opened=[SHEET]*2, chosen=[SHEET]*2)
        first = self.add(game.engine, fixture.SOURCE, ref="one")
        other = self.add(game.engine, fixture.SOURCE, ref="two")
        marker = Marker(SHEET, MarkerKind.ABILITY, 1, 2)
        duplicate = Marker(SHEET, MarkerKind.ABILITY, 1)
        player.energy = 10
        player.counters["ticket"] = 2
        instruction = StickerInstruction("A", first.object_id, first.logical_object_id, marker)
        before = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            resolve_sticker(game.engine, instruction)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game.state.players["A"].counters["ticket"] = 3
        self.assertIsNone(resolve_sticker(game.engine, replace(instruction, owner="B")))
        placed = resolve_sticker(game.engine, instruction)
        self.assertNotIn("ticket", game.state.players["A"].counters)
        self.assertIn(duplicate, unused_slots(game.state, "A"))
        self.assertNotIn(marker, unused_slots(game.state, "A"))
        self.assertEqual(("Vigilance", "Reach"), printed_grants(Marker.parse(marker.key)))
        for grant in printed_grants(marker):
            self.assertIn(grant, game.engine._effective_card_data(game.state.cards[first.object_id])["keywords"])
        move = StickerInstruction("A", other.object_id, other.logical_object_id, marker,
                                  StickerMove(first.object_id, first.logical_object_id, placed.timestamp))
        resolve_sticker(game.engine, move)
        self.assertFalse(stickered(game.state.cards[first.object_id]))
        self.checkpoint(game)
        game = self.replay(game, load=True)
        self.assertTrue(stickered(game.state.cards[other.object_id], sticker=marker))
        with self.assertRaises(GameRuleError):
            resolve_sticker(game.engine, move)
        game.engine.move_card(other.object_id, "hand", reason="release")
        self.assertFalse(stickered(game.state.cards[other.object_id]))
        self.assertIn(marker, unused_slots(game.state, "A"))


class CarrierTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(composite.MeldStickers.setUpClass.__func__)
    pair = composite.MeldStickers.pair

    def test_carrier(self):
        game, root, partner, _ = self.pair()
        marker = NameSticker(composite.SHEET, 0)
        self.assertIn(marker, placement_choices(game.state, "A", root))
        resolve_sticker(game.engine, StickerInstruction(
            "A", root.object_id, root.logical_object_id, marker, position=0, announcer=root.controller))
        composite.ZoneTransitionOwner(game.engine).depart_composition(
            root.object_id, "graveyard", physical_order=(root.object_id, partner.object_id),
            actor="B", chooser="A", reason="split",
            sticker_successor=composite.StickerSuccessor("A", root.logical_object_id, partner.logical_object_id))
        self.assertTrue(stickered(game.state.cards[partner.object_id], sticker=marker))
        self.assertFalse(stickered(game.state.cards[root.object_id]))
