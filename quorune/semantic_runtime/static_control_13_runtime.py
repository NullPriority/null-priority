"""Consolidated P2 Stage B runtime module: static_control_13_runtime.

Bundles: p2_b5_14_runtime, p2_b5_29_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_effective_card_data_0d486ff2 as _effective_card_data
from .semantic_runtime_helpers_03 import shared_card_is_creature_2def719e as _card_is_creature
from .semantic_runtime_helpers_02 import shared_numeric_power_3480fd76 as _numeric_power
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_ab9b1f3a as _ensure_stats_list
from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_290c0436 as _ensure_annotations_list
from .semantic_runtime_helpers_01 import shared_log_event_94dfe0c7 as _log_event


# === p2_b5_14_runtime ===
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


# === p2_b5_29_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

HYPERIONS_ATOMIC_VISION_ORACLE_ID = "e1e82283-01ec-447f-b0d4-5bd4619ab3d8"
HYPERIONS_ATOMIC_VISION_NAME = "Hyperion's Atomic Vision"
HYPERIONS_ATOMIC_VISION_BEHOLD_SUBTYPE = "Hero"
HYPERIONS_ATOMIC_VISION_SCRY_AMOUNT = 2
HYPERIONS_ATOMIC_VISION_BEHOLD_TEMPLATE_ID = "p2-b5-29-hyperions-atomic-vision-behold-v1"
HYPERIONS_ATOMIC_VISION_TEMPLATE_ID = "p2-b5-29-hyperions-atomic-vision-v1"
HYPERIONS_ATOMIC_VISION_BEHOLD_OP = "p2_b5_29_hyperions_atomic_vision_behold"
HYPERIONS_ATOMIC_VISION_OP = "p2_b5_29_hyperions_atomic_vision"
HYPERIONS_ATOMIC_VISION_BEHOLD_HANDLER_ID = "choice.p2_b5_29.hyperions_atomic_vision_behold.v1"
HYPERIONS_ATOMIC_VISION_HANDLER_ID = "choice.p2_b5_29.hyperions_atomic_vision.v1"
HYPERIONS_ATOMIC_VISION_BEHOLD_CAPABILITY = "casting.additional_cost.fixed_behold"
HYPERIONS_ATOMIC_VISION_CAPABILITY = "spell.hyperions_atomic_vision.destroy_tapped_conditional_scry"
HYPERIONS_ATOMIC_VISION_STATS_KEY = "p2_b5_29_hyperions_atomic_vision_riders"
HYPERIONS_ATOMIC_VISION_EVENT = "p2.b5_29.hyperions_atomic_vision.resolved"

MISTER_IMMORTAL_ORACLE_ID = "f016ad56-4f73-4091-a1c2-937782642ecb"
MISTER_IMMORTAL_NAME = "Mister Immortal"
MISTER_IMMORTAL_MANA_COST = "{2}{G}"
MISTER_IMMORTAL_SOURCE_ZONES: tuple[str, ...] = ("graveyard", "exile")
MISTER_IMMORTAL_RETURN_TEMPLATE_ID = "p2-b5-29-mister-immortal-return-v1"
MISTER_IMMORTAL_RETURN_OP = "p2_b5_29_mister_immortal_return"
MISTER_IMMORTAL_RETURN_HANDLER_ID = "choice.p2_b5_29.mister_immortal_return.v1"
MISTER_IMMORTAL_RETURN_CAPABILITY = "activated.mister_immortal.return_from_graveyard_or_exile_tapped"
MISTER_IMMORTAL_STATS_KEY = "p2_b5_29_mister_immortal_riders"
MISTER_IMMORTAL_RETURN_EVENT = "p2.b5_29.mister_immortal.returned"

P2_B5_29_ORACLE_IDS: dict[str, str] = {
    HYPERIONS_ATOMIC_VISION_NAME: HYPERIONS_ATOMIC_VISION_ORACLE_ID,
    MISTER_IMMORTAL_NAME: MISTER_IMMORTAL_ORACLE_ID,
}

P2_B5_29_OPS: frozenset[str] = frozenset(
    {
        HYPERIONS_ATOMIC_VISION_BEHOLD_OP,
        HYPERIONS_ATOMIC_VISION_OP,
        MISTER_IMMORTAL_RETURN_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------













def _card_has_subtype(host_or_query: Any, card: Any, subtype: str) -> bool:
    if card is None:
        return False
    data = _effective_card_data(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    _types, subtypes, _supertypes = type_parts(type_line)
    return subtype.casefold() in {s.casefold() for s in subtypes}


def _card_has_indestructible(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    data = _effective_card_data(host_or_query, card)
    kws = {str(k).casefold() for k in (data.get("keywords") or ())}
    if "indestructible" in kws:
        return True
    state = _resolve_state(host_or_query)
    target_oid = str(getattr(card, "object_id", "") or "")
    target_ref = str(getattr(card, "ref", "") or "")
    for ann in (getattr(state, "annotations", None) or ()):
        if not isinstance(ann, Mapping):
            continue
        if ann.get("target_object_id") == target_oid or ann.get("target_ref") == target_ref:
            granted = {str(k).casefold() for k in (ann.get("granted_keywords") or ())}
            if "indestructible" in granted:
                return True
    return False








def _move_card_zone(
    sink: Any,
    object_id: str,
    destination: str,
    *,
    controller: str | None = None,
    tapped: bool | None = None,
) -> bool:
    """Move ``object_id`` to ``destination`` via engine/ZoneTransitionOwner when
    available, falling back to direct zone mutation on lightweight test sinks."""
    state = _resolve_state(sink)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(object_id)
    if card is None:
        return False

    engine_move = getattr(sink, "move_card", None)
    if callable(engine_move):
        kwargs: dict[str, Any] = {}
        if controller is not None:
            kwargs["controller"] = controller
        if tapped is not None:
            kwargs["tapped"] = tapped
        try:
            engine_move(object_id, destination, **kwargs)
            return True
        except TypeError:
            pass

    if getattr(sink, "state", None) is not None and hasattr(sink, "_record_zone_change"):
        try:
            from ..zone_transitions import ZoneTransitionOwner

            owner_helper = ZoneTransitionOwner(sink)
            owner_helper.move_card(
                object_id,
                destination,
                controller=controller,
                tapped=tapped,
            )
            return True
        except Exception:
            pass

    # Lightweight test sink fallback.
    players = getattr(state, "players", {}) or {}
    for pstate in players.values():
        zones = getattr(pstate, "zones", {}) or {}
        for zlist in zones.values():
            if isinstance(zlist, list) and object_id in zlist:
                zlist.remove(object_id)

    dest_seat = controller or str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")
    dest_player = players.get(dest_seat)
    if dest_player is not None:
        dest_player.zones.setdefault(destination, []).append(object_id)
    card.zone = destination
    if controller is not None:
        card.controller = controller
    elif destination == "graveyard":
        card.controller = getattr(card, "owner", card.controller)
    if tapped is not None:
        card.tapped = tapped
    elif destination == "graveyard":
        card.tapped = False
    return True


def _apply_scry(
    sink: Any,
    seat: str,
    amount: int,
    top_order: Sequence[str] = (),
    bottom_refs: Sequence[str] = (),
) -> tuple[list[str], list[str]]:
    """Apply scry ``amount`` for ``seat`` returning ``(top_refs, bottom_refs)``."""
    state = _resolve_state(sink)
    player = getattr(state, "players", {}).get(seat)
    if player is None or amount <= 0:
        return [], []
    library = player.zones.setdefault("library", [])
    if not library:
        return [], []
    cards = getattr(state, "cards", None) or {}
    count = min(amount, len(library))
    looked_ids = list(library[:count])
    remaining = list(library[count:])

    ref_to_oid = {
        str(getattr(cards.get(oid), "ref", oid)): oid for oid in looked_ids
    }
    oid_set = set(looked_ids)

    bottom_ids: list[str] = []
    for raw in bottom_refs:
        oid = raw if raw in oid_set else ref_to_oid.get(str(raw))
        if oid and oid not in bottom_ids:
            bottom_ids.append(oid)

    top_ids: list[str] = []
    for raw in top_order:
        oid = raw if raw in oid_set else ref_to_oid.get(str(raw))
        if oid and oid not in bottom_ids and oid not in top_ids:
            top_ids.append(oid)

    # Preserve original order for any unmentioned looked-at cards on top.
    for oid in looked_ids:
        if oid not in bottom_ids and oid not in top_ids:
            top_ids.append(oid)

    library[:] = top_ids + remaining + bottom_ids
    top_out = [str(getattr(cards.get(oid), "ref", oid)) for oid in top_ids]
    bottom_out = [str(getattr(cards.get(oid), "ref", oid)) for oid in bottom_ids]
    return top_out, bottom_out


# ---------------------------------------------------------------------------
# Public Behold & query helpers (lazy-import quorune.rules.behold_additional_cost)
# ---------------------------------------------------------------------------

def build_hero_behold_cost(subtype: str = HYPERIONS_ATOMIC_VISION_BEHOLD_SUBTYPE) -> Any:
    """Construct a :class:`FixedBeholdAdditionalCost` via lazy import."""
    from ..creature_subtypes import canonical_creature_subtype
    from ..rules.behold_additional_cost import FixedBeholdAdditionalCost

    canonical = canonical_creature_subtype(subtype) or subtype.casefold()
    return FixedBeholdAdditionalCost(subtype=canonical)


def legal_behold_hero_candidates(
    host_or_query: Any,
    seat: str,
    subtype: str = HYPERIONS_ATOMIC_VISION_BEHOLD_SUBTYPE,
) -> tuple[str, ...]:
    """Return sorted refs of Heroes ``seat`` controls on battlefield or has in hand."""
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for zone in ("battlefield", "hand"):
        for oid in player.zones.get(zone, ()):
            card = cards.get(oid)
            if card is None:
                continue
            if zone == "battlefield" and getattr(card, "controller", None) != seat:
                continue
            if _card_has_subtype(host_or_query, card, subtype):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_tapped_creatures_on_battlefield(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all tapped creatures currently on any battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is None:
                continue
            if not bool(getattr(card, "tapped", False)):
                continue
            if _card_is_creature(host_or_query, card):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def _extract_behold_context(item: Any, raw_effect: Mapping[str, Any]) -> tuple[bool, str]:
    """Read ``(hero_beheld, beheld_ref)`` from stack item context or raw effect."""
    ctx = getattr(item, "context", None) if item is not None else None
    sources: list[Mapping[str, Any]] = [raw_effect]
    if isinstance(ctx, Mapping):
        sources.append(ctx)

    hero_beheld = False
    beheld_ref = ""
    for src in sources:
        if "hero_beheld" in src:
            hero_beheld = bool(src["hero_beheld"])
        if src.get("beheld_ref"):
            beheld_ref = str(src["beheld_ref"])
            hero_beheld = True
        if "behold_declaration" in src and src["behold_declaration"]:
            decl = src["behold_declaration"]
            if isinstance(decl, Mapping) and decl.get("beheld"):
                hero_beheld = True
                if decl.get("ref"):
                    beheld_ref = str(decl["ref"])
    return hero_beheld, beheld_ref


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HyperionsAtomicVisionIntent:
    source_ref: str
    controller: str
    target_ref: str
    hero_beheld: bool = False
    beheld_ref: str = ""
    scry_amount: int = HYPERIONS_ATOMIC_VISION_SCRY_AMOUNT
    scry_top_order: tuple[str, ...] = ()
    scry_bottom_refs: tuple[str, ...] = ()
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class MisterImmortalReturnIntent:
    source_ref: str
    source_object_id: str
    controller: str
    from_zone: str
    enter_tapped: bool = True
    turn_sequence: int = 0


P2_B5_29_INTENT_TYPES = (
    HyperionsAtomicVisionIntent,
    MisterImmortalReturnIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_29_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_29_OPS:
        return None
    controller = str(getattr(item, "controller", "") or raw_effect.get("player") or "")
    source_oid = str(getattr(item, "source_object_id", "") or "")
    state = _resolve_state(host)
    source_card = (getattr(state, "cards", None) or {}).get(source_oid)
    source_ref = str(getattr(source_card, "ref", "") or raw_effect.get("source_ref") or source_oid)
    turn_seq = _current_turn_sequence(host)

    if op == HYPERIONS_ATOMIC_VISION_BEHOLD_OP:
        subtype = str(raw_effect.get("behold_subtype") or HYPERIONS_ATOMIC_VISION_BEHOLD_SUBTYPE)
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "behold_subtype": subtype,
            "legal_behold_refs": list(legal_behold_hero_candidates(host, controller, subtype)),
            "turn_sequence": turn_seq,
        }

    if op == HYPERIONS_ATOMIC_VISION_OP:
        subtype = str(raw_effect.get("behold_subtype") or HYPERIONS_ATOMIC_VISION_BEHOLD_SUBTYPE)
        hero_beheld, beheld_ref = _extract_behold_context(item, raw_effect)
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "behold_subtype": subtype,
            "scry_amount": int(raw_effect.get("scry_amount", HYPERIONS_ATOMIC_VISION_SCRY_AMOUNT)),
            "hero_beheld": hero_beheld,
            "beheld_ref": beheld_ref,
            "legal_tapped_creature_refs": list(legal_tapped_creatures_on_battlefield(host)),
            "legal_behold_refs": list(legal_behold_hero_candidates(host, controller, subtype)),
            "turn_sequence": turn_seq,
        }

    if op == MISTER_IMMORTAL_RETURN_OP:
        from_zone = str(getattr(source_card, "zone", "") or raw_effect.get("from_zone") or "")
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "source_object_id": source_oid,
            "controller": controller,
            "from_zone": from_zone,
            "enter_tapped": bool(raw_effect.get("enter_tapped", True)),
            "turn_sequence": turn_seq,
        }

    return None


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_hyperions_atomic_vision(
    sink: Any,
    intent: HyperionsAtomicVisionIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller

    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    target_legal = (
        target is not None
        and getattr(target, "zone", None) == "battlefield"
        and bool(getattr(target, "tapped", False))
        and _card_is_creature(sink, target)
    )
    if not target_legal:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "destroyed": False,
            "indestructible_prevented": False,
            "hero_beheld": intent.hero_beheld,
            "beheld_ref": intent.beheld_ref,
            "scry_top_refs": [],
            "scry_bottom_refs": [],
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            HYPERIONS_ATOMIC_VISION_EVENT,
            f"{HYPERIONS_ATOMIC_VISION_NAME}: fizzled (target {intent.target_ref} is not a legal tapped creature)",
            details,
        )
        return actor, details

    # Validate optional behold descriptor via lazy import.
    if intent.hero_beheld:
        _ = build_hero_behold_cost(HYPERIONS_ATOMIC_VISION_BEHOLD_SUBTYPE)

    indestructible = _card_has_indestructible(sink, target)
    destroyed = False
    if not indestructible:
        owner = str(getattr(target, "owner", "") or getattr(target, "controller", "") or "")
        destroyed = _move_card_zone(
            sink,
            str(target.object_id),
            "graveyard",
            controller=owner,
            tapped=False,
        )

    scry_top: list[str] = []
    scry_bottom: list[str] = []
    if intent.hero_beheld and intent.scry_amount > 0:
        scry_top, scry_bottom = _apply_scry(
            sink,
            actor,
            intent.scry_amount,
            top_order=intent.scry_top_order,
            bottom_refs=intent.scry_bottom_refs,
        )

    rider = {
        "kind": "p2_b5_29_hyperions_atomic_vision",
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "destroyed": destroyed,
        "indestructible_prevented": indestructible,
        "hero_beheld": intent.hero_beheld,
        "beheld_ref": intent.beheld_ref,
        "scry_top_refs": scry_top,
        "scry_bottom_refs": scry_bottom,
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, HYPERIONS_ATOMIC_VISION_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    _log_event(
        sink,
        actor,
        HYPERIONS_ATOMIC_VISION_EVENT,
        f"{HYPERIONS_ATOMIC_VISION_NAME}: "
        + ("destroyed " if destroyed else "could not destroy (indestructible) ")
        + f"{target.ref}"
        + (f"; scried {intent.scry_amount}" if intent.hero_beheld else ""),
        rider,
    )
    return actor, rider


def _execute_mister_immortal_return(
    sink: Any,
    intent: MisterImmortalReturnIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    card = _card_by_object_id_or_ref(sink, intent.source_object_id) or _card_by_object_id_or_ref(
        sink, intent.source_ref
    )

    if card is None:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": intent.source_object_id,
            "controller": actor,
            "from_zone": intent.from_zone,
            "returned": False,
            "tapped": False,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            MISTER_IMMORTAL_RETURN_EVENT,
            f"{MISTER_IMMORTAL_NAME}: fizzled (card not found)",
            details,
        )
        return actor, details

    current_zone = str(getattr(card, "zone", "") or "")
    owner = str(getattr(card, "owner", "") or "")
    if current_zone not in MISTER_IMMORTAL_SOURCE_ZONES or (
        current_zone == "graveyard" and owner and owner != actor
    ):
        details = {
            "source_ref": str(getattr(card, "ref", intent.source_ref)),
            "source_object_id": str(getattr(card, "object_id", intent.source_object_id)),
            "controller": actor,
            "from_zone": current_zone,
            "returned": False,
            "tapped": False,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            MISTER_IMMORTAL_RETURN_EVENT,
            f"{MISTER_IMMORTAL_NAME}: fizzled (not in your graveyard or exile; zone={current_zone})",
            details,
        )
        return actor, details

    if intent.from_zone and intent.from_zone != current_zone:
        # CR 400.7: card changed zones since activation.
        details = {
            "source_ref": str(getattr(card, "ref", intent.source_ref)),
            "source_object_id": str(getattr(card, "object_id", intent.source_object_id)),
            "controller": actor,
            "from_zone": current_zone,
            "expected_zone": intent.from_zone,
            "returned": False,
            "tapped": False,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            MISTER_IMMORTAL_RETURN_EVENT,
            f"{MISTER_IMMORTAL_NAME}: fizzled (CR 400.7 zone mismatch: expected {intent.from_zone}, found {current_zone})",
            details,
        )
        return actor, details

    returned = _move_card_zone(
        sink,
        str(card.object_id),
        "battlefield",
        controller=actor,
        tapped=intent.enter_tapped,
    )
    rider = {
        "kind": "p2_b5_29_mister_immortal_return",
        "source_ref": str(getattr(card, "ref", intent.source_ref)),
        "source_object_id": str(getattr(card, "object_id", intent.source_object_id)),
        "controller": actor,
        "from_zone": current_zone,
        "returned": returned,
        "tapped": bool(getattr(card, "tapped", False)) if returned else False,
        "fizzled": not returned,
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, MISTER_IMMORTAL_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    _log_event(
        sink,
        actor,
        MISTER_IMMORTAL_RETURN_EVENT,
        f"{MISTER_IMMORTAL_NAME}: returned from {current_zone} to battlefield tapped",
        rider,
    )
    return actor, rider


def execute_p2_b5_29_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, HyperionsAtomicVisionIntent):
        return _execute_hyperions_atomic_vision(sink, intent)
    if isinstance(intent, MisterImmortalReturnIntent):
        return _execute_mister_immortal_return(sink, intent)
    raise TypeError(f"Unsupported p2_b5_29 intent: {type(intent).__name__}")
