import unittest
from types import SimpleNamespace as NS

from quorune.compiled_kicker import _matches_printed_kicker
from quorune.errors import GameRuleError
from quorune.model import CardInstance, PlayerState
from quorune.rules import name_stickers as slots


class DeclarationTests(unittest.TestCase):
    sheet = "481c3bfe-2293-447d-aa03-3ea6ed9321aa"

    def test_repair284_declaration_DeclarationTests_registration(self):
        name = slots.NAME_STICKER_SHEETS[self.sheet][0]
        db = NS(lookup=lambda *args, **kwargs: NS(name=name, oracle_id=self.sheet))
        deck = NS(entries=[NS(board=board, name=name, quantity=1) for board in ("main", "stickers")])
        with self.assertRaisesRegex(GameRuleError, "game card"):
            slots.registration(db, deck, seed=1, seat="A")
        pool = [self.sheet] * 2
        reveal = slots.limited_registration(opened=pool, chosen=pool)
        owner = NS(stats={slots.ACCESS: reveal})
        self.assertEqual(slots.access(owner, opened=pool), reveal)
        with self.assertRaises(ValueError):
            slots.access(owner, opened=pool[:1])
        class Alias(str):
            pass
        reveal["registered"][0] = Alias(self.sheet)
        with self.assertRaises(ValueError):
            slots.access(owner, opened=pool)

    def test_repair284_declaration_DeclarationTests_inventory(self):
        owner = PlayerState("A", "Alice")
        owner.stats[slots.ACCESS] = slots.limited_registration(opened=[self.sheet], chosen=[self.sheet])
        card = CardInstance("A", "target", "o", "Stone", "A", "B", "battlefield")
        state = NS(cards={"A": card}, players={"A": owner, "B": PlayerState("B", "Bob")})
        markers = [m for m in slots.sheet_slots(self.sheet) if isinstance(m, slots.Marker)]
        flying = slots.Marker(self.sheet, slots.MarkerKind.ABILITY, 1)
        for seat in ("B", "unknown"):
            command = slots.StickerInstruction(seat, card.object_id, card.logical_object_id, flying)
            if seat == "B":
                self.assertIsNone(slots.resolve_sticker(NS(state=state), command))
            else:
                with self.assertRaises(GameRuleError):
                    slots.resolve_sticker(NS(state=state), command)
        state.players["B"].counters["ticket"] = 3
        self.assertNotIn(flying, slots.placement_choices(state, "A", card))
        owner.counters["ticket"] = 3
        self.assertIn(flying, slots.placement_choices(state, "A", card))
        card.annotations[slots.PLACEMENTS] = [
            slots.MarkerPlacement(m, i).to_dict() for i, m in enumerate(markers, 1)]
        self.assertNotIn(flying, slots.unused_slots(state, "A"))
        for i, marker in enumerate(markers, 1):
            self.assertTrue(slots.stickered(card, sticker=marker, timestamp=i))
            self.assertFalse(slots.stickered(card, sticker=marker, timestamp=i + 1))
            fact, = slots.printed_markers(card, visible_slots={marker.key})
            self.assertEqual(fact["sticker"], marker.key)
            self.assertEqual("power" in fact, marker.kind is slots.MarkerKind.STATS)
            self.assertEqual("abilities" in fact, marker.kind is slots.MarkerKind.ABILITY)
            if marker == flying:
                self.assertEqual(fact["abilities"], ["Flying"])
            if marker.kind is slots.MarkerKind.ART:
                self.assertEqual(set(fact), {"sticker", "kind"})
        with self.assertRaises(ValueError):
            slots.printed_markers(card, visible_slots="prefix" + flying.key)
        card.annotations.clear()
        self.assertFalse(slots.stickered(card))

    def test_kicker(self):
        spec = NS(line_index=1, ability_id="ab2", oracle_line="Kicker {1}")
        record = NS(keywords=["Kicker"], oracle_text="Flying\nKicker {1}")
        self.assertTrue(_matches_printed_kicker(record, spec))
        record.oracle_text = "Sticker\nKicker {1}"
        self.assertFalse(_matches_printed_kicker(record, spec))
