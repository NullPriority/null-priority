"""Pin graveyard departures to their original source and linked return ability."""

from ..continuous_effect_model import ContinuousObjectIdentity
from ..entry_counter_model import EffectEntryCounter
from ..errors import GameRuleError
from ..linked_exile_return_model import ExiledObjectIdentity, validate_linked_ability_binding
from ..replacement.immutable import FrozenMap
from .death_battlefield_return import DEATH_BATTLEFIELD_ARRIVALS, decode_death_battlefield_arrivals
from .dependency_validators import has_plain_battlefield_event, require_exact_trigger_effects
from . import borg_assimilation as borg
from .rdup_5_common import controller_upkeep_condition

FIELD = "linked_death_upkeep_return"
OFFERED = "_linked_death_upkeep_offered"
VERSION = 18
GRAVEYARD_COMBAT_VERSION = 19
GRAVEYARD_ASSIMILATION_VERSION = 20
_GRAVEYARD_EXILES = (GRAVEYARD_COMBAT_VERSION, GRAVEYARD_ASSIMILATION_VERSION)
GRAVEYARD_COMBAT_CAPABILITY = "zone.move.linked_graveyard_combat_creature"
GRAVEYARD_TARGET = {"zones": ["player"], "categories": ["player"], "count": 1}
OPPONENT_GRAVEYARD_TARGET = {**GRAVEYARD_TARGET, "player_relation": "opponent"}
SOURCE_COMBAT_DAMAGE = {"all": [
    {"field": "card", "op": "eq", "value": "$source.ref"},
    {"field": "combat", "op": "eq", "value": True},
    {"field": "target_kind", "op": "eq", "value": "player"},
]}
CAPABILITY = "zone.move.linked_death_upkeep_finality"
COMMON = (CAPABILITY, "zone.exile.linked_ability_pair", "zone.linked_exile_return.fixed",
          "trigger.effect.fixed_event", "trigger.placement.apnap", "zone.change.destination_replacement")
DEATH_DEPENDENCIES = (*COMMON, "trigger.event.normalized_zone_change", "trigger.event.qualified_zone_change")
RETURN_DEPENDENCIES = (*COMMON, "counter.producer.effect_entry", "counter.rule.finality",
                       "counter.placement.quantity_replacement")
DEATH_CONDITION = {"all": [{"field": "controller", "op": "eq", "value": "$source.controller"},
                           {"field": "token", "op": "eq", "value": False}]}
UPKEEP_CONDITION = controller_upkeep_condition()
_RUNTIME_FIELDS = {"_runtime_source", "_replacement_selections"}

GRAVEYARD_EXILE_DEPENDENCIES = (
    GRAVEYARD_COMBAT_CAPABILITY, "zone.exile.linked_ability_pair", "zone.linked_exile_return.fixed",
    "trigger.effect.fixed_event", "trigger.placement.apnap", "trigger.event.normalized_zone_change",
    "target.revalidate_resolution", "zone.change.destination_replacement",
)
ASSIMILATION_EXILE_DEPENDENCIES = (
    borg.ATTACK_CAPABILITY, "zone.exile.linked_ability_pair", "zone.linked_exile_return.fixed",
    "trigger.effect.fixed_event", "trigger.placement.apnap", "trigger.event.normalized_zone_change",
    "target.revalidate_resolution", "zone.change.destination_replacement",
)
COMBAT_RETURN_DEPENDENCIES = (
    GRAVEYARD_COMBAT_CAPABILITY, "zone.exile.linked_ability_pair", "zone.linked_exile_return.fixed",
    "trigger.effect.fixed_event", "trigger.placement.apnap", "trigger.event.normalized_damage",
    "zone.change.destination_replacement",
)


def instruction(pair, phase, *, selected=None, version=VERSION):
    validate_linked_ability_binding(pair)
    if phase not in {"exile", "choose", "enter"}:
        raise ValueError("Linked death upkeep instruction has an unknown phase")
    if (type(version) is not int or version not in (VERSION, *_GRAVEYARD_EXILES)
            or version == GRAVEYARD_ASSIMILATION_VERSION and phase != "exile"):
        raise ValueError("Unsupported linked creature exile and entry version")
    result = {"op": "choose_objects" if phase == "choose" else "linked_exile_return",
              "schema_version": version, FIELD: phase, "binding_id": pair}
    if phase == "exile":
        if version in _GRAVEYARD_EXILES:
            result["player"] = "$target.0"
        else:
            result[DEATH_BATTLEFIELD_ARRIVALS] = "$context." + DEATH_BATTLEFIELD_ARRIVALS
    elif phase == "enter":
        if not isinstance(selected, ExiledObjectIdentity):
            raise ValueError("The upkeep return requires its chosen exile incarnation")
        result["selected"] = selected.to_dict()
    return result


def uses_instruction(program):
    from .effect_shape_walkers import nested_effects

    return (CAPABILITY in program.capability_dependencies
            or getattr(program, "provenance", {}).get("template_id") == borg.EXILE_TEMPLATE
            or any(FIELD in effect for effect in nested_effects((program.effects, program.handlers, program.target_schema))))


def linked_graveyard_combat_pair_blockers(abilities):
    """Require both printed branches to authenticate one source link."""
    pairs = {}
    assimilations = {}
    for ability in abilities:
        template = ability.provenance.get("template_id")
        if (template in (borg.EXILE_TEMPLATE, borg.ATTACK_TEMPLATE)
                or borg.ATTACK_CAPABILITY in ability.capability_dependencies
                or any((FIELD in e and e.get("schema_version") == GRAVEYARD_ASSIMILATION_VERSION)
                       or (e.get("op") == borg.OPERATION and e.get("schema_version") == borg.ATTACK_VERSION)
                       for e in ability.effects)):
            face = (ability.oracle_id, ability.provenance.get("face_id"))
            if not all(type(value) is str and value for value in face):
                return ("runtime_linked_assimilation:invalid source",)
            assimilations.setdefault(face, []).append(ability)
        for effect in ability.effects:
            if FIELD not in effect or effect.get("schema_version") != GRAVEYARD_COMBAT_VERSION:
                continue
            pair = effect.get("binding_id")
            phase = effect.get(FIELD)
            if type(pair) is not str or not pair or phase not in {"exile", "choose"}:
                return ("runtime_linked_graveyard_combat_pair:invalid branch",)
            role = (ability.oracle_id, ability.provenance.get("face_id"), pair)
            pairs.setdefault(role, []).append(phase)
    if any(sorted(phases) != ["choose", "exile"] for phases in pairs.values()):
        return ("runtime_linked_graveyard_combat_pair:incomplete branches",)
    for (_, face), members in assimilations.items():
        try:
            entry, = (a for a in members if a.provenance.get("template_id") == borg.EXILE_TEMPLATE)
            attack, = (a for a in members if a.provenance.get("template_id") == borg.ATTACK_TEMPLATE)
            binding = borg.graveyard_pair(
                face, entry.provenance["source_span"]["line"], attack.provenance["source_span"]["line"],
            )
            if (len(members) != 2 or entry.ability_id == attack.ability_id
                    or entry.provenance.get("source_oracle_hash") != attack.provenance.get("source_oracle_hash")
                    or not set(ASSIMILATION_EXILE_DEPENDENCIES) <= set(entry.capability_dependencies)
                    or not set(borg.ATTACK_DEPENDENCIES) <= set(attack.capability_dependencies)
                    or program_dependencies(entry) != ASSIMILATION_EXILE_DEPENDENCIES
                    or borg.runtime_dependencies(attack) != borg.ATTACK_DEPENDENCIES
                    or any(a.effects[0].get("binding_id") != binding for a in members)):
                raise ValueError("Mismatched linked assimilation roles")
        except (TypeError, ValueError, KeyError):
            return ("runtime_linked_assimilation:missing or mismatched entry and attack",)
    return ()


def program_dependencies(program):
    if not uses_instruction(program):
        return ()
    if len(program.effects) != 1:
        raise ValueError("Linked death upkeep effects require their original printed trigger")
    effect, = program.effects
    phase, pair = effect.get(FIELD), effect.get("binding_id")
    if phase not in {"exile", "choose"} or type(effect.get("schema_version")) is not int:
        raise ValueError("Linked death upkeep requires an exact trigger phase")
    version = effect["schema_version"]
    if version == GRAVEYARD_ASSIMILATION_VERSION or getattr(program, "provenance", {}).get("template_id") == borg.EXILE_TEMPLATE:
        if (version != GRAVEYARD_ASSIMILATION_VERSION or program.provenance.get("template_id") != borg.EXILE_TEMPLATE
                or type((program.target_schema or {}).get("count")) is not int
                or program.event_condition is not None):
            raise ValueError("Opponent graveyard exile lost its original trigger")
        require_exact_trigger_effects(
            program, "permanent.enter.self", None, (instruction(pair, "exile", version=version),),
            "Graveyard assimilation requires one opponent on entry", target_schema=OPPONENT_GRAVEYARD_TARGET,
        )
        return ASSIMILATION_EXILE_DEPENDENCIES
    expected_target = None
    if version == GRAVEYARD_COMBAT_VERSION:
        event, condition, required = (
            ("permanent.enter.self", None, GRAVEYARD_EXILE_DEPENDENCIES) if phase == "exile"
            else ("damage.dealt", SOURCE_COMBAT_DAMAGE, COMBAT_RETURN_DEPENDENCIES)
        )
        expected_target = GRAVEYARD_TARGET if phase == "exile" else None
    else:
        event, condition, required = (("creature.dies", DEATH_CONDITION, DEATH_DEPENDENCIES) if phase == "exile"
                                      else ("step.begin", UPKEEP_CONDITION, RETURN_DEPENDENCIES))
    if (FrozenMap(effect) != FrozenMap(instruction(pair, phase, version=version))
            or not has_plain_battlefield_event(program, event, condition)
            or program.target_schema != expected_target):
        raise ValueError("Linked death upkeep lost its exact original event and scope")
    return required


def _source(host, item, actor, pair, phase, *, version=VERSION):
    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor or item.context.get("currently_resolving") is not True):
        raise GameRuleError("Linked death upkeep requires its resolving trigger")
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or tuple(program.effects) != (instruction(pair, phase, version=version),)):
        raise GameRuleError("Linked death upkeep lost the trusted original pair")
    try:
        return ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id"))
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc


def _current_creatures(host, item, actor, pair, *, version=VERSION):
    from ..linked_ability_exile_state import current_linked_ability_exile

    source = _source(host, item, actor, pair, "choose", version=version)
    if version == GRAVEYARD_COMBAT_VERSION:
        if (item.context.get("event") != "damage.dealt" or item.context.get("combat") is not True
                or item.context.get("target_kind") != "player"):
            raise GameRuleError("Linked graveyard creature return requires its actual combat damage to a player")
    elif item.context.get("event") != "step.begin" or item.context.get("step") != "upkeep":
        raise GameRuleError("Linked death return requires the original upkeep trigger")
    for identity in current_linked_ability_exile(host, source=source, ability_pair=pair):
        card = host.state.cards[identity.object_id]
        if not card.face_down and "creature" in host._type_parts(
            str(host._effective_card_data(card).get("type_line") or ""),
        )[0]:
            yield identity


def choice_refs(host, item, actor, effect):
    pair = effect.get("binding_id")
    literal = {key: value for key, value in effect.items() if key != OFFERED}
    version = effect.get("schema_version")
    if FrozenMap(literal) != FrozenMap(instruction(pair, "choose", version=version)):
        raise GameRuleError("Linked creature selection has a malformed instruction")
    return tuple(value.ref for value in _current_creatures(host, item, actor, pair, version=version))


def resolved_instruction(effect):
    phase, pair = effect.get(FIELD), effect.get("binding_id")
    literal = {key: value for key, value in effect.items() if key not in _RUNTIME_FIELDS}
    if type(effect.get("schema_version")) is not int or phase not in {"exile", "enter"}:
        raise ValueError("Linked death upkeep requires a versioned resolved phase")
    version = effect["schema_version"]
    if phase == "exile" and version in _GRAVEYARD_EXILES:
        chosen = effect.get("player")
        if type(chosen) is not str or not chosen:
            raise ValueError("Linked graveyard exile requires its original target player")
        expected = {**instruction(pair, phase, version=version), "player": chosen}
    elif phase == "exile":
        arrivals = decode_death_battlefield_arrivals(effect[DEATH_BATTLEFIELD_ARRIVALS])
        expected = {**instruction(pair, phase, version=version), DEATH_BATTLEFIELD_ARRIVALS: [row.to_dict() for row in arrivals]}
        chosen = arrivals
    else:
        chosen = ExiledObjectIdentity.from_dict(effect.get("selected"))
        expected = instruction(pair, phase, selected=chosen, version=version)
    if FrozenMap(literal) != FrozenMap(expected):
        raise ValueError("Linked death upkeep resolution changed its original committed instruction")
    return phase, pair, chosen


def apply_linked_death_upkeep(host, item, effect, *, actor, reason):
    from ..linked_ability_exile_state import exile_batch_for_linked_ability
    from ..zone_transitions import ZoneTransitionOwner

    try:
        phase, pair, chosen = resolved_instruction(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    replacements = tuple(effect.get("_replacement_selections", ()))
    version = effect["schema_version"]
    if phase == "exile" and version in _GRAVEYARD_EXILES:
        source = _source(host, item, actor, pair, phase, version=version)
        if (tuple(item.targets) != (chosen,) or chosen not in host.active_seats
                or item.context.get("targets_revalidated") is not True):
            raise GameRuleError("Linked graveyard exile requires the original legal target player")
        if version == GRAVEYARD_ASSIMILATION_VERSION:
            from ..team import TeamLedger

            if (item.context.get("event") != "permanent.enter"
                    or not TeamLedger.read(host.state).are_opponents(actor, chosen)
                    or item.kind == "triggered_ability_copy" and not item.context.get("copied_from_stack")):
                raise GameRuleError("Linked graveyard assimilation requires the original opposing seat")
        cards = tuple(host.state.cards[oid] for oid in host.state.players[chosen].zones["graveyard"]
                      if host.state.cards[oid].is_card_object)
        return exile_batch_for_linked_ability(host, cards=cards, source=source, ability_pair=pair,
                                              reason=reason, replacement_selections=replacements)
    if phase == "exile":
        source = _source(host, item, actor, pair, "exile")
        context = item.context
        former = context.get("previous_controller")
        if (context.get("event"), context.get("from"), context.get("to"), context.get("token")) != (
            "creature.dies", "battlefield", "graveyard", False,
        ) or ("creature" not in context.get("types", ()) or not former or context.get("controller") != former
              or item.kind == "triggered_ability" and former != actor
              or FrozenMap({DEATH_BATTLEFIELD_ARRIVALS: context.get(DEATH_BATTLEFIELD_ARRIVALS)})
              != FrozenMap({DEATH_BATTLEFIELD_ARRIVALS: [row.to_dict() for row in chosen]})):
            raise GameRuleError("Linked death exile lost the committed controlled nontoken death")
        cards = tuple(host.state.cards[row.object_id] for row in chosen
                      if row.matches(host.state.cards.get(row.object_id)))
        return exile_batch_for_linked_ability(host, cards=cards, source=source, ability_pair=pair,
                                              reason=reason, replacement_selections=replacements)
    if chosen not in _current_creatures(host, item, actor, pair, version=version):
        return ()
    card = host.state.cards[chosen.object_id]
    counters = ({card.object_id: (EffectEntryCounter("finality", 1, actor, item.ref, "122.6a"),)}
                if version == VERSION else {})
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        ((card.object_id, "battlefield"),), reason=reason, destination_controllers={card.object_id: actor},
        effect_entry_counters=counters, putting_players={card.object_id: actor}, replacement_selections=replacements,
    )
    return tuple(value.ref for value in moved if value.zone == "battlefield")
