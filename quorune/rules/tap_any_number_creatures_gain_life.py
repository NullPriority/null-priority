"""Neutral runtime and capability owner for tapping any number of creatures to gain life.

CR 118.12, 119.3, 119.6, 302.6, 608.2, 608.2c, 614.1, 701.21a:
"Tap any number of untapped creatures you control. You gain <N> life for each
creature tapped this way."

Key invariants:
- Parameterizes positive integer life gained per tapped creature (e.g. 4).
- Supports tapping 0 creatures (0 life gained, no life-gain event dispatched).
- Rejects already-tapped, phased-out, non-creature, missing, duplicate, or
  opponent-controlled permanents atomically before mutating any game state.
- Summoning sickness independence (CR 302.6): tapping a controlled creature
  as part of a resolving spell's instruction ignores summoning sickness.
- Routes positive life gain through the canonical ``life_change`` replacement
  pipeline (``prepare_life_change_batch`` / ``collect_life_change_replacement_effects``
  / ``commit_life_change_batch``) so life-gain replacements apply faithfully.
- Reuses existing trusted capabilities ``permanent.tap.effect`` and
  ``life.change.effect`` with zero new capability IDs required.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import thaw_value
from ..tap_state import dispatch_tap_state_group, set_permanent_tapped, shared_is_tapped
from .effect_shape_walkers import contains_nested_key


FIELD = "tap_any_number_creatures_gain_life_version"
VERSION = 1
SPEC_FIELD = "tap_any_number_creatures_gain_life"
OPERATION = "tap_any_number_creatures_gain_life"
MECHANIC = "tap-any-number-creatures-gain-life"
TEMPLATE = "tap-any-number-creatures-gain-life-v1"

DEPENDENCIES: tuple[str, ...] = (
    "permanent.tap.effect",
    "life.change.effect",
)
RULE_REFERENCES: tuple[str, ...] = (
    "118.12",
    "119.3",
    "119.6",
    "302.6",
    "608.2",
    "608.2c",
    "614.1",
    "701.21a",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "life_per_creature"})


@dataclass(frozen=True, slots=True)
class TapAnyNumberCreaturesGainLifeSpec:
    """Closed spec for tapping any number of untapped creatures you control to gain life."""

    life_per_creature: int
    controller: str = "$controller"

    def __post_init__(self) -> None:
        if type(self.life_per_creature) is not int or self.life_per_creature < 1:
            raise ValueError("life_per_creature must be a positive integer")
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("controller must be a nonempty string")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "life_per_creature": self.life_per_creature,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> TapAnyNumberCreaturesGainLifeSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("tap-any-number-creatures-gain-life spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("tap-any-number-creatures-gain-life spec has invalid keys")
        return cls(
            life_per_creature=data["life_per_creature"],
            controller=data["controller"],
        )


@dataclass(frozen=True, slots=True)
class TapAnyNumberCreaturesGainLifeResult:
    """Committed outcome of resolving one tap-any-number-creatures-gain-life effect."""

    actor: str
    life_per_creature: int
    tapped_refs: tuple[str, ...]
    requested_life: int
    gained_life: int
    replaced: bool


def tap_any_number_creatures_gain_life_effect(
    *,
    life_per_creature: int,
    controller: str = "$controller",
) -> dict[str, Any]:
    """Build the closed effect dict for tapping any number of creatures to gain life."""
    spec = TapAnyNumberCreaturesGainLifeSpec(
        life_per_creature=life_per_creature,
        controller=controller,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_tap_any_number_creatures_gain_life_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> TapAnyNumberCreaturesGainLifeSpec:
    """Validate and decode one closed tap-any-number-creatures-gain-life effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("tap-any-number-creatures-gain-life effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError(
            "tap-any-number-creatures-gain-life effect has an invalid shape or version"
        )
    spec = TapAnyNumberCreaturesGainLifeSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError(
            "tap-any-number-creatures-gain-life controller does not match expected controller"
        )
    return spec


def tap_any_number_creatures_gain_life_node_capabilities(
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
        parse_tap_any_number_creatures_gain_life_effect(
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


def tap_any_number_creatures_gain_life_runtime_dependencies(
    program: Any,
) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching spell program."""
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = tap_any_number_creatures_gain_life_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "tap-any-number-creatures-gain-life requires its exact untargeted resolving spell program"
        )
    return required


def _is_creature_card(host: Any, card: Any) -> bool:
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        return False
    type_line = str(data.get("type_line") or "")
    if hasattr(host, "_type_parts"):
        parts = host._type_parts(type_line)
        if parts and "creature" in {str(t).casefold() for t in parts[0]}:
            return True
        return False
    left = type_line.partition("\u2014")[0].partition("-")[0]
    return "creature" in {tok.casefold() for tok in left.split()}


def eligible_untapped_creatures(host: Any, seat: str) -> tuple[Any, ...]:
    """Return sorted untapped, non-phased-out creatures on the battlefield controlled by ``seat``.

    CR 302.6: summoning sickness is intentionally ignored because tapping a
    creature during spell resolution is not activating a ``{T}`` ability on it.
    """
    player = host.state.players.get(seat)
    if player is None or not player.in_game:
        return ()
    eligible: list[Any] = []
    for oid in player.zones["battlefield"]:
        card = host.state.cards.get(oid)
        if card is None:
            continue
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != seat:
            continue
        if getattr(card, "phased_out", False) or shared_is_tapped(card):
            continue
        if not _is_creature_card(host, card):
            continue
        eligible.append(card)
    return tuple(sorted(eligible, key=lambda item: item.ref))


def _apply_life_gain_with_replacements(
    host: Any,
    actor: str,
    amount: int,
    *,
    source_ref: str | None,
    reason: str,
    life_replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
) -> int:
    """Commit positive life gain via canonical ``life_change`` replacement pipeline."""
    from ..errors import GameRuleError
    from ..life_change import (
        LifeChangeError,
        LifeChangeRequest,
        commit_life_change_batch,
        prepare_life_change_batch,
        summarize_life_change_batch,
    )
    from ..semantic_runtime.life_replacements import (
        collect_life_change_replacement_effects,
    )

    if amount <= 0:
        return 0
    event_prefix = f"life.effect:{host.state.revision}:{host.state.event_sequence + 1}"
    try:
        prepared = prepare_life_change_batch(
            host,
            (
                LifeChangeRequest(
                    event_id=f"{event_prefix}:0",
                    player=actor,
                    amount=amount,
                    source=source_ref,
                    source_controller=actor,
                    cause=reason,
                ),
            ),
            effects=collect_life_change_replacement_effects(host),
            selections=life_replacement_selections,
            require_all_selections=False,
            batch_id=f"replacement:{event_prefix}",
        )
        if prepared.pending is not None:
            raise GameRuleError("Life-gain replacement requires a pending choice")
        commit_life_change_batch(host, prepared)
        summary = summarize_life_change_batch(prepared)
    except LifeChangeError as exc:
        raise GameRuleError(str(exc)) from exc
    return summary.for_player(actor).resolved_gain


def _validate_and_collect_selected_creatures(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    selected_refs: Sequence[str] | None,
    stack_item: Any | None,
) -> tuple[TapAnyNumberCreaturesGainLifeSpec, list[Any]]:
    from ..errors import GameRuleError

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Tap-any-number-creatures-gain-life requires an active actor")
    try:
        spec = parse_tap_any_number_creatures_gain_life_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError(
            "Only the controlling player may resolve tap-any-number-creatures-gain-life"
        )
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving spell")
    if selected_refs is None:
        raw_refs: tuple[str, ...] = ()
    elif isinstance(selected_refs, (list, tuple)):
        if any(type(ref) is not str or not ref for ref in selected_refs):
            raise GameRuleError("Selected creature refs must be nonempty strings")
        raw_refs = tuple(selected_refs)
    else:
        raise GameRuleError("Selected creature refs must be a list or tuple of strings")
    if len(set(raw_refs)) != len(raw_refs):
        raise GameRuleError("Selected creature refs must be distinct")

    by_ref: dict[str, Any] = {
        card.ref: card
        for card in host.state.cards.values()
        if getattr(card, "zone", None) == "battlefield"
    }
    selected_cards: list[Any] = []
    for ref in raw_refs:
        card = by_ref.get(ref)
        if card is None:
            raise GameRuleError(f"Selected object {ref!r} is not on the battlefield")
        if getattr(card, "controller", None) != actor:
            raise GameRuleError(f"Selected creature {ref!r} is not controlled by {actor}")
        if getattr(card, "phased_out", False):
            raise GameRuleError(f"Selected creature {ref!r} is phased out")
        if shared_is_tapped(card):
            raise GameRuleError(f"Selected creature {ref!r} is already tapped")
        if not _is_creature_card(host, card):
            raise GameRuleError(f"Selected permanent {ref!r} is not a creature")
        selected_cards.append(card)
    return spec, selected_cards


def _tap_selected_creatures(
    host: Any,
    selected_cards: Sequence[Any],
    *,
    actor: str,
    source_ref: str | None,
    reason: str,
) -> None:
    for card in selected_cards:
        set_permanent_tapped(
            host,
            card.ref,
            actor=actor,
            tapped=True,
            reason=reason,
            log=False,
            semantic_events=False,
            card=card,
        )
        host._log(
            actor,
            "effect.tap",
            f"{actor} tapped {card.ref} for {reason}.",
            {"object": card.ref, "source": source_ref, "cause": reason},
            importance=1,
            changed_objects=[card.object_id],
            changed_players=[actor],
        )
    dispatch_tap_state_group(host, selected_cards, tapped=True, reason=reason)


def resolve_tap_any_number_creatures_gain_life(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    selected_refs: Sequence[str] | None = None,
    source_card: Any | None = None,
    source_ref: str | None = None,
    reason: str = OPERATION,
    stack_item: Any | None = None,
    life_replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
) -> TapAnyNumberCreaturesGainLifeResult:
    """Resolve one tap-any-number-of-creatures-to-gain-life instruction atomically.

    Validates actor, effect payload, and every selected permanent ref before
    mutating any tap state or life total.
    """
    spec, selected_cards = _validate_and_collect_selected_creatures(
        host,
        effect,
        actor=actor,
        selected_refs=selected_refs,
        stack_item=stack_item,
    )
    if not selected_cards:
        return TapAnyNumberCreaturesGainLifeResult(
            actor=actor,
            life_per_creature=spec.life_per_creature,
            tapped_refs=(),
            requested_life=0,
            gained_life=0,
            replaced=False,
        )

    effective_source_ref = source_ref
    if effective_source_ref is None and stack_item is not None:
        effective_source_ref = getattr(stack_item, "ref", None)
    if effective_source_ref is None and source_card is not None:
        effective_source_ref = getattr(source_card, "ref", None)

    _tap_selected_creatures(
        host,
        selected_cards,
        actor=actor,
        source_ref=effective_source_ref,
        reason=reason,
    )
    requested_life = len(selected_cards) * spec.life_per_creature
    gained_life = _apply_life_gain_with_replacements(
        host,
        actor,
        requested_life,
        source_ref=effective_source_ref,
        reason=reason,
        life_replacement_selections=life_replacement_selections,
    )
    host._log(
        actor,
        "effect.life",
        f"{actor} gained {gained_life} life from {reason}.",
        {
            "player": actor,
            "requested_delta": requested_life,
            "delta": gained_life,
            "tapped_count": len(selected_cards),
            "life_per_creature": spec.life_per_creature,
            "source": effective_source_ref,
            "cause": reason,
        },
        importance=1,
        changed_players=[actor],
    )
    return TapAnyNumberCreaturesGainLifeResult(
        actor=actor,
        life_per_creature=spec.life_per_creature,
        tapped_refs=tuple(card.ref for card in selected_cards),
        requested_life=requested_life,
        gained_life=gained_life,
        replaced=(gained_life != requested_life),
    )


def prepare_tap_any_number_creatures_gain_life(
    host: Any,
    effect: Mapping[str, Any],
    context: Any,
) -> Any:
    """Offer an optional subset choice of eligible untapped creatures you control."""
    from ..replacement.immutable import FrozenMap
    from ..semantic_choices.model import (
        ObjectChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    try:
        spec = parse_tap_any_number_creatures_gain_life_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    reason = str(getattr(context, "stack_label", None) or OPERATION)
    source_ref = getattr(context, "source_ref", None)
    if source_ref is None and getattr(context, "source", None) is not None:
        source_ref = getattr(context.source, "ref", None)
    candidates = tuple(card.ref for card in eligible_untapped_creatures(host, context.actor))
    if not candidates:
        return automatic_preparation(
            reason="no eligible untapped creatures to tap",
            intent=DomainEffectIntent(
                actor=context.actor,
                operation=OPERATION,
                effect={
                    "op": OPERATION,
                    FIELD: VERSION,
                    SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
                    "selected_refs": [],
                    "source_ref": source_ref,
                },
                reason=reason,
            ),
        )
    continuation = FrozenMap({
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
        "_choice_actor": context.actor,
        "_reason": reason,
        "_source_ref": source_ref,
        "_candidate_refs": candidates,
    })
    return requested_preparation(
        prompt=(
            f"Tap any number of untapped creatures you control; "
            f"gain {spec.life_per_creature} life for each creature tapped this way."
        ),
        choice=ObjectChoice(
            field_name="selected_refs",
            legal_refs=candidates,
            zones=("battlefield",),
            minimum=0,
            maximum=len(candidates),
            optional=True,
            distinct=True,
            controller_relation="controlled",
        ),
        public_context=FrozenMap({
            "operation": OPERATION,
            "life_per_creature": spec.life_per_creature,
        }),
        continuation_effect=continuation,
    )


def complete_tap_any_number_creatures_gain_life(
    host: Any,
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate selected creature refs and emit the atomic domain resolution intent."""
    from ..semantic_choices.model import SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    del host
    if not isinstance(response, Mapping):
        raise SemanticChoiceError("Tap-any-number-creatures response must be a mapping")
    eff = continuation.effect
    expected_keys = {
        "op",
        FIELD,
        SPEC_FIELD,
        "_choice_actor",
        "_reason",
        "_source_ref",
        "_candidate_refs",
    }
    if set(eff) != expected_keys:
        raise SemanticChoiceError("Tap-any-number-creatures continuation is malformed")
    actor = eff["_choice_actor"]
    active_seats = getattr(query, "active_seats", None)
    if active_seats is not None and actor not in active_seats:
        raise SemanticChoiceError("Tap-any-number-creatures actor is no longer active")
    raw = response.get("selected_refs", ())
    if raw is None:
        raw = ()
    if not isinstance(raw, (list, tuple)) or any(type(ref) is not str or not ref for ref in raw):
        raise SemanticChoiceError("selected_refs must be a list or tuple of nonempty strings")
    if len(set(raw)) != len(raw):
        raise SemanticChoiceError("selected_refs must be distinct")
    candidates = set(eff["_candidate_refs"])
    if any(ref not in candidates for ref in raw):
        raise SemanticChoiceError("selected_refs contains an ineligible creature")
    return intent_completion(
        intent=DomainEffectIntent(
            actor=actor,
            operation=OPERATION,
            effect={
                "op": OPERATION,
                FIELD: VERSION,
                SPEC_FIELD: thaw_value(eff[SPEC_FIELD]),
                "selected_refs": list(raw),
                "source_ref": eff["_source_ref"],
            },
            reason=eff["_reason"],
        )
    )


__all__ = [
    "DEPENDENCIES",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "RULE_REFERENCES",
    "SPEC_FIELD",
    "TEMPLATE",
    "VERSION",
    "TapAnyNumberCreaturesGainLifeResult",
    "TapAnyNumberCreaturesGainLifeSpec",
    "complete_tap_any_number_creatures_gain_life",
    "eligible_untapped_creatures",
    "parse_tap_any_number_creatures_gain_life_effect",
    "prepare_tap_any_number_creatures_gain_life",
    "resolve_tap_any_number_creatures_gain_life",
    "tap_any_number_creatures_gain_life_effect",
    "tap_any_number_creatures_gain_life_node_capabilities",
    "tap_any_number_creatures_gain_life_runtime_dependencies",
]
