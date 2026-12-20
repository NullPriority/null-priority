"""Escalate two-mode stat-modifier spell runtime for Borrowed Grace and Borrowed Malevolence.

Covers CR 702.120 (Escalate), CR 700.2 (modal spells), CR 601.2b/601.2f (mode selection
and total cost calculation), CR 608.2b (partial/total target revalidation),
CR 611.2a/611.2c (resolving-spell continuous effect lock-in), CR 613.4c (P/T mods),
CR 514.2 (cleanup expiration), and CR 202.3 (mana value ignores additional costs).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..entity_models import Event
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.p2_common import non_empty_str

# ---------------------------------------------------------------------------
# Card, capability, op, handler, event, and annotation constants
# ---------------------------------------------------------------------------

BORROWED_GRACE_NAME = "Borrowed Grace"
BORROWED_GRACE_ORACLE_ID = "e858d26f-db45-4c56-b40a-bbaeedbf5549"
BORROWED_GRACE_TEMPLATE_ID = "escalate-borrowed-grace-v1"
BORROWED_GRACE_CAPABILITY = "spell.escalate.borrowed_grace_team_pump"
BORROWED_GRACE_OP = "escalate_borrowed_grace"
BORROWED_GRACE_HANDLER_ID = "choice.escalate.borrowed-grace.v1"
BORROWED_GRACE_STATS_KEY = "escalate_stat_modifiers_borrowed_grace"
BORROWED_GRACE_EVENT = "escalate.borrowed_grace.resolved"

BORROWED_MALEVOLENCE_NAME = "Borrowed Malevolence"
BORROWED_MALEVOLENCE_ORACLE_ID = "ee6e0279-9606-4877-a3a0-5d9dd557ff15"
BORROWED_MALEVOLENCE_TEMPLATE_ID = "escalate-borrowed-malevolence-v1"
BORROWED_MALEVOLENCE_CAPABILITY = "spell.escalate.borrowed_malevolence_target_mod"
BORROWED_MALEVOLENCE_OP = "escalate_borrowed_malevolence"
BORROWED_MALEVOLENCE_HANDLER_ID = "choice.escalate.borrowed-malevolence.v1"
BORROWED_MALEVOLENCE_STATS_KEY = "escalate_stat_modifiers_borrowed_malevolence"
BORROWED_MALEVOLENCE_EVENT = "escalate.borrowed_malevolence.resolved"
BORROWED_MALEVOLENCE_FIZZLE_EVENT = "escalate.borrowed_malevolence.fizzled"

MODE_1 = "mode_1"
MODE_2 = "mode_2"
TWO_MODE_IDS: tuple[str, ...] = (MODE_1, MODE_2)
TWO_MODE_SELECTION_VALUES: tuple[str, ...] = (
    MODE_1,
    MODE_2,
    f"{MODE_1},{MODE_2}",
)

TEMPORARY_PT_MODIFIERS_KEY = "temporary_pt_modifiers"
MANA_KEYS: tuple[str, ...] = ("W", "U", "B", "R", "G", "C", "generic")

ESCALATE_RULE_REFS: tuple[str, ...] = (
    "202.3",
    "514.2",
    "601.2b",
    "601.2f",
    "608.2b",
    "611.2a",
    "613.4c",
    "700.2a",
    "700.2b",
    "700.2c",
    "702.120a",
)


# ---------------------------------------------------------------------------
# Mana vector & Escalate two-mode spec
# ---------------------------------------------------------------------------


def mana_vector(
    *,
    W: int = 0,
    U: int = 0,
    B: int = 0,
    R: int = 0,
    G: int = 0,
    C: int = 0,
    generic: int = 0,
) -> FrozenMap:
    vec = {"W": W, "U": U, "B": B, "R": R, "G": G, "C": C, "generic": generic}
    for key, val in vec.items():
        if type(val) is not int or val < 0:
            raise ValueError(f"Mana component {key!r} must be a non-negative int, got {val!r}")
    return FrozenMap(vec)


def _normalize_mana_mapping(raw: Mapping[str, Any] | None) -> dict[str, int]:
    result = {k: 0 for k in MANA_KEYS}
    if raw is None:
        return result
    if not isinstance(raw, Mapping):
        raise ValueError("Mana cost/reduction must be a mapping")
    for key, val in raw.items():
        if key not in result:
            raise ValueError(f"Unknown mana symbol key {key!r}")
        if type(val) is not int or val < 0:
            raise ValueError(f"Mana component {key!r} must be a non-negative int, got {val!r}")
        result[key] = val
    return result


@dataclass(frozen=True, slots=True)
class EscalateTwoModeSpec:
    """Printed metadata for a two-mode Escalate instant/sorcery."""

    card_name: str
    oracle_id: str
    base_cost: FrozenMap
    escalate_cost: FrozenMap
    mana_value: int
    mode_ids: tuple[str, ...] = TWO_MODE_IDS
    mode_deltas: FrozenMap = FrozenMap()
    targeted_modes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        non_empty_str(self.card_name, field="card_name")
        non_empty_str(self.oracle_id, field="oracle_id")
        if type(self.mana_value) is not int or self.mana_value < 0:
            raise ValueError("mana_value must be a non-negative int")
        if tuple(self.mode_ids) != TWO_MODE_IDS:
            raise ValueError(f"Escalate two-mode spec requires {TWO_MODE_IDS!r}")
        if not any(int(v) > 0 for v in self.escalate_cost.values()):
            raise ValueError("escalate_cost must be nonzero")


BORROWED_GRACE_SPEC = EscalateTwoModeSpec(
    card_name=BORROWED_GRACE_NAME,
    oracle_id=BORROWED_GRACE_ORACLE_ID,
    base_cost=mana_vector(generic=2, W=1),
    escalate_cost=mana_vector(generic=1, W=1),
    mana_value=3,
    mode_ids=TWO_MODE_IDS,
    mode_deltas=FrozenMap({MODE_1: (2, 0), MODE_2: (0, 2)}),
    targeted_modes=(),
)

BORROWED_MALEVOLENCE_SPEC = EscalateTwoModeSpec(
    card_name=BORROWED_MALEVOLENCE_NAME,
    oracle_id=BORROWED_MALEVOLENCE_ORACLE_ID,
    base_cost=mana_vector(B=1),
    escalate_cost=mana_vector(generic=2),
    mana_value=1,
    mode_ids=TWO_MODE_IDS,
    mode_deltas=FrozenMap({MODE_1: (1, 1), MODE_2: (-1, -1)}),
    targeted_modes=TWO_MODE_IDS,
)

SPECS_BY_NAME: dict[str, EscalateTwoModeSpec] = {
    BORROWED_GRACE_NAME: BORROWED_GRACE_SPEC,
    BORROWED_MALEVOLENCE_NAME: BORROWED_MALEVOLENCE_SPEC,
}


def canonical_escalate_modes(raw: Any) -> tuple[str, ...]:
    """Validate and canonicalize a two-mode Escalate selection.

    Enforces WotC rulings:
    - Choose one or both modes (non-empty).
    - You cannot choose any one mode multiple times (no duplicates).
    - All modes are chosen at once in printed order.
    """
    if isinstance(raw, str):
        parts = [part.strip() for part in raw.split(",") if part.strip()]
    elif isinstance(raw, (list, tuple)):
        if any(not isinstance(item, str) for item in raw):
            raise ValueError("Escalate modes must be strings")
        parts = [item.strip() for item in raw]
    else:
        raise ValueError(f"Expected Escalate mode selection sequence or CSV string, got {type(raw).__name__}")

    if not parts:
        raise ValueError("Escalate requires at least one chosen mode")

    seen: set[str] = set()
    for mode in parts:
        if mode not in TWO_MODE_IDS:
            raise ValueError(f"Unknown Escalate mode {mode!r}; expected one of {TWO_MODE_IDS!r}")
        if mode in seen:
            raise ValueError(f"Escalate mode {mode!r} cannot be chosen multiple times")
        seen.add(mode)

    return tuple(mode for mode in TWO_MODE_IDS if mode in seen)


def compute_escalate_total_cost(
    spec: EscalateTwoModeSpec,
    selected_modes: Iterable[str] | str,
    *,
    cost_reduction: Mapping[str, int] | None = None,
    without_paying_mana_cost: bool = False,
) -> dict[str, int]:
    """Compute the total mana cost to cast an Escalate spell (CR 601.2f, 702.120a).

    - When ``without_paying_mana_cost=True``, base mana cost becomes 0, but
      escalate costs for modes beyond the first are STILL added.
    - ``cost_reduction`` reduces the **total** cost (including escalate costs),
      clamping each mana component at 0.
    """
    modes = canonical_escalate_modes(selected_modes)
    extra = len(modes) - 1
    base = {k: 0 for k in MANA_KEYS} if without_paying_mana_cost else _normalize_mana_mapping(spec.base_cost)
    esc = _normalize_mana_mapping(spec.escalate_cost)
    red = _normalize_mana_mapping(cost_reduction)

    total: dict[str, int] = {}
    for key in MANA_KEYS:
        total[key] = max(0, base[key] + esc[key] * extra - red[key])
    return total


def spell_mana_value(spec: EscalateTwoModeSpec) -> int:
    """Return a spell's mana value (CR 202.3: additional/escalate costs never affect it)."""
    return spec.mana_value


# ---------------------------------------------------------------------------
# Battlefield / target / logging helpers
# ---------------------------------------------------------------------------


def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _resolve_card_db(host_or_query: Any) -> Any | None:
    return getattr(host_or_query, "card_db", None)


def _card_record(host_or_query: Any, card: Any) -> Any | None:
    db = _resolve_card_db(host_or_query)
    if db is None:
        return None
    oid = getattr(card, "oracle_id", None)
    if not oid:
        return None
    by_oid = getattr(db, "by_oracle_id", None)
    if callable(by_oid):
        return by_oid(oid)
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        for key in ("type_line", "effective_type_line"):
            val = annotations.get(key)
            if isinstance(val, str) and val.strip():
                return val
    direct = getattr(card, "type_line", None)
    if isinstance(direct, str) and direct.strip():
        return direct
    rec = _card_record(host_or_query, card)
    rec_tl = getattr(rec, "type_line", None) if rec is not None else None
    if isinstance(rec_tl, str) and rec_tl.strip():
        return rec_tl
    return ""


def is_creature_permanent(host_or_query: Any, card: Any) -> bool:
    """Return True when ``card`` is a non-phased-out creature on the battlefield."""
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "phased_out", False):
        return False
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def _keywords_lower(host_or_query: Any, card: Any) -> set[str]:
    found: set[str] = set()
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        raw_kw = annotations.get("keywords")
        if isinstance(raw_kw, (list, tuple, set, frozenset)):
            found.update(str(k).strip().casefold() for k in raw_kw if str(k).strip())
        granted = annotations.get("granted_keywords")
        if isinstance(granted, (list, tuple, set, frozenset)):
            found.update(str(k).strip().casefold() for k in granted if str(k).strip())
    rec = _card_record(host_or_query, card)
    if rec is not None:
        rec_kw = getattr(rec, "keywords", None)
        if isinstance(rec_kw, (list, tuple, set, frozenset)):
            found.update(str(k).strip().casefold() for k in rec_kw if str(k).strip())
    return found


def is_legal_creature_target(host_or_query: Any, card: Any, actor: str) -> bool:
    """Return True when ``card`` can legally be targeted by ``actor``."""
    if not is_creature_permanent(host_or_query, card):
        return False
    kws = _keywords_lower(host_or_query, card)
    if "shroud" in kws:
        return False
    controller = str(getattr(card, "controller", None) or getattr(card, "owner", "") or "")
    if "hexproof" in kws and controller != actor:
        return False
    return True


def find_card_by_ref(host_or_query: Any, ref: str | None) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if getattr(card, "ref", None) == ref or getattr(card, "object_id", None) == ref:
            return card
    return None


def legal_creature_target_refs(host_or_query: Any, actor: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if is_legal_creature_target(host_or_query, card, actor)
    ]
    return tuple(sorted(refs))


def _ensure_stats_list(state: Any, seat: str, key: str) -> list[dict[str, Any]]:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return []
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        return []
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _append_pt_modifier(
    card: Any,
    *,
    source_name: str,
    source_ref: str,
    mode: str,
    power_delta: int,
    toughness_delta: int,
    turn_sequence: int,
    controller: str,
) -> dict[str, Any]:
    annotations = getattr(card, "annotations", None)
    if not isinstance(annotations, dict):
        annotations = {}
        card.annotations = annotations
    mods = annotations.get(TEMPORARY_PT_MODIFIERS_KEY)
    if not isinstance(mods, list):
        mods = []
        annotations[TEMPORARY_PT_MODIFIERS_KEY] = mods
    entry = {
        "source_name": source_name,
        "source_ref": source_ref,
        "mode": mode,
        "power_delta": int(power_delta),
        "toughness_delta": int(toughness_delta),
        "duration": "until_end_of_turn",
        "turn_sequence": int(turn_sequence),
        "controller": controller,
    }
    mods.append(entry)
    return entry


def temporary_pt_delta(card: Any, *, turn_sequence: int | None = None) -> tuple[int, int]:
    """Sum active temporary P/T modifiers on ``card``."""
    annotations = getattr(card, "annotations", None)
    if not isinstance(annotations, Mapping):
        return (0, 0)
    mods = annotations.get(TEMPORARY_PT_MODIFIERS_KEY)
    if not isinstance(mods, list):
        return (0, 0)
    p_total = 0
    t_total = 0
    for entry in mods:
        if not isinstance(entry, Mapping):
            continue
        if turn_sequence is not None and entry.get("turn_sequence") != turn_sequence:
            continue
        p_total += int(entry.get("power_delta", 0))
        t_total += int(entry.get("toughness_delta", 0))
    return (p_total, t_total)


def cleanup_escalate_stat_modifiers(state: Any, *, turn_sequence: int | None = None) -> int:
    """Remove ``until_end_of_turn`` Escalate stat modifiers during cleanup (CR 514.2)."""
    removed = 0
    for card in (getattr(state, "cards", None) or {}).values():
        annotations = getattr(card, "annotations", None)
        if not isinstance(annotations, dict):
            continue
        mods = annotations.get(TEMPORARY_PT_MODIFIERS_KEY)
        if not isinstance(mods, list) or not mods:
            continue
        kept: list[Any] = []
        for entry in mods:
            if (
                isinstance(entry, Mapping)
                and entry.get("duration") == "until_end_of_turn"
                and (turn_sequence is None or entry.get("turn_sequence") == turn_sequence)
                and entry.get("source_name") in SPECS_BY_NAME
            ):
                removed += 1
            else:
                kept.append(entry)
        annotations[TEMPORARY_PT_MODIFIERS_KEY] = kept
    return removed


def _emit_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=int(getattr(state, "turn_sequence", 0) or 0),
                active_player=str(getattr(state, "active_player", actor) or actor),
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


# ---------------------------------------------------------------------------
# Intents & execution
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BorrowedGraceResolveIntent:
    controller: str
    source_ref: str
    selected_modes: tuple[str, ...]
    turn_sequence: int = 1
    without_paying_mana_cost: bool = False
    cost_reduction: FrozenMap = FrozenMap()

    def __post_init__(self) -> None:
        non_empty_str(self.controller, field="controller")
        non_empty_str(self.source_ref, field="source_ref")
        object.__setattr__(self, "selected_modes", canonical_escalate_modes(self.selected_modes))
        if type(self.turn_sequence) is not int or self.turn_sequence < 0:
            raise ValueError("turn_sequence must be a non-negative int")


@dataclass(frozen=True, slots=True)
class BorrowedMalevolenceResolveIntent:
    controller: str
    source_ref: str
    selected_modes: tuple[str, ...]
    mode_targets: FrozenMap
    turn_sequence: int = 1
    without_paying_mana_cost: bool = False
    cost_reduction: FrozenMap = FrozenMap()

    def __post_init__(self) -> None:
        non_empty_str(self.controller, field="controller")
        non_empty_str(self.source_ref, field="source_ref")
        modes = canonical_escalate_modes(self.selected_modes)
        object.__setattr__(self, "selected_modes", modes)
        if not isinstance(self.mode_targets, Mapping):
            raise ValueError("mode_targets must be a mapping")
        normalized_targets: dict[str, str] = {}
        for mode in modes:
            ref = self.mode_targets.get(mode)
            if not isinstance(ref, str) or not ref.strip():
                raise ValueError(f"Missing target ref for chosen mode {mode!r}")
            normalized_targets[mode] = ref.strip()
        extra_keys = set(self.mode_targets.keys()) - set(modes)
        if extra_keys:
            raise ValueError(f"Unexpected target keys for unchosen modes: {sorted(extra_keys)!r}")
        object.__setattr__(self, "mode_targets", FrozenMap(normalized_targets))
        if type(self.turn_sequence) is not int or self.turn_sequence < 0:
            raise ValueError("turn_sequence must be a non-negative int")


ESCALATE_STAT_MODIFIER_INTENT_TYPES = (
    BorrowedGraceResolveIntent,
    BorrowedMalevolenceResolveIntent,
)


def execute_borrowed_grace_intent(sink: Any, intent: BorrowedGraceResolveIntent) -> dict[str, Any]:
    """Resolve Borrowed Grace (CR 611.2c locks affected creatures on resolution)."""
    state = _resolve_state(sink)
    turn_seq = int(getattr(state, "turn_sequence", intent.turn_sequence) or intent.turn_sequence)
    total_cost = compute_escalate_total_cost(
        BORROWED_GRACE_SPEC,
        intent.selected_modes,
        cost_reduction=thaw_value(intent.cost_reduction) if intent.cost_reduction else None,
        without_paying_mana_cost=intent.without_paying_mana_cost,
    )

    affected_refs: list[str] = []
    cards = getattr(state, "cards", None) or {}
    for card in sorted(cards.values(), key=lambda c: str(getattr(c, "object_id", ""))):
        if not is_creature_permanent(sink, card):
            continue
        card_ctrl = str(getattr(card, "controller", None) or getattr(card, "owner", "") or "")
        if card_ctrl != intent.controller:
            continue
        affected_refs.append(str(card.ref))
        for mode in intent.selected_modes:
            p_delta, t_delta = BORROWED_GRACE_SPEC.mode_deltas[mode]
            _append_pt_modifier(
                card,
                source_name=BORROWED_GRACE_NAME,
                source_ref=intent.source_ref,
                mode=mode,
                power_delta=p_delta,
                toughness_delta=t_delta,
                turn_sequence=turn_seq,
                controller=intent.controller,
            )

    record = {
        "card_name": BORROWED_GRACE_NAME,
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "selected_modes": list(intent.selected_modes),
        "affected_refs": affected_refs,
        "total_cost": total_cost,
        "mana_value": BORROWED_GRACE_SPEC.mana_value,
        "turn_sequence": turn_seq,
    }
    _ensure_stats_list(state, intent.controller, BORROWED_GRACE_STATS_KEY).append(record)
    _emit_event(
        sink,
        intent.controller,
        BORROWED_GRACE_EVENT,
        f"{BORROWED_GRACE_NAME} resolved ({', '.join(intent.selected_modes)}) affecting {len(affected_refs)} creature(s).",
        record,
    )
    return record


def execute_borrowed_malevolence_intent(
    sink: Any,
    intent: BorrowedMalevolenceResolveIntent,
) -> dict[str, Any]:
    """Resolve Borrowed Malevolence with independent per-mode target revalidation.

    - Same creature may be targeted by both modes (+1/+1 and -1/-1, net +0/+0).
    - If one target becomes illegal, the other mode still resolves.
    - If all targets become illegal, the spell fizzles and applies zero modifiers.
    """
    state = _resolve_state(sink)
    turn_seq = int(getattr(state, "turn_sequence", intent.turn_sequence) or intent.turn_sequence)
    total_cost = compute_escalate_total_cost(
        BORROWED_MALEVOLENCE_SPEC,
        intent.selected_modes,
        cost_reduction=thaw_value(intent.cost_reduction) if intent.cost_reduction else None,
        without_paying_mana_cost=intent.without_paying_mana_cost,
    )

    legal_modes: list[tuple[str, Any]] = []
    skipped_modes: list[str] = []
    for mode in intent.selected_modes:
        target_ref = intent.mode_targets[mode]
        card = find_card_by_ref(sink, target_ref)
        if is_legal_creature_target(sink, card, intent.controller):
            legal_modes.append((mode, card))
        else:
            skipped_modes.append(mode)

    if not legal_modes:
        record = {
            "card_name": BORROWED_MALEVOLENCE_NAME,
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "selected_modes": list(intent.selected_modes),
            "mode_targets": dict(thaw_value(intent.mode_targets)),
            "skipped_modes": skipped_modes,
            "applied_modes": [],
            "affected_refs": [],
            "fizzled": True,
            "total_cost": total_cost,
            "mana_value": BORROWED_MALEVOLENCE_SPEC.mana_value,
            "turn_sequence": turn_seq,
        }
        _ensure_stats_list(state, intent.controller, BORROWED_MALEVOLENCE_STATS_KEY).append(record)
        _emit_event(
            sink,
            intent.controller,
            BORROWED_MALEVOLENCE_FIZZLE_EVENT,
            f"{BORROWED_MALEVOLENCE_NAME} fizzled because all targets were illegal.",
            record,
        )
        return record

    applied_modes: list[str] = []
    affected_refs: list[str] = []
    for mode, card in legal_modes:
        p_delta, t_delta = BORROWED_MALEVOLENCE_SPEC.mode_deltas[mode]
        _append_pt_modifier(
            card,
            source_name=BORROWED_MALEVOLENCE_NAME,
            source_ref=intent.source_ref,
            mode=mode,
            power_delta=p_delta,
            toughness_delta=t_delta,
            turn_sequence=turn_seq,
            controller=intent.controller,
        )
        applied_modes.append(mode)
        affected_refs.append(str(card.ref))

    record = {
        "card_name": BORROWED_MALEVOLENCE_NAME,
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "selected_modes": list(intent.selected_modes),
        "mode_targets": dict(thaw_value(intent.mode_targets)),
        "skipped_modes": skipped_modes,
        "applied_modes": applied_modes,
        "affected_refs": affected_refs,
        "fizzled": False,
        "total_cost": total_cost,
        "mana_value": BORROWED_MALEVOLENCE_SPEC.mana_value,
        "turn_sequence": turn_seq,
    }
    _ensure_stats_list(state, intent.controller, BORROWED_MALEVOLENCE_STATS_KEY).append(record)
    _emit_event(
        sink,
        intent.controller,
        BORROWED_MALEVOLENCE_EVENT,
        f"{BORROWED_MALEVOLENCE_NAME} resolved ({', '.join(applied_modes)}) affecting {len(affected_refs)} target(s).",
        record,
    )
    return record


def execute_escalate_stat_modifier_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, BorrowedGraceResolveIntent):
        return execute_borrowed_grace_intent(sink, intent)
    if isinstance(intent, BorrowedMalevolenceResolveIntent):
        return execute_borrowed_malevolence_intent(sink, intent)
    raise TypeError(f"Unsupported escalate stat modifier intent: {type(intent).__name__}")
