from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..additional_cost_vocabulary import BLIGHT_CAST_PAYMENT_FIELD
from ..trigger_batches import PendingTriggerItem, TriggerBatchError
from ..turn_skip_model import (
    TURN_BOUNDARY_SKIP_EVENT, TURN_BOUNDARY_SKIP_RESUME, TURN_START_SKIP_RESUME,
    TurnBoundary, turn_skip_rider_id,
)
from .cost_replay import _prior_casting_zone_cost_event_ids, _priority_action_cost_event_ids
from .immutable import FrozenMap, thaw_value
from .model import (
    ReplacementEffect,
    ReplacementEffectError,
    ReplacementEventBatch,
    exact_fields,
    mapping_sequence,
    sequence,
    string_sequence,
)


_COMBAT_FIELDS = {
    "replacement_resume_kind",
    "combat_assignments",
    "replacement_selections",
    "replacement_batch",
    "replacement_effects",
}
_SEMANTIC_FIELDS = {
    "stack_ref",
    "effect",
    "remaining",
    "destination",
    "note",
    "instruction_pointer",
    "semantic_frame",
    "replacement_batch",
    "replacement_effects",
}
_MANA_FIELDS = {
    "replacement_resume_kind",
    "priority_seat",
    "priority_action",
    "priority_response",
    "priority_frame",
    "replacement_batch",
    "replacement_effects",
}
_PRIORITY_ACTION_COST_FIELDS = frozenset(_MANA_FIELDS)
_LAND_ENTRY_FIELDS = {
    *_MANA_FIELDS,
    "replacement_selections",
}
_SEMANTIC_COUNTER_COMPLETION_FIELDS = {
    "replacement_resume_kind",
    "semantic_choice_continuation",
    "semantic_choice_actor",
    "semantic_choice_response",
    "intent_index",
    "counter_intent",
    "replacement_selections",
    "replacement_batch",
    "replacement_effects",
}
_SEMANTIC_INTENT_COMPLETION_FIELDS = {
    "replacement_resume_kind",
    "semantic_choice_continuation",
    "semantic_choice_actor",
    "semantic_choice_response",
    "intent_index",
    "semantic_intent_kind",
    "semantic_intent",
    "replacement_selections",
    "replacement_batch",
    "replacement_effects",
}
_SEMANTIC_PREPARATION_FIELDS = (
    _SEMANTIC_INTENT_COMPLETION_FIELDS - {"semantic_choice_response"}
)
_RESOLVING_ENTRY_FIELDS = {
    "replacement_resume_kind",
    "stack_ref",
    "destination",
    "note",
    "instruction_pointer",
    "semantic_frame",
    "replacement_selections",
    "replacement_batch",
    "replacement_effects",
}
_TURN_COUNTER_ACTION_FIELDS = {
    "replacement_resume_kind",
    "turn_action_kind",
    "turn_action_actor",
    "turn_action_frame",
    "held_triggers",
    "replacement_selections",
    "replacement_batch",
    "replacement_effects",
}
_TURN_BOUNDARY_SKIP_FIELDS = _TURN_COUNTER_ACTION_FIELDS - {
    "turn_action_kind", "replacement_selections"
}
_TURN_START_SKIP_FIELDS = (_TURN_BOUNDARY_SKIP_FIELDS - {"held_triggers"}) | {"held_turn_entry"}
_STATE_BASED_DESTRUCTION_FIELDS = {
    "replacement_resume_kind", "state_based_frame", "replacement_selections",
    "replacement_batch", "replacement_effects",
}
_CONDITIONAL_RETURN_FIELDS = {'replacement_resume_kind','conditional_bindings','conditional_departures','conditional_aura_targets',
    'replacement_selections','replacement_batch','replacement_effects','completed_choice'}
_MANA_FRAME_FIELDS = {
    "active_player",
    "phase",
    "step",
    "turn_sequence",
    "priority_player",
    "priority_epoch",
    "stack_refs",
}
_TURN_ACTION_FRAME_FIELDS = {
    "active_player",
    "phase",
    "step",
    "phase_index",
    "turn_sequence",
    "priority_player",
    "stack_refs",
}
@dataclass(frozen=True, slots=True)
class ReplacementContinuation:
    """Strictly deserialized, replay-pinned replacement suspension data."""

    batch: ReplacementEventBatch
    effects: tuple[ReplacementEffect, ...]
    resume_kind: str
    combat_assignments: tuple[FrozenMap, ...] = ()
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    stack_ref: str = ""
    effect: FrozenMap | None = None
    remaining: tuple[FrozenMap, ...] = ()
    destination: str | None = None
    note: str = ""
    instruction_pointer: int = 0
    semantic_frame: FrozenMap | None = None
    priority_seat: str = ""
    priority_action: str = ""
    priority_response: FrozenMap | None = None
    priority_frame: FrozenMap | None = None
    semantic_choice_continuation: FrozenMap | None = None
    semantic_choice_actor: str = ""
    semantic_choice_response: FrozenMap | None = None
    intent_index: int = 0
    counter_intent: FrozenMap | None = None
    semantic_intent_kind: str = ""
    state_based_frame: FrozenMap | None = None
    semantic_intent: FrozenMap | None = None
    turn_action_kind: str = ""
    turn_action_actor: str = ""
    turn_action_frame: FrozenMap | None = None
    held_triggers: tuple[PendingTriggerItem, ...] = ()
    opening_hand_entry: FrozenMap | None = None
    held_turn_entry: FrozenMap | None = None
    combat_prevention_tokens: FrozenMap | None = None
    state_based_destruction_selections: tuple[str | FrozenMap, ...] = ()
    completed_choice: FrozenMap | None = None
    damage_proposal_ids: tuple[str, ...] = ()

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "ReplacementContinuation":
        if not isinstance(value, Mapping):
            raise ReplacementEffectError(
                "Replacement continuation must be an object"
            )
        resume_kind = _validate_continuation_shape(value)
        batch, effects = _decode_batch_and_effects(value)
        if resume_kind=='opening_hand_entry':
            from ..opening_hand import decode_opening_hand_entry
            return decode_opening_hand_entry(cls,value,batch,effects)
        if resume_kind == "combat_damage":
            return _decode_combat_continuation(cls, value, batch, effects)
        if resume_kind == "combat_token_aftermath":
            from ..rules.combat_prevention_tokens import CombatPreventionTokenQueue

            try:
                queue = CombatPreventionTokenQueue.from_dict(value["combat_prevention_tokens"])
            except (TypeError, ValueError, KeyError) as exc:
                raise ReplacementEffectError(str(exc)) from exc
            return cls(
                batch=batch, effects=effects, resume_kind=resume_kind,
                combat_prevention_tokens=FrozenMap(queue.to_dict()),
                replacement_selections=_decode_combat_selections(value),
            )
        if resume_kind in {"mana_payment", "priority_action_cost", "face_up_copy"}:
            return _decode_mana_continuation(
                cls,
                value,
                batch,
                effects,
                resume_kind=resume_kind,
            )
        if resume_kind == "land_entry":
            return _decode_land_entry_continuation(
                cls, value, batch, effects
            )
        if resume_kind == "semantic_counter_completion":
            return _decode_semantic_counter_completion(
                cls, value, batch, effects
            )
        if resume_kind in {
            "semantic_intent_completion",
            "semantic_preparation",
        }:
            return _decode_semantic_intent_continuation(
                cls, value, batch, effects, resume_kind=resume_kind
            )
        if resume_kind == "resolving_entry":
            return _decode_resolving_entry_continuation(
                cls, value, batch, effects
            )
        if resume_kind == "turn_counter_action":
            return _decode_turn_counter_action_continuation(
                cls, value, batch, effects
            )
        if resume_kind == TURN_BOUNDARY_SKIP_RESUME:
            return _decode_turn_boundary_skip(cls, value, batch, effects)
        if resume_kind == TURN_START_SKIP_RESUME:
            return _decode_turn_start_skip(cls, value, batch, effects)
        if resume_kind in {"state_based_destruction", "state_based_zone_change"}:
            from ..state_based_replacement_coordination import decode_state_based_replacement
            return decode_state_based_replacement(cls, value, batch, effects)
        if resume_kind == "scheduled_draw_result":
            from ..drawing.scheduled_draw_coordination import decode_scheduled_draw_replacement

            return decode_scheduled_draw_replacement(cls, value, batch, effects)
        if resume_kind == "draw_dredge_mill":
            from ..drawing.coordinator import decode_dredge_mill_replacement

            return decode_dredge_mill_replacement(cls, value, batch, effects)
        if resume_kind == "special_discard":
            sealed = value["special_discard"]
            if (not isinstance(sealed, Mapping) or set(sealed) != {"seat", "key", "identity", "turn"}
                    or any(type(sealed[k]) is not str or not sealed[k] for k in ("seat", "key", "identity"))
                    or type(sealed["turn"]) is not int or sealed["turn"] < 0
                    or len(batch.events) != 1 or batch.events[0].kind != "zone.change"
                    or batch.events[0].payload.get("origin") != "hand"
                    or batch.events[0].payload.get("destination") != "graveyard"):
                raise ReplacementEffectError("Malformed special discard continuation")
            return cls(batch=batch, effects=effects, resume_kind=resume_kind,
                       effect=FrozenMap(dict(sealed)), replacement_selections=_decode_combat_selections(value))
        if resume_kind == "draw_discard_or_mill":
            from ..drawing.discard_coordination import decode_draw_discard_replacement

            return decode_draw_discard_replacement(cls, value, batch, effects)
        if resume_kind == "draw_library_choice_move":
            from ..drawing.library_choice_coordination import decode_library_choice_movement

            return decode_library_choice_movement(cls, value, batch, effects)
        if resume_kind == 'conditional_return':
            from ..conditional_exile_return import decode_conditional_return
            return decode_conditional_return(cls,value,batch,effects)
        return _decode_semantic_continuation(cls, value, batch, effects)

    def thaw_combat_assignments(self) -> list[dict[str, Any]]:
        return [thaw_value(value) for value in self.combat_assignments]

    def thaw_effect(self) -> dict[str, Any]:
        if self.effect is None:
            raise ReplacementEffectError(
                "Combat continuation has no semantic effect"
            )
        return thaw_value(self.effect)

    def thaw_remaining(self) -> list[dict[str, Any]]:
        return [thaw_value(value) for value in self.remaining]

    def thaw_semantic_frame(self) -> dict[str, Any]:
        if self.semantic_frame is None:
            raise ReplacementEffectError(
                "Combat continuation has no semantic frame"
            )
        return thaw_value(self.semantic_frame)

    def thaw_priority_response(self) -> dict[str, Any]:
        if self.priority_response is None:
            raise ReplacementEffectError(
                "This continuation has no priority response"
            )
        return thaw_value(self.priority_response)

    def thaw_priority_frame(self) -> dict[str, Any]:
        if self.priority_frame is None:
            raise ReplacementEffectError(
                "This continuation has no priority frame"
            )
        return thaw_value(self.priority_frame)

    def thaw_semantic_choice_continuation(self) -> dict[str, Any]:
        if self.semantic_choice_continuation is None:
            raise ReplacementEffectError(
                "This continuation has no semantic-choice continuation"
            )
        return thaw_value(self.semantic_choice_continuation)

    def thaw_semantic_choice_response(self) -> dict[str, Any]:
        if self.semantic_choice_response is None:
            raise ReplacementEffectError(
                "This continuation has no semantic-choice response"
            )
        return thaw_value(self.semantic_choice_response)

    def thaw_counter_intent(self) -> dict[str, Any]:
        if self.counter_intent is None:
            raise ReplacementEffectError(
                "This continuation has no counter intent"
            )
        return thaw_value(self.counter_intent)

    def thaw_semantic_intent(self) -> dict[str, Any]:
        if self.semantic_intent is None:
            raise ReplacementEffectError(
                "This continuation has no semantic intent"
            )
        return thaw_value(self.semantic_intent)

    def thaw_turn_action_frame(self) -> dict[str, Any]:
        if self.turn_action_frame is None:
            raise ReplacementEffectError(
                "This continuation has no turn-action frame"
            )
        return thaw_value(self.turn_action_frame)


def _validate_continuation_shape(value: Mapping[str, Any]) -> str:
    resume_kind = str(value.get("replacement_resume_kind") or "semantic")
    shapes = {
        'opening_hand_entry': ({'replacement_resume_kind','opening_hand_entry','replacement_selections',
            'replacement_batch','replacement_effects'},'opening-hand entry continuation'),
        "special_discard": ({"replacement_resume_kind", "special_discard", "replacement_selections",
                             "replacement_batch", "replacement_effects"}, "special discard continuation"),
        "combat_damage": (_COMBAT_FIELDS, "combat continuation"),
        "semantic": (_SEMANTIC_FIELDS, "semantic continuation"),
        "mana_payment": (_MANA_FIELDS, "mana-payment continuation"),
        "face_up_copy": (_MANA_FIELDS, "face-up copy continuation"),
        "priority_action_cost": (
            _PRIORITY_ACTION_COST_FIELDS,
            "priority-action cost continuation",
        ),
        "combat_token_aftermath": ({"replacement_resume_kind", "combat_prevention_tokens",
            "replacement_selections", "replacement_batch", "replacement_effects"},
            "combat prevention token continuation"),
        "land_entry": (_LAND_ENTRY_FIELDS, "land-entry continuation"),
        "semantic_counter_completion": (
            _SEMANTIC_COUNTER_COMPLETION_FIELDS,
            "semantic counter-completion continuation",
        ),
        "semantic_intent_completion": (
            _SEMANTIC_INTENT_COMPLETION_FIELDS,
            "semantic intent-completion continuation",
        ),
        "semantic_preparation": (
            _SEMANTIC_PREPARATION_FIELDS,
            "semantic preparation continuation",
        ),
        "resolving_entry": (
            _RESOLVING_ENTRY_FIELDS,
            "resolving entry continuation",
        ),
        "turn_counter_action": (
            _TURN_COUNTER_ACTION_FIELDS,
            "turn-counter action continuation",
        ),
        TURN_BOUNDARY_SKIP_RESUME: (_TURN_BOUNDARY_SKIP_FIELDS, "scheduled skip continuation"),
        TURN_START_SKIP_RESUME: (_TURN_START_SKIP_FIELDS, "extra-turn replacement continuation"),
        "state_based_destruction": (_STATE_BASED_DESTRUCTION_FIELDS, "state-based destruction continuation"),
        "state_based_zone_change": (_STATE_BASED_DESTRUCTION_FIELDS | {'state_based_destruction_selections'}, "state-based zone continuation"),
        'conditional_return': (_CONDITIONAL_RETURN_FIELDS,'conditional return continuation'),
        "scheduled_draw_result": ({"replacement_resume_kind", "scheduled_draw", "object_refs",
            "replacement_selections", "replacement_batch", "replacement_effects"},
            "scheduled draw result continuation"),
        "draw_dredge_mill": ({"replacement_resume_kind", "dredge_draw",
            "replacement_selections", "replacement_batch", "replacement_effects"},
            "Dredge Mill continuation"),
        "draw_discard_or_mill": ({"replacement_resume_kind", "draw_discard", "selected_card",
            "replacement_selections", "replacement_batch", "replacement_effects"},
            "draw discard or mill continuation"),
        "draw_library_choice_move": ({"replacement_resume_kind", "draw_library_choice",
            "replacement_selections", "replacement_batch", "replacement_effects"},
            "draw library choice hand movement"),
    }
    shape = shapes.get(resume_kind)
    if shape is None:
        raise ReplacementEffectError(
            "Unknown replacement continuation resume kind"
        )
    fields, field_name = shape
    if resume_kind in {"semantic", "combat_damage", "mana_payment"} and "damage_proposal_ids" in value:
        fields = fields | {"damage_proposal_ids"}
    if resume_kind=='semantic_intent_completion' and 'completed_choice' in value:
        fields=fields|{'completed_choice'}
    exact_fields(value, fields, field_name=field_name)
    return resume_kind


def _decode_batch_and_effects(
    value: Mapping[str, Any],
) -> tuple[ReplacementEventBatch, tuple[ReplacementEffect, ...]]:
    batch_value = value.get("replacement_batch")
    if not isinstance(batch_value, Mapping):
        raise ReplacementEffectError(
            "Replacement continuation batch must be an object"
        )
    batch = ReplacementEventBatch.from_dict(batch_value)
    effects = tuple(
        ReplacementEffect.from_dict(effect)
        for effect in mapping_sequence(
            value.get("replacement_effects"),
            field_name="continuation effects",
        )
    )
    if not effects:
        raise ReplacementEffectError(
            "Replacement continuation requires effects"
        )
    return batch, effects


def _decode_turn_boundary_skip(continuation_type, value, batch, effects):
    actor = value["turn_action_actor"]
    frame = value["turn_action_frame"]
    if not isinstance(frame, Mapping) or actor != batch.apnap_order[0]:
        raise ReplacementEffectError("Scheduled skip continuation identity is malformed")
    exact_fields(frame, _TURN_ACTION_FRAME_FIELDS, field_name="scheduled skip frame")
    if (
        frame["active_player"] != actor
        or type(frame["phase_index"]) is not int or frame["phase_index"] < 0
        or type(frame["turn_sequence"]) is not int or frame["turn_sequence"] < 0
        or any(type(frame[field]) is not str or not frame[field] for field in ("phase", "step"))
        or frame["priority_player"] is not None and frame["priority_player"] not in batch.apnap_order
    ):
        raise ReplacementEffectError("Scheduled skip frame values are malformed")
    string_sequence(frame["stack_refs"], field_name="scheduled skip stack")
    if len(batch.events) != 1 or batch.journal:
        raise ReplacementEffectError("Scheduled skip continuation requires one upcoming boundary")
    event, = batch.events
    if (
        event.kind != TURN_BOUNDARY_SKIP_EVENT or event.affected_player != actor
        or event.applied_effects or event.children or event.entry_scope is not None
        or set(event.payload) != {"skipped", "boundary"} or event.payload["skipped"] is not False
        or type(event.payload["boundary"]) is not str
        or event.payload["boundary"] not in {kind.value for kind in TurnBoundary if kind is not TurnBoundary.TURN}
        or len(effects) < 2 or any(effect.event_kind != TURN_BOUNDARY_SKIP_EVENT for effect in effects)
    ):
        raise ReplacementEffectError("Scheduled skip replacement event is malformed")
    return continuation_type(
        batch=batch, effects=effects, resume_kind=TURN_BOUNDARY_SKIP_RESUME,
        turn_action_actor=actor, turn_action_frame=FrozenMap(frame),
        held_triggers=_decode_held_turn_triggers(value),
    )


def _decode_turn_start_skip(continuation_type, value, batch, effects):
    actor = value["turn_action_actor"]
    frame = value["turn_action_frame"]
    entry = value["held_turn_entry"]
    if not isinstance(frame, Mapping) or not isinstance(entry, Mapping):
        raise ReplacementEffectError("Pending extra turn requires a retained turn and frame")
    exact_fields(frame, _TURN_ACTION_FRAME_FIELDS, field_name="extra-turn replacement frame")
    exact_fields(entry, {"turn_id", "player", "extra", "source", "created_sequence", "skip_steps"},
                 field_name="pending extra turn")
    if (
        actor not in batch.apnap_order or entry["player"] != actor or type(entry["extra"]) is not bool
        or type(entry["turn_id"]) is not str or not entry["turn_id"]
        or entry["source"] is not None and type(entry["source"]) is not str
        or type(frame["active_player"]) is not str or not frame["active_player"]
        or type(frame["phase_index"]) is not int or frame["phase_index"] < 0
        or type(frame["turn_sequence"]) is not int or frame["turn_sequence"] < 0
        or type(entry["created_sequence"]) is not int or not 0 <= entry["created_sequence"] <= frame["turn_sequence"]
        or type(entry["skip_steps"]) is not list or entry["skip_steps"]
        or any(type(frame[field]) is not str or not frame[field] for field in ("phase", "step"))
        or frame["priority_player"] is not None and frame["priority_player"] not in batch.apnap_order
    ):
        raise ReplacementEffectError("Pending extra-turn identity is malformed")
    string_sequence(frame["stack_refs"], field_name="extra-turn replacement stack")
    if len(batch.events) != 1 or batch.journal:
        raise ReplacementEffectError("Extra-turn replacement requires one upcoming turn")
    event, = batch.events
    identity = f"turn-start:{entry['turn_id']}"
    if (event.event_id != identity or batch.batch_id != identity
            or event.kind != TURN_BOUNDARY_SKIP_EVENT or event.affected_player != actor
            or event.applied_effects or event.children or event.entry_scope is not None
            or event.payload != {"skipped": False, "boundary": "turn", "turn_id": entry["turn_id"]}
            or len(effects) < 2 or any(effect.event_kind != TURN_BOUNDARY_SKIP_EVENT for effect in effects)):
        raise ReplacementEffectError("Extra-turn replacement event is malformed")
    # Only a counted grant with a distinct rider can suspend a normal
    # turn. A static extra-turn choice cannot be recast as a normal one.
    if entry["extra"] and entry["turn_id"].startswith("N") and entry["turn_id"][1:].isdecimal():
        raise ReplacementEffectError("Normal turn cannot become an extra turn")
    if not entry["extra"]:
        if (entry["source"] is not None or entry["created_sequence"] != frame["turn_sequence"]
                or len(effects) != 2 or not entry["turn_id"].startswith("N")):
            raise ReplacementEffectError("Malformed scheduled normal turn")
        plain, rider = effects
        if (plain.source_id != plain.effect_id or rider.source_id != plain.source_id
                or rider.effect_id != turn_skip_rider_id(plain.effect_id)):
            raise ReplacementEffectError("Malformed normal turn skip options")
    return continuation_type(
        batch=batch, effects=effects, resume_kind=TURN_START_SKIP_RESUME,
        turn_action_actor=actor, turn_action_frame=FrozenMap(frame), held_turn_entry=FrozenMap(entry),
    )


def _decode_turn_counter_action_continuation(
    continuation_type: type[ReplacementContinuation],
    value: Mapping[str, Any],
    batch: ReplacementEventBatch,
    effects: tuple[ReplacementEffect, ...],
) -> ReplacementContinuation:
    action_kind = value["turn_action_kind"]
    actor = value["turn_action_actor"]
    frame = value["turn_action_frame"]
    if (
        action_kind != "saga_lore"
        or type(actor) is not str
        or not actor
        or actor not in batch.apnap_order
        or not isinstance(frame, Mapping)
    ):
        raise ReplacementEffectError(
            "Turn-counter continuation identity is malformed"
        )
    exact_fields(
        frame,
        _TURN_ACTION_FRAME_FIELDS,
        field_name="turn-counter action frame",
    )
    stack_refs = frame["stack_refs"]
    if (
        frame["active_player"] != actor
        or frame["phase"] != "precombat_main"
        or frame["step"] != "main"
        or type(frame["phase_index"]) is not int
        or frame["phase_index"] < 0
        or type(frame["turn_sequence"]) is not int
        or frame["turn_sequence"] < 1
        or frame["priority_player"] is not None
        or not isinstance(stack_refs, (list, tuple))
        or any(type(item) is not str or not item for item in stack_refs)
        or len(stack_refs) != len(set(stack_refs))
    ):
        raise ReplacementEffectError(
            "Turn-counter continuation frame values are malformed"
        )
    if not batch.events:
        raise ReplacementEffectError(
            "Turn-counter continuation requires counter events"
        )
    for event in batch.events:
        payload = event.payload
        affected = event.affected_object
        if (
            event.kind != "counter.place"
            or event.affected_player is not None
            or affected is None
            or affected.controller != actor
            or event.children
            or payload.get("placing_player") != actor
            or payload.get("target_controller") != actor
            or payload.get("target_zone") != "battlefield"
            or payload.get("target_kind") != "permanent"
            or payload.get("counter_name") != "lore"
            or payload.get("requested_amount") != 1
            or type(payload.get("amount")) is not int
            or payload.get("amount", 0) < 1
            or payload.get("source") is not None
            or payload.get("effect_generated") is not False
            or payload.get("prospective_subject") is not None
            or "saga" not in payload.get("target_types", ())
            or type(payload.get("target_logical_object_id")) is not str
            or not payload.get("target_logical_object_id")
        ):
            raise ReplacementEffectError(
                "Turn-counter continuation event is malformed"
            )
    return continuation_type(
        batch=batch,
        effects=effects,
        resume_kind="turn_counter_action",
        replacement_selections=_decode_combat_selections(value),
        turn_action_kind=action_kind,
        turn_action_actor=actor,
        turn_action_frame=FrozenMap(frame),
        held_triggers=_decode_held_turn_triggers(value),
    )


def _decode_held_turn_triggers(value):
    try:
        held = tuple(
            PendingTriggerItem.from_dict(item)
            for item in mapping_sequence(value["held_triggers"], field_name="turn held triggers")
        )
    except TriggerBatchError as exc:
        raise ReplacementEffectError(str(exc)) from exc
    if len(held) != len({item.payload["stack_id"] for item in held}) or len(held) != len({item.ref for item in held}):
        raise ReplacementEffectError("Held turn triggers must be unique")
    return held


def _decode_typed_selection(item: Mapping[str, Any]) -> FrozenMap:
    expected = {"effect_id"}
    if "allocation" in item:
        expected.add("allocation")
    if "event_id" in item:
        expected.add("event_id")
    if "token_event_id" in item:
        from ..semantic_runtime.graveyard_exile import direct_token_event_ref

        if (direct_token_event_ref(item.get("event_id")) is None
                or type(item["token_event_id"]) is not str or not item["token_event_id"]):
            raise ReplacementEffectError("A nested token selection requires its original departure")
        expected.add("token_event_id")
    if 'objects' in item:expected.add('objects')
    if expected == {"effect_id"}:
        raise ReplacementEffectError(
            "Typed continuation selection has no typed payload"
        )
    exact_fields(
        item,
        expected,
        field_name="typed continuation selection",
    )
    if not isinstance(item["effect_id"], str) or not item["effect_id"]:
        raise ReplacementEffectError(
            "Typed continuation selection is malformed"
        )
    if "allocation" in item and not isinstance(item["allocation"], Mapping):
        raise ReplacementEffectError(
            "Typed continuation selection is malformed"
        )
    if 'objects' in item:
        objects=item['objects']
        if (not isinstance(objects,(list,tuple)) or any(type(v) is not str or not v for v in objects)
                or len(set(objects))!=len(objects) or 'allocation' in item):
            raise ReplacementEffectError('Typed continuation object choices are malformed')
    if "event_id" in item and (
        not isinstance(item["event_id"], str) or not item["event_id"]
    ):
        raise ReplacementEffectError(
            "Typed continuation event identity is malformed"
        )
    return FrozenMap(item)


def _decode_combat_selections(
    value: Mapping[str, Any],
) -> tuple[str | FrozenMap, ...]:
    parsed: list[str | FrozenMap] = []
    for item in sequence(
        value["replacement_selections"],
        field_name="continuation selections",
    ):
        if isinstance(item, str) and item:
            parsed.append(item)
        elif isinstance(item, Mapping):
            parsed.append(_decode_typed_selection(item))
        else:
            raise ReplacementEffectError(
                "Replacement continuation selections must be canonical strings"
            )
    return tuple(parsed)


def _decode_damage_proposal_ids(value, batch) -> tuple[str, ...]:
    if "damage_proposal_ids" not in value:
        return ()
    ids = value["damage_proposal_ids"]
    if (
        not isinstance(ids, (list, tuple)) or not ids
        or any(type(item) is not str or not item or item != item.strip() for item in ids)
        or len(ids) != len(set(ids))
        or not batch.events
        or any(event.kind not in {"damage", "damage.results"} for event in batch.events)
    ):
        raise ReplacementEffectError("Damage replacement lost its original proposal identities")
    return tuple(ids)


def _decode_combat_continuation(
    continuation_type: type[ReplacementContinuation],
    value: Mapping[str, Any],
    batch: ReplacementEventBatch,
    effects: tuple[ReplacementEffect, ...],
) -> ReplacementContinuation:
    return continuation_type(
        batch=batch,
        effects=effects,
        resume_kind="combat_damage",
        combat_assignments=tuple(
            FrozenMap(item)
            for item in mapping_sequence(
                value["combat_assignments"],
                field_name="combat assignments",
            )
        ),
        replacement_selections=_decode_combat_selections(value),
        damage_proposal_ids=_decode_damage_proposal_ids(value, batch),
    )


def _validate_mana_frame(frame: Mapping[str, Any], seat: str, *, allow_combat_payer: bool = False) -> None:
    exact_fields(frame, _MANA_FRAME_FIELDS, field_name="mana-payment frame")
    stack_refs = frame["stack_refs"]
    if not isinstance(stack_refs, (list, tuple)) or any(
        not isinstance(item, str) or not item for item in stack_refs
    ):
        raise ReplacementEffectError(
            "Mana-payment stack frame is malformed"
        )
    if len(stack_refs) != len(set(stack_refs)):
        raise ReplacementEffectError(
            "Mana-payment stack frame repeats an object"
        )
    if (
        not isinstance(frame["active_player"], str)
        or not frame["active_player"]
        or not isinstance(frame["phase"], str)
        or not frame["phase"]
        or not isinstance(frame["step"], str)
        or not frame["step"]
        or type(frame["turn_sequence"]) is not int
        or frame["turn_sequence"] < 0
        or (frame["priority_player"] != seat and not (
            allow_combat_payer and frame['phase']=='combat' and frame['step']=='declare_blockers'))
        or type(frame["priority_epoch"]) is not int
        or frame["priority_epoch"] < 0
    ):
        raise ReplacementEffectError(
            "Mana-payment continuation frame values are malformed"
        )


def _validate_priority_response(
    action: str, response: Mapping[str, Any]
) -> None:
    payment_id = response.get("_mana_payment_id")
    if not isinstance(payment_id, str) or not payment_id:
        raise ReplacementEffectError(
            "Mana-payment continuation requires a stable payment identity"
        )
    if action == "activate" and (
        not isinstance(response.get("source"), str)
        or not response.get("source")
        or not isinstance(response.get("ability"), str)
        or not response.get("ability")
    ):
        raise ReplacementEffectError(
            "Mana-payment activation response is malformed"
        )
    if action == "cast" and (
        not isinstance(response.get("card"), str) or not response.get("card")
    ):
        raise ReplacementEffectError(
            "Mana-payment cast response is malformed"
        )
    if action in {
        "turn_face_up",
        "suspend",
        "stage_cast_lifecycle", "companion_to_hand",
    } and (
        not isinstance(response.get("card"), str) or not response.get("card")
    ):
        raise ReplacementEffectError(
            "Mana-payment special-action response is malformed"
        )
    if action == "unlock_room" and any(
        type(response.get(field)) is not str or not response[field]
        for field in ("card", "door", "room_incarnation")
    ):
        raise ReplacementEffectError("Mana-payment Room unlock response is malformed")


def _validate_replacement_journal(
    response: Mapping[str, Any],
    *,
    event_ids: set[str],
    typed_event_ids: set[str],
) -> None:
    raw = response.get("_mana_replacement_selections")
    if raw is None:
        return
    if not isinstance(raw, Mapping):
        raise ReplacementEffectError(
            "Priority-action replacement journal is malformed"
        )
    for event_id, selections in raw.items():
        if (
            type(event_id) is not str
            or event_id not in event_ids
            or not isinstance(selections, (list, tuple))
            or not selections
        ):
            raise ReplacementEffectError(
                "Priority-action replacement journal is malformed"
            )
        from ..semantic_runtime.graveyard_exile import direct_token_event_ref

        for selection in selections:
            if direct_token_event_ref(event_id) is not None:
                if (event_id not in typed_event_ids or not isinstance(selection, Mapping)
                        or selection.get("event_id") != event_id or "allocation" in selection):
                    raise ReplacementEffectError("Token replacement payment identity changed")
                _decode_typed_selection(selection)
                continue
            if type(selection) is str and bool(selection):
                continue
            if event_id not in typed_event_ids or not isinstance(selection, Mapping):
                raise ReplacementEffectError(
                    "Priority-action replacement journal is malformed"
                )
            fields = set(selection)
            if fields not in (
                {"effect_id", "allocation"},
                {"effect_id", "event_id"},
                {"effect_id", "allocation", "event_id"},
            ):
                raise ReplacementEffectError(
                    "Priority-action replacement journal is malformed"
                )
            if type(selection["effect_id"]) is not str or not selection[
                "effect_id"
            ]:
                raise ReplacementEffectError(
                    "Priority-action replacement journal is malformed"
                )
            selected_event = selection.get("event_id")
            if selected_event is not None and selected_event not in event_ids:
                raise ReplacementEffectError(
                    "Priority-action replacement journal is malformed"
                )
            allocation = selection.get("allocation")
            if allocation is not None and (
                not isinstance(allocation, Mapping)
                or not allocation
                or set(allocation) - event_ids
                or any(
                    type(amount) is not int or amount < 0
                    for amount in allocation.values()
                )
            ):
                raise ReplacementEffectError(
                    "Priority-action replacement journal is malformed"
                )


def _decode_mana_continuation(
    continuation_type: type[ReplacementContinuation],
    value: Mapping[str, Any],
    batch: ReplacementEventBatch,
    effects: tuple[ReplacementEffect, ...],
    *,
    resume_kind: str = "mana_payment",
) -> ReplacementContinuation:
    seat = value["priority_seat"]
    action = value["priority_action"]
    response = value["priority_response"]
    frame = value["priority_frame"]
    if (
        not isinstance(seat, str)
        or not seat
        or action
        not in {
            "cast",
            "activate",
            "turn_face_up",
            "suspend",
            "stage_cast_lifecycle", "companion_to_hand",
            "unlock_room",
            "combat_block_payment",
        }
        or not isinstance(response, Mapping)
        or not isinstance(frame, Mapping)
    ):
        raise ReplacementEffectError(
            "Mana-payment continuation fields are malformed"
        )
    if seat not in batch.apnap_order:
        raise ReplacementEffectError(
            "Mana-payment continuation seat is not in APNAP order"
        )
    _validate_mana_frame(frame, seat, allow_combat_payer=action=='combat_block_payment')
    _validate_priority_response(action, response)
    if action=='combat_block_payment':
        chosen=response.get('_delegated_blocker_frame')
        if (not isinstance(chosen,Mapping) or set(chosen)!={'schema_version','defender','chooser','blocks','turn_sequence','blocker_cursor'}
                or chosen.get('defender')!=seat or type(chosen.get('schema_version')) is not int or chosen['schema_version']!=1
                or not isinstance(chosen.get('blocks'),Mapping)):
            raise ReplacementEffectError('Delegated blocker payment frame is malformed')
    from ..rules.mana_life_result import mana_life_event_belongs_to_payment, mana_life_replacement_event
    from ..rules.mana_point_result import mana_counter_event_belongs_to_payment, mana_counter_replacement_event
    from ..mana_mode_effects import mana_result_event_belongs_to_payment

    prior_mana_event_ids = set()
    if action == "combat_block_payment":
        from ..rules.opponent_block_control import block_payment_prior_event_ids

        prior_mana_event_ids.update(block_payment_prior_event_ids(response))
    damage_proposal_ids = _decode_damage_proposal_ids(value, batch)
    if resume_kind == "face_up_copy":
        from .face_status_copy import face_up_copy_payment_scope

        try:
            event_ids, prior_mana_event_ids = face_up_copy_payment_scope(
                batch, effects, action=action, seat=seat, response=response)
        except ValueError as exc:
            raise ReplacementEffectError(str(exc)) from exc
    elif resume_kind == "priority_action_cost":
        event_ids = _priority_action_cost_event_ids(
            batch,
            effects,
            action=action,
            response=response,
            seat=seat,
        )
        from ..semantic_runtime.graveyard_exile import direct_token_is_pending

        token_result = direct_token_is_pending(batch)
        if action == 'cast' and not token_result:
            event_ids.update(_prior_casting_zone_cost_event_ids(batch, response, seat=seat))
        if action == 'activate' and len(batch.events) > 1 and not token_result:
            from ..rules.activation_zone_change_costs import counted_activation_replacement_selections
            counted_activation_replacement_selections(response, tuple(
                event.payload['object_ref'] for event in batch.events
            ))
        if action in {"suspend", "stage_cast_lifecycle", "companion_to_hand"}:
            raw_journal = response.get("_mana_replacement_selections")
            if isinstance(raw_journal, Mapping):
                payment_id = str(response.get("_mana_payment_id") or "")
                card_ref = str(response.get("card") or "")
                counter_id = (
                    f"counter.place:{payment_id}:{card_ref}:suspend"
                    if action == "suspend"
                    else None
                )
                event_ids.update(
                    event_id
                    for event_id in raw_journal
                    if type(event_id) is str
                    and (
                        (counter_id is not None and event_id == counter_id)
                        or (
                            event_id.startswith("zone.change:")
                            and event_id.endswith(f":{card_ref}")
                        )
                    )
                )
    elif damage_proposal_ids:
        if len(damage_proposal_ids) != 1:
            raise ReplacementEffectError("A mana damage choice requires one original proposal")
        event_ids = set(damage_proposal_ids)
    else:
        event_ids = {
            event.event_id for event in batch.events if event.kind == "damage"
        }
        if not event_ids or len(event_ids) != len(batch.events):
            raise ReplacementEffectError(
                "Mana-payment continuation event batch is malformed"
            )
    if action == "activate":
        from ..rules.selected_counter_costs import blight_prior_mana_replacement_event_ids

        prior_mana_event_ids.update(blight_prior_mana_replacement_event_ids(response))
        from ..rules.activation.mill_library_cost import mill_cost_continuation

        if mill_cost_continuation(response):
            event_ids.add(f"mill.amount:{seat}")
    elif action == "cast" and BLIGHT_CAST_PAYMENT_FIELD in response:
        from ..rules.casting.blight_costs import blight_cast_prior_mana_event_ids

        prior_mana_event_ids.update(blight_cast_prior_mana_event_ids(response))
    journal = response.get("_mana_replacement_selections")
    if isinstance(journal, Mapping):
        payment_id = response["_mana_payment_id"]
        if (mana_life_replacement_event(batch, response, seat) is not None
                or mana_counter_replacement_event(batch, response, seat) is not None):
            prior_mana_event_ids.update(key for key in journal if mana_result_event_belongs_to_payment(key, payment_id))
        else:
            prior_mana_event_ids.update(key for key in journal if mana_life_event_belongs_to_payment(key, payment_id)
                                        or mana_counter_event_belongs_to_payment(key, payment_id))
    event_ids.update(prior_mana_event_ids)
    from ..semantic_runtime.zone_life_followup import zone_result_event_ref

    typed_result_event_ids = {event_id for event_id in event_ids if zone_result_event_ref(event_id) is not None}
    _validate_replacement_journal(
        response,
        event_ids=event_ids,
        typed_event_ids=event_ids if resume_kind == "mana_payment" else prior_mana_event_ids | typed_result_event_ids,
    )
    return continuation_type(
        batch=batch,
        effects=effects,
        resume_kind=resume_kind,
        priority_seat=seat,
        priority_action=action,
        priority_response=FrozenMap(response),
        priority_frame=FrozenMap(frame),
        damage_proposal_ids=damage_proposal_ids,
    )


def _decode_land_entry_continuation(
    continuation_type: type[ReplacementContinuation],
    value: Mapping[str, Any],
    batch: ReplacementEventBatch,
    effects: tuple[ReplacementEffect, ...],
) -> ReplacementContinuation:
    seat = value["priority_seat"]
    action = value["priority_action"]
    response = value["priority_response"]
    frame = value["priority_frame"]
    if (
        type(seat) is not str
        or not seat
        or action != "play_land"
        or not isinstance(response, Mapping)
        or not isinstance(frame, Mapping)
        or seat not in batch.apnap_order
    ):
        raise ReplacementEffectError(
            "Land-entry continuation fields are malformed"
        )
    _validate_mana_frame(frame, seat)
    action_id = response.get("_entry_action_id")
    card_ref = response.get("card") or response.get("id")
    origin = str(response.get("from") or "hand")
    if (
        type(action_id) is not str
        or not action_id
        or type(card_ref) is not str
        or not card_ref
        or len(batch.events) != 1
    ):
        raise ReplacementEffectError(
            "Land-entry continuation identity is malformed"
        )
    event = batch.events[0]
    affected = event.affected_object
    payload = event.payload
    if (
        event.kind != "zone.change"
        or affected is None
        or affected.controller != seat
        or event.affected_player is not None
        or payload.get("object_ref") != card_ref
        or payload.get("origin") != origin
        or payload.get("destination") != "battlefield"
        or payload.get("destination_controller") != seat
        or not event.event_id.startswith("zone.change:")
        or not event.event_id.endswith(f":{card_ref}")
    ):
        raise ReplacementEffectError(
            "Land-entry continuation event is malformed"
        )
    selections = _decode_combat_selections(value)
    raw_response_selections = response.get("_entry_replacement_selections")
    if not isinstance(raw_response_selections, (list, tuple)) or tuple(
        thaw_value(selection) for selection in selections
    ) != tuple(raw_response_selections):
        raise ReplacementEffectError(
            "Land-entry replacement journal changed in continuation"
        )
    return continuation_type(
        batch=batch,
        effects=effects,
        resume_kind="land_entry",
        replacement_selections=selections,
        priority_seat=seat,
        priority_action=action,
        priority_response=FrozenMap(response),
        priority_frame=FrozenMap(frame),
    )


def _decode_semantic_counter_completion(
    continuation_type: type[ReplacementContinuation],
    value: Mapping[str, Any],
    batch: ReplacementEventBatch,
    effects: tuple[ReplacementEffect, ...],
) -> ReplacementContinuation:
    semantic = value["semantic_choice_continuation"]
    actor = value["semantic_choice_actor"]
    response = value["semantic_choice_response"]
    counter_intent = value["counter_intent"]
    intent_index = value["intent_index"]
    if (
        not isinstance(semantic, Mapping)
        or not isinstance(actor, str)
        or not actor
        or not isinstance(response, Mapping)
        or not isinstance(counter_intent, Mapping)
        or type(intent_index) is not int
        or intent_index < 0
    ):
        raise ReplacementEffectError(
            "Semantic counter-completion continuation fields are malformed"
        )
    return continuation_type(
        batch=batch,
        effects=effects,
        resume_kind="semantic_counter_completion",
        semantic_choice_continuation=FrozenMap(semantic),
        semantic_choice_actor=actor,
        semantic_choice_response=FrozenMap(response),
        intent_index=intent_index,
        counter_intent=FrozenMap(counter_intent),
        replacement_selections=_decode_combat_selections(value),
    )


def _decode_semantic_intent_continuation(
    continuation_type: type[ReplacementContinuation],
    value: Mapping[str, Any],
    batch: ReplacementEventBatch,
    effects: tuple[ReplacementEffect, ...],
    *,
    resume_kind: str,
) -> ReplacementContinuation:
    semantic = value["semantic_choice_continuation"]
    actor = value["semantic_choice_actor"]
    response = value.get("semantic_choice_response")
    semantic_intent = value["semantic_intent"]
    intent_kind = value["semantic_intent_kind"]
    intent_index = value["intent_index"]
    if (
        not isinstance(semantic, Mapping)
        or type(actor) is not str
        or not actor
        or actor not in batch.apnap_order
        or (resume_kind == "semantic_intent_completion" and not isinstance(response, Mapping))
        or not isinstance(semantic_intent, Mapping)
        or intent_kind not in {
            "champion_exile",
            "champion_return",
            "cipher_encode",
            "discard_hand_result",
            "hand_library_redraw",
            "destroy_permanent",
            "destroy_permanent_set",
            "destroy_permanent_targets",
            "create_token",
            "incubate",
            "discover_cleanup",
            "discover_cast",
            "resolving_captured_draw_cast",
            "resolving_active_opponent_hand_cast",
            "resolving_bounded_hand_cast",
            "resolving_exile_land_play",
            "resolving_shared_type_library_play",
            "targeted_graveyard_cast",
            "discarded_card_cast",
            "exile_graveyard_copies",
            "life_change",
            "life_gain_cost_batch",
            "graveyard_library_cost_batch",
            "life_loss_batch",
            "library_selection",
            "move_objects_simultaneously",
            "move_counters",
            "distribute_source_counters",
            "targeted_power_sacrifice_life",
            "counted_sacrifice_token",
            "counted_sacrifice_quantity",
            "exploit_sacrifice",
            "opponent_blight_batch",
            "place_counter_batch",
            "place_counters",
            "place_counters_on_set",
            "place_counters_on_targets",
            "place_player_counters",
            "proliferate",
            "surveil_library",
            "delayed_bottom_draw",
            "library_assimilation",
            "zone_move",
        }
        or type(intent_index) is not int
        or intent_index < 0
    ):
        raise ReplacementEffectError(
            "Semantic intent continuation fields are malformed"
        )
    effect = semantic.get("effect")
    if isinstance(effect, Mapping) and ("grouped_reveal_receipt" in effect or "grouped_assimilation" in effect):
        if intent_kind != "library_assimilation":
            raise ReplacementEffectError("The grouped reveal cannot resume as a different movement")
    if intent_kind == "library_assimilation":
        from ..semantic_runtime.borg_return_intent import validate_library_assimilation_replacement

        try:
            if intent_index != 0 or "completed_choice" in value:
                raise ValueError("The selected library entry must be the first and only pending intent")
            validate_library_assimilation_replacement(
                semantic_intent, semantic, actor, batch, resume_kind=resume_kind, response=response,
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ReplacementEffectError("Invalid library assimilation replacement") from exc
    completed=value.get('completed_choice')
    if 'completed_choice' in value:
        from ..semantic_choices.completed_choice import validated_remaining_completion
        from ..semantic_choices.model import SemanticChoiceError
        try:
            if intent_index!=0:raise SemanticChoiceError('Saved remaining completion starts at its first unpaid intent')
            validated_remaining_completion(completed,continuation=semantic,actor=actor,response=response,
                intent_kind=intent_kind,intent=semantic_intent)
        except (SemanticChoiceError,TypeError,ValueError,KeyError) as exc:
            raise ReplacementEffectError(str(exc)) from exc
    return continuation_type(
        batch=batch,
        effects=effects,
        resume_kind=resume_kind,
        semantic_choice_continuation=FrozenMap(semantic),
        semantic_choice_actor=actor,
        semantic_choice_response=(
            FrozenMap(response) if isinstance(response, Mapping) else None
        ),
        intent_index=intent_index,
        semantic_intent_kind=intent_kind,
        semantic_intent=FrozenMap(semantic_intent),
        completed_choice=FrozenMap(completed) if completed is not None else None,
        replacement_selections=_decode_combat_selections(value),
    )


def _decode_semantic_continuation(
    continuation_type: type[ReplacementContinuation],
    value: Mapping[str, Any],
    batch: ReplacementEventBatch,
    effects: tuple[ReplacementEffect, ...],
) -> ReplacementContinuation:
    effect = value["effect"]
    semantic_frame = value["semantic_frame"]
    if not isinstance(effect, Mapping) or not isinstance(
        semantic_frame, Mapping
    ):
        raise ReplacementEffectError(
            "Semantic replacement continuation mappings are malformed"
        )
    instruction_pointer = value["instruction_pointer"]
    if type(instruction_pointer) is not int or instruction_pointer < 0:
        raise ReplacementEffectError(
            "Replacement continuation instruction pointer is invalid"
        )
    destination = value["destination"]
    if destination is not None and not isinstance(destination, str):
        raise ReplacementEffectError(
            "Replacement continuation destination is malformed"
        )
    if not isinstance(value["note"], str):
        raise ReplacementEffectError(
            "Replacement continuation note is malformed"
        )
    stack_ref = value["stack_ref"]
    if not isinstance(stack_ref, str) or not stack_ref:
        raise ReplacementEffectError(
            "Replacement continuation stack reference is required"
        )
    return continuation_type(
        batch=batch,
        effects=effects,
        resume_kind="semantic",
        stack_ref=stack_ref,
        effect=FrozenMap(effect),
        remaining=tuple(
            FrozenMap(item)
            for item in mapping_sequence(
                value["remaining"], field_name="remaining effects"
            )
        ),
        destination=destination,
        note=value["note"],
        instruction_pointer=instruction_pointer,
        semantic_frame=FrozenMap(semantic_frame),
        damage_proposal_ids=_decode_damage_proposal_ids(value, batch),
    )


def _decode_resolving_entry_continuation(
    continuation_type: type[ReplacementContinuation],
    value: Mapping[str, Any],
    batch: ReplacementEventBatch,
    effects: tuple[ReplacementEffect, ...],
) -> ReplacementContinuation:
    stack_ref = value["stack_ref"]
    destination = value["destination"]
    note = value["note"]
    instruction_pointer = value["instruction_pointer"]
    semantic_frame = value["semantic_frame"]
    if (
        not isinstance(stack_ref, str)
        or not stack_ref
        or (
            destination is not None
            and not isinstance(destination, str)
        )
        or not isinstance(note, str)
        or type(instruction_pointer) is not int
        or instruction_pointer < 0
        or not isinstance(semantic_frame, Mapping)
    ):
        raise ReplacementEffectError(
            "Resolving entry continuation fields are malformed"
        )
    return continuation_type(
        batch=batch,
        effects=effects,
        resume_kind="resolving_entry",
        replacement_selections=_decode_combat_selections(value),
        stack_ref=stack_ref,
        destination=destination,
        note=note,
        instruction_pointer=instruction_pointer,
        semantic_frame=FrozenMap(semantic_frame),
    )
