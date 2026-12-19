import unittest
from dataclasses import replace

import test_source_name_sticker as fixture
from inherited_composition_fixture import InheritedNativeFixture
from tests import test_repair274_opening as opening
from quorune.card_inspection_projection import _project_permanent_designations
from quorune.commander import LimitedSheets
from quorune.errors import GameRuleError
from quorune.model import GameConfig
from quorune.record import authoritative_state_hash
from quorune.rules import name_stickers as slots

SHEET = fixture.HOT_DOG_SLOT.split(":")[0]


class Limited(unittest.TestCase):
    setUp = opening.OpeningTests.setUp
    review = opening.OpeningTests.review

    def test_repair283_sticker_Limited_pool(self):
        hidden = fixture.MYR_SLOT.split(":")[0]
        opened = (SHEET, hidden, SHEET)
        def start(chosen):
            inserts = dict.fromkeys("ABC", LimitedSheets((), ()))
            inserts["A"] = LimitedSheets(opened, chosen)
            return self.review(GameConfig(format_name="ordinary", seed=283), limited_sheets=inserts)

        state = start((SHEET, SHEET))
        self.assertFalse({card.oracle_id for card in state.cards.values()} & set(slots.NAME_STICKER_SHEETS))
        self.assertNotIn(hidden, str(state.players["A"].stats))
        self.assertEqual(slots.unused_slots(state, "A"),
                         slots.sheet_slots(SHEET) + slots.sheet_slots(SHEET, 2))
        self.assertEqual((), slots.unused_slots(state, "B"))
        with self.assertRaises(ValueError):
            slots.access(state.players["B"], opened=["unknown"])
        with self.assertRaises(ValueError):
            slots.access(state.players["A"], opened=(SHEET, hidden))
        for chosen in ((hidden, hidden), (SHEET,) * 4, (fixture.SIX_SLOT.split(":")[0],)):
            with self.assertRaises(GameRuleError):
                start(chosen)


class Placement(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(fixture.SourceNameStickerTests.setUpClass.__func__)
    make_deck = staticmethod(fixture.SourceNameStickerTests.make_deck)
    game_with_slot = fixture.SourceNameStickerTests.game_with_slot

    def test_round_trip(self):
        game = self.game_with_slot(fixture.HOT_DOG_SLOT, 74234201)
        self.assertFalse({c.oracle_id for c in game.state.cards.values()} & set(slots.NAME_STICKER_SHEETS))
        a = self.add(game.engine, fixture.SOURCE, ref="first")
        b = self.add(game.engine, fixture.SOURCE, ref="second")
        a.controller = "B"
        game.state.players["A"].zones["battlefield"].remove(a.object_id)
        game.state.players["B"].zones["battlefield"].append(a.object_id)
        grant = slots.Marker(SHEET, slots.MarkerKind.ABILITY, 1)
        game.state.players["A"].counters["ticket"] = 3
        game.state.players["B"].counters["ticket"] = 7
        command = slots.StickerInstruction("A", a.object_id, a.logical_object_id, grant)
        execute = lambda cmd: slots.resolve_sticker(game.engine, cmd)
        skipped, placed = [execute(cmd) for cmd in (replace(command, owner="B"), command)]
        self.assertIsNone(skipped)
        self.assertEqual(7, game.state.players["B"].counters["ticket"])
        self.assertNotIn("ticket", game.state.players["A"].counters)
        move = replace(command, object_id=b.object_id, logical_object_id=b.logical_object_id,
                       move=slots.StickerMove(a.object_id, a.logical_object_id, placed.timestamp))
        moved = execute(move)
        execute(replace(command, move=slots.StickerMove(b.object_id, b.logical_object_id, moved.timestamp)))
        before = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            execute(move)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game.engine.move_card(a.object_id, "hand", reason="Release")
        target = game.state.cards[b.object_id]
        self.assertIn(grant, slots.unused_slots(game.state, "A"))
        self.assertNotIn(grant, slots.placement_choices(game.state, "A", target))
        game.state.players["A"].counters["ticket"] = 3
        self.assertIn(grant, slots.placement_choices(game.state, "A", target))

    def test_repair283_sticker_Placement_projection(self):
        from quorune.continuous_effect_model import (
            ContinuousEffect, ContinuousEffectDuration, ContinuousEffectOrigin,
            ContinuousObjectIdentity, ContinuousOperation, Layer,
        )
        from quorune.continuous_effect_state import commit_continuous_effect
        from quorune.object_predicate import ObjectQuerySpec

        game = self.game_with_slot(fixture.HOT_DOG_SLOT, 74234371)
        card = self.add(game.engine, fixture.SOURCE, ref="bearer")
        game.state.players["A"].counters["ticket"] = 5
        art = slots.Marker(SHEET, slots.MarkerKind.ART, 0)
        pair = slots.Marker(SHEET, slots.MarkerKind.STATS, 0)
        grant = slots.Marker(SHEET, slots.MarkerKind.ABILITY, 1)
        for marker in (art, pair, grant):
            slots.resolve_sticker(game.engine, slots.StickerInstruction(
                "A", card.object_id, card.logical_object_id, marker))
            self.assertNotIn(marker, slots.unused_slots(game.state, "A"))
            if marker == art:
                self.assertFalse(slots.characteristic_effects(card))
        self.assertIn("Flying", game.engine._effective_card_data(card)["keywords"])
        commit_continuous_effect(game.state, ContinuousEffect(
            effect_id="fixture:suppress", source_id="fixture:source", layer=Layer.ABILITY, sublayer="6",
            timestamp=game.engine._next_zone_timestamp(), operations=(ContinuousOperation("remove_all_abilities"),),
            origin=ContinuousEffectOrigin.RESOLUTION, duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(ContinuousObjectIdentity(card.object_id, card.logical_object_id),),
        ))
        self.assertNotIn("Flying", game.engine._effective_card_data(card)["keywords"])
        for marker, facts in ((art, {}), (pair, {"power": 1, "toughness": 4}), (grant, {"abilities": ["Flying"]})):
            obj = {"stickers": [{"sticker": marker.key}]}
            _project_permanent_designations(obj, card, visible=True, cards={}, is_public=lambda c: True)
            self.assertEqual([{"sticker": marker.key, "kind": marker.kind.value, **facts}], obj["printed_markers"])
