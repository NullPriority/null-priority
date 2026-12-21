"""Consolidated P2 Stage B runtime module: combat_triggers_04_runtime.

Bundles: p2_b2_31_runtime, p2_b3_47_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..creature_subtypes import canonical_creature_subtype
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..characteristic_evaluation import type_parts
from ..rules.p2_common import mana_value_from_cost
from .context import SemanticNodeError


# === p2_b2_31_runtime ===
# ---------------------------------------------------------------------------
# Constants & metadata
# ---------------------------------------------------------------------------

ETCHINGS_NAME = "Etchings of the Chosen"
ETCHINGS_ORACLE_ID = "0114f97f-b196-4af1-90aa-eba164cb8f22"
ETCHINGS_TEMPLATE_ID = "p2-b2-31-etchings-of-the-chosen-indestructible-v1"
ETCHINGS_CAPABILITY = "activation.etchings.sacrifice_chosen_type_grant_indestructible"
ETCHINGS_OP = "p2_b2_31_etchings_sacrifice_indestructible"
ETCHINGS_CHOICE_HANDLER_ID = "choice.p2-b2-31.etchings-sacrifice.v1"
ETCHINGS_RUNTIME_DEPS: tuple[str, ...] = (
    "zone.entry.public_designation",
    "continuous.characteristics.chosen_designation",
    "continuous.power_toughness.fixed_anthem",
)

ROSE_TYLER_NAME = "Rose Tyler"
ROSE_TYLER_ORACLE_ID = "2f56de72-80d7-48c6-9b57-84fbd252c699"
ROSE_TYLER_TEMPLATE_ID = "p2-b2-31-rose-tyler-bad-wolf-v1"
ROSE_TYLER_CAPABILITY = "trigger.attack.rose_tyler_bad_wolf_time_counters"
ROSE_TYLER_OP = "p2_b2_31_rose_tyler_bad_wolf"
ROSE_TYLER_HANDLER_ID = "p2.b2_31.rose-tyler-bad-wolf.v1"
ROSE_TYLER_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
    "counter.placement.quantity_replacement",
)

P2_B2_31_CAPABILITIES: tuple[str, ...] = (
    ETCHINGS_CAPABILITY,
    ROSE_TYLER_CAPABILITY,
)

P2_B2_31_OPS: frozenset[str] = frozenset({
    ETCHINGS_OP,
    ROSE_TYLER_OP,
})


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _require_resolving_item(sink: Any, stack_ref: str, actor: str, label: str) -> Any:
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


def _effective_type_parts_safe(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    if hasattr(host, "_effective_type_parts"):
        card_types, subtypes, supertypes = host._effective_type_parts(card)
        return (
            {str(t).casefold() for t in card_types},
            {str(s).casefold() for s in subtypes},
            {str(s).casefold() for s in supertypes},
        )
    from ..characteristic_evaluation import type_parts

    type_line = ""
    if hasattr(host, "_effective_card_data"):
        type_line = str(host._effective_card_data(card).get("type_line") or "")
    else:
        type_line = str(getattr(card, "type_line", "") or "")
    card_types, subtypes, supertypes = type_parts(type_line)
    return (
        {str(t).casefold() for t in card_types},
        {str(s).casefold() for s in subtypes},
        {str(s).casefold() for s in supertypes},
    )


def etchings_chosen_creature_type(source_card: Any) -> str | None:
    """Return canonical lowercase chosen creature type on ``source_card``, or ``None``."""
    if source_card is None:
        return None
    raw = source_card.annotations.get("chosen_creature_type")
    if not isinstance(raw, str) or not raw.strip():
        return None
    return canonical_creature_subtype(raw)


def etchings_eligible_sacrifice_cards(
    host: Any,
    actor: str,
    chosen_subtype: str | None,
) -> tuple[Any, ...]:
    """Return battlefield creatures controlled by ``actor`` of ``chosen_subtype``."""
    canonical = canonical_creature_subtype(chosen_subtype) if chosen_subtype else None
    if canonical is None:
        return ()
    target_subtype = canonical.casefold()
    eligible: list[Any] = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out:
            continue
        if card.controller != actor:
            continue
        card_types, subtypes, _supertypes = _effective_type_parts_safe(host, card)
        if "creature" in card_types and target_subtype in subtypes:
            eligible.append(card)
    eligible.sort(key=lambda c: c.ref)
    return tuple(eligible)


def rose_tyler_bad_wolf_breakdown(
    host: Any,
    controller: str,
    source_card: Any,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return ``(suspended_card_refs, other_time_counter_permanent_refs)`` for Bad Wolf.

    - Suspended cards: owned by ``controller`` in exile, satisfying CR 702.62b via
      ``is_suspended_card(host, card)`` (face-up, exiled, printed Suspend or
      ``grants_suspend``, and ``time`` counters >= 1).
    - Other permanents: controlled by ``controller`` on the battlefield, not phased
      out, ``object_id != source_card.object_id``, and ``time`` counters >= 1.
    """
    from ..rules.suspend_external import is_suspended_card

    seen_suspended_ids: set[str] = set()
    suspended_refs: list[str] = []
    for seat in host.state.turn_order:
        player = host.state.players.get(seat)
        if player is None:
            continue
        for card_id in player.zones.get("exile", ()):
            if card_id in seen_suspended_ids:
                continue
            card = host.state.cards.get(card_id)
            if card is None or card.owner != controller:
                continue
            if is_suspended_card(host, card):
                seen_suspended_ids.add(card_id)
                suspended_refs.append(card.ref)

    seen_perm_ids: set[str] = set()
    other_perm_refs: list[str] = []
    source_object_id = source_card.object_id if source_card is not None else None
    for card in host.state.cards.values():
        if card.object_id in seen_perm_ids:
            continue
        if card.zone != "battlefield" or card.phased_out:
            continue
        if card.controller != controller:
            continue
        if source_object_id is not None and card.object_id == source_object_id:
            continue
        time_count = card.counters.get("time", 0)
        if type(time_count) is int and time_count > 0:
            seen_perm_ids.add(card.object_id)
            other_perm_refs.append(card.ref)

    suspended_refs.sort()
    other_perm_refs.sort()
    return tuple(suspended_refs), tuple(other_perm_refs)


def rose_tyler_bad_wolf_count(host: Any, controller: str, source_card: Any) -> int:
    """Return total Bad Wolf time counter count for ``Rose Tyler`` at resolution."""
    suspended_refs, other_perm_refs = rose_tyler_bad_wolf_breakdown(host, controller, source_card)
    return len(suspended_refs) + len(other_perm_refs)


# ---------------------------------------------------------------------------
# Card 1: Etchings of the Chosen — sacrifice chosen type, grant indestructible
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EtchingsSacrificeAndGrantIntent:
    actor: str
    stack_ref: str
    source_ref: str
    source_object_id: str
    source_logical_object_id: str
    chosen_creature_type: str
    sacrifice_ref: str
    sacrifice_logical_object_id: str
    target_ref: str
    target_logical_object_id: str
    keyword: str = "Indestructible"
    reason: str = ""


def _bind_etchings_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    bound = dict(raw_effect)
    bound["actor"] = item.controller
    src_obj_id = str(getattr(item, "source_object_id", "") or "")
    bound["_source_object_id"] = src_obj_id
    ctx = getattr(item, "context", None)
    src_ref = str(ctx.get("source_ref") or "") if isinstance(ctx, Mapping) else ""
    chosen_type: str | None = None
    if src_obj_id:
        src_card = host.state.cards.get(src_obj_id)
        if src_card is not None:
            if not src_ref:
                src_ref = src_card.ref
            bound["_source_logical_object_id"] = src_card.logical_object_id
            chosen_type = etchings_chosen_creature_type(src_card)
    bound["_source_ref"] = src_ref or ETCHINGS_NAME
    if chosen_type is None and isinstance(getattr(item, "context", None), Mapping):
        raw_ctx_type = item.context.get("chosen_creature_type")
        if isinstance(raw_ctx_type, str) and raw_ctx_type.strip():
            chosen_type = canonical_creature_subtype(raw_ctx_type)
    if chosen_type is not None:
        bound["_chosen_creature_type"] = chosen_type

    targets = getattr(item, "targets", ()) or ()
    if targets:
        t0 = targets[0]
        target_ref = str(t0 if isinstance(t0, str) else getattr(t0, "ref", t0))
        bound["_target_ref"] = target_ref
        target_card = next((c for c in host.state.cards.values() if c.ref == target_ref), None)
        if target_card is not None:
            bound["_target_logical_object_id"] = target_card.logical_object_id
    return bound


def execute_etchings_sacrifice_and_grant_intent(
    sink: Any,
    intent: EtchingsSacrificeAndGrantIntent,
) -> dict[str, Any]:
    from ..zone_transitions import ZoneTransitionKind, ZoneTransitionOwner

    _require_resolving_item(sink, intent.stack_ref, intent.actor, ETCHINGS_NAME)

    if not intent.sacrifice_ref or not intent.chosen_creature_type:
        sink._log(
            intent.actor,
            "ability.fizzle",
            f"{ETCHINGS_NAME}: no eligible creature of the chosen type to sacrifice.",
            {
                "player": intent.actor,
                "source": intent.source_ref,
                "stack": intent.stack_ref,
                "chosen_creature_type": intent.chosen_creature_type,
            },
            importance=2,
        )
        return {
            "sacrificed": False,
            "fizzled": True,
            "indestructible_granted": False,
        }

    sac_card = next(
        (c for c in sink.state.cards.values() if c.ref == intent.sacrifice_ref),
        None,
    )
    canonical = canonical_creature_subtype(intent.chosen_creature_type)
    if canonical is None or sac_card is None or sac_card.zone != "battlefield" or sac_card.phased_out:
        sink._log(
            intent.actor,
            "ability.fizzle",
            f"{ETCHINGS_NAME}: chosen sacrifice is no longer on the battlefield.",
            {
                "player": intent.actor,
                "source": intent.source_ref,
                "sacrifice": intent.sacrifice_ref,
                "stack": intent.stack_ref,
            },
            importance=2,
        )
        return {"sacrificed": False, "fizzled": True, "indestructible_granted": False}

    sac_types, sac_subtypes, _sac_sup = _effective_type_parts_safe(sink, sac_card)
    if (
        sac_card.controller != intent.actor
        or (intent.sacrifice_logical_object_id and sac_card.logical_object_id != intent.sacrifice_logical_object_id)
        or "creature" not in sac_types
        or canonical.casefold() not in sac_subtypes
    ):
        sink._log(
            intent.actor,
            "ability.fizzle",
            f"{ETCHINGS_NAME}: chosen sacrifice is no longer a controlled creature of type {canonical}.",
            {
                "player": intent.actor,
                "source": intent.source_ref,
                "sacrifice": intent.sacrifice_ref,
                "chosen_creature_type": canonical,
                "stack": intent.stack_ref,
            },
            importance=2,
        )
        return {"sacrificed": False, "fizzled": True, "indestructible_granted": False}

    # Execute the sacrifice via the canonical zone-transition owner.
    owner = ZoneTransitionOwner(sink)
    owner.move_card(
        sac_card.object_id,
        "graveyard",
        reason=intent.reason or f"{ETCHINGS_NAME}: sacrifice a {canonical}",
        semantic_events=True,
        transition_kind=ZoneTransitionKind.SACRIFICE,
    )

    # CR 608.2b: revalidate target creature you control (ANY creature you control,
    # not restricted to the chosen type per WotC ruling 2019-06-14).
    # If the player sacrificed the targeted creature itself, it is no longer on the
    # battlefield here and the keyword grant fizzles cleanly.
    target = next(
        (c for c in sink.state.cards.values() if c.ref == intent.target_ref),
        None,
    )
    target_legal = (
        target is not None
        and target.zone == "battlefield"
        and not target.phased_out
        and target.controller == intent.actor
        and (not intent.target_logical_object_id or target.logical_object_id == intent.target_logical_object_id)
        and "creature" in _effective_type_parts_safe(sink, target)[0]
    )
    if not target_legal:
        sink._log(
            intent.actor,
            "ability.fizzle",
            f"{ETCHINGS_NAME}'s ability does not resolve; target creature is no longer legal.",
            {
                "player": intent.actor,
                "source": intent.source_ref,
                "target": intent.target_ref,
                "sacrificed": intent.sacrifice_ref,
                "stack": intent.stack_ref,
            },
            importance=2,
        )
        return {
            "sacrificed": True,
            "sacrificed_ref": intent.sacrifice_ref,
            "fizzled": True,
            "indestructible_granted": False,
        }

    keyword = intent.keyword or "Indestructible"
    existing_lower = {str(kw).casefold() for kw in target.temporary_keywords}
    granted = False
    if keyword.casefold() not in existing_lower:
        target.temporary_keywords.append(keyword)
        granted = True

    sink._log(
        intent.actor,
        "permanent.keyword.grant",
        f"{target.ref} gains {keyword} until end of turn.",
        {
            "object": target.ref,
            "player": intent.actor,
            "keyword": keyword,
            "sacrificed": intent.sacrifice_ref,
            "chosen_creature_type": canonical,
            "reason": intent.reason or ETCHINGS_NAME,
        },
        importance=2,
        changed_objects=[target.object_id],
    )
    return {
        "sacrificed": True,
        "sacrificed_ref": intent.sacrifice_ref,
        "fizzled": False,
        "target_ref": target.ref,
        "keyword": keyword,
        "indestructible_granted": granted,
    }


# ---------------------------------------------------------------------------
# Card 2: Rose Tyler — Bad Wolf attack trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RoseTylerBadWolfIntent:
    actor: str
    stack_ref: str
    source_ref: str
    source_object_id: str
    source_logical_object_id: str
    reason: str = ""


@dataclass(frozen=True, slots=True)
class RoseTylerBadWolfHandler:
    operation: str = ROSE_TYLER_OP
    handler_id: str = ROSE_TYLER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack.rose_tyler_bad_wolf"
    rule_references: tuple[str, ...] = ("122.1", "508.1m", "603.2", "608.2h", "702.62b")
    capability_dependencies: tuple[str, ...] = ROSE_TYLER_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Rose Tyler Bad Wolf trigger requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        source_ref = context.source.card_ref or ROSE_TYLER_NAME
        intent = RoseTylerBadWolfIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_ref=source_ref,
            source_object_id=str(context.source.object_id or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def _bind_rose_tyler_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    bound = dict(raw_effect)
    src_obj_id = str(getattr(item, "source_object_id", "") or "")
    if src_obj_id:
        src_card = host.state.cards.get(src_obj_id)
        if src_card is not None:
            bound["_source_logical_object_id"] = src_card.logical_object_id
    return bound


def execute_rose_tyler_bad_wolf_intent(
    sink: Any,
    intent: RoseTylerBadWolfIntent,
) -> dict[str, Any]:
    from ..counter_placement import CounterPlacementRequest, place_counters

    _require_resolving_item(sink, intent.stack_ref, intent.actor, ROSE_TYLER_NAME)

    src_card = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
    if (
        src_card is None
        or src_card.zone != "battlefield"
        or src_card.phased_out
        or (
            intent.source_logical_object_id
            and src_card.logical_object_id != intent.source_logical_object_id
        )
    ):
        sink._log(
            intent.actor,
            "trigger.noop",
            f"{ROSE_TYLER_NAME}'s Bad Wolf trigger resolved after it left the battlefield.",
            {"player": intent.actor, "source": intent.source_ref, "stack": intent.stack_ref},
            importance=1,
        )
        return {
            "source_on_battlefield": False,
            "suspended_count": 0,
            "other_permanent_count": 0,
            "total_count": 0,
            "counters_added": 0,
        }

    # CR 608.2h: count once when the trigger resolves.
    suspended_refs, other_perm_refs = rose_tyler_bad_wolf_breakdown(sink, intent.actor, src_card)
    total = len(suspended_refs) + len(other_perm_refs)
    counters_added = 0
    if total > 0:
        results = place_counters(
            sink,
            (
                CounterPlacementRequest(
                    subject_kind="permanent",
                    subject_id=src_card.object_id,
                    counter_name="time",
                    amount=total,
                    placing_player=intent.actor,
                    source_ref=intent.source_ref,
                ),
            ),
            reason=intent.reason or f"{ROSE_TYLER_NAME} — Bad Wolf",
        )
        if results:
            counters_added = max(0, results[0].after - results[0].before)

    sink._log(
        intent.actor,
        "permanent.counter.bad_wolf",
        f"{ROSE_TYLER_NAME} gains {counters_added} time counter(s) from Bad Wolf.",
        {
            "object": src_card.ref,
            "player": intent.actor,
            "suspended_refs": list(suspended_refs),
            "other_permanent_refs": list(other_perm_refs),
            "total_count": total,
            "counters_added": counters_added,
        },
        importance=2,
        changed_objects=[src_card.object_id] if counters_added > 0 else [],
    )
    return {
        "source_on_battlefield": True,
        "suspended_refs": suspended_refs,
        "other_permanent_refs": other_perm_refs,
        "suspended_count": len(suspended_refs),
        "other_permanent_count": len(other_perm_refs),
        "total_count": total,
        "counters_added": counters_added,
    }


# ---------------------------------------------------------------------------
# Binder & Dispatcher
# ---------------------------------------------------------------------------

def bind_p2_b2_31_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == ETCHINGS_OP:
        return _bind_etchings_effect(host, item, raw_effect)
    if op == ROSE_TYLER_OP:
        return _bind_rose_tyler_effect(host, item, raw_effect)
    return None


P2_B2_31_HANDLERS = (
    RoseTylerBadWolfHandler(),
)

P2_B2_31_INTENT_TYPES = (
    EtchingsSacrificeAndGrantIntent,
    RoseTylerBadWolfIntent,
)


def execute_p2_b2_31_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, EtchingsSacrificeAndGrantIntent):
        return intent.actor, execute_etchings_sacrifice_and_grant_intent(sink, intent)
    if isinstance(intent, RoseTylerBadWolfIntent):
        return intent.actor, execute_rose_tyler_bad_wolf_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_31 intent {type(intent).__name__}")


# === p2_b3_47_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

JAILBREAK_ORACLE_ID = "169cf74a-07bf-4841-83f3-904df8a0a39b"
JAILBREAK_NAME = "Jailbreak"
JAILBREAK_CAPABILITY = "spell.jailbreak.opponent_reanimate_reflexive_return"
JAILBREAK_TEMPLATE_ID = "p2-b3-47-jailbreak-v1"
JAILBREAK_OP = "p2_b3_47_jailbreak"
JAILBREAK_REFLEXIVE_OP = "p2_b3_47_jailbreak_reflexive"
JAILBREAK_HANDLER_ID = "choice.p2_b3_47.jailbreak.v1"
JAILBREAK_REFLEXIVE_HANDLER_ID = "choice.p2_b3_47.jailbreak_reflexive.v1"
JAILBREAK_OPPONENT_RETURNED_EVENT = "p2.b3_47.jailbreak.opponent_permanent_returned"
JAILBREAK_SELF_RETURNED_EVENT = "p2.b3_47.jailbreak.controller_permanent_returned"

KAMIZ_ORACLE_ID = "49da6a78-f3b2-4691-975c-efbb644311f3"
KAMIZ_NAME = "Kamiz, Obscura Oculus"
KAMIZ_CAPABILITY = "trigger.kamiz_obscura_oculus.attack_unblockable_connive_double_strike"
KAMIZ_TEMPLATE_ID = "p2-b3-47-kamiz-obscura-oculus-attack-v1"
KAMIZ_ATTACK_OP = "p2_b3_47_kamiz_attack"
KAMIZ_CONNIVE_DISCARD_OP = "p2_b3_47_kamiz_connive_discard"
KAMIZ_DOUBLE_STRIKE_OP = "p2_b3_47_kamiz_double_strike"
KAMIZ_ATTACK_HANDLER_ID = "choice.p2_b3_47.kamiz_attack.v1"
KAMIZ_CONNIVE_DISCARD_HANDLER_ID = "choice.p2_b3_47.kamiz_connive_discard.v1"
KAMIZ_DOUBLE_STRIKE_HANDLER_ID = "choice.p2_b3_47.kamiz_double_strike.v1"
KAMIZ_UNBLOCKABLE_EVENT = "p2.b3_47.kamiz.target_unblockable_and_drew"
KAMIZ_CONNIVE_EVENT = "p2.b3_47.kamiz.target_connived"
KAMIZ_DOUBLE_STRIKE_EVENT = "p2.b3_47.kamiz.double_strike_granted"

P2_B3_47_ORACLE_IDS: dict[str, str] = {
    JAILBREAK_NAME: JAILBREAK_ORACLE_ID,
    KAMIZ_NAME: KAMIZ_ORACLE_ID,
}

P2_B3_47_OPS: frozenset[str] = frozenset(
    {
        JAILBREAK_OP,
        JAILBREAK_REFLEXIVE_OP,
        KAMIZ_ATTACK_OP,
        KAMIZ_CONNIVE_DISCARD_OP,
        KAMIZ_DOUBLE_STRIKE_OP,
    }
)

_PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def _card_by_ref(host_or_sink: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = getattr(host_or_sink, "state", host_or_sink)
    cards = getattr(state, "cards", None)
    if not isinstance(cards, Mapping):
        return None
    return next((card for card in cards.values() if getattr(card, "ref", None) == ref), None)


def _card_type_line(host_or_sink: Any, card: Any) -> str:
    if card is None:
        return ""
    eff = getattr(host_or_sink, "_effective_card_data", None)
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
    db = getattr(host_or_sink, "db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if db is not None and oracle_id:
        for lookup_name in ("by_oracle_id", "lookup_by_oracle_id"):
            fn = getattr(db, lookup_name, None)
            if callable(fn):
                try:
                    rec = fn(oracle_id)
                    if rec is not None and getattr(rec, "type_line", None):
                        return str(rec.type_line)
                except Exception:
                    pass
    return ""


def _card_mana_value(host_or_sink: Any, card: Any) -> int:
    if card is None:
        return 0
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and "mana_value" in ann:
        val = ann.get("mana_value")
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return int(val)
    mv = getattr(card, "mana_value", None)
    if isinstance(mv, (int, float)) and not isinstance(mv, bool):
        return int(mv)
    db = getattr(host_or_sink, "db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if db is not None and oracle_id:
        for lookup_name in ("by_oracle_id", "lookup_by_oracle_id"):
            fn = getattr(db, lookup_name, None)
            if callable(fn):
                try:
                    rec = fn(oracle_id)
                    if rec is not None:
                        rec_mv = getattr(rec, "mana_value", None)
                        if isinstance(rec_mv, (int, float)) and not isinstance(rec_mv, bool):
                            return int(rec_mv)
                        rec_cost = getattr(rec, "mana_cost", None)
                        if isinstance(rec_cost, str) and rec_cost.strip():
                            return mana_value_from_cost(rec_cost)
                except Exception:
                    pass
    cost = getattr(card, "mana_cost", None)
    if isinstance(cost, str) and cost.strip():
        return mana_value_from_cost(cost)
    if isinstance(ann, Mapping):
        ann_cost = ann.get("mana_cost")
        if isinstance(ann_cost, str) and ann_cost.strip():
            return mana_value_from_cost(ann_cost)
    return 0


def _is_permanent_card(host_or_sink: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_sink, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return any(t in _PERMANENT_TYPES for t in types)


def _is_land_card(host_or_sink: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_sink, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "land" in types


def _is_creature_card(host_or_sink: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_sink, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def _row_type_line(row: Any) -> str:
    tl = getattr(row, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    ann = getattr(row, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    return ""


def _row_mana_value(row: Any) -> int:
    mv = getattr(row, "mana_value", None)
    if isinstance(mv, (int, float)) and not isinstance(mv, bool):
        return int(mv)
    ann = getattr(row, "annotations", None)
    if isinstance(ann, Mapping) and "mana_value" in ann:
        val = ann.get("mana_value")
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return int(val)
    cost = getattr(row, "mana_cost", None)
    if isinstance(cost, str) and cost.strip():
        return mana_value_from_cost(cost)
    if isinstance(ann, Mapping):
        ann_cost = ann.get("mana_cost")
        if isinstance(ann_cost, str) and ann_cost.strip():
            return mana_value_from_cost(ann_cost)
    return 0


def _is_in_zone(state: Any, card: Any, player_id: str, zone_name: str) -> bool:
    if card is None or player_id not in getattr(state, "players", {}):
        return False
    zone_ids = state.players[player_id].zones.get(zone_name)
    if zone_ids is not None and card.object_id in zone_ids:
        return True
    return False


def _is_on_battlefield(state: Any, card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) == "battlefield":
        return True
    for player in getattr(state, "players", {}).values():
        bf = player.zones.get("battlefield")
        if bf is not None and card.object_id in bf:
            return True
    return False


def _opponent_ids(state: Any, actor: str) -> tuple[str, ...]:
    players = getattr(state, "players", {})
    return tuple(pid for pid in players.keys() if pid != actor)


def _card_power(host_or_sink: Any, card: Any) -> int:
    if card is None:
        return 0
    state = getattr(host_or_sink, "state", host_or_sink)
    eff_fn = getattr(host_or_sink, "effective_power", None)
    if callable(eff_fn):
        try:
            val = eff_fn(card, _maximum_layer=None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return int(val)
        except Exception:
            pass
    eff_attr = getattr(card, "effective_power", None)
    if isinstance(eff_attr, (int, float)) and not isinstance(eff_attr, bool):
        return int(eff_attr)
    base = getattr(card, "power", None)
    if base is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            base = ann.get("power")
    try:
        base_int = int(base) if base is not None else 0
    except (TypeError, ValueError):
        base_int = 0
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        base_int += int(counters.get("+1/+1", 0)) - int(counters.get("-1/-1", 0))
    return base_int


def _is_attacking_card(state: Any, card: Any) -> bool:
    if card is None or not _is_on_battlefield(state, card):
        return False
    if bool(getattr(card, "attacking", False)) or bool(getattr(card, "is_attacking", False)):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and (bool(ann.get("attacking", False)) or bool(ann.get("is_attacking", False))):
        return True
    combat = getattr(state, "combat", None)
    if combat is not None:
        attackers = getattr(combat, "attackers", None)
        if isinstance(attackers, Mapping):
            if card.object_id in attackers or card.ref in attackers:
                return True
        elif isinstance(attackers, (list, tuple, set, frozenset)):
            if card.object_id in attackers or card.ref in attackers:
                return True
    return False


def _move_card(sink: Any, card: Any, to_zone: str, *, controller: str | None = None) -> None:
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        try:
            move_fn(card.object_id, to_zone, controller=controller)
            return
        except TypeError:
            try:
                move_fn(card.object_id, to_zone)
                if controller is not None:
                    card.controller = controller
                return
            except Exception:
                pass
    # Fallback zone bookkeeping for bare/minimal sink harnesses
    state = sink.state
    oid = card.object_id
    for player in state.players.values():
        for zone_list in player.zones.values():
            if isinstance(zone_list, list) and oid in zone_list:
                zone_list.remove(oid)
            elif isinstance(zone_list, set) and oid in zone_list:
                zone_list.discard(oid)
    target_player_id = controller if controller is not None else getattr(card, "owner", None) or getattr(card, "controller", None)
    if target_player_id and target_player_id in state.players:
        dest = state.players[target_player_id].zones.setdefault(to_zone, [])
        if isinstance(dest, list):
            if oid not in dest:
                dest.append(oid)
        elif isinstance(dest, set):
            dest.add(oid)
    card.zone = to_zone
    if controller is not None:
        card.controller = controller


def _draw_one_card(sink: Any, actor: str, reason: str) -> str | None:
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        try:
            drawn = draw_fn(actor, 1, reason=reason)
            if isinstance(drawn, (list, tuple)) and drawn:
                return str(drawn[0])
            return None
        except TypeError:
            pass
    draw_one = getattr(sink, "draw_card", None)
    if callable(draw_one):
        try:
            res = draw_one(actor)
            return str(res) if res else None
        except Exception:
            pass
    # Minimal fallback for library -> hand
    state = sink.state
    player = state.players.get(actor)
    if player is None:
        return None
    lib = player.zones.get("library")
    if not isinstance(lib, list) or not lib:
        return None
    oid = lib.pop()
    card = state.cards.get(oid)
    if card is None:
        return None
    hand = player.zones.setdefault("hand", [])
    if isinstance(hand, list):
        hand.append(oid)
    card.zone = "hand"
    card.controller = actor
    return str(getattr(card, "ref", oid))


def _emit_event(
    sink: Any,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    actor: str,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _append_state_annotation(sink: Any, payload: dict[str, Any]) -> None:
    state = getattr(sink, "state", None)
    if state is None:
        return
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        anns.append(payload)


# ---------------------------------------------------------------------------
# Query helpers used by choice handlers
# ---------------------------------------------------------------------------

def legal_opponent_graveyard_permanent_refs(query: Any, actor: str) -> tuple[str, ...]:
    """Return sorted refs of permanent cards in opponents' graveyards."""
    state = getattr(query, "state", None)
    if state is None:
        return ()
    refs: list[str] = []
    for pid in _opponent_ids(state, actor):
        for row in query.objects(zone="graveyard", owner=pid):
            if row is None or not getattr(row, "ref", None):
                continue
            tl = _row_type_line(row)
            if not tl:
                card = _card_by_ref(query, row.ref)
                tl = _card_type_line(query, card)
            if not tl:
                continue
            types, _, _ = type_parts(tl)
            if any(t in _PERMANENT_TYPES for t in types):
                refs.append(str(row.ref))
    return tuple(sorted(set(refs)))


def legal_controller_graveyard_permanent_refs(
    query: Any, actor: str, max_mana_value: int
) -> tuple[str, ...]:
    """Return sorted refs of permanent cards in ``actor``'s graveyard with MV <= ``max_mana_value``."""
    refs: list[str] = []
    for row in query.objects(zone="graveyard", owner=actor):
        if row is None or not getattr(row, "ref", None):
            continue
        tl = _row_type_line(row)
        card = _card_by_ref(query, row.ref)
        if not tl:
            tl = _card_type_line(query, card)
        if not tl:
            continue
        types, _, _ = type_parts(tl)
        if not any(t in _PERMANENT_TYPES for t in types):
            continue
        mv = _row_mana_value(row)
        if card is not None and mv == 0:
            mv = _card_mana_value(query, card)
        if mv <= max_mana_value:
            refs.append(str(row.ref))
    return tuple(sorted(set(refs)))


def legal_attacking_creature_refs(query: Any, explicit_refs: Any = None) -> tuple[str, ...]:
    """Return sorted refs of attacking creatures on the battlefield."""
    state = getattr(query, "state", None)
    if state is None:
        return ()
    allowed: set[str] | None = None
    if isinstance(explicit_refs, (list, tuple, set, frozenset)) and explicit_refs:
        allowed = {str(r) for r in explicit_refs if isinstance(r, str) and r}
    refs: list[str] = []
    for card in state.cards.values():
        if not _is_on_battlefield(state, card):
            continue
        if not _is_creature_card(query, card):
            continue
        ref = getattr(card, "ref", None)
        if not isinstance(ref, str) or not ref:
            continue
        if allowed is not None:
            if ref in allowed:
                refs.append(ref)
        elif _is_attacking_card(state, card):
            refs.append(ref)
    return tuple(sorted(set(refs)))


def legal_hand_card_refs(query: Any, actor: str) -> tuple[str, ...]:
    """Return sorted refs of cards currently in ``actor``'s hand."""
    refs: list[str] = []
    for row in query.objects(zone="hand", owner=actor):
        ref = getattr(row, "ref", None)
        if isinstance(ref, str) and ref:
            refs.append(ref)
    return tuple(sorted(set(refs)))


def legal_lesser_power_attacking_creature_refs(
    query: Any,
    connive_target_ref: str,
    explicit_refs: Any = None,
) -> tuple[str, ...]:
    """Return attacking creatures other than ``connive_target_ref`` with strictly lesser power."""
    state = getattr(query, "state", None)
    if state is None:
        return ()
    connive_card = _card_by_ref(query, connive_target_ref)
    if connive_card is None:
        return ()
    threshold_power = _card_power(query, connive_card)
    refs: list[str] = []
    for ref in legal_attacking_creature_refs(query, explicit_refs=explicit_refs):
        if ref == connive_target_ref:
            continue
        candidate = _card_by_ref(query, ref)
        if candidate is None:
            continue
        if _card_power(query, candidate) < threshold_power:
            refs.append(ref)
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class JailbreakOpponentReturnIntent:
    actor: str
    source_ref: str
    target_ref: str
    reason: str = JAILBREAK_NAME


@dataclass(frozen=True, slots=True)
class JailbreakReflexiveReturnIntent:
    actor: str
    source_ref: str
    target_ref: str
    entered_ref: str
    max_mana_value: int
    reason: str = JAILBREAK_NAME


@dataclass(frozen=True, slots=True)
class KamizUnblockableAndDrawIntent:
    actor: str
    source_ref: str
    target_ref: str
    reason: str = KAMIZ_NAME


@dataclass(frozen=True, slots=True)
class KamizConniveDiscardIntent:
    actor: str
    source_ref: str
    connive_target_ref: str
    discard_ref: str
    reason: str = KAMIZ_NAME


@dataclass(frozen=True, slots=True)
class KamizDoubleStrikeIntent:
    actor: str
    source_ref: str
    target_ref: str
    reason: str = KAMIZ_NAME


P2_B3_47_INTENT_TYPES: tuple[type, ...] = (
    JailbreakOpponentReturnIntent,
    JailbreakReflexiveReturnIntent,
    KamizUnblockableAndDrawIntent,
    KamizConniveDiscardIntent,
    KamizDoubleStrikeIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def execute_p2_b3_47_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, JailbreakOpponentReturnIntent):
        return intent.actor, _execute_jailbreak_opponent_return(sink, intent)
    if isinstance(intent, JailbreakReflexiveReturnIntent):
        return intent.actor, _execute_jailbreak_reflexive_return(sink, intent)
    if isinstance(intent, KamizUnblockableAndDrawIntent):
        return intent.actor, _execute_kamiz_unblockable_and_draw(sink, intent)
    if isinstance(intent, KamizConniveDiscardIntent):
        return intent.actor, _execute_kamiz_connive_discard(sink, intent)
    if isinstance(intent, KamizDoubleStrikeIntent):
        return intent.actor, _execute_kamiz_double_strike(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_47 intent: {type(intent).__name__}")


def _execute_jailbreak_opponent_return(
    sink: Any, intent: JailbreakOpponentReturnIntent
) -> dict[str, Any]:
    state = sink.state
    card = _card_by_ref(sink, intent.target_ref)
    if card is None:
        return {"returned": False, "skipped_reason": "target_not_found"}
    owner = getattr(card, "owner", None)
    if not owner or owner == intent.actor:
        return {"returned": False, "skipped_reason": "not_opponent_card"}
    if not _is_in_zone(state, card, owner, "graveyard"):
        return {"returned": False, "skipped_reason": "not_in_graveyard"}
    if not _is_permanent_card(sink, card):
        return {"returned": False, "skipped_reason": "not_permanent_card"}

    entered_mv = _card_mana_value(sink, card)
    _move_card(sink, card, "battlefield", controller=owner)
    _append_state_annotation(
        sink,
        {
            "kind": "jailbreak_reflexive_trigger",
            "source_ref": intent.source_ref,
            "actor": intent.actor,
            "opponent": owner,
            "entered_ref": intent.target_ref,
            "entered_mana_value": entered_mv,
            "turn_sequence": getattr(state, "turn_sequence", 0),
        },
    )
    _emit_event(
        sink,
        JAILBREAK_OPPONENT_RETURNED_EVENT,
        f"{JAILBREAK_NAME}: returned {card.printed_name} to battlefield under {owner}'s control (MV {entered_mv}).",
        {
            "actor": intent.actor,
            "opponent": owner,
            "returned_ref": intent.target_ref,
            "entered_mana_value": entered_mv,
        },
        actor=intent.actor,
    )
    return {
        "returned": True,
        "opponent": owner,
        "entered_ref": intent.target_ref,
        "entered_mana_value": entered_mv,
    }


def _execute_jailbreak_reflexive_return(
    sink: Any, intent: JailbreakReflexiveReturnIntent
) -> dict[str, Any]:
    state = sink.state
    card = _card_by_ref(sink, intent.target_ref)
    if card is None:
        return {"returned": False, "skipped_reason": "target_not_found"}
    if getattr(card, "owner", None) != intent.actor:
        return {"returned": False, "skipped_reason": "not_controller_card"}
    if not _is_in_zone(state, card, intent.actor, "graveyard"):
        return {"returned": False, "skipped_reason": "not_in_graveyard"}
    if not _is_permanent_card(sink, card):
        return {"returned": False, "skipped_reason": "not_permanent_card"}
    mv = _card_mana_value(sink, card)
    if mv > intent.max_mana_value:
        return {"returned": False, "skipped_reason": "mana_value_too_high"}

    _move_card(sink, card, "battlefield", controller=intent.actor)
    _emit_event(
        sink,
        JAILBREAK_SELF_RETURNED_EVENT,
        f"{JAILBREAK_NAME}: returned {card.printed_name} (MV {mv}) from {intent.actor}'s graveyard to the battlefield.",
        {
            "actor": intent.actor,
            "entered_ref": intent.entered_ref,
            "returned_ref": intent.target_ref,
            "mana_value": mv,
            "max_mana_value": intent.max_mana_value,
        },
        actor=intent.actor,
    )
    return {
        "returned": True,
        "returned_ref": intent.target_ref,
        "mana_value": mv,
    }


def _execute_kamiz_unblockable_and_draw(
    sink: Any, intent: KamizUnblockableAndDrawIntent
) -> dict[str, Any]:
    state = sink.state
    target = _card_by_ref(sink, intent.target_ref)
    turn_seq = getattr(state, "turn_sequence", 0)
    if target is not None and _is_on_battlefield(state, target):
        if not isinstance(getattr(target, "annotations", None), dict):
            target.annotations = {}
        target.annotations["cant_be_blocked"] = True
        target.annotations["cant_be_blocked_until_eot"] = True
        target.annotations["cant_be_blocked_turn_sequence"] = turn_seq
        _append_state_annotation(
            sink,
            {
                "kind": "cant_be_blocked_this_turn",
                "source_ref": intent.source_ref,
                "target_ref": intent.target_ref,
                "actor": intent.actor,
                "turn_sequence": turn_seq,
                "duration": "end_of_turn",
            },
        )
    drawn_ref = _draw_one_card(sink, intent.actor, reason=intent.reason)
    _emit_event(
        sink,
        KAMIZ_UNBLOCKABLE_EVENT,
        f"{KAMIZ_NAME}: {intent.target_ref} can't be blocked this turn; {intent.actor} drew a card.",
        {
            "actor": intent.actor,
            "target_ref": intent.target_ref,
            "drawn_ref": drawn_ref,
            "turn_sequence": turn_seq,
        },
        actor=intent.actor,
    )
    return {
        "target_ref": intent.target_ref,
        "cant_be_blocked": target is not None and _is_on_battlefield(state, target),
        "drawn_ref": drawn_ref,
    }


def _execute_kamiz_connive_discard(
    sink: Any, intent: KamizConniveDiscardIntent
) -> dict[str, Any]:
    state = sink.state
    discard_card = _card_by_ref(sink, intent.discard_ref)
    if discard_card is None or not _is_in_zone(state, discard_card, intent.actor, "hand"):
        return {"discarded": False, "counter_added": False, "skipped_reason": "not_in_hand"}

    is_nonland = not _is_land_card(sink, discard_card)
    _move_card(sink, discard_card, "graveyard", controller=intent.actor)

    counter_added = False
    target = _card_by_ref(sink, intent.connive_target_ref)
    if is_nonland and target is not None and _is_on_battlefield(state, target):
        if not isinstance(getattr(target, "counters", None), dict):
            target.counters = {}
        target.counters["+1/+1"] = int(target.counters.get("+1/+1", 0)) + 1
        counter_added = True

    _emit_event(
        sink,
        KAMIZ_CONNIVE_EVENT,
        (
            f"{KAMIZ_NAME}: {intent.actor} discarded {discard_card.printed_name}"
            f"{' (nonland, +1/+1 counter added)' if counter_added else ' (land)'}."
        ),
        {
            "actor": intent.actor,
            "connive_target_ref": intent.connive_target_ref,
            "discard_ref": intent.discard_ref,
            "is_nonland": is_nonland,
            "counter_added": counter_added,
        },
        actor=intent.actor,
    )
    return {
        "discarded": True,
        "discard_ref": intent.discard_ref,
        "is_nonland": is_nonland,
        "counter_added": counter_added,
    }


def _execute_kamiz_double_strike(
    sink: Any, intent: KamizDoubleStrikeIntent
) -> dict[str, Any]:
    state = sink.state
    target = _card_by_ref(sink, intent.target_ref)
    if target is None or not _is_on_battlefield(state, target):
        return {"granted": False, "skipped_reason": "target_not_on_battlefield"}
    turn_seq = getattr(state, "turn_sequence", 0)
    if not isinstance(getattr(target, "annotations", None), dict):
        target.annotations = {}
    granted = list(target.annotations.get("granted_keywords", ()))
    if "double strike" not in [str(k).lower() for k in granted]:
        granted.append("double strike")
    target.annotations["granted_keywords"] = granted
    target.annotations["double_strike_until_eot"] = True
    target.annotations["double_strike_turn_sequence"] = turn_seq
    _append_state_annotation(
        sink,
        {
            "kind": "grant_keyword_until_eot",
            "keyword": "double strike",
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "actor": intent.actor,
            "turn_sequence": turn_seq,
            "duration": "end_of_turn",
        },
    )
    _emit_event(
        sink,
        KAMIZ_DOUBLE_STRIKE_EVENT,
        f"{KAMIZ_NAME}: {target.printed_name} gained double strike until end of turn.",
        {
            "actor": intent.actor,
            "target_ref": intent.target_ref,
            "keyword": "double strike",
            "turn_sequence": turn_seq,
        },
        actor=intent.actor,
    )
    return {
        "granted": True,
        "target_ref": intent.target_ref,
        "keyword": "double strike",
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_47_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_47_OPS:
        return None
    if raw_effect.get("p2_b3_47_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b3_47_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    if op in (KAMIZ_ATTACK_OP, KAMIZ_DOUBLE_STRIKE_OP) and getattr(item, "targets", None):
        if (item.kind not in ("triggered_ability", "triggered_ability_copy")
                or item.context.get("currently_resolving") is not True
                or item.context.get("event") != "player.attacks" or len(item.targets) != 1):
            raise SemanticNodeError("Attacking connive requires its resolving declaration and announced target")
        target = _card_by_ref(host, item.targets[0])
        if target is None:
            raise SemanticNodeError("Missing conniving attacker")
        bound["_announced_attacker"] = target.ref
        bound["_conniving_player"] = target.controller
        if op == KAMIZ_DOUBLE_STRIKE_OP:
            from ..combat_relationship_state import current_attacker

            threshold = host._numeric_stat(target.object_id, "power")
            bound["_lesser_attackers"] = sorted(
                c.ref for c in host.state.cards.values()
                if c.zone == "battlefield" and not c.phased_out and c.object_id != target.object_id
                and current_attacker(host.state.combat, c) and "creature" in host._effective_type_parts(c)[0]
                and host._numeric_stat(c.object_id, "power") < threshold
            )
        return bound
    if op == KAMIZ_ATTACK_OP:
        details = getattr(item, "event_details", None) or getattr(item, "details", None)
        if isinstance(details, Mapping):
            attackers = details.get("attackers") or details.get("attacking_refs")
            if isinstance(attackers, (list, tuple)) and attackers:
                bound["_attacking_refs"] = tuple(str(r) for r in attackers if r)

    return bound


__all__ = [
    "ETCHINGS_CAPABILITY",
    "ETCHINGS_CHOICE_HANDLER_ID",
    "ETCHINGS_NAME",
    "ETCHINGS_OP",
    "ETCHINGS_ORACLE_ID",
    "ETCHINGS_RUNTIME_DEPS",
    "ETCHINGS_TEMPLATE_ID",
    "EtchingsSacrificeAndGrantIntent",
    "P2_B2_31_CAPABILITIES",
    "P2_B2_31_HANDLERS",
    "P2_B2_31_INTENT_TYPES",
    "P2_B2_31_OPS",
    "ROSE_TYLER_CAPABILITY",
    "ROSE_TYLER_HANDLER_ID",
    "ROSE_TYLER_NAME",
    "ROSE_TYLER_OP",
    "ROSE_TYLER_ORACLE_ID",
    "ROSE_TYLER_RUNTIME_DEPS",
    "ROSE_TYLER_TEMPLATE_ID",
    "RoseTylerBadWolfHandler",
    "RoseTylerBadWolfIntent",
    "bind_p2_b2_31_effect",
    "etchings_chosen_creature_type",
    "etchings_eligible_sacrifice_cards",
    "execute_etchings_sacrifice_and_grant_intent",
    "execute_p2_b2_31_intent",
    "execute_rose_tyler_bad_wolf_intent",
    "rose_tyler_bad_wolf_breakdown",
    "rose_tyler_bad_wolf_count",
]
