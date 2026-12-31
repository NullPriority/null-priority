from __future__ import annotations
import scenario_protocol_fixture as scenario
import native_database_fixture as native_fixture
from quorune.rules.capabilities import read_capability_registry_document
from engine_advance_support import (
    clear_engine_priority,
    reset_session_checkpoint_and_logs,
)

"""CR 115.3/608.2c: one target occurrence, reused reference, printed order.

A targeted player draws then loses life; the ability controller is distinct.
A later 'it' refers to the same selected incarnation, preserving qualifiers.
Two explicit target clauses use independent choices through the shared sequence
owner, outside this grammar. A suspended replacement resumes after committed effects.
"""

from copy import deepcopy
from dataclasses import asdict, replace
from functools import partial
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from weakref import WeakKeyDictionary

from common import ROOT, keep_all
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.bound_effect_programs import (
    BOUND_EFFECT_PROGRAM_CAPABILITY as CAPABILITY,
    BOUND_EFFECT_PROGRAM_MECHANIC as MECHANIC,
    bound_effect_program_template,
)
from quorune.compiler.closed_effect_programs import closed_effect_program_template
from quorune.compiler.target_player_sequences import TARGET_PLAYER_SEQUENCE_CAPABILITY
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
from quorune.model import CardInstance, GameConfig
from quorune.oracle_ir import _reviewed_atomic_effect_template, compile_oracle_card, register_generated_programs
from quorune.util import stable_json
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.bound_effect_program_shapes import bound_effect_program_node_capabilities
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import _capability_validation_snapshot
from quorune.session import CommanderSession
from quorune.semantics import SemanticProgram, SemanticRegistry
from scripts.build_test_database import build_fixture_database
from scripts.work_selection_cohort_measurements import _bound_effect_program_measurement
from scripts import work_selection_cohort_measurements as cohort_measurements
from quorune.compiler.unlock_frontier import analyze_card_unlocks
from native_database_fixture import native_database_teardown


FIXTURE = ROOT / "tests/fixtures/bound-effect-program-cards.json"


def record(text, type_line="Instant"):
    return CardRecord(
        oracle_id="fixture:bound-compiler", name="Generic Bound Compiler Fixture",
        mana_cost="{G}", mana_value=1, type_line=type_line, oracle_text=text,
        power="2" if "Creature" in type_line else None,
        toughness="6" if "Creature" in type_line else None,
        loyalty=None, defense=None, colors=("G",), color_identity=("G",),
        keywords=(), produced_mana=(), layout="normal", released_at="2026-01-01",
        legalities={"commander":"legal"}, faces=(), raw={},
    )


def _binding_probe(*, effects, target_schema, coverage):
    return SemanticProgram(
        "fixture:bound-effect-probe", "Bound effect probe",
        effects=list(effects), target_schema=target_schema, coverage=list(coverage),
    )

class BoundEffectProgramCompilerTests(unittest.TestCase):
    def test_bound_creature_prevention_pronouns_preserve_closed_scope_shape(self):
        for text in (
            'Untap target creature. Prevent all damage that would be dealt to it this turn.',
            'Target creature gains flying until end of turn. Prevent all damage that would be dealt to that creature this turn.',
            'Put a +1/+1 counter on target creature. It gains flying until end of turn. Prevent all combat damage that would be dealt to it this turn.',
        ):
            ir=self.compile(text)
            self.assertEqual('exact',ir.status,ir.material_residuals)
            node=ir.faces[0].nodes[0]
            self.assertIn(CAPABILITY,node.capability_dependencies)
            self.assertIn('damage.prevention.persistent_amount',node.capability_dependencies)
            prevention=node.effects[-1]
            recipient=prevention['scope']['target_ref'] if prevention['subject']=='*' else prevention['subject']
            self.assertEqual('$target.0',recipient)
            from quorune.rules.prevention_component_shapes import fixed_prevention_component_capabilities
            self.assertIn('damage.prevention.persistent_amount',fixed_prevention_component_capabilities(
                effects=(prevention,),target_schema=node.target_schema,mechanic_ids=node.mechanics))
        for text in ('Tap target creature an opponent controls. Goad it.',
                     'Put a +1/+1 counter on target creature. Goad it.'):
            ir=self.compile(text)
            self.assertEqual('exact',ir.status,ir.material_residuals)
            self.assertEqual('$target.0',ir.faces[0].nodes[0].effects[-1]['card'])
        self.assertNotEqual('exact',self.compile('Untap target artifact. Goad it.').status)

    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def compile(self, text, type_line="Instant", registry=None):
        return compile_oracle_card(record(text, type_line), capability_registry=registry or self.registry,
                                   capability_profile="commander_review")

    def test_bound_effect_grammar_compiles_across_contexts(self):
        bodies = (
            "Target player draws two cards and loses 2 life.",
            "Target opponent discards a card, mills two cards, and loses 1 life.",
            "Each opponent discards a card and loses 2 life.",
            "You gain 3 life and get {E}{E}{E}.",
            "Untap target creature you control with power 2 or less. It gets +2/+2 and gains trample until end of turn.",
            "Tap target artifact or creature an opponent controls. Put a stun counter on it.",
            "Put a +1/+1 counter on target creature. That creature gains reach until end of turn. You gain 2 life.",
            "Target creature gets +2/+1 until end of turn. Put a flying counter on it. Untap it.",
            "Another target creature you control gains flying until end of turn. Untap it.",
        )
        for body in bodies:
            for text, kind in (
                (body, "Instant"), ("{1}, {T}: " + body, "Artifact"),
                ("When this creature enters, " + body, "Creature — Human"),
                ("Choose one —\n• " + body + "\n• Draw a card.", "Sorcery"),
            ):
                with self.subTest(text=text):
                    ir = self.compile(text, kind)
                    self.assertEqual("exact", ir.status, ir.material_residuals)
                    owner = TARGET_PLAYER_SEQUENCE_CAPABILITY if body in bodies[:2] else CAPABILITY
                    self.assertTrue(any(owner in n.capability_dependencies for f in ir.faces for n in f.nodes))
                    self.assertTrue(all(n.text == text[n.span.start:n.span.end] for f in ir.faces for n in f.nodes))

    def test_target_controller_damage_requires_one_typed_public_antecedent(self):
        from quorune.rules.closed_effect_program_shapes import closed_effect_program_runtime_dependencies
        from quorune.target_controller_information import (
            TARGET_CONTROLLER_INFORMATION_CAPABILITY, target_controller_reference,
        )

        damage = "Generic Bound Compiler Fixture deals 2 damage to that creature's controller."
        text = "Destroy target creature. " + damage
        ir = self.compile(text)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node = ir.faces[0].nodes[0]
        self.assertEqual(1, node.target_schema["count"])
        self.assertEqual(target_controller_reference(), node.effects[1]["target"])
        self.assertIn(TARGET_CONTROLLER_INFORMATION_CAPABILITY, node.capability_dependencies)
        self.assertIn(CAPABILITY, node.capability_dependencies)
        probe = _binding_probe(target_schema=node.target_schema, effects=node.effects, coverage=node.mechanics)
        self.assertIn(TARGET_CONTROLLER_INFORMATION_CAPABILITY, closed_effect_program_runtime_dependencies(probe))
        first, second = node.effects
        for effects, schema, mechanics in (
            ((second, first), node.target_schema, node.mechanics),
            ((first, {**second, "target": target_controller_reference(1)}), node.target_schema, node.mechanics),
            (node.effects, {**node.target_schema, "up_to": True}, node.mechanics),
            (node.effects, node.target_schema, tuple(mechanic for mechanic in node.mechanics if mechanic != MECHANIC)),
        ):
            with self.subTest(effects=effects, schema=schema, mechanics=mechanics):
                forged = _binding_probe(target_schema=schema, effects=effects, coverage=mechanics)
                with self.assertRaisesRegex(ValueError, "preceding closed target instruction"):
                    closed_effect_program_runtime_dependencies(forged)
        for unsupported in (
            damage,
            "Destroy target artifact or creature. " + damage,
            "Tap up to one target creature. " + damage,
            "Destroy target creature. If it died, " + damage,
            "Destroy target creature. " + damage.replace("2 damage", "X damage"),
            "Choose one —\n• Draw a card.\n• " + text,
            "Choose two —\n• Target player draws a card.\n• " + text,
        ):
            with self.subTest(unsupported=unsupported):
                self.assertNotEqual("exact", self.compile(unsupported).status)

    def test_target_controller_damage_tail_omission_is_killed(self):
        text = "Destroy target artifact. Generic Bound Compiler Fixture deals 2 damage to that artifact's controller."
        self.assertEqual("exact", self.compile(text).status)
        with patch("quorune.compiler.bound_effect_programs._target_controller_damage_tail", return_value=None):
            self.assertNotEqual("exact", self.compile(text).status)

    def test_damage_and_controller_loss_require_one_closed_creature_reference(self):
        from quorune.target_controller_information import target_controller_reference

        text = "{T}: This creature deals 2 damage to target creature and that creature's controller loses 3 life."
        ir = self.compile(text, "Creature")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        damage, loss = node.effects
        self.assertEqual({"op": "damage", "source": "$source", "target": "$target.0", "amount": 2}, damage)
        self.assertEqual({"op": "lose_life", "player": target_controller_reference(), "amount": 3}, loss)
        for changed in (
            text.replace("target creature", "up to one target creature"),
            text.replace("that creature's", "that land's"),
            text.replace("This creature", "An unrelated source"),
            text.replace("loses 3", "loses X"),
        ):
            with self.subTest(text=changed):
                self.assertNotEqual("exact", self.compile(changed, "Creature").status)
        for effects in (
            ({**damage, "source": "$target.0"}, loss),
            ({**damage, "amount": True}, loss),
            (damage, {**loss, "player": target_controller_reference(1)}),
            (loss, damage),
        ):
            self.assertEqual((), bound_effect_program_node_capabilities(
                effects=effects, target_schema=node.target_schema, mechanic_ids=node.mechanics,
            ))

    def test_target_controller_life_and_draw_keep_one_closed_zone_target(self):
        from quorune.rules.closed_effect_program_shapes import closed_effect_program_runtime_dependencies
        from quorune.target_controller_information import (
            TARGET_CONTROLLER_INFORMATION_CAPABILITY, TARGET_CONTROLLER_INFORMATION_MECHANIC,
            target_controller_reference,
        )

        cases = (
            ("Destroy target creature. Its controller loses 2 life and you gain 2 life.", "destroy", "lose_life", 3),
            ("Exile target nonland permanent. Its controller draws a card.", "exile_permanent", "draw", 2),
            ("Return target creature to its owner's hand. Then its controller loses 1 life.", "bounce", "lose_life", 2),
            ("Put target creature into its owner's library second from the top. Its controller gains 3 life.",
             "move", "life", 2),
        )
        for text, prefix, result, count in cases:
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertEqual(count, len(node.effects))
                self.assertEqual((prefix, result), tuple(effect["op"] for effect in node.effects[:2]))
                self.assertEqual(target_controller_reference(), node.effects[1]["player"])
                self.assertIn(TARGET_CONTROLLER_INFORMATION_CAPABILITY, node.capability_dependencies)
                self.assertEqual(1, node.target_schema["count"])
                if count == 3:
                    self.assertEqual({"op": "life", "player": "$controller", "delta": 2}, node.effects[2])

        for text in (
            "Destroy target creature. That land's controller gains 4 life.",
            "Destroy target creature. If you do, its controller draws a card.",
            "Destroy up to one target creature. Its controller loses 2 life.",
            "Target creature gets +2/+2 until end of turn. Its controller draws a card.",
        ):
            with self.subTest(text=text):
                self.assertNotEqual("exact", self.compile(text).status)

        node, = self.compile(cases[0][0]).faces[0].nodes
        first, recipient, gain = node.effects
        for altered in (
            (first, {**recipient, "player": target_controller_reference(1)}, gain),
            (first, {**recipient, "amount": True}, gain),
            (first, recipient, {**gain, "player": "$target.0"}),
            (first, gain, recipient),
        ):
            self.assertEqual((), bound_effect_program_node_capabilities(
                effects=altered, target_schema=node.target_schema, mechanic_ids=node.mechanics,
            ))
        self.assertEqual((), bound_effect_program_node_capabilities(
            effects=node.effects, target_schema=node.target_schema,
            mechanic_ids=set(node.mechanics) - {TARGET_CONTROLLER_INFORMATION_MECHANIC},
        ))

        ir = self.compile("Exile target creature. Its controller gains life equal to its power.")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        probe = _binding_probe(effects=node.effects, target_schema=node.target_schema, coverage=node.mechanics)
        self.assertIn(TARGET_CONTROLLER_INFORMATION_CAPABILITY, closed_effect_program_runtime_dependencies(probe))
        prefix, result = node.effects
        probe.effects = [prefix, {**result, "delta": {**result["delta"], "coefficient": True}}]
        with self.assertRaises(ValueError):
            closed_effect_program_runtime_dependencies(probe)

    def test_optional_search_requires_the_controller_of_one_closed_removal_target(self):
        from quorune.rules.closed_effect_program_shapes import closed_effect_program_runtime_dependencies
        from quorune.target_controller_information import (
            TARGET_CONTROLLER_INFORMATION_CAPABILITY, target_controller_reference,
        )

        tail = "Its controller may search their library for a basic land card, put it onto the battlefield tapped, then shuffle."
        ir = self.compile("Exile target creature. " + tail + " Draw a card.")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node = ir.faces[0].nodes[0]
        first, optional, draw = node.effects
        search, = optional["effects"]
        self.assertEqual("exile_permanent", first["op"])
        self.assertEqual("draw", draw["op"])
        self.assertEqual(target_controller_reference(), optional["player"])
        self.assertEqual(target_controller_reference(), search["searching_player"])
        self.assertTrue(search["enters_tapped_override"])
        expected = {TARGET_CONTROLLER_INFORMATION_CAPABILITY, "effect.choice.optional_fixed", "library.search.fixed_to_battlefield"}
        self.assertTrue(expected <= set(node.capability_dependencies))
        program = _binding_probe(target_schema=node.target_schema, effects=node.effects, coverage=node.mechanics)
        self.assertTrue(expected <= set(closed_effect_program_runtime_dependencies(program)))
        for wrapper in (
            {**optional, "player": "$controller"},
            {**optional, "effects": [{**search, "searching_player": target_controller_reference(1)}]},
            {**optional, "effects": [{**search, "destination": "hand"}]},
        ):
            with self.subTest(wrapper=wrapper):
                forged = _binding_probe(target_schema=node.target_schema, effects=(first, wrapper, draw), coverage=node.mechanics)
                with self.assertRaisesRegex(ValueError, "preceding closed target instruction"):
                    closed_effect_program_runtime_dependencies(forged)
        modal = "Choose one or both —\n• Draw a card.\n• Destroy target creature. " + tail
        modal_ir = self.compile(modal)
        self.assertEqual("exact", modal_ir.status, modal_ir.material_residuals)
        modal_node, = modal_ir.faces[0].nodes
        removal, choice = modal_node.target_schema["modes"]["mode_2"]["effects"]
        self.assertEqual("destroy", removal["op"])
        self.assertEqual(target_controller_reference(), choice["player"])
        self.assertEqual(target_controller_reference(), choice["effects"][0]["searching_player"])
        for text in (
            "Destroy target creature. " + tail.replace("Its controller", "That player"),
            "Destroy target land. " + tail.replace("Its controller", "That creature's controller"),
            "Destroy up to one target creature. " + tail,
            "Tap target creature. " + tail,
            "Destroy target creature. " + tail + " Rewrite history.",
            modal.replace("Its controller", "That player"),
        ):
            with self.subTest(text=text):
                self.assertNotEqual("exact", self.compile(text).status)

    def test_linked_followups_require_one_guaranteed_target_and_closed_rider(self):
        prefix = "Gain control of target artifact until end of turn. "
        text = prefix + "Untap that artifact. It gains haste until end of turn."
        result = self.compile(text)
        self.assertEqual("exact", result.status, result.material_residuals)
        node, = result.faces[0].nodes
        self.assertIn(CAPABILITY, node.capability_dependencies)
        self.assertEqual(["artifact"], node.target_schema["types_any"])
        with patch("quorune.compiler.bound_effect_programs._bound_object_followup", return_value=None):
            self.assertNotEqual("exact", self.compile(text).status)
        for invalid in (
            text.replace("target artifact", "target permanent"),
            text.replace("that artifact", "that creature"),
            text.replace("that artifact", "another target artifact"),
            text.replace("It gains haste", "Its controller gains haste"),
            text + " If that creature is a Goat, it gets +3/+0 until end of turn.",
            text.replace("target artifact", "target creature").replace("that artifact", "that creature")
            + " If that creature is a named card, it gets +3/+0 until end of turn.",
        ):
            with self.subTest(text=invalid):
                self.assertNotEqual("exact", self.compile(invalid).status)

    def test_bound_effect_exclusions_and_malformed_shapes(self):
        compile_atomic = partial(_reviewed_atomic_effect_template, card_name="Generic Bound Compiler Fixture")
        valid = "Target player draws two cards and loses 2 life."
        self.assertIsNone(closed_effect_program_template(valid, compile_component=compile_atomic))
        for text in (
            "Untap target creature. Target creature gets +2/+2 until end of turn.",
            "Target player draws two cards. Target player loses 2 life.",
        ):
            with self.subTest(independent_targets=text):
                self.assertIsNone(bound_effect_program_template(text, compile_component=compile_atomic))
                ir=self.compile(text)
                self.assertEqual('exact',ir.status,ir.material_residuals)
                self.assertEqual(2,len(ir.faces[0].nodes))
                self.assertTrue(all(node.target_schema['count']==1 for node in ir.faces[0].nodes))
        for text in (
            "Target creature gets +2/+2 until end of turn. Its controller draws a card.",
            "Return target creature card from your graveyard to your hand. Untap that card.",
            "Target creature gets +2/+2 until end of turn. If it is attacking, untap it.",
            "Target player draws two cards and discards a card at random.",
            "Target creature gets +2/+2 until your next turn. Untap it.",
            "Target creature gets +2/+2 until end of turn. That player draws a card.",
            "Target player draws a card. Untap that creature.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(bound_effect_program_template(text, compile_component=compile_atomic))
                self.assertNotEqual("exact", self.compile(text).status)
        template = bound_effect_program_template(valid, compile_component=compile_atomic)
        self.assertIsNotNone(template)
        _, effects, schema, mechanics = template.compiled()
        self.assertIn(CAPABILITY, bound_effect_program_node_capabilities(
            effects=effects, target_schema=schema, mechanic_ids=mechanics))
        for altered in (
            ({**effects[0], "player":"$target.1"}, effects[1]),
            ({**effects[0], "count":True}, effects[1]),
            ({**effects[0], "unknown":True}, effects[1]),
            (effects[0], {"op":"unknown"}),
        ):
            self.assertEqual((), bound_effect_program_node_capabilities(
                effects=altered, target_schema=schema, mechanic_ids=mechanics))
        for changed_schema in (None, {**schema, "count":True}, {**schema, "count":2}):
            self.assertEqual((), bound_effect_program_node_capabilities(
                effects=effects, target_schema=changed_schema, mechanic_ids=mechanics))

    def test_bound_effect_dependency_and_compiler_mutants(self):
        text = "Untap target creature. It gains flying until end of turn. Draw a card."
        self.assertEqual("exact", self.compile(text).status)
        for dependency in (CAPABILITY, "zone.draw.library_to_hand", "target.revalidate_resolution"):
            raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
            row = next(r for r in raw["capabilities"] if r["id"] == dependency)
            row.update(status="blocked", blockers=["bound-program dependency mutation"])
            registry = CapabilityRegistry(raw)
            registry.mark_evidence_verified(self.registry.evidence_fingerprint)
            self.assertNotEqual("exact", self.compile(text, registry=registry).status)
        with patch("quorune.compiler.effect_template_composition.bound_effect_program_template", return_value=None):
            self.assertNotEqual("exact", self.compile(text).status)

    def test_measurement_requires_real_whole_program_closure(self):
        candidates = tuple(replace(record(text, kind), oracle_id=f"fixture:bound-probe-{index}")
            for index, (text, kind) in enumerate((
                ("Untap target creature. It gains flying until end of turn. Draw a card.", "Instant"),
                ("Untap target creature. It gains flying until end of turn.", "Instant"),
                ("Warp {2}\nWhen this creature enters, untap target creature. It gains flying until end of turn. Draw a card.",
                 "Creature — Human"),
            )))
        with patch("quorune.compiler.effect_template_composition.bound_effect_program_template", return_value=None):
            baseline = [analyze_card_unlocks(
                compile_oracle_card(row, capability_registry=self.registry, capability_profile="commander_review"),
                program=None, program_error=None, capabilities=self.registry, profile="commander_review",
            ) for row in candidates]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"bound-probe.sqlite3"
            build_fixture_database([FIXTURE], path)
            with CardDatabase(path) as database:
                arguments = dict(
                    frontier={"cards":baseline}, bundle_id="bundle:bound-effect-program-closure",
                    probe_id="bound-effect-program-existing-owner-v1",
                    cards_by_oracle_id={r.oracle_id:r for r in candidates},
                    coverage={"minimum_complete_card_gain":50, "minimum_exact_ability_gain":100,
                              "minimum_material_residual_reduction":100},
                    cohort_fingerprint="constructed-current-frontier", database=database,
                )
                compile_program = cohort_measurements.compile_best_available_card_program
                with patch.object(
                    cohort_measurements, "SemanticRegistry", wraps=SemanticRegistry
                ) as registry_factory, patch.object(
                    cohort_measurements, "compile_best_available_card_program", wraps=compile_program
                ) as compile_spy:
                    measured = _bound_effect_program_measurement(**arguments)
                    registry_factory.assert_called_once_with()
                    first_registry = compile_spy.call_args_list[0].kwargs["semantic_registry"]
                    self.assertGreaterEqual(compile_spy.call_count, 2)
                    self.assertTrue(all(
                        call.kwargs["semantic_registry"] is first_registry
                        for call in compile_spy.call_args_list
                    ))
                    registry_factory.reset_mock()
                    compile_spy.reset_mock()
                    self.assertEqual(measured, _bound_effect_program_measurement(**arguments))
                    registry_factory.assert_called_once_with()
                    self.assertIsNot(
                        first_registry, compile_spy.call_args_list[0].kwargs["semantic_registry"]
                    )

                def compile_with_fresh_registry(*args, **kwargs):
                    kwargs["semantic_registry"] = SemanticRegistry()
                    return compile_program(*args, **kwargs)

                with patch.object(
                    cohort_measurements, "compile_best_available_card_program",
                    side_effect=compile_with_fresh_registry,
                ):
                    self.assertEqual(measured, _bound_effect_program_measurement(**arguments))
                with patch.object(cohort_measurements, "SemanticRegistry") as registry_factory:
                    self.assertEqual(0, _bound_effect_program_measurement(
                        **{**arguments, "frontier":{"cards":[]}}
                    )["complete_card_gain"])
                    registry_factory.assert_not_called()
        self.assertEqual(3, measured["affected_commander_cards"])
        self.assertEqual(2, measured["complete_card_gain"])
        self.assertEqual(3, measured["exact_ability_gain"])
        self.assertFalse(measured["grants_gameplay_trust"])


class BoundEffectProgramRuntimeTests(unittest.TestCase):
    def test_original_djeru_resolve_untaps_then_prevents_damage_and_replays(self):
        session=self.session(608202);engine=session.engine
        spell=self.add(engine,"Djeru's Resolve",zone='hand',ref='original-bound-prevention')
        target=self.add(engine,'Generic Bound Body',ref='original-prevention-target');target.tapped=True
        bolt=self.add(engine,'Lightning Bolt',seat='B',zone='hand',ref='original-prevention-bolt')
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        program=compile_best_available_card_program(self.db,self.db.lookup("Djeru's Resolve"),
            semantic_registry=engine.semantics,capability_registry=self.registry,capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program,capability_registry=self.registry,
            profile='commander_review')['strict_capability_ready'])
        for ability in engine.semantics.programs_for_oracle(spell.oracle_id):
            if ability.ability_id in {'spell:front','ability:ab2'}:
                self.assertTrue(engine.semantic_program_is_current_trusted(ability))
        engine.permissions.invalidate_current();engine.state.pending_decision=None
        engine.state.active_player='A';engine.state.started=True;engine.state.phase='precombat_main';engine.state.step='main'
        engine.state.players['A'].mana_pool['W']=1;engine.state.players['B'].mana_pool['R']=1
        engine._grant_priority('A');engine.pump()
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        offered=next(row for row in actions if row.get('card')==spell.ref and row['id'].startswith('cast:'))
        self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':offered['id'],'targets':[target.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertFalse(session.state.cards[target.object_id].tapped)
        while session.state.priority_player!='B':
            result=session.act(session.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
        actions=session.packet('pilot:B',full=True)['decision']['ctx']['legal']['actions']
        action=next(row for row in actions if row.get('card')==bolt.ref)
        result=session.act('pilot:B',{'action_id':action['id'],'targets':[target.ref],'pay':'auto'})
        self.assertTrue(result.ok,result.summary);self.resolve(session)
        self.assertEqual(0,session.state.cards[target.object_id].marked_damage)
        self.assertEqual('battlefield',session.state.cards[target.object_id].zone)
        self.replay(session,load=True)

    def test_original_frost_lynx_entry_uses_opponent_target_next_untap_and_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        session = self.session(357006)
        engine = session.engine
        source = self.add(engine, 'Frost Lynx', zone='hand')
        own = self.add(engine, 'Generic Bound Body', ref='frost-own-control')
        target = self.add(engine, 'Generic Bound Body', seat='B', ref='frost-opponent-target')
        program = compile_best_available_card_program(self.db, self.db.lookup('Frost Lynx'),
            semantic_registry=engine.semantics, capability_registry=self.registry, capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program, capability_registry=self.registry,
            profile='commander_review')['strict_capability_ready'])
        offered = self.ready(session, source, {'U': 1, 'C': 2})
        self.checkpoint(session)
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': offered['id'], 'pay': 'auto'})
        decision = self.resolve(session)
        self.assertEqual('semantic.target', decision.kind)
        before = session.state.to_dict()
        denied = session.act('pilot:A', {'action_id': 'choose', 'targets': [own.ref]})
        self.assertFalse(denied.ok)
        self.assertEqual(before, session.state.to_dict())
        accepted = session.act('pilot:A', {'action_id': 'choose', 'targets': [target.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        self.assertTrue(engine.state.cards[target.object_id].tapped)
        self.assertTrue(engine.state.cards[target.object_id].annotations['does_not_untap_next'])
        self.assertFalse(engine.state.cards[own.object_id].tapped)
        projected = session.projector._snapshot('pilot:D')
        public_refs = [row['id'] for row in projected['players']['B']['bf']]
        self.assertIn(target.ref, public_refs)
        rendered = json.dumps(projected, sort_keys=True)
        self.assertNotIn(target.object_id, rendered)
        for seat in 'ABC':
            for object_id in engine.state.players[seat].zones['hand']:
                self.assertNotIn(engine.state.cards[object_id].ref, rendered)
        self.replay(session, load=True)

    def test_next_untap_spell_uses_target_authority_controller_step_and_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        from quorune.engine import TURN_STEPS
        session = self.session(357004)
        engine = session.engine
        source = self.add(engine, 'Generic Bound Next Untap', zone='hand')
        target = self.add(engine, 'Generic Bound Body', seat='B', ref='next-untap-target')
        target.counters['stun'] = 1
        program = compile_best_available_card_program(self.db, self.db.lookup(source.printed_name),
            semantic_registry=engine.semantics, capability_registry=self.registry, capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program, capability_registry=self.registry,
            profile='commander_review')['strict_capability_ready'])
        offered = self.ready(session, source, {'U': 1})
        self.checkpoint(session)
        before = session.state.to_dict()
        denied = session.act('pilot:C', {'action_id': offered['id'], 'targets': [target.ref], 'pay': 'auto'})
        self.assertFalse(denied.ok)
        self.assertEqual(before, session.state.to_dict())
        accepted = session.act('pilot:A', {'action_id': offered['id'], 'targets': [target.ref], 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        target = engine.state.cards[target.object_id]
        self.assertTrue(target.tapped)
        self.assertTrue(target.annotations['does_not_untap_next'])
        self.replay(session, load=True)
        # Fixture turn boundary is separately retained before accepted passes.
        engine.change_control(target.object_id, 'C', reason='next-controller untap witness')
        engine.permissions.invalidate_current(); engine.state.pending_decision = None
        engine.state.active_player = 'B'; engine.state.last_normal_turn_player = 'B'; engine.state.started = True
        engine.state.phase_index = TURN_STEPS.index(('ending', 'end_step'))
        engine.state.phase = 'ending'; engine.state.step = 'end_step'; engine.state.priority_passes = []
        engine._grant_priority('B'); engine.pump(); self.checkpoint(session)
        for _ in range(20):
            if engine.state.active_player == 'C' and engine.state.step == 'upkeep':
                break
            if session.state.pending_decision.kind == 'cleanup.discard':
                actor = session.pending_principals()[0].removeprefix('pilot:')
                context = session.state.pending_decision.payload_by_actor[actor]
                payload = {'a': 'discard', 'cards': [row['id'] for row in context['hand'][:context['count']]]}
            else:
                payload = {'action_id': 'pass'}
            passed = scenario.accepted_action(self, session.act, session.pending_principals()[0], payload)
        self.assertEqual('C', engine.state.active_player)
        self.assertTrue(target.tapped)
        self.assertEqual(1, target.counters['stun'])
        self.assertNotIn('does_not_untap_next', target.annotations)
        self.replay(session, load=True)

    setUpClass = native_fixture.bound_native_database_setup(
        filename='bound-effects.sqlite3',
        sources=('bound-effect-program-cards.json', 'prevention-composition-cards.json', 'damage-result-cards.json'),
        deck_name='Generic Bound Deck',
        land_count=99,
    )

    tearDownClass = native_database_teardown()

    def session(self, seed):
        session = CommanderSession.create(self.db, {s:deepcopy(self.deck) for s in "ABCD"},
            first_player="A", seed=seed, config=GameConfig(seed=seed, auto_pass_empty_priority=False))
        keep_all(session)
        engine = session.engine
        clear_engine_priority(engine, clear_passes=True)
        if not getattr(self, "register_fixture_cards_on_add", False):
            records = tuple(self.db.iter_cards())
            register_generated_programs(self.db, engine.semantics, records, trust_level="provisional",
                capability_registry=self.registry, capability_profile="commander_review",
                promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
        return session

    def add(self, engine, name, *, seat="A", zone="battlefield", ref=None):
        row = self.db.lookup(name)
        if getattr(self, "register_fixture_cards_on_add", False):
            if not hasattr(self, "_fixture_card_registrations"):
                self._fixture_card_registrations = WeakKeyDictionary()
            registered = self._fixture_card_registrations.setdefault(engine.semantics, {})
            identity = stable_json({
                "record": asdict(row), "rulings": [asdict(ruling) for ruling in self.db.rulings(row)],
                "capabilities": self.registry.fingerprint, "evidence": self.registry.evidence_fingerprint,
            })
            current_programs = stable_json([program.to_dict()
                for program in engine.semantics.programs_for_oracle(row.oracle_id)])
            if registered.get(row.oracle_id) != (identity, current_programs):
                register_generated_programs(self.db, engine.semantics, (row,), trust_level="provisional",
                    capability_registry=self.registry, capability_profile="commander_review",
                    promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                    promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
                registered[row.oracle_id] = (identity, stable_json([program.to_dict()
                    for program in engine.semantics.programs_for_oracle(row.oracle_id)]))
        key = ref or name.lower().replace(" ", "-")
        card = CardInstance(object_id="fixture:"+key, ref=key, oracle_id=row.oracle_id,
            printed_name=row.name, owner=seat, controller=seat, zone=zone,
            zone_timestamp=engine._next_zone_timestamp(), known_to=list(engine.seats) if zone=="battlefield" else [seat],
            revealed_to=list(engine.seats) if zone=="battlefield" else [seat])
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def ready(self, session, source, mana):
        engine = session.engine
        programs = engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertTrue(programs)
        self.assertTrue(all(engine.semantic_program_is_current_trusted(p) for p in programs))
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player="A"
        engine.state.started=True
        engine.state.phase="precombat_main"
        engine.state.step="main"
        engine.state.players["A"].mana_pool.update(mana)
        engine._grant_priority("A")
        engine.pump()
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next(r for r in actions if r.get("card")==source.ref or r["id"].startswith("activate:"+source.ref+":"))

    def checkpoint(self, session):
        reset_session_checkpoint_and_logs(session, session.state, checkpoint_envelope)

    def resolve(self, session):
        for _ in range(48):
            decision = session.state.pending_decision
            if decision is not None and decision.kind!="priority": return decision
            if not session.state.stack: return None
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0], {"action_id":"pass"})
        self.fail("Bound effect program did not resolve")

    @_capability_validation_snapshot()
    def replay(self, session, *, load=False):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"bound-program"
            session.save(path)
            result=replay_record(path, self.db, verify=True)
            self.assertTrue(result["ok"], result)
            self.assertEqual(authoritative_state_hash(session.state), result["final_state_hash"])
            if load:
                resumed=CommanderSession.load(self.db, path)
                self.assertEqual(authoritative_state_hash(session.state), authoritative_state_hash(resumed.state))
                return resumed

    def test_trusted_target_rejects_same_controller_hand_copy_and_replays(self):
        session = self.session(228015)
        engine = session.engine
        source = self.add(engine, "Generic Bound Growth", zone="hand")
        public = self.add(engine, "Generic Bound Body")
        private = self.add(engine, "Generic Bound Body", zone="hand", ref="private-body")
        public.tapped = True
        action = self.ready(session, source, {"G": 1})
        legal = action["target_schema"]["legal_refs"]
        self.assertIn(public.ref, legal)
        self.assertNotIn(private.ref, legal)
        self.checkpoint(session)
        before = authoritative_state_hash(session.state)
        command = {"action_id": action["id"], "targets": [private.ref], "pay": "auto"}
        self.assertFalse(session.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {**command, "targets": [public.ref]})
        self.resolve(session)
        self.assertFalse(engine.state.cards[public.object_id].tapped)
        self.assertEqual("hand", engine.state.cards[private.object_id].zone)
        self.replay(session, load=True)

    def test_trusted_qualified_target_binding_and_stale_rollback(self):
        session=self.session(228001); engine=session.engine
        source=self.add(engine,"Generic Bound Growth",zone="hand")
        target=self.add(engine,"Generic Bound Body"); target.tapped=True
        enemy=self.add(engine,"Generic Bound Body",seat="B",ref="enemy")
        action=self.ready(session,source,{"G":1})
        legal=action["target_schema"]["legal_refs"]
        self.assertIn(target.ref,legal); self.assertNotIn(enemy.ref,legal)
        before=authoritative_state_hash(session.state)
        rejected=session.act("pilot:A",{"action_id":action["id"],"targets":[enemy.ref],"pay":"auto"})
        self.assertFalse(rejected.ok); self.assertEqual(before,authoritative_state_hash(session.state))
        # Command rollback restores a fresh authoritative object graph.
        target=engine.state.cards[target.object_id]
        self.checkpoint(session)
        accepted=session.act("pilot:A",{"action_id":action["id"],"targets":[target.ref],"pay":"auto"})
        self.assertTrue(accepted.ok,accepted.summary); self.resolve(session)
        self.assertFalse(target.tapped); self.assertEqual(4,engine._numeric_stat(target.object_id,"power"))
        self.assertIn("trample",engine._combat_keywords(target)); self.replay(session)
        expire_end_of_turn_continuous_effects(engine.state)
        mentor=self.add(engine,"Generic Bound Mentor")
        action=self.ready(session,mentor,{"C":1})
        self.assertNotIn(mentor.ref,action["target_schema"]["legal_refs"])
        self.checkpoint(session)
        accepted=session.act("pilot:A",{"action_id":action["id"],"targets":[target.ref],"pay":"auto"})
        self.assertTrue(accepted.ok,accepted.summary); self.resolve(session); self.replay(session)
        self.assertTrue(mentor.tapped); self.assertIn("flying",engine._combat_keywords(target))
        source=self.add(engine,"Generic Bound Growth",zone="hand",ref="stale-growth")
        action=self.ready(session,source,{"G":1}); target.tapped=True
        accepted=session.act("pilot:A",{"action_id":action["id"],"targets":[target.ref],"pay":"auto"})
        self.assertTrue(accepted.ok,accepted.summary)
        engine.move_card(target.object_id,"exile",log=False)
        engine.move_card(target.object_id,"battlefield",controller="A",log=False); target.tapped=True
        self.resolve(session)
        self.assertTrue(target.tapped); self.assertEqual(2,engine._numeric_stat(target.object_id,"power"))

    def test_trusted_player_subject_draw_loss_and_discard(self):
        session=self.session(228002); engine=session.engine
        source=self.add(engine,"Generic Bound Draw Loss",zone="hand")
        action=self.ready(session,source,{"B":1}); self.checkpoint(session)
        hand_before=len(engine.state.players["B"].zones["hand"]); life_before=engine.state.players["B"].life
        accepted=session.act("pilot:A",{"action_id":action["id"],"targets":["B"],"pay":"auto"})
        self.assertTrue(accepted.ok,accepted.summary); self.resolve(session)
        self.assertEqual(hand_before+2,len(engine.state.players["B"].zones["hand"]))
        self.assertEqual(life_before-2,engine.state.players["B"].life)
        self.assertEqual(40,engine.state.players["A"].life); self.replay(session)
        source=self.add(engine,"Generic Bound Discard Loss",zone="hand")
        action=self.ready(session,source,{"B":1}); self.checkpoint(session)
        accepted=session.act("pilot:A",{"action_id":action["id"],"targets":["B"],"pay":"auto"})
        self.assertTrue(accepted.ok,accepted.summary)
        pending=self.resolve(session); self.assertEqual("choice.apnap",pending.kind)
        self.assertEqual(life_before-2,engine.state.players["B"].life)
        for seat in "ACD": self.assertIsNone(session.packet("pilot:"+seat,full=True)["decision"])
        resumed=self.replay(session,load=True)
        decision=resumed.packet("pilot:B",full=True)["decision"]
        choice=resumed.state.cards[resumed.state.players["B"].zones["hand"][0]].ref
        accepted=resumed.act("pilot:B",{"action_id":"choose","cards":[choice]})
        self.assertTrue(accepted.ok,accepted.summary); self.resolve(resumed); self.replay(resumed)
        self.assertEqual(life_before-3,resumed.state.players["B"].life)
        self.assertEqual(hand_before+1,len(resumed.state.players["B"].zones["hand"]))

    def test_counter_choice_resumes_after_prior_effect_once(self):
        session=self.session(228003); engine=session.engine
        source=self.add(engine,"Generic Bound Counter Sequence",zone="hand")
        target=self.add(engine,"Generic Bound Body"); target.tapped=True
        self.add(engine,"Generic Bound Counter Doubler"); self.add(engine,"Generic Bound Counter Adder")
        action=self.ready(session,source,{"G":1}); self.checkpoint(session)
        accepted=session.act("pilot:A",{"action_id":action["id"],"targets":[target.ref],"pay":"auto"})
        self.assertTrue(accepted.ok,accepted.summary)
        decision=self.resolve(session); self.assertEqual("replacement.order",decision.kind)
        self.assertEqual(4,engine._numeric_stat(target.object_id,"power")); self.assertTrue(target.tapped)
        self.assertNotIn("flying",target.counters)
        resumed=self.replay(session,load=True)
        for _ in range(8):
            pending=resumed.state.pending_decision
            if pending is None or pending.kind!="replacement.order": break
            packet=resumed.packet("pilot:A",full=True)["decision"]
            option=packet["ctx"]["options"][0]["id"]
            accepted=resumed.act("pilot:A",{"action_id":"choose","replacement":option})
            self.assertTrue(accepted.ok,accepted.summary)
        self.resolve(resumed); current=resumed.state.cards[target.object_id]
        self.assertEqual(4,resumed.engine._numeric_stat(current.object_id,"power"))
        self.assertIn(current.counters["flying"],(3,4)); self.assertFalse(current.tapped)
        self.assertEqual(1,len(resumed.state.continuous_effects)); self.replay(resumed)

    def test_target_revalidation_precedes_but_does_not_repeat_between_effects(self):
        session=self.session(228004); engine=session.engine
        target=self.add(engine,"Generic Bound Body"); target.tapped=True
        source=self.add(engine,"Generic Bound Growth",zone="hand")
        action=self.ready(session,source,{"G":1})
        accepted=session.act("pilot:A",{"action_id":action["id"],"targets":[target.ref],"pay":"auto"})
        self.assertTrue(accepted.ok,accepted.summary)
        engine.change_control(target.object_id,"B")
        self.resolve(session)
        self.assertTrue(target.tapped)
        self.assertEqual(2,engine._numeric_stat(target.object_id,"power"))
        self.assertNotIn("trample",engine._combat_keywords(target))
        engine.change_control(target.object_id,"A")
        source=self.add(engine,"Generic Bound Shroud Untap",zone="hand")
        action=self.ready(session,source,{"G":1}); self.checkpoint(session)
        accepted=session.act("pilot:A",{"action_id":action["id"],"targets":[target.ref],"pay":"auto"})
        self.assertTrue(accepted.ok,accepted.summary); self.resolve(session)
        self.assertIn("shroud",engine._combat_keywords(target))
        self.assertFalse(target.tapped)
        self.assertEqual(2,engine._numeric_stat(target.object_id,"power"))
        self.replay(session)


class BoundTargetControllerRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = BoundEffectProgramRuntimeTests.session
    add = BoundEffectProgramRuntimeTests.add
    ready = BoundEffectProgramRuntimeTests.ready
    checkpoint = BoundEffectProgramRuntimeTests.checkpoint
    resolve = BoundEffectProgramRuntimeTests.resolve
    replay = BoundEffectProgramRuntimeTests.replay

    setUpClass = native_fixture.bound_native_database_setup(
        filename='target-controller-damage.sqlite3',
        sources=('bound-effect-program-cards.json', 'target-controller-damage-cards.json',
                 'prevention-composition-cards.json'),
        original=('target-controller-damage-cards.json', 'Rakdos Ickspitter', '329f6e2e-6c37-4e98-bd45-bd252f1a2bd9'),
        deck_name='Target controller witness',
    )

    tearDownClass = native_database_teardown()

    def _act(self, session, seat, command):
        result = scenario.accepted_action(self, session.act, f"pilot:{seat}", command)

    def _reply(self, session, seat, spell, target, payment):
        for _ in range(3):
            principal = session.pending_principals()[0]
            if principal == f"pilot:{seat}":
                break
            self._act(session, principal.removeprefix("pilot:"), {"action_id": "pass"})
        self.assertEqual([f"pilot:{seat}"], list(session.pending_principals()))
        actions = session.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
        reply = next((row for row in actions if row["id"] == f"cast:{spell.ref}"), None)
        self.assertIsNotNone(reply, [row["id"] for row in actions])
        self.assertIn(target.ref, reply["target_schema"]["legal_refs"])
        self._act(session, seat, {"action_id": reply["id"], "targets": [target.ref],
                                 "pay": "manual", "payment": payment})

    def test_original_zone_results_follow_departure_controller_and_effective_power(self):
        cases = (
            ("Introduction to Annihilation", {"C": 5}, "exile", 1, 0),
            ("Call to Heel", {"C": 1, "U": 1}, "hand", 1, 0),
            ("Oust", {"W": 1}, "library", 0, 3),
            ("Swords to Plowshares", {"W": 1}, "exile", 0, 3),
        )
        for index, (name, mana, destination, cards_drawn, life_gained) in enumerate(cases):
            with self.subTest(card=name):
                session = self.session(725_200 + index)
                engine = session.engine
                source = self.add(engine, name, zone="hand")
                target = self.add(engine, "Ornithopter", seat="B")
                control = self.add(engine, "Blind with Anger", seat="C", zone="hand")
                engine.state.players["C"].mana_pool.update({"C": 3, "R": 1})
                if name == "Swords to Plowshares":
                    growth = self.add(engine, "Giant Growth", seat="D", zone="hand")
                    engine.state.players["D"].mana_pool["G"] = 1
                top = engine.state.players["B"].zones["library"][-1]
                draws = {seat: len(engine.state.players[seat].draw_history) for seat in "BC"}
                hands = set(engine.state.players["C"].zones["hand"])
                action = self.ready(session, source, mana)
                self.assertIn(target.ref, action["target_schema"]["legal_refs"])
                self.checkpoint(session)
                self._act(session, "A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
                self._reply(session, "C", control, target, {"C": 3, "R": 1})
                if name == "Swords to Plowshares":
                    self._reply(session, "D", growth, target, {"G": 1})
                self.assertIsNone(self.resolve(session))
                self.assertEqual(destination, session.state.cards[target.object_id].zone)
                if destination == "library":
                    self.assertEqual([target.object_id, top], session.state.players["B"].zones["library"][-2:])
                if destination == "hand":
                    self.assertIn(target.object_id, session.state.players["B"].zones["hand"])
                self.assertEqual(40, session.state.players["B"].life)
                self.assertEqual(40 + life_gained, session.state.players["C"].life)
                self.assertEqual(draws["B"], len(session.state.players["B"].draw_history))
                self.assertEqual(draws["C"] + cards_drawn, len(session.state.players["C"].draw_history))
                drawn = set(session.state.players["C"].zones["hand"]) - hands
                self.assertEqual(cards_drawn, len(drawn))
                for object_id in drawn:
                    ref = session.state.cards[object_id].ref
                    self.assertIn(ref, json.dumps(session.packet("pilot:C", full=True)))
                    for seat in "ABD":
                        self.assertNotIn(ref, json.dumps(session.packet(f"pilot:{seat}", full=True)))
                self.replay(session)

    def test_original_certain_death_separates_indestructible_from_an_illegal_target(self):
        for illegal in (False, True):
            with self.subTest(illegal=illegal):
                session = self.session(725_210 + int(illegal))
                engine = session.engine
                source = self.add(engine, "Certain Death", zone="hand")
                target = self.add(engine, "Darksteel Myr", seat="B")
                if illegal:
                    bounce = self.add(engine, "Unsummon", seat="C", zone="hand")
                    engine.state.players["C"].mana_pool["U"] = 1
                action = self.ready(session, source, {"C": 5, "B": 1})
                self.checkpoint(session)
                self._act(session, "A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
                if illegal:
                    self._reply(session, "C", bounce, target, {"U": 1})
                self.assertIsNone(self.resolve(session))
                self.assertEqual("hand" if illegal else "battlefield", session.state.cards[target.object_id].zone)
                expected = [40, 40, 40, 40] if illegal else [42, 38, 40, 40]
                self.assertEqual(expected, [session.state.players[seat].life for seat in "ABCD"])
                self.replay(session)

    def test_original_flesh_allergy_counts_paid_and_resolved_deaths_in_order(self):
        for sacrifice_target in (False, True):
            with self.subTest(sacrifice_target=sacrifice_target):
                session = self.session(725_220 + int(sacrifice_target))
                engine = session.engine
                source = self.add(engine, "Flesh Allergy", zone="hand")
                cost = self.add(engine, "Generic Bound Body")
                target = cost if sacrifice_target else self.add(engine, "Ornithopter", seat="B")
                action = self.ready(session, source, {"C": 2, "B": 2})
                self.assertIn(target.ref, action["target_schema"]["legal_refs"])
                self.checkpoint(session)
                self._act(session, "A", {"action_id": action["id"], "targets": [target.ref],
                                         "sacrifice_cards": [cost.ref], "pay": "auto"})
                self.assertEqual("graveyard", session.state.cards[cost.object_id].zone)
                if not sacrifice_target:
                    self.assertEqual("battlefield", session.state.cards[target.object_id].zone)
                self.assertIsNone(self.resolve(session))
                self.assertEqual("graveyard", session.state.cards[target.object_id].zone)
                self.assertEqual([40, 40 if sacrifice_target else 38, 40, 40],
                                 [session.state.players[seat].life for seat in "ABCD"])
                self.replay(session)

    def test_structural_distortion_uses_departure_controller_after_a_real_response(self):
        session = self.session(725100)
        engine = session.engine
        source = self.add(engine, "Structural Distortion", zone="hand")
        target = self.add(engine, "Ornithopter", seat="B")
        control = self.add(engine, "Blind with Anger", seat="C", zone="hand")
        private = self.add(engine, "Generic Bound Growth", seat="C", zone="hand", ref="private-control-case")
        engine.state.players["C"].mana_pool.update({"C": 3, "R": 1})
        action = self.ready(session, source, {"C": 3, "R": 1})
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        self.assertNotIn("C", action["target_schema"]["legal_refs"])
        self.checkpoint(session)
        command = {"action_id": action["id"], "targets": [target.ref], "pay": "auto"}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:D", command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertFalse(session.act("pilot:A", {**command, "targets": ["C"]}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self._act(session, "A", command)
        self._reply(session, "C", control, target, {"C": 3, "R": 1})
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[target.object_id].zone)
        self.assertEqual([40, 40, 38, 40], [session.state.players[seat].life for seat in "ABCD"])
        for seat in "ABD":
            self.assertNotIn(private.ref, json.dumps(session.packet(f"pilot:{seat}", full=True)))
        self.assertIn(private.ref, json.dumps(session.packet("pilot:C", full=True)))
        self.replay(session)

    def test_destructive_revelry_distinguishes_indestructible_from_illegal_target(self):
        for indestructible in (True, False):
            with self.subTest(indestructible=indestructible):
                session = self.session(725110 + indestructible)
                engine = session.engine
                source = self.add(engine, "Destructive Revelry", zone="hand")
                target = self.add(engine, "Darksteel Citadel" if indestructible else "Ornithopter", seat="B")
                if indestructible:
                    engine.change_control(target.object_id, "C")
                else:
                    reply = self.add(engine, "Destructive Revelry", seat="C", zone="hand", ref="revelry-reply")
                    engine.state.players["C"].mana_pool.update({"G": 1, "R": 1})
                action = self.ready(session, source, {"G": 1, "R": 1})
                self.checkpoint(session)
                self._act(session, "A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
                if not indestructible:
                    self._reply(session, "C", reply, target, {"G": 1, "R": 1})
                self.assertIsNone(self.resolve(session))
                self.assertEqual("battlefield" if indestructible else "graveyard",
                                 session.state.cards[target.object_id].zone)
                life = [40, 40, 38, 40] if indestructible else [40, 38, 40, 40]
                self.assertEqual(life, [session.state.players[seat].life for seat in "ABCD"])
                self.replay(session)

    def test_ickspitter_binding_cast_and_summoning_sickness(self):
        from inherited_composition_fixture import SelectedCatalogFixture
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.target_controller_information import TARGET_CONTROLLER_INFORMATION_CAPABILITY

        SelectedCatalogFixture.use_selected_catalog(self)
        card = self.db.lookup("Rakdos Ickspitter", fuzzy=False)
        self.assertEqual("329f6e2e-6c37-4e98-bd45-bd252f1a2bd9", card.oracle_id)
        self.assertEqual(("{1}{B}{R}", "Creature — Thrull", "1", "1"),
                         (card.mana_cost, card.type_line, card.power, card.toughness))
        self.assertEqual("{T}: This creature deals 1 damage to target creature and that creature's controller loses 1 life.",
                         card.oracle_text)
        self.assertFalse(self.db.rulings(card))
        for options in ({}, {"capability_profile": "commander_review"}):
            ir = compile_oracle_card(card, capability_registry=self.registry, **options)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            self.assertFalse(ir.material_residuals)
        session = self.session(725130)
        self.assertIs(session.engine.card_db, self.db)
        source = self.add(session.engine, card.name, zone="hand")
        self.add(session.engine, "Grizzly Bears", seat="B")
        program, = [p for p in session.engine.semantics.programs_for_oracle(card.oracle_id)
                    if CAPABILITY in p.capability_dependencies]
        self.assertFalse(program.requires_arbiter)
        self.assertTrue(bind_semantic_program_runtime(
            program, capability_registry=self.registry, profile="commander_review")["strict"])
        for missing in (CAPABILITY, TARGET_CONTROLLER_INFORMATION_CAPABILITY):
            self.assertIn(missing, program.capability_dependencies)
            deps = tuple(dep for dep in program.capability_dependencies if dep != missing)
            changed = replace(program, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            denied = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(denied["strict"])
            self.assertIn("capability:undeclared_runtime_dependency:" + missing, denied["blockers"])
        cast = self.ready(session, source, {"C": 1, "B": 1, "R": 1})
        self.checkpoint(session)
        self._act(session, "A", {"action_id": cast["id"], "pay": "auto"})
        self.assertIsNone(self.resolve(session))
        self.assertEqual("battlefield", session.state.cards[source.object_id].zone)
        self.assertFalse(any(session.state.players["A"].mana_pool.values()))
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse(any(row["id"].startswith(f"activate:{source.ref}:") for row in actions))
        restored = self.replay(session, load=True)
        self.assertIs(restored.engine.card_db, self.db)

    def test_ickspitter_rechecks_target_and_controller_after_response(self):
        from inherited_composition_fixture import SelectedCatalogFixture
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        SelectedCatalogFixture.use_selected_catalog(self)
        cases = (
            ("Blind with Anger", {"C": 3, "R": 1}, "target", "C", 1),
            ("Djeru's Resolve", {"W": 1}, "target", "B", 0),
            ("Unsummon", {"U": 1}, "target", None, 0),
            ("Unsummon", {"U": 1}, "source", "B", 1),
        )
        for index, (spell, payment, respond_to, loser, marks) in enumerate(cases):
            with self.subTest(reply=spell, respond_to=respond_to):
                session = self.session(725131 + index)
                engine = session.engine
                self.assertIs(engine.card_db, self.db)
                source = self.add(engine, "Rakdos Ickspitter")
                source.acquired_control_turn_count = -1
                target = self.add(engine, "Grizzly Bears", seat="B")
                reply = self.add(engine, spell, seat="C", zone="hand", ref="ickspitter-reply")
                private = self.add(engine, "Giant Growth", seat="C", zone="hand", ref="private-ickspitter")
                engine.state.players["C"].mana_pool.update(payment)
                action = self.ready(session, source, {})
                self.assertTrue(action["id"].startswith(f"activate:{source.ref}:"))
                self.assertIn(source.ref, action["target_schema"]["legal_refs"])
                self.assertIn(target.ref, action["target_schema"]["legal_refs"])
                self.assertNotIn("B", action["target_schema"]["legal_refs"])
                self.checkpoint(session)
                command = {"action_id": action["id"], "targets": [target.ref], "pay": "auto"}
                for actor, invalid in (
                    ("B", command),
                    ("A", {**command, "targets": ["B"]}),
                    ("A", {**command, "action_id": action["id"].replace(source.ref, target.ref)}),
                ):
                    assert_rejected_action_preserves_state_hash(self, session, f"pilot:{actor}", invalid)
                self._act(session, "A", command)
                self.assertTrue(session.state.cards[source.object_id].tapped)
                self.assertFalse(session.state.cards[target.object_id].tapped)
                self.assertEqual(0, session.state.cards[target.object_id].marked_damage)
                self.assertEqual(40, session.state.players["B"].life)
                assert_rejected_action_preserves_state_hash(self, session, "pilot:A", command)
                self._reply(session, "C", reply, source if respond_to == "source" else target, payment)
                session = self.replay(session, load=True)
                self.assertIs(session.engine.card_db, self.db)
                self.assertIsNone(self.resolve(session))
                victim = session.state.cards[target.object_id]
                self.assertEqual("hand" if loser is None else "battlefield", victim.zone)
                if loser is not None:
                    self.assertEqual(loser, victim.controller)
                self.assertEqual(marks, victim.marked_damage)
                self.assertEqual("hand" if respond_to == "source" else "battlefield",
                                 session.state.cards[source.object_id].zone)
                for seat in "ABCD":
                    self.assertEqual(39 if seat == loser else 40, session.state.players[seat].life)
                    self.assertEqual(seat == "C", private.ref in json.dumps(session.packet(f"pilot:{seat}", full=True)))
                self.replay(session)

    def test_cindervines_resolves_after_sacrificing_the_source(self):
        session = self.session(725120)
        engine = session.engine
        source = self.add(engine, "Cindervines")
        target = self.add(engine, "Ornithopter", seat="C")
        engine.change_control(target.object_id, "D")
        action = self.ready(session, source, {"C": 1})
        self.assertTrue(action["id"].startswith(f"activate:{source.ref}:"))
        self.checkpoint(session)
        self._act(session, "A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[target.object_id].zone)
        self.assertEqual([40, 40, 40, 40], [session.state.players[seat].life for seat in "ABCD"])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[target.object_id].zone)
        self.assertEqual([40, 40, 40, 38], [session.state.players[seat].life for seat in "ABCD"])
        self.replay(session)


if __name__ == "__main__":
    unittest.main()
