"""Link a controlled subtype death to a paid, one-use creature spell permission."""

from ..continuous_effect_model import ContinuousObjectIdentity
from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from .linked_death_token_copy import LinkedDeathCopy

CAPABILITY = "casting.permission.resolved_one_linked_exile_creature"
FIELD = "controlled_subtype_death_cast"
STATS_FIELD = "resolved_linked_exile_creature_casts"
PAIR = "controlled-elf-death:one-linked-creature-spell-v1"
MECHANIC = "controlled-subtype-death-linked-cast"
TEMPLATE = MECHANIC + "-v1"
BODY = "Until end of turn, you may cast a creature spell from among cards exiled with this artifact."
DEATH = "Whenever an Elf you control dies, exile it."
PRICE = "{T}, Pay 2 life"
CONDITION = {"all": [{"field": "controller", "op": "eq", "value": "$source.controller"},
                     {"field": "subtypes", "op": "contains_any", "value": ["elf"]}]}
DEPS = (CAPABILITY, "zone.exile.linked_ability_pair", "casting.permission.source_once_per_turn",
        "trigger.event.qualified_zone_change", "trigger.event.normalized_zone_change",
        "trigger.placement.apnap", "zone.change.destination_replacement")


def instruction(phase, player="$controller"):
    return {"op": "grant_cast_permission", FIELD: phase, "binding_id": PAIR,
            "schema_version": 1, "player": player}


def exact_price(cost):
    from ..compiler.activated_costs import _TAP_ONLY_COST

    return (cost is not None and cost.get("tap_source") is True and type(cost.get("life_payment")) is int
            and FrozenMap(cost) == FrozenMap({**_TAP_ONLY_COST, "text": PRICE, "life_payment": 2}))


def compile_activation(ability, text, public_timing):
    from ..compiler.activated_costs import activated_ability_cost

    if (text.strip().casefold() != BODY.casefold() or public_timing is not None or ability.mana_ability
            or ability.zones != ("battlefield",) or ability.activation_conditions or ability.sorcery_speed
            or not exact_price(activated_ability_cost(ability))):
        return None
    return TEMPLATE, (instruction("grant"),), None, (MECHANIC,)


def dependencies(program):
    from .effect_shape_walkers import nested_effects

    if CAPABILITY not in program.capability_dependencies and not any(
            FIELD in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if (program.active_zone != "battlefield" or program.target_schema is not None or len(program.effects) != 1
            or program.provenance.get("granted_only") or program.trigger_limit is not None):
        raise ValueError("Linked death casting requires its complete untargeted battlefield ability")
    effect, = program.effects
    phase = effect.get(FIELD)
    if (phase not in ("exile", "grant") or type(effect.get("schema_version")) is not int
            or FrozenMap(effect) != FrozenMap(instruction(phase))):
        raise ValueError("Linked death casting changed its exact instruction or pair")
    if phase == "exile":
        if (program.event != "creature.dies" or program.handlers or program.cost_schema is not None
                or FrozenMap(program.event_condition or {}) != FrozenMap(CONDITION)):
            raise ValueError("Linked death exile requires the original controlled Elf death")
    else:
        from ..compiler.activated_costs import activated_ability_cost
        from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

        if (program.event != "activate" or program.event_condition is not None or len(program.handlers) != 1
                or not exact_price(program.cost_schema) or MECHANIC not in program.coverage
                or program.provenance.get("template_id") != TEMPLATE):
            raise ValueError("Linked cast permission requires the original tap and life payment")
        ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
        if (ability.builtin_semantic_key != program.key or ability.zones != ("battlefield",)
                or ability.activation_conditions or ability.sorcery_speed or ability.mana_ability
                or not exact_price(activated_ability_cost(ability))):
            raise ValueError("Linked cast permission lost its catalog price")
    return DEPS


def closed(program):
    try:
        required = dependencies(program)
    except (TypeError, KeyError, ValueError, AttributeError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def pair_blockers(abilities):
    pairs = {}
    for ability in abilities:
        for effect in ability.effects:
            if FIELD in effect:
                face = (ability.oracle_id, ability.provenance.get("face_id"))
                pairs.setdefault(face, []).append(effect[FIELD])
    if any(len(phases) != 2 or phases.count("grant") != 1 or phases.count("exile") != 1
           for phases in pairs.values()):
        return ("runtime_linked_death_cast:unpaired producer or permission",)
    return ()


def resolve(host, effect, *, actor, reason):
    from ..linked_ability_exile_state import exile_batch_for_linked_ability
    from .owned_graveyard_turn_play import GraveyardTurnPlay
    from .resolved_graveyard_creature_cast import current_creature_cast_receipts

    source = ResolutionEffectSource.from_effect(effect)
    item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    phase = effect.get(FIELD)
    kind = "activated_ability" if phase == "grant" else "triggered_ability"
    clean = {key: value for key, value in effect.items()
             if key not in {"_runtime_source", "_replacement_selections", "reason"}}
    if (item is None or item.kind not in (kind, kind + "_copy") or item.targets or item.controller != actor
            or source.object_id != item.source_object_id or not source.logical_object_id
            or item.context.get("currently_resolving") is not True or program is None
            or not host.semantic_program_is_current_trusted(program) or not closed(program)
            or phase != program.effects[0][FIELD] or type(clean.get("schema_version")) is not int
            or FrozenMap(clean) != FrozenMap(instruction(phase, actor))):
        raise GameRuleError("Linked death casting requires its original trusted resolution")
    if phase == "exile":
        cards = LinkedDeathCopy.controlled_subtype_cards(host, item, "elf")
        return exile_batch_for_linked_ability(
            host, cards=cards, source=ContinuousObjectIdentity(source.object_id, source.logical_object_id),
            ability_pair=PAIR, reason=reason, replacement_selections=tuple(effect.get("_replacement_selections", ())),
        )
    current = current_creature_cast_receipts(host, actor, linked=True)
    if any(row.source.stack_ref == source.stack_ref for row, _ in current):
        raise GameRuleError("The activation has already granted a creature spell")
    receipt = GraveyardTurnPlay(source, program.key, actor, host.state.turn_sequence)
    host.state.players[actor].stats[STATS_FIELD] = [*(row.to_dict() for row, _ in current), receipt.to_dict()]
    host._log(actor, "permission.cast", "You may cast one linked creature spell this turn.",
              {"source": source.stack_ref, "player": actor}, changed_players=[actor], importance=2)
    return True


def permits(host, card, receipt, types):
    physical = host.state.cards.get(card.object_id)
    return LinkedDeathCopy.permits_linked_creature(
        physical, card.logical_object_id, types, receipt.source.logical_object_id, PAIR,
    )


def revalidate(host, seat, card, option, *, origin):
    from .casting.turn_cast_grants import current_turn_cast_grants
    from .turn_cast_grant_model import TURN_CAST_GRANT_FIELD, validate_turn_cast_grant_use

    use = option.get(TURN_CAST_GRANT_FIELD)
    if use is None or not validate_turn_cast_grant_use(use).is_linked_creature:
        return
    providers = current_turn_cast_grants(host, seat, card, cast_type_line=option.get("cast_type_line"))
    if origin != "exile" or not any(
        FrozenMap(use) == FrozenMap({**current, "original_cost_id": use["original_cost_id"]}) for current in providers
    ):
        raise ValueError("The original linked creature spell permission no longer exists")
