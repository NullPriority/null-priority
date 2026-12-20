"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-100``
(``p2-b3-40``).

1. ``GrellPhilosopherChoiceHandler`` — Grants all activated abilities of target
   artifact an opponent controls to each Horror you control until end of turn
   (with blue mana spendable as any color). Uses ``ObjectChoice`` when no
   target was pre-bound and at least one legal opponent artifact exists;
   otherwise auto-continues with the pre-bound target (or a clean no-op if
   no legal target exists).
2. ``HauntedOneTapChoiceHandler`` — Auto-continues the granted Background tap
   trigger by emitting ``HauntedOneTapBuffIntent`` (+2/+0 and undying until
   end of turn for the commander and other creatures you control sharing a
   creature type with it).
3. ``HauntedOneUndyingChoiceHandler`` — Auto-continues undying (CR 702.93a) by
   emitting ``HauntedOneUndyingReturnIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_40_runtime import (
    GRELL_PHILOSOPHER_CAPABILITY,
    GRELL_PHILOSOPHER_HANDLER_ID,
    GRELL_PHILOSOPHER_NAME,
    GRELL_PHILOSOPHER_OP,
    GrellPhilosopherGrantIntent,
    HAUNTED_ONE_CAPABILITY,
    HAUNTED_ONE_HANDLER_ID,
    HAUNTED_ONE_NAME,
    HAUNTED_ONE_TAP_OP,
    HAUNTED_ONE_UNDYING_HANDLER_ID,
    HAUNTED_ONE_UNDYING_OP,
    HauntedOneTapBuffIntent,
    HauntedOneUndyingReturnIntent,
    is_artifact_card,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _opponent_artifact_candidates(query: Any, actor: str) -> tuple[str, ...]:
    rows = query.objects(zones=("battlefield",))
    refs = [
        str(row.ref)
        for row in rows
        if getattr(row, "controller", None) != actor
        and not getattr(row, "phased_out", False)
        and is_artifact_card(row)
    ]
    return tuple(sorted(refs))


# ---------------------------------------------------------------------------
# 1. Grell Philosopher
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GrellPhilosopherChoiceHandler:
    operation: str = GRELL_PHILOSOPHER_OP
    handler_id: str = GRELL_PHILOSOPHER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.horrors_gain_artifact_abilities"
    rule_references: tuple[str, ...] = ("603.2", "608.2b", "611.2c", "613.1f", "613.6")
    capability_dependencies: tuple[str, ...] = (GRELL_PHILOSOPHER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_40_version",
        "_actor",
        "_target_artifact_ref",
        "_target_artifact_logical_id",
        "_source_object_id",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "target_artifact_ref")
    mutation_path: tuple[str, ...] = ("annotations",)
    replay_fixture: str = "grell-philosopher"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_100",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_40_version") != 1:
            raise SemanticChoiceError("Grell Philosopher effect version is invalid")
        actor = str(effect.get("_actor") or getattr(context, "controller", "") or "")
        if not actor:
            raise SemanticChoiceError("Grell Philosopher requires a controller")
        target_ref = effect.get("_target_artifact_ref")
        target_logical_id = effect.get("_target_artifact_logical_id")
        source_oid = effect.get("_source_object_id")

        if target_ref:
            intent = GrellPhilosopherGrantIntent(
                actor=actor,
                target_artifact_ref=str(target_ref),
                target_artifact_logical_id=(
                    str(target_logical_id) if target_logical_id is not None else None
                ),
                source_object_id=str(source_oid) if source_oid is not None else None,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=(
                        f"{GRELL_PHILOSOPHER_NAME}: grant activated abilities of target "
                        "artifact to each Horror you control until end of turn."
                    ),
                ),
            )

        candidates = _opponent_artifact_candidates(context.query, actor)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(),
                auto_continue=AutoContinue(
                    reason=f"{GRELL_PHILOSOPHER_NAME}: no legal opponent artifact targets.",
                ),
            )

        continuation = FrozenMap(
            {
                "op": GRELL_PHILOSOPHER_OP,
                "p2_b3_40_version": 1,
                "_actor": actor,
                "_target_artifact_ref": None,
                "_target_artifact_logical_id": None,
                "_source_object_id": source_oid,
                "_candidates": candidates,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{GRELL_PHILOSOPHER_NAME}: Choose target artifact an opponent controls "
                    "for your Horrors to copy its activated abilities until end of turn."
                ),
                choice=ObjectChoice(
                    "artifact",
                    candidates,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    visibility="actor_private",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": GRELL_PHILOSOPHER_NAME,
                        "source_object_id": source_oid,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        candidates = tuple(str(c) for c in (continuation.get("_candidates") or ()))
        raw_selection = response.get("artifact") if isinstance(response, Mapping) else response
        if isinstance(raw_selection, str):
            chosen = (raw_selection,)
        elif isinstance(raw_selection, (list, tuple)):
            chosen = tuple(str(s) for s in raw_selection)
        else:
            raise SemanticChoiceError("Grell Philosopher selection must be an artifact ref")
        if len(chosen) != 1 or chosen[0] not in candidates:
            raise SemanticChoiceError(
                f"Invalid artifact selection {chosen!r} for {GRELL_PHILOSOPHER_NAME}"
            )
        target_ref = chosen[0]
        target_logical_id: str | None = None
        for row in query.objects(zones=("battlefield",)):
            if str(row.ref) == target_ref:
                target_logical_id = getattr(row, "logical_object_id", None)
                break
        return SemanticChoiceCompletion(
            intents=(
                GrellPhilosopherGrantIntent(
                    actor=str(continuation["_actor"]),
                    target_artifact_ref=target_ref,
                    target_artifact_logical_id=target_logical_id,
                    source_object_id=(
                        str(continuation["_source_object_id"])
                        if continuation.get("_source_object_id") is not None
                        else None
                    ),
                ),
            )
        )


# ---------------------------------------------------------------------------
# 2. Haunted One — tap trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HauntedOneTapChoiceHandler:
    operation: str = HAUNTED_ONE_TAP_OP
    handler_id: str = HAUNTED_ONE_HANDLER_ID
    schema_version: int = 1
    family: str = "static.commander_tap_buff_undying"
    rule_references: tuple[str, ...] = ("603.2", "611.2c", "613.1f", "613.4c", "702.93")
    capability_dependencies: tuple[str, ...] = (HAUNTED_ONE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_40_version",
        "_actor",
        "_commander_object_id",
        "_commander_logical_id",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "commander_object_id")
    mutation_path: tuple[str, ...] = ("continuous_effects", "annotations")
    replay_fixture: str = "haunted-one-tap"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_100",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_40_version") != 1:
            raise SemanticChoiceError("Haunted One tap effect version is invalid")
        actor = str(effect.get("_actor") or getattr(context, "controller", "") or "")
        commander_oid = str(effect.get("_commander_object_id") or "")
        if not actor or not commander_oid:
            raise SemanticChoiceError(
                f"{HAUNTED_ONE_NAME} tap trigger requires actor and commander_object_id"
            )
        intent = HauntedOneTapBuffIntent(
            actor=actor,
            commander_object_id=commander_oid,
            commander_logical_id=effect.get("_commander_logical_id"),
            source_object_id=effect.get("_source_object_id"),
            source_logical_object_id=effect.get("_source_logical_object_id"),
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=(
                    f"{HAUNTED_ONE_NAME}: commander and creatures you control sharing a "
                    "creature type with it get +2/+0 and gain undying until end of turn."
                ),
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("HauntedOneTapChoiceHandler auto-continues and accepts no choice")


# ---------------------------------------------------------------------------
# 3. Haunted One — undying return trigger (CR 702.93a)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HauntedOneUndyingChoiceHandler:
    operation: str = HAUNTED_ONE_UNDYING_OP
    handler_id: str = HAUNTED_ONE_UNDYING_HANDLER_ID
    schema_version: int = 1
    family: str = "keyword.undying.return_with_counter"
    rule_references: tuple[str, ...] = ("702.93a", "400.7")
    capability_dependencies: tuple[str, ...] = (HAUNTED_ONE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_40_version",
        "_actor",
        "_card_object_id",
        "_card_logical_id",
        "_plus_one_counters_at_death",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_object_id", "plus_one_counters_at_death")
    mutation_path: tuple[str, ...] = ("move_card", "counters")
    replay_fixture: str = "haunted-one-undying"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_100",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_40_version") != 1:
            raise SemanticChoiceError("Haunted One undying effect version is invalid")
        actor = str(effect.get("_actor") or getattr(context, "controller", "") or "")
        card_oid = str(effect.get("_card_object_id") or "")
        if not actor or not card_oid:
            raise SemanticChoiceError("Undying trigger requires actor and card_object_id")
        intent = HauntedOneUndyingReturnIntent(
            actor=actor,
            card_object_id=card_oid,
            card_logical_id=effect.get("_card_logical_id"),
            plus_one_counters_at_death=int(effect.get("_plus_one_counters_at_death", 0)),
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="Undying: return creature with a +1/+1 counter if it had none on death.",
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            "HauntedOneUndyingChoiceHandler auto-continues and accepts no choice"
        )


P2_B3_40_CHOICE_HANDLERS = (
    GrellPhilosopherChoiceHandler(),
    HauntedOneTapChoiceHandler(),
    HauntedOneUndyingChoiceHandler(),
)

__all__ = [
    "GrellPhilosopherChoiceHandler",
    "HauntedOneTapChoiceHandler",
    "HauntedOneUndyingChoiceHandler",
    "P2_B3_40_CHOICE_HANDLERS",
]
