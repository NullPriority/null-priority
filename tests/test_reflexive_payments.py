from __future__ import annotations

"""CR 603.12: action payment precedes a distinct, targeted triggered ability."""

import unittest
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_granted_skulk import record
import test_bound_effect_programs as actions
import test_self_public_zone_casting as zone_actions


INTI_ATTACK = ('Whenever you attack, you may discard a card. When you do, put a +1/+1 counter '
    'on target attacking creature. It gains trample until end of turn.')
INTI_DISCARD = ('Whenever you discard one or more cards, exile the top card of your library. '
    'You may play that card until your next end step.')


class GroupedDiscardDamageShapeTests(unittest.TestCase):
    effect_text = (
        "Whenever you discard one or more cards, this creature deals that much damage to each opponent."
    )

    def test_grouped_discard_damage_requires_its_exact_player_and_untargeted_result(self):
        from dataclasses import replace

        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.discard_effect_origin import DISCARD_BATCH_CAPABILITY, DISCARD_BATCH_EVENT
        from quorune.oracle_ir import generated_programs
        from quorune.replacement.immutable import thaw_value
        from quorune.rules.discarded_card_exile import (
            discard_batch_damage_effect, discarded_card_exile_runtime_dependencies, read_controller_discard_count,
        )
        from test_fixed_query_keyword_grants import _NoRulingsDatabase

        registry = load_default_capability_registry()
        card = replace(record(self.effect_text, "Creature — Scout"), name="Quarry Herald")
        options = {"capability_registry": registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        spell, = generated_programs(_NoRulingsDatabase(), card, trust_level="trusted", **options)
        self.assertEqual(DISCARD_BATCH_EVENT, spell.event)
        self.assertEqual((discard_batch_damage_effect(),), tuple(thaw_value(spell.effects)))
        self.assertIn(DISCARD_BATCH_CAPABILITY, discarded_card_exile_runtime_dependencies(spell))
        bound = bind_semantic_program_runtime(spell, capability_registry=registry, profile="commander_review")
        self.assertTrue(bound["strict"], bound)
        for changes in (
            {"event": "card.discarded"},
            {"event_condition": {"field": "previous_controller", "op": "ne", "value": "$source.controller"}},
            {"target_schema": {"count": 1}},
            {"effects": [{**discard_batch_damage_effect(), "op": "damage"}]},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                discarded_card_exile_runtime_dependencies(replace(spell, **changes))
        for invalid in (
            {"previous_controller": "B"}, {"discard_count": True}, {"discard_count": 0},
            {"event": "card.discarded"},
        ):
            attempt = SimpleNamespace(controller="A", context={
                "previous_controller": "A", "event": DISCARD_BATCH_EVENT, "discard_count": 2, **invalid,
            })
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                read_controller_discard_count(attempt)


class GroupedDiscardDamageNativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.oracle_ir import register_generated_programs
        from quorune.semantics import SemanticRegistry

        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        folder = Path(cls.temporary.name)
        raw = folder / "original-grouped-discard.json"
        rows = (
            ("Quarry Herald", "Creature — Scout", GroupedDiscardDamageShapeTests.effect_text,
                {"power": "1", "toughness": "4"}),
            ("Stilled Ledger", "Instant", "Target player discards two cards.", {}),
            ("Quiet Archive", "Artifact", "", {}),
        )
        raw.write_text(json.dumps({
            "schema_version": 1, "fixture_kind": "public_exact-list_card_data",
            "source": "Original grouped discard damage and affected player witnesses", "rulings": [],
            "cards": [dict(oracle_id=f"00000000-aaaa-4000-8000-{233800 + index:012d}", name=name,
                type_line=kind, oracle_text=rules, mana_cost="{0}", cmc=0, layout="normal",
                released_at="2026-01-01", legalities={"commander": "legal"}, **extra)
                for index, (name, kind, rules, extra) in enumerate(rows)],
        }), encoding="utf-8")
        db_path = folder / "original-grouped-discard.sqlite3"
        build_fixture_database(raw, db_path)
        cls.db = CardDatabase(db_path)
        cls.addClassCleanup(cls.db.close)
        registry = load_default_capability_registry()
        cls.semantics = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(cls.db, cls.semantics, tuple(cls.db.iter_cards()), trust_level="provisional",
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
            capability_registry=registry, capability_profile="commander_review")

    def _game(self, scenario, *, own_hand=3):
        from quorune.engine import CommanderEngine, TURN_STEPS
        from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
        from quorune.projection import StateProjector
        from quorune.record import checkpoint_envelope
        from quorune.session import CommanderSession
        from quorune.turn_history_model import TurnHistory

        seats = ["A", "B", "C"]
        state = GameState(game_id="original-grouped-discard-" + scenario,
            config=GameConfig(auto_draw=False, auto_pass_empty_priority=False),
            players={seat: PlayerState(seat, seat) for seat in seats}, cards={}, deck_names={},
            commander_oracle_ids={}, turn_order=seats, current_turn=TurnEntry("group-turn", "A", False),
            last_normal_turn_player="A", turn_sequence=1, turn_history=TurnHistory(turn_sequence=1),
            started=True, active_player="A", phase="precombat_main", step="main",
            phase_index=TURN_STEPS.index(("precombat_main", "main")))
        engine = CommanderEngine(self.db, state, self.semantics)

        def add(name, ref, seat, zone):
            row = self.db.lookup(name, fuzzy=False)
            card = CardInstance(object_id=ref + "-physical", ref=ref, oracle_id=row.oracle_id,
                printed_name=row.name, owner=seat, controller=seat, zone=zone,
                zone_timestamp=engine._next_zone_timestamp(), known_to=seats[:] if zone == "battlefield" else [seat])
            state.cards[card.object_id] = card
            state.players[seat].zones[zone].append(card.object_id)
            return card

        observer = add("Quarry Herald", "observer", "A", "battlefield")
        for i in range(2):
            add("Stilled Ledger", f"discard-spell-{i}", "C", "hand")
        for seat, size in (("A", own_hand), ("B", 3)):
            for i in range(size):
                add("Quiet Archive", f"hand-{seat}-{i}", seat, "hand")
        engine._grant_priority("A")
        engine.pump()
        return CommanderSession(self.db, engine, StateProjector(self.db, state),
                                initial_checkpoint=checkpoint_envelope(state)), observer

    def _act(self, game, seat, **command):
        result = game.act(f"pilot:{seat}", command)
        self.assertTrue(result.ok, result.summary)

    def _until(self, game, condition):
        for _ in range(24):
            pending = game.state.pending_decision
            if condition(pending):
                return pending
            self.assertEqual("priority", pending.kind, pending.kind)
            self._act(game, pending.actors[0], action_id="pass")
        self.fail("The original discard did not reach its expected boundary")

    def _discard(self, game, target, index, count, *, reject_foreign=False):
        self._until(game, lambda pending: pending.actors == ["C"])
        self._act(game, "C", action_id=f"cast:discard-spell-{index}", targets=[target], pay="auto")
        origin = game.state.stack[-1].ref
        pending = self._until(game, lambda decision: decision.kind != "priority"
                              or not any(row.ref == origin for row in game.state.stack))
        if pending.kind != "priority":
            self.assertEqual([target], pending.actors)
            command = {"action_id": "choose", "cards": [f"hand-{target}-{i}" for i in range(count)]}
            if reject_foreign:
                before = authoritative_state_hash(game.state)
                rejected = game.act("pilot:C", command)
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
            self._act(game, target, **command)
        self.assertEqual(count, len(game.state.players[target].zones["graveyard"]))

    def _assert_life(self, game, count):
        self.assertEqual([40, 40-count, 40-count], [game.state.players[seat].life for seat in "ABC"])

    def _replay(self, game, name):
        from quorune.record import replay_record

        location = Path(self.temporary.name) / name
        game.save(location)
        result = replay_record(location, self.db, verify=True)
        self.assertTrue(result["ok"], result)
        self.assertEqual(authoritative_state_hash(game.state), result["final_state_hash"])

    def test_grouped_discard_damage_counts_actual_card_departures_rejects_other_player_and_replays(self):
        from quorune.discard_effect_origin import DISCARD_BATCH_EVENT

        for requested, actual in ((3, 2), (1, 1)):
            with self.subTest(cards_in_hand=requested):
                game, observer = self._game(f"committed-{actual}", own_hand=requested)
                self._discard(game, "A", 0, actual, reject_foreign=True)
                trigger, = (item for item in game.state.stack if item.source_object_id == observer.object_id)
                self.assertEqual((DISCARD_BATCH_EVENT, "A", actual),
                                 (trigger.context["event"], trigger.context["previous_controller"],
                                  trigger.context["discard_count"]))
                self.assertNotIn("hand-A-", json.dumps(trigger.context))
                self._replay(game, f"queued-{actual}")
                self._until(game, lambda pending: not game.state.stack)
                self._assert_life(game, actual)
                self._discard(game, "B", 1, 2)
                self._until(game, lambda pending: not game.state.stack)
                self._assert_life(game, actual)
                self._replay(game, f"completed-{actual}")

    def test_grouped_discard_damage_native_witness_kills_wrong_committed_amount(self):
        from unittest.mock import patch

        game, _ = self._game("wrong-amount")
        self._discard(game, "A", 0, 2)
        with patch("quorune.rules.discarded_card_exile.read_controller_discard_count", return_value=1) as mutant:
            self._until(game, lambda pending: not game.state.stack)
        self.assertTrue(mutant.called)
        self._assert_life(game, 1)
        with self.assertRaises(AssertionError):
            self._assert_life(game, 2)


class ReflexivePaymentCompilerTests(unittest.TestCase):
    def test_inti_binds_the_paid_attack_and_grouped_discard_to_independent_authority(self):
        from copy import deepcopy
        from quorune.discard_effect_origin import DISCARD_BATCH_CAPABILITY, DISCARD_BATCH_EVENT
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.discarded_card_exile import discarded_card_exile_runtime_dependencies
        from quorune.rules.reflexive_payment_shapes import (
            BOUND_DISCARD_ATTACK_CAPABILITY, reflexive_payment_parts, reflexive_payment_runtime_dependencies,
        )

        registry = load_default_capability_registry()
        source = record(INTI_ATTACK + '\n' + INTI_DISCARD, 'Legendary Creature — Human Knight')
        result = compile_oracle_card(source, capability_registry=registry, capability_profile='commander_review')
        self.assertEqual('exact', result.status, result.material_residuals)
        attack, impulse = result.faces[0].nodes
        self.assertIsNone(attack.target_schema)
        self.assertIsNone(impulse.target_schema)
        self.assertEqual(DISCARD_BATCH_EVENT, impulse.event)
        payment, child = reflexive_payment_parts(attack.effects[0])
        self.assertEqual(('discard', 1), (payment.kind, payment.amount))
        self.assertEqual('attacking', child.target_schema['combat_state'])
        self.assertEqual(['place_counters', 'grant_keyword_until_end_of_turn'], [effect['op'] for effect in child.effects])
        self.assertEqual(['$target.0', '$target.0'], [effect['card'] for effect in child.effects])
        self.assertIn(BOUND_DISCARD_ATTACK_CAPABILITY, attack.capability_dependencies)
        self.assertIn(DISCARD_BATCH_CAPABILITY, impulse.capability_dependencies)
        attack_program = SimpleNamespace(event=attack.event, event_condition=attack.event_condition,
            ability_id='trigger:inti-test', active_zone='battlefield', target_schema=None, cost_schema=None,
            handlers=(), coverage=attack.mechanics, effects=attack.effects)
        self.assertIn(BOUND_DISCARD_ATTACK_CAPABILITY, reflexive_payment_runtime_dependencies(attack_program))
        attack_program.event = 'card.discarded'
        with self.assertRaises(ValueError):
            reflexive_payment_runtime_dependencies(attack_program)
        impulse_program = SimpleNamespace(event=impulse.event, event_condition=impulse.event_condition,
            active_zone='battlefield', target_schema=None, cost_schema=None, handlers=(), effects=impulse.effects)
        self.assertEqual((DISCARD_BATCH_CAPABILITY,), discarded_card_exile_runtime_dependencies(impulse_program))
        impulse_program.effects = ({**impulse.effects[0], 'count': True},)
        with self.assertRaises(ValueError):
            discarded_card_exile_runtime_dependencies(impulse_program)
        for capability in (BOUND_DISCARD_ATTACK_CAPABILITY, DISCARD_BATCH_CAPABILITY):
            raw = json.loads((ROOT / 'quorune/rules/capability-registry.json').read_bytes())
            next(row for row in raw['capabilities'] if row['id'] == capability).update(
                status='blocked', blockers=['Withdrawn focused ownership'])
            blocked = CapabilityRegistry(raw)
            blocked.mark_evidence_verified(registry.evidence_fingerprint)
            self.assertNotEqual('exact', compile_oracle_card(source, capability_registry=blocked,
                capability_profile='commander_review').status)
        for text in (INTI_ATTACK.replace('Whenever you attack', 'Whenever this creature enters'),
                INTI_ATTACK.replace('target attacking creature', 'target creature'),
                INTI_DISCARD.replace('until your next end step', 'this turn')):
            self.assertNotEqual('exact', compile_oracle_card(record(text, 'Creature — Human'),
                capability_registry=registry, capability_profile='commander_review').status)
        altered = deepcopy(attack.effects[0])
        altered['reflexive_program']['effects'][0]['amount'] = True
        with self.assertRaises(ValueError):
            reflexive_payment_parts(altered)

    def test_inti_batch_projection_groups_actual_discarders_without_card_data(self):
        from quorune.discard_effect_origin import DISCARD_BATCH_CAPABILITY, DISCARD_BATCH_EVENT
        from quorune.zone_trigger_events import ZoneTransitionKind
        from quorune.zone_trigger_processing import dispatch_committed_discard_groups

        dispatched = []
        subscriber = SimpleNamespace(capability_dependencies=(DISCARD_BATCH_CAPABILITY,))
        host = SimpleNamespace(semantics=SimpleNamespace(programs_for_event=lambda _: (subscriber,)),
            _dispatch_semantic_event=lambda event, context, trigger_batch: dispatched.append((event, context, trigger_batch)))
        def moved(owner, destination, kind=ZoneTransitionKind.DISCARD):
            return SimpleNamespace(owner=owner, origin='hand', destination=destination, transition_kind=kind)
        collected = []
        dispatch_committed_discard_groups(host, (moved('A', 'graveyard'), moved('A', 'exile'),
            moved('B', 'graveyard'), moved('C', 'hand'), moved('D', 'exile', ZoneTransitionKind.ORDINARY)),
            trigger_batch=collected)
        self.assertEqual([(DISCARD_BATCH_EVENT, {'previous_controller': 'A', 'discard_count': 2}, collected),
            (DISCARD_BATCH_EVENT, {'previous_controller': 'B', 'discard_count': 1}, collected)], dispatched)
        dispatch_committed_discard_groups(host, (moved('A', 'graveyard'),), trigger_batch=collected)
        self.assertEqual((DISCARD_BATCH_EVENT, {'previous_controller': 'A', 'discard_count': 1}, collected), dispatched[-1])

    def test_paired_entry_and_step_allow_a_local_linked_target(self):
        from quorune.rules.event_subscriptions import FixedEventSubscriptionSet

        head = "When this enchantment enters and at the beginning of your end step, "
        body = ("you may pay {1}{W}. When you do, exile target creature you control, "
                "then return that card to the battlefield under its owner's control.")
        registry = load_default_capability_registry()
        ir = compile_oracle_card(record(head + body, "Enchantment"), capability_registry=registry,
                                 capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node = ir.faces[0].nodes[0]
        subscriptions = FixedEventSubscriptionSet.from_condition(node.event_condition)
        self.assertEqual(("permanent.enter", "step.begin"), tuple(child.event for child in subscriptions.subscriptions))
        self.assertIsNone(node.target_schema)
        self.assertIsNotNone(node.effects[0]["reflexive_program"]["target_schema"])
        unsupported = compile_oracle_card(record(head + "put a +1/+1 counter on that creature.", "Enchantment"),
                                          capability_registry=registry, capability_profile="commander_review")
        self.assertNotEqual("exact", unsupported.status)

    def test_deferred_program_preserves_child_binding_and_rejects_malformed_payloads(self):
        from copy import deepcopy
        from quorune.oracle_ir import _contextual_effect_templates
        from quorune.reflexive_trigger_model import ReflexiveTriggerProgram
        from quorune.semantic_runtime.values import resolve_semantic_value
        fixed, _triggered = _contextual_effect_templates(True, ('creature',), None)
        compiled = fixed('Target player draws two cards.', card_name='Fixture')
        program = ReflexiveTriggerProgram(effects=compiled[1], target_schema=compiled[2], mechanic_ids=compiled[3])
        raw = program.to_dict()
        parent = SimpleNamespace(controller='A', targets=['WRONG-PARENT'], context={})
        self.assertEqual(raw, resolve_semantic_value(None, raw, parent))
        child = SimpleNamespace(controller='A', targets=['C'], context={})
        self.assertEqual('C', resolve_semantic_value(None, raw['effects'][0]['player'], child))
        self.assertEqual(program, ReflexiveTriggerProgram.from_dict(json.loads(json.dumps(raw))))
        for field, value in (('schema_version', True), ('effects', []), ('target_schema', {}), ('extra', 1)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                ReflexiveTriggerProgram.from_dict({**raw, field: value})
        altered = deepcopy(raw); altered['effects'][0]['player'] = '$context.target'
        with self.assertRaises(ValueError):
            ReflexiveTriggerProgram.from_dict(altered)
        from quorune.rules.reflexive_payment_shapes import reflexive_program_capabilities
        altered = deepcopy(raw); altered['effects'][0]['op'] = 'unrepresented_draw_operation'
        self.assertEqual((), reflexive_program_capabilities(ReflexiveTriggerProgram.from_dict(altered)))
        from quorune.reflexive_trigger_model import QueueReflexiveTriggerIntent
        from quorune.replacement.immutable import FrozenMap
        from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceFrame, SemanticChoiceCompletion
        from quorune.semantic_choices.completed_choice import encode_remaining_completion, decode_remaining_completion
        continuation = SemanticChoiceContinuation(handler_id='choice.payment.optional-fixed-effect.v1', handler_version=1,
            stack_ref='parent-frame', effect=FrozenMap({'op':'offer_optional_mana_payment'}), remaining=(),
            destination=None, note='', semantic_frame=SemanticChoiceFrame(semantic_program_id='fixture:trigger',
                semantic_program_version=1, stack_object='parent-frame', instruction_pointer=0, controller='A'))
        completion = SemanticChoiceCompletion(intents=(QueueReflexiveTriggerIntent(controller='A',
            parent_stack_ref='parent-frame', program=FrozenMap(raw)),))
        encoded = encode_remaining_completion(continuation, 'A', {}, completion, 0)
        restored = decode_remaining_completion(json.loads(json.dumps(encoded)))
        self.assertEqual(completion.intents, restored[3].intents)

    def test_reflexive_payment_defers_the_complete_typed_body_and_its_targets(self):
        registry = load_default_capability_registry()
        for cost in ('pay {1}{R}', 'pay 2 life', 'pay {E}{E}', 'discard a card', 'sacrifice a creature'):
            text = 'When this creature enters, you may ' + cost + ". When you do, target creature can't block this turn."
            with self.subTest(cost=cost):
                ir = compile_oracle_card(record(text, 'Creature — Human'), capability_registry=registry,
                    capability_profile='commander_review')
                self.assertEqual('exact', ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertIsNone(node.target_schema)
                self.assertEqual(1, len(node.effects))
                effect = node.effects[0]
                self.assertEqual(4, effect['schema_version'])
                self.assertEqual('reflexive_trigger_program', effect['reflexive_program']['kind'])
                self.assertEqual('$target.0', effect['reflexive_program']['effects'][0]['card'])
                self.assertIsNotNone(effect['reflexive_program']['target_schema'])
                self.assertIn('trigger.reflexive.fixed_action_result', node.capability_dependencies)
        from quorune.rules.capabilities import CapabilityRegistry
        raw = json.loads((ROOT / 'quorune/rules/capability-registry.json').read_text(encoding='utf-8'))
        next(cap for cap in raw['capabilities'] if cap['id']=='trigger.reflexive.fixed_action_result').update(
            status='blocked', blockers=['withdrawn'])
        ir = compile_oracle_card(record(text, 'Creature — Human'), capability_registry=CapabilityRegistry(raw),
            capability_profile='commander_review')
        self.assertNotEqual('exact', ir.status)

    def test_reflexive_sacrifice_roles_and_withdrawn_cost_owners(self):
        from copy import deepcopy
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.reflexive_payment_shapes import reflexive_payment_runtime_dependencies

        registry = load_default_capability_registry()
        source_text = ("Whenever this creature deals combat damage to a player, you may sacrifice it. "
                       "When you do, destroy target artifact or enchantment.")
        selected_text = ("When this creature enters, you may sacrifice a creature or Vehicle. "
                         "When you do, destroy target artifact an opponent controls.")
        cases = (
            (source_text, "cost.sacrifice.fixed_source_resolution"),
            (selected_text, "state_query.permanent.receiver_union"),
        )
        for text, capability in cases:
            with self.subTest(capability=capability):
                card = record(text, "Creature — Human")
                ir = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertIsNone(node.target_schema)
                self.assertIsNotNone(node.effects[0]["reflexive_program"]["target_schema"])
                program = SimpleNamespace(effects=node.effects, target_schema=None, coverage=node.mechanics,
                                          active_zone=node.active_zone, ability_id="trigger:fixture")
                self.assertIn(capability, reflexive_payment_runtime_dependencies(program))
                altered = deepcopy(node.effects[0])
                if capability == "cost.sacrifice.fixed_source_resolution":
                    self.assertEqual("$source.zone_object", altered["payment"]["source_ref"])
                    altered["payment"]["source_ref"] = "$target.0"
                    program.active_zone = "graveyard"
                    with self.assertRaises(ValueError):
                        reflexive_payment_runtime_dependencies(program)
                    program.active_zone = "battlefield"
                else:
                    branches = altered["payment"]["predicate"]["any_of"]
                    self.assertEqual(["creature"], branches[0]["types_all"])
                    self.assertEqual(["vehicle"], branches[1]["subtypes_all"])
                    branches[1]["subtypes_all"] = ["equipment"]
                program.effects = (altered,)
                with self.assertRaises(ValueError):
                    reflexive_payment_runtime_dependencies(program)
                value = json.loads((ROOT / "quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
                blocked = next(row for row in value["capabilities"] if row["id"] == capability)
                blocked.update(status="blocked", blockers=["withdrawn sacrifice authority"])
                custom = CapabilityRegistry(value)
                custom.mark_evidence_verified("0" * 64)
                self.assertNotEqual("exact", compile_oracle_card(
                    card, capability_registry=custom, capability_profile="commander_review",
                ).status)
        ambiguous = source_text.replace("this creature deals", "a creature an opponent controls deals")
        self.assertNotEqual("exact", compile_oracle_card(
            record(ambiguous, "Creature — Human"), capability_registry=registry, capability_profile="commander_review",
        ).status)

    def test_repeat_negative_and_ambiguous_paid_object_forms_stay_residual(self):
        registry = load_default_capability_registry()
        for body in ('you may pay {1} any number of times. When you pay this cost one or more times, draw a card.',
                     'you may pay {1}. When you do not, draw a card.',
                     'you may sacrifice a creature. When you do, draw cards equal to its power.'):
            ir = compile_oracle_card(record('When this creature enters, ' + body, 'Creature — Human'),
                capability_registry=registry, capability_profile='commander_review')
            self.assertNotEqual('exact', ir.status)
            self.assertTrue(ir.material_residuals)

    def test_occurrence_child_has_its_own_schema_and_rejects_extra_event_references(self):
        from copy import deepcopy
        from quorune.reflexive_trigger_model import ReflexiveTriggerProgram
        from quorune.replacement.immutable import thaw_value

        text = "Whenever another creature you control enters, you may pay {2}. When you do, that creature deals damage equal to its power to target creature."
        ir = compile_oracle_card(record(text, "Creature — Human"), capability_registry=load_default_capability_registry(),
                                 capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node = ir.faces[0].nodes[0]
        self.assertIsNone(node.target_schema)
        payload = thaw_value(node.effects[0]["reflexive_program"])
        self.assertEqual(2, payload["schema_version"])
        self.assertEqual(["creature"], payload["target_schema"]["types_any"])
        self.assertEqual("$target.0", payload["effects"][0]["target"])
        with self.assertRaises(ValueError):
            ReflexiveTriggerProgram.from_dict({**payload, "schema_version": 1})
        forged = deepcopy(payload)
        forged["effects"][0]["target"] = "$context.card"
        with self.assertRaises(ValueError):
            ReflexiveTriggerProgram.from_dict(forged)


    def test_selected_reflexive_sacrifice_rejects_a_forged_paid_power_binding(self):
        from quorune.compiler.fixed_effect_payment_templates import fixed_effect_payment_spec
        from quorune.reflexive_trigger_model import (
            QueueReflexiveTriggerIntent, ReflexivePaidCreatureSnapshot, ReflexiveTriggerProgram,
            SELECTED_REFLEXIVE_SACRIFICE_CAPABILITY,
        )
        from quorune.replacement.immutable import FrozenMap, thaw_value
        from quorune.rules.reflexive_payment_shapes import (
            reflexive_payment_parts, reflexive_program_capabilities, validate_reflexive_paid_power_scope,
        )
        from quorune.scalar_effect_amount_model import PaidCreatureStatSnapshot
        from quorune.semantic_choices.completed_choice import decode_remaining_completion, encode_remaining_completion
        from quorune.semantic_choices.model import (
            SemanticChoiceCompletion, SemanticChoiceContinuation, SemanticChoiceFrame,
        )

        registry = load_default_capability_registry()
        text = ("When this creature enters, you may sacrifice another creature. "
                "When you do, this creature deals damage equal to that creature's power to any target.")
        ir = compile_oracle_card(record(text, 'Creature \u2014 Human'), capability_registry=registry,
                                 capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        parent = thaw_value(ir.faces[0].nodes[0].effects[0])
        payment, child = reflexive_payment_parts(parent)
        self.assertEqual('$source.zone_object', payment.predicate.exclude_ref)
        self.assertTrue(reflexive_program_capabilities(child))
        detached = child.to_dict()['effects']
        with self.assertRaisesRegex(ValueError, 'requires its selected-sacrifice child'):
            validate_reflexive_paid_power_scope(detached, detached, (SELECTED_REFLEXIVE_SACRIFICE_CAPABILITY,))
        malformed = child.to_dict()
        malformed['effects'][0]['target'] = '$target.1'
        self.assertEqual((), reflexive_program_capabilities(ReflexiveTriggerProgram.from_dict(malformed)))
        with self.assertRaises(ValueError):
            ReflexiveTriggerProgram.from_dict({**child.to_dict(), 'schema_version': 2})
        token_price = fixed_effect_payment_spec('sacrifice a token').to_dict()
        with self.assertRaisesRegex(ValueError, 'creature sacrifice predicate'):
            reflexive_payment_parts({**parent, 'payment': token_price})
        unsupported = compile_oracle_card(record(text.replace('another creature', 'a token'), 'Creature \u2014 Human'),
                                          capability_registry=registry, capability_profile='commander_review')
        self.assertNotEqual('exact', unsupported.status)

        continuation = SemanticChoiceContinuation(handler_id='choice.payment.optional-fixed-effect.v1',
            handler_version=1, stack_ref='parent', effect=FrozenMap(parent), remaining=(),
            destination=None, note='', semantic_frame=SemanticChoiceFrame(semantic_program_id='fixture:trigger',
                semantic_program_version=1, stack_object='parent', instruction_pointer=0, controller='A'))
        receipt = ReflexivePaidCreatureSnapshot(PaidCreatureStatSnapshot('paid-incarnation', -2, 4), ('giant',))
        intent = QueueReflexiveTriggerIntent('A', 'parent', FrozenMap(child.to_dict()), receipt)
        completed = SemanticChoiceCompletion(intents=(intent,))
        frozen = encode_remaining_completion(continuation, 'A', {'cards': ['paid-ref']}, completed, 0)
        restored = decode_remaining_completion(json.loads(json.dumps(frozen)))
        self.assertEqual(completed.intents, restored[3].intents)


class ReflexivePaymentRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = actions.BoundEffectProgramRuntimeTests.session
    add = actions.BoundEffectProgramRuntimeTests.add
    checkpoint = actions.BoundEffectProgramRuntimeTests.checkpoint
    resolve = actions.BoundEffectProgramRuntimeTests.resolve
    resolve_top = InheritedNativeFixture.resolve_top
    replay = actions.BoundEffectProgramRuntimeTests.replay
    prepare = zone_actions.SelfPublicZoneRuntimeTests.prepare
    cast = zone_actions.SelfPublicZoneRuntimeTests.cast
    assert_closed = zone_actions.SelfPublicZoneRuntimeTests.assert_closed

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name).resolve() / 'reflexive-payments.sqlite3'
        build_fixture_database([ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/reflexive-payment-cards.json',
            ROOT / 'tests/fixtures/event-player-subject-cards.json'], path)
        cls.db = CardDatabase(path); cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Reflexive payment witness', [DeckEntry('Generic Bound Commander', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 30)], ['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):
        cls.db.close(); cls.temporary.cleanup()

    def advance_to(self, session, kind):
        for _ in range(64):
            session.engine.pump()
            decision = session.state.pending_decision
            if decision.kind == kind:
                return decision
            self.assertEqual('priority', decision.kind)
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        self.fail('Decision did not arrive: ' + kind)

    def choose(self, session, actor='A', **response):
        accepted = session.act('pilot:' + actor, {'action_id': 'choose', **response})
        self.assertTrue(accepted.ok, accepted.summary)

    def pay_for_targeted_child(self, session):
        parent = session.state.stack[-1]
        self.assertFalse(parent.targets)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.choose(session, pay=True)
        self.assertEqual("semantic.target", session.state.pending_decision.kind)
        child = session.state.stack[-1]
        self.assertEqual(parent.ref, child.context["reflexive_parent"])
        self.assertNotIn(parent.ref, [item.ref for item in session.state.stack])
        return child

    def test_original_reflexive_sacrifices_validate_selected_permanent_before_target(self):
        for name in ("Gastal Blockbuster", "General Traag, Heart of Stone"):
            with self.subTest(card=name):
                is_gastal = name == "Gastal Blockbuster"
                session = self.session(603_125_100 + is_gastal)
                engine = session.engine
                source = self.add(engine, name, zone="hand")
                vehicle = self.add(engine, "Sky Skiff")
                opposing_vehicle = self.add(engine, "Sky Skiff", seat="B", ref="opposing-skiff")
                plain_artifact = self.add(engine, "Sol Ring")
                opposing_body = self.add(engine, "Generic Bound Body", seat="B")
                for card in (source, vehicle, opposing_vehicle, plain_artifact, opposing_body):
                    self.assert_closed(session, card)
                self.prepare(session, mana={"C": 6, "R": 3})
                self.checkpoint(session)
                self.cast(session, "A", source)
                self.assertEqual("semantic.choice", self.resolve(session).kind)
                parent = session.state.stack[-1]
                self.assertFalse(parent.targets)
                before = authoritative_state_hash(session.state)
                for ineligible in (opposing_vehicle, plain_artifact if is_gastal else source):
                    self.assertFalse(session.act("pilot:A", {"action_id": "choose", "cards": [ineligible.ref]}).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                session = self.replay(session, load=True)
                self.choose(session, cards=[vehicle.ref])
                self.assertEqual("graveyard", session.state.cards[vehicle.object_id].zone)
                self.assertEqual("semantic.target", session.state.pending_decision.kind)
                self.assertEqual(parent.ref, session.state.stack[-1].context["reflexive_parent"])
                target = opposing_vehicle if is_gastal else opposing_body
                self.choose(session, targets=[target.ref])
                self.assertIsNone(self.resolve(session))
                if is_gastal:
                    self.assertEqual("graveyard", session.state.cards[target.object_id].zone)
                else:
                    self.assertEqual(4, session.state.cards[target.object_id].marked_damage)
                self.assertEqual("battlefield", session.state.cards[source.object_id].zone)
                self.replay(session, load=True)

    def test_original_falcon_sacrifice_uses_original_incarnation(self):
        for returned in (False, True):
            with self.subTest(returned=returned):
                session = self.session(603_125_110 + returned)
                engine = session.engine
                source = self.add(engine, "The Falcon, Airship Restored", seat="B")
                engine.change_control(source.object_id, "A")
                source.acquired_control_turn_count = -1
                crew = self.add(engine, "Generic Bound Body")
                grave = self.add(engine, "Generic Bound Body", zone="graveyard", ref="falcon-graveyard-target")
                self.add(engine, "Wind Drake", seat="B")
                self.add(engine, "Generic Bound Plains")
                blink = self.add(engine, "Cloudshift", zone="hand") if returned else None
                self.assert_closed(session, source)
                if blink is not None:
                    self.assert_closed(session, blink)
                self.prepare(session)
                self.checkpoint(session)
                actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offer, = (row for row in actions if row["id"].startswith(f"activate:{source.ref}:")
                          and any(cost["k"] == "crew" for cost in row.get("cost_summary", {}).get("choose_cost", [])))
                crewed = session.act("pilot:A", {"action_id": offer["id"], "cost_cards": [crew.ref]})
                self.assertTrue(crewed.ok, crewed.summary)
                self.assertIsNone(self.resolve(session))
                self.advance_to(session, "combat.attackers")
                attacked = session.act("pilot:A", {"action_id": "attack", "attackers": {source.ref: "B"}})
                self.assertTrue(attacked.ok, attacked.summary)
                self.advance_to(session, "combat.blockers")
                blocks = session.act("pilot:B", {"action_id": "block", "blocks": {}})
                self.assertTrue(blocks.ok, blocks.summary)
                for _ in range(24):
                    if session.state.stack and session.state.stack[-1].source_object_id == source.object_id:
                        break
                    self.assertEqual("priority", session.state.pending_decision.kind)
                    self.assertTrue(session.act(session.pending_principals()[0], {"action_id": "pass"}).ok)
                else:
                    self.fail("Combat damage did not put the Falcon's trigger on the stack")
                parent = session.state.stack[-1]
                self.assertFalse(parent.targets)
                original_incarnation = session.state.cards[source.object_id].logical_object_id
                if blink is not None:
                    self.cast(session, "A", blink, [source.ref])
                    self.resolve_top(session)
                    current = session.state.cards[source.object_id]
                    self.assertNotEqual(original_incarnation, current.logical_object_id)
                    self.assertEqual(("A", "battlefield"), (current.controller, current.zone))
                decision = self.resolve(session)
                if returned:
                    if decision is not None:
                        self.assertEqual("semantic.choice", decision.kind)
                        before = authoritative_state_hash(session.state)
                        self.assertFalse(session.act("pilot:A", {"action_id": "choose", "cards": [source.ref]}).ok)
                        self.assertEqual(before, authoritative_state_hash(session.state))
                        self.choose(session, cards=[])
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual("battlefield", session.state.cards[source.object_id].zone)
                    self.assertEqual("graveyard", session.state.cards[grave.object_id].zone)
                else:
                    self.assertEqual("semantic.choice", decision.kind)
                    self.choose(session, cards=[source.ref])
                    self.assertIn(source.object_id, session.state.players["B"].zones["graveyard"])
                    self.assertEqual("semantic.target", session.state.pending_decision.kind)
                    self.assertEqual(parent.ref, session.state.stack[-1].context["reflexive_parent"])
                    self.choose(session, targets=[grave.ref])
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual("battlefield", session.state.cards[grave.object_id].zone)
                self.replay(session, load=True)

    def test_actual_labyrinth_creates_targeted_response_window_after_payment_and_can_be_countered(self):
        for counter in (False, True):
            with self.subTest(counter=counter):
                session = self.session(400001 + counter); engine = session.engine
                source = self.add(engine, 'Labyrinth Adversary', zone='hand', ref='actual-reflexive-adversary')
                attacker = self.add(engine, 'Generic Bound Body', ref='reflexive-attacker')
                blocker = self.add(engine, 'Generic Bound Body', seat='B', ref='reflexive-blocker')
                self.add(engine, 'Generic Bound Body', seat='B', ref='other-legal-blocker')
                stifle = self.add(engine, 'Stifle', seat='B', zone='hand', ref='actual-reflexive-counter')
                first_mana = self.add(engine, 'Mountain', ref='reflexive-payment-first-land')
                second_mana = self.add(engine, 'Mountain', ref='reflexive-payment-second-land')
                self.add(engine, 'Island', seat='B', ref='reflexive-counter-land')
                private = self.add(engine, 'Generic Bound Growth', seat='D', zone='hand', ref='reflexive-private')
                self.assert_closed(session, source); self.assert_closed(session, stifle)
                self.prepare(session, mana={'C': 6, 'R': 4})
                self.checkpoint(session); self.cast(session, 'A', source); self.resolve(session)
                self.advance_to(session, 'combat.attackers')
                accepted = session.act('pilot:A', {'action_id': 'attack', 'attackers': {attacker.ref: 'B'}})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual('semantic.choice', self.resolve(session).kind)
                parent = session.state.stack[-1]
                self.assertFalse(parent.targets)
                parent_ref = parent.ref
                session = self.replay(session, load=True)
                self.choose(session, pay=True)
                self.assertEqual('semantic.target', session.state.pending_decision.kind)
                self.assertTrue(session.state.cards[first_mana.object_id].tapped)
                self.assertTrue(session.state.cards[second_mana.object_id].tapped)
                child = session.state.stack[-1]
                self.assertEqual(parent_ref, child.context['reflexive_parent'])
                self.assertNotEqual(parent_ref, child.ref)
                self.assertFalse(any(item.ref == parent_ref for item in session.state.stack))
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act('pilot:B', {'action_id': 'choose', 'targets': [blocker.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                session = self.replay(session, load=True)
                self.choose(session, targets=[blocker.ref])
                if counter:
                    self.cast(session, 'B', stifle, [child.ref])
                self.resolve(session)
                self.advance_to(session, 'combat.blockers')
                before = authoritative_state_hash(session.state)
                result = session.act('pilot:B', {'action_id': 'block', 'blocks': {blocker.ref: attacker.ref}})
                self.assertEqual(counter, result.ok, result.summary)
                if not counter:
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    self.assertTrue(session.act('pilot:B', {'action_id': 'block', 'blocks': {}}).ok)
                for viewer in 'ABC':
                    self.assertNotIn(private.ref, json.dumps(session.packet('pilot:' + viewer, full=True)))
                self.replay(session, load=True)

    def test_source_sacrifice_retains_locked_controller_incarnation_and_private_draw_target(self):
        for steal in (False, True):
            with self.subTest(steal=steal):
                session = self.session(400010 + steal); engine = session.engine
                source = self.add(engine, 'Generic Reflexive Sacrifice', zone='hand', ref='self-sacrifice-reflexive')
                payment = self.add(engine, 'Generic Bound Body', ref='other-sacrifice-cost') if steal else source
                control = self.add(engine, 'Generic Event Subject Control', seat='D', zone='hand', ref='reflexive-control-change') if steal else None
                self.assert_closed(session, source); self.prepare(session)
                engine.state.players['D'].mana_pool['W'] = 1
                self.checkpoint(session); self.cast(session, 'A', source)
                if steal:
                    for _ in range(16):
                        if session.state.stack[-1].kind == 'triggered_ability':
                            break
                        self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
                    else:
                        self.fail('Original source entry did not create its parent trigger')
                    self.cast(session, 'D', control, [source.ref])
                self.assertEqual('semantic.choice', self.resolve(session).kind)
                source = session.state.cards[source.object_id]; original_identity = source.logical_object_id
                self.assertEqual('D' if steal else 'A', source.controller)
                before_hands = {seat: len(player.zones['hand']) for seat, player in session.state.players.items()}
                session = self.replay(session, load=True)
                self.choose(session, cards=[session.state.cards[payment.object_id].ref])
                self.assertEqual('graveyard', session.state.cards[payment.object_id].zone)
                self.assertEqual('semantic.target', session.state.pending_decision.kind)
                child = session.state.stack[-1]
                self.assertEqual('A', child.controller)
                self.assertEqual(original_identity, child.context['source_logical_object_id'])
                if not steal:
                    self.assertNotEqual(original_identity, session.state.cards[source.object_id].logical_object_id)
                session = self.replay(session, load=True); self.choose(session, targets=['C']); self.resolve(session)
                for seat in 'ABCD':
                    self.assertEqual(before_hands[seat] + (2 if seat == 'C' else 0), len(session.state.players[seat].zones['hand']))
                drawn = [session.state.cards[oid].ref for oid in session.state.players['C'].zones['hand'][-2:]]
                for viewer in 'ABD':
                    packet = json.dumps(session.packet('pilot:' + viewer, full=True))
                    for ref in drawn:
                        self.assertNotIn(ref, packet)
                self.replay(session, load=True)

    def test_spell_source_finishes_before_reflexive_target_selection_and_keeps_its_identity(self):
        session = self.session(400030); engine = session.engine
        source = self.add(engine, 'Generic Reflexive Spell', zone='hand', ref='reflexive-spell-source')
        self.assert_closed(session, source); self.prepare(session); self.checkpoint(session)
        self.cast(session, 'A', source)
        self.assertEqual('semantic.choice', self.resolve(session).kind)
        old_identity = session.state.cards[source.object_id].logical_object_id
        session = self.replay(session, load=True); self.choose(session, pay=True)
        self.assertEqual('graveyard', session.state.cards[source.object_id].zone)
        self.assertEqual(38, session.state.players['A'].life)
        self.assertEqual('semantic.target', session.state.pending_decision.kind)
        child = session.state.stack[-1]
        self.assertEqual(source.object_id, child.source_object_id)
        self.assertEqual(old_identity, child.context['source_logical_object_id'])
        hand = len(session.state.players['D'].zones['hand'])
        session = self.replay(session, load=True); self.choose(session, targets=['D']); self.resolve(session)
        self.assertEqual(hand + 1, len(session.state.players['D'].zones['hand']))
        self.replay(session, load=True)

    def test_no_legal_child_target_does_not_suppress_or_refund_payment_and_decline_creates_no_child(self):
        for pay, mana in ((False, 2), (True, 2), (False, 0)):
            with self.subTest(pay=pay, mana=mana):
                session = self.session(400020 + mana + pay); engine = session.engine
                source = self.add(engine, 'Generic Reflexive Tap', zone='hand', ref='no-child-target')
                self.assert_closed(session, source); self.prepare(session, mana={'C': mana}); self.checkpoint(session)
                self.cast(session, 'A', source)
                self.assertEqual('semantic.choice', self.resolve(session).kind)
                session = self.replay(session, load=True)
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act('pilot:B', {'action_id': 'choose', 'pay': True}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                if not mana:
                    self.assertFalse(session.act('pilot:A', {'action_id': 'choose', 'pay': True}).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                self.choose(session, pay=pay); self.resolve(session)
                self.assertFalse(session.state.stack)
                self.assertEqual(mana - int(pay), session.state.players['A'].mana_pool['C'])
                self.replay(session, load=True)

    def test_actual_final_saga_chapter_discards_before_selecting_that_card_as_a_new_target(self):
        session = self.session(400040); engine = session.engine
        saga = self.add(engine, 'Awaken the Honored Dead', zone='hand', ref='actual-reflexive-saga')
        destroy = self.add(engine, 'Generic Bound Body', seat='B', ref='first-saga-target')
        discard = self.add(engine, 'Generic Bound Body', zone='hand', ref='third-chapter-discard-then-target')
        private = self.add(engine, 'Generic Bound Growth', zone='hand', ref='saga-private-hand-control')
        first_lore = self.add(engine, 'Generic Reflexive Lore', zone='hand', ref='second-chapter-lore')
        final_lore = self.add(engine, 'Generic Reflexive Lore', zone='hand', ref='final-chapter-lore')
        self.assert_closed(session, saga); self.prepare(session, mana={'B': 1, 'G': 1, 'U': 1}); self.checkpoint(session)
        self.cast(session, 'A', saga)
        self.assertEqual('semantic.target', self.resolve(session).kind)
        self.choose(session, targets=[destroy.ref]); self.resolve(session)
        library_before = len(session.state.players['A'].zones['library'])
        self.cast(session, 'A', first_lore, [saga.ref]); self.resolve(session)
        self.assertEqual(2, session.state.cards[saga.object_id].counters['lore'])
        self.assertEqual(library_before - 3, len(session.state.players['A'].zones['library']))
        self.cast(session, 'A', final_lore, [saga.ref])
        decision = self.resolve(session)
        self.assertIsNotNone(decision, {'zone':session.state.cards[saga.object_id].zone,
            'counters':dict(session.state.cards[saga.object_id].counters),
            'stack':[(item.kind,item.label,item.semantic_key) for item in session.state.stack],
            'decision':session.state.pending_decision.kind})
        self.assertEqual('semantic.choice', decision.kind)
        self.assertEqual('battlefield', session.state.cards[saga.object_id].zone)
        identity = session.state.cards[saga.object_id].logical_object_id
        for viewer in 'BCD':
            self.assertNotIn(private.ref, json.dumps(session.packet('pilot:' + viewer, full=True)))
        session = self.replay(session, load=True)
        self.choose(session, cards=[discard.ref])
        self.assertEqual('semantic.target', session.state.pending_decision.kind)
        self.assertEqual('graveyard', session.state.cards[saga.object_id].zone)
        self.assertEqual(identity, session.state.stack[-1].context['source_logical_object_id'])
        current = session.state.cards[discard.object_id]
        self.assertEqual('graveyard', current.zone)
        session = self.replay(session, load=True)
        self.choose(session, targets=[current.ref]); self.resolve(session)
        self.assertEqual('hand', session.state.cards[discard.object_id].zone)
        self.replay(session, load=True)

    def test_halana_retains_the_entrant_across_payment_and_departure(self):
        from quorune.creature_power_damage_model import OCCURRENCE_POWER_DAMAGE_CONTEXT

        for depart_before_pay in (False, True):
            with self.subTest(depart_before_pay=depart_before_pay):
                session = self.session(603823001 + depart_before_pay)
                watcher = self.add(session.engine, "Halana, Kessig Ranger")
                entrant = self.add(session.engine, "Child of Night", zone="hand")
                boost = self.add(session.engine, "Giant Growth", zone="hand")
                bounce = self.add(session.engine, "Unsummon", zone="hand")
                target = self.add(session.engine, "Wall of Stone", seat="B")
                self.assert_closed(session, watcher)
                self.prepare(session, mana={"C": 7, "B": 1, "G": 3, "U": 3})
                self.checkpoint(session)
                life = session.state.players["A"].life
                self.cast(session, "A", entrant)
                self.resolve_top(session)
                original = session.state.cards[entrant.object_id].logical_object_id
                if not depart_before_pay:
                    child = self.pay_for_targeted_child(session)
                    before = authoritative_state_hash(session.state)
                    self.assertFalse(session.act("pilot:B", {"action_id": "choose", "targets": [target.ref]}).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    self.choose(session, targets=[target.ref])
                self.cast(session, "A", boost, [entrant.ref])
                self.resolve_top(session)
                self.cast(session, "A", bounce, [entrant.ref])
                self.resolve_top(session)
                if depart_before_pay:
                    session = self.replay(session, load=True)
                    child = self.pay_for_targeted_child(session)
                    self.choose(session, targets=[target.ref])
                pending = next(item for item in session.state.stack if item.ref == child.ref)
                snapshot = pending.context[OCCURRENCE_POWER_DAMAGE_CONTEXT]
                self.assertEqual((5, original), (snapshot["power"], snapshot["source"]["logical_object_id"]))
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(5, session.state.cards[target.object_id].marked_damage)
                self.assertEqual(life + 5, session.state.players["A"].life)
                self.replay(session, load=True)

    def test_itzquinth_uses_two_distinct_targets_and_a_live_dinosaur_source(self):
        for source_case in ("live", "noncreature", "departed"):
            with self.subTest(source_case=source_case):
                session = self.session(603823004 + ("live", "noncreature", "departed").index(source_case))
                watcher = self.add(session.engine, "Itzquinth, Firstborn of Gishath", zone="hand")
                kindred = self.add(session.engine, "Generic Reflexive Kindred Dinosaur")
                target = self.add(session.engine, "Wall of Stone", seat="B")
                bounce = self.add(session.engine, "Unsummon", zone="hand")
                self.assert_closed(session, watcher)
                self.prepare(session, mana={"C": 5, "R": 1, "G": 1, "U": 1})
                self.checkpoint(session)
                self.cast(session, "A", watcher)
                self.resolve_top(session)
                self.pay_for_targeted_child(session)
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:A", {"action_id": "choose", "targets": [watcher.ref, watcher.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                source = kindred if source_case == "noncreature" else watcher
                self.choose(session, targets=[source.ref, target.ref])
                if source_case == "departed":
                    self.cast(session, "A", bounce, [source.ref])
                    self.resolve_top(session)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(2 if source_case == "live" else 0, session.state.cards[target.object_id].marked_damage)
                self.replay(session, load=True)

    def test_cyclops_can_pay_energy_and_deal_its_last_battlefield_power(self):
        session = self.session(603823007)
        cyclops = self.add(session.engine, "Cyclops Superconductor", zone="hand")
        boost = self.add(session.engine, "Giant Growth", zone="hand")
        wrath = self.add(session.engine, "Wrath of God", zone="hand")
        self.assert_closed(session, cyclops)
        self.prepare(session, mana={"C": 8, "R": 4, "G": 4, "W": 5, "U": 2})
        self.checkpoint(session)
        self.cast(session, "A", cyclops)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(3, session.state.players["A"].energy)
        self.cast(session, "A", boost, [cyclops.ref])
        self.assertIsNone(self.resolve(session))
        power = session.engine._numeric_stat(cyclops.object_id, "power")
        life = session.state.players["B"].life
        self.cast(session, "A", wrath)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.pay_for_targeted_child(session)
        self.assertEqual(0, session.state.players["A"].energy)
        self.assertEqual("graveyard", session.state.cards[cyclops.object_id].zone)
        self.choose(session, targets=["B"])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(life - (power + 1), session.state.players["B"].life)
        self.replay(session, load=True)

    def test_escape_protocol_resolves_the_blink_before_the_cycling_draw(self):
        session = self.session(603823008)
        watcher = self.add(session.engine, "Escape Protocol")
        cycler = self.add(session.engine, "Lonely Sandbar", zone="hand")
        target = self.add(session.engine, "Generic Bound Body")
        self.assert_closed(session, watcher)
        self.assert_closed(session, cycler)
        self.prepare(session, mana={"U": 1, "C": 2})
        self.checkpoint(session)
        original = target.logical_object_id
        draws = len(session.state.players["A"].draw_history)
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(action for action in actions if action["id"].startswith("activate:" + cycler.ref + ":"))
        result = session.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, len(session.state.stack))
        self.pay_for_targeted_child(session)
        self.choose(session, targets=[target.ref])
        self.resolve_top(session)
        current = session.state.cards[target.object_id]
        self.assertEqual("battlefield", current.zone)
        self.assertNotEqual(original, current.logical_object_id)
        self.assertEqual(draws, len(session.state.players["A"].draw_history))
        self.assertIsNone(self.resolve(session))
        self.assertEqual(draws + 1, len(session.state.players["A"].draw_history))
        self.replay(session, load=True)

    def test_sparktongue_targets_using_its_ability_sources_final_battlefield_color(self):
        from quorune.target_source import TARGETING_SOURCE_CONTEXT

        session = self.session(603823009)
        source = self.add(session.engine, "Sparktongue Dragon", zone="hand")
        colorless = self.add(session.engine, "Moonlace", zone="hand")
        bounce = self.add(session.engine, "Unsummon", zone="hand")
        knight = self.add(session.engine, "Silver Knight", seat="B")
        skulk = self.add(session.engine, "Mistmeadow Skulk", seat="B")
        for card in (source, colorless, knight, skulk):
            self.assert_closed(session, card)
        self.prepare(session, mana={"C": 9, "R": 4, "U": 4})
        self.checkpoint(session)
        self.cast(session, "A", source)
        self.resolve_top(session)
        self.cast(session, "A", colorless, [source.ref])
        self.resolve_top(session)
        self.cast(session, "A", bounce, [source.ref])
        self.resolve_top(session)
        child = self.pay_for_targeted_child(session)
        snapshot = child.context[TARGETING_SOURCE_CONTEXT]
        self.assertEqual(([], 5.0), (snapshot["colors"], snapshot["mana_value"]))
        action, = session.packet("pilot:A", full=True)["decision"]["legal_actions"]
        self.assertIn(knight.ref, action["target_schema"]["legal_refs"])
        self.assertNotIn(skulk.ref, action["target_schema"]["legal_refs"])
        self.choose(session, targets=[knight.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[source.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[knight.object_id].zone)
        self.replay(session, load=True)

    def test_merry_bards_keeps_payment_if_no_child_target_remains(self):
        for remove_target in (False, True):
            with self.subTest(remove_target=remove_target):
                session = self.session(603823010 + remove_target)
                bards = self.add(session.engine, "Merry Bards", zone="hand")
                bounce = self.add(session.engine, "Unsummon", zone="hand")
                self.assert_closed(session, bards)
                self.prepare(session, mana={"C": 5, "R": 2, "U": 2})
                self.checkpoint(session)
                self.cast(session, "A", bards)
                self.resolve_top(session)
                if remove_target:
                    self.cast(session, "A", bounce, [bards.ref])
                    self.resolve_top(session)
                self.assertEqual("semantic.choice", self.resolve(session).kind)
                mana = sum(session.state.players["A"].mana_pool.values())
                self.choose(session, pay=True)
                if not remove_target:
                    self.assertEqual("semantic.target", session.state.pending_decision.kind)
                    self.choose(session, targets=[bards.ref])
                self.assertIsNone(self.resolve(session))
                self.assertEqual(mana - 1, sum(session.state.players["A"].mana_pool.values()))
                roles = [card for card in session.state.cards.values() if card.zone == "battlefield" and card.is_token]
                self.assertEqual(0 if remove_target else 1, len(roles))
                if roles:
                    self.assertEqual([roles[0].object_id], session.state.cards[bards.object_id].attachments)
                self.replay(session, load=True)

    def test_go_shintai_counts_shrines_at_child_resolution_after_a_response(self):
        from quorune.turn_step_owner import TURN_STEPS

        session = self.session(603823012)
        watcher = self.add(session.engine, "Go-Shintai of Ancient Wars")
        other = self.add(session.engine, "Honden of Infinite Rage")
        response = self.add(session.engine, "Disenchant", seat="B", zone="hand")
        self.add(session.engine, "Generic Bound Plains", ref="shrine-pay-land")
        for index in range(2):
            self.add(session.engine, "Generic Bound Plains", seat="B", ref=f"disenchant-land-{index}")
        self.assert_closed(session, watcher)
        self.prepare(session)
        session.state.phase, session.state.step = "postcombat_main", "main"
        session.state.phase_index = TURN_STEPS.index(("postcombat_main", "main"))
        self.checkpoint(session)
        life = session.state.players["B"].life
        self.advance_to(session, "semantic.choice")
        self.pay_for_targeted_child(session)
        self.choose(session, targets=["B"])
        self.cast(session, "B", response, [other.ref])
        self.resolve_top(session)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[other.object_id].zone)
        self.assertEqual(life - 1, session.state.players["B"].life)
        self.replay(session, load=True)

    def test_existing_reflexive_program_derives_its_required_runtime_authority(self):
        from dataclasses import replace
        from quorune.card_programs import bind_semantic_program_runtime

        session = self.session(603823013)
        source = self.add(session.engine, "Labyrinth Adversary")
        self.assert_closed(session, source)
        witness, = (program for program in session.engine.semantics.programs_for_oracle(source.oracle_id)
                    if any("reflexive_program" in effect for effect in program.effects))
        capability = "trigger.reflexive.fixed_action_result"
        dependencies = tuple(value for value in witness.capability_dependencies if value != capability)
        mutated = replace(witness, capability_dependencies=dependencies,
                          capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
        bound = bind_semantic_program_runtime(mutated, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(bound["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{capability}", bound["blockers"])

    def test_quantum_entanglement_pays_and_targets_after_each_independent_occurrence(self):
        from quorune.turn_step_owner import TURN_STEPS

        session = self.session(603824001)
        source = self.add(session.engine, "Quantum Entanglement", zone="hand")
        other_entry = self.add(session.engine, "Honden of Infinite Rage", zone="hand")
        target = self.add(session.engine, "Generic Bound Body", ref="quantum-owned-target")
        foreign = self.add(session.engine, "Generic Bound Body", seat="B", ref="quantum-foreign-target")
        for index in range(4):
            self.add(session.engine, "Generic Bound Plains", ref=f"quantum-plains-{index}")
        self.assert_closed(session, source)
        self.assert_closed(session, other_entry)
        self.prepare(session, mana={"C": 7, "W": 4, "R": 2})
        session.state.phase, session.state.step = "postcombat_main", "main"
        session.state.phase_index = TURN_STEPS.index(("postcombat_main", "main"))
        self.checkpoint(session)
        self.cast(session, "A", source)
        self.resolve_top(session)
        self.assertEqual("permanent.enter", session.state.stack[-1].context["event"])
        self.pay_for_targeted_child(session)
        before = authoritative_state_hash(session.state)
        wrong = session.act("pilot:A", {"action_id": "choose", "targets": [foreign.ref]})
        self.assertFalse(wrong.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        original = session.state.cards[target.object_id].logical_object_id
        self.choose(session, targets=[target.ref])
        self.assertIsNone(self.resolve(session))
        first_return = session.state.cards[target.object_id].logical_object_id
        self.assertNotEqual(original, first_return)

        self.cast(session, "A", other_entry)
        self.assertIsNone(self.resolve(session))
        self.advance_to(session, "semantic.choice")
        self.assertEqual(("ending", "end_step"), (session.state.phase, session.state.step))
        self.assertEqual("step.begin", session.state.stack[-1].context["event"])
        session = self.replay(session, load=True)
        self.pay_for_targeted_child(session)
        self.choose(session, targets=[target.ref])
        self.assertIsNone(self.resolve(session))
        second_return = session.state.cards[target.object_id].logical_object_id
        self.assertNotIn(second_return, {original, first_return})
        self.replay(session, load=True)

        opponent_turn = self.session(603824002)
        self.add(opponent_turn.engine, "Quantum Entanglement")
        self.add(opponent_turn.engine, "Generic Bound Body", ref="opposing-turn-eligible-target")
        self.prepare(opponent_turn, actor="B", active="B")
        opponent_turn.state.phase, opponent_turn.state.step = "postcombat_main", "main"
        opponent_turn.state.phase_index = TURN_STEPS.index(("postcombat_main", "main"))
        self.checkpoint(opponent_turn)
        for _ in range(8):
            if opponent_turn.state.step == "end_step":
                break
            result = opponent_turn.act(opponent_turn.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual("end_step", opponent_turn.state.step)
        self.assertFalse(opponent_turn.state.stack)
        self.assertEqual("priority", opponent_turn.state.pending_decision.kind)
        self.replay(opponent_turn, load=True)

    def _selected_price(self, session, source, price, *, illegal=None):
        decision = self.resolve(session)
        self.assertIsNotNone(decision)
        self.assertEqual('semantic.choice', decision.kind)
        parent = session.state.stack[-1]
        self.assertEqual(source.object_id, parent.source_object_id)
        self.assertFalse(parent.targets)
        command = {'action_id': 'choose', 'cards': [price.ref]}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:B', command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        if illegal is not None:
            self.assertFalse(session.act('pilot:A', {**command, 'cards': [illegal.ref]}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        self.choose(session, cards=[price.ref])
        self.assertNotEqual('battlefield', getattr(session.state.cards.get(price.object_id), 'zone', None))
        self.assertFalse(any(item.ref == parent.ref for item in session.state.stack))
        return parent

    def test_original_shirriff_pays_before_its_linked_target(self):
        for eligible_target in (False, True):
            with self.subTest(eligible_target=eligible_target):
                session = self.session(704_856_100 + eligible_target)
                source = self.add(session.engine, 'Shire Shirriff', zone='hand')
                private = self.add(session.engine, 'Generic Bound Growth', seat='D', zone='hand')
                if eligible_target:
                    target = self.add(session.engine, 'Generic Bound Body', seat='C')
                    bounce = self.add(session.engine, 'Unsummon', seat='B', zone='hand')
                    self.add(session.engine, 'Island', seat='B')
                session.engine.create_token('A', name='Food', characteristics={
                    'type_line': 'Token Artifact \u2014 Food',
                    'ability_profile': 'two_tap_sac_gain_three_life_v1',
                })
                price = next(card for card in session.state.cards.values()
                             if card.is_token and card.printed_name == 'Food')
                self.assert_closed(session, source)
                self.prepare(session, mana={'C': 2, 'W': 1})
                self.checkpoint(session)
                self.cast(session, 'A', source)
                self.resolve_top(session)
                parent = self._selected_price(session, source, price, illegal=source)
                if eligible_target:
                    self.assertEqual('semantic.target', session.state.pending_decision.kind)
                    self.assertEqual(parent.ref, session.state.stack[-1].context['reflexive_parent'])
                    session = self.replay(session, load=True)
                    self.choose(session, targets=[target.ref])
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual('exile', session.state.cards[target.object_id].zone)
                    self.cast(session, 'B', bounce, [source.ref])
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual('battlefield', session.state.cards[target.object_id].zone)
                else:
                    self.assertFalse(session.state.stack)
                    self.assertEqual('priority', session.state.pending_decision.kind)
                for seat in 'ABC':
                    self.assertNotIn(private.ref, json.dumps(session.packet('pilot:' + seat, full=True)))
                self.replay(session, load=True)

    def _assert_surtland_paid_damage(self, name, damage, seed):
        session = self.session(seed)
        source = self.add(session.engine, 'Surtland Flinger')
        price = self.add(session.engine, name)
        growth = self.add(session.engine, 'Giant Growth', zone='hand')
        foreign = self.add(session.engine, 'Generic Bound Body', seat='B')
        for card in (source, price, growth):
            self.assert_closed(session, card)
        self.prepare(session, mana={'G': 1})
        self.checkpoint(session)
        self.cast(session, 'A', growth, [price.ref])
        self.assertIsNone(self.resolve(session))
        incarnation = session.state.cards[price.object_id].logical_object_id
        self.advance_to(session, 'combat.attackers')
        accepted = session.act('pilot:A', {'action_id': 'attack', 'attackers': {source.ref: 'B'}})
        self.assertTrue(accepted.ok, accepted.summary)
        parent = self._selected_price(session, source, price, illegal=foreign)
        child = session.state.stack[-1]
        self.assertEqual(parent.ref, child.context['reflexive_parent'])
        paid = child.context['reflexive_paid_creature']
        self.assertEqual((4, incarnation), (paid['stats']['power'], paid['stats']['logical_object_id']))
        self.assertEqual(name == 'Universal Automaton', 'giant' in paid['subtypes'])
        self.assertEqual('semantic.target', session.state.pending_decision.kind)
        session = self.replay(session, load=True)
        self.choose(session, targets=['C'])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(40 - damage, session.state.players['C'].life)
        self.replay(session, load=True)

    def test_original_surtland_flinger_reads_effective_paid_power_and_subtype(self):
        self._assert_surtland_paid_damage('Universal Automaton', 8, 704_856_102)
        self._assert_surtland_paid_damage('Merfolk of the Pearl Trident', 4, 704_856_103)

    def test_reflexive_paid_power_mutant_loses_the_paid_giant_multiplier(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.scalar_effect_amounts import _reflexive_paid_creature_power

        def without_multiplier(item, spec):
            return _reflexive_paid_creature_power(item, replace(spec, double_for_subtype=None))

        with patch('quorune.scalar_effect_amounts._reflexive_paid_creature_power', side_effect=without_multiplier):
            with self.assertRaisesRegex(AssertionError, '32 != 36'):
                self._assert_surtland_paid_damage('Universal Automaton', 8, 704_856_104)

    def test_original_ziatora_loses_all_results_when_its_target_leaves(self):
        from quorune.turn_step_owner import TURN_STEPS

        for index, mode in enumerate(('legal', 'leaves', 'negative')):
            with self.subTest(mode=mode):
                session = self.session(704_856_110 + index)
                source = self.add(session.engine, 'Ziatora, the Incinerator')
                price = self.add(session.engine, 'Grizzly Bears')
                target = self.add(session.engine, 'Generic Bound Body', seat='C')
                if mode == 'leaves':
                    bounce = self.add(session.engine, 'Unsummon', seat='B', zone='hand')
                if mode == 'negative':
                    shrink = self.add(session.engine, 'Hydrosurge', seat='B', zone='hand')
                self.add(session.engine, 'Island', seat='B')
                self.assert_closed(session, source)
                self.prepare(session)
                session.state.phase, session.state.step = 'postcombat_main', 'main'
                session.state.phase_index = TURN_STEPS.index(('postcombat_main', 'main'))
                self.checkpoint(session)
                if mode == 'negative':
                    self.cast(session, 'B', shrink, [price.ref])
                    self.assertIsNone(self.resolve(session))
                self.advance_to(session, 'semantic.choice')
                self.assertEqual(('ending', 'end_step'), (session.state.phase, session.state.step))
                parent = self._selected_price(session, source, price, illegal=source)
                self.assertEqual('semantic.target', session.state.pending_decision.kind)
                self.assertEqual(parent.ref, session.state.stack[-1].context['reflexive_parent'])
                paid_power = session.state.stack[-1].context['reflexive_paid_creature']['stats']['power']
                self.assertEqual(-3 if mode == 'negative' else 2, paid_power)
                self.choose(session, targets=[target.ref] if mode == 'leaves' else ['C'])
                if mode == 'leaves':
                    self.cast(session, 'B', bounce, [target.ref])
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(38 if mode == 'legal' else 40, session.state.players['C'].life)
                treasures = [card for card in session.state.cards.values() if card.zone == 'battlefield'
                             and card.controller == 'A' and card.is_token and card.printed_name == 'Treasure Token']
                self.assertEqual(0 if mode == 'leaves' else 3, len(treasures))
                self.assertEqual('graveyard', session.state.cards[price.object_id].zone)
                self.replay(session, load=True)

    def test_original_manticore_uses_paid_creature_power_after_source_leaves(self):
        session = self.session(704_856_107)
        source = self.add(session.engine, 'Heart-Piercer Manticore', zone='hand')
        price = self.add(session.engine, 'Grizzly Bears')
        growth = self.add(session.engine, 'Giant Growth', zone='hand')
        bounce = self.add(session.engine, 'Unsummon', seat='B', zone='hand')
        self.add(session.engine, 'Island', seat='B')
        self.assert_closed(session, source)
        self.prepare(session, mana={'C': 2, 'R': 2, 'G': 1})
        self.checkpoint(session)
        self.cast(session, 'A', growth, [price.ref])
        self.assertIsNone(self.resolve(session))
        self.cast(session, 'A', source)
        self.resolve_top(session)
        self.cast(session, 'B', bounce, [source.ref])
        self._selected_price(session, source, price)
        self.assertEqual('hand', session.state.cards[source.object_id].zone)
        self.assertEqual('semantic.target', session.state.pending_decision.kind)
        self.choose(session, targets=['D'])
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(35, session.state.players['D'].life)
        self.replay(session, load=True)

class IntiNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'inti-reflexive.sqlite3'
        fixtures = ROOT / 'tests/fixtures'
        build_fixture_database([fixtures / name for name in (
            'bound-effect-program-cards.json', 'reflexive-payment-cards.json', 'mayhem-cards.json',
            'discover-cards.json', 'per-opponent-attacking-token-cards.json',
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Original attack and grouped discard',
            [DeckEntry('Generic Bound Commander', 1, 'commander'), DeckEntry('Generic Bound Plains', 30)],
            ['Generic Bound Commander'])

    def record_folder(self):
        return Path(os.environ.get('QUORUNE_INTI_RECORD_PARENT') or self.temporary.name)

    def replay_inti(self, game, case, *, load=False):
        from quorune.record import replay_record
        from quorune.session import CommanderSession

        folder = self.record_folder()
        if os.environ.get('QUORUNE_INTI_RECORD_PARENT'):
            fixture = folder / 'fixture-cards.sqlite3'
            if not fixture.exists():
                fixture.write_bytes(self.db.path.read_bytes())
        path = folder / ('inti-' + case)
        game.save(path)
        self.assertEqual(3, json.loads((path / 'manifest.json').read_bytes())['schema_version'])
        result = replay_record(path, self.db, verify=True)
        expected = authoritative_state_hash(game.state)
        self.assertTrue(result['ok'], result)
        self.assertEqual('command_replay', result['mode'])
        self.assertEqual(expected, result['final_state_hash'])
        if os.environ.get('QUORUNE_INTI_RECORD_PARENT'):
            proof = folder / (path.name + '.verification.json')
            proof.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
        if load:
            resumed = CommanderSession.load(self.db, path)
            self.assertEqual(expected, authoritative_state_hash(resumed.state))
            return resumed

    def reject_inti(self, game, command, principal):
        before = authoritative_state_hash(game.state)
        result = game.act(principal, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def choose_inti(self, game, **response):
        result = game.act('pilot:A', {'action_id': 'choose', **response})
        self.assertTrue(result.ok, result.summary)

    def test_discard_group_counters_count_each_committed_group_and_keep_source_identity(self):
        from quorune.discard_effect_origin import DISCARD_BATCH_EVENT

        for index, name in enumerate(("Marauding Mako", "Scrounging Skyray")):
            with self.subTest(name=name):
                game = self.session(122603090 + index)
                source = self.add(game.engine, name)
                looting = self.add(game.engine, "Faithless Looting", zone="hand")
                voice = self.add(game.engine, "Tormenting Voice", zone="hand")
                cloudshift = self.add(game.engine, "Cloudshift", zone="hand")
                private = self.add(game.engine, "Generic Bound Body", zone="hand", ref="discard-untouched")
                cards = [self.add(game.engine, "Generic Bound Body", zone="hand", ref=f"discard-group-{i}")
                         for i in range(3)]
                for card in (source, looting, voice, cloudshift):
                    self.assert_closed(game, card)
                self.prepare(game, mana={"R": 2, "W": 1, "C": 2})
                self.checkpoint(game)

                self.cast(game, "A", looting)
                self.assertIsNotNone(self.resolve(game))
                command = {"action_id": "choose", "cards": [card.ref for card in cards[:2]]}
                self.reject_inti(game, command, "pilot:B")
                self.assertNotIn(private.ref, json.dumps(game.packet("pilot:B", full=True)))
                self.choose_inti(game, cards=command["cards"])
                trigger, = [item for item in game.state.stack if item.source_object_id == source.object_id]
                self.assertEqual((DISCARD_BATCH_EVENT, 2), (trigger.context["event"], trigger.context["discard_count"]))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(2, game.state.cards[source.object_id].counters["+1/+1"])

                self.priority(game, "A")
                result = game.act("pilot:A", {"action_id": f"cast:{voice.ref}", "cost_cards": [cards[2].ref], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                trigger, = [item for item in game.state.stack if item.source_object_id == source.object_id]
                self.assertEqual(1, trigger.context["discard_count"])
                original = game.state.cards[source.object_id].logical_object_id
                self.cast(game, "A", cloudshift, [source.ref])
                self.assertIsNone(self.resolve(game))
                returned = game.state.cards[source.object_id]
                self.assertNotEqual(original, returned.logical_object_id)
                self.assertEqual({}, dict(returned.counters))
                self.replay(game, load=True)

    def test_discard_group_counter_scope_rejects_unowned_references_and_invalid_counts(self):
        from dataclasses import replace
        from types import SimpleNamespace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.discard_effect_origin import DISCARD_BATCH_EVENT
        from quorune.rules.discarded_card_exile import (
            DISCARD_BATCH_COUNTER_CAPABILITY, discard_batch_counter_effect,
            discarded_card_exile_runtime_dependencies, read_controller_discard_count,
        )

        game = self.session(122603092)
        source = self.add(game.engine, "Marauding Mako")
        self.assert_closed(game, source)
        program, = [row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if row.event == DISCARD_BATCH_EVENT]
        self.assertEqual((discard_batch_counter_effect(),), tuple(program.effects))
        self.assertIn(DISCARD_BATCH_COUNTER_CAPABILITY, discarded_card_exile_runtime_dependencies(program))
        with self.assertRaises(ValueError):
            discarded_card_exile_runtime_dependencies(replace(program, event="card.discarded"))
        deps = tuple(cap for cap in program.capability_dependencies if cap != DISCARD_BATCH_COUNTER_CAPABILITY)
        missing = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        self.assertFalse(bind_semantic_program_runtime(missing, capability_registry=self.registry,
                                                       profile="commander_review")["strict"])
        occurrence = {"event": DISCARD_BATCH_EVENT, "previous_controller": "A", "discard_count": 2}
        self.assertEqual(2, read_controller_discard_count(SimpleNamespace(controller="A", context=occurrence)))
        for invalid in ({"discard_count": True}, {"discard_count": 0}, {"previous_controller": "B"}):
            with self.assertRaises(ValueError):
                read_controller_discard_count(SimpleNamespace(controller="A", context={**occurrence, **invalid}))

    def test_inti_attack_once_and_targets_only_after_original_controller_discards(self):
        from quorune.session import CommanderSession
        game = self.session(1942001)
        inti = self.add(game.engine, 'Inti, Seneschal of the Sun')
        adeline = self.add(game.engine, 'Adeline, Resplendent Cathar')
        first, second = [self.add(game.engine, 'Grizzly Bears', ref=f'inti-attacker-{i}') for i in range(2)]
        for card in (first, second):
            card.acquired_control_turn_count = -1
        self.add(game.engine, 'Island', seat='B')
        bounce = self.add(game.engine, 'Unsummon', seat='B', zone='hand')
        discard = self.add(game.engine, 'Generic Bound Growth', zone='hand', ref='inti-private-cost')
        self.assert_closed(game, inti)
        self.assert_closed(game, adeline)
        self.prepare(game, mana={})
        self.checkpoint(game)
        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == 'combat.attackers')
        result = game.act('pilot:A', {'action_id': 'attack', 'attackers': {first.ref:'B', second.ref:'C'}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual('trigger.order', game.state.pending_decision.kind)
        announced = {item.source_object_id: item.ref for batch in game.state.pending_trigger_batches for item in batch.items}
        self.assertEqual({inti.object_id, adeline.object_id}, set(announced))
        result = game.act('pilot:A', {'action_id':'order', 'triggers':[announced[inti.object_id], announced[adeline.object_id]]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(adeline.object_id, game.state.stack[-1].source_object_id)
        self.resolve_top(game)
        newly_attacking = [card for card in game.state.cards.values() if card.is_token and card.attacking]
        self.assertEqual(3, len(newly_attacking))
        parent, = [item for item in game.state.stack if item.source_object_id == inti.object_id]
        self.assertFalse(parent.targets)
        self.assertEqual('A', parent.controller)
        self.cast(game, 'B', bounce, [inti.ref])
        self.resolve_top(game)
        self.assertEqual('hand', game.state.cards[inti.object_id].zone)
        self.assertEqual('semantic.choice', self.resolve(game).kind)
        self.assertEqual(parent.ref, game.state.stack[-1].ref)
        self.assertNotIn(discard.ref, json.dumps(game.packet('pilot:B', full=True)))
        self.reject_inti(game, {'action_id':'choose', 'cards':[discard.ref]}, 'pilot:B')
        game = self.replay_inti(game, 'attack-discard-pending', load=True)
        declined = CommanderSession.load(self.db, self.record_folder() / 'inti-attack-discard-pending')
        self.choose_inti(declined, cards=[])
        self.assertIsNone(self.resolve(declined))
        self.assertEqual('hand', declined.state.cards[discard.object_id].zone)
        self.assertFalse(declined.state.stack)
        self.replay_inti(declined, 'attack-declined')
        self.choose_inti(game, cards=[discard.ref])
        self.assertEqual('graveyard', game.state.cards[discard.object_id].zone)
        self.assertEqual('semantic.target', game.state.pending_decision.kind)
        child, = game.state.stack
        self.assertEqual(('A', parent.ref), (child.controller, child.context['reflexive_parent']))
        self.reject_inti(game, {'action_id':'choose', 'targets':[adeline.ref]}, 'pilot:A')
        game = self.replay_inti(game, 'reflexive-target-pending', load=True)
        target = min(newly_attacking, key=lambda card: card.ref)
        self.choose_inti(game, targets=[target.ref])
        self.assertIsNone(self.resolve(game))
        updated = game.state.cards[target.object_id]
        self.assertEqual(1, updated.counters['+1/+1'])
        self.assertIn('trample', game.engine._combat_keywords(updated))
        self.assertFalse(any(card.counters.get('+1/+1') for card in (
            game.state.cards[first.object_id], game.state.cards[second.object_id],
        )))
        self.replay_inti(game, 'reflexive-settled')

    def test_inti_simultaneous_discards_grant_one_actual_play_and_separate_occurrence_expires(self):
        from quorune.discard_effect_origin import DISCARD_BATCH_EVENT
        game = self.session(1942010)
        inti = self.add(game.engine, 'Inti, Seneschal of the Sun')
        looting = self.add(game.engine, 'Faithless Looting', zone='hand')
        voice = self.add(game.engine, 'Tormenting Voice', zone='hand')
        cards = [self.add(game.engine, 'Generic Bound Body', zone='hand', ref=f'inti-discard-group-{i}') for i in range(3)]
        timed = self.add(game.engine, 'Unsummon', zone='library', ref='inti-expires')
        land = self.add(game.engine, 'Island', zone='library', ref='inti-land-play')
        self.add(game.engine, 'Grizzly Bears', zone='library', ref='inti-looting-draw-two')
        self.add(game.engine, 'Generic Bound Body', zone='library', ref='inti-looting-draw-first')
        for source in (inti, looting, voice):
            self.assert_closed(game, source)
        self.prepare(game, mana={'R': 3, 'C': 1})
        self.checkpoint(game)
        self.cast(game, 'A', looting)
        self.assertIsNotNone(self.resolve(game))
        self.reject_inti(game, {'action_id':'choose','cards':[cards[0].ref, cards[1].ref]}, 'pilot:B')
        self.choose_inti(game, cards=[cards[0].ref, cards[1].ref])
        self.assertTrue(all(game.state.cards[card.object_id].zone == 'graveyard' for card in cards[:2]))
        grouped, = [item for item in game.state.stack if item.source_object_id == inti.object_id]
        self.assertEqual((DISCARD_BATCH_EVENT, 2), (grouped.context['event'], grouped.context['discard_count']))
        self.assertIsNone(self.resolve(game))
        self.assertEqual('exile', game.state.cards[land.object_id].zone)
        self.assertEqual('library', game.state.cards[timed.object_id].zone)
        self.priority(game, 'A')
        moves = game.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        play, = [row for row in moves if row.get('card') == land.ref and row.get('kind') != 'cast']
        game = self.replay_inti(game, 'grouped-land-pending', load=True)
        result = game.act('pilot:A', {'action_id': play['id']})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual('battlefield', game.state.cards[land.object_id].zone)
        self.priority(game, 'A')
        moves = game.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        cast, = [row for row in moves if row['id'] == 'cast:' + voice.ref]
        result = game.act('pilot:A', {'action_id':cast['id'], 'cost_cards':[cards[2].ref], 'pay':'auto'})
        self.assertTrue(result.ok, result.summary)
        single, = [item for item in game.state.stack if item.source_object_id == inti.object_id]
        self.assertEqual((DISCARD_BATCH_EVENT, 1), (single.context['event'], single.context['discard_count']))
        self.assertIsNone(self.resolve(game))
        self.assertEqual('exile', game.state.cards[timed.object_id].zone)
        self.priority(game, 'A')
        view = game.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        self.assertTrue(any(row['id'] == 'cast:' + timed.ref for row in view))
        self.replay_inti(game, 'separate-impulse-open')
        self.until(game, lambda s: s.state.phase == 'ending' and s.state.step == 'end_step'
            and s.state.pending_decision is not None and s.state.pending_decision.kind == 'priority')
        self.assertEqual('exile', game.state.cards[timed.object_id].zone)
        view = game.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(row['id'] == 'cast:' + timed.ref for row in view))
        self.assertFalse(game.state.cards[land.object_id].tapped)
        self.replay_inti(game, 'next-end-step-expired')


GUIDE_OF_SOULS = "Guide of Souls"
GUIDE_PROFILE = "commander_review"


class GuideOfSoulsNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "guide-of-souls.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "event-damage-source-cards.json",
            fixtures / "guide-of-souls-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Guide of Souls", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def until(self, game, predicate):
        for _ in range(4):
            super().until(game, lambda current: predicate(current)
                          or current.state.pending_decision.kind == "cleanup.discard")
            if predicate(game):
                return
            principal, = game.pending_principals()
            actor = principal.removeprefix("pilot:")
            decision = game.state.pending_decision.payload_by_actor[actor]
            cards = [row["id"] for row in decision["hand"][:decision["count"]]]
            result = game.act(principal, {"action_id": "discard", "cards": cards})
            self.assertTrue(result.ok, result.summary)
        self.fail("Unable to finish ordinary cleanup discards")

    def choose(self, game, **response):
        result = game.act("pilot:A", {"action_id": "choose", **response})
        self.assertTrue(result.ok, result.summary)

    def test_guide_reflexive_attack_requires_exact_price_target_and_parent_occurrence(self):
        from copy import deepcopy
        from dataclasses import replace
        from unittest.mock import patch

        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.replacement.immutable import thaw_value
        from quorune.rules.reflexive_payment_shapes import BOUND_ENERGY_ATTACK_ANGEL_CAPABILITY, reflexive_payment_parts
        from test_controller_creature_keyword_absence import register_card

        original = self.db.lookup(GUIDE_OF_SOULS)
        ir = compile_oracle_card(original, capability_registry=self.registry, capability_profile=GUIDE_PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        face, = ir.faces
        enter, attack = face.nodes
        self.assertIn("another creature you control enters", enter.text.casefold())
        self.assertIsNone(attack.target_schema)
        self.assertIn(BOUND_ENERGY_ATTACK_ANGEL_CAPABILITY, attack.capability_dependencies)
        payment, child = reflexive_payment_parts(attack.effects[0])
        self.assertEqual(("energy", 3), (payment.kind, payment.amount))
        self.assertEqual("attacking", child.target_schema["combat_state"])
        self.assertEqual(["place_counter_batch", "add_subtype"], [effect["op"] for effect in child.effects])
        admitted, registry = register_card(self.db, self.registry, GUIDE_OF_SOULS)
        self.assertTrue(admitted["strict_capability_ready"], admitted)
        program, = (row for row in registry.programs_for_oracle(original.oracle_id)
                    if BOUND_ENERGY_ATTACK_ANGEL_CAPABILITY in row.capability_dependencies)
        modified = deepcopy(thaw_value(program.effects[0]))
        modified["payment"]["amount"] = 4
        for changes in (
            {"effects": (modified,)},
            {"event_condition": {"field": "card", "op": "eq", "value": "$source.ref"}},
            {"coverage": tuple(value for value in program.coverage if value != "one_or_more_event_batch")},
        ):
            with self.subTest(changes=changes):
                result = bind_semantic_program_runtime(replace(program, **changes),
                    capability_registry=self.registry, profile=GUIDE_PROFILE)
                self.assertFalse(result["strict"], result)
        deps = tuple(cap for cap in program.capability_dependencies if cap != BOUND_ENERGY_ATTACK_ANGEL_CAPABILITY)
        refused = bind_semantic_program_runtime(
            replace(program, capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps, profile=GUIDE_PROFILE).to_dict()),
            capability_registry=self.registry, profile=GUIDE_PROFILE,
        )
        self.assertIn("capability:undeclared_runtime_dependency:" + BOUND_ENERGY_ATTACK_ANGEL_CAPABILITY,
                      refused["blockers"])
        with patch("quorune.compiler.reflexive_payment_templates.bound_energy_attack_angel_result", return_value=None):
            altered = compile_oracle_card(original, capability_registry=self.registry, capability_profile=GUIDE_PROFILE)
            self.assertTrue(altered.material_residuals)

    def test_guide_gains_on_other_entry_and_pays_before_indefinite_attacker_result(self):
        game = self.session(107_160_312)
        guide = self.add(game.engine, GUIDE_OF_SOULS, zone="hand")
        artifact = self.add(game.engine, "Generic Bound Mentor")
        attacker = self.add(game.engine, "Grizzly Bears", zone="hand")
        standby = self.add(game.engine, "Generic Bound Body")
        self.add(game.engine, "Fervor")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        blink = self.add(game.engine, "Momentary Blink", zone="hand")
        secret = self.add(game.engine, "Unsummon", seat="D", zone="hand", ref="guide-private-d")
        self.add(game.engine, "Island", seat="B", ref="guide-bounce-island")
        self.add(game.engine, "Island", ref="guide-blink-island")
        self.add(game.engine, "Generic Bound Plains")
        for card in (guide, bounce, blink):
            self.assert_closed(game, card)
        game.state.players["A"].energy = 2
        self.prepare(game, mana={"W": 1, "G": 1, "C": 1})
        self.checkpoint(game)

        self.cast(game, "A", guide)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((40, 2), (game.state.players["A"].life, game.state.players["A"].energy))
        self.cast(game, "A", attacker)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((41, 3), (game.state.players["A"].life, game.state.players["A"].energy))

        self.attack(game, [(artifact, "B"), (attacker, "B")])
        parent, = game.state.stack
        self.assertEqual(guide.object_id, parent.source_object_id)
        self.assertEqual([], parent.targets)
        self.cast(game, "B", bounce, [guide.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[guide.object_id].zone)
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        self.assertEqual(3, game.state.players["A"].energy)
        for seat in "ABC":
            self.assertNotIn(secret.ref, str(game.packet("pilot:" + seat, full=True)))
        self.choose(game, pay=True)
        self.assertEqual(0, game.state.players["A"].energy)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        child, = game.state.stack
        self.assertEqual(parent.ref, child.context["reflexive_parent"])
        before = authoritative_state_hash(game.state)
        denied = game.act("pilot:A", {"action_id": "choose", "targets": [standby.ref]})
        self.assertFalse(denied.ok, denied.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.target(game, "A", [artifact.ref])
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[artifact.object_id]
        original_id = current.logical_object_id
        self.assertEqual({"+1/+1": 2, "flying": 1}, current.counters)
        types, subtypes, _ = game.engine._type_parts(game.engine._effective_card_data(current)["type_line"])
        self.assertEqual({"artifact", "creature"}, types)
        self.assertEqual({"human", "angel"}, subtypes)
        self.assertIn("flying", game.engine._combat_keywords(current))

        self.until(game, lambda state: state.state.active_player == "B" and state.state.step == "upkeep")
        current = game.state.cards[artifact.object_id]
        self.assertEqual(original_id, current.logical_object_id)
        self.assertIn("angel", game.engine._type_parts(game.engine._effective_card_data(current)["type_line"])[1])
        self.cast(game, "A", blink, [artifact.ref])
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[artifact.object_id]
        self.assertNotEqual(original_id, current.logical_object_id)
        self.assertFalse(current.counters)
        self.assertEqual({"human"}, game.engine._type_parts(game.engine._effective_card_data(current)["type_line"])[1])
        self.replay(game, load=True)

    def test_guide_decline_and_invalidated_child_do_not_apply_counters_or_subtype(self):
        for index, pay in enumerate((False, True)):
            with self.subTest(pay=pay):
                game = self.session(107_160_320 + index)
                guide = self.add(game.engine, GUIDE_OF_SOULS)
                target = self.add(game.engine, "Generic Bound Mentor")
                target.acquired_control_turn_count = -1
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B")
                game.state.players["A"].energy = 3
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, [(target, "B")])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.choose(game, pay=pay)
                if pay:
                    self.target(game, "A", [target.ref])
                    self.cast(game, "B", bounce, [target.ref])
                    self.resolve_top(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(0 if pay else 3, game.state.players["A"].energy)
                self.assertEqual("hand" if pay else "battlefield", game.state.cards[target.object_id].zone)
                self.assertFalse(game.state.cards[target.object_id].counters)
                self.assertFalse(any(event.code == "permanent.subtype" for event in game.state.events))
                self.replay(game, load=True)
