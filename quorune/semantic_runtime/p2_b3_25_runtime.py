"""Stage B semantic runtime for P2 Bundle ``p2-b3-25`` (``p2-sb-85``).

Cards wired end-to-end:
1. Norn's Decree (``92c43ee1-0f7d-4993-8d3a-689cc87d7480``)
   - ``{2}{W}`` Enchantment
   - ``Whenever one or more creatures an opponent controls deal combat damage
     to you, that opponent gets a poison counter.``
   - ``Whenever a player attacks, if one or more players being attacked are
     poisoned, the attacking player draws a card.``
   - Ruling: A player is poisoned if that player has one or more poison counters.
   - Combat-damage batching: multiple creatures controlled by the same opponent
     dealing combat damage to you simultaneously grant that opponent a single
     poison counter.
   - Attack intervening-if (CR 603.4): checks attacked players for poison >= 1,
     and deduplicates per attack declaration (even when attacking multiple
     poisoned players in multiplayer).

2. Noxious Assault (``95c0611a-b6f1-4cb8-8b47-73aa9c2a7d2c``)
   - ``{3}{G}{G}`` Sorcery
   - ``Creatures you control get +2/+2 until end of turn. Whenever a creature
     blocks this turn, its controller gets a poison counter.``
   - Locks the set of creatures you control at resolution (CR 611.2c) and
     applies Layer 7c ``+2/+2`` until end of turn.
   - Registers a repeating ``creature.blocks`` delayed trigger expiring at the
     end of the current turn (CR 603.7); each blocking creature causes its
     controller to get a poison counter.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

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
            ev_data = getattr(ev, "data", None)
            if not isinstance(ev_data, Mapping):
                continue
            ev_type = str(getattr(ev, "event_type", "") or getattr(ev, "kind", "") or "")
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
        if getattr(ev, "event_type", None) != "norns_decree.attack_draw":
            continue
        data = getattr(ev, "data", None)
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
