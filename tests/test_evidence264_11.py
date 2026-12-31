"""CR 111.10 battlefield observations and rejected actions, November 2026."""

import scenario_protocol_fixture as scenario
import unittest

from quorune.compiler.token_templates import fixed_token_creation_effect_template
from quorune.defined_token_faces import DEFINED_TOKEN_FACES_FIELD, incubator_definition
from quorune.enchant_spec import SimpleEnchantSpec
from quorune.record import authoritative_state_hash
from tests.engine_card_fixture_support import bind_witness_methods
import test_predefined_roles as _fixture_mod


@bind_witness_methods(_fixture_mod.PredefinedRoleNativeTests, "session", "add", "checkpoint", "ready", "replay", "resolve")
class PredefinedTokenEvidence(unittest.TestCase):

    setUpClass = classmethod(_fixture_mod.PredefinedRoleNativeTests.setUpClass.__func__)
    tearDownClass = classmethod(_fixture_mod.PredefinedRoleNativeTests.tearDownClass.__func__)
    register_fixture_cards_on_add = True

    def accept(self, session, **command):
        result = scenario.accepted_action(self, session.act, 'pilot:A', command)

    def deny(self, session, **command):
        before = authoritative_state_hash(session.state)
        result = scenario.rejected_action_without_message(self, session.act, 'pilot:A', command)
        self.assertEqual(before, authoritative_state_hash(session.state))

    def offers(self, session):
        packet = session.packet('pilot:A', full=True)
        return packet['decision']['ctx']['legal']['actions']

    def ordinary(self, engine, name, *, tapped=False):
        effect = fixed_token_creation_effect_template(f'Create a {name} token.').compiled()[1][0]
        ref, = engine.create_token('A', name=effect['name'], tapped=tapped,
                                   characteristics=effect['characteristics'])
        token = engine._resolve_object('A', ref)
        self.assertTrue(token.is_token)
        self.assertEqual('battlefield', token.zone)
        if name != 'Walker':
            data = engine._copyable_characteristics(token)
            self.assertEqual('Token Artifact — ' + name, data['type_line'])
            self.assertFalse(data.get('colors'))
        return token

    def main(self, session, mana):
        from test_incubate_rules import DefinedTokenNativeTests

        DefinedTokenNativeTests.priority(self, session, mana)
        self.checkpoint(session)

    def test_gold_pays_each_color_once_even_when_tapped(self):
        session = self.session(2641101)
        coins = [self.ordinary(session.engine, 'Gold', tapped=True) for _ in range(5)]
        self.main(session, {})
        for coin, color in zip(coins, 'WUBRG'):
            self.assertTrue(coin.tapped)
            command = dict(action_id='activate:' + coin.ref + ':ab1', mana_output={color: 1})
            self.accept(session, **command)
            self.assertEqual('outside', session.state.cards[coin.object_id].zone)
            self.assertEqual(1, session.state.players['A'].mana_pool[color])
            self.assertFalse(session.state.stack)
            self.deny(session, **command)
        self.assertEqual(5, sum(session.state.players['A'].mana_pool.values()))
        self.replay(session, load=True)

    def test_walker_enters_with_literal_name_and_no_grants(self):
        engine = self.session(2641102).engine
        walker = self.ordinary(engine, 'Walker')
        self.assertEqual('Walker', engine.display_name(walker.object_id))
        data = engine._copyable_characteristics(walker)
        self.assertEqual('Token Creature — Zombie', data['type_line'])
        self.assertEqual(['B'], list(data['colors']))
        self.assertEqual((2, 2), self.stats(engine, walker))
        self.assertFalse(data.get('keywords'))
        self.assertFalse(data.get('oracle_text'))
        self.assertFalse(engine._compiled_ability_fragments(walker))
        self.assertFalse(list(engine._activated_abilities(walker)))

    def test_blood_cannot_discard_while_tapped(self):
        session = self.session(2641103)
        token = self.ordinary(session.engine, 'Blood', tapped=True)
        self.main(session, {'C': 1})
        cost = session.state.cards[session.state.players['A'].zones['hand'][0]]
        key = 'activate:' + token.ref + ':ab1'
        self.assertNotIn(key, [a['id'] for a in self.offers(session)])
        self.deny(session, action_id=key, cost_cards=[cost.ref], pay='auto')

    def test_transform_rejects_one_mana_and_preserves_front(self):
        session = self.session(2641104)
        front = incubator_definition(legacy_name=False)
        ref, = session.engine.create_token('A', name='Incubator Token',
            characteristics={DEFINED_TOKEN_FACES_FIELD: front.to_dict()})
        self.main(session, {'C': 1})
        token = session.engine._resolve_object('A', ref)
        self.assertEqual('Incubator Token', token.active_face)
        key = 'activate:' + ref + ':ab1'
        self.assertNotIn(key, [a['id'] for a in self.offers(session)])
        self.deny(session, action_id=key, pay='auto')

    def test_map_rejects_opponent_and_responses_then_explores(self):
        session = self.session(2641105)
        engine = session.engine
        token = self.ordinary(engine, 'Map')
        own = self.add(engine, 'Generic Role Small Creature', ref='own')
        other = self.add(engine, 'Generic Role Small Creature', seat='C', ref='other')
        growth = self.add(engine, 'Generic Bound Growth', zone='hand')
        cast = self.ready(session, growth, {'G': 1, 'C': 1})
        self.checkpoint(session)
        key = 'activate:' + token.ref + ':ab1'
        self.assertIn(key, [a['id'] for a in self.offers(session)])
        self.deny(session, action_id=key, targets=[other.ref], pay='auto')
        self.accept(session, action_id=cast['id'], targets=[own.ref], pay='auto')
        self.assertEqual(1, len(session.state.stack))
        self.assertNotIn(key, [a['id'] for a in self.offers(session)])
        self.deny(session, action_id=key, targets=[own.ref], pay='auto')
        self.resolve(session)
        top = session.state.players['A'].zones['library'][-1]
        self.accept(session, action_id=key, targets=[own.ref], pay='auto')
        self.assertEqual(0, sum(session.state.players['A'].mana_pool.values()))
        self.assertEqual('outside', session.state.cards[token.object_id].zone)
        self.resolve(session)
        self.assertEqual('hand', session.state.cards[top].zone)
        self.replay(session, load=True)

    def stats(self, engine, body):
        return tuple(engine._numeric_stat(body.object_id, k) for k in ('power', 'toughness'))

    def attached(self, session, body, role):
        engine = session.engine
        token, = [c for c in session.state.cards.values() if c.is_token and c.zone == 'battlefield']
        self.assertEqual(body.object_id, token.attached_to)
        self.assertEqual(role, engine.display_name(token.object_id))
        data = engine._copyable_characteristics(token)
        self.assertEqual('Token Enchantment — Aura Role', data['type_line'])
        self.assertFalse(data.get('colors'))
        self.assertEqual(SimpleEnchantSpec('creature'), engine._compiled_enchant_spec(token))
        return token

    def grant(self, session, role, *, counters=0):
        engine = session.engine
        body = self.add(engine, 'Generic Role Small Creature', ref='subject')
        if counters:
            body.counters['+1/+1'] = counters
        name = 'Royal Treatment' if role == 'Royal' else f'Generic {role} Role Spell'
        spell = self.add(engine, name, zone='hand')
        land = self.add(engine, 'Generic Bound Plains', ref='ineligible')
        action = self.ready(session, spell, {'G': 2})
        self.checkpoint(session)
        self.deny(session, action_id=action['id'], targets=[land.ref], pay='auto')
        self.accept(session, action_id=action['id'], targets=[body.ref], pay='auto')
        self.assertIsNone(self.resolve(session))
        token = self.attached(session, body, role)
        self.replay(session)
        return session.state.cards[body.object_id], token

    def test_cursed_changes_base_but_preserves_counter_layer(self):
        session = self.session(2641106)
        engine = session.engine
        courtier = self.add(engine, 'Cursed Courtier', zone='hand')
        action = self.ready(session, courtier, {'W': 1, 'C': 2})
        self.checkpoint(session)
        self.accept(session, action_id=action['id'], pay='auto')
        self.resolve(session)
        token = self.attached(session, courtier, 'Cursed')
        self.assertEqual((1, 1), self.stats(engine, courtier))
        self.replay(session)
        courtier.counters['+1/+1'] = 1
        self.main(session, {})
        self.assertEqual((2, 2), self.stats(engine, courtier))
        engine.move_card(token.object_id, 'exile')
        self.assertEqual((4, 4), self.stats(engine, courtier))

    def test_monster_loses_both_grants_on_departure(self):
        session = self.session(2641107)
        engine = session.engine
        body, token = self.grant(session, 'Monster')
        self.assertEqual((3, 3), self.stats(engine, body))
        self.assertIn('Trample', engine._effective_card_data(body)['keywords'])
        engine.move_card(token.object_id, 'exile')
        self.assertEqual((2, 2), self.stats(engine, body))
        self.assertNotIn('Trample', engine._effective_card_data(body)['keywords'])

    def test_royal_does_not_tax_its_controllers_target(self):
        session = self.session(2641108)
        engine = session.engine
        second = self.add(engine, 'Generic Monster Role Spell', zone='hand')
        body, _ = self.grant(session, 'Royal')
        self.assertEqual((3, 3), self.stats(engine, body))
        self.assertIn('Ward {1}', engine._effective_card_data(body)['keywords'])
        action = next(a for a in self.offers(session) if a.get('card') == second.ref)
        self.accept(session, action_id=action['id'], targets=[body.ref], pay='auto')
        self.assertEqual(1, len(session.state.stack))
        self.assertIsNone(self.resolve(session))
        self.attached(session, body, 'Monster')
        self.replay(session, load=True)

    def test_sorcerer_grant_does_not_scry_when_another_body_attacks(self):
        from test_source_pronoun_results import SourcePronounRuntimeTests

        session = self.session(2641109)
        other = self.add(session.engine, 'Generic Bound Body', ref='attacker')
        body, _ = self.grant(session, 'Sorcerer')
        self.assertEqual((3, 3), self.stats(session.engine, body))
        SourcePronounRuntimeTests.start_source_combat(self, session)
        self.checkpoint(session)
        self.accept(session, action_id='attack', attackers={other.ref: 'D'})
        self.assertFalse(session.state.stack)
        self.replay(session, load=True)

    def test_virtuous_counts_itself_and_only_friendly_enchantments(self):
        session = self.session(2641110)
        engine = session.engine
        own = self.add(engine, 'Generic Bound Counter Doubler', ref='friendly')
        self.add(engine, 'Generic Bound Counter Doubler', seat='B', ref='foreign')
        body, _ = self.grant(session, 'Virtuous')
        self.assertEqual((4, 4), self.stats(engine, body))
        engine.move_card(own.object_id, 'exile')
        self.assertEqual((3, 3), self.stats(engine, body))

    def test_wicked_exile_removes_bonus_without_life_loss(self):
        session = self.session(2641111)
        engine = session.engine
        body, token = self.grant(session, 'Wicked')
        self.assertEqual((3, 3), self.stats(engine, body))
        engine.move_card(token.object_id, 'exile')
        self.main(session, {})
        self.assertEqual((2, 2), self.stats(engine, body))
        self.assertFalse(session.state.stack)
        self.assertEqual([40] * 4, [session.state.players[s].life for s in 'ABCD'])

    def test_young_hero_includes_exactly_three_but_excludes_four(self):
        from test_source_pronoun_results import SourcePronounRuntimeTests

        for counters in (1, 2):
            with self.subTest(toughness=2 + counters):
                session = self.session(2641112 + counters)
                body, _ = self.grant(session, 'Young Hero', counters=counters)
                self.assertEqual((2 + counters,) * 2, self.stats(session.engine, body))
                SourcePronounRuntimeTests.start_source_combat(self, session)
                self.checkpoint(session)
                self.accept(session, action_id='attack', attackers={body.ref: 'C'})
                self.assertEqual(1 if counters == 1 else 0, len(session.state.stack))
                self.resolve(session)
                self.assertEqual(2, session.state.cards[body.object_id].counters['+1/+1'])
                self.replay(session, load=True)

    def test_young_hero_checks_toughness_again_after_response(self):
        from test_source_pronoun_results import SourcePronounRuntimeTests

        session = self.session(2641112)
        engine = session.engine
        growth = self.add(engine, 'Generic Bound Growth', zone='hand')
        body, _ = self.grant(session, 'Young Hero')
        SourcePronounRuntimeTests.start_source_combat(self, session)
        self.checkpoint(session)
        self.accept(session, action_id='attack', attackers={body.ref: 'B'})
        self.assertEqual(1, len(session.state.stack))
        action = next(a for a in self.offers(session) if a.get('card') == growth.ref)
        self.accept(session, action_id=action['id'], targets=[body.ref], pay='auto')
        self.assertEqual(2, len(session.state.stack))
        resumed = self.replay(session, load=True)
        self.resolve(resumed)
        current = resumed.state.cards[body.object_id]
        self.assertEqual((4, 4), self.stats(resumed.engine, current))
        self.assertEqual(0, current.counters.get('+1/+1', 0))
        self.replay(resumed)
