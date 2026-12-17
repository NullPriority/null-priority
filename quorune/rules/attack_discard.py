"""One optional discard by the player who declared the attack."""
from ..attack_batch_model import (
    ATTACHED_PLAYER_ATTACK_VARIANT, DIRECT_PLAYER_ATTACK_CAPABILITY,
    DIRECT_PLAYER_ATTACK_EVENT, direct_player_attack_condition,
)
from ..replacement.immutable import FrozenMap, thaw_value

BODY = "that attacking player may discard a card. If the player does, they draw a card."
HEAD = "Whenever a player attacks enchanted player with one or more creatures, "
DEPS = (DIRECT_PLAYER_ATTACK_CAPABILITY, "choice.affected_player.fixed_discard",
        "effect.choice.optional_fixed_mana_payment", "zone.change.destination_replacement",
        "zone.draw.library_to_hand")


def effects(player="$context.player"):
    return ({"op": "offer_optional_mana_payment", "schema_version": 41,
             "action": "attacker_discard_draw", "player": player},)


def closed(values):
    return len(values) == 1 and FrozenMap(values[0]) == FrozenMap(effects()[0])


def dependencies(program):
    if not any(e.get("action") == "attacker_discard_draw" for e in program.effects):
        return ()
    if (not closed(program.effects) or program.event != DIRECT_PLAYER_ATTACK_EVENT
            or program.active_zone != "battlefield" or program.handlers
            or program.target_schema is not None or program.cost_schema is not None
            or program.trigger_limit is not None or "intervening_condition" in program.coverage
            or thaw_value(program.event_condition) != direct_player_attack_condition(ATTACHED_PLAYER_ATTACK_VARIANT)):
        raise ValueError("Discard requires the original attached player attack")
    return DEPS


def bind(host, item, effect):
    if effect.get("action") != "attacker_discard_draw":
        return effect
    program = host.semantics.get(item.semantic_key)
    context = item.context
    player = context.get("player")
    if (item.kind not in ("triggered_ability", "triggered_ability_copy") or item.targets
            or context.get("event") != DIRECT_PLAYER_ATTACK_EVENT
            or context.get("currently_resolving") is not True
            or player not in host.seats or context.get("defender") not in host.seats
            or context["defender"] == player or type(context.get("attacker_count")) is not int
            or context["attacker_count"] < 1 or program is None
            or not host.semantic_program_is_current_trusted(program)
            or not dependencies(program) or not set(DEPS) <= set(program.capability_dependencies)
            or not (closed((effect,)) or FrozenMap(effect) == FrozenMap(effects(player)[0]))):
        raise ValueError("Missing original attacker")
    return effects(player)[0] if player in host.active_seats else None


def payment(effect, actor, query, *, resumed=False):
    from ..fixed_effect_payment import FixedEffectPaymentSpec
    from ..object_predicate import ObjectQuerySpec
    from ..semantic_choices.model import SemanticChoiceError

    extra = {"_choice_actor", "_legal_objects", "_stack_label"} if resumed else set()
    if (actor not in query.active_seats or not extra <= set(effect)
            or FrozenMap({k: v for k, v in effect.items() if k not in extra}) != FrozenMap(effects(actor)[0])):
        raise SemanticChoiceError("Expected the attacking player's private discard")
    return FixedEffectPaymentSpec("discard", predicate=ObjectQuerySpec(
        zones=("hand",), owner=actor, known_to_actor=True))


def prepare(effect, context):
    from ..semantic_choices.fixed_effect_payment import prepare_fixed_payment_cost
    return prepare_fixed_payment_cost(payment(effect, context.actor, context.query), effect, context)


def complete(continuation, response, query):
    from ..semantic_choices.fixed_effect_payment import complete_fixed_payment_cost
    from ..semantic_choices.model import SemanticChoiceCompletion

    effect = continuation.effect
    actor = effect.get("_choice_actor")
    spec = payment(effect, actor, query, resumed=True)
    result = complete_fixed_payment_cost(spec, effect, response, query)
    draw = FrozenMap({"op": "draw", "player": actor, "count": 1, "private": True})
    return SemanticChoiceCompletion(intents=result.intents, prepend_effects=(draw,) if result.intents else ())
