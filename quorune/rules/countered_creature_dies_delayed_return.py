"""Neutral runtime and capability owner for controlled countered-creature death delayed return.

CR 110.2a, 111.7, 122.1a, 400.7, 603.2, 603.6c, 603.7a-c, 603.10a, 608.2b, 700.4:
  "Whenever a creature you control with a +1/+1 counter on it dies, return that
   card to the battlefield under your control at the beginning of the next end step."

WotC ruling semantics enforced by the neutral evaluator and live-host runtime:
- Leaves-the-battlefield look-back (CR 603.10a): if the trigger source itself
  was a creature you controlled with a +1/+1 counter on it when it died, it
  triggers and returns itself under your control at the next end step.
- CR 400.7 graveyard identity: delayed end-step return pins the exact graveyard
  incarnation ``f"{base_oid}@{gy_zcc}"`` (NEVER battlefield LKI ``@0``). If the
  creature card leaves the graveyard before the delayed triggered ability
  resolves, it will NOT return to the battlefield even if it is back in the
  graveyard later (different ``zone_change_counter`` / ``logical_object_id``).
- Control policy: returns the card under ``trigger_controller``'s control
  (NOT the card owner's control when stolen).
- Tokens with +1/+1 counters do not return to the battlefield.
- Creatures without a +1/+1 counter (including creatures with other counter
  types such as -1/-1 or keyword counters) do not trigger.
- Opponents' creatures with +1/+1 counters do not trigger.
- One-shot delayed trigger fires strictly at ``("ending", "end_step")`` and is
  marked consumed afterwards.
- Live-host movement routes strictly through ``ZoneTransitionOwner`` (no direct
  ``card.zone =`` writes).

Zero new capability IDs required: reuses strictly trusted capabilities across
``traditional``, ``commander_duel``, and ``commander_review``.
No card names, sets, collector numbers, or Oracle IDs appear in this module.
No ``oracle_text`` reads occur here.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..errors import GameRuleError
from ..external_entry_state_model import PERMANENT_CARD_TYPES
from ..replacement.immutable import thaw_value
from .death_battlefield_return import (
    DEATH_BATTLEFIELD_ARRIVALS,
    DeathBattlefieldArrival,
    decode_death_battlefield_arrivals,
)
from .effect_shape_walkers import contains_nested_key, nested_effects


MECHANIC = "countered-creature-dies-delayed-return-controller"
TEMPLATE = "countered-creature-dies-delayed-return-controller-v1"
OPERATION = "schedule_countered_death_return_under_controller"
DELAYED_OPERATION = "resolve_countered_death_return_next_end_step"
FIELD = "countered_death_return_v1"
VERSION = 1

EVENT = "creature.dies"
ACTIVE_ZONE = "battlefield"
VARIANT = "qualified_public_zone_query"
REQUIRED_COUNTER_KIND = "+1/+1"
_END_STEP = {"phase": "ending", "step": "end_step"}

CORE_MECHANICS: tuple[str, ...] = (
    "cr-603-handling-triggered-abilities",
    "trigger-event-normalized-zone-change",
    MECHANIC,
)

# Strictly existing trusted capabilities across all 3 profiles.
REUSED_DEPENDENCIES: tuple[str, ...] = (
    "trigger.delayed.fixed_object_action",
    "trigger.effect.fixed_event",
    "trigger.event.counter_qualified_zone_change",
    "trigger.event.normalized_zone_change",
    "trigger.event.qualified_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.composition.destination_result",
)

_EXPECTED_ARRIVALS_REF = "$context." + DEATH_BATTLEFIELD_ARRIVALS
_ALLOWED_EFFECT_KEYS = frozenset({"op", "controller", FIELD})
_ALLOWED_SPEC_KEYS = frozenset({
    "schema_version",
    "destination",
    "controller_policy",
    "timing",
    "required_counter",
    "arrivals",
})
_DISALLOWED_COVERAGE = frozenset({"one_or_more_event_batch", "intervening_condition"})


def _valid_player_id(value: Any) -> bool:
    return type(value) is str and bool(value.strip())


def graveyard_logical_object_id(base_oid: str, gy_zcc: int) -> str:
    """Build a CR 400.7 graveyard identity ``f'{base_oid}@{gy_zcc}'`` (rejects LKI ``@0``)."""
    if type(base_oid) is not str or not base_oid.strip():
        raise ValueError("base_oid must be a nonempty string")
    if "@" in base_oid:
        base_oid = base_oid.split("@", 1)[0]
    if not base_oid.strip():
        raise ValueError("base_oid prefix must be nonempty")
    if type(gy_zcc) is not int or gy_zcc <= 0:
        raise ValueError(
            "Graveyard CR 400.7 zone_change_counter must be a positive int (never battlefield LKI @0)"
        )
    return f"{base_oid}@{gy_zcc}"


def controlled_plus_one_counter_death_condition() -> dict[str, Any]:
    """Return the exact parser condition for a controlled creature with a +1/+1 counter dying."""
    return {
        "all": [
            {"field": "types", "op": "contains_any", "value": ["creature"]},
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "counter_names", "op": "contains_any", "value": [REQUIRED_COUNTER_KIND]},
        ]
    }


def _canonical_spec() -> dict[str, Any]:
    return {
        "schema_version": VERSION,
        "destination": "battlefield",
        "controller_policy": "trigger_controller",
        "timing": "next_end_step",
        "required_counter": REQUIRED_COUNTER_KIND,
        "arrivals": _EXPECTED_ARRIVALS_REF,
    }


def countered_death_return_effect(*, controller: str = "$controller") -> dict[str, Any]:
    """Build the closed trigger effect scheduling delayed return under ``controller``."""
    return {
        "op": OPERATION,
        "controller": controller,
        FIELD: _canonical_spec(),
    }


def is_countered_death_return_effect(effect: Any) -> bool:
    """Return True if ``effect`` claims this closed delayed-return shape."""
    return isinstance(effect, Mapping) and (
        effect.get("op") in {OPERATION, DELAYED_OPERATION} or FIELD in effect
    )


def _validate_spec(spec: Any) -> dict[str, Any]:
    if not isinstance(spec, Mapping) or set(spec) != _ALLOWED_SPEC_KEYS:
        raise ValueError("Countered-death return spec has a closed schema")
    if type(spec.get("schema_version")) is not int or spec["schema_version"] != VERSION:
        raise ValueError("Countered-death return spec requires schema_version == 1")
    if spec.get("destination") != "battlefield":
        raise ValueError("Countered-death return destination must be battlefield")
    if spec.get("controller_policy") != "trigger_controller":
        raise ValueError("Countered-death return controller_policy must be trigger_controller")
    if spec.get("timing") != "next_end_step":
        raise ValueError("Countered-death return timing must be next_end_step")
    if spec.get("required_counter") != REQUIRED_COUNTER_KIND:
        raise ValueError("Countered-death return must require +1/+1 counter")
    if spec.get("arrivals") != _EXPECTED_ARRIVALS_REF:
        raise ValueError("Countered-death return must bind $context.death_battlefield_arrivals")
    return _canonical_spec()


def countered_death_return_node_capabilities(
    *,
    effects: Sequence[Any],
    target_schema: Any,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return trusted reused capability dependencies for the closed effect shape."""
    mechanics = frozenset(mechanic_ids)
    marked = MECHANIC in mechanics or any(
        is_countered_death_return_effect(e) for e in effects
    )
    if not marked:
        return ()
    if target_schema is not None or len(effects) != 1:
        return ()
    if _DISALLOWED_COVERAGE & mechanics:
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping) or set(effect) != _ALLOWED_EFFECT_KEYS:
        return ()
    if effect.get("op") != OPERATION or effect.get("controller") != "$controller":
        return ()
    try:
        _validate_spec(effect.get(FIELD))
    except (TypeError, ValueError):
        return ()
    return REUSED_DEPENDENCIES


def countered_death_return_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a compiled trigger program and return its reused trusted dependencies."""
    marked = (
        MECHANIC in getattr(program, "coverage", ())
        or contains_nested_key(
            (program.effects, getattr(program, "target_schema", None), getattr(program, "handlers", ())),
            FIELD,
        )
        or any(
            is_countered_death_return_effect(e)
            for e in nested_effects((program.effects, getattr(program, "handlers", ())))
        )
    )
    if not marked:
        return ()
    required = countered_death_return_node_capabilities(
        effects=program.effects,
        target_schema=program.target_schema,
        mechanic_ids=program.coverage,
    )
    if (
        not required
        or (program.event, program.active_zone) != (EVENT, ACTIVE_ZONE)
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "handlers", ())
    ):
        return ()
    return required


@dataclass(frozen=True, slots=True)
class DelayedControllerReturnRecord:
    """One-shot delayed trigger record returning pinned graveyard cards under trigger controller."""

    schema_version: int
    trigger_id: str
    trigger_controller: str
    arrivals: tuple[DeathBattlefieldArrival, ...]
    event_kind: str = DELAYED_OPERATION
    phase: str = "ending"
    step: str = "end_step"
    once: bool = True
    consumed: bool = False

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != VERSION:
            raise ValueError("Delayed controller return requires schema_version == 1")
        if not _valid_player_id(self.trigger_id) or not _valid_player_id(self.trigger_controller):
            raise ValueError("Delayed controller return requires valid trigger_id and trigger_controller")
        if (self.phase, self.step) != ("ending", "end_step"):
            raise ValueError("Delayed controller return must fire at ending/end_step")
        if type(self.once) is not bool or not self.once:
            raise ValueError("Delayed controller return must be one-shot")
        if type(self.consumed) is not bool:
            raise ValueError("Delayed controller return consumed flag must be a bool")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "trigger_id": self.trigger_id,
            "trigger_controller": self.trigger_controller,
            "arrivals": [a.to_dict() for a in self.arrivals],
            "event_kind": self.event_kind,
            "phase": self.phase,
            "step": self.step,
            "once": self.once,
            "consumed": self.consumed,
        }

    @classmethod
    def from_dict(cls, value: Any) -> DelayedControllerReturnRecord:
        if not isinstance(value, Mapping):
            raise ValueError("Delayed controller return record must be a mapping")
        expected = {
            "schema_version",
            "trigger_id",
            "trigger_controller",
            "arrivals",
            "event_kind",
            "phase",
            "step",
            "once",
            "consumed",
        }
        if set(value) != expected:
            raise ValueError("Delayed controller return record has a closed schema")
        arrivals = decode_death_battlefield_arrivals(value["arrivals"])
        return cls(
            schema_version=value["schema_version"],
            trigger_id=value["trigger_id"],
            trigger_controller=value["trigger_controller"],
            arrivals=arrivals,
            event_kind=value["event_kind"],
            phase=value["phase"],
            step=value["step"],
            once=value["once"],
            consumed=value["consumed"],
        )


def death_qualifies_for_delayed_return(
    occurrence: Mapping[str, Any],
    *,
    source_controller: str,
) -> bool:
    """Return True iff the dying permanent was a controlled creature with >= 1 +1/+1 counter."""
    if not isinstance(occurrence, Mapping):
        return False
    if occurrence.get("previous_controller") != source_controller:
        return False
    types = {str(t).casefold() for t in occurrence.get("previous_types", ())}
    if "creature" not in types:
        return False
    counters = occurrence.get("previous_counters")
    if isinstance(counters, Mapping):
        return int(counters.get(REQUIRED_COUNTER_KIND, 0)) >= 1
    counter_names = occurrence.get("counter_names")
    if isinstance(counter_names, (list, tuple, set, frozenset)):
        return REQUIRED_COUNTER_KIND in counter_names
    return False


def _extract_graveyard_entries(host: Any, ctx: Mapping[str, Any]) -> tuple[dict[str, Any], ...]:
    """Extract CR 400.7 graveyard arrival entries with ``f'{base_oid}@{gy_zcc}'`` identities."""
    entries: list[dict[str, Any]] = []
    cards = getattr(getattr(host, "state", None), "cards", None)
    raw_arrivals = ctx.get(DEATH_BATTLEFIELD_ARRIVALS)
    if raw_arrivals is not None:
        for row in decode_death_battlefield_arrivals(raw_arrivals):
            card = cards.get(row.object_id) if isinstance(cards, Mapping) else None
            base_oid = row.object_id
            if card is not None and isinstance(getattr(card, "logical_object_id", None), str):
                base_oid = card.logical_object_id.split("@", 1)[0]
            if row.zone_change_counter <= 0:
                continue
            entries.append({
                "object_id": row.object_id,
                "reference": row.reference,
                "zone_change_counter": row.zone_change_counter,
                "owner": row.owner,
                "expected_logical_object_id": graveyard_logical_object_id(base_oid, row.zone_change_counter),
            })
        return tuple(entries)
    if ctx.get("token") is True:
        return ()
    gy_zcc = ctx.get("card_zone_change_counter")
    card_ref = ctx.get("card")
    owner = ctx.get("owner")
    obj_id = ctx.get("object_id") or ctx.get("card_object_id")
    card = None
    if isinstance(cards, Mapping):
        if isinstance(obj_id, str) and obj_id in cards:
            card = cards[obj_id]
        elif isinstance(card_ref, str) and card_ref:
            card = next((c for c in cards.values() if getattr(c, "ref", None) == card_ref), None)
    if card is not None:
        if getattr(card, "object_kind", "card") != "card" or getattr(card, "token", False):
            return ()
        obj_id = card.object_id
        card_ref = card.ref
        owner = card.owner
        if type(gy_zcc) is not int or gy_zcc <= 0:
            gy_zcc = getattr(card, "zone_change_counter", None)
    logical_id = ctx.get("card_logical_object_id") or ctx.get("logical_object_id") or ctx.get("source_logical_object_id")
    if isinstance(logical_id, str) and logical_id:
        base_oid = logical_id.split("@", 1)[0]
    elif isinstance(obj_id, str) and obj_id:
        base_oid = obj_id.split("@", 1)[0]
    else:
        return ()
    if (
        type(obj_id) is not str
        or not obj_id
        or type(card_ref) is not str
        or not card_ref
        or type(owner) is not str
        or not owner
        or type(gy_zcc) is not int
        or gy_zcc <= 0
    ):
        return ()
    return ({
        "object_id": obj_id,
        "reference": card_ref,
        "zone_change_counter": gy_zcc,
        "owner": owner,
        "expected_logical_object_id": graveyard_logical_object_id(base_oid, gy_zcc),
    },)


def bind_countered_death_return_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind exact CR 400.7 graveyard identities (``f'{base_oid}@{gy_zcc}'``) at resolution."""
    if not isinstance(raw_effect, Mapping):
        return None
    op = raw_effect.get("op")
    if op not in {OPERATION, DELAYED_OPERATION}:
        return None
    bound = dict(raw_effect)
    ctx = getattr(item, "context", None) or {}
    controller = getattr(item, "controller", None) or ctx.get("controller")
    if isinstance(controller, str) and controller and not controller.startswith("$"):
        bound["controller"] = controller
        bound["_controller"] = controller
    if op == OPERATION:
        entries = _extract_graveyard_entries(host, ctx)
        bound["bound_arrivals"] = [dict(e) for e in entries]
        src_oid = getattr(item, "source_object_id", None) or ctx.get("source_object_id")
        src_lid = ctx.get("source_logical_object_id")
        if isinstance(src_oid, str) and src_oid:
            bound["_source_object_id"] = src_oid
        if isinstance(src_lid, str) and src_lid:
            bound["_source_logical_object_id"] = src_lid
        if entries:
            bound["expected_logical_object_id"] = entries[0]["expected_logical_object_id"]
    return bound


def schedule_countered_death_return_on_host(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    reason: str = OPERATION,
) -> str | None:
    """Schedule a canonical one-shot delayed end-step return trigger on ``host``."""
    from ..trigger_processing import schedule_delayed_trigger

    del reason
    controller = str(effect.get("_controller") or effect.get("controller") or actor)
    if actor != controller:
        raise GameRuleError("Only the trigger controller may schedule delayed death return")
    if not _valid_player_id(controller) or controller not in getattr(host, "active_seats", (controller,)):
        return None
    raw_entries = effect.get("bound_arrivals") or ()
    entries = tuple(raw_entries) if isinstance(raw_entries, (list, tuple)) else ()
    validated: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, Mapping):
            raise GameRuleError("Malformed bound graveyard arrival entry")
        exp_lid = entry.get("expected_logical_object_id")
        gy_zcc = entry.get("zone_change_counter")
        if type(gy_zcc) is not int or gy_zcc <= 0:
            raise GameRuleError("Graveyard arrival requires positive zone_change_counter (not @0)")
        if type(exp_lid) is not str or not exp_lid.endswith(f"@{gy_zcc}"):
            raise GameRuleError("Graveyard arrival requires CR 400.7 f'{base_oid}@{gy_zcc}' identity")
        validated.append(dict(entry))
    if not validated:
        return None
    delayed_effect = {
        "op": DELAYED_OPERATION,
        "controller": controller,
        "_controller": controller,
        "bound_arrivals": validated,
        "expected_logical_object_id": validated[0]["expected_logical_object_id"],
        FIELD: _canonical_spec(),
    }
    trigger = schedule_delayed_trigger(
        host,
        controller=controller,
        label="Return that card to the battlefield under your control",
        event_kind="step.begin",
        condition=dict(_END_STEP),
        stack_template={"context": {"dynamic_effects": [delayed_effect]}},
        source_object_id=(
            effect.get("_source_object_id")
            if isinstance(effect.get("_source_object_id"), str)
            else None
        ),
        source_logical_object_id=(
            effect.get("_source_logical_object_id")
            if isinstance(effect.get("_source_logical_object_id"), str)
            else None
        ),
        referred_object_ids=[e["object_id"] for e in validated],
        once=True,
    )
    return str(getattr(trigger, "ref", ""))


def apply_countered_death_return_on_host(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    reason: str = DELAYED_OPERATION,
) -> tuple[str, ...]:
    """Return pinned graveyard cards to the battlefield under ``controller`` via ``ZoneTransitionOwner``."""
    from ..zone_transitions import ZoneTransitionOwner

    controller = str(effect.get("_controller") or effect.get("controller") or actor)
    if actor != controller:
        raise GameRuleError("Only the delayed trigger controller may resolve this return")
    if controller not in getattr(host, "active_seats", (controller,)):
        return ()
    raw_entries = effect.get("bound_arrivals") or ()
    if not isinstance(raw_entries, (list, tuple)) or not raw_entries:
        return ()
    cards_to_move = []
    seen_ids: set[str] = set()
    for entry in raw_entries:
        if not isinstance(entry, Mapping):
            continue
        oid = entry.get("object_id")
        gy_zcc = entry.get("zone_change_counter")
        exp_lid = entry.get("expected_logical_object_id")
        ref = entry.get("reference")
        if (
            type(oid) is not str
            or oid in seen_ids
            or type(gy_zcc) is not int
            or gy_zcc <= 0
            or type(exp_lid) is not str
            or not exp_lid.endswith(f"@{gy_zcc}")
        ):
            continue
        card = host.state.cards.get(oid)
        if (
            card is None
            or getattr(card, "zone", None) != "graveyard"
            or getattr(card, "object_kind", "card") != "card"
            or getattr(card, "token", False)
            or getattr(card, "zone_change_counter", None) != gy_zcc
            or getattr(card, "logical_object_id", None) != exp_lid
            or (ref is not None and getattr(card, "ref", None) != ref)
        ):
            continue
        eff_data = host._effective_card_data(card)
        if not (type_parts(str(eff_data.get("type_line") or ""))[0] & PERMANENT_CARD_TYPES):
            continue
        seen_ids.add(oid)
        cards_to_move.append(card)
    if not cards_to_move:
        return ()
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        tuple((card.object_id, ACTIVE_ZONE) for card in cards_to_move),
        reason=reason,
        destination_controllers={card.object_id: controller for card in cards_to_move},
        putting_players={card.object_id: controller for card in cards_to_move},
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
        aura_target_refs=effect.get("_aura_target_refs"),
    )
    return tuple(card.ref for card in moved if getattr(card, "zone", None) == ACTIVE_ZONE)


def execute_countered_death_return_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    """Unused placeholder: routed via ``DomainEffectIntent`` / ``damage_life_and_turns``."""
    raise TypeError(
        f"Unexpected extension intent for {OPERATION!r}: {type(intent).__name__}"
    )


OPS: frozenset[str] = frozenset({OPERATION, DELAYED_OPERATION})
INTENT_TYPES: tuple[type, ...] = ()
CHOICE_HANDLERS: tuple[Any, ...] = ()


def resolve_countered_death_return(
    state: Mapping[str, Any],
    *,
    trigger_controller: str,
    arrivals: Sequence[DeathBattlefieldArrival],
    trigger_id: str,
) -> dict[str, Any]:
    """Pure snapshot helper scheduling a one-shot delayed return under ``trigger_controller``."""
    if not _valid_player_id(trigger_controller):
        raise GameRuleError("trigger_controller must be a valid player id")
    next_state = thaw_value(state)
    record = DelayedControllerReturnRecord(
        schema_version=VERSION,
        trigger_id=trigger_id,
        trigger_controller=trigger_controller,
        arrivals=tuple(arrivals),
    )
    if record.arrivals:
        next_state.setdefault("delayed_triggers", []).append(record.to_dict())
    next_state.setdefault("events", []).append({
        "kind": f"{MECHANIC}.scheduled",
        "trigger_controller": trigger_controller,
        "return_scheduled": bool(record.arrivals),
        "trigger_id": trigger_id,
    })
    return next_state


def execute_delayed_controller_return_at_step(
    state: Mapping[str, Any],
    *,
    phase: str,
    step: str,
) -> dict[str, Any]:
    """Pure snapshot helper firing unconsumed delayed controller returns at end step."""
    next_state = thaw_value(state)
    if (phase, step) != ("ending", "end_step"):
        return next_state
    cards = next_state.get("cards", {})
    triggers = next_state.get("delayed_triggers", [])
    returned: list[str] = []
    updated: list[dict[str, Any]] = []
    for raw in triggers:
        if not isinstance(raw, Mapping) or raw.get("event_kind") != DELAYED_OPERATION:
            updated.append(thaw_value(raw))
            continue
        rec = DelayedControllerReturnRecord.from_dict(raw)
        if rec.consumed:
            updated.append(rec.to_dict())
            continue
        for arrival in rec.arrivals:
            card = cards.get(arrival.object_id)
            if (
                isinstance(card, dict)
                and card.get("zone") == "graveyard"
                and card.get("zone_change_counter") == arrival.zone_change_counter
                and card.get("reference") == arrival.reference
                and not card.get("token", False)
            ):
                card["zone"] = ACTIVE_ZONE
                card["controller"] = rec.trigger_controller
                card["zone_change_counter"] = int(card.get("zone_change_counter", 0)) + 1
                returned.append(arrival.object_id)
        updated.append(
            DelayedControllerReturnRecord(
                schema_version=rec.schema_version,
                trigger_id=rec.trigger_id,
                trigger_controller=rec.trigger_controller,
                arrivals=rec.arrivals,
                event_kind=rec.event_kind,
                phase=rec.phase,
                step=rec.step,
                once=rec.once,
                consumed=True,
            ).to_dict()
        )
    next_state["delayed_triggers"] = updated
    if returned:
        next_state.setdefault("events", []).append({
            "kind": f"{MECHANIC}.returned",
            "object_ids": returned,
        })
    return next_state


def match_printed_text(printed_text: str) -> bool:
    """Return True if ``printed_text`` contains the neutral countered-death return line."""
    if type(printed_text) is not str:
        return False
    target = (
        "whenever a creature you control with a +1/+1 counter on it dies, "
        "return that card to the battlefield under your control "
        "at the beginning of the next end step."
    )
    return target in " ".join(printed_text.casefold().split())
