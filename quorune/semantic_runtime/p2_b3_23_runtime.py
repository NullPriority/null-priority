"""Stage B runtime handlers, binders, and intents for P2 Batch ``p2-b3-23`` (``p2-sb-83``).

Covers 2 single-card bundles:
1. Rise and Shine (``59925461-99f5-4217-8343-49c9b1ce24c1``, ``{1}{U}`` Sorcery)
   - Target noncreature artifact you control becomes a 0/0 artifact creature.
     Put four +1/+1 counters on each artifact that became a creature this way.
   - Overload ``{4}{U}{U}`` (CR 702.96a): replaces "target" with "each" and
     targets nothing (bypasses shroud/hexproof).
   - CR 613.1d (Layer 4 type-changing), CR 613.4b (Layer 7b base P/T 0/0),
     CR 122.1a (+1/+1 counters).
2. Saint Traft and Rem Karolus (``3a1be8b3-16e2-4fae-bea7-3a98f2f9db38``, ``{U}{R}{W}`` Legendary Creature)
   - Whenever Saint Traft and Rem Karolus becomes tapped, create a 1/1 red Human
     creature token if this is the first time this ability has resolved this turn.
     If it's the second time, create a 1/1 blue Spirit creature token with flying.
     If it's the third time, create a 4/4 white Angel creature token with flying.
   - Whenever you cast a spell that has convoke, untap Saint Traft and Rem Karolus.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..model import CardInstance, Event
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

RISE_AND_SHINE_NAME = "Rise and Shine"
RISE_AND_SHINE_ORACLE_ID = "59925461-99f5-4217-8343-49c9b1ce24c1"
RISE_AND_SHINE_RESOLVE_OP = "p2_b3_23_rise_and_shine_resolve"
RISE_AND_SHINE_OVERLOAD_OP = "p2_b3_23_rise_and_shine_overload"
RISE_AND_SHINE_OVERLOAD_COST = "{4}{U}{U}"
RISE_AND_SHINE_TEMPLATE_ID = "p2-b3-23-rise-and-shine-resolve-v1"
RISE_AND_SHINE_OVERLOAD_TEMPLATE_ID = "p2-b3-23-rise-and-shine-overload-v1"
RISE_AND_SHINE_CAPABILITY = "spell.rise_and_shine.animate_and_counters"
RISE_AND_SHINE_DEPS: tuple[str, ...] = (
    "casting.alternative_cost.overload_fixed_mana",
)
RISE_AND_SHINE_TARGET_HANDLER_ID = "choice.p2-b3-23.rise-and-shine-target.v1"
RISE_AND_SHINE_ANIMATION_ANNOTATION = "rise_and_shine_animated"
RISE_AND_SHINE_COUNTER_AMOUNT = 4

SAINT_TRAFT_NAME = "Saint Traft and Rem Karolus"
SAINT_TRAFT_ORACLE_ID = "3a1be8b3-16e2-4fae-bea7-3a98f2f9db38"
SAINT_TRAFT_TAP_OP = "p2_b3_23_saint_traft_tap_trigger"
SAINT_TRAFT_CONVOKE_UNTAP_OP = "p2_b3_23_saint_traft_convoke_untap"
SAINT_TRAFT_TAP_TEMPLATE_ID = "p2-b3-23-saint-traft-rem-karolus-tap-token-v1"
SAINT_TRAFT_CONVOKE_TEMPLATE_ID = "p2-b3-23-saint-traft-rem-karolus-convoke-untap-v1"
SAINT_TRAFT_TAP_CAPABILITY = "trigger.permanent_tap.saint_traft_rem_karolus_tokens"
SAINT_TRAFT_CONVOKE_CAPABILITY = "trigger.spell_cast.saint_traft_rem_karolus_convoke_untap"
SAINT_TRAFT_TAP_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "trigger.placement.apnap",
)
SAINT_TRAFT_CONVOKE_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)
SAINT_TRAFT_RESOLUTION_COUNTS_ANNOTATION = "saint_traft_rem_karolus_tap_resolutions"

P2_B3_23_OPS = frozenset({
    RISE_AND_SHINE_RESOLVE_OP,
    RISE_AND_SHINE_OVERLOAD_OP,
    SAINT_TRAFT_TAP_OP,
    SAINT_TRAFT_CONVOKE_UNTAP_OP,
})

P2_B3_23_CAPABILITIES: tuple[str, ...] = (
    RISE_AND_SHINE_CAPABILITY,
    SAINT_TRAFT_TAP_CAPABILITY,
    SAINT_TRAFT_CONVOKE_CAPABILITY,
)

P2_B3_23_ORACLE_IDS: dict[str, str] = {
    RISE_AND_SHINE_NAME: RISE_AND_SHINE_ORACLE_ID,
    SAINT_TRAFT_NAME: SAINT_TRAFT_ORACLE_ID,
}

_REMINDER_RE = re.compile(r"\([^)]*\)")
_CONVOKE_LINE_RE = re.compile(r"^\s*convoke\b", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _strip_reminder_text(text: str) -> str:
    return _REMINDER_RE.sub("", text or "").strip()


def _emit_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    changed_objects: list[str] | tuple[str, ...] = (),
    changed_players: list[str] | tuple[str, ...] = (),
    visibility: str = "public",
) -> Event:
    state = sink.state
    state.event_sequence = int(getattr(state, "event_sequence", 0)) + 1
    event = Event(
        event_id=state.event_sequence,
        revision=int(getattr(state, "revision", 0)),
        turn_sequence=int(getattr(state, "turn_sequence", 0)),
        active_player=getattr(state, "active_player", None),
        phase=str(getattr(state, "phase", "")),
        step=str(getattr(state, "step", "")),
        actor=actor,
        code=code,
        summary=summary,
        details=dict(details),
        visibility=visibility,
        importance=1,
        changed_objects=list(changed_objects),
        changed_players=list(changed_players),
    )
    state.events.append(event)
    updater = getattr(sink, "_update_yield_change_epochs", None)
    if callable(updater):
        updater(event)
    return event


def _effective_type_line(card_db: Any, card: CardInstance) -> str:
    ann = card.annotations if isinstance(card.annotations, Mapping) else {}
    tl = ann.get("type_line")
    if isinstance(tl, str) and tl.strip():
        return tl
    if card_db is not None:
        try:
            rec = card_db.lookup(card.printed_name)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _build_type_line(supertypes: set[str], types: set[str], subtypes: set[str]) -> str:
    left_parts = [*sorted(supertypes), *sorted(types)]
    left = " ".join(left_parts)
    if subtypes:
        return f"{left} \u2014 {' '.join(sorted(subtypes))}"
    return left


def _find_card_by_object_id(state: Any, object_id: str | None) -> CardInstance | None:
    if not object_id:
        return None
    return state.cards.get(object_id)


def _find_card_by_ref(state: Any, ref: str | None) -> CardInstance | None:
    if not ref:
        return None
    for card in state.cards.values():
        if getattr(card, "ref", None) == ref or getattr(card, "object_id", None) == ref:
            return card
    return None


def _is_on_battlefield(state: Any, card: CardInstance | None) -> bool:
    if card is None:
        return False
    if card.zone != "battlefield":
        return False
    owner_or_ctrl = card.controller or card.owner
    player = state.players.get(owner_or_ctrl)
    if player is None:
        return False
    return card.object_id in player.zones.get("battlefield", ())


def _next_timestamp(sink: Any) -> int:
    state = sink.state
    current = int(getattr(state, "timestamp_sequence", 0)) + 1
    if hasattr(state, "timestamp_sequence"):
        state.timestamp_sequence = current
    return current


# ---------------------------------------------------------------------------
# Rise and Shine helpers
# ---------------------------------------------------------------------------

def is_noncreature_artifact_p2_b3_23(card_db: Any, card: CardInstance) -> bool:
    """Return True iff ``card`` is currently an artifact and NOT a creature."""
    tl = _effective_type_line(card_db, card)
    types, _subtypes, _supertypes = type_parts(tl)
    lower_types = {t.lower() for t in types}
    if "artifact" not in lower_types:
        return False
    if "creature" in lower_types:
        return False
    return True


def eligible_rise_and_shine_artifacts(host: Any, controller: str) -> list[CardInstance]:
    """Return all noncreature artifacts on the battlefield controlled by ``controller``."""
    state = host.state
    card_db = getattr(host, "card_db", None)
    player = state.players.get(controller)
    if player is None:
        return []
    result: list[CardInstance] = []
    for oid in player.zones.get("battlefield", ()):
        card = state.cards.get(oid)
        if card is None:
            continue
        if card.controller != controller:
            continue
        if getattr(card, "phased_out", False):
            continue
        if is_noncreature_artifact_p2_b3_23(card_db, card):
            result.append(card)
    return result


def animate_artifact_rise_and_shine(sink: Any, card: CardInstance) -> dict[str, Any]:
    """Apply permanent Layer 4 (Artifact Creature) + Layer 7b (base 0/0) and add 4 +1/+1 counters.

    Caller must have already verified that ``card`` is a noncreature artifact on
    the battlefield.
    """
    card_db = getattr(sink, "card_db", None)
    old_tl = _effective_type_line(card_db, card)
    types, subtypes, supertypes = type_parts(old_tl)
    new_types = {t.title() for t in types} | {"Artifact", "Creature"}
    new_tl = _build_type_line({s.title() for s in supertypes}, new_types, {st.title() for st in subtypes})

    ann = dict(card.annotations) if isinstance(card.annotations, Mapping) else {}
    ann["type_line"] = new_tl
    ann[RISE_AND_SHINE_ANIMATION_ANNOTATION] = True
    ann["base_power"] = 0
    ann["base_toughness"] = 0
    ann["power"] = "0"
    ann["toughness"] = "0"
    card.annotations = ann

    prev_counters = int(card.counters.get("+1/+1", 0))
    new_counters = prev_counters + RISE_AND_SHINE_COUNTER_AMOUNT
    card.counters["+1/+1"] = new_counters

    return {
        "object_id": card.object_id,
        "ref": card.ref,
        "old_type_line": old_tl,
        "new_type_line": new_tl,
        "base_power": 0,
        "base_toughness": 0,
        "counters_added": RISE_AND_SHINE_COUNTER_AMOUNT,
        "total_plus_one_counters": new_counters,
        "effective_power": new_counters,
        "effective_toughness": new_counters,
    }


# ---------------------------------------------------------------------------
# Saint Traft and Rem Karolus helpers
# ---------------------------------------------------------------------------

def saint_traft_token_spec_for_resolution(ordinal: int) -> dict[str, Any] | None:
    """Return the token definition for the ``ordinal``-th resolution this turn.

    - 1st resolution: 1/1 red Human creature token
    - 2nd resolution: 1/1 blue Spirit creature token with flying
    - 3rd resolution: 4/4 white Angel creature token with flying
    - 4th+ (or <= 0): None (no token created)
    """
    if ordinal == 1:
        return {
            "name": "Human",
            "type_line": "Token Creature \u2014 Human",
            "colors": ["R"],
            "subtypes": ["Human"],
            "power": 1,
            "toughness": 1,
            "keywords": [],
            "oracle_text": "",
        }
    if ordinal == 2:
        return {
            "name": "Spirit",
            "type_line": "Token Creature \u2014 Spirit",
            "colors": ["U"],
            "subtypes": ["Spirit"],
            "power": 1,
            "toughness": 1,
            "keywords": ["flying"],
            "oracle_text": "Flying",
        }
    if ordinal == 3:
        return {
            "name": "Angel",
            "type_line": "Token Creature \u2014 Angel",
            "colors": ["W"],
            "subtypes": ["Angel"],
            "power": 4,
            "toughness": 4,
            "keywords": ["flying"],
            "oracle_text": "Flying",
        }
    return None


def saint_traft_tap_resolution_count(card: CardInstance, turn_sequence: int) -> int:
    """Return how many times this permanent's tap trigger has resolved on ``turn_sequence``."""
    ann = card.annotations if isinstance(card.annotations, Mapping) else {}
    counts = ann.get(SAINT_TRAFT_RESOLUTION_COUNTS_ANNOTATION)
    if not isinstance(counts, Mapping):
        return 0
    return int(counts.get(str(int(turn_sequence)), 0))


def record_saint_traft_tap_resolution(card: CardInstance, turn_sequence: int) -> int:
    """Increment and return the resolution ordinal for ``turn_sequence`` on ``card``."""
    ann = dict(card.annotations) if isinstance(card.annotations, Mapping) else {}
    raw_counts = ann.get(SAINT_TRAFT_RESOLUTION_COUNTS_ANNOTATION)
    counts = dict(raw_counts) if isinstance(raw_counts, Mapping) else {}
    key = str(int(turn_sequence))
    next_count = int(counts.get(key, 0)) + 1
    counts[key] = next_count
    ann[SAINT_TRAFT_RESOLUTION_COUNTS_ANNOTATION] = counts
    card.annotations = ann
    return next_count


def spell_has_convoke_p2_b3_23(card_db: Any, spell: Any) -> bool:
    """Return True iff ``spell`` (CardInstance, StackItem, CardRecord, or Mapping) has convoke."""
    if spell is None:
        return False

    # 1. Explicit keywords attribute / dict entry
    kws: Any = None
    if isinstance(spell, Mapping):
        kws = spell.get("keywords")
    else:
        kws = getattr(spell, "keywords", None)
        if kws is None:
            ann = getattr(spell, "annotations", None)
            if isinstance(ann, Mapping):
                kws = ann.get("keywords")
    if isinstance(kws, (list, tuple, set, frozenset)):
        if any(str(k).strip().lower() == "convoke" for k in kws):
            return True

    # 2. Oracle text check (reminder text stripped)
    text: str | None = None
    if isinstance(spell, Mapping):
        raw_text = spell.get("oracle_text")
        if isinstance(raw_text, str):
            text = raw_text
    else:
        raw_text = getattr(spell, "oracle_text", None)
        if isinstance(raw_text, str):
            text = raw_text
        else:
            ann = getattr(spell, "annotations", None)
            if isinstance(ann, Mapping) and isinstance(ann.get("oracle_text"), str):
                text = ann["oracle_text"]

    if text:
        for line in _strip_reminder_text(text).splitlines():
            if _CONVOKE_LINE_RE.match(line):
                return True

    # 3. Fallback to card_db lookup by printed_name / name / label
    if card_db is not None:
        name: str | None = None
        if isinstance(spell, Mapping):
            for k in ("printed_name", "name", "label"):
                v = spell.get(k)
                if isinstance(v, str) and v.strip():
                    name = v.strip()
                    break
        else:
            for attr in ("printed_name", "name", "label"):
                v = getattr(spell, attr, None)
                if isinstance(v, str) and v.strip():
                    name = v.strip()
                    break
        if name:
            try:
                rec = card_db.lookup(name)
            except Exception:
                rec = None
            if rec is not None:
                rec_kws = getattr(rec, "keywords", ()) or ()
                if any(str(k).strip().lower() == "convoke" for k in rec_kws):
                    return True
                rec_text = getattr(rec, "oracle_text", "") or ""
                for line in _strip_reminder_text(rec_text).splitlines():
                    if _CONVOKE_LINE_RE.match(line):
                        return True
    return False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RiseAndShineResolveIntent:
    actor: str
    stack_ref: str
    overloaded: bool = False
    target_object_id: str | None = None
    target_ref: str | None = None


@dataclass(frozen=True, slots=True)
class SaintTraftTapTokenIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None = None
    source_ref: str | None = None


@dataclass(frozen=True, slots=True)
class SaintTraftConvokeUntapIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None = None
    source_ref: str | None = None
    spell_ref: str | None = None
    spell_name: str | None = None


P2_B3_23_INTENT_TYPES: tuple[type, ...] = (
    RiseAndShineResolveIntent,
    SaintTraftTapTokenIntent,
    SaintTraftConvokeUntapIntent,
)


# ---------------------------------------------------------------------------
# Effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_23_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_23_OPS:
        return None

    controller = str(raw_effect.get("player") or getattr(item, "controller", "") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")

    ctx = getattr(item, "context", None)
    ctx_map = ctx if isinstance(ctx, Mapping) else {}

    if op == RISE_AND_SHINE_OVERLOAD_OP:
        return {
            "op": RISE_AND_SHINE_OVERLOAD_OP,
            "p2_b3_23_version": 1,
            "player": controller,
            "overload_cost": RISE_AND_SHINE_OVERLOAD_COST,
            "noop": True,
        }

    if op == RISE_AND_SHINE_RESOLVE_OP:
        overloaded = bool(raw_effect.get("overloaded") or ctx_map.get("overloaded"))
        target_object_id = raw_effect.get("target_object_id") or ctx_map.get("target_object_id")
        target_ref = raw_effect.get("target_ref") or ctx_map.get("target_ref")
        candidates = eligible_rise_and_shine_artifacts(host, controller)
        return {
            "op": RISE_AND_SHINE_RESOLVE_OP,
            "p2_b3_23_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(getattr(item, "ref", "") or ""),
            "overloaded": overloaded,
            "target_object_id": target_object_id,
            "target_ref": target_ref,
            "eligible_refs": tuple(c.ref for c in candidates),
            "eligible_object_ids": tuple(c.object_id for c in candidates),
        }

    if op == SAINT_TRAFT_TAP_OP:
        source_object_id = raw_effect.get("source_object_id") or ctx_map.get("source_object_id")
        source_ref = raw_effect.get("source_ref") or ctx_map.get("source_ref") or getattr(item, "source_ref", None)
        return {
            "op": SAINT_TRAFT_TAP_OP,
            "p2_b3_23_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(getattr(item, "ref", "") or ""),
            "source_object_id": source_object_id,
            "source_ref": source_ref,
        }

    if op == SAINT_TRAFT_CONVOKE_UNTAP_OP:
        source_object_id = raw_effect.get("source_object_id") or ctx_map.get("source_object_id")
        source_ref = raw_effect.get("source_ref") or ctx_map.get("source_ref") or getattr(item, "source_ref", None)
        spell_ref = raw_effect.get("spell_ref") or ctx_map.get("spell_ref")
        spell_name = raw_effect.get("spell_name") or ctx_map.get("spell_name")
        return {
            "op": SAINT_TRAFT_CONVOKE_UNTAP_OP,
            "p2_b3_23_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(getattr(item, "ref", "") or ""),
            "source_object_id": source_object_id,
            "source_ref": source_ref,
            "spell_ref": spell_ref,
            "spell_name": spell_name,
        }

    return None


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_rise_and_shine(sink: Any, intent: RiseAndShineResolveIntent) -> tuple[str, dict[str, Any]]:
    state = sink.state
    card_db = getattr(sink, "card_db", None)
    animated: list[dict[str, Any]] = []

    if intent.overloaded:
        # CR 702.96a: Overload replaces "target" with "each" (targets nothing).
        targets = eligible_rise_and_shine_artifacts(sink, intent.actor)
        for card in targets:
            info = animate_artifact_rise_and_shine(sink, card)
            animated.append(info)
            _emit_event(
                sink,
                intent.actor,
                "permanent.animate",
                f"{card.printed_name} becomes a 0/0 artifact creature with four +1/+1 counters.",
                {
                    "source": RISE_AND_SHINE_NAME,
                    "stack_ref": intent.stack_ref,
                    "overloaded": True,
                    **info,
                },
                changed_objects=(card.object_id,),
            )
    else:
        card = _find_card_by_object_id(state, intent.target_object_id) or _find_card_by_ref(state, intent.target_ref)
        if (
            card is not None
            and _is_on_battlefield(state, card)
            and card.controller == intent.actor
            and not getattr(card, "phased_out", False)
            and is_noncreature_artifact_p2_b3_23(card_db, card)
        ):
            info = animate_artifact_rise_and_shine(sink, card)
            animated.append(info)
            _emit_event(
                sink,
                intent.actor,
                "permanent.animate",
                f"{card.printed_name} becomes a 0/0 artifact creature with four +1/+1 counters.",
                {
                    "source": RISE_AND_SHINE_NAME,
                    "stack_ref": intent.stack_ref,
                    "overloaded": False,
                    **info,
                },
                changed_objects=(card.object_id,),
            )
        else:
            _emit_event(
                sink,
                intent.actor,
                "effect.target.skipped",
                f"Rise and Shine target is no longer a legal noncreature artifact controlled by {intent.actor}.",
                {
                    "source": RISE_AND_SHINE_NAME,
                    "stack_ref": intent.stack_ref,
                    "overloaded": False,
                    "reason": "illegal_or_missing_target",
                },
            )

    return intent.actor, {
        "overloaded": intent.overloaded,
        "animated_count": len(animated),
        "animated": animated,
    }


def _execute_saint_traft_tap_token(sink: Any, intent: SaintTraftTapTokenIntent) -> tuple[str, dict[str, Any]]:
    state = sink.state
    turn_seq = int(getattr(state, "turn_sequence", 0))
    source = _find_card_by_object_id(state, intent.source_object_id) or _find_card_by_ref(state, intent.source_ref)

    if source is None:
        return intent.actor, {"ordinal": 0, "created_token_ref": None, "reason": "source_not_found"}

    ordinal = record_saint_traft_tap_resolution(source, turn_seq)
    spec = saint_traft_token_spec_for_resolution(ordinal)
    if spec is None:
        _emit_event(
            sink,
            intent.actor,
            "trigger.saint_traft.no_token",
            f"Saint Traft and Rem Karolus tap trigger resolved (ordinal {ordinal} this turn); no token created.",
            {
                "source": SAINT_TRAFT_NAME,
                "source_object_id": source.object_id,
                "source_ref": source.ref,
                "turn_sequence": turn_seq,
                "ordinal": ordinal,
            },
        )
        return intent.actor, {"ordinal": ordinal, "created_token_ref": None, "token_spec": None}

    token_id = sink._next_ref("T") if hasattr(sink, "_next_ref") else f"T{len(state.cards) + 1}"
    ts = _next_timestamp(sink)
    seats = list(state.turn_order)
    token_card = CardInstance(
        object_id=token_id,
        ref=token_id,
        oracle_id=SAINT_TRAFT_ORACLE_ID,
        printed_name=spec["name"],
        owner=intent.actor,
        controller=intent.actor,
        zone="battlefield",
        is_token=True,
        zone_timestamp=ts,
        entered_battlefield_turn_sequence=turn_seq,
        known_to=seats,
        revealed_to=seats,
        annotations={
            "type_line": spec["type_line"],
            "colors": list(spec["colors"]),
            "subtypes": list(spec["subtypes"]),
            "power": str(spec["power"]),
            "toughness": str(spec["toughness"]),
            "base_power": spec["power"],
            "base_toughness": spec["toughness"],
            "keywords": list(spec["keywords"]),
            "oracle_text": spec["oracle_text"],
            "created_by_oracle_id": SAINT_TRAFT_ORACLE_ID,
        },
    )
    state.cards[token_id] = token_card
    state.players[intent.actor].zones["battlefield"].append(token_id)

    _emit_event(
        sink,
        intent.actor,
        "token.created",
        f"Created a {spec['power']}/{spec['toughness']} {spec['name']} creature token.",
        {
            "source": SAINT_TRAFT_NAME,
            "source_object_id": source.object_id,
            "source_ref": source.ref,
            "stack_ref": intent.stack_ref,
            "turn_sequence": turn_seq,
            "ordinal": ordinal,
            "token_ref": token_id,
            "token_name": spec["name"],
            "token_colors": list(spec["colors"]),
            "token_power": spec["power"],
            "token_toughness": spec["toughness"],
            "token_keywords": list(spec["keywords"]),
        },
        changed_objects=(token_id,),
    )
    return intent.actor, {
        "ordinal": ordinal,
        "created_token_ref": token_id,
        "created_token_object_id": token_id,
        "token_spec": spec,
    }


def _execute_saint_traft_convoke_untap(sink: Any, intent: SaintTraftConvokeUntapIntent) -> tuple[str, dict[str, Any]]:
    state = sink.state
    source = _find_card_by_object_id(state, intent.source_object_id) or _find_card_by_ref(state, intent.source_ref)

    if source is None or not _is_on_battlefield(state, source):
        return intent.actor, {"untapped": False, "reason": "source_not_on_battlefield"}

    was_tapped = bool(source.tapped)
    if not was_tapped:
        return intent.actor, {"untapped": False, "reason": "already_untapped"}

    source.tapped = False
    _emit_event(
        sink,
        intent.actor,
        "permanent.untap",
        f"Untapped {source.printed_name}.",
        {
            "source": SAINT_TRAFT_NAME,
            "source_object_id": source.object_id,
            "source_ref": source.ref,
            "stack_ref": intent.stack_ref,
            "spell_ref": intent.spell_ref,
            "spell_name": intent.spell_name,
        },
        changed_objects=(source.object_id,),
    )
    return intent.actor, {"untapped": True, "source_ref": source.ref, "source_object_id": source.object_id}


def execute_p2_b3_23_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, RiseAndShineResolveIntent):
        return _execute_rise_and_shine(sink, intent)
    if isinstance(intent, SaintTraftTapTokenIntent):
        return _execute_saint_traft_tap_token(sink, intent)
    if isinstance(intent, SaintTraftConvokeUntapIntent):
        return _execute_saint_traft_convoke_untap(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_23 intent: {type(intent).__name__}")


__all__ = [
    "P2_B3_23_CAPABILITIES",
    "P2_B3_23_INTENT_TYPES",
    "P2_B3_23_OPS",
    "P2_B3_23_ORACLE_IDS",
    "RISE_AND_SHINE_ANIMATION_ANNOTATION",
    "RISE_AND_SHINE_CAPABILITY",
    "RISE_AND_SHINE_COUNTER_AMOUNT",
    "RISE_AND_SHINE_DEPS",
    "RISE_AND_SHINE_NAME",
    "RISE_AND_SHINE_ORACLE_ID",
    "RISE_AND_SHINE_OVERLOAD_COST",
    "RISE_AND_SHINE_OVERLOAD_OP",
    "RISE_AND_SHINE_OVERLOAD_TEMPLATE_ID",
    "RISE_AND_SHINE_RESOLVE_OP",
    "RISE_AND_SHINE_TARGET_HANDLER_ID",
    "RISE_AND_SHINE_TEMPLATE_ID",
    "RiseAndShineResolveIntent",
    "SAINT_TRAFT_CAPABILITY",
    "SAINT_TRAFT_CONVOKE_CAPABILITY",
    "SAINT_TRAFT_CONVOKE_DEPS",
    "SAINT_TRAFT_CONVOKE_TEMPLATE_ID",
    "SAINT_TRAFT_CONVOKE_UNTAP_OP",
    "SAINT_TRAFT_NAME",
    "SAINT_TRAFT_ORACLE_ID",
    "SAINT_TRAFT_RESOLUTION_COUNTS_ANNOTATION",
    "SAINT_TRAFT_TAP_CAPABILITY",
    "SAINT_TRAFT_TAP_DEPS",
    "SAINT_TRAFT_TAP_OP",
    "SAINT_TRAFT_TAP_TEMPLATE_ID",
    "SaintTraftConvokeUntapIntent",
    "SaintTraftTapTokenIntent",
    "animate_artifact_rise_and_shine",
    "bind_p2_b3_23_effect",
    "eligible_rise_and_shine_artifacts",
    "execute_p2_b3_23_intent",
    "is_noncreature_artifact_p2_b3_23",
    "record_saint_traft_tap_resolution",
    "saint_traft_tap_resolution_count",
    "saint_traft_token_spec_for_resolution",
    "spell_has_convoke_p2_b3_23",
]
