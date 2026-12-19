import unittest

from quorune.continuous_effects import (
    CharacteristicState, ContinuousEffect, ContinuousObjectIdentity as Identity,
    ContinuousOperation, Layer, evaluate_continuous_effects,
)
from quorune.continuous_effect_model import ContinuousEffectDuration, ContinuousEffectOrigin
from quorune.object_predicate import ObjectQuerySpec


def edit(key, timestamp, old, new, **options):
    op = ContinuousOperation("replace_text", {"from": old, "to": new})
    return ContinuousEffect(key, "source", Layer.TEXT, "3", timestamp, (op,), **options)


def transfer(key, timestamp, recipient, donor, mode="full_text"):
    op = ContinuousOperation("transfer_text", {
        "mode": mode, "recipient": recipient.to_dict(), "donor": donor.to_dict(),
    })
    return ContinuousEffect(key, "source", Layer.TEXT, "3", timestamp, (op,))


class LayerReads(unittest.TestCase):
    def test_subtype_dependency(self):
        change = edit("kind", 2, "Goblin", "Elf")
        for subtype, expected in (("elf", "blue"), ("goblin", "red")):
            paint = edit("paint", 1, "red", "blue",
                         applies=ObjectQuerySpec(subtypes_any=(subtype,)))
            for plan in ((change, paint), (paint, change)):
                state = CharacteristicState("Maker", text="red", executable_text="red",
                                            card_types={"Creature"}, subtypes={"Goblin"})
                evaluate_continuous_effects(state, plan)
                self.assertEqual(state.text, expected)
                self.assertEqual(state.subtypes, {"Elf"})

    def test_visible_chain(self):
        a, b, c = (Identity(key, key + "1") for key in "abc")
        red = CharacteristicState("Right", text="red", executable_text="red")
        middle = CharacteristicState("Middle", text="green", executable_text="green")
        paint = edit("paint", 2, "red", "blue", locked_objects=(b,),
                     origin=ContinuousEffectOrigin.RESOLUTION,
                     duration=ContinuousEffectDuration.UNTIL_END_OF_TURN)
        for mode in ("exchange_boxes", "full_text"):
            first = transfer("first", 1, b, c, mode)
            last = transfer("last", 3, a, b)
            for hidden, expected in ((None, "blue"), (c, "green"), (b, ""), (None, "blue")):
                state = CharacteristicState("Left")
                visible = {a: state, b: middle, c: red}

                def reader(mask, left, right):
                    if hidden in (left, right):
                        return {}
                    return {key: visible[key] for key in (left, right)}

                evaluate_continuous_effects(state, (last, paint, first),
                                            context=dict(a.to_dict(), text_subject_reader=reader))
                self.assertEqual(state.text, expected)
                self.assertEqual((middle.text, red.text), ("green", "red"))
