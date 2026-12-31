"""Neutral owner for removing a time counter from a controlled permanent or owned suspended card as an activation cost.

CR 111.1, 122.1, 602.2b, 603.3, 613.4c, 702.62b, 702.63a:
- Cost form:
  "Remove a time counter from a permanent you control or suspended card you own"
- Can be paid by removing one time counter from either:
  * an unphased battlefield permanent controlled by the activating player
    (including tokens, CR 111.1) that has at least 1 time counter, OR
  * a face-up suspended card in exile owned by the activating player (CR 702.62b).
- Removal is prohibited when static counter-removal prohibitions apply.
- Removal routes through canonical ``plan_counter_removal_effect`` /
  ``commit_counter_removal_effect`` (passing ``actor``), so removing the last
  time counter from a suspended card or vanishing permanent triggers its
  triggered ability automatically; because cost payment occurs after putting the
  activated ability on the stack (CR 602.2b / 603.3), those triggers go on the
  stack on top of the activated ability.
- Reuses strictly existing trusted capabilities (0 new capabilities).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import hashlib
from typing import Any

from ..counter_removal import (
    CounterRemoval,
    CounterRemovalError,
    commit_counter_removal_effect,
    plan_counter_removal_effect,
)
from ..errors import GameRuleError
from ..util import stable_json
from .suspend_external import is_suspended_card


COST_KIND = "remove_one_time_counter_from_controlled_permanent_or_owned_suspended_card"
MECHANIC = "remove-time-counter-cost"
TEMPLATE_ID = "remove-time-counter-cost-pump-v1"
PAYMENT_FIELD = "time_counter_cost_payment"
ACTIVE_ZONE = "battlefield"
EVENT = "activate"
EVENT_CODE = "cost.remove_time_counter"
VERSION = 1

DEPENDENCIES: tuple[str, ...] = (
    "activation.selected_counter_removal.fixed",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "counter.removal.fixed_effect",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.move.fixed_public_set",
)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-122-counters",
    "cr-602-activated-abilities",
    "cr-611-continuous-effects",
    "cr-702-62-suspend",
    MECHANIC,
)


def time_counter_cost_descriptor() -> dict[str, Any]:
    """Return the closed compact cost choice descriptor for this payment."""
    return {
        "k": COST_KIND,
        "n": 1,
        "z": ["battlefield", "exile"],
        "counter_name": "time",
    }


def self_pump_effect(*, power: int, toughness: int) -> dict[str, Any]:
    """Build the canonical end-of-turn self stat modification effect."""
    if type(power) is not int or type(toughness) is not int:
        raise ValueError("Stat modifiers must be integers")
    if power == 0 and toughness == 0:
        raise ValueError("Stat modifier cannot be +0/+0")
    return {
        "op": "modify_stats_until_end_of_turn",
        "card": "$source.zone_object",
        "power": power,
        "toughness": toughness,
    }


def validate_time_counter_cost_descriptor(choice: Any) -> bool:
    """Return True iff ``choice`` matches the closed cost descriptor."""
    return (
        isinstance(choice, Mapping)
        and dict(choice) == time_counter_cost_descriptor()
    )


def remove_time_counter_cost_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return reused trusted capabilities iff activation shape matches."""
    if target_schema is not None or not isinstance(cost_schema, Mapping):
        return ()
    choices = cost_schema.get("choices")
    if not isinstance(choices, (list, tuple)) or len(choices) != 1:
        return ()
    if not validate_time_counter_cost_descriptor(choices[0]):
        return ()
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or effects[0].get("op") != "modify_stats_until_end_of_turn"
        or effects[0].get("card") != "$source.zone_object"
        or type(effects[0].get("power")) is not int
        or type(effects[0].get("toughness")) is not int
    ):
        return ()
    if not set(CORE_MECHANICS).issubset(set(mechanic_ids)):
        return ()
    return DEPENDENCIES


def remove_time_counter_cost_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return reused trusted capabilities for a matching program."""
    if program is None:
        return ()
    cost_schema = getattr(program, "cost_schema", None)
    if not isinstance(cost_schema, Mapping):
        return ()
    choices = cost_schema.get("choices") or ()
    has_cost = any(isinstance(c, Mapping) and c.get("k") == COST_KIND for c in choices)
    if not has_cost:
        return ()
    if getattr(program, "active_zone", None) != ACTIVE_ZONE or getattr(program, "event", None) != EVENT:
        raise ValueError("remove_time_counter_cost requires a battlefield activated ability")
    coverage = tuple(getattr(program, "coverage", ()) or ())
    required = remove_time_counter_cost_node_capabilities(
        effects=getattr(program, "effects", ()) or (),
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=tuple(dict.fromkeys((*CORE_MECHANICS, *coverage))),
        cost_schema=cost_schema,
    )
    if not required:
        raise ValueError("remove_time_counter_cost program has invalid shape")
    return required


def is_eligible_time_counter_cost_card(host: Any, card: Any, *, actor: str) -> bool:
    """Return True iff ``card`` can legally pay one time counter for ``actor``."""
    from ..semantic_runtime.counter_permissions import removal_prohibited

    if card is None or int(card.counters.get("time", 0)) < 1:
        return False
    if removal_prohibited(host, card, "time"):
        return False
    if card.zone == "battlefield":
        return (
            not card.phased_out
            and card.controller == actor
            and card.object_kind in {"card", "token"}
        )
    if card.zone == "exile":
        return (
            card.owner == actor
            and card.object_kind == "card"
            and not card.face_down
            and is_suspended_card(host, card)
        )
    return False


def eligible_time_counter_cost_cards(host: Any, actor: str) -> tuple[Any, ...]:
    """Return all eligible payers sorted deterministically by ``ref``."""
    if type(actor) is not str or not actor:
        return ()
    cards = [
        card
        for card in host.state.cards.values()
        if is_eligible_time_counter_cost_card(host, card, actor=actor)
    ]
    cards.sort(key=lambda c: c.ref)
    return tuple(cards)


def _payment_choice_id(card: Any) -> str:
    payload = {"logical_object_id": card.logical_object_id, "zone": card.zone, "counter": "time"}
    digest = hashlib.sha256(stable_json(payload).encode("utf-8")).hexdigest()[:16]
    return f"time-cost:{digest}"


def time_counter_cost_choice_schema(host: Any, actor: str) -> dict[str, Any]:
    """Build a deterministic public payment choice schema for ``actor``."""
    cards = eligible_time_counter_cost_cards(host, actor)
    legal_values: list[str] = []
    option_labels: dict[str, str] = {}
    for card in cards:
        cid = _payment_choice_id(card)
        legal_values.append(cid)
        label_name = host.display_name(card.object_id) if hasattr(host, "display_name") else card.ref
        option_labels[cid] = f"Remove 1 time counter from {label_name} ({card.zone})"
    return {
        PAYMENT_FIELD: {
            "label": "Time counter to remove",
            "legal_values": legal_values,
            "option_labels": option_labels,
            "ref_map": {_payment_choice_id(card): card.ref for card in cards},
        }
    }


def pay_time_counter_cost(
    host: Any,
    *,
    actor: str,
    chosen_ref: str,
    source_ref: str | None = None,
) -> dict[str, Any]:
    """Validate and pay exactly 1 time counter from ``chosen_ref`` atomically.

    All validation executes before any state mutation so invalid payments leave
    ``authoritative_state_hash`` unchanged.
    """
    if type(actor) is not str or actor not in host.active_seats:
        raise GameRuleError(f"Actor {actor!r} is not an active seat")
    if type(chosen_ref) is not str or not chosen_ref:
        raise GameRuleError("Time counter cost requires a valid card reference")

    card = next(
        (c for c in eligible_time_counter_cost_cards(host, actor) if c.ref == chosen_ref),
        None,
    )
    if card is None:
        raise GameRuleError(
            f"{chosen_ref!r} is not an eligible controlled permanent or owned suspended card with a time counter"
        )
    origin_zone = card.zone
    try:
        plan = plan_counter_removal_effect(
            host,
            CounterRemoval(
                object_id=card.object_id,
                counter_name="time",
                amount=1,
                expected_zone=origin_zone,
                expected_logical_object_id=card.logical_object_id,
            ),
        )
        result = commit_counter_removal_effect(host, plan, actor=actor)
    except CounterRemovalError as exc:
        raise GameRuleError(str(exc)) from exc
    if int(result.removed) != 1:
        raise GameRuleError("Time counter cost failed to remove exactly one counter")

    out = {
        "payer_ref": card.ref,
        "payer_object_id": card.object_id,
        "origin_zone": origin_zone,
        "removed": 1,
        "remaining": int(card.counters.get("time", 0)),
        "source_ref": source_ref,
    }
    host._log(
        actor,
        EVENT_CODE,
        f"{actor} removed a time counter from {card.ref} ({origin_zone}) as a cost.",
        out,
        importance=2,
        changed_objects=(card.object_id,),
    )
    return out


__all__ = [
    "ACTIVE_ZONE",
    "CORE_MECHANICS",
    "COST_KIND",
    "DEPENDENCIES",
    "EVENT",
    "EVENT_CODE",
    "MECHANIC",
    "PAYMENT_FIELD",
    "TEMPLATE_ID",
    "VERSION",
    "eligible_time_counter_cost_cards",
    "is_eligible_time_counter_cost_card",
    "pay_time_counter_cost",
    "remove_time_counter_cost_node_capabilities",
    "remove_time_counter_cost_runtime_dependencies",
    "self_pump_effect",
    "time_counter_cost_choice_schema",
    "time_counter_cost_descriptor",
    "validate_time_counter_cost_descriptor",
]
