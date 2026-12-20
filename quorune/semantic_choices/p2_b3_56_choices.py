"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-116``
(``p2-b3-56``).

1. ``KrarksThumbFlipReplacementChoiceHandler`` — Samples 2^k coins for a
   player controlling k Krark's Thumbs. Auto-continues when all flips match;
   prompts via ``ScalarChoice`` when both win and loss appear so the player
   chooses which flip index to keep (ignoring the rest).
2. ``MirrorMarchEtbTriggerChoiceHandler`` — Triggers when a nontoken creature
   controlled by the actor enters. Flips a coin (with Krark's Thumb
   replacement) until a flip is lost, prompting via ``ScalarChoice`` when a
   Krark's Thumb produces mixed outcomes, then emits
   ``MirrorMarchEtbTriggerIntent`` to create hasty token copies and schedule
   their delayed end-step exile.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_56_runtime import (
    KRARKS_THUMB_CAPABILITY,
    KRARKS_THUMB_HANDLER_ID,
    KRARKS_THUMB_NAME,
    KRARKS_THUMB_OP,
    MAX_MIRROR_MARCH_FLIPS,
    MIRROR_MARCH_CAPABILITY,
    MIRROR_MARCH_HANDLER_ID,
    MIRROR_MARCH_NAME,
    MIRROR_MARCH_OP,
    KrarksThumbFlipReplacementIntent,
    MirrorMarchEtbTriggerIntent,
    count_krarks_thumbs,
    is_nontoken_creature_controlled_by,
    resolve_krarks_thumb_choice,
    sample_coins_with_krarks_thumb,
    snapshot_creature_characteristics,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _get_seed(context: Any) -> Any:
    state = getattr(context, "state", None)
    cfg = getattr(state, "config", None) or getattr(context, "config", None)
    return getattr(cfg, "seed", 0)


def _find_card_by_ref(context: Any, ref: str | None) -> Any | None:
    if not ref:
        return None
    state = getattr(context, "state", None)
    if state is None:
        return None
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


def _parse_bool_tuple(raw: Any) -> tuple[bool, ...] | None:
    if raw is None:
        return None
    if isinstance(raw, (list, tuple)) and raw:
        return tuple(bool(x) for x in raw)
    return None


# ---------------------------------------------------------------------------
# 1. Krark's Thumb — coin flip replacement
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KrarksThumbFlipReplacementChoiceHandler:
    operation: str = KRARKS_THUMB_OP
    handler_id: str = KRARKS_THUMB_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.coin_flip_choice"
    rule_references: tuple[str, ...] = ("614.1a", "705.2")
    capability_dependencies: tuple[str, ...] = (KRARKS_THUMB_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_56_version",
        "_actor",
        "_source_ref",
        "_instruction_key",
        "_flips",
        "_thumb_count",
    )
    private_data: tuple[str, ...] = ("_flips",)
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "flip_count", "legal_indices")
    mutation_path: tuple[str, ...] = ("events",)
    replay_fixture: str = "krarks-thumb-flip-replacement"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_116",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_56_version") != 1:
            raise SemanticChoiceError("Krark's Thumb effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Krark's Thumb requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Krark's Thumb requires a valid source_ref")

        instruction_key = str(
            effect.get("_instruction_key")
            or effect.get("instruction_key")
            or f"p2_b3_56:krarks_thumb:{source_ref}"
        )

        explicit_flips = _parse_bool_tuple(effect.get("_flips"))
        if explicit_flips is not None:
            flips = explicit_flips
            thumb_count = int(effect.get("_thumb_count", 1))
        else:
            state = getattr(context, "state", None)
            if effect.get("_thumb_count") is not None:
                thumb_count = int(effect["_thumb_count"])
            elif state is not None:
                thumb_count = count_krarks_thumbs(state, actor)
            else:
                thumb_count = 1
            flips = sample_coins_with_krarks_thumb(
                seed=_get_seed(context),
                instruction_key=instruction_key,
                seat=actor,
                thumb_count=thumb_count,
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_instruction_key": instruction_key,
                "_flips": tuple(flips),
                "_thumb_count": thumb_count,
            }
        )

        # If all flips are identical (or only 1 coin), auto-continue with index 0.
        if len(set(flips)) <= 1:
            intent = KrarksThumbFlipReplacementIntent(
                actor=actor,
                source_ref=source_ref,
                instruction_key=instruction_key,
                flips=flips,
                kept_index=0,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="All coin flip outcomes match; no meaningful choice required.",
                ),
            )

        legal_indices = tuple(str(i) for i in range(len(flips)))
        summary = ", ".join(
            f"{i}: {'win' if won else 'lose'}" for i, won in enumerate(flips)
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{KRARKS_THUMB_NAME}: You flipped {len(flips)} coins "
                    f"({summary}). Choose which coin index to keep."
                ),
                choice=ScalarChoice(
                    field_name="kept_index",
                    legal_values=legal_indices,
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = continuation.get("_actor")
        source_ref = continuation.get("_source_ref")
        instruction_key = str(continuation.get("_instruction_key") or "")
        flips = _parse_bool_tuple(continuation.get("_flips"))
        if type(actor) is not str or not actor or type(source_ref) is not str or not source_ref or flips is None:
            raise SemanticChoiceError("Krark's Thumb continuation is missing required state")

        raw_choice = response.get("kept_index")
        if isinstance(raw_choice, bool) or raw_choice is None:
            raise SemanticChoiceError("Krark's Thumb requires a valid kept_index choice")
        try:
            kept_index = int(raw_choice)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(f"Invalid kept_index: {raw_choice!r}") from exc
        if not (0 <= kept_index < len(flips)):
            raise SemanticChoiceError(
                f"kept_index {kept_index} out of range for {len(flips)} flips"
            )

        resolve_krarks_thumb_choice(flips, kept_index)
        intent = KrarksThumbFlipReplacementIntent(
            actor=actor,
            source_ref=source_ref,
            instruction_key=instruction_key,
            flips=flips,
            kept_index=kept_index,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Mirror March — ETB coin-flip token copy trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MirrorMarchEtbTriggerChoiceHandler:
    operation: str = MIRROR_MARCH_OP
    handler_id: str = MIRROR_MARCH_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb_coin_flip_copy"
    rule_references: tuple[str, ...] = ("111.2", "603.2", "603.7", "705.1", "707.2")
    capability_dependencies: tuple[str, ...] = (MIRROR_MARCH_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_56_version",
        "_actor",
        "_source_ref",
        "_target_ref",
        "_instruction_key",
        "_thumb_count",
        "_flip_index",
        "_won_count",
        "_flip_records",
        "_pending_coins",
        "_token_characteristics",
    )
    private_data: tuple[str, ...] = ("_pending_coins",)
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "target_ref", "won_count")
    mutation_path: tuple[str, ...] = ("zones.battlefield", "annotations")
    replay_fixture: str = "mirror-march-etb-trigger"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_116",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_56_version") != 1:
            raise SemanticChoiceError("Mirror March effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Mirror March requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Mirror March requires a valid source_ref")

        target_ref = str(
            effect.get("_target_ref")
            or effect.get("target_ref")
            or effect.get("entering_ref")
            or ""
        )
        instruction_key = str(
            effect.get("_instruction_key")
            or effect.get("instruction_key")
            or f"p2_b3_56:mirror_march:{source_ref}:{target_ref}"
        )

        raw_chars = effect.get("_token_characteristics")
        if raw_chars is not None:
            chars_tuple = tuple((str(k), v) for k, v in (dict(raw_chars).items() if isinstance(raw_chars, Mapping) else raw_chars))
        else:
            target = _find_card_by_ref(context, target_ref)
            if target is None or not is_nontoken_creature_controlled_by(context, target, actor):
                intent = MirrorMarchEtbTriggerIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_creature_ref=target_ref,
                    won_count=0,
                    flip_records=(),
                    token_characteristics=(),
                    instruction_key=instruction_key,
                    thumb_count=0,
                    reason="Mirror March skipped (not a nontoken creature you control)",
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="Entering permanent is not a nontoken creature you control.",
                    ),
                )
            chars_dict = snapshot_creature_characteristics(context, target)
            chars_tuple = tuple(sorted(chars_dict.items()))

        state = getattr(context, "state", None)
        if effect.get("_thumb_count") is not None:
            thumb_count = int(effect["_thumb_count"])
        elif state is not None:
            thumb_count = count_krarks_thumbs(state, actor)
        else:
            thumb_count = 0

        flip_index = int(effect.get("_flip_index", 0))
        won_count = int(effect.get("_won_count", 0))
        records: list[tuple[str, Any]] = [
            tuple(r) if isinstance(r, tuple) else tuple(sorted(dict(r).items()))
            for r in (effect.get("_flip_records") or ())
        ]
        seed = _get_seed(context)

        while flip_index < MAX_MIRROR_MARCH_FLIPS:
            coins = sample_coins_with_krarks_thumb(
                seed=seed,
                instruction_key=f"{instruction_key}|flip:{flip_index}",
                seat=actor,
                thumb_count=thumb_count,
            )
            if len(coins) > 1 and True in coins and False in coins:
                # Player chooses whether to keep a win or a loss.
                continuation = FrozenMap(
                    {
                        **dict(effect),
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_target_ref": target_ref,
                        "_instruction_key": instruction_key,
                        "_thumb_count": thumb_count,
                        "_flip_index": flip_index,
                        "_won_count": won_count,
                        "_flip_records": tuple(records),
                        "_pending_coins": coins,
                        "_token_characteristics": chars_tuple,
                    }
                )
                return SemanticChoicePreparation(
                    request=SemanticChoiceRequest(
                        prompt=(
                            f"{MIRROR_MARCH_NAME} ({KRARKS_THUMB_NAME}): "
                            f"Flip #{flip_index + 1} produced mixed outcomes. "
                            "Choose whether to keep a win or a lose."
                        ),
                        choice=ScalarChoice(
                            field_name="keep_outcome",
                            legal_values=("win", "lose"),
                        ),
                    ),
                    continuation_effect=continuation,
                )

            won = bool(coins[0])
            ignored = tuple(range(1, len(coins)))
            records.append(
                tuple(
                    sorted(
                        {
                            "flip_index": flip_index,
                            "coins": list(coins),
                            "kept_index": 0,
                            "ignored_indices": list(ignored),
                            "won": won,
                            "thumb_count": thumb_count,
                        }.items()
                    )
                )
            )
            if won:
                won_count += 1
                flip_index += 1
            else:
                break

        intent = MirrorMarchEtbTriggerIntent(
            actor=actor,
            source_ref=source_ref,
            target_creature_ref=target_ref,
            won_count=won_count,
            flip_records=tuple(records),
            token_characteristics=chars_tuple,
            instruction_key=instruction_key,
            thumb_count=thumb_count,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_target_ref": target_ref,
                    "_instruction_key": instruction_key,
                    "_thumb_count": thumb_count,
                    "_flip_index": flip_index,
                    "_won_count": won_count,
                    "_flip_records": tuple(records),
                    "_token_characteristics": chars_tuple,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"Mirror March resolved {won_count} won flip(s).",
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        outcome = response.get("keep_outcome")
        if outcome not in ("win", "lose"):
            raise SemanticChoiceError(
                f"Mirror March keep_outcome must be 'win' or 'lose', got {outcome!r}"
            )

        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        target_ref = str(continuation["_target_ref"])
        instruction_key = str(continuation["_instruction_key"])
        thumb_count = int(continuation["_thumb_count"])
        flip_index = int(continuation["_flip_index"])
        won_count = int(continuation["_won_count"])
        chars_tuple = tuple(continuation["_token_characteristics"])
        coins = _parse_bool_tuple(continuation.get("_pending_coins"))
        if coins is None:
            raise SemanticChoiceError("Mirror March continuation is missing pending coins")

        want_win = outcome == "win"
        try:
            kept_index = coins.index(want_win)
        except ValueError as exc:
            raise SemanticChoiceError(
                f"Chosen outcome {outcome!r} is not present in pending coins"
            ) from exc
        won, ignored = resolve_krarks_thumb_choice(coins, kept_index)

        records = list(continuation.get("_flip_records") or ())
        records.append(
            tuple(
                sorted(
                    {
                        "flip_index": flip_index,
                        "coins": list(coins),
                        "kept_index": kept_index,
                        "ignored_indices": list(ignored),
                        "won": won,
                        "thumb_count": thumb_count,
                    }.items()
                )
            )
        )

        if won and flip_index + 1 < MAX_MIRROR_MARCH_FLIPS:
            next_effect = dict(continuation)
            next_effect.pop("_pending_coins", None)
            next_effect["_flip_index"] = flip_index + 1
            next_effect["_won_count"] = won_count + 1
            next_effect["_flip_records"] = tuple(records)
            return SemanticChoiceCompletion(prepend_effects=(FrozenMap(next_effect),))

        final_won = won_count + (1 if won else 0)
        intent = MirrorMarchEtbTriggerIntent(
            actor=actor,
            source_ref=source_ref,
            target_creature_ref=target_ref,
            won_count=final_won,
            flip_records=tuple(records),
            token_characteristics=chars_tuple,
            instruction_key=instruction_key,
            thumb_count=thumb_count,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B3_56_CHOICE_HANDLERS = (
    KrarksThumbFlipReplacementChoiceHandler(),
    MirrorMarchEtbTriggerChoiceHandler(),
)


__all__ = [
    "KrarksThumbFlipReplacementChoiceHandler",
    "MirrorMarchEtbTriggerChoiceHandler",
    "P2_B3_56_CHOICE_HANDLERS",
]
