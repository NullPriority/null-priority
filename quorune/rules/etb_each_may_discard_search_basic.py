"""Neutral runtime, capability, and choice owner for ETB APNAP optional discard then basic-land search.

CR 101.4, 400.7, 603.2, 608.2c, 614.1, 701.8, 701.20, 701.23a, 701.23b, 701.23d:
"When this creature enters, each player may discard a card. Each player who discarded
a card this way may search their library for a basic land card, reveal it, put it into
their hand, then shuffle."

Key invariants (including WotC ruling 2016-08-23):
- Players decide whether they are discarding a card in APNAP turn order.
- Later players know whether earlier players chose to discard (boolean only),
  never which card was chosen.
- All chosen cards to discard are revealed simultaneously and discarded
  simultaneously via ``ZoneTransitionOwner.move_cards_simultaneously`` with
  ``ZoneTransitionKind.DISCARD``.
- Which players "discarded a card this way" is derived authoritatively from the
  ``card_discarded`` turn-history events emitted during the simultaneous discard
  (via ``committed_discard_members``), so destination replacements (e.g. graveyard
  replaced by exile) still count as discarding while prevented discards do not.
- Only players who actually discarded a card this way may search their library
  for a basic land card (in APNAP turn order, with library contents kept strictly
  private to the searching player).
- All basic land cards found by searching players are revealed simultaneously,
  put into their owners' hands simultaneously, and then each searching player
  shuffles their library.
- Respects ``library_search_constraint`` and ``library_search_object_ids`` so
  search prohibitions and top-N search limits are enforced fail-closed.
- Zero card names, zero Oracle IDs, zero new capabilities.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from .discard_results import committed_discard_members
from .effect_shape_walkers import contains_nested_key
from .library_search_rules import library_search_constraint, library_search_object_ids


FIELD = "etb_each_may_discard_search_basic_version"
VERSION = 1
SPEC_FIELD = "etb_each_may_discard_search_basic"
OPERATION = "etb_each_may_discard_search_basic"
EVENT = "permanent.enter.self"
ACTIVE_ZONE = "battlefield"
VARIANT = "source_enters_battlefield"
MECHANIC = "etb-each-may-discard-search-basic"
TEMPLATE = "etb-each-may-discard-search-basic-v1"

SUPPORTED_CARD_FILTERS: frozenset[str] = frozenset({"basic_land"})

DEPENDENCIES: tuple[str, ...] = (
    "choice.affected_player.fixed_discard",
    "library.search.fixed_type_to_hand",
    "library.search.restriction.static",
    "library.shuffle.fixed_controller",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)
CORE_MECHANICS: tuple[str, ...] = (
    "cr-101-the-magic-golden-rules",
    "cr-603-handling-triggered-abilities",
    "cr-608-resolving-spells-and-abilities",
    "cr-701-8-discard",
    "cr-701-20-shuffle",
    "cr-701-23-search",
    MECHANIC,
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "card_filter"})
_ALLOWED_STAGES = frozenset({"discard_choose", "discard_commit", "search_choose", "search_commit"})

_DISCARD_CHOOSE_CONTINUATION_KEYS = frozenset({
    "op",
    FIELD,
    SPEC_FIELD,
    "_stage",
    "_controller",
    "_apnap_order",
    "_player_queue",
    "_choice_actor",
    "_affected_player",
    "player",
    "_hand_candidates",
    "_discard_choices_acc",
    "_discard_identities_acc",
    "_discard_flags_acc",
    "_source_ref",
    "_source_object_id",
    "_source_logical_object_id",
    "_stack_label",
})

_SEARCH_CHOOSE_CONTINUATION_KEYS = frozenset({
    "op",
    FIELD,
    SPEC_FIELD,
    "_stage",
    "_controller",
    "_apnap_order",
    "_discarded_players",
    "_search_queue",
    "_choice_actor",
    "_affected_player",
    "player",
    "_search_candidates",
    "_search_choices_acc",
    "_search_identities_acc",
    "_searched_flags_acc",
    "_history_cursor",
    "_discard_members",
    "_discard_flags",
    "_source_ref",
    "_source_object_id",
    "_source_logical_object_id",
    "_stack_label",
})


@dataclass(frozen=True, slots=True)
class EtbEachMayDiscardSearchBasicSpec:
    """Closed spec for ETB each-player optional discard followed by basic-land search."""

    controller: str = "$controller"
    card_filter: str = "basic_land"

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("controller must be a nonempty string")
        if type(self.card_filter) is not str or self.card_filter not in SUPPORTED_CARD_FILTERS:
            raise ValueError(f"Unsupported card_filter: {self.card_filter!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "card_filter": self.card_filter,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> EtbEachMayDiscardSearchBasicSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("etb_each_may_discard_search_basic spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("etb_each_may_discard_search_basic spec has invalid keys")
        return cls(
            controller=data["controller"],
            card_filter=data["card_filter"],
        )


@dataclass(frozen=True, slots=True)
class DiscardCommitResult:
    """Committed outcome of simultaneous discard phase."""

    apnap_order: tuple[str, ...]
    revealed_discards: tuple[tuple[str, str, str], ...]  # (seat, ref, object_id)
    discarded_players: tuple[str, ...]
    redirected_players: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SearchCommitResult:
    """Committed outcome of simultaneous basic-land reveal, hand move, and shuffle."""

    discarded_players: tuple[str, ...]
    searched_players: tuple[str, ...]
    revealed_cards: tuple[tuple[str, str, str], ...]  # (seat, ref, object_id)
    moved_object_ids: tuple[str, ...]
    shuffled_players: tuple[str, ...]


def etb_each_may_discard_search_basic_effect(
    *,
    controller: str = "$controller",
    card_filter: str = "basic_land",
) -> dict[str, Any]:
    """Build the closed effect dict for this ETB trigger."""
    spec = EtbEachMayDiscardSearchBasicSpec(
        controller=controller,
        card_filter=card_filter,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_etb_each_may_discard_search_basic_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> EtbEachMayDiscardSearchBasicSpec:
    """Validate and decode one closed effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("etb_each_may_discard_search_basic effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("etb_each_may_discard_search_basic effect has an invalid shape or version")
    spec = EtbEachMayDiscardSearchBasicSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("etb_each_may_discard_search_basic controller does not match expected controller")
    return spec


def validate_effect_dict(effect: Any) -> EtbEachMayDiscardSearchBasicSpec:
    """Validate an effect dict for shared node-shape dispatch."""
    return parse_etb_each_may_discard_search_basic_effect(effect, expected_controller="$controller")


def etb_each_may_discard_search_basic_node_capabilities(
    effects: Any,
    target_schema: Any = None,
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return reused trusted capabilities when effects and schemas match exactly."""
    if (
        cost_schema is not None
        or target_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
    ):
        return ()
    try:
        validate_effect_dict(effects[0])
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
    event_cond = getattr(program, "event_condition", None)
    if not isinstance(event_cond, Mapping):
        return False
    if (
        event_cond.get("field") != "card"
        or event_cond.get("op") != "eq"
        or event_cond.get("value") != "$source.ref"
    ):
        return False
    return (
        getattr(program, "event", None) == EVENT
        and getattr(program, "active_zone", None) == ACTIVE_ZONE
    )


def etb_each_may_discard_search_basic_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required reused runtime capabilities for a matching program."""
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    coverage = getattr(program, "coverage", ()) or ()
    if MECHANIC not in coverage and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = etb_each_may_discard_search_basic_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
        getattr(program, "cost_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "ETB each-player optional discard and basic-land search requires its exact "
            "untargeted self-ETB battlefield trigger program"
        )
    return required


def _apnap_players(host: Any) -> tuple[str, ...]:
    raw_order = getattr(host.state, "seat_order", None)
    active = tuple(host.active_seats)
    if raw_order:
        ordered = tuple(seat for seat in raw_order if seat in active)
        if len(ordered) == len(active):
            return ordered
    return active


def _query_apnap_players(query: Any) -> tuple[str, ...]:
    active = tuple(getattr(query, "active_seats", ()) or ())
    if not active:
        return ()
    raw_order = getattr(query, "apnap_order", None)
    if raw_order:
        ordered = tuple(seat for seat in raw_order if seat in active)
        if len(ordered) == len(active):
            return ordered
    return active


def is_basic_land_card(host: Any, card: Any) -> bool:
    """Return True if ``card``'s effective characteristics include both Basic and Land."""
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        return False
    type_line = str(data.get("type_line") or "")
    card_types, _subtypes, supertypes = host._type_parts(type_line)
    norm_types = {str(t).casefold() for t in card_types}
    norm_supertypes = {str(s).casefold() for s in supertypes}
    return "land" in norm_types and "basic" in norm_supertypes


def eligible_hand_cards(host: Any, player: str) -> tuple[Any, ...]:
    """Return all cards currently in ``player``'s hand, deterministically sorted."""
    player_state = host.state.players.get(player)
    if player_state is None:
        return ()
    cards = [
        host.state.cards[oid]
        for oid in player_state.zones.get("hand", ())
        if oid in host.state.cards and host.state.cards[oid].zone == "hand"
    ]
    cards.sort(key=lambda c: (c.ref, c.object_id))
    return tuple(cards)


def eligible_basic_land_cards(host: Any, player: str) -> tuple[Any, ...]:
    """Return basic land cards in ``player``'s searchable library window."""
    if library_search_constraint(host, player, library_owner=player).prohibited:
        return ()
    lib_ids = library_search_object_ids(host, player, "library", searching_player=player)
    cards = [
        host.state.cards[oid]
        for oid in lib_ids
        if oid in host.state.cards
        and host.state.cards[oid].zone == "library"
        and is_basic_land_card(host, host.state.cards[oid])
    ]
    cards.sort(key=lambda c: (c.ref, c.object_id))
    return tuple(cards)


def _query_hand_candidates(query: Any, player: str) -> tuple[tuple[str, str, str], ...]:
    rows = query.objects(zones=("hand",), owner=player)
    items = [(str(row.ref), str(row.object_id), str(row.logical_object_id)) for row in rows]
    items.sort(key=lambda entry: (entry[0], entry[1]))
    return tuple(items)


def _validate_discard_batch(
    host: Any,
    *,
    apnap_order: tuple[str, ...],
    discard_choices: Mapping[str, Any],
    discard_identities: Mapping[str, Any],
) -> list[tuple[str, Any]]:
    from ..errors import GameRuleError

    active = set(host.active_seats)
    unknown = set(discard_choices) - set(apnap_order)
    if unknown:
        raise GameRuleError(f"Discard choices contain unknown or inactive seats: {sorted(unknown)}")
    selected_cards: list[tuple[str, Any]] = []
    seen_oids: set[str] = set()
    for seat in apnap_order:
        chosen_ref = discard_choices.get(seat)
        if chosen_ref is None:
            continue
        if seat not in active:
            raise GameRuleError(f"Inactive player {seat!r} cannot discard a card")
        if type(chosen_ref) is not str or not chosen_ref:
            raise GameRuleError(f"Discard selection for {seat!r} must be a card ref or None")
        hand = eligible_hand_cards(host, seat)
        by_ref = {card.ref: card for card in hand}
        card = by_ref.get(chosen_ref)
        if card is None or card.owner != seat or card.zone != "hand":
            raise GameRuleError(f"Selected discard card {chosen_ref!r} is not in {seat!r}'s hand")
        expected_ident = discard_identities.get(seat)
        if expected_ident is not None:
            exp_oid, exp_lid = tuple(expected_ident)
            if card.object_id != exp_oid or card.logical_object_id != exp_lid:
                raise GameRuleError(f"Discard card {chosen_ref!r} changed identity before commit")
        if card.object_id in seen_oids:
            raise GameRuleError(f"Duplicate discard card object {card.object_id!r}")
        seen_oids.add(card.object_id)
        selected_cards.append((seat, card))
    return selected_cards


def _commit_simultaneous_discards(
    host: Any,
    *,
    apnap_order: tuple[str, ...],
    discard_choices: Mapping[str, Any],
    discard_identities: Mapping[str, Any],
    reason: str,
    replacement_selections: Sequence[Any] = (),
) -> DiscardCommitResult:
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    selected_cards = _validate_discard_batch(
        host,
        apnap_order=apnap_order,
        discard_choices=discard_choices,
        discard_identities=discard_identities,
    )
    if not selected_cards:
        return DiscardCommitResult(
            apnap_order=apnap_order,
            revealed_discards=(),
            discarded_players=(),
            redirected_players=(),
        )

    # CR 101.4 / WotC ruling 2016-08-23: reveal all discarded cards simultaneously first.
    all_seats = set(host.seats)
    shown: list[dict[str, Any]] = []
    revealed_meta: list[tuple[str, str, str]] = []
    for seat, card in sorted(selected_cards, key=lambda pair: (pair[0], pair[1].ref)):
        card.known_to = sorted(set(getattr(card, "known_to", ())).union(all_seats))
        card.revealed_to = sorted(set(getattr(card, "revealed_to", ())).union(all_seats))
        shown.append({"player": seat, "ref": card.ref, "name": card.printed_name})
        revealed_meta.append((seat, card.ref, card.object_id))

    host._log(
        apnap_order[0] if apnap_order else next(iter(host.seats)),
        "hand.reveal",
        f"Discarded cards revealed simultaneously: {', '.join(row['name'] for row in shown)}.",
        {"cards": shown, "simultaneous": True},
        changed_objects=[card.object_id for _, card in selected_cards],
        changed_players=sorted({seat for seat, _ in selected_cards}),
    )

    members = tuple((seat, card.logical_object_id) for seat, card in selected_cards)
    before = len(tuple(host._current_turn_history("card_discarded")))
    changes = tuple((card.object_id, "graveyard") for _, card in selected_cards)
    transition_kinds = {card.object_id: ZoneTransitionKind.DISCARD for _, card in selected_cards}

    ZoneTransitionOwner(host).move_cards_simultaneously(
        changes,
        reason=reason,
        transition_kinds=transition_kinds,
        replacement_selections=tuple(replacement_selections),
    )

    events = tuple(host._current_turn_history("card_discarded"))[before:]
    committed = committed_discard_members(events, members)
    committed_seats = {seat for seat, _ in committed}
    discarded_players = tuple(seat for seat in apnap_order if seat in committed_seats)
    redirected_players = tuple(
        seat
        for seat, card in selected_cards
        if seat in committed_seats
        and (
            card.object_id not in host.state.cards
            or host.state.cards[card.object_id].zone != "graveyard"
        )
    )
    return DiscardCommitResult(
        apnap_order=apnap_order,
        revealed_discards=tuple(revealed_meta),
        discarded_players=discarded_players,
        redirected_players=redirected_players,
    )


def _validate_search_batch(
    host: Any,
    *,
    discarded_players: tuple[str, ...],
    search_choices: Mapping[str, Any],
    search_identities: Mapping[str, Any],
    searched_flags: Mapping[str, Any],
) -> tuple[tuple[str, ...], list[tuple[str, Any]]]:
    from ..errors import GameRuleError

    allowed = set(discarded_players)
    unknown = (set(search_choices) | set(searched_flags)) - allowed
    if unknown:
        raise GameRuleError(
            f"Only players who discarded a card this way may search: {sorted(unknown)}"
        )
    active = set(host.active_seats)
    searched_players: list[str] = []
    found_cards: list[tuple[str, Any]] = []
    seen_oids: set[str] = set()

    for seat in discarded_players:
        chosen_ref = search_choices.get(seat)
        did_search = bool(searched_flags.get(seat, chosen_ref is not None))
        if chosen_ref is not None and not did_search:
            raise GameRuleError(f"Search choice for {seat!r} supplied a card without searching")
        if not did_search:
            continue
        if seat not in active:
            raise GameRuleError(f"Inactive player {seat!r} cannot search their library")
        constraint = library_search_constraint(host, seat, library_owner=seat)
        if constraint.prohibited:
            raise GameRuleError(f"Library searching is prohibited for {seat!r}")
        searched_players.append(seat)
        if chosen_ref is None:
            continue
        if type(chosen_ref) is not str or not chosen_ref:
            raise GameRuleError(f"Search selection for {seat!r} must be a card ref or None")
        eligible = eligible_basic_land_cards(host, seat)
        by_ref = {card.ref: card for card in eligible}
        card = by_ref.get(chosen_ref)
        if card is None or card.owner != seat or card.zone != "library":
            raise GameRuleError(
                f"Selected card {chosen_ref!r} is not an eligible basic land in {seat!r}'s searchable library"
            )
        expected_ident = search_identities.get(seat)
        if expected_ident is not None:
            exp_oid, exp_lid = tuple(expected_ident)
            if card.object_id != exp_oid or card.logical_object_id != exp_lid:
                raise GameRuleError(f"Selected basic land {chosen_ref!r} changed identity before commit")
        if card.object_id in seen_oids:
            raise GameRuleError(f"Duplicate searched library card {card.object_id!r}")
        seen_oids.add(card.object_id)
        found_cards.append((seat, card))

    return tuple(searched_players), found_cards


def _commit_simultaneous_searches(
    host: Any,
    *,
    discarded_players: tuple[str, ...],
    search_choices: Mapping[str, Any],
    search_identities: Mapping[str, Any],
    searched_flags: Mapping[str, Any],
    reason: str,
    replacement_selections: Sequence[Any] = (),
) -> SearchCommitResult:
    from ..zone_transitions import ZoneTransitionOwner

    searched_players, found_cards = _validate_search_batch(
        host,
        discarded_players=discarded_players,
        search_choices=search_choices,
        search_identities=search_identities,
        searched_flags=searched_flags,
    )
    zto = ZoneTransitionOwner(host)
    revealed_meta: list[tuple[str, str, str]] = []
    moved_oids: tuple[str, ...] = ()

    if found_cards:
        # WotC ruling 2016-08-23: all basic land cards searched for are set aside,
        # then revealed simultaneously before moving to their owners' hands.
        ordered_found = sorted(found_cards, key=lambda pair: (pair[0], pair[1].ref))
        shown: list[dict[str, Any]] = []
        for seat, card in ordered_found:
            zto.reveal_library_search_results(
                seat,
                [card.object_id],
                public=True,
                expected_zone="library",
                announce_public_results=False,
            )
            shown.append({"player": seat, "ref": card.ref, "name": card.printed_name})
            revealed_meta.append((seat, card.ref, card.object_id))

        host._log(
            ordered_found[0][0],
            "library.reveal",
            f"Searched basic lands revealed simultaneously: {', '.join(row['name'] for row in shown)}.",
            {"cards": shown, "simultaneous": True},
            changed_objects=[card.object_id for _, card in ordered_found],
            changed_players=sorted({seat for seat, _ in ordered_found}),
        )

        changes = tuple((card.object_id, "hand") for _, card in ordered_found)
        zto.move_cards_simultaneously(
            changes,
            reason=reason,
            replacement_selections=tuple(replacement_selections),
        )
        moved_oids = tuple(card.object_id for _, card in ordered_found)

    shuffled_players: list[str] = []
    for seat in searched_players:
        zto.shuffle_library(seat, reason=reason, actor=seat)
        shuffled_players.append(seat)

    return SearchCommitResult(
        discarded_players=discarded_players,
        searched_players=searched_players,
        revealed_cards=tuple(revealed_meta),
        moved_object_ids=moved_oids,
        shuffled_players=tuple(shuffled_players),
    )


def resolve_etb_each_may_discard_search_basic(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    reason: str = OPERATION,
    replacement_selections: Sequence[Any] = (),
) -> DiscardCommitResult | SearchCommitResult:
    """Resolve one commit phase (``discard_commit`` or ``search_commit``) atomically."""
    from ..errors import GameRuleError

    del actor
    stage = effect.get("_stage")
    base_effect = {
        "op": effect.get("op"),
        FIELD: effect.get(FIELD),
        SPEC_FIELD: effect.get(SPEC_FIELD),
    }
    try:
        parse_etb_each_may_discard_search_basic_effect(base_effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    if stage == "discard_commit":
        raw_order = effect.get("apnap_order")
        apnap_order = tuple(raw_order) if raw_order is not None else _apnap_players(host)
        return _commit_simultaneous_discards(
            host,
            apnap_order=apnap_order,
            discard_choices=effect.get("discard_choices") or {},
            discard_identities=effect.get("discard_identities") or {},
            reason=reason,
            replacement_selections=replacement_selections,
        )

    if stage == "search_commit":
        discarded_players = tuple(effect.get("discarded_players") or ())
        return _commit_simultaneous_searches(
            host,
            discarded_players=discarded_players,
            search_choices=effect.get("search_choices") or {},
            search_identities=effect.get("search_identities") or {},
            searched_flags=effect.get("searched_flags") or {},
            reason=reason,
            replacement_selections=replacement_selections,
        )

    raise GameRuleError(f"Unsupported {OPERATION} commit stage: {stage!r}")


def _extract_source_identity(effect: Mapping[str, Any], context: Any) -> tuple[str | None, str | None, str | None]:
    runtime_src = effect.get("_runtime_source") or {}
    source = getattr(context, "source", None)
    source_ref = (
        effect.get("_source_ref")
        or runtime_src.get("card_ref")
        or getattr(context, "source_ref", None)
        or (getattr(source, "ref", None) if source is not None else None)
    )
    source_oid = (
        effect.get("_source_object_id")
        or runtime_src.get("object_id")
        or getattr(context, "source_object_id", None)
        or (getattr(source, "object_id", None) if source is not None else None)
    )
    source_lid = (
        effect.get("_source_logical_object_id")
        or runtime_src.get("logical_object_id")
        or getattr(context, "source_logical_object_id", None)
        or (getattr(source, "logical_object_id", None) if source is not None else None)
    )
    return source_ref, source_oid, source_lid


@dataclass(frozen=True, slots=True)
class EtbEachMayDiscardSearchBasicChoiceHandler:
    """Interactive APNAP choice handler honoring CR 101.4 and WotC ruling 2016-08-23."""

    operation: str = OPERATION
    handler_id: str = "choice.discard-search.etb-each-may-discard-search-basic.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 101.4",
        "CR 400.7",
        "CR 603.2",
        "CR 608.2c",
        "CR 614.1",
        "CR 701.8",
        "CR 701.20",
        "CR 701.23a",
        "CR 701.23b",
        "CR 701.23d",
    )
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = tuple(
        sorted(_DISCARD_CHOOSE_CONTINUATION_KEYS | _SEARCH_CHOOSE_CONTINUATION_KEYS)
    )
    requires_round_responder: bool = True
    private_data: tuple[str, ...] = ("player hand candidates", "player library candidates")
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema",
        "phase",
        "affected_player",
        "discard_decisions",
        "discarded_players",
    )
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "resolve_etb_each_may_discard_search_basic")
    replay_fixture: str = "etb-each-may-discard-search-basic"
    test_modules: tuple[str, ...] = ("tests.test_etb_each_may_discard_search_basic_e2e",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        from ..semantic_choices.model import (
            ObjectChoice,
            SemanticChoiceError,
            automatic_preparation,
            requested_preparation,
        )
        from ..semantic_runtime.domain_intent import DomainEffectIntent

        if not isinstance(effect, Mapping):
            raise SemanticChoiceError(f"{OPERATION} effect must be a mapping")
        stage = effect.get("_stage")
        if stage is None:
            stage = "discard_choose"
        if stage not in _ALLOWED_STAGES:
            raise SemanticChoiceError(f"Unsupported {OPERATION} stage: {stage!r}")

        base_effect = {
            "op": effect.get("op"),
            FIELD: effect.get(FIELD),
            SPEC_FIELD: thaw_value(effect.get(SPEC_FIELD)),
        }
        try:
            parse_etb_each_may_discard_search_basic_effect(base_effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc

        source_ref, source_oid, source_lid = _extract_source_identity(effect, context)
        stack_label = str(effect.get("_stack_label") or getattr(context, "stack_label", OPERATION))
        active_seats = tuple(context.query.active_seats)

        if stage == "discard_choose":
            if "_player_queue" not in effect:
                controller = str(getattr(context, "stack_controller", None) or getattr(context, "actor", "") or "")
                if not controller:
                    raise SemanticChoiceError(f"{OPERATION} requires a valid controller")
                apnap_order = _apnap_players(host)
                queue = apnap_order
                discard_choices_acc: dict[str, str | None] = {}
                discard_identities_acc: dict[str, tuple[str, str] | None] = {}
                discard_flags_acc: dict[str, bool] = {}
            else:
                controller = str(effect.get("_controller") or "")
                if not controller:
                    raise SemanticChoiceError(f"{OPERATION} continuation missing controller")
                apnap_order = tuple(effect.get("_apnap_order") or ())
                queue = tuple(effect.get("_player_queue") or ())
                discard_choices_acc = dict(thaw_value(effect.get("_discard_choices_acc") or {}))
                discard_identities_acc = dict(thaw_value(effect.get("_discard_identities_acc") or {}))
                discard_flags_acc = {
                    str(k): bool(v)
                    for k, v in (thaw_value(effect.get("_discard_flags_acc") or {})).items()
                }

            while queue:
                current = queue[0]
                remaining = queue[1:]
                if current not in active_seats:
                    queue = remaining
                    continue
                hand_candidates = tuple(
                    (str(c.ref), str(c.object_id), str(c.logical_object_id))
                    for c in eligible_hand_cards(host, current)
                )
                if not hand_candidates:
                    discard_choices_acc[current] = None
                    discard_identities_acc[current] = None
                    discard_flags_acc[current] = False
                    queue = remaining
                    continue
                if getattr(context, "actor", None) != current:
                    next_effect = FrozenMap({
                        **base_effect,
                        "_stage": "discard_choose",
                        "player": current,
                        "_controller": controller,
                        "_apnap_order": apnap_order,
                        "_player_queue": (current, *remaining),
                        "_discard_choices_acc": discard_choices_acc,
                        "_discard_identities_acc": discard_identities_acc,
                        "_discard_flags_acc": discard_flags_acc,
                        "_source_ref": source_ref,
                        "_source_object_id": source_oid,
                        "_source_logical_object_id": source_lid,
                        "_stack_label": stack_label,
                    })
                    return automatic_preparation(
                        continuation_effect=FrozenMap(base_effect),
                        reason=f"dispatching optional discard choice to {current} in APNAP order",
                        prepend_effects=(next_effect,),
                    )
                continuation_effect = FrozenMap({
                    **base_effect,
                    "_stage": "discard_choose",
                    "_controller": controller,
                    "_apnap_order": apnap_order,
                    "_player_queue": remaining,
                    "_choice_actor": current,
                    "_affected_player": current,
                    "player": current,
                    "_hand_candidates": hand_candidates,
                    "_discard_choices_acc": discard_choices_acc,
                    "_discard_identities_acc": discard_identities_acc,
                    "_discard_flags_acc": discard_flags_acc,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                    "_source_logical_object_id": source_lid,
                    "_stack_label": stack_label,
                })
                # WotC ruling 2016-08-23: players know IF earlier players chose to discard
                # (boolean only), NEVER what cards they chose.
                return requested_preparation(
                    prompt="You may discard a card. If you do, you may search your library for a basic land card.",
                    choice=ObjectChoice(
                        field_name="objects",
                        legal_refs=tuple(ref for ref, _, _ in hand_candidates),
                        zones=("hand",),
                        minimum=0,
                        maximum=1,
                        optional=True,
                        visibility="actor_private",
                        owner_relation="actor",
                    ),
                    public_context=FrozenMap({
                        "operation": OPERATION,
                        "phase": "discard_choose",
                        "stack": context.stack_ref,
                        "affected_player": current,
                        "discard_decisions": dict(discard_flags_acc),
                    }),
                    continuation_effect=continuation_effect,
                )

            if not any(discard_choices_acc.get(seat) is not None for seat in apnap_order if seat in active_seats):
                return automatic_preparation(
                    continuation_effect=FrozenMap(base_effect),
                    reason="no player chose to discard a card",
                )
            return automatic_preparation(
                continuation_effect=FrozenMap(base_effect),
                reason="proceeding to simultaneous reveal and discard",
                prepend_effects=(
                    FrozenMap({
                        **base_effect,
                        "_stage": "discard_commit",
                        "_controller": controller,
                        "_apnap_order": apnap_order,
                        "_discard_choices_acc": discard_choices_acc,
                        "_discard_identities_acc": discard_identities_acc,
                        "_discard_flags_acc": discard_flags_acc,
                        "_source_ref": source_ref,
                        "_source_object_id": source_oid,
                        "_source_logical_object_id": source_lid,
                        "_stack_label": stack_label,
                    }),
                ),
            )

        if stage == "discard_commit":
            controller = str(effect.get("_controller") or getattr(context, "actor", "") or "")
            apnap_order = tuple(effect.get("_apnap_order") or _apnap_players(host))
            discard_choices_acc = dict(thaw_value(effect.get("_discard_choices_acc") or {}))
            discard_identities_acc = dict(thaw_value(effect.get("_discard_identities_acc") or {}))
            discard_flags_acc = {
                str(k): bool(v)
                for k, v in (thaw_value(effect.get("_discard_flags_acc") or {})).items()
            }
            discard_members = tuple(
                (seat, str(ident[0]), str(ident[1]))
                for seat in apnap_order
                if (ident := discard_identities_acc.get(seat)) is not None
            )
            history_cursor = len(tuple(host._current_turn_history("card_discarded")))
            return automatic_preparation(
                continuation_effect=FrozenMap(base_effect),
                reason="simultaneously revealing and discarding chosen cards",
                intent=DomainEffectIntent(
                    operation=OPERATION,
                    actor=controller,
                    effect={
                        **base_effect,
                        "_stage": "discard_commit",
                        "apnap_order": apnap_order,
                        "discard_choices": discard_choices_acc,
                        "discard_identities": discard_identities_acc,
                    },
                    reason=stack_label,
                ),
                prepend_effects=(
                    FrozenMap({
                        **base_effect,
                        "_stage": "search_choose",
                        "_controller": controller,
                        "_apnap_order": apnap_order,
                        "_history_cursor": history_cursor,
                        "_discard_members": discard_members,
                        "_discard_flags": discard_flags_acc,
                        "_search_queue": None,
                        "_discarded_players": None,
                        "_search_choices_acc": {},
                        "_search_identities_acc": {},
                        "_searched_flags_acc": {},
                        "_source_ref": source_ref,
                        "_source_object_id": source_oid,
                        "_source_logical_object_id": source_lid,
                        "_stack_label": stack_label,
                    }),
                ),
            )

        # stage == "search_choose"
        controller = str(effect.get("_controller") or "")
        apnap_order = tuple(effect.get("_apnap_order") or _apnap_players(host))
        history_cursor = effect.get("_history_cursor")
        discard_members = tuple(
            (str(m[0]), str(m[1]), str(m[2]))
            for m in (thaw_value(effect.get("_discard_members") or ()))
        )
        discard_flags = {
            str(k): bool(v)
            for k, v in (thaw_value(effect.get("_discard_flags") or {})).items()
        }
        raw_queue = effect.get("_search_queue")
        if raw_queue is None:
            events = tuple(host._current_turn_history("card_discarded"))
            cursor = int(history_cursor or 0)
            committed = committed_discard_members(
                events[cursor:],
                ((seat, lid) for seat, _oid, lid in discard_members),
            )
            committed_seats = {seat for seat, _ in committed}
            discarded_players = tuple(
                seat for seat in apnap_order if seat in committed_seats and seat in active_seats
            )
            search_queue = discarded_players
        else:
            discarded_players = tuple(effect.get("_discarded_players") or ())
            search_queue = tuple(raw_queue)

        search_choices_acc = dict(thaw_value(effect.get("_search_choices_acc") or {}))
        search_identities_acc = dict(thaw_value(effect.get("_search_identities_acc") or {}))
        searched_flags_acc = {
            str(k): bool(v)
            for k, v in (thaw_value(effect.get("_searched_flags_acc") or {})).items()
        }

        while search_queue:
            current = search_queue[0]
            remaining = search_queue[1:]
            if current not in active_seats or current not in discarded_players:
                search_queue = remaining
                continue
            if library_search_constraint(host, current, library_owner=current).prohibited:
                search_choices_acc[current] = None
                search_identities_acc[current] = None
                searched_flags_acc[current] = False
                search_queue = remaining
                continue
            eligible_cards = eligible_basic_land_cards(host, current)
            search_candidates = tuple(
                (str(c.ref), str(c.object_id), str(c.logical_object_id))
                for c in eligible_cards
            )
            if not search_candidates:
                search_choices_acc[current] = None
                search_identities_acc[current] = None
                searched_flags_acc[current] = False
                search_queue = remaining
                continue
            if getattr(context, "actor", None) != current:
                next_effect = FrozenMap({
                    **base_effect,
                    "_stage": "search_choose",
                    "player": current,
                    "_controller": controller,
                    "_apnap_order": apnap_order,
                    "_discarded_players": discarded_players,
                    "_search_queue": (current, *remaining),
                    "_search_choices_acc": search_choices_acc,
                    "_search_identities_acc": search_identities_acc,
                    "_searched_flags_acc": searched_flags_acc,
                    "_history_cursor": history_cursor,
                    "_discard_members": discard_members,
                    "_discard_flags": discard_flags,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                    "_source_logical_object_id": source_lid,
                    "_stack_label": stack_label,
                })
                return automatic_preparation(
                    continuation_effect=FrozenMap(base_effect),
                    reason=f"dispatching basic-land search choice to {current} in APNAP order",
                    prepend_effects=(next_effect,),
                )
            continuation_effect = FrozenMap({
                **base_effect,
                "_stage": "search_choose",
                "_controller": controller,
                "_apnap_order": apnap_order,
                "_discarded_players": discarded_players,
                "_search_queue": remaining,
                "_choice_actor": current,
                "_affected_player": current,
                "player": current,
                "_search_candidates": search_candidates,
                "_search_choices_acc": search_choices_acc,
                "_search_identities_acc": search_identities_acc,
                "_searched_flags_acc": searched_flags_acc,
                "_history_cursor": history_cursor,
                "_discard_members": discard_members,
                "_discard_flags": discard_flags,
                "_source_ref": source_ref,
                "_source_object_id": source_oid,
                "_source_logical_object_id": source_lid,
                "_stack_label": stack_label,
            })
            return requested_preparation(
                prompt="You may search your library for a basic land card, reveal it, put it into your hand, then shuffle.",
                choice=ObjectChoice(
                    field_name="objects",
                    legal_refs=tuple(ref for ref, _, _ in search_candidates),
                    zones=("library",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                    owner_relation="actor",
                ),
                public_context=FrozenMap({
                    "operation": OPERATION,
                    "phase": "search_choose",
                    "stack": context.stack_ref,
                    "affected_player": current,
                    "discarded_players": list(discarded_players),
                }),
                continuation_effect=continuation_effect,
            )

        if not any(searched_flags_acc.get(seat) for seat in discarded_players if seat in active_seats):
            return automatic_preparation(
                continuation_effect=FrozenMap(base_effect),
                reason="no discarding player chose to search their library",
            )
        return automatic_preparation(
            continuation_effect=FrozenMap(base_effect),
            reason="simultaneously revealing searched basic lands, moving to hand, and shuffling",
            intent=DomainEffectIntent(
                operation=OPERATION,
                actor=controller,
                effect={
                    **base_effect,
                    "_stage": "search_commit",
                    "discarded_players": discarded_players,
                    "search_choices": search_choices_acc,
                    "search_identities": search_identities_acc,
                    "searched_flags": searched_flags_acc,
                },
                reason=stack_label,
            ),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..semantic_choices.model import (
            SemanticChoiceCompletion,
            SemanticChoiceError,
            intent_completion,
        )
        from ..semantic_runtime.domain_intent import DomainEffectIntent

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(f"{OPERATION} response must be a mapping")
        eff = continuation.effect
        stage = eff.get("_stage")
        base_effect = {
            "op": eff.get("op"),
            FIELD: eff.get(FIELD),
            SPEC_FIELD: thaw_value(eff.get(SPEC_FIELD)),
        }
        try:
            parse_etb_each_may_discard_search_basic_effect(base_effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc

        affected_player = eff.get("_affected_player")
        if type(affected_player) is not str or not affected_player or eff.get("_choice_actor") != affected_player:
            raise SemanticChoiceError("Only the affected player may complete this choice")
        if "actor" in response and response["actor"] != affected_player:
            raise SemanticChoiceError("Only the affected player may respond to this choice")
        active_seats = tuple(query.active_seats)
        if affected_player not in active_seats:
            raise SemanticChoiceError("Affected player is no longer active")

        controller = str(eff.get("_controller") or "")
        apnap_order = tuple(eff.get("_apnap_order") or ())
        stack_label = str(eff.get("_stack_label") or OPERATION)
        source_ref = eff.get("_source_ref")
        source_oid = eff.get("_source_object_id")
        source_lid = eff.get("_source_logical_object_id")

        if stage == "discard_choose":
            if set(eff) != _DISCARD_CHOOSE_CONTINUATION_KEYS:
                raise SemanticChoiceError(f"{OPERATION} discard continuation is malformed")
            saved_candidates = tuple(
                (str(r), str(o), str(l)) for r, o, l in (thaw_value(eff.get("_hand_candidates") or ()))
            )
            current_candidates = _query_hand_candidates(query, affected_player)
            if current_candidates != saved_candidates:
                raise SemanticChoiceError("Player hand changed while discard choice was pending")

            selected = response.get("objects", ())
            if not isinstance(selected, (list, tuple)) or len(selected) > 1:
                raise SemanticChoiceError("Choose at most one card to discard")
            by_ref = {ref: (oid, lid) for ref, oid, lid in current_candidates}
            chosen_ref: str | None = None
            chosen_ident: tuple[str, str] | None = None
            if selected:
                raw_ref = selected[0]
                if type(raw_ref) is not str or raw_ref not in by_ref:
                    raise SemanticChoiceError("Selected discard card is not in your hand")
                chosen_ref = raw_ref
                chosen_ident = by_ref[raw_ref]

            discard_choices_acc = dict(thaw_value(eff.get("_discard_choices_acc") or {}))
            discard_identities_acc = dict(thaw_value(eff.get("_discard_identities_acc") or {}))
            discard_flags_acc = {
                str(k): bool(v)
                for k, v in (thaw_value(eff.get("_discard_flags_acc") or {})).items()
            }
            discard_choices_acc[affected_player] = chosen_ref
            discard_identities_acc[affected_player] = chosen_ident
            discard_flags_acc[affected_player] = chosen_ref is not None

            remaining = tuple(eff.get("_player_queue") or ())
            if remaining and remaining[0] == affected_player:
                remaining = remaining[1:]
            while remaining:
                next_seat = remaining[0]
                rest = remaining[1:]
                if next_seat not in active_seats:
                    remaining = rest
                    continue
                return SemanticChoiceCompletion(
                    prepend_effects=(
                        FrozenMap({
                            **base_effect,
                            "_stage": "discard_choose",
                            "player": next_seat,
                            "_controller": controller,
                            "_apnap_order": apnap_order,
                            "_player_queue": (next_seat, *rest),
                            "_discard_choices_acc": discard_choices_acc,
                            "_discard_identities_acc": discard_identities_acc,
                            "_discard_flags_acc": discard_flags_acc,
                            "_source_ref": source_ref,
                            "_source_object_id": source_oid,
                            "_source_logical_object_id": source_lid,
                            "_stack_label": stack_label,
                        }),
                    )
                )

            if not any(discard_choices_acc.get(seat) is not None for seat in apnap_order if seat in active_seats):
                return SemanticChoiceCompletion()
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap({
                        **base_effect,
                        "_stage": "discard_commit",
                        "_controller": controller,
                        "_apnap_order": apnap_order,
                        "_discard_choices_acc": discard_choices_acc,
                        "_discard_identities_acc": discard_identities_acc,
                        "_discard_flags_acc": discard_flags_acc,
                        "_source_ref": source_ref,
                        "_source_object_id": source_oid,
                        "_source_logical_object_id": source_lid,
                        "_stack_label": stack_label,
                    }),
                )
            )

        if stage == "search_choose":
            if set(eff) != _SEARCH_CHOOSE_CONTINUATION_KEYS:
                raise SemanticChoiceError(f"{OPERATION} search continuation is malformed")
            discarded_players = tuple(eff.get("_discarded_players") or ())
            if affected_player not in discarded_players:
                raise SemanticChoiceError("Only a player who discarded a card this way may search")
            if not query.library_search_allowed(affected_player):
                raise SemanticChoiceError("Library searching is currently prohibited for this player")

            saved_candidates = tuple(
                (str(r), str(o), str(l)) for r, o, l in (thaw_value(eff.get("_search_candidates") or ()))
            )
            by_ref = {ref: (oid, lid) for ref, oid, lid in saved_candidates}
            selected = response.get("objects", ())
            if not isinstance(selected, (list, tuple)) or len(selected) > 1:
                raise SemanticChoiceError("Choose at most one basic land card")
            raw_search_flag = response.get("search")
            if raw_search_flag is not None and type(raw_search_flag) is not bool:
                raise SemanticChoiceError("search flag must be boolean when supplied")
            did_search = bool(selected) if raw_search_flag is None else raw_search_flag
            if selected and not did_search:
                raise SemanticChoiceError("Cannot select a card while declining to search")

            chosen_ref: str | None = None
            chosen_ident: tuple[str, str] | None = None
            if selected:
                raw_ref = selected[0]
                if type(raw_ref) is not str or raw_ref not in by_ref:
                    raise SemanticChoiceError("Selected card is not an eligible basic land in your library")
                chosen_ref = raw_ref
                chosen_ident = by_ref[raw_ref]

            search_choices_acc = dict(thaw_value(eff.get("_search_choices_acc") or {}))
            search_identities_acc = dict(thaw_value(eff.get("_search_identities_acc") or {}))
            searched_flags_acc = {
                str(k): bool(v)
                for k, v in (thaw_value(eff.get("_searched_flags_acc") or {})).items()
            }
            search_choices_acc[affected_player] = chosen_ref
            search_identities_acc[affected_player] = chosen_ident
            searched_flags_acc[affected_player] = did_search

            history_cursor = eff.get("_history_cursor")
            discard_members = eff.get("_discard_members")
            discard_flags = eff.get("_discard_flags")
            remaining = tuple(eff.get("_search_queue") or ())
            if remaining and remaining[0] == affected_player:
                remaining = remaining[1:]
            while remaining:
                next_seat = remaining[0]
                rest = remaining[1:]
                if next_seat not in active_seats or next_seat not in discarded_players:
                    remaining = rest
                    continue
                if not query.library_search_allowed(next_seat):
                    search_choices_acc[next_seat] = None
                    search_identities_acc[next_seat] = None
                    searched_flags_acc[next_seat] = False
                    remaining = rest
                    continue
                return SemanticChoiceCompletion(
                    prepend_effects=(
                        FrozenMap({
                            **base_effect,
                            "_stage": "search_choose",
                            "player": next_seat,
                            "_controller": controller,
                            "_apnap_order": apnap_order,
                            "_discarded_players": discarded_players,
                            "_search_queue": (next_seat, *rest),
                            "_search_choices_acc": search_choices_acc,
                            "_search_identities_acc": search_identities_acc,
                            "_searched_flags_acc": searched_flags_acc,
                            "_history_cursor": history_cursor,
                            "_discard_members": discard_members,
                            "_discard_flags": discard_flags,
                            "_source_ref": source_ref,
                            "_source_object_id": source_oid,
                            "_source_logical_object_id": source_lid,
                            "_stack_label": stack_label,
                        }),
                    )
                )

            if not any(searched_flags_acc.get(seat) for seat in discarded_players if seat in active_seats):
                return SemanticChoiceCompletion()
            return intent_completion(
                intent=DomainEffectIntent(
                    operation=OPERATION,
                    actor=controller,
                    effect={
                        **base_effect,
                        "_stage": "search_commit",
                        "discarded_players": discarded_players,
                        "search_choices": search_choices_acc,
                        "search_identities": search_identities_acc,
                        "searched_flags": searched_flags_acc,
                    },
                    reason=stack_label,
                )
            )

        raise SemanticChoiceError(f"Unsupported {OPERATION} continuation stage: {stage!r}")

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..semantic_choices.extended_resolution_choices import shared_host_from_context_29cd3880
        from ..semantic_choices.model import SemanticChoiceError

        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError(f"{OPERATION} choice requires a live host context")
        return self.prepare_with_host(host, effect, context)


__all__ = [
    "ACTIVE_ZONE",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "DiscardCommitResult",
    "EVENT",
    "EtbEachMayDiscardSearchBasicChoiceHandler",
    "EtbEachMayDiscardSearchBasicSpec",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "SUPPORTED_CARD_FILTERS",
    "SearchCommitResult",
    "TEMPLATE",
    "VARIANT",
    "VERSION",
    "eligible_basic_land_cards",
    "eligible_hand_cards",
    "etb_each_may_discard_search_basic_effect",
    "etb_each_may_discard_search_basic_node_capabilities",
    "etb_each_may_discard_search_basic_runtime_dependencies",
    "is_basic_land_card",
    "parse_etb_each_may_discard_search_basic_effect",
    "resolve_etb_each_may_discard_search_basic",
    "validate_effect_dict",
]
