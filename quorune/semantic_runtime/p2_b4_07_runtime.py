"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-127`` (``p2-b4-07``).

Cards covered:
1. Celebrate the Harvest (``de3764b9-9572-4f5c-8c90-82dedec47557``, MIC)
   - ``Search your library for up to X basic land cards, where X is the number
     of different powers among creatures you control. Put those cards onto the
     battlefield tapped, then shuffle.``

2. Celestial Judgment (``d18c40cd-0f38-498b-8882-10381a831751``, AFC)
   - ``For each different power among creatures on the battlefield, choose a
     creature with that power. Destroy each creature not chosen this way.``
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CELEBRATE_THE_HARVEST_ORACLE_ID = "de3764b9-9572-4f5c-8c90-82dedec47557"
CELEBRATE_THE_HARVEST_NAME = "Celebrate the Harvest"
CELEBRATE_THE_HARVEST_CAPABILITY = (
    "spell.celebrate_the_harvest.search_basic_lands_distinct_powers"
)
CELEBRATE_THE_HARVEST_TEMPLATE_ID = "p2-b4-07-celebrate-the-harvest-v1"
CELEBRATE_THE_HARVEST_OP = "p2_b4_07_celebrate_the_harvest"
CELEBRATE_THE_HARVEST_SHUFFLE_OP = "p2_b4_07_celebrate_the_harvest_shuffle"
CELEBRATE_THE_HARVEST_HANDLER_ID = "choice.p2_b4_07.celebrate_the_harvest.v1"
CELEBRATE_THE_HARVEST_EVENT = "p2.b4_07.celebrate_the_harvest.resolved"

CELESTIAL_JUDGMENT_ORACLE_ID = "d18c40cd-0f38-498b-8882-10381a831751"
CELESTIAL_JUDGMENT_NAME = "Celestial Judgment"
CELESTIAL_JUDGMENT_CAPABILITY = (
    "spell.celestial_judgment.choose_one_per_power_destroy_rest"
)
CELESTIAL_JUDGMENT_TEMPLATE_ID = "p2-b4-07-celestial-judgment-v1"
CELESTIAL_JUDGMENT_OP = "p2_b4_07_celestial_judgment"
CELESTIAL_JUDGMENT_DESTROY_OP = "p2_b4_07_celestial_judgment_destroy"
CELESTIAL_JUDGMENT_HANDLER_ID = "choice.p2_b4_07.celestial_judgment.v1"
CELESTIAL_JUDGMENT_EVENT = "p2.b4_07.celestial_judgment.resolved"

P2_B4_07_ORACLE_IDS: dict[str, str] = {
    CELEBRATE_THE_HARVEST_NAME: CELEBRATE_THE_HARVEST_ORACLE_ID,
    CELESTIAL_JUDGMENT_NAME: CELESTIAL_JUDGMENT_ORACLE_ID,
}

P2_B4_07_OPS: frozenset[str] = frozenset(
    {
        CELEBRATE_THE_HARVEST_OP,
        CELEBRATE_THE_HARVEST_SHUFFLE_OP,
        CELESTIAL_JUDGMENT_OP,
        CELESTIAL_JUDGMENT_DESTROY_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _resolve_db(host_or_query: Any) -> Any:
    return getattr(host_or_query, "db", None) or getattr(host_or_query, "card_db", None)


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


def _card_type_line(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                tl = data.get("type_line")
                if isinstance(tl, str) and tl.strip():
                    return tl
        except Exception:
            pass
    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        tl = chars.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    printed_tl = getattr(card, "type_line", None)
    if isinstance(printed_tl, str) and printed_tl.strip():
        return printed_tl
    db = _resolve_db(host_or_query)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    if db is not None and getattr(card, "printed_name", None):
        try:
            rec = db.lookup(card.printed_name)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def is_creature_card(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` currently has the creature card type."""
    if card is None:
        return False
    pub_fn = getattr(host_or_query, "_public_object_query_result", None)
    if callable(pub_fn):
        try:
            row = pub_fn(card, _maximum_layer=None)
            row_types = getattr(row, "types", None)
            if row_types is not None:
                return any(str(t).casefold() == "creature" for t in row_types)
        except Exception:
            pass
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def is_basic_land_card(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is a non-token basic land card (CR 205.4c)."""
    if card is None or getattr(card, "is_token", False):
        return False
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, supertypes = type_parts(tl)
    return "basic" in supertypes and "land" in types


def effective_creature_power(host_or_query: Any, card: Any) -> int:
    """Return a creature's effective power including Layer 7 continuous effects.

    Preserves negative and zero powers as distinct integers.
    """
    pub_fn = getattr(host_or_query, "_public_object_query_result", None)
    if callable(pub_fn):
        try:
            row = pub_fn(card, _maximum_layer=None)
            ep = getattr(row, "effective_power", None)
            if isinstance(ep, int) and not isinstance(ep, bool):
                return ep
        except Exception:
            pass
    num_fn = getattr(host_or_query, "_numeric_stat", None)
    if callable(num_fn):
        try:
            raw = num_fn(card.object_id, "power")
            if isinstance(raw, int) and not isinstance(raw, bool):
                return raw
        except Exception:
            pass
    eff_fn = getattr(host_or_query, "_effective_card_data", None)
    raw_power: Any = None
    if callable(eff_fn):
        try:
            data = eff_fn(card)
            if isinstance(data, Mapping):
                raw_power = data.get("power")
        except Exception:
            pass
    if raw_power is None:
        raw_power = getattr(card, "power", None)
    if raw_power is None:
        db = _resolve_db(host_or_query)
        if db is not None and getattr(card, "oracle_id", None):
            try:
                rec = db.by_oracle_id(card.oracle_id)
                if rec is not None:
                    raw_power = getattr(rec, "power", None)
            except Exception:
                pass
    try:
        if isinstance(raw_power, int) and not isinstance(raw_power, bool):
            power = raw_power
        elif isinstance(raw_power, str):
            stripped = raw_power.strip()
            power = int(stripped) if stripped.lstrip("-").isdigit() else 0
        else:
            power = 0
    except (TypeError, ValueError):
        power = 0
    counters = getattr(card, "counters", None) or {}
    if isinstance(counters, Mapping):
        power += int(counters.get("+1/+1", 0))
        power -= int(counters.get("-1/-1", 0))
    return power


def distinct_powers_controlled(host_or_query: Any, controller: str) -> tuple[int, ...]:
    """Return sorted distinct effective powers among creatures controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    powers: set[int] = set()
    for card in state.cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "phased_out", False):
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if not is_creature_card(host_or_query, card):
            continue
        powers.add(effective_creature_power(host_or_query, card))
    return tuple(sorted(powers))


def legal_basic_land_library_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of basic land cards in ``controller``'s library."""
    state = _resolve_state(host_or_query)
    player = state.players.get(controller)
    if player is None:
        return ()
    lib_ids = set(player.zones.get("library", ()))
    refs: list[str] = []
    for card in state.cards.values():
        if getattr(card, "zone", None) != "library":
            continue
        if card.object_id not in lib_ids and getattr(card, "owner", None) != controller:
            continue
        if getattr(card, "owner", None) != controller:
            continue
        if is_basic_land_card(host_or_query, card):
            refs.append(card.ref)
    refs.sort()
    return tuple(refs)


def creatures_grouped_by_power(host_or_query: Any) -> dict[int, tuple[str, ...]]:
    """Return ``{effective_power: sorted_refs}`` for all creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    groups: dict[int, list[str]] = defaultdict(list)
    for card in state.cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "phased_out", False):
            continue
        if not is_creature_card(host_or_query, card):
            continue
        power = effective_creature_power(host_or_query, card)
        groups[power].append(card.ref)
    return {power: tuple(sorted(refs)) for power, refs in sorted(groups.items())}


def _shuffle_library(sink: Any, player_id: str, reason: str) -> bool:
    shuffle = getattr(sink, "shuffle_library", None)
    if callable(shuffle):
        shuffle(player_id, reason=reason)
        return True
    state = _resolve_state(sink)
    player = state.players.get(player_id)
    if player is None:
        return False
    lib = list(player.zones.get("library", ()))
    rng = getattr(sink, "rng", None) or getattr(state, "rng", None)
    if rng is not None and hasattr(rng, "shuffle"):
        rng.shuffle(lib)
    else:
        seed = getattr(getattr(state, "config", None), "seed", 0)
        random.Random(f"{seed}:{player_id}:{reason}:{len(lib)}").shuffle(lib)
    player.zones["library"] = lib
    return True


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..events import Event

        events.append(
            Event(
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=int(getattr(state, "turn_sequence", 0)),
            )
        )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CelebrateTheHarvestIntent:
    actor: str
    source_ref: str
    stack_ref: str
    selected_refs: tuple[str, ...] = ()
    distinct_power_count: int = 0
    reason: str = "celebrate_the_harvest"


@dataclass(frozen=True, slots=True)
class CelestialJudgmentDestroyIntent:
    actor: str
    source_ref: str
    stack_ref: str
    chosen_refs: tuple[str, ...] = ()
    all_creature_refs: tuple[str, ...] = ()
    distinct_powers: tuple[int, ...] = ()
    reason: str = "celestial_judgment"


P2_B4_07_INTENT_TYPES: tuple[type, ...] = (
    CelebrateTheHarvestIntent,
    CelestialJudgmentDestroyIntent,
)


# ---------------------------------------------------------------------------
# Stack-effect binder (called from stack_effect_binding.py)
# ---------------------------------------------------------------------------

def bind_p2_b4_07_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> Any | None:
    op = raw_effect.get("op")
    if op not in P2_B4_07_OPS:
        return None
    if raw_effect.get("p2_b4_07_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_07 effect version for {op!r}")

    actor = str(
        raw_effect.get("_actor")
        or getattr(item, "controller", None)
        or ""
    )
    source_ref = str(
        raw_effect.get("_source_ref")
        or getattr(item, "ref", None)
        or ""
    )
    stack_ref = str(
        raw_effect.get("_stack_ref")
        or getattr(item, "stack_id", None)
        or getattr(item, "ref", None)
        or ""
    )
    if not actor:
        raise SemanticNodeError(f"{op} requires a valid actor/controller")

    if op == CELEBRATE_THE_HARVEST_SHUFFLE_OP:
        return CelebrateTheHarvestIntent(
            actor=actor,
            source_ref=source_ref,
            stack_ref=stack_ref,
            selected_refs=(),
            distinct_power_count=int(raw_effect.get("_x", 0)),
        )

    if op == CELESTIAL_JUDGMENT_DESTROY_OP:
        return CelestialJudgmentDestroyIntent(
            actor=actor,
            source_ref=source_ref,
            stack_ref=stack_ref,
            chosen_refs=tuple(str(r) for r in (raw_effect.get("_chosen_refs") or ())),
            all_creature_refs=tuple(str(r) for r in (raw_effect.get("_all_creature_refs") or ())),
            distinct_powers=tuple(int(p) for p in (raw_effect.get("_distinct_powers") or ())),
        )

    return None


# ---------------------------------------------------------------------------
# Intent execution (called from creation_execution.py)
# ---------------------------------------------------------------------------

def _execute_celebrate_the_harvest(
    sink: Any,
    intent: CelebrateTheHarvestIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    player = state.players.get(intent.actor)
    moved_refs: list[str] = []
    if player is not None and player.in_game:
        max_count = max(0, int(intent.distinct_power_count))
        for ref in intent.selected_refs[:max_count]:
            card = _card_by_ref(sink, ref)
            if (
                card is None
                or getattr(card, "zone", None) != "library"
                or getattr(card, "owner", None) != intent.actor
                or not is_basic_land_card(sink, card)
            ):
                continue
            sink.move_card(
                card.object_id,
                "battlefield",
                controller=intent.actor,
                tapped=True,
                reason=intent.reason,
                log=False,
            )
            moved_refs.append(card.ref)
        shuffled = _shuffle_library(sink, intent.actor, reason=intent.reason)
    else:
        shuffled = False

    details = {
        "player": intent.actor,
        "source_ref": intent.source_ref,
        "distinct_power_count": int(intent.distinct_power_count),
        "moved_refs": moved_refs,
        "shuffled": shuffled,
    }
    _log_event(
        sink,
        intent.actor,
        CELEBRATE_THE_HARVEST_EVENT,
        f"{CELEBRATE_THE_HARVEST_NAME}: put {len(moved_refs)} basic land(s) onto the battlefield tapped and shuffled.",
        details,
    )
    return intent.actor, details


def _execute_celestial_judgment_destroy(
    sink: Any,
    intent: CelestialJudgmentDestroyIntent,
) -> tuple[str, dict[str, Any]]:
    from .. import destruction

    state = _resolve_state(sink)
    chosen_set = set(intent.chosen_refs)
    to_destroy: list[str] = []
    for card in state.cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "phased_out", False):
            continue
        if not is_creature_card(sink, card):
            continue
        if card.ref in chosen_set:
            continue
        to_destroy.append(card.ref)

    to_destroy.sort()
    destroyed: Any = ()
    if to_destroy:
        destroyed = destruction.destroy_permanent_refs(
            sink,
            tuple(to_destroy),
            actor=intent.actor,
            reason=intent.reason,
        )

    details = {
        "player": intent.actor,
        "source_ref": intent.source_ref,
        "distinct_powers": list(intent.distinct_powers),
        "chosen_refs": sorted(chosen_set),
        "destroyed_refs": to_destroy,
    }
    _log_event(
        sink,
        intent.actor,
        CELESTIAL_JUDGMENT_EVENT,
        f"{CELESTIAL_JUDGMENT_NAME}: chose {len(chosen_set)} creature(s) across {len(intent.distinct_powers)} power(s) and destroyed {len(to_destroy)} creature(s).",
        details,
    )
    return intent.actor, {**details, "result": destroyed}


def execute_p2_b4_07_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, CelebrateTheHarvestIntent):
        return _execute_celebrate_the_harvest(sink, intent)
    if isinstance(intent, CelestialJudgmentDestroyIntent):
        return _execute_celestial_judgment_destroy(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_07 intent: {type(intent).__name__}")


__all__ = [
    "CELEBRATE_THE_HARVEST_CAPABILITY",
    "CELEBRATE_THE_HARVEST_EVENT",
    "CELEBRATE_THE_HARVEST_HANDLER_ID",
    "CELEBRATE_THE_HARVEST_NAME",
    "CELEBRATE_THE_HARVEST_OP",
    "CELEBRATE_THE_HARVEST_ORACLE_ID",
    "CELEBRATE_THE_HARVEST_SHUFFLE_OP",
    "CELEBRATE_THE_HARVEST_TEMPLATE_ID",
    "CELESTIAL_JUDGMENT_CAPABILITY",
    "CELESTIAL_JUDGMENT_DESTROY_OP",
    "CELESTIAL_JUDGMENT_EVENT",
    "CELESTIAL_JUDGMENT_HANDLER_ID",
    "CELESTIAL_JUDGMENT_NAME",
    "CELESTIAL_JUDGMENT_OP",
    "CELESTIAL_JUDGMENT_ORACLE_ID",
    "CELESTIAL_JUDGMENT_TEMPLATE_ID",
    "CelebrateTheHarvestIntent",
    "CelestialJudgmentDestroyIntent",
    "P2_B4_07_INTENT_TYPES",
    "P2_B4_07_OPS",
    "P2_B4_07_ORACLE_IDS",
    "bind_p2_b4_07_effect",
    "creatures_grouped_by_power",
    "distinct_powers_controlled",
    "effective_creature_power",
    "execute_p2_b4_07_intent",
    "is_basic_land_card",
    "is_creature_card",
    "legal_basic_land_library_refs",
]
