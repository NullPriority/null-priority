"""Linked Borg assimilation keeps original exile and entry identities."""
import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from fixture_db_support import attach_fixture_db_deck
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.rules.borg_assimilation import AssimilationLink, AssimilationSubject, OPERATION, pair
from quorune.rules import borg_assimilation as borg, linked_death_upkeep as linked
from quorune.linked_ability_exile_state import current_linked_ability_exile
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database, read_card_fixture

TEXT=("Affinity for artifact creatures\nWhenever this Spacecraft enters or attacks, assimilate a creature card exiled with it. If you can't, exile up to one target creature. "
      "(To assimilate a card, put it onto the battlefield under your control with a +1/+1 counter. It's a Borg artifact creature and loses all other creature types.)\n"
      "Station\n12+ | Artifact creatures you control have flying.")

class BorgCubeTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=read_card_fixture(ROOT/'tests/fixtures/bound-effect-program-cards.json')
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        cards.append({**base['cards'][0],'oracle_id':'a59b854c-0e04-4581-b9d3-1516263d7ace','name':'Borg Cube',
            'type_line':'Artifact — Spacecraft','mana_cost':'{5}{W}{B}','cmc':7,'oracle_text':TEXT,
            'power':'6','toughness':'6','colors':['B','W'],'color_identity':['B','W'],'keywords':['Assimilate','Affinity','Station']})
        cards.append({**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000925239','name':'Model Myr',
            'type_line':'Artifact Creature — Myr','mana_cost':'{1}','cmc':1,'oracle_text':'','power':'2','toughness':'2',
            'colors':[],'color_identity':[],'keywords':[]})
        for index, (name, kind) in enumerate((('Model Relic', 'Artifact'), ('Model Flash', 'Instant'))):
            cards.append({**cards[-1], 'name': name, 'type_line': kind, 'power': None, 'toughness': None,
                          'oracle_id': f'00000000-0000-4000-8000-00000092524{index}'})
        fixture=folder/'borg.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        db=folder/'borg.sqlite3';build_fixture_database([fixture],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Borg Cube',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_ability_and_source_scoped_borg_entry_grammar(self):
        record=self.db.lookup('Borg Cube',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.borg_assimilation.native_borg_assimilation_line',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)
        from quorune.creature_subtypes import canonical_creature_subtype
        self.assertEqual('borg', canonical_creature_subtype('Borg'))
        self.assertIsNone(canonical_creature_subtype('Borg Cube'))

    def test_exile_then_assimilate_original_card_with_live_entry_type_and_replay(self):
        game=self.session(925239);source=self.add(game.engine,'Borg Cube',zone='hand')
        victim=self.add(game.engine,'Model Myr',seat='B');other=self.add(game.engine,'Generic Bound Body',seat='C')
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='borg-private')
        self.assert_closed(game,source);self.prepare(game,mana={'C':5,'W':1,'B':1});self.checkpoint(game)
        self.cast(game,'A',source);self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        before=authoritative_state_hash(game.state);self.assertFalse(game.act('pilot:D',{'action_id':'choose','targets':[victim.ref]}).ok)
        self.assertEqual(before,authoritative_state_hash(game.state));self.target(game,'A',[victim.ref]);self.assertIsNone(self.resolve(game))
        self.assertEqual('exile',game.state.cards[victim.object_id].zone);game=self.replay(game,load=True)
        source=game.state.cards[source.object_id];source.counters['charge']=12;source.acquired_control_turn_count=-1
        self.checkpoint(game);self.attack(game,[(source,'B')]);self.target(game,'A',[])
        self.assertIsNone(self.resolve(game));result=game.state.cards[victim.object_id]
        self.assertEqual(('battlefield','A',1),(result.zone,result.controller,result.counters.get('+1/+1')))
        types,subtypes,_=game.engine._type_parts(game.engine._effective_card_data(result)['type_line'])
        self.assertTrue({'artifact','creature'}<=types);self.assertIn('borg',subtypes);self.assertNotIn('myr',subtypes)
        self.assertIn('flying',game.engine._combat_keywords(result));self.assertEqual('battlefield',game.state.cards[other.object_id].zone)
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        link = self._cube_link(game.engine, source)
        self.assertEqual((result,), link.current(game.state))
        game = self.replay(game, load=True)
        source = game.state.cards[source.object_id]
        result = game.state.cards[victim.object_id]
        self.assertEqual((result,), link.current(game.state))
        other_cube = self.add(game.engine, 'Borg Cube', ref='second-cube')
        self.assertEqual((), self._cube_link(game.engine, other_cube).current(game.state))
        wrong = AssimilationLink(link.source, pair(source.oracle_id, 'other', 999))
        self.assertEqual((), wrong.current(game.state))
        moves = ZoneTransitionOwner(game.engine)
        moves.move_card(source.object_id, 'exile')
        returned = moves.move_card(source.object_id, 'battlefield', controller='A')
        self.assertNotEqual(link.source.logical_object_id, returned.logical_object_id)
        self.assertEqual((), self._cube_link(game.engine, returned).current(game.state))
        self.assertEqual((result,), link.current(game.state))
        moves.move_card(result.object_id, 'exile')
        moves.move_card(result.object_id, 'battlefield', controller='B')
        self.assertEqual((), link.current(game.state))

    def test_linked_permanent_entry_rejects_instant_and_respects_cube_restriction(self):
        from dataclasses import replace
        from quorune.linked_ability_exile_state import record_linked_ability_exile
        from quorune.linked_exile_return_model import ExiledObjectIdentity
        from quorune.semantic_choices.borg_assimilation import assimilation_return
        from quorune.semantic_choices.model import SemanticChoiceError

        game = self.session(925240)
        engine = game.engine
        source = self.add(engine, 'Borg Cube')
        artifact = self.add(engine, 'Model Relic', seat='B', zone='exile')
        second = self.add(engine, 'Model Relic', ref='another-relic', seat='D', zone='exile')
        instant = self.add(engine, 'Model Flash', seat='C', zone='exile')
        link = self._cube_link(engine, source)
        record_linked_ability_exile(
            engine, source=link.source, ability_pair=link.ability_pair,
            objects=tuple(ExiledObjectIdentity(c.object_id, c.ref, c.logical_object_id)
                          for c in (artifact, instant, second)),
        )
        rows = {r.ref: r for r in engine._semantic_choice_object_rows('A')}
        relic = rows[artifact.ref]
        before = authoritative_state_hash(game.state)
        self.assertEqual((), tuple(link.eligible_exile(engine, AssimilationSubject.CUBE_CREATURE)))
        eligible = tuple(link.eligible_exile(engine, AssimilationSubject.PERMANENT_CARD))
        self.assertEqual((second.ref, artifact.ref), tuple(i.ref for i in eligible))
        with self.assertRaises(SemanticChoiceError):
            assimilation_return('A', relic, link, 'stack:strict', subject=AssimilationSubject.CUBE_CREATURE)
        for label, invalid in (
            ('instant', rows[instant.ref]), ('token', replace(relic, token=True)),
            ('face_down', replace(relic, face_down=True)), ('battlefield', replace(relic, zone='battlefield')),
            ('nonphysical', replace(relic, physical_card=False)),
        ):
            with self.subTest(invalid=label), self.assertRaises(SemanticChoiceError):
                assimilation_return('A', invalid, link, 'stack:generic', subject=AssimilationSubject.PERMANENT_CARD)
        intent = assimilation_return('A', relic, link, 'stack:generic', subject=AssimilationSubject.PERMANENT_CARD)
        from quorune.semantic_choices.intent_replacement import semantic_intent_identity, validate_semantic_intent_identity
        kind, identity = semantic_intent_identity(intent)
        self.assertEqual([], identity['required_types'])
        self.assertEqual(identity, validate_semantic_intent_identity(kind, identity))
        for change in ({'required_types': ('artifact',)}, {'tapped_policy': 'tapped'},
                       {'semantic_events': False}, {'controlled_only': True}, {'owned_only': True},
                       {'reason': 'not an assimilation'}, {'optional_if_missing': False},
                       {'effect_entry_counters': (replace(intent.effect_entry_counters[0], additional=True),)},
                       {'linked_source': ContinuousObjectIdentity(source.object_id, 'another-cube@0')}):
            label = {'effect_entry_counters': 'additional_entry_counter',
                     'linked_source': 'foreign_linked_source'}.get(next(iter(change)), change)
            with self.subTest(change=label), self.assertRaises(ValueError):
                replace(intent, **change)
        self.assertEqual('', engine.move_object_intent(replace(
            intent, object_ref=instant.ref, expected_zone_change_counter=instant.zone_change_counter)))
        self.assertEqual('', engine.move_object_intent(replace(
            intent, expected_zone_change_counter=artifact.zone_change_counter + 1)))
        self.assertEqual('', engine.move_object_intent(replace(
            intent, linked_pair=pair(source.oracle_id, 'other', 999))))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual((), link.current(game.state))
        self.assertEqual(artifact.ref, engine.move_object_intent(intent))
        result = game.state.cards[artifact.object_id]
        self.assertNotEqual(relic.logical_object_id, result.logical_object_id)
        self.assertEqual(('battlefield', 'A', 'B', 1),
                         (result.zone, result.controller, result.owner, result.counters.get('+1/+1')))
        types, subtypes, _ = engine._type_parts(engine._effective_card_data(result)['type_line'])
        self.assertTrue({'artifact', 'creature'} <= set(types))
        self.assertIn('borg', subtypes)
        self.assertEqual((result,), link.current(game.state))
        self.assertEqual('exile', game.state.cards[instant.object_id].zone)
        after = authoritative_state_hash(game.state)
        self.assertEqual('', engine.move_object_intent(intent))
        self.assertEqual(after, authoritative_state_hash(game.state))
        another = assimilation_return('A', rows[second.ref], link, 'stack:second',
                                      subject=AssimilationSubject.PERMANENT_CARD)
        self.assertEqual(second.ref, engine.move_object_intent(another))
        self.assertEqual((second.ref, result.ref), tuple(c.ref for c in link.current(game.state)))
        ZoneTransitionOwner(engine).move_card(second.object_id, 'graveyard')
        self.assertEqual((result,), link.current(game.state))

        from quorune.phasing import commit_untap_phasing, phase_out_permanent, plan_untap_phasing
        identity = ContinuousObjectIdentity(result.object_id, result.logical_object_id)
        engine.change_control(result.object_id, 'C', reason='Temporary custody')
        self.assertEqual('C', result.controller)
        self.assertEqual((result,), link.current(game.state))
        self.assertEqual(result.ref, phase_out_permanent(engine, identity, actor='C', reason='Phase out'))
        self.assertEqual((), link.current(game.state))
        game.state.active_player = 'C'
        self.assertEqual((identity,), commit_untap_phasing(engine, plan_untap_phasing(engine, 'C')))
        self.assertEqual(identity.logical_object_id, result.logical_object_id)
        self.assertEqual((result,), link.current(game.state))

    @staticmethod
    def _cube_link(engine, source):
        binding, = (
            effect['binding_id'] for program in engine.semantics.programs_for_oracle(source.oracle_id)
            for effect in program.effects if effect.get('op') == OPERATION
        )
        return AssimilationLink(ContinuousObjectIdentity(source.object_id, source.logical_object_id), binding)

    def test_cube_choice_revalidates_identity_and_omits_face_down_cards(self):
        from dataclasses import replace
        from quorune.linked_exile_return_model import ExiledObjectIdentity
        from quorune.object_query import ObjectQueryResult
        from quorune.rules.borg_assimilation import effect
        from quorune.semantic_choices.borg_assimilation import BorgAssimilationChoiceHandler
        from quorune.semantic_choices.context import SemanticChoiceContext, SnapshotSemanticChoiceQuery
        from quorune.semantic_choices.intent_replacement import semantic_intent_identity, validate_semantic_intent_identity
        from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceFrame
        from quorune.semantic_choices.model import SemanticChoiceError

        seats = ('A', 'B', 'C', 'D')
        rows = tuple(ObjectQueryResult(
            object_id=seat, ref='card-' + seat, printed_name='Myr ' + seat, owner=seat,
            controller=seat, zone='exile', types=('creature',), logical_object_id=seat + '@1',
            face_down=seat == 'D',
        ) for seat in seats[1:])
        query = SnapshotSemanticChoiceQuery(seats, seats, object_rows=rows)
        binding = pair('model', 'front', 2)
        source = ContinuousObjectIdentity('cube', 'cube@1')
        identities = [ExiledObjectIdentity(r.object_id, r.ref, r.logical_object_id).to_dict() for r in rows]
        bound = dict(effect(binding), cards=[], player='A', _source=source.to_dict(),
                     _eligible=identities, _parent='trigger:1')
        context = SemanticChoiceContext(
            actor='A', stack_controller='A', stack_ref='trigger:1', stack_label='Assimilation',
            source_ref='cube', card_ref=None, semantic_program_id='model', semantic_program_version=1,
            query=query, source_logical_object_id=source.logical_object_id, source_object_id=source.object_id,
        )
        handler = BorgAssimilationChoiceHandler()
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(bound, replace(context, source_logical_object_id='cube@3'))
        prepared = handler.prepare(bound, context)
        self.assertEqual(('card-B', 'card-C'), prepared.request.choice.legal_refs)
        self.assertEqual(('Myr B', 'Myr C'), tuple(r['name'] for r in prepared.request.public_context['objects']))
        original = SemanticChoiceContinuation(
            handler_id=handler.handler_id, handler_version=handler.schema_version, stack_ref='trigger:1',
            effect=prepared.continuation_effect, remaining=(), destination=None, note='',
            semantic_frame=SemanticChoiceFrame('model', 1, 'trigger:1', 0, 'A'),
        )
        continuation = SemanticChoiceContinuation.from_dict(original.to_dict())
        self.assertEqual(original.to_dict(), continuation.to_dict())
        intent, = handler.complete(continuation, {'card': 'card-C'}, query).intents
        self.assertEqual((source, binding, 'card-C', ('creature',), 1),
                         (intent.linked_source, intent.linked_pair, intent.object_ref,
                          intent.required_types, intent.expected_zone_change_counter))
        self.assertEqual(('card-B', 'card-C'),
                         tuple(i['ref'] for i in continuation.effect['_eligible']))
        revealed = replace(query, object_rows=(*rows[:2], replace(rows[2], face_down=False)))
        for snapshot in (query, revealed):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(continuation, {'card': 'card-D'}, snapshot)
        for change in ({'known_to_actor': False}, {'token': True}, {'physical_card': False},
                       {'types': ('artifact',)}, {'zone': 'hand'}, {'phased_out': True}):
            snapshot = replace(query, object_rows=(rows[0], replace(rows[1], **change)))
            with self.subTest(change=change), self.assertRaises(SemanticChoiceError):
                handler.complete(continuation, {'card': 'card-C'}, snapshot)
        for change in ({'handler_id': 'other'}, {'handler_version': 2},
                       {'effect': dict(bound, _eligible=identities[:1])},
                       {'effect': dict(bound, cards=['first', 'second'])},
                       {'effect': dict(bound, cards=[False])}):
            with self.subTest(change=change), self.assertRaises(SemanticChoiceError):
                handler.complete(replace(continuation, **change), {'card': 'card-B'}, query)
        stale = replace(query, object_rows=(rows[0], replace(rows[1], logical_object_id='C@3')))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, {'card': 'card-C'}, stale)
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(dict(bound, _eligible=[identities[0], dict(identities[1], ref='card-B')]), context)
        for malformed in ('other@1', 'B@01', 'B@-1', 'B@'):
            invalid = [dict(identities[0], logical_object_id=malformed), identities[1]]
            with self.subTest(incarnation=malformed), self.assertRaises(SemanticChoiceError):
                handler.prepare(dict(bound, _eligible=invalid), context)
        kind, identity = semantic_intent_identity(intent)
        self.assertEqual('borg_assimilation_return', kind)
        self.assertEqual(identity, validate_semantic_intent_identity(kind, identity))
        with self.assertRaises(SemanticChoiceError):
            validate_semantic_intent_identity(kind, dict(identity, linked_pair='invalid'))
        for change in ({'required_types': ['artifact']}, {'tapped_policy': 'tapped'},
                       {'reason': 'other'}, {'owned_only': True}, {'controlled_only': True},
                       {'semantic_events': False}, {'manifest_entry': False},
                       {'linked_source': {'object_id': 'cube', 'logical_object_id': 'other@1'}},
                       {'linked_source': {'object_id': 'cube', 'logical_object_id': 'cube@01'}},
                       {'linked_source': {'object_id': 'cube', 'logical_object_id': 'cube@\u0661'}},
                       {'effect_entry_counters': [dict(identity['effect_entry_counters'][0], additional=True)]},
                       {'effect_entry_counters': []}, {'entry_source_ref': 'trigger:9'}):
            with self.subTest(change=change), self.assertRaises(SemanticChoiceError):
                validate_semantic_intent_identity(kind, {**identity, **change})
        continuation = replace(continuation, stack_ref='trigger:2')
        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, {'card': 'card-C'}, query)

    def test_cube_multiple_links_choose_one_after_reload_and_ignore_other_sources(self):
        from quorune.linked_ability_exile_state import record_linked_ability_exile
        from quorune.linked_exile_return_model import ExiledObjectIdentity

        game = self.session(925241)
        engine = game.engine
        cube = self.add(engine, 'Borg Cube')
        cube.counters['charge'] = 12
        cube.acquired_control_turn_count = -1
        other = self.add(engine, 'Borg Cube', seat='C', ref='foreign-cube')
        first = self.add(engine, 'Model Myr', seat='B', zone='exile', ref='linked-one')
        second = self.add(engine, 'Model Myr', seat='C', zone='exile', ref='linked-two')
        foreign = self.add(engine, 'Model Myr', seat='D', zone='exile', ref='foreign-myr')
        relic = self.add(engine, 'Model Relic', seat='B', zone='exile')
        instant = self.add(engine, 'Model Flash', seat='C', zone='exile')
        hidden = self.add(engine, 'Generic Bound Body', seat='D', zone='hand', ref='hidden-hand-body')
        link = self._cube_link(engine, cube)
        other_link = self._cube_link(engine, other)
        for owner, cards in ((link, (second, relic, instant, first)), (other_link, (foreign,))):
            record_linked_ability_exile(
                engine, source=owner.source, ability_pair=owner.ability_pair,
                objects=tuple(ExiledObjectIdentity(c.object_id, c.ref, c.logical_object_id) for c in cards),
            )
        scenario.prepare_checkpoint(self, game, mana={})
        self.attack(game, [(cube, 'B')])
        self.target(game, 'A', [])
        decision = self.resolve(game)
        self.assertEqual('semantic.choice', decision.kind)
        public = game.packet('pilot:A', full=True)['decision']
        self.assertEqual([first.ref, second.ref],
                         list(public['legal_actions'][0]['choice_schema']['legal_refs']))
        for principal in ('pilot:A', 'pilot:B', 'pilot:C', 'spectator'):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(principal, full=True)))
        before = authoritative_state_hash(game.state)
        for seat, card in (('B', second), ('A', foreign), ('A', relic), ('A', instant)):
            with self.subTest(seat=seat, card=card.ref):
                self.assertFalse(game.act('pilot:' + seat, {'action_id': 'choose', 'card': card.ref}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        chosen = scenario.accepted_action(self, game.act, 'pilot:A', {'action_id': 'choose', 'card': second.ref})
        game = self.replay(game, load=True)
        moved = game.state.cards[second.object_id]
        self.assertEqual(('battlefield', 'A', 'C', 1),
                         (moved.zone, moved.controller, moved.owner, moved.counters.get('+1/+1')))
        self.assertEqual((moved,), link.current(game.state))
        self.assertEqual((), other_link.current(game.state))
        for card in (first, foreign, relic, instant):
            self.assertEqual('exile', game.state.cards[card.object_id].zone)

    def test_source_scoped_type_form_preserves_noncreature_subtypes(self):
        from quorune.rules.borg_entry_setting import characteristics
        row=characteristics({'type_line':'Legendary Artifact Creature — Vehicle Myr','power':'2'})
        self.assertIn('Vehicle',row['type_line']);self.assertIn('Borg',row['type_line']);self.assertNotIn('Myr',row['type_line'])
        self.assertEqual('2',row['power'])


    def _queen_game(self, seed, *top, seat="B", empty=False, commander="Isamaru, Hound of Konda"):
        from common import DB_PATH

        # Use the campaign database for the printed card and ruling. Preserve the Cube's model fixture.
        if self.db is type(self).db:
            attach_fixture_db_deck(self, DB_PATH, "Library assimilation",
                                   commander=commander, land="Plains", land_count=30)
            self.addCleanup(self.db.close)
        game = self.session(seed)
        source = self.add(game.engine, "The Borg Queen", zone="hand", ref="queen")
        if empty:
            for oid in tuple(game.state.players[seat].zones["library"]):
                game.engine.move_card(oid, "outside", log=False)
        cards = tuple(reversed([
            self.add(game.engine, top[i], zone="library", seat=seat, ref=f"scan-{seat}-{i}")
            for i in reversed(range(len(top)))
        ]))
        for card in cards:
            card.known_to = []
            card.revealed_to = []
        return game, source, cards

    def _enter_queen(self, game, source, *, target="B"):
        scenario.prepare_checkpoint(self, game, source, mana={"C": 4, "W": 1, "U": 1, "B": 1})
        self.cast_for(game, "A", source)
        decision = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
        self.assertEqual(1, self.trigger_count(game, source))
        if target is not None:
            self.target(game, "A", [target])

    def _queen_stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness"))

    def test_assimilation_entry_attack_and_targets(self):
        game, source, (hit,) = self._queen_game(70172301, "Grizzly Bears")
        self.add(game.engine, "Fervor")
        other = self.add(game.engine, "Memnite")
        second = self.add(game.engine, "Dryad Arbor", zone="library", seat="C")
        self._enter_queen(game, source, target=None)
        schema = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
        self.assertEqual({"B", "C", "D"}, set(schema["legal_refs"]))
        self.target(game, "A", ["B"])
        self.assertEqual("library", game.state.cards[hit.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[hit.object_id].zone)
        self.assertEqual(0, self.trigger_count(game, source))
        self.attack(game, [(source, "B"), (other, "D")])
        self.assertEqual(1, self.trigger_count(game, source))
        self.target(game, "A", ["C"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[second.object_id].controller)
        self.replay(game, load=True)

        # CR 508.4. Entering attacking produces one entry and no declaration for the entrant.
        game, source, _ = self._queen_game(70172302, "Memnite")
        boar = self.add(game.engine, "Ilharg, the Raze-Boar")
        boar.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, source, boar)
        self.attack(game, [(boar, "B")])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "card": source.ref})
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "C"})
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self.assertEqual("C", game.state.combat.attackers[source.object_id])
        self.assertEqual(1, self.trigger_count(game, source))
        self.target(game, "A", ["B"])
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_assimilation_source_departure_and_countering(self):
        for index, response in enumerate(("Unsummon", "Stifle", "Veil of Summer")):
            with self.subTest(response=response):
                game, source, (hit,) = self._queen_game(70172303 + index, "Grizzly Bears")
                if response == "Veil of Summer":
                    self.add(game.engine, "Plains", seat="B", zone="library", ref="veil-draw")
                spell = self.add(game.engine, response, zone="hand", seat="B")
                game.state.players["B"].mana_pool.update({"U": 1, "G": 1})
                self._enter_queen(game, source)
                trigger, = game.state.stack
                targets = {"Unsummon": [source.ref], "Stifle": [trigger.ref], "Veil of Summer": []}
                self.cast_for(game, "B", spell, targets[response])
                self.resolve_top(game)
                self.assertIsNone(self.resolve(game))
                moved = game.state.cards[hit.object_id]
                if response == "Unsummon":
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                    self.assertEqual(("battlefield", "A", (3, 3)),
                                     (moved.zone, moved.controller, self._queen_stats(game, moved)))
                else:
                    self.assertEqual(("library", 0), (moved.zone, moved.zone_change_counter))
                self.replay(game, load=True)

    def test_assimilation_exile_until_first_creature(self):
        game, source, cards = self._queen_game(70172306, "Island", "Sol Ring", "Memnite", "Grizzly Bears")
        unrelated = self.add(game.engine, "Dryad Arbor", seat="B", zone="exile")
        before = list(game.state.players["B"].zones["library"])
        other = list(game.state.players["C"].zones["library"])
        self._enter_queen(game, source)
        self.assertIsNone(self.resolve(game))
        exile = [event.details["object"] for event in game.state.events if event.code == "zone.move"
                 and event.details.get("from") == "library" and event.details.get("to") == "exile"]
        self.assertEqual([card.ref for card in cards[:3]], exile)
        self.assertEqual(before[:-3], game.state.players["B"].zones["library"][2:])
        self.assertEqual(other, game.state.players["C"].zones["library"])
        self.assertEqual("exile", game.state.cards[unrelated.object_id].zone)
        self.assertEqual([2, 2, 2, 0], [game.state.cards[c.object_id].zone_change_counter for c in cards])
        self.assertEqual("A", game.state.cards[cards[2].object_id].controller)
        self.replay(game, load=True)

    def test_assimilation_empty_no_hit_and_replacement(self):
        for index, top in enumerate(((), ("Plains", "Island", "Sol Ring"), ("Island", "Memnite", "Dryad Arbor"))):
            with self.subTest(top=top):
                game, source, cards = self._queen_game(70172307 + index, *top, empty=True)
                if index == 2:
                    self.add(game.engine, "Containment Priest", seat="D")
                self._enter_queen(game, source)
                self.assertIsNone(self.resolve(game))
                library = game.state.players["B"].zones["library"]
                if index == 2:
                    missed = game.state.cards[cards[1].object_id]
                    self.assertEqual(("exile", 2), (missed.zone, missed.zone_change_counter))
                    self.assertNotIn("+1/+1", missed.counters)
                    self.assertNotIn("borg", game.engine._effective_type_parts(missed)[1])
                    self.assertEqual([cards[0].object_id, cards[2].object_id], library)
                else:
                    self.assertCountEqual([c.object_id for c in cards], library)
                    self.assertTrue(all(game.state.cards[c.object_id].zone_change_counter == 2 for c in cards))
                self.replay(game, load=True)

        # CR 614.6. Supply a replacement for precisely one library incarnation.
        # The engine must choose, apply and journal the replacement itself. A
        # creature that went to the graveyard was never exiled by this ability.
        from quorune.replacement.model import ReplacementClass, ReplacementEffect
        from quorune.replacement.operations import SetField
        from quorune.semantic_runtime import zone_replacements

        game, source, cards = self._queen_game(
            70172310, "Island", "Grizzly Bears", "Sol Ring", "Dryad Arbor", "Memnite",
        )
        first, diverted, second, hit, hidden = cards
        tail = list(game.state.players["B"].zones["library"][:-4])
        unrelated = self.add(game.engine, "Plains", seat="B", zone="exile", ref="unrelated-exile")
        self._enter_queen(game, source)
        collect = zone_replacements.collect_zone_change_replacement_effects
        replacement = ReplacementEffect(
            effect_id="fixture:library-exile-to-graveyard", source_id="fixture:zone-replacement",
            event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
            conditions={"origin": {"eq": "library"}, "destination": {"eq": "exile"},
                        "logical_object_id": {"eq": diverted.logical_object_id}},
            operations=(SetField("destination", "graveyard"),),
        )

        def with_diversion(host, **kwargs):
            return (*collect(host, **kwargs), replacement)

        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", with_diversion):
            self.assertIsNone(self.resolve(game))
            game = self.replay(game, load=True)
        moves = [(event.details["object"], event.details["to"]) for event in game.state.events
                 if event.code == "zone.move" and event.details.get("from") == "library"
                 and event.details.get("object") in {card.ref for card in cards}]
        self.assertEqual([(first.ref, "exile"), (diverted.ref, "graveyard"),
                          (second.ref, "exile"), (hit.ref, "exile")], moves)
        missed = game.state.cards[diverted.object_id]
        self.assertEqual(("graveyard", 1), (missed.zone, missed.zone_change_counter))
        self.assertNotIn("+1/+1", missed.counters)
        arrived = game.state.cards[hit.object_id]
        self.assertEqual(("battlefield", "A", "B", 1),
                         (arrived.zone, arrived.controller, arrived.owner, arrived.counters["+1/+1"]))
        self.assertEqual("exile", game.state.cards[unrelated.object_id].zone)
        library = game.state.players["B"].zones["library"]
        self.assertCountEqual([first.object_id, second.object_id], library[:2])
        self.assertEqual(tail, library[2:])
        self.assertEqual([2], [event.details["count"] for event in game.state.events
                              if event.code == "library.bottom.random"])
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(principal, full=True)))

    def test_assimilation_commander_bottom_replacement_and_resume(self):
        from quorune.replacement.ordering import ReplacementChoiceRequired

        # CR 903.9a-b. Exile is a completed move. No state-based action intervenes
        # before the library-bottom instruction, whose destination B can replace.
        game, source, (rest, hit, hidden) = self._queen_game(
            70172318, "Island", "Memnite", "Grizzly Bears", commander="Aminatou, the Fateshifter",
        )
        commander, = (c for c in game.state.cards.values() if c.owner == "B" and c.is_commander)
        with self.assertRaises(ReplacementChoiceRequired) as pending:
            game.engine.move_card(commander.object_id, "library")
        choice, = pending.exception.pending.choice.options
        game.engine.move_card(commander.object_id, "library", replacement_selections=[f"decline:{choice}"])
        before = list(game.state.players["B"].zones["library"])
        self.assertEqual([hit.object_id, rest.object_id, commander.object_id], before[-3:])
        self._enter_queen(game, source)
        decision = self.resolve(game)
        self.assertEqual(("replacement.order", ["B"]), (decision.kind, decision.actors))
        self.assertEqual(["exile", "exile", "battlefield", "library"],
                         [game.state.cards[c.object_id].zone for c in (commander, rest, hit, hidden)])
        self.assertFalse(any(event.code == "library.bottom.random" for event in game.state.events))
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        self.assertEqual({False, True}, {bool(option.get("decline")) for option in options})
        for decline in (False, True):
            with self.subTest(decline=decline):
                resumed = self.replay(game, load=True)
                selected, = [row["id"] for row in options if bool(row.get("decline")) == decline]
                command = {"action_id": "choose", "replacement": selected}
                assert_rejected_action_preserves_state_hash(self, resumed, "pilot:A", command)
                scenario.accepted_action(self, resumed.act, "pilot:B", command)
                self.assertIsNone(self.resolve(resumed))
                assert_rejected_action_preserves_state_hash(self, resumed, "pilot:B", command)
                expected = [rest.object_id] + ([commander.object_id] if decline else [])
                library = resumed.state.players["B"].zones["library"]
                self.assertCountEqual(expected, library[:len(expected)])
                self.assertEqual(before[:-3], library[len(expected):])
                self.assertEqual("library" if decline else "command", resumed.state.cards[commander.object_id].zone)
                self.assertEqual([len(expected)], [e.details["count"] for e in resumed.state.events
                                                   if e.code == "library.bottom.random"])
                assimilated = resumed.state.cards[hit.object_id]
                self.assertEqual(("A", 1, 2), (assimilated.controller, assimilated.counters["+1/+1"],
                                               assimilated.zone_change_counter))
                for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                    self.assertNotIn(hidden.ref, json.dumps(resumed.packet(principal, full=True)))
                self.replay(resumed, load=True)

    def test_assimilation_forest_borg_entry_and_counter(self):
        for scales in (False, True):
            with self.subTest(scales=scales):
                game, source, (arbor,) = self._queen_game(70172311 + scales, "Dryad Arbor")
                if scales:
                    self.add(game.engine, "Hardened Scales")
                self._enter_queen(game, source)
                self.assertIsNone(self.resolve(game))
                moved = game.state.cards[arbor.object_id]
                self.assertEqual(("battlefield", "A", "B", 2 if scales else 1),
                                 (moved.zone, moved.controller, moved.owner, moved.counters.get("+1/+1")))
                self.assertEqual(({"artifact", "land", "creature"}, {"forest", "borg"}),
                                 game.engine._effective_type_parts(moved)[:2])
                self.assertEqual({"G"}, set(game.engine._effective_card_data(moved)["colors"]))
                self.assertEqual((5, 5) if scales else (4, 4), self._queen_stats(game, moved))
                self.replay(game, load=True)


    def test_assimilation_artifact_anthem_and_departure(self):
        game, source, (hit,) = self._queen_game(70172313, "Grizzly Bears")
        artifact = self.add(game.engine, "Memnite")
        plain = self.add(game.engine, "Grizzly Bears", ref="ordinary-bear")
        foreign = self.add(game.engine, "Memnite", seat="C", ref="foreign-artifact")
        ring = self.add(game.engine, "Sol Ring")
        entrant = self.add(game.engine, "Ornithopter", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        game.state.players["B"].mana_pool["U"] = 1
        self.assertEqual((1, 1), self._queen_stats(game, artifact))
        self._enter_queen(game, source)
        self.assertEqual((6, 6), self._queen_stats(game, source))
        self.assertEqual((3, 3), self._queen_stats(game, artifact))
        self.assertEqual((2, 2), self._queen_stats(game, plain))
        self.assertEqual((1, 1), self._queen_stats(game, foreign))
        self.assertNotIn("creature", game.engine._effective_type_parts(ring)[0])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((5, 5), self._queen_stats(game, hit))
        self.cast_for(game, "A", entrant)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((2, 4), self._queen_stats(game, entrant))
        self.cast_for(game, "B", bounce, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((1, 1), self._queen_stats(game, artifact))
        self.assertEqual((0, 2), self._queen_stats(game, entrant))
        self.assertEqual((3, 3), self._queen_stats(game, hit))
        result = game.state.cards[hit.object_id]
        self.assertEqual(("A", 1), (result.controller, result.counters["+1/+1"]))
        self.assertEqual({"borg"}, game.engine._effective_type_parts(result)[1])
        self.replay(game, load=True)

    def test_assimilation_incarnation_and_control(self):
        game, source, (hit,) = self._queen_game(70172314, "Dryad Arbor", seat="C")
        steal = self.add(game.engine, "Act of Treason", seat="B", zone="hand")
        self.add(game.engine, "Vedalken Orrery", seat="B")
        mine = self.add(game.engine, "Memnite")
        theirs = self.add(game.engine, "Memnite", seat="B", ref="other-memnite")
        bounce = self.add(game.engine, "Unsummon", seat="C", zone="hand")
        game.state.players["B"].mana_pool["R"] = 3
        game.state.players["C"].mana_pool["U"] = 1
        self._enter_queen(game, source, target="C")
        self.assertEqual((3, 3), self._queen_stats(game, mine))
        self.cast_for(game, "B", steal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        self.assertEqual("A", game.state.stack[-1].controller)
        self.assertEqual((1, 1), self._queen_stats(game, mine))
        self.assertEqual((3, 3), self._queen_stats(game, theirs))
        self.assertIsNone(self.resolve(game))
        moved = game.state.cards[hit.object_id]
        self.assertEqual(("C", "A", (2, 2)), (moved.owner, moved.controller, self._queen_stats(game, moved)))
        original = moved.logical_object_id
        self.cast_for(game, "C", bounce, [moved.ref])
        self.assertIsNone(self.resolve(game))
        returned = game.state.cards[hit.object_id]
        self.assertNotEqual(original, returned.logical_object_id)
        self.assertEqual("hand", returned.zone)
        self.assertFalse(returned.counters)
        self.assertEqual(({"land", "creature"}, {"forest", "dryad"}),
                         game.engine._effective_type_parts(returned)[:2])
        self.replay(game, load=True)

    def test_assimilation_random_bottom_and_replay(self):
        from random import Random

        game, source, cards = self._queen_game(
            70172315, "Island", "Sol Ring", "Plains", "Swamp", "Forest", "Memnite", "Grizzly Bears",
        )
        rest = [card.object_id for card in cards[:5]]
        tail = game.state.players["B"].zones["library"][:-6]
        self._enter_queen(game, source)
        original = ZoneTransitionOwner._shuffle_private_pile
        streams = []

        def observe(owner, ordered, stream):
            streams.append((list(ordered), stream))
            return original(owner, ordered, stream)

        with patch.object(ZoneTransitionOwner, "_shuffle_private_pile", observe):
            self.assertIsNone(self.resolve(game))
        (members, stream), = streams
        self.assertEqual(rest, members)
        self.assertTrue(stream.startswith("B|library-bottom-random|"))
        Random(f"{game.state.config.seed}|{stream}").shuffle(rest)
        self.assertEqual(rest + tail, game.state.players["B"].zones["library"])
        self.assertEqual([5], [e.details["count"] for e in game.state.events if e.code == "library.bottom.random"])
        resumed = self.replay(game, load=True)
        self.assertEqual(rest + tail, resumed.state.players["B"].zones["library"])

    def test_assimilation_authority_privacy_and_rollback(self):
        game, source, (first, hit, private) = self._queen_game(70172316, "Island", "Memnite", "Dryad Arbor")
        self.add(game.engine, "Containment Priest", seat="C")
        self._enter_queen(game, source, target=None)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(principal, full=True))
            for card in (first, hit, private):
                self.assertNotIn(card.ref, packet)
        for actor, targets in (("D", ["B"]), ("A", []), ("A", ["A"]), ("A", ["B", "C"]),
                               ("A", [hit.ref]), ("A", [False])):
            assert_rejected_action_preserves_state_hash(
                self, game, "pilot:" + actor, {"action_id": "choose", "targets": targets},
            )
        self.target(game, "A", ["B"])
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"action_id": "choose", "targets": ["C"]})
        # Neither a stale step nor a changed supplier may commit the first already attempted exile.
        for _ in range(3):
            scenario.accepted_action(self, game.act, game.pending_principals()[0], {"action_id": "pass"})
        corrupted = self.replay(game, load=True)
        for forged in ({"after": "foreign@0"}, {"supplier": "C"}):
            with patch("quorune.semantic_choices.borg_assimilation.scan_step",
                       side_effect=lambda bound, change=forged: {**borg.scan_step(bound), **change}):
                assert_rejected_action_preserves_state_hash(
                    self, corrupted, corrupted.pending_principals()[0], {"action_id": "pass"},
                )
            self.assertEqual("library", corrupted.state.cards[first.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[hit.object_id].zone)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(principal, full=True))
            self.assertIn(hit.ref, packet)
            self.assertNotIn(private.ref, packet)
        self.replay(game, load=True)

    def test_assimilation_native_and_binding_controls(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
        from quorune.semantics import SemanticRegistry

        game, source, _ = self._queen_game(70172317)
        record = self.db.lookup("The Borg Queen", fuzzy=False)
        self.assertEqual("b03d6bc2-d9f1-4d03-b1b3-77993bec6547", record.oracle_id)
        ruling, = self.db.rulings(record)
        self.assertIn("Artifact Land Creature – Forest Borg", ruling.comment)
        ir = self.assert_requires_capability(record.oracle_id, borg.LIBRARY_CAPABILITY)
        static, trigger = ir.faces[0].nodes
        self.assertEqual(["continuous-fixed-query-anthem-v2", borg.LIBRARY_TEMPLATE],
                         [static.template_id, trigger.template_id])
        self.assertTrue(static.lowerable and trigger.lowerable)
        self.assertEqual(record.oracle_text.splitlines(), [static.text, trigger.text])
        self.assertEqual((42, 409, 2), (trigger.span.start, trigger.span.end, trigger.span.line))
        self.assertEqual((OPERATION, 3), (trigger.effects[0]["op"], trigger.effects[0]["schema_version"]))
        self.assertEqual({"zones": ["player"], "categories": ["player"], "count": 1,
                          "player_relation": "opponent"}, trigger.target_schema)
        opts = dict(capability_registry=self.registry, capability_profile="commander_review")
        whole = compile_best_available_card_program(self.db, record, semantic_registry=SemanticRegistry(), **opts)
        binding = dict(capability_registry=self.registry, profile="commander_review")
        report = bind_card_program_runtime(whole, **binding)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual(2, len(report["ability_bindings"]))
        self.assert_closed(game, source)
        before = authoritative_state_hash(game.state)
        ability, = [row for row in whole.abilities if row.effects]
        for withheld in borg.LIBRARY_DEPENDENCIES:
            dependencies = [d for d in ability.capability_dependencies if d != withheld]
            changed = replace(ability, capability_dependencies=dependencies,
                              capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
            denied = bind_semantic_program_runtime(changed, **binding)
            self.assertFalse(denied["strict"], withheld)
            self.assertIn("capability:undeclared_runtime_dependency:" + withheld, denied["blockers"])
        span = ability.provenance["source_span"]
        for change in ({"line": 1}, {"start": 43}, {"end": 408}):
            altered = replace(ability, provenance={**ability.provenance, "source_span": {**span, **change}})
            self.assertFalse(bind_semantic_program_runtime(altered, **binding)["strict"])
        for altered in (replace(ability, target_schema=linked.GRAVEYARD_TARGET),
                        replace(ability, event_condition=borg.attack_condition()),
                        replace(ability, effects=[{**ability.effects[0], "schema_version": 1}])):
            self.assertFalse(bind_semantic_program_runtime(altered, **binding)["strict"])
        for old, new in (("target opponent", "target player"), ("attacks,", "blocks,"),
                         ("a creature card", "a permanent card"), ("random order", "chosen order")):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new, 1))
            self.assertNotEqual("exact", compile_oracle_card(changed, **opts).status)
        self.assertEqual(before, authoritative_state_hash(game.state))


ASSIMILATION_ASSESSOR = "Assimilation Assessor"


class LinkedGraveyardAssimilationTests(InheritedNativeFixture, unittest.TestCase):
    """An opponent's current graveyard supplies the original source's attack choice."""

    @classmethod
    def setUpClass(cls):
        from common import DB_PATH

        attach_fixture_db_deck(
            cls, DB_PATH, "Linked graveyard assimilation",
            commander="Isamaru, Hound of Konda", land="Plains", land_count=30,
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)
    name = ASSIMILATION_ASSESSOR

    def scene(self, seed, *, haste=True):
        game = self.session(seed)
        source = self.add(game.engine, self.name, zone="hand", ref="assessor")
        self.assert_closed(game, source)
        if haste:
            self.add(game.engine, "Fervor")
        return game, source

    def reject(self, game, seat, command):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def enter(self, game, source, *, extra=None):
        self.prepare(game, mana={"C": 4, "B": 1, **(extra or {})})
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        schema = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
        self.assertEqual({"B", "C", "D"}, set(schema["legal_refs"]))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, source))

    def exile(self, game, source, opponent="B", *, extra=None):
        self.enter(game, source, extra=extra)
        self.target(game, "A", [opponent])
        self.assertIsNone(self.resolve(game))

    def link(self, game, source):
        current = game.state.cards[source.object_id]
        reader, = (p for p in game.engine.semantics.programs_for_oracle(current.oracle_id)
                   if p.event == "creature.attacks")
        return AssimilationLink(ContinuousObjectIdentity(current.object_id, current.logical_object_id),
                                reader.effects[0]["binding_id"])

    def linked_refs(self, game, link):
        return {row.ref for row in current_linked_ability_exile(
            game.engine, source=link.source, ability_pair=link.ability_pair,
        )}

    def attack_choice(self, game, expected, *, actor="A"):
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual(("semantic.choice", [actor]), (decision.kind, decision.actors))
        self.assertEqual(["pilot:" + actor], game.pending_principals())
        issued = game.packet("pilot:" + actor, full=True)["decision"]
        self.assertEqual(OPERATION, issued["ctx"]["operation"])
        choices = issued["legal_actions"][0]["choice_schema"]
        self.assertEqual("card", choices["field"])
        self.assertFalse(choices.get("optional", False))
        self.assertEqual({card.ref for card in expected}, set(choices["legal_refs"]))
        for seat in "ABCD":
            if seat != actor:
                self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])

    def choose(self, game, card, actor="A"):
        scenario.accepted_action(self, game.act, "pilot:" + actor, {"action_id": "choose", "card": card.ref})
        self.assertIsNone(self.resolve(game))

    def test_assessor_whole_source(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
        from quorune.semantics import SemanticRegistry

        record = self.db.lookup(ASSIMILATION_ASSESSOR, fuzzy=False)
        self.assertEqual("48848570-00c4-4a89-a84c-e3df47a8b0d2", record.oracle_id)
        self.assertEqual(("{4}{B}", "5", "5", "Artifact Creature — Borg"),
                         (record.mana_cost, record.power, record.toughness, record.type_line))
        ruling, = self.db.rulings(record)
        self.assertIn("Artifact Land Creature – Forest Borg", ruling.comment)
        opts = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(record, **opts)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        entry, attack = ir.faces[0].nodes
        self.assertEqual(record.oracle_text.splitlines(), [entry.text, attack.text])
        for node in (entry, attack):
            self.assertEqual(node.text, record.oracle_text[node.span.start:node.span.end])
            self.assertTrue(node.lowerable)
            self.assertIn(borg.ATTACK_CAPABILITY, node.capability_dependencies)
        self.assertEqual(("permanent.enter.self", "creature.attacks"), (entry.event, attack.event))
        self.assertEqual({"zones": ["player"], "categories": ["player"], "count": 1,
                          "player_relation": "opponent"}, entry.target_schema)
        self.assertEqual({"field": "card", "op": "eq", "value": "$source.ref"}, attack.event_condition)
        self.assertIsNone(attack.target_schema)
        self.assertEqual(entry.effects[0]["binding_id"], attack.effects[0]["binding_id"])
        self.assertEqual(("linked_exile_return", "linked_borg_assimilation"),
                         (entry.effects[0]["op"], attack.effects[0]["op"]))
        whole = compile_best_available_card_program(self.db, record, semantic_registry=SemanticRegistry(), **opts)
        report = bind_card_program_runtime(whole, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual(2, len(report["ability_bindings"]))
        left, right = sorted(whole.abilities, key=lambda p: p.provenance["source_span"]["line"])
        for original in (left, right):
            for withheld in original.capability_dependencies:
                deps = [dep for dep in original.capability_dependencies if dep != withheld]
                changed = replace(original, capability_dependencies=deps,
                                  capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                denied = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
                self.assertFalse(denied["strict"], withheld)
                self.assertIn("capability:undeclared_runtime_dependency:" + withheld, denied["blockers"])
        wrong = pair(record.oracle_id, "other", 3)
        for members in (
            (left,), (right,), (left, right, right),
            (left, replace(right, event="damage.dealt")),
            (replace(left, target_schema=linked.GRAVEYARD_TARGET), right),
            (left, replace(right, effects=[{**right.effects[0], "schema_version": 1}])),
            (left, replace(right, effects=[borg.attack_effect(wrong)])),
            (left, replace(right, provenance={**right.provenance, "face_id": "other"})),
        ):
            self.assertTrue(linked.linked_graveyard_combat_pair_blockers(members))
        for before, after in (("target opponent", "target player"), ("attacks,", "blocks,"),
                              ("assimilate a", "you may assimilate a"), ("creature card", "permanent card")):
            changed = replace(record, oracle_text=record.oracle_text.replace(before, after))
            self.assertNotEqual("exact", compile_oracle_card(changed, **opts).status)
        standalone = replace(record, oracle_text=entry.text, keywords=[])
        self.assertEqual("exact", compile_oracle_card(standalone, **opts).status)
        with patch("quorune.compiler.borg_assimilation.linked_graveyard_assimilation_compiler",
                   return_value=None) as omitted:
            unlinked = compile_oracle_card(record, **opts)
            self.assertTrue(omitted.called)
            self.assertNotEqual("exact", unlinked.status)
            self.assertNotIn(borg.EXILE_TEMPLATE, [n.template_id for n in unlinked.faces[0].nodes])

    def test_native_assimilation_rejects_mixed_or_untyped_characteristics(self):
        from quorune.continuous_effect_state import ResolutionEffectSource
        from quorune.entry_results import EntryCharacteristicAddition

        addition = EntryCharacteristicAddition(
            ResolutionEffectSource("graveyard-source"), (), (), prospective=True, assimilate=True,
        )
        for changes in (
            {"assimilate": 1}, {"assimilate": None}, {"prospective": 1}, {"prospective": False},
            {"colors": ("B",)}, {"creature_subtypes": ("zombie",)}, {"creature_base_stats": (4, 5)},
            {"colors": []}, {"creature_subtypes": []}, {"source": "untyped"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(addition, **changes)

    def test_native_assimilation_projects_and_locks_only_the_entering_incarnation(self):
        from quorune.continuous_effect_model import ContinuousEffectDuration, Layer
        from quorune.continuous_effect_state import ResolutionEffectSource
        from quorune.entry_results import EntryCharacteristicAddition, prospective_entry_characteristics

        game = self.session(70172401)
        engine = game.engine
        arbor = self.add(engine, "Dryad Arbor", zone="graveyard")
        addition = EntryCharacteristicAddition(
            ResolutionEffectSource("graveyard-source"), (), (), prospective=True, assimilate=True,
        )
        preview = prospective_entry_characteristics(engine, card=arbor, enter_face=None, addition=addition)
        expected = ({"land", "creature", "artifact"}, {"forest", "borg"})
        self.assertEqual(expected, engine._type_parts(preview["type_line"])[:2])
        self.assertEqual("graveyard", arbor.zone)
        ZoneTransitionOwner(engine).move_cards_simultaneously(
            [(arbor.object_id, "battlefield")], reason="prospective type change",
            entry_characteristic_additions={arbor.object_id: addition},
        )
        arrived = game.state.cards[arbor.object_id]
        self.assertEqual(expected, engine._effective_type_parts(arrived)[:2])
        effect, = (row for row in game.state.continuous_effects if row.source_id == "graveyard-source")
        self.assertEqual((Layer.TYPE, "4", ContinuousEffectDuration.ZONE_OBJECT),
                         (effect.layer, effect.sublayer, effect.duration))
        self.assertEqual((ContinuousObjectIdentity(arrived.object_id, arrived.logical_object_id),),
                         effect.locked_objects)
        self.assertEqual(arrived.zone_timestamp + 1, effect.timestamp)
        engine.move_card(arrived.object_id, "graveyard")
        engine.move_card(arrived.object_id, "battlefield")
        self.assertEqual(({"land", "creature"}, {"forest", "dryad"}),
                         engine._effective_type_parts(game.state.cards[arbor.object_id])[:2])

    def test_assessor_target_and_batch(self):
        game, source = self.scene(70172001)
        cards = [self.add(game.engine, name, seat="B", zone="graveyard")
                 for name in ("Grizzly Bears", "Dryad Arbor", "Sol Ring")]
        other = self.add(game.engine, "Ornithopter", seat="C", zone="graveyard")
        old = self.add(game.engine, "Memnite", seat="B", zone="exile")
        hidden = self.add(game.engine, "Island", seat="D", zone="hand", ref="private-island")
        self.enter(game, source)
        for targets in ([], ["A"], ["B", "C"], ["B", "B"], [cards[0].ref]):
            self.reject(game, "A", {"action_id": "choose", "targets": targets})
        self.reject(game, "C", {"action_id": "choose", "targets": ["B"]})
        game = self.replay(game, load=True)
        self.target(game, "A", ["B"])
        self.assertTrue(all(game.state.cards[c.object_id].zone == "graveyard" for c in cards))
        batches = []
        publish = ZoneTransitionOwner._publish_simultaneous_zone_batch

        def observe(owner, snapshots, *args, **kwargs):
            batch = {card.ref for card, _ in snapshots if card.zone == "exile"}
            if batch:
                batches.append(batch)
            return publish(owner, snapshots, *args, **kwargs)

        with patch.object(ZoneTransitionOwner, "_publish_simultaneous_zone_batch", observe):
            self.assertIsNone(self.resolve(game))
        self.assertEqual([{card.ref for card in cards}], batches)
        self.assertEqual({card.ref for card in cards}, self.linked_refs(game, self.link(game, source)))
        self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
        self.assertEqual("exile", game.state.cards[old.object_id].zone)
        for seat in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(seat, full=True)))
        self.replay(game, load=True)

    def test_assessor_entry_response(self):
        for index, name in enumerate(("Cremate", "Unsummon", "Stifle", "Veil of Summer")):
            with self.subTest(response=name):
                game, source = self.scene(70172010 + index)
                first = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard")
                second = self.add(game.engine, "Ornithopter", seat="B", zone="graveyard")
                spell = self.add(game.engine, name, seat="B", zone="hand")
                game.state.players["B"].mana_pool.update({"U": 1, "G": 1, "B": 1})
                self.enter(game, source)
                link = self.link(game, source)
                self.target(game, "A", ["B"])
                trigger, = game.state.stack
                targets = {"Cremate": [first.ref], "Unsummon": [source.ref], "Stifle": [trigger.ref],
                           "Veil of Summer": []}
                self.cast_for(game, "B", spell, targets[name])
                self.resolve_top(game)
                self.assertIsNone(self.resolve(game))
                if name in ("Stifle", "Veil of Summer"):
                    self.assertEqual(set(), self.linked_refs(game, link))
                    self.assertEqual("graveyard", game.state.cards[second.object_id].zone)
                else:
                    # The responding instant now belongs to B's graveyard too.
                    expected = {second.ref, spell.ref}
                    if name == "Unsummon":
                        expected.add(first.ref)
                        self.assertEqual("hand", game.state.cards[source.object_id].zone)
                    self.assertEqual(expected, self.linked_refs(game, link))
                    if name == "Cremate":
                        self.attack(game, [(source, "C")])
                        self.assertIsNone(self.resolve(game))
                        self.assertEqual("battlefield", game.state.cards[second.object_id].zone)
                        self.assertEqual("exile", game.state.cards[first.object_id].zone)
                self.replay(game, load=True)

    def test_assessor_attack_choice(self):
        game, source = self.scene(70172020)
        bear = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard")
        other = self.add(game.engine, "Ornithopter", seat="B", zone="graveyard")
        rock = self.add(game.engine, "Sol Ring", seat="B", zone="graveyard")
        foreign = self.add(game.engine, "Memnite", seat="C", zone="exile")
        hidden = self.add(game.engine, "Island", seat="D", zone="hand", ref="unseen-island")
        self.exile(game, source)
        link = self.link(game, source)
        self.attack(game, [(source, "C")])
        self.assertEqual(1, self.trigger_count(game, source))
        attack, = game.state.stack
        self.assertFalse(attack.targets)
        self.assertEqual("creature.attacks", attack.context["event"])
        self.attack_choice(game, [bear, other])
        self.assertEqual("declare_attackers", game.state.step)
        for seat in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(seat, full=True)))
        self.reject(game, "B", {"action_id": "choose", "card": bear.ref})
        for invalid in ({}, {"choice": "decline"}, {"card": None}, {"card": rock.ref},
                        {"card": foreign.ref}, {"card": "stale"}, {"card": [bear.ref, other.ref]},
                        {"card": bear.ref, "cards": [other.ref]}):
            self.reject(game, "A", {"action_id": "choose", **invalid})
        game = self.replay(game, load=True)
        self.choose(game, bear)
        self.reject(game, "A", {"action_id": "choose", "card": bear.ref})
        result = game.state.cards[bear.object_id]
        self.assertEqual(("battlefield", "A", "B", 1),
                         (result.zone, result.controller, result.owner, result.counters.get("+1/+1")))
        self.assertEqual((result,), link.current(game.state))
        self.assertEqual({other.ref, rock.ref}, self.linked_refs(game, link))
        self.assertEqual("exile", game.state.cards[foreign.object_id].zone)
        self.replay(game, load=True)

    def test_assessor_empty_and_stale(self):
        for index, case in enumerate(("empty", "noncreature", "stale", "unrelated", "redirected")):
            with self.subTest(case=case):
                game, source = self.scene(70172030 + index)
                body = self.add(game.engine, "Memnite", ref="other-attacker")
                if case == "noncreature":
                    rock = self.add(game.engine, "Sol Ring", zone="graveyard", seat="B")
                if case in ("stale", "unrelated", "redirected"):
                    target = self.add(game.engine, "Grizzly Bears", zone="graveyard", seat="B")
                if case == "stale":
                    pull = self.add(game.engine, "Pull from Eternity", seat="B", zone="hand")
                    cremate = self.add(game.engine, "Cremate", seat="B", zone="hand")
                    self.add(game.engine, "Plains", seat="B", ref="pay-pull")
                    self.add(game.engine, "Swamp", seat="B", ref="pay-cremate")
                if case == "redirected":
                    self.add(game.engine, "Containment Priest", seat="D")
                self.exile(game, source)
                link = self.link(game, source)
                if case == "redirected":
                    self.assertEqual({target.ref}, self.linked_refs(game, link))
                    self.assertNotIn("+1/+1", game.state.cards[target.object_id].counters)
                    prior = game.state.cards[target.object_id].logical_object_id
                self.attack(game, [(body if case == "unrelated" else source, "D")])
                self.assertEqual(0 if case == "unrelated" else 1, self.trigger_count(game, source))
                if case == "stale":
                    original = game.state.cards[target.object_id].logical_object_id
                    self.cast_for(game, "B", pull, [target.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
                    self.cast_for(game, "B", cremate, [target.ref])
                    self.resolve_top(game)
                    self.assertNotEqual(original, game.state.cards[target.object_id].logical_object_id)
                    self.assertFalse(self.linked_refs(game, link))
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[body.object_id].zone)
                self.assertFalse(link.current(game.state))
                if case == "noncreature":
                    self.assertEqual({rock.ref}, self.linked_refs(game, link))
                elif case in ("stale", "unrelated", "redirected"):
                    self.assertEqual("exile", game.state.cards[target.object_id].zone)
                    self.assertNotIn("+1/+1", game.state.cards[target.object_id].counters)
                    if case == "redirected":
                        # CR 400.8: exiling an exiled card creates a new, unlinked object.
                        returned = game.state.cards[target.object_id]
                        self.assertNotEqual(prior, returned.logical_object_id)
                        self.assertFalse(self.linked_refs(game, link))
                        self.assertNotIn("borg", game.engine._effective_type_parts(returned)[1])
                self.replay(game, load=True)
        with patch("quorune.linked_ability_exile_state.current_linked_ability_exile", return_value=()):
            self.assert_mutation_detected(type(self)("test_assessor_attack_choice"))

    def test_assessor_link_lifetime(self):
        def tap_basic(seat, land, color):
            self.priority(game, seat)
            actor = "pilot:" + seat
            actions = game.packet(actor, full=True)["decision"]["ctx"]["legal"]["actions"]
            mana, = [row for row in actions if row["id"].startswith(f"activate:{land.ref}:")]
            scenario.accepted_action(self, game.act, actor, {"action_id": mana["id"], "pay": "auto"})
            self.assertTrue(game.state.cards[land.object_id].tapped)
            self.assertEqual(1, game.state.players[seat].mana_pool[color])

        game, first = self.scene(70172040)
        second = self.add(game.engine, self.name, zone="hand", ref="second-assessor")
        old = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard")
        current = self.add(game.engine, "Ornithopter", seat="C", zone="graveyard")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        bounce = self.add(game.engine, "Unsummon", zone="hand", seat="C")
        plains = self.add(game.engine, "Plains", ref="blink-cost")
        island = self.add(game.engine, "Island", seat="C", ref="bounce-cost")
        self.exile(game, first, extra={"C": 8, "B": 2})
        original_link = self.link(game, first)
        self.cast_for(game, "A", second)
        self.target(game, "A", ["C"])
        self.assertIsNone(self.resolve(game))
        second_link = self.link(game, second)
        self.assertEqual({old.ref}, self.linked_refs(game, original_link))
        self.assertEqual({current.ref}, self.linked_refs(game, second_link))
        tap_basic("A", plains, "W")
        self.cast_for(game, "A", blink, [first.ref])
        self.target(game, "A", ["D"])
        self.assertIsNone(self.resolve(game))
        revised_link = self.link(game, first)
        self.assertNotEqual(original_link, revised_link)
        self.assertEqual(set(), self.linked_refs(game, revised_link))
        self.assertEqual({old.ref}, self.linked_refs(game, original_link))
        game = self.replay(game, load=True)
        self.attack(game, [(first, "B"), (second, "D")])
        self.assertEqual((1, 1), (self.trigger_count(game, first), self.trigger_count(game, second)))
        tap_basic("C", island, "U")
        self.cast_for(game, "C", bounce, [second.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[second.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[old.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[current.object_id].zone)
        self.assertEqual((game.state.cards[current.object_id],), second_link.current(game.state))
        self.assertFalse(revised_link.current(game.state))
        self.replay(game, load=True)

    def test_assessor_copies_and_control(self):
        from test_fixed_qualified_stack_copy import QualifiedStackCopyNativeTests

        game, source = self.scene(70172050)
        first = self.add(game.engine, "Grizzly Bears", zone="graveyard", seat="B")
        second = self.add(game.engine, "Ornithopter", zone="graveyard", seat="C")
        copier = self.add(game.engine, "Strionic Resonator", ref="copy-entry")
        again = self.add(game.engine, "Strionic Resonator", ref="copy-attack")
        self.add(game.engine, "Plains", ref="attack-mana-one")
        self.add(game.engine, "Plains", ref="attack-mana-two")
        self.enter(game, source, extra={"C": 6})
        self.target(game, "A", ["B"])
        QualifiedStackCopyNativeTests.activate_target(self, game, copier, game.state.stack[-1].ref)
        QualifiedStackCopyNativeTests.choose_targets(self, game, ["C"])
        self.assertIsNone(self.resolve(game))
        link = self.link(game, source)
        self.assertEqual({first.ref, second.ref}, self.linked_refs(game, link))
        self.attack(game, [(source, "D")])
        QualifiedStackCopyNativeTests.activate_target(self, game, again, game.state.stack[-1].ref)
        self.attack_choice(game, [first, second])
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "card": second.ref})
        self.assertEqual({first.ref}, self.linked_refs(game, link))
        self.assertIsNone(self.resolve(game))
        self.assertEqual({first.ref, second.ref}, {card.ref for card in link.current(game.state)})
        self.assertFalse(self.linked_refs(game, link))
        self.replay(game, load=True)

        for before_attack in (True, False):
            with self.subTest(before_attack=before_attack):
                game, source = self.scene(70172051 + int(before_attack))
                left = self.add(game.engine, "Grizzly Bears", zone="graveyard", seat="C")
                right = self.add(game.engine, "Ornithopter", zone="graveyard", seat="C")
                steal = self.add(game.engine, "Act of Treason", seat="B", zone="hand")
                self.add(game.engine, "Vedalken Orrery", seat="B")
                for i in range(3):
                    self.add(game.engine, "Mountain", seat="B", ref=f"red-{i}")
                self.exile(game, source, "C")
                link = self.link(game, source)
                if before_attack:
                    self.until(game, lambda g: g.state.active_player == "B" and g.state.phase == "precombat_main")
                    self.cast_for(game, "B", steal, [source.ref])
                    self.assertIsNone(self.resolve(game))
                    self.until(game, lambda g: g.state.pending_decision.kind == "combat.attackers")
                    scenario.accepted_action(self, game.act, "pilot:B",
                                             {"action_id": "attack", "attackers": {source.ref: "D"}})
                else:
                    self.attack(game, [(source, "D")])
                    self.cast_for(game, "B", steal, [source.ref])
                    self.resolve_top(game)
                actor = "B" if before_attack else "A"
                self.assertEqual("B", game.state.cards[source.object_id].controller)
                self.assertEqual(link, self.link(game, source))
                self.attack_choice(game, [left, right], actor=actor)
                self.choose(game, left, actor=actor)
                moved = game.state.cards[left.object_id]
                self.assertEqual(("battlefield", actor, "C", 1),
                                 (moved.zone, moved.controller, moved.owner, moved.counters.get("+1/+1")))
                self.assertEqual("exile", game.state.cards[right.object_id].zone)
                self.replay(game, load=True)

    def test_assessor_entry_characteristics(self):
        for scales in (False, True):
            with self.subTest(scales=scales):
                game, source = self.scene(70172060 + int(scales))
                land = self.add(game.engine, "Dryad Arbor", zone="graveyard", seat="B")
                bounce = self.add(game.engine, "Unsummon", zone="hand", seat="B")
                self.add(game.engine, "Island", seat="B", ref="blue-payment")
                if scales:
                    self.add(game.engine, "Hardened Scales")
                self.exile(game, source)
                link = self.link(game, source)
                self.attack(game, [(source, "D")])
                self.assertIsNone(self.resolve(game))
                moved = game.state.cards[land.object_id]
                self.assertEqual((moved,), link.current(game.state))
                self.assertEqual(("A", "B", 2 if scales else 1),
                                 (moved.controller, moved.owner, moved.counters.get("+1/+1")))
                data = game.engine._effective_card_data(moved)
                types, subtypes, _ = game.engine._type_parts(data["type_line"])
                self.assertEqual({"artifact", "land", "creature"}, types)
                self.assertEqual({"forest", "borg"}, subtypes)
                self.assertEqual({"G"}, set(data["colors"]))
                self.assertIn("haste", game.engine._combat_keywords(moved))
                self.priority(game, "A")
                offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                mana = next(row for row in offers if row["id"].startswith(f"activate:{moved.ref}:"))
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": mana["id"], "pay": "auto"})
                self.assertEqual(1, game.state.players["A"].mana_pool["G"])
                self.cast_for(game, "B", bounce, [moved.ref])
                self.assertIsNone(self.resolve(game))
                departed = game.state.cards[land.object_id]
                self.assertEqual("hand", departed.zone)
                self.assertFalse(link.current(game.state))
                self.assertFalse(departed.counters)
                printed = game.engine._effective_card_data(departed)
                self.assertEqual(({"land", "creature"}, {"forest", "dryad"}),
                                 game.engine._type_parts(printed["type_line"])[:2])
                self.replay(game, load=True)
