"""Neutral runtime and capability helper for targeted opponent-library searches onto the battlefield.

CR 101.4, 400.7, 608.2b, 608.2c, 614.6, 701.19, 701.20:
"Search target opponent's library for a [creature|artifact] card and put that card onto
the battlefield under your control. Then that player shuffles."

Reuses existing trusted library-search, opponent-control, shuffle, target-revalidation,
and destination-replacement capabilities with zero new capabilities.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key


FIELD = "search_opp_lib_onto_bf_version"
VERSION = 1
SPEC_FIELD = "search_opp_lib_onto_bf"
OPERATION = "search_opp_lib_onto_bf"
EVENT = "resolve"
ACTIVE_ZONE = "stack"
MECHANIC = "search-opp-lib-onto-bf"
TEMPLATE = "search-opp-lib-onto-bf-v1"

DEPENDENCIES: tuple[str, ...] = (
    "library.search.fixed_to_battlefield",
    "library.search.opponent_control_and_exile",
    "library.shuffle.fixed_controller",
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
)

SUPPORTED_CARD_TYPES: tuple[str, ...] = ("artifact", "creature")
_SUPPORTED_CARD_TYPE_SET = frozenset(SUPPORTED_CARD_TYPES)
_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "card_type"})
_ALLOWED_DECISION_KEYS = frozenset({"selected_ref", "replacement_selections"})


def search_opp_lib_target_schema() -> dict[str, Any]:
    """Return the closed target schema for targeting one opponent."""
    return {
        "zones": ["player"],
        "categories": ["player"],
        "player_relation": "opponent",
        "count": 1,
    }


def _normalized_target_schema(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    data = thaw_value(raw)
    if not isinstance(data, Mapping):
        return None
    if type(data.get("count")) is not int:
        return None
    return dict(data)


@dataclass(frozen=True, slots=True)
class SearchOppLibOntoBfSpec:
    """Closed specification for searching a target opponent's library onto the battlefield."""

    controller: str = "$controller"
    card_type: str = "creature"

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Opponent-library search controller must be a nonempty string")
        if type(self.card_type) is not str or self.card_type not in _SUPPORTED_CARD_TYPE_SET:
            raise ValueError(
                f"Unsupported card type for opponent-library search: {self.card_type!r}"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "card_type": self.card_type,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> SearchOppLibOntoBfSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Opponent-library search spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Opponent-library search spec has invalid keys")
        return cls(
            controller=data["controller"],
            card_type=data["card_type"],
        )


@dataclass(frozen=True, slots=True)
class SearchOppLibPreparedChoice:
    """Prepared hidden-information choice for searching a target opponent's library."""

    actor: str
    target_opponent: str | None
    card_type: str
    target_illegal: bool
    search_prohibited: bool
    search_window_limit: int | None
    legal_refs: tuple[str, ...]
    public_context: dict[str, Any]
    private_context: dict[str, Any]


@dataclass(frozen=True, slots=True)
class SearchOppLibOntoBfResult:
    """Committed outcome of resolving one targeted opponent-library search spell."""

    controller: str
    target_opponent: str | None
    card_type: str
    target_illegal_on_resolution: bool
    searched: bool
    search_prohibited: bool
    search_window_limit: int | None
    found: bool
    chosen_ref: str | None
    chosen_object_id: str | None
    chosen_logical_object_id: str | None
    entered_under_controller: str | None
    redirected_by_replacement: bool
    shuffled: bool


def search_opp_lib_onto_bf_effect(
    *,
    controller: str = "$controller",
    card_type: str = "creature",
) -> dict[str, Any]:
    """Build the closed effect dict for a targeted opponent-library search spell."""
    spec = SearchOppLibOntoBfSpec(
        controller=controller,
        card_type=card_type,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_search_opp_lib_onto_bf_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> SearchOppLibOntoBfSpec:
    """Validate and decode one closed opponent-library search effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Opponent-library search effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Opponent-library search effect has an invalid shape or version")
    spec = SearchOppLibOntoBfSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("Opponent-library search controller does not match expected controller")
    return spec


def search_opp_lib_onto_bf_node_capabilities(
    effects: Any,
    target_schema: Any = None,
    cost_schema: Any = None,
    mechanics: Any = None,
) -> tuple[str, ...]:
    """Return trusted capability dependencies if effects match the closed spell shape."""
    if not isinstance(effects, Sequence) or isinstance(effects, (str, bytes)):
        return ()
    if len(effects) != 1 or not isinstance(effects[0], Mapping):
        return ()
    if cost_schema is not None:
        return ()
    if _normalized_target_schema(target_schema) != search_opp_lib_target_schema():
        return ()
    if mechanics is not None and MECHANIC not in mechanics:
        return ()
    try:
        parse_search_opp_lib_onto_bf_effect(effects[0])
    except ValueError:
        return ()
    return DEPENDENCIES


def _program_mentions_operation(program: Any) -> bool:
    effects = getattr(program, "effects", ())
    handlers = getattr(program, "handlers", ())
    return (
        contains_nested_key((effects, handlers), FIELD)
        or contains_nested_key((effects, handlers), SPEC_FIELD)
        or any(
            isinstance(item, Mapping) and item.get("op") == OPERATION
            for item in (effects if isinstance(effects, Sequence) and not isinstance(effects, (str, bytes)) else ())
        )
    )


def search_opp_lib_onto_bf_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Gate a compiled program using this mechanic against trusted capabilities."""
    coverage = getattr(program, "coverage", ()) or ()
    mentions = _program_mentions_operation(program) or MECHANIC in coverage
    if not mentions:
        return ()
    if (
        getattr(program, "event", None) != EVENT
        or getattr(program, "active_zone", None) != ACTIVE_ZONE
        or getattr(program, "event_condition", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
        or MECHANIC not in coverage
    ):
        raise ValueError("Opponent-library search requires a single targeted stack-resolving spell")
    deps = search_opp_lib_onto_bf_node_capabilities(
        getattr(program, "effects", ()),
        target_schema=getattr(program, "target_schema", None),
        cost_schema=getattr(program, "cost_schema", None),
        mechanics=coverage,
    )
    if not deps:
        raise ValueError("Opponent-library search effect or target schema is invalid")
    return deps


def _target_is_legal_opponent(ctx: Any, controller: str, target_opponent: Any) -> bool:
    if type(target_opponent) is not str or not target_opponent or target_opponent == controller:
        return False
    validator = getattr(ctx, "is_legal_opponent", None)
    if callable(validator):
        return bool(validator(controller, target_opponent))
    active_seats = tuple(getattr(ctx, "active_seats", ()) or ())
    if active_seats and target_opponent not in active_seats:
        return False
    query = getattr(ctx, "query", None)
    if query is not None:
        query_seats = tuple(getattr(query, "active_seats", ()) or ())
        if query_seats and target_opponent not in query_seats:
            return False
    return True


def _row_matches_card_type(row: Any, card_type: str, *, host: Any = None) -> bool:
    if hasattr(row, "types"):
        raw_types = getattr(row, "types", ()) or ()
    elif host is not None and callable(getattr(host, "_effective_type_parts", None)):
        raw_types = host._effective_type_parts(row)[0]
    else:
        raw_types = ()
    return card_type in {str(t).casefold() for t in raw_types}


def _library_rows_for_player(ctx: Any, player: str) -> list[Any]:
    getter = getattr(ctx, "library_cards", None)
    if callable(getter):
        return list(getter(player))
    query = getattr(ctx, "query", None)
    if query is not None:
        return list(query.objects(zones=("library",), owner=player))
    return []


def _search_window_limit(ctx: Any, actor: str, target_opponent: str) -> int | None:
    raw = getattr(ctx, "search_window_limit", None)
    if callable(raw):
        raw = raw(actor, target_opponent)
    if raw is None:
        return None
    if type(raw) is not int or raw < 0:
        raise ValueError("Search window limit must be a non-negative integer or None")
    return raw


def _is_search_prohibited(ctx: Any, actor: str, target_opponent: str) -> bool:
    checker = getattr(ctx, "search_prohibited", None)
    if callable(checker):
        return bool(checker(actor, target_opponent))
    return bool(checker)


def prepare_search_opp_lib_onto_bf(effect: Any, ctx: Any) -> SearchOppLibPreparedChoice:
    """Prepare the privacy-safe search choice for a targeted opponent-library search.

    Library contents and eligible refs appear strictly in ``private_context`` for the
    searching actor; ``public_context`` exposes only non-hidden metadata.
    """
    spec = parse_search_opp_lib_onto_bf_effect(effect)
    actor = str(getattr(ctx, "controller", spec.controller))
    target_opponent = getattr(ctx, "target_opponent", None)
    target_legal = _target_is_legal_opponent(ctx, actor, target_opponent)

    if not target_legal:
        public_context = {
            "controller": actor,
            "target_opponent": target_opponent,
            "card_type": spec.card_type,
            "target_illegal": True,
            "search_prohibited": False,
            "search_window_limit": None,
        }
        return SearchOppLibPreparedChoice(
            actor=actor,
            target_opponent=target_opponent,
            card_type=spec.card_type,
            target_illegal=True,
            search_prohibited=False,
            search_window_limit=None,
            legal_refs=(),
            public_context=public_context,
            private_context={"actor": actor, "eligible_refs": ()},
        )

    prohibited = _is_search_prohibited(ctx, actor, target_opponent)
    window_limit = None if prohibited else _search_window_limit(ctx, actor, target_opponent)
    eligible_refs: list[str] = []
    if not prohibited:
        library = _library_rows_for_player(ctx, target_opponent)
        # Engine library order: index 0 is bottom, index -1 is top.
        if window_limit is None:
            visible_slice = library
        elif window_limit == 0:
            visible_slice = []
        else:
            visible_slice = library[-window_limit:]
        for row in visible_slice:
            if _row_matches_card_type(row, spec.card_type):
                ref = getattr(row, "ref", None)
                if type(ref) is str and ref:
                    eligible_refs.append(ref)

    legal_refs = tuple(eligible_refs)
    public_context = {
        "controller": actor,
        "target_opponent": target_opponent,
        "card_type": spec.card_type,
        "target_illegal": False,
        "search_prohibited": prohibited,
        "search_window_limit": window_limit,
    }
    private_context = {
        "actor": actor,
        "eligible_refs": legal_refs,
    }
    return SearchOppLibPreparedChoice(
        actor=actor,
        target_opponent=target_opponent,
        card_type=spec.card_type,
        target_illegal=False,
        search_prohibited=prohibited,
        search_window_limit=window_limit,
        legal_refs=legal_refs,
        public_context=public_context,
        private_context=private_context,
    )


def validate_search_opp_lib_choice(
    prepared: SearchOppLibPreparedChoice,
    decision: Any = None,
) -> tuple[str | None, Mapping[str, Any]]:
    """Validate a player's search choice decision fail-closed.

    A ``None`` decision or ``{"selected_ref": None}`` represents failing to find (CR 701.19b).
    """
    if decision is None:
        return None, FrozenMap({})
    if not isinstance(decision, Mapping):
        raise ValueError("Opponent-library search decision must be a mapping or None")
    data = thaw_value(decision)
    if not isinstance(data, Mapping) or not set(data).issubset(_ALLOWED_DECISION_KEYS):
        raise ValueError("Opponent-library search decision has unexpected keys")
    selected_ref = data.get("selected_ref", None)
    replacements = data.get("replacement_selections", {})
    if not isinstance(replacements, Mapping):
        raise ValueError("replacement_selections must be a mapping")
    if selected_ref is None:
        return None, FrozenMap(replacements)
    if type(selected_ref) is not str or not selected_ref:
        raise ValueError("selected_ref must be a nonempty string or None")
    if prepared.target_illegal:
        raise ValueError("Cannot select a card when the target opponent is illegal on resolution")
    if prepared.search_prohibited:
        raise ValueError("Cannot select a card when library searching is prohibited")
    if selected_ref not in prepared.legal_refs:
        raise ValueError("Selected card ref is not eligible in the searched library window")
    return selected_ref, FrozenMap(replacements)


def resolve_search_opp_lib_onto_bf(
    effect: Any,
    ctx: Any,
    decision: Any = None,
) -> SearchOppLibOntoBfResult:
    """Resolve one targeted opponent-library search spell through context callbacks.

    CR 608.2b: If the target opponent is illegal on resolution, nothing happens (no search,
    no move, no shuffle).
    CR 701.19 / 701.20: If searching is prohibited or the player fails to find, the target
    opponent still shuffles their library.
    """
    prepared = prepare_search_opp_lib_onto_bf(effect, ctx)
    selected_ref, replacements = validate_search_opp_lib_choice(prepared, decision)

    if prepared.target_illegal:
        return SearchOppLibOntoBfResult(
            controller=prepared.actor,
            target_opponent=prepared.target_opponent,
            card_type=prepared.card_type,
            target_illegal_on_resolution=True,
            searched=False,
            search_prohibited=False,
            search_window_limit=None,
            found=False,
            chosen_ref=None,
            chosen_object_id=None,
            chosen_logical_object_id=None,
            entered_under_controller=None,
            redirected_by_replacement=False,
            shuffled=False,
        )

    assert prepared.target_opponent is not None
    chosen_object_id: str | None = None
    chosen_logical_object_id: str | None = None
    entered_under_controller: str | None = None
    redirected = False
    found = False

    if selected_ref is not None:
        mover = getattr(ctx, "move_to_battlefield", None)
        if not callable(mover):
            raise ValueError("Context must supply move_to_battlefield to commit a found card")
        move_outcome = mover(
            ref=selected_ref,
            from_owner=prepared.target_opponent,
            controller=prepared.actor,
            replacement_selections=dict(replacements),
        )
        found = True
        if isinstance(move_outcome, Mapping):
            chosen_object_id = move_outcome.get("object_id")
            chosen_logical_object_id = move_outcome.get("logical_object_id")
            entered_under_controller = move_outcome.get("controller", prepared.actor)
            redirected = bool(move_outcome.get("redirected_by_replacement", False))
        else:
            chosen_object_id = getattr(move_outcome, "object_id", None)
            chosen_logical_object_id = getattr(move_outcome, "logical_object_id", None)
            entered_under_controller = getattr(move_outcome, "controller", prepared.actor)
            redirected = bool(getattr(move_outcome, "redirected_by_replacement", False))
        if redirected:
            entered_under_controller = None

    shuffler = getattr(ctx, "shuffle_library", None)
    shuffled = False
    if callable(shuffler):
        shuffler(prepared.target_opponent)
        shuffled = True

    return SearchOppLibOntoBfResult(
        controller=prepared.actor,
        target_opponent=prepared.target_opponent,
        card_type=prepared.card_type,
        target_illegal_on_resolution=False,
        searched=not prepared.search_prohibited,
        search_prohibited=prepared.search_prohibited,
        search_window_limit=prepared.search_window_limit,
        found=found,
        chosen_ref=selected_ref,
        chosen_object_id=chosen_object_id,
        chosen_logical_object_id=chosen_logical_object_id,
        entered_under_controller=entered_under_controller,
        redirected_by_replacement=redirected,
        shuffled=shuffled,
    )


def is_closed_search_opp_lib_onto_bf_program(program: Any) -> bool:
    """True iff ``program`` carries every required trusted capability."""
    from .rdup_5_common import is_closed_native_program

    return is_closed_native_program(
        search_opp_lib_onto_bf_runtime_dependencies,
        program,
    )


def apply_search_opp_lib_onto_bf_host(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    target_opponent: str | None,
    selected_ref: str | None = None,
    reason: str = OPERATION,
    replacement_selections: Sequence[Any] = (),
) -> SearchOppLibOntoBfResult:
    """Commit one resolved opponent-library search onto the battlefield + shuffle."""
    from ..team import TeamLedger
    from ..zone_transitions import ZoneTransitionOwner

    clean = {
        k: v
        for k, v in effect.items()
        if k not in {"target_opponent", "selected_ref", "replacement_selections", "_runtime_source"}
    }
    spec = parse_search_opp_lib_onto_bf_effect(clean)
    if (
        type(actor) is not str
        or actor not in host.active_seats
        or type(target_opponent) is not str
        or target_opponent not in host.active_seats
        or not TeamLedger.read(host.state).are_opponents(actor, target_opponent)
    ):
        return SearchOppLibOntoBfResult(
            controller=actor,
            target_opponent=target_opponent,
            card_type=spec.card_type,
            target_illegal_on_resolution=True,
            searched=False,
            search_prohibited=False,
            search_window_limit=None,
            found=False,
            chosen_ref=None,
            chosen_object_id=None,
            chosen_logical_object_id=None,
            entered_under_controller=None,
            redirected_by_replacement=False,
            shuffled=False,
        )

    chosen_oid: str | None = None
    chosen_lid: str | None = None
    entered_ctrl: str | None = None
    redirected = False
    found = False
    if selected_ref is not None:
        from .library_search_rules import library_search_constraint, library_search_object_ids

        if not library_search_constraint(host, actor, library_owner=target_opponent).prohibited:
            lib_ids = list(library_search_object_ids(host, target_opponent, "library", searching_player=actor))
            card = next(
                (host.state.cards[oid] for oid in lib_ids if oid in host.state.cards and host.state.cards[oid].ref == selected_ref),
                None,
            )
        else:
            card = None
        if card is not None and _row_matches_card_type(card, spec.card_type, host=host):
            move_kwargs: dict[str, Any] = {
                "controller": actor,
                "reason": reason,
            }
            if replacement_selections:
                move_kwargs["replacement_selections"] = tuple(replacement_selections)
            outcome = ZoneTransitionOwner(host).move_card(card.object_id, "battlefield", **move_kwargs)
            found = True
            chosen_oid = getattr(outcome, "object_id", card.object_id)
            chosen_lid = getattr(outcome, "logical_object_id", card.logical_object_id)
            moved_card = host.state.cards.get(chosen_oid) if chosen_oid else card
            entered_ctrl = getattr(moved_card, "controller", actor) if moved_card is not None and moved_card.zone == "battlefield" else None
            redirected = bool(moved_card is not None and moved_card.zone != "battlefield")

    host.shuffle_library(target_opponent, reason=reason, actor=actor, shuffling_player=target_opponent)
    return SearchOppLibOntoBfResult(
        controller=actor,
        target_opponent=target_opponent,
        card_type=spec.card_type,
        target_illegal_on_resolution=False,
        searched=True,
        search_prohibited=False,
        search_window_limit=None,
        found=found,
        chosen_ref=selected_ref if found else None,
        chosen_object_id=chosen_oid,
        chosen_logical_object_id=chosen_lid,
        entered_under_controller=entered_ctrl,
        redirected_by_replacement=redirected,
        shuffled=True,
    )


__all__ = [
    "ACTIVE_ZONE",
    "DEPENDENCIES",
    "EVENT",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "SUPPORTED_CARD_TYPES",
    "TEMPLATE",
    "VERSION",
    "SearchOppLibOntoBfResult",
    "SearchOppLibOntoBfSpec",
    "SearchOppLibPreparedChoice",
    "parse_search_opp_lib_onto_bf_effect",
    "prepare_search_opp_lib_onto_bf",
    "resolve_search_opp_lib_onto_bf",
    "search_opp_lib_onto_bf_effect",
    "search_opp_lib_onto_bf_node_capabilities",
    "search_opp_lib_onto_bf_runtime_dependencies",
    "search_opp_lib_target_schema",
    "validate_search_opp_lib_choice",
]
