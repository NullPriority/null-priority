"""Layer-three text exchange and captured resolution assignments (CR 701.12h)."""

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


def runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..text_box_exchange_model import (
        DEPENDENCIES, MECHANIC, OPERATION, TEMPLATE, exchange_instruction, target_schema, validate_instruction,
    )
    from .dependency_validators import require_native_closed_turn_result
    from .effect_shape_walkers import nested_effects

    if not any(effect.get("op") == OPERATION for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if len(program.effects) != 1:
        raise ValueError("A text exchange must be a complete trigger")
    validate_instruction(program.effects[0])
    require_native_closed_turn_result(
        program, ("trigger:", "permanent.enter.self", "battlefield"),
        ((exchange_instruction(),), target_schema(), None),
        (MECHANIC, CURRENT_ABILITY_FRAGMENT_COVERAGE), TEMPLATE,
        "Text exchange requires the original self-entry trigger and two creature targets",
    )
    return DEPENDENCIES


def is_closed(program):
    from .rdup_5_common import is_closed_native_program

    return is_closed_native_program(runtime_dependencies, program)


def _check_resolving_trigger(host, intent):
    from ..errors import GameRuleError
    from ..stack_resolution import live_resolution_item
    from ..text_box_exchange_model import TextBoxExchangeIntent

    if type(intent) is not TextBoxExchangeIntent:
        raise GameRuleError("A text exchange requires its typed resolution intent")
    item = live_resolution_item(host, intent.stack_ref)
    program = host.semantics.get(intent.program_key)
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or intent.actor != item.controller or intent.actor not in host.active_seats
            or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True
            or item.semantic_key != intent.program_key or program is None or not is_closed(program)
            or not host.semantic_program_is_current_trusted(program)
            or item.source_object_id != intent.source.object_id
            or item.context.get("source_logical_object_id") != intent.source.logical_object_id
            or tuple(item.targets) != intent.refs):
        raise GameRuleError("Text exchange lost its trusted trigger, controller or target pair")
    for ref, key in zip(intent.refs, intent.recipients, strict=True):
        snapshot = item.context.get("target_snapshots", {}).get(ref, {})
        counter = snapshot.get("zone_change_counter")
        if (snapshot.get("object_id") != key.object_id or type(counter) is not int
                or key.logical_object_id != f"{key.object_id}@{counter}"):
            raise GameRuleError("Text exchange lost an original target incarnation")


def _capture_text_box(host, source, recipient, donor, card):
    from dataclasses import replace
    from ..ability_fragments import canonical_ability_fragments
    from ..card_program_faces import printed_face_id
    from ..continuous_effect_state import active_resolution_effects
    from ..copiable_program_source import CopiableProgramSourceSpec
    from ..entry_copy import COPIABLE_FACE_FIELD, copiable_oracle_id
    from ..text_box_exchange_model import CapturedTextBox, SET_TEXT

    # Layer six grants, loss and keyword counters must never enter the payload.
    data = host._effective_card_data(card, maximum_layer=Layer.TEXT)
    state = _base_characteristic_state(card, data)
    fragments = tuple(state.ability_fragments)
    abilities = tuple(state.activated_abilities)
    inherited = any(op.op == SET_TEXT for effect in active_resolution_effects(host.state, card)
                    for op in effect.operations)
    if not inherited and not card.face_down:
        oracle_id = copiable_oracle_id(card, data)
        # A token can copy a catalog program. Test its layer-one provenance, not its token flag.
        record = None
        if not oracle_id.startswith(("custom-token:", "custom-copy:", "custom-emblem:")):
            record = host.card_db.by_oracle_id(oracle_id)
        if record is not None and not any(isinstance(f, CopiableProgramSourceSpec) for f in fragments):
            face_id = data.get(COPIABLE_FACE_FIELD) or printed_face_id(record, card)
            fragments = canonical_ability_fragments((*fragments, CopiableProgramSourceSpec(oracle_id, face_id)))
        # The activated instruction is compiled against the donor, but its
        # costs, controller and source are those of the new recipient.
        abilities = tuple(
            ability if ability.builtin_semantic_key else replace(
                ability, builtin_semantic_key=f"{oracle_id}:ability:{ability.ability_id}",
            ) for ability in abilities
        )
    return CapturedTextBox(
        source, recipient, donor, state.text, state.executable_text, state._display_only,
        tuple(state.abilities), fragments, abilities,
    )


def _resolved_assignment(box, effect_id, timestamp):
    from ..text_box_exchange_model import SET_TEXT

    return ContinuousEffect(
        effect_id=effect_id, source_id=box.source.object_id, layer=Layer.TEXT, sublayer="3",
        timestamp=timestamp, origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.UNTIL_SOURCE_BATTLEFIELD_EXIT,
        duration_source=box.source, applies=_DEFAULT_APPLIES, locked_objects=(box.recipient,),
        operations=(ContinuousOperation(SET_TEXT, box.to_dict()),),
    )


def _commit_assignment(journal, effect):
    if any(current.effect_id == effect.effect_id for current in journal):
        raise ContinuousEffectError("Text exchange identity already committed")
    journal.append(effect)


def execute_text_box_exchange(host, intent):
    """Install simultaneous assignments within the resolving command transaction."""
    from ..errors import GameRuleError

    _check_resolving_trigger(host, intent)
    if _is_live_battlefield_card(host.state, intent.source) is None:
        return ()
    first, second = intent.recipients
    cards = tuple(_is_live_battlefield_card(host.state, key) for key in intent.recipients)
    for ref, card in zip(intent.refs, cards, strict=True):
        if card is None or card.ref != ref or "creature" not in host._effective_type_parts(card)[0]:
            return ()
    boxes = (
        _capture_text_box(host, intent.source, first, second, cards[1]),
        _capture_text_box(host, intent.source, second, first, cards[0]),
    )
    journal = host.state.continuous_effects
    if journal is None:
        raise GameRuleError("Text exchange requires the continuous effect journal")
    base = host._next_ref("CE")
    timestamp = host._next_zone_timestamp()
    assignments = tuple(_resolved_assignment(box, f"{base}:{n}", timestamp)
                        for n, box in enumerate(boxes, start=1))
    # No queries or callbacks between assignments. Departure cleanup already
    # removes only the one-recipient lock and expires both on source exit.
    for effect in assignments:
        _commit_assignment(journal, effect)
    host._log(
        intent.actor, "permanent.characteristics", "Two creatures exchanged rules text.",
        {"objects": list(intent.refs)}, changed_objects=[key.object_id for key in intent.recipients],
        importance=1,
    )
    return assignments


__all__ = [
    "execute_text_box_exchange", "runtime_dependencies", "is_closed",
    "TEXT_BOX_EXCHANGE_RULE_REFERENCES",
    "apply_text_box_exchange",
    "build_text_box_exchange_effect",
    "evaluate_text_box_exchange_pair",
    "install_text_box_exchange",
]
