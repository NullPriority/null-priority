"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-335``
(``p2-b7-35``).

1. ``DemonfireChoiceHandler`` — Deal X damage to any target; if a creature dealt
   damage this way would die this turn, exile it instead; with hellbent (no
   cards in hand), the spell can't be countered and the damage can't be
   prevented.
2. ``RubblebeltRaidersChoiceHandler`` — Whenever this creature attacks, put a
   +1/+1 counter on it for each attacking creature you control (auto-continue).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_35_runtime import (
    DEMONFIRE_CAPABILITY,
    DEMONFIRE_HANDLER_ID,
    DEMONFIRE_NAME,
    DEMONFIRE_OP,
    RUBBLEBELT_RAIDERS_CAPABILITY,
    RUBBLEBELT_RAIDERS_HANDLER_ID,
    RUBBLEBELT_RAIDERS_NAME,
    RUBBLEBELT_RAIDERS_OP,
    DemonfireIntent,
    RubblebeltRaidersIntent,
    _resolve_state,
    demonfire_legal_targets,
    is_demonfire_hellbent,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_target_choice(response: Any) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in ("target", "value", "choice"):
            if key in response:
                return _extract_target_choice(response[key])
    raise SemanticChoiceError(
        f"Expected target string for '{DEMONFIRE_NAME}', got {response!r}"
    )


def _extract_nonneg_int(val: Any, default: int = 0) -> int:
    if isinstance(val, bool) or val is None:
        return default
    try:
        return max(0, int(val))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class DemonfireChoiceHandler:
    handler_id: str = DEMONFIRE_HANDLER_ID
    operation: str = DEMONFIRE_OP
    capability: str = DEMONFIRE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3",
        "CR 115.1a",
        "CR 120.3",
        "CR 207.2c",
        "CR 400.7",
        "CR 614.1a",
        "CR 615.12",
    )
    capability_dependencies: tuple[str, ...] = (DEMONFIRE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = _extract_nonneg_int(effect.get("x_value", 0), 0)
        target_ref = str(effect.get("target_ref") or "")
        target_player = str(effect.get("target_player") or "")
        prevent_damage = bool(effect.get("prevent_damage", False))
        hellbent = is_demonfire_hellbent(host_or_query, controller)

        if target_ref or target_player:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=(
                        "demonfire_resolve_hellbent"
                        if hellbent
                        else "demonfire_resolve"
                    )
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    DemonfireIntent(
                        controller=controller,
                        source_ref=source_ref,
                        x_value=x_value,
                        target_ref=target_ref,
                        target_player=target_player,
                        prevent_damage=prevent_damage,
                    ),
                ),
            )

        legal_targets = demonfire_legal_targets(host_or_query)
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="demonfire_no_legal_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    DemonfireIntent(
                        controller=controller,
                        source_ref=source_ref,
                        x_value=x_value,
                        prevent_damage=prevent_damage,
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["x_value"] = x_value
        continuation["prevent_damage"] = prevent_damage

        request = SemanticChoiceRequest(
            prompt=f"{DEMONFIRE_NAME}: Choose any target for {x_value} damage.",
            choice=ScalarChoice(
                field_name="target",
                legal_values=legal_targets,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DEMONFIRE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_value,
                    "hellbent": hellbent,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = _extract_nonneg_int(effect.get("x_value", 0), 0)
        prevent_damage = bool(effect.get("prevent_damage", False))
        selected = _extract_target_choice(response)
        legal_targets = demonfire_legal_targets(host_or_query)
        if selected not in legal_targets:
            raise SemanticChoiceError(
                f"Illegal target for {DEMONFIRE_NAME}: {selected!r}"
            )
        state = _resolve_state(host_or_query)
        players = getattr(state, "players", None) or {}
        if selected in players:
            target_player = selected
            target_ref = ""
        else:
            target_player = ""
            target_ref = selected
        return SemanticChoiceCompletion(
            intents=(
                DemonfireIntent(
                    controller=controller,
                    source_ref=source_ref,
                    x_value=x_value,
                    target_ref=target_ref,
                    target_player=target_player,
                    prevent_damage=prevent_damage,
                ),
            ),
        )


@dataclass(frozen=True)
class RubblebeltRaidersChoiceHandler:
    handler_id: str = RUBBLEBELT_RAIDERS_HANDLER_ID
    operation: str = RUBBLEBELT_RAIDERS_OP
    capability: str = RUBBLEBELT_RAIDERS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1a",
        "CR 400.7",
        "CR 508.1",
        "CR 603.2",
        "CR 608.2",
    )
    capability_dependencies: tuple[str, ...] = (RUBBLEBELT_RAIDERS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        explicit_count = effect.get("explicit_attacking_count")
        parsed_count = (
            _extract_nonneg_int(explicit_count, 0)
            if explicit_count is not None
            else None
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="rubblebelt_raiders_add_counters"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                RubblebeltRaidersIntent(
                    controller=controller,
                    source_ref=source_ref,
                    explicit_attacking_count=parsed_count,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{RUBBLEBELT_RAIDERS_NAME} has no interactive choice to complete"
        )


P2_B7_35_CHOICE_HANDLERS = (
    DemonfireChoiceHandler(),
    RubblebeltRaidersChoiceHandler(),
)
