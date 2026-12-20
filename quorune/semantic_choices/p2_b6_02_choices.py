"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-242``
(``p2-b6-02``).

1. ``RecruitmentOfficerChoiceHandler`` — Looks at the top four cards of the
   controller's library and optionally reveals a creature card with mana value
   3 or less from among them to put into hand; the rest go to the bottom in a
   random order.
2. ``BleedDryChoiceHandler`` — Targets a creature on the battlefield, giving
   it -13/-13 until end of turn and installing a death replacement rider that
   exiles it instead if it would die this turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_bounce_exile_03_runtime import (
    BLEED_DRY_CAPABILITY,
    BLEED_DRY_HANDLER_ID,
    BLEED_DRY_NAME,
    BLEED_DRY_OP,
    RECRUITMENT_LOOK_COUNT,
    RECRUITMENT_OFFICER_CAPABILITY,
    RECRUITMENT_OFFICER_HANDLER_ID,
    RECRUITMENT_OFFICER_NAME,
    RECRUITMENT_OFFICER_OP,
    RECRUITMENT_OPTION_DECLINE,
    BleedDryIntent,
    RecruitmentOfficerIntent,
    _current_turn_sequence,
    eligible_recruitment_refs,
    legal_bleed_dry_targets,
    top_four_library_cards,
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


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_ref",
            "target_ref",
            "object_ref",
            "creature_ref",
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


@dataclass(frozen=True)
class RecruitmentOfficerChoiceHandler:
    handler_id: str = RECRUITMENT_OFFICER_HANDLER_ID
    operation: str = RECRUITMENT_OFFICER_OP
    capability: str = RECRUITMENT_OFFICER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 602.2", "CR 608.2", "CR 701.16", "CR 701.20")
    capability_dependencies: tuple[str, ...] = (RECRUITMENT_OFFICER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        top_cards = top_four_library_cards(host_or_query, controller, count=RECRUITMENT_LOOK_COUNT)
        if not top_cards:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_library"),
                continuation_effect=None,
            )
        eligible = eligible_recruitment_refs(host_or_query, controller, count=RECRUITMENT_LOOK_COUNT)
        if not eligible:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_eligible_creature_mv_le_3"),
                continuation_effect=FrozenMap(dict(effect)),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{RECRUITMENT_OFFICER_NAME}: You may reveal a creature card with mana value "
                "3 or less from the top four cards and put it into your hand."
            ),
            choice=ScalarChoice(
                field_name="selected_ref",
                legal_values=(RECRUITMENT_OPTION_DECLINE, *eligible),
            ),
            public_context=FrozenMap(
                {
                    "card_name": RECRUITMENT_OFFICER_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "looked_count": len(top_cards),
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
        top_cards = top_four_library_cards(host_or_query, controller, count=RECRUITMENT_LOOK_COUNT)
        looked_refs = tuple(str(card.ref) for card in top_cards)
        raw_choice = _extract_single_ref(response, "selected_ref")
        if raw_choice == RECRUITMENT_OPTION_DECLINE or raw_choice == "":
            return SemanticChoiceCompletion(
                intents=(
                    RecruitmentOfficerIntent(
                        controller=controller,
                        source_ref=source_ref,
                        selected_ref="",
                        looked_refs=looked_refs,
                    ),
                )
            )
        eligible = set(eligible_recruitment_refs(host_or_query, controller, count=RECRUITMENT_LOOK_COUNT))
        if raw_choice not in eligible:
            raise SemanticChoiceError(
                f"Illegal Recruitment Officer selection: {raw_choice}"
            )
        return SemanticChoiceCompletion(
            intents=(
                RecruitmentOfficerIntent(
                    controller=controller,
                    source_ref=source_ref,
                    selected_ref=raw_choice,
                    looked_refs=looked_refs,
                ),
            )
        )


@dataclass(frozen=True)
class BleedDryChoiceHandler:
    handler_id: str = BLEED_DRY_HANDLER_ID
    operation: str = BLEED_DRY_OP
    capability: str = BLEED_DRY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2", "CR 613.4c", "CR 614.1a")
    capability_dependencies: tuple[str, ...] = (BLEED_DRY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_bleed_dry_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_targets"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{BLEED_DRY_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=targets,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(targets)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": BLEED_DRY_NAME,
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
        legal = set(legal_bleed_dry_targets(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal Bleed Dry target: {target_ref}")
        intent = BleedDryIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=_current_turn_sequence(host_or_query),
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_02_CHOICE_HANDLERS: tuple[Any, ...] = (
    RecruitmentOfficerChoiceHandler(),
    BleedDryChoiceHandler(),
)
