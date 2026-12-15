"""Modal target player and graveyard cards retain their owner relation."""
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

class QuandrixCommandC9Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        witness={**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000929266','name':'C266 Flash Artifact Witness',
            'type_line':'Artifact','mana_cost':'{1}','cmc':1,'oracle_text':'Flash','power':None,'toughness':None,
            'colors':[],'color_identity':[],'keywords':['Flash']}
        extra=folder/'flash-witness.json';extra.write_text(json.dumps({**base,'cards':[witness],'rulings':[]},ensure_ascii=False),encoding='utf8')
        db=folder/'cards.sqlite3';build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/targeted-graveyard-shuffle.json',
            ROOT/'tests/fixtures/edhrec-c9-originals.json',extra],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Modal graveyard',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_c266_pinned_original_and_native_shuffle_mutation(self):
        record=self.db.lookup('Quandrix Command',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.player_graveyard_selected_shuffle.native_player_graveyard_shuffle_text',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_three_card_shuffle_flashback_exiles_the_spell_without_drawing(self):
        game = self.session(929302)
        spell = self.add(game.engine, "Memory's Journey", zone="graveyard")
        target = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard")
        self.prepare(game, mana={"G": 1})
        self.checkpoint(game)
        action = self.action(game, "A", spell)
        option, = action["cost_options"]
        before = len(game.state.players["A"].zones["hand"])
        result = game.act("pilot:A", {"action_id": action["id"], "cost_option": option["id"],
                          "pay": "auto", "targets": {"player": ["B"], "cards": [target.ref]}})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("library", game.state.cards[target.object_id].zone)
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        self.assertEqual(before, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_human_cast_and_source_attack_grant_distinct_flashback_sets(self):
        for index, name in enumerate(("Katilda and Lier", "Backdraft Hellkite")):
            with self.subTest(name=name):
                game = self.session(929303 + index)
                source = self.add(game.engine, name, ref="provider")
                source.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                human = self.add(game.engine, "Soul Warden", zone="hand")
                shock = self.add(game.engine, "Shock", zone="graveyard")
                other = self.add(game.engine, "Unsummon", zone="graveyard")
                foreign = self.add(game.engine, "Shock", zone="graveyard", seat="B", ref="foreign")
                self.add(game.engine, "Mountain")
                self.add(game.engine, "Island")
                self.add(game.engine, "Generic Bound Plains", ref="grant-mana")
                self.prepare(game)
                self.checkpoint(game)
                if index:
                    self.attack(game, [(source, "B")])
                else:
                    self.cast_for(game, "A", human)
                    self.target(game, "A", [shock.ref])
                self.assertIsNone(self.resolve(game))
                self.priority(game, "A")
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                ids = {row["id"] for row in actions}
                self.assertEqual(bool(index), "cast:" + other.ref in ids)
                self.assertNotIn("cast:" + foreign.ref, ids)
                offer = self.action(game, "A", shock)
                granted, = [o["id"] for o in offer["cost_options"] if o["id"].startswith("granted-flashback:")]
                result = game.act("pilot:A", {"action_id": offer["id"], "cost_option": granted,
                                  "pay": "auto", "targets": ["B"]})
                self.assertTrue(result.ok, result.summary)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("exile", game.state.cards[shock.object_id].zone)
                self.assertEqual(38, game.state.players["B"].life)
                self.replay(game)

    def test_bounded_targeted_shuffle_uses_only_the_chosen_players_graveyard(self):
        # CR 115.3, 608.2b and 701.24. The player is a target even with no selected cards.
        for seed, (name, limit, payment) in enumerate((
            ("Krosan Reclamation", 2, {"C": 1, "G": 1}),
            ("Memory's Journey", 3, {"C": 1, "U": 1}),
            ("Dwell on the Past", 4, {"G": 1}),
            ("Stream of Consciousness", 4, {"C": 1, "U": 1}),
        ), 929280):
            for count in (0, limit):
                with self.subTest(name=name, count=count):
                    s = self.session(seed + count)
                    spell = self.add(s.engine, name, zone="hand")
                    own = [self.add(s.engine, "Generic Bound Body", seat="B", zone="graveyard",
                                    ref=f"grave-{i}") for i in range(limit + 1)]
                    foreign = self.add(s.engine, "Generic Bound Body", seat="C", zone="graveyard", ref="other-grave")
                    self.assert_closed(s, spell)
                    self.prepare(s, mana=payment)
                    self.checkpoint(s)
                    command = {"action_id": self.action(s, "A", spell)["id"], "pay": "auto"}
                    actor = "pilot:A"
                    before = authoritative_state_hash(s.state)
                    for invalid in ([foreign.ref], [own[0].ref] * 2, [card.ref for card in own]):
                        result = s.act(actor, {**command, "targets": {"player": ["B"], "cards": invalid}})
                        self.assertFalse(result.ok)
                        self.assertEqual(before, authoritative_state_hash(s.state))
                    selected = [card.ref for card in own[:count]]
                    result = s.act(actor, {**command, "targets": {"player": ["B"], "cards": selected}})
                    self.assertTrue(result.ok, result.summary)
                    s = self.replay(s, load=True)
                    start = s.state.event_sequence
                    self.assertIsNone(self.resolve(s))
                    self.assertTrue(any(e.event_id > start and e.code == "library.shuffle" for e in s.state.events))
                    for i, card in enumerate(own):
                        self.assertEqual("library" if i < count else "graveyard", s.state.cards[card.object_id].zone)
                    self.assertEqual("graveyard", s.state.cards[foreign.object_id].zone)
                    self.replay(s, load=True)

    def test_c266_target_player_shuffles_only_own_cards_and_counters_other_target(self):
        game=self.session(929266);spell=self.add(game.engine,'Quandrix Command',zone='hand');body=self.add(game.engine,'Generic Bound Body')
        owned=self.add(game.engine,'Generic Bound Body',seat='B',zone='graveyard',ref='quandrix-B-grave')
        foreign=self.add(game.engine,'Generic Bound Body',seat='C',zone='graveyard',ref='quandrix-C-grave')
        self.assert_closed(game,spell);self.prepare(game,mana={'C':1,'G':1,'U':1});self.checkpoint(game);self.priority(game,'A')
        action=next(a for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a['id'].startswith('cast:'+spell.ref))
        groups={'mode_3_target_1':[body.ref],'mode_4:player':['B'],'mode_4:cards':[owned.ref]}
        command={'action_id':action['id'],'modes':['mode_3','mode_4'],'targets':groups,'pay':'auto'}
        before=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:C',command).ok)
        self.assertFalse(game.act('pilot:A',{**command,'targets':{**groups,'mode_4:cards':[foreign.ref]}}).ok)
        self.assertEqual(before,authoritative_state_hash(game.state));self.assertTrue(game.act('pilot:A',command).ok)
        game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        self.assertEqual(2,game.state.cards[body.object_id].counters['+1/+1']);self.assertEqual('library',game.state.cards[owned.object_id].zone)
        self.assertEqual('graveyard',game.state.cards[foreign.object_id].zone);self.replay(game,load=True)

    def test_c266_zero_selected_cards_still_shuffles_the_legal_player(self):
        game=self.session(929268);spell=self.add(game.engine,'Quandrix Command',zone='hand');body=self.add(game.engine,'Generic Bound Body')
        self.assert_closed(game,spell);self.prepare(game,mana={'C':1,'G':1,'U':1});self.checkpoint(game);self.priority(game,'A')
        action=next(a for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a['id'].startswith('cast:'+spell.ref))
        groups={'mode_3_target_1':[body.ref],'mode_4:player':['B'],'mode_4:cards':[]}
        self.assertTrue(game.act('pilot:A',{'action_id':action['id'],'modes':['mode_3','mode_4'],'targets':groups,'pay':'auto'}).ok)
        before=game.state.event_sequence;game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        self.assertTrue(any(e.code=='library.shuffle' and e.event_id>before for e in game.state.events));self.replay(game,load=True)
    def test_c266_return_and_counter_placement_modes_resolve_in_order(self):
        game=self.session(929269);spell=self.add(game.engine,'Quandrix Command',zone='hand')
        returned=self.add(game.engine,'Generic Bound Body',seat='B',ref='quandrix-return')
        pumped=self.add(game.engine,'Generic Bound Body',ref='quandrix-counters')
        self.assert_closed(game,spell);self.prepare(game,mana={'C':1,'G':1,'U':1});self.checkpoint(game);self.priority(game,'A')
        action=next(a for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a['id'].startswith('cast:'+spell.ref))
        command={'action_id':action['id'],'modes':['mode_1','mode_3'],'targets':[returned.ref,pumped.ref],'pay':'auto'}
        self.assertTrue(game.act('pilot:A',command).ok);game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        self.assertEqual('hand',game.state.cards[returned.object_id].zone);self.assertEqual(2,game.state.cards[pumped.object_id].counters['+1/+1'])
        self.replay(game,load=True)

    def test_c266_counter_artifact_mode_preserves_other_mode(self):
        game=self.session(929270);spell=self.add(game.engine,'Quandrix Command',zone='hand')
        artifact=self.add(game.engine,'C266 Flash Artifact Witness',seat='B',zone='hand');body=self.add(game.engine,'Generic Bound Body')
        self.assert_closed(game,spell);self.assert_closed(game,artifact);self.prepare(game,mana={'C':1,'G':1,'U':1})
        game.state.players['B'].mana_pool['C']=1;self.checkpoint(game);self.cast(game,'B',artifact)
        target=next(item.ref for item in game.state.stack if item.card_object_id==artifact.object_id)
        self.priority(game,'A');action=next(a for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a['id'].startswith('cast:'+spell.ref))
        self.assertTrue(game.act('pilot:A',{'action_id':action['id'],'modes':['mode_2','mode_3'],'targets':[target,body.ref],'pay':'auto'}).ok)
        game=self.replay(game,load=True);self.assertIsNone(self.resolve(game));self.assertEqual('graveyard',game.state.cards[artifact.object_id].zone)
        self.assertEqual(2,game.state.cards[body.object_id].counters['+1/+1']);self.replay(game,load=True)
