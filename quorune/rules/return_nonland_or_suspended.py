"""Neutral owner for returning a target nonland permanent or suspended card to its owner's hand.

CR 111.1, 111.7, 115.1, 400.7, 608.2b, 614.1, 702.62b:
- Targets one unphased nonland permanent on the battlefield (including tokens,
  CR 111.1) or one face-up suspended card in exile (CR 702.62b).
- Rejects lands, phased-out permanents, non-suspended exiled cards, and objects
  in other zones.
- Revalidates legality at resolution (CR 608.2b); fizzles cleanly when no
  longer legal.
- Moves the target to its owner's hand through canonical ``host.move_card`` so
  destination replacements and semantic zone-change events are honored.
- Reuses strictly existing trusted capabilities (0 new capabilities).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from .suspend_external import is_suspended_card


OPERATION = "return_nonland_or_suspended"
MECHANIC = "return-nonland-or-suspended"
TEMPLATE_ID = "return-nonland-or-suspended-v1"
VERSION = 1

PREDICATE = "nonland_permanent_or_suspended_card"
EVENT_CODE = "zone.return_nonland_or_suspended"
ACTIVE_ZONE = "stack"
EVENT = "resolve"

DEPENDENCIES: tuple[str, ...] = (
    "permanent.return.owner_hand",
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
    "zone.move.fixed_public_set",
)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-115-targets",
    "cr-702-62-suspend",
    MECHANIC,
)

_UNBOUND_KEYS = frozenset({"op", "schema_version", "target", "source"})
_BOUND_OPTIONAL_KEYS = frozenset({"reason", "_replacement_selections", "replacement_selections"})


def return_nonland_or_suspended_target_schema() -> dict[str, Any]:
    """Return the canonical cross-zone target schema for this spell effect."""
    return {
        "zones": ["battlefield", "exile"],
        "categories": ["permanent", "card"],
        "controller": "any",
        "owner": "any",
        "count": 1,
        "predicate": PREDICATE,
    }


def return_nonland_or_suspended_effect(
    *,
    target: str = "$target.0",
    source: str = "$source",
) -> dict[str, Any]:
    """Construct the closed unbound instruction for returning target to hand."""
    if type(target) is not str or not target:
        raise ValueError("Target reference must be a nonempty string")
    if type(source) is not str or not source:
        raise ValueError("Source reference must be a nonempty string")
    return {
        "op": OPERATION,
        "schema_version": VERSION,
        "target": target,
        "source": source,
    }


def decode_return_nonland_or_suspended(
    effect: Mapping[str, Any],
    *,
    bound: bool = False,
) -> dict[str, Any]:
    """Strictly validate an unbound or bound instruction."""
    if not isinstance(effect, Mapping):
        raise ValueError("return_nonland_or_suspended effect must be a mapping")
    allowed = _UNBOUND_KEYS | _BOUND_OPTIONAL_KEYS if bound else _UNBOUND_KEYS
    unknown = sorted(set(effect) - allowed)
    missing = sorted(_UNBOUND_KEYS - set(effect))
    if unknown or missing:
        raise ValueError("return_nonland_or_suspended effect fields are malformed")
    if (
        effect["op"] != OPERATION
        or type(effect["schema_version"]) is not int
        or effect["schema_version"] != VERSION
    ):
        raise ValueError("return_nonland_or_suspended requires its closed instruction")
    target = effect["target"]
    source = effect["source"]
    if not bound:
        if target != "$target.0" or source != "$source":
            raise ValueError("Unbound instruction requires '$target.0' and '$source'")
        return {"target": target, "source": source}
    if target is not None and (type(target) is not str or not target or target.startswith("$")):
        raise ValueError("Bound instruction requires a resolved target or None")
    if type(source) is not str or not source or source.startswith("$"):
        raise ValueError("Bound instruction requires a resolved source reference")
    return {"target": target, "source": source}


def return_nonland_or_suspended_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return reused trusted capabilities iff node shape and mechanics match."""
    del cost_schema
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or effects[0].get("op") != OPERATION
    ):
        return ()
    if not set(CORE_MECHANICS).issubset(set(mechanic_ids)):
        return ()
    try:
        decode_return_nonland_or_suspended(effects[0], bound=False)
    except (TypeError, ValueError, KeyError):
        return ()
    expected = return_nonland_or_suspended_target_schema()
    if not isinstance(target_schema, Mapping) or thaw_value(target_schema) != expected:
        return ()
    return DEPENDENCIES


def return_nonland_or_suspended_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return reused trusted capabilities for a matching program."""
    if program is None:
        return ()
    effects = getattr(program, "effects", ()) or ()
    has_op = any(isinstance(e, Mapping) and e.get("op") == OPERATION for e in effects)
    if not has_op:
        return ()
    if getattr(program, "handlers", ()) or getattr(program, "event_condition", None) is not None:
        raise ValueError("return_nonland_or_suspended rejects attached handlers or conditions")
    coverage = tuple(getattr(program, "coverage", ()) or ())
    required = return_nonland_or_suspended_node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=tuple(dict.fromkeys((*CORE_MECHANICS, *coverage))),
    )
    if not required:
        raise ValueError("return_nonland_or_suspended program has invalid shape")
    return required


def is_legal_nonland_or_suspended(host: Any, card: Any) -> bool:
    """Return True iff ``card`` is an unphased nonland permanent or suspended card."""
    if card is None:
        return False
    if card.zone == "exile":
        return card.object_kind == "card" and not card.face_down and is_suspended_card(host, card)
    if card.zone == "battlefield":
        if card.phased_out or card.object_kind not in {"card", "token"}:
            return False
        card_types, _, _ = host._type_parts(
            str(host._effective_card_data(card).get("type_line") or "")
        )
        return "land" not in card_types
    return False


def matches_nonland_or_suspended_target(
    host: Any,
    predicate: str,
    row: Mapping[str, Any],
    *,
    controller: str | None = None,
) -> bool:
    """Validate one target row for ``nonland_permanent_or_suspended_card``."""
    del controller
    if predicate != PREDICATE:
        return False
    card = row.get("card")
    if card is None:
        return False
    zone = row.get("zone")
    category = row.get("category")
    if card.zone == "battlefield" and (zone != "battlefield" or category != "permanent"):
        return False
    if card.zone == "exile" and (zone != "exile" or category != "card"):
        return False
    return is_legal_nonland_or_suspended(host, card)


def _find_card_by_ref(host: Any, ref: str) -> Any | None:
    if type(ref) is not str or not ref:
        return None
    for card in host.state.cards.values():
        if card.ref == ref and card.zone in {"battlefield", "exile"}:
            return card
    return None


def resolve_return_nonland_or_suspended(
    host: Any,
    *,
    actor: str,
    target: str | None,
    source_ref: str | None,
    reason: str = OPERATION,
    replacement_selections: Sequence[Any] = (),
) -> dict[str, Any]:
    """Resolve returning a legal nonland permanent or suspended card to owner's hand."""
    if type(actor) is not str or actor not in host.active_seats:
        raise GameRuleError(f"Actor {actor!r} is not an active seat")
    if type(reason) is not str or not reason:
        raise GameRuleError("return_nonland_or_suspended requires a nonempty reason")
    if not isinstance(replacement_selections, (list, tuple)):
        raise GameRuleError("Replacement selections must be a sequence")

    if target is None:
        if replacement_selections:
            raise GameRuleError("Cannot supply replacements for a fizzled target")
        out = {"fizzled": True, "target": None, "returned": False, "source_ref": source_ref}
        host._log(actor, EVENT_CODE, f"{actor}'s return spell fizzled (no target).", out, importance=1)
        return out

    card = _find_card_by_ref(host, target)
    if not is_legal_nonland_or_suspended(host, card):
        if replacement_selections:
            raise GameRuleError("Cannot supply replacements for an illegal target")
        out = {"fizzled": True, "target": target, "returned": False, "source_ref": source_ref}
        host._log(
            actor,
            EVENT_CODE,
            f"{actor}'s return spell fizzled ({target} is no longer legal).",
            out,
            importance=1,
        )
        return out

    origin_zone = card.zone
    selections = tuple(thaw_value(v) for v in replacement_selections)
    host.move_card(
        card.object_id,
        "hand",
        reason=reason,
        semantic_events=True,
        replacement_selections=selections,
    )
    returned = card.zone == "hand"
    out = {
        "fizzled": False,
        "target": card.ref,
        "origin_zone": origin_zone,
        "destination_zone": card.zone,
        "owner": card.owner,
        "returned": returned,
        "source_ref": source_ref,
    }
    host._log(
        actor,
        EVENT_CODE,
        f"{actor} returned {card.ref} from {origin_zone} to {card.owner}'s {card.zone}.",
        out,
        importance=2 if returned else 1,
        changed_objects=(card.object_id,),
    )
    return out


__all__ = [
    "ACTIVE_ZONE",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EVENT",
    "EVENT_CODE",
    "MECHANIC",
    "OPERATION",
    "PREDICATE",
    "TEMPLATE_ID",
    "VERSION",
    "decode_return_nonland_or_suspended",
    "is_legal_nonland_or_suspended",
    "matches_nonland_or_suspended_target",
    "resolve_return_nonland_or_suspended",
    "return_nonland_or_suspended_effect",
    "return_nonland_or_suspended_node_capabilities",
    "return_nonland_or_suspended_runtime_dependencies",
    "return_nonland_or_suspended_target_schema",
]
