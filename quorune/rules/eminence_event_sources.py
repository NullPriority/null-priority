"""One printed intervening trigger with disjoint command and battlefield subscriptions."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_batch_model import ATTACK_BATCH_CONDITION, QualifiedAttackBatchSpec, QUALIFIED_ATTACK_BATCH_CAPABILITY
from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
    FixedPublicStateConditionKind, FixedPublicStateConditionSpec,
)
from ..errors import GameRuleError
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import immutable_fingerprint

CAST = "spell.cast"
ATTACK = "creature.attacks"
ZONES = ("battlefield", "command")
CAPABILITY = "trigger.event.eminence_source_present"
TEMPLATE = "command-or-battlefield-intervening-trigger-v1"
MECHANIC = "command-or-battlefield-intervening-trigger"


def dependencies(event):
    common = (CAPABILITY, "trigger.placement.apnap", "trigger.condition.fixed_public_state",
              "trigger.effect.fixed_event")
    if event == CAST:
        return (*common, "trigger.event.normalized_spell_cast", "token.creation.fixed_definition")
    if event == ATTACK:
        return (*common, "trigger.event.normalized_public_action", QUALIFIED_ATTACK_BATCH_CAPABILITY,
                "zone.draw.library_to_hand", "choice.affected_player.fixed_controller_discard",
                "choice.affected_player.fixed_discard", "zone.change.destination_replacement")
    raise ValueError("Unsupported dual-zone trigger occurrence")


def mechanics(event):
    shared = (MECHANIC, "cr-603-handling-triggered-abilities", "fixed-typed-event-effect-trigger")
    if event == CAST:
        return (*shared, "trigger-event-normalized-spell-cast", "cr-111-tokens")
    return (*shared, "trigger-event-normalized-public-action", "cr-121-drawing-a-card", "cr-402-hand",
            "fixed-controller-card-discard", "fixed-affected-player-discard")


def coverage(event):
    return (CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
            *(("one_or_more_event_batch",) if event == ATTACK else ()))


def condition(event, zone):
    present = FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY, schema_version=2,
        predicate=ObjectQuerySpec(zones=(zone,)),
    )
    occurrence = [{"field": "controller", "op": "eq", "value": "$source.controller"}]
    if event == CAST:
        occurrence.extend([
            {"field": "object_id", "op": "ne", "value": "$source.object_id"},
            {"field": "subtypes", "op": "contains_any", "value": ["vampire"]},
        ])
    else:
        knights = QualifiedAttackBatchSpec(ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",), subtypes_all=("knight",),
        ))
        occurrence.append({"field": ATTACK_BATCH_CONDITION, "op": "gte", "value": 1,
                           "attack_batch": knights.to_dict()})
    return {"all": [
        {"all": occurrence},
        {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, "op": "truthy",
         "value": True, "condition": present.to_dict()},
    ]}


def effects(event):
    if event == CAST:
        from ..fixed_token_production import fixed_creature_token_characteristics, fixed_ordinary_token_name

        return ({"op": "create_token", "controller": "$controller", "quantity": 1,
                 "name": fixed_ordinary_token_name("Vampire"),
                 "characteristics": fixed_creature_token_characteristics(("Creature",), "Vampire", ["B"], "1", "1")},)
    from ..compiler.affected_player_discard_templates import AffectedPlayerDiscardSubject, FixedAffectedPlayerDiscardTemplate

    discard = FixedAffectedPlayerDiscardTemplate(AffectedPlayerDiscardSubject.CONTROLLER, 1)
    return ({"op": "draw", "player": "$controller", "count": 1, "private": True}, *discard.effects)


def runtime_dependencies(program):
    provenance = getattr(program, "provenance", None) or {}
    marked = provenance.get("template_id") == TEMPLATE
    if not (marked or CAPABILITY in getattr(program, "capability_dependencies", ())
            or MECHANIC in getattr(program, "coverage", ())):
        return ()
    event, zone = program.event, program.active_zone
    required = dependencies(event)
    if (not marked or zone not in ZONES or provenance.get("granted_only")
            or not program.ability_id.startswith("trigger:")
            or not program.ability_id.endswith(f":active-zone:{zone}")
            or program.target_schema is not None or program.cost_schema is not None
            or program.trigger_limit is not None or program.handlers
            or not set((*mechanics(event), *coverage(event))) <= set(program.coverage)
            or ("one_or_more_event_batch" in program.coverage) != (event == ATTACK)
            or immutable_fingerprint(program.event_condition) != immutable_fingerprint(condition(event, zone))
            or immutable_fingerprint(program.effects) != immutable_fingerprint(effects(event))):
        raise ValueError("Changed command or battlefield subscription, condition or result")
    return required


def pair_blockers(abilities):
    """Each source line must supply exactly its two views, even if one is never played."""
    groups = {}
    for program in abilities:
        try:
            if not runtime_dependencies(program):
                continue
            source = program.provenance["source_span"]
            prefix = program.ability_id.rsplit(":active-zone:", 1)[0]
            identity = (prefix, immutable_fingerprint(source), program.event)
            groups.setdefault(identity, []).append(program.active_zone)
        except (ValueError, TypeError, KeyError):
            return {"invalid_eminence_event_source"}
    if any(sorted(zones) != sorted(ZONES) for zones in groups.values()):
        return {"incomplete_eminence_event_sources"}
    return set()


def _eligible(source, zone):
    if source.zone != zone or source.face_down or source.phased_out:
        return False
    if zone == "command":
        return source.object_kind == "card" and source.is_commander and source.controller == source.owner
    return zone == "battlefield"


def command_attack_sources(host):
    """Only add registered command observers to individual declared-attack discovery."""
    if not any(program.active_zone == "command" and CAPABILITY in program.capability_dependencies
               for program in host.semantics.programs_for_event(ATTACK)):
        return ()
    return tuple(
        card for card in host._semantic_event_sources(zones={"command"})
        if _eligible(card, "command")
        and any(program.event == ATTACK and CAPABILITY in program.capability_dependencies
                for program in host.semantics.programs_for_oracle(card.oracle_id, active_zone="command"))
    )


def matches_occurrence(host, source, program, context):
    """Check issuance facts only. The ordinary condition evaluator selects subtype and controller."""
    if not _eligible(source, program.active_zone):
        return False
    if program.event == CAST:
        from .spell_cast_events import SpellCastEvent, _cast_stack_entry

        cast = SpellCastEvent.from_context(context)
        if cast.controller != source.controller or cast.object_id == source.object_id or "vampire" not in cast.subtypes:
            return False
        _cast_stack_entry(host, cast, rule="Other subtype spell")
        return True
    return program.event == ATTACK and "attack_transition" in context


def recheck(host, program, *, context, controller, source_object_id):
    """CR 603.4 checks the original object. Never reacquire a same-name card or retest the cast."""
    if (not source_object_id or context.get("event") != program.event
            or context.get("source_zone") != program.active_zone
            or context.get("intervening_condition_controller") != controller
            or not context.get("source_logical_object_id")):
        raise GameRuleError("Lost original dual-zone trigger occurrence")
    source = host.state.cards.get(source_object_id)
    if source is None or source.logical_object_id != context["source_logical_object_id"]:
        return False
    return source.zone == program.active_zone and not source.phased_out
