"""Neutral runtime and validation owner for ETB private top-N look, optional keep 1 on top, rest to graveyard.

CR 400.2, 401.4, 404.1, 608.2c, 614.1, 701.16:
"When this creature enters, look at the top <N> cards of your library.
You may put one of those cards back on top of your library. Put the rest into your graveyard."
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import thaw_value
from .effect_shape_walkers import contains_nested_key
from .library_partition import LibraryPartitionError, commit_ordered_library_partition


FIELD = "etb_look_top_keep_one_mill_rest_version"
VERSION = 1
SPEC_FIELD = "etb_look_top_keep_one_mill_rest"
OPERATION = "etb_look_top_keep_one_mill_rest"
MECHANIC = "etb-look-top-keep-one-mill-rest"
TEMPLATE = "etb-look-top-keep-one-mill-rest-v1"

# Reuses existing trusted capabilities only (0 new capabilities).
DEPENDENCIES = (
    "library.select.fixed_controller",
    "zone.change.destination_replacement",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset(
    {
        "controller",
        "look_count",
        "keep_count",
        "public_reveal",
        "selected_destination",
        "remainder_destination",
    }
)
_SUPPORTED_ENTRY_VARIANTS = frozenset({None, "self", "source_enters"})


@dataclass(frozen=True, slots=True)
class EtbLookTopKeepOneMillRestSpec:
    """Closed specification for looking privately at top N, optionally keeping 1 on top, rest to graveyard."""

    controller: str = "$controller"
    look_count: int = 3
    keep_count: int = 1
    public_reveal: bool = False
    selected_destination: str = "library_top"
    remainder_destination: str = "graveyard"

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Controller must be a nonempty string")
        if type(self.look_count) is not int or self.look_count < 2:
            raise ValueError("look_count must be an integer >= 2")
        if type(self.keep_count) is not int or self.keep_count != 1:
            raise ValueError("keep_count must be 1")
        if type(self.public_reveal) is not bool or self.public_reveal is not False:
            raise ValueError("public_reveal must be False")
        if self.selected_destination != "library_top":
            raise ValueError(f"Unsupported selected_destination: {self.selected_destination!r}")
        if self.remainder_destination != "graveyard":
            raise ValueError(f"Unsupported remainder_destination: {self.remainder_destination!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "look_count": self.look_count,
            "keep_count": self.keep_count,
            "public_reveal": self.public_reveal,
            "selected_destination": self.selected_destination,
            "remainder_destination": self.remainder_destination,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> EtbLookTopKeepOneMillRestSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("ETB look-top keep-one mill-rest spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("ETB look-top keep-one mill-rest spec has invalid keys")
        return cls(
            controller=data["controller"],
            look_count=data["look_count"],
            keep_count=data["keep_count"],
            public_reveal=data["public_reveal"],
            selected_destination=data["selected_destination"],
            remainder_destination=data["remainder_destination"],
        )


@dataclass(frozen=True, slots=True)
class EtbLookTopKeepOneMillRestResult:
    """Committed outcome of resolving one private look-top keep-one mill-rest instruction."""

    looked_refs: tuple[str, ...]
    kept_ref: str | None
    kept_on_top: bool
    graveyard_refs: tuple[str, ...]
    graveyard_destinations: tuple[str, ...]
    short_library: bool


def etb_look_top_keep_one_mill_rest_effect(
    *,
    look_count: int = 3,
    controller: str = "$controller",
) -> dict[str, Any]:
    """Build the closed effect dict for a private look-top keep-one mill-rest instruction."""
    spec = EtbLookTopKeepOneMillRestSpec(
        controller=controller,
        look_count=look_count,
        keep_count=1,
        public_reveal=False,
        selected_destination="library_top",
        remainder_destination="graveyard",
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_etb_look_top_keep_one_mill_rest_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> EtbLookTopKeepOneMillRestSpec:
    """Validate and decode one closed look-top keep-one mill-rest effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("ETB look-top keep-one mill-rest effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("ETB look-top keep-one mill-rest effect has an invalid shape or version")
    spec = EtbLookTopKeepOneMillRestSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("ETB look-top keep-one mill-rest controller does not match expected controller")
    return spec


def etb_look_top_keep_one_mill_rest_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required existing capabilities when effects/schema match this owner exactly."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_etb_look_top_keep_one_mill_rest_effect(
            effects[0],
            expected_controller="$controller",
        )
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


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
    if event in {"permanent.enter", "permanent.enter.self"} and active_zone == "battlefield":
        variant = getattr(program, "variant", None)
        return variant in _SUPPORTED_ENTRY_VARIANTS
    return False


def etb_look_top_keep_one_mill_rest_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required existing runtime capabilities for a matching program."""
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = etb_look_top_keep_one_mill_rest_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "ETB look-top keep-one mill-rest requires an exact untargeted battlefield ETB trigger program"
        )
    return required


def is_closed_etb_look_top_keep_one_mill_rest_program(program: Any) -> bool:
    """Return True iff ``program`` is a closed, valid program for this owner."""
    try:
        return bool(etb_look_top_keep_one_mill_rest_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError):
        return False


def _validate_inputs(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    stack_item: Any | None,
    zone_replacement_selections: Mapping[str, Sequence[Any]] | Sequence[Any] | None,
) -> EtbLookTopKeepOneMillRestSpec:
    from ..errors import GameRuleError

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("ETB look-top keep-one mill-rest requires an active acting player")
    if actor not in host.state.players:
        raise GameRuleError("Acting player has no player state")

    try:
        spec = parse_etb_look_top_keep_one_mill_rest_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve ETB look-top keep-one mill-rest")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")

    if zone_replacement_selections is not None and (
        isinstance(zone_replacement_selections, (str, bytes))
        or not isinstance(zone_replacement_selections, (Mapping, Sequence))
    ):
        raise GameRuleError("Zone replacement selections must be a mapping or sequence")
    return spec


def _selections_for_remainder(
    selections: Mapping[str, Sequence[Any]] | Sequence[Any] | None,
    remainder_cards: tuple[Any, ...],
) -> tuple[Any, ...]:
    if selections is None:
        return ()
    if isinstance(selections, Mapping):
        entries: list[Any] = []
        for card in remainder_cards:
            entry = selections.get(card.ref)
            if entry is None:
                entries.append(None)
            elif isinstance(entry, Sequence) and not isinstance(entry, (str, bytes)):
                entries.extend(entry)
            else:
                entries.append(entry)
        return tuple(entries)
    return tuple(selections)


def resolve_etb_look_top_keep_one_mill_rest(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    kept_ref: str | None = None,
    reason: str = OPERATION,
    stack_item: Any | None = None,
    zone_replacement_selections: Mapping[str, Sequence[Any]] | Sequence[Any] | None = None,
) -> EtbLookTopKeepOneMillRestResult:
    """Resolve private look at top N, optionally keep 1 on top, move the rest to graveyard.

    Fails closed before mutation on invalid actor, controller, spec, or selection.
    Keeps looked-at and kept card identities private to ``actor`` and routes remainder
    moves through ``ZoneTransitionOwner.move_cards_simultaneously`` so destination
    replacement effects apply cleanly.
    """
    from ..errors import GameRuleError
    from ..semantic_runtime import RevealLibraryCardsIntent
    from ..zone_transitions import ZoneTransitionOwner

    spec = _validate_inputs(
        host,
        effect,
        actor=actor,
        stack_item=stack_item,
        zone_replacement_selections=zone_replacement_selections,
    )
    library = host.state.players[actor].zones["library"]
    looked_ids = tuple(reversed(library[-spec.look_count:])) if library else ()
    looked_cards = tuple(host.state.cards[object_id] for object_id in looked_ids)
    looked_refs = tuple(card.ref for card in looked_cards)

    if not looked_refs:
        if kept_ref is not None:
            raise GameRuleError("Cannot keep a card from an empty library")
        return EtbLookTopKeepOneMillRestResult(
            looked_refs=(),
            kept_ref=None,
            kept_on_top=False,
            graveyard_refs=(),
            graveyard_destinations=(),
            short_library=True,
        )

    if kept_ref is not None and (type(kept_ref) is not str or kept_ref not in looked_refs):
        raise GameRuleError("Kept card must be one of the looked-at top cards")

    # Privately expose the looked-at cards only to the controller.
    host.reveal_library_cards_intent(
        RevealLibraryCardsIntent(
            actor=actor,
            player=actor,
            viewer=actor,
            refs_top_first=looked_refs,
            reason=reason,
            public=False,
        )
    )

    remainder_cards = tuple(card for card in looked_cards if card.ref != kept_ref)
    replacement_selections = _selections_for_remainder(zone_replacement_selections, remainder_cards)
    changes = [(card.object_id, "graveyard") for card in remainder_cards]
    moved_destinations: dict[str, str] = {}
    if changes:
        ZoneTransitionOwner(host).move_cards_simultaneously(
            changes,
            reason=reason,
            log=False,
            replacement_selections=replacement_selections,
        )
        for card in remainder_cards:
            moved_destinations[card.ref] = host.state.cards[card.object_id].zone

    kept_on_top = False
    if kept_ref is not None:
        kept_card = next(card for card in looked_cards if card.ref == kept_ref)
        current_library = host.state.players[actor].zones["library"]
        if kept_card.object_id not in current_library:
            raise GameRuleError("A kept top card left the library before completion")
        try:
            commit_ordered_library_partition(current_library, top_top_first=(kept_card.object_id,))
        except LibraryPartitionError as exc:
            raise GameRuleError(str(exc)) from exc
        # Ensure kept card remains private to the controller.
        kept_card.known_to = [actor]
        kept_card.revealed_to = []
        kept_on_top = True

    graveyard_refs = tuple(card.ref for card in remainder_cards)
    graveyard_destinations = tuple(moved_destinations[ref] for ref in graveyard_refs)
    host._log(
        actor,
        "library.selection",
        f"{actor} kept {int(kept_on_top)} looked-at card(s) on top and put {len(graveyard_refs)} into graveyard.",
        {
            "player": actor,
            "looked_count": len(looked_refs),
            "selected_count": int(kept_on_top),
            "remainder_count": len(graveyard_refs),
            "selected_destination": "library_top",
            "remainder_destination": "graveyard",
            "reason": reason,
        },
        visibility=[actor, "analyst"],
        importance=1,
        changed_objects=[card.object_id for card in looked_cards],
        changed_players=[actor],
    )
    return EtbLookTopKeepOneMillRestResult(
        looked_refs=looked_refs,
        kept_ref=kept_ref,
        kept_on_top=kept_on_top,
        graveyard_refs=graveyard_refs,
        graveyard_destinations=graveyard_destinations,
        short_library=len(looked_refs) < spec.look_count,
    )


__all__ = [
    "DEPENDENCIES",
    "EtbLookTopKeepOneMillRestResult",
    "EtbLookTopKeepOneMillRestSpec",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "TEMPLATE",
    "VERSION",
    "etb_look_top_keep_one_mill_rest_effect",
    "etb_look_top_keep_one_mill_rest_node_capabilities",
    "etb_look_top_keep_one_mill_rest_runtime_dependencies",
    "is_closed_etb_look_top_keep_one_mill_rest_program",
    "parse_etb_look_top_keep_one_mill_rest_effect",
    "resolve_etb_look_top_keep_one_mill_rest",
]
