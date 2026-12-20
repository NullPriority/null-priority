"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-263``
(``p2-b6-23``).

1. ``BattlefieldImprovisationChoiceHandler`` — Selects target creature on the
   battlefield, gives it +2/+2 until end of turn, and if it is attacking with
   controlled Equipment available prepends the optional Equipment-attach choice.
2. ``BattlefieldImprovisationAttachChoiceHandler`` — Selects any number
   (including 0) of Equipment you control to attach to the attacking target.
3. ``MisthiossFuryChoiceHandler`` — Selects target creature on the battlefield
   and deals 3 damage to it (plus 2 damage to its controller if you control an
   Equipment on resolution).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_battlefield_misthios_runtime import (
    BATTLEFIELD_IMPROVISATION_ATTACH_HANDLER_ID,
    BATTLEFIELD_IMPROVISATION_ATTACH_OP,
    BATTLEFIELD_IMPROVISATION_CAPABILITY,
    BATTLEFIELD_IMPROVISATION_HANDLER_ID,
    BATTLEFIELD_IMPROVISATION_NAME,
    BATTLEFIELD_IMPROVISATION_OP,
    MISTHIOSS_FURY_CAPABILITY,
    MISTHIOSS_FURY_HANDLER_ID,
    MISTHIOSS_FURY_NAME,
    MISTHIOSS_FURY_OP,
    BattlefieldImprovisationAttachIntent,
    BattlefieldImprovisationPumpIntent,
    MisthiossFuryIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    is_creature_attacking,
    legal_battlefield_creatures,
    legal_controlled_equipment,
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
    if isinstance(response, (list, tuple, set, frozenset)):
        out: list[str] = []
        for entry in response:
            if not isinstance(entry, str):
                raise SemanticChoiceError(
                    f"Unsupported multi-ref entry: {type(entry).__name__}"
                )
            if entry and entry not in out:
                out.append(entry)
        return tuple(out)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "equipment_refs",
            "selected_refs",
            "target_refs",
            "refs",
            "values",
            "choices",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported multi-ref response: {type(response).__name__}")


@dataclass(frozen=True)
class BattlefieldImprovisationChoiceHandler:
    handler_id: str = BATTLEFIELD_IMPROVISATION_HANDLER_ID
    operation: str = BATTLEFIELD_IMPROVISATION_OP
    capability: str = BATTLEFIELD_IMPROVISATION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 301.5", "CR 608.2", "CR 613.4c", "CR 701.3")
    capability_dependencies: tuple[str, ...] = (BATTLEFIELD_IMPROVISATION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        creature_refs = legal_battlefield_creatures(host_or_query)
        if not creature_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{BATTLEFIELD_IMPROVISATION_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=creature_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="any",
            ),
            public_context=FrozenMap(
                {
                    "card_name": BATTLEFIELD_IMPROVISATION_NAME,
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
        legal = set(legal_battlefield_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature target for Battlefield Improvisation: {target_ref}"
            )
        turn_seq = _current_turn_sequence(host_or_query)
        intent = BattlefieldImprovisationPumpIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        target_card = _card_by_object_id_or_ref(host_or_query, target_ref)
        prepend: tuple[Any, ...] = ()
        if (
            target_card is not None
            and is_creature_attacking(host_or_query, target_card)
            and legal_controlled_equipment(host_or_query, controller)
        ):
            prepend = (
                FrozenMap(
                    {
                        "op": BATTLEFIELD_IMPROVISATION_ATTACH_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
            )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=prepend)


@dataclass(frozen=True)
class BattlefieldImprovisationAttachChoiceHandler:
    handler_id: str = BATTLEFIELD_IMPROVISATION_ATTACH_HANDLER_ID
    operation: str = BATTLEFIELD_IMPROVISATION_ATTACH_OP
    capability: str = BATTLEFIELD_IMPROVISATION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 301.5", "CR 608.2", "CR 701.3")
    capability_dependencies: tuple[str, ...] = (BATTLEFIELD_IMPROVISATION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        target_card = _card_by_object_id_or_ref(host_or_query, target_ref)
        if target_card is None or not is_creature_attacking(host_or_query, target_card):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_not_attacking"),
                continuation_effect=FrozenMap({}),
            )
        equip_refs = legal_controlled_equipment(host_or_query, controller)
        if not equip_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_controlled_equipment"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{BATTLEFIELD_IMPROVISATION_NAME}: Choose any number of Equipment you control to attach.",
            choice=ObjectChoice(
                field_name="equipment_refs",
                legal_refs=equip_refs,
                zones=("battlefield",),
                minimum=0,
                maximum=len(equip_refs),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": BATTLEFIELD_IMPROVISATION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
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
        target_ref = str(effect.get("target_ref") or "")
        selected = _extract_multi_refs(response, "equipment_refs")
        legal = set(legal_controlled_equipment(host_or_query, controller))
        for ref in selected:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal Equipment choice for Battlefield Improvisation: {ref}"
                )
        intent = BattlefieldImprovisationAttachIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            equipment_refs=selected,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class MisthiossFuryChoiceHandler:
    handler_id: str = MISTHIOSS_FURY_HANDLER_ID
    operation: str = MISTHIOSS_FURY_OP
    capability: str = MISTHIOSS_FURY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3", "CR 301.5", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (MISTHIOSS_FURY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        creature_refs = legal_battlefield_creatures(host_or_query)
        if not creature_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{MISTHIOSS_FURY_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=creature_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="any",
            ),
            public_context=FrozenMap(
                {
                    "card_name": MISTHIOSS_FURY_NAME,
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
        legal = set(legal_battlefield_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature target for Misthios's Fury: {target_ref}"
            )
        intent = MisthiossFuryIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_23_CHOICE_HANDLERS: tuple[Any, ...] = (
    BattlefieldImprovisationChoiceHandler(),
    BattlefieldImprovisationAttachChoiceHandler(),
    MisthiossFuryChoiceHandler(),
)
