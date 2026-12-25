"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-284`` (``p2-b6-44``).

Cards covered:
1. Talon of Pain
   - ``Whenever a source you control other than this artifact deals damage to
     an opponent, put a charge counter on this artifact.``
   - ``{X}, {T}, Remove X charge counters from this artifact: It deals X damage
     to any target.``

2. Coalborn Entity
   - ``{2}{R}: This creature deals 1 damage to target creature token, player, or
     planeswalker.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
from functools import partial
from .op_guarded_effect_binder import make_op_guarded_effect_binder

from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TALON_OF_PAIN_NAME = "Talon of Pain"
TALON_TRIGGER_TEMPLATE_ID = "p2-b6-44-talon-of-pain-trigger-v1"
TALON_ACTIVATE_TEMPLATE_ID = "p2-b6-44-talon-of-pain-activate-v1"
TALON_TRIGGER_OP = "p2_b6_44_talon_of_pain_trigger"
TALON_ACTIVATE_OP = "p2_b6_44_talon_of_pain_activate"
TALON_TARGET_OP = "p2_b6_44_talon_of_pain_target"
TALON_TRIGGER_HANDLER_ID = "choice.p2_b6_44.talon_of_pain_trigger.v1"
TALON_ACTIVATE_HANDLER_ID = "choice.p2_b6_44.talon_of_pain_activate.v1"
TALON_TARGET_HANDLER_ID = "choice.p2_b6_44.talon_of_pain_target.v1"
TALON_TRIGGER_CAPABILITY = "trigger.talon_of_pain.damage_to_opponent_charge_counter"
TALON_ACTIVATE_CAPABILITY = "activated.talon_of_pain.pay_x_remove_charge_deal_damage"
TALON_TRIGGER_EVENT = "p2.b6_44.talon_of_pain.trigger_resolved"
TALON_DAMAGE_EVENT = "p2.b6_44.talon_of_pain.damage_resolved"
TALON_COUNTER_KIND = "charge"

COALBORN_ENTITY_NAME = "Coalborn Entity"
COALBORN_TEMPLATE_ID = "p2-b6-44-coalborn-entity-v1"
COALBORN_OP = "p2_b6_44_coalborn_entity"
COALBORN_HANDLER_ID = "choice.p2_b6_44.coalborn_entity.v1"
COALBORN_CAPABILITY = "activated.coalborn_entity.damage_token_player_or_planeswalker"
COALBORN_EVENT = "p2.b6_44.coalborn_entity.resolved"

PLAYER_TARGET_PREFIX = "player:"

P2_B6_44_OPS: frozenset[str] = frozenset(
    {
        TALON_TRIGGER_OP,
        TALON_ACTIVATE_OP,
        TALON_TARGET_OP,
        COALBORN_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state




from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_2de45d10 as _card_by_object_id_or_ref


from .semantic_runtime_helpers_01 import shared_card_record_for_232dc343 as _card_record_for


from .semantic_runtime_helpers_02 import shared_require_controller_and_bind_source



def _card_type_line_e7000627(host_or_query: Any, card: Any) -> str:
    from .semantic_runtime_helpers_01 import shared_card_record_for_232dc343
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = shared_card_record_for_232dc343(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    from ..characteristic_evaluation import type_parts as _type_parts
    tl = _card_type_line_e7000627(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = _type_parts(tl)
    return frozenset(t.lower() for t in types)



def _card_is_token(card: Any) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "is_token", False)):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        return bool(ann.get("is_token", False))
    return False


from .semantic_runtime_helpers_01 import shared_is_battlefield_permanent_dba5647e as _is_battlefield_permanent


from .semantic_runtime_helpers_01 import shared_is_in_game_player_22edccac as _is_in_game_player


def _card_keywords_lower(host_or_query: Any, card: Any) -> set[str]:
    keywords: set[str] = set()
    if card is None:
        return keywords
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_kw = ann.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in ann_kw)
        if ann.get("deathtouch"):
            keywords.add("deathtouch")
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_kw = getattr(rec, "keywords", None)
        if isinstance(rec_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in rec_kw)
    return keywords


from .semantic_runtime_helpers_01 import shared_log_event_01936d56 as _log_event


def _get_counters(obj: Any) -> dict[str, int]:
    counters = getattr(obj, "counters", None)
    if counters is None:
        counters = {}
        setattr(obj, "counters", counters)
    return counters


def _get_mana_pool(player_state: Any) -> dict[str, int]:
    pool = getattr(player_state, "mana_pool", None)
    if isinstance(pool, Mapping):
        return {str(k): int(v or 0) for k, v in pool.items()}
    return {}


def _total_mana(pool: Mapping[str, int]) -> int:
    return sum(max(0, int(v or 0)) for v in pool.values())


# ---------------------------------------------------------------------------
# Public legality & cost helpers
# ---------------------------------------------------------------------------

def talon_of_pain_charge_counters(card: Any) -> int:
    if card is None:
        return 0
    counters = getattr(card, "counters", None) or {}
    val = counters.get(TALON_COUNTER_KIND, 0)
    return int(val) if isinstance(val, int) and not isinstance(val, bool) and val > 0 else 0


def talon_of_pain_trigger_applies(
    host_or_query: Any,
    talon_card: Any,
    controller: str,
    source_ident: str,
    recipient_seat: str,
    amount: int,
) -> bool:
    """Return True if damage dealt by ``source_ident`` triggers Talon of Pain."""
    if not _is_battlefield_permanent(talon_card):
        return False
    if getattr(talon_card, "controller", None) != controller:
        return False
    if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
        return False
    state = _resolve_state(host_or_query)
    if not recipient_seat or recipient_seat == controller:
        return False
    if not _is_in_game_player(state, recipient_seat):
        return False
    if not source_ident:
        return False
    talon_oid = str(getattr(talon_card, "object_id", "") or "")
    talon_ref = str(getattr(talon_card, "ref", "") or "")
    if source_ident == talon_oid or source_ident == talon_ref:
        return False
    source_card = _card_by_object_id_or_ref(host_or_query, source_ident)
    if source_card is None:
        return False
    if str(getattr(source_card, "object_id", "") or "") == talon_oid:
        return False
    if str(getattr(source_card, "ref", "") or "") == talon_ref:
        return False
    if getattr(source_card, "controller", None) != controller:
        return False
    return True


def can_activate_talon_of_pain(
    host_or_query: Any,
    source_card: Any,
    controller: str,
    x_value: int,
) -> bool:
    """Return True if ``source_card`` can activate Talon of Pain for ``x_value``."""
    if not isinstance(x_value, int) or isinstance(x_value, bool) or x_value < 0:
        return False
    if not _is_battlefield_permanent(source_card):
        return False
    if getattr(source_card, "controller", None) != controller:
        return False
    if getattr(source_card, "tapped", False):
        return False
    if talon_of_pain_charge_counters(source_card) < x_value:
        return False
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None or not bool(getattr(pstate, "in_game", True)):
        return False
    pool = _get_mana_pool(pstate)
    return _total_mana(pool) >= x_value


def legal_talon_any_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted legal 'any target' identifiers: players, creatures, planeswalkers, battles."""
    state = _resolve_state(host_or_query)
    targets: list[str] = []
    players = getattr(state, "players", None) or {}
    for seat, pstate in players.items():
        if bool(getattr(pstate, "in_game", True)):
            targets.append(f"{PLAYER_TARGET_PREFIX}{seat}")
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if not _is_battlefield_permanent(card):
            continue
        ref = getattr(card, "ref", None)
        if not ref:
            continue
        types = _card_types(host_or_query, card)
        if types & {"creature", "planeswalker", "battle"}:
            targets.append(str(ref))
    return tuple(sorted(set(targets)))


def parse_target_token(host_or_query: Any, raw_target: str) -> tuple[str, str]:
    """Parse a target token into ``(target_kind, target_id)``."""
    state = _resolve_state(host_or_query)
    if raw_target.startswith(PLAYER_TARGET_PREFIX):
        return ("player", raw_target[len(PLAYER_TARGET_PREFIX):])
    if _card_by_object_id_or_ref(host_or_query, raw_target) is not None:
        return ("permanent", raw_target)
    if _is_in_game_player(state, raw_target):
        return ("player", raw_target)
    return ("permanent", raw_target)


def pay_talon_of_pain_cost(
    sink: Any,
    source_card: Any,
    controller: str,
    x_value: int,
) -> dict[str, int]:
    """Tap ``source_card``, remove ``x_value`` charge counters, and spend ``x_value`` generic mana."""
    if not can_activate_talon_of_pain(sink, source_card, controller, x_value):
        raise SemanticNodeError(f"Cannot pay Talon of Pain cost for X={x_value}")
    state = _resolve_state(sink)
    pstate = state.players[controller]
    spent: dict[str, int] = {}
    remaining = x_value
    for key in ("C", "W", "U", "B", "R", "G"):
        if remaining <= 0:
            break
        avail = int(pstate.mana_pool.get(key, 0) or 0)
        if avail > 0:
            take = min(avail, remaining)
            pstate.mana_pool[key] = avail - take
            spent[key] = take
            remaining -= take
    counters = _get_counters(source_card)
    counters[TALON_COUNTER_KIND] = max(0, int(counters.get(TALON_COUNTER_KIND, 0) or 0) - x_value)
    source_card.tapped = True
    return spent


def can_activate_coalborn_entity(
    host_or_query: Any,
    source_card: Any,
    controller: str,
) -> bool:
    """Return True if ``source_card`` can activate Coalborn Entity's ``{2}{R}`` ability.

    Note: no ``{T}`` in the cost, so neither tapped state nor summoning sickness
    prevents activation.
    """
    if not _is_battlefield_permanent(source_card):
        return False
    if getattr(source_card, "controller", None) != controller:
        return False
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None or not bool(getattr(pstate, "in_game", True)):
        return False
    pool = _get_mana_pool(pstate)
    if int(pool.get("R", 0) or 0) < 1:
        return False
    return _total_mana(pool) >= 3


def pay_coalborn_entity_cost(
    sink: Any,
    source_card: Any,
    controller: str,
) -> dict[str, int]:
    """Spend ``{2}{R}`` from ``controller``'s mana pool to activate Coalborn Entity."""
    if not can_activate_coalborn_entity(sink, source_card, controller):
        raise SemanticNodeError("Cannot pay Coalborn Entity {2}{R} activation cost")
    state = _resolve_state(sink)
    pstate = state.players[controller]
    spent: dict[str, int] = {"R": 1}
    pstate.mana_pool["R"] = int(pstate.mana_pool.get("R", 0) or 0) - 1
    remaining = 2
    for key in ("C", "W", "U", "B", "G", "R"):
        if remaining <= 0:
            break
        avail = int(pstate.mana_pool.get(key, 0) or 0)
        if avail > 0:
            take = min(avail, remaining)
            pstate.mana_pool[key] = avail - take
            spent[key] = spent.get(key, 0) + take
            remaining -= take
    return spent


def _is_legal_coalborn_permanent(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    types = _card_types(host_or_query, card)
    if "planeswalker" in types:
        return True
    if "creature" in types and _card_is_token(card):
        return True
    return False


def legal_coalborn_entity_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted legal targets: creature tokens, players, or planeswalkers."""
    state = _resolve_state(host_or_query)
    targets: list[str] = []
    players = getattr(state, "players", None) or {}
    for seat, pstate in players.items():
        if bool(getattr(pstate, "in_game", True)):
            targets.append(f"{PLAYER_TARGET_PREFIX}{seat}")
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        ref = getattr(card, "ref", None)
        if ref and _is_legal_coalborn_permanent(host_or_query, card):
            targets.append(str(ref))
    return tuple(sorted(set(targets)))


def _apply_damage(
    host_or_query: Any,
    source_card: Any | None,
    target_kind: str,
    target_id: str,
    amount: int,
    *,
    require_coalborn_legality: bool = False,
) -> tuple[bool, dict[str, Any]]:
    state = _resolve_state(host_or_query)
    if amount <= 0:
        return True, {"damage_dealt": 0, "fizzled": False}

    if target_kind == "player":
        if not _is_in_game_player(state, target_id):
            return False, {"damage_dealt": 0, "fizzled": True, "reason": "player_not_in_game"}
        pstate = state.players[target_id]
        life_before = int(getattr(pstate, "life", 0) or 0)
        pstate.life = life_before - amount
        return True, {
            "damage_dealt": amount,
            "fizzled": False,
            "life_before": life_before,
            "life_after": pstate.life,
        }

    target = _card_by_object_id_or_ref(host_or_query, target_id)
    if not _is_battlefield_permanent(target):
        return False, {"damage_dealt": 0, "fizzled": True, "reason": "permanent_not_on_battlefield"}
    if require_coalborn_legality and not _is_legal_coalborn_permanent(host_or_query, target):
        return False, {"damage_dealt": 0, "fizzled": True, "reason": "illegal_coalborn_target"}
    types = _card_types(host_or_query, target)
    if not (types & {"creature", "planeswalker", "battle"}):
        return False, {"damage_dealt": 0, "fizzled": True, "reason": "not_damageable_permanent"}

    result: dict[str, Any] = {"damage_dealt": amount, "fizzled": False}
    if "creature" in types:
        before = int(getattr(target, "marked_damage", 0) or 0)
        target.marked_damage = before + amount
        result["marked_damage_before"] = before
        result["marked_damage_after"] = target.marked_damage
        if "deathtouch" in _card_keywords_lower(host_or_query, source_card):
            target.deathtouch_damage = True
    if "planeswalker" in types:
        counters = _get_counters(target)
        before = int(counters.get("loyalty", 0) or 0)
        counters["loyalty"] = max(0, before - amount)
        result["loyalty_before"] = before
        result["loyalty_after"] = counters["loyalty"]
    if "battle" in types:
        counters = _get_counters(target)
        before = int(counters.get("defense", 0) or 0)
        counters["defense"] = max(0, before - amount)
        result["defense_before"] = before
        result["defense_after"] = counters["defense"]
    return True, result


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TalonOfPainTriggerIntent:
    controller: str
    source_ref: str
    damage_source_ref: str
    recipient_seat: str
    damage_amount: int
    capability: str = TALON_TRIGGER_CAPABILITY


@dataclass(frozen=True)
class TalonOfPainDamageIntent:
    controller: str
    source_ref: str
    x_value: int
    target_kind: str
    target_id: str
    capability: str = TALON_ACTIVATE_CAPABILITY


@dataclass(frozen=True)
class CoalbornEntityDamageIntent:
    controller: str
    source_ref: str
    target_kind: str
    target_id: str
    capability: str = COALBORN_CAPABILITY


P2_B6_44_INTENT_TYPES = (
    TalonOfPainTriggerIntent,
    TalonOfPainDamageIntent,
    CoalbornEntityDamageIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_talon_trigger(
    sink: Any,
    intent: TalonOfPainTriggerIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    talon = _card_by_object_id_or_ref(sink, intent.source_ref)
    if not _is_battlefield_permanent(talon):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "damage_source_ref": intent.damage_source_ref,
            "recipient_seat": intent.recipient_seat,
            "damage_amount": intent.damage_amount,
            "counter_added": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            TALON_TRIGGER_EVENT,
            f"{TALON_OF_PAIN_NAME}: trigger fizzled (no longer on battlefield)",
            details,
        )
        return actor, details

    if not talon_of_pain_trigger_applies(
        sink,
        talon,
        actor,
        intent.damage_source_ref,
        intent.recipient_seat,
        intent.damage_amount,
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "damage_source_ref": intent.damage_source_ref,
            "recipient_seat": intent.recipient_seat,
            "damage_amount": intent.damage_amount,
            "counter_added": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            TALON_TRIGGER_EVENT,
            f"{TALON_OF_PAIN_NAME}: trigger skipped (condition not met)",
            details,
        )
        return actor, details

    counters = _get_counters(talon)
    before = int(counters.get(TALON_COUNTER_KIND, 0) or 0)
    counters[TALON_COUNTER_KIND] = before + 1
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "damage_source_ref": intent.damage_source_ref,
        "recipient_seat": intent.recipient_seat,
        "damage_amount": intent.damage_amount,
        "counter_added": True,
        "charge_before": before,
        "charge_after": counters[TALON_COUNTER_KIND],
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        TALON_TRIGGER_EVENT,
        f"{TALON_OF_PAIN_NAME}: added 1 charge counter ({before} -> {counters[TALON_COUNTER_KIND]})",
        details,
    )
    return actor, details


def _execute_talon_damage(
    sink: Any,
    intent: TalonOfPainDamageIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    talon = _card_by_object_id_or_ref(sink, intent.source_ref)
    ok, dmg_info = _apply_damage(
        sink,
        talon,
        intent.target_kind,
        intent.target_id,
        intent.x_value,
        require_coalborn_legality=False,
    )
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "x_value": intent.x_value,
        "target_kind": intent.target_kind,
        "target_id": intent.target_id,
        "triggered_self": False,
        **dmg_info,
    }
    _log_event(
        sink,
        actor,
        TALON_DAMAGE_EVENT,
        f"{TALON_OF_PAIN_NAME}: dealt {dmg_info['damage_dealt']} damage to {intent.target_kind} {intent.target_id}"
        if ok
        else f"{TALON_OF_PAIN_NAME}: damage fizzled for {intent.target_kind} {intent.target_id}",
        details,
    )
    return actor, details


def _execute_coalborn_damage(
    sink: Any,
    intent: CoalbornEntityDamageIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    source = _card_by_object_id_or_ref(sink, intent.source_ref)
    ok, dmg_info = _apply_damage(
        sink,
        source,
        intent.target_kind,
        intent.target_id,
        1,
        require_coalborn_legality=True,
    )
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_kind": intent.target_kind,
        "target_id": intent.target_id,
        **dmg_info,
    }
    _log_event(
        sink,
        actor,
        COALBORN_EVENT,
        f"{COALBORN_ENTITY_NAME}: dealt {dmg_info['damage_dealt']} damage to {intent.target_kind} {intent.target_id}"
        if ok
        else f"{COALBORN_ENTITY_NAME}: damage fizzled for {intent.target_kind} {intent.target_id}",
        details,
    )
    return actor, details


def execute_p2_b6_44_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TalonOfPainTriggerIntent):
        return _execute_talon_trigger(sink, intent)
    if isinstance(intent, TalonOfPainDamageIntent):
        return _execute_talon_damage(sink, intent)
    if isinstance(intent, CoalbornEntityDamageIntent):
        return _execute_coalborn_damage(sink, intent)
    raise TypeError(f"Unsupported p2_b6_44 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

bind_p2_b6_44_effect = make_op_guarded_effect_binder(
    P2_B6_44_OPS,
    partial(shared_require_controller_and_bind_source, error_cls=SemanticNodeError),
)
