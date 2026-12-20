"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-253`` (``p2-b6-13``).

Cards covered:
1. Blood on the Snow (``45f386ba-ad62-4c0e-b6ad-ae02ca8f2bec``)
   - ``Choose one —``
     ``• Destroy all creatures.``
     ``• Destroy all planeswalkers.``
     ``Then return a creature or planeswalker card with mana value X or less
     from your graveyard to the battlefield, where X is the amount of {S} spent
     to cast this spell.``

2. Burn Down the House (``0ec54683-a65c-461d-862e-585b6499d6a5``)
   - ``Choose one —``
     ``• Burn Down the House deals 5 damage to each creature and each
       planeswalker.``
     ``• Create three 1/1 red Devil creature tokens with "When this token dies,
       it deals 1 damage to any target." They gain haste until end of turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BLOOD_ON_THE_SNOW_ORACLE_ID = "45f386ba-ad62-4c0e-b6ad-ae02ca8f2bec"
BLOOD_ON_THE_SNOW_NAME = "Blood on the Snow"
BLOOD_ON_THE_SNOW_TEMPLATE_ID = "p2-b6-13-blood-on-the-snow-v1"
BLOOD_ON_THE_SNOW_OP = "p2_b6_13_blood_on_the_snow"
BLOOD_ON_THE_SNOW_RETURN_OP = "p2_b6_13_blood_on_the_snow_return"
BLOOD_ON_THE_SNOW_HANDLER_ID = "choice.p2_b6_13.blood_on_the_snow.v1"
BLOOD_ON_THE_SNOW_RETURN_HANDLER_ID = "choice.p2_b6_13.blood_on_the_snow_return.v1"
BLOOD_ON_THE_SNOW_CAPABILITY = "spell.blood_on_the_snow.modal_sweep_snow_reanimate"
BLOOD_ON_THE_SNOW_DESTROY_EVENT = "p2.b6_13.blood_on_the_snow.destroyed"
BLOOD_ON_THE_SNOW_RETURN_EVENT = "p2.b6_13.blood_on_the_snow.returned"

BOTS_MODE_CREATURES = "destroy_creatures"
BOTS_MODE_PLANESWALKERS = "destroy_planeswalkers"
BOTS_MODES: tuple[str, ...] = (BOTS_MODE_CREATURES, BOTS_MODE_PLANESWALKERS)

BURN_DOWN_THE_HOUSE_ORACLE_ID = "0ec54683-a65c-461d-862e-585b6499d6a5"
BURN_DOWN_THE_HOUSE_NAME = "Burn Down the House"
BURN_DOWN_THE_HOUSE_TEMPLATE_ID = "p2-b6-13-burn-down-the-house-v1"
BURN_DOWN_THE_HOUSE_OP = "p2_b6_13_burn_down_the_house"
DEVIL_TOKEN_DIES_OP = "p2_b6_13_devil_dies"
BURN_DOWN_THE_HOUSE_HANDLER_ID = "choice.p2_b6_13.burn_down_the_house.v1"
DEVIL_TOKEN_DIES_HANDLER_ID = "choice.p2_b6_13.devil_dies.v1"
BURN_DOWN_THE_HOUSE_CAPABILITY = "spell.burn_down_the_house.modal_sweep_or_devil_tokens"
BURN_DOWN_THE_HOUSE_DAMAGE_EVENT = "p2.b6_13.burn_down_the_house.damage"
BURN_DOWN_THE_HOUSE_TOKENS_EVENT = "p2.b6_13.burn_down_the_house.tokens_created"
DEVIL_TOKEN_DAMAGE_EVENT = "p2.b6_13.devil_token.damage"
DEVIL_TOKEN_COUNT = 3
DEVIL_TOKEN_ORACLE_TEXT = "When this token dies, it deals 1 damage to any target."

BDTH_MODE_DAMAGE = "deal_5_damage"
BDTH_MODE_TOKENS = "create_devil_tokens"
BDTH_MODES: tuple[str, ...] = (BDTH_MODE_DAMAGE, BDTH_MODE_TOKENS)

PLAYER_TARGET_PREFIX = "player:"

P2_B6_13_ORACLE_IDS: dict[str, str] = {
    BLOOD_ON_THE_SNOW_NAME: BLOOD_ON_THE_SNOW_ORACLE_ID,
    BURN_DOWN_THE_HOUSE_NAME: BURN_DOWN_THE_HOUSE_ORACLE_ID,
}

P2_B6_13_OPS: frozenset[str] = frozenset(
    {
        BLOOD_ON_THE_SNOW_OP,
        BLOOD_ON_THE_SNOW_RETURN_OP,
        BURN_DOWN_THE_HOUSE_OP,
        DEVIL_TOKEN_DIES_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_by_object_id_or_ref(host_or_query: Any, ident: str) -> Any | None:
    if not ident:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ident in cards:
        return cards[ident]
    return _card_by_ref(host_or_query, ident)


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oid = getattr(card, "oracle_id", None)
    if oid and hasattr(card_db, "by_oracle_id"):
        try:
            rec = card_db.by_oracle_id(oid)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if name and hasattr(card_db, "lookup"):
        try:
            return card_db.lookup(name)
        except Exception:
            return None
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


def _is_creature(host_or_query: Any, card: Any) -> bool:
    return "creature" in _card_types(host_or_query, card)


def _is_planeswalker(host_or_query: Any, card: Any) -> bool:
    return "planeswalker" in _card_types(host_or_query, card)


def _is_indestructible(host_or_query: Any, card: Any) -> bool:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("indestructible"):
            return True
        kws = ann.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)) and "indestructible" in {
            str(k).lower() for k in kws
        }:
            return True
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if isinstance(rec_kws, (list, tuple, set, frozenset)) and "indestructible" in {
            str(k).lower() for k in rec_kws
        }:
            return True
        ot = str(getattr(rec, "oracle_text", None) or "").lower()
        if "indestructible" in ot:
            return True
    return False


def _card_mana_value(host_or_query: Any, card: Any) -> float | None:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("mana_value", "cmc"):
            val = ann.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        for attr in ("mana_value", "cmc"):
            val = getattr(rec, attr, None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val)
    return None


def _nonneg_int(val: Any) -> int | None:
    if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
        return val
    return None


def resolve_snow_mana_spent(item: Any, effect: Mapping[str, Any] | None = None) -> int:
    """Resolve X = amount of {S} (snow mana) spent to cast Blood on the Snow."""
    if isinstance(effect, Mapping):
        for key in ("snow_mana_spent", "mana_spent_snow", "s_spent"):
            val = _nonneg_int(effect.get(key))
            if val is not None:
                return val
    if item is not None:
        ctx = getattr(item, "context", None)
        if isinstance(ctx, Mapping):
            for key in ("snow_mana_spent", "mana_spent_snow", "s_spent"):
                val = _nonneg_int(ctx.get(key))
                if val is not None:
                    return val
            mana_spent = ctx.get("mana_spent")
            if isinstance(mana_spent, Mapping):
                for key in ("S", "snow", "s"):
                    val = _nonneg_int(mana_spent.get(key))
                    if val is not None:
                        return val
        for attr in ("snow_mana_spent", "x_value"):
            val = _nonneg_int(getattr(item, attr, None))
            if val is not None:
                return val
    return 0


def _move_card_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    tapped: bool | None = None,
) -> None:
    """Move a card using engine.move_card if available, else mutate zones."""
    oid = str(getattr(card, "object_id", ""))
    target_controller = controller or getattr(card, "owner", None) or getattr(card, "controller", None)
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        kwargs: dict[str, Any] = {}
        if target_controller is not None:
            kwargs["controller"] = target_controller
        if tapped is not None:
            kwargs["tapped"] = tapped
        try:
            move_fn(oid, destination, **kwargs)
            return
        except TypeError:
            if controller is not None:
                try:
                    move_fn(oid, destination, controller=target_controller)
                    return
                except TypeError:
                    pass
            move_fn(oid, destination)
            return

    state = _resolve_state(sink)
    old_zone = getattr(card, "zone", None)
    old_ctrl = getattr(card, "controller", None)
    old_owner = getattr(card, "owner", None)
    players = getattr(state, "players", None) or {}
    if old_zone:
        for seat in (old_ctrl, old_owner):
            if seat and seat in players:
                zlist = players[seat].zones.get(old_zone)
                if isinstance(zlist, list) and oid in zlist:
                    zlist.remove(oid)
    dest_seat = target_controller if destination == "battlefield" else (old_owner or target_controller)
    if dest_seat and dest_seat in players:
        zmap = players[dest_seat].zones
        if destination not in zmap:
            zmap[destination] = []
        if oid not in zmap[destination]:
            zmap[destination].append(oid)
    card.zone = destination
    if dest_seat is not None:
        card.controller = dest_seat
    if tapped is not None and hasattr(card, "tapped"):
        card.tapped = tapped
    if destination == "battlefield":
        if hasattr(card, "marked_damage"):
            card.marked_damage = 0
        if hasattr(card, "entered_battlefield_turn_sequence"):
            card.entered_battlefield_turn_sequence = _current_turn_sequence(sink)


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _next_object_id(state: Any, prefix: str = "tok") -> str:
    cards = getattr(state, "cards", None) or {}
    idx = 1
    while f"{prefix}_{idx}" in cards:
        idx += 1
    return f"{prefix}_{idx}"


# ---------------------------------------------------------------------------
# Query helpers
# ---------------------------------------------------------------------------

def legal_blood_on_the_snow_return_refs(
    host_or_query: Any,
    controller: str,
    max_mana_value: int,
) -> tuple[str, ...]:
    """Return refs of creature or planeswalker cards in controller's graveyard with MV <= max_mana_value."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "graveyard":
            continue
        owner = getattr(card, "owner", None) or getattr(card, "controller", None)
        if owner != controller:
            continue
        if not (_is_creature(host_or_query, card) or _is_planeswalker(host_or_query, card)):
            continue
        mv = _card_mana_value(host_or_query, card)
        if mv is None or mv > max_mana_value:
            continue
        ref = getattr(card, "ref", None)
        if isinstance(ref, str) and ref:
            refs.append(ref)
    return tuple(sorted(refs))


def legal_devil_damage_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return legal 'any target' tokens: player:<seat>, creatures, and planeswalkers."""
    state = _resolve_state(host_or_query)
    targets: list[str] = []
    players = getattr(state, "players", None) or {}
    for seat in getattr(state, "turn_order", tuple(players.keys())):
        player = players.get(seat)
        if player is not None and getattr(player, "in_game", True):
            targets.append(f"{PLAYER_TARGET_PREFIX}{seat}")
    cards = getattr(state, "cards", None) or {}
    card_refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if _is_creature(host_or_query, card) or _is_planeswalker(host_or_query, card):
            ref = getattr(card, "ref", None)
            if isinstance(ref, str) and ref:
                card_refs.append(ref)
    targets.extend(sorted(card_refs))
    return tuple(targets)


def parse_damage_target(host_or_query: Any, raw_target: str) -> tuple[str, str]:
    if not isinstance(raw_target, str) or not raw_target:
        raise SemanticNodeError("Damage target must be a non-empty string.")
    if raw_target.startswith(PLAYER_TARGET_PREFIX):
        seat = raw_target[len(PLAYER_TARGET_PREFIX):]
        state = _resolve_state(host_or_query)
        players = getattr(state, "players", None) or {}
        if seat not in players:
            raise SemanticNodeError(f"Unknown player target: {seat}")
        return ("player", seat)
    card = _card_by_object_id_or_ref(host_or_query, raw_target)
    if card is None:
        raise SemanticNodeError(f"Unknown damage target object: {raw_target}")
    return ("permanent", str(getattr(card, "ref", raw_target)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BloodOnTheSnowDestroyIntent:
    controller: str
    source_ref: str
    mode: str
    snow_mana_spent: int = 0


@dataclass(frozen=True)
class BloodOnTheSnowReturnIntent:
    controller: str
    source_ref: str
    card_ref: str
    snow_mana_spent: int = 0


@dataclass(frozen=True)
class BurnDownTheHouseIntent:
    controller: str
    source_ref: str
    mode: str


@dataclass(frozen=True)
class DevilTokenDiesIntent:
    controller: str
    source_ref: str
    target_kind: str
    target_id: str


P2_B6_13_INTENT_TYPES: tuple[type[Any], ...] = (
    BloodOnTheSnowDestroyIntent,
    BloodOnTheSnowReturnIntent,
    BurnDownTheHouseIntent,
    DevilTokenDiesIntent,
)


# ---------------------------------------------------------------------------
# Stack binders
# ---------------------------------------------------------------------------

def bind_p2_b6_13_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B6_13_OPS:
        raise SemanticNodeError(f"Unsupported p2_b6_13 operation: {op}")
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "ref", "")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound: dict[str, Any] = {
        **dict(raw_effect),
        "op": op,
        "controller": controller,
        "source_ref": source_ref,
    }
    if op in (BLOOD_ON_THE_SNOW_OP, BLOOD_ON_THE_SNOW_RETURN_OP):
        bound["snow_mana_spent"] = resolve_snow_mana_spent(item, raw_effect)
    return bound


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------

def _execute_blood_on_the_snow_destroy(sink: Any, intent: BloodOnTheSnowDestroyIntent) -> tuple[str, dict[str, Any]]:
    if intent.mode not in BOTS_MODES:
        raise SemanticNodeError(f"Invalid Blood on the Snow mode: {intent.mode}")
    state = _resolve_state(sink)
    cards = getattr(state, "cards", None) or {}
    matcher = _is_creature if intent.mode == BOTS_MODE_CREATURES else _is_planeswalker

    to_destroy = [
        card
        for card in list(cards.values())
        if getattr(card, "zone", None) == "battlefield"
        and matcher(sink, card)
        and not _is_indestructible(sink, card)
    ]
    destroyed_refs: list[str] = []
    for card in to_destroy:
        _move_card_zone(sink, card, "graveyard", controller=getattr(card, "owner", None))
        destroyed_refs.append(str(getattr(card, "ref", getattr(card, "object_id", ""))))

    details = {
        "source_ref": intent.source_ref,
        "mode": intent.mode,
        "snow_mana_spent": intent.snow_mana_spent,
        "destroyed_refs": sorted(destroyed_refs),
    }
    _log_event(
        sink,
        intent.controller,
        BLOOD_ON_THE_SNOW_DESTROY_EVENT,
        f"{BLOOD_ON_THE_SNOW_NAME} ({intent.mode}) destroyed {len(destroyed_refs)} permanent(s).",
        details,
    )
    return intent.controller, details


def _execute_blood_on_the_snow_return(sink: Any, intent: BloodOnTheSnowReturnIntent) -> tuple[str, dict[str, Any]]:
    card = _card_by_object_id_or_ref(sink, intent.card_ref)
    if card is None:
        raise SemanticNodeError(f"Blood on the Snow return card not found: {intent.card_ref}")
    if getattr(card, "zone", None) != "graveyard":
        raise SemanticNodeError(f"Blood on the Snow return card is not in graveyard: {intent.card_ref}")
    owner = getattr(card, "owner", None) or getattr(card, "controller", None)
    if owner != intent.controller:
        raise SemanticNodeError(f"Blood on the Snow return card is not owned by {intent.controller}")
    if not (_is_creature(sink, card) or _is_planeswalker(sink, card)):
        raise SemanticNodeError(f"Blood on the Snow return card must be a creature or planeswalker: {intent.card_ref}")
    mv = _card_mana_value(sink, card)
    if mv is None or mv > intent.snow_mana_spent:
        raise SemanticNodeError(
            f"Blood on the Snow return card MV {mv} exceeds snow mana spent {intent.snow_mana_spent}"
        )

    _move_card_zone(sink, card, "battlefield", controller=intent.controller, tapped=False)
    details = {
        "source_ref": intent.source_ref,
        "card_ref": str(getattr(card, "ref", intent.card_ref)),
        "snow_mana_spent": intent.snow_mana_spent,
    }
    _log_event(
        sink,
        intent.controller,
        BLOOD_ON_THE_SNOW_RETURN_EVENT,
        f"{BLOOD_ON_THE_SNOW_NAME} returned {getattr(card, 'printed_name', intent.card_ref)} to the battlefield.",
        details,
    )
    return intent.controller, details


def _apply_damage_to_permanent(sink: Any, card: Any, amount: int) -> None:
    if amount <= 0:
        return
    if _is_planeswalker(sink, card):
        counters = getattr(card, "counters", None)
        if isinstance(counters, dict):
            cur = int(counters.get("loyalty", 0))
            counters["loyalty"] = max(0, cur - amount)
            return
    if hasattr(card, "marked_damage"):
        cur = getattr(card, "marked_damage", 0)
        card.marked_damage = (cur if isinstance(cur, int) else 0) + amount


def _execute_burn_down_the_house(sink: Any, intent: BurnDownTheHouseIntent) -> tuple[str, dict[str, Any]]:
    if intent.mode not in BDTH_MODES:
        raise SemanticNodeError(f"Invalid Burn Down the House mode: {intent.mode}")
    state = _resolve_state(sink)

    if intent.mode == BDTH_MODE_DAMAGE:
        cards = getattr(state, "cards", None) or {}
        damaged_refs: list[str] = []
        for card in list(cards.values()):
            if getattr(card, "zone", None) != "battlefield":
                continue
            if not (_is_creature(sink, card) or _is_planeswalker(sink, card)):
                continue
            _apply_damage_to_permanent(sink, card, 5)
            damaged_refs.append(str(getattr(card, "ref", getattr(card, "object_id", ""))))
        details = {
            "source_ref": intent.source_ref,
            "mode": intent.mode,
            "damage": 5,
            "damaged_refs": sorted(damaged_refs),
        }
        _log_event(
            sink,
            intent.controller,
            BURN_DOWN_THE_HOUSE_DAMAGE_EVENT,
            f"{BURN_DOWN_THE_HOUSE_NAME} dealt 5 damage to {len(damaged_refs)} creature(s)/planeswalker(s).",
            details,
        )
        return intent.controller, details

    # Mode 2: Create three 1/1 red Devil creature tokens with dies trigger and haste until end of turn.
    from ..model import CardInstance

    cur_turn = _current_turn_sequence(sink)
    players = getattr(state, "players", None) or {}
    created_refs: list[str] = []
    for _ in range(DEVIL_TOKEN_COUNT):
        oid = _next_object_id(state, "devil_tok")
        ref = f"tok:{oid}"
        token = CardInstance(
            object_id=oid,
            ref=ref,
            oracle_id=BURN_DOWN_THE_HOUSE_ORACLE_ID,
            printed_name="Devil",
            marked_damage=0,
            annotations={
                "type_line": "Token Creature — Devil",
                "power": 1,
                "toughness": 1,
                "colors": ["R"],
                "keywords": ["haste"],
                "haste": True,
                "granted_keywords": ["haste"],
                "haste_until_turn": cur_turn,
                "dies_trigger_op": DEVIL_TOKEN_DIES_OP,
                "dies_trigger_damage": 1,
                "oracle_text": DEVIL_TOKEN_ORACLE_TEXT,
            },
            zone="battlefield",
            owner=intent.controller,
            controller=intent.controller,
            is_token=True,
            entered_battlefield_turn_sequence=cur_turn,
        )
        state.cards[oid] = token
        player = players.get(intent.controller)
        if player is not None:
            bf = player.zones.setdefault("battlefield", [])
            if oid not in bf:
                bf.append(oid)
        created_refs.append(ref)

    details = {
        "source_ref": intent.source_ref,
        "mode": intent.mode,
        "created_refs": created_refs,
        "count": DEVIL_TOKEN_COUNT,
        "haste_until_turn": cur_turn,
    }
    _log_event(
        sink,
        intent.controller,
        BURN_DOWN_THE_HOUSE_TOKENS_EVENT,
        f"{BURN_DOWN_THE_HOUSE_NAME} created {DEVIL_TOKEN_COUNT} 1/1 red Devil token(s) with haste until end of turn.",
        details,
    )
    return intent.controller, details


def _execute_devil_token_dies(sink: Any, intent: DevilTokenDiesIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    if intent.target_kind == "player":
        players = getattr(state, "players", None) or {}
        player = players.get(intent.target_id)
        if player is None:
            raise SemanticNodeError(f"Unknown player target: {intent.target_id}")
        if hasattr(player, "life"):
            player.life -= 1
    elif intent.target_kind == "permanent":
        card = _card_by_object_id_or_ref(sink, intent.target_id)
        if card is None:
            raise SemanticNodeError(f"Unknown permanent target: {intent.target_id}")
        _apply_damage_to_permanent(sink, card, 1)
    else:
        raise SemanticNodeError(f"Unsupported Devil token target kind: {intent.target_kind}")

    details = {
        "source_ref": intent.source_ref,
        "target_kind": intent.target_kind,
        "target_id": intent.target_id,
        "damage": 1,
    }
    _log_event(
        sink,
        intent.controller,
        DEVIL_TOKEN_DAMAGE_EVENT,
        f"Devil token dies trigger dealt 1 damage to {intent.target_kind}:{intent.target_id}.",
        details,
    )
    return intent.controller, details


def execute_p2_b6_13_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BloodOnTheSnowDestroyIntent):
        return _execute_blood_on_the_snow_destroy(sink, intent)
    if isinstance(intent, BloodOnTheSnowReturnIntent):
        return _execute_blood_on_the_snow_return(sink, intent)
    if isinstance(intent, BurnDownTheHouseIntent):
        return _execute_burn_down_the_house(sink, intent)
    if isinstance(intent, DevilTokenDiesIntent):
        return _execute_devil_token_dies(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b6_13 intent: {type(intent).__name__}")
