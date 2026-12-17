import unittest
from dataclasses import replace

from quorune.commander import LimitedSheets
from quorune.model import GameConfig
from quorune.rules import name_stickers as slots
from quorune.rules.activation.proposal import validate_activation_price
from quorune.rules.activation.model import ActivationProposalError
from quorune.rules.activation_costs import craft_materials
from tests import test_repair274_opening as setup
from tests import test_repair283_loyalty as craft
from tests import test_repair283_sticker as stickers


class PhysicalSheets(unittest.TestCase):
    setUp = setup.OpeningTests.setUp
    review = setup.OpeningTests.review

    def test_resolved_alias(self):
        config = GameConfig(format_name="ordinary", seed=289)
        limited = dict.fromkeys("ABC", LimitedSheets((stickers.SHEET,), (stickers.SHEET,)))
        record = self.db.cards["Spell"]
        for kwargs in ({}, {"limited_sheets": limited}):
            self.db.cards["Spell"] = record
            self.assertEqual(len(self.review(config, **kwargs).cards), 180)
            for change in ({"oracle_id": stickers.SHEET}, {"type_line": "Stickers"}):
                self.db.cards["Spell"] = replace(record, **change)
                with self.assertRaisesRegex(slots.GameRuleError, "Sticker sheets register separately"):
                    self.review(config, **kwargs)


class Choices(stickers.InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(stickers.Placement.setUpClass.__func__)
    make_deck = staticmethod(stickers.Placement.make_deck)
    game_with_slot = stickers.Placement.game_with_slot

    def test_repair289_stickers_Choices_clock(self):
        game = self.game_with_slot(stickers.fixture.HOT_DOG_SLOT, 74234371)
        card = self.add(game.engine, stickers.fixture.SOURCE, ref="bearer")
        marker = slots.Marker(stickers.SHEET, slots.MarkerKind.ART, 0)
        placement = slots.resolve_sticker(game.engine, slots.StickerInstruction(
            "A", card.object_id, card.logical_object_id, marker))
        self.assertNotIn(marker, slots.placement_choices(game.state, "A", card))
        card.annotations[slots.PLACEMENTS][0]["timestamp"] = placement.timestamp + 1
        with self.assertRaises(slots.GameRuleError):
            slots.placement_choices(game.state, "A", card)


class Price(unittest.TestCase):
    def test_material_price(self):
        session, blade, creature = craft.EntryAndCraft.setUpCraft(self)
        engine = session.engine
        ability = next(a for a in engine._activated_abilities(blade) if a.ability_id == "craft_graveyard")
        response = {"cost_cards": [creature.ref]}
        validate_activation_price(blade, ability)
        self.assertEqual(((creature.object_id, creature.logical_object_id),),
                         craft_materials(engine, "A", blade, ability, response))
        for changed in (replace(ability, mana={}), replace(ability, tap_source=True)):
            with self.assertRaises(ActivationProposalError):
                validate_activation_price(blade, changed)
            with self.assertRaises(ActivationProposalError):
                craft_materials(engine, "A", blade, changed, response)
        self.assertEqual(creature.zone, "graveyard")
