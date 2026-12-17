"""One resolved, source-independent creature spell from the controller's graveyard."""

from collections.abc import Mapping

from ..activation_usage import ActivationLimit
from ..activation_cost_choice import CostChoice
from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value
from .owned_graveyard_turn_play import GraveyardTurnPlay


CAPABILITY = "casting.permission.resolved_one_owned_graveyard_creature"
MECHANIC = "resolved-one-owned-graveyard-creature-cast"
TEMPLATE = "discard-once-turn-creature-graveyard-cast-v1"
FIELD = "one_owned_graveyard_creature_cast"
STATS_FIELD = "resolved_graveyard_creature_casts"
DEPENDENCIES = (CAPABILITY, "casting.permission.source_once_per_turn")


def one_creature_cast_effect():
    return {"op": "grant_cast_permission", "player": "$controller", FIELD: 1}


def _discard_one_choice():
    predicate = ObjectQuerySpec(zones=("hand",), owner="$actor", known_to_actor=True)
    return CostChoice("discard_one", count=1, zone="hand", predicate=FrozenMap(predicate.to_dict()))


def exact_discard_activation(ability):
    return (ability.cost_text.casefold() == "discard a card"
            and ability.activation_limit is ActivationLimit.ONCE_PER_TURN
            and ability.zones == ("battlefield",) and not ability.mana_ability
            and not ability.sorcery_speed and not ability.activation_conditions
            and not ability.uncompiled_costs and not any(ability.mana.values())
            and ability.choices == (_discard_one_choice(),))


def exact_cast_grant_cost(cost):
    return (isinstance(cost, Mapping) and str(cost.get("text") or "").casefold() == "discard a card"
            and cost.get("activation_limit") == ActivationLimit.ONCE_PER_TURN.value
            and thaw_value(cost.get("choices")) == [_discard_one_choice().compact()]
            and not any(cost.get("mana", {}).values()) and not cost.get("tap_source")
            and not cost.get("sorcery_speed"))


def validate_cast_grant_effect(effect, *, actor="$controller"):
    if (not isinstance(effect, Mapping) or type(effect.get(FIELD)) is not int
            or FrozenMap(effect) != FrozenMap({**one_creature_cast_effect(), "player": actor})):
        raise ValueError("The resolved graveyard cast grant must retain its exact controller and scope")


def graveyard_creature_grant_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not any(FIELD in effect for effect in program.effects)):
        return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    if ((program.event, program.active_zone) != ("activate", "battlefield") or len(program.effects) != 1
            or program.target_schema is not None or program.event_condition is not None
            or program.provenance.get("granted_only") or len(program.handlers) != 1
            or program.provenance.get("template_id") != TEMPLATE or MECHANIC not in program.coverage):
        raise ValueError("The graveyard creature grant must resolve its original untargeted ability")
    validate_cast_grant_effect(program.effects[0])
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.builtin_semantic_key != program.key or not exact_discard_activation(ability)
            or FrozenMap(activated_ability_cost(ability)) != FrozenMap(program.cost_schema or {})):
        raise ValueError("The graveyard creature grant needs its original once-per-turn discard price")
    return DEPENDENCIES


def is_closed_graveyard_creature_grant_program(program):
    try:
        required = graveyard_creature_grant_dependencies(program)
    except (KeyError, TypeError, ValueError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)


def grant_one_graveyard_creature_cast(host, effect, *, actor, reason):
    source = ResolutionEffectSource.from_effect(effect)
    item = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
    try:
        validate_cast_grant_effect(
            {key: value for key, value in effect.items() if key not in {"reason", "_runtime_source"}}, actor=actor,
        )
        if (item is None or item.kind not in {"activated_ability", "activated_ability_copy"}
                or item.controller != actor or source.object_id != item.source_object_id or item.targets
                or item.context.get("currently_resolving") is not True or source.logical_object_id is None):
            raise ValueError("The temporary permission needs its original resolving activation")
        program = host.semantics.get(item.semantic_key)
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or not graveyard_creature_grant_dependencies(program)):
            raise ValueError("The temporary permission needs its admitted activation")
        receipt = GraveyardTurnPlay(source, program.key, actor, host.state.turn_sequence)
        stats = host.state.players[actor].stats
        current = current_creature_cast_receipts(host, actor)
        if any(grant.source.stack_ref == source.stack_ref for grant, _ in current):
            raise ValueError("The resolving activation has already granted its cast")
        stats[STATS_FIELD] = [*(grant.to_dict() for grant, _ in current), receipt.to_dict()]
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    host._log(actor, "permission.cast", "One creature spell may be cast from your graveyard this turn.",
              {"source": source.stack_ref, "player": actor}, changed_players=[actor], importance=2)
    return True


def current_creature_cast_receipts(host, seat, *, linked=False):
    from . import linked_death_cast

    player = host.state.players.get(seat)
    if player is None or not player.in_game:
        return ()
    stored = player.stats.get(linked_death_cast.STATS_FIELD if linked else STATS_FIELD, ())
    if not isinstance(stored, (list, tuple)):
        raise ValueError("Resolved creature cast grants require their exact current-turn receipts")
    result = []
    for raw in stored:
        receipt = GraveyardTurnPlay.from_dict(raw)
        if (receipt.controller != seat or receipt.source.object_id is None
                or receipt.source.logical_object_id is None or receipt.turn_sequence > host.state.turn_sequence):
            raise ValueError("The resolved creature grant changed its controller or source")
        if receipt.turn_sequence != host.state.turn_sequence:
            continue
        program = host.semantics.get(receipt.program_key)
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or not (linked_death_cast.closed(program) and program.event == "activate" if linked
                        else graveyard_creature_grant_dependencies(program))):
            raise ValueError("A resolved creature grant lost its sealed program")
        result.append((receipt, program.label.split(" — ", 1)[0]))
    if len({receipt.source.stack_ref for receipt, _ in result}) != len(result):
        raise ValueError("A resolving activation has more than one identical allowance")
    return tuple(result)


def creature_cast_use(receipt, label, *, original_cost_id="normal", linked=False):
    from .turn_cast_grant_model import resolved_graveyard_creature_grant

    return {"source": receipt.source.object_id, "logical": receipt.source.logical_object_id,
            "program": receipt.program_key, "source_ref": receipt.source.card_ref or receipt.source.object_id,
            "source_label": label, "turn": receipt.turn_sequence,
            "grant": resolved_graveyard_creature_grant(linked=linked).to_dict(),
            "original_cost_id": original_cost_id, "grant_id": receipt.source.stack_ref}


def commit_graveyard_creature_cast_grant(host, use, *, caster, spell, linked=False):
    from . import linked_death_cast

    field = linked_death_cast.STATS_FIELD if linked else STATS_FIELD
    if (caster not in host.active_seats or spell is None or spell.zone != "stack"
            or spell.controller != caster or (not linked and spell.owner != caster) or not spell.is_card_object):
        raise ValueError("One-use permission requires its actual controlled stack spell")
    received = current_creature_cast_receipts(host, caster, linked=linked)
    matches = [receipt for receipt, label in received if creature_cast_use(
        receipt, label, original_cost_id=use["original_cost_id"], linked=linked,
    ) == thaw_value(use)]
    if len(matches) != 1:
        raise ValueError("The original creature cast permission is unavailable")
    grant, = matches
    stats = host.state.players[caster].stats
    left = [row.to_dict() for row, _ in received if row != grant]
    if left:
        stats[field] = left
    else:
        stats.pop(field, None)
