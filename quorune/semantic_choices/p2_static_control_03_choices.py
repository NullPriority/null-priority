"""Consolidated P2 Stage B choices module: p2_static_control_03_choices.

Bundles: p2_b2_02_choices, p2_b3_56_choices, p2_b5_23_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_static_control_05_runtime import (
    MED_KIT_ACTIVATE_HANDLER_ID,
    MED_KIT_ACTIVATE_OP,
    MED_KIT_MODES,
    MED_KIT_MODE_LABELS,
    MED_KIT_NAME,
    MED_KIT_RADAWAY_TARGET_HANDLER_ID,
    MED_KIT_RADAWAY_TARGET_OP,
    MED_KIT_RUNTIME_DEPS,
    MedKitResolveIntent,
    THREE_DOG_ATTACK_HANDLER_ID,
    THREE_DOG_ATTACK_OP,
    THREE_DOG_NAME,
    THREE_DOG_RUNTIME_DEPS,
    ThreeDogPayAndQueueReflexiveIntent,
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
from ..semantic_runtime.p2_static_control_11_runtime import (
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
from ..semantic_runtime.p2_static_control_02_runtime import (
    RESTORATIVE_CAPABILITY,
    RESTORATIVE_HANDLER_ID,
    RESTORATIVE_NAME,
    RESTORATIVE_OP,
    TEAM_UP_CAPABILITY,
    TEAM_UP_HANDLER_ID,
    TEAM_UP_NAME,
    TEAM_UP_OP,
    RestorativeTechniqueIntent,
    TerrificTeamUpIntent,
    _current_turn_sequence,
    legal_restorative_basic_lands_in_library,
    legal_restorative_creature_targets,
    legal_restorative_player_targets,
    legal_team_up_attacker_targets,
    legal_team_up_defender_targets,
)


# === p2_b2_02_choices ===
@dataclass(frozen=True, slots=True)
class MedKitModeChoiceHandler:
    operation: str = MED_KIT_ACTIVATE_OP
    handler_id: str = MED_KIT_ACTIVATE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("602.2", "700.2j")
    capability_dependencies: tuple[str, ...] = MED_KIT_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_02_version",
        "player",
        "_source_object_id",
        "_source_logical_object_id",
        "_unchosen_modes",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("MedKitResolveIntent", "prepend MedKitRadAwayTargetChoiceHandler")
    replay_fixture: str = "survivors-med-kit"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_17",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        unchosen = effect.get("_unchosen_modes")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or not isinstance(unchosen, (list, tuple))
        ):
            raise SemanticChoiceError("Survivor's Med Kit effect is malformed")
        legal = tuple(m for m in unchosen if isinstance(m, str) and m in MED_KIT_MODES)
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=f"All modes of {MED_KIT_NAME} have already been chosen.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{MED_KIT_NAME}: Choose one mode that hasn't been chosen.",
                choice=ScalarChoice("mode", legal_values=legal),
                public_context=FrozenMap(
                    {
                        "unchosen_modes": list(legal),
                        "labels": {m: MED_KIT_MODE_LABELS[m] for m in legal},
                    }
                ),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        unchosen = effect.get("_unchosen_modes")
        if type(player) is not str or player not in query.active_seats or not isinstance(unchosen, (list, tuple)):
            raise SemanticChoiceError("Survivor's Med Kit continuation is invalid")
        mode = response.get("mode")
        if type(mode) is not str or mode not in unchosen or mode not in MED_KIT_MODES:
            raise SemanticChoiceError(f"Mode {mode!r} is not an unchosen legal mode of {MED_KIT_NAME}")
        source_object_id = str(effect.get("_source_object_id") or "")
        source_logical_object_id = str(effect.get("_source_logical_object_id") or "")
        if mode == "radaway":
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": MED_KIT_RADAWAY_TARGET_OP,
                            "p2_b2_02_version": 1,
                            "player": player,
                            "_source_object_id": source_object_id,
                            "_source_logical_object_id": source_logical_object_id,
                        }
                    ),
                )
            )
        intent = MedKitResolveIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_object_id=source_object_id,
            source_logical_object_id=source_logical_object_id,
            mode=mode,
            target_player=None,
            reason=MED_KIT_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class MedKitRadAwayTargetChoiceHandler:
    operation: str = MED_KIT_RADAWAY_TARGET_OP
    handler_id: str = MED_KIT_RADAWAY_TARGET_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("115.6", "608.2b", "700.2j", "701.17a")
    capability_dependencies: tuple[str, ...] = MED_KIT_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_02_version",
        "player",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("MedKitResolveIntent(mode=radaway)",)
    replay_fixture: str = "survivors-med-kit-radaway"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_17",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("RadAway target effect is malformed")
        legal_players = tuple(sorted(context.query.active_seats))
        if not legal_players:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No active player to target with RadAway."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="RadAway: Choose target player to lose all rad counters.",
                choice=ScalarChoice("target_player", legal_values=legal_players),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("RadAway continuation is invalid")
        target_player = response.get("target_player")
        if type(target_player) is not str or target_player not in query.active_seats:
            raise SemanticChoiceError(f"Player {target_player!r} is not a legal target player for RadAway")
        intent = MedKitResolveIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_object_id=str(effect.get("_source_object_id") or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            mode="radaway",
            target_player=target_player,
            reason=f"{MED_KIT_NAME} — RadAway",
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class ThreeDogAttackChoiceHandler:
    operation: str = THREE_DOG_ATTACK_OP
    handler_id: str = THREE_DOG_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("303.4g", "508.3c", "603.12", "701.17a", "707.2")
    capability_dependencies: tuple[str, ...] = THREE_DOG_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_02_version",
        "player",
        "_three_dog_object_id",
        "_three_dog_logical_object_id",
        "_aura_candidates",
        "_can_pay_two",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ThreeDogPayAndQueueReflexiveIntent",)
    replay_fixture: str = "three-dog-galaxy-news-dj"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_17",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        candidates = effect.get("_aura_candidates")
        can_pay = bool(effect.get("_can_pay_two"))
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Three Dog attack effect is malformed")
        if not candidates or not can_pay:
            reason = (
                "No Aura you control is attached to Three Dog."
                if not candidates
                else "Cannot pay {2} for Three Dog, Galaxy News DJ."
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason=reason),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{THREE_DOG_NAME}: You may pay {{2}} and sacrifice an Aura attached to Three Dog. "
                    "When you do, create a token copy attached to each other attacking creature you control."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("battlefield",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                ),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        candidates = effect.get("_aura_candidates")
        if type(player) is not str or player not in query.active_seats or not isinstance(candidates, Mapping):
            raise SemanticChoiceError("Three Dog attack continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one Aura attached to Three Dog")
        if not selected:
            return SemanticChoiceCompletion()
        aura_ref = selected[0]
        if type(aura_ref) is not str or aura_ref not in candidates:
            raise SemanticChoiceError(f"Aura {aura_ref!r} is not attached to Three Dog or cannot be sacrificed")
        expected_logical = str(candidates[aura_ref])
        intent = ThreeDogPayAndQueueReflexiveIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            aura_ref=aura_ref,
            expected_aura_logical_id=expected_logical,
            three_dog_object_id=str(effect.get("_three_dog_object_id") or ""),
            three_dog_logical_object_id=str(effect.get("_three_dog_logical_object_id") or ""),
            reason=THREE_DOG_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_02_CHOICE_HANDLERS = (
    MedKitModeChoiceHandler(),
    MedKitRadAwayTargetChoiceHandler(),
    ThreeDogAttackChoiceHandler(),
)


# === p2_b3_56_choices ===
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


# === p2_b5_23_choices ===
def _extract_single_value(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, (list, tuple)):
        for item in response:
            val = _extract_single_value(item, field_name)
            if val:
                return val
        return ""
    if isinstance(response, Mapping):
        if response.get("decline") is True or response.get("skip") is True:
            return ""
        for key in (field_name, "target_ref", "selected_ref", "chosen_ref", "ref"):
            if key in response:
                return _extract_single_value(response[key], field_name)
        for key in ("target_refs", "selected_refs", "chosen_refs", "refs"):
            if key in response:
                return _extract_single_value(response[key], field_name)
        return ""
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        text = response.strip()
        return (text,) if text else ()
    if isinstance(response, (list, tuple)):
        out: list[str] = []
        for item in response:
            if item:
                val = str(item).strip()
                if val and val not in out:
                    out.append(val)
        return tuple(out)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_refs",
            "selected_refs",
            "chosen_refs",
            "refs",
        ):
            if key in response:
                return _extract_ref_tuple(response[key], field_name)
        return ()
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


# ---------------------------------------------------------------------------
# 1. Restorative Technique
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RestorativeTechniqueChoiceHandler:
    operation: str = RESTORATIVE_OP
    handler_id: str = RESTORATIVE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.gain_life_ramp_basic_tapped_counter"
    face_names: frozenset[str] = frozenset({RESTORATIVE_NAME})
    rule_references: tuple[str, ...] = (
        "115.1",
        "119.1",
        "122.1a",
        "608.2b",
        "701.19",
        "701.20",
    )
    capability_dependencies: tuple[str, ...] = (RESTORATIVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_23_version",
        "_actor",
        "_source_ref",
        "target_player",
        "target_creature_ref",
        "chosen_land_ref",
        "fail_to_find",
        "_creature_step_done",
        "_search_done",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_player",
        "legal_players",
        "legal_creatures",
        "legal_lands",
    )
    mutation_path: tuple[str, ...] = (
        "players.life",
        "cards.zone",
        "cards.tapped",
        "cards.counters",
        "players.zones.library",
    )
    replay_fixture: str = "restorative_technique_ramp_and_counter"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_203",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_23_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_23_version for Restorative Technique"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        target_player = str(effect.get("target_player") or "")
        target_creature_ref = str(effect.get("target_creature_ref") or "")
        chosen_land_ref = str(effect.get("chosen_land_ref") or "")
        fail_to_find = bool(effect.get("fail_to_find", False))
        creature_step_done = bool(
            effect.get("_creature_step_done", False) or target_creature_ref
        )
        search_done = bool(
            effect.get("_search_done", False) or chosen_land_ref or fail_to_find
        )

        legal_players = legal_restorative_player_targets(context, actor)
        if not target_player:
            if not legal_players:
                intent = RestorativeTechniqueIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_player="",
                    target_creature_ref="",
                    chosen_land_ref="",
                    fail_to_find=True,
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=None,
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="no_legal_players",
                        prepend_effects=(),
                    ),
                )
            choice = ScalarChoice(
                field_name="target_player",
                legal_values=legal_players,
                nonempty=True,
            )
            request = SemanticChoiceRequest(
                prompt=f"Choose target player for {RESTORATIVE_NAME}.",
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card_name": RESTORATIVE_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "legal_players": legal_players,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": RESTORATIVE_OP,
                        "p2_b5_23_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                    }
                ),
                auto_continue=None,
            )

        if target_player not in legal_players:
            raise SemanticChoiceError(
                f"Illegal player target for {RESTORATIVE_NAME}: {target_player}"
            )

        legal_creatures = legal_restorative_creature_targets(context, actor)
        if not creature_step_done:
            if not legal_creatures:
                creature_step_done = True
            else:
                choice = ObjectChoice(
                    field_name="target_creature_ref",
                    legal_refs=legal_creatures,
                    zones=("battlefield",),
                    minimum=0,
                    maximum=1,
                    distinct=True,
                )
                request = SemanticChoiceRequest(
                    prompt=f"Choose up to one target creature for {RESTORATIVE_NAME} (+1/+1 counter).",
                    choice=choice,
                    public_context=FrozenMap(
                        {
                            "card_name": RESTORATIVE_NAME,
                            "source_ref": source_ref,
                            "controller": actor,
                            "target_player": target_player,
                            "legal_creatures": legal_creatures,
                        }
                    ),
                )
                return SemanticChoicePreparation(
                    request=request,
                    continuation_effect=FrozenMap(
                        {
                            "op": RESTORATIVE_OP,
                            "p2_b5_23_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "target_player": target_player,
                            "_creature_step_done": True,
                        }
                    ),
                    auto_continue=None,
                )

        if target_creature_ref and target_creature_ref not in legal_creatures:
            raise SemanticChoiceError(
                f"Illegal creature target for {RESTORATIVE_NAME}: {target_creature_ref}"
            )

        legal_lands = legal_restorative_basic_lands_in_library(
            context, target_player
        )
        if not search_done:
            if not legal_lands:
                fail_to_find = True
                search_done = True
            else:
                choice = ObjectChoice(
                    field_name="chosen_land_ref",
                    legal_refs=legal_lands,
                    zones=("library",),
                    minimum=0,
                    maximum=1,
                    distinct=True,
                )
                request = SemanticChoiceRequest(
                    prompt=f"{target_player} may choose a basic land card for {RESTORATIVE_NAME}.",
                    choice=choice,
                    public_context=FrozenMap(
                        {
                            "card_name": RESTORATIVE_NAME,
                            "source_ref": source_ref,
                            "controller": actor,
                            "target_player": target_player,
                            "legal_lands": legal_lands,
                        }
                    ),
                )
                return SemanticChoicePreparation(
                    request=request,
                    continuation_effect=FrozenMap(
                        {
                            "op": RESTORATIVE_OP,
                            "p2_b5_23_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "target_player": target_player,
                            "target_creature_ref": target_creature_ref,
                            "_creature_step_done": True,
                            "_search_done": True,
                        }
                    ),
                    auto_continue=None,
                )

        if chosen_land_ref and chosen_land_ref not in legal_lands:
            raise SemanticChoiceError(
                f"Illegal basic land choice for {RESTORATIVE_NAME}: {chosen_land_ref}"
            )

        intent = RestorativeTechniqueIntent(
            actor=actor,
            source_ref=source_ref,
            target_player=target_player,
            target_creature_ref=target_creature_ref,
            chosen_land_ref=chosen_land_ref,
            fail_to_find=fail_to_find,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="all_targets_and_search_bound",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_23_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_23_version for Restorative Technique"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        target_player = str(effect.get("target_player") or "")
        target_creature_ref = str(effect.get("target_creature_ref") or "")
        chosen_land_ref = str(effect.get("chosen_land_ref") or "")
        fail_to_find = bool(effect.get("fail_to_find", False))
        creature_step_done = bool(effect.get("_creature_step_done", False))
        search_done = bool(effect.get("_search_done", False))

        if isinstance(response, Mapping):
            if not target_player and response.get("target_player"):
                target_player = str(response["target_player"]).strip()
            if not target_creature_ref and response.get("target_creature_ref"):
                target_creature_ref = _extract_single_value(
                    response, "target_creature_ref"
                )
            if not chosen_land_ref and response.get("chosen_land_ref"):
                chosen_land_ref = _extract_single_value(
                    response, "chosen_land_ref"
                )
            if response.get("fail_to_find") is True:
                fail_to_find = True
        elif response is not None:
            if not target_player:
                target_player = _extract_single_value(response, "target_player")
            elif not search_done and creature_step_done:
                chosen_land_ref = _extract_single_value(
                    response, "chosen_land_ref"
                )
            elif not creature_step_done:
                target_creature_ref = _extract_single_value(
                    response, "target_creature_ref"
                )

        legal_players = legal_restorative_player_targets(context, actor)
        if not target_player or target_player not in legal_players:
            raise SemanticChoiceError(
                f"Illegal or missing target player for {RESTORATIVE_NAME}: {target_player}"
            )

        legal_creatures = legal_restorative_creature_targets(context, actor)
        if target_creature_ref and target_creature_ref not in legal_creatures:
            raise SemanticChoiceError(
                f"Illegal creature target for {RESTORATIVE_NAME}: {target_creature_ref}"
            )

        legal_lands = legal_restorative_basic_lands_in_library(
            context, target_player
        )
        if chosen_land_ref and chosen_land_ref not in legal_lands:
            raise SemanticChoiceError(
                f"Illegal basic land choice for {RESTORATIVE_NAME}: {chosen_land_ref}"
            )

        intent = RestorativeTechniqueIntent(
            actor=actor,
            source_ref=source_ref,
            target_player=target_player,
            target_creature_ref=target_creature_ref,
            chosen_land_ref=chosen_land_ref,
            fail_to_find=bool(fail_to_find or not chosen_land_ref),
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Terrific Team-Up
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TerrificTeamUpChoiceHandler:
    operation: str = TEAM_UP_OP
    handler_id: str = TEAM_UP_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.pump_one_or_two_bite_target"
    face_names: frozenset[str] = frozenset({TEAM_UP_NAME})
    rule_references: tuple[str, ...] = (
        "115.1",
        "120.1",
        "202.3",
        "514.2",
        "601.2f",
        "608.2b",
        "613.4c",
    )
    capability_dependencies: tuple[str, ...] = (TEAM_UP_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_23_version",
        "_actor",
        "_source_ref",
        "attacker_refs",
        "defender_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_attackers",
        "legal_defenders",
    )
    mutation_path: tuple[str, ...] = (
        "cards.annotations",
        "cards.marked_damage",
        "players.stats",
    )
    replay_fixture: str = "terrific_team_up_pump_and_bite"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_203",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_23_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_23_version for Terrific Team-Up"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        legal_attackers = legal_team_up_attacker_targets(context, actor)
        legal_defenders = legal_team_up_defender_targets(context, actor)

        raw_attackers = effect.get("attacker_refs")
        attacker_refs = _extract_ref_tuple(raw_attackers, "attacker_refs")
        defender_ref = str(effect.get("defender_ref") or "")

        if not attacker_refs:
            if not legal_attackers:
                intent = TerrificTeamUpIntent(
                    actor=actor,
                    source_ref=source_ref,
                    attacker_refs=(),
                    defender_ref="",
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=None,
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="no_legal_attackers",
                        prepend_effects=(),
                    ),
                )
            choice = ObjectChoice(
                field_name="attacker_refs",
                legal_refs=legal_attackers,
                zones=("battlefield",),
                minimum=1,
                maximum=min(2, len(legal_attackers)),
                distinct=True,
            )
            request = SemanticChoiceRequest(
                prompt=f"Choose one or two target creatures you control for {TEAM_UP_NAME}.",
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card_name": TEAM_UP_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "legal_attackers": legal_attackers,
                        "legal_defenders": legal_defenders,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": TEAM_UP_OP,
                        "p2_b5_23_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "defender_ref": defender_ref,
                    }
                ),
                auto_continue=None,
            )

        if len(attacker_refs) > 2:
            raise SemanticChoiceError(
                f"Too many attackers chosen for {TEAM_UP_NAME}: {len(attacker_refs)}"
            )
        for ref in attacker_refs:
            if ref not in legal_attackers:
                raise SemanticChoiceError(
                    f"Illegal attacker target for {TEAM_UP_NAME}: {ref}"
                )

        if not defender_ref:
            if not legal_defenders:
                intent = TerrificTeamUpIntent(
                    actor=actor,
                    source_ref=source_ref,
                    attacker_refs=attacker_refs,
                    defender_ref="",
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=None,
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="no_legal_defenders",
                        prepend_effects=(),
                    ),
                )
            choice = ObjectChoice(
                field_name="defender_ref",
                legal_refs=legal_defenders,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            )
            request = SemanticChoiceRequest(
                prompt=f"Choose target creature an opponent controls for {TEAM_UP_NAME}.",
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card_name": TEAM_UP_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "attacker_refs": attacker_refs,
                        "legal_defenders": legal_defenders,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": TEAM_UP_OP,
                        "p2_b5_23_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "attacker_refs": attacker_refs,
                    }
                ),
                auto_continue=None,
            )

        if defender_ref not in legal_defenders:
            raise SemanticChoiceError(
                f"Illegal defender target for {TEAM_UP_NAME}: {defender_ref}"
            )

        intent = TerrificTeamUpIntent(
            actor=actor,
            source_ref=source_ref,
            attacker_refs=attacker_refs,
            defender_ref=defender_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="all_targets_bound",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_23_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_23_version for Terrific Team-Up"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        legal_attackers = legal_team_up_attacker_targets(context, actor)
        legal_defenders = legal_team_up_defender_targets(context, actor)

        attacker_refs = _extract_ref_tuple(
            effect.get("attacker_refs"), "attacker_refs"
        )
        defender_ref = str(effect.get("defender_ref") or "")

        if isinstance(response, Mapping):
            if not attacker_refs and response.get("attacker_refs") is not None:
                attacker_refs = _extract_ref_tuple(response, "attacker_refs")
            if not defender_ref and response.get("defender_ref") is not None:
                defender_ref = _extract_single_value(response, "defender_ref")
        elif response is not None:
            if not attacker_refs:
                attacker_refs = _extract_ref_tuple(response, "attacker_refs")
            elif not defender_ref:
                defender_ref = _extract_single_value(response, "defender_ref")

        if not attacker_refs or len(attacker_refs) > 2:
            raise SemanticChoiceError(
                f"{TEAM_UP_NAME} requires 1 or 2 attacker targets, got {len(attacker_refs)}"
            )
        for ref in attacker_refs:
            if ref not in legal_attackers:
                raise SemanticChoiceError(
                    f"Illegal attacker target for {TEAM_UP_NAME}: {ref}"
                )
        if defender_ref and defender_ref not in legal_defenders:
            raise SemanticChoiceError(
                f"Illegal defender target for {TEAM_UP_NAME}: {defender_ref}"
            )

        intent = TerrificTeamUpIntent(
            actor=actor,
            source_ref=source_ref,
            attacker_refs=attacker_refs,
            defender_ref=defender_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_23_CHOICE_HANDLERS = (
    RestorativeTechniqueChoiceHandler(),
    TerrificTeamUpChoiceHandler(),
)


__all__ = [
    "MedKitModeChoiceHandler",
    "MedKitRadAwayTargetChoiceHandler",
    "P2_B2_02_CHOICE_HANDLERS",
    "ThreeDogAttackChoiceHandler",
    "KrarksThumbFlipReplacementChoiceHandler",
    "MirrorMarchEtbTriggerChoiceHandler",
    "P2_B3_56_CHOICE_HANDLERS",
]
