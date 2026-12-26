"""Independent reveal-until prefix and existing partition-owner contracts."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
from copy import deepcopy
from types import SimpleNamespace
from pathlib import Path
import tempfile
import unittest

from quorune.compiler.reveal_until_library_selection_templates import reveal_until_library_selection_effect_template as compile_selection
from quorune.object_predicate import ObjectQuerySpec
from quorune.object_query import ObjectQueryResult
from quorune.reveal_until_library_selection_model import (
    fixed_selection_after_reveal_until,validate_reveal_until_selection,
    reveal_until_selection_payload_dependencies,
)
from quorune.semantic_choices.reveal_until_library_selection import RevealUntilLibrarySelectionHandler
from native_database_fixture import native_database_teardown


def query_rows(kinds):
    rows = [ObjectQueryResult(object_id='scan:'+str(i),logical_object_id='scan:'+str(i)+'@0',
        ref='PREFIX_'+str(i),printed_name='Fixture',owner='A',controller='A',zone='library',
        types=tuple(types),supertypes=tuple(supertypes)) for i,(types,supertypes) in enumerate(kinds)]
    class Query:
        active_seats = ('A','B','C','D')
        def __init__(self):self.inspected=[]
        def library_refs(self,seat,*,top_first):
            if seat!='A' or top_first is not True:raise AssertionError('Wrong library scan')
            return tuple(row.ref for row in rows)
        def object(self,ref,*,zones):
            if zones!=('library',):raise AssertionError('Wrong source zone')
            self.inspected.append(ref)
            return next(row for row in rows if row.ref==ref)
    return Query(),rows


class RevealUntilSelectionOwnerTests(unittest.TestCase):
    def effect(self, *, count=1, kind='land', selection='matching'):
        predicates = [ObjectQuerySpec(zones=('library',),types_any=(kind,)).to_dict()]
        return {'op':'reveal_until_library_selection','schema_version':1,'player':'A',
            'stop_count':count,'predicate_groups':[predicates],'selection':selection,
            'selected_destination':'hand','entry_tapped':False,
            'remainder_destination':'graveyard','remainder_order':'chosen'}

    def test_prefix_stops_at_the_required_match_and_does_not_read_later_cards(self):
        query,rows = query_rows([(('creature',),()),(('land',),()),(('land',),()),(('sorcery',),())])
        original = self.effect(count=2);before = deepcopy(original)
        fixed = fixed_selection_after_reveal_until(original,query)
        self.assertEqual(before,original)
        self.assertEqual([row.ref for row in rows[:3]],query.inspected)
        self.assertEqual(3,fixed['look_count'])
        self.assertEqual('all_matching',fixed['selection_policy'])
        self.assertEqual((0,3),(fixed['minimum'],fixed['maximum']))
        self.assertTrue(fixed['public_reveal'])
        fixed['predicate_groups'].clear()
        self.assertEqual(before,original)

    def test_short_no_match_and_empty_libraries_preserve_as_much_as_possible(self):
        for kinds,expected in (([],0),([(('creature',),())],1),
                ([(('creature',),()),(('land',),())],2)):
            with self.subTest(kinds=kinds):
                query,rows = query_rows(kinds)
                fixed = fixed_selection_after_reveal_until(self.effect(count=3),query)
                self.assertEqual([row.ref for row in rows],query.inspected)
                if expected:self.assertEqual(expected,fixed['look_count'])
                else:self.assertIsNone(fixed)
        query,rows = query_rows([(('land',),()),(('land',),())])
        fixed = fixed_selection_after_reveal_until(self.effect(kind='creature',selection='all_revealed'),query)
        self.assertEqual('fixed_any',fixed['selection_policy'])
        self.assertEqual((2,2),(fixed['minimum'],fixed['maximum']))
        self.assertEqual([],fixed['predicate_groups'])

    def test_compiler_preserves_stop_kind_count_result_and_tapped_entry(self):
        cases = (
            ('Reveal cards from the top of your library until you reveal a nonland card, then put all cards revealed this way into your hand.',1,'all_revealed','hand',False,'graveyard'),
            ('Reveal cards from the top of your library until you reveal three nonland cards. Put the nonland cards revealed this way into your hand, then put the rest of the revealed cards on the bottom of your library in any order.',3,'matching','hand',False,'library_bottom'),
            ('Reveal cards from the top of your library until you reveal a basic land card. Put that card into your hand and all other cards revealed this way into your graveyard.',1,'matching','hand',False,'graveyard'),
            ('Reveal cards from the top of your library until you reveal a land card. Put that card onto the battlefield tapped and the rest on the bottom of your library in a random order.',1,'matching','battlefield',True,'library_bottom'),
            ('Reveal cards from the top of your library until you reveal a nonlegendary creature card. Put that card onto the battlefield and the rest on the bottom of your library in a random order.',1,'matching','battlefield',False,'library_bottom'),
        )
        for text,count,selection,destination,tapped,remainder in cases:
            with self.subTest(text=text):
                result = compile_selection(text)
                self.assertIsNotNone(result)
                effect = result[1][0]
                self.assertEqual((count,selection,destination,tapped,remainder),
                    (effect['stop_count'],effect['selection'],effect['selected_destination'],effect['entry_tapped'],effect['remainder_destination']))
                required = reveal_until_selection_payload_dependencies(effect)
                self.assertIn('library.select.reveal_until_controller',required)
                self.assertEqual(destination=='battlefield','library.select.battlefield_controller' in required)
                self.assertEqual(tapped,'zone.entry.tapped_state' in required)
        nonlegendary = compile_selection(cases[-1][0])[1][0]
        predicate = ObjectQuerySpec.from_dict(nonlegendary['predicate_groups'][0][0])
        self.assertEqual(('legendary',),predicate.excluded_supertypes)

    def test_unknown_counts_players_predicates_and_companion_results_fail_closed(self):
        for change in ({'stop_count':True},{'stop_count':0},{'stop_count':-1},{'stop_count':{}},
                {'player':' A'},{'schema_version':True},{'predicate_groups':[]},
                {'selected_destination':'exile'},{'entry_tapped':True},{'extra':0}):
            with self.subTest(change=change),self.assertRaises((TypeError,ValueError)):
                validate_reveal_until_selection({**self.effect(),**change})
        base = 'Reveal cards from the top of your library until you reveal a land card. Put that card into your hand and the rest on the bottom of your library in a random order.'
        for text in (base.replace('your library',"target player's library"),
                base.replace('a land card','X land cards'),base.replace('a land card','a card with the chosen name'),
                base.replace('a land card','a land card with mana value 2 or less'),
                base+' Draw a card.',base.replace('into your hand','into exile'),
                base.replace('a land card','two land cards')):
            with self.subTest(text=text):self.assertIsNone(compile_selection(text))

    def test_bridge_requires_live_controller_and_never_accepts_a_submitted_scan(self):
        query,rows = query_rows([(('creature',),()),(('land',),()),(('creature',),())])
        handler = RevealUntilLibrarySelectionHandler()
        context = SimpleNamespace(actor='A',stack_controller='A',query=query)
        prepared = handler.prepare(self.effect(),context)
        self.assertIsNone(prepared.request)
        self.assertEqual((),prepared.preparation_intents)
        self.assertEqual(2,prepared.auto_continue.prepend_effects[0]['look_count'])
        self.assertEqual([rows[0].ref,rows[1].ref],query.inspected)
        with self.assertRaises(ValueError):handler.complete(None,{'stop_count':1},query)
        context.stack_label = 'Public prefix hand result'
        context.stack_ref = 'STACK_REVEAL_UNTIL'
        all_revealed = handler.prepare(self.effect(selection='all_revealed'),context)
        self.assertEqual((),all_revealed.auto_continue.prepend_effects)
        self.assertEqual(2,len(all_revealed.preparation_intents))
        self.assertEqual((rows[0].ref,rows[1].ref),all_revealed.preparation_intents[1].arrangement.selected_refs)
        for actor,controller in (('B','A'),('A','B'),('E','E')):
            with self.subTest(actor=actor),self.assertRaises(ValueError):
                handler.prepare(self.effect(),SimpleNamespace(actor=actor,stack_controller=controller,query=query))

    def test_verified_dependency_and_compiler_withdrawal_preserves_unrelated_draw(self):
        import json
        from dataclasses import replace
        from unittest.mock import patch
        from common import ROOT
        from test_qualified_zone_event_queries import query_record
        from quorune.oracle_ir import compile_oracle_card
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        source = replace(query_record('Reveal cards from the top of your library until you reveal a nonland card, '
            'then put all cards revealed this way into your hand.'),type_line='Sorcery',power=None,toughness=None)
        control = replace(source,oracle_text='Draw a card.')
        registry = load_default_capability_registry()
        self.assertEqual('exact',compile_oracle_card(source,capability_registry=registry,
            capability_profile='commander_review').status)
        activated = replace(source,type_line='Creature — Human',power='1',toughness='1',
            oracle_text='{G}, {T}: '+source.oracle_text)
        activated_ir = compile_oracle_card(activated,capability_registry=registry,capability_profile='commander_review')
        self.assertEqual('exact',activated_ir.status,activated_ir.material_residuals)
        self.assertIn('library.select.reveal_until_controller',activated_ir.faces[0].nodes[0].capability_dependencies)
        declarations = read_evidence_document(ROOT/'platform/capability-evidence-declarations.json')
        discovered = set(discover_tests(ROOT).values())
        baseline = read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        for dependency in ('library.select.reveal_until_controller','library.select.fixed_controller'):
            raw = deepcopy(baseline)
            next(row for row in raw['capabilities'] if row['id']==dependency).update(
                status='blocked',blockers=['Focused reveal-until authority withdrawal'])
            blocked = build_verified_capability_registry(raw, declaration_source=declarations, discovered_test_ids=discovered)
            self.assertNotEqual('exact',compile_oracle_card(source,capability_registry=blocked,
                capability_profile='commander_review').status)
            self.assertEqual('exact',compile_oracle_card(control,capability_registry=blocked,
                capability_profile='commander_review').status)
        with patch('quorune.compiler.reveal_until_library_selection_templates.reveal_until_library_selection_effect_template',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(source,capability_registry=registry,
                capability_profile='commander_review').status)
        from quorune.card_programs.runtime_requirements import program_dynamic_runtime_requirements
        from quorune.semantics import SemanticProgram
        effect = self.effect();effect['player'] = '$controller'
        program = SemanticProgram(key='fixture:reveal-until',label='Revealed prefix',effects=[effect],coverage=[])
        required,blockers = program_dynamic_runtime_requirements(program)
        self.assertIn('library.select.reveal_until_controller',required)
        self.assertIn('library.select.fixed_controller',required)
        self.assertFalse(blockers)
        program.effects = [{**effect,'stop_count':True}]
        _required,blockers = program_dynamic_runtime_requirements(program)
        self.assertTrue(blockers)


class RevealUntilSelectionNativeTests(unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition,DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name)/'reveal-until.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/reveal-until-library-selection-cards.json'],path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Reveal until',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    tearDownClass = native_database_teardown()

    def prepare(self, name, library, *, zone='hand', seed=648001):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.turn_step_owner import TURN_STEPS
        session = H.session(self,seed)
        engine = session.engine
        for oid in tuple(session.state.players['A'].zones['library']):
            engine.move_card(oid,'exile',reason='Prepare reveal-until prefix')
        cards = [H.add(self,engine,title,zone='library',ref='REVEAL_UNTIL_CARD_'+str(i))
            for i,title in enumerate(library)]
        source = H.add(self,engine,name,zone=zone,ref='REVEAL_UNTIL_SOURCE')
        program = compile_best_available_card_program(self.db,self.db.by_oracle_id(source.oracle_id),
            semantic_registry=engine.semantics,capability_registry=self.registry,capability_profile='commander_review')
        binding = bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'],binding['blockers'])
        self.assertEqual('capability_closed',binding['trust_basis'])
        engine.state.phase_index = TURN_STEPS.index(('precombat_main','main'))
        offer = H.ready(self,session,source,{'U':5,'G':5,'C':8,'B':1})
        H.checkpoint(self,session)
        return session,cards,source,offer

    def act(self, session, offer):
        from quorune.record import authoritative_state_hash
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:B',{'action_id':offer['id'],'pay':'auto'}).ok)
        self.assertEqual(before,authoritative_state_hash(session.state))
        result = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':offer['id'],'pay':'auto'})

    def _concede_during_ordinary_priority(self, game, seat):
        principal = 'pilot:' + seat
        for _ in range(len(game.engine.active_seats)):
            actors = game.pending_principals()
            if principal in actors:
                result = game.act(principal, {'action_id': 'concede', 'choices': {'confirm_concede': True}})
                self.assertTrue(result.ok, result.summary)
                return
            self.assertEqual('priority', game.state.pending_decision.kind)
            result = scenario.accepted_action(self, game.act, actors[0], {'action_id': 'pass'})
        self.fail('Ordinary priority never reached the departing player')

    def test_open_the_way_native_cast_cap_and_committed_x_survive_a_player_leaving(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.record import authoritative_state_hash

        main_library = ["Generic Bound Growth", "Generic Bound Plains", "Generic Bound Body",
                        "Generic Bound Plains", "Generic Bound Plains", "Generic Bound Growth", "Generic Bound Plains"]
        for departure_before_cast in (False, True):
            with self.subTest(departure_before_cast=departure_before_cast):
                game, cards, source, offer = self.prepare("Open the Way", main_library, seed=648030 + departure_before_cast)
                maximum = 4
                if departure_before_cast:
                    self._concede_during_ordinary_priority(game, "D")
                    maximum -= 1
                    actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    offer = next(row for row in actions if row.get("card") == source.ref)
                self.assertEqual(maximum, offer["cost_options"][0]["choice_schema"]["x"]["maximum"])
                before = authoritative_state_hash(game.state)
                for seat, amount in (("A", maximum + 1), ("A", True), ("A", -1), ("B", maximum)):
                    refused = game.act("pilot:"+seat, {"action_id": offer["id"], "x": amount, "pay": "auto"})
                    self.assertFalse(refused.ok, refused.summary)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                accepted = game.act("pilot:A", {"action_id": offer["id"], "x": maximum, "pay": "auto"})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual(maximum, game.state.stack[-1].x_value)
                if not departure_before_cast:
                    self._concede_during_ordinary_priority(game, "D")
                self.assertEqual(["A", "B", "C"], game.engine.active_seats)
                game = H.replay(self, game, load=True)
                self.assertEqual(maximum, game.state.stack[-1].x_value)
                shuffle_count = game.state.players["A"].stats.get("shuffle_count", 0)
                event_count = len(game.state.events)
                untouched_count = 3 if maximum == 3 else 1
                visibility = {card.object_id: (list(card.known_to), list(card.revealed_to))
                              for card in (game.state.cards[row.object_id] for row in cards[:untouched_count])}
                self.assertIsNone(H.resolve(self, game))
                looked, = (event for event in game.state.events[event_count:] if event.code == "library.look")
                self.assertEqual(len(cards) - untouched_count, looked.details["count"])
                self.assertEqual({card.object_id for card in cards[untouched_count:]}, set(looked.changed_objects))
                for object_id, expected in visibility.items():
                    live = game.state.cards[object_id]
                    self.assertEqual(expected, (live.known_to, live.revealed_to))
                selected = (3, 4, 6) if maximum == 3 else (1, 3, 4, 6)
                lands = [game.state.cards[cards[i].object_id] for i in selected]
                self.assertTrue(all(card.zone == "battlefield" and card.tapped for card in lands))
                library = game.state.players["A"].zones["library"]
                if maximum == 3:
                    self.assertEqual([cards[i].object_id for i in (5, 0, 1, 2)], library)
                else:
                    self.assertEqual(cards[0].object_id, library[-1])
                    self.assertEqual({cards[i].object_id for i in (2, 5)}, set(library[:2]))
                for seat in "BC":
                    public = game.packet("pilot:"+seat, full=True)["state"]["players"]["A"]
                    self.assertFalse(public.get("known_top"))
                self.assertEqual(shuffle_count, game.state.players["A"].stats.get("shuffle_count", 0))
                H.replay(self, game, load=True)

    def test_open_the_way_zero_and_short_library_use_the_native_partition_and_replay(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        for amount in (0, 4):
            with self.subTest(amount=amount):
                game, cards, source, offer = self.prepare("Open the Way",
                    ["Generic Bound Body", "Generic Bound Plains", "Generic Bound Growth"], seed=648040 + amount)
                prior = list(game.state.players["A"].zones["library"])
                accepted = game.act("pilot:A", {"action_id": offer["id"], "x": amount, "pay": "auto"})
                self.assertTrue(accepted.ok, accepted.summary)
                event_count = len(game.state.events)
                self.assertIsNone(H.resolve(self, game))
                library = game.state.players["A"].zones["library"]
                if amount == 0:
                    self.assertEqual(prior, library)
                    self.assertFalse(any(event.code.startswith("library.") for event in game.state.events[event_count:]))
                else:
                    self.assertEqual({cards[0].object_id, cards[2].object_id}, set(library))
                    land = game.state.cards[cards[1].object_id]
                    self.assertEqual(("battlefield", True), (land.zone, land.tapped))
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.assertTrue(game.state.players["A"].in_game)
                H.replay(self, game, load=True)

    def test_open_the_way_requires_a_whole_spell_and_the_announced_x_tapped_land_partition(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.reveal_until_library_selection_model import player_capped_land_reveal_effect

        game, _, source, _ = self.prepare("Open the Way", [], seed=648050)
        program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertEqual((player_capped_land_reveal_effect(),), tuple(program.effects))
        for delta in ({"stop_count": 4}, {"stop_count": "$controller"}, {"entry_tapped": False},
                      {"remainder_order": "chosen"}, {"schema_version": 3.0}):
            changed = replace(program, effects=({**program.effects[0], **delta},))
            self.assertFalse(bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                          profile="commander_review")["strict"])
        self.assertFalse(bind_semantic_program_runtime(replace(program, active_zone="battlefield", event="activate"),
            capability_registry=self.registry, profile="commander_review")["strict"])
        record = self.db.lookup("Open the Way", fuzzy=False)
        with patch("quorune.compiler.player_capped_land_reveal.player_capped_land_reveal_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=self.registry).status)

    def test_original_treasure_hunt_stops_at_nonland_and_moves_whole_no_match_prefix(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        for names,selected_count in ((['Generic Bound Growth','Generic Bound Body','Generic Bound Plains','Generic Bound Plains'],3),
                (['Generic Bound Plains','Generic Bound Plains'],2)):
            with self.subTest(names=names):
                session,cards,source,offer = self.prepare('Treasure Hunt',names)
                self.act(session,offer)
                self.assertIsNone(H.resolve(self,session))
                selected = cards[-selected_count:]
                for card in selected:
                    self.assertEqual('hand',session.state.cards[card.object_id].zone)
                    self.assertEqual(list('ABCD'),session.state.cards[card.object_id].known_to)
                self.assertEqual([card.object_id for card in cards[:-selected_count]],session.state.players['A'].zones['library'])
                self.assertTrue(session.state.players['A'].in_game)
                H.replay(self,session,load=True)

    def test_original_fathom_trawl_short_prefix_keeps_matching_cards_and_private_bottom_order(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.record import authoritative_state_hash
        session,cards,source,offer = self.prepare('Fathom Trawl',
            ['Generic Bound Plains','Generic Bound Growth','Generic Bound Plains','Generic Bound Body'])
        self.act(session,offer)
        self.assertEqual('semantic.choice',H.resolve(self,session).kind)
        for seat in 'ABCD':
            packet = session.packet('pilot:'+seat,full=True)['state']['players']['A']
            self.assertEqual(4,len(packet['known_top']))
        session = H.replay(self,session,load=True)
        selected = [cards[1].ref,cards[3].ref]
        bottom = [cards[2].ref,cards[0].ref]
        before = authoritative_state_hash(session.state)
        for principal,hand in (('pilot:C',selected),('pilot:A',[cards[0].ref,cards[3].ref])):
            self.assertFalse(session.act(principal,{'action_id':'choose','cards':{'hand':hand,'bottom':bottom}}).ok)
            self.assertEqual(before,authoritative_state_hash(session.state))
        self.assertTrue(session.act('pilot:A',{'action_id':'choose','cards':{'hand':selected,'bottom':bottom}}).ok)
        self.assertIsNone(H.resolve(self,session))
        for card in (cards[1],cards[3]):self.assertEqual('hand',session.state.cards[card.object_id].zone)
        owner = session.packet('pilot:A',full=True)['state']['players']['A']['known_top']
        self.assertEqual(list(reversed(bottom)),[row['id'] for row in owner])
        for seat in 'BCD':self.assertFalse(session.packet('pilot:'+seat,full=True)['state']['players']['A'].get('known_top'))
        H.replay(self,session,load=True)

    def test_original_clifftop_lookout_puts_stop_land_in_tapped_and_no_match_is_not_a_shuffle(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        for names in (['Generic Bound Plains','Generic Bound Growth','Generic Bound Body'],
                ['Generic Bound Growth','Generic Bound Body','Generic Bound Growth']):
            with self.subTest(names=names):
                session,cards,source,offer = self.prepare('Clifftop Lookout',names)
                before = session.state.players['A'].stats.get('shuffle_count',0)
                self.act(session,offer)
                self.assertIsNone(H.resolve(self,session))
                self.assertEqual('battlefield',session.state.cards[source.object_id].zone)
                has_land = names[0]=='Generic Bound Plains'
                if has_land:
                    land = session.state.cards[cards[0].object_id]
                    self.assertEqual('battlefield',land.zone)
                    self.assertTrue(land.tapped)
                remainder = cards[1:] if has_land else cards
                for card in remainder:
                    live = session.state.cards[card.object_id]
                    self.assertEqual('library',live.zone)
                    self.assertEqual([],live.known_to)
                    self.assertEqual([],live.revealed_to)
                self.assertEqual(before,session.state.players['A'].stats.get('shuffle_count',0))
                for seat in 'ABCD':self.assertFalse(session.packet('pilot:'+seat,full=True)['state']['players']['A'].get('known_top'))
                H.replay(self,session,load=True)

    def test_original_hermit_druid_activates_through_real_cost_and_keeps_basic_land_only(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        session,cards,source,offer = self.prepare('Hermit Druid',
            ['Generic Bound Plains','Generic Bound Body','Generic Bound Growth'],zone='battlefield')
        self.act(session,offer)
        self.assertEqual('semantic.choice',H.resolve(self,session).kind)
        session = H.replay(self,session,load=True)
        self.assertTrue(session.act('pilot:A',{'action_id':'choose',
            'cards':{'hand':[cards[0].ref],'graveyard':[cards[1].ref,cards[2].ref]}}).ok)
        self.assertIsNone(H.resolve(self,session))
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.assertEqual('hand',session.state.cards[cards[0].object_id].zone)
        for card in cards[1:]:self.assertEqual('graveyard',session.state.cards[card.object_id].zone)
        self.assertEqual([],session.state.players['A'].zones['library'])
        H.replay(self,session,load=True)

    def _cast_and_name(self, names, chosen, *, seed, inspect_order=False):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.record import authoritative_state_hash
        import json

        session, cards, source, offer = self.prepare("Demonic Consultation", list(reversed(names)), seed=seed)
        cards.reverse()
        self.act(session, offer)
        self.assertEqual("semantic.choice", H.resolve(self, session).kind)
        self.assertEqual(["pilot:A"], session.pending_principals())
        before = authoritative_state_hash(session.state)
        original_library = list(session.state.players["A"].zones["library"])
        for principal, name in (("pilot:B", chosen), ("pilot:A", "Unknown Bog Creature ZZZ")):
            rejected = session.act(principal, {"action_id": "choose", "card_name": name})
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        for seat in "BCD":
            packet = session.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            for card in cards:
                self.assertNotIn(card.ref, json.dumps(packet))
        self.assertEqual(original_library, session.state.players["A"].zones["library"])
        session = H.replay(self, session, load=True)
        start = len(session.state.events)
        if inspect_order:
            from unittest.mock import patch

            move = session.engine.move_objects_simultaneously_intent
            reveal = session.engine.reveal_library_cards_intent
            observed = []

            def observe_move(intent, *args, **kwargs):
                observed.append(("exile", intent.object_refs, session.state.cards[cards[7].object_id].zone))
                return move(intent, *args, **kwargs)

            def observe_reveal(intent, *args, **kwargs):
                observed.append(("reveal", intent.refs_top_first,
                                 tuple(session.state.cards[card.object_id].zone for card in cards[:6])))
                return reveal(intent, *args, **kwargs)

            with (patch.object(session.engine, "move_objects_simultaneously_intent", side_effect=observe_move),
                  patch.object(session.engine, "reveal_library_cards_intent", side_effect=observe_reveal)):
                answer = session.act("pilot:A", {"action_id": "choose", "card_name": chosen})
            self.assertEqual([
                ("exile", tuple(card.ref for card in cards[:6]), "library"),
                ("reveal", tuple(card.ref for card in cards[6:8]), ("exile",) * 6),
                ("exile", (cards[6].ref,), "hand"),
            ], observed)
        else:
            answer = session.act("pilot:A", {"action_id": "choose", "card_name": chosen})
        self.assertTrue(answer.ok, answer.summary)
        self.assertIsNone(H.resolve(self, session))
        return session, cards, session.state.events[start:]

    def test_demonic_consultation_names_on_resolution_and_reveals_exact_prefix(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        import json

        session, cards, events = self._cast_and_name(
            ["Forest"] * 6 + ["Forest", "Treasure Hunt", "Forest"], "tREaSure HuNT", seed=648091, inspect_order=True,
        )
        chosen, = (event for event in events if event.code == "card.name.chosen")
        self.assertEqual("Treasure Hunt", chosen.details["card_name"])
        reveal, = (event for event in events if event.code == "library.reveal")
        self.assertEqual([card.ref for card in cards[6:8]], [card["ref"] for card in reveal.details["cards"]])
        self.assertEqual(["exile"] * 7 + ["hand", "library"],
                         [session.state.cards[card.object_id].zone for card in cards])
        self.assertEqual(list("ABCD"), session.state.cards[cards[7].object_id].known_to)
        for seat in "BCD":
            packet = json.dumps(session.packet("pilot:" + seat, full=True))
            for card in cards[:8]:
                self.assertIn(card.ref, packet)
            self.assertNotIn(cards[-1].ref, packet)
        H.replay(self, session, load=True)

    def test_demonic_consultation_miss_and_short_library_exile_every_available_card(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        for i, names in enumerate((
            ["Treasure Hunt"] + ["Forest"] * 8,
            ["Forest"] * 9,
            ["Forest"] * 3,
            [],
        )):
            with self.subTest(names=names):
                session, cards, events = self._cast_and_name(names, "Treasure Hunt", seed=648092 + i)
                self.assertEqual([], session.state.players["A"].zones["library"])
                self.assertTrue(session.state.players["A"].in_game)
                self.assertEqual(["exile"] * len(cards),
                                 [session.state.cards[card.object_id].zone for card in cards])
                reveals = [event for event in events if event.code == "library.reveal"]
                self.assertEqual(int(len(cards) > 6), len(reveals))
                if reveals:
                    self.assertEqual([card.ref for card in cards[6:]],
                                     [row["ref"] for row in reveals[0].details["cards"]])
                H.replay(self, session, load=True)

class ChosenNameRevealCompilerTests(unittest.TestCase):

    def test_chosen_name_reveal_requires_the_complete_printed_procedure(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from test_qualified_zone_event_queries import query_record

        text = ("Choose a card name. Exile the top three cards of your library, "
                "then reveal cards from the top of your library until you reveal a card with the chosen name. "
                "Put that card into your hand and exile all other cards revealed this way.")

        def compile_text(value):
            return compile_oracle_card(replace(query_record(value), type_line="Instant"),
                                       capability_registry=load_default_capability_registry())

        def witness():
            ir = compile_text(text)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node = ir.faces[0].nodes[0]
            self.assertIsNone(node.target_schema)
            self.assertEqual(3, node.effects[0]["exile_count"])

        witness()
        with patch("quorune.compiler.reveal_until_library_selection_templates.chosen_name_reveal_template",
                   return_value=None):
            with self.assertRaises(AssertionError):
                witness()
        for altered in (
            text.replace("your library", "target player's library"),
            text.replace("three cards", "X cards"),
            text.replace("exile all other", "shuffle all other"),
            text.replace("your hand", "exile"),
            text + " Draw a card.",
        ):
            self.assertNotEqual("exact", compile_text(altered).status)


import json

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture


class OpponentLandPrefixNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        specs = [
            ("Canopy Auditor", "Creature — Human", "{3}", 3, "2", "4",
             "Whenever you cast a spell, each opponent reveals cards from the top of their library "
             "until they reveal a land card, then puts those cards into their graveyard."),
            ("Collect the Notes", "Instant", "{0}", 0, None, None, "You gain 1 life."),
            ("Uncovered Device", "Artifact", "{2}", 2, None, None, ""),
        ]
        data = {"schema_version": 1, "fixture_kind": "public_exact-list_card_data",
                "source": "Original opponents' reveal and arrival ordering fixtures", "rulings": [],
                "cards": [
            {"oracle_id": f"00000000-0000-4000-8000-{124500 + i:012d}", "name": name, "mana_cost": mana,
             "cmc": value, "type_line": type_line, "oracle_text": oracle_text, "colors": [], "color_identity": [],
             "power": power, "toughness": toughness, "layout": "normal", "keywords": [], "legalities": {"commander": "legal"}}
            for i, (name, type_line, mana, value, power, toughness, oracle_text) in enumerate(specs)]}
        fixture = folder / "opponents-land-prefix.json"
        fixture.write_text(json.dumps(data), encoding="utf-8")
        path = folder / "opponents-land-prefix.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original public prefix", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def _prefix_result(self):
        from quorune.record import authoritative_state_hash

        game = self.session(124500)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Canopy Auditor")
        spell = self.add(game.engine, "Collect the Notes", zone="hand")
        opponent_spell = self.add(game.engine, "Collect the Notes", seat="C", zone="hand", ref="opponent-collect-notes")
        for card in (source, spell, opponent_spell):
            self.assert_closed(game, card)
        for object_id in list(game.state.players["D"].zones["library"]):
            game.engine.move_card(object_id, "exile", log=False)
        groups = {}
        hidden = []
        for seat in ("B", "C"):
            hidden.append(self.add(game.engine, "Uncovered Device", seat=seat, zone="library", ref=f"later-{seat}"))
            land = self.add(game.engine, "Generic Bound Plains", seat=seat, zone="library", ref=f"stop-{seat}")
            first = self.add(game.engine, "Uncovered Device", seat=seat, zone="library", ref=f"before-{seat}")
            groups[seat] = (first, land)
        groups["D"] = (self.add(game.engine, "Uncovered Device", seat="D", zone="library", ref="no-land-D"),)
        scenario.prepare_checkpoint(self, game)
        self.cast_for(game, "C", opponent_spell)
        self.resolve_top(game)
        self.assertEqual(0, self.trigger_count(game, source))
        self.cast_for(game, "A", spell)
        self.assertEqual(1, self.trigger_count(game, source))
        before_publication = json.dumps(game.packet("spectator", full=True))
        self.assertTrue(all(row.ref not in before_publication for rows in groups.values() for row in rows))
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (decision.kind, decision.actors))
        public = json.dumps(game.packet("spectator", full=True))
        self.assertTrue(all(row.ref in public for rows in groups.values() for row in rows))
        self.assertTrue(all(row.ref not in public for row in hidden))
        self.assertTrue(all(game.state.cards[row.object_id].zone == "library" for rows in groups.values() for row in rows))
        for seat in ("B", "C"):
            self.assertEqual([seat], game.state.pending_decision.actors)
            desired = [row.ref for row in reversed(groups[seat])]
            command = {"action_id": "choose", "cards": desired}
            prior = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", command).ok)
            self.assertFalse(game.act("pilot:" + seat, {**command, "cards": desired[:1]}).ok)
            self.assertEqual(prior, authoritative_state_hash(game.state))
            game = self.replay(game, load=True)
            result = scenario.accepted_action(self, game.act, "pilot:" + seat, command)
        for seat, rows in groups.items():
            expected = [row.object_id for row in reversed(rows)]
            self.assertEqual(expected, game.state.players[seat].zones["graveyard"][-len(rows):])
        self.assertTrue(all(game.state.cards[row.object_id].zone == "library" for row in hidden))
        self.replay(game, load=True)

    def test_exact_public_prefix_including_land_uses_independent_owner_orders(self):
        self._prefix_result()

    def test_open_ended_prefix_mutation_breaks_the_original_private_boundary(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.opponent_land_prefix import CAPABILITY, native

        self._prefix_result()
        game = self.session(124502)
        source = self.add(game.engine, "Canopy Auditor")
        original, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        retained = tuple(cap for cap in original.capability_dependencies if cap != CAPABILITY)
        altered = replace(original, capability_dependencies=retained,
            capability_closure=self.registry.closure(retained, profile="commander_review").to_dict())
        self.assertFalse(bind_semantic_program_runtime(
            altered, capability_registry=self.registry, profile="commander_review")["strict"])
        with patch.object(native, "read_through_first_library_land", side_effect=lambda rows, predicate: list(rows)):
            with self.assertRaises(AssertionError):
                self._prefix_result()


from dataclasses import replace
from unittest.mock import patch

import test_cast_spell_suspend as suspension
from common import resolve_pinned_card_db
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.cast_spell_suspend import current_cast_suspended_exile
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject


class RevealUntilSuspensionTests(InheritedNativeFixture, unittest.TestCase):
    NAME = "Sibylline Soothsayer"
    OID = "70718e4a-c3c2-4fcd-96f8-98cd7fee257c"
    PROFILE = "commander_review"
    CAP = "trigger.enter.reveal_nonland_mana_value_three_suspend"
    REQUIRED = (
        CAP, "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
        "library.select.fixed_controller", "library.select.reveal_until_controller",
        "zone.change.destination_replacement", "counter.placement.quantity_replacement",
        "casting.lifecycle.fixed_zone_cast", "casting.permission.one_shot_exile_without_mana",
    )
    RESULT = {
        "op": "exile", "cast_spell_suspend_version": 6, "reveal_until": "nonland",
        "minimum_mana_value": 3, "with_time_counters": 3,
        "remainder": "library_bottom_random", "grant_suspend": "if_absent",
    }
    VIEWERS = ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator")

    @classmethod
    def setUpClass(cls):
        from fixture_db_support import attach_fixture_db_deck

        attach_fixture_db_deck(cls, resolve_pinned_card_db(), "Public reveal",
                               commander="Isamaru, Hound of Konda", land="Plains", land_count=30)

    tearDownClass = native_database_teardown(temporary_attribute=None)
    _assert_suspended = suspension.CastSpellSuspendTests._assert_suspended
    _replacement = suspension.CastSpellSuspendTests._replacement
    _next_upkeep = suspension.CastSpellSuspendTests._next_upkeep
    _check_external_counter_receipt = suspension.CastSpellSuspendTests._check_external_counter_receipt

    def _compile(self, card, registry):
        return compile_oracle_card(card, capability_registry=registry, capability_profile=self.PROFILE)

    def _bind(self, program):
        from quorune.card_programs.binding import bind_semantic_program_runtime

        return bind_semantic_program_runtime(program, capability_registry=self.registry, profile=self.PROFILE)

    def _catalog(self, db):
        from hashlib import sha256
        from quorune.card_programs.validation import program_source_is_current, rulings_source_hash
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight
        from test_controller_creature_keyword_absence import register_card

        card = db.lookup(self.NAME, fuzzy=False)
        self.assertEqual((self.OID, "{2}{R}", "Creature — Human Warlock", "3", "2"),
                         (card.oracle_id, card.mana_cost, card.type_line, card.power, card.toughness))
        self.assertEqual("afbb50499fc3a18f7a2afce2dd6609428358a631c830a582f046371ebe410de4",
                         sha256(card.oracle_text.encode()).hexdigest())
        self.assertEqual(13, len(db.rulings(card)))
        self.assertEqual("9356236124a4f8c05d92a89e98638721c9b59d92e817306b1861805168265182",
                         rulings_source_hash(db, card))
        ir = self._compile(card, self.registry)
        self.assertEqual(("exact", ()), (ir.status, ir.material_residuals))
        node, = ir.faces[0].nodes
        self.assertTrue(node.lowerable and node.exact)
        self.assertEqual("entry-reveal-nonland-mana-value-three-suspend-v1", node.template_id)
        self.assertEqual(card.oracle_text, card.oracle_text[node.span.start:node.span.end])
        admitted, semantics = register_card(db, self.registry, self.NAME)
        self.assertTrue(admitted["strict_capability_ready"], admitted)
        self.assertEqual("capability_closed", admitted["trust_basis"])
        program, = semantics.programs_for_oracle(self.OID)
        self.assertTrue(program_source_is_current(db, program))
        self.assertEqual(("trigger:front:n1", "permanent.enter.self", "battlefield", None, None),
                         (program.ability_id, program.event, program.active_zone,
                          program.target_schema, program.event_condition))
        self.assertTrue({"current_ability_fragment_required", "generated_oracle_ir"} <= set(program.coverage))
        self.assertEqual([self.RESULT], list(program.effects))
        self.assertTrue(set(self.REQUIRED) <= set(program.capability_dependencies))
        self.assertNotIn("casting.suspend.external_grant", program.capability_dependencies)
        self.assertTrue(self._bind(program)["strict"])
        row, = semantic_preflight(db, DeckDefinition("Reveal", [DeckEntry(self.NAME)], []))["cards"]
        self.assertEqual("fully_playable", row["status"], row)
        self.assertTrue(row["card_program_strict_capability_ready"])
        return card, program

    def test_suspendreveal_contract(self):
        from quorune.carddb import CardDatabase
        from quorune.compiler.p2_face_registry import discover_p2_face_handlers
        from scripts.build_test_database import build_fixture_database

        original, _ = self._catalog(self.db)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "reveal.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/p2-support-catalog.json"], path)
            with CardDatabase(path) as compact:
                other, _ = self._catalog(compact)
                for key in ("mana_value", "layout", "color_identity", "colors", "legalities", "keywords",
                            "released_at", "defense", "produced_mana", "loyalty", "faces"):
                    self.assertEqual(getattr(original, key), getattr(other, key), key)
        names = [name for handler in discover_p2_face_handlers() for name in handler.face_names]
        self.assertNotIn(self.NAME, names)
        self.assertEqual(len(names), len(set(names)))
        for name in ("Rory Williams", "The Eleventh Doctor", "Sinister Concierge"):
            self.assertIn(name, names)
            nodes = self._compile(self.db.lookup(name), self.registry).faces[0].nodes
            self.assertTrue(any("casting.suspend.external_grant" in n.capability_dependencies
                                and not n.exact and not n.lowerable for n in nodes))

    def test_suspendreveal_withdrawal(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        from test_controller_creature_keyword_absence import register_card

        card, program = self._catalog(self.db)
        self.assertTrue(self._compile(card, None).material_residuals)
        document = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        discovered = set(discover_tests(ROOT).values())
        for key in self.REQUIRED:
            with self.subTest(omitted=key):
                remaining = tuple(k for k in program.capability_dependencies if k != key)
                closure = self.registry.closure(remaining, profile=self.PROFILE)
                reduced = replace(program, capability_dependencies=remaining, capability_closure=closure.to_dict())
                denied = self._bind(reduced)
                self.assertFalse(denied["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + key, denied["blockers"])
                rows = deepcopy(document)
                next(row for row in rows["capabilities"] if row["id"] == key).update(
                    status="blocked", blockers=["Withheld reveal supplier"])
                registry = build_verified_capability_registry(
                    rows, declaration_source=declarations, discovered_test_ids=discovered,
                )
                failed = self._compile(card, registry)
                self.assertNotEqual("exact", failed.status)
                self.assertTrue(any(f"status:{key}:blocked" in b for r in failed.material_residuals
                                    for b in r.blockers))
                node, = failed.faces[0].nodes
                self.assertEqual(card.oracle_text, card.oracle_text[node.span.start:node.span.end])
                rejected, _ = register_card(self.db, registry, self.NAME)
                self.assertFalse(rejected["strict_capability_ready"])
                sibling, _ = register_card(self.db, registry, "Grizzly Bears")
                self.assertTrue(sibling["strict_capability_ready"])
        for changes in ({"event": "permanent.enter"}, {"event": "creature.attacks"}, {"active_zone": "hand"},
                        {"coverage": (*program.coverage, "one_or_more_event_batch")}):
            self.assertFalse(self._bind(replace(program, **changes))["strict"])
        for delta in ({"minimum_mana_value": 3.0}, {"with_time_counters": 2}, {"then_time_counters": 3},
                      {"grant_suspend": "always"}, {"remainder": "library_top"}, {"cast_spell_suspend_version": 5},
                      {"reveal_until": "creature"}, {"card": "$target.0"}):
            self.assertFalse(self._bind(replace(program, effects=({**self.RESULT, **delta},)))["strict"])
        for before, after in (("nonland", "creature"), ("3 or greater", "4 or greater"),
                              ("three time", "two time"), ("random order", "any order"),
                              ("this creature enters", "another creature enters"), ("gains suspend", "gains haste")):
            changed = replace(card, oracle_text=card.oracle_text.replace(before, after))
            self.assertNotEqual(card.oracle_text, changed.oracle_text)
            self.assertTrue(self._compile(changed, self.registry).material_residuals)
        with patch("quorune.compiler.reveal_until_library_selection_templates.reveal_suspension_entry_node",
                   return_value=None) as omitted:
            self.assertTrue(self._compile(card, self.registry).material_residuals)
            omitted.assert_called()
        self.assertTrue(self._bind(program)["strict"])
        self.assertEqual("exact", self._compile(card, self.registry).status)

    def _scene(self, seed, names, *, empty=False):
        game = self.session(seed)
        for seat in "ABCD":
            for oid in tuple(game.state.players[seat].zones["hand"]):
                game.engine.move_card(oid, "library", log=False)
        if empty:
            for oid in tuple(game.state.players["A"].zones["library"]):
                game.engine.move_card(oid, "graveyard", semantic_events=False, log=False)
        source = self.add(game.engine, self.NAME, zone="hand", ref="public-reveal-source")
        cards = [self.add(game.engine, name, zone="library", ref=f"reveal-row-{i}")
                 for i, name in reversed(tuple(enumerate(names)))]
        for card in cards:
            card.known_to = []
            card.revealed_to = []
        self.assert_closed(game, source)
        return game, source, list(reversed(cards))

    def _enter(self, game, source, *, cost=2):
        scenario.prepare_checkpoint(self, game, mana={"C": cost, "R": 1})
        command = {"action_id": self.action(game, "A", source)["id"], "pay": "auto"}
        reject(self, game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.resolve_top(game)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        item, = game.state.stack
        self.assertEqual((source.object_id, "A", "permanent.enter", source.ref),
                         (item.source_object_id, item.controller, item.context["event"], item.context["card"]))
        self.assertFalse(item.targets)
        return item

    def test_suspendreveal_entry(self):
        game, source, (target,) = self._scene(440387101, ("Hill Giant",))
        stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        entry = self._enter(game, source)
        self.cast_for(game, "B", stifle, [entry.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("library", game.state.cards[target.object_id].zone)
        self.assertFalse(any(e.code == "library.reveal" for e in game.state.events))
        self.replay(game, load=True)

        game, source, (target,) = self._scene(440387102, ("Hill Giant",))
        kill = self.add(game.engine, "Murder", seat="B", zone="hand")
        for n in range(3):
            self.add(game.engine, "Swamp", seat="B", ref=f"black-{n}")
        self._enter(game, source)
        self.cast_for(game, "B", kill, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self._assert_suspended(game, target, count=3)
        self.replay(game, load=True)

        game, source, (target,) = self._scene(440387103, ("Murder",))
        other = self.add(game.engine, "Grizzly Bears", zone="hand")
        game.engine.move_card(source.object_id, "battlefield", semantic_events=True, reason="Noncast entry")
        suspension.CastSpellSuspendTests.place_trigger_batch(self, game)
        self.assertEqual(1, self.trigger_count(game, source))
        game.engine.change_control(source.object_id, "B", reason="Control change after entry")
        game.engine.move_card(other.object_id, "battlefield", semantic_events=True, reason="Other entry")
        self.assertFalse(game.state.pending_trigger_batches)
        self.assertEqual("A", game.state.stack[-1].controller)
        self.checkpoint(game)
        self.assertIsNone(self.resolve(game))
        self._assert_suspended(game, target, count=3)
        self.replay(game, load=True)

    def _revealed_refs(self, game):
        return [[card["ref"] for card in event.details["cards"]]
                for event in game.state.events if event.code == "library.reveal"]

    def test_suspendreveal_prefix(self):
        from quorune import characteristic_evaluation_host
        from quorune.semantic_choices.reveal_until_library_selection import prepare_revealed_suspension

        for n, (names, count) in enumerate((
            (("Murder", "Hill Giant"), 1),
            (("Island", "Grizzly Bears", "Blaze", "Murder", "Forest"), 4),
            (("Sol Ring", "Hill Giant", "Mountain"), 2),
            (("Wear // Tear", "Plains"), 1),
            (("Bala Ged Recovery // Bala Ged Sanctuary", "Swamp"), 1),
        )):
            with self.subTest(names=names):
                game, source, cards = self._scene(440387110 + n, names, empty=True)
                item = self._enter(game, source)
                expected = [card.ref for card in cards[:count]]
                suffix = cards[count:]
                untouched = [(card.object_id, card.logical_object_id) for card in suffix]
                read = characteristic_evaluation_host.read_library_choice_facts
                inspected = []

                def facts(host, card, fields):
                    inspected.append(card.ref)
                    self.assertIn(card.ref, expected)
                    return read(host, card, fields)

                with patch.object(characteristic_evaluation_host, "read_library_choice_facts", side_effect=facts):
                    selection = prepare_revealed_suspension(game.engine, item)
                self.assertEqual(expected, inspected)
                self.assertEqual(expected[-1], selection.stopping_card.ref)
                self.assertFalse(self._revealed_refs(game))
                self.assertIsNone(self.resolve(game))
                self.assertEqual([expected], self._revealed_refs(game))
                self.assertEqual([cards[count - 1].object_id], game.state.players["A"].zones["exile"])
                self._assert_suspended(game, cards[count - 1], count=3)
                self.assertEqual(untouched, [(card.object_id, game.state.cards[card.object_id].logical_object_id)
                                            for card in suffix])
                for principal in self.VIEWERS:
                    packet = json.dumps(game.packet(principal, full=True))
                    for card in suffix:
                        self.assertNotIn(card.ref, packet)
                self.replay(game, load=True)

    def test_suspendreveal_arrival(self):
        from quorune.semantic_runtime import zone_replacements

        game, source, (land, card) = self._scene(440387120, ("Forest", "Rift Bolt"))
        self._enter(game, source)
        before = card.logical_object_id
        observed = []
        dispatch = game.engine._dispatch_zone_change_events

        def watch(subject, *args, **kwargs):
            if kwargs["destination"] == "exile":
                observed.append((subject.object_id, subject.logical_object_id, subject.counters.get("time", 0)))
            return dispatch(subject, *args, **kwargs)

        with patch.object(game.engine, "_dispatch_zone_change_events", side_effect=watch):
            self.assertIsNone(self.resolve(game))
        live = self._assert_suspended(game, card, count=3, printed=True)
        self.assertNotEqual(before, live.logical_object_id)
        self.assertEqual([(card.object_id, live.logical_object_id, 3)], observed)
        self.assertEqual("library", game.state.cards[land.object_id].zone)
        self.replay(game, load=True)

        game, source, (first, hit, unseen) = self._scene(440387121, ("Plains", "Murder", "Hill Giant"))
        self._enter(game, source)
        redirects = tuple(self._replacement(destination=zone) for zone in ("hand", "graveyard"))
        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", return_value=redirects):
            self.assertEqual("replacement.order", self.resolve(game).kind)
            self.assertFalse(self._revealed_refs(game))
            game = self.replay(game, load=True)
            choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            selected, = [c["id"] for c in choices if "external-destination-hand" in c["id"]]
            command = {"action_id": "choose", "replacement": selected}
            reject(self, game, "pilot:B", command)
            scenario.accepted_action(self, game.act, "pilot:A", command)
            self.assertIsNone(self.resolve(game))
            diverted = game.state.cards[hit.object_id]
            self.assertEqual(("hand", 0), (diverted.zone, diverted.counters.get("time", 0)))
            self.assertIsNone(current_cast_suspended_exile(diverted))
            self.assertEqual([[first.ref, hit.ref]], self._revealed_refs(game))
            self.assertFalse(game.state.players["A"].zones["exile"])
            self.assertEqual(first.object_id, game.state.players["A"].zones["library"][0])
            self.assertEqual(unseen.object_id, game.state.players["A"].zones["library"][-1])
            self.replay(game, load=True)

        game, source, (card,) = self._scene(440387122, ("Hill Giant",))
        self._enter(game, source)
        with patch("quorune.counter_placement.collect_counter_placement_replacement_effects",
                   return_value=(self._replacement(amount=0),)):
            self.assertIsNone(self.resolve(game))
            self._assert_suspended(game, card, count=0)
            self.replay(game, load=True)

        for mutation in ("record_cast_suspension", "commit_suspension_arrival"):
            game, source, (card,) = self._scene(440387123, ("Hill Giant",))
            self._enter(game, source)
            with patch("quorune.effect_runtime.cast_spell_suspend." + mutation, return_value=None) as removed:
                self.assertIsNone(self.resolve(game))
                removed.assert_called_once()
                with self.assertRaises(AssertionError):
                    self._assert_suspended(game, card, count=3)
        game, source, (card,) = self._scene(440387123, ("Hill Giant",))
        self._enter(game, source)
        self.assertIsNone(self.resolve(game))
        self._assert_suspended(game, card, count=3)

    def test_suspendreveal_bottom(self):
        import random
        from quorune.zone_transitions import ZoneTransitionOwner

        for n, (names, match) in enumerate((
            ((), None), (("Forest",), None), (("Plains", "Mountain", "Sol Ring"), None),
            (("Murder", "Swamp"), 0), (("Island", "Murder", "Forest"), 1),
            (("Island", "Swamp", "Plains", "Grizzly Bears", "Hill Giant", "Forest", "Mountain"), 4),
        )):
            with self.subTest(names=names):
                game, source, cards = self._scene(440387130 + n, names, empty=True)
                trigger = self._enter(game, source)
                remainder = cards[:match] if match is not None else cards
                suffix = cards[match + 1:] if match is not None else []
                order = [card.object_id for card in remainder]
                shuffle = ZoneTransitionOwner._shuffle_private_pile
                streams = []

                def observe(owner, pile, stream):
                    streams.append(stream)
                    self.assertEqual(order, pile)
                    self.assertTrue(stream.endswith("|" + trigger.ref))
                    return shuffle(owner, pile, stream)

                with patch.object(ZoneTransitionOwner, "_shuffle_private_pile", observe):
                    self.assertIsNone(self.resolve(game))
                self.assertEqual(int(bool(remainder)), len(streams))
                if streams:
                    random.Random(f"{game.state.config.seed}|{streams[0]}").shuffle(order)
                self.assertEqual(order + [c.object_id for c in reversed(suffix)],
                                 game.state.players["A"].zones["library"])
                expected = cards if match is None else cards[:match + 1]
                self.assertEqual([[c.ref for c in expected]] if expected else [], self._revealed_refs(game))
                if match is None:
                    self.assertFalse(game.state.players["A"].zones["exile"])
                events = [e for e in game.state.events if e.code == "library.revealed_remainder_bottom"]
                self.assertEqual([{"count": len(order)}] if order else [], [e.details for e in events])
                if len(order) > 1:
                    for oid in order:
                        self.assertFalse(game.state.cards[oid].known_to)
                        self.assertFalse(game.state.cards[oid].revealed_to)
                restored = self.replay(game, load=True)
                self.assertEqual(game.state.players["A"].zones["library"], restored.state.players["A"].zones["library"])

    def _external_last_counter(self, game, card):
        from quorune.counter_removal import CounterRemoval, commit_counter_removal_effect, plan_counter_removal_effect
        from quorune.suspend import SUSPEND_CAST_SEMANTIC_KEY

        live = game.state.cards[card.object_id]
        removal = CounterRemoval(live.object_id, "time", live.counters["time"], expected_zone="exile",
                                 expected_logical_object_id=live.logical_object_id)
        commit_counter_removal_effect(game.engine, plan_counter_removal_effect(game.engine, removal))
        suspension.CastSpellSuspendTests.place_trigger_batch(self, game)
        trigger, = game.state.stack
        self.assertEqual((SUSPEND_CAST_SEMANTIC_KEY, live.logical_object_id),
                         (trigger.semantic_key, trigger.context["source_logical_object_id"]))
        self.checkpoint(game)

    def test_suspendreveal_lifecycle(self):
        from quorune.haste import has_effective_haste
        from quorune.suspend import SUSPEND_UPKEEP_SEMANTIC_KEY

        game, source, (card,) = self._scene(440387141, ("Hill Giant",))
        self._enter(game, source)
        self.assertIsNone(self.resolve(game))
        for count in (3, 2, 1):
            self._assert_suspended(game, card, count=count)
            self._next_upkeep(game, card)
        self.assertEqual("selection.exile_cast", self.resolve(game).kind)
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "cast"})
        self.assertIsNone(self.resolve(game))
        live = game.state.cards[card.object_id]
        self.assertEqual("battlefield", live.zone)
        self.assertTrue(has_effective_haste(game.engine, live))
        self.assertIsNone(current_cast_suspended_exile(live))
        self.replay(game, load=True)

        game, source, (card,) = self._scene(440387142, ("Rift Bolt",))
        stifles = [self.add(game.engine, "Stifle", seat="B", zone="hand", ref=f"stifle-{i}") for i in range(2)]
        for i in range(2):
            self.add(game.engine, "Island", seat="B", ref=f"blue-{i}")
        self._enter(game, source)
        self.assertIsNone(self.resolve(game))
        for seat in "BCDA":
            self.until(game, lambda g: g.state.step == "upkeep" and g.state.active_player == seat)
            if seat != "A":
                self.assertFalse(any(item.semantic_key == SUSPEND_UPKEEP_SEMANTIC_KEY
                                     and item.source_object_id == card.object_id for item in game.state.stack))
        upkeep, = game.state.stack
        self.assertEqual(SUSPEND_UPKEEP_SEMANTIC_KEY, upkeep.semantic_key)
        self.cast_for(game, "B", stifles[0], [upkeep.ref])
        self.assertIsNone(self.resolve(game))
        self._assert_suspended(game, card, count=3, printed=True)
        self._external_last_counter(game, card)
        stale = self.replay(game, load=True)
        stale.engine.move_card(card.object_id, "hand", log=False)
        stale.engine.move_card(card.object_id, "exile", log=False)
        self.assertIsNone(current_cast_suspended_exile(stale.state.cards[card.object_id]))
        self.assertIsNone(self.resolve(stale))
        self.cast_for(game, "B", stifles[1], [game.state.stack[-1].ref])
        self.assertIsNone(self.resolve(game))
        self._assert_suspended(game, card, count=0, printed=True)
        self.replay(game, load=True)

        for n, mode in enumerate(("target", "decline", "tax", "unpayable")):
            with self.subTest(mode=mode):
                game, source, (card,) = self._scene(440387143 + n, ("Murder",))
                taxed = mode in ("tax", "unpayable")
                if taxed:
                    self.add(game.engine, "Sphere of Resistance", seat="C")
                self._enter(game, source, cost=2 + int(taxed))
                self.assertIsNone(self.resolve(game))
                if mode == "tax":
                    land = self.add(game.engine, "Wastes")
                self._external_last_counter(game, card)
                decision = self.resolve(game)
                if mode == "unpayable":
                    self.assertIsNone(decision)
                    self._assert_suspended(game, card, count=0)
                else:
                    self.assertEqual("selection.exile_cast", decision.kind)
                    cast = {"action_id": "cast", "targets": [source.ref]}
                    reject(self, game, "pilot:B", cast)
                    reject(self, game, "pilot:A", {**cast, "targets": ["missing"]})
                    if mode == "decline":
                        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "decline"})
                        self._assert_suspended(game, card, count=0)
                    else:
                        scenario.accepted_action(self, game.act, "pilot:A", cast)
                        self.assertIsNone(self.resolve(game))
                        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                        if taxed:
                            self.assertTrue(game.state.cards[land.object_id].tapped)
                self.replay(game, load=True)

    def test_suspendreveal_replay(self):
        from quorune.effect_runtime.cast_spell_suspend import apply_cast_spell_suspend
        from quorune.errors import GameRuleError
        from quorune.record import authoritative_state_hash
        from quorune.rules.variant_spec import Variant, VariantSpec
        from quorune.semantic_runtime.context import semantic_source_context

        game, source, cards = self._scene(440387151, ("Plains", "Island", "Murder", "Hill Giant"))
        order = tuple(game.state.turn_order)
        variant = VariantSpec.resolve(Variant.TEAM_VS_TEAM, order,
                                      teams=tuple("blue" if seat in "AB" else "red" for seat in order))
        game.state.config.multiplayer = variant
        game.state.influence_snapshot = variant.turn_start(order).influence
        hit = cards[2]
        item = self._enter(game, source)
        bound = semantic_source_context(item, game.state.cards).to_dict()
        for key in ("stack_ref", "object_id", "logical_object_id", "card_ref"):
            with patch.dict(item.context, currently_resolving=True):
                before = authoritative_state_hash(game.state)
                forged = {**self.RESULT, "_runtime_source": {**bound, key: "stale"}}
                with self.assertRaises(GameRuleError):
                    apply_cast_spell_suspend(game.engine, forged, actor="A", reason="Forged reveal")
                self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        originals = [game.state.cards[c.object_id].logical_object_id for c in cards]
        with patch("quorune.counter_placement.collect_counter_placement_replacement_effects",
                   return_value=(self._replacement(amount=4, optional=True),)):
            self.assertEqual("replacement.order", self.resolve(game).kind)
            self.assertFalse(self._revealed_refs(game))
            self.assertEqual(originals, [game.state.cards[c.object_id].logical_object_id for c in cards])
            game = self.replay(game, load=True)
            event, = game.state.pending_decision.continuation["replacement_batch"]["events"]
            self.assertEqual(3, event["payload"]["requested_amount"])
            options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            key = next(c["id"] for c in options if not c.get("decline") and "external-amount-4" in c["id"])
            command = {"action_id": "choose", "replacement": key}
            for principal in self.VIEWERS[1:]:
                view = game.packet(principal, full=True)
                self.assertIsNone(view["decision"])
                self.assertNotIn(key, json.dumps(view))
                self.assertNotIn(cards[-1].ref, json.dumps(view))
            reject(self, game, "pilot:B", command)
            reject(self, game, "pilot:C", command)
            reject(self, game, "pilot:A", {**command, "replacement": key + "-stale"})
            destination = self._check_external_counter_receipt(game, hit, command, "library")
            with patch("quorune.effect_runtime.cast_spell_suspend.bind_suspension_counter_choice",
                       return_value=None) as removed:
                reject(self, game, "pilot:A", command)
                removed.assert_called()
            decision_id = game.state.pending_decision.decision_id
            scenario.accepted_action(self, game.act, "pilot:A", command)
            self.assertIsNone(self.resolve(game))
            live = self._assert_suspended(game, hit, count=4)
            self.assertEqual(destination, live.logical_object_id)
            self.assertEqual([[c.ref for c in cards[:3]]], self._revealed_refs(game))
            self.assertEqual([hit.object_id], game.state.players["A"].zones["exile"])
            self.assertCountEqual([c.object_id for c in cards[:2]], game.state.players["A"].zones["library"][:2])
            reject(self, game, "pilot:A", command)
            digest = authoritative_state_hash(game.state)
            # The pending checkpoint already has a standard trace. Only the new
            # private replacement response is omitted on this second save.
            self.assertEqual("standard", game.state.config.trace_level)
            response, = [row for row in game.state.events if row.code == "decision.response"]
            self.assertEqual(("A", decision_id, "choose"),
                             (response.actor, response.details["decision"], response.details["action"]))
            self.assertEqual({"A", "analyst"}, set(response.visibility))

            def history(session):
                return tuple((row.event_id, row.code, row.actor, tuple(row.visibility))
                             for row in session.state.events)

            live = history(game)
            persisted = tuple(row for row in live if row[0] != response.event_id)
            self.assertEqual(len(live) - 1, len(persisted))
            loaded = self.replay(game, load=True)
            self.assertEqual(live, history(game))
            self.assertEqual(persisted, history(loaded))
            self.assertEqual(digest, authoritative_state_hash(game.state))
            self.assertEqual(digest, authoritative_state_hash(loaded.state))
            self.assertEqual([[c.ref for c in cards[:3]]], self._revealed_refs(loaded))
            for principal in self.VIEWERS:
                self.assertNotIn(cards[-1].ref, json.dumps(loaded.packet(principal, full=True)))
