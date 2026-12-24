import unittest
from unittest.mock import patch

import test_airbender_ascension as ascension
import test_fixed_attachment_actions as fixed
import test_created_entry_aura_attachment as native
from quorune.attachments import attach_objects
from quorune.continuous_effect_model import ContinuousObjectIdentity as Identity
from quorune.continuous_effects import CharacteristicState, ContinuousEffect, ContinuousOperation, Layer, evaluate_continuous_effects
from quorune.errors import GameRuleError
from quorune.hand_library_redraw_model import HandLibraryArrivalOrder
from quorune.record import authoritative_state_hash
from quorune.rules.airbend import AIRBEND_EVENT, AirbendSubject
from quorune.rules.zone_exchange import ZoneExchangePlan


def identity(card):
    return Identity(card.object_id, card.logical_object_id)


class ExileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for fixture in (fixed.FixedAttachmentActionRuntimeTests, ascension.AirbenderAscensionTests,
                        native.CreatedEntryAuraAttachmentTests):
            fixture.setUpClass()
            cls.addClassCleanup(fixture.tearDownClass)

    def test_airbend(self):
        runtime = ascension.AirbenderAscensionTests()
        game, _, permanent, spell, batch = runtime.mixed_batch_world(277651)
        engine = game.engine
        item = engine.state.stack[-1]
        engine.state.stack.append(item)
        with self.assertRaises(GameRuleError):
            AirbendSubject.spell(engine.state, item.ref)
        engine.state.stack.pop()
        before = authoritative_state_hash(engine.state)
        dispatch = engine._dispatch_semantic_event

        def abort(event, *args, **kwargs):
            if event == AIRBEND_EVENT:
                raise GameRuleError("post-grant failure")
            return dispatch(event, *args, **kwargs)

        with patch.object(engine, "_dispatch_semantic_event", abort), self.assertRaisesRegex(GameRuleError, "post-grant"):
            batch.apply(engine, reason="Airbend")
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(batch.apply(engine, reason="Airbend"), (permanent.ref, spell.ref))

    def test_repair277_exile_ExileTests_pair(self):
        runtime = fixed.FixedAttachmentActionRuntimeTests()
        engine = runtime.session(277121, players=4).engine
        target = runtime._battlefield_creature(engine, "A", "Mishra, Eminent One")
        old, new = [runtime.add_card(engine, seat="A", name="Entry Harness Fixture",
                                     ref="exchange-" + zone, zone=zone) for zone in ("battlefield", "hand")]
        attach_objects(engine.state.cards, old, target, players=engine.state.players,
                       source_timestamp=engine._next_zone_timestamp())
        args = ("A", identity(old), identity(new))
        plan = ZoneExchangePlan.battlefield_pair(engine.state, *args)
        self.assertNotIn(new.object_id, repr(plan))
        aura = ZoneExchangePlan.aura_swap(engine.state, *args)
        before = authoritative_state_hash(engine.state)
        self.assertFalse(aura.commit(engine, reason="wrong type"))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        with patch("quorune.effect_runtime.zones_and_attachments._attachment_target_is_legal", return_value=False):
            self.assertFalse(plan.commit(engine, reason="illegal host"))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertTrue(plan.commit(engine, reason="exchange"))
        cards = engine.state.cards
        self.assertEqual(cards[old.object_id].zone, "hand")
        self.assertIsNone(cards[old.object_id].attached_to)
        self.assertEqual(cards[new.object_id].attached_to, target.object_id)
        self.assertEqual(cards[target.object_id].attachments, [new.object_id])
        self.assertFalse(plan.commit(engine, reason="stale"))

    def test_repair277_exile_ExileTests_aura(self):
        runtime = native.CreatedEntryAuraAttachmentTests()
        game, old, target = runtime.begin(277652)
        engine = game.engine
        new = runtime.add(engine, "Pacifism", zone="hand", ref="swap-pacifism")
        plan = ZoneExchangePlan.aura_swap(engine.state, "A", identity(old), identity(new))
        self.assertIsNone(ZoneExchangePlan.aura_swap(engine.state, "A", identity(old), None))
        # A second reverse link must not be erased by departure cleanup.
        other = engine.state.players["B"]
        other.attachments.append(old.object_id)
        before = authoritative_state_hash(engine.state)
        self.assertFalse(plan.commit(engine, reason="multiple hosts"))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        other.attachments.remove(old.object_id)
        self.assertTrue(plan.commit(engine, reason="exchange"))
        self.assertEqual(engine.state.cards[target.object_id].attachments, [new.object_id])
        self.assertFalse(plan.commit(engine, reason="stale"))

    def test_destinations(self):
        runtime = fixed.FixedAttachmentActionRuntimeTests()
        for whole in (False, True):
            engine = runtime.session(277122 + int(whole), players=4).engine
            hand = tuple(engine.state.players["A"].zones["hand"])
            plan = (ZoneExchangePlan.whole_hand_and_library(engine.state, "A") if whole
                    else ZoneExchangePlan.hand_and_exile(engine.state, "A", hand, ()))
            order = HandLibraryArrivalOrder("A", "bottom", hand) if whole else None
            move = engine._move_cards_simultaneously
            before = authoritative_state_hash(engine.state)

            def duplicate(changes, **kwargs):
                result = move(changes, **kwargs)
                engine.state.players["A"].zones[plan.other_zone].append(hand[0])
                return result

            with patch.object(engine, "_move_cards_simultaneously", duplicate):
                self.assertFalse(plan.commit(engine, reason="duplicate", library_order=order))
            self.assertEqual(before, authoritative_state_hash(engine.state))
            self.assertTrue(plan.commit(engine, reason="exchange", library_order=order))

    def test_boxes(self):
        a, b = Identity("a", "a1"), Identity("b", "b1")
        subjects = {a: CharacteristicState("First", text="Flying", executable_text="Flying", power=1),
                    b: CharacteristicState("Second", text="Trample", executable_text="Trample", power=4)}
        op = ContinuousOperation("transfer_text", dict(mode="exchange_boxes", recipient=a.to_dict(), donor=b.to_dict()))
        effect = ContinuousEffect("exchange", "source", Layer.TEXT, "3", 1, (op,))
        for key, donor in ((a, b), (b, a)):
            original = subjects[key]
            for visible in (subjects, {key: original}):
                state = CharacteristicState(original.name, text=original.text,
                                            executable_text=original.text, power=original.power)
                evaluate_continuous_effects(state, [effect], context=dict(key.to_dict(), visible_text_subjects=visible))
                expected = subjects[donor].text if donor in visible else original.text
                self.assertEqual((state.text, state.executable_text, state.name, state.power),
                                 (expected, expected, original.name, original.power))
