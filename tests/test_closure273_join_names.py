import unittest
from types import SimpleNamespace

from quorune.compiler.case_context_nodes import case_scope, SolvedChild
from quorune.entry_designations import resolve_entry_card_name
from quorune.model import CardInstance, PlayerState
from quorune.permanent_designations import current_solved


class DesignationTests(unittest.TestCase):
    def test_copy_must_solve_independently(self):
        players = {s: PlayerState(s, s, life=20) for s in 'ABC'}
        card = CardInstance('p1', 'r1', 'o1', 'Case', 'B', 'B', 'battlefield')
        for child in SolvedChild:
            scope = case_scope('To solve — You have 20 or more life.\nSolved — ' + child.value)
            if not current_solved(card):
                self.assertTrue(scope.end_step(card, 'B', players=players).resolve(card, players=players))
            copy = CardInstance.from_dict({**card.to_dict(), 'object_id': 'p2'})
            self.assertIsNone(scope.available_child(copy))
            pending = scope.end_step(copy, 'B', players=players)
            players['B'].life = 19
            self.assertFalse(pending.resolve(copy, players=players))
            players['B'].life = 20
            retry = scope.end_step(copy, 'B', players=players)
            self.assertTrue(retry.resolve(copy, players=players))
            self.assertEqual(child, scope.available_child(copy))
            self.assertIsNone(scope.end_step(copy, 'B', players=players))
            self.assertTrue(current_solved(card))

    def test_reviewed_identity_and_face_types(self):
        record = SimpleNamespace(name='Origin of Spider-Man', type_line='Enchantment',
                                 oracle_id='7fbe9056-190f-40a1-bee9-59ebd6f981f5', faces=())
        db = SimpleNamespace(lookup=lambda name, **kwargs: record)
        def choose(name, trait):
            return resolve_entry_card_name(db, name, nonland=True, required_types=(trait,))
        alias = 'A Most Helpful Weaver'
        self.assertEqual(record.name, choose(alias, 'enchantment'))
        with self.assertRaises(ValueError):
            choose(alias + 's', 'enchantment')
        face = {'name': record.name, 'type_line': record.type_line}
        record.faces = (face, face)
        with self.assertRaises(ValueError):
            choose(alias, 'enchantment')
        record.faces = ()
        record.name = 'Chittering Host'
        record.type_line = 'Creature — Eldrazi Horror'
        self.assertEqual(record.name, choose(record.name, 'creature'))
        with self.assertRaises(ValueError):
            choose(record.name, 'legendary')
        for alternate, traits in [('Stabwhisker the Odious', 'Legendary Creature'),
                                  ('Pest Friend', 'Sorcery'), ('Charring Bite', 'Sorcery'),
                                  ('Zoological Study', 'Sorcery')]:
            record.faces = ({'name': 'Front', 'type_line': 'Creature'},
                            {'name': alternate, 'type_line': traits})
            self.assertEqual(alternate, choose(alternate, traits.split()[0]))
            with self.assertRaises(ValueError):
                choose('Front', traits.split()[0])
            if traits == 'Sorcery':
                with self.assertRaises(ValueError):
                    choose(alternate, 'creature')

    def test_public_marker_tracks_original(self):
        from quorune.card_inspection_projection import _project_permanent_designations

        def projected(card):
            result = {}
            _project_permanent_designations(result, card, visible=True, cards={}, is_public=lambda c: True)
            return result

        players = {'B': PlayerState('B', 'B', life=20)}
        card = CardInstance('p1', 'r1', 'o1', 'Case', 'B', 'B', 'battlefield')
        scope = case_scope('To solve — You have 20 or more life.\nSolved — {2}: Draw a card.')
        self.assertNotIn('solved', projected(card))
        self.assertTrue(scope.end_step(card, 'B', players=players).resolve(card, players=players))
        restored = CardInstance.from_dict(card.to_dict())
        restored.controller = 'A'
        self.assertIs(projected(restored)['solved'], True)
        restored.zone_change_counter += 2
        self.assertNotIn('solved', projected(restored))

    def test_restriction_equivalence_both_directions(self):
        from unittest.mock import patch
        from quorune.semantic_runtime.activation_restrictions import (
            ActivationRestrictionContext, ChosenNameNonmanaProhibitionHandler,
        )
        from quorune.semantic_runtime import static_cast_rules as casting

        handler = ChosenNameNonmanaProhibitionHandler()
        descriptor = dict(handler_id=handler.handler_id, event=handler.event,
                          schema_version=handler.schema_version, source_name_relation='chosen_name',
                          ability_scope='nonmana')
        canonical, alias = "Greymond, Avacyn's Stalwart", 'Rick, Steadfast Leader'
        for chosen, candidate in ((canonical, alias), (alias, canonical), (canonical, alias + 's')):
            context = ActivationRestrictionContext('r1', chosen, candidate, False, 'A', None, None, None, False)
            expected = candidate != alias + 's'
            self.assertEqual(expected, bool(handler.lower(descriptor, context)))
            rule = SimpleNamespace(chosen_name=True, source_chosen_name=chosen,
                                   required_enchant_spec=None, spell_queries=(object(),))
            with patch.object(casting, 'object_matches_query', return_value=True):
                self.assertEqual(expected, casting._rule_matches_spell(rule, None, spell_name=candidate))
