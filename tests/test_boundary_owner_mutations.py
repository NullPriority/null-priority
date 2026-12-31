"""Owner-specific negative controls. Every mutation restores and reruns its positive control."""
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch


class BoundaryMutationTests(unittest.TestCase):
    def _check(self, owner, attr, change, observe, expected, altered):
        real = getattr(owner, attr)
        calls = []
        def mutant(*args, **kwargs):
            value = change(real, *args, **kwargs)
            calls.append(1)
            return value

        before = observe()
        self.assertEqual(before, expected)
        self.assertNotEqual(expected, altered)
        with patch.object(owner, attr, mutant):
            actual = observe()
            self.assertTrue(calls, "mutation was not reached")
            if actual == expected:
                self.survived = True
                self.fail("mutant survived")
            self.assertEqual(actual, altered, "unexpected mutation result")
        self.assertIs(getattr(owner, attr), real)
        after = observe()
        self.assertEqual(after, expected)
        self.kill = dict(target=owner.__name__ + "." + attr, calls=len(calls),
                         baseline=before, mutated=actual, restored=after)

    def test_upkeep_choice_cannot_lose_main_phase(self):
        from quorune import turn_skip_model as model
        from quorune.compiler.scheduled_turn_skip_templates import opponent_upkeep_skip_result
        from quorune.rules.condition_schema_common import opponent_step_condition
        body = ("that player chooses draw step, main phase, or combat phase. "
                "The player skips each instance of the chosen step or phase this turn.")
        binding = NS(body=body, event=NS(value="step.begin"), active_zone="battlefield",
                     variant="each_opponent_upkeep", public_state_condition=None,
                     event_condition=opponent_step_condition("upkeep"))
        # Load the independent admission owner before mutating the compiler input.
        from quorune.rules import scheduled_turn_skip_shapes as shapes
        original = model.upkeep_skip_choice
        self.assertIs(shapes.upkeep_skip_choice, original)

        def observe():
            result, _ = opponent_upkeep_skip_result(binding, body)
            self.assertIs(shapes.upkeep_skip_choice, original)
            deps = shapes.scheduled_turn_skip_node_capabilities(
                effects=result[1], target_schema=result[2], mechanic_ids=result[3],
            )
            return [[v["id"] for v in result[1][0]["options"]], model.UPKEEP_SKIP_CAPABILITY in deps, bool(deps)]
        def drop(real):
            payload = real()
            del payload["options"][1]
            return payload
        self._check(model, "upkeep_skip_choice", drop, observe,
                    [["draw", "main", "combat"], True, True], [["draw", "combat"], False, False])

    def test_entrant_observer_cannot_switch_to_controller(self):
        from quorune.rules import attack_trigger_copy as model
        program = NS(event=model.ENTRY_EVENT, active_zone="battlefield", target_schema=None,
                     cost_schema=None, handlers=(), trigger_limit=None, effects=model.entry_effects(),
                     event_condition=model.entry_condition())
        self.assertEqual(program.event_condition["op"], "ne")
        def observe():
            try:
                return list(model.program_dependencies(program))
            except ValueError as err:
                self.assertEqual(str(err), "Entry copying requires the opposing entrant's own occurrence and optional copy")
                return "wrong controller"
        self._check(model, "entry_condition", lambda real: dict(real(), op="eq"),
                    observe, list(model.ENTRY_DEPENDENCIES), "wrong controller")

    def test_opposing_draw_cannot_stand_without_private_reader(self):
        from quorune.compiler import draw_exile_play_templates as model
        producer = NS(kind="replacement_effect", active_zone="battlefield", text=(
            "If a player would draw a card, that player exiles the top card of one of their opponents' "
            "libraries face down instead."))
        reader = NS(kind="static_ability", active_zone="battlefield", text=(
            "Each player may look at cards they exiled with this enchantment, and they may play lands "
            "and cast spells from among those cards."))
        def observe():
            return [model.opposing_draw_pair((producer, reader)), model.opposing_draw_pair((producer,))]
        self._check(model,"opposing_draw_pair",lambda real,nodes: len(nodes)==1 or real(nodes),
                    observe,[True,False],[True,True])
        predicate_control = self.kill

        from quorune.compiler import linked_exile_play_templates as lowerer
        from quorune.compiler.ir_model import OracleNode, SourceSpan
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.rules.linked_exile_play import OPPOSING_DRAW_PAIR

        registry = getattr(self, "registry", None)
        if registry is None:
            registry = load_default_capability_registry()
        # The compiler imports this predicate by value. Patch its own lookup
        # site and keep the source predicate unmodified for a negative control.
        self.assertIs(lowerer.opposing_draw_pair, model.opposing_draw_pair)
        altered_text = reader.text.replace("look at", "reveal")
        self.assertNotEqual(reader.text, altered_text)

        def lower(text):
            items = []
            for index, (kind, line, start) in enumerate((
                (producer.kind, producer.text, 0),
                (reader.kind, text, len(producer.text) + 1),
            ), 1):
                items.append(OracleNode(
                    node_id=f"front:n{index}", kind=kind, text=line,
                    span=SourceSpan(start, start + len(line), index),
                    active_zone="battlefield", event="unresolved", lowerable=False, exact=False,
                ))
            self.assertEqual(text == reader.text, model.opposing_draw_pair(items))
            residuals = []
            left, right = lowerer._lower_draw_exile_pair(
                items, residuals, source_name="Shared Fate", face_id="front",
                oracle_id="e23bf5fe-e494-473e-8502-606106ee1820",
                capability_registry=registry, capability_profile="commander_review",
            )
            self.assertEqual([], residuals)
            if not left.handlers and not right.handlers:
                self.assertEqual([left, right], items)
                self.assertFalse(any(n.exact or n.lowerable for n in (left, right)))
                return "denied"
            self.assertTrue(all(n.exact and n.lowerable for n in (left, right)))
            self.assertEqual(("opponent-draw-private-exile-v1", "linked-private-exiler-play-v1"),
                             (left.template_id, right.template_id))
            writer, = left.handlers
            permission, = right.handlers
            self.assertEqual("replacement.draw.result.opponent_top_face_down_linked_play.v1",
                             writer["handler_id"])
            self.assertEqual("action.permission.linked-exile-play.v1", permission["handler_id"])
            self.assertEqual(OPPOSING_DRAW_PAIR, writer["modification"]["ability_pair"])
            self.assertEqual(OPPOSING_DRAW_PAIR, permission["ability_pair"])
            self.assertIs(True, permission["private_exiler"])
            return "paired"

        def observe_compiler():
            return [lower(reader.text), lower(altered_text)]

        def omit_reader_guard(real, nodes):
            return real(nodes) or (len(nodes) == 2 and nodes[0].text == producer.text
                                    and nodes[1].text == altered_text)

        self._check(lowerer, "opposing_draw_pair", omit_reader_guard, observe_compiler,
                    ["paired", "denied"], ["paired", "paired"])
        self.kill["predicate_control"] = predicate_control

    def test_desert_copy_cannot_bypass_tap_price(self):
        from quorune import activation_x as model
        from quorune.activation_cost_choice import CostChoice
        from quorune.object_predicate import ObjectQuerySpec
        from quorune.replacement.immutable import FrozenMap
        from quorune.compiler.graveyard_exile_token_templates import DESERT_COPY_BODY, announced_desert_copy_template
        predicate = ObjectQuerySpec(zones=("battlefield",),controller="$actor",known_to_actor=True,subtypes_all=("desert",))
        choice = CostChoice(kind="sacrifice_one",predicate=FrozenMap(predicate.to_dict()))
        def check(tap):
            ability=NS(cost_text=model.DESERT_COPY_COST, announced_x_symbols=1, announced_x_minimum=0,
                       choices=(choice,), zones=("battlefield",), sorcery_speed=True, tap_source=tap,
                       sacrifice_source=False, activation_conditions=(), activation_limit=None, mana_cost_options=(), mana_ability=False)
            try:
                return announced_desert_copy_template(ability,DESERT_COPY_BODY)[0]
            except ValueError as err:
                self.assertIn("requires a tap, X plus two",str(err))
                return "denied"
        def observe():
            return [check(True),check(False)]
        label="announced-graveyard-zombie-copy-v1"
        self._check(model,"validate_desert_copy_cost",lambda real,a: real(a) if a.tap_source else None,
                    observe,[label,"denied"],[label,label])

    def test_linked_payment_cannot_change_entry_event(self):
        from quorune.rules import entry_pay_life_counters as model
        program=NS(handlers=[model.linked_entry_handler()],effects=[],target_schema=None,event_condition=None,
                   trigger_limit=None, active_zone="all",event="zone.change",cost_schema=None)
        self.assertEqual(program.handlers[0]["event"],"zone.change")
        def observe():
            try:
                return list(model.linked_program_dependencies(program))
            except ValueError as err:
                self.assertIn("Linked life requires a single as-entry payment", str(err))
                return "wrong entry"
        self._check(model,"linked_entry_handler",lambda real:dict(real(),event="step.begin"),
                    observe,list(model.LINKED_DEPENDENCIES),"wrong entry")

    def test_demonstrate_requires_a_closed_grant_descriptor(self):
        from quorune.rules import demonstrate as model
        from quorune.ability_fragments import GrantedTriggeredAbilitySpec
        klass = model.BattlefieldDemonstrateGrantSpec
        original = klass(GrantedTriggeredAbilitySpec("front:n2:granted","source:front:n2:granted","spell.cast","Demonstrate"))
        def observe():
            descriptor=original.to_dict()
            try:
                return klass.from_dict(descriptor)==original
            except ValueError as err:
                self.assertEqual(str(err),"Demonstrate grant fields are closed")
                return False
        self._check(klass,"to_dict",lambda real,obj:dict(real(obj),optional=True),observe,True,False)

    def test_life_distribution_cannot_include_source(self):
        from quorune.rules import source_counter_distribution as model
        from quorune.compiler.counter_movement_templates import life_gained_counter_trigger_result
        from quorune.rules.life_gained_target_reanimation import end_step_life_gained_condition
        body = "distribute up to that many +1/+1 counters among any number of other target creatures."
        binding=NS(body=body,event=NS(value="step.begin"),active_zone="battlefield",variant="each end step",
                   event_condition=end_step_life_gained_condition(each=True))
        original_schema = model.life_gained_counter_schema

        def observe():
            _, effects, schema, mechanics = life_gained_counter_trigger_result(binding, body)
            # The validator reconstructs the reference schema. Keep its oracle
            # independent of the factory that emitted the mutated payload.
            with patch.object(model, "life_gained_counter_schema", original_schema):
                deps = model.life_gained_counter_node_capabilities(effects, schema, mechanics)
            return [schema["groups"][0]["exclude_source_incarnation"],
                    model.LIFE_GAINED_COUNTER_CAPABILITY in deps, bool(deps)]
        def allow_source(real):
            schema=real()
            schema["groups"][0]["exclude_source_incarnation"]=False
            return schema
        self._check(model,"life_gained_counter_schema",allow_source,observe,[True,True,True],[False,False,False])

    def test_optional_life_cannot_drop_turn_limit(self):
        from quorune.rules import cast_spell_color_counters as model
        program=NS(event="spell.cast",active_zone="battlefield",handlers=(),requires_arbiter=False,
                   cost_schema=None,target_schema=None,coverage=(model.CURRENT_ABILITY_FRAGMENT_COVERAGE,),
                   trigger_limit=model.life_limit(),event_condition=model.life_condition(),effects=(model.life_effect(),))
        self.assertTrue(program.trigger_limit)
        self._check(model,"life_limit",lambda real:{},lambda:model.is_cast_color_life_program(program),True,False)


    def test_combat_share_wrong_choice_grant_is_denied(self):
        from quorune.compiler import combat_keyword_share_templates as compiler
        from quorune.rules import combat_keyword_share as rules

        body = ("Choose first strike, vigilance, or lifelink. "
                "Creatures you control gain that ability until end of turn.")
        binding = NS(body=body, event=NS(value="step.begin"), active_zone="battlefield",
                     variant="each combat", event_condition=rules.CONDITION)

        def substitute(real, branches):
            value = real(branches)
            value["then_by_choice"]["Vigilance"] = value["then_by_choice"]["Lifelink"]
            return value

        def observe():
            template, effects, schema, mechanics = compiler.combat_keyword_share_template(binding, body)
            self.assertEqual(rules.CHOICE_TEMPLATE, template)
            self.assertEqual(["First Strike", "Vigilance", "Lifelink"], [o["id"] for o in effects[0]["options"]])
            grant, = effects[0]["then_by_choice"]["Vigilance"]
            deps = rules.combat_keyword_share_result_dependencies(
                effects=effects, target_schema=schema, mechanic_ids=mechanics,
            )
            return [list(grant["keywords"]), rules.CHOICE_CAPABILITY in deps, bool(deps)]

        self._check(compiler, "combat_keyword_choice", substitute, observe,
                    [["Vigilance"], True, True], [["Lifelink"], False, False])

    def test_library_assimilation_wrong_trigger_is_denied(self):
        from quorune.compiler import borg_assimilation as compiler
        from quorune.compiler.ir_model import SourceSpan
        from quorune.rules import borg_assimilation as rules
        from quorune.rules.capabilities import load_default_capability_registry

        registry = getattr(self, "registry", None)
        if registry is None:
            registry = load_default_capability_registry()
        oid = "b03d6bc2-d9f1-4d03-b1b3-77993bec6547"
        span = SourceSpan(start=42, end=409, line=2)
        self.assertIs(compiler.condition, rules.condition)

        def observe():
            residuals = []
            node = compiler.node(
                node_id="front:n2", line=compiler._LIBRARY_MATERIAL, material_line=compiler._LIBRARY_MATERIAL,
                span=span, oracle_id=oid, face_id="front", capability_registry=registry,
                capability_profile="commander_review", residuals=residuals,
            )
            self.assertTrue(node.exact and node.lowerable)
            self.assertEqual([], residuals)
            self.assertEqual("$target", node.effects[0]["supplier"])
            program = NS(oracle_id=oid, ability_id="trigger:front:n2", event=node.event,
                         event_condition=node.event_condition, active_zone=node.active_zone,
                         effects=node.effects, target_schema=node.target_schema, handlers=node.handlers,
                         trigger_limit=node.trigger_limit, cost_schema=node.cost, coverage=node.runtime_coverage,
                         capability_dependencies=node.capability_dependencies,
                         provenance={"template_id": node.template_id, "face_id": "front",
                                     "source_span": {"start": 42, "end": 409, "line": 2}})
            try:
                return rules.LIBRARY_CAPABILITY in rules.runtime_dependencies(program)
            except ValueError as error:
                self.assertEqual("Library assimilation needs one opponent on its own entry or attack", str(error))
                return False

        self._check(compiler, "condition", lambda real: {"field": "step", "op": "eq", "value": "upkeep"},
                    observe, True, False)

    def test_discard_types_public_draw_is_denied(self):
        from quorune.compiler import discard_result_templates as compiler
        from quorune.rules import discard_result_shapes as rules

        text = ("Draw X cards, then discard X cards. Create a 1/1 white Spirit creature token "
                "with flying for each card type among cards discarded this way.")

        def expose(real):
            draw, discard = real()
            return dict(draw, private=False), discard

        def observe():
            template, effects, schema, mechanics = compiler.discard_types_template(text)
            self.assertEqual("announced-draw-discard-distinct-types-v1", template)
            self.assertEqual(effects[0]["count"], effects[1]["count"])
            deps = rules.discard_result_node_capabilities(
                effects=effects, target_schema=schema, mechanic_ids=mechanics,
            )
            return [effects[0]["private"], rules.DISCARD_TYPES_CAPABILITY in deps, bool(deps)]

        self._check(compiler, "discard_types_effects", expose, observe,
                    [True, True, True], [False, False, False])

    def test_graveyard_assimilation_batch_preserves_borg_subtypes(self):
        from quorune.rules import borg_entry_setting as owner

        def observe():
            cards = tuple(NS(object_id=ref, logical_object_id=ref + ":1", zone="battlefield",
                             zone_change_counter=1, zone_timestamp=4) for ref in ("a", "b"))
            state = NS(timestamp_sequence=4, cards={c.object_id: c for c in cards}, continuous_effects=[])

            def advance():
                state.timestamp_sequence += 1
                return state.timestamp_sequence

            owner.commit_graveyard_entries(
                NS(state=state, _next_zone_timestamp=advance), NS(stack_ref="stack:1"), cards,
            )
            self.assertEqual(5, state.timestamp_sequence)
            self.assertEqual(2, len(state.continuous_effects))
            journal = []
            for card, effect in zip(cards, state.continuous_effects, strict=True):
                self.assertEqual(5, effect.timestamp)
                target, = effect.locked_objects
                self.assertEqual((card.object_id, card.logical_object_id), (target.object_id, target.logical_object_id))
                self.assertEqual("add_types", effect.operations[0].op)
                self.assertEqual(("Artifact", "Creature"), tuple(effect.operations[0].value))
                journal.append([list(op.value) for op in effect.operations if op.op == "set_creature_subtypes"])
            return journal

        self._check(owner, "borg_type_operations", lambda real: real()[:1], observe,
                    [[["borg"]], [["borg"]]], [[], []])
