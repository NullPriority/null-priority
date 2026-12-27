"""Look/order pins a private permutation; it is not a Scry instruction."""
from quorune.rules.capabilities import read_capability_registry_document
from dataclasses import replace
from types import SimpleNamespace
import json,unittest
from unittest.mock import patch
from common import ROOT
import top_order_fixture
from quorune.record import authoritative_state_hash
from quorune.library_order_model import FixedTopLibraryOrderSpec, TOP_ORDER_CAPABILITY, SHUFFLE_CAPABILITY, fixed_shuffle_effect, validate_fixed_shuffle_effect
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
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json');decl=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json');known=set(discover_tests(ROOT).values())
        for cap,text in ((TOP_ORDER_CAPABILITY,'Look at the top four cards of your library, then put them back in any order.'),(SHUFFLE_CAPABILITY,'You may shuffle.')):
            changed=deepcopy(raw);next(r for r in changed['capabilities'] if r['id']==cap).update(status='blocked',blockers=['library owner withdrawn']);registry = build_verified_capability_registry(changed, declaration_source=decl, discovered_test_ids=known)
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


class AnnouncedTopOrderTests(top_order_fixture.TopOrderFixture, unittest.TestCase):
    """CR 107.3, 401.2, 401.4, 602.2, 608.2, 609.3, 701.24 and 707.10."""

    oracle_id = "517b702a-2c5c-40d7-825e-6c674019b298"
    viewers = ("pilot:B", "pilot:C", "pilot:D", "spectator")

    def _scene(self, *, size=5, mana=None, counter=False, public=False, trace_level="standard"):
        game = self.session(401602)
        game.state.config.trace_level = trace_level
        source = self.add(game.engine, "Soothsaying")
        for oid in tuple(game.state.players["A"].zones["library"]):
            game.engine.move_card(oid, "outside", log=False, semantic_events=False)
        for index in reversed(range(size)):
            card = self.add(game.engine, "Memnite" if index % 2 else "Grizzly Bears",
                            zone="library", ref=f"inspected-secret-{index}")
            card.known_to = list("ABCD") if public and index == 0 else []
            card.revealed_to = list(card.known_to)
        if counter:
            self.add(game.engine, "Stifle", seat="B", zone="hand")
            self.add(game.engine, "Island", seat="B")
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 20, "U": 2} if mana is None else mana)
        self.checkpoint(game)
        return game, source

    def _offer(self, game, source, *, shuffle=False):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        matches = [row for row in actions if row["id"].startswith("activate:" + source.ref + ":")
                   and ("x" in (row.get("choice_schema") or {})) != shuffle]
        self.assertEqual(1, len(matches), actions)
        return matches[0]

    def _activate(self, game, source, x=None):
        action = self._offer(game, source, shuffle=x is None)
        command = {"action_id": action["id"], "pay": "auto"}
        if x is not None:
            command["x"] = x
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        item = game.state.stack[-1]
        self.assertEqual("activated_ability", item.kind)
        self.assertFalse(item.targets)
        self.assertEqual(x, item.x_value)
        self.assertFalse(game.state.cards[source.object_id].tapped)
        return item

    def _reject(self, game, command, principal="pilot:A"):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act(principal, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def _look(self, game, refs, actor="A"):
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(["pilot:" + actor], game.pending_principals())
        decision = game.packet("pilot:" + actor, full=True)["decision"]
        self.assertEqual(refs, [card["id"] for card in decision["ctx"]["cards"]])
        self.assertEqual("top_to_bottom", decision["legal_actions"][0]["choice_schema"]["order"])
        return decision

    def _answer(self, game, order, actor="A"):
        result = game.act("pilot:" + actor, {"action_id": "choose", "cards": list(order)})
        self.assertTrue(result.ok, result.summary)

    def _programs(self, game, source):
        return {program.cost_schema["text"]: program for program in
                game.engine.semantics.programs_for_oracle(source.oracle_id, event="activate") if program.effects}

    def _private(self, game, refs):
        for principal in self.viewers:
            packet = game.packet(principal, full=True)
            if game.state.pending_decision.kind == "semantic.choice":
                self.assertIsNone(packet["decision"])
            data = json.dumps(packet)
            for secret in (*refs, "Memnite", "Grizzly Bears", "_looked_incarnations"):
                self.assertNotIn(secret, data, principal)

    def _shuffles(self, game):
        return game.state.players["A"].stats.get("shuffle_count", 0)

    def test_privateorder_printed_program_and_catalog(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.library_order_model import announced_top_order_effect

        game, source = self._scene()
        record = self.db.by_oracle_id(self.oracle_id)
        self.assertEqual(("{U}", "Enchantment"), (record.mana_cost, record.type_line))
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        face, = ir.faces
        shuffle, order = face.nodes
        self.assertEqual(("front:n1", "front:n2"), (shuffle.node_id, order.node_id))
        self.assertNotEqual(shuffle.span, order.span)
        self.assertEqual(record.oracle_text.splitlines(), [shuffle.text, order.text])
        self.assertEqual("fixed-controller-shuffle-v1", shuffle.template_id)
        self.assertEqual("announced-controller-top-order-v1", order.template_id)
        self.assertEqual((announced_top_order_effect(),), order.effects)
        self.assertEqual((fixed_shuffle_effect(),), shuffle.effects)
        programs = self._programs(game, source)
        self.assertEqual({"{3}{U}{U}", "{X}"}, set(programs))
        for node in face.nodes:
            self.assertTrue(node.lowerable and node.exact)
            self.assertEqual(("activate", "battlefield", None), (node.event, node.active_zone, node.target_schema))
            program = programs[node.cost["text"]]
            self.assertEqual("trusted", program.trust_level)
            binding = bind_semantic_program_runtime(program, capability_registry=self.registry,
                                                    profile="commander_review")
            self.assertTrue(binding["strict"], binding)

    def test_privateorder_reject_adjacent_wording(self):
        text = "Look at the top X cards of your library, then put them back in any order."
        for clause in (text, "{2}: " + text, "{X}: " + text.replace("your", "target player's"),
                       "{X}: " + text.replace("your", "an opponent's"),
                       "{X}: " + text.replace("back", "on the bottom"),
                       "{X}: " + text.replace("any order", "the same order"),
                       "{X}: " + text + " You may shuffle.", "{X}: " + text + " X can't be 0."):
            with self.subTest(clause=clause):
                record = replace(query_record(clause), type_line="Sorcery" if clause == text else "Enchantment")
                ir = compile_oracle_card(record, capability_registry=self.registry)
                self.assertNotIn("announced-controller-top-order-v1", [node.template_id for node in ir.faces[0].nodes])

    def test_privateorder_dependency_withdrawal(self):
        from quorune.activation_x import ANNOUNCED_ACTIVATION_X_CAPABILITY
        from quorune.library_order_model import ANNOUNCED_TOP_ORDER_CAPABILITY
        from quorune.query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY

        for dependency in (ANNOUNCED_TOP_ORDER_CAPABILITY, ANNOUNCED_ACTIVATION_X_CAPABILITY,
                           DECLARED_AMOUNT_CAPABILITY, TOP_ORDER_CAPABILITY, SHUFFLE_CAPABILITY):
            with self.subTest(dependency=dependency):
                if dependency in (TOP_ORDER_CAPABILITY, SHUFFLE_CAPABILITY):
                    # These owners are members of shared aggregates. Withhold
                    # trust without leaving dangling aggregate references.
                    self.assert_shared_capability_required(self.oracle_id, dependency)
                else:
                    self.assert_requires_capability(self.oracle_id, dependency)

    def test_privateorder_malformed_programs_and_mutants(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.library_order_shapes import announced_top_order_runtime_dependencies

        game, source = self._scene()
        program = self._programs(game, source)["{X}"]
        effect, = program.effects
        self.assertTrue(announced_top_order_runtime_dependencies(program))
        descriptor, = program.handlers
        bad_event = {"event": "resolve"}
        open_handler = {"handlers": [{**descriptor, "extra": "unbound"}]}
        with self.assertRaisesRegex(ValueError, "Runtime handler event must match"):
            replace(program, **bad_event)
        with self.assertRaisesRegex(ValueError, "activated ability catalog handler has unknown fields: extra"):
            replace(program, **open_handler)
        for changes in ({"active_zone": "hand"}, bad_event, {"cost_schema": None}, {"handlers": []},
                        open_handler,
                        {"handlers": [{**descriptor, "ability": {**descriptor["ability"],
                                                               "builtin_semantic_key": "foreign"}}]},
                        {"cost_schema": {**program.cost_schema, "announced_x_symbols": True}},
                        {"target_schema": {"count": 1}}, {"effects": []},
                        *({"effects": [{**effect, **update}]} for update in (
                            {"player": "$target.0"}, {"shuffle": True}, {"count": 2},
                            {"announced_top_order": True}, {"count": {**effect["count"], "coefficient": -1}},
                            {"count": {**effect["count"], "extra": False}}))):
            with self.subTest(changes=changes):
                # Exercise the runtime guard independently, including drift
                # in a program that passed construction before it was altered.
                mutant = replace(program)
                for field, value in changes.items():
                    setattr(mutant, field, value)
                with self.assertRaises(ValueError):
                    announced_top_order_runtime_dependencies(mutant)
                report = bind_semantic_program_runtime(mutant, capability_registry=self.registry,
                                                       profile="commander_review")
                self.assertFalse(report["strict"], report)
        with patch("quorune.compiler.fixed_top_order_templates.announced_top_order_template", return_value=None):
            record = replace(query_record(self.db.lookup("Soothsaying").oracle_text), type_line="Enchantment")
            self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=self.registry).status)

        from quorune.semantic_choices.model import SemanticChoiceContinuation

        game, source = self._scene(size=13)
        self._activate(game, source, 12)
        refs = self.top_refs(game, 12)
        self._look(game, refs)
        pending = SemanticChoiceContinuation.from_dict(game.state.pending_decision.continuation)
        handler = FIXED_TOP_ORDER_HANDLERS[0]
        item = game.state.stack[-1]
        instruction = {"op": "order_library_top", "player": "A", "announced_top_order": 1, "count": 12}
        context = game.engine._semantic_choice_context(item, "A", instruction)
        for forged in (10, 11, 13, True, None):
            with self.subTest(changed_count=forged), self.assertRaises(SemanticChoiceError):
                handler.prepare({**instruction, "count": forged}, context)
        for x in (None, True, 11):
            row = context.query.stack_object(item.ref)
            query = replace(context.query, stack_rows=(replace(row, x_value=x),))
            with self.subTest(changed_stack=x), self.assertRaises(SemanticChoiceError):
                handler.prepare(instruction, replace(context, query=query))
        chosen = refs[1:] + refs[:1]
        with self.assertRaises(SemanticChoiceError):
            handler.complete(pending, {"cards": chosen, "choice_schema": {"extra": {}}}, context.query)

        def witness():
            prepared = handler.prepare(instruction, context)
            look, = prepared.preparation_intents
            self.assertFalse(look.public)
            self.assertEqual(tuple(refs), look.refs_top_first)
            completed = handler.complete(pending, {"cards": chosen}, context.query)
            self.assertEqual(tuple(chosen), completed.intents[0].refs_top_first)

        witness()
        prepare = LibraryOrderingHandler.prepare
        complete = LibraryOrderingHandler.complete

        def public_look(owner, effect, context):
            prepared = prepare(owner, effect, context)
            look, = prepared.preparation_intents
            return replace(prepared, preparation_intents=(replace(look, public=True),))

        def reverse_order(owner, continuation, response, query):
            return complete(owner, continuation, {"cards": response["cards"][::-1]}, query)

        with patch.object(LibraryOrderingHandler, "prepare", public_look), self.assertRaises(AssertionError):
            witness()
        with patch.object(LibraryOrderingHandler, "complete", reverse_order), self.assertRaises(AssertionError):
            witness()

    def test_privateorder_sibling_regression(self):
        from quorune.rules.p2_sa_17 import WIRED_CARDS

        self.assertNotIn("Soothsaying", WIRED_CARDS)
        self.assertIn("Space Beleren", WIRED_CARDS)
        for name in ("Aven Fateshaper", "Index", "Gilt-Leaf Seer"):
            ir = compile_oracle_card(self.db.lookup(name), capability_registry=self.registry)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            self.assertTrue(any(node.template_id == "fixed-controller-top-order-v1" for node in ir.faces[0].nodes))

    def test_privateorder_announced_x_cost_and_modifiers(self):
        from quorune.activation_cost_modifiers import FixedActivationCostModifierSpec

        for adjustment in (-1, 0, 2):
            with self.subTest(adjustment=adjustment):
                modifiers = (FixedActivationCostModifierSpec(adjustment, subject_relation="any"),) if adjustment else ()
                with patch("quorune.rules.activation.pricing.current_activation_cost_modifiers", return_value=modifiers):
                    game, source = self._scene(mana={"C": 6})
                    offer = self._offer(game, source)
                    self.assertEqual(0, offer["choice_schema"]["x"]["minimum"])
                    self._activate(game, source, 3)
                    self.assertEqual(3 - adjustment, game.state.players["A"].mana_pool["C"])
                    self._look(game, self.top_refs(game, 3))

    def test_privateorder_reject_forged_announcements(self):
        from quorune.rules.activation.commit import commit_activation
        from quorune.rules.activation.model import ActivationProposalError, ActivationProposalRequest
        from quorune.rules.activation.proposal import build_activation_proposal

        game, source = self._scene(mana={"C": 3})
        offer = self._offer(game, source)
        command = {"action_id": offer["id"], "pay": "auto"}
        self._reject(game, command)
        for bad in (None, True, -1, 1.25, "2", 4):
            with self.subTest(x=bad):
                self._reject(game, {**command, "x": bad})
        self._reject(game, {**command, "x": 3}, "pilot:B")
        submission = {"source": source.ref, "ability": offer["id"].split(":")[-1], "pay": "auto", "x": 3}
        # An abandoned announcement has not paid for anything or created a stack item.
        announced = authoritative_state_hash(game.state)
        plan = build_activation_proposal(game.engine, ActivationProposalRequest.from_submission("A", submission),
                                         record_optimization=False)
        self.assertEqual(announced, authoritative_state_hash(game.state))
        for x in (2, 3):
            if x == 3:
                self._activate(game, source, 3)
            before = authoritative_state_hash(game.state)
            with self.assertRaises(ActivationProposalError):
                commit_activation(game.engine, plan, {**submission, "x": x})
            self.assertEqual(before, authoritative_state_hash(game.state))

    def test_privateorder_independent_stack_values(self):
        game, source = self._scene(mana={"C": 5})
        first = self._activate(game, source, 2)
        second = self._activate(game, source, 3)
        self.assertNotEqual(first.ref, second.ref)
        self.assertEqual([2, 3], [item.x_value for item in game.state.stack])
        order = self.top_refs(game, 3)
        self._look(game, order)
        self._answer(game, reversed(order))
        self._look(game, [order[2], order[1]])
        self._answer(game, order[1:])
        self.assertEqual(order[1:] + order[:1], self.top_refs(game, 3))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))

    def test_privateorder_copy_controller_and_source_loss(self):
        game, source = self._scene(mana={"C": 3})
        original = self._activate(game, source, 3)
        before = dict(game.state.players["B"].mana_pool)
        copy = game.engine._copy_stack_item(controller="B", target=original, targets=(), target_groups={},
                                            reason="Copy the announced activation")
        self.assertEqual(3, copy.x_value)
        self.assertEqual(before, game.state.players["B"].mana_pool)
        game.engine.move_card(source.object_id, "graveyard", reason="Remove the ability source")
        refs = [game.state.cards[i].ref for i in reversed(game.state.players["B"].zones["library"][-3:])]
        original_refs = self.top_refs(game, 3)
        self._look(game, refs, "B")
        self.assertNotIn(refs[0], json.dumps(game.packet("pilot:A", full=True)))
        self._answer(game, reversed(refs), "B")
        self._look(game, original_refs)
        self._answer(game, original_refs)
        self.assertEqual(refs, [game.state.cards[i].ref for i in game.state.players["B"].zones["library"][-3:]])
        self.assertEqual(original_refs, self.top_refs(game, 3))

    def test_privateorder_response_shuffle_and_counter(self):
        game, source = self._scene(mana={"C": 7, "U": 2}, counter=True)
        self._activate(game, source, 2)
        self._activate(game, source)
        self.resolve_top(game)
        current = self.top_refs(game, 2)
        self._look(game, current)
        self._answer(game, reversed(current))
        self.settle(game)
        previous = list(self.top_refs(game, 5))
        item = self._activate(game, source, 2)
        self.cast(game, "B", game.state.cards["fixture:stifle"], [item.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(previous, self.top_refs(game, 5))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual(1, sum(event.code == "library.reorder" for event in game.state.events))
        self.assertEqual(1, sum(event.code == "library.look" for event in game.state.events))
        self.replay(game, load=True)

    def test_privateorder_zero_empty_singleton_short_and_large(self):
        for size, x in ((5, 0), (0, 3), (1, 1), (2, 13), (14, 12)):
            with self.subTest(size=size, x=x):
                game, source = self._scene(size=size, mana={"C": x})
                original = self.top_refs(game, size) if size else []
                self._activate(game, source, x)
                expected = original[:x]
                if expected:
                    self._look(game, expected)
                    self._answer(game, reversed(expected))
                else:
                    self.assertIsNone(self.resolve(game))
                self.assertEqual(expected[::-1] + original[x:], self.top_refs(game, size) if size else [])
                self.assertFalse(game.state.players["A"].attempted_empty_draw)
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.assertFalse(any(event.code == "library.scry" for event in game.state.events))
                looks = [event for event in game.state.events if event.code == "library.look"]
                self.assertEqual(int(bool(expected)), len(looks))

    def test_privateorder_private_look_time_and_known_top(self):
        game, source = self._scene(public=True)
        refs = self.top_refs(game, 3)
        cards = [game.state.cards[i] for i in reversed(game.state.players["A"].zones["library"][-3:])]
        self._activate(game, source, 3)
        self.assertIn("B", cards[0].revealed_to)
        self.assertNotIn("A", cards[1].known_to)
        self._look(game, refs)
        self.assertIn("A", cards[1].known_to)
        self.assertNotIn("B", cards[1].known_to)
        self._answer(game, refs[1:] + refs[:1])
        for card in cards:
            live = game.state.cards[card.object_id]
            self.assertNotIn("B", live.known_to)
            self.assertNotIn("B", live.revealed_to)

    def test_privateorder_exact_permutations_and_suffix(self):
        from itertools import permutations

        for perm in permutations(range(3)):
            with self.subTest(perm=perm):
                game, source = self._scene()
                before = self.top_refs(game, 5)
                original = self._shuffles(game)
                self._activate(game, source, 3)
                self._look(game, before[:3])
                order = [before[i] for i in perm]
                self._answer(game, order)
                self.assertEqual(order + before[3:], self.top_refs(game, 5))
                self.assertEqual(5, len(game.state.players["A"].zones["library"]))
                self.assertEqual(original, self._shuffles(game))

    def test_privateorder_invalid_order_and_principal(self):
        game, source = self._scene()
        self._activate(game, source, 3)
        refs = self.top_refs(game, 3)
        self._look(game, refs)
        answer = {"action_id": "choose", "cards": refs}
        for principal in self.viewers:
            self._reject(game, answer, principal)
        for invalid in (refs[:-1], [refs[0]] * 3, refs[:2] + ["foreign"], self.top_refs(game, 4)[1:]):
            self._reject(game, {**answer, "cards": invalid})
        self._reject(game, {**answer, "bottom": [refs[0]]})
        self._answer(game, refs)
        self._reject(game, answer)

    def test_privateorder_stale_prefix_and_incarnation(self):
        game, source = self._scene()
        self._activate(game, source, 3)
        refs = self.top_refs(game, 3)
        self._look(game, refs)
        command = {"action_id": "choose", "cards": refs}
        library = game.state.players["A"].zones["library"]
        library[-1], library[-2] = library[-2], library[-1]
        self._reject(game, command)
        library = game.state.players["A"].zones["library"]
        library[-1], library[-2] = library[-2], library[-1]
        game.engine.move_card(library[-1], "hand", log=False, semantic_events=False)
        game.engine.move_card(game.state.players["A"].zones["hand"][-1], "library", position="top",
                              log=False, semantic_events=False)
        self.assertEqual(refs, self.top_refs(game, 3))
        self._reject(game, command)

    def test_privateorder_continuation_tampering(self):
        from copy import deepcopy

        game, source = self._scene(size=2)
        self._activate(game, source, 5)
        refs = self.top_refs(game, 2)
        self._look(game, refs)
        original = deepcopy(game.state.pending_decision.continuation["effect"])
        for update in ({"count": 6}, {"count": True}, {"player": "B"}, {"_choice_actor": "B"},
                       {"_stack_label": "forged"}, {"_looked_refs": refs[::-1]}, {"extra": {"cards": refs}},
                       {"announced_top_order": True},
                       {"_looked_incarnations": [{**row, "extra": "foreign"} for row in original["_looked_incarnations"]]}):
            with self.subTest(update=update):
                game.state.pending_decision.continuation["effect"] = {**original, **update}
                self._reject(game, {"action_id": "choose", "cards": refs})
        game.state.pending_decision.continuation["effect"] = {
            key: value for key, value in original.items() if key != "announced_top_order"
        }
        self._reject(game, {"action_id": "choose", "cards": refs})
        game.state.pending_decision.continuation["effect"] = original
        self._answer(game, refs)

    def test_privateorder_principal_views_and_pending_recovery(self):
        game, source = self._scene()
        refs = self.top_refs(game, 3)
        self._activate(game, source, 3)
        self._private(game, refs)
        decision = self._look(game, refs)
        self.assertEqual(["Grizzly Bears", "Memnite", "Grizzly Bears"],
                         [row["name"] for row in decision["ctx"]["cards"]])
        self._private(game, refs)
        self.assertTrue(decision["cap"])
        for viewer in self.viewers:
            self.assertNotIn(str(decision["cap"]), json.dumps(game.packet(viewer, full=True)))
        restored = self.replay(game, load=True)
        recovered = self._look(restored, refs)
        self.assertNotEqual(decision["cap"], recovered["cap"])
        self.assertEqual(decision["ctx"]["cards"], recovered["ctx"]["cards"])
        self._private(restored, refs)
        self._answer(restored, reversed(refs))
        self.settle(restored)
        self._private(restored, refs)
        self.assertEqual(refs[::-1], self.top_refs(restored, 3))
        reorder, = (event for event in restored.state.events if event.code == "library.reorder")
        self.assertEqual({"A", "analyst"}, set(reorder.visibility))
        self._private(self.replay(restored, load=True), refs)

    def test_privateorder_shuffle_cost_and_events(self):
        import random

        game, source = self._scene(mana={"C": 3, "U": 2})
        action = self._offer(game, source, shuffle=True)
        command = {"action_id": action["id"], "pay": "auto"}
        self._reject(game, command, "pilot:B")
        for forged in (1, 0, None, True):
            with self.subTest(shuffle_x=forged):
                self._reject(game, {**command, "x": forged})
        for mana in ({"C": 5}, {"C": 3, "U": 1}, {}):
            other, _ = self._scene(mana=mana)
            self._reject(other, command)
        initial = list(game.state.players["A"].zones["library"])
        opponents = {seat: list(game.state.players[seat].zones["library"]) for seat in "BCD"}
        number = self._shuffles(game)
        self._activate(game, source)
        self.assertEqual(initial, game.state.players["A"].zones["library"])
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self._reject(game, command)
        self.assertIsNone(self.resolve(game))
        random.Random(f"{game.state.config.seed}|A|shuffle|{number + 1}").shuffle(initial)
        self.assertEqual(initial, game.state.players["A"].zones["library"])
        self.assertEqual(number + 1, self._shuffles(game))
        self.assertEqual(opponents, {seat: game.state.players[seat].zones["library"] for seat in "BCD"})
        self.assertFalse(any(event.code in {"library.reorder", "library.look"} for event in game.state.events))

    def test_privateorder_shuffle_zero_singleton_and_visibility(self):
        for size in (0, 1, 4):
            with self.subTest(size=size):
                game, source = self._scene(size=size, public=True)
                start = len(game.state.events)
                self._activate(game, source)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1, sum(e.code == "library.shuffle" for e in game.state.events[start:]))
                self.assertEqual(size, len(game.state.players["A"].zones["library"]))
                if size > 1:
                    for oid in game.state.players["A"].zones["library"]:
                        self.assertFalse(game.state.cards[oid].revealed_to)
                        self.assertFalse(game.state.cards[oid].known_to)

    def _abort_after(self, game, owner, method, command):
        from quorune.errors import GameRuleError

        original = getattr(owner, method)
        completed = []

        def abort(*args, **kwargs):
            original(*args, **kwargs)
            completed.append(True)
            raise GameRuleError("Abort after committed private-order step")

        before = game.state.to_dict()
        with patch.object(owner, method, abort):
            self._reject(game, command, game.pending_principals()[0])
        self.assertEqual([True], completed)
        self.assertEqual(before, game.state.to_dict())

    def test_privateorder_payment_and_resolution_rollback(self):
        from quorune.rules.activation import payment_commit
        from quorune.semantic_choices.zone_intent_host import ZoneIntentMixin
        from quorune.zone_transitions import ZoneTransitionOwner

        game, source = self._scene()
        command = {"action_id": self._offer(game, source)["id"], "pay": "auto", "x": 3}
        self._abort_after(game, payment_commit, "commit_activation_payments", command)
        self._activate(game, source, 3)
        self._activate(game, source)
        for _ in range(3):
            result = game.act(game.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self._abort_after(game, ZoneTransitionOwner, "shuffle_library", {"action_id": "pass"})
        self.resolve_top(game)
        refs = self.top_refs(game, 3)
        self._look(game, refs)
        self._abort_after(game, ZoneIntentMixin, "reorder_library_top_intent",
                          {"action_id": "choose", "cards": refs[::-1]})
        self._look(game, refs)
        self._answer(game, refs[::-1])
        self.assertEqual(refs[::-1], self.top_refs(game, 3))

    def _assert_replay_fields(self, expected, actual, path):
        """Compare complete JSON projections with a useful first differing path."""
        self.assertIs(type(actual), type(expected), path)
        if isinstance(expected, dict):
            self.assertEqual(set(expected), set(actual), path)
            for key in expected:
                self._assert_replay_fields(expected[key], actual[key], f"{path}.{key}")
        elif isinstance(expected, list):
            self.assertEqual(len(expected), len(actual), path)
            for index, (left, right) in enumerate(zip(expected, actual, strict=True)):
                self._assert_replay_fields(left, right, f"{path}[{index}]")
        else:
            self.assertEqual(expected, actual, path)

    def _replay_packet(self, game, principal):
        # Events and definitions are cursor-relative even with a full snapshot.
        packet = game.packet(principal, full=True, cursor_key="replay-check:" + principal)
        if packet.get("decision"):
            self.assertTrue(packet["decision"].pop("cap"))  # reissued on load
        return json.loads(json.dumps(packet, allow_nan=False))

    def test_privateorder_private_replay_and_rng(self):
        from contextlib import nullcontext
        from quorune.record import event_for_trace, event_from_record

        for level in ("standard", "debug"):
            with self.subTest(trace=level):
                game, source = self._scene(trace_level=level)
                self._activate(game, source)
                self.assertIsNone(self.resolve(game))
                refs = self.top_refs(game, 3)
                self._activate(game, source, 3)
                self._look(game, refs)
                self._answer(game, refs[::-1])
                self.settle(game)
                restored = self.replay(game, load=True)
                self.assertEqual(level, restored.state.config.trace_level)
                self.assertEqual(self.top_refs(game, 5), self.top_refs(restored, 5))
                self.assertEqual(self._shuffles(game), self._shuffles(restored))
                self._private(game, refs)
                self._private(restored, refs)

                # Debug retains the live journal verbatim. Standard deliberately
                # omits bookkeeping and some summaries. Derive its expected
                # projection from the original events, never the loaded record.
                expected = game.state.events
                projection = nullcontext()
                if level == "standard":
                    expected = [event_from_record(row) for event in game.state.events
                                if (row := event_for_trace(event, level)) is not None]
                    projection = patch.object(game.state, "events", expected)
                self.assertEqual(len(expected), len(restored.state.events))
                for original, saved in zip(expected, restored.state.events, strict=True):
                    self.assertEqual(original.to_dict(), saved.to_dict(), f"{level} event {original.event_id}")

                with projection:
                    for principal in ("pilot:A", *self.viewers):
                        self._assert_replay_fields(self._replay_packet(game, principal),
                                                   self._replay_packet(restored, principal),
                                                   f"{level}.{principal}")
