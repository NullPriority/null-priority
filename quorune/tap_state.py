from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Protocol

from .characteristic_read_frames import read_characteristic_fields
from .counter_removal import (
    commit_counter_removals,
    CounterRemoval,
    CounterRemovalError,
    plan_counter_removals,
)
from .control_effects import record_source_transition, synchronize_control_effects
from .continuous_effect_model import ContinuousObjectIdentity
from .source_untap_rule_model import PendingSourceUntapRestraint
from .next_player_untap_model import NextPlayerUntapScope, ProhibitNextPlayerUntapIntent

VIGILANCE_KEYWORD = "vigilance"
STUN_COUNTER_NAME = "stun"
REASON_FIELD = "reason"
NEXT_UNTAP_PROHIBITION_ANNOTATION = "does_not_untap_next"
TAP_TARGET_SET_UNTAP_FIELD = "prohibit_next_untap"
ATTACKING_CREATURES_NEXT_UNTAP_FIELD = "attacking_creatures_next_untap_version"
CONTROLLER_UNTAP_STEP_COUNT = "controller_untap_step_count"


def two_controller_untaps_effect():
    return {"op": "prohibit_next_untap", "card": "$target.0",
            "schema_version": 2, CONTROLLER_UNTAP_STEP_COUNT: 2}


def attacking_creatures_next_untap_effect():
    return {"op": "prohibit_next_untap", ATTACKING_CREATURES_NEXT_UNTAP_FIELD: 1}


def validate_attacking_creatures_next_untap(effect):
    if (effect != attacking_creatures_next_untap_effect()
            or type(effect[ATTACKING_CREATURES_NEXT_UNTAP_FIELD]) is not int):
        raise TapStateError("Attacking-creature untap restriction requires the exact untargeted result")


@dataclass(frozen=True, slots=True)
class ProhibitAttackingCreaturesNextUntapIntent:
    actor: str
    reason: str


def _exert_players(card: Any) -> list[str]:
    from .exert_model import EXERT_PLAYER_ANNOTATION
    value = card.annotations.get(EXERT_PLAYER_ANNOTATION, [])
    if (type(value) is not list or any(type(player) is not str or not player for player in value)
            or value != sorted(set(value))):
        raise TapStateError('Exert duration requires canonical distinct player identities')
    return value


def exert_permanent(host: Any, card: Any, *, actor: str, linked_program: str | None,
                    trigger_batch: list[Any] | None, activation_price: bool = False) -> None:
    """Pay one CR 701.43 cost and publish its linked result before later costs."""
    if (card.zone != 'battlefield' or card.phased_out or actor not in host.active_seats
            or (linked_program is not None and (type(linked_program) is not str or not linked_program))):
        raise TapStateError('Exert requires a present permanent, acting player and linked cost')
    from .turn_history import record_exert_occurrence

    prohibit_next_player_untap(host,card,actor=actor)
    record_exert_occurrence(host, card, actor=actor)
    context = {'card': card.ref, 'player': actor, 'controller': card.controller,
               'object_id': card.object_id, 'logical_object_id': card.logical_object_id,
               **({'linked_exert_program': linked_program} if linked_program is not None else {})}
    summary = ("Permanent was exerted as an attack cost." if linked_program is not None
               else "Permanent was exerted as an activation cost." if activation_price
               else "Permanent was exerted as a mana ability cost.")
    host._log(actor, 'permanent.exerted', summary,
              context, changed_objects=[card.object_id], changed_players=[actor])
    # `linked_exert_program` is the dedicated, strictly finer-grained CR 607.2h/701.43
    # guard for `permanent.exerted` (binding exact `semantic_key`, enforced by
    # `compiler/exert_nodes.py` and `rules/exert.py`); `oracle_ir.py` intentionally
    # omits `linked_static_paragraph` on these triggers, so `authorizing_paragraph`
    # is not emitted here to keep event-log and replay payloads unchanged.
    host._dispatch_semantic_event('permanent.exerted', context, trigger_batch=trigger_batch)


def prohibit_next_player_untap(host: Any, card: Any, *, actor: str) -> None:
    """Retain one original permanent restriction through the acting player's step."""
    from .exert_model import EXERT_PLAYER_ANNOTATION
    if card.zone != 'battlefield' or card.phased_out or actor not in host.active_seats:
        raise TapStateError('Next-player untap restriction requires a present permanent and player')
    card.annotations[EXERT_PLAYER_ANNOTATION]=sorted({*_exert_players(card),actor})


def expire_exert_untap_restrictions(host: Any, active_player: str) -> frozenset[str]:
    """Expire the acting player's durations even if the permanent changed control."""
    from .exert_model import EXERT_PLAYER_ANNOTATION
    cards = [card for card in host.state.cards.values() if card.zone == 'battlefield']
    prepared = [(card, _exert_players(card)) for card in cards]
    prohibited = frozenset(card.object_id for card, players in prepared if active_player in players)
    for card, players in prepared:
        if active_player not in players:
            continue
        remaining = [player for player in players if player != active_player]
        if remaining:
            card.annotations[EXERT_PLAYER_ANNOTATION] = remaining
        else:
            card.annotations.pop(EXERT_PLAYER_ANNOTATION, None)
    return prohibited


class TapStateError(ValueError):
    """A requested canonical tap-state transition is malformed."""


def prohibit_next_untap(host: Any, object_ref: str, *, actor: str, reason: str,
                       logical_object_id: str | None = None, step_count: int = 1) -> str:
    """Retain an untap duration on the original permanent through control changes."""
    if type(step_count) is not int or step_count not in (1, 2):
        raise TapStateError("A controller untap restriction requires one or two steps")
    card = host._resolve_object(actor, object_ref, zones={'battlefield'})
    if logical_object_id is not None and card.logical_object_id != logical_object_id:
        return card.ref
    pending = max(step_count, _remaining_controller_untaps(card))
    card.annotations[NEXT_UNTAP_PROHIBITION_ANNOTATION] = 2 if pending == 2 else True
    details = {'object': card.ref, REASON_FIELD: reason}
    message = 'Permanent will skip its next controller untap step.'
    if step_count == 2:
        details['steps'] = 2
        message = 'Permanent will skip its next two controller untap steps.'
    host._log(actor, 'permanent.next_untap.prohibited', message, details, changed_objects=[card.object_id])
    return card.ref


def prohibit_attacking_creatures_next_untap(host: Any, intent: ProhibitAttackingCreaturesNextUntapIntent):
    from .affected_permanents import AffectedPermanentSetSpec, select_affected_permanents
    from .object_predicate import ObjectQuerySpec

    spec = AffectedPermanentSetSpec(
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
    )
    attacking = frozenset(host.state.combat.attackers)
    rows = (row for row in host.affected_permanent_object_rows(intent.actor) if row.object_id in attacking)
    snapshot = select_affected_permanents(
        rows,
        spec,
        actor=intent.actor,
        active_seats=host.affected_permanent_active_seats(),
        apnap_order=host.affected_permanent_apnap_order(),
    )
    return tuple(prohibit_next_untap(host, row.ref, actor=intent.actor, reason=intent.reason,
                                     logical_object_id=row.logical_object_id)
                 for row in snapshot)


def schedule_next_player_untap(host: Any, intent: ProhibitNextPlayerUntapIntent) -> None:
    restriction = intent.restriction
    if intent.actor not in host.active_seats or restriction.player not in host.active_seats:
        raise TapStateError("Next-player untap requires active source and recipient seats")
    current = {row.player: row for row in host.state.next_player_untap_restrictions}
    existing = current.get(restriction.player)
    if existing is None or restriction.scope is NextPlayerUntapScope.CREATURES_AND_LANDS:
        current[restriction.player] = restriction
    host.state.next_player_untap_restrictions = tuple(current[seat] for seat in sorted(current))
    host._log(intent.actor, "player.next_untap.prohibited", "Restricted the player's next untap step.",
        {"player": restriction.player, "scope": restriction.scope.value, REASON_FIELD: intent.reason},
        changed_players=[restriction.player])


def expire_next_player_untap(host: Any, player: str) -> None:
    pending = host.state.next_player_untap_restrictions
    if pending:
        host.state.next_player_untap_restrictions = tuple(row for row in pending if row.player != player)


def _remaining_controller_untaps(card: Any) -> int:
    annotations = card.annotations
    if not isinstance(annotations, dict):
        raise TapStateError("Permanent annotations must be a mapping")
    value = annotations.get(NEXT_UNTAP_PROHIBITION_ANNOTATION, False)
    if type(value) is bool:
        return int(value)
    if type(value) is int and value == 2:
        return value
    raise TapStateError("Next-untap prohibition state requires a Boolean or exactly two steps")


def consume_next_untap_prohibition(card: Any) -> bool:
    """Consume one object-local step when its current controller untaps."""
    remaining = _remaining_controller_untaps(card)
    if remaining == 2:
        card.annotations[NEXT_UNTAP_PROHIBITION_ANNOTATION] = True
    else:
        card.annotations.pop(NEXT_UNTAP_PROHIBITION_ANNOTATION, None)
    return remaining > 0


class TapStateHost(Protocol):
    """Transitional mutation port exposed by the authoritative rules host."""

    state: Any

    @property
    def active_seats(self) -> list[str]: ...

    def _resolve_object(
        self, actor: str, ref: str, *, zones: set[str]
    ) -> Any: ...

    def _effective_card_data(self, card: Any) -> dict[str, Any]: ...

    def _dispatch_semantic_event(
        self, event: str, context: Mapping[str, Any], **kwargs: Any,
    ) -> Any: ...

    def _semantic_event_sources(self, *, zones: set[str] | None = None) -> list[Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        *,
        importance: int = 1,
        changed_objects: list[str] | None = None,
        changed_players: list[str] | None = None,
    ) -> Any: ...


def tap_declared_attackers(
    host: TapStateHost,
    attackers: Iterable[Any],
) -> list[str]:
    """Apply CR 508.1f using the current effective keyword snapshot.

    The declaration coordinator has already established legality. This owner
    preflights the complete supplied set before mutation so a malformed entry
    cannot leave an earlier attacker tapped. Vigilance is a redundant static
    ability: one or several current instances produce the same no-tap result.
    """

    prepared: list[tuple[Any, bool]] = []
    seen: set[str] = set()
    for card in tuple(attackers):
        object_id = str(getattr(card, "object_id", ""))
        object_ref = str(getattr(card, "ref", ""))
        if not object_id or not object_ref:
            raise TapStateError("Declared attacker identity is required")
        if object_id in seen:
            raise TapStateError("A declared attacker may appear only once")
        seen.add(object_id)
        if getattr(card, "zone", None) != "battlefield":
            raise TapStateError("Declared attacker must be on the battlefield")
        if type(getattr(card, "tapped", None)) is not bool:
            raise TapStateError("Declared attacker tap state must be boolean")
        if card.tapped:
            raise TapStateError("A tapped permanent cannot be newly declared")
        data = host._effective_card_data(card)
        raw_keywords = data.get("keywords", ())
        if not isinstance(raw_keywords, (list, tuple, set, frozenset)) or any(
            not isinstance(keyword, str) for keyword in raw_keywords
        ):
            raise TapStateError("Effective attacker keywords are malformed")
        keywords = {keyword.casefold() for keyword in raw_keywords}
        prepared.append((card, VIGILANCE_KEYWORD not in keywords))
    _tap_events_enabled(host)

    tapped_refs: list[str] = []
    for card, should_tap in prepared:
        if should_tap:
            card.tapped = True
            record_source_transition(host, card, previous_tapped=False)
            tapped_refs.append(card.ref)
    dispatch_tap_state_members(
        host, (card for card, should_tap in prepared if should_tap),
        tapped=True, reason="attack declaration", declared_attacker=True,
    )
    return tapped_refs


def untap_permanent(
    host: TapStateHost,
    card: Any,
    *,
    actor: str | None,
    reason: str,
) -> bool:
    """Apply one untap or the mandatory stun-counter replacement."""

    if type(card.tapped) is not bool:
        raise TapStateError("Permanent tap state must be boolean")
    if not card.tapped:
        return False
    from .rules.untap_permissions import untap_is_permitted
    if not untap_is_permitted(host, card):
        return False
    return _commit_permitted_untap(host, card, actor=actor, reason=reason)


def _commit_permitted_untap(host, card, *, actor, reason):
    stun_count = card.counters.get(STUN_COUNTER_NAME, 0)
    if type(stun_count) is not int:
        raise TapStateError("Stun-counter state is malformed")
    if stun_count < 0:
        raise TapStateError("Stun-counter state cannot be negative")
    if stun_count:
        try:
            plan = plan_counter_removals(
                host,
                (
                    CounterRemoval(
                        object_id=card.object_id,
                        counter_name=STUN_COUNTER_NAME,
                        amount=1,
                        expected_logical_object_id=(
                            card.logical_object_id
                        ),
                    ),
                ),
            )
            commit_counter_removals(host, plan)
        except CounterRemovalError as exc:
            raise TapStateError(str(exc)) from exc
        host._log(
            actor,
            "permanent.untap.replaced",
            (
                "A stun counter was removed from "
                f"{card.ref} instead of untapping it."
            ),
            {
                "object": card.ref,
                "counter": STUN_COUNTER_NAME,
                REASON_FIELD: reason,
            },
            importance=1,
            changed_objects=[card.object_id],
            changed_players=[card.controller],
        )
        return False
    card.tapped = False
    record_source_transition(host, card, previous_tapped=True)
    if card.annotations.get("zygon_copy_watchers"):
        from .semantic_runtime.tokens_counters_17_runtime import sync_zygon_copy_links
        sync_zygon_copy_links(host)
    return True


def untap_permanents_as_cost(host, cards, *, actor, reason):
    """Pay simultaneous untaps through the ordinary stun and event owners."""
    from .rules.untap_permissions import untap_is_permitted
    _tap_events_enabled(host)

    identities = {card.logical_object_id for card in cards}
    if len(identities) != len(cards) or any(
        host.state.cards.get(card.object_id) is not card or card.zone != "battlefield"
        or card.controller != actor or card.phased_out or card.tapped is not True
        or not untap_is_permitted(host, card) for card in cards
    ):
        raise TapStateError("The untap payment requires distinct legal tapped permanents")
    untapped = tuple(card for card in cards if _commit_permitted_untap(host, card, actor=actor, reason=reason))
    if untapped:
        synchronize_control_effects(host, reason="source tap state changed")
        dispatch_tap_state_members(host, untapped, tapped=False, reason=reason)


def set_permanent_tapped(
    host: TapStateHost,
    object_ref: str,
    *,
    actor: str,
    tapped: bool,
    reason: str,
    logical_object_id: str | None = None,
    revert: bool = False,
    log: bool = True,
    semantic_events: bool = True,
    untap_cost: bool = False,
    untap_restraint: PendingSourceUntapRestraint | None = None,
    activation_lock_source_id: str | None = None,
    card: Any = None,
) -> str:
    """Commit one validated tap-state intent through authoritative state."""

    if type(tapped) is not bool:
        raise TapStateError("Requested tap state must be boolean")
    if semantic_events and not revert:
        _tap_events_enabled(host)

    if activation_lock_source_id is not None and (
        type(activation_lock_source_id) is not str or not activation_lock_source_id
        or tapped is not True or revert or untap_cost or untap_restraint is not None
    ):
        raise TapStateError("Activation lock requires a typed resolution tap instruction")

    if untap_restraint is not None and (
        not isinstance(untap_restraint, PendingSourceUntapRestraint)
        or tapped is not True or revert or untap_cost
    ):
        raise TapStateError("Untap restraint requires a typed resolution tap instruction")
    if card is None:
        card = next(
            (
                candidate
                for candidate in host.state.cards.values()
                if candidate.ref == object_ref
            ),
            None,
        )
    elif card.ref != object_ref or host.state.cards.get(card.object_id) is not card:
        card = next(
            (
                candidate
                for candidate in host.state.cards.values()
                if candidate.ref == object_ref
            ),
            None,
        )
    if card is None:
        card = host._resolve_object(
            actor,
            object_ref,
            zones={"battlefield"},
        )
    if (
        logical_object_id is not None
        and card.logical_object_id != logical_object_id
    ):
        return card.ref
    if card.zone != "battlefield":
        return card.ref
    subject = (
        ContinuousObjectIdentity(card.object_id, card.logical_object_id)
        if untap_restraint is not None or activation_lock_source_id is not None else None
    )
    if type(card.tapped) is not bool:
        raise TapStateError("Permanent tap state must be boolean")
    previous_tapped = card.tapped
    if tapped:
        changed = not card.tapped
        card.tapped = True
    elif revert:
        changed = card.tapped
        card.tapped = False
    elif untap_cost:
        from .rules.untap_permissions import untap_is_permitted
        if not untap_is_permitted(host,card):raise TapStateError('An absolute rule prohibits paying this untap cost')
        if not card.tapped:
            raise TapStateError("Untap cost requires a tapped permanent")
        # CR 118.11 and 122.1d: replacement pays the cost without a transition.
        changed = _commit_permitted_untap(host, card, actor=actor, reason=reason)
    else:
        changed = untap_permanent(
            host,
            card,
            actor=actor,
            reason=reason,
        )
    if changed and not revert and tapped:
        record_source_transition(host, card, previous_tapped=previous_tapped)
    if changed and not revert and semantic_events:
        synchronize_control_effects(host, reason="source tap state changed")
        dispatch_tap_state_occurrence(host, card, tapped=tapped, reason=reason)
    if changed and log:
        operation = "tap" if tapped else "untap"
        host._log(
            actor,
            f"permanent.{operation}",
            f"{card.ref} was {operation}ped.",
            dict(object=card.ref, reason=reason),
            importance=1,
            changed_objects=[card.object_id],
        )
    if untap_restraint is not None:
        from .rules.untap_permissions import commit_source_untap_restraint
        commit_source_untap_restraint(host, untap_restraint, (subject,))
    if activation_lock_source_id is not None:
        from .continuous_effect_state import commit_resolved_activation_prohibition
        commit_resolved_activation_prohibition(host, source_id=activation_lock_source_id, subject=subject)
    return card.ref


def _tap_events_enabled(host: TapStateHost) -> bool:
    """Reject incompatible ledgers before mutating a tap instruction."""
    version = getattr(host.state, "tap_state_event_version", None)
    if version is None:
        return False
    if type(version) is not int or version != 1:
        raise TapStateError("Unsupported tap-state occurrence version")
    return True


def _publish_tap_batch(
    host: TapStateHost, pending: list[Any], tapped_contexts: list[dict[str, Any]],
) -> None:
    if tapped_contexts:
        from .rules.grouped_tapped_merfolk import collect_grouped_tap_triggers

        pending.extend(collect_grouped_tap_triggers(host, tapped_contexts))
    if pending:
        from .trigger_processing import enqueue_trigger_batch

        enqueue_trigger_batch(host, pending)


def dispatch_tap_state_occurrence(
    host: TapStateHost, card: Any, *, tapped: bool, reason: str,
    declared_attacker: bool = False, trigger_batch: list[Any] | None = None,
    power_context=None,
) -> dict[str, Any] | None:
    """Publish an actual committed transition through the shared trigger owner.

    Entry state and rollback do not call this boundary. Coordinated groups
    commit every member before invoking it so discovery sees the whole event.
    """
    enabled = _tap_events_enabled(host)
    from .soulbond_state import reconcile_soulbond_pairs
    reconcile_soulbond_pairs(host)

    if not enabled:
        return None
    context = tap_state_occurrence_context(
        host, card, reason=reason, declared_attacker=declared_attacker,
    )
    if tapped:
        from .rules.first_tap_untap import capture_first_tap
        context.update(capture_first_tap(host, card))
        if power_context is not None:
            from .crew import PowerTapOccurrence

            if type(power_context) is not PowerTapOccurrence or declared_attacker:
                raise TapStateError("Expected a contribution to a power tap cost")
            context.update(power_context.context_for(card, host.state))
    from .trigger_processing import collect_trigger_items
    pending = collect_trigger_items(
        host, "permanent.tap" if tapped else "permanent.untap", context,
        sources=sorted(host._semantic_event_sources(), key=lambda source: source.object_id),
    )
    if trigger_batch is not None:
        trigger_batch.extend(pending)
    else:
        _publish_tap_batch(host, pending, [context] if tapped else [])
    return context


def tap_state_occurrence_context(
    host: TapStateHost, card: Any, *, reason: str, declared_attacker: bool = False,
) -> dict[str, Any]:
    """Seal one committed member for semantic and delayed trigger collectors."""
    data = read_characteristic_fields(host, card, ("type_line", "colors", "keywords"))
    types, subtypes, supertypes = host._type_parts(str(data.get("type_line") or ""))
    return {
        "card": card.ref,
        "card_object_id": card.object_id,
        "card_object_identity": card.logical_object_id,
        "controller": card.controller,
        "owner": card.owner,
        "types": sorted(types),
        "subtypes": sorted(subtypes),
        "supertypes": sorted(supertypes),
        "colors": list(data.get("colors", ())),
        "keywords": list(data.get("keywords", ())),
        "token": card.is_token,
        "active_player": host.state.active_player,
        "player": host.state.active_player,
        "phase": host.state.phase,
        "step": host.state.step,
        "declared_attacker": declared_attacker,
        REASON_FIELD: reason,
    }
def dispatch_tapped_cost_group(
    host: TapStateHost, cards: Iterable[Any], *, reason: str,
    power_cost=None,
) -> None:
    """Discover a simultaneous tap cost only after its full group commits."""

    dispatch_tap_state_group(host, cards, tapped=True, reason=reason, power_cost=power_cost)


def dispatch_tap_state_group(
    host: TapStateHost, cards: Iterable[Any], *, tapped: bool, reason: str,
    power_cost=None,
) -> None:
    """Announce an explicitly simultaneous instruction's committed members."""

    synchronize_control_effects(host, reason="simultaneous source tap states changed")
    dispatch_tap_state_members(
        host, sorted(cards, key=lambda value: value.object_id), tapped=tapped, reason=reason,
        power_cost=power_cost,
    )


def dispatch_tap_state_members(
    host: TapStateHost, cards: Iterable[Any], *, tapped: bool, reason: str,
    declared_attacker: bool = False,
    power_cost=None,
) -> None:
    """Collect member and group triggers before the shared APNAP placement."""
    # Validate the entire committed set before first-tap history or trigger
    # discovery can observe a prefix. Callers supply only changed members.
    members = tuple(cards)
    power_context = None
    if _tap_events_enabled(host):
        if type(tapped) is not bool:
            raise TapStateError("Committed tap direction must be boolean")
        for member in members:
            if (host.state.cards.get(member.object_id) is not member
                    or member.zone != "battlefield" or member.phased_out
                    or member.tapped is not tapped):
                raise TapStateError("Tap occurrence requires a current committed permanent")
        if power_cost is not None:
            from .crew import PowerTapOccurrence

            if (type(power_cost) is not PowerTapOccurrence or not tapped or declared_attacker
                    or len(members) != len(power_cost.plan.selected)
                    or {(m.object_id, m.ref, m.logical_object_id) for m in members}
                    != {(c.object_id, c.object_ref, c.logical_object_id) for c in power_cost.plan.selected}):
                raise TapStateError("Expected the complete committed Crew or Saddle group")
            power_context = power_cost.publish(host)
    pending: list[Any] = []
    contexts = []
    # A simultaneous instruction may name the same permanent through several
    # selectors. Its state changes once. A later instruction has its own set.
    seen: set[str] = set()
    for card in members:
        if card.object_id in seen:
            continue
        seen.add(card.object_id)
        context = dispatch_tap_state_occurrence(
            host, card, tapped=tapped, reason=reason, declared_attacker=declared_attacker,
            trigger_batch=pending, power_context=power_context,
        )
        if context is not None:
            contexts.append(context)
    _publish_tap_batch(host, pending, contexts if tapped else [])


def untap_all_creatures(
    host: TapStateHost, *, actor: str, reason: str
) -> list[str]:
    """Commit the represented phased-in effective-creature untap set."""
    _tap_events_enabled(host)

    changed: list[str] = []
    for seat in host.active_seats:
        for object_id in host.state.players[seat].zones["battlefield"]:
            card = host.state.cards[object_id]
            card_types = host._type_parts(
                str(host._effective_card_data(card).get("type_line") or "")
            )[0]
            if card.phased_out or "creature" not in card_types:
                continue
            if untap_permanent(
                host, card, actor=actor, reason=reason
            ):
                changed.append(object_id)
    if changed:
        synchronize_control_effects(host, reason="simultaneous source tap states changed")
        dispatch_tap_state_members(
            host, (host.state.cards[object_id] for object_id in changed),
            tapped=False, reason=reason,
        )
        host._log(
            actor,
            "permanent.untap",
            f"Untapped {len(changed)} creature(s).",
            dict(
                objects=[
                    host.state.cards[object_id].ref
                    for object_id in changed
                ],
                reason=reason,
            ),
            importance=2,
            changed_objects=changed,
        )
    return [host.state.cards[object_id].ref for object_id in changed]


def shared_is_tapped(card: Any) -> bool:
    """Return True if ``card`` is tapped via attribute or ``annotations``."""
    if card is None:
        return False
    if bool(getattr(card, "tapped", False)):
        return True
    ann = getattr(card, "annotations", None)
    return isinstance(ann, Mapping) and bool(ann.get("tapped", False))
