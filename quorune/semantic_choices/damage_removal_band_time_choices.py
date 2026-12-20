"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-240``
(``p2-b5-60``).

1. ``BandTogetherChoiceHandler`` — Selects the target creature to receive
   damage and prepends controlled-attacker selection.
2. ``BandTogetherAttackersChoiceHandler`` — Selects up to two other target
   creatures you control to deal damage equal to their power to the target
   creature.
3. ``TimeToFeedChoiceHandler`` — Selects target creature an opponent controls
   and prepends own-creature fighter selection.
4. ``TimeToFeedFighterChoiceHandler`` — Selects target creature you control
   and executes the delayed death trigger registration + fight.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_removal_band_time_runtime import (
    BAND_TOGETHER_ATTACKERS_HANDLER_ID,
    BAND_TOGETHER_ATTACKERS_OP,
    BAND_TOGETHER_CAPABILITY,
    BAND_TOGETHER_HANDLER_ID,
    BAND_TOGETHER_NAME,
    BAND_TOGETHER_OP,
    TIME_TO_FEED_CAPABILITY,
    TIME_TO_FEED_FIGHTER_HANDLER_ID,
    TIME_TO_FEED_FIGHTER_OP,
    TIME_TO_FEED_HANDLER_ID,
    TIME_TO_FEED_NAME,
    TIME_TO_FEED_OP,
    BandTogetherIntent,
    TimeToFeedIntent,
    _current_turn_sequence,
    legal_battlefield_creatures,
    legal_opponent_creatures,
    legal_own_creatures,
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
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError("Multi-ref response entries must be strings")
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "attacker_refs",
            "selected_refs",
            "target_refs",
            "refs",
            "values",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported multi-ref response: {type(response).__name__}")


@dataclass(frozen=True)
class BandTogetherChoiceHandler:
    handler_id: str = BAND_TOGETHER_HANDLER_ID
    operation: str = BAND_TOGETHER_OP
    capability: str = BAND_TOGETHER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 115.3", "CR 120.3", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (BAND_TOGETHER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        creatures = legal_battlefield_creatures(host_or_query)
        if not creatures:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target_creature"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{BAND_TOGETHER_NAME}: Choose target creature to be dealt damage.",
            choice=ObjectChoice(
                field_name="target_creature_ref",
                legal_refs=creatures,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="any",
            ),
            public_context=FrozenMap(
                {
                    "card_name": BAND_TOGETHER_NAME,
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
        target_ref = _extract_single_ref(response, "target_creature_ref")
        legal = set(legal_battlefield_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal target creature for Band Together: {target_ref}")
        next_effect = FrozenMap(
            {
                "op": BAND_TOGETHER_ATTACKERS_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_creature_ref": target_ref,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class BandTogetherAttackersChoiceHandler:
    handler_id: str = BAND_TOGETHER_ATTACKERS_HANDLER_ID
    operation: str = BAND_TOGETHER_ATTACKERS_OP
    capability: str = BAND_TOGETHER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 115.3", "CR 120.3", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (BAND_TOGETHER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_creature_ref") or "")
        own_refs = legal_own_creatures(host_or_query, controller, exclude_ref=target_ref)
        if not own_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_other_controlled_creatures"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{BAND_TOGETHER_NAME}: Choose up to two other target creatures you control.",
            choice=ObjectChoice(
                field_name="attacker_refs",
                legal_refs=own_refs,
                zones=("battlefield",),
                minimum=0,
                maximum=min(2, len(own_refs)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": BAND_TOGETHER_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_creature_ref": target_ref,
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
        target_ref = str(effect.get("target_creature_ref") or "")
        selected = _extract_multi_refs(response, "attacker_refs")
        if len(selected) > 2:
            raise SemanticChoiceError(
                f"Band Together allows at most 2 creatures you control, got {len(selected)}"
            )
        if len(set(selected)) != len(selected):
            raise SemanticChoiceError("Band Together attacker targets must be distinct")
        legal = set(legal_own_creatures(host_or_query, controller, exclude_ref=target_ref))
        for ref in selected:
            if ref == target_ref:
                raise SemanticChoiceError(
                    f"Band Together target must be another creature (not {target_ref})"
                )
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal controlled creature target for Band Together: {ref}"
                )
        intent = BandTogetherIntent(
            controller=controller,
            source_ref=source_ref,
            target_creature_ref=target_ref,
            attacker_refs=selected,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class TimeToFeedChoiceHandler:
    handler_id: str = TIME_TO_FEED_HANDLER_ID
    operation: str = TIME_TO_FEED_OP
    capability: str = TIME_TO_FEED_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 603.7", "CR 608.2b", "CR 700.4", "CR 701.12")
    capability_dependencies: tuple[str, ...] = (TIME_TO_FEED_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        opp_refs = legal_opponent_creatures(host_or_query, controller)
        own_refs = legal_own_creatures(host_or_query, controller)
        if not opp_refs or not own_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="missing_legal_fight_targets"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{TIME_TO_FEED_NAME}: Choose target creature an opponent controls.",
            choice=ObjectChoice(
                field_name="opponent_creature_ref",
                legal_refs=opp_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="opponent",
            ),
            public_context=FrozenMap(
                {
                    "card_name": TIME_TO_FEED_NAME,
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
        opp_ref = _extract_single_ref(response, "opponent_creature_ref")
        legal = set(legal_opponent_creatures(host_or_query, controller))
        if opp_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal opponent creature target for Time to Feed: {opp_ref}"
            )
        next_effect = FrozenMap(
            {
                "op": TIME_TO_FEED_FIGHTER_OP,
                "controller": controller,
                "source_ref": source_ref,
                "opponent_creature_ref": opp_ref,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class TimeToFeedFighterChoiceHandler:
    handler_id: str = TIME_TO_FEED_FIGHTER_HANDLER_ID
    operation: str = TIME_TO_FEED_FIGHTER_OP
    capability: str = TIME_TO_FEED_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 603.7", "CR 608.2b", "CR 700.4", "CR 701.12")
    capability_dependencies: tuple[str, ...] = (TIME_TO_FEED_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        opp_ref = str(effect.get("opponent_creature_ref") or "")
        own_refs = legal_own_creatures(host_or_query, controller)
        if not own_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_own_creature"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{TIME_TO_FEED_NAME}: Choose target creature you control to fight.",
            choice=ObjectChoice(
                field_name="own_creature_ref",
                legal_refs=own_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": TIME_TO_FEED_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "opponent_creature_ref": opp_ref,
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
        opp_ref = str(effect.get("opponent_creature_ref") or "")
        own_ref = _extract_single_ref(response, "own_creature_ref")
        legal = set(legal_own_creatures(host_or_query, controller))
        if own_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal own creature target for Time to Feed: {own_ref}"
            )
        intent = TimeToFeedIntent(
            controller=controller,
            source_ref=source_ref,
            opponent_creature_ref=opp_ref,
            own_creature_ref=own_ref,
            turn_sequence=_current_turn_sequence(host_or_query),
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B5_60_CHOICE_HANDLERS: tuple[Any, ...] = (
    BandTogetherChoiceHandler(),
    BandTogetherAttackersChoiceHandler(),
    TimeToFeedChoiceHandler(),
    TimeToFeedFighterChoiceHandler(),
)
