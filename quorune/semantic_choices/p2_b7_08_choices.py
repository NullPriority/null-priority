"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-308``
(``p2-b7-08``).

1. ``ClosingStatementChoiceHandler`` — Selects target creature or planeswalker
   you don't control to destroy, and optionally up to one target creature you
   control to receive a +1/+1 counter.
2. ``ContactOtherPlaneChoiceHandler`` — Rolls a deterministic d20 via
   ``plan_fixed_die_roll``; on 1—9 auto-continues to draw 2 cards, on 10—19
   offers scry 2 then draws 2 cards, on 20 offers scry 3 then draws 3 cards.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_08_runtime import (
    CLOSING_STATEMENT_CAPABILITY,
    CLOSING_STATEMENT_HANDLER_ID,
    CLOSING_STATEMENT_NAME,
    CLOSING_STATEMENT_OP,
    CONTACT_OTHER_PLANE_CAPABILITY,
    CONTACT_OTHER_PLANE_HANDLER_ID,
    CONTACT_OTHER_PLANE_NAME,
    CONTACT_OTHER_PLANE_OP,
    ClosingStatementResolveIntent,
    ContactOtherPlaneResolveIntent,
    _legal_closing_statement_counter_refs,
    _legal_closing_statement_destroy_refs,
    _library_top_refs,
    _roll_contact_other_plane_d20,
    contact_other_plane_outcome_for_roll,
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
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "target_ref", "selected_ref", "ref", "value", "choice"):
            val = response.get(key)
            if isinstance(val, str):
                return val
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0]
    raise SemanticChoiceError(
        f"Expected single ref string response for '{field_name}', got {type(response).__name__}"
    )


def _extract_optional_single_ref(response: Any, field_name: str) -> str | None:
    if response is None or response == "" or response == [] or response == ():
        return None
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return None
        if len(response) == 1 and isinstance(response[0], str):
            return response[0]
        raise SemanticChoiceError(
            f"Expected at most one ref for '{field_name}', got {len(response)}"
        )
    if isinstance(response, Mapping):
        val = response.get(field_name)
        if val is None or val == "" or val == [] or val == ():
            return None
        if isinstance(val, str):
            return val
        if isinstance(val, (list, tuple)):
            if len(val) == 0:
                return None
            if len(val) == 1 and isinstance(val[0], str):
                return val[0]
        raise SemanticChoiceError(
            f"Expected at most one ref for '{field_name}', got {val!r}"
        )
    raise SemanticChoiceError(
        f"Invalid optional ref response for '{field_name}': {type(response).__name__}"
    )


def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None or response == "" or response == [] or response == ():
        return ()
    raw: Any = response
    if isinstance(response, Mapping):
        raw = response.get(field_name, ())
    if raw is None or raw == "" or raw == [] or raw == ():
        return ()
    if isinstance(raw, str):
        return (raw,)
    if isinstance(raw, (list, tuple)):
        if not all(isinstance(r, str) for r in raw):
            raise SemanticChoiceError(f"All refs in '{field_name}' must be strings")
        return tuple(raw)
    raise SemanticChoiceError(
        f"Expected sequence of refs for '{field_name}', got {type(raw).__name__}"
    )


class ClosingStatementChoiceHandler:
    handler_id: str = CLOSING_STATEMENT_HANDLER_ID
    operation: str = CLOSING_STATEMENT_OP
    capability: str = CLOSING_STATEMENT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 122.1a", "CR 513.1", "CR 601.2f", "CR 608.2", "CR 701.7")
    capability_dependencies: tuple[str, ...] = (CLOSING_STATEMENT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        phase = str(effect.get("phase") or "destroy")

        if phase == "counter":
            counter_refs = _legal_closing_statement_counter_refs(host_or_query, controller)
            destroy_ref = str(effect.get("destroy_target_ref") or "")
            if not counter_refs:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_optional_counter_target"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        ClosingStatementResolveIntent(
                            controller=controller,
                            source_ref=source_ref,
                            destroy_target_ref=destroy_ref,
                            counter_target_ref=None,
                        ),
                    ),
                )
            request = SemanticChoiceRequest(
                prompt=f"{CLOSING_STATEMENT_NAME}: put a +1/+1 counter on up to one target creature you control.",
                choice=ObjectChoice(
                    field_name="counter_target_ref",
                    zones=("battlefield",),
                    legal_refs=counter_refs,
                    minimum=0,
                    maximum=min(1, len(counter_refs)),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": CLOSING_STATEMENT_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "phase": "counter",
                        "destroy_target_ref": destroy_ref,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(dict(effect)),
            )

        destroy_refs = _legal_closing_statement_destroy_refs(host_or_query, controller)
        if not destroy_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{CLOSING_STATEMENT_NAME}: choose target creature or planeswalker you don't control to destroy.",
            choice=ObjectChoice(
                field_name="destroy_target_ref",
                zones=("battlefield",),
                legal_refs=destroy_refs,
                minimum=1,
                maximum=min(1, len(destroy_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": CLOSING_STATEMENT_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "phase": "destroy",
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
        phase = str(effect.get("phase") or "destroy")

        if phase == "counter":
            destroy_ref = str(effect.get("destroy_target_ref") or "")
            counter_ref = _extract_optional_single_ref(response, "counter_target_ref")
            if counter_ref is not None and counter_ref not in request.choice.legal_refs:
                raise SemanticChoiceError(
                    f"Illegal +1/+1 counter target for {CLOSING_STATEMENT_NAME}: {counter_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    ClosingStatementResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        destroy_target_ref=destroy_ref,
                        counter_target_ref=counter_ref,
                    ),
                ),
            )

        destroy_ref = _extract_single_ref(response, "destroy_target_ref")
        if destroy_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal destroy target for {CLOSING_STATEMENT_NAME}: {destroy_ref!r}"
            )

        # Allow combined single-step response containing counter_target_ref
        if isinstance(response, Mapping) and "counter_target_ref" in response:
            counter_ref = _extract_optional_single_ref(response, "counter_target_ref")
            if counter_ref is not None:
                legal_counter_refs = _legal_closing_statement_counter_refs(host_or_query, controller)
                if counter_ref not in legal_counter_refs:
                    raise SemanticChoiceError(
                        f"Illegal +1/+1 counter target for {CLOSING_STATEMENT_NAME}: {counter_ref!r}"
                    )
            return SemanticChoiceCompletion(
                intents=(
                    ClosingStatementResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        destroy_target_ref=destroy_ref,
                        counter_target_ref=counter_ref,
                    ),
                ),
            )

        counter_refs = _legal_closing_statement_counter_refs(host_or_query, controller)
        if counter_refs:
            next_effect = dict(effect)
            next_effect["phase"] = "counter"
            next_effect["controller"] = controller
            next_effect["source_ref"] = source_ref
            next_effect["destroy_target_ref"] = destroy_ref
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap(next_effect),),
            )

        return SemanticChoiceCompletion(
            intents=(
                ClosingStatementResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    destroy_target_ref=destroy_ref,
                    counter_target_ref=None,
                ),
            ),
        )


class ContactOtherPlaneChoiceHandler:
    handler_id: str = CONTACT_OTHER_PLANE_HANDLER_ID
    operation: str = CONTACT_OTHER_PLANE_OP
    capability: str = CONTACT_OTHER_PLANE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 121.1", "CR 608.2", "CR 701.18", "CR 706.2")
    capability_dependencies: tuple[str, ...] = (CONTACT_OTHER_PLANE_CAPABILITY,)

    def _resolve_roll(
        self,
        host_or_query: Any,
        controller: str,
        source_ref: str,
        effect: Mapping[str, Any],
    ) -> tuple[int, int, int]:
        if "roll_result" in effect and isinstance(effect["roll_result"], int) and not isinstance(effect["roll_result"], bool):
            roll_result = int(effect["roll_result"])
        else:
            roll_result, _occurrence = _roll_contact_other_plane_d20(
                host_or_query,
                controller,
                source_ref,
                effect=effect,
            )
        scry_count, draw_count = contact_other_plane_outcome_for_roll(roll_result)
        return roll_result, scry_count, draw_count

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        roll_result, scry_count, draw_count = self._resolve_roll(
            host_or_query, controller, source_ref, effect
        )

        if scry_count <= 0:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_scry_required"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    ContactOtherPlaneResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        roll_result=roll_result,
                        scry_count=scry_count,
                        draw_count=draw_count,
                    ),
                ),
            )

        top_refs = _library_top_refs(host_or_query, controller, scry_count)
        if not top_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_library"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    ContactOtherPlaneResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        roll_result=roll_result,
                        scry_count=scry_count,
                        draw_count=draw_count,
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["roll_result"] = roll_result
        continuation["scry_count"] = scry_count
        continuation["draw_count"] = draw_count

        request = SemanticChoiceRequest(
            prompt=(
                f"{CONTACT_OTHER_PLANE_NAME}: rolled {roll_result}. "
                f"Scry {scry_count} — choose any number of top cards to put on the bottom of your library."
            ),
            choice=ObjectChoice(
                field_name="bottom_refs",
                zones=("library",),
                legal_refs=top_refs,
                minimum=0,
                maximum=len(top_refs),
            ),
            public_context=FrozenMap(
                {
                    "card_name": CONTACT_OTHER_PLANE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "roll_result": roll_result,
                    "scry_count": scry_count,
                    "draw_count": draw_count,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        roll_result, scry_count, draw_count = self._resolve_roll(
            host_or_query, controller, source_ref, effect
        )
        legal_refs = request.choice.legal_refs
        bottom_refs = _extract_ref_tuple(response, "bottom_refs")
        if len(set(bottom_refs)) != len(bottom_refs):
            raise SemanticChoiceError(
                f"Duplicate refs in bottom_refs for {CONTACT_OTHER_PLANE_NAME}"
            )
        for ref in bottom_refs:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal scry bottom ref for {CONTACT_OTHER_PLANE_NAME}: {ref!r}"
                )
        top_order: tuple[str, ...] = ()
        if isinstance(response, Mapping) and "top_order" in response:
            top_order = _extract_ref_tuple(response, "top_order")
            expected_kept = set(legal_refs) - set(bottom_refs)
            if len(set(top_order)) != len(top_order) or set(top_order) != expected_kept:
                raise SemanticChoiceError(
                    f"top_order for {CONTACT_OTHER_PLANE_NAME} must be a permutation of kept scried cards"
                )
        return SemanticChoiceCompletion(
            intents=(
                ContactOtherPlaneResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    roll_result=roll_result,
                    scry_count=scry_count,
                    draw_count=draw_count,
                    bottom_refs=bottom_refs,
                    top_order=top_order,
                ),
            ),
        )


P2_B7_08_CHOICE_HANDLERS = (
    ClosingStatementChoiceHandler(),
    ContactOtherPlaneChoiceHandler(),
)
