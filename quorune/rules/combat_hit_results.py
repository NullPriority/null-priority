"""Closed results counted by one self combat hit to a player."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..impulse_access_model import HIT_CAST_VERSION
from ..replacement.immutable import FrozenMap, thaw_value
from .combat_damage_library_access import COMBAT_DAMAGE_LIBRARY_CONDITION
from .effect_shape_walkers import contains_nested_key

FIELD = "combat_player_hit_result"
DRAW = "trigger.result.self_combat_hit_joint_draw"
CAST = "trigger.result.self_combat_hit_controller_cast"
COMMON = ("trigger.event.normalized_damage", "trigger.effect.fixed_event",
          "trigger.placement.apnap", "zone.change.destination_replacement")
DEPS = {DRAW: (DRAW, *COMMON, "zone.draw.library_to_hand"),
        CAST: (CAST, *COMMON, "zone.impulse_access.fixed", "zone.impulse_access.declared_count")}
PREFIX = "whenever this creature deals combat damage to a player, "
TEXT = {
    PREFIX + "you and that player each draw that many cards.": DRAW,
    PREFIX + "exile that many cards from the top of your library. until end of turn, "
    "you may cast spells from among those exiled cards.": CAST,
}


def effects(key):
    if key == DRAW:
        return tuple({"op": "draw", "player": seat, "private": True, "count": "$context.amount",
                      FIELD: DRAW} for seat in ("$controller", "$context.target"))
    return ({"op": "fixed_impulse_access", "schema_version": HIT_CAST_VERSION, FIELD: CAST,
             "count": "$context.amount", "duration": "until_end_of_turn", "player": "$controller"},)


def dependencies(program):
    marked = set(DEPS).intersection(program.capability_dependencies)
    if not marked and not contains_nested_key((program.effects, program.handlers), FIELD):
        return ()
    if len(marked) != 1:
        raise ValueError("Combat result requires one original capability")
    key = marked.pop()
    if ((program.event, program.active_zone) != ("damage.dealt.self", "battlefield")
            or program.handlers or program.cost_schema is not None or program.target_schema is not None
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or not program.ability_id.startswith("trigger:")
            or {"one_or_more_event_batch", "intervening_condition"}.intersection(program.coverage)
            or FrozenMap(program.event_condition or {}) != COMBAT_DAMAGE_LIBRARY_CONDITION
            or tuple(map(FrozenMap, program.effects)) != tuple(map(FrozenMap, effects(key)))
            or any(e.get("private") is not True if key == DRAW else type(e.get("schema_version")) is not int
                   for e in program.effects)):
        raise ValueError("Combat result requires the complete original hit and instructions")
    return DEPS[key]


def bind(host, item, raw):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    ctx = item.context
    amount = ctx.get("amount")
    target = ctx.get("target")
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not (required := dependencies(program)) or not set(required) <= set(program.capability_dependencies)
            or raw not in program.effects or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.targets or ctx.get("currently_resolving") is not True or ctx.get("combat") is not True
            or ctx.get("event") != "damage.dealt" or ctx.get("target_kind") != "player"
            or not ctx.get("source_logical_object_id") or type(amount) is not int or amount <= 0 or target not in host.state.players):
        raise ValueError("Combat result lost the original committed player damage")
    player = item.controller if raw["player"] == "$controller" else target
    if player not in host.active_seats:
        return None
    return {**{k: v for k, v in raw.items() if k != FIELD}, "player": player, "count": amount}


def combat_hit_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleNode, append_residual

    key = TEXT.get(" ".join(material_line.casefold().split()))
    if not key:
        return None
    gate = explicit_capabilities_gate(DEPS[key], capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
                               reason="Combat hit needs its complete result", blockers=gate.blockers),
               ) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="damage.dealt.self", event_condition=thaw_value(COMBAT_DAMAGE_LIBRARY_CONDITION),
        effects=effects(key), exact=not blocked, lowerable=True, residual_ids=blocked,
        template_id=key.replace(".", "-") + "-v1", runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=("cr-603-handling-triggered-abilities", "fixed-impulse-access" if key == CAST else "cr-121-drawing-a-card"),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
