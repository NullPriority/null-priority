"""Neutral runtime and capability owner for ETB damage-and-tap matching permanents.

CR 120.3, 603.2, 603.3a, 608.2, 701.21a, 704.3:
"When this creature enters, it deals <N> damage to each creature [with/without
<keyword>] [your opponents control / you control]. Tap those creatures."

Key invariants:
- Reuses existing trusted capabilities only (0 new capabilities):
  ``damage.amount.positive``, ``permanent.tap.effect``,
  ``trigger.effect.fixed_event``, ``trigger.event.normalized_zone_change``,
  and ``trigger.placement.apnap``.
- Evaluates the matching permanent set at resolution time against effective
  characteristics (``host._effective_card_data`` and ``host._type_parts``) so
  animated permanents and granted/lost keywords are honored accurately.
- Deals damage simultaneously via ``damage_proposal`` + ``resolve_damage_batch``
  so protection, prevention, replacement effects, deathtouch, lifelink,
  wither, and infect all flow through the canonical damage pipeline.
- Taps every matched permanent that is still on the battlefield without
  checking state-based actions in between (CR 608.2, 704.3), including
  creatures dealt lethal damage or creatures whose damage was prevented.
- Dispatches simultaneous tap-state events via ``dispatch_tap_state_group``
  only for permanents that transitioned from untapped to tapped (CR 701.21a).
- Resolves damage source identity strictly from ``_runtime_source`` (falling
  back to ``stack_ref`` when the physical object has changed zones under
  CR 400.7 so Last Known Information is preserved).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..damage import DamageError, damage_proposal, resolve_damage_batch
from ..damage_source import DamageSourceSnapshot
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..tap_state import dispatch_tap_state_group, set_permanent_tapped
from ..team import TeamLedger
from .dependency_validators import validate_effect_field_trigger_program
from .effect_shape_walkers import nested_effects


FIELD = "etb_damage_and_tap_matching_version"
VERSION = 1
SPEC_FIELD = "etb_damage_and_tap_matching"
OPERATION = "etb_damage_and_tap_matching_permanents"
TEMPLATE = "etb-damage-and-tap-matching-v1"
MECHANIC = "etb-damage-and-tap-matching"

EVENT = "permanent.enter.self"
ACTIVE_ZONE = "battlefield"

# Literal tuple of existing trusted capabilities only (0 new capabilities;
# avoids circular imports with semantic_runtime.effect_handlers).
DEPENDENCIES: tuple[str, ...] = (
    "damage.amount.positive",
    "permanent.tap.effect",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-120-damage",
    "cr-603-handling-triggered-abilities",
    "cr-701-21-tap",
    MECHANIC,
)

SUPPORTED_SCOPES: frozenset[str] = frozenset(
    {"opponents_control", "you_control", "all"}
)
SUPPORTED_PERMANENT_TYPES: frozenset[str] = frozenset({"creature"})
SUPPORTED_KEYWORDS: frozenset[str] = frozenset(
    {
        "deathtouch",
        "defender",
        "double strike",
        "first strike",
        "flying",
        "haste",
        "hexproof",
        "indestructible",
        "lifelink",
        "menace",
        "reach",
        "shroud",
        "trample",
        "vigilance",
    }
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset(
    {
        "controller",
        "amount",
        "permanent_type",
        "scope",
        "required_keywords",
        "excluded_keywords",
        "tap_matched",
    }
)


def _normalize_keywords(raw: Any, *, field_name: str) -> tuple[str, ...]:
    if not isinstance(raw, (list, tuple)):
        raise ValueError(f"{field_name} must be a list or tuple of keyword names")
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if type(item) is not str:
            raise ValueError(f"{field_name} entries must be strings")
        normalized = " ".join(item.strip().casefold().split())
        if normalized not in SUPPORTED_KEYWORDS:
            raise ValueError(f"Unsupported keyword in {field_name}: {item!r}")
        if normalized in seen:
            raise ValueError(f"Duplicate keyword in {field_name}: {item!r}")
        seen.add(normalized)
        out.append(normalized)
    return tuple(sorted(out))


@dataclass(frozen=True, slots=True)
class EtbDamageAndTapMatchingSpec:
    """Closed spec for ETB damage to matching permanents followed by tapping them."""

    amount: int
    scope: str = "opponents_control"
    permanent_type: str = "creature"
    required_keywords: tuple[str, ...] = ()
    excluded_keywords: tuple[str, ...] = ()
    tap_matched: bool = True
    controller: str = "$controller"

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("controller must be a nonempty string")
        if type(self.amount) is not int or self.amount < 1:
            raise ValueError("amount must be a positive integer")
        if type(self.permanent_type) is not str:
            raise ValueError("permanent_type must be a string")
        ptype = self.permanent_type.strip().casefold()
        if ptype not in SUPPORTED_PERMANENT_TYPES:
            raise ValueError(f"Unsupported permanent_type: {self.permanent_type!r}")
        object.__setattr__(self, "permanent_type", ptype)
        if type(self.scope) is not str or self.scope not in SUPPORTED_SCOPES:
            raise ValueError(f"Unsupported scope: {self.scope!r}")
        req = _normalize_keywords(self.required_keywords, field_name="required_keywords")
        exc = _normalize_keywords(self.excluded_keywords, field_name="excluded_keywords")
        if set(req) & set(exc):
            raise ValueError("required_keywords and excluded_keywords must be disjoint")
        object.__setattr__(self, "required_keywords", req)
        object.__setattr__(self, "excluded_keywords", exc)
        if type(self.tap_matched) is not bool:
            raise ValueError("tap_matched must be a boolean")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "amount": self.amount,
            "permanent_type": self.permanent_type,
            "scope": self.scope,
            "required_keywords": list(self.required_keywords),
            "excluded_keywords": list(self.excluded_keywords),
            "tap_matched": self.tap_matched,
        }

    @classmethod
    def from_mapping(cls, raw: Any) -> EtbDamageAndTapMatchingSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("etb_damage_and_tap_matching spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping):
            raise ValueError("etb_damage_and_tap_matching spec must be a mapping")
        keys = set(data.keys())
        if keys != _ALLOWED_SPEC_KEYS:
            raise ValueError(
                f"etb_damage_and_tap_matching spec keys must be {sorted(_ALLOWED_SPEC_KEYS)}, got {sorted(keys)}"
            )
        req = data["required_keywords"]
        exc = data["excluded_keywords"]
        if not isinstance(req, list) or not isinstance(exc, list):
            raise ValueError("required_keywords and excluded_keywords must be lists")
        return cls(
            controller=data["controller"],
            amount=data["amount"],
            permanent_type=data["permanent_type"],
            scope=data["scope"],
            required_keywords=tuple(req),
            excluded_keywords=tuple(exc),
            tap_matched=data["tap_matched"],
        )


def event_condition() -> dict[str, Any]:
    """Return the canonical self-enter trigger condition."""
    return {"field": "card", "op": "eq", "value": "$source.ref"}


def etb_damage_and_tap_matching_effect(
    *,
    amount: int,
    scope: str = "opponents_control",
    permanent_type: str = "creature",
    required_keywords: tuple[str, ...] = (),
    excluded_keywords: tuple[str, ...] = (),
    tap_matched: bool = True,
    controller: str = "$controller",
) -> dict[str, Any]:
    """Build the canonical neutral effect dictionary."""
    spec = EtbDamageAndTapMatchingSpec(
        controller=controller,
        amount=amount,
        permanent_type=permanent_type,
        scope=scope,
        required_keywords=tuple(required_keywords),
        excluded_keywords=tuple(excluded_keywords),
        tap_matched=tap_matched,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def validate_effect_dict(effect: Any) -> EtbDamageAndTapMatchingSpec:
    """Validate one effect dictionary and return its typed spec."""
    if not isinstance(effect, Mapping):
        raise ValueError("etb_damage_and_tap_matching effect must be a mapping")
    keys = set(effect.keys())
    if keys != _ALLOWED_EFFECT_KEYS:
        raise ValueError(
            f"etb_damage_and_tap_matching effect keys must be {sorted(_ALLOWED_EFFECT_KEYS)}, got {sorted(keys)}"
        )
    if effect.get("op") != OPERATION or effect.get(FIELD) != VERSION:
        raise ValueError("etb_damage_and_tap_matching effect header mismatch")
    if type(effect.get(FIELD)) is not int:
        raise ValueError("etb_damage_and_tap_matching version must be an int")
    return EtbDamageAndTapMatchingSpec.from_mapping(effect[SPEC_FIELD])


def _controller_matches_scope(
    ledger: TeamLedger,
    active_seats: set[str],
    actor: str,
    controller: str,
    scope: str,
) -> bool:
    if scope == "all":
        return True
    if scope == "you_control":
        return controller == actor
    return (
        controller != actor
        and controller in active_seats
        and ledger.are_opponents(actor, controller)
    )


def matching_permanents(
    host: Any,
    *,
    actor: str,
    spec: EtbDamageAndTapMatchingSpec,
) -> tuple[Any, ...]:
    """Return battlefield permanents matching ``spec`` in deterministic object_id order."""
    ledger = TeamLedger.read(host.state)
    active_seats = set(getattr(host, "active_seats", ()))
    required = frozenset(spec.required_keywords)
    excluded = frozenset(spec.excluded_keywords)
    matched: list[Any] = []
    for card in sorted(host.state.cards.values(), key=lambda c: str(getattr(c, "object_id", ""))):
        if getattr(card, "zone", None) != "battlefield" or getattr(card, "phased_out", False):
            continue
        if not _controller_matches_scope(
            ledger, active_seats, actor, str(getattr(card, "controller", "")), spec.scope
        ):
            continue
        data = host._effective_card_data(card)
        card_types, _, _ = host._type_parts(str(data.get("type_line") or ""))
        if spec.permanent_type not in card_types:
            continue
        keywords = frozenset(
            " ".join(str(k).strip().casefold().split())
            for k in (data.get("keywords") or ())
            if isinstance(k, str) and k.strip()
        )
        if not required <= keywords:
            continue
        if excluded & keywords:
            continue
        matched.append(card)
    return tuple(matched)


def _resolve_source_ref_and_override(
    host: Any,
    effect: Mapping[str, Any],
) -> tuple[str | None, DamageSourceSnapshot | None]:
    raw_override = effect.get("source_snapshot")
    source_override: DamageSourceSnapshot | None = None
    if raw_override is not None:
        if not isinstance(raw_override, Mapping):
            raise GameRuleError("Damage source LKI is malformed")
        source_override = DamageSourceSnapshot.from_dict(dict(raw_override))
        if source_override is not None:
            from ..rules.stack_damage_sources import refresh_stack_damage_source

            source_override = refresh_stack_damage_source(
                host,
                source_override,
                sealed=bool(effect.get("_replacement_event_ids")),
            )
    explicit_source = effect.get("source")
    if isinstance(explicit_source, str) and explicit_source:
        return explicit_source, source_override
    runtime_source = effect.get("_runtime_source")
    if isinstance(runtime_source, Mapping):
        obj_id = runtime_source.get("object_id")
        logical_id = runtime_source.get("logical_object_id")
        card_ref = runtime_source.get("card_ref")
        stack_ref = runtime_source.get("stack_ref")
        if isinstance(obj_id, str) and obj_id:
            card = host.state.cards.get(obj_id)
            if (
                card is not None
                and getattr(card, "zone", None) == "battlefield"
                and (logical_id is None or getattr(card, "logical_object_id", None) == logical_id)
            ):
                return str(card.ref), source_override
        if isinstance(stack_ref, str) and stack_ref:
            return stack_ref, source_override
        if isinstance(card_ref, str) and card_ref:
            return card_ref, source_override
    if source_override is not None:
        return source_override.ref, source_override
    return None, source_override


def resolve_etb_damage_and_tap_matching(
    host: Any,
    *,
    actor: str,
    spec: EtbDamageAndTapMatchingSpec | Mapping[str, Any],
    source_ref: str | None = None,
    source_override: DamageSourceSnapshot | None = None,
    replacement_event_ids: tuple[str, ...] = (),
    replacement_selections: tuple[Any, ...] = (),
    reason: str = TEMPLATE,
) -> dict[str, Any]:
    """Deal ``spec.amount`` damage to each matching permanent and optionally tap them."""
    try:
        parsed = (
            spec
            if isinstance(spec, EtbDamageAndTapMatchingSpec)
            else EtbDamageAndTapMatchingSpec.from_mapping(spec)
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    if type(actor) is not str or actor not in getattr(host, "active_seats", ()):
        return {
            "resolved": False,
            "reason": "controller_inactive",
            "source_ref": source_ref,
            "matched_refs": (),
            "tapped_refs": (),
            "assigned_amount": parsed.amount,
            "dealt_amount": 0,
        }

    matched = matching_permanents(host, actor=actor, spec=parsed)
    matched_identities = tuple(
        (card.object_id, card.logical_object_id, card.ref) for card in matched
    )
    matched_refs = tuple(ref for _, _, ref in matched_identities)
    if not matched:
        host._log(
            actor,
            "effect.damage",
            "No matching permanents to damage.",
            {
                "source": source_ref,
                "matched_refs": [],
                "tapped_refs": [],
                "assigned_amount": parsed.amount,
                "dealt_amount": 0,
                "reason": reason,
                "damage_events": [],
            },
            importance=1,
            changed_objects=[],
            changed_players=[],
        )
        return {
            "resolved": True,
            "reason": "no_matching_permanents",
            "source_ref": source_ref,
            "matched_refs": (),
            "tapped_refs": (),
            "assigned_amount": parsed.amount,
            "dealt_amount": 0,
        }

    rep_ids = tuple(str(eid) for eid in replacement_event_ids)
    if rep_ids and len(rep_ids) != len(matched):
        raise GameRuleError("Damage replacement event identity count is stale")

    try:
        proposals = tuple(
            damage_proposal(
                host,
                proposal_id=(
                    rep_ids[index]
                    if rep_ids
                    else f"damage.effect:{host.state.revision}:{host.state.event_sequence + 1}:{index}"
                ),
                actor=actor,
                source_ref=source_ref,
                target=card.ref,
                amount=parsed.amount,
                combat=False,
                reason=reason,
                source_override=source_override,
            )
            for index, card in enumerate(matched)
        )
        result = resolve_damage_batch(
            host,
            proposals,
            replacement_selections=tuple(replacement_selections),
        )
    except DamageError as exc:
        raise GameRuleError(str(exc)) from exc

    tapped_cards: list[Any] = []
    tapped_refs: list[str] = []
    changed_objects = list(result.changed_objects)
    if parsed.tap_matched:
        for obj_id, logical_id, ref in matched_identities:
            card = host.state.cards.get(obj_id)
            if (
                card is None
                or getattr(card, "zone", None) != "battlefield"
                or getattr(card, "phased_out", False)
                or getattr(card, "logical_object_id", None) != logical_id
                or bool(getattr(card, "tapped", False))
            ):
                continue
            set_permanent_tapped(
                host,
                ref,
                actor=actor,
                tapped=True,
                reason=reason,
                logical_object_id=logical_id,
                semantic_events=False,
                card=card,
            )
            tapped_cards.append(card)
            tapped_refs.append(ref)
            if obj_id not in changed_objects:
                changed_objects.append(obj_id)
        if tapped_cards:
            dispatch_tap_state_group(host, tapped_cards, tapped=True, reason=reason)

    host._log(
        actor,
        "effect.damage",
        f"Dealt {parsed.amount} damage to {len(matched)} matching permanent(s).",
        {
            "source": source_ref,
            "matched_refs": list(matched_refs),
            "tapped_refs": tapped_refs,
            "assigned_amount": parsed.amount,
            "dealt_amount": result.dealt_amount,
            "reason": reason,
            "damage_events": [event.semantic_context() for event in result.events],
        },
        importance=2,
        changed_objects=changed_objects,
        changed_players=list(result.changed_players),
    )
    return {
        "resolved": True,
        "reason": "ok",
        "source_ref": source_ref,
        "matched_refs": matched_refs,
        "tapped_refs": tuple(tapped_refs),
        "assigned_amount": parsed.amount,
        "dealt_amount": result.dealt_amount,
    }


def execute_etb_damage_and_tap_matching_effect(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str = OPERATION,
    reason: str = TEMPLATE,
) -> dict[str, Any]:
    """Runtime handler adapter invoked by ``effect_runtime.damage_life_and_turns``."""
    if operation != OPERATION:
        raise GameRuleError(f"Unexpected operation for etb_damage_and_tap_matching: {operation!r}")
    if effect.get(FIELD) != VERSION or type(effect.get(FIELD)) is not int:
        raise GameRuleError("etb_damage_and_tap_matching effect version mismatch")
    source_ref, source_override = _resolve_source_ref_and_override(host, effect)
    return resolve_etb_damage_and_tap_matching(
        host,
        actor=actor,
        spec=effect[SPEC_FIELD],
        source_ref=source_ref,
        source_override=source_override,
        replacement_event_ids=tuple(effect.get("_replacement_event_ids") or ()),
        replacement_selections=tuple(
            effect.get("_replacement_selections")
            or effect.get("replacement_selections")
            or ()
        ),
        reason=reason,
    )


def program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a compiled trigger program using this mechanic and return its dependencies."""
    effects = getattr(program, "effects", ())
    if len(effects) != 1 or not isinstance(effects[0], Mapping) or FIELD not in effects[0]:
        raise ValueError("Expected exactly one etb_damage_and_tap_matching effect")
    spec = validate_effect_dict(effects[0])
    return validate_effect_field_trigger_program(
        program,
        field=FIELD,
        event=EVENT,
        event_condition=event_condition(),
        expected_effects=(etb_damage_and_tap_matching_effect(**spec.to_dict()),),
        dependencies=DEPENDENCIES,
        error_message="ETB damage-and-tap matching trigger requires its exact self-enter shape",
        require_int_field=True,
    )


def register_etb_damage_and_tap_matching_capabilities(program: Any) -> tuple[str, ...]:
    """Return existing capability dependencies when ``program`` uses this mechanic."""
    effects = getattr(program, "effects", ())
    if not any(isinstance(effect, Mapping) and FIELD in effect for effect in nested_effects(effects)):
        return ()
    return program_dependencies(program)


__all__ = [
    "ACTIVE_ZONE",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EVENT",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "SUPPORTED_KEYWORDS",
    "SUPPORTED_PERMANENT_TYPES",
    "SUPPORTED_SCOPES",
    "TEMPLATE",
    "VERSION",
    "EtbDamageAndTapMatchingSpec",
    "etb_damage_and_tap_matching_effect",
    "event_condition",
    "execute_etb_damage_and_tap_matching_effect",
    "matching_permanents",
    "program_dependencies",
    "register_etb_damage_and_tap_matching_capabilities",
    "resolve_etb_damage_and_tap_matching",
    "validate_effect_dict",
]
