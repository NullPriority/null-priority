"""Stage B semantic choice handlers for Rampaging Yao Guai and Mirko, Obsessive Theorist."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..rules.p2_b1_w06 import (
    MIRKO_END_STEP_HANDLER_ID,
    MIRKO_END_STEP_OP,
    MIRKO_RUNTIME_DEPS,
    YAO_GUAI_ETB_HANDLER_ID,
    YAO_GUAI_ETB_OP,
    YAO_GUAI_RUNTIME_DEPS,
)
from ..semantic_runtime.p2_b1_w06_runtime import MirkoEndStepReanimateIntent
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _is_artifact_or_enchantment_row(row: Any) -> bool:
    types = {str(t).casefold() for t in row.types}
    return "artifact" in types or "enchantment" in types


def _row_mana_value(row: Any) -> int:
    raw = row.mana_value
    if type(raw) is int:
        return max(0, raw)
    if type(raw) is float:
        return max(0, int(raw))
    return 0


def _eligible_yao_guai_targets(query: Any, cast_x: int) -> FrozenMap:
    rows: dict[str, tuple[str, int]] = {}
    for row in query.objects(zones=("battlefield",)):
        if row.phased_out or not _is_artifact_or_enchantment_row(row):
            continue
        mv = _row_mana_value(row)
        if mv <= cast_x:
            rows[row.ref] = (row.logical_object_id, mv)
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class YaoGuaiEtbDestroyChoiceHandler:
    operation: str = YAO_GUAI_ETB_OP
    handler_id: str = YAO_GUAI_ETB_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("107.3", "202.3e", "603.2", "701.8")
    capability_dependencies: tuple[str, ...] = YAO_GUAI_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_w06_version",
        "player",
        "cast_x",
        "target_types",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "cast_x",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("destroy",)
    replay_fixture: str = "rampaging-yao-guai"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_01",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        cast_x = effect.get("cast_x")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(cast_x) is not int
            or cast_x < 0
        ):
            raise SemanticChoiceError("Rampaging Yao Guai ETB effect is malformed")
        candidates = _eligible_yao_guai_targets(context.query, cast_x)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=f"No legal artifact or enchantment with mana value {cast_x} or less to destroy.",
                ),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"Destroy any number of target artifacts and/or enchantments "
                    f"with total mana value {cast_x} or less."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=0,
                    maximum=len(legal_refs),
                    optional=True,
                ),
                public_context=FrozenMap({"cast_x": cast_x}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        cast_x = effect.get("cast_x")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(cast_x) is not int
            or cast_x < 0
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Rampaging Yao Guai continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)):
            raise SemanticChoiceError("Selected targets must be a sequence of card refs")
        seen: set[str] = set()
        total_mv = 0
        destroy_effects: list[FrozenMap] = []
        for ref in selected:
            if type(ref) is not str or not ref:
                raise SemanticChoiceError("Every selected target must be a nonempty ref string")
            if ref in seen:
                raise SemanticChoiceError(f"Duplicate target {ref!r}")
            seen.add(ref)
            if ref not in candidates:
                raise SemanticChoiceError(f"Target {ref!r} is not a legal artifact or enchantment candidate")
            row = query.object(ref, zones=("battlefield",))
            if row is None or row.phased_out or not _is_artifact_or_enchantment_row(row):
                continue
            expected_logical, _ = candidates[ref]
            if row.logical_object_id != expected_logical:
                continue
            total_mv += _row_mana_value(row)
            destroy_effects.append(FrozenMap({"op": "destroy", "card": ref}))
        if total_mv > cast_x:
            raise SemanticChoiceError(
                f"Selected targets have total mana value {total_mv}, exceeding X={cast_x}"
            )
        if not destroy_effects:
            return SemanticChoiceCompletion()
        return SemanticChoiceCompletion(prepend_effects=tuple(destroy_effects))


def _eligible_mirko_candidates(query: Any, player: str, mirko_power: int) -> FrozenMap:
    rows: dict[str, tuple[str, int]] = {}
    for row in query.objects(zones=("graveyard",), owner=player):
        types = {str(t).casefold() for t in row.types}
        if "creature" not in types:
            continue
        power = row.effective_power
        if type(power) is not int:
            continue
        if power < mirko_power:
            rows[row.ref] = (row.logical_object_id, power)
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class MirkoEndStepReanimateChoiceHandler:
    operation: str = MIRKO_END_STEP_OP
    handler_id: str = MIRKO_END_STEP_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1h", "603.2", "608.2h")
    capability_dependencies: tuple[str, ...] = MIRKO_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_w06_version",
        "player",
        "mirko_power",
        "optional",
        "counter",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "mirko_power",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent with EffectEntryCounter(finality)",)
    replay_fixture: str = "mirko-obsessive-theorist"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_01",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        mirko_power = effect.get("mirko_power")
        counter = str(effect.get("counter") or "finality")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(mirko_power) is not int
            or counter != "finality"
        ):
            raise SemanticChoiceError("Mirko end-step effect is malformed")
        candidates = _eligible_mirko_candidates(context.query, player, mirko_power)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=f"No creature card in your graveyard has power less than {mirko_power}.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"You may return target creature card with power less than {mirko_power} "
                    f"from your graveyard to the battlefield with a finality counter on it."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("graveyard",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                ),
                public_context=FrozenMap({"mirko_power": mirko_power}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        mirko_power = effect.get("mirko_power")
        counter = str(effect.get("counter") or "finality")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(mirko_power) is not int
            or counter != "finality"
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Mirko end-step continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one creature card from your graveyard")
        if not selected:
            return SemanticChoiceCompletion()
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Mirko reanimation target")
        expected_logical, _ = candidates[ref]
        row = query.object(ref, zones=("graveyard",))
        if (
            row is None
            or row.owner != player
            or row.logical_object_id != expected_logical
            or "creature" not in {str(t).casefold() for t in row.types}
            or type(row.effective_power) is not int
            or row.effective_power >= mirko_power
        ):
            return SemanticChoiceCompletion()
        intent = MirkoEndStepReanimateIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            card_ref=ref,
            expected_logical_object_id=expected_logical,
            counter=counter,
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else "Mirko, Obsessive Theorist"
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


__all__ = [
    "MirkoEndStepReanimateChoiceHandler",
    "YaoGuaiEtbDestroyChoiceHandler",
]
