"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-213`` (``p2-b5-33``).

Cards covered:
1. Stunning Shot (``0c0bb9b0-e7e0-465e-826b-2e56032aed1b``)
   - ``Put two +1/+1 counters on up to one target creature you control. Tap up
     to one target creature an opponent controls and put a stun counter on it.``

2. Team Tactics (``98b99d7c-d006-471a-8583-0468743c1597``)
   - ``Teamwork 1``
   - ``Target creature gains double strike until end of turn. If this spell was
     cast using teamwork, that creature also gains trample until end of turn.``

Team Tactics reuses :class:`TeamworkDeclaration` from
``quorune.rules.casting.additional_tap_costs`` and :class:`FixedTapCostCandidate`
from ``quorune.rules.activation_costs`` (both lazy-imported inside functions)
for CR 702.194 teamwork announcement and payment validation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

STUNNING_SHOT_ORACLE_ID = "0c0bb9b0-e7e0-465e-826b-2e56032aed1b"
STUNNING_SHOT_NAME = "Stunning Shot"
STUNNING_SHOT_CAPABILITY = "spell.stunning_shot.plus_counters_and_tap_stun"
STUNNING_SHOT_TEMPLATE_ID = "p2-b5-33-stunning-shot-v1"
STUNNING_SHOT_OP = "p2_b5_33_stunning_shot"
STUNNING_SHOT_TAP_STUN_OP = "p2_b5_33_stunning_shot_tap_stun"
STUNNING_SHOT_HANDLER_ID = "choice.p2_b5_33.stunning_shot.v1"
STUNNING_SHOT_TAP_STUN_HANDLER_ID = "choice.p2_b5_33.stunning_shot_tap_stun.v1"
STUNNING_SHOT_COUNTERS_EVENT = "p2.b5_33.stunning_shot.counters_placed"
STUNNING_SHOT_TAP_STUN_EVENT = "p2.b5_33.stunning_shot.tapped_and_stunned"
STUNNING_SHOT_PLUS_ONE_COUNT = 2
STUNNING_SHOT_STUN_COUNT = 1

TEAM_TACTICS_ORACLE_ID = "98b99d7c-d006-471a-8583-0468743c1597"
TEAM_TACTICS_NAME = "Team Tactics"
TEAM_TACTICS_THRESHOLD = 1
TEAM_TACTICS_CAPABILITY = "spell.team_tactics.target_double_strike_teamwork_trample"
TEAM_TACTICS_KEYWORD_CAPABILITY = "keyword.teamwork.additional_tap_cost"
TEAM_TACTICS_KEYWORD_TEMPLATE_ID = "p2-b5-33-team-tactics-keyword-v1"
TEAM_TACTICS_TEMPLATE_ID = "p2-b5-33-team-tactics-v1"
TEAM_TACTICS_KEYWORD_OP = "p2_b5_33_team_tactics_keyword"
TEAM_TACTICS_OP = "p2_b5_33_team_tactics"
TEAM_TACTICS_KEYWORD_HANDLER_ID = "choice.p2_b5_33.team_tactics_keyword.v1"
TEAM_TACTICS_HANDLER_ID = "choice.p2_b5_33.team_tactics.v1"
TEAM_TACTICS_ANNOTATION = "p2_b5_33_team_tactics_keywords"
TEAM_TACTICS_STATS_KEY = "p2_b5_33_team_tactics_riders"
TEAM_TACTICS_EVENT = "p2.b5_33.team_tactics.resolved"

P2_B5_33_ORACLE_IDS: dict[str, str] = {
    STUNNING_SHOT_NAME: STUNNING_SHOT_ORACLE_ID,
    TEAM_TACTICS_NAME: TEAM_TACTICS_ORACLE_ID,
}

P2_B5_33_OPS: frozenset[str] = frozenset(
    {
        STUNNING_SHOT_OP,
        STUNNING_SHOT_TAP_STUN_OP,
        TEAM_TACTICS_KEYWORD_OP,
        TEAM_TACTICS_OP,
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


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def _effective_card_data(host_or_query: Any, card: Any) -> dict[str, Any]:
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
                "keywords": list(getattr(rec, "keywords", ()) or ()),
                "colors": list(getattr(rec, "colors", ()) or ()),
            }
    annotations = getattr(card, "annotations", None)
    ann_map = annotations if isinstance(annotations, Mapping) else {}
    return {
        "name": name,
        "type_line": str(ann_map.get("type_line") or getattr(card, "type_line", "") or ""),
        "power": ann_map.get("power") if "power" in ann_map else getattr(card, "printed_power", None),
        "toughness": ann_map.get("toughness") if "toughness" in ann_map else getattr(card, "printed_toughness", None),
        "keywords": list(ann_map.get("keywords") or getattr(card, "keywords", ()) or ()),
        "colors": list(ann_map.get("colors") or getattr(card, "colors", ()) or ()),
    }


def _card_has_type(host_or_query: Any, card: Any, card_type: str) -> bool:
    if card is None:
        return False
    data = _effective_card_data(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    if type_line:
        types, _subtypes, _supertypes = type_parts(type_line)
        if card_type.lower() in types:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get(f"is_{card_type.lower()}") is True:
        return True
    return False


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    return _card_has_type(host_or_query, card, "creature")


def _is_legal_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    return card is not None and _on_battlefield(card) and _card_is_creature(host_or_query, card)


def _numeric_power(host_or_query: Any, card: Any) -> int:
    stat_fn = getattr(host_or_query, "_numeric_stat", None)
    if callable(stat_fn):
        return int(stat_fn(card.object_id, "power"))
    data = _effective_card_data(host_or_query, card)
    raw = data.get("power")
    base = 0
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        base = int(raw)
    elif isinstance(raw, str):
        stripped = raw.strip()
        if stripped.lstrip("-").isdigit():
            base = int(stripped)
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


class _TeamworkReadHostAdapter:
    """Minimal read-view adapter so :meth:`TeamworkDeclaration.payment` works
    uniformly with both full engine hosts and lightweight test sinks."""

    def __init__(self, host_or_query: Any) -> None:
        self._inner = host_or_query
        self.state = _resolve_state(host_or_query)
        self.card_db = getattr(host_or_query, "card_db", None)

    def _effective_card_data(self, card: Any) -> dict[str, Any]:
        return _effective_card_data(self._inner, card)

    def _type_parts(self, type_line: str) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
        types, subtypes, supertypes = type_parts(type_line)
        return tuple(types), tuple(subtypes), tuple(supertypes)

    def _numeric_stat(self, object_id: str, stat: str) -> int:
        card = (getattr(self.state, "cards", None) or {}).get(object_id)
        if card is None:
            return 0
        if stat == "power":
            return _numeric_power(self._inner, card)
        return 0


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        player_state.stats = stats
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, list):
        annotations = []
        state.annotations = annotations
    return annotations


def _ensure_counters(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = dict(counters) if isinstance(counters, Mapping) else {}
        card.counters = counters
    return counters


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))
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
                phase=str(getattr(state, "phase", "") or ""),
                step=str(getattr(state, "step", "") or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_controlled_creatures(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _is_legal_battlefield_creature(host_or_query, card):
            continue
        if _card_controller(card) == seat:
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_opponent_creatures(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures controlled by an opponent of ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _is_legal_battlefield_creature(host_or_query, card):
            continue
        ctrl = _card_controller(card)
        if ctrl and ctrl != seat:
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_creatures_on_battlefield(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if _is_legal_battlefield_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_teamwork_tap_candidates(
    host_or_query: Any,
    seat: str,
    source_ref: str = "",
) -> tuple[str, ...]:
    """Return sorted refs of untapped creatures controlled by ``seat`` excluding source."""
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in player.zones.get("battlefield", ()):
        card = cards.get(oid)
        if card is None:
            continue
        if source_ref and str(getattr(card, "ref", "")) == source_ref:
            continue
        if bool(getattr(card, "tapped", False)):
            continue
        if _card_controller(card) != seat:
            continue
        if _card_is_creature(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def build_teamwork_declaration(
    host_or_query: Any,
    seat: str,
    threshold: int,
    selected_refs: Sequence[str] = (),
) -> Any:
    """Construct a :class:`TeamworkDeclaration` from chosen creature refs."""
    from ..rules.activation_costs import FixedTapCostCandidate
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    cleaned = tuple(str(r) for r in selected_refs if r)
    if not cleaned:
        return TeamworkDeclaration(threshold=threshold, declared=False, identities=())
    identities: list[FixedTapCostCandidate] = []
    for ref in cleaned:
        card = _card_by_object_id_or_ref(host_or_query, ref)
        if card is None:
            raise ValueError(f"Unknown teamwork creature: {ref}")
        identities.append(
            FixedTapCostCandidate(
                object_id=str(card.object_id),
                object_ref=str(card.ref),
                logical_object_id=str(getattr(card, "logical_object_id", None) or card.object_id),
            )
        )
    return TeamworkDeclaration(threshold=threshold, declared=True, identities=tuple(identities))


def validate_teamwork_payment(
    host_or_query: Any,
    seat: str,
    source: Any,
    declaration: Any,
) -> tuple[Any, ...]:
    """Validate teamwork payment through :meth:`TeamworkDeclaration.payment`."""
    if not declaration.declared:
        return ()
    adapter = (
        host_or_query
        if callable(getattr(host_or_query, "_effective_card_data", None))
        and callable(getattr(host_or_query, "_type_parts", None))
        and callable(getattr(host_or_query, "_numeric_stat", None))
        else _TeamworkReadHostAdapter(host_or_query)
    )
    return declaration.payment(adapter, seat, source)


def _extract_teamwork_context(
    item: Any,
    raw_effect: Mapping[str, Any],
    threshold: int,
) -> tuple[bool, tuple[str, ...], bool]:
    """Read (used_teamwork, teamwork_refs_or_ids, teamwork_already_paid) from stack item/effect."""
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    ctx = getattr(item, "context", None) if item is not None else None
    sources: list[Mapping[str, Any]] = [raw_effect]
    if isinstance(ctx, Mapping):
        sources.append(ctx)

    used_teamwork = False
    teamwork_refs: tuple[str, ...] = ()
    already_paid = False
    for src in sources:
        decl = src.get("teamwork_declaration")
        if isinstance(decl, TeamworkDeclaration):
            if decl.threshold != threshold:
                raise SemanticNodeError(
                    f"TeamworkDeclaration threshold mismatch: expected {threshold}, got {decl.threshold}"
                )
            used_teamwork = decl.declared
            teamwork_refs = tuple(row.object_id for row in decl.identities)
            already_paid = bool(src.get("teamwork_already_paid", False))
            return used_teamwork, teamwork_refs, already_paid
        if "used_teamwork" in src:
            used_teamwork = bool(src["used_teamwork"])
        if "teamwork_refs" in src and src["teamwork_refs"]:
            teamwork_refs = tuple(str(r) for r in src["teamwork_refs"] if r)
        if "teamwork_already_paid" in src:
            already_paid = bool(src["teamwork_already_paid"])
    return used_teamwork, teamwork_refs, already_paid


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class StunningShotCountersIntent:
    actor: str
    source_ref: str
    ally_target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class StunningShotTapStunIntent:
    actor: str
    source_ref: str
    opponent_target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TeamTacticsIntent:
    controller: str
    source_ref: str
    target_ref: str
    used_teamwork: bool
    teamwork_threshold: int
    teamwork_refs: tuple[str, ...]
    teamwork_already_paid: bool
    turn_sequence: int


P2_B5_33_INTENT_TYPES = (
    StunningShotCountersIntent,
    StunningShotTapStunIntent,
    TeamTacticsIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_33_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_33_OPS:
        return None
    if raw_effect.get("p2_b5_33_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_33_version for {op}")

    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = _card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op in (STUNNING_SHOT_OP, STUNNING_SHOT_TAP_STUN_OP):
        if isinstance(item_ctx, Mapping):
            for key in (
                "ally_target_ref",
                "ally_target_refs",
                "opponent_target_ref",
                "opponent_target_refs",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
    elif op in (TEAM_TACTICS_KEYWORD_OP, TEAM_TACTICS_OP):
        threshold = int(bound.get("threshold", TEAM_TACTICS_THRESHOLD))
        bound["threshold"] = threshold
        used_tw, tw_refs, already_paid = _extract_teamwork_context(item, raw_effect, threshold)
        bound["used_teamwork"] = used_tw
        bound["teamwork_refs"] = list(tw_refs)
        bound["teamwork_already_paid"] = already_paid
        if op == TEAM_TACTICS_OP and "target_ref" not in bound and isinstance(item_ctx, Mapping):
            if "target_ref" in item_ctx:
                bound["target_ref"] = item_ctx["target_ref"]
            elif "target_refs" in item_ctx and item_ctx["target_refs"]:
                raw_targets = item_ctx["target_refs"]
                if isinstance(raw_targets, (list, tuple)) and raw_targets:
                    bound["target_ref"] = str(raw_targets[0])

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _pay_teamwork_if_needed(
    sink: Any,
    *,
    actor: str,
    source_card: Any,
    threshold: int,
    used_teamwork: bool,
    teamwork_refs: tuple[str, ...],
    teamwork_already_paid: bool,
) -> list[str]:
    if not used_teamwork or teamwork_already_paid:
        return []
    declaration = build_teamwork_declaration(sink, actor, threshold, teamwork_refs)
    candidates = validate_teamwork_payment(sink, actor, source_card, declaration)
    tapped_refs: list[str] = []
    for cand in candidates:
        card = _card_by_object_id_or_ref(sink, cand.object_id)
        if card is not None and not bool(getattr(card, "tapped", False)):
            card.tapped = True
            tapped_refs.append(str(card.ref))
    return tapped_refs


def _execute_stunning_shot_counters(
    sink: Any,
    intent: StunningShotCountersIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    target_ref = intent.ally_target_ref
    placed = 0
    fizzled = False

    if target_ref:
        target = _card_by_object_id_or_ref(sink, target_ref)
        if _is_legal_battlefield_creature(sink, target) and _card_controller(target) == actor:
            counters = _ensure_counters(target)
            counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + STUNNING_SHOT_PLUS_ONE_COUNT
            placed = STUNNING_SHOT_PLUS_ONE_COUNT
        else:
            fizzled = True

    details = {
        "source_ref": intent.source_ref,
        "ally_target_ref": target_ref,
        "plus_one_counters_placed": placed,
        "fizzled": fizzled,
        "turn_sequence": intent.turn_sequence,
    }
    if target_ref and not fizzled:
        summary = f"{STUNNING_SHOT_NAME}: put {placed} +1/+1 counters on {target_ref}"
    elif fizzled:
        summary = f"{STUNNING_SHOT_NAME}: ally target {target_ref} is no longer legal"
    else:
        summary = f"{STUNNING_SHOT_NAME}: no creature you control targeted"
    _log_event(sink, actor, STUNNING_SHOT_COUNTERS_EVENT, summary, details)
    return actor, details


def _execute_stunning_shot_tap_stun(
    sink: Any,
    intent: StunningShotTapStunIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    target_ref = intent.opponent_target_ref
    tapped = False
    stun_placed = 0
    fizzled = False

    if target_ref:
        target = _card_by_object_id_or_ref(sink, target_ref)
        if (
            _is_legal_battlefield_creature(sink, target)
            and _card_controller(target)
            and _card_controller(target) != actor
        ):
            target.tapped = True
            tapped = True
            counters = _ensure_counters(target)
            counters["stun"] = int(counters.get("stun", 0) or 0) + STUNNING_SHOT_STUN_COUNT
            stun_placed = STUNNING_SHOT_STUN_COUNT
        else:
            fizzled = True

    details = {
        "source_ref": intent.source_ref,
        "opponent_target_ref": target_ref,
        "tapped": tapped,
        "stun_counters_placed": stun_placed,
        "fizzled": fizzled,
        "turn_sequence": intent.turn_sequence,
    }
    if target_ref and not fizzled:
        summary = f"{STUNNING_SHOT_NAME}: tapped {target_ref} and put {stun_placed} stun counter on it"
    elif fizzled:
        summary = f"{STUNNING_SHOT_NAME}: opponent target {target_ref} is no longer legal"
    else:
        summary = f"{STUNNING_SHOT_NAME}: no opponent creature targeted"
    _log_event(sink, actor, STUNNING_SHOT_TAP_STUN_EVENT, summary, details)
    return actor, details


def _execute_team_tactics(
    sink: Any,
    intent: TeamTacticsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    tapped_refs = _pay_teamwork_if_needed(
        sink,
        actor=actor,
        source_card=source_card,
        threshold=intent.teamwork_threshold,
        used_teamwork=intent.used_teamwork,
        teamwork_refs=intent.teamwork_refs,
        teamwork_already_paid=intent.teamwork_already_paid,
    )

    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "used_teamwork": intent.used_teamwork,
            "tapped_teamwork_refs": tapped_refs,
            "granted_keywords": [],
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            TEAM_TACTICS_EVENT,
            f"{TEAM_TACTICS_NAME}: fizzled (target {intent.target_ref} is not a legal creature)",
            details,
        )
        return actor, details

    granted_keywords = ["double strike"]
    if intent.used_teamwork:
        granted_keywords.append("trample")

    rider = {
        "kind": TEAM_TACTICS_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "power_delta": 0,
        "toughness_delta": 0,
        "granted_keywords": granted_keywords,
        "used_teamwork": intent.used_teamwork,
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, TEAM_TACTICS_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        **rider,
        "tapped_teamwork_refs": tapped_refs,
        "fizzled": False,
    }
    kw_label = " and ".join(granted_keywords)
    _log_event(
        sink,
        actor,
        TEAM_TACTICS_EVENT,
        f"{TEAM_TACTICS_NAME}: gave {target.ref} {kw_label} until end of turn",
        details,
    )
    return actor, details


def execute_p2_b5_33_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, StunningShotCountersIntent):
        return _execute_stunning_shot_counters(sink, intent)
    if isinstance(intent, StunningShotTapStunIntent):
        return _execute_stunning_shot_tap_stun(sink, intent)
    if isinstance(intent, TeamTacticsIntent):
        return _execute_team_tactics(sink, intent)
    raise TypeError(f"Unsupported p2_b5_33 intent type: {type(intent).__name__}")
