from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.object_query import ObjectQueryResult
from quorune.rules.believe_doubt import branch
from quorune.rules.controlled_return import ControlledReturn, owned_return_draw
from quorune.semantic_choices.controlled_return import complete_controlled_return, prepare_controlled_return
from quorune.semantic_choices.model import SemanticChoiceError


class OwnedReturnDrawTests(unittest.TestCase):
    def test_only_owned_nonland_return_pays_for_draw(self):
        owned = ObjectQueryResult("one", "one", "Example", "A", "B", "battlefield",
                                  types=("creature",), logical_object_id="first")
        rows = [owned, replace(owned, ref="two", owner="B", controller="A"),
                replace(owned, ref="three", types=("creature", "land"))]
        query = SimpleNamespace(active_seats=("A", "B"), objects=lambda **kwargs: tuple(rows))
        context = SimpleNamespace(actor="A", stack_ref="stack", stack_label="Return", query=query)
        offer = prepare_controlled_return(owned_return_draw("A").effect(), context)
        self.assertEqual(offer.request.choice.legal_refs, ("one",))
        continuation = SimpleNamespace(effect=offer.continuation_effect)

        def select(*refs):
            return complete_controlled_return(continuation, {"objects": refs}, query)

        self.assertEqual(select().prepend_effects, ())
        for ref in ("two", "three"):
            with self.assertRaises(SemanticChoiceError):
                select(ref)
        paid = select("one")
        self.assertTrue(paid.intents[0].owned_only)
        self.assertFalse(paid.intents[0].controlled_only)
        self.assertEqual(paid.intents[0].destination, "hand")
        self.assertEqual(dict(paid.prepend_effects[0]), {"op": "draw", "player": "A", "count": 1, "private": True})
        rows[0] = replace(owned, logical_object_id="new")
        with self.assertRaises(SemanticChoiceError):
            select("one")

    def test_closed_return_shape_and_token_characteristics(self):
        with self.assertRaises(ValueError):
            ControlledReturn.from_effect(owned_return_draw("B").effect(), actor="A")
        scope = owned_return_draw("A")
        with self.assertRaises(ValueError):
            replace(scope, predicate=replace(scope.predicate, excluded_types=()))
        token, = branch("Believe")[3]
        self.assertEqual((token["quantity"], token["name"]), (1, "Horror Token"))
        self.assertEqual(token["characteristics"], {
            "type_line": "Token Creature Enchantment — Horror", "colors": ["B"], "power": "2",
            "toughness": "2", "literal_token_name_version": 1,
        })
