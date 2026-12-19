"""Disclosure lifetimes and physical sticker visibility at the projection boundary."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
import test_hand_reveal_scope as reveal
import test_source_name_sticker as stickers
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.name_stickers import (
    Marker, MarkerKind, NameSticker, StickerInstruction, placement_choices, resolve_sticker,
)


class DisclosureTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    fixture = reveal.HandRevealScopeTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    session = fixture.session
    add = fixture.add
    checkpoint = fixture.checkpoint
    resolve = fixture.resolve
    replay = fixture.replay
    fund = fixture.fund
    offered = fixture.offered
    cast_revealing = fixture.cast_revealing

    def test_cost_duration_ends_for_spectator_despite_seat_memory(self):
        game, shown, hidden = self.cast_revealing()
        for branch in (game, self.replay(game, load=True)):
            view = StateProjector(self.db, branch.state)
            hand = view._hand_summary("A", "spectator", set())
            self.assertEqual([shown.ref], [row["id"] for row in hand["known_hand"]])
            self.assertFalse(view._card_visible(branch.state.cards[hidden.object_id], "spectator"))
            self.resolve(branch)
            view = StateProjector(self.db, branch.state)
            self.assertEqual({}, view._hand_summary("A", "spectator", set()))
            self.assertTrue(view._card_visible(branch.state.cards[shown.object_id], "pilot:C"))

    def test_cost_copy_and_returned_card_do_not_extend_disclosure(self):
        from copy import deepcopy

        game, shown, _ = self.cast_revealing()
        original = game.state.stack.pop()
        copied = deepcopy(original)
        copied.ref += "-COPY"
        game.state.stack.append(copied)
        view = StateProjector(self.db, game.state)
        self.assertFalse(view._card_visible(shown, "spectator"))
        game.state.stack[:] = [original]
        self.assertTrue(view._card_visible(shown, "spectator"))
        game.engine.move_card(shown.object_id, "graveyard", reason="end incarnation")
        game.engine.move_card(shown.object_id, "hand", reason="fresh incarnation")
        current = game.state.cards[shown.object_id]
        self.assertFalse(StateProjector(self.db, game.state)._card_visible(current, "spectator"))

    def test_selected_face_uses_its_indicator_without_parent_colors(self):
        game = self.session(2470902)
        card = self.add(game.engine, "Goldmeadow Stalwart", ref="indicator")
        record = self.db.by_oracle_id(card.oracle_id)
        card.active_face = "Other side"
        for values, expected in (({"color_indicator": ["R"]}, ["R"]),
                                 ({"colors": [], "colors_explicit": True}, [])):
            face = {"name": card.active_face, "type_line": "Creature", "mana_cost": "", **values}
            synthetic = replace(record, faces=(face,), colors=("W",))
            view = StateProjector(SimpleNamespace(by_oracle_id=lambda _: synthetic), game.state)
            self.assertEqual(expected, view._read_effective_display(card)["colors"])

    def test_old_controller_memory_cannot_grant_a_look(self):
        game = self.session(2470901)
        card = self.add(game.engine, "Goldmeadow Stalwart", ref="down")
        card.face_down = True
        card.phased_out = True
        card.controller = "B"
        card.known_to = ["A"]
        card.revealed_to = ["A"]
        view = StateProjector(self.db, game.state)
        self.assertTrue(view._card_visible(card, "pilot:B"))
        self.assertFalse(view._card_visible(card, "pilot:A"))
        self.assertFalse(view._card_visible(card, "spectator"))
        card.zone = "stack"
        game.state.stack[:] = [SimpleNamespace(card_object_id=card.object_id, controller="C", kind="spell")]
        self.assertTrue(view._card_visible(card, "pilot:C"))
        self.assertFalse(view._card_visible(card, "pilot:B"))
        game.state.stack.clear()
        self.assertFalse(view._card_visible(card, "pilot:C"))


class StickerProjectionTests(InheritedNativeFixture, unittest.TestCase):
    fixture = stickers.SourceNameStickerTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    make_deck = staticmethod(fixture.make_deck)
    game_with_slot = fixture.game_with_slot

    def test_all_slots_survive_public_move_then_return_to_owner(self):
        game = self.game_with_slot(stickers.HOT_DOG_SLOT, 74234251)
        card = self.add(game.engine, stickers.SOURCE, ref="marked")
        sheet = stickers.HOT_DOG_SLOT.split(":")[0]
        slots = [Marker(sheet, MarkerKind.ART, 0), Marker(sheet, MarkerKind.STATS, 0),
                 Marker(sheet, MarkerKind.ABILITY, 1), NameSticker.parse(stickers.HOT_DOG_SLOT)]
        game.state.players["A"].counters["ticket"] = 5
        expected = []
        for slot in slots:
            extra = {"position": 1, "announcer": "A"} if isinstance(slot, NameSticker) else {}
            resolve_sticker(game.engine, StickerInstruction(
                "A", card.object_id, card.logical_object_id, slot, **extra))
            expected.append({"sticker": slot.key, **({"position": 1} if extra else {})})
            self.assertNotIn(slot, placement_choices(game.state, "A", card))
        game.engine.move_card(card.object_id, "graveyard", reason="public transfer")
        self.checkpoint(game)
        resumed = self.replay(game, load=True)
        before = authoritative_state_hash(resumed.state)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            view = StateProjector(self.db, resumed.state)
            obj = view._obj(resumed.state.cards[card.object_id], principal)
            self.assertEqual(expected, obj["stickers"])
            obj["stickers"].clear()
        self.assertEqual(before, authoritative_state_hash(resumed.state))
        resumed.engine.move_card(card.object_id, "hand", reason="hidden transfer")
        view = StateProjector(self.db, resumed.state)
        self.assertNotIn("stickers", view._obj(resumed.state.cards[card.object_id], "pilot:A"))
        self.assertTrue(set(slots) <= set(stickers.unused_slots(resumed.state, "A")))
