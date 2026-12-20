"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-120`` (``p2-b3-60``).

Cards covered:
1. Kaima, the Fractured Calm (``3d8f9b58-d011-4ed2-99ae-c626243fab26``, NEC)
   - ``At the beginning of your end step, goad each creature your opponents
     control that's enchanted by an Aura you control. Put a +1/+1 counter on
     Kaima for each creature goaded this way.``

2. Kosei, Penitent Warlord (``41f7e725-bdb8-4c3a-adc7-a8184ec7c394``, NEC)
   - ``As long as Kosei is enchanted, equipped, and has a counter on it,
     Kosei has "Whenever Kosei deals combat damage to an opponent, you draw
     that many cards and Kosei deals that much damage to each other
     opponent."``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

KAIMA_ORACLE_ID = "3d8f9b58-d011-4ed2-99ae-c626243fab26"
KAIMA_NAME = "Kaima, the Fractured Calm"
KAIMA_CAPABILITY = "trigger.kaima.end_step_goad_aura_enchanted"
KAIMA_TEMPLATE_ID = "p2-b3-60-kaima-end-step-goad-v1"
KAIMA_OP = "p2_b3_60_kaima_end_step_goad"
KAIMA_HANDLER_ID = "choice.p2_b3_60.kaima_end_step_goad.v1"
KAIMA_EVENT = "p2.b3_60.kaima.end_step_goad"

KOSEI_ORACLE_ID = "41f7e725-bdb8-4c3a-adc7-a8184ec7c394"
KOSEI_NAME = "Kosei, Penitent Warlord"
KOSEI_CAPABILITY = "static.kosei.enchanted_equipped_counter_combat_damage"
KOSEI_TEMPLATE_ID = "p2-b3-60-kosei-static-v1"
KOSEI_STATIC_OP = "p2_b3_60_kosei_static"
KOSEI_COMBAT_DAMAGE_OP = "p2_b3_60_kosei_combat_damage"
KOSEI_HANDLER_ID = "choice.p2_b3_60.kosei_combat_damage.v1"
KOSEI_EVENT = "p2.b3_60.kosei.combat_damage"

P2_B3_60_ORACLE_IDS: dict[str, str] = {
    KAIMA_NAME: KAIMA_ORACLE_ID,
    KOSEI_NAME: KOSEI_ORACLE_ID,
}

P2_B3_60_OPS: frozenset[str] = frozenset(
    {
        KAIMA_OP,
        KOSEI_STATIC_OP,
        KOSEI_COMBAT_DAMAGE_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _card_by_ref(sink: Any, ref: str) -> Any | None:
    if not ref:
        return None
    return next(
        (card for card in sink.state.cards.values() if card.ref == ref),
        None,
    )


def _card_type_line(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl:
                return tl
    tl = getattr(card, "type_line", "")
    return tl if isinstance(tl, str) else ""


def _card_types_and_subtypes(host: Any, card: Any) -> tuple[set[str], set[str]]:
    tl = _card_type_line(host, card)
    if not tl:
        return set(), set()
    types, subtypes, _ = type_parts(tl)
    return {t.lower() for t in types}, {s.lower() for s in subtypes}


def _battlefield_cards(host: Any) -> list[Any]:
    state = host.state
    cards: list[Any] = []
    seen: set[str] = set()
    for player in state.players.values():
        bf = player.zones.get("battlefield", ())
        for oid in bf:
            if oid in seen:
                continue
            seen.add(oid)
            card = state.cards.get(oid)
            if card is not None:
                cards.append(card)
    cards.sort(key=lambda c: getattr(c, "object_id", ""))
    return cards


def _is_on_battlefield(host: Any, card: Any) -> bool:
    oid = getattr(card, "object_id", None)
    if not oid:
        return False
    for player in host.state.players.values():
        if oid in player.zones.get("battlefield", ()):
            return True
    return False


def _is_attached_to(attachment: Any, target: Any) -> bool:
    attached_to = getattr(attachment, "attached_to", None)
    if not attached_to:
        return False
    target_oid = getattr(target, "object_id", None)
    target_ref = getattr(target, "ref", None)
    return attached_to in {target_oid, target_ref}


def _emit_event(
    sink: Any,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    actor: str,
    changed_objects: list[str] | None = None,
    changed_players: list[str] | None = None,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        kwargs: dict[str, Any] = {}
        if changed_objects is not None:
            kwargs["changed_objects"] = changed_objects
        if changed_players is not None:
            kwargs["changed_players"] = changed_players
        try:
            log_fn(actor, code, summary, dict(details), **kwargs)
        except TypeError:
            log_fn(actor, code, summary, dict(details))


def _opponent_seats(host: Any, actor: str, *, exclude: str | None = None) -> list[str]:
    state = host.state
    turn_order = getattr(state, "turn_order", None) or tuple(state.players.keys())
    opponents: list[str] = []
    for seat in turn_order:
        if seat == actor or seat == exclude:
            continue
        player = state.players.get(seat)
        if player is None:
            continue
        if getattr(player, "lost", False) or getattr(player, "has_lost", False):
            continue
        opponents.append(seat)
    return opponents


def _draw_cards(sink: Any, player_seat: str, count: int) -> int:
    if count <= 0:
        return 0
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        try:
            draw_fn(player_seat, count)
            return count
        except Exception:
            pass
    player = sink.state.players.get(player_seat)
    if player is None:
        return 0
    drawn = 0
    library = player.zones.get("library", [])
    hand = player.zones.get("hand", [])
    for _ in range(count):
        if not library:
            break
        oid = library.pop(0)
        hand.append(oid)
        drawn += 1
    return drawn


def _deal_damage_to_player(
    sink: Any,
    source_ref: str,
    target_seat: str,
    amount: int,
    *,
    actor: str,
    reason: str,
) -> int:
    if amount <= 0:
        return 0
    deal_fn = getattr(sink, "deal_damage", None)
    if callable(deal_fn):
        try:
            deal_fn(
                source_ref=source_ref,
                target=target_seat,
                amount=amount,
                is_combat=False,
                reason=reason,
            )
            return amount
        except TypeError:
            try:
                deal_fn(source_ref, target_seat, amount)
                return amount
            except Exception:
                pass
        except Exception:
            pass
    player = sink.state.players.get(target_seat)
    if player is None:
        return 0
    player.life = int(getattr(player, "life", 0)) - amount
    _emit_event(
        sink,
        "player.life.damage",
        f"{source_ref} dealt {amount} damage to {target_seat}.",
        {
            "source_ref": source_ref,
            "target_player": target_seat,
            "amount": amount,
            "is_combat": False,
            "life": player.life,
            "reason": reason,
        },
        actor=actor,
        changed_players=[target_seat],
    )
    return amount


# ---------------------------------------------------------------------------
# Card-specific rule queries
# ---------------------------------------------------------------------------

def find_aura_enchanted_opponent_creatures(host: Any, controller: str) -> tuple[Any, ...]:
    """Return opponent-controlled battlefield creatures enchanted by an Aura
    controlled by ``controller``, in deterministic ``object_id`` order."""
    bf = _battlefield_cards(host)
    controller_auras: list[Any] = []
    opponent_creatures: list[Any] = []
    for card in bf:
        card_types, card_subtypes = _card_types_and_subtypes(host, card)
        card_ctrl = getattr(card, "controller", None)
        if card_ctrl == controller and "enchantment" in card_types and "aura" in card_subtypes:
            controller_auras.append(card)
        elif card_ctrl != controller and "creature" in card_types:
            opponent_creatures.append(card)

    if not controller_auras or not opponent_creatures:
        return ()

    matched: list[Any] = []
    for creature in opponent_creatures:
        if any(_is_attached_to(aura, creature) for aura in controller_auras):
            matched.append(creature)
    return tuple(matched)


def kosei_condition_status(host: Any, kosei_card: Any) -> dict[str, bool]:
    """Return whether Kosei is on battlefield, enchanted, equipped, and has a
    counter on it."""
    on_bf = _is_on_battlefield(host, kosei_card)
    if not on_bf:
        return {
            "on_battlefield": False,
            "enchanted": False,
            "equipped": False,
            "has_counter": False,
            "active": False,
        }
    enchanted = False
    equipped = False
    for card in _battlefield_cards(host):
        if card.object_id == kosei_card.object_id:
            continue
        if not _is_attached_to(card, kosei_card):
            continue
        _, subtypes = _card_types_and_subtypes(host, card)
        if "aura" in subtypes:
            enchanted = True
        if "equipment" in subtypes:
            equipped = True
        if enchanted and equipped:
            break

    counters = getattr(kosei_card, "counters", None) or {}
    has_counter = any(int(v) > 0 for v in counters.values())
    active = on_bf and enchanted and equipped and has_counter
    return {
        "on_battlefield": on_bf,
        "enchanted": enchanted,
        "equipped": equipped,
        "has_counter": has_counter,
        "active": active,
    }


def kosei_condition_met(host: Any, kosei_card: Any) -> bool:
    return kosei_condition_status(host, kosei_card)["active"]


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KaimaEndStepGoadIntent:
    actor: str
    source_ref: str
    reason: str = "Kaima, the Fractured Calm end step goad trigger"

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("KaimaEndStepGoadIntent requires actor")
        if not self.source_ref or not isinstance(self.source_ref, str):
            raise SemanticNodeError("KaimaEndStepGoadIntent requires source_ref")


@dataclass(frozen=True, slots=True)
class KoseiCombatDamageIntent:
    actor: str
    source_ref: str
    damaged_player: str
    amount: int
    lki_active: bool | None = None
    reason: str = "Kosei, Penitent Warlord combat damage trigger"

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("KoseiCombatDamageIntent requires actor")
        if not self.source_ref or not isinstance(self.source_ref, str):
            raise SemanticNodeError("KoseiCombatDamageIntent requires source_ref")
        if not self.damaged_player or not isinstance(self.damaged_player, str):
            raise SemanticNodeError("KoseiCombatDamageIntent requires damaged_player")
        if type(self.amount) is not int or self.amount < 0:
            raise SemanticNodeError(
                f"KoseiCombatDamageIntent requires non-negative int amount, got {self.amount!r}"
            )


P2_B3_60_INTENT_TYPES = (
    KaimaEndStepGoadIntent,
    KoseiCombatDamageIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_p2_b3_60_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, KaimaEndStepGoadIntent):
        return intent.actor, _execute_kaima_end_step_goad(sink, intent)
    if isinstance(intent, KoseiCombatDamageIntent):
        return intent.actor, _execute_kosei_combat_damage(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_60 intent: {type(intent).__name__}")


def _execute_kaima_end_step_goad(
    sink: Any, intent: KaimaEndStepGoadIntent
) -> dict[str, Any]:
    from ..effect_runtime.state_and_permissions import _apply_goad
    from .combat_metadata import active_goading_players

    targets = find_aura_enchanted_opponent_creatures(sink, intent.actor)
    goaded_refs: list[str] = []
    prevented_refs: list[str] = []
    redundant_refs: list[str] = []

    prohibition_fn = getattr(sink, "_goad_prohibition_source", None)
    for creature in targets:
        if callable(prohibition_fn) and prohibition_fn(creature) is not None:
            prevented_refs.append(creature.ref)
            _apply_goad(
                sink,
                {"op": "goad", "card": creature.ref},
                actor=intent.actor,
                operation="goad",
                reason=intent.reason,
            )
            continue

        already_goaded = False
        try:
            already_goaded = intent.actor in active_goading_players(sink, creature)
        except Exception:
            already_goaded = False

        _apply_goad(
            sink,
            {"op": "goad", "card": creature.ref},
            actor=intent.actor,
            operation="goad",
            reason=intent.reason,
        )
        if already_goaded:
            redundant_refs.append(creature.ref)
        else:
            goaded_refs.append(creature.ref)

    counters_placed = 0
    kaima_card = _card_by_ref(sink, intent.source_ref)
    if goaded_refs and kaima_card is not None and _is_on_battlefield(sink, kaima_card):
        counters_placed = len(goaded_refs)
        kaima_card.counters["+1/+1"] = (
            int(kaima_card.counters.get("+1/+1", 0)) + counters_placed
        )

    changed_objects: list[str] = []
    if kaima_card is not None and counters_placed > 0:
        changed_objects.append(kaima_card.object_id)

    _emit_event(
        sink,
        KAIMA_EVENT,
        (
            f"{KAIMA_NAME} goaded {len(goaded_refs)} creature(s) and "
            f"received {counters_placed} +1/+1 counter(s)."
        ),
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "goaded_refs": tuple(goaded_refs),
            "prevented_refs": tuple(prevented_refs),
            "redundant_refs": tuple(redundant_refs),
            "counters_placed": counters_placed,
        },
        actor=intent.actor,
        changed_objects=changed_objects or None,
        changed_players=[intent.actor],
    )
    return {
        "goaded_refs": tuple(goaded_refs),
        "prevented_refs": tuple(prevented_refs),
        "redundant_refs": tuple(redundant_refs),
        "counters_placed": counters_placed,
    }


def _execute_kosei_combat_damage(
    sink: Any, intent: KoseiCombatDamageIntent
) -> dict[str, Any]:
    if intent.amount <= 0:
        return {
            "triggered": False,
            "cards_drawn": 0,
            "damage_by_opponent": {},
            "skipped_reason": "zero_damage",
        }
    if intent.damaged_player == intent.actor:
        return {
            "triggered": False,
            "cards_drawn": 0,
            "damage_by_opponent": {},
            "skipped_reason": "not_opponent",
        }

    kosei_card = _card_by_ref(sink, intent.source_ref)
    if intent.lki_active is not None:
        is_active = bool(intent.lki_active)
    elif kosei_card is not None:
        is_active = kosei_condition_met(sink, kosei_card)
    else:
        is_active = False

    if not is_active:
        status = kosei_condition_status(sink, kosei_card) if kosei_card is not None else None
        _emit_event(
            sink,
            KOSEI_EVENT,
            f"{KOSEI_NAME} combat damage trigger inactive (conditions not met).",
            {
                "controller": intent.actor,
                "source_ref": intent.source_ref,
                "damaged_player": intent.damaged_player,
                "amount": intent.amount,
                "triggered": False,
                "condition_status": status,
                "skipped_reason": "condition_not_met",
            },
            actor=intent.actor,
            changed_players=[intent.actor],
        )
        return {
            "triggered": False,
            "cards_drawn": 0,
            "damage_by_opponent": {},
            "condition_status": status,
            "skipped_reason": "condition_not_met",
        }

    cards_drawn = _draw_cards(sink, intent.actor, intent.amount)
    other_opponents = _opponent_seats(
        sink, intent.actor, exclude=intent.damaged_player
    )
    damage_by_opponent: dict[str, int] = {}
    for opp in other_opponents:
        damage_by_opponent[opp] = _deal_damage_to_player(
            sink,
            intent.source_ref,
            opp,
            intent.amount,
            actor=intent.actor,
            reason=intent.reason,
        )

    _emit_event(
        sink,
        KOSEI_EVENT,
        (
            f"{KOSEI_NAME} drew {cards_drawn} card(s) and dealt {intent.amount} "
            f"damage to {len(damage_by_opponent)} other opponent(s)."
        ),
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "damaged_player": intent.damaged_player,
            "amount": intent.amount,
            "triggered": True,
            "cards_drawn": cards_drawn,
            "damage_by_opponent": dict(damage_by_opponent),
        },
        actor=intent.actor,
        changed_players=[intent.actor, *damage_by_opponent.keys()],
    )
    return {
        "triggered": True,
        "cards_drawn": cards_drawn,
        "damage_by_opponent": damage_by_opponent,
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_60_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_60_OPS:
        return None
    if raw_effect.get("p2_b3_60_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b3_60_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    if op == KOSEI_COMBAT_DAMAGE_OP:
        details = getattr(item, "event_details", None) or getattr(item, "details", None)
        if isinstance(details, Mapping):
            damaged_player = details.get("damaged_player") or details.get("target_player")
            if isinstance(damaged_player, str) and damaged_player:
                bound["_damaged_player"] = damaged_player
            amount = details.get("amount") or details.get("damage")
            if isinstance(amount, int):
                bound["_amount"] = amount
            if "lki_active" in details:
                bound["_lki_active"] = bool(details["lki_active"])

    return bound
