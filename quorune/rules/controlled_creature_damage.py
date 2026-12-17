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

FIELD = "target_and_controlled_creatures_version"
REQUIRED = (
    DECLARED_AMOUNT_CAPABILITY, "damage.batch.fixed_set", "target.revalidate_resolution",
    "damage.amount.positive", "damage.result.player_life", "damage.result.multitype_permanent",
    "damage.source.stack_current_or_lki",
)


def effect():
    return {"op": "damage_fixed_set", "source": "$source", FIELD: 1, "amount": CastXAmountSpec().to_dict()}


def validate(value):
    if (not isinstance(value, Mapping) or type(value.get(FIELD)) is not int
            or value != effect() or CastXAmountSpec.from_dict(value["amount"]) != CastXAmountSpec()):
        raise ValueError("Target and controlled creature damage requires the unchanged announced X")
    return REQUIRED


def node_dependencies(effects, targets, mechanics):
    from .damage_capability_shapes import _FIXED_DAMAGE_TARGET_SCHEMAS

    if (len(effects) != 1 or not isinstance(targets, Mapping) or type(targets.get("count")) is not int
            or FrozenMap(targets) != FrozenMap(_FIXED_DAMAGE_TARGET_SCHEMAS["player_or_planeswalker"])
            or not {"cr-115-targets", "cr-120-damage"} <= set(mechanics)):
        return ()
    try:
        return validate(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()


def program_dependencies(program):
    if not contains_nested_key((program.effects, program.handlers), FIELD):
        return ()
    required = node_dependencies(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.cost_schema is not None
            or program.handlers or program.event_condition is not None or program.trigger_limit is not None):
        raise ValueError("Controlled creature damage requires the original single-target spell")
    return required


def bind(host, value, item):
    from ..semantic_runtime.query_effect_amounts import resolve_cast_x_amount

    validate(value)
    if (item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True or len(item.targets) != 1
            or not item.targets[0] or type(item.x_value) is not int):
        raise ValueError("Controlled creature damage requires one live target and announced X")
    amount = resolve_cast_x_amount(value["amount"], item)
    target = recipient_snapshot(host, item.targets[0], actor=item.controller)
    if target.kind != "player" and "planeswalker" not in target.types:
        raise ValueError("Controlled creature damage requires a player or planeswalker")
    group = PermanentDamageGroup(
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
        controller_relation=PermanentControllerRelation.TARGET_PLAYER, target_controller=target.controller,
    )
    creatures = snapshot_fixed_damage_set(host, actor=item.controller, spec=FixedDamageSetSpec((group,)))
    # A planeswalker that is also a creature is in both sets but takes damage only once.
    rows = [target, *(row for row in creatures.recipients if row.logical_object_id != target.logical_object_id)]
    recipients = [AllocatedDamageRecipient(row.ref, row.logical_object_id, amount).to_dict() for row in rows if amount]
    return {"op": "damage_fixed_set", "source": "$source", "amount": amount * len(recipients),
            ANNOUNCED_DAMAGE_EFFECT_FIELD: recipients}
