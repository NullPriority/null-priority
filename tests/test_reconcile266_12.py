"""CR 310.9a and 310.12a on copied permanent spells."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from common import load_assets
from quorune.errors import GameRuleError
from quorune.model import DecisionGroup, StackItem
from quorune.record import authoritative_state_hash
import test_state_based_actions as sba


class BattleEntryIdentityTests(unittest.TestCase):
    make_engine = sba.StateBasedActionEngineTests.make_engine

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.prepared_rules_by_players = {}
        cls.addClassCleanup(cls.db.close)

    def test_copied_siege_requires_unique_top_spell_at_both_boundaries(self):
        engine = self.make_engine(26612)
        state = engine.state
        battle = engine._create_copy_object(
            controller="A", source=None, object_kind="spell_copy", zone="stack",
            characteristics={"name": "Test Siege", "type_line": "Battle — Siege", "defense": "4"},
        )
        spell = StackItem(
            stack_id="copy", ref="S-copy", controller="A", kind="spell_copy",
            label="Test Siege", card_object_id=battle.object_id,
            default_destination="battlefield",
        )
        trigger = StackItem(
            stack_id="trigger", ref="S-trigger", controller="B",
            kind="triggered_ability", label="Earlier", source_object_id=battle.object_id,
        )
        state.stack[:] = [trigger, spell]
        invalid = (
            [spell, trigger],
            [replace(trigger, stack_id=spell.stack_id), spell],
            [trigger, replace(spell, kind="spell")],
        )
        for stack in invalid:
            with patch.object(state, "stack", stack):
                before = authoritative_state_hash(state)
                with self.assertRaisesRegex(GameRuleError, "no longer matches that spell"):
                    engine._begin_battle_entry_protector_choice(stack[0] if stack[0] is spell else stack[-1])
                self.assertEqual(before, authoritative_state_hash(state))

        self.assertTrue(engine._begin_battle_entry_protector_choice(spell))
        decision = DecisionGroup.from_dict(state.pending_decision.to_dict())
        decision.responses["A"] = {"protector": "C"}
        for stack in invalid:
            with patch.object(state, "stack", stack):
                before = authoritative_state_hash(state)
                with self.assertRaisesRegex(GameRuleError, "no longer matches that spell"):
                    engine._complete_battle_entry_protector_choice(decision)
                self.assertEqual(before, authoritative_state_hash(state))

        with patch.object(engine, "_prepare_stack_resolution") as resume:
            engine._complete_battle_entry_protector_choice(decision)
            resume.assert_called_once_with()
        self.assertEqual("C", battle.battle_protector)
