import unittest
from dataclasses import replace
from types import SimpleNamespace as Row

from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.destruction_replacement_options import (
    DestructionReplacementSubject, destruction_replacement_options,
)
from quorune.errors import GameRuleError
from quorune.regeneration import RegenerationSource
from quorune.rules.opponent_blight import OpponentBlightSelection
from quorune.semantic_choices.blight import (
    BlightCompleted, blight_candidates, commit_opponent_blight_batch,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.umbra_armor_model import UmbraArmorProtection
from tests import test_collect_evidence as fixture


class RepairTests(unittest.TestCase):
    def test_competing_aura(self):
        aura = UmbraArmorProtection("p", "refp", "p1", "B", "c", "c1", "A", 0)
        for prohibited in (False, True):
            grant = RegenerationSource(ContinuousObjectIdentity("p", "p1"),
                                       ContinuousObjectIdentity("c", "c1"), prohibited)
            subject = DestructionReplacementSubject(
                "c", "refc", "c1", "A", "A", regeneration_sources=(grant,),
            )
            def options(protection):
                return destruction_replacement_options(
                    (subject,), (protection,), batch_id="b", apnap_order=("A", "B"), cause="effect",
                )
            self.assertEqual(len(options(aura).effects), 1 if prohibited else 2)
            with self.assertRaises(ValueError):
                options(replace(aura, aura_logical_object_id="p2"))

    def test_stack_conflict(self):
        case = fixture.CollectEvidenceTests()
        type(case).setUpClass()
        self.addCleanup(type(case).tearDownClass)
        self.addCleanup(case.doCleanups)
        case.setUp()
        card = case.add(case.engine, "Generic Bound Body", zone="hand")
        case.prepare(case.game, mana={"W": 1})
        case.checkpoint(case.game)
        case.cast(case.game, "A", card)
        state = case.engine.state
        spell = state.stack[-1]
        offer = case.offer(spell)
        refs = offer.choice_schema("A")["legal_refs"]
        grave = state.players["A"].zones["graveyard"]
        grave.append(spell.card_object_id)
        self.assertIsNone(case.offer(spell))
        grave.pop()
        state.stack.append(replace(spell, stack_id="other", ref="other-ref",
                                   card_object_id=case.two.object_id, mana_spent_counts=None))
        with self.assertRaises(GameRuleError):
            offer.submit(case.engine, "A", refs, can_exile=case.allowed)
        state.stack.pop()
        self.assertTrue(offer.submit(case.engine, "A", refs, can_exile=case.allowed).matches(spell))

    def test_blight_identity(self):
        row = Row(ref="r", logical_object_id="i", controller="B", zone="battlefield",
                  phased_out=False, types=("creature",))
        rows = [row]
        query = Row(objects=lambda **kw: rows, object=lambda *a, **kw: row,
                    active_seats=("A", "B"), counter_placement_allowed=lambda *a: True)
        self.assertEqual(blight_candidates(query, "B", 1), {"r": "i"})
        rows.append(row)
        with self.assertRaises(SemanticChoiceError):
            blight_candidates(query, "B", 1)
        choice = OpponentBlightSelection("B", "r", "i")
        completed = BlightCompleted(choice, 1)
        self.assertIs(completed.current_creature(query), row)
        row.ref = "alias"
        self.assertIsNone(completed.current_creature(query))
        seats = ("A", "B", "C")
        with self.assertRaisesRegex(GameRuleError, "same creature"):
            commit_opponent_blight_batch(
                Row(active_seats=seats, apnap_order=lambda: seats),
                Row(actor="A", selections=(choice, replace(choice, placing_player="C", ref="alias"))),
            )
