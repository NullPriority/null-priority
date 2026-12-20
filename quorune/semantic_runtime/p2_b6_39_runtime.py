"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-279`` (``p2-b6-39``).

Cards covered:
1. Fertilid's Favor (``e2da8c3e-6ffc-41dd-a68a-62e64f7e9c60``)
   - ``Target player searches their library for a basic land card, puts it onto
     the battlefield tapped, then shuffles. Put two +1/+1 counters on up to one
     target artifact or creature.``

2. Sunder the Gateway (``88d49309-e7d7-486d-8696-cd66bec2fe33``)
   - ``Choose one —
     • Destroy target nontoken artifact or enchantment an opponent controls.
       Incubate 2.
     • Incubate 2, then transform an Incubator token you control.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

FERTILIDS_FAVOR_ORACLE_ID = "e2da8c3e-6ffc-41dd-a68a-62e64f7e9c60"
FERTILIDS_FAVOR_NAME = "Fertilid's Favor"
FERTILIDS_FAVOR_TEMPLATE_ID = "p2-b6-39-fertilids-favor-v1"
FERTILIDS_FAVOR_OP = "p2_b6_39_fertilids_favor"
FERTILIDS_FAVOR_COUNTERS_OP = "p2_b6_39_fertilids_favor_counters"
FERTILIDS_FAVOR_LAND_OP = "p2_b6_39_fertilids_favor_land"
FERTILIDS_FAVOR_HANDLER_ID = "choice.p2_b6_39.fertilids_favor.v1"
FERTILIDS_FAVOR_COUNTERS_HANDLER_ID = "choice.p2_b6_39.fertilids_favor_counters.v1"
FERTILIDS_FAVOR_LAND_HANDLER_ID = "choice.p2_b6_39.fertilids_favor_land.v1"
FERTILIDS_FAVOR_CAPABILITY = "spell.fertilids_favor.target_player_search_basic_and_counters"
FERTILIDS_FAVOR_EVENT = "p2.b6_39.fertilids_favor.resolved"
OPTION_DECLINE = "decline"

SUNDER_THE_GATEWAY_ORACLE_ID = "88d49309-e7d7-486d-8696-cd66bec2fe33"
SUNDER_THE_GATEWAY_NAME = "Sunder the Gateway"
SUNDER_THE_GATEWAY_TEMPLATE_ID = "p2-b6-39-sunder-the-gateway-v1"
SUNDER_THE_GATEWAY_OP = "p2_b6_39_sunder_the_gateway"
SUNDER_DESTROY_OP = "p2_b6_39_sunder_destroy"
SUNDER_TRANSFORM_OP = "p2_b6_39_sunder_transform"
SUNDER_THE_GATEWAY_HANDLER_ID = "choice.p2_b6_39.sunder_the_gateway.v1"
SUNDER_DESTROY_HANDLER_ID = "choice.p2_b6_39.sunder_destroy.v1"
SUNDER_TRANSFORM_HANDLER_ID = "choice.p2_b6_39.sunder_transform.v1"
SUNDER_THE_GATEWAY_CAPABILITY = "spell.sunder_the_gateway.modal_destroy_or_transform_incubate"
SUNDER_MODE_DESTROY = "destroy_incubate"
SUNDER_MODE_TRANSFORM = "incubate_transform"
SUNDER_RESOLVED_EVENT = "p2.b6_39.sunder_the_gateway.resolved"
SUNDER_TRANSFORMED_EVENT = "p2.b6_39.sunder_the_gateway.transformed"

INCUBATOR_TOKEN_NAME = "Incubator"
INCUBATOR_TYPE_LINE = "Token Artifact — Incubator"
PHYREXIAN_TYPE_LINE = "Token Artifact Creature — Phyrexian"
INCUBATOR_STATS_KEY = "p2_b6_39_incubator_seq"

P2_B6_39_ORACLE_IDS: dict[str, str] = {
    FERTILIDS_FAVOR_NAME: FERTILIDS_FAVOR_ORACLE_ID,
    SUNDER_THE_GATEWAY_NAME: SUNDER_THE_GATEWAY_ORACLE_ID,
}

P2_B6_39_OPS: frozenset[str] = frozenset(
    {
        FERTILIDS_FAVOR_OP,
        FERTILIDS_FAVOR_COUNTERS_OP,
        FERTILIDS_FAVOR_LAND_OP,
        SUNDER_THE_GATEWAY_OP,
        SUNDER_DESTROY_OP,
        SUNDER_TRANSFORM_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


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
    if isinstance(oid, str) and oid:
        try:
            rec = card_db.by_oracle_id(oid)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _card_type_sets(host_or_query: Any, card: Any) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """Return lowercase ``(types, subtypes, supertypes)``."""
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset(), frozenset(), frozenset()
    types, subtypes, supertypes = type_parts(tl)
    return (
        frozenset(t.lower() for t in types),
        frozenset(s.lower() for s in subtypes),
        frozenset(sp.lower() for sp in supertypes),
    )


def _is_in_game_player(state: Any, seat: str) -> bool:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    return pstate is not None and bool(getattr(pstate, "in_game", True))


def _is_battlefield_permanent(card: Any) -> bool:
    return card is not None and getattr(card, "zone", None) == "battlefield"


def _is_basic_land(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    types, _, supertypes = _card_type_sets(host_or_query, card)
    return "land" in types and "basic" in supertypes


def _is_artifact_or_creature(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    types, _, _ = _card_type_sets(host_or_query, card)
    return "artifact" in types or "creature" in types


def _is_nontoken_opponent_artifact_or_enchantment(
    host_or_query: Any,
    card: Any,
    controller: str,
) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    if getattr(card, "controller", None) == controller:
        return False
    if bool(getattr(card, "is_token", False)):
        return False
    types, _, _ = _card_type_sets(host_or_query, card)
    return "artifact" in types or "enchantment" in types


def _is_untransformed_incubator_token(
    host_or_query: Any,
    card: Any,
    controller: str,
) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    if getattr(card, "controller", None) != controller:
        return False
    if not bool(getattr(card, "is_token", False)):
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("transformed") is True:
        return False
    if isinstance(ann, Mapping) and ann.get("is_incubator") is True:
        return True
    types, subtypes, _ = _card_type_sets(host_or_query, card)
    return "artifact" in types and "incubator" in subtypes


def _card_has_indestructible(host_or_query: Any, card: Any) -> bool:
    raw = getattr(card, "keywords", None)
    if isinstance(raw, (list, tuple, set, frozenset)):
        if any(str(k).lower() == "indestructible" for k in raw):
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("indestructible"):
            return True
        ann_kw = ann.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "indestructible" for k in ann_kw):
                return True
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        ot = str(getattr(rec, "oracle_text", None) or "").lower()
        if "indestructible" in ot:
            return True
    return False


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def legal_in_game_players(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    seats = [
        str(seat)
        for seat, pstate in players.items()
        if bool(getattr(pstate, "in_game", True))
    ]
    return tuple(sorted(set(seats)))


def legal_basic_lands_in_library(host_or_query: Any, seat: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return ()
    lib = (getattr(pstate, "zones", None) or {}).get("library", [])
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in lib:
        card = cards.get(oid)
        if card is not None and getattr(card, "ref", None) and _is_basic_land(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_artifacts_or_creatures(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and _is_artifact_or_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_sunder_destroy_targets(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_nontoken_opponent_artifact_or_enchantment(host_or_query, card, controller)
    ]
    return tuple(sorted(set(refs)))


def legal_sunder_modes(host_or_query: Any, controller: str) -> tuple[str, ...]:
    modes: list[str] = []
    if legal_sunder_destroy_targets(host_or_query, controller):
        modes.append(SUNDER_MODE_DESTROY)
    modes.append(SUNDER_MODE_TRANSFORM)
    return tuple(modes)


def legal_incubator_tokens(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_untransformed_incubator_token(host_or_query, card, controller)
    ]
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FertilidsFavorIntent:
    controller: str
    source_ref: str
    target_player: str
    land_ref: str
    counter_target_ref: str
    capability: str = FERTILIDS_FAVOR_CAPABILITY


@dataclass(frozen=True)
class SunderDestroyAndIncubateIntent:
    controller: str
    source_ref: str
    target_ref: str
    incubate_amount: int = 2
    capability: str = SUNDER_THE_GATEWAY_CAPABILITY


@dataclass(frozen=True)
class SunderIncubateIntent:
    controller: str
    source_ref: str
    incubate_amount: int = 2
    capability: str = SUNDER_THE_GATEWAY_CAPABILITY


@dataclass(frozen=True)
class SunderTransformIntent:
    controller: str
    source_ref: str
    incubator_ref: str
    capability: str = SUNDER_THE_GATEWAY_CAPABILITY


P2_B6_39_INTENT_TYPES = (
    FertilidsFavorIntent,
    SunderDestroyAndIncubateIntent,
    SunderIncubateIntent,
    SunderTransformIntent,
)


# ---------------------------------------------------------------------------
# Zone & token helpers
# ---------------------------------------------------------------------------

def _move_card(sink: Any, card: Any, dest_zone: str, *, controller: str, tapped: bool = False) -> None:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or getattr(card, "owner", None) or controller)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, dest_zone, controller=controller, tapped=tapped)
        return

    players = getattr(state, "players", {}) or {}
    if old_zone:
        for p in players.values():
            zone_list = (getattr(p, "zones", None) or {}).get(old_zone, [])
            if oid in zone_list:
                zone_list.remove(oid)
                break
    dest_owner = str(getattr(card, "owner", None) or controller) if dest_zone == "graveyard" else controller
    dest_player = players.get(dest_owner)
    if dest_player is not None:
        dest_list = dest_player.zones.setdefault(dest_zone, [])
        if oid not in dest_list:
            dest_list.append(oid)
    card.zone = dest_zone
    card.controller = dest_owner
    card.tapped = tapped


def _shuffle_library(sink: Any, seat: str) -> bool:
    state = _resolve_state(sink)
    players = getattr(state, "players", {}) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    lib = (getattr(pstate, "zones", None) or {}).get("library")
    if not isinstance(lib, list):
        return False
    if len(lib) <= 1:
        return True
    rng = getattr(sink, "rng", None) or getattr(state, "rng", None)
    if rng is not None and callable(getattr(rng, "shuffle", None)):
        rng.shuffle(lib)
    else:
        import random

        seed = getattr(getattr(state, "config", None), "seed", 0)
        turn_seq = getattr(state, "turn_sequence", 0)
        random.Random(f"{seed}:{turn_seq}:{seat}:shuffle:{len(lib)}").shuffle(lib)
    return True


def _next_incubator_seq(state: Any, controller: str) -> int:
    players = getattr(state, "players", {}) or {}
    pstate = players.get(controller)
    if pstate is None:
        return 1
    stats = getattr(pstate, "stats", None)
    if stats is None:
        stats = {}
        setattr(pstate, "stats", stats)
    seq = int(stats.get(INCUBATOR_STATS_KEY, 0) or 0) + 1
    stats[INCUBATOR_STATS_KEY] = seq
    return seq


def _create_incubator_token(sink: Any, controller: str, counters_count: int) -> Any:
    """Create an Incubator artifact token with ``counters_count`` +1/+1 counters."""
    from ..model import CardInstance

    state = _resolve_state(sink)
    seq = _next_incubator_seq(state, controller)
    cards = getattr(state, "cards", None)
    if cards is None:
        cards = {}
        setattr(state, "cards", cards)
    oid = f"tok:incubator:{controller}:{seq}"
    while oid in cards:
        seq += 1
        oid = f"tok:incubator:{controller}:{seq}"
    ref = f"incubator:{controller}:{seq}"
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id="",
        printed_name=INCUBATOR_TOKEN_NAME,
        marked_damage=0,
        annotations={
            "type_line": INCUBATOR_TYPE_LINE,
            "is_incubator": True,
            "transformed": False,
            "transform_type_line": PHYREXIAN_TYPE_LINE,
            "transform_name": "Phyrexian",
            "power": 0,
            "toughness": 0,
            "abilities": ["{2}: Transform this token."],
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
        is_token=True,
    )
    if counters_count > 0:
        token.counters["+1/+1"] = counters_count
    cards[oid] = token
    players = getattr(state, "players", {}) or {}
    pstate = players.get(controller)
    if pstate is not None:
        bf = pstate.zones.setdefault("battlefield", [])
        if oid not in bf:
            bf.append(oid)
    return token


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_fertilids_favor(
    sink: Any,
    intent: FertilidsFavorIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    player_legal = _is_in_game_player(state, intent.target_player)
    counter_card = _card_by_object_id_or_ref(sink, intent.counter_target_ref) if intent.counter_target_ref else None
    counter_legal = _is_artifact_or_creature(sink, counter_card)

    if not player_legal and intent.counter_target_ref and not counter_legal:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_player": intent.target_player,
            "land_ref": "",
            "shuffled": False,
            "counter_target_ref": intent.counter_target_ref,
            "counters_added": 0,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            FERTILIDS_FAVOR_EVENT,
            f"{FERTILIDS_FAVOR_NAME}: fizzled (no legal targets)",
            details,
        )
        return actor, details

    moved_land_ref = ""
    shuffled = False
    if player_legal:
        if intent.land_ref:
            land_card = _card_by_object_id_or_ref(sink, intent.land_ref)
            if (
                land_card is not None
                and getattr(land_card, "zone", None) == "library"
                and getattr(land_card, "owner", None) == intent.target_player
                and _is_basic_land(sink, land_card)
            ):
                _move_card(sink, land_card, "battlefield", controller=intent.target_player, tapped=True)
                moved_land_ref = str(land_card.ref)
        shuffled = _shuffle_library(sink, intent.target_player)

    counters_added = 0
    if counter_legal and counter_card is not None:
        counters = getattr(counter_card, "counters", None)
        if counters is None:
            counters = {}
            setattr(counter_card, "counters", counters)
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 2
        counters_added = 2

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_player": intent.target_player,
        "land_ref": moved_land_ref,
        "shuffled": shuffled,
        "counter_target_ref": str(counter_card.ref) if counter_legal and counter_card is not None else "",
        "counters_added": counters_added,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        FERTILIDS_FAVOR_EVENT,
        f"{FERTILIDS_FAVOR_NAME}: target={intent.target_player}, land={moved_land_ref or 'none'}, counters={counters_added}",
        details,
    )
    return actor, details


def _execute_sunder_destroy_and_incubate(
    sink: Any,
    intent: SunderDestroyAndIncubateIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_nontoken_opponent_artifact_or_enchantment(sink, target, actor):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "mode": SUNDER_MODE_DESTROY,
            "target_ref": intent.target_ref,
            "destroyed": False,
            "indestructible": False,
            "incubator_ref": "",
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            SUNDER_RESOLVED_EVENT,
            f"{SUNDER_THE_GATEWAY_NAME}: fizzled (illegal destroy target {intent.target_ref})",
            details,
        )
        return actor, details

    indestructible = _card_has_indestructible(sink, target)
    destroyed = False
    if not indestructible:
        owner = str(getattr(target, "owner", None) or actor)
        _move_card(sink, target, "graveyard", controller=owner, tapped=False)
        destroyed = True

    token = _create_incubator_token(sink, actor, intent.incubate_amount)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "mode": SUNDER_MODE_DESTROY,
        "target_ref": str(target.ref),
        "destroyed": destroyed,
        "indestructible": indestructible,
        "incubator_ref": str(token.ref),
        "incubate_amount": intent.incubate_amount,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        SUNDER_RESOLVED_EVENT,
        f"{SUNDER_THE_GATEWAY_NAME}: destroy={destroyed}, incubated {intent.incubate_amount} -> {token.ref}",
        details,
    )
    return actor, details


def _execute_sunder_incubate(
    sink: Any,
    intent: SunderIncubateIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    token = _create_incubator_token(sink, actor, intent.incubate_amount)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "mode": SUNDER_MODE_TRANSFORM,
        "incubator_ref": str(token.ref),
        "incubate_amount": intent.incubate_amount,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        SUNDER_RESOLVED_EVENT,
        f"{SUNDER_THE_GATEWAY_NAME}: incubated {intent.incubate_amount} -> {token.ref}",
        details,
    )
    return actor, details


def _execute_sunder_transform(
    sink: Any,
    intent: SunderTransformIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    token = _card_by_object_id_or_ref(sink, intent.incubator_ref)
    if not _is_untransformed_incubator_token(sink, token, actor):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "incubator_ref": intent.incubator_ref,
            "transformed": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            SUNDER_TRANSFORMED_EVENT,
            f"{SUNDER_THE_GATEWAY_NAME}: transform skipped ({intent.incubator_ref} is not an untransformed Incubator token you control)",
            details,
        )
        return actor, details

    ann = dict(getattr(token, "annotations", None) or {})
    ann["type_line"] = PHYREXIAN_TYPE_LINE
    ann["is_incubator"] = False
    ann["transformed"] = True
    ann["power"] = 0
    ann["toughness"] = 0
    token.annotations = ann
    token.printed_name = "Phyrexian"
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "incubator_ref": str(token.ref),
        "transformed": True,
        "plus_one_counters": int((getattr(token, "counters", None) or {}).get("+1/+1", 0) or 0),
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        SUNDER_TRANSFORMED_EVENT,
        f"{SUNDER_THE_GATEWAY_NAME}: transformed {token.ref} into 0/0 Phyrexian artifact creature",
        details,
    )
    return actor, details


def execute_p2_b6_39_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, FertilidsFavorIntent):
        return _execute_fertilids_favor(sink, intent)
    if isinstance(intent, SunderDestroyAndIncubateIntent):
        return _execute_sunder_destroy_and_incubate(sink, intent)
    if isinstance(intent, SunderIncubateIntent):
        return _execute_sunder_incubate(sink, intent)
    if isinstance(intent, SunderTransformIntent):
        return _execute_sunder_transform(sink, intent)
    raise TypeError(f"Unsupported p2_b6_39 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_39_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_39_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
