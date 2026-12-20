"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-280``
(``p2-b6-40``).

1. ``TandemTakedownChoiceHandler`` — Selects up to two target creatures you
   control (each gets +1/+0 until end of turn) and prepends defender target
   selection.
2. ``TandemTakedownTargetChoiceHandler`` — Selects another target creature,
   planeswalker, or battle on the battlefield and emits ``TandemTakedownIntent``.
3. ``PorcelainZealotChoiceHandler`` — Beginning-of-combat trigger targeting a
   creature you control (+1/+1 until end of turn, or +2/+2 instead if it has
   toxic).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_tandem_porcelain_runtime import (
    PORCELAIN_ZEALOT_CAPABILITY,
    PORCELAIN_ZEALOT_HANDLER_ID,
    PORCELAIN_ZEALOT_NAME,
    PORCELAIN_ZEALOT_OP,
    TANDEM_TAKEDOWN_CAPABILITY,
    TANDEM_TAKEDOWN_HANDLER_ID,
    TANDEM_TAKEDOWN_NAME,
    TANDEM_TAKEDOWN_OP,
    TANDEM_TAKEDOWN_TARGET_HANDLER_ID,
    TANDEM_TAKEDOWN_TARGET_OP,
    PorcelainZealotIntent,
    TandemTakedownIntent,
    _current_turn_sequence,
    legal_own_creatures,
    legal_tandem_takedown_targets,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "object_ref",
            "creature_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


def _extract_multi_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        out: list[str] = []
        for entry in response:
            if not isinstance(entry, str):
                raise SemanticChoiceError(f"Non-string ref in multi-ref response: {type(entry).__name__}")
            out.append(entry)
        return tuple(out)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "own_creature_refs",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
        return ()
    raise SemanticChoiceError(f"Unsupported multi-ref response: {type(response).__name__}")


@dataclass(frozen=True)
class TandemTakedownChoiceHandler:
    handler_id: str = TANDEM_TAKEDOWN_HANDLER_ID
    operation: str = TANDEM_TAKEDOWN_OP
    capability: str = TANDEM_TAKEDOWN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1a", "CR 120.2", "CR 608.2b", "CR 613.4c")
    capability_dependencies: tuple[str, ...] = (TANDEM_TAKEDOWN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        own_refs = legal_own_creatures(host_or_query, controller)
        all_targets = legal_tandem_takedown_targets(host_or_query)
        if not all_targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        if not own_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_own_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{TANDEM_TAKEDOWN_NAME}: Choose up to two target creatures you control.",
            choice=ObjectChoice(
                field_name="own_creature_refs",
                legal_refs=own_refs,
                zones=("battlefield",),
                minimum=0,
                maximum=min(2, len(own_refs)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": TANDEM_TAKEDOWN_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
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
        own_refs = _extract_multi_refs(response, "own_creature_refs")
        if len(own_refs) > 2:
            raise SemanticChoiceError(
                f"Tandem Takedown allows at most 2 creatures you control, got {len(own_refs)}"
            )
        if len(set(own_refs)) != len(own_refs):
            raise SemanticChoiceError("Tandem Takedown targets must be distinct")
        legal = set(legal_own_creatures(host_or_query, controller))
        for ref in own_refs:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal own creature target for Tandem Takedown: {ref}"
                )
        next_effect = FrozenMap(
            {
                "op": TANDEM_TAKEDOWN_TARGET_OP,
                "controller": controller,
                "source_ref": source_ref,
                "own_creature_refs": list(own_refs),
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class TandemTakedownTargetChoiceHandler:
    handler_id: str = TANDEM_TAKEDOWN_TARGET_HANDLER_ID
    operation: str = TANDEM_TAKEDOWN_TARGET_OP
    capability: str = TANDEM_TAKEDOWN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.3", "CR 120.2", "CR 120.3", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (TANDEM_TAKEDOWN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        own_refs = tuple(str(r) for r in (effect.get("own_creature_refs") or ()))
        candidates = legal_tandem_takedown_targets(host_or_query, excluded_refs=own_refs)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_another_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{TANDEM_TAKEDOWN_NAME}: Choose another target creature, planeswalker, or battle.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=candidates,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(candidates)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": TANDEM_TAKEDOWN_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "own_creature_refs": list(own_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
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
        own_refs = tuple(str(r) for r in (effect.get("own_creature_refs") or ()))
        target_ref = _extract_single_ref(response, "target_ref")
        legal = set(legal_tandem_takedown_targets(host_or_query, excluded_refs=own_refs))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal defender target for Tandem Takedown: {target_ref}"
            )
        turn_seq = _current_turn_sequence(host_or_query)
        intent = TandemTakedownIntent(
            controller=controller,
            source_ref=source_ref,
            own_creature_refs=own_refs,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class PorcelainZealotChoiceHandler:
    handler_id: str = PORCELAIN_ZEALOT_HANDLER_ID
    operation: str = PORCELAIN_ZEALOT_OP
    capability: str = PORCELAIN_ZEALOT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 507.1", "CR 603.2", "CR 613.4c", "CR 702.164")
    capability_dependencies: tuple[str, ...] = (PORCELAIN_ZEALOT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        own_refs = legal_own_creatures(host_or_query, controller)
        if not own_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_own_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{PORCELAIN_ZEALOT_NAME}: Choose target creature you control.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=own_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(own_refs)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": PORCELAIN_ZEALOT_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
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
        target_ref = _extract_single_ref(response, "target_ref")
        legal = set(legal_own_creatures(host_or_query, controller))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature target for Porcelain Zealot: {target_ref}"
            )
        turn_seq = _current_turn_sequence(host_or_query)
        intent = PorcelainZealotIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_40_CHOICE_HANDLERS: tuple[Any, ...] = (
    TandemTakedownChoiceHandler(),
    TandemTakedownTargetChoiceHandler(),
    PorcelainZealotChoiceHandler(),
)
