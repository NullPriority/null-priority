import unittest
from dataclasses import replace

from quorune.attachments import attachment_source_allowed, attach_objects, AttachmentRelationError
from quorune.characteristic_evaluation import evaluate_card_characteristics, type_parts
from quorune.compiler.changeling_characteristics import lower_changeling_characteristic_fragment
from quorune.compiler.devoid_characteristics import lower_devoid_characteristic_fragment
from quorune.model import CardInstance


def card(zone, key="x"):
    return CardInstance(key, key, key, "Example", "A", "A", zone)


class Characteristics(unittest.TestCase):
    def test_outside(self):
        devoid = lower_devoid_characteristic_fragment("Devoid", ("devoid",))
        changeling = lower_changeling_characteristic_fragment("Changeling", ("changeling",))
        base = dict(type_line="Creature", mana_cost="{U}", colors=["U"], color_identity=["U"],
                    ability_fragments=[x.handlers[0]["fragment"] for x in (devoid, changeling)])
        for zone in ("outside", "outside_game", "hand"):
            subject = card(zone)
            data = evaluate_card_characteristics(subject, base)
            self.assertEqual(data, evaluate_card_characteristics(subject, base))
            self.assertEqual(data["colors"], [])
            self.assertEqual(data["color_identity"], ["U"])
            types = type_parts(data["type_line"])[1]
            self.assertTrue({"angel", "phyrexian"} <= types)
            self.assertNotIn("equipment", types)
            plain = evaluate_card_characteristics(subject, dict(base, ability_fragments=[]))
            self.assertEqual(plain["colors"], ["U"])
            self.assertNotIn("angel", type_parts(plain["type_line"])[1])
        with self.assertRaisesRegex(ValueError, "Outside-game"):
            evaluate_card_characteristics(replace(card("outside_game"), phased_out=True), base)

    def test_repair275_characteristics_Characteristics_fortification(self):
        self.assertTrue(attachment_source_allowed({"artifact"}, {"fortification"}))
        self.assertFalse(attachment_source_allowed({"artifact", "creature"}, {"fortification"}))
        self.assertTrue(attachment_source_allowed({"artifact", "creature"}, {"equipment"}))
        cards = {key: card("battlefield", key) for key in ("source", "land")}
        source, land = cards.values()
        self.assertTrue(attach_objects(cards, source, land, source_timestamp=8).changed)
        self.assertFalse(attach_objects(cards, source, land, source_timestamp=9).changed)
        with self.assertRaises(AttachmentRelationError):
            attach_objects(cards, source, replace(land), source_timestamp=10)
        self.assertEqual((source.zone_timestamp, source.attached_to, land.attachments),
                         (8, "land", ["source"]))
