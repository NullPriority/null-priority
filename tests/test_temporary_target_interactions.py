from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""Independent CR 608/611/613/702.16 contracts for temporary target effects.

Choices occur on resolution; conditions read the current target only once;
layer-6 and layer-7c results lock that incarnation and expire at cleanup.
Cost-X is bound by the spell's mana cost, never inferred from an undefined X.
Protection must affect targeting, blocking, damage and attachments through DEBT.
"""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT, keep_all, make_session
from inherited_composition_fixture import InheritedNativeFixture
from optional_result_followup_fixture import OptionalResultFollowupFixture
from quorune.ability_fragments import protection_specs
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.fixed_target_effect_sequences import (
    fixed_target_characteristics_effect_template,
)
from quorune.compiler.temporary_target_interactions import (
    TEMPORARY_TARGET_INTERACTION_CAPABILITY as CAPABILITY,
    temporary_target_interaction_effect_template,
)
from quorune.continuous_effect_state import (
    create_resolution_continuous_effect, expire_end_of_turn_continuous_effects,
    resolution_effect_source,
)
from quorune.continuous_effects import ContinuousOperation, Layer
from quorune.deck import DeckDefinition, DeckEntry, DeckLoader
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.protection import ProtectionVerdict, protection_verdict_for_ref
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.resolution_characteristic_model import FIXED_TARGET_COLOR_CAPABILITY, decode_fixed_target_color
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.temporary_target_interaction_shapes import (
    temporary_target_interaction_node_capabilities,
)
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


FIXTURE_PATH = ROOT / "tests/fixtures/temporary-target-interaction-cards.json"
REGISTRY_PATH = ROOT / "quorune/rules/capability-registry.json"
_MARSHGLASS_TEXT = (
    "{T}: Choose a card type. Another target creature you control gains protection from that type until end of turn."
)


def record(text: str, *, type_line="Instant", mana_cost="{G}") -> CardRecord:
    return CardRecord(
        oracle_id="fixture:temporary-target-compiler", name="Generic Compiler Fixture",
        mana_cost=mana_cost, mana_value=1, type_line=type_line, oracle_text=text,
        power="2" if "Creature" in type_line else None,
        toughness="6" if "Creature" in type_line else None,
        loyalty=None, defense=None, colors=("G",), color_identity=("G",),
        keywords=(), produced_mana=(), layout="normal", released_at="2026-01-01",
        legalities={"commander": "legal"}, faces=(), raw={},
    )


class TemporaryTargetInteractionCompilerTests(unittest.TestCase):
    def test_targeted_regeneration_composition_declares_its_complete_primitive_owners(self):
        from test_public_query_effect_amounts import _NoRulingsDatabase
        from quorune.card_programs import compile_card_program,bind_card_program_runtime
        registry=load_default_capability_registry()
        card=record('Target creature gains deathtouch until end of turn. Regenerate it.')
        program=compile_card_program(_NoRulingsDatabase(),card,capability_registry=registry,
            capability_profile='commander_review',trust_level='trusted')
        self.assertIn('permanent.regeneration.self_activation',program.capability_dependencies)
        bound=bind_card_program_runtime(program,capability_registry=registry,profile='commander_review')
        self.assertTrue(bound['strict_capability_ready'],bound['blockers'])
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        ability=program.abilities[0];cap='permanent.regeneration.self_activation'
        dependencies=tuple(value for value in ability.capability_dependencies if value!=cap)
        missing=replace(ability,capability_dependencies=dependencies,
            capability_closure=registry.closure(dependencies,profile='commander_review').to_dict())
        bound=bind_semantic_program_runtime(missing,capability_registry=registry,profile='commander_review')
        self.assertFalse(bound['strict']);self.assertTrue(any('undeclared_runtime_dependency:'+cap in b for b in bound['blockers']))

    def test_fixed_protection_uses_closed_direct_target_and_quality_contracts(self):
        from quorune.compiler.direct_target import direct_permanent_target_spec
        from quorune.ability_fragments import ability_fragment_from_dict,ProtectionSpec
        for subject,quality in (
            ('Target permanent you control','white'),('Target green creature','black'),
            ('Another target creature you control','creatures'),('Target creature','everything'),
            ('Target artifact creature','non-Human creatures'),
        ):
            text=f'{subject} gains protection from {quality} until end of turn.'
            template=temporary_target_interaction_effect_template(text)
            self.assertIsNotNone(template,text)
            compiled=template.compiled()
            self.assertEqual(direct_permanent_target_spec(subject).to_target_schema(),compiled[2])
            fragment=ability_fragment_from_dict(compiled[1][0]['ability_fragment'])
            self.assertIsInstance(fragment,ProtectionSpec)
            self.assertIn('protection.typed.debt',temporary_target_interaction_node_capabilities(
                effects=compiled[1],target_schema=compiled[2],mechanic_ids=compiled[3]))
        for text in (
            'Target creature gains protection from opponents until end of turn.',
            'Target creature gains protection from the chosen player until end of turn.',
            'Target creature gains protection from blue until your next turn.',
            'Target creature gains protection from blue until end of turn, then draw a card.',
        ):
            self.assertIsNone(temporary_target_interaction_effect_template(text),text)

    def test_expanded_protection_targets_remain_residual_when_precise_owner_is_unavailable(self):
        text='Target permanent you control gains protection from white until end of turn.'
        ir=self.compile(text)
        self.assertEqual('exact',ir.status,ir.to_dict())
        raw=read_capability_registry_document(REGISTRY_PATH)
        for row in raw['capabilities']:
            if row['id']=='protection.typed.debt':row['status']='blocked';row['blockers']=['fixture dependency withdrawal']
        self.assertNotEqual('exact',self.compile(text,registry=CapabilityRegistry(raw)).status)
        with patch('quorune.compiler.temporary_target_interactions._fixed_protection_template',return_value=None):
            self.assertNotEqual('exact',self.compile(text).status)
        compiled=temporary_target_interaction_effect_template(text).compiled()
        malformed=deepcopy(compiled[1][0]);malformed['ability_fragment']['value']['quality']='unrepresented'
        self.assertEqual((),temporary_target_interaction_node_capabilities(effects=(malformed,),
            target_schema=compiled[2],mechanic_ids=compiled[3]))
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def compile(self, text, *, type_line="Instant", mana_cost="{G}", registry=None):
        return compile_oracle_card(
            record(text, type_line=type_line, mana_cost=mana_cost),
            capability_registry=registry or self.registry,
            capability_profile="commander_review",
        )

    def test_temporary_interactions_compile_across_contexts(self):
        self.assertIsNone(fixed_target_characteristics_effect_template(
            "Target creature gains protection from the color of your choice until end of turn."
        ))
        bodies = (
            "Target creature gets +1/+1 and gains flying, first strike, and trample until end of turn.",
            "Target creature gains protection from artifacts until end of turn.",
            "Target creature you control gains protection from the color of your choice until end of turn.",
            "Target creature gains protection from the color of its controller's choice until end of turn.",
            "Target creature gets +1/+1 and gains your choice of deathtouch or lifelink until end of turn.",
            "Target creature gets +2/+2 until end of turn. If it has a counter on it, it also gains flying and lifelink until end of turn.",
            "Target creature gets +2/+2 until end of turn. If it's an enchanted creature or enchantment creature, it also gains hexproof and indestructible until end of turn.",
            *("Target creature gets +2/+2 until end of turn. If " + condition + ", it also gains trample until end of turn."
              for condition in ("it's legendary", "it's an artifact creature", "it's a Goblin or Orc", "it's a Vampire", "it's a Spirit")),
            "Target creature gets +2/+0 until end of turn. Regenerate it.",
            "Another target creature you control with power 2 or less gains lifelink until end of turn and can't be blocked this turn.",
        )
        for body in bodies:
            for text, type_line in (
                (body, "Instant"),
                ("{1}, {T}: " + body, "Artifact"),
                ("When this creature enters, " + body, "Creature — Test"),
                ("Choose one —\n• " + body + "\n• Draw a card.", "Sorcery"),
            ):
                with self.subTest(text=text):
                    ir = self.compile(text, type_line=type_line)
                    self.assertEqual("exact", ir.status, ir.material_residuals)
                    nodes = [n for f in ir.faces for n in f.nodes]
                    self.assertTrue(any(CAPABILITY in n.capability_dependencies for n in nodes))
                    self.assertTrue(all(n.text == text[n.span.start:n.span.end] for n in nodes))

    def test_fixed_evasion_grants_use_canonical_temporary_leaf_across_contexts(self):
        for keyword in ('horsemanship','plainswalk','islandwalk','swampwalk','mountainwalk','forestwalk'):
            body=f'Target creature gains {keyword} until end of turn.'
            expected='combat.block.horsemanship' if keyword=='horsemanship' else 'combat.block.landwalk.basic_type'
            for text,type_line in ((body,'Instant'),('{1}, {T}: '+body,'Artifact'),
                                   ('When this creature enters, '+body,'Creature — Test'),
                                   ('Choose one —\n• '+body+'\n• Draw a card.','Sorcery')):
                with self.subTest(text=text):
                    ir=self.compile(text,type_line=type_line)
                    self.assertEqual('exact',ir.status,ir.material_residuals)
                    nodes=[n for f in ir.faces for n in f.nodes]
                    self.assertTrue(any(expected in n.capability_dependencies and
                        'continuous.resolution.fixed_characteristics_until_end_of_turn' in n.capability_dependencies for n in nodes))
                    self.assertTrue(all(n.text==text[n.span.start:n.span.end] for n in nodes))

    def test_variable_temporary_interactions_keep_their_independent_owner(self):
        for power, toughness in (("+X", "+0"), ("-X", "-X"), ("+X", "+X")):
            text = f"Target creature gets {power}/{toughness} until end of turn."
            self.assertIsNone(fixed_target_characteristics_effect_template(text))
            ir = self.compile(text, mana_cost="{X}{G}")
            self.assertEqual("exact", ir.status, ir.material_residuals)
            self.assertIn(CAPABILITY, ir.faces[0].nodes[0].capability_dependencies)

    def test_temporary_interaction_exclusions_and_shape_mutations(self):
        scalar = "Target creature gets +X/+X until end of turn, where X is its power."
        # The fixed leaf still rejects this grammar; the shared scalar owner
        # now supplies the complete quantity definition to the existing result.
        self.assertIsNone(temporary_target_interaction_effect_template(scalar))
        scalar_ir = self.compile(scalar)
        self.assertEqual("exact", scalar_ir.status, scalar_ir.material_residuals)
        self.assertIn(
            "quantity_expression.scalar_effect_amount",
            scalar_ir.faces[0].nodes[0].capability_dependencies,
        )
        excluded = (
            "Target creature gets +X/+X until end of turn, where X is the chosen creature's power.",
            "Target creature gains protection from the card type of your choice until end of turn.",
            "Target creature gains your choice of flying or bands with other green creatures until end of turn.",
            "Target creature gets +2/+2 until end of turn. If you attacked this turn, it also gains trample until end of turn.",
            "Target creature gets +2/+2 until end of turn and must be blocked by two creatures this turn if able.",
            "Target creature gains forestwalk until the end of your next turn.",
            "Target creature gains forestwalk until end of turn. Sacrifice it.",
            "Target creature gains flying,, trample until end of turn.",
            "Target creature gets +X/+X until end of turn.",
            "{1}: Target creature gets +X/+X until end of turn.",
            "{X}: Target creature gets +X/+X until end of turn. X can't be 0.",
            "When this creature enters, target creature gets +X/+X until end of turn.",
        )
        for text in excluded:
            with self.subTest(text=text):
                ir = self.compile(text, type_line="Artifact" if ":" in text else "Creature — Test" if text.startswith("When") else "Instant")
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)
        paired = self.compile("Target creature gets +2/+2 until end of turn and must be blocked this turn if able.")
        self.assertEqual("exact", paired.status, paired.material_residuals)
        self.assertEqual(["$target.0", "$target.0"], [step["card"] for step in paired.faces[0].nodes[0].effects])
        template = temporary_target_interaction_effect_template(
            "Target creature you control gains protection from the color of your choice until end of turn."
        )
        self.assertIsNotNone(template)
        _, effects, schema, mechanics = template.compiled()
        self.assertIn(CAPABILITY, temporary_target_interaction_node_capabilities(
            effects=effects, target_schema=schema, mechanic_ids=mechanics,
        ))
        mutants = []
        wrong_color = deepcopy(effects[0])
        wrong_color["then_by_choice"]["R"][0]["ability_fragment"]["value"]["quality"] = "G"
        mutants.append(wrong_color)
        unknown_branch = deepcopy(effects[0])
        unknown_branch["then_by_choice"]["R"][0]["card"] = "$source"
        mutants.append(unknown_branch)
        mutants.append({**effects[0], "player": "$owner"})
        for mutant in mutants:
            self.assertEqual((), temporary_target_interaction_node_capabilities(
                effects=(mutant,), target_schema=schema, mechanic_ids=mechanics,
            ))
        for value in (True, 1.5, [], {}, "$unknown"):
            self.assertEqual((), temporary_target_interaction_node_capabilities(
                effects=({"op": "modify_stats_until_end_of_turn", "card": "$target.0", "power": value, "toughness": 1},),
                target_schema=schema, mechanic_ids=mechanics,
            ))

    def test_temporary_interaction_dependencies_and_compiler_mutation(self):
        text = "Target creature gains protection from artifacts until end of turn."
        self.assertEqual("exact", self.compile(text).status)
        for capability in (CAPABILITY, "protection.typed.debt", "target.revalidate_resolution"):
            raw = read_capability_registry_document(REGISTRY_PATH)
            row = next(r for r in raw["capabilities"] if r["id"] == capability)
            row.update(status="blocked", blockers=["focused dependency mutation"])
            registry = CapabilityRegistry(raw)
            registry.mark_evidence_verified(self.registry.evidence_fingerprint)
            self.assertNotEqual("exact", self.compile(text, registry=registry).status)
        from common import without_direct_resolution_compiler
        with without_direct_resolution_compiler("temporary_target_interaction_effect_template"):
            self.assertNotEqual("exact", self.compile(text).status)


class PublicProtectionGrantRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition,DeckEntry
        cls.temporary=tempfile.TemporaryDirectory()
        path=Path(cls.temporary.name)/'public-protection.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
                                ROOT/'tests/fixtures/public-protection-grant-cards.json',FIXTURE_PATH],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Generic Protection Deck',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):
        cls.db.close();cls.temporary.cleanup()

    from test_bound_effect_programs import BoundEffectProgramRuntimeTests as _Actions
    add=_Actions.add
    ready=_Actions.ready
    checkpoint=_Actions.checkpoint
    resolve=_Actions.resolve
    replay=_Actions.replay

    def session(self,seed):
        from quorune.semantics import SemanticRegistry
        session=self._Actions.session(self,seed)
        session.engine.semantics=SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(self.db,session.engine.semantics,tuple(self.db.iter_cards()),
            trust_level='provisional',capability_registry=self.registry,capability_profile='commander_review',
            promote_exact_runtime_handlers=True,promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,promote_exact_capability_declarations=True)
        return session

    def test_original_alseid_sacrifice_grants_chosen_protection_to_enchantment_and_replays(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        session=self.session(387001);engine=session.engine
        source=self.add(engine,"Alseid of Life's Bounty")
        target=self.add(engine,'Absolute Grace')
        foreign=self.add(engine,'Absolute Grace',seat='B',ref='foreign-enchantment')
        red=self.add(engine,'Generic Temporary Red Body',seat='B')
        action=self.ready(session,source,{'C':1})
        self.assertIn(target.ref,action['target_schema']['legal_refs'])
        self.assertNotIn(foreign.ref,action['target_schema']['legal_refs'])
        program=compile_best_available_card_program(self.db,self.db.lookup(source.printed_name),
            semantic_registry=engine.semantics,capability_registry=self.registry,capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program,capability_registry=self.registry,
            profile='commander_review')['strict_capability_ready'])
        original=source.logical_object_id
        self.checkpoint(session);before=authoritative_state_hash(session.state)
        rejected=session.act('pilot:A',{'action_id':action['id'],'targets':[foreign.ref],'pay':'auto'})
        self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(session.state))
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);decision=self.resolve(session)
        self.assertEqual('graveyard',engine.state.cards[source.object_id].zone)
        self.assertEqual('semantic.choice',decision.kind)
        self.assertEqual(['A'],list(decision.actors))
        self.assertTrue(any(event.object_incarnation==original for event in engine._current_turn_history('permanent_sacrificed')))
        loaded=self.replay(session,load=True);before=authoritative_state_hash(loaded.state)
        rejected=loaded.act('pilot:B',{'action_id':'choose','choice':'R'})
        self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(loaded.state))
        accepted=loaded.act('pilot:A',{'action_id':'choose','choice':'R'})
        self.assertTrue(accepted.ok,accepted.summary)
        current=loaded.state.cards[target.object_id]
        self.assertEqual(ProtectionVerdict.BLOCKED,protection_verdict_for_ref(loaded.engine,
            loaded.engine._effective_card_data(current),red.ref))
        self.replay(loaded)
        expire_end_of_turn_continuous_effects(loaded.state)
        self.assertEqual(ProtectionVerdict.ALLOWED,protection_verdict_for_ref(loaded.engine,
            loaded.engine._effective_card_data(current),red.ref))

    def test_original_absolute_law_live_global_protection_tracks_late_entry_and_source_departure(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        session=self.session(387002);engine=session.engine
        source=self.add(engine,'Absolute Law',zone='hand')
        body=self.add(engine,'Generic Bound Body',seat='B')
        red=self.add(engine,'Generic Temporary Red Body',seat='C')
        action=self.ready(session,source,{'W':1,'C':1})
        program=compile_best_available_card_program(self.db,self.db.lookup(source.printed_name),
            semantic_registry=engine.semantics,capability_registry=self.registry,capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program,capability_registry=self.registry,
            profile='commander_review')['strict_capability_ready'])
        self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual(ProtectionVerdict.BLOCKED,protection_verdict_for_ref(engine,engine._effective_card_data(body),red.ref))
        self.replay(session)
        later=self.add(engine,'Generic Bound Body',seat='D',ref='late-protection-body')
        self.assertEqual(ProtectionVerdict.BLOCKED,protection_verdict_for_ref(engine,engine._effective_card_data(later),red.ref))
        engine.move_card(source.object_id,'graveyard',reason='fixture live source departure')
        self.assertEqual(ProtectionVerdict.ALLOWED,protection_verdict_for_ref(engine,engine._effective_card_data(body),red.ref))
        self.assertEqual(ProtectionVerdict.ALLOWED,protection_verdict_for_ref(engine,engine._effective_card_data(later),red.ref))

    def test_fixed_nonhuman_protection_spell_preserves_nearby_human_counterexample(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        session=self.session(387003);engine=session.engine
        source=self.add(engine,'Generic Nonhuman Protection',zone='hand')
        target=self.add(engine,'Generic Bound Body')
        human=self.add(engine,'Generic Bound Body',seat='B',ref='human-source')
        spirit=self.add(engine,"Alseid of Life's Bounty",seat='C',ref='spirit-source')
        action=self.ready(session,source,{'W':1})
        program=compile_best_available_card_program(self.db,self.db.lookup(source.printed_name),
            semantic_registry=engine.semantics,capability_registry=self.registry,capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program,capability_registry=self.registry,
            profile='commander_review')['strict_capability_ready'])
        self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual(ProtectionVerdict.BLOCKED,protection_verdict_for_ref(engine,engine._effective_card_data(target),spirit.ref))
        self.assertEqual(ProtectionVerdict.ALLOWED,protection_verdict_for_ref(engine,engine._effective_card_data(target),human.ref))
        self.assertFalse(engine._can_block(target,spirit)[0])
        self.assertTrue(engine._can_block(target,human)[0])
        self.replay(session)


class TemporaryTargetInteractionRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "temporary-target.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/scryfall-exact-lists.json", FIXTURE_PATH], path)
        cls.db = CardDatabase(path)
        loader = DeckLoader(cls.db)
        cls.mishra = loader.load(ROOT / "examples/mishra-eminent-one.txt", commander="Mishra, Eminent One")
        cls.zimone = loader.load(ROOT / "examples/zimone-and-dina.txt", commander="Zimone and Dina")
        cls.registry = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def session(self, seed):
        session = make_session(self.db, self.mishra, self.zimone, players=4, seed=seed)
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        records = tuple(self.db.by_oracle_id(row["oracle_id"]) for row in json.loads(FIXTURE_PATH.read_text(encoding='utf-8'))["cards"] if row["oracle_text"])
        register_generated_programs(
            self.db, engine.semantics, records, trust_level="provisional", capability_registry=self.registry,
            capability_profile="commander_review", promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True, promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        for row in records:
            programs = engine.semantics.programs_for_oracle(row.oracle_id)
            if programs:
                self.assertTrue(all(engine.semantic_program_is_current_trusted(p) for p in programs))
            else:
                ir = compile_oracle_card(row, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
        return session

    def add(self, engine, name, *, seat="A", zone="battlefield", ref=None):
        row = self.db.lookup(name)
        identity = ref or name.lower().replace(" ", "-")
        card = CardInstance(
            object_id="fixture:" + identity, ref=identity, oracle_id=row.oracle_id,
            printed_name=row.name, owner=seat, controller=seat, zone=zone,
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats) if zone == "battlefield" else [seat],
            revealed_to=list(engine.seats) if zone == "battlefield" else [seat],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def ready(self, session, card, *, mana=None):
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        if mana:
            engine.state.players["A"].mana_pool.update(mana)
        engine._grant_priority("A")
        engine.pump()
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next(a for a in actions if a.get("card") == card.ref or a["id"].startswith("activate:" + card.ref + ":"))

    def checkpoint(self, session):
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()

    def resolve(self, session):
        for _ in range(48):
            decision = session.state.pending_decision
            if decision and decision.kind != "priority":
                return decision
            if not session.state.stack:
                return None
            result = session.act(session.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.fail("Temporary effect did not finish resolution")

    def replay(self, session, *, load_pending=False):
        expected = authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "temporary-target-record"
            session.save(path)
            replay = replay_record(path, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(expected, replay["final_state_hash"])
            if load_pending:
                loaded = CommanderSession.load(self.db, path)
                self.assertEqual(expected, authoritative_state_hash(loaded.state))
                return loaded

    def cast(self, session, source, target, *, mana, x=None, checkpoint=False):
        action = self.ready(session, source, mana=mana)
        if checkpoint:
            self.checkpoint(session)
        response = {"action_id": action["id"], "targets": [target.ref], "pay": "auto"}
        if x is not None:
            response["x"] = x
        result = session.act("pilot:A", response)
        self.assertTrue(result.ok, result.summary)
        return result

    def test_trusted_x_cast_uses_selected_cost_and_expires(self):
        session = self.session(227610)
        engine = session.engine
        target = self.add(engine, "Generic Temporary Red Body")
        source = self.add(engine, "Generic Temporary X Growth", zone="hand")
        action = self.ready(session, source, mana={"G": 1, "C": 3})
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        self.checkpoint(session)
        result = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "x": 3, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(3, engine.state.stack[-1].x_value)
        self.resolve(session)
        self.assertEqual(5, engine._numeric_stat(target.object_id, "power"))
        self.assertEqual(9, engine._numeric_stat(target.object_id, "toughness"))
        self.assertIn("hexproof", engine._combat_keywords(target))
        self.assertIn("indestructible", engine._combat_keywords(target))
        self.assertEqual(0, engine.state.players["A"].mana_pool["C"])
        self.replay(session)
        self.assertGreater(expire_end_of_turn_continuous_effects(engine.state), 0)
        self.assertEqual(2, engine._numeric_stat(target.object_id, "power"))
        self.assertNotIn("hexproof", engine._combat_keywords(target))
        shrink = self.add(engine, "Generic Temporary X Shrink", zone="hand")
        self.cast(session, shrink, target, mana={"B": 1, "C": 2}, x=2, checkpoint=True)
        self.resolve(session)
        self.assertEqual(0, engine._numeric_stat(target.object_id, "power"))
        self.assertEqual(4, engine._numeric_stat(target.object_id, "toughness"))
        self.replay(session)

    def test_stale_target_and_payment_rejection_roll_back(self):
        session = self.session(227611)
        engine = session.engine
        target = self.add(engine, "Generic Temporary Red Body")
        enemy = self.add(engine, "Generic Temporary Red Body", seat="B", ref="enemy")
        source = self.add(engine, "Generic Temporary X Growth", zone="hand")
        action = self.ready(session, source, mana={"G": 1, "C": 1})
        for targets, x in (([enemy.ref], 1), ([target.ref], 3)):
            before = authoritative_state_hash(engine.state)
            rejected = session.act("pilot:A", {"action_id": action["id"], "targets": targets, "x": x, "pay": "auto"})
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(engine.state))
        accepted = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "x": 1, "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        engine.move_card(target.object_id, "exile", log=False)
        engine.move_card(target.object_id, "battlefield", controller="A", log=False)
        self.resolve(session)
        self.assertEqual(2, engine._numeric_stat(target.object_id, "power"))
        self.assertNotIn("hexproof", engine._combat_keywords(target))
        self.assertFalse(engine.state.continuous_effects)

    def test_temporary_protection_uses_debt_and_current_chooser(self):
        session = self.session(227612)
        engine = session.engine
        source = self.add(engine, "Generic Temporary Recipient Shield")
        target = self.add(engine, "Generic Temporary Red Body", seat="B", ref="recipient")
        blocker = self.add(engine, "Generic Temporary Red Body", seat="A", ref="red-blocker")
        action = self.ready(session, source, mana={"C": 1})
        self.checkpoint(session)
        activated = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(activated.ok, activated.summary)
        pending = self.resolve(session)
        self.assertEqual("semantic.choice", pending.kind)
        self.assertEqual(["B"], list(pending.actors))
        for seat in "ACD":
            self.assertIsNone(session.packet("pilot:" + seat, full=True)["decision"])
        loaded = self.replay(session, load_pending=True)
        before = authoritative_state_hash(loaded.state)
        rejected = loaded.act("pilot:A", {"action_id": "choose", "choice": "R"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(loaded.state))
        chosen = loaded.act("pilot:B", {"action_id": "choose", "choice": "R"})
        self.assertTrue(chosen.ok, chosen.summary)
        self.resolve(loaded)
        loaded_target = loaded.state.cards[target.object_id]
        loaded_blocker = loaded.state.cards[blocker.object_id]
        self.assertEqual("R", protection_specs(loaded.engine._effective_ability_fragments(loaded_target))[0].quality)
        self.assertEqual(ProtectionVerdict.BLOCKED, protection_verdict_for_ref(
            loaded.engine, loaded.engine._effective_card_data(loaded_target), loaded_blocker.ref,
        ))
        self.assertFalse(loaded.engine._can_block(loaded_target, loaded_blocker)[0])
        self.replay(loaded)
        schema = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1}
        self.assertNotIn(loaded_target.ref, loaded.engine._semantic_target_options("A", schema, source_ref=loaded_blocker.ref))
        loaded.engine.apply_effect({"op": "damage", "source": loaded_blocker.ref, "target": loaded_target.ref, "amount": 2}, actor="A")
        self.assertEqual(0, loaded_target.marked_damage)
        expire_end_of_turn_continuous_effects(loaded.state)
        self.assertEqual(ProtectionVerdict.ALLOWED, protection_verdict_for_ref(
            loaded.engine, loaded.engine._effective_card_data(loaded_target), loaded_blocker.ref,
        ))
        # A separate late-control-change probe checks resolution-time chooser
        # identity without claiming those diagnostic mutations are commands.
        session = loaded
        engine = loaded.engine
        source = engine.state.cards[source.object_id]
        target = loaded_target
        source.tapped = False
        action = self.ready(session, source, mana={"C": 1})
        accepted = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        engine.change_control(target.object_id, "C")
        pending = self.resolve(session)
        self.assertEqual(["C"], list(pending.actors))

    def test_trusted_keyword_choice_and_unblockable_activation(self):
        session = self.session(227614)
        engine = session.engine
        target = self.add(engine, "Generic Temporary Red Body")
        choice = self.add(engine, "Generic Temporary Keyword Choice", zone="hand")
        self.cast(session, choice, target, mana={"B": 1}, checkpoint=True)
        pending = self.resolve(session)
        self.assertEqual("semantic.choice", pending.kind)
        self.assertEqual(3, engine._numeric_stat(target.object_id, "power"))
        accepted = session.act("pilot:A", {"action_id": "choose", "choice": "Lifelink"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        self.assertIn("lifelink", engine._combat_keywords(target))
        self.assertNotIn("deathtouch", engine._combat_keywords(target))
        self.replay(session)
        expire_end_of_turn_continuous_effects(engine.state)
        mentor = self.add(engine, "Generic Temporary Crossing Mentor")
        enemy = self.add(engine, "Generic Temporary Red Body", seat="B", ref="enemy-blocker")
        action = self.ready(session, mentor, mana={"C": 1})
        legal = set(action["target_schema"]["legal_refs"])
        self.assertIn(target.ref, legal)
        self.assertNotIn(mentor.ref, legal)
        self.assertNotIn(enemy.ref, legal)
        self.checkpoint(session)
        accepted = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        self.assertTrue(mentor.tapped)
        self.assertIn("lifelink", engine._combat_keywords(target))
        self.assertFalse(engine._can_block(target, enemy)[0])
        self.replay(session)
        expire_end_of_turn_continuous_effects(engine.state)
        self.assertTrue(engine._can_block(target, enemy)[0])

    def test_current_target_conditions_and_regeneration(self):
        session = self.session(227616)
        engine = session.engine
        plain = self.add(engine, "Generic Temporary Red Body")
        legend = self.add(engine, "Generic Temporary Legendary Body")
        for index, target in enumerate((plain, legend)):
            source = self.add(engine, "Generic Temporary Legendary Growth", zone="hand", ref=f"legendary-growth-{index}")
            self.cast(session, source, target, mana={"G": 1})
            self.resolve(session)
            self.assertEqual(4, engine._numeric_stat(target.object_id, "power"))
            self.assertEqual(target is legend, "trample" in engine._combat_keywords(target))
        expire_end_of_turn_continuous_effects(engine.state)
        source = self.add(engine, "Generic Temporary Legendary Growth", zone="hand", ref="late-legendary-growth")
        self.cast(session, source, legend, mana={"G": 1})
        create_resolution_continuous_effect(
            engine, source=resolution_effect_source(engine, {}, fallback_card=plain),
            targets=(legend,), layer=Layer.TYPE, sublayer="4",
            operations=(ContinuousOperation("remove_types", ["legendary"], field="supertypes"),),
        )
        self.resolve(session)
        self.assertNotIn("trample", engine._combat_keywords(legend))
        self.assertEqual(4, engine._numeric_stat(legend.object_id, "power"))
        source = self.add(engine, "Generic Temporary Counter Growth", zone="hand")
        self.cast(session, source, plain, mana={"G": 1})
        self.resolve(session)
        self.assertNotIn("flying", engine._combat_keywords(plain))
        engine.apply_effect({"op": "place_counters", "card": plain.ref, "counter": "test", "amount": 1, "source": legend.ref}, actor="A")
        source = self.add(engine, "Generic Temporary Counter Growth", zone="hand", ref="positive-counter-growth")
        self.cast(session, source, plain, mana={"G": 1})
        self.resolve(session)
        self.assertIn("flying", engine._combat_keywords(plain))
        engine.apply_effect({"op": "remove_counters", "card": plain.ref, "counter": "test", "amount": 1, "source": legend.ref}, actor="A")
        self.assertIn("flying", engine._combat_keywords(plain))
        regeneration = self.add(engine, "Generic Temporary Regeneration Growth", zone="hand")
        self.cast(session, regeneration, plain, mana={"B": 1})
        self.resolve(session)
        self.assertEqual(1, plain.regeneration_shields)
        before = engine._numeric_stat(plain.object_id, "power")
        engine.apply_effect({"op": "destroy", "card": plain.ref}, actor="A")
        self.assertEqual("battlefield", plain.zone)
        self.assertEqual(0, plain.regeneration_shields)
        self.assertTrue(plain.tapped)
        self.assertEqual(before, engine._numeric_stat(plain.object_id, "power"))


class FixedTargetColorTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "fixed-target-color.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", FIXTURE_PATH], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Fixed color witness", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def activate(self, session, source, ability, target):
        self.priority(session, "A")
        actions = session.packet("pilot:A", full=True)["decision"]["legal_actions"]
        action, = [row for row in actions if row["id"] == f"activate:{source.ref}:{ability}"]
        result = session.act("pilot:A", {"action_id": action["id"], "targets": [target], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)

    def colors(self, session, card):
        return tuple(session.engine._effective_card_data(session.state.cards[card.object_id])["colors"])

    def test_fixed_target_color_shape_and_runtime_authority(self):
        from quorune.card_programs import bind_semantic_program_runtime
        from quorune.compiler.fixed_target_color import fixed_target_color_template
        text = "Target spell or permanent becomes colorless."
        ir = compile_oracle_card(record(text), capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        effect, = ir.faces[0].nodes[0].effects
        self.assertEqual((), decode_fixed_target_color(effect)[1])
        for altered in ({"colors": ["WU"]}, {"colors": ["W", "U"]}, {"card": "$source"},
                        {"schema_version": 14.0}, {"duration": "until_next_turn"}):
            with self.subTest(altered=altered), self.assertRaises(ValueError):
                decode_fixed_target_color({**effect, **altered})
        for unsupported in ("Target creature becomes white in addition to its other colors.",
                            "Target spell or permanent becomes a color of your choice."):
            self.assertIsNone(fixed_target_color_template(unsupported))
        with patch("quorune.compiler.resolution_effect_templates.fixed_target_color_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(record(text), capability_registry=self.registry).status)

        session = self.session(105301)
        moonlace = self.add(session.engine, "Moonlace", zone="hand")
        program, = [row for row in session.engine.semantics.programs_for_oracle(moonlace.oracle_id) if row.effects]
        for removed in (FIXED_TARGET_COLOR_CAPABILITY, "target.revalidate_resolution"):
            dependencies = tuple(cap for cap in program.capability_dependencies if cap != removed)
            altered = replace(program, capability_dependencies=dependencies,
                capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
            binding = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"])
            self.assertIn("capability:undeclared_runtime_dependency:" + removed, binding["blockers"])

    def test_moonlace_keeps_permanent_spell_color_through_entry_and_resets_on_blink(self):
        session = self.session(105302)
        engine = session.engine
        tails = self.add(engine, "Eight-and-a-Half-Tails")
        bear = self.add(engine, "Grizzly Bears", zone="hand")
        moonlace = self.add(engine, "Moonlace", zone="hand")
        blink = self.add(engine, "Cloudshift", zone="hand")
        self.add(engine, "Generic Bound Plains", ref="color-blink-plains")
        self.add(engine, "Generic Bound Plains", ref="color-spare-plains")
        self.add(engine, "Island", ref="color-moonlace-island")
        engine.move_card(session.state.players["A"].zones["hand"][0], "library", log=False, semantic_events=False)
        self.assert_closed(session, moonlace)
        self.assert_closed(session, tails)
        self.prepare(session, mana={"C": 1, "G": 1})
        self.checkpoint(session)
        self.cast(session, "A", bear)
        spell = session.state.stack[-1]
        initial_identity = session.state.cards[bear.object_id].logical_object_id
        self.cast(session, "A", moonlace, [spell.ref])
        self.resolve_top(session)
        self.assertEqual((), self.colors(session, bear))
        self.activate(session, tails, "ab2", spell.ref)
        self.resolve_top(session)
        self.assertEqual(("W",), self.colors(session, bear))
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        entered = session.state.cards[bear.object_id]
        self.assertEqual("battlefield", entered.zone)
        self.assertEqual(entered.object_id, bear.object_id)
        entered_identity = entered.logical_object_id
        self.assertEqual(("W",), self.colors(session, bear))
        self.assertEqual("{1}{G}", session.engine._effective_card_data(entered)["mana_cost"])
        self.until(session, lambda game: game.state.active_player == "B" and game.state.phase == "precombat_main")
        self.assertEqual((), self.colors(session, bear))
        self.cast(session, "A", blink, [bear.ref])
        self.assertIsNone(self.resolve(session))
        self.assertNotEqual(entered_identity, session.state.cards[bear.object_id].logical_object_id)
        self.assertEqual(("G",), self.colors(session, bear))
        self.replay(session, load=True)

    def test_white_recolor_revalidates_original_spell_and_copy_uses_its_own_color(self):
        session = self.session(105303)
        engine = session.engine
        tails = self.add(engine, "Eight-and-a-Half-Tails")
        original_target = self.add(engine, "Generic Bound Body", ref="original-bolt-target")
        copy_target = self.add(engine, "Generic Bound Body", ref="copy-bolt-target")
        bolt = self.add(engine, "Lightning Bolt", seat="B", zone="hand")
        self.add(engine, "Mountain", seat="B")
        twincast = self.add(engine, "Twincast", zone="hand")
        moonlace = self.add(engine, "Moonlace", zone="hand", ref="color-copy-moonlace")
        self.add(engine, "Island", ref="color-copy-island-one")
        self.add(engine, "Island", ref="color-copy-island-two")
        self.add(engine, "Island", ref="color-copy-island-three")
        self.prepare(session, mana={"C": 4, "W": 2})
        self.checkpoint(session)
        self.cast(session, "B", bolt, [original_target.ref])
        original_spell = session.state.stack[-1]
        for target in (original_target, copy_target):
            self.activate(session, tails, "ab1", target.ref)
            self.resolve_top(session)
        self.activate(session, tails, "ab2", original_spell.ref)
        self.resolve_top(session)
        self.assertEqual(("W",), self.colors(session, bolt))
        self.cast(session, "A", twincast, [original_spell.ref])
        decision = self.resolve(session)
        self.assertIsNotNone(decision)
        session = self.replay(session, load=True)
        result = session.act("pilot:A", {"action_id": "choose", "targets": [copy_target.ref]})
        self.assertTrue(result.ok, result.summary)
        copy = next(item for item in session.state.stack if item.kind == "spell_copy")
        self.assertEqual(["R"], session.engine._target_snapshot(copy.ref)["colors"])
        recolored_copy = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(0, session.state.cards[original_target.object_id].marked_damage)
        self.assertEqual(3, session.state.cards[copy_target.object_id].marked_damage)
        self.replay(session, load=True)
        self.cast(recolored_copy, "A", moonlace, [original_spell.ref])
        self.resolve_top(recolored_copy)
        self.assertEqual([], recolored_copy.engine._target_snapshot(original_spell.ref)["colors"])
        self.activate(recolored_copy, tails, "ab2", copy.ref)
        self.resolve_top(recolored_copy)
        self.assertEqual(["W"], recolored_copy.engine._target_snapshot(copy.ref)["colors"])
        self.assertIsNone(self.resolve(recolored_copy))
        self.assertEqual(3, recolored_copy.state.cards[original_target.object_id].marked_damage)
        self.assertEqual(0, recolored_copy.state.cards[copy_target.object_id].marked_damage)
        self.assertFalse(any(event.code == "stack.resolve" and event.details.get("stack") == copy.ref
                             for event in recolored_copy.state.events))
        self.replay(recolored_copy, load=True)

    def test_recolored_permanent_spell_copy_keeps_its_color_as_the_same_token(self):
        session = self.session(105305)
        engine = session.engine
        bear = self.add(engine, "Grizzly Bears", zone="hand")
        moonlace = self.add(engine, "Moonlace", zone="hand")
        self.add(engine, "Island", ref="color-token-copy-island")
        self.prepare(session, mana={"C": 1, "G": 1})
        self.cast(session, "A", bear)
        original = session.state.stack[-1]
        copied = engine._copy_stack_item(controller="A", target=original, targets=[], target_groups={},
                                         reason="Permanent spell copy setup")
        self.prepare(session)
        self.checkpoint(session)
        self.cast(session, "A", moonlace, [copied.ref])
        self.resolve_top(session)
        self.assertEqual([], session.engine._target_snapshot(copied.ref)["colors"])
        self.assertEqual(["G"], session.engine._target_snapshot(original.ref)["colors"])
        session = self.replay(session, load=True)
        self.resolve_top(session)
        token = session.state.cards[copied.card_object_id]
        self.assertTrue(token.is_token)
        self.assertEqual("battlefield", token.zone)
        self.assertEqual((), self.colors(session, token))
        self.assertIsNone(self.resolve(session))
        self.assertEqual(("G",), self.colors(session, bear))
        self.replay(session, load=True)

    def test_colored_face_down_permanent_exposes_its_color_and_keeps_its_identity_private(self):
        session = self.session(105304)
        engine = session.engine
        tails = self.add(engine, "Eight-and-a-Half-Tails")
        hidden = self.add(engine, "Grizzly Bears", seat="B", ref="color-face-down-permanent")
        hidden.face_down = True
        hidden.known_to = ["B"]
        hidden.revealed_to = ["B"]
        thoughtlace = self.add(engine, "Thoughtlace", zone="hand")
        self.add(engine, "Island", ref="color-thoughtlace-island")
        self.prepare(session, mana={"C": 1, "W": 1})
        self.checkpoint(session)
        self.activate(session, tails, "ab1", tails.ref)
        ability = session.state.stack[-1]
        self.priority(session, "A")
        before = authoritative_state_hash(session.state)
        rejected = session.act("pilot:A", {"action_id": f"cast:{thoughtlace.ref}", "targets": [ability.ref], "pay": "auto"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.cast(session, "A", thoughtlace, [hidden.ref])
        self.assertIsNone(self.resolve(session))
        for seat in "ACD":
            packet = session.packet("pilot:" + seat, full=True)
            packet_text = json.dumps(packet)
            self.assertIn(hidden.ref, packet_text)
            self.assertNotIn(hidden.printed_name, packet_text)
            self.assertNotIn(hidden.oracle_id[:8], packet_text)
            self.assertNotIn(hidden.object_id, packet_text)
        self.assertEqual(("U",), self.colors(session, hidden))
        packet = session.packet("pilot:C", full=True)
        self.assertIn('"colors": ["U"]', json.dumps(packet))
        self.replay(session, load=True)


class CardTypeProtectionCompilerTests(unittest.TestCase):
    def test_card_type_protection_uses_only_closed_activation_and_choices(self):
        from quorune.ability_fragments import ProtectionQualityKind, ProtectionSpec, ability_fragment_from_dict
        from quorune.compiler.direct_target import direct_permanent_target_spec
        from quorune.errors import GameRuleError
        from quorune.replacement.immutable import thaw_value
        from quorune.rules.temporary_target_interactions import (
            chosen_card_type_protection_target_result,
            chosen_card_type_target_protection_effect,
        )
        from quorune.stack_resolution import arbiter_resolution_effects
        from quorune.type_subtype_vocabulary import CARD_TYPES

        capabilities = load_default_capability_registry()

        def compile_text(text):
            return compile_oracle_card(record(text, type_line="Creature — Human Cleric", mana_cost="{2}{G}"),
                                       capability_registry=capabilities, capability_profile="commander_review")

        compiled = compile_text(_MARSHGLASS_TEXT)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        node, = compiled.faces[0].nodes
        self.assertEqual(("activate", "battlefield"), (node.event, node.active_zone))
        self.assertIs(node.cost["tap_source"], True)
        self.assertIn("continuous.resolution.chosen_card_type_target_protection", node.capability_dependencies)
        schema = direct_permanent_target_spec("another target creature you control").to_target_schema()
        self.assertEqual(schema, node.target_schema)
        effect, = node.effects
        self.assertEqual(chosen_card_type_target_protection_effect(), effect)
        self.assertEqual(1, effect["chosen_card_type_target_protection_version"])
        self.assertEqual(set(CARD_TYPES), {row["id"] for row in effect["options"]})
        raw_marker = thaw_value(effect)
        for raw in (raw_marker, {"op": "offer_optional_effect", "player": "A", "effects": [raw_marker]}):
            with self.assertRaisesRegex(GameRuleError, "requires its registered tap activation"):
                arbiter_resolution_effects([raw])
        ordinary_grant = {"op": "grant_keyword_until_end_of_turn", "card": "recipient", "keyword": "Flying"}
        self.assertEqual([ordinary_grant], arbiter_resolution_effects([ordinary_grant]))
        ref = "marsh-recipient"
        row = SimpleNamespace(logical_object_id="recipient-object@2", phased_out=False, controller="A", types=("creature",))
        stack = SimpleNamespace(controller="A", kind="activated_ability", targets=(ref,),
                                target_snapshots={ref: {"object_id": "recipient-object", "zone_change_counter": 2}})
        query = SimpleNamespace(active_seats=("A", "B"), object=lambda _ref, *, zones: row)
        materialized = chosen_card_type_target_protection_effect(player="A", card=ref)
        for card_type in CARD_TYPES:
            with self.subTest(card_type=card_type):
                grant, = chosen_card_type_protection_target_result(materialized, stack=stack, actor="A", controller="A",
                                                                 choices=set(CARD_TYPES), selected=card_type, query=query)
                self.assertEqual(("grant_keyword_until_end_of_turn", ref), (grant["op"], grant["card"]))
                self.assertEqual(ProtectionSpec(ProtectionQualityKind.CARD_TYPE, card_type),
                                 ability_fragment_from_dict(grant["ability_fragment"]))
        row.logical_object_id = "recipient-object@3"
        self.assertEqual((), chosen_card_type_protection_target_result(
            materialized, stack=stack, actor="A", controller="A", choices=set(CARD_TYPES), selected="artifact", query=query,
        ))
        row.logical_object_id = "recipient-object@2"
        row.controller = "B"
        self.assertEqual((), chosen_card_type_protection_target_result(
            materialized, stack=stack, actor="A", controller="A", choices=set(CARD_TYPES), selected="artifact", query=query,
        ))
        for text in (
            _MARSHGLASS_TEXT.replace("{T}:", "{1}:"),
            _MARSHGLASS_TEXT.replace("Another target", "Target"),
            _MARSHGLASS_TEXT.replace("you control", "an opponent controls"),
            _MARSHGLASS_TEXT.replace("card type", "creature type"),
            _MARSHGLASS_TEXT.replace("until end of turn", "until your next turn"),
        ):
            with self.subTest(text=text):
                self.assertFalse(any(other.exact and other.effects == node.effects
                                     for face in compile_text(text).faces for other in face.nodes))

    def test_omitting_typed_card_type_protection_is_detected(self):
        from quorune.compiler import temporary_target_interactions as compiler

        body = _MARSHGLASS_TEXT.split(": ", 1)[1]

        def witness():
            template = compiler.temporary_target_interaction_effect_template(body)
            self.assertIsNotNone(template)
            effect, = template.compiled()[1]
            self.assertEqual(1, effect["chosen_card_type_target_protection_version"])

        witness()
        with patch.object(compiler.native.TemporaryInteractionCompiler, "temporary_target_interaction_effect_template",
                          return_value=None):
            with self.assertRaises(AssertionError):
                witness()


class CardTypeProtectionNativeTests(InheritedNativeFixture, unittest.TestCase):

    finish_turn = OptionalResultFollowupFixture.finish_turn

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        fixture = directory / "marshglass-originals.json"
        cards = []
        for index, name, kind, mana, value, colors, text, power, toughness in (
            (2699, "Marshglass Devotee", "Creature — Human Cleric", "{2}{G}", 3, ["G"], _MARSHGLASS_TEXT, "1", "3"),
            (2700, "Siltreed Runner", "Creature — Lizard", "{1}{U}", 2, ["U"], "", "2", "3"),
            (2701, "Sable Clasp", "Artifact — Equipment", "{R}", 1, ["R"], "Equip {1}", None, None),
            (2702, "Plainspoken Spark", "Instant", "{R}", 1, ["R"], "Target creature gets +1/+1 until end of turn.", None, None),
            (2703, "Slipgate Reprise", "Instant", "{1}{W}", 2, ["W"],
             "Exile target creature you control, then return that card to the battlefield under its owner's control.", None, None),
        ):
            cards.append({
                "oracle_id": f"00000000-0000-4000-8000-{index:012d}", "name": name, "type_line": kind,
                "mana_cost": mana, "cmc": value, "colors": colors, "color_identity": colors,
                "oracle_text": text, "power": power, "toughness": toughness,
                "keywords": ["Equip"] if name == "Sable Clasp" else [], "layout": "normal",
                "released_at": "2024-01-01", "legalities": {"commander": "legal"},
            })
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        path = directory / "marshglass.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Marshglass", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def _offer(self, game, source):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = (row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        return action

    def _reject_without_mutation(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_card_type_protection_activates_revalidates_and_replays(self):
        from quorune.ability_fragments import ProtectionQualityKind, ProtectionSpec
        from quorune.type_subtype_vocabulary import CARD_TYPES

        for stale in (False, True):
            with self.subTest(stale=stale):
                game = self.session(2699103 + int(stale))
                source = self.add(game.engine, "Marshglass Devotee")
                target = self.add(game.engine, "Siltreed Runner", ref="marsh-own-recipient")
                foreign = self.add(game.engine, "Siltreed Runner", seat="B", ref="marsh-foreign-creature")
                equipment = self.add(game.engine, "Sable Clasp")
                same_color_spell = self.add(game.engine, "Plainspoken Spark", zone="hand")
                blink = self.add(game.engine, "Slipgate Reprise", zone="hand")
                source.acquired_control_turn_count = -1
                for card in (source, equipment, same_color_spell, blink):
                    self.assert_closed(game, card)
                game.state.config.semantic_policy = "trusted_only"
                self.prepare(game, mana={"C": 1, "W": 1, "R": 1})
                self.checkpoint(game)
                self.assertIn(target.ref, self._offer(game, equipment)["target_schema"]["legal_refs"])
                action = self._offer(game, source)
                self.assertEqual({target.ref}, set(action["target_schema"]["legal_refs"]))
                command = {"action_id": action["id"], "targets": [target.ref], "pay": "auto"}
                for bad in (source, foreign, equipment):
                    self._reject_without_mutation(game, "A", {**command, "targets": [bad.ref]})
                accepted = game.act("pilot:A", command)
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertTrue(game.state.cards[source.object_id].tapped)

                if stale:
                    old_identity = game.state.cards[target.object_id].logical_object_id
                    self.cast_for(game, "A", blink, [target.ref])
                    self.resolve_top(game)
                    new_target = game.state.cards[target.object_id]
                    self.assertEqual("battlefield", new_target.zone)
                    self.assertNotEqual(old_identity, new_target.logical_object_id)
                    game = self.replay(game, load=True)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual((), protection_specs(game.engine._effective_ability_fragments(game.state.cards[target.object_id])))
                    self.assertTrue(game.state.cards[source.object_id].tapped)
                    self.replay(game, load=True)
                    continue

                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                for seat in "BCD":
                    self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
                schema = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
                self.assertEqual(set(CARD_TYPES), set(schema["legal_values"]))
                game = self.replay(game, load=True)
                choice = {"action_id": "choose", schema["field"]: "artifact"}
                self._reject_without_mutation(game, "B", choice)
                for invalid in ("legendary", "lizard", "red", "artifact creature"):
                    self._reject_without_mutation(game, "A", {**choice, schema["field"]: invalid})
                accepted = game.act("pilot:A", choice)
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertIsNone(self.resolve(game))
                target_card = game.state.cards[target.object_id]
                self.assertEqual((ProtectionSpec(ProtectionQualityKind.CARD_TYPE, "artifact"),),
                                 protection_specs(game.engine._effective_ability_fragments(target_card)))
                equip = self._offer(game, equipment)
                self.assertNotIn(target.ref, equip["target_schema"]["legal_refs"])
                self._reject_without_mutation(game, "A", {"action_id": equip["id"], "targets": [target.ref], "pay": "auto"})
                self.cast_for(game, "A", same_color_spell, [target.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(3, game.engine._numeric_stat(target.object_id, "power"))
                self.finish_turn(game)
                target_card = game.state.cards[target.object_id]
                self.assertEqual((), protection_specs(game.engine._effective_ability_fragments(target_card)))
                self.assertEqual(2, game.engine._numeric_stat(target.object_id, "power"))
                self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
