"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-137`` (``p2-b4-17``).

1. ``RideTheAvalancheChoiceHandler`` — Presents a single-option confirmation
   choice (casting and resolving Ride the Avalanche requires no target) whose
   completion emits ``RideTheAvalancheIntent``.

2. ``RideTheAvalancheTriggerChoiceHandler`` — Prompts the controller via
   optional ``ObjectChoice`` to choose up to one target creature on the
   battlefield to receive X +1/+1 counters (auto-continues cleanly if there
   are no creatures on the battlefield).

3. ``SongOfInspirationChoiceHandler`` — Prompts the controller via optional
   ``ObjectChoice`` to choose up to two target permanent cards in their
   graveyard (or presents a single-option confirmation when targets are
   pre-bound or the graveyard has no permanent cards so the d20 roll still
   runs). Rolls a deterministic d20 (respecting optional integer
   ``_d20_override``) and emits ``SongOfInspirationIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_17_runtime import (
    RIDE_THE_AVALANCHE_HANDLER_ID,
    RIDE_THE_AVALANCHE_NAME,
    RIDE_THE_AVALANCHE_OP,
    RIDE_THE_AVALANCHE_TRIGGER_HANDLER_ID,
    RIDE_THE_AVALANCHE_TRIGGER_OP,
    RideTheAvalancheIntent,
    RideTheAvalancheTriggerIntent,
    SONG_OF_INSPIRATION_HANDLER_ID,
    SONG_OF_INSPIRATION_NAME,
    SONG_OF_INSPIRATION_OP,
    SongOfInspirationIntent,
    battlefield_creature_refs,
    deterministic_d20_roll,
    graveyard_permanent_refs,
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


def _extract_actor_and_ids(effect: Mapping[str, Any], card_name: str) -> tuple[str, str, str]:
    actor = effect.get("_actor") or effect.get("player")
    if type(actor) is not str or not actor:
        raise SemanticChoiceError(f"{card_name} requires a valid controller")
    source_object_id = str(
        effect.get("_source_object_id")
        or effect.get("_stack_ref")
        or card_name.lower().replace(" ", "-")
    )
    stack_ref = str(effect.get("_stack_ref") or source_object_id)
    return actor, source_object_id, stack_ref


def _extract_d20_roll(
    effect: Mapping[str, Any],
    context: Any,
    *,
    source_object_id: str,
    stack_ref: str,
) -> int:
    override = effect.get("_d20_override")
    if override is not None:
        if type(override) is not int or not (1 <= override <= 20):
            raise SemanticChoiceError(
                "Song of Inspiration _d20_override must be an integer between 1 and 20"
            )
        return override
    query = getattr(context, "query", context)
    return deterministic_d20_roll(
        query,
        source_object_id=source_object_id,
        stack_ref=stack_ref,
    )


def _unwrap_continuation_effect(continuation: Any) -> Mapping[str, Any]:
    return continuation.effect if hasattr(continuation, "effect") else continuation


# ---------------------------------------------------------------------------
# 1a. Ride the Avalanche (spell resolution)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RideTheAvalancheChoiceHandler:
    operation: str = RIDE_THE_AVALANCHE_OP
    handler_id: str = RIDE_THE_AVALANCHE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("400.7", "603.7", "603.7a", "702.8")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b4_17_version",
        "player",
        "_actor",
        "_source_object_id",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt",)
    mutation_path: tuple[str, ...] = ("RideTheAvalancheIntent",)
    replay_fixture: str = "ride-the-avalanche"
    test_modules: tuple[str, ...] = ()

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_17_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_17_version for Ride the Avalanche")
        actor, source_object_id, stack_ref = _extract_actor_and_ids(effect, RIDE_THE_AVALANCHE_NAME)
        cont = dict(effect)
        cont["_actor"] = actor
        cont["_source_object_id"] = source_object_id
        cont["_stack_ref"] = stack_ref
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{RIDE_THE_AVALANCHE_NAME}: Confirm resolving (your next spell this turn "
                    "can be cast as though it had flash and triggers +X/+X counters)."
                ),
                choice=ScalarChoice(
                    field_name="confirm",
                    legal_values=("resolve",),
                    value_type="string",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": RIDE_THE_AVALANCHE_NAME,
                        "actor": actor,
                        "source_object_id": source_object_id,
                        "stack_ref": stack_ref,
                    }
                ),
            ),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        if response.get("confirm") != "resolve":
            raise SemanticChoiceError("Ride the Avalanche confirmation requires confirm='resolve'")
        effect = _unwrap_continuation_effect(continuation)
        actor, source_object_id, stack_ref = _extract_actor_and_ids(effect, RIDE_THE_AVALANCHE_NAME)
        intent = RideTheAvalancheIntent(
            actor=actor,
            source_object_id=source_object_id,
            stack_ref=stack_ref,
            reason=f"{RIDE_THE_AVALANCHE_NAME} resolution",
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 1b. Ride the Avalanche (delayed trigger)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RideTheAvalancheTriggerChoiceHandler:
    operation: str = RIDE_THE_AVALANCHE_TRIGGER_OP
    handler_id: str = RIDE_THE_AVALANCHE_TRIGGER_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.7", "603.7a", "122.1a")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b4_17_version",
        "player",
        "_actor",
        "_source_object_id",
        "_stack_ref",
        "_spell_object_id",
        "_mana_value",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "current_player",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("RideTheAvalancheTriggerIntent",)
    replay_fixture: str = "ride-the-avalanche-trigger"
    test_modules: tuple[str, ...] = ()

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_17_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_17_version for Ride the Avalanche trigger")
        actor, source_object_id, stack_ref = _extract_actor_and_ids(effect, RIDE_THE_AVALANCHE_NAME)
        mana_value = effect.get("_mana_value", 0)
        if type(mana_value) is not int or mana_value < 0:
            raise SemanticChoiceError(
                "Ride the Avalanche trigger _mana_value must be a nonnegative integer"
            )

        query = getattr(context, "query", context)
        candidates = battlefield_creature_refs(query)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="No creatures on the battlefield for Ride the Avalanche delayed trigger",
                    prepend_effects=(),
                ),
                continuation_effect=None,
            )

        cont = dict(effect)
        cont["_actor"] = actor
        cont["_source_object_id"] = source_object_id
        cont["_stack_ref"] = stack_ref
        cont["_mana_value"] = mana_value
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{RIDE_THE_AVALANCHE_NAME}: Choose up to one target creature "
                    f"to get {mana_value} +1/+1 counter(s)."
                ),
                choice=ObjectChoice(
                    field_name="target_refs",
                    legal_refs=candidates,
                    zones=("battlefield",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    distinct=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": RIDE_THE_AVALANCHE_NAME,
                        "actor": actor,
                        "source_object_id": source_object_id,
                        "stack_ref": stack_ref,
                        "mana_value": mana_value,
                    }
                ),
            ),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = _unwrap_continuation_effect(continuation)
        actor, source_object_id, stack_ref = _extract_actor_and_ids(effect, RIDE_THE_AVALANCHE_NAME)
        mana_value = effect.get("_mana_value", 0)
        if type(mana_value) is not int or mana_value < 0:
            raise SemanticChoiceError(
                "Ride the Avalanche trigger _mana_value must be a nonnegative integer"
            )

        raw_refs = response.get("target_refs")
        if raw_refs is None:
            chosen: tuple[str, ...] = ()
        elif isinstance(raw_refs, str):
            chosen = (raw_refs,) if raw_refs else ()
        elif isinstance(raw_refs, (list, tuple)):
            chosen = tuple(str(r) for r in raw_refs if r)
        else:
            raise SemanticChoiceError("Ride the Avalanche trigger response target_refs is malformed")

        if len(chosen) > 1:
            raise SemanticChoiceError("Ride the Avalanche trigger allows at most one target creature")
        legal = set(battlefield_creature_refs(query))
        for ref in chosen:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature target {ref!r} for Ride the Avalanche trigger"
                )

        intent = RideTheAvalancheTriggerIntent(
            actor=actor,
            source_object_id=source_object_id,
            stack_ref=stack_ref,
            target_ref=chosen[0] if chosen else None,
            mana_value=mana_value,
            reason=f"{RIDE_THE_AVALANCHE_NAME} delayed trigger",
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Song of Inspiration
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SongOfInspirationChoiceHandler:
    operation: str = SONG_OF_INSPIRATION_OP
    handler_id: str = SONG_OF_INSPIRATION_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("110.4a", "608.2b", "706.1", "706.2")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b4_17_version",
        "player",
        "_actor",
        "_source_object_id",
        "_stack_ref",
        "_target_refs",
        "_d20_roll",
        "_d20_override",
        "_mode",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "current_player",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("SongOfInspirationIntent",)
    replay_fixture: str = "song-of-inspiration"
    test_modules: tuple[str, ...] = ()

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_17_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_17_version for Song of Inspiration")
        actor, source_object_id, stack_ref = _extract_actor_and_ids(effect, SONG_OF_INSPIRATION_NAME)
        d20_roll = _extract_d20_roll(
            effect,
            context,
            source_object_id=source_object_id,
            stack_ref=stack_ref,
        )

        query = getattr(context, "query", context)
        prebound = effect.get("_target_refs")
        if prebound is not None:
            if not isinstance(prebound, (list, tuple)) or len(prebound) > 2:
                raise SemanticChoiceError("Song of Inspiration prebound _target_refs is malformed")
            refs = tuple(str(r) for r in prebound if r)
            cont = dict(effect)
            cont["_actor"] = actor
            cont["_source_object_id"] = source_object_id
            cont["_stack_ref"] = stack_ref
            cont["_target_refs"] = refs
            cont["_d20_roll"] = d20_roll
            cont["_mode"] = "confirm"
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{SONG_OF_INSPIRATION_NAME}: Confirm resolving with {len(refs)} "
                        "targeted permanent card(s) in your graveyard."
                    ),
                    choice=ScalarChoice(
                        field_name="confirm",
                        legal_values=("resolve",),
                        value_type="string",
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": SONG_OF_INSPIRATION_NAME,
                            "actor": actor,
                            "source_object_id": source_object_id,
                            "stack_ref": stack_ref,
                            "target_refs": refs,
                        }
                    ),
                ),
                continuation_effect=FrozenMap(cont),
            )

        candidates = graveyard_permanent_refs(query, actor)
        if not candidates:
            cont = dict(effect)
            cont["_actor"] = actor
            cont["_source_object_id"] = source_object_id
            cont["_stack_ref"] = stack_ref
            cont["_target_refs"] = ()
            cont["_d20_roll"] = d20_roll
            cont["_mode"] = "confirm"
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{SONG_OF_INSPIRATION_NAME}: No permanent cards in your graveyard; "
                        "confirm rolling a d20."
                    ),
                    choice=ScalarChoice(
                        field_name="confirm",
                        legal_values=("resolve",),
                        value_type="string",
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": SONG_OF_INSPIRATION_NAME,
                            "actor": actor,
                            "source_object_id": source_object_id,
                            "stack_ref": stack_ref,
                            "target_refs": (),
                        }
                    ),
                ),
                continuation_effect=FrozenMap(cont),
            )

        cont = dict(effect)
        cont["_actor"] = actor
        cont["_source_object_id"] = source_object_id
        cont["_stack_ref"] = stack_ref
        cont["_d20_roll"] = d20_roll
        cont["_mode"] = "select"
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{SONG_OF_INSPIRATION_NAME}: Choose up to two target permanent cards "
                    "in your graveyard."
                ),
                choice=ObjectChoice(
                    field_name="target_refs",
                    legal_refs=candidates,
                    zones=("graveyard",),
                    minimum=0,
                    maximum=min(2, len(candidates)),
                    optional=True,
                    distinct=True,
                    owner_relation="self",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": SONG_OF_INSPIRATION_NAME,
                        "actor": actor,
                        "source_object_id": source_object_id,
                        "stack_ref": stack_ref,
                    }
                ),
            ),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = _unwrap_continuation_effect(continuation)
        actor, source_object_id, stack_ref = _extract_actor_and_ids(effect, SONG_OF_INSPIRATION_NAME)
        d20_roll = effect.get("_d20_roll")
        if type(d20_roll) is not int or not (1 <= d20_roll <= 20):
            d20_roll = _extract_d20_roll(
                effect,
                query,
                source_object_id=source_object_id,
                stack_ref=stack_ref,
            )

        mode = effect.get("_mode")
        if mode == "confirm":
            if response.get("confirm") != "resolve":
                raise SemanticChoiceError("Song of Inspiration confirmation requires confirm='resolve'")
            raw_pre = effect.get("_target_refs", ())
            chosen = tuple(str(r) for r in raw_pre if r)
        else:
            raw_refs = response.get("target_refs")
            if raw_refs is None:
                chosen = ()
            elif isinstance(raw_refs, str):
                chosen = (raw_refs,) if raw_refs else ()
            elif isinstance(raw_refs, (list, tuple)):
                chosen = tuple(str(r) for r in raw_refs if r)
            else:
                raise SemanticChoiceError("Song of Inspiration response target_refs is malformed")

            if len(chosen) > 2:
                raise SemanticChoiceError(
                    "Song of Inspiration allows at most two target permanent cards"
                )
            if len(chosen) != len(set(chosen)):
                raise SemanticChoiceError("Song of Inspiration targets must be distinct")
            legal = set(graveyard_permanent_refs(query, actor))
            for ref in chosen:
                if ref not in legal:
                    raise SemanticChoiceError(
                        f"Illegal graveyard permanent target {ref!r} for Song of Inspiration"
                    )

        intent = SongOfInspirationIntent(
            actor=actor,
            source_object_id=source_object_id,
            stack_ref=stack_ref,
            target_refs=chosen,
            d20_roll=d20_roll,
            reason=f"{SONG_OF_INSPIRATION_NAME} resolution",
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B4_17_CHOICE_HANDLERS: tuple[Any, ...] = (
    RideTheAvalancheChoiceHandler(),
    RideTheAvalancheTriggerChoiceHandler(),
    SongOfInspirationChoiceHandler(),
)
