from types import SimpleNamespace as NS
from unittest import TestCase

from quorune.compiler.linked_exile_activation_nodes import _exclusive_reader_residuals
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.errors import GameRuleError
from quorune.linked_ability_exile_state import (
    exile_batch_for_linked_ability, linked_exile_snapshot, record_linked_ability_exile,
)
from quorune.linked_exile_return import linked_arrivals, _eligible_exiled


class LinkedOrigins(TestCase):
    def setUp(self):
        self.source = ContinuousObjectIdentity("s", "s:1")
        self.cards = [NS(object_id=i, ref=i, logical_object_id=i+":1", zone="exile",
                         is_token=False, is_spell_copy=False, annotations={}) for i in ("b", "a")]
        self.host = NS(state=NS(cards={c.object_id: c for c in self.cards}))

    def test_subject_alias(self):
        for field in ("ref", "logical_object_id"):
            with self.subTest(field=field):
                first, second = self.cards
                original = getattr(second, field)
                setattr(second, field, getattr(first, field))
                with self.assertRaises(GameRuleError):
                    exile_batch_for_linked_ability(self.host, cards=self.cards, source=self.source,
                                                   ability_pair="pair", reason="test")
                with self.assertRaises(GameRuleError):
                    linked_exile_snapshot(self.host, source=self.source, ability_pair="pair")
                setattr(second, field, original)
                self.assertEqual([{}, {}], [c.annotations for c in self.cards])

    def test_arrival_replay(self):
        first, second = self.cards
        arrivals = linked_arrivals(self.cards)
        for pair in ("one", "two"):
            record_linked_ability_exile(self.host, source=self.source, ability_pair=pair, objects=arrivals)
        journal = [x.to_dict() for x in arrivals]
        self.assertEqual(tuple(self.cards), _eligible_exiled(self.host, journal))
        snapshot = linked_exile_snapshot(self.host, source=self.source, ability_pair="one")
        self.assertEqual(tuple(reversed(arrivals)), snapshot.objects)
        first.logical_object_id = "b:2"
        self.assertEqual((second,), _eligible_exiled(self.host, journal))
        self.assertEqual((arrivals[1],), linked_exile_snapshot(
            self.host, source=self.source, ability_pair="two").objects)
        second.is_token = True
        first.zone = "hand"
        self.assertEqual((), linked_arrivals(self.cards))

    def test_reader_scope(self):
        reader = NS(node_id="r", residual_ids=("blocked",))
        sibling = NS(node_id="other", residual_ids=("other",))
        face = NS(face_id="back", nodes=(reader, sibling))
        readers = [(NS(face_id="back"), reader)]
        self.assertEqual({"blocked"}, _exclusive_reader_residuals(face, readers))
        sibling.residual_ids = reader.residual_ids
        self.assertIsNone(_exclusive_reader_residuals(face, readers))
        readers.append((NS(face_id="back"), sibling))
        self.assertIsNone(_exclusive_reader_residuals(face, readers))
