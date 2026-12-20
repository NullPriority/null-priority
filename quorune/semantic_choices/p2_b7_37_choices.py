"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-337``
(``p2-b7-37``).

1. ``MomirVigGreenChoiceHandler`` — Optional library search for a creature
   card when controller casts a green creature spell; reveals it, shuffles,
   and puts it on top of library.
2. ``MomirVigBlueChoiceHandler`` — Auto-continues revealing the top card of
   controller's library when casting a blue creature spell; puts it into hand
   if it is a creature card.
3. ``OrzhovPontiffHauntChoiceHandler`` — Chooses a target creature on the
   battlefield to haunt when Orzhov Pontiff dies.
4. ``OrzhovPontiffModalChoiceHandler`` — Chooses ``pump_own`` (+1/+1 to
   creatures you control) or ``debuff_others`` (-1/-1 to creatures you don't
   control) until end of turn.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_37_runtime import (
    MOMIR_VIG_BLUE_CAPABILITY,
    MOMIR_VIG_BLUE_HANDLER_ID,
    MOMIR_VIG_BLUE_OP,
    MOMIR_VIG_GREEN_CAPABILITY,
    MOMIR_VIG_GREEN_HANDLER_ID,
    MOMIR_VIG_GREEN_OP,
    MOMIR_VIG_NAME,
    ORZHOV_PONTIFF_HAUNT_CAPABILITY,
    ORZHOV_PONTIFF_HAUNT_HANDLER_ID,
    ORZHOV_PONTIFF_HAUNT_OP,
    ORZHOV_PONTIFF_MODAL_CAPABILITY,
    ORZHOV_PONTIFF_MODAL_HANDLER_ID,
    ORZHOV_PONTIFF_MODAL_OP,
    ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS,
    ORZHOV_PONTIFF_MODE_PUMP_OWN,
    ORZHOV_PONTIFF_NAME,
    MomirVigBlueRevealIntent,
    MomirVigGreenTutorIntent,
    OrzhovPontiffHauntIntent,
    OrzhovPontiffModalIntent,
    _battlefield_creature_refs,
    _library_creature_refs,
    _resolve_pontiff_mode,
    _resolve_spell_ref,
    _resolve_target_ref,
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


def _extract_optional_ref(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        norm = response.strip()
        if norm.lower() in ("", "decline", "no", "none", "skip"):
            return ""
        return norm
    if isinstance(response, (list, tuple)):
        if not response:
            return ""
        if len(response) > 1 or not isinstance(response[0], str):
            raise SemanticChoiceError(
                f"Expected at most one string ref for '{field_name}', got {response!r}"
            )
        return response[0].strip()
    if isinstance(response, Mapping):
        for key in (field_name, "selected_ref", "selected_refs", "ref", "refs", "value", "choice"):
            if key in response:
                return _extract_optional_ref(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected optional ref response for '{field_name}', got {type(response).__name__}"
    )


def _extract_mode(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        norm = response.strip().lower()
        if norm in (ORZHOV_PONTIFF_MODE_PUMP_OWN, "pump", "plus", "0", "mode_0"):
            return ORZHOV_PONTIFF_MODE_PUMP_OWN
        if norm in (ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS, "debuff", "minus", "1", "mode_1"):
            return ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS
    if isinstance(response, int) and not isinstance(response, bool):
        if response == 0:
            return ORZHOV_PONTIFF_MODE_PUMP_OWN
        if response == 1:
            return ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "selected"):
            if key in response:
                return _extract_mode(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected '{ORZHOV_PONTIFF_MODE_PUMP_OWN}' or '{ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS}' "
        f"for '{field_name}', got {response!r}"
    )


class MomirVigGreenChoiceHandler:
    handler_id: str = MOMIR_VIG_GREEN_HANDLER_ID
    operation: str = MOMIR_VIG_GREEN_OP
    capability: str = MOMIR_VIG_GREEN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 603.2",
        "CR 608.2",
        "CR 701.19",
        "CR 701.20",
    )
    capability_dependencies: tuple[str, ...] = (MOMIR_VIG_GREEN_CAPABILITY,)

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
        spell_ref = _resolve_spell_ref(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        if spell_ref:
            cont["spell_ref"] = spell_ref

        creature_refs = _library_creature_refs(host_or_query, controller)
        cont["legal_creature_refs"] = creature_refs
        if not creature_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_creature_cards_in_library"),
                continuation_effect=FrozenMap(cont),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{MOMIR_VIG_NAME}: you may search your library for a creature card, "
                "reveal it, then shuffle and put it on top."
            ),
            choice=ObjectChoice(
                field_name="selected_ref",
                zones=("library",),
                legal_refs=creature_refs,
                minimum=0,
                maximum=min(1, len(creature_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": MOMIR_VIG_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "spell_ref": spell_ref,
                    "optional": True,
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
        spell_ref = _resolve_spell_ref(effect, item)
        legal_refs = tuple(
            effect.get("legal_creature_refs")
            or _library_creature_refs(host_or_query, controller)
        )

        # Explicitly check if player declined searching (no shuffle).
        declined = response is None
        if isinstance(response, str) and response.strip().lower() in ("", "decline", "no", "skip"):
            declined = True
        elif isinstance(response, Mapping) and response.get("searched") is False:
            declined = True

        selected_ref = ""
        if not declined:
            selected_ref = _extract_optional_ref(response, "selected_ref")
            if selected_ref and selected_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Card ref '{selected_ref}' is not a legal creature card in library for {MOMIR_VIG_NAME}"
                )

        searched = (not declined) if not (isinstance(response, Mapping) and response.get("searched") is False) else False
        intent = MomirVigGreenTutorIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            spell_ref=spell_ref,
            searched=searched,
            selected_ref=selected_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


class MomirVigBlueChoiceHandler:
    handler_id: str = MOMIR_VIG_BLUE_HANDLER_ID
    operation: str = MOMIR_VIG_BLUE_OP
    capability: str = MOMIR_VIG_BLUE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 603.2", "CR 608.2", "CR 701.16a")
    capability_dependencies: tuple[str, ...] = (MOMIR_VIG_BLUE_CAPABILITY,)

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
        spell_ref = _resolve_spell_ref(effect, item)
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        if spell_ref:
            cont["spell_ref"] = spell_ref
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="resolve_momir_vig_blue_reveal"),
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
        spell_ref = _resolve_spell_ref(effect, item)
        intent = MomirVigBlueRevealIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            spell_ref=spell_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


class OrzhovPontiffHauntChoiceHandler:
    handler_id: str = ORZHOV_PONTIFF_HAUNT_HANDLER_ID
    operation: str = ORZHOV_PONTIFF_HAUNT_OP
    capability: str = ORZHOV_PONTIFF_HAUNT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 400.7",
        "CR 603.2",
        "CR 702.55a",
        "CR 702.55b",
    )
    capability_dependencies: tuple[str, ...] = (ORZHOV_PONTIFF_HAUNT_CAPABILITY,)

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
        bound_target = _resolve_target_ref(effect, item)
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        if bound_target:
            cont["target_ref"] = bound_target
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="haunt_target_bound"),
                continuation_effect=FrozenMap(cont),
            )

        legal_refs = _battlefield_creature_refs(host_or_query)
        cont["legal_creature_refs"] = legal_refs
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_target_creature_to_haunt"),
                continuation_effect=FrozenMap(cont),
            )
        request = SemanticChoiceRequest(
            prompt=f"{ORZHOV_PONTIFF_NAME}: choose target creature to haunt.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ORZHOV_PONTIFF_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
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
        target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
        if not target_ref and response is not None:
            target_ref = _extract_optional_ref(response, "target_ref")
        legal_refs = effect.get("legal_creature_refs")
        if legal_refs and target_ref and target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Target ref '{target_ref}' is not a legal creature for {ORZHOV_PONTIFF_NAME} haunt"
            )
        intent = OrzhovPontiffHauntIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


class OrzhovPontiffModalChoiceHandler:
    handler_id: str = ORZHOV_PONTIFF_MODAL_HANDLER_ID
    operation: str = ORZHOV_PONTIFF_MODAL_OP
    capability: str = ORZHOV_PONTIFF_MODAL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 611.2",
        "CR 613.4c",
        "CR 700.2",
        "CR 702.55c",
    )
    capability_dependencies: tuple[str, ...] = (ORZHOV_PONTIFF_MODAL_CAPABILITY,)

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
        trigger_reason = str(effect.get("trigger_reason") or "")
        mode = _resolve_pontiff_mode(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        if trigger_reason:
            cont["trigger_reason"] = trigger_reason
        if mode is not None:
            cont["mode"] = mode
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="mode_already_chosen"),
                continuation_effect=FrozenMap(cont),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{ORZHOV_PONTIFF_NAME}: choose one — creatures you control get +1/+1 "
                "until end of turn, or creatures you don't control get -1/-1 until end of turn."
            ),
            choice=ScalarChoice(
                field_name="mode",
                legal_values=(
                    ORZHOV_PONTIFF_MODE_PUMP_OWN,
                    ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS,
                ),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ORZHOV_PONTIFF_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "trigger_reason": trigger_reason,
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
        trigger_reason = str(effect.get("trigger_reason") or "")
        mode = _resolve_pontiff_mode(effect, item)
        if mode is None:
            mode = _extract_mode(response, "mode")
        intent = OrzhovPontiffModalIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            mode=mode,
            trigger_reason=trigger_reason,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B7_37_CHOICE_HANDLERS: tuple[Any, ...] = (
    MomirVigGreenChoiceHandler(),
    MomirVigBlueChoiceHandler(),
    OrzhovPontiffHauntChoiceHandler(),
    OrzhovPontiffModalChoiceHandler(),
)
