"""Consolidated P2 Stage B choices module: mana_casting_01_choices.

Bundles: p2_b5_54_choices, p2_b6_14_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.mana_casting_06_runtime import (
    CRASHING_WAVE_CAPABILITY,
    CRASHING_WAVE_HANDLER_ID,
    CRASHING_WAVE_NAME,
    CRASHING_WAVE_OP,
    CRASHING_WAVE_STUN_HANDLER_ID,
    CRASHING_WAVE_STUN_OP,
    CRASHING_WAVE_STUN_TOTAL,
    CRASHING_WAVE_WATERBEND_CAPABILITY,
    CRASHING_WAVE_WATERBEND_HANDLER_ID,
    CRASHING_WAVE_WATERBEND_OP,
    FATAL_FISSURE_CAPABILITY,
    FATAL_FISSURE_EARTHBEND_AMOUNT,
    FATAL_FISSURE_EARTHBEND_HANDLER_ID,
    FATAL_FISSURE_EARTHBEND_OP,
    FATAL_FISSURE_HANDLER_ID,
    FATAL_FISSURE_NAME,
    FATAL_FISSURE_OP,
    CrashingWaveStunIntent,
    CrashingWaveTapIntent,
    CrashingWaveWaterbendIntent,
    FatalFissureEarthbendIntent,
    FatalFissureIntent,
    _current_turn_sequence,
    crashing_wave_recorded_x,
    legal_battlefield_creatures,
    legal_controlled_lands,
    legal_tapped_opponent_creatures,
    legal_waterbend_helpers,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import shared_extract_str_01e289f5 as _extract_str
from ..semantic_runtime.mana_casting_tenacious_brazen_runtime import (
    BRAZEN_BLADEMASTER_CAPABILITY,
    BRAZEN_BLADEMASTER_CHOICE_RESOLVE,
    BRAZEN_BLADEMASTER_HANDLER_ID,
    BRAZEN_BLADEMASTER_NAME,
    BRAZEN_BLADEMASTER_OP,
    TENACIOUS_UNDERDOG_BLITZ_CAPABILITY,
    TENACIOUS_UNDERDOG_BLITZ_DIE_HANDLER_ID,
    TENACIOUS_UNDERDOG_BLITZ_DIE_OP,
    TENACIOUS_UNDERDOG_BLITZ_HANDLER_ID,
    TENACIOUS_UNDERDOG_BLITZ_LIFE_COST,
    TENACIOUS_UNDERDOG_BLITZ_MANA_COST,
    TENACIOUS_UNDERDOG_BLITZ_OP,
    TENACIOUS_UNDERDOG_BLITZ_SAC_HANDLER_ID,
    TENACIOUS_UNDERDOG_BLITZ_SAC_OP,
    TENACIOUS_UNDERDOG_CHOICE_CAST,
    TENACIOUS_UNDERDOG_CHOICE_DECLINE,
    TENACIOUS_UNDERDOG_GY_BLITZ_CAPABILITY,
    TENACIOUS_UNDERDOG_GY_BLITZ_HANDLER_ID,
    TENACIOUS_UNDERDOG_GY_BLITZ_OP,
    TENACIOUS_UNDERDOG_NAME,
    BrazenBlademasterAttackIntent,
    TenaciousUnderdogBlitzCastIntent,
    TenaciousUnderdogBlitzDieIntent,
    TenaciousUnderdogBlitzSacIntent,
    _card_by_object_id_or_ref,
    brazen_blademaster_condition_met,
    can_cast_tenacious_underdog_with_blitz,
    count_controlled_artifacts,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# === p2_b5_54_choices ===
def _extract_refs(response: Any, *field_names: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(x) for x in response if x)
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                val = response[key]
                if val is None:
                    return ()
                if isinstance(val, str):
                    return (val,) if val else ()
                if isinstance(val, (list, tuple)):
                    return tuple(str(x) for x in val if x)
                return (str(val),)
        return ()
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _parse_int(value: Any, *, label: str, default: int = 0) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise SemanticChoiceError(f"Illegal {label}: {value!r}")
    try:
        parsed = int(value)
    except ValueError as exc:
        raise SemanticChoiceError(f"Illegal {label}: {value!r}") from exc
    if parsed < 0:
        raise SemanticChoiceError(f"{label} must be nonnegative: {parsed}")
    return parsed


def _parse_stun_distribution(
    source: Any,
    legal: tuple[str, ...],
    *,
    total: int = CRASHING_WAVE_STUN_TOTAL,
) -> tuple[tuple[str, int], ...]:
    legal_set = set(legal)
    counts: dict[str, int] = {}

    if isinstance(source, Mapping) and "stun_distribution" in source:
        raw_dist = source.get("stun_distribution")
        if not isinstance(raw_dist, Mapping):
            raise SemanticChoiceError("stun_distribution must be a mapping")
        for ref, cnt in raw_dist.items():
            ref_s = str(ref)
            if isinstance(cnt, bool) or not isinstance(cnt, int) or cnt < 0:
                raise SemanticChoiceError(f"Illegal stun counter count for {ref_s}: {cnt!r}")
            if cnt == 0:
                continue
            if ref_s not in legal_set:
                raise SemanticChoiceError(
                    f"Illegal tapped opponent creature for {CRASHING_WAVE_NAME}: {ref_s}"
                )
            counts[ref_s] = counts.get(ref_s, 0) + cnt
    elif isinstance(source, Mapping) and "target_refs" in source:
        refs = _extract_refs(source, "target_refs")
        for ref_s in refs:
            if ref_s not in legal_set:
                raise SemanticChoiceError(
                    f"Illegal tapped opponent creature for {CRASHING_WAVE_NAME}: {ref_s}"
                )
            counts[ref_s] = counts.get(ref_s, 0) + 1
    elif isinstance(source, Mapping) and "target_ref" in source:
        ref_s = _extract_str(source, "target_ref")
        if ref_s:
            if ref_s not in legal_set:
                raise SemanticChoiceError(
                    f"Illegal tapped opponent creature for {CRASHING_WAVE_NAME}: {ref_s}"
                )
            counts[ref_s] = total
    elif isinstance(source, (list, tuple)):
        for ref in source:
            ref_s = str(ref)
            if not ref_s:
                continue
            if ref_s not in legal_set:
                raise SemanticChoiceError(
                    f"Illegal tapped opponent creature for {CRASHING_WAVE_NAME}: {ref_s}"
                )
            counts[ref_s] = counts.get(ref_s, 0) + 1
    elif isinstance(source, str) and source:
        if source not in legal_set:
            raise SemanticChoiceError(
                f"Illegal tapped opponent creature for {CRASHING_WAVE_NAME}: {source}"
            )
        counts[source] = total

    actual_total = sum(counts.values())
    if actual_total != total:
        raise SemanticChoiceError(
            f"{CRASHING_WAVE_NAME} must distribute exactly {total} stun counters "
            f"(got {actual_total})"
        )
    return tuple(sorted(counts.items()))


def _stun_followup(
    *,
    actor: str,
    source_ref: str,
    stun_total: int,
    presupplied_dist: Any = None,
    presupplied_refs: Any = None,
) -> dict[str, Any]:
    followup: dict[str, Any] = {
        "op": CRASHING_WAVE_STUN_OP,
        "p2_b5_54_version": 1,
        "_actor": actor,
        "_source_ref": source_ref,
        "stun_counter_total": stun_total,
    }
    if presupplied_dist is not None:
        followup["stun_distribution"] = dict(presupplied_dist) if isinstance(presupplied_dist, Mapping) else presupplied_dist
    elif presupplied_refs is not None:
        followup["target_refs"] = list(presupplied_refs) if isinstance(presupplied_refs, (list, tuple)) else presupplied_refs
    return followup


# ---------------------------------------------------------------------------
# 1. Crashing Wave — waterbend {X} additional cost
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CrashingWaveWaterbendChoiceHandler:
    operation: str = CRASHING_WAVE_WATERBEND_OP
    handler_id: str = CRASHING_WAVE_WATERBEND_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.additional_cost.waterbend_x"
    rule_references: tuple[str, ...] = ("107.3a", "118.8", "701.67")
    capability_dependencies: tuple[str, ...] = (CRASHING_WAVE_WATERBEND_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_54_version",
        "_actor",
        "_source_ref",
        "x_value",
        "tapped_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "x_value",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.tapped",
        "players.stats",
    )
    replay_fixture: str = "crashing_wave_waterbend_x_cost"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_54_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_54_version for {CRASHING_WAVE_NAME} (waterbend)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_value = _parse_int(effect.get("x_value"), label="x_value", default=0)
        turn_seq = _current_turn_sequence(context)
        legal = legal_waterbend_helpers(context, actor)

        if "tapped_refs" in effect or x_value == 0 or not legal:
            tapped_refs = _extract_refs(effect, "tapped_refs") if "tapped_refs" in effect else ()
            if len(set(tapped_refs)) != len(tapped_refs):
                raise SemanticChoiceError(f"Duplicate waterbend helper refs for {CRASHING_WAVE_NAME}")
            if len(tapped_refs) > x_value:
                raise SemanticChoiceError(
                    f"Cannot tap more than X={x_value} permanents for waterbend"
                )
            legal_set = set(legal)
            for ref in tapped_refs:
                if ref not in legal_set:
                    raise SemanticChoiceError(
                        f"Illegal waterbend helper for {CRASHING_WAVE_NAME}: {ref}"
                    )
            intent = CrashingWaveWaterbendIntent(
                actor=actor,
                source_ref=source_ref,
                x_value=x_value,
                tapped_refs=tapped_refs,
                mana_paid=max(0, x_value - len(tapped_refs)),
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CRASHING_WAVE_WATERBEND_OP,
                        "p2_b5_54_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": x_value,
                        "tapped_refs": list(tapped_refs),
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_waterbend" if "tapped_refs" in effect else "no_waterbend_tap_choice",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Waterbend {{{x_value}}} for {CRASHING_WAVE_NAME}: choose up to {x_value} "
                f"untapped artifacts or creatures you control to tap (each pays {{1}})."
            ),
            choice=ObjectChoice(
                field_name="tapped_refs",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=0,
                maximum=min(x_value, len(legal)),
                optional=True,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CRASHING_WAVE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "x_value": x_value,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CRASHING_WAVE_WATERBEND_OP,
                    "p2_b5_54_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "x_value": x_value,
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
        if effect.get("p2_b5_54_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_54_version for {CRASHING_WAVE_NAME} (waterbend)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_value = _parse_int(effect.get("x_value"), label="x_value", default=0)
        if isinstance(response, Mapping) and "x_value" in response:
            x_value = _parse_int(response.get("x_value"), label="x_value", default=x_value)
        turn_seq = _current_turn_sequence(context)
        legal = legal_waterbend_helpers(context, actor)
        legal_set = set(legal)

        tapped_refs = _extract_refs(response, "tapped_refs", "selected_refs", "refs")
        if len(set(tapped_refs)) != len(tapped_refs):
            raise SemanticChoiceError(f"Duplicate waterbend helper refs for {CRASHING_WAVE_NAME}")
        if len(tapped_refs) > x_value:
            raise SemanticChoiceError(
                f"Cannot tap more than X={x_value} permanents for waterbend"
            )
        for ref in tapped_refs:
            if ref not in legal_set:
                raise SemanticChoiceError(
                    f"Illegal waterbend helper for {CRASHING_WAVE_NAME}: {ref}"
                )
        intent = CrashingWaveWaterbendIntent(
            actor=actor,
            source_ref=source_ref,
            x_value=x_value,
            tapped_refs=tapped_refs,
            mana_paid=max(0, x_value - len(tapped_refs)),
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Crashing Wave — tap up to X target creatures
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CrashingWaveTapChoiceHandler:
    operation: str = CRASHING_WAVE_OP
    handler_id: str = CRASHING_WAVE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.tap_up_to_x_distribute_stun_counters"
    rule_references: tuple[str, ...] = ("115.1", "122.1d", "608.2", "701.21a")
    capability_dependencies: tuple[str, ...] = (CRASHING_WAVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_54_version",
        "_actor",
        "_source_ref",
        "x_value",
        "stun_counter_total",
        "target_refs",
        "stun_distribution",
        "stun_target_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "x_value",
        "stun_counter_total",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.tapped",
        "cards.counters",
    )
    replay_fixture: str = "crashing_wave_tap_up_to_x"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_54_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_54_version for {CRASHING_WAVE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if "x_value" in effect:
            x_value = _parse_int(effect.get("x_value"), label="x_value", default=0)
        else:
            x_value = crashing_wave_recorded_x(context, actor, source_ref)
        stun_total = _parse_int(
            effect.get("stun_counter_total", CRASHING_WAVE_STUN_TOTAL),
            label="stun_counter_total",
            default=CRASHING_WAVE_STUN_TOTAL,
        )
        turn_seq = _current_turn_sequence(context)
        legal = legal_battlefield_creatures(context)

        followup = _stun_followup(
            actor=actor,
            source_ref=source_ref,
            stun_total=stun_total,
            presupplied_dist=effect.get("stun_distribution"),
            presupplied_refs=effect.get("stun_target_refs"),
        )

        if "target_refs" in effect or x_value == 0 or not legal:
            target_refs = _extract_refs(effect, "target_refs") if "target_refs" in effect else ()
            if len(set(target_refs)) != len(target_refs):
                raise SemanticChoiceError(f"Duplicate target refs for {CRASHING_WAVE_NAME}")
            if len(target_refs) > x_value:
                raise SemanticChoiceError(
                    f"Cannot target more than X={x_value} creatures for {CRASHING_WAVE_NAME}"
                )
            legal_set = set(legal)
            for ref in target_refs:
                if ref not in legal_set:
                    raise SemanticChoiceError(
                        f"Illegal target creature for {CRASHING_WAVE_NAME}: {ref}"
                    )
            intent = CrashingWaveTapIntent(
                actor=actor,
                source_ref=source_ref,
                x_value=x_value,
                target_refs=target_refs,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CRASHING_WAVE_OP,
                        "p2_b5_54_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": x_value,
                        "stun_counter_total": stun_total,
                        "target_refs": list(target_refs),
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_targets" if "target_refs" in effect else "no_tap_targets",
                    prepend_effects=(followup,),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Tap up to {x_value} target creature(s) ({CRASHING_WAVE_NAME})."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=0,
                maximum=min(x_value, len(legal)),
                optional=True,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CRASHING_WAVE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "x_value": x_value,
                    "stun_counter_total": stun_total,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CRASHING_WAVE_OP,
                    "p2_b5_54_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "x_value": x_value,
                    "stun_counter_total": stun_total,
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
        if effect.get("p2_b5_54_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_54_version for {CRASHING_WAVE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_value = _parse_int(effect.get("x_value"), label="x_value", default=0)
        stun_total = _parse_int(
            effect.get("stun_counter_total", CRASHING_WAVE_STUN_TOTAL),
            label="stun_counter_total",
            default=CRASHING_WAVE_STUN_TOTAL,
        )
        turn_seq = _current_turn_sequence(context)
        legal = legal_battlefield_creatures(context)
        legal_set = set(legal)

        target_refs = _extract_refs(response, "target_refs", "selected_refs", "refs")
        if len(set(target_refs)) != len(target_refs):
            raise SemanticChoiceError(f"Duplicate target refs for {CRASHING_WAVE_NAME}")
        if len(target_refs) > x_value:
            raise SemanticChoiceError(
                f"Cannot target more than X={x_value} creatures for {CRASHING_WAVE_NAME}"
            )
        for ref in target_refs:
            if ref not in legal_set:
                raise SemanticChoiceError(
                    f"Illegal target creature for {CRASHING_WAVE_NAME}: {ref}"
                )
        intent = CrashingWaveTapIntent(
            actor=actor,
            source_ref=source_ref,
            x_value=x_value,
            target_refs=target_refs,
            turn_sequence=turn_seq,
        )
        followup = _stun_followup(
            actor=actor,
            source_ref=source_ref,
            stun_total=stun_total,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=(followup,))


# ---------------------------------------------------------------------------
# 3. Crashing Wave — distribute 3 stun counters among tapped opponent creatures
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CrashingWaveStunChoiceHandler:
    operation: str = CRASHING_WAVE_STUN_OP
    handler_id: str = CRASHING_WAVE_STUN_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.tap_up_to_x_distribute_stun_counters"
    rule_references: tuple[str, ...] = ("122.1d", "601.2d", "608.2")
    capability_dependencies: tuple[str, ...] = (CRASHING_WAVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_54_version",
        "_actor",
        "_source_ref",
        "stun_counter_total",
        "stun_distribution",
        "target_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "stun_counter_total",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.counters",)
    replay_fixture: str = "crashing_wave_distribute_stun_counters"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_54_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_54_version for {CRASHING_WAVE_NAME} (stun)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        stun_total = _parse_int(
            effect.get("stun_counter_total", CRASHING_WAVE_STUN_TOTAL),
            label="stun_counter_total",
            default=CRASHING_WAVE_STUN_TOTAL,
        )
        turn_seq = _current_turn_sequence(context)
        legal = legal_tapped_opponent_creatures(context, actor)

        if not legal:
            intent = CrashingWaveStunIntent(
                actor=actor,
                source_ref=source_ref,
                distribution=(),
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CRASHING_WAVE_STUN_OP,
                        "p2_b5_54_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "stun_counter_total": stun_total,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_tapped_opponent_creatures",
                    prepend_effects=(),
                ),
            )

        if "stun_distribution" in effect or "target_refs" in effect or "target_ref" in effect:
            dist = _parse_stun_distribution(effect, legal, total=stun_total)
            intent = CrashingWaveStunIntent(
                actor=actor,
                source_ref=source_ref,
                distribution=dist,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CRASHING_WAVE_STUN_OP,
                        "p2_b5_54_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "stun_counter_total": stun_total,
                        "stun_distribution": {k: v for k, v in dist},
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_stun_distribution",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Distribute {stun_total} stun counters among any number of tapped creatures "
                f"your opponents control ({CRASHING_WAVE_NAME})."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=min(stun_total, len(legal)),
                optional=False,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CRASHING_WAVE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "stun_counter_total": stun_total,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CRASHING_WAVE_STUN_OP,
                    "p2_b5_54_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "stun_counter_total": stun_total,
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
        if effect.get("p2_b5_54_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_54_version for {CRASHING_WAVE_NAME} (stun)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        stun_total = _parse_int(
            effect.get("stun_counter_total", CRASHING_WAVE_STUN_TOTAL),
            label="stun_counter_total",
            default=CRASHING_WAVE_STUN_TOTAL,
        )
        turn_seq = _current_turn_sequence(context)
        legal = legal_tapped_opponent_creatures(context, actor)

        dist = _parse_stun_distribution(response, legal, total=stun_total)
        intent = CrashingWaveStunIntent(
            actor=actor,
            source_ref=source_ref,
            distribution=dist,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 4. Fatal Fissure — choose target creature, arm delayed earthbend 4 trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FatalFissureChoiceHandler:
    operation: str = FATAL_FISSURE_OP
    handler_id: str = FATAL_FISSURE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.delayed_trigger_dies_earthbend_4"
    rule_references: tuple[str, ...] = ("115.1", "400.7", "603.7", "608.2", "701.66")
    capability_dependencies: tuple[str, ...] = (FATAL_FISSURE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_54_version",
        "_actor",
        "_source_ref",
        "earthbend_amount",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "earthbend_amount",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("players.stats",)
    replay_fixture: str = "fatal_fissure_arm_delayed_trigger"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_54_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_54_version for {FATAL_FISSURE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        amount = _parse_int(
            effect.get("earthbend_amount", FATAL_FISSURE_EARTHBEND_AMOUNT),
            label="earthbend_amount",
            default=FATAL_FISSURE_EARTHBEND_AMOUNT,
        )
        turn_seq = _current_turn_sequence(context)
        legal = legal_battlefield_creatures(context)

        if "target_ref" in effect:
            target_ref = _extract_str(effect, "target_ref")
            if target_ref and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target creature for {FATAL_FISSURE_NAME}: {target_ref}"
                )
            intent = FatalFissureIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                earthbend_amount=amount,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": FATAL_FISSURE_OP,
                        "p2_b5_54_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "earthbend_amount": amount,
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
            intent = FatalFissureIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref="",
                earthbend_amount=amount,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": FATAL_FISSURE_OP,
                        "p2_b5_54_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "earthbend_amount": amount,
                        "target_ref": "",
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose target creature ({FATAL_FISSURE_NAME}). When that creature dies "
                f"this turn, you earthbend {amount}."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                optional=False,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": FATAL_FISSURE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "earthbend_amount": amount,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": FATAL_FISSURE_OP,
                    "p2_b5_54_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "earthbend_amount": amount,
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
        if effect.get("p2_b5_54_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_54_version for {FATAL_FISSURE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        amount = _parse_int(
            effect.get("earthbend_amount", FATAL_FISSURE_EARTHBEND_AMOUNT),
            label="earthbend_amount",
            default=FATAL_FISSURE_EARTHBEND_AMOUNT,
        )
        turn_seq = _current_turn_sequence(context)
        legal = legal_battlefield_creatures(context)

        target_ref = _extract_str(response, "target_ref", "selected_refs", "refs")
        if not target_ref or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target creature for {FATAL_FISSURE_NAME}: {target_ref}"
            )
        intent = FatalFissureIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            earthbend_amount=amount,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 5. Fatal Fissure — delayed trigger resolves: earthbend 4
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FatalFissureEarthbendChoiceHandler:
    operation: str = FATAL_FISSURE_EARTHBEND_OP
    handler_id: str = FATAL_FISSURE_EARTHBEND_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.delayed_trigger_dies_earthbend_4"
    rule_references: tuple[str, ...] = ("122.1a", "400.7", "603.7", "701.66")
    capability_dependencies: tuple[str, ...] = (FATAL_FISSURE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_54_version",
        "_actor",
        "_source_ref",
        "earthbend_amount",
        "land_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "earthbend_amount",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.annotations",
        "cards.counters",
        "players.stats",
    )
    replay_fixture: str = "fatal_fissure_earthbend_4"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_54_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_54_version for {FATAL_FISSURE_NAME} (earthbend)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        amount = _parse_int(
            effect.get("earthbend_amount", FATAL_FISSURE_EARTHBEND_AMOUNT),
            label="earthbend_amount",
            default=FATAL_FISSURE_EARTHBEND_AMOUNT,
        )
        turn_seq = _current_turn_sequence(context)
        legal = legal_controlled_lands(context, actor)

        if "land_ref" in effect or "target_ref" in effect:
            land_ref = _extract_str(effect, "land_ref", "target_ref")
            if land_ref and land_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal land target for earthbend ({FATAL_FISSURE_NAME}): {land_ref}"
                )
            intent = FatalFissureEarthbendIntent(
                actor=actor,
                source_ref=source_ref,
                land_ref=land_ref,
                amount=amount,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": FATAL_FISSURE_EARTHBEND_OP,
                        "p2_b5_54_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "earthbend_amount": amount,
                        "land_ref": land_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_land",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = FatalFissureEarthbendIntent(
                actor=actor,
                source_ref=source_ref,
                land_ref="",
                amount=amount,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": FATAL_FISSURE_EARTHBEND_OP,
                        "p2_b5_54_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "earthbend_amount": amount,
                        "land_ref": "",
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_controlled_lands",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Earthbend {amount} ({FATAL_FISSURE_NAME}): choose a land you control to "
                f"become a 0/0 creature with haste and {amount} +1/+1 counters."
            ),
            choice=ObjectChoice(
                field_name="land_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                optional=False,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": FATAL_FISSURE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "earthbend_amount": amount,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": FATAL_FISSURE_EARTHBEND_OP,
                    "p2_b5_54_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "earthbend_amount": amount,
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
        if effect.get("p2_b5_54_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_54_version for {FATAL_FISSURE_NAME} (earthbend)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        amount = _parse_int(
            effect.get("earthbend_amount", FATAL_FISSURE_EARTHBEND_AMOUNT),
            label="earthbend_amount",
            default=FATAL_FISSURE_EARTHBEND_AMOUNT,
        )
        turn_seq = _current_turn_sequence(context)
        legal = legal_controlled_lands(context, actor)

        land_ref = _extract_str(response, "land_ref", "target_ref", "selected_refs", "refs")
        if not land_ref or land_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal land target for earthbend ({FATAL_FISSURE_NAME}): {land_ref}"
            )
        intent = FatalFissureEarthbendIntent(
            actor=actor,
            source_ref=source_ref,
            land_ref=land_ref,
            amount=amount,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_54_CHOICE_HANDLERS = (
    CrashingWaveWaterbendChoiceHandler(),
    CrashingWaveTapChoiceHandler(),
    CrashingWaveStunChoiceHandler(),
    FatalFissureChoiceHandler(),
    FatalFissureEarthbendChoiceHandler(),
)


# === p2_b6_14_choices ===
def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "action", "choice", "value", "decision"):
            if key in response and isinstance(response[key], str):
                return response[key]
    raise SemanticChoiceError(f"Unsupported scalar response for {field_name}: {type(response).__name__}")


def _prepare_blitz_choice(
    *,
    handler: Any,
    host_or_query: Any,
    item: Any,
    effect: Mapping[str, Any],
    from_graveyard: bool,
) -> SemanticChoicePreparation:
    controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
    source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", None) or getattr(item, "ref", "") or "")
    card = _card_by_object_id_or_ref(host_or_query, source_ref)
    check_mana = bool(effect.get("pay_mana", False))
    if not can_cast_tenacious_underdog_with_blitz(
        host_or_query,
        card,
        controller,
        from_graveyard=from_graveyard,
        check_mana=check_mana,
    ):
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="cannot_cast_tenacious_underdog_blitz_from_graveyard"
                if from_graveyard
                else "cannot_cast_tenacious_underdog_blitz"
            ),
            continuation_effect=FrozenMap({}),
        )
    zone_label = "graveyard" if from_graveyard else "hand"
    request = SemanticChoiceRequest(
        prompt=(
            f"{TENACIOUS_UNDERDOG_NAME}: Cast from {zone_label} using blitz "
            f"({TENACIOUS_UNDERDOG_BLITZ_MANA_COST}, Pay {TENACIOUS_UNDERDOG_BLITZ_LIFE_COST} life)?"
        ),
        choice=ScalarChoice(
            field_name="decision",
            legal_values=(TENACIOUS_UNDERDOG_CHOICE_CAST, TENACIOUS_UNDERDOG_CHOICE_DECLINE),
        ),
        public_context=FrozenMap(
            {
                "card_name": TENACIOUS_UNDERDOG_NAME,
                "capability": handler.capability,
                "controller": controller,
                "source_ref": source_ref,
                "from_graveyard": from_graveyard,
                "mana_cost": TENACIOUS_UNDERDOG_BLITZ_MANA_COST,
                "life_cost": TENACIOUS_UNDERDOG_BLITZ_LIFE_COST,
            }
        ),
    )
    return SemanticChoicePreparation(
        request=request,
        continuation_effect=FrozenMap(dict(effect)),
    )


def _complete_blitz_choice(
    *,
    host_or_query: Any,
    item: Any,
    effect: Mapping[str, Any],
    response: Any,
    from_graveyard: bool,
) -> SemanticChoiceCompletion:
    controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
    source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", None) or getattr(item, "ref", "") or "")
    decision = _extract_scalar(response, "decision")
    if decision not in (TENACIOUS_UNDERDOG_CHOICE_CAST, TENACIOUS_UNDERDOG_CHOICE_DECLINE):
        raise SemanticChoiceError(f"Illegal blitz decision for {TENACIOUS_UNDERDOG_NAME}: {decision}")
    if decision == TENACIOUS_UNDERDOG_CHOICE_DECLINE:
        return SemanticChoiceCompletion(intents=())
    return SemanticChoiceCompletion(
        intents=(
            TenaciousUnderdogBlitzCastIntent(
                controller=controller,
                source_ref=source_ref,
                from_graveyard=from_graveyard,
                life_cost=int(effect.get("life_cost", TENACIOUS_UNDERDOG_BLITZ_LIFE_COST)),
                pay_mana=bool(effect.get("pay_mana", False)),
            ),
        )
    )


@dataclass(frozen=True)
class TenaciousUnderdogBlitzChoiceHandler:
    handler_id: str = TENACIOUS_UNDERDOG_BLITZ_HANDLER_ID
    operation: str = TENACIOUS_UNDERDOG_BLITZ_OP
    capability: str = TENACIOUS_UNDERDOG_BLITZ_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 119.4", "CR 400.7", "CR 603.7", "CR 702.152")
    capability_dependencies: tuple[str, ...] = (TENACIOUS_UNDERDOG_BLITZ_CAPABILITY,)

    def prepare(self, host_or_query: Any, item: Any, effect: Mapping[str, Any]) -> SemanticChoicePreparation:
        return _prepare_blitz_choice(
            handler=self,
            host_or_query=host_or_query,
            item=item,
            effect=effect,
            from_graveyard=bool(effect.get("from_graveyard", False)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        return _complete_blitz_choice(
            host_or_query=host_or_query,
            item=item,
            effect=effect,
            response=response,
            from_graveyard=bool(effect.get("from_graveyard", False)),
        )


@dataclass(frozen=True)
class TenaciousUnderdogGraveyardBlitzChoiceHandler:
    handler_id: str = TENACIOUS_UNDERDOG_GY_BLITZ_HANDLER_ID
    operation: str = TENACIOUS_UNDERDOG_GY_BLITZ_OP
    capability: str = TENACIOUS_UNDERDOG_GY_BLITZ_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 601.2", "CR 702.152")
    capability_dependencies: tuple[str, ...] = (TENACIOUS_UNDERDOG_GY_BLITZ_CAPABILITY,)

    def prepare(self, host_or_query: Any, item: Any, effect: Mapping[str, Any]) -> SemanticChoicePreparation:
        return _prepare_blitz_choice(
            handler=self,
            host_or_query=host_or_query,
            item=item,
            effect=effect,
            from_graveyard=True,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        return _complete_blitz_choice(
            host_or_query=host_or_query,
            item=item,
            effect=effect,
            response=response,
            from_graveyard=True,
        )


@dataclass(frozen=True)
class TenaciousUnderdogBlitzDieChoiceHandler:
    handler_id: str = TENACIOUS_UNDERDOG_BLITZ_DIE_HANDLER_ID
    operation: str = TENACIOUS_UNDERDOG_BLITZ_DIE_OP
    capability: str = TENACIOUS_UNDERDOG_BLITZ_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 702.152a",)
    capability_dependencies: tuple[str, ...] = (TENACIOUS_UNDERDOG_BLITZ_CAPABILITY,)

    def prepare(self, host_or_query: Any, item: Any, effect: Mapping[str, Any]) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", None) or getattr(item, "ref", "") or "")
        request = SemanticChoiceRequest(
            prompt=f"{TENACIOUS_UNDERDOG_NAME}: Resolve blitz death trigger (draw a card).",
            choice=ScalarChoice(field_name="decision", legal_values=(BRAZEN_BLADEMASTER_CHOICE_RESOLVE,)),
            public_context=FrozenMap(
                {
                    "card_name": TENACIOUS_UNDERDOG_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(request=request, continuation_effect=FrozenMap(dict(effect)))

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", None) or getattr(item, "ref", "") or "")
        decision = _extract_scalar(response, "decision")
        if decision != BRAZEN_BLADEMASTER_CHOICE_RESOLVE:
            raise SemanticChoiceError(f"Illegal decision for blitz death trigger: {decision}")
        return SemanticChoiceCompletion(
            intents=(
                TenaciousUnderdogBlitzDieIntent(
                    controller=controller,
                    source_ref=source_ref,
                    blitz_turn_sequence=int(effect.get("blitz_turn_sequence", 0) or 0),
                ),
            )
        )


@dataclass(frozen=True)
class TenaciousUnderdogBlitzSacChoiceHandler:
    handler_id: str = TENACIOUS_UNDERDOG_BLITZ_SAC_HANDLER_ID
    operation: str = TENACIOUS_UNDERDOG_BLITZ_SAC_OP
    capability: str = TENACIOUS_UNDERDOG_BLITZ_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 603.7", "CR 702.152a")
    capability_dependencies: tuple[str, ...] = (TENACIOUS_UNDERDOG_BLITZ_CAPABILITY,)

    def prepare(self, host_or_query: Any, item: Any, effect: Mapping[str, Any]) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", None) or getattr(item, "ref", "") or "")
        request = SemanticChoiceRequest(
            prompt=f"{TENACIOUS_UNDERDOG_NAME}: Resolve blitz end-step sacrifice trigger.",
            choice=ScalarChoice(field_name="decision", legal_values=(BRAZEN_BLADEMASTER_CHOICE_RESOLVE,)),
            public_context=FrozenMap(
                {
                    "card_name": TENACIOUS_UNDERDOG_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(request=request, continuation_effect=FrozenMap(dict(effect)))

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", None) or getattr(item, "ref", "") or "")
        decision = _extract_scalar(response, "decision")
        if decision != BRAZEN_BLADEMASTER_CHOICE_RESOLVE:
            raise SemanticChoiceError(f"Illegal decision for blitz sacrifice trigger: {decision}")
        return SemanticChoiceCompletion(
            intents=(
                TenaciousUnderdogBlitzSacIntent(
                    controller=controller,
                    source_ref=source_ref,
                    blitz_turn_sequence=int(effect.get("blitz_turn_sequence", 0) or 0),
                ),
            )
        )


@dataclass(frozen=True)
class BrazenBlademasterAttackChoiceHandler:
    handler_id: str = BRAZEN_BLADEMASTER_HANDLER_ID
    operation: str = BRAZEN_BLADEMASTER_OP
    capability: str = BRAZEN_BLADEMASTER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 508.1", "CR 603.4", "CR 613.4c")
    capability_dependencies: tuple[str, ...] = (BRAZEN_BLADEMASTER_CAPABILITY,)

    def prepare(self, host_or_query: Any, item: Any, effect: Mapping[str, Any]) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", None) or getattr(item, "ref", "") or "")
        if not brazen_blademaster_condition_met(host_or_query, controller):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="condition_not_met_fewer_than_two_artifacts"),
                continuation_effect=FrozenMap({}),
            )
        artifact_count = count_controlled_artifacts(host_or_query, controller)
        request = SemanticChoiceRequest(
            prompt=f"{BRAZEN_BLADEMASTER_NAME}: Resolve attack trigger (+2/+1 until end of turn).",
            choice=ScalarChoice(field_name="decision", legal_values=(BRAZEN_BLADEMASTER_CHOICE_RESOLVE,)),
            public_context=FrozenMap(
                {
                    "card_name": BRAZEN_BLADEMASTER_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "artifact_count": artifact_count,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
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
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", None) or getattr(item, "ref", "") or "")
        decision = _extract_scalar(response, "decision")
        if decision != BRAZEN_BLADEMASTER_CHOICE_RESOLVE:
            raise SemanticChoiceError(f"Illegal decision for {BRAZEN_BLADEMASTER_NAME}: {decision}")
        return SemanticChoiceCompletion(
            intents=(
                BrazenBlademasterAttackIntent(
                    controller=controller,
                    source_ref=source_ref,
                ),
            )
        )


P2_B6_14_CHOICE_HANDLERS: tuple[Any, ...] = (
    TenaciousUnderdogBlitzChoiceHandler(),
    TenaciousUnderdogGraveyardBlitzChoiceHandler(),
    TenaciousUnderdogBlitzDieChoiceHandler(),
    TenaciousUnderdogBlitzSacChoiceHandler(),
    BrazenBlademasterAttackChoiceHandler(),
)
