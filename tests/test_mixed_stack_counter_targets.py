from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from types import SimpleNamespace
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quorune.compiler.counter_templates import targeted_counter_effect_template
from quorune.model import StackItem
from quorune.rules.node_capability_shapes import targeted_counter_node_capabilities
from quorune.targets import TargetGroup
import quorune.target_predicates as predicates
from common import ROOT
from fixture_db_support import assert_selected_card_matches_fixture
from inherited_composition_fixture import SelectedCatalogFixture
from scripts.build_test_database import build_fixture_database
import test_life_gain_prohibitions as native
from native_database_fixture import native_database_teardown, finish_bound_native_database


class MixedStackCounterTargetTests(unittest.TestCase):
    def matches(self, text, *, kind='spell', types=('instant',), colors=('U',), supertypes=(), origin=None):
        template = targeted_counter_effect_template(text)
        self.assertIsNotNone(template)
        group = TargetGroup.from_mapping(template.target_schema)
        item = StackItem(stack_id='test',ref='test',kind=kind,controller='B',label='Stack target',
                         context={} if origin is None else {'cast_origin': origin})
        row = dict(ref=item.ref,zone='stack',category='spell' if kind in {'spell','spell_copy'} else 'ability',
            stack_item=item,card=None,stack_source_types={'artifact','creature'})
        return predicates.target_predicate_matches(SimpleNamespace(),group,row,types=set(types),
            supertypes=set(supertypes),colors=set(colors),derived={})

    def test_graveyard_origin_requires_an_actual_cast_not_a_stack_copy(self):
        text = "Counter target spell cast from a graveyard."
        template = targeted_counter_effect_template(text)
        self.assertEqual({"zones": ["stack"], "categories": ["spell"], "source_exclusion": True,
                          "count": 1, "predicate": "spell_from_graveyard"}, template.target_schema)
        for kind in ("spell", "spell_copy", "triggered_ability", "activated_ability"):
            for origin in (None, "graveyard", "hand", "exile", "command"):
                with self.subTest(kind=kind, origin=origin):
                    self.assertEqual((kind, origin) == ("spell", "graveyard"),
                                     self.matches(text, kind=kind, origin=origin))
        for variant in ("your graveyard", "a graveyard this turn", "a graveyard without paying its mana cost"):
            self.assertIsNone(targeted_counter_effect_template(text.replace("a graveyard", variant)))
        forged = {**template.target_schema, "predicate": "spell_from_unknown_zone"}
        self.assertFalse(targeted_counter_node_capabilities(
            effects=template.effects, target_schema=forged, mechanic_ids=template.mechanics))

    def test_mixed_counter_predicates_keep_each_restriction_on_its_own_branch(self):
        consign='Counter target triggered ability or colorless spell.'
        self.assertTrue(self.matches(consign,kind='triggered_ability',colors=('G',)))
        self.assertTrue(self.matches(consign,colors=()))
        self.assertTrue(self.matches(consign,kind='spell_copy',colors=()))
        self.assertFalse(self.matches(consign,kind='activated_ability',colors=()))
        self.assertFalse(self.matches(consign,colors=('U',)))
        noncreature='Counter target activated ability, triggered ability, or noncreature spell.'
        for kind in ('activated_ability','triggered_ability'):
            self.assertTrue(self.matches(noncreature,kind=kind,types=('creature',),colors=('G',)))
        self.assertTrue(self.matches(noncreature,types=('instant',)))
        self.assertFalse(self.matches(noncreature,types=('creature',)))
        legendary='Counter target activated ability, triggered ability, or legendary spell.'
        for kind in ('activated_ability','triggered_ability'):
            self.assertTrue(self.matches(legendary,kind=kind,supertypes=()))
        self.assertTrue(self.matches(legendary,types=('creature',),supertypes=('legendary',)))
        self.assertFalse(self.matches(legendary,types=('creature',),supertypes=()))

    def test_blue_instant_counter_requires_both_properties_on_the_same_spell(self):
        text='Counter target blue instant spell.'
        self.assertTrue(self.matches(text,types=('instant',),colors=('U',)))
        self.assertTrue(self.matches(text,kind='spell_copy',types=('instant',),colors=('U','R')))
        self.assertFalse(self.matches(text,types=('instant',),colors=('R',)))
        self.assertFalse(self.matches(text,types=('sorcery',),colors=('U',)))
        self.assertFalse(self.matches(text,kind='triggered_ability',types=('instant',),colors=('U',)))

    def test_mixed_stack_counter_shapes_reject_category_predicate_and_source_near_misses(self):
        forms=(
            'triggered ability or colorless spell',
            'activated ability, triggered ability, or noncreature spell',
            'activated ability, triggered ability, or legendary spell','blue instant spell')
        for form in forms:
            template=targeted_counter_effect_template('Counter target '+form+'.')
            self.assertIsNotNone(template)
            required=targeted_counter_node_capabilities(effects=template.effects,
                target_schema=template.target_schema,mechanic_ids=template.mechanics)
            self.assertEqual(('stack.counter.effect','target.revalidate_resolution'),required)
            for change in ({'categories':['permanent']},{'predicate':'unknown_stack_union'},
                    {'source_exclusion':False},{'count':True}):
                self.assertFalse(targeted_counter_node_capabilities(effects=template.effects,
                    target_schema={**template.target_schema,**change},mechanic_ids=template.mechanics))
        for text in ('Counter target activated ability from an artifact source you control.',
                'Counter target activated or triggered ability from a noncreature source with mana value 2.',
                'Counter target blue instant spell unless its controller pays {2}. Draw a card.',
                'Counter target legendary activated ability.'):
            self.assertIsNone(targeted_counter_effect_template(text))

    def test_stack_followup_requires_one_bound_target_and_preserves_deferred_operands(self):
        from quorune.compiler.stack_counter_followup import stack_counter_followup_template
        from quorune.oracle_ir import _reviewed_effect_template
        from quorune.rules.stack_counter_followup import (
            STACK_COUNTER_FOLLOWUP_CAPABILITY, STACK_TARGET_CONTROLLER, bound_stack_counter_instructions,
            materialize_stack_counter_followup, stack_counter_followup_node_capabilities,
        )

        def compile_text(value):
            return stack_counter_followup_template(
                value, compile_component=lambda clause: _reviewed_effect_template(clause, card_name='Followup Fixture'),
            )

        _, effects, schema, mechanics = compile_text(
            'Counter target spell. Its controller loses life equal to the number of creatures you control.',
        )
        raw, = effects
        self.assertIn(STACK_COUNTER_FOLLOWUP_CAPABILITY, stack_counter_followup_node_capabilities(
            effects=effects, target_schema=schema, mechanic_ids=mechanics,
        ))
        calls = []

        def resolve(reference):
            calls.append(reference)
            return {'$target.0': 'S7', STACK_TARGET_CONTROLLER: 'C'}[reference]

        bound = materialize_stack_counter_followup(raw, resolve=resolve)
        counter, loss = bound_stack_counter_instructions(bound, active_seats=('A', 'B', 'C'))
        self.assertEqual(['$target.0', STACK_TARGET_CONTROLLER], calls)
        self.assertEqual({'op': 'counter_stack_target', 'stack': 'S7'}, counter)
        self.assertEqual('C', loss['player'])
        self.assertEqual(raw['followups'][0]['amount'], loss['amount'])
        self.assertEqual({'op': raw['op'], 'stack': None}, materialize_stack_counter_followup(raw, resolve=lambda _: None))
        for forged in ({**raw, 'schema_version': True}, {**raw, 'stack': '$target.1'},
                       {**raw, 'followups': [{**raw['followups'][0], 'player': '$controller'}]}):
            self.assertEqual((), stack_counter_followup_node_capabilities(
                effects=(forged,), target_schema=schema, mechanic_ids=mechanics,
            ))
        for near in ('Counter target spell. If it was countered this way, its controller mills two cards.',
                     'Counter target spell. Its owner draws a card.',
                     'Counter target spell. Its controller mills two cards. Draw a card.'):
            self.assertIsNone(compile_text(near))

    def test_three_spell_type_unions_do_not_merge_with_other_stack_domains(self):
        for name, allowed, excluded in (
            ('artifact, creature, or planeswalker', ('artifact', 'creature', 'planeswalker'), 'instant'),
            ('enchantment, instant, or sorcery', ('enchantment', 'instant', 'sorcery'), 'creature'),
        ):
            text = 'Counter target ' + name + ' spell.'
            template = targeted_counter_effect_template(text)
            self.assertEqual(['spell'], template.target_schema['categories'])
            self.assertEqual(list(allowed), template.target_schema['types_any'])
            group = TargetGroup.from_mapping(template.target_schema)
            self.assertTrue(all(group.matches_type_characteristics(types=(kind,), subtypes=(), supertypes=()) for kind in allowed))
            self.assertFalse(group.matches_type_characteristics(types=(excluded,), subtypes=(), supertypes=()))
            forged = {**template.target_schema, 'types_any': [*allowed, excluded]}
            self.assertEqual((), targeted_counter_node_capabilities(
                effects=template.effects, target_schema=forged, mechanic_ids=template.mechanics,
            ))

    def test_spell_unions_keep_qualifiers_on_one_axis(self):
        for label, field, values in (
            ("white", "colors_any", ["W"]),
            ("black", "colors_any", ["B"]),
            ("enchantment", "types_any", ["enchantment"]),
            ("creature or sorcery", "types_any", ["creature", "sorcery"]),
            ("white or black", "colors_any", ["W", "B"]),
            ("Spirit or Arcane", "subtypes_any", ["spirit", "arcane"]),
        ):
            template = targeted_counter_effect_template(f"Counter target {label} spell.")
            self.assertEqual({"zones": ["stack"], "categories": ["spell"], "count": 1,
                              "source_exclusion": True, field: values}, template.target_schema)
            forged = {**template.target_schema, field: values + ["unknown"]}
            self.assertFalse(targeted_counter_node_capabilities(
                effects=template.effects, target_schema=forged, mechanic_ids=template.mechanics))
        self.assertIsNone(targeted_counter_effect_template("Counter target white and black spell."))

    def test_accepting_every_mixed_stack_predicate_is_detected(self):
        method='test_mixed_counter_predicates_keep_each_restriction_on_its_own_branch'
        with patch.object(predicates,'target_predicate_matches',return_value=True):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()


class MixedStackCounterRuntimeTests(SelectedCatalogFixture, unittest.TestCase):
    register_fixture_cards_on_add=True
    session=native.LifeGainProhibitionRuntimeTests.session
    add=native.LifeGainProhibitionRuntimeTests.add
    prepare=native.LifeGainProhibitionRuntimeTests.prepare
    checkpoint=native.LifeGainProhibitionRuntimeTests.checkpoint
    resolve=native.LifeGainProhibitionRuntimeTests.resolve
    replay=native.LifeGainProhibitionRuntimeTests.replay
    private_replay=native.LifeGainProhibitionRuntimeTests.private_replay
    priority=native.LifeGainProhibitionRuntimeTests.priority
    actions=native.LifeGainProhibitionRuntimeTests.actions
    cast=native.LifeGainProhibitionRuntimeTests.cast
    reject=native.LifeGainProhibitionRuntimeTests.reject
    binding=native.LifeGainProhibitionRuntimeTests.binding
    activation_command=native.LifeGainProhibitionRuntimeTests.activation_command
    activate=native.LifeGainProhibitionRuntimeTests.activate
    resume=native.LifeGainProhibitionRuntimeTests.resume
    settle=native.LifeGainProhibitionRuntimeTests.settle

    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();path=Path(cls.temp.name)/'mixed-stack-counters.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/mixed-stack-counter-cards.json',
            ROOT/'tests/fixtures/activated-stack-color-type.json',
            ROOT/'tests/fixtures/spell-union-counters.json'],path)
        finish_bound_native_database(cls, path, deck_name='Mixed stack counter targets')

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def setUp(self):
        if self._testMethodName.startswith("test_graveyard_counter_"):
            assert_selected_card_matches_fixture(self, "Laquatus's Disdain")
            self.use_selected_catalog()

    def fixture(self,seed,name,*,private_name="Generic Bound Growth"):
        s=self.session(seed);counter=self.add(s.engine,name,zone='hand')
        self.assertIs(s.engine.card_db, self.db)
        private=self.add(s.engine,private_name,seat='C',zone='hand')
        self.add(s.engine,'Vedalken Orrery',seat='B')
        s.state.players['B'].mana_pool.update({'C':12,'U':8,'R':4,'G':4})
        return s,counter,private

    def counter(self,s,card,target,*,payment=None,sacrifice=None,replicate=None):
        self.priority(s,'A')
        row=next((row for row in self.actions(s) if row['id']=='cast:'+card.ref),None)
        self.assertIsNotNone(row,card.printed_name)
        self.assertTrue(self.binding(s,card)['strict_capability_ready'])
        command={'action_id':row['id'],'targets':[target],'pay':'auto'}
        options=row['cost_options']
        if sacrifice is not None:
            option=next(option for option in options if 'sacrifice_cards' in option.get('choice_schema',{}))
            command.update(cost_option=option['id'],sacrifice_cards=[sacrifice.ref])
        elif replicate is not None:
            option=next(option for option in options if '+replicate:' in option['id'])
            command.update(cost_option=option['id'],replicate_count=replicate)
        elif card.printed_name=="Louisoix's Sacrifice":
            option=next(option for option in options if not option.get('choice_schema'))
            command['cost_option']=option['id']
        elif card.printed_name=='Guttural Response' and payment is not None:
            color=next(iter(payment))
            option=next(option for option in options if option['requirements'].get(color)==1)
            command['cost_option']=option['id']
        else:
            option=next((option for option in options if option['id']=='normal'),options[0])
            command['cost_option']=option['id']
        if payment is not None:command.update(pay='manual',payment=payment)
        self.reject(s,command,seat='D')
        result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)

    def test_activated_color_and_type_counters_reject_an_unrelated_spell_before_payment(self):
        # CR 602.2, 701.5. A spell lower on the stack remains targetable.
        for index, (name, cost, target_name, payment, tap) in enumerate((
            ("Lifeforce", {"G": 2}, "Putrid Goblin", {"B": 1, "C": 1}, False),
            ("Order of the Sacred Torch", {}, "Putrid Goblin", {"B": 1, "C": 1}, True),
            ("Stromgald Cabal", {}, "Isamaru, Hound of Konda", {"W": 1}, True),
            ("Arenson's Aura", {"C": 3, "U": 2}, "Control Magic", {"C": 2, "U": 2}, False),
            ("Teferi's Care", {"C": 3, "U": 2}, "Control Magic", {"C": 2, "U": 2}, False),
        )):
            with self.subTest(name=name):
                s = self.session(115100650 + index)
                source = self.add(s.engine, name)
                self.add(s.engine, "Vedalken Orrery", seat="B")
                victim = self.add(s.engine, "Grizzly Bears", seat="D")
                spell = self.add(s.engine, target_name, seat="B", zone="hand")
                other = self.add(s.engine, "Ornithopter", seat="B", zone="hand")
                private = self.add(s.engine, "Generic Bound Growth", seat="C", zone="hand")
                self.assertTrue(self.binding(s, source)["strict_capability_ready"])
                self.prepare(s, mana=cost)
                s.state.players["B"].mana_pool.update(payment)
                self.checkpoint(s)
                self.cast(s, spell, [victim.ref] if target_name == "Control Magic" else [], seat="B", payment=payment)
                legal = s.state.stack[-1].ref
                self.cast(s, other, seat="B", payment={})
                illegal = s.state.stack[-1].ref
                command = self.activation_command(s, source, targets=[legal])
                self.reject(s, {**command, "targets": [illegal]})
                self.reject(s, command, seat="D")
                life = s.state.players["A"].life
                accepted = scenario.accepted_action(self, s.act, "pilot:A", command)
                self.assertEqual(life - int(tap), s.state.players["A"].life)
                self.assertEqual(tap, s.state.cards[source.object_id].tapped)
                s = self.resume(s)
                self.assertIsNone(self.settle(s))
                self.assertEqual("graveyard", s.state.cards[spell.object_id].zone)
                self.assertEqual("battlefield", s.state.cards[other.object_id].zone)
                self.assertEqual("D", s.state.cards[victim.object_id].controller)
                self.private_replay(s, private)

    def test_graveyard_counter_draws_only_when_its_target_remains_legal(self):
        from quorune.oracle_ir import compile_oracle_card

        name = "Laquatus's Disdain"
        source = self.db.lookup(name, fuzzy=False)
        self.assertEqual("68f330ca-8279-46c5-900d-a9b443676104", source.oracle_id)
        ir = compile_oracle_card(source, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(["counter_stack_target", "draw"],
                         [effect["op"] for node in ir.faces[0].nodes for effect in node.effects])
        for i, case in enumerate(("countered", "absent", "uncounterable", "ordinary permission")):
            with self.subTest(case=case):
                s, counter, private = self.fixture(115100810 + i, name, private_name="Forest")
                protected = case == "uncounterable"
                ordinary = case == "ordinary permission"
                target_name = "Supreme Verdict" if protected else "Gravecrawler" if ordinary else "Think Twice"
                target = self.add(s.engine, target_name, seat="B", zone="graveyard")
                if ordinary:
                    self.add(s.engine, "Walking Corpse", seat="B")
                    s.state.players["B"].mana_pool.update(B=1)
                if protected:
                    grant = self.add(s.engine, "Flashback", seat="B", zone="hand")
                    s.state.players["B"].mana_pool.update(W=2)
                    witness = self.add(s.engine, "Grizzly Bears", seat="C")
                if case == "absent":
                    response = self.add(s.engine, "Counterspell", seat="C", zone="hand")
                    s.state.players["C"].mana_pool.update(U=2)
                price = {"C": 1, "U": 1}
                scenario.prepare_checkpoint(self, s, mana=price)
                command = {"action_id": "cast:" + counter.ref, "targets": [], "pay": "auto"}
                self.reject(s, command)
                if protected:
                    self.cast(s, grant, [target.ref], seat="B", payment={"R": 1})
                    self.assertIsNone(self.settle(s))
                self.cast(s, target, seat="B")
                original = s.state.stack[-1]
                self.assertEqual("graveyard", original.context["cast_origin"])
                libraries = {seat: len(s.state.players[seat].zones["library"]) for seat in "ABCD"}
                self.priority(s, "A")
                self.reject(s, {**command, "targets": [target.ref]})
                self.counter(s, counter, original.ref, payment=price)
                self.assertEqual(libraries["A"], len(s.state.players["A"].zones["library"]))
                hand = set(s.state.players["A"].zones["hand"])
                if case == "absent":
                    self.cast(s, response, [original.ref], seat="C", payment={"U": 2})
                s = self.resume(s)
                self.assertIs(s.engine.card_db, self.db)
                self.assertIsNone(self.settle(s))
                self.assertEqual("graveyard" if ordinary else "exile", s.state.cards[target.object_id].zone)
                self.assertEqual("graveyard", s.state.cards[counter.object_id].zone)
                if protected:
                    self.assertEqual("graveyard", s.state.cards[witness.object_id].zone)
                drawn = set(s.state.players["A"].zones["hand"]) - hand
                self.assertEqual(0 if case == "absent" else 1, len(drawn))
                libraries["A"] -= int(case != "absent")
                self.assertEqual(libraries, {seat: len(s.state.players[seat].zones["library"]) for seat in "ABCD"})
                for object_id in drawn:
                    for seat in "BCD":
                        self.assertNotIn(s.state.cards[object_id].ref, json.dumps(s.packet("pilot:" + seat, full=True)))
                self.private_replay(s, private)

    def test_graveyard_counter_rejects_a_flashback_spell_cast_from_hand(self):
        s, counter, private = self.fixture(115100814, "Laquatus's Disdain", private_name="Forest")
        target = self.add(s.engine, "Think Twice", seat="B", zone="hand")
        scenario.prepare_checkpoint(self, s, mana={"C": 1, "U": 1})
        self.cast(s, target, seat="B", payment={"C": 1, "U": 1})
        original = s.state.stack[-1]
        self.assertEqual("hand", original.context["cast_origin"])
        self.priority(s, "A")
        self.reject(s, {"action_id": "cast:" + counter.ref, "targets": [original.ref], "pay": "auto"})
        before = {seat: len(s.state.players[seat].zones["library"]) for seat in "AB"}
        self.assertIsNone(self.settle(s))
        self.assertEqual("hand", s.state.cards[counter.object_id].zone)
        self.assertEqual("graveyard", s.state.cards[target.object_id].zone)
        before["B"] -= 1
        self.assertEqual(before, {seat: len(s.state.players[seat].zones["library"]) for seat in "AB"})
        self.private_replay(s, private)

    def test_psychic_strike_mills_after_ordinary_and_protected_counter_attempts(self):
        for i, (name, payment, zone) in enumerate((
            ('Opt', {'U': 1}, 'graveyard'), ('Carnage Tyrant', {'C': 4, 'G': 2}, 'battlefield'),
        )):
            with self.subTest(target=name):
                s, counter, private = self.fixture(115100250 + i, 'Psychic Strike')
                target = self.add(s.engine, name, seat='B', zone='hand')
                self.assertTrue(self.binding(s, target)['strict_capability_ready'])
                scenario.prepare_checkpoint(self, s, mana={'C': 1, 'U': 1, 'B': 1})
                self.cast(s, target, seat='B', payment=payment)
                libraries = {seat: len(s.state.players[seat].zones['library']) for seat in 'ABCD'}
                self.counter(s, counter, s.state.stack[-1].ref, payment={'C': 1, 'U': 1, 'B': 1})
                self.assertIsNone(self.settle(s))
                self.assertEqual(zone, s.state.cards[target.object_id].zone)
                libraries['B'] -= 2
                self.assertEqual(libraries, {seat: len(s.state.players[seat].zones['library']) for seat in 'ABCD'})
                self.private_replay(s, private)

    def test_countermand_skips_followup_when_its_original_stack_target_disappears(self):
        for i, (name, payment) in enumerate((('Countermand', {'C': 2, 'U': 2}), ('Dream Fracture', {'C': 1, 'U': 2}))):
            with self.subTest(card=name):
                s, counter, private = self.fixture(115100252 + i, name)
                target = self.add(s.engine, 'Opt', seat='B', zone='hand')
                response = self.add(s.engine, 'Counterspell', seat='C', zone='hand')
                s.state.players['C'].mana_pool.update({'U': 2})
                scenario.prepare_checkpoint(self, s, mana=payment)
                self.cast(s, target, seat='B', payment={'U': 1})
                target_ref = s.state.stack[-1].ref
                libraries = {seat: len(s.state.players[seat].zones['library']) for seat in 'AB'}
                self.counter(s, counter, target_ref, payment=payment)
                self.cast(s, response, [target_ref], seat='C', payment={'U': 2})
                self.assertIsNone(self.settle(s))
                self.assertEqual(libraries, {seat: len(s.state.players[seat].zones['library']) for seat in 'AB'})
                self.assertEqual('graveyard', s.state.cards[target.object_id].zone)
                self.assertEqual('graveyard', s.state.cards[counter.object_id].zone)
                self.private_replay(s, private)

    def test_dismal_failure_discard_choice_belongs_to_the_countered_objects_controller(self):
        s, counter, private = self.fixture(115100253, 'Dismal Failure')
        target = self.add(s.engine, 'Opt', seat='B', zone='hand')
        hidden = self.add(s.engine, 'Fugitive Wizard', seat='B', zone='hand', ref='bound-discard-choice')
        scenario.prepare_checkpoint(self, s, mana={'C': 2, 'U': 2})
        self.cast(s, target, seat='B', payment={'U': 1})
        self.counter(s, counter, s.state.stack[-1].ref, payment={'C': 2, 'U': 2})
        decision = self.resolve(s)
        self.assertIsNotNone(decision)
        self.assertEqual(['pilot:B'], s.pending_principals())
        self.assertEqual('graveyard', s.state.cards[target.object_id].zone)
        self.assertIn(hidden.ref, json.dumps(s.packet('pilot:B', full=True)))
        for seat in 'ACD':
            self.assertNotIn(hidden.ref, json.dumps(s.packet('pilot:' + seat, full=True)))
        command = {'action_id': 'choose', 'cards': [hidden.ref]}
        self.reject(s, command, seat='A')
        s = self.replay(s, load=True)
        result = scenario.accepted_action(self, s.act, 'pilot:B', command)
        self.assertIsNone(self.settle(s))
        self.assertEqual('graveyard', s.state.cards[hidden.object_id].zone)
        self.private_replay(s, private)

    def test_deny_the_witch_counts_resolvers_creatures_and_binds_an_ability_controller(self):
        for count in (0, 2):
            with self.subTest(creatures=count):
                s, counter, private = self.fixture(115100254 + count, 'Deny the Witch')
                rod = self.add(s.engine, 'Rod of Ruin', seat='B')
                for i in range(count):
                    self.add(s.engine, 'Fugitive Wizard', ref=f'counter-query-creature-{i}')
                scenario.prepare_checkpoint(self, s, mana={'C': 1, 'W': 1, 'U': 1, 'B': 1})
                self.activate(s, rod, seat='B', targets=['C'])
                self.assertEqual('activated_ability', s.state.stack[-1].kind)
                self.counter(s, counter, s.state.stack[-1].ref, payment={'C': 1, 'W': 1, 'U': 1, 'B': 1})
                self.assertIsNone(self.settle(s))
                self.assertEqual([40, 40 - count, 40, 40], [s.state.players[seat].life for seat in 'ABCD'])
                self.private_replay(s, private)

    def test_dream_fracture_draws_for_the_stack_controller_then_the_resolver(self):
        s, counter, private = self.fixture(115100255, 'Dream Fracture')
        target = self.add(s.engine, 'Opt', seat='B', zone='hand')
        scenario.prepare_checkpoint(self, s, mana={'C': 1, 'U': 2})
        self.cast(s, target, seat='B', payment={'U': 1})
        self.counter(s, counter, s.state.stack[-1].ref, payment={'C': 1, 'U': 2})
        hands = {seat: set(s.state.players[seat].zones['hand']) for seat in 'ABCD'}
        event_start = len(s.state.events)
        self.assertIsNone(self.settle(s))
        self.assertEqual(['B', 'A'], [event.actor for event in s.state.events[event_start:] if event.code == 'card.draw'])
        for seat in 'AB':
            drawn, = set(s.state.players[seat].zones['hand']) - hands[seat]
            ref = s.state.cards[drawn].ref
            for other in 'ABCD':
                self.assertEqual(seat == other, ref in json.dumps(s.packet('pilot:' + other, full=True)))
        self.assertEqual('graveyard', s.state.cards[target.object_id].zone)
        self.private_replay(s, private)

    def test_counter_followup_withdrawal_and_omitted_compiler_rule_are_detected(self):
        from quorune.oracle_ir import compile_oracle_card
        from capability_evidence_support import build_verified_capability_registry

        record = self.db.lookup('Psychic Strike')

        def witness():
            self.assertEqual('exact', compile_oracle_card(record, capability_registry=self.registry).status)

        witness()
        with patch('quorune.compiler.stack_counter_followup.stack_counter_followup_template', return_value=None):
            with self.assertRaises(AssertionError):
                witness()
        value = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        dependency = 'stack.counter.effect'
        next(row for row in value['capabilities'] if row['id'] == dependency).update(
            status='blocked', blockers=['withdrawn counter authority'], dependency_fail_closed_status='not_run',
        )
        registry = build_verified_capability_registry(value)
        ir = compile_oracle_card(record, capability_registry=registry)
        self.assertNotEqual('exact', ir.status)
        self.assertTrue(any(dependency in blocker for residual in ir.material_residuals for blocker in residual.blockers))

    def test_counter_token_followups_create_for_the_bound_controller_even_when_countering_fails(self):
        for i, (target_name, payment, targets, legal) in enumerate((
            ('Carnage Tyrant', {'C': 4, 'G': 2}, (), True), ('Shock', {'R': 1}, ('A',), False),
        )):
            with self.subTest(target=target_name):
                s, counter, private = self.fixture(115100260 + i, 'Strix Serenade')
                target = self.add(s.engine, target_name, seat='B', zone='hand')
                self.assertTrue(self.binding(s, counter)['strict_capability_ready'])
                scenario.prepare_checkpoint(self, s, mana={'U': 1})
                self.cast(s, target, targets, seat='B', payment=payment)
                original = s.state.stack[-1].ref
                if legal:
                    self.counter(s, counter, original, payment={'U': 1})
                else:
                    self.priority(s, 'A')
                    self.reject(s, {'action_id': 'cast:' + counter.ref, 'targets': [original], 'pay': 'auto'})
                self.assertIsNone(self.settle(s))
                self.assertEqual('battlefield' if legal else 'graveyard', s.state.cards[target.object_id].zone)
                self.assertEqual(40 if legal else 38, s.state.players['A'].life)
                tokens = [card for card in s.state.cards.values() if card.is_token and card.zone == 'battlefield']
                if legal:
                    bird, = tokens
                    self.assertEqual(('Bird Token', 'B', 'B'), (bird.printed_name, bird.owner, bird.controller))
                    self.assertEqual((2, 2), tuple(s.engine._numeric_stat(bird.object_id, stat) for stat in ('power', 'toughness')))
                    self.assertIn('flying', s.engine._combat_keywords(bird))
                else:
                    self.assertFalse(tokens)
                self.private_replay(s, private)

    def test_render_silent_restricts_the_bound_controllers_cast_offers_and_commands(self):
        s, counter, private = self.fixture(115100264, 'Render Silent')
        target = self.add(s.engine, 'Opt', seat='B', zone='hand')
        next_spell = self.add(s.engine, 'Fugitive Wizard', seat='B', zone='hand')
        rod = self.add(s.engine, 'Rod of Ruin', seat='B')
        scenario.prepare_checkpoint(self, s, mana={'W': 1, 'U': 2})
        self.priority(s, 'B')
        action_id = 'cast:' + next_spell.ref
        self.assertIn(action_id, {row['id'] for row in self.actions(s, 'B')})
        self.cast(s, target, seat='B', payment={'U': 1})
        self.counter(s, counter, s.state.stack[-1].ref, payment={'W': 1, 'U': 2})
        self.assertIsNone(self.settle(s))
        self.priority(s, 'B')
        self.assertNotIn(action_id, {row['id'] for row in self.actions(s, 'B')})
        self.reject(s, {'action_id': action_id, 'pay': 'auto'}, seat='B')
        self.activate(s, rod, seat='B', targets=['C'])
        self.assertIsNone(self.settle(s))
        self.assertEqual(39, s.state.players['C'].life)
        self.private_replay(s, private)

    def test_nonartifact_payment_counter_checks_the_spell_before_offering_payment(self):
        for index, (victim, pay) in enumerate((("Sol Ring", None), ("Grizzly Bears", False), ("Grizzly Bears", True))):
            with self.subTest(victim=victim, pay=pay):
                s, counter, private = self.fixture(115102080 + index, "Revolutionary Rebuff")
                spell = self.add(s.engine, victim, seat="B", zone="hand")
                cost = {"C": 1, "U": 1}
                self.prepare(s, mana=dict(cost))
                self.checkpoint(s)
                self.cast(s, spell, [], seat="B", payment={"C": 1} if pay is None else {"C": 1, "G": 1})
                target = s.state.stack[-1].ref
                self.priority(s, "A")
                if pay is None:
                    self.reject(s, {"action_id": "cast:" + counter.ref, "targets": [target], "pay": "auto"})
                else:
                    self.counter(s, counter, target, payment=cost)
                    self.assertEqual("semantic.choice", self.settle(s).kind)
                    self.assertEqual(["pilot:B"], s.pending_principals())
                    s = self.resume(s)
                    choice = scenario.accepted_action(self, s.act, "pilot:B", {"action_id": "choose", "pay": pay})
                self.assertIsNone(self.settle(s))
                self.assertEqual("graveyard" if pay is False else "battlefield", s.state.cards[spell.object_id].zone)
                self.assertEqual("hand" if pay is None else "graveyard", s.state.cards[counter.object_id].zone)
                self.private_replay(s, private)

    def test_channel_payment_targets_a_spell_activation_or_trigger_and_binds_its_controller(self):
        for index, (kind, name) in enumerate((("spell", "Fugitive Wizard"), ("activation", "Rod of Ruin"),
                                              ("trigger", "Elvish Visionary"))):
            for pay in (False, True):
                with self.subTest(kind=kind, pay=pay):
                    game, crab, private = self.fixture(115102130+index*2+pay, "Mirrorshell Crab")
                    target = self.add(game.engine, name, seat="B", zone="battlefield" if index == 1 else "hand")
                    self.assertTrue(self.binding(game, crab)["strict_capability_ready"])
                    scenario.prepare_checkpoint(self, game, mana={"C": 2, "U": 1})
                    if kind == "activation":
                        self.activate(game, target, seat="B", targets=["A"])
                    else:
                        self.cast(game, target, seat="B", payment={"U": 1} if not index else {"C": 1, "G": 1})
                        if kind == "trigger":
                            while game.state.cards[target.object_id].zone != "battlefield":
                                result = game.act(game.pending_principals()[0], {"action_id": "pass"})
                                self.assertTrue(result.ok, result.summary)
                    original = game.state.stack[-1]
                    self.priority(game, "A")
                    action = next(a for a in self.actions(game) if a["id"].startswith("activate:" + crab.ref + ":"))
                    accepted = game.act("pilot:A", {"action_id": action["id"], "targets": [original.ref], "pay": "auto"})
                    self.assertTrue(accepted.ok, accepted.summary)
                    self.assertEqual("graveyard", game.state.cards[crab.object_id].zone)
                    self.assertEqual("semantic.choice", self.settle(game).kind)
                    self.assertEqual(["pilot:B"], game.pending_principals())
                    game = self.resume(game)
                    before = sum(game.state.players["B"].mana_pool.values())
                    hand = len(game.state.players["B"].zones["hand"])
                    choice = scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "choose", "pay": pay})
                    self.assertIsNone(self.settle(game))
                    self.assertEqual(before-3*pay, sum(game.state.players["B"].mana_pool.values()))
                    self.assertEqual("graveyard" if not index and not pay else "battlefield",
                                     game.state.cards[target.object_id].zone)
                    self.assertEqual(40-int(kind == "activation" and pay), game.state.players["A"].life)
                    self.assertEqual(hand+int(kind == "trigger" and pay), len(game.state.players["B"].zones["hand"]))
                    self.private_replay(game, private)

    def test_actual_spell_unions_accept_either_branch_and_reject_unrelated_spells(self):
        # CR 601.2c and 608.2b. Compare the spell on the stack, never its controller.
        for i, (name, cost, first, second) in enumerate((
            ("Mystic Denial", {"C": 1, "U": 2}, ("Grizzly Bears", {"C": 1, "G": 1}),
             ("Divination", {"C": 2, "U": 1})),
            ("Precise Redaction", {"C": 1, "U": 1}, ("Isamaru, Hound of Konda", {"W": 1}),
             ("Generic Bound Draw Loss", {"B": 1})),
            ("Hisoka's Defiance", {"C": 1, "U": 1}, ("Lantern Kami", {"W": 1}),
             ("Reach Through Mists", {"U": 1})),
        )):
            for j, (target_name, payment) in enumerate((first, second, ("Shock", {"R": 1}))):
                with self.subTest(counter=name, target=target_name):
                    s, counter, private = self.fixture(115102100 + 3*i + j, name)
                    s.state.players["B"].mana_pool.update({"W": 1, "B": 1})
                    target = self.add(s.engine, target_name, seat="B", zone="hand")
                    self.assertTrue(self.binding(s, target)["strict_capability_ready"])
                    self.prepare(s, mana=dict(cost))
                    self.checkpoint(s)
                    targets = ["A"] if target_name in {"Generic Bound Draw Loss", "Shock"} else []
                    self.cast(s, target, targets, seat="B", payment=payment)
                    original = s.state.stack[-1].ref
                    if target_name == "Shock":
                        self.priority(s, "A")
                        self.reject(s, {"action_id": "cast:" + counter.ref, "targets": [original],
                                        "pay": "manual", "payment": cost})
                    else:
                        self.counter(s, counter, original, payment=cost)
                    s = self.resume(s)
                    self.assertIsNone(self.settle(s))
                    self.assertEqual("graveyard", s.state.cards[target.object_id].zone)
                    self.assertEqual("hand" if target_name == "Shock" else "graveyard",
                                     s.state.cards[counter.object_id].zone)
                    self.assertEqual(38 if target_name == "Shock" else 40, s.state.players["A"].life)
                    self.private_replay(s, private)

    def test_spell_type_or_subtype_and_color_with_type_constraints(self):
        for index, (name, target_name, cost, legal) in enumerate((
            ("Nullify", "Control Magic", {"U": 2, "C": 2}, True),
            ("Nullify", "Grizzly Bears", {"G": 1, "C": 1}, True),
            ("Nullify", "Sol Ring", {"C": 1}, False),
            ("Unyaro Griffin", "Shock", {"R": 1}, True),
            ("Unyaro Griffin", "Divination", {"U": 1, "C": 2}, False),
        )):
            with self.subTest(name=name, target=target_name):
                s = self.session(115100675 + index)
                activated = name == "Unyaro Griffin"
                source = self.add(s.engine, name, zone="battlefield" if activated else "hand")
                self.add(s.engine, "Vedalken Orrery", seat="B")
                body = self.add(s.engine, "Grizzly Bears", seat="C", ref="witness-body")
                target = self.add(s.engine, target_name, seat="B", zone="hand")
                self.assertTrue(self.binding(s, source)["strict_capability_ready"])
                self.prepare(s, mana={"U": 2})
                s.state.players["B"].mana_pool.update(cost)
                self.checkpoint(s)
                refs = [body.ref] if target_name == "Control Magic" else ["A"] if target_name == "Shock" else []
                self.cast(s, target, refs, seat="B", payment=cost)
                spell_ref = s.state.stack[-1].ref
                self.priority(s, "A")
                if legal:
                    if activated:
                        self.activate(s, source, targets=[spell_ref])
                    else:
                        self.counter(s, source, spell_ref, payment={"U": 2})
                else:
                    action_id = "activate:" + source.ref + ":ab1" if activated else "cast:" + source.ref
                    self.reject(s, {"action_id": action_id, "targets": [spell_ref], "pay": "auto"})
                s = self.resume(s)
                self.assertIsNone(self.settle(s))
                self.assertEqual("graveyard" if legal else ("battlefield" if activated else "hand"),
                                 s.state.cards[source.object_id].zone)
                self.assertEqual("battlefield" if target_name == "Sol Ring" else "graveyard",
                                 s.state.cards[target.object_id].zone)
                self.assertEqual(40, s.state.players["A"].life)
                self.replay(s)

    def test_actual_guttural_requires_blue_instant_and_pays_either_hybrid_color(self):
        for i,(target_name,allowed,color) in enumerate((('Opt',True,'R'),('Opt',True,'G'),
                ('Divination',False,'R'),('Shock',False,'G'))):
            with self.subTest(target=target_name,payment=color):
                s,counter,private=self.fixture(115100100+i,'Guttural Response')
                target=self.add(s.engine,target_name,seat='B',zone='hand')
                scenario.prepare_checkpoint(self, s, mana={'R':1,'G':1})
                payment={'C':2,'U':1} if target_name=='Divination' else {'R':1} if target_name=='Shock' else {'U':1}
                self.cast(s,target,['A'] if target_name=='Shock' else [],seat='B',payment=payment)
                original=s.state.stack[-1].ref
                before=set(s.state.players['B'].zones['hand'])
                if allowed:self.counter(s,counter,original,payment={color:1})
                else:
                    self.priority(s,'A')
                    self.reject(s,{'action_id':'cast:'+counter.ref,'targets':[original],
                        'pay':'manual','payment':{color:1}})
                s=self.resume(s);self.assertIsNone(self.settle(s))
                self.assertEqual('graveyard',s.state.cards[target.object_id].zone)
                self.assertEqual('graveyard' if allowed else 'hand',s.state.cards[counter.object_id].zone)
                self.assertEqual(38 if target_name=='Shock' else 40,s.state.players['A'].life)
                drawn=set(s.state.players['B'].zones['hand'])-before
                self.assertEqual(2 if target_name=='Divination' else 0,len(drawn))
                for object_id in drawn:
                    ref=s.state.cards[object_id].ref
                    for seat in 'ACD':self.assertNotIn(ref,json.dumps(s.packet('pilot:'+seat,full=True)))
                self.private_replay(s,private)

    def test_actual_consign_distinguishes_trigger_colorless_spell_and_colorless_activated_source(self):
        for i,case in enumerate(('trigger','colorless_spell','activated','colored_spell')):
            with self.subTest(case=case):
                s,counter,private=self.fixture(115100120+i,'Consign to Memory')
                name='Elvish Visionary' if case=='trigger' else 'Rod of Ruin' if case=='activated' else 'Ornithopter' if case=='colorless_spell' else 'Fugitive Wizard'
                target=self.add(s.engine,name,seat='B',zone='battlefield' if case=='activated' else 'hand')
                target.acquired_control_turn_count=-1
                scenario.prepare_checkpoint(self, s, mana={'U':1})
                hand=set(s.state.players['B'].zones['hand'])
                if case=='activated':self.activate(s,target,seat='B',targets=['A'])
                else:
                    payment={'C':1,'G':1} if case=='trigger' else {} if case=='colorless_spell' else {'U':1}
                    self.cast(s,target,seat='B',payment=payment)
                    if case=='trigger':
                        while s.state.cards[target.object_id].zone!='battlefield':
                            result=s.act(s.pending_principals()[0],{'action_id':'pass'})
                            self.assertTrue(result.ok,result.summary)
                original=s.state.stack[-1].ref
                allowed=case in {'trigger','colorless_spell'}
                if allowed:self.counter(s,counter,original,payment={'U':1})
                else:
                    self.priority(s,'A')
                    self.reject(s,{'action_id':'cast:'+counter.ref,'targets':[original],'pay':'manual','payment':{'U':1}})
                s=self.resume(s);self.assertIsNone(self.settle(s))
                self.assertEqual('graveyard' if allowed else 'hand',s.state.cards[counter.object_id].zone)
                self.assertEqual('graveyard' if case=='colorless_spell' else 'battlefield',s.state.cards[target.object_id].zone)
                self.assertEqual(39 if case=='activated' else 40,s.state.players['A'].life)
                self.assertFalse(set(s.state.players['B'].zones['hand'])-hand)
                self.private_replay(s,private)

    def test_actual_tales_end_ignores_ability_source_legendary_but_restricts_spells(self):
        for i,case in enumerate(('activated','legendary_spell','ordinary_spell')):
            with self.subTest(case=case):
                s,counter,private=self.fixture(115100140+i,"Tale's End")
                name='Rod of Ruin' if case=='activated' else 'Jace Beleren' if case=='legendary_spell' else 'Fugitive Wizard'
                target=self.add(s.engine,name,seat='B',zone='battlefield' if case=='activated' else 'hand')
                self.prepare(s,mana={'C':1,'U':1});self.checkpoint(s)
                if case=='activated':self.activate(s,target,seat='B',targets=['A'])
                else:self.cast(s,target,seat='B',payment={'C':1,'U':2} if case=='legendary_spell' else {'U':1})
                original=s.state.stack[-1].ref
                if case!='ordinary_spell':self.counter(s,counter,original,payment={'C':1,'U':1})
                else:
                    self.priority(s,'A');self.reject(s,{'action_id':'cast:'+counter.ref,'targets':[original],'pay':'auto'})
                s=self.resume(s);self.assertIsNone(self.settle(s))
                self.assertEqual('graveyard' if case!='ordinary_spell' else 'hand',s.state.cards[counter.object_id].zone)
                self.assertEqual('graveyard' if case=='legendary_spell' else 'battlefield',s.state.cards[target.object_id].zone)
                self.assertEqual(40,s.state.players['A'].life)
                self.private_replay(s,private)

    def test_actual_louisoix_keeps_both_cost_branches_and_does_not_filter_creature_abilities(self):
        for i,sacrifice in enumerate((False,True)):
            with self.subTest(sacrifice=sacrifice):
                s,counter,private=self.fixture(115100160+i,"Louisoix's Sacrifice")
                target=self.add(s.engine,'Elvish Visionary',seat='B',zone='hand')
                price=self.add(s.engine,'Isamaru, Hound of Konda') if sacrifice else None
                self.prepare(s,mana={'C':2,'U':1});self.checkpoint(s)
                self.cast(s,target,seat='B',payment={'C':1,'G':1})
                while s.state.cards[target.object_id].zone!='battlefield':
                    result=s.act(s.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
                before=set(s.state.players['B'].zones['hand'])
                self.counter(s,counter,s.state.stack[-1].ref,payment={'U':1} if sacrifice else {'C':2,'U':1},sacrifice=price)
                self.assertEqual(2 if sacrifice else 0,s.state.players['A'].mana_pool['C'])
                if price:self.assertEqual('graveyard',s.state.cards[price.object_id].zone)
                s=self.resume(s);self.assertIsNone(self.settle(s))
                self.assertEqual(before,set(s.state.players['B'].zones['hand']))
                self.assertEqual('battlefield',s.state.cards[target.object_id].zone)
                self.assertEqual('graveyard',s.state.cards[counter.object_id].zone)
                self.private_replay(s,private)

    def test_consign_replicate_retargets_independent_copies_across_both_legal_branches(self):
        s,counter,private=self.fixture(115100180,'Consign to Memory')
        visionary=self.add(s.engine,'Elvish Visionary',seat='B',zone='hand')
        artifact=self.add(s.engine,'Ornithopter',seat='B',zone='hand')
        self.prepare(s,mana={'C':1,'U':1});self.checkpoint(s)
        self.cast(s,visionary,seat='B',payment={'C':1,'G':1})
        while s.state.cards[visionary.object_id].zone!='battlefield':
            result=s.act(s.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
        trigger=s.state.stack[-1].ref
        self.cast(s,artifact,seat='B',payment={})
        spell=s.state.stack[-1].ref
        before=set(s.state.players['B'].zones['hand'])
        self.counter(s,counter,spell,payment={'C':1,'U':1},replicate=1)
        decision=self.resolve(s)
        self.assertIsNotNone(decision);self.assertEqual('semantic.storm',decision.kind)
        command={'action_id':'choose','copy_targets':[[trigger]]}
        self.reject(s,command,seat='D')
        s=self.resume(s);result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.assertTrue(any(item.kind=='spell_copy' for item in s.state.stack))
        self.assertIsNone(self.settle(s))
        self.assertEqual(before,set(s.state.players['B'].zones['hand']))
        self.assertEqual('battlefield',s.state.cards[visionary.object_id].zone)
        self.assertEqual('graveyard',s.state.cards[artifact.object_id].zone)
        self.assertEqual('graveyard',s.state.cards[counter.object_id].zone)
        self.assertEqual(0,sum(s.state.players['A'].mana_pool.values()))
        self.private_replay(s,private)

    def test_louisoix_noncreature_spell_branch_rejects_a_creature_spell_without_paying(self):
        for i,allowed in enumerate((True,False)):
            with self.subTest(allowed=allowed):
                s,counter,private=self.fixture(115100190+i,"Louisoix's Sacrifice")
                target=self.add(s.engine,'Divination' if allowed else 'Fugitive Wizard',seat='B',zone='hand')
                self.prepare(s,mana={'C':2,'U':1});self.checkpoint(s)
                self.cast(s,target,seat='B',payment={'C':2,'U':1} if allowed else {'U':1})
                original=s.state.stack[-1].ref
                before=set(s.state.players['B'].zones['hand'])
                if allowed:self.counter(s,counter,original,payment={'C':2,'U':1})
                else:
                    self.priority(s,'A')
                    row=next((row for row in self.actions(s) if row['id']=='cast:'+counter.ref),None)
                    command={'action_id':'cast:'+counter.ref,'targets':[original],'pay':'manual','payment':{'C':2,'U':1}}
                    if row:
                        command['cost_option']=next(option['id'] for option in row['cost_options'] if not option.get('choice_schema'))
                    self.reject(s,command)
                s=self.resume(s);self.assertIsNone(self.settle(s))
                self.assertEqual(before,set(s.state.players['B'].zones['hand']))
                self.assertEqual('graveyard' if allowed else 'battlefield',s.state.cards[target.object_id].zone)
                self.assertEqual('graveyard' if allowed else 'hand',s.state.cards[counter.object_id].zone)
                self.assertEqual(0 if allowed else 2,s.state.players['A'].mana_pool['C'])
                self.private_replay(s,private)

    def test_mixed_stack_counter_authority_withdrawals_are_specific_rules_blocks(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from quorune.oracle_ir import compile_oracle_card
        from scripts.update_capability_evidence import discover_tests
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        declarations=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json')
        tests=set(discover_tests(ROOT).values())
        names=('Consign to Memory',"Louisoix's Sacrifice","Tale's End",'Guttural Response')
        for cap in ('stack.counter.effect','target.revalidate_resolution'):
            changed=deepcopy(raw)
            next(row for row in changed['capabilities'] if row['id']==cap).update(status='blocked',
                blockers=['withdrawn mixed-stack target authority'],dependency_fail_closed_status='not_run')
            registry = build_verified_capability_registry(changed, declaration_source=declarations, discovered_test_ids=tests)
            for name in names:
                ir=compile_oracle_card(self.db.lookup(name),capability_registry=registry,capability_profile='commander_review')
                blockers=[blocker for residual in ir.material_residuals for blocker in residual.blockers]
                self.assertTrue(any('status:'+cap+':blocked' in blocker for blocker in blockers),blockers)
                self.assertFalse(any('evidence_index:unverified' in blocker for blocker in blockers),blockers)

    def test_mixed_counter_programs_require_runtime_and_retain_transitive_target_authority(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        for i,name in enumerate(('Consign to Memory',"Louisoix's Sacrifice","Tale's End",'Guttural Response')):
            s,card,private=self.fixture(115100210+i,name)
            program=next(program for program in s.engine.semantics.programs_for_oracle(card.oracle_id)
                if any(effect.get('op')=='counter_stack_target' for effect in program.effects))
            for cap in ('stack.counter.effect','target.revalidate_resolution'):
                dependencies=tuple(value for value in program.capability_dependencies if value!=cap)
                missing=replace(program,capability_dependencies=dependencies,
                    capability_closure=self.registry.closure(dependencies,profile='commander_review').to_dict())
                bound=bind_semantic_program_runtime(missing,capability_registry=self.registry,profile='commander_review')
                if cap=='stack.counter.effect':
                    self.assertFalse(bound['strict'])
                    self.assertTrue(any(cap in blocker for blocker in bound['blockers']),bound['blockers'])
                else:
                    # Target authority is still required transitively by the
                    # declared stack-counter capability; it was not removed.
                    self.assertIn(cap,self.registry.closure(dependencies,profile='commander_review').reachable)
                    self.assertTrue(bound['strict'],bound['blockers'])


if __name__=='__main__':
    unittest.main()
