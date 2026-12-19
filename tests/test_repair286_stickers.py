import unittest
from types import SimpleNamespace as NS

from quorune.rules import name_stickers as st
from quorune.compiled_kicker import KickerSource
from quorune.paired_kicker import PAIRED_KICKER_PAID_FIELD
from quorune.rules.casting.additional_tap_costs import reject_unbound_cast_declarations


class StickerTests(unittest.TestCase):
    sheet = "481c3bfe-2293-447d-aa03-3ea6ed9321aa"

    def test_board(self):
        entry = NS(board="main", name="ordinary")
        deck = NS(entries=[entry])
        self.assertIsNone(st.registration(None, deck, seed=1, seat="A"))
        entry.name = st.NAME_STICKER_SHEETS[self.sheet][0].upper()
        with self.assertRaises(st.GameRuleError):
            st.registration(None, deck, seed=1, seat="A")

    def test_repair286_stickers_StickerTests_inventory(self):
        pool = [self.sheet] * 2
        player = NS(stats={st.ACCESS: st.limited_registration(opened=pool, chosen=pool)})
        with self.assertRaises(ValueError):
            st.access(player, opened=pool[:1])
        state = NS(players={"A": player}, cards={})
        slots = st.unused_slots(state, "A")
        self.assertEqual(len(slots), len(set(slot.key for slot in slots)))
        for index in (1, 2):
            marker = st.Marker(self.sheet, st.MarkerKind.ART, 0, index)
            state.cards[index] = NS(owner="A", zone="battlefield", annotations={
                st.PLACEMENTS: [st.MarkerPlacement(marker, 1).to_dict()]})
            if index == 1:
                self.assertNotIn(marker, st.unused_slots(state, "A"))
        with self.assertRaises(ValueError):
            st.unused_slots(state, "A")

    def test_repair286_stickers_StickerTests_inspection(self):
        markers = [st.Marker(self.sheet, kind, slot) for kind, slot in (
            (st.MarkerKind.ART, 0), (st.MarkerKind.ABILITY, 1), (st.MarkerKind.STATS, 0))]
        card = NS(zone="battlefield", annotations={st.PLACEMENTS: [
            st.MarkerPlacement(marker, i).to_dict() for i, marker in enumerate(markers, 1)]})
        self.assertTrue(st.stickered(card))
        self.assertEqual([m.key for m in markers], [r["sticker"] for r in st.placement_view(card)])
        art, ability, stats = st.printed_markers(card)
        self.assertEqual({"kind": "art", "sticker": markers[0].key}, art)
        self.assertEqual(["Flying"], ability["abilities"])
        self.assertEqual((1, 4), (stats["power"], stats["toughness"]))
        self.assertEqual([art], st.printed_markers(card, visible_slots=[markers[0].key]))
        card.annotations.clear()
        self.assertFalse(st.stickered(card))
        self.assertEqual([], st.printed_markers(card))

    def test_repair286_stickers_StickerTests_receipts(self):
        obj = NS(object_id="a", oracle_id="o")
        host = NS(state=NS(cards={"a": obj}))
        def source(**fields):
            context = dict(event="spell.cast", object_id="a", logical_object_id="a@1",
                           controller="A", stack="s", kicked=True, **fields)
            return KickerSource.from_cast(host, obj, context, controller="A", source_object_id="a")
        self.assertEqual("a@1", source(schema_version=10, kicker_fingerprint="f"*64).logical_object_id)
        for version in (False, 9, 11, "10"):
            with self.assertRaises(ValueError):
                source(schema_version=version)
        with self.assertRaises(ValueError):
            source(schema_version=8, **{PAIRED_KICKER_PAID_FIELD: {}})

    def test_conditional(self):
        reject_unbound_cast_declarations({"label": "Sticker kicker", "ability_id": "kicker"})
        for key in ("mechanic_id", "handler_id", "ability_id", "cost_id"):
            with self.assertRaisesRegex(ValueError, "Sticker kicker"):
                reject_unbound_cast_declarations({"costs": [{key: "mana+sticker-kicker:1"}]})
