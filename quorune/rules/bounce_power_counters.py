"""Neutral runtime and capability helper for untargeted bounce + LKI power counters.

CR 107.1b, 109.5, 110.2, 400.3, 400.7, 603.5, 608.2c, 608.2h, 614.1a:
"At the beginning of your end step, you may return another creature you control
to its owner's hand, then put a number of +1/+1 counters equal to that
creature's power on this creature."
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key


FIELD = "bounce_power_counters_version"
VERSION = 1
SPEC_FIELD = "bounce_power_counters"
OPERATION = "bounce_power_counters"
CAPABILITY = "choice.controller.bounce_creature_lki_power_counters"
MECHANIC = "bounce-creature-lki-power-counters"
TEMPLATE = "optional-bounce-another-creature-lki-power-counters-v1"

DEPENDENCIES = (
    CAPABILITY,
    "permanent.return.owner_hand",
    "counter.producer.fixed_effect",
    "counter.placement.quantity_replacement",
    "zone.change.destination_replacement",
)

SUPPORTED_COUNTER_NAMES = frozenset({"+1/+1"})
_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "optional", "exclude_source", "counter_name"})


@dataclass(frozen=True, slots=True)
class BouncePowerCountersSpec:
    """Closed specification for bouncing one controlled creature and placing LKI power counters."""

    controller: str = "$controller"
    optional: bool = True
    exclude_source: bool = True
    counter_name: str = "+1/+1"

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Bounce-power-counters controller must be a nonempty string")
        if type(self.optional) is not bool:
            raise ValueError("Bounce-power-counters optional flag must be a boolean")
        if type(self.exclude_source) is not bool:
            raise ValueError("Bounce-power-counters exclude_source flag must be a boolean")
        if type(self.counter_name) is not str or self.counter_name not in SUPPORTED_COUNTER_NAMES:
            raise ValueError(
                f"Unsupported counter type for bounce-power-counters: {self.counter_name!r}"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "optional": self.optional,
            "exclude_source": self.exclude_source,
            "counter_name": self.counter_name,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> BouncePowerCountersSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Bounce-power-counters spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Bounce-power-counters spec has invalid keys")
        return cls(
            controller=data["controller"],
            optional=data["optional"],
            exclude_source=data["exclude_source"],
            counter_name=data["counter_name"],
        )


@dataclass(frozen=True, slots=True)
class BouncePowerCountersResult:
    """Committed outcome of resolving one bounce-power-counters instruction."""

    bounced_ref: str | None
    object_id: str | None
    logical_object_id: str | None
    owner: str | None
    origin_controller: str | None
    destination: str | None
    returned_to_hand: bool
    lki_power: int | None
    counters_requested: int
    counters_placed: int
    declined: bool
    no_eligible: bool
    source_present: bool


def bounce_power_counters_effect(
    *,
    controller: str = "$controller",
    optional: bool = True,
    exclude_source: bool = True,
    counter_name: str = "+1/+1",
) -> dict[str, Any]:
    """Build the closed effect dict for a bounce-power-counters instruction."""
    spec = BouncePowerCountersSpec(
        controller=controller,
        optional=optional,
        exclude_source=exclude_source,
        counter_name=counter_name,
    )
    return {
        "op": "choose_objects",
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_bounce_power_counters_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> BouncePowerCountersSpec:
    """Validate and decode one closed bounce-power-counters effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Bounce-power-counters effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != "choose_objects"
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Bounce-power-counters effect has an invalid shape or version")
    spec = BouncePowerCountersSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("Bounce-power-counters effect controller does not match expected controller")
    return spec


def bounce_power_counters_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required capabilities when effects/schema match this owner exactly."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_bounce_power_counters_effect(effects[0], expected_controller="$controller")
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
    return event == "step.begin" and active_zone == "battlefield"


def bounce_power_counters_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if CAPABILITY not in deps and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = bounce_power_counters_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "Bounce-power-counters requires its exact untargeted battlefield step trigger program"
        )
    return required


def clamped_counter_amount(power: int) -> int:
    """CR 107.1b: negative effective power produces zero +1/+1 counters."""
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


def effective_creature_lki_power(host: Any, card: Any) -> int:
    """Evaluate a battlefield creature's current effective power (including Layer 7 buffs/debuffs)."""
    from ..errors import GameRuleError

    try:
        card_types = _card_effective_types(host, card)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise GameRuleError("Could not evaluate chosen permanent's effective types") from exc
    if "creature" not in card_types:
        raise GameRuleError("Chosen permanent is not a creature")
    try:
        power = host._numeric_stat(card.object_id, "power")
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise GameRuleError("Could not evaluate chosen creature's effective power") from exc
    if type(power) is not int:
        raise GameRuleError("Chosen creature's effective power must be an exact integer")
    return power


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


def eligible_bounce_power_counter_candidates(
    host: Any,
    *,
    actor: str,
    source_object_id: str | None = None,
    source_logical_object_id: str | None = None,
    exclude_source: bool = True,
) -> tuple[Any, ...]:
    """Return live battlefield creatures controlled by ``actor`` (optionally excluding source)."""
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
        candidates.append(card)
    candidates.sort(key=lambda entry: (entry.ref, entry.object_id))
    return tuple(candidates)


def resolve_bounce_power_counters(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    selected_ref: str | None = None,
    source_card: Any | None = None,
    source_object_id: str | None = None,
    source_logical_object_id: str | None = None,
    reason: str = OPERATION,
    return_replacement_selections: Sequence[str | Mapping[str, Any]] = (),
    counter_replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
    stack_item: Any | None = None,
) -> BouncePowerCountersResult:
    """Resolve one optional/mandatory bounce-another-creature + LKI power counters effect.

    Guarantees:
    - Wrong actor and invalid selections fail closed with ``GameRuleError`` BEFORE any mutation.
    - No eligible creature -> clean no-op.
    - Decline (when ``optional=True``) -> clean no-op (no bounce, no counters).
    - Effective power is captured BEFORE bounce (CR 608.2h / 400.7), including Layer 7 buffs/debuffs.
    - Negative effective power yields 0 counters (CR 107.1b).
    - Uses canonical ``return_permanent_to_owner_hand`` (preserves owner's hand in multiplayer
      and destination replacement effects).
    - Uses canonical ``place_counters`` (preserves all counter placement replacement effects).
    - If source already left the battlefield (or changed incarnation), bounce still executes
      and the counters step is a clean no-op.
    """
    from ..counter_placement import CounterPlacementError, CounterPlacementRequest, place_counters
    from ..errors import GameRuleError
    from ..return_to_hand import ReturnToHandError, return_permanent_to_owner_hand

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Bounce-power-counters requires an active acting player")

    try:
        spec = parse_bounce_power_counters_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve bounce-power-counters")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")

    src_oid, src_lid, src_ref = _resolve_source_identity(
        source_card=source_card,
        source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id,
    )
    if spec.exclude_source and (not src_oid or not src_lid):
        raise GameRuleError("Excluding source requires the source permanent identity")

    source_live_before = _live_source_card(
        host,
        source_object_id=src_oid,
        source_logical_object_id=src_lid,
    )
    candidates = eligible_bounce_power_counter_candidates(
        host,
        actor=actor,
        source_object_id=src_oid,
        source_logical_object_id=src_lid,
        exclude_source=spec.exclude_source,
    )
    if not candidates:
        return BouncePowerCountersResult(
            bounced_ref=None,
            object_id=None,
            logical_object_id=None,
            owner=None,
            origin_controller=None,
            destination=None,
            returned_to_hand=False,
            lki_power=None,
            counters_requested=0,
            counters_placed=0,
            declined=False,
            no_eligible=True,
            source_present=source_live_before is not None,
        )

    if selected_ref is None:
        if not spec.optional:
            raise GameRuleError("Mandatory bounce-power-counters cannot be declined when a creature is eligible")
        return BouncePowerCountersResult(
            bounced_ref=None,
            object_id=None,
            logical_object_id=None,
            owner=None,
            origin_controller=None,
            destination=None,
            returned_to_hand=False,
            lki_power=None,
            counters_requested=0,
            counters_placed=0,
            declined=True,
            no_eligible=False,
            source_present=source_live_before is not None,
        )

    if type(selected_ref) is not str or not selected_ref:
        raise GameRuleError("Selected creature reference must be a nonempty string")
    by_ref = {card.ref: card for card in candidates}
    chosen = by_ref.get(selected_ref)
    if chosen is None:
        raise GameRuleError("Selected permanent is not an eligible creature you control to return")

    # CR 608.2h / 400.7: capture effective power BEFORE the creature leaves the battlefield.
    lki_power = effective_creature_lki_power(host, chosen)
    counters_requested = clamped_counter_amount(lki_power)

    # Canonical owner-hand return (multiplayer owner's hand + destination replacements).
    try:
        returned = return_permanent_to_owner_hand(
            host,
            chosen.ref,
            actor=actor,
            reason=reason,
            replacement_selections=return_replacement_selections,
        )
    except ReturnToHandError as exc:
        raise GameRuleError(str(exc)) from exc

    # Re-check source incarnation after bounce; if source already left, counters step is a clean no-op.
    source_live_after = _live_source_card(
        host,
        source_object_id=src_oid,
        source_logical_object_id=src_lid,
    )
    counters_placed = 0
    if source_live_after is not None and counters_requested > 0:
        effective_source_ref = source_live_after.ref or src_ref
        try:
            results = place_counters(
                host,
                (
                    CounterPlacementRequest(
                        subject_kind="permanent",
                        subject_id=source_live_after.object_id,
                        counter_name=spec.counter_name,
                        amount=counters_requested,
                        placing_player=actor,
                        source_ref=effective_source_ref,
                        effect_generated=True,
                    ),
                ),
                selections=counter_replacement_selections,
                reason=reason,
            )
        except CounterPlacementError as exc:
            raise GameRuleError(str(exc)) from exc
        counters_placed = sum(result.placed for result in results)

    return BouncePowerCountersResult(
        bounced_ref=returned.object_ref,
        object_id=returned.object_id,
        logical_object_id=returned.logical_object_id,
        owner=returned.owner,
        origin_controller=returned.origin_controller,
        destination=returned.destination,
        returned_to_hand=returned.returned_to_hand,
        lki_power=lki_power,
        counters_requested=counters_requested,
        counters_placed=counters_placed,
        declined=False,
        no_eligible=False,
        source_present=source_live_after is not None,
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


def prepare_bounce_power_counters(effect: Mapping[str, Any], context: Any) -> Any:
    """Offer the optional/mandatory controlled-creature choice for semantic choice dispatch."""
    from ..semantic_choices.model import (
        ObjectChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    try:
        spec = parse_bounce_power_counters_effect(effect, expected_controller="$controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    exclude_ref = context.source.zone_object_ref if (spec.exclude_source and context.source is not None) else None
    candidates = _choice_candidates(context.query, actor=context.actor, exclude_ref=exclude_ref)
    if not candidates:
        return automatic_preparation(
            continuation_effect=FrozenMap(dict(effect)),
            reason="no eligible creature to return",
        )
    minimum = 0 if spec.optional else 1
    return requested_preparation(
        prompt="Choose a creature you control to return to its owner's hand.",
        choice=ObjectChoice(
            field_name="objects",
            legal_refs=tuple(ref for ref, _ in candidates),
            zones=("battlefield",),
            minimum=minimum,
            maximum=1,
            optional=spec.optional,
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
            "_return_candidates": candidates,
        }),
    )


def complete_bounce_power_counters(continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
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
        "_return_candidates",
    }
    if set(effect) != expected_keys:
        raise SemanticChoiceError("Bounce-power-counters continuation is malformed")
    actor = effect["_choice_actor"]
    if actor not in query.active_seats:
        raise SemanticChoiceError("Bounce-power-counters actor is no longer active")
    spec = parse_bounce_power_counters_effect(
        {"op": effect["op"], FIELD: effect[FIELD], SPEC_FIELD: effect[SPEC_FIELD]},
        expected_controller="$controller",
    )
    current = _choice_candidates(query, actor=actor, exclude_ref=effect["_exclude_ref"])
    if thaw_value(effect["_return_candidates"]) != thaw_value(current):
        raise SemanticChoiceError("Bounce-power-counters candidates changed")
    selected = response.get("objects", ())
    legal = {ref for ref, _ in current}
    minimum = 0 if spec.optional else 1
    if (
        not isinstance(selected, (list, tuple))
        or not minimum <= len(selected) <= 1
        or any(type(ref) is not str or ref not in legal for ref in selected)
    ):
        raise SemanticChoiceError("Bounce-power-counters selection is outside its sealed bounds")
    if not selected:
        return SemanticChoiceCompletion()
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
    "BouncePowerCountersResult",
    "BouncePowerCountersSpec",
    "CAPABILITY",
    "DEPENDENCIES",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "SUPPORTED_COUNTER_NAMES",
    "TEMPLATE",
    "VERSION",
    "bounce_power_counters_effect",
    "bounce_power_counters_node_capabilities",
    "bounce_power_counters_runtime_dependencies",
    "clamped_counter_amount",
    "complete_bounce_power_counters",
    "effective_creature_lki_power",
    "eligible_bounce_power_counter_candidates",
    "parse_bounce_power_counters_effect",
    "prepare_bounce_power_counters",
    "resolve_bounce_power_counters",
]
