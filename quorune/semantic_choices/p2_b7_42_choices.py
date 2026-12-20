"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-342``
(``p2-b7-42``).

1. ``DimirCharmChoiceHandler`` — Modal instant:
   - Mode ``counter_sorcery``: Auto-continues to counter target sorcery spell.
   - Mode ``destroy_power_2_or_less``: Auto-continues to destroy target
     creature with power 2 or less.
   - Mode ``look_three_put_one_back``: Looks at the top three cards of target
     player's library, chooses one card to put back on top, and puts the rest
     into that player's graveyard.
2. ``DrownInFilthChoiceHandler`` — Auto-continues Drown in Filth's resolution:
   mills four cards from controller's library, then gives target creature
   -1/-1 until end of turn for each land card in controller's graveyard.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_42_runtime import (
    DIMIR_CHARM_CAPABILITY,
    DIMIR_CHARM_HANDLER_ID,
    DIMIR_CHARM_LOOK_COUNT,
    DIMIR_CHARM_MODE_COUNTER,
    DIMIR_CHARM_MODE_DESTROY,
    DIMIR_CHARM_MODE_LOOK,
    DIMIR_CHARM_NAME,
    DIMIR_CHARM_OP,
    DROWN_IN_FILTH_CAPABILITY,
    DROWN_IN_FILTH_HANDLER_ID,
    DROWN_IN_FILTH_OP,
    DimirCharmCounterSorceryIntent,
    DimirCharmDestroyIntent,
    DimirCharmLookIntent,
    DrownInFilthIntent,
    _resolve_dimir_charm_mode,
    _resolve_target_player,
    _resolve_target_ref,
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


def _extract_single_ref(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, (list, tuple)):
        if len(response) != 1 or not isinstance(response[0], str):
            raise SemanticChoiceError(
                f"Expected a single string ref for '{field_name}', got {response!r}"
            )
        return response[0].strip()
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return _extract_single_ref(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected ref response for '{field_name}', got {type(response).__name__}"
    )


class DimirCharmChoiceHandler:
    handler_id: str = DIMIR_CHARM_HANDLER_ID
    operation: str = DIMIR_CHARM_OP
    capability: str = DIMIR_CHARM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 401.3",
        "CR 608.2",
        "CR 700.2",
        "CR 701.5a",
        "CR 701.6a",
        "CR 701.8a",
    )
    capability_dependencies: tuple[str, ...] = (DIMIR_CHARM_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        mode = _resolve_dimir_charm_mode(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["mode"] = mode

        if mode == DIMIR_CHARM_MODE_COUNTER:
            cont["target_ref"] = _resolve_target_ref(effect, item)
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="resolve_dimir_charm_counter_sorcery"),
                continuation_effect=FrozenMap(cont),
            )

        if mode == DIMIR_CHARM_MODE_DESTROY:
            cont["target_ref"] = _resolve_target_ref(effect, item)
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="resolve_dimir_charm_destroy"),
                continuation_effect=FrozenMap(cont),
            )

        # Look mode: top 3 cards of target player's library.
        target_player = _resolve_target_player(effect, item, controller)
        cont["target_player"] = target_player
        looked_refs = _top_library_refs(host_or_query, target_player, DIMIR_CHARM_LOOK_COUNT)
        cont["looked_refs"] = looked_refs
        if not looked_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_library_empty"),
                continuation_effect=FrozenMap(cont),
            )
        if len(looked_refs) == 1:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="single_card_put_back"),
                continuation_effect=FrozenMap(cont),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{DIMIR_CHARM_NAME}: look at the top {len(looked_refs)} card(s) "
                f"of {target_player}'s library. Choose one to put back on top; "
                "the rest go into that player's graveyard."
            ),
            choice=ObjectChoice(
                field_name="put_back_ref",
                zones=("library",),
                legal_refs=looked_refs,
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DIMIR_CHARM_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "target_player": target_player,
                    "source_ref": source_ref,
                    "mode": mode,
                    "looked_count": len(looked_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        mode = _resolve_dimir_charm_mode(effect, item)

        if mode == DIMIR_CHARM_MODE_COUNTER:
            target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
            return SemanticChoiceCompletion(
                intents=(
                    DimirCharmCounterSorceryIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        target_ref=target_ref,
                    ),
                )
            )

        if mode == DIMIR_CHARM_MODE_DESTROY:
            target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
            return SemanticChoiceCompletion(
                intents=(
                    DimirCharmDestroyIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        target_ref=target_ref,
                    ),
                )
            )

        target_player = str(
            effect.get("target_player")
            or _resolve_target_player(effect, item, controller)
        )
        looked_refs = tuple(
            effect.get("looked_refs")
            or _top_library_refs(host_or_query, target_player, DIMIR_CHARM_LOOK_COUNT)
        )
        if not looked_refs:
            put_back_ref = ""
        elif len(looked_refs) == 1:
            put_back_ref = looked_refs[0]
        else:
            put_back_ref = _extract_single_ref(response, "put_back_ref")
            if put_back_ref not in set(looked_refs):
                raise SemanticChoiceError(
                    f"Card ref '{put_back_ref}' is not among the looked cards for {DIMIR_CHARM_NAME}"
                )
        return SemanticChoiceCompletion(
            intents=(
                DimirCharmLookIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    target_player=target_player,
                    looked_refs=looked_refs,
                    put_back_ref=put_back_ref,
                ),
            )
        )


class DrownInFilthChoiceHandler:
    handler_id: str = DROWN_IN_FILTH_HANDLER_ID
    operation: str = DROWN_IN_FILTH_OP
    capability: str = DROWN_IN_FILTH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 608.2",
        "CR 611.2",
        "CR 613.4c",
        "CR 701.13a",
    )
    capability_dependencies: tuple[str, ...] = (DROWN_IN_FILTH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        target_ref = _resolve_target_ref(effect, item)
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["target_ref"] = target_ref
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="resolve_drown_in_filth"),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
        return SemanticChoiceCompletion(
            intents=(
                DrownInFilthIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    target_ref=target_ref,
                ),
            )
        )


P2_B7_42_CHOICE_HANDLERS: tuple[Any, ...] = (
    DimirCharmChoiceHandler(),
    DrownInFilthChoiceHandler(),
)
