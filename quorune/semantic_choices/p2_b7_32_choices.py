"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-332``
(``p2-b7-32``).

1. ``GruesomeMenagerieChoiceHandler`` — Sequentially choose a creature card with
   mana value 1, then 2, then 3 in your graveyard (without targeting; skipping
   any empty mana-value bucket), and return the chosen cards simultaneously to
   the battlefield under your control.
2. ``EngulfTheShoreChoiceHandler`` — Count Islands you control and return to
   their owners' hands all creatures with toughness less than or equal to that
   number (auto-continue).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_32_runtime import (
    ENGULF_THE_SHORE_CAPABILITY,
    ENGULF_THE_SHORE_HANDLER_ID,
    ENGULF_THE_SHORE_NAME,
    ENGULF_THE_SHORE_OP,
    GRUESOME_MENAGERIE_CAPABILITY,
    GRUESOME_MENAGERIE_HANDLER_ID,
    GRUESOME_MENAGERIE_MANA_VALUES,
    GRUESOME_MENAGERIE_NAME,
    GRUESOME_MENAGERIE_OP,
    EngulfTheShoreIntent,
    GruesomeMenagerieIntent,
    gruesome_menagerie_candidates,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_selected_ref(response: Any) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in ("selected_ref", "ref", "value", "choice"):
            if key in response:
                return _extract_selected_ref(response[key])
        for key in ("selected_refs", "refs", "values"):
            val = response.get(key)
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0]
    raise SemanticChoiceError(
        f"Expected single creature card ref for '{GRUESOME_MENAGERIE_NAME}', got {response!r}"
    )


def _normalize_chosen_refs(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, tuple):
        return tuple(str(r) for r in raw if r)
    if isinstance(raw, (list, set, frozenset)):
        return tuple(str(r) for r in raw if r)
    return ()


@dataclass(frozen=True)
class GruesomeMenagerieChoiceHandler:
    handler_id: str = GRUESOME_MENAGERIE_HANDLER_ID
    operation: str = GRUESOME_MENAGERIE_OP
    capability: str = GRUESOME_MENAGERIE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 202.3",
        "CR 400.7",
        "CR 608.2",
        "CR 610.3",
    )
    capability_dependencies: tuple[str, ...] = (GRUESOME_MENAGERIE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        chosen_refs = _normalize_chosen_refs(effect.get("chosen_refs"))
        mv_step = int(effect.get("mv_step", 1) or 1)

        max_mv = GRUESOME_MENAGERIE_MANA_VALUES[-1]
        while mv_step <= max_mv:
            legal_refs = gruesome_menagerie_candidates(
                host_or_query,
                controller,
                mv_step,
                excluded_refs=chosen_refs,
            )
            if legal_refs:
                continuation = dict(effect)
                continuation["controller"] = controller
                continuation["source_ref"] = source_ref
                continuation["mv_step"] = mv_step
                continuation["chosen_refs"] = chosen_refs
                continuation["legal_refs"] = legal_refs

                request = SemanticChoiceRequest(
                    prompt=(
                        f"{GRUESOME_MENAGERIE_NAME}: Choose a creature card with mana value "
                        f"{mv_step} in your graveyard."
                    ),
                    choice=ObjectChoice(
                        field_name="selected_ref",
                        legal_refs=legal_refs,
                        zones=("graveyard",),
                        minimum=1,
                        maximum=min(1, len(legal_refs)),
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": GRUESOME_MENAGERIE_NAME,
                            "capability": self.capability,
                            "controller": controller,
                            "source_ref": source_ref,
                            "mana_value": mv_step,
                            "chosen_refs": chosen_refs,
                        }
                    ),
                )
                return SemanticChoicePreparation(
                    request=request,
                    continuation_effect=FrozenMap(continuation),
                )
            mv_step += 1

        reason = (
            "gruesome_menagerie_return_chosen"
            if chosen_refs
            else "gruesome_menagerie_no_eligible_creatures"
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason=reason),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                GruesomeMenagerieIntent(
                    controller=controller,
                    source_ref=source_ref,
                    chosen_refs=chosen_refs,
                ),
            ),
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
        mv_step = int(effect.get("mv_step", 1) or 1)
        chosen_refs = _normalize_chosen_refs(effect.get("chosen_refs"))
        legal_refs = tuple(effect.get("legal_refs") or getattr(request.choice, "legal_refs", ()))

        selected_ref = _extract_selected_ref(response)
        if selected_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal creature card selection {selected_ref!r} for {GRUESOME_MENAGERIE_NAME} "
                f"(mana value {mv_step})"
            )

        updated_chosen = chosen_refs + (selected_ref,)
        max_mv = GRUESOME_MENAGERIE_MANA_VALUES[-1]
        if mv_step < max_mv:
            next_effect = dict(effect)
            next_effect["controller"] = controller
            next_effect["source_ref"] = source_ref
            next_effect["mv_step"] = mv_step + 1
            next_effect["chosen_refs"] = updated_chosen
            next_effect.pop("legal_refs", None)
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(FrozenMap(next_effect),),
            )

        return SemanticChoiceCompletion(
            intents=(
                GruesomeMenagerieIntent(
                    controller=controller,
                    source_ref=source_ref,
                    chosen_refs=updated_chosen,
                ),
            ),
        )


@dataclass(frozen=True)
class EngulfTheShoreChoiceHandler:
    handler_id: str = ENGULF_THE_SHORE_HANDLER_ID
    operation: str = ENGULF_THE_SHORE_OP
    capability: str = ENGULF_THE_SHORE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 305.6",
        "CR 400.7",
        "CR 608.2",
        "CR 701.1",
    )
    capability_dependencies: tuple[str, ...] = (ENGULF_THE_SHORE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="engulf_the_shore_bounce_creatures"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                EngulfTheShoreIntent(
                    controller=controller,
                    source_ref=source_ref,
                ),
            ),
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
            f"{ENGULF_THE_SHORE_NAME} has no interactive choice to complete"
        )


P2_B7_32_CHOICE_HANDLERS = (
    GruesomeMenagerieChoiceHandler(),
    EngulfTheShoreChoiceHandler(),
)
