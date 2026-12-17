import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CombatState
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

class HandNinjutsuGrantTests(InheritedNativeFixture, unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / 'hand-ninjutsu.sqlite3'
        fixtures = ROOT / 'tests' / 'fixtures'

        def subset(source: str, output: str, names: set[str]) -> Path:
            payload = json.loads((fixtures / source).read_text(encoding='utf-8'))
            cards = [card for card in payload['cards'] if card['name'] in names]
            if {card['name'] for card in cards} != names:
                raise ValueError(f'Missing hand Ninjutsu fixture from {source}')
            identities = {card['oracle_id'] for card in cards}
            path = database.with_name(output)
            path.write_text(json.dumps({**payload, 'cards': cards, 'rulings': [row for row in payload['rulings'] if row['oracle_id'] in identities]}), encoding='utf-8')
            return path
        build_fixture_database([fixtures / 'bound-effect-program-cards.json', subset('fixed-combat-entry-keyword-lifecycle-cards.json', 'hand-ninjutsu-combat-cards.json', {'Generic Returning Attacker', 'Generic Ninjutsu Adept', 'Silver-Fur Master'}), fixtures / 'activation-view-equivalence-cards.json', fixtures / 'ability-kind-cost-modifier-cards.json', subset('fixed-qualified-stack-copy-cards.json', 'hand-ninjutsu-copy-card.json', {'Lithoform Engine'}), fixtures / 'hand-ninjutsu-grant-cards.json', fixtures / 'private-fixed-top-take-or-graveyard-cards.json'], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Hand ninjutsu witness', [DeckEntry('Generic Bound Commander', 1, 'commander'), DeckEntry('Generic Bound Plains', 30)], ['Generic Bound Commander'])

    def prepare_combat(self, game, assignments, *, blocked=(), before_blockers=False):
        self.prepare(game, mana={'U': 4, 'B': 3, 'C': 7})
        engine = game.engine
        engine.state.config.semantic_policy = 'trusted_only'
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.phase_index = 5
        engine.state.phase = 'combat'
        engine.state.step = 'declare_blockers'
        engine.state.combat = CombatState(attackers_declared=True, blockers_declared=not before_blockers, had_attacking_creature=True, defending_players=[*dict.fromkeys((defender for _, defender in assignments))], attackers={card.object_id: defender for card, defender in assignments}, attack_target_context={card.object_id: {'target': defender, 'kind': 'player', 'defending_player': defender} for card, defender in assignments}, blockers={card.object_id: [] for card in blocked})
        for card, defender in assignments:
            card.attacking = defender
        engine._grant_priority('A')
        engine.pump()

    def activate_ninjutsu(self, game, offer, cost):
        self.priority(game, 'A')
        result = game.act('pilot:A', {'action_id': offer['id'], 'cost_objects': [cost.ref], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)

    @staticmethod
    def grant_offer(offers):
        return next((offer for offer in offers if '#ninjutsu-' in offer['ability']))

    @staticmethod
    def intrinsic_offer(offers):
        return next((offer for offer in offers if offer['ability'] == 'ab1'))

    def test_intrinsic_reveals_follow_each_payment_in_either_counter_order(self):
        self._overlapping_reveals(('intrinsic lower', 'intrinsic upper', 'intrinsic legacy'))

    def _overlapping_reveals(self, scenarios):

        def offered_activations(game, source):
            packet = game.packet('pilot:A', full=True)
            return [offer for offer in packet['decision']['ctx']['legal']['actions'] if offer['id'].startswith(f'activate:{source.ref}:')]

        def assert_hand_reveal(game, card, viewers):
            current = game.state.cards[card.object_id]
            self.assertEqual('hand', current.zone)
            self.assertEqual(viewers, current.revealed_to)
            for seat in 'BCD':
                hand = game.packet(f'pilot:{seat}', full=True)['state']['players']['A']
                self.assertEqual(seat in viewers, any((row['id'] == card.ref for row in hand.get('known_hand', ()))))
        for seed, scenario in enumerate(scenarios, start=70249020):
            with self.subTest(scenario=scenario):
                game = self.session(seed)
                intrinsic = scenario.startswith('intrinsic ')
                legacy = scenario in {'intrinsic legacy', 'lower first with a legacy copy'}
                if not intrinsic:
                    self.add(game.engine, 'Satoru Umezawa', ref='reveal-provider')
                if legacy:
                    game.state.ninjutsu_reveal_version = None
                source_name = 'Generic Returning Attacker' if scenario == 'repeated grant' else 'Generic Ninjutsu Adept'
                ninja = self.add(game.engine, source_name, zone='hand', ref='reveal-card')
                first = self.add(game.engine, 'Generic Returning Attacker', ref='reveal-first-attacker')
                second = self.add(game.engine, 'Generic Returning Attacker', ref='reveal-second-attacker')
                counter_b = self.add(game.engine, 'Stifle', seat='B', zone='hand', ref='reveal-counter-b')
                counter_c = self.add(game.engine, 'Stifle', seat='C', zone='hand', ref='reveal-counter-c')
                if scenario == 'lower first with a legacy copy':
                    copier = self.add(game.engine, 'Lithoform Engine', ref='reveal-copier')
                if scenario == 'new incarnation':
                    bounce = self.add(game.engine, 'Unsummon', seat='B', zone='hand', ref='reveal-bounce')
                self.prepare_combat(game, ((first, 'C'), (second, 'D')))
                game.state.players['B'].mana_pool['U'] = 2
                game.state.players['C'].mana_pool['U'] = 1
                if scenario in {'upper first', 'new incarnation', 'intrinsic lower'}:
                    ninja.revealed_to.append('C')
                baseline = list(ninja.revealed_to)
                original_incarnation = ninja.logical_object_id
                public = list(game.engine.seats)
                self.checkpoint(game)
                assert_hand_reveal(game, ninja, baseline)
                first_offer = self.grant_offer if scenario in {'repeated grant', 'upper first'} else self.intrinsic_offer
                upper_first = scenario in {'upper first', 'intrinsic upper', 'intrinsic legacy'}
                second_offer = self.intrinsic_offer if intrinsic or upper_first else self.grant_offer
                self.activate_ninjutsu(game, first_offer(offered_activations(game, ninja)), first)
                original, = (item for item in game.state.stack if item.source_object_id == ninja.object_id)
                copied_ref = None
                if scenario == 'lower first with a legacy copy':
                    self.priority(game, 'A')
                    copy_action = next((offer for offer in offered_activations(game, copier) if original.ref in json.dumps(offer.get('target_schema', {}))))
                    result = game.act('pilot:A', {'action_id': copy_action['id'], 'targets': [original.ref], 'pay': 'auto'})
                    self.assertTrue(result.ok, result.summary)
                    self.resolve_top(game)
                    copied = game.state.stack[-1]
                    self.assertEqual(original.ref, copied.context.get('copied_from_stack'))
                    copied_ref = copied.ref
                self.priority(game, 'A')
                offer = second_offer(offered_activations(game, ninja))
                command = {'action_id': offer['id'], 'cost_objects': [second.ref], 'pay': 'auto'}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act('pilot:B', command).ok)
                self.assertFalse(game.act('pilot:A', {**command, 'cost_objects': [first.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                assert_hand_reveal(game, ninja, public)
                self.activate_ninjutsu(game, offer, second)
                latest_ref = game.state.stack[-1].ref
                self.assertNotEqual(original.ref, latest_ref)
                game = self.replay(game, load=True)
                if intrinsic:
                    self.assertEqual(None if legacy else 1, game.state.ninjutsu_reveal_version)
                    for item in game.state.stack:
                        reveal = item.context['ninjutsu_reveal']
                        self.assertEqual(None if legacy else item.ref, reveal.get('activation_stack_ref'))
                assert_hand_reveal(game, ninja, public)
                if scenario == 'new incarnation':
                    self.resolve_top(game)
                    self.assertEqual('battlefield', game.state.cards[ninja.object_id].zone)
                    self.cast_for(game, 'B', bounce, [ninja.ref])
                    self.resolve_top(game)
                    returned = game.state.cards[ninja.object_id]
                    self.assertEqual('hand', returned.zone)
                    self.assertNotEqual(original_incarnation, returned.logical_object_id)
                    self.assertEqual([], returned.revealed_to)
                    self.cast_for(game, 'C', counter_c, [original.ref])
                    self.resolve_top(game)
                    self.assertNotIn(original.ref, [item.ref for item in game.state.stack])
                    self.assertEqual([], game.state.cards[ninja.object_id].revealed_to)
                else:
                    removed, survivor = (latest_ref, original.ref) if upper_first else (original.ref, latest_ref)
                    self.cast_for(game, 'B', counter_b, [removed])
                    self.resolve_top(game)
                    refs = {item.ref for item in game.state.stack}
                    self.assertNotIn(removed, refs)
                    self.assertIn(survivor, refs)
                    assert_hand_reveal(game, ninja, public)
                    self.cast_for(game, 'C', counter_c, [survivor])
                    self.resolve_top(game)
                    refs = {item.ref for item in game.state.stack}
                    self.assertNotIn(survivor, refs)
                    if copied_ref is not None:
                        self.assertIn(copied_ref, refs)
                    assert_hand_reveal(game, ninja, baseline)
                self.replay(game)
