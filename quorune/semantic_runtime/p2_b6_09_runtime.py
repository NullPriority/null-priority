"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-249`` (``p2-b6-09``).

Cards covered:
1. Giant Opportunity (Sorcery, {2}{G})
   - ``You may sacrifice two Foods. If you do, create a 7/7 green Giant creature
     token. Otherwise, create three Food tokens.``

2. Heir of the Ancient Fang (Creature — Snake Samurai, {2}{G}, 2/3)
   - ``This creature enters with a +1/+1 counter on it if you control a
     modified creature.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GIANT_OPPORTUNITY_NAME = "Giant Opportunity"
GIANT_OPPORTUNITY_TEMPLATE_ID = "p2-b6-09-giant-opportunity-v1"
GIANT_OPPORTUNITY_OP = "p2_b6_09_giant_opportunity"
GIANT_OPPORTUNITY_SACRIFICE_OP = "p2_b6_09_giant_opportunity_sacrifice"
GIANT_OPPORTUNITY_HANDLER_ID = "choice.p2_b6_09.giant_opportunity.v1"
GIANT_OPPORTUNITY_SACRIFICE_HANDLER_ID = "choice.p2_b6_09.giant_opportunity_sacrifice.v1"
GIANT_OPPORTUNITY_CAPABILITY = (
    "spell.giant_opportunity.optional_sac_two_foods_giant_or_three_foods"
)
GIANT_OPPORTUNITY_EVENT = "p2.b6_09.giant_opportunity.resolved"
GIANT_OPTION_SACRIFICE_TWO = "sacrifice_two_foods"
GIANT_OPTION_CREATE_FOODS = "create_three_foods"

FOOD_TOKEN_NAME = "Food"
FOOD_TOKEN_TYPE_LINE = "Artifact — Food"
FOOD_TOKEN_ORACLE_TEXT = "{2}, {T}, Sacrifice this token: You gain 3 life."
GIANT_TOKEN_NAME = "Giant"
GIANT_TOKEN_TYPE_LINE = "Creature — Giant"
GIANT_TOKEN_POWER = 7
GIANT_TOKEN_TOUGHNESS = 7
GIANT_TOKEN_COLORS: tuple[str, ...] = ("G",)

HEIR_OF_THE_ANCIENT_FANG_NAME = "Heir of the Ancient Fang"
HEIR_OF_THE_ANCIENT_FANG_TEMPLATE_ID = "p2-b6-09-heir-of-the-ancient-fang-v1"
HEIR_OF_THE_ANCIENT_FANG_OP = "p2_b6_09_heir_of_the_ancient_fang"
HEIR_OF_THE_ANCIENT_FANG_HANDLER_ID = "choice.p2_b6_09.heir_of_the_ancient_fang.v1"
HEIR_OF_THE_ANCIENT_FANG_CAPABILITY = (
    "replacement.heir_of_the_ancient_fang.enters_with_counter_if_modified"
)
HEIR_OF_THE_ANCIENT_FANG_EVENT = "p2.b6_09.heir_of_the_ancient_fang.entered"

P2_B6_09_OPS: frozenset[str] = frozenset(
    {
        GIANT_OPPORTUNITY_OP,
        GIANT_OPPORTUNITY_SACRIFICE_OP,
        HEIR_OF_THE_ANCIENT_FANG_OP,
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
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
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


def _card_type_parts(host_or_query: Any, card: Any) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return (frozenset(), frozenset(), frozenset())
    types, subtypes, supertypes = type_parts(tl)
    return (
        frozenset(t.lower() for t in types),
        frozenset(s.lower() for s in subtypes),
        frozenset(sp.lower() for sp in supertypes),
    )


def _is_battlefield_permanent(card: Any) -> bool:
    return card is not None and getattr(card, "zone", None) == "battlefield"


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _next_token_object_id(state: Any, prefix: str) -> str:
    cards = getattr(state, "cards", None) or {}
    idx = 1
    while True:
        candidate = f"tok_{prefix}_{idx}"
        if candidate not in cards:
            return candidate
        idx += 1


def _next_token_ref(state: Any, prefix: str) -> str:
    cards = getattr(state, "cards", None) or {}
    existing_refs = {getattr(card, "ref", None) for card in cards.values()}
    idx = 1
    while True:
        candidate = f"tok_{prefix}_ref_{idx}"
        if candidate not in existing_refs:
            return candidate
        idx += 1


def _create_token(
    sink: Any,
    *,
    controller: str,
    name: str,
    type_line: str,
    colors: tuple[str, ...] = (),
    power: int | None = None,
    toughness: int | None = None,
    oracle_text: str = "",
) -> Any:
    """Create a token on the battlefield under ``controller``."""
    from ..model import CardInstance

    state = _resolve_state(sink)
    prefix = name.lower().replace(" ", "_")
    oid = _next_token_object_id(state, prefix)
    ref = _next_token_ref(state, prefix)
    turn_seq = getattr(state, "turn_sequence", 0)
    if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
        turn_seq = 0
    annotations: dict[str, Any] = {
        "type_line": type_line,
        "colors": list(colors),
        "oracle_text": oracle_text,
        "is_token": True,
    }
    if power is not None:
        annotations["power"] = power
    if toughness is not None:
        annotations["toughness"] = toughness
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id="",
        printed_name=name,
        marked_damage=0,
        annotations=annotations,
        zone="battlefield",
        owner=controller,
        controller=controller,
        is_token=True,
        entered_battlefield_turn_sequence=turn_seq,
    )
    state.cards[oid] = token
    pstate = state.players.get(controller)
    if pstate is not None:
        bf = pstate.zones.setdefault("battlefield", [])
        if oid not in bf:
            bf.append(oid)
    return token


def _move_card_to_graveyard(sink: Any, card: Any, actor: str) -> None:
    """Sacrifice ``card`` to its owner's graveyard using ZoneTransitionOwner when available."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "graveyard", controller=owner)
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
    dest_player = players.get(owner)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault("graveyard", [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = "graveyard"
    card.controller = owner
    card.tapped = False


def _attached_target_ids(attachment: Any) -> set[str]:
    """Extract possible target object_id / ref strings an Aura or Equipment is attached to."""
    ids: set[str] = set()
    for attr in ("attached_to", "attached_to_object_id", "attached_to_ref"):
        val = getattr(attachment, attr, None)
        if isinstance(val, str) and val:
            ids.add(val)
    ann = getattr(attachment, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("attached_to", "attached_to_object_id", "attached_to_ref"):
            val = ann.get(key)
            if isinstance(val, str) and val:
                ids.add(val)
    return ids


# ---------------------------------------------------------------------------
# Public legality & CR 700.9 helpers
# ---------------------------------------------------------------------------

def is_food_permanent(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    _, subtypes, _ = _card_type_parts(host_or_query, card)
    return "food" in subtypes


def legal_food_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of Food permanents on the battlefield controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and is_food_permanent(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def is_creature_modified_on_battlefield(host_or_query: Any, creature: Any) -> bool:
    """Evaluate CR 700.9 modified status for a battlefield creature.

    A creature is modified if:
    - it has one or more counters of any kind (> 0),
    - it has an Equipment attached to it (regardless of controller), or
    - it has an Aura attached to it controlled by the creature's controller.
    """
    if not _is_battlefield_permanent(creature):
        return False
    types, _, _ = _card_type_parts(host_or_query, creature)
    if "creature" not in types:
        return False
    counters = getattr(creature, "counters", None) or {}
    if any(isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in counters.values()):
        return True

    creature_ids = {
        str(x)
        for x in (getattr(creature, "object_id", None), getattr(creature, "ref", None))
        if x
    }
    controller = str(getattr(creature, "controller", "") or "")
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}

    for other in cards.values():
        if other is creature or not _is_battlefield_permanent(other):
            continue
        attached_ids = _attached_target_ids(other)
        if not (attached_ids & creature_ids):
            continue
        _, other_subtypes, _ = _card_type_parts(host_or_query, other)
        if "equipment" in other_subtypes:
            return True
        if "aura" in other_subtypes and str(getattr(other, "controller", "") or "") == controller:
            return True
    return False


def controls_modified_creature(
    host_or_query: Any,
    controller: str,
    *,
    exclude_ref: str = "",
    exclude_object_id: str = "",
) -> bool:
    """Return True if ``controller`` controls any modified creature on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if getattr(card, "controller", None) != controller:
            continue
        if exclude_ref and getattr(card, "ref", None) == exclude_ref:
            continue
        if exclude_object_id and getattr(card, "object_id", None) == exclude_object_id:
            continue
        if is_creature_modified_on_battlefield(host_or_query, card):
            return True
    return False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GiantOpportunityIntent:
    controller: str
    source_ref: str
    sacrifice_food_refs: tuple[str, ...] = ()
    capability: str = GIANT_OPPORTUNITY_CAPABILITY


@dataclass(frozen=True)
class HeirOfTheAncientFangIntent:
    controller: str
    source_ref: str
    target_ref: str
    capability: str = HEIR_OF_THE_ANCIENT_FANG_CAPABILITY


P2_B6_09_INTENT_TYPES = (
    GiantOpportunityIntent,
    HeirOfTheAncientFangIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_giant_opportunity(
    sink: Any,
    intent: GiantOpportunityIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    requested = tuple(dict.fromkeys(intent.sacrifice_food_refs))

    sacrificed_refs: list[str] = []
    if len(requested) == 2:
        resolved_foods: list[Any] = []
        for ref in requested:
            card = _card_by_object_id_or_ref(sink, ref)
            if (
                card is not None
                and getattr(card, "controller", None) == actor
                and is_food_permanent(sink, card)
            ):
                resolved_foods.append(card)
        if len(resolved_foods) == 2:
            for food in resolved_foods:
                sacrificed_refs.append(str(getattr(food, "ref", food.object_id)))
                _move_card_to_graveyard(sink, food, actor)
            giant = _create_token(
                sink,
                controller=actor,
                name=GIANT_TOKEN_NAME,
                type_line=GIANT_TOKEN_TYPE_LINE,
                colors=GIANT_TOKEN_COLORS,
                power=GIANT_TOKEN_POWER,
                toughness=GIANT_TOKEN_TOUGHNESS,
            )
            details = {
                "source_ref": intent.source_ref,
                "controller": actor,
                "branch": "sacrificed_two_foods",
                "sacrificed_food_refs": sacrificed_refs,
                "created_token_refs": [str(giant.ref)],
                "giant_token_created": True,
                "food_tokens_created": 0,
            }
            _log_event(
                sink,
                actor,
                GIANT_OPPORTUNITY_EVENT,
                f"{GIANT_OPPORTUNITY_NAME}: sacrificed 2 Foods and created a 7/7 green Giant token",
                details,
            )
            return actor, details

    created_foods = [
        str(
            _create_token(
                sink,
                controller=actor,
                name=FOOD_TOKEN_NAME,
                type_line=FOOD_TOKEN_TYPE_LINE,
                oracle_text=FOOD_TOKEN_ORACLE_TEXT,
            ).ref
        )
        for _ in range(3)
    ]
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "branch": "created_three_foods",
        "sacrificed_food_refs": sacrificed_refs,
        "created_token_refs": created_foods,
        "giant_token_created": False,
        "food_tokens_created": 3,
    }
    _log_event(
        sink,
        actor,
        GIANT_OPPORTUNITY_EVENT,
        f"{GIANT_OPPORTUNITY_NAME}: created 3 Food tokens",
        details,
    )
    return actor, details


def _execute_heir_of_the_ancient_fang(
    sink: Any,
    intent: HeirOfTheAncientFangIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref or intent.source_ref)
    if target is None:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "entered_with_counter": False,
            "counters_added": 0,
            "reason": "target_not_found",
        }
        _log_event(
            sink,
            actor,
            HEIR_OF_THE_ANCIENT_FANG_EVENT,
            f"{HEIR_OF_THE_ANCIENT_FANG_NAME}: target not found",
            details,
        )
        return actor, details

    has_modified = controls_modified_creature(
        sink,
        actor,
        exclude_ref=str(getattr(target, "ref", "") or ""),
        exclude_object_id=str(getattr(target, "object_id", "") or ""),
    )
    counters_added = 0
    if has_modified:
        counters = getattr(target, "counters", None)
        if counters is None:
            counters = {}
            setattr(target, "counters", counters)
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1
        counters_added = 1

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(getattr(target, "ref", "") or ""),
        "entered_with_counter": has_modified,
        "counters_added": counters_added,
    }
    _log_event(
        sink,
        actor,
        HEIR_OF_THE_ANCIENT_FANG_EVENT,
        (
            f"{HEIR_OF_THE_ANCIENT_FANG_NAME}: entered with a +1/+1 counter"
            if has_modified
            else f"{HEIR_OF_THE_ANCIENT_FANG_NAME}: entered without a +1/+1 counter"
        ),
        details,
    )
    return actor, details


def execute_p2_b6_09_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, GiantOpportunityIntent):
        return _execute_giant_opportunity(sink, intent)
    if isinstance(intent, HeirOfTheAncientFangIntent):
        return _execute_heir_of_the_ancient_fang(sink, intent)
    raise TypeError(f"Unsupported p2_b6_09 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_09_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_09_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
