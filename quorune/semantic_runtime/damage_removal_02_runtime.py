"""Consolidated P2 Stage B runtime module: damage_removal_02_runtime.

Bundles: p2_b3_55_runtime, p2_b4_43_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
from collections import Counter
import hashlib
import random
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from ..rules.random_selection import flip_fixed_coin
from .context import card_has_semantic_capability, SemanticNodeError, shared_require_version_flag
from .semantic_runtime_helpers_01 import shared_card_by_ref_974c62ad as _card_by_ref
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_1e099dcd as _ensure_stats_list
from .semantic_runtime_helpers_02 import shared_card_by_object_id_or_ref_8f7d3371 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_03 import shared_bind_item_controller_first_actor_source
from .event_logging import log_event_dict_fallback
from ..rules.p2_host_helpers import filtered_active_seats


def _is_on_battlefield(card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and not bool(getattr(card, "phased_out", False))
    )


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


# === p2_b3_55_runtime ===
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
    return filtered_active_seats(sink, resolve_state_fn=lambda s: s.state, direct_if_not_none=False, allow_non_mapping_players=True)


def _turn_sequence(sink: Any) -> int:
    return int(getattr(sink.state, "turn_sequence", 0) or 0)




def _is_damageable_permanent(host: Any, card: Any) -> bool:
    if not _is_on_battlefield(card):
        return False
    types, _subtypes, _supertypes = type_parts(_card_type_line(host, card))
    lower_types = {str(t).strip().lower() for t in types}
    return bool(lower_types & {"creature", "planeswalker", "battle"})


def legal_any_target_refs(host: Any) -> tuple[str, ...]:
    """Return legal refs for 'any target': active player seats plus battlefield
    creatures, planeswalkers, and battles."""
    refs: list[str] = list(_active_seats(host))
    state = getattr(host, "state", None)
    raw_cards = getattr(state, "cards", {}) if state is not None else {}
    cards = raw_cards.values() if isinstance(raw_cards, Mapping) else ()
    for card in cards:
        if _is_damageable_permanent(host, card):
            ref = getattr(card, "ref", "")
            if isinstance(ref, str) and ref:
                refs.append(ref)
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
            if card_has_semantic_capability(card, (KARPLUSAN_UPKEEP_CAPABILITY, KARPLUSAN_WIN_CAPABILITY, KARPLUSAN_LOSE_CAPABILITY)):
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
    shared_require_version_flag(raw_effect, "p2_b3_55_version", op, prefix="Invalid", op_label="op ", repr_op=True)

    bound = dict(raw_effect)
    actor = shared_bind_item_controller_first_actor_source(item, bound)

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


# === p2_b4_43_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

REVERSE_THE_SANDS_ORACLE_ID = "b353f0ab-266c-4448-b93b-fafb68b03765"
REVERSE_THE_SANDS_NAME = "Reverse the Sands"
REVERSE_THE_SANDS_CAPABILITY = "effect.reverse_the_sands.redistribute_life_totals"
REVERSE_THE_SANDS_TEMPLATE_ID = "p2-b4-43-reverse-the-sands-v1"
REVERSE_THE_SANDS_OP = "p2_b4_43_reverse_the_sands"
REVERSE_THE_SANDS_HANDLER_ID = "choice.p2_b4_43.reverse_the_sands.v1"
REVERSE_THE_SANDS_EVENT = "p2.b4_43.reverse_the_sands.redistributed"
REVERSE_THE_SANDS_STATS_KEY = "p2_b4_43_reverse_the_sands_records"

WHIMS_OF_THE_FATES_ORACLE_ID = "7d359434-eb1b-478e-a745-10e2c564d89f"
WHIMS_OF_THE_FATES_NAME = "Whims of the Fates"
WHIMS_OF_THE_FATES_CAPABILITY = (
    "effect.whims_of_the_fates.three_piles_random_sacrifice"
)
WHIMS_OF_THE_FATES_TEMPLATE_ID = "p2-b4-43-whims-of-the-fates-v1"
WHIMS_OF_THE_FATES_OP = "p2_b4_43_whims_of_the_fates"
WHIMS_OF_THE_FATES_HANDLER_ID = "choice.p2_b4_43.whims_of_the_fates.v1"
WHIMS_OF_THE_FATES_EVENT = "p2.b4_43.whims_of_the_fates.resolved"
WHIMS_OF_THE_FATES_STATS_KEY = "p2_b4_43_whims_of_the_fates_records"

P2_B4_43_ORACLE_IDS: dict[str, str] = {
    REVERSE_THE_SANDS_NAME: REVERSE_THE_SANDS_ORACLE_ID,
    WHIMS_OF_THE_FATES_NAME: WHIMS_OF_THE_FATES_ORACLE_ID,
}

P2_B4_43_OPS: frozenset[str] = frozenset(
    {
        REVERSE_THE_SANDS_OP,
        WHIMS_OF_THE_FATES_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------







def _log_event(
    sink: Any,
    actor: str,
    event_kind: str,
    message: str,
    details: dict[str, Any],
) -> None:
    log_event_dict_fallback(sink, actor, event_kind, message, details, log_method="log_event")


def _in_game_seats(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or players.keys())
    return tuple(
        seat
        for seat in turn_order
        if seat in players and bool(getattr(players[seat], "in_game", True))
    )


def resolve_whims_player_order(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return in-game seats in APNAP order starting with ``controller``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or players.keys())
    if not turn_order:
        return ()
    if controller in turn_order:
        ordered = apnap_order(turn_order, controller)
    else:
        ordered = turn_order
    return tuple(
        seat
        for seat in ordered
        if seat in players and bool(getattr(players[seat], "in_game", True))
    )




def battlefield_permanents_controlled_by(
    host_or_query: Any, seat: str
) -> list[Any]:
    """Return all battlefield permanents currently controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    result = [
        card
        for card in cards.values()
        if getattr(card, "zone", None) == "battlefield"
        and getattr(card, "controller", None) == seat
    ]
    result.sort(key=lambda c: str(getattr(c, "object_id", "")))
    return result


def normalize_life_redistribution(
    host_or_query: Any,
    raw_assignments: Mapping[str, Any] | None,
) -> tuple[tuple[str, int], ...]:
    """Validate and normalize a life-total redistribution mapping.

    ``raw_assignments`` may map:
    - ``{seat: new_life_int}`` (must be a permutation of participating players'
      current life totals), OR
    - ``{seat: source_seat_str}`` (each participating player receives the
      current life total of ``source_seat``; ``source_seat`` values must be a
      permutation of participating players).
    """
    if not raw_assignments:
        return ()
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}

    seats = list(raw_assignments.keys())
    for seat in seats:
        if seat not in players:
            raise SemanticNodeError(
                f"{REVERSE_THE_SANDS_NAME}: unknown player seat {seat!r}"
            )
        if not bool(getattr(players[seat], "in_game", True)):
            raise SemanticNodeError(
                f"{REVERSE_THE_SANDS_NAME}: player {seat!r} is not in the game"
            )

    current_lives = {seat: int(getattr(players[seat], "life", 0)) for seat in seats}
    values = list(raw_assignments.values())
    if all(isinstance(v, str) for v in values):
        source_seats = [str(v) for v in values]
        if Counter(source_seats) != Counter(seats):
            raise SemanticNodeError(
                f"{REVERSE_THE_SANDS_NAME}: source player seats must be a permutation of participating players"
            )
        resolved = [(seat, current_lives[str(raw_assignments[seat])]) for seat in seats]
    elif all(isinstance(v, int) and not isinstance(v, bool) for v in values):
        new_lives = [int(v) for v in values]
        if Counter(new_lives) != Counter(current_lives.values()):
            raise SemanticNodeError(
                f"{REVERSE_THE_SANDS_NAME}: assigned life totals must be a permutation of participating players' current life totals"
            )
        resolved = [(seat, int(raw_assignments[seat])) for seat in seats]
    else:
        raise SemanticNodeError(
            f"{REVERSE_THE_SANDS_NAME}: assignments must map seats uniformly to ints or source seat strings"
        )

    return tuple(resolved)


def normalize_three_piles(
    host_or_query: Any,
    seat: str,
    raw_piles: Sequence[Sequence[str]],
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Validate that ``raw_piles`` partitions all battlefield permanents
    controlled by ``seat`` into exactly three piles (empty piles allowed).

    Returns a 3-tuple of tuples of canonical ``object_id`` strings.
    """
    if not isinstance(raw_piles, (list, tuple)) or len(raw_piles) != 3:
        raise SemanticNodeError(
            f"{WHIMS_OF_THE_FATES_NAME}: player {seat!r} must supply exactly three piles"
        )

    controlled = battlefield_permanents_controlled_by(host_or_query, seat)
    controlled_oids = {str(card.object_id) for card in controlled}
    assigned_oids: list[str] = []
    normalized_piles: list[tuple[str, ...]] = []

    for pile_index, pile in enumerate(raw_piles):
        if not isinstance(pile, (list, tuple)):
            raise SemanticNodeError(
                f"{WHIMS_OF_THE_FATES_NAME}: pile {pile_index} for player {seat!r} must be a sequence"
            )
        pile_oids: list[str] = []
        for ident in pile:
            card = _card_by_object_id_or_ref(host_or_query, str(ident))
            if card is None:
                raise SemanticNodeError(
                    f"{WHIMS_OF_THE_FATES_NAME}: unknown permanent {ident!r} in pile {pile_index} for player {seat!r}"
                )
            oid = str(card.object_id)
            if oid not in controlled_oids:
                raise SemanticNodeError(
                    f"{WHIMS_OF_THE_FATES_NAME}: permanent {oid!r} is not controlled on the battlefield by {seat!r}"
                )
            if oid in assigned_oids:
                raise SemanticNodeError(
                    f"{WHIMS_OF_THE_FATES_NAME}: permanent {oid!r} appears in more than one pile for {seat!r}"
                )
            assigned_oids.append(oid)
            pile_oids.append(oid)
        normalized_piles.append(tuple(pile_oids))

    missing = controlled_oids - set(assigned_oids)
    if missing:
        raise SemanticNodeError(
            f"{WHIMS_OF_THE_FATES_NAME}: player {seat!r} failed to assign controlled permanents: {sorted(missing)}"
        )

    return (normalized_piles[0], normalized_piles[1], normalized_piles[2])


def choose_random_pile_index(
    host_or_query: Any,
    seat: str,
    *,
    turn_sequence: int,
    seed_hint: str = "",
) -> int:
    """Deterministically select pile index 0, 1, or 2 at random for ``seat``."""
    state = _resolve_state(host_or_query)
    config = getattr(state, "config", None)
    base_seed = getattr(config, "seed", None)
    if base_seed is None:
        base_seed = getattr(state, "seed", 0)
    material = f"whims:{base_seed}:{turn_sequence}:{seed_hint}:{seat}".encode("utf-8")
    digest = hashlib.sha256(material).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    return rng.randrange(3)


# ---------------------------------------------------------------------------
# Typed intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ReverseTheSandsIntent:
    actor: str
    assignments: tuple[tuple[str, int], ...] = ()
    source_ref: str = ""
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class WhimsOfTheFatesIntent:
    actor: str
    piles_by_player: tuple[
        tuple[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]], ...
    ] = ()
    chosen_pile_indices: tuple[tuple[str, int], ...] = ()
    source_ref: str = ""
    seed_hint: str = ""
    turn_sequence: int = 0


P2_B4_43_INTENT_TYPES: tuple[type[Any], ...] = (
    ReverseTheSandsIntent,
    WhimsOfTheFatesIntent,
)


# ---------------------------------------------------------------------------
# Stack binders
# ---------------------------------------------------------------------------

def bind_p2_b4_43_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B4_43_OPS:
        return None
    controller = str(
        raw_effect.get("controller")
        or getattr(item, "controller", None)
        or getattr(host, "active_player", "")
        or ""
    )
    bound = dict(raw_effect)
    bound.setdefault("controller", controller)
    bound.setdefault("player", controller)
    source_oid = str(getattr(item, "source_object_id", None) or "")
    if source_oid:
        bound.setdefault("_source_object_id", source_oid)
    stack_id = str(getattr(item, "stack_id", None) or "")
    if stack_id:
        bound.setdefault("_stack_id", stack_id)
    return bound


# ---------------------------------------------------------------------------
# Execution handlers
# ---------------------------------------------------------------------------

def _execute_reverse_the_sands(
    sink: Any,
    intent: ReverseTheSandsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    controller = intent.actor

    raw_map = dict(intent.assignments)
    validated = normalize_life_redistribution(sink, raw_map)

    changes: list[dict[str, Any]] = []
    old_lives: dict[str, int] = {}
    new_lives: dict[str, int] = {}
    for seat, new_life in validated:
        pstate = players[seat]
        old_life = int(getattr(pstate, "life", 0))
        old_lives[seat] = old_life
        new_lives[seat] = new_life
        delta = new_life - old_life
        pstate.life = new_life
        changes.append(
            {
                "seat": seat,
                "old_life": old_life,
                "new_life": new_life,
                "delta": delta,
                "life_gained": max(0, delta),
                "life_lost": max(0, -delta),
            }
        )

    record = {
        "source_ref": intent.source_ref,
        "controller": controller,
        "participants": [seat for seat, _ in validated],
        "old_lives": old_lives,
        "new_lives": new_lives,
        "changes": changes,
        "redistributed": len(validated) > 0,
        "turn_sequence": intent.turn_sequence,
    }
    ctrl_state = players.get(controller)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, REVERSE_THE_SANDS_STATS_KEY).append(record)

    _log_event(
        sink,
        controller,
        REVERSE_THE_SANDS_EVENT,
        f"{REVERSE_THE_SANDS_NAME}: redistributed life totals for {len(validated)} player(s)",
        record,
    )
    return controller, record


def _execute_whims_of_the_fates(
    sink: Any,
    intent: WhimsOfTheFatesIntent,
) -> tuple[str, dict[str, Any]]:
    from ..zone_trigger_events import ZoneTransitionKind
    from ..zone_transitions import ZoneTransitionOwner

    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    controller = intent.actor
    ordered_seats = resolve_whims_player_order(sink, controller)

    piles_map = {seat: piles for seat, piles in intent.piles_by_player}
    chosen_override = {seat: idx for seat, idx in intent.chosen_pile_indices}

    resolved_piles: dict[str, list[list[str]]] = {}
    chosen_indices: dict[str, int] = {}
    sacrificed_oids: list[str] = []
    sacrificed_by_player: dict[str, list[str]] = {}

    # Phase 1: Validate all players' 3 piles in APNAP order starting with controller.
    for seat in ordered_seats:
        if seat in piles_map:
            three_piles = normalize_three_piles(sink, seat, piles_map[seat])
        else:
            controlled = battlefield_permanents_controlled_by(sink, seat)
            if controlled:
                raise SemanticNodeError(
                    f"{WHIMS_OF_THE_FATES_NAME}: missing pile separation for player {seat!r}"
                )
            three_piles = ((), (), ())
        resolved_piles[seat] = [list(p) for p in three_piles]

    # Phase 2: Each player chooses one pile at random and sacrifices those permanents.
    for seat in ordered_seats:
        if seat in chosen_override:
            idx = int(chosen_override[seat])
            if idx not in (0, 1, 2):
                raise SemanticNodeError(
                    f"{WHIMS_OF_THE_FATES_NAME}: invalid pile index {idx!r} for player {seat!r}"
                )
        else:
            idx = choose_random_pile_index(
                sink,
                seat,
                turn_sequence=intent.turn_sequence,
                seed_hint=intent.seed_hint or intent.source_ref,
            )
        chosen_indices[seat] = idx
        pile_oids = resolved_piles[seat][idx]
        sacrificed_by_player[seat] = list(pile_oids)
        sacrificed_oids.extend(pile_oids)

    if sacrificed_oids:
        tx_owner = ZoneTransitionOwner(sink)
        changes = [(oid, "graveyard") for oid in sacrificed_oids]
        tx_kinds = {oid: ZoneTransitionKind.SACRIFICE for oid in sacrificed_oids}
        tx_owner.move_cards_simultaneously(
            changes,
            reason=WHIMS_OF_THE_FATES_NAME,
            transition_kinds=tx_kinds,
        )

    record = {
        "source_ref": intent.source_ref,
        "controller": controller,
        "player_order": list(ordered_seats),
        "piles_by_player": resolved_piles,
        "chosen_pile_indices": chosen_indices,
        "sacrificed_by_player": sacrificed_by_player,
        "sacrificed_object_ids": sacrificed_oids,
        "sacrificed_count": len(sacrificed_oids),
        "turn_sequence": intent.turn_sequence,
    }
    ctrl_state = players.get(controller)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, WHIMS_OF_THE_FATES_STATS_KEY).append(record)

    _log_event(
        sink,
        controller,
        WHIMS_OF_THE_FATES_EVENT,
        f"{WHIMS_OF_THE_FATES_NAME}: sacrificed {len(sacrificed_oids)} permanent(s) across {len(ordered_seats)} player(s)",
        record,
    )
    return controller, record


def execute_p2_b4_43_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ReverseTheSandsIntent):
        return _execute_reverse_the_sands(sink, intent)
    if isinstance(intent, WhimsOfTheFatesIntent):
        return _execute_whims_of_the_fates(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_43 intent: {type(intent).__name__}")
