"""Hidden-information-safe nonland discard batch exile and same-turn cast."""

from __future__ import annotations

from collections.abc import Mapping

from ..discard_effect_origin import DISCARD_BATCH_CAPABILITY, DISCARD_BATCH_EVENT
from ..errors import GameRuleError
from ..fixed_top_exile import CHOSEN_IMPULSE_CAPABILITY
from ..impulse_access_model import ImpulseAccessDuration, TemporaryCastPermissionGrant
from ..replacement.immutable import FrozenMap, thaw_value
from ..zone_transitions import ZoneTransitionOwner

NONLAND_DISCARD_CAST_FIELD = "nonland_discard_exile_cast"
NONLAND_DISCARD_COUNT_FIELD = "nonland_discard_count"
NONLAND_DISCARD_GRAVEYARD_FIELD = "nonland_discard_graveyard_cards"
NONLAND_DISCARD_OFFERED_FIELD = "_nonland_discard_cast_offered"
NONLAND_DISCARD_MOVE_FIELD = "nonland_discard_exile_cast_move"

NONLAND_DISCARD_DEPENDENCIES = (
    DISCARD_BATCH_CAPABILITY,
    "zone.exile.own_discard_occurrence",
    "zone.impulse_access.own_discard_occurrence",
    CHOSEN_IMPULSE_CAPABILITY,
    "effect.choice.optional_fixed",
    "zone.change.destination_replacement",
    "trigger.placement.apnap",
)
NONLAND_DISCARD_BODY = (
    "you may exile one of them from your graveyard. if you do, you may cast it this turn."
)
_RUNTIME_FIELDS = frozenset({"_runtime_source", "_replacement_selections", "reason"})


def nonland_discard_condition():
    return {
        "all": [
            {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
            {"field": NONLAND_DISCARD_COUNT_FIELD, "op": "gte", "value": 1},
        ]
    }


def nonland_discard_cast_effect():
    return {"op": "choose_objects", NONLAND_DISCARD_CAST_FIELD: 1}


def nonland_discard_move_effect(entry: Mapping[str, object]):
    return {
        "op": "move_if_in_zone",
        NONLAND_DISCARD_MOVE_FIELD: 1,
        "card": entry["ref"],
        "object_id": entry["object_id"],
        "owner": entry["owner"],
        "expected_zone_change_counter": entry["zone_change_counter"],
        "from": "graveyard",
        "destination": "exile",
    }


def uses_nonland_discard_cast(effect):
    return isinstance(effect, Mapping) and (
        NONLAND_DISCARD_CAST_FIELD in effect or NONLAND_DISCARD_MOVE_FIELD in effect
    )


def nonland_discard_cast_program_dependencies(program):
    if not any(uses_nonland_discard_cast(effect) for effect in program.effects):
        return ()
    if (
        program.event != DISCARD_BATCH_EVENT
        or program.active_zone != "battlefield"
        or program.handlers
        or program.cost_schema is not None
        or program.target_schema is not None
        or len(program.effects) != 1
        or FrozenMap(program.effects[0]) != FrozenMap(nonland_discard_cast_effect())
        or type(program.effects[0].get(NONLAND_DISCARD_CAST_FIELD)) is not int
        or thaw_value(program.event_condition) != nonland_discard_condition()
    ):
        raise ValueError("Nonland discard exile-cast requires its exact batch trigger and condition")
    return NONLAND_DISCARD_DEPENDENCIES


def _decode_entry(raw):
    if (
        not isinstance(raw, Mapping)
        or set(raw) != {"object_id", "ref", "owner", "zone_change_counter"}
        or any(type(raw[k]) is not str or not raw[k] for k in ("object_id", "ref", "owner"))
        or type(raw["zone_change_counter"]) is not int
        or raw["zone_change_counter"] < 1
    ):
        raise ValueError("Nonland discard graveyard entry is malformed")
    return {
        "object_id": raw["object_id"],
        "ref": raw["ref"],
        "owner": raw["owner"],
        "zone_change_counter": raw["zone_change_counter"],
    }


def _matching_card(host, entry, actor):
    card = host.state.cards.get(entry["object_id"])
    if (
        card is None
        or card.zone != "graveyard"
        or not card.is_card_object
        or card.owner != actor
        or entry["owner"] != actor
        or card.ref != entry["ref"]
        or card.zone_change_counter != entry["zone_change_counter"]
    ):
        return None
    types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    if "land" in types:
        return None
    return card


def nonland_discard_choice_refs(host, item, actor, effect):
    if FrozenMap({k: v for k, v in effect.items() if k != NONLAND_DISCARD_OFFERED_FIELD}) != FrozenMap(
        nonland_discard_cast_effect()
    ):
        raise GameRuleError("Nonland discard choice instruction is malformed")
    if (
        item is None
        or item.kind not in {"triggered_ability", "triggered_ability_copy"}
        or item.controller != actor
        or item.context.get("event") != DISCARD_BATCH_EVENT
        or item.context.get("previous_controller") != actor
    ):
        raise GameRuleError("Nonland discard choice requires its resolving batch trigger")
    raw_entries = item.context.get(NONLAND_DISCARD_GRAVEYARD_FIELD, ())
    if not isinstance(raw_entries, (list, tuple)):
        raise GameRuleError("Nonland discard graveyard entries must be a list")
    refs = []
    seen = set()
    for raw in raw_entries:
        try:
            entry = _decode_entry(raw)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        if entry["ref"] in seen:
            continue
        if _matching_card(host, entry, actor) is not None:
            seen.add(entry["ref"])
            refs.append(entry["ref"])
    return tuple(refs)


def apply_nonland_discard_exile_cast(host, effect, *, actor, reason):
    from ..impulse_access import grant_temporary_cast_permission

    runtime = effect.get("_runtime_source")
    stack_ref = runtime.get("stack_ref") if isinstance(runtime, Mapping) else None
    item = next((candidate for candidate in host.state.stack if candidate.ref == stack_ref), None)
    if (
        item is None
        or item.kind not in {"triggered_ability", "triggered_ability_copy"}
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
        or item.context.get("event") != DISCARD_BATCH_EVENT
        or item.context.get("previous_controller") != actor
    ):
        raise GameRuleError("Nonland discard exile-cast requires its resolving trigger")
    instruction = {key: value for key, value in effect.items() if key not in _RUNTIME_FIELDS}
    expected_keys = {
        "op",
        NONLAND_DISCARD_MOVE_FIELD,
        "card",
        "object_id",
        "owner",
        "expected_zone_change_counter",
        "from",
        "destination",
    }
    if (
        set(instruction) != expected_keys
        or instruction["op"] != "move_if_in_zone"
        or type(instruction[NONLAND_DISCARD_MOVE_FIELD]) is not int
        or instruction[NONLAND_DISCARD_MOVE_FIELD] != 1
        or instruction["from"] != "graveyard"
        or instruction["destination"] != "exile"
    ):
        raise GameRuleError("Nonland discard exile-cast move instruction is malformed")
    try:
        entry = _decode_entry({
            "object_id": instruction["object_id"],
            "ref": instruction["card"],
            "owner": instruction["owner"],
            "zone_change_counter": instruction["expected_zone_change_counter"],
        })
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    allowed_entries = item.context.get(NONLAND_DISCARD_GRAVEYARD_FIELD, ())
    if not isinstance(allowed_entries, (list, tuple)) or entry not in [
        _decode_entry(raw) for raw in allowed_entries
    ]:
        raise GameRuleError("Chosen card did not come from this nonland discard batch")
    card = _matching_card(host, entry, actor)
    if card is None:
        return None
    moved = ZoneTransitionOwner(host).move_card(
        card.object_id,
        "exile",
        reason=reason,
        semantic_events=True,
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
    )
    if moved.zone == "exile" and not moved.face_down:
        grant_temporary_cast_permission(
            host,
            card=moved,
            grant=TemporaryCastPermissionGrant(
                player=actor,
                without_mana_cost=False,
                duration=ImpulseAccessDuration.END_OF_TURN,
                not_before_turn_sequence=None,
                source=item.ref,
            ),
            reason=reason,
        )
    return moved
