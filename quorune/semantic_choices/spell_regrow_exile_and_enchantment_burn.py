"""Semantic choice handlers for Pull from the Deep (choose up to one target
instant card and up to one target sorcery card from your graveyard) and
Starfall (choose target creature on the battlefield).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.spell_regrow_exile_and_enchantment_burn import (
    PULL_FROM_THE_DEEP_CAPABILITY,
    PULL_FROM_THE_DEEP_HANDLER_ID,
    PULL_FROM_THE_DEEP_NAME,
    PULL_FROM_THE_DEEP_OP,
    PullFromTheDeepIntent,
    STARFALL_CAPABILITY,
    STARFALL_HANDLER_ID,
    STARFALL_NAME,
    STARFALL_OP,
    StarfallIntent,
    legal_pull_from_the_deep_targets,
    legal_starfall_targets,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import (
    shared_extract_single_ref_da9b516e as _extract_single_ref,
)


def _extract_selected_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, Mapping):
        raw = response.get(field_name)
    else:
        raw = response
    if raw is None:
        return ()
    if isinstance(raw, str):
        token = raw.strip()
        return (token,) if token else ()
    if isinstance(raw, Sequence) and not isinstance(raw, (bytes, bytearray)):
        out: list[str] = []
        for entry in raw:
            token = str(entry or "").strip()
            if token:
                out.append(token)
        return tuple(out)
    raise SemanticChoiceError(
        f"{PULL_FROM_THE_DEEP_NAME}: invalid {field_name} value {raw!r}"
    )


def _assign_instant_and_sorcery_slots(
    selected_refs: tuple[str, ...],
    instant_set: frozenset[str],
    sorcery_set: frozenset[str],
) -> tuple[str, str]:
    """Validate and assign up to one instant ref and up to one sorcery ref."""
    if len(set(selected_refs)) != len(selected_refs):
        raise SemanticChoiceError(
            f"{PULL_FROM_THE_DEEP_NAME}: duplicate target ref in {selected_refs!r}"
        )
    if len(selected_refs) > 2:
        raise SemanticChoiceError(
            f"{PULL_FROM_THE_DEEP_NAME}: cannot target more than 2 cards ({selected_refs!r})"
        )
    if not selected_refs:
        return ("", "")

    if len(selected_refs) == 1:
        ref = selected_refs[0]
        if ref in instant_set:
            return (ref, "")
        if ref in sorcery_set:
            return ("", ref)
        raise SemanticChoiceError(
            f"{PULL_FROM_THE_DEEP_NAME}: target {ref!r} is neither instant nor sorcery in graveyard"
        )

    first, second = selected_refs
    if first in instant_set and second in sorcery_set:
        return (first, second)
    if first in sorcery_set and second in instant_set:
        return (second, first)
    raise SemanticChoiceError(
        f"{PULL_FROM_THE_DEEP_NAME}: targets must be at most one instant and one sorcery, got {selected_refs!r}"
    )


@dataclass(frozen=True)
class PullFromTheDeepChoiceHandler:
    handler_id: str = PULL_FROM_THE_DEEP_HANDLER_ID
    operation: str = PULL_FROM_THE_DEEP_OP
    capability: str = PULL_FROM_THE_DEEP_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 400.7",
        "CR 404.1",
        "CR 406.1",
        "CR 608.2b",
        "CR 608.2c",
        "CR 608.2n",
    )
    capability_dependencies: tuple[str, ...] = (PULL_FROM_THE_DEEP_CAPABILITY,)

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
        instant_refs, sorcery_refs = legal_pull_from_the_deep_targets(
            host_or_query, controller
        )
        instant_set = frozenset(instant_refs)
        sorcery_set = frozenset(sorcery_refs)

        if "instant_ref" in effect or "sorcery_ref" in effect:
            explicit_instant = str(effect.get("instant_ref") or "").strip()
            explicit_sorcery = str(effect.get("sorcery_ref") or "").strip()
            if explicit_instant and explicit_instant == explicit_sorcery:
                raise SemanticChoiceError(
                    f"{PULL_FROM_THE_DEEP_NAME}: cannot target the same card twice ({explicit_instant!r})"
                )
            if explicit_instant and explicit_instant not in instant_set:
                raise SemanticChoiceError(
                    f"{PULL_FROM_THE_DEEP_NAME}: illegal instant target {explicit_instant!r}"
                )
            if explicit_sorcery and explicit_sorcery not in sorcery_set:
                raise SemanticChoiceError(
                    f"{PULL_FROM_THE_DEEP_NAME}: illegal sorcery target {explicit_sorcery!r}"
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="pull_from_the_deep_explicit_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    PullFromTheDeepIntent(
                        controller=controller,
                        source_ref=source_ref,
                        instant_ref=explicit_instant,
                        sorcery_ref=explicit_sorcery,
                    ),
                ),
            )

        legal_refs = tuple(sorted(dict.fromkeys((*instant_refs, *sorcery_refs))))
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="pull_from_the_deep_no_legal_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    PullFromTheDeepIntent(
                        controller=controller,
                        source_ref=source_ref,
                        instant_ref="",
                        sorcery_ref="",
                    ),
                ),
            )

        max_slots = (1 if instant_refs else 0) + (1 if sorcery_refs else 0)
        maximum = min(max_slots, len(legal_refs))

        continuation = {
            "op": PULL_FROM_THE_DEEP_OP,
            "controller": controller,
            "source_ref": source_ref,
            "instant_refs": instant_refs,
            "sorcery_refs": sorcery_refs,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{PULL_FROM_THE_DEEP_NAME}: Choose up to one target instant card and "
                f"up to one target sorcery card from your graveyard to return to your hand."
            ),
            choice=ObjectChoice(
                field_name="selected_refs",
                legal_refs=legal_refs,
                zones=("graveyard",),
                minimum=0,
                maximum=maximum,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "instant_refs": instant_refs,
                    "sorcery_refs": sorcery_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        instant_set = frozenset(continuation_effect.get("instant_refs") or ())
        sorcery_set = frozenset(continuation_effect.get("sorcery_refs") or ())
        legal_set = frozenset(request.choice.legal_refs)

        selected_refs = _extract_selected_refs(response, "selected_refs")
        for ref in selected_refs:
            if ref not in legal_set:
                raise SemanticChoiceError(
                    f"{PULL_FROM_THE_DEEP_NAME}: illegal target ref {ref!r}"
                )

        instant_ref, sorcery_ref = _assign_instant_and_sorcery_slots(
            selected_refs, instant_set, sorcery_set
        )
        return SemanticChoiceCompletion(
            intents=(
                PullFromTheDeepIntent(
                    controller=controller,
                    source_ref=source_ref,
                    instant_ref=instant_ref,
                    sorcery_ref=sorcery_ref,
                ),
            ),
            prepend_effects=(),
            repeat_effect=None,
        )


@dataclass(frozen=True)
class StarfallChoiceHandler:
    handler_id: str = STARFALL_HANDLER_ID
    operation: str = STARFALL_OP
    capability: str = STARFALL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 120.3a",
        "CR 120.3e",
        "CR 300.2",
        "CR 608.2b",
        "CR 608.2h",
    )
    capability_dependencies: tuple[str, ...] = (STARFALL_CAPABILITY,)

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
        legal_refs = legal_starfall_targets(host_or_query, controller)

        if "target_ref" in effect and effect.get("target_ref") is not None:
            target_ref = str(effect.get("target_ref") or "").strip()
            if target_ref and target_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{STARFALL_NAME}: illegal creature target {target_ref!r}"
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="starfall_explicit_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    StarfallIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                    ),
                ),
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="starfall_no_legal_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    StarfallIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                    ),
                ),
            )

        continuation = {
            "op": STARFALL_OP,
            "controller": controller,
            "source_ref": source_ref,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{STARFALL_NAME}: Choose target creature to deal 3 damage to. "
                f"If that creature is an enchantment, {STARFALL_NAME} deals 3 damage to "
                f"that creature's controller."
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
                    "controller": controller,
                    "damage_amount": 3,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        legal_set = frozenset(request.choice.legal_refs)

        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in legal_set:
            raise SemanticChoiceError(
                f"{STARFALL_NAME}: illegal creature target {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                StarfallIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
            prepend_effects=(),
            repeat_effect=None,
        )


SPELL_REGROW_EXILE_AND_ENCHANTMENT_BURN_CHOICE_HANDLERS: tuple[Any, ...] = (
    PullFromTheDeepChoiceHandler(),
    StarfallChoiceHandler(),
)


def register_spell_regrow_exile_and_enchantment_burn_choices(
    registry: Any,
) -> None:
    """Register Pull from the Deep and Starfall choice handlers."""
    for handler in SPELL_REGROW_EXILE_AND_ENCHANTMENT_BURN_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "PULL_FROM_THE_DEEP_CAPABILITY",
    "PULL_FROM_THE_DEEP_HANDLER_ID",
    "PULL_FROM_THE_DEEP_OP",
    "SPELL_REGROW_EXILE_AND_ENCHANTMENT_BURN_CHOICE_HANDLERS",
    "STARFALL_CAPABILITY",
    "STARFALL_HANDLER_ID",
    "STARFALL_OP",
    "PullFromTheDeepChoiceHandler",
    "StarfallChoiceHandler",
    "register_spell_regrow_exile_and_enchantment_burn_choices",
)
