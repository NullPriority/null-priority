"""Combat damage to a land-richer player, followed by a paid source return."""
from ..replacement.immutable import FrozenMap
from ..library_search_model import FixedCountedLibrarySearchTemplate, FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID
from ..library_order_model import SHUFFLE_CAPABILITY
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from .source_counter_kind_draw import source_combat_damage_to_player_condition_is_exact

CAPABILITY = "resolution.effect.combat_return_plains_search"
FIELD = "source_return_plains_search"
TEXT = ("When this creature deals combat damage to a player who controls more lands than you, "
        "return it to its owner's hand. If you do, you may search your library for a Plains card, "
        "put it onto the battlefield tapped, then shuffle.")


def instruction():
    return {"op": "bounce", "card": "$source.zone_object", FIELD: 1}


def dependencies(effects, target_schema):
    if (target_schema is not None or len(effects) != 1 or type(effects[0].get(FIELD)) is not int
            or dict(effects[0]) != instruction()):
        return ()
    return (CAPABILITY, "resolution.event_player.fixed_result", "permanent.return.owner_hand",
            "effect.choice.optional_fixed", FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID,
            SHUFFLE_CAPABILITY, "trigger.event.normalized_damage", "trigger.placement.apnap")


def program_dependencies(program):
    from .effect_shape_walkers import contains_nested_key
    if (CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers, program.cost_schema), FIELD)):
        return ()
    required = dependencies(program.effects, program.target_schema)
    if (not required or program.event != "damage.dealt.self" or program.active_zone != "battlefield"
            or not source_combat_damage_to_player_condition_is_exact(program.event_condition)
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or {"intervening_condition", "one_or_more_event_batch"} & set(program.coverage)
            or program.trigger_limit is not None
            or program.cost_schema is not None or program.handlers):
        raise ValueError("Expected only the original damage source return and optional Plains search")
    return required


def qualifies(host, context, controller):
    from .combat_damaged_player_metrics import _metric_values
    recipient = context.get("target")
    if (context.get("target_kind") != "player" or context.get("combat") is not True
            or context.get("player") != recipient or type(context.get("amount")) is not int
            or context["amount"] <= 0):
        return False
    values = _metric_values(host, "land_count")
    return recipient in values and controller in values and values[recipient] > values[controller]


def continuation(actor):
    from .committed_quantity_followups import CommittedQuantityFollowup
    search = FixedCountedLibrarySearchTemplate(
        1, False, FrozenMap({"types": ["land"], "subtypes_any": ["plains"]}),
        "battlefield", False, enters_tapped=True,
    )
    return CommittedQuantityFollowup((FrozenMap({
        "op": "offer_optional_effect", "player": actor, "effects": [search.effect()],
    }),))


def source_return_search_node(*, node_id, line, material_line, span, capability_registry,
                              capability_profile, residuals):
    if material_line.replace("’", "'").casefold() != TEXT.casefold():
        return None
    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleNode, append_residual
    effects = (instruction(),)
    mechanics = ("fixed-event-player-result", "trigger-event-normalized-damage",
                 "cr-603-handling-triggered-abilities")
    gate = explicit_capabilities_gate(dependencies(effects, None), capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="Combat return requires a committed source return and optional Plains search",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="damage.dealt.self", event_condition={"all": [
            {"field": "target_kind", "op": "eq", "value": "player"},
            {"field": "combat", "op": "truthy", "value": True},
            {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
        ]}, effects=effects, lowerable=True, exact=not blocked,
        template_id="combat-land-advantage-source-return-search-v1", residual_ids=blocked,
        mechanics=mechanics, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
