"""Closed CR 607 normal-cost linked exile play permissions and producers."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256

from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..linked_ability_exile_model import LINKED_ABILITY_EXILE_CAPABILITY
from ..linked_exile_return_model import LINKED_ABILITY_BINDING_PREFIX, validate_linked_ability_binding
from ..replacement.immutable import FrozenMap, thaw_value
from .activation.turn_event_conditions import ACTIVATION_TURN_EVENT_CAPABILITY
from .effect_shape_walkers import nested_effects
from .linked_death_upkeep import SOURCE_COMBAT_DAMAGE, UPKEEP_CONDITION

LINKED_EXILE_PLAY_FIELD = "linked_exile_play"
LINKED_EXILE_PLAY_HANDLER = "action.permission.linked-exile-play.v1"
LINKED_EXILE_PLAY_EVENT = "action.permission"
LINKED_EXILE_PLAY_CAPABILITY = "zone.exile.linked_landfall_play"
LINKED_DRAW_EXILE_PLAY_CAPABILITY = "zone.draw.replacement.linked_exile_turn_play"

# One reserved pair for a closed two-slot grammar. The link separately pins
# the physical source incarnation and the exile stay (CR 400.7, 607.2a).
OPPOSING_DRAW_PAIR = LINKED_ABILITY_BINDING_PREFIX + sha256(b"opposing-library-draw-private-play-v1").hexdigest()[:24]
OPPOSING_DRAW_CAPABILITY = "replacement.draw.exile_opponent_top_face_down_linked_play"


def is_opposing_draw_pair(ability_pair: object) -> bool:
    return type(ability_pair) is str and ability_pair == OPPOSING_DRAW_PAIR


MODE_UPKEEP_OWN_TOP = "upkeep_own_top"
MODE_COMBAT_DAMAGE_PLAYER_TOP = "combat_damage_player_top"
MODE_ENTRY_OWN_GRAVEYARD_PERMANENT = "entry_own_graveyard_permanent_play"
MODE_ACTIVATED_EXILE_OWN_PERMANENT = "activated_exile_own_permanent"
MODE_ACTIVATED_RETURN_EXILED_TO_BATTLEFIELD = "activated_return_exiled_to_battlefield"

_TOP_MODES = frozenset({MODE_UPKEEP_OWN_TOP, MODE_COMBAT_DAMAGE_PLAYER_TOP})
_ACTIVATED_MODES = frozenset({MODE_ACTIVATED_EXILE_OWN_PERMANENT, MODE_ACTIVATED_RETURN_EXILED_TO_BATTLEFIELD})
_PERMANENT_TYPES = ("artifact", "battle", "creature", "enchantment", "land", "planeswalker")
OWN_GRAVEYARD_PERMANENT_TARGET = FrozenMap({
    "zones": ["graveyard"],
    "categories": ["card"],
    "types_any": list(_PERMANENT_TYPES),
    "owner_relation": "you",
    "count": 1,
})
OWN_BATTLEFIELD_PERMANENT_TARGET = FrozenMap({
    "zones": ["battlefield"],
    "categories": ["permanent"],
    "controller_relation": "you",
    "count": 1,
})
_RUNTIME_FIELDS = frozenset({"_runtime_source", "_replacement_selections", "reason"})

ACTIVATED_EXILE_DEPENDENCIES = (
    LINKED_ABILITY_EXILE_CAPABILITY,
    "permanent.exile.effect",
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
)
ACTIVATED_RETURN_DEPENDENCIES = (
    LINKED_ABILITY_EXILE_CAPABILITY,
    "activation.source_zone_change.fixed",
    "zone.change.destination_replacement",
)

UPKEEP_EXILE_DEPENDENCIES = (
    LINKED_EXILE_PLAY_CAPABILITY,
    LINKED_ABILITY_EXILE_CAPABILITY,
    "zone.change.destination_replacement",
    "trigger.placement.apnap",
)
COMBAT_EXILE_DEPENDENCIES = (
    *UPKEEP_EXILE_DEPENDENCIES,
    "trigger.event.normalized_damage",
)
GRAVEYARD_PLAY_DEPENDENCIES = (
    LINKED_EXILE_PLAY_CAPABILITY,
    LINKED_ABILITY_EXILE_CAPABILITY,
    "zone.change.destination_replacement",
    "trigger.placement.apnap",
    "target.revalidate_resolution",
)
PERMISSION_BASE_DEPENDENCIES = (
    LINKED_EXILE_PLAY_CAPABILITY,
    LINKED_ABILITY_EXILE_CAPABILITY,
)
PERMISSION_OPPONENT_LIFE_DEPENDENCIES = (
    *PERMISSION_BASE_DEPENDENCIES,
    ACTIVATION_TURN_EVENT_CAPABILITY,
)
PERMISSION_OPPOSING_DRAW_DEPENDENCIES = (*PERMISSION_BASE_DEPENDENCIES, OPPOSING_DRAW_CAPABILITY)
PERMISSION_PER_PLAYER_DRAW_DEPENDENCIES = (
    *PERMISSION_BASE_DEPENDENCIES,
    LINKED_DRAW_EXILE_PLAY_CAPABILITY,
)


@dataclass(frozen=True, slots=True)
class LinkedExilePlaySpec:
    ability_pair: str
    own_turn_only: bool = False
    require_opponent_lost_life: bool = False
    per_player_same_turn: bool = False

    def __post_init__(self):
        validate_linked_ability_binding(self.ability_pair)
        if (
            type(self.own_turn_only) is not bool
            or type(self.require_opponent_lost_life) is not bool
            or type(self.per_player_same_turn) is not bool
        ):
            raise ValueError("Linked exile play conditions must be booleans")

        if is_opposing_draw_pair(self.ability_pair) and (
            self.own_turn_only or self.require_opponent_lost_life or self.per_player_same_turn
        ):
            raise ValueError("Private linked draw play requires the unqualified exiler permission")

    def descriptor(self):
        data = {
            "handler_id": LINKED_EXILE_PLAY_HANDLER,
            "event": LINKED_EXILE_PLAY_EVENT,
            "schema_version": 1,
            "ability_pair": self.ability_pair,
            "own_turn_only": self.own_turn_only,
            "require_opponent_lost_life": self.require_opponent_lost_life,
        }
        if self.per_player_same_turn:
            data["per_player_same_turn"] = True
        if is_opposing_draw_pair(self.ability_pair):
            data["private_exiler"] = True
        return data

    @classmethod
    def from_descriptor(cls, value):
        base_keys = {
            "handler_id",
            "event",
            "schema_version",
            "ability_pair",
            "own_turn_only",
            "require_opponent_lost_life",
        }
        if not isinstance(value, Mapping) or set(value) not in (
            base_keys, base_keys | {"per_player_same_turn"}, base_keys | {"private_exiler"},
        ):
            raise ValueError("Linked exile play requires its closed versioned descriptor")
        per_player = value.get("per_player_same_turn", False)
        if (
            type(value["schema_version"]) is not int
            or type(value["own_turn_only"]) is not bool
            or type(value["require_opponent_lost_life"]) is not bool
            or type(value.get("private_exiler", False)) is not bool
            or type(per_player) is not bool
        ):
            raise ValueError("Linked exile play descriptor fields have invalid types")
        spec = cls(
            value["ability_pair"],
            own_turn_only=value["own_turn_only"],
            require_opponent_lost_life=value["require_opponent_lost_life"],
            per_player_same_turn=per_player,
        )
        if dict(value) != spec.descriptor():
            raise ValueError("Linked exile play descriptor has the wrong handler, event, or version")
        return spec


def linked_exile_play_top_effect(binding_id: str, mode: str, *, player: str | None = None):
    validate_linked_ability_binding(binding_id)
    if mode not in _TOP_MODES:
        raise ValueError("Unsupported linked exile top-library mode")
    target_player = player if player is not None else (
        "$controller" if mode == MODE_UPKEEP_OWN_TOP else "$context.player"
    )
    return {
        "op": "exile_top_library_card",
        "player": target_player,
        LINKED_EXILE_PLAY_FIELD: {
            "schema_version": 1,
            "mode": mode,
            "binding_id": binding_id,
        },
    }


def linked_exile_play_graveyard_effect(binding_id: str, *, card: str = "$target.0"):
    validate_linked_ability_binding(binding_id)
    return {
        "op": "exile",
        "card": card,
        LINKED_EXILE_PLAY_FIELD: {
            "schema_version": 1,
            "mode": MODE_ENTRY_OWN_GRAVEYARD_PERMANENT,
            "binding_id": binding_id,
        },
    }


def linked_exile_activated_exile_effect(binding_id: str, *, card: str = "$target.0"):
    validate_linked_ability_binding(binding_id)
    return {
        "op": "exile",
        "card": card,
        LINKED_EXILE_PLAY_FIELD: {
            "schema_version": 1,
            "mode": MODE_ACTIVATED_EXILE_OWN_PERMANENT,
            "binding_id": binding_id,
        },
    }


def linked_exile_activated_return_effect(binding_id: str):
    validate_linked_ability_binding(binding_id)
    return {
        "op": "exile",
        LINKED_EXILE_PLAY_FIELD: {
            "schema_version": 1,
            "mode": MODE_ACTIVATED_RETURN_EXILED_TO_BATTLEFIELD,
            "binding_id": binding_id,
        },
    }


def own_graveyard_permanent_target_schema():
    return thaw_value(OWN_GRAVEYARD_PERMANENT_TARGET)


def own_battlefield_permanent_target_schema():
    return thaw_value(OWN_BATTLEFIELD_PERMANENT_TARGET)


def _decode_producer_payload(effect, *, expected_op: str, allowed_modes: frozenset[str]):
    raw = thaw_value(effect)
    payload = raw.get(LINKED_EXILE_PLAY_FIELD) if isinstance(raw, Mapping) else None
    if (
        not isinstance(raw, Mapping)
        or raw.get("op") != expected_op
        or not isinstance(payload, Mapping)
        or set(payload) != {"schema_version", "mode", "binding_id"}
        or type(payload["schema_version"]) is not int
        or payload["schema_version"] != 1
        or payload["mode"] not in allowed_modes
    ):
        raise ValueError("Linked exile play producer requires its closed versioned instruction")
    validate_linked_ability_binding(payload["binding_id"])
    return payload["binding_id"], payload["mode"], raw


def _linked_exile_roles(program):
    producers = tuple(
        effect for effect in nested_effects((program.effects, program.handlers))
        if LINKED_EXILE_PLAY_FIELD in effect
    )
    readers = tuple(
        row for row in program.handlers
        if row.get("handler_id") == LINKED_EXILE_PLAY_HANDLER
    )
    return producers, readers


def linked_exile_play_dependencies(program):
    from .share_the_spoils import runtime_dependencies as shared_dependencies
    if shared := shared_dependencies(program):
        return shared
    producers, readers = _linked_exile_roles(program)
    if not producers and not readers:
        return ()
    if producers and readers:
        raise ValueError("Linked exile play producer and permission cannot share one program")
    if producers:
        if len(producers) == 1 and producers == tuple(program.effects):
            first_mode = (producers[0].get(LINKED_EXILE_PLAY_FIELD) or {}).get("mode")
            if first_mode in _ACTIVATED_MODES:
                if (
                    program.active_zone != "battlefield"
                    or program.event != "activate"
                    or program.cost_schema is None
                    or any(row.get("handler_id") != "activation.catalog.pinned.v1" for row in program.handlers)
                ):
                    raise ValueError("Linked exile activation requires its original battlefield activated ability")
                binding_id, mode, raw = _decode_producer_payload(
                    producers[0], expected_op="exile", allowed_modes=_ACTIVATED_MODES,
                )
                if mode == MODE_ACTIVATED_EXILE_OWN_PERMANENT:
                    if (
                        raw != linked_exile_activated_exile_effect(binding_id)
                        or not isinstance(program.target_schema, Mapping)
                        or FrozenMap(program.target_schema) != OWN_BATTLEFIELD_PERMANENT_TARGET
                    ):
                        raise ValueError("Linked exile activation producer lost its exact target binding")
                    return ACTIVATED_EXILE_DEPENDENCIES
                if (
                    raw != linked_exile_activated_return_effect(binding_id)
                    or program.target_schema is not None
                ):
                    raise ValueError("Linked exile activation return lost its exact shape")
                return ACTIVATED_RETURN_DEPENDENCIES
    if program.active_zone != "battlefield" or program.cost_schema is not None:
        raise ValueError("Linked exile play requires its original battlefield ability")
    if producers:
        if len(producers) != 1 or producers != tuple(program.effects) or program.handlers:
            raise ValueError("Linked exile play producer requires one standalone trigger effect")
        effect = producers[0]
        op = effect.get("op")
        if op == "exile_top_library_card":
            binding_id, mode, raw = _decode_producer_payload(
                effect, expected_op="exile_top_library_card", allowed_modes=_TOP_MODES,
            )
            if raw != linked_exile_play_top_effect(binding_id, mode):
                raise ValueError("Linked exile play top-library instruction changed its player binding")
            if mode == MODE_UPKEEP_OWN_TOP:
                expected_event, expected_condition, required = (
                    "step.begin", UPKEEP_CONDITION, UPKEEP_EXILE_DEPENDENCIES,
                )
            else:
                expected_event, expected_condition, required = (
                    "damage.dealt", SOURCE_COMBAT_DAMAGE, COMBAT_EXILE_DEPENDENCIES,
                )
            if (
                program.event != expected_event
                or FrozenMap(program.event_condition or {}) != FrozenMap(expected_condition)
                or program.target_schema is not None
            ):
                raise ValueError("Linked exile play top-library trigger lost its exact event or condition")
            return required
        if op == "exile":
            binding_id, _mode, raw = _decode_producer_payload(
                effect,
                expected_op="exile",
                allowed_modes=frozenset({MODE_ENTRY_OWN_GRAVEYARD_PERMANENT}),
            )
            if raw != linked_exile_play_graveyard_effect(binding_id):
                raise ValueError("Linked exile play graveyard instruction changed its target binding")
            if (
                program.event != "permanent.enter.self"
                or program.event_condition is not None
                or not isinstance(program.target_schema, Mapping)
                or FrozenMap(program.target_schema) != OWN_GRAVEYARD_PERMANENT_TARGET
            ):
                raise ValueError("Linked exile play graveyard trigger lost its exact entry event or target")
            return GRAVEYARD_PLAY_DEPENDENCIES
        raise ValueError("Unsupported linked exile play producer operation")
    if (
        len(readers) != 1
        or readers != tuple(program.handlers)
        or program.effects
        or program.event != LINKED_EXILE_PLAY_EVENT
        or program.target_schema is not None
        or program.event_condition is not None
    ):
        raise ValueError("Linked exile play permission requires one standalone static handler")
    spec = LinkedExilePlaySpec.from_descriptor(readers[0])
    if is_opposing_draw_pair(spec.ability_pair):
        return PERMISSION_OPPOSING_DRAW_DEPENDENCIES
    if spec.per_player_same_turn:
        return PERMISSION_PER_PLAYER_DRAW_DEPENDENCIES
    return PERMISSION_OPPONENT_LIFE_DEPENDENCIES if spec.require_opponent_lost_life else PERMISSION_BASE_DEPENDENCIES


def _require_resolving_producer(host, effect, *, actor, expected_op: str, allowed_modes: frozenset[str]):
    runtime = effect.get("_runtime_source")
    stack_ref = runtime.get("stack_ref") if isinstance(runtime, Mapping) else None
    item = next((candidate for candidate in host.state.stack if candidate.ref == stack_ref), None)
    if (
        item is None
        or item.kind not in {"triggered_ability", "triggered_ability_copy"}
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
    ):
        raise GameRuleError("Linked exile play producer requires its resolving trigger")
    instruction = {key: value for key, value in effect.items() if key not in _RUNTIME_FIELDS}
    try:
        binding_id, mode, raw = _decode_producer_payload(
            instruction, expected_op=expected_op, allowed_modes=allowed_modes,
        )
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    program = host.semantics.get(item.semantic_key)
    expected_template = (
        linked_exile_play_top_effect(binding_id, mode)
        if expected_op == "exile_top_library_card"
        else linked_exile_play_graveyard_effect(binding_id)
    )
    if (
        program is None
        or not host.semantic_program_is_current_trusted(program)
        or tuple(program.effects) != (expected_template,)
    ):
        raise GameRuleError("Linked exile play producer lost its trusted original program")
    try:
        source = ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id"))
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    return item, source, binding_id, mode, raw


def apply_linked_exile_play_top(host, effect, *, actor, reason):
    from ..linked_ability_exile_state import exile_for_linked_ability

    item, source, binding_id, mode, raw = _require_resolving_producer(
        host,
        effect,
        actor=actor,
        expected_op="exile_top_library_card",
        allowed_modes=_TOP_MODES,
    )
    if set(raw) != {"op", "player", LINKED_EXILE_PLAY_FIELD}:
        raise GameRuleError("Linked exile play top-library instruction is malformed")
    player = raw["player"]
    if type(player) is not str or not player:
        raise GameRuleError("Linked exile play top-library instruction requires a player seat")
    if mode == MODE_UPKEEP_OWN_TOP:
        if player != actor or item.context.get("event") != "step.begin" or item.context.get("step") != "upkeep":
            raise GameRuleError("Linked upkeep exile requires the original controller upkeep trigger")
    elif (
        item.context.get("event") != "damage.dealt"
        or item.context.get("combat") is not True
        or item.context.get("target_kind") != "player"
        or item.context.get("player") != player
    ):
        raise GameRuleError("Linked combat-damage exile requires the original damaged player")
    if player not in host.active_seats:
        return None
    library = host.state.players[player].zones["library"]
    if not library:
        return None
    moved = exile_for_linked_ability(
        host,
        card=host.state.cards[library[-1]],
        source=source,
        ability_pair=binding_id,
        reason=reason,
        replacement_selections=effect.get("_replacement_selections", ()),
    )
    return moved[0] if moved else None


def apply_linked_exile_play_effect(host, effect, *, actor, reason):
    payload = effect.get(LINKED_EXILE_PLAY_FIELD)
    mode = payload.get("mode") if isinstance(payload, Mapping) else None
    if mode in _ACTIVATED_MODES:
        return _apply_linked_exile_activation(host, effect, actor=actor, reason=reason, expected_mode=mode)
    return apply_linked_exile_play_graveyard(host, effect, actor=actor, reason=reason)


def _apply_linked_exile_activation(host, effect, *, actor, reason, expected_mode: str):
    from ..linked_ability_exile_state import current_linked_ability_exile, exile_for_linked_ability
    from ..linked_exile_return import return_linked_exiled_objects
    from ..linked_exile_return_model import LinkedExileReturnSpec

    runtime = effect.get("_runtime_source")
    stack_ref = runtime.get("stack_ref") if isinstance(runtime, Mapping) else None
    item = next((candidate for candidate in host.state.stack if candidate.ref == stack_ref), None)
    if (
        item is None
        or item.kind not in {"activated_ability", "activated_ability_copy"}
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
    ):
        raise GameRuleError("Linked exile activation requires its resolving activated ability")
    instruction = {key: value for key, value in effect.items() if key not in _RUNTIME_FIELDS}
    try:
        binding_id, mode, raw = _decode_producer_payload(
            instruction, expected_op="exile", allowed_modes=frozenset({expected_mode}),
        )
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    program = host.semantics.get(item.semantic_key)
    expected_template = (
        linked_exile_activated_exile_effect(binding_id)
        if mode == MODE_ACTIVATED_EXILE_OWN_PERMANENT
        else linked_exile_activated_return_effect(binding_id)
    )
    if (
        program is None
        or not host.semantic_program_is_current_trusted(program)
        or tuple(program.effects) != (expected_template,)
    ):
        raise GameRuleError("Linked exile activation lost its trusted original program")
    try:
        source = ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id"))
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if mode == MODE_ACTIVATED_EXILE_OWN_PERMANENT:
        target_ref = raw.get("card")
        if (
            type(target_ref) is not str
            or not target_ref
            or item.context.get("targets_revalidated") is not True
            or tuple(item.targets) != (target_ref,)
        ):
            raise GameRuleError("Linked exile activation requires its original revalidated target")
        card = host._resolve_object(actor, target_ref, zones={"battlefield"})
        if card.controller != actor:
            raise GameRuleError("Linked exile activation requires a permanent you control")
        moved = exile_for_linked_ability(
            host,
            card=card,
            source=source,
            ability_pair=binding_id,
            reason=reason,
            replacement_selections=effect.get("_replacement_selections", ()),
        )
        return moved[0] if moved else None
    identities = current_linked_ability_exile(host, source=source, ability_pair=binding_id)
    if not identities:
        return []
    return return_linked_exiled_objects(
        host,
        {
            "op": "return_linked_exiled_objects",
            "objects": [identity.to_dict() for identity in identities],
            "spec": LinkedExileReturnSpec(controller="actor").to_dict(),
            "_runtime_source": runtime,
            "_replacement_selections": effect.get("_replacement_selections", ()),
        },
        actor=actor,
        operation="return_linked_exiled_objects",
        reason=reason,
    )


def apply_linked_exile_play_graveyard(host, effect, *, actor, reason):
    from ..impulse_access import grant_linked_normal_play
    from ..linked_ability_exile_state import exile_for_linked_ability

    item, source, binding_id, _mode, raw = _require_resolving_producer(
        host,
        effect,
        actor=actor,
        expected_op="exile",
        allowed_modes=frozenset({MODE_ENTRY_OWN_GRAVEYARD_PERMANENT}),
    )
    if set(raw) != {"op", "card", LINKED_EXILE_PLAY_FIELD}:
        raise GameRuleError("Linked exile play graveyard instruction is malformed")
    target_ref = raw["card"]
    if (
        type(target_ref) is not str
        or not target_ref
        or item.context.get("event") != "permanent.enter"
        or item.context.get("targets_revalidated") is not True
        or tuple(item.targets) != (target_ref,)
    ):
        raise GameRuleError("Linked graveyard exile requires its original revalidated target")
    card = host._resolve_object(actor, target_ref, zones={"graveyard"})
    if card.owner != actor or not card.is_card_object:
        raise GameRuleError("Linked graveyard exile requires an owned card in your graveyard")
    types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    if not set(types).intersection(_PERMANENT_TYPES):
        raise GameRuleError("Linked graveyard exile requires a permanent card")
    moved = exile_for_linked_ability(
        host,
        card=card,
        source=source,
        ability_pair=binding_id,
        reason=reason,
        replacement_selections=effect.get("_replacement_selections", ()),
    )
    if card.zone == "exile" and not card.face_down:
        grant_linked_normal_play(host, card=card, actor=actor)
    return moved[0] if moved else None
