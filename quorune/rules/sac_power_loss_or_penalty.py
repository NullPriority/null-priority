"""Neutral runtime and capability helper for upkeep sacrifice + LKI power life loss or tap penalty.

CR 101.2, 107.1b, 109.5, 110.2, 119.3, 400.7, 603.2, 608.2c, 608.2h, 701.17a, 701.21a:
"At the beginning of your upkeep, sacrifice a creature other than this creature,
then each opponent loses life equal to the sacrificed creature's power. If you
can't sacrifice a creature, tap this creature and you lose <N> life."
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from ..sacrifice_prohibition_model import sacrifice_is_prohibited
from .bounce_power_counters import effective_creature_lki_power
from .condition_schema_common import controller_step_condition
from .effect_shape_walkers import contains_nested_key


FIELD = "sac_power_loss_or_penalty_version"
VERSION = 1
SPEC_FIELD = "sac_power_loss_or_penalty"
OPERATION = "sac_power_loss_or_penalty"
CAPABILITY = "choice.controller.sacrifice_other_power_loss_or_penalty"
MECHANIC = "sacrifice-other-power-loss-or-tap-penalty"
TEMPLATE = "upkeep-sacrifice-other-power-loss-or-tap-penalty-v1"

DEPENDENCIES = (
    CAPABILITY,
    "choice.affected_player.fixed_sacrifice",
    "zone.change.destination_replacement",
    "life.change.effect",
    "permanent.tap.effect",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "penalty_life", "exclude_source"})


@dataclass(frozen=True, slots=True)
class SacPowerLossOrPenaltySpec:
    """Closed spec for mandatory creature sacrifice with opponent LKI power loss or tap+life penalty."""

    penalty_life: int
    controller: str = "$controller"
    exclude_source: bool = True

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Sacrifice-power-loss controller must be a nonempty string")
        if type(self.penalty_life) is not int or self.penalty_life < 1:
            raise ValueError("Sacrifice-power-loss penalty_life must be a positive integer")
        if type(self.exclude_source) is not bool:
            raise ValueError("Sacrifice-power-loss exclude_source flag must be a boolean")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "penalty_life": self.penalty_life,
            "exclude_source": self.exclude_source,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> SacPowerLossOrPenaltySpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Sacrifice-power-loss spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Sacrifice-power-loss spec has invalid keys")
        return cls(
            controller=data["controller"],
            penalty_life=data["penalty_life"],
            exclude_source=data["exclude_source"],
        )


@dataclass(frozen=True, slots=True)
class SacPowerLossOrPenaltyResult:
    """Committed outcome of resolving one upkeep sacrifice-or-penalty instruction."""

    sacrificed_ref: str | None
    sacrificed_object_id: str | None
    sacrificed_logical_object_id: str | None
    owner: str | None
    destination: str | None
    lki_power: int | None
    opponent_life_loss_requested: int
    opponent_life_losses: tuple[tuple[str, int], ...]
    fallback_triggered: bool
    source_present: bool
    source_tapped: bool
    controller_penalty_life_requested: int
    controller_penalty_life_lost: int


def sac_power_loss_or_penalty_effect(
    *,
    penalty_life: int,
    controller: str = "$controller",
    exclude_source: bool = True,
) -> dict[str, Any]:
    """Build the closed effect dict for a sacrifice-or-penalty instruction."""
    spec = SacPowerLossOrPenaltySpec(
        penalty_life=penalty_life,
        controller=controller,
        exclude_source=exclude_source,
    )
    return {
        "op": "choose_objects",
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_sac_power_loss_or_penalty_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> SacPowerLossOrPenaltySpec:
    """Validate and decode one closed sacrifice-or-penalty effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Sacrifice-power-loss effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != "choose_objects"
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Sacrifice-power-loss effect has an invalid shape or version")
    spec = SacPowerLossOrPenaltySpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("Sacrifice-power-loss effect controller does not match expected controller")
    return spec


def sac_power_loss_or_penalty_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required capabilities when effects/schema match this owner exactly."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_sac_power_loss_or_penalty_effect(effects[0], expected_controller="$controller")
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
    if event != "step.begin" or active_zone != "battlefield":
        return False
    event_condition = getattr(program, "event_condition", None)
    if event_condition is None:
        return False
    return FrozenMap(thaw_value(event_condition)) == FrozenMap(controller_step_condition("upkeep"))


def sac_power_loss_or_penalty_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if CAPABILITY not in deps and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = sac_power_loss_or_penalty_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "Sacrifice-power-loss requires its exact untargeted battlefield upkeep trigger program"
        )
    return required


def clamped_life_loss(power: int) -> int:
    """CR 107.1b: negative effective power produces zero life loss."""
    if type(power) is not int:
        raise ValueError("Creature power must be an exact integer")
    return power if power > 0 else 0


def _card_effective_types(host: Any, card: Any) -> set[str]:
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        raise ValueError("Effective card characteristics must be a mapping")
    type_line = str(data.get("type_line") or "")
    card_types = host._type_parts(type_line)[0]
    return {str(t).casefold() for t in card_types}


def _resolve_source_identity(
    *,
    source_card: Any | None = None,
    source_object_id: str | None = None,
    source_logical_object_id: str | None = None,
) -> tuple[str | None, str | None, str | None]:
    if source_card is not None:
        oid = source_object_id if source_object_id is not None else getattr(source_card, "object_id", None)
        lid = (
            source_logical_object_id
            if source_logical_object_id is not None
            else getattr(source_card, "logical_object_id", None)
        )
        ref = getattr(source_card, "ref", None)
        return oid, lid, ref
    return source_object_id, source_logical_object_id, None


def _live_source_card(
    host: Any,
    *,
    source_object_id: str | None,
    source_logical_object_id: str | None,
) -> Any | None:
    if not source_object_id or not source_logical_object_id:
        return None
    card = host.state.cards.get(source_object_id)
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.logical_object_id != source_logical_object_id
    ):
        return None
    return card


def eligible_sac_power_loss_candidates(
    host: Any,
    *,
    actor: str,
    source_object_id: str | None = None,
    source_logical_object_id: str | None = None,
    exclude_source: bool = True,
) -> tuple[Any, ...]:
    """Return live battlefield creatures controlled by ``actor`` that can legally be sacrificed."""
    candidates: list[Any] = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != actor:
            continue
        if exclude_source:
            if source_logical_object_id and card.logical_object_id == source_logical_object_id:
                continue
            if source_object_id and card.object_id == source_object_id:
                continue
        if "creature" not in _card_effective_types(host, card):
            continue
        if sacrifice_is_prohibited(host.state, card):
            continue
        candidates.append(card)
    candidates.sort(key=lambda entry: (entry.ref, entry.object_id))
    return tuple(candidates)


def _apply_life_loss_batch(
    host: Any,
    losses: Sequence[tuple[str, int]],
    *,
    actor: str,
    source_ref: str | None,
    reason: str,
    life_replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
) -> tuple[tuple[str, int], ...]:
    """Commit simultaneous life losses via canonical life_change (internally calls apply_life_changes)."""
    from ..errors import GameRuleError
    from ..life_change import (
        LifeChangeError,
        LifeChangeRequest,
        commit_life_change_batch,
        prepare_life_change_batch,
        summarize_life_change_batch,
    )
    from ..semantic_runtime.life_replacements import collect_life_change_replacement_effects

    nonzero = tuple((seat, amount) for seat, amount in losses if amount > 0)
    if not nonzero:
        return tuple((seat, 0) for seat, _ in losses)
    event_prefix = f"life.effect:{host.state.revision}:{host.state.event_sequence + 1}"
    try:
        prepared = prepare_life_change_batch(
            host,
            tuple(
                LifeChangeRequest(
                    event_id=f"{event_prefix}:{idx}",
                    player=seat,
                    amount=-amount,
                    source=source_ref,
                    source_controller=actor,
                    cause=reason,
                )
                for idx, (seat, amount) in enumerate(nonzero)
            ),
            effects=collect_life_change_replacement_effects(host),
            selections=life_replacement_selections,
            require_all_selections=False,
            batch_id=f"replacement:{event_prefix}",
        )
        if prepared.pending is not None:
            raise GameRuleError("Life-loss replacement requires a pending choice")
        commit_life_change_batch(host, prepared)
        summary = summarize_life_change_batch(prepared)
    except LifeChangeError as exc:
        raise GameRuleError(str(exc)) from exc
    return tuple((seat, summary.for_player(seat).resolved_loss) for seat, _ in losses)


def _resolve_fallback_penalty(
    host: Any,
    spec: SacPowerLossOrPenaltySpec,
    *,
    actor: str,
    src_oid: str | None,
    src_lid: str | None,
    src_ref: str | None,
    reason: str,
    life_replacement_selections: Sequence[str | None | Mapping[str, Any]],
) -> SacPowerLossOrPenaltyResult:
    from ..errors import GameRuleError
    from ..tap_state import TapStateError, set_permanent_tapped

    live_source = _live_source_card(
        host,
        source_object_id=src_oid,
        source_logical_object_id=src_lid,
    )
    source_tapped = False
    effective_source_ref = src_ref
    if live_source is not None:
        effective_source_ref = live_source.ref or src_ref
        was_tapped = bool(live_source.tapped)
        try:
            set_permanent_tapped(
                host,
                live_source.ref,
                actor=actor,
                tapped=True,
                reason=reason,
                logical_object_id=live_source.logical_object_id,
                semantic_events=True,
                card=live_source,
            )
        except TapStateError as exc:
            raise GameRuleError(str(exc)) from exc
        source_tapped = not was_tapped and bool(live_source.tapped)
    applied = _apply_life_loss_batch(
        host,
        ((actor, spec.penalty_life),),
        actor=actor,
        source_ref=effective_source_ref,
        reason=reason,
        life_replacement_selections=life_replacement_selections,
    )
    penalty_lost = applied[0][1] if applied else 0
    return SacPowerLossOrPenaltyResult(
        sacrificed_ref=None,
        sacrificed_object_id=None,
        sacrificed_logical_object_id=None,
        owner=None,
        destination=None,
        lki_power=None,
        opponent_life_loss_requested=0,
        opponent_life_losses=(),
        fallback_triggered=True,
        source_present=live_source is not None,
        source_tapped=source_tapped,
        controller_penalty_life_requested=spec.penalty_life,
        controller_penalty_life_lost=penalty_lost,
    )


def _resolve_sacrifice_and_loss(
    host: Any,
    chosen: Any,
    *,
    actor: str,
    src_oid: str | None,
    src_lid: str | None,
    src_ref: str | None,
    reason: str,
    sacrifice_replacement_selections: Sequence[str | None | Mapping[str, Any]],
    life_replacement_selections: Sequence[str | None | Mapping[str, Any]],
) -> SacPowerLossOrPenaltyResult:
    from ..team import TeamLedger
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    # CR 608.2h / 400.7: capture effective Layer 7 power BEFORE the creature leaves the battlefield.
    lki_power = effective_creature_lki_power(host, chosen)
    loss_requested = clamped_life_loss(lki_power)
    chosen_ref = chosen.ref
    chosen_oid = chosen.object_id
    chosen_lid = chosen.logical_object_id
    chosen_owner = chosen.owner

    live_source_before = _live_source_card(
        host,
        source_object_id=src_oid,
        source_logical_object_id=src_lid,
    )
    effective_source_ref = (live_source_before.ref if live_source_before is not None else None) or src_ref

    moved = ZoneTransitionOwner(host).move_card(
        chosen_oid,
        "graveyard",
        controller=chosen_owner,
        reason=reason,
        semantic_events=True,
        transition_kind=ZoneTransitionKind.SACRIFICE,
        replacement_selections=sacrifice_replacement_selections,
    )

    ledger = TeamLedger.read(host.state)
    opponents = tuple(seat for seat in host.active_seats if ledger.are_opponents(actor, seat))
    opponent_losses = _apply_life_loss_batch(
        host,
        tuple((opp, loss_requested) for opp in opponents),
        actor=actor,
        source_ref=effective_source_ref,
        reason=reason,
        life_replacement_selections=life_replacement_selections,
    )

    live_source_after = _live_source_card(
        host,
        source_object_id=src_oid,
        source_logical_object_id=src_lid,
    )
    return SacPowerLossOrPenaltyResult(
        sacrificed_ref=chosen_ref,
        sacrificed_object_id=chosen_oid,
        sacrificed_logical_object_id=chosen_lid,
        owner=chosen_owner,
        destination=moved.zone,
        lki_power=lki_power,
        opponent_life_loss_requested=loss_requested,
        opponent_life_losses=opponent_losses,
        fallback_triggered=False,
        source_present=live_source_after is not None,
        source_tapped=False,
        controller_penalty_life_requested=0,
        controller_penalty_life_lost=0,
    )


def resolve_sac_power_loss_or_penalty(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    selected_ref: str | None = None,
    source_card: Any | None = None,
    source_object_id: str | None = None,
    source_logical_object_id: str | None = None,
    reason: str = OPERATION,
    sacrifice_replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
    life_replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
    stack_item: Any | None = None,
) -> SacPowerLossOrPenaltyResult:
    """Resolve one upkeep sacrifice-other-creature-for-opponent-life-loss or tap+life-loss penalty.

    Guarantees:
    - Wrong actor, invalid selection, and declining when a legal sacrifice exists fail closed
      with ``GameRuleError`` BEFORE any mutation.
    - Effective power is captured BEFORE the sacrifice (CR 608.2h / 400.7), including Layer 7 mods.
    - Negative effective power yields 0 life loss to each opponent (CR 107.1b).
    - Uses canonical ``ZoneTransitionOwner.move_card(..., transition_kind=ZoneTransitionKind.SACRIFICE)``
      so owner's graveyard and destination replacement effects (e.g. exile instead) are preserved.
    - Uses canonical ``prepare_life_change_batch`` / ``commit_life_change_batch`` (which executes
      ``life_state.apply_life_changes``) for multiplayer opponent life loss and controller penalty.
    - If no eligible creature can be sacrificed, taps the live source incarnation (skipping tap
      cleanly if it already left the battlefield) via ``set_permanent_tapped`` and the controller
      still loses ``penalty_life`` life.
    """
    from ..errors import GameRuleError

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Sacrifice-power-loss requires an active acting player")
    try:
        spec = parse_sac_power_loss_or_penalty_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve sacrifice-power-loss")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")

    src_oid, src_lid, src_ref = _resolve_source_identity(
        source_card=source_card,
        source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id,
    )
    if spec.exclude_source and (not src_oid or not src_lid):
        raise GameRuleError("Excluding source requires the source permanent identity")

    candidates = eligible_sac_power_loss_candidates(
        host,
        actor=actor,
        source_object_id=src_oid,
        source_logical_object_id=src_lid,
        exclude_source=spec.exclude_source,
    )
    if not candidates:
        if selected_ref is not None:
            raise GameRuleError("No eligible creature can be sacrificed")
        return _resolve_fallback_penalty(
            host,
            spec,
            actor=actor,
            src_oid=src_oid,
            src_lid=src_lid,
            src_ref=src_ref,
            reason=reason,
            life_replacement_selections=life_replacement_selections,
        )

    if selected_ref is None:
        raise GameRuleError("A creature must be sacrificed when an eligible creature is controlled")
    if type(selected_ref) is not str or not selected_ref:
        raise GameRuleError("Selected creature reference must be a nonempty string")
    chosen = {card.ref: card for card in candidates}.get(selected_ref)
    if chosen is None:
        raise GameRuleError("Selected permanent is not an eligible creature you control to sacrifice")
    return _resolve_sacrifice_and_loss(
        host,
        chosen,
        actor=actor,
        src_oid=src_oid,
        src_lid=src_lid,
        src_ref=src_ref,
        reason=reason,
        sacrifice_replacement_selections=sacrifice_replacement_selections,
        life_replacement_selections=life_replacement_selections,
    )


def _choice_candidates(query: Any, *, actor: str, exclude_ref: str | None) -> tuple[tuple[str, str], ...]:
    rows = query.objects(zones=("battlefield",), controller=actor)
    eligible: list[tuple[str, str]] = []
    for row in rows:
        if exclude_ref and row.ref == exclude_ref:
            continue
        if "creature" not in {str(t).casefold() for t in row.types}:
            continue
        eligible.append((row.ref, row.logical_object_id))
    return tuple(sorted(eligible))


def prepare_sac_power_loss_or_penalty(effect: Mapping[str, Any], context: Any) -> Any:
    """Offer the mandatory sacrifice choice, or dispatch the tap+life penalty fallback automatically."""
    from ..semantic_choices.model import (
        ObjectChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    try:
        spec = parse_sac_power_loss_or_penalty_effect(effect, expected_controller="$controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    source_oid = getattr(context.source, "object_id", None) if context.source is not None else None
    source_lid = getattr(context.source, "logical_object_id", None) if context.source is not None else None
    exclude_ref = context.source.zone_object_ref if (spec.exclude_source and context.source is not None) else None
    candidates = _choice_candidates(context.query, actor=context.actor, exclude_ref=exclude_ref)
    if not candidates:
        domain_effect = {
            "op": OPERATION,
            FIELD: VERSION,
            SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
            "selected_ref": None,
            "source_object_id": source_oid,
            "source_logical_object_id": source_lid,
        }
        return automatic_preparation(
            reason="no eligible creature to sacrifice; apply tap and life-loss penalty",
            intent=DomainEffectIntent(
                actor=context.actor,
                operation=OPERATION,
                effect=domain_effect,
                reason=context.stack_label,
            ),
        )
    return requested_preparation(
        prompt="Choose a creature you control to sacrifice.",
        choice=ObjectChoice(
            field_name="objects",
            legal_refs=tuple(ref for ref, _ in candidates),
            zones=("battlefield",),
            minimum=1,
            maximum=1,
            optional=False,
            controller_relation="actor",
            owner_relation="any",
        ),
        public_context=FrozenMap({"stack": context.stack_ref, "operation": effect["op"]}),
        continuation_effect=FrozenMap({
            **dict(effect),
            "_choice_actor": context.actor,
            "_stack_label": context.stack_label,
            "_source_object_id": source_oid,
            "_source_logical_object_id": source_lid,
            "_exclude_ref": exclude_ref,
            "_sacrifice_candidates": candidates,
        }),
    )


def complete_sac_power_loss_or_penalty(continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
    """Validate the player's sealed selection and emit the atomic domain resolution intent."""
    from ..semantic_choices.model import SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    expected_keys = {
        "op",
        FIELD,
        SPEC_FIELD,
        "_choice_actor",
        "_stack_label",
        "_source_object_id",
        "_source_logical_object_id",
        "_exclude_ref",
        "_sacrifice_candidates",
    }
    if set(effect) != expected_keys:
        raise SemanticChoiceError("Sacrifice-power-loss continuation is malformed")
    actor = effect["_choice_actor"]
    if actor not in query.active_seats:
        raise SemanticChoiceError("Sacrifice-power-loss actor is no longer active")
    parse_sac_power_loss_or_penalty_effect(
        {"op": effect["op"], FIELD: effect[FIELD], SPEC_FIELD: effect[SPEC_FIELD]},
        expected_controller="$controller",
    )
    current = _choice_candidates(query, actor=actor, exclude_ref=effect["_exclude_ref"])
    if thaw_value(effect["_sacrifice_candidates"]) != thaw_value(current):
        raise SemanticChoiceError("Sacrifice-power-loss candidates changed")
    selected = response.get("objects", ())
    legal = {ref for ref, _ in current}
    if (
        not isinstance(selected, (list, tuple))
        or len(selected) != 1
        or type(selected[0]) is not str
        or selected[0] not in legal
    ):
        raise SemanticChoiceError("Sacrifice-power-loss selection is outside its sealed bounds")
    domain_effect = {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
        "selected_ref": selected[0],
        "source_object_id": effect["_source_object_id"],
        "source_logical_object_id": effect["_source_logical_object_id"],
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
    "DEPENDENCIES",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "SacPowerLossOrPenaltyResult",
    "SacPowerLossOrPenaltySpec",
    "TEMPLATE",
    "VERSION",
    "clamped_life_loss",
    "complete_sac_power_loss_or_penalty",
    "eligible_sac_power_loss_candidates",
    "parse_sac_power_loss_or_penalty_effect",
    "prepare_sac_power_loss_or_penalty",
    "resolve_sac_power_loss_or_penalty",
    "sac_power_loss_or_penalty_effect",
    "sac_power_loss_or_penalty_node_capabilities",
    "sac_power_loss_or_penalty_runtime_dependencies",
]
