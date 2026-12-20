"""Stage B real runtime handlers, bindings, and intents for P2 Batch 2 ``p2-sb-50`` (``p2-b2-35``).

Cards covered (``token.creation`` bundle):
1. Thrill-Kill Disciple (``7273118b-08af-41cd-a316-6bf61dc45b6c``, PIP, ``{2}{R}``, 3/2)
   - Node 0: ``Squad—{1}, Discard a card.`` (CR 702.157a-b, CR 601.2f, CR 601.2h,
     CR 701.9a, CR 707.2, CR 603.6a, CR 608.2h).
     * Additional cost may be paid any number of times: ``{1}`` + discard a card per payment.
     * On ETB, creates that many tokens that are copies of Thrill-Kill Disciple (copiable
       values only; copies do not inherit ``paid_entry_copy_count`` so they never re-trigger
       Squad, but they DO inherit the printed death trigger creating a Junk token).
     * Works via LKI snapshot if Thrill-Kill Disciple left the battlefield before resolution.
   - Node 1: ``When this creature dies, create a Junk token.`` (already exact & trusted via
     ``create-fixed-junk-token-v1`` / ``tap_sac_impulse_one_v1``).
2. Kate Stewart (``c1b9475e-a272-4820-b5f0-25f7a94ff834``, WHO, ``{1}{U}{R}{W}``, 3/3)
   - Node 0: ``Whenever you put one or more time counters on a permanent you control,
     create a 1/1 white Soldier creature token.`` (already exact & trusted via
     ``fixed-typed-effect-placement-occurrence-trigger-v1`` / ``counter.put``).
   - Node 1: ``Whenever Kate Stewart attacks, you may pay {8}. If you do, attacking creatures
     get +X/+X until end of turn, where X is the number of time counters among permanents
     you control.`` (CR 508.1, CR 508.3a, CR 603.2, CR 118.12, CR 611.2c, CR 613.4c, CR 122.1).
     * Optional ``{8}`` payment; auto-continues if unaffordable.
     * Counts X across non-phased-out permanents you control on the battlefield at resolution
       (after paying ``{8}``); excludes exiled cards, opponents' permanents, and non-time counters.
     * Locks in both X and the set of currently attacking creatures when the Layer 7c
       ``UNTIL_END_OF_TURN`` continuous effect is created (CR 611.2c).

Choice handlers live in ``quorune.semantic_choices.p2_b2_35_choices``.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..replacement.immutable import FrozenMap
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan, PayManaCostIntent, ZoneMoveIntent

# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

THRILL_KILL_NAME = "Thrill-Kill Disciple"
THRILL_KILL_ORACLE_ID = "7273118b-08af-41cd-a316-6bf61dc45b6c"
THRILL_KILL_TEMPLATE_ID = "p2-b2-35-thrill-kill-disciple-squad-v1"
THRILL_KILL_CAPABILITY = "keyword.squad.fixed_mana_and_discard"
THRILL_KILL_SQUAD_OP = "p2_b2_35_thrill_kill_squad_etb"
THRILL_KILL_SQUAD_HANDLER_ID = "p2.b2_35.thrill-kill-disciple-squad-etb.v1"
THRILL_KILL_DISCARD_OP = "p2_b2_35_thrill_kill_squad_discard"
THRILL_KILL_DISCARD_HANDLER_ID = "choice.p2_b2_35.thrill-kill-squad-discard.v1"
THRILL_KILL_INSTANCE_ID = "front:n1"
THRILL_KILL_LKI_SNAPSHOT_CONTEXT = "p2_b2_35_thrill_kill_lki_snapshot"
THRILL_KILL_SQUAD_COUNT_CONTEXT = "p2_b2_35_squad_count"
THRILL_KILL_SQUAD_ANNOTATION = "p2_b2_35_squad_paid_count"
THRILL_KILL_RUNTIME_DEPS: tuple[str, ...] = (
    "casting.additional.paid_entry_copy",
    "choice.affected_player.fixed_discard",
    "token.creation.fixed_copy",
    "trigger.placement.apnap",
)

KATE_STEWART_NAME = "Kate Stewart"
KATE_STEWART_ORACLE_ID = "c1b9475e-a272-4820-b5f0-25f7a94ff834"
KATE_STEWART_TEMPLATE_ID = "p2-b2-35-kate-stewart-attack-pump-v1"
KATE_STEWART_CAPABILITY = "trigger.attack.kate_stewart_optional_pay_8_pump_by_time_counters"
KATE_STEWART_ATTACK_OP = "p2_b2_35_kate_stewart_attack_pump"
KATE_STEWART_ATTACK_HANDLER_ID = "choice.p2_b2_35.kate-stewart-attack-pump.v1"
KATE_STEWART_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
)

P2_B2_35_CAPABILITIES: tuple[str, ...] = (
    THRILL_KILL_CAPABILITY,
    KATE_STEWART_CAPABILITY,
)

P2_B2_35_ORACLE_IDS: dict[str, str] = {
    THRILL_KILL_NAME: THRILL_KILL_ORACLE_ID,
    KATE_STEWART_NAME: KATE_STEWART_ORACLE_ID,
}

P2_B2_35_OPS: frozenset[str] = frozenset({
    THRILL_KILL_SQUAD_OP,
    THRILL_KILL_DISCARD_OP,
    KATE_STEWART_ATTACK_OP,
})


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _require_current_resolving_stack_item(sink: Any, stack_ref: str, actor: str, label: str) -> Any:
    item = next(
        (
            entry
            for entry in reversed(sink.state.stack)
            if entry.ref == stack_ref
            and entry.controller == actor
            and entry.context.get("currently_resolving") is True
        ),
        None,
    )
    if item is None:
        raise SemanticNodeError(f"{label} requires its current resolving stack item")
    return item


def _actor_can_pay_generic(host: Any, actor: str, amount: int) -> bool:
    if amount <= 0:
        return True
    try:
        requirements = host._mana_vector({"GENERIC": amount})
        return bool(host._cost_is_affordable(actor, requirements))
    except Exception:
        return False


def _total_available_generic_mana(host: Any, actor: str) -> int:
    """Return the maximum generic mana ``actor`` can currently pay (mana pool + untapped mana sources)."""
    total = 0
    player = host.state.players.get(actor)
    if player is None:
        return 0
    try:
        pool = getattr(player, "mana_pool", None) or {}
        if isinstance(pool, Mapping):
            for val in pool.values():
                if type(val) is int and val > 0:
                    total += val
    except Exception:
        pass
    # Probe monotonically using the engine's canonical affordability check to avoid drift.
    # Bound upper search by pool + battlefield permanent count * 3 + 16 (plenty for normal games).
    bf_count = len(player.zones.get("battlefield", ()))
    upper = max(total, 0) + bf_count * 3 + 16
    if not _actor_can_pay_generic(host, actor, 1):
        return 0
    lo, hi = 1, 1
    while hi <= upper and _actor_can_pay_generic(host, actor, hi):
        lo = hi
        hi *= 2
    hi = min(hi, upper)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if _actor_can_pay_generic(host, actor, mid):
            lo = mid
        else:
            hi = mid - 1
    return lo


def count_controlled_time_counters(host: Any, controller: str) -> int:
    """Count total time counters among non-phased-out permanents ``controller`` controls (CR 110.1, CR 122.1)."""
    total = 0
    for card in host.state.cards.values():
        if (
            card.zone == "battlefield"
            and not card.phased_out
            and card.controller == controller
        ):
            raw = card.counters.get("time", 0)
            if type(raw) is int and raw > 0:
                total += raw
    return total


# ---------------------------------------------------------------------------
# 1. Thrill-Kill Disciple — Squad—{1}, Discard a card (CR 702.157)
# ---------------------------------------------------------------------------


def eligible_squad_discard_refs(host: Any, actor: str, *, exclude_ref: str | None = None) -> tuple[str, ...]:
    """Return sorted refs of cards in ``actor``'s hand eligible to be discarded for Squad."""
    player = host.state.players.get(actor)
    if player is None:
        return ()
    refs: list[str] = []
    for oid in player.zones.get("hand", ()):
        card = host.state.cards.get(oid)
        if card is None or card.zone != "hand" or card.owner != actor:
            continue
        if exclude_ref and card.ref == exclude_ref:
            continue
        refs.append(card.ref)
    return tuple(sorted(refs))


def max_squad_payments(host: Any, actor: str, *, exclude_ref: str | None = None) -> int:
    """Maximum number of times ``actor`` can pay ``Squad—{1}, Discard a card`` right now."""
    hand_count = len(eligible_squad_discard_refs(host, actor, exclude_ref=exclude_ref))
    if hand_count <= 0:
        return 0
    mana_cap = _total_available_generic_mana(host, actor)
    return min(hand_count, mana_cap)


def _execute_squad_payment(
    host: Any,
    actor: str,
    spell_card: Any,
    *,
    squad_count: int,
    discard_refs: Sequence[str],
    reason: str,
) -> dict[str, Any]:
    """Validate and atomically pay ``squad_count`` times ``{1}, Discard a card``."""
    from ..zone_trigger_events import ZoneTransitionKind

    if type(squad_count) is not int or isinstance(squad_count, bool) or squad_count < 0:
        raise SemanticNodeError("Squad payment count must be a non-negative integer")
    if squad_count == 0:
        return {"squad_count": 0, "mana_paid": 0, "discarded_refs": []}

    chosen = tuple(discard_refs)
    if len(chosen) != squad_count or any(type(r) is not str or not r for r in chosen):
        raise SemanticNodeError(
            f"Squad paid {squad_count} time(s) requires exactly {squad_count} card(s) to discard"
        )
    if len(set(chosen)) != len(chosen):
        raise SemanticNodeError("Squad discard choices must be distinct cards")

    exclude_ref = spell_card.ref if spell_card is not None and spell_card.zone == "hand" else None
    legal_set = set(eligible_squad_discard_refs(host, actor, exclude_ref=exclude_ref))
    cards_to_discard = []
    for ref in chosen:
        if ref not in legal_set:
            raise SemanticNodeError(f"Card {ref!r} is not an eligible card in {actor}'s hand to discard for Squad")
        card = host._resolve_object(actor, ref, zones={"hand"})
        if card is None or card.zone != "hand" or card.owner != actor:
            raise SemanticNodeError(f"Card {ref!r} is no longer in {actor}'s hand")
        cards_to_discard.append(card)

    if not _actor_can_pay_generic(host, actor, squad_count):
        raise SemanticNodeError(f"{actor} cannot pay {{{squad_count}}} for {THRILL_KILL_NAME} Squad")

    # 1. Pay {squad_count} generic mana atomically.
    requirements = FrozenMap(host._mana_vector({"GENERIC": squad_count}))
    source_ref = spell_card.ref if spell_card is not None else None
    host.pay_mana_cost_intent(
        PayManaCostIntent(
            actor=actor,
            player=actor,
            requirements=requirements,
            reason=reason,
            event_code="mana.pay",
            message=f"{actor} paid {{{squad_count}}} for {THRILL_KILL_NAME} Squad.",
            details=FrozenMap({
                "source": source_ref or THRILL_KILL_NAME,
                "cost": f"{{{squad_count}}}",
                "squad_count": squad_count,
                "reason": reason,
            }),
            changed_object_ref=source_ref,
        )
    )

    # 2. Discard each chosen card with ZoneTransitionKind.DISCARD (CR 701.9a).
    discarded_refs: list[str] = []
    for card in cards_to_discard:
        host.move_object_intent(
            ZoneMoveIntent(
                actor=actor,
                object_ref=card.ref,
                expected_zones=("hand",),
                destination="graveyard",
                reason=reason,
                owned_only=True,
                controlled_only=False,
                expected_zone_change_counter=card.zone_change_counter,
                transition_kind=ZoneTransitionKind.DISCARD,
            )
        )
        discarded_refs.append(card.ref)

    # 3. Record paid_entry_copy fact for CR 702.157b ETB trigger matching.
    paid_fact = {
        "schema_version": 1,
        "keyword": "squad",
        "instance_id": THRILL_KILL_INSTANCE_ID,
        "count": squad_count,
    }
    if spell_card is not None:
        spell_card.annotations["paid_entry_copy"] = dict(paid_fact)
        spell_card.annotations[THRILL_KILL_SQUAD_ANNOTATION] = squad_count
    return {
        "squad_count": squad_count,
        "mana_paid": squad_count,
        "discarded_refs": discarded_refs,
        "paid_entry_copy": paid_fact,
    }


def pay_thrill_kill_squad_cost(
    host: Any,
    actor: str,
    spell_card: Any,
    *,
    squad_count: int,
    discard_refs: Sequence[str],
    reason: str = THRILL_KILL_NAME,
) -> dict[str, Any]:
    """Public helper to pay ``Thrill-Kill Disciple``'s ``Squad—{1}, Discard a card`` cost."""
    return _execute_squad_payment(
        host,
        actor,
        spell_card,
        squad_count=squad_count,
        discard_refs=discard_refs,
        reason=reason,
    )


def queue_thrill_kill_squad_etb_trigger(
    host: Any,
    card: Any,
    *,
    squad_count: int | None = None,
    reason: str = THRILL_KILL_NAME,
) -> str | None:
    """Capture LKI snapshot and enqueue ``Thrill-Kill Disciple``'s Squad ETB trigger when paid >= 1."""
    from ..model import StackItem
    from ..token_creation import token_copy_snapshot
    from ..trigger_processing import enqueue_trigger_batch

    if card is None or card.zone != "battlefield" or getattr(card, "object_kind", "card") == "token":
        return None
    if squad_count is None:
        raw_paid = card.annotations.get("paid_entry_copy")
        if isinstance(raw_paid, Mapping) and type(raw_paid.get("count")) is int:
            squad_count = raw_paid["count"]
        else:
            raw_ann = card.annotations.get(THRILL_KILL_SQUAD_ANNOTATION, 0)
            squad_count = raw_ann if type(raw_ann) is int else 0
    if type(squad_count) is not int or squad_count <= 0:
        return None

    snapshot = copy.deepcopy(token_copy_snapshot(host, card))
    # Never carry squad payment facts onto copy snapshots (CR 702.157b).
    ref = host._next_ref("S")
    item = StackItem(
        stack_id=host._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=card.controller,
        label=f"{THRILL_KILL_NAME} — Squad",
        source_object_id=card.object_id,
        visibility=list(host.seats),
        context={
            "event": "permanent.enter.self",
            "paid_entry_copy_instance": THRILL_KILL_INSTANCE_ID,
            "paid_entry_copy_count": squad_count,
            THRILL_KILL_SQUAD_COUNT_CONTEXT: squad_count,
            "source_logical_object_id": card.logical_object_id,
            "source_ref": card.ref,
            THRILL_KILL_LKI_SNAPSHOT_CONTEXT: snapshot,
            "dynamic_effects": [
                {
                    "op": THRILL_KILL_SQUAD_OP,
                    "p2_b2_35_version": 1,
                    "_source_object_id": card.object_id,
                    "_source_logical_object_id": card.logical_object_id,
                    "_source_ref": card.ref,
                    "_squad_count": squad_count,
                }
            ],
        },
    )
    enqueue_trigger_batch(host, [item])
    return ref


@dataclass(frozen=True, slots=True)
class ThrillKillPaySquadCostIntent:
    actor: str
    stack_ref: str
    spell_ref: str
    squad_count: int
    discard_refs: tuple[str, ...]
    reason: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("Squad payment intent requires an actor")
        if type(self.squad_count) is not int or isinstance(self.squad_count, bool) or self.squad_count < 0:
            raise SemanticNodeError("Squad payment count must be a non-negative integer")
        if type(self.reason) is not str or not self.reason:
            raise SemanticNodeError("Squad payment intent requires a reason")


def execute_thrill_kill_pay_squad_cost_intent(
    sink: Any,
    intent: ThrillKillPaySquadCostIntent,
) -> dict[str, Any]:
    spell_card = None
    if intent.spell_ref:
        for zone in ("hand", "stack"):
            try:
                spell_card = sink._resolve_object(intent.actor, intent.spell_ref, zones={zone})
                if spell_card is not None:
                    break
            except Exception:
                continue
    result = _execute_squad_payment(
        sink,
        intent.actor,
        spell_card,
        squad_count=intent.squad_count,
        discard_refs=intent.discard_refs,
        reason=intent.reason,
    )
    if intent.stack_ref and result["squad_count"] > 0:
        for entry in reversed(sink.state.stack):
            if entry.ref == intent.stack_ref and entry.controller == intent.actor:
                entry.context["paid_entry_copy_instance"] = THRILL_KILL_INSTANCE_ID
                entry.context["paid_entry_copy_count"] = result["squad_count"]
                entry.context[THRILL_KILL_SQUAD_COUNT_CONTEXT] = result["squad_count"]
                break
    return result


@dataclass(frozen=True, slots=True)
class ThrillKillSquadEtbIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    source_ref: str
    squad_count: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Thrill-Kill Disciple Squad ETB intent requires nonempty identities")
        if type(self.squad_count) is not int or isinstance(self.squad_count, bool) or self.squad_count < 0:
            raise SemanticNodeError("Squad ETB token count must be a non-negative integer")


def bind_thrill_kill_squad_discard(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    squad_count = raw_effect.get("squad_count")
    if type(squad_count) is not int or isinstance(squad_count, bool) or squad_count < 0:
        raise ValueError("Thrill-Kill Disciple squad_count must be a non-negative integer")
    spell_ref = str(raw_effect.get("spell_ref") or raw_effect.get("_spell_ref") or "")
    exclude_ref = spell_ref if spell_ref else None
    legal_refs = list(eligible_squad_discard_refs(host, item.controller, exclude_ref=exclude_ref))
    can_pay = _actor_can_pay_generic(host, item.controller, squad_count)
    return {
        **dict(raw_effect),
        "player": item.controller,
        "squad_count": squad_count,
        "_spell_ref": spell_ref,
        "_legal_discard_refs": legal_refs,
        "_can_pay_mana": can_pay,
    }


def bind_thrill_kill_squad_etb(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    from ..token_creation import token_copy_snapshot

    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Thrill-Kill Disciple Squad ETB requires its resolving triggered ability")

    ctx = item.context if isinstance(item.context, Mapping) else {}
    src_oid = str(raw_effect.get("_source_object_id") or item.source_object_id or "")
    src_card = host.state.cards.get(src_oid) if src_oid else None
    src_lid = str(
        raw_effect.get("_source_logical_object_id")
        or ctx.get("source_logical_object_id")
        or (src_card.logical_object_id if src_card is not None else "")
    )
    src_ref = str(
        raw_effect.get("_source_ref")
        or ctx.get("source_ref")
        or (src_card.ref if src_card is not None else "")
    )

    raw_count = raw_effect.get("_squad_count")
    if type(raw_count) is not int:
        raw_count = ctx.get("paid_entry_copy_count")
    if type(raw_count) is not int:
        raw_count = ctx.get(THRILL_KILL_SQUAD_COUNT_CONTEXT)
    if type(raw_count) is not int and src_card is not None:
        paid_fact = src_card.annotations.get("paid_entry_copy")
        if isinstance(paid_fact, Mapping) and type(paid_fact.get("count")) is int:
            raw_count = paid_fact["count"]
        else:
            raw_count = src_card.annotations.get(THRILL_KILL_SQUAD_ANNOTATION, 0)
    squad_count = raw_count if type(raw_count) is int and raw_count > 0 else 0

    if (
        THRILL_KILL_LKI_SNAPSHOT_CONTEXT not in ctx
        and src_card is not None
        and src_card.zone == "battlefield"
    ):
        try:
            item.context[THRILL_KILL_LKI_SNAPSHOT_CONTEXT] = copy.deepcopy(
                token_copy_snapshot(host, src_card)
            )
        except Exception:
            pass

    return {
        **dict(raw_effect),
        "player": item.controller,
        "_source_object_id": src_oid,
        "_source_logical_object_id": src_lid,
        "_source_ref": src_ref,
        "_squad_count": squad_count,
    }


@dataclass(frozen=True, slots=True)
class ThrillKillSquadEtbHandler:
    operation: str = THRILL_KILL_SQUAD_OP
    handler_id: str = THRILL_KILL_SQUAD_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("702.157a", "702.157b", "707.2", "603.6a", "608.2h")
    capability_dependencies: tuple[str, ...] = THRILL_KILL_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Thrill-Kill Disciple Squad ETB requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        raw_count = effect.get("_squad_count", 0)
        squad_count = raw_count if type(raw_count) is int and raw_count >= 0 else 0
        intent = ThrillKillSquadEtbIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_object_id=str(effect.get("_source_object_id") or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            source_ref=str(effect.get("_source_ref") or ""),
            squad_count=squad_count,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_thrill_kill_squad_etb_intent(
    sink: Any,
    intent: ThrillKillSquadEtbIntent,
) -> tuple[str, ...]:
    """Create ``intent.squad_count`` token copies of Thrill-Kill Disciple (CR 702.157b, CR 707.2)."""
    from ..token_creation import create_tokens, token_copy_snapshot

    item = _require_current_resolving_stack_item(sink, intent.stack_ref, intent.actor, THRILL_KILL_NAME)
    if intent.squad_count <= 0:
        return ()

    raw_snapshot = item.context.get(THRILL_KILL_LKI_SNAPSHOT_CONTEXT)
    copy_snapshot = copy.deepcopy(dict(raw_snapshot)) if isinstance(raw_snapshot, Mapping) else None
    src_card = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
    if (
        copy_snapshot is None
        and src_card is not None
        and src_card.zone == "battlefield"
        and (
            not intent.source_logical_object_id
            or src_card.logical_object_id == intent.source_logical_object_id
        )
    ):
        copy_snapshot = copy.deepcopy(token_copy_snapshot(sink, src_card))
    if copy_snapshot is None:
        raise SemanticNodeError("Thrill-Kill Disciple Squad ETB is missing its copy snapshot")

    created_refs = create_tokens(
        sink,
        intent.actor,
        name="",
        quantity=intent.squad_count,
        tapped=False,
        copy_of=intent.source_ref or None,
        copy_source_zone="battlefield",
        copy_snapshot=copy_snapshot,
        reason=intent.reason,
    )
    # CR 702.157b: token copies were NOT cast with squad paid — strip any squad payment fact.
    for ref in created_refs:
        for card in sink.state.cards.values():
            if card.ref == ref:
                card.annotations.pop("paid_entry_copy", None)
                card.annotations.pop(THRILL_KILL_SQUAD_ANNOTATION, None)
                break
    return tuple(created_refs)


# ---------------------------------------------------------------------------
# 2. Kate Stewart — Whenever Kate Stewart attacks, you may pay {8}. If you do,
#    attacking creatures get +X/+X until end of turn (X = controlled time counters).
# ---------------------------------------------------------------------------


def bind_kate_stewart_attack_pump(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Kate Stewart attack trigger requires its resolving triggered ability")
    src_oid = str(item.source_object_id or "")
    src_card = host.state.cards.get(src_oid) if src_oid else None
    ctx = item.context if isinstance(item.context, Mapping) else {}
    src_lid = str(
        ctx.get("source_logical_object_id")
        or (src_card.logical_object_id if src_card is not None else "")
    )
    src_ref = str(
        ctx.get("source_ref")
        or (src_card.ref if src_card is not None else "")
    )
    return {
        **dict(raw_effect),
        "player": item.controller,
        "_source_object_id": src_oid,
        "_source_logical_object_id": src_lid,
        "_source_ref": src_ref,
        "_can_pay_eight": _actor_can_pay_generic(host, item.controller, 8),
        "_current_x": count_controlled_time_counters(host, item.controller),
    }


@dataclass(frozen=True, slots=True)
class KateStewartPayAndPumpIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    source_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Kate Stewart pay-and-pump intent requires nonempty identities")


def execute_kate_stewart_pay_and_pump_intent(
    sink: Any,
    intent: KateStewartPayAndPumpIntent,
) -> dict[str, Any]:
    """Pay {8}, count time counters on permanents you control, and pump attacking creatures +X/+X EoT."""
    from ..combat_relationship_state import current_attacker
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import (
        ResolutionContinuousComponent,
        ResolutionEffectSource,
        create_resolution_continuous_effect_components,
    )

    _require_current_resolving_stack_item(sink, intent.stack_ref, intent.actor, KATE_STEWART_NAME)
    if not _actor_can_pay_generic(sink, intent.actor, 8):
        raise SemanticNodeError(f"{intent.actor} cannot pay {{8}} for {KATE_STEWART_NAME}")

    # 1. Pay {8} generic mana atomically.
    requirements = FrozenMap(sink._mana_vector({"GENERIC": 8}))
    sink.pay_mana_cost_intent(
        PayManaCostIntent(
            actor=intent.actor,
            player=intent.actor,
            requirements=requirements,
            reason=intent.reason,
            event_code="mana.pay",
            message=f"{intent.actor} paid {{8}} for {KATE_STEWART_NAME}.",
            details=FrozenMap({
                "source": intent.source_ref or KATE_STEWART_NAME,
                "cost": "{8}",
                "reason": intent.reason,
            }),
            changed_object_ref=intent.source_ref or None,
        )
    )

    # 2. Count X at resolution time among non-phased-out permanents controller controls.
    x_value = count_controlled_time_counters(sink, intent.actor)

    # 3. Collect all currently attacking creatures (locked in per CR 611.2c).
    attackers = []
    for card in sorted(sink.state.cards.values(), key=lambda c: (c.zone_timestamp, c.object_id)):
        if card.zone != "battlefield" or card.phased_out:
            continue
        if not current_attacker(sink.state.combat, card):
            continue
        card_types, _subtypes, _supertypes = sink._effective_type_parts(card)
        if "creature" in card_types:
            attackers.append(card)

    attacker_refs = [card.ref for card in attackers]
    if x_value > 0 and attackers:
        if intent.source_object_id and intent.source_logical_object_id:
            source = ResolutionEffectSource(
                stack_ref=intent.stack_ref,
                object_id=intent.source_object_id,
                logical_object_id=intent.source_logical_object_id,
                card_ref=intent.source_ref or None,
            )
        else:
            source = ResolutionEffectSource(stack_ref=intent.stack_ref)
        component = ResolutionContinuousComponent(
            Layer.POWER_TOUGHNESS,
            "7c",
            (ContinuousOperation("modify_power_toughness", (x_value, x_value)),),
        )
        create_resolution_continuous_effect_components(
            sink,
            source=source,
            targets=attackers,
            components=(component,),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )

    sink._log(
        intent.actor,
        "effect.modify",
        f"{KATE_STEWART_NAME}: attacking creatures got +{x_value}/+{x_value} until end of turn.",
        {
            "source": intent.source_ref or KATE_STEWART_NAME,
            "x": x_value,
            "objects": attacker_refs,
            "reason": intent.reason,
        },
        importance=2,
        changed_objects=[card.object_id for card in attackers],
    )
    return {"paid": True, "x": x_value, "attackers": attacker_refs}


# ---------------------------------------------------------------------------
# Registration tuples, binder, and intent dispatcher
# ---------------------------------------------------------------------------

P2_B2_35_HANDLERS: tuple[Any, ...] = (
    ThrillKillSquadEtbHandler(),
)

P2_B2_35_INTENT_TYPES = (
    ThrillKillPaySquadCostIntent,
    ThrillKillSquadEtbIntent,
    KateStewartPayAndPumpIntent,
)


def execute_p2_b2_35_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, ThrillKillPaySquadCostIntent):
        return intent.actor, execute_thrill_kill_pay_squad_cost_intent(sink, intent)
    if isinstance(intent, ThrillKillSquadEtbIntent):
        return intent.actor, execute_thrill_kill_squad_etb_intent(sink, intent)
    if isinstance(intent, KateStewartPayAndPumpIntent):
        return intent.actor, execute_kate_stewart_pay_and_pump_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_35 intent {type(intent).__name__}")


def bind_p2_b2_35_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == THRILL_KILL_SQUAD_OP:
        return bind_thrill_kill_squad_etb(host, item, raw_effect)
    if op == THRILL_KILL_DISCARD_OP:
        return bind_thrill_kill_squad_discard(host, item, raw_effect)
    if op == KATE_STEWART_ATTACK_OP:
        return bind_kate_stewart_attack_pump(host, item, raw_effect)
    return None


__all__ = [
    "KATE_STEWART_ATTACK_HANDLER_ID",
    "KATE_STEWART_ATTACK_OP",
    "KATE_STEWART_CAPABILITY",
    "KATE_STEWART_NAME",
    "KATE_STEWART_ORACLE_ID",
    "KATE_STEWART_RUNTIME_DEPS",
    "KATE_STEWART_TEMPLATE_ID",
    "KateStewartPayAndPumpIntent",
    "P2_B2_35_CAPABILITIES",
    "P2_B2_35_HANDLERS",
    "P2_B2_35_INTENT_TYPES",
    "P2_B2_35_OPS",
    "P2_B2_35_ORACLE_IDS",
    "THRILL_KILL_CAPABILITY",
    "THRILL_KILL_DISCARD_HANDLER_ID",
    "THRILL_KILL_DISCARD_OP",
    "THRILL_KILL_INSTANCE_ID",
    "THRILL_KILL_LKI_SNAPSHOT_CONTEXT",
    "THRILL_KILL_NAME",
    "THRILL_KILL_ORACLE_ID",
    "THRILL_KILL_RUNTIME_DEPS",
    "THRILL_KILL_SQUAD_ANNOTATION",
    "THRILL_KILL_SQUAD_COUNT_CONTEXT",
    "THRILL_KILL_SQUAD_HANDLER_ID",
    "THRILL_KILL_SQUAD_OP",
    "THRILL_KILL_TEMPLATE_ID",
    "ThrillKillPaySquadCostIntent",
    "ThrillKillSquadEtbHandler",
    "ThrillKillSquadEtbIntent",
    "bind_kate_stewart_attack_pump",
    "bind_p2_b2_35_effect",
    "bind_thrill_kill_squad_discard",
    "bind_thrill_kill_squad_etb",
    "count_controlled_time_counters",
    "eligible_squad_discard_refs",
    "execute_kate_stewart_pay_and_pump_intent",
    "execute_p2_b2_35_intent",
    "execute_thrill_kill_pay_squad_cost_intent",
    "execute_thrill_kill_squad_etb_intent",
    "max_squad_payments",
    "pay_thrill_kill_squad_cost",
    "queue_thrill_kill_squad_etb_trigger",
]
