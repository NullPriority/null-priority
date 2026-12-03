from __future__ import annotations

"""Closed resolved grants of printed-price Flashback to graveyard cards."""

from collections.abc import Mapping

from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..flashback import FLASHBACK_CAPABILITY_ID
from ..replacement.immutable import FrozenMap, thaw_value
from ..temporary_graveyard_escape import ResolvedGraveyardEscape
from .effect_shape_walkers import nested_effect_operations
from .graveyard_card_targets import targeted_graveyard_cast_schema
from .target_graveyard_escape import (
    commit_temporary_graveyard_grant, resolving_graveyard_grant_source, resolving_graveyard_grant_target,
)


GRAVEYARD_FLASHBACK_OPERATION = "grant_target_graveyard_flashback"
GRAVEYARD_FLASHBACK_CAPABILITY = "casting.flashback.target_graveyard_until_cleanup"
GRAVEYARD_FLASHBACK_MECHANIC = "target-graveyard-flashback-until-cleanup"
GRAVEYARD_FLASHBACK_STATS_FIELD = "target_graveyard_flashback_grants"
TARGET_SCHEMA = FrozenMap(targeted_graveyard_cast_schema("you"))
INSTRUCTION = FrozenMap({"op": GRAVEYARD_FLASHBACK_OPERATION, "schema_version": 1, "card": "$target.0"})
DEPENDENCIES = (GRAVEYARD_FLASHBACK_CAPABILITY, FLASHBACK_CAPABILITY_ID, "target.revalidate_resolution")
GRAVEYARD_FLASHBACK_SET_OPERATION = "grant_graveyard_spell_set_flashback"
GRAVEYARD_FLASHBACK_SET_CAPABILITY = "casting.flashback.graveyard_spell_set_until_cleanup"
GRAVEYARD_FLASHBACK_SET_MECHANIC = "graveyard-spell-set-flashback-until-cleanup"
GRAVEYARD_FLASHBACK_SET_INSTRUCTION = FrozenMap({
    "op": GRAVEYARD_FLASHBACK_SET_OPERATION, "schema_version": 1,
})
GRAVEYARD_FLASHBACK_SET_DEPENDENCIES = (
    GRAVEYARD_FLASHBACK_SET_CAPABILITY, FLASHBACK_CAPABILITY_ID,
)
_SOURCE_COMBAT_DAMAGE_TO_PLAYER = FrozenMap({"all": [
    {"field": "target_kind", "op": "eq", "value": "player"},
    {"field": "combat", "op": "truthy", "value": True},
    {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
]})
_SPELL_KINDS = {"spell", "spell_copy"}
_TRIGGER_KINDS = {"triggered_ability", "triggered_ability_copy"}


def validate_target_graveyard_flashback_effect(effect, *, resolved=False):
    values = dict(effect)
    expected = INSTRUCTION
    if resolved:
        values = {key: value for key, value in values.items() if key not in {"reason", "_runtime_source"}}
        target = values.get("card")
        if type(target) is not str or not target or target.startswith("$"):
            raise ValueError("Temporary Flashback requires its revalidated graveyard card")
        expected = FrozenMap({**INSTRUCTION, "card": target})
    if FrozenMap(values) != expected or type(values.get("schema_version")) is not int:
        raise ValueError("Temporary Flashback requires its exact printed-price grant")


def target_graveyard_flashback_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (len(effects) != 1 or GRAVEYARD_FLASHBACK_MECHANIC not in mechanic_ids
            or not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
            or FrozenMap(target_schema) != TARGET_SCHEMA):
        return ()
    try:
        validate_target_graveyard_flashback_effect(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def _attached_flashback_trigger(program):
    from ..ability_fragments import GrantedTriggeredAbilitySpec, ability_fragment_from_dict
    from ..semantic_runtime.attached_continuous import AttachedFixedCharacteristicsHandler

    if (program.effects or (program.event, program.active_zone) != ("characteristics.evaluate", "battlefield")
            or not program.ability_id.startswith("static:") or len(program.handlers) != 1
            or program.cost_schema is not None or program.target_schema is not None
            or program.event_condition is not None or program.trigger_limit is not None
            or program.provenance.get("template_id") != "continuous-attached-fixed-characteristics-granted-ability-v1"
            or "attached_typed_ability_grant" not in program.coverage):
        return None
    descriptor, = program.handlers
    handler = AttachedFixedCharacteristicsHandler()
    if descriptor.get("handler_id") != handler.handler_id:
        return None
    node = handler.validate(thaw_value(FrozenMap(descriptor)))
    if node.subject_types_all != ("creature",) or len(node.add_ability_fragments) != 1:
        return None
    fragment = ability_fragment_from_dict(node.add_ability_fragments[0])
    expected_id = "trigger:" + program.ability_id.removeprefix("static:") + ":granted"
    if (isinstance(fragment, GrantedTriggeredAbilitySpec) and fragment.schema_version == 1
            and fragment.event == "damage.dealt.self" and fragment.ability_id == expected_id
            and fragment.semantic_key == f"{program.oracle_id}:{expected_id}"):
        return fragment
    return None


def validate_attached_flashback_trigger(program, lookup):
    if GRAVEYARD_FLASHBACK_CAPABILITY not in program.capability_dependencies:
        return
    fragment = _attached_flashback_trigger(program)
    if fragment is None:
        return
    child = lookup(fragment.semantic_key)
    if (child is None or child.ability_id != fragment.ability_id or child.oracle_id != program.oracle_id
            or child.event != fragment.event or child.provenance.get("granted_only") is not True
            or "granted_triggered_ability" not in child.coverage
            or child.provenance.get("face_id") != program.provenance.get("face_id")
            or child.provenance.get("source_span") != program.provenance.get("source_span")
            or GRAVEYARD_FLASHBACK_OPERATION not in nested_effect_operations(child.effects)
            or not is_closed_target_graveyard_flashback_program(child)):
        raise ValueError("Attached Flashback requires its matching granted combat trigger")


def _own_subtype_cast_flashback(program) -> str | None:
    if (program.event, program.active_zone) != ("spell.cast", "battlefield"):
        return None

    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..compiler.spell_cast_predicates import (
        FixedSpellCastCharacteristicKind, FixedSpellCastCharacteristicQuery,
        FixedSpellCastCharacteristicTerm, FixedSpellCastController, FixedSpellCastSubject,
    )
    from ..creature_subtypes import canonical_creature_subtype

    condition = program.event_condition or {}
    terms = condition.get("all")
    if (not isinstance(terms, (list, tuple)) or len(terms) != 2 or not isinstance(terms[1], Mapping)
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or "intervening_condition" in program.coverage):
        return None
    values = terms[1].get("value")
    if not isinstance(values, (list, tuple)) or len(values) != 1:
        return None
    subtype = canonical_creature_subtype(values[0])
    if subtype is None:
        return None
    subject = FixedSpellCastSubject(
        FixedSpellCastController.SOURCE,
        characteristic_query=FixedSpellCastCharacteristicQuery((
            FixedSpellCastCharacteristicTerm(FixedSpellCastCharacteristicKind.SUBTYPE, subtype),
        )),
    )
    return subtype if FrozenMap(condition) == FrozenMap(subject.event_condition) else None


def _validate_cast_flashback_occurrence(item, program, subtype: str) -> None:
    from .spell_cast_events import SpellCastEvent

    context = item.context
    version = context.get("schema_version")
    types, subtypes = context.get("types"), context.get("subtypes")
    if (type(version) is not int or version < 2
            or not isinstance(types, (list, tuple)) or not isinstance(subtypes, (list, tuple))):
        raise ValueError("Temporary Flashback requires a cast occurrence with typed characteristics")
    # Read the stable public portion of the committed cast. Newer cast events
    # add fields that are immaterial to this subscription and its grant.
    cast = SpellCastEvent(
        card_ref=context.get("card"), object_id=context.get("object_id"),
        logical_object_id=context.get("logical_object_id"), controller=context.get("controller"),
        origin=context.get("from"), stack_ref=context.get("stack"), types=tuple(types),
        subtypes=tuple(subtypes),
    )
    copied_from = context.get("copied_from_stack")
    copied = type(copied_from) is str and bool(copied_from) and copied_from != item.ref
    if (context.get("event") != "spell.cast" or context.get("to") != "stack"
            or context.get("player") != cast.controller or subtype not in cast.subtypes
            or FrozenMap(context.get("intervening_condition") or {}) != FrozenMap(program.event_condition)
            or (cast.controller != item.controller and not copied)):
        raise ValueError("Temporary Flashback lost its committed own subtype cast occurrence")


def target_graveyard_flashback_runtime_dependencies(program):
    if GRAVEYARD_FLASHBACK_OPERATION not in nested_effect_operations(program.effects):
        if (GRAVEYARD_FLASHBACK_CAPABILITY not in program.capability_dependencies
                or _attached_flashback_trigger(program) is not None):
            return ()
    required = target_graveyard_flashback_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    spell = ((program.event, program.active_zone) == ("resolve", "stack")
             and program.event_condition is None and program.ability_id.startswith("spell:"))
    entry = program.event == "permanent.enter.self" and program.event_condition is None
    combat = (program.event == "damage.dealt.self"
              and FrozenMap(program.event_condition or {}) == _SOURCE_COMBAT_DAMAGE_TO_PLAYER)
    cast_subtype = _own_subtype_cast_flashback(program)
    trigger = program.active_zone == "battlefield" and (entry or combat or cast_subtype is not None)
    if not required or program.handlers or program.cost_schema is not None or not (spell or trigger):
        raise ValueError("Temporary Flashback requires its unpriced spell, original self-entry, sealed combat damage effect, or closed own subtype cast")
    if cast_subtype is not None:
        return (*required, "trigger.event.normalized_spell_cast", "trigger.placement.apnap", "trigger.effect.fixed_event")
    return required


def is_closed_target_graveyard_flashback_program(program):
    try:
        required = target_graveyard_flashback_runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def apply_target_graveyard_flashback(host, effect, *, actor, operation, reason):
    try:
        validate_target_graveyard_flashback_effect(effect, resolved=True)
        source, item, target = resolving_graveyard_grant_target(
            host, effect, actor=actor, kinds=_SPELL_KINDS | _TRIGGER_KINDS,
        )
        program = host.semantics.get(item.semantic_key)
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or not is_closed_target_graveyard_flashback_program(program)):
            raise ValueError("Temporary Flashback requires its admitted resolving spell or trigger")
        if (item.kind in _SPELL_KINDS) != (program.event == "resolve"):
            raise ValueError("Temporary Flashback lost its original spell or trigger kind")
        if (cast_subtype := _own_subtype_cast_flashback(program)) is not None:
            _validate_cast_flashback_occurrence(item, program, cast_subtype)
        types, _, _ = host._type_parts(str(host._effective_card_data(target).get("type_line") or ""))
        if not {"instant", "sorcery"}.intersection(types):
            raise ValueError("The resolved Flashback target must still be an instant or sorcery card")
        grant = ResolvedGraveyardEscape(
            source, ContinuousObjectIdentity(target.object_id, target.logical_object_id), program.key,
            host.state.turn_sequence,
        )
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    commit_temporary_graveyard_grant(host, actor, grant, field=GRAVEYARD_FLASHBACK_STATS_FIELD)
    host._log(
        actor, "permission.temporary_graveyard_flashback", f"Granted Flashback to {target.ref} until end of turn.",
        {"card": target.ref, "source": source.stack_ref}, changed_objects=[target.object_id], changed_players=[actor],
    )
    return target.ref



def validate_graveyard_flashback_set_effect(effect, *, resolved=False):
    values = ({key: value for key, value in effect.items() if key not in {"reason", "_runtime_source"}}
              if resolved else effect)
    if type(values.get("schema_version")) is not int or FrozenMap(values) != GRAVEYARD_FLASHBACK_SET_INSTRUCTION:
        raise ValueError("The Flashback set grant requires its complete printed-price instruction")


def graveyard_flashback_set_node_capabilities(*, effects, target_schema, mechanic_ids):
    if len(effects) != 1 or target_schema is not None or GRAVEYARD_FLASHBACK_SET_MECHANIC not in mechanic_ids:
        return ()
    try:
        validate_graveyard_flashback_set_effect(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    return GRAVEYARD_FLASHBACK_SET_DEPENDENCIES


def _raw_flashback_mode_ids(schema):
    modes = schema.get("modes") if isinstance(schema, Mapping) else None
    if not isinstance(modes, Mapping):
        return ()
    return tuple(mode for mode, definition in modes.items() if isinstance(definition, Mapping)
                 and GRAVEYARD_FLASHBACK_SET_OPERATION in nested_effect_operations(definition.get("effects", ())))


def _flashback_set_modal_dependencies(program, mode_ids):
    from .modal_node_capabilities import modal_schema_runtime_dependencies
    from .modal_selection import commander_cast_mode_limit_matches

    schema = program.target_schema
    if (program.effects or len(mode_ids) != 1 or not commander_cast_mode_limit_matches(schema)
            or any(definition.get("groups") for definition in schema["modes"].values())):
        return ()
    definition = schema["modes"][mode_ids[0]]
    required = graveyard_flashback_set_node_capabilities(
        effects=definition["effects"], target_schema=None, mechanic_ids=definition["mechanics"],
    )
    return required if required and set(required) <= set(modal_schema_runtime_dependencies(schema)) else ()


def _flashback_set_has_declared_attack_frame(program):
    return (
        (program.event, program.active_zone) == ("creature.attacks", "battlefield")
        and program.ability_id.startswith("trigger:")
        and program.target_schema is None
        and program.destination is None
        and program.provenance.get("granted_only") is not True
        and program.event_condition == {"field": "card", "op": "eq", "value": "$source.ref"}
    )


def graveyard_flashback_set_runtime_dependencies(program):
    mode_ids = _raw_flashback_mode_ids(program.target_schema)
    if (not mode_ids and GRAVEYARD_FLASHBACK_SET_OPERATION not in nested_effect_operations(program.effects)
            and GRAVEYARD_FLASHBACK_SET_CAPABILITY not in program.capability_dependencies):
        return ()
    required = (_flashback_set_modal_dependencies(program, mode_ids) if mode_ids
                else graveyard_flashback_set_node_capabilities(
                    effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
                ))
    spell = ((program.event, program.active_zone) == ("resolve", "stack")
             and program.ability_id.startswith("spell:") and program.event_condition is None)
    attack = _flashback_set_has_declared_attack_frame(program)
    if (not required or not (spell or attack) or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None):
        raise ValueError("The Flashback set grant requires its exact untargeted resolving spell or self-attack trigger")
    if attack:
        return (*required, "trigger.effect.fixed_event", "trigger.event.normalized_self_attack", "trigger.placement.apnap")
    return required


def is_closed_graveyard_flashback_set_program(program):
    try:
        required = graveyard_flashback_set_runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def _validate_flashback_set_attack_source(state, item, source):
    from ..attack_transition_model import AttackTransitionEvent

    context = item.context
    transition = AttackTransitionEvent.from_dict(context.get("attack_transition"))
    if (context.get("event") != "creature.attacks" or context.get("card") != source.card_ref
            or context.get("event_id") != transition.transition_id or transition.turn_sequence != state.turn_sequence
            or not any(row.attacker_object_id == source.object_id for row in transition.assignments)
            or not any(
                (row.object_id, row.logical_object_id, row.reference)
                == (source.object_id, source.logical_object_id, source.card_ref)
                for row in transition.participants
            )):
        raise ValueError("The Flashback set grant lost its original declared attacker")


def apply_graveyard_flashback_set(host, effect, *, actor, operation, reason):
    try:
        validate_graveyard_flashback_set_effect(effect, resolved=True)
        source, item = resolving_graveyard_grant_source(host, effect, actor=actor, kinds=_SPELL_KINDS | _TRIGGER_KINDS)
        program = host.semantics.get(item.semantic_key)
        if (item.targets or program is None or not host.semantic_program_is_current_trusted(program)
                or not is_closed_graveyard_flashback_set_program(program)):
            raise ValueError("The Flashback set grant requires its admitted untargeted resolving program")
        if (item.kind in _SPELL_KINDS) != (program.event == "resolve"):
            raise ValueError("The Flashback set grant lost its original spell or self-attack trigger kind")
        if item.kind in _TRIGGER_KINDS:
            _validate_flashback_set_attack_source(host.state, item, source)
        mode_ids = _raw_flashback_mode_ids(program.target_schema)
        if mode_ids and not set(mode_ids).intersection(item.modes):
            raise ValueError("The announced modes do not include the Flashback set grant")
        cards = tuple(
            host.state.cards[object_id] for object_id in host.state.players[actor].zones["graveyard"]
        )
        affected = tuple(
            card for card in cards if card.is_card_object and {"instant", "sorcery"}.intersection(
                host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))[0]
            )
        )
        grants = tuple(ResolvedGraveyardEscape(
            source, ContinuousObjectIdentity(card.object_id, card.logical_object_id), program.key,
            host.state.turn_sequence,
        ) for card in affected)
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    for grant in grants:
        commit_temporary_graveyard_grant(host, actor, grant, field=GRAVEYARD_FLASHBACK_STATS_FIELD)
    refs = [card.ref for card in affected]
    if refs:
        host._log(actor, "permission.temporary_graveyard_flashback",
                  "Granted Flashback to the current instant and sorcery cards until end of turn.",
                  {"cards": refs, "source": source.stack_ref},
                  changed_objects=[card.object_id for card in affected], changed_players=[actor])
    return refs
