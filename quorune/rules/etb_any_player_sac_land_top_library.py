"""Neutral runtime and capability helper for ETB any-player land-sacrifice triggers.

CR 101.4, 400.7, 603.2, 608.2c, 614.6, 701.17a:
"When this creature enters, any player may sacrifice a land of their choice. If a player
does, put this creature on top of its owner's library."

Reuses existing affected-player sacrifice and zone-transition owners with zero new
capabilities.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key


FIELD = "etb_any_player_sac_land_top_library_version"
VERSION = 1
SPEC_FIELD = "etb_any_player_sac_land_top_library"
OPERATION = "etb_any_player_sac_land_top_library"
EVENT = "permanent.enter.self"
ACTIVE_ZONE = "battlefield"
VARIANT = "source_enters_battlefield"
MECHANIC = "etb-any-player-sac-land-top-library"
TEMPLATE = "etb-any-player-sac-land-top-library-v1"

DEPENDENCIES: tuple[str, ...] = (
    "choice.affected_player.fixed_sacrifice",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)

SUPPORTED_PERMANENT_TYPES: tuple[str, ...] = ("land",)
_SUPPORTED_PERMANENT_TYPE_SET = frozenset(SUPPORTED_PERMANENT_TYPES)
_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "permanent_type"})
_ALLOWED_DECISION_KEYS = frozenset({"sacrifice", "selected_ref", "replacement_selections"})


@dataclass(frozen=True, slots=True)
class EtbAnyPlayerSacLandTopLibrarySpec:
    """Closed specification for an ETB any-player optional land-sacrifice trigger."""

    controller: str = "$controller"
    permanent_type: str = "land"

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("ETB any-player land-sacrifice controller must be a nonempty string")
        if type(self.permanent_type) is not str or self.permanent_type not in _SUPPORTED_PERMANENT_TYPE_SET:
            raise ValueError(
                f"Unsupported permanent type for ETB any-player land-sacrifice: {self.permanent_type!r}"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "permanent_type": self.permanent_type,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> EtbAnyPlayerSacLandTopLibrarySpec:
        if not isinstance(raw, Mapping):
            raise ValueError("ETB any-player land-sacrifice spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("ETB any-player land-sacrifice spec has invalid keys")
        return cls(
            controller=data["controller"],
            permanent_type=data["permanent_type"],
        )


@dataclass(frozen=True, slots=True)
class AnyPlayerSacLandOutcome:
    """Committed outcome for one player in APNAP decision order."""

    player: str
    chose_sacrifice: bool
    sacrificed: bool
    sacrificed_ref: str | None
    sacrificed_object_id: str | None
    sacrificed_logical_object_id: str | None
    redirected_by_replacement: bool
    no_eligible_permanent: bool


@dataclass(frozen=True, slots=True)
class EtbAnyPlayerSacLandTopLibraryResult:
    """Committed outcome of resolving one ETB any-player land-sacrifice trigger."""

    controller: str
    apnap_order: tuple[str, ...]
    outcomes: tuple[AnyPlayerSacLandOutcome, ...]
    any_sacrificed: bool
    sacrificing_players: tuple[str, ...]
    source_moved_to_top: bool
    source_redirected_by_replacement: bool
    source_already_left: bool
    source_owner: str | None
    source_ref: str | None


def etb_any_player_sac_land_top_library_effect(
    *,
    controller: str = "$controller",
    permanent_type: str = "land",
) -> dict[str, Any]:
    """Build the closed effect dict for an ETB any-player land-sacrifice trigger."""
    spec = EtbAnyPlayerSacLandTopLibrarySpec(
        controller=controller,
        permanent_type=permanent_type,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_etb_any_player_sac_land_top_library_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> EtbAnyPlayerSacLandTopLibrarySpec:
    """Validate and decode one closed ETB any-player land-sacrifice effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("ETB any-player land-sacrifice effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("ETB any-player land-sacrifice effect has an invalid shape or version")
    spec = EtbAnyPlayerSacLandTopLibrarySpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("ETB any-player land-sacrifice controller does not match expected controller")
    return spec


def etb_any_player_sac_land_top_library_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return reused capability dependencies when effects/schema match this owner."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_etb_any_player_sac_land_top_library_effect(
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
    return (
        getattr(program, "active_zone", None) == ACTIVE_ZONE
        and getattr(program, "event", None) in {EVENT, "permanent.enter"}
    )


def etb_any_player_sac_land_top_library_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return reused runtime capabilities for a matching program."""
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    coverage = getattr(program, "coverage", ()) or ()
    if MECHANIC not in coverage and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = etb_any_player_sac_land_top_library_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "ETB any-player land-sacrifice requires its exact untargeted battlefield ETB trigger program"
        )
    return required


def _seat_order(host: Any) -> tuple[str, ...]:
    raw_order = getattr(host.state, "seat_order", None)
    active = tuple(host.active_seats)
    if raw_order:
        ordered = tuple(seat for seat in raw_order if seat in active)
        if len(ordered) == len(active):
            return ordered
    return active


def apnap_players(host: Any) -> tuple[str, ...]:
    """Return all active players ordered in APNAP turn order (CR 101.4)."""
    seats = _seat_order(host)
    if not seats:
        return ()
    active_player = getattr(host.state, "active_player", None)
    if active_player in seats:
        start = seats.index(active_player)
        return seats[start:] + seats[:start]
    return seats


def _card_effective_types(host: Any, card: Any) -> set[str]:
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        raise ValueError("Effective card characteristics must be a mapping")
    type_line = str(data.get("type_line") or "")
    card_types = host._type_parts(type_line)[0]
    return {str(t).casefold() for t in card_types}


def controlled_matching_permanents(
    host: Any,
    *,
    player: str,
    permanent_type: str = "land",
) -> tuple[Any, ...]:
    """Return all live battlefield non-phased-out permanents of ``permanent_type`` controlled by ``player``."""
    if permanent_type not in _SUPPORTED_PERMANENT_TYPE_SET:
        raise ValueError(f"Unsupported permanent type: {permanent_type!r}")
    matched: list[Any] = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != player:
            continue
        if permanent_type not in _card_effective_types(host, card):
            continue
        matched.append(card)
    matched.sort(key=lambda entry: (entry.ref, entry.object_id))
    return tuple(matched)


def eligible_land_sacrifice_candidates(
    host: Any,
    *,
    player: str,
    permanent_type: str = "land",
) -> tuple[Any, ...]:
    """Return battlefield permanents ``player`` controls that may legally be sacrificed."""
    from ..sacrifice_prohibition_model import sacrifice_is_prohibited

    return tuple(
        card
        for card in controlled_matching_permanents(
            host,
            player=player,
            permanent_type=permanent_type,
        )
        if not sacrifice_is_prohibited(host.state, card)
    )


def _resolve_source_identity(
    *,
    source_card: Any | None = None,
    source_object_id: str | None = None,
    source_logical_object_id: str | None = None,
) -> tuple[str | None, str | None]:
    if source_card is not None:
        oid = source_object_id if source_object_id is not None else getattr(source_card, "object_id", None)
        lid = (
            source_logical_object_id
            if source_logical_object_id is not None
            else getattr(source_card, "logical_object_id", None)
        )
        return oid, lid
    return source_object_id, source_logical_object_id


def _find_live_source(
    host: Any,
    *,
    source_object_id: str | None,
    source_logical_object_id: str | None,
) -> Any | None:
    if not source_object_id or not source_logical_object_id:
        return None
    card = host.state.cards.get(source_object_id)
    if card is None:
        return None
    if (
        card.zone != "battlefield"
        or card.phased_out
        or card.logical_object_id != source_logical_object_id
    ):
        return None
    return card


def _validate_decision_entry(player: str, raw: Any) -> dict[str, Any]:
    from ..errors import GameRuleError

    if not isinstance(raw, Mapping):
        raise GameRuleError(f"Decision for player {player} must be a mapping")
    extra = set(raw) - _ALLOWED_DECISION_KEYS
    if extra:
        raise GameRuleError(f"Unexpected decision keys for player {player}: {sorted(extra)}")
    sacrifice = raw.get("sacrifice", False)
    if type(sacrifice) is not bool:
        raise GameRuleError(f"Sacrifice decision for player {player} must be a boolean")
    selected_ref = raw.get("selected_ref")
    if selected_ref is not None and (type(selected_ref) is not str or not selected_ref):
        raise GameRuleError(f"Selected sacrifice reference for player {player} must be a nonempty string")
    replacements = raw.get("replacement_selections", ())
    if not isinstance(replacements, (list, tuple)):
        raise GameRuleError(f"Replacement selections for player {player} must be a sequence")
    return {
        "sacrifice": sacrifice,
        "selected_ref": selected_ref,
        "replacement_selections": tuple(replacements),
    }


def _validate_resolution_context(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    decisions: Mapping[str, Mapping[str, Any]] | None,
    source_replacement_selections: Sequence[str | None | Mapping[str, Any]],
    stack_item: Any | None,
) -> tuple[EtbAnyPlayerSacLandTopLibrarySpec, tuple[str, ...], Mapping[str, Mapping[str, Any]]]:
    from ..errors import GameRuleError

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("ETB any-player land-sacrifice requires an active controlling player")
    try:
        spec = parse_etb_any_player_sac_land_top_library_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve ETB any-player land-sacrifice")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")
    if not isinstance(source_replacement_selections, (list, tuple)):
        raise GameRuleError("Source replacement selections must be a sequence")

    players = apnap_players(host)
    raw_decisions = decisions if decisions is not None else {}
    if not isinstance(raw_decisions, Mapping):
        raise GameRuleError("ETB any-player land-sacrifice decisions must be a mapping")
    unknown_seats = set(raw_decisions) - set(players)
    if unknown_seats:
        raise GameRuleError(
            f"Decisions supplied for unknown or inactive seats: {sorted(unknown_seats)}"
        )
    return spec, players, raw_decisions


def _plan_player_decisions(
    host: Any,
    *,
    players: tuple[str, ...],
    raw_decisions: Mapping[str, Mapping[str, Any]],
    permanent_type: str,
) -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    from ..errors import GameRuleError

    planned: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    for player in players:
        entry = _validate_decision_entry(player, raw_decisions.get(player, {}))
        eligible = eligible_land_sacrifice_candidates(
            host,
            player=player,
            permanent_type=permanent_type,
        )
        by_ref = {card.ref: card for card in eligible}
        if entry["sacrifice"]:
            if not eligible:
                raise GameRuleError(
                    f"Player {player} controls no eligible {permanent_type} to sacrifice"
                )
            selected_ref = entry["selected_ref"]
            if selected_ref is None or selected_ref not in by_ref:
                raise GameRuleError(
                    f"Player {player} must select an eligible {permanent_type} to sacrifice"
                )
        elif entry["selected_ref"] is not None:
            raise GameRuleError(
                f"Player {player} cannot supply selected_ref when declining to sacrifice"
            )
        planned.append((player, entry, by_ref))
    return planned


def _apply_planned_sacrifices(
    host: Any,
    planned: list[tuple[str, dict[str, Any], dict[str, Any]]],
    *,
    reason: str,
) -> tuple[list[AnyPlayerSacLandOutcome], list[str]]:
    from ..semantic_runtime.zone_move_intent import MoveObjectsSimultaneouslyIntent
    from ..zone_trigger_events import ZoneTransitionKind
    from .counted_sacrifice_tokens import committed_sacrifice_count

    outcomes: list[AnyPlayerSacLandOutcome] = []
    sacrificing_players: list[str] = []
    for player, entry, by_ref in planned:
        if not entry["sacrifice"]:
            outcomes.append(
                AnyPlayerSacLandOutcome(
                    player=player,
                    chose_sacrifice=False,
                    sacrificed=False,
                    sacrificed_ref=None,
                    sacrificed_object_id=None,
                    sacrificed_logical_object_id=None,
                    redirected_by_replacement=False,
                    no_eligible_permanent=not by_ref,
                )
            )
            continue

        chosen = by_ref[entry["selected_ref"]]
        chosen_oid, chosen_lid, chosen_ref = chosen.object_id, chosen.logical_object_id, chosen.ref
        host.move_objects_simultaneously_intent(
            MoveObjectsSimultaneouslyIntent(
                actor=player,
                object_refs=(chosen_ref,),
                expected_zones=("battlefield",),
                destination="graveyard",
                reason=reason,
                transition_kind=ZoneTransitionKind.SACRIFICE,
                controlled_only=True,
                replacement_selections=entry["replacement_selections"],
            )
        )
        committed = committed_sacrifice_count(host, ((chosen_oid, chosen_lid),)) == 1
        after_card = host.state.cards.get(chosen_oid)
        redirected = committed and (after_card is None or after_card.zone != "graveyard")
        if committed:
            sacrificing_players.append(player)
        outcomes.append(
            AnyPlayerSacLandOutcome(
                player=player,
                chose_sacrifice=True,
                sacrificed=committed,
                sacrificed_ref=chosen_ref if committed else None,
                sacrificed_object_id=chosen_oid if committed else None,
                sacrificed_logical_object_id=chosen_lid if committed else None,
                redirected_by_replacement=redirected,
                no_eligible_permanent=False,
            )
        )
    return outcomes, sacrificing_players


def _move_source_to_library_top(
    host: Any,
    *,
    source_object_id: str | None,
    source_logical_object_id: str | None,
    source_replacement_selections: Sequence[str | None | Mapping[str, Any]],
    reason: str,
) -> tuple[bool, bool, bool, str | None, str | None]:
    from ..zone_transitions import ZoneTransitionOwner

    live_source = _find_live_source(
        host,
        source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id,
    )
    if live_source is None:
        return False, False, True, None, None
    prior_oid, prior_lid = live_source.object_id, live_source.logical_object_id
    ZoneTransitionOwner(host).move_cards_simultaneously(
        ((prior_oid, "library"),),
        reason=reason,
        library_positions={prior_oid: "top"},
        replacement_selections=tuple(source_replacement_selections),
    )
    after_src = host.state.cards.get(prior_oid)
    moved = (
        after_src is None
        or after_src.zone != "battlefield"
        or after_src.logical_object_id != prior_lid
    )
    redirected = moved and (after_src is None or after_src.zone != "library")
    return moved, redirected, False, live_source.owner, live_source.ref


def resolve_etb_any_player_sac_land_top_library(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    decisions: Mapping[str, Mapping[str, Any]] | None = None,
    source_card: Any | None = None,
    source_object_id: str | None = None,
    source_logical_object_id: str | None = None,
    source_replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
    reason: str = OPERATION,
    stack_item: Any | None = None,
) -> EtbAnyPlayerSacLandTopLibraryResult:
    """Resolve one ETB 'any player may sacrifice a land; if a player does, put source on top of owner's library'.

    Pre-validates all decisions before mutation (CR 101.4, 400.7, 608.2c, 614.6, 701.17a),
    processes active seats in APNAP turn order, treats replaced sacrifices as committed,
    and moves the matching source incarnation to top of owner's library at most once.
    """
    spec, players, raw_decisions = _validate_resolution_context(
        host,
        effect,
        actor=actor,
        decisions=decisions,
        source_replacement_selections=source_replacement_selections,
        stack_item=stack_item,
    )
    src_oid, src_lid = _resolve_source_identity(
        source_card=source_card,
        source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id,
    )
    planned = _plan_player_decisions(
        host,
        players=players,
        raw_decisions=raw_decisions,
        permanent_type=spec.permanent_type,
    )
    outcomes, sacrificing_players = _apply_planned_sacrifices(host, planned, reason=reason)

    any_sacrificed = bool(sacrificing_players)
    if any_sacrificed:
        moved, redirected, already_left, source_owner, source_ref_out = _move_source_to_library_top(
            host,
            source_object_id=src_oid,
            source_logical_object_id=src_lid,
            source_replacement_selections=source_replacement_selections,
            reason=reason,
        )
    else:
        moved, redirected, already_left, source_owner, source_ref_out = False, False, False, None, None

    return EtbAnyPlayerSacLandTopLibraryResult(
        controller=actor,
        apnap_order=players,
        outcomes=tuple(outcomes),
        any_sacrificed=any_sacrificed,
        sacrificing_players=tuple(sacrificing_players),
        source_moved_to_top=moved,
        source_redirected_by_replacement=redirected,
        source_already_left=already_left,
        source_owner=source_owner,
        source_ref=source_ref_out,
    )


def _query_eligible_sacrifice_refs(
    query: Any,
    *,
    player: str,
    permanent_type: str,
) -> tuple[tuple[str, str], ...]:
    rows = query.objects(zones=("battlefield",), controller=player)
    eligible: list[tuple[str, str]] = []
    for row in rows:
        if getattr(row, "phased_out", False):
            continue
        row_types = {str(t).casefold() for t in row.types}
        if permanent_type not in row_types:
            continue
        if not getattr(row, "sacrifice_prohibited", False):
            eligible.append((row.ref, row.logical_object_id))
    return tuple(sorted(eligible))


_SINGLE_CONTINUATION_KEYS = frozenset({
    "op",
    FIELD,
    SPEC_FIELD,
    "_choice_actor",
    "_affected_player",
    "_stack_label",
    "_sacrifice_candidates",
    "_source_object_id",
    "_source_logical_object_id",
})
_APNAP_CONTINUATION_KEYS = _SINGLE_CONTINUATION_KEYS | frozenset({
    "_controller",
    "_player_queue",
    "_decisions_acc",
    "player",
})
_INTERNAL_PREPARE_KEYS = frozenset({
    "_choice_actor",
    "_affected_player",
    "_stack_label",
    "_sacrifice_candidates",
    "_source_object_id",
    "_source_logical_object_id",
    "_controller",
    "_player_queue",
    "_decisions_acc",
    "player",
})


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


def _context_source_ids(effect: Mapping[str, Any], context: Any) -> tuple[str | None, str | None]:
    source = getattr(context, "source", None)
    source_oid = (
        effect.get("_source_object_id")
        or getattr(context, "source_object_id", None)
        or (getattr(source, "object_id", None) if source is not None else None)
    )
    source_lid = (
        effect.get("_source_logical_object_id")
        or getattr(context, "source_logical_object_id", None)
        or (getattr(source, "logical_object_id", None) if source is not None else None)
    )
    return source_oid, source_lid


def _prepare_single_player_choice(
    base_effect: Mapping[str, Any],
    context: Any,
    spec: EtbAnyPlayerSacLandTopLibrarySpec,
    affected_player: str,
    *,
    source_oid: str | None,
    source_lid: str | None,
    extra_continuation: Mapping[str, Any] | None = None,
) -> Any:
    from ..semantic_choices.model import (
        ObjectChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    if affected_player not in context.query.active_seats:
        raise SemanticChoiceError("ETB any-player land-sacrifice player is no longer active")

    eligible = _query_eligible_sacrifice_refs(
        context.query,
        player=affected_player,
        permanent_type=spec.permanent_type,
    )
    continuation_dict: dict[str, Any] = {
        **dict(base_effect),
        "_choice_actor": affected_player,
        "_affected_player": affected_player,
        "_stack_label": context.stack_label,
        "_sacrifice_candidates": eligible,
        "_source_object_id": source_oid,
        "_source_logical_object_id": source_lid,
    }
    if extra_continuation:
        continuation_dict.update(extra_continuation)
    continuation_effect = FrozenMap(continuation_dict)
    if not eligible:
        return automatic_preparation(
            continuation_effect=continuation_effect,
            reason=f"no eligible {spec.permanent_type} to sacrifice",
        )
    return requested_preparation(
        prompt=(
            f"You may sacrifice a {spec.permanent_type} you control to put the entering permanent on top of its owner's library."
        ),
        choice=ObjectChoice(
            field_name="objects",
            legal_refs=tuple(ref for ref, _ in eligible),
            zones=("battlefield",),
            minimum=0,
            maximum=1,
            optional=True,
            controller_relation="actor",
            owner_relation="any",
        ),
        public_context=FrozenMap({
            "stack": context.stack_ref,
            "operation": base_effect["op"],
            "affected_player": affected_player,
            "permanent_type": spec.permanent_type,
        }),
        continuation_effect=continuation_effect,
    )


def _commit_apnap_decisions_intent(
    *,
    base_effect: Mapping[str, Any],
    controller: str,
    decisions_acc: Mapping[str, Mapping[str, Any]],
    active_seats: Sequence[str] | frozenset[str] | set[str],
    source_oid: str | None,
    source_lid: str | None,
    reason: str,
) -> Any:
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    active_set = set(active_seats)
    final_decisions = {
        seat: dict(entry)
        for seat, entry in decisions_acc.items()
        if seat in active_set
    }
    return DomainEffectIntent(
        actor=controller,
        operation=OPERATION,
        effect={
            "op": OPERATION,
            FIELD: VERSION,
            SPEC_FIELD: thaw_value(base_effect[SPEC_FIELD]),
            "decisions": final_decisions,
            "source_object_id": source_oid,
            "source_logical_object_id": source_lid,
        },
        reason=reason,
    )


def prepare_etb_any_player_sac_land_top_library(effect: Mapping[str, Any], context: Any) -> Any:
    """Offer the optional land-sacrifice choice to each active player in APNAP order.

    Backward compatible when ``_affected_player`` (or ``context.affected_player``)
    is explicitly supplied without ``_player_queue``.
    """
    from ..semantic_choices.model import SemanticChoiceError, automatic_preparation

    base_effect = {
        key: value
        for key, value in effect.items()
        if key not in _INTERNAL_PREPARE_KEYS
    }
    try:
        spec = parse_etb_any_player_sac_land_top_library_effect(base_effect)
        expected_ctrl = (
            effect.get("_controller")
            or getattr(context, "stack_controller", None)
            or getattr(context, "actor", None)
        )
        if spec.controller != "$controller" and (not expected_ctrl or spec.controller != expected_ctrl):
            raise ValueError("ETB any-player land-sacrifice controller does not match expected controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc

    source_oid, source_lid = _context_source_ids(effect, context)
    explicit_affected = effect.get("_affected_player") or getattr(context, "affected_player", None)
    if "_player_queue" not in effect and explicit_affected is not None:
        if type(explicit_affected) is not str or not explicit_affected:
            raise SemanticChoiceError("ETB any-player land-sacrifice requires an authoritative player")
        return _prepare_single_player_choice(
            base_effect,
            context,
            spec,
            explicit_affected,
            source_oid=source_oid,
            source_lid=source_lid,
        )

    active_seats = tuple(context.query.active_seats)
    if "_player_queue" not in effect:
        controller = getattr(context, "stack_controller", None) or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("ETB any-player land-sacrifice requires an active controlling player")
        queue = _query_apnap_players(context.query)
        decisions_acc: dict[str, dict[str, Any]] = {}
    else:
        controller = effect.get("_controller") or getattr(context, "stack_controller", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("ETB any-player land-sacrifice continuation is missing controller")
        raw_queue = thaw_value(effect["_player_queue"])
        if not isinstance(raw_queue, (list, tuple)) or any(
            type(seat) is not str or not seat for seat in raw_queue
        ):
            raise SemanticChoiceError("ETB any-player land-sacrifice player queue is malformed")
        queue = tuple(raw_queue)
        raw_acc = thaw_value(effect.get("_decisions_acc") or {})
        if not isinstance(raw_acc, Mapping):
            raise SemanticChoiceError("ETB any-player land-sacrifice decisions accumulator is malformed")
        decisions_acc = {str(seat): dict(val) for seat, val in raw_acc.items()}

    while queue:
        current = queue[0]
        remaining = queue[1:]
        if current not in active_seats:
            queue = remaining
            continue
        eligible = _query_eligible_sacrifice_refs(
            context.query,
            player=current,
            permanent_type=spec.permanent_type,
        )
        if not eligible:
            decisions_acc[current] = {"sacrifice": False, "selected_ref": None}
            queue = remaining
            continue
        context_actor = getattr(context, "actor", None)
        if context_actor != current:
            next_effect = FrozenMap({
                **base_effect,
                "player": current,
                "_controller": controller,
                "_player_queue": (current, *remaining),
                "_decisions_acc": decisions_acc,
                "_source_object_id": source_oid,
                "_source_logical_object_id": source_lid,
            })
            return automatic_preparation(
                continuation_effect=FrozenMap(base_effect),
                reason=f"dispatching land-sacrifice choice to {current} in APNAP order",
                prepend_effects=(next_effect,),
            )
        return _prepare_single_player_choice(
            base_effect,
            context,
            spec,
            current,
            source_oid=source_oid,
            source_lid=source_lid,
            extra_continuation={
                "_controller": controller,
                "_player_queue": remaining,
                "_decisions_acc": decisions_acc,
                "player": current,
            },
        )

    has_sacrifice = any(
        entry.get("sacrifice")
        for seat, entry in decisions_acc.items()
        if seat in active_seats
    )
    if has_sacrifice:
        return automatic_preparation(
            continuation_effect=FrozenMap(base_effect),
            reason="committing ETB any-player land-sacrifice decisions in APNAP order",
            intent=_commit_apnap_decisions_intent(
                base_effect=base_effect,
                controller=controller,
                decisions_acc=decisions_acc,
                active_seats=active_seats,
                source_oid=source_oid,
                source_lid=source_lid,
                reason=getattr(context, "stack_label", OPERATION),
            ),
        )
    return automatic_preparation(
        continuation_effect=FrozenMap(base_effect),
        reason=f"no eligible {spec.permanent_type} to sacrifice for remaining players",
    )


def complete_etb_any_player_sac_land_top_library(
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate one player's sealed choice and advance APNAP queue or emit intent."""
    from ..semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    apnap_mode = "_player_queue" in effect
    expected_keys = _APNAP_CONTINUATION_KEYS if apnap_mode else _SINGLE_CONTINUATION_KEYS
    if set(effect) != expected_keys:
        raise SemanticChoiceError("ETB any-player land-sacrifice continuation is malformed")
    affected_player = effect["_affected_player"]
    if type(affected_player) is not str or not affected_player or effect["_choice_actor"] != affected_player:
        raise SemanticChoiceError("Only the affected player may complete this choice")
    if "actor" in response and response["actor"] != affected_player:
        raise SemanticChoiceError("Only the affected player may respond to this choice")
    if affected_player not in query.active_seats:
        raise SemanticChoiceError("ETB any-player land-sacrifice player is no longer active")

    base_effect = {"op": effect["op"], FIELD: effect[FIELD], SPEC_FIELD: effect[SPEC_FIELD]}
    spec = parse_etb_any_player_sac_land_top_library_effect(base_effect)
    frame = getattr(continuation, "semantic_frame", None)
    expected_ctrl = effect.get("_controller") or getattr(frame, "controller", None)
    if apnap_mode and spec.controller != "$controller" and (not expected_ctrl or spec.controller != expected_ctrl):
        raise SemanticChoiceError("ETB any-player land-sacrifice controller does not match expected controller")
    current = _query_eligible_sacrifice_refs(
        query,
        player=affected_player,
        permanent_type=spec.permanent_type,
    )
    if thaw_value(effect["_sacrifice_candidates"]) != thaw_value(current):
        raise SemanticChoiceError("ETB any-player land-sacrifice candidates changed")

    selected = response.get("objects", ())
    legal = {ref for ref, _ in current}
    if (
        not isinstance(selected, (list, tuple))
        or len(selected) > 1
        or any(type(ref) is not str or ref not in legal for ref in selected)
    ):
        raise SemanticChoiceError("ETB any-player land-sacrifice selection is outside its sealed bounds")

    if not apnap_mode:
        if not selected:
            return SemanticChoiceCompletion()
        domain_effect = {
            "op": OPERATION,
            FIELD: VERSION,
            SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
            "decisions": {
                affected_player: {
                    "sacrifice": True,
                    "selected_ref": selected[0],
                }
            },
            "source_object_id": effect["_source_object_id"],
            "source_logical_object_id": effect["_source_logical_object_id"],
        }
        return intent_completion(
            intent=DomainEffectIntent(
                actor=affected_player,
                operation=OPERATION,
                effect=domain_effect,
                reason=effect["_stack_label"],
            ),
        )

    controller = effect["_controller"]
    if type(controller) is not str or not controller:
        raise SemanticChoiceError("ETB any-player land-sacrifice continuation is missing controller")
    raw_acc = thaw_value(effect["_decisions_acc"])
    if not isinstance(raw_acc, Mapping):
        raise SemanticChoiceError("ETB any-player land-sacrifice decisions accumulator is malformed")
    decisions_acc = {str(seat): dict(val) for seat, val in raw_acc.items()}
    decisions_acc[affected_player] = {
        "sacrifice": bool(selected),
        "selected_ref": selected[0] if selected else None,
    }
    raw_queue = thaw_value(effect["_player_queue"])
    if not isinstance(raw_queue, (list, tuple)) or any(
        type(seat) is not str or not seat for seat in raw_queue
    ):
        raise SemanticChoiceError("ETB any-player land-sacrifice player queue is malformed")
    remaining = tuple(raw_queue)
    active_seats = tuple(query.active_seats)
    while remaining:
        next_seat = remaining[0]
        rest = remaining[1:]
        if next_seat not in active_seats:
            remaining = rest
            continue
        next_eligible = _query_eligible_sacrifice_refs(
            query,
            player=next_seat,
            permanent_type=spec.permanent_type,
        )
        if not next_eligible:
            decisions_acc[next_seat] = {"sacrifice": False, "selected_ref": None}
            remaining = rest
            continue
        next_effect = FrozenMap({
            "op": OPERATION,
            FIELD: VERSION,
            SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
            "player": next_seat,
            "_controller": controller,
            "_player_queue": (next_seat, *rest),
            "_decisions_acc": decisions_acc,
            "_source_object_id": effect["_source_object_id"],
            "_source_logical_object_id": effect["_source_logical_object_id"],
        })
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))

    has_sacrifice = any(
        entry.get("sacrifice")
        for seat, entry in decisions_acc.items()
        if seat in active_seats
    )
    if not has_sacrifice:
        return SemanticChoiceCompletion()
    return intent_completion(
        intent=_commit_apnap_decisions_intent(
            base_effect=base_effect,
            controller=controller,
            decisions_acc=decisions_acc,
            active_seats=active_seats,
            source_oid=effect["_source_object_id"],
            source_lid=effect["_source_logical_object_id"],
            reason=effect["_stack_label"],
        ),
    )


__all__ = [
    "ACTIVE_ZONE",
    "AnyPlayerSacLandOutcome",
    "DEPENDENCIES",
    "EVENT",
    "EtbAnyPlayerSacLandTopLibraryResult",
    "EtbAnyPlayerSacLandTopLibrarySpec",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "SUPPORTED_PERMANENT_TYPES",
    "TEMPLATE",
    "VARIANT",
    "VERSION",
    "apnap_players",
    "complete_etb_any_player_sac_land_top_library",
    "controlled_matching_permanents",
    "eligible_land_sacrifice_candidates",
    "etb_any_player_sac_land_top_library_effect",
    "etb_any_player_sac_land_top_library_node_capabilities",
    "etb_any_player_sac_land_top_library_runtime_dependencies",
    "parse_etb_any_player_sac_land_top_library_effect",
    "prepare_etb_any_player_sac_land_top_library",
    "resolve_etb_any_player_sac_land_top_library",
]
