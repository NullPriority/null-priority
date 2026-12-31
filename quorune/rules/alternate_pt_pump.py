"""Neutral runtime helper for symmetric +N/-N or -N/+N EOT target choices.

Implements the shared rules behavior for effects reading
"target creature gets +N/-N or -N/+N until end of turn." (CR 115.1, 608.2b,
608.2d, 608.2h, 611.2c, 613.4c):
- Uses the exact closed 5-key ``choose_option`` payload supported natively by
  ``quorune.semantic_choices.scalar.ChooseOptionHandler`` so the controller
  makes an explicit binary choice as the effect resolves (no silent default).
- Routes the chosen stat delta through the canonical Layer 7c continuous effect
  pipeline (``create_resolution_continuous_effect`` with
  ``ContinuousEffectDuration.UNTIL_END_OF_TURN``).
- Rejects missing/invalid choices and wrong actors before any state mutation.
- Fizzles cleanly (no modifier created) when the target is no longer a live
  creature on the battlefield.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ..continuous_effect_state import (
    ContinuousEffectDuration,
    ContinuousEffectStateError,
    ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from ..continuous_effects import ContinuousOperation, Layer
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import nested_effects
from .p2_common import primary_types

ALTERNATE_PT_PUMP_OPERATION = "choose_option"
ALTERNATE_PT_PUMP_CAPABILITY = "continuous.resolution.alternate_pt_pump"
ALTERNATE_PT_PUMP_TEMPLATE = "alternate-pt-pump-target-creature-v1"
ALTERNATE_PT_PUMP_MECHANIC = "alternate-pt-pump"
ALTERNATE_PT_PUMP_PROMPT = "Choose a temporary stat change for the targeted creature."
ALTERNATE_PT_PUMP_DEPENDENCIES: tuple[str, ...] = (
    ALTERNATE_PT_PUMP_CAPABILITY,
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "target.revalidate_resolution",
)
ALTERNATE_PT_PUMP_OFFICIAL_RULES: tuple[str, ...] = (
    "115.1",
    "608.2b",
    "608.2d",
    "608.2h",
    "611.2c",
    "613.4c",
)

_MAX_MAGNITUDE = 99
_EFFECT_KEYS = frozenset({"op", "player", "prompt", "options", "then_by_choice"})


def _validate_magnitude(magnitude: Any) -> int:
    if type(magnitude) is not int or not 1 <= magnitude <= _MAX_MAGNITUDE:
        raise ValueError(
            f"Alternate P/T pump requires an integer magnitude in 1..{_MAX_MAGNITUDE}"
        )
    return magnitude


def alternate_pt_option_ids(magnitude: int) -> tuple[str, str]:
    """Return the canonical ordered option identifiers ``(+N/-N, -N/+N)``."""
    n = _validate_magnitude(magnitude)
    return (f"+{n}/-{n}", f"-{n}/+{n}")


def alternate_pt_target_schema() -> dict[str, Any]:
    """Return the canonical single-target creature schema."""
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature"],
        "count": 1,
    }


def alternate_pt_pump_effect(
    magnitude: int,
    *,
    card_ref: str = "$target.0",
) -> dict[str, Any]:
    """Build the closed 5-key ``choose_option`` AST effect descriptor."""
    n = _validate_magnitude(magnitude)
    if type(card_ref) is not str or not card_ref.strip():
        raise ValueError("Alternate P/T pump requires a non-empty card reference")
    pos_neg, neg_pos = alternate_pt_option_ids(n)
    return {
        "op": ALTERNATE_PT_PUMP_OPERATION,
        "player": "$controller",
        "prompt": ALTERNATE_PT_PUMP_PROMPT,
        "options": [
            {"id": pos_neg, "label": pos_neg},
            {"id": neg_pos, "label": neg_pos},
        ],
        "then_by_choice": {
            pos_neg: [
                {
                    "op": "modify_stats_until_end_of_turn",
                    "card": card_ref,
                    "power": n,
                    "toughness": -n,
                }
            ],
            neg_pos: [
                {
                    "op": "modify_stats_until_end_of_turn",
                    "card": card_ref,
                    "power": -n,
                    "toughness": n,
                }
            ],
        },
    }


def validate_alternate_pt_pump_effect(
    effect: Mapping[str, Any],
    *,
    expected_card_ref: str = "$target.0",
) -> int:
    """Strictly validate an alternate P/T pump descriptor and return magnitude N."""
    if not isinstance(effect, Mapping) or set(effect) != _EFFECT_KEYS:
        raise ValueError("Alternate P/T pump effect fields are closed")
    if effect.get("op") != ALTERNATE_PT_PUMP_OPERATION:
        raise ValueError("Alternate P/T pump effect requires op='choose_option'")
    if effect.get("player") != "$controller":
        raise ValueError("Alternate P/T pump effect requires player='$controller'")
    if effect.get("prompt") != ALTERNATE_PT_PUMP_PROMPT:
        raise ValueError("Alternate P/T pump effect has unexpected prompt")
    options = effect.get("options")
    branches = effect.get("then_by_choice")
    if not isinstance(options, (list, tuple)) or len(options) != 2:
        raise ValueError("Alternate P/T pump effect requires exactly two options")
    if not isinstance(branches, Mapping) or len(branches) != 2:
        raise ValueError("Alternate P/T pump effect requires exactly two branches")
    first_opt = options[0]
    if not isinstance(first_opt, Mapping) or type(first_opt.get("id")) is not str:
        raise ValueError("Alternate P/T pump first option is malformed")
    first_branch = branches.get(first_opt["id"])
    if (
        not isinstance(first_branch, (list, tuple))
        or len(first_branch) != 1
        or not isinstance(first_branch[0], Mapping)
    ):
        raise ValueError("Alternate P/T pump branch is malformed")
    power = first_branch[0].get("power")
    toughness = first_branch[0].get("toughness")
    if type(power) is not int or type(toughness) is not int or power <= 0 or toughness != -power:
        raise ValueError("Alternate P/T pump first branch must be +N/-N")
    n = _validate_magnitude(power)
    expected = alternate_pt_pump_effect(n, card_ref=expected_card_ref)
    if thaw_value(effect) != expected:
        raise ValueError("Alternate P/T pump descriptor does not match canonical shape")
    # Re-verify integer types on both branches to reject bool substitution (True == 1).
    for option_id, branch in branches.items():
        leaf = branch[0]
        if (
            type(leaf.get("power")) is not int
            or type(leaf.get("toughness")) is not int
        ):
            raise ValueError(
                f"Alternate P/T pump branch {option_id!r} requires integer deltas"
            )
    return n


def alternate_pt_pump_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Sequence[str] | set[str] | frozenset[str],
) -> tuple[str, ...]:
    """Return capability closure for a node using the alternate P/T pump."""
    if len(effects) != 1 or not isinstance(target_schema, Mapping):
        return ()
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if ALTERNATE_PT_PUMP_MECHANIC not in mechanics:
        return ()
    if (
        type(target_schema.get("count")) is not int
        or thaw_value(target_schema) != alternate_pt_target_schema()
    ):
        return ()
    try:
        validate_alternate_pt_pump_effect(effects[0])
    except (TypeError, ValueError):
        return ()
    return ALTERNATE_PT_PUMP_DEPENDENCIES


def alternate_pt_pump_program_dependencies(program: Any) -> tuple[str, ...]:
    """Recover runtime capability dependencies for a compiled program."""
    effects = tuple(getattr(program, "effects", ()))
    handlers = tuple(getattr(program, "handlers", ()))
    all_effects = tuple(nested_effects((effects, handlers)))
    marked = (
        ALTERNATE_PT_PUMP_CAPABILITY
        in getattr(program, "capability_dependencies", ())
        or ALTERNATE_PT_PUMP_MECHANIC in getattr(program, "coverage", ())
        or any(
            isinstance(effect, Mapping)
            and effect.get("op") == ALTERNATE_PT_PUMP_OPERATION
            and effect.get("prompt") == ALTERNATE_PT_PUMP_PROMPT
            for effect in all_effects
        )
    )
    if not marked:
        return ()
    target_schema = getattr(program, "target_schema", None)
    if (
        len(effects) != 1
        or handlers
        or getattr(program, "trigger_limit", None) is not None
        or not isinstance(target_schema, Mapping)
        or type(target_schema.get("count")) is not int
        or thaw_value(target_schema) != alternate_pt_target_schema()
    ):
        raise ValueError(
            "Alternate P/T pump requires one single-target creature choice effect"
        )
    validate_alternate_pt_pump_effect(thaw_value(effects[0]))
    return ALTERNATE_PT_PUMP_DEPENDENCIES


def _is_live_creature(host: Any, card: Any) -> bool:
    if (
        card is None
        or getattr(card, "zone", None) != "battlefield"
        or getattr(card, "phased_out", False)
    ):
        return False
    data = host._effective_card_data(card)
    type_line = str(data.get("type_line") or "")
    type_parts = getattr(host, "_type_parts", None)
    if callable(type_parts):
        types = frozenset(str(part).casefold() for part in type_parts(type_line)[0])
    else:
        types = primary_types(type_line)
    return "creature" in types


def _find_target_card(host: Any, ref: str) -> Any | None:
    if type(ref) is not str or not ref:
        return None
    for card in host.state.cards.values():
        if getattr(card, "ref", None) == ref or getattr(card, "object_id", None) == ref:
            return card
    return None


def resolve_alternate_pt_pump(
    host: Any,
    *,
    actor: str,
    controller: str,
    target_ref: str,
    magnitude: int,
    choice: str | None,
    source: ResolutionEffectSource | None = None,
    stack_ref: str | None = None,
    reason: str = "alternate power/toughness modifier",
) -> tuple[int, int] | None:
    """Resolve an explicit binary +N/-N or -N/+N choice through Layer 7c.

    Raises ``GameRuleError`` on wrong actor, missing/empty choice, invalid
    option ID, invalid magnitude, or missing continuous-effect ledger.
    Returns ``None`` if the targeted object is no longer a live creature on
    the battlefield (clean fizzle with no modifier created).
    """
    try:
        n = _validate_magnitude(magnitude)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if type(actor) is not str or not actor or type(controller) is not str or not controller:
        raise GameRuleError("Alternate P/T pump requires valid actor and controller seats")
    players = getattr(host.state, "players", None)
    if not isinstance(players, Mapping) or actor not in players or controller not in players:
        raise GameRuleError("Alternate P/T pump seat is not in the game state")
    if actor != controller:
        raise GameRuleError("Only the resolving controller may choose +N/-N or -N/+N")
    pos_neg, neg_pos = alternate_pt_option_ids(n)
    if choice is None or type(choice) is not str or choice not in (pos_neg, neg_pos):
        raise GameRuleError(
            f"Alternate P/T pump requires an explicit choice of {pos_neg!r} or {neg_pos!r}"
        )
    if host.state.continuous_effects is None:
        raise GameRuleError(
            "Alternate P/T pump requires canonical Layer 7c continuous-effect state"
        )
    card = _find_target_card(host, target_ref)
    if not _is_live_creature(host, card):
        return None
    power_delta, toughness_delta = (n, -n) if choice == pos_neg else (-n, n)
    resolved_source = source
    if resolved_source is None:
        resolved_source = ResolutionEffectSource(
            object_id=card.object_id,
            logical_object_id=card.logical_object_id,
            card_ref=card.ref,
            stack_ref=stack_ref or f"alternate-pt-pump:{card.ref}",
        )
    try:
        created = create_resolution_continuous_effect(
            host,
            source=resolved_source,
            targets=(card,),
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            operations=(
                ContinuousOperation(
                    "modify_power_toughness",
                    [power_delta, toughness_delta],
                ),
            ),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
    except ContinuousEffectStateError as exc:
        raise GameRuleError(str(exc)) from exc
    if created is None:
        raise GameRuleError("Alternate P/T pump Layer 7c commit returned no effect")
    log_fn = getattr(host, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            "permanent.stats",
            f"{card.ref} got {power_delta:+d}/{toughness_delta:+d} until end of turn.",
            {
                "object": card.ref,
                "power": power_delta,
                "toughness": toughness_delta,
                "choice": choice,
                "reason": reason,
            },
            importance=1,
            changed_objects=[card.object_id],
        )
    return (power_delta, toughness_delta)


__all__ = [
    "ALTERNATE_PT_PUMP_CAPABILITY",
    "ALTERNATE_PT_PUMP_DEPENDENCIES",
    "ALTERNATE_PT_PUMP_MECHANIC",
    "ALTERNATE_PT_PUMP_OFFICIAL_RULES",
    "ALTERNATE_PT_PUMP_OPERATION",
    "ALTERNATE_PT_PUMP_PROMPT",
    "ALTERNATE_PT_PUMP_TEMPLATE",
    "alternate_pt_option_ids",
    "alternate_pt_pump_effect",
    "alternate_pt_pump_node_capabilities",
    "alternate_pt_pump_program_dependencies",
    "alternate_pt_target_schema",
    "resolve_alternate_pt_pump",
    "validate_alternate_pt_pump_effect",
]
