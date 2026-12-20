"""Semantic choice handlers for noncreature-cast optional {1} tap-and-freeze
(Quiet Contemplation) and blocking-creature destruction granting trample to
declared-blocked attackers until end of turn (Ride Down).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.noncreature_tap_freeze_and_blocker_trample import (
    QUIET_CONTEMPLATION_CAPABILITY,
    QUIET_CONTEMPLATION_HANDLER_ID,
    QUIET_CONTEMPLATION_NAME,
    QUIET_CONTEMPLATION_OP,
    QUIET_CONTEMPLATION_PAYMENT_COST,
    QuietContemplationIntent,
    RIDE_DOWN_CAPABILITY,
    RIDE_DOWN_HANDLER_ID,
    RIDE_DOWN_NAME,
    RIDE_DOWN_OP,
    RideDownIntent,
    can_pay_generic_mana,
    legal_blocking_creature_refs,
    legal_opponent_creature_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import (
    shared_extract_single_ref_da9b516e as _extract_single_ref,
)


def _extract_scalar_value(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        val = response.get(field_name)
        if val is None and "value" in response:
            val = response.get("value")
        return str(val).strip().lower() if val is not None else ""
    if hasattr(response, "values") and isinstance(getattr(response, "values"), Mapping):
        val = getattr(response, "values").get(field_name)
        return str(val).strip().lower() if val is not None else ""
    if hasattr(response, field_name):
        val = getattr(response, field_name)
        return str(val).strip().lower() if val is not None else ""
    return ""


# ---------------------------------------------------------------------------
# Quiet Contemplation
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class QuietContemplationChoiceHandler:
    handler_id: str = QUIET_CONTEMPLATION_HANDLER_ID
    operation: str = QUIET_CONTEMPLATION_OP
    capability: str = QUIET_CONTEMPLATION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 118.12",
        "CR 502.3",
        "CR 603.2",
        "CR 603.5",
        "CR 608.2b",
        "CR 611.2b",
        "CR 701.21a",
    )
    capability_dependencies: tuple[str, ...] = (QUIET_CONTEMPLATION_CAPABILITY,)

    def _validate_target(self, target_ref: str, legal_refs: tuple[str, ...]) -> str:
        if not target_ref or target_ref not in set(legal_refs):
            raise SemanticChoiceError(
                f"{QUIET_CONTEMPLATION_NAME}: illegal target_ref {target_ref!r} "
                "(must be a creature an opponent controls on the battlefield)"
            )
        return target_ref

    def _build_payment_request(
        self,
        host_or_query: Any,
        controller: str,
        source_ref: str,
        target_ref: str,
    ) -> SemanticChoicePreparation:
        affordable = can_pay_generic_mana(
            host_or_query, controller, QUIET_CONTEMPLATION_PAYMENT_COST
        )
        legal_values = ("pay", "decline") if affordable else ("decline",)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{QUIET_CONTEMPLATION_NAME}: You may pay {{1}}. "
                    f"If you do, tap {target_ref} and it doesn't untap during "
                    "its controller's next untap step."
                ),
                choice=ScalarChoice(
                    field_name="pay_mana",
                    legal_values=legal_values,
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card": QUIET_CONTEMPLATION_NAME,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_ref": target_ref,
                        "stage": "pay_optional_cost",
                        "cost": "{1}",
                    }
                ),
                simultaneous_actors=(controller,),
            ),
            continuation_effect=FrozenMap(
                {
                    "op": QUIET_CONTEMPLATION_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "stage": "pay_optional_cost",
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_opponent_creature_refs(host_or_query, controller)

        # Explicit target + explicit payment decision (auto-continue).
        if "target_ref" in effect and "pay_mana" in effect:
            target_ref = str(effect.get("target_ref") or "")
            pay_mana = bool(effect.get("pay_mana"))
            if not target_ref:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="quiet_contemplation_no_target"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        QuietContemplationIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_ref="",
                            pay_mana=False,
                            fizzled=True,
                        ),
                    ),
                )
            self._validate_target(target_ref, legal_refs)
            if pay_mana and not can_pay_generic_mana(
                host_or_query, controller, QUIET_CONTEMPLATION_PAYMENT_COST
            ):
                raise SemanticChoiceError(
                    f"{QUIET_CONTEMPLATION_NAME}: cannot pay {{1}} — insufficient mana"
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="quiet_contemplation_explicit_resolution"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    QuietContemplationIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        pay_mana=pay_mana,
                        fizzled=False,
                    ),
                ),
            )

        # Target already selected; ask whether to pay {1} on resolution (Ruling 3).
        if "target_ref" in effect and str(effect.get("target_ref") or ""):
            target_ref = self._validate_target(str(effect.get("target_ref") or ""), legal_refs)
            return self._build_payment_request(host_or_query, controller, source_ref, target_ref)

        # No legal opponent creatures on battlefield -> fizzle cleanly.
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="quiet_contemplation_no_legal_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    QuietContemplationIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                        pay_mana=False,
                        fizzled=True,
                    ),
                ),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{QUIET_CONTEMPLATION_NAME}: Choose target creature an opponent controls."
                ),
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card": QUIET_CONTEMPLATION_NAME,
                        "controller": controller,
                        "source_ref": source_ref,
                        "stage": "choose_target",
                    }
                ),
                simultaneous_actors=(controller,),
            ),
            continuation_effect=FrozenMap(
                {
                    "op": QUIET_CONTEMPLATION_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "stage": "choose_target",
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(
            continuation_effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            continuation_effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        stage = str(continuation_effect.get("stage") or "choose_target")
        legal_refs = legal_opponent_creature_refs(host_or_query, controller)

        if stage == "pay_optional_cost":
            target_ref = str(continuation_effect.get("target_ref") or "")
            decision = _extract_scalar_value(response, "pay_mana")
            if decision not in ("pay", "decline"):
                raise SemanticChoiceError(
                    f"{QUIET_CONTEMPLATION_NAME}: invalid pay_mana choice {decision!r}"
                )
            pay_mana = decision == "pay"
            if pay_mana and not can_pay_generic_mana(
                host_or_query, controller, QUIET_CONTEMPLATION_PAYMENT_COST
            ):
                raise SemanticChoiceError(
                    f"{QUIET_CONTEMPLATION_NAME}: cannot pay {{1}} — insufficient mana"
                )
            return SemanticChoiceCompletion(
                intents=(
                    QuietContemplationIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        pay_mana=pay_mana,
                        fizzled=False,
                    ),
                ),
                prepend_effects=(),
                repeat_effect=None,
            )

        # Stage: choose_target -> prepend payment decision effect for resolution.
        target_ref = _extract_single_ref(response, "target_ref")
        self._validate_target(target_ref, legal_refs)
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                FrozenMap(
                    {
                        "op": QUIET_CONTEMPLATION_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_ref": target_ref,
                        "stage": "pay_optional_cost",
                    }
                ),
            ),
            repeat_effect=None,
        )


# ---------------------------------------------------------------------------
# Ride Down
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RideDownChoiceHandler:
    handler_id: str = RIDE_DOWN_HANDLER_ID
    operation: str = RIDE_DOWN_OP
    capability: str = RIDE_DOWN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 509.1a",
        "CR 509.1h",
        "CR 608.2b",
        "CR 608.2c",
        "CR 611.2a",
        "CR 701.7a",
        "CR 702.12b",
        "CR 702.19d",
    )
    capability_dependencies: tuple[str, ...] = (RIDE_DOWN_CAPABILITY,)

    def _validate_target(self, target_ref: str, legal_refs: tuple[str, ...]) -> str:
        if not target_ref or target_ref not in set(legal_refs):
            raise SemanticChoiceError(
                f"{RIDE_DOWN_NAME}: illegal target_ref {target_ref!r} "
                "(must be a blocking creature on the battlefield)"
            )
        return target_ref

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_blocking_creature_refs(host_or_query)

        if "target_ref" in effect:
            target_ref = str(effect.get("target_ref") or "")
            if not target_ref:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="ride_down_no_target"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        RideDownIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_ref="",
                            fizzled=True,
                        ),
                    ),
                )
            self._validate_target(target_ref, legal_refs)
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="ride_down_explicit_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    RideDownIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        fizzled=False,
                    ),
                ),
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="ride_down_no_legal_blockers"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    RideDownIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                        fizzled=True,
                    ),
                ),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{RIDE_DOWN_NAME}: Choose target blocking creature to destroy.",
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card": RIDE_DOWN_NAME,
                        "controller": controller,
                        "source_ref": source_ref,
                    }
                ),
                simultaneous_actors=(controller,),
            ),
            continuation_effect=FrozenMap(
                {
                    "op": RIDE_DOWN_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(
            continuation_effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            continuation_effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        legal_refs = legal_blocking_creature_refs(host_or_query)
        target_ref = _extract_single_ref(response, "target_ref")
        self._validate_target(target_ref, legal_refs)
        return SemanticChoiceCompletion(
            intents=(
                RideDownIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    fizzled=False,
                ),
            ),
            prepend_effects=(),
            repeat_effect=None,
        )


NONCREATURE_TAP_FREEZE_AND_BLOCKER_TRAMPLE_HANDLERS: tuple[Any, ...] = (
    QuietContemplationChoiceHandler(),
    RideDownChoiceHandler(),
)
