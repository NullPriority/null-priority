from __future__ import annotations

"""Conservative native observer closure for a certified death-return segment."""

from copy import copy
from dataclasses import dataclass, replace
from typing import Any, TYPE_CHECKING

from .ability_fragments import canonical_ability_fragments
from .characteristic_read_frames import CharacteristicReadHost, characteristic_read_frame
from .counter_placement_event_model import COUNTER_PLACEMENT_EVENT, SINGLE_COUNTER_EVENT
from .counter_transition_model import COUNTER_TRANSITION_EVENT
from .loop_rule_closure import (
    ClosedNumberRange, ImmutableSourceFacts, LoopOccurrenceDomain,
    compile_snapshot_observers, possible_observer_events,
)
from .loop_zone_closure import _graveyard_view
from .recipient_counter_occurrences import RECIPIENT_COUNTER_EVENT
from .rules.crime import crime_count_this_turn
from .trigger_discovery import _ordered_event_sources
from .trigger_participation import TriggerMultiplierSpec
from .trigger_participation_query_model import trigger_participation_rule


if TYPE_CHECKING:
    from .loop_resource_plan import NativeLoopResourcePlan


@dataclass(frozen=True, slots=True)
class LoopObserverCertificate:
    undying_key: str
    occurrence_types: tuple[str, ...]


def _domains(host: Any, plan: NativeLoopResourcePlan, moving: Any, feeder: Any,
             *, resolves_damage: bool = True) -> tuple[LoopOccurrenceDomain, ...]:
    actor = moving.controller
    count = crime_count_this_turn(host.state, actor)
    facts = dict(card=moving.ref, controller=actor, previous_controller=actor, owner=moving.owner)
    departure = {**facts, "from": "battlefield", "to": "graveyard"}
    arrival = {**facts, "from": "graveyard", "to": "battlefield"}
    damage_domains = ()
    if resolves_damage:
        raw_damage = plan.damage.events[0].payload
        dealt = {
            key: raw_damage[key] for key in (
                "target", "target_kind", "combat", "source", "source_controller",
                "target_controller", "source_subtypes", "source_types", "amount",
            )
        }
        dealt.update(card=moving.ref, player=plan.target)
        received = {
            "target": plan.target, "target_kind": "player",
            "target_controller": plan.target, "player": plan.target, "combat": False, "amount": 1,
        }
        damage_domains = (
            LoopOccurrenceDomain("life.lost", {"player": plan.target, "amount": 1}, {}),
            LoopOccurrenceDomain("life.first_own_turn_loss", {"player": plan.target, "amount": 1}, {}),
            LoopOccurrenceDomain("damage.dealt", dealt, {}),
            LoopOccurrenceDomain("damage.received", received, {}),
        )
    return (
        LoopOccurrenceDomain("player.committed_crime", {
            "player": actor, "active_player": host.state.active_player,
            "stack_kind": "activated_ability", "qualifying_target_count": 1,
        }, {"crime_count_this_turn": ClosedNumberRange(
            count + 1, count + plan.repetitions * getattr(plan, "queued_activations", 1),
        )}),
        LoopOccurrenceDomain("state.condition", {"fixed_public_state_trigger": True}, {}),
        *(LoopOccurrenceDomain(event, departure, {}) for event in (
            "permanent.sacrificed", "permanent.leave", "creature.dies",
            "artifact.graveyard", "permanent.graveyard", "card.enter_graveyard",
        )),
        *(LoopOccurrenceDomain(event, arrival, {}) for event in (
            "card.leave_graveyard.lookback.v1", "card.leave_graveyard",
            "permanent.enter", "artifact.enter", "creature.enter",
        )),
        *(LoopOccurrenceDomain("ability.creature.activated", {"card": card.ref, "player": actor}, {})
          for card in (moving, feeder)),
        LoopOccurrenceDomain("ability.controlled_artifact.activated", {"player": actor}, {}),
        LoopOccurrenceDomain("ability.nonmana.activated", {"player": actor}, {}),
        *(LoopOccurrenceDomain(event, {}, {}) for event in (
            COUNTER_PLACEMENT_EVENT, SINGLE_COUNTER_EVENT, COUNTER_TRANSITION_EVENT, RECIPIENT_COUNTER_EVENT,
        )),
        *damage_domains,
    )


def _could_modify_trigger(spec: TriggerMultiplierSpec, events: frozenset[str]) -> bool:
    # Match the native event filter only. No inference from controller, a
    # current numeric value, or an apparently empty set of legal responses.
    if spec.schema_version != 2:
        return True
    rule = trigger_participation_rule(spec.rule, spec.subtype)
    return not rule.events or not events.isdisjoint(rule.events)


def _would_observe(host: Any, domains: tuple[LoopOccurrenceDomain, ...]) -> set[tuple[str, str, str]]:
    event_types = tuple(dict.fromkeys(domain.event for domain in domains))
    trigger_events = frozenset(event.removesuffix(".self") for event in event_types)
    observers: set[tuple[str, str, str]] = set()
    with characteristic_read_frame(host):
        for source in _ordered_event_sources(host, None):
            facts = ImmutableSourceFacts(source.ref, source.controller, source.owner, source.object_id)
            characteristics = host._effective_card_data(source)
            fragments = canonical_ability_fragments(characteristics.get("ability_fragments", ()))
            # Both native multiplier owners require a battlefield source. Still
            # inspect ordinary trigger programs in every represented zone.
            if source.zone == "battlefield" and any(
                isinstance(fragment, TriggerMultiplierSpec) and _could_modify_trigger(fragment, trigger_events)
                for fragment in fragments
            ):
                raise ValueError("A trigger multiplier is outside the proved loop domain.")
            for zone, program in compile_snapshot_observers(
                host, source, event_types, characteristics=characteristics, fragments=fragments,
            ):
                observers.update(
                    (source.object_id, program.key, event)
                    for event in possible_observer_events(program, facts, zone, domains)
                )
    return observers


def certify_loop_observers(host: Any, plan: NativeLoopResourcePlan, moving: Any, feeder: Any,
                           *, resolves_damage: bool = True) -> LoopObserverCertificate:
    """Seal the represented event subscribers before any of the repeats run.

    The grant/zone proof fixes the program sources. The three native read
    views cover the moving object's ordinary, counter-paid, and graveyard
    states. Any matching trigger other than the one Undying child rejects.
    Unmodelled event fields remain unknown and can never justify skipping a
    subscriber. Inherent rules and state-based actions require separate proof.
    """
    domains = _domains(host, plan, moving, feeder, resolves_damage=resolves_damage)
    paid = replace(moving, counters={}, keyword_counter_timestamps={})
    state = copy(host.state)
    state.cards = {**state.cards, moving.object_id: paid}
    paid_host = CharacteristicReadHost(host, state)
    grave_host, _ = _graveyard_view(host, paid)
    expected = {(moving.object_id, plan.undying.trigger_key, "permanent.graveyard")}
    views = [host, paid_host]
    for amount in range(1, getattr(plan, "queued_activations", 1)):
        intermediate = copy(state)
        intermediate.cards = {
            **state.cards,
            moving.object_id: replace(
                moving, counters={"+1/+1": amount},
                keyword_counter_timestamps={k: v for k, v in moving.keyword_counter_timestamps.items() if k == "+1/+1" and amount > 0},
            ),
        }
        views.append(CharacteristicReadHost(host, intermediate))
    if any(_would_observe(view, domains) != expected for view in views) or _would_observe(grave_host, domains):
        raise ValueError("A represented source can observe a different event during the approved loop.")
    return LoopObserverCertificate(plan.undying.trigger_key, tuple(dict.fromkeys(domain.event for domain in domains)))
