"""Neutral rules owner for ETB Will of the council voting abilities (CR 701.38).

Supports two exact, closed self-ETB voting effect shapes:
1. Binary grace-or-condemnation vote (``will_of_the_council_reanimate_or_destroy``):
   - Starting with the ability's controller, each player votes publicly for
     ``grace`` or ``condemnation`` (reusing ``quorune.compiler.vote`` and
     ``quorune.semantic_choices.vote`` helpers).
   - If ``grace`` gets strictly more votes, each active player simultaneously
     returns each creature card from their graveyard to the battlefield under
     their own control via ``ZoneTransitionOwner.move_cards_simultaneously``.
   - If ``condemnation`` gets more votes or the vote is tied, destroy all
     non-phased-out creatures other than the original resolving source
     permanent incarnation via ``destruction.destroy_permanent_refs`` (CR 400.7).

2. Controller graveyard object vote (``will_of_the_council_graveyard_vote_return``):
   - Starting with the ability's controller, each player votes publicly for an
     artifact, creature, or enchantment card in the controller's graveyard.
   - If no eligible card exists in the controller's graveyard, automatically
     completes as a no-op with no prompt.
   - Simultaneously returns each card with the most votes or tied for most votes
     (still present in the controller's graveyard with matching incarnation) to
     its owner's hand via ``ZoneTransitionOwner.move_cards_simultaneously``.

No new capabilities are invented: both shapes reuse already-trusted trigger,
placement, destination-replacement, destroy, and graveyard-to-hand capabilities.
(Note: the registry currently has no generic ``vote.public`` /
``will_of_the_council`` capability; ``VoteChoiceHandler`` itself declares
``capability_dependencies = ()``.)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import effective_type_line, type_parts
from ..compiler.vote import compile_vote, parse_vote
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..semantic_runtime.card_lookup import card_by_ref_state_strict as _card_by_ref
from ..semantic_runtime.context import (
    SemanticNodeError,
    shared_require_version_flag,
)
from ..semantic_runtime.event_logging import log_minimal_event
from ..semantic_runtime.intents import RecordChoiceIntent
from ..semantic_runtime.state_access import resolve_state as _resolve_state
from .p2_common import apnap_order


SCHEMA_VERSION = 1
VERSION_FIELD = "will_of_the_council_etb_version"
MECHANIC = "will-of-the-council-etb"

GRACE_OR_CONDEMN_OP = "will_of_the_council_reanimate_or_destroy"
GRACE_OR_CONDEMN_TEMPLATE_ID = "etb-will-of-the-council-grace-or-condemnation-v1"
GRACE_OR_CONDEMN_HANDLER_ID = "choice.etb.will-of-the-council-grace-or-condemnation.v1"
GRACE_OR_CONDEMN_OPTIONS: tuple[str, str] = ("grace", "condemnation")
GRACE_OR_CONDEMN_VOTE_TEXT = (
    "Starting with you, each player votes for grace or condemnation."
)
GRACE_OR_CONDEMN_EVENT_CODE = "trigger.will_of_the_council.grace_or_condemnation"
GRACE_OR_CONDEMN_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "permanent.destroy.fixed_set",
)
GRACE_OR_CONDEMN_CORE_MECHANICS: tuple[str, ...] = (
    "cr-603-handling-triggered-abilities",
    MECHANIC,
)

GY_VOTE_RETURN_OP = "will_of_the_council_graveyard_vote_return"
GY_VOTE_RETURN_TEMPLATE_ID = "etb-will-of-the-council-graveyard-vote-return-v1"
GY_VOTE_RETURN_HANDLER_ID = "choice.etb.will-of-the-council-graveyard-vote-return.v1"
GY_VOTE_RETURN_ALLOWED_TYPES: tuple[str, ...] = ("artifact", "creature", "enchantment")
_GY_VOTE_RETURN_ALLOWED_SET: frozenset[str] = frozenset(GY_VOTE_RETURN_ALLOWED_TYPES)
GY_VOTE_RETURN_EVENT_CODE = "trigger.will_of_the_council.graveyard_vote_return"
GY_VOTE_RETURN_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "card.return.own_graveyard_to_owner_hand",
)
GY_VOTE_RETURN_CORE_MECHANICS: tuple[str, ...] = (
    "cr-603-handling-triggered-abilities",
    MECHANIC,
)

OPS: frozenset[str] = frozenset({GRACE_OR_CONDEMN_OP, GY_VOTE_RETURN_OP})

_GRACE_BASE_ALLOWED_KEYS: frozenset[str] = frozenset({
    "op",
    VERSION_FIELD,
    "vote_counts",
})
_GY_BASE_ALLOWED_KEYS: frozenset[str] = frozenset({
    "op",
    VERSION_FIELD,
    "card_types",
    "vote_counts",
})

_BINARY_VOTE_INSTRUCTION = parse_vote(GRACE_OR_CONDEMN_VOTE_TEXT)
if _BINARY_VOTE_INSTRUCTION is None or _BINARY_VOTE_INSTRUCTION.values != GRACE_OR_CONDEMN_OPTIONS:
    raise RuntimeError("Canonical grace-or-condemnation vote grammar mismatch")


# ---------------------------------------------------------------------------
# Effect builders & closed-shape validators
# ---------------------------------------------------------------------------

def _validate_vote_counts(value: Any, *, label: str) -> dict[str, int]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} vote_counts must be a mapping")
    result: dict[str, int] = {}
    for seat, count in value.items():
        if type(seat) is not str or not seat.strip():
            raise ValueError(f"{label} vote_counts keys must be nonempty seat ids")
        if type(count) is not int or count < 1:
            raise ValueError(f"{label} vote_counts values must be positive integers")
        result[seat] = count
    return result


def build_grace_or_condemnation_effect(
    *,
    vote_counts: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Build the closed typed effect spec for a binary grace/condemnation ETB vote."""
    effect: dict[str, Any] = {
        "op": GRACE_OR_CONDEMN_OP,
        VERSION_FIELD: SCHEMA_VERSION,
    }
    if vote_counts is not None:
        effect["vote_counts"] = _validate_vote_counts(
            vote_counts, label=GRACE_OR_CONDEMN_OP
        )
    return effect


def build_graveyard_vote_return_effect(
    *,
    card_types: Sequence[str] = GY_VOTE_RETURN_ALLOWED_TYPES,
    vote_counts: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Build the closed typed effect spec for a controller-graveyard vote-to-hand ETB."""
    normalized = tuple(str(t).casefold() for t in card_types)
    if normalized != GY_VOTE_RETURN_ALLOWED_TYPES:
        raise ValueError(
            f"{GY_VOTE_RETURN_OP} requires card_types == {GY_VOTE_RETURN_ALLOWED_TYPES!r}"
        )
    effect: dict[str, Any] = {
        "op": GY_VOTE_RETURN_OP,
        VERSION_FIELD: SCHEMA_VERSION,
        "card_types": list(normalized),
    }
    if vote_counts is not None:
        effect["vote_counts"] = _validate_vote_counts(
            vote_counts, label=GY_VOTE_RETURN_OP
        )
    return effect


def validate_will_of_the_council_etb_effect(effect: Mapping[str, Any]) -> str:
    """Validate a raw compiled effect dict and return its operation id."""
    if not isinstance(effect, Mapping):
        raise ValueError("Will of the council ETB effect must be a mapping")
    raw = thaw_value(effect)
    if not isinstance(raw, Mapping):
        raise ValueError("Will of the council ETB effect must be a mapping")
    op = raw.get("op")
    if op == GRACE_OR_CONDEMN_OP:
        if not set(raw).issubset(_GRACE_BASE_ALLOWED_KEYS):
            raise ValueError(f"Unexpected keys in {GRACE_OR_CONDEMN_OP}: {sorted(set(raw) - _GRACE_BASE_ALLOWED_KEYS)!r}")
        if type(raw.get(VERSION_FIELD)) is not int or raw.get(VERSION_FIELD) != SCHEMA_VERSION:
            raise ValueError(f"{GRACE_OR_CONDEMN_OP} requires {VERSION_FIELD} == {SCHEMA_VERSION}")
        if "vote_counts" in raw:
            _validate_vote_counts(raw["vote_counts"], label=GRACE_OR_CONDEMN_OP)
        return GRACE_OR_CONDEMN_OP
    if op == GY_VOTE_RETURN_OP:
        if not set(raw).issubset(_GY_BASE_ALLOWED_KEYS):
            raise ValueError(f"Unexpected keys in {GY_VOTE_RETURN_OP}: {sorted(set(raw) - _GY_BASE_ALLOWED_KEYS)!r}")
        if type(raw.get(VERSION_FIELD)) is not int or raw.get(VERSION_FIELD) != SCHEMA_VERSION:
            raise ValueError(f"{GY_VOTE_RETURN_OP} requires {VERSION_FIELD} == {SCHEMA_VERSION}")
        raw_types = raw.get("card_types")
        if (
            not isinstance(raw_types, (list, tuple))
            or tuple(str(t).casefold() for t in raw_types) != GY_VOTE_RETURN_ALLOWED_TYPES
        ):
            raise ValueError(
                f"{GY_VOTE_RETURN_OP} requires card_types == {list(GY_VOTE_RETURN_ALLOWED_TYPES)!r}"
            )
        if "vote_counts" in raw:
            _validate_vote_counts(raw["vote_counts"], label=GY_VOTE_RETURN_OP)
        return GY_VOTE_RETURN_OP
    raise ValueError(f"Unsupported Will of the council ETB operation: {op!r}")


def will_of_the_council_etb_node_capabilities(
    *,
    effects: Sequence[Any] = (),
    target_schema: Any = None,
    mechanic_ids: Sequence[str] = (),
) -> tuple[str, ...]:
    """Return trusted capability dependencies for a closed Will of the council ETB node."""
    del mechanic_ids
    if not isinstance(effects, Sequence) or isinstance(effects, (str, bytes)) or len(effects) != 1:
        return ()
    if target_schema is not None:
        return ()
    raw = thaw_value(effects[0])
    if not isinstance(raw, Mapping) or raw.get("op") not in OPS:
        return ()
    try:
        op = validate_will_of_the_council_etb_effect(raw)
    except ValueError:
        return ()
    if op == GRACE_OR_CONDEMN_OP:
        return GRACE_OR_CONDEMN_DEPS
    return GY_VOTE_RETURN_DEPS


def will_of_the_council_etb_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Return trusted runtime dependencies for a compiled semantic program."""
    effects = getattr(program, "effects", ())
    if not isinstance(effects, Sequence) or isinstance(effects, (str, bytes)) or len(effects) != 1:
        return ()
    if getattr(program, "target_schema", None) is not None:
        return ()
    return will_of_the_council_etb_node_capabilities(effects=effects, target_schema=None)


# ---------------------------------------------------------------------------
# Pure helpers shared by handlers, binding, and execution
# ---------------------------------------------------------------------------

def _card_types(host_or_state: Any, card: Any) -> frozenset[str]:
    pub_fn = getattr(host_or_state, "_public_object_query_result", None)
    if callable(pub_fn):
        try:
            row = pub_fn(card, _maximum_layer=None)
            row_types = getattr(row, "types", None)
            if row_types:
                return frozenset(str(t).casefold() for t in row_types)
        except Exception:
            pass
    tl = effective_type_line(host_or_state, card)
    if not tl:
        return frozenset()
    types, _subtypes, _supertypes = type_parts(tl)
    return frozenset(str(t).casefold() for t in types)


def _is_creature(host_or_state: Any, card: Any) -> bool:
    return "creature" in _card_types(host_or_state, card)


def _resolve_order(query: Any, controller: str) -> tuple[str, ...]:
    from ..semantic_choices.model import SemanticChoiceError

    active = tuple(str(s) for s in getattr(query, "active_seats", ()))
    raw_apnap = tuple(str(s) for s in getattr(query, "apnap_order", ()))
    seats = raw_apnap if raw_apnap else active
    if (
        not seats
        or any(not seat.strip() for seat in seats)
        or len(set(seats)) != len(seats)
        or len(seats) != len(active)
        or set(seats) != set(active)
        or controller not in seats
    ):
        raise SemanticChoiceError(
            "Will of the council vote requires current turn order and a live controller"
        )
    return apnap_order(seats, controller)


def _validate_sizes(
    order: tuple[str, ...],
    raw_vote_counts: Any,
) -> tuple[int, ...]:
    from ..semantic_choices.model import SemanticChoiceError

    if raw_vote_counts is None:
        return tuple(1 for _ in order)
    if not isinstance(raw_vote_counts, Mapping):
        raise SemanticChoiceError("Vote counts must be a mapping")
    counts: dict[str, int] = {}
    for seat, count in raw_vote_counts.items():
        if type(seat) is not str or seat not in order or type(count) is not int or count < 1:
            raise SemanticChoiceError(
                "Vote counts must be positive integers for current active players"
            )
        counts[seat] = count
    return tuple(counts.get(seat, 1) for seat in order)


def _validate_ballots(
    raw_ballots: Any,
    order: tuple[str, ...],
    sizes: tuple[int, ...],
    legal_values: frozenset[str],
) -> tuple[tuple[str, tuple[str, ...]], ...]:
    from ..semantic_choices.model import SemanticChoiceError

    if raw_ballots is None:
        return ()
    if not isinstance(raw_ballots, (list, tuple)) or len(raw_ballots) >= len(order):
        raise SemanticChoiceError("Invalid vote ballot cursor")
    result: list[tuple[str, tuple[str, ...]]] = []
    for index, entry in enumerate(raw_ballots):
        if (
            not isinstance(entry, (list, tuple))
            or len(entry) != 2
            or entry[0] != order[index]
        ):
            raise SemanticChoiceError("Saved vote ballot is out of turn order")
        raw_picks = entry[1]
        if (
            not isinstance(raw_picks, (list, tuple))
            or len(raw_picks) != sizes[index]
            or any(type(p) is not str or p not in legal_values for p in raw_picks)
        ):
            raise SemanticChoiceError(
                "Saved vote ballot must contain exactly the granted votes for legal options"
            )
        result.append((order[index], tuple(raw_picks)))
    return tuple(result)


def _graveyard_bindings(query: Any, controller: str) -> tuple[tuple[str, str], ...]:
    from ..semantic_choices.model import SemanticChoiceError

    rows = tuple(
        row
        for row in query.objects(zones=("graveyard",), owner=controller)
        if any(str(t).casefold() in _GY_VOTE_RETURN_ALLOWED_SET for t in (row.types or ()))
    )
    if not rows:
        return ()
    if (
        any(
            type(value) is not str or not value.strip()
            for row in rows
            for value in (row.ref, row.logical_object_id)
        )
        or len({row.logical_object_id for row in rows}) != len(rows)
        or len({row.ref for row in rows}) != len(rows)
    ):
        raise SemanticChoiceError(
            "Graveyard vote requires distinct current card references and incarnations"
        )
    return tuple(sorted((row.ref, row.logical_object_id) for row in rows))


def _cast_ballot_picks(
    response: Mapping[str, Any],
    choice: Any,
    slots: tuple[str, ...],
    legal_values: frozenset[str],
) -> tuple[str, ...]:
    from ..semantic_choices.context import round_answer
    from ..semantic_choices.model import SemanticChoiceError

    votes = round_answer(response, choice)
    if not isinstance(votes, Mapping) or set(votes) != set(slots):
        raise SemanticChoiceError("Submit every vote together")
    picks = tuple(votes[slot] for slot in slots)
    if any(type(pick) is not str or pick not in legal_values for pick in picks):
        raise SemanticChoiceError(
            "A ballot must contain only currently legal vote options"
        )
    return picks


def _resolve_source_identity(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> tuple[str, str, str]:
    """Capture source ref, object_id, and logical_object_id for CR 400.7 self-exclusion."""
    source_ref = str(
        raw_effect.get("_source_ref")
        or getattr(item, "source_ref", None)
        or ""
    )
    source_object_id = str(
        raw_effect.get("_source_object_id")
        or getattr(item, "source_object_id", None)
        or ""
    )
    source_logical_id = str(
        raw_effect.get("_source_logical_object_id")
        or getattr(item, "source_logical_object_id", None)
        or ""
    )
    if source_ref and (not source_object_id or not source_logical_id):
        card = _card_by_ref(host, source_ref)
        if card is not None:
            if not source_object_id:
                source_object_id = str(getattr(card, "object_id", "") or "")
            if not source_logical_id:
                source_logical_id = str(getattr(card, "logical_object_id", "") or "")
    if source_object_id and (not source_ref or not source_logical_id):
        state = _resolve_state(host)
        card = state.cards.get(source_object_id)
        if card is not None:
            if not source_ref:
                source_ref = str(getattr(card, "ref", "") or "")
            if not source_logical_id:
                source_logical_id = str(getattr(card, "logical_object_id", "") or "")
    return source_ref, source_object_id, source_logical_id


def _tally_counts(
    keys: Sequence[str],
    ballots: Sequence[tuple[str, tuple[str, ...]]],
) -> dict[str, int]:
    totals = {key: 0 for key in keys}
    for _seat, picks in ballots:
        for pick in picks:
            totals[pick] = totals.get(pick, 0) + 1
    return totals


# ---------------------------------------------------------------------------
# Typed intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WillOfTheCouncilGraceOrCondemnationIntent:
    """Commit the outcome of a completed grace-or-condemnation Will of the council vote."""

    actor: str
    stack_ref: str
    source_ref: str
    source_object_id: str
    source_logical_object_id: str
    grace_votes: int
    condemnation_votes: int
    ballots: tuple[tuple[str, tuple[str, ...]], ...]

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise GameRuleError("Grace-or-condemnation intent requires a valid actor")
        if type(self.grace_votes) is not int or self.grace_votes < 0:
            raise GameRuleError("grace_votes must be a nonnegative integer")
        if type(self.condemnation_votes) is not int or self.condemnation_votes < 0:
            raise GameRuleError("condemnation_votes must be a nonnegative integer")


@dataclass(frozen=True, slots=True)
class WillOfTheCouncilGraveyardReturnIntent:
    """Simultaneously return all winning voted cards from controller's graveyard to hand."""

    actor: str
    stack_ref: str
    source_ref: str
    winning_bindings: tuple[tuple[str, str], ...]
    ballots: tuple[tuple[str, tuple[str, ...]], ...]
    totals: tuple[tuple[str, int], ...]

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise GameRuleError("Graveyard vote return intent requires a valid actor")


@dataclass(frozen=True, slots=True)
class WillOfTheCouncilNoopIntent:
    """Record a Will of the council trigger that finished without any legal candidates."""

    actor: str
    stack_ref: str
    operation: str
    reason: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise GameRuleError("Will of the council noop intent requires a valid actor")


INTENT_TYPES: tuple[type, ...] = (
    WillOfTheCouncilGraceOrCondemnationIntent,
    WillOfTheCouncilGraveyardReturnIntent,
    WillOfTheCouncilNoopIntent,
)


# ---------------------------------------------------------------------------
# Stack binding & intent execution
# ---------------------------------------------------------------------------

def bind_will_of_the_council_etb_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind a Will of the council ETB effect dict with controller and source incarnation."""
    op = raw_effect.get("op")
    if op not in OPS:
        return None
    shared_require_version_flag(
        raw_effect,
        VERSION_FIELD,
        op,
        op_label="op=",
        repr_op=True,
        version_label="will_of_the_council_etb version",
    )
    controller = getattr(item, "controller", None) or raw_effect.get("controller")
    if type(controller) is not str or not controller:
        raise SemanticNodeError(f"Missing controller when binding op={op!r}")
    source_ref, source_object_id, source_logical_id = _resolve_source_identity(
        host, item, raw_effect
    )
    stack_ref = str(raw_effect.get("_stack_ref") or getattr(item, "ref", None) or "")
    bound = dict(thaw_value(raw_effect))
    bound["controller"] = controller
    bound["player"] = controller
    if stack_ref:
        bound["_stack_ref"] = stack_ref
    if source_ref:
        bound["_source_ref"] = source_ref
    if source_object_id:
        bound["_source_object_id"] = source_object_id
    if source_logical_id:
        bound["_source_logical_object_id"] = source_logical_id
    bound.setdefault("vote_counts", {})
    return bound


def _execute_grace_or_condemnation(
    sink: Any,
    intent: WillOfTheCouncilGraceOrCondemnationIntent,
) -> tuple[str, dict[str, Any]]:
    from .. import destruction
    from ..zone_transition_model import ZoneTransitionKind
    from ..zone_transitions import ZoneTransitionOwner

    state = _resolve_state(sink)
    if intent.grace_votes > intent.condemnation_votes:
        # Grace wins: each active player returns each creature card from their
        # graveyard to the battlefield simultaneously under their own control.
        active_seats = tuple(
            seat
            for seat in getattr(state, "turn_order", tuple(state.players.keys()))
            if seat in state.players and getattr(state.players[seat], "in_game", True)
        )
        ordered_seats = apnap_order(active_seats, intent.actor)
        moves: list[tuple[str, str]] = []
        transition_kinds: dict[str, ZoneTransitionKind] = {}
        destination_controllers: dict[str, str] = {}
        seen_oids: set[str] = set()
        moved_refs: list[str] = []
        for seat in ordered_seats:
            player = state.players.get(seat)
            if player is None:
                continue
            gy = player.zones.get("graveyard") or ()
            for oid in gy:
                if oid in seen_oids:
                    continue
                card = state.cards.get(oid)
                if card is None or card.zone != "graveyard":
                    continue
                if not _is_creature(sink, card):
                    continue
                seen_oids.add(oid)
                moves.append((oid, "battlefield"))
                transition_kinds[oid] = ZoneTransitionKind.ORDINARY
                destination_controllers[oid] = seat
                moved_refs.append(card.ref)

        if moves:
            ZoneTransitionOwner(sink).move_cards_simultaneously(
                moves,
                reason=MECHANIC,
                transition_kinds=transition_kinds,
                destination_controllers=destination_controllers,
            )

        details = {
            "outcome": "grace",
            "source_ref": intent.source_ref,
            "stack_ref": intent.stack_ref,
            "totals": {
                "grace": intent.grace_votes,
                "condemnation": intent.condemnation_votes,
            },
            "ballots": [[seat, list(picks)] for seat, picks in intent.ballots],
            "returned_refs": moved_refs,
            "destroyed_refs": [],
        }
        log_minimal_event(
            sink,
            intent.actor,
            GRACE_OR_CONDEMN_EVENT_CODE,
            f"Grace won ({intent.grace_votes}-{intent.condemnation_votes}); returned {len(moved_refs)} creature card(s).",
            details,
        )
        return intent.actor, details

    # Condemnation wins or vote is tied: destroy all creatures other than the
    # original resolving source permanent incarnation (CR 400.7).
    to_destroy: list[str] = []
    for card in state.cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "phased_out", False):
            continue
        if not _is_creature(sink, card):
            continue
        if intent.source_object_id and card.object_id == intent.source_object_id:
            if (
                not intent.source_logical_object_id
                or getattr(card, "logical_object_id", None) == intent.source_logical_object_id
            ):
                continue
        to_destroy.append(card.ref)
    to_destroy.sort()

    if to_destroy:
        destruction.destroy_permanent_refs(
            sink,
            tuple(to_destroy),
            actor=intent.actor,
            reason=MECHANIC,
        )

    outcome = "condemnation" if intent.condemnation_votes > intent.grace_votes else "tie_condemnation"
    details = {
        "outcome": outcome,
        "source_ref": intent.source_ref,
        "stack_ref": intent.stack_ref,
        "totals": {
            "grace": intent.grace_votes,
            "condemnation": intent.condemnation_votes,
        },
        "ballots": [[seat, list(picks)] for seat, picks in intent.ballots],
        "returned_refs": [],
        "destroyed_refs": to_destroy,
    }
    log_minimal_event(
        sink,
        intent.actor,
        GRACE_OR_CONDEMN_EVENT_CODE,
        f"Condemnation prevailed ({intent.grace_votes}-{intent.condemnation_votes}); destroyed {len(to_destroy)} creature(s).",
        details,
    )
    return intent.actor, details


def _execute_graveyard_vote_return(
    sink: Any,
    intent: WillOfTheCouncilGraveyardReturnIntent,
) -> tuple[str, dict[str, Any]]:
    from ..zone_transition_model import ZoneTransitionKind
    from ..zone_transitions import ZoneTransitionOwner

    state = _resolve_state(sink)
    player = state.players.get(intent.actor)
    gy_ids = set(player.zones.get("graveyard") or ()) if player is not None else set()

    moves: list[tuple[str, str]] = []
    transition_kinds: dict[str, ZoneTransitionKind] = {}
    returned_refs: list[str] = []
    seen_oids: set[str] = set()
    for ref, expected_lid in intent.winning_bindings:
        card = _card_by_ref(sink, ref)
        if card is None or card.zone != "graveyard":
            continue
        if card.object_id not in gy_ids or card.object_id in seen_oids:
            continue
        if expected_lid and getattr(card, "logical_object_id", None) != expected_lid:
            continue
        if not (_card_types(sink, card) & _GY_VOTE_RETURN_ALLOWED_SET):
            continue
        seen_oids.add(card.object_id)
        moves.append((card.object_id, "hand"))
        transition_kinds[card.object_id] = ZoneTransitionKind.ORDINARY
        returned_refs.append(card.ref)

    if moves:
        ZoneTransitionOwner(sink).move_cards_simultaneously(
            moves,
            reason=MECHANIC,
            transition_kinds=transition_kinds,
        )

    details = {
        "outcome": "returned" if returned_refs else "none_returned",
        "source_ref": intent.source_ref,
        "stack_ref": intent.stack_ref,
        "ballots": [[seat, list(picks)] for seat, picks in intent.ballots],
        "totals": dict(intent.totals),
        "winners": [ref for ref, _ in intent.winning_bindings],
        "returned_refs": returned_refs,
    }
    log_minimal_event(
        sink,
        intent.actor,
        GY_VOTE_RETURN_EVENT_CODE,
        f"Returned {len(returned_refs)} voted card(s) to {intent.actor}'s hand.",
        details,
    )
    return intent.actor, details


def execute_will_of_the_council_etb_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    """Execute a typed Will of the council ETB intent."""
    if isinstance(intent, WillOfTheCouncilGraceOrCondemnationIntent):
        return _execute_grace_or_condemnation(sink, intent)
    if isinstance(intent, WillOfTheCouncilGraveyardReturnIntent):
        return _execute_graveyard_vote_return(sink, intent)
    if isinstance(intent, WillOfTheCouncilNoopIntent):
        event_code = (
            GRACE_OR_CONDEMN_EVENT_CODE
            if intent.operation == GRACE_OR_CONDEMN_OP
            else GY_VOTE_RETURN_EVENT_CODE
        )
        details = {
            "outcome": "noop",
            "stack_ref": intent.stack_ref,
            "reason": intent.reason,
        }
        log_minimal_event(sink, intent.actor, event_code, intent.reason, details)
        return intent.actor, details
    raise SemanticNodeError(
        f"Unsupported Will of the council ETB intent: {type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Semantic choice handlers
# ---------------------------------------------------------------------------

def _validate_controller_and_actor(
    effect: Mapping[str, Any],
    context: Any,
    *,
    expected_op: str,
) -> tuple[str, str]:
    from ..semantic_choices.model import SemanticChoiceError

    if effect.get("op") != expected_op:
        raise SemanticChoiceError(f"Expected op={expected_op!r}")
    if type(effect.get(VERSION_FIELD)) is not int or effect.get(VERSION_FIELD) != SCHEMA_VERSION:
        raise SemanticChoiceError(
            f"{expected_op} requires {VERSION_FIELD} == {SCHEMA_VERSION}"
        )
    controller = getattr(context, "stack_controller", None) or effect.get("controller")
    if type(controller) is not str or not controller:
        raise SemanticChoiceError(f"{expected_op} requires a valid stack_controller")
    if effect.get("controller") not in (None, controller):
        raise SemanticChoiceError(f"{expected_op} controller does not match resolving stack_controller")
    stack_ref = str(effect.get("_stack_ref") or getattr(context, "stack_ref", "") or "")
    return controller, stack_ref


def _check_prepare_actor(context: Any, controller: str, next_voter: str) -> None:
    from ..semantic_choices.model import SemanticChoiceError

    actor = getattr(context, "actor", None)
    if actor not in (controller, next_voter):
        raise SemanticChoiceError(
            f"Only the resolving controller ({controller!r}) or current voter ({next_voter!r}) may prepare vote"
        )


@dataclass(frozen=True, slots=True)
class WillOfTheCouncilGraceOrCondemnationChoiceHandler:
    """CR 701.38 Will of the council binary vote (grace vs. condemnation)."""

    requires_round_responder: bool = True
    operation: str = GRACE_OR_CONDEMN_OP
    handler_id: str = GRACE_OR_CONDEMN_HANDLER_ID
    schema_version: int = SCHEMA_VERSION
    family: str = "vote.will_of_the_council"
    rule_references: tuple[str, ...] = ("400.7", "603.4", "608.2c", "701.7", "701.38")
    capability_dependencies: tuple[str, ...] = GRACE_OR_CONDEMN_DEPS
    continuation_fields: tuple[str, ...] = (
        "op",
        VERSION_FIELD,
        "controller",
        "player",
        "vote_counts",
        "_stack_ref",
        "_source_ref",
        "_source_object_id",
        "_source_logical_object_id",
        "_order",
        "_sizes",
        "_ballots",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "voter",
        "ballots",
        "legal_actions.choice_schema",
    )
    mutation_path: tuple[str, ...] = (
        "RecordChoiceIntent",
        "WillOfTheCouncilGraceOrCondemnationIntent",
    )
    replay_fixture: str = "will-of-the-council-grace-or-condemnation"
    test_modules: tuple[str, ...] = ("tests.test_will_of_the_council_etb_e2e",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..semantic_choices.model import (
            DecisionMapChoice,
            SemanticChoiceError,
            automatic_preparation,
            requested_preparation,
        )

        controller, stack_ref = _validate_controller_and_actor(
            effect, context, expected_op=self.operation
        )
        raw_vote_counts = effect.get("vote_counts") or {}
        if not isinstance(raw_vote_counts, Mapping):
            raise SemanticChoiceError("Vote counts must be a mapping")
        # Reuse canonical vote compiler validation from quorune.compiler.vote.
        try:
            compiled = compile_vote(
                GRACE_OR_CONDEMN_VOTE_TEXT,
                controller=controller,
                vote_counts=dict(raw_vote_counts),
            )
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if compiled is None:
            raise SemanticChoiceError("Failed to compile grace-or-condemnation vote")

        order = _resolve_order(context.query, controller)
        if "_order" in effect and tuple(str(s) for s in effect["_order"]) != order:
            raise SemanticChoiceError("Vote turn order changed during voting")
        sizes = _validate_sizes(order, raw_vote_counts)
        if "_sizes" in effect and tuple(effect["_sizes"]) != sizes:
            raise SemanticChoiceError("Vote counts changed during voting")
        ballots = _validate_ballots(
            effect.get("_ballots"), order, sizes, frozenset(GRACE_OR_CONDEMN_OPTIONS)
        )
        if not order:
            return automatic_preparation(
                continuation_effect=FrozenMap({
                    "op": self.operation,
                    VERSION_FIELD: SCHEMA_VERSION,
                    "controller": controller,
                    "player": controller,
                    "_stack_ref": stack_ref,
                }),
                intent=WillOfTheCouncilNoopIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    operation=self.operation,
                    reason="No active voters available.",
                ),
                reason="No active voters available.",
            )

        index = len(ballots)
        next_voter = order[index]
        _check_prepare_actor(context, controller, next_voter)
        vote_count = sizes[index]
        slots = tuple(f"vote:{i}" for i in range(vote_count))
        choice = DecisionMapChoice(
            "votes",
            slots,
            len(slots),
            GRACE_OR_CONDEMN_OPTIONS,
            companion_schema=FrozenMap({"voter": next_voter}),
        )
        continuation = FrozenMap({
            "op": self.operation,
            VERSION_FIELD: SCHEMA_VERSION,
            "controller": controller,
            "player": next_voter,
            "vote_counts": dict(raw_vote_counts),
            "_stack_ref": stack_ref,
            "_source_ref": str(effect.get("_source_ref") or ""),
            "_source_object_id": str(effect.get("_source_object_id") or ""),
            "_source_logical_object_id": str(effect.get("_source_logical_object_id") or ""),
            "_order": order,
            "_sizes": sizes,
            "_ballots": ballots,
        })
        public_context = FrozenMap({
            "stack": stack_ref,
            "operation": self.operation,
            "voter": next_voter,
            "ballots": [[seat, list(picks)] for seat, picks in ballots],
            "options": list(GRACE_OR_CONDEMN_OPTIONS),
        })
        return requested_preparation(
            prompt="Will of the council: vote for grace or condemnation.",
            choice=choice,
            public_context=public_context,
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> Any:
        from ..semantic_choices.model import (
            DecisionMapChoice,
            SemanticChoiceCompletion,
            SemanticChoiceError,
            intent_completion,
        )
        from ..semantic_choices.vote import councils_dilemma_vote_totals

        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        if not isinstance(effect, Mapping) or effect.get("op") != self.operation:
            raise SemanticChoiceError("Invalid grace-or-condemnation vote continuation")
        if type(effect.get(VERSION_FIELD)) is not int or effect.get(VERSION_FIELD) != SCHEMA_VERSION:
            raise SemanticChoiceError("Grace-or-condemnation vote continuation version mismatch")
        frame = getattr(continuation, "semantic_frame", None)
        controller = (
            getattr(frame, "controller", None)
            if frame is not None
            else effect.get("controller")
        )
        if type(controller) is not str or not controller or effect.get("controller") != controller:
            raise SemanticChoiceError("Vote continuation lost its resolving stack_controller")

        order = _resolve_order(query, controller)
        if tuple(str(s) for s in (effect.get("_order") or ())) != order:
            raise SemanticChoiceError("Vote turn order changed since preparation")
        sizes = _validate_sizes(order, effect.get("vote_counts"))
        if tuple(effect.get("_sizes") or ()) != sizes:
            raise SemanticChoiceError("Vote counts changed since preparation")
        ballots = _validate_ballots(
            effect.get("_ballots"), order, sizes, frozenset(GRACE_OR_CONDEMN_OPTIONS)
        )
        index = len(ballots)
        voter = order[index]
        if effect.get("player") != voter:
            raise SemanticChoiceError("Vote continuation voter does not match turn order")

        slots = tuple(f"vote:{i}" for i in range(sizes[index]))
        choice = DecisionMapChoice(
            "votes",
            slots,
            len(slots),
            GRACE_OR_CONDEMN_OPTIONS,
            companion_schema=FrozenMap({"voter": voter}),
        )
        picks = _cast_ballot_picks(response, choice, slots, frozenset(GRACE_OR_CONDEMN_OPTIONS))
        new_ballots = (*ballots, (voter, picks))
        stack_ref = str(effect.get("_stack_ref") or getattr(continuation, "stack_ref", "") or "")
        ballot_details: dict[str, Any] = {
            "stack": stack_ref,
            "player": voter,
            "kind": "word",
            "votes": picks,
        }

        if len(new_ballots) < len(order):
            ballot_intent = RecordChoiceIntent(
                voter,
                "vote.cast",
                f"{voter} voted for {', '.join(picks)}.",
                FrozenMap(ballot_details),
            )
            next_effect = FrozenMap({
                **dict(thaw_value(effect)),
                "player": order[len(new_ballots)],
                "_ballots": new_ballots,
            })
            return intent_completion(
                intent=ballot_intent,
                prepend_effects=(next_effect,),
            )

        raw_totals = _tally_counts(GRACE_OR_CONDEMN_OPTIONS, new_ballots)
        ballot_details["totals"] = tuple(
            (opt, raw_totals[opt]) for opt in GRACE_OR_CONDEMN_OPTIONS
        )
        ballot_details["tally"] = ballot_details["totals"]
        grace_votes, condemnation_votes = councils_dilemma_vote_totals(
            {**ballot_details, "totals": raw_totals}, GRACE_OR_CONDEMN_OPTIONS
        )
        ballot_intent = RecordChoiceIntent(
            voter,
            "vote.cast",
            f"{voter} voted for {', '.join(picks)}.",
            FrozenMap(ballot_details),
        )
        outcome_intent = WillOfTheCouncilGraceOrCondemnationIntent(
            actor=controller,
            stack_ref=stack_ref,
            source_ref=str(effect.get("_source_ref") or ""),
            source_object_id=str(effect.get("_source_object_id") or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            grace_votes=grace_votes,
            condemnation_votes=condemnation_votes,
            ballots=new_ballots,
        )
        return SemanticChoiceCompletion(intents=(ballot_intent, outcome_intent))


@dataclass(frozen=True, slots=True)
class WillOfTheCouncilGraveyardVoteReturnChoiceHandler:
    """CR 701.38 Will of the council vote for a card in controller's graveyard."""

    requires_round_responder: bool = True
    operation: str = GY_VOTE_RETURN_OP
    handler_id: str = GY_VOTE_RETURN_HANDLER_ID
    schema_version: int = SCHEMA_VERSION
    family: str = "vote.will_of_the_council"
    rule_references: tuple[str, ...] = ("400.7", "603.4", "608.2c", "701.38")
    capability_dependencies: tuple[str, ...] = GY_VOTE_RETURN_DEPS
    continuation_fields: tuple[str, ...] = (
        "op",
        VERSION_FIELD,
        "controller",
        "player",
        "card_types",
        "vote_counts",
        "_stack_ref",
        "_source_ref",
        "_source_object_id",
        "_source_logical_object_id",
        "_order",
        "_sizes",
        "_bindings",
        "_ballots",
    )
    private_data: tuple[str, ...] = ("Object incarnation bindings",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "voter",
        "ballots",
        "legal_actions.choice_schema",
    )
    mutation_path: tuple[str, ...] = (
        "RecordChoiceIntent",
        "WillOfTheCouncilGraveyardReturnIntent",
        "WillOfTheCouncilNoopIntent",
    )
    replay_fixture: str = "will-of-the-council-graveyard-vote-return"
    test_modules: tuple[str, ...] = ("tests.test_will_of_the_council_etb_e2e",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..semantic_choices.model import (
            DecisionMapChoice,
            SemanticChoiceError,
            automatic_preparation,
            requested_preparation,
        )

        controller, stack_ref = _validate_controller_and_actor(
            effect, context, expected_op=self.operation
        )
        raw_types = effect.get("card_types", list(GY_VOTE_RETURN_ALLOWED_TYPES))
        if (
            not isinstance(raw_types, (list, tuple))
            or tuple(str(t).casefold() for t in raw_types) != GY_VOTE_RETURN_ALLOWED_TYPES
        ):
            raise SemanticChoiceError(
                f"{self.operation} requires card_types == {list(GY_VOTE_RETURN_ALLOWED_TYPES)!r}"
            )
        raw_vote_counts = effect.get("vote_counts") or {}
        if not isinstance(raw_vote_counts, Mapping):
            raise SemanticChoiceError("Vote counts must be a mapping")

        order = _resolve_order(context.query, controller)
        if "_order" in effect and tuple(str(s) for s in effect["_order"]) != order:
            raise SemanticChoiceError("Vote turn order changed during voting")
        sizes = _validate_sizes(order, raw_vote_counts)
        if "_sizes" in effect and tuple(effect["_sizes"]) != sizes:
            raise SemanticChoiceError("Vote counts changed during voting")

        if "_bindings" in effect:
            raw_bindings = effect["_bindings"]
            if (
                not isinstance(raw_bindings, (list, tuple))
                or not raw_bindings
                or any(
                    not isinstance(pair, (list, tuple))
                    or len(pair) != 2
                    or type(pair[0]) is not str
                    or type(pair[1]) is not str
                    or not pair[0].strip()
                    or not pair[1].strip()
                    for pair in raw_bindings
                )
            ):
                raise SemanticChoiceError("Saved graveyard vote bindings are malformed")
            bindings = tuple((pair[0], pair[1]) for pair in raw_bindings)
        else:
            bindings = _graveyard_bindings(context.query, controller)

        if not bindings:
            return automatic_preparation(
                continuation_effect=FrozenMap({
                    "op": self.operation,
                    VERSION_FIELD: SCHEMA_VERSION,
                    "controller": controller,
                    "player": controller,
                    "card_types": list(GY_VOTE_RETURN_ALLOWED_TYPES),
                    "_stack_ref": stack_ref,
                }),
                intent=WillOfTheCouncilNoopIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    operation=self.operation,
                    reason="No artifact, creature, or enchantment cards in your graveyard.",
                ),
                reason="No artifact, creature, or enchantment cards in your graveyard.",
            )

        legal_refs = tuple(ref for ref, _ in bindings)
        ballots = _validate_ballots(
            effect.get("_ballots"), order, sizes, frozenset(legal_refs)
        )
        index = len(ballots)
        next_voter = order[index]
        _check_prepare_actor(context, controller, next_voter)
        vote_count = sizes[index]
        slots = tuple(f"vote:{i}" for i in range(vote_count))
        choice = DecisionMapChoice(
            "votes",
            slots,
            len(slots),
            legal_refs,
            companion_schema=FrozenMap({"voter": next_voter}),
        )
        continuation = FrozenMap({
            "op": self.operation,
            VERSION_FIELD: SCHEMA_VERSION,
            "controller": controller,
            "player": next_voter,
            "card_types": list(GY_VOTE_RETURN_ALLOWED_TYPES),
            "vote_counts": dict(raw_vote_counts),
            "_stack_ref": stack_ref,
            "_source_ref": str(effect.get("_source_ref") or ""),
            "_source_object_id": str(effect.get("_source_object_id") or ""),
            "_source_logical_object_id": str(effect.get("_source_logical_object_id") or ""),
            "_order": order,
            "_sizes": sizes,
            "_bindings": bindings,
            "_ballots": ballots,
        })
        public_context = FrozenMap({
            "stack": stack_ref,
            "operation": self.operation,
            "voter": next_voter,
            "graveyard_owner": controller,
            "ballots": [[seat, list(picks)] for seat, picks in ballots],
            "card_types": list(GY_VOTE_RETURN_ALLOWED_TYPES),
        })
        return requested_preparation(
            prompt=(
                f"Will of the council: vote for an artifact, creature, or "
                f"enchantment card in {controller}'s graveyard."
            ),
            choice=choice,
            public_context=public_context,
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> Any:
        from ..semantic_choices.model import (
            DecisionMapChoice,
            SemanticChoiceCompletion,
            SemanticChoiceError,
            intent_completion,
        )

        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        if not isinstance(effect, Mapping) or effect.get("op") != self.operation:
            raise SemanticChoiceError("Invalid graveyard vote continuation")
        if type(effect.get(VERSION_FIELD)) is not int or effect.get(VERSION_FIELD) != SCHEMA_VERSION:
            raise SemanticChoiceError("Graveyard vote continuation version mismatch")
        frame = getattr(continuation, "semantic_frame", None)
        controller = (
            getattr(frame, "controller", None)
            if frame is not None
            else effect.get("controller")
        )
        if type(controller) is not str or not controller or effect.get("controller") != controller:
            raise SemanticChoiceError("Vote continuation lost its resolving stack_controller")

        order = _resolve_order(query, controller)
        if tuple(str(s) for s in (effect.get("_order") or ())) != order:
            raise SemanticChoiceError("Vote turn order changed since preparation")
        sizes = _validate_sizes(order, effect.get("vote_counts"))
        if tuple(effect.get("_sizes") or ()) != sizes:
            raise SemanticChoiceError("Vote counts changed since preparation")

        raw_bindings = effect.get("_bindings")
        if (
            not isinstance(raw_bindings, (list, tuple))
            or not raw_bindings
            or any(
                not isinstance(pair, (list, tuple))
                or len(pair) != 2
                or type(pair[0]) is not str
                or type(pair[1]) is not str
                for pair in raw_bindings
            )
        ):
            raise SemanticChoiceError("Saved graveyard vote bindings are malformed")
        bindings = tuple((pair[0], pair[1]) for pair in raw_bindings)
        binding_map = dict(bindings)
        legal_refs = tuple(ref for ref, _ in bindings)
        if len(binding_map) != len(bindings):
            raise SemanticChoiceError("Duplicate ref in graveyard vote bindings")

        ballots = _validate_ballots(
            effect.get("_ballots"), order, sizes, frozenset(legal_refs)
        )
        index = len(ballots)
        voter = order[index]
        if effect.get("player") != voter:
            raise SemanticChoiceError("Vote continuation voter does not match turn order")

        slots = tuple(f"vote:{i}" for i in range(sizes[index]))
        choice = DecisionMapChoice(
            "votes",
            slots,
            len(slots),
            legal_refs,
            companion_schema=FrozenMap({"voter": voter}),
        )
        picks = _cast_ballot_picks(response, choice, slots, frozenset(legal_refs))
        new_ballots = (*ballots, (voter, picks))
        stack_ref = str(effect.get("_stack_ref") or getattr(continuation, "stack_ref", "") or "")
        ballot_details: dict[str, Any] = {
            "stack": stack_ref,
            "player": voter,
            "kind": "object",
            "votes": picks,
        }

        if len(new_ballots) < len(order):
            ballot_intent = RecordChoiceIntent(
                voter,
                "vote.cast",
                f"{voter} voted for {', '.join(picks)}.",
                FrozenMap(ballot_details),
            )
            next_effect = FrozenMap({
                **dict(thaw_value(effect)),
                "player": order[len(new_ballots)],
                "_ballots": new_ballots,
            })
            return intent_completion(
                intent=ballot_intent,
                prepend_effects=(next_effect,),
            )

        totals = _tally_counts(legal_refs, new_ballots)
        max_votes = max(totals.values())
        winner_refs = tuple(sorted(ref for ref, count in totals.items() if count == max_votes))
        winning_bindings = tuple((ref, binding_map[ref]) for ref in winner_refs)
        ballot_details["totals"] = tuple(sorted(totals.items()))
        ballot_details["winners"] = winner_refs
        ballot_intent = RecordChoiceIntent(
            voter,
            "vote.cast",
            f"{voter} voted for {', '.join(picks)}.",
            FrozenMap(ballot_details),
        )
        outcome_intent = WillOfTheCouncilGraveyardReturnIntent(
            actor=controller,
            stack_ref=stack_ref,
            source_ref=str(effect.get("_source_ref") or ""),
            winning_bindings=winning_bindings,
            ballots=new_ballots,
            totals=tuple(sorted(totals.items())),
        )
        return SemanticChoiceCompletion(intents=(ballot_intent, outcome_intent))


CHOICE_HANDLERS: tuple[Any, ...] = (
    WillOfTheCouncilGraceOrCondemnationChoiceHandler(),
    WillOfTheCouncilGraveyardVoteReturnChoiceHandler(),
)


__all__ = [
    "CHOICE_HANDLERS",
    "GRACE_OR_CONDEMN_CORE_MECHANICS",
    "GRACE_OR_CONDEMN_DEPS",
    "GRACE_OR_CONDEMN_EVENT_CODE",
    "GRACE_OR_CONDEMN_HANDLER_ID",
    "GRACE_OR_CONDEMN_OP",
    "GRACE_OR_CONDEMN_OPTIONS",
    "GRACE_OR_CONDEMN_TEMPLATE_ID",
    "GRACE_OR_CONDEMN_VOTE_TEXT",
    "GY_VOTE_RETURN_ALLOWED_TYPES",
    "GY_VOTE_RETURN_CORE_MECHANICS",
    "GY_VOTE_RETURN_DEPS",
    "GY_VOTE_RETURN_EVENT_CODE",
    "GY_VOTE_RETURN_HANDLER_ID",
    "GY_VOTE_RETURN_OP",
    "GY_VOTE_RETURN_TEMPLATE_ID",
    "INTENT_TYPES",
    "MECHANIC",
    "OPS",
    "SCHEMA_VERSION",
    "VERSION_FIELD",
    "WillOfTheCouncilGraceOrCondemnationChoiceHandler",
    "WillOfTheCouncilGraceOrCondemnationIntent",
    "WillOfTheCouncilGraveyardReturnIntent",
    "WillOfTheCouncilGraveyardVoteReturnChoiceHandler",
    "WillOfTheCouncilNoopIntent",
    "bind_will_of_the_council_etb_effect",
    "build_grace_or_condemnation_effect",
    "build_graveyard_vote_return_effect",
    "execute_will_of_the_council_etb_intent",
    "validate_will_of_the_council_etb_effect",
    "will_of_the_council_etb_node_capabilities",
    "will_of_the_council_etb_runtime_dependencies",
]
