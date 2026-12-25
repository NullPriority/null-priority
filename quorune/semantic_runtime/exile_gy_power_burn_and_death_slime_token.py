"""Semantic runtime handlers for Corpse Lunge (as an additional cost, exile a
creature card from your graveyard; deals damage equal to the exiled card's power
to target creature) and Gutter Grime (whenever a nontoken creature you control
dies, put a slime counter on this enchantment, then create a green Ooze creature
token with power and toughness each equal to the number of slime counters on
that Gutter Grime).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from ..characteristic_evaluation import type_parts


def _card_ref(card: Any) -> str:
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")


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

from .zone_move_intent import remove_from_all_player_zones as _remove_from_all_zones
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)


def _next_token_object_id(state: Any, prefix: str) -> str:
    cards = getattr(state, "cards", None) or {}
    idx = 1
    while f"{prefix}_{idx}" in cards:
        idx += 1
    return f"{prefix}_{idx}"

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CORPSE_LUNGE_NAME = "Corpse Lunge"
CORPSE_LUNGE_ORACLE_ID = "1392cfbc-ea8a-4eb3-8680-ddd12a3bbb6d"
CORPSE_LUNGE_TEMPLATE_ID = "corpse-lunge-exile-gy-power-burn-v1"
CORPSE_LUNGE_OP = "corpse_lunge_exile_gy_power_burn"
CORPSE_LUNGE_HANDLER_ID = "choice.corpse_lunge.exile_gy_power_burn.v1"
CORPSE_LUNGE_CAPABILITY = "spell.exile_graveyard_creature_cost_power_damage"
CORPSE_LUNGE_EVENT = "exile_gy_power_burn.corpse_lunge.resolved"
CORPSE_LUNGE_FIZZLE_EVENT = "exile_gy_power_burn.corpse_lunge.fizzled"
CORPSE_LUNGE_STATS_KEY = "corpse_lunge_records"

GUTTER_GRIME_NAME = "Gutter Grime"
GUTTER_GRIME_ORACLE_ID = "0b8adb9e-97a5-43d9-87d6-993f22edaf3b"
GUTTER_GRIME_TEMPLATE_ID = "gutter-grime-death-slime-token-v1"
GUTTER_GRIME_OP = "gutter_grime_death_slime_token"
GUTTER_GRIME_HANDLER_ID = "choice.gutter_grime.death_slime_token.v1"
GUTTER_GRIME_CAPABILITY = "trigger.nontoken_creature_dies_counter_and_linked_ooze_token"
GUTTER_GRIME_EVENT = "death_slime_token.gutter_grime.resolved"
GUTTER_GRIME_COUNTER_SKIPPED_EVENT = "death_slime_token.gutter_grime.counter_skipped"
GUTTER_GRIME_STATS_KEY = "gutter_grime_records"
GUTTER_GRIME_COUNTER_NAME = "slime"
GUTTER_GRIME_TOKEN_NAME = "Ooze"
GUTTER_GRIME_TOKEN_TYPE_LINE = "Token Creature \u2014 Ooze"
GUTTER_GRIME_TOKEN_COLORS: tuple[str, ...] = ("G",)
GUTTER_GRIME_SOURCE_ANNOTATION = "gutter_grime_source_ref"
GUTTER_GRIME_LINKED_SOURCE_ANNOTATION = "linked_source_ref"
GUTTER_GRIME_CDA_ANNOTATION = "cda_pt_source"
GUTTER_GRIME_CDA_TAG = "gutter_grime_slime_counters"

EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_OPS: frozenset[str] = frozenset(
    {
        CORPSE_LUNGE_OP,
        GUTTER_GRIME_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CorpseLungeIntent:
    """Intent for Corpse Lunge: exile exactly one creature card from the
    controller's graveyard as an additional cost, then deal damage equal to the
    exiled card's power to target creature.

    Players can only respond once all costs (including the graveyard exile)
    have been paid (CR 601.2h, CR 601.2i). If the target creature becomes
    illegal before resolution, the spell fizzles and the exiled card remains in
    exile (CR 608.2b).
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    exiled_card_ref: str = ""
    exiled_power: int = 0
    cost_paid: bool = False
    target_legal: bool = False
    turn_sequence: int | None = None


@dataclass(frozen=True)
class GutterGrimeIntent:
    """Intent for Gutter Grime: when a nontoken creature you control dies, put
    a slime counter on this enchantment, then create a green Ooze creature token
    whose power and toughness are each equal to the number of slime counters on
    this specific Gutter Grime.
    """

    controller: str
    source_ref: str
    dying_creature_ref: str = ""
    counters_added: int = 1
    create_token: bool = True
    turn_sequence: int | None = None


EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_INTENT_TYPES: tuple[type[Any], ...] = (
    CorpseLungeIntent,
    GutterGrimeIntent,
)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


from .semantic_runtime_helpers_01 import shared_state_cards_list_tuple as _iter_state_cards


def _card_object_id(card: Any) -> str:
    return str(getattr(card, "object_id", "") or getattr(card, "ref", "") or "")


def _is_phased_out(card: Any) -> bool:
    return bool(getattr(card, "phased_out", False))


def _is_on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").casefold() == "battlefield"


def _is_in_graveyard(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").casefold() == "graveyard"


def _current_turn_sequence(host_or_query: Any, fallback: Any = None) -> int | None:
    if isinstance(fallback, int) and not isinstance(fallback, bool):
        return fallback
    state = getattr(host_or_query, "state", host_or_query)
    if state is None:
        return None
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    return None


from .semantic_runtime_helpers_01 import shared_player_state as _player_state
from .zone_move_intent import ZoneMoveRequest, dispatch_zone_move


def _zone_list(pstate: Any, zone_name: str) -> list[Any] | None:
    from ..effect_runtime.state_and_permissions import zone_list

    return zone_list(pstate, zone_name, mapping_ok=True)


def _ensure_card_annotations(card: Any) -> dict[str, Any]:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        return ann
    fresh: dict[str, Any] = {}
    try:
        card.annotations = fresh
    except Exception:
        return fresh
    return fresh


def _ensure_card_counters(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        return counters
    fresh: dict[str, int] = {}
    try:
        card.counters = fresh
    except Exception:
        return fresh
    return fresh


def _effective_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    eff = _effective_card_data(host_or_query, card)
    if eff is not None:
        tl = getattr(eff, "type_line", None)
        if tl is None and isinstance(eff, Mapping):
            tl = eff.get("type_line")
        if isinstance(tl, str) and tl:
            return tl
        if tl:
            return str(tl)
    tl = _card_type_line(host_or_query, card)
    if tl:
        return str(tl)
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    if tl:
        return str(tl)
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _effective_type_line(host_or_query, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def _parse_power_int(raw: Any) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float):
        return int(raw)
    text = str(raw).strip()
    if not text or "*" in text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def card_power_value(host_or_query: Any, card: Any) -> int:
    """Return a card's numeric power using effective card data, direct power
    attribute, or card database lookup. Undefined/variable values default to 0.
    """
    if card is None:
        return 0
    direct = _parse_power_int(getattr(card, "power", None))
    if direct is not None:
        return direct
    eff = _effective_card_data(host_or_query, card)
    if eff is not None:
        raw = getattr(eff, "power", None)
        if raw is None and isinstance(eff, Mapping):
            raw = eff.get("power")
        parsed = _parse_power_int(raw)
        if parsed is not None:
            return parsed
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is not None and hasattr(card_db, "lookup"):
        name = str(
            getattr(card, "name", "")
            or getattr(card, "printed_name", "")
            or ""
        )
        if name:
            rec = card_db.lookup(name)
            if rec is not None:
                parsed = _parse_power_int(getattr(rec, "power", None))
                if parsed is not None:
                    return parsed
    return 0


def _optional_int(raw: Any) -> int | None:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


def _move_card_to_exile(host_or_query: Any, card: Any) -> None:
    """Move a card to its owner's exile zone via ``dispatch_zone_move``."""
    if card is None:
        return
    oid = _card_object_id(card)
    if not oid:
        return
    owner_seat = str(_card_owner(card) or _card_controller(card) or "")
    dispatch_zone_move(
        host_or_query,
        card,
        ZoneMoveRequest(oid, "exile", controller=owner_seat or None),
    )


def _create_token_instance(
    host_or_query: Any,
    *,
    controller: str,
    source_ref: str,
    initial_pt: int,
    turn_seq: int | None,
) -> Any:
    """Create a green Ooze creature token linked to a specific Gutter Grime
    source permanent. Uses CardInstance when real GameState is present, or a
    lightweight attribute-compatible object for fake test hosts.
    """
    state = _resolve_state(host_or_query)
    if state is not None:
        token_oid = _next_token_object_id(state, "ooze")
    else:
        token_oid = f"token-ooze-{source_ref}"
    token_ref = token_oid
    annotations: dict[str, Any] = {
        GUTTER_GRIME_SOURCE_ANNOTATION: source_ref,
        GUTTER_GRIME_LINKED_SOURCE_ANNOTATION: source_ref,
        GUTTER_GRIME_CDA_ANNOTATION: GUTTER_GRIME_CDA_TAG,
        "colors": list(GUTTER_GRIME_TOKEN_COLORS),
        "power": initial_pt,
        "toughness": initial_pt,
    }

    token: Any = None
    try:
        from ..entity_models import CardInstance  # local import avoids import cycles

        token = CardInstance(
            object_id=token_oid,
            ref=token_ref,
            name=GUTTER_GRIME_TOKEN_NAME,
            printed_name=GUTTER_GRIME_TOKEN_NAME,
            owner=controller,
            controller=controller,
            zone="battlefield",
            is_token=True,
            tapped=False,
            phased_out=False,
            marked_damage=0,
            entered_battlefield_turn_sequence=turn_seq,
            annotations=annotations,
        )
    except Exception:
        token = None

    if token is None:
        @dataclass
        class _TokenStub:
            object_id: str
            ref: str
            name: str
            printed_name: str
            type_line: str
            owner: str
            controller: str
            zone: str
            is_token: bool
            colors: tuple[str, ...]
            power: int
            toughness: int
            tapped: bool = False
            phased_out: bool = False
            marked_damage: int = 0
            entered_battlefield_turn_sequence: int | None = None
            annotations: dict[str, Any] | None = None
            counters: dict[str, int] | None = None

        token = _TokenStub(
            object_id=token_oid,
            ref=token_ref,
            name=GUTTER_GRIME_TOKEN_NAME,
            printed_name=GUTTER_GRIME_TOKEN_NAME,
            type_line=GUTTER_GRIME_TOKEN_TYPE_LINE,
            owner=controller,
            controller=controller,
            zone="battlefield",
            is_token=True,
            colors=GUTTER_GRIME_TOKEN_COLORS,
            power=initial_pt,
            toughness=initial_pt,
            entered_battlefield_turn_sequence=turn_seq,
            annotations=annotations,
            counters={},
        )
    else:
        for attr, val in (
            ("type_line", GUTTER_GRIME_TOKEN_TYPE_LINE),
            ("colors", GUTTER_GRIME_TOKEN_COLORS),
            ("power", initial_pt),
            ("toughness", initial_pt),
        ):
            try:
                setattr(token, attr, val)
            except Exception:
                pass

    if state is not None:
        cards = getattr(state, "cards", None)
        if isinstance(cards, dict):
            cards[token_oid] = token
        elif isinstance(cards, list):
            cards.append(token)
        pstate = _player_state(host_or_query, controller)
        bf_zone = _zone_list(pstate, "battlefield")
        if bf_zone is not None and token_oid not in bf_zone:
            bf_zone.append(token_oid)

    return token


# ---------------------------------------------------------------------------
# Public legality & query helpers — Corpse Lunge
# ---------------------------------------------------------------------------


def legal_graveyard_creature_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted refs of creature cards in ``controller``'s graveyard."""
    if not controller:
        return ()
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if not _is_in_graveyard(card):
            continue
        owner = str(_card_owner(card) or _card_controller(card) or "")
        if owner != controller:
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        ref = _card_ref(card)
        if ref:
            refs.append(ref)
    return tuple(sorted(set(refs)))


def legal_corpse_lunge_target_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted refs of creatures on the battlefield that Corpse Lunge
    can legally target.
    """
    _ = controller
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if not _is_on_battlefield(card) or _is_phased_out(card):
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        ref = _card_ref(card)
        if ref:
            refs.append(ref)
    return tuple(sorted(set(refs)))


def is_corpse_lunge_target_legal(
    host_or_query: Any,
    controller: str,
    target_ref: str,
) -> bool:
    """True iff ``target_ref`` is currently a legal target creature on the
    battlefield (not phased out).
    """
    _ = controller
    if not target_ref:
        return False
    card = _card_by_ref(host_or_query, target_ref)
    if card is None:
        return False
    if not _is_on_battlefield(card) or _is_phased_out(card):
        return False
    return _is_creature_card(host_or_query, card)


def can_cast_corpse_lunge(host_or_query: Any, controller: str) -> bool:
    """Corpse Lunge can only be cast if there is at least one creature card in
    your graveyard to exile as an additional cost AND at least one legal target
    creature on the battlefield.
    """
    return bool(
        legal_graveyard_creature_refs(host_or_query, controller)
        and legal_corpse_lunge_target_refs(host_or_query, controller)
    )


def pay_corpse_lunge_additional_cost(
    sink: Any,
    controller: str,
    exiled_card_ref: str,
) -> int:
    """Atomically pay Corpse Lunge's additional cost by exiling exactly one
    creature card from ``controller``'s graveyard and returning its power.

    Raises SemanticNodeError if ``exiled_card_ref`` is missing, not in
    ``controller``'s graveyard, or not a creature card.
    """
    if not exiled_card_ref:
        raise SemanticNodeError(
            "Corpse Lunge requires exiling exactly one creature card from your graveyard."
        )
    card = _card_by_ref(sink, exiled_card_ref)
    if card is None:
        raise SemanticNodeError(
            f"Graveyard creature card not found for Corpse Lunge cost: {exiled_card_ref!r}"
        )
    if not _is_in_graveyard(card):
        raise SemanticNodeError(
            f"Corpse Lunge cost card must be in graveyard: {exiled_card_ref!r}"
        )
    owner = str(_card_owner(card) or _card_controller(card) or "")
    if owner != controller:
        raise SemanticNodeError(
            f"Corpse Lunge cost card must be in {controller!r}'s graveyard, owned by {owner!r}"
        )
    if not _is_creature_card(sink, card):
        raise SemanticNodeError(
            f"Corpse Lunge cost card must be a creature card: {exiled_card_ref!r}"
        )
    power = card_power_value(sink, card)
    _move_card_to_exile(sink, card)
    return power


# ---------------------------------------------------------------------------
# Public query & CDA helpers — Gutter Grime
# ---------------------------------------------------------------------------


def should_trigger_gutter_grime(
    host_or_query: Any,
    source_card: Any,
    dying_card: Any,
    *,
    dying_controller: str | None = None,
) -> bool:
    """True iff Gutter Grime triggers when ``dying_card`` dies: source must be
    on the battlefield (not phased out), and dying card must be a nontoken
    creature controlled by Gutter Grime's controller.
    """
    if source_card is None or dying_card is None:
        return False
    if not _is_on_battlefield(source_card) or _is_phased_out(source_card):
        return False
    if bool(getattr(dying_card, "is_token", False)):
        return False
    if not _is_creature_card(host_or_query, dying_card):
        return False
    source_ctrl = str(_card_controller(source_card) or "")
    dying_ctrl = str(dying_controller or _card_controller(dying_card) or "")
    return bool(source_ctrl and dying_ctrl == source_ctrl)


def slime_counter_count(host_or_query: Any, source_ref: str) -> int:
    """Return the number of slime counters on the specific Gutter Grime
    referenced by ``source_ref``. Returns 0 if that Gutter Grime has left the
    battlefield or is phased out.
    """
    if not source_ref:
        return 0
    source = _card_by_ref(host_or_query, source_ref)
    if source is None:
        return 0
    if not _is_on_battlefield(source) or _is_phased_out(source):
        return 0
    counters = getattr(source, "counters", None)
    if not isinstance(counters, Mapping):
        return 0
    raw = counters.get(GUTTER_GRIME_COUNTER_NAME, 0)
    return max(0, int(raw or 0))


def linked_gutter_grime_source_ref(token_card: Any) -> str:
    """Return the specific Gutter Grime source_ref linked to ``token_card``."""
    if token_card is None:
        return ""
    ann = getattr(token_card, "annotations", None)
    if isinstance(ann, Mapping):
        ref = ann.get(GUTTER_GRIME_SOURCE_ANNOTATION) or ann.get(
            GUTTER_GRIME_LINKED_SOURCE_ANNOTATION
        )
        if ref:
            return str(ref)
    return str(getattr(token_card, "effect_source_ref", "") or "")


def gutter_grime_token_pt(host_or_query: Any, token_card: Any) -> tuple[int, int]:
    """Return the dynamic ``(power, toughness)`` for an Ooze token created by
    Gutter Grime: equal to the number of slime counters on the specific Gutter
    Grime that created it, or ``(0, 0)`` if that Gutter Grime left the
    battlefield.
    """
    source_ref = linked_gutter_grime_source_ref(token_card)
    count = slime_counter_count(host_or_query, source_ref)
    return (count, count)


def update_gutter_grime_ooze_tokens(
    host_or_query: Any,
    source_ref: str,
) -> tuple[str, ...]:
    """Refresh stored P/T fields on every battlefield Ooze token linked to the
    given Gutter Grime ``source_ref``. Does not touch tokens created by any
    other Gutter Grime.
    """
    if not source_ref:
        return ()
    count = slime_counter_count(host_or_query, source_ref)
    updated: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if not _is_on_battlefield(card):
            continue
        if not bool(getattr(card, "is_token", False)):
            continue
        if linked_gutter_grime_source_ref(card) != source_ref:
            continue
        ann = _ensure_card_annotations(card)
        ann["power"] = count
        ann["toughness"] = count
        for attr in ("power", "toughness"):
            try:
                setattr(card, attr, count)
            except Exception:
                pass
        ref = _card_ref(card)
        if ref:
            updated.append(ref)
    return tuple(sorted(updated))


def gutter_grime_sba_zero_toughness_refs(
    host_or_query: Any,
    *,
    extra_toughness_by_ref: Mapping[str, int] | None = None,
) -> tuple[str, ...]:
    """Return refs of Gutter Grime Ooze tokens whose effective toughness is 0 or
    less (e.g., their linked Gutter Grime left the battlefield and no other
    effect raises their toughness above 0; CR 704.5f).
    """
    bonus_map = extra_toughness_by_ref or {}
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if not _is_on_battlefield(card) or _is_phased_out(card):
            continue
        if not bool(getattr(card, "is_token", False)):
            continue
        if not linked_gutter_grime_source_ref(card):
            continue
        _, base_toughness = gutter_grime_token_pt(host_or_query, card)
        ref = _card_ref(card)
        extra = int(bonus_map.get(ref, 0) or 0)
        if base_toughness + extra <= 0 and ref:
            refs.append(ref)
    return tuple(sorted(refs))


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------


def _execute_corpse_lunge(sink: Any, intent: CorpseLungeIntent) -> dict[str, Any]:
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)
    exiled_ref = intent.exiled_card_ref
    exiled_power = int(intent.exiled_power)

    if not intent.cost_paid:
        if not exiled_ref:
            # Fail closed: cannot cast/resolve without exiling exactly one
            # creature card from controller's graveyard.
            pstate = _player_state(sink, intent.controller)
            record = {
                "source_ref": intent.source_ref,
                "target_ref": intent.target_ref,
                "exiled_card_ref": "",
                "exiled_power": 0,
                "damage_dealt": 0,
                "cost_paid": False,
                "fizzled": True,
                "reason": "missing_graveyard_creature_cost",
                "turn_sequence": turn_seq,
            }
            if pstate is not None:
                _ensure_stats_list(pstate, CORPSE_LUNGE_STATS_KEY).append(record)
            _log_event(
                sink,
                intent.controller,
                CORPSE_LUNGE_FIZZLE_EVENT,
                "Corpse Lunge failed: no creature card exiled from graveyard.",
                record,
            )
            return record
        exiled_power = pay_corpse_lunge_additional_cost(
            sink, intent.controller, exiled_ref
        )

    target_still_legal = bool(
        intent.target_legal
        and is_corpse_lunge_target_legal(sink, intent.controller, intent.target_ref)
    )
    if not target_still_legal:
        pstate = _player_state(sink, intent.controller)
        record = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "exiled_card_ref": exiled_ref,
            "exiled_power": exiled_power,
            "damage_dealt": 0,
            "cost_paid": True,
            "fizzled": True,
            "reason": "target_illegal_on_resolution",
            "turn_sequence": turn_seq,
        }
        if pstate is not None:
            _ensure_stats_list(pstate, CORPSE_LUNGE_STATS_KEY).append(record)
        _log_event(
            sink,
            intent.controller,
            CORPSE_LUNGE_FIZZLE_EVENT,
            "Corpse Lunge fizzled (target illegal); exiled creature remains exiled.",
            record,
        )
        return record

    target_card = _card_by_ref(sink, intent.target_ref)
    damage = max(0, exiled_power)
    if target_card is not None and damage > 0:
        current_dmg = int(getattr(target_card, "marked_damage", 0) or 0)
        target_card.marked_damage = current_dmg + damage

    pstate = _player_state(sink, intent.controller)
    record = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "exiled_card_ref": exiled_ref,
        "exiled_power": exiled_power,
        "damage_dealt": damage,
        "cost_paid": True,
        "fizzled": False,
        "turn_sequence": turn_seq,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, CORPSE_LUNGE_STATS_KEY).append(record)
    _log_event(
        sink,
        intent.controller,
        CORPSE_LUNGE_EVENT,
        f"Corpse Lunge dealt {damage} damage to target creature.",
        record,
    )
    return record


def _execute_gutter_grime(sink: Any, intent: GutterGrimeIntent) -> dict[str, Any]:
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)
    source_card = _card_by_ref(sink, intent.source_ref)
    source_on_bf = bool(
        source_card is not None
        and _is_on_battlefield(source_card)
        and not _is_phased_out(source_card)
    )

    counters_added = 0
    if source_on_bf and intent.counters_added > 0:
        counters = _ensure_card_counters(source_card)
        current = max(0, int(counters.get(GUTTER_GRIME_COUNTER_NAME, 0) or 0))
        counters[GUTTER_GRIME_COUNTER_NAME] = current + int(intent.counters_added)
        counters_added = int(intent.counters_added)

    new_count = slime_counter_count(sink, intent.source_ref)
    token_ref = ""
    if intent.create_token:
        token = _create_token_instance(
            sink,
            controller=intent.controller,
            source_ref=intent.source_ref,
            initial_pt=new_count,
            turn_seq=turn_seq,
        )
        token_ref = _card_ref(token)

    updated_refs = update_gutter_grime_ooze_tokens(sink, intent.source_ref)

    pstate = _player_state(sink, intent.controller)
    record = {
        "source_ref": intent.source_ref,
        "dying_creature_ref": intent.dying_creature_ref,
        "source_on_battlefield": source_on_bf,
        "counters_added": counters_added,
        "slime_counters": new_count,
        "token_ref": token_ref,
        "token_pt": [new_count, new_count],
        "updated_token_refs": list(updated_refs),
        "turn_sequence": turn_seq,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, GUTTER_GRIME_STATS_KEY).append(record)

    event_code = (
        GUTTER_GRIME_EVENT if source_on_bf else GUTTER_GRIME_COUNTER_SKIPPED_EVENT
    )
    summary = (
        f"Gutter Grime added {counters_added} slime counter(s) (total {new_count}) and created an Ooze token."
        if source_on_bf
        else "Gutter Grime left the battlefield before resolution; skipped counter and created a 0/0 Ooze token."
    )
    _log_event(sink, intent.controller, event_code, summary, record)
    return record


def execute_exile_gy_power_burn_and_death_slime_token_intent(
    sink: Any,
    intent: Any,
) -> dict[str, Any]:
    """Dispatch execution for Corpse Lunge and Gutter Grime intents."""
    if isinstance(intent, CorpseLungeIntent):
        return _execute_corpse_lunge(sink, intent)
    if isinstance(intent, GutterGrimeIntent):
        return _execute_gutter_grime(sink, intent)
    raise SemanticNodeError(
        f"Unsupported intent type for exile_gy_power_burn_and_death_slime_token: {type(intent)!r}"
    )


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------


def bind_exile_gy_power_burn_and_death_slime_token_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind a compiled wire-spec effect dict onto a stack item."""
    op = str(raw_effect.get("op") or "")
    if op not in EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_OPS:
        raise SemanticNodeError(f"Unsupported op for binder: {op!r}")

    controller = str(
        raw_effect.get("controller") or getattr(item, "controller", "") or ""
    )
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", "")
        or getattr(item, "ref", "")
        or ""
    )
    turn_seq = _current_turn_sequence(host, raw_effect.get("turn_sequence"))

    bound: dict[str, Any] = {
        "op": op,
        "controller": controller,
        "source_ref": source_ref,
        "turn_sequence": turn_seq,
    }

    targets = getattr(item, "targets", ()) or ()
    if op == CORPSE_LUNGE_OP:
        target_ref = str(
            raw_effect.get("target_ref")
            or (targets[0] if len(targets) >= 1 else "")
            or ""
        )
        exiled_card_ref = str(raw_effect.get("exiled_card_ref") or "")
        if target_ref:
            bound["target_ref"] = target_ref
        if exiled_card_ref:
            bound["exiled_card_ref"] = exiled_card_ref
        if "exiled_power" in raw_effect:
            parsed = _optional_int(raw_effect.get("exiled_power"))
            if parsed is not None:
                bound["exiled_power"] = parsed
        if "cost_paid" in raw_effect:
            bound["cost_paid"] = bool(raw_effect.get("cost_paid"))
    elif op == GUTTER_GRIME_OP:
        dying_ref = str(
            raw_effect.get("dying_creature_ref")
            or (targets[0] if len(targets) >= 1 else "")
            or ""
        )
        if dying_ref:
            bound["dying_creature_ref"] = dying_ref
        bound["counters_added"] = int(raw_effect.get("counters_added", 1))
        bound["create_token"] = bool(raw_effect.get("create_token", True))
    return bound


__all__ = [
    "CORPSE_LUNGE_CAPABILITY",
    "CORPSE_LUNGE_EVENT",
    "CORPSE_LUNGE_FIZZLE_EVENT",
    "CORPSE_LUNGE_HANDLER_ID",
    "CORPSE_LUNGE_NAME",
    "CORPSE_LUNGE_OP",
    "CORPSE_LUNGE_ORACLE_ID",
    "CORPSE_LUNGE_STATS_KEY",
    "CORPSE_LUNGE_TEMPLATE_ID",
    "EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_INTENT_TYPES",
    "EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_OPS",
    "GUTTER_GRIME_CAPABILITY",
    "GUTTER_GRIME_CDA_ANNOTATION",
    "GUTTER_GRIME_CDA_TAG",
    "GUTTER_GRIME_COUNTER_NAME",
    "GUTTER_GRIME_COUNTER_SKIPPED_EVENT",
    "GUTTER_GRIME_EVENT",
    "GUTTER_GRIME_HANDLER_ID",
    "GUTTER_GRIME_LINKED_SOURCE_ANNOTATION",
    "GUTTER_GRIME_NAME",
    "GUTTER_GRIME_OP",
    "GUTTER_GRIME_ORACLE_ID",
    "GUTTER_GRIME_SOURCE_ANNOTATION",
    "GUTTER_GRIME_STATS_KEY",
    "GUTTER_GRIME_TEMPLATE_ID",
    "GUTTER_GRIME_TOKEN_COLORS",
    "GUTTER_GRIME_TOKEN_NAME",
    "GUTTER_GRIME_TOKEN_TYPE_LINE",
    "CorpseLungeIntent",
    "GutterGrimeIntent",
    "bind_exile_gy_power_burn_and_death_slime_token_effect",
    "can_cast_corpse_lunge",
    "card_power_value",
    "execute_exile_gy_power_burn_and_death_slime_token_intent",
    "gutter_grime_sba_zero_toughness_refs",
    "gutter_grime_token_pt",
    "is_corpse_lunge_target_legal",
    "legal_corpse_lunge_target_refs",
    "legal_graveyard_creature_refs",
    "linked_gutter_grime_source_ref",
    "pay_corpse_lunge_additional_cost",
    "should_trigger_gutter_grime",
    "slime_counter_count",
    "update_gutter_grime_ooze_tokens",
]
