"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-214`` (``p2-b5-34``).

Cards covered:
1. The Fantastic Four (``a2281c99-3f45-441b-8e78-7f1f29bf1dcd``)
   - ``When The Fantastic Four enter and whenever you cast a spell with power,
     toughness, or mana value 4, choose one that hasn't been chosen this turn.``
     - ``Create a 0/4 colorless Wall creature token with defender.``
     - ``The Fantastic Four deal 3 damage to each opponent.``
     - ``Put two +1/+1 counters on target creature.``
     - ``Draw a card.``

2. Too Evil to Stay Dead (``e50fecff-8872-42f5-8882-41ad13d9d1ae``)
   - ``Teamwork 4``
   - ``Choose target creature card in your graveyard with mana value 4 or less.
     If this spell was cast using teamwork, instead choose target creature card
     in your graveyard. Return the chosen card to the battlefield.``
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

THE_FANTASTIC_FOUR_ORACLE_ID = "a2281c99-3f45-441b-8e78-7f1f29bf1dcd"
THE_FANTASTIC_FOUR_NAME = "The Fantastic Four"
THE_FANTASTIC_FOUR_TEMPLATE_ID = "p2-b5-34-the-fantastic-four-v1"
THE_FANTASTIC_FOUR_OP = "p2_b5_34_the_fantastic_four"
THE_FANTASTIC_FOUR_HANDLER_ID = "choice.p2_b5_34.the_fantastic_four.v1"
THE_FANTASTIC_FOUR_CAPABILITY = "trigger.etb_or_cast_four.fantastic_four_modal_once_per_turn"
THE_FANTASTIC_FOUR_EVENT = "p2.b5_34.the_fantastic_four.resolved"
THE_FANTASTIC_FOUR_MODES_KEY = "p2_b5_34_fantastic_four_modes_chosen"
THE_FANTASTIC_FOUR_TRIGGER_NUMBER = 4
THE_FANTASTIC_FOUR_DAMAGE = 3
THE_FANTASTIC_FOUR_COUNTERS = 2

FF_MODE_WALL_TOKEN = "create_wall_token"
FF_MODE_DAMAGE_OPPONENTS = "damage_each_opponent"
FF_MODE_COUNTERS = "counters_on_creature"
FF_MODE_DRAW = "draw_card"
THE_FANTASTIC_FOUR_MODES: tuple[str, ...] = (
    FF_MODE_WALL_TOKEN,
    FF_MODE_DAMAGE_OPPONENTS,
    FF_MODE_COUNTERS,
    FF_MODE_DRAW,
)

TOO_EVIL_TO_STAY_DEAD_ORACLE_ID = "e50fecff-8872-42f5-8882-41ad13d9d1ae"
TOO_EVIL_TO_STAY_DEAD_NAME = "Too Evil to Stay Dead"
TOO_EVIL_TO_STAY_DEAD_THRESHOLD = 4
TOO_EVIL_TO_STAY_DEAD_MAX_MV = 4

TOO_EVIL_TO_STAY_DEAD_KEYWORD_TEMPLATE_ID = "p2-b5-34-too-evil-to-stay-dead-keyword-v1"
TOO_EVIL_TO_STAY_DEAD_TEMPLATE_ID = "p2-b5-34-too-evil-to-stay-dead-v1"
TOO_EVIL_TO_STAY_DEAD_KEYWORD_OP = "p2_b5_34_too_evil_to_stay_dead_keyword"
TOO_EVIL_TO_STAY_DEAD_OP = "p2_b5_34_too_evil_to_stay_dead"
TOO_EVIL_TO_STAY_DEAD_KEYWORD_HANDLER_ID = "choice.p2_b5_34.too_evil_to_stay_dead_keyword.v1"
TOO_EVIL_TO_STAY_DEAD_HANDLER_ID = "choice.p2_b5_34.too_evil_to_stay_dead.v1"
TOO_EVIL_TO_STAY_DEAD_CAPABILITY = "spell.too_evil_to_stay_dead.reanimate_mv4_or_teamwork_any"
TOO_EVIL_TO_STAY_DEAD_EVENT = "p2.b5_34.too_evil_to_stay_dead.resolved"
TEAMWORK_KEYWORD_CAPABILITY = "keyword.teamwork.additional_tap_cost"

P2_B5_34_ORACLE_IDS: dict[str, str] = {
    THE_FANTASTIC_FOUR_NAME: THE_FANTASTIC_FOUR_ORACLE_ID,
    TOO_EVIL_TO_STAY_DEAD_NAME: TOO_EVIL_TO_STAY_DEAD_ORACLE_ID,
}

P2_B5_34_OPS: frozenset[str] = frozenset(
    {
        THE_FANTASTIC_FOUR_OP,
        TOO_EVIL_TO_STAY_DEAD_KEYWORD_OP,
        TOO_EVIL_TO_STAY_DEAD_OP,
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


def _numeric_stat(host_or_query: Any, card: Any, stat: str) -> int:
    stat_fn = getattr(host_or_query, "_numeric_stat", None)
    if callable(stat_fn):
        return int(stat_fn(card.object_id, stat))
    data = _effective_card_data(host_or_query, card)
    base = _parse_optional_int(data.get(stat)) or 0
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


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def _opponent_seats_apnap(state: Any, controller: str) -> tuple[str, ...]:
    turn_order = tuple(getattr(state, "turn_order", ()) or ())
    if not turn_order:
        turn_order = tuple(getattr(state, "players", {}).keys())
    active = str(getattr(state, "active_player", None) or controller)
    ordered = apnap_order(turn_order, active) if turn_order else ()
    players = getattr(state, "players", {}) or {}
    opponents: list[str] = []
    for seat in ordered:
        if seat == controller:
            continue
        p = players.get(seat)
        if p is not None and bool(getattr(p, "in_game", True)):
            opponents.append(seat)
    return tuple(opponents)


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


def _move_card_to_battlefield(sink: Any, card: Any, controller: str) -> bool:
    """Move ``card`` to the battlefield under ``controller`` (lazily using ``ZoneTransitionOwner``)."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "battlefield", controller=controller)
        return True
    except Exception:
        pass
    mover = getattr(sink, "move_card", None)
    if callable(mover):
        try:
            mover(object_id, "battlefield", controller=controller)
            return True
        except Exception:
            pass
    for player in getattr(state, "players", {}).values():
        for zone_cards in player.zones.values():
            if object_id in zone_cards:
                zone_cards.remove(object_id)
    dest_player = getattr(state, "players", {}).get(controller)
    if dest_player is not None:
        dest_player.zones.setdefault("battlefield", []).append(object_id)
    card.zone = "battlefield"
    card.controller = controller
    return True


# ---------------------------------------------------------------------------
# The Fantastic Four helpers
# ---------------------------------------------------------------------------

def spell_matches_fantastic_four(host_or_query: Any, spell_card: Any) -> bool:
    """Return True if ``spell_card`` has power, toughness, or mana value 4."""
    if spell_card is None:
        return False
    if _mana_value(host_or_query, spell_card) == THE_FANTASTIC_FOUR_TRIGGER_NUMBER:
        return True
    data = _effective_card_data(host_or_query, spell_card)
    power = _parse_optional_int(data.get("power"))
    if power is not None and power == THE_FANTASTIC_FOUR_TRIGGER_NUMBER:
        return True
    toughness = _parse_optional_int(data.get("toughness"))
    if toughness is not None and toughness == THE_FANTASTIC_FOUR_TRIGGER_NUMBER:
        return True
    return False


def chosen_modes_this_turn(
    host_or_query: Any,
    seat: str,
    source_ref: str,
    turn_sequence: int,
) -> tuple[str, ...]:
    """Return modes already chosen this turn for ``source_ref`` by ``seat``."""
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return ()
    stats = getattr(player, "stats", None) or {}
    entries = stats.get(THE_FANTASTIC_FOUR_MODES_KEY)
    if not isinstance(entries, list):
        return ()
    seen: list[str] = []
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        if (
            entry.get("turn_sequence") == turn_sequence
            and (not source_ref or entry.get("source_ref") == source_ref)
        ):
            mode = str(entry.get("mode") or "")
            if mode in THE_FANTASTIC_FOUR_MODES and mode not in seen:
                seen.append(mode)
    return tuple(seen)


def legal_fantastic_four_modes(
    host_or_query: Any,
    seat: str,
    source_ref: str,
    turn_sequence: int,
) -> tuple[str, ...]:
    """Return modes that haven't been chosen this turn for ``source_ref``."""
    chosen = set(chosen_modes_this_turn(host_or_query, seat, source_ref, turn_sequence))
    return tuple(m for m in THE_FANTASTIC_FOUR_MODES if m not in chosen)


def record_fantastic_four_mode(
    state: Any,
    seat: str,
    source_ref: str,
    turn_sequence: int,
    mode: str,
) -> None:
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return
    entries = _ensure_stats_list(player, THE_FANTASTIC_FOUR_MODES_KEY)
    if not any(
        e.get("turn_sequence") == turn_sequence
        and e.get("source_ref") == source_ref
        and e.get("mode") == mode
        for e in entries
    ):
        entries.append(
            {
                "turn_sequence": turn_sequence,
                "source_ref": source_ref,
                "mode": mode,
            }
        )


def legal_battlefield_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is not None and _card_is_creature(host_or_query, card):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def _create_wall_token(sink: Any, controller: str) -> str:
    """Create a 0/4 colorless Wall creature token with defender under ``controller``."""
    from ..model import CardInstance

    state = _resolve_state(sink)
    cards = getattr(state, "cards", None)
    if not isinstance(cards, dict):
        return ""
    seq = len(cards) + 1
    while str(f"tok_wall_{seq}") in cards:
        seq += 1
    oid = f"tok_wall_{seq}"
    ref = f"wall_token_{seq}"
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id="",
        printed_name="Wall",
        marked_damage=0,
        annotations={
            "is_token": True,
            "type_line": "Token Creature — Wall",
            "power": "0",
            "toughness": "4",
            "colors": [],
            "keywords": ["Defender"],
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
# Too Evil to Stay Dead & Teamwork helpers
# ---------------------------------------------------------------------------

def legal_reanimate_targets(
    host_or_query: Any,
    seat: str,
    *,
    used_teamwork: bool = False,
) -> tuple[str, ...]:
    """Return sorted refs of creature cards in ``seat``'s graveyard matching MV constraint."""
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in player.zones.get("graveyard", ()):
        card = cards.get(oid)
        if card is None:
            continue
        if not _card_is_creature(host_or_query, card):
            continue
        if not used_teamwork and _mana_value(host_or_query, card) > TOO_EVIL_TO_STAY_DEAD_MAX_MV:
            continue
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
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TheFantasticFourIntent:
    source_ref: str
    controller: str
    mode: str
    target_ref: str = ""
    trigger_kind: str = "etb"
    trigger_spell_ref: str = ""
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class TooEvilToStayDeadIntent:
    source_ref: str
    controller: str
    target_ref: str = ""
    teamwork_threshold: int = TOO_EVIL_TO_STAY_DEAD_THRESHOLD
    used_teamwork: bool = False
    teamwork_refs: tuple[str, ...] = ()
    teamwork_already_paid: bool = False
    turn_sequence: int = 0


P2_B5_34_INTENT_TYPES = (
    TheFantasticFourIntent,
    TooEvilToStayDeadIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_34_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_34_OPS:
        return None
    controller = str(getattr(item, "controller", "") or raw_effect.get("player") or "")
    source_oid = str(getattr(item, "source_object_id", "") or "")
    state = _resolve_state(host)
    source_card = (getattr(state, "cards", None) or {}).get(source_oid)
    source_ref = str(getattr(source_card, "ref", "") or raw_effect.get("source_ref") or source_oid)
    turn_seq = _current_turn_sequence(host)

    if op == THE_FANTASTIC_FOUR_OP:
        ctx = getattr(item, "context", None) if item is not None else None
        trigger_kind = str(
            raw_effect.get("trigger_kind")
            or (ctx.get("trigger_kind") if isinstance(ctx, Mapping) else "")
            or "etb"
        )
        trigger_spell_ref = str(
            raw_effect.get("trigger_spell_ref")
            or (ctx.get("trigger_spell_ref") if isinstance(ctx, Mapping) else "")
            or ""
        )
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "trigger_kind": trigger_kind,
            "trigger_spell_ref": trigger_spell_ref,
            "legal_modes": list(legal_fantastic_four_modes(host, controller, source_ref, turn_seq)),
            "legal_creature_refs": list(legal_battlefield_creature_refs(host)),
            "turn_sequence": turn_seq,
        }

    if op == TOO_EVIL_TO_STAY_DEAD_KEYWORD_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "threshold": int(raw_effect.get("threshold", TOO_EVIL_TO_STAY_DEAD_THRESHOLD)),
            "turn_sequence": turn_seq,
        }

    if op == TOO_EVIL_TO_STAY_DEAD_OP:
        used_teamwork, teamwork_refs, already_paid = _extract_teamwork_context(
            item, raw_effect, TOO_EVIL_TO_STAY_DEAD_THRESHOLD
        )
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "threshold": TOO_EVIL_TO_STAY_DEAD_THRESHOLD,
            "used_teamwork": used_teamwork,
            "teamwork_refs": list(teamwork_refs),
            "teamwork_already_paid": already_paid,
            "legal_target_refs": list(
                legal_reanimate_targets(host, controller, used_teamwork=used_teamwork)
            ),
            "legal_teamwork_refs": list(legal_teamwork_tap_candidates(host, controller, source_ref)),
            "turn_sequence": turn_seq,
        }

    return None


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_the_fantastic_four(
    sink: Any,
    intent: TheFantasticFourIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller

    if intent.trigger_kind == "cast" and intent.trigger_spell_ref:
        spell_card = _card_by_object_id_or_ref(sink, intent.trigger_spell_ref)
        if spell_card is not None and not spell_matches_fantastic_four(sink, spell_card):
            details = {
                "source_ref": intent.source_ref,
                "controller": actor,
                "mode": intent.mode,
                "triggered": False,
                "reason": "spell_did_not_match_four",
                "trigger_kind": intent.trigger_kind,
                "trigger_spell_ref": intent.trigger_spell_ref,
                "turn_sequence": intent.turn_sequence,
            }
            _log_event(
                sink,
                actor,
                THE_FANTASTIC_FOUR_EVENT,
                f"{THE_FANTASTIC_FOUR_NAME}: spell {intent.trigger_spell_ref} did not match 4",
                details,
            )
            return actor, details

    already_chosen = set(
        chosen_modes_this_turn(sink, actor, intent.source_ref, intent.turn_sequence)
    )
    if intent.mode not in THE_FANTASTIC_FOUR_MODES or intent.mode in already_chosen:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "mode": intent.mode,
            "triggered": False,
            "reason": "mode_unavailable_this_turn",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            THE_FANTASTIC_FOUR_EVENT,
            f"{THE_FANTASTIC_FOUR_NAME}: mode {intent.mode} already chosen this turn",
            details,
        )
        return actor, details

    record_fantastic_four_mode(state, actor, intent.source_ref, intent.turn_sequence, intent.mode)

    token_ref = ""
    damaged_opponents: list[str] = []
    counter_target_ref = ""
    drew_card_ref = ""

    if intent.mode == FF_MODE_WALL_TOKEN:
        token_ref = _create_wall_token(sink, actor)

    elif intent.mode == FF_MODE_DAMAGE_OPPONENTS:
        players = getattr(state, "players", {}) or {}
        for opp_seat in _opponent_seats_apnap(state, actor):
            opp = players.get(opp_seat)
            if opp is not None:
                opp.life = int(getattr(opp, "life", 40)) - THE_FANTASTIC_FOUR_DAMAGE
                damaged_opponents.append(opp_seat)

    elif intent.mode == FF_MODE_COUNTERS:
        target = _card_by_object_id_or_ref(sink, intent.target_ref)
        if (
            target is not None
            and getattr(target, "zone", None) == "battlefield"
            and _card_is_creature(sink, target)
        ):
            counters = getattr(target, "counters", None)
            if not isinstance(counters, dict):
                counters = {}
                target.counters = counters
            counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + THE_FANTASTIC_FOUR_COUNTERS
            counter_target_ref = str(target.ref)

    elif intent.mode == FF_MODE_DRAW:
        player = getattr(state, "players", {}).get(actor)
        if player is not None:
            library = player.zones.get("library", [])
            if library:
                top_oid = library.pop(0)
                top_card = (getattr(state, "cards", None) or {}).get(top_oid)
                if top_card is not None:
                    top_card.zone = "hand"
                    top_card.controller = actor
                    player.zones.setdefault("hand", []).append(top_oid)
                    drew_card_ref = str(top_card.ref)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "mode": intent.mode,
        "triggered": True,
        "trigger_kind": intent.trigger_kind,
        "trigger_spell_ref": intent.trigger_spell_ref,
        "token_ref": token_ref,
        "damaged_opponents": damaged_opponents,
        "counter_target_ref": counter_target_ref,
        "drew_card_ref": drew_card_ref,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        THE_FANTASTIC_FOUR_EVENT,
        f"{THE_FANTASTIC_FOUR_NAME}: resolved mode {intent.mode}",
        details,
    )
    return actor, details


def _execute_too_evil_to_stay_dead(
    sink: Any,
    intent: TooEvilToStayDeadIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)

    tapped_refs: list[str] = []
    if intent.used_teamwork and not intent.teamwork_already_paid and intent.teamwork_refs:
        decl = build_teamwork_declaration(sink, actor, intent.teamwork_threshold, intent.teamwork_refs)
        selected = validate_teamwork_payment(sink, actor, source_card, decl)
        for creature in selected:
            creature.tapped = True
            tapped_refs.append(str(creature.ref))

    reanimated_ref = ""
    fizzled = False
    if intent.target_ref:
        target = _card_by_object_id_or_ref(sink, intent.target_ref)
        in_own_gy = (
            target is not None
            and getattr(target, "zone", None) == "graveyard"
            and _card_owner(target) == actor
        )
        is_creature = in_own_gy and _card_is_creature(sink, target)
        mv_ok = is_creature and (
            intent.used_teamwork or _mana_value(sink, target) <= TOO_EVIL_TO_STAY_DEAD_MAX_MV
        )
        if mv_ok and _move_card_to_battlefield(sink, target, actor):
            reanimated_ref = str(target.ref)
        else:
            fizzled = True
    else:
        fizzled = True

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": intent.target_ref,
        "reanimated_ref": reanimated_ref,
        "used_teamwork": intent.used_teamwork,
        "tapped_teamwork_refs": tapped_refs,
        "fizzled": fizzled,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        TOO_EVIL_TO_STAY_DEAD_EVENT,
        f"{TOO_EVIL_TO_STAY_DEAD_NAME}: returned {reanimated_ref or 'nothing'} to battlefield",
        details,
    )
    return actor, details


def execute_p2_b5_34_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TheFantasticFourIntent):
        return _execute_the_fantastic_four(sink, intent)
    if isinstance(intent, TooEvilToStayDeadIntent):
        return _execute_too_evil_to_stay_dead(sink, intent)
    raise TypeError(f"Unsupported p2_b5_34 intent: {type(intent).__name__}")
