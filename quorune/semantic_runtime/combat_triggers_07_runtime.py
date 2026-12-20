"""Consolidated P2 Stage B runtime module: combat_triggers_07_runtime.

Bundles: p2_b3_25_runtime, p2_b4_37_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller
from .semantic_runtime_helpers_01 import shared_card_owner_b8fc6491 as _card_owner
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield
from .semantic_runtime_helpers_03 import shared_player_in_game_cf070c8a as _player_in_game
from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db
from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record
from .semantic_runtime_helpers_03 import shared_card_type_line_53d94f30 as _card_type_line
from .semantic_runtime_helpers_03 import shared_is_creature_card_ae813483 as _is_creature_card
from .semantic_runtime_helpers_03 import shared_card_printed_power_a656e297 as _card_printed_power
from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_bd992ab6 as _ensure_annotations_list
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_e1f1ea9e as _ensure_stats_list
from .semantic_runtime_helpers_03 import shared_log_event_70ad093b as _log_event


# === p2_b3_25_runtime ===
# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

NORNS_DECREE_ORACLE_ID = "92c43ee1-0f7d-4993-8d3a-689cc87d7480"
NORNS_DECREE_NAME = "Norn's Decree"
NORNS_DECREE_COMBAT_DAMAGE_TEMPLATE_ID = "p2-b3-25-norns-decree-combat-damage-poison-v1"
NORNS_DECREE_COMBAT_DAMAGE_CAPABILITY = "trigger.norns_decree.combat_damage_poison"
NORNS_DECREE_COMBAT_DAMAGE_OP = "p2_b3_25_norns_decree_combat_damage_poison"

NORNS_DECREE_ATTACK_DRAW_TEMPLATE_ID = "p2-b3-25-norns-decree-attack-draw-v1"
NORNS_DECREE_ATTACK_DRAW_CAPABILITY = "trigger.norns_decree.attack_poisoned_draw"
NORNS_DECREE_ATTACK_DRAW_OP = "p2_b3_25_norns_decree_attack_draw"

NOXIOUS_ASSAULT_ORACLE_ID = "95c0611a-b6f1-4cb8-8b47-73aa9c2a7d2c"
NOXIOUS_ASSAULT_NAME = "Noxious Assault"
NOXIOUS_ASSAULT_TEMPLATE_ID = "p2-b3-25-noxious-assault-v1"
NOXIOUS_ASSAULT_CAPABILITY = "spell.noxious_assault.anthem_and_block_poison"
NOXIOUS_ASSAULT_OP = "p2_b3_25_noxious_assault"
NOXIOUS_ASSAULT_BLOCK_POISON_OP = "p2_b3_25_noxious_assault_block_poison"
NOXIOUS_ASSAULT_DT_FIELD = "p2_b3_25_noxious_assault_block_poison"

P2_B3_25_OPS: frozenset[str] = frozenset({
    NORNS_DECREE_COMBAT_DAMAGE_OP,
    NORNS_DECREE_ATTACK_DRAW_OP,
    NOXIOUS_ASSAULT_OP,
    NOXIOUS_ASSAULT_BLOCK_POISON_OP,
})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _card_is_creature(host: Any, card: Any) -> bool:
    """Return True if a battlefield permanent is currently a creature."""
    from ..characteristic_evaluation import type_parts

    public_query = getattr(host, "_public_object_query_result", None)
    if callable(public_query):
        try:
            result = public_query(card)
            types = getattr(result, "types", None)
            if types is not None:
                return any(str(t).casefold() == "creature" for t in types)
        except Exception:
            pass
    chars = getattr(card, "characteristics", None) or {}
    if isinstance(chars, Mapping):
        raw_types = chars.get("types")
        if raw_types:
            return any(str(t).casefold() == "creature" for t in raw_types)
        tl = str(chars.get("type_line") or "")
        if tl:
            types, _, _ = type_parts(tl)
            return any(str(t).casefold() == "creature" for t in types)
    card_db = getattr(host, "card_db", None)
    if card_db is not None and not getattr(card, "is_token", False):
        rec = None
        if hasattr(card_db, "lookup_by_oracle_id"):
            rec = card_db.lookup_by_oracle_id(getattr(card, "oracle_id", ""))
        if rec is None and hasattr(card_db, "lookup"):
            name = getattr(card, "printed_name", None) or getattr(card, "name", None)
            if name:
                try:
                    rec = card_db.lookup(str(name))
                except Exception:
                    rec = None
        if rec is not None:
            tl = str(getattr(rec, "type_line", "") or "")
            if tl:
                types, _, _ = type_parts(tl)
                return any(str(t).casefold() == "creature" for t in types)
    return False


def _player_poison_count(state: Any, seat: str) -> int:
    player = state.players.get(seat)
    if player is None:
        return 0
    return int(getattr(player, "poison", 0) or 0)


def _is_poisoned(state: Any, seat: str) -> bool:
    return _player_poison_count(state, seat) >= 1


def _give_poison_counter(sink: Any, seat: str, *, amount: int = 1, reason: str) -> bool:
    """Grant ``amount`` poison counters to ``seat`` if still in game."""
    from ..counter_state import CounterChange, commit_counter_changes, plan_counter_changes

    player = sink.state.players.get(seat)
    if player is None or not player.in_game or amount <= 0:
        return False
    plan = plan_counter_changes(sink, (CounterChange("player", seat, "poison", amount),))
    commit_counter_changes(sink, plan)
    sink._log(
        seat,
        "counter.poison.added",
        f"{seat} gets {amount} poison counter(s) ({reason}).",
        {"player": seat, "counter": "poison", "amount": amount, "poison_total": _player_poison_count(sink.state, seat), "reason": reason},
        importance=2,
        changed_players=[seat],
    )
    return True


def _combat_damage_opponent_seats(
    host: Any,
    damaged_player: str,
    context: Mapping[str, Any],
) -> tuple[str, ...]:
    """Identify distinct opponent seats whose creature(s) dealt combat damage to ``damaged_player``."""
    state = host.state
    event_id = str(context.get("event_id") or "")
    opponents: set[str] = set()

    # Prefer committed combat damage events when present in state.events.
    if event_id:
        for ev in reversed(getattr(state, "events", ())):
            ev_data = getattr(ev, "details", None)
            if not isinstance(ev_data, Mapping):
                continue
            ev_type = str(getattr(ev, "code", "") or "")
            if ev_type not in {"damage.dealt", "damage.result", "combat.damage"}:
                continue
            if str(ev_data.get("event_id") or "") != event_id:
                continue
            if ev_data.get("target") != damaged_player:
                continue
            if ev_data.get("combat") is False:
                continue
            src_controller = ev_data.get("source_controller") or ev_data.get("controller")
            if not src_controller and ev_data.get("source_object_id"):
                src_card = state.cards.get(str(ev_data["source_object_id"]))
                if src_card is not None:
                    src_controller = src_card.controller
            if isinstance(src_controller, str) and src_controller and src_controller != damaged_player:
                opponents.add(src_controller)

    # Fall back to live combat attackers targeting damaged_player (active opponent).
    if not opponents:
        combat = getattr(state, "combat", None)
        attackers = getattr(combat, "attackers", None) or {}
        for attacker_oid, target in attackers.items():
            if target != damaged_player:
                continue
            attacker = state.cards.get(attacker_oid)
            if attacker is None or attacker.zone != "battlefield" or attacker.phased_out:
                continue
            if attacker.controller != damaged_player and _card_is_creature(host, attacker):
                opponents.add(attacker.controller)

    # Secondary fallback: active seat if it's an opponent in combat damage step.
    if not opponents:
        active = getattr(state, "active_seat", None) or getattr(state, "active_player", None)
        if isinstance(active, str) and active and active != damaged_player:
            opponents.add(active)

    return tuple(sorted(opponents))


def _attacked_players_for_declaration(
    state: Any,
    attacking_player: str,
    context: Mapping[str, Any],
) -> tuple[str, ...]:
    """Return distinct player seats being attacked in this attack declaration."""
    seats: set[str] = set()
    defender = context.get("defender")
    if isinstance(defender, str) and defender in state.players:
        seats.add(defender)
    combat = getattr(state, "combat", None)
    attackers = getattr(combat, "attackers", None) or {}
    for attacker_oid, target in attackers.items():
        if not isinstance(target, str) or target not in state.players:
            continue
        attacker = state.cards.get(attacker_oid)
        if attacker is not None and attacker.controller == attacking_player:
            seats.add(target)
    return tuple(sorted(seats))


def _already_drew_for_attack(
    state: Any,
    *,
    source_object_id: str | None,
    source_logical_object_id: str | None,
    attacking_player: str,
    turn_sequence: int,
    combat_epoch: int,
) -> bool:
    for ev in reversed(getattr(state, "events", ())):
        if getattr(ev, "code", None) != "norns_decree.attack_draw":
            continue
        data = getattr(ev, "details", None)
        if not isinstance(data, Mapping):
            continue
        if (
            data.get("source_object_id") == source_object_id
            and data.get("source_logical_object_id") == source_logical_object_id
            and data.get("attacking_player") == attacking_player
            and data.get("turn_sequence") == turn_sequence
            and data.get("combat_epoch") == combat_epoch
        ):
            return True
    return False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NornsDecreeCombatDamagePoisonIntent:
    actor: str
    stack_ref: str
    opponents: tuple[str, ...]
    reason: str = NORNS_DECREE_NAME


@dataclass(frozen=True, slots=True)
class NornsDecreeAttackDrawIntent:
    actor: str
    stack_ref: str
    attacking_player: str
    attacked_players: tuple[str, ...]
    source_object_id: str | None = None
    source_logical_object_id: str | None = None
    turn_sequence: int = 0
    combat_epoch: int = 0
    reason: str = NORNS_DECREE_NAME


@dataclass(frozen=True, slots=True)
class NoxiousAssaultIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None = None
    source_logical_object_id: str | None = None
    reason: str = NOXIOUS_ASSAULT_NAME


@dataclass(frozen=True, slots=True)
class NoxiousAssaultBlockPoisonIntent:
    actor: str
    stack_ref: str
    blocker_controller: str
    blocker_ref: str | None = None
    reason: str = NOXIOUS_ASSAULT_NAME


P2_B3_25_INTENT_TYPES = (
    NornsDecreeCombatDamagePoisonIntent,
    NornsDecreeAttackDrawIntent,
    NoxiousAssaultIntent,
    NoxiousAssaultBlockPoisonIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_p2_b3_25_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> Any | None:
    """Bind ``p2_b3_25_*`` raw effects from a resolving StackItem to intents."""
    op = raw_effect.get("op")
    ctx = item.context if isinstance(getattr(item, "context", None), Mapping) else {}
    src_oid = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None) or ctx.get("source_object_id") or None
    src_lid = ctx.get("source_logical_object_id") or None
    if src_oid and not src_lid:
        src_card = host.state.cards.get(str(src_oid))
        if src_card is not None:
            src_lid = str(getattr(src_card, "logical_object_id", "") or "") or None

    if op == NORNS_DECREE_COMBAT_DAMAGE_OP:
        opponents = _combat_damage_opponent_seats(host, str(item.controller), ctx)
        return NornsDecreeCombatDamagePoisonIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            opponents=opponents,
            reason=NORNS_DECREE_NAME,
        )

    if op == NORNS_DECREE_ATTACK_DRAW_OP:
        attacking_player = str(ctx.get("player") or "")
        attacked_players = _attacked_players_for_declaration(host.state, attacking_player, ctx)
        return NornsDecreeAttackDrawIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            attacking_player=attacking_player,
            attacked_players=attacked_players,
            source_object_id=str(src_oid) if src_oid else None,
            source_logical_object_id=str(src_lid) if src_lid else None,
            turn_sequence=int(getattr(host.state, "turn_sequence", 0) or 0),
            combat_epoch=int(getattr(host.state, "extra_combat_phases", 0) or 0),
            reason=NORNS_DECREE_NAME,
        )

    if op == NOXIOUS_ASSAULT_OP:
        return NoxiousAssaultIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            source_object_id=str(src_oid) if src_oid else None,
            source_logical_object_id=str(src_lid) if src_lid else None,
            reason=NOXIOUS_ASSAULT_NAME,
        )

    if op == NOXIOUS_ASSAULT_BLOCK_POISON_OP:
        blocker_controller = str(raw_effect.get("blocker_controller") or ctx.get("blocker_controller") or ctx.get("controller") or "")
        blocker_ref = raw_effect.get("blocker_ref") or ctx.get("blocker_ref") or ctx.get("card") or None
        return NoxiousAssaultBlockPoisonIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            blocker_controller=blocker_controller,
            blocker_ref=str(blocker_ref) if blocker_ref else None,
            reason=NOXIOUS_ASSAULT_NAME,
        )

    return None


# ---------------------------------------------------------------------------
# Delayed trigger collection hook (for engine._dispatch_semantic_event)
# ---------------------------------------------------------------------------


def collect_noxious_assault_block_triggers(
    host: Any,
    event: str,
    context: Mapping[str, Any],
    *,
    trigger_batch: list[Any] | None = None,
) -> list[str]:
    """Collect active Noxious Assault delayed triggers when a creature blocks."""
    if event != "creature.blocks":
        return []
    state = host.state
    turn_seq = int(getattr(state, "turn_sequence", 0) or 0)
    delayed_rows = getattr(state, "delayed_triggers", ())
    if not delayed_rows:
        return []

    matching = [
        dt
        for dt in delayed_rows
        if dt.active
        and dt.event_kind == "creature.blocks"
        and NOXIOUS_ASSAULT_DT_FIELD in dt.condition
        and (dt.expires_turn_sequence is None or dt.expires_turn_sequence == turn_seq)
    ]
    if not matching:
        return []

    blocker_controller = context.get("controller")
    if not isinstance(blocker_controller, str) or not blocker_controller:
        return []
    blocker_ref = context.get("card")

    from ..delayed_triggers import materialize_delayed_trigger
    from ..trigger_processing import enqueue_trigger_batch

    created_items: list[Any] = []
    for dt in matching:
        ref = host._next_ref("S")
        item = materialize_delayed_trigger(
            dt,
            ref=ref,
            stack_id=host._stable_runtime_id("stack", ref),
            visibility=host.seats,
        )
        # Stamp the blocking creature's controller directly into the dynamic effect.
        dyn = list(item.context.get("dynamic_effects") or ())
        if dyn and isinstance(dyn[0], Mapping):
            item.context["dynamic_effects"] = [
                {
                    **dict(dyn[0]),
                    "blocker_controller": blocker_controller,
                    "blocker_ref": str(blocker_ref) if blocker_ref else None,
                },
                *dyn[1:],
            ]
        item.context["blocker_controller"] = blocker_controller
        if blocker_ref:
            item.context["blocker_ref"] = str(blocker_ref)
        created_items.append(item)

    if trigger_batch is not None:
        trigger_batch.extend(created_items)
    else:
        enqueue_trigger_batch(host, created_items)
    return [item.ref for item in created_items]


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def _execute_norns_decree_combat_damage_poison(
    sink: Any,
    intent: NornsDecreeCombatDamagePoisonIntent,
) -> dict[str, Any]:
    poisoned: list[str] = []
    for opp_seat in intent.opponents:
        if _give_poison_counter(sink, opp_seat, amount=1, reason=intent.reason):
            poisoned.append(opp_seat)
    return {"poisoned": tuple(poisoned)}


def _execute_norns_decree_attack_draw(
    sink: Any,
    intent: NornsDecreeAttackDrawIntent,
) -> dict[str, Any]:
    attacker_player = sink.state.players.get(intent.attacking_player)
    if attacker_player is None or not attacker_player.in_game:
        return {"drew": 0, "skipped": "attacker_not_in_game"}

    # Deduplicate when attacking multiple poisoned players in the same declaration.
    if _already_drew_for_attack(
        sink.state,
        source_object_id=intent.source_object_id,
        source_logical_object_id=intent.source_logical_object_id,
        attacking_player=intent.attacking_player,
        turn_sequence=intent.turn_sequence,
        combat_epoch=intent.combat_epoch,
    ):
        return {"drew": 0, "skipped": "duplicate_declaration"}

    # CR 603.4 intervening-if: one or more players being attacked must be poisoned.
    poisoned_defenders = tuple(
        seat for seat in intent.attacked_players if _is_poisoned(sink.state, seat)
    )
    if not poisoned_defenders:
        sink._log(
            intent.actor,
            "trigger.intervening_if_false",
            f"{NORNS_DECREE_NAME}: no attacked player is poisoned; no card drawn.",
            {
                "controller": intent.actor,
                "attacking_player": intent.attacking_player,
                "attacked_players": list(intent.attacked_players),
                "source": intent.stack_ref,
                "reason": intent.reason,
            },
            importance=1,
            changed_players=[intent.attacking_player],
        )
        return {"drew": 0, "skipped": "no_poisoned_defender"}

    sink._log(
        intent.actor,
        "norns_decree.attack_draw",
        f"{NORNS_DECREE_NAME}: {intent.attacking_player} draws a card for attacking poisoned player(s).",
        {
            "source_object_id": intent.source_object_id,
            "source_logical_object_id": intent.source_logical_object_id,
            "attacking_player": intent.attacking_player,
            "poisoned_defenders": list(poisoned_defenders),
            "turn_sequence": intent.turn_sequence,
            "combat_epoch": intent.combat_epoch,
            "reason": intent.reason,
        },
        importance=1,
        changed_players=[intent.attacking_player],
    )
    sink.draw(intent.attacking_player, 1, reason=intent.reason, private=True)
    return {"drew": 1, "poisoned_defenders": poisoned_defenders}


def _execute_noxious_assault(
    sink: Any,
    intent: NoxiousAssaultIntent,
) -> dict[str, Any]:
    from ..continuous_effect_model import (
        ContinuousEffectDuration,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import (
        ResolutionEffectSource,
        create_resolution_continuous_effect,
    )
    from ..trigger_processing import schedule_delayed_trigger

    actor_player = sink.state.players.get(intent.actor)
    if actor_player is None or not actor_player.in_game:
        return {"buffed": (), "delayed_trigger": None, "skipped": "actor_not_in_game"}

    # CR 611.2c: lock the set of creatures actor controls as Noxious Assault resolves.
    creatures = sorted(
        (
            card
            for card in sink.state.cards.values()
            if card.zone == "battlefield"
            and not card.phased_out
            and card.controller == intent.actor
            and _card_is_creature(sink, card)
        ),
        key=lambda c: c.ref,
    )

    buffed_refs: list[str] = []
    if creatures:
        source_oid = intent.source_object_id or None
        source_lid = intent.source_logical_object_id or None
        if source_oid and not source_lid:
            src_card = sink.state.cards.get(source_oid)
            if src_card is not None:
                source_lid = str(getattr(src_card, "logical_object_id", "") or "") or None
        source = ResolutionEffectSource(
            object_id=source_oid,
            logical_object_id=source_lid,
            stack_ref=intent.stack_ref,
        )
        create_resolution_continuous_effect(
            sink,
            source=source,
            targets=tuple(creatures),
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            operations=(ContinuousOperation("modify_power_toughness", [2, 2]),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        buffed_refs = [c.ref for c in creatures]
        sink._log(
            intent.actor,
            "continuous.pt_buff",
            f"{NOXIOUS_ASSAULT_NAME}: {len(buffed_refs)} creature(s) controlled by {intent.actor} get +2/+2 until end of turn.",
            {"targets": buffed_refs, "power_delta": 2, "toughness_delta": 2, "reason": intent.reason},
            importance=2,
            changed_objects=[c.object_id for c in creatures],
        )

    dt = schedule_delayed_trigger(
        sink,
        controller=intent.actor,
        label=f"{NOXIOUS_ASSAULT_NAME}: Whenever a creature blocks this turn, its controller gets a poison counter.",
        event_kind="creature.blocks",
        condition={NOXIOUS_ASSAULT_DT_FIELD: 1},
        stack_template={
            "label": f"{NOXIOUS_ASSAULT_NAME} — blocking creature's controller gets a poison counter",
            "context": {
                "dynamic_effects": [
                    {
                        "op": NOXIOUS_ASSAULT_BLOCK_POISON_OP,
                        "p2_b3_25_version": 1,
                    }
                ]
            },
        },
        source_object_id=intent.source_object_id,
        source_logical_object_id=intent.source_logical_object_id,
        once=False,
        expires_turn_sequence=sink.state.turn_sequence,
    )
    return {"buffed": tuple(buffed_refs), "delayed_trigger": dt.ref}


def _execute_noxious_assault_block_poison(
    sink: Any,
    intent: NoxiousAssaultBlockPoisonIntent,
) -> dict[str, Any]:
    if not intent.blocker_controller:
        return {"poisoned": False, "skipped": "missing_blocker_controller"}
    ok = _give_poison_counter(sink, intent.blocker_controller, amount=1, reason=intent.reason)
    return {"poisoned": ok, "blocker_controller": intent.blocker_controller}


def execute_p2_b3_25_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, NornsDecreeCombatDamagePoisonIntent):
        return intent.actor, _execute_norns_decree_combat_damage_poison(sink, intent)
    if isinstance(intent, NornsDecreeAttackDrawIntent):
        return intent.actor, _execute_norns_decree_attack_draw(sink, intent)
    if isinstance(intent, NoxiousAssaultIntent):
        return intent.actor, _execute_noxious_assault(sink, intent)
    if isinstance(intent, NoxiousAssaultBlockPoisonIntent):
        return intent.actor, _execute_noxious_assault_block_poison(sink, intent)
    raise TypeError(f"Unsupported p2-b3-25 intent: {type(intent).__name__}")


P2_B3_25_HANDLERS: tuple[Any, ...] = ()


# === p2_b4_37_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PREDICT_ORACLE_ID = "72a7faa0-cb0c-4841-84f3-e340b19fe045"
PREDICT_NAME = "Predict"
PREDICT_CAPABILITY = "spell.predict.choose_name_mill_conditional_draw"
PREDICT_TEMPLATE_ID = "p2-b4-37-predict-v1"
PREDICT_OP = "p2_b4_37_predict"
PREDICT_HANDLER_ID = "choice.p2_b4_37.predict.v1"
PREDICT_EVENT = "p2.b4_37.predict.resolved"
PREDICT_STATS_KEY = "p2_b4_37_predict_records"

ARAHBO_ORACLE_ID = "66944a11-40a1-4f3a-9f83-52324e0edfef"
ARAHBO_NAME = "Arahbo, Roar of the World"

ARAHBO_EMINENCE_CAPABILITY = "trigger.eminence.arahbo_begin_combat_cat_pump"
ARAHBO_EMINENCE_TEMPLATE_ID = "p2-b4-37-arahbo-eminence-v1"
ARAHBO_EMINENCE_OP = "p2_b4_37_arahbo_eminence"
ARAHBO_EMINENCE_HANDLER_ID = "choice.p2_b4_37.arahbo_eminence.v1"
ARAHBO_EMINENCE_EVENT = "p2.b4_37.arahbo.eminence_pumped"
ARAHBO_EMINENCE_ANNOTATION = "p2_b4_37_arahbo_eminence_pump"

ARAHBO_ATTACK_CAPABILITY = "trigger.attacks.arahbo_cat_pay_double_power_trample"
ARAHBO_ATTACK_TEMPLATE_ID = "p2-b4-37-arahbo-attack-v1"
ARAHBO_ATTACK_OP = "p2_b4_37_arahbo_attack"
ARAHBO_ATTACK_HANDLER_ID = "choice.p2_b4_37.arahbo_attack.v1"
ARAHBO_ATTACK_EVENT = "p2.b4_37.arahbo.attack_pumped"
ARAHBO_ATTACK_DECLINED_EVENT = "p2.b4_37.arahbo.attack_declined"
ARAHBO_ATTACK_ANNOTATION = "p2_b4_37_arahbo_attack_pump"

ARAHBO_PUMPS_STATS_KEY = "p2_b4_37_arahbo_pumps"

P2_B4_37_ORACLE_IDS: dict[str, str] = {
    PREDICT_NAME: PREDICT_ORACLE_ID,
    ARAHBO_NAME: ARAHBO_ORACLE_ID,
}

P2_B4_37_OPS: frozenset[str] = frozenset(
    {
        PREDICT_OP,
        ARAHBO_EMINENCE_OP,
        ARAHBO_ATTACK_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------





def _normalize_card_name(name: str) -> str:
    return " ".join(str(name or "").strip().lower().split())












def _in_command_or_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() in {"command", "battlefield"}












def _is_cat_creature(host_or_query: Any, card: Any) -> bool:
    if not _is_creature_card(host_or_query, card):
        return False
    tl = _card_type_line(host_or_query, card)
    if tl and "cat" in type_parts(tl)[1]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        subtypes = annotations.get("subtypes")
        if isinstance(subtypes, (list, tuple, set, frozenset)):
            if any(str(s).lower() == "cat" for s in subtypes):
                return True
        copied = annotations.get("copied_characteristics")
        if isinstance(copied, Mapping):
            ctl = str(copied.get("type_line") or "")
            if ctl and "cat" in type_parts(ctl)[1]:
                return True
    return False










def _move_card_safe(sink: Any, card: Any, destination: str) -> bool:
    """Move ``card`` to ``destination`` via ZoneTransitionOwner with fallback."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, destination)
        return True
    except Exception:
        pass
    old_zone = str(getattr(card, "zone", "") or "").lower()
    card_owner = _card_owner(card)
    players = getattr(state, "players", None) or {}
    pstate = players.get(card_owner)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_zone = zones.get(old_zone)
            if isinstance(src_zone, list):
                src_zone[:] = [
                    x for x in src_zone if x != object_id and x != getattr(card, "ref", None)
                ]
            dst_zone = zones.get(destination)
            if isinstance(dst_zone, list) and object_id not in dst_zone:
                dst_zone.append(object_id)
    card.zone = destination
    if destination != "battlefield":
        card.tapped = False
    return True


def _draw_cards_safe(sink: Any, seat: str, count: int) -> list[str]:
    """Draw ``count`` cards from ``seat``'s library to hand."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None or count <= 0:
        return []
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library")
    if not isinstance(library, list):
        return []
    drawn_refs: list[str] = []
    for _ in range(count):
        if not library:
            break
        top_id = library[-1]
        card = _card_by_object_id_or_ref(state, str(top_id))
        if card is None:
            library.pop()
            continue
        _move_card_safe(sink, card, "hand")
        drawn_refs.append(str(getattr(card, "ref", "") or getattr(card, "object_id", "")))
    return drawn_refs


def arahbo_eot_bonus(
    host_or_query: Any,
    card_or_ref: Any,
    *,
    turn_sequence: int | None = None,
) -> tuple[int, int, tuple[str, ...]]:
    """Return ``(power_delta, toughness_delta, keywords)`` from active Arahbo
    end-of-turn pumps on ``card_or_ref`` (CR 400.7-aware).
    """
    state = _resolve_state(host_or_query)
    card = (
        _card_by_object_id_or_ref(state, card_or_ref)
        if isinstance(card_or_ref, str)
        else card_or_ref
    )
    if card is None or not _on_battlefield(card):
        return (0, 0, ())
    target_oid = str(getattr(card, "object_id", "") or "")
    target_ref = str(getattr(card, "ref", "") or "")
    p_delta = 0
    t_delta = 0
    keywords: list[str] = []
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        pumps = stats.get(ARAHBO_PUMPS_STATS_KEY)
        if not isinstance(pumps, list):
            continue
        for entry in pumps:
            if not isinstance(entry, Mapping):
                continue
            if turn_sequence is not None and entry.get("turn_sequence") != turn_sequence:
                continue
            entry_oid = str(entry.get("target_object_id") or "")
            entry_ref = str(entry.get("target_ref") or "")
            if entry_oid:
                if entry_oid != target_oid:
                    continue
            elif not target_ref or entry_ref != target_ref:
                continue
            p_delta += int(entry.get("power_delta", 0) or 0)
            t_delta += int(entry.get("toughness_delta", 0) or 0)
            for kw in entry.get("keywords") or ():
                kw_l = str(kw).lower()
                if kw_l and kw_l not in keywords:
                    keywords.append(kw_l)
    return (p_delta, t_delta, tuple(keywords))


def _card_effective_power(host_or_query: Any, card: Any) -> int:
    """Compute a creature's current effective power (including +1/+1 counters
    and active Arahbo EOT pumps).
    """
    state = _resolve_state(host_or_query)
    if _on_battlefield(card):
        query_fn = getattr(host_or_query, "_public_object_query_result", None)
        if callable(query_fn):
            try:
                row = query_fn(card, _maximum_layer=None)
                eff_p = getattr(row, "effective_power", None)
                if eff_p is not None:
                    # Add Arahbo EOT pumps if the native query layer didn't track them.
                    p_bonus, _, _ = arahbo_eot_bonus(state, card)
                    return int(eff_p) + p_bonus
            except Exception:
                pass
    base = _card_printed_power(host_or_query, card)
    counters = getattr(card, "counters", None)
    plus = 0
    minus = 0
    if isinstance(counters, Mapping):
        plus = int(counters.get("+1/+1", 0) or 0)
        minus = int(counters.get("-1/-1", 0) or 0)
    p_bonus, _, _ = arahbo_eot_bonus(state, card)
    return base + plus - minus + p_bonus


def cleanup_arahbo_eot_effects(
    host_or_query: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Remove Arahbo end-of-turn pumps (all or matching ``turn_sequence``)."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    removed = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        pumps = stats.get(ARAHBO_PUMPS_STATS_KEY)
        if not isinstance(pumps, list):
            continue
        kept: list[dict[str, Any]] = []
        for entry in pumps:
            if not isinstance(entry, Mapping):
                removed += 1
                continue
            if turn_sequence is None or entry.get("turn_sequence") == turn_sequence:
                removed += 1
            else:
                kept.append(dict(entry))
        stats[ARAHBO_PUMPS_STATS_KEY] = kept
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        kept_anns = []
        for ann in anns:
            if (
                isinstance(ann, Mapping)
                and ann.get("kind") in (ARAHBO_EMINENCE_ANNOTATION, ARAHBO_ATTACK_ANNOTATION)
                and (turn_sequence is None or ann.get("turn_sequence") == turn_sequence)
            ):
                continue
            kept_anns.append(ann)
        state.annotations = kept_anns
    return removed


def can_pay_1gw(host_or_query: Any, seat: str) -> bool:
    """Return True if ``seat``'s mana pool can pay ``{1}{G}{W}``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return False
    g = int(pool.get("G", 0) or 0)
    w = int(pool.get("W", 0) or 0)
    if g < 1 or w < 1:
        return False
    total = sum(max(0, int(v or 0)) for v in pool.values())
    return total >= 3


def _pay_1gw(host_or_query: Any, seat: str) -> bool:
    """Deduct ``{1}{G}{W}`` from ``seat``'s mana pool if affordable."""
    if not can_pay_1gw(host_or_query, seat):
        return False
    state = _resolve_state(host_or_query)
    pool = getattr(state.players[seat], "mana_pool", None)
    if not isinstance(pool, dict):
        return False
    pool["G"] = int(pool.get("G", 0) or 0) - 1
    pool["W"] = int(pool.get("W", 0) or 0) - 1
    # Pay the {1} generic cost from colorless first, then any available color.
    for color in ("C", "G", "W", "U", "B", "R"):
        if int(pool.get(color, 0) or 0) > 0:
            pool[color] = int(pool[color]) - 1
            return True
    for color in list(pool.keys()):
        if int(pool.get(color, 0) or 0) > 0:
            pool[color] = int(pool[color]) - 1
            return True
    return False


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_players_for_predict(host_or_query: Any) -> tuple[str, ...]:
    """Return seats of all players currently in the game."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    return tuple(
        str(seat) for seat, pstate in players.items() if bool(getattr(pstate, "in_game", True))
    )


def legal_cats_for_arahbo_eminence(
    host_or_query: Any,
    controller: str,
    source_ref: str = "",
) -> tuple[str, ...]:
    """Return refs of other Cat creatures on the battlefield controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref == source_ref:
            continue
        if _is_cat_creature(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def arahbo_eminence_condition_met(
    host_or_query: Any,
    source_ref: str,
) -> bool:
    """CR 603.4 / CR 903.3 intervening-if: Arahbo is in command zone or on battlefield."""
    card = _card_by_ref(host_or_query, source_ref)
    if card is None:
        return False
    return _in_command_or_battlefield(card)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PredictIntent:
    actor: str
    source_ref: str
    target_player: str
    chosen_name: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ArahboEminenceIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ArahboAttackIntent:
    actor: str
    source_ref: str
    attacker_ref: str
    pay_mana: bool
    mana_already_paid: bool
    turn_sequence: int


P2_B4_37_INTENT_TYPES = (
    PredictIntent,
    ArahboEminenceIntent,
    ArahboAttackIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_37_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B4_37_OPS:
        return None
    if raw_effect.get("p2_b4_37_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_37_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = _card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == PREDICT_OP:
            if "target_player" not in bound and item_ctx.get("target_player"):
                bound["target_player"] = str(item_ctx["target_player"])
            if "chosen_name" not in bound and item_ctx.get("chosen_name"):
                bound["chosen_name"] = str(item_ctx["chosen_name"])
        elif op == ARAHBO_EMINENCE_OP:
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])
        elif op == ARAHBO_ATTACK_OP:
            if "attacker_ref" not in bound and item_ctx.get("attacker_ref"):
                bound["attacker_ref"] = str(item_ctx["attacker_ref"])
            if "pay_mana" not in bound and "pay_mana" in item_ctx:
                bound["pay_mana"] = bool(item_ctx["pay_mana"])
            if "mana_already_paid" not in bound and item_ctx.get("mana_already_paid"):
                bound["mana_already_paid"] = bool(item_ctx["mana_already_paid"])

    targets = getattr(item, "targets", None)
    if targets:
        first_target = targets[0]
        if op == PREDICT_OP and "target_player" not in bound and isinstance(first_target, str):
            bound["target_player"] = first_target
        elif op == ARAHBO_EMINENCE_OP and "target_ref" not in bound and isinstance(first_target, str):
            bound["target_ref"] = first_target

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_predict(sink: Any, intent: PredictIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target_player = intent.target_player
    chosen_name = str(intent.chosen_name or "").strip()
    norm_chosen = _normalize_card_name(chosen_name)

    if not _player_in_game(state, target_player):
        details = {
            "source_ref": intent.source_ref,
            "target_player": target_player,
            "chosen_name": chosen_name,
            "fizzled": True,
            "reason": "target_player_not_in_game",
            "milled_ref": None,
            "milled_name": None,
            "matched": False,
            "cards_drawn": 0,
            "drawn_refs": [],
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            PREDICT_EVENT,
            f"{PREDICT_NAME}: target player {target_player} is no longer in the game",
            details,
        )
        return actor, details

    # Mill 1 card from target_player's library (CR 701.13).
    p_target = state.players[target_player]
    library = (getattr(p_target, "zones", None) or {}).get("library")
    milled_ref: str | None = None
    milled_name: str | None = None
    matched = False
    if isinstance(library, list) and library:
        top_id = str(library[-1])
        milled_card = _card_by_object_id_or_ref(state, top_id)
        if milled_card is not None:
            _move_card_safe(sink, milled_card, "graveyard")
            milled_ref = str(getattr(milled_card, "ref", "") or top_id)
            milled_name = str(getattr(milled_card, "printed_name", "") or "")
            if norm_chosen and _normalize_card_name(milled_name) == norm_chosen:
                matched = True

    draw_count = 2 if matched else 1
    drawn_refs = _draw_cards_safe(sink, actor, draw_count)

    details = {
        "source_ref": intent.source_ref,
        "target_player": target_player,
        "chosen_name": chosen_name,
        "fizzled": False,
        "milled_ref": milled_ref,
        "milled_name": milled_name,
        "matched": matched,
        "cards_drawn": len(drawn_refs),
        "requested_draws": draw_count,
        "drawn_refs": drawn_refs,
        "turn_sequence": intent.turn_sequence,
    }
    p_actor = getattr(state, "players", {}).get(actor)
    if p_actor is not None:
        _ensure_stats_list(p_actor, PREDICT_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        actor,
        PREDICT_EVENT,
        (
            f"{PREDICT_NAME}: {target_player} milled {milled_name or 'nothing'} "
            f"(named {chosen_name!r}, match={matched}); {actor} drew {len(drawn_refs)}"
        ),
        details,
    )
    return actor, details


def _execute_arahbo_eminence(
    sink: Any,
    intent: ArahboEminenceIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not arahbo_eminence_condition_met(sink, intent.source_ref):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "pumped": False,
            "reason": "arahbo_not_in_command_or_battlefield",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    if not intent.target_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": None,
            "pumped": False,
            "reason": "no_legal_cat_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target = _card_by_ref(sink, intent.target_ref)
    if (
        target is None
        or not _on_battlefield(target)
        or _card_controller(target) != actor
        or target.ref == intent.source_ref
        or not _is_cat_creature(sink, target)
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "pumped": False,
            "reason": "illegal_or_missing_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    rider = {
        "kind": ARAHBO_EMINENCE_ANNOTATION,
        "source_ref": intent.source_ref,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "controller": actor,
        "power_delta": 3,
        "toughness_delta": 3,
        "keywords": [],
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, ARAHBO_PUMPS_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        **rider,
        "pumped": True,
    }
    _log_event(
        sink,
        actor,
        ARAHBO_EMINENCE_EVENT,
        f"{ARAHBO_NAME} (Eminence): {target.ref} gets +3/+3 until end of turn",
        details,
    )
    return actor, details


def _execute_arahbo_attack(
    sink: Any,
    intent: ArahboAttackIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not intent.pay_mana:
        details = {
            "source_ref": intent.source_ref,
            "attacker_ref": intent.attacker_ref,
            "paid": False,
            "pumped": False,
            "reason": "declined",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            ARAHBO_ATTACK_DECLINED_EVENT,
            f"{ARAHBO_NAME}: declined to pay {{1}}{{G}}{{W}} for {intent.attacker_ref}",
            details,
        )
        return actor, details

    if not intent.mana_already_paid and not _pay_1gw(sink, actor):
        details = {
            "source_ref": intent.source_ref,
            "attacker_ref": intent.attacker_ref,
            "paid": False,
            "pumped": False,
            "reason": "insufficient_mana",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            ARAHBO_ATTACK_DECLINED_EVENT,
            f"{ARAHBO_NAME}: insufficient mana to pay {{1}}{{G}}{{W}} for {intent.attacker_ref}",
            details,
        )
        return actor, details

    attacker = _card_by_ref(sink, intent.attacker_ref)
    if (
        attacker is None
        or not _on_battlefield(attacker)
        or _card_controller(attacker) != actor
        or attacker.ref == intent.source_ref
        or not _is_cat_creature(sink, attacker)
    ):
        details = {
            "source_ref": intent.source_ref,
            "attacker_ref": intent.attacker_ref,
            "paid": True,
            "pumped": False,
            "reason": "attacker_no_longer_valid",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    x_power = max(0, _card_effective_power(sink, attacker))
    rider = {
        "kind": ARAHBO_ATTACK_ANNOTATION,
        "source_ref": intent.source_ref,
        "target_object_id": str(getattr(attacker, "object_id", "") or ""),
        "target_ref": str(attacker.ref),
        "controller": actor,
        "power_delta": x_power,
        "toughness_delta": x_power,
        "keywords": ["trample"],
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, ARAHBO_PUMPS_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        **rider,
        "paid": True,
        "pumped": True,
        "x_power": x_power,
    }
    _log_event(
        sink,
        actor,
        ARAHBO_ATTACK_EVENT,
        f"{ARAHBO_NAME}: {attacker.ref} gains trample and +{x_power}/+{x_power} until end of turn",
        details,
    )
    return actor, details


def execute_p2_b4_37_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PredictIntent):
        return _execute_predict(sink, intent)
    if isinstance(intent, ArahboEminenceIntent):
        return _execute_arahbo_eminence(sink, intent)
    if isinstance(intent, ArahboAttackIntent):
        return _execute_arahbo_attack(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_37 intent: {type(intent).__name__}")
