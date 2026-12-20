"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-87`` (``p2-b3-27``).

Cards covered:
1. Enter the God-Eternals (``67ee7c8b-afcc-4f09-a184-3db01f2ab175``, WAR)
   - ``Enter the God-Eternals deals 4 damage to target creature and you gain
     life equal to the damage dealt this way. Target player mills four cards.
     Amass Zombies 4.``
   - Reminder text stripped in wire spec.
   - Revalidates targets on resolution (CR 608.2b): fizzles only if both
     specified targets are illegal.
   - Deals 4 damage to the target creature (marking ``marked_damage``), gains
     life equal to actual damage dealt (4 unless prevented), mills up to 4
     cards from target player's library to graveyard, then amasses Zombies 4
     (puts four +1/+1 counters on an Army you control and ensures it is also
     a Zombie; if you don't control an Army, creates a 0/0 black Zombie Army
     creature token first).

2. Explosion of Riches (``ffd469b4-413d-49f5-a873-e3f654240b31``, CMR)
   - ``Draw a card, then each other player may draw a card. Whenever a card is
     drawn this way, Explosion of Riches deals 5 damage to target opponent
     chosen at random from among your opponents.``
   - Controller draws a card, then each other active player in APNAP order
     decides whether to draw a card (``"draw"`` or ``"decline"``).
   - For each card actually drawn this way, a reflexive trigger selects an
     active opponent of the spell controller deterministically at random
     (seeded from game state) and deals 5 damage to that opponent through
     ``damage_fixed_set``.
"""

from __future__ import annotations

from dataclasses import dataclass
from random import Random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ENTER_THE_GOD_ETERNALS_ORACLE_ID = "67ee7c8b-afcc-4f09-a184-3db01f2ab175"
ENTER_THE_GOD_ETERNALS_NAME = "Enter the God-Eternals"
ENTER_THE_GOD_ETERNALS_CAPABILITY = "spell.enter_the_god_eternals.damage_gain_mill_amass"
ENTER_THE_GOD_ETERNALS_TEMPLATE_ID = "p2-b3-27-enter-the-god-eternals-v1"
ENTER_THE_GOD_ETERNALS_OP = "p2_b3_27_enter_the_god_eternals"
ENTER_THE_GOD_ETERNALS_HANDLER_ID = "choice.p2_b3_27.enter_the_god_eternals.v1"
ENTER_THE_GOD_ETERNALS_DAMAGE_AMOUNT = 4
ENTER_THE_GOD_ETERNALS_MILL_COUNT = 4
ENTER_THE_GOD_ETERNALS_AMASS_COUNT = 4
ENTER_THE_GOD_ETERNALS_EVENT = "p2.b3_27.enter_the_god_eternals.resolved"

EXPLOSION_OF_RICHES_ORACLE_ID = "ffd469b4-413d-49f5-a873-e3f654240b31"
EXPLOSION_OF_RICHES_NAME = "Explosion of Riches"
EXPLOSION_OF_RICHES_CAPABILITY = "spell.explosion_of_riches.may_draw_random_damage_triggers"
EXPLOSION_OF_RICHES_TEMPLATE_ID = "p2-b3-27-explosion-of-riches-v1"
EXPLOSION_OF_RICHES_OP = "p2_b3_27_explosion_of_riches"
EXPLOSION_OF_RICHES_TRIGGER_OP = "p2_b3_27_explosion_of_riches_trigger"
EXPLOSION_OF_RICHES_HANDLER_ID = "choice.p2_b3_27.explosion_of_riches.v1"
EXPLOSION_OF_RICHES_TRIGGER_HANDLER_ID = "choice.p2_b3_27.explosion_of_riches_trigger.v1"
EXPLOSION_OF_RICHES_CHOICES: tuple[str, ...] = ("draw", "decline")
EXPLOSION_OF_RICHES_DAMAGE_AMOUNT = 5
EXPLOSION_OF_RICHES_DRAWS_EVENT = "p2.b3_27.explosion_of_riches.draws_resolved"
EXPLOSION_OF_RICHES_OPPONENT_CHOSEN_EVENT = "p2.b3_27.explosion_of_riches.opponent_chosen"

P2_B3_27_ORACLE_IDS: dict[str, str] = {
    ENTER_THE_GOD_ETERNALS_NAME: ENTER_THE_GOD_ETERNALS_ORACLE_ID,
    EXPLOSION_OF_RICHES_NAME: EXPLOSION_OF_RICHES_ORACLE_ID,
}

P2_B3_27_OPS: frozenset[str] = frozenset(
    {
        ENTER_THE_GOD_ETERNALS_OP,
        EXPLOSION_OF_RICHES_OP,
        EXPLOSION_OF_RICHES_TRIGGER_OP,
    }
)

ZOMBIE_ARMY_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "name": "Zombie Army",
    "type_line": "Token Creature — Zombie Army",
    "types": ["Creature"],
    "subtypes": ["Zombie", "Army"],
    "supertypes": [],
    "colors": ["B"],
    "power": 0,
    "toughness": 0,
    "mana_cost": "",
    "mana_value": 0,
    "keywords": [],
}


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
            if isinstance(tl, str) and tl.strip():
                return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    card_db = getattr(host, "card_db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if card_db is not None and oracle_id:
        rec = card_db.by_oracle_id(oracle_id)
        if rec is not None and getattr(rec, "type_line", None):
            return str(rec.type_line)
    return ""


def is_creature_card(host: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _card_type_line(host, card)
    if tl:
        types, _, _ = type_parts(tl)
        return "creature" in types
    return False


def is_army_row(row: Any) -> bool:
    if row is None or getattr(row, "zone", None) != "battlefield":
        return False
    if getattr(row, "phased_out", False):
        return False
    subtypes = {str(s).casefold() for s in (getattr(row, "subtypes", None) or ())}
    if "army" in subtypes:
        return True
    tl = str(getattr(row, "type_line", "") or "")
    if tl:
        _, parsed_subtypes, _ = type_parts(tl)
        return "army" in parsed_subtypes
    return False


def _is_army_card(host: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "phased_out", False):
        return False
    tl = _card_type_line(host, card)
    if tl:
        _, subtypes, _ = type_parts(tl)
        if "army" in subtypes:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        extra = ann.get("extra_subtypes") or ()
        if any(str(s).casefold() == "army" for s in extra):
            return True
    return False


def _ensure_zombie_subtype(card: Any) -> None:
    if not hasattr(card, "annotations") or not isinstance(card.annotations, dict):
        return
    extra = list(card.annotations.get("extra_subtypes") or ())
    if not any(str(s).casefold() == "zombie" for s in extra):
        extra.append("Zombie")
        card.annotations["extra_subtypes"] = tuple(extra)


def _active_opponent_order(host: Any, caster: str) -> tuple[str, ...]:
    seats = tuple(host.state.turn_order)
    if caster not in seats:
        raise ValueError(f"Caster {caster!r} is not in turn order")
    ordered = apnap_order(seats, caster)
    active = set(host.active_seats)
    return tuple(seat for seat in ordered if seat != caster and seat in active)


def _emit_event(
    sink: Any,
    kind: str,
    message: str,
    details: Mapping[str, Any],
    *,
    actor: str | None = None,
    changed_players: list[str] | None = None,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            kind,
            message,
            dict(details),
            importance=2,
            changed_players=changed_players or [],
        )


def _library_top_cards(sink: Any, player: str, count: int) -> list[Any]:
    if count <= 0:
        return []
    player_obj = sink.state.players.get(player)
    if player_obj is not None and isinstance(getattr(player_obj, "zones", None), Mapping):
        zone_ids = list(player_obj.zones.get("library") or ())
        top_ids = list(reversed(zone_ids[-count:]))
        return [
            sink.state.cards[oid]
            for oid in top_ids
            if oid in sink.state.cards
        ]
    return []


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EnterTheGodEternalsIntent:
    actor: str
    target_creature_ref: str | None
    expected_creature_logical_id: str | None
    target_player: str | None
    chosen_army_ref: str | None
    source_object_id: str | None
    source_logical_object_id: str | None
    damage_amount: int = ENTER_THE_GOD_ETERNALS_DAMAGE_AMOUNT
    mill_count: int = ENTER_THE_GOD_ETERNALS_MILL_COUNT
    amass_count: int = ENTER_THE_GOD_ETERNALS_AMASS_COUNT
    reason: str = ENTER_THE_GOD_ETERNALS_NAME

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("Enter the God-Eternals intent requires nonempty actor")
        if type(self.reason) is not str or not self.reason:
            raise SemanticNodeError("Enter the God-Eternals intent requires nonempty reason")
        for label, val in (
            ("damage_amount", self.damage_amount),
            ("mill_count", self.mill_count),
            ("amass_count", self.amass_count),
        ):
            if type(val) is not int or val < 0:
                raise SemanticNodeError(
                    f"Enter the God-Eternals intent requires non-negative {label}"
                )


P2_B3_27_INTENT_TYPES: tuple[type, ...] = (
    EnterTheGodEternalsIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_p2_b3_27_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, EnterTheGodEternalsIntent):
        return intent.actor, _execute_enter_the_god_eternals(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b3-27 intent: {intent!r}")


def _execute_enter_the_god_eternals(
    sink: Any,
    intent: EnterTheGodEternalsIntent,
) -> dict[str, Any]:
    # 1. Validate targets (CR 608.2b).
    creature_card = (
        _card_by_ref(sink, intent.target_creature_ref)
        if intent.target_creature_ref
        else None
    )
    creature_legal = bool(
        creature_card is not None
        and creature_card.zone == "battlefield"
        and not getattr(creature_card, "phased_out", False)
        and is_creature_card(sink, creature_card)
        and (
            intent.expected_creature_logical_id is None
            or creature_card.logical_object_id == intent.expected_creature_logical_id
        )
    )
    player_obj = (
        sink.state.players.get(intent.target_player)
        if intent.target_player
        else None
    )
    player_legal = bool(player_obj is not None and player_obj.in_game)

    had_target_slot = bool(intent.target_creature_ref or intent.target_player)
    if had_target_slot and not creature_legal and not player_legal:
        _emit_event(
            sink,
            ENTER_THE_GOD_ETERNALS_EVENT,
            f"{ENTER_THE_GOD_ETERNALS_NAME} fizzled: all targets are illegal.",
            {
                "controller": intent.actor,
                "fizzled": True,
                "damage_dealt": 0,
                "life_gained": 0,
                "milled_refs": (),
                "army_ref": None,
                "token_created": False,
            },
            changed_players=[intent.actor],
            actor=intent.actor,
        )
        return {
            "fizzled": True,
            "damage_dealt": 0,
            "life_gained": 0,
            "milled_refs": (),
            "army_ref": None,
            "token_created": False,
        }

    # 2. Deal 4 damage to target creature and gain life equal to damage dealt.
    damage_dealt = 0
    life_gained = 0
    if creature_legal and creature_card is not None and intent.damage_amount > 0:
        damage_dealt = intent.damage_amount
        creature_card.marked_damage = int(getattr(creature_card, "marked_damage", 0)) + damage_dealt
        actor_player = sink.state.players.get(intent.actor)
        if actor_player is not None and actor_player.in_game:
            actor_player.life += damage_dealt
            life_gained = damage_dealt

    # 3. Target player mills four cards.
    milled_refs: list[str] = []
    if player_legal and intent.target_player and intent.mill_count > 0:
        top_cards = _library_top_cards(sink, intent.target_player, intent.mill_count)
        for card in top_cards:
            sink.move_card(card.object_id, "graveyard", reason=intent.reason)
            milled_refs.append(card.ref)

    # 4. Amass Zombies 4 (CR 701.44).
    army_card: Any | None = None
    token_created = False
    armies = [
        card
        for card in sink.state.cards.values()
        if card.controller == intent.actor and _is_army_card(sink, card)
    ]
    if intent.chosen_army_ref:
        chosen = _card_by_ref(sink, intent.chosen_army_ref)
        if chosen is not None and chosen in armies:
            army_card = chosen
    if army_card is None and armies:
        armies.sort(key=lambda c: str(c.ref))
        army_card = armies[0]
    if army_card is None:
        from ..token_creation import create_tokens

        created_refs = create_tokens(
            sink,
            intent.actor,
            name="Zombie Army Token",
            quantity=1,
            tapped=False,
            characteristics=dict(ZOMBIE_ARMY_TOKEN_CHARACTERISTICS),
            reason=intent.reason,
        )
        token_created = bool(created_refs)
        if created_refs:
            army_card = _card_by_ref(sink, created_refs[0])

    if army_card is not None:
        _ensure_zombie_subtype(army_card)
        if intent.amass_count > 0:
            army_card.counters["+1/+1"] = (
                int(army_card.counters.get("+1/+1", 0)) + intent.amass_count
            )

    army_ref = army_card.ref if army_card is not None else None
    changed = [intent.actor]
    if intent.target_player and intent.target_player not in changed:
        changed.append(intent.target_player)
    _emit_event(
        sink,
        ENTER_THE_GOD_ETERNALS_EVENT,
        (
            f"{ENTER_THE_GOD_ETERNALS_NAME} dealt {damage_dealt} damage, "
            f"gained {life_gained} life, milled {len(milled_refs)} card(s), "
            f"and amassed Zombies {intent.amass_count}."
        ),
        {
            "controller": intent.actor,
            "fizzled": False,
            "damage_dealt": damage_dealt,
            "life_gained": life_gained,
            "target_creature_ref": intent.target_creature_ref,
            "target_player": intent.target_player,
            "milled_refs": tuple(milled_refs),
            "army_ref": army_ref,
            "token_created": token_created,
            "amass_count": intent.amass_count,
        },
        changed_players=changed,
        actor=intent.actor,
    )
    return {
        "fizzled": False,
        "damage_dealt": damage_dealt,
        "life_gained": life_gained,
        "milled_refs": tuple(milled_refs),
        "army_ref": army_ref,
        "token_created": token_created,
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_27_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == ENTER_THE_GOD_ETERNALS_OP:
        if raw_effect.get("p2_b3_27_version") != 1:
            raise ValueError("Enter the God-Eternals effect requires p2_b3_27_version == 1")
        targets = list(getattr(item, "targets", ()) or ())
        ctx = getattr(item, "context", None) or {}
        target_creature_ref = str(
            raw_effect.get("_target_creature_ref")
            or ctx.get("target_creature_ref")
            or (targets[0] if len(targets) >= 1 else "")
        )
        target_player = str(
            raw_effect.get("_target_player")
            or ctx.get("target_player")
            or (targets[1] if len(targets) >= 2 else "")
        )
        creature_card = _card_by_ref(host, target_creature_ref) if target_creature_ref else None
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_target_creature_ref": target_creature_ref or None,
            "_target_creature_logical_id": (
                creature_card.logical_object_id if creature_card is not None else None
            ),
            "_target_player": target_player or None,
            "_source_object_id": getattr(item, "source_object_id", None),
            "_source_logical_object_id": ctx.get("source_logical_object_id"),
        }

    if op == EXPLOSION_OF_RICHES_OP:
        if raw_effect.get("p2_b3_27_version") != 1:
            raise ValueError("Explosion of Riches effect requires p2_b3_27_version == 1")
        if item.controller not in host.state.players or not host.state.players[item.controller].in_game:
            raise ValueError("Explosion of Riches requires an active controller")
        if "_caster" in raw_effect:
            if raw_effect.get("_caster") != item.controller:
                raise ValueError("Explosion of Riches continuation caster must match stack controller")
            return {
                "op": EXPLOSION_OF_RICHES_OP,
                "p2_b3_27_version": 1,
                "player": str(raw_effect.get("player") or item.controller),
                "_caster": item.controller,
                "_phase": str(raw_effect.get("_phase") or "opponents_decide"),
                "_order": tuple(raw_effect.get("_order") or ()),
                "_decisions": tuple(tuple(row) for row in (raw_effect.get("_decisions") or ())),
            }
        return {
            "op": EXPLOSION_OF_RICHES_OP,
            "p2_b3_27_version": 1,
            "player": item.controller,
            "_caster": item.controller,
            "_phase": "caster_draw",
            "_order": _active_opponent_order(host, item.controller),
            "_decisions": (),
        }

    if op == EXPLOSION_OF_RICHES_TRIGGER_OP:
        if raw_effect.get("p2_b3_27_version") != 1:
            raise ValueError("Explosion of Riches trigger requires p2_b3_27_version == 1")
        if item.controller not in host.state.players or not host.state.players[item.controller].in_game:
            raise ValueError("Explosion of Riches trigger requires an active controller")
        draw_index = int(raw_effect.get("draw_index", 0))
        opponents = _active_opponent_order(host, item.controller)
        chosen_opponent: str | None = None
        if opponents:
            rng = Random(
                f"{host.state.config.seed}|p2_b3_27:explosion_of_riches:v1|"
                f"{host.state.revision}|{host.state.event_sequence}|{item.controller}|"
                f"{item.ref}|{draw_index}"
            )
            chosen_opponent = rng.choice(opponents)
        return {
            "op": EXPLOSION_OF_RICHES_TRIGGER_OP,
            "p2_b3_27_version": 1,
            "player": item.controller,
            "draw_index": draw_index,
            "damage_amount": int(
                raw_effect.get("damage_amount", EXPLOSION_OF_RICHES_DAMAGE_AMOUNT)
            ),
            "chosen_opponent": chosen_opponent,
        }

    return None


__all__ = [
    "ENTER_THE_GOD_ETERNALS_AMASS_COUNT",
    "ENTER_THE_GOD_ETERNALS_CAPABILITY",
    "ENTER_THE_GOD_ETERNALS_DAMAGE_AMOUNT",
    "ENTER_THE_GOD_ETERNALS_EVENT",
    "ENTER_THE_GOD_ETERNALS_HANDLER_ID",
    "ENTER_THE_GOD_ETERNALS_MILL_COUNT",
    "ENTER_THE_GOD_ETERNALS_NAME",
    "ENTER_THE_GOD_ETERNALS_OP",
    "ENTER_THE_GOD_ETERNALS_ORACLE_ID",
    "ENTER_THE_GOD_ETERNALS_TEMPLATE_ID",
    "EXPLOSION_OF_RICHES_CAPABILITY",
    "EXPLOSION_OF_RICHES_CHOICES",
    "EXPLOSION_OF_RICHES_DAMAGE_AMOUNT",
    "EXPLOSION_OF_RICHES_DRAWS_EVENT",
    "EXPLOSION_OF_RICHES_HANDLER_ID",
    "EXPLOSION_OF_RICHES_NAME",
    "EXPLOSION_OF_RICHES_OP",
    "EXPLOSION_OF_RICHES_OPPONENT_CHOSEN_EVENT",
    "EXPLOSION_OF_RICHES_ORACLE_ID",
    "EXPLOSION_OF_RICHES_TEMPLATE_ID",
    "EXPLOSION_OF_RICHES_TRIGGER_HANDLER_ID",
    "EXPLOSION_OF_RICHES_TRIGGER_OP",
    "EnterTheGodEternalsIntent",
    "P2_B3_27_INTENT_TYPES",
    "P2_B3_27_OPS",
    "P2_B3_27_ORACLE_IDS",
    "ZOMBIE_ARMY_TOKEN_CHARACTERISTICS",
    "bind_p2_b3_27_effect",
    "execute_p2_b3_27_intent",
    "is_army_row",
    "is_creature_card",
]
