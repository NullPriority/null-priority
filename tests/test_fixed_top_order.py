"""Look/order pins a private permutation; it is not a Scry instruction."""
from quorune.rules.capabilities import read_capability_registry_document
from dataclasses import replace
from types import SimpleNamespace
import json,unittest
from unittest.mock import patch
from common import ROOT
from quorune.library_order_model import FixedTopLibraryOrderSpec,TOP_ORDER_OPERATION,TOP_ORDER_CAPABILITY,SHUFFLE_CAPABILITY,fixed_shuffle_effect,validate_fixed_shuffle_effect
from quorune.semantic_choices.fixed_top_order import FIXED_TOP_ORDER_HANDLERS
from quorune.semantic_choices.ordering import LibraryOrderingHandler
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from test_qualified_zone_event_queries import query_record


def ordering_query(refs=('first','second')):
    rows={ref:SimpleNamespace(ref=ref,printed_name='Private '+ref,logical_object_id=ref+'@0') for ref in refs}
    return SimpleNamespace(rows=rows,library_refs=lambda *_a,**_kw:refs,object=lambda ref,**_kw:rows.get(ref))


class FixedTopOrderModelTests(unittest.TestCase):
    def test_life_paid_top_cycle_binds_only_the_complete_private_spell(self):
        from quorune.compiler.fixed_top_order_templates import fixed_top_order_template
        from quorune.library_order_model import paid_private_top_cycle_effect, validate_paid_private_top_cycle
        from quorune.rules.library_order_shapes import paid_private_top_cycle_runtime_dependencies

        text = ("Look at the top five cards of your library. As many times as you choose, you may pay 1 life, "
                "put those cards on the bottom of your library in any order, then look at the top five cards of your library. "
                "Then shuffle and put the last cards you looked at this way on top in any order.")
        record = replace(query_record(text), type_line="Instant", mana_cost="{U}{B}")
        ir = compile_oracle_card(record, capability_registry=load_default_capability_registry(),
                                 capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((paid_private_top_cycle_effect(),), node.effects)
        self.assertEqual((0, len(text)), (node.span.start, node.span.end))
        for wrong in (
            text.replace("pay 1 life", "pay 2 life"),
            text.replace("on the bottom", "into your graveyard"),
            text.replace("As many times as you choose", "Once"),
            text.replace("Then shuffle and ", "Then "),
        ):
            self.assertIsNone(fixed_top_order_template(wrong))
        for replacement in ({"count": 4}, {"paid_private_top_cycle": True}, {"player": "B"}):
            with self.assertRaises(ValueError):
                validate_paid_private_top_cycle({**node.effects[0], **replacement})

        program = dict(effects=node.effects, handlers=(), event="resolve", active_zone="stack",
                       cost_schema=None, event_condition=None, target_schema=None)
        self.assertTrue(paid_private_top_cycle_runtime_dependencies(SimpleNamespace(**program)))
        for invalid in ({"event": "activate"}, {"target_schema": {"count": 1}}):
            with self.assertRaises(ValueError):
                paid_private_top_cycle_runtime_dependencies(SimpleNamespace(**{**program, **invalid}))

    def test_shuffle_lowering_has_one_owner_and_rejects_other_seat(self):
        from quorune.semantic_runtime.context import ReadOnlyHandlerContext, SemanticNodeError
        from quorune.semantic_runtime.intents import ShuffleLibraryIntent
        from quorune.semantic_runtime.library_shuffle import FixedLibraryShuffleHandler
        context=ReadOnlyHandlerContext.from_sequences(actor='A',default_reason='Explicit shuffle',seats=('A','B'),active_seats=('A','B'),apnap_order=('A','B'))
        handler=FixedLibraryShuffleHandler()
        plan=handler.lower(fixed_shuffle_effect('A'),context)
        self.assertEqual((ShuffleLibraryIntent(actor='A',player='A',reason='Explicit shuffle'),),plan.intents)
        for effect in (fixed_shuffle_effect('B'),fixed_shuffle_effect('foreign'),{**fixed_shuffle_effect('A'),'count':1}):
            with self.assertRaises(SemanticNodeError):handler.lower(effect,context)

    def test_new_order_and_shuffle_schemas_reject_open_or_malformed_fields(self):
        for count in (1,2,10):self.assertEqual(count,FixedTopLibraryOrderSpec.from_effect(FixedTopLibraryOrderSpec(count).effect()).count)
        for count in (True,0,-1,11,'4'):
            with self.assertRaises(ValueError):FixedTopLibraryOrderSpec(count)
        for change in ({'player':None},{'extra':1},{'count':False}):
            with self.assertRaises(ValueError):FixedTopLibraryOrderSpec.from_effect({**FixedTopLibraryOrderSpec(4).effect(),**change})
        self.assertEqual('$controller',validate_fixed_shuffle_effect(fixed_shuffle_effect()))
        for change in ({'player':True},{'extra':0},{'op':'scry'}):
            with self.assertRaises(ValueError):validate_fixed_shuffle_effect({**fixed_shuffle_effect(),**change})

    def test_exact_private_top_set_and_incarnation_survive_one_complete_order(self):
        handler=FIXED_TOP_ORDER_HANDLERS[0];query=ordering_query();context=SimpleNamespace(actor='A',stack_controller='A',stack_ref='S1',stack_label='Typed order',query=query)
        p=handler.prepare(FixedTopLibraryOrderSpec(4).effect('A'),context);self.assertEqual(('first','second'),tuple(p.continuation_effect['_looked_refs']));continuation=SimpleNamespace(effect=p.continuation_effect)
        for refs in ([],['first'],['first','first'],['first','foreign']):
            with self.assertRaises(SemanticChoiceError):handler.complete(continuation,{'cards':refs},query)
        result=handler.complete(continuation,{'cards':['second','first']},query);self.assertEqual(('second','first'),result.intents[0].refs_top_first)
        query.rows['first'].logical_object_id='first@1'
        with self.assertRaises(SemanticChoiceError):handler.complete(continuation,{'cards':['second','first']},query)

    def test_empty_order_does_not_invent_a_choice_and_foreign_actor_rejects(self):
        handler=FIXED_TOP_ORDER_HANDLERS[0];query=ordering_query(());context=SimpleNamespace(actor='A',stack_controller='A',stack_ref='S1',stack_label='Empty order',query=query)
        result=handler.prepare(FixedTopLibraryOrderSpec(4).effect('A'),context);self.assertIsNone(result.request);self.assertIsNotNone(result.auto_continue)
        with self.assertRaises(SemanticChoiceError):handler.prepare(FixedTopLibraryOrderSpec(4).effect('B'),context)

    def test_omitted_incarnation_guard_mutant_is_killed(self):
        handler=FIXED_TOP_ORDER_HANDLERS[0];query=ordering_query();context=SimpleNamespace(actor='A',stack_controller='A',stack_ref='S1',stack_label='Typed order',query=query);p=handler.prepare(FixedTopLibraryOrderSpec(2).effect('A'),context);continuation=SimpleNamespace(effect=p.continuation_effect);query.rows['first'].logical_object_id='first@1'
        def witness():
            with self.assertRaises(SemanticChoiceError):handler.complete(continuation,{'cards':['first','second']},query)
        witness()
        with patch.object(type(handler),'complete',LibraryOrderingHandler.complete),self.assertRaises(AssertionError):witness()


    def test_hand_top_pins_the_private_subset_and_current_incarnations(self):
        from quorune.library_order_model import FixedHandTopOrderSpec
        from quorune.semantic_choices.fixed_top_order import FixedHandTopOrderingHandler

        rows = [SimpleNamespace(ref=ref, printed_name=ref, logical_object_id=ref + "@0", known_to_actor=True)
                for ref in ("first", "second", "third")]
        query = SimpleNamespace(active_seats=("A", "B"), objects=lambda **_filters: tuple(rows))
        context = SimpleNamespace(actor="A", stack_controller="A", stack_ref="S1", stack_label="Order hand", query=query)
        handler = FixedHandTopOrderingHandler()
        effect = FixedHandTopOrderSpec(2).effect("A")
        prepared = handler.prepare(effect, context)
        self.assertEqual("actor_private", prepared.request.choice.visibility)
        self.assertEqual("top_to_bottom", prepared.request.choice.choice_schema()["order"])
        continuation = SimpleNamespace(effect=prepared.continuation_effect)
        for invalid in ([], ["first"], ["first", "first"], ["first", "B-hand"], ["first", "second", "third"]):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(continuation, {"cards": invalid}, query)
        result = handler.complete(continuation, {"cards": ["third", "first"]}, query)
        intent, = result.intents
        self.assertEqual(("first", "third"), intent.object_refs)
        self.assertEqual(("hand",), intent.expected_zones)
        self.assertEqual("library", intent.destination)
        self.assertTrue(intent.owned_only)
        rows[0].logical_object_id = "first@1"
        with self.assertRaisesRegex(SemanticChoiceError, "pinned hand"):
            handler.complete(continuation, {"cards": ["third", "first"]}, query)
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(FixedHandTopOrderSpec(2).effect("B"), context)
        rows.clear()
        empty = handler.prepare(effect, context)
        self.assertIsNone(empty.request)
        self.assertIsNotNone(empty.auto_continue)

    def test_hand_top_batch_order_mutant_is_killed(self):
        from quorune.semantic_choices.fixed_top_order import MoveObjectsSimultaneouslyIntent

        def in_submission_order(**kwargs):
            return MoveObjectsSimultaneouslyIntent(**{**kwargs, "object_refs": tuple(reversed(kwargs["object_refs"]))})

        self.test_hand_top_pins_the_private_subset_and_current_incarnations()
        with patch("quorune.semantic_choices.fixed_top_order.MoveObjectsSimultaneouslyIntent", side_effect=in_submission_order):
            with self.assertRaises(AssertionError):
                self.test_hand_top_pins_the_private_subset_and_current_incarnations()


class FixedTopOrderCompilerTests(unittest.TestCase):
    def test_standalone_spell_and_activated_order_have_complete_executable_admission(self):
        from quorune.card_programs import compile_card_program,bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.compiler.program_generation import register_generated_programs
        from quorune.semantics import SemanticRegistry
        database=type('NoRulings',(),{'rulings':lambda self,record:()})();registry=load_default_capability_registry()
        for text,kind in (('Look at the top five cards of your library, then put them back in any order.','Sorcery'),('{G}, {T}: Look at the top two cards of your library, then put them back in any order.','Creature — Elf')):
            record=replace(query_record(text),type_line=kind)
            p=compile_card_program(database,record,trust_level='trusted',capability_registry=registry,capability_profile='commander_review');self.assertEqual('capability_closed',p.trust_closure['trust_basis']);self.assertTrue(bind_card_program_runtime(p,capability_registry=registry,profile='commander_review')['strict_capability_ready'])
            semantics=SemanticRegistry()
            register_generated_programs(database,semantics,[record],trust_level='provisional',capability_registry=registry,capability_profile='commander_review',promote_exact_effect_programs=True)
            promoted=semantics.programs_for_oracle(record.oracle_id)
            self.assertTrue(promoted)
            self.assertTrue(all(program.trust_level=='trusted' for program in promoted))
            admitted=compile_best_available_card_program(database,record,semantic_registry=semantics,capability_registry=registry,capability_profile='commander_review')
            self.assertEqual('capability_closed',admitted.trust_closure['trust_basis'])
            self.assertTrue(bind_card_program_runtime(admitted,capability_registry=registry,profile='commander_review')['strict_capability_ready'])

    def test_fixed_controller_order_composes_in_spell_event_optional_and_counter_results(self):
        registry=load_default_capability_registry()
        for text,kind in (('Look at the top five cards of your library, then put them back in any order.','Sorcery'),('When this creature enters, look at the top four cards of your library, then put them back in any order.','Creature — Bird'),('At the beginning of your upkeep, you may look at the top three cards of your library, then put them back in any order.','Enchantment'),('Counter target spell. Look at the top four cards of your library, then put them back in any order.','Instant'),('Look at the top three cards of your library, then put them back in any order. You may shuffle. Draw a card.','Sorcery')):
            ir=compile_oracle_card(replace(query_record(text),type_line=kind),capability_registry=registry);self.assertEqual('exact',ir.status,ir.material_residuals);self.assertIn(TOP_ORDER_CAPABILITY,{c for n in ir.faces[0].nodes for c in n.capability_dependencies})
        for text in ('Look at the top X cards of your library, then put them back in any order.','Look at the top four cards of target opponent\'s library, then put them back in any order.','Look at the top four cards of your library, then put them on the bottom in any order.'):
            self.assertNotEqual('exact',compile_oracle_card(replace(query_record(text),type_line='Sorcery'),capability_registry=registry).status)

    def test_verified_order_or_shuffle_owner_withdrawal_keeps_ordinary_draw(self):
        from copy import deepcopy
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index,discover_tests
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json');decl=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json');known=set(discover_tests(ROOT).values())
        for cap,text in ((TOP_ORDER_CAPABILITY,'Look at the top four cards of your library, then put them back in any order.'),(SHUFFLE_CAPABILITY,'You may shuffle.')):
            changed=deepcopy(raw);next(r for r in changed['capabilities'] if r['id']==cap).update(status='blocked',blockers=['library owner withdrawn']);registry=CapabilityRegistry(changed);index=build_index(registry_value=changed,declaration_source=decl,discovered_test_ids=known);registry.mark_evidence_verified(validate_capability_evidence_index(index,registry=registry))
            self.assertNotEqual('exact',compile_oracle_card(replace(query_record(text),type_line='Sorcery'),capability_registry=registry).status);self.assertEqual('exact',compile_oracle_card(replace(query_record('Draw a card.'),type_line='Sorcery'),capability_registry=registry).status)

    def test_omitted_top_order_producer_mutant_is_killed(self):
        for text in ('Look at the top four cards of your library, then put them back in any order.','Shuffle your library.'):
            def witness():self.assertEqual('exact',compile_oracle_card(replace(query_record(text),type_line='Sorcery'),capability_registry=load_default_capability_registry()).status)
            witness()
            with patch('quorune.compiler.fixed_top_order_templates.fixed_top_order_template',return_value=None),self.assertRaises(AssertionError):witness()


    def test_fixed_draw_and_hand_top_order_lower_and_bind_independently(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler.program_generation import register_generated_programs
        from quorune.library_order_model import HAND_TOP_ORDER_CAPABILITY, HAND_TOP_ORDER_OPERATION
        from quorune.semantics import SemanticRegistry

        registry = load_default_capability_registry()
        database = SimpleNamespace(rulings=lambda _record: ())
        text = "Draw three cards, then put two cards from your hand on top of your library in any order."
        record = replace(query_record(text), type_line="Instant")
        ir = compile_oracle_card(record, capability_registry=registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(["draw", HAND_TOP_ORDER_OPERATION], [effect["op"] for effect in node.effects])
        self.assertIn(HAND_TOP_ORDER_CAPABILITY, node.capability_dependencies)
        self.assertEqual(2, node.effects[1]["count"])
        for invalid in (
            text.replace("two cards", "X cards"), text.replace("two cards", "two card"),
            text.replace("on top of your library", "into target opponent's library"),
            text.replace("your hand", "an opponent's hand"),
        ):
            self.assertNotEqual("exact", compile_oracle_card(replace(record, oracle_text=invalid),
                capability_registry=registry).status)

        semantics = SemanticRegistry()
        options = dict(capability_registry=registry, capability_profile="commander_review")
        register_generated_programs(database, semantics, [record], **options, promote_exact_effect_programs=True)
        card_program = compile_best_available_card_program(database, record, semantic_registry=semantics, **options)
        self.assertTrue(bind_card_program_runtime(card_program, capability_registry=registry,
                                                 profile="commander_review")["strict_capability_ready"])
        program, = semantics.programs_for_oracle(record.oracle_id)
        dependencies = tuple(value for value in program.capability_dependencies if value != HAND_TOP_ORDER_CAPABILITY)
        withdrawn = replace(program, coverage=[], capability_dependencies=dependencies,
            capability_closure=registry.closure(dependencies, profile="commander_review").to_dict())
        bound = bind_semantic_program_runtime(withdrawn, capability_registry=registry, profile="commander_review")
        self.assertFalse(bound["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{HAND_TOP_ORDER_CAPABILITY}", bound["blockers"])


    def test_affected_hand_top_compiles_and_requires_its_own_capability(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler.program_generation import register_generated_programs
        from quorune.library_order_model import AFFECTED_HAND_TOP_CAPABILITY, HAND_TOP_APNAP_RESULT
        from quorune.semantics import SemanticRegistry

        registry = load_default_capability_registry()
        cases = (
            ("Target player chooses three cards from their hand and puts them on top of their library in any order.",
             "Sorcery", 3, "any"),
            ("When this creature enters, target opponent puts a card from their hand on top of their library.",
             "Creature", 1, "opponent"),
            ("When this creature dies, each player puts a card from their hand on top of their library.",
             "Creature", 1, None),
            ("Target opponent loses 3 life and puts a card from their hand on top of their library.",
             "Sorcery", 1, "opponent"),
        )
        for text, card_type, count, relation in cases:
            with self.subTest(text=text):
                record = replace(query_record(text), type_line=card_type)
                ir = compile_oracle_card(record, capability_registry=registry)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                result = node.effects[-1]
                self.assertEqual(("choose_cards_apnap", HAND_TOP_APNAP_RESULT, count, True),
                                 (result["op"], result["then"], result["count"], result["hidden"]))
                self.assertIn(AFFECTED_HAND_TOP_CAPABILITY, node.capability_dependencies)
                if relation is None:
                    self.assertIsNone(node.target_schema)
                    self.assertEqual("all", result["players"])
                else:
                    self.assertEqual(relation, node.target_schema["player_relation"])
                    self.assertEqual(["$target.0"], result["players"])
                if "loses" in text:
                    self.assertEqual(["lose_life", "choose_cards_apnap"], [effect["op"] for effect in node.effects])

        semantics = SemanticRegistry()
        record = replace(query_record(cases[0][0]), type_line="Sorcery")
        database = SimpleNamespace(rulings=lambda _record: ())
        register_generated_programs(database, semantics, [record], capability_registry=registry,
                                    capability_profile="commander_review", promote_exact_effect_programs=True)
        program, = semantics.programs_for_oracle(record.oracle_id)
        self.assertTrue(bind_semantic_program_runtime(program, capability_registry=registry,
                                                     profile="commander_review")["strict"])
        dependencies = tuple(cap for cap in program.capability_dependencies if cap != AFFECTED_HAND_TOP_CAPABILITY)
        withdrawn = replace(program, coverage=[], capability_dependencies=dependencies,
                            capability_closure=registry.closure(dependencies, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(withdrawn, capability_registry=registry, profile="commander_review")
        self.assertIn(f"capability:undeclared_runtime_dependency:{AFFECTED_HAND_TOP_CAPABILITY}", binding["blockers"])

    def test_affected_hand_top_rejects_other_zones_counts_and_open_actor_fields(self):
        from quorune.compiler.affected_player_discard_templates import fixed_affected_player_hand_top_effect_template
        from quorune.rules.affected_player_discard_capability_shapes import fixed_hand_top_apnap_payload_dependencies

        registry = load_default_capability_registry()
        text = "Target opponent puts a card from their hand on top of their library."
        for invalid in (
            text.replace("a card", "X cards"), text.replace("their hand", "your hand"),
            text.replace("their library", "your library"), text.replace("on top", "on the bottom"),
            text.replace("puts a card", "chooses two cards").replace("on top", "and puts it on top"),
            text[:-1] + " if they have three cards in hand.",
        ):
            with self.subTest(text=invalid):
                record = replace(query_record(invalid), type_line="Sorcery")
                self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=registry).status)
        effect, = fixed_affected_player_hand_top_effect_template(text)[1]
        for changed in ({"actor": "$target.0"}, {"hidden": False}, {"target": "$controller"},
                        {"count": True}, {"predicate": {}}, {"extra": 1}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                fixed_hand_top_apnap_payload_dependencies({**effect, **changed})

    def test_affected_hand_top_producer_omission_mutant_is_killed(self):
        registry = load_default_capability_registry()
        record = replace(query_record("Target opponent puts a card from their hand on top of their library."),
                         type_line="Sorcery")

        def witness():
            self.assertEqual("exact", compile_oracle_card(record, capability_registry=registry).status)

        witness()
        with patch("quorune.compiler.fixed_top_order_templates.fixed_affected_player_hand_top_effect_template",
                   return_value=None), self.assertRaises(AssertionError):
            witness()
