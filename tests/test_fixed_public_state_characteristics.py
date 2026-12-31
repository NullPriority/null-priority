from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
import unittest
from public_state_action_support import PublicStateActionFixture
from public_state_condition_support import CAPABILITY_ID
from inherited_composition_fixture import InheritedNativeFixture
from unittest import mock
from common import ROOT
from quorune.card_programs import bind_card_program_runtime, compile_card_program
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.record import authoritative_state_hash
from tests.engine_card_fixture_support import bind_witness_methods


class AdditionalConditionalModifierCompilerTests(unittest.TestCase):
    """CR 611.3a/613.4c: additional fixed bonuses add and remain live.

    The wording carries no remembered value or reference to an earlier bonus.
    Only a complete signed fixed modifier behind a represented condition is
    admitted; increasing a variable or repeating an effect remains residual.
    """

    def test_additional_and_also_fixed_bonuses_keep_the_complete_condition(self):
        from types import SimpleNamespace
        from test_qualified_zone_event_queries import query_record

        registry = load_default_capability_registry()
        cases = (
            ("As long as you have no cards in hand, this creature gets an additional +2/+0.", 2, 0),
            ("This creature gets an additional +1/-1 as long as you have no cards in hand.", 1, -1),
            ("As long as equipped creature is a Human, it gets an additional +1/+0.", 1, 0),
            ("Threshold — Enchanted creature gets an additional +2/-2 as long as there are seven or more cards in your graveyard.", 2, -2),
            ("Creatures you control also get +1/+0 and have trample as long as you control six or more creatures.", 1, 0),
        )
        for text, power, toughness in cases:
            with self.subTest(text=text):
                ir = compile_oracle_card(query_record(text), capability_registry=registry)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(text, node.text)
                self.assertEqual((0, len(text)), (node.span.start, node.span.end))
                handler = next(h for h in node.handlers if "modifier" in h)
                self.assertEqual(power, handler["modifier"]["power"])
                self.assertEqual(toughness, handler["modifier"]["toughness"])
                self.assertIn("source_condition", handler)
                self.assertTrue(bind_card_program_runtime(
                    compile_card_program(
                        SimpleNamespace(rulings=lambda _oracle_id: ()), query_record(text),
                        capability_registry=registry, capability_profile="commander_review",
                        trust_level="trusted",
                    ),
                    capability_registry=registry, profile="commander_review",
                )["strict_capability_ready"])

    def test_additional_wording_does_not_admit_unrepresented_bonus_or_condition(self):
        from test_qualified_zone_event_queries import query_record

        registry = load_default_capability_registry()
        for text in (
            "As long as you have no cards in hand, this creature gets an additional +X/+X.",
            "As long as you control a stickered permanent, this creature gets an additional +2/+0.",
            "As long as you have no cards in hand, this creature gets an additional +2/+0 for each card in your graveyard.",
            "As long as you have no cards in hand, this creature gets an additional +2/+0. Repeat this effect.",
        ):
            with self.subTest(text=text):
                self.assertNotEqual("exact", compile_oracle_card(
                    query_record(text), capability_registry=registry,
                ).status)

    def test_additional_modifier_producer_and_capability_omissions_fail_closed(self):
        from test_qualified_zone_event_queries import query_record

        text = "As long as you have no cards in hand, this creature gets an additional +2/+0."
        registry = load_default_capability_registry()
        with mock.patch(
            "quorune.compiler.continuous_templates._fixed_additive_modifier_body",
            side_effect=lambda body: body,
        ):
            self.assertNotEqual("exact", compile_oracle_card(
                query_record(text), capability_registry=registry,
            ).status)
        blocked = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for capability in blocked["capabilities"]:
            if capability["id"] == CAPABILITY_ID:
                capability["status"] = "blocked"
                capability["blockers"] = ["focused additive modifier omission"]
        self.assertNotEqual("exact", compile_oracle_card(
            query_record(text), capability_registry=CapabilityRegistry(blocked),
        ).status)

    def test_starting_life_comparisons_keep_each_threshold_and_the_antecedent(self):
        from test_qualified_zone_event_queries import query_record
        from quorune.compiler.public_state_queries import fixed_public_state_condition
        from quorune.continuous_conditions import FixedPublicStateConditionSpec

        expected = (
            ("greater than", "controller_life_above_starting", 1),
            ("greater than or equal to", "controller_at_or_above_starting_life", 1),
            ("less than", "controller_below_starting_life", 1),
            ("at least 10 greater than", "controller_life_above_starting", 10),
        )
        for comparison, fact, threshold in expected:
            with self.subTest(comparison=comparison):
                condition = fixed_public_state_condition(
                    f"your life total is {comparison} your starting life total",
                    source_name="Threshold Fixture",
                )
                self.assertEqual((fact, threshold), (condition.fact.value, condition.amount))
                self.assertEqual(condition, FixedPublicStateConditionSpec.from_dict(condition.to_dict()))

        registry = load_default_capability_registry()
        text = ("When this creature enters, if your life total is less than your starting life total, "
                "it becomes equal to your starting life total.")
        ir = compile_oracle_card(query_record(text), capability_registry=registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(text, node.text)
        self.assertEqual({
            "op": "set_life_total", "schema_version": 1, "player": "$controller",
            "value": {"schema_version": 1, "kind": "starting"},
        }, node.effects[0])
        unsupported = text.replace("your life total is less than your starting life total", "you gained life this turn")
        self.assertTrue(compile_oracle_card(query_record(unsupported), capability_registry=registry).material_residuals)

    def test_paired_bonuses_require_two_closed_clauses_over_the_same_recipient(self):
        from test_qualified_zone_event_queries import query_record

        text = ("As long as your life total is greater than your starting life total, this creature gets +1/+1 and has menace. "
                "This creature gets an additional +5/+5 as long as your life total is at least 10 greater than your starting life total.")
        registry = load_default_capability_registry()
        ir = compile_oracle_card(query_record(text), capability_registry=registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(text, node.text)
        self.assertEqual([1, 5], [handler["modifier"]["power"] for handler in node.handlers])
        self.assertEqual([1, 10], [handler["source_condition"]["amount"] for handler in node.handlers])
        for unsupported in (
            text.replace("This creature gets an additional", "Creatures you control get an additional"),
            text.replace("your life total is at least 10 greater than your starting life total", "you control a stickered permanent"),
        ):
            self.assertTrue(compile_oracle_card(query_record(unsupported), capability_registry=registry).material_residuals)


class StartingLifeNativeTests(PublicStateActionFixture, InheritedNativeFixture, unittest.TestCase):
    def test_actual_resolute_archangel_checks_at_entry_and_again_after_a_response(self):
        for response in (False, True):
            with self.subTest(response=response):
                session = self.session(715001)
                session.state.config.semantic_policy = "trusted_only"
                session.state.config.starting_life = 41
                for seat in "BCD":
                    session.state.players[seat].life = 41
                session.state.players["A"].life = 40
                source = self.add(session.engine, "Resolute Archangel", zone="hand")
                gain = self.add(session.engine, "Revitalize", zone="hand")
                for card in (source, gain):
                    self.assert_closed(session, card)
                scenario.prepare_checkpoint(self, session, mana={"C": 6, "W": 3})

                self.cast(session, "A", source)
                self.resolve_top(session)
                trigger, = session.state.stack
                self.assertEqual(("A", source.object_id), (trigger.controller, trigger.source_object_id))
                self.assertEqual(40, session.state.players["A"].life)
                session = self.replay(session, load=True)
                if response:
                    self.cast(session, "A", gain)
                    self.resolve_top(session)
                    self.assertEqual(43, session.state.players["A"].life)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(43 if response else 41, session.state.players["A"].life)
                self.assertEqual([41, 41, 41], [session.state.players[seat].life for seat in "BCD"])
                self.replay(session, load=True)

    def test_actual_elenda_applies_both_bonuses_at_ten_above_start_and_loses_one_after_damage(self):
        session = self.session(715002)
        session.state.config.semantic_policy = "trusted_only"
        session.state.config.starting_life = 37
        for seat in "BCD":
            session.state.players[seat].life = 37
        session.state.players["A"].life = 44
        source = self.add(session.engine, "Elenda, Saint of Dusk")
        gain = self.add(session.engine, "Revitalize", zone="hand")
        damage = self.add(session.engine, "Lightning Bolt", seat="B", zone="hand")
        for card in (source, gain, damage):
            self.assert_closed(session, card)
        self.prepare(session, mana={"C": 1, "W": 1})
        session.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(session)

        self.assertEqual(5, session.engine._numeric_stat(source.object_id, "power"))
        self.assertIn("Menace", session.engine._effective_card_data(source)["keywords"])
        self.cast(session, "A", gain)
        self.resolve_top(session)
        self.assertEqual(47, session.state.players["A"].life)
        self.assertEqual(10, session.engine._numeric_stat(source.object_id, "power"))
        session = self.replay(session, load=True)
        self.cast(session, "B", damage, ["A"])
        self.resolve_top(session)
        self.assertEqual(44, session.state.players["A"].life)
        self.assertEqual(5, session.engine._numeric_stat(source.object_id, "power"))
        self.replay(session, load=True)


class AdditionalConditionalModifierRuntimeTests(PublicStateActionFixture, unittest.TestCase):
    def test_fixture_addition_registers_complete_card_once_per_isolated_session(self):
        from unittest.mock import patch
        from quorune.oracle_ir import register_generated_programs

        registration_calls = []

        def observed_registration(db, semantics, records, **kwargs):
            records = tuple(records)
            registration_calls.append(tuple(record.oracle_id for record in records))
            return register_generated_programs(db, semantics, records, **kwargs)

        with patch.object(self._bound, 'register_generated_programs', observed_registration):
            first = self.session(3633401)
            source_record = self.db.lookup('Heritage Druid')
            unrelated_record = self.db.lookup('Master of Waves')
            self.assertEqual([], registration_calls)
            self.assertFalse(first.engine.semantics.programs_for_oracle(source_record.oracle_id))
            self.assertFalse(first.engine.semantics.programs_for_oracle(unrelated_record.oracle_id))
            source = self.add(first.engine, 'Heritage Druid', ref='registration-first')
            self.assertEqual([(source_record.oracle_id,)], registration_calls)
            self.assertTrue(first.engine.semantics.programs_for_oracle(source.oracle_id))
            self.assertTrue(all(first.engine.semantic_program_is_current_trusted(program)
                                for program in first.engine.semantics.programs_for_oracle(source.oracle_id)))
            self.assertTrue(bind_card_program_runtime(
                first.engine.semantics.card_program_for_oracle(source.oracle_id),
                capability_registry=self.registry, profile='commander_review',
            )['strict_capability_ready'])
            self.assertFalse(first.engine.semantics.programs_for_oracle(unrelated_record.oracle_id))
            self.add(first.engine, 'Heritage Druid', seat='B', ref='registration-second')
            self.assertEqual(1, len(registration_calls))
            second = self.session(3633402)
            self.assertIsNot(first.engine.semantics, second.engine.semantics)
            self.assertFalse(second.engine.semantics.programs_for_oracle(source_record.oracle_id))
            self.add(second.engine, 'Heritage Druid', ref='registration-other-session')
            self.assertEqual([(source_record.oracle_id,)] * 2, registration_calls)
            self.assertNotEqual(source.object_id, 'fixture:registration-other-session')

    def test_fixture_card_registration_omission_keeps_untrusted_actions_unavailable(self):
        from unittest.mock import patch
        from quorune.rules.activation.query import activated_abilities

        session = self.session(3633403)
        with patch.object(self._bound, 'register_generated_programs', return_value={}):
            source = self.add(session.engine, 'Heritage Druid', ref='registration-omitted')
        for index in range(2):
            self.add(session.engine, 'Generic Selected Tap Elf', ref=f'registration-elf-{index}')
        self.assertFalse(session.engine.semantics.programs_for_oracle(source.oracle_id))
        abilities = activated_abilities(session.engine, source)
        self.assertFalse(abilities)
        self.assertFalse(any(action['id'].startswith(f'activate:{source.ref}:')
                             for action in session.engine._priority_action_hints('A')['actions']))

    def test_fixture_registration_rechecks_changed_inputs_and_failed_attempts(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.carddb import Ruling
        from quorune.oracle_ir import register_generated_programs

        session = self.session(3633404)
        source = self.add(session.engine, 'Heritage Druid', ref='registration-input-source')
        record = self.db.lookup('Heritage Druid')
        original_rulings = tuple(self.db.rulings(record))
        changed = replace(record, oracle_text=record.oracle_text + '\nUnrepresented fixture restriction.')
        with patch.object(self.db, 'lookup', return_value=changed), patch.object(
            self._bound, 'register_generated_programs', side_effect=RuntimeError('changed record registration'),
        ) as registration:
            with self.assertRaisesRegex(RuntimeError, 'changed record registration'):
                self.add(session.engine, 'Heritage Druid', ref='registration-changed-input')
            registration.assert_called_once()
        with patch.object(self.db, 'rulings', return_value=(*original_rulings,
            Ruling(oracle_id=record.oracle_id, published_at='2026-10-14', source='fixture', comment='changed'))):
            with patch.object(self._bound, 'register_generated_programs',
                              side_effect=RuntimeError('changed rulings registration')) as registration:
                with self.assertRaisesRegex(RuntimeError, 'changed rulings registration'):
                    self.add(session.engine, 'Heritage Druid', ref='registration-changed-ruling')
                registration.assert_called_once()
        for program in tuple(session.engine.semantics.programs_for_oracle(source.oracle_id)):
            session.engine.semantics.remove(program.key)
        with patch.object(self._bound, 'register_generated_programs', wraps=register_generated_programs) as registration:
            self.add(session.engine, 'Heritage Druid', ref='registration-after-removal')
            registration.assert_called_once()
        self.assertTrue(session.engine.semantics.programs_for_oracle(source.oracle_id))

    def test_boolean_intervening_condition_rechecks_after_actual_attack_response_and_replays(self):
        from quorune.model import CombatState
        session=self.session(3631502);engine=session.engine
        source=self.add(engine,'Generic Boolean Attack Observer',ref='boolean-attack-source')
        response=self.add(engine,'Generic Boolean Life Response',zone='hand',ref='boolean-attack-response')
        session.state.players['B'].life=10
        self.assert_whole_admission(source.printed_name)
        engine.permissions.invalidate_current();session.state.pending_decision=None
        session.state.started=True;session.state.active_player='A';session.state.phase='combat'
        session.state.step='declare_attackers';session.state.phase_index=5;session.state.combat=CombatState()
        engine.pump();self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':'attack','attackers':{source.ref:'B'}})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertTrue(any(item.kind=='triggered_ability' for item in session.state.stack))
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        cast=next(row for row in actions if row.get('card')==response.ref)
        before=len(session.state.players['A'].zones['hand'])
        accepted=session.act('pilot:A',{'action_id':cast['id'],'targets':['B'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.replay(session,load=True);self.resolve(session)
        self.assertEqual(12,session.state.players['B'].life)
        self.assertEqual(before-1,len(session.state.players['A'].zones['hand']))
        for seat in 'BCD':
            self.assertNotIn('hand',session.packet('pilot:'+seat,full=True)['state']['players']['A'])
        self.replay(session)

    def test_original_blood_baron_boolean_life_condition_ends_after_actual_life_gain_and_replays(self):
        session=self.session(3631501);engine=session.engine
        source=self.add(engine,'Blood Baron of Vizkopa',zone='hand',ref='boolean-blood-baron')
        life_spell=self.add(engine,'Stream of Life',zone='hand',ref='boolean-life-gain-spell')
        green=self.add(engine,'Generic Boolean Green Source',ref='boolean-life-gain-land')
        session.state.players['B'].life=10
        self.assert_whole_admission(source.printed_name)
        self.assert_whole_admission(life_spell.printed_name)
        offered=self.ready(session,source,{'C':5,'W':1,'B':1})
        self.checkpoint(session)
        before=session.state.to_dict()
        self.assertFalse(session.act('pilot:D',{'action_id':offered['id'],'pay':'auto'}).ok)
        self.assertEqual(before,session.state.to_dict())
        accepted=session.act('pilot:A',{'action_id':offered['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual(10,engine._numeric_stat(source.object_id,'power'))
        self.assertIn('Flying',engine._effective_card_data(session.state.cards[source.object_id])['keywords'])
        while session.state.priority_player!='A':
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0],{'action_id':'pass'})
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        mana=next(row for row in actions if row['id'].startswith('activate:'+green.ref+':'))
        self.assertTrue(session.act('pilot:A',{'action_id':mana['id']}).ok)
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        cast=next(row for row in actions if row.get('card')==life_spell.ref)
        accepted=session.act('pilot:A',{'action_id':cast['id'],'targets':['B'],'x':2,'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.replay(session,load=True);self.resolve(session)
        self.assertEqual(12,session.state.players['B'].life)
        self.assertEqual(4,engine._numeric_stat(source.object_id,'power'))
        keywords=engine._effective_card_data(session.state.cards[source.object_id])['keywords']
        self.assertNotIn('Flying',keywords)
        self.assertIn('Lifelink',keywords)
        for seat in 'BCD':
            self.assertNotIn('hand',session.packet('pilot:'+seat,full=True)['state']['players']['A'])
        self.replay(session)

    def test_original_howlpack_singular_union_cast_grant_and_source_bounce_replays(self):
        session=self.session(3631101)
        engine=session.engine
        source=self.add(engine,'Howlpack Resurgence',zone='hand',ref='singular-howlpack-source')
        wolf=self.add(engine,'Generic Singular Wolf',ref='singular-wolf')
        werewolf=self.add(engine,'Generic Singular Werewolf',ref='singular-werewolf')
        dual=self.add(engine,'Generic Singular Wolf Werewolf',ref='singular-dual')
        outsider=self.add(engine,'Generic Bound Body',ref='singular-human')
        foreign=self.add(engine,'Generic Singular Wolf',seat='B',ref='singular-foreign-wolf')
        bounce=self.add(engine,'Generic Singular Enchantment Bounce',zone='hand',ref='singular-source-bounce')
        island=self.add(engine,'Generic Conditional Keyword Island',ref='singular-bounce-island')
        self.assert_whole_admission('Howlpack Resurgence')
        offered=self.ready(session,source,{'G':1,'C':2})
        self.checkpoint(session)
        accepted = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':offered['id'],'pay':'auto'})
        self.resolve(session)
        for recipient in (wolf,werewolf,dual):
            self.assertEqual(3,engine._numeric_stat(recipient.object_id,'power'))
            self.assertIn('trample',{word.casefold() for word in engine._effective_card_data(recipient)['keywords']})
        for recipient in (outsider,foreign):
            self.assertEqual(2,engine._numeric_stat(recipient.object_id,'power'))
            self.assertNotIn('trample',{word.casefold() for word in engine._effective_card_data(recipient)['keywords']})
        while session.state.priority_player!='A':
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0],{'action_id':'pass'})
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        mana=next(row for row in actions if row['id'].startswith('activate:'+island.ref+':'))
        self.assertTrue(session.act('pilot:A',{'action_id':mana['id']}).ok)
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        cast=next(row for row in actions if row.get('card')==bounce.ref)
        before=session.state.to_dict()
        self.assertFalse(session.act('pilot:D',{'action_id':cast['id'],'targets':[source.ref],'pay':'auto'}).ok)
        self.assertEqual(before,session.state.to_dict())
        accepted=session.act('pilot:A',{'action_id':cast['id'],'targets':[source.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.replay(session,load=True)
        self.resolve(session)
        self.assertEqual('hand',session.state.cards[source.object_id].zone)
        for recipient in (wolf,werewolf,dual):
            current=session.state.cards[recipient.object_id]
            self.assertEqual(2,engine._numeric_stat(current.object_id,'power'))
            self.assertNotIn('trample',{word.casefold() for word in engine._effective_card_data(current)['keywords']})
        for seat in 'BCD':
            self.assertNotIn('hand',session.packet('pilot:'+seat,full=True)['state']['players']['A'])
        self.replay(session)

    def test_original_oathsworn_graveyard_cast_uses_current_controller_life_history_and_replay(self):
        session=self.session(3631002)
        engine=session.engine
        vampire=self.add(engine,'Oathsworn Vampire',zone='graveyard',ref='conditional-zone-vampire')
        self.assert_whole_admission('Oathsworn Vampire')
        tapper=self.add(engine,'Generic Conditional Keyword Tap Helper',ref='conditional-zone-lifegain')
        body=self.add(engine,'Generic Bound Body',ref='conditional-zone-lifegain-body')
        self.ready(session,tapper,{'B':1,'C':1})
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(row.get('card')==vampire.ref for row in actions))
        activation=next(row for row in actions if row['id'].startswith('activate:'+tapper.ref+':'))
        self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':activation['id'],'cost_cards':[body.ref]})
        self.assertTrue(accepted.ok,accepted.summary)
        self.resolve(session)
        while session.state.priority_player!='A':
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0],{'action_id':'pass'})
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        cast=next(row for row in actions if row.get('card')==vampire.ref)
        self.replay(session,load=True)
        accepted = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':cast['id'],'pay':'auto'})
        self.resolve(session)
        self.assertEqual('battlefield',session.state.cards[vampire.object_id].zone)
        self.assertTrue(session.state.cards[vampire.object_id].tapped)
        self.replay(session)

    def test_original_prowler_graveyard_permission_tracks_owner_condition_and_actual_cast_with_replay(self):
        session=self.session(3631001)
        engine=session.engine
        prowler=self.add(engine,'Marang River Prowler',zone='graveyard',ref='conditional-zone-prowler')
        prowler.controller='B'
        self.assert_whole_admission('Marang River Prowler')
        qualifier=self.add(engine,'Generic Conditional Green Qualifier',ref='conditional-zone-qualifier')
        foreign=self.add(engine,'Generic Conditional Green Qualifier',seat='C',ref='conditional-zone-foreign')
        bounce=self.add(engine,'Generic Recipient Count Artifact Bounce',zone='hand',ref='conditional-zone-bounce')
        island=self.add(engine,'Generic Conditional Keyword Island',ref='conditional-zone-island')
        self.ready(session,bounce,{'U':2,'C':2})
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        offered=next(row for row in actions if row.get('card')==prowler.ref)
        from quorune.semantic_runtime.casting_activation_metadata import compiled_self_zone_cast_permission
        self.assertTrue(compiled_self_zone_cast_permission(engine,'A',prowler))
        self.assertFalse(compiled_self_zone_cast_permission(engine,'B',prowler))
        self.checkpoint(session)
        before=session.state.to_dict()
        self.assertFalse(session.act('pilot:D',{'action_id':offered['id'],'pay':'auto'}).ok)
        self.assertEqual(before,session.state.to_dict())
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        cast=next(row for row in actions if row.get('card')==bounce.ref)
        accepted=session.act('pilot:A',{'action_id':cast['id'],'targets':[qualifier.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.resolve(session)
        self.assertFalse(compiled_self_zone_cast_permission(engine,'A',session.state.cards[prowler.object_id]))
        while session.state.priority_player!='A':
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0],{'action_id':'pass'})
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(row.get('card')==prowler.ref for row in actions))
        qualifier_cast=next(row for row in actions if row.get('card')==qualifier.ref)
        self.assertTrue(session.act('pilot:A',{'action_id':qualifier_cast['id'],'pay':'auto'}).ok)
        self.resolve(session)
        while session.state.priority_player!='A':
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0],{'action_id':'pass'})
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        mana=next(row for row in actions if row['id'].startswith('activate:'+island.ref+':'))
        self.assertTrue(session.act('pilot:A',{'action_id':mana['id']}).ok)
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        cast=next(row for row in actions if row.get('card')==prowler.ref)
        self.replay(session,load=True)
        accepted = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':cast['id'],'pay':'auto'})
        self.resolve(session)
        self.assertEqual('battlefield',session.state.cards[prowler.object_id].zone)
        self.assertEqual('A',session.state.cards[prowler.object_id].controller)
        for seat in 'BCD':
            self.assertNotIn('hand',session.packet('pilot:'+seat,full=True)['state']['players']['A'])
        self.replay(session)

    def test_original_recipient_count_equipment_cast_equip_reattach_and_bounce_replays(self):
        from quorune.attachments import attach_objects
        session = self.session(3630901)
        engine = session.engine
        gauntlets = self.add(engine, 'Golem-Skin Gauntlets', zone='hand', ref='recipient-gauntlets')
        suit = self.add(engine, 'Thran Power Suit', zone='hand', ref='recipient-suit')
        target = self.add(engine, 'Generic Bound Body', ref='recipient-body')
        other = self.add(engine, 'Generic Bound Body', ref='recipient-other-body')
        foreign = self.add(engine, 'Generic Recipient Count Equipment', seat='C', ref='recipient-foreign-equipment')
        attach_objects(engine.state.cards, foreign, target, source_timestamp=engine._next_zone_timestamp())
        bounce = self.add(engine, 'Generic Recipient Count Artifact Bounce', zone='hand', ref='recipient-attachment-bounce')
        island = self.add(engine, 'Generic Conditional Keyword Island', ref='recipient-bounce-island')
        self.assert_whole_admission('Golem-Skin Gauntlets')
        self.assert_whole_admission('Thran Power Suit')
        static = next(p for p in engine.semantics.programs_for_oracle(gauntlets.oracle_id) if p.handlers and p.handlers[0]['handler_id']=='continuous.attached.fixed-characteristics.v1')
        self.assertTrue(engine.semantic_program_is_current_trusted(static))
        self.ready(session,session.state.cards[island.object_id],{'C':9})
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        offered=next(row for row in actions if row.get('card')==gauntlets.ref)
        self.checkpoint(session)
        accepted = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':offered['id'],'pay':'auto'})
        self.resolve(session)
        for equipment, recipient in ((gauntlets,target),(suit,target),(gauntlets,other)):
            while session.state.priority_player != 'A':
                result=session.act(session.pending_principals()[0],{'action_id':'pass'})
                self.assertTrue(result.ok,result.summary)
            actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
            if equipment is suit:
                cast=next(row for row in actions if row.get('card')==suit.ref)
                self.assertTrue(session.act('pilot:A',{'action_id':cast['id'],'pay':'auto'}).ok)
                self.resolve(session)
                while session.state.priority_player != 'A':
                    result=session.act(session.pending_principals()[0],{'action_id':'pass'})
                    self.assertTrue(result.ok,result.summary)
                actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
            equip=next(row for row in actions if row['id'].startswith('activate:'+equipment.ref+':'))
            before=session.state.to_dict()
            self.assertFalse(session.act('pilot:D',{'action_id':equip['id'],'targets':[recipient.ref],'pay':'auto'}).ok)
            self.assertEqual(before,session.state.to_dict())
            accepted=session.act('pilot:A',{'action_id':equip['id'],'targets':[recipient.ref],'pay':'auto'})
            self.assertTrue(accepted.ok,accepted.summary)
            self.resolve(session)
            if equipment is gauntlets and recipient is target:
                self.assertEqual(4,engine._numeric_stat(target.object_id,'power'))
                self.assertEqual(6,engine._numeric_stat(target.object_id,'toughness'))
            elif equipment is suit:
                self.assertEqual(8,engine._numeric_stat(target.object_id,'power'))
                self.assertEqual(9,engine._numeric_stat(target.object_id,'toughness'))
                self.replay(session,load=True)
            else:
                self.assertEqual(4,engine._numeric_stat(target.object_id,'power'))
                self.assertEqual(3,engine._numeric_stat(other.object_id,'power'))
        while session.state.priority_player != 'A':
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0],{'action_id':'pass'})
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        mana=next(row for row in actions if row['id'].startswith('activate:'+island.ref+':'))
        self.assertTrue(session.act('pilot:A',{'action_id':mana['id']}).ok)
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        cast=next(row for row in actions if row.get('card')==bounce.ref)
        accepted=session.act('pilot:A',{'action_id':cast['id'],'targets':[foreign.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.resolve(session)
        self.assertEqual('hand',session.state.cards[foreign.object_id].zone)
        self.assertEqual(3,engine._numeric_stat(target.object_id,'power'))
        for seat in 'BCD':
            self.assertNotIn('hand',session.packet('pilot:'+seat,full=True)['state']['players']['A'])
        self.replay(session)

    def test_original_omenreader_live_reduction_tracks_actual_tap_cast_and_bounce_with_replay(self):
        session = self.session(3630801)
        engine = session.engine
        source = self.add(engine, 'Centaur Omenreader', ref='conditional-cost-source')
        self.assert_whole_admission('Centaur Omenreader')
        tapper = self.add(engine, 'Generic Conditional Keyword Tap Helper', ref='conditional-cost-tapper')
        spell = self.add(engine, 'Generic Conditional Cost Creature', zone='hand', ref='conditional-cost-creature')
        bounce = self.add(engine, 'Unsummon', zone='hand', ref='conditional-cost-bounce')
        foreign = self.add(engine, 'Generic Conditional Cost Creature', seat='B', zone='hand', ref='conditional-cost-other-player')
        self.ready(session, tapper, {'U':1})
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(row.get('card') == spell.ref for row in actions))
        activation = next(row for row in actions if row['id'].startswith('activate:'+tapper.ref+':'))
        self.checkpoint(session)
        before = session.state.to_dict()
        self.assertFalse(session.act('pilot:B', {'action_id':activation['id'], 'cost_cards':[source.ref]}).ok)
        self.assertEqual(before, session.state.to_dict())
        accepted = session.act('pilot:A', {'action_id':activation['id'], 'cost_cards':[source.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        while session.state.priority_player != 'A':
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0], {'action_id':'pass'})
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        cast = next(row for row in actions if row.get('card') == spell.ref)
        from quorune.semantic_runtime.cast_costs import active_fixed_spell_cost_reductions
        self.assertTrue(active_fixed_spell_cost_reductions(engine, 'A', session.state.cards[spell.object_id]))
        self.assertEqual((), active_fixed_spell_cost_reductions(engine, 'B', session.state.cards[foreign.object_id]))
        self.assertEqual((), active_fixed_spell_cost_reductions(engine, 'A', session.state.cards[bounce.object_id]))
        self.replay(session, load=True)
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id':cast['id'], 'pay':'auto'})
        self.resolve(session)
        self.assertEqual('battlefield', session.state.cards[spell.object_id].zone)
        while session.state.priority_player != 'A':
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0], {'action_id':'pass'})
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        cast = next(row for row in actions if row.get('card') == bounce.ref)
        accepted = session.act('pilot:A', {'action_id':cast['id'], 'targets':[source.ref], 'pay':'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        self.assertEqual('hand', session.state.cards[source.object_id].zone)
        from quorune.semantic_runtime.cast_costs import active_fixed_spell_cost_reductions
        self.assertEqual((), active_fixed_spell_cost_reductions(engine, 'A', session.state.cards[spell.object_id]))
        for seat in 'BCD':
            public = session.packet('pilot:'+seat, full=True)['state']['players']['A']
            self.assertNotIn('hand', public)
        self.replay(session)

    def test_original_pristine_angel_cast_and_live_protection_follow_actual_tap_untap_and_replay(self):
        from quorune.ability_fragments import ProtectionSpec
        session = self.session(3630702)
        engine = session.engine
        angel = self.add(engine, 'Pristine Angel', zone='hand', ref='conditional-pristine')
        tapper = self.add(engine, 'Generic Conditional Keyword Tap Helper', ref='conditional-protection-tapper')
        self.add(engine, 'Generic Bound Body', ref='conditional-protection-other')
        island = self.add(engine, 'Generic Conditional Keyword Island', ref='conditional-protection-island')
        bounce = self.add(engine, 'Unsummon', zone='hand', ref='conditional-protection-bounce')
        offered = self.ready(session, angel, {'W':2, 'C':4})
        self.checkpoint(session)
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id':offered['id'], 'pay':'auto'})
        self.resolve(session)
        self.assertTrue(any(isinstance(f, ProtectionSpec) for f in engine._effective_ability_fragments(angel)))
        while session.state.priority_player != 'A':
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0], {'action_id':'pass'})
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        mana_action = next(row for row in actions if row['id'].startswith('activate:'+island.ref+':'))
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id':mana_action['id']})
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        protected_cast = next((row for row in actions if row.get('card') == bounce.ref), None)
        self.assertIsNotNone(protected_cast)
        before = session.state.to_dict()
        rejected = session.act('pilot:A', {'action_id':protected_cast['id'], 'targets':[angel.ref], 'pay':'auto'})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, session.state.to_dict())
        angel = session.state.cards[angel.object_id]
        activation = next(row for row in actions if row['id'].startswith('activate:'+tapper.ref+':'))
        accepted = session.act('pilot:A', {'action_id':activation['id'], 'cost_cards':[angel.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertTrue(angel.tapped)
        self.assertFalse(any(isinstance(f, ProtectionSpec) for f in engine._effective_ability_fragments(angel)))
        self.resolve(session)
        while session.state.priority_player != 'A':
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0], {'action_id':'pass'})
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        cast = next(row for row in actions if row.get('card') == bounce.ref)
        accepted = session.act('pilot:A', {'action_id':cast['id'], 'targets':[angel.ref], 'pay':'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        choice = self.resolve(session)
        self.assertEqual('semantic.choice', choice.kind)
        self.replay(session, load=True)
        selected = session.act('pilot:A', {'action_id':'choose', 'choice':'apply', 'reason':'Untap the original Angel.'})
        self.assertTrue(selected.ok, selected.summary)
        self.resolve(session)
        self.assertFalse(angel.tapped)
        self.assertEqual('battlefield', session.state.cards[angel.object_id].zone)
        self.assertTrue(any(isinstance(f, ProtectionSpec) for f in engine._effective_ability_fragments(angel)))
        for seat in 'BCD':
            public = session.packet('pilot:'+seat, full=True)['state']['players']['A']
            self.assertNotIn('hand', public)
        self.replay(session)

    def test_original_k9_conditional_ward_survives_creation_then_ends_after_real_tap_and_replays(self):
        from quorune.trigger_participation import WardSpec
        session = self.session(3630701)
        engine = session.engine
        source = self.add(engine, 'K-9, Mark I', ref='conditional-k9')
        self.assert_whole_admission('K-9, Mark I')
        target = session.state.cards[session.state.players['A'].zones['command'][0]]
        engine.move_card(target.object_id, 'battlefield', controller='A', log=False)
        outsider = self.add(engine, 'Generic Bound Body', seat='C', ref='conditional-ward-outsider')
        first = self.add(engine, 'Unsummon', seat='B', zone='hand', ref='conditional-ward-first')
        second = self.add(engine, 'Unsummon', seat='B', zone='hand', ref='conditional-ward-second')
        engine.state.players['B'].mana_pool['U'] = 2
        offered = self.ready(session, source, {'U':1, 'C':1})
        self.checkpoint(session)
        before = session.state.to_dict()
        self.assertFalse(session.act('pilot:C', {'action_id':offered['id'], 'pay':'auto'}).ok)
        self.assertEqual(before, session.state.to_dict())
        self.assertTrue(any(isinstance(f, WardSpec) for f in engine._effective_ability_fragments(target)))
        self.assertFalse(any(isinstance(f, WardSpec) for f in engine._effective_ability_fragments(source)))
        self.assertFalse(any(isinstance(f, WardSpec) for f in engine._effective_ability_fragments(outsider)))
        while session.state.priority_player != 'B':
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0], {'action_id':'pass'})
        actions = session.packet('pilot:B', full=True)['decision']['ctx']['legal']['actions']
        cast = next(row for row in actions if row.get('card') == first.ref)
        accepted = session.act('pilot:B', {'action_id':cast['id'], 'targets':[target.ref], 'pay':'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        ward = self.resolve(session)
        self.assertEqual('semantic.choice', ward.kind)
        self.replay(session, load=True)
        before = session.state.to_dict()
        self.assertFalse(session.act('pilot:C', {'action_id':'choose', 'pay':False, 'plan':'DECLINE_WARD'}).ok)
        self.assertEqual(before, session.state.to_dict())
        declined = session.act('pilot:B', {'action_id':'choose', 'pay':False, 'plan':'DECLINE_WARD', 'reason':'Preserve mana.'})
        self.assertTrue(declined.ok, declined.summary)
        self.resolve(session)
        self.assertEqual('battlefield', session.state.cards[target.object_id].zone)
        while session.state.priority_player != 'A':
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0], {'action_id':'pass'})
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        activation = next(row for row in actions if row['id'].startswith('activate:'+source.ref+':'))
        accepted = session.act('pilot:A', {'action_id':activation['id'], 'targets':[target.ref], 'pay':'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertTrue(source.tapped)
        self.assertFalse(any(isinstance(f, WardSpec) for f in engine._effective_ability_fragments(target)))
        self.resolve(session)
        while session.state.priority_player != 'B':
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0], {'action_id':'pass'})
        actions = session.packet('pilot:B', full=True)['decision']['ctx']['legal']['actions']
        cast = next(row for row in actions if row.get('card') == second.ref)
        accepted = session.act('pilot:B', {'action_id':cast['id'], 'targets':[target.ref], 'pay':'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        replacement = self.resolve(session)
        self.assertEqual('replacement.order', replacement.kind)
        declined_replacement = next(row['id'] for row in replacement.payload_by_actor['A']['options'] if row['decline'])
        accepted = session.act('pilot:A', {'action_id':'choose', 'replacement':declined_replacement})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        self.assertEqual('hand', session.state.cards[target.object_id].zone)
        for seat in 'ACD':
            public = session.packet('pilot:'+seat, full=True)['state']['players']['B']
            self.assertNotIn('hand', public)
        self.replay(session)

    def test_original_taste_adds_live_bonus_to_foreign_creature_and_private_draw_removes_it(self):
        """Actual hand-empty timing adds +2/+0 to the existing +2/+0."""
        session = self.session(341001)
        engine = session.engine
        self.clear_initial_hand(session)
        target = self.add(engine, "Generic Bound Body", seat="B", ref="taste-target")
        other = self.add(engine, "Generic Bound Body", seat="C", ref="taste-other")
        aura = self.add(engine, "Taste for Mayhem", zone="hand")
        draw = self.add(engine, "Divination", zone="hand")
        self.assert_whole_admission(aura.printed_name)
        action = self.ready(session, aura, {"R": 1, "U": 3})
        self.checkpoint(session)
        before = session.state.to_dict()
        denied = session.act("pilot:B", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertFalse(denied.ok)
        self.assertEqual(before, session.state.to_dict())
        accepted = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.replay(session, load=True)
        self.resolve(session)
        self.assertEqual(4, engine._numeric_stat(target.object_id, "power"))
        self.assertEqual(1, len(session.state.players["A"].zones["hand"]))
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row.get("card") == draw.ref)
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertEqual(0, len(session.state.players["A"].zones["hand"]))
        self.assertEqual(6, engine._numeric_stat(target.object_id, "power"))
        self.assertEqual(2, engine._numeric_stat(other.object_id, "power"))
        self.resolve(session)
        self.assertEqual(2, len(session.state.players["A"].zones["hand"]))
        self.assertEqual(4, engine._numeric_stat(target.object_id, "power"))
        self.assertEqual("battlefield", session.state.cards[aura.object_id].zone)
        self.assertEqual(target.object_id, session.state.cards[aura.object_id].attached_to)
        for seat in "BCD":
            packet = session.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            public = packet["state"]["players"]["A"]
            self.assertEqual(2, public["hand_n"])
            self.assertNotIn("hand", public)
        self.replay(session, load=True)

    def test_original_jetmir_additional_thresholds_stack_and_recompute_after_real_bounce(self):
        for count, before_power, after_power, removed in (
            (6, 4, 3, "trample"),
            (9, 5, 4, "double strike"),
        ):
            with self.subTest(count=count):
                session = self.session(341010 + count)
                engine = session.engine
                self.clear_initial_hand(session)
                bodies = [self.add(engine, "Generic Bound Body", ref=f"jetmir-body-{i}") for i in range(count - 1)]
                foreign = self.add(engine, "Generic Bound Body", seat="B", ref="jetmir-foreign")
                source = self.add(engine, "Jetmir, Nexus of Revels", zone="hand")
                bounce = self.add(engine, "Unsummon", zone="hand")
                self.assert_whole_admission(source.printed_name)
                action = self.ready(session, source, {"R": 1, "G": 1, "W": 1, "U": 2})
                self.checkpoint(session)
                accepted = session.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
                self.assertTrue(accepted.ok, accepted.summary)
                self.resolve(session)
                self.assertEqual(before_power, engine._numeric_stat(bodies[0].object_id, "power"))
                self.assertIn(removed, engine._combat_keywords(session.state.cards[bodies[0].object_id]))
                self.assertEqual(2, engine._numeric_stat(foreign.object_id, "power"))
                self.assertNotIn(removed, engine._combat_keywords(foreign))
                actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action = next(row for row in actions if row.get("card") == bounce.ref)
                accepted = session.act("pilot:A", {"action_id": action["id"], "targets": [bodies[-1].ref], "pay": "auto"})
                self.assertTrue(accepted.ok, accepted.summary)
                self.resolve(session)
                self.assertEqual("hand", session.state.cards[bodies[-1].object_id].zone)
                self.assertEqual(after_power, engine._numeric_stat(bodies[0].object_id, "power"))
                self.assertNotIn(removed, engine._combat_keywords(session.state.cards[bodies[0].object_id]))
                self.assertIn("vigilance", engine._combat_keywords(session.state.cards[bodies[0].object_id]))
                self.replay(session, load=True)


import test_bound_effect_programs as _bound
@bind_witness_methods(_bound.BoundEffectProgramRuntimeTests, "session", "add", "ready", "checkpoint", "resolve", "replay")
class OtherwiseAttachedStatRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from scripts.build_test_database import build_fixture_database
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'otherwise-stats.sqlite3'
        build_fixture_database([ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/fixed-public-state-characteristics-cards.json'], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Otherwise Aura stats', [DeckEntry('Generic Bound Commander', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 30)], ['Generic Bound Commander'])

    tearDownClass = native_database_teardown()


    def assert_original_closed(self, name):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.semantics import SemanticRegistry
        program = compile_best_available_card_program(self.db, self.db.lookup(name),
            semantic_registry=SemanticRegistry(), capability_registry=self.registry,
            capability_profile='commander_review')
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'], name + ': ' + binding['trust_basis'])

    def cast_at(self, session, source, target):
        while session.pending_principals()[0] != 'pilot:A':
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        action = next(row for row in actions if row.get('card') == source.ref and row['id'].startswith('cast:'))
        accepted = session.act('pilot:A', {'action_id': action['id'], 'targets': [target.ref], 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        self.replay(session, load=True)
        self.resolve(session)

    def test_actual_serra_boon_uses_foreign_recipient_color_and_frog_causes_stabilization(self):
        from quorune.record import authoritative_state_hash
        self.assert_original_closed("Serra's Boon")
        session = self.session(525001)
        engine = session.engine
        aura = self.add(engine, "Serra's Boon", zone='hand')
        body = self.add(engine, 'Serra Angel', seat='B')
        frog = self.add(engine, 'Turn to Frog', zone='hand')
        private = self.add(engine, 'Generic Bound Body', seat='C', zone='hand', ref='otherwise-private-hand')
        action = self.ready(session, aura, {'W': 2, 'U': 1, 'C': 4})
        self.checkpoint(session)
        before = authoritative_state_hash(engine.state)
        self.assertFalse(session.act('pilot:B', {'action_id': action['id'], 'targets': [body.ref], 'pay': 'auto'}).ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.cast_at(session, aura, body)
        self.assertEqual(body.object_id, engine.state.cards[aura.object_id].attached_to)
        self.assertEqual((5, 6), (engine._numeric_stat(body.object_id, 'power'), engine._numeric_stat(body.object_id, 'toughness')))
        self.assertNotIn(private.ref, json.dumps(session.packet('pilot:D', full=True)))
        self.assertIn(private.ref, json.dumps(session.packet('pilot:C', full=True)))
        self.cast_at(session, frog, body)
        self.assertEqual('graveyard', engine.state.cards[body.object_id].zone)
        self.assertEqual('graveyard', engine.state.cards[aura.object_id].zone)
        self.assertEqual(40, engine.state.players['B'].life)
        self.replay(session, load=True)


    def test_actual_otherwise_auras_cover_typed_branches_and_counter_composition(self):
        cases = (("Serra's Boon", 'Serra Angel', (5, 6), 0),
            ('Sea Legs', 'Headstrong Brute', (3, 5), 0),
            ('Nyx Infusion', 'Nyxborn Colossus', (8, 9), 0),
            ('Clutch of Undeath', 'Scathe Zombies', (5, 5), 0),
            ('Gift of Fangs', 'Vampire Nighthawk', (5, 6), 1),
            ('Phyrexian Boon', 'Vampire Nighthawk', (4, 4), 0),
            ('Phyrexian Boon', 'Hill Giant', (2, 1), 0),
            ("Tahngarth's Rage", 'Hill Giant', (1, 2), 0))
        for index, (name, target, expected, counters) in enumerate(cases):
            with self.subTest(name=name, target=target):
                self.assert_original_closed(name)
                session = self.session(525010 + index)
                engine = session.engine
                aura = self.add(engine, name, zone='hand')
                body = self.add(engine, target, seat='B')
                if counters:
                    body.counters['+1/+1'] = counters
                self.ready(session, aura, {'W': 6, 'U': 6, 'B': 6, 'R': 6, 'C': 6})
                self.checkpoint(session)
                self.cast_at(session, aura, body)
                self.assertEqual('battlefield', engine.state.cards[body.object_id].zone)
                self.assertEqual(expected, (engine._numeric_stat(body.object_id, 'power'), engine._numeric_stat(body.object_id, 'toughness')))
                self.assertEqual(counters, engine.state.cards[body.object_id].counters.get('+1/+1', 0))
                self.replay(session, load=True)

    def test_actual_sea_legs_tracks_type_change_and_source_removal(self):
        self.assert_original_closed('Sea Legs')
        session = self.session(525002)
        engine = session.engine
        aura = self.add(engine, 'Sea Legs', zone='hand')
        body = self.add(engine, 'Headstrong Brute', seat='B')
        frog = self.add(engine, 'Turn to Frog', zone='hand')
        removal = self.add(engine, 'Disenchant', zone='hand')
        self.ready(session, aura, {'U': 2, 'W': 1, 'C': 4})
        self.checkpoint(session)
        self.cast_at(session, aura, body)
        self.assertEqual((3, 5), (engine._numeric_stat(body.object_id, 'power'), engine._numeric_stat(body.object_id, 'toughness')))
        self.cast_at(session, frog, body)
        self.assertEqual('battlefield', engine.state.cards[body.object_id].zone)
        self.assertEqual((-1, 1), (engine._numeric_stat(body.object_id, 'power'), engine._numeric_stat(body.object_id, 'toughness')))
        self.cast_at(session, removal, aura)
        self.assertEqual('graveyard', engine.state.cards[aura.object_id].zone)
        self.assertEqual((1, 1), (engine._numeric_stat(body.object_id, 'power'), engine._numeric_stat(body.object_id, 'toughness')))
        self.replay(session, load=True)

    def test_actual_tahngarth_rage_updates_at_attack_and_keeps_damage_and_replay_exact(self):
        from quorune.engine import TURN_STEPS
        self.assert_original_closed("Tahngarth's Rage")
        session = self.session(525003)
        engine = session.engine
        aura = self.add(engine, "Tahngarth's Rage", zone='hand')
        body = self.add(engine, 'Hill Giant')
        body.acquired_control_turn_count = -1
        self.ready(session, aura, {'R': 1})
        engine.state.phase_index = TURN_STEPS.index(('precombat_main', 'main'))
        self.checkpoint(session)
        self.cast_at(session, aura, body)
        self.assertEqual((1, 2), (engine._numeric_stat(body.object_id, 'power'), engine._numeric_stat(body.object_id, 'toughness')))
        for _ in range(24):
            if session.state.pending_decision.kind != 'priority':
                break
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        self.assertEqual('combat.attackers', session.state.pending_decision.kind)
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'a': 'attack', 'atk': {body.ref: 'B'}})
        self.assertEqual((6, 3), (engine._numeric_stat(body.object_id, 'power'), engine._numeric_stat(body.object_id, 'toughness')))
        for _ in range(48):
            decision = session.state.pending_decision
            if engine.state.players['B'].life == 34 and engine.state.cards[body.object_id].attacking is None:
                break
            if decision.kind == 'priority':
                command = {'action_id': 'pass'}
            elif decision.kind == 'combat.blockers':
                command = {'action_id': 'block', 'blocks': {}}
            else:
                self.fail('Unexpected combat decision: ' + decision.kind)
            accepted = scenario.accepted_action(self, session.act, session.pending_principals()[0], command)
        self.assertEqual(34, engine.state.players['B'].life)
        self.assertIsNone(engine.state.cards[body.object_id].attacking)
        self.assertEqual((1, 2), (engine._numeric_stat(body.object_id, 'power'), engine._numeric_stat(body.object_id, 'toughness')))
        self.replay(session, load=True)

    def test_otherwise_component_omissions_are_killed_after_complete_admission(self):
        from quorune.compiler import otherwise_characteristic_templates as compiler
        original = compiler.attached_otherwise_stat_handler
        for keep in (0, 1):
            def omitted(*args, **kwargs):
                result = original(*args, **kwargs)
                return None if result is None else (result[0], (result[1][keep],), result[2])
            with self.subTest(keep=keep), mock.patch.object(compiler, 'attached_otherwise_stat_handler', side_effect=omitted):
                self.assert_original_closed("Serra's Boon")
                with self.assertRaises(AssertionError):
                    self.test_actual_serra_boon_uses_foreign_recipient_color_and_frog_causes_stabilization()


class OtherwiseAttachedStatCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        OtherwiseAttachedStatRuntimeTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        OtherwiseAttachedStatRuntimeTests.tearDownClass.__func__(cls)

    def test_seven_original_otherwise_stat_auras_bind_as_complete_programs(self):
        for name in ("Serra's Boon", 'Sea Legs', 'Nyx Infusion', 'Clutch of Undeath',
                "Tahngarth's Rage", 'Gift of Fangs', 'Phyrexian Boon'):
            with self.subTest(name=name):
                OtherwiseAttachedStatRuntimeTests.assert_original_closed(self, name)

    def test_otherwise_composition_keeps_recipient_scope_and_rejects_unknown_branches(self):
        from quorune.compiler.otherwise_characteristic_templates import attached_otherwise_stat_handler
        text = "Enchanted creature gets +1/+2 as long as it's white. Otherwise, it gets -2/-1."
        result = attached_otherwise_stat_handler(text, source_name='Diagnostic')
        self.assertEqual(2, len(result[1]))
        base, conditional = result[1]
        self.assertEqual('source_attached_object', base['condition']['relation'])
        self.assertEqual('attached_matches_query', conditional['source_condition']['kind'])
        self.assertEqual(['W'], conditional['source_condition']['predicate']['colors_all'])
        self.assertEqual((-2, -1), (base['modifier']['power'], base['modifier']['toughness']))
        self.assertEqual((3, 3), (conditional['modifier']['power'], conditional['modifier']['toughness']))
        for changed in (text + ' Then draw a card.', text.replace("it's white", 'it knows an unrepresented fact'),
                text.replace('it gets -2/-1', 'it has base power and toughness 1/1'),
                text.replace('it gets -2/-1', "it can't attack or block"),
                text.replace('+1/+2', '+X/+X')):
            with self.subTest(changed=changed):
                self.assertIsNone(attached_otherwise_stat_handler(changed, source_name='Diagnostic'))
        identical = text.replace('-2/-1', '+1/+2')
        self.assertEqual(1, len(attached_otherwise_stat_handler(identical, source_name='Diagnostic')[1]))


_EQUIPMENT_FIELDS = {
    "type_line": "Artifact — Equipment", "power": None, "toughness": None, "defense": None,
    "loyalty": None, "layout": "normal", "keywords": ["Equip"], "produced_mana": [], "faces": [],
    "legalities": {
        "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
        "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal",
        "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
        "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal", "pioneer": "legal",
        "predh": "not_legal", "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
        "timeless": "legal", "tlr": "legal", "vintage": "legal",
    },
}
_CARVER_RULING = {"oracle_id": "65d6eae4-4318-4dbe-af7a-9f57bb587605", "published_at": "2020-09-25", "source": "wotc"}
_AXE_RULING = {"oracle_id": "d851312f-8b4e-4d8e-bfee-c470853be930", "published_at": "2020-09-25", "source": "wotc"}
_ATTACH_RULE = (
    "Attaching an Equipment with its enters-the-battlefield triggered ability isn't the same as using its equip "
    "ability. You don't pay mana for the attachment, and if the Equipment enters at a time you couldn't cast "
    "a sorcery, you can still attach it to a creature you control."
)
_ILLEGAL_RULE = "If the target creature becomes an illegal target, the Equipment remains on the battlefield unattached."
_EQUIPMENT_FIXTURE = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            **_EQUIPMENT_FIELDS, "name": "Mind Carver", "oracle_id": "65d6eae4-4318-4dbe-af7a-9f57bb587605",
            "mana_cost": "{B}", "cmc": 1.0, "colors": ["B"], "color_identity": ["B"], "released_at": "2020-09-25",
            "oracle_text": ("When this Equipment enters, attach it to target creature you control.\n"
                            "Equipped creature gets +1/+0. It gets +3/+1 instead as long as an opponent has eight "
                            "or more cards in their graveyard.\nEquip {2}{B}"),
        },
        {
            **_EQUIPMENT_FIELDS, "name": "Relic Axe", "oracle_id": "d851312f-8b4e-4d8e-bfee-c470853be930",
            "mana_cost": "{2}", "cmc": 2.0, "colors": [], "color_identity": [], "released_at": "2024-11-15",
            "oracle_text": ("When this Equipment enters, attach it to target creature you control.\n"
                            "Equipped creature gets +1/+1. If it's a Warrior, it gets +2/+1 instead.\n"
                            "Equip {2} ({2}: Attach to target creature you control. Equip only as a sorcery.)"),
        },
    ],
    "rulings": [
        {**_CARVER_RULING, "comment": (
            "An ability that offers a bonus if an opponent has eight or more cards in their graveyard won't "
            "provide additional benefits if more than one opponent has eight or more cards in their graveyard. "
            "There are also no additional benefits no matter how many cards are in an opponent's graveyard, "
            "as long as there are at least eight.")},
        {**_CARVER_RULING, "comment": _ATTACH_RULE},
        {**_CARVER_RULING, "comment": _ILLEGAL_RULE},
        {**_CARVER_RULING, "comment": (
            "In a multiplayer game, once an opponent leaves the game, they won't be considered for such an "
            "effect, no matter how many cards they had in their graveyard before leaving the game.")},
        {**_AXE_RULING, "comment": _ATTACH_RULE},
        {**_AXE_RULING, "comment": _ILLEGAL_RULE},
    ],
}


class EquipmentInsteadStatsTests(InheritedNativeFixture, unittest.TestCase):
    """The entry trigger and Equip move the same source. Layer 7c follows its current wearer."""

    equipment = (("Mind Carver", 1, "{2}{B}"), ("Relic Axe", 2, "{2}"))

    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from fixture_db_support import write_fixture_card_subset
        from native_database_fixture import finish_bound_native_database
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "equipment.json"
        fixture.write_text(json.dumps(_EQUIPMENT_FIXTURE), encoding="utf-8")
        fixtures = ROOT / "tests/fixtures"
        support = [
            write_fixture_card_subset(fixtures, folder, name, cards)
            for name, cards in (
                ("target-player-query-amount-cards.json",
                 {"Goblin Piker", "Mountain", "Swamp", "Island", "Plains", "Vedalken Orrery"}),
                ("fixed-public-state-characteristics-cards.json", {"Turn to Frog"}),
                ("activated-self-transform-cards.json", {"Cremate"}),
                ("state-qualified-zone-cards.json", {"Shock"}),
            )
        ]
        database = folder / "equipment.sqlite3"
        build_fixture_database([fixture, fixtures / "bound-effect-program-cards.json", *support], database)
        finish_bound_native_database(cls, database, deck_name="Conditional Equipment")

    def test_whole_equipment_binds_entry_price_and_live_signed_correction(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime

        game = self.session(627101)
        for original in _EQUIPMENT_FIXTURE["cards"]:
            name = original["name"]
            with self.subTest(name=name):
                source = self.add(game.engine, name, zone="hand")
                self.assertEqual(original["oracle_id"], source.oracle_id)
                self.assert_closed(game, source)
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)
                entry, stats, equip = ir.faces[0].nodes
                self.assertEqual("permanent.enter.self", entry.event)
                self.assertIn("attachment.action.fixed_source", entry.capability_dependencies)
                self.assertIn("attachment.equip.fixed_mana", equip.capability_dependencies)
                self.assertEqual(original["oracle_text"].splitlines()[1], card.oracle_text[stats.span.start:stats.span.end])
                base, extra = stats.handlers
                self.assertEqual("source_attached_object", base["condition"]["relation"])
                self.assertEqual(("attached", ["creature"]), (extra["target"]["kind"], extra["target"]["types_all"]))
                condition = extra["source_condition"]
                required = {"continuous.attached.fixed_characteristics", "continuous.characteristics.fixed_public_state"}
                if name == "Mind Carver":
                    required.add("state_query.public_zone.condition")
                    self.assertEqual(("opponent_graveyard_count_at_least", "8"),
                                     (condition["fact"], condition["fact_parameter"]))
                    expected = [(1, 0), (2, 1)]
                else:
                    self.assertEqual("attached_matches_query", condition["kind"])
                    self.assertEqual(["warrior"], condition["predicate"]["subtypes_any"])
                    expected = [(1, 1), (1, 0)]
                self.assertEqual(expected, [(h["modifier"]["power"], h["modifier"]["toughness"])
                                            for h in (base, extra)])
                self.assertTrue(required <= set(stats.capability_dependencies))
                program, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                            if p.event == "characteristics.evaluate")
                for owner in sorted(required):
                    deps = tuple(d for d in program.capability_dependencies if d != owner)
                    stripped = replace(program, capability_dependencies=deps,
                                       capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                    self.assertFalse(bind_semantic_program_runtime(
                        stripped, capability_registry=self.registry, profile="commander_review")["strict"], owner)

    def test_mixed_qualifiers_extra_results_and_open_amounts_remain_closed(self):
        from quorune.compiler.otherwise_characteristic_templates import composed_public_state_characteristics_handler

        text = "Equipped creature gets +3/+1. If it's an Elf, it gets +1/-2 instead."
        result = composed_public_state_characteristics_handler(text, source_name="Generic Harness")
        correction = result[1][1]["modifier"]
        self.assertEqual((-2, -3), (correction["power"], correction["toughness"]))
        for changed in (
            text.replace("an Elf", "a made-up subtype"), text.replace("it gets", "this Equipment gets"),
            text.replace("+1/-2", "+X/-X"), text.replace("instead.", "instead and has flying."),
            text.replace("If it's an Elf, ", ""),
            text[:-1] + " as long as an opponent has eight or more cards in their graveyard.",
            "Equipped creature gets +1/+0. It gets +3/+1 instead as long as all graveyards have eight cards.",
        ):
            self.assertIsNone(composed_public_state_characteristics_handler(changed, source_name="Generic Harness"),
                              changed)

    def _reload(self, game):
        loaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(loaded.state))
        for viewer in ("pilot:A", "pilot:D", "spectator"):
            self.assertEqual(viewer == "pilot:D", "equipment-private" in json.dumps(loaded.packet(viewer, full=True)))
        return loaded

    def _stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, field) for field in ("power", "toughness"))

    def _enter(self, game, name, price, target, *, active="A", bounce=None, support=()):
        spell = self.add(game.engine, name, zone="hand")
        foreign = self.add(game.engine, "Generic Bound Body", seat="B", ref="foreign-wearer")
        self.add(game.engine, "Generic Bound Growth", seat="D", zone="hand", ref="equipment-private")
        lands = [self.add(game.engine, "Swamp", ref=f"equipment-swamp-{i}") for i in range(4)]
        scenario.prepare_checkpoint(self, game, spell, *support, active=active)
        self.cast_for(game, "A", spell)
        self.assertEqual(price, game.state.stack[-1].context["mana_spent_total"])
        pending = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        game = self._reload(game)
        choice = {"action_id": "choose", "targets": [target.ref]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", choice)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**choice, "targets": [foreign.ref]})
        scenario.accepted_action(self, game.act, "pilot:A", choice)
        if bounce is not None:
            self.cast_for(game, "B", bounce, [target.ref])
            self.resolve_top(game)
            self.assertEqual("hand", game.state.cards[target.object_id].zone)
            game = self._reload(game)
        self.assertIsNone(self.resolve(game))
        equipment = game.state.cards[spell.object_id]
        self.assertEqual("battlefield", equipment.zone)
        self.assertEqual(None if bounce else target.object_id, equipment.attached_to)
        self.assertEqual(price, sum(game.state.cards[land.object_id].tapped for land in lands))
        return self._reload(game), spell.object_id

    def _equip_actions(self, game, oid):
        self.priority(game, "A")
        prefix = "activate:" + game.state.cards[oid].ref + ":"
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return [action for action in actions if action["id"].startswith(prefix)]

    def test_free_entry_attachment_off_turn_does_not_allow_off_turn_equip(self):
        for index, (name, price, _) in enumerate(self.equipment):
            with self.subTest(name=name):
                game = self.session(627110 + index)
                timing = self.add(game.engine, "Vedalken Orrery")
                bear = self.add(game.engine, "Grizzly Bears")
                game, oid = self._enter(game, name, price, bear, active="B", support=(timing,))
                self.assertEqual("B", game.state.active_player)
                self.assertEqual((3, 2 + index), self._stats(game, bear))
                self.assertEqual([], self._equip_actions(game, oid))
                self._reload(game)

    def test_entry_target_leaving_keeps_the_equipment_unattached(self):
        for index, (name, price, _) in enumerate(self.equipment):
            with self.subTest(name=name):
                game = self.session(627120 + index)
                bear = self.add(game.engine, "Grizzly Bears")
                other = self.add(game.engine, "Goblin Piker")
                reply = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B")
                game, oid = self._enter(game, name, price, bear, bounce=reply, support=(reply,))
                self.assertIsNone(game.state.cards[oid].attached_to)
                self.assertEqual((2, 1), self._stats(game, other))

    def test_paid_reequip_warrior_type_loss_and_equipment_departure(self):
        for index, (name, price, equip_cost) in enumerate(self.equipment):
            with self.subTest(name=name):
                game = self.session(627130 + index)
                bear = self.add(game.engine, "Grizzly Bears")
                warrior = self.add(game.engine, "Goblin Piker")
                frog = self.add(game.engine, "Turn to Frog", seat="C", zone="hand")
                destroy = self.add(game.engine, "Disenchant", seat="B", zone="hand")
                for seat, land in (("B", "Plains"), ("C", "Island")):
                    for i in range(2):
                        self.add(game.engine, land, seat=seat, ref=f"{seat}-answer-{i}")
                game, oid = self._enter(game, name, price, bear, support=(frog, destroy))
                equip, = (ability for ability in game.engine._activated_abilities(game.state.cards[oid])
                          if ability.builtin_semantic_key == "builtin:equip")
                self.assertEqual((equip_cost, True), (equip.cost_text, equip.sorcery_speed))
                action, = self._equip_actions(game, oid)
                command = {"action_id": action["id"], "targets": [warrior.ref], "pay": "auto"}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A",
                                                            {**command, "targets": ["foreign-wearer"]})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertIsNone(self.resolve(game))
                game = self._reload(game)
                self.assertEqual(warrior.object_id, game.state.cards[oid].attached_to)
                self.assertEqual(4, sum(game.state.cards[k].tapped for k in game.state.players["A"].zones["battlefield"]))
                self.assertEqual((2, 2), self._stats(game, bear))
                self.assertEqual(((3, 1), (4, 2))[index], self._stats(game, warrior))
                self.cast_for(game, "C", frog, [warrior.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(((2, 1), (2, 2))[index], self._stats(game, warrior))
                self.cast_for(game, "B", destroy, [game.state.cards[oid].ref])
                self.assertIsNone(self.resolve(game))
                game = self._reload(game)
                self.assertEqual("graveyard", game.state.cards[oid].zone)
                self.assertNotIn(oid, game.state.cards[warrior.object_id].attachments)
                self.assertEqual((1, 1), self._stats(game, warrior))

    def _graveyards(self, game, **counts):
        for seat, count in counts.items():
            for _ in range(count):
                game.engine.move_card(game.state.players[seat].zones["library"][-1], "graveyard", log=False)

    def test_each_opponents_graveyard_crosses_seven_eight_seven_independently(self):
        game = self.session(627140)
        self._graveyards(game, A=8, B=7, C=7)
        bear = self.add(game.engine, "Grizzly Bears")
        shock = self.add(game.engine, "Shock", seat="B", zone="hand")
        exile = self.add(game.engine, "Cremate", seat="D", zone="hand")
        self.add(game.engine, "Mountain", seat="B")
        self.add(game.engine, "Swamp", seat="D")
        game, _ = self._enter(game, "Mind Carver", 1, bear, support=(shock, exile))
        self.assertEqual((3, 2), self._stats(game, bear))
        self.cast_for(game, "B", shock, ["A"])
        self.assertIsNone(self.resolve(game))
        game = self._reload(game)
        self.assertEqual(8, len(game.state.players["B"].zones["graveyard"]))
        self.assertEqual((5, 3), self._stats(game, bear))
        self.cast_for(game, "D", exile, [game.state.cards[shock.object_id].ref])
        self.assertIsNone(self.resolve(game))
        game = self._reload(game)
        self.assertEqual(7, len(game.state.players["B"].zones["graveyard"]))
        self.assertEqual((3, 2), self._stats(game, bear))

    def test_multiple_qualifying_opponents_apply_once_and_departure_stops_the_bonus(self):
        game = self.session(627141)
        self._graveyards(game, A=8, B=9, C=8)
        bear = self.add(game.engine, "Grizzly Bears")
        game, _ = self._enter(game, "Mind Carver", 1, bear)
        self.assertEqual((5, 3), self._stats(game, bear))
        for seat, expected in (("B", (5, 3)), ("C", (3, 2))):
            self.priority(game, seat)
            scenario.accepted_action(self, game.act, "pilot:" + seat,
                                     {"action_id": "concede", "choices": {"confirm_concede": True}})
            game = self._reload(game)
            self.assertEqual(expected, self._stats(game, bear))


class MostCommonColorRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        OtherwiseAttachedStatRuntimeTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        OtherwiseAttachedStatRuntimeTests.tearDownClass.__func__(cls)

    session = OtherwiseAttachedStatRuntimeTests.session
    add = OtherwiseAttachedStatRuntimeTests.add
    ready = OtherwiseAttachedStatRuntimeTests.ready
    checkpoint = OtherwiseAttachedStatRuntimeTests.checkpoint
    resolve = OtherwiseAttachedStatRuntimeTests.resolve
    replay = OtherwiseAttachedStatRuntimeTests.replay
    assert_original_closed = OtherwiseAttachedStatRuntimeTests.assert_original_closed

    def cast_color_control(self, session, card, target=None):
        while session.pending_principals()[0] != 'pilot:A':
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        action = next(row for row in actions if row.get('card') == card.ref and row['id'].startswith('cast:'))
        command = {'action_id': action['id'], 'pay': 'auto'}
        if target is not None:
            command['targets'] = [target.ref]
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', command)
        self.replay(session, load=True)
        self.resolve(session)

    def test_actual_halam_cast_and_bounce_tracks_all_seats_and_tied_color_counts(self):
        from quorune.record import authoritative_state_hash
        self.assert_original_closed('Halam Djinn')
        session = self.session(526001)
        engine = session.engine
        source = self.add(engine, 'Halam Djinn', zone='hand')
        goblin = self.add(engine, 'Raging Goblin', zone='hand')
        bounce = self.add(engine, 'Unsummon', zone='hand')
        frog = self.add(engine, 'Turn to Frog', zone='hand')
        self.add(engine, 'Merfolk of the Pearl Trident', seat='B', ref='blue-count-one')
        self.add(engine, 'Merfolk of the Pearl Trident', seat='C', ref='blue-count-two')
        private = self.add(engine, 'Generic Bound Body', seat='D', zone='hand', ref='color-private-hand')
        action = self.ready(session, source, {'R': 8, 'U': 8, 'C': 10})
        self.checkpoint(session)
        before = authoritative_state_hash(engine.state)
        self.assertFalse(session.act('pilot:B', {'action_id':action['id'],'pay':'auto'}).ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.cast_color_control(session, source)
        self.assertEqual((6, 5), (engine._numeric_stat(source.object_id, 'power'), engine._numeric_stat(source.object_id, 'toughness')))
        self.assertIn('haste', engine._combat_keywords(engine.state.cards[source.object_id]))
        self.cast_color_control(session, goblin)
        self.assertEqual((4, 3), (engine._numeric_stat(source.object_id, 'power'), engine._numeric_stat(source.object_id, 'toughness')))
        self.cast_color_control(session, bounce, goblin)
        self.assertEqual('hand', engine.state.cards[goblin.object_id].zone)
        self.assertEqual((6, 5), (engine._numeric_stat(source.object_id, 'power'), engine._numeric_stat(source.object_id, 'toughness')))
        self.cast_color_control(session, goblin)
        self.assertEqual((4, 3), (engine._numeric_stat(source.object_id, 'power'), engine._numeric_stat(source.object_id, 'toughness')))
        self.cast_color_control(session, frog, goblin)
        self.assertEqual('battlefield', engine.state.cards[goblin.object_id].zone)
        self.assertEqual((6, 5), (engine._numeric_stat(source.object_id, 'power'), engine._numeric_stat(source.object_id, 'toughness')))
        self.assertNotIn(private.ref, json.dumps(session.packet('pilot:B', full=True)))
        self.assertIn(private.ref, json.dumps(session.packet('pilot:D', full=True)))
        self.replay(session, load=True)


    def test_all_five_original_djinn_count_their_own_color_and_keep_printed_rules(self):
        expected = (('Sulam Djinn', (4, 4), 'trample'), ('Zanam Djinn', (3, 4), 'flying'),
            ('Ruham Djinn', (3, 3), 'first strike'), ('Goham Djinn', (3, 3), None),
            ('Halam Djinn', (4, 3), 'haste'))
        for index, (name, stats, keyword) in enumerate(expected):
            with self.subTest(name=name):
                self.assert_original_closed(name)
                session = self.session(526010 + index)
                engine = session.engine
                source = self.add(engine, name, zone='hand')
                self.ready(session, source, {'W':8,'U':8,'B':8,'R':8,'G':8,'C':10})
                self.checkpoint(session)
                self.cast_color_control(session, source)
                self.assertEqual(stats, (engine._numeric_stat(source.object_id,'power'), engine._numeric_stat(source.object_id,'toughness')))
                if keyword is not None:
                    self.assertIn(keyword, engine._combat_keywords(engine.state.cards[source.object_id]))
                else:
                    while session.pending_principals()[0] != 'pilot:A':
                        self.assertTrue(session.act(session.pending_principals()[0], {'action_id':'pass'}).ok)
                    actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
                    action=next(row for row in actions if row['id'].startswith('activate:'+source.ref+':'))
                    accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
                    self.assertTrue(accepted.ok,accepted.summary)
                    self.resolve(session)
                self.replay(session,load=True)

    def test_color_count_omission_is_killed_after_original_admission(self):
        from quorune.card_programs.runtime import _FixedPublicStateSnapshotResolver
        self.assert_original_closed('Halam Djinn')
        with mock.patch.object(_FixedPublicStateSnapshotResolver, '_most_common_color_quantity', return_value=0):
            with self.assertRaises(AssertionError):
                self.test_actual_halam_cast_and_bounce_tracks_all_seats_and_tied_color_counts()

    def test_actual_goham_regenerates_when_color_tie_makes_marked_damage_lethal(self):
        self.assert_original_closed('Goham Djinn')
        session=self.session(526002)
        engine=session.engine
        source=self.add(engine,'Goham Djinn')
        bolt=self.add(engine,'Lightning Bolt',zone='hand')
        zombie=self.add(engine,'Scathe Zombies',zone='hand')
        self.add(engine,'Merfolk of the Pearl Trident',seat='B',ref='goham-blue-one')
        self.add(engine,'Merfolk of the Pearl Trident',seat='C',ref='goham-blue-two')
        self.ready(session,source,{'B':8,'R':8,'C':10})
        self.checkpoint(session)
        self.assertEqual((5,5),(engine._numeric_stat(source.object_id,'power'),engine._numeric_stat(source.object_id,'toughness')))
        self.cast_color_control(session,bolt,source)
        self.assertEqual(3,engine.state.cards[source.object_id].marked_damage)
        while session.pending_principals()[0]!='pilot:A':
            self.assertTrue(session.act(session.pending_principals()[0],{'action_id':'pass'}).ok)
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        activation=next(row for row in actions if row['id'].startswith('activate:'+source.ref+':'))
        accepted = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':activation['id'],'pay':'auto'})
        self.resolve(session)
        self.cast_color_control(session,zombie)
        current=engine.state.cards[source.object_id]
        self.assertEqual('battlefield',current.zone)
        self.assertTrue(current.tapped)
        self.assertEqual(0,current.marked_damage)
        self.assertEqual((3,3),(engine._numeric_stat(current.object_id,'power'),engine._numeric_stat(current.object_id,'toughness')))
        self.replay(session,load=True)


class MostCommonColorContractTests(unittest.TestCase):
    def test_color_count_fact_round_trip_parameters_and_legacy_versions_are_strict(self):
        from dataclasses import replace
        from quorune.continuous_conditions import FixedPublicStateConditionSpec, FixedPublicStateConditionKind, FixedPublicStateFact
        spec = FixedPublicStateConditionSpec(FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST,
            amount=1, fact=FixedPublicStateFact.PERMANENT_COLOR_IS_MOST_COMMON, fact_parameter='R', schema_version=7)
        self.assertEqual(spec, FixedPublicStateConditionSpec.from_dict(spec.to_dict()))
        for change in ({'schema_version':True}, {'schema_version':3}, {'schema_version':4}, {'amount':2},
                {'fact_parameter':'red'}, {'fact_parameter':'C'}, {'fact_parameter':''}, {'fact_parameter':'WU'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replace(spec, **change)
        bad = {**spec.to_dict(), 'unexpected':True}
        with self.assertRaises(ValueError):
            FixedPublicStateConditionSpec.from_dict(bad)

    def test_color_ties_multicolor_colorless_phasing_and_public_boundaries(self):
        from types import SimpleNamespace
        from quorune.card_programs.runtime import _FixedPublicStateSnapshotResolver
        from quorune.object_query import ObjectQueryResult
        from quorune.continuous_conditions import FixedPublicStateConditionSpec, FixedPublicStateConditionKind, FixedPublicStateFact
        def fact(color):
            return FixedPublicStateConditionSpec(FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST,
                amount=1, fact=FixedPublicStateFact.PERMANENT_COLOR_IS_MOST_COMMON, fact_parameter=color, schema_version=7)
        def count(rows, color):
            cards={row.object_id:SimpleNamespace(object_id=row.object_id,zone=row.zone,phased_out=row.phased_out) for row in rows}
            by_id={row.object_id:row for row in rows}
            reads=[]
            resolver=_FixedPublicStateSnapshotResolver(SimpleNamespace(cards=cards),
                lambda card:(reads.append(card.object_id) or by_id[card.object_id]),None)
            value=resolver._public_fact_quantity(None,fact(color))
            self.assertTrue(all(by_id[key].zone=='battlefield' and not by_id[key].phased_out for key in reads))
            return value
        def row(key, colors, **kwargs):
            return ObjectQueryResult(key,key,'Public diagnostic','A','B','battlefield',colors=tuple(colors),**kwargs)
        from dataclasses import replace
        five=row('five','WUBRG',types=('artifact',))
        for color in 'WUBRG':
            with self.subTest(color=color):
                self.assertEqual(1,count([],color))
                self.assertEqual(1,count([five],color))
        red=row('red','R');blue=row('blue','U');second=row('blue2','U')
        self.assertEqual(1,count([red,blue],'R'))
        self.assertEqual(0,count([red,blue,second],'R'))
        self.assertEqual(1,count([red,blue,replace(second,phased_out=True)],'R'))
        self.assertEqual(1,count([red,blue,replace(second,zone='hand')],'R'))
        self.assertEqual(1,count([red,blue,row('colorless','',types=('artifact',))],'R'))
        self.assertEqual(0,count([five,blue],'R'))
        resolver=_FixedPublicStateSnapshotResolver(SimpleNamespace(cards={}),None,None)
        self.assertIsNone(resolver._public_fact_quantity(None,fact('R')))


class SourceExcludedPublicStatGroupCompilerTests(unittest.TestCase):
    @staticmethod
    def compile(text, *, permanent=True):
        from quorune.compiler.fixed_resolution_characteristics import fixed_resolution_characteristics_effect_template
        from quorune.attachment_references import AttachmentReferenceKind
        return fixed_resolution_characteristics_effect_template(
            text,source_name="Generic source",source_is_permanent=permanent,
            source_card_types=("creature",) if permanent else ("sorcery",),
            source_attachment_relation=None)

    def test_complete_signed_global_other_instruction_keeps_original_source_incarnation(self):
        from quorune.object_predicate import ObjectQuerySpec
        for power,toughness in ((-1,-1),(-2,-2),(2,-1)):
            text=f"All other creatures get {power:+}/{toughness:+} until end of turn."
            result=self.compile(text);self.assertIsNotNone(result)
            template,effects,targets,mechanics=result
            self.assertIsNone(targets);self.assertEqual("source-excluded-public-fixed-stats-eot-v1",template)
            effect,=effects;self.assertEqual((power,toughness),(effect["power"],effect["toughness"]))
            query=ObjectQuerySpec.from_dict(effect["predicate"])
            self.assertEqual((None,("creature",),"$source.zone_object"),(query.controller,query.types_all,query.exclude_ref))
            self.assertIn("cr-611-continuous-effects",mechanics)

    def test_unknown_source_and_unconsumed_lifecycle_or_filter_remain_closed(self):
        text="All other creatures get -1/-1 until end of turn."
        for permanent in (False,None):
            self.assertIsNone(self.compile(text,permanent=permanent))
        for bad in (text+" Draw a card.",text.replace("-1/-1","-X/-X"),
                text.replace("creatures","creatures of your choice"),text.replace("end of turn","your next turn"),
                text.replace("All other","All"),text.replace("-1/-1","+0/+0")):
            self.assertIsNone(self.compile(bad))

    def test_raw_query_contract_extends_only_plain_global_incarnation_exclusion(self):
        from quorune.object_predicate import ObjectQuerySpec
        from quorune.compiler.fixed_resolution_characteristic_queries import fixed_resolution_characteristic_query_is_closed
        q=ObjectQuerySpec(zones=("battlefield",),types_all=("creature",),exclude_ref="$source.zone_object")
        self.assertTrue(fixed_resolution_characteristic_query_is_closed(q,target_schema=None))
        self.assertTrue(fixed_resolution_characteristic_query_is_closed(replace(q,controller="$controller",exclude_ref="$source"),target_schema=None))
        for bad in (replace(q,exclude_ref="$source"),replace(q,types_all=("artifact",)),
                replace(q,subtypes_all=("elf",)),replace(q,excluded_controllers=("$controller",))):
            self.assertFalse(fixed_resolution_characteristic_query_is_closed(bad,target_schema=None))

    def test_generic_trigger_and_activation_keep_source_spans_and_existing_owner(self):
        from test_qualified_zone_event_queries import query_record
        r=load_default_capability_registry()
        for text in ("When this creature enters, all other creatures get -2/-2 until end of turn.",
                "{1}{B}, Remove a +1/+1 counter from this creature: All other creatures get -1/-1 until end of turn."):
            c=replace(query_record(text),type_line="Creature — Horror",power="3",toughness="3")
            ir=compile_oracle_card(c,capability_registry=r,capability_profile="commander_review")
            self.assertEqual("exact",ir.status,ir.material_residuals)
            node,=ir.faces[0].nodes
            self.assertEqual(text,node.text)
            self.assertEqual(text,c.oracle_text[node.span.start:node.span.end])
            self.assertIn("continuous.resolution.fixed_characteristics_until_end_of_turn",node.capability_dependencies)
            self.assertEqual("$source.zone_object",node.effects[0]["predicate"]["exclude_ref"])

    def test_source_zone_reference_becomes_none_after_departure_or_reentry(self):
        from types import SimpleNamespace
        from quorune.model import CardInstance
        from quorune.semantic_runtime.values import resolve_semantic_value
        card=CardInstance("source","source-ref","fixture:source","Generic source","A","B","battlefield")
        host=SimpleNamespace(state=SimpleNamespace(cards={card.object_id:card}))
        item=SimpleNamespace(source_object_id=card.object_id,context={"source_logical_object_id":card.logical_object_id})
        self.assertEqual(card.ref,resolve_semantic_value(host,"$source.zone_object",item))
        card.zone="graveyard";card.zone_change_counter+=1
        self.assertIsNone(resolve_semantic_value(host,"$source.zone_object",item))
        card.zone="battlefield"
        self.assertIsNone(resolve_semantic_value(host,"$source.zone_object",item))


class SourceExcludedPublicStatNativeFixture(InheritedNativeFixture):
    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition,DeckEntry
        from scripts.build_test_database import build_fixture_database
        cls.temporary=tempfile.TemporaryDirectory();root=Path(cls.temporary.name)
        base=json.loads((ROOT/"tests/fixtures/bound-effect-program-cards.json").read_text(encoding="utf-8"))
        base["cards"]=[r for r in base["cards"] if r["name"]=="Generic Bound Plains"];base["rulings"]=[]
        p=root/"base.json";p.write_text(json.dumps(base),encoding="utf-8")
        build_fixture_database([p,ROOT/"tests/fixtures/source-excluded-stat-group-cards.json"],root/"other-groups.sqlite3")
        cls.db=CardDatabase(root/"other-groups.sqlite3");cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition("Other creatures",[DeckEntry("Isamaru, Hound of Konda",1,"commander"),
            DeckEntry("Generic Bound Plains",30)],["Isamaru, Hound of Konda"])

    def stats(self,s,card):
        return tuple(s.engine._numeric_stat(card.object_id,k) for k in ("power","toughness"))

    def group(self,s,name="Colossal Dreadmaw"):
        return [self.add(s.engine,name,seat=seat,ref="other-group-"+seat) for seat in "ABCD"]


class SourceExcludedPublicStatNativeTests(SourceExcludedPublicStatNativeFixture,unittest.TestCase):
    def test_two_originals_admit_whole_and_demon_keeps_unrelated_return_residual(self):
        from quorune.card_programs import compile_card_program,bind_card_program_runtime
        for j,name in enumerate(("Shefet Archfiend","Festercreep")):
            s=self.session(6112400+j);source=self.add(s.engine,name,zone="hand");self.assert_closed(s,source)
            ir=compile_oracle_card(self.db.lookup(name),capability_registry=self.registry,capability_profile="commander_review")
            self.assertEqual("exact",ir.status,ir.material_residuals)
        c=self.db.lookup("Demon of Dark Schemes")
        p=compile_card_program(self.db,c,capability_registry=self.registry,capability_profile="commander_review")
        self.assertFalse(bind_card_program_runtime(p,capability_registry=self.registry,profile="commander_review")["strict_capability_ready"])

    def test_actual_paid_shefet_modifies_all_controllers_except_source_with_sba_privacy_load_and_replay(self):
        from quorune.record import authoritative_state_hash
        s=self.session(6112410);bodies=self.group(s)
        source=self.add(s.engine,"Shefet Archfiend",zone="hand")
        small=self.add(s.engine,"Memnite",seat="C")
        land=self.add(s.engine,"Swamp",seat="B")
        secret=self.add(s.engine,"Counterspell",seat="D",zone="hand",ref="other-group-private")
        self.assert_closed(s,source);self.prepare(s,mana={"C":5,"B":2});self.checkpoint(s)
        self.cast_for(s,"A",source);self.resolve_top(s)
        trigger,=[i for i in s.state.stack if i.source_object_id==source.object_id]
        self.assertFalse(trigger.targets)
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertFalse(any(s.state.players["A"].mana_pool.values()))
        self.assertEqual((5,5),self.stats(s,source))
        self.assertTrue(all(self.stats(s,c)==(4,4) for c in bodies))
        self.assertEqual("graveyard",s.state.cards[small.object_id].zone)
        self.assertEqual("battlefield",s.state.cards[land.object_id].zone)
        for viewer in "ABC":self.assertNotIn(secret.ref,json.dumps(s.packet("pilot:"+viewer,full=True)))
        self.replay(s,load=True)

    def test_actual_festercreep_pays_counter_and_mana_dies_before_independent_group_effect(self):
        from quorune.record import authoritative_state_hash
        s=self.session(6112420);bodies=self.group(s,"Grizzly Bears")
        source=self.add(s.engine,"Festercreep",zone="hand")
        self.add(s.engine,"Swamp");self.add(s.engine,"Wastes")
        self.assert_closed(s,source);self.prepare(s,mana={"C":1,"B":1});self.checkpoint(s)
        self.cast_for(s,"A",source);self.assertIsNone(self.resolve(s))
        self.assertEqual({"+1/+1":1},source.counters)
        self.priority(s,"A")
        action,=[r for r in s.packet("pilot:A",full=True)["decision"]["ctx"]["legal"]["actions"]
                 if r["id"].startswith("activate:"+source.ref+":")]
        command={"action_id":action["id"],"pay":"auto"}
        before=authoritative_state_hash(s.state)
        self.assertFalse(s.act("pilot:D",command).ok);self.assertEqual(before,authoritative_state_hash(s.state))
        result=s.act("pilot:A",command);self.assertTrue(result.ok,result.summary)
        self.assertEqual("graveyard",s.state.cards[source.object_id].zone)
        self.assertTrue(all(self.stats(s,c)==(2,2) for c in bodies))
        self.assertTrue(s.state.stack)
        self.assertTrue(all(s.state.cards[oid].tapped for oid in s.state.players["A"].zones["battlefield"]
            if s.state.cards[oid].printed_name in ("Swamp","Wastes")))
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertTrue(all(self.stats(s,c)==(1,1) for c in bodies))
        self.replay(s,load=True)

    def test_actual_source_blink_excludes_only_original_incarnation_and_recipients_lock_at_resolution(self):
        s=self.session(6112430);bodies=self.group(s)
        source=self.add(s.engine,"Shefet Archfiend",zone="hand")
        blink=self.add(s.engine,"Cloudshift",zone="hand",ref="other-source-blink")
        late=self.add(s.engine,"Cloudshift",seat="C",zone="hand",ref="other-recipient-blink")
        self.add(s.engine,"Plains");self.add(s.engine,"Plains",seat="C",ref="other-C-plains")
        self.assert_closed(s,source);self.prepare(s,mana={"C":5,"B":2});self.checkpoint(s)
        self.cast_for(s,"A",source);self.resolve_top(s);original=source.logical_object_id
        self.cast_for(s,"A",blink,[source.ref]);self.resolve_top(s)
        self.assertNotEqual(original,s.state.cards[source.object_id].logical_object_id)
        self.assertIsNone(self.resolve(s))
        self.assertEqual((3,3),self.stats(s,source))
        self.assertTrue(all(self.stats(s,c)==(2,2) for c in bodies))
        self.cast_for(s,"C",late,[bodies[2].ref]);self.assertIsNone(self.resolve(s))
        self.assertEqual((6,6),self.stats(s,bodies[2]))
        self.assertEqual((3,3),self.stats(s,source))
        s=self.replay(s,load=True)
        self.assertEqual((6,6),self.stats(s,bodies[2]))
        self.replay(s,load=True)


    def test_actual_post_modifier_fault_rolls_back_full_journal_event_and_priority_then_loads_and_retries(self):
        from quorune.errors import GameRuleError
        from quorune.record import authoritative_state_hash
        s=self.session(6112440);bodies=self.group(s)
        source=self.add(s.engine,"Shefet Archfiend",zone="hand")
        self.prepare(s,mana={"C":5,"B":2});self.checkpoint(s)
        self.cast_for(s,"A",source);self.resolve_top(s)
        from quorune.effect_runtime import zones_and_attachments as owner
        original=owner.create_resolution_continuous_effect;seen=[];failed=None;before=None
        def fault(*args,**kwargs):
            result=original(*args,**kwargs)
            seen.append(tuple(self.stats(s,c) for c in bodies))
            raise GameRuleError("Injected other-group post-modifier fault")
        with mock.patch.object(owner,"create_resolution_continuous_effect",side_effect=fault):
            for _ in range(16):
                actor=s.pending_principals()[0];before=authoritative_state_hash(s.state)
                result=s.act(actor,{"action_id":"pass"})
                if not result.ok:
                    self.assertIn("Injected other-group",result.summary);failed=actor;break
            else:self.fail("Native continuous owner was not reached")
        self.assertEqual([((4,4),)*4],seen)
        self.assertEqual(before,authoritative_state_hash(s.state))
        self.assertTrue(all(self.stats(s,c)==(6,6) for c in bodies))
        s=self.replay(s,load=True);result=s.act(failed,{"action_id":"pass"});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(s));self.assertEqual((5,5),self.stats(s,source))
        self.assertTrue(all(self.stats(s,c)==(4,4) for c in bodies));self.replay(s,load=True)

    def test_fresh_native_omitted_source_exclusion_mutant_is_killed_after_positive_paid_original(self):
        from quorune.effect_runtime import zones_and_attachments as owner
        method="test_actual_paid_shefet_modifies_all_controllers_except_source_with_sba_privacy_load_and_replay"
        baseline=unittest.TestResult();type(self)(method).run(baseline)
        self.assertEqual((0,0),(len(baseline.failures),len(baseline.errors)))
        original=owner.matching_battlefield_objects;seen=[]
        def mutant(host,predicate):
            if predicate.exclude_ref is not None and predicate.types_all==("creature",):
                seen.append(predicate.exclude_ref)
                predicate=replace(predicate,exclude_ref=None)
            return original(host,predicate)
        result=unittest.TestResult()
        with mock.patch.object(owner,"matching_battlefield_objects",mutant):type(self)(method).run(result)
        self.assertTrue(seen);self.assertEqual([],result.errors);self.assertEqual(1,len(result.failures))

    def test_actual_printed_shefet_cycling_pays_two_discards_and_draws_privately_without_entry_modifier(self):
        from quorune.record import authoritative_state_hash
        s=self.session(6112450);bodies=self.group(s)
        source=self.add(s.engine,"Shefet Archfiend",zone="hand")
        self.prepare(s,mana={"C":2});self.checkpoint(s)
        actions=s.packet("pilot:A",full=True)["decision"]["ctx"]["legal"]["actions"]
        action,=[r for r in actions if r["id"].startswith("activate:"+source.ref+":")]
        before=set(s.state.players["A"].zones["hand"])
        result=s.act("pilot:A",{"action_id":action["id"],"pay":"auto"});self.assertTrue(result.ok,result.summary)
        self.assertEqual("graveyard",s.state.cards[source.object_id].zone)
        self.assertFalse(any(s.state.players["A"].mana_pool.values()))
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        after=set(s.state.players["A"].zones["hand"])
        self.assertEqual(1,len(after-before))
        self.assertEqual(len(before),len(after))
        self.assertTrue(all(self.stats(s,c)==(6,6) for c in bodies))
        for oid in after-before:
            for viewer in "BCD":self.assertNotIn(s.state.cards[oid].ref,json.dumps(s.packet("pilot:"+viewer,full=True)))
        self.replay(s,load=True)


class SourceExcludedPublicStatWithdrawalTests(SourceExcludedPublicStatNativeFixture,unittest.TestCase):
    def test_genuine_verified_continuous_owner_withdrawal_blocks_both_originals_and_keeps_vanilla(self):
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        raw=read_capability_registry_document(ROOT/"quorune/rules/capability-registry.json")
        doc=read_evidence_document(ROOT/"platform/capability-evidence-declarations.json")
        known=set(discover_tests(ROOT).values())
        def verified(value):
            registry = build_verified_capability_registry(value, declaration_source=doc, discovered_test_ids=known)
            return registry
        baseline=verified(raw)
        originals=[self.db.lookup(name) for name in ("Shefet Archfiend","Festercreep")]
        deps={}
        for card in originals:
            ir=compile_oracle_card(card,capability_registry=baseline,capability_profile="commander_review")
            self.assertEqual("exact",ir.status,ir.material_residuals)
            deps[card.oracle_id]=tuple(d for face in ir.faces for node in face.nodes for d in node.capability_dependencies)
        cap="continuous.resolution.fixed_characteristics_until_end_of_turn"
        changed=deepcopy(raw);next(r for r in changed["capabilities"] if r["id"]==cap).update(status="blocked",blockers=["focused source-excluded owner withdrawal"])
        withdrawn=verified(changed)
        for card in originals:
            self.assertIn(cap,deps[card.oracle_id])
            self.assertNotEqual("exact",compile_oracle_card(card,capability_registry=withdrawn,capability_profile="commander_review").status)
            self.assertIn("status:"+cap+":blocked",withdrawn.closure(deps[card.oracle_id],profile="commander_review").blockers)
        self.assertEqual("exact",compile_oracle_card(self.db.lookup("Isamaru, Hound of Konda"),
            capability_registry=withdrawn,capability_profile="commander_review").status)


class EntryGroupCharacteristicTests(SourceExcludedPublicStatNativeFixture, unittest.TestCase):
    """CR 603.5 and 611.2c. The choice and the affected set belong to resolution."""

    def test_optional_group_applies_only_to_current_controlled_allies_and_replays(self):
        from quorune.record import authoritative_state_hash

        for index, (name, mana, keyword) in enumerate((
            ("Highland Berserker", {"C": 1, "R": 1}, "first strike"),
            ("Seascape Aerialist", {"C": 4, "U": 1}, "flying"),
            ("Joraga Bard", {"C": 3, "G": 1}, "vigilance"),
            ("Akoum Battlesinger", {"C": 1, "R": 1}, None),
        )):
            with self.subTest(name=name):
                game = self.session(6112510 + index)
                source = self.add(game.engine, name, zone="hand")
                ally = self.add(game.engine, "Expedition Envoy", ref="controlled-ally")
                foreign = self.add(game.engine, "Expedition Envoy", seat="B", ref="opposing-ally")
                other = self.add(game.engine, "Grizzly Bears")
                late = self.add(game.engine, "Expedition Envoy", ref="late-ally", zone="hand")
                self.add(game.engine, "Plains")
                scenario.prepare_checkpoint(self, game, source, mana=mana)
                self.cast_for(game, "A", source)
                self.resolve_top(game)
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                game = self.replay(game, load=True)
                command = {"action_id": "choose", "choice": "apply"}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = scenario.accepted_action(self, game.act, "pilot:A", command)
                self.settle(game)
                self.cast_for(game, "A", late)
                self.resolve_top(game)
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                result = game.act("pilot:A", {"action_id": "choose", "choice": "decline"})
                self.assertTrue(result.ok, result.summary)
                self.settle(game)
                for card in (source, ally, foreign, other, late):
                    affected = card.object_id in {source.object_id, ally.object_id}
                    if keyword:
                        current = game.engine._effective_card_data(game.state.cards[card.object_id])
                        self.assertEqual(affected, keyword in {k.casefold() for k in current["keywords"]})
                    else:
                        self.assertEqual((1 if card is source else 2) + int(affected), self.stats(game, card)[0])
                self.replay(game, load=True)

    def test_other_creature_group_excludes_source_across_controllers_and_replays(self):
        for index, (name, mana, stats) in enumerate((
            ("Harvester of Misery", {"C": 3, "B": 2}, (5, 4)),
            ("Phyrexian Driver", {"C": 2, "B": 1}, (1, 1)),
        )):
            with self.subTest(name=name):
                game = self.session(6112520 + index)
                source = self.add(game.engine, name, zone="hand", ref="other-source")
                bodies = self.group(game)
                mercenaries = [
                    self.add(game.engine, "Phyrexian Driver", seat=seat, ref="mercenary-" + seat)
                    for seat in "AC"
                ]
                scenario.prepare_checkpoint(self, game, source, mana=mana)
                self.cast_for(game, "A", source)
                self.resolve_top(game)
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(stats, self.stats(game, source))
                for card in bodies:
                    self.assertEqual((4, 4) if index == 0 else (6, 6), self.stats(game, card))
                for card in mercenaries:
                    if index == 0:
                        self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                    else:
                        self.assertEqual((2, 2), self.stats(game, card))
                self.replay(game, load=True)


class EntryGroupCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def compile(self, text):
        from test_qualified_zone_event_queries import query_record

        record = replace(query_record(text), type_line="Creature — Elf", power="2", toughness="2")
        return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

    def test_complete_subtype_clauses_keep_source_span_and_nearby_residuals(self):
        prefix = "When this creature enters, "
        other = "other Elf creatures get +2/-1 until end of turn."
        optional = "Whenever this creature or another Elf you control enters, you may have Elf creatures you control gain flying until end of turn."
        for text in (prefix + other, optional):
            ir = self.compile(text)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node, = ir.faces[0].nodes
            self.assertEqual(text, text[node.span.start:node.span.end])
            self.assertIn("continuous.resolution.fixed_characteristics_until_end_of_turn", node.capability_dependencies)
            effect, = node.effects
            if text == optional:
                self.assertIn("effect.choice.optional_fixed", node.capability_dependencies)
                self.assertEqual("offer_optional_effect", effect["op"])
                effect, = effect["effects"]
                self.assertEqual("$controller", effect["predicate"]["controller"])
            else:
                self.assertEqual("$source.zone_object", effect["predicate"]["exclude_ref"])
            self.assertEqual(("elf",), tuple(effect["predicate"]["subtypes_all"]))
        for text in (
            prefix + other.replace("Elf", "Unlistedtype"),
            prefix + other.replace("+2/-1", "+0/+0"),
            prefix + other.replace("end of turn", "your next turn"),
            prefix + other + " Invent an action.",
            optional.replace("gain flying", "gain flying if you attacked"),
            optional.replace("gain flying", "gain unknownability"),
            optional.replace("you control gain", "your team controls gain"),
        ):
            with self.subTest(text=text):
                self.assertTrue(self.compile(text).material_residuals)

    def test_other_subtype_set_is_not_a_generic_query_permission(self):
        from quorune.compiler.fixed_resolution_characteristics import other_creature_stats
        from quorune.rules.fixed_resolution_characteristic_shapes import fixed_resolution_characteristic_set_node_capabilities

        text = "Other Elf creatures get +1/+1 until end of turn."
        self.assertIsNone(other_creature_stats(text, entry=False))
        _, (effect,), _, mechanics = other_creature_stats(text, entry=True)

        def dependencies(value):
            return fixed_resolution_characteristic_set_node_capabilities(
                effects=(value,), target_schema=None, mechanic_ids=mechanics,
            )

        self.assertTrue(dependencies(effect))
        for changed in (
            {**effect, "keywords": ["Flying"]},
            {**effect, "power": True},
            {**effect, "power": 0, "toughness": 0},
            {**effect, "predicate": {**effect["predicate"], "subtypes_all": ["elf", "wizard"]}},
            {**effect, "predicate": {**effect["predicate"], "exclude_ref": "$source"}},
        ):
            self.assertFalse(dependencies(changed))
