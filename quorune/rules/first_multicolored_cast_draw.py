"""Draw for each other player using the qualifying spell's committed caster."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..public_history_query_model import PublicHistoryQuerySpec
from ..replacement.immutable import FrozenMap
from ..spell_history_ordinal_model import QualifiedSpellOrdinalSpec
from .effect_shape_walkers import contains_nested_key


FIELD = "first_multicolored_cast_other_draw"
TEMPLATE = "fixed-first-multicolored-cast-other-player-draw-v1"
ORDINAL = QualifiedSpellOrdinalSpec(PublicHistoryQuerySpec("spell_cast"), 1, schema_version=2, minimum_colors=2)
DEPENDENCIES = (
    *ORDINAL.capability_dependencies, "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "zone.draw.library_to_hand", "zone.draw.result_generated_ordering",
)


def first_multicolored_draw_effect():
    return {"op": "draw_each_player", "count": 1, "private": True, FIELD: 1}


def first_multicolored_draw_runtime_dependencies(program):
    if not contains_nested_key((*program.effects, *program.handlers), FIELD):
        return ()
    if ((program.event, program.active_zone) != ("spell.cast", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(ORDINAL.to_condition())
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or len(program.effects) != 1
            or FrozenMap(program.effects[0]) != FrozenMap(first_multicolored_draw_effect())
            or any(type(program.effects[0].get(field)) is not int for field in ("count", FIELD))
            or program.effects[0].get("private") is not True):
        raise ValueError("The first multicolored cast draw requires its original untargeted cast occurrence")
    return DEPENDENCIES


def bind_first_multicolored_draw(host, item, effect):
    program = host.semantics.get(item.semantic_key)
    caster = item.context.get("controller")
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
            or item.context.get("event") != "spell.cast" or item.context.get("currently_resolving") is not True
            or type(caster) is not str or caster not in host.state.players or program is None
            or not host.semantic_program_is_current_trusted(program) or not first_multicolored_draw_runtime_dependencies(program)
            or FrozenMap(effect) != FrozenMap(first_multicolored_draw_effect())):
        raise ValueError("The multicolored cast draw lost its trusted resolving frame or original caster")
    return {"op": "draw_each_player", "players": tuple(seat for seat in host.apnap_order() if seat != caster),
            "count": 1, "private": True}
