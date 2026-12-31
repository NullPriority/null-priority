"""Neutral runtime and capability owner for two-step untargeted dual-opponent spells.

CR 101.4, 115.1, 119.3, 121.1, 400.3, 608.2c, 608.2d, 701.17a, 701.21b, 704.3:
Supports spells consisting of two sequential paragraphs that each begin with an
untargeted "Choose an opponent." choice. Neither opponent (nor any card chosen
during resolution) is a target, so hexproof and shroud do not prevent choosing
an opponent. The same opponent or two different opponents may be chosen across
the two steps. State-based actions are never checked between the two steps.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..fixed_token_production import (
    FIXED_DISTRIBUTED_TOKEN_CAPABILITY_ID,
    FIXED_DISTRIBUTED_TOKEN_MECHANIC_ID,
)
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects
from .influence import opponents_for
from .rdup_5_common import is_closed_native_program
from .spell_closure_common import is_unconditional_direct_spell_program


FIELD = "dual_opponent_paired_step"
VERSION = 1
OPERATION = "resolve_dual_opponent_step"
CAPABILITY = "choice.controller.dual_opponent_paired_effect"
MECHANIC = "dual-opponent-paired-resolution"
TEMPLATE = "dual-opponent-paired-resolution-v1"

KIND_MUTUAL_DRAW = "mutual_draw"
KIND_MUTUAL_UNTAP_NONLANDS = "mutual_untap_nonlands"
KIND_MUTUAL_CREATE_TOKENS = "mutual_create_tokens"
KIND_MUTUAL_LIFE_PER_CREATURE = "mutual_life_per_creature"
KIND_MUTUAL_SACRIFICE_CREATURE_DRAW = "mutual_sacrifice_creature_draw"
KIND_SEQUENTIAL_GRAVEYARD_RETURN = "sequential_graveyard_creature_return"

SUPPORTED_PAIRINGS: frozenset[tuple[str, str]] = frozenset(
    {
        (KIND_MUTUAL_DRAW, KIND_MUTUAL_UNTAP_NONLANDS),
        (KIND_MUTUAL_CREATE_TOKENS, KIND_MUTUAL_LIFE_PER_CREATURE),
        (KIND_MUTUAL_SACRIFICE_CREATURE_DRAW, KIND_SEQUENTIAL_GRAVEYARD_RETURN),
    }
)

_STEP_FIELDS = frozenset({"op", "player", FIELD, "step_index", "kind", "params"})
_LOCAL_CHOICE_FIELDS = frozenset({"_legal_values", "_stack_label", "_choice_actor"})
_CHOICE_RESPONSE_FIELDS = frozenset({"choice", "choice_schema", "action", "action_id"})
_ORDINARY_TOKEN_ALLOWED_CHARS = frozenset(
    {"type_line", "colors", "power", "toughness", "keywords", "literal_token_name_version"}
)

_BASE_CAPABILITIES = (CAPABILITY,)


@dataclass(frozen=True, slots=True)
class DualOpponentStepOutcome:
    """Committed outcome of one untargeted choose-opponent resolution step."""

    step_index: int
    kind: str
    actor: str
    opponent: str | None
    draws: dict[str, int]
    untapped_refs: tuple[str, ...]
    skipped_land_refs: tuple[str, ...]
    created_token_refs: tuple[str, ...]
    creature_counts: dict[str, int]
    life_gained: dict[str, int]
    sacrificed_refs: dict[str, str | None]
    returned_refs: tuple[tuple[str, str | None], ...]


@dataclass(frozen=True, slots=True)
class DualOpponentResolutionResult:
    """Committed outcomes across both sequential steps with no SBAs between them."""

    first: DualOpponentStepOutcome
    second: DualOpponentStepOutcome

    @property
    def opponents(self) -> tuple[str | None, str | None]:
        return (self.first.opponent, self.second.opponent)


def uses_dual_opponent_offering(effect: Any) -> bool:
    """Return True when ``effect`` carries this owner's step discriminator."""
    return isinstance(effect, Mapping) and FIELD in effect


def dual_opponent_step_effect(
    step_index: int,
    kind: str,
    params: Mapping[str, Any] | None = None,
    *,
    player: str = "$controller",
) -> dict[str, Any]:
    """Construct and validate one closed step effect dict."""
    effect = {
        "op": "choose_option",
        "player": player,
        FIELD: VERSION,
        "step_index": step_index,
        "kind": kind,
        "params": dict(params or {}),
    }
    validate_dual_opponent_step(effect, actor=player)
    return effect


def _validate_positive_int(value: Any, *, label: str) -> int:
    if type(value) is not int or value < 1:
        raise ValueError(f"{label} must be a positive integer")
    return value


def _validate_token_definition(raw_token: Any) -> tuple[dict[str, Any], tuple[str, ...]]:
    from .token_creation_capability_shapes import _fixed_token_effect_closure

    token = thaw_value(raw_token)
    if not isinstance(token, dict):
        raise ValueError("Mutual token creation requires a token definition mapping")
    if token.get("controller") != "$controller":
        raise ValueError("Mutual token definition must bind controller to $controller")
    closure = _fixed_token_effect_closure(token)
    if closure is None:
        raise ValueError("Mutual token definition is outside the closed fixed-token shape")
    quantity = token.get("quantity")
    _validate_positive_int(quantity, label="Token quantity")
    characteristics = token.get("characteristics")
    if (
        not isinstance(characteristics, Mapping)
        or not set(characteristics) <= _ORDINARY_TOKEN_ALLOWED_CHARS
        or "tapped" in token
        or not str(characteristics.get("type_line") or "").startswith("Token Creature — ")
    ):
        raise ValueError("Mutual token creation requires an ordinary untapped creature token")
    owned, _ = closure
    return token, tuple(owned)


def validate_dual_opponent_step(
    effect: Any,
    *,
    actor: str = "$controller",
) -> tuple[int, str, dict[str, Any], tuple[str, ...]]:
    """Validate one closed step effect and return ``(step_index, kind, params, capabilities)``."""
    if not isinstance(effect, Mapping):
        raise ValueError("Dual-opponent step effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _STEP_FIELDS
        or raw.get("op") != "choose_option"
        or raw.get("player") != actor
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Dual-opponent step effect has an invalid shape or version")
    step_index = raw["step_index"]
    if type(step_index) is not int or step_index not in (1, 2):
        raise ValueError("Dual-opponent step_index must be 1 or 2")
    kind = raw["kind"]
    params = raw["params"]
    if type(kind) is not str or not isinstance(params, dict):
        raise ValueError("Dual-opponent step requires a string kind and mapping params")

    if kind == KIND_MUTUAL_DRAW:
        if set(params) != {"count"}:
            raise ValueError("Mutual draw requires exactly a positive count")
        _validate_positive_int(params["count"], label="Draw count")
        return step_index, kind, params, (*_BASE_CAPABILITIES, "zone.draw.library_to_hand")

    if kind == KIND_MUTUAL_UNTAP_NONLANDS:
        if params:
            raise ValueError("Mutual nonland untap takes no parameters")
        return step_index, kind, params, (*_BASE_CAPABILITIES, "permanent.untap.effect")

    if kind == KIND_MUTUAL_CREATE_TOKENS:
        if set(params) != {"token"}:
            raise ValueError("Mutual token creation requires exactly a token definition")
        token, owned = _validate_token_definition(params["token"])
        return (
            step_index,
            kind,
            {"token": token},
            (*_BASE_CAPABILITIES, *owned, FIXED_DISTRIBUTED_TOKEN_CAPABILITY_ID),
        )

    if kind == KIND_MUTUAL_LIFE_PER_CREATURE:
        if set(params) != {"life_per_creature"}:
            raise ValueError("Mutual life per creature requires exactly life_per_creature")
        _validate_positive_int(params["life_per_creature"], label="Life per creature")
        return step_index, kind, params, (*_BASE_CAPABILITIES, "life.change.effect")

    if kind == KIND_MUTUAL_SACRIFICE_CREATURE_DRAW:
        if set(params) != {"draw_count"}:
            raise ValueError("Mutual sacrifice-draw requires exactly draw_count")
        _validate_positive_int(params["draw_count"], label="Conditional draw count")
        return (
            step_index,
            kind,
            params,
            (
                *_BASE_CAPABILITIES,
                "choice.affected_player.fixed_sacrifice",
                "zone.draw.library_to_hand",
            ),
        )

    if kind == KIND_SEQUENTIAL_GRAVEYARD_RETURN:
        if params:
            raise ValueError("Sequential graveyard creature return takes no parameters")
        return (
            step_index,
            kind,
            params,
            (*_BASE_CAPABILITIES, "zone.reanimate.fixed_target"),
        )

    raise ValueError(f"Unsupported dual-opponent step kind: {kind!r}")


def dual_opponent_node_capabilities(
    effects: Any,
    target_schema: Any,
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return sorted required capabilities when ``effects`` is a valid paired untargeted spell."""
    if (
        target_schema is not None
        or cost_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 2
    ):
        return ()
    try:
        idx1, kind1, _, caps1 = validate_dual_opponent_step(effects[0], actor="$controller")
        idx2, kind2, _, caps2 = validate_dual_opponent_step(effects[1], actor="$controller")
    except (AttributeError, KeyError, TypeError, ValueError):
        return ()
    if (idx1, idx2) != (1, 2) or (kind1, kind2) not in SUPPORTED_PAIRINGS:
        return ()
    return tuple(sorted({*caps1, *caps2}))


def dual_opponent_program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return runtime capabilities for a program using dual-opponent steps."""
    marked = tuple(
        effect
        for effect in nested_effects((program.effects, program.handlers))
        if uses_dual_opponent_offering(effect)
    )
    if not marked:
        return ()
    if (
        tuple(program.effects) != marked
        or not is_unconditional_direct_spell_program(program, check_cost_schema=False)
    ):
        raise ValueError("Dual-opponent steps require their complete untargeted spell")
    required = dual_opponent_node_capabilities(
        program.effects,
        program.target_schema,
        program.cost_schema,
    )
    if not required:
        raise ValueError("Dual-opponent spell requires a supported ordered pair of steps")
    return required


def is_closed_dual_opponent_program(program: Any) -> bool:
    """Return True when ``program`` is completely closed by this mechanic owner."""
    return is_closed_native_program(dual_opponent_program_dependencies, program)


def legal_opponents_for(host: Any, actor: str) -> tuple[str, ...]:
    """Return active non-teammate opponents without applying targeting restrictions (hexproof/shroud)."""
    active = tuple(host.active_seats)
    groups = tuple(getattr(host, "team_groups", ()) or ())
    return opponents_for(active, actor, groups)


def _validate_actor_and_opponent(
    host: Any,
    actor: str,
    opponent: str | None,
    *,
    stack_item: Any | None = None,
) -> tuple[str, ...]:
    from ..errors import GameRuleError

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Dual-opponent resolution requires an active acting player")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving spell")
    try:
        legal = legal_opponents_for(host, actor)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if not legal:
        if opponent is not None:
            raise GameRuleError("No legal opponents remain to choose")
        return ()
    if type(opponent) is not str or opponent not in legal:
        raise GameRuleError("Chosen opponent must be a current legal opponent")
    return legal


def _card_effective_types(host: Any, card: Any) -> set[str]:
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        raise ValueError("Effective card characteristics must be a mapping")
    type_line = str(data.get("type_line") or "")
    card_types = host._type_parts(type_line)[0]
    return {str(t).casefold() for t in card_types}


def _apnap_subset(host: Any, seats: Sequence[str]) -> tuple[str, ...]:
    wanted = set(seats)
    return tuple(seat for seat in host.apnap_order() if seat in wanted)


def _empty_outcome(
    step_index: int,
    kind: str,
    actor: str,
    opponent: str | None,
) -> dict[str, Any]:
    return {
        "step_index": step_index,
        "kind": kind,
        "actor": actor,
        "opponent": opponent,
        "draws": {},
        "untapped_refs": (),
        "skipped_land_refs": (),
        "created_token_refs": (),
        "creature_counts": {},
        "life_gained": {},
        "sacrificed_refs": {},
        "returned_refs": (),
    }


def _resolve_mutual_draw(
    host: Any,
    *,
    actor: str,
    opponent: str | None,
    count: int,
    reason: str,
) -> dict[str, int]:
    order = (actor, opponent) if opponent is not None else (actor,)
    draws: dict[str, int] = {}
    for seat in order:
        drawn = host.draw(seat, count, reason=reason)
        draws[seat] = len(drawn)
    return draws


def _resolve_mutual_untap_nonlands(
    host: Any,
    *,
    actor: str,
    opponent: str | None,
    reason: str,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    from ..public_tap_state_sets import commit_public_tap_state_snapshot, snapshot_public_tap_state

    seats = {actor} if opponent is None else {actor, opponent}
    nonlands: list[Any] = []
    skipped_lands: list[str] = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller not in seats:
            continue
        card_types = _card_effective_types(host, card)
        if "land" in card_types:
            skipped_lands.append(card.ref)
            continue
        nonlands.append(card)
    nonlands.sort(key=lambda entry: (entry.ref, entry.object_id))
    skipped_lands.sort()
    untapped_refs = tuple(card.ref for card in nonlands if card.tapped)
    snapshot = snapshot_public_tap_state(tuple(nonlands))
    commit_public_tap_state_snapshot(host, snapshot, actor=actor, tapped=False, reason=reason)
    host._log(
        actor,
        "effect.permanent.tap_state_set",
        f"Untapped {len(untapped_refs)} nonland permanent(s) for dual-opponent choice.",
        {
            "opponent": opponent,
            "untapped_refs": list(untapped_refs),
            "skipped_land_refs": skipped_lands,
            "reason": reason,
        },
        importance=2,
        changed_objects=tuple(card.object_id for card in nonlands if card.ref in untapped_refs),
        changed_players=tuple(sorted(seats)),
    )
    return untapped_refs, tuple(skipped_lands)


def _resolve_mutual_create_tokens(
    host: Any,
    *,
    actor: str,
    opponent: str | None,
    token: Mapping[str, Any],
    stack_ref: str,
    reason: str,
    replacement_selections: Sequence[str | None | Mapping[str, Any]],
) -> tuple[str, ...]:
    from ..token_creation import create_distributed_tokens

    seats = (actor,) if opponent is None else (actor, opponent)
    creators = _apnap_subset(host, seats)
    created = create_distributed_tokens(
        host,
        creators,
        token=thaw_value(token),
        stack_ref=stack_ref,
        reason=reason,
        replacement_selections=replacement_selections,
    )
    return tuple(created)


def _resolve_mutual_life_per_creature(
    host: Any,
    *,
    actor: str,
    opponent: str | None,
    life_per_creature: int,
    stack_ref: str,
    reason: str,
    replacement_selections: Sequence[str | None | Mapping[str, Any]],
) -> tuple[dict[str, int], dict[str, int]]:
    from ..life_change import (
        LifeChangeRequest,
        commit_life_change_batch,
        prepare_life_change_batch,
    )
    from ..semantic_runtime.life_prohibitions import collect_life_gain_permissions
    from ..semantic_runtime.life_replacements import collect_life_change_replacement_effects

    seats = (actor,) if opponent is None else (actor, opponent)
    counts: dict[str, int] = dict.fromkeys(seats, 0)
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller not in counts:
            continue
        if "creature" in _card_effective_types(host, card):
            counts[card.controller] += 1

    requests = tuple(
        LifeChangeRequest(
            event_id=f"life.dual_opponent:{stack_ref}:{seat}",
            player=seat,
            amount=life_per_creature * counts[seat],
            source=stack_ref,
            source_controller=actor,
            cause="effect",
        )
        for seat in _apnap_subset(host, seats)
        if counts[seat] > 0
    )
    gain_permissions = collect_life_gain_permissions(host)
    replacements = collect_life_change_replacement_effects(host)
    prepared = prepare_life_change_batch(
        host,
        requests,
        effects=replacements,
        selections=replacement_selections,
        require_all_selections=False,
        batch_id=f"replacement:life.dual_opponent:{stack_ref}:{host.state.revision}",
        gain_permissions=gain_permissions,
    )
    committed = commit_life_change_batch(host, prepared)
    gained = dict.fromkeys(seats, 0)
    for record in committed.records:
        if record.direction == "gain" and record.player in gained:
            gained[record.player] += record.amount
    host._log(
        actor,
        "effect.life.dual_opponent_per_creature",
        "Resolved creature-counted life gain for dual-opponent choice.",
        {
            "opponent": opponent,
            "creature_counts": counts,
            "life_gained": gained,
            "reason": reason,
        },
        importance=2,
        changed_players=tuple(sorted(seats)),
    )
    return counts, gained


def _eligible_sacrifice_creatures(host: Any, seat: str) -> tuple[Any, ...]:
    from ..zone_transition_model import sacrifice_transition_is_prohibited
    from ..zone_trigger_events import ZoneTransitionKind

    eligible: list[Any] = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != seat:
            continue
        if "creature" not in _card_effective_types(host, card):
            continue
        if sacrifice_transition_is_prohibited(host.state, card, ZoneTransitionKind.SACRIFICE):
            continue
        eligible.append(card)
    eligible.sort(key=lambda entry: (entry.ref, entry.object_id))
    return tuple(eligible)


def _resolve_mutual_sacrifice_draw(
    host: Any,
    *,
    actor: str,
    opponent: str | None,
    draw_count: int,
    sacrifice_choices: Mapping[str, str | None] | None,
    reason: str,
    replacement_selections: Sequence[str | None | Mapping[str, Any]],
) -> tuple[dict[str, str | None], dict[str, int]]:
    from ..errors import GameRuleError
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    seats = _apnap_subset(host, (actor,) if opponent is None else (actor, opponent))
    choices = dict(sacrifice_choices or {})
    if set(choices) - set(seats):
        raise GameRuleError("Sacrifice choices include a non-participating seat")

    # Atomic preflight: validate every participating player's choice before any mutation.
    selected_cards: list[tuple[str, Any]] = []
    sacrificed_refs: dict[str, str | None] = dict.fromkeys(seats, None)
    for seat in seats:
        eligible = _eligible_sacrifice_creatures(host, seat)
        chosen_ref = choices.get(seat)
        if not eligible:
            if chosen_ref is not None:
                raise GameRuleError(f"Seat {seat!r} controls no legal creature to sacrifice")
            continue
        if type(chosen_ref) is not str or not chosen_ref:
            raise GameRuleError(f"Seat {seat!r} must choose a creature to sacrifice")
        by_ref = {card.ref: card for card in eligible}
        card = by_ref.get(chosen_ref)
        if card is None:
            raise GameRuleError(f"Selected permanent {chosen_ref!r} is not a legal creature for {seat!r}")
        selected_cards.append((seat, card))

    prior_logical = {card.object_id: card.logical_object_id for _, card in selected_cards}
    sacrificed_seats: list[str] = []
    if selected_cards:
        owner = ZoneTransitionOwner(host)
        changes = tuple((card.object_id, "graveyard") for _, card in selected_cards)
        kinds = {card.object_id: ZoneTransitionKind.SACRIFICE for _, card in selected_cards}
        moved = owner.move_cards_simultaneously(
            changes,
            reason=reason,
            transition_kinds=kinds,
            replacement_selections=tuple(replacement_selections),
        )
        moved_by_id = {card.object_id: card for card in moved}
        for seat, original in selected_cards:
            after = moved_by_id.get(original.object_id, host.state.cards.get(original.object_id))
            # CR 701.17a: leaving the battlefield via sacrifice counts even if exiled by a replacement.
            if after is None or after.zone != "battlefield" or after.logical_object_id != prior_logical[original.object_id]:
                sacrificed_refs[seat] = original.ref
                sacrificed_seats.append(seat)

    draws: dict[str, int] = dict.fromkeys(seats, 0)
    for seat in sacrificed_seats:
        drawn = host.draw(seat, draw_count, reason=reason)
        draws[seat] = len(drawn)
    return sacrificed_refs, draws


def _eligible_graveyard_creatures(host: Any, seat: str) -> tuple[Any, ...]:
    eligible: list[Any] = []
    for card in host.state.cards.values():
        if (
            not getattr(card, "is_card_object", False)
            or card.zone != "graveyard"
            or card.owner != seat
        ):
            continue
        if "creature" in _card_effective_types(host, card):
            eligible.append(card)
    eligible.sort(key=lambda entry: (entry.ref, entry.object_id))
    return tuple(eligible)


def _resolve_sequential_graveyard_return(
    host: Any,
    *,
    actor: str,
    opponent: str | None,
    return_choices: Mapping[str, str | None] | None,
    reason: str,
    replacement_selections: Sequence[str | None | Mapping[str, Any]],
) -> tuple[tuple[str, str | None], ...]:
    from ..errors import GameRuleError
    from ..zone_transitions import ZoneTransitionOwner

    # Printed instruction always returns controller's creature card FIRST, then chosen opponent's.
    order = (actor,) if opponent is None else (actor, opponent)
    choices = dict(return_choices or {})
    if set(choices) - set(order):
        raise GameRuleError("Graveyard return choices include a non-participating seat")

    # Atomic preflight: graveyards are owner-scoped and disjoint (CR 400.3), so validate both first.
    planned: list[tuple[str, Any | None]] = []
    for seat in order:
        eligible = _eligible_graveyard_creatures(host, seat)
        chosen_ref = choices.get(seat)
        if not eligible:
            if chosen_ref is not None:
                raise GameRuleError(f"Seat {seat!r} has no creature card in their graveyard to return")
            planned.append((seat, None))
            continue
        if type(chosen_ref) is not str or not chosen_ref:
            raise GameRuleError(f"Seat {seat!r} must choose a creature card from their graveyard to return")
        by_ref = {card.ref: card for card in eligible}
        card = by_ref.get(chosen_ref)
        if card is None:
            raise GameRuleError(
                f"Selected card {chosen_ref!r} is not a creature card in {seat!r}'s graveyard"
            )
        planned.append((seat, card))

    owner = ZoneTransitionOwner(host)
    returned: list[tuple[str, str | None]] = []
    for seat, card in planned:
        if card is None:
            returned.append((seat, None))
            continue
        # Re-check incarnation immediately before moving in sequence.
        current = host.state.cards.get(card.object_id)
        if current is None or current.zone != "graveyard" or current.owner != seat:
            returned.append((seat, None))
            continue
        moved = owner.move_card(
            current.object_id,
            "battlefield",
            controller=seat,
            putting_player=seat,
            tapped=False,
            reason=reason,
            semantic_events=True,
            replacement_selections=tuple(replacement_selections),
        )
        returned.append((seat, moved.ref if moved.zone == "battlefield" else None))
    return tuple(returned)


def resolve_dual_opponent_step(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    opponent: str | None,
    stack_ref: str = "dual_opponent_spell",
    reason: str = OPERATION,
    stack_item: Any | None = None,
    sacrifice_choices: Mapping[str, str | None] | None = None,
    return_choices: Mapping[str, str | None] | None = None,
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
) -> DualOpponentStepOutcome:
    """Resolve one untargeted dual-opponent step without running SBAs."""
    from ..errors import GameRuleError

    try:
        step_index, kind, params, _ = validate_dual_opponent_step(effect, actor="$controller")
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc

    _validate_actor_and_opponent(host, actor, opponent, stack_item=stack_item)
    data = _empty_outcome(step_index, kind, actor, opponent)

    if kind == KIND_MUTUAL_DRAW:
        data["draws"] = _resolve_mutual_draw(
            host, actor=actor, opponent=opponent, count=params["count"], reason=reason,
        )
    elif kind == KIND_MUTUAL_UNTAP_NONLANDS:
        untapped, skipped = _resolve_mutual_untap_nonlands(
            host, actor=actor, opponent=opponent, reason=reason,
        )
        data["untapped_refs"] = untapped
        data["skipped_land_refs"] = skipped
    elif kind == KIND_MUTUAL_CREATE_TOKENS:
        data["created_token_refs"] = _resolve_mutual_create_tokens(
            host,
            actor=actor,
            opponent=opponent,
            token=params["token"],
            stack_ref=f"{stack_ref}:s{step_index}",
            reason=reason,
            replacement_selections=replacement_selections,
        )
    elif kind == KIND_MUTUAL_LIFE_PER_CREATURE:
        counts, gained = _resolve_mutual_life_per_creature(
            host,
            actor=actor,
            opponent=opponent,
            life_per_creature=params["life_per_creature"],
            stack_ref=f"{stack_ref}:s{step_index}",
            reason=reason,
            replacement_selections=replacement_selections,
        )
        data["creature_counts"] = counts
        data["life_gained"] = gained
    elif kind == KIND_MUTUAL_SACRIFICE_CREATURE_DRAW:
        sacrificed, draws = _resolve_mutual_sacrifice_draw(
            host,
            actor=actor,
            opponent=opponent,
            draw_count=params["draw_count"],
            sacrifice_choices=sacrifice_choices,
            reason=reason,
            replacement_selections=replacement_selections,
        )
        data["sacrificed_refs"] = sacrificed
        data["draws"] = draws
    elif kind == KIND_SEQUENTIAL_GRAVEYARD_RETURN:
        data["returned_refs"] = _resolve_sequential_graveyard_return(
            host,
            actor=actor,
            opponent=opponent,
            return_choices=return_choices,
            reason=reason,
            replacement_selections=replacement_selections,
        )
    else:
        raise GameRuleError(f"Unsupported dual-opponent step kind: {kind!r}")

    return DualOpponentStepOutcome(**data)


def resolve_dual_opponent_spell(
    host: Any,
    effects: Sequence[Mapping[str, Any]],
    *,
    actor: str,
    first_opponent: str | None,
    second_opponent: str | None,
    stack_ref: str = "dual_opponent_spell",
    reason: str = OPERATION,
    stack_item: Any | None = None,
    sacrifice_choices: Mapping[str, str | None] | None = None,
    return_choices: Mapping[str, str | None] | None = None,
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
) -> DualOpponentResolutionResult:
    """Resolve both sequential steps back-to-back with NO SBAs between them (CR 608.2c / 704.3)."""
    from ..errors import GameRuleError

    if not dual_opponent_node_capabilities(effects, None, None):
        raise GameRuleError("Dual-opponent spell requires a supported pair of step effects")
    # Validate actor and both opponent choices before executing step 1.
    _validate_actor_and_opponent(host, actor, first_opponent, stack_item=stack_item)
    _validate_actor_and_opponent(host, actor, second_opponent, stack_item=stack_item)

    first = resolve_dual_opponent_step(
        host,
        effects[0],
        actor=actor,
        opponent=first_opponent,
        stack_ref=stack_ref,
        reason=reason,
        stack_item=stack_item,
        sacrifice_choices=sacrifice_choices,
        replacement_selections=replacement_selections,
    )
    # Intentionally DO NOT run state-based actions between paragraph 1 and paragraph 2.
    second = resolve_dual_opponent_step(
        host,
        effects[1],
        actor=actor,
        opponent=second_opponent,
        stack_ref=stack_ref,
        reason=reason,
        stack_item=stack_item,
        return_choices=return_choices,
        replacement_selections=replacement_selections,
    )
    return DualOpponentResolutionResult(first=first, second=second)


def prepare_dual_opponent_choice(effect: Mapping[str, Any], context: Any) -> Any:
    """Offer the untargeted opponent choice for one step during semantic choice dispatch."""
    from ..semantic_choices.model import (
        ScalarChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    try:
        actor = context.actor
        if actor != context.stack_controller or actor not in context.query.active_seats:
            raise ValueError("Only the resolving spell's controller chooses the opponent")
        validate_dual_opponent_step(effect, actor="$controller")
        legal = opponents_for(
            tuple(context.query.active_seats),
            actor,
            tuple(getattr(context.query, "team_groups", ()) or ()),
        )
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc

    saved = FrozenMap(
        {
            **thaw_value(effect),
            "_legal_values": legal,
            "_stack_label": context.stack_label,
            "_choice_actor": actor,
        }
    )
    if not legal:
        return automatic_preparation(
            continuation_effect=saved,
            reason="There is no remaining opponent to choose.",
        )
    return requested_preparation(
        prompt="Choose an opponent.",
        choice=ScalarChoice(field_name="choice", legal_values=legal),
        public_context=FrozenMap({"stack": context.stack_ref, "operation": effect["op"]}),
        continuation_effect=saved,
    )


def complete_dual_opponent_choice(
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the chosen opponent and emit the atomic domain resolution intent."""
    from ..semantic_choices.model import SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    actor = continuation.semantic_frame.controller
    try:
        base_effect = {key: thaw_value(value) for key, value in effect.items() if key not in _LOCAL_CHOICE_FIELDS}
        validate_dual_opponent_step(base_effect, actor="$controller")
        legal = opponents_for(
            tuple(query.active_seats),
            actor,
            tuple(getattr(query, "team_groups", ()) or ()),
        )
        if actor not in query.active_seats or tuple(effect["_legal_values"]) != legal:
            raise ValueError("Dual-opponent choice no longer matches the authorized opponents")
        if set(response) - _CHOICE_RESPONSE_FIELDS:
            raise ValueError("Dual-opponent choice response contains unexpected fields")
        if not legal:
            if response.get("choice") is not None:
                raise ValueError("No opponent may be selected when none remain")
            chosen: str | None = None
        else:
            chosen = response.get("choice")
            if type(chosen) is not str or chosen not in legal:
                raise ValueError("Choose one offered opponent")
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc

    domain_effect = {
        "op": OPERATION,
        "step_effect": base_effect,
        "opponent": chosen,
        "stack_ref": continuation.stack_ref,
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
    "CAPABILITY",
    "DualOpponentResolutionResult",
    "DualOpponentStepOutcome",
    "FIELD",
    "FIXED_DISTRIBUTED_TOKEN_MECHANIC_ID",
    "KIND_MUTUAL_CREATE_TOKENS",
    "KIND_MUTUAL_DRAW",
    "KIND_MUTUAL_LIFE_PER_CREATURE",
    "KIND_MUTUAL_SACRIFICE_CREATURE_DRAW",
    "KIND_MUTUAL_UNTAP_NONLANDS",
    "KIND_SEQUENTIAL_GRAVEYARD_RETURN",
    "MECHANIC",
    "OPERATION",
    "SUPPORTED_PAIRINGS",
    "TEMPLATE",
    "VERSION",
    "complete_dual_opponent_choice",
    "dual_opponent_node_capabilities",
    "dual_opponent_program_dependencies",
    "dual_opponent_step_effect",
    "is_closed_dual_opponent_program",
    "legal_opponents_for",
    "prepare_dual_opponent_choice",
    "resolve_dual_opponent_spell",
    "resolve_dual_opponent_step",
    "uses_dual_opponent_offering",
    "validate_dual_opponent_step",
]
