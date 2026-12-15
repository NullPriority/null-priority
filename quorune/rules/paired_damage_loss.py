"""Lock the other designated player at the moment damage is dealt."""
from _quorune_rules_native import native_closed_turn_result
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..entry_designations import ENTRY_DESIGNATION_CAPABILITY
from ..replacement.immutable import FrozenMap

TEMPLATE = "linked-pair-damage-life-loss-v1"
FIELD = "dealt_to_entry_pair"
OPERATION = "other_designated_player_loss"
DEPENDENCIES = (ENTRY_DESIGNATION_CAPABILITY, "trigger.event.normalized_damage", "life.change.effect",
                "trigger.placement.apnap", "quantity_expression.scalar_effect_amount")


def condition():
    return {"field": FIELD, "op": "truthy", "value": True}


def effects():
    return ({"op": OPERATION, "schema_version": 1, "player": "$context.other_designated_player",
             "amount": "$context.amount"},)


def runtime_dependencies(program):
    if program.provenance.get("template_id") != TEMPLATE and not any(
            e.get("op") == OPERATION for e in program.effects):
        return ()
    if not native_closed_turn_result(program, ("trigger:", "damage.dealt", "battlefield"),
            (effects(), None, condition()), (CURRENT_ABILITY_FRAGMENT_COVERAGE,), None):
        raise ValueError("Paired loss requires its exact original player damage occurrence")
    return DEPENDENCIES


def is_closed(program):
    try:
        required = runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def other_player(host, source, context):
    from ..entry_designations import BoundEntryOpponentChoice, LINKED_ENTRY_OPPONENT_FIELD
    from .linked_entry_opponent import current_linked_entry_player

    if context.get("target_kind") != "player" or not context.get("amount"):
        return None
    first = current_linked_entry_player(host, source)
    if first is None:
        return None
    second = BoundEntryOpponentChoice.from_dict(source.annotations[LINKED_ENTRY_OPPONENT_FIELD]).choice.second
    if second is None:
        return None
    target = context.get("target")
    return second if target == first else first if target == second else None


def bind(host, item, raw):
    program = host.semantics.get(item.semantic_key)
    ctx = item.context
    amount, player = ctx.get("amount"), ctx.get("other_designated_player")
    if (program is None or not host.semantic_program_is_current_trusted(program) or not is_closed(program)
            or ctx.get("event") != "damage.dealt" or ctx.get("currently_resolving") is not True
            or type(amount) is not int or amount <= 0 or player not in host.state.players
            or player == ctx.get("target") or FrozenMap(raw) != FrozenMap(effects()[0])):
        raise ValueError("The original paired damage event is required")
    return {"op": "lose_life", "player": player, "amount": amount} if player in host.active_seats else {"dynamic_effects": []}
