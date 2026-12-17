from __future__ import annotations
from types import SimpleNamespace
import unittest
from quorune.conditional_exile_model import ConditionalExileBinding, conditional_departure_return_objects
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.linked_exile_return_model import ExiledObjectIdentity
from quorune.model import CardInstance


def exiled_card(object_id='held', ref='HELD', owner='B'):
    return CardInstance(object_id=object_id, ref=ref, oracle_id='fixture:conditional-exile-target',
        printed_name='Fixture Held Object', owner=owner, controller=owner, zone='exile',
        zone_change_counter=1)


class ConditionalExileModelTests(unittest.TestCase):
    def binding(self, card=None, source=None, binding_id='until:1'):
        card = card or exiled_card()
        return ConditionalExileBinding(binding_id, source or ContinuousObjectIdentity('source', 'source@0'),
            (ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id),))

    def test_simultaneous_returns_keep_reexiled_card_destination_by_incarnation(self):
        from quorune.conditional_exile_model import (
            OWNER_HAND_RETURN_VERSION, conditional_departure_destinations,
        )
        from quorune.linked_ability_exile_model import OPPOSING_HAND_CREATURE_EXILE_PAIR
        from quorune.conditional_exile_return import return_after_source_departures
        from quorune.errors import GameRuleError
        from unittest.mock import patch

        card = exiled_card()
        old = self.binding(card)
        card.zone_change_counter = 3
        source = ContinuousObjectIdentity('other', 'other@2')
        current = ConditionalExileBinding(
            'other:' + OPPOSING_HAND_CREATURE_EXILE_PAIR, source,
            self.binding(card).objects, schema_version=OWNER_HAND_RETURN_VERSION,
        )
        departures = (old.source, source)
        cards = {card.object_id: card}
        host = SimpleNamespace(state=SimpleNamespace(cards=cards), active_seats=tuple('ABCD'))
        for pair in ((old, current), (current, old)):
            decoded = tuple(ConditionalExileBinding.from_dict(item.to_dict()) for item in pair)
            index = conditional_departure_destinations(decoded, departures)
            self.assertEqual((card,), conditional_departure_return_objects(decoded, departures, cards))
            self.assertEqual((current.objects[0], 'hand'), index['held', 'held@3'])
            self.assertEqual((old.objects[0], 'battlefield'), index['held', 'held@1'])
            self.assertEqual((), conditional_departure_return_objects(decoded, (old.source,), cards))
            with patch('quorune.conditional_exile_return.ZoneTransitionOwner.move_cards_simultaneously') as move:
                with self.assertRaises(GameRuleError):
                    return_after_source_departures(host, decoded, departures, aura_target_refs={'held': 'OTHER'})
                with self.assertRaises(GameRuleError):
                    return_after_source_departures(host, (self.binding(card), current), departures)
                move.assert_not_called()
            self.assertEqual(('exile', 'held@3'), (card.zone, card.logical_object_id))

    def test_aura_resume_rejects_hand_destination_and_changed_ref_before_choice(self):
        from quorune.conditional_exile_model import OWNER_HAND_RETURN_VERSION
        from quorune.linked_ability_exile_model import OPPOSING_HAND_CREATURE_EXILE_PAIR
        from quorune.conditional_exile_return import resume_conditional_aura_choice
        from quorune.errors import GameRuleError

        card = exiled_card()
        host = SimpleNamespace(state=SimpleNamespace(cards={card.object_id: card}))
        original = self.binding(card)
        hand = ConditionalExileBinding(
            'other:' + OPPOSING_HAND_CREATURE_EXILE_PAIR, original.source,
            original.objects, schema_version=OWNER_HAND_RETURN_VERSION,
        )
        changed = original.to_dict()
        changed['objects'][0]['ref'] = 'retired'
        for row in (changed, hand.to_dict()):
            data = dict(schema_version=1, conditional_aura_return=True,
                        source_object_id=card.object_id, source_logical_object_id=card.logical_object_id,
                        controller='B', spec={}, advertised_targets=[], bindings=[row],
                        departures=[original.source.to_dict()], selections=[], aura_targets={}, parent=None)
            with self.assertRaisesRegex(GameRuleError, 'outside the retained return set'):
                resume_conditional_aura_choice(host, SimpleNamespace(continuation=data), error_type=GameRuleError)
        self.assertEqual('exile', card.zone)

        # A later retired row must not overwrite the current Aura.
        from unittest.mock import patch
        card.zone_change_counter = 3
        live = self.binding(card, binding_id='live')
        data.update(source_logical_object_id=card.logical_object_id,
                    bindings=[live.to_dict(), original.to_dict()], advertised_targets=['target'])
        decision = SimpleNamespace(continuation=data, actors=['B'], responses={'B': {'aura_target': 'target'}})
        with patch('quorune.aura.model.enchant_spec_from_dict', return_value=object()), \
                patch('quorune.aura.legal_aura_target_refs', return_value=['target']), \
                patch('quorune.conditional_exile_return.return_after_source_departures') as dispatch:
            host._stabilize = lambda: True
            resume_conditional_aura_choice(host, decision, error_type=GameRuleError)
            dispatch.assert_called_once()
            self.assertEqual({'held': 'target'}, dispatch.call_args.kwargs['aura_target_refs'])
            self.assertEqual((live, original), dispatch.call_args.args[1])
            self.assertEqual((live.source,), dispatch.call_args.args[2])
        self.assertEqual(('exile', 'held@3'), (card.zone, card.logical_object_id))


class ConditionalExileZoneBoundaryTests(unittest.TestCase):
    def test_departure_window_uses_stack_incarnation_even_after_source_returns(self):
        from quorune.errors import GameRuleError
        from quorune.linked_exile_return import resolve_linked_exile_return
        from quorune.linked_exile_return_model import LinkedExileReturnSpec
        from quorune.model import StackItem

        source = exiled_card('source', 'SOURCE', 'A')
        source.zone = 'battlefield'
        source.zone_change_counter = 2
        target = exiled_card('target', 'TARGET', 'B')
        target.zone = 'battlefield'
        for kind in ('activated_ability', 'triggered_ability'):
            with self.subTest(kind=kind):
                item = StackItem(stack_id='entry', ref='ENTRY', kind=kind, controller='A', label='entry',
                                 source_object_id=source.object_id,
                                 context={'source_logical_object_id': 'source@0'})
                host = SimpleNamespace(state=SimpleNamespace(stack=[item], cards={'source': source, 'target': target}))
                origin = dict(stack_ref=item.ref, object_id=source.object_id,
                              logical_object_id='source@0', card_ref=source.ref)
                spec = LinkedExileReturnSpec(schema_version=2, timing='source_departure')

                def resolve(raw):
                    effect = dict(op='linked_exile_return', binding_id='blink:timing', spec=spec.to_dict(),
                                  phase='exile', cards=[target.ref], _runtime_source=raw)
                    return resolve_linked_exile_return(host, effect, actor='A',
                                                       operation=effect['op'], reason='departure window')

                for mutation in ({'logical_object_id': source.logical_object_id},
                                 {'object_id': target.object_id}, {'untrusted': True}):
                    with self.assertRaises(GameRuleError):
                        resolve({**origin, **mutation})
                    self.assertNotIn('linked_exile_returns', item.context)
                self.assertEqual([], resolve(origin))
                self.assertEqual([], item.context['linked_exile_returns']['blink:timing']['objects'])
                with self.assertRaises(GameRuleError):
                    resolve(origin)
                self.assertEqual(('battlefield', 'target@1'), (target.zone, target.logical_object_id))

    def test_native_mixed_destinations_ignore_retired_holds_in_both_orders(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as Actions
        from quorune.conditional_exile_model import OWNER_HAND_RETURN_VERSION
        from quorune.linked_ability_exile_model import OPPOSING_HAND_CREATURE_EXILE_PAIR
        from quorune.zone_transitions import ZoneTransitionOwner

        Actions.setUpClass()
        try:
            for reverse in (False, True):
                actions = Actions()
                session = actions.session(6100399)
                engine = session.engine
                owner = ZoneTransitionOwner(engine)
                first, second = [actions.add(engine, 'Generic Bound Mentor', seat=seat, ref='source-' + seat)
                                 for seat in 'AC']
                held, other = [actions.add(engine, 'Generic Bound Body', seat=seat, zone='exile', ref='held-' + seat)
                               for seat in 'BD']

                def retain(source, card, name, version=1):
                    owner.remember_conditional_exile(ConditionalExileBinding(
                        name, ContinuousObjectIdentity(source.object_id, source.logical_object_id),
                        (ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id),),
                        schema_version=version))

                retain(first, held, 'old')
                retain(first, other, 'current-battlefield')
                owner.move_card(held.object_id, 'hand', reason='original exile ends')
                owner.move_card(held.object_id, 'exile', reason='new hand exile')
                retain(second, held, 'current:' + OPPOSING_HAND_CREATURE_EXILE_PAIR, OWNER_HAND_RETURN_VERSION)
                self.assertEqual([other.ref], session.projector._obj(first, 'spectator')['linked_exile'])
                sources = (second, first) if reverse else (first, second)
                owner.move_cards_simultaneously(tuple((s.object_id, 'hand') for s in sources),
                                                reason='simultaneous mixed returns')
                self.assertEqual(('hand', 3), (held.zone, held.zone_change_counter))
                self.assertIn(held.object_id, session.state.players['B'].zones['hand'])
                self.assertEqual(('battlefield', 'D', 1), (other.zone, other.controller, other.zone_change_counter))
                self.assertEqual([], session.state.stack)
                self.assertNotIn('linked_exile', session.projector._obj(first, 'spectator'))
        finally:
            Actions.tearDownClass()
