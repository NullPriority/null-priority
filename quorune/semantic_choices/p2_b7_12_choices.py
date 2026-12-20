"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-312``
(``p2-b7-12``).

1. ``GravenLoreChoiceHandler`` — Reads the amount of snow mana ``{S}`` spent
   to cast Graven Lore, lets the controller choose which of the top X cards of
   their library to put on the bottom (scry X), then draws three cards.
2. ``KarfellHarbingerChoiceHandler`` — Auto-continues Karfell Harbinger's
   ``{T}: Add {U}`` mana ability, recording its CR 106.6 restriction (foretell
   a card from hand or cast an instant or sorcery spell).
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_12_runtime import (
    GRAVEN_LORE_CAPABILITY,
    GRAVEN_LORE_HANDLER_ID,
    GRAVEN_LORE_NAME,
    GRAVEN_LORE_OP,
    KARFELL_HARBINGER_CAPABILITY,
    KARFELL_HARBINGER_HANDLER_ID,
    KARFELL_HARBINGER_NAME,
    KARFELL_HARBINGER_OP,
    GravenLoreResolveIntent,
    KarfellHarbingerManaIntent,
    _resolve_snow_mana_spent,
    _top_library_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError(
                f"Expected string refs for '{field_name}', got {response!r}"
            )
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return _extract_ref_tuple(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected ref list response for '{field_name}', got {type(response).__name__}"
    )


class GravenLoreChoiceHandler:
    handler_id: str = GRAVEN_LORE_HANDLER_ID
    operation: str = GRAVEN_LORE_OP
    capability: str = GRAVEN_LORE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 107.4h", "CR 121.1", "CR 608.2", "CR 701.18")
    capability_dependencies: tuple[str, ...] = (GRAVEN_LORE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        scry_count = _resolve_snow_mana_spent(effect, item)
        legal_refs = _top_library_refs(host_or_query, controller, scry_count)
        if not legal_refs:
            cont = dict(effect)
            cont["controller"] = controller
            cont["source_ref"] = source_ref
            cont["snow_mana_spent"] = scry_count
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_cards_to_scry"),
                continuation_effect=FrozenMap(cont),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{GRAVEN_LORE_NAME}: scry {len(legal_refs)} — choose any number "
                "of cards to put on the bottom of your library."
            ),
            choice=ObjectChoice(
                field_name="bottom_refs",
                zones=("library",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(len(legal_refs), len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GRAVEN_LORE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "scry_count": scry_count,
                }
            ),
        )
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        cont["snow_mana_spent"] = scry_count
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        scry_count = _resolve_snow_mana_spent(effect, item)
        if request is None:
            return SemanticChoiceCompletion(
                intents=(
                    GravenLoreResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        scry_count=scry_count,
                        top_refs=(),
                        bottom_refs=(),
                    ),
                ),
                prepend_effects=(),
            )
        legal_refs = tuple(request.choice.legal_refs)
        bottom_refs = _extract_ref_tuple(response, "bottom_refs")
        if len(set(bottom_refs)) != len(bottom_refs):
            raise SemanticChoiceError(
                f"Duplicate card refs in {GRAVEN_LORE_NAME} scry selection: {bottom_refs!r}"
            )
        for ref in bottom_refs:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal card ref for {GRAVEN_LORE_NAME} scry: {ref!r}"
                )
        bottom_set = set(bottom_refs)
        top_refs = tuple(r for r in legal_refs if r not in bottom_set)
        return SemanticChoiceCompletion(
            intents=(
                GravenLoreResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    scry_count=scry_count,
                    top_refs=top_refs,
                    bottom_refs=bottom_refs,
                ),
            ),
            prepend_effects=(),
        )


class KarfellHarbingerChoiceHandler:
    handler_id: str = KARFELL_HARBINGER_HANDLER_ID
    operation: str = KARFELL_HARBINGER_OP
    capability: str = KARFELL_HARBINGER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 106.6", "CR 602.2", "CR 605.1", "CR 702.143")
    capability_dependencies: tuple[str, ...] = (KARFELL_HARBINGER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="mana_ability_auto_resolve"),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        return SemanticChoiceCompletion(
            intents=(
                KarfellHarbingerManaIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                ),
            ),
            prepend_effects=(),
        )


P2_B7_12_CHOICE_HANDLERS: tuple[Any, ...] = (
    GravenLoreChoiceHandler(),
    KarfellHarbingerChoiceHandler(),
)
