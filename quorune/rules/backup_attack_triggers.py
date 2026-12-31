"""Neutral runtime and capability owners for self-attack triggers paired with Backup N.

Covers three closed self-attack trigger shapes (CR 107.1b, 202.3, 400.7, 401.4,
508.1, 508.4, 603.7, 608.2h, 700.9, 701.13, 702.165, 707.2):

1. Reanimate target nonland permanent card with mana value X or less from your
   graveyard to the battlefield, where X is this creature's power.
2. For each attacking modified creature you control, create a tapped and
   attacking token that's a copy of that creature. Exile those tokens at end
   of combat.
3. Look at the top X cards of your library, where X is this creature's power.
   You may put a permanent card with mana value X or less from among them onto
   the battlefield. Put the rest on the bottom of your library in a random order.

All three emit closed effect shapes free of unbound ``$x`` references so
``backup_nodes.py`` / ``attached_granted_ability_plan`` can grant them directly
via Backup N without additional adapter layers.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
from random import Random
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..created_token_cleanup_model import (
    TOKEN_CLEANUP_CAPABILITY,
    CreatedTokenCleanupSpec,
)
from ..effect_contracts import REANIMATE_OPERATION
from ..relative_power_target import (
    MANA_VALUE_LE_POWER,
    MANA_VALUE_POWER_CAPABILITY,
    RelativePowerSourceSnapshot,
    current_effective_creature_power,
)
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key


EVENT = "creature.attacks"
ACTIVE_ZONE = "battlefield"
VARIANT = "source_attacks"
SOURCE_ATTACK_CONDITION: dict[str, str] = {
    "field": "card",
    "op": "eq",
    "value": "$source.ref",
}

NONLAND_PERMANENT_TYPES: tuple[str, ...] = (
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "planeswalker",
)
PERMANENT_TYPES: tuple[str, ...] = (
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
)

# ---------------------------------------------------------------------------
# Owner 1: Attack reanimate nonland permanent (MV <= source power)
# ---------------------------------------------------------------------------

REANIMATE_TEMPLATE = "attack-reanimate-nonland-mv-le-power-v1"
REANIMATE_MECHANIC = "attack-reanimate-nonland-mv-le-power"
REANIMATE_CORE_MECHANICS: tuple[str, ...] = (
    "cr-115-targets",
    "cr-603-handling-triggered-abilities",
    "fixed-target-reanimation",
    "source-power-target-reanimation",
    REANIMATE_MECHANIC,
)
REANIMATE_DEPENDENCIES: tuple[str, ...] = (
    "zone.reanimate.fixed_target",
    MANA_VALUE_POWER_CAPABILITY,
    "target.revalidate_resolution",
)

# ---------------------------------------------------------------------------
# Owner 2: Attack copy attacking modified creatures (exile at end of combat)
# ---------------------------------------------------------------------------

COPY_MODIFIED_TEMPLATE = "attack-copy-attacking-modified-creatures-v1"
COPY_MODIFIED_OPERATION = "attack_copy_attacking_modified_creatures"
COPY_MODIFIED_FIELD = "attack_copy_modified_version"
COPY_MODIFIED_VERSION = 1
COPY_MODIFIED_MECHANIC = "attack-copy-attacking-modified-creatures"
COPY_MODIFIED_CORE_MECHANICS: tuple[str, ...] = (
    "cr-508-1",
    "cr-508-4",
    "cr-603-7",
    "cr-700-9",
    "cr-707-2",
    COPY_MODIFIED_MECHANIC,
)
COPY_MODIFIED_DEPENDENCIES: tuple[str, ...] = (
    "token.creation.fixed_copy",
    TOKEN_CLEANUP_CAPABILITY,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

# ---------------------------------------------------------------------------
# Owner 3: Attack look top X (power), put permanent (MV <= X), rest bottom random
# ---------------------------------------------------------------------------

LOOK_TOP_POWER_TEMPLATE = "attack-look-top-power-permanent-mv-le-power-v1"
LOOK_TOP_POWER_OPERATION = "attack_look_top_power_permanent"
LOOK_TOP_POWER_FIELD = "attack_look_top_power_version"
LOOK_TOP_POWER_VERSION = 1
LOOK_TOP_POWER_MECHANIC = "attack-look-top-power-permanent"
LOOK_TOP_POWER_CORE_MECHANICS: tuple[str, ...] = (
    "cr-107-numbers-and-symbols",
    "cr-202-3-mana-value",
    "cr-401-4-bottom-random-order",
    "cr-701-13-look-at-top",
    LOOK_TOP_POWER_MECHANIC,
)
LOOK_TOP_POWER_DEPENDENCIES: tuple[str, ...] = (
    "library.select.variable_controller",
    "library.select.fixed_controller",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

_DISALLOWED_COVERAGE = frozenset(
    {"one_or_more_event_batch", "intervening_condition"}
)
_COPY_EFFECT_KEYS = frozenset(
    {"op", COPY_MODIFIED_FIELD, "controller", "tapped", "attacking", "cleanup"}
)
_LOOK_EFFECT_KEYS = frozenset(
    {
        "op",
        LOOK_TOP_POWER_FIELD,
        "player",
        "public_reveal",
        "destination",
        "remainder_destination",
        "remainder_order",
        "optional",
    }
)
_REANIMATE_SCHEMA_KEYS = frozenset(
    {
        "zones",
        "categories",
        "owner_relation",
        "types_any",
        "types_none",
        "predicate",
        "count",
    }
)


# ---------------------------------------------------------------------------
# Result records
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AttackReanimateNonlandResult:
    """Committed outcome of resolving one source-power nonland reanimation trigger."""

    returned: bool
    card_ref: str | None
    object_id: str | None
    controller: str | None
    source_power: int
    used_lki: bool
    mana_value: int | None
    fizzled_reason: str | None = None


@dataclass(frozen=True, slots=True)
class AttackCopyModifiedResult:
    """Committed outcome of creating tapped and attacking copies of modified attackers."""

    modified_attackers: tuple[str, ...]
    created_refs: tuple[str, ...]
    delayed_trigger_id: str | None
    skipped_reason: str | None = None


@dataclass(frozen=True, slots=True)
class AttackLookTopPowerResult:
    """Committed outcome of looking at the top X cards (X = power)."""

    look_count: int
    max_mana_value: int
    used_lki: bool
    looked_count: int
    put_onto_battlefield: str | None
    bottomed_count: int
    order_digest: str | None
    declined: bool
    skipped_reason: str | None = None


# ---------------------------------------------------------------------------
# Shared neutral helpers
# ---------------------------------------------------------------------------


def effective_power_bound(power: int) -> int:
    """Clamp negative effective power to 0 for non-negative X bounds (CR 107.1b)."""
    if type(power) is not int:
        raise ValueError("Source creature power must be an exact integer")
    return power if power > 0 else 0


def _log_event(
    host: Any,
    player: str,
    code: str,
    message: str,
    details: Mapping[str, Any],
    *,
    changed_objects: Sequence[str] = (),
    changed_players: Sequence[str] = (),
) -> None:
    logger = getattr(host, "_log", None)
    if callable(logger):
        logger(
            player,
            code,
            message,
            dict(details),
            importance=1,
            changed_objects=list(changed_objects),
            changed_players=list(changed_players),
        )


def _card_db_record(host: Any, card: Any) -> Any | None:
    db = getattr(host, "card_db", None) or getattr(host, "db", None)
    if db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id:
        for method_name in ("by_oracle_id", "lookup_by_oracle_id"):
            fn = getattr(db, method_name, None)
            if callable(fn):
                try:
                    rec = fn(oracle_id)
                except (KeyError, ValueError):
                    rec = None
                if rec is not None:
                    return rec
    printed_name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if printed_name:
        fn = getattr(db, "lookup", None)
        if callable(fn):
            try:
                return fn(printed_name)
            except (KeyError, ValueError):
                return None
    return None


def card_effective_types(host: Any, card: Any) -> set[str]:
    """Return casefolded card types using effective characteristics when live."""
    type_line = ""
    eff_fn = getattr(host, "_effective_card_data", None)
    if callable(eff_fn):
        try:
            data = eff_fn(card)
            if isinstance(data, Mapping):
                type_line = str(data.get("type_line") or "")
        except (AttributeError, KeyError, TypeError, ValueError):
            type_line = ""
    if not type_line:
        chars = getattr(card, "characteristics", None)
        if isinstance(chars, Mapping):
            type_line = str(chars.get("type_line") or "")
    if not type_line:
        rec = _card_db_record(host, card)
        if rec is not None:
            type_line = str(getattr(rec, "type_line", "") or "")
    if not type_line:
        return set()
    type_parts_fn = getattr(host, "_type_parts", None)
    if callable(type_parts_fn):
        parts = type_parts_fn(type_line)
        return {str(t).casefold() for t in parts[0]}
    head = type_line.split("\u2014", 1)[0].split("—", 1)[0].split("-", 1)[0]
    return {tok.casefold() for tok in head.split() if tok.strip()}


def _coerce_nonneg_int(raw: Any) -> int | None:
    if raw is None or type(raw) is bool:
        return None
    if type(raw) is int:
        return raw if raw >= 0 else 0
    if isinstance(raw, float):
        return max(0, int(raw))
    if isinstance(raw, str) and raw.strip().isdigit():
        return int(raw.strip())
    return None


def card_mana_value(host: Any, card: Any) -> int:
    """Return non-negative integer mana value for ``card`` (CR 202.3)."""
    if card is None:
        raise ValueError("Cannot compute mana value of None")
    eff_fn = getattr(host, "_effective_card_data", None)
    if callable(eff_fn):
        try:
            data = eff_fn(card)
        except (AttributeError, KeyError, TypeError, ValueError):
            data = None
        if isinstance(data, Mapping):
            for key in ("mana_value", "cmc"):
                val = _coerce_nonneg_int(data.get(key))
                if val is not None:
                    return val
            cost = data.get("mana_cost")
            if isinstance(cost, str) and cost.strip():
                return _mana_value_from_cost_str(cost)
    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        for key in ("mana_value", "cmc"):
            val = _coerce_nonneg_int(chars.get(key))
            if val is not None:
                return val
        cost = chars.get("mana_cost")
        if isinstance(cost, str) and cost.strip():
            return _mana_value_from_cost_str(cost)
    rec = _card_db_record(host, card)
    if rec is not None:
        for attr in ("mana_value", "cmc"):
            val = _coerce_nonneg_int(getattr(rec, attr, None))
            if val is not None:
                return val
        cost = getattr(rec, "mana_cost", None)
        if isinstance(cost, str) and cost.strip():
            return _mana_value_from_cost_str(cost)
    return 0


def _mana_value_from_cost_str(cost: str) -> int:
    from .p2_common import VARIABLE_MANA_SYMBOLS, mana_value_from_cost

    return max(
        0,
        int(
            mana_value_from_cost(
                cost,
                variable_symbols=VARIABLE_MANA_SYMBOLS,
                hybrid_mode="first_numeric",
            )
        ),
    )


def _is_nonland_permanent_card(host: Any, card: Any) -> bool:
    types = card_effective_types(host, card)
    return bool(types.intersection(NONLAND_PERMANENT_TYPES)) and "land" not in types


def _is_permanent_card(host: Any, card: Any) -> bool:
    types = card_effective_types(host, card)
    return bool(types.intersection(PERMANENT_TYPES))


def capture_source_power_snapshot(host: Any, source_card: Any) -> dict[str, Any]:
    """Pin the attacking source's current effective power as an LKI snapshot (CR 608.2h)."""
    if (
        source_card is None
        or getattr(source_card, "zone", None) != "battlefield"
        or getattr(source_card, "phased_out", False)
    ):
        raise ValueError("Source power snapshot requires a live battlefield creature")
    raw_power = current_effective_creature_power(host, source_card)
    if raw_power is None:
        raise ValueError("Source power snapshot requires a creature source")
    snapshot = RelativePowerSourceSnapshot(
        source_card.object_id,
        source_card.logical_object_id,
        source_card.ref,
        raw_power,
    )
    return snapshot.to_dict()


def resolve_source_power(
    host: Any,
    *,
    source_card: Any | None = None,
    source_snapshot: Mapping[str, Any] | None = None,
) -> tuple[int, bool]:
    """Resolve effective source power clamped to >= 0, preferring live Layer 7 state.

    Returns ``(clamped_power, used_lki)``. If ``source_card`` is live on the
    battlefield and matches ``source_snapshot``'s incarnation (when given),
    re-evaluates current effective power (including Layer 7 buffs/debuffs).
    Otherwise falls back to ``source_snapshot.last_known_power`` (CR 608.2h).
    """
    snapshot_obj: RelativePowerSourceSnapshot | None = None
    if source_snapshot is not None:
        snapshot_obj = RelativePowerSourceSnapshot.from_dict(thaw_value(source_snapshot))

    live_card = source_card
    if live_card is None and snapshot_obj is not None:
        live_card = host.state.cards.get(snapshot_obj.object_id)

    if (
        live_card is not None
        and getattr(live_card, "zone", None) == "battlefield"
        and not getattr(live_card, "phased_out", False)
        and (
            snapshot_obj is None
            or (
                live_card.object_id == snapshot_obj.object_id
                and live_card.logical_object_id == snapshot_obj.logical_object_id
            )
        )
    ):
        current_power = current_effective_creature_power(host, live_card)
        if current_power is not None:
            return effective_power_bound(current_power), False

    if snapshot_obj is not None and snapshot_obj.last_known_power is not None:
        return effective_power_bound(snapshot_obj.last_known_power), True

    raise ValueError(
        "Source creature is no longer on the battlefield and no LKI power snapshot was provided"
    )


def _find_card_by_ref(state: Any, ref: str) -> Any | None:
    if type(ref) is not str or not ref:
        return None
    for card in state.cards.values():
        if getattr(card, "ref", None) == ref:
            return card
    return None


def _player_library_list(player: Any) -> tuple[list[str], bool]:
    zones = getattr(player, "zones", None)
    if isinstance(zones, dict) and "library" in zones:
        return list(zones["library"]), True
    return list(getattr(player, "library", ())), False


def _set_player_library_list(player: Any, values: list[str], use_zones: bool) -> None:
    if use_zones:
        player.zones["library"] = values
    else:
        player.library = values


def _check_base_attack_program(program: Any) -> bool:
    coverage = set(getattr(program, "coverage", ()))
    is_granted = ":granted" in str(getattr(program, "ability_id", ""))
    return (
        getattr(program, "event", None) == EVENT
        and getattr(program, "active_zone", None) == ACTIVE_ZONE
        and FrozenMap(thaw_value(getattr(program, "event_condition", None)) or {})
        == FrozenMap(SOURCE_ATTACK_CONDITION)
        and getattr(program, "cost_schema", None) is None
        and not getattr(program, "handlers", ())
        and getattr(program, "trigger_limit", None) is None
        and getattr(program, "destination", None) is None
        and (CURRENT_ABILITY_FRAGMENT_COVERAGE in coverage or is_granted)
        and not _DISALLOWED_COVERAGE.intersection(coverage)
    )


# ---------------------------------------------------------------------------
# Owner 1: Attack reanimate nonland permanent (MV <= source power)
# ---------------------------------------------------------------------------


def attack_reanimate_nonland_effect() -> dict[str, Any]:
    """Build the closed effect dict for returning target nonland permanent from graveyard."""
    return {
        "op": REANIMATE_OPERATION,
        "card": "$target.0",
        "controller": "$controller",
        "tapped": False,
    }


def attack_reanimate_nonland_target_schema() -> dict[str, Any]:
    """Build the exact target schema for nonland permanent card with MV <= source power."""
    return {
        "zones": ["graveyard"],
        "categories": ["card"],
        "owner_relation": "you",
        "types_any": list(NONLAND_PERMANENT_TYPES),
        "types_none": ["land"],
        "predicate": MANA_VALUE_LE_POWER,
        "count": 1,
    }


def _matches_reanimate_effect(effect: Any) -> bool:
    if not isinstance(effect, Mapping):
        return False
    raw = thaw_value(effect)
    expected = attack_reanimate_nonland_effect()
    return (
        isinstance(raw, Mapping)
        and set(raw) == set(expected)
        and type(raw.get("tapped")) is bool
        and raw == expected
    )


def _matches_reanimate_schema(schema: Any) -> bool:
    if not isinstance(schema, Mapping):
        return False
    raw = thaw_value(schema)
    expected = attack_reanimate_nonland_target_schema()
    return (
        isinstance(raw, Mapping)
        and set(raw) == _REANIMATE_SCHEMA_KEYS
        and type(raw.get("count")) is int
        and raw == expected
    )


def attack_reanimate_nonland_node_capabilities(
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return reused trusted capabilities iff effect/schema/mechanics match exactly."""
    mechanics = {str(m).casefold() for m in mechanic_ids}
    if (
        not set(REANIMATE_CORE_MECHANICS).issubset(mechanics)
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not _matches_reanimate_effect(effects[0])
        or not _matches_reanimate_schema(target_schema)
    ):
        return ()
    return REANIMATE_DEPENDENCIES


def attack_reanimate_nonland_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return runtime capabilities for a matching attack-reanimate program."""
    provenance = getattr(program, "provenance", None) or {}
    template_id = provenance.get("template_id")
    schema = getattr(program, "target_schema", None)
    effects = getattr(program, "effects", ()) or ()
    matches_shape = (
        len(effects) == 1
        and _matches_reanimate_effect(effects[0])
        and _matches_reanimate_schema(schema)
    )
    if template_id != REANIMATE_TEMPLATE and not matches_shape:
        return ()
    if not _check_base_attack_program(program) or not matches_shape:
        raise ValueError(
            "Attack nonland reanimation requires the exact self-attack trigger "
            "and graveyard nonland permanent MV <= source power target"
        )
    return REANIMATE_DEPENDENCIES


def eligible_attack_reanimate_nonland_targets(
    host: Any,
    *,
    actor: str,
    source_power: int,
) -> tuple[Any, ...]:
    """Return nonland permanent cards in ``actor``'s graveyard with MV <= clamped power."""
    bound = effective_power_bound(source_power)
    matches: list[Any] = []
    for card in host.state.cards.values():
        if getattr(card, "zone", None) != "graveyard":
            continue
        if getattr(card, "owner", None) != actor:
            continue
        if not _is_nonland_permanent_card(host, card):
            continue
        if card_mana_value(host, card) <= bound:
            matches.append(card)
    matches.sort(key=lambda c: (c.ref, c.object_id))
    return tuple(matches)


def resolve_attack_reanimate_nonland(
    host: Any,
    *,
    actor: str,
    target_ref: str,
    source_card: Any | None = None,
    source_snapshot: Mapping[str, Any] | None = None,
    reason: str = "attack_reanimate_nonland_mv_le_power",
    stack_item: Any | None = None,
) -> AttackReanimateNonlandResult:
    """Resolve one source-power nonland permanent reanimation trigger.

    Guarantees:
    - Wrong actor / inactive seat fails closed with ``GameRuleError`` BEFORE mutation.
    - Re-evaluates source power on resolution if the same incarnation is live
      (Layer 7 buffs/debuffs apply); falls back to pinned LKI snapshot if departed.
    - Negative effective power is clamped to 0 (CR 107.1b).
    - Missing, moved, opponent-owned, land, non-permanent, or over-MV targets
      fizzle cleanly with zero state mutation.
    """
    from ..errors import GameRuleError

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Attack nonland reanimation requires an active player")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")

    try:
        bound_power, used_lki = resolve_source_power(
            host,
            source_card=source_card,
            source_snapshot=source_snapshot,
        )
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc

    target = _find_card_by_ref(host.state, target_ref)
    if target is None:
        return AttackReanimateNonlandResult(
            returned=False,
            card_ref=None,
            object_id=None,
            controller=None,
            source_power=bound_power,
            used_lki=used_lki,
            mana_value=None,
            fizzled_reason="missing_target",
        )
    if getattr(target, "zone", None) != "graveyard":
        return AttackReanimateNonlandResult(
            returned=False,
            card_ref=target.ref,
            object_id=target.object_id,
            controller=None,
            source_power=bound_power,
            used_lki=used_lki,
            mana_value=None,
            fizzled_reason="not_in_graveyard",
        )
    if getattr(target, "owner", None) != actor:
        return AttackReanimateNonlandResult(
            returned=False,
            card_ref=target.ref,
            object_id=target.object_id,
            controller=None,
            source_power=bound_power,
            used_lki=used_lki,
            mana_value=None,
            fizzled_reason="not_your_graveyard",
        )
    if not _is_nonland_permanent_card(host, target):
        types = card_effective_types(host, target)
        fizzle = "target_is_land" if "land" in types else "target_not_permanent_card"
        return AttackReanimateNonlandResult(
            returned=False,
            card_ref=target.ref,
            object_id=target.object_id,
            controller=None,
            source_power=bound_power,
            used_lki=used_lki,
            mana_value=None,
            fizzled_reason=fizzle,
        )
    mv = card_mana_value(host, target)
    if mv > bound_power:
        return AttackReanimateNonlandResult(
            returned=False,
            card_ref=target.ref,
            object_id=target.object_id,
            controller=None,
            source_power=bound_power,
            used_lki=used_lki,
            mana_value=mv,
            fizzled_reason="mana_value_exceeds_power",
        )

    host.move_card(target.object_id, "battlefield", controller=actor, reason=reason)
    _log_event(
        host,
        actor,
        "effect.reanimate",
        f"{actor} returned {target.ref} (MV {mv} <= power {bound_power}) from graveyard to the battlefield.",
        {
            "card": target.ref,
            "controller": actor,
            "from": "graveyard",
            "destination": "battlefield",
            "mana_value": mv,
            "source_power": bound_power,
            "used_lki": used_lki,
            "reason": reason,
        },
        changed_objects=[target.object_id],
        changed_players=[actor],
    )
    return AttackReanimateNonlandResult(
        returned=True,
        card_ref=target.ref,
        object_id=target.object_id,
        controller=actor,
        source_power=bound_power,
        used_lki=used_lki,
        mana_value=mv,
    )


# ---------------------------------------------------------------------------
# Owner 2: Attack copy attacking modified creatures (exile at end of combat)
# ---------------------------------------------------------------------------


def attack_copy_modified_effect() -> dict[str, Any]:
    """Build the closed effect dict for copying each attacking modified creature."""
    return {
        "op": COPY_MODIFIED_OPERATION,
        COPY_MODIFIED_FIELD: COPY_MODIFIED_VERSION,
        "controller": "$controller",
        "tapped": True,
        "attacking": True,
        "cleanup": CreatedTokenCleanupSpec("exile", "end_of_combat").to_dict(),
    }


def parse_attack_copy_modified_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> dict[str, Any]:
    """Validate and decode one closed attack-copy-modified effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Attack-copy-modified effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _COPY_EFFECT_KEYS
        or raw.get("op") != COPY_MODIFIED_OPERATION
        or type(raw.get(COPY_MODIFIED_FIELD)) is not int
        or raw.get(COPY_MODIFIED_FIELD) != COPY_MODIFIED_VERSION
        or raw.get("tapped") is not True
        or raw.get("attacking") is not True
        or type(raw.get("controller")) is not str
        or not raw["controller"].strip()
    ):
        raise ValueError("Attack-copy-modified effect has invalid shape or version")
    cleanup = CreatedTokenCleanupSpec.from_dict(raw["cleanup"])
    if cleanup.action != "exile" or cleanup.timing != "end_of_combat":
        raise ValueError("Attack-copy-modified cleanup must exile tokens at end of combat")
    if expected_controller is not None and raw["controller"] != expected_controller:
        raise ValueError("Attack-copy-modified controller does not match expected controller")
    return dict(raw)


def attack_copy_modified_node_capabilities(
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return reused trusted capabilities iff effect/schema/mechanics match exactly."""
    mechanics = {str(m).casefold() for m in mechanic_ids}
    if (
        not set(COPY_MODIFIED_CORE_MECHANICS).issubset(mechanics)
        or target_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
    ):
        return ()
    try:
        parse_attack_copy_modified_effect(effects[0], expected_controller="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    return COPY_MODIFIED_DEPENDENCIES


def attack_copy_modified_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return runtime capabilities for a matching copy-modified program."""
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    provenance = getattr(program, "provenance", None) or {}
    if (
        provenance.get("template_id") != COPY_MODIFIED_TEMPLATE
        and not contains_nested_key((effects, handlers), COPY_MODIFIED_FIELD)
    ):
        return ()
    if (
        not _check_base_attack_program(program)
        or getattr(program, "target_schema", None) is not None
        or len(effects) != 1
    ):
        raise ValueError(
            "Attack copy-modified requires an untargeted self-attack trigger"
        )
    parse_attack_copy_modified_effect(effects[0], expected_controller="$controller")
    return COPY_MODIFIED_DEPENDENCIES


def is_modified_creature_on_battlefield(
    host: Any,
    card: Any,
    *,
    controller: str | None = None,
) -> bool:
    """Return True iff ``card`` is a modified creature under CR 700.9.

    A creature is modified if it:
    1. has one or more counters on it (positive count, any counter kind), OR
    2. is equipped (has an Equipment attached to it, regardless of controller), OR
    3. is enchanted by an Aura controlled by its controller.
    """
    if (
        card is None
        or getattr(card, "zone", None) != "battlefield"
        or getattr(card, "phased_out", False)
    ):
        return False
    if "creature" not in card_effective_types(host, card):
        return False
    if controller is not None and getattr(card, "controller", None) != controller:
        return False

    attach_state_fn = getattr(host, "_attachment_public_state", None)
    if callable(attach_state_fn):
        _, _, modified = attach_state_fn(card)
        return bool(modified)

    counters = getattr(card, "counters", None) or {}
    if isinstance(counters, Mapping) and any(
        type(v) is int and v > 0 for v in counters.values()
    ):
        return True
    owner_controller = controller if controller is not None else getattr(card, "controller", None)
    for attachment_id in getattr(card, "attachments", ()):
        att = host.state.cards.get(attachment_id)
        if att is None or getattr(att, "zone", None) != "battlefield" or getattr(att, "phased_out", False):
            continue
        types = card_effective_types(host, att)
        att_data = getattr(att, "characteristics", None) or {}
        type_line = str(att_data.get("type_line") or "").casefold()
        if not type_line:
            rec = _card_db_record(host, att)
            if rec is not None:
                type_line = str(getattr(rec, "type_line", "") or "").casefold()
        if "artifact" in types and "equipment" in type_line:
            return True
        if (
            "enchantment" in types
            and "aura" in type_line
            and getattr(att, "controller", None) == owner_controller
        ):
            return True
    return False


def _combat_attacker_map(state: Any) -> dict[str, str | None]:
    combat = getattr(state, "combat", None)
    if combat is None:
        return {}
    result: dict[str, str | None] = {}
    attackers = getattr(combat, "attackers", None)
    attack_targets = getattr(combat, "attack_targets", None)
    target_map = attack_targets if isinstance(attack_targets, Mapping) else {}
    if isinstance(attackers, Mapping):
        for key, value in attackers.items():
            k = str(key)
            val = value if value is not None else target_map.get(key)
            result[k] = str(val) if val is not None else None
    elif attackers:
        for entry in attackers:
            k = str(entry)
            val = target_map.get(entry)
            result[k] = str(val) if val is not None else None
    return result


def attacking_modified_creatures_for(
    host: Any,
    *,
    controller: str,
) -> tuple[Any, ...]:
    """Return sorted attacking modified creatures controlled by ``controller``."""
    attacker_map = _combat_attacker_map(host.state)
    if not attacker_map:
        return ()
    matches: list[Any] = []
    for card in host.state.cards.values():
        if getattr(card, "zone", None) != "battlefield" or getattr(card, "phased_out", False):
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if card.ref not in attacker_map and card.object_id not in attacker_map:
            continue
        if is_modified_creature_on_battlefield(host, card, controller=controller):
            matches.append(card)
    matches.sort(key=lambda c: (c.ref, c.object_id))
    return tuple(matches)


def _attack_defender_for(host: Any, creature: Any, *, controller: str) -> str:
    attacker_map = _combat_attacker_map(host.state)
    defender = attacker_map.get(creature.ref)
    if defender is None:
        defender = attacker_map.get(creature.object_id)
    if defender:
        return defender
    combat = getattr(host.state, "combat", None)
    defending = getattr(combat, "defending_player", None) if combat is not None else None
    if type(defending) is str and defending and defending in host.active_seats:
        return defending
    for seat in host.active_seats:
        if seat != controller:
            return seat
    return controller


def resolve_attack_copy_modified_creatures(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    stack_item: Any | None = None,
    reason: str = COPY_MODIFIED_OPERATION,
) -> AttackCopyModifiedResult:
    """Create a tapped and attacking token copy of each attacking modified creature.

    Schedules a canonical delayed trigger to exile only those created token
    incarnations at the beginning of the end of combat step (CR 603.7, 400.7).
    """
    from ..created_token_cleanup import CreatedTokenCleanupPlan, schedule_created_token_cleanup
    from ..errors import GameRuleError
    from ..semantic_runtime.context import semantic_source_context
    from ..token_creation import create_tokens

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Attack copy-modified requires an active player")
    try:
        parse_attack_copy_modified_effect(effect, expected_controller="$controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")

    modified = attacking_modified_creatures_for(host, controller=actor)
    if not modified:
        _log_event(
            host,
            actor,
            "trigger.noop",
            f"{actor}: no attacking modified creatures to copy.",
            {"controller": actor, "reason": reason},
            changed_players=[actor],
        )
        return AttackCopyModifiedResult(
            modified_attackers=(),
            created_refs=(),
            delayed_trigger_id=None,
        )

    cleanup_spec = CreatedTokenCleanupSpec("exile", "end_of_combat")
    cleanup_plan: CreatedTokenCleanupPlan | None = None
    live_stack_item = stack_item
    if live_stack_item is not None and live_stack_item in getattr(host.state, "stack", ()):
        cleanup_plan = CreatedTokenCleanupPlan(
            spec=cleanup_spec,
            source=semantic_source_context(live_stack_item, host.state.cards),
        )

    created_refs: list[str] = []
    created_cards: list[Any] = []
    for creature in modified:
        defender = _attack_defender_for(host, creature, controller=actor)
        token_name = str(
            getattr(creature, "printed_name", None)
            or getattr(creature, "name", None)
            or "Copy"
        )
        refs = create_tokens(
            host,
            actor,
            name=token_name,
            quantity=1,
            tapped=True,
            attacking=defender,
            copy_of=creature.ref,
            reason=reason,
            token_cleanup=cleanup_plan,
        )
        created_refs.extend(refs)
        for ref in refs:
            tok = _find_card_by_ref(host.state, ref)
            if tok is not None:
                created_cards.append(tok)

    delayed_id: str | None = None
    if cleanup_plan is None and created_cards:
        trigger = schedule_created_token_cleanup(
            host,
            actor,
            tuple(created_cards),
            cleanup_spec,
            label="Exile copied attacking tokens at end of combat",
        )
        delayed_id = getattr(trigger, "trigger_id", None) if trigger is not None else None

    attacker_refs = tuple(c.ref for c in modified)
    _log_event(
        host,
        actor,
        "effect.create_token_copies",
        f"{actor} created {len(created_refs)} tapped and attacking token cop(ies) of modified attackers.",
        {
            "controller": actor,
            "modified_attackers": list(attacker_refs),
            "created_tokens": list(created_refs),
            "exile_at": "end_of_combat",
            "reason": reason,
        },
        changed_objects=[c.object_id for c in created_cards],
        changed_players=[actor],
    )
    return AttackCopyModifiedResult(
        modified_attackers=attacker_refs,
        created_refs=tuple(created_refs),
        delayed_trigger_id=delayed_id,
    )


# ---------------------------------------------------------------------------
# Owner 3: Attack look top X (power), put permanent (MV <= X), rest bottom random
# ---------------------------------------------------------------------------


def attack_look_top_power_effect() -> dict[str, Any]:
    """Build the closed effect dict for looking at top X cards (X = source power)."""
    return {
        "op": LOOK_TOP_POWER_OPERATION,
        LOOK_TOP_POWER_FIELD: LOOK_TOP_POWER_VERSION,
        "player": "$controller",
        "public_reveal": False,
        "destination": "battlefield",
        "remainder_destination": "library_bottom",
        "remainder_order": "random",
        "optional": True,
    }


def parse_attack_look_top_power_effect(
    effect: Any,
    *,
    expected_player: str | None = None,
) -> dict[str, Any]:
    """Validate and decode one closed attack-look-top-power effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Attack-look-top-power effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _LOOK_EFFECT_KEYS
        or raw.get("op") != LOOK_TOP_POWER_OPERATION
        or type(raw.get(LOOK_TOP_POWER_FIELD)) is not int
        or raw.get(LOOK_TOP_POWER_FIELD) != LOOK_TOP_POWER_VERSION
        or raw.get("public_reveal") is not False
        or raw.get("destination") != "battlefield"
        or raw.get("remainder_destination") != "library_bottom"
        or raw.get("remainder_order") != "random"
        or raw.get("optional") is not True
        or type(raw.get("player")) is not str
        or not raw["player"].strip()
    ):
        raise ValueError("Attack-look-top-power effect has invalid shape or version")
    if expected_player is not None and raw["player"] != expected_player:
        raise ValueError("Attack-look-top-power player does not match expected controller")
    return dict(raw)


def attack_look_top_power_node_capabilities(
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return reused trusted capabilities iff effect/schema/mechanics match exactly."""
    mechanics = {str(m).casefold() for m in mechanic_ids}
    if (
        not set(LOOK_TOP_POWER_CORE_MECHANICS).issubset(mechanics)
        or target_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
    ):
        return ()
    try:
        parse_attack_look_top_power_effect(effects[0], expected_player="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    return LOOK_TOP_POWER_DEPENDENCIES


def attack_look_top_power_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return runtime capabilities for a matching look-top-power program."""
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    provenance = getattr(program, "provenance", None) or {}
    if (
        provenance.get("template_id") != LOOK_TOP_POWER_TEMPLATE
        and not contains_nested_key((effects, handlers), LOOK_TOP_POWER_FIELD)
    ):
        return ()
    if (
        not _check_base_attack_program(program)
        or getattr(program, "target_schema", None) is not None
        or len(effects) != 1
    ):
        raise ValueError(
            "Attack look-top-power requires an untargeted self-attack trigger"
        )
    parse_attack_look_top_power_effect(effects[0], expected_player="$controller")
    return LOOK_TOP_POWER_DEPENDENCIES


def look_top_power_private_view(
    host: Any,
    *,
    actor: str,
    source_card: Any | None = None,
    source_snapshot: Mapping[str, Any] | None = None,
) -> tuple[int, bool, tuple[Any, ...], tuple[Any, ...]]:
    """Compute ``(max_mv, used_lki, looked_top_first, eligible_permanents)`` privately.

    CR 701.13: Only ``actor`` may view ``looked_top_first``. When the library has
    fewer than ``X`` cards, ``looked_top_first`` contains all remaining cards
    while ``max_mv`` stays equal to ``X`` (clamped to >= 0).
    """
    max_mv, used_lki = resolve_source_power(
        host,
        source_card=source_card,
        source_snapshot=source_snapshot,
    )
    if max_mv <= 0:
        return 0, used_lki, (), ()
    player = host.state.players[actor]
    library_ids, _ = _player_library_list(player)
    if not library_ids:
        return max_mv, used_lki, (), ()
    # Index 0 is bottom of library; index -1 is top.
    top_slice = list(reversed(library_ids[-max_mv:]))
    looked = tuple(host.state.cards[oid] for oid in top_slice if oid in host.state.cards)
    eligible = tuple(
        card
        for card in looked
        if _is_permanent_card(host, card) and card_mana_value(host, card) <= max_mv
    )
    return max_mv, used_lki, looked, eligible


def _deterministic_shuffle_order(
    host: Any,
    ordered_ids: list[str],
    *,
    actor: str,
    reason: str,
    rng_seed: str | int | None = None,
) -> list[str]:
    shuffled = list(ordered_ids)
    if len(shuffled) <= 1:
        return shuffled
    if rng_seed is not None:
        Random(rng_seed).shuffle(shuffled)
        return shuffled
    state_rng = getattr(host.state, "rng", None)
    if state_rng is not None and hasattr(state_rng, "shuffle"):
        state_rng.shuffle(shuffled)
        return shuffled
    seed_material = f"{reason}:{actor}:{','.join(shuffled)}"
    Random(seed_material).shuffle(shuffled)
    return shuffled


def resolve_attack_look_top_power(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    chosen_ref: str | None = None,
    source_card: Any | None = None,
    source_snapshot: Mapping[str, Any] | None = None,
    rng_seed: str | int | None = None,
    stack_item: Any | None = None,
    reason: str = LOOK_TOP_POWER_OPERATION,
) -> AttackLookTopPowerResult:
    """Resolve one private top-X library look, optional permanent entry, random bottom.

    Privacy guarantees:
    - Public logs record ONLY ``look_count``, ``max_mana_value``, ``bottomed_count``,
      ``order_digest`` (SHA-256 prefix), and ``put_onto_battlefield`` (a public zone
      transition). Unchosen looked-at and bottomed card identities are NEVER logged.
    - Wrong actor and illegal selections fail closed with ``GameRuleError`` BEFORE
      any state mutation.
    - Random bottom order is deterministic under replay via ``host.state.rng``
      (or explicit/canonical seed) and audited via ``order_digest``.
    """
    from ..errors import GameRuleError

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Attack look-top-power requires an active player")
    try:
        parse_attack_look_top_power_effect(effect, expected_player="$controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")

    try:
        max_mv, used_lki, looked, eligible = look_top_power_private_view(
            host,
            actor=actor,
            source_card=source_card,
            source_snapshot=source_snapshot,
        )
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc

    if max_mv == 0 or not looked:
        return AttackLookTopPowerResult(
            look_count=max_mv,
            max_mana_value=max_mv,
            used_lki=used_lki,
            looked_count=0,
            put_onto_battlefield=None,
            bottomed_count=0,
            order_digest=None,
            declined=False,
            skipped_reason="zero_power" if max_mv == 0 else "empty_library",
        )

    chosen_card = None
    if chosen_ref is not None:
        if type(chosen_ref) is not str or not chosen_ref:
            raise GameRuleError("Chosen card reference must be a nonempty string")
        eligible_by_ref = {card.ref: card for card in eligible}
        chosen_card = eligible_by_ref.get(chosen_ref)
        if chosen_card is None:
            raise GameRuleError(
                "Chosen card is not an eligible permanent card with mana value X or less "
                "among the top X cards of your library"
            )

    put_ref: str | None = None
    remaining = list(looked)
    if chosen_card is not None:
        host.move_card(chosen_card.object_id, "battlefield", controller=actor, reason=reason)
        put_ref = chosen_card.ref
        remaining = [card for card in looked if card.object_id != chosen_card.object_id]

    bottomed_count = 0
    order_digest: str | None = None
    if remaining:
        player = host.state.players[actor]
        library, use_zones = _player_library_list(player)
        remaining_ids = {card.object_id for card in remaining}
        kept_above = [oid for oid in library if oid not in remaining_ids]
        present_remaining = [card.object_id for card in remaining if card.object_id in set(library)]
        ordered_bottom = _deterministic_shuffle_order(
            host,
            present_remaining,
            actor=actor,
            reason=reason,
            rng_seed=rng_seed,
        )
        # Index 0 is bottom of library; end is top.
        _set_player_library_list(player, ordered_bottom + kept_above, use_zones)
        bottomed_count = len(ordered_bottom)
        order_digest = hashlib.sha256(",".join(ordered_bottom).encode("utf-8")).hexdigest()[:16]

    _log_event(
        host,
        actor,
        "library.bottom_random",
        (
            f"{actor} looked at the top {len(looked)} card(s), put "
            f"{put_ref or 'none'} onto the battlefield, and placed {bottomed_count} "
            "on the bottom in a random order."
        ),
        {
            "player": actor,
            "look_count": len(looked),
            "max_mana_value": max_mv,
            "used_lki": used_lki,
            "put_onto_battlefield": put_ref,
            "bottomed_count": bottomed_count,
            "order_digest": order_digest,
            "reason": reason,
        },
        changed_objects=[chosen_card.object_id] if chosen_card is not None else [],
        changed_players=[actor],
    )
    return AttackLookTopPowerResult(
        look_count=max_mv,
        max_mana_value=max_mv,
        used_lki=used_lki,
        looked_count=len(looked),
        put_onto_battlefield=put_ref,
        bottomed_count=bottomed_count,
        order_digest=order_digest,
        declined=chosen_card is None,
    )


def prepare_attack_look_top_power(
    effect: Mapping[str, Any],
    context: Any,
    *,
    source_power: int,
) -> Any:
    """Build a private semantic choice offering eligible permanents from the top X cards.

    ``public_context`` exposes ONLY counts (never card names or refs), preserving
    hidden-information privacy against opponents and spectators.
    """
    from ..semantic_choices.model import (
        ObjectChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    try:
        parse_attack_look_top_power_effect(effect, expected_player="$controller")
        bound = effective_power_bound(source_power)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc

    top_refs = tuple(context.query.library_refs(context.actor, top_first=True)[:bound])
    if bound == 0 or not top_refs:
        return automatic_preparation(
            continuation_effect=FrozenMap(dict(effect)),
            reason="no cards to look at",
        )

    all_lib_rows = {row.ref: row for row in context.query.objects(zones=("library",), owner=context.actor)}
    eligible_refs: list[str] = []
    for ref in top_refs:
        row = all_lib_rows.get(ref)
        if row is None:
            continue
        types = {str(t).casefold() for t in getattr(row, "types", ())}
        mv = _coerce_nonneg_int(getattr(row, "mana_value", None))
        if types.intersection(PERMANENT_TYPES) and mv is not None and mv <= bound:
            eligible_refs.append(ref)

    return requested_preparation(
        prompt=(
            f"You may put a permanent card with mana value {bound} or less "
            f"from among the top {len(top_refs)} card(s) of your library onto the battlefield."
        ),
        choice=ObjectChoice(
            field_name="objects",
            legal_refs=tuple(eligible_refs),
            zones=("library",),
            minimum=0,
            maximum=1,
            optional=True,
            owner_relation="actor",
        ),
        public_context=FrozenMap({
            "stack": context.stack_ref,
            "operation": LOOK_TOP_POWER_OPERATION,
            "look_count": len(top_refs),
            "max_mana_value": bound,
        }),
        continuation_effect=FrozenMap({
            **dict(effect),
            "_choice_actor": context.actor,
            "_stack_label": context.stack_label,
            "_looked_refs": top_refs,
            "_eligible_refs": tuple(eligible_refs),
            "_max_mana_value": bound,
        }),
    )


def complete_attack_look_top_power(
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate actor's sealed selection and emit the atomic domain resolution intent."""
    from ..semantic_choices.model import SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    expected_keys = _LOOK_EFFECT_KEYS | {
        "_choice_actor",
        "_stack_label",
        "_looked_refs",
        "_eligible_refs",
        "_max_mana_value",
    }
    if set(effect) != expected_keys:
        raise SemanticChoiceError("Attack-look-top-power continuation is malformed")
    actor = effect["_choice_actor"]
    if actor not in query.active_seats:
        raise SemanticChoiceError("Attack-look-top-power actor is no longer active")
    legal = set(effect["_eligible_refs"])
    selected = response.get("objects", ())
    if (
        not isinstance(selected, (list, tuple))
        or len(selected) > 1
        or any(type(ref) is not str or ref not in legal for ref in selected)
    ):
        raise SemanticChoiceError("Attack-look-top-power selection is outside its sealed bounds")
    domain_effect = {
        **{k: thaw_value(effect[k]) for k in _LOOK_EFFECT_KEYS},
        "looked_refs": list(effect["_looked_refs"]),
        "chosen_ref": selected[0] if selected else None,
        "max_mana_value": effect["_max_mana_value"],
    }
    return intent_completion(
        intent=DomainEffectIntent(
            actor=actor,
            operation=LOOK_TOP_POWER_OPERATION,
            effect=domain_effect,
            reason=effect["_stack_label"],
        ),
    )


__all__ = [
    "ACTIVE_ZONE",
    "AttackCopyModifiedResult",
    "AttackLookTopPowerResult",
    "AttackReanimateNonlandResult",
    "COPY_MODIFIED_CORE_MECHANICS",
    "COPY_MODIFIED_DEPENDENCIES",
    "COPY_MODIFIED_FIELD",
    "COPY_MODIFIED_MECHANIC",
    "COPY_MODIFIED_OPERATION",
    "COPY_MODIFIED_TEMPLATE",
    "COPY_MODIFIED_VERSION",
    "EVENT",
    "LOOK_TOP_POWER_CORE_MECHANICS",
    "LOOK_TOP_POWER_DEPENDENCIES",
    "LOOK_TOP_POWER_FIELD",
    "LOOK_TOP_POWER_MECHANIC",
    "LOOK_TOP_POWER_OPERATION",
    "LOOK_TOP_POWER_TEMPLATE",
    "LOOK_TOP_POWER_VERSION",
    "NONLAND_PERMANENT_TYPES",
    "PERMANENT_TYPES",
    "REANIMATE_CORE_MECHANICS",
    "REANIMATE_DEPENDENCIES",
    "REANIMATE_MECHANIC",
    "REANIMATE_TEMPLATE",
    "SOURCE_ATTACK_CONDITION",
    "VARIANT",
    "attack_copy_modified_effect",
    "attack_copy_modified_node_capabilities",
    "attack_copy_modified_runtime_dependencies",
    "attack_look_top_power_effect",
    "attack_look_top_power_node_capabilities",
    "attack_look_top_power_runtime_dependencies",
    "attack_reanimate_nonland_effect",
    "attack_reanimate_nonland_node_capabilities",
    "attack_reanimate_nonland_runtime_dependencies",
    "attack_reanimate_nonland_target_schema",
    "attacking_modified_creatures_for",
    "capture_source_power_snapshot",
    "card_effective_types",
    "card_mana_value",
    "complete_attack_look_top_power",
    "effective_power_bound",
    "eligible_attack_reanimate_nonland_targets",
    "is_modified_creature_on_battlefield",
    "look_top_power_private_view",
    "parse_attack_copy_modified_effect",
    "parse_attack_look_top_power_effect",
    "prepare_attack_look_top_power",
    "resolve_attack_copy_modified_creatures",
    "resolve_attack_look_top_power",
    "resolve_attack_reanimate_nonland",
    "resolve_source_power",
]
