from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from common import ROOT, keep_all, load_assets, make_session
from inherited_composition_fixture import InheritedNativeFixture
import test_qualified_public_history as history
from quorune.card_programs import compile_card_program
from copy import deepcopy
from quorune.carddb import CardDatabase
from scripts.build_test_database import build_fixture_database
from quorune.compiler.combat_metadata_templates import (
    static_goad_prohibition_handler,
)
from quorune.declaration_fragments import ATTACHED_GOAD_CAPABILITY, ATTACHED_GOAD_HANDLER_ID
from quorune.declaration_requirement_runtime import typed_attacker_requirements
from quorune.engine import GameRuleError
from quorune.model import CardInstance, CombatState, TurnEntry
from quorune.oracle_ir import (
    compile_oracle_card,
    generated_programs,
    register_generated_programs,
)
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.combat_metadata import (
    GOAD_PROHIBITION_EVENT,
    GOAD_PROHIBITION_HANDLER_ID,
    AttachedGoadFragmentHandler,
    active_goading_players,
    default_goad_prohibition_registry,
)
from quorune.semantic_runtime.context import SemanticNodeError
from test_granted_skulk import record


class AttachedGoadCompilerTests(unittest.TestCase):
    def test_closed_attached_goad_composes_only_with_closed_prefixes(self):
        capabilities = load_default_capability_registry()
        cases = (
            ("Enchanted creature is goaded.", "Enchantment — Aura", "aura", 1),
            ("Equipped creature gets +2/+0 and is goaded.", "Artifact — Equipment", "equipment", 2),
            ("Enchanted creature gets +3/+3, must be blocked if able, and is goaded.", "Enchantment — Aura", "aura", 3),
            ("Enchanted creature is a black Dragon with base power and toughness 4/2, has flying and deathtouch, and is goaded.", "Enchantment — Aura", "aura", 2),
        )
        for text, kind, subtype, count in cases:
            with self.subTest(text=text):
                ir = compile_oracle_card(record(text, kind), capability_registry=capabilities)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertEqual(1, node.span.line)
                self.assertEqual(count, len(node.handlers))
                self.assertIn(ATTACHED_GOAD_CAPABILITY, node.capability_dependencies)
                self.assertEqual(ATTACHED_GOAD_HANDLER_ID, node.handlers[-1]["handler_id"])
                self.assertEqual(subtype, node.handlers[-1]["fragment"]["value"]["source_subtype"])

    def test_attached_goad_rejects_open_grammar_and_malformed_descriptors(self):
        from quorune.rules.capabilities import CapabilityRegistry

        capabilities = load_default_capability_registry()
        for text in (
            "Enchanted creature is goaded until your next turn.",
            "Enchanted creature gets +2/+2 as long as it's attacking and is goaded.",
            "Enchanted creature can play lands from its graveyard and is goaded.",
            "Other creatures with the same name as this creature are goaded.",
        ):
            with self.subTest(text=text):
                ir = compile_oracle_card(record(text, "Enchantment — Aura"), capability_registry=capabilities)
                self.assertTrue(ir.material_residuals)

        exact = record("Enchanted creature is goaded.", "Enchantment — Aura")
        descriptor = compile_oracle_card(exact, capability_registry=capabilities).faces[0].nodes[0].handlers[0]
        for change in ({"source_subtype": "land"}, {"schema_version": True}, {"duration": "turn"}):
            invalid = {**descriptor, "fragment": {**descriptor["fragment"], "value": {
                **descriptor["fragment"]["value"], **change,
            }}}
            with self.subTest(change=change), self.assertRaises(SemanticNodeError):
                AttachedGoadFragmentHandler().validate(invalid)

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for capability in (ATTACHED_GOAD_CAPABILITY, "combat.declaration.typed_components"):
            blocked = deepcopy(raw)
            row = next(item for item in blocked["capabilities"] if item["id"] == capability)
            row.update(status="blocked", blockers=["fixture dependency withdrawal"])
            ir = compile_oracle_card(exact, capability_registry=CapabilityRegistry(blocked))
            self.assertTrue(ir.material_residuals, capability)

    def test_attached_goad_compiler_mutant_is_killed(self):
        card = record("Enchanted creature gets +2/+2 and is goaded.", "Enchantment — Aura")
        capabilities = load_default_capability_registry()
        self.assertEqual("exact", compile_oracle_card(card, capability_registry=capabilities).status)
        with mock.patch("quorune.compiler.runtime_templates.attached_goad_handler", return_value=None):
            self.assertTrue(compile_oracle_card(card, capability_registry=capabilities).material_residuals)


class AttachedGoadNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "attached-goad.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "fixed-goad-instruction-cards.json",
            fixtures / "attached-exile-activation-cards.json",
            fixtures / "attached-goad-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Attached goad", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def declaration(self, session, kind, seat):
        self.until(session, lambda s: s.state.pending_decision is not None
            and s.state.pending_decision.kind == kind and s.state.pending_decision.actors == [seat])
        self.assertEqual(kind, session.packet(f"pilot:{seat}", full=True)["decision"]["kind"])
        return session.state.pending_decision.payload_by_actor[seat]["declaration_constraints"]

    def test_actual_shiny_impetus_and_same_goader_instruction_follow_attachment_lifetime(self):
        for remove in (False, True):
            with self.subTest(remove=remove):
                session = self.session(701_150_041 + int(remove))
                engine = session.engine
                aura = self.add(engine, "Shiny Impetus", zone="hand")
                instruction = self.add(engine, "Disrupt Decorum", zone="hand")
                removal = self.add(engine, "Disenchant", zone="hand") if remove else None
                body = self.add(engine, "Generic Bound Body", seat="B")
                private = self.add(engine, "Generic Bound Growth", seat="D", zone="hand", ref="goad-private-card")
                body.acquired_control_turn_count = -1
                for card in (aura, instruction):
                    self.assert_closed(session, card)
                if removal is not None:
                    self.assert_closed(session, removal)
                self.prepare(session, mana={"C": 10, "R": 6, "W": 2})
                self.checkpoint(session)
                self.cast(session, "A", aura, [body.ref])
                self.assertIsNone(self.resolve(session))
                self.cast(session, "A", instruction)
                self.assertIsNone(self.resolve(session))
                self.assertEqual([], session.state.cards[body.object_id].goaded_by)
                if removal is not None:
                    self.cast(session, "A", removal, [aura.ref])
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual("graveyard", session.state.cards[aura.object_id].zone)

                spectator = session.packet("spectator", full=True)
                projected = next(obj for obj in spectator["state"]["players"]["B"]["bf"] if obj["id"] == body.ref)
                self.assertEqual(None if remove else ["A"], projected.get("goad"))
                self.assertNotIn(private.ref, json.dumps(spectator))
                direct = typed_attacker_requirements(
                    engine, session.state.cards[body.object_id],
                    active_seats=engine.active_seats, error_type=GameRuleError,
                )
                self.assertEqual(
                    [] if remove else ["choose", "choose_option_in"],
                    [row.kind for row in direct if ":goad:" in row.requirement_id],
                )
                self.assertEqual(2 if remove else 4, engine._numeric_stat(body.object_id, "power"))
                constraints = self.declaration(session, "combat.attackers", "B")
                self.assertEqual(0 if remove else 2, constraints["maximum_requirements"])
                attack_a = {"action_id": "attack", "attackers": {body.ref: "A"}}
                before = authoritative_state_hash(session.state)
                if remove:
                    result = session.act("pilot:B", attack_a)
                else:
                    self.assertFalse(session.act("pilot:B", attack_a).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    other = next(req for req in constraints["requirements"] if req["kind"] == "choose_option_in")
                    self.assertEqual(["C", "D"], other["options"])
                    result = session.act("pilot:B", {"action_id": "attack", "attackers": {body.ref: "C"}})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(0 if remove else 1, self.trigger_count(session, aura))
                if not remove:
                    self.assertIsNone(self.resolve(session))
                    treasure = [c for c in session.state.cards.values() if c.is_token and c.printed_name == "Treasure Token"]
                    self.assertEqual(["A"], [c.controller for c in treasure])
                self.replay(session, load=True)

    def test_actual_predatory_impetus_requires_a_block_from_the_defending_player(self):
        session = self.session(701_150_043)
        aura = self.add(session.engine, "Predatory Impetus", zone="hand")
        attacker = self.add(session.engine, "Generic Bound Body", seat="B", ref="predatory-attacker")
        blocker = self.add(session.engine, "Generic Bound Body", seat="C", ref="predatory-blocker")
        attacker.acquired_control_turn_count = -1
        self.assert_closed(session, aura)
        self.prepare(session, mana={"C": 7, "G": 2})
        self.checkpoint(session)
        self.cast(session, "A", aura, [attacker.ref])
        self.assertIsNone(self.resolve(session))
        self.declaration(session, "combat.attackers", "B")
        result = session.act("pilot:B", {"action_id": "attack", "attackers": {attacker.ref: "C"}})
        self.assertTrue(result.ok, result.summary)
        constraints = self.declaration(session, "combat.blockers", "C")
        self.assertEqual(1, constraints["maximum_requirements"])
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:C", {"action_id": "block", "blocks": {}}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:C", {"action_id": "block", "blocks": {blocker.ref: attacker.ref}})
        self.assertTrue(result.ok, result.summary)
        self.replay(session, load=True)

    def test_actual_eye_of_nidhogg_preserves_characteristics_and_live_goad(self):
        session = self.session(701_150_044)
        engine = session.engine
        aura = self.add(engine, "Eye of Nidhogg", zone="hand")
        body = self.add(engine, "Generic Bound Body", seat="B")
        self.assert_closed(session, aura)
        self.prepare(session, mana={"C": 8, "B": 4})
        self.checkpoint(session)
        self.cast(session, "A", aura, [body.ref])
        self.assertIsNone(self.resolve(session))
        current = session.state.cards[body.object_id]
        data = engine._effective_card_data(current)
        _, subtypes, _ = engine._type_parts(data["type_line"])
        self.assertEqual({"dragon"}, subtypes)
        self.assertEqual({"B"}, set(data["colors"]))
        self.assertEqual(("4", "2"), (str(data["power"]), str(data["toughness"])))
        self.assertTrue({"flying", "deathtouch"}.issubset(kw.casefold() for kw in data["keywords"]))
        self.assertEqual(("A",), active_goading_players(engine, current))
        self.replay(session, load=True)


class FixedGoadInstructionRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition,DeckEntry
        cls.temporary=tempfile.TemporaryDirectory();root=Path(__file__).parents[1]
        path=Path(cls.temporary.name)/'fixed-goad.sqlite3'
        build_fixture_database([root/'tests/fixtures/bound-effect-program-cards.json',
            root/'tests/fixtures/fixed-goad-instruction-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Generic Goad Deck',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):cls.db.close();cls.temporary.cleanup()

    from test_bound_effect_programs import BoundEffectProgramRuntimeTests as _Actions
    add=_Actions.add
    ready=_Actions.ready
    checkpoint=_Actions.checkpoint
    resolve=_Actions.resolve
    replay=_Actions.replay

    def session(self,seed):
        from quorune.semantics import SemanticRegistry
        session=self._Actions.session(self,seed);engine=session.engine
        engine.semantics=SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(self.db,engine.semantics,tuple(self.db.iter_cards()),trust_level='provisional',
            capability_registry=self.registry,capability_profile='commander_review',promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,promote_exact_effect_programs=True,promote_exact_capability_declarations=True)
        return session

    def test_original_disrupt_decorum_goads_only_resolving_opponent_set_and_replays(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        session=self.session(388001);engine=session.engine
        spell=self.add(engine,'Disrupt Decorum',zone='hand')
        own=self.add(engine,'Generic Bound Body',ref='own-ungoaded')
        targets=[self.add(engine,'Generic Bound Body',seat=seat,ref='goad-'+seat) for seat in 'BCD']
        phased=self.add(engine,'Generic Bound Body',seat='B',ref='phased-ungoaded');phased.phased_out=True
        action=self.ready(session,spell,{'R':2,'C':2})
        program=compile_best_available_card_program(self.db,self.db.lookup('Disrupt Decorum'),semantic_registry=engine.semantics,
            capability_registry=self.registry,capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')['strict_capability_ready'])
        self.checkpoint(session);before=authoritative_state_hash(session.state)
        rejected=session.act('pilot:B',{'action_id':action['id'],'pay':'auto'})
        self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(session.state))
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual([],engine.state.cards[own.object_id].goaded_by)
        self.assertEqual([],engine.state.cards[phased.object_id].goaded_by)
        for card in targets:self.assertEqual(['A'],[d.player for d in engine.state.cards[card.object_id].goaded_by])
        self.replay(session)
        late=self.add(engine,'Generic Bound Body',seat='B',ref='late-ungoaded')
        self.assertEqual([],late.goaded_by)
        # Requirements use the current B controller but retain A as goader.
        attacker=engine.state.cards[targets[0].object_id];attacker.acquired_control_turn_count=-1
        engine.permissions.invalidate_current();engine.state.pending_decision=None
        engine.state.active_player='B';engine.state.started=True
        engine.state.phase='combat';engine.state.step='declare_attackers';engine.state.phase_index=5
        engine.state.combat=CombatState();engine._issue_attackers()
        self.checkpoint(session);before=authoritative_state_hash(session.state)
        rejected=session.act('pilot:B',{'action_id':'attack','attackers':{attacker.ref:'A'}})
        self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(session.state))
        accepted=session.act('pilot:B',{'action_id':'attack','attackers':{attacker.ref:'C'}})
        self.assertTrue(accepted.ok,accepted.summary);self.replay(session)

    def test_original_geode_rager_landfall_goads_chosen_player_set_with_source_independent_duration(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        session=self.session(388002);engine=session.engine
        source=self.add(engine,'Geode Rager')
        land=self.add(engine,'Generic Bound Plains',zone='hand',ref='rager-land')
        b=self.add(engine,'Generic Bound Body',seat='B',ref='rager-b-target')
        c=self.add(engine,'Generic Bound Body',seat='C',ref='rager-c-untargeted')
        engine.permissions.invalidate_current();engine.state.pending_decision=None
        engine.state.active_player='A';engine.state.started=True
        engine.state.phase='precombat_main';engine.state.step='main'
        engine._grant_priority('A');engine.pump()
        program=compile_best_available_card_program(self.db,self.db.lookup('Geode Rager'),semantic_registry=engine.semantics,
            capability_registry=self.registry,capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')['strict_capability_ready'])
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        play=next(row for row in actions if row.get('card')==land.ref and row.get('action')=='play_land')
        self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':play['id']})
        self.assertTrue(accepted.ok,accepted.summary)
        decision=self.resolve(session)
        self.assertEqual('semantic.target',decision.kind)
        accepted=session.act('pilot:A',{'action_id':'choose','targets':['B']})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual(['A'],[v.player for v in engine.state.cards[b.object_id].goaded_by])
        self.assertEqual([],engine.state.cards[c.object_id].goaded_by)
        self.replay(session)
        engine.move_card(source.object_id,'graveyard',reason='fixture Goad source departure')
        self.assertEqual(['A'],[v.player for v in engine._active_goad_designations(engine.state.cards[b.object_id])])
        engine.move_card(b.object_id,'exile',reason='fixture Goad incarnation departure')
        engine.move_card(b.object_id,'battlefield',controller='B',reason='fixture new Goad incarnation')
        self.assertEqual([],engine.state.cards[b.object_id].goaded_by)

    def test_goad_query_rejects_unrepresented_runtime_fields(self):
        from quorune.goad_instruction import validate_fixed_goad
        from quorune.compiler.goad_templates import fixed_goad_effect_template
        malformed=fixed_goad_effect_template("Goad all creatures you don't control.")[1][0]
        for bad in ({**malformed,'reason':'client supplied'},
                    {**malformed,'predicate':{**malformed['predicate'],'include_phased_out':True}}):
            with self.assertRaises(ValueError):validate_fixed_goad(bad)

    def test_original_optional_goad_decline_and_target_reentry_preserve_no_designation(self):
        for seed,leave in ((388003,False),(388004,True)):
            session=self.session(seed);engine=session.engine
            source=self.add(engine,'Jeering Homunculus',zone='hand')
            target=self.add(engine,'Generic Bound Body',seat='B')
            action=self.ready(session,source,{'U':1,'C':1});self.checkpoint(session)
            accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
            self.assertTrue(accepted.ok,accepted.summary);decision=self.resolve(session)
            self.assertEqual('semantic.target',decision.kind)
            accepted=session.act('pilot:A',{'action_id':'choose','targets':[target.ref]})
            self.assertTrue(accepted.ok,accepted.summary)
            if leave:
                engine.move_card(target.object_id,'exile',reason='fixture selected target departure')
                engine.move_card(target.object_id,'battlefield',controller='B',reason='fixture distinct return')
                self.checkpoint(session);self.resolve(session)
                self.assertEqual([],engine.state.cards[target.object_id].goaded_by)
            else:
                decision=self.resolve(session)
                self.assertEqual('semantic.choice',decision.kind)
                resumed=self.replay(session,load=True)
                accepted=resumed.act('pilot:A',{'action_id':'choose','choice':'decline'})
                self.assertTrue(accepted.ok,accepted.summary)
                self.assertEqual([],resumed.state.cards[target.object_id].goaded_by)
                self.replay(resumed)


class GoadDepartedTurnTests(InheritedNativeFixture, unittest.TestCase):
    until = history.QualifiedPublicHistoryNativeTests.until

    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.temporary = tempfile.TemporaryDirectory()
        fixtures = Path(__file__).parents[1] / "tests" / "fixtures"
        path = Path(cls.temporary.name) / "goad-departed-turn.sqlite3"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "fixed-goad-instruction-cards.json",
            fixtures / "fixed-extra-turn-cards.json", fixtures / "scheduled-turn-skip-cards.json",
            fixtures / "next-turn-duration-cards.json",
            fixtures / "activated-self-transform-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Goad departure", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                                      DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_resolved_goad_lasts_through_other_regular_turns_only(self):
        # CR 701.15a. A's sorcery must last past cleanup and B's attack,
        # through unrelated turns, until A's own next turn actually begins.
        session = self.session(7011590)
        spell = self.add(session.engine, "Disrupt Decorum", zone="hand")
        body = self.add(session.engine, "Generic Bound Body", seat="B", ref="regular-body")
        body.acquired_control_turn_count = -1
        self.assert_closed(session, spell)
        self.prepare(session, mana={"R": 2, "C": 2})
        self.checkpoint(session)
        start = session.state.players["A"].turns_begun
        self.cast(session, "A", spell)
        self.resolve_top(session)
        self.assertEqual("graveyard", session.state.cards[spell.object_id].zone)
        self.until(session, lambda game: game.state.active_player == "B"
                   and game.state.pending_decision is not None
                   and game.state.pending_decision.kind == "combat.attackers")
        session = self.replay(session, load=True)
        self.assertFalse(session.state.current_turn.extra)
        current = session.state.cards[body.object_id]
        self.assertEqual(("A",), active_goading_players(session.engine, current))
        self.assertEqual(start + 1, current.goaded_by[0].expires_at_turns_begun)
        before = authoritative_state_hash(session.state)
        rejected = session.act("pilot:B", {"a": "attack", "atk": {body.ref: "A"}})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act("pilot:B", {"a": "attack", "atk": {body.ref: "C"}})
        self.assertTrue(accepted.ok, accepted.summary)

        for seat in ("C", "D"):
            self.until(session, lambda game: game.state.active_player == seat)
            self.assertEqual(start, session.state.players["A"].turns_begun)
            current = session.state.cards[body.object_id]
            self.assertEqual(("A",), active_goading_players(session.engine, current))
            self.assertFalse(any(event.code == "permanent.goad.expire"
                                 for event in session.state.events))
        self.until(session, lambda game: game.state.active_player == "A")
        self.assertFalse(session.state.current_turn.extra)
        self.assertEqual(start + 1, session.state.players["A"].turns_begun)
        self.assertFalse(session.state.cards[body.object_id].goaded_by)
        restored = self.replay(session, load=True)
        expiry, = [event for event in restored.state.events if event.code == "permanent.goad.expire"]
        self.assertEqual("A", expiry.actor)
        self.assertEqual([body.ref], list(expiry.details["objects"]))
        self.assertEqual(start + 1, expiry.details["turns_begun"])
        self.assertFalse(restored.state.cards[body.object_id].goaded_by)

    def test_actual_taunt_keeps_block_snapshot_across_control_and_zone_changes(self):
        session = self.session(1937001)
        engine = session.engine
        spell = self.add(engine, "Taunt from the Rampart", zone="hand")
        theft = self.add(engine, "Act of Treason", zone="hand")
        blink = self.add(engine, "Ephemerate", seat="B", zone="hand")
        late = self.add(engine, "Ambush Viper", seat="B", zone="hand")
        attacker = self.add(engine, "Generic Bound Body", ref="taunt-owned")
        attacker.acquired_control_turn_count = -1
        stolen, reentered, stable = (
            self.add(engine, "Generic Bound Body", seat="B", ref=ref)
            for ref in ("taunt-stolen", "taunt-blink", "taunt-stable")
        )
        other = self.add(engine, "Generic Bound Body", seat="C", ref="taunt-other")
        phased = self.add(engine, "Generic Bound Body", seat="D", ref="taunt-phased")
        phased.phased_out = True
        self.capabilities = self.registry
        goad_prohibition = GoadRuleTests.add_typed_goad_prohibition(self, session, seat="D")
        protected = self.add(engine, "Generic Bound Body", seat="D", ref="taunt-goad-protected")
        for original in (spell, theft, blink, late):
            self.assert_closed(session, original)
        self.prepare(session, mana={"C": 5, "R": 2, "W": 1})
        session.state.players["B"].mana_pool.update({"W": 1, "G": 1, "C": 1})
        self.checkpoint(session)
        self.cast(session, "A", spell)
        self.resolve_top(session)
        rule, = session.state.continuous_effects
        self.assertEqual((spell.object_id, "A"), (rule.source_id, rule.expires_on_next_turn_of))
        self.assertEqual("until_next_turn", rule.duration.value)
        identities = {card.logical_object_id for card in (stolen, reentered, stable, other, goad_prohibition, protected)}
        self.assertEqual(identities, {identity.logical_object_id for identity in rule.locked_objects})
        for card in (stolen, reentered, stable, other):
            self.assertEqual(["A"], [entry.player for entry in card.goaded_by])
        self.assertFalse(attacker.goaded_by)
        self.assertFalse(phased.goaded_by)
        self.assertFalse(goad_prohibition.goaded_by)
        self.assertFalse(protected.goaded_by)
        session = self.replay(session, load=True)
        self.cast(session, "A", theft, [stolen.ref])
        self.resolve_top(session)
        self.cast(session, "B", blink, [reentered.ref])
        self.resolve_top(session)
        self.cast(session, "B", late)
        self.resolve_top(session)
        current_stolen = session.state.cards[stolen.object_id]
        current_return = session.state.cards[reentered.object_id]
        self.assertEqual(("A", stolen.logical_object_id), (current_stolen.controller, current_stolen.logical_object_id))
        self.assertEqual(["A"], [entry.player for entry in current_stolen.goaded_by])
        self.assertNotEqual(reentered.logical_object_id, current_return.logical_object_id)
        self.assertFalse(current_return.goaded_by)
        self.assertFalse(session.state.cards[late.object_id].goaded_by)
        from quorune.rules.temporary_declaration_restrictions import current_declaration_restrictions

        prohibited = {row.source.ref for row in current_declaration_restrictions(session.engine)
                      if row.template.template_id == "intrinsic-block-prohibition-v1"}
        self.assertEqual({card.ref for card in (stolen, stable, other, goad_prohibition, protected)}, prohibited)
        self.attack(session, [(attacker, "B"), (stolen, "B")])
        self.until(session, lambda game: game.state.pending_decision is not None
                   and game.state.pending_decision.kind == "combat.blockers")
        before = authoritative_state_hash(session.state)
        rejected = session.act("pilot:B", {"action_id": "block", "blocks": {stable.ref: attacker.ref}})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act("pilot:B", {"action_id": "block", "blocks": {
            reentered.ref: attacker.ref, late.ref: stolen.ref,
        }})
        self.assertTrue(accepted.ok, accepted.summary)
        self.replay(session, load=True)

    def test_actual_taunt_attack_and_block_rules_expire_on_owners_next_turn(self):
        session = self.session(1937002)
        engine = session.engine
        spell = self.add(engine, "Taunt from the Rampart", zone="hand")
        warps = [self.add(engine, "Time Warp", zone="hand", ref=f"taunt-warp-{i}") for i in range(2)]
        attacker = self.add(engine, "Generic Bound Body", seat="B", ref="taunt-b-attacker")
        blocker = self.add(engine, "Generic Bound Body", seat="C", ref="taunt-c-blocker")
        attacker.acquired_control_turn_count = -1
        self.assert_closed(session, spell)
        self.assert_closed(session, warps[0])
        self.prepare(session, mana={"C": 9, "R": 1, "W": 1, "U": 4})
        self.checkpoint(session)
        self.cast(session, "A", spell)
        self.resolve_top(session)
        for warp, seat in zip(warps, ("A", "B"), strict=True):
            self.cast(session, "A", warp, [seat])
            self.resolve_top(session)
        self.until(session, lambda game: game.state.active_player == "B"
                   and game.state.pending_decision is not None
                   and game.state.pending_decision.kind == "combat.attackers")
        self.assertTrue(session.state.current_turn.extra)
        session = self.replay(session, load=True)
        # CR 701.15a. B's intervening extra turn must retain A's
        # designation even after the spell has left the stack and reload.
        for card in (attacker, blocker):
            current = session.state.cards[card.object_id]
            self.assertEqual(("A",), active_goading_players(session.engine, current))
            self.assertEqual(
                session.state.players["A"].turns_begun + 1,
                current.goaded_by[0].expires_at_turns_begun,
            )
        before = authoritative_state_hash(session.state)
        for attackers in ({}, {attacker.ref: "A"}):
            result = session.act("pilot:B", {"action_id": "attack", "attackers": attackers})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        starting_life = session.state.players["C"].life
        attacker_power = session.engine._numeric_stat(attacker.object_id, "power")
        result = session.act("pilot:B", {"action_id": "attack", "attackers": {attacker.ref: "C"}})
        self.assertTrue(result.ok, result.summary)
        self.until(session, lambda game: game.state.phase == "postcombat_main"
                   or game.state.pending_decision is not None and game.state.pending_decision.kind == "combat.blockers")
        self.assertEqual("postcombat_main", session.state.phase, "C has no legal blocker and receives no declaration")
        self.assertEqual(starting_life - attacker_power, session.state.players["C"].life)
        self.until(session, lambda game: game.state.active_player == "A")
        self.assertTrue(session.state.current_turn.extra)
        self.assertFalse(session.state.continuous_effects)
        for card in (attacker, blocker):
            self.assertFalse(session.state.cards[card.object_id].goaded_by)
        session = self.replay(session, load=True)
        for card in (attacker, blocker):
            current = session.state.cards[card.object_id]
            self.assertEqual((), active_goading_players(session.engine, current))
            self.assertFalse(current.goaded_by)

    def test_actual_goad_expires_before_survivors_extra_turn_after_departure(self):
        # CR 500.7, 701.15a, and 800.4m. The Strixhaven notes for Sly
        # Instigator confirm the deadline after the goading player leaves.
        session = self.session(800461115)
        goad = self.add(session.engine, "Disrupt Decorum", zone="hand")
        warp_c = self.add(session.engine, "Time Warp", zone="hand", ref="next-c")
        warp_a = self.add(session.engine, "Time Warp", zone="hand", ref="next-a")
        body = self.add(session.engine, "Generic Bound Body", seat="C", ref="goaded-c")
        body.acquired_control_turn_count = -1
        for original in (goad, warp_c):
            self.assert_closed(session, original)
        self.prepare(session, mana={"C": 8, "U": 4, "R": 2})
        self.checkpoint(session)
        self.cast(session, "A", goad)
        self.resolve_top(session)
        for spell, target in ((warp_c, "C"), (warp_a, "A")):
            self.cast_for(session, "A", spell, [target])
            self.resolve_top(session)
        self.assertEqual(["A", "C"], [entry.player for entry in session.state.extra_turns])
        self.priority(session, "A")
        result = session.act("pilot:A", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("A", session.state.active_player)
        self.assertEqual(["A"], [entry.player for entry in session.state.cards[body.object_id].goaded_by])
        packet = session.packet("pilot:C", full=True)
        self.assertEqual(["C"], packet["state"]["turn"]["extra_q"])
        session = self.replay(session, load=True)

        self.until(session, lambda game: game.state.active_player == "C"
                   and game.state.pending_decision.kind == "combat.attackers")
        self.assertTrue(session.state.current_turn.extra)
        command = {"action_id": "attack", "attackers": {}}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:C", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual([], session.state.cards[body.object_id].goaded_by)
        self.replay(session, load=True)

    def test_actual_sly_instigator_waits_past_a_skipped_departed_extra_turn(self):
        # CR 500.7, 614.10a, 701.15a and 800.4m. C's extra turn lies
        # between A's two slots. Meditate skips the newer of A's slots.
        session = self.session(800461116)
        sly = self.add(session.engine, "Sly Instigator")
        sly.acquired_control_turn_count = -1
        meditate = self.add(session.engine, "Meditate", zone="hand")
        warps = [self.add(session.engine, "Time Warp", zone="hand", ref=f"warp-{index}")
                 for index in range(3)]
        body = self.add(session.engine, "Generic Bound Body", seat="C", ref="goaded-c")
        body.acquired_control_turn_count = -1
        for original in (sly, meditate, warps[0]):
            self.assert_closed(session, original)
        self.prepare(session, mana={"C": 11, "U": 8})
        self.checkpoint(session)
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"].startswith(f"activate:{sly.ref}:"))
        result = session.act("pilot:A", {"action_id": action["id"], "targets": [body.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(session)
        self.cast_for(session, "A", meditate)
        self.resolve_top(session)
        for spell, target in zip(warps, "ACA"):
            self.cast_for(session, "A", spell, [target])
            self.resolve_top(session)
        self.assertEqual(["A", "C", "A"], [entry.player for entry in session.state.extra_turns])
        self.priority(session, "A")
        result = session.act("pilot:A", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(["C"], session.packet("pilot:C", full=True)["state"]["turn"]["extra_q"])
        session = self.replay(session, load=True)

        self.until(session, lambda game: game.state.active_player == "C"
                   and game.state.pending_decision.kind == "combat.attackers")
        self.assertTrue(session.state.current_turn.extra)
        self.assertEqual([], session.state.scheduled_turn_skips)
        self.assertEqual(["A"], [entry.player for entry in session.state.cards[body.object_id].goaded_by])
        rule, = session.state.continuous_effects
        self.assertEqual("A", rule.expires_on_next_turn_of)
        self.assertEqual(body.object_id, rule.locked_objects[0].object_id)
        before = authoritative_state_hash(session.state)
        result = session.act("pilot:C", {"action_id": "attack", "attackers": {}})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:C", {"action_id": "attack", "attackers": {body.ref: "D"}})
        self.assertTrue(result.ok, result.summary)

        self.until(session, lambda game: game.state.active_player == "B")
        self.assertFalse(session.state.current_turn.extra)
        self.assertEqual([], session.state.extra_turns)
        self.assertEqual([], session.state.cards[body.object_id].goaded_by)
        self.assertEqual([], session.state.continuous_effects)
        self.replay(session, load=True)


class GoadRuleTests(unittest.TestCase):
    def test_fixed_goad_shapes_and_precise_dependency_fail_closed(self):
        from quorune.compiler.goad_templates import fixed_goad_effect_template,GOAD_CAPABILITY
        from quorune.rules.goad_capability_shapes import fixed_goad_node_capabilities
        from quorune.rules.capabilities import CapabilityRegistry
        compiled=fixed_goad_effect_template("Goad all creatures you don't control.")
        self.assertEqual((GOAD_CAPABILITY,),fixed_goad_node_capabilities(effects=compiled[1],
            target_schema=None,mechanic_ids=compiled[3]))
        effect=compiled[1][0]
        for bad in ({**effect,'extra':True},{**effect,'schema_version':True},
                    {**effect,'predicate':{**effect['predicate'],'zones':['hand']}}):
            self.assertEqual((),fixed_goad_node_capabilities(effects=(bad,),target_schema=None,mechanic_ids=compiled[3]))
        card=replace(self.db.lookup('Island'),oracle_id='fixture:goad-mutation',name='Generic Goad',
            type_line='Sorcery',oracle_text="Goad all creatures you don't control.")
        raw=read_capability_registry_document(Path(__file__).parents[1]/'quorune/rules/capability-registry.json')
        for row in raw['capabilities']:
            if row['id']==GOAD_CAPABILITY:row['status']='blocked';row['blockers']=['fixture dependency withdrawal']
        self.assertNotEqual('exact',compile_oracle_card(card,capability_registry=CapabilityRegistry(raw),capability_profile='commander_review').status)
        with mock.patch('quorune.compiler.resolution_effect_templates.fixed_goad_effect_template',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(card,capability_registry=self.capabilities,capability_profile='commander_review').status)
    def test_fixed_goad_compiler_preserves_closed_target_and_public_set_queries(self):
        from quorune.compiler.goad_templates import fixed_goad_effect_template
        for text in ('Goad target creature you control.','Goad target tapped creature.',
                     "Goad all creatures you don't control.",'Goad all creatures.','Goad each creature target player controls.'):
            compiled=fixed_goad_effect_template(text)
            self.assertIsNotNone(compiled,text)
            self.assertEqual(2,compiled[1][0]['schema_version'])
        for text in ('Goad target permanent.','Goad each creature that had counters put on it this way.',
                     'Goad target creature until end of turn.','Goad target creature, then draw a card.'):
            self.assertIsNone(fixed_goad_effect_template(text),text)
        card=replace(self.db.lookup('Island'),oracle_id='fixture:goad-compiler',name='Generic Goad',
                     type_line='Sorcery',oracle_text="Goad all creatures you don't control.")
        ir=compile_oracle_card(card,capability_registry=self.capabilities,capability_profile='commander_review')
        self.assertEqual('exact',ir.status,ir.to_dict())
        for text in ('Put a +1/+1 counter on target creature and goad it.',
                     'Tap target creature and goad it.'):
            combined=compile_oracle_card(replace(card,oracle_text=text),capability_registry=self.capabilities,
                capability_profile='commander_review')
            self.assertEqual('exact',combined.status,combined.to_dict())
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.capabilities = load_default_capability_registry()
        cls._prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        cls._prepared_rules_by_players.clear()
        cls.db.close()

    def make_combat_session(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
            prepared_rules_by_players=self._prepared_rules_by_players,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def attacker(
        engine,
        name: str = "Goaded Attacker",
        *,
        controller: str = "A",
    ):
        ref = engine.create_token(
            controller,
            name=name,
            characteristics={
                "type_line": "Token Creature — Test",
                "power": "2",
                "toughness": "2",
            },
            temporary_keywords=["Haste"],
        )[0]
        return engine._resolve_object(
            controller,
            ref,
            zones={"battlefield"},
        )

    def add_typed_goad_prohibition(self, session, *, seat: str = "A"):
        engine = session.engine
        record = self.db.lookup("The Kami Knight")
        source = CardInstance(
            object_id=f"fixture:typed-goad-prohibition:{seat}",
            ref=f"{seat}-typed-goad-prohibition",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone="battlefield",
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[source.object_id] = source
        engine.state.players[seat].zones["battlefield"].append(source.object_id)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            trust_level="provisional",
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_capability_declarations=True,
        )
        return source

    def test_contract_traces_every_goad_rule(self):
        root = Path(__file__).resolve().parents[1]
        contract = json.loads(
            (root / "mechanics" / "contracts" / "goad.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(
            {"701.15", "701.15a", "701.15b", "701.15c", "701.15d"},
            set(contract["rule_references"]),
        )

    def test_single_goad_requires_another_player_when_available_and_replays(self):
        session = self.make_combat_session(7011501)
        engine = session.engine
        attacker = self.attacker(engine)
        engine.apply_effect(
            {"op": "goad", "card": attacker.ref},
            actor="B",
        )
        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)

        constraints = engine.state.pending_decision.payload_by_actor["A"][
            "declaration_constraints"
        ]
        self.assertEqual(2, constraints["maximum_requirements"])
        other = next(
            requirement
            for requirement in constraints["requirements"]
            if requirement["kind"] == "choose_option_in"
        )
        self.assertEqual(["C", "D"], other["options"])
        self.assertEqual(
            ["B"],
            StateProjector(self.db, engine.state)._obj(
                attacker,
                "pilot:A",
            )["goad"],
        )

        before = authoritative_state_hash(session.state)
        rejected = session.act(
            "pilot:A",
            {"a": "attack", "atk": {attacker.ref: "B"}},
        )
        self.assertFalse(rejected.ok)
        self.assertIn("possible 2 requirements", rejected.summary)
        self.assertEqual(before, authoritative_state_hash(session.state))

        accepted = session.act(
            "pilot:A",
            {"a": "attack", "atk": {attacker.ref: "C"}},
        )
        self.assertTrue(accepted.ok, accepted.summary)
        self.assert_single_attack_replays(session)

    def assert_single_attack_replays(self, session):
        # Rejected declarations must not enter the command journal.
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "goaded-attack"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(1, replay["commands"])

    def test_goad_survives_ability_loss_and_does_not_copy(self):
        from quorune.continuous_effect_state import (
            ResolutionEffectSource,
            create_resolution_continuous_effect,
        )
        from quorune.continuous_effects import ContinuousOperation, Layer

        session = self.make_combat_session(7011591)
        engine = session.engine
        ref, = engine.create_token(
            "A", name="Goaded Bird",
            characteristics={
                "type_line": "Token Creature — Bird", "keywords": ["Flying"],
                "power": "2", "toughness": "2",
            },
        )
        bird = engine._resolve_object("A", ref, zones={"battlefield"})
        engine.apply_effect({"op": "goad", "card": ref}, actor="B")
        self.assertIn("flying", engine._combat_keywords(bird))
        self.assertEqual(("B",), active_goading_players(engine, bird))
        create_resolution_continuous_effect(
            engine,
            source=ResolutionEffectSource("direct:" + ref),
            targets=(bird,), layer=Layer.ABILITY, sublayer="6",
            operations=(ContinuousOperation("remove_all_abilities"),),
        )
        self.assertNotIn("flying", engine._combat_keywords(bird))
        self.assertEqual(("B",), active_goading_players(engine, bird))

        # CR 701.15b. Copy the printed keyword but neither the designation
        # nor the later ability removal. Both creatures can otherwise attack.
        copy_ref, = engine.create_token("A", name="", copy_of=ref)
        token = engine._resolve_object("A", copy_ref, zones={"battlefield"})
        self.assertIn("flying", engine._combat_keywords(token))
        self.assertFalse(token.goaded_by)
        self.assertEqual((), active_goading_players(engine, token))
        for card in (bird, token):
            card.acquired_control_turn_count = -1
        problem = engine._attack_declaration_problem("A")
        self.assertIn(copy_ref, problem.domains)
        self.assertEqual(2, problem.maximum_satisfied_requirements())
        self.assertEqual((), problem.satisfied_requirement_ids({copy_ref: "C"}))
        self.assertEqual(1, len(problem.satisfied_requirement_ids({ref: "B"})))
        self.assertEqual(2, len(problem.satisfied_requirement_ids({ref: "C"})))
        for card in (bird, token):
            direct = typed_attacker_requirements(
                engine, card, active_seats=engine.active_seats, error_type=GameRuleError,
            )
            self.assertEqual(
                [row for row in problem.requirements if row.variable == card.ref], direct,
            )

        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        private = session.state.cards[session.state.players["D"].zones["hand"][0]]
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            packet = session.packet(viewer, full=True)
            self.assertNotIn(private.ref, json.dumps(packet))
            visible = {obj["id"]: obj for obj in packet["state"]["players"]["A"]["bf"]}
            self.assertEqual(["B"], visible[ref]["goad"])
            self.assertNotIn("goad", visible[copy_ref])
        public_before = session.packet("spectator", full=True)["state"]["players"]["A"]["bf"]
        before = authoritative_state_hash(session.state)
        for declaration in ({copy_ref: "C"}, {ref: "B", copy_ref: "C"}):
            rejected = session.act("pilot:A", {"a": "attack", "atk": declaration})
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
            public = session.packet("spectator", full=True)
            self.assertEqual(public_before, public["state"]["players"]["A"]["bf"])
            self.assertNotIn(private.ref, json.dumps(public))
        accepted = session.act("pilot:A", {"a": "attack", "atk": {ref: "C"}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assert_single_attack_replays(session)

    def test_goad_prefers_free_third_player_without_compelling_tax(self):
        from test_combat_declaration_costs import CombatDeclarationCostTests as Costs

        # C is the only non-goader in the three-seat case and is taxed.
        # Adding D makes the second requirement freely satisfiable.
        for players, defender, maximum in ((3, "B", 1), (3, "C", 1), (4, "D", 2)):
            with self.subTest(players=players, defender=defender):
                session = self.make_combat_session(7011592 + players, players=players)
                engine = session.engine
                attacker = self.attacker(engine)
                Costs.prison(engine, "C", "Third player tax", cost="{1}")
                land = Costs.colorless_land(engine, "A", "Available payment")
                engine.apply_effect({"op": "goad", "card": attacker.ref}, actor="B")
                problem = engine._attack_declaration_problem("A")
                self.assertIn((attacker.ref, "C"), problem.costed_options)
                self.assertEqual(maximum, problem.maximum_satisfied_requirements())
                self.assertEqual(2, problem.maximum_satisfied_requirements(
                    enabled_costed_options={(attacker.ref, "C")},
                ))
                engine._issue_attackers()
                session.initial_checkpoint = checkpoint_envelope(session.state)
                payload = session.state.pending_decision.payload_by_actor["A"]
                cost, = payload["declaration_costs"]
                self.assertEqual((attacker.ref, "C"), (cost["variable"], cost["option"]))
                self.assertEqual({"GENERIC": 1}, cost["mana"])
                self.assertEqual(maximum, payload["declaration_constraints"]["maximum_requirements"])
                before = authoritative_state_hash(session.state)
                invalid = [{}]
                if players == 4:
                    invalid.append({attacker.ref: "B"})
                for declaration in invalid:
                    rejected = session.act("pilot:A", {"a": "attack", "atk": declaration})
                    self.assertFalse(rejected.ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                accepted = session.act("pilot:A", {
                    "a": "attack", "atk": {attacker.ref: defender}, "pay": "auto",
                })
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual(defender == "C", session.state.cards[land.object_id].tapped)
                self.assertTrue(session.state.cards[attacker.object_id].tapped)
                if defender == "C":
                    event, = [row for row in session.state.events if row.code == "combat.attack"]
                    self.assertEqual({"GENERIC": 1}, event.details["requirements"])
                    self.assertEqual(1, sum(event.details["payment"].values()))
                self.assert_single_attack_replays(session)

    def test_goad_in_duel_still_requires_attacking_the_goader(self):
        session = self.make_combat_session(7011502, players=2)
        engine = session.engine
        attacker = self.attacker(engine)
        engine.apply_effect(
            {"op": "goad", "card": attacker.ref},
            actor="B",
        )
        problem = engine._attack_declaration_problem("A")

        self.assertEqual(1, problem.maximum_satisfied_requirements())
        engine._issue_attackers()
        result = session.act(
            "pilot:A",
            {"a": "attack", "atk": {attacker.ref: "B"}},
        )
        self.assertTrue(result.ok, result.summary)

    def test_multiple_goaders_create_independent_maximized_requirements(self):
        session = self.make_combat_session(7011503)
        engine = session.engine
        attacker = self.attacker(engine)
        for player in ("B", "C"):
            engine.apply_effect(
                {"op": "goad", "card": attacker.ref},
                actor=player,
            )
        engine._issue_attackers()

        constraints = engine.state.pending_decision.payload_by_actor["A"][
            "declaration_constraints"
        ]
        self.assertEqual(4, constraints["maximum_requirements"])
        rejected = session.act(
            "pilot:A",
            {"a": "attack", "atk": {attacker.ref: "B"}},
        )
        self.assertFalse(rejected.ok)
        accepted = session.act(
            "pilot:A",
            {"a": "attack", "atk": {attacker.ref: "D"}},
        )
        self.assertTrue(accepted.ok, accepted.summary)

    def test_goaded_by_every_opponent_accepts_any_maximal_attack(self):
        session = self.make_combat_session(7011504)
        engine = session.engine
        attacker = self.attacker(engine)
        for player in ("B", "C", "D"):
            engine.apply_effect(
                {"op": "goad", "card": attacker.ref},
                actor=player,
            )
        problem = engine._attack_declaration_problem("A")

        self.assertEqual(5, problem.maximum_satisfied_requirements())
        for defender in ("B", "C", "D"):
            self.assertTrue(
                problem.evaluate({attacker.ref: defender}).legal,
                defender,
            )

    def test_same_player_goad_is_redundant_and_expires_on_their_next_turn(self):
        session = self.make_combat_session(7011505)
        engine = session.engine
        attacker = self.attacker(engine)
        public_epoch = engine._yield_change_epoch("public")
        for _ in range(2):
            engine.apply_effect(
                {"op": "goad", "card": attacker.ref},
                actor="B",
            )

        self.assertEqual(1, len(attacker.goaded_by))
        self.assertEqual(
            public_epoch + 1,
            engine._yield_change_epoch("public"),
        )
        self.assertEqual(2, engine._attack_declaration_problem("A").maximum_satisfied_requirements())
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine._begin_turn(
            TurnEntry(
                turn_id="goad-expiration-turn",
                player="B",
                extra=True,
                created_sequence=engine.state.turn_sequence,
            )
        )

        self.assertEqual([], attacker.goaded_by)
        self.assertEqual(
            public_epoch + 2,
            engine._yield_change_epoch("public"),
        )
        self.assertTrue(
            any(
                event.code == "permanent.goad.expire"
                for event in engine.state.events
            )
        )

    def test_departed_goad_waits_through_earlier_extra_turns_and_keeps_other_goader(self):
        for has_extra in (False, True):
            with self.subTest(departed_extra=has_extra):
                engine = self.make_combat_session(7011580 + int(has_extra)).engine
                creature = self.attacker(engine, controller="C")
                for seat in "BA":
                    engine.apply_effect({"op": "goad", "card": creature.ref}, actor=seat)
                if has_extra:
                    engine.schedule_extra_turn("B")
                engine.schedule_extra_turn("D")
                engine._eliminate_players(("B",), reason="goad turn-boundary witness")
                self.assertEqual(["B", "A"], [entry.player for entry in creature.goaded_by])
                sequence = engine.state.turn_sequence
                departed_turns = engine.state.players["B"].turns_begun
                with mock.patch.object(engine.turn_steps, "enter_step"):
                    engine._begin_turn(engine._select_next_turn())
                    self.assertEqual(("D", True), (engine.state.active_player, engine.state.current_turn.extra))
                    self.assertEqual(["B", "A"], [entry.player for entry in creature.goaded_by])
                    # A departed cause survives until its own boundary. B
                    # remains a goader but cannot be an attack destination.
                    projected = typed_attacker_requirements(
                        engine, creature, active_seats=engine.active_seats, error_type=GameRuleError,
                    )
                    self.assertEqual(4, len(projected))
                    self.assertEqual(
                        {f"attack:{creature.ref}:goad:B:other": {"A", "D"},
                         f"attack:{creature.ref}:goad:A:other": {"D"}},
                        {row.requirement_id: set(row.options) for row in projected
                         if row.kind == "choose_option_in"},
                    )
                    following = engine._select_next_turn()
                    self.assertEqual(("C", False), (following.player, following.extra))
                    before_normal_begin = ["A"] if has_extra else ["B", "A"]
                    self.assertEqual(before_normal_begin, [entry.player for entry in creature.goaded_by])
                    engine._begin_turn(following)
                self.assertEqual(["A"], [entry.player for entry in creature.goaded_by])
                remaining = typed_attacker_requirements(
                    engine, creature, active_seats=engine.active_seats, error_type=GameRuleError,
                )
                self.assertEqual(
                    [row for row in projected if ":goad:A:" in row.requirement_id],
                    remaining,
                )
                self.assertEqual(sequence + 2, engine.state.turn_sequence)
                self.assertEqual(departed_turns, engine.state.players["B"].turns_begun)
                expiry, = (event for event in engine.state.events if event.code == "permanent.goad.expire")
                self.assertIs(expiry.details["departed_turn"], True)
                self.assertEqual("D", expiry.active_player)

    def test_departed_turn_boundary_is_bound_to_record_provenance(self):
        from quorune.model import GameState
        from quorune.record_state_provenance import format_state_versions, validate_state_versions

        key = "departed_turn_boundary_version"
        state = self.make_combat_session(7011582).state
        raw = state.to_dict()
        versions = format_state_versions(state)
        self.assertEqual(1, raw[key])
        self.assertEqual(1, versions[key])
        restored = GameState.from_dict(raw)
        validate_state_versions({"format": versions}, restored)
        self.assertEqual(raw, restored.to_dict())
        for value in (True, 0, 2, "1"):
            with self.subTest(version=value):
                with self.assertRaisesRegex(ValueError, "Unsupported departed-turn boundary version"):
                    GameState.from_dict({**raw, key: value})
                with self.assertRaisesRegex(ValueError, "Departed-turn boundary provenance"):
                    validate_state_versions({"format": {**versions, key: value}}, restored)
        del raw[key]
        historical = GameState.from_dict(raw)
        self.assertNotIn(key, historical.to_dict())
        self.assertNotIn(key, format_state_versions(historical))
        with self.assertRaisesRegex(ValueError, "Departed-turn boundary provenance"):
            validate_state_versions({"format": versions}, historical)
        del versions[key]
        validate_state_versions({"format": versions}, historical)
        with self.assertRaisesRegex(ValueError, "Departed-turn boundary provenance"):
            validate_state_versions({"format": versions}, restored)

    def test_zone_change_removes_the_noncopiable_designation(self):
        session = self.make_combat_session(7011506)
        engine = session.engine
        attacker = self.attacker(engine)
        engine.apply_effect(
            {"op": "goad", "card": attacker.ref},
            actor="B",
        )

        engine.move_card(attacker.object_id, "exile", reason="goad witness")

        self.assertEqual([], attacker.goaded_by)

    def test_goad_rejects_a_noncreature(self):
        session = self.make_combat_session(7011507)
        engine = session.engine
        ref = engine.create_token(
            "A",
            name="Test Rock",
            characteristics={"type_line": "Token Artifact"},
        )[0]

        with self.assertRaisesRegex(GameRuleError, "Only a creature"):
            engine.apply_effect({"op": "goad", "card": ref}, actor="B")

    def test_goad_accepts_a_permanent_that_is_both_creature_and_battle(self):
        session = self.make_combat_session(7011509)
        engine = session.engine
        ref = engine.create_token(
            "A",
            name="Animated Siege",
            battle_protector="B",
            characteristics={
                "type_line": "Token Creature Battle — Siege",
                "power": "3",
                "toughness": "3",
                "defense": "4",
            },
        )[0]

        result = engine.apply_effect(
            {"op": "goad", "card": ref},
            actor="B",
        )

        card = engine._resolve_object("A", ref, zones={"battlefield"})
        self.assertEqual(ref, result)
        self.assertEqual(["B"], [value.player for value in card.goaded_by])

    def test_closed_goad_prohibition_compiles_source_spanned_program(self):
        record = self.db.lookup("The Kami Knight")
        card_program = compile_card_program(
            self.db,
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            trust_level="trusted",
        )

        ability = next(
            ability
            for ability in card_program.abilities
            if any(
                descriptor.get("handler_id") == GOAD_PROHIBITION_HANDLER_ID
                for descriptor in ability.handlers
            )
        )
        self.assertEqual(GOAD_PROHIBITION_EVENT, ability.event)
        self.assertEqual("battlefield", ability.active_zone)
        self.assertEqual("front", ability.provenance["face_id"])
        self.assertEqual(2, ability.provenance["source_span"]["line"])
        self.assertIn(
            "combat.goad.prohibition.controller_creatures",
            ability.capability_dependencies,
        )
        descriptor = static_goad_prohibition_handler(
            "Creatures you control can't be goaded."
        )[1]
        self.assertEqual(
            "source_controller",
            descriptor["affected_controller"],
        )
        self.assertEqual("creature", descriptor["affected_card_type"])

    def test_goad_prohibition_near_miss_and_malformed_descriptor_fail_closed(
        self,
    ):
        record = self.db.lookup("The Kami Knight")
        unsupported = (
            "Creatures you control can't be goaded this turn.",
            "Other creatures you control can't be goaded.",
            "Creatures your opponents control can't be goaded.",
        )
        for text in unsupported:
            with self.subTest(text=text):
                program = compile_card_program(
                    self.db,
                    replace(record, oracle_text=text),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                    trust_level="provisional",
                )
                self.assertTrue(program.residuals)
                self.assertFalse(
                    any(
                        ability.event == GOAD_PROHIBITION_EVENT
                        for ability in program.abilities
                    )
                )

        descriptor = static_goad_prohibition_handler(
            "Creatures you control can't be goaded."
        )[1]
        malformed = (
            {**descriptor, "affected_controller": "opponent"},
            {**descriptor, "affected_card_type": "permanent"},
            {**descriptor, "unknown": True},
        )
        registry = default_goad_prohibition_registry()
        for value in malformed:
            with self.subTest(descriptor=value):
                with self.assertRaises(SemanticNodeError):
                    registry.validate(value)

    def test_goad_prohibition_compiler_mutant_is_killed(self):
        record = self.db.lookup("The Kami Knight")

        def assert_compiled() -> None:
            program = compile_card_program(
                self.db,
                record,
                capability_registry=self.capabilities,
                capability_profile="commander_review",
                trust_level="provisional",
            )
            self.assertTrue(
                any(
                    ability.event == GOAD_PROHIBITION_EVENT
                    for ability in program.abilities
                )
            )

        assert_compiled()
        with mock.patch(
            "quorune.compiler.runtime_templates."
            "static_goad_prohibition_handler",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                assert_compiled()

    def test_raw_oracle_goad_prohibition_without_typed_metadata_fails_closed(
        self,
    ):
        session = self.make_combat_session(7011508)
        engine = session.engine
        attacker = self.attacker(engine)
        engine.create_token(
            "A",
            name="Goad Ward",
            characteristics={
                "type_line": "Token Enchantment",
                "oracle_text": "Creatures you control can't be goaded.",
            },
        )

        result = engine.apply_effect(
            {"op": "goad", "card": attacker.ref},
            actor="B",
        )

        self.assertEqual(attacker.ref, result)
        self.assertEqual(["B"], [value.player for value in attacker.goaded_by])
        self.assertNotEqual("permanent.goad.prevented", engine.state.events[-1].code)

    def test_typed_goad_prohibition_is_controller_scoped_and_replays(self):
        session = self.make_combat_session(7011510)
        engine = session.engine
        self.add_typed_goad_prohibition(session)
        protected = self.attacker(engine, "Protected Attacker")

        result = engine.apply_effect(
            {"op": "goad", "card": protected.ref},
            actor="B",
        )

        self.assertEqual(protected.ref, result)
        self.assertEqual([], protected.goaded_by)
        self.assertEqual("permanent.goad.prevented", engine.state.events[-1].code)
        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()
        accepted = session.act(
            "pilot:A",
            {"a": "attack", "atk": {protected.ref: "B"}},
        )
        self.assertTrue(accepted.ok, accepted.summary)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "typed-goad-prohibition"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)

        scope_session = self.make_combat_session(7011511)
        scope_engine = scope_session.engine
        source = self.add_typed_goad_prohibition(scope_session)
        other_controller = self.attacker(
            scope_engine,
            "Other Controller",
            controller="C",
        )
        scope_engine.apply_effect(
            {"op": "goad", "card": other_controller.ref},
            actor="B",
        )
        self.assertEqual(
            ["B"],
            [value.player for value in other_controller.goaded_by],
        )

        source.phased_out = True
        unprotected = self.attacker(scope_engine, "Phased Source")
        scope_engine.apply_effect(
            {"op": "goad", "card": unprotected.ref},
            actor="B",
        )
        self.assertEqual(
            ["B"],
            [value.player for value in unprotected.goaded_by],
        )

    def test_oracle_compiler_lowers_only_anchored_target_goad_templates(self):
        # Use a card in the compact CI fixture as the immutable record shell;
        # this test replaces its Oracle text and does not depend on its rules.
        base = self.db.lookup("Arcum Dagsson")
        ordinary = replace(base, oracle_text="{2}: Goad target creature.")
        opponent = replace(
            base,
            oracle_text=(
                "{2}: Goad target creature an opponent controls."
            ),
        )

        ordinary_program = generated_programs(self.db, ordinary)[0]
        opponent_program = generated_programs(self.db, opponent)[0]
        self.assertEqual(
            [{"op": "goad", "card": "$target.0"}],
            ordinary_program.effects,
        )
        self.assertNotIn(
            "controller_relation",
            ordinary_program.target_schema,
        )
        self.assertEqual(
            "opponent",
            opponent_program.target_schema["controller_relation"],
        )
        self.assertIn("goad", opponent_program.coverage)

        mutated = replace(
            base,
            oracle_text=(
                "{2}: Goad target creature, then draw a card."
            ),
        )
        ir = compile_oracle_card(mutated)
        self.assertTrue(ir.material_residuals)
        self.assertNotEqual("exact", ir.status)


if __name__ == "__main__":
    unittest.main()


class SubtypeGoadAnthemTests(InheritedNativeFixture, unittest.TestCase):
    declaration = AttachedGoadNativeTests.declaration

    @classmethod
    def setUpClass(cls):
        from common import resolve_pinned_card_db
        from quorune.deck import DeckDefinition, DeckEntry
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Subtype anthem", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_distributed_tribbles_obey_live_anthem_and_attack_restrictions(self):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight
        from quorune.semantic_runtime.combat_metadata import active_goading_players
        name = "Koloth, Tribble Hunter"
        row, = semantic_preflight(self.db, DeckDefinition(name, [DeckEntry(name, 1, "commander")], [name]))["cards"]
        self.assertEqual(("fully_playable", "trusted", True),
                         (row["status"], row["trust_level"], row["source_hash_match"]))
        session = self.session(701150201)
        engine = session.engine
        source = self.add(engine, name, zone="hand", ref="hunter")
        hidden = self.add(engine, "Lightning Bolt", seat="D", zone="hand", ref="hunter-private")
        blocker = self.add(engine, "Memnite", seat="C", ref="ordinary-blocker")
        self.assert_closed(session, source)
        self.prepare(session, mana={"R": 4})
        self.checkpoint(session)
        self.cast(session, "A", source)
        self.assertIsNone(self.resolve(session))
        self.assertFalse(active_goading_players(engine, blocker))
        self.assertFalse(any(c.is_token for c in session.state.cards.values()))
        constraints = self.declaration(session, "combat.attackers", "B")
        tokens = [c for c in session.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.assertEqual(list("AABBCCDD"), sorted(c.controller for c in tokens))
        for token in tokens:
            data = engine._effective_card_data(token)
            self.assertIn("Tribble", data["type_line"])
            self.assertEqual(("2", "1"), (data["power"], data["toughness"]))
            self.assertEqual(["W"], data["colors"])
            self.assertEqual(("A",), active_goading_players(engine, token))
            self.assertFalse(token.goaded_by)
        self.assertNotIn(hidden.ref, json.dumps(session.packet("spectator", full=True)))
        self.assertEqual(4, constraints["maximum_requirements"])
        attacking = [c.ref for c in tokens if c.controller == "B"]
        for invalid in ({}, dict.fromkeys(attacking, "A")):
            before = authoritative_state_hash(session.state)
            self.assertFalse(session.act("pilot:B", {"action_id": "attack", "attackers": invalid}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:B", {"action_id": "attack", "attackers": dict.fromkeys(attacking, "C")})
        self.assertTrue(result.ok, result.summary)
        self.declaration(session, "combat.blockers", "C")
        forbidden = next(c.ref for c in tokens if c.controller == "C")
        self.assertFalse(session.act("pilot:C", {"action_id": "block", "blocks": {forbidden: attacking[0]}}).ok)
        self.assertTrue(session.act("pilot:C", {"action_id": "block", "blocks": {blocker.ref: attacking[0]}}).ok)
        self.replay(session)
        engine.move_card(source.object_id, "graveyard", reason="Source departure")
        for token in tokens:
            current = session.state.cards[token.object_id]
            self.assertFalse(active_goading_players(engine, current))
            self.assertEqual("1", engine._effective_card_data(current)["power"])
