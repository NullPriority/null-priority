"""First-spell public reveal, strict mana comparison and hand fallback."""
import json
import tempfile
import unittest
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

TEXT=("Whenever you cast your first spell each turn, reveal the top card of your library. You may cast it without "
      "paying its mana cost if it's a spell with lesser mana value. If you don't cast it, put it into your hand.")

class FirstCastRevealTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,cost,cmc,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{921700+i:012d}',
                'name':name,'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,'power':power,
                'toughness':toughness,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Rashmi, Eternities Crafter','Legendary Creature — Elf Druid','{2}{G}{U}',4,TEXT,'2','3')
        source.update(oracle_id='01a79429-7d57-4a51-9815-a20905ed4707',colors=['G','U'],color_identity=['G','U'])
        cards.extend((source,row(1,'First Spell Trigger','Instant','{3}',3,'You gain 1 life.'),
            row(2,'Cheap Revealed Spell','Instant','{1}',1,'You gain 1 life.'),
            row(3,'Equal Revealed Spell','Instant','{3}',3,'You gain 1 life.')))
        from scripts.compact_ci_dependencies import read_card_fixture

        other = read_card_fixture(ROOT / "tests/fixtures/darkness-crystal-linked-cards.json")
        copier, = (card for card in other["cards"] if card["name"] == "Return the Favor")
        cards.append(copier)
        fixture=folder/'first-cast-reveal.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'first-cast-reveal.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('First spell reveal',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_source_and_native_complete_clause(self):
        record=self.db.lookup('Rashmi, Eternities Crafter',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.first_cast_reveal.native_first_cast_reveal',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_first_spell_reveal_free_cast_decline_equal_and_land_fallback(self):
        scenarios=(('Cheap Revealed Spell','cast'),('Cheap Revealed Spell','decline'),
                   ('Equal Revealed Spell','fallback'),('Generic Bound Plains','fallback'))
        for index,(name,mode) in enumerate(scenarios):
            with self.subTest(name=name,mode=mode):
                game=self.session(921701+index);source=self.add(game.engine,'Rashmi, Eternities Crafter')
                spell=self.add(game.engine,'First Spell Trigger',zone='hand')
                second=self.add(game.engine,'Cheap Revealed Spell',zone='hand',ref='second-cast')
                card=self.add(game.engine,name,zone='library',ref='revealed-top')
                hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='rashmi-private')
                self.assert_closed(game,source);self.assert_closed(game,spell)
                self.prepare(game,mana={'C':4});self.checkpoint(game);self.cast(game,'A',spell)
                self.assertEqual(1,self.trigger_count(game,source));decision=self.resolve(game)
                if mode in ('cast','decline'):
                    self.assertEqual('semantic.choice',decision.kind);packet=game.packet('pilot:A',full=True)['decision']['ctx']
                    options=packet['cast_options'];self.assertTrue(options)
                    before=authoritative_state_hash(game.state)
                    denied=game.act('pilot:B',{'action_id':'choose','choice':'decline'});self.assertFalse(denied.ok)
                    self.assertEqual(before,authoritative_state_hash(game.state));game=self.replay(game,load=True)
                    command={'action_id':'choose','choice':'cast','cast':{'cost_option':options[0]['id']}} if mode=='cast' else {'action_id':'choose','choice':'decline'}
                    accepted=game.act('pilot:A',command);self.assertTrue(accepted.ok,accepted.summary)
                self.assertEqual('stack' if mode=='cast' else 'hand',game.state.cards[card.object_id].zone)
                self.assertIsNone(self.resolve(game));self.cast(game,'A',game.state.cards[second.object_id])
                self.assertEqual(0,self.trigger_count(game,source));self.assertIsNone(self.resolve(game))
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
                    self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
                self.replay(game,load=True)

    def test_opponent_copy_reveals_its_own_library_using_the_original_spell_value(self):
        game = self.session(921709)
        rashmi = self.add(game.engine, "Rashmi, Eternities Crafter")
        original = self.add(game.engine, "First Spell Trigger", zone="hand")
        a_top = self.add(game.engine, "Equal Revealed Spell", zone="library", ref="rashmi-original-library")
        b_top = self.add(game.engine, "Cheap Revealed Spell", seat="B", zone="library", ref="rashmi-copy-library")
        copier = self.add(game.engine, "Return the Favor", seat="B", zone="hand")
        for card in (rashmi, original, copier):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3})
        game.state.players["B"].mana_pool["R"] = 3
        self.checkpoint(game)
        self.cast(game, "A", original)

        trigger, = (item for item in game.state.stack if item.source_object_id == rashmi.object_id)
        self.priority(game, "B")
        cast = game.act("pilot:B", {"action_id": "cast:" + copier.ref, "modes": ["mode_1"],
                                    "targets": [trigger.ref], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        choice = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (choice.kind, choice.actors))
        self.assertEqual("library", game.state.cards[a_top.object_id].zone)

        game = self.replay(game, load=True)
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["cast_options"]
        self.assertTrue(options)
        self.assertEqual({b_top.ref}, {option["card"] for option in options})
        response = {"action_id": "choose", "choice": "cast", "cast": {"cost_option": options[0]["id"]}}
        played = game.act("pilot:B", response)
        self.assertTrue(played.ok, played.summary)
        self.assertEqual("stack", game.state.cards[b_top.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[b_top.object_id].zone)
        self.assertEqual("hand", game.state.cards[a_top.object_id].zone)
        self.replay(game, load=True)


class FirstCastRevealScopeTests(unittest.TestCase):
    def test_native_strict_comparison_and_exact_source(self):
        from _quorune_rules_native import native_first_cast_reveal as parse,native_revealed_card_is_less as less
        self.assertTrue(parse(TEXT));self.assertFalse(parse(TEXT.replace('lesser mana value','equal mana value')))
        self.assertTrue(less(2,3,True));self.assertFalse(less(3,3,True));self.assertFalse(less(1,3,False))
