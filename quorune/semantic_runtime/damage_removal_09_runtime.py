"""Consolidated P2 Stage B runtime module: damage_removal_09_runtime.

Bundles: p2_b6_59_runtime, p2_b7_08_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..entity_models import CardInstance
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_6554e55c as _current_turn_sequence
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_f4d5c2a5 as _ensure_stats_list
from .semantic_runtime_helpers_01 import shared_log_event_94dfe0c7 as _log_event
from .semantic_runtime_helpers_02 import shared_card_by_ref_a5850602 as _card_by_ref
from .semantic_runtime_helpers_01 import shared_card_type_line_774c7385 as _card_type_line
from .semantic_runtime_helpers_03 import shared_card_type_parts_ab100d0e as _card_type_parts
from ..rules.die_roll_occurrence import plan_fixed_die_roll, publish_roll_event
from ..rules.random_selection import log_numeric_result


# === p2_b6_59_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

KAMIS_FLARE_NAME = "Kami's Flare"
KAMIS_FLARE_TEMPLATE_ID = "p2-b6-59-kamis-flare-v1"
KAMIS_FLARE_OP = "p2_b6_59_kamis_flare"
KAMIS_FLARE_HANDLER_ID = "choice.p2_b6_59.kamis_flare.v1"
KAMIS_FLARE_CAPABILITY = "spell.kamis_flare.damage_plus_modified_bonus"
KAMIS_FLARE_EVENT = "p2.b6_59.kamis_flare.resolved"
KAMIS_FLARE_STATS_KEY = "p2_b6_59_kamis_flare_records"
KAMIS_FLARE_PERMANENT_DAMAGE = 3
KAMIS_FLARE_CONTROLLER_DAMAGE = 2

OLD_RUTSTEIN_NAME = "Old Rutstein"
OLD_RUTSTEIN_TEMPLATE_ID = "p2-b6-59-old-rutstein-v1"
OLD_RUTSTEIN_OP = "p2_b6_59_old_rutstein"
OLD_RUTSTEIN_HANDLER_ID = "choice.p2_b6_59.old_rutstein.v1"
OLD_RUTSTEIN_CAPABILITY = "trigger.old_rutstein.etb_upkeep_mill_create_token"
OLD_RUTSTEIN_EVENT = "p2.b6_59.old_rutstein.resolved"
OLD_RUTSTEIN_STATS_KEY = "p2_b6_59_old_rutstein_records"
OLD_RUTSTEIN_TOKEN_SEQ_KEY = "p2_b6_59_old_rutstein_token_seq"

P2_B6_59_OPS: frozenset[str] = frozenset({KAMIS_FLARE_OP, OLD_RUTSTEIN_OP})

_TOKEN_SPECS: dict[str, dict[str, Any]] = {
    "treasure": {
        "printed_name": "Treasure",
        "type_line": "Token Artifact — Treasure",
        "colors": [],
        "power": None,
        "toughness": None,
    },
    "insect": {
        "printed_name": "Insect",
        "type_line": "Token Creature — Insect",
        "colors": ["G"],
        "power": "1",
        "toughness": "1",
    },
    "blood": {
        "printed_name": "Blood",
        "type_line": "Token Artifact — Blood",
        "colors": [],
        "power": None,
        "toughness": None,
    },
}


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------















def _card_has_counters(card: Any) -> bool:
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        for val in counters.values():
            if isinstance(val, int) and not isinstance(val, bool) and val > 0:
                return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_counters = annotations.get("counters")
        if isinstance(ann_counters, Mapping):
            for val in ann_counters.values():
                if isinstance(val, int) and not isinstance(val, bool) and val > 0:
                    return True
    return False


def _is_creature_modified(host_or_query: Any, card: Any, controller: str) -> bool:
    """Evaluate CR 700.9 modified status for a battlefield creature.

    - Any counter on the creature -> modified.
    - Any Equipment attached (regardless of controller) -> modified.
    - An Aura attached ONLY if controlled by ``controller`` -> modified.
    """
    if _card_has_counters(card):
        return True
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    target_oid = str(getattr(card, "object_id", "") or "")
    target_ref = str(getattr(card, "ref", "") or "")
    for other in cards.values():
        if getattr(other, "zone", None) != "battlefield":
            continue
        if other is card:
            continue
        attached_to = getattr(other, "attached_to", None)
        if attached_to is None:
            ann = getattr(other, "annotations", None)
            if isinstance(ann, Mapping):
                attached_to = ann.get("attached_to")
        if attached_to is None:
            continue
        if str(attached_to) not in (target_oid, target_ref):
            continue
        _types, subtypes, _supertypes = _card_type_parts(host_or_query, other)
        if "equipment" in subtypes:
            return True
        if "aura" in subtypes and str(getattr(other, "controller", "")) == controller:
            return True
    return False


def controller_controls_modified_creature(host_or_query: Any, controller: str) -> bool:
    """Return True if ``controller`` controls at least one modified creature (CR 700.9)."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "")) != controller:
            continue
        types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
        if "creature" not in types:
            continue
        if _is_creature_modified(host_or_query, card, controller):
            return True
    return False


def _is_creature_or_planeswalker(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" in types or "planeswalker" in types


def _legal_kamis_flare_target_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return refs for all creatures and planeswalkers on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if _is_creature_or_planeswalker(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(refs)


def _apply_damage_to_permanent(host_or_query: Any, card: Any, amount: int) -> None:
    if amount <= 0:
        return
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    if "creature" in types:
        current = getattr(card, "marked_damage", 0)
        if not isinstance(current, int) or isinstance(current, bool):
            current = 0
        card.marked_damage = current + amount
    if "planeswalker" in types:
        counters = getattr(card, "counters", None)
        if isinstance(counters, dict):
            loyalty = counters.get("loyalty", 0)
            if isinstance(loyalty, int) and not isinstance(loyalty, bool):
                counters["loyalty"] = max(0, loyalty - amount)


def _next_token_seq(pstate: Any) -> int:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    seq = stats.get(OLD_RUTSTEIN_TOKEN_SEQ_KEY, 0)
    if not isinstance(seq, int) or isinstance(seq, bool):
        seq = 0
    seq += 1
    stats[OLD_RUTSTEIN_TOKEN_SEQ_KEY] = seq
    return seq


def _create_rutstein_token(sink: Any, controller: str, token_kind: str) -> str:
    spec = _TOKEN_SPECS[token_kind]
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ""
    seq = _next_token_seq(pstate)
    turn_seq = _current_turn_sequence(sink)
    object_id = f"token-p2-b6-59-{controller}-{token_kind}-{seq}"
    ref = f"ref:{object_id}"
    annotations: dict[str, Any] = {
        "type_line": spec["type_line"],
        "colors": list(spec["colors"]),
        "token_kind": token_kind,
        "created_by": OLD_RUTSTEIN_NAME,
    }
    if spec["power"] is not None:
        annotations["power"] = spec["power"]
    if spec["toughness"] is not None:
        annotations["toughness"] = spec["toughness"]
    token = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=f"token:{token_kind}",
        printed_name=spec["printed_name"],
        marked_damage=0,
        annotations=annotations,
        zone="battlefield",
        owner=controller,
        controller=controller,
        is_token=True,
        entered_battlefield_turn_sequence=turn_seq,
    )
    cards = getattr(state, "cards", None)
    if isinstance(cards, dict):
        cards[object_id] = token
    zones = getattr(pstate, "zones", None)
    if isinstance(zones, dict):
        battlefield = zones.get("battlefield")
        if not isinstance(battlefield, list):
            battlefield = []
            zones["battlefield"] = battlefield
        battlefield.append(object_id)
    return ref


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class KamisFlareResolveIntent:
    controller: str
    source_ref: str
    target_ref: str


@dataclass(frozen=True)
class OldRutsteinMillIntent:
    controller: str
    source_ref: str
    source_object_id: str


P2_B6_59_INTENT_TYPES: tuple[type, ...] = (
    KamisFlareResolveIntent,
    OldRutsteinMillIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_kamis_flare_resolve(
    sink: Any,
    intent: KamisFlareResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    target = _card_by_ref(sink, intent.target_ref)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_ref": intent.target_ref,
        "target_controller": None,
        "permanent_damage": 0,
        "controller_damage": 0,
        "modified_bonus": False,
    }
    if (
        target is None
        or getattr(target, "zone", None) != "battlefield"
        or not _is_creature_or_planeswalker(sink, target)
    ):
        if pstate is not None:
            _ensure_stats_list(pstate, KAMIS_FLARE_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            KAMIS_FLARE_EVENT,
            f"{KAMIS_FLARE_NAME}: target {intent.target_ref} is no longer legal",
            details,
        )
        return intent.controller, details

    _apply_damage_to_permanent(sink, target, KAMIS_FLARE_PERMANENT_DAMAGE)
    details["permanent_damage"] = KAMIS_FLARE_PERMANENT_DAMAGE
    target_controller = str(getattr(target, "controller", "") or "")
    details["target_controller"] = target_controller

    has_modified = controller_controls_modified_creature(sink, intent.controller)
    details["modified_bonus"] = has_modified
    if has_modified and target_controller:
        target_pstate = players.get(target_controller)
        if target_pstate is not None and hasattr(target_pstate, "life"):
            target_pstate.life -= KAMIS_FLARE_CONTROLLER_DAMAGE
            details["controller_damage"] = KAMIS_FLARE_CONTROLLER_DAMAGE

    if pstate is not None:
        _ensure_stats_list(pstate, KAMIS_FLARE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        KAMIS_FLARE_EVENT,
        f"{KAMIS_FLARE_NAME}: dealt {details['permanent_damage']} to {intent.target_ref}"
        + (
            f" and {details['controller_damage']} to {target_controller}"
            if details["controller_damage"]
            else ""
        ),
        details,
    )
    return intent.controller, details


def _execute_old_rutstein_mill(
    sink: Any,
    intent: OldRutsteinMillIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "controller": intent.controller,
        "milled_ref": None,
        "milled_name": None,
        "milled_types": [],
        "created_tokens": [],
        "created_token_refs": [],
    }
    if pstate is None:
        return intent.controller, details
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return intent.controller, details
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        _ensure_stats_list(pstate, OLD_RUTSTEIN_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            OLD_RUTSTEIN_EVENT,
            f"{OLD_RUTSTEIN_NAME}: library empty, milled 0 card(s)",
            details,
        )
        return intent.controller, details

    cards = getattr(state, "cards", None) or {}
    milled_oid = library[-1]
    milled_card = cards.get(milled_oid)

    # Move milled card from library to graveyard using ZoneTransitionOwner when available.
    used_owner = False
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        try:
            owner = ZoneTransitionOwner(sink)
            owner.move_card(milled_oid, "graveyard")
            used_owner = True
        except Exception:
            used_owner = False
    if not used_owner:
        library.pop()
        graveyard = zones.get("graveyard")
        if not isinstance(graveyard, list):
            graveyard = []
            zones["graveyard"] = graveyard
        graveyard.append(milled_oid)
        if milled_card is not None:
            milled_card.zone = "graveyard"
            milled_card.controller = getattr(milled_card, "owner", intent.controller)

    if milled_card is not None:
        types, _subtypes, _supertypes = _card_type_parts(sink, milled_card)
        is_land = "land" in types
        is_creature = "creature" in types
        details["milled_ref"] = str(getattr(milled_card, "ref", ""))
        details["milled_name"] = str(getattr(milled_card, "printed_name", "") or "")
        details["milled_types"] = sorted(types)

        created_tokens: list[str] = []
        created_token_refs: list[str] = []
        if is_land:
            created_tokens.append("treasure")
            created_token_refs.append(_create_rutstein_token(sink, intent.controller, "treasure"))
        if is_creature:
            created_tokens.append("insect")
            created_token_refs.append(_create_rutstein_token(sink, intent.controller, "insect"))
        if not is_land and not is_creature:
            created_tokens.append("blood")
            created_token_refs.append(_create_rutstein_token(sink, intent.controller, "blood"))
        details["created_tokens"] = created_tokens
        details["created_token_refs"] = [r for r in created_token_refs if r]

    _ensure_stats_list(pstate, OLD_RUTSTEIN_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        OLD_RUTSTEIN_EVENT,
        f"{OLD_RUTSTEIN_NAME}: milled {details['milled_name'] or details['milled_ref']}, "
        f"created {details['created_tokens']}",
        details,
    )
    return intent.controller, details


def execute_p2_b6_59_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, KamisFlareResolveIntent):
        return _execute_kamis_flare_resolve(sink, intent)
    if isinstance(intent, OldRutsteinMillIntent):
        return _execute_old_rutstein_mill(sink, intent)
    raise TypeError(f"Unsupported p2_b6_59 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_59_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_59_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if source_object_id:
        bound["source_object_id"] = source_object_id
    return bound


# === p2_b7_08_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CLOSING_STATEMENT_NAME = "Closing Statement"
CLOSING_STATEMENT_TEMPLATE_ID = "p2-b7-08-closing-statement-v1"
CLOSING_STATEMENT_COST_TEMPLATE_ID = "p2-b7-08-closing-statement-cost-v1"
CLOSING_STATEMENT_OP = "p2_b7_08_closing_statement"
CLOSING_STATEMENT_COST_OP = "p2_b7_08_closing_statement_cost_reduction"
CLOSING_STATEMENT_HANDLER_ID = "choice.p2_b7_08.closing_statement.v1"
CLOSING_STATEMENT_CAPABILITY = "spell.closing_statement.end_step_cost_reduction_destroy_counter"
CLOSING_STATEMENT_EVENT = "p2.b7_08.closing_statement.resolved"
CLOSING_STATEMENT_STATS_KEY = "p2_b7_08_closing_statement_records"
CLOSING_STATEMENT_BASE_COST: dict[str, int] = {"generic": 3, "W": 1, "B": 1}
CLOSING_STATEMENT_END_STEP_REDUCTION = 2

CONTACT_OTHER_PLANE_NAME = "Contact Other Plane"
CONTACT_OTHER_PLANE_TEMPLATE_ID = "p2-b7-08-contact-other-plane-v1"
CONTACT_OTHER_PLANE_OP = "p2_b7_08_contact_other_plane"
CONTACT_OTHER_PLANE_HANDLER_ID = "choice.p2_b7_08.contact_other_plane.v1"
CONTACT_OTHER_PLANE_CAPABILITY = "spell.contact_other_plane.d20_scry_draw_table"
CONTACT_OTHER_PLANE_EVENT = "p2.b7_08.contact_other_plane.resolved"
CONTACT_OTHER_PLANE_STATS_KEY = "p2_b7_08_contact_other_plane_records"
CONTACT_OTHER_PLANE_DIE_SIDES = 20

P2_B7_08_OPS: frozenset[str] = frozenset({
    CLOSING_STATEMENT_OP,
    CLOSING_STATEMENT_COST_OP,
    CONTACT_OTHER_PLANE_OP,
})

_END_STEP_NAMES: frozenset[str] = frozenset({"end", "end_step", "ending"})


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------















def _card_has_indestructible(host_or_query: Any, card: Any) -> bool:
    keywords = getattr(card, "keywords", None)
    if isinstance(keywords, (set, frozenset, list, tuple)):
        if any(str(k).strip().lower() == "indestructible" for k in keywords):
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("indestructible") is True:
            return True
        ann_kw = annotations.get("keywords")
        if isinstance(ann_kw, (set, frozenset, list, tuple)):
            if any(str(k).strip().lower() == "indestructible" for k in ann_kw):
                return True
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        engine = getattr(host_or_query, "engine", None)
        card_db = getattr(engine, "card_db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if card_db is not None and oracle_id:
        lookup = getattr(card_db, "by_oracle_id", None)
        if callable(lookup):
            entry = lookup(str(oracle_id))
            if entry is not None:
                entry_kw = getattr(entry, "keywords", None)
                if isinstance(entry_kw, (set, frozenset, list, tuple)):
                    if any(str(k).strip().lower() == "indestructible" for k in entry_kw):
                        return True
                oracle_text = getattr(entry, "oracle_text", None) or ""
                if isinstance(oracle_text, str):
                    for line in oracle_text.splitlines():
                        cleaned = line.split("(", 1)[0].strip().lower()
                        if cleaned == "indestructible" or cleaned.startswith("indestructible,"):
                            return True
    return False


def _move_card_to_graveyard(sink: Any, card: Any, fallback_owner: str) -> None:
    oid = str(getattr(card, "object_id", ""))
    owner_seat = str(getattr(card, "owner", fallback_owner) or fallback_owner)
    used_owner = False
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        try:
            ZoneTransitionOwner(sink).move_card(oid, "graveyard")
            used_owner = True
        except Exception:
            used_owner = False
    if not used_owner:
        state = _resolve_state(sink)
        players = getattr(state, "players", None) or {}
        old_zone = getattr(card, "zone", None)
        old_controller = getattr(card, "controller", owner_seat)
        if old_zone and old_controller in players:
            old_list = players[old_controller].zones.get(old_zone)
            if isinstance(old_list, list) and oid in old_list:
                old_list.remove(oid)
        if old_zone and owner_seat in players and owner_seat != old_controller:
            old_list = players[owner_seat].zones.get(old_zone)
            if isinstance(old_list, list) and oid in old_list:
                old_list.remove(oid)
        if owner_seat in players:
            gy = players[owner_seat].zones.get("graveyard")
            if not isinstance(gy, list):
                gy = []
                players[owner_seat].zones["graveyard"] = gy
            if oid not in gy:
                gy.append(oid)
        card.zone = "graveyard"
        card.controller = owner_seat


def _add_plus_one_counter(card: Any, count: int = 1) -> int:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = {}
        card.counters = counters
    new_val = int(counters.get("+1/+1", 0)) + count
    counters["+1/+1"] = new_val
    return new_val


# ---------------------------------------------------------------------------
# Closing Statement helpers & cost reduction
# ---------------------------------------------------------------------------

def is_controllers_end_step(
    host_or_query: Any,
    controller: str,
    context: Mapping[str, Any] | None = None,
) -> bool:
    """Return True iff the current game state is inside ``controller``'s end step."""
    if isinstance(context, Mapping):
        ctx_active = context.get("active_seat") or context.get("turn_player")
        ctx_step = context.get("step") or context.get("phase")
        if ctx_active is not None and ctx_step is not None:
            return (
                str(ctx_active) == controller
                and str(ctx_step).strip().lower() in _END_STEP_NAMES
            )
    state = _resolve_state(host_or_query)
    turn = getattr(state, "current_turn", None)
    if turn is not None:
        active = (
            getattr(turn, "active_seat", None)
            or getattr(turn, "active_player", None)
            or getattr(turn, "player", None)
        )
        step = getattr(turn, "step", None) or getattr(turn, "phase", None)
        step_str = str(getattr(step, "value", step) or "").strip().lower()
        if active is not None and step_str:
            return str(active) == controller and step_str in _END_STEP_NAMES
    active = getattr(state, "active_seat", None) or getattr(state, "active_player", None)
    step = getattr(state, "step", None) or getattr(state, "phase", None)
    step_str = str(getattr(step, "value", step) or "").strip().lower()
    if active is not None and step_str:
        return str(active) == controller and step_str in _END_STEP_NAMES
    return False


def closing_statement_cost_reduction(
    host_or_query: Any,
    controller: str,
    context: Mapping[str, Any] | None = None,
) -> int:
    """Generic mana reduction for Closing Statement (2 during your end step, else 0)."""
    if is_controllers_end_step(host_or_query, controller, context=context):
        return CLOSING_STATEMENT_END_STEP_REDUCTION
    return 0


def closing_statement_effective_mana_cost(
    host_or_query: Any,
    controller: str,
    context: Mapping[str, Any] | None = None,
) -> dict[str, int]:
    """Effective mana cost dict for Closing Statement ({1}{W}{B} in own end step, else {3}{W}{B})."""
    reduction = closing_statement_cost_reduction(host_or_query, controller, context=context)
    return {
        "generic": max(0, CLOSING_STATEMENT_BASE_COST["generic"] - reduction),
        "W": CLOSING_STATEMENT_BASE_COST["W"],
        "B": CLOSING_STATEMENT_BASE_COST["B"],
    }


def _legal_closing_statement_destroy_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "") or "") == controller:
            continue
        types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
        if "creature" in types or "planeswalker" in types:
            refs.append(str(getattr(card, "ref", "")))
    return tuple(sorted(r for r in refs if r))


def _legal_closing_statement_counter_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "") or "") != controller:
            continue
        types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
        if "creature" in types:
            refs.append(str(getattr(card, "ref", "")))
    return tuple(sorted(r for r in refs if r))


# ---------------------------------------------------------------------------
# Contact Other Plane helpers
# ---------------------------------------------------------------------------

def contact_other_plane_outcome_for_roll(roll_result: int) -> tuple[int, int]:
    """Return ``(scry_count, draw_count)`` for a d20 roll result."""
    if roll_result <= 9:
        return (0, 2)
    if roll_result <= 19:
        return (2, 2)
    return (3, 3)


def _roll_contact_other_plane_d20(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    effect: Mapping[str, Any] | None = None,
) -> tuple[int, Any | None]:
    if isinstance(effect, Mapping) and "forced_roll" in effect:
        forced = effect.get("forced_roll")
        if isinstance(forced, int) and not isinstance(forced, bool) and 1 <= forced <= 20:
            return forced, None
    state = _resolve_state(host_or_query)
    seed: Any = None
    if isinstance(effect, Mapping) and "seed" in effect:
        seed = effect.get("seed")
    if seed is None:
        config = getattr(state, "config", None)
        seed = getattr(config, "seed", None)
    if seed is None:
        seed = 0
    instruction_key = f"p2-b7-08:{source_ref}:{controller}:d20"
    occurrence = plan_fixed_die_roll(
        CONTACT_OTHER_PLANE_DIE_SIDES,
        seed=seed,
        instruction_key=instruction_key,
        seat=controller,
    )
    return occurrence.single_result, occurrence


def _library_top_refs(
    host_or_query: Any,
    controller: str,
    count: int,
) -> tuple[str, ...]:
    """Return up to ``count`` refs from the top of ``controller``'s library (top-first order)."""
    if count <= 0:
        return ()
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ()
    library = pstate.zones.get("library")
    if not isinstance(library, list) or not library:
        return ()
    cards = getattr(state, "cards", None) or {}
    take = min(count, len(library))
    top_oids = list(reversed(library[-take:]))
    refs: list[str] = []
    for oid in top_oids:
        card = cards.get(oid)
        if card is not None:
            ref = str(getattr(card, "ref", ""))
            if ref:
                refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ClosingStatementResolveIntent:
    controller: str
    source_ref: str
    destroy_target_ref: str
    counter_target_ref: str | None = None


@dataclass(frozen=True)
class ContactOtherPlaneResolveIntent:
    controller: str
    source_ref: str
    roll_result: int
    scry_count: int
    draw_count: int
    bottom_refs: tuple[str, ...] = ()
    top_order: tuple[str, ...] = ()


P2_B7_08_INTENT_TYPES: tuple[type, ...] = (
    ClosingStatementResolveIntent,
    ContactOtherPlaneResolveIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_closing_statement_resolve(
    sink: Any,
    intent: ClosingStatementResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown player seat for {CLOSING_STATEMENT_NAME}: {intent.controller!r}")

    destroy_card = _card_by_ref(sink, intent.destroy_target_ref)
    destroyed = False
    destroy_reason = "missing"
    if destroy_card is not None:
        if getattr(destroy_card, "zone", None) != "battlefield":
            destroy_reason = "left_battlefield"
        elif str(getattr(destroy_card, "controller", "") or "") == intent.controller:
            destroy_reason = "controller_changed"
        else:
            types, _subtypes, _supertypes = _card_type_parts(sink, destroy_card)
            if "creature" not in types and "planeswalker" not in types:
                destroy_reason = "no_longer_valid_type"
            elif _card_has_indestructible(sink, destroy_card):
                destroy_reason = "indestructible"
            else:
                _move_card_to_graveyard(sink, destroy_card, str(getattr(destroy_card, "owner", intent.controller)))
                destroyed = True
                destroy_reason = "destroyed"

    counter_added = False
    counter_total: int | None = None
    if intent.counter_target_ref:
        counter_card = _card_by_ref(sink, intent.counter_target_ref)
        if counter_card is not None:
            if (
                getattr(counter_card, "zone", None) == "battlefield"
                and str(getattr(counter_card, "controller", "") or "") == intent.controller
            ):
                types, _subtypes, _supertypes = _card_type_parts(sink, counter_card)
                if "creature" in types:
                    counter_total = _add_plus_one_counter(counter_card, 1)
                    counter_added = True

    details: dict[str, Any] = {
        "card_name": CLOSING_STATEMENT_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "destroy_target_ref": intent.destroy_target_ref,
        "destroyed": destroyed,
        "destroy_reason": destroy_reason,
        "counter_target_ref": intent.counter_target_ref,
        "counter_added": counter_added,
        "counter_total": counter_total,
        "turn_sequence": _current_turn_sequence(sink),
    }
    _ensure_stats_list(pstate, CLOSING_STATEMENT_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        CLOSING_STATEMENT_EVENT,
        f"{CLOSING_STATEMENT_NAME}: destroy_reason={destroy_reason}, counter_added={counter_added}",
        details,
    )
    return intent.controller, details


def _execute_contact_other_plane_resolve(
    sink: Any,
    intent: ContactOtherPlaneResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown player seat for {CONTACT_OTHER_PLANE_NAME}: {intent.controller!r}")

    cards = getattr(state, "cards", None) or {}
    library = pstate.zones.get("library")
    if not isinstance(library, list):
        library = []
        pstate.zones["library"] = library
    hand = pstate.zones.get("hand")
    if not isinstance(hand, list):
        hand = []
        pstate.zones["hand"] = hand

    # Log the die roll result following repository convention
    if callable(getattr(sink, "_log", None)):
        try:
            log_numeric_result(
                sink,
                controller=intent.controller,
                stack_ref=intent.source_ref,
                sides=CONTACT_OTHER_PLANE_DIE_SIDES,
                result=intent.roll_result,
            )
        except TypeError:
            _log_event(
                sink,
                intent.controller,
                "die.roll",
                f"{intent.controller} rolled {intent.roll_result} on a d{CONTACT_OTHER_PLANE_DIE_SIDES}.",
                {
                    "player": intent.controller,
                    "sides": CONTACT_OTHER_PLANE_DIE_SIDES,
                    "result": intent.roll_result,
                    "stack": intent.source_ref,
                },
            )

    # Apply scry reordering: top of library is library[-1]
    scried_count = min(max(0, intent.scry_count), len(library))
    bottom_moved_refs: list[str] = []
    kept_top_refs: list[str] = []
    if scried_count > 0:
        top_slice_oids = list(reversed(library[-scried_count:]))
        del library[-scried_count:]
        ref_to_oid: dict[str, str] = {}
        oid_order_refs: list[str] = []
        for oid in top_slice_oids:
            card = cards.get(oid)
            ref = str(getattr(card, "ref", "")) if card is not None else str(oid)
            ref_to_oid[ref] = oid
            oid_order_refs.append(ref)

        bottom_set = set(intent.bottom_refs)
        bottom_oids: list[str] = []
        for ref in intent.bottom_refs:
            oid = ref_to_oid.get(ref)
            if oid is not None:
                bottom_oids.append(oid)
                bottom_moved_refs.append(ref)

        kept_oids: list[str] = []
        if intent.top_order:
            seen_kept: set[str] = set()
            for ref in intent.top_order:
                if ref in bottom_set or ref in seen_kept:
                    continue
                oid = ref_to_oid.get(ref)
                if oid is not None:
                    kept_oids.append(oid)
                    kept_top_refs.append(ref)
                    seen_kept.add(ref)
            for ref in oid_order_refs:
                if ref in bottom_set or ref in seen_kept:
                    continue
                kept_oids.append(ref_to_oid[ref])
                kept_top_refs.append(ref)
        else:
            for ref in oid_order_refs:
                if ref in bottom_set:
                    continue
                kept_oids.append(ref_to_oid[ref])
                kept_top_refs.append(ref)

        # Bottom cards go to index 0 (bottom of library); kept cards stay at top (end of list, reversed so index 0 of kept_oids is drawn first)
        for oid in bottom_oids:
            library.insert(0, oid)
        for oid in reversed(kept_oids):
            library.append(oid)

    # Draw cards
    drawn_refs: list[str] = []
    for _ in range(max(0, intent.draw_count)):
        if not library:
            break
        drawn_oid = library[-1]
        drawn_card = cards.get(drawn_oid)
        used_owner = False
        if callable(getattr(sink, "active_seats", None)):
            from ..zone_transitions import ZoneTransitionOwner

            try:
                ZoneTransitionOwner(sink).move_card(drawn_oid, "hand")
                used_owner = True
            except Exception:
                used_owner = False
        if not used_owner:
            library.pop()
            if drawn_oid not in hand:
                hand.append(drawn_oid)
            if drawn_card is not None:
                drawn_card.zone = "hand"
                drawn_card.controller = intent.controller
        if drawn_card is not None:
            drawn_refs.append(str(getattr(drawn_card, "ref", "")))

    details: dict[str, Any] = {
        "card_name": CONTACT_OTHER_PLANE_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "roll_result": intent.roll_result,
        "scry_count": intent.scry_count,
        "draw_count": intent.draw_count,
        "scried_bottom_refs": bottom_moved_refs,
        "scried_top_refs": kept_top_refs,
        "drawn_refs": drawn_refs,
        "cards_drawn": len(drawn_refs),
        "turn_sequence": _current_turn_sequence(sink),
    }
    _ensure_stats_list(pstate, CONTACT_OTHER_PLANE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        CONTACT_OTHER_PLANE_EVENT,
        f"{CONTACT_OTHER_PLANE_NAME}: rolled {intent.roll_result}, scry {intent.scry_count}, drew {len(drawn_refs)}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_08_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ClosingStatementResolveIntent):
        return _execute_closing_statement_resolve(sink, intent)
    if isinstance(intent, ContactOtherPlaneResolveIntent):
        return _execute_contact_other_plane_resolve(sink, intent)
    raise TypeError(f"Unsupported p2_b7_08 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_08_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_08_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if source_object_id:
        bound["source_object_id"] = source_object_id
    if op == CLOSING_STATEMENT_COST_OP:
        reduction = closing_statement_cost_reduction(
            host,
            controller,
            context=getattr(item, "context", None),
        )
        bound["computed_reduction"] = reduction
        bound["effective_mana_cost"] = closing_statement_effective_mana_cost(
            host,
            controller,
            context=getattr(item, "context", None),
        )
    elif op == CONTACT_OTHER_PLANE_OP and "roll_result" not in bound:
        roll_result, occurrence = _roll_contact_other_plane_d20(
            host,
            controller,
            source_ref,
            effect=bound,
        )
        scry_count, draw_count = contact_other_plane_outcome_for_roll(roll_result)
        bound["roll_result"] = roll_result
        bound["scry_count"] = scry_count
        bound["draw_count"] = draw_count
        if occurrence is not None and callable(getattr(host, "_dispatch_semantic_event", None)):
            try:
                publish_roll_event(host, occurrence)
            except Exception:
                pass
    return bound
