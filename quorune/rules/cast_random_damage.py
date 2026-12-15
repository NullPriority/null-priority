"""First spell on each turn, random opponent then an untargeted recipient (CR 608.2d)."""
from _quorune_rules_native import native_closed_turn_result
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..fixed_damage_set import snapshot_fixed_damage_set
from ..fixed_damage_set_model import FixedDamageSetSpec, PermanentControllerRelation, PermanentDamageGroup
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from .random_selection import sample_identity_rows

TEMPLATE = "first-cast-random-opponent-or-walker-v1"
OPERATION = "first_cast_random_opponent_damage"
DEPENDENCIES = ("trigger.event.normalized_spell_cast", "trigger.placement.apnap",
                "quantity_expression.cast_spell_mana_value", "damage.result.multitype_permanent",
                "damage.source.stack_current_or_lki", "damage.amount.positive")
WALKERS = FixedDamageSetSpec((PermanentDamageGroup(
    query=ObjectQuerySpec(zones=("battlefield",), types_all=("planeswalker",)),
    controller_relation=PermanentControllerRelation.OPPONENTS,
),))


def condition():
    return {"all": [{"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "caster_spell_number", "op": "eq", "value": 1}]}


def effects():
    return ({"op": OPERATION, "schema_version": 1, "amount": "$context.mana_value", "source": "$source"},)


def runtime_dependencies(program):
    if program.provenance.get("template_id") != TEMPLATE and not any(
            e.get("op") == OPERATION for e in program.effects):
        return ()
    if not native_closed_turn_result(program, ("trigger:", "spell.cast", "battlefield"),
            (effects(), None, condition()), (CURRENT_ABILITY_FRAGMENT_COVERAGE,), None):
        raise ValueError("Random cast damage requires the original first-spell occurrence")
    return DEPENDENCIES


def is_closed(program):
    try:
        required = runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def bind(host, item, raw):
    program = host.semantics.get(item.semantic_key)
    ctx = item.context
    amount = ctx.get("mana_value")
    if (program is None or not host.semantic_program_is_current_trusted(program) or not is_closed(program)
            or ctx.get("event") != "spell.cast" or ctx.get("currently_resolving") is not True
            or type(amount) not in (int, float) or amount < 0 or amount % 1 or FrozenMap(raw) != FrozenMap(effects()[0])):
        raise ValueError("Random cast damage lost its committed cast")
    amount = int(amount)
    selected = sample_identity_rows(
        ({"object_id": seat} for seat in host.active_seats if seat != item.controller), 1,
        seed=host.state.config.seed, instruction_key=f"{item.ref}|0",
        namespace="first-cast-opponent", seat=item.controller,
    )
    if not selected:
        raise ValueError("A resolving first-spell trigger needs a live opponent")
    opponent = selected[0]["object_id"]
    recipients = [opponent] + [row.ref for row in snapshot_fixed_damage_set(
        host, actor=item.controller, spec=WALKERS).recipients if row.controller == opponent]
    from .stack_damage_sources import bound_stack_damage_source
    source = bound_stack_damage_source(host, raw, item) or {"source": host._semantic_value("$source", item)}

    def damage(recipient):
        return {"op": "damage", **source, "target": recipient, "amount": amount}

    if len(recipients) == 1:
        return damage(opponent)
    return {"op": "choose_option", "player": item.controller,
            "prompt": f"Random opponent is {opponent}. Choose who takes {amount} damage.",
            "options": [{"id": ref, "label": ref} for ref in recipients],
            "then_by_choice": {ref: [damage(ref)] for ref in recipients}}
