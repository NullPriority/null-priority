"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-205`` (``p2-b5-25``).

Cards covered:
1. Vision of Love (``70c96b50-ac2b-493d-bd15-fc66eb767111``)
   - ``You may sacrifice an artifact or discard a card. If you do, draw two cards.``

2. Widow's Bite (``39f2a632-30d2-4b35-9e7f-fef27713a4f7``)
   - ``Teamwork 3``
   - ``Choose one. If this spell was cast using teamwork, choose both instead.``
     - ``Target creature gains deathtouch until end of turn.``
     - ``Target creature gets -2/-2 until end of turn.``

Widow's Bite reuses :class:`TeamworkDeclaration` from
``quorune.rules.casting.additional_tap_costs`` (lazy-imported inside
functions) for CR 702.194 teamwork announcement and payment validation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

VISION_OF_LOVE_ORACLE_ID = "70c96b50-ac2b-493d-bd15-fc66eb767111"
VISION_OF_LOVE_NAME = "Vision of Love"
VISION_OF_LOVE_TEMPLATE_ID = "p2-b5-25-vision-of-love-v1"
VISION_OF_LOVE_OP = "p2_b5_25_vision_of_love"
VISION_OF_LOVE_SACRIFICE_OP = "p2_b5_25_vision_of_love_pay_artifact"
VISION_OF_LOVE_DISCARD_OP = "p2_b5_25_vision_of_love_pay_discard"
VISION_OF_LOVE_HANDLER_ID = "choice.p2_b5_25.vision_of_love.v1"
VISION_OF_LOVE_SACRIFICE_HANDLER_ID = "choice.p2_b5_25.vision_of_love_pay_artifact.v1"
VISION_OF_LOVE_DISCARD_HANDLER_ID = "choice.p2_b5_25.vision_of_love_pay_discard.v1"
VISION_OF_LOVE_CAPABILITY = "spell.vision_of_love.optional_sac_artifact_or_discard_draw_two"
VISION_OF_LOVE_EVENT = "p2.b5_25.vision_of_love.resolved"

VISION_OPTION_DECLINE = "decline"
VISION_OPTION_SACRIFICE_ARTIFACT = "sacrifice_artifact"
VISION_OPTION_DISCARD_CARD = "discard_card"

WIDOWS_BITE_ORACLE_ID = "39f2a632-30d2-4b35-9e7f-fef27713a4f7"
WIDOWS_BITE_NAME = "Widow's Bite"
WIDOWS_BITE_THRESHOLD = 3
WIDOWS_BITE_KEYWORD_TEMPLATE_ID = "p2-b5-25-widows-bite-keyword-v1"
WIDOWS_BITE_TEMPLATE_ID = "p2-b5-25-widows-bite-v1"
WIDOWS_BITE_DEATHTOUCH_TEMPLATE_ID = "p2-b5-25-widows-bite-deathtouch-v1"
WIDOWS_BITE_MINUS_TWO_TEMPLATE_ID = "p2-b5-25-widows-bite-minus-two-v1"
WIDOWS_BITE_KEYWORD_OP = "p2_b5_25_widows_bite_keyword"
WIDOWS_BITE_OP = "p2_b5_25_widows_bite"
WIDOWS_BITE_DEATHTOUCH_OP = "p2_b5_25_widows_bite_deathtouch"
WIDOWS_BITE_MINUS_TWO_OP = "p2_b5_25_widows_bite_minus_two"
WIDOWS_BITE_KEYWORD_HANDLER_ID = "choice.p2_b5_25.widows_bite_keyword.v1"
WIDOWS_BITE_HANDLER_ID = "choice.p2_b5_25.widows_bite.v1"
WIDOWS_BITE_DEATHTOUCH_HANDLER_ID = "choice.p2_b5_25.widows_bite_deathtouch.v1"
WIDOWS_BITE_MINUS_TWO_HANDLER_ID = "choice.p2_b5_25.widows_bite_minus_two.v1"
WIDOWS_BITE_CAPABILITY = "spell.widows_bite.modal_teamwork_choose_both"
WIDOWS_BITE_DEATHTOUCH_ANNOTATION = "p2_b5_25_widows_bite_deathtouch"
WIDOWS_BITE_MINUS_TWO_ANNOTATION = "p2_b5_25_widows_bite_minus_two"
WIDOWS_BITE_STATS_KEY = "p2_b5_25_widows_bite_riders"
WIDOWS_BITE_EVENT = "p2.b5_25.widows_bite.resolved"

WIDOWS_MODE_DEATHTOUCH = "deathtouch"
WIDOWS_MODE_MINUS_TWO = "minus_two"
WIDOWS_MODES: tuple[str, ...] = (WIDOWS_MODE_DEATHTOUCH, WIDOWS_MODE_MINUS_TWO)

TEAMWORK_KEYWORD_CAPABILITY = "keyword.teamwork.additional_tap_cost"

P2_B5_25_ORACLE_IDS: dict[str, str] = {
    VISION_OF_LOVE_NAME: VISION_OF_LOVE_ORACLE_ID,
    WIDOWS_BITE_NAME: WIDOWS_BITE_ORACLE_ID,
}

P2_B5_25_OPS: frozenset[str] = frozenset(
    {
        VISION_OF_LOVE_OP,
        VISION_OF_LOVE_SACRIFICE_OP,
        VISION_OF_LOVE_DISCARD_OP,
        WIDOWS_BITE_KEYWORD_OP,
        WIDOWS_BITE_OP,
        WIDOWS_BITE_DEATHTOUCH_OP,
        WIDOWS_BITE_MINUS_TWO_OP,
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


def _card_has_type(host_or_query: Any, card: Any, card_type: str) -> bool:
    if card is None:
        return False
    data = _effective_card_data(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    types, _subtypes, _supertypes = type_parts(type_line)
    return card_type in types


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    return _card_has_type(host_or_query, card, "creature")


def _card_is_artifact(host_or_query: Any, card: Any) -> bool:
    return _card_has_type(host_or_query, card, "artifact")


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


def _move_card_to_graveyard(sink: Any, card: Any, actor: str) -> None:
    """Move ``card`` to its owner's graveyard using ZoneTransitionOwner when available."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)

    if callable(getattr(sink, "move_card", None)):
        from ..rules.zone_transitions import ZoneTransitionOwner

        owner_helper = ZoneTransitionOwner(sink)
        owner_helper.move_card(oid, "graveyard", controller=owner)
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
        dest_player.zones.setdefault("graveyard", []).append(oid)
    card.zone = "graveyard"
    card.controller = owner
    card.tapped = False


def _draw_cards(sink: Any, seat: str, count: int) -> tuple[str, ...]:
    state = _resolve_state(sink)
    player = getattr(state, "players", {}).get(seat)
    if player is None or count <= 0:
        return ()
    drawn: list[str] = []
    library = player.zones.get("library", [])
    hand = player.zones.setdefault("hand", [])
    cards = getattr(state, "cards", {}) or {}
    for _ in range(count):
        if not library:
            break
        oid = library.pop(0)
        card = cards.get(oid)
        if card is not None:
            card.zone = "hand"
            card.controller = seat
            drawn.append(str(getattr(card, "ref", oid)))
        else:
            drawn.append(str(oid))
        hand.append(oid)
    return tuple(drawn)


# ---------------------------------------------------------------------------
# Public query & TeamworkDeclaration helpers
# ---------------------------------------------------------------------------

def legal_artifacts_controlled_by(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of all artifacts on the battlefield controlled by ``seat``."""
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
        if getattr(card, "controller", None) != seat:
            continue
        if _card_is_artifact(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_hand_card_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of all cards currently in ``seat``'s hand."""
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in player.zones.get("hand", ()):
        card = cards.get(oid)
        if card is not None:
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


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
class VisionOfLoveSacrificeArtifactIntent:
    source_ref: str
    controller: str
    artifact_ref: str
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class VisionOfLoveDiscardCardIntent:
    source_ref: str
    controller: str
    card_ref: str
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class WidowsBiteDeathtouchIntent:
    source_ref: str
    controller: str
    target_ref: str
    teamwork_threshold: int = WIDOWS_BITE_THRESHOLD
    used_teamwork: bool = False
    teamwork_refs: tuple[str, ...] = ()
    teamwork_already_paid: bool = False
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class WidowsBiteMinusTwoIntent:
    source_ref: str
    controller: str
    target_ref: str
    teamwork_threshold: int = WIDOWS_BITE_THRESHOLD
    used_teamwork: bool = False
    teamwork_refs: tuple[str, ...] = ()
    teamwork_already_paid: bool = False
    turn_sequence: int = 0


P2_B5_25_INTENT_TYPES = (
    VisionOfLoveSacrificeArtifactIntent,
    VisionOfLoveDiscardCardIntent,
    WidowsBiteDeathtouchIntent,
    WidowsBiteMinusTwoIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_25_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_25_OPS:
        return None
    controller = str(getattr(item, "controller", "") or raw_effect.get("player") or "")
    source_oid = str(getattr(item, "source_object_id", "") or "")
    state = _resolve_state(host)
    source_card = (getattr(state, "cards", None) or {}).get(source_oid)
    source_ref = str(getattr(source_card, "ref", "") or raw_effect.get("source_ref") or source_oid)
    turn_seq = _current_turn_sequence(host)

    if op == VISION_OF_LOVE_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "legal_artifact_refs": list(legal_artifacts_controlled_by(host, controller)),
            "legal_hand_refs": list(legal_hand_card_refs(host, controller)),
            "turn_sequence": turn_seq,
        }

    if op == VISION_OF_LOVE_SACRIFICE_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "legal_artifact_refs": list(legal_artifacts_controlled_by(host, controller)),
            "turn_sequence": turn_seq,
        }

    if op == VISION_OF_LOVE_DISCARD_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "legal_hand_refs": list(legal_hand_card_refs(host, controller)),
            "turn_sequence": turn_seq,
        }

    if op == WIDOWS_BITE_KEYWORD_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "threshold": int(raw_effect.get("threshold", WIDOWS_BITE_THRESHOLD)),
            "turn_sequence": turn_seq,
        }

    used_teamwork, teamwork_refs, already_paid = _extract_teamwork_context(
        item, raw_effect, WIDOWS_BITE_THRESHOLD
    )
    return {
        **dict(raw_effect),
        "op": op,
        "source_ref": source_ref,
        "controller": controller,
        "threshold": WIDOWS_BITE_THRESHOLD,
        "used_teamwork": used_teamwork,
        "teamwork_refs": list(teamwork_refs),
        "teamwork_already_paid": already_paid,
        "legal_creature_refs": list(legal_creatures_on_battlefield(host)),
        "legal_teamwork_refs": list(legal_teamwork_tap_candidates(host, controller, source_ref)),
        "turn_sequence": turn_seq,
    }


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _is_legal_battlefield_creature(sink: Any, card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    return _card_is_creature(sink, card)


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
    tapped_refs: list[str] = []
    if used_teamwork and not teamwork_already_paid and teamwork_refs:
        decl = build_teamwork_declaration(sink, actor, threshold, teamwork_refs)
        selected = validate_teamwork_payment(sink, actor, source_card, decl)
        for creature in selected:
            creature.tapped = True
            tapped_refs.append(str(creature.ref))
    return tapped_refs


def _execute_vision_sacrifice_artifact(
    sink: Any,
    intent: VisionOfLoveSacrificeArtifactIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    card = _card_by_object_id_or_ref(sink, intent.artifact_ref)
    paid = (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and getattr(card, "controller", None) == actor
        and _card_is_artifact(sink, card)
    )
    if not paid:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "option": VISION_OPTION_SACRIFICE_ARTIFACT,
            "artifact_ref": intent.artifact_ref,
            "paid": False,
            "drawn_refs": [],
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            VISION_OF_LOVE_EVENT,
            f"{VISION_OF_LOVE_NAME}: artifact sacrifice could not be paid",
            details,
        )
        return actor, details

    _move_card_to_graveyard(sink, card, actor)
    drawn_refs = _draw_cards(sink, actor, 2)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "option": VISION_OPTION_SACRIFICE_ARTIFACT,
        "artifact_ref": str(card.ref),
        "paid": True,
        "drawn_refs": list(drawn_refs),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        VISION_OF_LOVE_EVENT,
        f"{VISION_OF_LOVE_NAME}: sacrificed {card.ref} and drew {len(drawn_refs)} card(s)",
        details,
    )
    return actor, details


def _execute_vision_discard_card(
    sink: Any,
    intent: VisionOfLoveDiscardCardIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    card = _card_by_object_id_or_ref(sink, intent.card_ref)
    paid = (
        card is not None
        and getattr(card, "zone", None) == "hand"
        and getattr(card, "owner", None) == actor
    )
    if not paid:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "option": VISION_OPTION_DISCARD_CARD,
            "card_ref": intent.card_ref,
            "paid": False,
            "drawn_refs": [],
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            VISION_OF_LOVE_EVENT,
            f"{VISION_OF_LOVE_NAME}: discard could not be paid",
            details,
        )
        return actor, details

    _move_card_to_graveyard(sink, card, actor)
    drawn_refs = _draw_cards(sink, actor, 2)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "option": VISION_OPTION_DISCARD_CARD,
        "card_ref": str(card.ref),
        "paid": True,
        "drawn_refs": list(drawn_refs),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        VISION_OF_LOVE_EVENT,
        f"{VISION_OF_LOVE_NAME}: discarded {card.ref} and drew {len(drawn_refs)} card(s)",
        details,
    )
    return actor, details


def _execute_widows_bite_deathtouch(
    sink: Any,
    intent: WidowsBiteDeathtouchIntent,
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
            "mode": WIDOWS_MODE_DEATHTOUCH,
            "target_ref": intent.target_ref,
            "used_teamwork": intent.used_teamwork,
            "tapped_teamwork_refs": tapped_refs,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            WIDOWS_BITE_EVENT,
            f"{WIDOWS_BITE_NAME} (deathtouch): fizzled (target {intent.target_ref} is not a legal creature)",
            details,
        )
        return actor, details

    rider = {
        "kind": WIDOWS_BITE_DEATHTOUCH_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "power_delta": 0,
        "toughness_delta": 0,
        "granted_keywords": ["deathtouch"],
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, WIDOWS_BITE_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        **rider,
        "mode": WIDOWS_MODE_DEATHTOUCH,
        "used_teamwork": intent.used_teamwork,
        "tapped_teamwork_refs": tapped_refs,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        WIDOWS_BITE_EVENT,
        f"{WIDOWS_BITE_NAME}: gave {target.ref} deathtouch until end of turn",
        details,
    )
    return actor, details


def _execute_widows_bite_minus_two(
    sink: Any,
    intent: WidowsBiteMinusTwoIntent,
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
            "mode": WIDOWS_MODE_MINUS_TWO,
            "target_ref": intent.target_ref,
            "used_teamwork": intent.used_teamwork,
            "tapped_teamwork_refs": tapped_refs,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            WIDOWS_BITE_EVENT,
            f"{WIDOWS_BITE_NAME} (-2/-2): fizzled (target {intent.target_ref} is not a legal creature)",
            details,
        )
        return actor, details

    rider = {
        "kind": WIDOWS_BITE_MINUS_TWO_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "power_delta": -2,
        "toughness_delta": -2,
        "granted_keywords": [],
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, WIDOWS_BITE_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        **rider,
        "mode": WIDOWS_MODE_MINUS_TWO,
        "used_teamwork": intent.used_teamwork,
        "tapped_teamwork_refs": tapped_refs,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        WIDOWS_BITE_EVENT,
        f"{WIDOWS_BITE_NAME}: gave {target.ref} -2/-2 until end of turn",
        details,
    )
    return actor, details


def execute_p2_b5_25_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, VisionOfLoveSacrificeArtifactIntent):
        return _execute_vision_sacrifice_artifact(sink, intent)
    if isinstance(intent, VisionOfLoveDiscardCardIntent):
        return _execute_vision_discard_card(sink, intent)
    if isinstance(intent, WidowsBiteDeathtouchIntent):
        return _execute_widows_bite_deathtouch(sink, intent)
    if isinstance(intent, WidowsBiteMinusTwoIntent):
        return _execute_widows_bite_minus_two(sink, intent)
    raise TypeError(f"Unsupported p2_b5_25 intent: {type(intent).__name__}")
