"""Closed results of committed targeted battlefield exile."""

from dataclasses import dataclass
from typing import Any, Mapping

from ..fixed_token_production import FIXED_DISTRIBUTED_TOKEN_CAPABILITY_ID
from ..replacement.immutable import FrozenMap, thaw_value
from .committed_quantity_followups import fixed_followup_capabilities, fixed_quantity_effect


TARGET_EXILE_TOKEN_CAPABILITY = "permanent.exile.target_controller_token_result"
TARGET_EXILE_TOKEN_MECHANIC = "committed-target-exile-controller-tokens"
TARGET_EXILE_OPERATION = "exile_permanent_targets"


@dataclass(frozen=True, slots=True)
class TargetedExileTokenFollowup:
    token: FrozenMap

    def __post_init__(self) -> None:
        token = fixed_quantity_effect(self.token)
        if (
            token["op"] != "create_token" or "tapped" in token
            or not token["characteristics"]["type_line"].startswith("Token Creature — ")
        ):
            raise ValueError("Targeted exile results require a fixed creature token")
        object.__setattr__(self, "token", token)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any], *, actor: str | None = None) -> "TargetedExileTokenFollowup":
        if (
            not isinstance(value, Mapping) or set(value) != {"schema_version", "token"}
            or type(value["schema_version"]) is not int or value["schema_version"] != 1
        ):
            raise ValueError("Targeted exile token follow-up is malformed")
        token = value["token"]
        if actor is not None and isinstance(token, Mapping) and token.get("controller") == actor:
            token = {**token, "controller": "$controller"}
        return cls(token)

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": 1, "token": thaw_value(self.token)}

    @property
    def capability_dependencies(self) -> tuple[str, ...]:
        return (
            TARGET_EXILE_TOKEN_CAPABILITY, FIXED_DISTRIBUTED_TOKEN_CAPABILITY_ID,
            "resolution.target_controller_information", "zone.change.destination_replacement",
            *fixed_followup_capabilities(self.token),
        )


def targeted_exile_token_payload_dependencies(effect) -> tuple[str, ...]:
    if effect.get("op") != TARGET_EXILE_OPERATION or "followup" not in effect:
        return ()
    return TargetedExileTokenFollowup.from_dict(effect["followup"]).capability_dependencies


def targeted_exile_token_node_capabilities(effect, target_schema, mechanics) -> tuple[str, ...]:
    from ..compiler.direct_target import direct_permanent_target_spec
    from .fixed_homogeneous_target_set_capability_shapes import fixed_homogeneous_target_set_node_capabilities

    if (
        TARGET_EXILE_TOKEN_MECHANIC not in mechanics
        or not isinstance(target_schema, Mapping)
        or set(effect) != {"op", "cards", "maximum_targets", "followup"}
    ):
        return ()
    schema = dict(target_schema)
    fields = set(schema) & {"count", "up_to"}
    if len(fields) != 1:
        return ()
    schema.pop(next(iter(fields)))
    if {**schema, "count": 1} != direct_permanent_target_spec("target creature").to_target_schema():
        return ()
    bare = {key: value for key, value in effect.items() if key != "followup"}
    try:
        required = targeted_exile_token_payload_dependencies(effect)
        owned = fixed_homogeneous_target_set_node_capabilities(
            effects=(bare,), target_schema=target_schema, mechanic_ids=mechanics,
        )
    except (TypeError, ValueError):
        return ()
    return (*owned, *required) if owned and required else ()


OWNER_CAST_EXILE_FIELD = "owner_cast_exiled_nonland_version"
OWNER_CAST_EXILE_CAPABILITY = "permanent.exile.target_owner_cast_result"
OWNER_CAST_EXILE_VARIANT = "source_enters_or_deals_combat_damage_to_a_player"
OWNER_CAST_EXILE_TEMPLATE = "target-exile-ordinary-owner-cast-v1"
_OWNER_CAST_EXILE_DEPENDENCIES = (
    OWNER_CAST_EXILE_CAPABILITY,
    "permanent.exile.effect",
    "target.permanent.characteristic_predicate",
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
)


def owner_cast_exile_effect():
    return {"op": "exile_all", "cards": "$targets", OWNER_CAST_EXILE_FIELD: 1}


def owner_cast_exile_target_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_none": ["land"], "up_to": 1}


def owner_cast_exile_payload_dependencies(effect):
    if OWNER_CAST_EXILE_FIELD not in effect:
        return ()
    if (type(effect[OWNER_CAST_EXILE_FIELD]) is not int
            or FrozenMap(effect) != FrozenMap(owner_cast_exile_effect())):
        raise ValueError("Owner cast access requires the exact committed exile instruction")
    return _OWNER_CAST_EXILE_DEPENDENCIES


def owner_cast_exile_node_capabilities(effects, target_schema, cost_schema):
    if not any(OWNER_CAST_EXILE_FIELD in row for row in effects):
        return None
    if (len(effects) != 1 or cost_schema is not None
            or FrozenMap(target_schema or {}) != FrozenMap(owner_cast_exile_target_schema())
            or type(target_schema["up_to"]) is not int):
        return ()
    try:
        return owner_cast_exile_payload_dependencies(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()


def owner_cast_exile_event_condition():
    from .event_subscriptions import FixedEventSubscription, fixed_event_subscription_condition

    source = {"field": "card", "op": "eq", "value": "$source.ref"}
    damage = {"all": [
        source,
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
    ]}
    return fixed_event_subscription_condition((
        FixedEventSubscription("permanent.enter", source),
        FixedEventSubscription("damage.dealt", damage),
    ))


def owner_cast_exile_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .effect_shape_walkers import nested_effects

    if (OWNER_CAST_EXILE_CAPABILITY not in program.capability_dependencies
            and not any(OWNER_CAST_EXILE_FIELD in row for row in nested_effects((program.effects, program.handlers)))):
        return ()
    dependencies = owner_cast_exile_node_capabilities(
        program.effects, program.target_schema, program.cost_schema,
    )
    if (not dependencies or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "fixed_multi_event_subscription"} <= set(program.coverage)
            or (program.event, program.active_zone) != ("permanent.enter", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(owner_cast_exile_event_condition())
            or program.handlers or program.trigger_limit is not None):
        raise ValueError("Owner cast access requires the original entry or source combat-damage trigger")
    return dependencies


def _owner_cast_exile_target(host, effect, *, actor):
    from ..continuous_effect_state import ResolutionEffectSource

    payload = {key: value for key, value in effect.items()
               if key not in {"reason", "_runtime_source", "_replacement_selections"}}
    owner_cast_exile_payload_dependencies({**payload, "cards": "$targets"})
    source = ResolutionEffectSource.from_effect(effect)
    item = host.state.stack[-1] if host.state.stack else None
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (item is None or source.stack_ref != item.ref or item.controller != actor
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not set(_OWNER_CAST_EXILE_DEPENDENCIES) <= set(program.capability_dependencies)
            or not owner_cast_exile_program_dependencies(program)):
        raise ValueError("Owner cast access lost its original trusted resolving trigger")
    refs = tuple(ref for ref in item.targets if ref is not None)
    cards = payload.get("cards")
    if len(refs) > 1 or not isinstance(cards, (list, tuple)) or tuple(cards) != refs:
        raise ValueError("Owner cast access requires exactly the originally announced revalidated target")
    return host._resolve_object(actor, refs[0], zones={"battlefield"}) if refs else None


def apply_owner_cast_exile(host, effect, *, actor, reason):
    from ..errors import GameRuleError
    from ..impulse_access import grant_owner_exile_cast_permission
    from ..zone_transitions import ZoneTransitionOwner

    try:
        card = _owner_cast_exile_target(host, effect, actor=actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if card is None:
        return ()
    previous_incarnation = card.logical_object_id
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        [(card.object_id, "exile")], reason=reason, log=True,
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
    )
    exiled = tuple(result for result in moved if result.zone == "exile" and result.object_id == card.object_id
                   and result.logical_object_id != previous_incarnation)
    for result in exiled:
        if result.is_card_object and not result.face_down:
            grant_owner_exile_cast_permission(result)
    return tuple(result.ref for result in exiled)
