"""Native state transitions use the ordinary stack and mandatory source owner."""
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
from dataclasses import replace
import json,tempfile,unittest
from pathlib import Path
from common import ROOT
from test_qualified_zone_event_queries import query_record
import inherited_composition_fixture as actions
import state_trigger_fixture as fixtures
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

class StateTriggerCompilerTests(unittest.TestCase):
    def test_public_state_source_sacrifice_compiles_with_exact_condition_and_owner(self):
        registry=load_default_capability_registry()
        for text in ('When you control no other creatures, sacrifice this creature.','When you control a Dwarf, sacrifice this creature.','When you control no snow lands, sacrifice this creature.','When you control a creature with toughness 2 or less, sacrifice this creature.'):
            ir=compile_oracle_card(query_record(text),capability_registry=registry);self.assertEqual('exact',ir.status,ir.material_residuals);node=ir.faces[0].nodes[0];self.assertEqual('state.condition',node.event);self.assertIn('trigger.state.fixed_public_condition',node.capability_dependencies);self.assertIsNone(node.effects[0]['payment'])
        for text in ('When you control no permanents of the chosen color, sacrifice this creature.','When you control no Islands, sacrifice another creature.','When you control no Islands, sacrifice this creature. Draw a card.'):
            self.assertNotEqual('exact',compile_oracle_card(query_record(text),capability_registry=registry).status)

    def test_verified_state_or_sacrifice_owner_withdrawal_keeps_unrelated_draw(self):
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json');decl=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json');known=set(discover_tests(ROOT).values())
        for cap in ('trigger.state.fixed_public_condition','trigger.source.fixed_maintenance','zone.change.destination_replacement'):
            changed=deepcopy(raw);next(r for r in changed['capabilities'] if r['id']==cap).update(status='blocked',blockers=['state trigger owner withdrawn']);registry = build_verified_capability_registry(changed, declaration_source=decl, discovered_test_ids=known)
            self.assertNotEqual('exact',compile_oracle_card(query_record('When you control no artifacts, sacrifice this creature.'),capability_registry=registry).status)
            self.assertEqual('exact',compile_oracle_card(replace(query_record('Draw a card.'),type_line='Sorcery'),capability_registry=registry).status)

    def test_omitted_state_lowerer_mutant_is_killed(self):
        from unittest.mock import patch
        def witness():self.assertEqual('exact',compile_oracle_card(query_record('When you control no artifacts, sacrifice this creature.'),capability_registry=load_default_capability_registry()).status)
        witness()
        with patch('quorune.compiler.state_trigger_nodes.public_state_trigger_node',return_value=None),self.assertRaises(AssertionError):witness()

    def test_latent_enchantment_state_triggers_compile_with_exact_animation_effect(self):
        from quorune.resolution_characteristic_model import (
            INDEFINITE_SOURCE_ANIMATION_CAPABILITY,
            INDEFINITE_SOURCE_ANIMATION_VERSION,
        )
        from quorune.state_trigger_model import (
            ANY_PLAYER_EMPTY_HAND_VERSION,
            OPPONENT_CREATURE_POWER_VERSION,
            PublicStateTriggerSpec,
        )

        registry = load_default_capability_registry()
        cases = (
            (
                "When an opponent controls a creature with power 4 or greater, "
                "if this permanent is an enchantment, it becomes a 4/4 Beast creature.",
                OPPONENT_CREATURE_POWER_VERSION,
                "opponent-creature-power-state-animation-v1",
                ("Beast",),
            ),
            (
                "When a player has no cards in hand, "
                "if this permanent is an enchantment, it becomes a 4/4 Crocodile creature.",
                ANY_PLAYER_EMPTY_HAND_VERSION,
                "empty-hand-state-animation-v1",
                ("Crocodile",),
            ),
        )
        for text, expected_version, expected_template, expected_subtype in cases:
            with self.subTest(template=expected_template):
                record = replace(query_record(text), type_line="Enchantment")
                ir = compile_oracle_card(record, capability_registry=registry)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual("state.condition", node.event)
                self.assertEqual(expected_template, node.template_id)
                self.assertIn("trigger.state.fixed_public_condition", node.capability_dependencies)
                self.assertIn(INDEFINITE_SOURCE_ANIMATION_CAPABILITY, node.capability_dependencies)
                spec = PublicStateTriggerSpec.from_condition(node.event_condition)
                self.assertEqual(expected_version, spec.schema_version)
                if expected_version == OPPONENT_CREATURE_POWER_VERSION:
                    self.assertIsNone(spec.condition)
                    self.assertEqual(4, spec.opponent_power_at_least)
                else:
                    self.assertIsNotNone(spec.condition)
                    self.assertIsNone(spec.opponent_power_at_least)
                effect, = node.effects
                self.assertEqual(INDEFINITE_SOURCE_ANIMATION_VERSION, effect["schema_version"])
                self.assertEqual("$source.zone_object", effect["card"])
                self.assertEqual(
                    list(expected_subtype),
                    effect["characteristics"]["settings"]["creature_subtypes"],
                )

                # Non-enchantment source must NOT compile this latent enchantment state trigger.
                wrong_type = replace(record, type_line="Creature — Beast")
                self.assertNotEqual("exact", compile_oracle_card(wrong_type, capability_registry=registry).status)

        # Negative variants remain residual.
        for bad_text in (
            "When you control a creature with power 4 or greater, if this permanent is an enchantment, it becomes a 4/4 Beast creature.",
            "When an opponent controls a creature with power 4 or greater, it becomes a 4/4 Beast creature.",
            "When a player has no cards in hand, if this permanent is an enchantment, draw a card.",
        ):
            with self.subTest(bad_text=bad_text):
                bad_record = replace(query_record(bad_text), type_line="Enchantment")
                self.assertNotEqual("exact", compile_oracle_card(bad_record, capability_registry=registry).status)

class PublicStateTriggerNativeTests(fixtures.StateTriggerFixture,unittest.TestCase):

    def test_actual_crocodile_queues_once_and_condition_relief_does_not_cancel_sacrifice(self):
        session=self.session(611651001);source=self.add(session.engine,'Emperor Crocodile',zone='hand');other=self.add(session.engine,'Grizzly Bears');bounce=self.add(session.engine,'Unsummon',zone='hand');self.add(session.engine,'Island');self.add(session.engine,'Forest');self.add(session.engine,'Wastes');self.add(session.engine,'Vedalken Orrery');private=self.add(session.engine,'Shock',seat='D',zone='hand');self.assert_closed(session,source)
        self.prepare(session,mana={'C':3,'G':1});self.checkpoint(session);self.cast(session,'A',source);self.settle(session);self.assertEqual(0,self.trigger_count(session,source));self.cast(session,'A',bounce,[other.ref]);self.resolve_top(session);self.assertEqual(1,self.trigger_count(session,source));self.assertEqual('battlefield',session.state.cards[source.object_id].zone)
        for _ in range(4):session.engine.pump();self.assertEqual(1,self.trigger_count(session,source))
        session=self.replay(session,load=True);self.cast(session,'A',other);self.resolve_top(session);self.assertEqual('battlefield',session.state.cards[other.object_id].zone);self.assertEqual(1,self.trigger_count(session,source));self.settle(session);self.assertEqual('graveyard',session.state.cards[source.object_id].zone)
        for seat in 'ABC':self.assertNotIn(private.ref,json.dumps(session.packet('pilot:'+seat,full=True)))
        self.replay(session,load=True)

    def test_actual_countered_state_trigger_requeues_while_the_condition_stays_true(self):
        session=self.session(611651010);source=self.add(session.engine,'Emperor Crocodile',zone='hand');counter=self.add(session.engine,'Stifle',seat='B',zone='hand');self.add(session.engine,'Island',seat='B');self.assert_closed(session,source);self.prepare(session,mana={'C':3,'G':1});self.checkpoint(session);self.cast(session,'A',source);self.resolve_top(session)
        self.assertEqual(1,self.trigger_count(session,source));first=next(i.ref for i in session.state.stack if i.source_object_id==source.object_id);self.cast(session,'B',counter,[first]);self.resolve_top(session);self.assertEqual(1,self.trigger_count(session,source));self.assertNotEqual(first,next(i.ref for i in session.state.stack if i.source_object_id==source.object_id));session=self.replay(session,load=True);self.settle(session);self.assertEqual('graveyard',session.state.cards[source.object_id].zone);self.replay(session,load=True)

    def test_runtime_state_and_result_owners_are_inferred_without_coverage(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.state_triggers import state_trigger_runtime_dependencies
        session=self.session(611651020);source=self.add(session.engine,'Emperor Crocodile');p=next(p for p in session.engine.semantics.programs_for_oracle(source.oracle_id) if p.event=='state.condition');required=state_trigger_runtime_dependencies(p)
        for cap in required:
            deps=tuple(c for c in p.capability_dependencies if c!=cap);changed=replace(p,coverage=[],capability_dependencies=deps,capability_closure=self.registry.closure(deps,profile='commander_review').to_dict());bound=bind_semantic_program_runtime(changed,capability_registry=self.registry,profile='commander_review');self.assertFalse(bound['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+cap,bound['blockers'])


class NineLivesNativeTests(actions.InheritedNativeFixture, unittest.TestCase):
    original = "Nine Lives"

    setUpClass = native_fixture.bound_native_database_setup(
        filename='static-incarnation-prevention.sqlite3',
        sources=('bound-effect-program-cards.json', 'static-incarnation-prevention-cards.json'),
        deck_name='Incarnation counter witnesses',
    )

    def count(self, game, source):
        return game.state.cards[source.object_id].counters.get("incarnation", 0)

    def source_stack(self, game, source):
        return [item for item in game.state.stack if item.source_object_id == source.object_id
                and item.kind == "triggered_ability"]

    def choose_prevention(self, game, source, *, seat="B"):
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        self.assertEqual([seat], game.state.pending_decision.actors)
        packet = game.packet("pilot:" + seat, full=True)["decision"]
        option, = [row for row in packet["ctx"]["options"] if source.ref in row["id"]]
        command = {"action_id":"choose","replacement":option["id"]}
        before = authoritative_state_hash(game.state)
        self.assertIsNone(game.packet("pilot:C", full=True)["decision"])
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:" + seat, command)

    def test_incarnation_static_state_exile_and_departure_loss_close_all_clauses(self):
        card = self.db.lookup(self.original)
        options = {"capability_registry":self.registry,"capability_profile":"commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        hexproof, prevention, threshold, loss = ir.faces[0].nodes
        self.assertEqual("Hexproof", hexproof.text)
        self.assertEqual("damage", prevention.event)
        self.assertEqual("state.condition", threshold.event)
        self.assertEqual("permanent.leave.self", loss.event)
        self.assertEqual(({"op":"lose_game","player":"$controller"},), loss.effects)
        for old, new in (("a source","a permanent"), ("nine or more","eight or more"),
                         ("leaves the battlefield","enters")):
            with self.subTest(body=new):
                changed = replace(card, oracle_text=card.oracle_text.replace(old,new))
                self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)

    def test_static_source_counter_receipt_is_original_and_one_per_damage_source(self):
        from types import SimpleNamespace
        from quorune.damage_prevention_aftermath import prevention_aftermath_requests
        from quorune.replacement import ReplaceableEvent
        from quorune.replacement.operations import operation_from_dict
        from quorune.semantic_runtime import runtime_component_inventory
        from quorune.semantic_runtime.damage_replacements import (
            DamageReplacementSourceContext, StaticIncarnationPreventionHandler, static_incarnation_prevention_descriptor,
        )

        handler = StaticIncarnationPreventionHandler()
        self.assertEqual(1, sum(row["handler_id"] == handler.handler_id for row in runtime_component_inventory()))
        effect, = handler.lower(static_incarnation_prevention_descriptor(),
                               DamageReplacementSourceContext("E", "B", source_identity=("id", "id@3", 0)))
        operation, = effect.operations
        self.assertEqual(operation, operation_from_dict(operation.to_dict()))
        card = SimpleNamespace(zone="battlefield", phased_out=False, ref="E", logical_object_id="id@3")
        host = SimpleNamespace(state=SimpleNamespace(cards={"id":card}, damage_prevention_shields=()))
        events = tuple(ReplaceableEvent(
            event_id=f"damage:{index}", kind="damage", affected_player="B",
            payload={"source_identity_key":source, "prevention_applied":{effect.effect_id:2},
                     "unpreventable_damage_attempts":{effect.effect_id:unpreventable}},
            applied_effects=(effect.effect_id,),
        ) for index, (source, unpreventable) in enumerate((("old-a",0),("old-a",0),("old-b",1))))
        requested = prevention_aftermath_requests(host, events, effects=(effect,))
        self.assertEqual((1,1), tuple(item.amount for item in requested.counters))
        self.assertEqual((2,1), tuple(len(item.damage_event_ids) for item in requested.instructions))
        card.logical_object_id = "id@4"
        self.assertFalse(prevention_aftermath_requests(host, events, effects=(effect,)).counters)

    def test_actual_nine_lives_simultaneous_damage_counter_replacement_and_threshold(self):
        game = self.session(603812101)
        source = self.add(game.engine, self.original, seat="B")
        source.counters["incarnation"] = 5
        attack = [self.add(game.engine, "Grizzly Bears", ref=f"incarnation-attacker-{index}") for index in range(2)]
        for card in attack:
            card.acquired_control_turn_count = -1
        doubler = self.add(game.engine, "Doubling Season", seat="B")
        stifle = self.add(game.engine, "Stifle", zone="hand")
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        remover = self.add(game.engine, "Vampire Hexmage", seat="B")
        self.add(game.engine, "Island")
        self.add(game.engine, "Mountain")
        for card in (source, doubler, stifle, bolt, remover):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game)
        life = game.state.players["B"].life
        self.attack(game, [(card, "B") for card in attack])
        self.until(game, lambda current: current.state.pending_decision is not None
                   and current.state.pending_decision.kind == "combat.blockers")
        result = scenario.accepted_action(self, game.act, "pilot:B", {"action_id":"block","blocks":{}})
        self.until(game, lambda current: self.count(current, source) >= 9)
        self.assertEqual((life, 9), (game.state.players["B"].life, self.count(game, source)))
        initial, = self.source_stack(game, source)
        self.cast_for(game, "A", bolt, ["B"])
        self.resolve_top(game)
        self.assertEqual((life, 11), (game.state.players["B"].life, self.count(game, source)))
        self.assertEqual([initial.ref], [item.ref for item in self.source_stack(game, source)])
        self.cast_for(game, "A", stifle, [initial.ref])
        self.resolve_top(game)
        replacement, = self.source_stack(game, source)
        self.assertNotEqual(initial.ref, replacement.ref)
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        ability, = [row for row in actions if row["id"].startswith("activate:" + remover.ref + ":")]
        accepted = game.act("pilot:B", {"action_id":ability["id"],"targets":[source.ref],"pay":"auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(0, self.count(game, source))
        self.assertEqual([replacement.ref], [item.ref for item in self.source_stack(game, source)])
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        loss, = self.source_stack(game, source)
        self.assertEqual("B", loss.controller)
        self.resolve_top(game)
        self.assertFalse(game.state.players["B"].in_game)
        self.assertTrue(game.state.players["A"].in_game)
        self.replay(game, load=True)

    def test_actual_nine_lives_unselected_prevention_and_unpreventable_damage(self):
        game = self.session(603812102)
        chosen = self.add(game.engine, self.original, seat="B", ref="incarnation-first")
        other = self.add(game.engine, self.original, seat="B", ref="incarnation-unchosen")
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        skullcrack = self.add(game.engine, "Skullcrack", zone="hand")
        for card in (chosen, other, bolt, skullcrack):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"R":2,"C":1})
        life = game.state.players["B"].life
        self.cast_for(game, "A", bolt, ["B"])
        self.assertIsNotNone(self.resolve(game))
        game = self.replay(game, load=True)
        self.choose_prevention(game, chosen)
        self.assertEqual((life,1,0), (game.state.players["B"].life, self.count(game,chosen), self.count(game,other)))
        self.cast_for(game, "A", skullcrack, ["B"])
        self.assertIsNotNone(self.resolve(game))
        game = self.replay(game, load=True)
        self.choose_prevention(game, other)
        self.assertEqual((life-3,2,1), (game.state.players["B"].life, self.count(game,chosen), self.count(game,other)))
        self.replay(game, load=True)

    def test_actual_departure_uses_last_controller_and_exile_ignores_returned_incarnation(self):
        game = self.session(603812103)
        source = self.add(game.engine, self.original)
        source.counters["incarnation"] = 8
        donate = self.add(game.engine, "Donate", zone="hand")
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        blink = self.add(game.engine, "Flicker of Fate", seat="B", zone="hand")
        angel = self.add(game.engine, "Platinum Angel", seat="B")
        for card in (source, donate, bolt, blink, angel):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C":2,"U":1,"R":1})
        game.state.players["B"].mana_pool.update({"C":1,"W":1})
        self.checkpoint(game)
        self.cast_for(game, "A", donate, ["B", source.ref], reserve={"R":1})
        self.resolve_top(game)
        self.assertEqual(("A","B"), (game.state.cards[source.object_id].owner, game.state.cards[source.object_id].controller))
        self.cast_for(game, "A", bolt, ["B"])
        self.resolve_top(game)
        pending, = self.source_stack(game, source)
        self.assertEqual("B", pending.controller)
        old = game.state.cards[source.object_id].logical_object_id
        self.cast_for(game, "B", blink, [game.state.cards[source.object_id].ref])
        self.resolve_top(game)
        returned = game.state.cards[source.object_id]
        self.assertNotEqual(old, returned.logical_object_id)
        self.assertEqual(("battlefield","A"), (returned.zone, returned.controller))
        threshold, loss = self.source_stack(game, source)
        self.assertEqual(pending.ref, threshold.ref)
        self.assertEqual("B", loss.controller)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertTrue(game.state.players["B"].in_game)
        self.assertTrue(game.state.players["A"].in_game)
        self.resolve_top(game)
        self.assertEqual(("battlefield", returned.logical_object_id), (
            game.state.cards[source.object_id].zone, game.state.cards[source.object_id].logical_object_id))
        self.replay(game, load=True)


class PaidTopExileCompilerTests(unittest.TestCase):
    def test_source_power_and_paid_top_exile_are_independent_closed_abilities(self):
        from quorune.rules.controller_top_exile_activation import PAID_TOP_EXILE_COUNTER_CAPABILITY
        from quorune.state_trigger_model import SOURCE_POWER_SACRIFICE_CAPABILITY, PublicStateTriggerSpec

        record = query_record(
            "When this creature's power is 7 or greater, sacrifice it.\n"
            "Exile the top card of your library: Put X +1/+1 counters on this creature, "
            "where X is the exiled card's mana value."
        )
        registry = load_default_capability_registry()
        ir = compile_oracle_card(record, capability_registry=registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, activation = ir.faces[0].nodes
        self.assertEqual(("state.condition", "activate"), (trigger.event, activation.event))
        self.assertIn(SOURCE_POWER_SACRIFICE_CAPABILITY, trigger.capability_dependencies)
        self.assertIn(PAID_TOP_EXILE_COUNTER_CAPABILITY, activation.capability_dependencies)
        self.assertNotIn(SOURCE_POWER_SACRIFICE_CAPABILITY, activation.capability_dependencies)
        self.assertEqual(7, PublicStateTriggerSpec.from_condition(trigger.event_condition).condition.predicate.numeric_characteristic.value)
        self.assertIs(activation.cost["exile_library_top"], True)
        for original, unsupported in (
            ("power is 7 or greater", "toughness is 7 or greater"),
            ("sacrifice it.", "sacrifice another creature."),
            ("your library:", "target opponent's library:"),
            ("Exile the top card", "You may exile the top card"),
            ("counters on this creature", "counters on target creature"),
        ):
            with self.subTest(unsupported=unsupported):
                changed = replace(record, oracle_text=record.oracle_text.replace(original, unsupported))
                self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=registry).status)

    def test_source_power_and_paid_top_exile_omission_mutants_are_killed(self):
        from unittest.mock import patch

        record = query_record(
            "When this creature's power is 7 or greater, sacrifice it.\n"
            "Exile the top card of your library: Put X +1/+1 counters on this creature, "
            "where X is the exiled card's mana value."
        )
        registry = load_default_capability_registry()

        def witness():
            self.assertEqual("exact", compile_oracle_card(record, capability_registry=registry).status)

        witness()
        for owner in (
            "quorune.compiler.state_trigger_nodes._source_power_sacrifice_threshold",
            "quorune.compiler.controller_top_exile_activation.paid_top_exile_counter_activation",
        ):
            with self.subTest(owner=owner), patch(owner, return_value=None), self.assertRaises(AssertionError):
                witness()


class PaidTopExileNativeTests(actions.InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        NineLivesNativeTests.setUpClass.__func__(cls)

    def active_offer(self, game, source):
        self.priority(game, "A")
        decision = game.packet("pilot:A", full=True)["decision"]
        actions = decision["ctx"]["legal"]["actions"]
        return [action for action in actions if action["id"].startswith("activate:" + source.ref + ":")]

    def activate_top(self, game, offer):
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})

    def activation_fixture(self, seed, *, empty=False):
        game = self.session(seed)
        host = game.engine
        source = self.add(host, "Phyrexian Devourer")
        for card_id in tuple(game.state.players["A"].zones["library"]):
            host.move_card(card_id, "graveyard", log=False, reason="fixture")
        land = None if empty else self.add(host, "Generic Bound Plains", zone="library", ref="top-exile-zero")
        six = self.add(host, "Phyrexian Devourer", zone="library", ref="top-exile-six")
        return game, source, land, six

    def test_actual_devourer_payment_threshold_retrigger_and_power_relief_replay(self):
        game, source, land, six = self.activation_fixture(602203008)
        stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
        disfigure = self.add(game.engine, "Disfigure", seat="B", zone="hand")
        for card in (source, stifle, disfigure):
            self.assert_closed(game, card)
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.controller_top_exile_activation import PAID_TOP_EXILE_COUNTER_CAPABILITY
        from quorune.state_trigger_model import SOURCE_POWER_SACRIFICE_CAPABILITY

        for program in game.engine.semantics.programs_for_oracle(source.oracle_id):
            owner = (SOURCE_POWER_SACRIFICE_CAPABILITY if program.event == "state.condition"
                     else PAID_TOP_EXILE_COUNTER_CAPABILITY)
            deps = tuple(cap for cap in program.capability_dependencies if cap != owner)
            closure = self.registry.closure(deps, profile="commander_review").to_dict()
            candidate = replace(program, coverage=[], capability_dependencies=deps, capability_closure=closure)
            binding = bind_semantic_program_runtime(candidate, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"])
            self.assertIn("capability:undeclared_runtime_dependency:" + owner, binding["blockers"])
        self.prepare(game, mana={})
        game.state.players["B"].mana_pool.update({"B": 1, "U": 1})
        self.checkpoint(game)

        offer, = self.active_offer(game, source)
        self.assertNotIn(six.ref, json.dumps(offer))
        self.assertNotIn(six.ref, json.dumps(game.packet("pilot:B", full=True)))
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:C", {"action_id": offer["id"], "pay": "auto"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.activate_top(game, offer)
        self.assertEqual("exile", game.state.cards[six.object_id].zone)
        self.assertEqual(1, game.engine._numeric_stat(source.object_id, "power"))
        self.assertEqual(0, self.trigger_count(game, source))

        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(7, game.engine._numeric_stat(source.object_id, "power"))
        first, = game.state.stack
        self.assertEqual("triggered_ability", first.kind)
        pending_offer, = self.active_offer(game, source)
        self.activate_top(game, pending_offer)
        self.assertEqual("exile", game.state.cards[land.object_id].zone)
        self.assertEqual([], self.active_offer(game, source))
        self.resolve_top(game)
        self.assertEqual(7, game.engine._numeric_stat(source.object_id, "power"))
        self.assertEqual([first.ref], [item.ref for item in game.state.stack])

        self.cast_for(game, "B", stifle, [first.ref], reserve={"B": 1})
        self.resolve_top(game)
        second, = game.state.stack
        self.assertNotEqual(first.ref, second.ref)
        self.assertEqual("triggered_ability", second.kind)
        self.cast_for(game, "B", disfigure, [source.ref])
        self.resolve_top(game)
        self.assertEqual(5, game.engine._numeric_stat(source.object_id, "power"))
        self.assertEqual([second.ref], [item.ref for item in game.state.stack])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

    def test_actual_devourer_payment_is_final_after_blink_and_empty_offer_is_rejected(self):
        game, source, _, six = self.activation_fixture(400722004, empty=True)
        blink = self.add(game.engine, "Flicker of Fate", seat="B", zone="hand")
        source.counters["+1/+1"] = 5
        for card in (source, blink):
            self.assert_closed(game, card)
        self.prepare(game, mana={})
        game.state.players["B"].mana_pool.update({"W": 1, "C": 1})
        self.checkpoint(game)
        offer, = self.active_offer(game, source)
        self.assertEqual(6, game.engine._numeric_stat(source.object_id, "power"))
        self.assertEqual(0, self.trigger_count(game, source))
        self.activate_top(game, offer)
        self.assertEqual("exile", game.state.cards[six.object_id].zone)
        self.assertEqual([], self.active_offer(game, source))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

        original = source.logical_object_id
        self.cast_for(game, "B", blink, [source.ref])
        self.resolve_top(game)
        current = game.state.cards[source.object_id]
        self.assertEqual("battlefield", current.zone)
        self.assertNotEqual(original, current.logical_object_id)
        self.resolve_top(game)
        self.assertEqual(1, game.engine._numeric_stat(source.object_id, "power"))
        self.assertEqual("exile", game.state.cards[six.object_id].zone)
        self.assertEqual([], game.state.stack)
        self.replay(game, load=True)


class HarnessInfinityNativeTests(actions.InheritedNativeFixture, unittest.TestCase):
    original = "The Soul Stone"

    @classmethod
    def setUpClass(cls):
        NineLivesNativeTests.setUpClass.__func__(cls)

    def harness_offer(self, game, source):
        self.priority(game, "A")
        ability, = [a for a in game.engine._activated_abilities(game.state.cards[source.object_id]) if a.choices]
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return [row for row in rows if row["id"] == f"activate:{source.ref}:{ability.ability_id}"]

    def activate_harness(self, game, offer, cost_card):
        command = {"action_id": offer["id"], "cost_cards": [cost_card.ref], "pay": "auto"}
        result = scenario.accepted_action(self, game.act, "pilot:A", command)

    def reach_upkeep(self, game, seat):
        def at_upkeep(current):
            return current.state.active_player == seat and current.state.step == "upkeep"

        def at_upkeep_or_cleanup(current):
            decision = current.state.pending_decision
            return at_upkeep(current) or (decision is not None and decision.kind == "cleanup.discard")

        for _ in game.state.players:
            self.until(game, at_upkeep_or_cleanup)
            if at_upkeep(game):
                return
            principal, = game.pending_principals()
            context = game.packet(principal, full=True)["decision"]["ctx"]
            selected = [row["id"] for row in context["hand"][:context["count"]]]
            result = scenario.accepted_action(self, game.act, principal, {"action_id": "discard", "cards": selected})
        self.fail("The native timeline did not reach the expected upkeep")

    def assert_infinity_available(self, game, card, expected):
        from quorune.permanent_designations import InfinityGrant, effective_infinity_programs
        from quorune.projection import StateProjector

        source = game.state.cards[card.object_id]
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id, active_zone="battlefield")
        child, = (program for program in programs if InfinityGrant.is_candidate(program))
        self.assertEqual("step.begin", child.event)
        grant = InfinityGrant(child)
        self.assertEqual((child,) if expected else (), grant.effective_children(source))
        available = effective_infinity_programs(source, programs)
        self.assertEqual([p.key for p in programs if expected or p.key != child.key],
                         [p.key for p in available])
        projector = StateProjector(self.db, game.state)
        for seat in ("A", "B", "C", "D"):
            public = projector._obj(source, "pilot:" + seat)
            self.assertEqual(expected, public.get("harnessed", False))

    def test_infinity_needs_a_complete_child_and_current_harnessed_permanent(self):
        from quorune.permanent_designations import (
            InfinityGrant, PermanentDesignationError, effective_infinity_programs,
        )
        from quorune.errors import GameRuleError
        from quorune.semantics import SemanticProgram
        from quorune.trigger_discovery import semantic_event_condition_matches

        with self.assertRaises(PermanentDesignationError):
            InfinityGrant(SemanticProgram(key="bare", label="∞"))
        for index, name in enumerate((self.original, "The Mind Stone")):
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                bare = replace(record, oracle_text=record.oracle_text.rsplit("\n", 1)[0] + "\n∞")
                ir = compile_oracle_card(bare, capability_registry=self.registry,
                                         capability_profile="commander_review")
                self.assertFalse(any(node.event == "step.begin" for node in ir.faces[0].nodes))
                game = self.session(70218601 + index)
                source = self.add(game.engine, name)
                self.assert_infinity_available(game, source, False)
                programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
                child, = (p for p in programs if InfinityGrant.is_candidate(p))
                with self.assertRaises(ValueError):
                    InfinityGrant(replace(child, effects=[]))
                stripped = replace(child, capability_dependencies=[], capability_closure=None)
                with self.assertRaises(PermanentDesignationError):
                    effective_infinity_programs(source, [stripped])
                grant = InfinityGrant(child)

                leaf = child.event_condition["all"][-1]
                for mutation in ({"op": "eq"}, {"value": 1}, {"extra": "unexpected"}):
                    with self.assertRaises(GameRuleError):
                        semantic_event_condition_matches(
                            game.engine, {**leaf, **mutation}, source=source, context={},
                        )
                self.assertEqual((child,), grant.effective_children(replace(source, harnessed=True)))
                phased = replace(source, harnessed=True, phased_out=True)
                self.assertEqual((), grant.effective_children(phased))
                self.assertEqual((), grant.effective_children(replace(source, zone="graveyard")))
                with self.assertRaises(ValueError):
                    replace(source, zone="graveyard", harnessed=True)

    def test_soul_stone_exact_owners_malformed_conditions_and_lowerer_mutations(self):
        from unittest.mock import patch
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
        from quorune.permanent_designations import HARNESS_CAPABILITY, INFINITY_UPKEEP_CAPABILITY
        from quorune.semantics import SemanticRegistry

        record = self.db.lookup(self.original)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        _, mana, paid, upkeep = ir.faces[0].nodes
        self.assertEqual(("activate", "activate", "step.begin"), (mana.event, paid.event, upkeep.event))
        self.assertIn(HARNESS_CAPABILITY, paid.capability_dependencies)
        self.assertIn(INFINITY_UPKEEP_CAPABILITY, upkeep.capability_dependencies)
        self.assertIsNone(paid.target_schema)
        self.assertEqual("you", upkeep.target_schema["owner_relation"])
        program = compile_best_available_card_program(self.db, record, semantic_registry=SemanticRegistry(), **options)
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        for component in program.abilities:
            owner = INFINITY_UPKEEP_CAPABILITY if component.event == "step.begin" else HARNESS_CAPABILITY
            if owner not in component.capability_dependencies:
                continue
            deps = tuple(cap for cap in component.capability_dependencies if cap != owner)
            closure = self.registry.closure(deps, profile="commander_review").to_dict()
            candidate = replace(component, capability_dependencies=deps, capability_closure=closure)
            rejected = bind_semantic_program_runtime(candidate, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(rejected["strict"])
            self.assertIn("capability:undeclared_runtime_dependency:" + owner, rejected["blockers"])
        for old, new in (
            ("Exile a creature you control", "Exile an artifact you control"),
            ("Harness The Soul Stone", "Harness target artifact"),
            ("beginning of your upkeep", "beginning of each player's upkeep"),
            ("from your graveyard", "from a graveyard"),
        ):
            with self.subTest(new=new):
                changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)
        for lowerer in ("quorune.compiler.suspect_templates.harness_effect_template",
                        "quorune.compiler.suspect_templates.infinity_upkeep_reanimation_node"):
            with self.subTest(lowerer=lowerer), patch(lowerer, return_value=None):
                self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_stone_repeats_price_and_restores_own_card_after_departure(self):
        game = self.session(701641001)
        host = game.engine
        source = self.add(host, self.original)
        first = self.add(host, "Generic Bound Body", ref="harness-first-price")
        second = self.add(host, "Generic Bound Body", ref="harness-second-price")
        foreign = self.add(host, "Generic Bound Body", seat="D", ref="harness-foreign-price")
        own_target = self.add(host, "Generic Bound Body", zone="graveyard", ref="harness-own-grave")
        other_target = self.add(host, "Generic Bound Body", zone="graveyard", ref="harness-other-own-grave")
        foreign_target = self.add(host, "Generic Bound Body", seat="D", zone="graveyard", ref="harness-foreign-grave")
        self.add(host, "Generic Bound Plains", zone="graveyard", ref="harness-noncreature-grave")
        untap = self.add(host, "Dramatic Reversal", zone="hand")
        blink = self.add(host, "Planar Incision", seat="B", zone="hand")
        self.add(host, "Island", seat="B", ref="harness-blink-island")
        self.add(host, "Generic Bound Plains", seat="B", ref="harness-blink-generic")
        for card in (source, untap, blink):
            self.assert_closed(game, card)
        mana_modes = [a for a in game.engine._activated_abilities(source) if a.mana_ability]
        self.assertEqual(1, len(mana_modes))
        self.assertIn("indestructible", {keyword.casefold() for keyword in host._effective_card_data(source)["keywords"]})
        self.prepare(game, actor="A", active="C", mana={"C": 13, "B": 2, "U": 1})
        game.state.last_normal_turn_player = "C"
        self.checkpoint(game)

        offer, = self.harness_offer(game, source)
        before = authoritative_state_hash(game.state)
        wrong = {"action_id": offer["id"], "cost_cards": [foreign.ref], "pay": "auto"}
        self.assertFalse(game.act("pilot:A", wrong).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.activate_harness(game, offer, first)
        self.assertEqual("exile", game.state.cards[first.object_id].zone)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assert_infinity_available(game, source, False)
        self.assertEqual([], self.harness_offer(game, source))
        self.resolve_top(game)
        self.assert_infinity_available(game, source, True)
        self.assertNotIn("harnessed", game.engine._copyable_characteristics(game.state.cards[source.object_id]))
        game = self.replay(game, load=True)
        self.assert_infinity_available(game, source, True)
        self.cast_for(game, "A", untap, reserve={"C": 6, "B": 1})
        self.resolve_top(game)
        repeat, = self.harness_offer(game, source)
        self.activate_harness(game, repeat, second)
        self.assertEqual("exile", game.state.cards[second.object_id].zone)
        self.resolve_top(game)
        self.assertTrue(game.state.cards[source.object_id].harnessed)
        self.assertEqual(1, sum(event.code == "permanent.harnessed" for event in game.state.events))

        self.reach_upkeep(game, "D")
        self.assertFalse(any(item.source_object_id == source.object_id for item in game.state.stack))
        self.assertNotEqual("semantic.target", game.state.pending_decision.kind)
        self.reach_upkeep(game, "A")
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        for seat in ("B", "C", "D"):
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [foreign_target.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", [own_target.ref])
        trigger, = game.state.stack
        self.assertEqual("A", trigger.controller)
        original_incarnation = game.state.cards[source.object_id].logical_object_id
        self.cast_for(game, "B", blink, [source.ref])
        self.resolve_top(game)
        current = game.state.cards[source.object_id]
        self.assertNotEqual(original_incarnation, current.logical_object_id)
        self.assert_infinity_available(game, current, False)
        self.assertEqual([trigger.ref], [item.ref for item in game.state.stack])
        game = self.replay(game, load=True)
        self.assert_infinity_available(game, current, False)
        self.assertEqual([trigger.ref], [item.ref for item in game.state.stack])
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[own_target.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[other_target.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[foreign_target.object_id].zone)
        self.replay(game, load=True)

    def test_actual_stone_paid_activation_cannot_harness_a_new_incarnation(self):
        game = self.session(701641002)
        host = game.engine
        source = self.add(host, self.original)
        price = self.add(host, "Generic Bound Body", ref="harness-blink-price")
        own_grave = self.add(host, "Generic Bound Body", zone="graveyard", ref="harness-disabled-target")
        blink = self.add(host, "Planar Incision", seat="B", zone="hand")
        for card in (source, blink):
            self.assert_closed(game, card)
        self.prepare(game, actor="A", active="D", mana={"C": 6, "B": 1})
        game.state.last_normal_turn_player = "D"
        game.state.players["B"].mana_pool.update({"C": 1, "U": 1})
        self.checkpoint(game)
        offer, = self.harness_offer(game, source)
        self.activate_harness(game, offer, price)
        self.assertEqual("exile", game.state.cards[price.object_id].zone)
        self.assertFalse(game.state.cards[source.object_id].harnessed)
        game = self.replay(game, load=True)
        old = game.state.cards[source.object_id].logical_object_id
        self.cast_for(game, "B", blink, [source.ref])
        self.resolve_top(game)
        self.assertNotEqual(old, game.state.cards[source.object_id].logical_object_id)
        self.resolve_top(game)
        self.assertFalse(game.state.cards[source.object_id].harnessed)
        self.assertEqual("exile", game.state.cards[price.object_id].zone)
        self.reach_upkeep(game, "A")
        self.assertFalse(any(item.source_object_id == source.object_id for item in game.state.stack))
        self.assertNotEqual("semantic.target", game.state.pending_decision.kind)
        self.assertEqual("graveyard", game.state.cards[own_grave.object_id].zone)
        self.replay(game, load=True)

    def test_mind_stone_closes_the_native_harness_price_and_owner_blink(self):
        from unittest.mock import patch
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
        from quorune.permanent_designations import HARNESS_CAPABILITY, INFINITY_END_STEP_BLINK_CAPABILITY
        from quorune.semantics import SemanticRegistry

        record = self.db.lookup("The Mind Stone", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        _, _, harness, blink = ir.faces[0].nodes
        self.assertIn(HARNESS_CAPABILITY, harness.capability_dependencies)
        self.assertIn(INFINITY_END_STEP_BLINK_CAPABILITY, blink.capability_dependencies)

        card_program = compile_best_available_card_program(
            self.db, record, semantic_registry=SemanticRegistry(), **options,
        )
        result = bind_card_program_runtime(card_program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(result["strict_capability_ready"], result["blockers"])
        component, = (part for part in card_program.abilities if part.event == "step.begin")
        deps = tuple(cap for cap in component.capability_dependencies if cap != INFINITY_END_STEP_BLINK_CAPABILITY)
        changed = replace(component, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        self.assertFalse(bind_semantic_program_runtime(
            changed, capability_registry=self.registry, profile="commander_review",
        )["strict"])

        for original, mutant in (
            ("{5}{W}, {T}:", "{4}{W}, {T}:"),
            ("your end step", "each end step"),
            ("up to one other target nonland permanent", "target creature"),
            ("under its owner's control", "under your control"),
        ):
            with self.subTest(mutant=mutant):
                changed = replace(record, oracle_text=record.oracle_text.replace(original, mutant))
                self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)
        with patch("_quorune_rules_native.native_infinity_end_step_blink_matches", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_mind_stone_harnesses_and_replays_optional_owner_return(self):
        for index, outcome in enumerate(("unharnessed", "decline", "blink")):
            with self.subTest(outcome=outcome):
                game = self.session(701641120 + index)
                host = game.engine
                stone = self.add(host, "The Mind Stone")
                borrowed = self.add(host, "Generic Bound Body", seat="D", ref="mind-stone-borrowed")
                foreign = self.add(host, "Generic Bound Body", seat="C", ref="mind-stone-foreign")
                land = self.add(host, "Generic Bound Plains", ref="mind-stone-land")
                host.change_control(borrowed.object_id, "A", reason="borrowed creature fixture")
                borrowed.counters["+1/+1"] = 1
                original = borrowed.logical_object_id
                scenario.prepare_checkpoint(self, game, stone, mana={"C": 5, "W": 1})

                if outcome != "unharnessed":
                    self.priority(game, "A")
                    ability, = (a for a in host._activated_abilities(stone) if not a.mana_ability)
                    actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    offer, = (action for action in actions
                              if action["id"] == f"activate:{stone.ref}:{ability.ability_id}")
                    self.assertFalse(ability.choices)
                    reply = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
                    self.assertTrue(reply.ok, reply.summary)
                    self.assertTrue(game.state.cards[stone.object_id].tapped)
                    self.assertFalse(game.state.cards[stone.object_id].harnessed)
                    self.resolve_top(game)
                self.assert_infinity_available(game, stone, outcome != "unharnessed")

                self.until(game, lambda session: session.state.active_player == "A" and session.state.step == "end_step")
                if outcome == "unharnessed":
                    self.assertFalse(any(item.source_object_id == stone.object_id for item in game.state.stack))
                else:
                    self.assertEqual("semantic.target", game.state.pending_decision.kind)
                    before = authoritative_state_hash(game.state)
                    for target in (stone, foreign, land):
                        reply = game.act("pilot:A", {"action_id": "choose", "targets": [target.ref]})
                        self.assertFalse(reply.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    game = self.replay(game, load=True)
                    self.target(game, "A", [borrowed.ref] if outcome == "blink" else [])
                    self.assertIsNone(self.resolve(game))

                current = game.state.cards[borrowed.object_id]
                if outcome == "blink":
                    self.assertEqual(("battlefield", "D"), (current.zone, current.controller))
                    self.assertNotEqual(original, current.logical_object_id)
                    self.assertEqual({}, current.counters)
                else:
                    self.assertEqual(original, current.logical_object_id)
                self.replay(game, load=True)


class OrderedUpkeepPowerResultsTests(actions.InheritedNativeFixture, unittest.TestCase):
    SOURCE = "Litany of Roused Stones"
    BODY = ("At the beginning of your upkeep, put a +1/+1 counter on each creature you control "
            "if you control a creature with power 3 or greater. Then you gain 4 life if you control a creature "
            "with power 5 or greater. Then you win the game if you control a creature with power 8 or greater.")

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        commander = "Generic Bound Commander"
        basics = "Generic Bound Plains"
        cards = [row for row in base["cards"] if row["name"] in {commander, basics}]

        def row(index, name, kind, text="", power=None):
            return {**base["cards"][0], "oracle_id": f"00000000-0000-4000-8000-{925100 + index:012d}",
                    "name": name, "type_line": kind, "oracle_text": text, "mana_cost": "{W}", "cmc": 1,
                    "colors": ["W"], "color_identity": ["W"], "power": power,
                    "toughness": "9" if power is not None else None, "keywords": []}

        cards.append(row(0, cls.SOURCE, "Enchantment", cls.BODY))
        cards.extend(row(index, f"Trial Sentinel {power}", "Creature — Guardian", power=str(power))
                     for index, power in enumerate((2, 4, 7, 20), 1))
        path = folder / "original-upkeep-power-results.sqlite3"
        fixture = folder / "original-upkeep-power-results.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Independent ordered upkeep", [
            DeckEntry(commander, 1, "commander"), DeckEntry(basics, 30),
        ], [commander])

    def test_each_exact_power_stage_keeps_its_own_live_condition_and_the_whole_gate(self):
        from unittest.mock import patch
        from quorune.rules.ordered_upkeep_power_results import (
            CAPABILITY, _power_threshold, ordered_upkeep_power_capabilities,
        )

        source = self.db.lookup(self.SOURCE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        result = compile_oracle_card(source, **options)
        self.assertEqual("exact", result.status, result.material_residuals)
        node, = result.faces[0].nodes
        self.assertIn(CAPABILITY, node.capability_dependencies)
        self.assertEqual("step.begin", node.event)
        self.assertEqual((3, 5, 8), tuple(map(_power_threshold, node.effects)))
        self.assertEqual(("place_counters_on_set", "life", "win_game"),
                         tuple(effect["effects"][0]["op"] for effect in node.effects))
        self.assertFalse(ordered_upkeep_power_capabilities(
            (node.effects[0], node.effects[2], node.effects[1]), None, node.mechanics, None))
        with patch("quorune.compiler.ordered_upkeep_power_results.native_ordered_upkeep_power_thresholds", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(source, **options).status)

    def test_earlier_counters_change_later_live_checks_on_original_upkeep_and_replay(self):
        from test_match_outcome_rules import MatchOutcomeRulesTests

        for index, (power, counters, gain, winner) in enumerate(((2, 0, 0, None), (4, 1, 4, None), (7, 1, 4, "A"))):
            with self.subTest(power=power):
                game = self.session(925100 + index)
                source = self.add(game.engine, self.SOURCE, ref="ordered-upkeep-source")
                member = self.add(game.engine, f"Trial Sentinel {power}", ref="controlled-power-threshold")
                ally = self.add(game.engine, "Trial Sentinel 2", ref="other-current-controlled-creature")
                enemy = self.add(game.engine, "Trial Sentinel 20", seat="B", ref="irrelevant-opponent-power")
                self.assert_closed(game, source)
                game.state.started = True
                life = game.state.players["A"].life
                MatchOutcomeRulesTests.begin_upkeep(self, game, "A")
                self.assertEqual(1, self.trigger_count(game, source))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(life + gain, game.state.players["A"].life)
                self.assertEqual(winner, game.state.winner)
                self.assertEqual([counters, counters, 0], [
                    game.state.cards[card.object_id].counters.get("+1/+1", 0) for card in (member, ally, enemy)
                ])
                self.replay(game, load=True)


class LatentEnchantmentStateTriggerNativeTests(actions.InheritedNativeFixture, unittest.TestCase):
    HIDDEN_PREDATORS = {
        "oracle_id": "3b143227-f373-4403-b246-ee1c9a0dc85a",
        "name": "Hidden Predators",
        "mana_cost": "{G}",
        "cmc": 1.0,
        "type_line": "Enchantment",
        "oracle_text": (
            "When an opponent controls a creature with power 4 or greater, "
            "if this permanent is an enchantment, it becomes a 4/4 Beast creature."
        ),
        "power": None,
        "toughness": None,
        "loyalty": None,
        "defense": None,
        "colors": ["G"],
        "color_identity": ["G"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "1998-10-12",
        "faces": [],
    }
    VEILED_CROCODILE = {
        "oracle_id": "bdc3ff35-f8d8-477d-b042-94a9f8ed7243",
        "name": "Veiled Crocodile",
        "mana_cost": "{2}{U}",
        "cmc": 3.0,
        "type_line": "Enchantment",
        "oracle_text": (
            "When a player has no cards in hand, "
            "if this permanent is an enchantment, it becomes a 4/4 Crocodile creature."
        ),
        "power": None,
        "toughness": None,
        "loyalty": None,
        "defense": None,
        "colors": ["U"],
        "color_identity": ["U"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "1998-10-12",
        "faces": [],
    }

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        commander = "Generic Bound Commander"
        basics = "Generic Bound Plains"
        keep = [row for row in base["cards"] if row["name"] in {commander, basics}]
        legalities = keep[0]["legalities"]

        def creature(index, name, power):
            return {
                **keep[0],
                "oracle_id": f"00000000-0000-4000-8000-{926100 + index:012d}",
                "name": name,
                "mana_cost": "{3}{G}",
                "cmc": 4.0,
                "type_line": "Creature — Beast",
                "oracle_text": "",
                "power": str(power),
                "toughness": str(power),
                "colors": ["G"],
                "color_identity": ["G"],
                "keywords": [],
                "faces": [],
            }

        cards = [
            *keep,
            {**cls.HIDDEN_PREDATORS, "legalities": legalities},
            {**cls.VEILED_CROCODILE, "legalities": legalities},
            creature(1, "Test Power 3 Creature", 3),
            creature(2, "Test Power 4 Creature", 4),
        ]
        fixture = folder / "latent-enchantment-state-triggers.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        path = folder / "latent-enchantment-state-triggers.sqlite3"
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Latent state triggers", [
            DeckEntry(commander, 1, "commander"), DeckEntry(basics, 30),
        ], [commander])

    def test_hidden_predators_runtime_controls_animation_persistence_and_replay(self):
        from quorune.rules.state_triggers import state_trigger_available

        game = self.session(926101)
        engine = game.engine
        source = self.add(engine, "Hidden Predators")
        self.assert_closed(game, source)
        self.prepare(game)

        def check_state():
            engine.state.pending_decision = None
            engine.turn_priority.grant_priority("A")
            engine.pump()

        # Negative: controller's own power-4 creature and opponent's power-3 creature do not trigger.
        self.add(engine, "Test Power 4 Creature", seat="A", ref="own-power-4")
        self.add(engine, "Test Power 3 Creature", seat="B", ref="opp-power-3")
        check_state()
        self.assertEqual(0, self.trigger_count(game, source))

        # Positive: opponent's power-4 creature triggers Hidden Predators.
        opp_four = self.add(engine, "Test Power 4 Creature", seat="B", ref="opp-power-4")
        check_state()
        self.assertEqual(1, self.trigger_count(game, source))
        self.checkpoint(game)
        self.assertIsNone(self.resolve(game))

        animated = game.state.cards[source.object_id]
        self.assertEqual(({"creature"}, {"beast"}), engine._effective_type_parts(animated)[:2])
        self.assertEqual((4, 4), (engine._numeric_stat(source.object_id, "power"),
                                  engine._numeric_stat(source.object_id, "toughness")))

        # No longer an enchantment, so state trigger cannot fire again.
        program = next(
            p for p in engine.semantics.programs_for_oracle(source.oracle_id)
            if p.event == "state.condition"
        )
        self.assertFalse(state_trigger_available(engine, animated, program))

        # Animation persists even after the opponent's power-4 creature leaves.
        engine.move_card(opp_four.object_id, "graveyard", log=False)
        check_state()
        self.assertEqual(0, self.trigger_count(game, source))
        still = game.state.cards[source.object_id]
        self.assertEqual(({"creature"}, {"beast"}), engine._effective_type_parts(still)[:2])
        self.assertEqual((4, 4), (engine._numeric_stat(source.object_id, "power"),
                                  engine._numeric_stat(source.object_id, "toughness")))
        self.checkpoint(game)
        before = authoritative_state_hash(game.state)
        game = self.replay(game, load=True)
        self.assertEqual(before, authoritative_state_hash(game.state))
        replayed = game.state.cards[source.object_id]
        self.assertEqual(({"creature"}, {"beast"}), game.engine._effective_type_parts(replayed)[:2])

    def test_veiled_crocodile_runtime_controls_animation_persistence_and_replay(self):
        from quorune.rules.state_triggers import state_trigger_available

        game = self.session(926102)
        engine = game.engine
        source = self.add(engine, "Veiled Crocodile")
        self.assert_closed(game, source)
        self.prepare(game)

        def check_state():
            engine.state.pending_decision = None
            engine.turn_priority.grant_priority("A")
            engine.pump()

        # Negative: every player has at least one card in hand.
        self.assertTrue(all(player.zones["hand"] for player in game.state.players.values()))
        check_state()
        self.assertEqual(0, self.trigger_count(game, source))

        # Positive: opponent B's hand becomes empty -> triggers Veiled Crocodile.
        moved = list(game.state.players["B"].zones["hand"])
        for oid in moved:
            engine.move_card(oid, "library", log=False)
        self.assertEqual([], game.state.players["B"].zones["hand"])
        check_state()
        self.assertEqual(1, self.trigger_count(game, source))
        self.checkpoint(game)
        self.assertIsNone(self.resolve(game))

        animated = game.state.cards[source.object_id]
        self.assertEqual(({"creature"}, {"crocodile"}), engine._effective_type_parts(animated)[:2])
        self.assertEqual((4, 4), (engine._numeric_stat(source.object_id, "power"),
                                  engine._numeric_stat(source.object_id, "toughness")))


        # No longer an enchantment, so state trigger cannot fire again.
        program = next(
            p for p in engine.semantics.programs_for_oracle(source.oracle_id)
            if p.event == "state.condition"
        )
        self.assertFalse(state_trigger_available(engine, animated, program))

        # Animation persists even after opponent B has a card in hand again.
        engine.move_card(moved[0], "hand", log=False)
        check_state()
        self.assertEqual(0, self.trigger_count(game, source))
        still = game.state.cards[source.object_id]
        self.assertEqual(({"creature"}, {"crocodile"}), engine._effective_type_parts(still)[:2])
        self.assertEqual((4, 4), (engine._numeric_stat(source.object_id, "power"),
                                  engine._numeric_stat(source.object_id, "toughness")))
        self.checkpoint(game)
        before = authoritative_state_hash(game.state)
        game = self.replay(game, load=True)
        self.assertEqual(before, authoritative_state_hash(game.state))
        replayed = game.state.cards[source.object_id]
        self.assertEqual(({"creature"}, {"crocodile"}), game.engine._effective_type_parts(replayed)[:2])

    @staticmethod
    def _strip_enchantment(engine, source):
        from quorune.continuous_effect_model import (
            ContinuousEffect,
            ContinuousEffectDuration,
            ContinuousEffectOrigin,
            ContinuousObjectIdentity,
            ContinuousOperation,
            Layer,
        )
        from quorune.object_predicate import ObjectQuerySpec

        card = engine.state.cards[source.object_id]
        ts = engine._next_zone_timestamp()
        engine.state.continuous_effects.append(
            ContinuousEffect(
                effect_id=f"test:strip-enchantment:{source.object_id}:{ts}",
                source_id=source.object_id,
                layer=Layer.TYPE,
                sublayer="4",
                timestamp=ts,
                operations=(ContinuousOperation("set_types", ("Artifact",), field="card_types"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.ZONE_OBJECT,
                applies=ObjectQuerySpec(zones=("battlefield",)),
                locked_objects=(ContinuousObjectIdentity(card.object_id, card.logical_object_id),),
            )
        )

    def test_hidden_predators_cr6034_rechecks_enchantment_on_resolution(self):
        # Negative: loses enchantment type while trigger is on the stack -> removed on resolution.
        game = self.session(926103)
        engine = game.engine
        source = self.add(engine, "Hidden Predators")
        self.assert_closed(game, source)
        self.prepare(game)
        self.add(engine, "Test Power 4 Creature", seat="B", ref="opp-power-4-neg")
        engine.state.pending_decision = None
        engine.turn_priority.grant_priority("A")
        engine.pump()
        self.assertEqual(1, self.trigger_count(game, source))
        self._strip_enchantment(engine, source)
        self.assertEqual(({"artifact"}, set()), engine._effective_type_parts(game.state.cards[source.object_id])[:2])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(any(
            event.code == "stack.trigger.removed"
            and event.details.get("reason") == "intervening_condition_false"
            for event in game.state.events
        ))
        self.assertEqual(({"artifact"}, set()), engine._effective_type_parts(game.state.cards[source.object_id])[:2])

        # Positive: stays an enchantment even after opponent's 4/4 leaves -> still animates on resolution.
        game = self.session(926104)
        engine = game.engine
        source = self.add(engine, "Hidden Predators")
        self.assert_closed(game, source)
        self.prepare(game)
        opp_four = self.add(engine, "Test Power 4 Creature", seat="B", ref="opp-power-4-pos")
        engine.state.pending_decision = None
        engine.turn_priority.grant_priority("A")
        engine.pump()
        self.assertEqual(1, self.trigger_count(game, source))
        engine.move_card(opp_four.object_id, "graveyard", log=False)
        self.assertIsNone(self.resolve(game))
        animated = game.state.cards[source.object_id]
        self.assertEqual(({"creature"}, {"beast"}), engine._effective_type_parts(animated)[:2])
        self.assertEqual((4, 4), (engine._numeric_stat(source.object_id, "power"),
                                  engine._numeric_stat(source.object_id, "toughness")))

    def test_veiled_crocodile_cr6034_rechecks_enchantment_on_resolution(self):
        # Negative: loses enchantment type while trigger is on the stack -> removed on resolution.
        game = self.session(926105)
        engine = game.engine
        source = self.add(engine, "Veiled Crocodile")
        self.assert_closed(game, source)
        self.prepare(game)
        for oid in list(game.state.players["B"].zones["hand"]):
            engine.move_card(oid, "library", log=False)
        engine.state.pending_decision = None
        engine.turn_priority.grant_priority("A")
        engine.pump()
        self.assertEqual(1, self.trigger_count(game, source))
        self._strip_enchantment(engine, source)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(any(
            event.code == "stack.trigger.removed"
            and event.details.get("reason") == "intervening_condition_false"
            for event in game.state.events
        ))
        self.assertEqual(({"artifact"}, set()), engine._effective_type_parts(game.state.cards[source.object_id])[:2])

        # Positive: stays an enchantment even after opponent B gets a card back -> still animates on resolution.
        game = self.session(926106)
        engine = game.engine
        source = self.add(engine, "Veiled Crocodile")
        self.assert_closed(game, source)
        self.prepare(game)
        moved = list(game.state.players["B"].zones["hand"])
        for oid in moved:
            engine.move_card(oid, "library", log=False)
        engine.state.pending_decision = None
        engine.turn_priority.grant_priority("A")
        engine.pump()
        self.assertEqual(1, self.trigger_count(game, source))
        engine.move_card(moved[0], "hand", log=False)
        self.assertIsNone(self.resolve(game))
        animated = game.state.cards[source.object_id]
        self.assertEqual(({"creature"}, {"crocodile"}), engine._effective_type_parts(animated)[:2])
        self.assertEqual((4, 4), (engine._numeric_stat(source.object_id, "power"),
                                  engine._numeric_stat(source.object_id, "toughness")))


class LifeLatentEnchantmentStateTriggerNativeTests(actions.InheritedNativeFixture, unittest.TestCase):
    LURKING_JACKALS = {
        "oracle_id": "e9e5e17a-95fc-41b7-af4f-aec4802960a0",
        "name": "Lurking Jackals",
        "mana_cost": "{B}",
        "cmc": 1.0,
        "type_line": "Enchantment",
        "oracle_text": (
            "When an opponent has 10 or less life, "
            "if this permanent is an enchantment, it becomes a 3/2 Jackal creature."
        ),
        "power": None,
        "toughness": None,
        "loyalty": None,
        "defense": None,
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "1999-06-07",
        "faces": [],
    }
    OPAL_AVENGER = {
        "oracle_id": "13a85c9f-f653-4d90-bea6-94022ee82527",
        "name": "Opal Avenger",
        "mana_cost": "{2}{W}",
        "cmc": 3.0,
        "type_line": "Enchantment",
        "oracle_text": (
            "When you have 10 or less life, "
            "if this permanent is an enchantment, it becomes a 3/5 Soldier creature."
        ),
        "power": None,
        "toughness": None,
        "loyalty": None,
        "defense": None,
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "1999-02-15",
        "faces": [],
    }

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        commander = "Generic Bound Commander"
        basics = "Generic Bound Plains"
        keep = [row for row in base["cards"] if row["name"] in {commander, basics}]
        legalities = keep[0]["legalities"]
        cards = [
            *keep,
            {**cls.LURKING_JACKALS, "legalities": legalities},
            {**cls.OPAL_AVENGER, "legalities": legalities},
        ]
        fixture = folder / "life-latent-enchantment-state-triggers.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        path = folder / "life-latent-enchantment-state-triggers.sqlite3"
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Life latent state triggers", [
            DeckEntry(commander, 1, "commander"), DeckEntry(basics, 30),
        ], [commander])

    @staticmethod
    def _strip_enchantment(engine, source):
        from quorune.continuous_effect_model import (
            ContinuousEffect,
            ContinuousEffectDuration,
            ContinuousEffectOrigin,
            ContinuousObjectIdentity,
            ContinuousOperation,
            Layer,
        )
        from quorune.object_predicate import ObjectQuerySpec

        card = engine.state.cards[source.object_id]
        ts = engine._next_zone_timestamp()
        engine.state.continuous_effects.append(
            ContinuousEffect(
                effect_id=f"test:strip-enchantment:{source.object_id}:{ts}",
                source_id=source.object_id,
                layer=Layer.TYPE,
                sublayer="4",
                timestamp=ts,
                operations=(ContinuousOperation("set_types", ("Artifact",), field="card_types"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.ZONE_OBJECT,
                applies=ObjectQuerySpec(zones=("battlefield",)),
                locked_objects=(ContinuousObjectIdentity(card.object_id, card.logical_object_id),),
            )
        )

    @staticmethod
    def _check_state(engine):
        engine.state.pending_decision = None
        engine.turn_priority.grant_priority("A")
        engine.pump()

    def test_life_latent_enchantment_compiler_contracts(self):
        from quorune.resolution_characteristic_model import INDEFINITE_SOURCE_ANIMATION_CAPABILITY
        from quorune.state_trigger_model import (
            CONTROLLER_LIFE_AT_MOST_VERSION,
            OPPONENT_LIFE_AT_MOST_VERSION,
            PublicStateTriggerSpec,
        )

        cases = (
            ("Lurking Jackals", OPPONENT_LIFE_AT_MOST_VERSION, "opponent-life-state-animation-v1", "Jackal", (3, 2)),
            ("Opal Avenger", CONTROLLER_LIFE_AT_MOST_VERSION, "controller-life-state-animation-v1", "Soldier", (3, 5)),
        )
        for name, version, template, subtype, pt in cases:
            with self.subTest(card=name):
                ir = compile_oracle_card(self.db.lookup(name), capability_registry=self.registry)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual("state.condition", node.event)
                self.assertEqual(template, node.template_id)
                self.assertIn("intervening_condition", node.runtime_coverage)
                self.assertIn(INDEFINITE_SOURCE_ANIMATION_CAPABILITY, node.capability_dependencies)
                spec = PublicStateTriggerSpec.from_condition(node.event_condition)
                self.assertEqual(version, spec.schema_version)
                self.assertEqual(10, spec.condition.amount)
                settings = node.effects[0]["characteristics"]["settings"]
                self.assertEqual([subtype], settings["creature_subtypes"])
                self.assertEqual(pt, (settings["base_power"], settings["base_toughness"]))

    def test_lurking_jackals_controls_persistence_cr6034_and_replay(self):
        game = self.session(927101)
        engine = game.engine
        source = self.add(engine, "Lurking Jackals")
        self.assert_closed(game, source)
        self.prepare(game)

        # Negative: opponent at 11 life and controller at 10 life do not trigger.
        game.state.players["A"].life = 10
        game.state.players["B"].life = 11
        self._check_state(engine)
        self.assertEqual(0, self.trigger_count(game, source))

        # Positive: opponent B at 10 life triggers and resolves into 3/2 Jackal (not enchantment).
        game.state.players["B"].life = 10
        self._check_state(engine)
        self.assertEqual(1, self.trigger_count(game, source))
        self.checkpoint(game)
        self.assertIsNone(self.resolve(game))
        animated = game.state.cards[source.object_id]
        self.assertEqual(({"creature"}, {"jackal"}), engine._effective_type_parts(animated)[:2])
        self.assertEqual((3, 2), (engine._numeric_stat(source.object_id, "power"),
                                  engine._numeric_stat(source.object_id, "toughness")))

        # Persistence: opponent life going back to 20 does not revert it.
        game.state.players["B"].life = 20
        self._check_state(engine)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertEqual(({"creature"}, {"jackal"}), engine._effective_type_parts(game.state.cards[source.object_id])[:2])
        self.checkpoint(game)
        before = authoritative_state_hash(game.state)
        game = self.replay(game, load=True)
        self.assertEqual(before, authoritative_state_hash(game.state))

        # CR 603.4 negative: strip enchantment while trigger is stacked -> removed on resolution.
        game = self.session(927102)
        engine = game.engine
        source = self.add(engine, "Lurking Jackals")
        self.assert_closed(game, source)
        self.prepare(game)
        game.state.players["B"].life = 10
        self._check_state(engine)
        self.assertEqual(1, self.trigger_count(game, source))
        self._strip_enchantment(engine, source)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(any(
            event.code == "stack.trigger.removed"
            and event.details.get("reason") == "intervening_condition_false"
            for event in game.state.events
        ))
        self.assertEqual(({"artifact"}, set()), engine._effective_type_parts(game.state.cards[source.object_id])[:2])

        # CR 603.4 positive: opponent heals to 20 while source stays an enchantment -> still animates.
        game = self.session(927103)
        engine = game.engine
        source = self.add(engine, "Lurking Jackals")
        self.assert_closed(game, source)
        self.prepare(game)
        game.state.players["B"].life = 10
        self._check_state(engine)
        self.assertEqual(1, self.trigger_count(game, source))
        game.state.players["B"].life = 20
        self.assertIsNone(self.resolve(game))
        self.assertEqual(({"creature"}, {"jackal"}), engine._effective_type_parts(game.state.cards[source.object_id])[:2])

    def test_opal_avenger_controls_persistence_cr6034_and_replay(self):
        game = self.session(927201)
        engine = game.engine
        source = self.add(engine, "Opal Avenger")
        self.assert_closed(game, source)
        self.prepare(game)

        # Negative: controller at 11 life and opponent at 10 life do not trigger.
        game.state.players["A"].life = 11
        game.state.players["B"].life = 10
        self._check_state(engine)
        self.assertEqual(0, self.trigger_count(game, source))

        # Positive: controller A at 10 life triggers and resolves into 3/5 Soldier (not enchantment).
        game.state.players["A"].life = 10
        self._check_state(engine)
        self.assertEqual(1, self.trigger_count(game, source))
        self.checkpoint(game)
        self.assertIsNone(self.resolve(game))
        animated = game.state.cards[source.object_id]
        self.assertEqual(({"creature"}, {"soldier"}), engine._effective_type_parts(animated)[:2])
        self.assertEqual((3, 5), (engine._numeric_stat(source.object_id, "power"),
                                  engine._numeric_stat(source.object_id, "toughness")))

        # Persistence: controller life going back to 20 does not revert it.
        game.state.players["A"].life = 20
        self._check_state(engine)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertEqual(({"creature"}, {"soldier"}), engine._effective_type_parts(game.state.cards[source.object_id])[:2])
        self.checkpoint(game)
        before = authoritative_state_hash(game.state)
        game = self.replay(game, load=True)
        self.assertEqual(before, authoritative_state_hash(game.state))

        # CR 603.4 negative: strip enchantment while trigger is stacked -> removed on resolution.
        game = self.session(927202)
        engine = game.engine
        source = self.add(engine, "Opal Avenger")
        self.assert_closed(game, source)
        self.prepare(game)
        game.state.players["A"].life = 10
        self._check_state(engine)
        self.assertEqual(1, self.trigger_count(game, source))
        self._strip_enchantment(engine, source)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(any(
            event.code == "stack.trigger.removed"
            and event.details.get("reason") == "intervening_condition_false"
            for event in game.state.events
        ))
        self.assertEqual(({"artifact"}, set()), engine._effective_type_parts(game.state.cards[source.object_id])[:2])

        # CR 603.4 positive: controller heals to 20 while source stays an enchantment -> still animates.
        game = self.session(927203)
        engine = game.engine
        source = self.add(engine, "Opal Avenger")
        self.assert_closed(game, source)
        self.prepare(game)
        game.state.players["A"].life = 10
        self._check_state(engine)
        self.assertEqual(1, self.trigger_count(game, source))
        game.state.players["A"].life = 20
        self.assertIsNone(self.resolve(game))
        self.assertEqual(({"creature"}, {"soldier"}), engine._effective_type_parts(game.state.cards[source.object_id])[:2])
