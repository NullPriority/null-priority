"""Loot follows an actual discarded spell; paid graveyard casting keeps its rider."""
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

class VoharC9Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        db=folder/'cards.sqlite3';build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/edhrec-c9-originals.json'],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Loot and cast',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_c280_original_and_both_native_mutations(self):
        record=self.db.lookup('Vohar, Vodalian Desecrator',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        for owner in ('quorune.rules.loot_spell_discard_life.native_loot_discard_spell_life_text',
                      'quorune.rules.source_sac_graveyard_cast.native_source_sac_graveyard_cast_text'):
            with patch(owner,return_value=False):self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_c280_loot_drains_only_actual_spell_discard_with_replay(self):
        for spell in (False,True):
            with self.subTest(spell=spell):
                game=self.session(929280+spell);source=self.add(game.engine,'Vohar, Vodalian Desecrator');source.acquired_control_turn_count=-1
                card=self.add(game.engine,'Generic Bound Growth' if spell else 'Generic Bound Body',zone='hand',ref='vohar-discard')
                hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='vohar-private')
                self.assert_closed(game,source);self.prepare(game);self.checkpoint(game);self.priority(game,'A')
                ability,=[a for a in game.engine._activated_abilities(source) if a.tap_source and not a.sacrifice_source]
                before={p:game.state.players[p].life for p in 'ABCD'};command={'action_id':f'activate:{source.ref}:{ability.ability_id}'}
                old=authoritative_state_hash(game.state);self.assertFalse(game.act('pilot:B',command).ok);self.assertEqual(old,authoritative_state_hash(game.state))
                self.assertTrue(game.act('pilot:A',command).ok)
                self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.choice')
                game=self.replay(game,load=True);self.assertTrue(game.act('pilot:A',{'action_id':'choose','cards':[card.ref]}).ok)
                self.assertIsNone(self.resolve(game));self.assertEqual('graveyard',game.state.cards[card.object_id].zone)
                self.assertEqual(before['A']+int(spell),game.state.players['A'].life)
                for p in 'BCD':self.assertEqual(before[p]-int(spell),game.state.players[p].life)
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
                self.replay(game,load=True)

    def test_c280_sacrifice_grants_paid_cast_and_exiles_spell_on_resolution(self):
        game=self.session(929282);source=self.add(game.engine,'Vohar, Vodalian Desecrator')
        spell=self.add(game.engine,'Generic Bound Growth',zone='graveyard',ref='vohar-graveyard-spell')
        target=self.add(game.engine,'Generic Bound Body');self.assert_closed(game,source);self.assert_closed(game,spell)
        self.add(game.engine, 'Forest')
        self.prepare(game,mana={'C':2});self.checkpoint(game);self.priority(game,'A')
        ability,=[a for a in game.engine._activated_abilities(source) if a.sacrifice_source]
        self.assertTrue(game.act('pilot:A',{'action_id':f'activate:{source.ref}:{ability.ability_id}','targets':[spell.ref],'pay':'auto'}).ok)
        self.assertIsNone(self.resolve(game));self.assertEqual('graveyard',game.state.cards[source.object_id].zone)
        game=self.replay(game,load=True);self.priority(game,'A')
        action=next(a for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a['id'].startswith('cast:'+spell.ref))
        self.assertTrue(game.act('pilot:A',{'action_id':action['id'],'from':'graveyard','targets':[target.ref],'pay':'auto'}).ok)
        self.assertIsNone(self.resolve(game));self.assertEqual('exile',game.state.cards[spell.object_id].zone);self.replay(game,load=True)
    def test_c280_native_qualifier_requires_committed_instant_or_sorcery(self):
        from _quorune_rules_native import native_discarded_spell_qualifies
        self.assertTrue(native_discarded_spell_qualifies(True,['instant']))
        self.assertTrue(native_discarded_spell_qualifies(True,['sorcery']))
        self.assertFalse(native_discarded_spell_qualifies(False,['instant']))
        self.assertFalse(native_discarded_spell_qualifies(True,['creature']))
