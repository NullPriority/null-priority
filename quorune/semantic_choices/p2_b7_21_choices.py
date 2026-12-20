"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-321``
(``p2-b7-21``).

1. ``PestilentHazeChoiceHandler`` — Modal sorcery (CR 700.2): choose one of
   ``all_creatures_minus_2_minus_2`` or
   ``remove_two_loyalty_counters_from_each_planeswalker``.
2. ``RedcapMeleeChoiceHandler`` — Deals 4 damage to target creature or
   planeswalker; if a nonred permanent is dealt damage this way, you sacrifice
   a land.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_21_runtime import (
    PESTILENT_HAZE_CAPABILITY,
    PESTILENT_HAZE_HANDLER_ID,
    PESTILENT_HAZE_MODES,
    PESTILENT_HAZE_NAME,
    PESTILENT_HAZE_OP,
    REDCAP_MELEE_CAPABILITY,
    REDCAP_MELEE_DAMAGE,
    REDCAP_MELEE_HANDLER_ID,
    REDCAP_MELEE_NAME,
    REDCAP_MELEE_OP,
    PestilentHazeIntent,
    RedcapMeleeIntent,
    _card_by_ref,
    is_nonred_permanent,
    legal_controlled_lands,
    legal_redcap_melee_targets,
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


def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single value for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class PestilentHazeChoiceHandler:
    handler_id: str = PESTILENT_HAZE_HANDLER_ID
    operation: str = PESTILENT_HAZE_OP
    capability: str = PESTILENT_HAZE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1",
        "CR 306.5",
        "CR 611.2a",
        "CR 700.2",
    )
    capability_dependencies: tuple[str, ...] = (PESTILENT_HAZE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        preset_mode = effect.get("mode")
        if isinstance(preset_mode, str) and preset_mode in PESTILENT_HAZE_MODES:
            intent = PestilentHazeIntent(
                controller=controller,
                source_ref=source_ref,
                mode=preset_mode,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason=f"mode_preselected:{preset_mode}"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        request = SemanticChoiceRequest(
            prompt=(
                f"{PESTILENT_HAZE_NAME}: Choose one — all creatures get -2/-2 "
                "until end of turn, or remove two loyalty counters from each planeswalker."
            ),
            choice=ScalarChoice(
                field_name="mode",
                legal_values=PESTILENT_HAZE_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": PESTILENT_HAZE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "modes": PESTILENT_HAZE_MODES,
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
        mode = _extract_single_value(response, "mode")
        if mode not in PESTILENT_HAZE_MODES:
            raise SemanticChoiceError(
                f"Illegal mode for {PESTILENT_HAZE_NAME}: {mode!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                PestilentHazeIntent(
                    controller=controller,
                    source_ref=source_ref,
                    mode=mode,
                ),
            ),
        )


@dataclass(frozen=True)
class RedcapMeleeChoiceHandler:
    handler_id: str = REDCAP_MELEE_HANDLER_ID
    operation: str = REDCAP_MELEE_OP
    capability: str = REDCAP_MELEE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 105.1",
        "CR 120.3",
        "CR 608.2",
        "CR 701.17",
    )
    capability_dependencies: tuple[str, ...] = (REDCAP_MELEE_CAPABILITY,)

    def _prepare_for_target(
        self,
        host_or_query: Any,
        effect: Mapping[str, Any],
        controller: str,
        source_ref: str,
        target_ref: str,
    ) -> SemanticChoicePreparation:
        _, target_card = _card_by_ref(host_or_query, target_ref)
        if target_card is None or getattr(target_card, "zone", None) != "battlefield":
            intent = RedcapMeleeIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=target_ref,
                damage=REDCAP_MELEE_DAMAGE,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="redcap_melee_target_missing"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        nonred = is_nonred_permanent(host_or_query, target_card)
        if not nonred:
            intent = RedcapMeleeIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=target_ref,
                damage=REDCAP_MELEE_DAMAGE,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="redcap_melee_red_target_no_sacrifice"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        lands = legal_controlled_lands(host_or_query, controller)
        if not lands:
            intent = RedcapMeleeIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=target_ref,
                damage=REDCAP_MELEE_DAMAGE,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="redcap_melee_no_lands_to_sacrifice"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        preset_land = effect.get("sacrifice_land_ref")
        if isinstance(preset_land, str) and preset_land in lands:
            intent = RedcapMeleeIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=target_ref,
                sacrifice_land_ref=preset_land,
                damage=REDCAP_MELEE_DAMAGE,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="redcap_melee_land_preselected"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["target_ref"] = target_ref
        continuation["_stage"] = "sacrifice_land"
        request = SemanticChoiceRequest(
            prompt=(
                f"{REDCAP_MELEE_NAME}: A nonred permanent is dealt 4 damage. "
                "Sacrifice a land you control."
            ),
            choice=ObjectChoice(
                field_name="sacrifice_land_ref",
                zones=("battlefield",),
                legal_refs=lands,
                minimum=1,
                maximum=min(1, len(lands)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": REDCAP_MELEE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "stage": "sacrifice_land",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        if target_ref:
            return self._prepare_for_target(
                host_or_query, effect, controller, source_ref, target_ref
            )

        targets = legal_redcap_melee_targets(host_or_query)
        if not targets:
            intent = RedcapMeleeIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref="",
                damage=REDCAP_MELEE_DAMAGE,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="redcap_melee_no_legal_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["_stage"] = "target"
        request = SemanticChoiceRequest(
            prompt=(
                f"{REDCAP_MELEE_NAME}: Choose target creature or planeswalker "
                "to deal 4 damage to."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=targets,
                minimum=1,
                maximum=min(1, len(targets)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": REDCAP_MELEE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "stage": "target",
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
        stage = str(effect.get("_stage") or "target")

        if stage == "sacrifice_land":
            target_ref = str(effect.get("target_ref") or "")
            land_ref = _extract_single_value(response, "sacrifice_land_ref")
            if land_ref not in request.choice.legal_refs:
                raise SemanticChoiceError(
                    f"Illegal land sacrifice choice for {REDCAP_MELEE_NAME}: {land_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    RedcapMeleeIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        sacrifice_land_ref=land_ref,
                        damage=REDCAP_MELEE_DAMAGE,
                    ),
                ),
            )

        target_ref = _extract_single_value(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal target choice for {REDCAP_MELEE_NAME}: {target_ref!r}"
            )
        _, target_card = _card_by_ref(host_or_query, target_ref)
        nonred = target_card is not None and is_nonred_permanent(host_or_query, target_card)
        lands = legal_controlled_lands(host_or_query, controller) if nonred else ()
        if nonred and lands:
            follow_up: dict[str, Any] = {
                "op": REDCAP_MELEE_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_ref": target_ref,
                "p2_b7_21_version": 1,
            }
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(FrozenMap(follow_up),),
            )
        return SemanticChoiceCompletion(
            intents=(
                RedcapMeleeIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    damage=REDCAP_MELEE_DAMAGE,
                ),
            ),
        )


P2_B7_21_CHOICE_HANDLERS = (
    PestilentHazeChoiceHandler(),
    RedcapMeleeChoiceHandler(),
)
