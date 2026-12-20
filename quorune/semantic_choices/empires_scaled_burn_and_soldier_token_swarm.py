"""Semantic choice handlers for:
- Scepter of Empires ({T}: This artifact deals 1 damage to target player or
  planeswalker. It deals 3 damage instead if you control artifacts named Crown
  of Empires and Throne of Empires.)
- Throne of Empires ({1}, {T}: Create a 1/1 white Soldier creature token.
  Create five of those tokens instead if you control artifacts named Crown of
  Empires and Scepter of Empires.)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.empires_scaled_burn_and_soldier_token_swarm import (
    SCEPTER_OF_EMPIRES_CAPABILITY,
    SCEPTER_OF_EMPIRES_HANDLER_ID,
    SCEPTER_OF_EMPIRES_NAME,
    SCEPTER_OF_EMPIRES_OP,
    THRONE_OF_EMPIRES_CAPABILITY,
    THRONE_OF_EMPIRES_HANDLER_ID,
    THRONE_OF_EMPIRES_NAME,
    THRONE_OF_EMPIRES_OP,
    ScepterOfEmpiresBurnIntent,
    ThroneOfEmpiresTokenSwarmIntent,
    classify_scepter_target,
    scepter_damage_amount,
    throne_token_count,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
)


def _optional_int(raw: Any) -> int | None:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


@dataclass(frozen=True)
class ScepterOfEmpiresBurnChoiceHandler:
    """Choice handler for Scepter of Empires: no interactive choice is required
    on resolution. Validates the target player or planeswalker and checks
    whether Crown of Empires and Throne of Empires are controlled artifacts on
    resolution (2011-09-22 rulings).
    """

    handler_id: str = SCEPTER_OF_EMPIRES_HANDLER_ID
    operation: str = SCEPTER_OF_EMPIRES_OP
    capability: str = SCEPTER_OF_EMPIRES_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "115.1c",
        "120.1",
        "120.3a",
        "120.3c",
        "201.2",
        "301.1",
        "306.8",
        "602.1",
        "608.2b",
        "608.2h",
        "704.5i",
    )
    capability_dependencies: tuple[str, ...] = (SCEPTER_OF_EMPIRES_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        targets = getattr(item, "targets", ()) or ()
        target_ref = str(
            effect.get("target_ref")
            or (targets[0] if len(targets) >= 1 else "")
            or ""
        )
        turn_seq = _optional_int(effect.get("turn_sequence"))

        target_kind, target_legal = classify_scepter_target(host_or_query, target_ref)
        damage_amount, empires_complete = scepter_damage_amount(host_or_query, controller)
        if not target_legal:
            reason = "scepter_of_empires_target_illegal_fizzle"
        elif empires_complete:
            reason = "scepter_of_empires_empire_bonus_no_choice_required"
        else:
            reason = "scepter_of_empires_base_damage_no_choice_required"

        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": SCEPTER_OF_EMPIRES_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "target_kind": target_kind,
                    "target_legal": target_legal,
                    "damage_amount": damage_amount,
                    "empires_complete": empires_complete,
                    "turn_sequence": turn_seq,
                }
            ),
            preparation_intents=(
                ScepterOfEmpiresBurnIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    target_kind=target_kind,
                    target_legal=target_legal,
                    damage_amount=damage_amount,
                    empires_complete=empires_complete,
                    turn_sequence=turn_seq,
                ),
            ),
            auto_continue=AutoContinue(reason=reason),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
        *,
        actor: str | None = None,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{SCEPTER_OF_EMPIRES_NAME} does not require an interactive choice on resolution."
        )


@dataclass(frozen=True)
class ThroneOfEmpiresTokenSwarmChoiceHandler:
    """Choice handler for Throne of Empires: no interactive choice is required
    on resolution. Checks whether Crown of Empires and Scepter of Empires are
    controlled artifacts on resolution to create 5 Soldier tokens instead of 1
    (2011-09-22 rulings).
    """

    handler_id: str = THRONE_OF_EMPIRES_HANDLER_ID
    operation: str = THRONE_OF_EMPIRES_OP
    capability: str = THRONE_OF_EMPIRES_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "111.1",
        "111.10",
        "201.2",
        "301.1",
        "602.1",
        "608.2h",
        "701.7",
        "701.7a",
    )
    capability_dependencies: tuple[str, ...] = (THRONE_OF_EMPIRES_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        turn_seq = _optional_int(effect.get("turn_sequence"))

        token_count, empires_complete = throne_token_count(host_or_query, controller)
        reason = (
            "throne_of_empires_empire_bonus_no_choice_required"
            if empires_complete
            else "throne_of_empires_base_token_no_choice_required"
        )

        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": THRONE_OF_EMPIRES_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "token_count": token_count,
                    "empires_complete": empires_complete,
                    "turn_sequence": turn_seq,
                }
            ),
            preparation_intents=(
                ThroneOfEmpiresTokenSwarmIntent(
                    controller=controller,
                    source_ref=source_ref,
                    token_count=token_count,
                    empires_complete=empires_complete,
                    turn_sequence=turn_seq,
                ),
            ),
            auto_continue=AutoContinue(reason=reason),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
        *,
        actor: str | None = None,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{THRONE_OF_EMPIRES_NAME} does not require an interactive choice on resolution."
        )


EMPIRES_SCALED_BURN_AND_SOLDIER_TOKEN_SWARM_CHOICE_HANDLERS: tuple[Any, ...] = (
    ScepterOfEmpiresBurnChoiceHandler(),
    ThroneOfEmpiresTokenSwarmChoiceHandler(),
)

__all__ = [
    "EMPIRES_SCALED_BURN_AND_SOLDIER_TOKEN_SWARM_CHOICE_HANDLERS",
    "ScepterOfEmpiresBurnChoiceHandler",
    "ThroneOfEmpiresTokenSwarmChoiceHandler",
]
