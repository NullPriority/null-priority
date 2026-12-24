"""Consolidated P2 Stage B runtime module: combat_triggers_05_runtime.

Bundles: p2_b2_35_runtime, p2_b5_50_runtime
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Mapping, Sequence
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan, PayManaCostIntent, ZoneMoveIntent
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_2de45d10 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_record_for_371592cf as _card_record_for
from .semantic_runtime_helpers_02 import shared_card_type_line_4b00b89e as _card_type_line
from .semantic_runtime_helpers_03 import shared_card_types_2a1d806a as _card_types


# === p2_b2_35_runtime ===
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
    from ..entity_models import StackItem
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


# === p2_b5_50_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MOKU_ORACLE_ID = "d6e1b1ff-e4e5-4814-9a20-2d527014463f"
MOKU_NAME = "Moku, Meandering Drummer"
MOKU_TEMPLATE_ID = "p2-b5-50-moku-meandering-drummer-v1"
MOKU_OP = "p2_b5_50_moku_meandering_drummer"
MOKU_HANDLER_ID = "choice.p2_b5_50.moku_meandering_drummer.v1"
MOKU_CAPABILITY = "trigger.moku_meandering_drummer.cast_noncreature_pay_pump_haste"
MOKU_EVENT = "p2.b5_50.moku_meandering_drummer.resolved"
MOKU_PUMP_ANNOTATION = "p2_b5_50_moku_pump"
MOKU_HASTE_ANNOTATION = "p2_b5_50_moku_haste"
MOKU_OPTION_PAY = "pay_1"
MOKU_OPTION_DECLINE = "decline"

RECKLESS_BLAZE_ORACLE_ID = "75137acb-dc8e-439b-8d84-c5cf682ff6bc"
RECKLESS_BLAZE_NAME = "Reckless Blaze"
RECKLESS_BLAZE_TEMPLATE_ID = "p2-b5-50-reckless-blaze-v1"
RECKLESS_BLAZE_OP = "p2_b5_50_reckless_blaze"
RECKLESS_BLAZE_HANDLER_ID = "choice.p2_b5_50.reckless_blaze.v1"
RECKLESS_BLAZE_CAPABILITY = "spell.reckless_blaze.damage_each_creature_delayed_dies_add_red"
RECKLESS_BLAZE_EVENT = "p2.b5_50.reckless_blaze.resolved"
RECKLESS_BLAZE_DEATH_MANA_EVENT = "p2.b5_50.reckless_blaze.death_mana_added"
RECKLESS_BLAZE_STATS_KEY = "p2_b5_50_reckless_blaze_riders"
RECKLESS_BLAZE_DAMAGE = 5

P2_B5_50_ORACLE_IDS: dict[str, str] = {
    MOKU_NAME: MOKU_ORACLE_ID,
    RECKLESS_BLAZE_NAME: RECKLESS_BLAZE_ORACLE_ID,
}

P2_B5_50_OPS: frozenset[str] = frozenset(
    {
        MOKU_OP,
        RECKLESS_BLAZE_OP,
    }
)

_MANA_SPEND_ORDER: tuple[str, ...] = ("C", "W", "U", "B", "R", "G")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------















def _is_creature(host_or_query: Any, card: Any) -> bool:
    return card is not None and "creature" in _card_types(host_or_query, card)


def _battlefield_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    players = getattr(state, "players", None) or {}
    seen: set[str] = set()
    result: list[Any] = []
    for seat in getattr(state, "turn_order", None) or tuple(players.keys()):
        player = players.get(seat)
        if player is None:
            continue
        bf = (getattr(player, "zones", None) or {}).get("battlefield", ())
        for oid in bf:
            if oid in seen:
                continue
            card = cards.get(oid)
            if card is not None and getattr(card, "zone", None) == "battlefield":
                seen.add(oid)
                result.append(card)
    for oid, card in cards.items():
        if oid not in seen and getattr(card, "zone", None) == "battlefield":
            seen.add(oid)
            result.append(card)
    return result


def _battlefield_creatures(host_or_query: Any, *, controller: str | None = None) -> list[Any]:
    creatures = [
        card
        for card in _battlefield_cards(host_or_query)
        if _is_creature(host_or_query, card)
    ]
    if controller is not None:
        creatures = [
            card
            for card in creatures
            if str(getattr(card, "controller", "") or "") == controller
        ]
    return creatures


def _available_generic_mana(host_or_query: Any, controller: str) -> int:
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(controller)
    if player is None:
        return 0
    pool = getattr(player, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return 0
    total = 0
    for val in pool.values():
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            total += val
    return total


def can_pay_moku_generic_1(host_or_query: Any, controller: str) -> bool:
    """Return True if ``controller`` has at least 1 mana in pool to pay ``{1}``."""
    return _available_generic_mana(host_or_query, controller) >= 1


def _spend_generic_1(host_or_query: Any, controller: str) -> str | None:
    """Spend 1 mana from ``controller``'s mana pool, preferring colorless."""
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(controller)
    if player is None:
        return None
    pool = getattr(player, "mana_pool", None)
    if not isinstance(pool, dict):
        return None
    for sym in _MANA_SPEND_ORDER:
        val = pool.get(sym, 0)
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            pool[sym] = val - 1
            return sym
    for sym, val in pool.items():
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            pool[sym] = val - 1
            return str(sym)
    return None


def _log_event(sink: Any, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..entity_models import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(state),
                active_player=str(getattr(state, "active_player", actor) or actor),
                phase=str(getattr(state, "phase", "main1") or "main1"),
                step=str(getattr(state, "step", "main") or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


# ---------------------------------------------------------------------------
# Trigger & stat query helpers
# ---------------------------------------------------------------------------

def is_moku_noncreature_cast_trigger(
    host_or_query: Any,
    controller: str,
    caster: str,
    spell_card_or_ref: Any,
) -> bool:
    """Return True when ``caster`` is ``controller`` and the cast spell is noncreature."""
    if not controller or caster != controller:
        return False
    card = (
        _card_by_object_id_or_ref(host_or_query, spell_card_or_ref)
        if isinstance(spell_card_or_ref, str)
        else spell_card_or_ref
    )
    if card is None:
        return False
    types = _card_types(host_or_query, card)
    if not types:
        return False
    return "creature" not in types


def moku_eot_power_toughness_delta(
    host_or_query: Any,
    card_or_ref: Any,
) -> tuple[int, int]:
    """Return cumulative end-of-turn ``(power_delta, toughness_delta)`` from Moku."""
    card = (
        _card_by_object_id_or_ref(host_or_query, card_or_ref)
        if isinstance(card_or_ref, str)
        else card_or_ref
    )
    if card is None:
        return 0, 0
    ref = str(getattr(card, "ref", "") or "")
    cur_turn = _current_turn_sequence(host_or_query)
    state = _resolve_state(host_or_query)
    dp = 0
    dt = 0
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("tag") != MOKU_PUMP_ANNOTATION:
                continue
            if entry.get("target_ref") != ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            dp += int(entry.get("power_delta", 0) or 0)
            dt += int(entry.get("toughness_delta", 0) or 0)
    return dp, dt


def has_moku_granted_haste(
    host_or_query: Any,
    card_or_ref: Any,
) -> bool:
    """Return True if ``card_or_ref`` currently has haste granted by Moku this turn."""
    card = (
        _card_by_object_id_or_ref(host_or_query, card_or_ref)
        if isinstance(card_or_ref, str)
        else card_or_ref
    )
    if card is None:
        return False
    ref = str(getattr(card, "ref", "") or "")
    cur_turn = _current_turn_sequence(host_or_query)
    state = _resolve_state(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("tag") != MOKU_HASTE_ANNOTATION:
                continue
            if entry.get("target_ref") != ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            granted = entry.get("granted_keywords")
            if isinstance(granted, (list, tuple, set, frozenset)) and "haste" in {
                str(k).lower() for k in granted
            }:
                return True
    return False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class MokuMeanderingDrummerIntent:
    controller: str
    source_ref: str
    paid: bool


@dataclass(frozen=True)
class RecklessBlazeIntent:
    controller: str
    source_ref: str


P2_B5_50_INTENT_TYPES: tuple[type, ...] = (
    MokuMeanderingDrummerIntent,
    RecklessBlazeIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_moku_meandering_drummer(
    sink: Any,
    intent: MokuMeanderingDrummerIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    if not intent.paid:
        details: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "paid": False,
            "mana_spent": None,
            "pumped_moku": False,
            "haste_creature_refs": [],
        }
        _log_event(
            sink,
            actor,
            MOKU_EVENT,
            f"{MOKU_NAME}: declined optional {{1}} payment",
            details,
        )
        return actor, details

    spent = _spend_generic_1(sink, actor)
    if spent is None:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "paid": False,
            "mana_spent": None,
            "reason": "insufficient_mana",
            "pumped_moku": False,
            "haste_creature_refs": [],
        }
        _log_event(
            sink,
            actor,
            MOKU_EVENT,
            f"{MOKU_NAME}: could not pay {{1}} (insufficient mana)",
            details,
        )
        return actor, details

    cur_turn = _current_turn_sequence(sink)
    if not isinstance(getattr(state, "annotations", None), list):
        state.annotations = []

    pumped_moku = False
    moku_ref = ""
    moku = _card_by_object_id_or_ref(sink, intent.source_ref)
    if moku is not None and getattr(moku, "zone", None) == "battlefield":
        moku_ref = str(getattr(moku, "ref", "") or "")
        state.annotations.append(
            {
                "tag": MOKU_PUMP_ANNOTATION,
                "source_ref": intent.source_ref,
                "target_ref": moku_ref,
                "power_delta": 2,
                "toughness_delta": 1,
                "expires": "end_of_turn",
                "turn_sequence": cur_turn,
            }
        )
        if isinstance(getattr(moku, "annotations", None), dict):
            prev = moku.annotations.get(MOKU_PUMP_ANNOTATION)
            if isinstance(prev, Mapping):
                moku.annotations[MOKU_PUMP_ANNOTATION] = {
                    "power_delta": int(prev.get("power_delta", 0) or 0) + 2,
                    "toughness_delta": int(prev.get("toughness_delta", 0) or 0) + 1,
                    "turn_sequence": cur_turn,
                    "expires": "end_of_turn",
                }
            else:
                moku.annotations[MOKU_PUMP_ANNOTATION] = {
                    "power_delta": 2,
                    "toughness_delta": 1,
                    "turn_sequence": cur_turn,
                    "expires": "end_of_turn",
                }
        pumped_moku = True

    haste_refs: list[str] = []
    for creature in _battlefield_creatures(sink, controller=actor):
        cref = str(getattr(creature, "ref", "") or "")
        state.annotations.append(
            {
                "tag": MOKU_HASTE_ANNOTATION,
                "source_ref": intent.source_ref,
                "target_ref": cref,
                "granted_keywords": ["haste"],
                "expires": "end_of_turn",
                "turn_sequence": cur_turn,
            }
        )
        if isinstance(getattr(creature, "annotations", None), dict):
            creature.annotations[MOKU_HASTE_ANNOTATION] = {
                "granted_keywords": ["haste"],
                "turn_sequence": cur_turn,
                "expires": "end_of_turn",
            }
        haste_refs.append(cref)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "paid": True,
        "mana_spent": spent,
        "pumped_moku": pumped_moku,
        "moku_ref": moku_ref,
        "haste_creature_refs": haste_refs,
    }
    _log_event(
        sink,
        actor,
        MOKU_EVENT,
        f"{MOKU_NAME}: paid {spent}; pumped={pumped_moku}, granted haste to {len(haste_refs)} creature(s)",
        details,
    )
    return actor, details


def _execute_reckless_blaze(
    sink: Any,
    intent: RecklessBlazeIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    cur_turn = _current_turn_sequence(sink)

    damaged_refs: list[str] = []
    own_damaged_refs: list[str] = []
    own_damaged_object_ids: list[str] = []

    for creature in _battlefield_creatures(sink):
        prev_damage = int(getattr(creature, "marked_damage", 0) or 0)
        creature.marked_damage = prev_damage + RECKLESS_BLAZE_DAMAGE
        cref = str(getattr(creature, "ref", "") or "")
        oid = str(getattr(creature, "object_id", "") or "")
        damaged_refs.append(cref)
        if str(getattr(creature, "controller", "") or "") == actor:
            own_damaged_refs.append(cref)
            if oid:
                own_damaged_object_ids.append(oid)

    players = getattr(state, "players", None) or {}
    ctrl_player = players.get(actor)
    if ctrl_player is not None and own_damaged_object_ids:
        stats = getattr(ctrl_player, "stats", None)
        if isinstance(stats, dict):
            riders = stats.setdefault(RECKLESS_BLAZE_STATS_KEY, [])
            if isinstance(riders, list):
                riders.append(
                    {
                        "source_ref": intent.source_ref,
                        "controller": actor,
                        "turn_sequence": cur_turn,
                        "tracked_object_ids": list(own_damaged_object_ids),
                        "tracked_creature_refs": list(own_damaged_refs),
                        "mana_per_death": {"R": 1},
                        "triggered_object_ids": [],
                        "expires": "end_of_turn",
                    }
                )

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "damage": RECKLESS_BLAZE_DAMAGE,
        "damaged_refs": damaged_refs,
        "own_damaged_refs": own_damaged_refs,
        "own_damaged_object_ids": own_damaged_object_ids,
        "turn_sequence": cur_turn,
    }
    _log_event(
        sink,
        actor,
        RECKLESS_BLAZE_EVENT,
        f"{RECKLESS_BLAZE_NAME}: dealt {RECKLESS_BLAZE_DAMAGE} damage to {len(damaged_refs)} creature(s); tracking {len(own_damaged_object_ids)} own creature(s)",
        details,
    )
    return actor, details


def trigger_reckless_blaze_death_mana(
    sink: Any,
    dead_card_or_ref: Any,
    *,
    controller: str | None = None,
) -> int:
    """Resolve Reckless Blaze's delayed trigger when a tracked creature dies this turn.

    Returns the total number of ``{R}`` added across active matching riders.
    """
    state = _resolve_state(sink)
    cur_turn = _current_turn_sequence(sink)
    card = (
        _card_by_object_id_or_ref(sink, dead_card_or_ref)
        if isinstance(dead_card_or_ref, str)
        else dead_card_or_ref
    )
    dead_oid = (
        str(getattr(card, "object_id", "") or "")
        if card is not None
        else (dead_card_or_ref if isinstance(dead_card_or_ref, str) else "")
    )
    dead_ref = (
        str(getattr(card, "ref", "") or "")
        if card is not None
        else ""
    )

    players = getattr(state, "players", None) or {}
    seats = (controller,) if controller is not None else tuple(players.keys())
    added_total = 0

    for seat in seats:
        player = players.get(seat)
        if player is None:
            continue
        stats = getattr(player, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(RECKLESS_BLAZE_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict):
                continue
            if rider.get("expires") == "end_of_turn" and rider.get("turn_sequence") != cur_turn:
                continue
            tracked_oids = rider.get("tracked_object_ids") or []
            tracked_refs = rider.get("tracked_creature_refs") or []
            triggered = rider.setdefault("triggered_object_ids", [])

            matched_key = ""
            if dead_oid and dead_oid in tracked_oids:
                matched_key = dead_oid
            elif dead_ref and dead_ref in tracked_refs:
                matched_key = dead_ref
            if not matched_key or matched_key in triggered:
                continue

            triggered.append(matched_key)
            mana_gain = int((rider.get("mana_per_death") or {}).get("R", 1) or 0)
            if mana_gain > 0:
                pool = getattr(player, "mana_pool", None)
                if isinstance(pool, dict):
                    pool["R"] = int(pool.get("R", 0) or 0) + mana_gain
                added_total += mana_gain
                _log_event(
                    sink,
                    seat,
                    RECKLESS_BLAZE_DEATH_MANA_EVENT,
                    f"{RECKLESS_BLAZE_NAME}: tracked creature {dead_ref or dead_oid} died; added {{{mana_gain}R}}",
                    {
                        "source_ref": str(rider.get("source_ref", "")),
                        "controller": seat,
                        "dead_object_id": dead_oid,
                        "dead_ref": dead_ref,
                        "mana_added": {"R": mana_gain},
                        "turn_sequence": cur_turn,
                    },
                )
    return added_total


def execute_p2_b5_50_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, MokuMeanderingDrummerIntent):
        return _execute_moku_meandering_drummer(sink, intent)
    if isinstance(intent, RecklessBlazeIntent):
        return _execute_reckless_blaze(sink, intent)
    raise TypeError(f"Unsupported p2_b5_50 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_50_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B5_50_OPS:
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
    return bound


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
