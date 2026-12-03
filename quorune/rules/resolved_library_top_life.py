from __future__ import annotations

"""One resolving attack grants source-independent private top-library play this turn."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value


FIELD = "resolved_top_library_life_play_version"
STATS_FIELD = "resolved_top_library_life_play"
CAPABILITY = "library.action.top.resolved_mana_value_life"
TEMPLATE = "source-attack-top-library-mana-value-life-v1"
RULES = ("401.4", "401.5", "508.1m", "603.3a", "611.2a", "514.2", "118.9")
ATTACK_CONDITION = FrozenMap({"field": "card", "op": "eq", "value": "$source.ref"})
DEPENDENCIES = (
    CAPABILITY, "library.action.top.static", "library.action.top.mana_value_life",
    "library.visibility.top.static", "trigger.event.normalized_self_attack",
)


def instruction(actor="$controller"):
    return {"op": "grant_cast_permission", "player": actor, FIELD: 1}


def matches_instruction(value):
    return isinstance(value, Mapping) and FIELD in value


def validate_instruction(value, *, actor="$controller"):
    if (not matches_instruction(value) or type(value.get(FIELD)) is not int
            or FrozenMap(value) != FrozenMap(instruction(actor))):
        raise ValueError("Attack top-library play requires its exact controller and life-price permission")


def node_dependencies(effects, target_schema):
    if target_schema is not None or len(effects) != 1:
        return ()
    try:
        validate_instruction(effects[0])
    except ValueError:
        return ()
    return DEPENDENCIES


def runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if CAPABILITY not in program.capability_dependencies and not any(
        matches_instruction(effect) for effect in nested_effects((program.effects, program.handlers))
    ):
        return ()
    required = node_dependencies(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or not isinstance(program.event_condition, Mapping)
            or FrozenMap(program.event_condition) != ATTACK_CONDITION
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None):
        raise ValueError("Top-library play needs its original untargeted attack trigger")
    return required


def is_closed_program(program):
    try:
        required = runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


@dataclass(frozen=True, slots=True)
class ResolvedTopLifePlay:
    source: ResolutionEffectSource
    program_key: str
    controller: str
    turn_sequence: int

    def __post_init__(self):
        if (not isinstance(self.source, ResolutionEffectSource)
                or not all((self.source.object_id, self.source.logical_object_id, self.source.card_ref))
                or any(type(value) is not str or not value for value in (self.program_key, self.controller))
                or type(self.turn_sequence) is not int or self.turn_sequence < 1):
            raise ValueError("Top-library play receipt requires an original resolving source and turn")

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping)
                or set(value) != {"source", "program_key", "controller", "turn_sequence", "schema_version"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise ValueError("The resolved top-library play receipt is malformed")
        return cls(ResolutionEffectSource.from_effect({"_runtime_source": value["source"]}),
                   value["program_key"], value["controller"], value["turn_sequence"])

    def to_dict(self):
        return {
            "schema_version": 1, "source": self.source.to_dict(), "program_key": self.program_key,
            "controller": self.controller, "turn_sequence": self.turn_sequence,
        }


def _current_receipts(host, controller):
    player = getattr(host.state, "players", {}).get(controller)
    if player is None or not player.in_game:
        return ()
    stored = player.stats.get(STATS_FIELD, ())
    if not isinstance(stored, (tuple, list)):
        raise ValueError("Top-library play requires its list of resolved receipts")
    grants = tuple(ResolvedTopLifePlay.from_dict(row) for row in stored)
    if (len({grant.source.stack_ref for grant in grants}) != len(grants)
            or any(grant.controller != controller or grant.turn_sequence > host.state.turn_sequence for grant in grants)):
        raise ValueError("A resolved top-library permission changed its controller, turn or occurrence")
    current = tuple(grant for grant in grants if grant.turn_sequence == host.state.turn_sequence)
    for grant in current:
        program = host.semantics.get(grant.program_key)
        if (program is None or not is_closed_program(program) or not host.semantic_program_is_current_trusted(program)):
            raise ValueError("A resolved top-library permission lost its exact trusted program")
    return current


def resolved_top_library_permissions(host, player):
    from ..semantic_runtime.action_permissions import (
        ActionPermissionKind, LibraryTopSpellPrice, LibraryTopVisibility, StaticActionPermission,
    )

    permissions = []
    for receipt in _current_receipts(host, player):
        source = receipt.source
        scope = (player, source.card_ref, source.logical_object_id, f"{receipt.program_key}#{source.stack_ref}")
        permissions.extend((
            StaticActionPermission(ActionPermissionKind.LIBRARY_TOP_VISIBILITY, *scope,
                                   visibility=LibraryTopVisibility.CONTROLLER),
            StaticActionPermission(ActionPermissionKind.LIBRARY_TOP_ACTION, *scope,
                top_land_queries=(ObjectQuerySpec(types_all=("land",)),),
                top_spell_queries=(ObjectQuerySpec(excluded_types=("land",)),),
                top_spell_price=LibraryTopSpellPrice.MANA_VALUE_IN_LIFE),
        ))
    return tuple(permissions)


def grant_resolved_top_library_life(host, effect, *, actor, reason):
    from ..semantic_runtime.context import semantic_source_context

    try:
        validate_instruction({key: value for key, value in effect.items()
                              if key not in {"reason", "_runtime_source"}}, actor=actor)
        source = ResolutionEffectSource.from_effect(effect)
        item = next((candidate for candidate in host.state.stack if candidate.ref == source.stack_ref), None)
        if (item is None or item.kind != "triggered_ability" or item.controller != actor
                or actor not in host.active_seats or item.targets
                or item.context.get("currently_resolving") is not True or item.context.get("event") != "creature.attacks"
                or thaw_value(effect["_runtime_source"]) != semantic_source_context(item, host.state.cards).to_dict()):
            raise ValueError("Top-library play must resolve its original attack occurrence")
        program = host.semantics.get(item.semantic_key)
        if program is None or not is_closed_program(program) or not host.semantic_program_is_current_trusted(program):
            raise ValueError("Top-library play requires its exact trusted attack program")
        original = ResolutionEffectSource(
            item.ref, item.source_object_id, item.context.get("source_logical_object_id"), item.context.get("card"),
        )
        if source.object_id is not None and source != original:
            raise ValueError("Top-library play lost its original attack source")
        grant = ResolvedTopLifePlay(original, program.key, actor, host.state.turn_sequence)
        old = _current_receipts(host, actor)
        if any(value.source.stack_ref == item.ref for value in old):
            raise ValueError("This attack has already granted top-library play")
        host.state.players[actor].stats[STATS_FIELD] = [value.to_dict() for value in (*old, grant)]
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    host._log(actor, "permission.top_library", "Top-library play is available for the turn.",
              {"player": actor, "source": original.card_ref}, changed_players=[actor], importance=1)
    return True


def expire_resolved_top_library_play(stats):
    stats.pop(STATS_FIELD, None)
