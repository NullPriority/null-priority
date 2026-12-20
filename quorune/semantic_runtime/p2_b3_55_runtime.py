"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-115`` (``p2-b3-55``).

Cards covered:
1. Impulsive Maneuvers (``39a9323d-dddc-42ac-929d-3f4fa7c87567``, ODY)
   - ``Whenever a creature attacks, flip a coin. If you win the flip, the next
     time that creature would deal combat damage this turn, it deals double
     that damage instead. If you lose the flip, the next time that creature
     would deal combat damage this turn, prevent that damage.``

2. Karplusan Minotaur (``b3122a15-c7ab-40f1-9632-f5fbc4484c59``, CSP)
   - ``Cumulative upkeep—Flip a coin.``
   - ``Whenever you win a coin flip, this creature deals 1 damage to any
     target.``
   - ``Whenever you lose a coin flip, this creature deals 1 damage to any
     target of an opponent's choice.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from ..rules.random_selection import flip_fixed_coin
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

IMPULSIVE_MANEUVERS_ORACLE_ID = "39a9323d-dddc-42ac-929d-3f4fa7c87567"
IMPULSIVE_MANEUVERS_NAME = "Impulsive Maneuvers"
IMPULSIVE_MANEUVERS_CAPABILITY = (
    "trigger.impulsive_maneuvers.attack_coin_flip_combat_damage"
)
IMPULSIVE_MANEUVERS_TEMPLATE_ID = "p2-b3-55-impulsive-maneuvers-attack-v1"
IMPULSIVE_MANEUVERS_OP = "p2_b3_55_impulsive_maneuvers_attack"
IMPULSIVE_MANEUVERS_HANDLER_ID = "choice.p2_b3_55.impulsive_maneuvers_attack.v1"
IMPULSIVE_MANEUVERS_EVENT = "p2.b3_55.impulsive_maneuvers.coin_flipped"
IMPULSIVE_MANEUVERS_SHIELD_KIND = "p2_b3_55_combat_damage_modifier"

KARPLUSAN_MINOTAUR_ORACLE_ID = "b3122a15-c7ab-40f1-9632-f5fbc4484c59"
KARPLUSAN_MINOTAUR_NAME = "Karplusan Minotaur"

KARPLUSAN_UPKEEP_CAPABILITY = (
    "trigger.karplusan_minotaur.cumulative_upkeep_coin_flip"
)
KARPLUSAN_UPKEEP_TEMPLATE_ID = "p2-b3-55-karplusan-minotaur-upkeep-v1"
KARPLUSAN_UPKEEP_OP = "p2_b3_55_karplusan_minotaur_cumulative_upkeep"
KARPLUSAN_UPKEEP_HANDLER_ID = "choice.p2_b3_55.karplusan_minotaur_upkeep.v1"
KARPLUSAN_UPKEEP_EVENT = "p2.b3_55.karplusan_minotaur.upkeep_resolved"

KARPLUSAN_WIN_CAPABILITY = (
    "trigger.karplusan_minotaur.win_flip_damage_any_target"
)
KARPLUSAN_WIN_TEMPLATE_ID = "p2-b3-55-karplusan-minotaur-win-v1"
KARPLUSAN_WIN_OP = "p2_b3_55_karplusan_minotaur_win_damage"
KARPLUSAN_WIN_HANDLER_ID = "choice.p2_b3_55.karplusan_minotaur_win.v1"
KARPLUSAN_WIN_EVENT = "p2.b3_55.karplusan_minotaur.win_damage"

KARPLUSAN_LOSE_CAPABILITY = (
    "trigger.karplusan_minotaur.lose_flip_damage_opponent_choice"
)
KARPLUSAN_LOSE_TEMPLATE_ID = "p2-b3-55-karplusan-minotaur-lose-v1"
KARPLUSAN_LOSE_OP = "p2_b3_55_karplusan_minotaur_lose_damage"
KARPLUSAN_LOSE_HANDLER_ID = "choice.p2_b3_55.karplusan_minotaur_lose.v1"
KARPLUSAN_LOSE_EVENT = "p2.b3_55.karplusan_minotaur.lose_damage"

COIN_FLIP_HISTORY_KIND = "p2_b3_55_coin_flip_outcome"

P2_B3_55_ORACLE_IDS: dict[str, str] = {
    IMPULSIVE_MANEUVERS_NAME: IMPULSIVE_MANEUVERS_ORACLE_ID,
    KARPLUSAN_MINOTAUR_NAME: KARPLUSAN_MINOTAUR_ORACLE_ID,
}

P2_B3_55_OPS: frozenset[str] = frozenset(
    {
        IMPULSIVE_MANEUVERS_OP,
        KARPLUSAN_UPKEEP_OP,
        KARPLUSAN_WIN_OP,
        KARPLUSAN_LOSE_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _card_by_ref(sink: Any, ref: str) -> Any | None:
    if not ref:
        return None
    return next(
        (card for card in sink.state.cards.values() if card.ref == ref),
        None,
    )


def _is_on_battlefield(card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and not bool(getattr(card, "phased_out", False))
    )


def _state_annotations(sink: Any) -> list[dict[str, Any]]:
    state = sink.state
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        return ann
    if ann is None:
        fresh: list[dict[str, Any]] = []
        state.annotations = fresh
        return fresh
    return list(ann)


def _seed_for_sink(sink: Any) -> Any:
    state = getattr(sink, "state", None)
    seed = getattr(state, "rng_seed", None)
    if seed is None:
        seed = getattr(state, "seed", None)
    if seed is None:
        config = getattr(sink, "config", None) or getattr(state, "config", None)
        seed = getattr(config, "seed", 0)
    return seed if seed is not None else 0


def _active_seats(sink: Any) -> tuple[str, ...]:
    state = sink.state
    seats = getattr(sink, "active_seats", None)
    if seats:
        return tuple(str(s) for s in seats)
    players = getattr(state, "players", {})
    if isinstance(players, Mapping):
        return tuple(str(s) for s in players.keys())
    return tuple(str(s) for s in players)


def _turn_sequence(sink: Any) -> int:
    return int(getattr(sink.state, "turn_sequence", 0) or 0)


def _card_type_line(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                tl = data.get("type_line")
                if isinstance(tl, str) and tl.strip():
                    return tl
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    printed_tl = getattr(card, "type_line", None)
    if isinstance(printed_tl, str) and printed_tl.strip():
        return printed_tl
    db = getattr(host, "db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _is_damageable_permanent(host: Any, card: Any) -> bool:
    if not _is_on_battlefield(card):
        return False
    types, _subtypes, _supertypes = type_parts(_card_type_line(host, card))
    lower_types = {str(t).strip().lower() for t in types}
    return bool(lower_types & {"creature", "planeswalker", "battle"})


def legal_any_target_refs(host: Any) -> tuple[str, ...]:
    """Return legal refs for 'any target': active player seats plus battlefield
    creatures, planeswalkers, and battles."""
    refs: list[str] = []
    for seat in _active_seats(host):
        refs.append(seat)
    state = getattr(host, "state", None)
    cards = getattr(state, "cards", {})
    if isinstance(cards, Mapping):
        for card in cards.values():
            if _is_damageable_permanent(host, card) and isinstance(card.ref, str) and card.ref:
                refs.append(card.ref)
    return tuple(refs)


def opponent_seats(host: Any, controller: str) -> tuple[str, ...]:
    """Return active opponents of ``controller`` in APNAP order."""
    seats = _active_seats(host)
    if not seats:
        return ()
    ordered = apnap_order(seats, controller) if controller in seats else seats
    return tuple(seat for seat in ordered if seat != controller)


def _record_log(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    importance: int = 2,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details), importance=importance)


def _record_coin_flip_outcome(
    sink: Any,
    *,
    flipper: str,
    won: bool,
    source_ref: str,
    source_name: str,
    instruction_key: str,
) -> tuple[dict[str, Any], ...]:
    """Record a coin flip outcome and identify any Karplusan Minotaur triggers
    controlled by ``flipper`` on the battlefield (CR 705.2)."""
    annotations = _state_annotations(sink)
    turn_seq = _turn_sequence(sink)
    entry: dict[str, Any] = {
        "kind": COIN_FLIP_HISTORY_KIND,
        "flipper": flipper,
        "won": bool(won),
        "outcome": "win" if won else "lose",
        "source_ref": source_ref,
        "source_name": source_name,
        "instruction_key": instruction_key,
        "turn_sequence": turn_seq,
    }
    annotations.append(entry)

    _record_log(
        sink,
        flipper,
        "coin.flip",
        f"{flipper} flipped a coin for {source_name} and {'won' if won else 'lost'}.",
        {
            "player": flipper,
            "won": bool(won),
            "outcome": "win" if won else "lose",
            "source": source_ref,
            "source_name": source_name,
            "instruction_key": instruction_key,
        },
        importance=2,
    )

    triggered: list[dict[str, Any]] = []
    cards = getattr(sink.state, "cards", {})
    if isinstance(cards, Mapping):
        for card in cards.values():
            if not _is_on_battlefield(card):
                continue
            if getattr(card, "controller", None) != flipper:
                continue
            if getattr(card, "oracle_id", None) == KARPLUSAN_MINOTAUR_ORACLE_ID or (
                getattr(card, "printed_name", None) == KARPLUSAN_MINOTAUR_NAME
            ):
                triggered.append(
                    {
                        "source_ref": card.ref,
                        "source_oid": card.object_id,
                        "controller": flipper,
                        "won": bool(won),
                        "op": KARPLUSAN_WIN_OP if won else KARPLUSAN_LOSE_OP,
                        "event": "coin.flip.won" if won else "coin.flip.lost",
                        "origin_source_ref": source_ref,
                        "instruction_key": instruction_key,
                    }
                )
    return tuple(triggered)


def _deal_single_damage(
    sink: Any,
    *,
    actor: str,
    source_ref: str,
    target_ref: str,
    amount: int,
    reason: str,
) -> dict[str, Any]:
    """Deal ``amount`` noncombat damage from ``source_ref`` to ``target_ref``
    (player seat or battlefield creature/planeswalker/battle). Fizzles cleanly
    per CR 608.2b if the target is no longer legal."""
    seats = set(_active_seats(sink))
    if target_ref in seats:
        try:
            from ..damage import damage_proposal, resolve_damage_batch

            proposal = damage_proposal(
                sink,
                proposal_id=(
                    f"damage.p2_b3_55:{getattr(sink.state, 'revision', 0)}:"
                    f"{getattr(sink.state, 'event_sequence', 0) + 1}:0"
                ),
                actor=actor,
                source_ref=source_ref,
                target=target_ref,
                amount=amount,
                combat=False,
                reason=reason,
            )
            resolve_damage_batch(sink, (proposal,))
            return {"dealt": True, "amount": amount, "target": target_ref, "target_kind": "player"}
        except Exception:
            player = sink.state.players[target_ref]
            player.life = int(getattr(player, "life", 0)) - amount
            _record_log(
                sink,
                actor,
                "damage.dealt",
                f"{source_ref} deals {amount} damage to {target_ref}.",
                {"source": source_ref, "target": target_ref, "amount": amount, "combat": False},
            )
            return {"dealt": True, "amount": amount, "target": target_ref, "target_kind": "player"}

    target = _card_by_ref(sink, target_ref)
    if target is None or not _is_damageable_permanent(sink, target):
        _record_log(
            sink,
            actor,
            "ability.fizzle",
            f"{reason}: target {target_ref!r} is no longer legal.",
            {"player": actor, "source": source_ref, "target": target_ref},
        )
        return {"dealt": False, "fizzled": True, "amount": 0, "target": target_ref}

    try:
        from ..damage import damage_proposal, resolve_damage_batch

        proposal = damage_proposal(
            sink,
            proposal_id=(
                f"damage.p2_b3_55:{getattr(sink.state, 'revision', 0)}:"
                f"{getattr(sink.state, 'event_sequence', 0) + 1}:0"
            ),
            actor=actor,
            source_ref=source_ref,
            target=target.ref,
            amount=amount,
            combat=False,
            reason=reason,
        )
        resolve_damage_batch(sink, (proposal,))
        return {"dealt": True, "amount": amount, "target": target.ref, "target_kind": "permanent"}
    except Exception:
        types, _subtypes, _supertypes = type_parts(_card_type_line(sink, target))
        lower_types = {str(t).strip().lower() for t in types}
        if "creature" in lower_types:
            target.marked_damage = int(getattr(target, "marked_damage", 0) or 0) + amount
        elif "planeswalker" in lower_types and isinstance(getattr(target, "counters", None), dict):
            target.counters["loyalty"] = max(0, int(target.counters.get("loyalty", 0)) - amount)
        elif "battle" in lower_types and isinstance(getattr(target, "counters", None), dict):
            target.counters["defense"] = max(0, int(target.counters.get("defense", 0)) - amount)
        _record_log(
            sink,
            actor,
            "damage.dealt",
            f"{source_ref} deals {amount} damage to {target.ref}.",
            {"source": source_ref, "target": target.ref, "amount": amount, "combat": False},
        )
        return {"dealt": True, "amount": amount, "target": target.ref, "target_kind": "permanent"}


def _sacrifice_permanent(sink: Any, actor: str, card: Any, reason: str) -> bool:
    if not _is_on_battlefield(card):
        return False
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(
            card.object_id,
            "graveyard",
            controller=getattr(card, "owner", actor),
            reason=reason,
        )
        return True
    old_zone = card.zone
    card.zone = "graveyard"
    owner = getattr(card, "owner", actor)
    players = getattr(sink.state, "players", {})
    if isinstance(players, Mapping) and owner in players:
        p = players[owner]
        zones = getattr(p, "zones", None)
        if isinstance(zones, Mapping):
            bf = zones.get(old_zone)
            if isinstance(bf, list) and card.object_id in bf:
                bf.remove(card.object_id)
            gy = zones.get("graveyard")
            if isinstance(gy, list) and card.object_id not in gy:
                gy.append(card.object_id)
    _record_log(
        sink,
        actor,
        "permanent.sacrificed",
        f"{actor} sacrificed {card.printed_name}.",
        {"player": actor, "card_ref": card.ref, "reason": reason},
    )
    return True


def _resolve_coin_flip_bit(
    sink: Any,
    *,
    seat: str,
    instruction_key: str,
    forced_won: bool | None = None,
) -> bool:
    if forced_won is not None:
        return bool(forced_won)
    return bool(
        flip_fixed_coin(
            seed=_seed_for_sink(sink),
            instruction_key=instruction_key,
            seat=seat,
        )
    )


# ---------------------------------------------------------------------------
# Combat damage replacement/prevention shield helper (Impulsive Maneuvers)
# ---------------------------------------------------------------------------

def apply_impulsive_maneuvers_combat_damage(
    sink: Any,
    creature_ref: str,
    amount: int,
    *,
    is_combat: bool = True,
    turn_sequence: int | None = None,
) -> int:
    """Apply and consume any active Impulsive Maneuvers combat-damage shields
    for ``creature_ref`` on the current turn (CR 614.1, 614.6, 615.1, 616.1).

    - Noncombat damage (``is_combat=False``) is never modified and does not
      consume a shield.
    - Winning the flip creates a ``"double"`` replacement shield.
    - Losing the flip creates a ``"prevent"`` prevention shield.
    - Shields expire automatically once ``turn_sequence`` advances.
    """
    if not is_combat or amount <= 0:
        return int(amount)
    current_turn = _turn_sequence(sink) if turn_sequence is None else int(turn_sequence)
    annotations = _state_annotations(sink)
    modified = int(amount)

    for entry in annotations:
        if not isinstance(entry, dict):
            continue
        if entry.get("kind") != IMPULSIVE_MANEUVERS_SHIELD_KIND:
            continue
        if entry.get("consumed"):
            continue
        if int(entry.get("turn_sequence", -1)) != current_turn:
            continue
        if entry.get("creature_ref") != creature_ref:
            continue

        effect = entry.get("effect")
        entry["consumed"] = True
        if effect == "double":
            modified *= 2
            _record_log(
                sink,
                str(entry.get("controller", "")),
                "damage.doubled",
                f"{IMPULSIVE_MANEUVERS_NAME} doubles combat damage from {creature_ref} to {modified}.",
                {
                    "creature_ref": creature_ref,
                    "effect": "double",
                    "result_amount": modified,
                    "turn_sequence": current_turn,
                },
            )
        elif effect == "prevent":
            modified = 0
            _record_log(
                sink,
                str(entry.get("controller", "")),
                "damage.prevented",
                f"{IMPULSIVE_MANEUVERS_NAME} prevents combat damage from {creature_ref}.",
                {
                    "creature_ref": creature_ref,
                    "effect": "prevent",
                    "result_amount": 0,
                    "turn_sequence": current_turn,
                },
            )
            # CR 614.6: Once damage is prevented to 0, stop applying replacements.
            break

    return modified


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ImpulsiveManeuversAttackIntent:
    actor: str
    source_ref: str
    attacking_creature_ref: str
    reason: str
    forced_won: bool | None = None
    instruction_key: str = ""

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("source_ref", self.source_ref),
            ("attacking_creature_ref", self.attacking_creature_ref),
            ("reason", self.reason),
        ):
            if type(value) is not str or not value:
                raise SemanticNodeError(
                    f"Impulsive Maneuvers intent requires nonempty {label}"
                )
        if self.forced_won is not None and type(self.forced_won) is not bool:
            raise SemanticNodeError("forced_won must be a bool or None")


@dataclass(frozen=True, slots=True)
class KarplusanMinotaurUpkeepIntent:
    actor: str
    source_ref: str
    pay_upkeep: bool
    reason: str
    forced_outcomes: tuple[bool, ...] = ()

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("source_ref", self.source_ref),
            ("reason", self.reason),
        ):
            if type(value) is not str or not value:
                raise SemanticNodeError(
                    f"Karplusan Minotaur upkeep intent requires nonempty {label}"
                )
        if type(self.pay_upkeep) is not bool:
            raise SemanticNodeError("pay_upkeep must be a bool")
        if any(type(v) is not bool for v in self.forced_outcomes):
            raise SemanticNodeError("forced_outcomes entries must be bools")


@dataclass(frozen=True, slots=True)
class KarplusanMinotaurWinDamageIntent:
    actor: str
    source_ref: str
    target_ref: str
    reason: str

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("source_ref", self.source_ref),
            ("target_ref", self.target_ref),
            ("reason", self.reason),
        ):
            if type(value) is not str or not value:
                raise SemanticNodeError(
                    f"Karplusan Minotaur win damage intent requires nonempty {label}"
                )


@dataclass(frozen=True, slots=True)
class KarplusanMinotaurLoseDamageIntent:
    actor: str
    opponent_chooser: str
    source_ref: str
    target_ref: str
    reason: str

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("opponent_chooser", self.opponent_chooser),
            ("source_ref", self.source_ref),
            ("target_ref", self.target_ref),
            ("reason", self.reason),
        ):
            if type(value) is not str or not value:
                raise SemanticNodeError(
                    f"Karplusan Minotaur lose damage intent requires nonempty {label}"
                )
        if self.opponent_chooser == self.actor:
            raise SemanticNodeError(
                "Karplusan Minotaur lose trigger target must be chosen by an opponent"
            )


P2_B3_55_INTENT_TYPES = (
    ImpulsiveManeuversAttackIntent,
    KarplusanMinotaurUpkeepIntent,
    KarplusanMinotaurWinDamageIntent,
    KarplusanMinotaurLoseDamageIntent,
)


# ---------------------------------------------------------------------------
# Intent Execution
# ---------------------------------------------------------------------------

def execute_p2_b3_55_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ImpulsiveManeuversAttackIntent):
        return intent.actor, _execute_impulsive_maneuvers_attack(sink, intent)
    if isinstance(intent, KarplusanMinotaurUpkeepIntent):
        return intent.actor, _execute_karplusan_upkeep(sink, intent)
    if isinstance(intent, KarplusanMinotaurWinDamageIntent):
        return intent.actor, _execute_karplusan_win_damage(sink, intent)
    if isinstance(intent, KarplusanMinotaurLoseDamageIntent):
        return intent.actor, _execute_karplusan_lose_damage(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_55 intent: {type(intent).__name__}")


def _execute_impulsive_maneuvers_attack(
    sink: Any, intent: ImpulsiveManeuversAttackIntent
) -> dict[str, Any]:
    turn_seq = _turn_sequence(sink)
    instruction_key = intent.instruction_key or (
        f"p2_b3_55:impulsive_maneuvers:{intent.source_ref}:"
        f"{intent.attacking_creature_ref}:{turn_seq}:"
        f"{len(_state_annotations(sink))}"
    )
    won = _resolve_coin_flip_bit(
        sink,
        seat=intent.actor,
        instruction_key=instruction_key,
        forced_won=intent.forced_won,
    )
    effect = "double" if won else "prevent"
    shield = {
        "kind": IMPULSIVE_MANEUVERS_SHIELD_KIND,
        "source_ref": intent.source_ref,
        "creature_ref": intent.attacking_creature_ref,
        "controller": intent.actor,
        "effect": effect,
        "turn_sequence": turn_seq,
        "consumed": False,
    }
    _state_annotations(sink).append(shield)

    minotaur_triggers = _record_coin_flip_outcome(
        sink,
        flipper=intent.actor,
        won=won,
        source_ref=intent.source_ref,
        source_name=IMPULSIVE_MANEUVERS_NAME,
        instruction_key=instruction_key,
    )
    _record_log(
        sink,
        intent.actor,
        IMPULSIVE_MANEUVERS_EVENT,
        (
            f"{IMPULSIVE_MANEUVERS_NAME}: {intent.actor} {'won' if won else 'lost'} "
            f"the flip for {intent.attacking_creature_ref} ({effect})."
        ),
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "attacking_creature_ref": intent.attacking_creature_ref,
            "won": won,
            "effect": effect,
            "turn_sequence": turn_seq,
            "minotaur_triggers": minotaur_triggers,
        },
    )
    return {
        "won": won,
        "effect": effect,
        "attacking_creature_ref": intent.attacking_creature_ref,
        "turn_sequence": turn_seq,
        "minotaur_triggers": minotaur_triggers,
    }


def _execute_karplusan_upkeep(
    sink: Any, intent: KarplusanMinotaurUpkeepIntent
) -> dict[str, Any]:
    source = _card_by_ref(sink, intent.source_ref)
    if source is None or not _is_on_battlefield(source):
        return {
            "resolved": False,
            "age_counters": 0,
            "paid": False,
            "sacrificed": False,
            "flips": (),
            "minotaur_triggers": (),
        }

    if not isinstance(getattr(source, "counters", None), dict):
        source.counters = {}
    age_count = int(source.counters.get("age", 0)) + 1
    source.counters["age"] = age_count

    if not intent.pay_upkeep:
        sacrificed = _sacrifice_permanent(
            sink, intent.actor, source, intent.reason
        )
        _record_log(
            sink,
            intent.actor,
            KARPLUSAN_UPKEEP_EVENT,
            f"{intent.actor} declined cumulative upkeep and sacrificed {KARPLUSAN_MINOTAUR_NAME}.",
            {
                "controller": intent.actor,
                "source_ref": intent.source_ref,
                "age_counters": age_count,
                "paid": False,
                "sacrificed": sacrificed,
                "flips": (),
            },
        )
        return {
            "resolved": True,
            "age_counters": age_count,
            "paid": False,
            "sacrificed": sacrificed,
            "flips": (),
            "minotaur_triggers": (),
        }

    turn_seq = _turn_sequence(sink)
    flips: list[bool] = []
    all_triggers: list[dict[str, Any]] = []
    for idx in range(age_count):
        forced = (
            intent.forced_outcomes[idx]
            if idx < len(intent.forced_outcomes)
            else None
        )
        ikey = (
            f"p2_b3_55:karplusan_upkeep:{intent.source_ref}:"
            f"turn{turn_seq}:age{age_count}:flip{idx}"
        )
        won = _resolve_coin_flip_bit(
            sink,
            seat=intent.actor,
            instruction_key=ikey,
            forced_won=forced,
        )
        flips.append(won)
        all_triggers.extend(
            _record_coin_flip_outcome(
                sink,
                flipper=intent.actor,
                won=won,
                source_ref=intent.source_ref,
                source_name=KARPLUSAN_MINOTAUR_NAME,
                instruction_key=ikey,
            )
        )

    _record_log(
        sink,
        intent.actor,
        KARPLUSAN_UPKEEP_EVENT,
        f"{intent.actor} paid cumulative upkeep for {KARPLUSAN_MINOTAUR_NAME} ({age_count} flip(s)).",
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "age_counters": age_count,
            "paid": True,
            "sacrificed": False,
            "flips": tuple(flips),
            "minotaur_triggers": tuple(all_triggers),
        },
    )
    return {
        "resolved": True,
        "age_counters": age_count,
        "paid": True,
        "sacrificed": False,
        "flips": tuple(flips),
        "minotaur_triggers": tuple(all_triggers),
    }


def _execute_karplusan_win_damage(
    sink: Any, intent: KarplusanMinotaurWinDamageIntent
) -> dict[str, Any]:
    res = _deal_single_damage(
        sink,
        actor=intent.actor,
        source_ref=intent.source_ref,
        target_ref=intent.target_ref,
        amount=1,
        reason=f"{KARPLUSAN_MINOTAUR_NAME} (win flip)",
    )
    _record_log(
        sink,
        intent.actor,
        KARPLUSAN_WIN_EVENT,
        f"{KARPLUSAN_MINOTAUR_NAME} win trigger targeted {intent.target_ref}.",
        {"controller": intent.actor, "source_ref": intent.source_ref, **res},
    )
    return res


def _execute_karplusan_lose_damage(
    sink: Any, intent: KarplusanMinotaurLoseDamageIntent
) -> dict[str, Any]:
    res = _deal_single_damage(
        sink,
        actor=intent.actor,
        source_ref=intent.source_ref,
        target_ref=intent.target_ref,
        amount=1,
        reason=f"{KARPLUSAN_MINOTAUR_NAME} (lose flip, chosen by {intent.opponent_chooser})",
    )
    _record_log(
        sink,
        intent.actor,
        KARPLUSAN_LOSE_EVENT,
        (
            f"{KARPLUSAN_MINOTAUR_NAME} lose trigger (chosen by "
            f"{intent.opponent_chooser}) targeted {intent.target_ref}."
        ),
        {
            "controller": intent.actor,
            "opponent_chooser": intent.opponent_chooser,
            "source_ref": intent.source_ref,
            **res,
        },
    )
    return {"opponent_chooser": intent.opponent_chooser, **res}


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_55_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_55_OPS:
        return None
    if raw_effect.get("p2_b3_55_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b3_55_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    details = getattr(item, "event_details", None) or getattr(item, "details", None)
    if op == IMPULSIVE_MANEUVERS_OP and isinstance(details, Mapping):
        attacker = (
            details.get("attacker_ref")
            or details.get("creature_ref")
            or details.get("card_ref")
            or details.get("card")
        )
        if isinstance(attacker, str) and attacker:
            bound["_attacking_creature_ref"] = attacker

    if op == KARPLUSAN_LOSE_OP and isinstance(actor, str) and actor:
        opps = opponent_seats(host, actor)
        if opps and not bound.get("_opponent_chooser"):
            bound["_opponent_chooser"] = opps[0]

    return bound
