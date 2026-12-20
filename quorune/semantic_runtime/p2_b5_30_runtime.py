"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-210`` (``p2-b5-30``).

Cards covered:
1. Murdock's Crusade (``36330947-5ef9-4bff-b541-bfbddd9715a3``)
   - ``Teamwork 4``
   - ``Choose one. If this spell was cast using teamwork, choose both instead.``
     - ``Street Justice — Exile target creature with toughness 4 or greater.``
     - ``Legal Justice — Exile target enchantment with mana value 4 or greater.``

2. Pick Up the Pace (``873e739c-edf4-46a7-9024-5caaf87f507e``)
   - ``Whenever a creature you control that entered this turn attacks, exile
     the top card of your library.``
   - ``You may play cards exiled with this enchantment as long as you attacked
     this turn.``
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MURDOCKS_CRUSADE_ORACLE_ID = "36330947-5ef9-4bff-b541-bfbddd9715a3"
MURDOCKS_CRUSADE_NAME = "Murdock's Crusade"
MURDOCKS_CRUSADE_THRESHOLD = 4
MURDOCKS_CRUSADE_MIN_TOUGHNESS = 4
MURDOCKS_CRUSADE_MIN_MV = 4

MURDOCKS_CRUSADE_KEYWORD_TEMPLATE_ID = "p2-b5-30-murdocks-crusade-keyword-v1"
MURDOCKS_CRUSADE_TEMPLATE_ID = "p2-b5-30-murdocks-crusade-v1"
MURDOCKS_CRUSADE_KEYWORD_OP = "p2_b5_30_murdocks_crusade_keyword"
MURDOCKS_CRUSADE_OP = "p2_b5_30_murdocks_crusade"
MURDOCKS_CRUSADE_KEYWORD_HANDLER_ID = "choice.p2_b5_30.murdocks_crusade_keyword.v1"
MURDOCKS_CRUSADE_HANDLER_ID = "choice.p2_b5_30.murdocks_crusade.v1"
MURDOCKS_CRUSADE_CAPABILITY = "spell.murdocks_crusade.modal_exile_teamwork_both"
MURDOCKS_CRUSADE_EVENT = "p2.b5_30.murdocks_crusade.resolved"
TEAMWORK_KEYWORD_CAPABILITY = "keyword.teamwork.additional_tap_cost"

MURDOCKS_CRUSADE_MODE_STREET_JUSTICE = "street_justice"
MURDOCKS_CRUSADE_MODE_LEGAL_JUSTICE = "legal_justice"
MURDOCKS_CRUSADE_MODES: tuple[str, ...] = (
    MURDOCKS_CRUSADE_MODE_STREET_JUSTICE,
    MURDOCKS_CRUSADE_MODE_LEGAL_JUSTICE,
)

PICK_UP_THE_PACE_ORACLE_ID = "873e739c-edf4-46a7-9024-5caaf87f507e"
PICK_UP_THE_PACE_NAME = "Pick Up the Pace"
PICK_UP_THE_PACE_TRIGGER_TEMPLATE_ID = "p2-b5-30-pick-up-the-pace-trigger-v1"
PICK_UP_THE_PACE_PLAY_TEMPLATE_ID = "p2-b5-30-pick-up-the-pace-play-v1"
PICK_UP_THE_PACE_TRIGGER_OP = "p2_b5_30_pick_up_the_pace_trigger"
PICK_UP_THE_PACE_PLAY_OP = "p2_b5_30_pick_up_the_pace_play"
PICK_UP_THE_PACE_TRIGGER_HANDLER_ID = "choice.p2_b5_30.pick_up_the_pace_trigger.v1"
PICK_UP_THE_PACE_PLAY_HANDLER_ID = "choice.p2_b5_30.pick_up_the_pace_play.v1"
PICK_UP_THE_PACE_TRIGGER_CAPABILITY = "trigger.attacks.pick_up_the_pace_exile_top_card"
PICK_UP_THE_PACE_PLAY_CAPABILITY = "static.exile.pick_up_the_pace_play_if_attacked"
PICK_UP_THE_PACE_STATS_KEY = "p2_b5_30_pick_up_the_pace_exiled"
PICK_UP_THE_PACE_ATTACKED_KEY = "p2_b5_30_attacked_this_turn"
PICK_UP_THE_PACE_ANNOTATION = "p2_b5_30_pick_up_the_pace_exile"
PICK_UP_THE_PACE_TRIGGER_EVENT = "p2.b5_30.pick_up_the_pace.triggered"
PICK_UP_THE_PACE_PLAY_EVENT = "p2.b5_30.pick_up_the_pace.play_checked"

P2_B5_30_ORACLE_IDS: dict[str, str] = {
    MURDOCKS_CRUSADE_NAME: MURDOCKS_CRUSADE_ORACLE_ID,
    PICK_UP_THE_PACE_NAME: PICK_UP_THE_PACE_ORACLE_ID,
}

P2_B5_30_OPS: frozenset[str] = frozenset(
    {
        MURDOCKS_CRUSADE_KEYWORD_OP,
        MURDOCKS_CRUSADE_OP,
        PICK_UP_THE_PACE_TRIGGER_OP,
        PICK_UP_THE_PACE_PLAY_OP,
    }
)

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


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


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", None) or getattr(card, "controller", None) or "")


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


def _card_has_type(host_or_query: Any, card: Any, card_type: str) -> bool:
    if card is None:
        return False
    data = _effective_card_data(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    types, _subtypes, _supertypes = type_parts(type_line)
    return card_type.lower() in types


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    return _card_has_type(host_or_query, card, "creature")


def _card_is_enchantment(host_or_query: Any, card: Any) -> bool:
    return _card_has_type(host_or_query, card, "enchantment")


def _numeric_stat(host_or_query: Any, card: Any, stat: str) -> int:
    stat_fn = getattr(host_or_query, "_numeric_stat", None)
    if callable(stat_fn):
        return int(stat_fn(card.object_id, stat))
    data = _effective_card_data(host_or_query, card)
    raw = data.get(stat)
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


def _numeric_power(host_or_query: Any, card: Any) -> int:
    return _numeric_stat(host_or_query, card, "power")


def _numeric_toughness(host_or_query: Any, card: Any) -> int:
    return _numeric_stat(host_or_query, card, "toughness")


def _parse_mana_value_from_cost(mana_cost: str) -> int:
    total = 0
    for token in _MANA_SYMBOL_RE.findall(mana_cost or ""):
        sym = token.strip().upper()
        if sym.isdigit():
            total += int(sym)
        elif sym in ("X", "Y", "Z"):
            total += 0
        elif "/" in sym:
            parts = sym.split("/")
            if parts[0].isdigit():
                total += int(parts[0])
            else:
                total += 1
        else:
            total += 1
    return total


def _mana_value(host_or_query: Any, card: Any) -> int:
    data = _effective_card_data(host_or_query, card)
    raw_mv = data.get("mana_value")
    if isinstance(raw_mv, (int, float)) and not isinstance(raw_mv, bool):
        return int(raw_mv)
    cost = str(data.get("mana_cost") or "")
    if cost:
        return _parse_mana_value_from_cost(cost)
    return 0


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
        if stat == "toughness":
            return _numeric_toughness(self._inner, card)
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


def _move_card_to_exile(sink: Any, card: Any, exiling_controller: str) -> bool:
    """Move ``card`` to exile (lazily using ``ZoneTransitionOwner`` when available)."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    card_owner = _card_owner(card)
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(
            object_id,
            "exile",
            controller=card_owner,
            exiling_controller=exiling_controller,
        )
        return True
    except Exception:
        pass
    # Lightweight fallback for direct test sinks without full engine wiring
    for player in getattr(state, "players", {}).values():
        for zone_cards in player.zones.values():
            if object_id in zone_cards:
                zone_cards.remove(object_id)
    dest_player = getattr(state, "players", {}).get(card_owner)
    if dest_player is not None:
        dest_player.zones.setdefault("exile", []).append(object_id)
    card.zone = "exile"
    card.controller = card_owner
    return True


# ---------------------------------------------------------------------------
# Public query & TeamworkDeclaration helpers
# ---------------------------------------------------------------------------

def legal_street_justice_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures with toughness >= 4."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if (
                card is not None
                and _card_is_creature(host_or_query, card)
                and _numeric_toughness(host_or_query, card) >= MURDOCKS_CRUSADE_MIN_TOUGHNESS
            ):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_legal_justice_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of battlefield enchantments with mana value >= 4."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if (
                card is not None
                and _card_is_enchantment(host_or_query, card)
                and _mana_value(host_or_query, card) >= MURDOCKS_CRUSADE_MIN_MV
            ):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_teamwork_tap_candidates(
    host_or_query: Any,
    seat: str,
    source_ref: str = "",
) -> tuple[str, ...]:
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
# Pick Up the Pace helpers
# ---------------------------------------------------------------------------

def creature_entered_this_turn(card: Any, turn_sequence: int) -> bool:
    if card is None:
        return False
    entered_turn = getattr(card, "entered_turn_sequence", None)
    if isinstance(entered_turn, int) and not isinstance(entered_turn, bool):
        return entered_turn == turn_sequence
    if bool(getattr(card, "entered_this_turn", False)):
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_turn = annotations.get("entered_turn_sequence")
        if isinstance(ann_turn, int) and not isinstance(ann_turn, bool):
            return ann_turn == turn_sequence
        if bool(annotations.get("entered_this_turn", False)):
            return True
    return False


def mark_player_attacked_this_turn(state: Any, seat: str, turn_sequence: int) -> None:
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return
    entries = _ensure_stats_list(player, PICK_UP_THE_PACE_ATTACKED_KEY)
    if not any(e.get("turn_sequence") == turn_sequence and e.get("attacked") for e in entries):
        entries.append({"turn_sequence": turn_sequence, "attacked": True})


def player_attacked_this_turn(host_or_query: Any, seat: str, turn_sequence: int) -> bool:
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is not None:
        stats = getattr(player, "stats", None) or {}
        entries = stats.get(PICK_UP_THE_PACE_ATTACKED_KEY)
        if isinstance(entries, list):
            if any(
                isinstance(e, Mapping)
                and e.get("turn_sequence") == turn_sequence
                and bool(e.get("attacked", False))
                for e in entries
            ):
                return True
    return False


def playable_exiled_refs(
    host_or_query: Any,
    seat: str,
    source_ref: str,
    turn_sequence: int,
) -> tuple[str, ...]:
    """Return refs of cards exiled with ``source_ref`` still in exile if ``seat`` attacked this turn."""
    if not player_attacked_this_turn(host_or_query, seat, turn_sequence):
        return ()
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return ()
    stats = getattr(player, "stats", None) or {}
    riders = stats.get(PICK_UP_THE_PACE_STATS_KEY)
    if not isinstance(riders, list):
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    seen: set[str] = set()
    for rider in riders:
        if not isinstance(rider, Mapping):
            continue
        if source_ref and rider.get("source_ref") != source_ref:
            continue
        oid = str(rider.get("object_id") or "")
        card = cards.get(oid) if oid else _card_by_ref(host_or_query, str(rider.get("ref") or ""))
        if card is None or getattr(card, "zone", None) != "exile":
            continue
        ref = str(getattr(card, "ref", ""))
        if ref and ref not in seen:
            seen.add(ref)
            refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MurdocksCrusadeIntent:
    source_ref: str
    controller: str
    modes: tuple[str, ...]
    creature_target_ref: str = ""
    enchantment_target_ref: str = ""
    teamwork_threshold: int = MURDOCKS_CRUSADE_THRESHOLD
    used_teamwork: bool = False
    teamwork_refs: tuple[str, ...] = ()
    teamwork_already_paid: bool = False
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class PickUpThePaceTriggerIntent:
    source_ref: str
    controller: str
    attacker_ref: str
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class PickUpThePacePlayPermissionIntent:
    source_ref: str
    controller: str
    target_ref: str = ""
    turn_sequence: int = 0


P2_B5_30_INTENT_TYPES = (
    MurdocksCrusadeIntent,
    PickUpThePaceTriggerIntent,
    PickUpThePacePlayPermissionIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_30_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_30_OPS:
        return None
    controller = str(getattr(item, "controller", "") or raw_effect.get("player") or "")
    source_oid = str(getattr(item, "source_object_id", "") or "")
    state = _resolve_state(host)
    source_card = (getattr(state, "cards", None) or {}).get(source_oid)
    source_ref = str(getattr(source_card, "ref", "") or raw_effect.get("source_ref") or source_oid)
    turn_seq = _current_turn_sequence(host)

    if op == MURDOCKS_CRUSADE_KEYWORD_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "threshold": int(raw_effect.get("threshold", MURDOCKS_CRUSADE_THRESHOLD)),
            "turn_sequence": turn_seq,
        }

    if op == MURDOCKS_CRUSADE_OP:
        used_teamwork, teamwork_refs, already_paid = _extract_teamwork_context(
            item, raw_effect, MURDOCKS_CRUSADE_THRESHOLD
        )
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "threshold": MURDOCKS_CRUSADE_THRESHOLD,
            "used_teamwork": used_teamwork,
            "teamwork_refs": list(teamwork_refs),
            "teamwork_already_paid": already_paid,
            "legal_creature_refs": list(legal_street_justice_targets(host)),
            "legal_enchantment_refs": list(legal_legal_justice_targets(host)),
            "legal_teamwork_refs": list(legal_teamwork_tap_candidates(host, controller, source_ref)),
            "turn_sequence": turn_seq,
        }

    if op == PICK_UP_THE_PACE_TRIGGER_OP:
        ctx = getattr(item, "context", None) if item is not None else None
        attacker_ref = str(
            raw_effect.get("attacker_ref")
            or (ctx.get("attacker_ref") if isinstance(ctx, Mapping) else "")
            or ""
        )
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "attacker_ref": attacker_ref,
            "turn_sequence": turn_seq,
        }

    if op == PICK_UP_THE_PACE_PLAY_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "target_ref": str(raw_effect.get("target_ref") or ""),
            "attacked_this_turn": player_attacked_this_turn(host, controller, turn_seq),
            "playable_exiled_refs": list(playable_exiled_refs(host, controller, source_ref, turn_seq)),
            "turn_sequence": turn_seq,
        }

    return None


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_murdocks_crusade(sink: Any, intent: MurdocksCrusadeIntent) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)

    tapped_refs: list[str] = []
    if intent.used_teamwork and not intent.teamwork_already_paid and intent.teamwork_refs:
        decl = build_teamwork_declaration(sink, actor, intent.teamwork_threshold, intent.teamwork_refs)
        selected = validate_teamwork_payment(sink, actor, source_card, decl)
        for creature in selected:
            creature.tapped = True
            tapped_refs.append(str(creature.ref))

    exiled_refs: list[str] = []
    exiled_creature_ref: str | None = None
    exiled_enchantment_ref: str | None = None

    if MURDOCKS_CRUSADE_MODE_STREET_JUSTICE in intent.modes and intent.creature_target_ref:
        creature = _card_by_object_id_or_ref(sink, intent.creature_target_ref)
        if (
            creature is not None
            and getattr(creature, "zone", None) == "battlefield"
            and _card_is_creature(sink, creature)
            and _numeric_toughness(sink, creature) >= MURDOCKS_CRUSADE_MIN_TOUGHNESS
        ):
            if _move_card_to_exile(sink, creature, actor):
                exiled_creature_ref = str(creature.ref)
                exiled_refs.append(exiled_creature_ref)

    if MURDOCKS_CRUSADE_MODE_LEGAL_JUSTICE in intent.modes and intent.enchantment_target_ref:
        ench = _card_by_object_id_or_ref(sink, intent.enchantment_target_ref)
        if (
            ench is not None
            and getattr(ench, "zone", None) == "battlefield"
            and _card_is_enchantment(sink, ench)
            and _mana_value(sink, ench) >= MURDOCKS_CRUSADE_MIN_MV
        ):
            if _move_card_to_exile(sink, ench, actor):
                exiled_enchantment_ref = str(ench.ref)
                exiled_refs.append(exiled_enchantment_ref)

    fizzled = len(exiled_refs) == 0
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "modes": list(intent.modes),
        "creature_target_ref": intent.creature_target_ref,
        "enchantment_target_ref": intent.enchantment_target_ref,
        "exiled_creature_ref": exiled_creature_ref,
        "exiled_enchantment_ref": exiled_enchantment_ref,
        "exiled_refs": exiled_refs,
        "used_teamwork": intent.used_teamwork,
        "tapped_teamwork_refs": tapped_refs,
        "fizzled": fizzled,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        MURDOCKS_CRUSADE_EVENT,
        f"{MURDOCKS_CRUSADE_NAME}: exiled {', '.join(exiled_refs) if exiled_refs else 'nothing'}",
        details,
    )
    return actor, details


def _execute_pick_up_the_pace_trigger(
    sink: Any,
    intent: PickUpThePaceTriggerIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    player = getattr(state, "players", {}).get(actor)

    attacker = _card_by_object_id_or_ref(sink, intent.attacker_ref) if intent.attacker_ref else None
    if attacker is not None:
        is_controlled = getattr(attacker, "controller", None) == actor
        is_creature = _card_is_creature(sink, attacker)
        entered_now = creature_entered_this_turn(attacker, intent.turn_sequence)
        if not (is_controlled and is_creature and entered_now):
            details = {
                "source_ref": intent.source_ref,
                "controller": actor,
                "attacker_ref": intent.attacker_ref,
                "triggered": False,
                "reason": "attacker_did_not_qualify",
                "exiled_ref": None,
                "turn_sequence": intent.turn_sequence,
            }
            _log_event(
                sink,
                actor,
                PICK_UP_THE_PACE_TRIGGER_EVENT,
                f"{PICK_UP_THE_PACE_NAME}: did not trigger for {intent.attacker_ref}",
                details,
            )
            return actor, details

    mark_player_attacked_this_turn(state, actor, intent.turn_sequence)

    exiled_ref: str | None = None
    exiled_oid: str | None = None
    if player is not None:
        library = player.zones.get("library", [])
        if library:
            top_oid = library[0]
            top_card = (getattr(state, "cards", None) or {}).get(top_oid)
            if top_card is not None and _move_card_to_exile(sink, top_card, actor):
                exiled_oid = str(top_card.object_id)
                exiled_ref = str(top_card.ref)
                rider = {
                    "kind": PICK_UP_THE_PACE_ANNOTATION,
                    "source_ref": intent.source_ref,
                    "controller": actor,
                    "object_id": exiled_oid,
                    "ref": exiled_ref,
                    "turn_sequence": intent.turn_sequence,
                }
                _ensure_stats_list(player, PICK_UP_THE_PACE_STATS_KEY).append(rider)
                _ensure_annotations_list(state).append(dict(rider))

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "attacker_ref": intent.attacker_ref,
        "triggered": True,
        "exiled_oid": exiled_oid,
        "exiled_ref": exiled_ref,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        PICK_UP_THE_PACE_TRIGGER_EVENT,
        f"{PICK_UP_THE_PACE_NAME}: exiled {exiled_ref or 'nothing'} from top of library",
        details,
    )
    return actor, details


def _execute_pick_up_the_pace_play(
    sink: Any,
    intent: PickUpThePacePlayPermissionIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    attacked = player_attacked_this_turn(sink, actor, intent.turn_sequence)
    playable = playable_exiled_refs(sink, actor, intent.source_ref, intent.turn_sequence)
    allowed = (intent.target_ref in playable) if intent.target_ref else bool(playable)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": intent.target_ref,
        "attacked_this_turn": attacked,
        "playable_exiled_refs": list(playable),
        "allowed": allowed,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        PICK_UP_THE_PACE_PLAY_EVENT,
        f"{PICK_UP_THE_PACE_NAME}: play permission {'granted' if allowed else 'denied'}",
        details,
    )
    return actor, details


def execute_p2_b5_30_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, MurdocksCrusadeIntent):
        return _execute_murdocks_crusade(sink, intent)
    if isinstance(intent, PickUpThePaceTriggerIntent):
        return _execute_pick_up_the_pace_trigger(sink, intent)
    if isinstance(intent, PickUpThePacePlayPermissionIntent):
        return _execute_pick_up_the_pace_play(sink, intent)
    raise TypeError(f"Unsupported p2_b5_30 intent: {type(intent).__name__}")
