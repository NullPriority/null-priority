"""One revalidated player or planeswalker and its controller's public creature set."""
from collections.abc import Mapping

from ..announced_damage import ANNOUNCED_DAMAGE_EFFECT_FIELD, AllocatedDamageRecipient
from ..fixed_damage_set import snapshot_fixed_damage_set
from ..fixed_damage_set_model import FixedDamageSetSpec, PermanentControllerRelation, PermanentDamageGroup
from ..object_predicate import ObjectQuerySpec
from ..query_effect_amount_model import CastXAmountSpec, DECLARED_AMOUNT_CAPABILITY
from ..replacement.immutable import FrozenMap
from .damage_snapshots import recipient_snapshot
from .effect_shape_walkers import contains_nested_key
from .spell_closure_common import is_unconditional_direct_spell_program

FIELD = "target_and_controlled_creatures_version"
FIXED_REQUIRED = (
    "damage.batch.fixed_set", "target.revalidate_resolution",
    "damage.amount.positive", "damage.result.player_life", "damage.result.multitype_permanent",
    "damage.source.stack_current_or_lki",
)
REQUIRED = (DECLARED_AMOUNT_CAPABILITY, *FIXED_REQUIRED)


def effect():
    return {"op": "damage_fixed_set", "source": "$source", FIELD: 1, "amount": CastXAmountSpec().to_dict()}


def split_effect(player_amount, creature_amount):
    if any(type(n) is not int or n < 1 for n in (player_amount, creature_amount)):
        raise ValueError("Player and creature damage require positive fixed amounts")
    return {"op": "damage_fixed_set", "source": "$source", FIELD: 2,
            "amount": player_amount, "creature_amount": creature_amount}


def validate(value):
    if not isinstance(value, Mapping) or type(value.get(FIELD)) is not int:
        raise ValueError("Controlled creature damage requires a version")
    if value[FIELD] == 2:
        if value != split_effect(value.get("amount"), value.get("creature_amount")):
            raise ValueError("Fixed player and creature damage requires its complete source instruction")
        return FIXED_REQUIRED
    if value != effect() or CastXAmountSpec.from_dict(value["amount"]) != CastXAmountSpec():
        raise ValueError("Target and controlled creature damage requires the unchanged announced X")
    return REQUIRED


def node_dependencies(effects, targets, mechanics):
    from .damage_capability_shapes import _FIXED_DAMAGE_TARGET_SCHEMAS

    if (len(effects) != 1 or not isinstance(targets, Mapping) or type(targets.get("count")) is not int
            or not {"cr-115-targets", "cr-120-damage"} <= set(mechanics)):
        return ()
    try:
        required = validate(effects[0])
        schema = "player" if effects[0][FIELD] == 2 else "player_or_planeswalker"
        return required if FrozenMap(targets) == FrozenMap(_FIXED_DAMAGE_TARGET_SCHEMAS[schema]) else ()
    except (TypeError, ValueError, KeyError):
        return ()


def program_dependencies(program):
    if not contains_nested_key((program.effects, program.handlers), FIELD):
        return ()
    required = node_dependencies(program.effects, program.target_schema, program.coverage)
    if (not required or not is_unconditional_direct_spell_program(program)
            or program.trigger_limit is not None):
        raise ValueError("Controlled creature damage requires the original single-target spell")
    return required


def bind(host, value, item):
    from ..semantic_runtime.query_effect_amounts import resolve_cast_x_amount

    validate(value)
    if (item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True or len(item.targets) != 1
            or not item.targets[0]):
        raise ValueError("Controlled creature damage requires one live target")
    target = recipient_snapshot(host, item.targets[0], actor=item.controller)
    if value[FIELD] == 2:
        if target.kind != "player":
            raise ValueError("Split controlled creature damage requires a player")
        amount, creature_amount = value["amount"], value["creature_amount"]
    else:
        if type(item.x_value) is not int or (target.kind != "player" and "planeswalker" not in target.types):
            raise ValueError("Controlled creature damage requires announced X and a player or planeswalker")
        amount = creature_amount = resolve_cast_x_amount(value["amount"], item)
    group = PermanentDamageGroup(
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
        controller_relation=PermanentControllerRelation.TARGET_PLAYER, target_controller=target.controller,
    )
    creatures = snapshot_fixed_damage_set(host, actor=item.controller, spec=FixedDamageSetSpec((group,)))
    # A planeswalker that is also a creature is in both sets but takes damage only once.
    recipients = [AllocatedDamageRecipient(target.ref, target.logical_object_id, amount)] if amount else []
    recipients.extend(AllocatedDamageRecipient(row.ref, row.logical_object_id, creature_amount)
                      for row in creatures.recipients
                      if creature_amount and row.logical_object_id != target.logical_object_id)
    return {"op": "damage_fixed_set", "source": "$source", "amount": sum(row.amount for row in recipients),
            ANNOUNCED_DAMAGE_EFFECT_FIELD: [row.to_dict() for row in recipients]}
