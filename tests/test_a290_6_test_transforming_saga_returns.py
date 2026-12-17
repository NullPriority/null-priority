from types import SimpleNamespace
import unittest
from quorune.linked_exile_return import transformed_return_face

class TransformingSagaModelTests(unittest.TestCase):

    def test_modified_copy_uses_physical_card_for_transformed_return(self):
        from quorune.permanent_transform import _physical_record
        physical = SimpleNamespace(layout='modal_dfc', faces=({'name': 'Recovery', 'type_line': 'Sorcery'}, {'name': 'Sanctuary', 'type_line': 'Land'}))
        copied = SimpleNamespace(layout='meld', faces=())
        host = SimpleNamespace(card_db=SimpleNamespace(by_oracle_id=lambda oid: physical), card_record=lambda card: copied)
        card = SimpleNamespace(oracle_id='original', annotations={'copy_overrides': {'name': 'Copy'}})
        self.assertEqual('Sanctuary', transformed_return_face(_physical_record(host, card)))
        self.assertIsNone(transformed_return_face(copied))

    def test_only_the_selected_physical_spell_face_is_refused(self):
        from quorune.entry_results import EntryFacePlan, plan_entry_face
        for layout in ('transform', 'modal_dfc'):
            for kind in ('Instant', 'Sorcery'):
                with self.subTest(layout=layout, kind=kind):
                    record = SimpleNamespace(layout=layout, faces=({'name': 'Front', 'type_line': 'Creature'}, {'name': 'Back', 'type_line': kind}))
                    self.assertEqual(EntryFacePlan('battlefield', 'Front'), plan_entry_face(record, origin='exile'))
                    for origin in ('hand', 'graveyard', 'exile', 'library'):
                        for instruction in ('transformed', 'converted'):
                            self.assertEqual(EntryFacePlan(None, None), plan_entry_face(record, origin=origin, instruction=instruction))
                            land = SimpleNamespace(layout=layout, faces=(record.faces[1], {'name': 'Sanctuary', 'type_line': 'Land'}))
                            self.assertEqual(EntryFacePlan('battlefield', 'Sanctuary'), plan_entry_face(land, origin=origin, instruction=instruction))
                    self.assertEqual(EntryFacePlan('graveyard', None), plan_entry_face(record, origin='stack', face='Back'))
