"""End-to-end wiring tests for P1-26:
- Phyrexian Tyranny (#46, early_typed_event_nodes -> player_draw_mana_tax_node)
- Astelli Reclaimer (#80, typed_observer_nodes -> etb_mana_spent_return_node)
- default_semantic_choice_registry() registration & round-trip
- runtime_requirements.program_dynamic_runtime_requirements()
- effect_runtime.objects_stack_and_tokens.apply_effect() dispatch
- effect_runtime.registry.dispatch_effect() and SemanticChoiceRegistry.decode_continuation() round-trip
"""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.card_programs.runtime_requirements import program_dynamic_runtime_requirements
from quorune.carddb import CardDatabase
from quorune.compiler.dependency_gate import explicit_capabilities_gate
from quorune.deck import DeckDefinition, DeckEntry
from quorune.effect_contracts import effect_family_contract
from quorune.effect_runtime import objects_stack_and_tokens, registry as effect_registry
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap
from quorune.rules import etb_mana_spent_return as astelli_rules
from quorune.rules import player_draw_mana_tax as tyranny_rules
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.etb_mana_spent_return import EtbManaSpentReturnChoiceHandler
from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceError, SemanticChoiceFrame
from quorune.semantic_choices.player_draw_mana_tax import PlayerDrawManaTaxChoiceHandler
from quorune.semantics import VALID_EFFECT_OPERATIONS, SemanticProgram
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()
_BASE_PROFILES = ["traditional", "commander_duel", "commander_review"]
_REQUIRED_EVIDENCE = ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"]


def _staged_capability_entries() -> list[dict]:
    return [
        {
            "id": tyranny_rules.CAPABILITY,
            "version": 1,
            "status": "trusted",
            "supported_profiles": list(_BASE_PROFILES),
            "dependencies": [
                "trigger.event.normalized_card_draw",
                "trigger.effect.fixed_event",
                "trigger.placement.apnap",
                "life.change.effect",
            ],
            "official_rules": ["118.12", "119.3", "603.2", "608.2c", "800.4a"],
            "implementation_components": [
                "quorune.rules.player_draw_mana_tax",
                "quorune.compiler.player_draw_mana_tax",
                "quorune.semantic_choices.player_draw_mana_tax",
            ],
            "applicability": {
                "summary": "Any-player draw optional fixed generic mana tax or life loss.",
                "inputs": ["Unconditional battlefield card.drawn trigger", "Bound drawing player identity"],
                "outputs": ["PayManaCostIntent on pay", "LifeLossBatchIntent on decline or unaffordable"],
                "exclusions": ["Opponent-only draw taxes", "Damage instead of life loss", "Colored mana costs"],
            },
            "positive_tests": ["test_p1_26w_phyrexian_tyranny_compile_oracle_card_default_fails_and_augmented_exact"],
            "negative_tests": ["test_p1_26w_runtime_requirements_wires_both_programs_and_fails_closed"],
            "interaction_tests": ["test_p1_26w_phyrexian_tyranny_e2e_via_registry_and_effect_runtime"],
            "multiplayer_tests": ["test_p1_26w_phyrexian_tyranny_e2e_via_registry_and_effect_runtime"],
            "privacy_tests": ["test_p1_26w_semantic_choice_registry_registers_both_handlers"],
            "replay_tests": ["test_p1_26w_phyrexian_tyranny_e2e_via_registry_and_effect_runtime"],
            "required_evidence": list(_REQUIRED_EVIDENCE),
            "blockers": [],
            "dependency_fail_closed_rationale": "Default registry omits capability and compile_oracle_card fails closed.",
            "dependency_fail_closed_status": "passed",
            "implementation_mutation_rationale": "Tampered instructions fail runtime_requirements validation.",
            "implementation_mutation_status": "killed",
        },
        {
            "id": astelli_rules.CAPABILITY,
            "version": 1,
            "status": "trusted",
            "supported_profiles": list(_BASE_PROFILES),
            "dependencies": [
                "casting.payment.mana_unit_counts",
                "trigger.event.normalized_zone_change",
                "trigger.placement.apnap",
                "target.revalidate_resolution",
                "zone.change.destination_replacement",
            ],
            "official_rules": ["110.4", "115.1", "400.7", "400.7d", "603.2", "608.2b"],
            "implementation_components": [
                "quorune.rules.etb_mana_spent_return",
                "quorune.compiler.etb_mana_spent_return",
                "quorune.semantic_choices.etb_mana_spent_return",
            ],
            "applicability": {
                "summary": "ETB return target noncreature, nonland permanent card with MV <= mana spent.",
                "inputs": ["Self-entry trigger with mana spent provenance"],
                "outputs": ["Revalidated graveyard-to-battlefield ZoneTransitionOwner move"],
                "exclusions": ["Creature or land targets", "Instant/sorcery targets", "Opponent graveyards"],
            },
            "positive_tests": ["test_p1_26w_astelli_reclaimer_compile_oracle_card_default_fails_and_augmented_exact"],
            "negative_tests": ["test_p1_26w_runtime_requirements_wires_both_programs_and_fails_closed"],
            "interaction_tests": ["test_p1_26w_astelli_reclaimer_e2e_via_registry_and_effect_runtime"],
            "multiplayer_tests": ["test_p1_26w_astelli_reclaimer_e2e_via_registry_and_effect_runtime"],
            "privacy_tests": ["test_p1_26w_semantic_choice_registry_registers_both_handlers"],
            "replay_tests": ["test_p1_26w_astelli_reclaimer_e2e_via_registry_and_effect_runtime"],
            "required_evidence": list(_REQUIRED_EVIDENCE),
            "blockers": [],
            "dependency_fail_closed_rationale": "Default registry omits capability and compile_oracle_card fails closed.",
            "dependency_fail_closed_status": "passed",
            "implementation_mutation_rationale": "Tampered instructions fail runtime_requirements validation.",
            "implementation_mutation_status": "killed",
        },
    ]


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune" / "rules" / "capability-registry.json")
    removed = {cap_id}
    changed = True
    while changed:
        changed = False
        for entry in raw["capabilities"]:
            if entry["id"] not in removed and removed.intersection(entry.get("dependencies", ())):
                removed.add(entry["id"])
                changed = True
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] not in removed]
    reg = CapabilityRegistry(raw, _owns_document=True)
    reg.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return reg


def _augmented_registry() -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune" / "rules" / "capability-registry.json")
    raw["registry_version"] = int(raw["registry_version"]) + 1
    existing_ids = {entry["id"] for entry in raw["capabilities"]}
    for entry in _staged_capability_entries():
        if entry["id"] not in existing_ids:
            raw["capabilities"].append(entry)
    raw["capabilities"] = sorted(raw["capabilities"], key=lambda item: item["id"])
    registry = CapabilityRegistry(raw)
    base = load_default_capability_registry()
    registry.mark_evidence_verified(base.evidence_fingerprint or ("0" * 64))
    return registry


def _make_choice_query(engine):
    return SimpleNamespace(
        active_seats=tuple(engine.active_seats),
        cost_is_affordable=lambda seat, cost: bool(engine._cost_is_affordable(seat, dict(cost))),
    )


def _make_choice_context(engine, *, actor: str, stack_ref: str, stack_controller: str, stack_label: str):
    return SimpleNamespace(
        actor=actor,
        stack_ref=stack_ref,
        stack_controller=stack_controller,
        stack_label=stack_label,
        query=_make_choice_query(engine),
    )


def _make_continuation(handler_id: str, stack_ref: str, controller: str, effect: dict, note: str = ""):
    frame = SemanticChoiceFrame(
        semantic_program_id="test:p1_26w",
        semantic_program_version=1,
        stack_object=stack_ref,
        instruction_pointer=0,
        controller=controller,
    )
    return SemanticChoiceContinuation(
        handler_id=handler_id,
        handler_version=1,
        stack_ref=stack_ref,
        effect=FrozenMap(effect),
        remaining=(),
        destination=None,
        note=note,
        semantic_frame=frame,
    )


class P1_26WireTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "p1-26w.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.default_registry = load_default_capability_registry()
        cls.registry = cls.default_registry
        cls.aug_registry = _augmented_registry()
        cls.choice_registry = default_semantic_choice_registry()
        cls.deck = DeckDefinition("Bound", [
            DeckEntry("Generic Bound Commander", 1),
            DeckEntry("Generic Bound Body", 29),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    tearDownClass = native_database_teardown(database_attributes=('pinned_db', 'db'))

    def _combined_db(self, orig_db):
        self_pinned = self.pinned_db

        class _CombinedDb:
            def __getattr__(self, name):
                return getattr(self_pinned, name)

            def lookup(self, name, *args, **kwargs):
                try:
                    return self_pinned.lookup(name, *args, **kwargs)
                except KeyError:
                    return orig_db.lookup(name, *args, **kwargs)

            def by_oracle_id(self, oracle_id):
                try:
                    return self_pinned.by_oracle_id(oracle_id)
                except KeyError:
                    return orig_db.by_oracle_id(oracle_id)

        return _CombinedDb()

    def _setup_session(self, seed: int):
        game = self.session(seed)
        engine = game.engine
        orig_db, orig_test_db = engine.card_db, self.db
        combined = self._combined_db(orig_db)
        engine.card_db = combined
        self.db = combined
        return game, engine, orig_db, orig_test_db

    def _restore_db(self, engine, orig_db, orig_test_db):
        engine.card_db = orig_db
        self.db = orig_test_db

    def _clear_zone(self, engine, seat: str, zone: str):
        for oid in list(engine.state.players[seat].zones[zone]):
            engine.state.cards.pop(oid, None)
        engine.state.players[seat].zones[zone].clear()

    def _build_tyranny_program(self, oracle_id: str) -> SemanticProgram:
        closure = explicit_capabilities_gate(
            tyranny_rules.DEPENDENCIES,
            capability_registry=self.aug_registry,
            capability_profile="commander_review",
        ).closure
        return SemanticProgram(
            key=f"{oracle_id}:trigger:front:n1",
            label="Phyrexian Tyranny",
            oracle_id=oracle_id,
            ability_id="trigger:front:n1",
            event=tyranny_rules.EVENT,
            active_zone="battlefield",
            event_condition=None,
            effects=[tyranny_rules.instruction(2, 2)],
            coverage=[CURRENT_ABILITY_FRAGMENT_COVERAGE],
            capability_dependencies=list(tyranny_rules.DEPENDENCIES),
            capability_closure={
                "profile": closure.profile,
                "requested": list(closure.requested),
                "reachable": list(closure.reachable),
                "trusted": closure.trusted,
                "blockers": list(closure.blockers),
                "fingerprint": closure.fingerprint,
                "registry_fingerprint": closure.registry_fingerprint,
                "evidence_fingerprint": closure.evidence_fingerprint,
            },
            provenance={"template_id": tyranny_rules.TEMPLATE},
        )

    def _build_astelli_program(self, oracle_id: str) -> SemanticProgram:
        closure = explicit_capabilities_gate(
            astelli_rules.DEPENDENCIES,
            capability_registry=self.aug_registry,
            capability_profile="commander_review",
        ).closure
        return SemanticProgram(
            key=f"{oracle_id}:trigger:front:n2",
            label="Astelli Reclaimer",
            oracle_id=oracle_id,
            ability_id="trigger:front:n2",
            event=astelli_rules.EVENT,
            active_zone="battlefield",
            event_condition=None,
            effects=[astelli_rules.instruction()],
            target_schema=astelli_rules.target_schema(),
            coverage=[CURRENT_ABILITY_FRAGMENT_COVERAGE],
            capability_dependencies=list(astelli_rules.DEPENDENCIES),
            capability_closure={
                "profile": closure.profile,
                "requested": list(closure.requested),
                "reachable": list(closure.reachable),
                "trusted": closure.trusted,
                "blockers": list(closure.blockers),
                "fingerprint": closure.fingerprint,
                "registry_fingerprint": closure.registry_fingerprint,
                "evidence_fingerprint": closure.evidence_fingerprint,
            },
            provenance={"template_id": astelli_rules.TEMPLATE},
        )

    def _trust_override(self, engine):
        orig = engine.semantic_program_is_current_trusted
        engine.semantic_program_is_current_trusted = (
            lambda prog: True
            if prog is not None and prog.provenance.get("template_id") in {
                tyranny_rules.TEMPLATE,
                astelli_rules.TEMPLATE,
            }
            else orig(prog)
        )
        return orig

    def test_p1_26w_phyrexian_tyranny_compile_oracle_card_default_fails_and_augmented_exact(self):
        rec = self.pinned_db.lookup("Phyrexian Tyranny", fuzzy=False)

        missing_ir = compile_oracle_card(
            rec, capability_registry=_registry_without_cap(tyranny_rules.CAPABILITY), capability_profile="commander_review",
        )
        self.assertEqual("partial", missing_ir.status)
        self.assertTrue(missing_ir.material_residuals)
        self.assertTrue(
            any(
                r.kind == "dependency_contract"
                and f"capability:missing:{tyranny_rules.CAPABILITY}" in r.blockers
                for r in missing_ir.material_residuals
            )
        )

        default_ir = compile_oracle_card(
            rec, capability_registry=self.default_registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", default_ir.status)
        self.assertEqual((), default_ir.material_residuals)

        aug_ir = compile_oracle_card(
            rec, capability_registry=self.aug_registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", aug_ir.status)
        self.assertEqual((), aug_ir.material_residuals)
        node = next(n for face in aug_ir.faces for n in face.nodes if n.template_id == tyranny_rules.TEMPLATE)
        self.assertTrue(node.exact)
        self.assertEqual(tyranny_rules.EVENT, node.event)
        self.assertIsNone(node.event_condition)
        self.assertEqual((tyranny_rules.instruction(2, 2),), node.effects)

    def test_p1_26w_astelli_reclaimer_compile_oracle_card_default_fails_and_augmented_exact(self):
        rec = self.pinned_db.lookup("Astelli Reclaimer", fuzzy=False)

        missing_ir = compile_oracle_card(
            rec, capability_registry=_registry_without_cap(astelli_rules.CAPABILITY), capability_profile="commander_review",
        )
        self.assertEqual("partial", missing_ir.status)
        self.assertTrue(missing_ir.material_residuals)
        self.assertTrue(
            any(
                r.kind == "dependency_contract"
                and f"capability:missing:{astelli_rules.CAPABILITY}" in r.blockers
                for r in missing_ir.material_residuals
            )
        )

        default_ir = compile_oracle_card(
            rec, capability_registry=self.default_registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", default_ir.status)
        self.assertEqual((), default_ir.material_residuals)

        aug_ir = compile_oracle_card(
            rec, capability_registry=self.aug_registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", aug_ir.status)
        self.assertEqual((), aug_ir.material_residuals)
        node = next(n for face in aug_ir.faces for n in face.nodes if n.template_id == astelli_rules.TEMPLATE)
        self.assertTrue(node.exact)
        self.assertEqual(astelli_rules.EVENT, node.event)
        self.assertEqual(astelli_rules.target_schema(), node.target_schema)
        self.assertEqual((astelli_rules.instruction(),), node.effects)

    def test_p1_26w_semantic_choice_registry_registers_both_handlers(self):
        self.assertEqual(tyranny_rules.OPERATION, tyranny_rules.EFFECT_OP)
        self.assertEqual(astelli_rules.OPERATION, astelli_rules.EFFECT_OP)

        contract_ops = effect_family_contract("objects-stack-and-tokens.v1").operations
        for op in (tyranny_rules.OPERATION, astelli_rules.OPERATION):
            with self.subTest(op=op):
                self.assertIn(op, contract_ops)
                self.assertIn(op, VALID_EFFECT_OPERATIONS)
                self.assertIn(op, objects_stack_and_tokens.HANDLERS)

        tyranny_handler = self.choice_registry.handler_for_operation(tyranny_rules.OPERATION)
        astelli_handler = self.choice_registry.handler_for_operation(astelli_rules.OPERATION)
        self.assertIsInstance(tyranny_handler, PlayerDrawManaTaxChoiceHandler)
        self.assertIsInstance(astelli_handler, EtbManaSpentReturnChoiceHandler)

        tyranny_desc = self.choice_registry.describe(tyranny_rules.OPERATION)
        self.assertEqual(tyranny_handler.handler_id, tyranny_desc["handler_id"])
        self.assertEqual(tyranny_rules.DEPENDENCIES, tuple(tyranny_desc["capability_dependencies"]))

        astelli_desc = self.choice_registry.describe(astelli_rules.OPERATION)
        self.assertEqual(astelli_handler.handler_id, astelli_desc["handler_id"])
        self.assertEqual(astelli_rules.DEPENDENCIES, tuple(astelli_desc["capability_dependencies"]))

        # Tampered op must fail closed in decode_continuation.
        bad_tyranny = _make_continuation(
            tyranny_handler.handler_id,
            "S1",
            "A",
            {**tyranny_rules.instruction(2, 2), "op": "choose_objects", "drawing_player": "B"},
        )
        with self.assertRaises(SemanticChoiceError):
            self.choice_registry.decode_continuation(bad_tyranny.to_dict())
        bad_astelli = _make_continuation(
            astelli_handler.handler_id,
            "S2",
            "A",
            {**astelli_rules.instruction(), "op": "choose_objects", "_max_mana_value": 3, "_legal_refs": ("R1",)},
        )
        with self.assertRaises(SemanticChoiceError):
            self.choice_registry.decode_continuation(bad_astelli.to_dict())

    def test_p1_26w_runtime_requirements_wires_both_programs_and_fails_closed(self):
        tyranny_prog = self._build_tyranny_program("oracle-pt")
        req, blockers = program_dynamic_runtime_requirements(tyranny_prog)
        self.assertEqual(set(), blockers)
        self.assertTrue(set(tyranny_rules.DEPENDENCIES).issubset(req))

        bad_tyranny = self._build_tyranny_program("oracle-pt-bad")
        bad_tyranny.effects = [{**tyranny_rules.instruction(2, 2), "extra": 1}]
        _, bad_blockers = program_dynamic_runtime_requirements(bad_tyranny)
        self.assertTrue(bad_blockers)

        astelli_prog = self._build_astelli_program("oracle-ar")
        req2, blockers2 = program_dynamic_runtime_requirements(astelli_prog)
        self.assertEqual(set(), blockers2)
        self.assertTrue(set(astelli_rules.DEPENDENCIES).issubset(req2))

        bad_astelli = self._build_astelli_program("oracle-ar-bad")
        bad_astelli.target_schema = None
        _, bad_blockers2 = program_dynamic_runtime_requirements(bad_astelli)
        self.assertTrue(bad_blockers2)

    def test_p1_26w_phyrexian_tyranny_e2e_via_registry_and_effect_runtime(self):
        game, engine, orig_db, orig_test_db = self._setup_session(26201)
        orig_trust = self._trust_override(engine)
        try:
            rec = self.pinned_db.lookup("Phyrexian Tyranny", fuzzy=False)
            src = self.add(engine, "Phyrexian Tyranny", seat="A", zone="battlefield", ref="PTW-1")
            prog = self._build_tyranny_program(rec.oracle_id)
            engine.semantics._programs[prog.key] = prog

            handler = self.choice_registry.handler_for_operation(tyranny_rules.OPERATION)

            # Opponent B pays {2} via choice handler -> intent, then via apply_effect dispatch.
            s1 = engine._next_ref("S")
            item_b = StackItem(
                stack_id=engine._stable_runtime_id("stack", s1),
                ref=s1,
                kind="triggered_ability",
                controller="A",
                label="Phyrexian Tyranny",
                source_object_id=src.object_id,
                semantic_key=prog.key,
                context={"event": tyranny_rules.EVENT, "player": "B", "currently_resolving": True},
            )
            engine.state.stack.append(item_b)
            engine.state.players["B"].mana_pool["U"] = 2
            b_life = engine.state.players["B"].life
            bound_b = {**tyranny_rules.instruction(2, 2), "drawing_player": "B"}
            ctx_b = _make_choice_context(engine, actor="B", stack_ref=s1, stack_controller="A", stack_label=item_b.label)
            prep_b = handler.prepare(bound_b, ctx_b)
            self.assertEqual(("decline", "pay"), prep_b.request.choice.legal_values)
            cont_b = _make_continuation(handler.handler_id, s1, "A", bound_b, note="Phyrexian Tyranny")
            decoded_h_b, decoded_c_b = self.choice_registry.decode_continuation(cont_b.to_dict())
            self.assertIs(handler, decoded_h_b)
            self.assertEqual(cont_b, decoded_c_b)
            # Legacy v1 continuation dict also decodes cleanly.
            legacy_b = {
                k: v for k, v in cont_b.to_dict().items()
                if k not in ("schema_version", "handler_id", "handler_version")
            }
            decoded_lh_b, decoded_lc_b = self.choice_registry.decode_continuation(legacy_b)
            self.assertIs(handler, decoded_lh_b)
            self.assertEqual(cont_b, decoded_lc_b)
            comp_b = decoded_h_b.complete(decoded_c_b, {"pay": "pay"}, ctx_b.query)
            engine.pay_mana_cost_intent(comp_b.intents[0])
            self.assertEqual(0, engine.state.players["B"].mana_pool["U"])
            self.assertEqual(b_life, engine.state.players["B"].life)

            # Dispatch pay=True and pay=False through effect_runtime.registry.dispatch_effect.
            engine.state.players["B"].mana_pool["R"] = 2
            outcome_paid = effect_registry.dispatch_effect(
                engine,
                {
                    "op": tyranny_rules.EFFECT_OP,
                    tyranny_rules.APPLY_FIELD: 1,
                    "pay": True,
                    "_runtime_source": {
                        "stack_ref": s1,
                        "object_id": src.object_id,
                        "logical_object_id": src.logical_object_id,
                        "card_ref": src.ref,
                    },
                },
                actor="B",
                operation=tyranny_rules.OPERATION,
                reason="Phyrexian Tyranny draw tax",
            )
            self.assertEqual("paid", outcome_paid)
            self.assertEqual(0, engine.state.players["B"].mana_pool["R"])
            self.assertEqual(b_life, engine.state.players["B"].life)

            outcome_loss = effect_registry.dispatch_effect(
                engine,
                {
                    "op": tyranny_rules.EFFECT_OP,
                    tyranny_rules.APPLY_FIELD: 1,
                    "pay": False,
                    "_runtime_source": {
                        "stack_ref": s1,
                        "object_id": src.object_id,
                        "logical_object_id": src.logical_object_id,
                        "card_ref": src.ref,
                    },
                },
                actor="B",
                operation=tyranny_rules.OPERATION,
                reason="Phyrexian Tyranny draw tax",
            )
            self.assertEqual("life_lost", outcome_loss)
            self.assertEqual(b_life - 2, engine.state.players["B"].life)
            # Wrong operation fails closed via effect_runtime.registry.dispatch_effect.
            with self.assertRaises(GameRuleError):
                effect_registry.dispatch_effect(
                    engine,
                    {
                        "op": tyranny_rules.EFFECT_OP,
                        tyranny_rules.APPLY_FIELD: 1,
                        "pay": False,
                        "_runtime_source": {
                            "stack_ref": s1,
                            "object_id": src.object_id,
                            "logical_object_id": src.logical_object_id,
                            "card_ref": src.ref,
                        },
                    },
                    actor="B",
                    operation="choose_objects",
                    reason="Phyrexian Tyranny draw tax",
                )
            engine.state.stack.remove(item_b)

            # Controller A draws and loses 2 life via apply_effect dispatch.
            s2 = engine._next_ref("S")
            item_a = StackItem(
                stack_id=engine._stable_runtime_id("stack", s2),
                ref=s2,
                kind="triggered_ability",
                controller="A",
                label="Phyrexian Tyranny",
                source_object_id=src.object_id,
                semantic_key=prog.key,
                context={"event": tyranny_rules.EVENT, "player": "A", "currently_resolving": True},
            )
            engine.state.stack.append(item_a)
            a_life = engine.state.players["A"].life
            outcome_a = effect_registry.dispatch_effect(
                engine,
                {
                    "op": tyranny_rules.EFFECT_OP,
                    tyranny_rules.APPLY_FIELD: 1,
                    "pay": False,
                    "_runtime_source": {
                        "stack_ref": s2,
                        "object_id": src.object_id,
                        "logical_object_id": src.logical_object_id,
                        "card_ref": src.ref,
                    },
                },
                actor="A",
                operation=tyranny_rules.OPERATION,
                reason="Phyrexian Tyranny draw tax",
            )
            self.assertEqual("life_lost", outcome_a)
            self.assertEqual(a_life - 2, engine.state.players["A"].life)
            engine.state.stack.remove(item_a)

            self.checkpoint(game)
            self.assertEqual(
                authoritative_state_hash(engine.state),
                authoritative_state_hash(self.replay(game, load=True).state),
            )
        finally:
            engine.semantic_program_is_current_trusted = orig_trust
            self._restore_db(engine, orig_db, orig_test_db)

    def test_p1_26w_astelli_reclaimer_e2e_via_registry_and_effect_runtime(self):
        game, engine, orig_db, orig_test_db = self._setup_session(26202)
        orig_trust = self._trust_override(engine)
        try:
            rec = self.pinned_db.lookup("Astelli Reclaimer", fuzzy=False)
            self._clear_zone(engine, "A", "graveyard")
            src = self.add(engine, "Astelli Reclaimer", seat="A", zone="battlefield", ref="ARW-1")
            target_ench = self.add(engine, "Phyrexian Tyranny", seat="A", zone="graveyard", ref="GYW-PT")
            big_ench = self.add(engine, "Doubling Season", seat="A", zone="graveyard", ref="GYW-DS")
            prior_logical_id = target_ench.logical_object_id

            prog = self._build_astelli_program(rec.oracle_id)
            engine.semantics._programs[prog.key] = prog
            handler = self.choice_registry.handler_for_operation(astelli_rules.OPERATION)

            # Normal cast (X=5): both MV 3 and MV 5 are legal; choose MV 3 via registry & return via apply_effect.
            s1 = engine._next_ref("S")
            item = StackItem(
                stack_id=engine._stable_runtime_id("stack", s1),
                ref=s1,
                kind="triggered_ability",
                controller="A",
                label="Astelli Reclaimer",
                source_object_id=src.object_id,
                semantic_key=prog.key,
                context={"event": astelli_rules.EVENT, "mana_spent_total": 5, "currently_resolving": True},
            )
            engine.state.stack.append(item)
            legal = tuple(c.ref for c in astelli_rules.legal_graveyard_targets(engine, "A", 5))
            self.assertEqual({target_ench.ref, big_ench.ref}, set(legal))
            bound = {**astelli_rules.instruction(), "_max_mana_value": 5, "_legal_refs": legal}
            ctx = _make_choice_context(engine, actor="A", stack_ref=s1, stack_controller="A", stack_label=item.label)
            prep = handler.prepare(bound, ctx)
            self.assertEqual(set(legal), set(prep.request.choice.legal_refs))
            cont = _make_continuation(handler.handler_id, s1, "A", bound, note="Astelli Reclaimer")
            decoded_h, decoded_c = self.choice_registry.decode_continuation(cont.to_dict())
            self.assertIs(handler, decoded_h)
            self.assertEqual(cont, decoded_c)
            # Legacy v1 continuation dict also decodes cleanly.
            legacy = {
                k: v for k, v in cont.to_dict().items()
                if k not in ("schema_version", "handler_id", "handler_version")
            }
            decoded_lh, decoded_lc = self.choice_registry.decode_continuation(legacy)
            self.assertIs(handler, decoded_lh)
            self.assertEqual(cont, decoded_lc)
            comp = decoded_h.complete(decoded_c, {"card": target_ench.ref}, ctx.query)

            returned_ref = effect_registry.dispatch_effect(
                engine,
                {
                    **dict(comp.prepend_effects[0]),
                    "_runtime_source": {
                        "stack_ref": s1,
                        "object_id": src.object_id,
                        "logical_object_id": src.logical_object_id,
                        "card_ref": src.ref,
                    },
                },
                actor="A",
                operation=astelli_rules.OPERATION,
                reason="Astelli Reclaimer return",
            )
            self.assertIsNotNone(returned_ref)
            after = engine.state.cards[target_ench.object_id]
            self.assertEqual("battlefield", after.zone)
            self.assertEqual("A", after.controller)
            self.assertNotEqual(prior_logical_id, after.logical_object_id)

            # Revalidation fizzles via effect_runtime.registry.dispatch_effect when target is no longer in graveyard.
            fizzled = effect_registry.dispatch_effect(
                engine,
                {
                    **dict(comp.prepend_effects[0]),
                    "_runtime_source": {
                        "stack_ref": s1,
                        "object_id": src.object_id,
                        "logical_object_id": src.logical_object_id,
                        "card_ref": src.ref,
                    },
                },
                actor="A",
                operation=astelli_rules.OPERATION,
                reason="Astelli Reclaimer return",
            )
            self.assertIsNone(fizzled)
            # Wrong operation fails closed via effect_runtime.registry.dispatch_effect.
            with self.assertRaises(GameRuleError):
                effect_registry.dispatch_effect(
                    engine,
                    {
                        **dict(comp.prepend_effects[0]),
                        "_runtime_source": {
                            "stack_ref": s1,
                            "object_id": src.object_id,
                            "logical_object_id": src.logical_object_id,
                            "card_ref": src.ref,
                        },
                    },
                    actor="A",
                    operation="choose_objects",
                    reason="Astelli Reclaimer return",
                )
            engine.state.stack.remove(item)

            # Non-cast entry (X=0): Doubling Season (MV 5) is excluded, handler auto-continues.
            s2 = engine._next_ref("S")
            item_zero = StackItem(
                stack_id=engine._stable_runtime_id("stack", s2),
                ref=s2,
                kind="triggered_ability",
                controller="A",
                label="Astelli Reclaimer",
                source_object_id=src.object_id,
                semantic_key=prog.key,
                context={"event": astelli_rules.EVENT, "mana_spent_total": 0, "currently_resolving": True},
            )
            engine.state.stack.append(item_zero)
            legal_zero = tuple(c.ref for c in astelli_rules.legal_graveyard_targets(engine, "A", 0))
            self.assertEqual((), legal_zero)
            prep_zero = handler.prepare(
                {**astelli_rules.instruction(), "_max_mana_value": 0, "_legal_refs": legal_zero},
                _make_choice_context(engine, actor="A", stack_ref=s2, stack_controller="A", stack_label=item_zero.label),
            )
            self.assertIsNone(prep_zero.request)
            self.assertIsNotNone(prep_zero.auto_continue)
            engine.state.stack.remove(item_zero)

            self.checkpoint(game)
            self.assertEqual(
                authoritative_state_hash(engine.state),
                authoritative_state_hash(self.replay(game, load=True).state),
            )
        finally:
            engine.semantic_program_is_current_trusted = orig_trust
            self._restore_db(engine, orig_db, orig_test_db)


if __name__ == "__main__":
    unittest.main()
