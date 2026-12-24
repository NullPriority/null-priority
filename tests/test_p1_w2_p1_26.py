"""Isolated compiler, fail-closed, live E2E, privacy/multiplayer, and replay tests for P1-26:
- Phyrexian Tyranny (#46, any-player card-draw optional fixed mana tax or life loss)
- Astelli Reclaimer (#80, ETB return noncreature/nonland permanent card with MV <= mana spent)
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
from quorune.carddb import CardDatabase
from quorune.compiler import etb_mana_spent_return as astelli_compiler
from quorune.compiler import player_draw_mana_tax as tyranny_compiler
from quorune.compiler.dependency_gate import explicit_capabilities_gate
from quorune.compiler.ir_model import SourceSpan
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap
from quorune.rules import etb_mana_spent_return as astelli_rules
from quorune.rules import player_draw_mana_tax as tyranny_rules
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantic_choices.etb_mana_spent_return import EtbManaSpentReturnChoiceHandler
from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceError, SemanticChoiceFrame
from quorune.semantic_choices.player_draw_mana_tax import PlayerDrawManaTaxChoiceHandler
from quorune.semantics import SemanticProgram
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
                "summary": "Whenever any player (including the controller) draws a card, that player may pay a fixed generic mana cost or lose a fixed amount of life.",
                "inputs": ["Unconditional battlefield card.drawn trigger", "Bound drawing player identity"],
                "outputs": ["PayManaCostIntent on pay", "LifeLossBatchIntent on decline or unaffordable"],
                "exclusions": ["Opponent-only draw taxes", "Damage instead of life loss", "Colored mana costs"],
            },
            "positive_tests": [
                "test_p1_26_phyrexian_tyranny_compiler_exact_with_augmented_and_fail_closed_default",
                "test_p1_26_phyrexian_tyranny_opponent_pays_generic_mana_no_life_loss_and_replays",
                "test_p1_26_phyrexian_tyranny_opponent_declines_loses_life_not_damage_and_replays",
                "test_p1_26_phyrexian_tyranny_controller_draws_also_triggers_and_pays_or_loses",
            ],
            "negative_tests": [
                "test_p1_26_phyrexian_tyranny_parser_and_program_guards_fail_closed",
                "test_p1_26_phyrexian_tyranny_unaffordable_auto_declines_and_departed_noops",
            ],
            "interaction_tests": [
                "test_p1_26_phyrexian_tyranny_opponent_declines_loses_life_not_damage_and_replays",
                "test_p1_26_phyrexian_tyranny_controller_draws_also_triggers_and_pays_or_loses",
            ],
            "multiplayer_tests": [
                "test_p1_26_phyrexian_tyranny_multiplayer_privacy_and_wrong_actor_rejected",
            ],
            "privacy_tests": [
                "test_p1_26_phyrexian_tyranny_multiplayer_privacy_and_wrong_actor_rejected",
            ],
            "replay_tests": [
                "test_p1_26_phyrexian_tyranny_opponent_pays_generic_mana_no_life_loss_and_replays",
                "test_p1_26_phyrexian_tyranny_opponent_declines_loses_life_not_damage_and_replays",
            ],
            "required_evidence": list(_REQUIRED_EVIDENCE),
            "blockers": [],
            "dependency_fail_closed_rationale": "Compiler gates on effect.choice.any_player_draw_mana_tax; default registry rejects cleanly with dependency_contract residual.",
            "dependency_fail_closed_status": "passed",
            "implementation_mutation_rationale": "Mutating opponent-only, damage-instead, or non-generic text causes parse_clause to return None.",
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
                "summary": "When a creature enters, return target noncreature, nonland permanent card with mana value <= total mana spent to cast it from your graveyard to the battlefield.",
                "inputs": ["Self-entry trigger with sealed mana_spent_total or EntryCastInformation payment provenance"],
                "outputs": ["Revalidated graveyard-to-battlefield ZoneTransitionOwner move"],
                "exclusions": ["Creature or land targets", "Instant/sorcery targets", "Opponent graveyards"],
            },
            "positive_tests": [
                "test_p1_26_astelli_reclaimer_compiler_exact_with_augmented_and_fail_closed_default",
                "test_p1_26_astelli_reclaimer_normal_cast_vs_warp_cast_vs_noncast_mana_spent",
                "test_p1_26_astelli_reclaimer_returns_target_to_battlefield_and_replays",
            ],
            "negative_tests": [
                "test_p1_26_astelli_reclaimer_parser_and_program_guards_fail_closed",
                "test_p1_26_astelli_reclaimer_cr608_2b_revalidation_fizzles_when_moved_or_invalid",
                "test_p1_26_astelli_reclaimer_negative_or_bool_mana_spent_fails_closed",
            ],
            "interaction_tests": [
                "test_p1_26_astelli_reclaimer_normal_cast_vs_warp_cast_vs_noncast_mana_spent",
                "test_p1_26_astelli_reclaimer_cr608_2b_revalidation_fizzles_when_moved_or_invalid",
            ],
            "multiplayer_tests": [
                "test_p1_26_astelli_reclaimer_multiplayer_privacy_and_wrong_owner_or_actor_rejected",
            ],
            "privacy_tests": [
                "test_p1_26_astelli_reclaimer_multiplayer_privacy_and_wrong_owner_or_actor_rejected",
            ],
            "replay_tests": [
                "test_p1_26_astelli_reclaimer_returns_target_to_battlefield_and_replays",
            ],
            "required_evidence": list(_REQUIRED_EVIDENCE),
            "blockers": [],
            "dependency_fail_closed_rationale": "Compiler gates on zone.return.etb_mana_spent_graveyard_battlefield; default registry rejects cleanly with dependency_contract residual.",
            "dependency_fail_closed_status": "passed",
            "implementation_mutation_rationale": "Mutating card types, destination zone, graveyard owner, or X definition causes matches_clause to return False.",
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


def _make_continuation(stack_ref: str, controller: str, effect: dict, note: str = ""):
    frame = SemanticChoiceFrame(
        semantic_program_id="test:p1_26",
        semantic_program_version=1,
        stack_object=stack_ref,
        instruction_pointer=0,
        controller=controller,
    )
    return SemanticChoiceContinuation(
        handler_id=f"handler:{effect['op']}",
        handler_version=1,
        stack_ref=stack_ref,
        effect=FrozenMap(effect),
        remaining=(),
        destination=None,
        note=note,
        semantic_frame=frame,
    )


class P1_26Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "p1-26.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.default_registry = load_default_capability_registry()
        cls.registry = cls.default_registry
        cls.aug_registry = _augmented_registry()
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

    def _setup_session(self, seed: int, *, player_count: int = 4):
        del player_count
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

    def _register_tyranny_program(self, engine, oracle_id: str) -> SemanticProgram:
        closure = explicit_capabilities_gate(
            tyranny_rules.DEPENDENCIES,
            capability_registry=self.aug_registry,
            capability_profile="commander_review",
        ).closure
        prog = SemanticProgram(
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
        engine.semantics._programs[prog.key] = prog
        return prog

    def _register_astelli_program(self, engine, oracle_id: str) -> SemanticProgram:
        closure = explicit_capabilities_gate(
            astelli_rules.DEPENDENCIES,
            capability_registry=self.aug_registry,
            capability_profile="commander_review",
        ).closure
        prog = SemanticProgram(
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
        engine.semantics._programs[prog.key] = prog
        return prog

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

    # ==================================================================
    # Phyrexian Tyranny (#46)
    # ==================================================================

    def test_p1_26_phyrexian_tyranny_compiler_exact_with_augmented_and_fail_closed_default(self):
        rec = self.pinned_db.lookup("Phyrexian Tyranny", fuzzy=False)
        line = rec.oracle_text.strip()
        span = SourceSpan(0, len(line), 1)

        # Stripped registry (capability removed): must fail closed with dependency_contract residual.
        missing_residuals = []
        missing_node = tyranny_compiler.player_draw_mana_tax_node(
            node_id="front:n1",
            line=line,
            material_line=line,
            span=span,
            capability_registry=_registry_without_cap(tyranny_rules.CAPABILITY),
            capability_profile="commander_review",
            residuals=missing_residuals,
        )
        self.assertIsNotNone(missing_node)
        self.assertFalse(missing_node.exact)
        self.assertEqual(1, len(missing_residuals))
        self.assertEqual("dependency_contract", missing_residuals[0].kind)
        self.assertIn(f"capability:missing:{tyranny_rules.CAPABILITY}", missing_residuals[0].blockers)

        # Default registry: capability is now promoted and compiles exact.
        default_residuals = []
        default_node = tyranny_compiler.player_draw_mana_tax_node(
            node_id="front:n1",
            line=line,
            material_line=line,
            span=span,
            capability_registry=self.default_registry,
            capability_profile="commander_review",
            residuals=default_residuals,
        )
        self.assertIsNotNone(default_node)
        self.assertTrue(default_node.exact)
        self.assertEqual([], default_residuals)

        # Augmented registry: compiles exact!
        aug_residuals = []
        aug_node = tyranny_compiler.player_draw_mana_tax_node(
            node_id="front:n1",
            line=line,
            material_line=line,
            span=span,
            capability_registry=self.aug_registry,
            capability_profile="commander_review",
            residuals=aug_residuals,
        )
        self.assertIsNotNone(aug_node)
        self.assertTrue(aug_node.exact)
        self.assertEqual([], aug_residuals)
        self.assertEqual(tyranny_rules.TEMPLATE, aug_node.template_id)
        self.assertEqual(tyranny_rules.EVENT, aug_node.event)
        self.assertIsNone(aug_node.event_condition)
        self.assertEqual((tyranny_rules.instruction(2, 2),), aug_node.effects)

    def test_p1_26_phyrexian_tyranny_parser_and_program_guards_fail_closed(self):
        for bad in (
            "Whenever an opponent draws a card, that player loses 2 life unless they pay {2}.",
            "Whenever a player draws a card, this enchantment deals 2 damage to that player unless they pay {2}.",
            "Whenever a player draws a card, that player loses 2 life unless they pay {B}{R}.",
            "Whenever a player draws a card, that player loses 0 life unless they pay {2}.",
            "Whenever a player draws a card, that player loses 2 life unless they pay {0}.",
            "Whenever a player discards a card, that player loses 2 life unless they pay {2}.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(tyranny_rules.parse_clause(bad))

        good_prog = SimpleNamespace(
            event=tyranny_rules.EVENT,
            active_zone="battlefield",
            event_condition=None,
            target_schema=None,
            cost_schema=None,
            handlers=(),
            trigger_limit=None,
            coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            effects=(tyranny_rules.instruction(2, 2),),
        )
        self.assertEqual(tyranny_rules.DEPENDENCIES, tyranny_rules.program_dependencies(good_prog))

        for bad_kwargs in (
            {"event": "spell.cast"},
            {"active_zone": "graveyard"},
            {"event_condition": {"field": "player", "op": "neq", "value": "$source.controller"}},
            {"target_schema": {"count": 1}},
            {"effects": ({**tyranny_rules.instruction(2, 2), "extra": 1},)},
            {"effects": ({**tyranny_rules.instruction(2, 2), "life_loss": True},)},
        ):
            with self.subTest(bad_kwargs=bad_kwargs):
                with self.assertRaises(ValueError):
                    tyranny_rules.program_dependencies(SimpleNamespace(**{**good_prog.__dict__, **bad_kwargs}))

    def test_p1_26_phyrexian_tyranny_opponent_pays_generic_mana_no_life_loss_and_replays(self):
        game, engine, orig_db, orig_test_db = self._setup_session(26001)
        orig_trust = self._trust_override(engine)
        try:
            rec = self.pinned_db.lookup("Phyrexian Tyranny", fuzzy=False)
            src = self.add(engine, "Phyrexian Tyranny", seat="A", zone="battlefield", ref="PT-1")
            prog = self._register_tyranny_program(engine, rec.oracle_id)
            stack_ref = engine._next_ref("S")
            item = StackItem(
                stack_id=engine._stable_runtime_id("stack", stack_ref),
                ref=stack_ref,
                kind="triggered_ability",
                controller="A",
                label="Phyrexian Tyranny",
                source_object_id=src.object_id,
                semantic_key=prog.key,
                context={"event": "card.drawn", "player": "B", "currently_resolving": True},
            )
            engine.state.stack.append(item)
            engine.state.players["B"].mana_pool["U"] = 2
            life_before = engine.state.players["B"].life

            # Choice handler prepares & completes payment intent.
            handler = PlayerDrawManaTaxChoiceHandler()
            bound_effect = {**tyranny_rules.instruction(2, 2), "drawing_player": "B"}
            ctx = _make_choice_context(engine, actor="B", stack_ref=stack_ref, stack_controller="A", stack_label=item.label)
            prep = handler.prepare(bound_effect, ctx)
            self.assertEqual(("decline", "pay"), prep.request.choice.legal_values)
            self.assertTrue(prep.request.public_context["payable"])
            cont = _make_continuation(stack_ref, "A", bound_effect, note="Phyrexian Tyranny")
            completion = handler.complete(cont, {"pay": "pay"}, ctx.query)
            self.assertEqual(1, len(completion.intents))
            engine.pay_mana_cost_intent(completion.intents[0])
            self.assertEqual(0, engine.state.players["B"].mana_pool["U"])
            self.assertEqual(life_before, engine.state.players["B"].life)

            # Direct rule helper also enforces mana payment & cleans up cleanly.
            engine.state.players["B"].mana_pool["R"] = 2
            outcome = tyranny_rules.apply_draw_mana_tax(
                engine,
                {
                    "op": tyranny_rules.EFFECT_OP,
                    tyranny_rules.APPLY_FIELD: 1,
                    "pay": True,
                    "_runtime_source": {
                        "stack_ref": stack_ref,
                        "object_id": src.object_id,
                        "logical_object_id": src.logical_object_id,
                        "card_ref": src.ref,
                    },
                },
                actor="B",
            )
            self.assertEqual("paid", outcome)
            self.assertEqual(0, engine.state.players["B"].mana_pool["R"])
            self.assertEqual(life_before, engine.state.players["B"].life)
            engine.state.stack.remove(item)

            self.checkpoint(game)
            self.assertEqual(
                authoritative_state_hash(engine.state),
                authoritative_state_hash(self.replay(game, load=True).state),
            )
        finally:
            engine.semantic_program_is_current_trusted = orig_trust
            self._restore_db(engine, orig_db, orig_test_db)

    def test_p1_26_phyrexian_tyranny_opponent_declines_loses_life_not_damage_and_replays(self):
        game, engine, orig_db, orig_test_db = self._setup_session(26002)
        orig_trust = self._trust_override(engine)
        try:
            rec = self.pinned_db.lookup("Phyrexian Tyranny", fuzzy=False)
            src = self.add(engine, "Phyrexian Tyranny", seat="A", zone="battlefield", ref="PT-2")
            prog = self._register_tyranny_program(engine, rec.oracle_id)
            stack_ref = engine._next_ref("S")
            item = StackItem(
                stack_id=engine._stable_runtime_id("stack", stack_ref),
                ref=stack_ref,
                kind="triggered_ability",
                controller="A",
                label="Phyrexian Tyranny",
                source_object_id=src.object_id,
                semantic_key=prog.key,
                context={"event": "card.drawn", "player": "B", "currently_resolving": True},
            )
            engine.state.stack.append(item)
            engine.state.players["B"].mana_pool["W"] = 3
            life_before = engine.state.players["B"].life

            outcome = tyranny_rules.apply_draw_mana_tax(
                engine,
                {
                    "op": tyranny_rules.EFFECT_OP,
                    tyranny_rules.APPLY_FIELD: 1,
                    "pay": False,
                    "_runtime_source": {
                        "stack_ref": stack_ref,
                        "object_id": src.object_id,
                        "logical_object_id": src.logical_object_id,
                        "card_ref": src.ref,
                    },
                },
                actor="B",
            )
            self.assertEqual("life_lost", outcome)
            self.assertEqual(life_before - 2, engine.state.players["B"].life)
            # Mana must NOT be spent on decline.
            self.assertEqual(3, engine.state.players["B"].mana_pool["W"])
            engine.state.stack.remove(item)

            self.checkpoint(game)
            self.assertEqual(
                authoritative_state_hash(engine.state),
                authoritative_state_hash(self.replay(game, load=True).state),
            )
        finally:
            engine.semantic_program_is_current_trusted = orig_trust
            self._restore_db(engine, orig_db, orig_test_db)

    def test_p1_26_phyrexian_tyranny_controller_draws_also_triggers_and_pays_or_loses(self):
        game, engine, orig_db, orig_test_db = self._setup_session(26003)
        orig_trust = self._trust_override(engine)
        try:
            rec = self.pinned_db.lookup("Phyrexian Tyranny", fuzzy=False)
            src = self.add(engine, "Phyrexian Tyranny", seat="A", zone="battlefield", ref="PT-3")
            prog = self._register_tyranny_program(engine, rec.oracle_id)
            stack_ref = engine._next_ref("S")
            item = StackItem(
                stack_id=engine._stable_runtime_id("stack", stack_ref),
                ref=stack_ref,
                kind="triggered_ability",
                controller="A",
                label="Phyrexian Tyranny",
                source_object_id=src.object_id,
                semantic_key=prog.key,
                # Controller A is the drawing player!
                context={"event": "card.drawn", "player": "A", "currently_resolving": True},
            )
            engine.state.stack.append(item)
            life_before = engine.state.players["A"].life
            rt = {
                "stack_ref": stack_ref,
                "object_id": src.object_id,
                "logical_object_id": src.logical_object_id,
                "card_ref": src.ref,
            }
            # Controller declines -> loses 2 life.
            self.assertEqual(
                "life_lost",
                tyranny_rules.apply_draw_mana_tax(
                    engine,
                    {"op": tyranny_rules.EFFECT_OP, tyranny_rules.APPLY_FIELD: 1, "pay": False, "_runtime_source": rt},
                    actor="A",
                ),
            )
            self.assertEqual(life_before - 2, engine.state.players["A"].life)
            # Controller pays {2} -> life unchanged.
            engine.state.players["A"].mana_pool["B"] = 2
            self.assertEqual(
                "paid",
                tyranny_rules.apply_draw_mana_tax(
                    engine,
                    {"op": tyranny_rules.EFFECT_OP, tyranny_rules.APPLY_FIELD: 1, "pay": True, "_runtime_source": rt},
                    actor="A",
                ),
            )
            self.assertEqual(life_before - 2, engine.state.players["A"].life)
            self.assertEqual(0, engine.state.players["A"].mana_pool["B"])
            engine.state.stack.remove(item)
        finally:
            engine.semantic_program_is_current_trusted = orig_trust
            self._restore_db(engine, orig_db, orig_test_db)

    def test_p1_26_phyrexian_tyranny_unaffordable_auto_declines_and_departed_noops(self):
        game, engine, orig_db, orig_test_db = self._setup_session(26004)
        orig_trust = self._trust_override(engine)
        try:
            rec = self.pinned_db.lookup("Phyrexian Tyranny", fuzzy=False)
            src = self.add(engine, "Phyrexian Tyranny", seat="A", zone="battlefield", ref="PT-4")
            prog = self._register_tyranny_program(engine, rec.oracle_id)
            stack_ref = engine._next_ref("S")
            item = StackItem(
                stack_id=engine._stable_runtime_id("stack", stack_ref),
                ref=stack_ref,
                kind="triggered_ability",
                controller="A",
                label="Phyrexian Tyranny",
                source_object_id=src.object_id,
                semantic_key=prog.key,
                context={"event": "card.drawn", "player": "B", "currently_resolving": True},
            )
            engine.state.stack.append(item)
            engine.state.players["B"].mana_pool["U"] = 1  # insufficient for {2}

            handler = PlayerDrawManaTaxChoiceHandler()
            bound_effect = {**tyranny_rules.instruction(2, 2), "drawing_player": "B"}
            ctx = _make_choice_context(engine, actor="B", stack_ref=stack_ref, stack_controller="A", stack_label=item.label)
            prep = handler.prepare(bound_effect, ctx)
            self.assertEqual(("decline",), prep.request.choice.legal_values)
            self.assertFalse(prep.request.public_context["payable"])
            self.assertTrue(prep.request.public_context["allow_automatic_decline"])

            cont = _make_continuation(stack_ref, "A", bound_effect, note="Phyrexian Tyranny")
            with self.assertRaises(SemanticChoiceError):
                handler.complete(cont, {"pay": "pay"}, ctx.query)

            # Departed player: CR 800.4a no-op.
            engine.state.players["B"].in_game = False
            departed_prep = handler.prepare(bound_effect, _make_choice_context(
                engine, actor="B", stack_ref=stack_ref, stack_controller="A", stack_label=item.label,
            ))
            self.assertIsNone(departed_prep.request)
            self.assertIsNotNone(departed_prep.auto_continue)
            self.assertEqual(
                "departed",
                tyranny_rules.apply_draw_mana_tax(
                    engine,
                    {
                        "op": tyranny_rules.EFFECT_OP,
                        tyranny_rules.APPLY_FIELD: 1,
                        "pay": False,
                        "_runtime_source": {
                            "stack_ref": stack_ref,
                            "object_id": src.object_id,
                            "logical_object_id": src.logical_object_id,
                            "card_ref": src.ref,
                        },
                    },
                    actor="B",
                ),
            )
            engine.state.stack.remove(item)
        finally:
            engine.semantic_program_is_current_trusted = orig_trust
            self._restore_db(engine, orig_db, orig_test_db)

    def test_p1_26_phyrexian_tyranny_multiplayer_privacy_and_wrong_actor_rejected(self):
        game, engine, orig_db, orig_test_db = self._setup_session(26005, player_count=4)
        orig_trust = self._trust_override(engine)
        try:
            rec = self.pinned_db.lookup("Phyrexian Tyranny", fuzzy=False)
            src = self.add(engine, "Phyrexian Tyranny", seat="A", zone="battlefield", ref="PT-MP")
            prog = self._register_tyranny_program(engine, rec.oracle_id)
            stack_ref = engine._next_ref("S")
            item = StackItem(
                stack_id=engine._stable_runtime_id("stack", stack_ref),
                ref=stack_ref,
                kind="triggered_ability",
                controller="A",
                label="Phyrexian Tyranny",
                source_object_id=src.object_id,
                semantic_key=prog.key,
                context={"event": "card.drawn", "player": "C", "currently_resolving": True},
            )
            engine.state.stack.append(item)
            engine.state.players["C"].mana_pool["G"] = 2

            handler = PlayerDrawManaTaxChoiceHandler()
            bound_effect = {**tyranny_rules.instruction(2, 2), "drawing_player": "C"}
            for wrong_seat in ("A", "B", "D"):
                with self.subTest(wrong_seat=wrong_seat):
                    with self.assertRaises(SemanticChoiceError):
                        handler.prepare(bound_effect, _make_choice_context(
                            engine, actor=wrong_seat, stack_ref=stack_ref, stack_controller="A", stack_label=item.label,
                        ))
                    with self.assertRaises(GameRuleError):
                        tyranny_rules.apply_draw_mana_tax(
                            engine,
                            {
                                "op": tyranny_rules.EFFECT_OP,
                                tyranny_rules.APPLY_FIELD: 1,
                                "pay": False,
                                "_runtime_source": {
                                    "stack_ref": stack_ref,
                                    "object_id": src.object_id,
                                    "logical_object_id": src.logical_object_id,
                                    "card_ref": src.ref,
                                },
                            },
                            actor=wrong_seat,
                        )
            prep = handler.prepare(bound_effect, _make_choice_context(
                engine, actor="C", stack_ref=stack_ref, stack_controller="A", stack_label=item.label,
            ))
            # Privacy check: zero hand/library fields leaked.
            for forbidden in ("hand", "library", "drawn_card", "cards"):
                self.assertNotIn(forbidden, prep.request.public_context)
            cont = _make_continuation(stack_ref, "A", bound_effect, note="Phyrexian Tyranny")
            with self.assertRaises(SemanticChoiceError):
                handler.complete(cont, {"pay": "pay", "actor": "B"}, _make_choice_query(engine))
            engine.state.stack.remove(item)
        finally:
            engine.semantic_program_is_current_trusted = orig_trust
            self._restore_db(engine, orig_db, orig_test_db)

    # ==================================================================
    # Astelli Reclaimer (#80)
    # ==================================================================

    def test_p1_26_astelli_reclaimer_compiler_exact_with_augmented_and_fail_closed_default(self):
        rec = self.pinned_db.lookup("Astelli Reclaimer", fuzzy=False)
        # Stripped registry fails closed; default registry is now promoted exact.
        missing_reg = _registry_without_cap(astelli_rules.CAPABILITY)
        missing_ir = compile_oracle_card(
            rec, capability_registry=missing_reg, capability_profile="commander_review",
        )
        self.assertEqual("partial", missing_ir.status)
        self.assertEqual(1, len(missing_ir.material_residuals))
        base_ir = compile_oracle_card(
            rec, capability_registry=self.default_registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", base_ir.status)
        self.assertEqual((), base_ir.material_residuals)
        line2 = next(l for l in rec.oracle_text.splitlines() if l.startswith("When this creature enters"))
        span = SourceSpan(rec.oracle_text.index(line2), rec.oracle_text.index(line2) + len(line2), 2)

        default_residuals = []
        default_node = astelli_compiler.etb_mana_spent_return_node(
            card_name=rec.name,
            node_id="front:n2",
            line=line2,
            material_line=line2,
            span=span,
            capability_registry=missing_reg,
            capability_profile="commander_review",
            residuals=default_residuals,
        )
        self.assertIsNotNone(default_node)
        self.assertFalse(default_node.exact)
        self.assertEqual(1, len(default_residuals))
        self.assertIn(f"capability:missing:{astelli_rules.CAPABILITY}", default_residuals[0].blockers)

        aug_residuals = []
        aug_node = astelli_compiler.etb_mana_spent_return_node(
            card_name=rec.name,
            node_id="front:n2",
            line=line2,
            material_line=line2,
            span=span,
            capability_registry=self.aug_registry,
            capability_profile="commander_review",
            residuals=aug_residuals,
        )
        self.assertIsNotNone(aug_node)
        self.assertTrue(aug_node.exact)
        self.assertEqual([], aug_residuals)
        self.assertEqual(astelli_rules.TEMPLATE, aug_node.template_id)
        self.assertEqual(astelli_rules.target_schema(), aug_node.target_schema)
        self.assertEqual((astelli_rules.instruction(),), aug_node.effects)

    def test_p1_26_astelli_reclaimer_parser_and_program_guards_fail_closed(self):
        for bad in (
            "When this creature enters, return target permanent card with mana value X or less from your graveyard to the battlefield, where X is the amount of mana spent to cast this creature.",
            "When this creature enters, return target nonland permanent card with mana value X or less from your graveyard to the battlefield, where X is the amount of mana spent to cast this creature.",
            "When this creature enters, return target noncreature, nonland permanent card with mana value X or less from your graveyard to your hand, where X is the amount of mana spent to cast this creature.",
            "When this creature enters, return target noncreature, nonland permanent card with mana value X or less from a graveyard to the battlefield, where X is the amount of mana spent to cast this creature.",
            "When this creature enters, return target noncreature, nonland permanent card with mana value X or less from your graveyard to the battlefield, where X is this creature's power.",
        ):
            with self.subTest(bad=bad):
                self.assertFalse(astelli_rules.matches_clause(bad, card_name="Astelli Reclaimer"))

        good_prog = SimpleNamespace(
            event=astelli_rules.EVENT,
            active_zone="battlefield",
            event_condition=None,
            target_schema=astelli_rules.target_schema(),
            cost_schema=None,
            handlers=(),
            trigger_limit=None,
            coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            effects=(astelli_rules.instruction(),),
        )
        self.assertEqual(astelli_rules.DEPENDENCIES, astelli_rules.program_dependencies(good_prog))
        for bad_kwargs in (
            {"event": "permanent.enter"},
            {"active_zone": "graveyard"},
            {"target_schema": {**astelli_rules.target_schema(), "types_none": ["land"]}},
            {"effects": ({**astelli_rules.instruction(), "destination": "hand"},)},
        ):
            with self.subTest(bad_kwargs=bad_kwargs):
                with self.assertRaises(ValueError):
                    astelli_rules.program_dependencies(SimpleNamespace(**{**good_prog.__dict__, **bad_kwargs}))

    def test_p1_26_astelli_reclaimer_normal_cast_vs_warp_cast_vs_noncast_mana_spent(self):
        game, engine, orig_db, orig_test_db = self._setup_session(26011)
        try:
            self._clear_zone(engine, "A", "graveyard")
            # Legal noncreature nonland permanent cards at different MVs:
            mv0_art = self.add(engine, "Sol Ring", seat="A", zone="graveyard", ref="GY-MV1")  # MV 1 artifact
            mv0_crypt = self.add(engine, "Chrome Mox", seat="A", zone="graveyard", ref="GY-MV0")  # MV 0 artifact
            mv3_ench = self.add(engine, "Phyrexian Tyranny", seat="A", zone="graveyard", ref="GY-MV3")  # MV 3 enchantment
            mv5_ench = self.add(engine, "Doubling Season", seat="A", zone="graveyard", ref="GY-MV5")  # MV 5 enchantment
            # Illegal card types regardless of MV:
            self.add(engine, "Grizzly Bears", seat="A", zone="graveyard", ref="GY-CREA")  # creature
            self.add(engine, "Plains", seat="A", zone="graveyard", ref="GY-LAND")  # land
            self.add(engine, "Lightning Bolt", seat="A", zone="graveyard", ref="GY-INST")  # instant
            self.add(engine, "Divination", seat="A", zone="graveyard", ref="GY-SORC")  # sorcery

            # Non-cast entry (reanimated/blinked) -> X = 0 -> only MV 0 permanent card!
            self.assertEqual([mv0_crypt.ref], [c.ref for c in astelli_rules.legal_graveyard_targets(engine, "A", 0)])
            # Warp {2}{W} -> X = 3 -> MV 0, 1, 3 eligible; MV 5 excluded!
            self.assertEqual(
                {mv0_crypt.ref, mv0_art.ref, mv3_ench.ref},
                {c.ref for c in astelli_rules.legal_graveyard_targets(engine, "A", 3)},
            )
            # Normal {3}{W}{W} -> X = 5 -> all four legal permanents eligible; creature/land/instant/sorcery excluded!
            self.assertEqual(
                {mv0_crypt.ref, mv0_art.ref, mv3_ench.ref, mv5_ench.ref},
                {c.ref for c in astelli_rules.legal_graveyard_targets(engine, "A", 5)},
            )
        finally:
            self._restore_db(engine, orig_db, orig_test_db)

    def test_p1_26_astelli_reclaimer_returns_target_to_battlefield_and_replays(self):
        game, engine, orig_db, orig_test_db = self._setup_session(26012)
        orig_trust = self._trust_override(engine)
        try:
            rec = self.pinned_db.lookup("Astelli Reclaimer", fuzzy=False)
            self._clear_zone(engine, "A", "graveyard")
            src = self.add(engine, "Astelli Reclaimer", seat="A", zone="battlefield", ref="AR-1")
            target_ench = self.add(engine, "Phyrexian Tyranny", seat="A", zone="graveyard", ref="GY-PT")
            prior_logical_id = target_ench.logical_object_id

            prog = self._register_astelli_program(engine, rec.oracle_id)
            stack_ref = engine._next_ref("S")
            item = StackItem(
                stack_id=engine._stable_runtime_id("stack", stack_ref),
                ref=stack_ref,
                kind="triggered_ability",
                controller="A",
                label="Astelli Reclaimer",
                source_object_id=src.object_id,
                semantic_key=prog.key,
                context={"event": astelli_rules.EVENT, "mana_spent_total": 3, "currently_resolving": True},
            )
            engine.state.stack.append(item)
            self.assertEqual(3, astelli_rules.resolve_entry_mana_spent_total(engine, item))

            legal = tuple(c.ref for c in astelli_rules.legal_graveyard_targets(engine, "A", 3))
            self.assertEqual((target_ench.ref,), legal)

            handler = EtbManaSpentReturnChoiceHandler()
            bound_effect = {**astelli_rules.instruction(), "_max_mana_value": 3, "_legal_refs": legal}
            ctx = _make_choice_context(engine, actor="A", stack_ref=stack_ref, stack_controller="A", stack_label=item.label)
            prep = handler.prepare(bound_effect, ctx)
            self.assertEqual((target_ench.ref,), prep.request.choice.legal_refs)
            cont = _make_continuation(stack_ref, "A", bound_effect, note="Astelli Reclaimer")
            completion = handler.complete(cont, {"card": target_ench.ref}, ctx.query)
            self.assertEqual(1, len(completion.prepend_effects))

            returned_ref = astelli_rules.apply_etb_mana_spent_return(
                engine,
                {
                    **dict(completion.prepend_effects[0]),
                    "_runtime_source": {
                        "stack_ref": stack_ref,
                        "object_id": src.object_id,
                        "logical_object_id": src.logical_object_id,
                        "card_ref": src.ref,
                    },
                },
                actor="A",
            )
            self.assertIsNotNone(returned_ref)
            after = engine.state.cards[target_ench.object_id]
            self.assertEqual("battlefield", after.zone)
            self.assertEqual("A", after.controller)
            self.assertNotEqual(prior_logical_id, after.logical_object_id)  # CR 400.7 new object identity
            engine.state.stack.remove(item)

            self.checkpoint(game)
            self.assertEqual(
                authoritative_state_hash(engine.state),
                authoritative_state_hash(self.replay(game, load=True).state),
            )
        finally:
            engine.semantic_program_is_current_trusted = orig_trust
            self._restore_db(engine, orig_db, orig_test_db)

    def test_p1_26_astelli_reclaimer_cr608_2b_revalidation_fizzles_when_moved_or_invalid(self):
        game, engine, orig_db, orig_test_db = self._setup_session(26013)
        orig_trust = self._trust_override(engine)
        try:
            rec = self.pinned_db.lookup("Astelli Reclaimer", fuzzy=False)
            self._clear_zone(engine, "A", "graveyard")
            src = self.add(engine, "Astelli Reclaimer", seat="A", zone="battlefield", ref="AR-2")
            target_ench = self.add(engine, "Phyrexian Tyranny", seat="A", zone="graveyard", ref="GY-PT-2")
            big_ench = self.add(engine, "Doubling Season", seat="A", zone="graveyard", ref="GY-DS-2")
            prog = self._register_astelli_program(engine, rec.oracle_id)
            stack_ref = engine._next_ref("S")
            item = StackItem(
                stack_id=engine._stable_runtime_id("stack", stack_ref),
                ref=stack_ref,
                kind="triggered_ability",
                controller="A",
                label="Astelli Reclaimer",
                source_object_id=src.object_id,
                semantic_key=prog.key,
                context={"event": astelli_rules.EVENT, "mana_spent_total": 3, "currently_resolving": True},
            )
            engine.state.stack.append(item)
            rt = {
                "stack_ref": stack_ref,
                "object_id": src.object_id,
                "logical_object_id": src.logical_object_id,
                "card_ref": src.ref,
            }
            # MV 5 > X=3 -> fizzles cleanly.
            self.assertIsNone(
                astelli_rules.apply_etb_mana_spent_return(
                    engine,
                    {"op": astelli_rules.EFFECT_OP, astelli_rules.APPLY_FIELD: 1, "card": big_ench.ref, "_runtime_source": rt},
                    actor="A",
                )
            )
            self.assertEqual("graveyard", big_ench.zone)
            # Exile target in response -> CR 608.2b fizzle.
            from quorune.zone_transitions import ZoneTransitionOwner

            ZoneTransitionOwner(engine).move_card(target_ench.object_id, "exile", reason="graveyard hate")
            self.assertIsNone(
                astelli_rules.apply_etb_mana_spent_return(
                    engine,
                    {"op": astelli_rules.EFFECT_OP, astelli_rules.APPLY_FIELD: 1, "card": target_ench.ref, "_runtime_source": rt},
                    actor="A",
                )
            )
            self.assertEqual("exile", target_ench.zone)
            engine.state.stack.remove(item)
        finally:
            engine.semantic_program_is_current_trusted = orig_trust
            self._restore_db(engine, orig_db, orig_test_db)

    def test_p1_26_astelli_reclaimer_multiplayer_privacy_and_wrong_owner_or_actor_rejected(self):
        game, engine, orig_db, orig_test_db = self._setup_session(26014, player_count=4)
        orig_trust = self._trust_override(engine)
        try:
            rec = self.pinned_db.lookup("Astelli Reclaimer", fuzzy=False)
            self._clear_zone(engine, "A", "graveyard")
            self._clear_zone(engine, "C", "graveyard")
            src = self.add(engine, "Astelli Reclaimer", seat="A", zone="battlefield", ref="AR-MP")
            own_ring = self.add(engine, "Sol Ring", seat="A", zone="graveyard", ref="GY-A-RING")
            opp_ring = self.add(engine, "Sol Ring", seat="C", zone="graveyard", ref="GY-C-RING")
            prog = self._register_astelli_program(engine, rec.oracle_id)
            stack_ref = engine._next_ref("S")
            item = StackItem(
                stack_id=engine._stable_runtime_id("stack", stack_ref),
                ref=stack_ref,
                kind="triggered_ability",
                controller="A",
                label="Astelli Reclaimer",
                source_object_id=src.object_id,
                semantic_key=prog.key,
                context={"event": astelli_rules.EVENT, "mana_spent_total": 3, "currently_resolving": True},
            )
            engine.state.stack.append(item)

            # Opponent's graveyard card is NOT eligible.
            self.assertEqual([own_ring.ref], [c.ref for c in astelli_rules.legal_graveyard_targets(engine, "A", 3)])

            handler = EtbManaSpentReturnChoiceHandler()
            bound_effect = {**astelli_rules.instruction(), "_max_mana_value": 3, "_legal_refs": (own_ring.ref,)}
            for wrong in ("B", "C", "D"):
                with self.assertRaises(SemanticChoiceError):
                    handler.prepare(bound_effect, _make_choice_context(
                        engine, actor=wrong, stack_ref=stack_ref, stack_controller="A", stack_label=item.label,
                    ))
            prep = handler.prepare(bound_effect, _make_choice_context(
                engine, actor="A", stack_ref=stack_ref, stack_controller="A", stack_label=item.label,
            ))
            for forbidden in ("hand", "library"):
                self.assertNotIn(forbidden, prep.request.public_context)
            cont = _make_continuation(stack_ref, "A", bound_effect, note="Astelli Reclaimer")
            with self.assertRaises(SemanticChoiceError):
                handler.complete(cont, {"card": opp_ring.ref}, _make_choice_query(engine))
            # Direct apply rejects opponent's card ref cleanly.
            self.assertIsNone(
                astelli_rules.apply_etb_mana_spent_return(
                    engine,
                    {
                        "op": astelli_rules.EFFECT_OP,
                        astelli_rules.APPLY_FIELD: 1,
                        "card": opp_ring.ref,
                        "_runtime_source": {
                            "stack_ref": stack_ref,
                            "object_id": src.object_id,
                            "logical_object_id": src.logical_object_id,
                            "card_ref": src.ref,
                        },
                    },
                    actor="A",
                )
            )
            self.assertEqual("graveyard", opp_ring.zone)
            engine.state.stack.remove(item)
        finally:
            engine.semantic_program_is_current_trusted = orig_trust
            self._restore_db(engine, orig_db, orig_test_db)

    def test_p1_26_astelli_reclaimer_negative_or_bool_mana_spent_fails_closed(self):
        for bad_value in (-1, True, False, "3", 2.5):
            with self.subTest(bad_value=bad_value):
                item = SimpleNamespace(context={"mana_spent_total": bad_value})
                with self.assertRaises(ValueError):
                    astelli_rules.resolve_entry_mana_spent_total(None, item)


if __name__ == "__main__":
    unittest.main()
