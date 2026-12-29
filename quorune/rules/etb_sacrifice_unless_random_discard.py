"""Neutral runtime and capability owner for ETB sacrifice-unless-random-discard triggers.

CR 118.12, 400.7, 603.3, 608.2g, 614.1a, 701.9, 701.17a:
"When this creature enters, sacrifice it unless you discard <N> card(s) at random."

Reuses existing owners only (zero new capabilities):
- ``quorune.random_discard`` (``zone.discard.fixed_random``)
- ``permanent.sacrifice.fixed_source`` / ``choice.affected_player.fixed_sacrifice``
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..random_discard import (
    RANDOM_DISCARD_CAPABILITY,
    RANDOM_DISCARD_MECHANIC,
    RandomDiscardIntent,
    resolve_random_discard,
)
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key


FIELD = "etb_sacrifice_unless_random_discard_version"
VERSION = 1
SPEC_FIELD = "etb_sacrifice_unless_random_discard"
OPERATION = "etb_sacrifice_unless_random_discard"
MECHANIC = "etb-sacrifice-unless-random-discard"
TEMPLATE = "etb-sacrifice-unless-random-discard-v1"

DEPENDENCIES = (
    RANDOM_DISCARD_CAPABILITY,
    "permanent.sacrifice.fixed_source",
    "choice.affected_player.fixed_sacrifice",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "discard_count"})


@dataclass(frozen=True, slots=True)
class EtbSacrificeUnlessRandomDiscardSpec:
    """Closed specification for sacrificing the entering source unless discarding N cards at random."""

    controller: str = "$controller"
    discard_count: int = 1

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("ETB sacrifice-unless-random-discard controller must be a nonempty string")
        if type(self.discard_count) is not int or not 1 <= self.discard_count <= 4:
            raise ValueError("ETB sacrifice-unless-random-discard discard_count must be an integer from 1 to 4")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "discard_count": self.discard_count,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> EtbSacrificeUnlessRandomDiscardSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("ETB sacrifice-unless-random-discard spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("ETB sacrifice-unless-random-discard spec has invalid keys")
        return cls(
            controller=data["controller"],
            discard_count=data["discard_count"],
        )


@dataclass(frozen=True, slots=True)
class EtbSacrificeUnlessRandomDiscardResult:
    """Committed outcome of resolving a sacrifice-unless-random-discard trigger."""

    chose_discard: bool
    discarded_refs: tuple[str, ...]
    discarded_count: int
    sacrificed: bool
    sacrificed_ref: str | None
    source_already_left: bool
    empty_hand: bool


def etb_sacrifice_unless_random_discard_effect(
    *,
    controller: str = "$controller",
    discard_count: int = 1,
) -> dict[str, Any]:
    """Build the closed effect dict for an ETB sacrifice-unless-random-discard trigger."""
    spec = EtbSacrificeUnlessRandomDiscardSpec(
        controller=controller,
        discard_count=discard_count,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_etb_sacrifice_unless_random_discard_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> EtbSacrificeUnlessRandomDiscardSpec:
    """Validate and decode one closed ETB sacrifice-unless-random-discard effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("ETB sacrifice-unless-random-discard effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("ETB sacrifice-unless-random-discard effect has an invalid shape or version")
    spec = EtbSacrificeUnlessRandomDiscardSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("ETB sacrifice-unless-random-discard controller does not match expected controller")
    return spec


def etb_sacrifice_unless_random_discard_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required existing capabilities when effects/schema match this owner exactly."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_etb_sacrifice_unless_random_discard_effect(effects[0], expected_controller="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def _program_shape_valid(program: Any) -> bool:
    if (
        getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "event_condition", None) is not None
        or getattr(program, "handlers", ())
    ):
        return False
    return (
        getattr(program, "event", None) == "permanent.enter.self"
        and getattr(program, "active_zone", None) == "battlefield"
    )


def etb_sacrifice_unless_random_discard_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = etb_sacrifice_unless_random_discard_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "ETB sacrifice-unless-random-discard requires its exact untargeted battlefield self-entry trigger program"
        )
    return required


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


def _player_hand_count(host: Any, seat: str) -> int:
    return sum(
        1
        for card in host.state.cards.values()
        if card.zone == "hand" and card.owner == seat
    )


def _find_live_source(
    host: Any,
    *,
    actor: str,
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
        or card.controller != actor
    ):
        return None
    return card


def _validate_sacrifice_unless_inputs(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    choose_discard: bool,
    stack_item: Any | None,
) -> EtbSacrificeUnlessRandomDiscardSpec:
    from ..errors import GameRuleError

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("ETB sacrifice-unless-random-discard requires an active acting player")
    try:
        spec = parse_etb_sacrifice_unless_random_discard_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve ETB sacrifice-unless-random-discard")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")
    if type(choose_discard) is not bool:
        raise GameRuleError("choose_discard must be a boolean")
    return spec


def _resolve_discard_branch(
    host: Any,
    *,
    actor: str,
    spec: EtbSacrificeUnlessRandomDiscardSpec,
    src_oid: str | None,
    src_lid: str | None,
    randomization_key: str | None,
    reason: str,
    replacement_selections: Sequence[str | None | Mapping[str, Any]],
    stack_item: Any | None,
) -> EtbSacrificeUnlessRandomDiscardResult:
    from ..zone_trigger_events import ZoneTransitionKind, uniform_transition_kind_map
    from ..zone_transitions import ZoneTransitionOwner

    key = randomization_key
    if not key:
        if stack_item is not None and getattr(stack_item, "ref", None):
            key = f"{OPERATION}:{stack_item.ref}"
        elif src_lid:
            key = f"{OPERATION}:{src_lid}"
        else:
            key = f"{OPERATION}:{actor}:{reason}"
    intent = RandomDiscardIntent(
        actor=actor,
        players=(actor,),
        count=spec.discard_count,
        randomization_key=key,
        reason=reason,
        replacement_selections=tuple(replacement_selections),
    )

    def _commit_discard(refs: tuple[str, ...]) -> tuple[str, ...]:
        by_ref = {
            card.ref: card
            for card in host.state.cards.values()
            if card.zone == "hand" and card.owner == actor
        }
        object_ids = tuple(by_ref[ref].object_id for ref in refs)
        changes = tuple((oid, "graveyard") for oid in object_ids)
        ZoneTransitionOwner(host).move_cards_simultaneously(
            changes,
            reason=reason,
            transition_kinds=uniform_transition_kind_map(object_ids, ZoneTransitionKind.DISCARD),
            replacement_selections=replacement_selections,
        )
        return refs

    discarded = tuple(resolve_random_discard(host, intent, commit_batch=_commit_discard))
    return EtbSacrificeUnlessRandomDiscardResult(
        chose_discard=True,
        discarded_refs=discarded,
        discarded_count=len(discarded),
        sacrificed=False,
        sacrificed_ref=None,
        source_already_left=_find_live_source(
            host,
            actor=actor,
            source_object_id=src_oid,
            source_logical_object_id=src_lid,
        ) is None,
        empty_hand=False,
    )


def _resolve_sacrifice_branch(
    host: Any,
    *,
    actor: str,
    src_oid: str | None,
    src_lid: str | None,
    cannot_discard: bool,
    reason: str,
    replacement_selections: Sequence[str | None | Mapping[str, Any]],
) -> EtbSacrificeUnlessRandomDiscardResult:
    from ..sacrifice_prohibition_model import sacrifice_is_prohibited
    from ..zone_trigger_events import ZoneTransitionKind, uniform_transition_kind_map
    from ..zone_transitions import ZoneTransitionOwner

    live_source = _find_live_source(
        host,
        actor=actor,
        source_object_id=src_oid,
        source_logical_object_id=src_lid,
    )
    if live_source is None:
        return EtbSacrificeUnlessRandomDiscardResult(
            chose_discard=False,
            discarded_refs=(),
            discarded_count=0,
            sacrificed=False,
            sacrificed_ref=None,
            source_already_left=True,
            empty_hand=cannot_discard,
        )
    if sacrifice_is_prohibited(host.state, live_source):
        return EtbSacrificeUnlessRandomDiscardResult(
            chose_discard=False,
            discarded_refs=(),
            discarded_count=0,
            sacrificed=False,
            sacrificed_ref=None,
            source_already_left=False,
            empty_hand=cannot_discard,
        )
    prior_oid = live_source.object_id
    prior_lid = live_source.logical_object_id
    prior_ref = live_source.ref
    ZoneTransitionOwner(host).move_cards_simultaneously(
        ((prior_oid, "graveyard"),),
        reason=reason,
        transition_kinds=uniform_transition_kind_map((prior_oid,), ZoneTransitionKind.SACRIFICE),
        replacement_selections=replacement_selections,
    )
    after = host.state.cards.get(prior_oid)
    actually_sacrificed = (
        after is None or after.zone != "battlefield" or after.logical_object_id != prior_lid
    )
    return EtbSacrificeUnlessRandomDiscardResult(
        chose_discard=False,
        discarded_refs=(),
        discarded_count=0,
        sacrificed=actually_sacrificed,
        sacrificed_ref=prior_ref if actually_sacrificed else None,
        source_already_left=False,
        empty_hand=cannot_discard,
    )


def resolve_etb_sacrifice_unless_random_discard(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    choose_discard: bool,
    source_card: Any | None = None,
    source_object_id: str | None = None,
    source_logical_object_id: str | None = None,
    randomization_key: str | None = None,
    reason: str = OPERATION,
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
    stack_item: Any | None = None,
) -> EtbSacrificeUnlessRandomDiscardResult:
    """Resolve an ETB 'sacrifice it unless you discard N card(s) at random' trigger.

    Guarantees:
    - Wrong actor, malformed effect, mismatched controller, or impossible discard choice
      (hand smaller than ``discard_count`` with ``choose_discard=True``) fail closed with
      ``GameRuleError`` BEFORE any state mutation.
    - When ``choose_discard=True``, delegates directly to ``quorune.random_discard.resolve_random_discard``
      and moves the sampled cards via ``ZoneTransitionOwner`` with ``ZoneTransitionKind.DISCARD``.
      The entering permanent stays on the battlefield.
    - When ``choose_discard=False``, sacrifices the original entering permanent incarnation
      (matching both ``object_id`` and ``logical_object_id``) via ``ZoneTransitionOwner`` with
      ``ZoneTransitionKind.SACRIFICE``. If the source already left the battlefield or changed
      controller/incarnation, no permanent is sacrificed (``source_already_left=True``).
    - Prohibited sacrifices prevent sacrificing without erroring out.
    """
    from ..errors import GameRuleError

    spec = _validate_sacrifice_unless_inputs(
        host, effect, actor=actor, choose_discard=choose_discard, stack_item=stack_item
    )
    src_oid, src_lid = _resolve_source_identity(
        source_card=source_card,
        source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id,
    )
    hand_count = _player_hand_count(host, actor)
    cannot_discard = hand_count < spec.discard_count
    if choose_discard:
        if cannot_discard:
            raise GameRuleError(
                f"Cannot choose to discard {spec.discard_count} card(s) at random with only {hand_count} card(s) in hand"
            )
        return _resolve_discard_branch(
            host,
            actor=actor,
            spec=spec,
            src_oid=src_oid,
            src_lid=src_lid,
            randomization_key=randomization_key,
            reason=reason,
            replacement_selections=replacement_selections,
            stack_item=stack_item,
        )
    return _resolve_sacrifice_branch(
        host,
        actor=actor,
        src_oid=src_oid,
        src_lid=src_lid,
        cannot_discard=cannot_discard,
        reason=reason,
        replacement_selections=replacement_selections,
    )


def prepare_etb_sacrifice_unless_random_discard(effect: Mapping[str, Any], context: Any) -> Any:
    """Offer the binary discard-at-random vs sacrifice choice without leaking hand contents."""
    from ..semantic_choices.model import (
        ScalarChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    try:
        spec = parse_etb_sacrifice_unless_random_discard_effect(effect)
        if spec.controller not in {"$controller", context.actor}:
            raise ValueError("ETB sacrifice-unless-random-discard controller does not match expected controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    source = getattr(context, "source", None)
    src_oid = getattr(context, "source_object_id", None) or (getattr(source, "object_id", None) if source is not None else None)
    src_lid = getattr(context, "source_logical_object_id", None) or (getattr(source, "logical_object_id", None) if source is not None else None)
    hand_rows = context.query.objects(zones=("hand",), owner=context.actor)
    if len(hand_rows) < spec.discard_count:
        return automatic_preparation(
            reason="insufficient cards in hand to discard at random",
            intent=DomainEffectIntent(
                actor=context.actor,
                operation=OPERATION,
                effect={
                    "op": OPERATION,
                    FIELD: VERSION,
                    SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
                    "choose_discard": False,
                    "source_object_id": src_oid,
                    "source_logical_object_id": src_lid,
                },
                reason=context.stack_label,
            ),
        )
    noun = "card" if spec.discard_count == 1 else "cards"
    return requested_preparation(
        prompt=f"Discard {spec.discard_count} {noun} at random to avoid sacrificing this permanent?",
        choice=ScalarChoice(
            field_name="choose_discard",
            legal_values=(True, False),
            value_type="boolean",
        ),
        public_context=FrozenMap({"stack": context.stack_ref, "operation": effect["op"]}),
        continuation_effect=FrozenMap({
            **dict(effect),
            "_choice_actor": context.actor,
            "_stack_label": context.stack_label,
            "_source_object_id": src_oid,
            "_source_logical_object_id": src_lid,
        }),
    )


def complete_etb_sacrifice_unless_random_discard(
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the boolean response and emit the atomic domain resolution intent."""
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
    }
    if set(effect) != expected_keys:
        raise SemanticChoiceError("ETB sacrifice-unless-random-discard continuation is malformed")
    actor = effect["_choice_actor"]
    if actor not in query.active_seats:
        raise SemanticChoiceError("ETB sacrifice-unless-random-discard actor is no longer active")
    spec = parse_etb_sacrifice_unless_random_discard_effect(
        {"op": effect["op"], FIELD: effect[FIELD], SPEC_FIELD: effect[SPEC_FIELD]},
    )
    if spec.controller not in {"$controller", actor}:
        raise SemanticChoiceError("ETB sacrifice-unless-random-discard controller does not match expected controller")
    choose_discard = response.get("choose_discard")
    if type(choose_discard) is not bool:
        raise SemanticChoiceError("choose_discard must be a boolean")
    if choose_discard:
        hand_rows = query.objects(zones=("hand",), owner=actor)
        if len(hand_rows) < spec.discard_count:
            raise SemanticChoiceError("Insufficient cards in hand to discard at random")
    domain_effect = {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
        "choose_discard": choose_discard,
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
    "DEPENDENCIES",
    "EtbSacrificeUnlessRandomDiscardResult",
    "EtbSacrificeUnlessRandomDiscardSpec",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "TEMPLATE",
    "VERSION",
    "complete_etb_sacrifice_unless_random_discard",
    "etb_sacrifice_unless_random_discard_effect",
    "etb_sacrifice_unless_random_discard_node_capabilities",
    "etb_sacrifice_unless_random_discard_runtime_dependencies",
    "parse_etb_sacrifice_unless_random_discard_effect",
    "prepare_etb_sacrifice_unless_random_discard",
    "resolve_etb_sacrifice_unless_random_discard",
]
