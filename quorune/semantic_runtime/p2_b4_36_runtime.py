"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-156`` (``p2-b4-36``).

Cards covered:
1. Moonlight Bargain (``444dea65-9be7-4b64-afd1-eebe44b285be``)
   - ``Look at the top five cards of your library. For each card, put that card
     into your graveyard unless you pay 2 life. Then put the rest into your
     hand.``

2. Myth Unbound (``83e047ac-aaa9-4bd8-9ea0-49761d39139c``)
   - ``Your commander costs {1} less to cast for each time it's been cast from
     the command zone this game.``
   - ``Whenever your commander is put into the command zone from anywhere, draw
     a card.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..commander_cast_counts import command_zone_tax, physical_cast_count
from ..model import StackItem
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MOONLIGHT_BARGAIN_ORACLE_ID = "444dea65-9be7-4b64-afd1-eebe44b285be"
MOONLIGHT_BARGAIN_NAME = "Moonlight Bargain"
MOONLIGHT_BARGAIN_CAPABILITY = (
    "spell.moonlight_bargain.look_five_pay_life_or_graveyard_rest_hand"
)
MOONLIGHT_BARGAIN_TEMPLATE_ID = "p2-b4-36-moonlight-bargain-resolve-v1"
MOONLIGHT_BARGAIN_OP = "p2_b4_36_moonlight_bargain"
MOONLIGHT_BARGAIN_HANDLER_ID = "choice.p2_b4_36.moonlight_bargain.v1"
MOONLIGHT_BARGAIN_EVENT = "p2.b4_36.moonlight_bargain.resolved"
MOONLIGHT_BARGAIN_LOOK_COUNT = 5
MOONLIGHT_BARGAIN_LIFE_COST = 2

MYTH_UNBOUND_ORACLE_ID = "83e047ac-aaa9-4bd8-9ea0-49761d39139c"
MYTH_UNBOUND_NAME = "Myth Unbound"
MYTH_UNBOUND_COST_CAPABILITY = "static.myth_unbound.commander_cost_reduction"
MYTH_UNBOUND_COST_TEMPLATE_ID = "p2-b4-36-myth-unbound-cost-reduction-v1"
MYTH_UNBOUND_COST_OP = "p2_b4_36_myth_unbound_cost_reduction"

MYTH_UNBOUND_DRAW_CAPABILITY = "trigger.myth_unbound.commander_to_command_zone_draw"
MYTH_UNBOUND_DRAW_TEMPLATE_ID = "p2-b4-36-myth-unbound-command-zone-draw-v1"
MYTH_UNBOUND_DRAW_OP = "p2_b4_36_myth_unbound_command_zone_draw"
MYTH_UNBOUND_DRAW_HANDLER_ID = "choice.p2_b4_36.myth_unbound_draw.v1"
MYTH_UNBOUND_DRAW_EVENT = "p2.b4_36.myth_unbound.command_zone_draw"

P2_B4_36_ORACLE_IDS: dict[str, str] = {
    MOONLIGHT_BARGAIN_NAME: MOONLIGHT_BARGAIN_ORACLE_ID,
    MYTH_UNBOUND_NAME: MYTH_UNBOUND_ORACLE_ID,
}

P2_B4_36_OPS: frozenset[str] = frozenset(
    {
        MOONLIGHT_BARGAIN_OP,
        MYTH_UNBOUND_DRAW_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


def _card_name(card: Any) -> str:
    return str(getattr(card, "printed_name", "") or "")


def _is_myth_unbound(card: Any) -> bool:
    if card is None:
        return False
    return (
        getattr(card, "oracle_id", None) == MYTH_UNBOUND_ORACLE_ID
        or _card_name(card) == MYTH_UNBOUND_NAME
    )


def _log_event(
    sink: Any,
    actor: str,
    kind: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, kind, summary, dict(details))
        return
    state = _resolve_state(sink)
    from ..model import Event

    events = getattr(state, "events", None)
    if isinstance(events, list):
        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0)),
                turn_sequence=int(getattr(state, "turn_sequence", 0)),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "")),
                step=str(getattr(state, "step", "")),
                actor=actor,
                code=kind,
                summary=summary,
                details=dict(details),
            )
        )


def top_library_refs(
    host_or_query: Any,
    player_seat: str,
    count: int = MOONLIGHT_BARGAIN_LOOK_COUNT,
) -> tuple[str, ...]:
    """Return up to ``count`` refs from the top of ``player_seat``'s library, top-to-bottom."""
    if count <= 0:
        return ()
    state = _resolve_state(host_or_query)
    player_state = state.players.get(player_seat)
    if player_state is None:
        return ()
    library = player_state.zones.get("library", ())
    if not library:
        return ()
    refs: list[str] = []
    for oid in reversed(library[-count:]):
        card = state.cards.get(oid)
        if card is not None and card.zone == "library":
            refs.append(card.ref)
    return tuple(refs)


def player_life(host_or_query: Any, player_seat: str) -> int:
    state = _resolve_state(host_or_query)
    player_state = state.players.get(player_seat)
    if player_state is None:
        return 0
    return int(player_state.life)


def _myth_unbound_permanents_controlled_by(
    host_or_query: Any,
    controller: str,
    *,
    exclude_refs: Sequence[str] = (),
) -> tuple[Any, ...]:
    excluded = frozenset(exclude_refs)
    state = _resolve_state(host_or_query)
    found: list[Any] = []
    for card in state.cards.values():
        if card.zone != "battlefield":
            continue
        if card.controller != controller:
            continue
        if card.ref in excluded:
            continue
        if _is_myth_unbound(card):
            found.append(card)
    found.sort(key=lambda c: c.ref)
    return tuple(found)


def _commander_cast_count_this_game(state: Any, commander_card: Any) -> int:
    """Return how many times ``commander_card`` has been cast from the command zone."""
    owner = getattr(commander_card, "owner", None)
    if not isinstance(owner, str) or owner not in state.players:
        return 0
    return physical_cast_count(state, owner, commander_card)


def myth_unbound_commander_cost_reduction(
    host_or_query: Any,
    commander_card: Any,
    *,
    caster: str | None = None,
) -> int:
    """Return the generic mana cost reduction provided by Myth Unbound (CR 601.2f, 903.8).

    Applies even when cast from a zone other than the command zone (ruling 2018-07-13)
    and even when another player casts the commander (ruling 2018-12-07).
    """
    del caster  # Ruling 2018-12-07: applies to any player casting the commander.
    if commander_card is None or not getattr(commander_card, "is_commander", False):
        return 0
    state = _resolve_state(host_or_query)
    owner = getattr(commander_card, "owner", None)
    if not isinstance(owner, str) or owner not in state.players:
        return 0
    myth_count = len(_myth_unbound_permanents_controlled_by(state, owner))
    if myth_count == 0:
        return 0
    times_cast = _commander_cast_count_this_game(state, commander_card)
    return myth_count * times_cast


def effective_commander_tax_after_myth_unbound(
    host_or_query: Any,
    commander_card: Any,
    *,
    caster: str | None = None,
) -> int:
    """Return the net generic mana increase after commander tax and Myth Unbound (minimum 0)."""
    state = _resolve_state(host_or_query)
    actor = caster if isinstance(caster, str) and caster in state.players else getattr(commander_card, "owner", "")
    if not isinstance(actor, str) or actor not in state.players:
        return 0
    base_tax = command_zone_tax(state, actor, commander_card)
    reduction = myth_unbound_commander_cost_reduction(state, commander_card, caster=actor)
    return max(0, base_tax - reduction)


def myth_unbound_command_zone_triggers(
    host_or_query: Any,
    *,
    moved_card_ref: str,
    owner: str,
    from_zone: str,
    destination_zone: str,
    myth_unbound_left_simultaneously_refs: Sequence[str] = (),
    active_seat: str | None = None,
    stack_id_prefix: str = "myth-unbound-trigger",
) -> tuple[StackItem, ...]:
    """Build trigger ``StackItem``s when ``owner``'s commander enters the command zone.

    Per ruling 2018-07-13, any Myth Unbound that left the battlefield at the
    same time as the commander is excluded via ``myth_unbound_left_simultaneously_refs``.
    """
    if destination_zone != "command" or from_zone == "command":
        return ()
    state = _resolve_state(host_or_query)
    commander_card = _card_by_ref(state, moved_card_ref)
    if commander_card is None or not getattr(commander_card, "is_commander", False):
        return ()
    if getattr(commander_card, "owner", None) != owner:
        return ()
    player_state = state.players.get(owner)
    if player_state is None or not getattr(player_state, "in_game", True):
        return ()

    sources = _myth_unbound_permanents_controlled_by(
        state,
        owner,
        exclude_refs=myth_unbound_left_simultaneously_refs,
    )
    if not sources:
        return ()

    turn_order = tuple(getattr(state, "turn_order", ()))
    current_active = active_seat or getattr(state, "active_player", owner)
    if turn_order and current_active in turn_order:
        _ordered = apnap_order(turn_order, current_active)
        if owner not in _ordered:
            return ()

    items: list[StackItem] = []
    for idx, perm in enumerate(sources, start=1):
        effect = {
            "op": MYTH_UNBOUND_DRAW_OP,
            "p2_b4_36_version": 1,
            "player": owner,
            "_actor": owner,
            "_source_ref": perm.ref,
            "_commander_ref": moved_card_ref,
        }
        sid = str(f"{stack_id_prefix}-{perm.ref}-{idx}")
        items.append(
            StackItem(
                stack_id=sid,
                ref=sid,
                kind="triggered_ability",
                controller=owner,
                label=f"{MYTH_UNBOUND_NAME}: draw a card.",
                source_object_id=perm.object_id,
                card_object_id=None,
                context={"effects": [effect]},
            )
        )
    return tuple(items)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MoonlightBargainIntent:
    actor: str
    source_ref: str
    pay_refs: tuple[str, ...]
    graveyard_refs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MythUnboundDrawIntent:
    actor: str
    source_ref: str
    commander_ref: str
    count: int = 1


P2_B4_36_INTENT_TYPES: tuple[type[Any], ...] = (
    MoonlightBargainIntent,
    MythUnboundDrawIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_36_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_36_OPS:
        return None
    if raw_effect.get("p2_b4_36_version") != 1:
        raise SemanticNodeError(f"{op} requires p2_b4_36_version == 1")

    state = _resolve_state(host)
    controller = getattr(item, "controller", None)
    actor = raw_effect.get("_actor") or controller
    if actor == "$controller":
        actor = controller
    if type(actor) is not str or not actor:
        raise SemanticNodeError(f"{op} requires a valid controller")

    source_ref = str(raw_effect.get("_source_ref") or "")
    if not source_ref:
        src_oid = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None)
        if src_oid is not None and src_oid in state.cards:
            source_ref = state.cards[src_oid].ref
        else:
            source_ref = str(getattr(item, "stack_id", "") or op)

    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    if op == MOONLIGHT_BARGAIN_OP and "_looked_refs" not in bound:
        bound["_looked_refs"] = top_library_refs(host, actor, MOONLIGHT_BARGAIN_LOOK_COUNT)
        bound.setdefault("_index", 0)
        bound.setdefault("_pay_refs", ())
        bound.setdefault("_graveyard_refs", ())
    return bound


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_moonlight_bargain(
    sink: Any,
    intent: MoonlightBargainIntent,
) -> tuple[str, dict[str, Any]]:
    from ..zone_transition_model import ZoneTransitionKind
    from ..zone_transitions import ZoneTransitionOwner

    state = _resolve_state(sink)
    player_state = state.players.get(intent.actor)
    if player_state is None:
        raise SemanticNodeError(f"{MOONLIGHT_BARGAIN_NAME}: unknown player {intent.actor}")

    tx_owner = ZoneTransitionOwner(sink)
    to_graveyard: list[Any] = []
    to_hand: list[Any] = []
    seen_oids: set[str] = set()
    life_paid = 0

    for ref in intent.graveyard_refs:
        card = _card_by_ref(sink, ref)
        if card is None or card.zone != "library" or card.owner != intent.actor:
            continue
        if card.object_id in seen_oids:
            continue
        seen_oids.add(card.object_id)
        to_graveyard.append(card)

    for ref in intent.pay_refs:
        card = _card_by_ref(sink, ref)
        if card is None or card.zone != "library" or card.owner != intent.actor:
            continue
        if card.object_id in seen_oids:
            continue
        seen_oids.add(card.object_id)
        if player_state.life >= MOONLIGHT_BARGAIN_LIFE_COST:
            player_state.life -= MOONLIGHT_BARGAIN_LIFE_COST
            life_paid += MOONLIGHT_BARGAIN_LIFE_COST
            to_hand.append(card)
        else:
            # CR 119.4 fail-closed: cannot pay 2 life, put into graveyard instead.
            to_graveyard.append(card)

    graveyard_refs: list[str] = []
    if to_graveyard:
        tx_owner.move_cards_simultaneously(
            [(c.object_id, "graveyard") for c in to_graveyard],
            reason=MOONLIGHT_BARGAIN_NAME,
            transition_kinds={c.object_id: ZoneTransitionKind.ORDINARY for c in to_graveyard},
        )
        graveyard_refs = [c.ref for c in to_graveyard]

    hand_refs: list[str] = []
    if to_hand:
        tx_owner.move_cards_simultaneously(
            [(c.object_id, "hand") for c in to_hand],
            reason=MOONLIGHT_BARGAIN_NAME,
            transition_kinds={c.object_id: ZoneTransitionKind.ORDINARY for c in to_hand},
        )
        hand_refs = [c.ref for c in to_hand]

    details = {
        "outcome": "resolved",
        "source_ref": intent.source_ref,
        "graveyard_refs": tuple(graveyard_refs),
        "hand_refs": tuple(hand_refs),
        "life_paid": life_paid,
    }
    _log_event(
        sink,
        intent.actor,
        MOONLIGHT_BARGAIN_EVENT,
        (
            f"{MOONLIGHT_BARGAIN_NAME}: {len(graveyard_refs)} card(s) to graveyard, "
            f"{len(hand_refs)} card(s) to hand, {intent.actor} paid {life_paid} life"
        ),
        details,
    )
    return intent.actor, details


def _execute_myth_unbound_draw(
    sink: Any,
    intent: MythUnboundDrawIntent,
) -> tuple[str, dict[str, Any]]:
    from ..zone_transition_model import ZoneTransitionKind
    from ..zone_transitions import ZoneTransitionOwner

    state = _resolve_state(sink)
    player_state = state.players.get(intent.actor)
    if player_state is None:
        raise SemanticNodeError(f"{MYTH_UNBOUND_NAME}: unknown player {intent.actor}")

    drawn_refs: list[str] = []
    tx_owner = ZoneTransitionOwner(sink)
    for _ in range(max(0, intent.count)):
        top_refs = top_library_refs(sink, intent.actor, 1)
        if not top_refs:
            break
        card = _card_by_ref(sink, top_refs[0])
        if card is None:
            break
        tx_owner.move_card(
            card.object_id,
            "hand",
            reason=MYTH_UNBOUND_NAME,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        drawn_refs.append(card.ref)

    details = {
        "outcome": "resolved" if drawn_refs else "empty_library",
        "source_ref": intent.source_ref,
        "commander_ref": intent.commander_ref,
        "drawn_refs": tuple(drawn_refs),
        "drawn_count": len(drawn_refs),
    }
    _log_event(
        sink,
        intent.actor,
        MYTH_UNBOUND_DRAW_EVENT,
        f"{MYTH_UNBOUND_NAME}: {intent.actor} drew {len(drawn_refs)} card(s)",
        details,
    )
    return intent.actor, details


def execute_p2_b4_36_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, MoonlightBargainIntent):
        return _execute_moonlight_bargain(sink, intent)
    if isinstance(intent, MythUnboundDrawIntent):
        return _execute_myth_unbound_draw(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_36 intent: {type(intent).__name__}")
