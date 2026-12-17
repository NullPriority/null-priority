from types import SimpleNamespace as Obj
import unittest

from quorune.opponent_library_exile_model import private_bottom_effect, validate_each_opponent_top_exile
from quorune.rules.poison_private_exile import PrivateBottomBatch
from quorune.rules.private_opponent_top_exile import current_private_top_exile_permission, private_permanent_cast_face


class PrivateBottomTests(unittest.TestCase):
    def test_nonowner_count_never_reads_its_own_type_layer(self):
        from unittest.mock import patch
        from quorune.characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
        from quorune.dynamic_characteristics import query_characteristic_count
        from quorune.object_predicate import ObjectQuerySpec

        query = ObjectQuerySpec(zones=("battlefield",), controlled_by_nonowner=True)
        quantity = CharacteristicQuantitySpec(scope=CharacteristicQuantityScope.CONTROLLER_ZONE, query=query)
        cards = {
            key: Obj(object_id=key, ref=key, printed_name=key, owner=owner, controller='A',
                     zone='battlefield', phased_out=key == 'phased', is_token=key == 'token')
            for key, owner in [('source', 'A'), ('owned', 'A'), ('token', 'B'), ('phased', 'B'), ('taken', 'C')]
        }
        field = list(cards)
        host = Obj(state=Obj(players={'A': Obj(zones={'battlefield': field})}, cards=cards))
        with patch('quorune.dynamic_characteristics.read_object_query_characteristics',
                   side_effect=AssertionError('Recursive layer read')):
            self.assertEqual(2, query_characteristic_count(host, cards['source'], quantity))
            cards['phased'].phased_out = False
            self.assertEqual(3, query_characteristic_count(host, cards['source'], quantity))
            cards['taken'].controller = 'C'
            field.remove('taken')
            self.assertEqual(2, query_characteristic_count(host, cards['source'], quantity))

    def test_selection_and_committed_viewer(self):
        card = Obj(owner='B', zone='library', object_id='b', is_card_object=True,
                   logical_object_id='b:1', annotations={}, face_down=False)
        players = {seat: Obj(in_game=True, zones={'library': ids})
                   for seat, ids in [('A', ['a']), ('B', ['b', 'top']), ('C', [])]}
        state = Obj(players=players, cards={'b': card})
        host = Obj(state=state, apnap_order=lambda: tuple(players))
        batch = PrivateBottomBatch('A', None)
        self.assertEqual((('b', 'exile'),), batch.selections(host, 'A'))
        batch.grant_committed(card)
        self.assertFalse(card.annotations)
        card.zone, card.face_down = 'exile', True
        batch.grant_committed(card)
        self.assertEqual(['A'], card.known_to)
        permission = current_private_top_exile_permission(state, 'A', card)
        self.assertTrue(permission['color_only'])
        self.assertFalse(permission['allow_land'])
        self.assertFalse(permission['allow_spell'])
        for seat in ('B', 'C'):
            self.assertIsNone(current_private_top_exile_permission(state, seat, card))
        card.logical_object_id = 'b:2'
        self.assertIsNone(current_private_top_exile_permission(state, 'A', card))

    def test_exact_effect_and_selected_face(self):
        self.assertTrue(validate_each_opponent_top_exile(private_bottom_effect()))
        for override in ({'cast': 'spell'}, {'position': 'top'}, {'free': True}):
            with self.assertRaises(ValueError):
                validate_each_opponent_top_exile({**private_bottom_effect(), **override})
        record = Obj(faces=[{'name': 'Front', 'type_line': 'Creature — Wizard'},
                            {'name': 'Back', 'type_line': 'Instant — Adventure'}])
        card = Obj(annotations={'prospective_cast_face': True}, active_face='Front')
        self.assertTrue(private_permanent_cast_face(record, card))
        for name in ('Back', 'Unknown'):
            card.active_face = name
            self.assertFalse(private_permanent_cast_face(record, card))
        for line in ('Land', 'Artifact Land', 'Sorcery', 'Instant — Creature'):
            self.assertFalse(private_permanent_cast_face(Obj(faces=[], type_line=line), card))
