"""Isolated Layer-3 text-box exchange helper (CR 701.12h, Exchange of Words)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Callable

from ..characteristic_evaluation import _base_characteristic_state, evaluate_card_characteristics, type_parts
from ..continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectError,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
    TextTransfer,
)
from ..continuous_effects import CharacteristicState, project_text_transfer
from ..object_predicate import ObjectQuerySpec


TEXT_BOX_EXCHANGE_RULE_REFERENCES = ("612.1", "613.1c", "701.12a", "701.12h")
_DEFAULT_APPLIES = ObjectQuerySpec(zones=("battlefield",))
_ALLOWED_DURATIONS = frozenset({
    ContinuousEffectDuration.WHILE_SOURCE_PRESENT,
    ContinuousEffectDuration.UNTIL_END_OF_TURN,
})


def _validate_pair(
    first: ContinuousObjectIdentity,
    second: ContinuousObjectIdentity,
) -> tuple[ContinuousObjectIdentity, ContinuousObjectIdentity]:
    if not isinstance(first, ContinuousObjectIdentity) or not isinstance(second, ContinuousObjectIdentity):
        raise ContinuousEffectError("Text-box exchange requires two typed object identities")
    if first.object_id == second.object_id:
        raise ContinuousEffectError("Cannot exchange a permanent's text box with itself")
    return first, second


def build_text_box_exchange_effect(
    *,
    effect_id: str,
    source_id: str,
    timestamp: int,
    first: ContinuousObjectIdentity,
    second: ContinuousObjectIdentity,
    duration: ContinuousEffectDuration = ContinuousEffectDuration.WHILE_SOURCE_PRESENT,
    origin: ContinuousEffectOrigin = ContinuousEffectOrigin.STATIC_ABILITY,
    applies: ObjectQuerySpec = _DEFAULT_APPLIES,
) -> ContinuousEffect:
    """Create a canonical Layer-3 EXCHANGE_BOXES continuous effect (CR 701.12h)."""
    first, second = _validate_pair(first, second)
    if duration not in _ALLOWED_DURATIONS:
        raise ContinuousEffectError(f"Unsupported text-box exchange duration: {duration.value}")
    if origin is ContinuousEffectOrigin.STATIC_ABILITY and duration is not ContinuousEffectDuration.WHILE_SOURCE_PRESENT:
        raise ContinuousEffectError("Static text-box exchange must last while source is present")
    if origin in {ContinuousEffectOrigin.RESOLUTION, ContinuousEffectOrigin.REPLACEMENT} and duration is ContinuousEffectDuration.WHILE_SOURCE_PRESENT:
        raise ContinuousEffectError("Generated text-box exchange requires an explicit duration")
    locked = (
        tuple(sorted((first, second)))
        if origin in {ContinuousEffectOrigin.RESOLUTION, ContinuousEffectOrigin.REPLACEMENT}
        else ()
    )
    return ContinuousEffect(
        effect_id=effect_id,
        source_id=source_id,
        layer=Layer.TEXT,
        sublayer="3",
        timestamp=timestamp,
        origin=origin,
        duration=duration,
        applies=applies,
        operations=(
            ContinuousOperation(
                op="transfer_text",
                value={
                    "mode": TextTransfer.EXCHANGE_BOXES.value,
                    "recipient": first.to_dict(),
                    "donor": second.to_dict(),
                },
            ),
        ),
        locked_objects=locked,
    )


def apply_text_box_exchange(
    subjects: Mapping[ContinuousObjectIdentity, CharacteristicState],
    first: ContinuousObjectIdentity,
    second: ContinuousObjectIdentity,
) -> dict[ContinuousObjectIdentity, CharacteristicState]:
    """Swap only Layer-3 text-box fields between two distinct visible subjects.

    Returns an empty mapping (all-or-nothing no-op) if either identity is
    absent or stale. Does not mutate input states or non-text characteristics.
    """
    first, second = _validate_pair(first, second)
    return project_text_transfer(subjects, first, second, TextTransfer.EXCHANGE_BOXES)


def _is_live_battlefield_card(state: Any, identity: ContinuousObjectIdentity) -> Any | None:
    card = state.cards.get(identity.object_id)
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.logical_object_id != identity.logical_object_id
    ):
        return None
    return card


def install_text_box_exchange(
    state: Any,
    *,
    effect_id: str,
    source_id: str,
    first: ContinuousObjectIdentity,
    second: ContinuousObjectIdentity,
    timestamp: int,
    type_lines: Mapping[str, str] | None = None,
    require_creatures: bool = True,
    duration: ContinuousEffectDuration = ContinuousEffectDuration.WHILE_SOURCE_PRESENT,
    origin: ContinuousEffectOrigin = ContinuousEffectOrigin.STATIC_ABILITY,
) -> ContinuousEffect | None:
    """Install a CR 701.12h text-box exchange if both targets are valid live permanents.

    All-or-nothing: returns ``None`` without mutating ``state.continuous_effects``
    if either permanent is missing, stale, phased out, off the battlefield, or
    (when ``require_creatures`` is true) not a creature.
    """
    first, second = _validate_pair(first, second)
    first_card = _is_live_battlefield_card(state, first)
    second_card = _is_live_battlefield_card(state, second)
    if first_card is None or second_card is None:
        return None
    if require_creatures:
        if type_lines is None:
            raise ContinuousEffectError("Creature validation requires effective type lines")
        for identity in (first, second):
            types, _subtypes, _supertypes = type_parts(str(type_lines.get(identity.object_id) or ""))
            if "creature" not in types:
                return None
    effect = build_text_box_exchange_effect(
        effect_id=effect_id,
        source_id=source_id,
        timestamp=timestamp,
        first=first,
        second=second,
        duration=duration,
        origin=origin,
    )
    if any(existing.effect_id == effect_id for existing in state.continuous_effects):
        raise ContinuousEffectError(f"Duplicate text-box exchange effect id: {effect_id}")
    state.continuous_effects.append(effect)
    return effect


def evaluate_text_box_exchange_pair(
    first_card: Any,
    first_base: Mapping[str, Any],
    second_card: Any,
    second_base: Mapping[str, Any],
    effect: ContinuousEffect,
    *,
    prior_effects: Sequence[ContinuousEffect] = (),
    post_effects: Sequence[ContinuousEffect] = (),
    visible: bool = True,
    text_subject_reader: Callable[..., Mapping[ContinuousObjectIdentity, CharacteristicState]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Evaluate both permanents under a shared pre-transfer Layer-3 snapshot."""
    first_id = ContinuousObjectIdentity(first_card.object_id, first_card.logical_object_id)
    second_id = ContinuousObjectIdentity(second_card.object_id, second_card.logical_object_id)
    subjects = (
        {
            first_id: _base_characteristic_state(first_card, first_base),
            second_id: _base_characteristic_state(second_card, second_base),
        }
        if visible
        else {}
    )
    reader = text_subject_reader or (lambda *_args: subjects)
    effects = [*prior_effects, effect, *post_effects]
    first_out = evaluate_card_characteristics(
        first_card, first_base, runtime_effects=effects, text_subject_reader=reader,
    )
    second_out = evaluate_card_characteristics(
        second_card, second_base, runtime_effects=effects, text_subject_reader=reader,
    )
    return first_out, second_out


__all__ = [
    "TEXT_BOX_EXCHANGE_RULE_REFERENCES",
    "apply_text_box_exchange",
    "build_text_box_exchange_effect",
    "evaluate_text_box_exchange_pair",
    "install_text_box_exchange",
]
