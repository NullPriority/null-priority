"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-238`` (``p2-b5-58``).

Cards covered:
1. Judgment Bolt (``aad9f9f2-4c6b-48d0-80bd-77b73a9ea5f1``)
   - ``Judgment Bolt deals 5 damage to target creature and X damage to that
     creature's controller, where X is the number of Equipment you control.``

2. Sahagin (``24310f49-2156-4c0d-b3b1-40ca3182474f``)
   - ``Whenever you cast a noncreature spell, if at least four mana was spent
     to cast it, put a +1/+1 counter on this creature and it can't be blocked
     this turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

JUDGMENT_BOLT_ORACLE_ID = "aad9f9f2-4c6b-48d0-80bd-77b73a9ea5f1"
JUDGMENT_BOLT_NAME = "Judgment Bolt"
JUDGMENT_BOLT_TEMPLATE_ID = "p2-b5-58-judgment-bolt-v1"
JUDGMENT_BOLT_OP = "p2_b5_58_judgment_bolt"
JUDGMENT_BOLT_HANDLER_ID = "choice.p2_b5_58.judgment_bolt.v1"
JUDGMENT_BOLT_CAPABILITY = "spell.judgment_bolt.damage_creature_and_controller_per_equipment"
JUDGMENT_BOLT_EVENT = "p2.b5_58.judgment_bolt.resolved"
JUDGMENT_BOLT_CREATURE_DAMAGE = 5

SAHAGIN_ORACLE_ID = "24310f49-2156-4c0d-b3b1-40ca3182474f"
SAHAGIN_NAME = "Sahagin"
SAHAGIN_TEMPLATE_ID = "p2-b5-58-sahagin-v1"
SAHAGIN_OP = "p2_b5_58_sahagin_trigger"
SAHAGIN_HANDLER_ID = "choice.p2_b5_58.sahagin.v1"
SAHAGIN_CAPABILITY = "trigger.sahagin.noncreature_four_mana_spent_counter_unblockable"
SAHAGIN_EVENT = "p2.b5_58.sahagin.resolved"
SAHAGIN_UNBLOCKABLE_ANNOTATION = "p2_b5_58_sahagin_cant_be_blocked"
SAHAGIN_STATS_KEY = "p2_b5_58_sahagin_riders"
SAHAGIN_MANA_SPENT_THRESHOLD = 4

P2_B5_58_ORACLE_IDS: dict[str, str] = {
    JUDGMENT_BOLT_NAME: JUDGMENT_BOLT_ORACLE_ID,
    SAHAGIN_NAME: SAHAGIN_ORACLE_ID,
}

P2_B5_58_OPS: frozenset[str] = frozenset(
    {
        JUDGMENT_BOLT_OP,
        SAHAGIN_OP,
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
    current_turn = getattr(state, "current_turn", None)
    seq = getattr(current_turn, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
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


def _card_by_object_id_or_ref(host_or_query: Any, ident: str) -> Any | None:
    if not ident:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ident in cards:
        return cards[ident]
    return _card_by_ref(host_or_query, ident)


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _card_type_parts(host_or_query: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    record = _card_record_for(host_or_query, card)
    type_line = getattr(record, "type_line", None) if record is not None else None
    if not type_line:
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, Mapping):
            type_line = annotations.get("type_line")
    if not type_line:
        return set(), set(), set()
    types, subtypes, supertypes = type_parts(str(type_line))
    return set(types), set(subtypes), set(supertypes)


def _is_creature_on_battlefield(host_or_query: Any, card: Any | None) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    types, _, _ = _card_type_parts(host_or_query, card)
    return "creature" in types


def _is_equipment_on_battlefield(host_or_query: Any, card: Any | None) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    _, subtypes, _ = _card_type_parts(host_or_query, card)
    return "equipment" in subtypes


def legal_creature_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures currently on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if _is_creature_on_battlefield(host_or_query, card) and getattr(card, "ref", None)
    ]
    return tuple(sorted(set(refs)))


def count_controlled_equipment(host_or_query: Any, controller: str) -> int:
    """Count Equipment permanents on the battlefield controlled by ``controller``."""
    if not controller:
        return 0
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return sum(
        1
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and _is_equipment_on_battlefield(host_or_query, card)
    )


def _ensure_stats_list(pstate: Any, key: str) -> list[Any]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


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


def _deal_damage_to_player(sink: Any, seat: str, amount: int) -> bool:
    if amount <= 0 or not seat:
        return False
    state = _resolve_state(sink)
    pstate = getattr(state, "players", {}).get(seat)
    if pstate is None:
        return False
    life_before = int(getattr(pstate, "life", 0) or 0)
    pstate.life = life_before - amount
    return True


def _extract_mana_spent(effect: Mapping[str, Any], item: Any | None = None) -> int:
    """Extract committed mana spent to cast the triggering spell."""
    for container in (
        effect,
        getattr(item, "context", None) if item is not None else None,
    ):
        if not isinstance(container, Mapping):
            continue
        for key in ("mana_spent", "spell_mana_spent", "committed_mana_spent"):
            raw = container.get(key)
            if isinstance(raw, int) and not isinstance(raw, bool):
                return raw
    return 0


def _is_noncreature_spell(
    host_or_query: Any,
    effect: Mapping[str, Any],
    item: Any | None = None,
) -> bool:
    """Check whether the triggering cast spell is a noncreature spell."""
    for container in (
        effect,
        getattr(item, "context", None) if item is not None else None,
    ):
        if not isinstance(container, Mapping):
            continue
        if "spell_is_noncreature" in container and isinstance(container["spell_is_noncreature"], bool):
            return container["spell_is_noncreature"]
        type_line = container.get("spell_type_line")
        if isinstance(type_line, str) and type_line.strip():
            types, _, _ = type_parts(type_line)
            return "creature" not in types
        spell_ref = container.get("spell_ref")
        if isinstance(spell_ref, str) and spell_ref:
            card = _card_by_object_id_or_ref(host_or_query, spell_ref)
            if card is not None:
                types, _, _ = _card_type_parts(host_or_query, card)
                if types:
                    return "creature" not in types
    return False


def sahagin_trigger_qualifies(
    host_or_query: Any,
    controller: str,
    effect: Mapping[str, Any],
    item: Any | None = None,
) -> bool:
    """CR 603.4 intervening-if check for Sahagin:
    controller cast a noncreature spell AND at least four mana was spent to cast it.
    """
    caster = None
    for container in (
        effect,
        getattr(item, "context", None) if item is not None else None,
    ):
        if isinstance(container, Mapping):
            candidate = container.get("spell_controller") or container.get("caster")
            if isinstance(candidate, str) and candidate:
                caster = candidate
                break
    if caster is not None and caster != controller:
        return False
    if not _is_noncreature_spell(host_or_query, effect, item):
        return False
    return _extract_mana_spent(effect, item) >= SAHAGIN_MANA_SPENT_THRESHOLD


def is_sahagin_unblockable(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if ``card`` currently has Sahagin's unblockable rider this turn."""
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    seq = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    state = _resolve_state(host_or_query)
    controller = str(getattr(card, "controller", "") or "")
    pstate = getattr(state, "players", {}).get(controller)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return False
    riders = stats.get(SAHAGIN_STATS_KEY)
    if not isinstance(riders, list):
        return False
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    for rider in riders:
        if not isinstance(rider, Mapping):
            continue
        if (
            rider.get("kind") == SAHAGIN_UNBLOCKABLE_ANNOTATION
            and rider.get("source_object_id") == oid
            and rider.get("source_ref") == ref
            and rider.get("turn_sequence") == seq
            and rider.get("cant_be_blocked") is True
        ):
            return True
    return False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class JudgmentBoltIntent:
    controller: str
    source_ref: str
    target_creature_ref: str


@dataclass(frozen=True)
class SahaginTriggerIntent:
    controller: str
    source_ref: str
    turn_sequence: int
    mana_spent: int
    spell_ref: str = ""
    spell_type_line: str = ""


P2_B5_58_INTENT_TYPES = (
    JudgmentBoltIntent,
    SahaginTriggerIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_judgment_bolt(
    sink: Any,
    intent: JudgmentBoltIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_creature_ref)
    if not _is_creature_on_battlefield(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_creature_ref": intent.target_creature_ref,
            "creature_damage": 0,
            "equipment_count": 0,
            "controller_damage": 0,
            "target_controller": "",
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            JUDGMENT_BOLT_EVENT,
            f"{JUDGMENT_BOLT_NAME}: fizzled (target {intent.target_creature_ref} is not a creature on the battlefield)",
            details,
        )
        return actor, details

    # Deal 5 damage to target creature.
    marked_before = int(getattr(target, "marked_damage", 0) or 0)
    target.marked_damage = marked_before + JUDGMENT_BOLT_CREATURE_DAMAGE

    # Count Equipment the caster controls at resolution time (CR 608.2h).
    equipment_count = count_controlled_equipment(sink, actor)
    target_controller = str(getattr(target, "controller", "") or "")
    controller_damage = 0
    if equipment_count > 0 and _deal_damage_to_player(sink, target_controller, equipment_count):
        controller_damage = equipment_count

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_creature_ref": str(target.ref),
        "creature_damage": JUDGMENT_BOLT_CREATURE_DAMAGE,
        "equipment_count": equipment_count,
        "controller_damage": controller_damage,
        "target_controller": target_controller,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        JUDGMENT_BOLT_EVENT,
        f"{JUDGMENT_BOLT_NAME}: dealt {JUDGMENT_BOLT_CREATURE_DAMAGE} to {target.ref} and {controller_damage} to {target_controller}",
        details,
    )
    return actor, details


def _execute_sahagin_trigger(
    sink: Any,
    intent: SahaginTriggerIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    source = _card_by_object_id_or_ref(sink, intent.source_ref)
    if source is None or getattr(source, "zone", None) != "battlefield":
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "counter_added": False,
            "unblockable_applied": False,
            "mana_spent": intent.mana_spent,
            "turn_sequence": intent.turn_sequence,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            SAHAGIN_EVENT,
            f"{SAHAGIN_NAME}: source left battlefield before resolution",
            details,
        )
        return actor, details

    # Put a +1/+1 counter on this creature.
    counters = getattr(source, "counters", None)
    if not isinstance(counters, dict):
        counters = {}
        setattr(source, "counters", counters)
    counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1

    # Mark this creature as unable to be blocked this turn (CR 400.7 rider on PlayerState.stats).
    state = _resolve_state(sink)
    pstate = getattr(state, "players", {}).get(str(getattr(source, "controller", actor) or actor))
    rider = {
        "kind": SAHAGIN_UNBLOCKABLE_ANNOTATION,
        "source_object_id": str(getattr(source, "object_id", "") or ""),
        "source_ref": str(getattr(source, "ref", "") or ""),
        "controller": str(getattr(source, "controller", actor) or actor),
        "cant_be_blocked": True,
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, SAHAGIN_STATS_KEY).append(rider)

    annotations = getattr(source, "annotations", None)
    if isinstance(annotations, dict):
        annotations[SAHAGIN_UNBLOCKABLE_ANNOTATION] = intent.turn_sequence

    details = {
        "source_ref": str(source.ref),
        "controller": actor,
        "counter_added": True,
        "plus_one_counters": counters["+1/+1"],
        "unblockable_applied": True,
        "mana_spent": intent.mana_spent,
        "spell_ref": intent.spell_ref,
        "spell_type_line": intent.spell_type_line,
        "turn_sequence": intent.turn_sequence,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        SAHAGIN_EVENT,
        f"{SAHAGIN_NAME}: added +1/+1 counter (total={counters['+1/+1']}) and marked unblockable this turn",
        details,
    )
    return actor, details


def execute_p2_b5_58_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, JudgmentBoltIntent):
        return _execute_judgment_bolt(sink, intent)
    if isinstance(intent, SahaginTriggerIntent):
        return _execute_sahagin_trigger(sink, intent)
    raise TypeError(f"Unsupported p2_b5_58 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_58_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B5_58_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if op == SAHAGIN_OP:
        bound["mana_spent"] = _extract_mana_spent(raw_effect, item)
        if "spell_ref" not in bound and isinstance(getattr(item, "context", None), Mapping):
            if "spell_ref" in item.context:
                bound["spell_ref"] = item.context["spell_ref"]
        if "spell_type_line" not in bound and isinstance(getattr(item, "context", None), Mapping):
            if "spell_type_line" in item.context:
                bound["spell_type_line"] = item.context["spell_type_line"]
        if "spell_is_noncreature" not in bound and isinstance(getattr(item, "context", None), Mapping):
            if "spell_is_noncreature" in item.context:
                bound["spell_is_noncreature"] = item.context["spell_is_noncreature"]
        if "spell_controller" not in bound and isinstance(getattr(item, "context", None), Mapping):
            if "spell_controller" in item.context:
                bound["spell_controller"] = item.context["spell_controller"]
    return bound
