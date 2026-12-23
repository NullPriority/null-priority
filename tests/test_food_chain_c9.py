"""Selected creature exile uses the moved object's value and creature-only mana."""
import scenario_protocol_fixture as scenario
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

class FoodChainC9Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        db=folder/'cards.sqlite3';build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/edhrec-c9-originals.json'],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Creature exile mana',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_c267_exact_source_and_native_grammar_mutation(self):
        record=self.db.lookup('Food Chain',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.exile_creature_value_mana.native_exile_creature_mana_line',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_c267_creature_exile_quote_is_paid_before_restricted_mana_and_replayed(self):
        from quorune.mana_restrictions import mana_restriction_allows,spell_mana_spend_context
        game=self.session(929267);source=self.add(game.engine,'Food Chain')
        creature=self.add(game.engine,'Generic Bound Body',ref='food-chain-creature')
        invalid=self.add(game.engine,'Generic Bound Plains',ref='food-chain-land')
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='food-chain-private')
        self.assert_closed(game,source);self.prepare(game);self.checkpoint(game);self.priority(game,'A')
        action=next(a for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a['id'].startswith('activate:'+source.ref+':'))
        command={'action_id':action['id'],'cost_cards':[creature.ref],'mana_color':'G'}
        before=authoritative_state_hash(game.state);self.assertFalse(game.act('pilot:B',command).ok)
        self.assertFalse(game.act('pilot:A',{**command,'cost_cards':[invalid.ref]}).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        game=self.replay(game,load=True);result=game.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.assertEqual('exile',game.state.cards[creature.object_id].zone);self.assertEqual(2,game.state.players['A'].mana_pool['G'])
        self.assertTrue(mana_restriction_allows('creature_spell_only',spell_mana_spend_context('Creature — Human')))
        self.assertFalse(mana_restriction_allows('creature_spell_only',spell_mana_spend_context('Instant')))
        self.assertFalse(mana_restriction_allows('creature_spell_only','ability'))
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)

    def test_c267_mana_reads_the_new_public_object_when_a_physical_copy_is_exiled(self):
        game = self.session(929269)
        source = self.add(game.engine, 'Food Chain')
        creature = self.add(game.engine, 'Generic Bound Body', ref='food-chain-former-copy')
        original = self.add(game.engine, 'Frost Lynx', seat='B')
        creature.annotations['copy_overrides'] = game.engine._copyable_characteristics(original)
        self.assertEqual(3, game.engine._effective_card_data(creature)['mana_value'])
        scenario.prepare_checkpoint(self, game, source)
        self.priority(game, 'A')
        ability, = game.engine._activated_abilities(source)
        result = game.act('pilot:A', {'action_id': f'activate:{source.ref}:{ability.ability_id}',
                                      'cost_cards': [creature.ref], 'mana_color': 'U'})
        self.assertTrue(result.ok, result.summary)
        exiled = game.state.cards[creature.object_id]
        self.assertEqual('exile', exiled.zone)
        self.assertEqual(1, game.engine._effective_card_data(exiled)['mana_value'])
        self.assertEqual(2, game.state.players['A'].mana_pool['U'])
        self.replay(game, load=True)

    def test_c267_native_quote_rejects_duplicates_color_and_noncreature(self):
        from _quorune_rules_native import native_exile_creature_mana_plan
        rows=[('c','c@0',True,True,3)]
        self.assertEqual(('c','c@0','R',4),native_exile_creature_mana_plan('c','R',rows))
        self.assertIsNone(native_exile_creature_mana_plan('c','C',rows))
        self.assertIsNone(native_exile_creature_mana_plan('c','R',rows+rows))
        self.assertIsNone(native_exile_creature_mana_plan('c','R',[('c','c@0',True,False,3)]))
