"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-291``
(``p2-b6-51``).

1. ``EngulfingSlagwurmChoiceHandler`` — When Engulfing Slagwurm blocks or
   becomes blocked by a creature, destroys that creature (respecting
   indestructible) and controller gains life equal to its toughness (using LKI
   if it already left the battlefield).
2. ``FrontierMastodonChoiceHandler`` — Ferocious replacement check on entry:
   enters with a +1/+1 counter if controller controls another creature with
   effective power 4 or greater.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_51_runtime import (
    MASTODON_CAPABILITY,
    MASTODON_ENTER_WITH_COUNTER,
    MASTODON_ENTER_WITHOUT_COUNTER,
    MASTODON_HANDLER_ID,
    MASTODON_NAME,
    MASTODON_OP,
    SLAGWURM_CAPABILITY,
    SLAGWURM_HANDLER_ID,
    SLAGWURM_NAME,
    SLAGWURM_OP,
    EngulfingSlagwurmIntent,
    FrontierMastodonIntent,
    controller_has_ferocious,
    legal_slagwurm_combat_creatures,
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
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single value for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class EngulfingSlagwurmChoiceHandler:
    handler_id: str = SLAGWURM_HANDLER_ID
    operation: str = SLAGWURM_OP
    capability: str = SLAGWURM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 119.3",
        "CR 509.1h",
        "CR 603.2",
        "CR 608.2h",
        "CR 701.7",
        "CR 702.12",
    )
    capability_dependencies: tuple[str, ...] = (SLAGWURM_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        bound_ref = str(effect.get("combat_creature_ref") or "")
        if bound_ref:
            legal_refs: tuple[str, ...] = (bound_ref,)
        else:
            legal_refs = legal_slagwurm_combat_creatures(host_or_query, source_ref)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_combat_creature"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{SLAGWURM_NAME}: Destroy that creature and gain life equal to its toughness.",
            choice=ObjectChoice(
                field_name="combat_creature_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": SLAGWURM_NAME,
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        combat_ref = _extract_single_ref(response, "combat_creature_ref")
        if combat_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal combat creature for {SLAGWURM_NAME}: {combat_ref!r}"
            )
        raw_lki = effect.get("lki_toughness")
        lki_toughness = (
            raw_lki
            if isinstance(raw_lki, int) and not isinstance(raw_lki, bool)
            else None
        )
        return SemanticChoiceCompletion(
            intents=(
                EngulfingSlagwurmIntent(
                    controller=controller,
                    source_ref=source_ref,
                    combat_creature_ref=combat_ref,
                    lki_toughness=lki_toughness,
                ),
            ),
        )


@dataclass(frozen=True)
class FrontierMastodonChoiceHandler:
    handler_id: str = MASTODON_HANDLER_ID
    operation: str = MASTODON_OP
    capability: str = MASTODON_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1a",
        "CR 613.4c",
        "CR 614.1c",
        "CR 614.12",
    )
    capability_dependencies: tuple[str, ...] = (MASTODON_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        ferocious_met = controller_has_ferocious(
            host_or_query, controller, exclude_ref=source_ref
        )
        legal_value = (
            MASTODON_ENTER_WITH_COUNTER
            if ferocious_met
            else MASTODON_ENTER_WITHOUT_COUNTER
        )
        request = SemanticChoiceRequest(
            prompt=f"{MASTODON_NAME}: Ferocious entry check.",
            choice=ScalarChoice(
                field_name="entry_mode",
                legal_values=(legal_value,),
            ),
            public_context=FrozenMap(
                {
                    "card_name": MASTODON_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "ferocious_met": ferocious_met,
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        chosen = _extract_single_ref(response, "entry_mode")
        if chosen not in request.choice.legal_values:
            raise SemanticChoiceError(
                f"Illegal entry mode for {MASTODON_NAME}: {chosen!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                FrontierMastodonIntent(
                    controller=controller,
                    source_ref=source_ref,
                    ferocious_met=(chosen == MASTODON_ENTER_WITH_COUNTER),
                ),
            ),
        )


P2_B6_51_CHOICE_HANDLERS = (
    EngulfingSlagwurmChoiceHandler(),
    FrontierMastodonChoiceHandler(),
)
