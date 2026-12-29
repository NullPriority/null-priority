"""Neutral owner for once-per-turn controlled artifact departure token triggers.

CR 101.4, 111.1, 111.3, 400.7, 603.2, 603.2c, 603.3, 603.6c, 603.10, 603.10a:
"Whenever one or more artifacts you control leave the battlefield during your turn,
create a <fixed token>. This ability triggers only once each turn."

Composes existing trusted capabilities and runtime owners with zero new capability IDs:
- ``permanent.leave`` normalized zone-change event (fires for any destination zone,
  including tokens and self-departure LKI snapshots).
- ``one_or_more_event_batch`` trigger aggregation coverage.
- ``TriggerLimitSpec(2, source_scope="event_incarnation")`` once-per-turn quota
  (preserves usage across control changes, tracks departed sources via pending claims,
  refreshes on new incarnations and new turns, and suppresses trigger multipliers).
- ``token.creation.fixed_definition`` single fixed token creation (routed through
  ``host.create_token``, preserving token replacement effects).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..fixed_token_production import (
    fixed_creature_token_characteristics,
    fixed_ordinary_token_name,
)
from ..replacement.immutable import FrozenMap, thaw_value
from .rdup_5_common import is_closed_typed_program
from .token_creation_capability_shapes import fixed_token_creation_node_capabilities
from .trigger_limits import TriggerLimitSpec


TEMPLATE = "artifact-leave-turn-fixed-token-trigger-v1"
EVENT = "permanent.leave"
ACTIVE_ZONE = "battlefield"
COVERAGE: tuple[str, ...] = (CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch")

CORE_MECHANICS: tuple[str, ...] = (
    "cr-603-handling-triggered-abilities",
    "trigger-event-normalized-zone-change",
    "cr-111-tokens",
    "fixed-token-production",
)

# Reuses existing trusted capabilities (supported on traditional,
# commander_duel, and commander_review). Zero new capability IDs required.
DEPENDENCIES: tuple[str, ...] = (
    "trigger.event.normalized_zone_change",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "trigger.usage.once_per_turn",
    "trigger.usage.departure_incarnation",
    "token.creation.fixed_definition",
)

_EXPECTED_TOKEN_DEPENDENCIES = ("token.creation.fixed_definition",)
_DISALLOWED_COVERAGE = frozenset({"intervening_condition"})
_ALLOWED_TOKEN_KEYS = frozenset({"op", "controller", "name", "quantity", "tapped", "characteristics"})


def artifact_leave_turn_condition() -> dict[str, Any]:
    """Return the canonical controller's-turn controlled-artifact departure condition."""
    return {
        "all": [
            {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
            {"field": "types", "op": "contains_any", "value": ["artifact"]},
            {"field": "source_controller_is_active_player", "op": "eq", "value": True},
        ]
    }


def artifact_leave_turn_trigger_limit() -> dict[str, Any]:
    """Return the canonical schema-v2 event-incarnation once-per-turn trigger limit."""
    return TriggerLimitSpec(2, source_scope="event_incarnation").to_dict()


def default_construct_token_effect() -> dict[str, Any]:
    """Return the canonical 1/1 colorless Construct artifact creature token effect."""
    return {
        "op": "create_token",
        "controller": "$controller",
        "name": fixed_ordinary_token_name("Construct"),
        "quantity": 1,
        "characteristics": fixed_creature_token_characteristics(
            ("Artifact", "Creature"),
            "Construct",
            [],
            "1",
            "1",
        ),
    }


def _frozen_condition(value: Any) -> FrozenMap | None:
    if not isinstance(value, Mapping):
        return None
    try:
        return FrozenMap(thaw_value(value))
    except (TypeError, ValueError):
        return None


def _matches_exact_condition(value: Any) -> bool:
    frozen = _frozen_condition(value)
    return frozen is not None and frozen == FrozenMap(artifact_leave_turn_condition())


def _matches_exact_limit(value: Any) -> bool:
    if not isinstance(value, Mapping):
        return False
    try:
        spec = TriggerLimitSpec.from_dict(thaw_value(value))
    except (TypeError, ValueError):
        return False
    return spec == TriggerLimitSpec(2, source_scope="event_incarnation")


def token_effect_capabilities(
    effect: Any,
    mechanic_ids: Iterable[str] = (),
) -> tuple[str, ...]:
    """Return canonical capability dependencies for one fixed-definition ``create_token`` effect."""
    if not isinstance(effect, Mapping):
        return ()
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or not set(raw).issubset(_ALLOWED_TOKEN_KEYS)
        or raw.get("op") != "create_token"
        or raw.get("controller") != "$controller"
        or type(raw.get("quantity")) is not int
        or raw["quantity"] <= 0
    ):
        return ()
    if "tapped" in raw and type(raw["tapped"]) is not bool:
        return ()
    if "target" in raw or "copy_spec" in raw:
        return ()
    mechanics = tuple(dict.fromkeys(("cr-111-tokens", *mechanic_ids)))
    try:
        token_deps = tuple(
            fixed_token_creation_node_capabilities(
                effects=(raw,),
                target_schema=None,
                mechanic_ids=mechanics,
            )
        )
    except (TypeError, ValueError, KeyError):
        return ()
    if not token_deps or "token.creation.fixed_definition" not in token_deps:
        return ()
    return token_deps


def is_fixed_token_result_effect(
    effect: Any,
    mechanic_ids: Iterable[str] = (),
) -> bool:
    """True iff ``effect`` is one untargeted fixed-definition ``create_token`` instruction."""
    return bool(token_effect_capabilities(effect, mechanic_ids))


def matches_artifact_leave_turn_event(
    event: str,
    context: Mapping[str, Any],
    *,
    source_controller: str,
    active_player: str,
) -> bool:
    """Pure predicate mirroring ``artifact_leave_turn_condition()`` for one event occurrence."""
    if (
        event != EVENT
        or not isinstance(context, Mapping)
        or type(source_controller) is not str
        or not source_controller
        or type(active_player) is not str
        or not active_player
    ):
        return False
    if source_controller != active_player:
        return False
    if context.get("previous_controller") != source_controller:
        return False
    types = context.get("types")
    if not isinstance(types, (list, tuple, set, frozenset)):
        return False
    return "artifact" in types


def artifact_leave_turn_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
    trigger_limit: Any = None,
    event_condition: Any = None,
) -> tuple[str, ...]:
    """Return reused capability dependencies iff the node shape matches this owner exactly."""
    del mechanic_ids
    if (
        target_schema is not None
        or cost_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
    ):
        return ()
    token_deps = token_effect_capabilities(effects[0])
    if not token_deps:
        return ()
    if trigger_limit is not None and not _matches_exact_limit(trigger_limit):
        return ()
    if event_condition is not None and not _matches_exact_condition(event_condition):
        return ()
    return tuple(dict.fromkeys((*DEPENDENCIES, *token_deps)))


def artifact_leave_turn_program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return capability dependencies for a matching compiled trigger program."""
    if program is None:
        return ()
    provenance = getattr(program, "provenance", None) or {}
    template_id = provenance.get("template_id")
    effects = getattr(program, "effects", ())
    matches_condition = _matches_exact_condition(getattr(program, "event_condition", None))
    matches_limit = _matches_exact_limit(getattr(program, "trigger_limit", None))
    token_deps = (
        token_effect_capabilities(effects[0])
        if isinstance(effects, (list, tuple)) and len(effects) == 1
        else ()
    )
    matches_effect = bool(token_deps)
    if template_id != TEMPLATE and not (matches_condition and matches_limit and matches_effect):
        return ()

    ability_id = str(getattr(program, "ability_id", "") or "")
    coverage = set(getattr(program, "coverage", ()) or ())
    valid = (
        getattr(program, "event", None) == EVENT
        and getattr(program, "active_zone", None) == ACTIVE_ZONE
        and ability_id.startswith("trigger:")
        and matches_condition
        and matches_limit
        and getattr(program, "target_schema", None) is None
        and getattr(program, "cost_schema", None) is None
        and not getattr(program, "handlers", ())
        and getattr(program, "destination", None) is None
        and "one_or_more_event_batch" in coverage
        and not _DISALLOWED_COVERAGE.intersection(coverage)
        and matches_effect
    )
    if not valid:
        raise ValueError(
            "Controlled artifact departure trigger requires an untargeted battlefield "
            "permanent.leave trigger during controller's turn with one_or_more_event_batch, "
            "schema-v2 event_incarnation once-per-turn limit, and a fixed token definition"
        )
    return tuple(dict.fromkeys((*DEPENDENCIES, *token_deps)))


def is_artifact_leave_turn_program(program: Any) -> bool:
    """True iff ``program`` matches this closed artifact-departure trigger contract."""
    if program is None:
        return False
    provenance = getattr(program, "provenance", None) or {}
    if provenance.get("template_id") != TEMPLATE:
        effects = getattr(program, "effects", ())
        if not (
            _matches_exact_condition(getattr(program, "event_condition", None))
            and _matches_exact_limit(getattr(program, "trigger_limit", None))
            and isinstance(effects, (list, tuple))
            and len(effects) == 1
            and is_fixed_token_result_effect(effects[0])
        ):
            return False
    try:
        return bool(artifact_leave_turn_program_dependencies(program))
    except ValueError:
        return False


def is_closed_artifact_leave_turn_program(program: Any) -> bool:
    """True iff ``program`` carries every required trusted capability dependency."""
    return is_closed_typed_program(artifact_leave_turn_program_dependencies, program)


__all__ = [
    "ACTIVE_ZONE",
    "CORE_MECHANICS",
    "COVERAGE",
    "DEPENDENCIES",
    "EVENT",
    "TEMPLATE",
    "artifact_leave_turn_condition",
    "artifact_leave_turn_node_capabilities",
    "artifact_leave_turn_program_dependencies",
    "artifact_leave_turn_trigger_limit",
    "default_construct_token_effect",
    "is_artifact_leave_turn_program",
    "is_closed_artifact_leave_turn_program",
    "is_fixed_token_result_effect",
    "matches_artifact_leave_turn_event",
    "token_effect_capabilities",
]
