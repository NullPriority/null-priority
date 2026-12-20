"""Semantic choice handlers for graveyard-exile-cost X/X tapped Zombie Horror
token creation (Corpseweft) and temporary +2/+2 pump with dynamic colorless
damage prevention shield (Lithomancer's Focus).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.graveyard_exile_token_and_colorless_shield import (
    CORPSEWEFT_CAPABILITY,
    CORPSEWEFT_HANDLER_ID,
    CORPSEWEFT_NAME,
    CORPSEWEFT_OP,
    CorpseweftExileTokenIntent,
    LITHOMANCERS_FOCUS_CAPABILITY,
    LITHOMANCERS_FOCUS_HANDLER_ID,
    LITHOMANCERS_FOCUS_NAME,
    LITHOMANCERS_FOCUS_OP,
    LithomancersFocusIntent,
    legal_battlefield_creature_refs,
    legal_graveyard_creature_refs,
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
    shared_extract_selected_refs_895a3c83 as _extract_selected_refs,
    shared_extract_single_ref_da9b516e as _extract_single_ref,
)


# ---------------------------------------------------------------------------
# Corpseweft
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CorpseweftChoiceHandler:
    handler_id: str = CORPSEWEFT_HANDLER_ID
    operation: str = CORPSEWEFT_OP
    capability: str = CORPSEWEFT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.1",
        "CR 111.10",
        "CR 406.1",
        "CR 602.2",
        "CR 602.2b",
    )
    capability_dependencies: tuple[str, ...] = (CORPSEWEFT_CAPABILITY,)

    def _validate_selected(
        self,
        chosen: tuple[str, ...],
        legal_refs: tuple[str, ...],
    ) -> tuple[str, ...]:
        if not chosen:
            raise SemanticChoiceError(
                f"{CORPSEWEFT_NAME}: must exile at least one creature card from your graveyard"
            )
        legal_set = set(legal_refs)
        seen: set[str] = set()
        out: list[str] = []
        for ref in chosen:
            if not ref:
                continue
            if ref in seen:
                raise SemanticChoiceError(
                    f"{CORPSEWEFT_NAME}: duplicate exile ref {ref!r}"
                )
            if ref not in legal_set:
                raise SemanticChoiceError(
                    f"{CORPSEWEFT_NAME}: illegal exile ref {ref!r} (must be a creature card in your graveyard)"
                )
            seen.add(ref)
            out.append(ref)
        if not out:
            raise SemanticChoiceError(
                f"{CORPSEWEFT_NAME}: must exile at least one creature card from your graveyard"
            )
        return tuple(out)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_graveyard_creature_refs(host_or_query, controller)

        if "exiled_refs" in effect:
            raw = effect.get("exiled_refs")
            if not isinstance(raw, (list, tuple)):
                raise SemanticChoiceError(
                    f"{CORPSEWEFT_NAME}: exiled_refs must be a sequence"
                )
            chosen = self._validate_selected(
                tuple(str(r) for r in raw if r is not None and str(r)),
                legal_refs,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="corpseweft_explicit_exile_cost"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    CorpseweftExileTokenIntent(
                        controller=controller,
                        source_ref=source_ref,
                        exiled_refs=chosen,
                    ),
                ),
            )

        if not legal_refs:
            raise SemanticChoiceError(
                f"{CORPSEWEFT_NAME}: cannot activate with no creature cards in your graveyard"
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["legal_refs"] = legal_refs

        request = SemanticChoiceRequest(
            prompt=(
                f"{CORPSEWEFT_NAME}: Exile one or more creature cards from your "
                "graveyard to create a tapped X/X black Zombie Horror creature token, "
                "where X is twice the number of cards exiled this way."
            ),
            choice=ObjectChoice(
                field_name="exiled_refs",
                legal_refs=legal_refs,
                zones=("graveyard",),
                minimum=1,
                maximum=len(legal_refs),
                distinct=True,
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
        raw_legal = continuation_effect.get("legal_refs") or ()
        legal_refs = tuple(str(r) for r in raw_legal if str(r))
        chosen = self._validate_selected(
            _extract_selected_refs(response, "exiled_refs"),
            legal_refs,
        )
        return SemanticChoiceCompletion(
            intents=(
                CorpseweftExileTokenIntent(
                    controller=controller,
                    source_ref=source_ref,
                    exiled_refs=chosen,
                ),
            ),
            prepend_effects=(),
            repeat_effect=None,
        )


# ---------------------------------------------------------------------------
# Lithomancer's Focus
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LithomancersFocusChoiceHandler:
    handler_id: str = LITHOMANCERS_FOCUS_HANDLER_ID
    operation: str = LITHOMANCERS_FOCUS_OP
    capability: str = LITHOMANCERS_FOCUS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 601.2",
        "CR 608.2b",
        "CR 613.4c",
        "CR 615.1",
        "CR 615.6",
    )
    capability_dependencies: tuple[str, ...] = (LITHOMANCERS_FOCUS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_battlefield_creature_refs(host_or_query)

        if "target_ref" in effect or effect.get("target_explicit"):
            raw_target = str(effect.get("target_ref") or "")
            if not raw_target or raw_target not in legal_refs:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="lithomancers_focus_target_illegal"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        LithomancersFocusIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_ref=raw_target,
                            fizzled=True,
                        ),
                    ),
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="lithomancers_focus_explicit_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    LithomancersFocusIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=raw_target,
                        fizzled=False,
                    ),
                ),
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="lithomancers_focus_no_legal_creatures"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    LithomancersFocusIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                        fizzled=True,
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["legal_refs"] = legal_refs

        request = SemanticChoiceRequest(
            prompt=(
                f"{LITHOMANCERS_FOCUS_NAME}: Choose target creature. It gets +2/+2 "
                "until end of turn and all damage that would be dealt to it this "
                "turn by colorless sources is prevented."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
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
        raw_legal = continuation_effect.get("legal_refs") or ()
        legal_refs = tuple(str(r) for r in raw_legal if str(r))
        chosen = _extract_single_ref(response, "target_ref")
        if not chosen or chosen not in legal_refs:
            raise SemanticChoiceError(
                f"{LITHOMANCERS_FOCUS_NAME}: illegal target_ref {chosen!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                LithomancersFocusIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=chosen,
                    fizzled=False,
                ),
            ),
            prepend_effects=(),
            repeat_effect=None,
        )


GRAVEYARD_EXILE_TOKEN_AND_COLORLESS_SHIELD_CHOICE_HANDLERS: tuple[Any, ...] = (
    CorpseweftChoiceHandler(),
    LithomancersFocusChoiceHandler(),
)


def register_graveyard_exile_token_and_colorless_shield_choices(registry: Any) -> None:
    """Register Corpseweft and Lithomancer's Focus choice handlers."""
    for handler in GRAVEYARD_EXILE_TOKEN_AND_COLORLESS_SHIELD_CHOICE_HANDLERS:
        registry.register(handler)


__all__: Sequence[str] = (
    "CorpseweftChoiceHandler",
    "GRAVEYARD_EXILE_TOKEN_AND_COLORLESS_SHIELD_CHOICE_HANDLERS",
    "LithomancersFocusChoiceHandler",
    "register_graveyard_exile_token_and_colorless_shield_choices",
)
