"""Neutral owner for "Whenever this creature enters or attacks" triggers.

Covers two closed, card-name-agnostic triggered-ability shapes:

1. ``DISTINCT_POWERS_DOUBLE_STRIKE_TEMPLATE`` (CR 510.1, 510.4, 603.2, 608.2h,
   611.2c, 613.1f, 702.4):
   "Whenever this creature enters or attacks, choose any number of creatures with
   different powers. Those creatures gain double strike until end of turn."
   - Untargeted (``target_schema=None``): the set is chosen on resolution.
   - Zero, one, or multiple creatures may be chosen as long as every chosen
     creature has a distinct live effective power at resolution time.
   - Reuses ``_apply_grant_keyword_until_end_of_turn`` so grants flow through
     Layer 6 continuous effects, combat damage steps, and end-of-turn cleanup.

2. ``DRAW_EXILE_FORETELL_TEMPLATE`` (CR 118.6, 121.1, 400.7, 406.3a, 603.2,
   702.143a, 702.143d):
   "Whenever this creature enters or attacks, draw a card, then exile a card
   from your hand face down. It becomes foretold. Its foretell cost is its mana
   cost reduced by {2}."
   - Draws via the engine's replacement-aware ``draw`` effect op.
   - Exiles a card from the controller's hand via ``ZoneTransitionOwner`` and
     designates it foretold via ``mark_foretold_by_effect`` (owner-private,
     face down) with a reduced generic mana cost.
   - Reduces only generic mana (colored and colorless symbols are untouched).
   - Cards with no mana cost (such as lands) become foretold with ``spec=None``
     and have no foretell cost.
   - Does not emit ``card.foretell`` (the controller did not take the foretell
     special action).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import copy
import re
from typing import Any

from ..cast_lifecycles import (
    FixedCastLifecycleKind,
    FixedCastLifecycleSpec,
    current_foretell,
)
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key


MECHANIC = "etb-or-attack-triggers"
DISTINCT_POWERS_DOUBLE_STRIKE_MECHANIC = "etb-or-attack-distinct-powers-double-strike"
DRAW_EXILE_FORETELL_MECHANIC = "etb-or-attack-draw-exile-foretell"

DISTINCT_POWERS_DOUBLE_STRIKE_TEMPLATE = "etb-or-attack-distinct-powers-double-strike-v1"
DRAW_EXILE_FORETELL_TEMPLATE = "etb-or-attack-draw-exile-foretell-v1"

DISTINCT_POWERS_DOUBLE_STRIKE_OP = "etb_or_attack_distinct_powers_double_strike"
DRAW_EXILE_FORETELL_OP = "etb_or_attack_draw_exile_foretell"

DISTINCT_POWERS_DOUBLE_STRIKE_FIELD = "etb_or_attack_distinct_powers_double_strike_v1"
DRAW_EXILE_FORETELL_FIELD = "etb_or_attack_draw_exile_foretell_v1"

SCHEMA_VERSION = 1
ACTIVE_ZONE = "battlefield"
EVENT = "permanent.enter"
EVENT_SUBSCRIPTIONS: tuple[dict[str, Any], ...] = (
    {"event": "permanent.enter", "condition": {"field": "card", "op": "eq", "value": "$source.ref"}},
    {"event": "creature.attacks", "condition": {"field": "card", "op": "eq", "value": "$source.ref"}},
)

COMMON_DEPENDENCIES: tuple[str, ...] = (
    "trigger.effect.fixed_event",
    "trigger.event.normalized_zone_change",
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
)
DISTINCT_POWERS_DOUBLE_STRIKE_DEPENDENCIES: tuple[str, ...] = (
    *COMMON_DEPENDENCIES,
    "combat.damage.participation.strike_steps",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
)
DRAW_EXILE_FORETELL_DEPENDENCIES: tuple[str, ...] = (
    *COMMON_DEPENDENCIES,
    "zone.draw.library_to_hand",
    "zone.change.destination_replacement",
    "casting.lifecycle.fixed_zone_cast",
    "zone.move.fixed_private_hand_choice",
)
DEPENDENCIES: tuple[str, ...] = tuple(
    dict.fromkeys(
        (
            *DISTINCT_POWERS_DOUBLE_STRIKE_DEPENDENCIES,
            *DRAW_EXILE_FORETELL_DEPENDENCIES,
        )
    )
)

_MANA_SYMBOL_ORDER: tuple[str, ...] = ("W", "U", "B", "R", "G", "C")
_ORDINARY_MANA_SYMBOL_RE = re.compile(r"\{(0|[1-9][0-9]*|[WUBRGC])\}")

_DISTINCT_POWERS_DOUBLE_STRIKE_RE = re.compile(
    r"^Whenever this creature enters or attacks, "
    r"choose any number of creatures with different powers\. "
    r"Those creatures gain double strike until end of turn\."
    r"(?:\s+\(.*\))?$",
    re.IGNORECASE,
)

_DRAW_EXILE_FORETELL_RE = re.compile(
    r"^Whenever this creature enters or attacks, "
    r"draw a card, then exile a card from your hand face down\. "
    r"It becomes foretold\. "
    r"Its foretell cost is its mana cost reduced by \{(?P<reduction>[1-9][0-9]*)\}\."
    r"(?:\s+\(.*\))?$",
    re.IGNORECASE,
)


def _normalize_text(text: str) -> str:
    return " ".join(text.replace("\u2019", "'").split())


def _extract_matching_line(printed_text: str, pattern: re.Pattern[str]) -> re.Match[str] | None:
    if not isinstance(printed_text, str) or not printed_text.strip():
        return None
    full = _normalize_text(printed_text)
    match = pattern.fullmatch(full)
    if match is not None:
        return match
    for line in printed_text.splitlines():
        normalized = _normalize_text(line)
        if not normalized:
            continue
        line_match = pattern.fullmatch(normalized)
        if line_match is not None:
            return line_match
    return None


def _validate_distinct_powers_spec(spec: Any) -> None:
    if not isinstance(spec, Mapping):
        raise ValueError("Distinct-powers double-strike spec must be a mapping")
    expected_keys = {"schema_version", "keyword", "duration"}
    if set(spec) != expected_keys:
        raise ValueError("Distinct-powers double-strike spec fields are closed")
    if type(spec["schema_version"]) is not int or spec["schema_version"] != SCHEMA_VERSION:
        raise ValueError("Unsupported distinct-powers double-strike schema version")
    if spec["keyword"] != "Double Strike":
        raise ValueError("Distinct-powers double-strike spec must grant Double Strike")
    if spec["duration"] != "end_of_turn":
        raise ValueError("Distinct-powers double-strike spec must expire at end of turn")


def _validate_draw_exile_foretell_spec(spec: Any) -> None:
    if not isinstance(spec, Mapping):
        raise ValueError("Draw-exile-foretell spec must be a mapping")
    expected_keys = {"schema_version", "draw_count", "generic_reduction"}
    if set(spec) != expected_keys:
        raise ValueError("Draw-exile-foretell spec fields are closed")
    if type(spec["schema_version"]) is not int or spec["schema_version"] != SCHEMA_VERSION:
        raise ValueError("Unsupported draw-exile-foretell schema version")
    if type(spec["draw_count"]) is not int or spec["draw_count"] != 1:
        raise ValueError("Draw-exile-foretell spec requires draw_count=1")
    if type(spec["generic_reduction"]) is not int or spec["generic_reduction"] < 1:
        raise ValueError("Draw-exile-foretell spec requires a positive integer generic_reduction")


def compile_etb_or_attack_distinct_powers_double_strike(
    printed_text: str,
    *,
    source_is_permanent: bool = True,
) -> tuple[str, list[dict[str, Any]], None, list[str]] | None:
    """Compile the untargeted distinct-powers double-strike ETB-or-attack trigger."""
    if not source_is_permanent:
        return None
    if _extract_matching_line(printed_text, _DISTINCT_POWERS_DOUBLE_STRIKE_RE) is None:
        return None
    spec = {
        "schema_version": SCHEMA_VERSION,
        "keyword": "Double Strike",
        "duration": "end_of_turn",
    }
    effects = [
        {
            "op": DISTINCT_POWERS_DOUBLE_STRIKE_OP,
            DISTINCT_POWERS_DOUBLE_STRIKE_FIELD: spec,
            "controller": "$controller",
        }
    ]
    mechanics = [
        MECHANIC,
        DISTINCT_POWERS_DOUBLE_STRIKE_MECHANIC,
        "cr-603-handling-triggered-abilities",
        "cr-611-continuous-effects",
        "double-strike",
    ]
    return (DISTINCT_POWERS_DOUBLE_STRIKE_TEMPLATE, effects, None, mechanics)


def compile_etb_or_attack_draw_exile_foretell(
    printed_text: str,
    *,
    source_is_permanent: bool = True,
) -> tuple[str, list[dict[str, Any]], None, list[str]] | None:
    """Compile the draw-then-exile-foretell ETB-or-attack trigger."""
    if not source_is_permanent:
        return None
    match = _extract_matching_line(printed_text, _DRAW_EXILE_FORETELL_RE)
    if match is None:
        return None
    reduction = int(match.group("reduction"))
    spec = {
        "schema_version": SCHEMA_VERSION,
        "draw_count": 1,
        "generic_reduction": reduction,
    }
    effects = [
        {
            "op": DRAW_EXILE_FORETELL_OP,
            DRAW_EXILE_FORETELL_FIELD: spec,
            "controller": "$controller",
        }
    ]
    mechanics = [
        MECHANIC,
        DRAW_EXILE_FORETELL_MECHANIC,
        "cr-603-handling-triggered-abilities",
        "foretell",
    ]
    return (DRAW_EXILE_FORETELL_TEMPLATE, effects, None, mechanics)


def etb_or_attack_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None = None,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Mapping[str, Any] | None = None,
) -> tuple[str, ...]:
    """Return trusted capability dependencies for closed ETB-or-attack effects."""
    del mechanic_ids
    if target_schema is not None or cost_schema is not None:
        return ()
    if len(effects) != 1 or not isinstance(effects[0], Mapping):
        return ()
    effect = effects[0]
    op = effect.get("op")
    if op == DISTINCT_POWERS_DOUBLE_STRIKE_OP:
        try:
            _validate_distinct_powers_spec(effect.get(DISTINCT_POWERS_DOUBLE_STRIKE_FIELD))
        except ValueError:
            return ()
        return DISTINCT_POWERS_DOUBLE_STRIKE_DEPENDENCIES
    if op == DRAW_EXILE_FORETELL_OP:
        try:
            _validate_draw_exile_foretell_spec(effect.get(DRAW_EXILE_FORETELL_FIELD))
        except ValueError:
            return ()
        return DRAW_EXILE_FORETELL_DEPENDENCIES
    return ()


def etb_or_attack_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Fail-closed runtime dependency gate for ETB-or-attack trigger programs."""
    has_ds = contains_nested_key((program.effects,), DISTINCT_POWERS_DOUBLE_STRIKE_FIELD)
    has_ft = contains_nested_key((program.effects,), DRAW_EXILE_FORETELL_FIELD)
    if not has_ds and not has_ft:
        return ()
    if (
        (program.event, program.active_zone) != (EVENT, ACTIVE_ZONE)
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
    ):
        raise ValueError("ETB-or-attack trigger must be an untargeted battlefield trigger")
    deps = etb_or_attack_node_capabilities(
        effects=program.effects,
        target_schema=program.target_schema,
        mechanic_ids=program.coverage,
        cost_schema=program.cost_schema,
    )
    if not deps:
        raise ValueError("ETB-or-attack trigger has an invalid payload or missing mechanics")
    return deps


def _resolve_controller(
    effect: Mapping[str, Any],
    actor: str,
    *,
    expected_controller: str | None = None,
) -> str:
    if expected_controller is not None and actor != expected_controller:
        raise GameRuleError("Only the trigger's controller may resolve this choice")
    raw = effect.get("controller")
    controller = actor if not raw or raw == "$controller" else str(raw)
    if controller != actor:
        raise GameRuleError("Only the trigger's controller may resolve this choice")
    return controller


def live_battlefield_creatures_with_powers(host: Any) -> list[dict[str, Any]]:
    """Return all unphased battlefield creatures with their live effective power."""
    from ..creature_power_damage import _creature_power

    out: list[dict[str, Any]] = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out:
            continue
        power = _creature_power(host, card)
        if power is None:
            continue
        out.append(
            {
                "object_id": card.object_id,
                "ref": card.ref,
                "controller": card.controller,
                "power": power,
            }
        )
    out.sort(key=lambda entry: entry["ref"])
    return out


def validate_distinct_power_creature_choices(
    power_by_ref: Mapping[str, int],
    chosen_refs: Sequence[str],
) -> tuple[str, ...]:
    """Validate that chosen refs are distinct legal creatures with distinct powers."""
    if isinstance(chosen_refs, (str, bytes)):
        raise GameRuleError("Creature choices must be a sequence of refs")
    seen_refs: set[str] = set()
    seen_powers: dict[int, str] = {}
    validated: list[str] = []
    for ref in chosen_refs:
        if not isinstance(ref, str) or not ref:
            raise GameRuleError(f"Malformed creature choice ref: {ref!r}")
        if ref not in power_by_ref:
            raise GameRuleError(f"Illegal creature choice (not a battlefield creature): {ref!r}")
        if ref in seen_refs:
            raise GameRuleError(f"Duplicate creature choice: {ref!r}")
        seen_refs.add(ref)
        power = int(power_by_ref[ref])
        if power in seen_powers:
            raise GameRuleError(
                f"Chosen creatures must have different powers: {seen_powers[power]!r} and "
                f"{ref!r} both have power {power}"
            )
        seen_powers[power] = ref
        validated.append(ref)
    return tuple(validated)


def apply_etb_or_attack_distinct_powers_double_strike(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    chosen_refs: Sequence[str] = (),
    reason: str = "etb-or-attack-distinct-powers-double-strike",
) -> dict[str, Any]:
    """Grant double strike until end of turn to any number of creatures with distinct powers."""
    from ..effect_runtime.temporary_characteristic_effects import (
        _apply_grant_keyword_until_end_of_turn,
    )

    spec = effect.get(DISTINCT_POWERS_DOUBLE_STRIKE_FIELD)
    try:
        _validate_distinct_powers_spec(spec)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    controller = _resolve_controller(effect, actor)

    creatures = live_battlefield_creatures_with_powers(host)
    power_by_ref = {entry["ref"]: entry["power"] for entry in creatures}
    validated_refs = validate_distinct_power_creature_choices(power_by_ref, chosen_refs)

    rollback_state = copy.deepcopy(host.state)
    try:
        granted: list[str] = []
        for ref in validated_refs:
            _apply_grant_keyword_until_end_of_turn(
                host,
                {"op": "grant_keyword_until_end_of_turn", "card": ref, "keyword": "Double Strike"},
                actor=controller,
                operation="grant_keyword_until_end_of_turn",
                reason=reason,
            )
            granted.append(ref)
    except Exception:
        host.state = rollback_state
        raise
    return {
        "granted_refs": granted,
        "powers": {ref: power_by_ref[ref] for ref in granted},
    }


def reduce_ordinary_mana_cost(
    mana_cost: str | None,
    generic_reduction: int = 2,
) -> tuple[str, dict[str, int]] | None:
    """Reduce only generic mana in an ordinary mana cost string (CR 702.143d).

    Returns ``None`` for cards with no mana cost (e.g. lands).
    Raises ``GameRuleError`` if the mana cost contains non-ordinary symbols
    (such as ``{X}``, hybrid, or Phyrexian symbols) rather than silently
    dropping them.
    """
    if type(generic_reduction) is not int or generic_reduction < 0:
        raise GameRuleError("Generic mana reduction must be a nonnegative integer")
    if mana_cost is None or not str(mana_cost).strip():
        return None
    raw = str(mana_cost).strip()
    pos = 0
    counts: dict[str, int] = {"GENERIC": 0, **{sym: 0 for sym in _MANA_SYMBOL_ORDER}}
    for match in _ORDINARY_MANA_SYMBOL_RE.finditer(raw):
        if match.start() != pos:
            raise GameRuleError(f"Unsupported non-ordinary mana cost for foretell reduction: {raw!r}")
        token = match.group(1)
        if token.isdigit():
            counts["GENERIC"] += int(token)
        else:
            counts[token] += 1
        pos = match.end()
    if pos != len(raw):
        raise GameRuleError(f"Unsupported non-ordinary mana cost for foretell reduction: {raw!r}")

    counts["GENERIC"] = max(0, counts["GENERIC"] - generic_reduction)
    parts: list[str] = []
    if counts["GENERIC"] > 0:
        parts.append(f"{{{counts['GENERIC']}}}")
    for sym in _MANA_SYMBOL_ORDER:
        parts.extend(f"{{{sym}}}" for _ in range(counts[sym]))
    cost_text = "".join(parts) if parts else "{0}"
    return (cost_text, counts)


def build_reduced_foretell_spec(
    mana_cost: str | None,
    *,
    generic_reduction: int = 2,
) -> FixedCastLifecycleSpec | None:
    """Build a validated ``FixedCastLifecycleSpec`` for a reduced foretell cost."""
    reduced = reduce_ordinary_mana_cost(mana_cost, generic_reduction=generic_reduction)
    if reduced is None:
        return None
    cost_text, counts = reduced
    return FixedCastLifecycleSpec(
        ability_id="ab1",
        line_index=0,
        oracle_line=f"Foretell {cost_text}",
        kind=FixedCastLifecycleKind.FORETELL,
        cost_text=cost_text,
        mana_cost=FrozenMap(counts),
        schema_version=3,
    )


def _card_printed_mana_cost(host: Any, card: Any) -> str | None:
    try:
        record = host.card_db.by_oracle_id(card.oracle_id)
    except (AttributeError, KeyError):
        record = None
    if record is not None:
        return record.mana_cost or None
    data = host._effective_card_data(card)
    raw = data.get("mana_cost")
    return str(raw) if raw else None


def apply_etb_or_attack_draw_exile_foretell(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    exile_ref: str | None = None,
    skip_draw: bool = False,
    reason: str = "etb-or-attack-draw-exile-foretell",
) -> dict[str, Any]:
    """Draw a card, then exile a card from hand face down as foretold with reduced cost."""
    from ..zone_object_state import mark_foretold_by_effect
    from ..zone_transitions import ZoneTransitionOwner

    spec = effect.get(DRAW_EXILE_FORETELL_FIELD)
    try:
        _validate_draw_exile_foretell_spec(spec)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    controller = _resolve_controller(effect, actor)
    reduction = int(spec["generic_reduction"])

    rollback_state = copy.deepcopy(host.state)
    try:
        player = host.state.players.get(controller)
        if player is None:
            raise GameRuleError(f"Unknown controller seat: {controller!r}")
        hand_before = len(player.zones.get("hand", ()))
        if not skip_draw:
            host.apply_effect(
                {"op": "draw", "player": controller, "count": 1, "reason": reason},
                actor=controller,
            )
        hand_ids = list(player.zones.get("hand", ()))
        drew = bool(skip_draw) or len(hand_ids) > hand_before
        if not hand_ids:
            return {"drew": drew, "exiled_ref": None, "foretell_cost": None}

        if not isinstance(exile_ref, str) or not exile_ref:
            raise GameRuleError("Must choose a card from your hand to exile face down")
        chosen_card = next(
            (
                host.state.cards[oid]
                for oid in hand_ids
                if oid in host.state.cards and host.state.cards[oid].ref == exile_ref
            ),
            None,
        )
        if chosen_card is None or chosen_card.zone != "hand" or chosen_card.owner != controller:
            raise GameRuleError(f"Card {exile_ref!r} is not in {controller}'s hand")

        mana_cost = _card_printed_mana_cost(host, chosen_card)
        foretell_spec = build_reduced_foretell_spec(mana_cost, generic_reduction=reduction)

        transitions = ZoneTransitionOwner(host)
        transitions.move_card(
            chosen_card.object_id,
            "exile",
            controller=controller,
            reason=reason,
            log=False,
            semantic_events=True,
        )
        moved = host.state.cards.get(chosen_card.object_id)
        if moved is None or moved.zone != "exile":
            return {"drew": drew, "exiled_ref": None, "foretell_cost": None}

        if moved.object_kind == "card":
            # CR 702.143d: owner-private face-down foretold designation.
            # Do NOT emit card.foretell (the player did not take the foretell special action).
            mark_foretold_by_effect(
                moved,
                turn_sequence=host.state.turn_sequence,
                viewers=[moved.owner],
                spec=foretell_spec,
            )
            if current_foretell(moved) is None:
                raise GameRuleError("Failed to establish foretold designation on exiled card")
        return {
            "drew": drew,
            "exiled_ref": moved.ref,
            "foretell_cost": foretell_spec.cost_text if foretell_spec is not None else None,
        }
    except Exception:
        host.state = rollback_state
        raise


__all__ = [
    "ACTIVE_ZONE",
    "COMMON_DEPENDENCIES",
    "DEPENDENCIES",
    "DISTINCT_POWERS_DOUBLE_STRIKE_DEPENDENCIES",
    "DISTINCT_POWERS_DOUBLE_STRIKE_FIELD",
    "DISTINCT_POWERS_DOUBLE_STRIKE_MECHANIC",
    "DISTINCT_POWERS_DOUBLE_STRIKE_OP",
    "DISTINCT_POWERS_DOUBLE_STRIKE_TEMPLATE",
    "DRAW_EXILE_FORETELL_DEPENDENCIES",
    "DRAW_EXILE_FORETELL_FIELD",
    "DRAW_EXILE_FORETELL_MECHANIC",
    "DRAW_EXILE_FORETELL_OP",
    "DRAW_EXILE_FORETELL_TEMPLATE",
    "EVENT",
    "EVENT_SUBSCRIPTIONS",
    "MECHANIC",
    "SCHEMA_VERSION",
    "apply_etb_or_attack_distinct_powers_double_strike",
    "apply_etb_or_attack_draw_exile_foretell",
    "build_reduced_foretell_spec",
    "compile_etb_or_attack_distinct_powers_double_strike",
    "compile_etb_or_attack_draw_exile_foretell",
    "etb_or_attack_node_capabilities",
    "etb_or_attack_runtime_dependencies",
    "live_battlefield_creatures_with_powers",
    "reduce_ordinary_mana_cost",
    "validate_distinct_power_creature_choices",
]
