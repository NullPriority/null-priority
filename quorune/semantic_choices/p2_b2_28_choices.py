"""Stage B semantic choice handlers for P2 Bundle ``p2-b2-28`` (``p2-sb-41``).

Handlers:
- ``CavesOfAndrozaniCh23ChoiceHandler``: for each non-Saga permanent with
  counters, choose a counter on it and optionally put an additional counter of
  that kind on it.
- ``EleventhHourCh3ChoiceHandler``: target a creature to copy as a legendary
  Alien named Prisoner Zero.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from ..semantic_runtime.p2_b2_28_runtime import (
    CAVES_CH23_HANDLER_ID,
    CAVES_CH23_OP,
    CAVES_CH23_RUNTIME_DEPS,
    CAVES_NAME,
    CavesOfAndrozaniCh23Intent,
    ELEVENTH_HOUR_CH3_HANDLER_ID,
    ELEVENTH_HOUR_CH3_OP,
    ELEVENTH_HOUR_CH3_RUNTIME_DEPS,
    ELEVENTH_HOUR_NAME,
    EleventhHourCh3Intent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
    ScalarChoice,
)


def _reason_from_continuation(continuation: Any, default: str) -> str:
    frame = getattr(continuation, "semantic_frame", None)
    label = getattr(frame, "label", None) if frame is not None else None
    return str(label or default)


@dataclass(frozen=True, slots=True)
class CavesOfAndrozaniCh23ChoiceHandler:
    operation: str = CAVES_CH23_OP
    handler_id: str = CAVES_CH23_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1", "608.2c", "714.2")
    capability_dependencies: tuple[str, ...] = CAVES_CH23_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_28_version",
        "player",
        "_source_ref",
        "_queue",
        "_index",
        "_additions",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("CavesOfAndrozaniCh23Intent -> prepare/commit_counter_placements",)
    replay_fixture: str = "the-caves-of-androzani-ch23"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_41",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("The Caves of Androzani ch23 effect is malformed")
        queue = list(thaw_value(effect.get("_queue") or ()))
        index = effect.get("_index", 0)
        if type(index) is not int or index < 0:
            raise SemanticChoiceError("The Caves of Androzani ch23 index is invalid")
        if not queue or index >= len(queue):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No non-Saga permanents with counters to choose from.",
                ),
            )
        entry = queue[index]
        kinds = [str(k) for k in entry.get("kinds", ())]
        if not kinds:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No counters remain on this permanent.",
                ),
            )
        legal_values = tuple([f"add:{k}" for k in kinds] + ["decline"])
        name = str(entry.get("name") or entry.get("ref") or "permanent")
        ref = str(entry.get("ref") or "")
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{CAVES_NAME}: Choose a counter on {name} ({ref}) to add "
                    "an additional counter of that kind, or decline."
                ),
                choice=ScalarChoice(
                    field_name="value",
                    legal_values=legal_values,
                ),
                public_context=FrozenMap({
                    "permanent_ref": ref,
                    "permanent_name": name,
                    "index": index,
                    "total": len(queue),
                }),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "_queue": queue,
                "_index": index,
                "_additions": list(thaw_value(effect.get("_additions") or ())),
            }),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        player = effect.get("player")
        queue = list(thaw_value(effect.get("_queue") or ()))
        index = int(effect.get("_index", 0))
        additions = list(thaw_value(effect.get("_additions") or ()))
        if type(player) is not str or not (0 <= index < len(queue)):
            raise SemanticChoiceError("The Caves of Androzani ch23 continuation is invalid")
        entry = queue[index]
        kinds = {str(k) for k in entry.get("kinds", ())}
        legal_values = {f"add:{k}" for k in kinds} | {"decline"}
        value = response.get("value")
        if type(value) is not str or value not in legal_values:
            raise SemanticChoiceError(f"Choice {value!r} is not legal for {CAVES_NAME}")
        if value.startswith("add:"):
            counter_name = value[4:]
            additions.append([str(entry["ref"]), str(entry["lid"]), counter_name])
        next_index = index + 1
        if next_index < len(queue):
            next_effect = FrozenMap({
                "op": CAVES_CH23_OP,
                "p2_b2_28_version": effect.get("p2_b2_28_version", 1),
                "player": player,
                "_source_ref": str(effect.get("_source_ref") or continuation.stack_ref),
                "_queue": queue,
                "_index": next_index,
                "_additions": additions,
            })
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))
        intent = CavesOfAndrozaniCh23Intent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_ref=str(effect.get("_source_ref") or continuation.stack_ref),
            additions=tuple((str(r), str(lid), str(c)) for r, lid, c in additions),
            reason=_reason_from_continuation(continuation, CAVES_NAME),
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class EleventhHourCh3ChoiceHandler:
    operation: str = ELEVENTH_HOUR_CH3_OP
    handler_id: str = ELEVENTH_HOUR_CH3_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("111.1", "608.2c", "707.2", "707.9b", "714.2")
    capability_dependencies: tuple[str, ...] = ELEVENTH_HOUR_CH3_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_28_version",
        "player",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("EleventhHourCh3Intent -> create_tokens(copy_of, Prisoner Zero)",)
    replay_fixture: str = "the-eleventh-hour-ch3"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_41",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("The Eleventh Hour ch3 effect is malformed")
        legal_refs = tuple(sorted(candidates.keys()))
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No legal target creature on the battlefield to copy.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{ELEVENTH_HOUR_NAME}: Target a creature to copy as a "
                    "legendary Alien named Prisoner Zero."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({}),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "_candidates": FrozenMap(dict(candidates)),
            }),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("The Eleventh Hour ch3 continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one target creature")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal target for {ELEVENTH_HOUR_NAME}")
        expected_lid = str(candidates[ref])
        intent = EleventhHourCh3Intent(
            actor=player,
            stack_ref=continuation.stack_ref,
            target_ref=ref,
            expected_logical_object_id=expected_lid,
            reason=_reason_from_continuation(continuation, ELEVENTH_HOUR_NAME),
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_28_CHOICE_HANDLERS: tuple[Any, ...] = (
    CavesOfAndrozaniCh23ChoiceHandler(),
    EleventhHourCh3ChoiceHandler(),
)

__all__ = [
    "CavesOfAndrozaniCh23ChoiceHandler",
    "EleventhHourCh3ChoiceHandler",
    "P2_B2_28_CHOICE_HANDLERS",
]
