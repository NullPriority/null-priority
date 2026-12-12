"""Closed creature-token results of a committed targeted exile."""

from dataclasses import dataclass
from typing import Any, Mapping

from ..fixed_token_production import FIXED_DISTRIBUTED_TOKEN_CAPABILITY_ID
from ..replacement.immutable import FrozenMap, thaw_value
from .committed_quantity_followups import fixed_followup_capabilities, fixed_quantity_effect


TARGET_EXILE_TOKEN_CAPABILITY = "permanent.exile.target_controller_token_result"
NON_SALAMANDER_EXILE_TOKEN_CAPABILITY = "permanent.exile.non_salamander_target_controller_token"
NON_SALAMANDER_FOLLOWUP_VERSION = 2
TARGET_EXILE_TOKEN_MECHANIC = "committed-target-exile-controller-tokens"
TARGET_EXILE_OPERATION = "exile_permanent_targets"


@dataclass(frozen=True, slots=True)
class TargetedExileTokenFollowup:
    token: FrozenMap
    schema_version: int = 1

    def __post_init__(self) -> None:
        token = fixed_quantity_effect(self.token)
        if (
            type(self.schema_version) is not int or self.schema_version not in (1, NON_SALAMANDER_FOLLOWUP_VERSION)
            or token["op"] != "create_token" or "tapped" in token
            or not token["characteristics"]["type_line"].startswith("Token Creature — ")
        ):
            raise ValueError("Targeted exile results require a fixed creature token")
        if self.schema_version == NON_SALAMANDER_FOLLOWUP_VERSION:
            characteristics = token["characteristics"]
            if (token["name"] != "Salamander Warrior Token"
                    or characteristics["type_line"] != "Token Creature — Salamander Warrior"
                    or tuple(characteristics.get("colors", ())) != ("U",)
                    or tuple(str(characteristics.get(key)) for key in ("power", "toughness")) != ("4", "3")
                    or set(characteristics) - {"type_line", "colors", "power", "toughness", "literal_token_name_version", "keywords"}
                    or characteristics.get("keywords")):
                raise ValueError("The non-Salamander result requires the original blue 4/3 Salamander Warrior")
        object.__setattr__(self, "token", token)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any], *, actor: str | None = None) -> "TargetedExileTokenFollowup":
        if (
            not isinstance(value, Mapping) or set(value) != {"schema_version", "token"}
            or type(value["schema_version"]) is not int
        ):
            raise ValueError("Targeted exile token follow-up is malformed")
        token = value["token"]
        if actor is not None and isinstance(token, Mapping) and token.get("controller") == actor:
            token = {**token, "controller": "$controller"}
        return cls(token, value["schema_version"])

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": self.schema_version, "token": thaw_value(self.token)}

    @property
    def capability_dependencies(self) -> tuple[str, ...]:
        return (
            TARGET_EXILE_TOKEN_CAPABILITY, FIXED_DISTRIBUTED_TOKEN_CAPABILITY_ID,
            "resolution.target_controller_information", "zone.change.destination_replacement",
            *((NON_SALAMANDER_EXILE_TOKEN_CAPABILITY,) if self.schema_version == NON_SALAMANDER_FOLLOWUP_VERSION else ()),
            *fixed_followup_capabilities(self.token),
        )


def non_salamander_target_schema():
    from ..compiler.direct_target import DirectPermanentTargetSpec

    schema = DirectPermanentTargetSpec(types_any=("creature",), subtypes_none=("salamander",)).to_target_schema()
    del schema["count"]
    return {**schema, "up_to": 1}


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
    bare = {key: value for key, value in effect.items() if key != "followup"}
    try:
        required = targeted_exile_token_payload_dependencies(effect)
        if NON_SALAMANDER_EXILE_TOKEN_CAPABILITY in required:
            if (FrozenMap(target_schema) != FrozenMap(non_salamander_target_schema())
                    or type(target_schema.get("up_to")) is not int):
                return ()
        elif {**schema, "count": 1} != direct_permanent_target_spec("target creature").to_target_schema():
            return ()
        owned = fixed_homogeneous_target_set_node_capabilities(
            effects=(bare,), target_schema=target_schema, mechanic_ids=mechanics,
        )
    except (TypeError, ValueError):
        return ()
    return (*owned, *required) if owned and required else ()


def non_salamander_exile_token_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects

    marked = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                   if effect.get("op") == TARGET_EXILE_OPERATION and isinstance(effect.get("followup"), Mapping)
                   and effect["followup"].get("schema_version") == NON_SALAMANDER_FOLLOWUP_VERSION)
    if not marked and NON_SALAMANDER_EXILE_TOKEN_CAPABILITY not in program.capability_dependencies:
        return ()
    exact_entry = (
        program.event == "permanent.enter.self" and program.event_condition is None
        or program.event == "permanent.enter" and program.event_condition == {
            "field": "card", "op": "eq", "value": "$source.ref",
        }
    )
    if (len(marked) != 1 or tuple(program.effects) != marked or not exact_entry or program.active_zone != "battlefield"
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None):
        raise ValueError("Non-Salamander exile tokens require the original ordinary self-entry ability")
    required = targeted_exile_token_node_capabilities(marked[0], program.target_schema, program.coverage)
    if NON_SALAMANDER_EXILE_TOKEN_CAPABILITY not in required:
        raise ValueError("Non-Salamander exile tokens require the exact optional creature target and token")
    return required
