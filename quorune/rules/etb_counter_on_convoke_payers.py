"""Neutral CR 122.1 / CR 400.7 / CR 603.2 / CR 702.51 owner for ETB counters on convoke payers.

Handles clauses of the form:
    "When this creature enters, put a +1/+1 counter on each creature that convoked it."

Carries the immutable convoke payment receipt (``PaidConvokePayers``) from the
original cast spell on the stack to the entering permanent incarnation
(``PermanentConvokePayers``), and snapshots it onto each ``permanent.enter.self``
trigger stack item so that:
- only creatures whose tap cost was committed via ``convoke_payment`` on the
  original spell receive counters (not unconvoked creatures, not non-convoke
  tap costs, not the entering permanent itself),
- spell copies never inherit the original spell's convoke payers,
- flicker / bounce / reanimation / recast never inherit stale payers (zone
  departure clears annotations and receipts pin ``logical_object_id``),
- convoking creatures that leave the battlefield before the trigger resolves
  do not receive counters (CR 400.7), while surviving convokers still do
  even if they untapped or changed controller,
- if the entering permanent leaves the battlefield before its ETB trigger
  resolves, the trigger retains the committed payer snapshot and still places
  counters on surviving convoking creatures,
- doubled ETB triggers read the permanent annotation non-destructively and
  each place a counter on every surviving convoking creature.

Reuses existing trusted capabilities only (0 new capabilities):
- casting.payment.convoke
- counter.producer.fixed_effect
- trigger.effect.fixed_event
- trigger.event.normalized_zone_change
- trigger.placement.apnap
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..continuous_effect_model import ContinuousObjectIdentity
from ..convoke import ConvokePaymentPlan
from ..counter_placement import CounterPlacementError, place_counters_on_refs
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value


FIELD = "etb_counter_on_convoke_payers_version"
VERSION = 1

OPERATION = "put_counters_on_convoke_payers"
TEMPLATE_ID = "etb-counter-on-convoke-payers-v1"
MECHANIC = "etb-counter-on-convoke-payers"

ACTIVE_ZONE = "battlefield"
EVENT = "permanent.enter.self"

PAID_CONVOKE_PAYERS_FIELD = "paid_convoke_payers"
PERMANENT_CONVOKE_PAYERS_FIELD = "committed_convoke_payers"
TRIGGER_CONVOKE_PAYERS_KEY = "etb_convoke_payers_snapshot"

SUPPORTED_COUNTER_NAMES: tuple[str, ...] = ("+1/+1",)

DEPENDENCIES: tuple[str, ...] = (
    "casting.payment.convoke",
    "counter.producer.fixed_effect",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-122-counters",
    "cr-603-handling-triggered-abilities",
    "cr-702-51-convoke",
    "trigger-event-normalized-zone-change",
    MECHANIC,
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, "counter_name", "amount"})
_ALLOWED_OPTIONAL_FIELDS = frozenset({
    "reason",
    "_stack_ref",
    "_source_ref",
    "_runtime_source",
    "_convoke_payers_bound",
    "_convoke_payers",
    "_replacement_selections",
    "replacement_selections",
})


def _require_nonempty_str(value: Any, label: str) -> str:
    if type(value) is not str or not value:
        raise ValueError(f"{label} must be a nonempty string")
    return value


@dataclass(frozen=True, slots=True)
class ConvokerObjectIdentity:
    """Immutable identity of one creature incarnation tapped to pay convoke."""

    object_id: str
    logical_object_id: str
    ref: str

    def __post_init__(self) -> None:
        _require_nonempty_str(self.object_id, "Convoker object_id")
        _require_nonempty_str(self.logical_object_id, "Convoker logical_object_id")
        _require_nonempty_str(self.ref, "Convoker ref")

    def to_dict(self) -> dict[str, Any]:
        return {
            "object_id": self.object_id,
            "logical_object_id": self.logical_object_id,
            "ref": self.ref,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ConvokerObjectIdentity":
        if not isinstance(value, Mapping) or set(value) != {
            "object_id",
            "logical_object_id",
            "ref",
        }:
            raise ValueError("ConvokerObjectIdentity requires exact keys object_id, logical_object_id, ref")
        return cls(
            object_id=value["object_id"],
            logical_object_id=value["logical_object_id"],
            ref=value["ref"],
        )

    @classmethod
    def decode_batch(cls, raw_rows: Sequence[Any]) -> tuple["ConvokerObjectIdentity", ...]:
        if not isinstance(raw_rows, (list, tuple)) or not raw_rows:
            raise ValueError("Convoker identity list must be a nonempty sequence")
        rows = tuple(cls.from_dict(row) for row in raw_rows)
        if (
            len({row.object_id for row in rows}) != len(rows)
            or len({row.logical_object_id for row in rows}) != len(rows)
            or len({row.ref for row in rows}) != len(rows)
        ):
            raise ValueError("Convoker identity list cannot contain duplicate creatures")
        return rows

    def matches_battlefield_card(self, card: Any) -> bool:
        """Return True iff ``card`` is still the exact phased-in battlefield incarnation."""
        return (
            card is not None
            and getattr(card, "zone", None) == "battlefield"
            and getattr(card, "object_id", None) == self.object_id
            and getattr(card, "logical_object_id", None) == self.logical_object_id
            and not getattr(card, "phased_out", False)
        )


@dataclass(frozen=True, slots=True)
class PaidConvokePayers:
    """Immutable receipt binding committed convoke payer incarnations to a stack spell."""

    spell: ContinuousObjectIdentity
    payers: tuple[ConvokerObjectIdentity, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.spell, ContinuousObjectIdentity):
            raise ValueError("PaidConvokePayers spell must be a ContinuousObjectIdentity")
        if not isinstance(self.payers, tuple) or not self.payers:
            raise ValueError("PaidConvokePayers requires at least one convoking creature")
        if any(not isinstance(row, ConvokerObjectIdentity) for row in self.payers):
            raise ValueError("PaidConvokePayers entries must be ConvokerObjectIdentity values")
        if any(row.object_id == self.spell.object_id for row in self.payers):
            raise ValueError("A spell cannot convoke itself")
        ConvokerObjectIdentity.decode_batch([row.to_dict() for row in self.payers])

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "spell": self.spell.to_dict(),
            "payers": [row.to_dict() for row in self.payers],
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "PaidConvokePayers":
        if (
            not isinstance(value, Mapping)
            or set(value) != {"schema_version", "spell", "payers"}
            or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
        ):
            raise ValueError("PaidConvokePayers requires a closed schema_version=1 mapping")
        return cls(
            spell=ContinuousObjectIdentity.from_dict(value["spell"]),
            payers=ConvokerObjectIdentity.decode_batch(value["payers"]),
        )


@dataclass(frozen=True, slots=True)
class PermanentConvokePayers:
    """Immutable receipt binding committed convoke payers to an entering permanent incarnation."""

    permanent: ContinuousObjectIdentity
    payers: tuple[ConvokerObjectIdentity, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.permanent, ContinuousObjectIdentity):
            raise ValueError("PermanentConvokePayers permanent must be a ContinuousObjectIdentity")
        if not isinstance(self.payers, tuple) or not self.payers:
            raise ValueError("PermanentConvokePayers requires at least one convoking creature")
        if any(not isinstance(row, ConvokerObjectIdentity) for row in self.payers):
            raise ValueError("PermanentConvokePayers entries must be ConvokerObjectIdentity values")
        if any(row.object_id == self.permanent.object_id for row in self.payers):
            raise ValueError("A permanent cannot have convoked itself")
        ConvokerObjectIdentity.decode_batch([row.to_dict() for row in self.payers])

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "permanent": self.permanent.to_dict(),
            "payers": [row.to_dict() for row in self.payers],
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "PermanentConvokePayers":
        if (
            not isinstance(value, Mapping)
            or set(value) != {"schema_version", "permanent", "payers"}
            or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
        ):
            raise ValueError("PermanentConvokePayers requires a closed schema_version=1 mapping")
        return cls(
            permanent=ContinuousObjectIdentity.from_dict(value["permanent"]),
            payers=ConvokerObjectIdentity.decode_batch(value["payers"]),
        )


def etb_counter_on_convoke_payers_effect(
    *,
    counter_name: str = "+1/+1",
    amount: int = 1,
) -> dict[str, Any]:
    """Construct the closed effect payload for placing counters on convoking creatures."""
    if counter_name not in SUPPORTED_COUNTER_NAMES:
        raise ValueError(f"Unsupported counter name: {counter_name!r}")
    if type(amount) is not int or amount != 1:
        raise ValueError(f"Unsupported convoke-payer counter amount: {amount!r}")
    return {
        "op": OPERATION,
        FIELD: VERSION,
        "counter_name": counter_name,
        "amount": amount,
    }


def validate_effect_dict(effect: Mapping[str, Any]) -> dict[str, Any]:
    """Validate the closed effect schema (ignoring engine-bound runtime fields)."""
    if not isinstance(effect, Mapping):
        raise ValueError("Convoke-payers counter effect must be a mapping")
    unknown = set(effect) - _ALLOWED_EFFECT_KEYS - _ALLOWED_OPTIONAL_FIELDS
    if unknown:
        raise ValueError(f"Unexpected fields in convoke-payers counter effect: {sorted(unknown)!r}")
    if effect.get("op") != OPERATION:
        raise ValueError(f"Expected operation {OPERATION!r}, got {effect.get('op')!r}")
    if type(effect.get(FIELD)) is not int or effect.get(FIELD) != VERSION:
        raise ValueError(f"Expected {FIELD} == {VERSION}, got {effect.get(FIELD)!r}")
    counter_name = effect.get("counter_name")
    if counter_name not in SUPPORTED_COUNTER_NAMES:
        raise ValueError(f"Unsupported counter name: {counter_name!r}")
    amount = effect.get("amount")
    if type(amount) is not int or amount != 1:
        raise ValueError(f"Unsupported convoke-payer counter amount: {amount!r}")
    return {
        "op": OPERATION,
        FIELD: VERSION,
        "counter_name": counter_name,
        "amount": amount,
    }


def etb_counter_on_convoke_payers_node_capabilities(
    *,
    effects: Sequence[Any],
    target_schema: Any = None,
    cost_schema: Any = None,
    active_zone: str | None = ACTIVE_ZONE,
    event: str | None = EVENT,
    event_condition: Any = None,
) -> tuple[str, ...]:
    """Return existing trusted capability dependencies for a valid compiled node."""
    if (
        cost_schema is not None
        or target_schema is not None
        or active_zone != ACTIVE_ZONE
        or event != EVENT
        or event_condition is not None
        or len(effects) != 1
    ):
        return ()
    try:
        validate_effect_dict(thaw_value(effects[0]))
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def etb_counter_on_convoke_payers_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a bound CardProgram and return its exact trusted dependencies."""
    required = etb_counter_on_convoke_payers_node_capabilities(
        effects=getattr(program, "effects", ()),
        target_schema=getattr(program, "target_schema", None),
        cost_schema=getattr(program, "cost_schema", None),
        active_zone=getattr(program, "active_zone", None),
        event=getattr(program, "event", None),
        event_condition=getattr(program, "event_condition", None),
    )
    if not required:
        raise ValueError("Invalid etb-counter-on-convoke-payers program shape")
    supplied = set(getattr(program, "capability_dependencies", ()) or ())
    if not set(required) <= supplied:
        raise ValueError("etb-counter-on-convoke-payers program is missing required capabilities")
    if getattr(program, "handlers", ()):
        raise ValueError("etb-counter-on-convoke-payers trigger cannot carry extra handlers")
    coverage = tuple(getattr(program, "coverage", ()) or ())
    if MECHANIC not in coverage:
        raise ValueError("etb-counter-on-convoke-payers program is missing mechanic coverage")
    return required


def uses_etb_counter_on_convoke_payers(program: Any) -> bool:
    """Return True iff ``program`` is a valid trigger using this mechanic."""
    if program is None:
        return False
    effects = getattr(program, "effects", ()) or ()
    if len(effects) != 1 or not isinstance(effects[0], Mapping) or FIELD not in effects[0]:
        return False
    return bool(
        etb_counter_on_convoke_payers_node_capabilities(
            effects=effects,
            target_schema=getattr(program, "target_schema", None),
            cost_schema=getattr(program, "cost_schema", None),
            active_zone=getattr(program, "active_zone", None),
            event=getattr(program, "event", None),
            event_condition=getattr(program, "event_condition", None),
        )
    )


def _oracle_uses_etb_counter_on_convoke_payers(host: Any, oracle_id: str | None) -> bool:
    if not oracle_id or getattr(host, "semantics", None) is None:
        return False
    return any(
        uses_etb_counter_on_convoke_payers(program)
        for program in host.semantics.programs_for_oracle(oracle_id)
    )


def bind_paid_convoke_payers(
    host: Any,
    item: Any,
    card: Any,
    selected_option: Mapping[str, Any] | None,
    committed_taps: Sequence[Any],
    controller: str,
) -> None:
    """Bind actually committed convoke payer identities onto an original paid spell.

    Strictly scoped to spells whose oracle compiles a trigger using this
    mechanic so unrelated convoke spells see zero context/hash changes.
    """
    if not isinstance(selected_option, Mapping):
        return
    raw_plan = selected_option.get("convoke_payment")
    if raw_plan is None:
        return
    if getattr(item, "kind", None) != "spell" or getattr(card, "is_spell_copy", False):
        return
    if not _oracle_uses_etb_counter_on_convoke_payers(host, getattr(card, "oracle_id", None)):
        return
    if (
        getattr(item, "card_object_id", None) != card.object_id
        or getattr(card, "zone", None) != "stack"
        or PAID_CONVOKE_PAYERS_FIELD in item.context
    ):
        raise GameRuleError("Only the original paid spell can bind its convoke payers")
    plan = ConvokePaymentPlan.from_dict(raw_plan)
    if not plan.contributions:
        return
    by_ref = {tapped.ref: tapped for tapped in committed_taps}
    payers: list[ConvokerObjectIdentity] = []
    seen_refs: set[str] = set()
    for contribution in plan.contributions:
        chosen = contribution.candidate
        if chosen.ref in seen_refs:
            raise GameRuleError("A creature cannot appear twice in one convoke payer receipt")
        seen_refs.add(chosen.ref)
        tapped = by_ref.get(chosen.ref)
        if (
            tapped is None
            or getattr(tapped, "zone", None) != "battlefield"
            or getattr(tapped, "object_id", None) != chosen.object_id
            or getattr(tapped, "logical_object_id", None) != chosen.logical_object_id
            or getattr(tapped, "controller", None) != controller
            or not bool(getattr(tapped, "tapped", False))
            or bool(getattr(tapped, "phased_out", False))
        ):
            raise GameRuleError("Convoke payment did not commit the original creature incarnation")
        if tapped.object_id == card.object_id:
            raise GameRuleError("A spell cannot convoke itself")
        payers.append(
            ConvokerObjectIdentity(
                object_id=tapped.object_id,
                logical_object_id=tapped.logical_object_id,
                ref=tapped.ref,
            )
        )
    receipt = PaidConvokePayers(
        spell=ContinuousObjectIdentity(card.object_id, card.logical_object_id),
        payers=tuple(payers),
    )
    item.context[PAID_CONVOKE_PAYERS_FIELD] = receipt.to_dict()


def mark_resolving_convoke_payers(host: Any, card: Any, item: Any) -> None:
    """Transfer a validated PaidConvokePayers receipt onto the resolving stack card."""
    del host
    if (
        PAID_CONVOKE_PAYERS_FIELD not in item.context
        or getattr(item, "kind", None) != "spell"
        or getattr(card, "is_spell_copy", False)
    ):
        return
    receipt = PaidConvokePayers.from_dict(item.context[PAID_CONVOKE_PAYERS_FIELD])
    if (
        card.zone != "stack"
        or getattr(item, "card_object_id", None) != card.object_id
        or receipt.spell != ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    ):
        raise GameRuleError("A resolving convoke payment lost its original spell incarnation")
    card.annotations[PAID_CONVOKE_PAYERS_FIELD] = receipt.to_dict()


def read_paid_convoke_payers(card: Any) -> PaidConvokePayers | None:
    """Read a validated PaidConvokePayers receipt from a stack card annotation."""
    if getattr(card, "zone", None) != "stack" or PAID_CONVOKE_PAYERS_FIELD not in card.annotations:
        return None
    return PaidConvokePayers.from_dict(card.annotations[PAID_CONVOKE_PAYERS_FIELD])


def commit_convoke_payers_entry(
    host: Any,
    card: Any,
    departure: Any,
) -> tuple[ConvokerObjectIdentity, ...]:
    """Commit validated convoke payers onto the entering permanent incarnation."""
    del host
    fact = getattr(departure, "paid_convoke_payers", None)
    if fact is None or getattr(card, "zone", None) != "battlefield":
        return ()
    if not isinstance(fact, PaidConvokePayers):
        fact = PaidConvokePayers.from_dict(fact)
    if (
        departure.origin != "stack"
        or fact.spell.object_id != card.object_id
        or fact.spell.logical_object_id != departure.logical_object_id
    ):
        raise GameRuleError("The convoke payers receipt requires the original spell's successful entry")
    committed = PermanentConvokePayers(
        permanent=ContinuousObjectIdentity(card.object_id, card.logical_object_id),
        payers=fact.payers,
    )
    card.annotations[PERMANENT_CONVOKE_PAYERS_FIELD] = committed.to_dict()
    return committed.payers


def capture_etb_convoke_payers_context(
    source: Any,
    program: Any,
    event: str,
    occurrence_context: Any = None,
) -> dict[str, Any]:
    """Snapshot the entering permanent's convoke payers onto its ETB trigger context.

    Non-destructive so doubled ETB triggers each receive the full payer list,
    and captured at trigger time so source departure before resolution retains LKI.
    """
    del occurrence_context
    if event not in {EVENT, "permanent.enter"} or not uses_etb_counter_on_convoke_payers(program):
        return {}
    annotations = getattr(source, "annotations", None)
    if not isinstance(annotations, Mapping) or PERMANENT_CONVOKE_PAYERS_FIELD not in annotations:
        return {}
    committed = PermanentConvokePayers.from_dict(annotations[PERMANENT_CONVOKE_PAYERS_FIELD])
    expected_permanent = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
    if committed.permanent != expected_permanent:
        raise GameRuleError("Committed convoke payers lost their entering permanent incarnation")
    return {TRIGGER_CONVOKE_PAYERS_KEY: committed.to_dict()}


def _require_current_resolving_item(host: Any, stack_ref: str | None) -> Any:
    if type(stack_ref) is not str or not stack_ref:
        raise ValueError("Convoke-payers trigger requires a resolving stack reference")
    for item in host.state.stack:
        if item.ref == stack_ref:
            return item
    raise ValueError(f"Convoke-payers trigger lost its resolving stack item {stack_ref!r}")


def bind_etb_counter_on_convoke_payers(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind the resolving trigger's committed convoke-payer snapshot and source ref."""
    if raw_effect.get("_convoke_payers_bound") is True and "_stack_ref" in raw_effect:
        return dict(raw_effect)
    spec = validate_effect_dict(raw_effect)
    context = getattr(item, "context", None) or {}
    raw_payers = context.get(TRIGGER_CONVOKE_PAYERS_KEY)
    payers_payload = None
    if raw_payers is not None:
        committed = PermanentConvokePayers.from_dict(raw_payers)
        payers_payload = committed.to_dict()
    source_ref = None
    source_object_id = getattr(item, "source_object_id", None)
    if type(source_object_id) is str and source_object_id:
        source_card = host.state.cards.get(source_object_id)
        if source_card is not None:
            source_ref = str(source_card.ref)
    if not source_ref:
        raw_source_ref = getattr(item, "source_ref", None)
        if type(raw_source_ref) is str and raw_source_ref:
            source_ref = raw_source_ref
    return {
        **spec,
        "_stack_ref": str(item.ref),
        "_source_ref": source_ref,
        "_convoke_payers_bound": True,
        "_convoke_payers": payers_payload,
    }


def execute_etb_counter_on_convoke_payers_effect(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str = OPERATION,
    reason: str = "",
) -> dict[str, Any]:
    """Place counters simultaneously on each surviving creature incarnation that convoked the spell."""
    if operation != OPERATION:
        raise GameRuleError(f"Unexpected operation for convoke-payers counter placement: {operation!r}")
    spec = validate_effect_dict(effect)
    if effect.get("_convoke_payers_bound") is not True:
        raise GameRuleError("Convoke-payers counter placement requires a bound trigger effect")
    stack_ref = effect.get("_stack_ref")
    item = _require_current_resolving_item(host, stack_ref)
    if item.controller != actor:
        raise GameRuleError("Convoke-payers counter placement controller mismatch")
    raw_payers = effect.get("_convoke_payers")
    if raw_payers is None:
        return {"placed": False, "count": 0, "refs": (), "reason": "no_convokers"}
    committed = PermanentConvokePayers.from_dict(raw_payers)
    live_cards = [
        card
        for identity in committed.payers
        for card in (host.state.cards.get(identity.object_id),)
        if identity.matches_battlefield_card(card)
    ]
    if not live_cards:
        return {"placed": False, "count": 0, "refs": (), "reason": "no_live_convokers"}
    replacement_selections = tuple(
        effect.get("_replacement_selections") or effect.get("replacement_selections") or ()
    )
    source_ref = effect.get("_source_ref")
    if source_ref is not None and (type(source_ref) is not str or not source_ref):
        source_ref = None
    try:
        results = place_counters_on_refs(
            host,
            actor=actor,
            object_refs=tuple(card.ref for card in live_cards),
            counter_name=spec["counter_name"],
            amount=spec["amount"],
            selections=replacement_selections,
            reason=reason or "Put a +1/+1 counter on each creature that convoked this spell",
            source_ref=source_ref,
        )
    except CounterPlacementError as exc:
        raise GameRuleError(str(exc)) from exc
    return {
        "placed": bool(results),
        "count": len(results),
        "refs": tuple(host.state.cards[result.object_id].ref for result in results),
    }


__all__ = [
    "ACTIVE_ZONE",
    "CORE_MECHANICS",
    "ConvokerObjectIdentity",
    "DEPENDENCIES",
    "EVENT",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "PAID_CONVOKE_PAYERS_FIELD",
    "PERMANENT_CONVOKE_PAYERS_FIELD",
    "PaidConvokePayers",
    "PermanentConvokePayers",
    "SUPPORTED_COUNTER_NAMES",
    "TEMPLATE_ID",
    "TRIGGER_CONVOKE_PAYERS_KEY",
    "VERSION",
    "bind_etb_counter_on_convoke_payers",
    "bind_paid_convoke_payers",
    "capture_etb_convoke_payers_context",
    "commit_convoke_payers_entry",
    "etb_counter_on_convoke_payers_effect",
    "etb_counter_on_convoke_payers_node_capabilities",
    "etb_counter_on_convoke_payers_runtime_dependencies",
    "execute_etb_counter_on_convoke_payers_effect",
    "mark_resolving_convoke_payers",
    "read_paid_convoke_payers",
    "uses_etb_counter_on_convoke_payers",
    "validate_effect_dict",
]
