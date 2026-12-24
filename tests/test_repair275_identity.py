from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase

from quorune.characteristic_evaluation_host import CharacteristicEvaluationHostMixin
from quorune.characteristic_read_frames import characteristic_read_frame
from quorune.game_frame import _fresh
from quorune.model import CardInstance, StackItem, DelayedTrigger
from quorune.object_query import (
    ObjectDescription, ObjectQueryError, ObjectQuerySpec, contextual_you,
    object_query_result, query_objects, requested_controller,
)
from quorune.trigger_batches import TriggerOccurrence


def make(zone):
    return CardInstance("id", "r", "oracle", "Printed", "A", "B", zone)


def row(card):
    return object_query_result(card, {}, type_parts=((), (), ()),
                               known_to_actor=True, attached_to_ref=None)


class IdentityTests(TestCase):
    def test_zones(self):
        card = make("battlefield")
        restored = CardInstance.from_dict(card.to_dict())
        fresh = _fresh(restored, "library", ["A", "B", "C"])
        self.assertEqual((fresh.owner, fresh.controller), ("A", "A"))
        self.assertNotEqual(card.logical_object_id, fresh.logical_object_id)
        rows = tuple(row(make(zone)) for zone in (
            "library", "hand", "command", "exile", "stack", "battlefield", "graveyard", "outside"
        ))
        self.assertEqual([r.controller for r in rows], [None] * 4 + ["B", "B", None, None])
        self.assertEqual([requested_controller(r) for r in rows], list("AAAABBAA"))
        for source in (rows, iter(rows)):
            self.assertEqual(query_objects(source, ObjectQuerySpec(controller="B")), rows[4:6])

    def test_repair275_identity_IdentityTests_outside(self):
        owner = CardInstance.outside_owner
        self.assertEqual(owner(involved=make("battlefield"), sideboard_starter="C", legal_owner="B"), "A")
        self.assertEqual(owner(sideboard_starter="C", legal_owner="B"), "C")
        self.assertEqual(owner(legal_owner="B"), "B")
        with self.assertRaises(ValueError):
            owner(sideboard_starter="", legal_owner="B")
        with self.assertRaises(ValueError):
            replace(make("hand"), object_kind="dungeon", controller="A")
        dungeon = replace(make("command"), object_kind="dungeon", controller="A")
        self.assertIsNone(row(dungeon).controller)

    def test_pending(self):
        card = make("graveyard")
        event = TriggerOccurrence.from_dict(dict(
            stack_id="s", ref="t", label="ability", kind="triggered_ability",
            controller="A", source_object_id=card.object_id,
            context={"source_logical_object_id": card.logical_object_id},
        ))
        restored = TriggerOccurrence.from_dict(event.to_dict())
        self.assertEqual(contextual_you(restored), "A")
        desc = ObjectDescription.for_source(ObjectQuerySpec(), restored)
        match = row(card)
        self.assertEqual(query_objects((match, replace(match, known_to_actor=False),
                                       replace(match, logical_object_id="other")), desc), (match,))
        card.zone = "battlefield"
        self.assertEqual(contextual_you(card), "B")
        self.assertEqual(contextual_you(card, attempting_player="C"), "C")
        delayed = DelayedTrigger("d", "t", "A", "ability", "id", "event", {}, {})
        activated = StackItem("s", "t", "activated_ability", "C", "ability")
        for ability, actor in ((restored, "A"), (delayed, "A"), (activated, "C")):
            self.assertEqual(contextual_you(ability), actor)
            with self.assertRaises(ObjectQueryError):
                contextual_you(ability, attempting_player="B")

    def test_projected(self):
        data = dict(name="Effective", mana_cost="{B}", oracle_text="display",
                    executable_oracle_text="rules", defense="4", loyalty=True,
                    hand_modifier="-1", life_modifier="+2", colors=["W"], color_indicator=["B"])
        host = SimpleNamespace(
            state=SimpleNamespace(turn_sequence=0),
            _attachment_public_state=lambda *a, **k: (False, False, False),
            _type_parts=lambda line: ((), (), ()),
            _effective_card_data=lambda *a, **k: data,
            _effective_card_selection=lambda card, fields, **k: {
                key: data[key] for key in fields if key in data
            },
        )
        read = CharacteristicEvaluationHostMixin._public_object_query_result
        card = make("stack")
        full = read(host, card)
        with characteristic_read_frame(host):
            result = read(host, card)
        facts = result.characteristics
        self.assertEqual(facts, full.characteristics)
        self.assertEqual((facts["rules_text"], facts["name"], facts["colors"]),
                         ("rules", "Effective", ("W",)))
        self.assertEqual((facts["defense"], facts["hand_modifier"], facts["life_modifier"]), (4, -1, 2))
        self.assertNotIn("loyalty", facts)
        self.assertEqual(replace(result, tapped=True, controller="C").characteristics, facts)
        with self.assertRaises(ObjectQueryError):
            _ = replace(result, known_to_actor=False).characteristics
