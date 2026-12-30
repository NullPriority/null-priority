"""Neutral owner for triggered external Suspend grants (CR 115.1, 400.7, 603.2, 608.2, 701.16, 702.62).

Covers three triggered external-suspend-grant shapes via one unified instruction
(``external_suspend_grant``) and reuses strictly existing trusted capabilities
(0 new capability IDs):

1. ``self_cast_not_exile_investigate``:
   ``When you cast this spell from anywhere other than exile, exile it with <N>
   time counters on it. It gains suspend. Then investigate.``
   - ``event="spell.cast"``, ``active_zone="stack"``, condition ``from != "exile"``.
   - Exiles the physical spell card if it is still on the stack, places ``N`` time
     counters and grants Suspend (unless it already has printed Suspend) via
     ``grant_exiled_suspend``.
   - Always investigates once (even if the spell left the stack before resolution).

2. ``dies_may_exile_self_and_target_creature``:
   ``When this creature dies, you may exile it and put <N> time counters on it.
   If you do, exile up to one target creature and put <N> time counters on it.
   Each card exiled this way that doesn't have suspend gains suspend.``
   - ``event="creature.dies.self"``, ``active_zone="battlefield"``, up to one
     target creature on the battlefield.
   - Optional self-exile from graveyard; if self actually reaches exile as a
     physical card, places ``N`` time counters and grants Suspend, then exiles
     the revalidated target creature (if any). Only physical cards reaching exile
     receive time counters and Suspend (tokens never do).

3. ``combat_damage_player_may_exile_hand_mv``:
   ``Whenever <source> deals combat damage to a player, you may exile a card from
   your hand with a number of time counters on it equal to its mana value. If it
   doesn't have suspend, it gains suspend.``
   - ``event="damage.dealt"``, ``active_zone="battlefield"``, combat damage dealt
     by self to a player.
   - Optional choice of any card in the controller's hand (including lands, whose
     mana value is 0). Exiles the chosen card, places time counters equal to its
     mana value, and grants Suspend unless it already has printed Suspend.

All counter placement and Suspend grants delegate to ``grant_exiled_suspend`` in
``quorune.rules.suspend_external``. All zone moves route through
``host.move_card(..., semantic_events=True)``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from ..fixed_token_production import clue_token_effect
from ..public_quantity_reductions import public_mana_value
from ..replacement.immutable import FrozenMap, thaw_value
from .suspend_external import grant_exiled_suspend


OPERATION = "external_suspend_grant"
MECHANIC = "external-suspend-grant"
VERSION = 1

VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE = "self_cast_not_exile_investigate"
VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET = "dies_may_exile_self_and_target_creature"
VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV = "combat_damage_player_may_exile_hand_mv"

VALID_VARIANTS = frozenset(
    {
        VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE,
        VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET,
        VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV,
    }
)

TEMPLATE_SELF_CAST = "external-suspend-self-cast-not-exile-investigate-v1"
TEMPLATE_DIES_SELF_AND_TARGET = "external-suspend-dies-may-exile-self-and-target-v1"
TEMPLATE_COMBAT_HAND_MV = "external-suspend-combat-damage-may-exile-hand-mv-v1"

EVENT_CODE = "suspend.external_grant"

CORE_MECHANICS_COMMON: tuple[str, ...] = (
    MECHANIC,
    "cr-603-handling-triggered-abilities",
    "cr-702-62-suspend",
)

SELF_CAST_DEPENDENCIES: tuple[str, ...] = (
    "casting.lifecycle.fixed_zone_cast",
    "casting.permission.one_shot_exile_without_mana",
    "counter.placement.quantity_replacement",
    "counter.producer.fixed_effect",
    "keyword_action.investigate.fixed",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.move.fixed_public_set",
)

DIES_SELF_AND_TARGET_DEPENDENCIES: tuple[str, ...] = (
    "casting.lifecycle.fixed_zone_cast",
    "casting.permission.one_shot_exile_without_mana",
    "counter.placement.quantity_replacement",
    "counter.producer.fixed_effect",
    "target.revalidate_resolution",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.move.fixed_public_set",
)

COMBAT_HAND_MV_DEPENDENCIES: tuple[str, ...] = (
    "casting.lifecycle.fixed_zone_cast",
    "casting.permission.one_shot_exile_without_mana",
    "counter.placement.quantity_replacement",
    "counter.producer.fixed_effect",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.move.fixed_public_set",
)

ALL_DEPENDENCIES: tuple[str, ...] = tuple(
    dict.fromkeys(
        (
            *SELF_CAST_DEPENDENCIES,
            *DIES_SELF_AND_TARGET_DEPENDENCIES,
            *COMBAT_HAND_MV_DEPENDENCIES,
        )
    )
)

_VARIANT_KEYS: dict[str, frozenset[str]] = {
    VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE: frozenset(
        {"op", "schema_version", "variant", "time_counters", "investigate", "source"}
    ),
    VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET: frozenset(
        {"op", "schema_version", "variant", "time_counters", "target", "source"}
    ),
    VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV: frozenset(
        {"op", "schema_version", "variant", "counter_mode", "source"}
    ),
}

_VARIANT_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE: SELF_CAST_DEPENDENCIES,
    VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET: DIES_SELF_AND_TARGET_DEPENDENCIES,
    VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV: COMBAT_HAND_MV_DEPENDENCIES,
}


def self_cast_not_exile_condition() -> dict[str, Any]:
    """Trigger when the controller casts this spell from any zone except exile."""
    return {
        "all": [
            {"field": "card", "op": "eq", "value": "$source.ref"},
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "from", "op": "ne", "value": "exile"},
        ]
    }


def self_dies_condition() -> dict[str, Any]:
    """Trigger when this creature itself dies (battlefield to graveyard)."""
    return {
        "all": [
            {"field": "card", "op": "eq", "value": "$source.ref"},
            {"field": "from", "op": "eq", "value": "battlefield"},
            {"field": "to", "op": "eq", "value": "graveyard"},
        ]
    }


def self_combat_damage_player_condition() -> dict[str, Any]:
    """Trigger when this creature deals combat damage to a player."""
    return {
        "all": [
            {"field": "source", "op": "eq", "value": "$source.ref"},
            {"field": "target_kind", "op": "eq", "value": "player"},
            {"field": "combat", "op": "truthy", "value": True},
        ]
    }


def up_to_one_creature_target_schema() -> dict[str, Any]:
    """Target schema for 'up to one target creature'."""
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature"],
        "min": 0,
        "max": 1,
    }


def external_suspend_grant_effect(
    variant: str,
    *,
    time_counters: int | None = None,
    source: str = "$source",
) -> dict[str, Any]:
    """Build a closed unbound ``external_suspend_grant`` instruction."""
    if source != "$source":
        raise ValueError("Unbound external_suspend_grant requires source='$source'")
    if variant == VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE:
        if type(time_counters) is not int or time_counters <= 0:
            raise ValueError("time_counters must be a positive integer")
        return {
            "op": OPERATION,
            "schema_version": VERSION,
            "variant": variant,
            "time_counters": time_counters,
            "investigate": True,
            "source": source,
        }
    if variant == VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET:
        if type(time_counters) is not int or time_counters <= 0:
            raise ValueError("time_counters must be a positive integer")
        return {
            "op": OPERATION,
            "schema_version": VERSION,
            "variant": variant,
            "time_counters": time_counters,
            "target": "$target.0",
            "source": source,
        }
    if variant == VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV:
        if time_counters is not None:
            raise ValueError("mana_value variant does not accept fixed time_counters")
        return {
            "op": OPERATION,
            "schema_version": VERSION,
            "variant": variant,
            "counter_mode": "mana_value",
            "source": source,
        }
    raise ValueError(f"Unsupported external_suspend_grant variant: {variant!r}")


def decode_external_suspend_grant(effect: Mapping[str, Any]) -> dict[str, Any]:
    """Strictly validate an unbound ``external_suspend_grant`` instruction."""
    if not isinstance(effect, Mapping):
        raise ValueError("external_suspend_grant effect must be a mapping")
    variant = effect.get("variant")
    if variant not in VALID_VARIANTS:
        raise ValueError(f"Invalid external_suspend_grant variant: {variant!r}")
    if set(effect) != _VARIANT_KEYS[variant]:
        raise ValueError("external_suspend_grant effect fields are malformed")
    if (
        effect.get("op") != OPERATION
        or type(effect.get("schema_version")) is not int
        or effect.get("schema_version") != VERSION
        or effect.get("source") != "$source"
    ):
        raise ValueError("external_suspend_grant requires its closed header fields")
    if variant == VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE:
        if (
            type(effect["time_counters"]) is not int
            or effect["time_counters"] <= 0
            or effect["investigate"] is not True
        ):
            raise ValueError("Invalid self-cast external suspend fields")
    elif variant == VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET:
        if (
            type(effect["time_counters"]) is not int
            or effect["time_counters"] <= 0
            or effect["target"] != "$target.0"
        ):
            raise ValueError("Invalid dies external suspend fields")
    elif effect["counter_mode"] != "mana_value":
        raise ValueError("Invalid combat-damage external suspend counter_mode")
    return dict(effect)


def variant_metadata(variant: str) -> tuple[str, str, dict[str, Any], dict[str, Any] | None]:
    """Return ``(event, active_zone, event_condition, target_schema)`` for a variant."""
    if variant == VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE:
        return ("spell.cast", "stack", self_cast_not_exile_condition(), None)
    if variant == VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET:
        return (
            "creature.dies.self",
            "battlefield",
            self_dies_condition(),
            up_to_one_creature_target_schema(),
        )
    if variant == VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV:
        return ("damage.dealt", "battlefield", self_combat_damage_player_condition(), None)
    raise ValueError(f"Unsupported variant: {variant!r}")


def external_suspend_grant_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return reused trusted capabilities iff node shape and mechanics match."""
    if cost_schema is not None:
        return ()
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or effects[0].get("op") != OPERATION
    ):
        return ()
    mechanics = set(mechanic_ids)
    if not set(CORE_MECHANICS_COMMON).issubset(mechanics):
        return ()
    try:
        decoded = decode_external_suspend_grant(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    variant = decoded["variant"]
    _, _, _, expected_target = variant_metadata(variant)
    if expected_target is None:
        if target_schema is not None:
            return ()
    elif not isinstance(target_schema, Mapping) or thaw_value(target_schema) != expected_target:
        return ()
    if variant == VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE and "cr-701-16-investigate" not in mechanics:
        return ()
    return _VARIANT_DEPENDENCIES[variant]


def external_suspend_grant_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return reused trusted capabilities for a compiled trigger program."""
    if program is None:
        return ()
    effects = getattr(program, "effects", ()) or ()
    if not any(isinstance(e, Mapping) and e.get("op") == OPERATION for e in effects):
        return ()
    if getattr(program, "handlers", ()) or getattr(program, "cost_schema", None) is not None:
        raise ValueError("external_suspend_grant does not support handlers or cost schemas")
    decoded = decode_external_suspend_grant(effects[0]) if len(effects) == 1 else None
    if decoded is None:
        raise ValueError("external_suspend_grant requires exactly one closed effect")
    variant = decoded["variant"]
    event, active_zone, expected_cond, expected_target = variant_metadata(variant)
    if getattr(program, "event", None) != event or getattr(program, "active_zone", None) != active_zone:
        raise ValueError("external_suspend_grant event or active_zone mismatch")
    actual_cond = thaw_value(getattr(program, "event_condition", None))
    if FrozenMap(actual_cond or {}) != FrozenMap(expected_cond):
        raise ValueError("external_suspend_grant event_condition mismatch")
    coverage = tuple(getattr(program, "coverage", ()) or ())
    extra = ("cr-701-16-investigate",) if variant == VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE else ()
    required = external_suspend_grant_node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=tuple(dict.fromkeys((*CORE_MECHANICS_COMMON, *extra, *coverage))),
    )
    if not required:
        raise ValueError("external_suspend_grant program has an invalid shape")
    return required


def external_suspend_grant_program_dependencies(program: Any) -> tuple[str, ...]:
    """Alias for ``external_suspend_grant_runtime_dependencies`` used by hub wiring."""
    return external_suspend_grant_runtime_dependencies(program)


def is_external_suspend_grant_program(program: Any) -> bool:
    """Return True iff ``program`` is a closed external-suspend-grant trigger."""
    try:
        return bool(external_suspend_grant_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError):
        return False


def _find_card_by_ref(host: Any, ref: Any, *, zones: set[str] | None = None) -> Any | None:
    if ref is None:
        return None
    target_ref = ref if type(ref) is str else getattr(ref, "ref", None)
    if type(target_ref) is not str or not target_ref:
        return None
    for card in host.state.cards.values():
        if card.ref == target_ref and (zones is None or card.zone in zones):
            return card
    return None


def _exile_and_grant(
    host: Any,
    card: Any,
    *,
    time_counters: int,
    actor: str,
    source_ref: str,
    reason: str,
    replacement_selections: Sequence[Any] = (),
) -> tuple[bool, int]:
    """Move ``card`` to exile and grant Suspend with ``time_counters`` if it is a physical card."""
    expected_identity = card.logical_object_id
    host.move_card(
        card.object_id,
        "exile",
        reason=reason,
        semantic_events=True,
        replacement_selections=tuple(replacement_selections),
    )
    if card.zone != "exile" or card.object_kind != "card" or card.face_down:
        return False, 0
    if card.logical_object_id == expected_identity:
        return False, 0
    placed = grant_exiled_suspend(
        host,
        card,
        time_counters=time_counters,
        placing_player=actor,
        source_ref=source_ref,
        reason=reason,
    )
    return True, placed


def _run_investigate(host: Any, *, actor: str, reason: str) -> list[str]:
    from ..effect_runtime.objects_stack_and_tokens import _record_and_dispatch_investigate

    clue = clue_token_effect(1)
    created = host.create_token(
        actor,
        name=str(clue.get("name", "Clue")),
        quantity=1,
        tapped=False,
        characteristics=dict(clue.get("characteristics") or {}),
        reason=f"{reason}:investigate",
    )
    _record_and_dispatch_investigate(host, controller=actor, count=1, reason=f"{reason}:investigate")
    if created is None:
        return []
    items = created if isinstance(created, (list, tuple)) else (created,)
    return [str(getattr(tok, "ref", tok)) for tok in items]


def _resolve_self_cast(
    host: Any,
    *,
    actor: str,
    time_counters: int,
    source_card_ref: str | None,
    expected_logical_object_id: str | None,
    source_ref: str,
    reason: str,
    replacement_selections: Sequence[Any],
) -> dict[str, Any]:
    card = _find_card_by_ref(host, source_card_ref, zones={"stack"})
    exiled = False
    placed = 0
    if (
        card is not None
        and card.object_kind == "card"
        and (expected_logical_object_id is None or card.logical_object_id == expected_logical_object_id)
    ):
        exiled, placed = _exile_and_grant(
            host,
            card,
            time_counters=time_counters,
            actor=actor,
            source_ref=source_ref,
            reason=reason,
            replacement_selections=replacement_selections,
        )
    # CR 608.2c: "Then investigate" is unconditional even if the spell left the stack.
    clue_refs = _run_investigate(host, actor=actor, reason=reason)
    return {
        "variant": VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE,
        "exiled_self": exiled,
        "time_counters": placed,
        "clues_created": clue_refs,
    }


def _resolve_dies_self_and_target(
    host: Any,
    *,
    actor: str,
    time_counters: int,
    exile_self: bool,
    source_card_ref: str | None,
    expected_logical_object_id: str | None,
    target_ref: str | None,
    source_ref: str,
    reason: str,
    replacement_selections: Sequence[Any],
) -> dict[str, Any]:
    if not exile_self:
        return {
            "variant": VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET,
            "declined": True,
            "exiled_self": False,
            "exiled_target": False,
            "self_counters": 0,
            "target_counters": 0,
        }
    self_card = _find_card_by_ref(host, source_card_ref, zones={"graveyard"})
    if (
        self_card is None
        or self_card.object_kind != "card"
        or (expected_logical_object_id is not None and self_card.logical_object_id != expected_logical_object_id)
    ):
        return {
            "variant": VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET,
            "declined": False,
            "exiled_self": False,
            "exiled_target": False,
            "self_counters": 0,
            "target_counters": 0,
        }
    self_exiled, self_placed = _exile_and_grant(
        host,
        self_card,
        time_counters=time_counters,
        actor=actor,
        source_ref=source_ref,
        reason=reason,
        replacement_selections=replacement_selections,
    )
    target_exiled = False
    target_placed = 0
    if self_exiled and target_ref:
        target = _find_card_by_ref(host, target_ref, zones={"battlefield"})
        if target is not None and not target.phased_out:
            card_types, _, _ = host._type_parts(
                str(host._effective_card_data(target).get("type_line") or "")
            )
            if "creature" in card_types:
                if target.object_kind == "card":
                    target_exiled, target_placed = _exile_and_grant(
                        host,
                        target,
                        time_counters=time_counters,
                        actor=actor,
                        source_ref=source_ref,
                        reason=reason,
                    )
                else:
                    # Tokens still leave the battlefield to exile, but cease to exist and do not gain suspend.
                    host.move_card(target.object_id, "exile", reason=reason, semantic_events=True)
                    target_exiled = True
    return {
        "variant": VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET,
        "declined": False,
        "exiled_self": self_exiled,
        "exiled_target": target_exiled,
        "self_counters": self_placed,
        "target_counters": target_placed,
    }


def _resolve_combat_hand_mv(
    host: Any,
    *,
    actor: str,
    chosen_hand_ref: str | None,
    source_ref: str,
    reason: str,
    replacement_selections: Sequence[Any],
) -> dict[str, Any]:
    if not chosen_hand_ref:
        return {
            "variant": VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV,
            "declined": True,
            "exiled_ref": None,
            "time_counters": 0,
        }
    card = _find_card_by_ref(host, chosen_hand_ref, zones={"hand"})
    if card is None or card.owner != actor or card.object_kind != "card":
        raise GameRuleError("Chosen card must be an owned card currently in your hand")
    # Compute mana value on the card before moving; lands have mana value 0.
    mv = int(public_mana_value(host._effective_card_data(card)))
    exiled, placed = _exile_and_grant(
        host,
        card,
        time_counters=mv,
        actor=actor,
        source_ref=source_ref,
        reason=reason,
        replacement_selections=replacement_selections,
    )
    return {
        "variant": VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV,
        "declined": False,
        "exiled_ref": card.ref if exiled else None,
        "time_counters": placed,
    }


def resolve_external_suspend_grant(
    host: Any,
    *,
    actor: str,
    variant: str,
    time_counters: int | None = None,
    source_card_ref: str | None = None,
    expected_logical_object_id: str | None = None,
    target_ref: str | None = None,
    exile_self: bool = True,
    chosen_hand_ref: str | None = None,
    source_ref: str = "",
    reason: str = OPERATION,
    replacement_selections: Sequence[Any] = (),
) -> dict[str, Any]:
    """Resolve one bound ``external_suspend_grant`` trigger effect."""
    if type(actor) is not str or actor not in host.active_seats:
        raise GameRuleError(f"Actor {actor!r} is not an active seat")
    if variant not in VALID_VARIANTS:
        raise GameRuleError(f"Unsupported external_suspend_grant variant: {variant!r}")
    if variant == VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE:
        if type(time_counters) is not int or time_counters <= 0:
            raise GameRuleError("time_counters must be a positive integer")
        out = _resolve_self_cast(
            host,
            actor=actor,
            time_counters=time_counters,
            source_card_ref=source_card_ref,
            expected_logical_object_id=expected_logical_object_id,
            source_ref=source_ref or str(source_card_ref or ""),
            reason=reason,
            replacement_selections=replacement_selections,
        )
    elif variant == VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET:
        if type(time_counters) is not int or time_counters <= 0:
            raise GameRuleError("time_counters must be a positive integer")
        out = _resolve_dies_self_and_target(
            host,
            actor=actor,
            time_counters=time_counters,
            exile_self=bool(exile_self),
            source_card_ref=source_card_ref,
            expected_logical_object_id=expected_logical_object_id,
            target_ref=target_ref,
            source_ref=source_ref or str(source_card_ref or ""),
            reason=reason,
            replacement_selections=replacement_selections,
        )
    else:
        out = _resolve_combat_hand_mv(
            host,
            actor=actor,
            chosen_hand_ref=chosen_hand_ref,
            source_ref=source_ref or str(source_card_ref or ""),
            reason=reason,
            replacement_selections=replacement_selections,
        )
    host._log(
        actor,
        EVENT_CODE,
        f"{actor} resolved external suspend grant ({variant}).",
        out,
        importance=2,
        changed_players=[actor],
    )
    return out


def execute_external_suspend_grant_effect(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> dict[str, Any]:
    """Runtime dispatch wrapper for ``damage_life_and_turns`` effect routing."""
    if operation != OPERATION:
        raise GameRuleError(f"Unsupported external suspend grant operation: {operation!r}")
    if not isinstance(effect, Mapping):
        raise GameRuleError("external_suspend_grant effect must be a mapping")
    variant = effect.get("variant")
    if variant not in VALID_VARIANTS:
        raise GameRuleError(f"Unsupported external_suspend_grant variant: {variant!r}")
    stack_item = effect.get("stack_item")
    source_ref = str(
        effect.get("source_ref")
        or effect.get("source")
        or (getattr(stack_item, "source_ref", None) if stack_item is not None else None)
        or reason
    )
    source_card_ref = effect.get("source_card_ref") or source_ref or None
    expected_logical_object_id = effect.get("expected_logical_object_id")
    if expected_logical_object_id is None and stack_item is not None:
        item_ctx = getattr(stack_item, "context", None) or {}
        expected_logical_object_id = item_ctx.get("expected_logical_object_id")
    target_ref = effect.get("target_ref")
    if target_ref is None and isinstance(effect.get("target"), str) and not effect["target"].startswith("$"):
        target_ref = effect["target"]
    exile_self = effect.get("exile_self", True)
    chosen_hand_ref = effect.get("chosen_hand_ref")
    replacement_selections = (
        effect.get("_replacement_selections")
        or effect.get("replacement_selections")
        or ()
    )
    return resolve_external_suspend_grant(
        host,
        actor=actor,
        variant=variant,
        time_counters=effect.get("time_counters"),
        source_card_ref=source_card_ref,
        expected_logical_object_id=expected_logical_object_id,
        target_ref=target_ref,
        exile_self=bool(exile_self),
        chosen_hand_ref=chosen_hand_ref,
        source_ref=source_ref,
        reason=reason,
        replacement_selections=replacement_selections,
    )


def bind_external_suspend_grant_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Adapter matching ``semantic_runtime.dispatch_extensions._BINDERS``."""
    if not isinstance(raw_effect, Mapping) or raw_effect.get("op") != OPERATION:
        return None
    variant = raw_effect.get("variant")
    if variant not in VALID_VARIANTS:
        return None
    bound = dict(raw_effect)
    ctx = getattr(item, "context", None) or {}
    source_ref = ctx.get("source_ref") or ctx.get("card") or getattr(item, "source_ref", None)
    if not source_ref and getattr(item, "source_object_id", None):
        src_card = host.state.cards.get(item.source_object_id)
        if src_card is not None:
            source_ref = src_card.ref
    if isinstance(source_ref, str) and source_ref and not source_ref.startswith("$"):
        bound["source_ref"] = source_ref
        bound["source_card_ref"] = source_ref
    logical_id = ctx.get("source_logical_object_id") or ctx.get("logical_object_id")
    if variant == VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET:
        gy_zcc = ctx.get("card_zone_change_counter")
        base_oid = (
            str(logical_id).split("@", 1)[0]
            if isinstance(logical_id, str) and logical_id
            else ""
        )
        if base_oid and type(gy_zcc) is int:
            bound["expected_logical_object_id"] = f"{base_oid}@{gy_zcc}"
        elif isinstance(logical_id, str) and logical_id:
            bound["expected_logical_object_id"] = logical_id
        targets = getattr(item, "targets", None) or ctx.get("targets") or ()
        if isinstance(targets, (list, tuple)) and targets:
            first = targets[0]
            if isinstance(first, str) and first:
                bound["target_ref"] = first
    elif isinstance(logical_id, str) and logical_id:
        bound["expected_logical_object_id"] = logical_id
    return bound


def _legal_hand_card_refs(host: Any, actor: str) -> tuple[str, ...]:
    refs: list[str] = []
    for card in host.state.cards.values():
        if (
            card.zone == "hand"
            and card.owner == actor
            and card.object_kind == "card"
            and isinstance(card.ref, str)
            and card.ref
        ):
            refs.append(card.ref)
    return tuple(sorted(refs))


def prepare_external_suspend_grant_choice(
    host: Any,
    effect: Mapping[str, Any],
    context: Any,
) -> Any:
    """Prepare the optional choice for ``external_suspend_grant`` variants."""
    from ..semantic_choices.model import (
        ObjectChoice,
        ScalarChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    if not isinstance(effect, Mapping) or effect.get("op") != OPERATION:
        raise SemanticChoiceError("external_suspend_grant effect must be a mapping")
    variant = effect.get("variant")
    if variant not in VALID_VARIANTS:
        raise SemanticChoiceError(f"Unsupported external_suspend_grant variant: {variant!r}")

    controller = (
        getattr(context, "stack_controller", None)
        or getattr(context, "controller", None)
        or getattr(context, "actor", None)
    )
    if type(controller) is not str or not controller:
        raise SemanticChoiceError("external_suspend_grant requires a stack_controller actor")
    reason = str(getattr(context, "reason", None) or OPERATION)
    stack_ref = str(getattr(context, "stack_ref", None) or "")
    source_ref = str(effect.get("source_ref") or effect.get("source") or "")
    source_card_ref = effect.get("source_card_ref") or (source_ref if source_ref and not source_ref.startswith("$") else None)
    expected_logical_object_id = effect.get("expected_logical_object_id")

    if variant == VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE:
        domain_effect = {
            "op": OPERATION,
            "schema_version": VERSION,
            "variant": variant,
            "time_counters": effect["time_counters"],
            "investigate": True,
            "source": "$source",
            "source_ref": source_ref,
            "source_card_ref": source_card_ref,
            "expected_logical_object_id": expected_logical_object_id,
        }
        return automatic_preparation(
            reason="self_cast_unconditional",
            intent=DomainEffectIntent(
                operation=OPERATION,
                actor=controller,
                effect=FrozenMap(domain_effect),
                reason=reason,
            ),
        )

    if variant == VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET:
        self_card = _find_card_by_ref(host, source_card_ref, zones={"graveyard"})
        if (
            self_card is None
            or self_card.object_kind != "card"
            or (
                expected_logical_object_id is not None
                and self_card.logical_object_id != expected_logical_object_id
            )
        ):
            return automatic_preparation(reason="self_left_graveyard")
        target_ref = effect.get("target_ref")
        if target_ref is None and isinstance(effect.get("target"), str) and not effect["target"].startswith("$"):
            target_ref = effect["target"]
        time_counters = int(effect["time_counters"])
        continuation = FrozenMap(
            {
                "op": OPERATION,
                "schema_version": VERSION,
                "variant": variant,
                "time_counters": time_counters,
                "source": "$source",
                "source_ref": source_ref,
                "source_card_ref": source_card_ref,
                "expected_logical_object_id": expected_logical_object_id,
                "target_ref": target_ref,
                "_choice_actor": controller,
                "_reason": reason,
                "_stack_ref": stack_ref,
            }
        )
        return requested_preparation(
            prompt=(
                f"You may exile {source_card_ref} with {time_counters} time counters on it "
                f"(and exile the targeted creature with {time_counters} time counters if you do)."
            ),
            choice=ScalarChoice(
                field_name="decision",
                legal_values=("exile", "decline"),
            ),
            public_context=FrozenMap(
                {
                    "operation": OPERATION,
                    "variant": variant,
                    "source": source_card_ref,
                    "target": target_ref,
                    "time_counters": time_counters,
                    "legal_choices": ["exile", "decline"],
                }
            ),
            continuation_effect=continuation,
        )

    # VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV
    legal_refs = _legal_hand_card_refs(host, controller)
    if not legal_refs:
        return automatic_preparation(reason="no_cards_in_hand")
    continuation = FrozenMap(
        {
            "op": OPERATION,
            "schema_version": VERSION,
            "variant": variant,
            "counter_mode": "mana_value",
            "source": "$source",
            "source_ref": source_ref,
            "_choice_actor": controller,
            "_reason": reason,
            "_stack_ref": stack_ref,
            "_legal_hand_refs": legal_refs,
        }
    )
    # Candidate metadata stays strictly private in continuation, never in public_context.
    return requested_preparation(
        prompt=(
            "You may exile a card from your hand with a number of time counters "
            "on it equal to its mana value. If it doesn't have suspend, it gains suspend."
        ),
        choice=ObjectChoice(
            field_name="chosen_hand_ref",
            legal_refs=legal_refs,
            zones=("hand",),
            minimum=0,
            maximum=1,
            optional=True,
            distinct=True,
            visibility="actor_private",
            owner_relation="self",
        ),
        public_context=FrozenMap(
            {
                "operation": OPERATION,
                "variant": variant,
                "source": source_ref,
            }
        ),
        continuation_effect=continuation,
    )


def complete_external_suspend_grant_choice(
    host: Any,
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate optional choice response and emit ``DomainEffectIntent``."""
    from ..semantic_choices.model import SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    del host
    if not isinstance(response, Mapping):
        raise SemanticChoiceError("external_suspend_grant response must be a mapping")
    eff = continuation.effect if hasattr(continuation, "effect") else continuation
    variant = eff.get("variant")
    actor = eff.get("_choice_actor")
    active_seats = getattr(query, "active_seats", None)
    if active_seats is not None and actor not in active_seats:
        raise SemanticChoiceError("external_suspend_grant actor is no longer active")
    payload = {
        k: v for k, v in response.items()
        if k not in {"action_id", "action", "choice_schema"}
    }

    if variant == VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET:
        if set(payload) != {"decision"}:
            raise SemanticChoiceError("Response must contain only 'decision'")
        decision = payload["decision"]
        if decision not in ("exile", "decline"):
            raise SemanticChoiceError("decision must be 'exile' or 'decline'")
        domain_effect = {
            "op": OPERATION,
            "schema_version": VERSION,
            "variant": variant,
            "time_counters": eff["time_counters"],
            "source": "$source",
            "source_ref": eff["source_ref"],
            "source_card_ref": eff["source_card_ref"],
            "expected_logical_object_id": eff["expected_logical_object_id"],
            "target_ref": eff["target_ref"],
            "exile_self": decision == "exile",
        }
        return intent_completion(
            DomainEffectIntent(
                operation=OPERATION,
                actor=actor,
                effect=FrozenMap(domain_effect),
                reason=eff["_reason"],
            )
        )

    if variant == VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV:
        if set(payload) - {"chosen_hand_ref"}:
            raise SemanticChoiceError("Response may contain only 'chosen_hand_ref'")
        raw_choice = payload.get("chosen_hand_ref")
        legal_refs = set(eff["_legal_hand_refs"])
        if raw_choice is None or raw_choice == "" or raw_choice == [] or raw_choice == ():
            chosen_ref = None
        elif isinstance(raw_choice, str):
            chosen_ref = raw_choice
        elif isinstance(raw_choice, (list, tuple)) and len(raw_choice) == 1 and isinstance(raw_choice[0], str):
            chosen_ref = raw_choice[0]
        else:
            raise SemanticChoiceError("chosen_hand_ref must be None, a card ref, or a single-element list")
        if chosen_ref is not None and chosen_ref not in legal_refs:
            raise SemanticChoiceError("Chosen card is not a legal card in your hand")
        domain_effect = {
            "op": OPERATION,
            "schema_version": VERSION,
            "variant": variant,
            "counter_mode": "mana_value",
            "source": "$source",
            "source_ref": eff["source_ref"],
            "chosen_hand_ref": chosen_ref,
        }
        return intent_completion(
            DomainEffectIntent(
                operation=OPERATION,
                actor=actor,
                effect=FrozenMap(domain_effect),
                reason=eff["_reason"],
            )
        )

    raise SemanticChoiceError(f"Unsupported external_suspend_grant variant in completion: {variant!r}")


@dataclass(frozen=True, slots=True)
class ExternalSuspendGrantChoiceHandler:
    """Semantic choice handler for optional external Suspend grant triggers."""

    operation: str = OPERATION
    handler_id: str = "choice.trigger.external-suspend-grant.v1"
    schema_version: int = VERSION
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 400.7", "CR 603.2", "CR 608.2", "CR 701.16", "CR 702.62")
    capability_dependencies: tuple[str, ...] = ALL_DEPENDENCIES
    continuation_fields: tuple[str, ...] = (
        "op",
        "schema_version",
        "variant",
        "time_counters",
        "counter_mode",
        "source",
        "source_ref",
        "source_card_ref",
        "expected_logical_object_id",
        "target_ref",
        "_choice_actor",
        "_reason",
        "_stack_ref",
        "_legal_hand_refs",
    )
    private_data: tuple[str, ...] = ("_legal_hand_refs", "chosen_hand_ref")
    projected_fields: tuple[str, ...] = (
        "operation",
        "variant",
        "source",
        "target",
        "time_counters",
        "legal_choices",
    )
    mutation_path: tuple[str, ...] = (
        "DomainEffectIntent",
        "execute_external_suspend_grant_effect",
        "resolve_external_suspend_grant",
    )
    replay_fixture: str = "external-suspend-grant"
    test_modules: tuple[str, ...] = ("tests.test_external_suspend_grant_e2e",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        return prepare_external_suspend_grant_choice(host, clean, context)

    def complete_with_host(
        self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any
    ) -> Any:
        return complete_external_suspend_grant_choice(host, continuation, response, query)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..semantic_choices.context import shared_host_from_context_29cd3880
        from ..semantic_choices.model import SemanticChoiceError

        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError("external_suspend_grant choice requires a live host context")
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..semantic_choices.model import SemanticChoiceError

        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError("external_suspend_grant choice requires a live host context")
        return self.complete_with_host(host, continuation, response, query)


OPS: frozenset[str] = frozenset({OPERATION})
INTENT_TYPES: tuple[type, ...] = ()
CHOICE_HANDLERS: tuple[Any, ...] = (ExternalSuspendGrantChoiceHandler(),)


def execute_external_suspend_grant_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    """Unused placeholder: handler emits ``DomainEffectIntent`` routed to ``damage_life_and_turns``."""
    raise TypeError(f"Unexpected extension intent for {OPERATION!r}: {type(intent).__name__}")


__all__ = [
    "ALL_DEPENDENCIES",
    "CHOICE_HANDLERS",
    "COMBAT_HAND_MV_DEPENDENCIES",
    "CORE_MECHANICS_COMMON",
    "DIES_SELF_AND_TARGET_DEPENDENCIES",
    "EVENT_CODE",
    "ExternalSuspendGrantChoiceHandler",
    "INTENT_TYPES",
    "MECHANIC",
    "OPERATION",
    "OPS",
    "SELF_CAST_DEPENDENCIES",
    "TEMPLATE_COMBAT_HAND_MV",
    "TEMPLATE_DIES_SELF_AND_TARGET",
    "TEMPLATE_SELF_CAST",
    "VALID_VARIANTS",
    "VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV",
    "VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET",
    "VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE",
    "VERSION",
    "bind_external_suspend_grant_effect",
    "complete_external_suspend_grant_choice",
    "decode_external_suspend_grant",
    "execute_external_suspend_grant_effect",
    "execute_external_suspend_grant_intent",
    "external_suspend_grant_effect",
    "external_suspend_grant_node_capabilities",
    "external_suspend_grant_program_dependencies",
    "external_suspend_grant_runtime_dependencies",
    "is_external_suspend_grant_program",
    "prepare_external_suspend_grant_choice",
    "resolve_external_suspend_grant",
    "self_combat_damage_player_condition",
    "self_cast_not_exile_condition",
    "self_dies_condition",
    "up_to_one_creature_target_schema",
    "variant_metadata",
]
