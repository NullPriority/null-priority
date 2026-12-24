import unittest
from dataclasses import replace
from unittest.mock import patch

import test_impl244_10 as fixtures
from test_attraction_decks import printing
from quorune.compiler.attraction_templates import attraction_template
from quorune.compiler.closed_effect_programs import closed_effect_program_template
from quorune.compiler.fixed_effect_clause_sequences import fixed_effect_clause_sequence_template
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

    def test_clause_sequence_refuses_to_compose_closed_attraction_instruction(self):
        def compile_clause(clause: str):
            attraction = attraction_template(clause)
            if attraction is not None:
                return attraction
            if clause == "You gain 1 life.":
                return ("gain-life-v1", ({"op": "gain_life", "player": "$controller", "amount": 1},), None, ("cr-119-life",))
            return (None, (), None, ())

        for clause in ("Open an Attraction.", "Roll to visit your Attractions."):
            with self.subTest(clause=clause):
                text = f"You gain 1 life. {clause}"
                self.assertIsNone(
                    fixed_effect_clause_sequence_template(
                        text,
                        compile_clause=compile_clause,
                    )
                )
                self.assertIsNone(
                    closed_effect_program_template(
                        text,
                        compile_component=compile_clause,
                    )
                )

    def test_coming_attraction_compiles_as_non_trusted_without_raising(self):
        import os
        from pathlib import Path
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.carddb import CardDatabase
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry

        db_raw = os.environ.get("QUORUNE_PINNED_CARD_DB") or os.environ.get("MTG_CARD_DB")
        if not db_raw or not Path(db_raw).is_file():
            self.skipTest("Pinned card database not set in environment")
        db = CardDatabase(Path(db_raw))
        rec = next(
            (r for r in db.iter_cards(commander_legal_only=True) if r.oracle_id == "5d9c7ca4-f735-4bee-b03f-4c0c76ee48ed"),
            None,
        )
        if rec is None:
            self.skipTest("Coming Attraction not present in compact card database")
        program = compile_best_available_card_program(
            db,
            rec,
            semantic_registry=SemanticRegistry(),
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
        )
        self.assertFalse(program.trust_closure["trusted"])
        self.assertTrue(program.residuals)
        self.assertEqual("5d9c7ca4-f735-4bee-b03f-4c0c76ee48ed", program.oracle_id)
        for ability in program.abilities:
            self.assertNotEqual("trusted", ability.trust_level)
            self.assertFalse(any(effect.get("op") == "attraction_instruction" for effect in ability.effects))
