"""Neutral runtime and capability owner for revealing a target opponent's hand and drawing per union match.

CR 115.1, 121.1, 205.3i, 402.1, 608.2b, 608.2c, 701.20a, 701.20b:
"Target opponent reveals their hand. You draw a card for each <land subtype>
and each <color> card in it."

A card that matches both the land subtype and the color is counted once.
Reuses existing trusted hand-inspection, draw, and target-revalidation capabilities
with zero new capability IDs.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key
from .hand_inspection import InspectHandIntent


FIELD = "reveal_hand_draw_per_match_version"
VERSION = 1
SPEC_FIELD = "reveal_hand_draw_per_match"
OPERATION = "reveal_hand_draw_per_match"
MECHANIC = "reveal-hand-draw-per-match"
TEMPLATE = "reveal-hand-draw-per-match-v1"

DEPENDENCIES: tuple[str, ...] = (
    "choice.target_hand.fixed_inspection_move",
    "zone.draw.library_to_hand",
    "target.revalidate_resolution",
)

COLOR_LETTERS: Mapping[str, str] = FrozenMap({
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
})
VALID_COLORS = ("W", "U", "B", "R", "G")

LAND_SUBTYPE_CANONICAL: Mapping[str, str] = FrozenMap({
    "plains": "Plains",
    "island": "Island",
    "swamp": "Swamp",
    "mountain": "Mountain",
    "forest": "Forest",
})
VALID_LAND_SUBTYPES = ("Plains", "Island", "Swamp", "Mountain", "Forest")

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD, "target"})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "target", "land_subtype", "color"})


def reveal_hand_draw_per_match_target_schema() -> dict[str, Any]:
    """Return the canonical closed single-opponent target schema."""
    return {
        "zones": ["player"],
        "categories": ["player"],
        "player_relation": "opponent",
        "count": 1,
    }


@dataclass(frozen=True, slots=True)
class RevealHandDrawPerMatchSpec:
    """Closed specification for revealing target opponent's hand and drawing per union match."""

    land_subtype: str
    color: str
    controller: str = "$controller"
    target: str = "$target.0"

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Reveal hand draw controller must be a nonempty string")
        if type(self.target) is not str or not self.target.strip():
            raise ValueError("Reveal hand draw target must be a nonempty string")
        if type(self.land_subtype) is not str or self.land_subtype not in VALID_LAND_SUBTYPES:
            raise ValueError(f"Unsupported land subtype: {self.land_subtype!r}")
        if type(self.color) is not str or self.color not in VALID_COLORS:
            raise ValueError(f"Unsupported color: {self.color!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "target": self.target,
            "land_subtype": self.land_subtype,
            "color": self.color,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> RevealHandDrawPerMatchSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Reveal hand draw spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Reveal hand draw spec has invalid keys")
        return cls(
            land_subtype=data["land_subtype"],
            color=data["color"],
            controller=data["controller"],
            target=data["target"],
        )


@dataclass(frozen=True, slots=True)
class RevealHandDrawPerMatchResult:
    """Committed outcome of resolving one reveal-hand-draw-per-match instruction."""

    actor: str
    target_player: str | None
    land_subtype: str
    color: str
    revealed_refs: tuple[str, ...]
    matched_refs: tuple[str, ...]
    draw_count: int
    fizzled: bool


def reveal_hand_draw_per_match_effect(
    *,
    land_subtype: str,
    color: str,
    controller: str = "$controller",
    target: str = "$target.0",
) -> dict[str, Any]:
    """Build the closed effect dict for revealing a target opponent's hand and drawing per match."""
    spec = RevealHandDrawPerMatchSpec(
        land_subtype=land_subtype,
        color=color,
        controller=controller,
        target=target,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
        "target": target,
    }


def parse_reveal_hand_draw_per_match_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> RevealHandDrawPerMatchSpec:
    """Validate and decode one closed reveal-hand-draw-per-match effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Reveal hand draw effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Reveal hand draw effect has an invalid shape or version")
    spec = RevealHandDrawPerMatchSpec.from_dict(raw[SPEC_FIELD])
    if raw.get("target") != spec.target:
        raise ValueError("Reveal hand draw target reference mismatch")
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("Reveal hand draw controller does not match expected controller")
    return spec


def _target_schema_matches(target_schema: Any) -> bool:
    if not isinstance(target_schema, Mapping):
        return False
    return thaw_value(target_schema) == reveal_hand_draw_per_match_target_schema()


def reveal_hand_draw_per_match_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return reused trusted capabilities when effects/target_schema match exactly."""
    if (
        not _target_schema_matches(target_schema)
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
    ):
        return ()
    try:
        spec = parse_reveal_hand_draw_per_match_effect(effects[0], expected_controller="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    if spec.target != "$target.0":
        return ()
    return DEPENDENCIES


def _program_shape_valid(program: Any) -> bool:
    if (
        getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
    ):
        return False
    return (
        getattr(program, "event", None) == "resolve"
        and getattr(program, "active_zone", None) == "stack"
        and _target_schema_matches(getattr(program, "target_schema", None))
    )


def reveal_hand_draw_per_match_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching spell program."""
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = reveal_hand_draw_per_match_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "Reveal hand draw per match requires its exact targeted resolving spell program"
        )
    return required


def _effective_subtypes(host: Any, data: Mapping[str, Any]) -> set[str]:
    subtypes: set[str] = set()
    raw_subtypes = data.get("subtypes")
    if isinstance(raw_subtypes, (list, tuple, set, frozenset)):
        for value in raw_subtypes:
            text = str(value).strip().casefold()
            if text:
                subtypes.add(text)
    type_line = str(data.get("type_line") or "")
    if hasattr(host, "_type_parts"):
        parts = host._type_parts(type_line)
        if len(parts) >= 2:
            for value in parts[1]:
                text = str(value).strip().casefold()
                if text:
                    subtypes.add(text)
    else:
        for sep in ("\u2014", "—", "-"):
            if sep in type_line:
                rhs = type_line.split(sep, 1)[1]
                for token in rhs.split():
                    text = token.strip().casefold()
                    if text:
                        subtypes.add(text)
                break
    return subtypes


def _effective_colors(data: Mapping[str, Any]) -> set[str]:
    raw_colors = data.get("colors")
    if not isinstance(raw_colors, (list, tuple, set, frozenset)):
        return set()
    return {str(value).strip().upper() for value in raw_colors if str(value).strip()}


def card_matches_reveal_hand_predicate(
    host: Any,
    card: Any,
    spec: RevealHandDrawPerMatchSpec,
) -> bool:
    """Return True iff the card matches the spec's land subtype OR color (union semantics)."""
    if getattr(card, "is_card_object", True) is False:
        return False
    if getattr(card, "face_down", False) is True:
        return False
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        raise ValueError("Effective card characteristics must be a mapping")
    want_subtype = spec.land_subtype.casefold()
    subtypes = _effective_subtypes(host, data)
    if want_subtype in subtypes:
        return True
    colors = _effective_colors(data)
    return spec.color in colors


def count_matching_hand_cards(
    host: Any,
    cards: Sequence[Any],
    spec: RevealHandDrawPerMatchSpec,
) -> tuple[str, ...]:
    """Return unique refs of cards in `cards` matching land subtype OR color (counted once)."""
    matched: list[str] = []
    seen_refs: set[str] = set()
    for card in cards:
        ref = str(getattr(card, "ref", ""))
        if not ref or ref in seen_refs:
            continue
        if card_matches_reveal_hand_predicate(host, card, spec):
            seen_refs.add(ref)
            matched.append(ref)
    return tuple(matched)


def resolve_reveal_hand_draw_per_match(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    target_player: str | None = None,
    source_card: Any | None = None,
    source_ref: str | None = None,
    reason: str = OPERATION,
    stack_item: Any | None = None,
) -> RevealHandDrawPerMatchResult:
    """Resolve one reveal-opponent-hand and draw-per-union-match instruction.

    Guarantees:
    - Wrong actor, invalid spec, or mismatched stack controller fail closed with
      ``GameRuleError`` BEFORE any mutation.
    - Non-opponent or inactive target players fail closed/fizzle safely without
      exposing any untargeted opponent's hand.
    - Reuses canonical ``commit_hand_inspection`` with ``public=True`` and
      ``keep_revealed=False`` so only the targeted opponent's hand is disclosed.
    - Counts cards matching the land subtype OR color as a union (dual matches
      count once, never twice).
    - Uses ``host._begin_draw_sequence`` when available so each individual draw
      is offered to the CR 121 draw-replacement pipeline.
    """
    from ..effect_runtime.hand_inspection import commit_hand_inspection
    from ..errors import GameRuleError

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Reveal hand draw requires an active acting player")

    try:
        spec = parse_reveal_hand_draw_per_match_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve reveal hand draw")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving spell")

    resolved_target = target_player
    if resolved_target is None and stack_item is not None:
        targets = getattr(stack_item, "targets", ()) or ()
        if targets:
            resolved_target = str(targets[0])
    if resolved_target is None and spec.target != "$target.0":
        resolved_target = spec.target

    if not resolved_target or resolved_target not in host.active_seats:
        return RevealHandDrawPerMatchResult(
            actor=actor,
            target_player=resolved_target,
            land_subtype=spec.land_subtype,
            color=spec.color,
            revealed_refs=(),
            matched_refs=(),
            draw_count=0,
            fizzled=True,
        )
    if resolved_target == actor:
        raise GameRuleError("Reveal hand draw target must be an opponent")

    hand_ids = tuple(host.state.players[resolved_target].zones["hand"])
    hand_cards = tuple(host.state.cards[object_id] for object_id in hand_ids)
    hand_refs = tuple(card.ref for card in hand_cards)

    source_stack_ref = getattr(stack_item, "ref", None) if stack_item is not None else source_ref
    commit_hand_inspection(
        host,
        InspectHandIntent(
            actor=actor,
            player=resolved_target,
            refs=hand_refs,
            reason=reason,
            public=True,
            keep_revealed=False,
            source_stack_ref=source_stack_ref,
        ),
    )

    matched_refs = count_matching_hand_cards(host, hand_cards, spec)
    draw_count = len(matched_refs)

    if draw_count > 0:
        begin_draw = getattr(host, "_begin_draw_sequence", None)
        if callable(begin_draw):
            begin_draw(actor, draw_count, reason=reason, private=True)
        else:
            host.draw(actor, draw_count, reason=reason, private=True)

    return RevealHandDrawPerMatchResult(
        actor=actor,
        target_player=resolved_target,
        land_subtype=spec.land_subtype,
        color=spec.color,
        revealed_refs=hand_refs,
        matched_refs=matched_refs,
        draw_count=draw_count,
        fizzled=False,
    )


__all__ = [
    "COLOR_LETTERS",
    "DEPENDENCIES",
    "FIELD",
    "LAND_SUBTYPE_CANONICAL",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "TEMPLATE",
    "VALID_COLORS",
    "VALID_LAND_SUBTYPES",
    "VERSION",
    "RevealHandDrawPerMatchResult",
    "RevealHandDrawPerMatchSpec",
    "card_matches_reveal_hand_predicate",
    "count_matching_hand_cards",
    "parse_reveal_hand_draw_per_match_effect",
    "resolve_reveal_hand_draw_per_match",
    "reveal_hand_draw_per_match_effect",
    "reveal_hand_draw_per_match_node_capabilities",
    "reveal_hand_draw_per_match_runtime_dependencies",
    "reveal_hand_draw_per_match_target_schema",
]
