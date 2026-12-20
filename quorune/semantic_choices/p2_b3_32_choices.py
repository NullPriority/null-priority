"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-92``
(``p2-b3-32``).

1. ``AnrakyrAttackChoiceHandler`` — When Anrakyr the Traveller attacks,
   checks artifact cards owned by the controller in their hand or graveyard
   whose mana value is at most the controller's current life total (CR 119.4,
   X=0 per 2022-10-07 ruling). If any are eligible, prompts the controller
   with ``ObjectChoice(..., visibility="actor_private", minimum=0, maximum=1,
   optional=True)`` to optionally cast one by paying life equal to its mana
   value instead of its mana cost.
2. ``ChaosMutationChoiceHandler`` — Auto-continues with ``ChaosMutationIntent``
   to exile the bound target creatures controlled by different players and
   polymorph each controller's library in APNAP order.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_32_runtime import (
    ANRAKYR_CAPABILITY,
    ANRAKYR_HANDLER_ID,
    ANRAKYR_NAME,
    ANRAKYR_OP,
    AnrakyrCastArtifactIntent,
    CHAOS_MUTATION_CAPABILITY,
    CHAOS_MUTATION_HANDLER_ID,
    CHAOS_MUTATION_NAME,
    CHAOS_MUTATION_OP,
    ChaosMutationIntent,
    is_artifact_row,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _actor_life(query: Any, actor: str) -> int:
    life_fn = getattr(query, "life_total", None)
    if callable(life_fn):
        return int(life_fn(actor))
    player_life = getattr(query, "player_life", None)
    if isinstance(player_life, Mapping) and actor in player_life:
        return int(player_life[actor])
    life_map = getattr(query, "life", None)
    if isinstance(life_map, Mapping) and actor in life_map:
        return int(life_map[actor])
    state = getattr(query, "state", None)
    players = getattr(state, "players", None)
    if isinstance(players, Mapping) and actor in players:
        return int(getattr(players[actor], "life", 0))
    return 0


def _row_mv(row: Any) -> int:
    mv = getattr(row, "mana_value", None)
    if isinstance(mv, int) and mv >= 0:
        return mv
    cmc = getattr(row, "cmc", None)
    if isinstance(cmc, (int, float)) and cmc >= 0:
        return int(cmc)
    return 0


def _eligible_artifact_candidates(
    query: Any,
    actor: str,
) -> tuple[tuple[str, ...], dict[str, tuple[str, str | None]]]:
    life = _actor_life(query, actor)
    rows = query.objects(zones=("hand", "graveyard"), owner=actor)
    candidates: list[str] = []
    meta: dict[str, tuple[str, str | None]] = {}
    for row in rows:
        zone = str(getattr(row, "zone", "") or "")
        owner = getattr(row, "owner", None)
        if zone not in ("hand", "graveyard") or owner != actor:
            continue
        if not is_artifact_row(row):
            continue
        mv = _row_mv(row)
        if mv > life:
            continue
        ref = str(row.ref)
        logical_id = getattr(row, "logical_object_id", None)
        candidates.append(ref)
        meta[ref] = (zone, str(logical_id) if logical_id is not None else None)
    candidates.sort()
    return tuple(candidates), meta


# ---------------------------------------------------------------------------
# 1. Anrakyr the Traveller
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AnrakyrAttackChoiceHandler:
    operation: str = ANRAKYR_OP
    handler_id: str = ANRAKYR_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack_cast_artifact_pay_life"
    rule_references: tuple[str, ...] = ("118.9", "119.4", "508.1", "601.2", "603.2")
    capability_dependencies: tuple[str, ...] = (ANRAKYR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_32_version",
        "_actor",
        "_stack_ref",
        "_source_ref",
        "_candidates",
        "_candidate_meta",
    )
    private_data: tuple[str, ...] = ("_candidates", "_candidate_meta")
    projected_fields: tuple[str, ...] = ("card_name",)
    mutation_path: tuple[str, ...] = ("commit_resolving_cast", "pay_life_cost")
    replay_fixture: str = "anrakyr-the-traveller"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_92",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_32_version") != 1:
            raise SemanticChoiceError("Anrakyr the Traveller effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        stack_ref = effect.get("_stack_ref") or getattr(context, "stack_ref", None) or "anrakyr"
        source_ref = effect.get("_source_ref")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Anrakyr the Traveller requires a valid actor")

        candidates, meta = _eligible_artifact_candidates(context.query, actor)
        if not candidates:
            intent = AnrakyrCastArtifactIntent(
                actor=actor,
                stack_ref=str(stack_ref),
                card_ref=None,
                expected_logical_object_id=None,
                origin=None,
                source_ref=source_ref,
                reason=ANRAKYR_NAME,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=(
                        f"{ANRAKYR_NAME}: no eligible artifact card in hand or "
                        "graveyard with mana value at most current life total."
                    )
                ),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_stack_ref": str(stack_ref),
                "_source_ref": source_ref,
                "_candidates": candidates,
                "_candidate_meta": FrozenMap(meta),
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{ANRAKYR_NAME}: You may cast an artifact spell from your "
                    "hand or graveyard by paying life equal to its mana value "
                    "rather than paying its mana cost."
                ),
                choice=ObjectChoice(
                    "artifact",
                    candidates,
                    ("hand", "graveyard"),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": ANRAKYR_NAME,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        stack_ref = effect.get("_stack_ref")
        source_ref = effect.get("_source_ref")
        candidates = effect.get("_candidates")
        meta = effect.get("_candidate_meta")
        if (
            effect.get("p2_b3_32_version") != 1
            or type(actor) is not str
            or not actor
            or type(stack_ref) is not str
            or not stack_ref
            or not isinstance(candidates, (list, tuple))
            or not isinstance(meta, Mapping)
        ):
            raise SemanticChoiceError("Anrakyr the Traveller continuation is invalid")

        raw_selected = response.get("artifact", ())
        if raw_selected is None:
            raw_selected = ()
        if not isinstance(raw_selected, (list, tuple)) or len(raw_selected) > 1:
            raise SemanticChoiceError("Choose at most one artifact card to cast")

        if not raw_selected:
            return SemanticChoiceCompletion(
                intents=(
                    AnrakyrCastArtifactIntent(
                        actor=actor,
                        stack_ref=stack_ref,
                        card_ref=None,
                        expected_logical_object_id=None,
                        origin=None,
                        source_ref=source_ref,
                        reason=ANRAKYR_NAME,
                    ),
                )
            )

        selected = raw_selected[0]
        if type(selected) is not str or selected not in candidates:
            raise SemanticChoiceError(
                f"Object {selected!r} is not an eligible artifact card to cast"
            )
        entry = meta.get(selected)
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            raise SemanticChoiceError(f"Missing metadata for candidate {selected!r}")
        origin, logical_id = entry
        return SemanticChoiceCompletion(
            intents=(
                AnrakyrCastArtifactIntent(
                    actor=actor,
                    stack_ref=stack_ref,
                    card_ref=selected,
                    expected_logical_object_id=str(logical_id) if logical_id is not None else None,
                    origin=str(origin),
                    source_ref=source_ref,
                    reason=ANRAKYR_NAME,
                ),
            )
        )


# ---------------------------------------------------------------------------
# 2. Chaos Mutation
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChaosMutationChoiceHandler:
    operation: str = CHAOS_MUTATION_OP
    handler_id: str = CHAOS_MUTATION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_creatures_different_controllers_polymorph"
    rule_references: tuple[str, ...] = ("401.4", "608.2b", "701.10", "701.16")
    capability_dependencies: tuple[str, ...] = (CHAOS_MUTATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_32_version",
        "_actor",
        "_targets",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name",)
    mutation_path: tuple[str, ...] = ("move_card", "library_reorder")
    replay_fixture: str = "chaos-mutation"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_92",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_32_version") != 1:
            raise SemanticChoiceError("Chaos Mutation effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Chaos Mutation requires a valid actor")

        raw_targets = effect.get("_targets") or ()
        parsed_targets: list[tuple[str, str | None]] = []
        for row in raw_targets:
            if isinstance(row, (list, tuple)) and len(row) == 2:
                parsed_targets.append(
                    (str(row[0]), str(row[1]) if row[1] is not None else None)
                )
            else:
                parsed_targets.append((str(row), None))

        intent = ChaosMutationIntent(
            actor=actor,
            targets=tuple(parsed_targets),
            source_object_id=effect.get("_source_object_id"),
            source_logical_object_id=effect.get("_source_logical_object_id"),
            reason=CHAOS_MUTATION_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=(
                    f"{CHAOS_MUTATION_NAME}: exile target creatures controlled "
                    "by different players and polymorph each controller's library."
                )
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError("Chaos Mutation does not expect a completion response")


P2_B3_32_CHOICE_HANDLERS: tuple[Any, ...] = (
    AnrakyrAttackChoiceHandler(),
    ChaosMutationChoiceHandler(),
)

__all__ = [
    "AnrakyrAttackChoiceHandler",
    "ChaosMutationChoiceHandler",
    "P2_B3_32_CHOICE_HANDLERS",
]
