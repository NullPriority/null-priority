"""Neutral runtime and capability helper for APNAP optional draw-up-to or gain-life effects.

CR 101.4, 119.3, 121.2, 121.4, 608.2c, 614.6:
"Each player may draw up to N cards. For each card less than N a player draws this way,
that player gains M life."
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import thaw_value
from .effect_shape_walkers import contains_nested_key


FIELD = "each_player_draw_up_to_or_gain_life_version"
VERSION = 1
SPEC_FIELD = "each_player_draw_up_to_or_gain_life"
OPERATION = "each_player_draw_up_to_or_gain_life"
MECHANIC = "each-player-draw-up-to-or-gain-life"
TEMPLATE = "each-player-draw-up-to-or-gain-life-v1"

DEPENDENCIES = (
    "zone.draw.library_to_hand",
    "life.change.effect",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "max_draws", "life_per_skipped", "order"})


def _is_positive_int(value: Any) -> bool:
    return type(value) is int and value > 0


def _is_nonnegative_int(value: Any) -> bool:
    return type(value) is int and value >= 0


@dataclass(frozen=True, slots=True)
class EachPlayerDrawUpToOrGainLifeSpec:
    """Closed specification for APNAP optional draw-up-to-N with life per skipped draw."""

    controller: str = "$controller"
    max_draws: int = 2
    life_per_skipped: int = 2
    order: str = "apnap"

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Each-player draw-or-life controller must be a nonempty string")
        if not _is_positive_int(self.max_draws):
            raise ValueError("Each-player draw-or-life max_draws must be a positive integer")
        if not _is_positive_int(self.life_per_skipped):
            raise ValueError("Each-player draw-or-life life_per_skipped must be a positive integer")
        if self.order != "apnap":
            raise ValueError(f"Unsupported resolution order: {self.order!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "max_draws": self.max_draws,
            "life_per_skipped": self.life_per_skipped,
            "order": self.order,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> EachPlayerDrawUpToOrGainLifeSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Each-player draw-or-life spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Each-player draw-or-life spec has invalid keys")
        return cls(
            controller=data["controller"],
            max_draws=data["max_draws"],
            life_per_skipped=data["life_per_skipped"],
            order=data["order"],
        )


@dataclass(frozen=True, slots=True)
class PlayerDrawUpToOrGainLifeOutcome:
    """Outcome for a single active player in APNAP order."""

    player: str
    requested_draws: int
    cards_drawn: int
    skipped_draws: int
    life_gained: int
    empty_library: bool
    pending_replacement: bool = False


@dataclass(frozen=True, slots=True)
class EachPlayerDrawUpToOrGainLifeResult:
    """Committed outcomes across all active players in APNAP order."""

    outcomes: tuple[PlayerDrawUpToOrGainLifeOutcome, ...]
    pending_player: str | None = None

    @property
    def apnap_order(self) -> tuple[str, ...]:
        return tuple(entry.player for entry in self.outcomes)

    @property
    def cards_drawn_by_player(self) -> dict[str, int]:
        return {entry.player: entry.cards_drawn for entry in self.outcomes}

    @property
    def life_gained_by_player(self) -> dict[str, int]:
        return {entry.player: entry.life_gained for entry in self.outcomes}


def each_player_draw_up_to_or_gain_life_effect(
    *,
    controller: str = "$controller",
    max_draws: int = 2,
    life_per_skipped: int = 2,
) -> dict[str, Any]:
    """Build the closed effect dict for an APNAP optional draw-up-to or gain-life instruction."""
    spec = EachPlayerDrawUpToOrGainLifeSpec(
        controller=controller,
        max_draws=max_draws,
        life_per_skipped=life_per_skipped,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_each_player_draw_up_to_or_gain_life_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> EachPlayerDrawUpToOrGainLifeSpec:
    """Validate and decode one closed each-player draw-up-to or gain-life effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Each-player draw-or-life effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Each-player draw-or-life effect has an invalid shape or version")
    spec = EachPlayerDrawUpToOrGainLifeSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("Each-player draw-or-life controller does not match expected controller")
    return spec


def each_player_draw_up_to_or_gain_life_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required canonical capabilities when effects/schema match this owner exactly."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_each_player_draw_up_to_or_gain_life_effect(
            effects[0],
            expected_controller="$controller",
        )
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def each_player_draw_up_to_or_gain_life_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching spell program."""
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if not contains_nested_key((effects, handlers), FIELD):
        return ()
    if (
        getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or handlers
    ):
        raise ValueError(
            "Each-player draw-or-life requires an untargeted effect-only program"
        )
    required = each_player_draw_up_to_or_gain_life_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required:
        raise ValueError("Each-player draw-or-life effect shape is invalid")
    return required


def _selections_for_seat(
    selections: Mapping[str, Sequence[Any]] | Sequence[Any] | None,
    seat: str,
) -> tuple[Any, ...]:
    if selections is None:
        return ()
    if isinstance(selections, Mapping):
        entry = selections.get(seat)
        return tuple(entry) if entry else ()
    if isinstance(selections, Sequence) and not isinstance(selections, (str, bytes)):
        return tuple(selections)
    raise ValueError("Replacement selections must be a mapping or sequence")


def _validate_draw_counts(
    draw_counts_by_player: Mapping[str, int] | None,
    *,
    active_seats: Sequence[str],
    max_draws: int,
) -> dict[str, int]:
    validated: dict[str, int] = {}
    if draw_counts_by_player is None:
        return validated
    if not isinstance(draw_counts_by_player, Mapping):
        raise ValueError("draw_counts_by_player must be a mapping")
    active_set = set(active_seats)
    for seat, count in draw_counts_by_player.items():
        if type(seat) is not str or seat not in active_set:
            raise ValueError(f"Unknown or inactive seat in draw_counts_by_player: {seat!r}")
        if not _is_nonnegative_int(count) or count > max_draws:
            raise ValueError(
                f"Draw count for {seat!r} must be an integer in 0..{max_draws}, got {count!r}"
            )
        validated[seat] = count
    return validated


def _count_logged_draws(events: Sequence[Any], seat: str) -> int:
    total = 0
    for event in events:
        if getattr(event, "code", None) != "card.draw":
            continue
        if getattr(event, "actor", None) != seat:
            continue
        details = getattr(event, "details", None)
        if isinstance(details, Mapping):
            count = details.get("count", 1)
            if _is_nonnegative_int(count):
                total += count
                continue
        total += 1
    return total


def _apply_life_gain(
    host: Any,
    seat: str,
    amount: int,
    *,
    actor: str,
    source_ref: str | None,
    reason: str,
    selections: tuple[Any, ...],
) -> int:
    from ..errors import GameRuleError
    from ..life_change import (
        LifeChangeError,
        LifeChangeRequest,
        commit_life_change_batch,
        prepare_life_change_batch,
    )
    from ..semantic_runtime.life_prohibitions import collect_life_gain_permissions
    from ..semantic_runtime.life_replacements import collect_life_change_replacement_effects

    if amount <= 0:
        return 0
    event_id = f"life.draw_or_gain:{host.state.revision}:{host.state.event_sequence + 1}:{seat}"
    try:
        prepared = prepare_life_change_batch(
            host,
            (
                LifeChangeRequest(
                    event_id=event_id,
                    player=seat,
                    amount=amount,
                    source=source_ref,
                    source_controller=actor,
                    cause=reason,
                ),
            ),
            effects=collect_life_change_replacement_effects(host),
            selections=selections,
            require_all_selections=False,
            batch_id=f"replacement:{event_id}",
            gain_permissions=collect_life_gain_permissions(host),
        )
        if prepared.pending is not None:
            raise GameRuleError("Life-gain replacement requires a pending choice")
        committed = commit_life_change_batch(host, prepared)
    except LifeChangeError as exc:
        raise GameRuleError(str(exc)) from exc

    gained = 0
    for record in committed.records:
        if record.direction == "gain" and record.player == seat:
            gained += record.amount
    return gained


def _validate_draw_or_life_inputs(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    draw_counts_by_player: Mapping[str, int] | None,
    stack_item: Any | None,
) -> tuple[EachPlayerDrawUpToOrGainLifeSpec, dict[str, int]]:
    from ..errors import GameRuleError

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Each-player draw-or-life requires an active acting player")
    try:
        spec = parse_each_player_draw_up_to_or_gain_life_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve each-player draw-or-life")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving spell")
    try:
        validated_counts = _validate_draw_counts(
            draw_counts_by_player,
            active_seats=tuple(host.active_seats),
            max_draws=spec.max_draws,
        )
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    return spec, validated_counts


def _resolve_player_draw_step(
    host: Any,
    seat: str,
    requested: int,
    *,
    reason: str,
    use_draw_sequence: bool,
) -> tuple[int, bool, bool]:
    from ..semantic_runtime.draw_replacements import draw_cards_batch

    empty_library = len(host.state.players[seat].zones["library"]) == 0
    if requested <= 0:
        return 0, empty_library, False
    cursor = len(host.state.events)
    if use_draw_sequence:
        host._begin_draw_sequence(seat, requested, reason=reason, private=True)
        cards_drawn = _count_logged_draws(host.state.events[cursor:], seat)
        if getattr(host.state, "pending_decision", None) is not None:
            return cards_drawn, empty_library, True
    else:
        cards_drawn = len(draw_cards_batch(host, seat, requested, reason=reason))
    empty_library = empty_library or len(host.state.players[seat].zones["library"]) == 0
    return cards_drawn, empty_library, False


def resolve_each_player_draw_up_to_or_gain_life(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    draw_counts_by_player: Mapping[str, int] | None = None,
    source_card: Any | None = None,
    source_ref: str | None = None,
    reason: str = OPERATION,
    stack_item: Any | None = None,
    life_replacement_selections: Mapping[str, Sequence[Any]] | Sequence[Any] | None = None,
) -> EachPlayerDrawUpToOrGainLifeResult:
    """Resolve one APNAP optional draw-up-to-N or gain-life-per-skipped-card instruction.

    Guarantees:
    - Invalid actor, spec, controller, stack controller, or draw counts fail closed
      with ``GameRuleError`` BEFORE any mutation.
    - Iterates active players in canonical APNAP order (``host.apnap_order()``).
    - Uses ``_begin_draw_sequence`` when available (falling back to ``draw_cards_batch``)
      and counts actual ``card.draw`` events committed (CR 121.4, CR 614.6).
    - Pauses cleanly if a draw replacement sets ``pending_decision``.
    - Grants ``max(0, max_draws - cards_drawn) * life_per_skipped`` life via
      ``prepare_life_change_batch`` / ``commit_life_change_batch``.
    """
    from ..errors import GameRuleError

    spec, validated_counts = _validate_draw_or_life_inputs(
        host,
        effect,
        actor=actor,
        draw_counts_by_player=draw_counts_by_player,
        stack_item=stack_item,
    )
    effective_source_ref = source_ref if source_ref is not None else getattr(source_card, "ref", None)
    use_draw_sequence = callable(getattr(host, "_begin_draw_sequence", None))
    outcomes: list[PlayerDrawUpToOrGainLifeOutcome] = []

    for seat in tuple(host.apnap_order()):
        if seat not in host.active_seats or seat not in host.state.players:
            continue
        requested = validated_counts.get(seat, 0)
        cards_drawn, empty_library, pending = _resolve_player_draw_step(
            host,
            seat,
            requested,
            reason=reason,
            use_draw_sequence=use_draw_sequence,
        )
        if pending:
            outcomes.append(
                PlayerDrawUpToOrGainLifeOutcome(
                    player=seat,
                    requested_draws=requested,
                    cards_drawn=cards_drawn,
                    skipped_draws=0,
                    life_gained=0,
                    empty_library=empty_library,
                    pending_replacement=True,
                )
            )
            return EachPlayerDrawUpToOrGainLifeResult(
                outcomes=tuple(outcomes),
                pending_player=seat,
            )
        skipped = max(0, spec.max_draws - cards_drawn)
        life_amount = skipped * spec.life_per_skipped
        life_gained = 0
        if life_amount > 0:
            try:
                seat_selections = _selections_for_seat(life_replacement_selections, seat)
            except ValueError as exc:
                raise GameRuleError(str(exc)) from exc
            life_gained = _apply_life_gain(
                host,
                seat,
                life_amount,
                actor=actor,
                source_ref=effective_source_ref,
                reason=reason,
                selections=seat_selections,
            )
        outcomes.append(
            PlayerDrawUpToOrGainLifeOutcome(
                player=seat,
                requested_draws=requested,
                cards_drawn=cards_drawn,
                skipped_draws=skipped,
                life_gained=life_gained,
                empty_library=empty_library,
                pending_replacement=False,
            )
        )

    return EachPlayerDrawUpToOrGainLifeResult(tuple(outcomes))


def _apnap_seats_from_query(query: Any) -> tuple[str, ...]:
    active = tuple(getattr(query, "active_seats", ()))
    apnap_attr = getattr(query, "apnap_order", None)
    ordered = tuple(apnap_attr() if callable(apnap_attr) else (apnap_attr or active))
    active_set = set(active)
    return tuple(seat for seat in ordered if seat in active_set)


def prepare_each_player_draw_up_to_or_gain_life(
    effect: Mapping[str, Any],
    context: Any,
) -> Any:
    """Offer APNAP integer 0..max_draws choice to the next undecided active player."""
    from ..replacement.immutable import FrozenMap
    from ..semantic_choices.model import (
        ScalarChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    base_effect = {
        "op": effect.get("op"),
        FIELD: effect.get(FIELD),
        SPEC_FIELD: thaw_value(effect.get(SPEC_FIELD)),
    }
    try:
        spec = parse_each_player_draw_up_to_or_gain_life_effect(base_effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc

    controller = str(effect.get("_choice_controller") or context.actor)
    stack_label = str(effect.get("_stack_label") or getattr(context, "stack_label", OPERATION))
    source_ref = effect.get("_source_ref")
    if source_ref is None and getattr(context, "source", None) is not None:
        source_ref = getattr(context.source, "ref", None)

    recorded = dict(thaw_value(effect.get("_draw_counts_by_player") or {}))
    if "_remaining_seats" in effect:
        remaining = tuple(effect["_remaining_seats"])
    else:
        remaining = _apnap_seats_from_query(context.query)

    if not remaining:
        return automatic_preparation(
            reason="no active players remaining to choose draw count",
            intent=DomainEffectIntent(
                actor=controller,
                operation=OPERATION,
                effect={
                    **base_effect,
                    "draw_counts_by_player": recorded,
                    "source_ref": source_ref,
                },
                reason=stack_label,
            ),
        )

    current_seat = remaining[0]
    rest = remaining[1:]
    continuation = FrozenMap({
        **base_effect,
        "player": current_seat,
        "_choice_controller": controller,
        "_stack_label": stack_label,
        "_source_ref": source_ref,
        "_current_seat": current_seat,
        "_remaining_seats": rest,
        "_draw_counts_by_player": FrozenMap(recorded),
    })
    return requested_preparation(
        prompt=(
            f"Player {current_seat}: choose how many cards to draw "
            f"(0 to {spec.max_draws}); gain {spec.life_per_skipped} life for each card less than {spec.max_draws}."
        ),
        choice=ScalarChoice(
            field_name="draw_count",
            value_type="integer",
            minimum=0,
            maximum=spec.max_draws,
        ),
        public_context=FrozenMap({
            "operation": OPERATION,
            "deciding_player": current_seat,
            "max_draws": spec.max_draws,
            "life_per_skipped": spec.life_per_skipped,
        }),
        continuation_effect=continuation,
    )


def complete_each_player_draw_up_to_or_gain_life(
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Record one player's draw count, repeating in APNAP order or emitting the final intent."""
    from ..replacement.immutable import FrozenMap
    from ..semantic_choices.model import (
        SemanticChoiceCompletion,
        SemanticChoiceError,
        intent_completion,
    )
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    if not isinstance(response, Mapping):
        raise SemanticChoiceError("Draw-up-to-or-gain-life response must be a mapping")
    eff = continuation.effect
    expected_keys = {
        "op",
        FIELD,
        SPEC_FIELD,
        "player",
        "_choice_controller",
        "_stack_label",
        "_source_ref",
        "_current_seat",
        "_remaining_seats",
        "_draw_counts_by_player",
    }
    if set(eff) != expected_keys:
        raise SemanticChoiceError("Draw-up-to-or-gain-life continuation is malformed")

    base_effect = {
        "op": eff["op"],
        FIELD: eff[FIELD],
        SPEC_FIELD: thaw_value(eff[SPEC_FIELD]),
    }
    spec = parse_each_player_draw_up_to_or_gain_life_effect(base_effect)
    current_seat = eff["_current_seat"]
    active_seats = tuple(getattr(query, "active_seats", ()))
    if current_seat not in active_seats:
        raise SemanticChoiceError("Deciding player is no longer active")

    count = response.get("draw_count")
    if type(count) is not int or not 0 <= count <= spec.max_draws:
        raise SemanticChoiceError(
            f"draw_count must be an integer between 0 and {spec.max_draws}"
        )

    recorded = dict(thaw_value(eff["_draw_counts_by_player"]))
    recorded[current_seat] = count
    remaining = tuple(seat for seat in eff["_remaining_seats"] if seat in active_seats)
    if remaining:
        return SemanticChoiceCompletion(
            intents=(),
            repeat_effect=FrozenMap({
                **base_effect,
                "_choice_controller": eff["_choice_controller"],
                "_stack_label": eff["_stack_label"],
                "_source_ref": eff["_source_ref"],
                "player": remaining[0],
                "_remaining_seats": remaining,
                "_draw_counts_by_player": FrozenMap(recorded),
            }),
        )

    return intent_completion(
        intent=DomainEffectIntent(
            actor=eff["_choice_controller"],
            operation=OPERATION,
            effect={
                **base_effect,
                "draw_counts_by_player": recorded,
                "source_ref": eff["_source_ref"],
            },
            reason=eff["_stack_label"],
        )
    )


__all__ = [
    "DEPENDENCIES",
    "EachPlayerDrawUpToOrGainLifeResult",
    "EachPlayerDrawUpToOrGainLifeSpec",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "PlayerDrawUpToOrGainLifeOutcome",
    "SPEC_FIELD",
    "TEMPLATE",
    "VERSION",
    "complete_each_player_draw_up_to_or_gain_life",
    "each_player_draw_up_to_or_gain_life_effect",
    "each_player_draw_up_to_or_gain_life_node_capabilities",
    "each_player_draw_up_to_or_gain_life_runtime_dependencies",
    "parse_each_player_draw_up_to_or_gain_life_effect",
    "prepare_each_player_draw_up_to_or_gain_life",
    "resolve_each_player_draw_up_to_or_gain_life",
]
