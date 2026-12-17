"""An activated destruction followed by a mandatory basic land search for everyone."""

from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value

CAPABILITY = "library.search.all_players_after_destruction"
MECHANIC = "all-player-basic-land-search"
FIELD = "all_player_basic_land_search"
TEMPLATE = "destroy-opposing-nonbasic-all-player-search-v1"
PRICE = "{2}, {T}, Sacrifice this land"
BODY = (
    "Destroy target nonbasic land an opponent controls. Each player searches their "
    "library for a basic land card, puts it onto the battlefield, then shuffles."
)
DEPENDENCIES = (
    CAPABILITY, "permanent.destroy.effect", "target.revalidate_resolution",
    "library.search.fixed_counted", "library.shuffle.fixed_controller",
    "zone.change.destination_replacement", "activation.source_zone_change.fixed",
)


def target():
    from ..compiler.direct_target import direct_permanent_target_spec

    return direct_permanent_target_spec("target nonbasic land an opponent controls").to_target_schema()


def effects():
    return ({"op": "destroy", "card": "$target.0"}, {"op": "search", FIELD: 1})


def template(ability):
    if ability.cost_text != PRICE or " ".join(ability.effect_text.split()) != BODY:
        return None
    return TEMPLATE, effects(), target(), ("destroy", "cr-115-targets", MECHANIC)


def payload_dependencies(value):
    if FIELD not in value:
        return ()
    if type(value[FIELD]) is not int or value != effects()[1]:
        raise ValueError("Expected exactly one all-player basic land search")
    return DEPENDENCIES


def valid_shape(children, schema, cost, zone):
    return (
        zone == "battlefield" and tuple(thaw_value(child) for child in children) == effects()
        and type(children[1][FIELD]) is int and thaw_value(schema) == target()
        and type(schema["count"]) is int and cost and cost.get("text") == PRICE
        and cost.get("tap_source") is True and cost.get("sacrifice_source") is True
        and not cost.get("uncompiled_costs")
    )


def runtime_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and not any(FIELD in child for child in program.effects)):
        return ()
    from ..compiler.activated_costs import activated_ability_cost, parse_compiled_activation_line
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    abilities = activated_abilities_from_descriptors(program.handlers)
    if (program.event != "activate" or program.provenance.get("template_id") != TEMPLATE
            or program.event_condition is not None or program.trigger_limit is not None
            or len(abilities) != 1 or len(program.handlers) != 1
            or not valid_shape(program.effects, program.target_schema, program.cost_schema, program.active_zone)):
        raise ValueError("All-player search requires its original destruction activation")
    ability, = abilities
    originals, _ = parse_compiled_activation_line(PRICE + ": " + BODY, card_name="Source Land", keywords=())
    original, = originals
    if (not ability.compiled_cost or ability.builtin_semantic_key != program.key
            or ability.target_schema != FrozenMap(target()) or ability.sorcery_speed
            or ability.activation_conditions or ability.activation_limit is not None
            or template(ability) is None or activated_ability_cost(ability) != activated_ability_cost(original)
            or activated_ability_cost(ability) != thaw_value(program.cost_schema)):
        raise ValueError("All-player search changed its original cost, timing or target")
    return DEPENDENCIES


def require_activation(host, item, actor):
    program = host.semantics.get(item.semantic_key) if item else None
    if (program is None or CAPABILITY not in program.capability_dependencies
            or item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.controller != actor or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True
            or len(item.targets) != 1 or item.targets[0] is None
            or not host.semantic_program_is_current_trusted(program)):
        raise GameRuleError("All-player search lost its original resolving activation")


def initial_instruction(host, item, effect):
    from .affected_library_search_batch import ExileLandSearchBatch, _library_fingerprint

    require_activation(host, item, item.controller)
    if effect != effects()[1] or type(effect[FIELD]) is not int:
        raise GameRuleError("Unexpected all-player search instruction")
    quotas = tuple((seat, 1, _library_fingerprint(host, seat)) for seat in host.apnap_order())
    if not any(seat == item.controller for seat, _, _ in quotas):
        raise GameRuleError("All-player search lost its controller")
    return ExileLandSearchBatch(item.ref, item.controller, quotas).next_instruction()
