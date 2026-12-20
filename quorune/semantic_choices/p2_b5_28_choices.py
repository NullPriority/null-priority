"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-208``
(``p2-b5-28``).

1. ``GrimReaperAttacksChoiceHandler`` — Optional payment of ``{3}{B}`` and
   graveyard creature target selection; emits ``GrimReaperReanimateIntent``.
2. ``HulksThunderclapBeholdChoiceHandler`` — Optional Gamma creature behold
   additional cost (battlefield or hand); emits ``HulksThunderclapBeholdIntent``.
3. ``HulksThunderclapChoiceHandler`` — Selects controlled creature, distinct
   other target creature, and (if behold cost was paid) target noncreature
   artifact or enchantment; emits ``HulksThunderclapResolveIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_28_runtime import (
    BEHOLD_COST_CAPABILITY,
    GRIM_REAPER_CAPABILITY,
    GRIM_REAPER_HANDLER_ID,
    GRIM_REAPER_MANA_COST,
    GRIM_REAPER_OP,
    HULKS_THUNDERCLAP_BEHOLD_HANDLER_ID,
    HULKS_THUNDERCLAP_BEHOLD_OP,
    HULKS_THUNDERCLAP_BEHOLD_SUBTYPE,
    HULKS_THUNDERCLAP_CAPABILITY,
    HULKS_THUNDERCLAP_HANDLER_ID,
    HULKS_THUNDERCLAP_OP,
    GrimReaperReanimateIntent,
    HulksThunderclapBeholdIntent,
    HulksThunderclapResolveIntent,
    _get_behold_rider,
    build_hulks_thunderclap_behold_cost,
    legal_battlefield_creatures,
    legal_controlled_creatures,
    legal_gamma_behold_candidates,
    legal_graveyard_creatures,
    legal_noncreature_art_or_ench,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_first_ref(response: Any, *keys: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        return str(response[0]) if response and response[0] else None
    if isinstance(response, Mapping):
        for key in (*keys, "selected_ref", "object_ref", "target_ref", "selected_refs"):
            if key in response:
                return _extract_first_ref(response[key])
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_bool(response: Any, key: str, default: bool = False) -> bool:
    if isinstance(response, Mapping) and key in response:
        return bool(response[key])
    return default


# ---------------------------------------------------------------------------
# 1. Grim Reaper, Lethal Legionnaire
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GrimReaperAttacksChoiceHandler:
    handler_id: str = GRIM_REAPER_HANDLER_ID
    operation: str = GRIM_REAPER_OP
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1h", "CR 508.4", "CR 603.12")
    capability_dependencies: tuple[str, ...] = (
        GRIM_REAPER_CAPABILITY,
        "counter.rule.finality",
    )
    mutation_path: tuple[str, ...] = (
        "ZoneMoveIntent with tapped_policy='tapped' and EffectEntryCounter(finality)",
    )

    def prepare(
        self, context: Any, effect: Mapping[str, Any]
    ) -> SemanticChoicePreparation:
        actor = effect.get("player") or context.actor
        candidates = legal_graveyard_creatures(context.query, actor)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="no_legal_graveyard_creature_targets",
                ),
                continuation_effect=None,
            )
        mana_cost = str(effect.get("mana_cost") or GRIM_REAPER_MANA_COST)
        request = SemanticChoiceRequest(
            prompt=(
                f"You may pay {mana_cost}. When you do, return target creature card "
                "from your graveyard to the battlefield tapped and attacking with a "
                "finality counter on it."
            ),
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=tuple(candidates),
                zones=("graveyard",),
                minimum=0,
                maximum=1,
                optional=True,
                owner_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "request_id": f"{self.handler_id}:{context.stack_ref}",
                    "handler_id": self.handler_id,
                    "actor": actor,
                    "choice_kind": "optional_pay_and_target",
                    "mana_cost": mana_cost,
                    "counter": "finality",
                    "tapped": True,
                    "attacking": True,
                    "source_ref": str(effect.get("source_ref") or context.stack_ref),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=None,
        )

    def complete(
        self,
        context: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        actor = effect.get("player") or context.actor
        mana_cost = str(effect.get("mana_cost") or GRIM_REAPER_MANA_COST)
        source_ref = str(effect.get("source_ref") or context.stack_ref)
        pay_mana = _extract_bool(response, "pay_mana", default=False)
        card_ref = _extract_first_ref(response, "card_ref", "target_ref")
        if card_ref is not None and not isinstance(response, Mapping):
            pay_mana = True
        if card_ref is not None and isinstance(response, Mapping) and "pay_mana" not in response:
            pay_mana = True

        if not pay_mana or not card_ref:
            intent = GrimReaperReanimateIntent(
                actor=actor,
                stack_ref=context.stack_ref,
                source_ref=source_ref,
                card_ref=None,
                expected_logical_object_id=None,
                pay_mana=False,
                mana_cost=mana_cost,
            )
            return SemanticChoiceCompletion(intents=(intent,))

        legal = legal_graveyard_creatures(context.query, actor)
        if card_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal Grim Reaper graveyard target: {card_ref}"
            )
        state = getattr(context.query, "state", context.query)
        expected_loid: str | None = None
        for card in state.cards.values():
            if card.ref == card_ref:
                expected_loid = getattr(card, "logical_object_id", None)
                break
        already_paid = _extract_bool(response, "already_paid", default=False)
        defender_seat = (
            response.get("defender_seat") if isinstance(response, Mapping) else None
        )
        intent = GrimReaperReanimateIntent(
            actor=actor,
            stack_ref=context.stack_ref,
            source_ref=source_ref,
            card_ref=card_ref,
            expected_logical_object_id=expected_loid,
            pay_mana=True,
            mana_cost=mana_cost,
            already_paid=already_paid,
            defender_seat=str(defender_seat) if defender_seat else None,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Hulk's Thunderclap — Behold additional cost
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HulksThunderclapBeholdChoiceHandler:
    handler_id: str = HULKS_THUNDERCLAP_BEHOLD_HANDLER_ID
    operation: str = HULKS_THUNDERCLAP_BEHOLD_OP
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.4", "CR 118.8")
    capability_dependencies: tuple[str, ...] = (BEHOLD_COST_CAPABILITY,)
    mutation_path: tuple[str, ...] = ("PlayerState.stats behold rider",)

    def prepare(
        self, context: Any, effect: Mapping[str, Any]
    ) -> SemanticChoicePreparation:
        actor = effect.get("player") or context.actor
        behold_cost = build_hulks_thunderclap_behold_cost()
        bf_refs, hand_refs = legal_gamma_behold_candidates(context.query, actor)
        all_refs = tuple(dict.fromkeys((*bf_refs, *hand_refs)))
        if not all_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_gamma_creature_to_behold"),
                continuation_effect=None,
            )
        zones = tuple(
            z
            for z, refs in (("battlefield", bf_refs), ("hand", hand_refs))
            if refs
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"As an additional cost to cast Hulk's Thunderclap, you may behold "
                f"a {behold_cost.subtype} creature (choose one you control or reveal "
                "one from your hand)."
            ),
            choice=ObjectChoice(
                field_name="beheld_ref",
                legal_refs=all_refs,
                zones=zones,
                minimum=0,
                maximum=1,
                optional=True,
                owner_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "request_id": f"{self.handler_id}:{context.stack_ref}",
                    "handler_id": self.handler_id,
                    "actor": actor,
                    "choice_kind": "optional_behold",
                    "subtype": behold_cost.subtype,
                    "battlefield_refs": bf_refs,
                    "hand_refs": hand_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=None,
        )

    def complete(
        self,
        context: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        actor = effect.get("player") or context.actor
        bf_refs, hand_refs = legal_gamma_behold_candidates(context.query, actor)
        beheld_ref = _extract_first_ref(response, "beheld_ref")
        if not beheld_ref:
            return SemanticChoiceCompletion(
                intents=(
                    HulksThunderclapBeholdIntent(
                        actor=actor,
                        stack_ref=context.stack_ref,
                        beheld_ref=None,
                        beheld_zone=None,
                    ),
                )
            )
        if beheld_ref in bf_refs:
            beheld_zone = "battlefield"
        elif beheld_ref in hand_refs:
            beheld_zone = "hand"
        else:
            raise SemanticChoiceError(
                f"Illegal {HULKS_THUNDERCLAP_BEHOLD_SUBTYPE} behold choice: {beheld_ref}"
            )
        return SemanticChoiceCompletion(
            intents=(
                HulksThunderclapBeholdIntent(
                    actor=actor,
                    stack_ref=context.stack_ref,
                    beheld_ref=beheld_ref,
                    beheld_zone=beheld_zone,
                ),
            )
        )


# ---------------------------------------------------------------------------
# 3. Hulk's Thunderclap — Resolve bite + conditional destroy
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HulksThunderclapChoiceHandler:
    handler_id: str = HULKS_THUNDERCLAP_HANDLER_ID
    operation: str = HULKS_THUNDERCLAP_OP
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2b", "CR 701.4", "CR 701.7")
    capability_dependencies: tuple[str, ...] = (HULKS_THUNDERCLAP_CAPABILITY,)
    mutation_path: tuple[str, ...] = ("marked_damage", "ZoneMoveIntent(destroy)")

    def prepare(
        self, context: Any, effect: Mapping[str, Any]
    ) -> SemanticChoicePreparation:
        actor = effect.get("player") or context.actor
        controlled = legal_controlled_creatures(context.query, actor)
        all_creatures = legal_battlefield_creatures(context.query)
        rider = _get_behold_rider(context.query, actor, context.stack_ref)
        behold_paid = bool(effect.get("behold_paid") or (rider and rider.get("paid")))
        destroy_targets = (
            legal_noncreature_art_or_ench(context.query) if behold_paid else ()
        )
        if not controlled or len(all_creatures) < 2:
            if not (behold_paid and destroy_targets):
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_legal_thunderclap_targets"),
                    continuation_effect=None,
                )
        legal_refs = tuple(dict.fromkeys((*all_creatures, *destroy_targets)))
        max_sel = min(3 if behold_paid else 2, len(legal_refs))
        request = SemanticChoiceRequest(
            prompt=(
                "Choose a creature you control to deal damage equal to its power "
                "to another target creature."
                + (
                    " Also choose a target noncreature artifact or enchantment to destroy."
                    if behold_paid
                    else ""
                )
            ),
            choice=ObjectChoice(
                field_name="selected_refs",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=0,
                maximum=max_sel,
                optional=True,
            ),
            public_context=FrozenMap(
                {
                    "request_id": f"{self.handler_id}:{context.stack_ref}",
                    "handler_id": self.handler_id,
                    "actor": actor,
                    "choice_kind": "bite_and_optional_destroy",
                    "controlled_creatures": controlled,
                    "battlefield_creatures": all_creatures,
                    "behold_paid": behold_paid,
                    "destroy_targets": destroy_targets,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=None,
        )

    def complete(
        self,
        context: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        actor = effect.get("player") or context.actor
        rider = _get_behold_rider(context.query, actor, context.stack_ref)
        behold_paid = bool(effect.get("behold_paid") or (rider and rider.get("paid")))

        src_ref: str | None = None
        dst_ref: str | None = None
        destroy_ref: str | None = None
        if isinstance(response, Mapping):
            src_ref = _extract_first_ref(response.get("source_creature_ref"))
            dst_ref = _extract_first_ref(response.get("target_creature_ref"))
            destroy_ref = _extract_first_ref(response.get("destroy_target_ref"))
            if "behold_paid" in response:
                behold_paid = bool(response["behold_paid"])

        controlled = legal_controlled_creatures(context.query, actor)
        all_creatures = legal_battlefield_creatures(context.query)
        if src_ref is not None and src_ref not in controlled:
            raise SemanticChoiceError(
                f"Illegal Hulk's Thunderclap source creature: {src_ref}"
            )
        if dst_ref is not None and (dst_ref not in all_creatures or dst_ref == src_ref):
            raise SemanticChoiceError(
                f"Illegal Hulk's Thunderclap target creature: {dst_ref}"
            )
        if behold_paid and destroy_ref is not None:
            legal_destroy = legal_noncreature_art_or_ench(context.query)
            if destroy_ref not in legal_destroy:
                raise SemanticChoiceError(
                    f"Illegal Hulk's Thunderclap destroy target: {destroy_ref}"
                )
        elif not behold_paid:
            destroy_ref = None

        return SemanticChoiceCompletion(
            intents=(
                HulksThunderclapResolveIntent(
                    actor=actor,
                    stack_ref=context.stack_ref,
                    source_creature_ref=src_ref,
                    target_creature_ref=dst_ref,
                    behold_paid=behold_paid,
                    destroy_target_ref=destroy_ref,
                ),
            )
        )


P2_B5_28_CHOICE_HANDLERS = (
    GrimReaperAttacksChoiceHandler(),
    HulksThunderclapBeholdChoiceHandler(),
    HulksThunderclapChoiceHandler(),
)

__all__ = [
    "GrimReaperAttacksChoiceHandler",
    "HulksThunderclapBeholdChoiceHandler",
    "HulksThunderclapChoiceHandler",
    "P2_B5_28_CHOICE_HANDLERS",
]
