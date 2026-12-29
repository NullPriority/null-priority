"""Interactive CR 615.7 divided damage prevention choice for verse-counter sacrifices."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..damage_modifier_state import DamageSubject
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.verse_counter_upkeep_enchantment import (
    ACTIVATED_FIELD,
    ACTIVATED_OPERATION,
    ACTIVE_ZONE,
    BOUND_LKI_FIELD,
    LKI_CONTEXT_KEY,
    MODE_PREVENT_DIVIDED_DAMAGE,
    SPEC_FIELD,
    parse_verse_counter_sacrifice_effect,
    read_lki_verse_count_from_context,
)
from ..semantic_runtime.intents import DomainEffectIntent
from .model import (
    DistributionChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    automatic_preparation,
    intent_completion,
    requested_preparation,
)
from .untargeted_distribution import validate_untargeted_distribution

CHOICE_HANDLER_ID = "choice.verse_counter_sacrifice.v1"
ALLOCATION_FIELD = "allocations"
_LEGAL_PERMANENT_TYPES = frozenset({"creature", "planeswalker", "battle"})
_ALLOWED_ACTIVATED_EFFECT_KEYS = frozenset({"op", ACTIVATED_FIELD, SPEC_FIELD})
_RESPONSE_FIELDS = frozenset(
    {
        ALLOCATION_FIELD,
        "action",
        "action_id",
        "a",
        "cap",
        "reason",
        "plan",
        "next",
        "choice_schema",
        "label",
    }
)
_CONTINUATION_EXTRA_KEYS = frozenset({"_recipients"})


def _validate_bound_payload(effect: Mapping[str, Any]) -> tuple[Any, dict[str, Any], int]:
    if not isinstance(effect, Mapping):
        raise SemanticChoiceError("Verse counter sacrifice effect must be a mapping")
    if "lki_verse_count" in effect:
        raise SemanticChoiceError("Synthetic lki_verse_count override is forbidden")
    try:
        spec = parse_verse_counter_sacrifice_effect(
            {k: v for k, v in effect.items() if k in _ALLOWED_ACTIVATED_EFFECT_KEYS}
        )
        receipt = effect.get(BOUND_LKI_FIELD)
        if not isinstance(receipt, Mapping):
            raise ValueError("Missing bound verse counter LKI receipt")
        lki_count = read_lki_verse_count_from_context({LKI_CONTEXT_KEY: receipt})
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return spec, dict(thaw_value(receipt)), lki_count


def _legal_damage_recipients(query: Any) -> dict[str, DamageSubject]:
    """Collect public legal damage recipients (in-game players + phased-in damageable permanents)."""
    recipients: dict[str, DamageSubject] = {}
    for seat in query.active_seats:
        recipients[seat] = DamageSubject(kind="player", ref=seat, controller=seat)
    for row in query.objects(zones=(ACTIVE_ZONE,)):
        if row.phased_out:
            continue
        if not (_LEGAL_PERMANENT_TYPES & frozenset(str(t).casefold() for t in row.types)):
            continue
        recipients[row.ref] = DamageSubject(
            kind="permanent",
            ref=row.ref,
            controller=row.controller,
            object_id=row.object_id,
            logical_object_id=row.logical_object_id,
            owner=row.owner,
        )
    return recipients


@dataclass(frozen=True, slots=True)
class VerseCounterSacrificeChoiceHandler:
    """Dispatch verse-counter sacrifice abilities, prompting CR 615.7 prevention division."""

    operation: str = ACTIVATED_OPERATION
    handler_id: str = CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("113.7a", "400.7", "602.2b", "608.2h", "615.1", "615.7")
    capability_dependencies: tuple[str, ...] = ("cost.sacrifice.fixed_source_resolution",)
    continuation_fields: tuple[str, ...] = (
        "op",
        ACTIVATED_FIELD,
        SPEC_FIELD,
        BOUND_LKI_FIELD,
        "target_refs",
        "opponent",
        "allocations",
        "_recipients",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "stack",
        "operation",
        "legal_actions.choice_schema",
    )
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", ACTIVATED_OPERATION)
    replay_fixture: str = "verse-counter-sac-prevent-divided-damage"
    test_modules: tuple[str, ...] = ("tests.test_verse_counter_upkeep_enchantment",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        spec, receipt, lki_count = _validate_bound_payload(effect)
        base_effect = thaw_value(effect)
        reason = getattr(context, "default_reason", None) or f"verse_counter_{spec.mode}"
        if spec.mode != MODE_PREVENT_DIVIDED_DAMAGE:
            return automatic_preparation(
                reason="verse_counter_non_prevention_mode",
                continuation_effect=FrozenMap(base_effect),
                intent=DomainEffectIntent(
                    actor=context.actor,
                    operation=self.operation,
                    effect=FrozenMap(base_effect),
                    reason=reason,
                ),
            )
        if ALLOCATION_FIELD in base_effect:
            return automatic_preparation(
                reason="prebound_verse_prevention_allocations",
                continuation_effect=FrozenMap(base_effect),
                intent=DomainEffectIntent(
                    actor=context.actor,
                    operation=self.operation,
                    effect=FrozenMap(base_effect),
                    reason=reason,
                ),
            )
        if lki_count == 0:
            return automatic_preparation(
                reason="no_verse_counters_to_prevent",
                continuation_effect=FrozenMap(base_effect),
            )
        recipients = _legal_damage_recipients(context.query)
        if not recipients:
            return automatic_preparation(
                reason="no_legal_damage_recipients",
                continuation_effect=FrozenMap(base_effect),
            )
        serialized_recipients = {
            ref: recipients[ref].to_dict() for ref in sorted(recipients)
        }
        return requested_preparation(
            prompt=(
                f"Prevent the next {lki_count} damage that would be dealt this turn "
                "to any number of targets, divided as you choose (submit an empty map to prevent 0)."
            ),
            choice=DistributionChoice(
                ALLOCATION_FIELD,
                tuple(sorted(recipients)),
                exact_total=lki_count,
                minimum_each=1,
            ),
            public_context=FrozenMap(
                {
                    "stack": context.stack_ref,
                    "operation": self.operation,
                    "source": receipt["source_ref"],
                    "total": lki_count,
                    "optional": True,
                }
            ),
            continuation_effect=FrozenMap({**base_effect, "_recipients": serialized_recipients}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any] | None,
        query: Any,
    ) -> Any:
        sealed = continuation.effect if hasattr(continuation, "effect") else continuation
        if not isinstance(sealed, Mapping):
            raise SemanticChoiceError("Verse counter prevention continuation is malformed")
        instruction = {
            key: value for key, value in thaw_value(sealed).items() if key not in _CONTINUATION_EXTRA_KEYS
        }
        spec, receipt, lki_count = _validate_bound_payload(instruction)
        actor = continuation.semantic_frame.controller
        if actor != receipt["controller"] or spec.mode != MODE_PREVENT_DIVIDED_DAMAGE:
            raise SemanticChoiceError("Verse counter prevention controller or mode mismatch")
        if lki_count == 0:
            return SemanticChoiceCompletion()
        raw_recipients = sealed.get("_recipients")
        if not isinstance(raw_recipients, Mapping) or not raw_recipients:
            raise SemanticChoiceError("Verse counter prevention recipient snapshot is missing")
        if not isinstance(response, Mapping) or set(response) - _RESPONSE_FIELDS:
            raise SemanticChoiceError("Verse counter prevention response contains unexpected fields")
        allocation = response.get(ALLOCATION_FIELD)
        if not isinstance(allocation, Mapping):
            raise SemanticChoiceError(f"Expected a mapping for {ALLOCATION_FIELD!r}")
        normalized = validate_untargeted_distribution(
            allocation,
            total=lki_count,
            legal_recipients=tuple(sorted(raw_recipients)),
            exact_total=True,
            minimum_each=1,
            allow_empty=True,
        )
        if not normalized:
            return SemanticChoiceCompletion()
        live = _legal_damage_recipients(query)
        serialized_allocations: list[dict[str, Any]] = []
        for ref in sorted(normalized):
            expected = DamageSubject.from_dict(thaw_value(raw_recipients[ref]))
            current = live.get(ref)
            if current is None or current.kind != expected.kind:
                raise SemanticChoiceError(f"Prevention recipient {ref!r} is no longer legal")
            if expected.kind == "permanent" and (
                current.object_id != expected.object_id
                or current.logical_object_id != expected.logical_object_id
                or current.owner != expected.owner
            ):
                raise SemanticChoiceError(f"Prevention recipient {ref!r} changed incarnation")
            serialized_allocations.append(
                {"subject": expected.to_dict(), "amount": normalized[ref]}
            )
        return intent_completion(
            intent=DomainEffectIntent(
                actor=actor,
                operation=self.operation,
                effect=FrozenMap({**instruction, ALLOCATION_FIELD: serialized_allocations}),
                reason="Prevent divided damage (CR 615.7)",
            ),
        )


__all__ = ["ALLOCATION_FIELD", "CHOICE_HANDLER_ID", "VerseCounterSacrificeChoiceHandler"]
