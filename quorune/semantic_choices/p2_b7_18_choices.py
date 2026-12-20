"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-318``
(``p2-b7-18``).

1. ``TavernSwindlerChoiceHandler`` — ``{T}, Pay 3 life: Flip a coin. If you win
   the flip, you gain 6 life.`` (deterministic coin flip, auto-continue).
2. ``BackForMoreChoiceHandler`` — ``Return target creature card from your
   graveyard to the battlefield. When you do, it fights up to one target
   creature you don't control.``
3. ``BackForMoreFightChoiceHandler`` — Reflexive trigger choice for ``Back for
   More`` (CR 603.12): choose up to one target creature you don't control for
   the returned creature to fight.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_18_runtime import (
    BACK_FOR_MORE_CAPABILITY,
    BACK_FOR_MORE_FIGHT_HANDLER_ID,
    BACK_FOR_MORE_FIGHT_OP,
    BACK_FOR_MORE_HANDLER_ID,
    BACK_FOR_MORE_NAME,
    BACK_FOR_MORE_OP,
    TAVERN_SWINDLER_CAPABILITY,
    TAVERN_SWINDLER_HANDLER_ID,
    TAVERN_SWINDLER_NAME,
    TAVERN_SWINDLER_OP,
    BackForMoreFightIntent,
    BackForMoreIntent,
    TavernSwindlerIntent,
    legal_back_for_more_fight_refs,
    legal_back_for_more_graveyard_refs,
    tavern_swindler_flip_coin,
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
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return None
        if len(response) == 1 and isinstance(response[0], str):
            return response[0] or None
    if isinstance(response, Mapping):
        if field_name in response:
            return _extract_optional_ref(response[field_name], field_name)
        for key in ("selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(
        f"Expected optional object ref for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class TavernSwindlerChoiceHandler:
    handler_id: str = TAVERN_SWINDLER_HANDLER_ID
    operation: str = TAVERN_SWINDLER_OP
    capability: str = TAVERN_SWINDLER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 119.3",
        "CR 602.2",
        "CR 705.1",
        "CR 705.2",
    )
    capability_dependencies: tuple[str, ...] = (TAVERN_SWINDLER_CAPABILITY,)

    def _resolve_flip(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        controller: str,
        source_ref: str,
    ) -> bool:
        override = effect.get("coin_flip_won_override")
        if override is None:
            item_ctx = getattr(item, "context", None)
            if isinstance(item_ctx, Mapping):
                override = item_ctx.get("coin_flip_won_override")
        if override is not None:
            if not isinstance(override, bool):
                raise SemanticChoiceError(
                    f"{TAVERN_SWINDLER_NAME} coin_flip_won_override must be bool, got {override!r}"
                )
            return override
        stack_ref = str(getattr(item, "ref", "") or "")
        return tavern_swindler_flip_coin(
            host_or_query,
            actor=controller,
            source_ref=source_ref,
            stack_ref=stack_ref,
        )

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        won = self._resolve_flip(host_or_query, item, effect, controller, source_ref)
        intent = TavernSwindlerIntent(
            controller=controller,
            source_ref=source_ref,
            won_flip=won,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="tavern_swindler_coin_won" if won else "tavern_swindler_coin_lost"
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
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
            f"{TAVERN_SWINDLER_NAME} has no interactive choice to complete"
        )


@dataclass(frozen=True)
class BackForMoreChoiceHandler:
    handler_id: str = BACK_FOR_MORE_HANDLER_ID
    operation: str = BACK_FOR_MORE_OP
    capability: str = BACK_FOR_MORE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 400.7",
        "CR 603.12",
        "CR 608.2b",
        "CR 701.12",
    )
    capability_dependencies: tuple[str, ...] = (BACK_FOR_MORE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_gy = legal_back_for_more_graveyard_refs(host_or_query, controller)
        if not legal_gy:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="back_for_more_no_legal_graveyard_creature"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BackForMoreIntent(
                        controller=controller,
                        source_ref=source_ref,
                        reanimated_ref="",
                    ),
                ),
            )

        preselected = effect.get("reanimated_ref")
        if preselected and str(preselected) in legal_gy:
            fight_target = effect.get("fight_target_ref")
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="back_for_more_reanimate_preselected"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BackForMoreIntent(
                        controller=controller,
                        source_ref=source_ref,
                        reanimated_ref=str(preselected),
                        fight_target_ref=str(fight_target) if fight_target else None,
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        request = SemanticChoiceRequest(
            prompt=(
                f"{BACK_FOR_MORE_NAME}: Choose target creature card in your graveyard "
                "to return to the battlefield."
            ),
            choice=ObjectChoice(
                field_name="reanimated_ref",
                zones=("graveyard",),
                legal_refs=legal_gy,
                minimum=1,
                maximum=min(1, len(legal_gy)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": BACK_FOR_MORE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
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
        reanimated_ref = _extract_single_ref(response, "reanimated_ref")
        if reanimated_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal graveyard creature target for {BACK_FOR_MORE_NAME}: {reanimated_ref!r}"
            )
        fight_target_ref = None
        if isinstance(response, Mapping) and "fight_target_ref" in response:
            fight_target_ref = _extract_optional_ref(response, "fight_target_ref")
        elif effect.get("fight_target_ref"):
            fight_target_ref = str(effect["fight_target_ref"])
        return SemanticChoiceCompletion(
            intents=(
                BackForMoreIntent(
                    controller=controller,
                    source_ref=source_ref,
                    reanimated_ref=reanimated_ref,
                    fight_target_ref=fight_target_ref,
                ),
            ),
        )


@dataclass(frozen=True)
class BackForMoreFightChoiceHandler:
    handler_id: str = BACK_FOR_MORE_FIGHT_HANDLER_ID
    operation: str = BACK_FOR_MORE_FIGHT_OP
    capability: str = BACK_FOR_MORE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 603.12",
        "CR 701.12",
    )
    capability_dependencies: tuple[str, ...] = (BACK_FOR_MORE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        reanimated_ref = str(effect.get("reanimated_ref") or "")
        legal_opp = legal_back_for_more_fight_refs(
            host_or_query, controller, exclude_ref=reanimated_ref
        )
        if not reanimated_ref or not legal_opp:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="back_for_more_no_legal_fight_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BackForMoreFightIntent(
                        controller=controller,
                        source_ref=source_ref,
                        reanimated_ref=reanimated_ref,
                        fight_target_ref=None,
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["reanimated_ref"] = reanimated_ref
        request = SemanticChoiceRequest(
            prompt=(
                f"{BACK_FOR_MORE_NAME}: Choose up to one target creature you don't "
                "control for the returned creature to fight."
            ),
            choice=ObjectChoice(
                field_name="fight_target_ref",
                zones=("battlefield",),
                legal_refs=legal_opp,
                minimum=0,
                maximum=min(1, len(legal_opp)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": BACK_FOR_MORE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "reanimated_ref": reanimated_ref,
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
        reanimated_ref = str(effect.get("reanimated_ref") or "")
        fight_target_ref = _extract_optional_ref(response, "fight_target_ref")
        if fight_target_ref is not None and fight_target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal fight target for {BACK_FOR_MORE_NAME}: {fight_target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                BackForMoreFightIntent(
                    controller=controller,
                    source_ref=source_ref,
                    reanimated_ref=reanimated_ref,
                    fight_target_ref=fight_target_ref,
                ),
            ),
        )


P2_B7_18_CHOICE_HANDLERS = (
    TavernSwindlerChoiceHandler(),
    BackForMoreChoiceHandler(),
    BackForMoreFightChoiceHandler(),
)
