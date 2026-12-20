"""Stage B real runtime handlers and intents for P2 Batch 2 ``p2-sb-34`` (``p2-b2-19``).

Covers:
1. The Master, Mesmerist (``306b6b9b-f488-4ea8-9f5e-9e8e7354df64``, Masters of Evil / WHO)
   - Node 0 (``activated_ability``): ``{T}: Target creature an opponent controls with power
     less than or equal to The Master's power gains skulk until end of turn. Goad it.``
     * ``MesmeristGrantSkulkAndGoadHandler`` / ``MesmeristGrantSkulkAndGoadIntent``
     * Revalidates target legality at resolution (CR 608.2b): still on the battlefield,
       still a creature, controlled by an opponent of the activating player, not phased out,
       and effective power <= The Master's current (or LKI if departed) effective power.
     * Grants ``Skulk`` until end of turn via ``target.temporary_keywords`` (Layer 6
       ``ContinuousEffectDuration.UNTIL_END_OF_TURN``, cleared in cleanup and on zone change,
       enforced by ``combat_evasion_verdict``).
     * Goads the creature via ``GoadDesignation`` (CR 701.38), honoring goad prohibitions
       (``_goad_prohibition_source``) and avoiding duplicate designations from the same player
       (``active_goading_players``). Even if goad is prevented or redundant, Skulk is still
       granted; even if the creature already has Skulk, it is still goaded.
   - Node 1 (``triggered_ability``): ``Whenever a creature with skulk deals combat damage
     to one of your opponents, put a +1/+1 counter on The Master and draw a card.``
     * ``MesmeristSkulkDamageHandler`` / ``MesmeristSkulkDamageIntent``
     * Places one ``+1/+1`` counter on The Master if it is still on the battlefield with the
       same logical object id (CR 400.7 / 603.10).
     * Draws one card for The Master's controller even if The Master has left the battlefield
       before resolution.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Identifiers & dependency constants
# ---------------------------------------------------------------------------

MESMERIST_ORACLE_ID = "306b6b9b-f488-4ea8-9f5e-9e8e7354df64"
MESMERIST_NAME = "The Master, Mesmerist"

MESMERIST_ACTIVATE_CAPABILITY = "activation.mesmerist.grant_skulk_and_goad"
MESMERIST_ACTIVATE_OP = "p2_b2_19_mesmerist_grant_skulk_and_goad"
MESMERIST_ACTIVATE_HANDLER_ID = "p2.b2.19.mesmerist-grant-skulk-goad.v1"
MESMERIST_ACTIVATE_TEMPLATE_ID = "p2-b2-19-mesmerist-grant-skulk-goad-v1"
MESMERIST_ACTIVATE_DEPS: tuple[str, ...] = (
    "combat.block.skulk",
    "combat.goad.fixed_instruction",
    "permanent.tap.effect",
    "target.revalidate_resolution",
)

MESMERIST_TRIGGER_CAPABILITY = "trigger.combat_damage.skulk_creature_opponent_counter_draw"
MESMERIST_TRIGGER_OP = "p2_b2_19_mesmerist_skulk_damage_counter_draw"
MESMERIST_TRIGGER_HANDLER_ID = "p2.b2.19.mesmerist-skulk-damage-counter-draw.v1"
MESMERIST_TRIGGER_TEMPLATE_ID = "p2-b2-19-mesmerist-skulk-damage-counter-draw-v1"
MESMERIST_TRIGGER_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
)

P2_B2_19_OPS = frozenset(
    {
        MESMERIST_ACTIVATE_OP,
        MESMERIST_TRIGGER_OP,
    }
)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _effective_types(engine: Any, card: Any) -> set[str]:
    try:
        effective = engine._effective_card_data(card)
        type_line = str(effective.get("type_line") or "")
    except Exception:
        type_line = str(getattr(card, "type_line", "") or "")
    card_types, _subtypes, _supertypes = engine._type_parts(type_line)
    return {t.casefold() for t in card_types}


def _is_creature(engine: Any, card: Any) -> bool:
    return "creature" in _effective_types(engine, card)


def _effective_power(engine: Any, card: Any) -> int | None:
    try:
        raw = engine._numeric_stat(card.object_id, "power")
    except Exception:
        return None
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    return None


def _has_keyword(engine: Any, card: Any, keyword: str) -> bool:
    wanted = keyword.casefold()
    for kw in getattr(card, "temporary_keywords", ()) or ():
        if str(kw).casefold() == wanted:
            return True
    try:
        effective = engine._effective_card_data(card)
        kws = effective.get("keywords") or ()
    except Exception:
        kws = ()
    for kw in kws:
        if str(kw).casefold() == wanted:
            return True
    return False


def mesmerist_source_power(engine: Any, source_object_id: str, item: Any = None) -> int | None:
    """Return The Master's current effective power if on battlefield, else LKI power."""
    if source_object_id:
        live = engine.state.cards.get(source_object_id)
        if live is not None and live.zone == "battlefield" and not live.phased_out:
            return _effective_power(engine, live)
    if item is not None and isinstance(getattr(item, "context", None), Mapping):
        ctx = item.context
        snap = ctx.get("source_snapshot")
        if isinstance(snap, Mapping):
            raw = snap.get("power")
            if isinstance(raw, int) and not isinstance(raw, bool):
                return raw
            if isinstance(raw, str):
                try:
                    return int(raw)
                except ValueError:
                    pass
        raw_lki = ctx.get("p2_b2_19_source_power")
        if isinstance(raw_lki, int) and not isinstance(raw_lki, bool):
            return raw_lki
    return None


def mesmerist_legal_target_refs(engine: Any, source_card: Any, actor: str) -> tuple[str, ...]:
    """Return opponent-controlled creatures with power <= The Master's power."""
    src_power = _effective_power(engine, source_card)
    if src_power is None:
        return ()
    refs: list[str] = []
    for card in engine.state.cards.values():
        if card.zone != "battlefield" or card.phased_out:
            continue
        if card.controller == actor:
            continue
        if not _is_creature(engine, card):
            continue
        tgt_power = _effective_power(engine, card)
        if tgt_power is None or tgt_power > src_power:
            continue
        refs.append(card.ref)
    return tuple(sorted(refs))


def mesmerist_skulk_damage_matches(
    engine: Any,
    source_card: Any,
    *,
    attacker: Any,
    recipient_seat: str,
    is_combat: bool,
) -> bool:
    """True if combat damage from ``attacker`` to ``recipient_seat`` triggers The Master."""
    if not is_combat:
        return False
    if source_card is None or source_card.zone != "battlefield" or source_card.phased_out:
        return False
    if not recipient_seat or recipient_seat == source_card.controller:
        return False
    if attacker is None or not _is_creature(engine, attacker):
        return False
    return _has_keyword(engine, attacker, "Skulk")


# ---------------------------------------------------------------------------
# Node 0: Activated ability — grant skulk until end of turn & goad
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MesmeristGrantSkulkAndGoadIntent:
    actor: str
    stack_ref: str
    source_ref: str
    source_object_id: str
    source_logical_object_id: str
    target_ref: str
    target_logical_object_id: str
    source_power_snapshot: int | None = None
    reason: str = ""


@dataclass(frozen=True, slots=True)
class MesmeristGrantSkulkAndGoadHandler:
    operation: str = MESMERIST_ACTIVATE_OP
    handler_id: str = MESMERIST_ACTIVATE_HANDLER_ID
    schema_version: int = 1
    family: str = "activation.mesmerist"
    rule_references: tuple[str, ...] = ("602.2", "608.2b", "613.1f", "701.38", "702.118")
    capability_dependencies: tuple[str, ...] = MESMERIST_ACTIVATE_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("The Master, Mesmerist activation requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        source_ref = context.source.card_ref or MESMERIST_NAME
        raw_power = effect.get("_source_power_snapshot")
        src_power = raw_power if isinstance(raw_power, int) and not isinstance(raw_power, bool) else None
        intent = MesmeristGrantSkulkAndGoadIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_ref=source_ref,
            source_object_id=str(context.source.object_id or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            target_ref=str(effect.get("_target_ref") or ""),
            target_logical_object_id=str(effect.get("_target_logical_object_id") or ""),
            source_power_snapshot=src_power,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def bind_mesmerist_grant_skulk_and_goad(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    bound = dict(raw_effect)
    targets = getattr(item, "targets", ()) or ()
    if targets:
        t0 = targets[0]
        target_ref = str(t0 if isinstance(t0, str) else getattr(t0, "ref", t0))
        bound["_target_ref"] = target_ref
        target_card = next((c for c in host.state.cards.values() if c.ref == target_ref), None)
        if target_card is not None:
            bound["_target_logical_object_id"] = target_card.logical_object_id
    src_obj_id = str(getattr(item, "source_object_id", "") or "")
    if src_obj_id:
        src_card = host.state.cards.get(src_obj_id)
        if src_card is not None:
            bound["_source_logical_object_id"] = src_card.logical_object_id
            src_power = _effective_power(host, src_card)
            if src_power is not None:
                bound["_source_power_snapshot"] = src_power
    if "_source_power_snapshot" not in bound:
        fallback = mesmerist_source_power(host, src_obj_id, item)
        if fallback is not None:
            bound["_source_power_snapshot"] = fallback
    return bound


def execute_mesmerist_grant_skulk_and_goad_intent(
    sink: Any,
    intent: MesmeristGrantSkulkAndGoadIntent,
) -> dict[str, Any]:
    from ..model import GoadDesignation
    from .combat_metadata import active_goading_players

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("The Master, Mesmerist activation requires its resolving stack item")

    target = next(
        (c for c in sink.state.cards.values() if c.ref == intent.target_ref),
        None,
    )
    src_power = mesmerist_source_power(sink, intent.source_object_id, item)
    if src_power is None:
        src_power = intent.source_power_snapshot

    target_power = _effective_power(sink, target) if target is not None else None
    target_legal = (
        target is not None
        and target.zone == "battlefield"
        and not target.phased_out
        and target.controller != intent.actor
        and (not intent.target_logical_object_id or target.logical_object_id == intent.target_logical_object_id)
        and _is_creature(sink, target)
        and src_power is not None
        and target_power is not None
        and target_power <= src_power
    )
    if not target_legal:
        sink._log(
            intent.actor,
            "ability.fizzle",
            f"{MESMERIST_NAME}'s ability does not resolve; target is no longer a legal opponent creature with power <= source power.",
            {
                "player": intent.actor,
                "target": intent.target_ref,
                "stack": intent.stack_ref,
                "source_power": src_power,
                "target_power": target_power,
            },
            importance=2,
        )
        return {"fizzled": True, "skulk_granted": False, "goaded": False}

    # 1. Grant skulk until end of turn (Layer 6 temporary_keywords, cleared in cleanup).
    existing_lower = {str(kw).casefold() for kw in target.temporary_keywords}
    skulk_granted = False
    if "skulk" not in existing_lower:
        target.temporary_keywords.append("Skulk")
        skulk_granted = True
    sink._log(
        intent.actor,
        "permanent.keyword.grant",
        f"{target.ref} gains skulk until end of turn.",
        {"object": target.ref, "player": intent.actor, "keyword": "Skulk", "reason": intent.reason},
        importance=2,
        changed_objects=[target.object_id],
    )

    # 2. Goad the target creature (CR 701.38).
    prohibition = sink._goad_prohibition_source(target)
    goaded = False
    goad_redundant = False
    if prohibition is not None:
        sink._log(
            intent.actor,
            "permanent.goad.prevented",
            f"{target.ref} can't be goaded.",
            {"object": target.ref, "player": intent.actor, "reason": intent.reason},
            importance=2,
        )
    elif intent.actor in active_goading_players(sink, target):
        goad_redundant = True
        sink._log(
            intent.actor,
            "permanent.goad.redundant",
            f"{target.ref} was already goaded by {intent.actor}.",
            {"object": target.ref, "player": intent.actor, "reason": intent.reason},
            importance=1,
        )
    else:
        designation = GoadDesignation(
            player=intent.actor,
            expires_at_turns_begun=sink.state.players[intent.actor].turns_begun + 1,
            created_turn_sequence=sink.state.turn_sequence,
        )
        target.goaded_by.append(designation)
        goaded = True
        sink._log(
            intent.actor,
            "permanent.goad",
            f"{target.ref} was goaded by {intent.actor}.",
            {
                "object": target.ref,
                "player": intent.actor,
                "expires_at_turns_begun": designation.expires_at_turns_begun,
                "reason": intent.reason,
            },
            importance=2,
            changed_objects=[target.object_id],
        )

    return {
        "fizzled": False,
        "target_ref": target.ref,
        "skulk_granted": skulk_granted,
        "goaded": goaded,
        "goad_prevented": prohibition is not None,
        "goad_redundant": goad_redundant,
    }


# ---------------------------------------------------------------------------
# Node 1: Triggered ability — skulk creature deals combat damage to opponent
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MesmeristSkulkDamageIntent:
    actor: str
    stack_ref: str
    source_ref: str
    source_object_id: str
    source_logical_object_id: str
    counters: int = 1
    draw: int = 1
    reason: str = ""


@dataclass(frozen=True, slots=True)
class MesmeristSkulkDamageHandler:
    operation: str = MESMERIST_TRIGGER_OP
    handler_id: str = MESMERIST_TRIGGER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.combat_damage"
    rule_references: tuple[str, ...] = ("510", "603", "702.118")
    capability_dependencies: tuple[str, ...] = MESMERIST_TRIGGER_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("The Master, Mesmerist trigger requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        source_ref = context.source.card_ref or MESMERIST_NAME
        intent = MesmeristSkulkDamageIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_ref=source_ref,
            source_object_id=str(context.source.object_id or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            counters=int(effect.get("counters", 1)),
            draw=int(effect.get("draw", 1)),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def bind_mesmerist_skulk_damage(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    bound = dict(raw_effect)
    src_obj_id = str(getattr(item, "source_object_id", "") or "")
    if src_obj_id:
        src_card = host.state.cards.get(src_obj_id)
        if src_card is not None:
            bound["_source_logical_object_id"] = src_card.logical_object_id
    return bound


def execute_mesmerist_skulk_damage_intent(
    sink: Any,
    intent: MesmeristSkulkDamageIntent,
) -> dict[str, Any]:
    from ..counter_placement import CounterPlacementRequest, place_counters

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("The Master, Mesmerist trigger requires its resolving stack item")

    # 1. Put a +1/+1 counter on The Master if still on the battlefield (CR 400.7).
    counters_added = 0
    if intent.counters > 0 and intent.source_object_id:
        src_card = sink.state.cards.get(intent.source_object_id)
        if (
            src_card is not None
            and src_card.zone == "battlefield"
            and not src_card.phased_out
            and (
                not intent.source_logical_object_id
                or src_card.logical_object_id == intent.source_logical_object_id
            )
        ):
            results = place_counters(
                sink,
                (
                    CounterPlacementRequest(
                        subject_kind="permanent",
                        subject_id=src_card.object_id,
                        counter_name="+1/+1",
                        amount=intent.counters,
                        placing_player=intent.actor,
                        source_ref=intent.source_ref,
                    ),
                ),
                reason=intent.reason or "The Master, Mesmerist skulk combat damage trigger",
            )
            if results:
                counters_added = max(0, results[0].after - results[0].before)

    # 2. Draw a card (always occurs even if The Master left the battlefield before resolution).
    drawn = 0
    if intent.draw > 0:
        if hasattr(sink, "draw"):
            drawn_ids = sink.draw(intent.actor, intent.draw, reason=intent.reason or MESMERIST_NAME)
            drawn = len(drawn_ids)
        elif hasattr(sink, "_draw_cards"):
            sink._draw_cards(intent.actor, intent.draw, reason=intent.reason or MESMERIST_NAME)
            drawn = intent.draw
        elif hasattr(sink, "draw_cards"):
            sink.draw_cards(intent.actor, intent.draw)
            drawn = intent.draw
        else:
            player = sink.state.players[intent.actor]
            for _ in range(intent.draw):
                if not player.zones["library"]:
                    break
                card_id = player.zones["library"].pop(0)
                card = sink.state.cards[card_id]
                card.zone = "hand"
                player.zones["hand"].append(card_id)
                drawn += 1

    return {
        "counters_added": counters_added,
        "drawn": drawn,
    }


# ---------------------------------------------------------------------------
# Public registry exports
# ---------------------------------------------------------------------------

P2_B2_19_HANDLERS = (
    MesmeristGrantSkulkAndGoadHandler(),
    MesmeristSkulkDamageHandler(),
)

P2_B2_19_INTENT_TYPES = (
    MesmeristGrantSkulkAndGoadIntent,
    MesmeristSkulkDamageIntent,
)


def execute_p2_b2_19_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, MesmeristGrantSkulkAndGoadIntent):
        return intent.actor, execute_mesmerist_grant_skulk_and_goad_intent(sink, intent)
    if isinstance(intent, MesmeristSkulkDamageIntent):
        return intent.actor, execute_mesmerist_skulk_damage_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b2-19 intent type: {type(intent).__name__}")


def bind_p2_b2_19_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == MESMERIST_ACTIVATE_OP:
        return bind_mesmerist_grant_skulk_and_goad(host, item, raw_effect)
    if op == MESMERIST_TRIGGER_OP:
        return bind_mesmerist_skulk_damage(host, item, raw_effect)
    return None


__all__ = [
    "MESMERIST_ACTIVATE_CAPABILITY",
    "MESMERIST_ACTIVATE_DEPS",
    "MESMERIST_ACTIVATE_HANDLER_ID",
    "MESMERIST_ACTIVATE_OP",
    "MESMERIST_ACTIVATE_TEMPLATE_ID",
    "MESMERIST_NAME",
    "MESMERIST_ORACLE_ID",
    "MESMERIST_TRIGGER_CAPABILITY",
    "MESMERIST_TRIGGER_DEPS",
    "MESMERIST_TRIGGER_HANDLER_ID",
    "MESMERIST_TRIGGER_OP",
    "MESMERIST_TRIGGER_TEMPLATE_ID",
    "MesmeristGrantSkulkAndGoadHandler",
    "MesmeristGrantSkulkAndGoadIntent",
    "MesmeristSkulkDamageHandler",
    "MesmeristSkulkDamageIntent",
    "P2_B2_19_HANDLERS",
    "P2_B2_19_INTENT_TYPES",
    "P2_B2_19_OPS",
    "bind_mesmerist_grant_skulk_and_goad",
    "bind_mesmerist_skulk_damage",
    "bind_p2_b2_19_effect",
    "execute_mesmerist_grant_skulk_and_goad_intent",
    "execute_mesmerist_skulk_damage_intent",
    "execute_p2_b2_19_intent",
    "mesmerist_legal_target_refs",
    "mesmerist_skulk_damage_matches",
    "mesmerist_source_power",
]
