"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-78`` (``p2-b3-18``).

Cards covered:
1. Too Greedily, Too Deep (``af65bbf9-e328-4b8b-8caa-c6dff743867b``, LTC)
   - Sorcery, ``{5}{B}{R}``
   - ``Put target creature card from a graveyard onto the battlefield under your
     control. That creature deals damage equal to its power to each other
     creature.``
2. Trap the Trespassers (``ef72af33-37fc-48ed-90d8-547c90e1609d``, LTC)
   - Instant, ``{2}{U}``
   - ``Secret council — Each player secretly votes for a creature you don't
     control, then those votes are revealed. For each creature with one or more
     votes, put that many stun counters on it, then tap it.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TOO_GREEDILY_ORACLE_ID = "af65bbf9-e328-4b8b-8caa-c6dff743867b"
TOO_GREEDILY_NAME = "Too Greedily, Too Deep"
TOO_GREEDILY_CAPABILITY = "spell.reanimate.too_greedily_too_deep"
TOO_GREEDILY_TEMPLATE_ID = "p2-b3-18-too-greedily-too-deep-v1"
TOO_GREEDILY_OP = "p2_b3_18_too_greedily_too_deep"
TOO_GREEDILY_DEPS: tuple[str, ...] = (
    TOO_GREEDILY_CAPABILITY,
    "damage.batch.fixed_set",
)

TRAP_TRESPASSERS_ORACLE_ID = "ef72af33-37fc-48ed-90d8-547c90e1609d"
TRAP_TRESPASSERS_NAME = "Trap the Trespassers"
TRAP_TRESPASSERS_CAPABILITY = "spell.secret_council.trap_the_trespassers"
TRAP_TRESPASSERS_TEMPLATE_ID = "p2-b3-18-trap-the-trespassers-v1"
TRAP_TRESPASSERS_OP = "p2_b3_18_trap_the_trespassers"
TRAP_TRESPASSERS_VOTE_HANDLER_ID = "choice.p2_b3_18.trap_the_trespassers_vote.v1"
TRAP_TRESPASSERS_DEPS: tuple[str, ...] = (TRAP_TRESPASSERS_CAPABILITY,)
TRAP_TRESPASSERS_BALLOT_ANNOTATION = "p2_b3_18_trap_ballots"
TRAP_TRESPASSERS_REVEAL_EVENT = "semantic.secret_council.revealed"

P2_B3_18_ORACLE_IDS: dict[str, str] = {
    TOO_GREEDILY_NAME: TOO_GREEDILY_ORACLE_ID,
    TRAP_TRESPASSERS_NAME: TRAP_TRESPASSERS_ORACLE_ID,
}

# Only non-choice ops are bound directly in stack_effect_binding;
# TRAP_TRESPASSERS_OP is handled by TrapTheTrespassersVoteChoiceHandler.
P2_B3_18_OPS: frozenset[str] = frozenset({TOO_GREEDILY_OP})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _effective_types(engine: Any, card: Any) -> frozenset[str]:
    try:
        types, _, _ = engine._effective_type_parts(card)
        return frozenset(str(t).casefold() for t in types)
    except Exception:
        pass
    type_line = ""
    try:
        effective = engine._effective_card_data(card)
        type_line = str(effective.get("type_line") or "")
    except Exception:
        pass
    if not type_line:
        record = None
        card_db = getattr(engine, "card_db", None)
        if card_db is not None and getattr(card, "printed_name", None):
            try:
                record = card_db.lookup(card.printed_name)
            except Exception:
                record = None
        if record is not None:
            type_line = str(getattr(record, "type_line", "") or "")
    if not type_line:
        return frozenset()
    parsed_types, _, _ = type_parts(type_line)
    return frozenset(str(t).casefold() for t in parsed_types)


def _is_creature_card_in_graveyard(engine: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "graveyard":
        return False
    return "creature" in _effective_types(engine, card)


def _effective_power(engine: Any, card: Any) -> int:
    try:
        raw = engine._numeric_stat(card.object_id, "power")
        if isinstance(raw, int) and not isinstance(raw, bool):
            return raw
    except Exception:
        pass
    try:
        effective = engine._effective_card_data(card)
        raw_p = effective.get("power")
        if isinstance(raw_p, int) and not isinstance(raw_p, bool):
            return raw_p
        if isinstance(raw_p, str):
            stripped = raw_p.strip()
            if stripped.lstrip("-").isdigit():
                return int(stripped)
    except Exception:
        pass
    return 0


def _emit_event(sink: Any, event_type: str, **payload: Any) -> None:
    actor = payload.get("controller") or payload.get("actor")
    summary = str(payload.get("summary") or payload.get("card") or event_type)
    sink._log(
        actor if type(actor) is str else None,
        event_type,
        summary,
        dict(payload),
    )


def _card_by_ref(engine: Any, ref: str) -> Any | None:
    for card in engine.state.cards.values():
        if card.ref == ref:
            return card
    return None


def _find_ballot_entry(state: Any, ballot_id: str) -> dict[str, Any] | None:
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, list):
        return None
    for entry in annotations:
        if (
            isinstance(entry, dict)
            and entry.get("kind") == TRAP_TRESPASSERS_BALLOT_ANNOTATION
            and entry.get("ballot_id") == ballot_id
        ):
            return entry
    return None


def _ensure_ballot_bucket(state: Any, ballot_id: str) -> dict[str, list[str]]:
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, list):
        annotations = []
        state.annotations = annotations
    entry = _find_ballot_entry(state, ballot_id)
    if entry is None:
        entry = {
            "kind": TRAP_TRESPASSERS_BALLOT_ANNOTATION,
            "ballot_id": ballot_id,
            "ballots": {},
        }
        annotations.append(entry)
    bucket = entry.get("ballots")
    if not isinstance(bucket, dict):
        bucket = {}
        entry["ballots"] = bucket
    return bucket


def _pop_ballot_bucket(state: Any, ballot_id: str) -> dict[str, list[str]]:
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, list):
        return {}
    for idx, entry in enumerate(annotations):
        if (
            isinstance(entry, dict)
            and entry.get("kind") == TRAP_TRESPASSERS_BALLOT_ANNOTATION
            and entry.get("ballot_id") == ballot_id
        ):
            annotations.pop(idx)
            bucket = entry.get("ballots")
            return dict(bucket) if isinstance(bucket, dict) else {}
    return {}


def trap_trespassers_recorded_ballots(state: Any, ballot_id: str) -> dict[str, tuple[str, str]]:
    """Return a copy of currently unrevealed secret ballots (for internal checks/tests)."""
    entry = _find_ballot_entry(state, ballot_id)
    if entry is None:
        return {}
    bucket = entry.get("ballots")
    if not isinstance(bucket, Mapping):
        return {}
    return {str(seat): (str(val[0]), str(val[1])) for seat, val in bucket.items()}


def _extract_target_entry(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> tuple[str | None, str | None]:
    target = raw_effect.get("target")
    if isinstance(target, Mapping):
        ref = target.get("ref")
        lid = target.get("logical_object_id")
        if type(ref) is str and ref:
            if type(lid) is not str or not lid:
                card = _card_by_ref(host, ref)
                lid = card.logical_object_id if card is not None else None
            return ref, lid
    if type(target) is str and target and not target.startswith("$"):
        card = _card_by_ref(host, target)
        return target, (card.logical_object_id if card is not None else None)
    targets = tuple(getattr(item, "targets", ()) or ())
    if targets:
        first = targets[0]
        if isinstance(first, Mapping):
            ref = first.get("ref")
            lid = first.get("logical_object_id")
            if type(ref) is str and ref:
                if type(lid) is not str or not lid:
                    card = _card_by_ref(host, ref)
                    lid = card.logical_object_id if card is not None else None
                return ref, lid
        elif type(first) is str and first:
            card = _card_by_ref(host, first)
            return first, (card.logical_object_id if card is not None else None)
    return None, None


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TooGreedilyReanimateAndDamageIntent:
    actor: str
    stack_ref: str
    target_ref: str | None
    target_logical_object_id: str | None
    reason: str = TOO_GREEDILY_NAME


@dataclass(frozen=True, slots=True)
class TrapTrespassersRecordVoteIntent:
    actor: str
    stack_ref: str
    ballot_id: str
    voter: str
    voted_ref: str
    expected_logical_id: str


@dataclass(frozen=True, slots=True)
class TrapTrespassersRevealAndApplyIntent:
    actor: str
    stack_ref: str
    ballot_id: str
    order: tuple[str, ...]
    candidates: tuple[tuple[str, str], ...]
    reason: str = TRAP_TRESPASSERS_NAME


P2_B3_18_INTENT_TYPES = (
    TooGreedilyReanimateAndDamageIntent,
    TrapTrespassersRecordVoteIntent,
    TrapTrespassersRevealAndApplyIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_too_greedily_reanimate_and_damage(
    sink: Any,
    intent: TooGreedilyReanimateAndDamageIntent,
) -> tuple[str, dict[str, Any]]:
    from ..damage import damage_proposal, resolve_damage_batch

    if not intent.target_ref:
        return intent.actor, {
            "moved_ref": None,
            "power": 0,
            "damaged_refs": (),
            "damage_amount": 0,
            "fizzled": True,
        }

    card = _card_by_ref(sink, intent.target_ref)
    if (
        card is None
        or not _is_creature_card_in_graveyard(sink, card)
        or (
            intent.target_logical_object_id
            and card.logical_object_id != intent.target_logical_object_id
        )
    ):
        return intent.actor, {
            "moved_ref": None,
            "power": 0,
            "damaged_refs": (),
            "damage_amount": 0,
            "fizzled": True,
        }

    moved = sink.move_card(
        card.object_id,
        "battlefield",
        controller=intent.actor,
        reason=intent.reason,
    )
    if moved is None or moved.zone != "battlefield" or getattr(moved, "phased_out", False):
        return intent.actor, {
            "moved_ref": None,
            "power": 0,
            "damaged_refs": (),
            "damage_amount": 0,
            "fizzled": False,
        }

    if "creature" not in _effective_types(sink, moved):
        return intent.actor, {
            "moved_ref": moved.ref,
            "power": 0,
            "damaged_refs": (),
            "damage_amount": 0,
            "fizzled": False,
        }

    power = _effective_power(sink, moved)
    if power <= 0:
        return intent.actor, {
            "moved_ref": moved.ref,
            "power": power,
            "damaged_refs": (),
            "damage_amount": 0,
            "fizzled": False,
        }

    recipients = [
        other
        for other in sink.state.cards.values()
        if other.zone == "battlefield"
        and not getattr(other, "phased_out", False)
        and other.object_id != moved.object_id
        and "creature" in _effective_types(sink, other)
    ]
    recipients.sort(key=lambda c: c.ref)

    if not recipients:
        return intent.actor, {
            "moved_ref": moved.ref,
            "power": power,
            "damaged_refs": (),
            "damage_amount": 0,
            "fizzled": False,
        }

    rev = int(getattr(sink.state, "revision", 0))
    seq = int(getattr(sink.state, "event_sequence", 0)) + 1
    proposals = tuple(
        damage_proposal(
            sink,
            proposal_id=f"damage.too_greedily:{rev}:{seq}:{idx}",
            actor=intent.actor,
            source_ref=moved.ref,
            target=other.ref,
            amount=power,
            combat=False,
            reason=intent.reason,
        )
        for idx, other in enumerate(recipients)
    )
    resolve_damage_batch(sink, proposals)
    return intent.actor, {
        "moved_ref": moved.ref,
        "power": power,
        "damaged_refs": tuple(c.ref for c in recipients),
        "damage_amount": power,
        "fizzled": False,
    }


def execute_trap_trespassers_record_vote(
    sink: Any,
    intent: TrapTrespassersRecordVoteIntent,
) -> tuple[str, dict[str, Any]]:
    # Strictly private write: NO public event is emitted until reveal.
    bucket = _ensure_ballot_bucket(sink.state, intent.ballot_id)
    bucket[intent.voter] = [intent.voted_ref, intent.expected_logical_id]
    return intent.actor, {
        "ballot_id": intent.ballot_id,
        "votes_recorded": len(bucket),
    }


def execute_trap_trespassers_reveal_and_apply(
    sink: Any,
    intent: TrapTrespassersRevealAndApplyIntent,
) -> tuple[str, dict[str, Any]]:
    bucket = _pop_ballot_bucket(sink.state, intent.ballot_id)
    candidate_map = dict(intent.candidates)

    ordered_ballots: list[tuple[str, str | None]] = []
    tally: dict[str, int] = {}
    for seat in intent.order:
        entry = bucket.get(seat)
        if entry is None:
            ordered_ballots.append((seat, None))
            continue
        voted_ref, _expected_lid = entry
        ordered_ballots.append((seat, voted_ref))
        tally[voted_ref] = tally.get(voted_ref, 0) + 1

    # Simultaneous reveal event emitted only after all votes are collected.
    _emit_event(
        sink,
        TRAP_TRESPASSERS_REVEAL_EVENT,
        source=intent.stack_ref,
        card=TRAP_TRESPASSERS_NAME,
        controller=intent.actor,
        ballots=tuple(ordered_ballots),
        tally=tuple(sorted(tally.items())),
    )

    stunned: dict[str, int] = {}
    tapped: list[str] = []
    for ref in sorted(tally):
        votes = tally[ref]
        if votes <= 0:
            continue
        expected_lid = candidate_map.get(ref)
        card = _card_by_ref(sink, ref)
        if (
            card is None
            or card.zone != "battlefield"
            or getattr(card, "phased_out", False)
            or (expected_lid is not None and card.logical_object_id != expected_lid)
        ):
            continue
        card.counters["stun"] = int(card.counters.get("stun", 0)) + votes
        stunned[ref] = votes
        _emit_event(
            sink,
            "counter.placed",
            source=intent.stack_ref,
            target=ref,
            counter="stun",
            count=votes,
            total=card.counters["stun"],
            reason=intent.reason,
        )
        was_tapped = bool(card.tapped)
        card.tapped = True
        tapped.append(ref)
        if not was_tapped:
            _emit_event(
                sink,
                "permanent.tapped",
                source=intent.stack_ref,
                target=ref,
                reason=intent.reason,
            )

    return intent.actor, {
        "ballots": tuple(ordered_ballots),
        "tally": dict(tally),
        "stunned": stunned,
        "tapped": tuple(tapped),
    }


def execute_p2_b3_18_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TooGreedilyReanimateAndDamageIntent):
        return execute_too_greedily_reanimate_and_damage(sink, intent)
    if isinstance(intent, TrapTrespassersRecordVoteIntent):
        return execute_trap_trespassers_record_vote(sink, intent)
    if isinstance(intent, TrapTrespassersRevealAndApplyIntent):
        return execute_trap_trespassers_reveal_and_apply(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b3-18 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_18_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> Any | None:
    op = raw_effect.get("op")
    if op != TOO_GREEDILY_OP:
        return None
    if raw_effect.get("p2_b3_18_version") != 1:
        raise SemanticNodeError("Too Greedily, Too Deep effect version must be 1")
    controller = str(getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError("Too Greedily, Too Deep requires a resolving controller")
    target_ref, target_lid = _extract_target_entry(host, item, raw_effect)
    return TooGreedilyReanimateAndDamageIntent(
        actor=controller,
        stack_ref=str(getattr(item, "ref", "") or ""),
        target_ref=target_ref,
        target_logical_object_id=target_lid,
        reason=str(getattr(item, "label", "") or TOO_GREEDILY_NAME),
    )


__all__ = [
    "P2_B3_18_INTENT_TYPES",
    "P2_B3_18_OPS",
    "P2_B3_18_ORACLE_IDS",
    "TOO_GREEDILY_CAPABILITY",
    "TOO_GREEDILY_DEPS",
    "TOO_GREEDILY_NAME",
    "TOO_GREEDILY_OP",
    "TOO_GREEDILY_ORACLE_ID",
    "TOO_GREEDILY_TEMPLATE_ID",
    "TRAP_TRESPASSERS_BALLOT_ANNOTATION",
    "TRAP_TRESPASSERS_CAPABILITY",
    "TRAP_TRESPASSERS_DEPS",
    "TRAP_TRESPASSERS_NAME",
    "TRAP_TRESPASSERS_OP",
    "TRAP_TRESPASSERS_ORACLE_ID",
    "TRAP_TRESPASSERS_REVEAL_EVENT",
    "TRAP_TRESPASSERS_TEMPLATE_ID",
    "TRAP_TRESPASSERS_VOTE_HANDLER_ID",
    "TooGreedilyReanimateAndDamageIntent",
    "TrapTrespassersRecordVoteIntent",
    "TrapTrespassersRevealAndApplyIntent",
    "bind_p2_b3_18_effect",
    "execute_p2_b3_18_intent",
    "trap_trespassers_recorded_ballots",
]
