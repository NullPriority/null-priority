"""Independent CR 107.3a/k and 602.2b: each activation chooses and pays its own X."""
from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from quorune.abilities import ActivatedAbility, parse_activated_abilities, reduced_requirements
from quorune.activation_x import ANNOUNCED_ACTIVATION_X_CAPABILITY, chosen_activation_x
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.compiler.activation_x_costs import announced_x_activation_cost
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler, activated_ability_catalog_descriptor
from scripts.build_test_database import build_fixture_database
from test_granted_skulk import record
import test_scalar_mill_wording as controls
from native_database_fixture import native_database_teardown, finish_bound_native_database
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


class AnnouncedActivationXCompilerTests(unittest.TestCase):
    def test_selected_artifact_tap_x_exact_source_and_strict_registration(self):
        from common import resolve_pinned_card_db
        from quorune.activation_x import ARTIFACT_TAP_X_CAPABILITY
        from quorune.carddb import CardDatabase
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.semantics import SemanticRegistry

        registry = load_default_capability_registry()
        with CardDatabase(resolve_pinned_card_db()) as db:
            card = db.by_oracle_id("2c0de95f-4269-439c-a1bc-faa11348b185")
            self.assertEqual("Relentless March — {X}, {T}, Tap X untapped artifacts you control: "
                             "Target opponent loses X life.", card.oracle_text)
            ir = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node, = ir.faces[0].nodes
            self.assertEqual(1, node.cost["announced_x_symbols"])
            self.assertTrue(node.cost["tap_source"])
            self.assertEqual("tap_announced_artifacts", node.cost["choices"][0]["k"])
            self.assertLessEqual({ARTIFACT_TAP_X_CAPABILITY, ANNOUNCED_ACTIVATION_X_CAPABILITY},
                                 set(node.capability_dependencies))
            program = compile_best_available_card_program(
                db, card, semantic_registry=SemanticRegistry(), capability_registry=registry,
                capability_profile="commander_review",
            )
            report = bind_card_program_runtime(program, capability_registry=registry, profile="commander_review")
            self.assertTrue(report["strict_capability_ready"], report)
            binding, = report["ability_bindings"]
            self.assertTrue(binding["strict"])
            self.assertFalse(binding["unregistered_legacy_operations"])

    def test_selected_artifact_tap_x_rejects_price_schema_and_result_mutants(self):
        text = "{X}, {T}, Tap X untapped artifacts you control: Target opponent loses X life."
        raw, = parse_activated_abilities(card_name="Test", oracle_text=text, keywords=())
        typed = announced_x_activation_cost(raw)
        self.assertTrue(typed.compiled_cost)
        self.assertEqual(typed, ActivatedAbility.from_dict(typed.to_dict()))
        choice, = typed.choices
        for changes in ({"another": False}, {"count": True}, {"count": 1}, {"card_type": "creature"},
                        {"zone": "graveyard"}, {"count_parameter": "x"}):
            with self.subTest(choice=changes), self.assertRaises(ValueError):
                replace(choice, **changes)
        for changes in ({"tap_source": False}, {"announced_x_symbols": 2}, {"choices": ()},
                        {"effect_text": "Each opponent loses X life."}, {"sorcery_speed": True}):
            with self.subTest(ability=changes), self.assertRaises(ValueError):
                replace(typed, **changes)
        registry = load_default_capability_registry()
        for changed in (text.replace("untapped", "tapped"), text.replace("opponent", "player"),
                        text.replace("artifacts", "creatures"), text.replace("{X}", "{X}{X}")):
            with self.subTest(unsupported=changed):
                ir = compile_oracle_card(record(changed, "Artifact Creature"),
                                         capability_registry=registry, capability_profile="commander_review")
                self.assertTrue(ir.material_residuals)
        from common import resolve_pinned_card_db
        from quorune.carddb import CardDatabase

        with CardDatabase(resolve_pinned_card_db()) as db:
            card = db.by_oracle_id("2c0de95f-4269-439c-a1bc-faa11348b185")
            self._verified_artifact_tap_withdrawals(card, registry)

    def _verified_artifact_tap_withdrawals(self, card, registry):
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from quorune.activation_x import ARTIFACT_TAP_X_CAPABILITY
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        profile = "commander_review"
        authorities = {ANNOUNCED_ACTIVATION_X_CAPABILITY, "activation.selected_tap.fixed",
                       "quantity_expression.declared_effect_amount", "target.revalidate_resolution"}
        owner = registry.capability(ARTIFACT_TAP_X_CAPABILITY)
        self.assertEqual(authorities, set(owner["dependencies"]))
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        tests = set(discover_tests(ROOT).values())

        def compile_card(current):
            return compile_oracle_card(card, capability_registry=current, capability_profile=profile)

        original = compile_card(registry)
        self.assertEqual("exact", original.status, original.material_residuals)
        control = registry.closure([ARTIFACT_TAP_X_CAPABILITY], profile=profile)
        self.assertTrue(control.trusted)
        observed = {}
        for missing in sorted(authorities | {ARTIFACT_TAP_X_CAPABILITY}):
            value = deepcopy(raw)
            next(row for row in value["capabilities"] if row["id"] == missing).update(
                status="blocked", blockers=["Withdrawn announced artifact tap authority"])
            withdrawn = build_verified_capability_registry(
                value, declaration_source=declarations, discovered_test_ids=tests,
            )
            self.assertTrue(withdrawn.evidence_fingerprint)
            closure = withdrawn.closure([ARTIFACT_TAP_X_CAPABILITY], profile=profile)
            marker = "status:" + missing + ":blocked"
            self.assertFalse(closure.trusted)
            self.assertIn(marker, closure.blockers)
            self.assertNotIn("evidence_index:unverified", closure.blockers)
            denied = compile_card(withdrawn)
            reasons = [b for residual in denied.material_residuals for b in residual.blockers]
            self.assertNotEqual("exact", denied.status)
            self.assertTrue(any(marker in b for b in reasons), (missing, reasons))
            self.assertFalse(any("evidence_index:unverified" in b for b in reasons), reasons)
            observed[missing] = dict(registry=withdrawn.fingerprint, evidence=withdrawn.evidence_fingerprint,
                                     closure=closure.fingerprint, reason=marker, residuals=len(denied.material_residuals))
        self.assertEqual(control.fingerprint,
                         registry.closure([ARTIFACT_TAP_X_CAPABILITY], profile=profile).fingerprint)
        self.assertEqual(original.semantic_hash, compile_card(registry).semantic_hash)
        return observed

    def test_corpus_assurance_requires_the_printed_cost_and_activation_x_authority(self):
        from quorune.compiler.target_effect_corpus_assurance import TargetEffectCorpusCollector, TargetEffectAssuranceError
        registry = load_default_capability_registry()
        for text in ('{X}, {T}: Target creature gets -X/+X until end of turn.',
                     '{X}{R}{G}, {T}: Target creature gets +X/+0 and gains trample until end of turn.'):
            card = record(text, 'Artifact')
            ir = compile_oracle_card(card, capability_registry=registry, capability_profile='commander_review')
            self.assertEqual('exact', ir.status, ir.material_residuals)
            TargetEffectCorpusCollector().observe(card, ir)
            node, = ir.faces[0].nodes
            lost = replace(node, capability_dependencies=tuple(value for value in node.capability_dependencies
                if value != ANNOUNCED_ACTIVATION_X_CAPABILITY))
            with self.assertRaisesRegex(TargetEffectAssuranceError, 'lost required capabilities'):
                TargetEffectCorpusCollector().observe(card, replace(ir, faces=(replace(ir.faces[0], nodes=(lost,)),)))
            unbound = replace(node, text=node.text.replace('{X}', '{1}'))
            with self.assertRaisesRegex(TargetEffectAssuranceError, 'outside the exact source grammar'):
                TargetEffectCorpusCollector().observe(card, replace(ir, faces=(replace(ir.faces[0], nodes=(unbound,)),)))

    def test_cost_roundtrip_counts_every_symbol_and_keeps_legacy_absence(self):
        raw,=parse_activated_abilities(card_name='Generic Source',oracle_text='{X}{X}{R}, {T}: You gain X life.',keywords=())
        ability=announced_x_activation_cost(raw)
        self.assertTrue(ability.compiled_cost)
        self.assertEqual(2,ability.announced_x_symbols)
        self.assertEqual(4,reduced_requirements(ability,announced_x=2)['GENERIC'])
        self.assertEqual(1,reduced_requirements(ability,announced_x=0)['R'])
        self.assertEqual(ability,ActivatedAbility.from_dict(ability.to_dict()))
        legacy,=parse_activated_abilities(card_name='Generic Source',oracle_text='{2}, {T}: You gain 2 life.',keywords=())
        self.assertNotIn('announced_x_symbols',legacy.to_dict())
        for value in (None,True,-1,1.5,'2'):
            with self.assertRaises(ValueError):chosen_activation_x(ability,{'x':value})
        for changes in ({'announced_x_symbols':True},{'announced_x_symbols':1},
                {'mana':{'GENERIC':0,'R':0}}, {'tap_source':False}):
            with self.assertRaises(ValueError):ActivatedAbility.from_dict({**ability.to_dict(),**changes})
        missing=ability.to_dict();missing.pop('announced_x_symbols')
        with self.assertRaises(ValueError):ActivatedAbility.from_dict(missing)
        self.assertIsNone(chosen_activation_x(legacy,{'x':2}))
        reduced=replace(ability,generic_reduction_per_legendary_creature=1)
        self.assertEqual(2,reduced_requirements(reduced,announced_x=2,legendary_creatures=2)['GENERIC'])
        descriptor=activated_ability_catalog_descriptor(ability)
        self.assertEqual(ability,ActivatedAbilityCatalogHandler().validate(descriptor))
        descriptor.pop('requires_complete_card_program')
        with self.assertRaises(ValueError):ActivatedAbilityCatalogHandler().validate(descriptor)

    def test_defined_restricted_and_variable_target_domains_remain_residual(self):
        registry=load_default_capability_registry()
        for text in ('{X}, {T}: Draw a card. X is the number of cards in an opponent\'s hand.',
                '{X}: This creature deals X damage to each creature and each player. Spend only black mana on X.',
                '{X}{G}: This creature gets +X/+X until end of turn. X can\'t be 0.',
                '{X}, {T}: Put a +1/+1 counter on target creature with power X.',
                '{X}: Tap X target creatures and X target lands.'):
            with self.subTest(text=text):
                ir=compile_oracle_card(record(text,'Creature'),capability_registry=registry,capability_profile='commander_review')
                self.assertNotEqual('exact',ir.status)
                self.assertTrue(ir.material_residuals)

    def test_withdrawn_activation_x_authority_keeps_complete_body_residual(self):
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        next(row for row in raw['capabilities'] if row['id']==ANNOUNCED_ACTIVATION_X_CAPABILITY).update(status='blocked',blockers=['withdrawn ordinary activation X'])
        ir=compile_oracle_card(record('{X}, {T}: You gain X life.','Artifact'),
            capability_registry=CapabilityRegistry(raw),capability_profile='commander_review')
        self.assertNotEqual('exact',ir.status);self.assertTrue(ir.material_residuals)

    def test_announced_cost_x_keeps_fixed_results_and_invariant_target_domain(self):
        for text in ('{X}, {T}: You gain 1 life.',
                '{X}: Target creature gets +X/+X until end of turn.'):
            ir=compile_oracle_card(record(text,'Artifact'),capability_registry=load_default_capability_registry(),
                capability_profile='commander_review')
            self.assertEqual('exact',ir.status,ir.material_residuals)
            capabilities={c for face in ir.faces for node in face.nodes for c in node.capability_dependencies}
            self.assertIn(ANNOUNCED_ACTIVATION_X_CAPABILITY,capabilities)


class AnnouncedActivationXRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    session=controls.ScalarMillWordingRuntimeTests.session
    add=controls.ScalarMillWordingRuntimeTests.add
    prepare=controls.ScalarMillWordingRuntimeTests.prepare
    cast=controls.ScalarMillWordingRuntimeTests.cast
    checkpoint=controls.ScalarMillWordingRuntimeTests.checkpoint
    resolve=controls.ScalarMillWordingRuntimeTests.resolve
    replay=controls.ScalarMillWordingRuntimeTests.replay
    until=controls.ScalarMillWordingRuntimeTests.until
    binding=controls.ScalarMillWordingRuntimeTests.binding

    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();path=Path(cls.temp.name)/'activation-X.sqlite3'
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / filename for filename in (
            "bound-effect-program-cards.json", "announced-x-activation-cards.json",
            "p2-support-catalog.json", "activation-view-equivalence-cards.json",
        )], path)
        finish_bound_native_database(cls, path, deck_name='Activation X', land_count=20)

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def action(self,session,source):
        return next(row for row in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
            if row['id'].startswith('activate:'+source.ref+':') and row.get('choice_schema',{}).get('x'))

    def private_replay(self,session,private):
        for viewer in 'ABD':self.assertNotIn(private.ref,json.dumps(session.packet('pilot:'+viewer,full=True)))
        self.assertIn(private.ref,json.dumps(session.packet('pilot:C',full=True)))
        return self.replay(session,load=True)

    def test_artifact_tap_x_zero_and_priority_timing(self):
        for i, state in enumerate(("ready", "sick", "tapped")):
            with self.subTest(state=state):
                game = self.session(71304200 + i)
                source = self.add(game.engine, "Necron Overlord")
                source.acquired_control_turn_count = game.state.players["A"].turns_begun if state == "sick" else -1
                source.tapped = state == "tapped"
                self.prepare(game, actor="A", active="B")
                self.checkpoint(game)
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offered = [a for a in actions if a["id"].startswith("activate:" + source.ref + ":")]
                command = {"action_id": "activate:" + source.ref + ":ab1", "targets": ["B"], "x": 0,
                           "cost_objects": [], "pay": "auto"}
                if state != "ready":
                    self.assertFalse(offered)
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
                    continue
                action, = offered
                self.assertEqual(0, action["choice_schema"]["x"]["maximum"])
                command["action_id"] = action["id"]
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                for targets in ([], ["A"], ["B", "C"]):
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "targets": targets})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual([0], [item.x_value for item in game.state.stack])
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(40, game.state.players["B"].life)
                self.replay(game, load=True)

    def test_artifact_tap_x_issued_cost_target_and_private_replay(self):
        from quorune.activation_x import announced_artifact_tap_dependencies
        from quorune.mana_provenance import add_mana

        game = self.session(71304210)
        source = self.add(game.engine, "Necron Overlord")
        source.acquired_control_turn_count = -1
        body = self.add(game.engine, "Generic Bound Mentor")
        body.acquired_control_turn_count = game.state.players["A"].turns_begun
        tool = self.add(game.engine, "Panacea")
        private = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand")
        add_mana(game.state.players["A"], {"C": 2}, restriction="x_cost_only")
        self.prepare(game, mana={"U": 1})
        self.checkpoint(game)
        self.assertTrue(self.binding(game, source)["strict_capability_ready"])
        program, = (row for row in game.engine.semantics.programs_for_oracle(source.oracle_id, event="activate")
                    if row.effects)
        self.assertTrue(announced_artifact_tap_dependencies(program))
        descriptor, = program.handlers
        for change, reason in (
            ({"mana": {**program.cost_schema["mana"], "GENERIC": 1}}, "no fixed mana"),
            ({"mana": {**program.cost_schema["mana"], "B": 1}}, "no fixed mana"),
            ({"choices": []}, "price marker"),
            ({"announced_x_symbols": None}, "price marker"),
        ):
            with self.subTest(coordinated=change):
                # Simulate coordinated drift after initial descriptor validation.
                # The binder must reject it even if both mutable views agree.
                mutant = replace(program, cost_schema={**program.cost_schema, **change})
                mutant.handlers = [{**descriptor, "ability": {**descriptor["ability"], **change}}]
                with self.assertRaisesRegex(ValueError, reason):
                    announced_artifact_tap_dependencies(mutant)
                rejected = bind_semantic_program_runtime(mutant, capability_registry=self.registry,
                                                         profile="commander_review")
                self.assertFalse(rejected["strict"], rejected)
                self.assertTrue(any("runtime_announced_artifact_tap:invalid:" in b for b in rejected["blockers"]),
                                rejected)
        for mutant in (
            replace(program, cost_schema={k: v for k, v in program.cost_schema.items()
                                          if k != "announced_x_symbols"}),
            replace(program, cost_schema={**program.cost_schema, "choices": []}),
            replace(program, cost_schema={**program.cost_schema, "tap_source": False}),
            replace(program, effects=({"op": "lose_life", "player": "$controller", "amount": 1},)),
            replace(program, target_schema={**program.target_schema, "player_relation": "any"}),
        ):
            bound = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(bound["strict"], bound)
        action = self.action(game, source)
        field = action["choice_schema"]["cost_objects"]
        self.assertEqual(("tap", "x", 0, 2), (field["payment"], field["count_from"], field["minimum"], field["maximum"]))
        self.assertEqual({body.ref, tool.ref}, set(field["legal_refs"]))
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": action["id"], "x": 2, "cost_objects": [tool.ref, body.ref], "targets": ["D"], "pay": "auto",
        })
        self.assertEqual(1, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual([2], [item.x_value for item in game.state.stack])
        self.assertEqual(40, game.state.players["D"].life)
        for card in (source, body, tool):
            self.assertTrue(game.state.cards[card.object_id].tapped)
            self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 40, 40, 38], [game.state.players[seat].life for seat in "ABCD"])
        self.private_replay(game, private)

        self._artifact_tap_commit_omission()

    def _artifact_tap_commit_omission(self):
        from quorune.rules import activation_costs

        commit = activation_costs.commit_fixed_tap_cost
        seen = []

        def omit_second(host, plan, *, tap_source=False):
            # Feed the real mutation owner a well-formed but incomplete plan.
            self.assertTrue(tap_source)
            self.assertEqual(2, plan.cost.count)
            self.assertEqual(2, len(plan.selected))
            seen.append(plan.selected[-1].object_ref)
            shorter = replace(plan, cost=replace(plan.cost, count=1), selected=plan.selected[:1])
            return commit(host, shorter, tap_source=tap_source)

        def observe():
            game = self.session(71304215)
            source = self.add(game.engine, "Necron Overlord")
            source.acquired_control_turn_count = -1
            first = self.add(game.engine, "Panacea", ref="tool-first")
            second = self.add(game.engine, "Sands of Delirium", ref="tool-second")
            self.prepare(game, mana={"C": 2})
            self.checkpoint(game)
            action = self.action(game, source)
            result = game.act("pilot:A", {"action_id": action["id"], "targets": ["D"], "x": 2,
                                          "cost_objects": [first.ref, second.ref], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual([2], [item.x_value for item in game.state.stack])
            self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
            self.assertEqual(40, game.state.players["D"].life)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(38, game.state.players["D"].life)
            return tuple(game.state.cards[c.object_id].tapped for c in (source, first, second))

        expected = (True, True, True)
        before = observe()
        self.assertEqual(expected, before)
        with patch.object(activation_costs, "commit_fixed_tap_cost", omit_second):
            omitted = observe()
        self.assertEqual(["tool-second"], seen)
        self.assertEqual((True, True, False), omitted)
        with self.assertRaises(AssertionError):
            self.assertEqual(expected, omitted)
        self.assertIs(activation_costs.commit_fixed_tap_cost, commit)
        restored = observe()
        self.assertEqual(expected, restored)
        return dict(before=before, omitted=omitted, restored=restored, interceptions=len(seen))

    def test_artifact_tap_x_rejects_stale_double_payment_and_rolls_back(self):
        self._assert_artifact_tap_offer_budget()
        game = self.session(71304211)
        source = self.add(game.engine, "Necron Overlord")
        source.acquired_control_turn_count = -1
        ring = self.add(game.engine, "Sol Ring")
        tool = self.add(game.engine, "Panacea")
        tapped = self.add(game.engine, "Whetwheel")
        tapped.tapped = True
        enemy = self.add(game.engine, "Sands of Delirium", seat="B")
        bear = self.add(game.engine, "Grizzly Bears")
        self.prepare(game)
        self.checkpoint(game)
        action = self.action(game, source)
        self.assertEqual([tool.ref], action["choice_schema"]["cost_objects"]["legal_refs"])
        self.assertEqual([tool.ref], action["cost_summary"]["choose_cost"][0]["legal_refs"])
        self.assertEqual(1, action["choice_schema"]["x"]["maximum"])
        self.assertEqual(1, action["choice_schema"]["cost_objects"]["maximum"])
        command = {"action_id": action["id"], "targets": ["C"], "x": 1, "cost_objects": [tool.ref], "pay": "auto"}
        invalid = [{"cost_objects": [bad]} for bad in (source.ref, ring.ref, tapped.ref, enemy.ref, bear.ref, "stale")]
        invalid.extend({"x": value} for value in (None, -1, True, "1", 1.5, 0, 2))
        invalid.extend([{"x": 2, "cost_objects": [tool.ref, tool.ref]}, {"pay_mana": False},
                        {"check_summoning_sickness": False}, {"cost_cards": [tool.ref]}])
        for change in invalid:
            with self.subTest(change=change):
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, **change})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertTrue(all(game.state.cards[c.object_id].tapped for c in (source, ring, tool)))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(39, game.state.players["C"].life)
        self.replay(game, load=True)

        # Either Ring can be selected while the other pays mana. Selecting
        # both would leave no payer, even though X=2 has a valid selection.
        joint = self.session(71304213)
        leader = self.add(joint.engine, "Necron Overlord")
        leader.acquired_control_turn_count = -1
        first = self.add(joint.engine, "Sol Ring", ref="ring-first")
        second = self.add(joint.engine, "Sol Ring", ref="ring-second")
        spare = self.add(joint.engine, "Panacea")
        self.prepare(joint)
        self.checkpoint(joint)
        offer = self.action(joint, leader)
        self.assertEqual({first.ref, second.ref, spare.ref}, set(offer["choice_schema"]["cost_objects"]["legal_refs"]))
        self.assertEqual(2, offer["choice_schema"]["x"]["maximum"])
        paired = {"action_id": offer["id"], "targets": ["D"], "x": 2, "pay": "auto"}
        assert_rejected_action_preserves_state_hash(
            self, joint, "pilot:A", {**paired, "cost_objects": [first.ref, second.ref]},
        )
        scenario.accepted_action(self, joint.act, "pilot:A", {**paired, "cost_objects": [first.ref, spare.ref]})
        self.assertTrue(all(joint.state.cards[c.object_id].tapped for c in (leader, first, second, spare)))
        self.assertIsNone(self.resolve(joint))
        self.assertEqual(38, joint.state.players["D"].life)

        from quorune.rules.activation.commit import commit_activation
        from quorune.rules.activation.model import ActivationProposalError, ActivationProposalRequest
        from quorune.rules.activation.proposal import build_activation_proposal

        stale = self.session(71304212)
        leader = self.add(stale.engine, "Necron Overlord")
        leader.acquired_control_turn_count = -1
        chosen = self.add(stale.engine, "Panacea")
        self.prepare(stale, mana={"C": 1})
        submission = {"source": leader.ref, "ability": "ab1", "pay": "auto", "x": 1,
                      "cost_objects": [chosen.ref], "targets": ["B"]}
        request = ActivationProposalRequest.from_submission("A", submission)
        plan = build_activation_proposal(stale.engine, request, record_optimization=False)
        chosen.tapped = True
        before = authoritative_state_hash(stale.state)
        with self.assertRaises(ActivationProposalError):
            commit_activation(stale.engine, plan, submission)
        self.assertEqual(before, authoritative_state_hash(stale.state))

    def _assert_artifact_tap_offer_budget(self):
        from quorune import cost_payments
        from quorune.mana import ManaMode, ManaSource
        from quorune.rules.activation import announced_artifact_payment as payment

        game = self.session(71304214)
        engine = game.engine
        source = self.add(engine, "Necron Overlord")
        source.acquired_control_turn_count = -1
        self.prepare(game)
        ability, = (a for a in engine._activated_abilities(source) if a.chooses_activation_x)
        colors = "WUBRGC"
        alternatives = [
            tuple(ManaMode({color: 1}) for bit, color in enumerate(colors) if mask & (1 << bit))
            for mask in range(1, 31)
        ]
        treasure = tuple(ManaMode({c: 1}, side_effects=({"op": "sacrifice_source"},)) for c in colors)
        mixed = [(), (ManaMode({"C": 1}),), (ManaMode({"R": 3}),), (ManaMode({"G": 3}),)]
        for modes, pool, maximum in (
            (alternatives, 0, 15),
            ([treasure] * 1000 + [()] * 500, 0, 750),
            (mixed, 2, 3),
        ):
            with self.subTest(candidates=len(modes)):
                refs = [f"artifact-{i}" for i in range(len(modes))]
                sources = [ManaSource(ref, ref, "Mana source", choices)
                           for ref, choices in zip(refs, modes, strict=True) if choices]
                game.state.players["A"].mana_pool["C"] = pool
                # Bound work structurally. An accidental subset search must fail
                # on its first scalar probe instead of exhausting a large board.
                with (patch.object(engine, "available_mana_sources", return_value=sources) as discover,
                      patch.object(engine, "_target_snapshot", side_effect=lambda ref: {"object_id": ref}),
                      patch.object(payment, "activation_requirements", wraps=payment.activation_requirements) as price,
                      patch.object(cost_payments, "cost_affordability_quote",
                                   return_value=self.fail) as quote):
                    legal, ceiling = payment.artifact_tap_x_offer(engine, "A", source, ability, refs, ("B",))
                self.assertEqual(refs, legal)
                self.assertEqual(maximum, ceiling)
                self.assertLessEqual(price.call_count, 1 + len(refs).bit_length())
                self.assertLessEqual(discover.call_count, 1)
                self.assertLessEqual(quote.call_count, 1)

        # Force the planner route, where only one candidate can fund a
        # two-mana price while the others remain free for selected taps.
        payers = [ManaSource(str(i), str(i), "Mana source", (ManaMode({"C": n}),))
                  for i, n in enumerate((1, 1, 2))]
        game.state.players["A"].mana_pool["C"] = 0
        with patch.object(engine, "available_mana_sources", return_value=payers):
            pay = cost_payments.cost_affordability_quote(engine, "A", spend_context=None)
            ids = frozenset(p.object_id for p in payers)
            self.assertTrue(pay({"GENERIC": 2}, source_budget=(ids, 1)))
            self.assertFalse(pay({"GENERIC": 3}, source_budget=(ids, 1)))
            self.assertTrue(pay({"GENERIC": 3}, source_budget=(ids, 2)))
            self.assertFalse(pay({"GENERIC": 1}, source_budget=(ids, 0)))

    def test_artifact_tap_x_resolves_independently_and_rechecks_opponent(self):
        for i, remove_source in enumerate((True, False)):
            with self.subTest(remove_source=remove_source):
                game = self.session(71304220 + i)
                source = self.add(game.engine, "Necron Overlord")
                source.acquired_control_turn_count = -1
                tool = self.add(game.engine, "Panacea")
                removal = self.add(game.engine, "Disenchant", zone="hand")
                self.prepare(game, mana={"C": 2, "W": 1})
                self.checkpoint(game)
                scenario.accepted_action(self, game.act, "pilot:A", {
                    "action_id": self.action(game, source)["id"], "x": 1, "cost_objects": [tool.ref],
                    "targets": ["C"], "pay": "auto",
                })
                if remove_source:
                    self.cast(game, "A", removal, [source.ref])
                else:
                    self.until(game, lambda s: s.state.pending_decision.kind == "priority"
                               and s.pending_principals() == ["pilot:C"])
                    scenario.accepted_action(self, game.act, "pilot:C",
                                             {"action_id": "concede", "choices": {"confirm_concede": True}})
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard" if remove_source else "battlefield", game.state.cards[source.object_id].zone)
                self.assertTrue(game.state.cards[tool.object_id].tapped)
                self.assertEqual(39 if remove_source else 40, game.state.players["C"].life)
                self.assertEqual([40] * 3, [game.state.players[seat].life for seat in "ABD"])
                self.replay(game, load=True)

    def test_unknown_body_and_partial_sibling_cannot_expose_paid_x_activation(self):
        for index,name in enumerate(('Generic Unknown X','Generic Partial X','Ent-Draught Basin')):
            with self.subTest(name=name):
                session=self.session(71201100+index);source=self.add(session.engine,name)
                source.acquired_control_turn_count=-1
                self.prepare(session,mana={'C':12,'G':4,'R':4});self.checkpoint(session)
                self.assertFalse(self.binding(session,source)['strict_capability_ready'])
                actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
                self.assertFalse(any(row['id'].startswith('activate:'+source.ref+':') and row.get('choice_schema',{}).get('x') for row in actions))
                before=authoritative_state_hash(session.state)
                result=session.act('pilot:A',{'action_id':'activate:'+source.ref+':ab1','x':2,'pay':'auto'})
                self.assertFalse(result.ok,result.summary);self.assertEqual(before,authoritative_state_hash(session.state))

    def test_omitted_cost_capability_cannot_bind_executable_catalog(self):
        session=self.session(71201110);source=self.add(session.engine,"Belbe's Armor")
        programs=session.engine.semantics.programs_for_oracle(source.oracle_id,event='activate')
        program=next(value for value in programs if value.effects)
        self.assertTrue(bind_semantic_program_runtime(program,capability_registry=self.registry,profile='commander_review')['strict'])
        dependencies=tuple(value for value in program.capability_dependencies if value!=ANNOUNCED_ACTIVATION_X_CAPABILITY)
        missing=replace(program,capability_dependencies=dependencies,
            capability_closure=self.registry.closure(dependencies,profile='commander_review').to_dict())
        bound=bind_semantic_program_runtime(missing,capability_registry=self.registry,profile='commander_review')
        self.assertFalse(bound['strict'])
        self.assertIn('capability:undeclared_runtime_dependency:'+ANNOUNCED_ACTIVATION_X_CAPABILITY,bound['blockers'])

    def test_original_panacea_double_x_shield_prevents_only_the_chosen_amount(self):
        session=self.session(71201120);source=self.add(session.engine,'Panacea')
        target=self.add(session.engine,'Grizzly Bears',seat='B')
        bolt=self.add(session.engine,'Lightning Bolt',seat='B',zone='hand')
        shock=self.add(session.engine,'Shock',seat='B',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        session.state.players['B'].mana_pool['R']=2
        self.prepare(session,mana={'C':5});self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        action=self.action(session,source)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'x':2,'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.assertEqual(1,session.state.players['A'].mana_pool['C'])
        self.assertTrue(session.state.cards[source.object_id].tapped)
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.cast(session,'B',bolt,[target.ref]);self.assertIsNone(self.resolve(session))
        self.assertEqual('battlefield',session.state.cards[target.object_id].zone)
        self.assertEqual(1,session.state.cards[target.object_id].marked_damage)
        self.cast(session,'B',shock,[target.ref]);self.assertIsNone(self.resolve(session))
        self.assertEqual('graveyard',session.state.cards[target.object_id].zone)
        self.private_replay(session,private)

    def test_original_drana_uses_one_chosen_x_for_target_and_source_results(self):
        session=self.session(71201121);source=self.add(session.engine,'Drana, Kalastria Bloodchief')
        target=self.add(session.engine,'Grizzly Bears',seat='B')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session,mana={'C':3,'B':2});self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        action=self.action(session,source)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'x':2,'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual((1,0),tuple(session.state.players['A'].mana_pool[color] for color in ('C','B')))
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual('graveyard',session.state.cards[target.object_id].zone)
        self.assertEqual((6,4),tuple(session.engine._numeric_stat(source.object_id,stat) for stat in ('power','toughness')))
        self.private_replay(session,private)

    def test_original_sands_mills_exact_x_for_only_the_chosen_player(self):
        session=self.session(71201122);source=self.add(session.engine,'Sands of Delirium')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session,mana={'C':3});self.checkpoint(session)
        libraries={seat:tuple(player.zones['library']) for seat,player in session.state.players.items()}
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        action=self.action(session,source)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':['B'],'x':2,'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual(1,session.state.players['A'].mana_pool['C'])
        for seat in 'ABCD':self.assertEqual(2 if seat=='B' else 0,len(libraries[seat])-len(session.state.players[seat].zones['library']))
        self.private_replay(session,private)

    def test_original_merfolk_draws_x_but_adds_one_counter_and_exhaust_stays_used(self):
        session=self.session(71201123);source=self.add(session.engine,'Mindspring Merfolk')
        merfolk=self.add(session.engine,'Merfolk of the Pearl Trident')
        other=self.add(session.engine,'Grizzly Bears')
        enemy=self.add(session.engine,'Merfolk of the Pearl Trident',seat='B',ref='enemy-merfolk')
        untap=self.add(session.engine,'Burst of Energy',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        source.acquired_control_turn_count=-1
        self.prepare(session,mana={'C':3,'U':2,'W':1});self.checkpoint(session)
        hand=set(session.state.players['A'].zones['hand'])
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        action=self.action(session,source)
        accepted = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':action['id'],'x':2,'pay':'auto'})
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        current=set(session.state.players['A'].zones['hand'])
        self.assertEqual(len(hand)+2,len(current))
        for oid in current-hand:
            ref=session.state.cards[oid].ref
            self.assertIn(ref,json.dumps(session.packet('pilot:A',full=True)))
            for viewer in 'BCD':self.assertNotIn(ref,json.dumps(session.packet('pilot:'+viewer,full=True)))
        for card in (source,merfolk):self.assertEqual(1,session.state.cards[card.object_id].counters.get('+1/+1',0))
        for card in (other,enemy):self.assertEqual(0,session.state.cards[card.object_id].counters.get('+1/+1',0))
        self.cast(session,'A',untap,[source.ref]);self.assertIsNone(self.resolve(session))
        self.assertFalse(session.state.cards[source.object_id].tapped)
        actions=session.packet(session.pending_principals()[0],full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(row['id']==action['id'] for row in actions))
        before=authoritative_state_hash(session.state)
        result=session.act('pilot:A',{'action_id':action['id'],'x':0,'pay':'auto'})
        self.assertFalse(result.ok,result.summary);self.assertEqual(before,authoritative_state_hash(session.state))
        self.private_replay(session,private)

    def test_original_ballista_uses_current_combat_target_domain(self):
        session=self.session(71201125);source=self.add(session.engine,'Ballista Squad')
        target=self.add(session.engine,'Grizzly Bears')
        lands=[self.add(session.engine,'Generic Bound Plains',ref='ballista-plains-'+str(i)) for i in range(3)]
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        source.acquired_control_turn_count=-1;target.acquired_control_turn_count=-1
        self.prepare(session);self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(row['id'].startswith('activate:'+source.ref+':') and row.get('choice_schema',{}).get('x') for row in actions))
        self.until(session,lambda s:s.state.pending_decision.kind=='combat.attackers')
        attacked=session.act('pilot:A',{'action_id':'attack','attackers':{target.ref:'B'}})
        self.assertTrue(attacked.ok,attacked.summary)
        self.until(session,lambda s:s.state.pending_decision.kind=='priority' and s.pending_principals()==['pilot:A'])
        action=self.action(session,source)
        result=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'x':2,'pay':'auto'})
        self.assertTrue(result.ok,result.summary)
        self.assertTrue(all(session.state.cards[land.object_id].tapped for land in lands))
        self.assertTrue(session.state.cards[source.object_id].tapped)
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual('graveyard',session.state.cards[target.object_id].zone)
        self.assertEqual(40,session.state.players['B'].life)
        self.private_replay(session,private)

    def test_announced_x_does_not_retarget_a_blinked_incarnation_or_refund_price(self):
        session=self.session(71201126);source=self.add(session.engine,"Belbe's Armor")
        target=self.add(session.engine,'Grizzly Bears')
        blink=self.add(session.engine,'Cloudshift',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session,mana={'C':3,'W':1});self.checkpoint(session)
        action=self.action(session,source)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'x':2,'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);old=target.logical_object_id
        self.cast(session,'A',blink,[target.ref])
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        current=session.state.cards[target.object_id]
        self.assertEqual('battlefield',current.zone);self.assertNotEqual(old,current.logical_object_id)
        self.assertEqual((2,2),tuple(session.engine._numeric_stat(target.object_id,stat) for stat in ('power','toughness')))
        self.assertEqual(1,session.state.players['A'].mana_pool['C'])
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.private_replay(session,private)

    def test_original_whetwheel_hides_x_face_down_then_uses_artifact_tap_price(self):
        session=self.session(71201124);source=self.add(session.engine,'Whetwheel',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session,mana={'C':12});self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        morph=next(row for row in actions if row['id']=='cast-morph:'+source.ref)
        accepted=session.act('pilot:A',{'action_id':morph['id'],'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary)
        self.assertIsNone(self.resolve(session))
        self.assertTrue(session.state.cards[source.object_id].face_down)
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(row['id'].startswith('activate:'+source.ref+':') and row.get('choice_schema',{}).get('x') for row in actions))
        turn=next(row for row in actions if row['id']=='turn-face-up:'+source.ref)
        result=session.act('pilot:A',{'action_id':turn['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.assertFalse(session.state.cards[source.object_id].face_down)
        self.assertEqual('Artifact',session.engine._effective_card_data(session.state.cards[source.object_id])['type_line'])
        before=len(session.state.players['B'].zones['library'])
        action=self.action(session,source)
        result=session.act('pilot:A',{'action_id':action['id'],'targets':['B'],'x':2,'pay':'auto'})
        self.assertTrue(result.ok,result.summary)
        self.assertEqual(2,session.state.players['A'].mana_pool['C'])
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual(before-2,len(session.state.players['B'].zones['library']))
        self.private_replay(session,private)

    def test_paid_x_equipment_grants_power_only_to_the_equipped_creature(self):
        from quorune.attachments import attach_objects

        for x in (0, 3):
            with self.subTest(x=x):
                game = self.session(71201083 + x)
                source = self.add(game.engine, "Demonspine Whip")
                bearer = self.add(game.engine, "Grizzly Bears")
                other = self.add(game.engine, "Grizzly Bears", seat="B", ref="OTHER")
                attach_objects(game.state.cards, source, bearer, source_timestamp=source.zone_timestamp,
                               players=game.state.players)
                scenario.prepare_checkpoint(self, game, mana={"C": 3})
                self.assertTrue(self.binding(game, source)["strict_capability_ready"])
                command = {"action_id": self.action(game, source)["id"], "pay": "auto", "x": x}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {**command, "x": 4}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                accepted = scenario.accepted_action(self, game.act, "pilot:A", command)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(2 + x, game.engine._numeric_stat(bearer.object_id, "power"))
                self.assertEqual(2, game.engine._numeric_stat(bearer.object_id, "toughness"))
                self.assertEqual(2, game.engine._numeric_stat(other.object_id, "power"))
                self.replay(game, load=True)

    def test_original_armor_prices_chosen_x_then_keeps_it_after_source_destruction(self):
        session=self.session(71201001)
        source=self.add(session.engine,"Belbe's Armor")
        target=self.add(session.engine,'Grizzly Bears',seat='B')
        removal=self.add(session.engine,'Disenchant',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session,mana={'C':5,'W':2});self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        action=self.action(session,source);self.assertEqual(0,action['choice_schema']['x']['minimum'])
        command={'action_id':action['id'],'targets':[target.ref],'x':2,'pay':'auto'}
        before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:D',command).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        for bad in (None,-1,True,1.5,'2',100):
            with self.subTest(x=bad):
                self.assertFalse(session.act('pilot:A',{**command,'x':bad}).ok)
                self.assertEqual(before,authoritative_state_hash(session.state))
        missing={k:v for k,v in command.items() if k!='x'}
        self.assertFalse(session.act('pilot:A',missing).ok)
        self.assertEqual(before,authoritative_state_hash(session.state))
        accepted=session.act('pilot:A',command);self.assertTrue(accepted.ok,accepted.summary)
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.assertEqual(3,session.state.players['A'].mana_pool['C'])
        self.assertEqual(2,session.state.stack[-1].x_value)
        session=self.replay(session,load=True)
        self.cast(session,'A',removal,[source.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual('graveyard',session.state.cards[source.object_id].zone)
        self.assertEqual((0,4),tuple(session.engine._numeric_stat(target.object_id,x) for x in ('power','toughness')))
        self.private_replay(session,private)

    def test_two_original_spider_activations_keep_separate_x_and_colored_payment(self):
        session=self.session(71201002)
        source=self.add(session.engine,'Silklash Spider');source.acquired_control_turn_count=-1
        flying=self.add(session.engine,'Wind Drake',seat='B')
        ground=self.add(session.engine,'Grizzly Bears',seat='C')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session,mana={'C':5,'G':4});self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        action=self.action(session,source)
        for x in (1,3):
            result=session.act('pilot:A',{'action_id':action['id'],'x':x,'pay':'auto'});self.assertTrue(result.ok,result.summary)
            session.engine.pump()
        self.assertEqual([1,3],[item.x_value for item in session.state.stack])
        from quorune.rules.stack_controller_payment_cost import referenced_cost_x
        first, second = session.state.stack
        for entry, expected in ((second, 3), (first, 1)):
            self.assertEqual(expected, referenced_cost_x(
                session.engine, ref=entry.ref, stack_id=entry.stack_id))
        before = authoritative_state_hash(session.state)
        with self.assertRaises(ValueError):
            referenced_cost_x(session.engine, ref=first.ref, stack_id=second.stack_id)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertEqual(1,session.state.players['A'].mana_pool['C'])
        self.assertEqual(0,session.state.players['A'].mana_pool['G'])
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual('graveyard',session.state.cards[flying.object_id].zone)
        self.assertEqual('battlefield',session.state.cards[ground.object_id].zone)
        self.assertEqual(0,session.state.cards[ground.object_id].marked_damage)
        self.private_replay(session,private)

    def test_double_x_price_and_zero_are_independent_paid_activations(self):
        session=self.session(71201003)
        source=self.add(session.engine,'Generic Double X Life')
        zero=self.add(session.engine,'Oracle of Nectars');zero.acquired_control_turn_count=-1
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session,mana={'C':5});self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        action=self.action(session,source);result=session.act('pilot:A',{'action_id':action['id'],'x':2,'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.assertEqual(1,session.state.players['A'].mana_pool['C'])
        action=self.action(session,zero);result=session.act('pilot:A',{'action_id':action['id'],'x':0,'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.assertTrue(session.state.cards[zero.object_id].tapped)
        self.assertEqual([2,0],[item.x_value for item in session.state.stack])
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual(42,session.state.players['A'].life)
        self.private_replay(session,private)

    def test_activation_proposal_consumes_only_the_schedulers_target(self):
        """Exercise proposal plumbing with a synthetic delegation and real target validation."""
        from quorune.rules.activation.model import ActivationProposalError, ActivationProposalRequest
        from quorune.rules.activation.proposal import build_activation_proposal
        from quorune.rules.casting.proposal import AnnouncementRole
        from quorune.rules.action_proposals import thaw_json

        session = self.session(71201235)
        engine = session.engine
        source = self.add(engine, 'Drana, Kalastria Bloodchief')
        target = self.add(engine, 'Grizzly Bears', seat='B')
        scenario.prepare_checkpoint(self, session, mana={'C': 2, 'B': 2})
        ability = next(row for row in engine._activated_abilities(source) if row.chooses_activation_x)
        payload = {'source': source.ref, 'ability': ability.ability_id, 'x': 2, 'pay': 'auto'}
        request = ActivationProposalRequest.from_submission('A', payload)
        state = authoritative_state_hash(session.state)
        initial = AnnouncementRole.begin(request, source, 'txn:7', ('B', 'C', 'D'), (('targets', True),))
        nominated = initial.answer('A', initial.cursor, engine.active_seats, 'opponent', 'C')
        completed = nominated.answer('C', nominated.cursor, engine.active_seats, 'targets', [target.ref])
        with patch.object(engine, 'pending_announcement', create=True, return_value=(completed, 'txn:7')):
            forged = ActivationProposalRequest.from_submission('A', {**payload, 'targets': [source.ref]})
            with self.assertRaises(ActivationProposalError) as rejected:
                build_activation_proposal(engine, forged, record_optimization=False)
            self.assertEqual(rejected.exception.reason, 'invalid_announcement')
            proposal = build_activation_proposal(engine, request, record_optimization=False)
        self.assertEqual(proposal.targets, (target.ref,))
        self.assertEqual(proposal.seat, 'A')
        self.assertEqual(thaw_json(proposal.details)['announced_x'], 2)
        self.assertEqual(state, authoritative_state_hash(session.state))

    def test_three_is_charged_twice_but_resolves_once(self):
        session = self.session(71201234)
        source = self.add(session.engine, 'Generic Double X Life')
        private = self.add(session.engine, 'Generic Bound Growth', seat='C', zone='hand')
        scenario.prepare_checkpoint(self, session, mana={'C': 6})
        action = self.action(session, source)
        accepted = session.act('pilot:A', {'action_id': action['id'], 'x': 3, 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(0, session.state.players['A'].mana_pool['C'])
        self.assertEqual([3], [item.x_value for item in session.state.stack])
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(43, session.state.players['A'].life)
        self.private_replay(session, private)

    def test_activation_x_payment_and_retention_omissions_are_killed(self):
        method='test_original_armor_prices_chosen_x_then_keeps_it_after_source_destruction'
        with patch('quorune.rules.activation.x_costs.activation_requirements',return_value=({'GENERIC':0},2)):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()
        from quorune.rules.activation import commit
        original=commit._activation_stack_item
        def omit(*args,**kwargs):
            item=original(*args,**kwargs);item.x_value=None;return item
        with patch.object(commit,'_activation_stack_item',side_effect=omit):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()

    def test_original_wolf_run_keeps_colored_zero_price_and_cannot_pay_its_own_tap(self):
        session=self.session(71201004)
        source=self.add(session.engine,'Kessig Wolf Run')
        target=self.add(session.engine,'Grizzly Bears',seat='B')
        forest=self.add(session.engine,'Forest',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session,mana={'R':1});self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(row['id'].startswith('activate:'+source.ref+':') and row.get('choice_schema',{}).get('x') for row in actions))
        before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:A',{'action_id':'activate:'+source.ref+':ab2','targets':[target.ref],'x':0,'pay':'auto'}).ok)
        self.assertEqual(before,authoritative_state_hash(session.state))
        played=session.act('pilot:A',{'action_id':'play-land:'+forest.ref});self.assertTrue(played.ok,played.summary)
        action=self.action(session,source)
        self.assertEqual(1,action['cost_summary']['announced_x_symbols'])
        before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'x':1,'pay':'auto'}).ok)
        self.assertEqual(before,authoritative_state_hash(session.state))
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'x':0,'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary)
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.assertTrue(session.state.cards[forest.object_id].tapped)
        self.assertEqual(0,session.state.players['A'].mana_pool['R'])
        self.assertEqual(0,session.state.stack[-1].x_value)
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual((2,2),tuple(session.engine._numeric_stat(target.object_id,x) for x in ('power','toughness')))
        self.assertIn('trample',session.engine._combat_keywords(session.state.cards[target.object_id]))
        self.private_replay(session,private)

class HybridAnnouncedSacrificeCompilerTests(unittest.TestCase):
    PRICE_AND_RESULT = (
        "{X}{B/G}, {T}, Sacrifice another creature: Search your library for a creature card "
        "with mana value X or less, put it onto the battlefield, then shuffle. Activate only as a sorcery."
    )

    def test_hybrid_announced_payment_is_exact_and_neighbors_remain_material(self):
        registry = load_default_capability_registry()

        def compile(text):
            return compile_oracle_card(record(text, "Creature"), capability_registry=registry,
                                       capability_profile="commander_review")

        text = self.PRICE_AND_RESULT
        result = compile(text)
        self.assertEqual("exact", result.status, result.material_residuals)
        node, = result.faces[0].nodes
        self.assertEqual(1, node.cost["announced_x_symbols"])
        self.assertEqual({"B", "G"}, {
            next(color for color, amount in row["requirements"].items() if amount)
            for row in node.cost["mana_cost_options"]
        })
        self.assertEqual(1, node.cost["choices"][0]["other"])
        self.assertIn("activation.selected_zone_change.fixed", node.capability_dependencies)
        for changed in (
            text.replace("{B/G}", "{2/G}"), text.replace("{B/G}", "{B/G/P}"),
            text.replace("another creature", "another artifact"),
            text.replace("X or less", "X or greater"),
            text.replace(" Activate only as a sorcery.", ""),
            text + "\nUnknown materially unsupported instruction.",
        ):
            with self.subTest(changed=changed):
                self.assertTrue(compile(changed).material_residuals)
        with patch("quorune.compiler.activation_x_costs._announced_x_hybrid_sacrifice_cost", return_value=None):
            self.assertTrue(compile(text).material_residuals)


class HybridAnnouncedSacrificeRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = controls.ScalarMillWordingRuntimeTests.session
    add = controls.ScalarMillWordingRuntimeTests.add
    checkpoint = controls.ScalarMillWordingRuntimeTests.checkpoint
    resolve = controls.ScalarMillWordingRuntimeTests.resolve
    replay = controls.ScalarMillWordingRuntimeTests.replay

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / "hybrid-announced-sacrifice.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/announced-x-activation-cards.json",
            ROOT / "tests/fixtures/qualified-library-search-cards.json",
        ], path)
        finish_bound_native_database(cls, path, deck_name="Hybrid activation witnesses", land_count=20)

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def world(self, seed, mana, *, ready=True, offer_fodder=True, main_phase=True):
        session = self.session(seed)
        source = self.add(session.engine, "Fiend Artisan")
        source.acquired_control_turn_count = -1 if ready else session.state.players["A"].turns_begun
        fodder = self.add(session.engine, "Grizzly Bears", ref="own-fodder",
                          seat="A" if offer_fodder else "B")
        enemy = self.add(session.engine, "Grizzly Bears", ref="opposing-fodder", seat="B")
        artifact = self.add(session.engine, "Sol Ring", ref="artifact-fodder")
        artifact.tapped = True
        cards = {name: self.add(session.engine, name, zone="library", ref="library-witness-" + str(index))
                 for index, name in enumerate(("Ornithopter", "Ivy Elemental", "Grizzly Bears",
                                               "Elvish Archdruid", "Sol Ring"))}
        self.add(session.engine, "Ornithopter", seat="B", zone="library", ref="opposing-library-witness")
        self.add(session.engine, "Sol Ring", zone="graveyard", ref="graveyard-noncreature")
        self.add(session.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="opposing-graveyard")
        engine = session.engine
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase, engine.state.step = ("precombat_main", "main") if main_phase else ("beginning", "upkeep")
        engine.state.players["A"].mana_pool.update(mana)
        engine._grant_priority("A")
        engine.pump()
        self.assertTrue(controls.ScalarMillWordingRuntimeTests.binding(self, session, source)["strict_capability_ready"])
        self.checkpoint(session)
        return session, source, fodder, enemy, artifact, cards

    def offers(self, session, source):
        return [row for row in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                if row["id"].startswith("activate:" + source.ref + ":")]

    def reject(self, session, principal, response):
        assert_rejected_action_preserves_state_hash(self, session, "pilot:" + principal, response)

    def test_original_hybrid_announced_sacrifice_executes_both_arms_and_replays(self):
        for seed, x, mana, color, expected in (
            (71241100, 2, {"B": 1, "G": 1, "C": 2}, "B",
             {"Ivy Elemental", "Ornithopter", "Grizzly Bears"}),
            (71241101, 0, {"G": 1}, "G", {"Ornithopter"}),
        ):
            with self.subTest(x=x, color=color):
                session, source, fodder, enemy, artifact, cards = self.world(seed, mana)
                self.assertEqual(1, session.engine._numeric_stat(source.object_id, "power"))
                action, = self.offers(session, source)
                self.assertEqual(0, action["choice_schema"]["x"]["minimum"])
                self.assertEqual({fodder.ref}, set(action["cost_summary"]["choose_cost"][0]["legal_refs"]))
                options = {key: row["id"] for row in action["cost_options"] for key in ("B", "G")
                           if row["requirements"].get(key)}
                self.assertEqual({key for key in ("B", "G") if mana.get(key)}, set(options))
                command = {"action_id": action["id"], "pay": "auto", "x": x,
                           "cost_option": options[color], "cost_cards": [fodder.ref]}
                for invalid in (
                    {"x": True}, {"x": x + 50}, {"cost_option": "fabricated"},
                    {"cost_cards": [source.ref]}, {"cost_cards": [enemy.ref]}, {"cost_cards": [artifact.ref]},
                ):
                    self.reject(session, "A", {**command, **invalid})
                accepted = scenario.accepted_action(self, session.act, "pilot:A", command)
                self.assertTrue(session.state.cards[source.object_id].tapped)
                self.assertEqual("graveyard", session.state.cards[fodder.object_id].zone)
                self.assertEqual(2, session.engine._numeric_stat(source.object_id, "power"))
                remaining_mana = session.state.players["A"].mana_pool
                self.assertEqual(0, remaining_mana[color])
                self.assertEqual(x + 1, sum(mana.values()) - sum(remaining_mana.values()))
                self.assertEqual(x, session.state.stack[-1].x_value)
                session = self.replay(session, load=True)
                self.assertEqual("semantic.search", self.resolve(session).kind)
                schema = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal_actions"][0]["choice_schema"]
                self.assertEqual({cards[n].ref for n in expected}, set(schema["legal_refs"]))
                self.assertEqual((0, 1), (schema["minimum"], schema["maximum"]))
                for seat in "BCD":
                    for card in cards.values():
                        self.assertNotIn(card.ref, json.dumps(session.packet("pilot:" + seat, full=True)))
                for rejected in set(cards) - expected:
                    self.reject(session, "A", {"action_id": "choose", "search_cards": [cards[rejected].ref]})
                self.reject(session, "B", {"action_id": "choose", "search_cards": [cards["Ivy Elemental"].ref]})
                session = self.replay(session, load=True)
                chosen = [cards["Grizzly Bears"]] if x else []
                opponent_library = tuple(session.state.players["B"].zones["library"])
                own_library = tuple(session.state.players["A"].zones["library"])
                accepted = session.act("pilot:A", {"action_id": "choose", "search_cards": [c.ref for c in chosen]})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(opponent_library, tuple(session.state.players["B"].zones["library"]))
                self.assertNotEqual(own_library, tuple(session.state.players["A"].zones["library"]))
                if chosen:
                    current = session.state.cards[chosen[0].object_id]
                    self.assertEqual(("battlefield", "A", False), (current.zone, current.controller, current.tapped))
                else:
                    self.assertEqual(set(own_library), set(session.state.players["A"].zones["library"]))
                self.replay(session, load=True)

    def test_hybrid_runtime_binding_rejects_changed_price_and_search_bound(self):
        session, source, *_ = self.world(71241112, {"B": 1, "C": 2})
        program, = (value for value in session.engine.semantics.programs_for_oracle(source.oracle_id, event="activate")
                    if value.effects)
        for changed in (
            replace(program, cost_schema={**program.cost_schema, "announced_x_symbols": 2}),
            replace(program, cost_schema={**program.cost_schema, "choices": []}),
            replace(program, effects=({**program.effects[0], "selector": {"types": ["creature"],
                        "mana_value": {"maximum": 2}}},)),
        ):
            bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(bound["strict"], bound)

    def test_hybrid_activation_offer_requires_usable_source_timing_mana_and_fodder(self):
        cases = (
            ({"mana": {"C": 5}}, False),
            ({"mana": {"G": 1}, "ready": False}, False),
            ({"mana": {"G": 1}, "offer_fodder": False}, False),
            ({"mana": {"G": 1}, "main_phase": False}, False),
            ({"mana": {"G": 1}}, True),
        )
        for index, (settings, expected) in enumerate(cases):
            with self.subTest(settings=settings):
                session, source, *_ = self.world(71241110 + index, **settings)
                self.assertEqual(expected, bool(self.offers(session, source)))
                if not expected:
                    self.reject(session, "A", {"action_id": "activate:" + source.ref + ":ab2",
                                               "pay": "auto", "x": 0})
