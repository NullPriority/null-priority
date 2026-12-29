"""Neutral owner for deaths of lone attackers or blockers with exile and investigate.

CR 111.10a, 400.7, 506.5, 509.5, 603.2, 603.3a, 603.4, 608.2c, 609.3, 701.16a, 704.5g:
"Whenever another creature dies, if it was attacking or blocking alone, exile it
and investigate."

Captures the dying creature's pre-removal combat-alone snapshot (last-known
information before combat relationships are cleared or simultaneous batch moves
reset state). On resolution, exiles the exact graveyard arrival incarnation if it
is still a non-token card in the graveyard (failing cleanly if it moved, was a
token, or ceased to exist) and unconditionally investigates once via the
canonical Clue token creator.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..combat_relationship_state import CombatCounts, current_attacker, current_blocker
from ..delayed_object_model import DEATH_BATTLEFIELD_ARRIVALS
from ..errors import GameRuleError
from ..fixed_token_production import (
    INVESTIGATE_CAPABILITY_ID,
    INVESTIGATE_MECHANIC_ID,
    clue_token_effect,
)
from ..replacement.immutable import FrozenMap, thaw_value
from .death_battlefield_return import (
    DeathBattlefieldArrival,
    decode_death_battlefield_arrivals,
)
from .rdup_5_common import is_closed_typed_program


CAPABILITY = "trigger.death.alone_combat_exile_investigate"
MECHANIC = "alone-combat-death-exile"
TEMPLATE = "other-creature-death-alone-combat-exile-investigate-v1"
EVENT = "creature.dies"
ACTIVE_ZONE = "battlefield"
VARIANT = "another_creature_dies_alone_in_combat"
OPERATION = "exile_dead_creature_and_investigate"
VERSION_FIELD = "alone_combat_death_exile_version"
VERSION = 1
SNAPSHOT_FIELD = "alone_combat_death_snapshot"
ARRIVALS_FIELD = "arrivals"

CORE_MECHANICS: tuple[str, ...] = (
    "cr-111-tokens",
    "cr-400-zones",
    "cr-506-combat-phase",
    "cr-603-handling-triggered-abilities",
    "cr-701-16a-investigate",
    "fixed-token-production",
    INVESTIGATE_MECHANIC_ID,
    MECHANIC,
)

DEPENDENCIES: tuple[str, ...] = (
    CAPABILITY,
    "trigger.event.normalized_zone_change",
    "trigger.event.qualified_zone_change",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    INVESTIGATE_CAPABILITY_ID,
    "token.creation.fixed_definition",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", VERSION_FIELD, ARRIVALS_FIELD, "controller"})
_ALLOWED_SNAPSHOT_KEYS = frozenset({
    "was_attacking",
    "was_blocking",
    "was_attacking_alone",
    "was_blocking_alone",
})
_DISALLOWED_COVERAGE = frozenset({"one_or_more_event_batch"})
_ARRIVALS_REF = "$context." + DEATH_BATTLEFIELD_ARRIVALS


@dataclass(frozen=True, slots=True)
class AloneCombatDepartureSnapshot:
    """Last-known combat solitude state captured before combat removal."""

    was_attacking: bool
    was_blocking: bool
    was_attacking_alone: bool
    was_blocking_alone: bool

    def __post_init__(self) -> None:
        for field_name in (
            "was_attacking",
            "was_blocking",
            "was_attacking_alone",
            "was_blocking_alone",
        ):
            if type(getattr(self, field_name)) is not bool:
                raise ValueError(f"{field_name} must be a boolean")
        if self.was_attacking_alone and not self.was_attacking:
            raise ValueError("was_attacking_alone requires was_attacking")
        if self.was_blocking_alone and not self.was_blocking:
            raise ValueError("was_blocking_alone requires was_blocking")

    @property
    def is_alone_in_combat(self) -> bool:
        """True iff the creature was attacking alone or blocking alone."""
        return self.was_attacking_alone or self.was_blocking_alone

    def to_dict(self) -> dict[str, bool]:
        return {
            "was_attacking": self.was_attacking,
            "was_blocking": self.was_blocking,
            "was_attacking_alone": self.was_attacking_alone,
            "was_blocking_alone": self.was_blocking_alone,
        }

    @classmethod
    def from_dict(cls, value: object) -> AloneCombatDepartureSnapshot:
        if not isinstance(value, Mapping):
            raise ValueError("Combat solitude snapshot must be a mapping")
        raw = thaw_value(value)
        if not isinstance(raw, Mapping) or set(raw) != _ALLOWED_SNAPSHOT_KEYS:
            raise ValueError("Combat solitude snapshot keys are invalid")
        return cls(
            was_attacking=raw["was_attacking"],
            was_blocking=raw["was_blocking"],
            was_attacking_alone=raw["was_attacking_alone"],
            was_blocking_alone=raw["was_blocking_alone"],
        )


@dataclass(frozen=True, slots=True)
class AloneCombatDeathExileResult:
    """Committed outcome of resolving one lone-combat death exile/investigate trigger."""

    controller: str
    exiled_refs: tuple[str, ...]
    skipped_arrival_refs: tuple[str, ...]
    created_token_refs: tuple[str, ...]
    investigated: bool


def alone_combat_death_event_condition() -> dict[str, Any]:
    """Return the canonical trigger condition for another creature dying alone in combat."""
    return {
        "all": [
            {"field": "object_id", "op": "ne", "value": "$source.object_id"},
            {"field": "types", "op": "contains_any", "value": ["creature"]},
            {
                "any": [
                    {
                        "field": f"{SNAPSHOT_FIELD}.was_attacking_alone",
                        "op": "eq",
                        "value": True,
                    },
                    {
                        "field": f"{SNAPSHOT_FIELD}.was_blocking_alone",
                        "op": "eq",
                        "value": True,
                    },
                ]
            },
        ]
    }


def alone_combat_death_exile_effect() -> dict[str, Any]:
    """Return the canonical effect descriptor for exiling the dead creature and investigating."""
    return {
        "op": OPERATION,
        VERSION_FIELD: VERSION,
        ARRIVALS_FIELD: _ARRIVALS_REF,
        "controller": "$controller",
    }


def _matches_exact_effect(effect: Any) -> bool:
    if not isinstance(effect, Mapping):
        return False
    raw = thaw_value(effect)
    return (
        isinstance(raw, Mapping)
        and set(raw) == _ALLOWED_EFFECT_KEYS
        and raw.get("op") == OPERATION
        and type(raw.get(VERSION_FIELD)) is int
        and raw.get(VERSION_FIELD) == VERSION
        and raw.get(ARRIVALS_FIELD) == _ARRIVALS_REF
        and raw.get("controller") == "$controller"
    )


def _matches_exact_condition(condition: Any) -> bool:
    if not isinstance(condition, Mapping):
        return False
    try:
        return FrozenMap(thaw_value(condition)) == FrozenMap(
            alone_combat_death_event_condition()
        )
    except (TypeError, ValueError):
        return False


def capture_alone_combat_departure(host: Any, card: Any) -> AloneCombatDepartureSnapshot:
    """Capture LKI attacking/blocking-alone status prior to combat relationship removal.

    Must be invoked before ``remove_combat_relationships`` clears combat state
    for ``card`` or any sibling in a simultaneous zone-transition batch.
    """
    combat = getattr(getattr(host, "state", None), "combat", None)
    if (
        combat is None
        or card is None
        or getattr(card, "zone", None) != "battlefield"
        or bool(getattr(card, "phased_out", False))
    ):
        return AloneCombatDepartureSnapshot(
            was_attacking=False,
            was_blocking=False,
            was_attacking_alone=False,
            was_blocking_alone=False,
        )
    attacking = bool(current_attacker(combat, card))
    blocking = bool(current_blocker(combat, card))
    if not attacking and not blocking:
        return AloneCombatDepartureSnapshot(
            was_attacking=False,
            was_blocking=False,
            was_attacking_alone=False,
            was_blocking_alone=False,
        )
    counts = CombatCounts.live(combat)
    return AloneCombatDepartureSnapshot(
        was_attacking=attacking,
        was_blocking=blocking,
        was_attacking_alone=attacking and counts.attackers == 1,
        was_blocking_alone=blocking and counts.blockers == 1,
    )


def is_alone_combat_death_event(
    context: Mapping[str, Any],
    *,
    source_object_id: str | None = None,
) -> bool:
    """Validate and evaluate whether a ``creature.dies`` event context qualifies."""
    if not isinstance(context, Mapping):
        raise ValueError("Death event context must be a mapping")
    if context.get("event") != EVENT:
        return False
    if source_object_id is not None and context.get("object_id") == source_object_id:
        return False
    raw_types = context.get("types")
    if not isinstance(raw_types, (list, tuple, set, frozenset)):
        return False
    if "creature" not in {str(value).casefold() for value in raw_types}:
        return False
    if SNAPSHOT_FIELD not in context:
        raise ValueError("Missing combat solitude snapshot on death event context")
    snapshot = AloneCombatDepartureSnapshot.from_dict(context[SNAPSHOT_FIELD])
    return snapshot.is_alone_in_combat


def alone_combat_death_exile_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return capability dependencies iff effect and schemas match this closed owner."""
    del mechanic_ids
    if (
        target_schema is not None
        or cost_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not _matches_exact_effect(effects[0])
    ):
        return ()
    return DEPENDENCIES


def alone_combat_death_exile_program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return capability dependencies for this lone-combat death trigger."""
    if program is None:
        return ()
    provenance = getattr(program, "provenance", None) or {}
    template_id = provenance.get("template_id")
    effects = getattr(program, "effects", ())
    matches_effect = len(effects) == 1 and _matches_exact_effect(effects[0])
    has_marker = any(
        isinstance(effect, Mapping)
        and (effect.get("op") == OPERATION or VERSION_FIELD in effect)
        for effect in effects
    )
    if template_id != TEMPLATE and not matches_effect and not has_marker:
        return ()

    ability_id = str(getattr(program, "ability_id", "") or "")
    coverage = set(getattr(program, "coverage", ()))
    valid = (
        getattr(program, "event", None) == EVENT
        and getattr(program, "active_zone", None) == ACTIVE_ZONE
        and ability_id.startswith("trigger:")
        and _matches_exact_condition(getattr(program, "event_condition", None))
        and getattr(program, "target_schema", None) is None
        and getattr(program, "cost_schema", None) is None
        and not getattr(program, "handlers", ())
        and getattr(program, "trigger_limit", None) is None
        and getattr(program, "destination", None) is None
        and not _DISALLOWED_COVERAGE.intersection(coverage)
        and matches_effect
    )
    if not valid:
        raise ValueError(
            "Lone-combat death exile trigger requires an untargeted battlefield "
            "creature.dies trigger with the exact combat solitude condition and "
            "exile-and-investigate effect"
        )
    return DEPENDENCIES


def is_alone_combat_death_exile_program(program: Any) -> bool:
    """True iff ``program`` matches this closed lone-combat death trigger."""
    if program is None:
        return False
    provenance = getattr(program, "provenance", None) or {}
    effects = getattr(program, "effects", ())
    if provenance.get("template_id") != TEMPLATE and not (
        len(effects) == 1 and _matches_exact_effect(effects[0])
    ):
        return False
    try:
        return bool(alone_combat_death_exile_program_dependencies(program))
    except ValueError:
        return False


def is_closed_alone_combat_death_exile_program(program: Any) -> bool:
    """True iff ``program`` carries every required capability dependency."""
    return is_closed_typed_program(
        alone_combat_death_exile_program_dependencies,
        program,
    )


def _decode_arrivals_for_resolution(
    effect: Mapping[str, Any],
    context: Mapping[str, Any] | None,
) -> tuple[DeathBattlefieldArrival, ...]:
    raw_arrivals = effect.get(ARRIVALS_FIELD)
    if raw_arrivals == _ARRIVALS_REF:
        if context is None or DEATH_BATTLEFIELD_ARRIVALS not in context:
            raise GameRuleError(
                "Lone-combat death exile requires captured graveyard arrival identities"
            )
        raw_arrivals = context[DEATH_BATTLEFIELD_ARRIVALS]
    try:
        return decode_death_battlefield_arrivals(raw_arrivals)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(f"Invalid death arrival identities: {exc}") from exc


def resolve_alone_combat_death_exile(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    context: Mapping[str, Any] | None = None,
    reason: str = "alone_combat_death_exile",
    replacement_selections: Sequence[Any] = (),
) -> AloneCombatDeathExileResult:
    """Resolve one lone-combat death trigger: best-effort exile, then investigate.

    Per CR 400.7, 608.2c, and 609.3, failing to exile the dying object (because
    it was a token, changed zones before resolution, or was redirected by a
    replacement effect) never prevents the controller from investigating.
    """
    from ..effect_runtime.objects_stack_and_tokens import _apply_create_token
    from ..zone_transitions import ZoneTransitionOwner

    active_seats = tuple(host.active_seats)
    if type(actor) is not str or actor not in active_seats:
        raise GameRuleError("Lone-combat death exile requires an active controller")
    if not isinstance(effect, Mapping):
        raise GameRuleError("Lone-combat death exile effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(VERSION_FIELD)) is not int
        or raw.get(VERSION_FIELD) != VERSION
        or raw.get("controller") != "$controller"
    ):
        raise GameRuleError("Lone-combat death exile instruction is malformed")
    if context is not None and SNAPSHOT_FIELD in context:
        try:
            snapshot = AloneCombatDepartureSnapshot.from_dict(context[SNAPSHOT_FIELD])
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        if not snapshot.is_alone_in_combat:
            raise GameRuleError(
                "Lone-combat death exile trigger requires attacking or blocking alone"
            )

    arrivals = _decode_arrivals_for_resolution(raw, context)
    exiled_refs: list[str] = []
    skipped_refs: list[str] = []
    zone_owner = ZoneTransitionOwner(host)
    for arrival in arrivals:
        card = host.state.cards.get(arrival.object_id)
        if (
            card is None
            or card.zone != "graveyard"
            or card.is_token
            or not arrival.matches(card)
        ):
            skipped_refs.append(arrival.reference)
            continue
        moved = zone_owner.move_card(
            card.object_id,
            "exile",
            reason=reason,
            log=True,
            semantic_events=True,
            exiling_controller=actor,
            replacement_selections=tuple(replacement_selections),
        )
        if moved.zone == "exile":
            exiled_refs.append(moved.ref)
        else:
            skipped_refs.append(arrival.reference)

    created = _apply_create_token(
        host,
        {**clue_token_effect(1), "controller": actor},
        actor=actor,
        operation="create_token",
        reason=f"{reason}:investigate",
    )
    if created is None:
        created_items: tuple[Any, ...] = ()
    elif isinstance(created, (list, tuple)):
        created_items = tuple(created)
    else:
        created_items = (created,)
    created_refs = tuple(
        str(getattr(token, "ref", token)) for token in created_items
    )

    return AloneCombatDeathExileResult(
        controller=actor,
        exiled_refs=tuple(exiled_refs),
        skipped_arrival_refs=tuple(skipped_refs),
        created_token_refs=created_refs,
        investigated=True,
    )


__all__ = [
    "ACTIVE_ZONE",
    "ARRIVALS_FIELD",
    "AloneCombatDeathExileResult",
    "AloneCombatDepartureSnapshot",
    "CAPABILITY",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EVENT",
    "MECHANIC",
    "OPERATION",
    "SNAPSHOT_FIELD",
    "TEMPLATE",
    "VARIANT",
    "VERSION",
    "VERSION_FIELD",
    "alone_combat_death_event_condition",
    "alone_combat_death_exile_effect",
    "alone_combat_death_exile_node_capabilities",
    "alone_combat_death_exile_program_dependencies",
    "capture_alone_combat_departure",
    "is_alone_combat_death_event",
    "is_alone_combat_death_exile_program",
    "is_closed_alone_combat_death_exile_program",
    "resolve_alone_combat_death_exile",
]
