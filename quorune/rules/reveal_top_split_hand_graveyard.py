"""Neutral runtime and capability owner for revealing top N cards, putting one into hand and the rest into graveyard, with optional type-gated life gain.

CR 400.2, 400.7, 401.4, 404.1, 608.2c, 701.16a, 119.1, 119.3:
"Reveal the top <N> cards of your library. Put one of them into your hand and the
other/rest into your graveyard. [If you put a(n) <type> card into your hand this way,
you gain <M> life.]"
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..carddb_characteristics import library_reveal_printed_identity
from ..cast_timing import type_line_has_card_type
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import contains_nested_key


FIELD = "reveal_top_split_hand_graveyard_version"
VERSION = 1
SPEC_FIELD = "reveal_top_split_hand_graveyard"
OPERATION = "reveal_top_split_hand_graveyard"
CAPABILITY = "library.select.reveal_top_split_hand_graveyard_life"
MECHANIC = "reveal-top-split-hand-graveyard"
TEMPLATE = "reveal-top-split-hand-graveyard-v1"

SUPPORTED_CARD_TYPES = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "instant",
        "kindred",
        "land",
        "planeswalker",
        "sorcery",
    }
)

BASE_DEPENDENCIES = (
    CAPABILITY,
    "library.select.fixed_controller",
    "zone.change.destination_replacement",
)
DEPENDENCIES = (
    *BASE_DEPENDENCIES,
    "life.change.effect",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset(
    {
        "controller",
        "look_count",
        "public_reveal",
        "hand_count",
        "remainder_destination",
        "bonus_card_type",
        "bonus_life_gain",
    }
)
_SUPPORTED_ENTRY_VARIANTS = frozenset({None, "self", "source_enters"})


@dataclass(frozen=True, slots=True)
class RevealTopSplitHandGraveyardSpec:
    """Closed specification for revealing top N, splitting 1 to hand and rest to graveyard."""

    controller: str = "$controller"
    look_count: int = 2
    public_reveal: bool = True
    hand_count: int = 1
    remainder_destination: str = "graveyard"
    bonus_card_type: str | None = None
    bonus_life_gain: int | None = None

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Controller must be a nonempty string")
        if type(self.look_count) is not int or self.look_count < 2:
            raise ValueError("look_count must be an integer >= 2")
        if type(self.public_reveal) is not bool or self.public_reveal is not True:
            raise ValueError("public_reveal must be True")
        if type(self.hand_count) is not int or self.hand_count != 1:
            raise ValueError("hand_count must be 1")
        if self.remainder_destination != "graveyard":
            raise ValueError(f"Unsupported remainder_destination: {self.remainder_destination!r}")
        if self.bonus_card_type is None:
            if self.bonus_life_gain is not None:
                raise ValueError("bonus_life_gain requires bonus_card_type")
        else:
            if (
                type(self.bonus_card_type) is not str
                or self.bonus_card_type not in SUPPORTED_CARD_TYPES
            ):
                raise ValueError(f"Unsupported bonus_card_type: {self.bonus_card_type!r}")
            if type(self.bonus_life_gain) is not int or self.bonus_life_gain <= 0:
                raise ValueError("bonus_life_gain must be a positive integer when bonus_card_type is set")

    @property
    def has_bonus_life_gain(self) -> bool:
        return self.bonus_card_type is not None and self.bonus_life_gain is not None

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "look_count": self.look_count,
            "public_reveal": self.public_reveal,
            "hand_count": self.hand_count,
            "remainder_destination": self.remainder_destination,
            "bonus_card_type": self.bonus_card_type,
            "bonus_life_gain": self.bonus_life_gain,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> RevealTopSplitHandGraveyardSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Reveal top split spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Reveal top split spec has invalid keys")
        return cls(
            controller=data["controller"],
            look_count=data["look_count"],
            public_reveal=data["public_reveal"],
            hand_count=data["hand_count"],
            remainder_destination=data["remainder_destination"],
            bonus_card_type=data["bonus_card_type"],
            bonus_life_gain=data["bonus_life_gain"],
        )


@dataclass(frozen=True, slots=True)
class RevealTopSplitHandGraveyardResult:
    """Committed outcome of resolving one reveal-top split instruction."""

    revealed_refs: tuple[str, ...]
    revealed_names: tuple[str, ...]
    hand_ref: str | None
    hand_destination: str | None
    hand_in_hand: bool
    graveyard_refs: tuple[str, ...]
    graveyard_destinations: tuple[str, ...]
    hand_matched_bonus_type: bool
    bonus_life_requested: int
    bonus_life_gained: int
    short_library: bool


def reveal_top_split_hand_graveyard_effect(
    *,
    look_count: int = 2,
    controller: str = "$controller",
    bonus_card_type: str | None = None,
    bonus_life_gain: int | None = None,
) -> dict[str, Any]:
    """Build the closed effect dict for a reveal-top split-hand-graveyard instruction."""
    spec = RevealTopSplitHandGraveyardSpec(
        controller=controller,
        look_count=look_count,
        public_reveal=True,
        hand_count=1,
        remainder_destination="graveyard",
        bonus_card_type=bonus_card_type,
        bonus_life_gain=bonus_life_gain,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_reveal_top_split_hand_graveyard_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> RevealTopSplitHandGraveyardSpec:
    """Validate and decode one closed reveal-top split effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Reveal top split effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Reveal top split effect has an invalid shape or version")
    spec = RevealTopSplitHandGraveyardSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("Reveal top split controller does not match expected controller")
    return spec


def reveal_top_split_hand_graveyard_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required capabilities when effects/schema match this owner exactly."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        spec = parse_reveal_top_split_hand_graveyard_effect(
            effects[0],
            expected_controller="$controller",
        )
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES if spec.has_bonus_life_gain else BASE_DEPENDENCIES


def _program_shape_valid(program: Any) -> bool:
    if (
        getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
    ):
        return False
    event = getattr(program, "event", None)
    active_zone = getattr(program, "active_zone", None)
    if event == "permanent.enter" and active_zone == "battlefield":
        variant = getattr(program, "variant", None)
        return variant in _SUPPORTED_ENTRY_VARIANTS
    return event == "resolve" and active_zone == "stack"


def reveal_top_split_hand_graveyard_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if CAPABILITY not in deps and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = reveal_top_split_hand_graveyard_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "Reveal top split requires an exact untargeted ETB trigger or resolving spell program"
        )
    return required


def is_closed_reveal_top_split_hand_graveyard_program(program: Any) -> bool:
    """Return True iff ``program`` is a closed, valid program for this owner."""
    try:
        return bool(reveal_top_split_hand_graveyard_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError):
        return False


def _card_identity_and_type_line(host: Any, card: Any) -> tuple[str, str]:
    record = host.card_record(card)
    if record is not None and card.object_kind == "card":
        return library_reveal_printed_identity(record)
    return str(getattr(card, "printed_name", "")), str(getattr(card, "printed_type_line", ""))


def _zone_selections_for_ref(
    selections: Mapping[str, Sequence[Any]] | Sequence[Any] | None,
    ref: str,
) -> tuple[Any, ...]:
    if selections is None:
        return ()
    if isinstance(selections, Mapping):
        entry = selections.get(ref)
        return tuple(entry) if entry else ()
    if isinstance(selections, Sequence) and not isinstance(selections, (str, bytes)):
        return tuple(selections)
    raise ValueError("Zone replacement selections must be a mapping or sequence")


def _life_selections(selections: Sequence[Any] | None) -> tuple[Any, ...]:
    if selections is None:
        return ()
    if isinstance(selections, Sequence) and not isinstance(selections, (str, bytes)):
        return tuple(selections)
    raise ValueError("Life replacement selections must be a sequence")


def _validate_reveal_top_split_inputs(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    stack_item: Any | None,
    zone_replacement_selections: Mapping[str, Sequence[Any]] | Sequence[Any] | None,
    life_replacement_selections: Sequence[Any] | None,
) -> tuple[RevealTopSplitHandGraveyardSpec, tuple[Any, ...]]:
    """Validate actor, effect spec, controller, and replacement selection containers."""
    from ..errors import GameRuleError

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Reveal top split requires an active acting player")
    if actor not in host.state.players:
        raise GameRuleError("Acting player has no player state")

    try:
        spec = parse_reveal_top_split_hand_graveyard_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve reveal top split")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")

    if zone_replacement_selections is not None and (
        isinstance(zone_replacement_selections, (str, bytes))
        or not isinstance(zone_replacement_selections, (Mapping, Sequence))
    ):
        raise GameRuleError("Zone replacement selections must be a mapping or sequence")
    try:
        validated_life_selections = _life_selections(life_replacement_selections)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    return spec, validated_life_selections


def _move_revealed_split_cards(
    host: Any,
    *,
    actor: str,
    revealed_cards: tuple[Any, ...],
    revealed_refs: tuple[str, ...],
    chosen_ref: str,
    hand_selections: tuple[Any, ...],
    remainder_cards: tuple[Any, ...],
    remainder_selections: dict[str, tuple[Any, ...]],
    reason: str,
) -> tuple[str, bool, tuple[str, ...], tuple[str, ...]]:
    """Publicly reveal top cards, move chosen card privately to hand, rest to graveyard, and log counts."""
    from ..semantic_runtime import RevealLibraryCardsIntent

    chosen_card = next(card for card in revealed_cards if card.ref == chosen_ref)
    hand_prev_logical = chosen_card.logical_object_id

    host.reveal_library_cards_intent(
        RevealLibraryCardsIntent(
            actor=actor,
            player=actor,
            viewer=actor,
            refs_top_first=revealed_refs,
            reason=reason,
            public=True,
            announce_public_prefix=True,
        )
    )
    moved_hand = host.move_card(
        chosen_card.object_id,
        "hand",
        reveal_to=(),
        reason=reason,
        log=False,
        semantic_events=False,
        replacement_selections=hand_selections,
    )
    hand_in_hand = (
        moved_hand.zone == "hand"
        and moved_hand.owner == actor
        and moved_hand.logical_object_id != hand_prev_logical
    )

    graveyard_refs: list[str] = []
    graveyard_destinations: list[str] = []
    for card in remainder_cards:
        moved_gy = host.move_card(
            card.object_id,
            "graveyard",
            reason=reason,
            log=False,
            semantic_events=False,
            replacement_selections=remainder_selections[card.ref],
        )
        graveyard_refs.append(card.ref)
        graveyard_destinations.append(moved_gy.zone)

    host._log(
        actor,
        "library.selection",
        f"{actor} put {int(hand_in_hand)} revealed card(s) into hand and {len(graveyard_refs)} into graveyard.",
        {
            "player": actor,
            "revealed_count": len(revealed_refs),
            "hand_count": int(hand_in_hand),
            "graveyard_count": len(graveyard_refs),
        },
        importance=1,
        changed_players=[actor],
    )
    return moved_hand.zone, hand_in_hand, tuple(graveyard_refs), tuple(graveyard_destinations)


def _apply_bonus_life_gain(
    host: Any,
    *,
    actor: str,
    spec: RevealTopSplitHandGraveyardSpec,
    effective_source_ref: str | None,
    validated_life_selections: tuple[Any, ...],
    reason: str,
) -> tuple[int, int]:
    """Commit conditional bonus life gain through canonical life-effect handling."""
    from ..effect_runtime.life_effects import _apply_life
    from ..life_state import _current_life

    assert spec.bonus_life_gain is not None
    life_before = _current_life(host, actor)
    life_effect: dict[str, Any] = {
        "op": "gain_life",
        "player": actor,
        "delta": spec.bonus_life_gain,
    }
    if effective_source_ref is not None:
        life_effect["source"] = effective_source_ref
    if validated_life_selections:
        life_effect["_replacement_selections"] = validated_life_selections
    _apply_life(
        host,
        life_effect,
        actor=actor,
        operation="gain_life",
        reason=reason,
    )
    return spec.bonus_life_gain, _current_life(host, actor) - life_before


def resolve_reveal_top_split_hand_graveyard(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    selected_hand_ref: str | None = None,
    source_card: Any | None = None,
    source_ref: str | None = None,
    reason: str = OPERATION,
    stack_item: Any | None = None,
    zone_replacement_selections: Mapping[str, Sequence[Any]] | Sequence[Any] | None = None,
    life_replacement_selections: Sequence[Any] | None = None,
) -> RevealTopSplitHandGraveyardResult:
    """Resolve one reveal-top-N, put 1 into hand (private), rest into graveyard, optional life gain.

    Fails closed before mutation on invalid actor/spec/selection, treats 0-card libraries
    as a clean no-op, auto-selects a 1-card library when ``selected_hand_ref`` is None,
    publicly announces revealed cards without retaining ``revealed_to`` in hand, and
    grants bonus life only if the matching printed front-face type actually enters hand.
    """
    from ..errors import GameRuleError

    spec, validated_life_selections = _validate_reveal_top_split_inputs(
        host,
        effect,
        actor=actor,
        stack_item=stack_item,
        zone_replacement_selections=zone_replacement_selections,
        life_replacement_selections=life_replacement_selections,
    )
    library = host.state.players[actor].zones["library"]
    revealed_ids = tuple(reversed(library[-spec.look_count:])) if library else ()
    revealed_cards = tuple(host.state.cards[object_id] for object_id in revealed_ids)
    revealed_refs = tuple(card.ref for card in revealed_cards)

    if not revealed_refs:
        if selected_hand_ref is not None:
            raise GameRuleError("Cannot select a card from an empty library")
        return RevealTopSplitHandGraveyardResult(
            revealed_refs=(), revealed_names=(), hand_ref=None, hand_destination=None,
            hand_in_hand=False, graveyard_refs=(), graveyard_destinations=(),
            hand_matched_bonus_type=False, bonus_life_requested=0, bonus_life_gained=0,
            short_library=True,
        )

    if len(revealed_refs) == 1 and selected_hand_ref is None:
        chosen_ref = revealed_refs[0]
    elif type(selected_hand_ref) is str and selected_hand_ref in revealed_refs:
        chosen_ref = selected_hand_ref
    else:
        raise GameRuleError("Selected card must match one of the revealed top cards")

    identities = {card.ref: _card_identity_and_type_line(host, card) for card in revealed_cards}
    revealed_names = tuple(identities[ref][0] for ref in revealed_refs)
    hand_matches_bonus = bool(
        spec.bonus_card_type is not None
        and type_line_has_card_type(identities[chosen_ref][1], spec.bonus_card_type)
    )
    try:
        hand_selections = _zone_selections_for_ref(zone_replacement_selections, chosen_ref)
        remainder_cards = tuple(card for card in revealed_cards if card.ref != chosen_ref)
        remainder_selections = {
            card.ref: _zone_selections_for_ref(zone_replacement_selections, card.ref)
            for card in remainder_cards
        }
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc

    hand_destination, hand_in_hand, graveyard_refs, graveyard_destinations = (
        _move_revealed_split_cards(
            host, actor=actor, revealed_cards=revealed_cards, revealed_refs=revealed_refs,
            chosen_ref=chosen_ref, hand_selections=hand_selections,
            remainder_cards=remainder_cards, remainder_selections=remainder_selections,
            reason=reason,
        )
    )
    bonus_life_requested = 0
    bonus_life_gained = 0
    if spec.has_bonus_life_gain and hand_in_hand and hand_matches_bonus:
        effective_source_ref = source_ref if source_ref is not None else getattr(source_card, "ref", None)
        bonus_life_requested, bonus_life_gained = _apply_bonus_life_gain(
            host, actor=actor, spec=spec, effective_source_ref=effective_source_ref,
            validated_life_selections=validated_life_selections, reason=reason,
        )
    return RevealTopSplitHandGraveyardResult(
        revealed_refs=revealed_refs, revealed_names=revealed_names, hand_ref=chosen_ref,
        hand_destination=hand_destination, hand_in_hand=hand_in_hand,
        graveyard_refs=graveyard_refs, graveyard_destinations=graveyard_destinations,
        hand_matched_bonus_type=hand_matches_bonus, bonus_life_requested=bonus_life_requested,
        bonus_life_gained=bonus_life_gained, short_library=len(revealed_refs) < spec.look_count,
    )


__all__ = [
    "BASE_DEPENDENCIES",
    "CAPABILITY",
    "DEPENDENCIES",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "RevealTopSplitHandGraveyardResult",
    "RevealTopSplitHandGraveyardSpec",
    "SPEC_FIELD",
    "SUPPORTED_CARD_TYPES",
    "TEMPLATE",
    "VERSION",
    "is_closed_reveal_top_split_hand_graveyard_program",
    "parse_reveal_top_split_hand_graveyard_effect",
    "resolve_reveal_top_split_hand_graveyard",
    "reveal_top_split_hand_graveyard_effect",
    "reveal_top_split_hand_graveyard_node_capabilities",
    "reveal_top_split_hand_graveyard_runtime_dependencies",
]
