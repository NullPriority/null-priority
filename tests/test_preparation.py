from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from pathlib import Path
from dataclasses import replace
import json,tempfile,unittest
from common import ROOT
from quorune.preparation_model import PrepareSpellSpec,PreparedDesignation,PREPARED_FIELD,PREPARE_COPY_FIELD
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.carddb import CardRecord
import test_fixed_reveal_additional_costs as reveal
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from native_database_fixture import native_database_teardown


def preparation_record(text='This creature enters prepared.'):
    front={'name':'Generic Preparation Creature','mana_cost':'{2}{B}','type_line':'Creature — Human',
        'oracle_text':text,'power':'2','toughness':'3','colors':['B']}
    inset={'name':'Generic Preparation Spell','mana_cost':'{B}','type_line':'Sorcery','oracle_text':'Draw a card.','colors':['B']}
    return CardRecord(oracle_id='fixture:preparation',name=front['name']+' // '+inset['name'],mana_cost='{2}{B}',mana_value=3,
        type_line=front['type_line'],oracle_text=text,power='2',toughness='3',loyalty=None,defense=None,colors=('B',),color_identity=('B',),
        keywords=(),produced_mana=(),layout='prepare',released_at='2026-01-01',legalities={'commander':'legal'},faces=(front,inset),raw={})


class PreparationModelCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.registry=load_default_capability_registry()

    def test_prepared_entry_pins_the_inset_spell_and_complete_source_contract(self):
        card=preparation_record();ir=compile_oracle_card(card,capability_registry=self.registry)
        self.assertEqual('exact',ir.status,ir.material_residuals)
        node,=ir.faces[0].nodes;self.assertEqual(card.faces[0]['oracle_text'],node.text)
        descriptor,=node.handlers;self.assertIs(True,descriptor['requires_complete_card_program'])
        spec=PrepareSpellSpec.from_dict(descriptor['spell']);self.assertEqual(('Generic Preparation Spell','{B}',1,'Sorcery'),
            (spec.face_id,spec.mana_cost,spec.mana_value,spec.type_line))
        self.assertEqual(spec,PrepareSpellSpec.from_dict(json.loads(json.dumps(spec.to_dict()))))
        value=PreparedDesignation('id','REF','id@1',spec,'copy')
        self.assertEqual(value,PreparedDesignation.from_dict(json.loads(json.dumps(value.to_dict()))))

    def test_missing_alternative_unknown_preparation_and_malformed_links_remain_closed(self):
        card=preparation_record()
        for row in (replace(card,layout='normal',faces=()),preparation_record('This creature enters prepared twice.'),
                    preparation_record("Another creature enters prepared."), preparation_record("Someone Else enters prepared.")):
            self.assertNotEqual('exact',compile_oracle_card(row,capability_registry=self.registry).status)
        from quorune.semantic_runtime.preparation import PreparationEntryHandler
        spec=PrepareSpellSpec('id','Inset','{U}',1,'Instant',('U',))
        raw={'handler_id':'replacement.zone.prepared-entry.v1','schema_version':1,'event':'zone.change',
            'spell':spec.to_dict(),'requires_complete_card_program':True}
        for change in ({'schema_version':True},{'requires_complete_card_program':False},{'extra':1}):
            with self.assertRaises(ValueError):PreparationEntryHandler().validate({**raw,**change})
        with self.assertRaises(ValueError):PrepareSpellSpec.from_dict({**spec.to_dict(),'mana_value':True})

    def test_prepare_copy_sba_exception_is_only_for_the_captured_exile_kind(self):
        from quorune.state_based_actions import ObjectSnapshot,evaluate_state_based_actions
        batch=evaluate_state_based_actions(permanents=(),objects=(
            ObjectSnapshot('ordinary-exile','exile',is_card_copy=True),
            ObjectSnapshot('retained-prepare','exile',is_card_copy=True,retained_prepare_spell=True),
            ObjectSnapshot('not-exile','graveyard',is_card_copy=True,retained_prepare_spell=True),
            ObjectSnapshot('not-cardcopy','exile',is_spell_copy=True,retained_prepare_spell=True)))
        self.assertEqual({'ordinary-exile','not-exile','not-cardcopy'},set(batch.cease))

    def test_unsupported_source_or_inset_sibling_rejects_the_complete_preparation_program(self):
        from types import SimpleNamespace
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.semantics import SemanticRegistry
        card=preparation_record()
        for index in (0,1):
            faces=[dict(face) for face in card.faces];faces[index]['oracle_text']+='\nTurn every moon into a pancake.'
            program=compile_best_available_card_program(SimpleNamespace(rulings=lambda _:()),replace(card,faces=tuple(faces)),
                semantic_registry=SemanticRegistry(),capability_registry=self.registry,capability_profile='commander_review')
            self.assertFalse(bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')['strict_capability_ready'])

    def test_source_preparation_pins_the_result_and_rejects_other_referents(self):
        from quorune.preparation_model import PREPARATION_RESULT_CAPABILITY, preparation_result_spell

        printed = "Whenever this creature attacks, it becomes prepared."
        card = preparation_record(printed)
        ir = compile_oracle_card(card, capability_registry=self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(printed, card.faces[0]["oracle_text"][node.span.start:node.span.end])
        self.assertIn(PREPARATION_RESULT_CAPABILITY, node.capability_dependencies)
        spell = preparation_result_spell(node.effects[0])
        self.assertEqual((card.oracle_id, "Generic Preparation Spell"), (spell.oracle_id, spell.face_id))
        for text in (
            "Whenever this creature attacks, target creature becomes prepared.",
            "Whenever you cast a creature spell, it becomes prepared.",
            "Whenever this creature attacks, it becomes prepared twice.",
        ):
            rejected = compile_oracle_card(preparation_record(text), capability_registry=self.registry)
            self.assertNotEqual("exact", rejected.status)
        without_inset = replace(card, layout="normal", faces=())
        self.assertNotEqual("exact", compile_oracle_card(without_inset, capability_registry=self.registry).status)

    def test_dynamic_unprepare_does_not_promote_source_preparation_admission(self):
        from quorune.preparation_model import (
            PREPARATION_RESULT_MECHANIC, preparation_result_node_capabilities,
        )

        effect = {"op": "unprepare_source", "schema_version": 1, "source_identity": "first:3"}
        self.assertEqual((), preparation_result_node_capabilities(
            effects=(effect,), target_schema=None, mechanic_ids=(PREPARATION_RESULT_MECHANIC,),
        ))
        from quorune.preparation import preparation_runtime_dependencies
        from quorune.semantics import SemanticProgram

        original = compile_oracle_card(
            preparation_record("Whenever this creature attacks, it becomes prepared."),
            capability_registry=self.registry,
        )
        self.assertEqual("exact", original.status)
        prepare, = original.faces[0].nodes[0].effects
        for effects, targets in (
            ([effect], None),
            ([prepare, effect], None),
            ([prepare], {"modes": [{"effects": [{**effect, "op": "UNPREPARE_SOURCE"}]}]}),
        ):
            program = SemanticProgram(
                key="fixture:unprepare", label="Unsupported printed removal",
                effects=effects, target_schema=targets,
            )
            with self.subTest(effects=effects, targets=targets):
                with self.assertRaisesRegex(ValueError, "restricted to captured stack effects"):
                    preparation_runtime_dependencies(program)
        for text in (
            "Whenever this creature attacks, it becomes unprepared.",
            "Whenever this creature attacks, target creature becomes unprepared.",
        ):
            with self.subTest(text=text):
                ir = compile_oracle_card(preparation_record(text), capability_registry=self.registry)
                self.assertNotEqual("exact", ir.status)

    def test_paid_source_preparation_promotes_only_its_complete_battlefield_program(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.compiler.program_generation import register_generated_programs
        from quorune.preparation import is_closed_activated_preparation_program
        from quorune.preparation_model import PREPARATION_RESULT_CAPABILITY
        from quorune.semantics import SemanticRegistry

        text = "{T}, Tap two untapped creatures you control: This creature becomes prepared."
        record = preparation_record(text)
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((0, len(text)), (node.span.start, node.span.end))
        self.assertTrue(node.cost["tap_source"])
        self.assertEqual("$source", node.cost["choices"][0]["q"]["exclude_ref"])
        self.assertIn(PREPARATION_RESULT_CAPABILITY, node.capability_dependencies)

        database = SimpleNamespace(rulings=lambda _record: ())
        options = dict(capability_registry=self.registry, capability_profile="commander_review")
        semantics = SemanticRegistry()
        register_generated_programs(database, semantics, [record], **options, promote_exact_effect_programs=True)
        program, = (entry for entry in semantics.programs_for_oracle(record.oracle_id)
                    if entry.event == "activate" and entry.effects)
        self.assertEqual("trusted", program.trust_level)
        self.assertTrue(is_closed_activated_preparation_program(program))
        incomplete = {key: value for key, value in program.provenance.items() if key != "card_program_admission"}
        self.assertFalse(is_closed_activated_preparation_program(replace(program, provenance=incomplete)))
        self.assertFalse(is_closed_activated_preparation_program(replace(program, active_zone="graveyard")))
        bound = compile_best_available_card_program(database, record, semantic_registry=semantics, **options)
        self.assertTrue(bind_card_program_runtime(bound, capability_registry=self.registry,
                                                 profile="commander_review")["strict_capability_ready"])
        without_promotion = SemanticRegistry()
        with patch("quorune.preparation.is_closed_activated_preparation_program", return_value=False):
            register_generated_programs(database, without_promotion, [record], **options,
                                        promote_exact_effect_programs=True)
        self.assertFalse(any(entry.event == "activate" and entry.effects and entry.trust_level == "trusted"
                             for entry in without_promotion.programs_for_oracle(record.oracle_id)))

    def test_physical_prepare_front_face_preserves_case_insensitive_selection(self):
        from types import SimpleNamespace
        from quorune.preparation import preparation_cast_face
        from quorune.errors import GameRuleError
        card=preparation_record();physical=SimpleNamespace(annotations={})
        self.assertEqual('generic preparation creature',preparation_cast_face(physical,card,'generic preparation creature'))
        with self.assertRaises(GameRuleError):preparation_cast_face(physical,card,'Generic Preparation Spell')


class PreparationRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    session=reveal.FixedRevealCostRuntimeTests.session
    add=reveal.FixedRevealCostRuntimeTests.add
    fund=reveal.FixedRevealCostRuntimeTests.fund
    checkpoint=reveal.FixedRevealCostRuntimeTests.checkpoint
    resolve=reveal.FixedRevealCostRuntimeTests.resolve
    replay=reveal.FixedRevealCostRuntimeTests.replay
    reject=reveal.FixedRevealCostRuntimeTests.reject
    attack = InheritedNativeFixture.attack
    cast_for = InheritedNativeFixture.cast_for
    priority = InheritedNativeFixture.priority
    until = InheritedNativeFixture.until
    resolve_top = InheritedNativeFixture.resolve_top
    assert_closed = InheritedNativeFixture.assert_closed
    trigger_count = InheritedNativeFixture.trigger_count

    @classmethod
    def setUpClass(cls):
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition,DeckEntry
        from scripts.build_test_database import build_fixture_database
        cls.temp=tempfile.TemporaryDirectory();path=Path(cls.temp.name)/'preparation.sqlite3'
        fixtures = ("bound-effect-program-cards", "preparation-cards", "recorded-history-condition-cards")
        build_fixture_database([ROOT / "tests/fixtures" / f"{name}.json" for name in fixtures], path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Preparation witness',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def cast_prepared_creature(self,session,name,*,mana,ref='prepared-creature'):
        source=self.add(session.engine,name,zone='hand',ref=ref);self.fund(session,mana)
        result=session.act('pilot:A',{'action_id':'cast:'+source.ref,'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(session));self.assertEqual('battlefield',session.state.cards[source.object_id].zone)
        return session.state.cards[source.object_id]

    def action(self, session, seat, card):
        return reveal.FixedRevealCostRuntimeTests.offered(self, session, card, actor=seat)

    def prepare_copy(self,session,source):
        self.assertIn(PREPARED_FIELD,session.state.cards[source.object_id].annotations)
        designation=PreparedDesignation.from_dict(session.state.cards[source.object_id].annotations[PREPARED_FIELD])
        return session.state.cards[designation.copy_id]

    def test_unprepare_source_requires_closed_v1_and_retained_stack_identity(self):
        from quorune.semantic_runtime import default_semantic_handler_registry
        from quorune.semantic_runtime.context import (
            ReadOnlyHandlerContext, SemanticNodeError, SemanticSourceContext,
        )

        registry = default_semantic_handler_registry()
        descriptor = registry.describe("unprepare_source")
        self.assertIn("723.3b", descriptor["rule_references"])
        source = SemanticSourceContext(stack_ref="S1", object_id="first", logical_object_id="first:3")
        context = ReadOnlyHandlerContext.from_sequences(
            actor="A", default_reason="Become unprepared", seats="ABCD",
            active_seats="ABCD", apnap_order="ABCD", source=source,
        )
        valid = {"op": "unprepare_source", "schema_version": 1, "source_identity": "first:3"}
        intent, = registry.lower(valid, context).intents
        self.assertEqual(("first", "first:3"), (intent.object_id, intent.logical_object_id))
        for effect in (
            {"op": "unprepare_source", "schema_version": 1},
            {"op": "unprepare_source", "source_identity": "first:3"},
            {**valid, "source_identity": "first:2"},
            {**valid, "source_identity": None},
            {**valid, "schema_version": True},
            {**valid, "schema_version": 2},
            {**valid, "op": "UNPREPARE_SOURCE"},
            {**valid, "source_id": "second"},
            {**valid, "spell": {}},
            {**valid, "op": "prepare_source"},
        ):
            with self.subTest(effect=effect), self.assertRaises(SemanticNodeError):
                registry.lower(effect, context)
        # Even when the generic source context falls back to a returned
        # object's current identity, the captured effect cannot follow it.
        replaced = replace(source, logical_object_id="first:4")
        for absent in (None, SemanticSourceContext(stack_ref="S1"), replaced):
            with self.subTest(source=absent), self.assertRaises(SemanticNodeError):
                registry.lower(valid, replace(context, source=absent))

    def _stack_unprepare(self, session, source, *, repeat=1):
        """Checkpoint the actual dynamic trigger before any resolution passes."""
        from quorune.model import StackItem

        engine = session.engine
        captured_identity = source.logical_object_id
        ref = engine._next_ref("S")
        session.state.stack.append(StackItem(
            stack_id=engine._stable_runtime_id("stack", ref), ref=ref,
            kind="triggered_ability", controller="A", label="Become unprepared",
            source_object_id=source.object_id, visibility=list(engine.seats),
            context={
                "source_logical_object_id": captured_identity,
                "dynamic_effects": [
                    {"op": "unprepare_source", "schema_version": 1, "source_identity": captured_identity}
                    for _ in range(repeat)
                ],
            },
        ))
        self.fund(session, {})
        self.assertEqual(ref, session.state.stack[-1].ref)

    def test_stack_unprepare_replays_after_failed_cast_and_revokes_only_its_source(self):
        from quorune.preparation import has_prepare_spell, preparation_cast_permission, prepared_designation

        session = self.session(723_303_255)
        first, second = (
            self.cast_prepared_creature(
                session, "Adventurous Eater", mana={"B": 1, "C": 2}, ref=ref,
            ) for ref in ("first-eater", "second-eater")
        )
        private = self.add(session.engine, "Generic Bound Growth", zone="hand", ref="unprepare-private")
        land = self.add(session.engine, "Generic Bound Plains", ref="unprepare-land")
        first_copy = self.prepare_copy(session, first)
        second_copy = self.prepare_copy(session, second)
        self.fund(session, {"B": 1})
        invalid = self.action(session, "A", first_copy)["id"]
        self.reject(session, action_id=invalid, targets=[land.ref], pay="auto")
        for card, copy in ((first, first_copy), (second, second_copy)):
            self.assertEqual(copy.object_id, self.prepare_copy(session, card).object_id)
        self.assertEqual(1, session.state.players["A"].mana_pool["B"])

        engine = session.engine
        source = session.state.cards[first.object_id]
        engine.change_control(source.object_id, "B", reason="Unprepare while controlled by B")
        self.assertTrue(preparation_cast_permission(engine, "B", session.state.cards[first_copy.object_id]))
        self._stack_unprepare(session, source, repeat=2)
        self.assertIsNone(self.resolve(session))
        self.assertTrue(session.commands)
        session = self.replay(session, load=True)
        engine = session.engine
        source = session.state.cards[first.object_id]
        self.assertIsNone(prepared_designation(source))
        self.assertTrue(has_prepare_spell(engine, source))
        self.assertEqual("outside", session.state.cards[first_copy.object_id].zone)
        event, = [event for event in session.state.events if event.code == "permanent.unprepared"]
        self.assertEqual(("B", {"source": source.ref}), (event.actor, event.details))
        retained = self.prepare_copy(session, second)
        self.assertEqual(second_copy.object_id, retained.object_id)
        for seat in "ABCD":
            self.assertFalse(preparation_cast_permission(engine, seat, session.state.cards[first_copy.object_id]))
            self.assertEqual(seat == "A", preparation_cast_permission(engine, seat, retained))
        self.reject(session, action_id=invalid, targets=[second.ref], pay="auto")
        action = self.action(session, "A", retained)
        result = session.act("pilot:A", {"action_id": action["id"], "targets": [second.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(1, session.state.cards[second.object_id].counters.get("+1/+1", 0))
        self.assertIsNone(prepared_designation(session.state.cards[second.object_id]))
        for seat in "BCD":
            self.assertNotIn(private.ref, json.dumps(session.packet("pilot:" + seat, full=True)))
        self.replay(session)

    def test_stack_unprepare_replays_against_returned_incarnation_without_removing_new_grant(self):
        from quorune.preparation import preparation_cast_permission

        session = self.session(723_304_255)
        source = self.cast_prepared_creature(session, "Adventurous Eater", mana={"B": 1, "C": 2})
        old_identity = source.logical_object_id
        old_copy = self.prepare_copy(session, source)
        blink = self.add(session.engine, "Cloudshift", zone="hand")
        self.assert_closed(session, blink)
        session.state.players["A"].mana_pool.update({"W": 1})
        self._stack_unprepare(session, source)
        trigger = session.state.stack[-1].ref
        self.cast_for(session, "A", blink, (source.ref,))
        self.resolve_top(session)
        self.assertEqual(trigger, session.state.stack[-1].ref)
        current = session.state.cards[source.object_id]
        self.assertNotEqual(old_identity, current.logical_object_id)
        fresh = self.prepare_copy(session, current)
        self.assertNotEqual(old_copy.object_id, fresh.object_id)
        self.assertEqual(old_identity, session.state.stack[-1].context["source_logical_object_id"])
        self.assertIsNone(self.resolve(session))
        session = self.replay(session, load=True)
        retained = self.prepare_copy(session, current)
        self.assertEqual(fresh.object_id, retained.object_id)
        self.assertTrue(preparation_cast_permission(session.engine, "A", retained))
        self.assertEqual("outside", session.state.cards[old_copy.object_id].zone)
        self.assertFalse(any(event.code == "permanent.unprepared" for event in session.state.events))

    def test_stack_unprepare_after_inset_loss_replays_without_requiring_a_live_copy(self):
        from quorune.effect_runtime.objects_stack_and_tokens import _apply_copy_until_end_of_turn
        from quorune.preparation import has_prepare_spell, prepared_designation

        session = self.session(723_305_255)
        source = self.cast_prepared_creature(session, "Adventurous Eater", mana={"B": 1, "C": 2})
        engine = session.engine
        copy = self.prepare_copy(session, source)
        land = self.add(engine, "Generic Bound Plains", ref="unprepare-mask")
        _apply_copy_until_end_of_turn(
            engine, {"op": "copy_until_end_of_turn", "source": source.ref, "target": land.ref},
            actor="A", operation="copy_until_end_of_turn", reason="Lose the prepare spell",
        )
        source.phased_out = True
        engine._stabilize()
        source.phased_out = False
        engine._stabilize()
        self.assertFalse(has_prepare_spell(engine, source))
        self.assertTrue(prepared_designation(source).phase_in_without_spell)
        self.assertEqual("outside", copy.zone)
        self._stack_unprepare(session, source)
        self.assertIsNone(self.resolve(session))
        session = self.replay(session, load=True)
        self.assertIsNone(prepared_designation(session.state.cards[source.object_id]))
        self.assertFalse(any(c.is_card_copy and c.zone == "exile" for c in session.state.cards.values()))
        self.assertEqual([{"source": source.ref}],
                         [e.details for e in session.state.events if e.code == "permanent.unprepared"])

    def test_unprepared_front_has_inset_while_face_down_and_inset_only_copies_do_not(self):
        from quorune.preparation import (
            become_prepared, compiled_prepare_spell, has_prepare_spell, prepared_designation,
        )
        from quorune.record import authoritative_state_hash

        session = self.session(723201)
        engine = session.engine
        self.add(engine, "Humility", ref="suppress-entry")
        source = self.add(engine, "Adventurous Eater", zone="hand", ref="unprepared-front")
        self.fund(session, {"B": 1, "C": 2})
        for zone in ("hand", "stack", "battlefield"):
            with self.subTest(zone=zone):
                current = session.state.cards[source.object_id]
                self.assertEqual(zone, current.zone)
                self.assertIsNone(prepared_designation(current))
                before = authoritative_state_hash(session.state)
                self.assertTrue(has_prepare_spell(engine, current))
                spec = compiled_prepare_spell(engine, current)
                self.assertEqual(("Have a Bite", "{B}", "Sorcery"),
                                 (spec.face_id, spec.mana_cost, spec.type_line))
                self.assertEqual(before, authoritative_state_hash(session.state))
            if zone == "hand":
                result = session.act("pilot:A", {"action_id": "cast:" + source.ref, "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
            elif zone == "stack":
                self.assertIsNone(self.resolve(session))

        self.assertFalse(any(PREPARE_COPY_FIELD in c.annotations for c in session.state.cards.values()))
        current.face_down = True
        self.assertFalse(has_prepare_spell(engine, current))
        self.assertFalse(become_prepared(engine, current))
        current.face_down = False
        self.assertTrue(has_prepare_spell(engine, current))
        self.assertTrue(become_prepared(engine, current))
        copy = self.prepare_copy(session, current)
        self.assertFalse(has_prepare_spell(engine, copy))
        self.assertTrue(has_prepare_spell(engine, current))

    def test_explicit_unprepare_revokes_only_the_linked_copy_after_control_change(self):
        from quorune.preparation import (
            clear_prepared, has_prepare_spell, preparation_cast_permission,
            preparation_copy_retained, prepared_designation,
        )
        from quorune.preparation_model import PrepareSourceIntent
        from quorune.record import authoritative_state_hash

        session = self.session(723301)
        first = self.cast_prepared_creature(
            session, "Blazing Firesinger", mana={"R": 1, "C": 2}, ref="firesinger-one",
        )
        second = self.cast_prepared_creature(
            session, "Blazing Firesinger", mana={"R": 1, "C": 2}, ref="firesinger-two",
        )
        engine = session.engine
        first = session.state.cards[first.object_id]
        removed = self.prepare_copy(session, first)
        retained = self.prepare_copy(session, second)
        other = prepared_designation(second)
        self.assertNotEqual(removed.object_id, retained.object_id)
        self.assertEqual(prepared_designation(first).spell, other.spell)
        intent = PrepareSourceIntent(first.object_id, first.logical_object_id)
        engine.change_control(first.object_id, "B", reason="Control changes before unprepare")
        self.assertFalse(preparation_cast_permission(engine, "A", removed))
        self.assertTrue(preparation_cast_permission(engine, "B", removed))
        self.assertTrue(preparation_cast_permission(engine, "A", retained))

        self.assertTrue(clear_prepared(engine, intent))
        self.assertIsNone(prepared_designation(first))
        self.assertTrue(has_prepare_spell(engine, first))
        self.assertEqual("exile", removed.zone)
        self.assertFalse(preparation_copy_retained(engine, removed))
        for seat in "ABCD":
            self.assertFalse(preparation_cast_permission(engine, seat, removed))
            self.assertEqual(seat == "A", preparation_cast_permission(engine, seat, retained))
        event = session.state.events[-1]
        self.assertEqual(("permanent.unprepared", "B", {"source": first.ref}),
                         (event.code, event.actor, event.details))
        self.assertEqual([first.object_id], list(event.changed_objects))
        before = authoritative_state_hash(session.state)
        self.assertFalse(clear_prepared(engine, intent))
        self.assertEqual(before, authoritative_state_hash(session.state))
        engine._stabilize()
        self.assertEqual(("outside", "exile"), (removed.zone, retained.zone))
        self.assertEqual(other, prepared_designation(second))
        self.assertTrue(preparation_copy_retained(engine, retained))
        self.assertFalse(session.state.stack)

    def test_explicit_unprepare_ignores_absent_and_returned_source_incarnations(self):
        from quorune.preparation import (
            clear_prepared, preparation_cast_permission, prepared_designation,
        )
        from quorune.preparation_model import PrepareSourceIntent
        from quorune.record import authoritative_state_hash

        session = self.session(723302)
        source = self.cast_prepared_creature(session, "Adventurous Eater", mana={"B": 1, "C": 2})
        engine = session.engine
        old = PrepareSourceIntent(source.object_id, source.logical_object_id)
        old_copy = self.prepare_copy(session, source)

        def ignored():
            before = authoritative_state_hash(session.state)
            self.assertFalse(clear_prepared(engine, old))
            self.assertEqual(before, authoritative_state_hash(session.state))

        source.phased_out = True
        engine._stabilize()
        self.assertEqual("outside", old_copy.zone)
        ignored()
        self.assertIsNotNone(prepared_designation(source))
        source.phased_out = False
        engine._stabilize()
        phased_copy = self.prepare_copy(session, source)
        self.assertNotEqual(old_copy.object_id, phased_copy.object_id)
        engine.move_card(source.object_id, "exile", log=False)
        engine._stabilize()
        ignored()
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)
        engine._stabilize()
        returned = session.state.cards[source.object_id]
        self.assertNotEqual(old.logical_object_id, returned.logical_object_id)
        fresh = self.prepare_copy(session, returned)
        ignored()
        self.assertFalse(preparation_cast_permission(engine, "A", phased_copy))
        self.assertTrue(preparation_cast_permission(engine, "A", fresh))
        current = PrepareSourceIntent(returned.object_id, returned.logical_object_id)
        self.assertTrue(clear_prepared(engine, current))
        self.assertFalse(preparation_cast_permission(engine, "A", fresh))
        engine._stabilize()
        self.assertEqual("outside", fresh.zone)

    def test_failed_cast_then_explicit_unprepare_preserves_sibling_cast_and_private_replay(self):
        from quorune.preparation import clear_prepared, has_prepare_spell, prepared_designation
        from quorune.preparation_model import PrepareSourceIntent

        session = self.session(723303)
        first = self.cast_prepared_creature(
            session, "Adventurous Eater", mana={"B": 1, "C": 2}, ref="eater-one",
        )
        second = self.cast_prepared_creature(
            session, "Adventurous Eater", mana={"B": 1, "C": 2}, ref="eater-two",
        )
        first_copy = self.prepare_copy(session, first)
        second_copy = self.prepare_copy(session, second)
        private = self.add(session.engine, "Generic Bound Growth", zone="hand", ref="secret-preparation")
        land = self.add(session.engine, "Generic Bound Plains", ref="invalid-bite-target")
        self.fund(session, {"B": 1})
        first_action = self.action(session, "A", first_copy)["id"]
        self.assertNotEqual(first_action, self.action(session, "A", second_copy)["id"])
        self.reject(session, action_id=first_action, targets=[land.ref], pay="auto")
        self.assertEqual(first_copy.object_id, self.prepare_copy(session, first).object_id)
        self.assertEqual(second_copy.object_id, self.prepare_copy(session, second).object_id)
        self.assertEqual(1, session.state.players["A"].mana_pool["B"])

        current = session.state.cards[first.object_id]
        intent = PrepareSourceIntent(current.object_id, current.logical_object_id)
        self.assertTrue(clear_prepared(session.engine, intent))
        session.engine._stabilize()
        # Checkpoint the effect result, then replay the sibling cast from that state.
        self.fund(session, {"B": 1})
        session = self.replay(session, load=True)
        self.assertEqual("outside", session.state.cards[first_copy.object_id].zone)
        self.assertIsNone(prepared_designation(session.state.cards[first.object_id]))
        self.assertTrue(has_prepare_spell(session.engine, session.state.cards[first.object_id]))
        self.reject(session, action_id=first_action, targets=[second.ref], pay="auto")
        action = self.action(session, "A", second_copy)
        result = session.act("pilot:A", {"action_id": action["id"], "targets": [second.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("stack", session.state.cards[second_copy.object_id].zone)
        self.assertIsNone(prepared_designation(session.state.cards[second.object_id]))
        events = [row for row in session.state.events if row.code == "permanent.unprepared"]
        self.assertEqual([{"source": first.ref}, {"source": second.ref, "spell": second_copy.ref}],
                         [row.details for row in events])
        self.assertIsNone(self.resolve(session))
        session = self.replay(session, load=True)
        self.assertEqual(1, session.state.cards[second.object_id].counters.get("+1/+1", 0))
        self.assertEqual("hand", session.state.cards[private.object_id].zone)
        for viewer in "BCD":
            self.assertNotIn(private.ref, json.dumps(session.packet("pilot:" + viewer, full=True)))

    def test_unprepare_does_not_require_a_live_copy_or_current_alternative(self):
        from quorune.effect_runtime.objects_stack_and_tokens import _apply_copy_until_end_of_turn
        from quorune.preparation import (
            clear_prepared, has_prepare_spell, preparation_cast_permission,
            prepared_designation, resolve_prepare_source,
        )
        from quorune.preparation_model import PrepareSourceIntent

        for phase_cycle in (False, True):
            with self.subTest(phase_cycle=phase_cycle):
                session = self.session(723304)
                engine = session.engine
                source = self.cast_prepared_creature(
                    session, "Adventurous Eater", mana={"B": 1, "C": 2},
                )
                copy = self.prepare_copy(session, source)
                intent = PrepareSourceIntent(source.object_id, source.logical_object_id)
                land = self.add(engine, "Generic Bound Plains", ref="copy-without-inset")
                _apply_copy_until_end_of_turn(
                    engine, {"op": "copy_until_end_of_turn", "source": source.ref, "target": land.ref},
                    actor="A", operation="copy_until_end_of_turn", reason="Lose the prepare spell",
                )
                self.assertFalse(has_prepare_spell(engine, source))
                self.assertTrue(preparation_cast_permission(engine, "A", copy))
                if phase_cycle:
                    source.phased_out = True
                    engine._stabilize()
                    source.phased_out = False
                    engine._stabilize()
                    self.assertTrue(prepared_designation(source).phase_in_without_spell)
                    self.assertIsNone(prepared_designation(source).copy_id)
                self.assertTrue(clear_prepared(engine, intent))
                self.assertFalse(preparation_cast_permission(engine, "A", copy))
                self.assertFalse(resolve_prepare_source(engine, intent))
                engine._stabilize()
                self.assertEqual("outside", copy.zone)
                self.assertIsNone(prepared_designation(source))
                self.assertFalse(any(c.is_card_copy and c.zone == "exile" for c in session.state.cards.values()))

    def test_reprepare_before_state_checks_cannot_reuse_the_old_copy(self):
        from quorune.errors import GameRuleError
        from quorune.preparation import (
            clear_prepared, consume_prepared_cast, preparation_cast_permission,
            preparation_copy_retained, resolve_prepare_source,
        )
        from quorune.preparation_model import PrepareSourceIntent
        from quorune.record import authoritative_state_hash

        session = self.session(723305)
        engine = session.engine
        source = self.cast_prepared_creature(session, "Adventurous Eater", mana={"B": 1, "C": 2})
        intent = PrepareSourceIntent(source.object_id, source.logical_object_id)
        old = self.prepare_copy(session, source)
        self.assertTrue(clear_prepared(engine, intent))
        self.assertTrue(resolve_prepare_source(engine, intent))
        new = self.prepare_copy(session, source)
        self.assertNotEqual(old.object_id, new.object_id)
        self.assertEqual(("exile", "exile"), (old.zone, new.zone))
        self.assertFalse(preparation_copy_retained(engine, old))
        self.assertFalse(preparation_cast_permission(engine, "A", old))
        self.assertTrue(preparation_cast_permission(engine, "A", new))
        before = authoritative_state_hash(session.state)
        with self.assertRaisesRegex(GameRuleError, "lost its prepared permanent"):
            consume_prepared_cast(engine, old)
        self.assertEqual(before, authoritative_state_hash(session.state))
        engine._stabilize()
        self.assertEqual(("outside", "exile"), (old.zone, new.zone))
        self.assertEqual(new.object_id, self.prepare_copy(session, source).object_id)

    def test_shortened_names_prepare_only_their_own_inset_on_entry(self):
        for index, (front, inset, mana) in enumerate((
            ("Sanar, Unfinished Genius", "Wild Idea", {"U": 1, "R": 1}),
            ("Lluwen, Exchange Student", "Pest Friend", {"C": 2, "B": 1, "G": 1}),
        )):
            with self.subTest(front=front):
                session = self.session(72300 + index)
                source = self.cast_prepared_creature(session, front, mana=mana)
                self.assert_closed(session, source)
                session = self.replay(session, load=True)
                copy = self.prepare_copy(session, source)
                self.assertEqual(inset, session.engine.display_name(copy.object_id))
                self.assertEqual("exile", copy.zone)
                self.assertTrue(copy.is_card_copy)
                self.assertEqual(1, sum(c.is_card_copy and c.zone == "exile" for c in session.state.cards.values()))

    def test_actual_entry_creates_public_persistent_inset_copy_and_native_cast_unprepares_once(self):
        session=self.session(7223);source=self.cast_prepared_creature(session,'Adventurous Eater',mana={'B':1,'C':2})
        session=self.replay(session,load=True)
        copy=self.prepare_copy(session,source);self.assertEqual('Have a Bite',session.engine.display_name(copy.object_id))
        self.assertTrue(copy.is_card_copy);self.assertEqual('exile',copy.zone)
        target=self.add(session.engine,'Generic Bound Body',ref='prepare-result-target')
        private=self.add(session.engine,'Generic Bound Growth',zone='hand',ref='prepare-private-hand')
        self.fund(session,{'B':1});self.checkpoint(session)
        for viewer in 'BCD':self.assertNotIn(private.ref,json.dumps(session.packet('pilot:'+viewer,full=True)))
        for viewer in 'ABCD':self.assertIn('"prepared": true',json.dumps(session.packet('pilot:'+viewer,full=True)))
        action=next(a for a in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a.get('card')==copy.ref)
        session=self.replay(session,load=True);life=session.state.players['A'].life
        self.reject(session,'B',action_id=action['id'],targets=[target.ref],pay='auto')
        result=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.assertNotIn(PREPARED_FIELD,session.state.cards[source.object_id].annotations)
        self.assertEqual('stack',session.state.cards[copy.object_id].zone);self.assertEqual(1,len(session.state.stack))
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual(1,session.state.cards[target.object_id].counters.get('+1/+1',0));self.assertEqual(life+1,session.state.players['A'].life)
        self.assertEqual('outside',session.state.cards[copy.object_id].zone);self.replay(session,load=True)

    def test_physical_card_cannot_cast_inset_and_failed_copy_cast_keeps_preparation(self):
        from quorune.rules.casting.proposal import build_cast_offer

        session=self.session(7224);source=self.add(session.engine,'Adventurous Eater',zone='hand',ref='physical-prepare')
        self.fund(session,{'B':1,'C':2})
        invalid_face = build_cast_offer(session.engine, "A", source, face_name="Have a Bite")
        self.assertEqual("unavailable", invalid_face.status)
        self.assertIn("physical preparation card", invalid_face.reason)
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        self.assertEqual(['cast:'+source.ref],[row['id'] for row in actions if row.get('card')==source.ref])
        self.reject(session,action_id='cast:'+source.ref,face='Have a Bite',pay='auto')
        result=session.act('pilot:A',{'action_id':'cast:'+source.ref,'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(session));copy=self.prepare_copy(session,source)
        self.fund(session,{})
        self.reject(session,action_id='cast:'+copy.ref+':face:Have a Bite',targets=[source.ref],pay='auto')
        self.assertIn(PREPARED_FIELD,session.state.cards[source.object_id].annotations)
        self.assertEqual('exile',session.state.cards[copy.object_id].zone);self.replay(session,load=True)

    def test_current_controller_owns_the_copy_permission_after_control_and_ability_loss(self):
        session=self.session(7225);source=self.cast_prepared_creature(session,'Blazing Firesinger',mana={'R':1,'C':2})
        copy=self.prepare_copy(session,source);self.add(session.engine,'Humility',ref='prepare-ability-loss')
        session.engine.change_control(source.object_id,'B',reason='Prepared permanent current controller boundary')
        self.fund(session,{'R':1,'C':2},actor='B');self.assertEqual('A',session.state.cards[copy.object_id].owner)
        actions=session.packet('pilot:B',full=True)['decision']['ctx']['legal']['actions']
        offered=[row for row in actions if row.get('card')==copy.ref];self.assertTrue(offered)
        action=offered[0]
        self.reject(session,'A',action_id=action['id'],pay='auto')
        session=self.replay(session,load=True)
        result=session.act('pilot:B',{'action_id':action['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.assertNotIn(PREPARED_FIELD,session.state.cards[source.object_id].annotations)
        self.assertIsNone(self.resolve(session));self.assertEqual(5,session.state.players['B'].mana_pool['R'])
        self.assertEqual(0,session.state.players['A'].mana_pool['R']);self.replay(session,load=True)

    def test_countering_accepted_prepare_spell_keeps_the_source_unprepared(self):
        session=self.session(7226);source=self.cast_prepared_creature(session,'Adventurous Eater',mana={'B':1,'C':2})
        copy=self.prepare_copy(session,source);counter=self.add(session.engine,'Counterspell',seat='B',zone='hand',ref='prepare-counterspell')
        session.state.players['B'].mana_pool.update({'U':2});self.fund(session,{'B':1})
        action=next(row for row in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if row.get('card')==copy.ref)
        result=session.act('pilot:A',{'action_id':action['id'],'targets':[source.ref],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        spell=session.state.stack[-1];self.assertNotIn(PREPARED_FIELD,session.state.cards[source.object_id].annotations)
        session=self.replay(session,load=True);self.assertTrue(session.act('pilot:A',{'action_id':'pass'}).ok)
        result=session.act('pilot:B',{'action_id':'cast:'+counter.ref,'targets':[spell.ref],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(session));self.assertFalse(session.state.cards[source.object_id].counters)
        self.assertNotIn(PREPARED_FIELD,session.state.cards[source.object_id].annotations)
        self.assertEqual('outside',session.state.cards[copy.object_id].zone);self.replay(session,load=True)

    def test_linked_inset_copy_refuses_normal_face_with_full_mana(self):
        from quorune.preparation import preparation_cast_face
        from quorune.record import authoritative_state_hash
        from quorune.rules.casting.proposal import build_cast_offer

        front, inset = "Adventurous Eater", "Have a Bite"
        session = self.session(723379)
        source = self.cast_prepared_creature(session, front, mana={"B": 1, "C": 2})
        copy = self.prepare_copy(session, source)
        target = self.add(session.engine, "Generic Bound Body", ref="alternative-target")
        self.fund(session, {"B": 1, "C": 2})
        self.checkpoint(session)
        before = authoritative_state_hash(session.state)
        record = self.db.lookup(front)
        for face in (None, inset):
            self.assertEqual(inset, preparation_cast_face(copy, record, face))
        offer = build_cast_offer(session.engine, "A", copy, face_name=front)
        self.assertEqual("unavailable", offer.status)
        self.assertIn("only its inset spell", offer.reason)
        self.reject(session, action_id="cast:" + copy.ref, face=front, pay="auto")
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertEqual(copy.object_id, self.prepare_copy(session, source).object_id)
        self.assertEqual("exile", session.state.cards[copy.object_id].zone)
        action, = (row for row in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                   if row.get("card") == copy.ref)
        result = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("stack", session.state.cards[copy.object_id].zone)
        self.assertNotIn(PREPARED_FIELD, session.state.cards[source.object_id].annotations)
        self.replay(session, load=True)

    def test_one_draw_one_cleanup_discard(self):
        from quorune.engine import TURN_STEPS
        session = self.session(72302)
        engine = session.engine
        state = engine.state
        player = state.players["A"]
        zones = player.zones
        before = list(zones["hand"])
        player.max_hand_size = len(before)
        card = self.add(engine, "Adventurous Eater", zone="library", ref="prepare-draw")
        oid = card.object_id
        self.assertEqual(oid, zones["library"][-1])
        library = zones["library"][:-1]
        grave = list(zones["graveyard"])
        count = len(player.draw_history)
        self.assertEqual(1, len(engine.draw("A", 1, private=True)))
        self.assertEqual(count + 1, len(player.draw_history))
        self.assertEqual(library, zones["library"])
        self.assertCountEqual(before + [oid], zones["hand"])
        engine.permissions.invalidate_current()
        state.pending_decision = None
        state.priority_player = None
        state.priority_passes = []
        state.phase_index = TURN_STEPS.index(("ending", "cleanup"))
        engine._enter_step()
        decision = state.pending_decision
        self.assertEqual("cleanup.discard", decision.kind)
        ctx = decision.payload_by_actor["A"]
        self.assertEqual(1, ctx["count"])
        self.assertEqual(1, sum(item["id"] == card.ref for item in ctx["hand"]))
        result = scenario.accepted_action(self, session.act, "pilot:A", {"a": "discard", "cards": [card.ref]})
        after = session.state.players["A"].zones
        self.assertCountEqual(before, after["hand"])
        self.assertCountEqual(grave + [oid], after["graveyard"])

    def test_prepared_phase_in_turn_replay(self):
        from unittest.mock import patch
        import test_phasing as phases
        from quorune.phasing import _identity, phase_out_permanent
        from quorune.preparation import compiled_prepare_spell, prepared_designation, preparation_cast_permission
        from quorune.effect_runtime import objects_stack_and_tokens as effects
        from quorune.entry_results import record_persistent_copy
        self.prepare = phases.PhasingRuntimeTests.prepare.__get__(self)
        cases = ((3, None), (3, "Blazing Firesinger"), (3, "Generic Bound Plains"),
                 (2, "Generic Bound Plains"), (1, "Blazing Firesinger"))
        for version, target in cases:
            with self.subTest(version=version, target=target):
                session = self.session(723379)
                self.assertEqual(3, session.state.phasing_lifecycle_version)
                session.state.phasing_lifecycle_version = version
                card = self.cast_prepared_creature(session, "Adventurous Eater", mana={"B": 1, "C": 2})
                engine = session.engine
                oid, incarnation = card.object_id, card.logical_object_id
                old = self.prepare_copy(session, card)
                original = prepared_designation(card).spell
                if target:
                    other = self.add(engine, target, ref="other")
                    # Capture only the copiable values in setup. A temporary copy
                    # would expire at cleanup before the untap being exercised.
                    with patch.object(effects, "_record_temporary_copy") as capture:
                        effects._apply_copy_until_end_of_turn(
                            engine, {"op":"copy_until_end_of_turn", "source":card.ref, "target":other.ref},
                            actor="A", operation="copy_until_end_of_turn", reason="fixture")
                    capture.assert_called_once()
                    record_persistent_copy(card, capture.call_args.args[1], host=engine)
                    engine.permissions.invalidate_current()
                expected = compiled_prepare_spell(engine, card)
                if target == "Generic Bound Plains":
                    self.assertIsNone(expected)
                else:
                    self.assertIsNotNone(expected)
                    self.assertEqual(target is None, expected == original)
                self.assertEqual(old.object_id, prepared_designation(card).copy_id)
                self.assertEqual(card.ref, phase_out_permanent(engine, _identity(card), actor="A", reason="fixture"))
                engine._stabilize()
                self.assertEqual("outside", old.zone)
                phases.PhasingRuntimeTests._stage_end_step(self, session, "D")
                session = self.replay(session, load=True)
                self.assertTrue(session.state.cards[oid].phased_out)
                self.assertIsNone(prepared_designation(session.state.cards[oid]).copy_id)
                phases.PhasingRuntimeTests._pass_end_step(self, session, "A")
                self.assertTrue(session.commands)
                session = self.replay(session, load=True)
                card = session.state.cards[oid]
                self.assertFalse(card.phased_out)
                self.assertIsNone(card.phasing_record)
                self.assertEqual(incarnation, card.logical_object_id)
                self.assertEqual(expected, compiled_prepare_spell(session.engine, card))
                self.assertFalse(preparation_cast_permission(session.engine, "A", session.state.cards[old.object_id]))
                link = prepared_designation(card)
                self.assertEqual(version, session.state.phasing_lifecycle_version)
                if version < 3:
                    # Historical records recreated the original inset at stabilization.
                    expected = original
                self.assertEqual(expected is None, link.phase_in_without_spell)
                if expected is None:
                    self.assertIsNone(link.copy_id)
                else:
                    self.assertEqual(expected, link.spell)
                    fresh = self.prepare_copy(session, card)
                    self.assertNotEqual(old.object_id, fresh.object_id)
                    self.assertEqual("exile", fresh.zone)
                    self.assertTrue(preparation_cast_permission(session.engine, "A", fresh))
                    self.assertFalse(preparation_cast_permission(session.engine, "B", fresh))

    def test_phase_in_precedes_sba_and_rejected_cast(self):
        from quorune.phasing import _identity, phase_out_permanent, plan_untap_phasing, commit_untap_phasing
        from quorune.preparation import prepared_designation, preparation_cast_permission
        from quorune.record import authoritative_state_hash

        session = self.session(723376)
        source = self.cast_prepared_creature(session, "Adventurous Eater", mana={"B": 1, "C": 2})
        oid, incarnation = source.object_id, source.logical_object_id
        self.fund(session, {})
        seen = set()
        for cycle in range(2):
            engine = session.engine
            source = session.state.cards[oid]
            old = self.prepare_copy(session, source)
            seen.add(old.object_id)
            self.assertEqual(source.ref, phase_out_permanent(engine, _identity(source), actor="A", reason="cycle"))
            engine._stabilize()
            self.assertEqual("outside", old.zone)
            commit_untap_phasing(engine, plan_untap_phasing(engine, "A"))
            self.assertFalse(source.phased_out)
            self.assertEqual(incarnation, source.logical_object_id)
            with self.subTest(cycle=cycle, boundary="before SBA"):
                self.assertIsNotNone(prepared_designation(source).copy_id)
            engine._stabilize()
            new = self.prepare_copy(session, source)
            self.assertNotIn(new.object_id, seen)
            self.assertTrue(preparation_cast_permission(engine, "A", new))
            self.assertFalse(preparation_cast_permission(engine, "A", old))
            before = authoritative_state_hash(session.state)
            self.reject(session, action_id="cast:" + new.ref + ":face:Have a Bite", targets=[source.ref], pay="auto")
            self.assertEqual(before, authoritative_state_hash(session.state))
            self.assertEqual(new.object_id, prepared_designation(session.state.cards[oid]).copy_id)

    def test_phase_in_uses_current_inset_without_replacing_an_existing_copy(self):
        from quorune.preparation import compiled_prepare_spell, preparation_cast_permission, prepared_designation
        from quorune.effect_runtime.objects_stack_and_tokens import _apply_copy_until_end_of_turn

        for name in ("Generic Bound Plains", "Blazing Firesinger"):
            with self.subTest(target=name):
                session = self.session(726301)
                engine = session.engine
                source = self.cast_prepared_creature(session, "Adventurous Eater", mana={"B": 1, "C": 2})
                old = self.prepare_copy(session, source)
                other = self.add(engine, name, ref="new-copiable-values")
                _apply_copy_until_end_of_turn(
                    engine, {"op": "copy_until_end_of_turn", "source": source.ref, "target": other.ref},
                    actor="A", operation="copy_until_end_of_turn", reason="Change prepared values",
                )
                current = compiled_prepare_spell(engine, source)
                self.assertEqual(name == "Generic Bound Plains", current is None)
                self.assertTrue(preparation_cast_permission(engine, "A", old))
                source.phased_out = True
                engine._stabilize()
                self.assertEqual("outside", old.zone)
                self.assertIsNone(prepared_designation(source).copy_id)
                source.phased_out = False
                engine._stabilize()
                designation = prepared_designation(source)
                self.assertIsNotNone(designation)
                if current is None:
                    self.assertIsNone(designation.copy_id)
                    self.assertFalse(preparation_cast_permission(engine, "A", old))
                    self.assertTrue(designation.phase_in_without_spell)
                    raw = designation.to_dict()
                    self.assertEqual(designation, PreparedDesignation.from_dict(raw))
                    for changed in (dict(raw, schema_version=1), dict(raw, copy_id=old.object_id),
                                    dict(raw, phase_in_without_spell=1), dict(raw, schema_version=3)):
                        with self.assertRaises(ValueError):
                            PreparedDesignation.from_dict(changed)
                    source.annotations.pop("copy_overrides", None)
                    engine.permissions.invalidate_current()
                    self.assertIsNotNone(compiled_prepare_spell(engine, source))
                    engine._stabilize()
                    self.assertIsNone(prepared_designation(source).copy_id)
                    source.phased_out = True
                    engine._stabilize()
                    source.phased_out = False
                    engine._stabilize()
                    self.assertIsNotNone(prepared_designation(source).copy_id)
                else:
                    self.assertEqual(current, designation.spell)
                    new = self.prepare_copy(session, source)
                    self.assertNotEqual(old.object_id, new.object_id)
                    self.assertTrue(preparation_cast_permission(engine, "A", new))
                    self.assertEqual(current.face_id, engine._effective_card_data(new)["name"])
                    engine._stabilize()
                    self.assertEqual(new.object_id, prepared_designation(source).copy_id)

    def test_controller_change_then_phase_cycle(self):
        from quorune.preparation import preparation_cast_permission, preparation_copy_retained
        s = self.session(727304)
        e = s.engine
        source = self.cast_prepared_creature(s, 'Adventurous Eater', mana={'B': 1, 'C': 2})
        old = self.prepare_copy(s, source)
        e.change_control(source.object_id, 'B', reason='phase cycle under new controller')
        e._stabilize()
        self.assertEqual(old.owner, 'A')
        self.assertTrue(preparation_copy_retained(e, old))
        self.assertFalse(preparation_cast_permission(e, 'A', old))
        self.assertTrue(preparation_cast_permission(e, 'B', old))
        source.phased_out = True
        e._stabilize()
        self.assertEqual(old.zone, 'outside')
        source.phased_out = False
        e._stabilize()
        new = self.prepare_copy(s, source)
        self.assertNotEqual(old.object_id, new.object_id)
        self.assertEqual(new.owner, 'B')
        self.assertFalse(preparation_cast_permission(e, 'B', old))
        self.assertTrue(preparation_cast_permission(e, 'B', new))
        self.assertFalse(preparation_cast_permission(e, 'A', new))
        self.assertNotIn(old.object_id, s.state.players['A'].zones['exile'])
        self.assertEqual(s.state.players['B'].zones['exile'].count(new.object_id), 1)
        e._stabilize()
        self.assertEqual(self.prepare_copy(s, source).object_id, new.object_id)


    def test_source_departure_and_phase_boundary_end_old_copy_without_copying_prepared_status(self):
        from quorune.preparation import become_prepared,preparation_cast_permission
        session=self.session(7227);source=self.cast_prepared_creature(session,'Adventurous Eater',mana={'B':1,'C':2})
        copy=self.prepare_copy(session,source)
        self.assertFalse(become_prepared(session.engine,source))
        vanilla=self.add(session.engine,'Generic Bound Body',ref='cannot-prepare-vanilla')
        self.assertFalse(become_prepared(session.engine,vanilla))
        source.phased_out=True;session.engine._stabilize()
        self.assertIn(PREPARED_FIELD,session.state.cards[source.object_id].annotations)
        self.assertEqual('outside',session.state.cards[copy.object_id].zone)
        self.assertFalse(preparation_cast_permission(session.engine,'A',copy))
        source.phased_out=False;session.engine._stabilize();second=self.prepare_copy(session,source)
        self.assertNotEqual(copy.object_id,second.object_id)
        session.engine.move_card(source.object_id,'exile',log=False);session.engine._stabilize()
        self.assertNotIn(PREPARED_FIELD,session.state.cards[source.object_id].annotations)
        self.assertEqual('outside',session.state.cards[second.object_id].zone)
        session.engine.move_card(source.object_id,'battlefield',controller='A',log=False);session.engine._stabilize()
        third=self.prepare_copy(session,source);self.assertNotEqual(second.object_id,third.object_id)
        self.assertFalse(preparation_cast_permission(session.engine,'A',second))
        self.fund(session,{'B':1});self.replay(session,load=True)

    def test_all_fourteen_originals_have_complete_bindings_for_both_characteristic_sets(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.semantics import SemanticRegistry
        rows=json.loads((ROOT/'tests/fixtures/preparation-cards.json').read_text(encoding='utf-8'))['cards']
        for row in (row for row in rows if row['layout']=='prepare'):
            with self.subTest(name=row['name']):
                card=self.db.by_oracle_id(row['oracle_id']);program=compile_best_available_card_program(self.db,card,semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry,capability_profile='commander_review')
                binding=bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')
                self.assertTrue(binding['strict_capability_ready'],binding['blockers'])

    def test_prepare_spell_uses_its_own_mana_draw_and_token_results(self):
        cases=(('Blazing Firesinger','Seething Song','mana'),('Landscape Painter','Vibrant Idea','draw'),
            ('Goblin Glasswright','Craft with Pride','treasure'),('Campus Composer','Aqueous Aria','elemental'),
            ('Strife Scholar','Awaken the Ages','spirits'))
        for index,(name,inset,result_kind) in enumerate(cases):
            with self.subTest(name=name):
                session=self.session(7230+index);source=self.cast_prepared_creature(session,name,mana={'W':8,'U':8,'B':8,'R':8,'G':8,'C':12})
                copy=self.prepare_copy(session,source);self.assertEqual(inset,session.engine.display_name(copy.object_id))
                self.fund(session,{'W':4,'U':6,'B':4,'R':4,'G':4,'C':8});hand=len(session.state.players['A'].zones['hand'])
                before_mana=session.state.players['A'].mana_pool['R']
                action=next(a for a in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a.get('card')==copy.ref)
                result=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
                self.assertIsNone(self.resolve(session));self.assertNotIn(PREPARED_FIELD,session.state.cards[source.object_id].annotations)
                if result_kind=='draw':self.assertEqual(hand+2,len(session.state.players['A'].zones['hand']))
                elif result_kind=='mana':self.assertEqual(before_mana-1+5,session.state.players['A'].mana_pool['R'])
                else:
                    tokens=[c for c in session.state.cards.values() if c.is_token and c.zone=='battlefield']
                    self.assertEqual(2 if result_kind=='spirits' else 1,len(tokens))
                    for token in tokens:
                        data=session.engine._effective_card_data(token)
                        if result_kind=='treasure':self.assertIn('Treasure',data['type_line'])
                        else:
                            self.assertEqual((2,2) if result_kind=='spirits' else (3,3),tuple(session.engine._numeric_stat(token.object_id,k) for k in ('power','toughness')))
                            if result_kind=='elemental':self.assertIn('flying',session.engine._combat_keywords(token))
                self.replay(session,load=True)

    def test_prepare_spell_targeted_growth_and_zone_results_use_normal_owners(self):
        for index,(name,result_kind) in enumerate((('Honorbound Page','flying'),('Quill-Blade Laureate','double_strike'),
                ('Maelstrom Artisan','destroy'),('Cheerful Osteomancer','return'),('Skycoach Conductor','blink'))):
            with self.subTest(name=name):
                session=self.session(7240+index);source=self.cast_prepared_creature(session,name,mana={'W':8,'U':8,'B':8,'R':8,'G':8,'C':12})
                target=self.add(session.engine,'Command Tower' if result_kind=='destroy' else 'Generic Bound Body',
                    zone='graveyard' if result_kind=='return' else 'battlefield',ref='prepare-target')
                old=target.logical_object_id;copy=self.prepare_copy(session,source)
                self.fund(session,{'W':4,'U':4,'B':4,'R':4,'G':4,'C':8})
                action=next(a for a in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a.get('card')==copy.ref)
                result=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'pay':'auto'});self.assertTrue(result.ok,result.summary)
                self.assertIsNone(self.resolve(session));card=session.state.cards[target.object_id]
                if result_kind in {'flying','double_strike'}:
                    self.assertEqual((3,6),tuple(session.engine._numeric_stat(card.object_id,k) for k in ('power','toughness')))
                    self.assertIn('flying' if result_kind=='flying' else 'double strike',session.engine._combat_keywords(card))
                else:
                    self.assertEqual('graveyard' if result_kind=='destroy' else 'hand' if result_kind=='return' else 'battlefield',card.zone)
                    if result_kind=='blink':self.assertNotEqual(old,card.logical_object_id)
                self.replay(session,load=True)

    def test_inset_search_and_private_discard_choices_resume_without_preparing_again(self):
        for index,name in enumerate(('Studious First-Year','Spellbook Seeker')):
            with self.subTest(name=name):
                session=self.session(7250+index);source=self.cast_prepared_creature(session,name,mana={'U':4,'G':2,'C':5})
                if index==0:land=self.add(session.engine,'Generic Bound Plains',zone='library',ref='prepare-search-land')
                else:
                    discards=[self.add(session.engine,'Generic Bound Growth',zone='hand',ref='prepare-private-discard-'+str(i)) for i in range(2)]
                copy=self.prepare_copy(session,source);self.fund(session,{'U':1,'G':1,'C':1});hand=len(session.state.players['A'].zones['hand'])
                action=next(a for a in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a.get('card')==copy.ref)
                result=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
                self.assertIsNotNone(self.resolve(session));self.assertNotIn(PREPARED_FIELD,session.state.cards[source.object_id].annotations)
                session=self.replay(session,load=True)
                if index==0:
                    self.reject(session,'B',action_id='choose',search_cards=[land.ref])
                    result=session.act('pilot:A',{'action_id':'choose','search_cards':[land.ref]})
                else:
                    for viewer in 'BCD':self.assertTrue(all(c.ref not in json.dumps(session.packet('pilot:'+viewer,full=True)) for c in discards))
                    result=session.act('pilot:A',{'action_id':'choose','cards':[c.ref for c in discards]})
                self.assertTrue(result.ok,result.summary);self.assertIsNone(self.resolve(session))
                if index==0:self.assertEqual(('battlefield',True),(session.state.cards[land.object_id].zone,session.state.cards[land.object_id].tapped))
                else:self.assertEqual(hand,len(session.state.players['A'].zones['hand']))
                self.replay(session,load=True)

    def test_rejoinder_tap_untap_and_decline_choices_all_continue_to_one_draw(self):
        for index,choice in enumerate(('tap','untap','decline')):
            with self.subTest(choice=choice):
                session=self.session(7252+index);source=self.cast_prepared_creature(session,'Elite Interceptor',mana={'W':1})
                target=self.add(session.engine,'Generic Bound Body',ref='rejoinder-target');target.tapped=choice=='untap'
                copy=self.prepare_copy(session,source);self.fund(session,{'W':1,'C':1});hand=len(session.state.players['A'].zones['hand'])
                action=next(a for a in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a.get('card')==copy.ref)
                result=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'pay':'auto'});self.assertTrue(result.ok,result.summary)
                self.assertIsNotNone(self.resolve(session))
                result=session.act('pilot:A',{'action_id':'choose','choice':choice});self.assertTrue(result.ok,result.summary)
                self.assertIsNone(self.resolve(session));self.assertEqual(choice=='tap',session.state.cards[target.object_id].tapped)
                self.assertEqual(hand+1,len(session.state.players['A'].zones['hand']));self.replay(session,load=True)

    def test_copied_creature_entry_and_token_exceptions_retain_only_alternative_spell_values(self):
        from quorune.preparation import (
            clear_prepared, compiled_prepare_spell, has_prepare_spell, preparation_cast_permission,
        )
        from quorune.preparation_model import PrepareSourceIntent

        for index,spell_name in enumerate(('Clone','Croaking Counterpart')):
            with self.subTest(spell=spell_name):
                session=self.session(7255+index);original=self.cast_prepared_creature(session,'Goblin Glasswright',mana={'R':1,'C':1})
                old_copy=self.prepare_copy(session,original)
                spell=self.add(session.engine,spell_name,zone='hand',ref='copy-preparation-creature')
                self.fund(session,{'U':1,'G':1,'C':3})
                response={'action_id':'cast:'+spell.ref,'pay':'auto'}
                if index:response['targets']=[original.ref]
                result=session.act('pilot:A',response);self.assertTrue(result.ok,result.summary)
                if not index:
                    self.assertEqual('replacement.order',self.resolve(session).kind)
                    ctx=session.packet('pilot:A',full=True)['decision']['ctx']
                    option=next(row['id'] for row in ctx['options'] if original.ref in row['id'] and not row['decline'])
                    result=session.act('pilot:A',{'action_id':'choose','replacement':option});self.assertTrue(result.ok,result.summary)
                self.assertIsNone(self.resolve(session))
                copied=next(c for c in session.state.cards.values() if c.is_token and c.zone=='battlefield') if index else session.state.cards[spell.object_id]
                new_copy=self.prepare_copy(session,copied);self.assertNotEqual(old_copy.object_id,new_copy.object_id)
                values=session.engine._effective_card_data(new_copy);self.assertEqual(('Craft with Pride','Sorcery',['R']),
                    (values['name'],values['type_line'],values['colors']))
                self.assertIsNone(values['power']);self.assertIsNone(values['toughness'])
                if index:
                    frog=session.engine._effective_card_data(copied);self.assertEqual(['G'],frog['colors']);self.assertIn('Frog',frog['type_line'])
                    self.assertEqual((1,1),tuple(session.engine._numeric_stat(copied.object_id,k) for k in ('power','toughness')))
                session = self.replay(session, load=True)
                current = session.state.cards[copied.object_id]
                self.assertTrue(clear_prepared(
                    session.engine, PrepareSourceIntent(current.object_id, current.logical_object_id),
                ))
                self.assertTrue(has_prepare_spell(session.engine, current))
                self.assertEqual("Craft with Pride", compiled_prepare_spell(session.engine, current).face_id)
                self.assertFalse(preparation_cast_permission(session.engine, "A", session.state.cards[new_copy.object_id]))
                self.assertTrue(preparation_cast_permission(session.engine, "A", session.state.cards[old_copy.object_id]))
                current.face_down = True
                self.assertFalse(has_prepare_spell(session.engine, current))
                current.face_down = False
                self.assertTrue(has_prepare_spell(session.engine, current))

    def test_existing_humility_suppresses_entry_but_face_down_or_inset_copies_have_no_prepare_alternative(self):
        from quorune.preparation import compiled_prepare_spell,become_prepared
        session=self.session(7257);self.add(session.engine,'Humility',ref='before-entry-humility')
        source=self.add(session.engine,'Adventurous Eater',zone='hand',ref='unprepared-humble-source')
        self.fund(session,{'B':1,'C':2});result=session.act('pilot:A',{'action_id':'cast:'+source.ref,'pay':'auto'})
        self.assertTrue(result.ok,result.summary);self.assertIsNone(self.resolve(session))
        self.assertNotIn(PREPARED_FIELD,session.state.cards[source.object_id].annotations)
        self.assertFalse(any(PREPARE_COPY_FIELD in c.annotations for c in session.state.cards.values()))
        # The current face-down characteristic boundary removes the alternative,
        # while a previously prepared permanent would retain its captured link.
        source=session.state.cards[source.object_id];source.face_down=True
        self.assertIsNone(compiled_prepare_spell(session.engine,source));self.assertFalse(become_prepared(session.engine,source))
        session=self.session(7258);source=self.cast_prepared_creature(session,'Adventurous Eater',mana={'B':1,'C':2})
        self.assertIsNone(compiled_prepare_spell(session.engine,self.prepare_copy(session,source)))
        self.replay(session,load=True)

    def test_preparation_faces_keep_the_normal_printed_values_across_zones(self):
        from quorune.carddb_characteristics import base_card_characteristics
        from quorune.model import CardInstance
        from quorune.preparation import preparation_cast_face
        from quorune.errors import GameRuleError

        record = self.db.lookup("Adventurous Eater")
        front, inset = record.faces
        for zone in ("library", "hand", "stack", "battlefield", "graveyard", "exile", "command"):
            for face in (None, front["name"], inset["name"]):
                with self.subTest(zone=zone, active_face=face):
                    card = CardInstance("physical", "P1", record.oracle_id, record.name,
                                        "A", "A", zone, active_face=face)
                    values = base_card_characteristics(card, record)
                    for key in ("name", "mana_cost", "type_line", "oracle_text", "power", "toughness"):
                        self.assertEqual(front[key], values[key], key)
                    self.assertEqual(front["name"], preparation_cast_face(card, record, front["name"]))
                    with self.assertRaises(GameRuleError):
                        preparation_cast_face(card, record, inset["name"])

    def test_inset_name_choice_rejects_combined_name_and_replays(self):
        from tests.test_semantic_choice_characterization import SemanticChoiceCharacterizationTests
        from quorune.record import authoritative_state_hash

        for name in ("Have a Bite", "Adventurous Eater"):
            with self.subTest(name=name):
                session = self.session(7235075)
                SemanticChoiceCharacterizationTests._begin_choice(
                    self, session, {"op": "choose_card_name", "player": "A"},
                )
                before = authoritative_state_hash(session.state)
                for seat, answer in (("B", name), ("A", "Adventurous Eater // Have a Bite")):
                    result = session.act("pilot:" + seat, {"action_id": "choose", "card_name": answer})
                    self.assertFalse(result.ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                result = session.act("pilot:A", {"action_id": "choose", "card_name": name.lower()})
                self.assertTrue(result.ok, result.summary)
                event, = (event for event in session.state.events if event.code == "card.name.chosen")
                self.assertEqual(name, event.details["card_name"])
                self.replay(session, load=True)

    def test_inset_names_and_normal_card_names_remain_individually_nameable(self):
        session=self.session(7259)
        self.assertEqual({'have a bite':'Have a Bite'},session.engine._semantic_choice_canonical_names({'card_name':'Have a Bite'}))
        self.assertEqual({'adventurous eater':'Adventurous Eater'},session.engine._semantic_choice_canonical_names({'card_name':'Adventurous Eater'}))
        self.assertEqual({'counterspell':'Counterspell'},session.engine._semantic_choice_canonical_names({'card_name':'Counterspell'}))
        self.assertEqual({},session.engine._semantic_choice_canonical_names({'card_name':'Adventurous Eater // Have a Bite'}))

    def test_linked_copy_rejects_malformed_or_changed_source_identity(self):
        from quorune.preparation import preparation_cast_permission
        from quorune.errors import GameRuleError
        session=self.session(7260);source=self.cast_prepared_creature(session,'Adventurous Eater',mana={'B':1,'C':2})
        copy=self.prepare_copy(session,source);raw=dict(copy.annotations[PREPARE_COPY_FIELD])
        for change in ({'source_id':[]},{'source_identity':True},{'copy_id':[]},{'extra':1}):
            copy.annotations[PREPARE_COPY_FIELD]={**raw,**change}
            with self.assertRaises(GameRuleError):preparation_cast_permission(session.engine,'A',copy)
        copy.annotations[PREPARE_COPY_FIELD]={**raw,'source_identity':'stale@1'}
        self.assertFalse(preparation_cast_permission(session.engine,'A',copy))
        copy.annotations[PREPARE_COPY_FIELD]=raw
        self.assertTrue(preparation_cast_permission(session.engine,'A',copy))

    def test_pending_inset_mana_replacement_keeps_prepared_until_cast_succeeds(self):
        from quorune.damage_prevention_creation import PreventionShieldCreationRequest,PreventionSubjectAllocation,plan_prevention_shield_creation,commit_prevention_shield_creation
        from quorune.damage_modifier_state import PreventionMode,DamageModifierDuration
        session=self.session(7261);source=self.cast_prepared_creature(session,'Landscape Painter',mana={'U':1,'C':1})
        copy=self.prepare_copy(session,source);reef=self.add(session.engine,'Shivan Reef',ref='prepare-payment-reef')
        for label in ('one','two'):
            request=PreventionShieldCreationRequest(source_id='fixture:prepare-prevention:'+label,controller='A',mode=PreventionMode.AMOUNT,
                duration=DamageModifierDuration.UNTIL_END_OF_TURN,subjects=(PreventionSubjectAllocation('A',1),),label='Prevent '+label)
            commit_prevention_shield_creation(session.engine,plan_prevention_shield_creation(session.engine,request))
        self.fund(session,{'C':4});hand=len(session.state.players['A'].zones['hand'])
        action=next(a for a in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a.get('card')==copy.ref)
        result=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.assertEqual('replacement.order',session.state.pending_decision.kind)
        self.assertIn(PREPARED_FIELD,session.state.cards[source.object_id].annotations);self.assertEqual('exile',session.state.cards[copy.object_id].zone)
        self.assertFalse(session.state.cards[reef.object_id].tapped);self.assertEqual(4,session.state.players['A'].mana_pool['C'])
        session=self.replay(session,load=True);ctx=session.packet('pilot:A',full=True)['decision']['ctx']
        result=session.act('pilot:A',{'action_id':'choose','replacement':ctx['options'][0]['id']});self.assertTrue(result.ok,result.summary)
        self.assertNotIn(PREPARED_FIELD,session.state.cards[source.object_id].annotations)
        self.assertIsNone(self.resolve(session));self.assertEqual(hand+2,len(session.state.players['A'].zones['hand']));self.replay(session,load=True)

    def test_stack_copy_keeps_prepare_spell_status_and_source_is_consumed_only_once(self):
        session=self.session(7262);source=self.cast_prepared_creature(session,'Goblin Glasswright',mana={'R':1,'C':1})
        copy=self.prepare_copy(session,source);twincast=self.add(session.engine,'Twincast',seat='B',zone='hand',ref='copy-prepare-spell')
        session.state.players['B'].mana_pool.update({'U':2});self.fund(session,{'R':1})
        action=next(a for a in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a.get('card')==copy.ref)
        result=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        original=session.state.stack[-1];self.assertTrue(session.act('pilot:A',{'action_id':'pass'}).ok)
        result=session.act('pilot:B',{'action_id':'cast:'+twincast.ref,'targets':[original.ref],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        for _ in range(32):
            copied=next((item for item in session.state.stack if item.kind=='spell_copy'),None)
            if copied is not None:break
            result=session.act(session.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
        else:self.fail('The prepare spell copy was not created')
        values=session.engine._copyable_characteristics(session.state.cards[copied.card_object_id])
        self.assertIs(True,values['is_prepare_spell']);self.assertNotIn(PREPARED_FIELD,session.state.cards[source.object_id].annotations)
        self.assertIsNone(self.resolve(session));self.assertEqual(2,len([card for card in session.state.cards.values() if card.is_token and card.zone=='battlefield']))
        self.replay(session,load=True)

    def test_preparation_producer_dependency_copy_lifetime_and_consumption_mutants_are_killed(self):
        from unittest.mock import patch
        from quorune.rules.capabilities import CapabilityRegistry
        card=preparation_record()
        with patch('quorune.compiler.preparation_nodes.preparation_entry_node',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(card,capability_registry=self.registry).status)
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        for dependency in ('card.preparation.fixed_entry_spell','zone.entry.fixed_copy','casting.cost.modifier.fixed_query','target.revalidate_resolution'):
            changed=json.loads(json.dumps(raw));next(row for row in changed['capabilities'] if row['id']==dependency).update(status='blocked',blockers=['Preparation dependency omitted'])
            self.assertNotEqual('exact',compile_oracle_card(card,capability_registry=CapabilityRegistry(changed)).status)
        method='test_actual_entry_creates_public_persistent_inset_copy_and_native_cast_unprepares_once'
        for target,value in (('quorune.preparation._create_prepare_spell_copy',None),('quorune.preparation.preparation_copy_retained',False),
                ('quorune.preparation.consume_prepared_cast',None)):
            with patch(target,return_value=value):
                with self.assertRaises(AssertionError):getattr(type(self)(method),method)()
        method='test_source_departure_and_phase_boundary_end_old_copy_without_copying_prepared_status'
        with patch('quorune.preparation.preparation_copy_retained',return_value=True):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()
        method='test_current_controller_owns_the_copy_permission_after_control_and_ability_loss'
        with patch('quorune.preparation.preparation_cast_permission',side_effect=lambda host,seat,copy:copy.zone=='exile' and copy.owner==seat):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()

    def test_existing_preparation_survives_new_noncreature_copiable_values_but_cannot_be_regained(self):
        from quorune.preparation import compiled_prepare_spell,preparation_cast_permission,become_prepared
        from quorune.effect_runtime.objects_stack_and_tokens import _apply_copy_until_end_of_turn
        session=self.session(7263);source=self.cast_prepared_creature(session,'Adventurous Eater',mana={'B':1,'C':2})
        copy=self.prepare_copy(session,source);land=self.add(session.engine,'Generic Bound Plains',ref='prepared-copy-becomes-land')
        _apply_copy_until_end_of_turn(session.engine,{'op':'copy_until_end_of_turn','source':source.ref,'target':land.ref},
            actor='A',operation='copy_until_end_of_turn',reason='Prepared designation survives a copiable-value change')
        self.assertIsNone(compiled_prepare_spell(session.engine,source));self.assertTrue(preparation_cast_permission(session.engine,'A',copy))
        self.assertIn(PREPARED_FIELD,source.annotations);self.assertFalse(become_prepared(session.engine,source))
        target=self.add(session.engine,'Generic Bound Body',ref='land-prepared-target');self.fund(session,{'B':1})
        action=next(a for a in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a.get('card')==copy.ref)
        result=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(session));self.assertNotIn(PREPARED_FIELD,session.state.cards[source.object_id].annotations)
        self.assertFalse(become_prepared(session.engine,session.state.cards[source.object_id]));self.replay(session,load=True)

    def test_rules_authorized_free_base_can_apply_to_an_inset_copy_without_consuming_it_during_offers(self):
        from quorune.rules.casting.costs import build_cast_cost_options
        from quorune.rules.casting.proposal import _spell_semantic_key
        session=self.session(7264);source=self.cast_prepared_creature(session,'Landscape Painter',mana={'U':1,'C':1})
        copy=self.prepare_copy(session,source);self.fund(session,{})
        program=session.engine.semantics.get(_spell_semantic_key(self.db.lookup('Landscape Painter'),self.db.lookup('Landscape Painter').faces[1]))
        options=build_cast_cost_options(session.engine,'A',copy,program,hint=True,force_without_mana_cost=True)
        self.assertEqual(1,len(options));self.assertFalse(sum(options[0].to_dict()['requirements'].values()))
        self.assertIn(PREPARED_FIELD,session.state.cards[source.object_id].annotations);self.assertEqual('exile',session.state.cards[copy.object_id].zone)


    def test_source_preparation_withdrawal_rejects_a_complete_program(self):
        from quorune.card_programs import bind_semantic_program_runtime
        from quorune.preparation import preparation_result_spells
        from quorune.preparation_model import PREPARATION_RESULT_CAPABILITY

        session = self.session(722_310_001)
        source = self.add(session.engine, "Emeritus of Ideation")
        self.assert_closed(session, source)
        program, = (
            candidate for candidate in session.engine.semantics.programs_for_oracle(source.oracle_id)
            if preparation_result_spells(candidate.effects)
        )
        def bind(value):
            return bind_semantic_program_runtime(value, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(bind(program)["strict"])
        dependencies = tuple(dep for dep in program.capability_dependencies if dep != PREPARATION_RESULT_CAPABILITY)
        withdrawn = replace(program, capability_dependencies=dependencies, capability_closure=self.registry.closure(
            dependencies, profile="commander_review").to_dict())
        result = bind(withdrawn)
        self.assertFalse(result["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{PREPARATION_RESULT_CAPABILITY}", result["blockers"])
        incomplete = {key: value for key, value in program.provenance.items() if key != "card_program_admission"}
        self.assertFalse(bind(replace(program, provenance=incomplete))["strict"])

    def test_actual_aviator_token_attack_prepares_its_inset_and_casts(self):
        session = self.session(722_310_002)
        original = self.add(session.engine, "Encouraging Aviator")
        recipe = self.add(session.engine, "Croaking Counterpart", zone="hand")
        self.add(session.engine, "Fervor")
        self.add(session.engine, "Island")
        private = self.add(session.engine, "Generic Bound Growth", seat="D", zone="hand", ref="prepare-hidden-hand")
        for card in (original, recipe):
            self.assert_closed(session, card)
        self.fund(session, {"U": 1, "G": 1, "C": 1})
        self.cast_for(session, "A", recipe, (original.ref,))
        self.assertIsNone(self.resolve(session))
        frog, = [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"]
        frog_data = session.engine._effective_card_data(frog)
        self.assertEqual(["G"], frog_data["colors"])
        self.assertIn("Frog", frog_data["type_line"])
        self.assertNotIn(PREPARED_FIELD, frog.annotations)
        self.attack(session, [(frog, "B")])
        self.assertEqual(1, self.trigger_count(session, frog))
        self.assertIsNone(self.resolve(session))
        copy = self.prepare_copy(session, frog)
        self.assertNotIn(PREPARED_FIELD, session.state.cards[original.object_id].annotations)
        values = session.engine._effective_card_data(copy)
        self.assertEqual(("Jump", "Instant", ["U"]), (values["name"], values["type_line"], values["colors"]))
        self.assertIsNone(values["power"])
        self.assertIsNone(values["toughness"])
        session = self.replay(session, load=True)
        self.priority(session, "A")
        offer = self.action(session, "A", copy)
        self.reject(session, "B", action_id=offer["id"], targets=[frog.ref], pay="auto")
        self.cast_for(session, "A", copy, (frog.ref,))
        self.assertIsNone(self.resolve(session))
        self.assertNotIn(PREPARED_FIELD, session.state.cards[frog.object_id].annotations)
        self.assertIn("flying", session.engine._combat_keywords(session.state.cards[frog.object_id]))
        for seat in "ABC":
            self.assertNotIn(private.ref, json.dumps(session.packet("pilot:" + seat, full=True)))
        self.replay(session)

    def test_actual_aviator_trigger_ignores_the_returned_incarnation(self):
        session = self.session(722_310_003)
        source = self.add(session.engine, "Encouraging Aviator")
        source.acquired_control_turn_count = -1
        blink = self.add(session.engine, "Cloudshift", zone="hand")
        self.add(session.engine, "Generic Bound Plains", ref="prepare-blink-plains")
        self.assert_closed(session, source)
        self.assert_closed(session, blink)
        self.fund(session, {})
        self.attack(session, [(source, "B")])
        self.assertEqual(1, self.trigger_count(session, source))
        old_identity = source.logical_object_id
        self.cast_for(session, "A", blink, (source.ref,))
        self.resolve_top(session)
        self.assertEqual(1, self.trigger_count(session, source))
        current = session.state.cards[source.object_id]
        self.assertEqual("battlefield", current.zone)
        self.assertNotEqual(old_identity, current.logical_object_id)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertNotIn(PREPARED_FIELD, session.state.cards[source.object_id].annotations)
        self.assertFalse(any(PREPARE_COPY_FIELD in card.annotations for card in session.state.cards.values()))
        self.replay(session)

    def test_actual_leech_prepares_once_per_turn_then_casts_its_inset(self):
        session = self.session(722_310_004)
        source = self.add(session.engine, "Leech Collector")
        gains = [self.add(session.engine, "Chaplain's Blessing", zone="hand", ref=f"prepare-gain-{i}") for i in range(2)]
        self.assert_closed(session, source)
        self.fund(session, {"W": 2, "B": 1})
        self.cast_for(session, "A", gains[0])
        self.assertIsNone(self.resolve(session))
        copy = self.prepare_copy(session, source)
        self.assertEqual("Bloodletting", session.engine.display_name(copy.object_id))
        before = {seat: session.state.players[seat].life for seat in "BCD"}
        self.cast_for(session, "A", copy)
        self.assertIsNone(self.resolve(session))
        self.assertEqual({seat: life - 2 for seat, life in before.items()},
                         {seat: session.state.players[seat].life for seat in "BCD"})
        self.cast_for(session, "A", gains[1])
        self.assertIsNone(self.resolve(session))
        self.assertNotIn(PREPARED_FIELD, session.state.cards[source.object_id].annotations)
        self.replay(session, load=True)

    def test_actual_silvertongue_counts_two_gains_at_net_zero_and_keeps_one_first_gain(self):
        for count in (1, 2):
            with self.subTest(committed_gains=count):
                session = self.session(722_329_020 + count)
                engine = session.engine
                source = self.add(engine, "Scheming Silvertongue")
                leech = self.add(engine, "Leech Collector")
                pingers = []
                for index in range(count):
                    pinger = self.add(engine, "Prodigal Sorcerer", ref=f"silvertongue-pinger-{index}")
                    pinger.acquired_control_turn_count = -1
                    collar = self.add(engine, "Basilisk Collar", ref=f"silvertongue-collar-{index}")
                    attach_objects(session.state.cards, collar, pinger,
                                   source_timestamp=collar.zone_timestamp, players=session.state.players)
                    self.add(engine, "Swamp", ref=f"silvertongue-swamp-{index}")
                    pingers.append(pinger)
                for card in (source, leech, pingers[0], collar):
                    self.assert_closed(session, card)
                session.state.players["A"].life = 1
                self.fund(session, {})
                for pinger in pingers:
                    self.priority(session, "A")
                    offer = next(row for row in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                                 if row["id"].startswith(f"activate:{pinger.ref}:"))
                    command = {"action_id": offer["id"], "targets": ["A"], "pay": "auto"}
                    self.reject(session, "C", **command)
                    accepted = scenario.accepted_action(self, session.act, "pilot:A", command)
                    self.assertIsNone(self.resolve(session))
                    self.assertIn("A", session.engine.active_seats)
                    self.assertEqual(1, session.state.players["A"].life)
                history = [(event.kind, event.amount) for event in session.state.turn_history.events
                           if event.target == "A"]
                self.assertEqual(count, history.count(("player_gained_life", 1)))
                self.assertEqual(count, history.count(("player_lost_life", 1)))
                self.assertEqual(1, history.count(("first_life_gain", 0)))
                self.assertEqual("Bloodletting", engine.display_name(self.prepare_copy(session, leech).object_id))
                self.until(session, lambda game: game.state.phase == "postcombat_main" and game.state.step == "main")
                self.assertEqual(int(count == 2), self.trigger_count(session, source))
                self.assertIsNone(self.resolve(session))
                if count == 1:
                    self.assertNotIn(PREPARED_FIELD, session.state.cards[source.object_id].annotations)
                else:
                    copy = self.prepare_copy(session, source)
                    self.assertEqual("Sign in Blood", engine.display_name(copy.object_id))
                    target = session.state.players["B"]
                    before_life = target.life
                    before_hand = set(target.zones["hand"])
                    self.cast_for(session, "A", copy, ("B",))
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual(before_life - 2, session.state.players["B"].life)
                    drawn = set(session.state.players["B"].zones["hand"]) - before_hand
                    self.assertEqual(2, len(drawn))
                    packet = json.dumps(session.packet("pilot:A", full=True))
                    for object_id in drawn:
                        self.assertNotIn(json.dumps(session.state.cards[object_id].ref), packet)
                    self.assertNotIn(PREPARED_FIELD, session.state.cards[source.object_id].annotations)
                self.replay(session, load=True)

    def test_actual_ideation_payment_keeps_one_prepared_copy(self):
        for prepared in (False, True):
            with self.subTest(prepared=prepared):
                session = self.session(722_310_005 + prepared)
                cards = [self.add(session.engine, "Generic Bound Body", zone="graveyard", ref=f"prepare-exile-{i}")
                         for i in range(8)]
                foreign = self.add(session.engine, "Generic Bound Body", seat="B", zone="graveyard", ref="prepare-foreign-grave")
                private = self.add(session.engine, "Generic Bound Growth", seat="D", zone="hand", ref="prepare-payment-private")
                self.add(session.engine, "Fervor")
                self.add(session.engine, "Island")
                source = self.cast_prepared_creature(session, "Emeritus of Ideation", mana={"U": 3, "C": 3})
                self.assert_closed(session, source)
                old = self.prepare_copy(session, source)
                if not prepared:
                    self.cast_for(session, "A", old, ("A",))
                    self.assertIsNone(self.resolve(session))
                    self.assertNotIn(PREPARED_FIELD, session.state.cards[source.object_id].annotations)
                self.attack(session, [(source, "B")])
                pending = self.resolve(session)
                self.assertEqual("semantic.choice", pending.kind)
                self.assertEqual(("pilot:A",), tuple(session.pending_principals()))
                action = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal_actions"][0]
                self.assertNotIn(foreign.ref, action["choice_schema"]["legal_refs"])
                refs = [card.ref for card in cards]
                self.reject(session, "B", action_id="choose", cards=refs)
                self.reject(session, action_id="choose", cards=refs[:-1])
                session = self.replay(session, load=True)
                accepted = session.act("pilot:A", {"action_id": "choose", "cards": refs})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertIsNone(self.resolve(session))
                self.assertTrue(all(session.state.cards[card.object_id].zone == "exile" for card in cards))
                self.assertEqual("graveyard", session.state.cards[foreign.object_id].zone)
                new = self.prepare_copy(session, source)
                self.assertEqual(prepared, old.object_id == new.object_id)
                self.assertEqual("Ancestral Recall", session.engine.display_name(new.object_id))
                self.assertEqual([new.object_id], [card.object_id for card in session.state.cards.values()
                                 if card.zone == "exile" and PREPARE_COPY_FIELD in card.annotations])
                for seat in "ABC":
                    self.assertNotIn(private.ref, json.dumps(session.packet("pilot:" + seat, full=True)))
                self.replay(session)

    def test_source_preparation_mutant_omits_the_native_result(self):
        from unittest.mock import patch

        with patch("quorune.preparation.resolve_prepare_source", return_value=False):
            with self.assertRaises(AssertionError):
                self.test_actual_aviator_token_attack_prepares_its_inset_and_casts()


    def test_actual_harmonized_trio_pays_distinct_taps_and_resolves_its_inset(self):
        for blink in (False, True):
            with self.subTest(source_blinks=blink):
                session = self.session(722_831_020 + blink)
                engine = session.engine
                source = self.add(engine, "Harmonized Trio")
                source.acquired_control_turn_count = -1
                helper = self.add(engine, "Generic Bound Body", ref="trio-new-helper")
                helper.acquired_control_turn_count = session.state.players["A"].turns_begun
                next_helper = self.add(engine, "Memnite", zone="hand", ref="trio-memnite")
                enemy = self.add(engine, "Generic Bound Body", seat="B", ref="trio-foreign-helper")
                self.add(engine, "Island", ref="trio-inset-mana")
                response = self.add(engine, "Cloudshift", zone="hand") if blink else None
                self.assert_closed(session, source)
                self.fund(session, {"W": 1} if blink else {})

                prefix = f"activate:{source.ref}:"
                packet = session.packet("pilot:A", full=True)
                self.assertFalse(any(row["id"].startswith(prefix) for row in packet["decision"]["ctx"]["legal"]["actions"]))
                self.cast_for(session, "A", next_helper)
                self.assertIsNone(self.resolve(session))
                self.priority(session, "A")
                self.assertEqual("battlefield", session.state.cards[next_helper.object_id].zone)
                offer = next(row for row in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                             if row["id"].startswith(prefix))
                cost = offer["cost_summary"]["choose_cost"][0]
                self.assertEqual({helper.ref, next_helper.ref}, set(cost["legal_refs"]))
                for refs in ([source.ref, helper.ref], [helper.ref, helper.ref], [helper.ref, enemy.ref], [helper.ref]):
                    self.reject(session, "A", action_id=offer["id"], cost_cards=refs, pay="auto")
                refs = [helper.ref, next_helper.ref]
                self.reject(session, "B", action_id=offer["id"], cost_cards=refs, pay="auto")
                accepted = session.act("pilot:A", {"action_id": offer["id"], "cost_cards": refs, "pay": "auto"})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertTrue(all(session.state.cards[card.object_id].tapped for card in (source, helper, next_helper)))
                self.assertNotIn(PREPARED_FIELD, session.state.cards[source.object_id].annotations)

                if response is not None:
                    incarnation = session.state.cards[source.object_id].logical_object_id
                    self.cast_for(session, "A", response, (source.ref,))
                    self.resolve_top(session)
                    self.assertNotEqual(incarnation, session.state.cards[source.object_id].logical_object_id)
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                self.assertTrue(all(session.state.cards[card.object_id].tapped for card in (helper, next_helper)))
                if blink:
                    self.assertNotIn(PREPARED_FIELD, session.state.cards[source.object_id].annotations)
                    self.assertFalse(any(PREPARE_COPY_FIELD in card.annotations for card in session.state.cards.values()))
                else:
                    copy = self.prepare_copy(session, source)
                    self.assertEqual("Brainstorm", session.engine.display_name(copy.object_id))
                    player = session.state.players["A"]
                    before = set(player.zones["hand"])
                    self.cast_for(session, "A", copy)
                    pending = self.resolve(session)
                    self.assertEqual("semantic.choice", pending.kind)
                    drawn = [session.state.cards[object_id].ref for object_id in player.zones["hand"] if object_id not in before]
                    self.assertEqual(3, len(drawn))
                    selected = [drawn[-1], drawn[0]]
                    self.reject(session, "B", action_id="choose", cards=selected)
                    accepted = session.act("pilot:A", {"action_id": "choose", "cards": selected})
                    self.assertTrue(accepted.ok, accepted.summary)
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual(selected, [session.state.cards[oid].ref for oid in reversed(player.zones["library"][-2:])])
                    self.assertNotIn(PREPARED_FIELD, session.state.cards[source.object_id].annotations)
                self.replay(session)
