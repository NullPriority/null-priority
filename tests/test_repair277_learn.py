from dataclasses import replace
import unittest
from unittest.mock import patch

import test_collect_evidence as fixture
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules.collect_evidence import evidence_collected
from quorune.zone_transitions import ZoneTransitionOwner


class RepairTests(fixture.InheritedNativeFixture, unittest.TestCase):
    allowed = fixture.CollectEvidenceTests.allowed
    offer = fixture.CollectEvidenceTests.offer
    pay = fixture.CollectEvidenceTests.pay

    def test_learn_actor(self):
        from quorune.commander_learn_model import commander_learn_instruction, validate_commander_learn_instruction
        validate_commander_learn_instruction(commander_learn_instruction("A"), player="A")
        for player in ("", " ", None, True):
            with self.assertRaises(ValueError):
                validate_commander_learn_instruction(commander_learn_instruction(player), player=player)

    def test_no_army(self):
        from quorune.semantic_choices.amass import AmassCompletion, FixedAmassSpec, SemanticChoiceError
        from quorune.replacement.immutable import FrozenMap
        completion = AmassCompletion("A", "S1", FixedAmassSpec("Orc", 2), None, None, None)
        record = completion.record()
        data = {k: record.details[k] for k in ("stack", "army", "subtype", "amount")}
        self.assertEqual(completion, AmassCompletion.from_record(replace(record, details=FrozenMap(data))))
        with self.assertRaises(SemanticChoiceError):
            AmassCompletion.from_record(replace(record, details=FrozenMap(dict(data, army="old"))))

    def evidence(self):
        fixture.CollectEvidenceTests.setUp(self)
        return self

    def test_graveyard(self):
        case = self.evidence()
        self.assertIsNotNone(case.offer())
        case.engine.state.players["B"].zones["graveyard"].append(case.two.object_id)
        with self.assertRaisesRegex(GameRuleError, "Ambiguous"):
            case.offer()

    def test_repair277_learn_RepairTests_batch(self):
        case = self.evidence()
        offer = case.offer()
        move = ZoneTransitionOwner.move_cards_simultaneously
        before = authoritative_state_hash(case.engine.state)

        def duplicate(owner, changes, **kwargs):
            moved = move(owner, changes, **kwargs)
            case.engine.state.players["B"].zones["exile"].append(changes[0][0])
            return moved

        with patch.object(ZoneTransitionOwner, "move_cards_simultaneously", duplicate):
            with self.assertRaisesRegex(GameRuleError, "did not reach exile"):
                case.pay(offer)
        self.assertEqual(before, authoritative_state_hash(case.engine.state))
        case.pay(offer)
        self.assertTrue(all(case.engine.state.cards[row.object_id].zone == "exile" for row in offer.cards))

    def test_stack_reference(self):
        case = self.evidence()
        card = case.add(case.engine, "Generic Bound Body", zone="hand")
        case.prepare(case.game, mana={"W": 1})
        case.checkpoint(case.game)
        case.cast(case.game, "A", card)
        spell = case.engine.state.stack[-1]
        offer = case.offer(spell)
        with patch.object(spell, "ref", "other-ref"):
            with self.assertRaises(GameRuleError):
                case.pay(offer, spell)
        receipt = case.pay(offer, spell)
        self.assertTrue(evidence_collected(spell, case.cost))
        other = replace(spell, ref="other-ref")
        self.assertFalse(evidence_collected(other, case.cost))
        with self.assertRaises(GameRuleError):
            receipt.bind(replace(other, context={}))
