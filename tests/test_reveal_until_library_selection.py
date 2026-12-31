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


    def test_libraryborg_source_and_spans(self):
        from common import DB_PATH
        from quorune.card_programs.validation import program_source_is_current
        from quorune.carddb import CardDatabase
        from quorune.rules.capabilities import load_default_capability_registry
        from test_controller_creature_keyword_absence import register_card

        registry = load_default_capability_registry()
        with CardDatabase(DB_PATH) as db:
            record = db.lookup("Gift of Perfection", fuzzy=False)
            self.assertEqual((_GIFT_ID, "Sorcery", "{4}{U}", ["U"], "normal"),
                             (record.oracle_id, record.type_line, record.mana_cost, list(record.colors), record.layout))
            self.assertEqual(_GIFT_TEXT, record.oracle_text)
            # Ruling 57153. Catalog builds allocate different database row numbers.
            ruling, = db.rulings(record)
            self.assertEqual((_GIFT_ID, "2026-10-07", "wotc", _GIFT_RULING),
                             (ruling.oracle_id, ruling.published_at, ruling.source, ruling.comment))
            ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
            self.assertEqual(("exact", ()), (ir.status, ir.material_residuals))
            face, = ir.faces
            node, = face.nodes
            self.assertTrue(node.exact and node.lowerable)
            self.assertEqual(("front:n1", 0, len(_GIFT_TEXT), 1),
                             (node.node_id, node.span.start, node.span.end, node.span.line))
            self.assertEqual("reveal-until-library-selection-v7", node.template_id)
            self.assertEqual([_GIFT_DESCRIPTOR], list(node.effects))
            self.assertIsNone(node.target_schema)
            binding, semantics = register_card(db, registry, record.name)
            self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
            self.assertEqual("capability_closed", binding["trust_basis"])
            program, = semantics.programs_for_oracle(record.oracle_id)
            self.assertTrue(program_source_is_current(db, program))
            self.assertEqual(("spell:front", "resolve", "stack", None, "trusted"),
                             (program.ability_id, program.event, program.active_zone,
                              program.target_schema, program.trust_level))
            self.assertEqual([_GIFT_DESCRIPTOR], list(program.effects))
            self.assertTrue(_GIFT_DEPENDENCIES <= set(program.capability_dependencies))

    def test_libraryborg_neighbors_and_wire_denial(self):
        from common import DB_PATH
        from quorune.carddb import CardDatabase
        from quorune.compiler.p2_face_registry import discover_p2_face_handlers
        from quorune.rules.capabilities import load_default_capability_registry

        with CardDatabase(DB_PATH) as db:
            record = db.lookup("Gift of Perfection", fuzzy=False)
        self.assertNotIn(record.name, {name for handler in discover_p2_face_handlers() for name in handler.face_names})
        opts = dict(capability_registry=load_default_capability_registry(), capability_profile="commander_review")
        self.assertEqual("exact", compile_oracle_card(record, **opts).status)
        from quorune.reveal_until_library_selection_model import REVEAL_UNTIL_MECHANIC
        from quorune.rules.fixed_effect_clause_shapes import closed_effect_component_capabilities

        # Whole-spell admission must not license the same instruction as
        # an individual child of an otherwise valid ordered effect program.
        self.assertEqual((), closed_effect_component_capabilities(
            (_GIFT_DESCRIPTOR,), target_schema=None, mechanics={REVEAL_UNTIL_MECHANIC, "draw"},
        ))
        for label, text in (
            ("player", _GIFT_TEXT.replace("Each opponent", "Each player")),
            ("permanent", _GIFT_TEXT.replace("creature card", "permanent card")),
            ("count", _GIFT_TEXT.replace("a creature card", "two creature cards", 1)),
            ("optional", _GIFT_TEXT.replace("Assimilate one", "Assimilate up to one")),
            ("target", _GIFT_TEXT.replace("Each opponent", "Target opponent")),
            ("ordered", _GIFT_TEXT.replace("a random order", "any order")),
            ("recipient", _GIFT_TEXT.replace("Then each opponent", "Then you")),
            ("tail", _GIFT_TEXT + " Draw a card."),
        ):
            with self.subTest(neighbor=label):
                self.assertNotEqual(record.oracle_text, text)
                altered = compile_oracle_card(replace(record, oracle_text=text), **opts)
                self.assertNotEqual("exact", altered.status)
                self.assertTrue(altered.material_residuals)
        with patch("quorune.compiler.reveal_until_library_selection_templates."
                   "reveal_until_library_selection_effect_template", return_value=None):
            denied = compile_oracle_card(record, **opts)
            self.assertNotEqual("exact", denied.status)
            self.assertTrue(denied.material_residuals)


_GIFT_ID = "b44026ae-eaf1-4daf-99c6-2663db674ff7"
_GIFT_TEXT = (
    "Each opponent reveals cards from the top of their library until they reveal a creature card. "
    "Assimilate one of the creature cards revealed this way. Then each opponent puts the other cards "
    "they revealed this way on the bottom of their library in a random order. "
    "(To assimilate a card, put it onto the battlefield under your control with a +1/+1 counter. "
    "It's a Borg artifact creature and loses all other creature types.)"
)
_GIFT_RULING = (
    "The assimilated creature or creature card loses any other creature types it has, but it keeps "
    "any other supertypes, types, and subtypes it has. For example, if a Dryad Arbor "
    "(a Land Creature – Forest Dryad) is assimilated, it will be an Artifact Land Creature – Forest Borg."
)
_GIFT_DESCRIPTOR = {
    "op": "reveal_until_library_selection", "schema_version": 7,
    "player": "$controller", "grouped_assimilation": 1,
}
_GIFT_DEPENDENCIES = {
    "spell.library.reveal_creature_assimilate_borg_bottom_random",
    "library.select.reveal_until_controller", "library.select.fixed_controller",
    "library.select.battlefield_controller", "zone.change.destination_replacement",
    "zone.enter.creature_card_origin_prohibition", "counter.producer.effect_entry",
    "counter.placement.quantity_replacement", "trigger.placement.apnap",
}
_GIFT_LIBRARIES = {
    "A": ("Memnite",),
    "B": ("Island", "Sol Ring", "Dryad Arbor", "Memnite"),
    "C": ("Island", "Grizzly Bears", "Dryad Arbor"),
    "D": ("Plains", "Sol Ring"),
}
_GIFT_PREFIXES = (("B0", "B1", "B2"), ("C0", "C1"), ("D0", "D1"))
_GIFT_VIEWERS = ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator")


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

    # Gift uses the active catalog. Earlier tests retain their class-owned fixture.
    from inherited_composition_fixture import InheritedNativeFixture as _GiftFixture

    resolve = _GiftFixture.resolve
    resolve_top = _GiftFixture.resolve_top
    replay = _GiftFixture.replay
    priority = _GiftFixture.priority
    action = _GiftFixture.action
    cast_for = _GiftFixture.cast_for
    checkpoint = _GiftFixture.checkpoint
    trigger_count = _GiftFixture.trigger_count

    def _gift_scene(self, *, seed=70172555, libraries=None, support=(), mana=None, upkeep=False):
        from common import DB_PATH
        from fixture_db_support import attach_fixture_db_deck
        from quorune.turn_step_owner import TURN_STEPS

        if self.db is type(self).db:
            attach_fixture_db_deck(self, DB_PATH, "Opponent reveals",
                                   commander="Isamaru, Hound of Konda", land="Plains", land_count=30)
            self.addCleanup(self.db.close)
        H = self._GiftFixture
        game = H.session(self, seed)
        engine = game.engine
        cards = {}
        for seat in "ABCD":
            for oid in tuple(game.state.players[seat].zones["library"]):
                engine.move_card(oid, "exile", reason="Prepare the library", semantic_events=False, log=False)
            names = (libraries or {}).get(seat, _GIFT_LIBRARIES[seat])
            for index in reversed(range(len(names))):
                ref = seat + str(index)
                card = H.add(self, engine, names[index], zone="library", seat=seat, ref=ref)
                card.known_to.clear()
                card.revealed_to.clear()
                cards[ref] = card
        spell = H.add(self, engine, "Gift of Perfection", zone="hand", ref="gift")
        H.assert_closed(self, game, spell)
        for key, name, seat, zone in support:
            self.assertNotIn(key, cards)
            cards[key] = H.add(self, engine, name, seat=seat, zone=zone, ref=key)
        H.prepare(self, game, mana={"C": 4, "U": 1} if mana is None else mana)
        if upkeep:
            engine.permissions.invalidate_current()
            game.state.pending_decision = None
            game.state.phase, game.state.step = "beginning", "upkeep"
            game.state.phase_index = TURN_STEPS.index(("beginning", "upkeep"))
            engine._grant_priority("A")
            engine.pump()
        self.checkpoint(game)
        return game, spell, cards

    @staticmethod
    def _gift_piles(game):
        return {seat: tuple(game.state.cards[oid].ref for oid in reversed(game.state.players[seat].zones["library"]))
                for seat in "ABCD"}

    @staticmethod
    def _gift_reveals(game):
        return [tuple(row["ref"] for row in e.details["cards"])
                for e in game.state.events if e.code == "library.reveal"]

    @staticmethod
    def _gift_actions(game):
        return game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]

    def _gift_cast(self, game, spell):
        action, = [row for row in self._gift_actions(game) if row["id"] == "cast:" + spell.ref]
        self.assertFalse(action.get("target_schema"))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        item, = game.state.stack
        self.assertEqual(("A", [], spell.object_id), (item.controller, list(item.targets), item.card_object_id))
        self.assertFalse(self._gift_reveals(game))
        return item

    def _gift_options(self, game, actor, expected):
        decision = game.state.pending_decision
        self.assertEqual(("semantic.choice", [actor]), (decision.kind, decision.actors))
        self.assertEqual(["pilot:" + actor], list(game.pending_principals()))
        packet = game.packet("pilot:" + actor, full=True)["decision"]
        self.assertCountEqual(expected, [row["id"] for row in packet["ctx"]["objects"]])
        return packet

    def _gift_choose(self, game, ref, actor="A"):
        scenario.accepted_action(self, game.act, "pilot:" + actor, {"action_id": "choose", "card": ref})

    def _gift_pending(self, **kwargs):
        game, spell, cards = self._gift_scene(**kwargs)
        item = self._gift_cast(game, spell)
        self.assertIsNotNone(self.resolve(game))
        self._gift_options(game, "A", ("B2", "C1"))
        self.assertEqual(list(_GIFT_PREFIXES), self._gift_reveals(game))
        return game, item, cards

    def _gift_complete(self, ref="B2", **kwargs):
        game, item, cards = self._gift_pending(**kwargs)
        self._gift_choose(game, ref)
        self.assertIsNone(self.resolve(game))
        return game, game.state.cards[cards[ref].object_id], cards

    def _gift_partition(self, game, selected):
        expected = {
            "B2": {"B": ("B0", "B1"), "C": ("C0", "C1"), "D": ("D0", "D1")},
            "C1": {"B": ("B0", "B1", "B2"), "C": ("C0",), "D": ("D0", "D1")},
        }[selected]
        untouched = {"A": ("A0",), "B": ("B3",), "C": ("C2",), "D": ()}
        piles = self._gift_piles(game)
        for seat, suffix in untouched.items():
            self.assertEqual(suffix, piles[seat][:len(suffix)])
            self.assertCountEqual(expected.get(seat, ()), piles[seat][len(suffix):])
            for oid in game.state.players[seat].zones["library"]:
                self.assertEqual(seat, game.state.cards[oid].owner)
        self.assertNotIn(selected, sum(piles.values(), ()))

    def _gift_reject(self, game, principal, command):
        from quorune.record import authoritative_state_hash

        before = authoritative_state_hash(game.state), len(game.commands)
        scenario.rejected_action(self, game.act, principal, command)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def test_libraryborg_cast_payment_and_timing(self):
        for generic, blue, upkeep in ((5, 0, False), (3, 1, False), (4, 1, True), (4, 1, False)):
            with self.subTest(generic=generic, blue=blue, upkeep=upkeep):
                game, spell, _ = self._gift_scene(mana={"C": generic, "U": blue}, upkeep=upkeep)
                command = {"action_id": "cast:gift", "pay": "auto"}
                self._gift_reject(game, "pilot:B", command)
                if upkeep or not blue or generic < 4:
                    self._gift_reject(game, "pilot:A", command)
                    self.assertNotIn("cast:gift", {r["id"] for r in self._gift_actions(game)})
                    self.assertFalse(self._gift_reveals(game))
                    continue
                self._gift_cast(game, spell)
                self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                self.assertEqual("stack", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)

    def test_libraryborg_countered_and_no_target(self):
        game, spell, cards = self._gift_scene(support=(("answer", "Counterspell", "B", "hand"),))
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        for refs in (["B"], ["B2"], ["B2", "C1"]):
            self._gift_reject(game, "pilot:A", {"action_id": "cast:gift", "targets": refs, "pay": "auto"})
        before = self._gift_piles(game)
        item = self._gift_cast(game, spell)
        self.cast_for(game, "B", cards["answer"], [item.ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self._gift_reveals(game))
        self.assertEqual(before, self._gift_piles(game))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        for oid in (oid for p in game.state.players.values() for oid in p.zones["library"]):
            self.assertFalse(game.state.cards[oid].known_to)
            self.assertFalse(game.state.cards[oid].revealed_to)
        self.replay(game, load=True)

    def test_libraryborg_first_and_multiple_hits(self):
        game, item, cards = self._gift_pending()
        self.assertEqual(cards["B0"].oracle_id, cards["C0"].oracle_id)
        self.assertNotEqual(cards["B0"].object_id, cards["C0"].object_id)
        for row in _GIFT_PREFIXES:
            for key in row:
                card = game.state.cards[cards[key].object_id]
                self.assertEqual(("library", key[0], 0), (card.zone, card.owner, card.zone_change_counter))
        self.assertEqual({"A": ("A0",), "B": ("B0", "B1", "B2", "B3"),
                          "C": ("C0", "C1", "C2"), "D": ("D0", "D1")}, self._gift_piles(game))
        game, spell, cards = self._gift_scene(libraries={"C": ("Grizzly Bears", "Dryad Arbor")})
        self._gift_cast(game, spell)
        self.resolve(game)
        self._gift_options(game, "A", ("B2", "C0"))
        self.assertEqual([_GIFT_PREFIXES[0], ("C0",), _GIFT_PREFIXES[2]], self._gift_reveals(game))

    def test_libraryborg_empty_and_no_hits(self):
        for empty in ("C", "BC", "BCD"):
            with self.subTest(empty=empty):
                game, spell, cards = self._gift_scene(libraries={s: () for s in empty})
                self._gift_cast(game, spell)
                self.assertIsNone(self.resolve(game))
                self.assertEqual([row for row in _GIFT_PREFIXES if row[0][0] not in empty],
                                 self._gift_reveals(game))
                self.assertTrue(all(not self._gift_piles(game)[s] for s in empty))
                self.assertCountEqual(() if "D" in empty else ("D0", "D1"), self._gift_piles(game)["D"])
                if "B" not in empty:
                    self.assertEqual("battlefield", game.state.cards[cards["B2"].object_id].zone)
                self.replay(game, load=True)

    def test_libraryborg_face_and_suffix(self):
        from quorune import characteristic_evaluation_host as facts

        game, spell, cards = self._gift_scene(libraries={
            "B": ("Bala Ged Recovery // Bala Ged Sanctuary", "Grizzly Bears", "Dryad Arbor", "Island"),
        })
        self._gift_cast(game, spell)
        calls = []
        original = facts.read_library_choice_facts

        def watch(host, card, fields):
            calls.append(card.ref)
            self.assertNotIn(card.ref, ("A0", "B2", "B3", "C2"))
            return original(host, card, fields)

        with patch.object(facts, "read_library_choice_facts", side_effect=watch):
            self.resolve(game)
        self.assertEqual({"B0", "B1", "C0", "C1", "D0", "D1"}, set(calls))
        self._gift_options(game, "A", ("B1", "C1"))
        self.assertEqual([("B0", "B1"), ("C0", "C1"), ("D0", "D1")], self._gift_reveals(game))
        self._gift_choose(game, "B1")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("B2", "B3", "B0"), self._gift_piles(game)["B"])

    def test_libraryborg_single_global_choice(self):
        game, _, cards = self._gift_pending(support=(("shield", "Leyline of Sanctity", "B", "battlefield"),))
        self._GiftFixture.assert_closed(self, game, cards["shield"])
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self._gift_reject(game, principal, {"action_id": "choose", "card": "B2"})
        for invalid in ({"action_id": "pass"}, {"action_id": "choose"}, {"action_id": "choose", "card": None},
                        {"action_id": "choose", "card": "B2", "targets": ["B"]}):
            self._gift_reject(game, "pilot:A", invalid)
        self._gift_choose(game, "B2")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[cards["B2"].object_id].controller)
        self.assertEqual("library", game.state.cards[cards["C1"].object_id].zone)
        self._gift_partition(game, "B2")

    def test_libraryborg_no_candidate_and_singleton(self):
        for single in (False, True):
            with self.subTest(single=single):
                game, spell, cards = self._gift_scene(libraries={"B": (), "C": ("Grizzly Bears",) if single else ()})
                self._gift_cast(game, spell)
                self.assertIsNone(self.resolve(game))
                self.assertEqual([("C0",), ("D0", "D1")] if single else [("D0", "D1")], self._gift_reveals(game))
                self.assertFalse(self._gift_piles(game)["C"])
                self.assertCountEqual(("D0", "D1"), self._gift_piles(game)["D"])
                if single:
                    chosen = game.state.cards[cards["C0"].object_id]
                    self.assertEqual(("battlefield", "C", "A"), (chosen.zone, chosen.owner, chosen.controller))
                self.replay(game, load=True)

    def test_libraryborg_forged_and_stale_selection(self):
        game, _, cards = self._gift_pending()
        for payload in ({"card": "B0"}, {"card": "B3"}, {"card": "unknown"}, {"card": "A0"},
                        {"card": ["B2", "C1"]}, {"card": ["C1", "C1"]}, {"cards": ["B2"]},
                        {"card": "C1", "player": "B"}, {"card": "B2", "grouped_reveal_receipt": {}}):
            self._gift_reject(game, "pilot:A", {"action_id": "choose", **payload})
        command = {"action_id": "choose", "card": "B2"}
        # Exercise real catalog expansion. Its metadata is not authority to widen the choice.
        action, payload, _ = game._expand_action_id("pilot:A", command)
        schema = {"field": "card", "legal_refs": ["B2", "C1"]}
        self.assertEqual(("choose", {"card": "B2", "choice_schema": schema}), (action, payload))
        for forged in (None, {}, {**schema, "optional": True}, {**schema, "field": "cards"},
                       {**schema, "legal_refs": ["B2"]}, {**schema, "legal_refs": ["C1", "B2"]},
                       {**schema, "legal_refs": ["B2", "C1", "B3"]}):
            self._gift_reject(game, "pilot:A", {**command, "choice_schema": forged})
        direct = self.replay(game, load=True)
        scenario.accepted_action(self, direct.act, "pilot:A", {"action": "choose", "card": "B2"})
        self.assertIsNone(self.resolve(direct))
        self._gift_partition(direct, "B2")
        self.replay(direct, load=True)
        for mutation in ("order", "identity", "other_owner"):
            with self.subTest(mutation=mutation):
                fresh = self.replay(game, load=True)
                zone = fresh.state.players["B"].zones["library"]
                if mutation == "order":
                    zone[-1], zone[-2] = zone[-2], zone[-1]
                else:
                    key = "B2" if mutation == "identity" else "C0"
                    fresh.state.cards[cards[key].object_id].zone_change_counter += 1
                self._gift_reject(fresh, "pilot:A", command)
        self._gift_choose(game, "B2")
        self.assertIsNone(self.resolve(game))

    def test_libraryborg_copy_and_control(self):
        game, spell, cards = self._gift_scene()
        original = self._gift_cast(game, spell)
        clone = game.engine._copy_stack_item(controller="B", target=original, targets=[],
                                             target_groups={}, reason="Copy a nontargeted spell")
        self.assertNotEqual(clone.ref, original.ref)
        self._GiftFixture.prepare(self, game)
        self.checkpoint(game)
        self.resolve(game)
        self._gift_options(game, "B", ("A0", "C1"))
        self.assertEqual([("A0",), ("C0", "C1"), ("D0", "D1")], self._gift_reveals(game))
        self._gift_reject(game, "pilot:A", {"action_id": "choose", "card": "C1"})
        self._gift_choose(game, "C1", "B")
        self.assertEqual("B", game.state.cards[cards["C1"].object_id].controller)
        self.assertEqual([original.ref], [s.ref for s in game.state.stack])
        current = self._gift_piles(game)
        self.assertEqual(("C2", "C0"), current["C"])
        self.resolve(game)
        self._gift_options(game, "A", ("B2", "C2"))
        self.assertEqual([("B0", "B1", "B2"), ("C2",), current["D"]], self._gift_reveals(game)[3:])
        self._gift_choose(game, "C2")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[cards["C2"].object_id].controller)
        self.replay(game, load=True)

    def test_libraryborg_intervening_changes_and_departure(self):
        game, spell, cards = self._gift_scene(libraries={"B": ("Grizzly Bears", "Island", "Dryad Arbor")},
                                               support=(("draw", "Revitalize", "B", "hand"),))
        game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        self.checkpoint(game)
        self._gift_cast(game, spell)
        self.cast_for(game, "B", cards["draw"])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[cards["B0"].object_id].zone)
        self._concede_during_ordinary_priority(game, "C")
        self.assertIsNone(self.resolve(game))
        self.assertEqual([("B1", "B2"), ("D0", "D1")], self._gift_reveals(game))
        self.assertEqual("A", game.state.cards[cards["B2"].object_id].controller)
        self.replay(game, load=True)

    def test_libraryborg_authority_and_privacy(self):
        game, spell, cards = self._gift_scene()
        self._gift_cast(game, spell)
        hidden = ("A0", "B3", "C2")
        published = sum(_GIFT_PREFIXES, ())
        for viewer in _GIFT_VIEWERS:
            packet = json.dumps(game.packet(viewer, full=True))
            for ref in (*hidden, *published):
                self.assertNotIn(json.dumps(ref), packet)
        self.resolve(game)
        for viewer in _GIFT_VIEWERS:
            packet = game.packet(viewer, full=True)
            for ref in hidden:
                self.assertNotIn(json.dumps(ref), json.dumps(packet))
            for ref in published:
                self.assertIn(json.dumps(ref), json.dumps(packet))
            if viewer != "pilot:A":
                self.assertFalse((packet.get("decision") or {}).get("ctx", {}).get("objects"))
        self._gift_choose(game, "B2")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(list(_GIFT_PREFIXES), self._gift_reveals(game))
        for viewer in _GIFT_VIEWERS:
            packet = json.dumps(game.packet(viewer, full=True))
            for ref in hidden:
                self.assertNotIn(json.dumps(ref), packet)
            for ref in set(published) - {"B2"}:
                card = game.state.cards[cards[ref].object_id]
                self.assertFalse(card.known_to or card.revealed_to)
                self.assertFalse(game.projector._card_visible(card, viewer))
        self.replay(game, load=True)

    def test_libraryborg_receipt_and_principal_denial(self):
        from quorune.reveal_until_library_selection_model import GroupedRevealReceipt

        game, item, cards = self._gift_pending()
        field = "grouped_reveal_receipt"
        original = deepcopy(game.state.pending_decision.continuation["effect"][field])
        receipt = GroupedRevealReceipt.from_dict(original)
        self.assertEqual(("A", item.ref), (receipt.actor, receipt.stack_ref))
        self.assertEqual(["B", "C", "D"], [g.owner for g in receipt.groups])
        self.assertEqual([True, True, False], [g.hit for g in receipt.groups])
        self.assertEqual(list(_GIFT_PREFIXES), [tuple(row.ref for row in group.rows) for group in receipt.groups])
        self.assertEqual(cards["C1"].logical_object_id, receipt.endpoint("C1").logical_object_id)
        command = {"action_id": "choose", "card": "C1"}
        for defect in ("stack", "actor", "owner", "count", "duplicate", "suffix", "old", "forged_hit"):
            with self.subTest(defect=defect):
                changed = receipt.to_dict()
                groups = changed["groups"]
                if defect == "stack":
                    changed["stack_ref"] = "foreign-stack"
                elif defect == "actor":
                    changed["actor"] = "B"
                elif defect == "owner":
                    groups[0]["owner"], groups[1]["owner"] = "C", "B"
                elif defect == "count":
                    groups[2]["rows"].pop()
                elif defect == "duplicate":
                    groups[0]["rows"][1] = groups[0]["rows"][0]
                elif defect == "suffix":
                    row = cards["C2"]
                    groups[1]["rows"].append(dict(ref=row.ref, logical_object_id=row.logical_object_id,
                                                  object_id=row.object_id))
                elif defect == "old":
                    groups[1]["rows"][-1]["logical_object_id"] += ":stale"
                else:
                    groups[2]["hit"] = True
                game.state.pending_decision.continuation["effect"][field] = changed
                self._gift_reject(game, "pilot:A", command)
        game.state.pending_decision.continuation["effect"][field] = original
        self._gift_choose(game, "C1")
        self.assertIsNone(self.resolve(game))
        self._gift_reject(game, "pilot:A", command)
        self.replay(game, load=True)

    def test_libraryborg_direct_library_and_observers(self):
        from quorune.rules.borg_assimilation import _ASSIMILATION_LINK

        for key in ("B2", "C1"):
            with self.subTest(chosen=key):
                game, _, cards = self._gift_pending(support=(("warden", "Soul Warden", "A", "battlefield"),))
                before = game.state.players["A"].life
                original = game.state.cards[cards[key].object_id]
                prior_identity = original.logical_object_id
                self.assertEqual("library", original.zone)
                self._gift_choose(game, key)
                self.assertEqual(1, self.trigger_count(game, cards["warden"]))
                self.assertEqual(before, game.state.players["A"].life)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(0, self.trigger_count(game, cards["warden"]))
                card = game.state.cards[original.object_id]
                self.assertEqual(("battlefield", key[0], "A", 1, {"+1/+1": 1}),
                                 (card.zone, card.owner, card.controller, card.zone_change_counter, card.counters))
                self.assertNotEqual(prior_identity, card.logical_object_id)
                self.assertNotIn(_ASSIMILATION_LINK, card.annotations)
                self.assertEqual(before + 1, game.state.players["A"].life)
                self.assertFalse(any(e.code in ("library.search", "library.mill") for e in game.state.events))
                for ref in set(sum(_GIFT_PREFIXES, ())) - {key}:
                    self.assertEqual(0, game.state.cards[cards[ref].object_id].zone_change_counter)
                self._gift_partition(game, key)
                self.replay(game, load=True)

    def test_libraryborg_prohibition_and_redirection(self):
        from quorune.replacement.ordering import ReplacementChoiceRequired

        for provider, zone, changes in (("Grafdigger's Cage", "library", 0), ("Containment Priest", "exile", 1)):
            with self.subTest(provider=provider):
                game, item, cards = self._gift_pending(support=(("provider", provider, "D", "battlefield"),))
                self._gift_choose(game, "C1")
                self.assertIsNone(self.resolve(game))
                card = game.state.cards[cards["C1"].object_id]
                self.assertEqual((zone, changes, {}), (card.zone, card.zone_change_counter, card.counters))
                self.assertNotIn("borg", game.engine._effective_type_parts(card)[1])
                self.assertFalse(any(row.source_id == item.ref for row in game.state.continuous_effects))
                self.assertEqual(("C1", "C2", "C0") if zone == "library" else ("C2", "C0"),
                                 self._gift_piles(game)["C"])
                self.assertCountEqual(("B0", "B1", "B2"), self._gift_piles(game)["B"][1:])
                self.assertCountEqual(("D0", "D1"), self._gift_piles(game)["D"])
                self.replay(game, load=True)

        # CR 903.9a. Only after the Priest has redirected the actual arrival to exile.
        game, spell, _ = self._gift_scene(libraries={"B": (), "C": ()},
                                          support=(("priest", "Containment Priest", "D", "battlefield"),))
        commander, = (c for c in game.state.cards.values() if c.owner == "B" and c.is_commander)
        with self.assertRaises(ReplacementChoiceRequired) as required:
            game.engine.move_card(commander.object_id, "library")
        option, = required.exception.pending.choice.options
        game.engine.move_card(commander.object_id, "library", replacement_selections=["decline:" + option])
        self._GiftFixture.prepare(self, game)
        self.checkpoint(game)
        self._gift_cast(game, spell)
        pending = self.resolve(game)
        self.assertEqual(("state.commander_zone", ["B"]), (pending.kind, pending.actors))
        self.assertEqual("exile", game.state.cards[commander.object_id].zone)
        self.assertCountEqual(("D0", "D1"), self._gift_piles(game)["D"])
        game = self.replay(game, load=True)
        self._gift_reject(game, "pilot:A", {"action_id": "command"})
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "command"})
        self.assertEqual("command", game.state.cards[commander.object_id].zone)
        self.replay(game, load=True)

    def test_libraryborg_replacement_order_and_resume(self):
        support = (("scales", "Hardened Scales", "A", "battlefield"),
                   ("season", "Doubling Season", "A", "battlefield"))
        for single in (True, False):
            game, spell, cards = self._gift_scene(libraries={"B": ()} if single else {}, support=support)
            original = self._gift_piles(game)
            self._gift_cast(game, spell)
            self.resolve(game)
            if not single:
                self._gift_choose(game, "C1")
            decision = game.state.pending_decision
            self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
            self.assertEqual(original, self._gift_piles(game))
            reveals = self._gift_reveals(game)
            if not single:
                from quorune.replacement.model import ReplacementEffectError
                from quorune.replacement.replay import ReplacementContinuation

                saved = deepcopy(decision.continuation)
                response = saved["semantic_choice_response"]
                self.assertEqual({"action": "choose", "card": "C1",
                                  "choice_schema": {"field": "card", "legal_refs": ["B2", "C1"]}}, response)
                ReplacementContinuation.from_dict(saved)
                for change in ({"card": "B2"}, {"card": "C2"}, {"action": "pass"}, {"player": "C"},
                               {"choice_schema": {"field": "card", "legal_refs": ["C1", "B2"]}},
                               {"choice_schema": {"field": "card", "legal_refs": ["B2", "C1", "C2"]}}):
                    tampered = {**saved, "semantic_choice_response": {**response, **change}}
                    with self.assertRaises(ReplacementEffectError):
                        ReplacementContinuation.from_dict(tampered)
            for first, expected in (("scales", 4), ("season", 3)):
                with self.subTest(single=single, first=first):
                    restored = self.replay(game, load=True)
                    options = restored.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                    self.assertCountEqual(["scales", "season"], [row["source"] for row in options])
                    selected, = (row["id"] for row in options if row["source"] == first)
                    command = {"action_id": "choose", "replacement": selected}
                    self._gift_reject(restored, "pilot:C", command)
                    self._gift_reject(restored, "pilot:A", {**command, "replacement": "forged"})
                    scenario.accepted_action(self, restored.act, "pilot:A", command)
                    self.assertIsNone(self.resolve(restored))
                    live = restored.state.cards[cards["C1"].object_id]
                    self.assertEqual(("battlefield", "A", 1, expected),
                                     (live.zone, live.controller, live.zone_change_counter, live.counters["+1/+1"]))
                    self.assertEqual(reveals, self._gift_reveals(restored))
                    if not single:
                        self._gift_partition(restored, "C1")
                    self._gift_reject(restored, "pilot:A", command)
                    self.replay(restored, load=True)

    def test_libraryborg_dryad_arbor_and_other_subtypes(self):
        game, card, _ = self._gift_complete()
        engine = game.engine
        self.assertEqual(({"land", "artifact", "creature"}, {"forest", "borg"}, set()),
                         engine._effective_type_parts(card))
        self.assertEqual({"G"}, set(engine._effective_card_data(card)["colors"]))
        self.assertEqual((2, 2), tuple(engine._numeric_stat(card.object_id, k) for k in ("power", "toughness")))
        game, spell, cards = self._gift_scene(libraries={"B": ("Isamaru, Hound of Konda",), "C": ()})
        self._gift_cast(game, spell)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[cards["B0"].object_id]
        self.assertEqual(({"artifact", "creature"}, {"borg"}, {"legendary"}),
                         game.engine._effective_type_parts(current))
        self.replay(game, load=True)

    def test_libraryborg_prospective_entry_and_lifetime(self):
        game, _, cards = self._gift_pending(support=(("smith", "Reckless Fireweaver", "A", "battlefield"),))
        engine = game.engine
        before = [game.state.players[s].life for s in "ABCD"]
        self._gift_choose(game, "C1")
        self.assertEqual(1, self.trigger_count(game, cards["smith"]))
        self.assertEqual(before, [game.state.players[s].life for s in "ABCD"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, self.trigger_count(game, cards["smith"]))
        card = game.state.cards[cards["C1"].object_id]
        self.assertEqual([before[0], *(n - 1 for n in before[1:])], [game.state.players[s].life for s in "ABCD"])
        self.assertEqual(({"artifact", "creature"}, {"borg"}), engine._effective_type_parts(card)[:2])
        donor = engine._copyable_characteristics(card)
        self.assertEqual(({"creature"}, {"bear"}), engine._type_parts(donor["type_line"])[:2])
        self.replay(game, load=True)
        original = card.logical_object_id
        engine.change_control(card.object_id, "D", reason="Borrow an assimilated permanent")
        self.assertEqual({"borg"}, engine._effective_type_parts(game.state.cards[card.object_id])[1])
        engine.move_card(card.object_id, "exile", log=False)
        engine.move_card(card.object_id, "battlefield", controller="C", log=False)
        returned = game.state.cards[card.object_id]
        self.assertNotEqual(original, returned.logical_object_id)
        self.assertEqual(({"creature"}, {"bear"}), engine._effective_type_parts(returned)[:2])
        self.assertFalse(returned.counters)

    def test_libraryborg_counter_doubling_and_denial(self):
        for title, count in (("Doubling Season", 2), ("Solemnity", 0)):
            with self.subTest(provider=title):
                game, card, _ = self._gift_complete("C1", support=(("replace", title, "A", "battlefield"),))
                self.assertEqual(count, card.counters.get("+1/+1", 0))
                self.assertEqual(({"creature", "artifact"}, {"borg"}), game.engine._effective_type_parts(card)[:2])
                self.replay(game, load=True)

    def test_libraryborg_counter_removal_and_sba(self):
        from quorune.counter_removal import CounterRemoval, commit_counter_removal_effect, plan_counter_removal_effect

        game, bear, _ = self._gift_complete("C1")
        cost = CounterRemoval(bear.object_id, "+1/+1", 1, expected_logical_object_id=bear.logical_object_id)
        commit_counter_removal_effect(game.engine, plan_counter_removal_effect(game.engine, cost), actor="A")
        self.assertFalse(game.state.cards[bear.object_id].counters)
        self.assertEqual({"borg"}, game.engine._effective_type_parts(game.state.cards[bear.object_id])[1])
        game, spell, cards = self._gift_scene(libraries={"B": ("Stonecoil Serpent",), "C": ()},
                                               support=(("lock", "Solemnity", "A", "battlefield"),))
        self._gift_cast(game, spell)
        self.assertIsNone(self.resolve(game))
        serpent = game.state.cards[cards["B0"].object_id]
        self.assertEqual(("graveyard", "B", 2), (serpent.zone, serpent.owner, serpent.zone_change_counter))
        self.assertCountEqual(("D0", "D1"), self._gift_piles(game)["D"])
        self.replay(game, load=True)

    def test_libraryborg_per_owner_partition(self):
        for selected in ("B2", "C1"):
            with self.subTest(selected=selected):
                game, _, _ = self._gift_pending()
                self._gift_reject(game, "pilot:A", {"action_id": "choose", "card": selected, "order": ["B1", "B0"]})
                self._gift_choose(game, selected)
                self.assertIsNone(self.resolve(game))
                self._gift_partition(game, selected)
                self.replay(game, load=True)

    def test_libraryborg_no_hit_and_empty_bottom(self):
        from quorune.zone_transitions import ZoneTransitionOwner

        game, spell, _ = self._gift_scene(libraries={"B": ("Memnite",), "C": ()})
        item = self._gift_cast(game, spell)
        calls = []
        original = ZoneTransitionOwner._shuffle_private_pile

        def observe(owner, ids, stream):
            calls.append((tuple(ids), stream))
            return original(owner, ids, stream)

        with patch.object(ZoneTransitionOwner, "_shuffle_private_pile", observe):
            self.assertIsNone(self.resolve(game))
        (members, stream), = calls
        self.assertEqual(("fixture:D0", "fixture:D1"), members)
        self.assertTrue(stream.startswith("D|") and stream.endswith("|" + item.ref))
        self.assertEqual([("B0",), ("D0", "D1")], self._gift_reveals(game))
        self.assertEqual((), self._gift_piles(game)["B"])
        self.replay(game, load=True)

    def test_libraryborg_random_order_and_history(self):
        import random
        from quorune.errors import GameRuleError
        from quorune.rules.library_selection import commit_random_library_bottom_order
        from quorune.zone_transitions import ZoneTransitionOwner

        original = ZoneTransitionOwner._shuffle_private_pile
        for seed in (70172555, 70172556, 70172557):
            runs = []
            for _ in range(2):
                game, spell, cards = self._gift_scene(seed=seed)
                # The checkpoint keeps opening hand draws and starting shuffles.
                # Include casting and the entire reveal, choice and entry in this window.
                first_event = len(game.state.events)
                shuffles = {s: game.state.players[s].stats.get("shuffle_count", 0) for s in "ABCD"}
                item = self._gift_cast(game, spell)
                self.assertIsNotNone(self.resolve(game))
                self._gift_options(game, "A", ("B2", "C1"))
                self.assertEqual(list(_GIFT_PREFIXES), self._gift_reveals(game))
                piles = {}
                twice = (cards["D0"], cards["D0"])
                with self.assertRaises(GameRuleError):
                    commit_random_library_bottom_order(game.engine, "D", item.ref, twice, looked_are_public=True)

                def observe(owner, ids, stream):
                    seat = stream.split("|")[0]
                    self.assertNotIn(seat, piles)
                    self.assertEqual(f"{seat}|fixed-library-selection|{game.state.event_sequence}|{item.ref}", stream)
                    expected = list(ids)
                    random.Random(f"{seed}|{stream}").shuffle(expected)
                    result = original(owner, ids, stream)
                    self.assertEqual(expected, ids)
                    piles[seat] = (stream, expected)
                    return result

                with patch.object(ZoneTransitionOwner, "_shuffle_private_pile", observe):
                    self._gift_choose(game, "B2")
                    self.assertIsNone(self.resolve(game))
                self.assertEqual(list("BCD"), list(piles))
                self._gift_partition(game, "B2")
                for seat, (_, ids) in piles.items():
                    self.assertEqual(ids, game.state.players[seat].zones["library"][:len(ids)])
                history = game.state.events[first_event:]
                self.assertEqual(3, sum(e.code == "library.reveal" for e in history))
                self.assertFalse(any(e.code in ("library.shuffle", "card.draw") for e in history))
                self.assertEqual(shuffles, {s: game.state.players[s].stats.get("shuffle_count", 0) for s in "ABCD"})
                runs.append((item.ref, piles, [e.code for e in game.state.events]))
                self.replay(game, load=True)
            self.assertEqual(*runs)

    def test_libraryborg_pending_choice_recovery(self):
        game, item, _ = self._gift_pending()
        issued = self._gift_options(game, "A", ("B2", "C1"))
        restored = self.replay(game, load=True)
        resumed = self._gift_options(restored, "A", ("B2", "C1"))
        self.assertEqual(issued["ctx"], resumed["ctx"])
        self.assertEqual(item.ref, restored.state.stack[-1].ref)
        self._gift_choose(restored, "B2")
        self.assertIsNone(self.resolve(restored))
        self._gift_reject(restored, "pilot:A", {"action_id": "choose", "card": "C1"})
        self.assertEqual(list(_GIFT_PREFIXES), self._gift_reveals(restored))
        self._gift_partition(restored, "B2")
        self.replay(restored, load=True)

    def test_libraryborg_rollback_and_replay(self):
        from quorune.errors import GameRuleError
        from quorune.rules import borg_entry_setting, library_selection
        from quorune.semantic_choices.zone_intent_host import ZoneIntentMixin

        for stage in ("reveal", "entry", "B", "C", "D"):
            with self.subTest(after=stage):
                game, spell, cards = self._gift_scene()
                self._gift_cast(game, spell)
                if stage == "reveal":
                    for _ in range(3):
                        scenario.accepted_action(self, game.act, game.pending_principals()[0], {"action_id": "pass"})
                    owner, method = ZoneIntentMixin, "reveal_library_cards_intent"
                    principal, command = game.pending_principals()[0], {"action_id": "pass"}
                else:
                    self.resolve(game)
                    self._gift_options(game, "A", ("B2", "C1"))
                    owner, method = ((borg_entry_setting, "commit_library_assimilation") if stage == "entry"
                                     else (library_selection, "commit_random_library_bottom_order"))
                    principal, command = "pilot:A", {"action_id": "choose", "card": "B2"}
                original = getattr(owner, method)
                observed = []

                def abort(*args, **kwargs):
                    result = original(*args, **kwargs)
                    if stage in ("reveal", "entry") or args[1] == stage:
                        observed.append((len(self._gift_reveals(game)), game.state.cards[cards["B2"].object_id].zone))
                        raise GameRuleError("Injected fault after committed work")
                    return result

                piles = self._gift_piles(game)
                with patch.object(owner, method, abort):
                    self._gift_reject(game, principal, command)
                self.assertEqual([(1, "library")] if stage == "reveal" else [(3, "battlefield")], observed)
                self.assertEqual(piles, self._gift_piles(game))
                if stage == "reveal":
                    self.assertFalse(self._gift_reveals(game))
                    self.resolve(game)
                self._gift_choose(game, "B2")
                self.assertIsNone(self.resolve(game))
                self._gift_partition(game, "B2")
                self.assertEqual(list(_GIFT_PREFIXES), self._gift_reveals(game))
                self.replay(game, load=True)

    def test_libraryborg_old_readers_and_link_isolation(self):
        from quorune.reveal_until_library_selection_model import GroupedRevealReceipt
        from quorune.rules.borg_entry_setting import BorgEntrySetting, plan_entry
        from quorune.semantic_choices.intent_replacement import validate_semantic_intent_identity
        from quorune.semantic_choices.zone_move_identity import zone_move_intent_identity
        from quorune.semantic_runtime.borg_return_intent import library_assimilation_intent

        game, item, cards = self._gift_pending()
        receipt = GroupedRevealReceipt.from_dict(item.context["grouped_reveal_receipt"])
        intent = library_assimilation_intent(receipt, "B2")
        kind, value = zone_move_intent_identity(intent)
        self.assertEqual("library_assimilation", kind)
        self.assertEqual(value, validate_semantic_intent_identity(kind, value))
        self.assertNotIn("link", value)
        with self.assertRaises(ValueError):
            validate_semantic_intent_identity("borg_assimilation_return", value)
        for zone in ("graveyard", "exile"):
            with self.subTest(origin=zone):
                with self.assertRaises(ValueError):
                    replace(intent, expected_zones=(zone,))
                with self.assertRaises(ValueError):
                    validate_semantic_intent_identity(kind, {**value, "expected_zones": [zone]})
        with self.assertRaises(ValueError):
            plan_entry(SimpleNamespace(origin="library", card=cards["B2"]), BorgEntrySetting(item.ref))
        for field, change in (("new_controller", "B"), ("expected_zone_change_counter", 1),
                              ("object_ref", "B0"), ("effect_entry_counters", []), ("link", {})):
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_semantic_intent_identity(kind, {**value, field: change})
        self._gift_choose(game, "B2")
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_libraryborg_source_and_dependency_controls(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.card_programs.validation import program_source_is_current
        from quorune.rules.reveal_until_library_selection_shapes import grouped_assimilation_program_dependencies

        game, spell, _ = self._gift_scene()
        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
        self.assertTrue(program_source_is_current(self.db, program))
        self.assertEqual(_GIFT_DEPENDENCIES, set(grouped_assimilation_program_dependencies(program)))
        profile = "commander_review"

        def strict(candidate):
            return bind_semantic_program_runtime(candidate, capability_registry=self.registry, profile=profile)["strict"]

        self.assertTrue(strict(program))
        record = self.db.by_oracle_id(_GIFT_ID)
        self.assertTrue(compile_oracle_card(record, capability_registry=None).material_residuals)
        for key in sorted(_GIFT_DEPENDENCIES):
            with self.subTest(withdrawn=key):
                self._GiftFixture.assert_shared_capability_required(self, spell.oracle_id, key)
                remaining = [c for c in program.capability_dependencies if c != key]
                self.assertNotEqual(len(remaining), len(program.capability_dependencies))
                closure = self.registry.closure(remaining, profile=profile)
                self.assertFalse(strict(replace(program, capability_dependencies=remaining,
                                                capability_closure=closure.to_dict())))
        self.assertFalse(strict(replace(program, coverage=())))
        for field, value in (("schema_version", 6), ("grouped_assimilation", True), ("player", "B"),
                             ("stop_count", 2), ("origin", "exile"), ("optional", True)):
            with self.subTest(field=field):
                self.assertFalse(strict(replace(program, effects=[{**_GIFT_DESCRIPTOR, field: value}])))
        shortened = replace(program, provenance={**program.provenance, "source_span": {"start": 0, "end": 10, "line": 1}})
        self.assertFalse(strict(shortened))
        for face in (None, "back", "Front", 1, ["front"]):
            candidate = deepcopy(program)
            if face is None:
                candidate.provenance.pop("face_id")
            else:
                candidate.provenance["face_id"] = face
            with self.subTest(face=face), self.assertRaises(ValueError):
                grouped_assimilation_program_dependencies(candidate)
        missing = deepcopy(program)
        missing.provenance.clear()
        with self.assertRaises(ValueError):
            grouped_assimilation_program_dependencies(missing)
        mismatched = deepcopy(program)
        mismatched.ability_id = "spell:back"
        with self.assertRaises(ValueError):
            grouped_assimilation_program_dependencies(mismatched)
        self.assertIsNotNone(compile_selection("Reveal cards from the top of your library until you reveal a "
                                                "nonland card, then put all cards revealed this way into your hand."))

    def test_libraryborg_mutation_and_legacy_controls(self):
        from quorune.rules.p2_sa_04 import resolve_gift_of_perfection
        from quorune.rules import borg_entry_setting, library_selection
        from quorune import reveal_until_library_selection_model as model

        legacy = resolve_gift_of_perfection(
            {"B": [{"id": "printed", "type_line": "Creature — Bear"}]}, caster="A", chosen_opponent="B", rng_seed=1,
        )
        self.assertEqual("printed", legacy.assimilated.card_id)
        with patch("quorune.rules.p2_sa_04.resolve_gift_of_perfection",
                   side_effect=AssertionError("Legacy example was executed")):
            game, card, _ = self._gift_complete("C1")
            self.assertEqual({"borg"}, game.engine._effective_type_parts(card)[1])
            self._gift_partition(game, "C1")

        original = model.read_reveal_rows

        def second(entries, **kwargs):
            return original(entries, **{**kwargs, "stop_count": 2})

        from quorune.semantic_choices.reveal_until_library_selection import _scan_opponents

        mutated, spell, _ = self._gift_scene()
        item = self._gift_cast(mutated, spell)
        def endpoints():
            receipt, _ = _scan_opponents(mutated.engine, item)
            return [tuple(row.ref for row in group.rows) for group in receipt.groups]

        self.assertEqual(list(_GIFT_PREFIXES), endpoints())
        with patch.object(model, "read_reveal_rows", second):
            self.assertEqual(("C0", "C1", "C2"), endpoints()[1])
            self.assertNotEqual(list(_GIFT_PREFIXES), endpoints())

        for field, value in (("player", "$opponent"), ("origin", "graveyard")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                model.validate_grouped_assimilation_effect({**_GIFT_DESCRIPTOR, field: value})
        for owner, operation in ((library_selection, "commit_random_library_bottom_order"),
                                 (borg_entry_setting, "_commit_borg_type_effect")):
            with self.subTest(omission=operation):
                pending, _, cards = self._gift_pending()
                with patch.object(owner, operation, return_value=None) as omitted:
                    self._gift_choose(pending, "C1")
                    self.assertIsNone(self.resolve(pending))
                self.assertTrue(omitted.called)
                if owner is library_selection:
                    with self.assertRaises(AssertionError):
                        self._gift_partition(pending, "C1")
                else:
                    live = pending.state.cards[cards["C1"].object_id]
                    self.assertNotIn("borg", pending.engine._effective_type_parts(live)[1])

    def test_libraryborg_transport_authority_and_event_log(self):
        from quorune.record import authoritative_state_hash

        game, _, cards = self._gift_pending()
        principal = "pilot:A"
        captured = game.engine.permissions.capability_for(principal).token
        restored = self.replay(game, load=True)
        current = restored.engine.permissions.capability_for(principal).token
        self.assertNotEqual(captured, current)
        self._gift_options(restored, "A", ("B2", "C1"))
        for label, token in (("forged", "invalid-gift-decision"), ("stale", captured)):
            with self.subTest(authority=label):
                before = authoritative_state_hash(restored.state), deepcopy(restored.commands)
                denied = restored.engine.try_submit(
                    token=token, principal=principal, action="choose", payload={"card": "B2"},
                )
                self.assertFalse(denied.ok)
                self.assertIn("capability", denied.summary.lower())
                self.assertEqual(before, (authoritative_state_hash(restored.state), restored.commands))
                self.assertEqual(current, restored.engine.permissions.capability_for(principal).token)
                self._gift_options(restored, "A", ("B2", "C1"))

        def logs(viewer, stage):
            packet = restored.packet(viewer, full=True, cursor_key=f"gift-{stage}-{viewer}")
            events = packet["events"]
            reveals = [e for e in events if e["c"] == "library.reveal"]
            self.assertEqual(3, len(reveals))
            body = json.dumps(events)
            for ref in ("A0", "B3", "C2"):
                self.assertNotIn(json.dumps(ref), body)
                self.assertNotIn(cards[ref].object_id, body)
            return events, reveals

        before = {viewer: logs(viewer, "choice")[1] for viewer in _GIFT_VIEWERS}
        last = restored.state.event_sequence
        self._gift_choose(restored, "B2")
        self.assertIsNone(self.resolve(restored))
        self._gift_partition(restored, "B2")
        for viewer in _GIFT_VIEWERS:
            events, published = logs(viewer, "settled")
            self.assertEqual(before[viewer], published)
            later = [e for e in events if e["id"] > last]
            self.assertTrue(later)
            body = json.dumps(later)
            for ref in ("B0", "B1", "C0", "C1", "D0", "D1"):
                self.assertNotIn(json.dumps(ref), body)
                self.assertNotIn(cards[ref].object_id, body)
            self.assertNotIn(current, body)
        self.replay(restored, load=True)

    def test_libraryborg_protected_opponent_without_hexproof(self):
        from quorune.target_protection import TargetProtectionVerdict as Target
        from quorune.target_protection_engine_adapter import target_protection_verdict_for_row

        game, spell, cards = self._gift_scene()

        def target_verdict():
            return target_protection_verdict_for_row(
                game.engine, acting_controller="A", source_ref=spell.ref,
                row={"category": "player", "ref": "B"},
            )

        self.assertIs(Target.ALLOWED, target_verdict())
        game.state.players["B"].stats["protection_from_everything_until_next_turn"] = True
        self.assertIs(Target.PLAYER_PROTECTION, target_verdict())
        self.checkpoint(game)
        self._gift_cast(game, spell)
        self.resolve(game)
        self._gift_options(game, "A", ("B2", "C1"))
        self.assertEqual(list(_GIFT_PREFIXES), self._gift_reveals(game))
        self._gift_reject(game, "pilot:B", {"action_id": "choose", "card": "B2"})
        self._gift_choose(game, "B2")
        self.assertIsNone(self.resolve(game))
        card = game.state.cards[cards["B2"].object_id]
        self.assertEqual(("battlefield", "B", "A"), (card.zone, card.owner, card.controller))
        self.assertIs(Target.PLAYER_PROTECTION, target_verdict())
        self._gift_partition(game, "B2")
        self.replay(game, load=True)

    def test_libraryborg_registered_grouped_owner_and_dependency_binding(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.capabilities import load_default_capability_registry

        game, spell, _ = self._gift_scene()
        key = "spell.library.reveal_creature_assimilate_borg_bottom_random"
        live = load_default_capability_registry()
        owner = live.capability(key)
        self.assertEqual((key, 2, "trusted"), (owner["id"], owner["version"], owner["status"]))
        self.assertCountEqual(_GIFT_DEPENDENCIES - {key}, owner["dependencies"])
        self.assertEqual(live.fingerprint, self.registry.fingerprint)
        self.assertEqual(live.evidence_fingerprint, self.registry.evidence_fingerprint)
        self.assertCountEqual((
            "quorune.compiler.reveal_until_library_selection_templates.reveal_until_library_selection_effect_template",
            "quorune.reveal_until_library_selection_model.grouped_assimilation_effect",
            "quorune.reveal_until_library_selection_model.validate_grouped_assimilation_effect",
            "quorune.reveal_until_library_selection_model.GroupedRevealPrefix",
            "quorune.reveal_until_library_selection_model.GroupedRevealReceipt",
            "quorune.rules.reveal_until_library_selection_shapes.reveal_until_library_selection_node_capabilities",
            "quorune.rules.reveal_until_library_selection_shapes.grouped_assimilation_program_dependencies",
            "quorune.card_programs.event_subscription_requirements.collect_bound_result_runtime_requirements",
            "quorune.semantic_choices.reveal_until_library_selection.RevealUntilLibrarySelectionHandler",
            "quorune.semantic_choices.reveal_until_library_selection.prepare_grouped_assimilation",
            "quorune.semantic_choices.reveal_until_library_selection.validate_grouped_assimilation",
            "quorune.semantic_choices.reveal_until_library_selection.finish_grouped_assimilation",
            "quorune.semantic_runtime.borg_return_intent.LibraryAssimilationIntent",
            "quorune.semantic_runtime.borg_return_intent.library_assimilation_intent",
            "quorune.semantic_runtime.borg_return_intent.validate_library_assimilation_identity",
            "quorune.rules.borg_assimilation.require_revealed_entry_card",
            "quorune.rules.borg_entry_setting.LibraryBorgEntrySetting",
            "quorune.rules.borg_entry_setting.plan_library_entry",
            "quorune.rules.borg_entry_setting.commit_library_assimilation",
            "quorune.rules.borg_entry_setting.commit_entry",
            "quorune.rules.borg_entry_setting._borg_type_effect",
            "quorune.rules.borg_entry_setting.borg_type_operations",
        ), owner["implementation_components"])
        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)

        def strict(candidate):
            return bind_semantic_program_runtime(candidate, capability_registry=live,
                                                 profile="commander_review")["strict"]

        self.assertTrue(strict(program))
        self.assertEqual([_GIFT_DESCRIPTOR], list(program.effects))
        for defect, effects in (
            ("removed", []),
            ("duplicate", [_GIFT_DESCRIPTOR, _GIFT_DESCRIPTOR]),
            ("old", [{**_GIFT_DESCRIPTOR, "schema_version": 1}]),
            ("unmarked", [{k: v for k, v in _GIFT_DESCRIPTOR.items() if k != "grouped_assimilation"}]),
        ):
            with self.subTest(grouped_program=defect):
                self.assertFalse(strict(replace(program, effects=effects)))
                self.assertFalse(strict(replace(program, effects=effects, coverage=())))
        self.assertTrue(strict(program))

    def test_libraryborg_transform_front_is_not_back_creature(self):
        from quorune import characteristic_evaluation_host as facts

        name = "Autumnal Gloom // Ancient of the Equinox"
        game, spell, cards = self._gift_scene(libraries={"B": (name, "Grizzly Bears", "Memnite")})
        printed = self.db.by_oracle_id(cards["B0"].oracle_id)
        self.assertEqual(("245aa786-d607-414f-ab55-b003b2b9faf4", "transform"),
                         (printed.oracle_id, printed.layout))
        front, back = printed.faces
        self.assertEqual("Enchantment", front["type_line"])
        self.assertIn("Creature", back["type_line"])
        before = cards["B0"].logical_object_id
        self._gift_cast(game, spell)
        observed = []
        read = facts.read_library_choice_facts

        def watch(host, card, fields):
            observed.append(card.ref)
            self.assertNotIn(card.ref, ("A0", "B2", "C2"))
            facts_for_card = read(host, card, fields)
            if card.ref == "B0":
                self.assertEqual("Enchantment", facts_for_card["type_line"])
            return facts_for_card

        with patch.object(facts, "read_library_choice_facts", side_effect=watch):
            self.resolve(game)
            self._gift_options(game, "A", ("B1", "C1"))
            self.assertEqual([("B0", "B1"), ("C0", "C1"), ("D0", "D1")], self._gift_reveals(game))
            self._gift_reject(game, "pilot:A", {"action_id": "choose", "card": "B0"})
            self._gift_choose(game, "B1")
        self.assertEqual({"B0", "B1", "C0", "C1", "D0", "D1"}, set(observed))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("B2", "B0"), self._gift_piles(game)["B"])
        self.assertEqual(before, game.state.cards[cards["B0"].object_id].logical_object_id)
        self.assertEqual("battlefield", game.state.cards[cards["B1"].object_id].zone)
        self.replay(game, load=True)

    def test_libraryborg_historical_descriptor_readers(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.rules.borg_assimilation import AssimilationLink, AssimilationSubject, pair
        from quorune.rules.borg_entry_setting import BorgEntrySetting
        from quorune.semantic_choices.borg_assimilation import assimilation_return
        from quorune.semantic_choices.intent_replacement import validate_semantic_intent_identity
        from quorune.semantic_choices.zone_move_identity import zone_move_intent_identity

        # Original controller-only reveal grammar, before grouped assimilation.
        old = {"op": "reveal_until_library_selection", "schema_version": 1, "player": "A",
               "stop_count": 1, "selection": "matching", "selected_destination": "hand",
               "entry_tapped": False, "remainder_destination": "graveyard", "remainder_order": "chosen",
               "predicate_groups": [[ObjectQuerySpec(zones=("library",), types_any=("land",)).to_dict()]]}
        query, rows = query_rows([(("creature",), ()), (("land",), ()), (("land",), ())])
        fixed = fixed_selection_after_reveal_until(json.loads(json.dumps(old)), query)
        self.assertEqual([row.ref for row in rows[:2]], query.inspected)
        self.assertEqual((2, "all_matching"), (fixed["look_count"], fixed["selection_policy"]))
        archived = {"schema_version": 1, "source_ref": "original-cube"}
        self.assertEqual(archived, BorgEntrySetting.from_dict(archived).to_dict())
        source = ContinuousObjectIdentity("original-cube", "original-cube@1")
        link = AssimilationLink(source, pair("model", "front", 2))
        row = ObjectQueryResult(object_id="B", ref="card-B", printed_name="Myr B", owner="B",
                                controller="B", zone="exile", types=("creature",), logical_object_id="B@1")
        intent = assimilation_return("A", row, link, "original-cube", subject=AssimilationSubject.CUBE_CREATURE)
        kind, identity = zone_move_intent_identity(intent)
        self.assertEqual("borg_assimilation_return", kind)
        self.assertEqual(["exile"], identity["expected_zones"])
        self.assertEqual(link.ability_pair, identity["linked_pair"])
        serialized = json.loads(json.dumps(identity))
        self.assertEqual(identity, validate_semantic_intent_identity(kind, serialized))
        with self.assertRaises(ValueError):
            validate_semantic_intent_identity("library_assimilation", serialized)
        with self.assertRaises(ValueError):
            BorgEntrySetting.from_dict({**archived, "grouped_reveal_receipt": {}})

    def test_libraryborg_resumed_next_turn_after_replacements(self):
        from quorune.record import authoritative_state_hash

        game, _, cards = self._gift_pending(support=(
            ("scales", "Hardened Scales", "A", "battlefield"),
            ("season", "Doubling Season", "A", "battlefield"),
        ))
        game = self.replay(game, load=True)
        self._gift_choose(game, "C1")
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        first, = (row["id"] for row in options if row["source"] == "scales")
        command = {"action_id": "choose", "replacement": first}
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        self._gift_reject(game, "pilot:A", command)
        self._gift_partition(game, "C1")
        selected = game.state.cards[cards["C1"].object_id]
        self.assertEqual((1, 4), (selected.zone_change_counter, selected.counters["+1/+1"]))
        identity = selected.logical_object_id
        self.assertEqual("A", game.state.active_player)
        game = self.replay(game, load=True)
        self._GiftFixture.until(self, game, lambda s: s.state.active_player == "B"
                                and s.state.phase == "precombat_main" and s.state.step == "main")
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertEqual("pilot:B", game.pending_principals()[0])
        self.assertEqual("hand", game.state.cards[cards["B3"].object_id].zone)
        again = game.state.cards[selected.object_id]
        self.assertEqual((identity, "battlefield", "A", 4),
                         (again.logical_object_id, again.zone, again.controller, again.counters["+1/+1"]))
        self.assertEqual(list(_GIFT_PREFIXES), self._gift_reveals(game))
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "pass"})
        restored = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))

    def test_libraryborg_prospective_borg_observer(self):
        for subtype, count in (("borg", 2), ("bear", 1)):
            with self.subTest(chosen_type=subtype):
                game, spell, cards = self._gift_scene(
                    support=(("mimic", "Metallic Mimic", "A", "hand"),), mana={"C": 6, "U": 1},
                )
                mimic = cards["mimic"]
                self._GiftFixture.assert_closed(self, game, mimic)
                self.priority(game, "A")
                offer = self.action(game, "A", mimic)
                scenario.accepted_action(self, game.act, "pilot:A",
                                         {"action_id": offer["id"], "pay": "manual", "payment": {"C": 2}})
                self.assertEqual("replacement.order", self.resolve(game).kind)
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                choice, = (row["id"] for row in options if row["id"].endswith(":" + subtype))
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "replacement": choice})
                self.assertIsNone(self.resolve(game))
                live = game.state.cards[mimic.object_id]
                self.assertEqual(subtype, live.annotations["chosen_creature_type"])
                self.assertIn(subtype, game.engine._effective_type_parts(live)[1])
                self.priority(game, "A")
                self._gift_cast(game, spell)
                self.resolve(game)
                self._gift_options(game, "A", ("B2", "C1"))
                self._gift_choose(game, "C1")
                self.assertIsNone(self.resolve(game))
                entered = game.state.cards[cards["C1"].object_id]
                self.assertEqual({"borg"}, game.engine._effective_type_parts(entered)[1])
                self.assertEqual({"+1/+1": count}, entered.counters)
                self.assertEqual(1, entered.zone_change_counter)
                self._gift_partition(game, "C1")
                self.replay(game, load=True)

    def test_libraryborg_printed_trigger_and_physical_clone(self):
        game, spell, cards = self._gift_scene(
            libraries={"A": ("Island", "Plains", "Memnite"), "C": ("Island", "Elvish Visionary", "Dryad Arbor")},
            support=(("clone", "Clone", "A", "hand"),), mana={"C": 7, "U": 2},
        )
        original, clone = cards["C1"], cards["clone"]
        self._GiftFixture.assert_closed(self, game, original)
        self._GiftFixture.assert_closed(self, game, clone)
        self._gift_cast(game, spell)
        self.resolve(game)
        self._gift_options(game, "A", ("B2", "C1"))
        self._gift_choose(game, "C1")
        self.assertEqual(1, self.trigger_count(game, original))
        self.assertEqual("library", game.state.cards[cards["A0"].object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[cards["A0"].object_id].zone)
        self.assertEqual("library", game.state.cards[cards["A1"].object_id].zone)
        self.priority(game, "A")
        self.cast_for(game, "A", clone)
        decision = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        option, = (row["id"] for row in options if original.ref in row["id"]
                   and not row["id"].startswith("decline:"))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "replacement": option})
        self.assertEqual(1, self.trigger_count(game, clone))
        self.assertIsNone(self.resolve(game))
        source, copy = (game.state.cards[obj.object_id] for obj in (original, clone))
        self.assertNotEqual(source.logical_object_id, copy.logical_object_id)
        self.assertEqual(("battlefield", "battlefield"), (source.zone, copy.zone))
        self.assertEqual("Elvish Visionary", game.engine.display_name(copy.object_id))
        self.assertEqual(({"artifact", "creature"}, {"borg"}), game.engine._effective_type_parts(source)[:2])
        self.assertEqual(({"creature"}, {"elf", "shaman"}), game.engine._effective_type_parts(copy)[:2])
        self.assertEqual({"+1/+1": 1}, source.counters)
        self.assertFalse(copy.counters)
        self.assertEqual("hand", game.state.cards[cards["A1"].object_id].zone)
        self.assertEqual(("A2",), self._gift_piles(game)["A"])
        self.replay(game, load=True)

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
