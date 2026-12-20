"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-200`` (``p2-b5-20``).

Cards covered:
1. Claim the Kingdom (``3cd15225-e9b6-4998-b545-76536c72e948``)
   - ``Landfall — Whenever a land you control enters, put a +1/+1 counter on
     target creature you control and a plan counter on this enchantment.``
   - ``When the fourth plan counter is put on this enchantment, sacrifice it.
     When you do, put an indestructible counter on target creature you
     control.``

2. Crossover Collaboration (``150cefd2-061d-43b2-8470-c17be0144021``)
   - ``Teamwork 2 (As an additional cost to cast this spell, you may tap any
     number of creatures you control with total power 2 or more.)``
   - ``Exile the top two cards of your library. Until the end of your next
     turn, you may play those cards. If this spell was cast using teamwork,
     create a Treasure token.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.activation_costs import FixedTapCostCandidate
from .context import SemanticNodeError

if TYPE_CHECKING:
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CLAIM_THE_KINGDOM_ORACLE_ID = "3cd15225-e9b6-4998-b545-76536c72e948"
CLAIM_THE_KINGDOM_NAME = "Claim the Kingdom"
CLAIM_THE_KINGDOM_LANDFALL_CAPABILITY = "trigger.landfall.claim_the_kingdom_counters"
CLAIM_THE_KINGDOM_FOURTH_PLAN_CAPABILITY = (
    "trigger.counter.claim_the_kingdom_fourth_plan_sacrifice_indestructible"
)
CLAIM_THE_KINGDOM_LANDFALL_TEMPLATE_ID = "p2-b5-20-claim-the-kingdom-landfall-v1"
CLAIM_THE_KINGDOM_FOURTH_PLAN_TEMPLATE_ID = "p2-b5-20-claim-the-kingdom-fourth-plan-v1"
CLAIM_THE_KINGDOM_LANDFALL_OP = "p2_b5_20_claim_the_kingdom_landfall"
CLAIM_THE_KINGDOM_FOURTH_PLAN_OP = "p2_b5_20_claim_the_kingdom_fourth_plan"
CLAIM_THE_KINGDOM_LANDFALL_HANDLER_ID = "choice.p2_b5_20.claim_the_kingdom_landfall.v1"
CLAIM_THE_KINGDOM_FOURTH_PLAN_HANDLER_ID = (
    "choice.p2_b5_20.claim_the_kingdom_fourth_plan.v1"
)
CLAIM_THE_KINGDOM_LANDFALL_EVENT = "p2.b5_20.claim_the_kingdom.landfall_resolved"
CLAIM_THE_KINGDOM_FOURTH_EVENT = "p2.b5_20.claim_the_kingdom.fourth_plan_resolved"
CLAIM_THE_KINGDOM_STATS_KEY = "p2_b5_20_claim_the_kingdom_riders"
PLAN_COUNTER_KEY = "plan"
PLUS_ONE_COUNTER_KEY = "+1/+1"
INDESTRUCTIBLE_COUNTER_KEY = "indestructible"
FOURTH_PLAN_THRESHOLD = 4

CROSSOVER_COLLABORATION_ORACLE_ID = "150cefd2-061d-43b2-8470-c17be0144021"
CROSSOVER_COLLABORATION_NAME = "Crossover Collaboration"
CROSSOVER_COLLABORATION_CAPABILITY = (
    "spell.crossover_collaboration.teamwork_impulse_two_treasure"
)
CROSSOVER_COLLABORATION_TEMPLATE_ID = "p2-b5-20-crossover-collaboration-v1"
CROSSOVER_COLLABORATION_OP = "p2_b5_20_crossover_collaboration"
CROSSOVER_COLLABORATION_HANDLER_ID = "choice.p2_b5_20.crossover_collaboration.v1"
CROSSOVER_COLLABORATION_EVENT = "p2.b5_20.crossover_collaboration.resolved"
CROSSOVER_COLLABORATION_STATS_KEY = "p2_b5_20_crossover_collaboration_exiles"
CROSSOVER_COLLABORATION_ANNOTATION = "p2_b5_20_crossover_collaboration_exile_rider"
CROSSOVER_TEAMWORK_THRESHOLD = 2
CROSSOVER_EXILE_COUNT = 2

P2_B5_20_ORACLE_IDS: dict[str, str] = {
    CLAIM_THE_KINGDOM_NAME: CLAIM_THE_KINGDOM_ORACLE_ID,
    CROSSOVER_COLLABORATION_NAME: CROSSOVER_COLLABORATION_ORACLE_ID,
}

P2_B5_20_OPS: frozenset[str] = frozenset(
    {
        CLAIM_THE_KINGDOM_LANDFALL_OP,
        CLAIM_THE_KINGDOM_FOURTH_PLAN_OP,
        CROSSOVER_COLLABORATION_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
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


def _active_seat(host_or_query: Any, fallback: str = "") -> str:
    state = _resolve_state(host_or_query)
    for attr in ("active_player", "active_seat"):
        val = getattr(state, attr, None)
        if val:
            return str(val)
    return fallback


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


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def _in_exile(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "exile"


def _resolve_card_db(host_or_query: Any) -> Any | None:
    for attr in ("card_db", "db"):
        db = getattr(host_or_query, attr, None)
        if db is not None:
            return db
    host = getattr(host_or_query, "host", None)
    if host is not None:
        for attr in ("card_db", "db"):
            db = getattr(host, attr, None)
            if db is not None:
                return db
    return None


def _lookup_card_record(host_or_query: Any, card: Any) -> Any | None:
    rec = getattr(card, "card_record", None) or getattr(card, "record", None)
    if rec is not None:
        return rec
    db = _resolve_card_db(host_or_query)
    if db is None:
        return None
    oracle_id = str(getattr(card, "oracle_id", "") or "")
    if oracle_id and hasattr(db, "by_oracle_id"):
        try:
            found = db.by_oracle_id(oracle_id)
            if found is not None:
                return found
        except Exception:
            pass
    name = str(getattr(card, "printed_name", "") or "")
    if name and hasattr(db, "lookup"):
        try:
            found = db.lookup(name)
            if found is not None:
                return found
        except Exception:
            pass
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
        copied = annotations.get("copied_characteristics")
        if isinstance(copied, Mapping):
            ctl = copied.get("type_line")
            if isinstance(ctl, str) and ctl:
                return ctl
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        return anns
    anns = []
    setattr(state, "annotations", anns)
    return anns


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    existing = stats.get(key)
    if isinstance(existing, list):
        return existing
    created: list[dict[str, Any]] = []
    stats[key] = created
    return created


def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        return counters
    new_counters: dict[str, int] = {}
    if isinstance(counters, Mapping):
        for k, v in counters.items():
            new_counters[str(k)] = int(v)
    setattr(card, "counters", new_counters)
    return new_counters


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(state),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or "main"),
                step=str(getattr(state, "step", "") or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _remove_from_zone_list(zone_list: list[Any], card: Any) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    zone_list[:] = [x for x in zone_list if x != oid and x != ref]


def _move_card_zone_fallback(
    state: Any,
    card: Any,
    destination: str,
    *,
    owner_seat: str | None = None,
    controller: str | None = None,
) -> bool:
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_owner = _card_owner(card)
    old_ctrl = _card_controller(card)
    for seat_key in (old_owner, old_ctrl):
        pstate = players.get(seat_key)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict) and old_zone in zones and isinstance(zones[old_zone], list):
            _remove_from_zone_list(zones[old_zone], card)

    dst_seat = owner_seat or old_owner
    if destination == "battlefield" and controller:
        dst_seat = controller
    dst_pstate = players.get(dst_seat) or players.get(old_owner)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            dst_list = zones.get(destination)
            if isinstance(dst_list, list):
                _remove_from_zone_list(dst_list, card)
                dst_list.append(oid)
    card.zone = destination
    if destination == "battlefield":
        card.controller = controller or old_owner
        card.tapped = False
    return True


def _move_card_to_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
) -> bool:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        if destination == "exile":
            owner.move_card(oid, "exile", exiling_controller=exiling_controller)
        elif destination == "battlefield":
            owner.move_card(oid, "battlefield", controller=controller or _card_owner(card))
        else:
            owner.move_card(oid, destination)
        return True
    except Exception:
        pass
    return _move_card_zone_fallback(
        state,
        card,
        destination,
        owner_seat=_card_owner(card),
        controller=controller,
    )


def _create_treasure_token(sink: Any, controller: str, source_ref: str) -> Any:
    """Create an untapped Treasure artifact token under ``controller``'s control."""
    from ..model import CardInstance

    state = _resolve_state(sink)
    cards = getattr(state, "cards", None)
    if not isinstance(cards, dict):
        cards = {}
        setattr(state, "cards", cards)

    seq = len(cards) + 1
    while str(f"tok_treasure_{seq}") in cards:
        seq += 1
    token_oid = f"tok_treasure_{seq}"
    token_ref = f"treasure:{seq}"
    token = CardInstance(
        object_id=token_oid,
        ref=token_ref,
        oracle_id="token-treasure-artifact",
        printed_name="Treasure",
        marked_damage=0,
        annotations={
            "is_token": True,
            "token_type": "Treasure",
            "type_line": "Artifact — Treasure",
            "oracle_text": "{T}, Sacrifice this artifact: Add one mana of any color.",
            "created_by_ref": source_ref,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    token.tapped = False
    cards[token_oid] = token

    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            bf = zones.get("battlefield")
            if isinstance(bf, list):
                bf.append(token_oid)
    return token


# ---------------------------------------------------------------------------
# Teamwork declaration helpers (reuses TeamworkDeclaration)
# ---------------------------------------------------------------------------

def build_teamwork_declaration(
    raw: Any,
    *,
    threshold: int = CROSSOVER_TEAMWORK_THRESHOLD,
) -> TeamworkDeclaration:
    """Normalize a raw Teamwork payload into a ``TeamworkDeclaration``."""
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    if isinstance(raw, TeamworkDeclaration):
        if raw.threshold != threshold:
            raise ValueError(
                f"Expected Teamwork threshold {threshold}, got {raw.threshold}"
            )
        return raw
    if isinstance(raw, Mapping):
        decl_threshold = int(raw.get("threshold", threshold))
        if decl_threshold != threshold:
            raise ValueError(
                f"Expected Teamwork threshold {threshold}, got {decl_threshold}"
            )
        declared = bool(raw.get("declared", False))
        raw_ids = raw.get("identities", ())
        identities: list[FixedTapCostCandidate] = []
        for entry in raw_ids:
            if isinstance(entry, FixedTapCostCandidate):
                identities.append(entry)
            elif isinstance(entry, Mapping):
                identities.append(
                    FixedTapCostCandidate(
                        object_id=str(entry["object_id"]),
                        object_ref=str(entry["object_ref"]),
                        logical_object_id=str(entry["logical_object_id"]),
                    )
                )
            else:
                raise ValueError(
                    f"Unsupported Teamwork identity entry: {type(entry).__name__}"
                )
        return TeamworkDeclaration(
            threshold=decl_threshold,
            declared=declared,
            identities=tuple(identities),
        )
    if isinstance(raw, bool):
        return TeamworkDeclaration(threshold=threshold, declared=raw, identities=())
    raise ValueError(f"Unsupported Teamwork declaration: {type(raw).__name__}")


def validate_and_pay_teamwork(
    host: Any,
    seat: str,
    source: Any,
    declaration: TeamworkDeclaration,
) -> tuple[Any, ...]:
    """Validate Teamwork 2 live power via ``TeamworkDeclaration.payment`` and tap."""
    selected = declaration.payment(host, seat, source)
    for card in selected:
        card.tapped = True
    return selected


# ---------------------------------------------------------------------------
# Public query & CR duration helpers
# ---------------------------------------------------------------------------

def legal_controlled_creatures(host_or_query: Any, actor: str) -> tuple[str, ...]:
    """Return refs of creatures currently on the battlefield controlled by ``actor``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != actor:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def is_crossover_collaboration_card_playable(
    host_or_query: Any,
    actor: str,
    card_oid_or_ref: str,
) -> bool:
    """CR 400.7-aware check: True iff card is still exiled with an active rider."""
    state = _resolve_state(host_or_query)
    card = _card_by_object_id_or_ref(state, card_oid_or_ref)
    if card is None or not _in_exile(card):
        return False
    oid = str(getattr(card, "object_id", "") or "")
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return False
    riders = stats.get(CROSSOVER_COLLABORATION_STATS_KEY)
    if not isinstance(riders, list):
        return False
    for entry in riders:
        if not isinstance(entry, Mapping):
            continue
        if not entry.get("active", False):
            continue
        if str(entry.get("controller") or "") != actor:
            continue
        if str(entry.get("object_id") or "") == oid:
            return True
    return False


def advance_crossover_collaboration_end_of_turn(
    host_or_query: Any,
    ending_seat: str,
) -> int:
    """Advance turn counters for active Crossover Collaboration exile riders.

    Per 'Until the end of your next turn':
    - If cast on your own turn: expires at the end of your *2nd* ending turn
      (the rest of the current turn + your next turn).
    - If cast on an opponent's turn: expires at the end of your *1st* ending
      turn (your next turn).

    Returns the number of riders expired during this end step.
    """
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    expired = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(CROSSOVER_COLLABORATION_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for entry in riders:
            if not isinstance(entry, dict):
                continue
            if not entry.get("active", False):
                continue
            if str(entry.get("controller") or "") != ending_seat:
                continue
            seen = int(entry.get("turns_of_controller_seen", 0) or 0) + 1
            entry["turns_of_controller_seen"] = seen
            max_turns = int(entry.get("max_turns_of_controller", 1) or 1)
            if seen >= max_turns:
                entry["active"] = False
                expired += 1
    return expired


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ClaimTheKingdomLandfallIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    target_ref: str | None
    fourth_plan_target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ClaimTheKingdomFourthPlanIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class CrossoverCollaborationIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    used_teamwork: bool
    teamwork_threshold: int
    tapped_refs: tuple[str, ...]
    turn_sequence: int


P2_B5_20_INTENT_TYPES = (
    ClaimTheKingdomLandfallIntent,
    ClaimTheKingdomFourthPlanIntent,
    CrossoverCollaborationIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_20_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_20_OPS:
        return None
    if raw_effect.get("p2_b5_20_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_20_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = controller

    source_oid = str(
        bound.get("_source_object_id")
        or getattr(item, "source_object_id", "")
        or getattr(item, "card_object_id", "")
        or ""
    )
    source_ref = str(bound.get("_source_ref") or "")
    if source_oid and not source_ref:
        card = _card_by_object_id_or_ref(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    if source_ref:
        bound["_source_ref"] = source_ref
    if source_oid:
        bound["_source_object_id"] = source_oid

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == CLAIM_THE_KINGDOM_LANDFALL_OP:
            for key in ("target_ref", "fourth_plan_target_ref"):
                if key not in bound and key in item_ctx and item_ctx[key] is not None:
                    bound[key] = item_ctx[key]
        elif op == CLAIM_THE_KINGDOM_FOURTH_PLAN_OP:
            if "target_ref" not in bound and item_ctx.get("target_ref") is not None:
                bound["target_ref"] = item_ctx["target_ref"]
        elif op == CROSSOVER_COLLABORATION_OP:
            for key in (
                "teamwork_declaration",
                "used_teamwork",
                "tapped_refs",
                "validate_teamwork_payment",
            ):
                if key not in bound and key in item_ctx and item_ctx[key] is not None:
                    bound[key] = item_ctx[key]

    targets = getattr(item, "targets", None)
    if targets and op in (
        CLAIM_THE_KINGDOM_LANDFALL_OP,
        CLAIM_THE_KINGDOM_FOURTH_PLAN_OP,
    ):
        first_target = targets[0]
        if "target_ref" not in bound and isinstance(first_target, str):
            bound["target_ref"] = first_target

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_claim_the_kingdom_landfall(
    sink: Any,
    intent: ClaimTheKingdomLandfallIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor

    target_ref = intent.target_ref
    if not target_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": None,
            "plus_one_added": False,
            "plan_counters_before": None,
            "plan_counters_after": None,
            "fourth_plan_triggered": False,
            "reason": "no_legal_creature_target",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            CLAIM_THE_KINGDOM_LANDFALL_EVENT,
            f"{CLAIM_THE_KINGDOM_NAME}: no legal creature target",
            details,
        )
        return actor, details

    target = _card_by_ref(state, target_ref)
    if (
        target is None
        or not _on_battlefield(target)
        or _card_controller(target) != actor
        or not _is_creature_card(sink, target)
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "plus_one_added": False,
            "plan_counters_before": None,
            "plan_counters_after": None,
            "fourth_plan_triggered": False,
            "reason": "illegal_or_missing_target",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            CLAIM_THE_KINGDOM_LANDFALL_EVENT,
            f"{CLAIM_THE_KINGDOM_NAME}: target {target_ref} illegal on resolution",
            details,
        )
        return actor, details

    target_counters = _ensure_counters_dict(target)
    target_counters[PLUS_ONE_COUNTER_KEY] = (
        int(target_counters.get(PLUS_ONE_COUNTER_KEY, 0) or 0) + 1
    )

    source = None
    if intent.source_object_id:
        source = _card_by_object_id_or_ref(state, intent.source_object_id)
    if source is None and intent.source_ref:
        source = _card_by_ref(state, intent.source_ref)

    plan_before: int | None = None
    plan_after: int | None = None
    fourth_triggered = False

    if source is not None and _on_battlefield(source):
        src_counters = _ensure_counters_dict(source)
        plan_before = int(src_counters.get(PLAN_COUNTER_KEY, 0) or 0)
        plan_after = plan_before + 1
        src_counters[PLAN_COUNTER_KEY] = plan_after
        if plan_before < FOURTH_PLAN_THRESHOLD <= plan_after:
            fourth_triggered = True

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target_ref": target_ref,
        "plus_one_added": True,
        "target_plus_one_counters": target_counters[PLUS_ONE_COUNTER_KEY],
        "plan_counters_before": plan_before,
        "plan_counters_after": plan_after,
        "fourth_plan_triggered": fourth_triggered,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        CLAIM_THE_KINGDOM_LANDFALL_EVENT,
        (
            f"{CLAIM_THE_KINGDOM_NAME}: +1/+1 on {target_ref}, "
            f"plan counters {plan_before} -> {plan_after}"
        ),
        details,
    )
    return actor, details


def _execute_claim_the_kingdom_fourth_plan(
    sink: Any,
    intent: ClaimTheKingdomFourthPlanIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor

    source = None
    if intent.source_object_id:
        source = _card_by_object_id_or_ref(state, intent.source_object_id)
    if source is None and intent.source_ref:
        source = _card_by_ref(state, intent.source_ref)

    sacrificed = False
    if source is not None and _on_battlefield(source) and _card_controller(source) == actor:
        sacrificed = _move_card_to_zone(sink, source, "graveyard")

    indestructible_added = False
    target_ref = intent.target_ref
    reason: str | None = None

    if not sacrificed:
        # CR 603.12: "When you do" only fires if the enchantment was actually sacrificed.
        reason = "not_sacrificed"
    elif not target_ref:
        reason = "no_legal_creature_target"
    else:
        target = _card_by_ref(state, target_ref)
        if (
            target is None
            or not _on_battlefield(target)
            or _card_controller(target) != actor
            or not _is_creature_card(sink, target)
        ):
            reason = "illegal_or_missing_target"
        else:
            counters = _ensure_counters_dict(target)
            counters[INDESTRUCTIBLE_COUNTER_KEY] = (
                int(counters.get(INDESTRUCTIBLE_COUNTER_KEY, 0) or 0) + 1
            )
            indestructible_added = True

    rider = {
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "actor": actor,
        "sacrificed": sacrificed,
        "target_ref": target_ref,
        "indestructible_added": indestructible_added,
        "turn_sequence": intent.turn_sequence,
    }
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, CLAIM_THE_KINGDOM_STATS_KEY).append(rider)

    details: dict[str, Any] = dict(rider)
    if reason is not None:
        details["reason"] = reason

    _log_event(
        sink,
        actor,
        CLAIM_THE_KINGDOM_FOURTH_EVENT,
        (
            f"{CLAIM_THE_KINGDOM_NAME}: sacrificed={sacrificed}, "
            f"indestructible_added={indestructible_added} on {target_ref}"
        ),
        details,
    )
    return actor, details


def _execute_crossover_collaboration(
    sink: Any,
    intent: CrossoverCollaborationIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)

    exiled_refs: list[str] = []
    exiled_oids: list[str] = []
    active = _active_seat(state, fallback=actor)
    cast_on_own_turn = active == actor
    max_turns = 2 if cast_on_own_turn else 1

    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        lib = zones.get("library") if isinstance(zones, dict) else None
        if isinstance(lib, list):
            for _ in range(CROSSOVER_EXILE_COUNT):
                if not lib:
                    break
                top_id = str(lib[0])
                card = _card_by_object_id_or_ref(state, top_id)
                if card is None:
                    lib.pop(0)
                    continue
                _move_card_to_zone(sink, card, "exile", exiling_controller=actor)
                new_oid = str(getattr(card, "object_id", "") or "")
                card_ref = str(getattr(card, "ref", "") or "")
                exiled_oids.append(new_oid)
                exiled_refs.append(card_ref)
                rider = {
                    "kind": CROSSOVER_COLLABORATION_ANNOTATION,
                    "active": True,
                    "source_ref": intent.source_ref,
                    "source_object_id": intent.source_object_id,
                    "controller": actor,
                    "object_id": new_oid,
                    "card_ref": card_ref,
                    "exiled_turn_sequence": intent.turn_sequence,
                    "cast_on_own_turn": cast_on_own_turn,
                    "turns_of_controller_seen": 0,
                    "max_turns_of_controller": max_turns,
                }
                _ensure_stats_list(pstate, CROSSOVER_COLLABORATION_STATS_KEY).append(
                    rider
                )
                _ensure_annotations_list(state).append(dict(rider))

    treasure_token_ref: str | None = None
    treasure_created = False
    if intent.used_teamwork:
        tok = _create_treasure_token(sink, actor, intent.source_ref)
        treasure_token_ref = str(getattr(tok, "ref", "") or "")
        treasure_created = True

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "exiled_refs": exiled_refs,
        "exiled_object_ids": exiled_oids,
        "exiled_count": len(exiled_oids),
        "used_teamwork": intent.used_teamwork,
        "teamwork_threshold": intent.teamwork_threshold,
        "tapped_refs": list(intent.tapped_refs),
        "treasure_token_created": treasure_created,
        "treasure_token_ref": treasure_token_ref,
        "cast_on_own_turn": cast_on_own_turn,
        "expires_after_controller_turns": max_turns,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        CROSSOVER_COLLABORATION_EVENT,
        (
            f"{CROSSOVER_COLLABORATION_NAME}: exiled {len(exiled_oids)} card(s), "
            f"used_teamwork={intent.used_teamwork}, treasure={treasure_created}"
        ),
        details,
    )
    return actor, details


def execute_p2_b5_20_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ClaimTheKingdomLandfallIntent):
        return _execute_claim_the_kingdom_landfall(sink, intent)
    if isinstance(intent, ClaimTheKingdomFourthPlanIntent):
        return _execute_claim_the_kingdom_fourth_plan(sink, intent)
    if isinstance(intent, CrossoverCollaborationIntent):
        return _execute_crossover_collaboration(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_20 intent: {type(intent).__name__}")
