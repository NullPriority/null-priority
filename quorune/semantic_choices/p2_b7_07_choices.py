"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-307``
(``p2-b7-07``).

1. ``BruenorEquipmentBonusChoiceHandler`` — Auto-continues Bruenor
   Battlehammer's static ability granting +2/+0 per attached Equipment to each
   creature its controller controls.
2. ``BruenorFreeEquipChoiceHandler`` — Offers paying {0} rather than the equip
   cost for the first equip ability its controller activates each turn.
3. ``ChooseYourWeaponChoiceHandler`` — Modal choice between Two-Weapon Fighting
   (double target creature's P/T until EOT) and Archery (deal 5 damage to
   target creature with flying).
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_07_runtime import (
    BRUENOR_BONUS_CAPABILITY,
    BRUENOR_BONUS_HANDLER_ID,
    BRUENOR_BONUS_OP,
    BRUENOR_EQUIP_CAPABILITY,
    BRUENOR_EQUIP_HANDLER_ID,
    BRUENOR_EQUIP_OP,
    BRUENOR_NAME,
    CHOOSE_YOUR_WEAPON_CAPABILITY,
    CHOOSE_YOUR_WEAPON_HANDLER_ID,
    CHOOSE_YOUR_WEAPON_MODE_ARCHERY,
    CHOOSE_YOUR_WEAPON_MODE_DOUBLE,
    CHOOSE_YOUR_WEAPON_NAME,
    CHOOSE_YOUR_WEAPON_OP,
    BruenorEquipmentBonusIntent,
    BruenorFreeEquipIntent,
    ChooseYourWeaponResolveIntent,
    _legal_choose_your_weapon_modes,
    _legal_creature_target_refs,
    _legal_flying_creature_target_refs,
    bruenor_first_equip_used_this_turn,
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


def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "mode"):
            val = response.get(key)
            if isinstance(val, str):
                return val
    raise SemanticChoiceError(
        f"Expected string response for '{field_name}', got {type(response).__name__}"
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


class BruenorEquipmentBonusChoiceHandler:
    handler_id: str = BRUENOR_BONUS_HANDLER_ID
    operation: str = BRUENOR_BONUS_OP
    capability: str = BRUENOR_BONUS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 301.5", "CR 604.1", "CR 613.4")
    capability_dependencies: tuple[str, ...] = (BRUENOR_BONUS_CAPABILITY,)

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
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="static_equipment_bonus_evaluated"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                BruenorEquipmentBonusIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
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
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        return SemanticChoiceCompletion(
            intents=(
                BruenorEquipmentBonusIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                ),
            ),
        )


class BruenorFreeEquipChoiceHandler:
    handler_id: str = BRUENOR_EQUIP_HANDLER_ID
    operation: str = BRUENOR_EQUIP_OP
    capability: str = BRUENOR_EQUIP_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.9", "CR 602.2", "CR 702.6")
    capability_dependencies: tuple[str, ...] = (BRUENOR_EQUIP_CAPABILITY,)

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
        if bruenor_first_equip_used_this_turn(host_or_query, controller):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="first_equip_already_used_this_turn"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BruenorFreeEquipIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        use_free_equip=False,
                    ),
                ),
            )
        request = SemanticChoiceRequest(
            prompt=f"{BRUENOR_NAME}: pay {{0}} instead of the equip cost for this first equip ability?",
            choice=ScalarChoice(
                field_name="choice",
                legal_values=("use_free_equip", "pay_normal_cost"),
            ),
            public_context=FrozenMap({
                "card_name": BRUENOR_NAME,
                "capability": self.capability,
                "controller": controller,
                "source_ref": source_ref,
            }),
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
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        choice = _extract_scalar(response, "choice")
        if choice not in ("use_free_equip", "pay_normal_cost"):
            raise SemanticChoiceError(f"Illegal choice for {BRUENOR_NAME}: {choice!r}")
        return SemanticChoiceCompletion(
            intents=(
                BruenorFreeEquipIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    use_free_equip=(choice == "use_free_equip"),
                ),
            ),
        )


class ChooseYourWeaponChoiceHandler:
    handler_id: str = CHOOSE_YOUR_WEAPON_HANDLER_ID
    operation: str = CHOOSE_YOUR_WEAPON_OP
    capability: str = CHOOSE_YOUR_WEAPON_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1",
        "CR 120.3",
        "CR 608.2",
        "CR 700.2",
        "CR 701.9",
    )
    capability_dependencies: tuple[str, ...] = (CHOOSE_YOUR_WEAPON_CAPABILITY,)

    def _targets_for_mode(self, host_or_query: Any, mode: str) -> tuple[str, ...]:
        if mode == CHOOSE_YOUR_WEAPON_MODE_DOUBLE:
            return _legal_creature_target_refs(host_or_query)
        if mode == CHOOSE_YOUR_WEAPON_MODE_ARCHERY:
            return _legal_flying_creature_target_refs(host_or_query)
        return ()

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        selected_mode = effect.get("selected_mode")
        if isinstance(selected_mode, str) and selected_mode:
            legal_refs = self._targets_for_mode(host_or_query, selected_mode)
            if not legal_refs:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_legal_target_for_mode"),
                    continuation_effect=FrozenMap({}),
                )
            prompt = (
                f"{CHOOSE_YOUR_WEAPON_NAME} (Two-Weapon Fighting): choose target creature."
                if selected_mode == CHOOSE_YOUR_WEAPON_MODE_DOUBLE
                else f"{CHOOSE_YOUR_WEAPON_NAME} (Archery): choose target creature with flying."
            )
            request = SemanticChoiceRequest(
                prompt=prompt,
                choice=ObjectChoice(
                    field_name="target_ref",
                    zones=("battlefield",),
                    legal_refs=legal_refs,
                    minimum=1,
                    maximum=min(1, len(legal_refs)),
                ),
                public_context=FrozenMap({
                    "card_name": CHOOSE_YOUR_WEAPON_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "selected_mode": selected_mode,
                }),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(dict(effect)),
            )

        legal_modes = _legal_choose_your_weapon_modes(host_or_query)
        if not legal_modes:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_mode_or_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{CHOOSE_YOUR_WEAPON_NAME}: choose one mode.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=legal_modes,
            ),
            public_context=FrozenMap({
                "card_name": CHOOSE_YOUR_WEAPON_NAME,
                "capability": self.capability,
                "controller": controller,
                "source_ref": source_ref,
                "legal_modes": list(legal_modes),
            }),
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
        selected_mode = effect.get("selected_mode")
        if isinstance(selected_mode, str) and selected_mode:
            target_ref = _extract_single_ref(response, "target_ref")
            legal_refs = request.choice.legal_refs
            if target_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal target for {CHOOSE_YOUR_WEAPON_NAME} ({selected_mode}): {target_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    ChooseYourWeaponResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        mode=selected_mode,
                        target_ref=target_ref,
                    ),
                ),
            )

        mode = _extract_scalar(response, "mode")
        legal_modes = request.choice.legal_values
        if mode not in legal_modes:
            raise SemanticChoiceError(
                f"Illegal mode for {CHOOSE_YOUR_WEAPON_NAME}: {mode!r}"
            )
        if isinstance(response, Mapping) and "target_ref" in response:
            target_ref = _extract_single_ref(response, "target_ref")
            legal_refs = self._targets_for_mode(host_or_query, mode)
            if target_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal target for {CHOOSE_YOUR_WEAPON_NAME} ({mode}): {target_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    ChooseYourWeaponResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        mode=mode,
                        target_ref=target_ref,
                    ),
                ),
            )
        next_effect = dict(effect)
        next_effect["selected_mode"] = mode
        return SemanticChoiceCompletion(
            prepend_effects=(FrozenMap(next_effect),),
        )


P2_B7_07_CHOICE_HANDLERS = (
    BruenorEquipmentBonusChoiceHandler(),
    BruenorFreeEquipChoiceHandler(),
    ChooseYourWeaponChoiceHandler(),
)
