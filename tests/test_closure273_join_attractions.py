import unittest
from dataclasses import replace
from unittest.mock import patch

import test_impl244_10 as fixtures
from test_attraction_decks import printing
from quorune.compiler.attraction_templates import attraction_template
from quorune.rules.attractions import CommandPile
from quorune.semantics import SemanticProgram


class AttractionJoinTests(unittest.TestCase):
    def setUp(self):
        self.game = fixtures.AttractionInstructionTests()
        self.game.setUp()

    def test_program(self):
        for text in ("Open an Attraction.", "Roll to visit your Attractions."):
            name, effects, _, _ = attraction_template(text)
            program = SemanticProgram("fixture", text, effects=list(effects),
                                      provenance={"template_id": name})
            self.assertEqual(SemanticProgram.from_dict(program.to_dict()).effects, list(effects))
            for changes in (dict(effects=[dict(effects[0], result=6)]),
                            dict(effects=[dict(effects[0], schema_version=True)]),
                            dict(effects=list(effects) * 2), dict(event="spell.cast"),
                            dict(provenance={"template_id": "other"}), dict(trust_level="trusted")):
                with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "Unsupported"):
                    replace(program, **changes)

    def test_prepared(self):
        pile = self.game.piles[0]
        self.assertEqual(pile.public_view()["count"], 3)
        with self.assertRaises(ValueError):
            CommandPile("C", pile.cards)
        with self.assertRaises(ValueError):
            replace(pile, cards=pile.cards[:2])
        self.assertEqual(printing(0).lights, {2, 6})
        with self.assertRaises(ValueError):
            printing(0, circled=(2, 3, 4, 6))

    def test_open(self):
        game = self.game
        top = game.ids["A"][-1]
        dispatch = game.host._dispatch_semantic_event

        def follow(event, context):
            dispatch(event, context)
            game.host.destination = "exile"
            game.host.move_card(top, "exile", controller="A")

        game.host._dispatch_semantic_event = follow
        self.assertEqual(game.run_action(), (None, (top + "@1",)))
        self.assertEqual(game.run_action(item=fixtures.restored(game.item)), (None, (top + "@1",)))
        self.assertEqual(len(game.host.events), 1)
        other = game.ids["B"][-1]
        game.host.move_card(other, "exile", controller="B")
        for forged in (top + "@2", other + "@1", game.ids["A"][0] + "@0"):
            stale = fixtures.restored(game.item)
            stale.context["attraction_resolution_0"]["objects"] = [forged]
            with self.assertRaises(ValueError):
                game.run_action(item=stale)
        self.assertEqual(len(game.host.events), 1)

    def test_visit(self):
        game = self.game
        game.enter_all()
        host = game.host
        host._dispatch_semantic_event = lambda event, context, sources, **kw: host.events.append(
            tuple(c.object_id for c in sources))

        def adjust(*args, **kwargs):
            game.cards[game.ids["A"][0]].controller = "B"
            return fixtures.FixedDieRollOccurrence("A", "ability-1|0", 6, (5,), (), (6,))

        with patch("quorune.semantic_choices.attraction.roll_adjusted_game_die", side_effect=adjust) as roll:
            game.table.visit_precombat(host, game.item, trigger_batch=[])
            self.assertEqual(host.events, [game.ids["A"][1:]])
            for card in game.cards.values():
                card.controller = "B"
            self.assertIsNone(game.table.visit_precombat(host, game.item, trigger_batch=[]))
            roll.assert_called_once()

    def test_unlit_replay(self):
        game = self.game
        game.enter_all()
        text = "Roll to visit your Attractions."
        die = fixtures.FixedDieRollOccurrence("A", "ability-1|0", 6, (6,), (), (6,))
        with patch("quorune.semantic_choices.attraction.roll_adjusted_game_die", return_value=die):
            self.assertEqual(len(game.run_action(text)[1]), 3)
        stale = fixtures.restored(game.item)
        stale.context["attraction_resolution_0"]["result"] = 1
        with self.assertRaises(ValueError):
            game.run_action(text, item=stale)
        self.assertEqual(len(game.host.events), 1)
