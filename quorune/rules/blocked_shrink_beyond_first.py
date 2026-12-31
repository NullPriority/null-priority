"""Neutral owner for becomes-blocked shrink-per-extra-blocker triggers.

CR 400.7, 509.1h, 509.3c, 603.2, 603.3, 608.2c, 608.2h, 611.2, 613.4c:
"Whenever this creature becomes blocked, it gets <P>/<T> until end of turn
for each creature blocking it beyond the first."

Semantic contract:
- Triggers once when the source creature becomes blocked (CR 509.1h / 509.3c),
  regardless of how many creatures are declared blocking it.
- At resolution, checks that the exact original battlefield incarnation
  (matching ``object_id`` and ``logical_object_id``, still on the battlefield
  and not phased out) is present (CR 400.7). If stale, resolves with no
  effect.
- Samples the current blocker count at resolution via
  ``current_attacker_blocker_count`` (only battlefield, phased-in creatures
  with an active block relationship are counted).
- Applies ``max(0, blocker_count - 1) * (power_delta, toughness_delta)`` as a
  single ``UNTIL_END_OF_TURN`` ``Layer.POWER_TOUGHNESS`` sublayer ``"7c"``
  ``ContinuousOperation("modify_power_toughness", [total_p, total_t])`` effect
  targeting only the source creature.
- When 0 or 1 blocker remains at resolution, no continuous effect is created.
- Reuses existing trusted capabilities only (zero new capabilities).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..combat import current_attacker_blocker_count
from ..continuous_effect_model import (
    ContinuousEffectDuration,
    ContinuousEffectError,
    ContinuousOperation,
    Layer,
)
from ..continuous_effect_state import (
    ContinuousEffectStateError,
    ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import contains_nested_key
from .rdup_5_common import is_closed_native_program


TEMPLATE = "blocked-shrink-beyond-first-eot-v1"
MECHANIC = "blocked-shrink-beyond-first"
OPERATION = "modify_pt_per_blocker_beyond_first_eot"
FIELD = "blocked_shrink_beyond_first_version"
SPEC_FIELD = "blocked_shrink_beyond_first"
EVENT = "creature.becomes_blocked"
VERSION = 1

DEPENDENCIES: tuple[str, ...] = (
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-509-declare-blockers",
    "cr-603-handling-triggered-abilities",
    "cr-611-continuous-effects",
    "cr-613-interaction-of-continuous-effects",
    MECHANIC,
)

_EXPECTED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_EXPECTED_SPEC_KEYS = frozenset({"power_delta", "toughness_delta", "duration"})


def _is_strict_int(value: object) -> bool:
    return type(value) is int


@dataclass(frozen=True, slots=True)
class BlockedShrinkSpec:
    """Closed specification for per-extra-blocker EOT stat shrink."""

    power_delta: int
    toughness_delta: int
    duration: str = "until_end_of_turn"

    def __post_init__(self) -> None:
        if (
            not _is_strict_int(self.power_delta)
            or not _is_strict_int(self.toughness_delta)
        ):
            raise ValueError(
                "Blocked-shrink deltas must be exact integers"
            )
        if self.power_delta > 0 or self.toughness_delta > 0:
            raise ValueError(
                "Blocked-shrink deltas must be non-positive"
            )
        if self.power_delta == 0 and self.toughness_delta == 0:
            raise ValueError(
                "Blocked-shrink deltas cannot both be zero"
            )
        if self.duration != "until_end_of_turn":
            raise ValueError(
                "Blocked-shrink duration must be 'until_end_of_turn'"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "power_delta": self.power_delta,
            "toughness_delta": self.toughness_delta,
            "duration": self.duration,
        }

    @classmethod
    def from_dict(cls, raw: object) -> BlockedShrinkSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Blocked-shrink spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _EXPECTED_SPEC_KEYS:
            raise ValueError("Blocked-shrink spec keys are invalid")
        return cls(
            power_delta=data["power_delta"],
            toughness_delta=data["toughness_delta"],
            duration=data["duration"],
        )


@dataclass(frozen=True, slots=True)
class BlockedShrinkResult:
    """Outcome of resolving one blocked-shrink-beyond-first trigger."""

    source_ref: str
    blocker_count: int
    extra_blockers: int
    power_delta: int
    toughness_delta: int
    continuous_effect_id: str | None
    stale: bool


def blocked_shrink_beyond_first_condition() -> dict[str, Any]:
    """Return the trigger condition binding this event to the source creature."""
    return {"field": "card", "op": "eq", "value": "$source.ref"}


def blocked_shrink_beyond_first_effect(
    power_delta: int,
    toughness_delta: int,
) -> dict[str, Any]:
    """Return the canonical closed effect descriptor for this neutral mechanic."""
    spec = BlockedShrinkSpec(
        power_delta=power_delta,
        toughness_delta=toughness_delta,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def _extract_valid_spec(effect: Any) -> BlockedShrinkSpec | None:
    if not isinstance(effect, Mapping):
        return None
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _EXPECTED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or not _is_strict_int(raw.get(FIELD))
        or raw.get(FIELD) != VERSION
    ):
        return None
    try:
        return BlockedShrinkSpec.from_dict(raw.get(SPEC_FIELD))
    except ValueError:
        return None


def _matches_condition(condition: Any) -> bool:
    if condition is None:
        return True
    if not isinstance(condition, Mapping):
        return False
    raw = thaw_value(condition)
    return isinstance(raw, Mapping) and raw == blocked_shrink_beyond_first_condition()


def blocked_shrink_beyond_first_node_capabilities(
    *,
    effects: Any,
    target_schema: Any = None,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
    event_condition: Any = None,
) -> tuple[str, ...]:
    """Return reused trusted capabilities iff node shape and mechanics match."""
    if (
        cost_schema is not None
        or target_schema is not None
        or not _matches_condition(event_condition)
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or FIELD not in effects[0]
    ):
        return ()
    mechanics = set(mechanic_ids)
    if MECHANIC not in mechanics or not set(CORE_MECHANICS).issubset(mechanics):
        return ()
    if _extract_valid_spec(effects[0]) is None:
        return ()
    return DEPENDENCIES


def blocked_shrink_beyond_first_program_dependencies(
    program: Any,
) -> tuple[str, ...]:
    """Validate and return capability dependencies for this trigger program."""
    if program is None:
        return ()
    effects = getattr(program, "effects", ())
    target_schema = getattr(program, "target_schema", None)
    event_condition = getattr(program, "event_condition", None)
    secondary = (
        target_schema,
        getattr(program, "handlers", ()),
        getattr(program, "cost_schema", None),
        event_condition,
    )
    provenance = getattr(program, "provenance", None) or {}
    claims_owner = (
        provenance.get("template_id") == TEMPLATE
        or contains_nested_key((effects, *secondary), FIELD)
    )
    if not claims_owner:
        return ()
    valid = (
        getattr(program, "cost_schema", None) is None
        and target_schema is None
        and not getattr(program, "handlers", ())
        and getattr(program, "trigger_limit", None) is None
        and _matches_condition(event_condition)
        and not contains_nested_key(secondary, FIELD)
        and isinstance(effects, (list, tuple))
        and len(effects) == 1
        and _extract_valid_spec(effects[0]) is not None
    )
    if not valid:
        raise ValueError(
            "Blocked-shrink-beyond-first requires its exact single untargeted "
            "modify_pt_per_blocker_beyond_first_eot effect"
        )
    return DEPENDENCIES


def is_blocked_shrink_beyond_first_program(program: Any) -> bool:
    """True iff ``program`` is a valid blocked-shrink-beyond-first program."""
    try:
        return bool(blocked_shrink_beyond_first_program_dependencies(program))
    except ValueError:
        return False


def is_closed_blocked_shrink_beyond_first_program(program: Any) -> bool:
    """True iff ``program`` carries every required trusted capability."""
    return is_closed_native_program(
        blocked_shrink_beyond_first_program_dependencies,
        program,
    )


def compute_blocked_shrink_deltas(
    blocker_count: int,
    power_delta: int,
    toughness_delta: int,
) -> tuple[int, int, int]:
    """Return ``(extra_blockers, total_power_delta, total_toughness_delta)``.

    Uses ``extra_blockers = max(0, blocker_count - 1)``.
    """
    if not _is_strict_int(blocker_count) or blocker_count < 0:
        raise ValueError("blocker_count must be a non-negative integer")
    spec = BlockedShrinkSpec(
        power_delta=power_delta,
        toughness_delta=toughness_delta,
    )
    extra_blockers = max(0, blocker_count - 1)
    return (
        extra_blockers,
        extra_blockers * spec.power_delta,
        extra_blockers * spec.toughness_delta,
    )


def _lookup_source_card(host: Any, source: ResolutionEffectSource) -> Any | None:
    cards = host.state.cards
    if source.object_id:
        card = cards.get(source.object_id)
        if card is not None:
            return card
    if source.card_ref:
        card = cards.get(source.card_ref)
        if card is not None:
            return card
    for card in cards.values():
        if source.object_id and getattr(card, "object_id", None) == source.object_id:
            return card
        if source.card_ref and getattr(card, "ref", None) == source.card_ref:
            return card
    return None


def resolve_blocked_shrink_beyond_first(
    host: Any,
    *,
    controller: str,
    source: ResolutionEffectSource,
    spec: BlockedShrinkSpec,
    reason: str = "blocked_shrink_beyond_first",
) -> BlockedShrinkResult:
    """Resolve one blocked-shrink-beyond-first trigger using current blockers."""
    if type(controller) is not str or controller not in host.active_seats:
        raise GameRuleError(
            "Blocked-shrink-beyond-first requires an active controller seat"
        )
    if not isinstance(source, ResolutionEffectSource):
        raise GameRuleError(
            "Blocked-shrink-beyond-first requires typed resolution source identity"
        )
    if not isinstance(spec, BlockedShrinkSpec):
        raise GameRuleError(
            "Blocked-shrink-beyond-first requires a validated BlockedShrinkSpec"
        )
    source_ref = source.card_ref or source.object_id or source.stack_ref
    card = _lookup_source_card(host, source)
    if (
        card is None
        or getattr(card, "zone", None) != "battlefield"
        or bool(getattr(card, "phased_out", False))
        or (
            source.logical_object_id is not None
            and getattr(card, "logical_object_id", None) != source.logical_object_id
        )
    ):
        return BlockedShrinkResult(
            source_ref=source_ref,
            blocker_count=0,
            extra_blockers=0,
            power_delta=0,
            toughness_delta=0,
            continuous_effect_id=None,
            stale=True,
        )
    blocker_count = current_attacker_blocker_count(host.state, card.object_id)
    extra_blockers, total_power, total_toughness = compute_blocked_shrink_deltas(
        blocker_count,
        spec.power_delta,
        spec.toughness_delta,
    )
    if extra_blockers == 0:
        return BlockedShrinkResult(
            source_ref=getattr(card, "ref", source_ref),
            blocker_count=blocker_count,
            extra_blockers=0,
            power_delta=0,
            toughness_delta=0,
            continuous_effect_id=None,
            stale=False,
        )
    try:
        committed = create_resolution_continuous_effect(
            host,
            source=source,
            targets=(card,),
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            operations=(
                ContinuousOperation(
                    "modify_power_toughness",
                    [total_power, total_toughness],
                ),
            ),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
    except (ContinuousEffectError, ContinuousEffectStateError) as exc:
        raise GameRuleError(str(exc)) from exc
    if committed is None:
        raise GameRuleError(
            "Blocked-shrink-beyond-first requires the continuous-effect journal"
        )
    resolved_ref = getattr(card, "ref", source_ref)
    host._log(
        controller,
        "combat.blocked_shrink_beyond_first",
        (
            f"{resolved_ref} gets {total_power:+d}/{total_toughness:+d} until end of turn "
            f"for {extra_blockers} blocker(s) beyond the first."
        ),
        {
            "source": resolved_ref,
            "blocker_count": blocker_count,
            "extra_blockers": extra_blockers,
            "power_delta": total_power,
            "toughness_delta": total_toughness,
            "continuous_effect": committed.effect_id,
            "reason": reason,
        },
        importance=1,
        changed_objects=[card.object_id],
    )
    return BlockedShrinkResult(
        source_ref=resolved_ref,
        blocker_count=blocker_count,
        extra_blockers=extra_blockers,
        power_delta=total_power,
        toughness_delta=total_toughness,
        continuous_effect_id=committed.effect_id,
        stale=False,
    )


__all__ = [
    "BlockedShrinkResult",
    "BlockedShrinkSpec",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EVENT",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "TEMPLATE",
    "VERSION",
    "blocked_shrink_beyond_first_condition",
    "blocked_shrink_beyond_first_effect",
    "blocked_shrink_beyond_first_node_capabilities",
    "blocked_shrink_beyond_first_program_dependencies",
    "compute_blocked_shrink_deltas",
    "is_blocked_shrink_beyond_first_program",
    "is_closed_blocked_shrink_beyond_first_program",
    "resolve_blocked_shrink_beyond_first",
]
