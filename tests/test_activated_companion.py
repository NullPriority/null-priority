"""Companion setup, deck facts, once-only action, timing, and replay."""
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.model import GameConfig
from quorune.oracle_ir import compile_oracle_card
from quorune.profiles import deck_list_fingerprint
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database

TEXT=("Companion — Each permanent card in your starting deck has an activated ability. "
      "(If this card is your chosen companion, you may put it into your hand from outside the game for {3} as a sorcery.)\n"
      "Abilities you activate that aren't mana abilities cost {2} less to activate. "
      "This effect can't reduce the mana in that cost to less than one mana.\n"
      "{1}, {T}: Target creature can't block this turn.")

class ActivatedCompanionTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[row for row in base['cards'] if row['name'] in {'Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,cost,cmc,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{920200+i:012d}','name':name,
                'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,'power':power,'toughness':toughness,
                'colors':['R','W'],'color_identity':['R','W'],'keywords':[]}
        source=row(0,'Zirda, the Dawnwaker','Legendary Creature — Elemental Fox','{1}{R/W}{R/W}',3,TEXT,'3','3')
        source.update(oracle_id='7b515c56-7b1e-42a8-82b0-1b30201fb162',keywords=['Companion'])
        commander=row(1,'Activated Role Commander','Legendary Creature — Human','{R}{W}',2,'{T}: Add {C}.','2','2')
        cards.extend((source,commander,row(2,'Companion Timing Probe','Instant','{W}',1,'You gain 1 life.')))
        fixture=folder/'activated-companion.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'activated-companion.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()

    @staticmethod
    def deck(*,role=None,invalid=False):
        rows=[DeckEntry('Activated Role Commander',1,'commander'),DeckEntry('Generic Bound Plains',98 if invalid else 99)]
        if invalid:rows.append(DeckEntry('Generic Bound Body',1))
        if role:rows.append(DeckEntry('Zirda, the Dawnwaker',1,role))
        return DeckDefinition('Activated companion',rows,['Activated Role Commander'])

    def game(self,seed,*,role='companion',invalid=False):
        decks={seat:self.deck(role=role if seat=='A' else None,invalid=invalid if seat=='A' else False) for seat in 'ABCD'}
        return CommanderSession.create(self.db,decks,first_player='A',seed=seed,
            config=GameConfig(seed=seed,semantic_policy='trusted_only',auto_pass_empty_priority=False))

    def import_card(self, seed):
        from quorune.rules.activated_companion import ROLE_FIELD

        game = self.game(seed)
        oid = game.state.players["A"].stats[ROLE_FIELD]["object_id"]
        card = game.state.cards[oid]
        self.assertEqual("outside", card.zone)
        self.prepare(game, mana={"C": 3})
        self.checkpoint(game)
        self.priority(game, "A")
        result = game.act("pilot:A", {"action_id": "companion_to_hand:" + card.ref, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIn(oid, game.state.players["A"].zones["hand"])
        return game, oid

    def concede(self, game, seat):
        self.priority(game, seat)
        result = game.act("pilot:" + seat, {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertTrue(result.ok, result.summary)

    def test_owner_departure_ends_import_after_unrelated_departure(self):
        game, oid = self.import_card(400111)
        identity = game.state.cards[oid].logical_object_id
        self.concede(game, "D")
        self.assertEqual("hand", game.state.cards[oid].zone)
        self.assertEqual(identity, game.state.cards[oid].logical_object_id)
        self.concede(game, "A")
        self.assertFalse(game.state.game_over)
        self.assertEqual("outside", game.state.cards[oid].zone)
        self.assertFalse(any(oid in ids for p in game.state.players.values() for ids in p.zones.values()))
        self.replay(game, load=True)

    def test_import_survives_until_terminal_result(self):
        game, oid = self.import_card(400112)
        for seat in "DCB":
            self.assertFalse(game.state.game_over)
            self.assertIn(oid, game.state.players["A"].zones["hand"])
            self.concede(game, seat)
        self.assertTrue(game.state.game_over)
        self.replay(game, load=True)

    def test_explicit_removal_ends_import_and_spent_role_cannot_reimport(self):
        game, oid = self.import_card(400113)
        from quorune.errors import GameRuleError

        engine = game.engine
        for destination in ("graveyard", "exile", "hand"):
            engine.move_card(oid, destination, log=False)
            self.assertIn(oid, game.state.players["A"].zones[destination])
        engine.move_card(oid, "outside", log=False)
        self.assertEqual("outside", game.state.cards[oid].zone)
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(GameRuleError, "outside"):
            engine.move_card(oid, "hand")
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_exact_companion_source_and_native_requirement(self):
        from _quorune_rules_native import native_activated_companion_deck_valid
        source=self.db.lookup('Zirda, the Dawnwaker',fuzzy=False)
        options={'capability_registry':self.registry,'capability_profile':'commander_review'}
        result=compile_oracle_card(source,**options);self.assertEqual('exact',result.status,result.material_residuals)
        with patch('quorune.rules.activated_companion.native_activated_companion_body',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(source,**options).status)
        self.assertTrue(native_activated_companion_deck_valid([(True,True),(False,False)]))
        self.assertFalse(native_activated_companion_deck_valid([(True,True),(True,False)]))
        self.assertEqual(100,self.deck(role='companion').total_cards())
        self.assertNotEqual(deck_list_fingerprint(self.deck()),deck_list_fingerprint(self.deck(role='companion')))
        with self.assertRaisesRegex(ValueError,'activated ability'):self.game(920200,invalid=True)

    def test_external_name_conflict_across_review_and_setup(self):
        from dataclasses import replace
        from quorune.deck import DeckLoader
        from server.room_deck_routes import _validate_upload, StoreConflict

        loader = DeckLoader(self.db)
        companion = "Zirda, the Dawnwaker"
        deck = self.deck(role="companion")
        self.assertEqual([], loader.validate_commander_deck(deck))
        self.assertEqual([], _validate_upload(loader, deck))
        repeated = self.deck(role="companion")
        repeated.entries[0] = DeckEntry(companion, board="commander")
        repeated.commanders = [companion]
        self.assertEqual([f"Companion {companion} shares a name with a starting deck card"],
                         loader.validate_commander_deck(repeated))
        lookup = self.db.lookup
        leader = lookup(deck.commanders[0])
        def white_only(name, **kwargs):
            return replace(leader, color_identity=("W",), mana_cost="{W}") if name == leader.name else lookup(name, **kwargs)

        with patch.object(self.db, "lookup", side_effect=white_only):
            issues = loader.validate_commander_deck(deck)
            self.assertTrue(any("companion " + companion in issue for issue in issues), issues)
            with self.assertRaisesRegex(StoreConflict, "Color identity"):
                _validate_upload(loader, deck)
        deck.entries[1] = DeckEntry("Generic Bound Plains", 98)
        deck.entries.append(DeckEntry(companion.lower()))
        self.assertEqual(100, deck.total_cards())
        expected = f"Companion {companion} shares a name with a starting deck card"
        before = deepcopy(deck.to_dict())
        for check in (True, False):
            self.assertEqual([expected], loader.validate_commander_deck(deck, check_legality=check))
        with self.assertRaisesRegex(StoreConflict, "shares a name"):
            _validate_upload(loader, deck)
        decks = {"A": deck, "B": self.deck()}
        with self.assertRaisesRegex(ValueError, "shares a name"):
            CommanderSession.create(self.db, decks, first_player="A", seed=920204,
                                    config=GameConfig(seed=920204, semantic_policy="trusted_only"))
        self.assertEqual(before, deck.to_dict())

    def test_external_name_rechecked_before_payment_for_current_owner(self):
        from quorune.rules.activated_companion_action import companion_action_offer

        game = self.game(920205)
        self.prepare(game, mana={"C": 3})
        self.priority(game, "A")
        advertised = companion_action_offer(game.engine, "A")
        self.assertIsNotNone(advertised)
        peer = self.add(game.engine, "Zirda, the Dawnwaker", seat="B", zone="battlefield", ref="PEER_NAME")
        peer.controller = "A"
        self.assertIsNotNone(companion_action_offer(game.engine, "A"))
        owned = self.add(game.engine, "Zirda, the Dawnwaker", seat="A", zone="battlefield", ref="OWN_NAME")
        owned.controller = "B"
        self.assertIsNone(companion_action_offer(game.engine, "A"))
        # A previously revealed card can remain known. Exercise a fresh,
        # private hand without giving the other seats any prior knowledge.
        game = self.game(920206)
        self.prepare(game, mana={"C": 3})
        self.priority(game, "A")
        advertised = companion_action_offer(game.engine, "A")
        self.assertIsNotNone(advertised)
        owned = self.add(game.engine, "Zirda, the Dawnwaker", seat="A", zone="hand", ref="PRIVATE_MATCH")
        for principal in ("pilot:B", "spectator"):
            self.assertNotIn(owned.ref, json.dumps(game.packet(principal, full=True)))
        before = authoritative_state_hash(game.state)
        self.assertIsNone(companion_action_offer(game.engine, "A"))
        rejected = game.act("pilot:A", {"action_id": advertised.action_id, "pay": "auto"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(3, game.state.players["A"].mana_pool["C"])
        for principal in ("pilot:B", "spectator"):
            self.assertNotIn(owned.ref, json.dumps(game.packet(principal, full=True)))

    def test_unpaid_outside_entry_rejected_before_single_or_batch_movement(self):
        from quorune.errors import GameRuleError
        from quorune.rules.activated_companion import ROLE_FIELD

        game = self.game(920207)
        player = game.state.players["A"]
        companion = player.stats[ROLE_FIELD]["object_id"]
        other = player.zones["library"][-1]
        before = authoritative_state_hash(game.state)
        for destination in ("hand", "battlefield", "exile"):
            for batch in (False, True):
                with self.subTest(batch=batch, destination=destination):
                    with self.assertRaisesRegex(GameRuleError, "outside"):
                        if batch:
                            game.engine._move_cards_simultaneously(
                                [(other, "graveyard"), (companion, destination)], reason="Companion special action")
                        else:
                            game.engine.move_card(companion, destination, reason="Companion special action")
                    self.assertEqual(before, authoritative_state_hash(game.state))

    def test_external_name_tracks_copied_card_until_expiry(self):
        from quorune.entry_results import expire_copy_scope, record_temporary_copy
        from quorune.record import authoritative_state_hash
        from quorune.replacement.face_status_copy import CopyExpiry
        from quorune.rules.activated_companion_action import companion_action_offer

        game = self.game(920208)
        engine = game.engine
        name = "Zirda, the Dawnwaker"
        model = self.add(engine, name, seat="B", zone="battlefield", ref="MODEL")
        body = "Generic Bound Body"
        peer = self.add(engine, body, seat="C", zone="battlefield", ref="PEER_COPY")
        owned = self.add(engine, body, seat="A", zone="battlefield", ref="OWN_COPY")
        self.prepare(game, mana={"C": 3})
        self.priority(game, "A")
        peer.controller = "A"
        owned.controller = "D"
        record_temporary_copy(peer, engine._copyable_characteristics(model))
        self.assertEqual(name, engine._effective_card_data(peer)["name"])
        self.assertEqual(body, engine._effective_card_data(owned)["name"])
        offer = companion_action_offer(engine, "A")
        self.assertIsNotNone(offer)
        record_temporary_copy(owned, engine._copyable_characteristics(model))
        self.assertEqual(body, engine.card_record(owned).name)
        self.assertEqual(name, engine._effective_card_data(owned)["name"])
        before = authoritative_state_hash(game.state)
        self.assertIsNone(companion_action_offer(engine, "A"))
        self.assertFalse(game.act("pilot:A", {"action_id": offer.action_id, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(3, game.state.players["A"].mana_pool["C"])
        current = game.state.cards[owned.object_id]
        expire_copy_scope(current, CopyExpiry.END_OF_TURN)
        self.assertEqual(body, game.engine._effective_card_data(current)["name"])
        self.assertIsNotNone(companion_action_offer(game.engine, "A"))

    def test_public_outside_identity_sorcery_payment_once_and_replay(self):
        from quorune.rules.activated_companion import ROLE_FIELD
        game=self.game(920201)
        role=game.state.players['A'].stats[ROLE_FIELD]
        companion=game.state.cards[role['object_id']]
        self.assertEqual(('outside','A',False),(companion.zone,companion.owner,role['used']))
        for principal in ('pilot:A','pilot:B','spectator'):
            self.assertIn('Zirda, the Dawnwaker',json.dumps(game.packet(principal,full=True)))
        self.prepare(game,mana={'C':3});self.checkpoint(game)
        self.priority(game,'A')
        offers=game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        offer,=[row for row in offers if row['id']=='companion_to_hand:'+companion.ref]
        command={'action_id':offer['id'],'pay':'auto'}
        before=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:B',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        accepted=game.act('pilot:A',command);self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual('hand',game.state.cards[companion.object_id].zone)
        self.assertTrue(game.state.players['A'].stats[ROLE_FIELD]['used'])
        self.assertEqual([],game.state.stack);self.assertEqual(0,game.state.players['A'].mana_pool.get('C',0))
        self.priority(game,'A');offers=game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(row['id'].startswith('companion_to_hand:') for row in offers))
        self.replay(game,load=True)

    def test_no_off_turn_or_nonempty_stack_offer(self):
        game=self.game(920202);probe=self.add(game.engine,'Companion Timing Probe',zone='hand')
        self.assert_closed(game,probe)
        self.prepare(game,active='B',mana={'C':3,'W':1});self.checkpoint(game)
        self.priority(game,'A');rows=game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(row['id'].startswith('companion_to_hand:') for row in rows))
        self.replay(game,load=True)
        own=self.game(920203);spell=self.add(own.engine,'Companion Timing Probe',zone='hand')
        self.assert_closed(own,spell)
        self.prepare(own,mana={'C':3,'W':1});self.checkpoint(own)
        self.cast(own,'A',spell)
        self.priority(own,'A');rows=own.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        self.assertTrue(own.state.stack)
        self.assertFalse(any(row['id'].startswith('companion_to_hand:') for row in rows))
        self.replay(own,load=True)
