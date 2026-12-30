"""Neutral owner for granting Rebound to an instant or sorcery spell cast from hand.

CR 400.7, 603.2, 603.4, 608.2, 702.88a:
  "Whenever you cast an instant or sorcery spell from your hand, if <source>
   attacked this turn, that spell gains rebound."

Reuses strictly existing canonical Rebound and fixed-public-state owners
(0 new capability IDs):
- ``FixedCastLifecycleSpec(kind=FixedCastLifecycleKind.REBOUND, schema_version=3)``
- ``mark_card_fixed_cast_lifecycle(card, spec)``
- ``fixed_cast_lifecycle_stack_replacement`` (exiles on ordinary resolution only,
  never on counter) and ``_complete_rebound_resolution`` (schedules next-upkeep
  free recast from exile).
- Intervening-if ``source_attacked_this_turn`` is evaluated natively by
  ``fixed_public_state_condition`` using the locked source incarnation.

No card names, sets, collector numbers, or Oracle IDs appear in this module.
No ``oracle_text`` reads and no direct zone-field writes occur here.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..cast_lifecycles import (
    FIXED_CAST_LIFECYCLE_CONTEXT_FIELD,
    FixedCastLifecycleKind,
    FixedCastLifecycleSpec,
)
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..zone_object_state import (
    FIXED_CAST_LIFECYCLE_STACK_ANNOTATION,
    mark_card_fixed_cast_lifecycle,
)


OPERATION = "grant_spell_rebound"
MECHANIC = "cast-from-hand-source-attacked-rebound"
TEMPLATE = "cast-from-hand-source-attacked-rebound-v1"
VERSION = 1

EVENT = "spell.cast"
ACTIVE_ZONE = "battlefield"
EVENT_CODE = "spell.rebound_granted"

CORE_MECHANICS: tuple[str, ...] = (
    MECHANIC,
    "cr-603-handling-triggered-abilities",
)

# Strictly existing trusted capabilities across all profiles (0 new).
DEPENDENCIES: tuple[str, ...] = (
    "casting.lifecycle.fixed_zone_cast",
    "casting.permission.one_shot_exile_without_mana",
    "trigger.condition.fixed_public_state",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)

_ALLOWED_EFFECT_KEYS = frozenset({
    "op",
    "schema_version",
    "stack",
    "controller",
})


def expected_event_condition() -> dict[str, Any]:
    """Return the exact normalized spell-cast + intervening-if condition."""
    return {
        "all": [
            {
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["instant", "sorcery"]},
                    {"field": "from", "op": "eq", "value": "hand"},
                ]
            },
            {
                "field": "fixed_public_state_condition",
                "op": "truthy",
                "value": True,
                "condition": {
                    "schema_version": 4,
                    "kind": "public_fact_at_least",
                    "amount": 1,
                    "counter_name": None,
                    "predicate": None,
                    "quantity": None,
                    "fact": "source_attacked_this_turn",
                    "fact_parameter": None,
                },
            },
        ]
    }


def grant_spell_rebound_effect() -> dict[str, Any]:
    """Build the closed unbound ``grant_spell_rebound`` effect payload."""
    return {
        "op": OPERATION,
        "schema_version": VERSION,
        "stack": "$context.stack",
        "controller": "$controller",
    }


def decode_grant_spell_rebound_effect(effect: Mapping[str, Any]) -> dict[str, Any]:
    """Strictly validate an unbound ``grant_spell_rebound`` instruction."""
    if not isinstance(effect, Mapping):
        raise ValueError("grant_spell_rebound effect must be a mapping")
    if set(effect) != _ALLOWED_EFFECT_KEYS:
        raise ValueError("grant_spell_rebound effect fields are malformed")
    if (
        effect.get("op") != OPERATION
        or type(effect.get("schema_version")) is not int
        or effect.get("schema_version") != VERSION
        or effect.get("stack") != "$context.stack"
        or effect.get("controller") != "$controller"
    ):
        raise ValueError("grant_spell_rebound requires its closed canonical fields")
    return dict(effect)


def grant_spell_rebound_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return reused trusted capabilities iff node shape and mechanics match."""
    if cost_schema is not None or target_schema is not None:
        return ()
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or effects[0].get("op") != OPERATION
    ):
        return ()
    mechanics = set(mechanic_ids)
    if not set(CORE_MECHANICS).issubset(mechanics):
        return ()
    try:
        decode_grant_spell_rebound_effect(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def grant_spell_rebound_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return reused trusted capabilities for a compiled trigger program."""
    if program is None:
        return ()
    effects = getattr(program, "effects", ()) or ()
    if not any(isinstance(e, Mapping) and e.get("op") == OPERATION for e in effects):
        return ()
    if (
        getattr(program, "handlers", ())
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "target_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "event", None) != EVENT
        or getattr(program, "active_zone", None) != ACTIVE_ZONE
    ):
        raise ValueError("grant_spell_rebound requires its closed spell.cast trigger")
    actual_cond = thaw_value(getattr(program, "event_condition", None))
    if FrozenMap(actual_cond or {}) != FrozenMap(expected_event_condition()):
        raise ValueError("grant_spell_rebound event_condition mismatch")
    coverage = tuple(getattr(program, "coverage", ()) or ())
    required = grant_spell_rebound_node_capabilities(
        effects=effects,
        target_schema=None,
        mechanic_ids=tuple(dict.fromkeys((*CORE_MECHANICS, *coverage))),
    )
    if not required:
        raise ValueError("grant_spell_rebound program has an invalid shape")
    return required


def grant_spell_rebound_program_dependencies(program: Any) -> tuple[str, ...]:
    """Alias matching ``zone_result_runtime_requirements`` conventions."""
    return grant_spell_rebound_runtime_dependencies(program)


def _rebound_spec() -> FixedCastLifecycleSpec:
    return FixedCastLifecycleSpec(
        ability_id="ab1",
        line_index=0,
        oracle_line="Rebound",
        kind=FixedCastLifecycleKind.REBOUND,
        cost_text=None,
        mana_cost=None,
        counter_count=None,
        exile_count=None,
        schema_version=3,
    )


def resolve_grant_spell_rebound(
    host: Any,
    *,
    actor: str,
    target_stack_ref: str | None = None,
    expected_logical_object_id: str | None = None,
    reason: str = OPERATION,
) -> dict[str, Any]:
    """Grant Rebound to the referenced instant/sorcery spell cast from hand."""
    if type(actor) is not str or actor not in host.active_seats:
        raise GameRuleError(f"Actor {actor!r} is not an active seat")
    if type(target_stack_ref) is not str or not target_stack_ref:
        return {"granted": False, "reason": "spell_unavailable"}
    spell_item = next((item for item in host.state.stack if item.ref == target_stack_ref), None)
    if spell_item is None or spell_item.kind != "spell":
        return {"granted": False, "reason": "spell_unavailable"}
    if spell_item.controller != actor:
        return {"granted": False, "reason": "controller_mismatch"}
    if spell_item.context.get("cast_origin") != "hand":
        return {"granted": False, "reason": "not_cast_from_hand"}
    card = host.state.cards.get(spell_item.card_object_id or "")
    if card is None or card.zone != "stack" or card.object_kind != "card":
        return {"granted": False, "reason": "card_unavailable"}
    if expected_logical_object_id is not None and card.logical_object_id != expected_logical_object_id:
        return {"granted": False, "reason": "incarnation_mismatch"}
    existing = card.annotations.get(FIXED_CAST_LIFECYCLE_STACK_ANNOTATION)
    if existing is not None:
        if isinstance(existing, Mapping) and existing.get("kind") == FixedCastLifecycleKind.REBOUND.value:
            # CR 702.88a: redundant rebound grants do not stack a second recast.
            return {"granted": False, "already_rebound": True, "spell": spell_item.ref}
        return {"granted": False, "reason": "existing_lifecycle"}
    spec = _rebound_spec()
    mark_card_fixed_cast_lifecycle(card, spec)
    spell_item.context[FIXED_CAST_LIFECYCLE_CONTEXT_FIELD] = spec.to_dict()
    spell_item.context["rebound_from_hand"] = True
    out = {
        "granted": True,
        "spell": spell_item.ref,
        "card": card.ref,
        "controller": actor,
    }
    host._log(
        actor,
        EVENT_CODE,
        f"{card.ref} gained rebound.",
        out,
        importance=2,
        changed_objects=[card.object_id],
        changed_players=[actor],
    )
    return out


def execute_grant_spell_rebound_effect(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> dict[str, Any]:
    """Runtime dispatch wrapper for ``damage_life_and_turns`` effect routing."""
    if operation != OPERATION:
        raise GameRuleError(f"Unsupported operation: {operation!r}")
    if not isinstance(effect, Mapping):
        raise GameRuleError("grant_spell_rebound effect must be a mapping")
    target_stack_ref = effect.get("target_stack_ref")
    if target_stack_ref is None and isinstance(effect.get("stack"), str) and not effect["stack"].startswith("$"):
        target_stack_ref = effect["stack"]
    return resolve_grant_spell_rebound(
        host,
        actor=actor,
        target_stack_ref=target_stack_ref,
        expected_logical_object_id=effect.get("expected_logical_object_id"),
        reason=reason,
    )


def bind_grant_spell_rebound_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Adapter matching ``semantic_runtime.dispatch_extensions._BINDERS``."""
    if not isinstance(raw_effect, Mapping) or raw_effect.get("op") != OPERATION:
        return None
    bound = dict(raw_effect)
    ctx = getattr(item, "context", None) or {}
    target_stack_ref = ctx.get("stack")
    if isinstance(target_stack_ref, str) and target_stack_ref:
        bound["target_stack_ref"] = target_stack_ref
    logical_id = ctx.get("logical_object_id")
    if isinstance(logical_id, str) and logical_id:
        bound["expected_logical_object_id"] = logical_id
    return bound


def prepare_grant_spell_rebound_choice(
    host: Any,
    effect: Mapping[str, Any],
    context: Any,
) -> Any:
    """Prepare the automatic ``DomainEffectIntent`` granting Rebound."""
    from ..semantic_choices.model import SemanticChoiceError, automatic_preparation
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    if not isinstance(effect, Mapping) or effect.get("op") != OPERATION:
        raise SemanticChoiceError("grant_spell_rebound effect must be a mapping")
    controller = (
        getattr(context, "stack_controller", None)
        or getattr(context, "controller", None)
        or getattr(context, "actor", None)
    )
    if type(controller) is not str or not controller:
        raise SemanticChoiceError("grant_spell_rebound requires a stack_controller actor")
    reason = str(getattr(context, "reason", None) or getattr(context, "stack_label", None) or OPERATION)
    target_stack_ref = effect.get("target_stack_ref")
    if target_stack_ref is None and isinstance(effect.get("stack"), str) and not effect["stack"].startswith("$"):
        target_stack_ref = effect["stack"]
    payload = {
        "op": OPERATION,
        "target_stack_ref": target_stack_ref,
        "expected_logical_object_id": effect.get("expected_logical_object_id"),
    }
    return automatic_preparation(
        continuation_effect=FrozenMap(effect),
        intents=(
            DomainEffectIntent(
                actor=controller,
                operation=OPERATION,
                effect=FrozenMap(payload),
                reason=reason,
            ),
        ),
        reason="grant rebound to qualifying instant or sorcery spell cast from hand",
    )


@dataclass(frozen=True, slots=True)
class GrantSpellReboundChoiceHandler:
    operation: str = OPERATION
    handler_id: str = "choice.grant_spell_rebound.v1"
    schema_version: int = VERSION
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 603.2", "CR 603.4", "CR 608.2", "CR 702.88a")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = (
        "op",
        "schema_version",
        "stack",
        "controller",
        "target_stack_ref",
        "expected_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("op", "target_stack_ref")
    mutation_path: tuple[str, ...] = (
        "DomainEffectIntent",
        "execute_grant_spell_rebound_effect",
        "mark_card_fixed_cast_lifecycle",
    )
    replay_fixture: str = "grant-spell-rebound"
    test_modules: tuple[str, ...] = ("tests.test_cast_from_hand_attacked_rebound_e2e",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        return prepare_grant_spell_rebound_choice(host, clean, context)

    def complete_with_host(
        self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any
    ) -> Any:
        from ..semantic_choices.model import SemanticChoiceError

        raise SemanticChoiceError("grant_spell_rebound is automatic and takes no player choice")

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..semantic_choices.context import shared_host_from_context_29cd3880
        from ..semantic_choices.model import SemanticChoiceError

        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError("grant_spell_rebound choice requires a live host context")
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..semantic_choices.model import SemanticChoiceError

        raise SemanticChoiceError("grant_spell_rebound is automatic and takes no player choice")


OPS: frozenset[str] = frozenset({OPERATION})
INTENT_TYPES: tuple[type, ...] = ()
CHOICE_HANDLERS: tuple[Any, ...] = (GrantSpellReboundChoiceHandler(),)


def execute_grant_spell_rebound_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    """Unused placeholder: handler emits canonical ``DomainEffectIntent``."""
    raise TypeError(f"Unexpected extension intent for {OPERATION!r}: {type(intent).__name__}")


__all__ = [
    "ACTIVE_ZONE",
    "CHOICE_HANDLERS",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EVENT",
    "EVENT_CODE",
    "GrantSpellReboundChoiceHandler",
    "INTENT_TYPES",
    "MECHANIC",
    "OPERATION",
    "OPS",
    "TEMPLATE",
    "VERSION",
    "bind_grant_spell_rebound_effect",
    "decode_grant_spell_rebound_effect",
    "execute_grant_spell_rebound_effect",
    "execute_grant_spell_rebound_intent",
    "expected_event_condition",
    "grant_spell_rebound_effect",
    "grant_spell_rebound_node_capabilities",
    "grant_spell_rebound_program_dependencies",
    "grant_spell_rebound_runtime_dependencies",
    "prepare_grant_spell_rebound_choice",
    "resolve_grant_spell_rebound",
]
