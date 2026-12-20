"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-200``
(``p2-b5-20``).

1. ``ClaimTheKingdomLandfallChoiceHandler`` — Prompts controller via
   ``ObjectChoice`` to pick a creature they control for the +1/+1 counter and
   adds a plan counter to Claim the Kingdom. When the fourth plan counter is
   placed, prepends the reflexive sacrifice/indestructible trigger effect.
2. ``ClaimTheKingdomFourthPlanChoiceHandler`` — Prompts controller via
   ``ObjectChoice`` to pick a creature they control for the indestructible
   counter; sacrifices Claim the Kingdom first and only adds the counter if
   actually sacrificed (CR 603.12).
3. ``CrossoverCollaborationChoiceHandler`` — Auto-continues (with optional
   Teamwork 2 validation via ``TeamworkDeclaration``) to exile the top two
   cards of the controller's library playable until the end of their next turn,
   and creates a Treasure token if cast using teamwork.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_20_runtime import (
    CLAIM_THE_KINGDOM_FOURTH_PLAN_CAPABILITY,
    CLAIM_THE_KINGDOM_FOURTH_PLAN_HANDLER_ID,
    CLAIM_THE_KINGDOM_FOURTH_PLAN_OP,
    CLAIM_THE_KINGDOM_LANDFALL_CAPABILITY,
    CLAIM_THE_KINGDOM_LANDFALL_HANDLER_ID,
    CLAIM_THE_KINGDOM_LANDFALL_OP,
    CLAIM_THE_KINGDOM_NAME,
    CROSSOVER_COLLABORATION_CAPABILITY,
    CROSSOVER_COLLABORATION_HANDLER_ID,
    CROSSOVER_COLLABORATION_NAME,
    CROSSOVER_COLLABORATION_OP,
    CROSSOVER_TEAMWORK_THRESHOLD,
    FOURTH_PLAN_THRESHOLD,
    PLAN_COUNTER_KEY,
    ClaimTheKingdomFourthPlanIntent,
    ClaimTheKingdomLandfallIntent,
    CrossoverCollaborationIntent,
    _card_by_object_id_or_ref,
    _card_by_ref,
    _current_turn_sequence,
    build_teamwork_declaration,
    legal_controlled_creatures,
    validate_and_pay_teamwork,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "card_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _will_trigger_fourth_plan(
    context: Any,
    source_oid: str | None,
    source_ref: str,
) -> bool:
    source = None
    if source_oid:
        source = _card_by_object_id_or_ref(context, source_oid)
    if source is None and source_ref:
        source = _card_by_ref(context, source_ref)
    if source is None:
        return False
    counters = getattr(source, "counters", None)
    before = int(counters.get(PLAN_COUNTER_KEY, 0) or 0) if isinstance(counters, Mapping) else 0
    return before < FOURTH_PLAN_THRESHOLD <= (before + 1)


def _fourth_plan_prepend(
    actor: str,
    source_ref: str,
    source_oid: str | None,
    fourth_plan_target_ref: str | None,
) -> tuple[FrozenMap, ...]:
    payload: dict[str, Any] = {
        "op": CLAIM_THE_KINGDOM_FOURTH_PLAN_OP,
        "p2_b5_20_version": 1,
        "_actor": actor,
        "_source_ref": source_ref,
        "_source_object_id": source_oid,
    }
    if fourth_plan_target_ref is not None:
        payload["target_ref"] = fourth_plan_target_ref
    return (FrozenMap(payload),)


# ---------------------------------------------------------------------------
# 1. Claim the Kingdom — Landfall trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ClaimTheKingdomLandfallChoiceHandler:
    operation: str = CLAIM_THE_KINGDOM_LANDFALL_OP
    handler_id: str = CLAIM_THE_KINGDOM_LANDFALL_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.landfall.counters"
    rule_references: tuple[str, ...] = (
        "115.1",
        "122.1a",
        "603.3d",
        "608.2b",
    )
    capability_dependencies: tuple[str, ...] = (CLAIM_THE_KINGDOM_LANDFALL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_20_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "target_ref",
        "fourth_plan_target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "state.cards.counters",
        "state.events",
    )
    replay_fixture: str = "claim_the_kingdom_landfall"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_20_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_20_version for {CLAIM_THE_KINGDOM_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        fourth_plan_target_ref = (
            str(effect["fourth_plan_target_ref"])
            if effect.get("fourth_plan_target_ref")
            else None
        )
        turn_seq = _current_turn_sequence(context)
        legal = legal_controlled_creatures(context, actor)

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature target for {CLAIM_THE_KINGDOM_NAME}: {target_ref}"
                )
            prepend = (
                _fourth_plan_prepend(actor, source_ref, source_oid, fourth_plan_target_ref)
                if (
                    target_ref is not None
                    and _will_trigger_fourth_plan(context, source_oid, source_ref)
                )
                else ()
            )
            intent = ClaimTheKingdomLandfallIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=target_ref,
                fourth_plan_target_ref=fourth_plan_target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CLAIM_THE_KINGDOM_LANDFALL_OP,
                        "p2_b5_20_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_source_object_id": source_oid,
                        "target_ref": target_ref,
                        "fourth_plan_target_ref": fourth_plan_target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=prepend,
                ),
            )

        if not legal:
            intent = ClaimTheKingdomLandfallIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=None,
                fourth_plan_target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CLAIM_THE_KINGDOM_LANDFALL_OP,
                        "p2_b5_20_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_source_object_id": source_oid,
                        "target_ref": None,
                        "fourth_plan_target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature you control for {CLAIM_THE_KINGDOM_NAME}.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CLAIM_THE_KINGDOM_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CLAIM_THE_KINGDOM_LANDFALL_OP,
                    "p2_b5_20_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                    "fourth_plan_target_ref": fourth_plan_target_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_20_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_20_version for {CLAIM_THE_KINGDOM_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        fourth_plan_target_ref = (
            str(effect["fourth_plan_target_ref"])
            if effect.get("fourth_plan_target_ref")
            else None
        )
        legal = legal_controlled_creatures(context, actor)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature target for {CLAIM_THE_KINGDOM_NAME}: {target_ref}"
            )
        prepend = (
            _fourth_plan_prepend(actor, source_ref, source_oid, fourth_plan_target_ref)
            if _will_trigger_fourth_plan(context, source_oid, source_ref)
            else ()
        )
        turn_seq = _current_turn_sequence(context)
        intent = ClaimTheKingdomLandfallIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            target_ref=target_ref,
            fourth_plan_target_ref=fourth_plan_target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=prepend,
        )


# ---------------------------------------------------------------------------
# 2. Claim the Kingdom — Fourth plan counter sacrifice & indestructible
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ClaimTheKingdomFourthPlanChoiceHandler:
    operation: str = CLAIM_THE_KINGDOM_FOURTH_PLAN_OP
    handler_id: str = CLAIM_THE_KINGDOM_FOURTH_PLAN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.counter.sacrifice_indestructible"
    rule_references: tuple[str, ...] = (
        "115.1",
        "122.1b",
        "400.7",
        "603.12",
        "701.17a",
    )
    capability_dependencies: tuple[str, ...] = (
        CLAIM_THE_KINGDOM_FOURTH_PLAN_CAPABILITY,
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_20_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.graveyard",
        "state.cards.counters",
        "players.stats",
    )
    replay_fixture: str = "claim_the_kingdom_fourth_plan"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_20_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_20_version for {CLAIM_THE_KINGDOM_NAME} (fourth plan)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        turn_seq = _current_turn_sequence(context)
        legal = legal_controlled_creatures(context, actor)

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature target for {CLAIM_THE_KINGDOM_NAME} (fourth plan): {target_ref}"
                )
            intent = ClaimTheKingdomFourthPlanIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CLAIM_THE_KINGDOM_FOURTH_PLAN_OP,
                        "p2_b5_20_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_source_object_id": source_oid,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = ClaimTheKingdomFourthPlanIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CLAIM_THE_KINGDOM_FOURTH_PLAN_OP,
                        "p2_b5_20_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_source_object_id": source_oid,
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose target creature you control to receive an indestructible "
                f"counter ({CLAIM_THE_KINGDOM_NAME})."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CLAIM_THE_KINGDOM_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CLAIM_THE_KINGDOM_FOURTH_PLAN_OP,
                    "p2_b5_20_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_20_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_20_version for {CLAIM_THE_KINGDOM_NAME} (fourth plan)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        legal = legal_controlled_creatures(context, actor)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature target for {CLAIM_THE_KINGDOM_NAME} (fourth plan): {target_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = ClaimTheKingdomFourthPlanIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Crossover Collaboration — Teamwork 2, impulse exile 2, optional Treasure
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CrossoverCollaborationChoiceHandler:
    operation: str = CROSSOVER_COLLABORATION_OP
    handler_id: str = CROSSOVER_COLLABORATION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.teamwork_impulse_two_treasure"
    rule_references: tuple[str, ...] = (
        "111.10a",
        "118.8",
        "400.7",
        "406.1",
        "601.2f",
    )
    capability_dependencies: tuple[str, ...] = (CROSSOVER_COLLABORATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_20_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "used_teamwork",
        "teamwork_threshold",
        "tapped_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "used_teamwork",
        "teamwork_threshold",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.exile",
        "players.zones.battlefield",
        "players.stats",
        "state.annotations",
    )
    replay_fixture: str = "crossover_collaboration_teamwork"

    def _resolve_teamwork(
        self,
        effect: Mapping[str, Any],
        context: Any,
        actor: str,
        source_oid: str | None,
        source_ref: str,
    ) -> tuple[bool, tuple[str, ...]]:
        if "teamwork_declaration" in effect and effect["teamwork_declaration"] is not None:
            try:
                decl = build_teamwork_declaration(
                    effect["teamwork_declaration"],
                    threshold=CROSSOVER_TEAMWORK_THRESHOLD,
                )
            except ValueError as exc:
                raise SemanticChoiceError(str(exc)) from exc
            if effect.get("validate_teamwork_payment") and decl.declared:
                source = (
                    _card_by_object_id_or_ref(context, source_oid)
                    if source_oid
                    else _card_by_ref(context, source_ref)
                )
                if source is None:
                    raise SemanticChoiceError(
                        f"Missing source card for {CROSSOVER_COLLABORATION_NAME} teamwork payment"
                    )
                try:
                    tapped = validate_and_pay_teamwork(context, actor, source, decl)
                except ValueError as exc:
                    raise SemanticChoiceError(str(exc)) from exc
                return True, tuple(str(getattr(c, "ref", "")) for c in tapped)
            return decl.declared, tuple(row.object_ref for row in decl.identities)

        used_teamwork = bool(effect.get("used_teamwork", False))
        raw_tapped = effect.get("tapped_refs") or ()
        tapped_refs = tuple(str(x) for x in raw_tapped if x)
        return used_teamwork, tapped_refs

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_20_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_20_version for {CROSSOVER_COLLABORATION_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        used_teamwork, tapped_refs = self._resolve_teamwork(
            effect, context, actor, source_oid, source_ref
        )
        turn_seq = _current_turn_sequence(context)
        intent = CrossoverCollaborationIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            used_teamwork=used_teamwork,
            teamwork_threshold=CROSSOVER_TEAMWORK_THRESHOLD,
            tapped_refs=tapped_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": CROSSOVER_COLLABORATION_OP,
                    "p2_b5_20_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                    "used_teamwork": used_teamwork,
                    "teamwork_threshold": CROSSOVER_TEAMWORK_THRESHOLD,
                    "tapped_refs": list(tapped_refs),
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="impulse_exile_two_teamwork_treasure",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_20_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_20_version for {CROSSOVER_COLLABORATION_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        used_teamwork, tapped_refs = self._resolve_teamwork(
            effect, context, actor, source_oid, source_ref
        )
        turn_seq = _current_turn_sequence(context)
        intent = CrossoverCollaborationIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            used_teamwork=used_teamwork,
            teamwork_threshold=CROSSOVER_TEAMWORK_THRESHOLD,
            tapped_refs=tapped_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B5_20_CHOICE_HANDLERS = (
    ClaimTheKingdomLandfallChoiceHandler(),
    ClaimTheKingdomFourthPlanChoiceHandler(),
    CrossoverCollaborationChoiceHandler(),
)
