"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-309``
(``p2-b7-09``).

1. ``DemilichCostReductionChoiceHandler`` — Computes Demilich's {U} cost
   reduction based on instant and sorcery spells cast this turn.
2. ``DemilichAttackChoiceHandler`` — On attack, optionally targets and exiles
   up to one instant or sorcery card from controller's graveyard, copies it,
   and allows casting the copy.
3. ``DemilichGraveyardCastChoiceHandler`` — Selects four distinct instant
   and/or sorcery cards from controller's graveyard to exile as an additional
   cost to cast Demilich from the graveyard.
4. ``DevouringTendrilsChoiceHandler`` — Selects a creature you control and a
   creature or planeswalker you don't control; deals power damage and registers
   a CR 603.7 delayed trigger for +2 life when the victim dies this turn.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_09_runtime import (
    DEMILICH_ATTACK_CAPABILITY,
    DEMILICH_ATTACK_HANDLER_ID,
    DEMILICH_ATTACK_OP,
    DEMILICH_COST_REDUCTION_CAPABILITY,
    DEMILICH_COST_REDUCTION_HANDLER_ID,
    DEMILICH_COST_REDUCTION_OP,
    DEMILICH_GRAVEYARD_CAST_CAPABILITY,
    DEMILICH_GRAVEYARD_CAST_HANDLER_ID,
    DEMILICH_GRAVEYARD_CAST_OP,
    DEMILICH_GRAVEYARD_EXILE_COUNT,
    DEMILICH_NAME,
    DEVOURING_TENDRILS_CAPABILITY,
    DEVOURING_TENDRILS_HANDLER_ID,
    DEVOURING_TENDRILS_NAME,
    DEVOURING_TENDRILS_OP,
    DemilichAttackIntent,
    DemilichCostReductionIntent,
    DemilichGraveyardCastIntent,
    DevouringTendrilsResolveIntent,
    _legal_graveyard_instant_sorcery_refs,
    _legal_tendrils_source_refs,
    _legal_tendrils_victim_refs,
    demilich_blue_cost_reduction,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_single_ref(response: Any, field_name: str, *, allow_empty: bool = False) -> str:
    if response is None or response == "" or response == [] or response == ():
        if allow_empty:
            return ""
        raise SemanticChoiceError(f"Expected non-empty ref for '{field_name}'")
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 0 and allow_empty:
            return ""
        if len(response) == 1 and isinstance(response[0], str):
            return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "target_ref", "selected_ref", "ref", "value", "choice"):
            if key not in response:
                continue
            val = response.get(key)
            if val is None or val == "" or val == [] or val == ():
                if allow_empty:
                    return ""
                continue
            if isinstance(val, str):
                return val
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0]
        if allow_empty:
            return ""
    raise SemanticChoiceError(
        f"Expected single ref string response for '{field_name}', got {type(response).__name__}"
    )


def _extract_ref_list(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, (list, tuple)) and all(isinstance(r, str) for r in response):
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "choice"):
            val = response.get(key)
            if isinstance(val, (list, tuple)) and all(isinstance(r, str) for r in val):
                return tuple(val)
    raise SemanticChoiceError(
        f"Expected list of ref strings for '{field_name}', got {type(response).__name__}"
    )


class DemilichCostReductionChoiceHandler:
    handler_id: str = DEMILICH_COST_REDUCTION_HANDLER_ID
    operation: str = DEMILICH_COST_REDUCTION_OP
    capability: str = DEMILICH_COST_REDUCTION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.7", "CR 601.2f")
    capability_dependencies: tuple[str, ...] = (DEMILICH_COST_REDUCTION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        info = demilich_blue_cost_reduction(host_or_query, controller)
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="static_cost_reduction"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                DemilichCostReductionIntent(
                    controller=controller,
                    source_ref=source_ref,
                    instant_sorcery_cast_count=info["instant_sorcery_cast_count"],
                    blue_reduction=info["blue_reduction"],
                    remaining_blue_pips=info["remaining_blue_pips"],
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
        info = demilich_blue_cost_reduction(host_or_query, controller)
        return SemanticChoiceCompletion(
            intents=(
                DemilichCostReductionIntent(
                    controller=controller,
                    source_ref=source_ref,
                    instant_sorcery_cast_count=info["instant_sorcery_cast_count"],
                    blue_reduction=info["blue_reduction"],
                    remaining_blue_pips=info["remaining_blue_pips"],
                ),
            ),
        )


class DemilichAttackChoiceHandler:
    handler_id: str = DEMILICH_ATTACK_HANDLER_ID
    operation: str = DEMILICH_ATTACK_OP
    capability: str = DEMILICH_ATTACK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 508.1", "CR 603.1", "CR 707.12")
    capability_dependencies: tuple[str, ...] = (DEMILICH_ATTACK_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = _legal_graveyard_instant_sorcery_refs(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{DEMILICH_NAME}: exile up to one target instant or sorcery card from your graveyard.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("graveyard",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap({
                "card_name": DEMILICH_NAME,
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
        target_ref = _extract_single_ref(response, "target_ref", allow_empty=True)
        cast_copy = bool(response.get("cast_copy", False)) if isinstance(response, Mapping) else False
        if target_ref:
            legal_refs = request.choice.legal_refs
            if target_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal target for {DEMILICH_NAME}: {target_ref!r}"
                )
        return SemanticChoiceCompletion(
            intents=(
                DemilichAttackIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    cast_copy=cast_copy and bool(target_ref),
                ),
            ),
        )


class DemilichGraveyardCastChoiceHandler:
    handler_id: str = DEMILICH_GRAVEYARD_CAST_HANDLER_ID
    operation: str = DEMILICH_GRAVEYARD_CAST_OP
    capability: str = DEMILICH_GRAVEYARD_CAST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.8", "CR 601.2", "CR 601.3")
    capability_dependencies: tuple[str, ...] = (DEMILICH_GRAVEYARD_CAST_CAPABILITY,)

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
        legal_refs = _legal_graveyard_instant_sorcery_refs(
            host_or_query,
            controller,
            exclude_object_id=source_object_id,
        )
        if len(legal_refs) < DEMILICH_GRAVEYARD_EXILE_COUNT:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="insufficient_graveyard_cards"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{DEMILICH_NAME}: exile four instant and/or sorcery cards from your graveyard to cast {DEMILICH_NAME}.",
            choice=ObjectChoice(
                field_name="exile_refs",
                zones=("graveyard",),
                legal_refs=legal_refs,
                minimum=DEMILICH_GRAVEYARD_EXILE_COUNT,
                maximum=min(DEMILICH_GRAVEYARD_EXILE_COUNT, len(legal_refs)),
            ),
            public_context=FrozenMap({
                "card_name": DEMILICH_NAME,
                "capability": self.capability,
                "controller": controller,
                "source_ref": source_ref,
                "source_object_id": source_object_id,
                "required_count": DEMILICH_GRAVEYARD_EXILE_COUNT,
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
        exile_refs = _extract_ref_list(response, "exile_refs")
        if len(exile_refs) != DEMILICH_GRAVEYARD_EXILE_COUNT:
            raise SemanticChoiceError(
                f"{DEMILICH_NAME}: must exile exactly {DEMILICH_GRAVEYARD_EXILE_COUNT} cards, got {len(exile_refs)}"
            )
        if len(set(exile_refs)) != DEMILICH_GRAVEYARD_EXILE_COUNT:
            raise SemanticChoiceError(
                f"{DEMILICH_NAME}: exiled cards must be distinct"
            )
        legal_refs = request.choice.legal_refs
        for ref in exile_refs:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal graveyard exile cost card for {DEMILICH_NAME}: {ref!r}"
                )
        return SemanticChoiceCompletion(
            intents=(
                DemilichGraveyardCastIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    exile_refs=exile_refs,
                ),
            ),
        )


class DevouringTendrilsChoiceHandler:
    handler_id: str = DEVOURING_TENDRILS_HANDLER_ID
    operation: str = DEVOURING_TENDRILS_OP
    capability: str = DEVOURING_TENDRILS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 120.3", "CR 603.7", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (DEVOURING_TENDRILS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        attacker_ref = str(effect.get("attacker_ref") or "")
        source_refs = _legal_tendrils_source_refs(host_or_query, controller)
        victim_refs = _legal_tendrils_victim_refs(host_or_query, controller)
        if not source_refs or not victim_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target"),
                continuation_effect=FrozenMap({}),
            )
        if attacker_ref:
            request = SemanticChoiceRequest(
                prompt=f"{DEVOURING_TENDRILS_NAME}: choose target creature or planeswalker you don't control.",
                choice=ObjectChoice(
                    field_name="victim_ref",
                    zones=("battlefield",),
                    legal_refs=victim_refs,
                    minimum=1,
                    maximum=min(1, len(victim_refs)),
                ),
                public_context=FrozenMap({
                    "card_name": DEVOURING_TENDRILS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "attacker_ref": attacker_ref,
                    "step": 2,
                }),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(dict(effect)),
            )
        request = SemanticChoiceRequest(
            prompt=f"{DEVOURING_TENDRILS_NAME}: choose target creature you control.",
            choice=ObjectChoice(
                field_name="attacker_ref",
                zones=("battlefield",),
                legal_refs=source_refs,
                minimum=1,
                maximum=min(1, len(source_refs)),
            ),
            public_context=FrozenMap({
                "card_name": DEVOURING_TENDRILS_NAME,
                "capability": self.capability,
                "controller": controller,
                "source_ref": source_ref,
                "victim_refs": victim_refs,
                "step": 1,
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
        existing_attacker = str(effect.get("attacker_ref") or "")

        if existing_attacker:
            victim_ref = _extract_single_ref(response, "victim_ref")
            if victim_ref not in request.choice.legal_refs:
                raise SemanticChoiceError(
                    f"Illegal victim target for {DEVOURING_TENDRILS_NAME}: {victim_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    DevouringTendrilsResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        attacker_ref=existing_attacker,
                        victim_ref=victim_ref,
                    ),
                ),
            )

        attacker_ref = _extract_single_ref(response, "attacker_ref")
        if attacker_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal creature target for {DEVOURING_TENDRILS_NAME}: {attacker_ref!r}"
            )
        # Allow single-call completion if victim_ref is also supplied in response.
        if isinstance(response, Mapping) and response.get("victim_ref"):
            victim_ref = str(response["victim_ref"])
            victim_refs = _legal_tendrils_victim_refs(host_or_query, controller)
            if victim_ref not in victim_refs:
                raise SemanticChoiceError(
                    f"Illegal victim target for {DEVOURING_TENDRILS_NAME}: {victim_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    DevouringTendrilsResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        attacker_ref=attacker_ref,
                        victim_ref=victim_ref,
                    ),
                ),
            )
        next_effect = dict(effect)
        next_effect["attacker_ref"] = attacker_ref
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(FrozenMap(next_effect),),
        )


P2_B7_09_CHOICE_HANDLERS = (
    DemilichCostReductionChoiceHandler(),
    DemilichAttackChoiceHandler(),
    DemilichGraveyardCastChoiceHandler(),
    DevouringTendrilsChoiceHandler(),
)
