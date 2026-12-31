"""Neutral runtime and capability owner for optional subtype sacrifice reflexive triggers.

CR 113.7a, 205.3m, 400.7, 603.3, 603.12, 608.2f, 614.1a, 701.17a:
"When this creature enters, you may sacrifice up to <N> [other] <subtype>.
When you sacrifice one or more <subtype> this way, each opponent sacrifices
that many creatures of their choice."
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..creature_subtypes import canonical_creature_subtype
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key


FIELD = "subtype_sacrifice_reflexive_version"
VERSION = 1
SPEC_FIELD = "subtype_sacrifice_reflexive"
OPERATION = "subtype_sacrifice_reflexive"
REFLEXIVE_OPERATION = "subtype_sacrifice_reflexive_opponents"
CAPABILITY = "trigger.reflexive.optional_subtype_sacrifice_opponent_sacrifice"
MECHANIC = "optional-subtype-sacrifice-reflexive"
TEMPLATE = "optional-up-to-n-subtype-sacrifice-reflexive-v1"

DEPENDENCIES = (
    CAPABILITY,
    "trigger.reflexive.fixed_action_result",
    "choice.affected_player.fixed_sacrifice",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)

SUPPORTED_OPPONENT_TYPES = frozenset({("creature",)})
_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "subtype", "max_count", "exclude_source", "opponent_types"})


@dataclass(frozen=True, slots=True)
class SubtypeSacrificeReflexiveSpec:
    """Closed specification for optional up-to-N subtype sacrifice with reflexive opponent sacrifice."""

    controller: str = "$controller"
    subtype: str = "zombie"
    max_count: int = 3
    exclude_source: bool = False
    opponent_types: tuple[str, ...] = ("creature",)

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Subtype sacrifice reflexive controller must be a nonempty string")
        canonical = canonical_creature_subtype(self.subtype)
        if canonical is None or type(self.subtype) is not str:
            raise ValueError(f"Unsupported creature subtype for sacrifice reflexive trigger: {self.subtype!r}")
        object.__setattr__(self, "subtype", canonical)
        if type(self.max_count) is not int or self.max_count < 1:
            raise ValueError("Subtype sacrifice reflexive max_count must be a positive integer")
        if type(self.exclude_source) is not bool:
            raise ValueError("Subtype sacrifice reflexive exclude_source must be a boolean")
        if not isinstance(self.opponent_types, (list, tuple)) or any(
            type(value) is not str for value in self.opponent_types
        ):
            raise ValueError("Subtype sacrifice reflexive opponent_types must be a tuple of strings")
        normalized_types = tuple(value.casefold() for value in self.opponent_types)
        if normalized_types not in SUPPORTED_OPPONENT_TYPES:
            raise ValueError(
                f"Unsupported opponent sacrifice types: {self.opponent_types!r}"
            )
        object.__setattr__(self, "opponent_types", normalized_types)

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "subtype": self.subtype,
            "max_count": self.max_count,
            "exclude_source": self.exclude_source,
            "opponent_types": list(self.opponent_types),
        }

    @classmethod
    def from_dict(cls, raw: Any) -> SubtypeSacrificeReflexiveSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Subtype sacrifice reflexive spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Subtype sacrifice reflexive spec has invalid keys")
        return cls(
            controller=data["controller"],
            subtype=data["subtype"],
            max_count=data["max_count"],
            exclude_source=data["exclude_source"],
            opponent_types=(
                tuple(data["opponent_types"])
                if isinstance(data["opponent_types"], (list, tuple))
                else data["opponent_types"]
            ),
        )


@dataclass(frozen=True, slots=True)
class SubtypeSacrificeReflexiveResult:
    """Committed outcome of resolving the initial optional subtype sacrifice step."""

    sacrificed_refs: tuple[str, ...]
    sacrificed_count: int
    declined: bool
    no_eligible: bool
    reflexive_triggered: bool
    reflexive_stack_ref: str | None


@dataclass(frozen=True, slots=True)
class OpponentSacrificeResult:
    """Committed outcome of resolving the CR 603.12 reflexive opponent sacrifice step."""

    player_order: tuple[str, ...]
    sacrificed_by_seat: tuple[tuple[str, tuple[str, ...]], ...]
    total_sacrificed: int


def subtype_sacrifice_reflexive_effect(
    *,
    controller: str = "$controller",
    subtype: str = "zombie",
    max_count: int = 3,
    exclude_source: bool = False,
    opponent_types: Sequence[str] = ("creature",),
) -> dict[str, Any]:
    """Build the closed effect dict for an optional up-to-N subtype sacrifice reflexive trigger."""
    spec = SubtypeSacrificeReflexiveSpec(
        controller=controller,
        subtype=subtype,
        max_count=max_count,
        exclude_source=exclude_source,
        opponent_types=tuple(opponent_types),
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_subtype_sacrifice_reflexive_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> SubtypeSacrificeReflexiveSpec:
    """Validate and decode one closed subtype sacrifice reflexive effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Subtype sacrifice reflexive effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Subtype sacrifice reflexive effect has an invalid shape or version")
    spec = SubtypeSacrificeReflexiveSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("Subtype sacrifice reflexive controller does not match expected controller")
    return spec


def build_reflexive_opponent_sacrifice_effect(
    *,
    actor: str,
    count: int,
    opponent_types: Sequence[str] = ("creature",),
) -> dict[str, Any]:
    """Build the canonical untargeted APNAP opponent sacrifice effect for the reflexive trigger."""
    if type(actor) is not str or not actor.strip():
        raise ValueError("Reflexive opponent sacrifice requires a nonempty actor seat")
    if type(count) is not int or count < 1:
        raise ValueError("Reflexive opponent sacrifice count must be a positive integer")
    normalized_types = tuple(value.casefold() for value in opponent_types)
    if normalized_types not in SUPPORTED_OPPONENT_TYPES:
        raise ValueError(f"Unsupported opponent sacrifice types: {opponent_types!r}")
    predicate = ObjectQuerySpec(zones=("battlefield",), types_all=normalized_types)
    noun = "creature" if count == 1 else "creatures"
    return {
        "op": "choose_cards_apnap",
        "actor": actor,
        "players": "opponents",
        "zone": "battlefield",
        "predicate": predicate.to_dict(),
        "count": count,
        "then": "sacrifice",
        "prompt": f"Choose {count} {noun} to sacrifice.",
    }


def subtype_sacrifice_reflexive_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required capabilities when effects/schema match this owner exactly."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_subtype_sacrifice_reflexive_effect(effects[0], expected_controller="$controller")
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


def subtype_sacrifice_reflexive_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if CAPABILITY not in deps and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = subtype_sacrifice_reflexive_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "Subtype sacrifice reflexive requires its exact untargeted battlefield self-entry trigger program"
        )
    return required


def _card_effective_types_and_subtypes(host: Any, card: Any) -> tuple[set[str], set[str]]:
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        raise ValueError("Effective card characteristics must be a mapping")
    type_line = str(data.get("type_line") or "")
    card_types, subtypes, _supertypes = host._type_parts(type_line)
    return (
        {str(value).casefold() for value in card_types},
        {str(value).casefold() for value in subtypes},
    )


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


def _validate_distinct_refs(selected_refs: Any, *, field_name: str) -> tuple[str, ...]:
    from ..errors import GameRuleError

    if not isinstance(selected_refs, (list, tuple)):
        raise GameRuleError(f"{field_name} must be a list or tuple of object references")
    seen: set[str] = set()
    normalized: list[str] = []
    for ref in selected_refs:
        if type(ref) is not str or not ref:
            raise GameRuleError(f"{field_name} entries must be nonempty strings")
        if ref in seen:
            raise GameRuleError(f"{field_name} contains duplicate reference {ref!r}")
        seen.add(ref)
        normalized.append(ref)
    return tuple(normalized)


def eligible_subtype_sacrifice_candidates(
    host: Any,
    *,
    actor: str,
    subtype: str,
    source_object_id: str | None = None,
    source_logical_object_id: str | None = None,
    exclude_source: bool = False,
) -> tuple[Any, ...]:
    """Return live sacrifice-eligible battlefield permanents controlled by ``actor`` matching ``subtype``."""
    from ..sacrifice_prohibition_model import sacrifice_is_prohibited

    canonical = canonical_creature_subtype(subtype)
    if canonical is None:
        raise ValueError(f"Unsupported creature subtype: {subtype!r}")
    candidates: list[Any] = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != actor:
            continue
        if exclude_source:
            if source_logical_object_id and card.logical_object_id == source_logical_object_id:
                continue
            if source_object_id and card.object_id == source_object_id:
                continue
        if sacrifice_is_prohibited(host.state, card):
            continue
        _types, subtypes = _card_effective_types_and_subtypes(host, card)
        if canonical not in subtypes:
            continue
        candidates.append(card)
    candidates.sort(key=lambda entry: (entry.ref, entry.object_id))
    return tuple(candidates)


def eligible_opponent_sacrifice_candidates(
    host: Any,
    *,
    seat: str,
    opponent_types: Sequence[str] = ("creature",),
) -> tuple[Any, ...]:
    """Return live sacrifice-eligible battlefield permanents controlled by ``seat`` matching ``opponent_types``."""
    from ..sacrifice_prohibition_model import sacrifice_is_prohibited

    required = {value.casefold() for value in opponent_types}
    candidates: list[Any] = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != seat:
            continue
        if sacrifice_is_prohibited(host.state, card):
            continue
        types, _subtypes = _card_effective_types_and_subtypes(host, card)
        if not required.issubset(types):
            continue
        candidates.append(card)
    candidates.sort(key=lambda entry: (entry.ref, entry.object_id))
    return tuple(candidates)


def _enqueue_reflexive_opponent_sacrifice(
    host: Any,
    *,
    actor: str,
    count: int,
    spec: SubtypeSacrificeReflexiveSpec,
    source_object_id: str | None,
    source_logical_object_id: str | None,
    stack_item: Any | None,
    reason: str,
) -> str:
    from ..model import StackItem
    from ..trigger_processing import enqueue_trigger_batch

    reflexive_effect = build_reflexive_opponent_sacrifice_effect(
        actor=actor,
        count=count,
        opponent_types=spec.opponent_types,
    )
    context: dict[str, Any] = {
        "event": "trigger.reflexive",
        "sacrificed_count": count,
        "sacrificed_subtype": spec.subtype,
        "dynamic_effects": [reflexive_effect],
    }
    if stack_item is not None and getattr(stack_item, "ref", None):
        context["reflexive_parent"] = stack_item.ref
    if source_logical_object_id:
        context["source_logical_object_id"] = source_logical_object_id
    parent_label = getattr(stack_item, "label", None) or reason
    ref = host._next_ref("S")
    item = StackItem(
        stack_id=host._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=actor,
        label=f"{parent_label} \u2014 reflexive",
        source_object_id=source_object_id,
        visibility=list(host.seats),
        context=context,
    )
    enqueue_trigger_batch(host, [item])
    return item.ref


def resolve_subtype_sacrifice_reflexive(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    selected_refs: Sequence[str] = (),
    source_card: Any | None = None,
    source_object_id: str | None = None,
    source_logical_object_id: str | None = None,
    reason: str = OPERATION,
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
    stack_item: Any | None = None,
    queue_reflexive: bool = True,
) -> SubtypeSacrificeReflexiveResult:
    """Resolve the optional up-to-N subtype sacrifice and queue its CR 603.12 reflexive trigger.

    Guarantees:
    - Wrong actor, malformed effect, duplicate/excess refs, non-matching subtypes, wrong
      controller, prohibited sacrifices, or excluded source all fail closed with
      ``GameRuleError`` BEFORE any state mutation.
    - Declining or selecting 0 permanents (or having 0 eligible) does NOT sacrifice anything
      and does NOT queue a reflexive trigger on the stack.
    - Self is eligible when it matches ``subtype`` and ``exclude_source`` is False.
    - Selected permanents are sacrificed simultaneously via ``ZoneTransitionOwner`` with
      ``ZoneTransitionKind.SACRIFICE``, preserving destination replacements (CR 614.1a).
    - Reflexive trigger fires strictly on ``sacrificed_count >= 1`` (actual objects removed
      from the battlefield / changed incarnation), locking that exact count.
    """
    from ..errors import GameRuleError
    from ..zone_trigger_events import ZoneTransitionKind, uniform_transition_kind_map
    from ..zone_transitions import ZoneTransitionOwner

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Subtype sacrifice reflexive requires an active acting player")
    try:
        spec = parse_subtype_sacrifice_reflexive_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve subtype sacrifice reflexive")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")
    if type(queue_reflexive) is not bool:
        raise GameRuleError("queue_reflexive must be a boolean")

    src_oid, src_lid, _src_ref = _resolve_source_identity(
        source_card=source_card,
        source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id,
    )
    if spec.exclude_source and (not src_oid or not src_lid):
        raise GameRuleError("Excluding source requires the source permanent identity")

    chosen_refs = _validate_distinct_refs(selected_refs, field_name="selected_refs")
    if len(chosen_refs) > spec.max_count:
        raise GameRuleError(
            f"Cannot sacrifice more than {spec.max_count} {spec.subtype} permanent(s)"
        )

    candidates = eligible_subtype_sacrifice_candidates(
        host,
        actor=actor,
        subtype=spec.subtype,
        source_object_id=src_oid,
        source_logical_object_id=src_lid,
        exclude_source=spec.exclude_source,
    )
    if not chosen_refs:
        return SubtypeSacrificeReflexiveResult(
            sacrificed_refs=(),
            sacrificed_count=0,
            declined=bool(candidates),
            no_eligible=not candidates,
            reflexive_triggered=False,
            reflexive_stack_ref=None,
        )

    by_ref = {card.ref: card for card in candidates}
    chosen_cards: list[Any] = []
    for ref in chosen_refs:
        card = by_ref.get(ref)
        if card is None:
            raise GameRuleError(
                f"Selected permanent {ref!r} is not an eligible {spec.subtype} you control to sacrifice"
            )
        chosen_cards.append(card)

    origins = tuple((card.object_id, card.logical_object_id, card.ref) for card in chosen_cards)
    object_ids = tuple(oid for oid, _lid, _ref in origins)
    changes = tuple((oid, "graveyard") for oid in object_ids)
    ZoneTransitionOwner(host).move_cards_simultaneously(
        changes,
        reason=reason,
        transition_kinds=uniform_transition_kind_map(object_ids, ZoneTransitionKind.SACRIFICE),
        replacement_selections=replacement_selections,
    )

    actually_sacrificed: list[str] = []
    for oid, prior_lid, ref in origins:
        after = host.state.cards.get(oid)
        if after is None or after.zone != "battlefield" or after.logical_object_id != prior_lid:
            actually_sacrificed.append(ref)

    sacrificed_count = len(actually_sacrificed)
    if sacrificed_count == 0:
        return SubtypeSacrificeReflexiveResult(
            sacrificed_refs=(),
            sacrificed_count=0,
            declined=False,
            no_eligible=False,
            reflexive_triggered=False,
            reflexive_stack_ref=None,
        )

    reflexive_ref: str | None = None
    if queue_reflexive:
        reflexive_ref = _enqueue_reflexive_opponent_sacrifice(
            host,
            actor=actor,
            count=sacrificed_count,
            spec=spec,
            source_object_id=src_oid,
            source_logical_object_id=src_lid,
            stack_item=stack_item,
            reason=reason,
        )

    return SubtypeSacrificeReflexiveResult(
        sacrificed_refs=tuple(actually_sacrificed),
        sacrificed_count=sacrificed_count,
        declined=False,
        no_eligible=False,
        reflexive_triggered=True,
        reflexive_stack_ref=reflexive_ref,
    )


def resolve_opponent_creature_sacrifices(
    host: Any,
    *,
    actor: str,
    count: int,
    choices_by_seat: Mapping[str, Sequence[str]],
    opponent_types: Sequence[str] = ("creature",),
    reason: str = REFLEXIVE_OPERATION,
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
) -> OpponentSacrificeResult:
    """Resolve the CR 603.12 reflexive opponent sacrifices simultaneously in APNAP order.

    Each opponent sacrifices ``min(count, len(eligible_creatures))`` creatures of their choice.
    All choices are validated strictly before any mutation occurs, and all sacrifices commit
    simultaneously via ``ZoneTransitionOwner.move_cards_simultaneously``.
    """
    from ..errors import GameRuleError
    from ..zone_trigger_events import ZoneTransitionKind, uniform_transition_kind_map
    from ..zone_transitions import ZoneTransitionOwner

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Opponent sacrifice resolution requires an active controller")
    if type(count) is not int or count < 1:
        raise GameRuleError("Opponent sacrifice count must be a positive integer")
    if not isinstance(choices_by_seat, Mapping):
        raise GameRuleError("choices_by_seat must be a mapping from opponent seat to references")
    normalized_types = tuple(value.casefold() for value in opponent_types)
    if normalized_types not in SUPPORTED_OPPONENT_TYPES:
        raise GameRuleError(f"Unsupported opponent sacrifice types: {opponent_types!r}")

    opponents = tuple(seat for seat in host.apnap_order() if seat != actor)
    opponent_set = set(opponents)
    unexpected = set(choices_by_seat) - opponent_set
    if unexpected:
        raise GameRuleError(
            f"Opponent sacrifice choices contain non-opponent seat(s): {sorted(unexpected)}"
        )

    plan_by_seat: list[tuple[str, tuple[Any, ...]]] = []
    for seat in opponents:
        candidates = eligible_opponent_sacrifice_candidates(
            host,
            seat=seat,
            opponent_types=normalized_types,
        )
        required = min(count, len(candidates))
        raw_selection = choices_by_seat.get(seat, ())
        refs = _validate_distinct_refs(raw_selection, field_name=f"choices_by_seat[{seat!r}]")
        if len(refs) != required:
            raise GameRuleError(
                f"Opponent {seat!r} must sacrifice exactly {required} creature(s), got {len(refs)}"
            )
        by_ref = {card.ref: card for card in candidates}
        chosen_cards: list[Any] = []
        for ref in refs:
            card = by_ref.get(ref)
            if card is None:
                raise GameRuleError(
                    f"Reference {ref!r} is not an eligible creature controlled by {seat!r}"
                )
            chosen_cards.append(card)
        plan_by_seat.append((seat, tuple(chosen_cards)))

    all_origins = tuple(
        (seat, card.object_id, card.logical_object_id, card.ref)
        for seat, cards in plan_by_seat
        for card in cards
    )
    if not all_origins:
        return OpponentSacrificeResult(
            player_order=opponents,
            sacrificed_by_seat=tuple((seat, ()) for seat in opponents),
            total_sacrificed=0,
        )

    object_ids = tuple(oid for _seat, oid, _lid, _ref in all_origins)
    changes = tuple((oid, "graveyard") for oid in object_ids)
    ZoneTransitionOwner(host).move_cards_simultaneously(
        changes,
        reason=reason,
        transition_kinds=uniform_transition_kind_map(object_ids, ZoneTransitionKind.SACRIFICE),
        replacement_selections=replacement_selections,
    )

    sacrificed_map: dict[str, list[str]] = {seat: [] for seat in opponents}
    for seat, oid, prior_lid, ref in all_origins:
        after = host.state.cards.get(oid)
        if after is None or after.zone != "battlefield" or after.logical_object_id != prior_lid:
            sacrificed_map[seat].append(ref)

    return OpponentSacrificeResult(
        player_order=opponents,
        sacrificed_by_seat=tuple((seat, tuple(sacrificed_map[seat])) for seat in opponents),
        total_sacrificed=sum(len(refs) for refs in sacrificed_map.values()),
    )


def _choice_candidates(
    query: Any,
    *,
    actor: str,
    subtype: str,
    exclude_ref: str | None,
) -> tuple[tuple[str, str], ...]:
    canonical = canonical_creature_subtype(subtype)
    if canonical is None:
        return ()
    rows = query.objects(zones=("battlefield",), controller=actor)
    eligible: list[tuple[str, str]] = []
    for row in rows:
        if exclude_ref and row.ref == exclude_ref:
            continue
        subtypes = {str(value).casefold() for value in getattr(row, "subtypes", ())}
        if canonical not in subtypes:
            continue
        eligible.append((row.ref, row.logical_object_id))
    return tuple(sorted(eligible))


def prepare_subtype_sacrifice_reflexive(effect: Mapping[str, Any], context: Any) -> Any:
    """Offer the optional up-to-N controlled subtype sacrifice choice."""
    from ..semantic_choices.model import (
        ObjectChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    try:
        spec = parse_subtype_sacrifice_reflexive_effect(effect, expected_controller="$controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    exclude_ref = (
        context.source.zone_object_ref
        if (spec.exclude_source and context.source is not None)
        else None
    )
    candidates = _choice_candidates(
        context.query,
        actor=context.actor,
        subtype=spec.subtype,
        exclude_ref=exclude_ref,
    )
    if not candidates:
        return automatic_preparation(
            continuation_effect=FrozenMap(dict(effect)),
            reason=f"no eligible {spec.subtype} to sacrifice",
        )
    maximum = min(spec.max_count, len(candidates))
    return requested_preparation(
        prompt=f"Choose up to {maximum} {spec.subtype} permanent(s) you control to sacrifice.",
        choice=ObjectChoice(
            field_name="objects",
            legal_refs=tuple(ref for ref, _ in candidates),
            zones=("battlefield",),
            minimum=0,
            maximum=maximum,
            optional=True,
            controller_relation="actor",
            owner_relation="any",
        ),
        public_context=FrozenMap({"stack": context.stack_ref, "operation": effect["op"]}),
        continuation_effect=FrozenMap({
            **dict(effect),
            "_choice_actor": context.actor,
            "_stack_label": context.stack_label,
            "_source_object_id": getattr(context.source, "object_id", None) if context.source is not None else None,
            "_source_logical_object_id": (
                getattr(context.source, "logical_object_id", None) if context.source is not None else None
            ),
            "_exclude_ref": exclude_ref,
            "_sacrifice_candidates": candidates,
        }),
    )


def complete_subtype_sacrifice_reflexive(
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the player's sealed selection and emit the atomic domain resolution intent."""
    from ..semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError, intent_completion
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
        raise SemanticChoiceError("Subtype sacrifice reflexive continuation is malformed")
    actor = effect["_choice_actor"]
    if actor not in query.active_seats:
        raise SemanticChoiceError("Subtype sacrifice reflexive actor is no longer active")
    spec = parse_subtype_sacrifice_reflexive_effect(
        {"op": effect["op"], FIELD: effect[FIELD], SPEC_FIELD: effect[SPEC_FIELD]},
        expected_controller="$controller",
    )
    current = _choice_candidates(
        query,
        actor=actor,
        subtype=spec.subtype,
        exclude_ref=effect["_exclude_ref"],
    )
    if thaw_value(effect["_sacrifice_candidates"]) != thaw_value(current):
        raise SemanticChoiceError("Subtype sacrifice reflexive candidates changed")
    selected = response.get("objects", ())
    legal = {ref for ref, _ in current}
    maximum = min(spec.max_count, len(current))
    if (
        not isinstance(selected, (list, tuple))
        or not 0 <= len(selected) <= maximum
        or any(type(ref) is not str or ref not in legal for ref in selected)
        or len(set(selected)) != len(selected)
    ):
        raise SemanticChoiceError("Subtype sacrifice reflexive selection is outside its sealed bounds")
    if not selected:
        return SemanticChoiceCompletion()
    domain_effect = {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
        "selected_refs": list(selected),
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
    "OpponentSacrificeResult",
    "REFLEXIVE_OPERATION",
    "SPEC_FIELD",
    "SUPPORTED_OPPONENT_TYPES",
    "SubtypeSacrificeReflexiveResult",
    "SubtypeSacrificeReflexiveSpec",
    "TEMPLATE",
    "VERSION",
    "build_reflexive_opponent_sacrifice_effect",
    "complete_subtype_sacrifice_reflexive",
    "eligible_opponent_sacrifice_candidates",
    "eligible_subtype_sacrifice_candidates",
    "parse_subtype_sacrifice_reflexive_effect",
    "prepare_subtype_sacrifice_reflexive",
    "resolve_opponent_creature_sacrifices",
    "resolve_subtype_sacrifice_reflexive",
    "subtype_sacrifice_reflexive_effect",
    "subtype_sacrifice_reflexive_node_capabilities",
    "subtype_sacrifice_reflexive_runtime_dependencies",
]
