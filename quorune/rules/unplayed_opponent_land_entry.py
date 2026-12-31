"""Neutral runtime and capability owner for unplayed opponent land-entry subtype search.

CR 101.2, 205.3i, 207.2c, 305.1, 305.4, 400.7, 603.2, 603.2h, 603.5, 608.2c, 701.23a, 701.23b, 701.24:
"[<Ability word> — ]Whenever one or more lands enter under an opponent's control
without being played, you may search your library for a/an <land_subtype> card,
put it onto the battlefield tapped, then shuffle. Do this only once each turn."

Semantic contract:
- Triggers on ``permanent.enter`` when one or more lands enter the battlefield
  under an opponent's control (``TeamLedger.are_opponents``; excludes self and
  teammates, handles FFA and team games) without being played as a land play
  special action (CR 305.1 / 305.4).
- Coalesced per ``(source, ability, entering_opponent)`` via
  ``one_or_more_event_batch`` so multiple lands entering simultaneously under
  the same opponent produce one trigger, while distinct opponents entering
  simultaneously each produce their own trigger.
- "Do this only once each turn" uses per-incarnation, per-controller optional
  result tracking backed by ``trigger_optional_result_used`` in turn history:
  - Declining (``accept=False``) does NOT spend the turn's use; the ability may
    trigger and be used again later that turn.
  - A prohibited search does NOT spend the turn's use and does not shuffle.
  - Choosing to search (``accept=True``), including fail-to-find in a hidden
    zone (CR 701.23b), shuffles the library and spends the turn's use for that
    ``(source_logical_object_id, program_key, controller)``.
  - Leaving the battlefield and re-entering yields a new incarnation with a
    fresh once-per-turn budget; advancing the turn resets the budget.
  - Two pending triggers from the same incarnation share the single use; the
    second sees ``already_used_this_turn=True`` and performs no search/shuffle.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..errors import GameRuleError
from ..library_search_selectors import SEARCH_LAND_SUBTYPES
from ..replacement.immutable import FrozenMap, thaw_value
from ..team import TeamLedger
from ..turn_history import current_turn_history_events
from .effect_shape_walkers import contains_nested_key
from .rdup_5_common import is_closed_native_program


FIELD = "unplayed_opponent_land_entry_version"
VERSION = 1
SPEC_FIELD = "unplayed_opponent_land_entry"
OPERATION = "unplayed_opponent_land_entry"
EVENT = "permanent.enter"
ACTIVE_ZONE = "battlefield"
VARIANT = "one_or_more_unplayed_opponent_lands"
CAPABILITY = "trigger.land_entry.unplayed_opponent_optional_subtype_search_once"
MECHANIC = "unplayed-opponent-land-entry-search"
TEMPLATE = "unplayed-opponent-land-entry-subtype-search-once-v1"
ONE_OR_MORE_COVERAGE = "one_or_more_event_batch"
USAGE_HISTORY_KIND = "trigger_optional_result_used"

TRIGGER_LIMIT_DICT: dict[str, Any] = {
    "schema_version": 3,
    "kind": "optional_result_once_per_turn",
}

CORE_MECHANICS: tuple[str, ...] = (
    "cr-305-lands",
    "cr-603-handling-triggered-abilities",
    "cr-608-resolving-spells-and-abilities",
    "cr-701-keyword-actions",
    MECHANIC,
)

REQUIRED_COVERAGE: frozenset[str] = frozenset(
    {
        CURRENT_ABILITY_FRAGMENT_COVERAGE,
        ONE_OR_MORE_COVERAGE,
    }
)

_DISALLOWED_COVERAGE: frozenset[str] = frozenset({"intervening_condition"})

# One new capability owns the unplayed-opponent-land trigger condition/batching
# and its optional subtype-search once-per-turn usage contract; all remaining
# dependencies reuse existing trusted capabilities.
DEPENDENCIES: tuple[str, ...] = (
    CAPABILITY,
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "trigger.usage.once_per_turn_optional_result",
    "library.search.fixed_counted",
    "library.shuffle.fixed_controller",
    "effect.choice.optional_fixed",
    "zone.change.destination_replacement",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset(
    {"controller", "land_subtype", "optional", "tapped", "once_per_turn"}
)
_PUBLIC_ZONES = frozenset({"battlefield", "graveyard", "exile", "command"})
_PLAYED_LAND_EXACT_CAUSES = frozenset({"land play"})


@dataclass(frozen=True, slots=True)
class UnplayedOpponentLandEntrySpec:
    """Closed specification for the optional once-per-turn land-subtype search."""

    controller: str = "$controller"
    land_subtype: str = "plains"
    optional: bool = True
    tapped: bool = True
    once_per_turn: bool = True

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError(
                "Unplayed-opponent-land-entry controller must be a nonempty string"
            )
        if (
            type(self.land_subtype) is not str
            or not self.land_subtype
            or self.land_subtype != self.land_subtype.casefold()
            or self.land_subtype not in SEARCH_LAND_SUBTYPES
        ):
            raise ValueError(
                "Unsupported land subtype for unplayed-opponent-land-entry: "
                f"{self.land_subtype!r}"
            )
        if type(self.optional) is not bool or self.optional is not True:
            raise ValueError("Unplayed-opponent-land-entry requires optional=True")
        if type(self.tapped) is not bool or self.tapped is not True:
            raise ValueError("Unplayed-opponent-land-entry requires tapped=True")
        if type(self.once_per_turn) is not bool or self.once_per_turn is not True:
            raise ValueError("Unplayed-opponent-land-entry requires once_per_turn=True")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "land_subtype": self.land_subtype,
            "optional": self.optional,
            "tapped": self.tapped,
            "once_per_turn": self.once_per_turn,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> UnplayedOpponentLandEntrySpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Unplayed-opponent-land-entry spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Unplayed-opponent-land-entry spec has invalid keys")
        return cls(
            controller=data["controller"],
            land_subtype=data["land_subtype"],
            optional=data["optional"],
            tapped=data["tapped"],
            once_per_turn=data["once_per_turn"],
        )


@dataclass(frozen=True, slots=True)
class UnplayedOpponentLandEntryResult:
    """Committed outcome of resolving one unplayed-opponent-land-entry search."""

    accepted: bool
    already_used_this_turn: bool
    prohibited: bool
    searched: bool
    shuffled: bool
    found_ref: str | None
    object_id: str | None
    logical_object_id: str | None
    destination: str | None
    controller: str | None
    tapped: bool | None
    fail_to_find: bool


def unplayed_opponent_land_entry_condition() -> dict[str, Any]:
    """Return the closed event condition for unplayed opponent land entries."""
    return {
        "all": [
            {"field": "types", "op": "contains_any", "value": ["land"]},
            {"field": "controller", "op": "opponent_of", "value": "$source.controller"},
            {"field": "played_land", "op": "eq", "value": False},
        ]
    }


def unplayed_opponent_land_entry_effect(
    *,
    controller: str = "$controller",
    land_subtype: str = "plains",
    optional: bool = True,
    tapped: bool = True,
    once_per_turn: bool = True,
) -> dict[str, Any]:
    """Build the closed effect dict for this mechanic owner."""
    spec = UnplayedOpponentLandEntrySpec(
        controller=controller,
        land_subtype=land_subtype,
        optional=optional,
        tapped=tapped,
        once_per_turn=once_per_turn,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_unplayed_opponent_land_entry_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> UnplayedOpponentLandEntrySpec:
    """Validate and decode one closed unplayed-opponent-land-entry effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Unplayed-opponent-land-entry effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError(
            "Unplayed-opponent-land-entry effect has an invalid shape or version"
        )
    spec = UnplayedOpponentLandEntrySpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError(
            "Unplayed-opponent-land-entry controller does not match expected controller"
        )
    return spec


def _matches_condition(condition: Any) -> bool:
    if not isinstance(condition, Mapping):
        return False
    try:
        return thaw_value(condition) == unplayed_opponent_land_entry_condition()
    except (TypeError, ValueError):
        return False


def _matches_trigger_limit(trigger_limit: Any) -> bool:
    if not isinstance(trigger_limit, Mapping):
        return False
    try:
        thawed = thaw_value(trigger_limit)
    except (TypeError, ValueError):
        return False
    return (
        isinstance(thawed, Mapping)
        and set(thawed) == {"schema_version", "kind"}
        and type(thawed.get("schema_version")) is int
        and thawed.get("schema_version") == 3
        and thawed.get("kind") == "optional_result_once_per_turn"
    )


def unplayed_opponent_land_entry_node_capabilities(
    effects: Any,
    target_schema: Any,
    *,
    cost_schema: Any = None,
    trigger_limit: Any = None,
    mechanic_ids: Iterable[str] = (),
) -> tuple[str, ...]:
    """Return required capabilities iff effects, schema, limit, and mechanics match."""
    if (
        target_schema is not None
        or cost_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
    ):
        return ()
    if trigger_limit is not None and not _matches_trigger_limit(trigger_limit):
        return ()
    if mechanic_ids and MECHANIC not in set(mechanic_ids):
        return ()
    try:
        parse_unplayed_opponent_land_entry_effect(
            effects[0],
            expected_controller="$controller",
        )
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def unplayed_opponent_land_entry_program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return capability dependencies for a matching trigger program."""
    if program is None:
        return ()
    effects = getattr(program, "effects", ()) or ()
    secondary = (
        getattr(program, "target_schema", None),
        getattr(program, "handlers", ()) or (),
        getattr(program, "cost_schema", None),
        getattr(program, "event_condition", None),
    )
    deps = set(getattr(program, "capability_dependencies", ()) or ())
    provenance = getattr(program, "provenance", None) or {}
    claims_owner = (
        CAPABILITY in deps
        or provenance.get("template_id") == TEMPLATE
        or contains_nested_key((effects, *secondary), FIELD)
    )
    if not claims_owner:
        return ()

    ability_id = str(getattr(program, "ability_id", "") or "")
    coverage = set(getattr(program, "coverage", ()) or ())
    valid = (
        getattr(program, "event", None) == EVENT
        and getattr(program, "active_zone", None) == ACTIVE_ZONE
        and ability_id.startswith("trigger:")
        and _matches_condition(getattr(program, "event_condition", None))
        and _matches_trigger_limit(getattr(program, "trigger_limit", None))
        and getattr(program, "target_schema", None) is None
        and getattr(program, "cost_schema", None) is None
        and not (getattr(program, "handlers", ()) or ())
        and getattr(program, "destination", None) is None
        and not contains_nested_key(secondary, FIELD)
        and REQUIRED_COVERAGE.issubset(coverage)
        and not _DISALLOWED_COVERAGE.intersection(coverage)
        and isinstance(effects, (list, tuple))
        and len(effects) == 1
    )
    if not valid:
        raise ValueError(
            "Unplayed-opponent-land-entry requires its exact untargeted batched "
            "once-per-turn optional battlefield trigger program"
        )
    parse_unplayed_opponent_land_entry_effect(
        effects[0],
        expected_controller="$controller",
    )
    return DEPENDENCIES


def is_unplayed_opponent_land_entry_program(program: Any) -> bool:
    """Return True iff ``program`` is a valid unplayed-opponent-land-entry trigger."""
    try:
        return bool(unplayed_opponent_land_entry_program_dependencies(program))
    except ValueError:
        return False


def is_closed_unplayed_opponent_land_entry_program(program: Any) -> bool:
    """Return True iff ``program`` carries every required capability dependency."""
    return is_closed_native_program(
        unplayed_opponent_land_entry_program_dependencies,
        program,
    )


def is_played_land_entry_context(context: Mapping[str, Any]) -> bool:
    """Determine whether a ``permanent.enter`` event came from playing a land (CR 305.1).

    Checks an explicit boolean ``played_land`` field when present (failing closed
    on non-boolean values). Otherwise inspects ``cause`` against the engine's
    land-play special-action markers (``"land play"`` or ``"<source> land play"``).
    """
    if not isinstance(context, Mapping):
        raise ValueError("Land-entry context must be a mapping")
    if "played_land" in context:
        flag = context["played_land"]
        if type(flag) is not bool:
            raise ValueError("played_land event context flag must be a boolean")
        return flag
    cause = context.get("cause")
    if cause is None:
        return False
    if type(cause) is not str:
        raise ValueError("Land-entry cause must be a string or None")
    normalized = " ".join(cause.strip().casefold().split())
    return (
        normalized in _PLAYED_LAND_EXACT_CAUSES
        or normalized.endswith(" land play")
    )


def event_matches_unplayed_opponent_land_entry(
    host: Any,
    *,
    source_controller: str,
    context: Mapping[str, Any],
) -> bool:
    """Return True iff one ``permanent.enter`` event qualifies for this trigger.

    Qualifies when:
    - ``"land"`` is among the entering permanent's types.
    - The entering permanent's controller is an opponent of ``source_controller``
      according to ``TeamLedger.read(host.state).are_opponents`` (excludes self
      and teammates; supports 2P, FFA, and team games).
    - The land did NOT enter from being played (CR 305.1 / 305.4).
    """
    if type(source_controller) is not str or not source_controller:
        raise ValueError("source_controller must be a nonempty seat string")
    if not isinstance(context, Mapping):
        raise ValueError("Land-entry context must be a mapping")
    raw_types = context.get("types") or ()
    types = {str(item).casefold() for item in raw_types}
    if "land" not in types:
        return False
    entering_controller = context.get("controller")
    if type(entering_controller) is not str or not entering_controller:
        return False
    if not TeamLedger.read(host.state).are_opponents(
        source_controller,
        entering_controller,
    ):
        return False
    return not is_played_land_entry_context(context)


def qualifying_unplayed_opponent_land_batches(
    host: Any,
    *,
    source_controller: str,
    entries: Sequence[Mapping[str, Any]],
) -> tuple[tuple[Mapping[str, Any], ...], ...]:
    """Coalesce simultaneous qualifying land entries into one batch per opponent.

    Multiple lands entering simultaneously under the same opponent yield a
    single batch (triggering once). Distinct opponents entering simultaneously
    yield separate batches ordered by APNAP seat order (falling back to first-
    seen order when seats are outside ``apnap_order``).
    """
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for entry in entries:
        if not event_matches_unplayed_opponent_land_entry(
            host,
            source_controller=source_controller,
            context=entry,
        ):
            continue
        seat = str(entry["controller"])
        grouped.setdefault(seat, []).append(entry)
    if not grouped:
        return ()
    apnap = tuple(getattr(host, "apnap_order", lambda: ())() or ())
    ordered_seats: list[str] = [seat for seat in apnap if seat in grouped]
    for seat in grouped:
        if seat not in ordered_seats:
            ordered_seats.append(seat)
    return tuple(tuple(grouped[seat]) for seat in ordered_seats)


def unplayed_opponent_land_entry_aggregation_scope(
    program: Any,
    context: Mapping[str, Any],
) -> dict[str, Any]:
    """Return the per-entering-opponent coalescing scope for ``permanent.enter``."""
    if not unplayed_opponent_land_entry_program_dependencies(program):
        return {}
    if not isinstance(context, Mapping):
        raise ValueError(
            "Unplayed-opponent-land-entry aggregation requires mapping context"
        )
    entering_controller = context.get("controller")
    if type(entering_controller) is not str or not entering_controller:
        raise ValueError(
            "Unplayed-opponent-land-entry aggregation requires a nonempty controller"
        )
    return {"controller": entering_controller}


def optional_land_search_usage_available(
    host: Any,
    *,
    source_logical_object_id: str,
    program_key: str,
    controller: str,
) -> bool:
    """Return True iff this incarnation/ability/controller has not yet searched this turn."""
    if (
        type(source_logical_object_id) is not str
        or not source_logical_object_id
        or type(program_key) is not str
        or not program_key
        or type(controller) is not str
        or not controller
    ):
        raise ValueError(
            "Optional land-search usage check requires nonempty incarnation, "
            "program key, and controller"
        )
    state = host.state
    history = state.turn_history
    if (
        history is None
        or history.schema_version != 1
        or history.turn_sequence != state.turn_sequence
    ):
        raise ValueError(
            "Optional land-search usage check requires authoritative turn history"
        )
    events = current_turn_history_events(
        history,
        turn_sequence=state.turn_sequence,
        kind=USAGE_HISTORY_KIND,
    )
    return not any(
        event.object_incarnation == source_logical_object_id
        and event.target == program_key
        and event.actor == controller
        for event in events
    )


def commit_optional_land_search_usage(
    host: Any,
    *,
    source_logical_object_id: str,
    program_key: str,
    controller: str,
) -> None:
    """Record one committed optional search use for this turn and incarnation."""
    if not optional_land_search_usage_available(
        host,
        source_logical_object_id=source_logical_object_id,
        program_key=program_key,
        controller=controller,
    ):
        raise GameRuleError(
            "Unplayed-opponent-land-entry optional search was already used this turn"
        )
    host._record_turn_history(
        USAGE_HISTORY_KIND,
        actor=controller,
        object_incarnation=source_logical_object_id,
        target=program_key,
        target_kind="ability_program",
    )


def _card_has_land_subtype(host: Any, card: Any, land_subtype: str) -> bool:
    """CR 205.3i: match land subtype strictly (includes nonbasic duals/snow/land creatures)."""
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        return False
    card_types, subtypes, _ = host._type_parts(str(data.get("type_line") or ""))
    return (
        "land" in {str(item).casefold() for item in card_types}
        and land_subtype in {str(item).casefold() for item in subtypes}
    )


def eligible_unplayed_land_search_cards(
    host: Any,
    *,
    actor: str,
    land_subtype: str,
) -> tuple[Any, ...]:
    """Return matching cards within ``actor``'s currently searchable library window."""
    from .library_search_rules import library_search_object_ids

    if land_subtype not in SEARCH_LAND_SUBTYPES:
        raise ValueError(f"Unsupported land subtype: {land_subtype!r}")
    object_ids = library_search_object_ids(
        host,
        actor,
        "library",
        searching_player=actor,
    )
    candidates: list[Any] = []
    for object_id in object_ids:
        card = host.state.cards.get(object_id)
        if card is None or card.zone != "library" or card.owner != actor:
            continue
        if _card_has_land_subtype(host, card, land_subtype):
            candidates.append(card)
    candidates.sort(key=lambda entry: (entry.ref, entry.object_id))
    return tuple(candidates)


def _log_search_outcome(
    host: Any,
    *,
    actor: str,
    source_ref: str,
    moved_card: Any | None,
) -> None:
    """Publish public count/destination facts without leaking hidden library contents."""
    moved = (moved_card,) if moved_card is not None else ()
    public_cards = tuple(
        card
        for card in moved
        if card.zone in _PUBLIC_ZONES and not getattr(card, "face_down", False)
    )
    public_details: dict[str, Any] = {
        "source": source_ref,
        "destination": "battlefield",
        "controller": actor,
        "count": len(public_cards),
        "revealed": False,
        "objects": [card.ref for card in public_cards],
    }
    if len(public_cards) == 1:
        public_details["object"] = public_cards[0].ref

    private_details: dict[str, Any] = {
        **public_details,
        "count": len(moved),
        "objects": [card.ref for card in moved],
    }
    host._log(
        actor,
        "library.search",
        f"{actor} searched library and found {len(public_cards)} card(s).",
        public_details,
        importance=2,
        changed_objects=[card.object_id for card in public_cards],
        changed_players=[actor],
    )
    host._log(
        actor,
        "library.search.private",
        f"{actor} selected {len(moved)} private search object(s).",
        private_details,
        visibility=[actor, "analyst"],
        importance=0,
        changed_objects=[card.object_id for card in moved],
        changed_players=[actor],
    )


def _no_unplayed_search_result(
    *,
    accepted: bool,
    already_used_this_turn: bool = False,
    prohibited: bool = False,
) -> UnplayedOpponentLandEntryResult:
    """Build a result for a resolution that did not search or shuffle."""
    return UnplayedOpponentLandEntryResult(
        accepted=accepted,
        already_used_this_turn=already_used_this_turn,
        prohibited=prohibited,
        searched=False,
        shuffled=False,
        found_ref=None,
        object_id=None,
        logical_object_id=None,
        destination=None,
        controller=None,
        tapped=None,
        fail_to_find=False,
    )


def _validate_unplayed_land_entry_inputs(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    source_logical_object_id: str,
    program_key: str,
    accept: bool,
    selected_ref: str | None,
    stack_item: Any | None,
) -> tuple[UnplayedOpponentLandEntrySpec, bool]:
    """Validate actor, spec, flags, and turn-history availability before mutation."""
    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError(
            "Unplayed-opponent-land-entry requires an active acting player"
        )
    try:
        spec = parse_unplayed_opponent_land_entry_effect(
            effect,
            expected_controller="$controller",
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")
    if type(accept) is not bool:
        raise GameRuleError(
            "Unplayed-opponent-land-entry accept flag must be a boolean"
        )
    if not accept and selected_ref is not None:
        raise GameRuleError("Cannot select a card when declining the search")

    try:
        available = optional_land_search_usage_available(
            host,
            source_logical_object_id=source_logical_object_id,
            program_key=program_key,
            controller=actor,
        )
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    return spec, available


def _select_unplayed_land_card(
    host: Any,
    *,
    actor: str,
    land_subtype: str,
    selected_ref: str | None,
) -> Any | None:
    """Validate and return the chosen library card before mutating state."""
    if selected_ref is None:
        return None
    if type(selected_ref) is not str or not selected_ref:
        raise GameRuleError("Selected card reference must be a nonempty string")
    candidates = eligible_unplayed_land_search_cards(
        host,
        actor=actor,
        land_subtype=land_subtype,
    )
    chosen = {card.ref: card for card in candidates}.get(selected_ref)
    if chosen is None:
        raise GameRuleError(
            f"Selected card is not an eligible {land_subtype} land card "
            "in your library"
        )
    return chosen


def resolve_unplayed_opponent_land_entry(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    source_logical_object_id: str,
    program_key: str,
    accept: bool = True,
    selected_ref: str | None = None,
    source_ref: str | None = None,
    reason: str = OPERATION,
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
    stack_item: Any | None = None,
) -> UnplayedOpponentLandEntryResult:
    """Resolve one optional once-per-turn land-subtype search onto the battlefield tapped.

    Fails closed before mutation on invalid inputs/selections, preserves the turn's use
    when already used, declined (CR 603.5), or prohibited (CR 101.2 / 701.23), and
    consumes the turn's use after searching (including fail-to-find) and shuffling.
    """
    from ..zone_transitions import ZoneTransitionOwner
    from .library_search_rules import library_search_constraint
    from .opponent_library_search import own_library_search_scope

    spec, available = _validate_unplayed_land_entry_inputs(
        host,
        effect,
        actor=actor,
        source_logical_object_id=source_logical_object_id,
        program_key=program_key,
        accept=accept,
        selected_ref=selected_ref,
        stack_item=stack_item,
    )
    if not available:
        return _no_unplayed_search_result(accepted=False, already_used_this_turn=True)
    if not accept:
        return _no_unplayed_search_result(accepted=False)
    if library_search_constraint(host, actor, library_owner=actor).prohibited:
        return _no_unplayed_search_result(accepted=True, prohibited=True)

    chosen = _select_unplayed_land_card(
        host,
        actor=actor,
        land_subtype=spec.land_subtype,
        selected_ref=selected_ref,
    )
    effective_source_ref = (
        source_ref
        if source_ref is not None
        else getattr(stack_item, "ref", None)
    ) or OPERATION

    owner = ZoneTransitionOwner(host)
    moved_card = None
    with own_library_search_scope(host, searcher=actor, owner=actor):
        if chosen is not None:
            moved_card = owner.move_card(
                chosen.object_id,
                "battlefield",
                controller=actor,
                putting_player=actor,
                tapped=spec.tapped,
                reason=reason,
                log=False,
                replacement_selections=replacement_selections,
            )
        _log_search_outcome(
            host,
            actor=actor,
            source_ref=effective_source_ref,
            moved_card=moved_card,
        )
        owner.shuffle_library(actor, reason=f"{reason} resolved")
        commit_optional_land_search_usage(
            host,
            source_logical_object_id=source_logical_object_id,
            program_key=program_key,
            controller=actor,
        )

    return UnplayedOpponentLandEntryResult(
        accepted=True,
        already_used_this_turn=False,
        prohibited=False,
        searched=True,
        shuffled=True,
        found_ref=moved_card.ref if moved_card is not None else None,
        object_id=moved_card.object_id if moved_card is not None else None,
        logical_object_id=(
            moved_card.logical_object_id if moved_card is not None else None
        ),
        destination=moved_card.zone if moved_card is not None else None,
        controller=moved_card.controller if moved_card is not None else None,
        tapped=moved_card.tapped if moved_card is not None else None,
        fail_to_find=moved_card is None,
    )


def prepare_unplayed_opponent_land_entry(
    effect: Mapping[str, Any],
    context: Any,
) -> Any:
    """Prepare the private optional search choice without leaking library contents."""
    from ..semantic_choices.model import (
        ObjectChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    try:
        spec = parse_unplayed_opponent_land_entry_effect(
            effect,
            expected_controller="$controller",
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc

    source_logical_object_id = getattr(context, "source_logical_object_id", None)
    program_key = (
        getattr(context, "program_key", None)
        or getattr(context, "semantic_program_id", None)
    )
    if (
        type(source_logical_object_id) is not str
        or not source_logical_object_id
        or type(program_key) is not str
        or not program_key
    ):
        raise SemanticChoiceError(
            "Unplayed-opponent-land-entry requires bound source incarnation and program key"
        )

    host = getattr(context.query, "host", None)
    if host is not None:
        if not optional_land_search_usage_available(
            host,
            source_logical_object_id=source_logical_object_id,
            program_key=program_key,
            controller=context.actor,
        ):
            return automatic_preparation(
                continuation_effect=FrozenMap(dict(effect)),
                reason="optional search already used this turn",
            )
        from .library_search_rules import library_search_constraint

        if library_search_constraint(
            host,
            context.actor,
            library_owner=context.actor,
        ).prohibited:
            return automatic_preparation(
                continuation_effect=FrozenMap(dict(effect)),
                reason="library search is prohibited",
            )
        candidates = eligible_unplayed_land_search_cards(
            host,
            actor=context.actor,
            land_subtype=spec.land_subtype,
        )
        candidate_refs = tuple(card.ref for card in candidates)
    else:
        if (
            hasattr(context.query, "library_search_allowed")
            and not context.query.library_search_allowed(context.actor)
        ):
            return automatic_preparation(
                continuation_effect=FrozenMap(dict(effect)),
                reason="library search is prohibited",
            )
        rows = context.query.objects(zones=("library",), owner=context.actor)
        candidate_refs = tuple(
            sorted(
                row.ref
                for row in rows
                if "land" in {str(t).casefold() for t in row.types}
                and spec.land_subtype in {str(s).casefold() for s in row.subtypes}
            )
        )

    article = "an" if spec.land_subtype == "island" else "a"
    return requested_preparation(
        prompt=(
            f"Search your library for {article} {spec.land_subtype.capitalize()} card "
            "to put onto the battlefield tapped, then shuffle."
        ),
        choice=ObjectChoice(
            field_name="objects",
            legal_refs=candidate_refs,
            zones=("library",),
            minimum=0,
            maximum=1 if candidate_refs else 0,
            optional=True,
            visibility="actor_private",
            owner_relation="actor",
            controller_relation="actor",
            schema_extras=FrozenMap({"allow_decline": True}),
        ),
        public_context=FrozenMap(
            {
                "stack": context.stack_ref,
                "operation": effect["op"],
            }
        ),
        continuation_effect=FrozenMap(
            {
                **dict(effect),
                "_choice_actor": context.actor,
                "_stack_label": context.stack_label,
                "_source_logical_object_id": source_logical_object_id,
                "_program_key": program_key,
                "_candidate_refs": candidate_refs,
                "_source_ref": getattr(context, "stack_ref", None),
            }
        ),
    )


def complete_unplayed_opponent_land_entry(
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the actor's private choice and emit the atomic domain resolution intent."""
    from ..semantic_choices.model import (
        SemanticChoiceCompletion,
        SemanticChoiceError,
        intent_completion,
    )
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    expected_keys = {
        "op",
        FIELD,
        SPEC_FIELD,
        "_choice_actor",
        "_stack_label",
        "_source_logical_object_id",
        "_program_key",
        "_candidate_refs",
        "_source_ref",
    }
    if set(effect) != expected_keys:
        raise SemanticChoiceError(
            "Unplayed-opponent-land-entry continuation is malformed"
        )

    actor = effect["_choice_actor"]
    if actor not in query.active_seats:
        raise SemanticChoiceError(
            "Unplayed-opponent-land-entry actor is no longer active"
        )

    parse_unplayed_opponent_land_entry_effect(
        {"op": effect["op"], FIELD: effect[FIELD], SPEC_FIELD: effect[SPEC_FIELD]},
        expected_controller="$controller",
    )
    legal = set(thaw_value(effect["_candidate_refs"]))

    selected = response.get("objects", ())
    if not isinstance(selected, (list, tuple)) or len(selected) > 1:
        raise SemanticChoiceError(
            "Unplayed-opponent-land-entry selection is outside its sealed bounds"
        )
    if any(type(ref) is not str or ref not in legal for ref in selected):
        raise SemanticChoiceError(
            "Unplayed-opponent-land-entry selection is not an eligible candidate"
        )

    raw_accept = response.get("accept")
    if raw_accept is None:
        accept = bool(selected)
    elif type(raw_accept) is bool:
        accept = raw_accept
    else:
        raise SemanticChoiceError(
            "Unplayed-opponent-land-entry accept flag must be a boolean"
        )

    if not accept:
        if selected:
            raise SemanticChoiceError(
                "Cannot select a card when declining the search"
            )
        return SemanticChoiceCompletion()

    domain_effect = {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
        "source_logical_object_id": effect["_source_logical_object_id"],
        "program_key": effect["_program_key"],
        "accept": True,
        "selected_ref": selected[0] if selected else None,
        "source_ref": effect["_source_ref"],
    }
    return intent_completion(
        intent=DomainEffectIntent(
            actor=actor,
            operation=OPERATION,
            effect=domain_effect,
            reason=effect["_stack_label"],
        ),
    )


__all__ = [
    "ACTIVE_ZONE",
    "CAPABILITY",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EVENT",
    "FIELD",
    "MECHANIC",
    "ONE_OR_MORE_COVERAGE",
    "OPERATION",
    "REQUIRED_COVERAGE",
    "SPEC_FIELD",
    "TEMPLATE",
    "TRIGGER_LIMIT_DICT",
    "USAGE_HISTORY_KIND",
    "VARIANT",
    "VERSION",
    "UnplayedOpponentLandEntryResult",
    "UnplayedOpponentLandEntrySpec",
    "commit_optional_land_search_usage",
    "complete_unplayed_opponent_land_entry",
    "eligible_unplayed_land_search_cards",
    "event_matches_unplayed_opponent_land_entry",
    "is_closed_unplayed_opponent_land_entry_program",
    "is_played_land_entry_context",
    "is_unplayed_opponent_land_entry_program",
    "optional_land_search_usage_available",
    "parse_unplayed_opponent_land_entry_effect",
    "prepare_unplayed_opponent_land_entry",
    "qualifying_unplayed_opponent_land_batches",
    "resolve_unplayed_opponent_land_entry",
    "unplayed_opponent_land_entry_aggregation_scope",
    "unplayed_opponent_land_entry_condition",
    "unplayed_opponent_land_entry_effect",
    "unplayed_opponent_land_entry_node_capabilities",
    "unplayed_opponent_land_entry_program_dependencies",
]


def unplayed_entry_condition_verdict(host, source, context, condition, values):
    """Return a verdict only for the exact unplayed-land condition."""
    from ..replacement.immutable import thaw_value

    if len(values) != 3 or not any(
        isinstance(item, Mapping) and item.get("field") == "played_land"
        and item.get("op") == "eq" and item.get("value") is False
        for item in values
    ):
        return None
    if thaw_value(condition) != unplayed_opponent_land_entry_condition():
        return None
    return event_matches_unplayed_opponent_land_entry(host, source_controller=source.controller, context=context)
