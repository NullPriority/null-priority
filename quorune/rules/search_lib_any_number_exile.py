"""Neutral runtime and capability owner for searching your library for any number of matching cards and exiling them.

CR 406.1, 406.2, 608.2, 608.2c, 614.1, 701.23a, 701.23b, 701.23d, 701.24a:
"Search your library for any number of <land|nonland> cards, exile them, then
shuffle."

Key invariants:
- Parameterizes the card filter across ``"land"`` and ``"nonland"``.
- Supports choosing 0 cards (CR 701.23b) while still shuffling the library
  (CR 701.23d) unless searching is prohibited.
- A prohibited search does not move any cards, but still shuffles for the
  mandatory "then shuffle" clause (CR 701.20 / Mindlock Orb 2008-10-01).
- Validates all selected refs atomically before mutating any zone or shuffling:
  rejects duplicates, missing refs, cards not in the actor's library, and cards
  that do not match the requested filter with ``GameRuleError``.
- Moves chosen cards to the exile zone through the host's ``move_card`` hook
  when available (so destination replacements apply), then shuffles via the
  host's ``shuffle_library`` hook.
- Never leaks unselected hidden library contents in public log entries.
- Reuses existing trusted capabilities with zero new capability IDs required.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import thaw_value
from .effect_shape_walkers import contains_nested_key


FIELD = "search_lib_any_number_exile_version"
VERSION = 1
SPEC_FIELD = "search_lib_any_number_exile"
OPERATION = "search_lib_any_number_exile"
MECHANIC = "search-lib-any-number-exile"
TEMPLATE = "search-lib-any-number-exile-v1"

ALLOWED_CARD_FILTERS: frozenset[str] = frozenset({"land", "nonland"})

DEPENDENCIES: tuple[str, ...] = (
    "library.search.fixed_counted",
    "library.search.restriction.static",
    "library.shuffle.fixed_controller",
    "zone.change.destination_replacement",
)
RULE_REFERENCES: tuple[str, ...] = (
    "406.1",
    "406.2",
    "608.2",
    "608.2c",
    "614.1",
    "701.23a",
    "701.23b",
    "701.23d",
    "701.24a",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "card_filter"})
_PUBLIC_ZONES = frozenset({"battlefield", "graveyard", "exile", "stack", "command"})


@dataclass(frozen=True, slots=True)
class SearchLibAnyNumberExileSpec:
    """Closed spec for searching your library for any number of matching cards and exiling them."""

    card_filter: str
    controller: str = "$controller"

    def __post_init__(self) -> None:
        if type(self.card_filter) is not str or self.card_filter not in ALLOWED_CARD_FILTERS:
            raise ValueError(
                f"card_filter must be one of {sorted(ALLOWED_CARD_FILTERS)}"
            )
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("controller must be a nonempty string")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "card_filter": self.card_filter,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> SearchLibAnyNumberExileSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("search-lib-any-number-exile spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("search-lib-any-number-exile spec has invalid keys")
        return cls(
            card_filter=data["card_filter"],
            controller=data["controller"],
        )


@dataclass(frozen=True, slots=True)
class SearchLibAnyNumberExileResult:
    """Committed outcome of resolving one search-lib-any-number-exile effect."""

    actor: str
    card_filter: str
    prohibited: bool
    searched: bool
    shuffled: bool
    exiled_refs: tuple[str, ...]
    moved_object_ids: tuple[str, ...]


def search_lib_any_number_exile_effect(
    *,
    card_filter: str,
    controller: str = "$controller",
) -> dict[str, Any]:
    """Build the closed effect dict for searching any number of cards and exiling them."""
    spec = SearchLibAnyNumberExileSpec(
        card_filter=card_filter,
        controller=controller,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_search_lib_any_number_exile_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> SearchLibAnyNumberExileSpec:
    """Validate and decode one closed search-lib-any-number-exile effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("search-lib-any-number-exile effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError(
            "search-lib-any-number-exile effect has an invalid shape or version"
        )
    spec = SearchLibAnyNumberExileSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError(
            "search-lib-any-number-exile controller does not match expected controller"
        )
    return spec


def search_lib_any_number_exile_node_capabilities(
    effects: Any,
    target_schema: Any = None,
) -> tuple[str, ...]:
    """Return reused trusted capabilities when effects and target_schema match exactly."""
    if (
        target_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
    ):
        return ()
    try:
        parse_search_lib_any_number_exile_effect(
            effects[0],
            expected_controller="$controller",
        )
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def _program_shape_valid(program: Any) -> bool:
    if (
        getattr(program, "cost_schema", None) is not None
        or getattr(program, "target_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
    ):
        return False
    return (
        getattr(program, "event", None) == "resolve"
        and getattr(program, "active_zone", None) == "stack"
    )


def search_lib_any_number_exile_runtime_dependencies(
    program: Any,
) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching spell program."""
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = search_lib_any_number_exile_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "search-lib-any-number-exile requires its exact untargeted resolving spell program"
        )
    return required


def _card_types(host: Any, card: Any) -> set[str]:
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        return set()
    type_line = str(data.get("type_line") or "")
    if hasattr(host, "_type_parts"):
        parts = host._type_parts(type_line)
        if parts:
            return {str(tok).casefold() for tok in parts[0]}
    left = type_line.partition("\u2014")[0].partition("-")[0]
    return {tok.casefold() for tok in left.split() if tok.strip()}


def matches_card_filter(host: Any, card: Any, card_filter: str) -> bool:
    """Return True when ``card`` matches ``card_filter`` (``'land'`` or ``'nonland'``)."""
    types = _card_types(host, card)
    if card_filter == "land":
        return "land" in types
    if card_filter == "nonland":
        return bool(types) and "land" not in types
    return False


def eligible_library_cards(
    host: Any,
    seat: str,
    card_filter: str,
) -> tuple[Any, ...]:
    """Return cards in ``seat``'s library matching ``card_filter``, sorted by ref."""
    from .library_search_rules import library_search_object_ids

    player = host.state.players.get(seat)
    if player is None or not player.in_game:
        return ()
    library = library_search_object_ids(host, seat, "library", searching_player=seat)
    eligible: list[Any] = []
    for oid in library:
        card = host.state.cards.get(oid)
        if card is None or getattr(card, "zone", None) != "library":
            continue
        if matches_card_filter(host, card, card_filter):
            eligible.append(card)
    return tuple(sorted(eligible, key=lambda item: item.ref))


def _search_prohibited(host: Any, actor: str) -> bool:
    from .library_search_rules import library_search_constraint

    return bool(library_search_constraint(host, actor, library_owner=actor).prohibited)


def _move_card_to_exile(
    host: Any,
    card: Any,
    *,
    actor: str,
    source_ref: str | None,
    reason: str,
) -> Any:
    if hasattr(host, "move_card") and callable(host.move_card):
        from ..zone_transitions import ZoneTransitionOwner

        del source_ref
        return ZoneTransitionOwner(host).move_card(
            card.object_id,
            "exile",
            reason=reason,
            exiling_controller=actor,
            log=False,
        )
    owner = host.state.players[card.owner]
    lib = owner.zones["library"]
    if card.object_id in lib:
        lib.remove(card.object_id)
    exile_zone = owner.zones["exile"]
    if card.object_id not in exile_zone:
        exile_zone.append(card.object_id)
    card.zone = "exile"
    return card


def _log_search_outcome(
    host: Any,
    *,
    actor: str,
    source_ref: str | None,
    card_filter: str,
    moved_cards: Sequence[Any],
    shuffled: bool,
) -> None:
    """Publish public exile facts without leaking unselected hidden library contents."""
    public_cards = tuple(
        card
        for card in moved_cards
        if getattr(card, "zone", None) in _PUBLIC_ZONES
        and not getattr(card, "face_down", False)
    )
    public_details: dict[str, Any] = {
        "source": source_ref,
        "destination": "exile",
        "card_filter": card_filter,
        "controller": actor,
        "count": len(public_cards),
        "objects": [card.ref for card in public_cards],
        "shuffled": shuffled,
    }
    private_details: dict[str, Any] = {
        **public_details,
        "count": len(moved_cards),
        "objects": [card.ref for card in moved_cards],
    }
    host._log(
        actor,
        "library.search",
        f"{actor} searched library for {card_filter} cards and exiled {len(public_cards)} card(s).",
        public_details,
        importance=2,
        changed_objects=[card.object_id for card in public_cards],
        changed_players=[actor],
    )
    host._log(
        actor,
        "library.search.private",
        f"{actor} selected {len(moved_cards)} private search object(s).",
        private_details,
        visibility=[actor, "analyst"],
        importance=0,
        changed_objects=[card.object_id for card in moved_cards],
        changed_players=[actor],
    )


def _validate_selected_library_cards(
    host: Any,
    *,
    actor: str,
    card_filter: str,
    selected_refs: Sequence[str] | None,
) -> list[Any]:
    from ..errors import GameRuleError

    if selected_refs is None:
        raw_refs: tuple[str, ...] = ()
    elif isinstance(selected_refs, (list, tuple)):
        if any(type(ref) is not str or not ref for ref in selected_refs):
            raise GameRuleError("Selected card refs must be nonempty strings")
        raw_refs = tuple(selected_refs)
    else:
        raise GameRuleError("Selected card refs must be a list or tuple of strings")
    if len(set(raw_refs)) != len(raw_refs):
        raise GameRuleError("Selected card refs must be distinct")

    from .library_search_rules import library_search_object_ids

    library_oids = set(library_search_object_ids(host, actor, "library", searching_player=actor))
    by_ref = {
        card.ref: card
        for oid in library_oids
        if (card := host.state.cards.get(oid)) is not None and getattr(card, "zone", None) == "library"
    }
    selected_cards: list[Any] = []
    for ref in raw_refs:
        card = by_ref.get(ref)
        if card is None:
            raise GameRuleError(f"Selected card {ref!r} is not in {actor}'s library")
        if not matches_card_filter(host, card, card_filter):
            raise GameRuleError(f"Selected card {ref!r} does not match filter {card_filter!r}")
        selected_cards.append(card)
    return selected_cards


def resolve_search_lib_any_number_exile(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    selected_refs: Sequence[str] | None = None,
    source_card: Any | None = None,
    source_ref: str | None = None,
    reason: str = OPERATION,
    stack_item: Any | None = None,
) -> SearchLibAnyNumberExileResult:
    """Resolve one search-library-for-any-number-and-exile instruction atomically."""
    from ..errors import GameRuleError

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Search-lib-any-number-exile requires an active actor")
    try:
        spec = parse_search_lib_any_number_exile_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve search-lib-any-number-exile")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving spell")

    effective_source_ref = (
        source_ref
        if source_ref is not None
        else getattr(stack_item, "ref", None) or getattr(source_card, "ref", None)
    )
    if _search_prohibited(host, actor):
        shuffled = False
        if hasattr(host, "shuffle_library") and callable(host.shuffle_library):
            host.shuffle_library(actor, reason=reason)
            shuffled = True
        host._log(
            actor, "library.search.restricted", "Players cannot search libraries this turn.",
            {"source": effective_source_ref, "cause": reason}, importance=1,
        )
        return SearchLibAnyNumberExileResult(
            actor=actor, card_filter=spec.card_filter, prohibited=True,
            searched=False, shuffled=shuffled, exiled_refs=(), moved_object_ids=(),
        )

    selected_cards = _validate_selected_library_cards(
        host, actor=actor, card_filter=spec.card_filter, selected_refs=selected_refs,
    )
    moved_cards = [
        _move_card_to_exile(host, card, actor=actor, source_ref=effective_source_ref, reason=reason)
        for card in selected_cards
    ]
    if hasattr(host, "shuffle_library") and callable(host.shuffle_library):
        host.shuffle_library(actor, reason=reason)
    shuffled = True
    _log_search_outcome(
        host, actor=actor, source_ref=effective_source_ref,
        card_filter=spec.card_filter, moved_cards=moved_cards, shuffled=shuffled,
    )
    return SearchLibAnyNumberExileResult(
        actor=actor, card_filter=spec.card_filter, prohibited=False, searched=True,
        shuffled=shuffled,
        exiled_refs=tuple(card.ref for card in moved_cards),
        moved_object_ids=tuple(card.object_id for card in moved_cards),
    )


def is_closed_search_lib_any_number_exile_program(program: Any) -> bool:
    """True iff ``program`` carries every required trusted capability."""
    from .rdup_5_common import is_closed_native_program

    return is_closed_native_program(
        search_lib_any_number_exile_runtime_dependencies,
        program,
    )


__all__ = [
    "ALLOWED_CARD_FILTERS",
    "DEPENDENCIES",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "RULE_REFERENCES",
    "SPEC_FIELD",
    "TEMPLATE",
    "VERSION",
    "SearchLibAnyNumberExileResult",
    "SearchLibAnyNumberExileSpec",
    "eligible_library_cards",
    "matches_card_filter",
    "parse_search_lib_any_number_exile_effect",
    "resolve_search_lib_any_number_exile",
    "search_lib_any_number_exile_effect",
    "search_lib_any_number_exile_node_capabilities",
    "search_lib_any_number_exile_runtime_dependencies",
]
