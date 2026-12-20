"""Verify a demonstrated mana cycle that pays to copy an untap ability."""

from collections.abc import Sequence
from dataclasses import dataclass

from .mana import MANA_COLORS
from .loop_transcript import public_effect_events
from .model import Event, GameState


COPY_MANA_EVENTS = frozenset({
    "priority.pass", "mana.ability", "mana.remaining", "stack.activate", "stack.trigger",
    "effect.optional_mana.paid", "stack.copy", "stack.resolve", "permanent.untap",
})


@dataclass(frozen=True, slots=True)
class PaidManaCopy:
    source: str
    mana_ability: str
    untap_ability: str
    copier: str
    copy_program: str
    payment: tuple[tuple[str, int], ...]
    bundle: tuple[tuple[str, int], ...]


def _mana_bundle(value, allowed):
    if not isinstance(value, dict) or not value or set(value) - set(allowed):
        return ()
    if any(type(amount) is not int or amount < 0 for amount in value.values()):
        return ()
    return tuple((color, value[color]) for color in allowed if value.get(color))


def public_paid_mana_copy(events: Sequence[Event], seat: str) -> PaidManaCopy | None:
    effects = public_effect_events(events, COPY_MANA_EVENTS, omit_passes=True)
    if effects is None:
        return None
    effects = [event for event in effects if event.code != "mana.remaining"]
    if (tuple(event.code for event in effects) != (
        "mana.ability", "stack.activate", "stack.trigger", "effect.optional_mana.paid", "stack.copy",
        "stack.resolve", "permanent.untap", "stack.resolve", "mana.ability", "permanent.untap", "stack.resolve",
    ) or any(event.actor != seat for event in effects)):
        return None
    mana, activate, trigger, paid, copy, payment_resolve, untap_copy, copy_resolve, refill, untap, resolved = (
        event.details for event in effects
    )
    source, mana_ability, untap_ability = (mana.get("source"), mana.get("ability"), activate.get("ability"))
    copier, copy_program = trigger.get("source"), trigger.get("semantic_program")
    base_ref, copy_ref, trigger_ref = activate.get("stack"), copy.get("copy_stack"), trigger.get("stack")
    bundle = _mana_bundle(mana.get("bundle"), MANA_COLORS)
    payment = _mana_bundle(paid.get("cost"), (*MANA_COLORS, "GENERIC"))
    untap_effects = [{"op": "untap", "card": "$source.zone_object"}]
    if (not all(isinstance(value, str) and value for value in (
        source, mana_ability, untap_ability, copier, copy_program, base_ref, copy_ref, trigger_ref,
    )) or len({base_ref, copy_ref, trigger_ref}) != 3
            or not payment or not bundle or mana != refill or mana.get("from") != "battlefield" or mana.get("cost_objects")
            or activate.get("source") != source or activate.get("from") != "battlefield"
            or any(activate.get(key) for key in ("targets", "modes", "cost_objects", "mana_sources", "life_paid",
                                               "energy_paid", "source_counter_cost"))
            or trigger.get("event") != "ability.nonmana.activated"
            or copy.get("source_stack") != base_ref or copy.get("targets") != []
            or payment_resolve.get("stack") != trigger_ref or payment_resolve.get("effects") != []
            or copy_resolve.get("stack") != copy_ref or copy_resolve.get("effects") != untap_effects
            or resolved.get("stack") != base_ref or resolved.get("effects") != untap_effects
            or untap_copy.get("object") != source or untap.get("object") != source):
        return None
    return PaidManaCopy(source, mana_ability, untap_ability, copier, copy_program, payment, bundle)


def paid_mana_copy_pass_bounds(events: Sequence[Event]) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """Locate the three priority rounds inside a verified public receipt."""
    _, _, payment, paid, _, copied, _, copy_resolved, refill, _, original_resolved = (
        event.event_id for event in events if event.code not in {"decision.response", "priority.pass", "mana.remaining"}
    )
    # The last round starts after the refill, since the earlier decision at
    # the same epoch was answered by a mana activation.
    return (payment, copied, refill), (paid, copy_resolved, original_resolved)


def witnessed_paid_mana_copy(
    state: GameState, seat: str,
) -> tuple[PaidManaCopy, tuple[Sequence[Event], Sequence[Event]]] | None:
    if state.stack or not any(event.code == "stack.copy" for event in state.events[-32:]):
        return None
    history = state.events[-100:]
    starts = [index for index, event in enumerate(history) if event.code == "mana.ability"]
    if len(starts) < 4:
        return None
    first, second = starts[-4], starts[-2]
    earlier, latest = history[first:second], history[second:]
    current = public_paid_mana_copy(latest, seat)
    if current is None or public_paid_mana_copy(earlier, seat) != current:
        return None
    public = {card.ref for card in state.cards.values() if card.zone == "battlefield"
              and card.controller == seat and not card.face_down and not card.phased_out}
    return (current, (earlier, latest)) if {current.source, current.copier} <= public else None
