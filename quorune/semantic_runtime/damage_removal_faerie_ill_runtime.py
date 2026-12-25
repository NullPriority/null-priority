"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-258`` (``p2-b6-18``).

Cards covered:
1. Faerie Slumber Party (Sorcery)
   - ``Return all creatures to their owners' hands. For each opponent who
     controlled a creature returned this way, you create two 1/1 blue Faerie
     creature tokens with flying and "This token can block only creatures
     with flying."``

2. Ill-Timed Explosion (Sorcery)
   - ``Draw two cards. Then you may discard two cards. When you do, Ill-Timed
     Explosion deals X damage to each creature, where X is the greatest mana
     value among cards discarded this way.``
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .semantic_runtime_helpers_03 import shared_bind_controller_source_fields as _bind_source_fields
from .op_guarded_effect_binder import make_op_guarded_effect_binder
from ..target_predicates import battlefield_creature_refs_from_cards

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

FAERIE_SLUMBER_PARTY_NAME = "Faerie Slumber Party"
FAERIE_SLUMBER_PARTY_TEMPLATE_ID = "p2-b6-18-faerie-slumber-party-v1"
FAERIE_SLUMBER_PARTY_OP = "p2_b6_18_faerie_slumber_party"
FAERIE_SLUMBER_PARTY_HANDLER_ID = "choice.p2_b6_18.faerie_slumber_party.v1"
FAERIE_SLUMBER_PARTY_CAPABILITY = (
    "spell.faerie_slumber_party.bounce_all_creatures_faerie_tokens"
)
FAERIE_SLUMBER_PARTY_EVENT = "p2.b6_18.faerie_slumber_party.resolved"
FAERIE_TOKEN_STATS_KEY = "p2_b6_18_faerie_slumber_party_records"
FAERIE_TOKEN_ORACLE_ID = "0f9a993f-1f2b-4b17-b415-e975b7873e18"

ILL_TIMED_EXPLOSION_NAME = "Ill-Timed Explosion"
ILL_TIMED_EXPLOSION_TEMPLATE_ID = "p2-b6-18-ill-timed-explosion-v1"
ILL_TIMED_EXPLOSION_OP = "p2_b6_18_ill_timed_explosion"
ILL_TIMED_EXPLOSION_DISCARD_OP = "p2_b6_18_ill_timed_explosion_discard"
ILL_TIMED_EXPLOSION_HANDLER_ID = "choice.p2_b6_18.ill_timed_explosion.v1"
ILL_TIMED_EXPLOSION_DISCARD_HANDLER_ID = (
    "choice.p2_b6_18.ill_timed_explosion_discard.v1"
)
ILL_TIMED_EXPLOSION_CAPABILITY = (
    "spell.ill_timed_explosion.draw_two_optional_discard_two_damage_creatures"
)
ILL_TIMED_EXPLOSION_DRAW_EVENT = "p2.b6_18.ill_timed_explosion.drawn"
ILL_TIMED_EXPLOSION_EVENT = "p2.b6_18.ill_timed_explosion.resolved"
ILL_TIMED_EXPLOSION_STATS_KEY = "p2_b6_18_ill_timed_explosion_records"

P2_B6_18_OPS: frozenset[str] = frozenset(
    {
        FAERIE_SLUMBER_PARTY_OP,
        ILL_TIMED_EXPLOSION_OP,
        ILL_TIMED_EXPLOSION_DISCARD_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state


from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence




from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_2de45d10 as _card_by_object_id_or_ref


from .semantic_runtime_helpers_01 import shared_card_record_for_1d70c5ca as _card_record_for




from .semantic_runtime_helpers_03 import shared_is_battlefield_creature_2713b122 as _is_battlefield_creature


def _card_mana_value(host_or_query: Any, card: Any) -> int:
    """Return integer mana value of ``card`` (CR 202.3; 0 for lands/unknown)."""
    if card is None:
        return 0
    for source in ("ann", "rec"):
        if source == "ann":
            obj = getattr(card, "annotations", None)
            if not isinstance(obj, Mapping):
                continue
            is_map = True
        else:
            obj = _card_record_for(host_or_query, card)
            if obj is None:
                continue
            is_map = False
        for key in ("mana_value", "cmc"):
            val = obj.get(key) if is_map else getattr(obj, key, None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return max(0, int(val))
    return 0


from .semantic_runtime_helpers_01 import shared_ensure_stats_list_09d7b894 as _ensure_stats_list


from .semantic_runtime_helpers_01 import shared_log_event_01936d56 as _log_event


def _next_object_id(state: Any) -> str:
    cards = getattr(state, "cards", None) or {}
    numeric = [int(k) for k in cards.keys() if isinstance(k, str) and k.isdigit()]
    return str((max(numeric) if numeric else 1000) + 1)


def _move_card_to_zone(
    sink: Any,
    card: Any,
    destination: str,
    dest_controller: str,
) -> None:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or dest_controller)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(
            oid, destination, controller=dest_controller
        )
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    dest_player = players.get(dest_controller)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault(destination, [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = destination
    card.controller = dest_controller
    card.tapped = False


def _move_creatures_to_owners_hands(
    sink: Any,
    creatures: list[Any],
) -> None:
    if not creatures:
        return
    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        owner_helper = ZoneTransitionOwner(sink)
        if hasattr(owner_helper, "move_cards_simultaneously"):
            object_ids = tuple(str(c.object_id) for c in creatures)
            dest_controllers = {
                str(c.object_id): str(getattr(c, "owner", None) or c.controller)
                for c in creatures
            }
            owner_helper.move_cards_simultaneously(
                object_ids,
                "hand",
                destination_controllers=dest_controllers,
            )
            return
    for card in creatures:
        owner = str(getattr(card, "owner", None) or card.controller)
        _move_card_to_zone(sink, card, "hand", owner)


def _create_faerie_token(
    sink: Any,
    controller: str,
    turn_sequence: int,
    token_index: int,
) -> Any:
    from ..entity_models import CardInstance

    state = _resolve_state(sink)
    oid = _next_object_id(state)
    ref = f"tok_faerie_{turn_sequence}_{token_index}_{oid}"
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=FAERIE_TOKEN_ORACLE_ID,
        printed_name="Faerie",
        marked_damage=0,
        annotations={
            "type_line": "Token Creature \u2014 Faerie",
            "power": 1,
            "toughness": 1,
            "colors": ["U"],
            "keywords": ["flying"],
            "abilities": ["This token can block only creatures with flying."],
            "can_block_only_flying": True,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
        is_token=True,
        entered_battlefield_turn_sequence=turn_sequence,
    )
    state.cards[oid] = token
    players = getattr(state, "players", {}) or {}
    pstate = players.get(controller)
    if pstate is not None:
        bf = pstate.zones.setdefault("battlefield", [])
        if oid not in bf:
            bf.append(oid)
    return token


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    return battlefield_creature_refs_from_cards(
        host_or_query,
        is_bf_creature_fn=_is_battlefield_creature,
    )


def legal_hand_cards(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ()
    hand = pstate.zones.get("hand") or ()
    refs = [
        str(card.ref)
        for oid in hand
        for card in (cards.get(oid),)
        if card is not None
        and getattr(card, "zone", None) == "hand"
        and getattr(card, "ref", None)
    ]
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FaerieSlumberPartyIntent:
    controller: str
    source_ref: str
    turn_sequence: int
    capability: str = FAERIE_SLUMBER_PARTY_CAPABILITY


@dataclass(frozen=True)
class IllTimedExplosionDrawIntent:
    controller: str
    source_ref: str
    count: int = 2
    capability: str = ILL_TIMED_EXPLOSION_CAPABILITY


@dataclass(frozen=True)
class IllTimedExplosionDiscardIntent:
    controller: str
    source_ref: str
    discard_refs: tuple[str, ...]
    capability: str = ILL_TIMED_EXPLOSION_CAPABILITY


P2_B6_18_INTENT_TYPES = (
    FaerieSlumberPartyIntent,
    IllTimedExplosionDrawIntent,
    IllTimedExplosionDiscardIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_faerie_slumber_party(
    sink: Any,
    intent: FaerieSlumberPartyIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    cards = getattr(state, "cards", None) or {}

    creatures = [
        card
        for card in cards.values()
        if _is_battlefield_creature(sink, card)
    ]
    creatures.sort(key=lambda c: str(getattr(c, "ref", "")))

    returned_refs = [str(c.ref) for c in creatures]
    controllers_of_returned = {
        str(getattr(c, "controller", "") or "")
        for c in creatures
        if getattr(c, "controller", None)
    }

    turn_order = tuple(getattr(state, "turn_order", ()) or ())
    if turn_order:
        ordered_seats = apnap_order(turn_order, actor)
    else:
        ordered_seats = tuple(sorted(getattr(state, "players", {}).keys()))

    qualifying_opponents = tuple(
        seat
        for seat in ordered_seats
        if seat != actor and seat in controllers_of_returned
    )

    _move_creatures_to_owners_hands(sink, creatures)

    created_token_refs: list[str] = []
    for opp_idx in range(len(qualifying_opponents)):
        for sub_idx in range(2):
            tok = _create_faerie_token(
                sink, actor, turn_seq, opp_idx * 2 + sub_idx + 1
            )
            created_token_refs.append(str(tok.ref))

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "returned_creature_refs": returned_refs,
        "returned_count": len(returned_refs),
        "qualifying_opponents": list(qualifying_opponents),
        "tokens_created_count": len(created_token_refs),
        "created_token_refs": created_token_refs,
        "turn_sequence": turn_seq,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, FAERIE_TOKEN_STATS_KEY).append(dict(details))

    _log_event(
        sink,
        actor,
        FAERIE_SLUMBER_PARTY_EVENT,
        (
            f"{FAERIE_SLUMBER_PARTY_NAME}: returned {len(returned_refs)} creature(s); "
            f"{len(qualifying_opponents)} qualifying opponent(s); "
            f"created {len(created_token_refs)} Faerie token(s)"
        ),
        details,
    )
    return actor, details


def _execute_ill_timed_explosion_draw(
    sink: Any,
    intent: IllTimedExplosionDrawIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    players = getattr(state, "players", {}) or {}
    pstate = players.get(actor)
    drawn_refs: list[str] = []

    if pstate is not None:
        library = pstate.zones.setdefault("library", [])
        cards = getattr(state, "cards", None) or {}
        for _ in range(max(0, int(intent.count))):
            if not library:
                break
            top_oid = library[-1]
            card = cards.get(top_oid)
            if card is None:
                library.pop()
                continue
            _move_card_to_zone(sink, card, "hand", actor)
            if getattr(card, "ref", None):
                drawn_refs.append(str(card.ref))

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "requested_count": max(0, int(intent.count)),
        "drawn_count": len(drawn_refs),
        "drawn_refs": drawn_refs,
    }
    _log_event(
        sink,
        actor,
        ILL_TIMED_EXPLOSION_DRAW_EVENT,
        f"{ILL_TIMED_EXPLOSION_NAME}: drew {len(drawn_refs)} card(s)",
        details,
    )
    return actor, details


def _execute_ill_timed_explosion_discard(
    sink: Any,
    intent: IllTimedExplosionDiscardIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller

    if not intent.discard_refs:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "did_discard_two": False,
            "discarded_refs": [],
            "x_value": 0,
            "damaged_creatures": {},
        }
        pstate = getattr(state, "players", {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, ILL_TIMED_EXPLOSION_STATS_KEY).append(
                dict(details)
            )
        _log_event(
            sink,
            actor,
            ILL_TIMED_EXPLOSION_EVENT,
            f"{ILL_TIMED_EXPLOSION_NAME}: declined to discard two cards",
            details,
        )
        return actor, details

    if len(intent.discard_refs) != 2 or len(set(intent.discard_refs)) != 2:
        raise SemanticNodeError(
            "Ill-Timed Explosion requires discarding either 0 or 2 distinct cards"
        )

    discarded_cards: list[Any] = []
    for ref in intent.discard_refs:
        card = _card_by_object_id_or_ref(sink, ref)
        if (
            card is None
            or getattr(card, "zone", None) != "hand"
            or getattr(card, "owner", None) != actor
        ):
            raise SemanticNodeError(
                f"Card {ref} is not in {actor}'s hand for Ill-Timed Explosion discard"
            )
        discarded_cards.append(card)

    mana_values = [_card_mana_value(sink, c) for c in discarded_cards]
    x_value = max(mana_values)
    discarded_refs = [str(c.ref) for c in discarded_cards]

    for card in discarded_cards:
        owner = str(getattr(card, "owner", None) or actor)
        _move_card_to_zone(sink, card, "graveyard", owner)

    cards = getattr(state, "cards", None) or {}
    damaged_creatures: dict[str, int] = {}
    if x_value > 0:
        creatures = [
            card
            for card in cards.values()
            if _is_battlefield_creature(sink, card)
        ]
        creatures.sort(key=lambda c: str(getattr(c, "ref", "")))
        for creature in creatures:
            creature.marked_damage = int(getattr(creature, "marked_damage", 0) or 0) + x_value
            damaged_creatures[str(creature.ref)] = x_value

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "did_discard_two": True,
        "discarded_refs": discarded_refs,
        "discarded_mana_values": mana_values,
        "x_value": x_value,
        "damaged_creatures": damaged_creatures,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, ILL_TIMED_EXPLOSION_STATS_KEY).append(
            dict(details)
        )
    _log_event(
        sink,
        actor,
        ILL_TIMED_EXPLOSION_EVENT,
        (
            f"{ILL_TIMED_EXPLOSION_NAME}: discarded {discarded_refs} "
            f"(X={x_value}), dealt {x_value} damage to {len(damaged_creatures)} creature(s)"
        ),
        details,
    )
    return actor, details


def execute_p2_b6_18_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, FaerieSlumberPartyIntent):
        return _execute_faerie_slumber_party(sink, intent)
    if isinstance(intent, IllTimedExplosionDrawIntent):
        return _execute_ill_timed_explosion_draw(sink, intent)
    if isinstance(intent, IllTimedExplosionDiscardIntent):
        return _execute_ill_timed_explosion_discard(sink, intent)
    raise TypeError(f"Unsupported p2_b6_18 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

bind_p2_b6_18_effect = make_op_guarded_effect_binder(P2_B6_18_OPS, _bind_source_fields)
