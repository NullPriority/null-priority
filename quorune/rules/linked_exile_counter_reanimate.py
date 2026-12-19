"""CR 607.2a linked pair: combat graveyard exile -> +1/+1 counter reanimation with finality counter, haste, and delayed end-step sacrifice."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_effect_model import ContinuousObjectIdentity
from ..continuous_effect_state import ResolutionEffectSource
from ..entry_counter_model import EffectEntryCounter
from ..errors import GameRuleError
from ..linked_ability_exile_state import card_has_current_exile_link, record_linked_ability_exile
from ..linked_exile_return_model import ExiledObjectIdentity
from ..replacement.immutable import FrozenMap, thaw_value
from ..selection.target_query import target_identity_matches_snapshot
from ..zone_transitions import ZoneTransitionOwner
from .effect_shape_walkers import nested_effects
from .finality_counters import FINALITY_COUNTER_CAPABILITY
from .reanimation_followup import (
    BattlefieldEntryFollowup,
    REANIMATION_FOLLOWUP_CAPABILITY,
    commit_battlefield_entry_followup,
)


EXILE_FIELD = "linked_combat_graveyard_exile"
REANIMATE_FIELD = "counter_put_linked_exile_reanimate"
CHOICE_FIELD = "linked_exile_reanimate_choice"
CHOICE_CANDIDATES = "linked_exile_reanimate_candidates"
COMMIT_FIELD = "linked_exile_reanimate_commit"
EXILE_TEMPLATE = "beginning-combat-linked-graveyard-exile-v1"
REANIMATE_TEMPLATE = "counter-put-linked-exile-reanimate-finality-haste-sac-v1"
ABILITY_PAIR = "linked-combat-graveyard-exile-reanimate"

EXILE_EVENT = "step.begin"
EXILE_CONDITION = {
    "all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "step", "op": "eq", "value": "beginning_combat"},
    ]
}
EXILE_TARGET_SCHEMA = {
    "zones": ["graveyard"],
    "categories": ["card"],
    "owner_relation": "any",
    "up_to": 1,
}

REANIMATE_EVENT = "counter.put"
REANIMATE_CONDITION = {
    "all": [
        {"field": "counter", "op": "eq", "value": "+1/+1"},
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": "amount", "op": "gte", "value": 1},
    ]
}

EXILE_DEPENDENCIES = (
    "card.exile.public_graveyard",
    "zone.exile.linked_ability_pair",
    "target.revalidate_resolution",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)
REANIMATE_DEPENDENCIES = (
    "zone.exile.linked_ability_pair",
    REANIMATION_FOLLOWUP_CAPABILITY,
    "counter.placement.quantity_replacement",
    FINALITY_COUNTER_CAPABILITY,
    "trigger.event.normalized_counter_placement",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)

_FOLLOWUP = BattlefieldEntryFollowup("zone_object", "sacrifice", "next")


def exile_instruction() -> dict:
    return {"op": "choose_objects", EXILE_FIELD: 1}


def reanimate_instruction() -> dict:
    return {"op": "choose_objects", REANIMATE_FIELD: 1}


def program_dependencies(program) -> tuple[str, ...]:
    effects = tuple(nested_effects((program.effects, program.handlers)))
    has_exile = any(EXILE_FIELD in eff for eff in effects)
    has_reanimate = any(REANIMATE_FIELD in eff for eff in effects)
    if not has_exile and not has_reanimate:
        return ()
    if has_exile and has_reanimate:
        raise ValueError("Linked exile and reanimation must live in separate paired abilities")
    if has_exile:
        if (
            (program.event, program.active_zone) != (EXILE_EVENT, "battlefield")
            or thaw_value(FrozenMap(program.event_condition or {})) != EXILE_CONDITION
            or thaw_value(FrozenMap(program.target_schema or {})) != EXILE_TARGET_SCHEMA
            or not isinstance(program.ability_id, str)
            or not program.ability_id.startswith("trigger:")
            or program.handlers
            or program.trigger_limit is not None
            or program.cost_schema is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or tuple(thaw_value(FrozenMap(eff)) for eff in program.effects) != (exile_instruction(),)
        ):
            raise ValueError("Linked combat graveyard exile requires its exact up-to-one trigger")
        return EXILE_DEPENDENCIES
    if (
        (program.event, program.active_zone) != (REANIMATE_EVENT, "battlefield")
        or thaw_value(FrozenMap(program.event_condition or {})) != REANIMATE_CONDITION
        or not isinstance(program.ability_id, str)
        or not program.ability_id.startswith("trigger:")
        or program.handlers
        or program.trigger_limit is not None
        or program.target_schema is not None
        or program.cost_schema is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or tuple(thaw_value(FrozenMap(eff)) for eff in program.effects) != (reanimate_instruction(),)
    ):
        raise ValueError("Linked counter-put reanimation requires its exact untargeted counter.put trigger")
    return REANIMATE_DEPENDENCIES


def bind_linked_combat_graveyard_exile(host, item, effects) -> list[dict] | None:
    if not any(EXILE_FIELD in eff for eff in nested_effects(effects)):
        return None
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    try:
        required = program_dependencies(program) if program is not None else ()
        if (
            not required
            or not set(required).issubset(program.capability_dependencies)
            or not host.semantic_program_is_current_trusted(program)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("event") != EXILE_EVENT
            or item.context.get("step") != "beginning_combat"
            or len(item.targets) > 1
            or tuple(thaw_value(FrozenMap(eff)) for eff in effects) != (exile_instruction(),)
        ):
            raise ValueError("Linked combat graveyard exile lost its original ability or combat-step event")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    if not item.targets or item.targets[0] is None:
        return []
    ref = item.targets[0]
    snapshot = (item.context.get("target_snapshots") or {}).get(ref, {})
    if not target_identity_matches_snapshot(host, ref, snapshot):
        return []
    target_id = snapshot.get("object_id")
    card = host.state.cards.get(target_id) if isinstance(target_id, str) else None
    if card is None or card.zone != "graveyard":
        return []

    moved = ZoneTransitionOwner(host).move_card(
        card.object_id,
        "exile",
        reason=f"{item.label or 'Emperor of Bones'} exiles card from graveyard",
        log=True,
    )
    source_oid = item.source_object_id
    source_logical = item.context.get("source_logical_object_id")
    if (
        moved is not None
        and moved.zone == "exile"
        and isinstance(source_oid, str)
        and source_oid
        and isinstance(source_logical, str)
        and source_logical
    ):
        record_linked_ability_exile(
            host,
            source=ContinuousObjectIdentity(source_oid, source_logical),
            ability_pair=ABILITY_PAIR,
            objects=(ExiledObjectIdentity(moved.object_id, moved.ref, moved.logical_object_id),),
        )
    return []


def bind_counter_put_linked_exile_reanimate(host, item, effects) -> list[dict] | None:
    if not any(REANIMATE_FIELD in eff for eff in nested_effects(effects)):
        return None
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    try:
        required = program_dependencies(program) if program is not None else ()
        amount = item.context.get("amount")
        if (
            not required
            or not set(required).issubset(program.capability_dependencies)
            or not host.semantic_program_is_current_trusted(program)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.targets
            or item.context.get("event") != REANIMATE_EVENT
            or item.context.get("counter") != "+1/+1"
            or type(amount) is not int
            or amount < 1
            or item.controller not in host.state.players
            or tuple(thaw_value(FrozenMap(eff)) for eff in effects) != (reanimate_instruction(),)
        ):
            raise ValueError("Linked counter-put reanimation lost its original ability or committed counter.put event")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    source_oid = item.source_object_id
    source_logical = item.context.get("source_logical_object_id")
    if not isinstance(source_logical, str) or not source_logical:
        source_card = host.state.cards.get(source_oid) if source_oid else None
        source_logical = source_card.logical_object_id if source_card is not None else None
    if not source_logical:
        return []

    candidates = []
    for card in host.state.cards.values():
        if card.zone != "exile" or card.face_down or card.is_token or card.is_spell_copy:
            continue
        if not card_has_current_exile_link(card, source_incarnation=source_logical, ability_pair=ABILITY_PAIR):
            continue
        types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
        if "creature" in types:
            candidates.append(card)
    if not candidates:
        return []
    candidates.sort(key=lambda c: c.ref)
    if len(candidates) == 1:
        _reanimate_linked_creature(
            host,
            actor=item.controller,
            stack_ref=item.ref,
            label=item.label or "Emperor of Bones",
            chosen=candidates[0],
            source_oid=source_oid,
            source_logical=source_logical,
        )
        return []
    return [{
        "op": "choose_objects",
        CHOICE_FIELD: 1,
        CHOICE_CANDIDATES: {c.ref: [c.object_id, c.logical_object_id] for c in candidates},
        "source_object_id": source_oid,
        "source_logical_object_id": source_logical,
        "stack_ref": item.ref,
        "label": item.label or "Emperor of Bones",
    }]


def _reanimate_linked_creature(host, *, actor, stack_ref, label, chosen, source_oid, source_logical):
    previous_zcc = chosen.zone_change_counter
    entry_counters = (EffectEntryCounter("finality", 1, actor, stack_ref, "122.6a"),)
    ZoneTransitionOwner(host).move_cards_simultaneously(
        [(chosen.object_id, "battlefield")],
        reason=f"{label} puts linked exiled creature onto battlefield",
        destination_controllers={chosen.object_id: actor},
        putting_players={chosen.object_id: actor},
        effect_entry_counters={chosen.object_id: entry_counters},
    )
    entered = host.state.cards.get(chosen.object_id)
    source_card = host.state.cards.get(source_oid) if isinstance(source_oid, str) else None
    source_ref = ResolutionEffectSource(
        stack_ref=stack_ref,
        object_id=source_oid if isinstance(source_oid, str) and source_oid and source_logical else None,
        logical_object_id=source_logical if isinstance(source_oid, str) and source_oid and source_logical else None,
        card_ref=source_card.ref if source_card is not None else None,
    )
    commit_battlefield_entry_followup(
        host,
        entered,
        previous_zone_counter=previous_zcc,
        actor=actor,
        source=source_ref,
        followup=_FOLLOWUP,
    )
    return entered


def apply_linked_exile_reanimate(host, effect, *, actor, reason):
    oid = effect.get("object_id")
    loid = effect.get("logical_object_id")
    source_oid = effect.get("source_object_id")
    source_logical = effect.get("source_logical_object_id")
    stack_ref = effect.get("stack_ref")
    label = str(effect.get("label") or reason or "Emperor of Bones")
    if (
        type(oid) is not str or not oid
        or type(loid) is not str or not loid
        or type(source_logical) is not str or not source_logical
        or type(stack_ref) is not str or not stack_ref
    ):
        raise GameRuleError("Linked exile reanimation lost its chosen card identity")
    card = host.state.cards.get(oid)
    if (
        card is None
        or card.zone != "exile"
        or card.logical_object_id != loid
        or card.face_down or card.is_token or card.is_spell_copy
        or not card_has_current_exile_link(card, source_incarnation=source_logical, ability_pair=ABILITY_PAIR)
    ):
        raise GameRuleError("The chosen linked exiled creature is no longer available")
    types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    if "creature" not in types:
        raise GameRuleError("The chosen linked exiled card is not a creature")
    return _reanimate_linked_creature(
        host, actor=actor, stack_ref=stack_ref, label=label,
        chosen=card, source_oid=source_oid, source_logical=source_logical,
    )
