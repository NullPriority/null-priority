"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-261``
(``p2-b6-21``).

1. ``PurphorosInterventionChoiceHandler`` — Modal selection between:
   - ``"token"``: Create an X/1 red Elemental creature token with trample and
     haste; sacrifice it at the beginning of the next end step.
   - ``"damage"``: Deal twice X damage to target creature or planeswalker.
2. ``PurphorosInterventionTargetChoiceHandler`` — Selects the target creature
   or planeswalker for the damage mode.
3. ``SteerClearChoiceHandler`` — Selects the target attacking or blocking
   creature and applies 2 damage (or 4 if a Mount was controlled as cast).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_damage_removal_07_runtime import (
    PURPHOROS_CAPABILITY,
    PURPHOROS_HANDLER_ID,
    PURPHOROS_MODE_DAMAGE,
    PURPHOROS_MODE_TOKEN,
    PURPHOROS_NAME,
    PURPHOROS_OP,
    PURPHOROS_TARGET_HANDLER_ID,
    PURPHOROS_TARGET_OP,
    STEER_CLEAR_CAPABILITY,
    STEER_CLEAR_HANDLER_ID,
    STEER_CLEAR_MOUNT_SNAPSHOT_KEY,
    STEER_CLEAR_NAME,
    STEER_CLEAR_OP,
    PurphorosInterventionDamageIntent,
    PurphorosInterventionTokenIntent,
    SteerClearDamageIntent,
    _current_turn_sequence,
    legal_purphoros_damage_targets,
    legal_purphoros_modes,
    legal_steer_clear_targets,
    resolve_purphoros_x,
    snapshot_steer_clear_cast,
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


def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "mode",
            "target_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-value response: {type(response).__name__}")


@dataclass(frozen=True)
class PurphorosInterventionChoiceHandler:
    handler_id: str = PURPHOROS_HANDLER_ID
    operation: str = PURPHOROS_OP
    capability: str = PURPHOROS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 107.3", "CR 111.1", "CR 120.3", "CR 603.7", "CR 700.2")
    capability_dependencies: tuple[str, ...] = (PURPHOROS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_val = resolve_purphoros_x(item, effect)
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        modes = legal_purphoros_modes(host_or_query)
        request = SemanticChoiceRequest(
            prompt=f"{PURPHOROS_NAME}: Choose one (X={x_val}).",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=modes,
            ),
            public_context=FrozenMap(
                {
                    "card_name": PURPHOROS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_val,
                    "turn_sequence": turn_seq,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_val,
                    "turn_sequence": turn_seq,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        mode = _extract_single_value(response, "mode")
        modes = legal_purphoros_modes(host_or_query)
        if mode not in modes:
            raise SemanticChoiceError(f"Illegal mode {mode!r} for {PURPHOROS_NAME}; legal={modes!r}")

        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_val = resolve_purphoros_x(item, effect)
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))

        if mode == PURPHOROS_MODE_TOKEN:
            return SemanticChoiceCompletion(
                intents=(
                    PurphorosInterventionTokenIntent(
                        controller=controller,
                        source_ref=source_ref,
                        x_value=x_val,
                        turn_sequence=turn_seq,
                    ),
                ),
                prepend_effects=(),
            )

        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                FrozenMap(
                    {
                        "op": PURPHOROS_TARGET_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "x_value": x_val,
                    }
                ),
            ),
        )


@dataclass(frozen=True)
class PurphorosInterventionTargetChoiceHandler:
    handler_id: str = PURPHOROS_TARGET_HANDLER_ID
    operation: str = PURPHOROS_TARGET_OP
    capability: str = PURPHOROS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 107.3", "CR 120.3", "CR 608.2b", "CR 700.2")
    capability_dependencies: tuple[str, ...] = (PURPHOROS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_val = resolve_purphoros_x(item, effect)
        legal_refs = legal_purphoros_damage_targets(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{PURPHOROS_NAME}: Choose target creature or planeswalker ({x_val * 2} damage).",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": PURPHOROS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_val,
                    "damage": x_val * 2,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_val,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        target_ref = _extract_single_value(response, "target_ref")
        legal_refs = legal_purphoros_damage_targets(host_or_query)
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target {target_ref!r} for {PURPHOROS_NAME}; legal={legal_refs!r}"
            )
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_val = resolve_purphoros_x(item, effect)
        return SemanticChoiceCompletion(
            intents=(
                PurphorosInterventionDamageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    x_value=x_val,
                ),
            ),
            prepend_effects=(),
        )


@dataclass(frozen=True)
class SteerClearChoiceHandler:
    handler_id: str = STEER_CLEAR_HANDLER_ID
    operation: str = STEER_CLEAR_OP
    capability: str = STEER_CLEAR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3e", "CR 508.1", "CR 509.1", "CR 608.2b", "CR 608.2h")
    capability_dependencies: tuple[str, ...] = (STEER_CLEAR_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        if STEER_CLEAR_MOUNT_SNAPSHOT_KEY in effect:
            controlled_mount = bool(effect[STEER_CLEAR_MOUNT_SNAPSHOT_KEY])
        else:
            item_ctx = getattr(item, "context", None)
            if isinstance(item_ctx, Mapping) and STEER_CLEAR_MOUNT_SNAPSHOT_KEY in item_ctx:
                controlled_mount = bool(item_ctx[STEER_CLEAR_MOUNT_SNAPSHOT_KEY])
            else:
                controlled_mount = snapshot_steer_clear_cast(host_or_query, controller)

        legal_refs = legal_steer_clear_targets(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )

        request = SemanticChoiceRequest(
            prompt=f"{STEER_CLEAR_NAME}: Choose target attacking or blocking creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": STEER_CLEAR_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    STEER_CLEAR_MOUNT_SNAPSHOT_KEY: controlled_mount,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    STEER_CLEAR_MOUNT_SNAPSHOT_KEY: controlled_mount,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        target_ref = _extract_single_value(response, "target_ref")
        legal_refs = legal_steer_clear_targets(host_or_query)
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target {target_ref!r} for {STEER_CLEAR_NAME}; legal={legal_refs!r}"
            )
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        if STEER_CLEAR_MOUNT_SNAPSHOT_KEY in effect:
            controlled_mount = bool(effect[STEER_CLEAR_MOUNT_SNAPSHOT_KEY])
        else:
            item_ctx = getattr(item, "context", None)
            if isinstance(item_ctx, Mapping) and STEER_CLEAR_MOUNT_SNAPSHOT_KEY in item_ctx:
                controlled_mount = bool(item_ctx[STEER_CLEAR_MOUNT_SNAPSHOT_KEY])
            else:
                controlled_mount = snapshot_steer_clear_cast(host_or_query, controller)

        return SemanticChoiceCompletion(
            intents=(
                SteerClearDamageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    controlled_mount_as_cast=controlled_mount,
                ),
            ),
            prepend_effects=(),
        )


P2_B6_21_CHOICE_HANDLERS: tuple[Any, ...] = (
    PurphorosInterventionChoiceHandler(),
    PurphorosInterventionTargetChoiceHandler(),
    SteerClearChoiceHandler(),
)
