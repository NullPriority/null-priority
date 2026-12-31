"""Focused neutral tests for enchanted-creature death lesser-MV hand/command entry with delayed Aura reattachment."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.attachment_source_return_model import SOURCE_FIELD
from quorune.carddb import CardDatabase
from quorune.compiler.enchanted_death_lesser_mv_hand_templates import (
    enchanted_death_lesser_mv_hand_body,
    enchanted_death_lesser_mv_hand_result,
    enchanted_death_lesser_mv_hand_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import thaw_value
from quorune.rules import enchanted_death_lesser_mv_hand as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantics import SemanticProgram


TARGET_ORACLE_ID = "5b079914-1302-40b5-8060-7c3e5b6e9eae"
EXACT_BODY = (
    "you may put a creature card you own with lesser mana value "
    "from your hand or from the command zone onto the battlefield. "
    "If you do, return this card to the battlefield attached to that creature "
    "at the beginning of the next end step."
)
EXACT_TRIGGER = f"When enchanted creature dies, {EXACT_BODY}"
PRIVACY_SENTINEL_NAME = "Hidden Canopy Sentinel"


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _make_binding(
    *,
    event: str = owner.EVENT,
    active_zone: str = owner.ACTIVE_ZONE,
    variant: str = owner.VARIANT,
    event_condition=None,
    body: str = EXACT_BODY,
) -> SimpleNamespace:
    return SimpleNamespace(
        event=SimpleNamespace(value=event),
        active_zone=active_zone,
        variant=variant,
        event_condition=(
            owner.enchanted_death_condition()
            if event_condition is None
            else event_condition
        ),
        body=body,
    )


def _make_program(registry, **overrides) -> SemanticProgram:
    deps = list(overrides.pop("capability_dependencies", owner.DEPENDENCIES))
    closure = overrides.pop(
        "capability_closure",
        {
            **registry.closure(owner.REUSED_DEPENDENCIES, profile="commander_review").to_dict(),
            "requested": list(deps),
        },
    )
    defaults = {
        "key": "test:enchanted-death-lesser-mv-hand",
        "oracle_id": TARGET_ORACLE_ID,
        "ability_id": "front:n1",
        "version": 1,
        "label": "Enchanted creature death lesser-MV hand or command entry",
        "active_zone": owner.ACTIVE_ZONE,
        "event": owner.EVENT,
        "event_condition": owner.enchanted_death_condition(),
        "effects": [owner.enchanted_death_lesser_mv_effect()],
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
        "tests": ["tests.test_enchanted_death_lesser_mv_hand"],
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


class EnchantedDeathLesserMvHandUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_reused_capabilities_trusted_across_all_profiles(self) -> None:
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                closure = self.registry.closure(
                    owner.REUSED_DEPENDENCIES, profile=profile
                ).to_dict()
                self.assertTrue(closure["trusted"], closure)
                self.assertEqual([], closure["blockers"])

    def test_oracle_db_record_matches_neutral_template_enchanted_death_lesser_mv_hand(self) -> None:
        try:
            record = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Oracle {TARGET_ORACLE_ID} not present in {self.db_path.name}")
        lines = [line.strip() for line in record.oracle_text.splitlines() if line.strip()]
        self.assertEqual(lines, ["Enchant creature", EXACT_TRIGGER])
        compiled = enchanted_death_lesser_mv_hand_template(
            lines[1],
            card_name=record.name,
            source_is_permanent=True,
        )
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertEqual(effects, (owner.enchanted_death_lesser_mv_effect(),))
        self.assertIsNone(target_schema)
        self.assertEqual(mechanics, owner.CORE_MECHANICS)
        self.assertEqual(
            owner.enchanted_death_lesser_mv_node_capabilities(effects, target_schema),
            owner.DEPENDENCIES,
        )

    def test_template_body_and_binding_adapter_fail_closed_on_neighbors(self) -> None:
        compiled = enchanted_death_lesser_mv_hand_template(
            EXACT_TRIGGER, card_name="Next of Kin", source_is_permanent=True
        )
        self.assertIsNotNone(compiled)
        self.assertEqual(compiled, enchanted_death_lesser_mv_hand_body(EXACT_BODY))
        self.assertEqual(
            compiled,
            enchanted_death_lesser_mv_hand_result(_make_binding(), EXACT_BODY),
        )
        named_trigger = EXACT_TRIGGER.replace("return this card", "return Next of Kin")
        self.assertEqual(
            compiled,
            enchanted_death_lesser_mv_hand_template(
                named_trigger, card_name="Next of Kin", source_is_permanent=True
            ),
        )
        self.assertIsNone(
            enchanted_death_lesser_mv_hand_template(
                named_trigger, card_name="Other Aura", source_is_permanent=True
            )
        )
        self.assertIsNone(
            enchanted_death_lesser_mv_hand_template(EXACT_TRIGGER, source_is_permanent=False)
        )

        for bad_binding in (
            _make_binding(event="permanent.graveyard"),
            _make_binding(active_zone="graveyard"),
            _make_binding(variant="equipped_creature_dies"),
            _make_binding(event_condition={"field": "card", "op": "eq", "value": "$source.ref"}),
            _make_binding(body=EXACT_BODY + " Draw a card."),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(enchanted_death_lesser_mv_hand_result(bad_binding, EXACT_BODY))

        altered_clauses = (
            "",
            EXACT_TRIGGER.replace("enchanted creature dies", "equipped creature dies"),
            EXACT_TRIGGER.replace("you may put", "put"),
            EXACT_TRIGGER.replace("lesser mana value", "equal or lesser mana value"),
            EXACT_TRIGGER.replace("lesser mana value", "greater mana value"),
            EXACT_TRIGGER.replace("lesser mana value", "mana value 3 or less"),
            EXACT_TRIGGER.replace("creature card you own", "permanent card you own"),
            EXACT_TRIGGER.replace("creature card you own", "creature card"),
            EXACT_TRIGGER.replace("from your hand or from the command zone", "from your hand"),
            EXACT_TRIGGER.replace("from your hand or from the command zone", "from your graveyard"),
            EXACT_TRIGGER.replace("onto the battlefield.", "onto the battlefield tapped."),
            EXACT_TRIGGER.replace("If you do, ", "Then "),
            EXACT_TRIGGER.replace("at the beginning of the next end step.", "at the beginning of your end step."),
            EXACT_TRIGGER + " Scry 1.",
        )
        for altered in altered_clauses:
            with self.subTest(altered=altered):
                self.assertIsNone(
                    enchanted_death_lesser_mv_hand_template(
                        altered, card_name="Next of Kin", source_is_permanent=True
                    )
                )

    def test_closed_spec_roundtrip_and_program_mutation_invariants(self) -> None:
        spec = owner.EnchantedDeathLesserMvSpec()
        effect = spec.effect()
        encoded = json.loads(json.dumps(effect))
        self.assertEqual(effect, owner.EnchantedDeathLesserMvSpec.from_effect(encoded).effect())
        with self.assertRaises(FrozenInstanceError):
            spec.optional = False

        for bad_effect in (
            {**effect, "player": "B"},
            {**effect, "op": "reanimate"},
            {**effect, "extra": True},
            {**effect, owner.FIELD: {**effect[owner.FIELD], "schema_version": 2}},
            {**effect, owner.FIELD: {**effect[owner.FIELD], "schema_version": True}},
            {**effect, owner.FIELD: {**effect[owner.FIELD], "optional": False}},
            {**effect, owner.FIELD: {**effect[owner.FIELD], "origins": ["hand", "command"]}},
            {**effect, owner.FIELD: {**effect[owner.FIELD], "origins": ["graveyard"]}},
            {**effect, owner.FIELD: {**effect[owner.FIELD], "origins": ["command"]}},
            {**effect, owner.FIELD: {**effect[owner.FIELD], "origins": []}},
        ):
            with self.subTest(bad_effect=bad_effect):
                with self.assertRaises((ValueError, TypeError)):
                    owner.EnchantedDeathLesserMvSpec.from_effect(bad_effect)

        self.assertEqual((), owner.enchanted_death_lesser_mv_node_capabilities((effect,), {"count": 1}))
        self.assertEqual(
            (),
            owner.enchanted_death_lesser_mv_node_capabilities(
                (owner.enchanted_death_lesser_mv_effect(origins=("hand",)),),
                None,
            ),
        )

        good_program = SimpleNamespace(
            event=owner.EVENT,
            active_zone=owner.ACTIVE_ZONE,
            event_condition=owner.enchanted_death_condition(),
            effects=(effect,),
            handlers=(),
            target_schema=None,
            cost_schema=None,
            trigger_limit=None,
            destination=None,
            coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, *owner.CORE_MECHANICS),
        )
        self.assertEqual(
            owner.enchanted_death_lesser_mv_runtime_dependencies(good_program),
            owner.DEPENDENCIES,
        )
        self.assertTrue(owner.is_enchanted_death_lesser_mv_program(good_program))

        for mutation in (
            {"event": "permanent.graveyard"},
            {"active_zone": "graveyard"},
            {"event_condition": {"field": "card", "op": "eq", "value": "$source.ref"}},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"destination": "hand"},
            {"coverage": (owner.MECHANIC,)},
            {"coverage": (CURRENT_ABILITY_FRAGMENT_COVERAGE, owner.MECHANIC, "intervening_condition")},
        ):
            with self.subTest(mutation=mutation):
                mutated = SimpleNamespace(**{**good_program.__dict__, **mutation})
                with self.assertRaises(ValueError):
                    owner.enchanted_death_lesser_mv_runtime_dependencies(mutated)

    def test_lki_mana_value_capture_and_strict_less_than_validation(self) -> None:
        self.assertTrue(owner.is_public_mana_value(0))
        self.assertTrue(owner.is_public_mana_value(3.0))
        for bad_mv in (None, True, False, -1, float("nan"), float("inf"), "3"):
            with self.subTest(bad_mv=bad_mv):
                self.assertFalse(owner.is_public_mana_value(bad_mv))

        program = SimpleNamespace(
            event=owner.EVENT,
            active_zone=owner.ACTIVE_ZONE,
            event_condition=owner.enchanted_death_condition(),
            effects=(owner.enchanted_death_lesser_mv_effect(),),
            handlers=(),
            target_schema=None,
            cost_schema=None,
            trigger_limit=None,
            destination=None,
            coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, *owner.CORE_MECHANICS),
        )
        aura = SimpleNamespace(
            object_id="obj:aura",
            ref="card:aura",
            logical_object_id="log:aura:1",
            zone="battlefield",
            phased_out=False,
            object_kind="card",
            zone_change_counter=2,
            owner="A",
        )
        good_context = {
            "from": "battlefield",
            "to": "graveyard",
            "attachments": ["card:aura"],
            "card_object_identity": "log:victim:1",
            "mana_value": 4,
        }
        captured = owner.capture_enchanted_death_context(aura, program, owner.EVENT, good_context)
        self.assertEqual(captured[owner.DEATH_MV_CONTEXT_KEY], 4)
        self.assertEqual(captured[SOURCE_FIELD]["object_id"], "obj:aura")
        self.assertEqual(captured[SOURCE_FIELD]["battlefield_counter"], 2)

        # Departure snapshot fallback works when context omits mana_value.
        ctx_no_mv = {k: v for k, v in good_context.items() if k != "mana_value"}
        captured_fallback = owner.capture_enchanted_death_context(
            aura, program, owner.EVENT, ctx_no_mv, departure_characteristics={"mana_value": 5.0}
        )
        self.assertEqual(captured_fallback[owner.DEATH_MV_CONTEXT_KEY], 5.0)

        # Missing LKI mana_value fails closed.
        with self.assertRaises(ValueError):
            owner.capture_enchanted_death_context(aura, program, owner.EVENT, ctx_no_mv)

        # Wrong zone/attachment fails closed.
        with self.assertRaises(ValueError):
            owner.capture_enchanted_death_context(
                aura, program, owner.EVENT, {**good_context, "attachments": ["card:other"]}
            )
        with self.assertRaises(ValueError):
            owner.capture_enchanted_death_context(
                aura, program, owner.EVENT, {**good_context, "to": "exile"}
            )


class EnchantedDeathLesserMvHandRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    """Focused runtime invariant tests covering strict <, privacy, decline, rollback, multiplayer, and replay."""

    def _make_fake_host(self):
        class _FakeCard:
            def __init__(
                self,
                object_id: str,
                ref: str,
                owner_seat: str,
                zone: str,
                name: str,
                type_line: str,
                mana_value: int | float,
                *,
                is_token: bool = False,
                counter: int = 1,
            ) -> None:
                self.object_id = object_id
                self.logical_object_id = f"log:{object_id}:{counter}"
                self.ref = ref
                self.owner = owner_seat
                self.controller = owner_seat
                self.zone = zone
                self.phased_out = False
                self.object_kind = "token" if is_token else "card"
                self.is_card_object = not is_token
                self.is_token = is_token
                self.zone_change_counter = counter
                self.attached_to = None
                self.initial_identity = SimpleNamespace(name=name, type_line=type_line)
                self._data = {"name": name, "type_line": type_line, "mana_value": mana_value}

        cards = {
            "obj:aura": _FakeCard("obj:aura", "card:aura", "A", "battlefield", "Next of Kin", "Enchantment — Aura", 3),
            "obj:lesser": _FakeCard("obj:lesser", "card:lesser", "A", "hand", "Forest Kin", "Creature — Elf", 2),
            "obj:equal": _FakeCard("obj:equal", "card:equal", "A", "hand", "Equal Twin", "Creature — Bear", 3),
            "obj:greater": _FakeCard("obj:greater", "card:greater", "A", "hand", "Giant Kin", "Creature — Giant", 5),
            "obj:noncreature": _FakeCard("obj:noncreature", "card:noncreature", "A", "hand", "Tiny Relic", "Artifact", 1),
            "obj:sentinel": _FakeCard("obj:sentinel", "card:sentinel", "A", "hand", PRIVACY_SENTINEL_NAME, "Creature — Spirit", 1),
            "obj:cmd_lesser": _FakeCard("obj:cmd_lesser", "card:cmd_lesser", "A", "command", "Small General", "Legendary Creature — Elf", 2),
            "obj:opp_lesser": _FakeCard("obj:opp_lesser", "card:opp_lesser", "C", "hand", "Foreign Kin", "Creature — Elf", 1),
        }
        players = {
            seat: SimpleNamespace(
                zones={
                    "hand": [c.object_id for c in cards.values() if c.owner == seat and c.zone == "hand"],
                    "command": [c.object_id for c in cards.values() if c.owner == seat and c.zone == "command"],
                }
            )
            for seat in ("A", "B", "C", "D")
        }
        return SimpleNamespace(
            state=SimpleNamespace(cards=cards, players=players, stack=[]),
            active_seats=("A", "B", "C", "D"),
            _effective_card_data=lambda card: card._data,
        )

    def test_eligible_candidates_enforce_strict_less_than_and_owner_and_type(self) -> None:
        host = self._make_fake_host()
        spec = owner.EnchantedDeathLesserMvSpec()
        candidates = owner.eligible_candidates(host, "A", spec, death_mana_value=3)
        refs = [row.ref for row in candidates]
        self.assertEqual(refs, ["card:cmd_lesser", "card:lesser", "card:sentinel"])
        # Equal MV, greater MV, noncreature, and opponent-owned cards excluded.
        for excluded in ("card:equal", "card:greater", "card:noncreature", "card:opp_lesser"):
            self.assertNotIn(excluded, refs)

        # MV 0 dying creature leaves zero eligible candidates (nothing is strictly < 0).
        self.assertEqual(owner.eligible_candidates(host, "A", spec, death_mana_value=0), ())

        # Fingerprint is deterministic and changes when candidate set changes.
        fp1 = owner.candidates_fingerprint(candidates)
        fp2 = owner.candidates_fingerprint(owner.eligible_candidates(host, "A", spec, death_mana_value=3))
        self.assertEqual(fp1, fp2)
        self.assertEqual(len(fp1), 64)
        fp_wider = owner.candidates_fingerprint(owner.eligible_candidates(host, "A", spec, death_mana_value=4))
        self.assertNotEqual(fp1, fp_wider)

    def test_prepare_and_decline_preserve_hand_privacy(self) -> None:
        host = self._make_fake_host()
        aura = host.state.cards["obj:aura"]
        registry = load_default_capability_registry()
        program = _make_program(registry)
        stack_item = SimpleNamespace(
            ref="stack:1",
            kind="triggered_ability",
            controller="A",
            targets=(),
            semantic_key=program.key,
            source_object_id=aura.object_id,
            context={
                "currently_resolving": True,
                "event": owner.EVENT,
                "source_logical_object_id": aura.logical_object_id,
                owner.DEATH_MV_CONTEXT_KEY: 3,
                SOURCE_FIELD: {
                    "schema_version": 1,
                    "object_id": aura.object_id,
                    "reference": aura.ref,
                    "logical_object_id": aura.logical_object_id,
                    "battlefield_counter": aura.zone_change_counter,
                    "owner": aura.owner,
                },
            },
        )
        host.state.stack = [stack_item]
        host.semantics = {program.key: program}
        host.semantic_program_is_current_trusted = lambda prog: prog is program

        context = SimpleNamespace(
            actor="A",
            stack_controller="A",
            stack_ref="stack:1",
            stack_label="Next of Kin trigger",
            query=SimpleNamespace(active_seats=("A", "B", "C", "D")),
        )
        # Missing capability fails closed before issuing a choice.
        missing_cap_program = _make_program(
            registry, capability_dependencies=owner.REUSED_DEPENDENCIES
        )
        host.semantics = {missing_cap_program.key: missing_cap_program}
        host.semantic_program_is_current_trusted = lambda prog: prog is missing_cap_program
        with self.assertRaises(SemanticChoiceError):
            owner.prepare_enchanted_death_lesser_mv_hand(
                host, owner.enchanted_death_lesser_mv_effect(player="A"), context
            )

        host.semantics = {program.key: program}
        host.semantic_program_is_current_trusted = lambda prog: prog is program
        prep = owner.prepare_enchanted_death_lesser_mv_hand(
            host, owner.enchanted_death_lesser_mv_effect(player="A"), context
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.visibility, "actor_private")
        self.assertTrue(prep.request.choice.optional)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)

        # Public context must NEVER leak any hand card name, ref, or sentinel!
        public_blob = json.dumps(thaw_value(prep.request.public_context))
        for secret in (PRIVACY_SENTINEL_NAME, "card:sentinel", "Forest Kin", "card:lesser", "Equal Twin"):
            self.assertNotIn(secret, public_blob)

        # Declining completes cleanly with zero intents (leaves hand private, no delayed trigger).
        continuation = SimpleNamespace(
            effect=prep.continuation_effect,
            stack_ref="stack:1",
            note="decline",
            semantic_frame=SimpleNamespace(controller="A", semantic_program_id=program.key),
        )
        decline_result = owner.complete_enchanted_death_lesser_mv_hand(
            host, continuation, {"choice": "decline"}, context.query
        )
        self.assertEqual(decline_result.intents, ())

        # Submitting an illegal (equal-MV) card fails closed without leaking the privacy sentinel.
        with self.assertRaises(SemanticChoiceError) as err:
            owner.complete_enchanted_death_lesser_mv_hand(
                host, continuation, {"card": "card:equal"}, context.query
            )
        self.assertNotIn(PRIVACY_SENTINEL_NAME, str(err.exception))

        # Submitting a valid lesser-MV card emits exactly one DomainEffectIntent for actor A.
        chosen_result = owner.complete_enchanted_death_lesser_mv_hand(
            host, continuation, {"card": "card:lesser"}, context.query
        )
        self.assertEqual(len(chosen_result.intents), 1)
        intent = chosen_result.intents[0]
        self.assertEqual(intent.actor, "A")
        self.assertEqual(intent.operation, owner.OPERATION)
        self.assertEqual(intent.effect["card_ref"], "card:lesser")
        self.assertEqual(intent.effect["death_mana_value"], 3)
        self.assertNotIn(PRIVACY_SENTINEL_NAME, json.dumps(thaw_value(intent.effect)))

        # Wrong actor fails closed before issuing a choice.
        wrong_actor_ctx = SimpleNamespace(
            actor="B",
            stack_controller="A",
            stack_ref="stack:1",
            stack_label="Next of Kin trigger",
            query=SimpleNamespace(active_seats=("A", "B", "C", "D")),
        )
        with self.assertRaises(SemanticChoiceError):
            owner.prepare_enchanted_death_lesser_mv_hand(
                host, owner.enchanted_death_lesser_mv_effect(player="B"), wrong_actor_ctx
            )

    def test_real_session_rejects_illegal_execution_and_replays(self) -> None:
        game = self.session(37869001)
        self.prepare(game)
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            owner.execute_enchanted_death_lesser_mv_hand(
                game.engine,
                {"op": owner.OPERATION, "schema_version": 99},
                actor="A",
                operation=owner.OPERATION,
                reason="invalid",
            )
        self.assertEqual(before_hash, authoritative_state_hash(game.state))
        with self.assertRaises(GameRuleError):
            owner.execute_delayed_reattach_aura(
                game.engine,
                {"op": owner.DELAYED_OPERATION, "schema_version": 99},
                actor="A",
                operation=owner.DELAYED_OPERATION,
                reason="invalid-delayed",
            )
        self.assertEqual(before_hash, authoritative_state_hash(game.state))
        self.replay(game, load=True)

    def test_live_choice_registry_and_death_source_capture_wiring_enchanted_death_lesser_mv_hand(self) -> None:
        from quorune.rules.trigger_source_information import trigger_result_source_information
        from quorune.semantic_choices import extended_resolution_choices
        from quorune.semantic_choices.defaults import default_semantic_choice_registry

        self.assertNotIn("Wave 5D", extended_resolution_choices.__doc__ or "")
        handler = default_semantic_choice_registry().handler_for_operation(owner.OPERATION)
        self.assertEqual(handler.operation, owner.OPERATION)
        self.assertTrue(hasattr(handler, "prepare_with_host"))
        self.assertTrue(hasattr(handler, "complete_with_host"))
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                owner.enchanted_death_lesser_mv_effect(player="A"),
                SimpleNamespace(
                    actor="A",
                    stack_controller="A",
                    stack_ref="stack:no-host",
                    stack_label="Next of Kin",
                    query=SimpleNamespace(active_seats=("A", "B")),
                ),
            )

        registry = load_default_capability_registry()
        program = _make_program(registry)
        game = self.session(37869002)
        aura = SimpleNamespace(
            object_id="obj-aura-live",
            ref="aura:live",
            logical_object_id="obj-aura-live@1",
            zone_change_counter=1,
            owner="A",
            controller="A",
            zone="battlefield",
            phased_out=False,
            object_kind="card",
        )
        dying_ctx = {
            "attachments": [aura.ref],
            "from": "battlefield",
            "to": "graveyard",
            "card_object_identity": "creature-dying@1",
            "mana_value": 4,
        }
        captured = trigger_result_source_information(
            game.engine,
            source=aura,
            program=program,
            event=owner.EVENT,
            stack_context={},
            occurrence_context=dying_ctx,
            source_characteristics={"type_line": "Enchantment — Aura", "name": "Next of Kin"},
            active_zone=owner.ACTIVE_ZONE,
        )
        self.assertEqual(captured[owner.DEATH_MV_CONTEXT_KEY], 4)
        self.assertEqual(captured[SOURCE_FIELD]["object_id"], aura.object_id)
        self.assertEqual(captured[SOURCE_FIELD]["logical_object_id"], aura.logical_object_id)
