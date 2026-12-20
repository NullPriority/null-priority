"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-316`` (``p2-b7-16``).

Cards covered:
1. Wizard's Spellbook (Artifact — Book)
   - ``{T}: Exile target instant or sorcery card from a graveyard. Roll a d20.
     Activate only as a sorcery.``
     ``1—9 | Copy that card. You may cast the copy.``
     ``10—19 | Copy that card. You may cast the copy by paying {1} rather than
     paying its mana cost.``
     ``20 | Copy each card exiled with this artifact. You may cast any number of
     the copies without paying their mana costs.``

2. Oblivion's Hunger (Instant)
   - ``Target creature you control gains indestructible until end of turn. Draw
     a card if that creature has a +1/+1 counter on it.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from ..rules.die_roll_occurrence import FixedDieRollOccurrence, plan_fixed_die_roll
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

WIZARDS_SPELLBOOK_NAME = "Wizard's Spellbook"
WIZARDS_SPELLBOOK_TEMPLATE_ID = "p2-b7-16-wizards-spellbook-v1"
WIZARDS_SPELLBOOK_OP = "p2_b7_16_wizards_spellbook"
WIZARDS_SPELLBOOK_HANDLER_ID = "choice.p2_b7_16.wizards_spellbook.v1"
WIZARDS_SPELLBOOK_CAPABILITY = "activated.wizards_spellbook.exile_graveyard_d20_copy_cast"
WIZARDS_SPELLBOOK_EVENT = "p2.b7_16.wizards_spellbook.resolved"
WIZARDS_SPELLBOOK_STATS_KEY = "p2_b7_16_wizards_spellbook_records"
WIZARDS_SPELLBOOK_EXILED_KEY = "p2_b7_16_wizards_spellbook_exiled"
WIZARDS_SPELLBOOK_COPIES_KEY = "p2_b7_16_wizards_spellbook_copies"
WIZARDS_SPELLBOOK_BRANCH_NORMAL = "copy_that_card_normal_cost"
WIZARDS_SPELLBOOK_BRANCH_PAY_1 = "copy_that_card_pay_1"
WIZARDS_SPELLBOOK_BRANCH_ALL_FREE = "copy_all_exiled_free"
_SPELLBOOK_LEGAL_TYPES: frozenset[str] = frozenset({"instant", "sorcery"})

OBLIVIONS_HUNGER_NAME = "Oblivion's Hunger"
OBLIVIONS_HUNGER_TEMPLATE_ID = "p2-b7-16-oblivions-hunger-v1"
OBLIVIONS_HUNGER_OP = "p2_b7_16_oblivions_hunger"
OBLIVIONS_HUNGER_HANDLER_ID = "choice.p2_b7_16.oblivions_hunger.v1"
OBLIVIONS_HUNGER_CAPABILITY = (
    "spell.oblivions_hunger.target_creature_indestructible_plus1_draw"
)
OBLIVIONS_HUNGER_EVENT = "p2.b7_16.oblivions_hunger.resolved"
OBLIVIONS_HUNGER_STATS_KEY = "p2_b7_16_oblivions_hunger_records"

P2_B7_16_OPS: frozenset[str] = frozenset(
    {
        WIZARDS_SPELLBOOK_OP,
        OBLIVIONS_HUNGER_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def _game_seed(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    config = getattr(state, "config", None)
    seed = getattr(config, "seed", 0)
    return int(seed) if isinstance(seed, int) and not isinstance(seed, bool) else 0


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id and hasattr(card_db, "by_oracle_id"):
        try:
            rec = card_db.by_oracle_id(oracle_id)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    types_found: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        types_found.update(t.lower() for t in types)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added_types = ann.get("added_types")
        if isinstance(added_types, (list, tuple, set, frozenset)):
            types_found.update(
                str(t).strip().lower() for t in added_types if str(t).strip()
            )
    return frozenset(types_found)


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    entry = stats.get(key)
    if not isinstance(entry, list):
        entry = []
        stats[key] = entry
    return entry


def _ensure_stats_dict(pstate: Any, key: str) -> dict[str, Any]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    entry = stats.get(key)
    if not isinstance(entry, dict):
        entry = {}
        stats[key] = entry
    return entry


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if not isinstance(events, list):
        return
    from ..model import Event

    next_id = len(events) + 1
    events.append(
        Event(
            event_id=next_id,
            revision=int(getattr(state, "revision", 0) or 0),
            turn_sequence=_current_turn_sequence(state),
            active_player=str(getattr(state, "active_player", actor) or actor),
            phase=str(getattr(state, "phase", "main1") or "main1"),
            step=str(getattr(state, "step", "main1") or "main1"),
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
    )


def _draw_one_card(sink: Any, controller: str) -> bool:
    """Draw 1 card for ``controller``, returning True iff a card was drawn."""
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return False
    library = pstate.zones.get("library")
    if not library:
        return False
    top_oid = library[-1]
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(top_oid, "hand")
    else:
        library.pop()
        hand = pstate.zones.setdefault("hand", [])
        hand.append(top_oid)
        card = (getattr(state, "cards", None) or {}).get(top_oid)
        if card is not None:
            card.zone = "hand"
            card.controller = controller
    return True


def _move_card_to_exile(sink: Any, card: Any, *, exiling_controller: str) -> None:
    """Exile ``card`` from its current zone, preserving ``exiling_controller``."""
    oid = str(getattr(card, "object_id", ""))
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(
            oid,
            "exile",
            exiling_controller=exiling_controller,
        )
        return

    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    owner = str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")
    old_zone = str(getattr(card, "zone", "") or "")
    owner_state = players.get(owner)
    if owner_state is not None and old_zone:
        src_zone = owner_state.zones.get(old_zone)
        if isinstance(src_zone, list) and oid in src_zone:
            src_zone.remove(oid)
    exile_owner = players.get(owner) or players.get(exiling_controller)
    if exile_owner is not None:
        exile_zone = exile_owner.zones.setdefault("exile", [])
        if oid not in exile_zone:
            exile_zone.append(oid)
    card.zone = "exile"
    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        ann["exiled_by_controller"] = exiling_controller


def _pay_generic_one_mana(pstate: Any) -> bool:
    """Spend ``{1}`` from ``pstate.mana_pool`` if tracked; prefer ``'C'``."""
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, dict):
        return False
    if int(pool.get("C", 0) or 0) > 0:
        pool["C"] = int(pool["C"]) - 1
        return True
    for color in ("W", "U", "B", "R", "G"):
        if int(pool.get(color, 0) or 0) > 0:
            pool[color] = int(pool[color]) - 1
            return True
    return False


# ---------------------------------------------------------------------------
# Wizard's Spellbook helpers
# ---------------------------------------------------------------------------

def wizards_spellbook_roll(
    host_or_query: Any,
    *,
    actor: str,
    source_ref: str,
    stack_ref: str = "",
) -> FixedDieRollOccurrence:
    """Deterministically roll a single d20 for Wizard's Spellbook."""
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(state)
    seed = _game_seed(host_or_query)
    instruction_key = (
        f"p2_b7_16:wizards_spellbook:{source_ref}:{turn_seq}:{stack_ref}"
    )
    return plan_fixed_die_roll(
        20,
        seed=seed,
        instruction_key=instruction_key,
        seat=actor,
        rolls=1,
        ignore_lowest=0,
    )


def wizards_spellbook_branch(result: int) -> str:
    """Return the branch name for Wizard's Spellbook's d20 roll table."""
    if type(result) is not int or not (1 <= result <= 20):
        raise SemanticNodeError(
            f"{WIZARDS_SPELLBOOK_NAME} d20 roll must be an int in 1..20, got {result!r}"
        )
    if result <= 9:
        return WIZARDS_SPELLBOOK_BRANCH_NORMAL
    if result <= 19:
        return WIZARDS_SPELLBOOK_BRANCH_PAY_1
    return WIZARDS_SPELLBOOK_BRANCH_ALL_FREE


def wizards_spellbook_alt_cost(branch: str) -> str:
    """Return the cast cost mode corresponding to a Spellbook branch."""
    if branch == WIZARDS_SPELLBOOK_BRANCH_NORMAL:
        return "normal"
    if branch == WIZARDS_SPELLBOOK_BRANCH_PAY_1:
        return "pay_1"
    if branch == WIZARDS_SPELLBOOK_BRANCH_ALL_FREE:
        return "free"
    raise SemanticNodeError(f"Unknown {WIZARDS_SPELLBOOK_NAME} branch: {branch!r}")


def wizards_spellbook_is_legal_target(host_or_query: Any, card: Any | None) -> bool:
    """Return True iff ``card`` is an instant or sorcery card in a graveyard."""
    if card is None:
        return False
    if getattr(card, "zone", None) != "graveyard":
        return False
    return bool(_card_types(host_or_query, card) & _SPELLBOOK_LEGAL_TYPES)


def wizards_spellbook_exiled_refs(
    host_or_query: Any,
    controller: str,
    source_ref: str,
) -> tuple[str, ...]:
    """Return refs of cards linked as exiled with ``source_ref`` (CR 607.2a)."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return ()
    mapping = stats.get(WIZARDS_SPELLBOOK_EXILED_KEY)
    if not isinstance(mapping, Mapping):
        return ()
    raw = mapping.get(source_ref)
    if not isinstance(raw, list):
        return ()
    return tuple(str(r) for r in raw if r)


def wizards_spellbook_record_exiled(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    card_ref: str,
) -> tuple[str, ...]:
    """Record ``card_ref`` as exiled with ``source_ref`` on ``PlayerState.stats``."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None or not card_ref:
        return ()
    mapping = _ensure_stats_dict(pstate, WIZARDS_SPELLBOOK_EXILED_KEY)
    refs = mapping.get(source_ref)
    if not isinstance(refs, list):
        refs = []
        mapping[source_ref] = refs
    if card_ref not in refs:
        refs.append(card_ref)
    return tuple(refs)


def wizards_spellbook_legal_target_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all instant/sorcery cards currently in any graveyard."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return tuple(
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and wizards_spellbook_is_legal_target(host_or_query, card)
    )


# ---------------------------------------------------------------------------
# Oblivion's Hunger helpers
# ---------------------------------------------------------------------------

def creature_plus_one_counter_count(card: Any) -> int:
    """Return the number of ``+1/+1`` counters on ``card``."""
    if card is None:
        return 0
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        val = counters.get("+1/+1", 0)
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            return val
    return 0


def oblivions_hunger_is_legal_target(
    host_or_query: Any,
    controller: str,
    card: Any | None,
) -> bool:
    """Return True iff ``card`` is a creature on the battlefield controlled by ``controller``."""
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if str(getattr(card, "controller", "") or "") != controller:
        return False
    return "creature" in _card_types(host_or_query, card)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class WizardsSpellbookIntent:
    controller: str
    source_ref: str
    target_ref: str = ""
    d20_roll: int | None = None
    cast_copy_refs: tuple[str, ...] = ()
    target_legal: bool = True
    capability: str = WIZARDS_SPELLBOOK_CAPABILITY

    def __post_init__(self) -> None:
        if self.d20_roll is not None and (
            type(self.d20_roll) is not int or not (1 <= self.d20_roll <= 20)
        ):
            raise SemanticNodeError(
                f"{WIZARDS_SPELLBOOK_NAME} d20_roll must be an int in 1..20, got {self.d20_roll!r}"
            )


@dataclass(frozen=True)
class OblivionsHungerIntent:
    controller: str
    source_ref: str
    target_ref: str = ""
    capability: str = OBLIVIONS_HUNGER_CAPABILITY


P2_B7_16_INTENT_TYPES = (
    WizardsSpellbookIntent,
    OblivionsHungerIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_wizards_spellbook(
    sink: Any,
    intent: WizardsSpellbookIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)

    if not intent.target_legal or not intent.target_ref:
        details: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "exiled_ref": "",
            "d20_roll": None,
            "branch": "",
            "alt_cost": "",
            "copied_refs": [],
            "cast_refs": [],
            "mana_paid_count": 0,
            "reason": "target_illegal",
        }
        if pstate is not None:
            _ensure_stats_list(pstate, WIZARDS_SPELLBOOK_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            WIZARDS_SPELLBOOK_EVENT,
            f"{WIZARDS_SPELLBOOK_NAME}: target illegal",
            details,
        )
        return intent.controller, details

    target_card = _card_by_ref(sink, intent.target_ref)
    if not wizards_spellbook_is_legal_target(sink, target_card):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "exiled_ref": "",
            "d20_roll": None,
            "branch": "",
            "alt_cost": "",
            "copied_refs": [],
            "cast_refs": [],
            "mana_paid_count": 0,
            "reason": "target_illegal_on_resolution",
        }
        if pstate is not None:
            _ensure_stats_list(pstate, WIZARDS_SPELLBOOK_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            WIZARDS_SPELLBOOK_EVENT,
            f"{WIZARDS_SPELLBOOK_NAME}: target no longer legal on resolution",
            details,
        )
        return intent.controller, details

    # Exile target instant/sorcery card from graveyard and link it to this artifact.
    _move_card_to_exile(sink, target_card, exiling_controller=intent.controller)
    all_exiled = wizards_spellbook_record_exiled(
        sink,
        intent.controller,
        intent.source_ref,
        intent.target_ref,
    )

    if intent.d20_roll is None:
        occ = wizards_spellbook_roll(
            sink,
            actor=intent.controller,
            source_ref=intent.source_ref,
            stack_ref=intent.target_ref,
        )
        d20_roll = int(occ.results[0])
    else:
        d20_roll = intent.d20_roll

    branch = wizards_spellbook_branch(d20_roll)
    alt_cost = wizards_spellbook_alt_cost(branch)

    if branch == WIZARDS_SPELLBOOK_BRANCH_ALL_FREE:
        copied_refs = list(all_exiled)
    else:
        copied_refs = [intent.target_ref]

    copied_set = set(copied_refs)
    cast_refs: list[str] = []
    mana_paid_count = 0
    seen_cast: set[str] = set()
    for ref in intent.cast_copy_refs:
        if ref not in copied_set or ref in seen_cast:
            continue
        seen_cast.add(ref)
        if alt_cost == "pay_1" and pstate is not None:
            pool = getattr(pstate, "mana_pool", None)
            if isinstance(pool, dict):
                if not _pay_generic_one_mana(pstate):
                    continue
                mana_paid_count += 1
        cast_refs.append(ref)

    if pstate is not None:
        copy_records = _ensure_stats_list(pstate, WIZARDS_SPELLBOOK_COPIES_KEY)
        for ref in cast_refs:
            copy_records.append(
                {
                    "source_ref": intent.source_ref,
                    "copied_ref": ref,
                    "controller": intent.controller,
                    "alt_cost": alt_cost,
                    "d20_roll": d20_roll,
                    "turn_sequence": _current_turn_sequence(state),
                }
            )

    details = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "exiled_ref": intent.target_ref,
        "d20_roll": d20_roll,
        "branch": branch,
        "alt_cost": alt_cost,
        "copied_refs": copied_refs,
        "cast_refs": cast_refs,
        "mana_paid_count": mana_paid_count,
        "reason": f"{branch}_cast_{len(cast_refs)}" if cast_refs else f"{branch}_declined",
    }
    if pstate is not None:
        _ensure_stats_list(pstate, WIZARDS_SPELLBOOK_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        WIZARDS_SPELLBOOK_EVENT,
        f"{WIZARDS_SPELLBOOK_NAME}: rolled {d20_roll} ({branch}), cast {len(cast_refs)} copy/copies",
        details,
    )
    return intent.controller, details


def _execute_oblivions_hunger(
    sink: Any,
    intent: OblivionsHungerIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    target_card = _card_by_ref(sink, intent.target_ref) if intent.target_ref else None

    if not oblivions_hunger_is_legal_target(sink, intent.controller, target_card):
        details: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "gained_indestructible": False,
            "has_plus_one_counter": False,
            "drew_card": False,
            "reason": "target_illegal",
        }
        if pstate is not None:
            _ensure_stats_list(pstate, OBLIVIONS_HUNGER_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            OBLIVIONS_HUNGER_EVENT,
            f"{OBLIVIONS_HUNGER_NAME}: target illegal",
            details,
        )
        return intent.controller, details

    # Grant indestructible until end of turn.
    ann = getattr(target_card, "annotations", None)
    if not isinstance(ann, dict):
        ann = {}
        setattr(target_card, "annotations", ann)
    eot_keywords = ann.setdefault("eot_keywords", [])
    if isinstance(eot_keywords, list) and "indestructible" not in eot_keywords:
        eot_keywords.append("indestructible")
    ann["indestructible_until_eot"] = True
    ann["indestructible_turn_sequence"] = _current_turn_sequence(state)

    has_counter = creature_plus_one_counter_count(target_card) > 0
    drew_card = False
    if has_counter:
        drew_card = _draw_one_card(sink, intent.controller)

    if drew_card:
        reason = "indestructible_and_drew_card"
    elif has_counter:
        reason = "indestructible_library_empty"
    else:
        reason = "indestructible_no_counter"

    details = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "gained_indestructible": True,
        "has_plus_one_counter": has_counter,
        "drew_card": drew_card,
        "reason": reason,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, OBLIVIONS_HUNGER_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        OBLIVIONS_HUNGER_EVENT,
        f"{OBLIVIONS_HUNGER_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_16_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, WizardsSpellbookIntent):
        return _execute_wizards_spellbook(sink, intent)
    if isinstance(intent, OblivionsHungerIntent):
        return _execute_oblivions_hunger(sink, intent)
    raise TypeError(f"Unsupported p2_b7_16 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_16_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_16_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == WIZARDS_SPELLBOOK_OP:
            for key in ("target_ref", "target_card_ref", "d20_roll_override"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
            if "target_ref" not in bound and "target_card_ref" in bound:
                bound["target_ref"] = bound["target_card_ref"]
        elif op == OBLIVIONS_HUNGER_OP:
            for key in ("target_ref", "target_creature_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
            if "target_ref" not in bound and "target_creature_ref" in bound:
                bound["target_ref"] = bound["target_creature_ref"]

    return bound
