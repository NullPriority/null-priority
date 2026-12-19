import unittest

import test_controlled_attachment_batch as attachments
import test_conversion_eligibility as conversion
from test_repair284_layer import CharacteristicState, Identity, edit, transfer, evaluate_continuous_effects
from quorune.object_predicate import ObjectQuerySpec
from quorune.record import authoritative_state_hash


class AttachmentOrder(attachments.ControlledAttachmentBatchNativeTests):
    def test_chosen_order(self):
        session = self.session(285613)
        source = self.add(session.engine, "Ardenn, Intrepid Archaeologist")
        target = self.add(session.engine, "Generic Bound Body", seat="B", ref="recipient")
        one, two = (self.add(session.engine, "Bonesplitter", ref=ref) for ref in ("first", "second"))
        self.enter_combat(session, source, target.ref)
        self.resolve(session)
        loaded = self.replay(session, load=True)
        before = authoritative_state_hash(loaded.state)
        self.assertFalse(self.choose(loaded, (one, one)).ok)
        self.assertEqual(before, authoritative_state_hash(loaded.state))
        for branch, pair in ((session, (one, two)), (loaded, (two, one))):
            outcome = self.choose(branch, pair)
            self.assertTrue(outcome.ok, outcome.summary)
            earlier, later = (branch.state.cards[c.object_id] for c in pair)
            self.assertLess(earlier.zone_timestamp, later.zone_timestamp)
            self.replay(branch, load=True)


class DelayedOrder(conversion.ConversionEligibilityTests):
    def test_changed_event(self):
        for conversion_mode in (True, False):
            game = self.session(285027 + int(conversion_mode))
            card = self.add(game.engine, "Trial Envoy // Trial Rival")
            ref = self.schedule_face_change(game.engine, card, conversion=conversion_mode)
            self.place_delayed(game.engine, ref)
            self.checkpoint(game)
            self.assertEqual("permanent.transform_opponent", self.resolve(game).kind)
            restored = self.replay(game, load=True)
            restored.state.stack[-1].context["event"] = "step.end"
            before = authoritative_state_hash(restored.state)
            action = {"action_id": "choose", "choice": "B"}
            self.assertFalse(restored.act("pilot:A", action).ok)
            self.assertEqual(before, authoritative_state_hash(restored.state))
            self.assertTrue(game.act("pilot:A", action).ok)


class Donor(unittest.TestCase):
    def test_live_subtype(self):
        left, right = (Identity(key, key + "1") for key in "ab")
        donor = CharacteristicState("Donor", text="red", executable_text="red",
                                    card_types={"Creature"}, subtypes={"Goblin"})
        for kind, expected in (("elf", "blue"), ("goblin", "red")):
            state = CharacteristicState("Left")
            plan = (transfer("read", 3, left, right),
                    edit("paint", 2, "red", "blue", applies=ObjectQuerySpec(subtypes_any=(kind,))),
                    edit("kind", 1, "Goblin", "Elf"))
            evaluate_continuous_effects(state, plan, context=dict(
                left.to_dict(), text_subject_reader=lambda *_: {left: state, right: donor}))
            self.assertEqual(expected, state.text)
            self.assertEqual(("red", {"Goblin"}), (donor.text, donor.subtypes))
