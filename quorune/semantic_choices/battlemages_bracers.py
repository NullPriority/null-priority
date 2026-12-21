"""Semantic choice handlers for Battlemage's Bracers.

Flow (two-step optional resolution per CR 608.2d, CR 118.12, CR 707.10c):
1. ``BattlemagesBracersPaymentChoiceHandler`` (op: ``battlemages_bracers_pay_one_to_copy``
   and entry alias ``BattlemagesBracersEntryChoiceHandler`` for
   ``battlemages_bracers_copy_equipped_activation``):
   - Auto-continues without prompting if controller cannot pay ``{1}`` generic mana.
   - Prompts ``pay`` boolean choice (``(True, False)`` when payable).
   - Declining emits a ``BattlemagesBracersCopyIntent(paid=False, ...)`` (no mana spent, no copy).
   - Paying:
     - If the original activated ability has NO targets, immediately emits
       ``BattlemagesBracersCopyIntent(paid=True, had_targets=False, ...)``.
     - If the original activated ability has targets, prepends
       ``battlemages_bracers_choose_copy_targets`` so the controller may choose
       new targets or keep the original targets.
2. ``BattlemagesBracersRetargetChoiceHandler`` (op: ``battlemages_bracers_choose_copy_targets``):
   - Prompts optional target assignment (``targets``) defaulting to the original
     ability's targets.
   - Rejects malformed/wrong-count/illegal target refs fail-closed.
   - Emits ``BattlemagesBracersCopyIntent(paid=True, had_targets=True, new_targets=...)``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.battlemages_bracers import (
    BATTLEMAGES_BRACERS_CAPABILITY,
    BATTLEMAGES_BRACERS_GENERIC_COST,
    BATTLEMAGES_BRACERS_HANDLER_ID,
    BATTLEMAGES_BRACERS_NAME,
    BATTLEMAGES_BRACERS_OP,
    BATTLEMAGES_BRACERS_PAYMENT_COST,
    BATTLEMAGES_BRACERS_PAYMENT_HANDLER_ID,
    BATTLEMAGES_BRACERS_PAYMENT_OP,
    BATTLEMAGES_BRACERS_RETARGET_HANDLER_ID,
    BATTLEMAGES_BRACERS_RETARGET_OP,
    BattlemagesBracersCopyIntent,
    is_generic_mana_payable,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
    TargetAssignmentChoice,
)


def _resolve_controller(effect: Mapping[str, Any], item: Any) -> str:
    raw = str(effect.get("controller") or getattr(item, "controller", "") or "")
    if raw == "$controller":
        return str(getattr(item, "controller", "") or "")
    return raw


def _resolve_source_ref(effect: Mapping[str, Any], item: Any) -> str:
    return str(effect.get("source_ref") or getattr(item, "ref", "") or "")


def _snapshot_from_effect(effect: Mapping[str, Any]) -> dict[str, Any]:
    snap = effect.get("original_snapshot")
    if not isinstance(snap, Mapping):
        return {}
    return {
        "ref": str(snap.get("ref") or ""),
        "stack_id": str(snap.get("stack_id") or ""),
        "controller": str(snap.get("controller") or ""),
        "source_object_id": str(snap.get("source_object_id") or ""),
        "semantic_key": str(snap.get("semantic_key") or ""),
        "label": str(snap.get("label") or ""),
        "modes": [str(m) for m in (snap.get("modes") or ())],
        "x_value": snap.get("x_value"),
        "targets": [str(t) for t in (snap.get("targets") or ())],
        "context": dict(snap.get("context") or {}) if isinstance(snap.get("context"), Mapping) else {},
    }


def _intent_from_snapshot(
    *,
    controller: str,
    source_ref: str,
    snap: Mapping[str, Any],
    paid: bool,
    new_targets: tuple[str, ...] | None = None,
    cost_amount: int = BATTLEMAGES_BRACERS_GENERIC_COST,
) -> BattlemagesBracersCopyIntent:
    orig_targets = tuple(str(t) for t in (snap.get("targets") or ()))
    ctx = snap.get("context")
    ctx_items = tuple(ctx.items()) if isinstance(ctx, Mapping) else ()
    return BattlemagesBracersCopyIntent(
        controller=controller,
        source_ref=source_ref,
        original_stack_ref=str(snap.get("ref") or ""),
        paid=paid,
        new_targets=new_targets,
        had_targets=bool(orig_targets),
        original_controller=str(snap.get("controller") or ""),
        source_object_id=str(snap.get("source_object_id") or ""),
        semantic_key=str(snap.get("semantic_key") or ""),
        label=str(snap.get("label") or ""),
        modes=tuple(str(m) for m in (snap.get("modes") or ())),
        x_value=snap.get("x_value"),
        original_targets=orig_targets,
        original_context=ctx_items,
        cost_amount=cost_amount,
    )


def _extract_legal_targets(effect: Mapping[str, Any], original_targets: tuple[str, ...]) -> tuple[str, ...]:
    raw = effect.get("legal_targets")
    if isinstance(raw, (list, tuple)):
        seen: list[str] = []
        for entry in raw:
            val = str(entry)
            if val and val not in seen:
                seen.append(val)
        return tuple(seen)
    return original_targets


def _prepare_payment(
    host_or_query: Any,
    item: Any,
    effect: Mapping[str, Any],
    *,
    operation: str,
) -> SemanticChoicePreparation:
    controller = _resolve_controller(effect, item)
    if not controller:
        raise SemanticChoiceError(f"{BATTLEMAGES_BRACERS_NAME}: missing resolving controller")
    source_ref = _resolve_source_ref(effect, item)
    snap = _snapshot_from_effect(effect)
    if not snap.get("ref"):
        raise SemanticChoiceError(f"{BATTLEMAGES_BRACERS_NAME}: missing original activated ability snapshot")
    cost_amount = effect.get("cost_amount", BATTLEMAGES_BRACERS_GENERIC_COST)
    if type(cost_amount) is not int or cost_amount != BATTLEMAGES_BRACERS_GENERIC_COST:
        raise SemanticChoiceError(f"{BATTLEMAGES_BRACERS_NAME}: optional payment cost must be exactly {{1}}")

    payable = is_generic_mana_payable(host_or_query, controller, cost_amount)
    if not payable:
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap({}),
            auto_continue=AutoContinue(reason="battlemages_bracers_cost_not_payable"),
            preparation_intents=(
                _intent_from_snapshot(
                    controller=controller,
                    source_ref=source_ref,
                    snap=snap,
                    paid=False,
                    cost_amount=cost_amount,
                ),
            ),
        )

    orig_targets = tuple(snap.get("targets") or ())
    legal_targets = _extract_legal_targets(effect, orig_targets)
    continuation = FrozenMap(
        {
            "op": operation,
            "controller": controller,
            "source_ref": source_ref,
            "original_snapshot": snap,
            "legal_targets": list(legal_targets),
            "cost_amount": cost_amount,
        }
    )
    request = SemanticChoiceRequest(
        prompt=f"Pay {{{cost_amount}}} to copy {snap['ref']} with {BATTLEMAGES_BRACERS_NAME}?",
        choice=ScalarChoice(field_name="pay", legal_values=(True, False)),
        public_context=FrozenMap(
            {
                "operation": operation,
                "controller": controller,
                "source_ref": source_ref,
                "original_stack_ref": snap["ref"],
                "cost": dict(BATTLEMAGES_BRACERS_PAYMENT_COST),
                "payable": True,
                "has_targets": bool(orig_targets),
            }
        ),
    )
    return SemanticChoicePreparation(request=request, continuation_effect=continuation)


def _complete_payment(
    continuation_effect: Mapping[str, Any],
    response: Mapping[str, Any],
    host_or_query: Any,
) -> SemanticChoiceCompletion:
    if not isinstance(response, Mapping) or "pay" not in response:
        raise SemanticChoiceError(f"{BATTLEMAGES_BRACERS_NAME}: missing boolean 'pay' choice")
    pay = response["pay"]
    if type(pay) is not bool:
        raise SemanticChoiceError(f"{BATTLEMAGES_BRACERS_NAME}: 'pay' choice must be a boolean")

    controller = str(continuation_effect.get("controller") or "")
    source_ref = str(continuation_effect.get("source_ref") or "")
    cost_amount = int(continuation_effect.get("cost_amount", BATTLEMAGES_BRACERS_GENERIC_COST))
    snap = _snapshot_from_effect(continuation_effect)
    if not controller or not snap.get("ref"):
        raise SemanticChoiceError(f"{BATTLEMAGES_BRACERS_NAME}: malformed payment continuation")

    if not pay:
        return SemanticChoiceCompletion(
            intents=(
                _intent_from_snapshot(
                    controller=controller,
                    source_ref=source_ref,
                    snap=snap,
                    paid=False,
                    cost_amount=cost_amount,
                ),
            )
        )

    if not is_generic_mana_payable(host_or_query, controller, cost_amount):
        raise SemanticChoiceError(f"{BATTLEMAGES_BRACERS_NAME}: optional payment {{{cost_amount}}} is no longer payable")

    orig_targets = tuple(snap.get("targets") or ())
    if not orig_targets:
        return SemanticChoiceCompletion(
            intents=(
                _intent_from_snapshot(
                    controller=controller,
                    source_ref=source_ref,
                    snap=snap,
                    paid=True,
                    new_targets=None,
                    cost_amount=cost_amount,
                ),
            )
        )

    legal_targets = _extract_legal_targets(continuation_effect, orig_targets)
    return SemanticChoiceCompletion(
        prepend_effects=(
            FrozenMap(
                {
                    "op": BATTLEMAGES_BRACERS_RETARGET_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "original_snapshot": snap,
                    "legal_targets": list(legal_targets),
                    "cost_amount": cost_amount,
                }
            ),
        )
    )


@dataclass(frozen=True)
class BattlemagesBracersPaymentChoiceHandler:
    """Optional ``{1}`` payment choice handler for Battlemage's Bracers."""

    handler_id: str = BATTLEMAGES_BRACERS_PAYMENT_HANDLER_ID
    operation: str = BATTLEMAGES_BRACERS_PAYMENT_OP
    capability: str = BATTLEMAGES_BRACERS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.12", "CR 602.2", "CR 603.2", "CR 605.1a", "CR 608.2d", "CR 707.10")
    capability_dependencies: tuple[str, ...] = (BATTLEMAGES_BRACERS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        return _prepare_payment(host_or_query, item, effect, operation=self.operation)

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Mapping[str, Any],
    ) -> SemanticChoiceCompletion:
        return _complete_payment(continuation_effect, response, host_or_query)


@dataclass(frozen=True)
class BattlemagesBracersEntryChoiceHandler:
    """Entry op alias matching ``p2_wire_specs/battlemages_bracers.json``."""

    handler_id: str = BATTLEMAGES_BRACERS_HANDLER_ID
    operation: str = BATTLEMAGES_BRACERS_OP
    capability: str = BATTLEMAGES_BRACERS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.12", "CR 602.2", "CR 603.2", "CR 605.1a", "CR 608.2d", "CR 707.10")
    capability_dependencies: tuple[str, ...] = (BATTLEMAGES_BRACERS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        return _prepare_payment(host_or_query, item, effect, operation=self.operation)

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Mapping[str, Any],
    ) -> SemanticChoiceCompletion:
        return _complete_payment(continuation_effect, response, host_or_query)


@dataclass(frozen=True)
class BattlemagesBracersRetargetChoiceHandler:
    """Optional new-targets selection handler for the copied activated ability."""

    handler_id: str = BATTLEMAGES_BRACERS_RETARGET_HANDLER_ID
    operation: str = BATTLEMAGES_BRACERS_RETARGET_OP
    capability: str = BATTLEMAGES_BRACERS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.7d", "CR 707.10", "CR 707.10c")
    capability_dependencies: tuple[str, ...] = (BATTLEMAGES_BRACERS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        snap = _snapshot_from_effect(effect)
        orig_targets = tuple(snap.get("targets") or ())
        if not controller or not snap.get("ref") or not orig_targets:
            raise SemanticChoiceError(f"{BATTLEMAGES_BRACERS_NAME}: retarget choice requires a targeted activation")
        legal_targets = _extract_legal_targets(effect, orig_targets)
        cost_amount = int(effect.get("cost_amount", BATTLEMAGES_BRACERS_GENERIC_COST))
        schema = FrozenMap(
            {
                "count": len(orig_targets),
                "legal_refs": list(legal_targets),
                "distinct": len(orig_targets) == len(set(orig_targets)),
            }
        )
        continuation = FrozenMap(
            {
                "op": self.operation,
                "controller": controller,
                "source_ref": source_ref,
                "original_snapshot": snap,
                "legal_targets": list(legal_targets),
                "cost_amount": cost_amount,
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose new targets for the copy of {snap['ref']} (optional).",
            choice=TargetAssignmentChoice(
                target_schema=schema,
                default_targets=orig_targets,
                optional=True,
                may_retain_each_default=True,
            ),
            public_context=FrozenMap(
                {
                    "operation": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "original_stack_ref": snap["ref"],
                    "default_targets": list(orig_targets),
                    "legal_targets": list(legal_targets),
                }
            ),
        )
        return SemanticChoicePreparation(request=request, continuation_effect=continuation)

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Mapping[str, Any],
    ) -> SemanticChoiceCompletion:
        if not isinstance(response, Mapping):
            raise SemanticChoiceError(f"{BATTLEMAGES_BRACERS_NAME}: retarget response must be a mapping")
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        cost_amount = int(continuation_effect.get("cost_amount", BATTLEMAGES_BRACERS_GENERIC_COST))
        snap = _snapshot_from_effect(continuation_effect)
        orig_targets = tuple(snap.get("targets") or ())
        legal_targets = set(_extract_legal_targets(continuation_effect, orig_targets))

        raw_targets = response.get("targets")
        if raw_targets is None:
            chosen = orig_targets
        elif isinstance(raw_targets, (list, tuple)):
            if any(not isinstance(entry, str) or not entry for entry in raw_targets):
                raise SemanticChoiceError(f"{BATTLEMAGES_BRACERS_NAME}: copy targets must be nonempty strings")
            chosen = tuple(raw_targets)
        else:
            raise SemanticChoiceError(f"{BATTLEMAGES_BRACERS_NAME}: 'targets' must be a list or omitted")

        if len(chosen) != len(orig_targets):
            raise SemanticChoiceError(
                f"{BATTLEMAGES_BRACERS_NAME}: copy requires {len(orig_targets)} target(s), got {len(chosen)}"
            )
        illegal = [target for target in chosen if target not in legal_targets]
        if illegal:
            raise SemanticChoiceError(
                f"{BATTLEMAGES_BRACERS_NAME}: illegal copy target(s): {illegal!r}"
            )
        if len(orig_targets) == len(set(orig_targets)) and len(chosen) != len(set(chosen)):
            raise SemanticChoiceError(
                f"{BATTLEMAGES_BRACERS_NAME}: copy targets must be distinct"
            )

        return SemanticChoiceCompletion(
            intents=(
                _intent_from_snapshot(
                    controller=controller,
                    source_ref=source_ref,
                    snap=snap,
                    paid=True,
                    new_targets=chosen,
                    cost_amount=cost_amount,
                ),
            )
        )


BATTLEMAGES_BRACERS_CHOICE_HANDLERS: tuple[Any, ...] = (
    BattlemagesBracersEntryChoiceHandler(),
    BattlemagesBracersPaymentChoiceHandler(),
    BattlemagesBracersRetargetChoiceHandler(),
)

__all__ = [
    "BATTLEMAGES_BRACERS_CHOICE_HANDLERS",
    "BattlemagesBracersEntryChoiceHandler",
    "BattlemagesBracersPaymentChoiceHandler",
    "BattlemagesBracersRetargetChoiceHandler",
]
