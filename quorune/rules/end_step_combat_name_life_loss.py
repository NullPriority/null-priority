"""Neutral runtime and capability owner for end-step combat-damage-name life-loss triggers.

CR 119.3, 201.2, 603.2, 603.3a, 608.2i:
"At the beginning of your end step, each opponent dealt combat damage this game
by a creature named <NAME> loses life equal to the amount of life you gained
this turn."

Game-long combat damage attribution by source creature name is stored in
``player.stats[STATS_KEY]`` on the damaged player only when at least one
registered ``step.begin`` program in ``host.semantics`` consumes this rule
family, keeping existing checkpoints without this trigger completely unchanged.
Life loss is routed through ``plan_life_changes`` / ``commit_life_changes`` so
life-loss replacements and prohibitions apply normally.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..characteristic_read_frames import read_characteristic_field
from ..errors import GameRuleError
from ..life_state import LifeChange, commit_life_changes, plan_life_changes
from ..semantic_runtime.draw_library_08_runtime import player_life_gained_this_turn
from ..team import TeamLedger
from .condition_schema_common import controller_step_condition
from .dependency_validators import validate_effect_field_trigger_program
from .effect_shape_walkers import nested_effects


FIELD = "end_step_combat_name_life_loss_version"
VERSION = 1
SPEC_FIELD = "end_step_combat_name_life_loss"
OPERATION = "each_opponent_damaged_this_game_by_name_loses_life_gained_this_turn"
TEMPLATE = "end-step-combat-name-life-loss-v1"
MECHANIC = "end-step-combat-name-life-loss"
STATS_KEY = "combat_damage_source_names_this_game"

EVENT = "step.begin"
ACTIVE_ZONE = "battlefield"

# Reuses existing trusted capabilities only (0 new capabilities).
DEPENDENCIES: tuple[str, ...] = (
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "life.change.effect",
)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-119-life",
    "cr-201-2-names",
    "cr-603-handling-triggered-abilities",
    MECHANIC,
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "source_name"})
_MAX_SOURCE_NAME_LEN = 200


def _validate_source_name(value: Any) -> str:
    if type(value) is not str:
        raise ValueError("source_name must be a string")
    if not value or value != value.strip() or value.startswith("$"):
        raise ValueError(f"source_name must be a canonical literal name: {value!r}")
    if len(value) > _MAX_SOURCE_NAME_LEN:
        raise ValueError("source_name exceeds maximum length")
    return value


@dataclass(frozen=True, slots=True)
class EndStepCombatNameLifeLossSpec:
    """Closed specification for end-step life loss equal to life gained this turn."""

    controller: str = "$controller"
    source_name: str = ""

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("controller must be a nonempty string")
        object.__setattr__(self, "source_name", _validate_source_name(self.source_name))

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "source_name": self.source_name,
        }

    @classmethod
    def from_mapping(cls, raw: Any) -> "EndStepCombatNameLifeLossSpec":
        if not isinstance(raw, Mapping):
            raise ValueError("end_step_combat_name_life_loss spec must be a mapping")
        keys = set(raw.keys())
        if keys != _ALLOWED_SPEC_KEYS:
            raise ValueError(
                f"end_step_combat_name_life_loss spec keys must be {sorted(_ALLOWED_SPEC_KEYS)}, got {sorted(keys)}"
            )
        return cls(
            controller=raw["controller"],
            source_name=raw["source_name"],
        )


def event_condition() -> dict[str, Any]:
    """Return the controller end-step trigger condition."""
    return controller_step_condition("end_step")


def end_step_combat_name_life_loss_effect(
    *,
    source_name: str,
    controller: str = "$controller",
) -> dict[str, Any]:
    """Build the canonical neutral effect dictionary."""
    spec = EndStepCombatNameLifeLossSpec(
        controller=controller,
        source_name=source_name,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def validate_effect_dict(effect: Any) -> EndStepCombatNameLifeLossSpec:
    """Validate one effect dictionary and return its typed spec."""
    if not isinstance(effect, Mapping):
        raise ValueError("end_step_combat_name_life_loss effect must be a mapping")
    keys = set(effect.keys())
    if keys != _ALLOWED_EFFECT_KEYS:
        raise ValueError(
            f"end_step_combat_name_life_loss effect keys must be {sorted(_ALLOWED_EFFECT_KEYS)}, got {sorted(keys)}"
        )
    if effect.get("op") != OPERATION or effect.get(FIELD) != VERSION:
        raise ValueError("end_step_combat_name_life_loss effect header mismatch")
    return EndStepCombatNameLifeLossSpec.from_mapping(effect[SPEC_FIELD])


def tracked_combat_damage_names(host: Any) -> frozenset[str]:
    """Return exact creature names tracked by registered step.begin programs."""
    semantics = getattr(host, "semantics", None)
    if semantics is None or not callable(getattr(semantics, "programs_for_event", None)):
        return frozenset()
    names: set[str] = set()
    for program in semantics.programs_for_event(EVENT):
        for effect in nested_effects(getattr(program, "effects", ())):
            if isinstance(effect, Mapping) and FIELD in effect:
                try:
                    spec = validate_effect_dict(effect)
                except ValueError:
                    continue
                names.add(spec.source_name)
    return frozenset(names)


def _source_effective_name(host: Any, event: Any) -> str | None:
    source_object_id = getattr(event, "source_object_id", None)
    source_logical_id = getattr(event, "source_logical_object_id", None)
    if type(source_object_id) is not str or not source_object_id:
        return None
    card = host.state.cards.get(source_object_id)
    if card is None:
        return None
    if source_logical_id and getattr(card, "logical_object_id", None) != source_logical_id:
        return None
    try:
        effective = read_characteristic_field(host, source_object_id, "name")
    except Exception:
        effective = None
    if isinstance(effective, str) and effective.strip():
        return effective.strip()
    fallback = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if isinstance(fallback, str) and fallback.strip():
        return fallback.strip()
    return None


def record_combat_damage_source_name(host: Any, event: Any) -> None:
    """Persist game-long combat damage attribution by creature name when tracked."""
    if (
        not getattr(event, "combat", False)
        or getattr(event, "target_kind", None) != "player"
        or int(getattr(event, "dealt_amount", 0)) <= 0
    ):
        return
    target = getattr(event, "target", None)
    if type(target) is not str or target not in host.state.players:
        return
    source_types = {str(t).casefold() for t in (getattr(event, "source_types", ()) or ())}
    if "creature" not in source_types:
        return
    tracked = tracked_combat_damage_names(host)
    if not tracked:
        return
    name = _source_effective_name(host, event)
    if not name or name not in tracked:
        return
    stats = host.state.players[target].stats
    existing_raw = stats.get(STATS_KEY, ())
    existing = {str(item) for item in existing_raw if isinstance(item, str) and item}
    if name not in existing:
        existing.add(name)
        stats[STATS_KEY] = sorted(existing)


def _active_opponents_apnap(host: Any, controller: str) -> tuple[str, ...]:
    ledger = TeamLedger.read(host.state)
    turn_order = tuple(getattr(host.state, "turn_order", ()))
    active = set(getattr(host, "active_seats", ()))
    if controller in turn_order:
        idx = turn_order.index(controller)
        ordered = turn_order[idx + 1 :] + turn_order[:idx]
    else:
        ordered = tuple(sorted(host.state.players))
    return tuple(
        seat
        for seat in ordered
        if seat != controller
        and seat in active
        and seat in host.state.players
        and ledger.are_opponents(controller, seat)
    )


def opponents_dealt_combat_damage_by_name(
    host: Any,
    *,
    controller: str,
    source_name: str,
) -> tuple[str, ...]:
    """Return active opponents dealt combat damage this game by a creature named ``source_name``."""
    return tuple(
        seat
        for seat in _active_opponents_apnap(host, controller)
        if source_name in (host.state.players[seat].stats.get(STATS_KEY) or ())
    )


def resolve_end_step_combat_name_life_loss(
    host: Any,
    *,
    controller: str,
    spec: EndStepCombatNameLifeLossSpec | Mapping[str, Any],
    reason: str = TEMPLATE,
) -> dict[str, Any]:
    """Make each qualifying opponent lose life equal to life ``controller`` gained this turn."""
    try:
        parsed = (
            spec
            if isinstance(spec, EndStepCombatNameLifeLossSpec)
            else EndStepCombatNameLifeLossSpec.from_mapping(spec)
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if type(controller) is not str or controller not in host.active_seats:
        return {
            "resolved": False,
            "reason": "controller_inactive",
            "life_gained": 0,
            "source_name": parsed.source_name,
            "opponents": (),
            "losses": {},
        }
    life_gained = max(0, int(player_life_gained_this_turn(host, controller)))
    opponents = opponents_dealt_combat_damage_by_name(
        host,
        controller=controller,
        source_name=parsed.source_name,
    )
    if life_gained <= 0 or not opponents:
        host._log(
            controller,
            "effect.life",
            f"{controller} end-step {parsed.source_name} trigger caused 0 life loss.",
            {
                "source_name": parsed.source_name,
                "life_gained": life_gained,
                "opponents": list(opponents),
                "losses": {},
                "reason": reason,
            },
            importance=2,
            changed_players=[],
        )
        return {
            "resolved": True,
            "reason": "no_life_loss",
            "life_gained": life_gained,
            "source_name": parsed.source_name,
            "opponents": opponents,
            "losses": {opp: 0 for opp in opponents},
        }
    before_life = {opp: int(host.state.players[opp].life) for opp in opponents}
    changes = tuple(LifeChange(opp, -life_gained) for opp in opponents)
    plan = plan_life_changes(host, changes)
    commit_life_changes(host, plan)
    losses = {opp: before_life[opp] - int(host.state.players[opp].life) for opp in opponents}
    host._log(
        controller,
        "effect.life",
        f"Each opponent dealt combat damage by {parsed.source_name} lost {life_gained} life.",
        {
            "source_name": parsed.source_name,
            "life_gained": life_gained,
            "opponents": list(opponents),
            "losses": losses,
            "reason": reason,
        },
        importance=2,
        changed_players=list(opponents),
    )
    return {
        "resolved": True,
        "reason": "ok",
        "life_gained": life_gained,
        "source_name": parsed.source_name,
        "opponents": opponents,
        "losses": losses,
    }


def program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a compiled trigger program using this mechanic and return its dependencies."""
    effects = getattr(program, "effects", ())
    if len(effects) != 1 or FIELD not in effects[0]:
        raise ValueError("Expected exactly one end_step_combat_name_life_loss effect")
    spec = validate_effect_dict(effects[0])
    return validate_effect_field_trigger_program(
        program,
        field=FIELD,
        event=EVENT,
        event_condition=event_condition(),
        expected_effects=(end_step_combat_name_life_loss_effect(**spec.to_dict()),),
        dependencies=DEPENDENCIES,
        error_message="End-step combat-damage-name life-loss trigger requires its exact controller end-step shape",
        require_int_field=True,
    )


def register_end_step_combat_name_life_loss_capabilities(program: Any) -> tuple[str, ...]:
    """Return existing capability dependencies when ``program`` uses this mechanic."""
    effects = getattr(program, "effects", ())
    if not any(isinstance(effect, Mapping) and FIELD in effect for effect in nested_effects(effects)):
        return ()
    return program_dependencies(program)


__all__ = [
    "ACTIVE_ZONE",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EVENT",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "STATS_KEY",
    "TEMPLATE",
    "VERSION",
    "EndStepCombatNameLifeLossSpec",
    "end_step_combat_name_life_loss_effect",
    "event_condition",
    "opponents_dealt_combat_damage_by_name",
    "program_dependencies",
    "record_combat_damage_source_name",
    "register_end_step_combat_name_life_loss_capabilities",
    "resolve_end_step_combat_name_life_loss",
    "tracked_combat_damage_names",
    "validate_effect_dict",
]
