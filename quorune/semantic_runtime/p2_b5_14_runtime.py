"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-194`` (``p2-b5-14``).

Cards covered:
1. Heroic Teamwork (``8025313d-048d-4a43-bc01-22398939a7e7``)
   - ``Teamwork 3``
   - ``One or two target creatures each get +2/+1 until end of turn. If this
     spell was cast using teamwork, draw a card.``

2. Beast Mode (``a465f8a9-d5aa-4dfa-b674-7aa1798cb0bd``)
   - ``Teamwork 1``
   - ``Target creature gets +2/+2 and gains trample until end of turn. Also put
     a +1/+1 counter on that creature if this spell was cast using teamwork.``

Both cards reuse :class:`TeamworkDeclaration` from
``quorune.rules.casting.additional_tap_costs`` for CR 702.194 teamwork
announcement and payment validation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

HEROIC_TEAMWORK_ORACLE_ID = "8025313d-048d-4a43-bc01-22398939a7e7"
HEROIC_TEAMWORK_NAME = "Heroic Teamwork"
HEROIC_TEAMWORK_THRESHOLD = 3
HEROIC_TEAMWORK_KEYWORD_TEMPLATE_ID = "p2-b5-14-heroic-teamwork-keyword-v1"
HEROIC_TEAMWORK_TEMPLATE_ID = "p2-b5-14-heroic-teamwork-v1"
HEROIC_TEAMWORK_KEYWORD_OP = "p2_b5_14_heroic_teamwork_keyword"
HEROIC_TEAMWORK_OP = "p2_b5_14_heroic_teamwork"
HEROIC_TEAMWORK_KEYWORD_HANDLER_ID = "choice.p2_b5_14.heroic_teamwork_keyword.v1"
HEROIC_TEAMWORK_HANDLER_ID = "choice.p2_b5_14.heroic_teamwork.v1"
HEROIC_TEAMWORK_CAPABILITY = "spell.heroic_teamwork.pump_one_or_two_conditional_draw"
HEROIC_TEAMWORK_ANNOTATION = "p2_b5_14_heroic_teamwork_pump"
HEROIC_TEAMWORK_STATS_KEY = "p2_b5_14_heroic_teamwork_riders"
HEROIC_TEAMWORK_EVENT = "p2.b5_14.heroic_teamwork.resolved"

BEAST_MODE_ORACLE_ID = "a465f8a9-d5aa-4dfa-b674-7aa1798cb0bd"
BEAST_MODE_NAME = "Beast Mode"
BEAST_MODE_THRESHOLD = 1
BEAST_MODE_KEYWORD_TEMPLATE_ID = "p2-b5-14-beast-mode-keyword-v1"
BEAST_MODE_TEMPLATE_ID = "p2-b5-14-beast-mode-v1"
BEAST_MODE_KEYWORD_OP = "p2_b5_14_beast_mode_keyword"
BEAST_MODE_OP = "p2_b5_14_beast_mode"
BEAST_MODE_KEYWORD_HANDLER_ID = "choice.p2_b5_14.beast_mode_keyword.v1"
BEAST_MODE_HANDLER_ID = "choice.p2_b5_14.beast_mode.v1"
BEAST_MODE_CAPABILITY = "spell.beast_mode.pump_trample_conditional_counter"
BEAST_MODE_ANNOTATION = "p2_b5_14_beast_mode_pump"
BEAST_MODE_STATS_KEY = "p2_b5_14_beast_mode_riders"
BEAST_MODE_EVENT = "p2.b5_14.beast_mode.resolved"

TEAMWORK_KEYWORD_CAPABILITY = "keyword.teamwork.additional_tap_cost"

P2_B5_14_ORACLE_IDS: dict[str, str] = {
    HEROIC_TEAMWORK_NAME: HEROIC_TEAMWORK_ORACLE_ID,
    BEAST_MODE_NAME: BEAST_MODE_ORACLE_ID,
}

P2_B5_14_OPS: frozenset[str] = frozenset(
    {
        HEROIC_TEAMWORK_KEYWORD_OP,
        HEROIC_TEAMWORK_OP,
        BEAST_MODE_KEYWORD_OP,
        BEAST_MODE_OP,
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
    return {
        "name": name,
        "type_line": str(getattr(card, "type_line", "") or ""),
        "power": getattr(card, "printed_power", None),
        "toughness": getattr(card, "printed_toughness", None),
        "keywords": list(getattr(card, "keywords", ()) or ()),
        "colors": list(getattr(card, "colors", ()) or ()),
    }


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    data = _effective_card_data(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    types, _subtypes, _supertypes = type_parts(type_line)
    return "creature" in types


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


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def _draw_one_card(sink: Any, seat: str) -> str | None:
    state = _resolve_state(sink)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return None
    library = player.zones.get("library", [])
    if not library:
        return None
    oid = library.pop(0)
    card = getattr(state, "cards", {}).get(oid)
    if card is not None:
        card.zone = "hand"
        card.controller = seat
    player.zones.setdefault("hand", []).append(oid)
    return str(getattr(card, "ref", oid) if card is not None else oid)


# ---------------------------------------------------------------------------
# Public query & TeamworkDeclaration helpers
# ---------------------------------------------------------------------------

def legal_creatures_on_battlefield(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures currently on any battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is not None and _card_is_creature(host_or_query, card):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_teamwork_tap_candidates(host_or_query: Any, seat: str, source_ref: str = "") -> tuple[str, ...]:
    """Return sorted refs of untapped creatures controlled by ``seat`` excluding source."""
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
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
        if getattr(card, "controller", None) != seat:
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


def _extract_teamwork_context(item: Any, raw_effect: Mapping[str, Any], threshold: int) -> tuple[bool, tuple[str, ...], bool]:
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
class HeroicTeamworkIntent:
    source_ref: str
    controller: str
    target_refs: tuple[str, ...]
    teamwork_threshold: int = HEROIC_TEAMWORK_THRESHOLD
    used_teamwork: bool = False
    teamwork_refs: tuple[str, ...] = ()
    teamwork_already_paid: bool = False
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class BeastModeIntent:
    source_ref: str
    controller: str
    target_ref: str
    teamwork_threshold: int = BEAST_MODE_THRESHOLD
    used_teamwork: bool = False
    teamwork_refs: tuple[str, ...] = ()
    teamwork_already_paid: bool = False
    turn_sequence: int = 0


P2_B5_14_INTENT_TYPES = (
    HeroicTeamworkIntent,
    BeastModeIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_14_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_14_OPS:
        return None
    controller = str(getattr(item, "controller", "") or raw_effect.get("player") or "")
    source_oid = str(getattr(item, "source_object_id", "") or "")
    state = _resolve_state(host)
    source_card = (getattr(state, "cards", None) or {}).get(source_oid)
    source_ref = str(getattr(source_card, "ref", "") or raw_effect.get("source_ref") or source_oid)
    turn_seq = _current_turn_sequence(host)

    if op in (HEROIC_TEAMWORK_KEYWORD_OP, BEAST_MODE_KEYWORD_OP):
        threshold = HEROIC_TEAMWORK_THRESHOLD if op == HEROIC_TEAMWORK_KEYWORD_OP else BEAST_MODE_THRESHOLD
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "threshold": int(raw_effect.get("threshold", threshold)),
            "turn_sequence": turn_seq,
        }

    threshold = HEROIC_TEAMWORK_THRESHOLD if op == HEROIC_TEAMWORK_OP else BEAST_MODE_THRESHOLD
    used_teamwork, teamwork_refs, already_paid = _extract_teamwork_context(item, raw_effect, threshold)
    bound: dict[str, Any] = {
        **dict(raw_effect),
        "op": op,
        "source_ref": source_ref,
        "controller": controller,
        "threshold": threshold,
        "used_teamwork": used_teamwork,
        "teamwork_refs": list(teamwork_refs),
        "teamwork_already_paid": already_paid,
        "turn_sequence": turn_seq,
    }
    if op == HEROIC_TEAMWORK_OP:
        bound["legal_creature_refs"] = list(legal_creatures_on_battlefield(host))
        bound["legal_teamwork_refs"] = list(legal_teamwork_tap_candidates(host, controller, source_ref))
    elif op == BEAST_MODE_OP:
        bound["legal_creature_refs"] = list(legal_creatures_on_battlefield(host))
        bound["legal_teamwork_refs"] = list(legal_teamwork_tap_candidates(host, controller, source_ref))
    return bound


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _is_legal_battlefield_creature(sink: Any, card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    return _card_is_creature(sink, card)


def _execute_heroic_teamwork(sink: Any, intent: HeroicTeamworkIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)

    # Validate teamwork payment if not already paid at cast time.
    tapped_refs: list[str] = []
    if intent.used_teamwork and not intent.teamwork_already_paid and intent.teamwork_refs:
        decl = build_teamwork_declaration(sink, actor, intent.teamwork_threshold, intent.teamwork_refs)
        selected = validate_teamwork_payment(sink, actor, source_card, decl)
        for creature in selected:
            creature.tapped = True
            tapped_refs.append(str(creature.ref))

    # Re-validate target creatures on resolution (CR 608.2b).
    surviving: list[Any] = []
    seen_ids: set[str] = set()
    for ref in intent.target_refs:
        card = _card_by_object_id_or_ref(sink, ref)
        if card is None or str(card.object_id) in seen_ids:
            continue
        if _is_legal_battlefield_creature(sink, card):
            seen_ids.add(str(card.object_id))
            surviving.append(card)

    if not surviving:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_refs": list(intent.target_refs),
            "pumped_refs": [],
            "used_teamwork": intent.used_teamwork,
            "tapped_teamwork_refs": tapped_refs,
            "drawn_ref": None,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            HEROIC_TEAMWORK_EVENT,
            f"{HEROIC_TEAMWORK_NAME}: fizzled (no legal target creatures)",
            details,
        )
        return actor, details

    pstate = getattr(state, "players", {}).get(actor)
    pumped_refs: list[str] = []
    for target in surviving:
        rider = {
            "kind": HEROIC_TEAMWORK_ANNOTATION,
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_object_id": str(getattr(target, "object_id", "") or ""),
            "target_ref": str(target.ref),
            "power_delta": 2,
            "toughness_delta": 1,
            "granted_keywords": [],
            "expires": "end_of_turn",
            "turn_sequence": intent.turn_sequence,
        }
        if pstate is not None:
            _ensure_stats_list(pstate, HEROIC_TEAMWORK_STATS_KEY).append(rider)
        _ensure_annotations_list(state).append(dict(rider))
        pumped_refs.append(str(target.ref))

    drawn_ref: str | None = None
    if intent.used_teamwork:
        drawn_ref = _draw_one_card(sink, actor)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_refs": list(intent.target_refs),
        "pumped_refs": pumped_refs,
        "power_delta": 2,
        "toughness_delta": 1,
        "used_teamwork": intent.used_teamwork,
        "tapped_teamwork_refs": tapped_refs,
        "drawn_ref": drawn_ref,
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        HEROIC_TEAMWORK_EVENT,
        f"{HEROIC_TEAMWORK_NAME}: gave {', '.join(pumped_refs)} +2/+1 until end of turn"
        + (f" and drew {drawn_ref}" if drawn_ref else ""),
        details,
    )
    return actor, details


def _execute_beast_mode(sink: Any, intent: BeastModeIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)

    tapped_refs: list[str] = []
    if intent.used_teamwork and not intent.teamwork_already_paid and intent.teamwork_refs:
        decl = build_teamwork_declaration(sink, actor, intent.teamwork_threshold, intent.teamwork_refs)
        selected = validate_teamwork_payment(sink, actor, source_card, decl)
        for creature in selected:
            creature.tapped = True
            tapped_refs.append(str(creature.ref))

    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "used_teamwork": intent.used_teamwork,
            "tapped_teamwork_refs": tapped_refs,
            "counter_added": False,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            BEAST_MODE_EVENT,
            f"{BEAST_MODE_NAME}: fizzled (target {intent.target_ref} is not a legal creature)",
            details,
        )
        return actor, details

    rider = {
        "kind": BEAST_MODE_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "power_delta": 2,
        "toughness_delta": 2,
        "granted_keywords": ["trample"],
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, BEAST_MODE_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    counter_added = False
    if intent.used_teamwork:
        counters = getattr(target, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            target.counters = counters
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1
        counter_added = True

    details = {
        **rider,
        "used_teamwork": intent.used_teamwork,
        "tapped_teamwork_refs": tapped_refs,
        "counter_added": counter_added,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        BEAST_MODE_EVENT,
        f"{BEAST_MODE_NAME}: gave {target.ref} +2/+2 and trample until end of turn"
        + (" and put a +1/+1 counter on it" if counter_added else ""),
        details,
    )
    return actor, details


def execute_p2_b5_14_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, HeroicTeamworkIntent):
        return _execute_heroic_teamwork(sink, intent)
    if isinstance(intent, BeastModeIntent):
        return _execute_beast_mode(sink, intent)
    raise TypeError(f"Unsupported p2_b5_14 intent: {type(intent).__name__}")
