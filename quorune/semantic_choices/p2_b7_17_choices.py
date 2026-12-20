"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-317``
(``p2-b7-17``).

1. ``RookieMistakeChoiceHandler`` — Two distinct target creatures:
   ``boost_target_ref`` gets +0/+2 until end of turn and ``shrink_target_ref``
   gets -2/-0 until end of turn (CR 115.1a, 115.3, 608.2b, 613.4c).
2. ``IronscaleHydraChoiceHandler`` — Mandatory damage-prevention replacement
   effect: if a creature would deal combat damage to this creature, prevent that
   damage and put a +1/+1 counter on this creature (CR 122.1a, 615.1, 615.12).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_17_runtime import (
    IRONSCALE_HYDRA_CAPABILITY,
    IRONSCALE_HYDRA_HANDLER_ID,
    IRONSCALE_HYDRA_NAME,
    IRONSCALE_HYDRA_OP,
    ROOKIE_MISTAKE_CAPABILITY,
    ROOKIE_MISTAKE_HANDLER_ID,
    ROOKIE_MISTAKE_NAME,
    ROOKIE_MISTAKE_OP,
    IronscaleHydraPreventAndCounterIntent,
    RookieMistakeIntent,
    rookie_mistake_legal_creature_refs,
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
    if (
        isinstance(response, (list, tuple))
        and len(response) == 1
        and isinstance(response[0], str)
    ):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


def _extract_target_pair(response: Any) -> tuple[str, str]:
    if isinstance(response, Mapping):
        boost = response.get("boost_target_ref")
        shrink = response.get("shrink_target_ref")
        if isinstance(boost, str) and isinstance(shrink, str):
            return boost, shrink
        for key in ("targets", "selected_refs", "refs", "values"):
            if key in response:
                raw = response[key]
                if (
                    isinstance(raw, (list, tuple))
                    and len(raw) == 2
                    and isinstance(raw[0], str)
                    and isinstance(raw[1], str)
                ):
                    return raw[0], raw[1]
    if (
        isinstance(response, (list, tuple))
        and len(response) == 2
        and isinstance(response[0], str)
        and isinstance(response[1], str)
    ):
        return response[0], response[1]
    raise SemanticChoiceError(
        f"Expected two distinct creature target refs for {ROOKIE_MISTAKE_NAME}, got {response!r}"
    )


@dataclass(frozen=True)
class RookieMistakeChoiceHandler:
    handler_id: str = ROOKIE_MISTAKE_HANDLER_ID
    operation: str = ROOKIE_MISTAKE_OP
    capability: str = ROOKIE_MISTAKE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 115.3",
        "CR 608.2b",
        "CR 613.4c",
    )
    capability_dependencies: tuple[str, ...] = (ROOKIE_MISTAKE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")

        boost_ref = effect.get("boost_target_ref")
        shrink_ref = effect.get("shrink_target_ref")
        if isinstance(boost_ref, str) and isinstance(shrink_ref, str):
            if boost_ref == shrink_ref:
                raise SemanticChoiceError(
                    f"{ROOKIE_MISTAKE_NAME} targets must be distinct, got {boost_ref!r} twice"
                )
            intent = RookieMistakeIntent(
                controller=controller,
                source_ref=source_ref,
                boost_target_ref=boost_ref,
                shrink_target_ref=shrink_ref,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="rookie_mistake_targets_bound"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        legal_refs = rookie_mistake_legal_creature_refs(host_or_query)
        if len(legal_refs) < 2:
            intent = RookieMistakeIntent(
                controller=controller,
                source_ref=source_ref,
                boost_target_ref="",
                shrink_target_ref="",
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="insufficient_distinct_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref

        if isinstance(boost_ref, str) and boost_ref in legal_refs:
            remaining = tuple(r for r in legal_refs if r != boost_ref)
            continuation["boost_target_ref"] = boost_ref
            request = SemanticChoiceRequest(
                prompt=(
                    f"{ROOKIE_MISTAKE_NAME}: Choose another target creature "
                    "to get -2/-0 until end of turn."
                ),
                choice=ObjectChoice(
                    field_name="shrink_target_ref",
                    zones=("battlefield",),
                    legal_refs=remaining,
                    minimum=1,
                    maximum=min(1, len(remaining)),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": ROOKIE_MISTAKE_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "boost_target_ref": boost_ref,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(continuation),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{ROOKIE_MISTAKE_NAME}: Choose a target creature to get +0/+2 "
                "and another target creature to get -2/-0 until end of turn."
            ),
            choice=ObjectChoice(
                field_name="targets",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=2,
                maximum=min(2, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ROOKIE_MISTAKE_NAME,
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")

        if request.choice.field_name == "shrink_target_ref":
            boost_ref = str(effect.get("boost_target_ref") or "")
            shrink_ref = _extract_single_ref(response, "shrink_target_ref")
            if shrink_ref not in request.choice.legal_refs or shrink_ref == boost_ref:
                raise SemanticChoiceError(
                    f"Illegal shrink target for {ROOKIE_MISTAKE_NAME}: {shrink_ref!r}"
                )
        else:
            boost_ref, shrink_ref = _extract_target_pair(response)
            if boost_ref == shrink_ref:
                raise SemanticChoiceError(
                    f"{ROOKIE_MISTAKE_NAME} requires two distinct target creatures"
                )
            if boost_ref not in request.choice.legal_refs:
                raise SemanticChoiceError(
                    f"Illegal boost target for {ROOKIE_MISTAKE_NAME}: {boost_ref!r}"
                )
            if shrink_ref not in request.choice.legal_refs:
                raise SemanticChoiceError(
                    f"Illegal shrink target for {ROOKIE_MISTAKE_NAME}: {shrink_ref!r}"
                )

        return SemanticChoiceCompletion(
            intents=(
                RookieMistakeIntent(
                    controller=controller,
                    source_ref=source_ref,
                    boost_target_ref=boost_ref,
                    shrink_target_ref=shrink_ref,
                ),
            ),
        )


@dataclass(frozen=True)
class IronscaleHydraChoiceHandler:
    handler_id: str = IRONSCALE_HYDRA_HANDLER_ID
    operation: str = IRONSCALE_HYDRA_OP
    capability: str = IRONSCALE_HYDRA_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1a",
        "CR 615.1",
        "CR 615.12",
    )
    capability_dependencies: tuple[str, ...] = (IRONSCALE_HYDRA_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        recipient_ref = str(effect.get("recipient_ref") or source_ref)
        damage_source_ref = str(effect.get("damage_source_ref") or "")
        damage_amount = int(effect.get("damage_amount", 0) or 0)
        is_combat = bool(effect.get("is_combat", True))
        can_be_prevented = bool(effect.get("can_be_prevented", True))
        source_is_creature = effect.get("source_is_creature")
        if source_is_creature is not None:
            source_is_creature = bool(source_is_creature)
        raw_types = effect.get("source_types") or ()
        source_types = tuple(str(t) for t in raw_types)

        intent = IronscaleHydraPreventAndCounterIntent(
            controller=controller,
            source_ref=source_ref,
            damage_source_ref=damage_source_ref,
            recipient_ref=recipient_ref,
            damage_amount=damage_amount,
            is_combat=is_combat,
            can_be_prevented=can_be_prevented,
            source_is_creature=source_is_creature,
            source_types=source_types,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="ironscale_hydra_replacement"),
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
            f"{IRONSCALE_HYDRA_NAME} has no interactive choice to complete"
        )


P2_B7_17_CHOICE_HANDLERS = (
    RookieMistakeChoiceHandler(),
    IronscaleHydraChoiceHandler(),
)
