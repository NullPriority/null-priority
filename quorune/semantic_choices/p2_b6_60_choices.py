"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-300``
(``p2-b6-60``).

1. ``ScrapWelderChoiceHandler`` / ``ScrapWelderTargetChoiceHandler`` —
   Sacrifices an artifact with mana value X and returns target artifact card
   with mana value strictly less than X from the graveyard to the battlefield,
   granting it haste until end of turn.
2. ``SoulTransferModeChoiceHandler`` / ``SoulTransferExileTargetHandler`` /
   ``SoulTransferReturnTargetHandler`` — Modal spell choosing exile target
   creature or planeswalker, return target creature or planeswalker card from
   your graveyard to your hand, or both if you control an artifact and an
   enchantment.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_60_runtime import (
    SCRAP_WELDER_CAPABILITY,
    SCRAP_WELDER_HANDLER_ID,
    SCRAP_WELDER_OP,
    SCRAP_WELDER_TARGET_HANDLER_ID,
    SCRAP_WELDER_TARGET_OP,
    SOUL_TRANSFER_CAPABILITY,
    SOUL_TRANSFER_EXILE_TARGET_HANDLER_ID,
    SOUL_TRANSFER_EXILE_TARGET_OP,
    SOUL_TRANSFER_HANDLER_ID,
    SOUL_TRANSFER_MODE_BOTH,
    SOUL_TRANSFER_MODE_EXILE,
    SOUL_TRANSFER_MODE_RETURN,
    SOUL_TRANSFER_OP,
    SOUL_TRANSFER_RETURN_TARGET_HANDLER_ID,
    SOUL_TRANSFER_RETURN_TARGET_OP,
    ScrapWelderSacrificeAndReturnIntent,
    SoulTransferIntent,
    _card_by_object_id,
    _card_by_ref,
    _card_mana_value,
    controls_artifact_and_enchantment,
    legal_scrap_welder_sacrifice_refs,
    legal_scrap_welder_target_refs,
    legal_soul_transfer_exile_refs,
    legal_soul_transfer_return_refs,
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
        for key in (field_name, "value", "choice", "mode", "selected"):
            val = response.get(key)
            if isinstance(val, str):
                return val
    raise SemanticChoiceError(
        f"Expected scalar string response for '{field_name}', got {type(response).__name__}"
    )


def _extract_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_ref", "ref", "value", "choice"):
            val = response.get(key)
            if isinstance(val, str):
                return val
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0]
    raise SemanticChoiceError(
        f"Expected single object ref response for '{field_name}', got {type(response).__name__}"
    )


# ---------------------------------------------------------------------------
# Scrap Welder
# ---------------------------------------------------------------------------

class ScrapWelderChoiceHandler:
    handler_id: str = SCRAP_WELDER_HANDLER_ID
    operation: str = SCRAP_WELDER_OP
    capability: str = SCRAP_WELDER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 202.3", "CR 400.7", "CR 602.2", "CR 608.2", "CR 701.17", "CR 702.10")
    capability_dependencies: tuple[str, ...] = (SCRAP_WELDER_CAPABILITY,)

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
        legal_refs = legal_scrap_welder_sacrifice_refs(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_sacrifice_and_target_pair"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )
        request = SemanticChoiceRequest(
            prompt="Scrap Welder: Choose an artifact with mana value X to sacrifice.",
            choice=ObjectChoice(
                field_name="sacrifice_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "operation": SCRAP_WELDER_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": SCRAP_WELDER_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                }
            ),
            preparation_intents=(),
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
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        stack_ref = str(getattr(item, "ref", "") or "")
        legal_sac_refs = legal_scrap_welder_sacrifice_refs(host_or_query, controller)
        sac_ref = _extract_ref(response, "sacrifice_ref")
        if sac_ref not in legal_sac_refs:
            raise SemanticChoiceError(
                f"Illegal Scrap Welder sacrifice ref {sac_ref!r}; legal={legal_sac_refs}"
            )
        sac_card = _card_by_ref(host_or_query, sac_ref)
        if sac_card is None:
            raise SemanticChoiceError(f"Sacrifice artifact {sac_ref!r} not found")
        sac_mv = _card_mana_value(host_or_query, sac_card)
        legal_tgt_refs = legal_scrap_welder_target_refs(host_or_query, controller, sac_mv)
        if not legal_tgt_refs:
            raise SemanticChoiceError(
                f"No legal artifact targets with mana value less than {sac_mv} in {controller!r}'s graveyard"
            )

        if isinstance(response, Mapping) and "target_ref" in response:
            tgt_ref = _extract_ref(response["target_ref"], "target_ref")
            if tgt_ref not in legal_tgt_refs:
                raise SemanticChoiceError(
                    f"Illegal Scrap Welder target ref {tgt_ref!r}; legal={legal_tgt_refs}"
                )
            tgt_card = _card_by_ref(host_or_query, tgt_ref)
            if tgt_card is None:
                raise SemanticChoiceError(f"Target artifact {tgt_ref!r} not found")
            return SemanticChoiceCompletion(
                intents=(
                    ScrapWelderSacrificeAndReturnIntent(
                        actor=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        sacrifice_object_id=sac_card.object_id,
                        sacrifice_ref=sac_ref,
                        sacrificed_mana_value=sac_mv,
                        target_object_id=tgt_card.object_id,
                        target_ref=tgt_ref,
                        stack_ref=stack_ref,
                    ),
                ),
                prepend_effects=(),
            )

        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                FrozenMap(
                    {
                        "op": SCRAP_WELDER_TARGET_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "source_object_id": source_object_id,
                        "sacrifice_object_id": sac_card.object_id,
                        "sacrifice_ref": sac_ref,
                        "sacrificed_mana_value": sac_mv,
                    }
                ),
            ),
        )


class ScrapWelderTargetChoiceHandler:
    handler_id: str = SCRAP_WELDER_TARGET_HANDLER_ID
    operation: str = SCRAP_WELDER_TARGET_OP
    capability: str = SCRAP_WELDER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 202.3", "CR 400.7", "CR 608.2", "CR 702.10")
    capability_dependencies: tuple[str, ...] = (SCRAP_WELDER_CAPABILITY,)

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
        sac_oid = str(effect.get("sacrifice_object_id") or "")
        sac_ref = str(effect.get("sacrifice_ref") or "")
        sac_mv = int(effect.get("sacrificed_mana_value") or 0)
        legal_refs = legal_scrap_welder_target_refs(host_or_query, controller, sac_mv)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_graveyard_artifact_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )
        request = SemanticChoiceRequest(
            prompt=f"Scrap Welder: Choose target artifact card with mana value less than {sac_mv} in your graveyard.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "operation": SCRAP_WELDER_TARGET_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "sacrifice_ref": sac_ref,
                    "sacrificed_mana_value": sac_mv,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": SCRAP_WELDER_TARGET_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "sacrifice_object_id": sac_oid,
                    "sacrifice_ref": sac_ref,
                    "sacrificed_mana_value": sac_mv,
                }
            ),
            preparation_intents=(),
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
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        stack_ref = str(getattr(item, "ref", "") or "")
        sac_oid = str(effect.get("sacrifice_object_id") or "")
        sac_ref = str(effect.get("sacrifice_ref") or "")
        sac_mv = int(effect.get("sacrificed_mana_value") or 0)
        legal_refs = legal_scrap_welder_target_refs(host_or_query, controller, sac_mv)
        tgt_ref = _extract_ref(response, "target_ref")
        if tgt_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal Scrap Welder target ref {tgt_ref!r}; legal={legal_refs}"
            )
        tgt_card = _card_by_ref(host_or_query, tgt_ref)
        if tgt_card is None:
            raise SemanticChoiceError(f"Target artifact {tgt_ref!r} not found")
        return SemanticChoiceCompletion(
            intents=(
                ScrapWelderSacrificeAndReturnIntent(
                    actor=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    sacrifice_object_id=sac_oid,
                    sacrifice_ref=sac_ref,
                    sacrificed_mana_value=sac_mv,
                    target_object_id=tgt_card.object_id,
                    target_ref=tgt_ref,
                    stack_ref=stack_ref,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# Soul Transfer
# ---------------------------------------------------------------------------

def _soul_transfer_legal_modes(
    host_or_query: Any,
    controller: str,
    effect: Mapping[str, Any],
) -> tuple[bool, tuple[str, ...]]:
    raw_unlock = effect.get("both_modes_unlocked")
    if isinstance(raw_unlock, bool):
        unlocked_both = raw_unlock
    else:
        unlocked_both = controls_artifact_and_enchantment(host_or_query, controller)
    exile_refs = legal_soul_transfer_exile_refs(host_or_query)
    return_refs = legal_soul_transfer_return_refs(host_or_query, controller)
    modes: list[str] = []
    if exile_refs:
        modes.append(SOUL_TRANSFER_MODE_EXILE)
    if return_refs:
        modes.append(SOUL_TRANSFER_MODE_RETURN)
    if unlocked_both and exile_refs and return_refs:
        modes.append(SOUL_TRANSFER_MODE_BOTH)
    return unlocked_both, tuple(modes)


class SoulTransferModeChoiceHandler:
    handler_id: str = SOUL_TRANSFER_HANDLER_ID
    operation: str = SOUL_TRANSFER_OP
    capability: str = SOUL_TRANSFER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2", "CR 700.2")
    capability_dependencies: tuple[str, ...] = (SOUL_TRANSFER_CAPABILITY,)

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
        unlocked_both, legal_modes = _soul_transfer_legal_modes(
            host_or_query, controller, effect
        )
        if not legal_modes:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_modes"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )
        request = SemanticChoiceRequest(
            prompt="Soul Transfer: Choose a mode.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=legal_modes,
            ),
            public_context=FrozenMap(
                {
                    "operation": SOUL_TRANSFER_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "both_modes_unlocked": unlocked_both,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": SOUL_TRANSFER_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "both_modes_unlocked": unlocked_both,
                }
            ),
            preparation_intents=(),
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
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        stack_ref = str(getattr(item, "ref", "") or "")
        unlocked_both, legal_modes = _soul_transfer_legal_modes(
            host_or_query, controller, effect
        )
        mode = _extract_scalar(response, "mode")
        if mode not in legal_modes:
            raise SemanticChoiceError(
                f"Illegal Soul Transfer mode {mode!r}; legal={legal_modes}"
            )

        if mode == SOUL_TRANSFER_MODE_EXILE:
            if isinstance(response, Mapping) and "exile_target_ref" in response:
                ex_ref = _extract_ref(response["exile_target_ref"], "exile_target_ref")
                legal_ex = legal_soul_transfer_exile_refs(host_or_query)
                if ex_ref not in legal_ex:
                    raise SemanticChoiceError(f"Illegal exile target {ex_ref!r}; legal={legal_ex}")
                ex_card = _card_by_ref(host_or_query, ex_ref)
                return SemanticChoiceCompletion(
                    intents=(
                        SoulTransferIntent(
                            actor=controller,
                            source_ref=source_ref,
                            source_object_id=source_object_id,
                            modes=(SOUL_TRANSFER_MODE_EXILE,),
                            exile_target_object_id=ex_card.object_id if ex_card else "",
                            exile_target_ref=ex_ref,
                            unlocked_both=unlocked_both,
                            stack_ref=stack_ref,
                        ),
                    ),
                    prepend_effects=(),
                )
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": SOUL_TRANSFER_EXILE_TARGET_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "source_object_id": source_object_id,
                            "mode": mode,
                            "unlocked_both": unlocked_both,
                        }
                    ),
                ),
            )

        if mode == SOUL_TRANSFER_MODE_RETURN:
            if isinstance(response, Mapping) and "return_target_ref" in response:
                ret_ref = _extract_ref(response["return_target_ref"], "return_target_ref")
                legal_ret = legal_soul_transfer_return_refs(host_or_query, controller)
                if ret_ref not in legal_ret:
                    raise SemanticChoiceError(f"Illegal return target {ret_ref!r}; legal={legal_ret}")
                ret_card = _card_by_ref(host_or_query, ret_ref)
                return SemanticChoiceCompletion(
                    intents=(
                        SoulTransferIntent(
                            actor=controller,
                            source_ref=source_ref,
                            source_object_id=source_object_id,
                            modes=(SOUL_TRANSFER_MODE_RETURN,),
                            return_target_object_id=ret_card.object_id if ret_card else "",
                            return_target_ref=ret_ref,
                            unlocked_both=unlocked_both,
                            stack_ref=stack_ref,
                        ),
                    ),
                    prepend_effects=(),
                )
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": SOUL_TRANSFER_RETURN_TARGET_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "source_object_id": source_object_id,
                            "mode": mode,
                            "unlocked_both": unlocked_both,
                        }
                    ),
                ),
            )

        # mode == "both"
        if (
            isinstance(response, Mapping)
            and "exile_target_ref" in response
            and "return_target_ref" in response
        ):
            ex_ref = _extract_ref(response["exile_target_ref"], "exile_target_ref")
            ret_ref = _extract_ref(response["return_target_ref"], "return_target_ref")
            legal_ex = legal_soul_transfer_exile_refs(host_or_query)
            legal_ret = legal_soul_transfer_return_refs(host_or_query, controller)
            if ex_ref not in legal_ex:
                raise SemanticChoiceError(f"Illegal exile target {ex_ref!r}; legal={legal_ex}")
            if ret_ref not in legal_ret:
                raise SemanticChoiceError(f"Illegal return target {ret_ref!r}; legal={legal_ret}")
            ex_card = _card_by_ref(host_or_query, ex_ref)
            ret_card = _card_by_ref(host_or_query, ret_ref)
            return SemanticChoiceCompletion(
                intents=(
                    SoulTransferIntent(
                        actor=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        modes=(SOUL_TRANSFER_MODE_EXILE, SOUL_TRANSFER_MODE_RETURN),
                        exile_target_object_id=ex_card.object_id if ex_card else "",
                        exile_target_ref=ex_ref,
                        return_target_object_id=ret_card.object_id if ret_card else "",
                        return_target_ref=ret_ref,
                        unlocked_both=unlocked_both,
                        stack_ref=stack_ref,
                    ),
                ),
                prepend_effects=(),
            )
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                FrozenMap(
                    {
                        "op": SOUL_TRANSFER_EXILE_TARGET_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "source_object_id": source_object_id,
                        "mode": SOUL_TRANSFER_MODE_BOTH,
                        "unlocked_both": unlocked_both,
                    }
                ),
            ),
        )


class SoulTransferExileTargetHandler:
    handler_id: str = SOUL_TRANSFER_EXILE_TARGET_HANDLER_ID
    operation: str = SOUL_TRANSFER_EXILE_TARGET_OP
    capability: str = SOUL_TRANSFER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2", "CR 700.2")
    capability_dependencies: tuple[str, ...] = (SOUL_TRANSFER_CAPABILITY,)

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
        mode = str(effect.get("mode") or SOUL_TRANSFER_MODE_EXILE)
        unlocked_both = bool(effect.get("unlocked_both", False))
        legal_refs = legal_soul_transfer_exile_refs(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_exile_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )
        request = SemanticChoiceRequest(
            prompt="Soul Transfer: Choose target creature or planeswalker to exile.",
            choice=ObjectChoice(
                field_name="exile_target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "operation": SOUL_TRANSFER_EXILE_TARGET_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "mode": mode,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": SOUL_TRANSFER_EXILE_TARGET_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "mode": mode,
                    "unlocked_both": unlocked_both,
                }
            ),
            preparation_intents=(),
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
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        stack_ref = str(getattr(item, "ref", "") or "")
        mode = str(effect.get("mode") or SOUL_TRANSFER_MODE_EXILE)
        unlocked_both = bool(effect.get("unlocked_both", False))
        legal_refs = legal_soul_transfer_exile_refs(host_or_query)
        ex_ref = _extract_ref(response, "exile_target_ref")
        if ex_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal Soul Transfer exile target {ex_ref!r}; legal={legal_refs}"
            )
        ex_card = _card_by_ref(host_or_query, ex_ref)
        if ex_card is None:
            raise SemanticChoiceError(f"Exile target {ex_ref!r} not found")

        if mode == SOUL_TRANSFER_MODE_BOTH:
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": SOUL_TRANSFER_RETURN_TARGET_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "source_object_id": source_object_id,
                            "mode": SOUL_TRANSFER_MODE_BOTH,
                            "unlocked_both": unlocked_both,
                            "exile_target_object_id": ex_card.object_id,
                            "exile_target_ref": ex_ref,
                        }
                    ),
                ),
            )

        return SemanticChoiceCompletion(
            intents=(
                SoulTransferIntent(
                    actor=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    modes=(SOUL_TRANSFER_MODE_EXILE,),
                    exile_target_object_id=ex_card.object_id,
                    exile_target_ref=ex_ref,
                    unlocked_both=unlocked_both,
                    stack_ref=stack_ref,
                ),
            ),
            prepend_effects=(),
        )


class SoulTransferReturnTargetHandler:
    handler_id: str = SOUL_TRANSFER_RETURN_TARGET_HANDLER_ID
    operation: str = SOUL_TRANSFER_RETURN_TARGET_OP
    capability: str = SOUL_TRANSFER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2", "CR 700.2")
    capability_dependencies: tuple[str, ...] = (SOUL_TRANSFER_CAPABILITY,)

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
        mode = str(effect.get("mode") or SOUL_TRANSFER_MODE_RETURN)
        unlocked_both = bool(effect.get("unlocked_both", False))
        ex_oid = str(effect.get("exile_target_object_id") or "")
        ex_ref = str(effect.get("exile_target_ref") or "")
        legal_refs = legal_soul_transfer_return_refs(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_return_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )
        request = SemanticChoiceRequest(
            prompt="Soul Transfer: Choose target creature or planeswalker card in your graveyard to return to your hand.",
            choice=ObjectChoice(
                field_name="return_target_ref",
                legal_refs=legal_refs,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "operation": SOUL_TRANSFER_RETURN_TARGET_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "mode": mode,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": SOUL_TRANSFER_RETURN_TARGET_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "mode": mode,
                    "unlocked_both": unlocked_both,
                    "exile_target_object_id": ex_oid,
                    "exile_target_ref": ex_ref,
                }
            ),
            preparation_intents=(),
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
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        stack_ref = str(getattr(item, "ref", "") or "")
        mode = str(effect.get("mode") or SOUL_TRANSFER_MODE_RETURN)
        unlocked_both = bool(effect.get("unlocked_both", False))
        ex_oid = str(effect.get("exile_target_object_id") or "")
        ex_ref = str(effect.get("exile_target_ref") or "")
        legal_refs = legal_soul_transfer_return_refs(host_or_query, controller)
        ret_ref = _extract_ref(response, "return_target_ref")
        if ret_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal Soul Transfer return target {ret_ref!r}; legal={legal_refs}"
            )
        ret_card = _card_by_ref(host_or_query, ret_ref)
        if ret_card is None:
            raise SemanticChoiceError(f"Return target {ret_ref!r} not found")

        modes = (
            (SOUL_TRANSFER_MODE_EXILE, SOUL_TRANSFER_MODE_RETURN)
            if mode == SOUL_TRANSFER_MODE_BOTH
            else (SOUL_TRANSFER_MODE_RETURN,)
        )
        return SemanticChoiceCompletion(
            intents=(
                SoulTransferIntent(
                    actor=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    modes=modes,
                    exile_target_object_id=ex_oid,
                    exile_target_ref=ex_ref,
                    return_target_object_id=ret_card.object_id,
                    return_target_ref=ret_ref,
                    unlocked_both=unlocked_both,
                    stack_ref=stack_ref,
                ),
            ),
            prepend_effects=(),
        )


P2_B6_60_CHOICE_HANDLERS: tuple[Any, ...] = (
    ScrapWelderChoiceHandler(),
    ScrapWelderTargetChoiceHandler(),
    SoulTransferModeChoiceHandler(),
    SoulTransferExileTargetHandler(),
    SoulTransferReturnTargetHandler(),
)
