from __future__ import annotations

"""Closed rules owners for Summon: Brynhildr (Chain & Gestalt Mode)."""

from collections.abc import Mapping

from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..next_creature_cast_entry_model import CastEntryRecipient
from ..replacement.immutable import FrozenMap
from .spell_cast_events import SpellCastEvent


# --- Chapter I: Chain — Exile the top card of your library. During any turn you put a lore counter on this Saga, you may play that card. ---
BRYNHILDR_CH1_CAPABILITY = "zone.exile.top_play_on_lore_turn"
BRYNHILDR_CH1_MECHANIC = "brynhildr-lore-turn-exile-play"
BRYNHILDR_CH1_TEMPLATE = "saga-top-exile-lore-turn-play-v1"
BRYNHILDR_CH1_OPERATION = "brynhildr_exile_top_for_lore_turn"
BRYNHILDR_LORE_PLAY_ANNOTATION = "brynhildr_lore_play"

# --- Chapter II, III: Gestalt Mode — When you next cast a creature spell this turn, it gains haste until end of turn. ---
BRYNHILDR_CH23_CAPABILITY = "trigger.delayed.next_creature_cast_haste"
BRYNHILDR_CH23_MECHANIC = "brynhildr-next-creature-haste"
BRYNHILDR_CH23_TEMPLATE = "saga-next-creature-cast-haste-v1"
BRYNHILDR_HASTE_FIELD = "next_creature_cast_haste"
BRYNHILDR_HASTE_OPERATION = "resolve_next_creature_cast_haste"
BRYNHILDR_HASTE_LABEL = "The next creature spell you cast this turn gains haste until end of turn"


def brynhildr_ch1_effect() -> dict[str, object]:
    return {
        "op": BRYNHILDR_CH1_OPERATION,
        "schema_version": 1,
        "player": "$controller",
    }


def brynhildr_ch23_effect(controller: str = "$controller") -> dict[str, object]:
    return {
        "op": "delayed_trigger",
        "controller": controller,
        BRYNHILDR_HASTE_FIELD: 1,
    }


def brynhildr_chapter_template(body: str):
    normalized = " ".join(body.strip().casefold().replace("’", "'").split())
    if normalized == (
        "exile the top card of your library. during any turn you put a lore counter on this saga, you may play that card."
    ):
        return (
            BRYNHILDR_CH1_TEMPLATE,
            (brynhildr_ch1_effect(),),
            None,
            (BRYNHILDR_CH1_MECHANIC, "exile"),
        )
    if normalized == "when you next cast a creature spell this turn, it gains haste until end of turn.":
        return (
            BRYNHILDR_CH23_TEMPLATE,
            (brynhildr_ch23_effect(),),
            None,
            (BRYNHILDR_CH23_MECHANIC,),
        )
    return None


def brynhildr_ch1_dependencies(effects: object, target_schema: object) -> tuple[str, ...]:
    if (
        target_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or FrozenMap(effects[0]) != FrozenMap(brynhildr_ch1_effect())
    ):
        return ()
    return (
        BRYNHILDR_CH1_CAPABILITY,
        "permanent.exile.effect",
        "zone.change.destination_replacement",
    )


def brynhildr_ch23_dependencies(effects: object, target_schema: object) -> tuple[str, ...]:
    if (
        target_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or FrozenMap(effects[0]) != FrozenMap(brynhildr_ch23_effect())
    ):
        return ()
    return (BRYNHILDR_CH23_CAPABILITY,)


def apply_brynhildr_exile_top(host, effect: Mapping[str, object], *, actor: str, operation: str, reason: str):
    del operation
    from ..zone_transitions import ZoneTransitionOwner

    clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
    if FrozenMap(clean) != FrozenMap({**brynhildr_ch1_effect(), "player": actor}):
        raise GameRuleError("Malformed Brynhildr top-exile effect")
    source_meta = ResolutionEffectSource.from_effect(effect)
    source_card = host.state.cards.get(source_meta.object_id) if source_meta.object_id else None
    if source_card is not None and source_card.zone == "battlefield":
        # Track lore-counter turns for this Saga incarnation (chapter I already had lore placed this turn).
        source_card.annotations["tracks_lore_turn"] = True
        source_card.annotations["last_lore_turn"] = host.state.turn_sequence
    player = host.state.players.get(actor)
    if player is None or not player.zones["library"]:
        return None
    top_oid = player.zones["library"][0]
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        [(top_oid, "exile")],
        reason=reason,
        log=True,
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
    )
    exiled = next((c for c in moved if c.object_id == top_oid and c.zone == "exile"), None)
    if exiled is None or exiled.face_down:
        return None
    exiled.annotations[BRYNHILDR_LORE_PLAY_ANNOTATION] = {
        "schema_version": 1,
        "owner": actor,
        "logical_object_id": exiled.logical_object_id,
        "source_object_id": source_meta.object_id,
        "source_logical_object_id": source_meta.logical_object_id,
    }
    return exiled.ref


def brynhildr_lore_play_permission(host, seat: str, card) -> dict[str, object] | None:
    if card.zone != "exile" or card.face_down or card.owner != seat:
        return None
    meta = card.annotations.get(BRYNHILDR_LORE_PLAY_ANNOTATION)
    if (
        not isinstance(meta, Mapping)
        or meta.get("schema_version") != 1
        or meta.get("owner") != seat
        or meta.get("logical_object_id") != card.logical_object_id
    ):
        return None
    source_oid = meta.get("source_object_id")
    source_lid = meta.get("source_logical_object_id")
    source = host.state.cards.get(source_oid) if isinstance(source_oid, str) else None
    if (
        source is None
        or source.zone != "battlefield"
        or source.phased_out
        or source.controller != seat
        or source.logical_object_id != source_lid
    ):
        return None
    if source.annotations.get("last_lore_turn") != host.state.turn_sequence:
        return None
    return {
        "allow_land": True,
        "allow_spell": True,
        "without_mana_cost": False,
        "source_ref": source.ref,
    }


def validate_next_creature_cast_haste_trigger(trigger) -> None:
    if (
        trigger.event_kind != "spell.cast"
        or set(trigger.condition) != {BRYNHILDR_HASTE_FIELD}
        or type(trigger.condition[BRYNHILDR_HASTE_FIELD]) is not int
        or trigger.condition[BRYNHILDR_HASTE_FIELD] != 1
        or type(trigger.controller) is not str
        or not trigger.controller
        or trigger.once is not True
        or type(trigger.active) is not bool
        or trigger.expires_turn_sequence != trigger.created_turn_sequence
        or trigger.stack_template != {}
        or trigger.referred_object_ids
    ):
        raise ValueError("The next-creature haste trigger requires its exact same-turn one-shot window")


def schedule_next_creature_cast_haste(host, effect: Mapping[str, object], *, actor: str):
    from ..trigger_processing import schedule_delayed_trigger

    clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
    if dict(clean) != brynhildr_ch23_effect(actor):
        raise ValueError("The next-creature haste schedule has a closed payload")
    source = ResolutionEffectSource.from_effect(effect)
    if source.object_id is None or source.logical_object_id is None:
        raise ValueError("The next-creature haste trigger requires an original source incarnation")
    return schedule_delayed_trigger(
        host,
        controller=actor,
        label=BRYNHILDR_HASTE_LABEL,
        event_kind="spell.cast",
        condition={BRYNHILDR_HASTE_FIELD: 1},
        stack_template={},
        source_object_id=source.object_id,
        source_logical_object_id=source.logical_object_id,
        once=True,
        expires_turn_sequence=host.state.turn_sequence,
    ).ref


def next_creature_cast_haste_matches(trigger, context) -> bool:
    validate_next_creature_cast_haste_trigger(trigger)
    cast = SpellCastEvent.from_context(context)
    return cast.controller == trigger.controller and "creature" in cast.types


def bind_next_creature_cast_haste_occurrence(host, trigger, item, context) -> None:
    if not next_creature_cast_haste_matches(trigger, context):
        raise ValueError("The haste trigger requires a qualifying committed creature cast")
    cast = SpellCastEvent.from_context(context)
    recipient = CastEntryRecipient(cast.stack_ref, cast.object_id, cast.logical_object_id)
    spell = next((candidate for candidate in host.state.stack if candidate.ref == cast.stack_ref), None)
    if spell is None or not recipient.matches(spell, host.state.cards.get(cast.object_id)):
        raise ValueError("The committed creature cast lost its stack incarnation")
    item.context["dynamic_effects"] = [{"op": BRYNHILDR_HASTE_OPERATION, "recipient": recipient.to_dict()}]


def apply_next_creature_cast_haste(host, effect: Mapping[str, object], *, actor: str, operation: str, reason: str):
    del operation, reason
    try:
        if set(effect) != {"op", "recipient", "_runtime_source"} or effect["op"] != BRYNHILDR_HASTE_OPERATION:
            raise ValueError("The haste result requires one scheduler-bound spell recipient")
        recipient = CastEntryRecipient.from_dict(effect["recipient"])
        source = ResolutionEffectSource.from_effect(effect)
        trigger = next((part for part in host.state.stack if part.ref == source.stack_ref), None)
        if (
            trigger is None
            or trigger.kind not in {"triggered_ability", "triggered_ability_copy"}
            or trigger.controller != actor
            or trigger.context.get("dynamic_effects") != [{"op": BRYNHILDR_HASTE_OPERATION, "recipient": recipient.to_dict()}]
        ):
            raise ValueError("The haste result requires its resolving delayed ability")
        spell = next((part for part in host.state.stack if part.ref == recipient.stack_ref), None)
        if spell is None or not recipient.matches(spell, host.state.cards.get(recipient.object_id)):
            return None
        spell.context[BRYNHILDR_HASTE_FIELD] = {"recipient": recipient.to_dict(), "source_ref": source.stack_ref}
        return recipient.stack_ref
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc


def grant_resolved_creature_haste(host, item, *, destination: str) -> None:
    if destination != "battlefield" or BRYNHILDR_HASTE_FIELD not in item.context:
        return
    card = host.state.cards.get(item.card_object_id)
    if card is None or card.zone != "battlefield":
        return
    if "Haste" not in card.temporary_keywords:
        card.temporary_keywords = [*card.temporary_keywords, "Haste"]


def summon_brynhildr_program_dependencies(program: object) -> tuple[str, ...]:
    effects = getattr(program, "effects", ())
    if any(isinstance(e, Mapping) and e.get("op") == BRYNHILDR_CH1_OPERATION for e in effects):
        deps = brynhildr_ch1_dependencies(effects, getattr(program, "target_schema", None))
        if not deps:
            raise ValueError("Brynhildr chapter I requires its exact top-exile effect")
        return deps
    if any(isinstance(e, Mapping) and BRYNHILDR_HASTE_FIELD in e for e in effects):
        deps = brynhildr_ch23_dependencies(effects, getattr(program, "target_schema", None))
        if not deps:
            raise ValueError("Brynhildr chapter II/III requires its exact next-creature haste schedule")
        return deps
    return ()


__all__ = [
    "BRYNHILDR_CH1_CAPABILITY",
    "BRYNHILDR_CH1_MECHANIC",
    "BRYNHILDR_CH1_OPERATION",
    "BRYNHILDR_CH1_TEMPLATE",
    "BRYNHILDR_CH23_CAPABILITY",
    "BRYNHILDR_CH23_MECHANIC",
    "BRYNHILDR_CH23_TEMPLATE",
    "BRYNHILDR_HASTE_FIELD",
    "BRYNHILDR_HASTE_OPERATION",
    "BRYNHILDR_LORE_PLAY_ANNOTATION",
    "apply_brynhildr_exile_top",
    "apply_next_creature_cast_haste",
    "bind_next_creature_cast_haste_occurrence",
    "brynhildr_ch1_dependencies",
    "brynhildr_ch1_effect",
    "brynhildr_ch23_dependencies",
    "brynhildr_ch23_effect",
    "brynhildr_chapter_template",
    "brynhildr_lore_play_permission",
    "grant_resolved_creature_haste",
    "next_creature_cast_haste_matches",
    "schedule_next_creature_cast_haste",
    "summon_brynhildr_program_dependencies",
    "validate_next_creature_cast_haste_trigger",
]
