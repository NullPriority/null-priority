"""Bind native player sequence shapes through the existing Python component registry."""

from enum import Enum

from ..compiler.target_player_sequences import TARGET_PLAYER_SEQUENCE_CAPABILITY, TARGET_PLAYER_SEQUENCE_MECHANIC
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects
from .rdup_5_common import is_closed_typed_program


OPPONENT_SACRIFICE_DISCARD_CAPABILITY = "resolution.effect.opponent_sacrifice_discard_life_draw_gain"
OPPONENT_SACRIFICE_DISCARD_TEMPLATE = "opponent-sacrifice-discard-life-draw-gain-v1"


def opponent_sacrifice_discard_sequence():
    from ..compiler.affected_player_discard_templates import AffectedPlayerDiscardSubject, FixedAffectedPlayerDiscardTemplate
    from ..compiler.affected_player_sacrifice_templates import (
        AffectedPlayerSacrificeSubject, FixedAffectedPlayerSacrificeTemplate,
    )
    from ..object_predicate import ObjectQuerySpec

    sacrifice = FixedAffectedPlayerSacrificeTemplate(
        AffectedPlayerSacrificeSubject.TARGET_OPPONENT, 1,
        ObjectQuerySpec(zones=("battlefield",), types_any=("creature", "planeswalker")),
    )
    discard = FixedAffectedPlayerDiscardTemplate(AffectedPlayerDiscardSubject.TARGET_OPPONENT, 1)
    return native.compose_opponent_sacrifice_discard(sacrifice, discard)


def _resolve_child(effects, target_schema, mechanics):
    from .fixed_effect_clause_shapes import closed_effect_component_capabilities

    if (len(effects) == 1 and effects[0].get("then") == "discard" and effects[0].get("count") == 4
            and target_schema is not None and target_schema.get("player_relation") == "any"):
        from .affected_player_discard_capability_shapes import fixed_affected_player_discard_node_capabilities

        return fixed_affected_player_discard_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, allow_targeted_four=True,
        )
    return closed_effect_component_capabilities(effects, target_schema=target_schema, mechanics=set(mechanics))


def target_player_sequence_node_capabilities(*, effects, target_schema, mechanic_ids):
    return tuple(native.target_player_node_dependencies(
        effects, target_schema, set(mechanic_ids), opponent_sacrifice_discard_sequence, _resolve_child, FrozenMap,
    ))


def _ordered_subscription():
    from .event_subscriptions import FixedEventSubscription, fixed_event_subscription_condition

    source = {"field": "card", "op": "eq", "value": "$source.ref"}
    return fixed_event_subscription_condition((
        FixedEventSubscription("permanent.enter", source),
        FixedEventSubscription("creature.attacks", source),
    ))


def _composed_scope(program):
    from ..compiler.program_composition import composed_spell_family_runtime_dependencies

    return composed_spell_family_runtime_dependencies(
        program, capability=TARGET_PLAYER_SEQUENCE_CAPABILITY, mechanic=TARGET_PLAYER_SEQUENCE_MECHANIC,
    )


def _resolve_program(effects, target_schema, mechanic_ids, cost_schema):
    from .capabilities import capability_dependencies_for_node
    from ..random_discard import RANDOM_DISCARD_OPERATION

    # A general mechanic aggregate cannot establish the printed order of
    # the committed random discard and the following private hand choice.
    if any(effect.get("op") == RANDOM_DISCARD_OPERATION for effect in effects):
        return target_player_sequence_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )

    return capability_dependencies_for_node(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids, cost_schema=cost_schema,
    )


def target_player_sequence_runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .fractional_player_result_shapes import validate_half_library_draw_program_scope

    if (COMPARISON_FIELD in (getattr(program, "target_schema", None) or {})
            or (getattr(program, "provenance", None) or {}).get("template_id") == COMPARISON_TEMPLATE):
        return _compared_opponent_dependencies(program)
    if not program.effects and TARGET_PLAYER_SEQUENCE_MECHANIC in program.coverage:
        from .modal_node_capabilities import entry_mode_result_dependencies

        if branch := entry_mode_result_dependencies(program, TARGET_PLAYER_SEQUENCE_CAPABILITY):
            return branch

    return tuple(native.target_player_runtime_dependencies(
        program, tuple(nested_effects((program.effects, getattr(program, "handlers", ())))),
        opponent_sacrifice_discard_sequence, _ordered_subscription, CURRENT_ABILITY_FRAGMENT_COVERAGE,
        _resolve_child, FrozenMap, validate_half_library_draw_program_scope, _composed_scope, _resolve_program,
    ))


def is_closed_target_player_sequence_program(program):
    return is_closed_typed_program(target_player_sequence_runtime_dependencies, program)


COMPARISON_TEMPLATE = "activation-relative-opponent-v1"
COMPARISON_FIELD = "activation_opponent_comparison"


def comparison_profile_blocker(schema, profile, *, template=None):
    """Keep the ordinary controller count and player sequence profiles unchanged."""
    if profile != "commander_review" and (template == COMPARISON_TEMPLATE or COMPARISON_FIELD in (schema or {})):
        return f"profile:activation_opponent_comparison:{profile}"
    return None


class OpponentComparison(str, Enum):
    """Comparisons made only while choosing an activation's opponent."""

    MORE_LIFE = "more_life"
    HAND = "two_more_cards_in_hand"
    CREATURES = "more_creatures"
    GRAVEYARD = "two_fewer_creature_cards"

    def schema(self):
        schema = {COMPARISON_FIELD: self.value, "groups": [
            {"id": "opponent", "zones": ["player"], "categories": ["player"],
             "player_relation": "opponent", "count": 1},
        ]}
        if self is self.GRAVEYARD:
            schema["groups"].append({
                "id": "creature", "zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                "types_any": ["creature"], "colors_none": ["B"], "retain_controller": True,
            })
            schema["same_player_groups"] = [["opponent", "creature"]]
        return schema

    def _result(self, op):
        if self is self.MORE_LIFE:
            if op == "damage":
                return ("R", "cr-120-damage", {"op": "damage", "source": "$source", "target": "$target.0", "amount": 2},
                        ("damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki"))
            return "W", "cr-119-life", {"op": "life", "player": "$controller", "delta": 3}, ("life.change.effect",)
        if self is self.HAND:
            return ("U", "cr-121-drawing-a-card", {"op": "draw", "player": "$controller", "count": 1, "private": True},
                    ("zone.draw.library_to_hand",))
        if self is self.GRAVEYARD:
            return "B", "destroy", {"op": "destroy", "card": "$target.1"}, ("permanent.destroy.effect",)
        from ..fixed_token_production import fixed_creature_token_characteristics, fixed_ordinary_token_name

        token = {"op": "create_token", "controller": "$controller", "name": fixed_ordinary_token_name("Beast"),
                 "quantity": 1, "characteristics": fixed_creature_token_characteristics(
                     ("Creature",), "Beast", ["G"], "2", "2",
                 )}
        return "G", "cr-111-tokens", token, ("token.creation.fixed_definition",)

    def dependencies(self, effects, schema, mechanics, cost):
        from ..compiler.activated_costs import _TAP_ONLY_COST
        from ..replacement.immutable import thaw_value
        from ..util import stable_json

        if (stable_json(thaw_value(schema)) != stable_json(self.schema()) or len(effects) != 1
                or "cr-115-targets" not in mechanics):
            return ()
        color, mechanic, expected, required = self._result(effects[0].get("op"))
        price = {**_TAP_ONLY_COST, "text": "{" + color + "}, {T}", "mana": {**_TAP_ONLY_COST["mana"], color: 1}}
        if (stable_json(thaw_value(cost)) != stable_json(price) or mechanic not in mechanics
                or stable_json(thaw_value(effects[0])) != stable_json(expected)):
            return ()
        return ("activation.condition.public_query", "target.revalidate_resolution", *required)

    def total(self, host, seat):
        if self is self.MORE_LIFE:
            return host.state.players[seat].life
        from ..activation_condition_model import ActivationCondition, ActivationConditionKind
        from ..object_predicate import ObjectQuerySpec
        from .activation.conditions import _public_query_count

        if self is self.HAND:
            query = ObjectQuerySpec(zones=("hand",))
        else:
            zone = "battlefield" if self is self.CREATURES else "graveyard"
            query = ObjectQuerySpec(zones=(zone,), types_all=("creature",))
        return _public_query_count(host, seat, ActivationCondition(
            ActivationConditionKind.PUBLIC_QUERY_COUNT, minimum=0, query=query,
        ))

    def qualifies(self, own, other):
        if own is None or other is None:
            return False
        if self is self.GRAVEYARD:
            return own - other >= 2
        return other - own >= (2 if self is self.HAND else 1)


def filter_compared_opponents(host, controller, schema, candidates):
    """Narrow both sides of linked offers without altering the stack target plan."""
    comparison = OpponentComparison(schema[COMPARISON_FIELD])
    own = comparison.total(host, controller)
    opponents = [seat for seat in candidates["opponent"] if comparison.qualifies(own, comparison.total(host, seat))]
    if comparison is OpponentComparison.GRAVEYARD:
        controllers = {ref: host._target_snapshot(ref)["controller"] for ref in candidates["creature"]}
        candidates["creature"] = [ref for ref, seat in controllers.items() if seat in opponents]
        opponents = [seat for seat in opponents if seat in controllers.values()]
    candidates["opponent"] = opponents


def _compared_opponent_dependencies(program):
    from ..compiler.activated_costs import activated_ability_cost
    from ..replacement.immutable import thaw_value
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    from ..util import stable_json

    schema = program.target_schema or {}
    comparison = OpponentComparison(schema.get(COMPARISON_FIELD))
    required = comparison.dependencies(program.effects, schema, program.coverage, program.cost_schema)
    if (not required or program.event != "activate" or program.active_zone != "battlefield"
            or program.event_condition is not None or program.trigger_limit is not None
            or program.destination is not None or len(program.handlers) != 1):
        raise ValueError("Relative opponent comparison requires a complete battlefield activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (program.ability_id != f"ability:{ability.ability_id}" or not ability.compiled_cost
            or not ability.tap_source or ability.mana_ability or ability.sorcery_speed
            or ability.activation_conditions or ability.activation_limit is not None
            or ability.zones != ("battlefield",) or ability.builtin_semantic_key != program.key
            or stable_json(thaw_value(ability.target_schema)) != stable_json(thaw_value(schema))
            or stable_json(activated_ability_cost(ability)) != stable_json(thaw_value(program.cost_schema))):
        raise ValueError("Relative opponent activation lost its verified price or targeting scope")
    return required
