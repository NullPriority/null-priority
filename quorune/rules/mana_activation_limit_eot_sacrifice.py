"""Neutral owner for mana abilities that sacrifice their source at next end step after N activations.

CR 400.7, 602.2, 603.7, 605.1a, 605.3b, 701.17a:
"<cost>: Add {<color>}. If this ability has been activated <N> or more times this
turn, sacrifice ~ at the beginning of the next end step."

Reuses existing trusted capabilities only:
- ``mana.activated.fixed_output``
- ``trigger.delayed.fixed_object_action``
- ``permanent.sacrifice.fixed_source``

Declares zero new capabilities. Per-incarnation per-turn activation counts are
stored in ``source.annotations`` keyed by ability ID and stamped with both
``logical_object_id`` and ``turn_sequence`` so zone changes (CR 400.7, e.g. blink)
and turn boundaries reset both the count and the scheduled flag.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..zone_trigger_events import ZoneTransitionKind


FIELD = "mana_activation_limit_eot_sacrifice_version"
VERSION = 1
MANA_COLOR_FIELD = "mana_color"
THRESHOLD_FIELD = "threshold"
COST_TEXT_FIELD = "cost_text"
ANNOTATION_FIELD = "mana_activation_limit_eot_sacrifice_counts"
DEFAULT_THRESHOLD = 4
DEFAULT_ABILITY_ID = "ab0"

SUPPORTED_MANA_COLORS: frozenset[str] = frozenset({"W", "U", "B", "R", "G", "C"})

MANA_CAPABILITY = "mana.activated.fixed_output"
DELAYED_TRIGGER_CAPABILITY = "trigger.delayed.fixed_object_action"
SACRIFICE_CAPABILITY = "permanent.sacrifice.fixed_source"

CAPABILITY = MANA_CAPABILITY
MECHANIC = "mana-activation-limit-eot-sacrifice"
TEMPLATE = "activated-mana-limit-eot-sacrifice-v1"
OPERATION = "mana_activation_limit_eot_sacrifice"

CORE_MECHANICS: tuple[str, ...] = (
    "sacrifice",
    "fixed-source-sacrifice",
    "fixed-delayed-object-action",
    "cr-603-handling-triggered-abilities",
    MECHANIC,
)

DEPENDENCIES: tuple[str, ...] = (
    MANA_CAPABILITY,
    DELAYED_TRIGGER_CAPABILITY,
    SACRIFICE_CAPABILITY,
)

_ALLOWED_EFFECT_KEYS = frozenset(
    {"op", FIELD, MANA_COLOR_FIELD, THRESHOLD_FIELD, COST_TEXT_FIELD}
)
_ALLOWED_RECORD_KEYS = frozenset(
    {"logical_object_id", "turn_sequence", "count", "scheduled"}
)


def canonical_mana_color(value: Any) -> str:
    """Return a canonical uppercase single mana symbol letter or raise."""
    if type(value) is not str:
        raise ValueError("Mana color must be a string")
    color = value.strip().upper()
    if color not in SUPPORTED_MANA_COLORS:
        raise ValueError(f"Unsupported mana color: {value!r}")
    return color


def canonical_threshold(value: Any) -> int:
    """Return a strictly positive integer activation threshold or raise."""
    if type(value) is not int or value < 1:
        raise ValueError("Activation threshold must be a positive integer")
    return value


def mana_activation_limit_eot_sacrifice_effect(
    mana_color: str,
    threshold: int = DEFAULT_THRESHOLD,
    *,
    cost_text: str = "{1}",
) -> dict[str, Any]:
    """Return the closed neutral effect descriptor for this slice."""
    color = canonical_mana_color(mana_color)
    limit = canonical_threshold(threshold)
    if type(cost_text) is not str or not cost_text.strip():
        raise ValueError("cost_text must be a non-empty string")
    return {
        "op": OPERATION,
        FIELD: VERSION,
        MANA_COLOR_FIELD: color,
        THRESHOLD_FIELD: limit,
        COST_TEXT_FIELD: cost_text.strip(),
    }


def is_mana_activation_limit_eot_sacrifice_effect(effect: Any) -> bool:
    """Return True iff ``effect`` matches the exact closed descriptor schema."""
    if not isinstance(effect, Mapping):
        return False
    raw = thaw_value(effect)
    if not isinstance(raw, Mapping) or set(raw) != _ALLOWED_EFFECT_KEYS:
        return False
    if raw.get("op") != OPERATION:
        return False
    if type(raw.get(FIELD)) is not int or raw.get(FIELD) != VERSION:
        return False
    color = raw.get(MANA_COLOR_FIELD)
    if type(color) is not str or color not in SUPPORTED_MANA_COLORS:
        return False
    threshold = raw.get(THRESHOLD_FIELD)
    if type(threshold) is not int or threshold < 1:
        return False
    cost_text = raw.get(COST_TEXT_FIELD)
    if type(cost_text) is not str or not cost_text.strip():
        return False
    return True


def mana_activation_limit_eot_sacrifice_dependencies(
    effects: Any,
) -> tuple[str, ...]:
    """Return the existing trusted capability dependencies for this slice."""
    if not isinstance(effects, (list, tuple)) or len(effects) != 1:
        raise ValueError(
            "Mana activation-limit EOT sacrifice requires exactly one effect"
        )
    if not is_mana_activation_limit_eot_sacrifice_effect(effects[0]):
        raise ValueError(
            "Mana activation-limit EOT sacrifice effect shape is invalid"
        )
    return DEPENDENCIES


def is_mana_activation_limit_eot_sacrifice_program(program: Any) -> bool:
    """Return True iff ``program`` is a closed battlefield program for this slice."""
    if program is None:
        return False
    effects = getattr(program, "effects", None)
    if not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return False
    if not is_mana_activation_limit_eot_sacrifice_effect(effects[0]):
        return False
    if getattr(program, "active_zone", None) != "battlefield":
        return False
    if getattr(program, "target_schema", None) is not None:
        return False
    deps = tuple(getattr(program, "capability_dependencies", ()) or ())
    if not all(dep in deps for dep in DEPENDENCIES):
        return False
    return True


def mana_activation_limit_eot_sacrifice_spec(
    host: Any,
    source: Any,
    ability: Any,
) -> dict[str, Any] | None:
    """Return the compiled mana-limit descriptor for ``(source, ability)``, if any."""
    semantics = getattr(host, "semantics", None)
    if semantics is None or source is None or ability is None:
        return None
    ability_id = getattr(ability, "ability_id", None)
    if type(ability_id) is not str or not ability_id:
        return None
    from ..entry_copy import copiable_oracle_id

    oracle_id = copiable_oracle_id(source)
    if hasattr(semantics, "programs_for_oracle"):
        programs = semantics.programs_for_oracle(
            oracle_id, active_zone="battlefield", event="activate"
        )
    else:
        return None
    for prog in programs:
        if getattr(prog, "ability_id", None) not in {ability_id, f"ability:{ability_id}"}:
            continue
        effects = getattr(prog, "effects", ())
        if (
            isinstance(effects, (list, tuple))
            and len(effects) == 1
            and is_mana_activation_limit_eot_sacrifice_effect(effects[0])
        ):
            return dict(effects[0])
    return None


def _validate_ability_id(ability_id: str) -> str:
    if type(ability_id) is not str or not ability_id:
        raise ValueError("ability_id must be a non-empty string")
    return ability_id


def _validate_turn_sequence(turn_sequence: Any) -> int:
    if type(turn_sequence) is not int or turn_sequence < 0:
        raise ValueError("turn_sequence must be a non-negative integer")
    return turn_sequence


def _read_current_record(
    source: Any,
    *,
    ability_id: str,
    turn_sequence: int,
) -> tuple[int, bool]:
    annotations = getattr(source, "annotations", None)
    if not isinstance(annotations, Mapping):
        raise GameRuleError("Source annotations are required for activation tracking")
    raw_table = annotations.get(ANNOTATION_FIELD)
    if raw_table is None:
        return 0, False
    if not isinstance(raw_table, Mapping):
        raise GameRuleError("Mana activation limit tracking state is malformed")
    entry = raw_table.get(ability_id)
    if entry is None:
        return 0, False
    if not isinstance(entry, Mapping) or set(entry) != _ALLOWED_RECORD_KEYS:
        raise GameRuleError("Mana activation limit entry is malformed")
    logical_id = getattr(source, "logical_object_id", None)
    entry_logical = entry.get("logical_object_id")
    entry_turn = entry.get("turn_sequence")
    entry_count = entry.get("count")
    entry_scheduled = entry.get("scheduled")
    if (
        type(entry_logical) is not str
        or type(entry_turn) is not int
        or entry_turn < 0
        or type(entry_count) is not int
        or entry_count < 0
        or type(entry_scheduled) is not bool
    ):
        raise GameRuleError("Mana activation limit entry fields are malformed")
    # CR 400.7: a different incarnation or a new turn resets the count and flag.
    if entry_logical != logical_id or entry_turn != turn_sequence:
        return 0, False
    return entry_count, entry_scheduled


def activation_count_for_turn(
    source: Any,
    *,
    ability_id: str = DEFAULT_ABILITY_ID,
    turn_sequence: int,
) -> int:
    """Return this incarnation's activation count for ``turn_sequence``."""
    _validate_ability_id(ability_id)
    _validate_turn_sequence(turn_sequence)
    count, _ = _read_current_record(
        source,
        ability_id=ability_id,
        turn_sequence=turn_sequence,
    )
    return count


def is_sacrifice_scheduled_for_turn(
    source: Any,
    *,
    ability_id: str = DEFAULT_ABILITY_ID,
    turn_sequence: int,
) -> bool:
    """Return True iff the next-end-step sacrifice trigger was already scheduled this turn."""
    _validate_ability_id(ability_id)
    _validate_turn_sequence(turn_sequence)
    _, scheduled = _read_current_record(
        source,
        ability_id=ability_id,
        turn_sequence=turn_sequence,
    )
    return scheduled


def _record_activation(
    source: Any,
    *,
    ability_id: str,
    turn_sequence: int,
    count: int,
    scheduled: bool,
) -> None:
    existing = source.annotations.get(ANNOTATION_FIELD)
    table = dict(existing) if isinstance(existing, Mapping) else {}
    table[ability_id] = {
        "logical_object_id": source.logical_object_id,
        "turn_sequence": turn_sequence,
        "count": count,
        "scheduled": scheduled,
    }
    source.annotations[ANNOTATION_FIELD] = table


def delayed_sacrifice_label(mana_color: str, threshold: int) -> str:
    color = canonical_mana_color(mana_color)
    limit = canonical_threshold(threshold)
    return (
        f"Sacrifice source at the beginning of the next end step "
        f"(mana {{{color}}} activated {limit}+ times this turn)"
    )


def delayed_sacrifice_condition(
    *,
    source_object_id: str,
    source_logical_object_id: str,
    ability_id: str,
    mana_color: str,
    threshold: int,
) -> dict[str, Any]:
    from ..delayed_object_model import OBJECT_TIMINGS

    del source_object_id, source_logical_object_id, ability_id, mana_color, threshold
    return dict(OBJECT_TIMINGS["next_end_step"])


def delayed_sacrifice_stack_template(
    *,
    source_object_id: str,
    source_logical_object_id: str,
    ability_id: str,
    mana_color: str,
    threshold: int,
) -> dict[str, Any]:
    color = canonical_mana_color(mana_color)
    limit = canonical_threshold(threshold)
    return {
        "label": delayed_sacrifice_label(color, limit),
        "context": {
            FIELD: VERSION,
            "source_object_id": source_object_id,
            "source_logical_object_id": source_logical_object_id,
            "ability_id": ability_id,
            MANA_COLOR_FIELD: color,
            THRESHOLD_FIELD: limit,
            "dynamic_effects": [
                {
                    "op": OPERATION,
                    "source_object_id": source_object_id,
                    "source_logical_object_id": source_logical_object_id,
                }
            ],
        },
    }


def activate_mana_limit_eot_sacrifice(
    host: Any,
    source_object_id: str,
    *,
    actor: str,
    mana_color: str,
    threshold: int = DEFAULT_THRESHOLD,
    ability_id: str = DEFAULT_ABILITY_ID,
    add_mana: bool = True,
) -> dict[str, Any]:
    """Produce 1 mana of ``mana_color``, track count, and schedule EOT sacrifice once.

    Returns a summary dict describing the activation outcome and any newly
    scheduled delayed trigger ref.
    """
    color = canonical_mana_color(mana_color)
    limit = canonical_threshold(threshold)
    _validate_ability_id(ability_id)
    if type(actor) is not str or not actor:
        raise GameRuleError("Actor seat must be a non-empty string")
    if type(source_object_id) is not str or not source_object_id:
        raise GameRuleError("source_object_id must be a non-empty string")

    source = host.state.cards.get(source_object_id)
    if source is None or getattr(source, "zone", None) != "battlefield":
        raise GameRuleError("Source permanent must be on the battlefield")
    if getattr(source, "controller", None) != actor:
        raise GameRuleError("Only the permanent's controller may activate this ability")
    if bool(getattr(source, "phased_out", False)):
        raise GameRuleError("Phased-out permanent cannot activate abilities")

    player = host.state.players.get(actor)
    if player is None:
        raise GameRuleError(f"Unknown player seat: {actor!r}")

    turn_sequence = _validate_turn_sequence(getattr(host.state, "turn_sequence", 0))
    prior_count, already_scheduled = _read_current_record(
        source,
        ability_id=ability_id,
        turn_sequence=turn_sequence,
    )
    new_count = prior_count + 1

    if add_mana:
        player.mana_pool[color] = int(player.mana_pool.get(color, 0)) + 1

    scheduled_now = False
    delayed_trigger_ref: str | None = None
    if new_count >= limit and not already_scheduled:
        from ..trigger_processing import schedule_delayed_trigger

        logical_id = source.logical_object_id
        delayed = schedule_delayed_trigger(
            host,
            controller=actor,
            label=delayed_sacrifice_label(color, limit),
            event_kind="step.begin",
            condition=delayed_sacrifice_condition(
                source_object_id=source.object_id,
                source_logical_object_id=logical_id,
                ability_id=ability_id,
                mana_color=color,
                threshold=limit,
            ),
            stack_template=delayed_sacrifice_stack_template(
                source_object_id=source.object_id,
                source_logical_object_id=logical_id,
                ability_id=ability_id,
                mana_color=color,
                threshold=limit,
            ),
            source_object_id=source.object_id,
            source_logical_object_id=logical_id,
            referred_object_ids=(source.object_id,),
            once=True,
        )
        delayed_trigger_ref = delayed.ref
        already_scheduled = True
        scheduled_now = True

    _record_activation(
        source,
        ability_id=ability_id,
        turn_sequence=turn_sequence,
        count=new_count,
        scheduled=already_scheduled,
    )

    if hasattr(host, "_log"):
        host._log(
            actor,
            "mana.activation_limit_eot_sacrifice",
            f"Added {{{color}}} (activation {new_count}/{limit})",
            {
                "source_object_id": source.object_id,
                "source_logical_object_id": source.logical_object_id,
                "mana_color": color,
                "activation_count": new_count,
                "threshold": limit,
                "scheduled_now": scheduled_now,
                "delayed_trigger_ref": delayed_trigger_ref,
            },
            changed_objects=(source.object_id,),
            changed_players=(actor,),
        )

    return {
        "mana_color": color,
        "activation_count": new_count,
        "threshold": limit,
        "scheduled": already_scheduled,
        "scheduled_now": scheduled_now,
        "delayed_trigger_ref": delayed_trigger_ref,
        "logical_object_id": source.logical_object_id,
        "turn_sequence": turn_sequence,
    }


def resolve_mana_activation_limit_eot_sacrifice(
    host: Any,
    *,
    source_object_id: str,
    source_logical_object_id: str,
    reason: str = "mana_activation_limit_eot_sacrifice",
) -> bool:
    """Sacrifice the exact recorded incarnation if it is still on the battlefield.

    Returns True iff the sacrifice moved that incarnation off the battlefield.
    Returns False (no-op) if the card left or changed incarnation (CR 400.7).
    """
    if type(source_object_id) is not str or not source_object_id:
        raise ValueError("source_object_id must be a non-empty string")
    if type(source_logical_object_id) is not str or not source_logical_object_id:
        raise ValueError("source_logical_object_id must be a non-empty string")

    card = host.state.cards.get(source_object_id)
    if (
        card is None
        or getattr(card, "zone", None) != "battlefield"
        or getattr(card, "logical_object_id", None) != source_logical_object_id
    ):
        return False

    from ..zone_transitions import ZoneTransitionOwner

    ZoneTransitionOwner(host).move_card(
        card.object_id,
        "graveyard",
        reason=reason,
        semantic_events=True,
        transition_kind=ZoneTransitionKind.SACRIFICE,
    )
    after = host.state.cards.get(source_object_id)
    return not (
        after is not None
        and getattr(after, "zone", None) == "battlefield"
        and getattr(after, "logical_object_id", None) == source_logical_object_id
    )


__all__ = [
    "ANNOTATION_FIELD",
    "CAPABILITY",
    "CORE_MECHANICS",
    "COST_TEXT_FIELD",
    "DEFAULT_ABILITY_ID",
    "DEFAULT_THRESHOLD",
    "DELAYED_TRIGGER_CAPABILITY",
    "DEPENDENCIES",
    "FIELD",
    "MANA_CAPABILITY",
    "MANA_COLOR_FIELD",
    "MECHANIC",
    "OPERATION",
    "SACRIFICE_CAPABILITY",
    "SUPPORTED_MANA_COLORS",
    "TEMPLATE",
    "THRESHOLD_FIELD",
    "VERSION",
    "activate_mana_limit_eot_sacrifice",
    "activation_count_for_turn",
    "canonical_mana_color",
    "canonical_threshold",
    "delayed_sacrifice_condition",
    "delayed_sacrifice_label",
    "delayed_sacrifice_stack_template",
    "is_mana_activation_limit_eot_sacrifice_effect",
    "is_mana_activation_limit_eot_sacrifice_program",
    "is_sacrifice_scheduled_for_turn",
    "mana_activation_limit_eot_sacrifice_dependencies",
    "mana_activation_limit_eot_sacrifice_effect",
    "resolve_mana_activation_limit_eot_sacrifice",
]
