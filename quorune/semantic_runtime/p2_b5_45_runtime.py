"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-225`` (``p2-b5-45``).

Cards covered:
1. Combustion Man (``533b107c-fd66-45ef-b74e-e6bd9b75ea8f``)
   - ``Whenever Combustion Man attacks, destroy target permanent unless its
     controller has Combustion Man deal damage to them equal to his power.``

2. Joo Dee, One of Many (``4601ed7b-716e-4c89-b733-1eeabe8bf5a2``)
   - ``{B}, {T}: Surveil 1. Create a token that's a copy of this creature, then
     sacrifice an artifact or creature. Activate only as a sorcery.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

COMBUSTION_MAN_ORACLE_ID = "533b107c-fd66-45ef-b74e-e6bd9b75ea8f"
COMBUSTION_MAN_NAME = "Combustion Man"
COMBUSTION_MAN_TEMPLATE_ID = "p2-b5-45-combustion-man-v1"
COMBUSTION_MAN_OP = "p2_b5_45_combustion_man"
COMBUSTION_MAN_DECIDE_OP = "p2_b5_45_combustion_man_decide"
COMBUSTION_MAN_HANDLER_ID = "choice.p2_b5_45.combustion_man.v1"
COMBUSTION_MAN_DECIDE_HANDLER_ID = "choice.p2_b5_45.combustion_man_decide.v1"
COMBUSTION_MAN_CAPABILITY = "trigger.attacks.combustion_man_punisher_destroy_or_damage"
COMBUSTION_MAN_EVENT = "p2.b5_45.combustion_man.resolved"
COMBUSTION_MAN_BASE_POWER = 4
CM_DECISION_TAKE_DAMAGE = "take_damage"
CM_DECISION_DESTROY = "destroy"
COMBUSTION_MAN_DECISIONS: tuple[str, ...] = (
    CM_DECISION_TAKE_DAMAGE,
    CM_DECISION_DESTROY,
)

JOO_DEE_ORACLE_ID = "4601ed7b-716e-4c89-b733-1eeabe8bf5a2"
JOO_DEE_NAME = "Joo Dee, One of Many"
JOO_DEE_TEMPLATE_ID = "p2-b5-45-joo-dee-one-of-many-v1"
JOO_DEE_OP = "p2_b5_45_joo_dee_one_of_many"
JOO_DEE_SACRIFICE_OP = "p2_b5_45_joo_dee_sacrifice"
JOO_DEE_HANDLER_ID = "choice.p2_b5_45.joo_dee_one_of_many.v1"
JOO_DEE_SACRIFICE_HANDLER_ID = "choice.p2_b5_45.joo_dee_sacrifice.v1"
JOO_DEE_CAPABILITY = "activated.joo_dee_one_of_many.surveil_copy_sacrifice"
JOO_DEE_SURVEIL_COPY_EVENT = "p2.b5_45.joo_dee_one_of_many.surveil_copy"
JOO_DEE_SACRIFICE_EVENT = "p2.b5_45.joo_dee_one_of_many.sacrifice"
JD_SURVEIL_TOP = "top"
JD_SURVEIL_GRAVEYARD = "graveyard"
JD_SURVEIL_NONE = "none"
JOO_DEE_SURVEIL_CHOICES: tuple[str, ...] = (
    JD_SURVEIL_TOP,
    JD_SURVEIL_GRAVEYARD,
)

P2_B5_45_ORACLE_IDS: dict[str, str] = {
    COMBUSTION_MAN_NAME: COMBUSTION_MAN_ORACLE_ID,
    JOO_DEE_NAME: JOO_DEE_ORACLE_ID,
}

P2_B5_45_OPS: frozenset[str] = frozenset(
    {
        COMBUSTION_MAN_OP,
        COMBUSTION_MAN_DECIDE_OP,
        JOO_DEE_OP,
        JOO_DEE_SACRIFICE_OP,
    }
)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    for attr in ("turn_sequence", "turn_number"):
        val = getattr(state, attr, None)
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


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(host_or_query, identifier)


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", None) or getattr(card, "controller", None) or "")


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", None) or getattr(card, "owner", None) or "")


def _effective_card_data(host_or_query: Any, card: Any) -> dict[str, Any]:
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_token"):
        return {
            "name": str(getattr(card, "printed_name", "") or annotations.get("name") or ""),
            "type_line": str(annotations.get("type_line") or getattr(card, "type_line", "") or ""),
            "power": annotations.get("power"),
            "toughness": annotations.get("toughness"),
            "mana_cost": str(annotations.get("mana_cost") or ""),
            "mana_value": annotations.get("mana_value", 0),
            "keywords": list(annotations.get("keywords") or ()),
            "colors": list(annotations.get("colors") or ()),
        }
    getter = getattr(host_or_query, "_effective_card_data", None)
    if callable(getter):
        data = getter(card)
        if isinstance(data, Mapping):
            return dict(data)
    card_db = getattr(host_or_query, "card_db", None)
    name = str(getattr(card, "printed_name", "") or "")
    if card_db is not None and name:
        try:
            rec = card_db.lookup(name)
        except Exception:
            rec = None
        if rec is not None:
            return {
                "name": rec.name,
                "type_line": rec.type_line or "",
                "power": rec.power,
                "toughness": rec.toughness,
                "mana_cost": rec.mana_cost or "",
                "mana_value": rec.mana_value,
                "keywords": list(getattr(rec, "keywords", ()) or ()),
                "colors": list(getattr(rec, "colors", ()) or ()),
            }
    return {
        "name": name,
        "type_line": str(getattr(card, "type_line", "") or ""),
        "power": getattr(card, "printed_power", None),
        "toughness": getattr(card, "printed_toughness", None),
        "mana_cost": str(getattr(card, "mana_cost", "") or ""),
        "mana_value": getattr(card, "mana_value", None),
        "keywords": list(getattr(card, "keywords", ()) or ()),
        "colors": list(getattr(card, "colors", ()) or ()),
    }


def _card_has_any_type(host_or_query: Any, card: Any, card_types: tuple[str, ...]) -> bool:
    if card is None:
        return False
    data = _effective_card_data(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    types, _subtypes, _supertypes = type_parts(type_line)
    lowered = {t.lower() for t in card_types}
    return any(t in types for t in lowered)


def _card_is_artifact_or_creature(host_or_query: Any, card: Any) -> bool:
    return _card_has_any_type(host_or_query, card, ("artifact", "creature"))


def _parse_optional_int(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        return int(raw)
    if isinstance(raw, str):
        stripped = raw.strip()
        if stripped.lstrip("-").isdigit():
            return int(stripped)
    return None


def _numeric_power(host_or_query: Any, card: Any, fallback: int = 0) -> int:
    if card is None:
        return fallback
    stat_fn = getattr(host_or_query, "_numeric_stat", None)
    if callable(stat_fn):
        try:
            return int(stat_fn(card.object_id, "power"))
        except Exception:
            pass
    eff_fn = getattr(host_or_query, "effective_power", None)
    if callable(eff_fn):
        try:
            return int(eff_fn(card.object_id))
        except Exception:
            pass
    data = _effective_card_data(host_or_query, card)
    parsed = _parse_optional_int(data.get("power"))
    base = fallback if parsed is None else parsed
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


def _is_token(card: Any) -> bool:
    if bool(getattr(card, "is_token", False)):
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        return bool(annotations.get("is_token", False))
    return False


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def _move_card_to_graveyard(sink: Any, card: Any) -> bool:
    """Move ``card`` from its current zone to its owner's graveyard (lazily using ``ZoneTransitionOwner``)."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    owner_seat = _card_owner(card)
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "graveyard", controller=owner_seat)
        return True
    except Exception:
        pass
    mover = getattr(sink, "move_card", None)
    if callable(mover):
        try:
            mover(object_id, "graveyard", controller=owner_seat)
            return True
        except Exception:
            pass
    for player in getattr(state, "players", {}).values():
        for zone_cards in player.zones.values():
            if object_id in zone_cards:
                zone_cards.remove(object_id)
    dest_player = getattr(state, "players", {}).get(owner_seat)
    if dest_player is not None:
        dest_player.zones.setdefault("graveyard", []).append(object_id)
    card.zone = "graveyard"
    card.controller = owner_seat
    return True


def _destroy_permanent(sink: Any, card: Any) -> bool:
    """Destroy a battlefield permanent (returns False if indestructible or not on battlefield)."""
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    data = _effective_card_data(sink, card)
    keywords = {str(k).lower() for k in (data.get("keywords") or ())}
    if "indestructible" in keywords:
        return False
    return _move_card_to_graveyard(sink, card)


# ---------------------------------------------------------------------------
# Combustion Man helpers
# ---------------------------------------------------------------------------

def legal_battlefield_permanent_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all permanents currently on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is not None and getattr(card, "zone", None) == "battlefield":
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def combustion_man_damage_amount(
    host_or_query: Any,
    source_ref: str,
    power_snapshot: int | None = None,
) -> int:
    """Determine Combustion Man's current power (CR 608.2h LKI fallback)."""
    source = _card_by_object_id_or_ref(host_or_query, source_ref)
    if source is not None and getattr(source, "zone", None) == "battlefield":
        return max(0, _numeric_power(host_or_query, source, fallback=COMBUSTION_MAN_BASE_POWER))
    if power_snapshot is not None:
        return max(0, int(power_snapshot))
    if source is not None:
        return max(0, _numeric_power(host_or_query, source, fallback=COMBUSTION_MAN_BASE_POWER))
    return COMBUSTION_MAN_BASE_POWER


# ---------------------------------------------------------------------------
# Joo Dee, One of Many helpers
# ---------------------------------------------------------------------------

def can_activate_sorcery_speed(host_or_query: Any, seat: str) -> bool:
    """Return True if ``seat`` may activate a sorcery-speed ability (CR 307.5)."""
    state = _resolve_state(host_or_query)
    active = str(getattr(state, "active_player", "") or "")
    if active and active != seat:
        return False
    phase = str(getattr(state, "phase", "") or "").lower()
    step = str(getattr(state, "step", "") or "").lower()
    if phase and "main" not in phase and "main" not in step:
        return False
    stack = getattr(state, "stack", None)
    if stack is not None and len(stack) > 0:
        return False
    return True


def legal_sacrifice_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of artifacts or creatures on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in player.zones.get("battlefield", ()):
        card = cards.get(oid)
        if card is None or getattr(card, "zone", None) != "battlefield":
            continue
        if _card_controller(card) != seat:
            continue
        if _card_is_artifact_or_creature(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def controller_has_library_card(host_or_query: Any, seat: str) -> bool:
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return False
    return bool(player.zones.get("library", ()))


def _create_joo_dee_token_copy(sink: Any, controller: str, source_ref: str) -> str:
    """Create a token that is a copy of Joo Dee, One of Many under ``controller``."""
    from ..model import CardInstance

    state = _resolve_state(sink)
    cards = getattr(state, "cards", None)
    if not isinstance(cards, dict):
        return ""
    source = _card_by_object_id_or_ref(sink, source_ref)
    if source is not None:
        data = _effective_card_data(sink, source)
        name = str(data.get("name") or getattr(source, "printed_name", JOO_DEE_NAME) or JOO_DEE_NAME)
        oracle_id = str(getattr(source, "oracle_id", "") or JOO_DEE_ORACLE_ID)
        type_line = str(data.get("type_line") or "Creature — Human Advisor")
        power = str(data.get("power") if data.get("power") is not None else "2")
        toughness = str(data.get("toughness") if data.get("toughness") is not None else "2")
        mana_cost = str(data.get("mana_cost") or "{1}{B}")
        mana_value = data.get("mana_value") if data.get("mana_value") is not None else 2
        colors = list(data.get("colors") or ["B"])
        keywords = list(data.get("keywords") or [])
    else:
        name = JOO_DEE_NAME
        oracle_id = JOO_DEE_ORACLE_ID
        type_line = "Creature — Human Advisor"
        power = "2"
        toughness = "2"
        mana_cost = "{1}{B}"
        mana_value = 2
        colors = ["B"]
        keywords = []

    seq = len(cards) + 1
    while f"tok_joo_dee_{seq}" in cards:
        seq += 1
    oid = f"tok_joo_dee_{seq}"
    ref = f"joo_dee_token_{seq}"
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations={
            "is_token": True,
            "is_copy": True,
            "copied_from_ref": source_ref,
            "name": name,
            "type_line": type_line,
            "power": power,
            "toughness": toughness,
            "mana_cost": mana_cost,
            "mana_value": mana_value,
            "colors": colors,
            "keywords": keywords,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    if hasattr(token, "is_token"):
        try:
            token.is_token = True
        except Exception:
            pass
    cards[oid] = token
    player = getattr(state, "players", {}).get(controller)
    if player is not None:
        player.zones.setdefault("battlefield", []).append(oid)
    return ref


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CombustionManIntent:
    source_ref: str
    controller: str
    target_ref: str
    target_controller: str
    decision: str
    damage_amount: int = COMBUSTION_MAN_BASE_POWER
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class JooDeeSurveilCopyIntent:
    source_ref: str
    controller: str
    surveil_destination: str = JD_SURVEIL_TOP
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class JooDeeSacrificeIntent:
    source_ref: str
    controller: str
    sacrifice_ref: str = ""
    turn_sequence: int = 0


P2_B5_45_INTENT_TYPES = (
    CombustionManIntent,
    JooDeeSurveilCopyIntent,
    JooDeeSacrificeIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_45_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_45_OPS:
        return None
    controller = str(getattr(item, "controller", "") or raw_effect.get("player") or "")
    source_oid = str(getattr(item, "source_object_id", "") or "")
    state = _resolve_state(host)
    source_card = (getattr(state, "cards", None) or {}).get(source_oid)
    source_ref = str(getattr(source_card, "ref", "") or raw_effect.get("source_ref") or source_oid)
    turn_seq = _current_turn_sequence(host)

    if op == COMBUSTION_MAN_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "legal_target_refs": list(legal_battlefield_permanent_refs(host)),
            "damage_amount": combustion_man_damage_amount(host, source_ref),
            "turn_sequence": turn_seq,
        }

    if op == COMBUSTION_MAN_DECIDE_OP:
        target_ref = str(raw_effect.get("target_ref") or "")
        target_card = _card_by_object_id_or_ref(host, target_ref)
        target_controller = str(
            raw_effect.get("target_controller")
            or (_card_controller(target_card) if target_card is not None else "")
        )
        damage_amount = combustion_man_damage_amount(
            host,
            source_ref,
            power_snapshot=_parse_optional_int(raw_effect.get("damage_amount")),
        )
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "target_ref": target_ref,
            "target_controller": target_controller,
            "damage_amount": damage_amount,
            "turn_sequence": turn_seq,
        }

    if op == JOO_DEE_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "has_library_card": controller_has_library_card(host, controller),
            "sorcery_speed_ok": can_activate_sorcery_speed(host, controller),
            "turn_sequence": turn_seq,
        }

    if op == JOO_DEE_SACRIFICE_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "legal_sacrifice_refs": list(legal_sacrifice_refs(host, controller)),
            "turn_sequence": turn_seq,
        }

    return None


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_combustion_man(
    sink: Any,
    intent: CombustionManIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if target is None or getattr(target, "zone", None) != "battlefield":
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "target_controller": intent.target_controller,
            "decision": intent.decision,
            "damage_dealt": 0,
            "destroyed": False,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            COMBUSTION_MAN_EVENT,
            f"{COMBUSTION_MAN_NAME}: target {intent.target_ref} is no longer on the battlefield",
            details,
        )
        return actor, details

    target_controller = intent.target_controller or _card_controller(target)
    damage_dealt = 0
    destroyed = False

    if intent.decision == CM_DECISION_TAKE_DAMAGE:
        damage_amount = combustion_man_damage_amount(
            sink,
            intent.source_ref,
            power_snapshot=intent.damage_amount,
        )
        player = getattr(state, "players", {}).get(target_controller)
        if player is not None and damage_amount > 0:
            player.life = int(getattr(player, "life", 40)) - damage_amount
            damage_dealt = damage_amount
    else:
        destroyed = _destroy_permanent(sink, target)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": intent.target_ref,
        "target_controller": target_controller,
        "decision": intent.decision,
        "damage_dealt": damage_dealt,
        "destroyed": destroyed,
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        COMBUSTION_MAN_EVENT,
        (
            f"{COMBUSTION_MAN_NAME}: dealt {damage_dealt} damage to {target_controller}"
            if intent.decision == CM_DECISION_TAKE_DAMAGE
            else f"{COMBUSTION_MAN_NAME}: destroy {intent.target_ref} (destroyed={destroyed})"
        ),
        details,
    )
    return actor, details


def _execute_joo_dee_surveil_copy(
    sink: Any,
    intent: JooDeeSurveilCopyIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    player = getattr(state, "players", {}).get(actor)

    surveil_card_ref = ""
    actual_dest = JD_SURVEIL_NONE
    if player is not None:
        library = player.zones.get("library", [])
        if library:
            top_oid = library[0]
            top_card = (getattr(state, "cards", None) or {}).get(top_oid)
            if top_card is not None:
                surveil_card_ref = str(top_card.ref)
                if intent.surveil_destination == JD_SURVEIL_GRAVEYARD:
                    _move_card_to_graveyard(sink, top_card)
                    actual_dest = JD_SURVEIL_GRAVEYARD
                else:
                    actual_dest = JD_SURVEIL_TOP

    token_ref = _create_joo_dee_token_copy(sink, actor, intent.source_ref)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "surveil_card_ref": surveil_card_ref,
        "surveil_destination": actual_dest,
        "token_ref": token_ref,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        JOO_DEE_SURVEIL_COPY_EVENT,
        f"{JOO_DEE_NAME}: surveil 1 ({actual_dest}), created token copy {token_ref}",
        details,
    )
    return actor, details


def _execute_joo_dee_sacrifice(
    sink: Any,
    intent: JooDeeSacrificeIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    sacrificed_ref = ""
    if intent.sacrifice_ref:
        target = _card_by_object_id_or_ref(sink, intent.sacrifice_ref)
        if (
            target is not None
            and getattr(target, "zone", None) == "battlefield"
            and _card_controller(target) == actor
            and _card_is_artifact_or_creature(sink, target)
        ):
            if _move_card_to_graveyard(sink, target):
                sacrificed_ref = str(target.ref)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "sacrifice_ref": intent.sacrifice_ref,
        "sacrificed_ref": sacrificed_ref,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        JOO_DEE_SACRIFICE_EVENT,
        f"{JOO_DEE_NAME}: sacrificed {sacrificed_ref or 'nothing'}",
        details,
    )
    return actor, details


def execute_p2_b5_45_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, CombustionManIntent):
        return _execute_combustion_man(sink, intent)
    if isinstance(intent, JooDeeSurveilCopyIntent):
        return _execute_joo_dee_surveil_copy(sink, intent)
    if isinstance(intent, JooDeeSacrificeIntent):
        return _execute_joo_dee_sacrifice(sink, intent)
    raise TypeError(f"Unsupported p2_b5_45 intent: {type(intent).__name__}")
