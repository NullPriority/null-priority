"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-339`` (``p2-b7-39``).

Cards covered:
1. Vigor Mortis (Sorcery, {2}{B}{B})
   - ``Return target creature card from your graveyard to the battlefield.
     If {G} was spent to cast this spell, that creature enters with an
     additional +1/+1 counter on it.``

2. Agrus Kos, Wojek Veteran (Legendary Creature — Human Soldier, {3}{R}{W}, 3/3)
   - ``Whenever Agrus Kos attacks, attacking red creatures get +2/+0 and
     attacking white creatures get +0/+2 until end of turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context import SemanticNodeError, shared_resolve_state_player
from .effect_source_binding import bind_controller_source_object_fields as _bind_source_object_fields
from .zone_target_queries import resolve_target_ref_from_effect_or_item as shared_resolve_target_ref_from_effect_or_item
from .zone_move_intent import ZoneMoveRequest, dispatch_zone_move

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

VIGOR_MORTIS_NAME = "Vigor Mortis"
VIGOR_MORTIS_TEMPLATE_ID = "p2-b7-39-vigor-mortis-v1"
VIGOR_MORTIS_OP = "p2_b7_39_vigor_mortis"
VIGOR_MORTIS_HANDLER_ID = "choice.p2_b7_39.vigor_mortis.v1"
VIGOR_MORTIS_CAPABILITY = (
    "spell.vigor_mortis.reanimate_creature_green_plus_one_counter"
)
VIGOR_MORTIS_EVENT = "p2.b7_39.vigor_mortis.resolved"
VIGOR_MORTIS_STATS_KEY = "p2_b7_39_vigor_mortis_records"

AGRUS_KOS_NAME = "Agrus Kos, Wojek Veteran"
AGRUS_KOS_TEMPLATE_ID = "p2-b7-39-agrus-kos-wojek-veteran-v1"
AGRUS_KOS_OP = "p2_b7_39_agrus_kos_attack_pump"
AGRUS_KOS_HANDLER_ID = "choice.p2_b7_39.agrus_kos.v1"
AGRUS_KOS_CAPABILITY = "trigger.attacks.agrus_kos_red_white_attacking_pump"
AGRUS_KOS_EVENT = "p2.b7_39.agrus_kos.resolved"
AGRUS_KOS_STATS_KEY = "p2_b7_39_agrus_kos_records"
AGRUS_KOS_RED_POWER_DELTA = 2
AGRUS_KOS_WHITE_TOUGHNESS_DELTA = 2

P2_B7_39_OPS: frozenset[str] = frozenset({VIGOR_MORTIS_OP, AGRUS_KOS_OP})


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

from .state_access import resolve_state as _resolve_state


from .state_access import current_turn_sequence_direct as _current_turn_sequence


from .state_mutators import ensure_stats_list as _ensure_stats_list


from .event_logging import log_sink_event as _log_event


from .card_lookup import card_by_key_or_ref_str as _card_by_ref


from .card_lookup import card_by_oid as _card_by_oid




from ..characteristic_evaluation import type_parts
from .card_type_queries import card_type_line_ann_db_oid as _card_type_line


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _card_colors(host_or_query: Any, card: Any) -> frozenset[str]:
    if card is None:
        return frozenset()
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping) and "colors" in annotations:
        raw = annotations.get("colors")
        if isinstance(raw, (list, tuple, set, frozenset)):
            return frozenset(
                str(c).strip().upper()
                for c in raw
                if isinstance(c, str) and str(c).strip()
            )
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                entry = by_oid(oracle_id)
                raw_colors = getattr(entry, "colors", None)
                if isinstance(raw_colors, (list, tuple, set, frozenset)):
                    return frozenset(
                        str(c).strip().upper()
                        for c in raw_colors
                        if isinstance(c, str) and str(c).strip()
                    )
            except Exception:
                pass
    return frozenset()


def _resolve_target_ref(effect: Mapping[str, Any], item: Any) -> str:
    return shared_resolve_target_ref_from_effect_or_item(
        effect, item,
        top_keys=("target_ref", "target_card_ref", "target"),
        target_map_keys=("ref", "target_ref", "card_ref", "object_id"),
    )


def _green_mana_in_counts(counts: Any) -> bool:
    if counts is None:
        return False
    if isinstance(counts, Mapping):
        for key in ("G", "g", "green"):
            val = counts.get(key)
            if isinstance(val, int) and not isinstance(val, bool) and val > 0:
                return True
        return False
    for attr in ("G", "g", "green"):
        val = getattr(counts, attr, None)
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            return True
    to_dict = getattr(counts, "to_dict", None)
    if callable(to_dict):
        try:
            mapped = to_dict()
            if isinstance(mapped, Mapping):
                for key in ("G", "g", "green"):
                    val = mapped.get(key)
                    if isinstance(val, int) and not isinstance(val, bool) and val > 0:
                        return True
        except Exception:
            pass
    return False


def _was_green_spent(effect: Mapping[str, Any], item: Any) -> bool:
    """Return True if {G} mana was spent to cast this Vigor Mortis spell."""
    for src in (effect, getattr(item, "context", None)):
        if not isinstance(src, Mapping):
            continue
        if "green_mana_spent" in src and isinstance(src["green_mana_spent"], bool):
            if src["green_mana_spent"]:
                return True
        if "green_spent" in src and isinstance(src["green_spent"], bool):
            if src["green_spent"]:
                return True
        colors = src.get("mana_colors_spent")
        if isinstance(colors, (list, tuple, set, frozenset)):
            if any(str(c).strip().upper() == "G" for c in colors):
                return True
        if _green_mana_in_counts(src.get("mana_spent_counts")):
            return True
        if _green_mana_in_counts(src.get("spent_mana")):
            return True

    item_colors = getattr(item, "mana_colors_spent", None)
    if isinstance(item_colors, (list, tuple, set, frozenset)):
        if any(str(c).strip().upper() == "G" for c in item_colors):
            return True
    if _green_mana_in_counts(getattr(item, "mana_spent_counts", None)):
        return True
    return False




def _move_to_battlefield(sink: Any, card: Any, controller: str) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return
    outcome = dispatch_zone_move(
        sink,
        card,
        ZoneMoveRequest(oid, "battlefield", controller=controller or None),
    )
    if outcome.backend == "minimal_state":
        card.entered_battlefield_turn_sequence = _current_turn_sequence(sink)


# ---------------------------------------------------------------------------
# Intent dataclasses
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class VigorMortisIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str
    green_spent: bool


@dataclass(frozen=True)
class AgrusKosAttackPumpIntent:
    controller: str
    source_ref: str
    source_object_id: str
    stack_ref: str | None = None
    source_logical_object_id: str | None = None

    def __post_init__(self) -> None:
        if self.stack_ref is None and self.source_logical_object_id is None:
            return  # Historical direct-call intent.
        if any(type(value) is not str or not value for value in (
            self.controller, self.source_ref, self.source_object_id, self.stack_ref, self.source_logical_object_id,
        )):
            raise SemanticNodeError("An attack trigger requires a complete resolving source")


P2_B7_39_INTENT_TYPES: tuple[type, ...] = (
    VigorMortisIntent,
    AgrusKosAttackPumpIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_vigor_mortis(
    sink: Any,
    intent: VigorMortisIntent,
) -> tuple[str, dict[str, Any]]:
    state, pstate = shared_resolve_state_player(sink, intent.controller, _resolve_state)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    target = _card_by_ref(sink, intent.target_ref) or _card_by_oid(sink, intent.target_ref)
    target_oid = str(getattr(target, "object_id", "") or "") if target is not None else ""
    in_controller_gy = (
        target is not None
        and str(getattr(target, "zone", "") or "") == "graveyard"
        and (
            str(getattr(target, "owner", "") or "") == intent.controller
            or target_oid in (getattr(pstate, "zones", None) or {}).get("graveyard", ())
        )
        and _is_creature_card(sink, target)
    )
    if not in_controller_gy:
        details: dict[str, Any] = {
            "card_name": VIGOR_MORTIS_NAME,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "source_object_id": intent.source_object_id,
            "target_ref": intent.target_ref,
            "green_spent": intent.green_spent,
            "fizzled": True,
            "returned_object_id": None,
            "plus_one_counters_added": 0,
        }
        _ensure_stats_list(pstate, VIGOR_MORTIS_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            VIGOR_MORTIS_EVENT,
            f"{VIGOR_MORTIS_NAME}: target '{intent.target_ref}' illegal on resolution (fizzled)",
            details,
        )
        return intent.controller, details

    _move_to_battlefield(sink, target, intent.controller)

    counters_added = 0
    if intent.green_spent:
        counters = getattr(target, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            target.counters = counters
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1
        counters_added = 1

    details = {
        "card_name": VIGOR_MORTIS_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target_ref": intent.target_ref,
        "returned_object_id": target_oid,
        "green_spent": intent.green_spent,
        "fizzled": False,
        "plus_one_counters_added": counters_added,
        "turn_sequence": _current_turn_sequence(sink),
    }
    _ensure_stats_list(pstate, VIGOR_MORTIS_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        VIGOR_MORTIS_EVENT,
        f"{VIGOR_MORTIS_NAME}: returned '{target_oid}' to battlefield"
        + (" with a +1/+1 counter" if counters_added else ""),
        details,
    )
    return intent.controller, details


def _execute_agrus_kos_attack_pump(
    sink: Any,
    intent: AgrusKosAttackPumpIntent,
) -> tuple[str, dict[str, Any]]:
    state, pstate = shared_resolve_state_player(sink, intent.controller, _resolve_state)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    turn_seq = _current_turn_sequence(sink)
    affected: list[dict[str, Any]] = []

    source = None
    red, white = [], []
    if intent.stack_ref is not None:
        from ..combat_relationship_state import current_attacker
        from ..continuous_effect_model import ContinuousOperation, Layer
        from ..continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect
        from .context import semantic_source_context
        from .stack_item_queries import require_matching_resolving_item

        item = require_matching_resolving_item(sink, intent.stack_ref, intent.controller, "Attack trigger")
        origin = semantic_source_context(item, state.cards)
        if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
                or item.source_object_id != intent.source_object_id or origin.card_ref != intent.source_ref
                or origin.logical_object_id != intent.source_logical_object_id
                or intent.controller not in sink.active_seats or state.continuous_effects is None):
            raise SemanticNodeError("Missing or stale resolving attack trigger")
        source = ResolutionEffectSource(**origin.to_dict())

    # Select both groups from one resolution snapshot. A multicolored attacker joins each group.
    cards = state.cards.values()
    if source is not None:
        cards = sorted((card for card in cards if current_attacker(state.combat, card)),
                       key=lambda card: (card.zone_timestamp, card.object_id))
    for card in cards:
        if source is not None:
            data = sink._effective_card_data(card)
            if "creature" not in type_parts(data["type_line"])[0]:
                continue
            colors = data.get("colors") or ()
        else:
            if card.zone != "battlefield" or not _is_creature_card(sink, card) or not card.attacking:
                continue
            colors = _card_colors(sink, card)

        power_delta = AGRUS_KOS_RED_POWER_DELTA if "R" in colors else 0
        toughness_delta = AGRUS_KOS_WHITE_TOUGHNESS_DELTA if "W" in colors else 0
        if power_delta == 0 and toughness_delta == 0:
            continue
        if source is not None:
            if power_delta:
                red.append(card)
            if toughness_delta:
                white.append(card)
        else:
            # Historical direct callers consume the annotation record themselves.
            anns = getattr(card, "annotations", None)
            if not isinstance(anns, dict):
                anns = dict(anns) if isinstance(anns, Mapping) else {}
                card.annotations = anns

            if power_delta:
                anns["power_mod"] = int(anns.get("power_mod", 0) or 0) + power_delta
            if toughness_delta:
                anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) + toughness_delta

            temp_mods = anns.get("temporary_modifiers")
            if not isinstance(temp_mods, list):
                temp_mods = []
                anns["temporary_modifiers"] = temp_mods
            temp_mods.append(
                {
                    "source_ref": intent.source_ref,
                    "power_delta": power_delta,
                    "toughness_delta": toughness_delta,
                    "duration": "until_end_of_turn",
                    "source_tag": AGRUS_KOS_TEMPLATE_ID,
                    "turn_sequence": turn_seq,
                }
            )
        affected.append(
            {
                "object_id": str(getattr(card, "object_id", "") or ""),
                "ref": str(getattr(card, "ref", "") or ""),
                "colors": sorted(colors),
                "power_delta": power_delta,
                "toughness_delta": toughness_delta,
            }
        )

    if source is not None:
        for targets, delta in ((red, (AGRUS_KOS_RED_POWER_DELTA, 0)), (white, (0, AGRUS_KOS_WHITE_TOUGHNESS_DELTA))):
            if targets:
                create_resolution_continuous_effect(
                    sink, source=source, targets=targets, layer=Layer.POWER_TOUGHNESS, sublayer="7c",
                    operations=(ContinuousOperation("modify_power_toughness", delta),),
                )

    details: dict[str, Any] = {
        "card_name": AGRUS_KOS_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "affected_count": len(affected),
        "affected": affected,
        "turn_sequence": turn_seq,
    }
    _ensure_stats_list(pstate, AGRUS_KOS_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        AGRUS_KOS_EVENT,
        f"{AGRUS_KOS_NAME}: pumped {len(affected)} attacking creature(s) until end of turn",
        details,
    )
    return intent.controller, details


def execute_p2_b7_39_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, VigorMortisIntent):
        return _execute_vigor_mortis(sink, intent)
    if isinstance(intent, AgrusKosAttackPumpIntent):
        return _execute_agrus_kos_attack_pump(sink, intent)
    raise TypeError(f"Unsupported p2_b7_39 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_39_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_39_OPS:
        return None
    controller, source_ref, source_object_id, bound = _bind_source_object_fields(item, raw_effect, op)
    if op == VIGOR_MORTIS_OP:
        target_ref = _resolve_target_ref(raw_effect, item)
        if target_ref:
            bound["target_ref"] = target_ref
        bound["green_spent"] = _was_green_spent(raw_effect, item)
    return bound
