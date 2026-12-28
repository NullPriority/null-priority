"""Shared fixture/actions; deliberately not a unittest TestCase."""
from quorune.rules.capabilities import read_capability_registry_document
import json,tempfile
from pathlib import Path
from common import ROOT
import test_source_attack_alone as native
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown

class InheritedNativeFixture:
    register_fixture_cards_on_add=True

    session=native.SourceAttackAloneNativeTests.session

    add=native.SourceAttackAloneNativeTests.add

    prepare=native.SourceAttackAloneNativeTests.prepare

    cast=native.SourceAttackAloneNativeTests.cast

    cast_for=native.SourceAttackAloneNativeTests.cast_for

    action=native.SourceAttackAloneNativeTests.action

    priority=native.SourceAttackAloneNativeTests.priority

    checkpoint=native.SourceAttackAloneNativeTests.checkpoint

    resolve=native.SourceAttackAloneNativeTests.resolve

    resolve_top=native.SourceAttackAloneNativeTests.resolve_top

    replay=native.SourceAttackAloneNativeTests.replay

    assert_closed=native.SourceAttackAloneNativeTests.assert_closed

    until=native.SourceAttackAloneNativeTests.until

    attack=native.SourceAttackAloneNativeTests.attack

    trigger_count=native.SourceAttackAloneNativeTests.trigger_count

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'inherited-compositions.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/inherited-rule-composition-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Inherited compositions',[DeckEntry('Isamaru, Hound of Konda',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Isamaru, Hound of Konda'])

    tearDownClass = native_database_teardown()

    def assert_review_trigger_scope(self, name, specialists):
        """Require exact review bindings and named denials after a profile change."""
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card, register_generated_programs
        from quorune.semantics import SemanticRegistry

        record = self.db.lookup(name, fuzzy=False)
        admitted = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", admitted.status, admitted.material_residuals)
        semantics = SemanticRegistry()
        register_generated_programs(
            self.db, semantics, (record,), capability_registry=self.registry,
            capability_profile="commander_review", promote_exact_trigger_programs=True,
        )
        programs = semantics.programs_for_oracle(record.oracle_id)
        for node_id, owner in specialists.items():
            program, = [p for p in programs if p.ability_id == "trigger:" + node_id]
            self.assertIn(owner, program.capability_dependencies)
            self.assertEqual("trusted", program.trust_level)
            self.assertFalse(program.requires_arbiter)
            positive = bind_semantic_program_runtime(
                program, capability_registry=self.registry, profile="commander_review",
            )
            self.assertTrue(positive["strict"], positive["blockers"])
            for profile in ("traditional", "commander_duel"):
                refused = compile_oracle_card(record, capability_registry=self.registry, capability_profile=profile)
                node, = [n for n in refused.faces[0].nodes if n.node_id == node_id]
                self.assertTrue(node.exact)
                self.assertFalse(node.lowerable)
                self.assertIn("requires_effect_lowering", node.runtime_coverage)
                self.assertNotIn(owner, node.capability_dependencies)
                closure = self.registry.closure(program.capability_dependencies, profile=profile)
                self.assertIn(f"profile:{owner}:{profile}", closure.blockers)
                self.assertFalse(closure.trusted)
                with self.assertRaisesRegex(
                    ValueError, "Trusted semantics require a trusted unblocked capability closure",
                ):
                    replace(program, capability_closure=closure.to_dict())
                stale = bind_semantic_program_runtime(
                    program, capability_registry=self.registry, profile=profile,
                )
                self.assertFalse(stale["strict"])
                self.assertIn("capability:closure_binding_mismatch", stale["blockers"])
                self.assertIn("capability:closure_untrusted", stale["blockers"])
                denied = bind_semantic_program_runtime(
                    replace(program, trust_level="provisional", requires_arbiter=True,
                            capability_closure=closure.to_dict()),
                    capability_registry=self.registry, profile=profile,
                )
                self.assertFalse(denied["strict"])
                self.assertIn("capability:closure_untrusted", denied["blockers"])
                self.assertNotIn("capability:closure_binding_mismatch", denied["blockers"])

    def assert_requires_capability(self, oracle_id, capability):
        """Check exact compilation, then remove just the named capability and recompile."""
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry

        record = self.db.by_oracle_id(oracle_id)
        exact = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", exact.status, exact.material_residuals)
        self.assertIn(capability, {key for face in exact.faces for node in face.nodes
                                   for key in node.capability_closure})
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        excluded = {capability}
        while True:
            added = {
                entry["id"]
                for entry in raw["capabilities"]
                if entry["id"] not in excluded and excluded.intersection(entry.get("dependencies", ()))
            }
            if not added:
                break
            excluded |= added
        raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] not in excluded]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(record, capability_registry=withheld, capability_profile="commander_review")
        self.assertNotEqual("exact", denied.status, (record.name, capability))
        return exact

    registry_inputs = None

    def verified_dependency_withdrawal(self):
        """Bind negative controls to the same registry and evidence as their positive."""
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        raw, declarations = self.registry_inputs or (
            read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json"),
            read_evidence_document(ROOT / "platform/capability-evidence-declarations.json"),
        )
        discovered = set(discover_tests(ROOT).values())

        def verified(data):
            return build_verified_capability_registry(
                data, declaration_source=declarations, discovered_test_ids=discovered,
            )

        current = verified(raw)
        self.assertEqual((self.registry.fingerprint, self.registry.evidence_fingerprint),
                         (current.fingerprint, current.evidence_fingerprint))

        def withdraw(capability):
            data = deepcopy(raw)
            row, = (entry for entry in data["capabilities"] if entry["id"] == capability)
            self.assertEqual("trusted", row["status"])
            row.update(status="blocked", blockers=["Single test dependency withdrawn"])
            return verified(data)

        return withdraw

    def assert_shared_capability_required(self, oracle_id, capability, *, withdraw=None):
        """Withdraw a shared capability without invalidating unrelated graph edges."""
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry

        card = self.db.by_oracle_id(oracle_id)
        def compile_with(registry):
            return compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")

        before = compile_with(self.registry)
        self.assertEqual("exact", before.status, before.material_residuals)
        self.assertIn(capability, {key for face in before.faces for node in face.nodes
                                   for key in node.capability_closure})
        if withdraw is not None:
            registry = withdraw(capability)
        else:
            raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
            row = next(r for r in raw["capabilities"] if r["id"] == capability)
            self.assertEqual("trusted", row["status"])
            row.update(status="blocked", blockers=["Withheld in dependency test"])
            registry = CapabilityRegistry(raw)
            registry.mark_evidence_verified(self.registry.evidence_fingerprint)
        after = compile_with(registry)
        self.assertNotEqual("exact", after.status)
        blockers = [b for residual in after.material_residuals for b in residual.blockers]
        self.assertTrue(any(b in {"status:" + capability + ":blocked", "capability:status:" + capability + ":blocked"} for b in blockers), blockers)
        self.assertNotIn("evidence_index:unverified", blockers)
        return before

    def assert_mutation_detected(self, case, *, failures=1):
        """A mutated rule must fail the expected assertions without raising harness errors."""
        result = case.run()
        self.assertFalse(result.errors, result.errors)
        self.assertEqual(failures, len(result.failures), result.failures)

    def settle(self,session):
        self.until(session,lambda s:not s.state.stack and s.state.pending_decision is not None and s.state.pending_decision.kind=='priority')

    def enter_owner_upkeep(self, session):
        """Checkpoint a four-seat game before the transition from D's end step to A's upkeep."""
        from dataclasses import replace
        from quorune.turn_step_owner import TURN_STEPS

        self.prepare(session, mana={})
        session.engine.permissions.invalidate_current()
        state = session.state
        state.pending_decision = None
        state.active_player = state.last_normal_turn_player = 'D'
        if state.current_turn is not None:
            state.current_turn = replace(state.current_turn, player='D')
        state.phase_index = TURN_STEPS.index(('ending', 'end_step'))
        state.phase, state.step = 'ending', 'end_step'
        state.priority_passes = []
        session.engine._grant_priority('D')
        session.engine.pump()
        self.checkpoint(session)
        self.until(session, lambda game: game.state.active_player == 'A' and game.state.step == 'upkeep')

    def target(self,session,seat,refs):
        self.until(session,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        command={'action_id':'choose','targets':list(refs)};before=authoritative_state_hash(session.state)
        foreign='D' if seat!='D' else 'C';self.assertFalse(session.act('pilot:'+foreign,command).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        result=session.act('pilot:'+seat,command);self.assertTrue(result.ok,result.summary)


class SelectedCatalogFixture(InheritedNativeFixture):
    """Switch only the requesting test instance. Older synthetic scenes keep their own class DB."""

    def use_selected_catalog(self):
        from common import resolve_pinned_card_db

        if self.db is type(self).db:
            self.db = CardDatabase(resolve_pinned_card_db())
            self.addCleanup(self.db.close)
            self.deck = DeckDefinition(
                "Selected catalog", [DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                                     DeckEntry("Plains", 30)], ["Isamaru, Hound of Konda"],
            )
        self.assertTrue(self.db.path.samefile(resolve_pinned_card_db()))

    def session(self, seed):
        game = super().session(seed)
        self.assertIs(game.engine.card_db, self.db)
        return game

    def replay(self, session, *, load=False):
        self.assertIs(session.engine.card_db, self.db)
        restored = super().replay(session, load=load)
        if load:
            self.assertIs(restored.engine.card_db, self.db)
        return restored
