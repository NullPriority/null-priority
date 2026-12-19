from __future__ import annotations

"""Seal paid spell mana and capture its triggers before later casting costs."""

from contextlib import contextmanager
from contextvars import ContextVar

from ...characteristic_read_frames import memoized_characteristic_read
from ...expend_model import EXPEND_CAPABILITY, SPELL_MANA_PAYMENT_EVENT, SpellManaPaymentEvent
from ...mana_restrictions import bind_exiled_spell_mana_spending, granted_spell_mana_spend_context
from ...turn_history import current_turn_history_events
from ..event_subscriptions import FixedEventSubscriptionSet
from ..mana_pool_payment import ManaPoolAllocation


_GRAVEYARD_MANA_PERMISSION = ContextVar("quorune_resolving_graveyard_mana_permission", default=None)


@contextmanager
def resolving_graveyard_mana_permission(host, caster, card):
    """Bind only the resolving offer or payment for this card incarnation."""
    if card.zone != "graveyard":
        raise ValueError("The resolving mana permission requires its current graveyard card")
    token = _GRAVEYARD_MANA_PERMISSION.set((host, caster, card.object_id, card.logical_object_id))
    try:
        yield
    finally:
        _GRAVEYARD_MANA_PERMISSION.reset(token)


def _exile_cast_mana_relevant(host):
    from ...mana_provenance import mana_provenance_lots
    from ...mana_spend_rules import EXILE_CAST_MANA_CAPABILITY, EXILE_CAST_MANA_RESTRICTION

    if any(lot.restriction == EXILE_CAST_MANA_RESTRICTION
           for player in host.state.players.values() if player.in_game
           for lot in mana_provenance_lots(player)):
        return True
    return any(EXILE_CAST_MANA_CAPABILITY in program.capability_dependencies
               and host.semantic_program_is_current_trusted(program)
               for program in host.semantics.programs_for_event("activate"))


def _card_has_devoid(host, card) -> bool:
    keywords = getattr(card, "keywords", ()) or ()
    effective_fn = getattr(host, "_effective_card_data", None)
    if callable(effective_fn):
        keywords = effective_fn(card).get("keywords") or keywords
    return any(str(k).casefold() == "devoid" for k in keywords)


def cast_mana_spend_context(host, seat, card, type_line):
    """Bind spend permission while the offered or announced cast is still in its origin zone."""
    context = host._spell_mana_spend_context(type_line)
    if _card_has_devoid(host, card):
        from ...mana_restrictions import with_devoid_spell_fact

        context = with_devoid_spell_fact(context)
    if card.zone == "graveyard":
        from .source_placement import _CastAffordabilityHost

        authority_host = host.original if isinstance(host, _CastAffordabilityHost) else host
        grant = _GRAVEYARD_MANA_PERMISSION.get()
        if grant is not None and grant[0] is authority_host and grant[1:] == (seat, card.object_id, card.logical_object_id):
            return granted_spell_mana_spend_context(context, seat)
    if card.zone == "exile":
        from ...mana_restrictions import with_exile_cast_origin

        if _exile_cast_mana_relevant(host):
            context = with_exile_cast_origin(context)
        from ...private_opponent_library_cast_model import has_private_opponent_library_mana_waiver

        if has_private_opponent_library_mana_waiver(host, actor=seat, card=card):
            permission = getattr(card, "annotations", {}).get("temporary_play_permission", {})
            if permission.get("schema_version") == 3:
                return granted_spell_mana_spend_context(context, seat, color_only=True)
            return bind_exiled_spell_mana_spending(context, payer=seat)
        from ..share_the_spoils import share_the_spoils_spend_context

        context = share_the_spoils_spend_context(host, seat, card, context)
    return context


def _chosen_monocolored_mana_relevant(host, seat):
    from ...mana_provenance import mana_provenance_lots
    from ...mana_spend_rules import CHOSEN_MONOCOLORED_RESTRICTION, MULTICOLORED_RESTRICTION

    tracked = (MULTICOLORED_RESTRICTION, "colorless_spell_only", "colorless_spell_or_ability",
               "colorless_eldrazi_spell_or_ability", "face_down_or_turn_creature_up",
               "kicked_spell_only", "nonowned_spell_only", "instant_sorcery_or_kicked", "instant_sorcery_or_disturb",
               "prohibit_spell_from_hand", "nonhand_spell_only", "graveyard_spell_only", "devoid_spell_only",
               "commander_spell_only", "colorless_or_c_cost_only",
               "spell_five_or_x", "creature_four_or_x", "x_cost_only")
    player = host.state.players[seat]
    if any(lot.restriction and (lot.restriction in tracked
                                or lot.restriction.startswith(CHOSEN_MONOCOLORED_RESTRICTION + "|"))
           for lot in mana_provenance_lots(player)):
        return True
    # The affordability adapter delegates activation reads to its underlying host.
    from .source_placement import _CastAffordabilityHost

    read_host = host.original if isinstance(host, _CastAffordabilityHost) else host
    def board_has_restricted_offer():
        return any(
            ability.mana_spend_restriction in (CHOSEN_MONOCOLORED_RESTRICTION, *tracked)
            for oid in player.zones["battlefield"]
            for card in (host.state.cards[oid],)
            if not card.phased_out and card.controller == seat
            for ability in host._activated_abilities(card)
        )

    return memoized_characteristic_read(
        read_host, ("chosen-monocolored-mana-source", seat), board_has_restricted_offer,
    )


def spell_payment_colors(host, seat, card, spend_context, *, face_down=False, option=None, origin=None):
    if not _chosen_monocolored_mana_relevant(host, seat):
        return spend_context
    from dataclasses import replace
    from ...mana_restrictions import with_spell_spend_colors

    view = card if card.zone == "stack" else replace(card, zone="stack", controller=seat)
    face_down = face_down or (card.zone == "stack" and card.face_down)
    effective = {} if face_down else host._effective_card_data(view)
    colors = tuple(effective.get("colors") or ())
    from ...selection.exile_cast import mana_value_of_cost
    from ...errors import GameRuleError

    # X in the spell's own cost qualifies even when zero was announced.
    cost = str(effective.get("mana_cost") or "")
    try:
        base = mana_value_of_cost(cost)
        spell_cost = ("X" if mana_value_of_cost(cost, x_value=1) != base
                      else "5+" if base >= 5 else "4" if base >= 4 else "")
    except GameRuleError:
        spell_cost = ""
    from ...kicker import KICKER_MECHANIC_ID
    from ...multikicker_model import MULTIKICKER_FIELD, validate_multikicker_fact

    # Both callers supply the engine-built option, never the player submission.
    option = option or {}
    multiple = option.get(MULTIKICKER_FIELD)
    kicked = option.get("kind") == KICKER_MECHANIC_ID or (
        multiple is not None and validate_multikicker_fact(multiple)["count"] > 0
    )
    disturbed = option.get("kind") == "alternate" and option.get("disturb") is not None
    owner = getattr(card, "owner", None)
    foreign = owner in host.state.players and owner != seat
    from_zone = origin if origin is not None else card.zone
    own_graveyard = from_zone == "graveyard" and owner == seat
    devoid = any(str(kw).casefold() == "devoid" for kw in (effective.get("keywords") or ()))
    has_c = "{C}" in cost
    commander = bool(getattr(card, "is_commander", False))
    flags = (
        ("K" if kicked else "")
        + ("D" if disturbed else "")
        + ("F" if foreign else "")
        + ("G" if own_graveyard else "")
        + ("V" if devoid else "")
        + ("C" if has_c else "")
        + ("M" if commander else "")
    )
    nonhand = from_zone in {"library", "exile", "command", "graveyard", "stack"}
    return with_spell_spend_colors(spend_context, colors, face_down=face_down, cast_flags=flags,
                                   nonhand=nonhand, spell_cost=spell_cost)


def cast_cost_option_mana_spend_context(host, seat, card, selected_type_line, *,
                                       option=None, suppress_opponent_exile_mana=False, face_down=False):
    """Use the selected face's type when estimating a spell's mana payment."""
    type_line = selected_type_line
    if type_line is None:
        type_line = host._effective_card_data(card).get("type_line") or ""
    from ...opponent_library_exile import LEGACY_FREE_EXILE_CAST_FIELD, opponent_library_exile_spend_context

    context = spell_payment_colors(host, seat, card,
        cast_mana_spend_context(host, seat, card, str(type_line)), face_down=face_down, option=option)
    if suppress_opponent_exile_mana or (option or {}).get(LEGACY_FREE_EXILE_CAST_FIELD):
        return context
    return opponent_library_exile_spend_context(host.state, seat, card, context, selected_type_line=type_line)


def current_spell_mana_paid(history, *, turn_sequence, player):
    if history is None or history.spell_mana_history_version != 1:
        return None
    return sum(event.amount for event in current_turn_history_events(history,
        turn_sequence=turn_sequence,kind='spell_mana_spent') if event.actor == player)


def capture_spell_mana_payment(host, *, player, paid: ManaPoolAllocation):
    history=host.state.turn_history
    before=current_spell_mana_paid(history,turn_sequence=host.state.turn_sequence,player=player)
    if before is None:
        return []
    total = sum(amount for _, amount in paid.units)
    if total == 0:
        return []
    event=SpellManaPaymentEvent(player,before,before+total)
    host._record_turn_history('spell_mana_spent',actor=player,amount=total)
    triggers=[]
    host._dispatch_semantic_event(SPELL_MANA_PAYMENT_EVENT,event.to_context(),trigger_batch=triggers)
    return triggers


def expend_runtime_dependencies(program):
    subscriptions=FixedEventSubscriptionSet.from_condition(program.event_condition)
    events=(child.event for child in subscriptions.subscriptions) if subscriptions else (program.event,)
    return (EXPEND_CAPABILITY,) if SPELL_MANA_PAYMENT_EVENT in events else ()
