"""Neutral owner for end-step counter placement with a counter-bound death reward grant.

CR 101.4, 102.2, 113.8, 119.3, 121.2c, 122.1, 400.7, 603.2, 603.3a, 608.2b, 611.2b, 614.1:
"At the beginning of your end step, put a bounty counter on target creature an opponent
controls. For as long as that creature has a bounty counter on it, it has \"When this
creature dies, each opponent draws a card and gains 2 life.\""

Because the triggered ability is granted onto the creature itself, when that creature
dies the ability is controlled by the dying creature's last battlefield controller, and
"each opponent" denotes each surviving opponent of that controller in APNAP order.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..continuous_effect_values import ContinuousEffectDuration, ContinuousObjectIdentity
from ..counter_names import normalized_counter_name
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key


FIELD = "counter_bound_death_reward_version"
VERSION = 1
SPEC_FIELD = "counter_bound_death_reward"
OPERATION = "place_counter_grant_death_reward"
CHILD_OPERATION = "counter_bound_death_reward_resolve"
CAPABILITY = "trigger.end_step.counter_bound_death_reward"
MECHANIC = "counter-bound-death-reward"
TEMPLATE = "end-step-counter-bound-death-reward-v1"
CHILD_TEMPLATE = "granted-self-death-each-opponent-draw-life-v1"
ANNOTATION_KEY = "counter_bound_death_rewards"
REWARD_KIND = "resolution_counter_bound_death_reward"

EVENT = "step.begin"
ACTIVE_ZONE = "battlefield"
VARIANT = "your end step"

DEPENDENCIES: tuple[str, ...] = (
    CAPABILITY,
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "target.revalidate_resolution",
    "counter.producer.fixed_effect",
    "zone.draw.library_to_hand",
    "life.change.effect",
    "life.gain.fixed_public_scope",
)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-115-targets",
    "cr-119-life",
    "cr-121-drawing-a-card",
    "cr-122-counters",
    "cr-603-handling-triggered-abilities",
    "cr-611-continuous-effects",
    MECHANIC,
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "counter_name", "draw_count", "life_gain"})
_ALLOWED_GRANT_KEYS = frozenset({
    "schema_version",
    "effect_kind",
    "effect_id",
    "source_id",
    "timestamp",
    "subject",
    "counter_name",
    "draw_count",
    "life_gain",
})


def _is_nonempty_id(value: Any) -> bool:
    return type(value) is str and bool(value) and value == value.strip() and not value.startswith("$")


def _validate_positive_int(value: Any, label: str) -> int:
    if type(value) is not int or value < 1:
        raise ValueError(f"{label} must be a positive integer")
    return value


def _validate_counter_name(value: Any) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError("Counter name must be a nonempty string")
    if value != value.strip() or value.startswith("$"):
        raise ValueError(f"Counter name must be canonical and literal: {value!r}")
    normalized = normalized_counter_name(value)
    if normalized != value:
        raise ValueError(f"Counter name must already be normalized: {value!r}")
    return normalized


@dataclass(frozen=True, slots=True)
class CounterBoundDeathRewardSpec:
    """Closed specification for placing a counter and granting a counter-bound death reward."""

    controller: str = "$controller"
    counter_name: str = "bounty"
    draw_count: int = 1
    life_gain: int = 2

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Counter-bound death reward controller must be a nonempty string")
        object.__setattr__(self, "counter_name", _validate_counter_name(self.counter_name))
        _validate_positive_int(self.draw_count, "draw_count")
        _validate_positive_int(self.life_gain, "life_gain")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "counter_name": self.counter_name,
            "draw_count": self.draw_count,
            "life_gain": self.life_gain,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> CounterBoundDeathRewardSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Counter-bound death reward spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Counter-bound death reward spec has invalid keys")
        return cls(
            controller=data["controller"],
            counter_name=data["counter_name"],
            draw_count=data["draw_count"],
            life_gain=data["life_gain"],
        )


@dataclass(frozen=True, slots=True)
class GrantedCounterDeathReward:
    """One resolution-created death reward ability bound to a creature incarnation and counter.

    Duration is tied to the creature incarnation retaining at least one counter of
    ``counter_name`` — never to whether the granting source remains on the battlefield.
    """

    effect_id: str
    source_id: str
    timestamp: int
    subject: ContinuousObjectIdentity
    counter_name: str
    draw_count: int
    life_gain: int

    def __post_init__(self) -> None:
        if not _is_nonempty_id(self.effect_id) or not _is_nonempty_id(self.source_id):
            raise ValueError("Granted death reward requires nonempty literal effect_id and source_id")
        if type(self.timestamp) is not int or self.timestamp < 0:
            raise ValueError("Granted death reward timestamp must be a nonnegative integer")
        if not isinstance(self.subject, ContinuousObjectIdentity):
            raise ValueError("Granted death reward requires a typed ContinuousObjectIdentity subject")
        object.__setattr__(self, "counter_name", _validate_counter_name(self.counter_name))
        _validate_positive_int(self.draw_count, "draw_count")
        _validate_positive_int(self.life_gain, "life_gain")

    @property
    def duration(self) -> ContinuousEffectDuration:
        # Persists independently of the granting source; removed on counter loss or departure.
        return ContinuousEffectDuration.UNTIL_END_OF_GAME

    def matches_incarnation(self, card: Any) -> bool:
        return (
            self.subject.object_id == getattr(card, "object_id", None)
            and self.subject.logical_object_id == getattr(card, "logical_object_id", None)
        )

    def applies(self, card: Any) -> bool:
        """True while the exact battlefield incarnation is phased in and has the counter."""
        if not self.matches_incarnation(card):
            return False
        if getattr(card, "zone", None) != "battlefield" or getattr(card, "phased_out", False):
            return False
        counters = getattr(card, "counters", None) or {}
        return int(counters.get(self.counter_name, 0)) > 0

    def applies_at_death(
        self,
        card: Any,
        *,
        last_known_counters: Mapping[str, int] | None = None,
    ) -> bool:
        """True when the exact incarnation died while carrying at least one matching counter."""
        if not self.matches_incarnation(card):
            return False
        counters = last_known_counters if last_known_counters is not None else (getattr(card, "counters", None) or {})
        return int(counters.get(self.counter_name, 0)) > 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "effect_kind": REWARD_KIND,
            "effect_id": self.effect_id,
            "source_id": self.source_id,
            "timestamp": self.timestamp,
            "subject": self.subject.to_dict(),
            "counter_name": self.counter_name,
            "draw_count": self.draw_count,
            "life_gain": self.life_gain,
        }

    @classmethod
    def from_dict(cls, value: Any) -> GrantedCounterDeathReward:
        if not isinstance(value, Mapping):
            raise ValueError("Granted death reward record must be a mapping")
        data = thaw_value(value)
        if (
            not isinstance(data, Mapping)
            or set(data) != _ALLOWED_GRANT_KEYS
            or type(data["schema_version"]) is not int
            or data["schema_version"] != 1
            or data["effect_kind"] != REWARD_KIND
        ):
            raise ValueError("Granted death reward requires its versioned journal record")
        return cls(
            effect_id=data["effect_id"],
            source_id=data["source_id"],
            timestamp=data["timestamp"],
            subject=ContinuousObjectIdentity.from_dict(data["subject"]),
            counter_name=data["counter_name"],
            draw_count=data["draw_count"],
            life_gain=data["life_gain"],
        )


@dataclass(frozen=True, slots=True)
class CounterBoundDeathRewardPlacementResult:
    """Outcome of resolving one counter-placement and death-reward grant instruction."""

    target_ref: str
    target_object_id: str
    target_logical_object_id: str
    counter_name: str
    counters_before: int
    counters_placed: int
    counters_after: int
    grant_registered: bool
    grant_id: str | None


@dataclass(frozen=True, slots=True)
class DeathRewardResolutionResult:
    """Outcome of resolving one granted counter-bound death reward trigger instance."""

    dying_ref: str
    dying_controller: str
    opponents: tuple[str, ...]
    grant_id: str
    drawn_by_player: dict[str, tuple[str, ...]]
    life_gained_by_player: dict[str, int]


def end_step_condition() -> dict[str, Any]:
    """Return the canonical controller end-step trigger condition."""
    return {
        "all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": "end_step"},
        ]
    }


def opponent_creature_target_schema() -> dict[str, Any]:
    """Return the exact target schema for 'target creature an opponent controls'."""
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature"],
        "controller_relation": "opponent",
        "count": 1,
    }


def counter_bound_death_reward_effect(
    *,
    controller: str = "$controller",
    counter_name: str = "bounty",
    draw_count: int = 1,
    life_gain: int = 2,
) -> dict[str, Any]:
    """Build the closed effect dict for the end-step counter placement and death reward grant."""
    spec = CounterBoundDeathRewardSpec(
        controller=controller,
        counter_name=counter_name,
        draw_count=draw_count,
        life_gain=life_gain,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def granted_death_reward_child_effects(
    *,
    draw_count: int = 1,
    life_gain: int = 2,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return the canonical ordered draw-then-gain-life child effects for opponents."""
    _validate_positive_int(draw_count, "draw_count")
    _validate_positive_int(life_gain, "life_gain")
    return (
        {
            "op": "draw_each_player",
            "scope": "controller_opponents",
            "count": draw_count,
            "private": True,
        },
        {
            "op": "life",
            "public_life_gain_version": 1,
            "scope": "controller_opponents",
            "delta": life_gain,
        },
    )


def parse_counter_bound_death_reward_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> CounterBoundDeathRewardSpec:
    """Validate and decode one closed counter-bound death reward effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Counter-bound death reward effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Counter-bound death reward effect has an invalid shape or version")
    spec = CounterBoundDeathRewardSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("Counter-bound death reward controller does not match expected controller")
    return spec


def counter_bound_death_reward_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required capabilities when effects and target schema match this owner exactly."""
    if not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    if FrozenMap(target_schema or {}) != FrozenMap(opponent_creature_target_schema()):
        return ()
    try:
        parse_counter_bound_death_reward_effect(effects[0], expected_controller="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def _program_shape_valid(program: Any) -> bool:
    if (
        getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
    ):
        return False
    return (
        getattr(program, "event", None) == EVENT
        and getattr(program, "active_zone", None) == ACTIVE_ZONE
        and FrozenMap(getattr(program, "event_condition", None) or {}) == FrozenMap(end_step_condition())
        and FrozenMap(getattr(program, "target_schema", None) or {})
        == FrozenMap(opponent_creature_target_schema())
    )


def counter_bound_death_reward_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if CAPABILITY not in deps and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = counter_bound_death_reward_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "Counter-bound death reward requires its exact battlefield end-step opponent-creature target program"
        )
    return required


def read_card_death_reward_grants(card: Any) -> tuple[GrantedCounterDeathReward, ...]:
    """Read all validated granted death-reward records currently attached to ``card``."""
    annotations = getattr(card, "annotations", None)
    if not isinstance(annotations, Mapping):
        return ()
    raw_entries = annotations.get(ANNOTATION_KEY)
    if not raw_entries:
        return ()
    if not isinstance(raw_entries, (list, tuple)):
        raise ValueError(f"{ANNOTATION_KEY} must be a sequence of versioned records")
    return tuple(GrantedCounterDeathReward.from_dict(entry) for entry in raw_entries)


def active_death_reward_grants(
    card: Any,
    *,
    last_known_counters: Mapping[str, int] | None = None,
    at_death: bool = False,
) -> tuple[GrantedCounterDeathReward, ...]:
    """Return active granted death-reward records for ``card``'s current incarnation."""
    grants = read_card_death_reward_grants(card)
    if at_death:
        return tuple(
            grant
            for grant in grants
            if grant.applies_at_death(card, last_known_counters=last_known_counters)
        )
    return tuple(grant for grant in grants if grant.applies(card))


def expire_card_death_reward_grants(
    card: Any,
    counter_name: str | None = None,
) -> int:
    """Remove grants whose counter was lost or whose incarnation no longer matches.

    Returns the number of expired records removed.
    """
    annotations = getattr(card, "annotations", None)
    if not isinstance(annotations, dict) or ANNOTATION_KEY not in annotations:
        return 0
    grants = read_card_death_reward_grants(card)
    retained: list[dict[str, Any]] = []
    removed = 0
    for grant in grants:
        stale_incarnation = not grant.matches_incarnation(card)
        matching_counter = counter_name is None or grant.counter_name == counter_name
        if stale_incarnation or matching_counter:
            removed += 1
        else:
            retained.append(grant.to_dict())
    if retained:
        annotations[ANNOTATION_KEY] = retained
    else:
        annotations.pop(ANNOTATION_KEY, None)
    return removed


def _is_creature_on_battlefield(host: Any, card: Any) -> bool:
    if getattr(card, "zone", None) != "battlefield" or getattr(card, "phased_out", False):
        return False
    effective_fn = getattr(host, "_effective_card_data", None)
    if callable(effective_fn):
        data = effective_fn(card)
        card_types = data.get("card_types") or ()
        if card_types:
            return any(str(t).casefold() == "creature" for t in card_types)
        type_line = str(data.get("type_line") or "")
        return "creature" in type_line.casefold()
    type_line = str(getattr(getattr(card, "initial_identity", None), "type_line", "") or "")
    return "creature" in type_line.casefold()


def _effective_source_id(
    *,
    source_card: Any | None = None,
    source_ref: str | None = None,
    stack_item: Any | None = None,
) -> str:
    if _is_nonempty_id(source_ref):
        return source_ref
    if source_card is not None:
        ref = getattr(source_card, "ref", None)
        if _is_nonempty_id(ref):
            return ref
    if stack_item is not None:
        ref = getattr(stack_item, "ref", None)
        if _is_nonempty_id(ref):
            return ref
    return "resolution:counter_bound_death_reward"


def _append_grant(card: Any, grant: GrantedCounterDeathReward) -> None:
    if not isinstance(card.annotations, dict):
        raise ValueError("Target card annotations must be a mutable dict")
    existing = list(card.annotations.get(ANNOTATION_KEY) or ())
    existing.append(grant.to_dict())
    card.annotations[ANNOTATION_KEY] = existing


def resolve_place_counter_grant_death_reward(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    target_ref: str,
    source_card: Any | None = None,
    source_ref: str | None = None,
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
    reason: str = OPERATION,
    stack_item: Any | None = None,
) -> CounterBoundDeathRewardPlacementResult:
    """Resolve one end-step counter placement and conditional counter-bound death reward grant.

    Guarantees:
    - Wrong actor, malformed effect, missing/non-creature/self-controlled target fail closed
      with ``GameRuleError`` BEFORE any state mutation.
    - Counter placement flows through canonical ``place_counters_on_refs`` so all replacement
      and prevention effects (e.g. doubling, halving, prohibition) apply faithfully.
    - At most ONE grant instance is added per resolution even when replacement effects cause
      multiple counters to be placed by that resolution.
    - Two separate resolutions targeting the same creature add TWO separate grant instances.
    - If the creature has 0 counters of ``counter_name`` after placement (e.g. prevented or
      replaced to 0 when previously unmarked), NO grant is added.
    - The grant is stored on the target incarnation with ``UNTIL_END_OF_GAME`` duration so it
      persists even if the granting source leaves the battlefield.
    """
    from ..counter_placement import CounterPlacementError, place_counters_on_refs
    from ..errors import GameRuleError

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Counter-bound death reward requires an active acting player")
    try:
        spec = parse_counter_bound_death_reward_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve counter-bound death reward")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")
    if type(target_ref) is not str or not target_ref.strip():
        raise GameRuleError("Counter-bound death reward requires a target creature ref")

    target_card = host._resolve_object(actor, target_ref, zones={"battlefield"})
    if not _is_creature_on_battlefield(host, target_card):
        raise GameRuleError("Target must be a creature on the battlefield")
    if getattr(target_card, "controller", None) == actor:
        raise GameRuleError("Target creature must be controlled by an opponent")

    effective_source = _effective_source_id(
        source_card=source_card,
        source_ref=source_ref,
        stack_item=stack_item,
    )
    counters_before = int((getattr(target_card, "counters", None) or {}).get(spec.counter_name, 0))
    try:
        results = place_counters_on_refs(
            host,
            actor=actor,
            object_refs=(target_card.ref,),
            counter_name=spec.counter_name,
            amount=1,
            selections=tuple(replacement_selections),
            reason=reason,
            source_ref=effective_source if source_card is not None or source_ref is not None else None,
        )
    except CounterPlacementError as exc:
        raise GameRuleError(str(exc)) from exc

    placement = results[0]
    counters_after = int((getattr(target_card, "counters", None) or {}).get(spec.counter_name, 0))
    counters_placed = int(placement.after - placement.before)

    grant_id: str | None = None
    if counters_after > 0:
        grant = GrantedCounterDeathReward(
            effect_id=host._next_ref("CE"),
            source_id=effective_source,
            timestamp=host._next_zone_timestamp(),
            subject=ContinuousObjectIdentity(target_card.object_id, target_card.logical_object_id),
            counter_name=spec.counter_name,
            draw_count=spec.draw_count,
            life_gain=spec.life_gain,
        )
        _append_grant(target_card, grant)
        grant_id = grant.effect_id
        host._log(
            actor,
            "permanent.abilities",
            f"Granted counter-bound death reward ({spec.counter_name}) to {target_card.ref}.",
            {
                "card": target_card.ref,
                "counter": spec.counter_name,
                "draw_count": spec.draw_count,
                "life_gain": spec.life_gain,
                "grant_id": grant_id,
                "source": effective_source,
            },
            importance=1,
            changed_objects=[target_card.object_id],
        )

    return CounterBoundDeathRewardPlacementResult(
        target_ref=target_card.ref,
        target_object_id=target_card.object_id,
        target_logical_object_id=target_card.logical_object_id,
        counter_name=spec.counter_name,
        counters_before=counters_before,
        counters_placed=counters_placed,
        counters_after=counters_after,
        grant_registered=grant_id is not None,
        grant_id=grant_id,
    )


def collect_granted_death_rewards(host, occurrence, context, pending) -> None:
    """Queue one response-capable trigger per grant on the departing incarnation."""
    from ..model import StackItem

    raw = occurrence.previous_characteristics.get(ANNOTATION_KEY)
    controller = occurrence.previous_controller
    if not raw or controller not in host.active_seats:
        return
    subject = ContinuousObjectIdentity(occurrence.object_id, occurrence.previous_logical_object_id)
    counters = occurrence.previous_counters or {}
    grants = tuple(GrantedCounterDeathReward.from_dict(record) for record in raw)
    for grant in grants:
        if grant.subject != subject or counters.get(grant.counter_name, 0) <= 0:
            continue
        ref = host._next_ref("S")
        pending.append(StackItem(
            stack_id=host._stable_runtime_id("stack", ref),
            ref=ref,
            kind="triggered_ability",
            controller=controller,
            label=f"{occurrence.card_ref}: each opponent draws and gains life",
            source_object_id=occurrence.object_id,
            visibility=list(host.seats),
            context={
                "event": "creature.dies",
                "event_context": thaw_value(context),
                "source_logical_object_id": occurrence.previous_logical_object_id,
                "dynamic_effects": list(granted_death_reward_child_effects(
                    draw_count=grant.draw_count, life_gain=grant.life_gain,
                )),
            },
        ))


def resolve_granted_death_rewards(
    host: Any,
    card: Any,
    *,
    last_known_controller: str | None = None,
    last_known_counters: Mapping[str, int] | None = None,
    reason: str = CHILD_OPERATION,
) -> tuple[DeathRewardResolutionResult, ...]:
    """Resolve all active counter-bound death reward grants on a dying creature.

    Each opponent of the dying creature's last battlefield controller (in APNAP order)
    draws ``grant.draw_count`` cards privately and gains ``grant.life_gain`` life via
    canonical draw and life owners.
    """
    from ..errors import GameRuleError
    from ..life_state import LifeChange, commit_life_changes, plan_life_changes
    from ..semantic_runtime.draw_replacements import draw_cards_batch

    controller = last_known_controller if last_known_controller is not None else getattr(card, "controller", None)
    if type(controller) is not str or not controller or controller not in host.state.players:
        raise GameRuleError("Granted death reward requires the dying creature's known controller")

    grants = active_death_reward_grants(card, last_known_counters=last_known_counters, at_death=True)
    if not grants:
        return ()

    opponents = tuple(
        seat for seat in host.apnap_order() if seat != controller and seat in host.active_seats
    )
    outcomes: list[DeathRewardResolutionResult] = []
    for grant in grants:
        drawn_by_player: dict[str, tuple[str, ...]] = {}
        for seat in opponents:
            drawn_by_player[seat] = draw_cards_batch(host, seat, grant.draw_count, reason=reason)
        life_gained_by_player: dict[str, int] = {}
        if opponents:
            changes = tuple(LifeChange(seat, grant.life_gain) for seat in opponents)
            plan = plan_life_changes(host, changes)
            transitions = commit_life_changes(host, plan)
            for transition in transitions:
                life_gained_by_player[transition.player] = int(transition.after - transition.before)
        host._log(
            controller,
            "trigger.counter_bound_death_reward",
            f"Counter-bound death reward resolved for {card.ref}.",
            {
                "card": card.ref,
                "dying_controller": controller,
                "opponents": list(opponents),
                "grant_id": grant.effect_id,
                "counter": grant.counter_name,
                "draw_count": grant.draw_count,
                "life_gain": grant.life_gain,
            },
            importance=1,
            changed_objects=[card.object_id],
        )
        outcomes.append(
            DeathRewardResolutionResult(
                dying_ref=card.ref,
                dying_controller=controller,
                opponents=opponents,
                grant_id=grant.effect_id,
                drawn_by_player=drawn_by_player,
                life_gained_by_player=life_gained_by_player,
            )
        )
    return tuple(outcomes)


__all__ = [
    "ACTIVE_ZONE",
    "ANNOTATION_KEY",
    "CAPABILITY",
    "CHILD_OPERATION",
    "CHILD_TEMPLATE",
    "CORE_MECHANICS",
    "CounterBoundDeathRewardPlacementResult",
    "CounterBoundDeathRewardSpec",
    "DEPENDENCIES",
    "DeathRewardResolutionResult",
    "EVENT",
    "FIELD",
    "GrantedCounterDeathReward",
    "MECHANIC",
    "OPERATION",
    "REWARD_KIND",
    "SPEC_FIELD",
    "TEMPLATE",
    "VARIANT",
    "VERSION",
    "active_death_reward_grants",
    "collect_granted_death_rewards",
    "counter_bound_death_reward_effect",
    "counter_bound_death_reward_node_capabilities",
    "counter_bound_death_reward_runtime_dependencies",
    "end_step_condition",
    "expire_card_death_reward_grants",
    "granted_death_reward_child_effects",
    "opponent_creature_target_schema",
    "parse_counter_bound_death_reward_effect",
    "read_card_death_reward_grants",
    "resolve_granted_death_rewards",
    "resolve_place_counter_grant_death_reward",
]
