"""Focused neutral tests for attack-triggered free instant-or-sorcery hand casts."""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
import scenario_protocol_fixture as scenario
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.carddb import CardDatabase
from quorune.compiler.free_hand_spell_attack_templates import (
    free_hand_spell_attack_body,
    free_hand_spell_attack_result,
    free_hand_spell_attack_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap
from quorune.rules import free_hand_spell_attack as owner
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import coordination_facts, public_selection
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime import effect_handlers
from quorune.semantics import SemanticProgram, SemanticRegistry
from quorune.effect_runtime import damage_life_and_turns
from scripts.build_test_database import build_fixture_database
import test_bound_effect_programs as compiler_controls
import test_public_condition_self_replacements as controls
from native_database_fixture import finish_bound_native_database, native_database_teardown


EXACT_BODY = "you may cast an instant or sorcery spell from your hand without paying its mana cost."
EXACT_TRIGGER = (
    "Whenever this creature attacks, "
    "you may cast an instant or sorcery spell from your hand without paying its mana cost."
)
CAPABILITY = "casting.resolution.fixed_bounded_hand"


def _make_binding(
    *,
    event: str = owner.EVENT,
    active_zone: str = owner.ACTIVE_ZONE,
    variant: str = owner.VARIANT,
    event_condition=None,
    body: str = EXACT_BODY,
):
    return SimpleNamespace(
        event=SimpleNamespace(value=event),
        active_zone=active_zone,
        variant=variant,
        event_condition=(
            dict(owner.SOURCE_ATTACK_CONDITION)
            if event_condition is None
            else event_condition
        ),
        body=body,
    )


def _make_program(registry: CapabilityRegistry, **overrides) -> SemanticProgram:
    deps = list(overrides.pop("capability_dependencies", owner.DEPENDENCIES))
    closure = overrides.pop(
        "capability_closure",
        registry.closure(deps, profile="commander_review").to_dict(),
    )
    defaults = {
        "key": "test:free-hand-spell-attack",
        "oracle_id": "test-oracle-id",
        "ability_id": "front:n1",
        "version": 1,
        "label": "Attack free instant or sorcery hand cast",
        "active_zone": owner.ACTIVE_ZONE,
        "event": owner.EVENT,
        "event_condition": dict(owner.SOURCE_ATTACK_CONDITION),
        "effects": [owner.free_hand_spell_attack_effect()],
        "handlers": [],
        "target_schema": None,
        "cost_schema": None,
        "trigger_limit": None,
        "destination": None,
        "trust_level": "trusted",
        "requires_arbiter": False,
        "capability_dependencies": deps,
        "capability_closure": closure,
        "coverage": [CURRENT_ABILITY_FRAGMENT_COVERAGE, *owner.CORE_MECHANICS],
        "tests": ["tests.test_free_hand_spell_attack"],
        "provenance": {
            "template_id": owner.TEMPLATE,
            "source_oracle_hash": "0" * 64,
            "source_rulings_hash": "1" * 64,
            "authored_by": "test-suite",
            "review_status": "reviewed",
        },
    }
    defaults.update(overrides)
    return SemanticProgram(**defaults)


@contextmanager
def _hub_hooks():
    """Patch the exact minimal hub hook sites in-process without modifying shared files."""
    orig_prepare = public_selection._prepare_special_public_choice
    orig_complete = public_selection.PublicObjectChoiceHandler.complete
    orig_options = coordination_facts.SemanticChoiceFactsQueryMixin._semantic_choice_authorized_cast_options
    orig_handlers = dict(damage_life_and_turns.HANDLERS)
    orig_domain_caps = effect_handlers._domain_capabilities

    def _patched_prepare(effect, context):
        if owner.FIELD in effect:
            return owner.prepare_free_hand_spell_attack(effect, context)
        return orig_prepare(effect, context)

    def _patched_complete(self, continuation, response, query):
        if owner.FIELD in continuation.effect:
            return owner.complete_free_hand_spell_attack(continuation, response, query)
        return orig_complete(self, continuation, response, query)

    def _patched_options(self, actor, effect, source_ref, stack_item=None):
        if isinstance(effect, (dict, FrozenMap)) or hasattr(effect, "get"):
            if owner.FIELD in effect:
                return owner.free_hand_spell_attack_options(
                    self, item=stack_item, actor=actor, effect=effect,
                )
        return orig_options(self, actor, effect, source_ref, stack_item=stack_item)

    def _patched_domain_caps(operation):
        if operation == owner.OPERATION:
            return owner.DEPENDENCIES
        return orig_domain_caps(operation)

    # Also register the domain operation contract in-memory for DomainEffectIntent lowering.
    from quorune import effect_contracts
    orig_contracts = effect_contracts.EFFECT_FAMILY_CONTRACTS
    patched_contracts = []
    for contract in orig_contracts:
        if contract.semantic_family == "damage-life-and-turns.v1":
            from dataclasses import replace
            patched_contracts.append(
                replace(contract, operations=frozenset({*contract.operations, owner.OPERATION}))
            )
        else:
            patched_contracts.append(contract)

    patched_handlers = {
        **orig_handlers,
        owner.OPERATION: owner.execute_free_hand_spell_attack,
    }

    with (
        patch.object(public_selection, "_prepare_special_public_choice", side_effect=_patched_prepare),
        patch.object(
            public_selection.PublicObjectChoiceHandler,
            "complete",
            autospec=True,
            side_effect=_patched_complete,
        ),
        patch.object(
            coordination_facts.SemanticChoiceFactsQueryMixin,
            "_semantic_choice_authorized_cast_options",
            autospec=True,
            side_effect=_patched_options,
        ),
        patch.object(damage_life_and_turns, "HANDLERS", patched_handlers),
        patch.object(effect_handlers, "_domain_capabilities", side_effect=_patched_domain_caps),
        patch.object(effect_contracts, "EFFECT_FAMILY_CONTRACTS", tuple(patched_contracts)),
    ):
        # Refresh derived contract lookup cache if present.
        if hasattr(effect_contracts, "effect_operation_contracts"):
            if hasattr(effect_contracts.effect_operation_contracts, "cache_clear"):
                effect_contracts.effect_operation_contracts.cache_clear()
        try:
            yield
        finally:
            if hasattr(effect_contracts, "effect_operation_contracts"):
                if hasattr(effect_contracts.effect_operation_contracts, "cache_clear"):
                    effect_contracts.effect_operation_contracts.cache_clear()


class FreeHandSpellAttackModelAndTemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def test_reused_capabilities_are_trusted_across_all_profiles(self):
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                closure = self.registry.closure(owner.DEPENDENCIES, profile=profile).to_dict()
                self.assertTrue(closure["trusted"], closure)
                self.assertEqual([], closure["blockers"])

    def test_closed_spec_roundtrip_and_invalid_inputs_fail_closed(self):
        spec = owner.FreeHandSpellAttackSpec()
        effect = spec.effect()
        encoded = json.loads(json.dumps(effect))
        self.assertEqual(effect, owner.FreeHandSpellAttackSpec.from_effect(encoded).effect())
        self.assertEqual(owner.DEPENDENCIES, owner.free_hand_spell_attack_node_capabilities((effect,), None))
        with self.assertRaises(FrozenInstanceError):
            spec.origin = "graveyard"

        for bad in (
            {**effect, "player": "B"},
            {**effect, "op": "cast"},
            {**effect, "extra": 1},
            {**effect, owner.FIELD: {**effect[owner.FIELD], "schema_version": True}},
            {**effect, owner.FIELD: {**effect[owner.FIELD], "schema_version": 2}},
            {**effect, owner.FIELD: {**effect[owner.FIELD], "origin": "graveyard"}},
            {**effect, owner.FIELD: {**effect[owner.FIELD], "optional": False}},
            {**effect, owner.FIELD: {**effect[owner.FIELD], "spell_types": ["sorcery", "instant"]}},
            {**effect, owner.FIELD: {**effect[owner.FIELD], "spell_types": ["creature"]}},
            {**effect, owner.FIELD: {**effect[owner.FIELD], "spell_types": []}},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises((ValueError, TypeError)):
                    owner.FreeHandSpellAttackSpec.from_effect(bad)

        self.assertEqual((), owner.free_hand_spell_attack_node_capabilities((effect,), {"count": 1}))
        self.assertEqual(
            (),
            owner.free_hand_spell_attack_node_capabilities(
                (owner.free_hand_spell_attack_effect(spell_types=("instant",)),),
                None,
            ),
        )

    def test_exact_template_body_and_binding_adapter_fail_closed_on_neighbors(self):
        compiled = free_hand_spell_attack_template(EXACT_TRIGGER)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(owner.TEMPLATE, template_id)
        self.assertEqual((owner.free_hand_spell_attack_effect(),), effects)
        self.assertIsNone(target_schema)
        self.assertEqual(owner.CORE_MECHANICS, mechanics)
        self.assertEqual(compiled, free_hand_spell_attack_body(EXACT_BODY))
        self.assertIsNone(free_hand_spell_attack_template(EXACT_TRIGGER, source_is_permanent=False))

        for rejected in (
            EXACT_TRIGGER.replace("you may cast", "you cast"),
            EXACT_TRIGGER.replace("an instant or sorcery spell", "a spell"),
            EXACT_TRIGGER.replace("an instant or sorcery spell", "a creature spell"),
            EXACT_TRIGGER.replace("an instant or sorcery spell", "an instant spell"),
            EXACT_TRIGGER.replace("an instant or sorcery spell", "a sorcery spell"),
            EXACT_TRIGGER.replace("from your hand", "from your graveyard"),
            EXACT_TRIGGER.replace("without paying its mana cost", "with mana value 3 or less without paying its mana cost"),
            EXACT_TRIGGER.replace("attacks,", "attacks and isn't blocked,"),
            EXACT_TRIGGER.replace("this creature", "equipped creature"),
            EXACT_TRIGGER + " Draw a card.",
        ):
            with self.subTest(rejected=rejected):
                self.assertIsNone(free_hand_spell_attack_template(rejected))

        result = free_hand_spell_attack_result(_make_binding(), EXACT_BODY)
        self.assertEqual((compiled, True), result)
        self.assertIsNone(free_hand_spell_attack_result(_make_binding(event="step.begin"), EXACT_BODY))
        self.assertIsNone(free_hand_spell_attack_result(_make_binding(active_zone="graveyard"), EXACT_BODY))
        self.assertIsNone(free_hand_spell_attack_result(_make_binding(variant="equipped_creature_attacks"), EXACT_BODY))
        self.assertIsNone(free_hand_spell_attack_result(_make_binding(event_condition={"field": "card", "op": "eq", "value": "$other"}), EXACT_BODY))
        self.assertIsNone(free_hand_spell_attack_result(_make_binding(), "Draw a card."))

    def test_runtime_dependencies_and_capability_withdrawal_fail_closed(self):
        valid = _make_program(self.registry)
        self.assertEqual(owner.DEPENDENCIES, owner.free_hand_spell_attack_runtime_dependencies(valid))
        self.assertTrue(owner.is_free_hand_spell_attack_program(valid))

        from quorune.rules.trigger_limits import trigger_limit_capabilities

        limit = {"schema_version": 1, "kind": "once_per_turn"}
        limit_caps = list(trigger_limit_capabilities(limit))
        for bad in (
            _make_program(self.registry, event="step.begin"),
            _make_program(self.registry, active_zone="hand"),
            _make_program(self.registry, event_condition={"field": "card", "op": "eq", "value": "$context.card"}),
            _make_program(self.registry, target_schema={"count": 1}),
            _make_program(self.registry, cost_schema={"tap_source": True}),
            _make_program(
                self.registry,
                trigger_limit=limit,
                capability_dependencies=[*owner.DEPENDENCIES, *limit_caps],
            ),
            _make_program(self.registry, coverage=[owner.MECHANIC]),
            _make_program(self.registry, coverage=[CURRENT_ABILITY_FRAGMENT_COVERAGE]),
            _make_program(self.registry, coverage=[CURRENT_ABILITY_FRAGMENT_COVERAGE, owner.MECHANIC, "intervening_condition"]),
        ):
            with self.subTest(bad_key=bad.event, zone=bad.active_zone, coverage=bad.coverage):
                self.assertFalse(owner.is_free_hand_spell_attack_program(bad))
                with self.assertRaises(ValueError):
                    owner.free_hand_spell_attack_runtime_dependencies(bad)

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        target = next(row for row in raw["capabilities"] if row["id"] == CAPABILITY)
        target.update(status="blocked", blockers=["hand free cast withdrawn"])
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified(self.registry.evidence_fingerprint)
        closure = withdrawn.closure(owner.DEPENDENCIES, profile="commander_review").to_dict()
        self.assertFalse(closure["trusted"])
        self.assertTrue(closure["blockers"])


class FreeHandSpellAttackRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = controls.PublicConditionSelfReplacementTests.session
    start = controls.PublicConditionSelfReplacementTests.start
    add = controls.PublicConditionSelfReplacementTests.add
    prepare = controls.PublicConditionSelfReplacementTests.prepare
    checkpoint = controls.PublicConditionSelfReplacementTests.checkpoint
    resolve = controls.PublicConditionSelfReplacementTests.resolve
    replay = controls.PublicConditionSelfReplacementTests.replay
    binding = controls.PublicConditionSelfReplacementTests.binding
    priority = controls.PublicConditionSelfReplacementTests.priority
    cast = controls.PublicConditionSelfReplacementTests.cast
    reject = controls.PublicConditionSelfReplacementTests.reject
    advance = controls.PublicConditionSelfReplacementTests.advance

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        base_fixture = ROOT / "tests/fixtures/bound-effect-program-cards.json"
        base_data = json.loads(base_fixture.read_text(encoding="utf-8"))
        template_card = next(
            row for row in base_data["cards"] if row["name"] == "Generic Bound Body"
        )
        synthetic_source = {
            **template_card,
            "oracle_id": "11111111-1111-4111-8111-11111111f001",
            "name": "Generic Attack Free Spell Source",
            "mana_cost": "{3}{U}",
            "cmc": 4.0,
            "type_line": "Creature — Wizard",
            "oracle_text": EXACT_TRIGGER,
            "power": "3",
            "toughness": "3",
            "colors": ["U"],
            "color_identity": ["U"],
        }
        source_fixture = Path(cls.temp.name) / "synthetic-source.json"
        source_fixture.write_text(
            json.dumps({**base_data, "cards": [synthetic_source], "rulings": []}),
            encoding="utf-8",
        )
        path = Path(cls.temp.name) / "free-hand-spell-attack.sqlite3"
        build_fixture_database(
            [
                base_fixture,
                ROOT / "tests/fixtures/bounded-hand-cast-cards.json",
                source_fixture,
            ],
            path,
        )
        finish_bound_native_database(cls, path, deck_name="Free hand spell attack")
        cls.card_names_by_role = cls._resolve_fixture_roles()
        cls.card_names_by_role["attack_source"] = "Generic Attack Free Spell Source"

    tearDownClass = native_database_teardown(temporary_attribute="temp")

    @classmethod
    def _resolve_fixture_roles(cls) -> dict[str, str]:
        rows = cls.db.connection.execute(
            "SELECT name, type_line, mana_cost, oracle_text FROM cards"
        ).fetchall()
        roles: dict[str, str] = {}
        for name, type_line, mana_cost, text in rows:
            tl = (type_line or "").casefold()
            ot = (text or "").casefold()
            if "creature" in tl and "noncreature spells cost {1} more" in ot:
                roles["tax_creature"] = name
            elif "enchantment" in tl and "can't cast more than one spell each turn" in ot:
                roles["one_spell_rule"] = name
            elif "instant" in tl and "destroy target artifact or enchantment" in ot and "{1}{w}" in (mana_cost or "").casefold():
                roles["target_artifact_instant"] = name
            elif "sorcery" in tl and "as an additional cost to cast this spell, discard two cards" in ot:
                roles["discard_two_sorcery"] = name
            elif "instant" in tl and "kicker {1}{u}" in ot:
                roles["kicker_instant"] = name
            elif "sorcery" in tl and "mana value" not in ot and "target opponent discards a card and loses 1 life" in ot:
                roles["generic_sorcery"] = name
            elif "instant" in tl and "target player draws two cards and loses 2 life" in ot:
                roles["generic_instant"] = name
            elif "instant" in tl and "put a flying counter on it" in ot:
                roles["privacy_instant"] = name
            elif "creature" in tl and name == "Generic Bound Body":
                roles["attacker_body"] = name
            elif "land" in tl and name == "Forest":
                roles["basic_land"] = name
        required = {
            "tax_creature",
            "one_spell_rule",
            "target_artifact_instant",
            "discard_two_sorcery",
            "kicker_instant",
            "generic_sorcery",
            "generic_instant",
            "privacy_instant",
            "attacker_body",
            "basic_land",
        }
        missing = sorted(required - roles.keys())
        if missing:
            raise AssertionError(f"Missing neutral fixture roles: {missing}")
        return roles

    def _register_attack_trigger(self, game, source_card):
        from quorune.card_programs.validation import card_source_hashes

        record = self.db.lookup(source_card.printed_name, fuzzy=False)
        oracle_hash, rulings_hash = card_source_hashes(self.db, record)
        program = _make_program(
            self.registry,
            key=f"semantic:{record.oracle_id}:attack-free-hand",
            oracle_id=record.oracle_id,
            label="Whenever this creature attacks, cast an instant or sorcery spell from hand for free.",
            provenance={
                "template_id": owner.TEMPLATE,
                "source_oracle_hash": oracle_hash,
                "source_rulings_hash": rulings_hash,
                "authored_by": "test-suite",
                "review_status": "reviewed",
            },
        )
        game.engine.semantics.put(program)
        return program

    def _push_resolving_attack_trigger(self, game, source_card, program, *, controller="A"):
        from quorune.model import StackItem

        item = StackItem(
            stack_id=f"stack-attack-free-{len(game.state.stack) + 1}",
            ref=f"stack:attack-free-{len(game.state.stack) + 1}",
            controller=controller,
            kind="triggered_ability",
            label=program.label,
            card_object_id=source_card.object_id,
            source_object_id=source_card.object_id,
            semantic_key=program.key,
            context={
                "event": owner.EVENT,
                "source": source_card.ref,
                "card": source_card.ref,
                "currently_resolving": True,
            },
        )
        game.state.stack.append(item)
        return item

    def _make_query(self, game, item, effect, *, actor="A"):
        class _ChoiceQuery:
            @property
            def active_seats(self):
                return game.engine.active_seats

            def authorized_cast_options(self):
                return game.engine._semantic_choice_authorized_cast_options(
                    actor, effect, item.context.get("source"), item,
                )

        return _ChoiceQuery()

    def _prepare_choice(self, game, item, *, actor="A"):
        from quorune.semantic_choices.context import SemanticChoiceContext

        effect = FrozenMap(owner.free_hand_spell_attack_effect(player=actor))
        query = self._make_query(game, item, effect, actor=actor)
        ctx = SemanticChoiceContext(
            actor=actor,
            stack_ref=item.ref,
            stack_controller=item.controller,
            stack_label=item.label,
            source_ref=item.context.get("source"),
            card_ref=item.context.get("card"),
            semantic_program_id=item.semantic_key,
            semantic_program_version=1,
            query=query,
        )
        return owner.prepare_free_hand_spell_attack(effect, ctx), query

    def _accept_choice_via_engine(self, game, item, preparation, response, *, actor="A"):
        from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceFrame

        frame = SemanticChoiceFrame(
            semantic_program_id=item.semantic_key,
            semantic_program_version=1,
            stack_object=item.ref,
            instruction_pointer=0,
            controller=item.controller,
        )
        cont = SemanticChoiceContinuation(
            handler_id="choice.public.objects-then.v1",
            handler_version=1,
            stack_ref=item.ref,
            effect=preparation.continuation_effect,
            remaining=(),
            destination=None,
            note=item.label,
            semantic_frame=frame,
        )
        query = self._make_query(game, item, preparation.continuation_effect, actor=actor)
        return owner.complete_free_hand_spell_attack(cont, response, query)

    def _setup_attack_scenario(self, seed: int, *, mana: dict[str, int] | None = None):
        game = self.start(seed)
        attacker = self.add(game.engine, self.card_names_by_role["attack_source"], seat="A", ref="attack-source-a")
        attacker.acquired_control_turn_count = -1
        program = self._register_attack_trigger(game, attacker)
        self.prepare(game, mana=mana or {k: 0 for k in "CWUBRG"})
        self.checkpoint(game)
        return game, attacker, program

    def test_positive_instant_and_sorcery_cast_ignore_combat_timing_and_respect_privacy(self):
        for role, target_ref in (
            ("generic_instant", "A"),
            ("generic_sorcery", "B"),
        ):
            with self.subTest(role=role):
                game, attacker, program = self._setup_attack_scenario(940100 + (role == "generic_sorcery"))
                spell = self.add(game.engine, self.card_names_by_role[role], seat="A", zone="hand", ref=f"hand-{role}")
                creature_in_hand = self.add(game.engine, self.card_names_by_role["attacker_body"], seat="A", zone="hand", ref="hand-creature-ineligible")
                land_in_hand = self.add(game.engine, self.card_names_by_role["basic_land"], seat="A", zone="hand", ref="hand-land-ineligible")
                sentinel = self.add(game.engine, self.card_names_by_role["privacy_instant"], seat="A", zone="hand", ref="sentinel-private-hand-token")
                foreign = self.add(game.engine, self.card_names_by_role["generic_instant"], seat="C", zone="hand", ref="foreign-hand-spell")

                with _hub_hooks():
                    item = self._push_resolving_attack_trigger(game, attacker, program)
                    prep, _ = self._prepare_choice(game, item)
                    self.assertIsNotNone(prep.request)
                    ctx = prep.request.public_context
                    options = ctx["cast_options"]
                    offered_refs = {opt["card"] for opt in options}
                    self.assertIn(spell.ref, offered_refs)
                    self.assertIn(sentinel.ref, offered_refs)
                    self.assertNotIn(creature_in_hand.ref, offered_refs)
                    self.assertNotIn(land_in_hand.ref, offered_refs)
                    self.assertNotIn(foreign.ref, offered_refs)

                    # Multiplayer hidden-info privacy: opponents must not see controller's hand cards.
                    for seat in ("B", "C", "D"):
                        packet_text = json.dumps(game.packet(f"pilot:{seat}", full=True))
                        self.assertNotIn(sentinel.ref, packet_text)
                        self.assertNotIn(spell.ref, packet_text)
                        self.assertNotIn(foreign.ref, packet_text if seat != "C" else "___none___")
                    spectator_text = json.dumps(game.packet("spectator", full=True))
                    self.assertNotIn(sentinel.ref, spectator_text)
                    self.assertNotIn(spell.ref, spectator_text)

                    # Execute the free cast atomically without paying mana.
                    option = next(opt for opt in options if opt["card"] == spell.ref)
                    response = {
                        "choice": "cast",
                        "cast": {
                            "card": spell.ref,
                            "cost_option": option["id"],
                            "targets": [target_ref],
                        },
                    }
                    completion = self._accept_choice_via_engine(game, item, prep, response)
                    self.assertEqual(1, len(completion.intents))
                    intent = completion.intents[0]
                    self.assertEqual(owner.OPERATION, intent.operation)
                    owner.execute_free_hand_spell_attack(
                        game.engine,
                        intent.effect,
                        actor="A",
                        operation=intent.operation,
                        reason=intent.reason,
                    )
                    self.assertEqual("stack", game.state.cards[spell.object_id].zone)
                    self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                    self.assertEqual("hand", game.state.cards[sentinel.object_id].zone)
                    self.assertEqual("hand", game.state.cards[creature_in_hand.object_id].zone)

    def test_decline_and_no_legal_targets_leave_hand_unchanged(self):
        game, attacker, program = self._setup_attack_scenario(940110)
        untargetable = self.add(game.engine, self.card_names_by_role["target_artifact_instant"], seat="A", zone="hand", ref="no-legal-target")
        self.add(game.engine, self.card_names_by_role["attacker_body"], seat="A", zone="hand", ref="creature-only")

        with _hub_hooks():
            item = self._push_resolving_attack_trigger(game, attacker, program)
            prep, _ = self._prepare_choice(game, item)
            self.assertIsNone(prep.request)
            self.assertIsNotNone(prep.auto_continue)
            self.assertEqual("hand", game.state.cards[untargetable.object_id].zone)

            legal_spell = self.add(game.engine, self.card_names_by_role["generic_instant"], seat="A", zone="hand", ref="decline-target-spell")
            prep2, _ = self._prepare_choice(game, item)
            self.assertIsNotNone(prep2.request)
            completion = self._accept_choice_via_engine(game, item, prep2, {"choice": "decline"})
            self.assertEqual((), completion.intents)
            self.assertEqual("hand", game.state.cards[legal_spell.object_id].zone)

    def test_wrong_actor_tampered_payload_and_rollback_preserve_state_hash(self):
        game = self.start(940120)
        attacker = self.add(game.engine, self.card_names_by_role["attack_source"], seat="A", ref="attack-source-a")
        attacker.acquired_control_turn_count = -1
        program = self._register_attack_trigger(game, attacker)
        spell = self.add(game.engine, self.card_names_by_role["generic_instant"], seat="A", zone="hand", ref="rollback-spell")
        self.prepare(game, mana={k: 0 for k in "CWUBRG"})
        item = self._push_resolving_attack_trigger(game, attacker, program)
        self.checkpoint(game)
        checkpoint_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(checkpoint_hash, authoritative_state_hash(replayed.state))
        with _hub_hooks():
            prep, _ = self._prepare_choice(game, item)
            option = next(opt for opt in prep.request.public_context["cast_options"] if opt["card"] == spell.ref)

            # Wrong actor rejected in prepare and options.
            with self.assertRaises(SemanticChoiceError):
                self._prepare_choice(game, item, actor="B")
            with self.assertRaises(GameRuleError):
                owner.free_hand_spell_attack_options(
                    game.engine, item=item, actor="B", effect=owner.free_hand_spell_attack_effect(player="B"),
                )

            # Internal and forged fields rejected cleanly.
            for bad_cast in (
                {"card": spell.ref, "cost_option": option["id"], "free": True},
                {"card": spell.ref, "cost_option": option["id"], "_mana_payment_id": "forged"},
            ):
                with self.subTest(bad_cast=bad_cast):
                    with self.assertRaises(SemanticChoiceError):
                        self._accept_choice_via_engine(
                            game, item, prep, {"choice": "cast", "cast": bad_cast},
                        )

            bad_origin = self._accept_choice_via_engine(
                game,
                item,
                prep,
                {"choice": "cast", "cast": {"card": spell.ref, "cost_option": option["id"], "from": "graveyard"}},
            ).intents[0]
            before_bad_origin_hash = authoritative_state_hash(game.state)
            with self.assertRaises(GameRuleError):
                owner.execute_free_hand_spell_attack(
                    game.engine, bad_origin.effect, actor="A", operation=bad_origin.operation, reason=bad_origin.reason,
                )
            self.assertEqual(before_bad_origin_hash, authoritative_state_hash(game.state))

            completion = self._accept_choice_via_engine(
                game,
                item,
                prep,
                {"choice": "cast", "cast": {"card": spell.ref, "cost_option": option["id"], "targets": ["A"]}},
            )
            intent = completion.intents[0]
            before_hash = authoritative_state_hash(game.state)

            # Rollback on failure inside commit transaction leaves authoritative_state_hash untouched.
            real_cast = game.engine._cast

            def fail_after_cast(*args, **kwargs):
                real_cast(*args, **kwargs)
                raise GameRuleError("Injected in-transaction cast failure")

            with patch.object(game.engine, "_cast", side_effect=fail_after_cast):
                with self.assertRaises(GameRuleError):
                    owner.execute_free_hand_spell_attack(
                        game.engine, intent.effect, actor="A", operation=intent.operation, reason=intent.reason,
                    )
            self.assertEqual(before_hash, authoritative_state_hash(game.state))
            self.assertEqual("hand", game.state.cards[spell.object_id].zone)

    def test_tax_effect_mandatory_additional_cost_and_rule_of_law_enforced(self):
        # 1) Tax creature increases cost even when casting without paying mana cost.
        game, attacker, program = self._setup_attack_scenario(940130, mana={k: 0 for k in "CWUBRG"})
        self.add(game.engine, self.card_names_by_role["tax_creature"], seat="B", ref="tax-b")
        spell = self.add(game.engine, self.card_names_by_role["generic_instant"], seat="A", zone="hand", ref="taxed-spell")
        with _hub_hooks():
            item = self._push_resolving_attack_trigger(game, attacker, program)
            prep, _ = self._prepare_choice(game, item)
            self.assertIsNone(prep.request)
            self.assertEqual("hand", game.state.cards[spell.object_id].zone)

        # 2) Mandatory discard additional cost blocks cast when fewer than 2 other cards in hand.
        game2, attacker2, program2 = self._setup_attack_scenario(940131)
        discard_sorc = self.add(game2.engine, self.card_names_by_role["discard_two_sorcery"], seat="A", zone="hand", ref="discard-sorc")
        self.add(game2.engine, self.card_names_by_role["basic_land"], seat="A", zone="hand", ref="only-one-spare")
        with _hub_hooks():
            item2 = self._push_resolving_attack_trigger(game2, attacker2, program2)
            prep2, _ = self._prepare_choice(game2, item2)
            self.assertIsNone(prep2.request)
            self.assertEqual("hand", game2.state.cards[discard_sorc.object_id].zone)

        # 3) Static cast prohibition (one spell per turn) suppresses offers after first spell.
        game3 = self.start(940132)
        attacker3 = self.add(game3.engine, self.card_names_by_role["attack_source"], seat="A", ref="attack-source-a")
        attacker3.acquired_control_turn_count = -1
        program3 = self._register_attack_trigger(game3, attacker3)
        self.add(game3.engine, self.card_names_by_role["one_spell_rule"], seat="B", ref="prohibition-b")
        first = self.add(game3.engine, self.card_names_by_role["generic_instant"], seat="A", zone="hand", ref="first-spell")
        second = self.add(game3.engine, self.card_names_by_role["generic_sorcery"], seat="A", zone="hand", ref="second-spell")
        self.prepare(game3, mana={k: 5 for k in "CWUBRG"})
        self.checkpoint(game3)
        self.cast(game3, first, ["A"])
        self.resolve(game3)
        with _hub_hooks():
            item3 = self._push_resolving_attack_trigger(game3, attacker3, program3)
            prep3, _ = self._prepare_choice(game3, item3)
            self.assertIsNone(prep3.request)
            self.assertEqual("hand", game3.state.cards[second.object_id].zone)

    def test_optional_kicker_offered_alongside_free_base_price(self):
        mana = {k: 0 for k in "CWUBRG"}
        mana.update(C=1, U=1)
        game, attacker, program = self._setup_attack_scenario(940140, mana=mana)
        kicker_spell = self.add(game.engine, self.card_names_by_role["kicker_instant"], seat="A", zone="hand", ref="kicker-hand")
        self.add(game.engine, self.card_names_by_role["attacker_body"], seat="B", ref="bounce-target-b")
        with _hub_hooks():
            item = self._push_resolving_attack_trigger(game, attacker, program)
            prep, _ = self._prepare_choice(game, item)
            self.assertIsNotNone(prep.request)
            kicker_opts = [
                opt
                for opt in prep.request.public_context["cast_options"]
                if opt["card"] == kicker_spell.ref
            ]
            self.assertTrue(any(opt.get("kind") == "kicker" for opt in kicker_opts), kicker_opts)

    def test_mutant_removing_spell_type_filter_is_killed(self):
        game, attacker, program = self._setup_attack_scenario(940150)
        creature_hand = self.add(game.engine, self.card_names_by_role["attacker_body"], seat="A", zone="hand", ref="mutant-creature-hand")
        self.add(game.engine, self.card_names_by_role["generic_instant"], seat="A", zone="hand", ref="mutant-instant-hand")

        def witness():
            with _hub_hooks():
                item = self._push_resolving_attack_trigger(game, attacker, program)
                try:
                    prep, _ = self._prepare_choice(game, item)
                    offered = {opt["card"] for opt in prep.request.public_context["cast_options"]}
                    self.assertNotIn(creature_hand.ref, offered, "creature leaked into instant/sorcery offer")
                finally:
                    game.state.stack.pop()

        witness()
        with patch.object(owner, "_permits_proposed_spell", return_value=True):
            with self.assertRaisesRegex(AssertionError, "creature leaked into instant/sorcery offer"):
                witness()


if __name__ == "__main__":
    unittest.main()
