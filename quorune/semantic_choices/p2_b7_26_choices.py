"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-326``
(``p2-b7-26``).

1. ``SarkhansUnsealingPower4To6ChoiceHandler`` — Selects any target (player,
   creature, planeswalker, or battle) to take 4 damage from Sarkhan's Unsealing
   when its controller casts a creature spell with power 4, 5, or 6.
2. ``SarkhansUnsealingPower7PlusChoiceHandler`` — Auto-continues the
   non-targeting triggered ability that deals 4 damage to each opponent and
   each creature and planeswalker they control.
3. ``SettleTheScoreChoiceHandler`` — Exiles the targeted creature and, if the
   controller controls one or more planeswalkers, lets them choose one to put
   two loyalty counters on.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_26_runtime import (
    SARKHANS_UNSEALING_4_6_CAPABILITY,
    SARKHANS_UNSEALING_4_6_HANDLER_ID,
    SARKHANS_UNSEALING_4_6_OP,
    SARKHANS_UNSEALING_7_PLUS_CAPABILITY,
    SARKHANS_UNSEALING_7_PLUS_HANDLER_ID,
    SARKHANS_UNSEALING_7_PLUS_OP,
    SARKHANS_UNSEALING_DAMAGE,
    SARKHANS_UNSEALING_NAME,
    SETTLE_THE_SCORE_CAPABILITY,
    SETTLE_THE_SCORE_HANDLER_ID,
    SETTLE_THE_SCORE_LOYALTY_COUNTERS,
    SETTLE_THE_SCORE_NAME,
    SETTLE_THE_SCORE_OP,
    SarkhansUnsealingPower4To6DamageIntent,
    SarkhansUnsealingPower7PlusDamageIntent,
    SettleTheScoreResolveIntent,
    _legal_any_targets,
    _legal_controlled_planeswalker_refs,
    _resolve_target_creature_ref,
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


def _extract_single_string(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 1 and isinstance(response[0], str):
            return response[0]
        if len(response) == 0:
            return ""
        raise SemanticChoiceError(
            f"Expected single string for '{field_name}', got {response!r}"
        )
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice", "target"):
            if key in response:
                return _extract_single_string(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected string response for '{field_name}', got {type(response).__name__}"
    )


class SarkhansUnsealingPower4To6ChoiceHandler:
    handler_id: str = SARKHANS_UNSEALING_4_6_HANDLER_ID
    operation: str = SARKHANS_UNSEALING_4_6_OP
    capability: str = SARKHANS_UNSEALING_4_6_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.4", "CR 120.3", "CR 601.2", "CR 603.2", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (SARKHANS_UNSEALING_4_6_CAPABILITY,)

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

        legal_targets = _legal_any_targets(host_or_query)
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target"),
                continuation_effect=FrozenMap(cont),
            )
        request = SemanticChoiceRequest(
            prompt=f"{SARKHANS_UNSEALING_NAME}: choose any target to be dealt 4 damage.",
            choice=ScalarChoice(
                field_name="target",
                legal_values=legal_targets,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SARKHANS_UNSEALING_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "damage": SARKHANS_UNSEALING_DAMAGE,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        if request is None:
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(),
            )
        legal_targets = tuple(request.choice.legal_values)
        selected = _extract_single_string(response, "target")
        if selected not in legal_targets:
            raise SemanticChoiceError(
                f"Illegal target for {SARKHANS_UNSEALING_NAME}: {selected!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                SarkhansUnsealingPower4To6DamageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    target=selected,
                    damage=SARKHANS_UNSEALING_DAMAGE,
                ),
            ),
            prepend_effects=(),
        )


class SarkhansUnsealingPower7PlusChoiceHandler:
    handler_id: str = SARKHANS_UNSEALING_7_PLUS_HANDLER_ID
    operation: str = SARKHANS_UNSEALING_7_PLUS_OP
    capability: str = SARKHANS_UNSEALING_7_PLUS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3", "CR 601.2", "CR 603.2", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (SARKHANS_UNSEALING_7_PLUS_CAPABILITY,)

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
            auto_continue=AutoContinue(reason="non_targeting_damage_auto_resolve"),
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
                SarkhansUnsealingPower7PlusDamageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    damage=SARKHANS_UNSEALING_DAMAGE,
                ),
            ),
            prepend_effects=(),
        )


class SettleTheScoreChoiceHandler:
    handler_id: str = SETTLE_THE_SCORE_HANDLER_ID
    operation: str = SETTLE_THE_SCORE_OP
    capability: str = SETTLE_THE_SCORE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 406.1", "CR 608.2", "CR 701.10")
    capability_dependencies: tuple[str, ...] = (SETTLE_THE_SCORE_CAPABILITY,)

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
        target_creature_ref = _resolve_target_creature_ref(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        if target_creature_ref:
            cont["target_creature_ref"] = target_creature_ref

        pw_refs = _legal_controlled_planeswalker_refs(host_or_query, controller)
        if not pw_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_planeswalker_to_bolster"),
                continuation_effect=FrozenMap(cont),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{SETTLE_THE_SCORE_NAME}: choose a planeswalker you control "
                "to put two loyalty counters on."
            ),
            choice=ObjectChoice(
                field_name="planeswalker_ref",
                zones=("battlefield",),
                legal_refs=pw_refs,
                minimum=1,
                maximum=min(1, len(pw_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": SETTLE_THE_SCORE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_creature_ref": target_creature_ref,
                    "loyalty_counters": SETTLE_THE_SCORE_LOYALTY_COUNTERS,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        target_creature_ref = _resolve_target_creature_ref(effect, item)
        if request is None:
            return SemanticChoiceCompletion(
                intents=(
                    SettleTheScoreResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        target_creature_ref=target_creature_ref,
                        planeswalker_ref="",
                        loyalty_counters=SETTLE_THE_SCORE_LOYALTY_COUNTERS,
                    ),
                ),
                prepend_effects=(),
            )
        legal_refs = tuple(request.choice.legal_refs)
        selected_pw = _extract_single_string(response, "planeswalker_ref")
        if selected_pw not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal planeswalker ref for {SETTLE_THE_SCORE_NAME}: {selected_pw!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                SettleTheScoreResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    target_creature_ref=target_creature_ref,
                    planeswalker_ref=selected_pw,
                    loyalty_counters=SETTLE_THE_SCORE_LOYALTY_COUNTERS,
                ),
            ),
            prepend_effects=(),
        )


P2_B7_26_CHOICE_HANDLERS: tuple[Any, ...] = (
    SarkhansUnsealingPower4To6ChoiceHandler(),
    SarkhansUnsealingPower7PlusChoiceHandler(),
    SettleTheScoreChoiceHandler(),
)
