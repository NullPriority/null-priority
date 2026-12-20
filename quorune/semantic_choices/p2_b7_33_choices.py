"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-333``
(``p2-b7-33``).

1. ``BloodForBonesCostChoiceHandler`` — Sacrifice a creature you control as an
   additional cost to cast Blood for Bones.
2. ``BloodForBonesChoiceHandler`` — Choose a creature card from your graveyard
   to return to the battlefield, then choose another creature card from your
   graveyard to return to your hand.
3. ``CombineGuildmageEtbCounterChoiceHandler`` — This turn, each creature you
   control enters with an additional +1/+1 counter on it (auto-continue).
4. ``CombineGuildmageMoveCounterChoiceHandler`` — Move a +1/+1 counter from
   target creature you control onto another target creature you control
   (auto-continue on bound targets).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_33_runtime import (
    BLOOD_FOR_BONES_CAPABILITY,
    BLOOD_FOR_BONES_COST_CAPABILITY,
    BLOOD_FOR_BONES_COST_HANDLER_ID,
    BLOOD_FOR_BONES_COST_OP,
    BLOOD_FOR_BONES_HANDLER_ID,
    BLOOD_FOR_BONES_NAME,
    BLOOD_FOR_BONES_OP,
    BLOOD_FOR_BONES_PHASE_RAISE_DEAD,
    BLOOD_FOR_BONES_PHASE_REANIMATE,
    COMBINE_GUILDMAGE_ETB_CAPABILITY,
    COMBINE_GUILDMAGE_ETB_HANDLER_ID,
    COMBINE_GUILDMAGE_ETB_OP,
    COMBINE_GUILDMAGE_MOVE_CAPABILITY,
    COMBINE_GUILDMAGE_MOVE_HANDLER_ID,
    COMBINE_GUILDMAGE_MOVE_OP,
    COMBINE_GUILDMAGE_NAME,
    BloodForBonesRaiseDeadIntent,
    BloodForBonesReanimateIntent,
    BloodForBonesSacrificeCostIntent,
    CombineGuildmageEtbCounterIntent,
    CombineGuildmageMoveCounterIntent,
    _card_by_ref,
    _is_creature_controlled_by,
    legal_graveyard_creature_refs,
    legal_sacrifice_creature_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_selected_ref(response: Any, field_name: str, card_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "ref", "refs", "value", "choice"):
            if key in response:
                return _extract_selected_ref(response[key], field_name, card_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{card_name}' ({field_name}), got {response!r}"
    )


@dataclass(frozen=True)
class BloodForBonesCostChoiceHandler:
    handler_id: str = BLOOD_FOR_BONES_COST_HANDLER_ID
    operation: str = BLOOD_FOR_BONES_COST_OP
    capability: str = BLOOD_FOR_BONES_COST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 118.8",
        "CR 601.2h",
        "CR 701.17",
    )
    capability_dependencies: tuple[str, ...] = (BLOOD_FOR_BONES_COST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        prebound = str(effect.get("sacrifice_ref") or "")
        legal_refs = legal_sacrifice_creature_refs(host_or_query, controller)

        if prebound and prebound in legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="blood_for_bones_cost_prebound"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BloodForBonesSacrificeCostIntent(
                        controller=controller,
                        source_ref=source_ref,
                        sacrifice_ref=prebound,
                    ),
                ),
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="blood_for_bones_no_creature_to_sacrifice"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        request = SemanticChoiceRequest(
            prompt=f"{BLOOD_FOR_BONES_NAME}: Sacrifice a creature you control as an additional cost.",
            choice=ObjectChoice(
                field_name="sacrifice_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": BLOOD_FOR_BONES_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "step": "additional_cost",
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
        sac_ref = _extract_selected_ref(response, "sacrifice_ref", BLOOD_FOR_BONES_NAME)
        legal_refs = request.choice.legal_refs
        if sac_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal sacrifice choice for {BLOOD_FOR_BONES_NAME}: {sac_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                BloodForBonesSacrificeCostIntent(
                    controller=controller,
                    source_ref=source_ref,
                    sacrifice_ref=sac_ref,
                ),
            ),
        )


@dataclass(frozen=True)
class BloodForBonesChoiceHandler:
    handler_id: str = BLOOD_FOR_BONES_HANDLER_ID
    operation: str = BLOOD_FOR_BONES_OP
    capability: str = BLOOD_FOR_BONES_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 400.7",
        "CR 608.2",
        "CR 608.2c",
    )
    capability_dependencies: tuple[str, ...] = (BLOOD_FOR_BONES_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        phase = str(effect.get("phase") or BLOOD_FOR_BONES_PHASE_REANIMATE)

        if phase == BLOOD_FOR_BONES_PHASE_RAISE_DEAD:
            excluded_ref = str(effect.get("excluded_ref") or "")
            excluded = frozenset({excluded_ref}) if excluded_ref else frozenset()
            other_refs = legal_graveyard_creature_refs(
                host_or_query,
                controller,
                excluded_refs=excluded,
            )
            if not other_refs:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="blood_for_bones_no_other_creature_in_graveyard"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(),
                )
            continuation = dict(effect)
            continuation["controller"] = controller
            continuation["source_ref"] = source_ref
            continuation["phase"] = BLOOD_FOR_BONES_PHASE_RAISE_DEAD
            continuation["excluded_ref"] = excluded_ref
            request = SemanticChoiceRequest(
                prompt=(
                    f"{BLOOD_FOR_BONES_NAME}: Return another creature card from your "
                    f"graveyard to your hand."
                ),
                choice=ObjectChoice(
                    field_name="raise_ref",
                    zones=("graveyard",),
                    legal_refs=other_refs,
                    minimum=1,
                    maximum=min(1, len(other_refs)),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": BLOOD_FOR_BONES_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "phase": BLOOD_FOR_BONES_PHASE_RAISE_DEAD,
                        "excluded_ref": excluded_ref,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(continuation),
            )

        gy_refs = legal_graveyard_creature_refs(host_or_query, controller)
        if not gy_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="blood_for_bones_no_creatures_in_graveyard"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )
        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["phase"] = BLOOD_FOR_BONES_PHASE_REANIMATE
        request = SemanticChoiceRequest(
            prompt=(
                f"{BLOOD_FOR_BONES_NAME}: Return a creature card from your graveyard "
                f"to the battlefield."
            ),
            choice=ObjectChoice(
                field_name="reanimate_ref",
                zones=("graveyard",),
                legal_refs=gy_refs,
                minimum=1,
                maximum=min(1, len(gy_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": BLOOD_FOR_BONES_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "phase": BLOOD_FOR_BONES_PHASE_REANIMATE,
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
        phase = str(effect.get("phase") or BLOOD_FOR_BONES_PHASE_REANIMATE)

        if phase == BLOOD_FOR_BONES_PHASE_RAISE_DEAD:
            excluded_ref = str(effect.get("excluded_ref") or "")
            raise_ref = _extract_selected_ref(response, "raise_ref", BLOOD_FOR_BONES_NAME)
            if raise_ref not in request.choice.legal_refs or (
                excluded_ref and raise_ref == excluded_ref
            ):
                raise SemanticChoiceError(
                    f"Illegal raise_dead choice for {BLOOD_FOR_BONES_NAME}: {raise_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    BloodForBonesRaiseDeadIntent(
                        controller=controller,
                        source_ref=source_ref,
                        raise_ref=raise_ref,
                        excluded_ref=excluded_ref,
                    ),
                ),
            )

        reanimate_ref = _extract_selected_ref(response, "reanimate_ref", BLOOD_FOR_BONES_NAME)
        if reanimate_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal reanimate choice for {BLOOD_FOR_BONES_NAME}: {reanimate_ref!r}"
            )
        remaining = legal_graveyard_creature_refs(
            host_or_query,
            controller,
            excluded_refs=frozenset({reanimate_ref}),
        )
        prepend: tuple[dict[str, Any], ...] = ()
        if remaining:
            prepend = (
                {
                    "op": BLOOD_FOR_BONES_OP,
                    "p2_b7_33_version": 1,
                    "controller": controller,
                    "source_ref": source_ref,
                    "phase": BLOOD_FOR_BONES_PHASE_RAISE_DEAD,
                    "excluded_ref": reanimate_ref,
                },
            )
        return SemanticChoiceCompletion(
            intents=(
                BloodForBonesReanimateIntent(
                    controller=controller,
                    source_ref=source_ref,
                    reanimate_ref=reanimate_ref,
                ),
            ),
            prepend_effects=prepend,
        )


@dataclass(frozen=True)
class CombineGuildmageEtbCounterChoiceHandler:
    handler_id: str = COMBINE_GUILDMAGE_ETB_HANDLER_ID
    operation: str = COMBINE_GUILDMAGE_ETB_OP
    capability: str = COMBINE_GUILDMAGE_ETB_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1a",
        "CR 602.2",
        "CR 614.1c",
        "CR 614.12",
    )
    capability_dependencies: tuple[str, ...] = (COMBINE_GUILDMAGE_ETB_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="combine_guildmage_etb_bonus_applied"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                CombineGuildmageEtbCounterIntent(
                    controller=controller,
                    source_ref=source_ref,
                    bonus_counters=1,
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
        raise SemanticChoiceError(
            f"{COMBINE_GUILDMAGE_NAME} ETB counter ability has no interactive choice to complete"
        )


@dataclass(frozen=True)
class CombineGuildmageMoveCounterChoiceHandler:
    handler_id: str = COMBINE_GUILDMAGE_MOVE_HANDLER_ID
    operation: str = COMBINE_GUILDMAGE_MOVE_OP
    capability: str = COMBINE_GUILDMAGE_MOVE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1c",
        "CR 122.5",
        "CR 602.2",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (COMBINE_GUILDMAGE_MOVE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        from_ref = str(effect.get("from_ref") or "")
        to_ref = str(effect.get("to_ref") or "")
        from_card = _card_by_ref(host_or_query, from_ref)
        to_card = _card_by_ref(host_or_query, to_ref)
        legal = (
            _is_creature_controlled_by(host_or_query, from_card, controller)
            and _is_creature_controlled_by(host_or_query, to_card, controller)
            and from_card is not None
            and to_card is not None
            and str(from_card.object_id) != str(to_card.object_id)
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason=(
                    "combine_guildmage_move_plus_one_counter"
                    if legal
                    else "combine_guildmage_illegal_or_missing_targets"
                )
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                CombineGuildmageMoveCounterIntent(
                    controller=controller,
                    source_ref=source_ref,
                    from_ref=from_ref,
                    to_ref=to_ref,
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
        raise SemanticChoiceError(
            f"{COMBINE_GUILDMAGE_NAME} move counter ability has no interactive choice to complete"
        )


P2_B7_33_CHOICE_HANDLERS = (
    BloodForBonesCostChoiceHandler(),
    BloodForBonesChoiceHandler(),
    CombineGuildmageEtbCounterChoiceHandler(),
    CombineGuildmageMoveCounterChoiceHandler(),
)
