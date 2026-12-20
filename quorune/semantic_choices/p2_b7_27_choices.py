"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-327``
(``p2-b7-27``).

1. ``KeralKeepDisciplesChoiceHandler`` — Auto-continues Keral Keep Disciples'
   Chandra loyalty-ability trigger, dealing 1 damage to each opponent when the
   trigger condition holds.
2. ``LilianasScroungerChoiceHandler`` — Checks the CR 603.4 intervening-if
   (``if a creature died this turn``) and lets the controller optionally choose
   a Liliana planeswalker they control to receive a loyalty counter.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_27_runtime import (
    KERAL_KEEP_DISCIPLES_CAPABILITY,
    KERAL_KEEP_DISCIPLES_DAMAGE,
    KERAL_KEEP_DISCIPLES_HANDLER_ID,
    KERAL_KEEP_DISCIPLES_NAME,
    KERAL_KEEP_DISCIPLES_OP,
    LILIANAS_SCROUNGER_CAPABILITY,
    LILIANAS_SCROUNGER_HANDLER_ID,
    LILIANAS_SCROUNGER_NAME,
    LILIANAS_SCROUNGER_OP,
    KeralKeepDisciplesDamageIntent,
    LilianasScroungerCounterIntent,
    _active_opponent_seats,
    _keral_keep_disciples_skip_reason,
    _liliana_planeswalker_refs,
    creature_died_this_turn,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response if response else None
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError(
                f"Expected string refs for '{field_name}', got {response!r}"
            )
        if len(set(response)) != len(response):
            raise SemanticChoiceError(
                f"Duplicate refs for '{field_name}': {response!r}"
            )
        if len(response) > 1:
            raise SemanticChoiceError(
                f"Expected at most 1 ref for '{field_name}', got {len(response)}"
            )
        return response[0] if response else None
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return _extract_optional_ref(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected optional ref response for '{field_name}', got {type(response).__name__}"
    )


class KeralKeepDisciplesChoiceHandler:
    handler_id: str = KERAL_KEEP_DISCIPLES_HANDLER_ID
    operation: str = KERAL_KEEP_DISCIPLES_OP
    capability: str = KERAL_KEEP_DISCIPLES_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3", "CR 603.2", "CR 606.2")
    capability_dependencies: tuple[str, ...] = (KERAL_KEEP_DISCIPLES_CAPABILITY,)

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
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        skip_reason = _keral_keep_disciples_skip_reason(
            host_or_query, effect, item, controller
        )
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        if skip_reason is not None:
            cont["skip_reason"] = skip_reason
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason=skip_reason),
                continuation_effect=FrozenMap(cont),
            )
        opponents = _active_opponent_seats(host_or_query, controller)
        if not opponents:
            cont["skip_reason"] = "no_opponents"
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_opponents"),
                continuation_effect=FrozenMap(cont),
            )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="triggered_damage_auto_resolve"),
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        skip_reason = effect.get("skip_reason")
        if skip_reason is None:
            skip_reason = _keral_keep_disciples_skip_reason(
                host_or_query, effect, item, controller
            )
        opponents = (
            ()
            if skip_reason is not None
            else _active_opponent_seats(host_or_query, controller)
        )
        return SemanticChoiceCompletion(
            intents=(
                KeralKeepDisciplesDamageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    opponents=opponents,
                    damage=KERAL_KEEP_DISCIPLES_DAMAGE,
                    skip_reason=str(skip_reason) if skip_reason is not None else None,
                ),
            ),
            prepend_effects=(),
        )


class LilianasScroungerChoiceHandler:
    handler_id: str = LILIANAS_SCROUNGER_HANDLER_ID
    operation: str = LILIANAS_SCROUNGER_OP
    capability: str = LILIANAS_SCROUNGER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 306.5b", "CR 603.4", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (LILIANAS_SCROUNGER_CAPABILITY,)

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

        died = creature_died_this_turn(host_or_query, effect, item)
        cont["creature_died_this_turn"] = died
        if not died:
            cont["skip_reason"] = "no_creature_died_this_turn"
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_creature_died_this_turn"),
                continuation_effect=FrozenMap(cont),
            )

        legal_refs = _liliana_planeswalker_refs(host_or_query, controller)
        if not legal_refs:
            cont["skip_reason"] = "no_liliana_planeswalker_controlled"
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_liliana_planeswalker_controlled"),
                continuation_effect=FrozenMap(cont),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{LILIANAS_SCROUNGER_NAME}: you may put a loyalty counter on a "
                "Liliana planeswalker you control."
            ),
            choice=ObjectChoice(
                field_name="liliana_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": LILIANAS_SCROUNGER_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "creature_died_this_turn": True,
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
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        if request is None:
            reason = str(effect.get("skip_reason") or "no_creature_died_this_turn")
            return SemanticChoiceCompletion(
                intents=(
                    LilianasScroungerCounterIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        target_ref=None,
                        applied=False,
                        reason=reason,
                    ),
                ),
                prepend_effects=(),
            )

        legal_refs = tuple(request.choice.legal_refs)
        chosen = _extract_optional_ref(response, "liliana_ref")
        if chosen is None:
            return SemanticChoiceCompletion(
                intents=(
                    LilianasScroungerCounterIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        target_ref=None,
                        applied=False,
                        reason="declined",
                    ),
                ),
                prepend_effects=(),
            )
        if chosen not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal Liliana planeswalker ref for {LILIANAS_SCROUNGER_NAME}: {chosen!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                LilianasScroungerCounterIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    target_ref=chosen,
                    applied=True,
                    reason="added_loyalty_counter",
                ),
            ),
            prepend_effects=(),
        )


P2_B7_27_CHOICE_HANDLERS: tuple[Any, ...] = (
    KeralKeepDisciplesChoiceHandler(),
    LilianasScroungerChoiceHandler(),
)
