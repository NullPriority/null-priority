"""Consolidated P2 Stage B runtime module: reanimate_graveyard_01_runtime.

Bundles: p2_b3_18_runtime, p2_b5_28_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError, shared_plus_minus_counter_delta
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state


# === p2_b3_18_runtime ===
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
    if card is None or engine is None:
        return 0
    def _parse_int(val: Any) -> int | None:
        if isinstance(val, bool) or val is None:
            return None
        if isinstance(val, int):
            return val
        if isinstance(val, str) and (s := val.strip()).lstrip("-").isdigit() and s not in ("", "-"):
            return int(s)
        return None
    oid = getattr(card, "object_id", None)
    if oid is not None and callable(fn := getattr(engine, "_numeric_stat", None)):
        try:
            if (v := _parse_int(fn(oid, "power"))) is not None:
                return v
        except Exception:
            pass
    if callable(fn := getattr(engine, "_effective_card_data", None)):
        try:
            eff = fn(card)
            if isinstance(eff, Mapping) and (v := _parse_int(eff.get("power"))) is not None:
                return v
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


# === p2_b5_28_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GRIM_REAPER_ORACLE_ID = "edf429a8-6a4d-4d2a-b0ca-c0c72a0698a3"
GRIM_REAPER_NAME = "Grim Reaper, Lethal Legionnaire"
GRIM_REAPER_MANA_COST = "{3}{B}"
GRIM_REAPER_TEMPLATE_ID = "p2-b5-28-grim-reaper-attacks-v1"
GRIM_REAPER_OP = "p2_b5_28_grim_reaper_attacks"
GRIM_REAPER_HANDLER_ID = "choice.p2_b5_28.grim_reaper_attacks.v1"
GRIM_REAPER_CAPABILITY = (
    "trigger.attacks.optional_pay_reanimate_tapped_attacking_finality"
)
GRIM_REAPER_EVENT_DECLINED = "p2.b5_28.grim_reaper.declined"
GRIM_REAPER_EVENT_CANNOT_PAY = "p2.b5_28.grim_reaper.cannot_pay"
GRIM_REAPER_EVENT_RESOLVED = "p2.b5_28.grim_reaper.reanimated"

HULKS_THUNDERCLAP_ORACLE_ID = "e377059d-a918-462f-920a-6b062bd5fcfd"
HULKS_THUNDERCLAP_NAME = "Hulk's Thunderclap"
HULKS_THUNDERCLAP_BEHOLD_SUBTYPE = "Gamma"
HULKS_THUNDERCLAP_BEHOLD_TEMPLATE_ID = "p2-b5-28-hulks-thunderclap-behold-v1"
HULKS_THUNDERCLAP_TEMPLATE_ID = "p2-b5-28-hulks-thunderclap-v1"
HULKS_THUNDERCLAP_BEHOLD_OP = "p2_b5_28_hulks_thunderclap_behold"
HULKS_THUNDERCLAP_OP = "p2_b5_28_hulks_thunderclap"
HULKS_THUNDERCLAP_BEHOLD_HANDLER_ID = "choice.p2_b5_28.hulks_thunderclap_behold.v1"
HULKS_THUNDERCLAP_HANDLER_ID = "choice.p2_b5_28.hulks_thunderclap.v1"
HULKS_THUNDERCLAP_CAPABILITY = (
    "spell.hulks_thunderclap.bite_conditional_destroy_noncreature_art_ench"
)
BEHOLD_COST_CAPABILITY = "casting.additional_cost.fixed_behold"
HULKS_THUNDERCLAP_BEHOLD_STATS_KEY = "p2_b5_28_hulks_thunderclap_behold"
HULKS_THUNDERCLAP_EVENT_BEHOLD = "p2.b5_28.hulks_thunderclap.behold"
HULKS_THUNDERCLAP_EVENT_DAMAGE = "p2.b5_28.hulks_thunderclap.damage"
HULKS_THUNDERCLAP_EVENT_DESTROYED = "p2.b5_28.hulks_thunderclap.destroyed"

P2_B5_28_ORACLE_IDS: dict[str, str] = {
    GRIM_REAPER_NAME: GRIM_REAPER_ORACLE_ID,
    HULKS_THUNDERCLAP_NAME: HULKS_THUNDERCLAP_ORACLE_ID,
}

P2_B5_28_OPS: frozenset[str] = frozenset(
    {
        GRIM_REAPER_OP,
        HULKS_THUNDERCLAP_BEHOLD_OP,
        HULKS_THUNDERCLAP_OP,
    }
)


# ---------------------------------------------------------------------------
# Lazy behold helper
# ---------------------------------------------------------------------------

def build_hulks_thunderclap_behold_cost() -> Any:
    """Construct the canonical FixedBeholdAdditionalCost('gamma') lazily."""
    from ..creature_subtypes import canonical_creature_subtype
    from ..rules.behold_additional_cost import FixedBeholdAdditionalCost

    return FixedBeholdAdditionalCost(
        subtype=canonical_creature_subtype(HULKS_THUNDERCLAP_BEHOLD_SUBTYPE)
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------



def _card_type_line(card: Any, host_or_query: Any = None) -> str:
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    db = getattr(host_or_query, "card_db", None)
    if db is None:
        engine = getattr(host_or_query, "engine", None)
        db = getattr(engine, "card_db", None)
    if db is not None:
        oid = getattr(card, "oracle_id", None)
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        rec = None
        if oid and hasattr(db, "get_by_oracle_id"):
            rec = db.get_by_oracle_id(oid)
        if rec is None and name and hasattr(db, "lookup"):
            try:
                rec = db.lookup(name)
            except Exception:
                rec = None
        if rec is not None:
            rec_tl = getattr(rec, "type_line", None)
            if isinstance(rec_tl, str) and rec_tl:
                return rec_tl
    return ""


def _card_parts(card: Any, host_or_query: Any = None) -> tuple[set[str], set[str], set[str]]:
    types, subtypes, supertypes = type_parts(_card_type_line(card, host_or_query))
    return set(types), set(subtypes), set(supertypes)


def is_creature_card(card: Any, host_or_query: Any = None) -> bool:
    types, _subtypes, _supertypes = _card_parts(card, host_or_query)
    return "creature" in types


def is_gamma_creature(card: Any, host_or_query: Any = None) -> bool:
    types, subtypes, _supertypes = _card_parts(card, host_or_query)
    return "creature" in types and "gamma" in subtypes


def is_noncreature_artifact_or_enchantment(card: Any, host_or_query: Any = None) -> bool:
    types, _subtypes, _supertypes = _card_parts(card, host_or_query)
    return ("artifact" in types or "enchantment" in types) and "creature" not in types


def _iter_zone_cards(host_or_query: Any, seat: str, zone: str) -> list[Any]:
    state = _resolve_state(host_or_query)
    player = state.players.get(seat)
    if player is None:
        return []
    oids = list(player.zones.get(zone, ()))
    cards: list[Any] = []
    for oid in oids:
        card = state.cards.get(oid)
        if card is not None:
            cards.append(card)
    return cards


def legal_graveyard_creatures(host_or_query: Any, actor: str) -> tuple[str, ...]:
    return tuple(
        card.ref
        for card in _iter_zone_cards(host_or_query, actor, "graveyard")
        if is_creature_card(card, host_or_query)
    )


def legal_controlled_creatures(host_or_query: Any, actor: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    players = getattr(state, "players", None) or {}
    refs: list[str] = []
    for p in players.values():
        for oid in p.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is None:
                continue
            ref = str(getattr(card, "ref", "") or "")
            ctrl = str(getattr(card, "controller", None) or getattr(card, "owner", "") or "")
            if ref and ctrl == actor and is_creature_card(card, host_or_query):
                refs.append(ref)
    return tuple(refs)


def legal_battlefield_creatures(
    host_or_query: Any, *, exclude_ref: str | None = None
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    players = getattr(state, "players", None) or {}
    refs: list[str] = []
    for p in players.values():
        for oid in p.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is None:
                continue
            ref = str(getattr(card, "ref", "") or "")
            if ref and not (exclude_ref and ref == exclude_ref) and is_creature_card(card, host_or_query):
                refs.append(ref)
    return tuple(refs)


def legal_noncreature_art_or_ench(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    refs: list[str] = []
    for player in state.players.values():
        for oid in player.zones.get("battlefield", ()):
            card = state.cards.get(oid)
            if card is None:
                continue
            if is_noncreature_artifact_or_enchantment(card, host_or_query):
                refs.append(card.ref)
    return tuple(refs)


def legal_gamma_behold_candidates(
    host_or_query: Any, actor: str
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return ``(battlefield_gamma_refs, hand_gamma_refs)`` controlled/owned by ``actor``."""
    state = _resolve_state(host_or_query)
    bf_refs: list[str] = []
    for player in state.players.values():
        for oid in player.zones.get("battlefield", ()):
            card = state.cards.get(oid)
            if card is None:
                continue
            controller = card.controller or card.owner
            if controller == actor and is_gamma_creature(card, host_or_query):
                bf_refs.append(card.ref)
    hand_refs = tuple(
        card.ref
        for card in _iter_zone_cards(host_or_query, actor, "hand")
        if is_gamma_creature(card, host_or_query)
    )
    return tuple(bf_refs), hand_refs


def get_effective_creature_power(host_or_query: Any, card: Any) -> int:
    for holder in (host_or_query, getattr(host_or_query, "engine", None)):
        fn = getattr(holder, "effective_power", None)
        if callable(fn):
            try:
                val = fn(card.object_id, _maximum_layer=None)
                if isinstance(val, int) and not isinstance(val, bool):
                    return val
            except TypeError:
                try:
                    val = fn(card.object_id)
                    if isinstance(val, int) and not isinstance(val, bool):
                        return val
                except Exception:
                    pass
            except Exception:
                pass
    raw = getattr(card, "power", None)
    if raw is None:
        db = getattr(host_or_query, "card_db", None)
        if db is None:
            engine = getattr(host_or_query, "engine", None)
            db = getattr(engine, "card_db", None)
        if db is not None:
            oid = getattr(card, "oracle_id", None)
            name = getattr(card, "printed_name", None) or getattr(card, "name", None)
            rec = None
            if oid and hasattr(db, "get_by_oracle_id"):
                rec = db.get_by_oracle_id(oid)
            if rec is None and name and hasattr(db, "lookup"):
                try:
                    rec = db.lookup(name)
                except Exception:
                    rec = None
            if rec is not None:
                raw = getattr(rec, "power", None)
    base = 0
    if isinstance(raw, int) and not isinstance(raw, bool):
        base = raw
    elif isinstance(raw, str):
        try:
            base = int(raw)
        except ValueError:
            base = 0
    return base + shared_plus_minus_counter_delta(card)


def _get_behold_rider(host_or_query: Any, actor: str, stack_ref: str) -> dict[str, Any] | None:
    state = _resolve_state(host_or_query)
    player = state.players.get(actor)
    if player is None:
        return None
    stats = getattr(player, "stats", None)
    if not isinstance(stats, Mapping):
        return None
    riders = stats.get(HULKS_THUNDERCLAP_BEHOLD_STATS_KEY)
    if not isinstance(riders, Mapping):
        return None
    entry = riders.get(stack_ref)
    return dict(entry) if isinstance(entry, Mapping) else None


def _store_behold_rider(
    sink: Any, actor: str, stack_ref: str, payload: Mapping[str, Any]
) -> None:
    state = _resolve_state(sink)
    player = state.players.get(actor)
    if player is None:
        return
    riders = player.stats.setdefault(HULKS_THUNDERCLAP_BEHOLD_STATS_KEY, {})
    riders[stack_ref] = dict(payload)


def _clear_behold_rider(sink: Any, actor: str, stack_ref: str) -> None:
    state = _resolve_state(sink)
    player = state.players.get(actor)
    if player is None:
        return
    riders = player.stats.get(HULKS_THUNDERCLAP_BEHOLD_STATS_KEY)
    if isinstance(riders, dict):
        riders.pop(stack_ref, None)


def _pay_mana_cost(sink: Any, actor: str, mana_cost: str) -> bool:
    """Attempt to pay ``{3}{B}`` (or generic+colored) from ``actor``'s mana pool."""
    state = _resolve_state(sink)
    player = state.players.get(actor)
    if player is None:
        return False
    pool = getattr(player, "mana_pool", None)
    if not isinstance(pool, dict):
        return False

    # Parse simple {3}{B} style symbols
    symbols: list[str] = []
    i = 0
    while i < len(mana_cost):
        if mana_cost[i] == "{":
            end = mana_cost.find("}", i + 1)
            if end == -1:
                return False
            symbols.append(mana_cost[i + 1 : end].upper())
            i = end + 1
        else:
            i += 1

    generic = 0
    colored: list[str] = []
    for sym in symbols:
        if sym.isdigit():
            generic += int(sym)
        else:
            colored.append(sym)

    available = {k.upper(): int(v) for k, v in pool.items() if int(v) > 0}
    for color in colored:
        if available.get(color, 0) < 1:
            return False
        available[color] -= 1

    total_left = sum(available.values())
    if total_left < generic:
        return False

    # Deduct colored first, then colorless 'C', then remaining colors
    remaining = generic
    deduct_order = ["C"] + sorted(k for k in available if k != "C")
    for color in deduct_order:
        if remaining <= 0:
            break
        take = min(available.get(color, 0), remaining)
        available[color] -= take
        remaining -= take

    # Write back preserving original key casing where present
    orig_keys = {k.upper(): k for k in pool}
    for upper_k, new_val in available.items():
        pool[orig_keys.get(upper_k, upper_k)] = new_val
    return True


def _mark_attacking(state: Any, card: Any, defender_seat: str | None) -> None:
    """Attach a reanimated creature to active combat as attacking (CR 508.4)."""
    combat = getattr(state, "combat", None)
    if combat is None:
        return
    attackers = getattr(combat, "attackers", None)
    if isinstance(attackers, list):
        if card.object_id not in attackers:
            attackers.append(card.object_id)
    elif isinstance(attackers, set):
        attackers.add(card.object_id)
    elif isinstance(attackers, dict):
        attackers[card.object_id] = defender_seat

    attacker_defenders = getattr(combat, "attacker_defenders", None)
    if isinstance(attacker_defenders, dict) and defender_seat:
        attacker_defenders[card.object_id] = defender_seat


def _default_defender_seat(state: Any, actor: str) -> str | None:
    combat = getattr(state, "combat", None)
    if combat is not None:
        for attr in ("defending_player", "defender"):
            seat = getattr(combat, attr, None)
            if isinstance(seat, str) and seat and seat != actor:
                return seat
        attacker_defenders = getattr(combat, "attacker_defenders", None)
        if isinstance(attacker_defenders, Mapping):
            for seat in attacker_defenders.values():
                if isinstance(seat, str) and seat and seat != actor:
                    return seat
    for seat in getattr(state, "turn_order", ()):
        if seat != actor:
            return seat
    return None


# ---------------------------------------------------------------------------
# 1. Grim Reaper, Lethal Legionnaire
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GrimReaperReanimateIntent:
    actor: str
    stack_ref: str
    source_ref: str
    card_ref: str | None
    expected_logical_object_id: str | None
    pay_mana: bool = False
    mana_cost: str = GRIM_REAPER_MANA_COST
    counter: str = "finality"
    already_paid: bool = False
    defender_seat: str | None = None
    reason: str = "p2.b5_28.grim_reaper"

    def __post_init__(self) -> None:
        if not self.actor or not self.stack_ref or not self.source_ref:
            raise SemanticNodeError(
                "GrimReaperReanimateIntent requires nonempty actor, stack_ref, and source_ref"
            )
        if self.counter != "finality":
            raise SemanticNodeError("Grim Reaper reanimate counter must be 'finality'")


def execute_grim_reaper_reanimate_intent(
    sink: Any, intent: GrimReaperReanimateIntent
) -> str | None:
    """Optionally pay {3}{B} and return target creature card tapped and attacking with a finality counter."""
    from ..entry_counter_model import EffectEntryCounter
    from .intents import ZoneMoveIntent

    state = _resolve_state(sink)
    if not intent.pay_mana or not intent.card_ref:
        sink._log(
            intent.actor,
            GRIM_REAPER_EVENT_DECLINED,
            "Declined Grim Reaper optional payment.",
            {"stack_ref": intent.stack_ref, "source_ref": intent.source_ref},
        )
        return None

    if not intent.already_paid and not _pay_mana_cost(sink, intent.actor, intent.mana_cost):
        sink._log(
            intent.actor,
            GRIM_REAPER_EVENT_CANNOT_PAY,
            f"Cannot pay {intent.mana_cost} for Grim Reaper.",
            {
                "stack_ref": intent.stack_ref,
                "source_ref": intent.source_ref,
                "mana_cost": intent.mana_cost,
            },
        )
        return None

    card = sink._resolve_object(intent.actor, intent.card_ref, zones={"graveyard"})
    if card is None or card.owner != intent.actor:
        return None
    if (
        intent.expected_logical_object_id is not None
        and getattr(card, "logical_object_id", None) != intent.expected_logical_object_id
    ):
        return None
    if not is_creature_card(card, sink):
        return None

    zone_intent = ZoneMoveIntent(
        actor=intent.actor,
        object_ref=intent.card_ref,
        expected_zones=("graveyard",),
        destination="battlefield",
        reason=intent.reason,
        new_controller=intent.actor,
        tapped_policy="tapped",
        optional_if_missing=True,
        expected_zone_change_counter=card.zone_change_counter,
        effect_entry_counters=(
            EffectEntryCounter(intent.counter, 1, intent.actor, intent.stack_ref, "122.6a"),
        ),
    )
    sink.move_object_intent(zone_intent)

    # Ensure tapped + finality counter state if moved via fallback/minimal test harness
    moved = state.cards.get(card.object_id)
    if moved is not None and moved.zone == "battlefield":
        moved.tapped = True
        if int((getattr(moved, "counters", None) or {}).get("finality", 0) or 0) < 1:
            moved.counters["finality"] = 1
        defender = intent.defender_seat or _default_defender_seat(state, intent.actor)
        _mark_attacking(state, moved, defender)
        sink._log(
            intent.actor,
            GRIM_REAPER_EVENT_RESOLVED,
            "Returned creature tapped and attacking with a finality counter.",
            {
                "stack_ref": intent.stack_ref,
                "source_ref": intent.source_ref,
                "card_ref": intent.card_ref,
                "mana_cost": intent.mana_cost,
                "counter": intent.counter,
                "tapped": True,
                "attacking": True,
                "defender_seat": defender,
            },
        )
        return intent.card_ref
    return None


# ---------------------------------------------------------------------------
# 2. Hulk's Thunderclap
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HulksThunderclapBeholdIntent:
    actor: str
    stack_ref: str
    beheld_ref: str | None = None
    beheld_zone: str | None = None
    subtype: str = HULKS_THUNDERCLAP_BEHOLD_SUBTYPE
    reason: str = "p2.b5_28.hulks_thunderclap_behold"

    def __post_init__(self) -> None:
        if not self.actor or not self.stack_ref:
            raise SemanticNodeError(
                "HulksThunderclapBeholdIntent requires nonempty actor and stack_ref"
            )
        if self.beheld_ref is not None and self.beheld_zone not in {"battlefield", "hand"}:
            raise SemanticNodeError(
                "beheld_zone must be 'battlefield' or 'hand' when beheld_ref is provided"
            )


def execute_hulks_thunderclap_behold_intent(
    sink: Any, intent: HulksThunderclapBeholdIntent
) -> dict[str, Any]:
    """Validate and record optional Gamma behold additional cost (CR 701.4)."""
    behold_cost = build_hulks_thunderclap_behold_cost()
    paid = False
    beheld_ref: str | None = None
    beheld_zone: str | None = None

    if intent.beheld_ref and intent.beheld_zone in {"battlefield", "hand"}:
        card = sink._resolve_object(
            intent.actor, intent.beheld_ref, zones={intent.beheld_zone}
        )
        if card is not None and is_gamma_creature(card, sink):
            if intent.beheld_zone == "battlefield":
                owner_ok = (card.controller or card.owner) == intent.actor
            else:
                owner_ok = card.owner == intent.actor
            if owner_ok:
                paid = True
                beheld_ref = intent.beheld_ref
                beheld_zone = intent.beheld_zone

    record = {
        "paid": paid,
        "subtype": behold_cost.subtype,
        "beheld_ref": beheld_ref,
        "beheld_zone": beheld_zone,
        "revealed": bool(paid and beheld_zone == "hand"),
    }
    _store_behold_rider(sink, intent.actor, intent.stack_ref, record)
    sink._log(
        intent.actor,
        HULKS_THUNDERCLAP_EVENT_BEHOLD,
        (
            f"Beheld a {behold_cost.subtype} creature from {beheld_zone}."
            if paid
            else f"Declined to behold a {behold_cost.subtype} creature."
        ),
        {
            "stack_ref": intent.stack_ref,
            **record,
        },
    )
    return record


@dataclass(frozen=True, slots=True)
class HulksThunderclapResolveIntent:
    actor: str
    stack_ref: str
    source_creature_ref: str | None
    target_creature_ref: str | None
    behold_paid: bool = False
    destroy_target_ref: str | None = None
    reason: str = "p2.b5_28.hulks_thunderclap"

    def __post_init__(self) -> None:
        if not self.actor or not self.stack_ref:
            raise SemanticNodeError(
                "HulksThunderclapResolveIntent requires nonempty actor and stack_ref"
            )
        if (
            self.source_creature_ref
            and self.target_creature_ref
            and self.source_creature_ref == self.target_creature_ref
        ):
            raise SemanticNodeError(
                "Hulk's Thunderclap requires two distinct target creatures"
            )


def execute_hulks_thunderclap_resolve_intent(
    sink: Any, intent: HulksThunderclapResolveIntent
) -> dict[str, Any]:
    """Execute bite damage and optional noncreature artifact/enchantment destruction."""
    from .intents import ZoneMoveIntent

    state = _resolve_state(sink)
    rider = _get_behold_rider(sink, intent.actor, intent.stack_ref)
    behold_paid = bool(intent.behold_paid or (rider and rider.get("paid")))

    damage_dealt = 0
    destroyed_ref: str | None = None

    if intent.source_creature_ref and intent.target_creature_ref:
        src = sink._resolve_object(
            intent.actor, intent.source_creature_ref, zones={"battlefield"}
        )
        dst = sink._resolve_object(
            intent.actor, intent.target_creature_ref, zones={"battlefield"}
        )
        src_valid = (
            src is not None
            and (src.controller or src.owner) == intent.actor
            and is_creature_card(src, sink)
        )
        dst_valid = (
            dst is not None
            and src is not None
            and dst.object_id != src.object_id
            and is_creature_card(dst, sink)
        )
        if src_valid and dst_valid:
            power = get_effective_creature_power(sink, src)
            if power > 0:
                damage_dealt = power
                dst.marked_damage = int(getattr(dst, "marked_damage", 0) or 0) + damage_dealt
                sink._log(
                    intent.actor,
                    HULKS_THUNDERCLAP_EVENT_DAMAGE,
                    f"{src.printed_name} deals {damage_dealt} damage to {dst.printed_name}.",
                    {
                        "stack_ref": intent.stack_ref,
                        "source_ref": intent.source_creature_ref,
                        "target_ref": intent.target_creature_ref,
                        "damage": damage_dealt,
                    },
                )

    if behold_paid and intent.destroy_target_ref:
        target = sink._resolve_object(
            intent.actor, intent.destroy_target_ref, zones={"battlefield"}
        )
        if target is not None and is_noncreature_artifact_or_enchantment(target, sink):
            zone_intent = ZoneMoveIntent(
                actor=intent.actor,
                object_ref=intent.destroy_target_ref,
                expected_zones=("battlefield",),
                destination="graveyard",
                reason="destroy",
                optional_if_missing=True,
                expected_zone_change_counter=target.zone_change_counter,
            )
            sink.move_object_intent(zone_intent)
            moved = state.cards.get(target.object_id)
            if moved is not None and moved.zone == "graveyard":
                destroyed_ref = intent.destroy_target_ref
                sink._log(
                    intent.actor,
                    HULKS_THUNDERCLAP_EVENT_DESTROYED,
                    f"Destroyed {target.printed_name}.",
                    {
                        "stack_ref": intent.stack_ref,
                        "destroyed_ref": destroyed_ref,
                    },
                )

    _clear_behold_rider(sink, intent.actor, intent.stack_ref)
    return {
        "damage_dealt": damage_dealt,
        "behold_paid": behold_paid,
        "destroyed_ref": destroyed_ref,
    }


# ---------------------------------------------------------------------------
# Intent registry & dispatcher
# ---------------------------------------------------------------------------

P2_B5_28_INTENT_TYPES = (
    GrimReaperReanimateIntent,
    HulksThunderclapBeholdIntent,
    HulksThunderclapResolveIntent,
)


def execute_p2_b5_28_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, GrimReaperReanimateIntent):
        return intent.actor, execute_grim_reaper_reanimate_intent(sink, intent)
    if isinstance(intent, HulksThunderclapBeholdIntent):
        return intent.actor, execute_hulks_thunderclap_behold_intent(sink, intent)
    if isinstance(intent, HulksThunderclapResolveIntent):
        return intent.actor, execute_hulks_thunderclap_resolve_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b5_28 intent {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_28_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B5_28_OPS:
        return None
    bound = dict(raw_effect)
    bound.setdefault("player", item.controller)
    bound.setdefault("stack_ref", item.ref)
    if op == GRIM_REAPER_OP:
        bound.setdefault("mana_cost", GRIM_REAPER_MANA_COST)
        bound.setdefault("counter", "finality")
        if getattr(item, "source_object_id", None) is not None:
            state = _resolve_state(host)
            src_card = state.cards.get(item.source_object_id)
            if src_card is not None:
                bound.setdefault("source_ref", src_card.ref)
        return bound
    if op == HULKS_THUNDERCLAP_BEHOLD_OP:
        bound.setdefault("subtype", HULKS_THUNDERCLAP_BEHOLD_SUBTYPE)
        return bound
    if op == HULKS_THUNDERCLAP_OP:
        bound.setdefault("subtype", HULKS_THUNDERCLAP_BEHOLD_SUBTYPE)
        rider = _get_behold_rider(host, item.controller, item.ref)
        if rider is not None:
            bound.setdefault("behold_paid", bool(rider.get("paid")))
        return bound
    return None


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
    "BEHOLD_COST_CAPABILITY",
    "GRIM_REAPER_CAPABILITY",
    "GRIM_REAPER_EVENT_CANNOT_PAY",
    "GRIM_REAPER_EVENT_DECLINED",
    "GRIM_REAPER_EVENT_RESOLVED",
    "GRIM_REAPER_HANDLER_ID",
    "GRIM_REAPER_MANA_COST",
    "GRIM_REAPER_NAME",
    "GRIM_REAPER_OP",
    "GRIM_REAPER_ORACLE_ID",
    "GRIM_REAPER_TEMPLATE_ID",
    "GrimReaperReanimateIntent",
    "HULKS_THUNDERCLAP_BEHOLD_HANDLER_ID",
    "HULKS_THUNDERCLAP_BEHOLD_OP",
    "HULKS_THUNDERCLAP_BEHOLD_STATS_KEY",
    "HULKS_THUNDERCLAP_BEHOLD_SUBTYPE",
    "HULKS_THUNDERCLAP_BEHOLD_TEMPLATE_ID",
    "HULKS_THUNDERCLAP_CAPABILITY",
    "HULKS_THUNDERCLAP_EVENT_BEHOLD",
    "HULKS_THUNDERCLAP_EVENT_DAMAGE",
    "HULKS_THUNDERCLAP_EVENT_DESTROYED",
    "HULKS_THUNDERCLAP_HANDLER_ID",
    "HULKS_THUNDERCLAP_NAME",
    "HULKS_THUNDERCLAP_OP",
    "HULKS_THUNDERCLAP_ORACLE_ID",
    "HULKS_THUNDERCLAP_TEMPLATE_ID",
    "HulksThunderclapBeholdIntent",
    "HulksThunderclapResolveIntent",
    "P2_B5_28_INTENT_TYPES",
    "P2_B5_28_OPS",
    "P2_B5_28_ORACLE_IDS",
    "bind_p2_b5_28_effect",
    "build_hulks_thunderclap_behold_cost",
    "execute_grim_reaper_reanimate_intent",
    "execute_hulks_thunderclap_behold_intent",
    "execute_hulks_thunderclap_resolve_intent",
    "execute_p2_b5_28_intent",
    "get_effective_creature_power",
    "is_creature_card",
    "is_gamma_creature",
    "is_noncreature_artifact_or_enchantment",
    "legal_battlefield_creatures",
    "legal_controlled_creatures",
    "legal_gamma_behold_candidates",
    "legal_graveyard_creatures",
    "legal_noncreature_art_or_ench",
]
