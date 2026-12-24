"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-64`` (``p2-b3-04``).

Cards covered:
1. The War Doctor (``d97553bf-6763-4a7b-8d82-1b438a22aa62``, WHO)
   - Node 0: Whenever one or more other permanents phase out and whenever one
     or more other cards are put into exile from anywhere, put a time counter
     on The War Doctor.
     (CR 111.6: tokens are not cards; ruling 68815: if The War Doctor phases
     out at the same time as other permanents, its first ability does not
     trigger.)
   - Node 1: Whenever The War Doctor attacks, it deals damage equal to the
     number of time counters on it to any target. If a creature dealt damage
     this way would die this turn, exile it instead.
     (Ruling 68814: target chosen on attack trigger; time counters checked on
     resolution using LKI if The War Doctor has left the battlefield; uses
     ``resolve_damage_batch`` and ``commit_damage_death_exile``.)
2. This Is How It Ends (``53467cf4-5db2-4b9c-af2b-03b044c558cd``, WHO)
   - Node 0: Target creature's owner shuffles it into their library, then faces
     a villainous choice — They lose 5 life, or they shuffle another creature
     they own into their library.
     (CR 701.20a, 701.55a-c; ruling 26641: owner may always choose either
     option even if one or both are impossible.)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..damage import DamageError, recipient_snapshot, resolve_damage_batch, source_snapshot
from ..damage_death_exile_model import DamageDeathExileScope
from ..damage_values import DamageProposal
from ..replacement.immutable import FrozenMap
from ..rules.damage_death_exile import commit_damage_death_exile
from ..rules.p2_common import apnap_order
from .context import card_has_semantic_capability, SemanticNodeError
from .intents import IntentPlan, ShuffleLibraryIntent
from .zone_move_intent import ZoneMoveIntent

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

THE_WAR_DOCTOR_ORACLE_ID = "d97553bf-6763-4a7b-8d82-1b438a22aa62"
THE_WAR_DOCTOR_NAME = "The War Doctor"
THE_WAR_DOCTOR_TIME_COUNTER_OP = "p2_b3_04_war_doctor_time_counter"
THE_WAR_DOCTOR_TIME_COUNTER_CAPABILITY = "trigger.the_war_doctor.phase_out_or_exile_time_counter"
THE_WAR_DOCTOR_TIME_COUNTER_TEMPLATE_ID = "p2-b3-04-the-war-doctor-time-counter-v1"
THE_WAR_DOCTOR_TIME_COUNTER_DEPS: tuple[str, ...] = (
    "trigger.placement.apnap",
    "counter.add.fixed_permanent",
)

THE_WAR_DOCTOR_ATTACK_OP = "p2_b3_04_war_doctor_attack_damage"
THE_WAR_DOCTOR_ATTACK_CAPABILITY = "trigger.the_war_doctor.attack_time_counter_damage_exile"
THE_WAR_DOCTOR_ATTACK_TEMPLATE_ID = "p2-b3-04-the-war-doctor-attack-damage-v1"
THE_WAR_DOCTOR_ATTACK_HANDLER_ID = "choice.p2_b3_04.the_war_doctor_attack_target.v1"
THE_WAR_DOCTOR_ATTACK_DEPS: tuple[str, ...] = (
    "trigger.placement.apnap",
    "damage.followup.exile_on_death",
    "target.revalidate_resolution",
)

THIS_IS_HOW_IT_ENDS_ORACLE_ID = "53467cf4-5db2-4b9c-af2b-03b044c558cd"
THIS_IS_HOW_IT_ENDS_NAME = "This Is How It Ends"
THIS_IS_HOW_IT_ENDS_OP = "p2_b3_04_this_is_how_it_ends"
THIS_IS_HOW_IT_ENDS_CAPABILITY = "spell.this_is_how_it_ends.shuffle_owner_villainous_choice"
THIS_IS_HOW_IT_ENDS_TEMPLATE_ID = "p2-b3-04-this-is-how-it-ends-resolve-v1"
THIS_IS_HOW_IT_ENDS_HANDLER_ID = "choice.p2_b3_04.this_is_how_it_ends.v1"
THIS_IS_HOW_IT_ENDS_DEPS: tuple[str, ...] = (
    "library.shuffle.fixed_controller",
    "life.change.effect",
    "target.revalidate_resolution",
)

THIS_IS_HOW_IT_ENDS_OPTIONS: tuple[str, ...] = (
    "lose_5_life",
    "shuffle_another_creature",
)

P2_B3_04_ORACLE_IDS: dict[str, str] = {
    THE_WAR_DOCTOR_NAME: THE_WAR_DOCTOR_ORACLE_ID,
    THIS_IS_HOW_IT_ENDS_NAME: THIS_IS_HOW_IT_ENDS_ORACLE_ID,
}

P2_B3_04_OPS: frozenset[str] = frozenset(
    {
        THE_WAR_DOCTOR_TIME_COUNTER_OP,
        THE_WAR_DOCTOR_ATTACK_OP,
        THIS_IS_HOW_IT_ENDS_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _card_by_ref(host: Any, ref: str) -> Any | None:
    if not ref:
        return None
    for card in host.state.cards.values():
        if card.ref == ref:
            return card
    return host.state.cards.get(ref)


def _card_type_line(host: Any, card: Any) -> str:
    if hasattr(host, "_effective_card_data"):
        eff = host._effective_card_data(card)
        tl = str(eff.get("type_line") or "")
        if tl:
            return tl
    db = getattr(host, "card_db", None)
    if db is not None:
        rec = db.by_oracle_id(getattr(card, "oracle_id", ""))
        if rec is not None:
            return str(getattr(rec, "type_line", "") or "")
    return ""


def _effective_types(host: Any, card: Any) -> set[str]:
    tl = _card_type_line(host, card)
    if not tl:
        return set()
    types, _, _ = type_parts(tl)
    return {str(t).casefold() for t in types}


def _effective_keywords(host: Any, card: Any) -> set[str]:
    if hasattr(host, "_effective_card_data"):
        eff = host._effective_card_data(card)
        kws = eff.get("keywords") or ()
        return {str(k).casefold() for k in kws}
    return set()


def is_legal_creature_target(host: Any, card: Any | None, *, actor: str) -> bool:
    """Return True if ``card`` is a legal creature target on the battlefield."""
    if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
        return False
    types = _effective_types(host, card)
    if "creature" not in types:
        return False
    kws = _effective_keywords(host, card)
    if "shroud" in kws:
        return False
    if "hexproof" in kws and card.controller != actor:
        return False
    return True


def is_legal_any_target_permanent(host: Any, card: Any | None, *, actor: str) -> bool:
    """Return True if ``card`` is a legal creature, planeswalker, or battle target."""
    if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
        return False
    types = _effective_types(host, card)
    if not (types & {"creature", "planeswalker", "battle"}):
        return False
    kws = _effective_keywords(host, card)
    if "shroud" in kws:
        return False
    if "hexproof" in kws and card.controller != actor:
        return False
    return True


def owned_other_creatures_on_battlefield(
    host: Any,
    owner: str,
    *,
    excluded_logical_object_id: str | None,
) -> list[Any]:
    """Return all creatures currently on the battlefield owned by ``owner``
    except the object with ``excluded_logical_object_id`` (not phased out)."""
    result: list[Any] = []
    for seat in host.state.turn_order:
        for oid in host.state.players[seat].zones["battlefield"]:
            card = host.state.cards.get(oid)
            if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
                continue
            if card.owner != owner:
                continue
            if excluded_logical_object_id and card.logical_object_id == excluded_logical_object_id:
                continue
            if "creature" in _effective_types(host, card):
                result.append(card)
    return result


def _war_doctor_source_card(host: Any, item: Any) -> Any | None:
    source_oid = getattr(item, "source_object_id", None)
    if source_oid:
        card = host.state.cards.get(source_oid)
        if card is not None:
            return card
    source_ref = getattr(item, "source_ref", None) or (getattr(item, "context", None) or {}).get("source_ref")
    if source_ref:
        return _card_by_ref(host, str(source_ref))
    return None


def _war_doctor_time_counters(host: Any, item: Any) -> int:
    """Return current time counters on The War Doctor, or LKI snapshot if it left the battlefield."""
    ctx = getattr(item, "context", None) or {}
    source_oid = getattr(item, "source_object_id", None)
    source_logical = ctx.get("source_logical_object_id")
    card = host.state.cards.get(source_oid) if source_oid else None
    if card is None and ctx.get("source_ref"):
        card = _card_by_ref(host, str(ctx["source_ref"]))
    if (
        card is not None
        and card.zone == "battlefield"
        and (not source_logical or card.logical_object_id == source_logical)
    ):
        return max(0, int(card.counters.get("time", 0)))
    # LKI fallback (Scryfall ruling 68814)
    lki = ctx.get("_source_time_counters")
    if isinstance(lki, int) and lki >= 0:
        return lki
    if card is not None and isinstance(card.counters.get("time", 0), int):
        return max(0, int(card.counters.get("time", 0)))
    return 0


def _active_war_doctors(host: Any) -> list[Any]:
    """Return all live, unphased The War Doctor permanents in APNAP order."""
    turn_order = tuple(host.state.turn_order)
    if not turn_order:
        return []
    active = host.state.active_player
    if active not in turn_order:
        active = turn_order[0]
    seats = list(apnap_order(turn_order, active))
    result: list[Any] = []
    for seat in seats:
        if seat not in host.state.players:
            continue
        for oid in host.state.players[seat].zones["battlefield"]:
            card = host.state.cards.get(oid)
            if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
                continue
            if card_has_semantic_capability(card, (THE_WAR_DOCTOR_TIME_COUNTER_CAPABILITY, THE_WAR_DOCTOR_ATTACK_CAPABILITY)):
                result.append(card)
    return result


# ---------------------------------------------------------------------------
# Batch trigger helpers for The War Doctor's first ability
# ---------------------------------------------------------------------------

def war_doctor_phase_out_triggers(
    host: Any,
    phased_out_cards: Sequence[Any],
) -> list[Any]:
    """Compute which The War Doctor permanents trigger on a simultaneous phase-out batch.

    Per Scryfall ruling 68815: if The War Doctor phases out at the same time as
    any other permanents, its first ability won't trigger.
    "One or more other permanents": at most one trigger per War Doctor per batch.
    """
    phased_ids = {getattr(c, "object_id", None) for c in phased_out_cards if c is not None}
    phased_logical = {getattr(c, "logical_object_id", None) for c in phased_out_cards if c is not None}
    if not phased_ids:
        return []
    triggered: list[Any] = []
    for doc in _active_war_doctors(host):
        if doc.object_id in phased_ids or doc.logical_object_id in phased_logical:
            continue
        other_exists = any(
            getattr(c, "object_id", None) != doc.object_id
            and getattr(c, "logical_object_id", None) != doc.logical_object_id
            for c in phased_out_cards
            if c is not None
        )
        if other_exists:
            triggered.append(doc)
    return triggered


def war_doctor_exile_triggers(
    host: Any,
    exiled_cards: Sequence[Any],
) -> list[Any]:
    """Compute which The War Doctor permanents trigger on a simultaneous exile batch.

    CR 111.6: tokens are NOT cards, so exiling only tokens does not trigger The War Doctor.
    "One or more other cards": at most one trigger per War Doctor per batch, and
    The War Doctor does not trigger on itself being exiled.
    """
    non_token_cards = [
        c for c in exiled_cards
        if c is not None
        and not (getattr(c, "is_token", False) or getattr(c, "token", False))
        and getattr(c, "is_card_object", True)
    ]
    if not non_token_cards:
        return []
    triggered: list[Any] = []
    for doc in _active_war_doctors(host):
        other_exists = any(
            getattr(c, "object_id", None) != doc.object_id
            and getattr(c, "logical_object_id", None) != doc.logical_object_id
            for c in non_token_cards
        )
        if other_exists:
            triggered.append(doc)
    return triggered


def apply_war_doctor_time_counter_for_phase_out(
    host: Any,
    phased_out_cards: Sequence[Any],
) -> list[str]:
    """Award 1 time counter to each qualifying War Doctor for a simultaneous phase-out batch."""
    awarded: list[str] = []
    for doc in war_doctor_phase_out_triggers(host, phased_out_cards):
        doc.counters["time"] = int(doc.counters.get("time", 0)) + 1
        awarded.append(doc.ref)
        host._log(
            doc.controller,
            "counter.add",
            f"Put a time counter on {doc.printed_name} (permanent phased out).",
            {"object": doc.ref, "counter": "time", "amount": 1, "total": doc.counters["time"]},
            importance=1,
        )
    return awarded


def apply_war_doctor_time_counter_for_exile(
    host: Any,
    exiled_cards: Sequence[Any],
) -> list[str]:
    """Award 1 time counter to each qualifying War Doctor for a simultaneous exile batch."""
    awarded: list[str] = []
    for doc in war_doctor_exile_triggers(host, exiled_cards):
        doc.counters["time"] = int(doc.counters.get("time", 0)) + 1
        awarded.append(doc.ref)
        host._log(
            doc.controller,
            "counter.add",
            f"Put a time counter on {doc.printed_name} (card put into exile).",
            {"object": doc.ref, "counter": "time", "amount": 1, "total": doc.counters["time"]},
            importance=1,
        )
    return awarded


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WarDoctorTimeCounterIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    expected_logical_object_id: str
    reason: str = "The War Doctor time counter"


@dataclass(frozen=True, slots=True)
class WarDoctorAttackDamageIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_ref: str
    source_logical_object_id: str
    target_kind: str  # "player" | "permanent"
    target_id: str  # seat name or card ref
    expected_target_logical_id: str | None
    lki_time_counters: int
    reason: str = "The War Doctor attack damage"


@dataclass(frozen=True, slots=True)
class ThisIsHowItEndsShuffleTargetIntent:
    actor: str
    stack_ref: str
    target_ref: str
    expected_logical_object_id: str
    owner: str
    reason: str = "This Is How It Ends"


@dataclass(frozen=True, slots=True)
class ThisIsHowItEndsLifeLossIntent:
    actor: str
    stack_ref: str
    player: str
    amount: int
    reason: str = "This Is How It Ends villainous choice"


@dataclass(frozen=True, slots=True)
class ThisIsHowItEndsShuffleSecondIntent:
    actor: str
    stack_ref: str
    target_ref: str
    expected_logical_object_id: str
    owner: str
    reason: str = "This Is How It Ends villainous choice"


P2_B3_04_INTENT_TYPES: tuple[type, ...] = (
    WarDoctorTimeCounterIntent,
    WarDoctorAttackDamageIntent,
    ThisIsHowItEndsShuffleTargetIntent,
    ThisIsHowItEndsLifeLossIntent,
    ThisIsHowItEndsShuffleSecondIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_war_doctor_time_counter_intent(
    sink: Any,
    intent: WarDoctorTimeCounterIntent,
) -> tuple[str, int]:
    card = sink.state.cards.get(intent.source_object_id)
    if (
        card is None
        or card.zone != "battlefield"
        or getattr(card, "phased_out", False)
        or (intent.expected_logical_object_id and card.logical_object_id != intent.expected_logical_object_id)
    ):
        return intent.actor, 0
    card.counters["time"] = int(card.counters.get("time", 0)) + 1
    sink._log(
        card.controller,
        "counter.add",
        f"Put a time counter on {card.printed_name}.",
        {"object": card.ref, "counter": "time", "amount": 1, "total": card.counters["time"]},
        importance=1,
    )
    return intent.actor, card.counters["time"]


def execute_war_doctor_attack_damage_intent(
    sink: Any,
    intent: WarDoctorAttackDamageIntent,
) -> tuple[str, int]:
    # Revalidate target legality at resolution (CR 608.2b)
    if intent.target_kind == "player":
        if intent.target_id not in sink.active_seats:
            return intent.actor, 0
        target_ref = intent.target_id
    elif intent.target_kind == "permanent":
        target_card = _card_by_ref(sink, intent.target_id)
        if (
            target_card is None
            or (
                intent.expected_target_logical_id
                and target_card.logical_object_id != intent.expected_target_logical_id
            )
            or not is_legal_any_target_permanent(sink, target_card, actor=intent.actor)
        ):
            return intent.actor, 0
        target_ref = target_card.ref
    else:
        raise SemanticNodeError(f"Unsupported War Doctor target kind: {intent.target_kind!r}")

    # Determine damage from current time counters if still on battlefield, else LKI (ruling 68814)
    src_card = sink.state.cards.get(intent.source_object_id)
    if (
        src_card is not None
        and src_card.zone == "battlefield"
        and (
            not intent.source_logical_object_id
            or src_card.logical_object_id == intent.source_logical_object_id
        )
    ):
        amount = max(0, int(src_card.counters.get("time", 0)))
    else:
        amount = max(0, int(intent.lki_time_counters))

    if amount <= 0:
        return intent.actor, 0

    try:
        src_snap = source_snapshot(sink, intent.source_ref, controller=intent.actor)
    except (DamageError, TypeError, ValueError):
        # Fallback LKI snapshot when source left the battlefield before resolution
        from ..damage_source import DamageSourceSnapshot
        src_name = getattr(src_card, "printed_name", None) or THE_WAR_DOCTOR_NAME
        src_types = tuple(sorted(_effective_types(sink, src_card))) if src_card is not None else ("creature",)
        src_snap = DamageSourceSnapshot(
            object_id=intent.source_object_id,
            ref=intent.source_ref,
            logical_object_id=intent.source_logical_object_id,
            oracle_id=THE_WAR_DOCTOR_ORACLE_ID,
            name=src_name,
            controller=intent.actor,
            owner=getattr(src_card, "owner", intent.actor) if src_card is not None else intent.actor,
            zone="battlefield",
            types=src_types,
            keywords=(),
            color_identity=(),
            colors=(),
        )

    rec_snap = recipient_snapshot(sink, target_ref, actor=intent.actor)
    proposal = DamageProposal(
        proposal_id=sink._next_ref("DMG"),
        source=src_snap,
        recipient=rec_snap,
        amount=amount,
        combat=False,
        reason=intent.reason,
        effect_controller=intent.actor,
    )
    result = resolve_damage_batch(sink, (proposal,))
    dealt = sum(ev.dealt_amount for ev in result.events if ev.was_dealt)
    if dealt > 0 and intent.target_kind == "permanent":
        commit_damage_death_exile(
            sink,
            scope=DamageDeathExileScope.DEALT_CREATURES,
            source_ref=intent.source_ref,
            events=result.events,
        )
    return intent.actor, dealt


def _shuffle_card_into_owner_library(
    sink: Any,
    *,
    actor: str,
    target_ref: str,
    expected_logical_object_id: str,
    owner: str,
    reason: str,
) -> bool:
    target = _card_by_ref(sink, target_ref)
    if (
        target is None
        or target.zone != "battlefield"
        or getattr(target, "phased_out", False)
        or (expected_logical_object_id and target.logical_object_id != expected_logical_object_id)
        or target.owner != owner
    ):
        return False
    sink.move_object_intent(
        ZoneMoveIntent(
            actor=owner,
            object_ref=target.ref,
            expected_zones=("battlefield",),
            destination="library",
            reason=reason,
            owned_only=True,
            semantic_events=True,
        )
    )
    if owner in sink.state.players:
        sink.shuffle_library_intent(
            ShuffleLibraryIntent(actor=owner, player=owner, reason=reason)
        )
    return True


def execute_this_is_how_it_ends_shuffle_target_intent(
    sink: Any,
    intent: ThisIsHowItEndsShuffleTargetIntent,
) -> tuple[str, bool]:
    moved = _shuffle_card_into_owner_library(
        sink,
        actor=intent.actor,
        target_ref=intent.target_ref,
        expected_logical_object_id=intent.expected_logical_object_id,
        owner=intent.owner,
        reason=intent.reason,
    )
    return intent.actor, moved


def execute_this_is_how_it_ends_life_loss_intent(
    sink: Any,
    intent: ThisIsHowItEndsLifeLossIntent,
) -> tuple[str, int]:
    if intent.player not in sink.state.players or intent.amount <= 0:
        return intent.actor, 0
    player_state = sink.state.players[intent.player]
    old_life = int(player_state.life)
    new_life = old_life - int(intent.amount)
    player_state.life = new_life
    sink._log(
        intent.player,
        "life.change",
        f"{intent.player} lost {intent.amount} life ({intent.reason}).",
        {"player": intent.player, "delta": -intent.amount, "old_life": old_life, "new_life": new_life},
        importance=1,
    )
    return intent.actor, intent.amount


def execute_this_is_how_it_ends_shuffle_second_intent(
    sink: Any,
    intent: ThisIsHowItEndsShuffleSecondIntent,
) -> tuple[str, bool]:
    moved = _shuffle_card_into_owner_library(
        sink,
        actor=intent.actor,
        target_ref=intent.target_ref,
        expected_logical_object_id=intent.expected_logical_object_id,
        owner=intent.owner,
        reason=intent.reason,
    )
    return intent.actor, moved


def execute_p2_b3_04_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, WarDoctorTimeCounterIntent):
        return execute_war_doctor_time_counter_intent(sink, intent)
    if isinstance(intent, WarDoctorAttackDamageIntent):
        return execute_war_doctor_attack_damage_intent(sink, intent)
    if isinstance(intent, ThisIsHowItEndsShuffleTargetIntent):
        return execute_this_is_how_it_ends_shuffle_target_intent(sink, intent)
    if isinstance(intent, ThisIsHowItEndsLifeLossIntent):
        return execute_this_is_how_it_ends_life_loss_intent(sink, intent)
    if isinstance(intent, ThisIsHowItEndsShuffleSecondIntent):
        return execute_this_is_how_it_ends_shuffle_second_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b3-04 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Read-only runtime handlers (for ops that don't require a choice handler)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WarDoctorTimeCounterHandler:
    operation: str = THE_WAR_DOCTOR_TIME_COUNTER_OP
    family: str = "trigger"
    event: str = "permanent.phases_out"
    handler_id: str = "trigger.p2_b3_04.the_war_doctor_time_counter.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.6", "CR 122.1", "CR 603.2", "CR 702.26b")
    capability_dependencies: tuple[str, ...] = THE_WAR_DOCTOR_TIME_COUNTER_DEPS

    def describe(self, effect: Mapping[str, Any]) -> str:
        return "Put a time counter on The War Doctor."

    def build(self, effect: Mapping[str, Any], ctx: Any) -> IntentPlan:
        src_oid = str(effect.get("_source_object_id") or "")
        src_logical = str(effect.get("_source_logical_object_id") or "")
        return IntentPlan(
            intents=(
                WarDoctorTimeCounterIntent(
                    actor=str(effect.get("player") or ctx.actor),
                    stack_ref=str(ctx.stack_ref),
                    source_object_id=src_oid,
                    expected_logical_object_id=src_logical,
                ),
            )
        )


P2_B3_04_HANDLERS: tuple[Any, ...] = (WarDoctorTimeCounterHandler(),)


# ---------------------------------------------------------------------------
# Stack-effect binder (called from stack_effect_binding.py)
# ---------------------------------------------------------------------------

def bind_p2_b3_04_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> FrozenMap | None:
    op = raw_effect.get("op")
    if op not in P2_B3_04_OPS:
        return None
    if raw_effect.get("p2_b3_04_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b3_04_version for {op!r}")

    ctx = getattr(item, "context", None) or {}
    if op == THE_WAR_DOCTOR_TIME_COUNTER_OP:
        # Short-circuit if already bound
        if "_source_object_id" in raw_effect:
            return FrozenMap(dict(raw_effect))
        src = _war_doctor_source_card(host, item)
        src_oid = str(getattr(src, "object_id", None) or getattr(item, "source_object_id", None) or "")
        src_logical = str(getattr(src, "logical_object_id", None) or ctx.get("source_logical_object_id") or "")
        # Skip self phase-out / exile triggers (ruling 68815)
        event_card_ref = ctx.get("card")
        event_logical = ctx.get("card_object_identity")
        if src is not None and (
            (event_card_ref and event_card_ref == src.ref)
            or (event_logical and event_logical == src.logical_object_id)
            or getattr(src, "phased_out", False)
        ):
            return FrozenMap({
                **raw_effect,
                "player": item.controller,
                "_source_object_id": "",
                "_source_logical_object_id": "",
            })
        return FrozenMap({
            **raw_effect,
            "player": item.controller,
            "_source_object_id": src_oid,
            "_source_logical_object_id": src_logical,
        })

    if op == THE_WAR_DOCTOR_ATTACK_OP:
        # Short-circuit multi-step binder
        if "_source_object_id" in raw_effect:
            return FrozenMap(dict(raw_effect))
        src = _war_doctor_source_card(host, item)
        src_oid = str(getattr(src, "object_id", None) or getattr(item, "source_object_id", None) or "")
        src_ref = str(getattr(src, "ref", None) or ctx.get("source_ref") or src_oid)
        src_logical = str(getattr(src, "logical_object_id", None) or ctx.get("source_logical_object_id") or "")
        lki = _war_doctor_time_counters(host, item)
        prebound_target = None
        if getattr(item, "targets", None):
            prebound_target = item.targets[0]
        elif ctx.get("target"):
            prebound_target = ctx.get("target")
        return FrozenMap({
            **raw_effect,
            "player": item.controller,
            "_source_object_id": src_oid,
            "_source_ref": src_ref,
            "_source_logical_object_id": src_logical,
            "_lki_time_counters": lki,
            "_prebound_target": prebound_target,
        })

    if op == THIS_IS_HOW_IT_ENDS_OP:
        # Short-circuit multi-step binder so villainous choice round continuations pass straight through
        if "_phase" in raw_effect:
            return FrozenMap(dict(raw_effect))
        prebound_target = None
        if getattr(item, "targets", None):
            prebound_target = item.targets[0]
        elif ctx.get("target"):
            prebound_target = ctx.get("target")
        return FrozenMap({
            **raw_effect,
            "player": item.controller,
            "_phase": "target",
            "_prebound_target": prebound_target,
            "life_loss": int(raw_effect.get("life_loss", 5)),
        })

    return None
