import unittest
from types import SimpleNamespace as NS

from quorune.deck import DeckLoader, _construction_issue
from quorune.dungeon_catalog import VentureMode
from quorune.dungeon_progress import DUNGEON_VENTURE_FIELD, DungeonJourney, prepare_venture
from quorune.dungeon_runtime import commit_venture_progress
from quorune.errors import GameRuleError
from quorune.semantic_choices.model import SemanticChoiceFrame
from quorune.semantic_choices.venture import complete_venture_choice
from quorune.trigger_discovery import semantic_event_condition_matches


class DungeonTests(unittest.TestCase):
    def test_construction(self):
        card = NS(name="Room", layout="normal", faces=[], type_line="Land")
        self.assertIsNone(_construction_issue(card))
        card.type_line = "Dungeon"
        self.assertIsNotNone(_construction_issue(card))
        entry = NS(board="supplemental", quantity=1, printed_record=lambda db: card)
        with self.assertRaises(ValueError):
            DeckLoader.validate_supplement(NS(card_db=None), NS(entries=[entry]))

    def test_missing_source(self):
        condition = {"field": "source_monstrosity_x", "op": "eq", "value": 0}
        self.assertFalse(semantic_event_condition_matches(NS(), condition, source=None, context={}))

    def test_repair289_dungeon_DungeonTests_resume(self):
        journey = DungeonJourney()
        offer, _ = prepare_venture("A", journey, VentureMode.ORDINARY)
        query = NS(venture_journey=journey, active_seats=("A",), venture_allowed=True)
        effect = {"op": "choose_option", "player": "A",
                  DUNGEON_VENTURE_FIELD: {"schema_version": 1, "mode": "ordinary"}}
        continuation = NS(stack_ref="S", effect={**effect, "_venture_offer": offer.to_dict()},
                          semantic_frame=SemanticChoiceFrame("spell", 1, "S", 0, "A"))
        response = {"choice": offer.destinations[0].choice_id}
        intent, = complete_venture_choice(continuation, response, query).intents
        self.assertEqual(intent.selected, offer.destinations[0])
        stack = NS(ref="S", controller="A", semantic_key="spell", context={"currently_resolving": True})
        program = NS(version=1, effects=[{"op": "draw"}, {**effect, "player": "$controller"}])
        host = NS(active_seats=("A",), semantics={"spell": program}, state=NS(stack=[stack], cards={}),
                  semantic_program_is_current_trusted=lambda p: True)
        with self.assertRaisesRegex(GameRuleError, "matching resolving venture"):
            commit_venture_progress(host, intent)
        host.state.stack.append(stack)
        with self.assertRaisesRegex(GameRuleError, "unique live stack"):
            commit_venture_progress(host, intent)
        self.assertFalse(host.state.cards)
