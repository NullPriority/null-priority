"""Semantic choice handler for Trench Gorger."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.trench_gorger import (
    TRENCH_GORGER_CAPABILITY,
    TRENCH_GORGER_HANDLER_ID,
    TRENCH_GORGER_NAME,
    TRENCH_GORGER_OP,
    TrenchGorgerExileLandsIntent,
    legal_library_land_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_selected_refs(response: Any) -> tuple[str, ...]:
    if not isinstance(response, Mapping):
        raise SemanticChoiceError(f"{TRENCH_GORGER_NAME}: response must be a mapping")
    raw = response.get("selected_card_refs")
    if raw is None:
        return ()
    if isinstance(raw, (str, bytes)) or not isinstance(raw, (list, tuple)):
        raise SemanticChoiceError(
            f"{TRENCH_GORGER_NAME}: selected_card_refs must be a list or tuple of refs"
        )
    refs: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, str) or not item:
            raise SemanticChoiceError(
                f"{TRENCH_GORGER_NAME}: selected card ref must be a non-empty string"
            )
        if item in seen:
            raise SemanticChoiceError(
                f"{TRENCH_GORGER_NAME}: duplicate selected card ref {item!r}"
            )
        seen.add(item)
        refs.append(item)
    return tuple(refs)


@dataclass(frozen=True)
class TrenchGorgerChoiceHandler:
    handler_id: str = TRENCH_GORGER_HANDLER_ID
    operation: str = TRENCH_GORGER_OP
    capability: str = TRENCH_GORGER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 400.7",
        "CR 603.5",
        "CR 607.2a",
        "CR 613.4b",
        "CR 701.19",
        "CR 701.20",
    )
    capability_dependencies: tuple[str, ...] = (TRENCH_GORGER_CAPABILITY,)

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
            or getattr(item, "source_ref", "")
            or getattr(item, "ref", "")
            or ""
        )
        legal_refs = legal_library_land_refs(host_or_query, controller)

        # Explicit pre-bound decision path (deterministic replay / tests / AI fast path).
        if "do_search" in effect:
            do_search = bool(effect.get("do_search"))
            selected: tuple[str, ...] = ()
            if do_search and "selected_card_refs" in effect:
                selected = _extract_selected_refs(
                    {"selected_card_refs": effect.get("selected_card_refs")}
                )
                for ref in selected:
                    if ref not in legal_refs:
                        raise SemanticChoiceError(
                            f"{TRENCH_GORGER_NAME}: selected card {ref!r} is not a land card in library"
                        )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="trench_gorger_explicit_decision"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    TrenchGorgerExileLandsIntent(
                        controller=controller,
                        source_ref=source_ref,
                        do_search=do_search,
                        selected_card_refs=selected,
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["legal_refs"] = legal_refs

        request = SemanticChoiceRequest(
            prompt=(
                f"{TRENCH_GORGER_NAME}: You may search your library for any number of "
                "land cards, exile them, then shuffle. If you do, this creature has "
                "base power and base toughness each equal to the number of cards exiled this way."
            ),
            choice=ObjectChoice(
                field_name="selected_card_refs",
                legal_refs=legal_refs,
                zones=("library",),
                minimum=0,
                maximum=len(legal_refs),
            ),
            public_context=FrozenMap(
                {
                    "card_name": TRENCH_GORGER_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "optional_search": True,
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
        continuation: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        if not isinstance(response, Mapping):
            raise SemanticChoiceError(f"{TRENCH_GORGER_NAME}: response must be a mapping")
        controller = str(continuation.get("controller") or "")
        source_ref = str(continuation.get("source_ref") or "")
        legal_refs = set(continuation.get("legal_refs") or ())

        # Explicit "do_search" flag controls CR 603.5 distinction between
        # declining the optional search (False -> stays 6/6, no shuffle) vs
        # searching and finding 0 lands (True, selected=[] -> shuffles, 0/0).
        if "do_search" in response:
            do_search = bool(response.get("do_search"))
        else:
            # Default: searching if any cards were selected; explicit False declines.
            do_search = bool(response.get("selected_card_refs"))

        selected: tuple[str, ...] = ()
        if do_search:
            selected = _extract_selected_refs(response)
            for ref in selected:
                if ref not in legal_refs:
                    raise SemanticChoiceError(
                        f"{TRENCH_GORGER_NAME}: selected card {ref!r} is not a legal land card in library"
                    )

        return SemanticChoiceCompletion(
            intents=(
                TrenchGorgerExileLandsIntent(
                    controller=controller,
                    source_ref=source_ref,
                    do_search=do_search,
                    selected_card_refs=selected,
                ),
            ),
        )


TRENCH_GORGER_CHOICE_HANDLERS = (TrenchGorgerChoiceHandler(),)
