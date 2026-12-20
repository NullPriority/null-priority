"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-340``
(``p2-b7-40``).

1. ``InvokeTheFiremindChoiceHandler`` — Modal sorcery:
   - Mode ``draw_x``: Draw X cards.
   - Mode ``deal_x_damage``: Deal X damage to any target.
2. ``SavraBlackSacrificeChoiceHandler`` — Triggered ability:
   - Whenever you sacrifice a black creature, you may pay 2 life. If you do,
     each other player sacrifices a creature of their choice.
3. ``SavraGreenSacrificeChoiceHandler`` — Triggered ability:
   - Whenever you sacrifice a green creature, you may gain 2 life.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_40_runtime import (
    INVOKE_THE_FIREMIND_CAPABILITY,
    INVOKE_THE_FIREMIND_HANDLER_ID,
    INVOKE_THE_FIREMIND_MODE_DAMAGE,
    INVOKE_THE_FIREMIND_MODE_DRAW,
    INVOKE_THE_FIREMIND_NAME,
    INVOKE_THE_FIREMIND_OP,
    SAVRA_BLACK_CAPABILITY,
    SAVRA_BLACK_HANDLER_ID,
    SAVRA_BLACK_LIFE_COST,
    SAVRA_BLACK_OP,
    SAVRA_GREEN_CAPABILITY,
    SAVRA_GREEN_HANDLER_ID,
    SAVRA_GREEN_LIFE_GAIN,
    SAVRA_GREEN_OP,
    SAVRA_NAME,
    InvokeTheFiremindDamageIntent,
    InvokeTheFiremindDrawIntent,
    SavraBlackSacrificeIntent,
    SavraGreenSacrificeIntent,
    _card_has_color,
    _extract_sacrificed_card_info,
    _legal_any_targets,
    _normalize_opponent_choices,
    _resolve_invoke_mode,
    _resolve_state,
    _resolve_target_ref,
    _resolve_x_value,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_mode(response: Any) -> str:
    if isinstance(response, str):
        norm = response.strip().lower()
        if norm in (INVOKE_THE_FIREMIND_MODE_DRAW, "draw", "0", "mode_0"):
            return INVOKE_THE_FIREMIND_MODE_DRAW
        if norm in (INVOKE_THE_FIREMIND_MODE_DAMAGE, "damage", "deal_damage", "1", "mode_1"):
            return INVOKE_THE_FIREMIND_MODE_DAMAGE
    if isinstance(response, Mapping):
        for key in ("mode", "value", "choice", "selected"):
            if key in response:
                return _extract_mode(response.get(key))
    raise SemanticChoiceError(
        f"Expected mode '{INVOKE_THE_FIREMIND_MODE_DRAW}' or "
        f"'{INVOKE_THE_FIREMIND_MODE_DAMAGE}', got {response!r}"
    )


def _extract_string(response: Any, field_name: str) -> str:
    if isinstance(response, str) and response.strip():
        return response.strip()
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "selected", "ref"):
            if key in response:
                val = response.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
    raise SemanticChoiceError(
        f"Expected nonempty string for '{field_name}', got {response!r}"
    )


def _extract_yes_no(response: Any, field_name: str, *, true_token: str) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, str):
        norm = response.strip().lower()
        if norm in (true_token, "yes", "true", "1", "pay", "gain"):
            return True
        if norm in ("decline", "no", "false", "0"):
            return False
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "selected"):
            if key in response:
                return _extract_yes_no(response.get(key), field_name, true_token=true_token)
    raise SemanticChoiceError(
        f"Expected '{true_token}'/'decline' choice for '{field_name}', got {response!r}"
    )


class InvokeTheFiremindChoiceHandler:
    handler_id: str = INVOKE_THE_FIREMIND_HANDLER_ID
    operation: str = INVOKE_THE_FIREMIND_OP
    capability: str = INVOKE_THE_FIREMIND_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3a",
        "CR 120.3",
        "CR 121.1",
        "CR 608.2",
        "CR 700.2",
    )
    capability_dependencies: tuple[str, ...] = (INVOKE_THE_FIREMIND_CAPABILITY,)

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
        x_value = _resolve_x_value(effect, item)
        mode = _resolve_invoke_mode(effect, item)
        target_ref = _resolve_target_ref(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["x_value"] = x_value
        if target_ref:
            cont["target_ref"] = target_ref

        if mode is None:
            request = SemanticChoiceRequest(
                prompt=f"{INVOKE_THE_FIREMIND_NAME}: choose one mode (X={x_value}).",
                choice=ScalarChoice(
                    field_name="mode",
                    legal_values=(INVOKE_THE_FIREMIND_MODE_DRAW, INVOKE_THE_FIREMIND_MODE_DAMAGE),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": INVOKE_THE_FIREMIND_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "x_value": x_value,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(cont),
            )

        cont["mode"] = mode
        if mode == INVOKE_THE_FIREMIND_MODE_DRAW:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="resolve_invoke_the_firemind_draw"),
                continuation_effect=FrozenMap(cont),
            )

        if target_ref:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="resolve_invoke_the_firemind_damage"),
                continuation_effect=FrozenMap(cont),
            )

        legal_targets = _legal_any_targets(host_or_query)
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap(cont),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{INVOKE_THE_FIREMIND_NAME}: choose any target to deal "
                f"{x_value} damage to."
            ),
            choice=ScalarChoice(
                field_name="target_ref",
                legal_values=legal_targets,
            ),
            public_context=FrozenMap(
                {
                    "card_name": INVOKE_THE_FIREMIND_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "mode": mode,
                    "x_value": x_value,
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
        x_value = _resolve_x_value(effect, item)
        mode = _resolve_invoke_mode(effect, item)

        if mode is None:
            mode = _extract_mode(response)
            if mode == INVOKE_THE_FIREMIND_MODE_DAMAGE and not _resolve_target_ref(effect, item):
                cont = dict(effect)
                cont["controller"] = controller
                cont["source_ref"] = source_ref
                if source_object_id:
                    cont["source_object_id"] = source_object_id
                cont["x_value"] = x_value
                cont["mode"] = mode
                return SemanticChoiceCompletion(intents=(), prepend_effects=(FrozenMap(cont),))

        if mode == INVOKE_THE_FIREMIND_MODE_DRAW:
            intent_draw = InvokeTheFiremindDrawIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                x_value=x_value,
            )
            return SemanticChoiceCompletion(intents=(intent_draw,))

        target_ref = _resolve_target_ref(effect, item)
        if not target_ref and response is not None:
            target_ref = _extract_string(response, "target_ref")
        intent_dmg = InvokeTheFiremindDamageIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            x_value=x_value,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent_dmg,))


class SavraBlackSacrificeChoiceHandler:
    handler_id: str = SAVRA_BLACK_HANDLER_ID
    operation: str = SAVRA_BLACK_OP
    capability: str = SAVRA_BLACK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 119.4",
        "CR 603.10a",
        "CR 608.2",
        "CR 701.17a",
    )
    capability_dependencies: tuple[str, ...] = (SAVRA_BLACK_CAPABILITY,)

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
        sac_card, sac_ref, fallback_colors = _extract_sacrificed_card_info(host_or_query, effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        if sac_ref:
            cont["sacrificed_ref"] = sac_ref
        if fallback_colors:
            cont["sacrificed_colors"] = fallback_colors

        if not _card_has_color(host_or_query, sac_card, "B", fallback_colors=fallback_colors):
            cont["not_black"] = True
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="sacrificed_creature_not_black"),
                continuation_effect=FrozenMap(cont),
            )

        state = _resolve_state(host_or_query)
        pstate = (getattr(state, "players", None) or {}).get(controller)
        current_life = int(getattr(pstate, "life", 0)) if pstate is not None else 0
        if current_life < SAVRA_BLACK_LIFE_COST:
            cont["insufficient_life"] = True
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="insufficient_life_to_pay"),
                continuation_effect=FrozenMap(cont),
            )

        if "pay_life" in effect:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="pay_life_preset"),
                continuation_effect=FrozenMap(cont),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{SAVRA_NAME}: you sacrificed a black creature. You may pay "
                f"{SAVRA_BLACK_LIFE_COST} life so each other player sacrifices a creature."
            ),
            choice=ScalarChoice(
                field_name="pay_life",
                legal_values=("pay", "decline"),
            ),
            public_context=FrozenMap(
                {
                    "card_name": SAVRA_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "sacrificed_ref": sac_ref,
                    "life_cost": SAVRA_BLACK_LIFE_COST,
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
        sac_ref = str(effect.get("sacrificed_ref") or "")

        if effect.get("not_black") or effect.get("insufficient_life"):
            pay_life = False
        elif response is None:
            pay_life = bool(effect.get("pay_life", False))
        else:
            pay_life = _extract_yes_no(response, "pay_life", true_token="pay")

        raw_opp_choices = None
        if isinstance(response, Mapping):
            raw_opp_choices = response.get("opponent_choices") or response.get("opponent_sacrifice_refs")
        if raw_opp_choices is None:
            raw_opp_choices = effect.get("opponent_choices") or effect.get("opponent_sacrifice_refs")
        opponent_choices = _normalize_opponent_choices(raw_opp_choices)

        intent = SavraBlackSacrificeIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            sacrificed_ref=sac_ref,
            pay_life=pay_life,
            opponent_choices=opponent_choices,
        )
        return SemanticChoiceCompletion(intents=(intent,))


class SavraGreenSacrificeChoiceHandler:
    handler_id: str = SAVRA_GREEN_HANDLER_ID
    operation: str = SAVRA_GREEN_OP
    capability: str = SAVRA_GREEN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 119.1",
        "CR 603.10a",
        "CR 608.2",
    )
    capability_dependencies: tuple[str, ...] = (SAVRA_GREEN_CAPABILITY,)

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
        sac_card, sac_ref, fallback_colors = _extract_sacrificed_card_info(host_or_query, effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        if sac_ref:
            cont["sacrificed_ref"] = sac_ref
        if fallback_colors:
            cont["sacrificed_colors"] = fallback_colors

        if not _card_has_color(host_or_query, sac_card, "G", fallback_colors=fallback_colors):
            cont["not_green"] = True
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="sacrificed_creature_not_green"),
                continuation_effect=FrozenMap(cont),
            )

        if "gain_life" in effect:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="gain_life_preset"),
                continuation_effect=FrozenMap(cont),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{SAVRA_NAME}: you sacrificed a green creature. You may gain "
                f"{SAVRA_GREEN_LIFE_GAIN} life."
            ),
            choice=ScalarChoice(
                field_name="gain_life",
                legal_values=("gain", "decline"),
            ),
            public_context=FrozenMap(
                {
                    "card_name": SAVRA_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "sacrificed_ref": sac_ref,
                    "life_gain": SAVRA_GREEN_LIFE_GAIN,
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
        sac_ref = str(effect.get("sacrificed_ref") or "")

        if effect.get("not_green"):
            gain_life = False
        elif response is None:
            gain_life = bool(effect.get("gain_life", False))
        else:
            gain_life = _extract_yes_no(response, "gain_life", true_token="gain")

        intent = SavraGreenSacrificeIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            sacrificed_ref=sac_ref,
            gain_life=gain_life,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B7_40_CHOICE_HANDLERS: tuple[Any, ...] = (
    InvokeTheFiremindChoiceHandler(),
    SavraBlackSacrificeChoiceHandler(),
    SavraGreenSacrificeChoiceHandler(),
)
