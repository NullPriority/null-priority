from __future__ import annotations

"""Compose a printed trigger-use limit with an independently closed trigger."""

from dataclasses import replace
from . import regex_working_set as re
from typing import Any, Callable, Mapping

from ..permanent_event_state_model import supported_countered_combat_optional_result
from ..rules.controlled_spell_counter import CONTROLLED_SPELL_COUNTER_EVENT
from ..rules.trigger_limits import (TriggerLimitSpec,trigger_limit_capabilities,
    OPTIONAL_RESULT_LIMIT_KIND, ENCHANTMENT_COPY_LIMIT_VERSION, departure_trigger_limit_event,
    supported_enchantment_entry_copy_limit,
    supported_optional_result_limit, supported_trigger_limit_subscriptions)
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..dungeon_progress import DUNGEON_VENTURE_FIELD
from .dependency_gate import dependency_gate, explicit_capabilities_gate
from .ir_model import OracleNode, append_residual

_LIMIT = re.compile(r"(?P<body>.+) This ability triggers only once each turn\.", re.IGNORECASE)
_RESOLUTION_LIMIT = re.compile(r"(?P<body>.+) Do this only once each turn\.", re.IGNORECASE)
_NONCREATURE_HAND_RETURN_GROUP = re.compile(
    r"Whenever one or more noncreature permanents are returned to hand, (?P<body>draw a card\.)",
    re.IGNORECASE,
)
_SACRIFICE_GROUP = re.compile(
    r"(?P<head>(?:When|Whenever) you sacrifice) one or more (?P<other>other )?"
    r"(?P<subject>[^,]+?)(?P<turn> during your turn)?, (?P<result>.+)",
    re.IGNORECASE,
)
_CREATURE_CARD_GRAVEYARD_GROUP = re.compile(
    r"Whenever one or more creature cards are put into your graveyard from anywhere, (?P<result>.+)",
    re.IGNORECASE,
)


def _limited_life_gain_counter_node(line, material_line, arguments):
    normalized = " ".join(material_line.casefold().split())
    if not normalized.startswith("whenever you gain life, you may put that many "):
        return None
    from _quorune_rules_native import native_optional_life_gain_counter_set_text
    from ..rules.optional_life_counters import CONDITION, optional_life_counters_effect
    from ..rules.trigger_limits import LIFE_GAIN_COUNTER_SET_LIMIT_VERSION

    if not native_optional_life_gain_counter_set_text(normalized):
        return None
    limit = TriggerLimitSpec(LIFE_GAIN_COUNTER_SET_LIMIT_VERSION, kind=OPTIONAL_RESULT_LIMIT_KIND).to_dict()
    gate = explicit_capabilities_gate(trigger_limit_capabilities(limit),
        capability_registry=arguments["capability_registry"], capability_profile=arguments["capability_profile"])
    span = arguments["span"]
    residual_ids = (append_residual(arguments["residuals"], kind="dependency_contract", text=line, span=span,
        reason="The optional counter result requires its life-gain amount and once-per-turn usage", blockers=gate.blockers),
    ) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=arguments["node_id"], kind="triggered_ability", text=line, span=span,
        active_zone="battlefield", event="life.gained", event_condition=CONDITION,
        effects=(optional_life_counters_effect(),), trigger_limit=limit, lowerable=True, exact=not residual_ids,
        template_id="fixed-optional-life-gain-counter-set-v1", runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=("cr-603-handling-triggered-abilities", "trigger-event-normalized-life-gain", "cr-122-counters",
                   "fixed-optional-effect-choice", "scalar-effect-amount"),
        residual_ids=residual_ids, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def _limited_mill_token_node(line, material_line, arguments):
    from ..native_rules import native

    if not native.OutcomeTemplates.committed_nonland_mill_optional_token_text(" ".join(material_line.split())):
        return None
    from ..rules.committed_nonland_mill import (
        MILL_EVENT, MILL_MECHANIC, MILL_OPTIONAL_TOKEN_TEMPLATE,
        committed_mill_optional_token_effect, committed_mill_trigger_condition,
    )
    from ..rules.trigger_limits import MILL_OPTIONAL_TOKEN_LIMIT_VERSION

    limit = TriggerLimitSpec(MILL_OPTIONAL_TOKEN_LIMIT_VERSION, OPTIONAL_RESULT_LIMIT_KIND).to_dict()
    gate = explicit_capabilities_gate(trigger_limit_capabilities(limit),
        capability_registry=arguments["capability_registry"], capability_profile=arguments["capability_profile"])
    span = arguments["span"]
    pending = (append_residual(arguments["residuals"], kind="dependency_contract", text=line, span=span,
        reason="The optional tokens require the sealed Mill total and once-per-turn result authority",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=arguments["node_id"], kind="triggered_ability", text=line, span=span,
        active_zone="battlefield", event=MILL_EVENT, event_condition=committed_mill_trigger_condition(),
        effects=(committed_mill_optional_token_effect(),), trigger_limit=limit, lowerable=True, exact=not pending,
        template_id=MILL_OPTIONAL_TOKEN_TEMPLATE, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=("cr-603-handling-triggered-abilities", "cr-111-tokens", "fixed-token-production",
                   "fixed-optional-effect-choice", MILL_MECHANIC),
        residual_ids=pending, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def limited_trigger_node(*, line: str, material_line: str, compile_inner: Callable[..., OracleNode | None],
                         arguments: Mapping[str, Any]) -> OracleNode | None:
    resolution_match = _RESOLUTION_LIMIT.fullmatch(material_line)
    match = resolution_match or _LIMIT.fullmatch(material_line)
    if match is None:
        return None
    if resolution_match is not None:
        if mill_tokens := _limited_mill_token_node(line, material_line, arguments):
            return mill_tokens
        if life_counters := _limited_life_gain_counter_node(line, material_line, arguments):
            return life_counters
    if resolution_match is None:
        if departure_draw := _graveyard_departure_draw_node(line, match["body"], arguments):
            return departure_draw
        grouped_copy = _graveyard_entry_copy_trigger(line, match["body"], arguments)
        if grouped_copy is not None:
            return grouped_copy
    inner_arguments = dict(arguments)
    private_residuals = []
    material = match["body"]
    group = _SACRIFICE_GROUP.fullmatch(material) if resolution_match is None else None
    graveyard_group = _CREATURE_CARD_GRAVEYARD_GROUP.fullmatch(material) if resolution_match is None else None
    own_turn_creature_arrival = None
    if resolution_match is None and graveyard_group is None:
        from ..native_rules import native

        own_turn_creature_arrival = native.own_turn_creature_graveyard_arrival_body(material)
    if group is not None:
        plural = group["subject"].casefold()
        if not plural.endswith("s"):
            return None
        subject = plural.removesuffix("s")
        article = "another" if group["other"] else "a"
        material = f"{group['head']} {article} {subject}{group['turn'] or ''}, {group['result']}"
    if graveyard_group is not None or own_turn_creature_arrival is not None:
        result = graveyard_group["result"] if graveyard_group is not None else own_turn_creature_arrival
        material = f"Whenever a creature card is put into your graveyard from anywhere, {result}"
    hand_return_group = _NONCREATURE_HAND_RETURN_GROUP.fullmatch(material) if resolution_match is None else None
    if hand_return_group is not None:
        material = f"Whenever a noncreature permanent is returned to hand, {hand_return_group['body']}"
    inner_arguments.update(line=match["body"], material_line=material, residuals=private_residuals)
    node = compile_inner(**inner_arguments)
    if (node is None or not node.exact or node.kind != "triggered_ability"
            or node.active_zone != "battlefield" or node.trigger_limit is not None
            or node.event == CONTROLLED_SPELL_COUNTER_EVENT):
        return None
    if group is not None:
        # The existing usage claim suppresses every later matching sacrifice.
        # These fixed results never read an individual sacrificed object.
        if node.event != "permanent.sacrificed" or len(node.effects) != 1:
            return None
        effect = node.effects[0]
        if not (
            effect.get("op") == "grant_declaration_restriction_until_end_of_turn"
            or effect.get("op") == "damage_each_opponent" and type(effect.get("amount")) is int
        ):
            return None
    if graveyard_group is not None:
        # The first eligible arrival consumes the turn's trigger use. The fixed
        # result does not depend on which card or how many cards moved.
        if (node.event != "card.enter_graveyard" or node.target_schema is not None or len(node.effects) != 1
                or node.effects[0].get("op") != "choose_option" or DUNGEON_VENTURE_FIELD not in node.effects[0]):
            return None
    if own_turn_creature_arrival is not None:
        from ..rules.token_creation_capability_shapes import token_definition_payload_dependencies

        if (node.event != "card.enter_graveyard" or node.target_schema is not None or len(node.effects) != 1
                or node.effects[0].get("op") != "create_token"
                or "token.creation.fixed_definition" not in token_definition_payload_dependencies(node.effects[0])):
            return None
        # A fixed token result cannot observe the arrival count. The trigger's
        # incarnation-scoped usage suppresses all later eligible arrivals.
        node = replace(node, event_condition={"all": [
            node.event_condition,
            {"field": "source_controller_is_active_player", "op": "eq", "value": True},
        ]})
    if hand_return_group is not None:
        from .qualified_zone_event_bindings import noncreature_hand_return_condition

        if (node.event != "permanent.leave" or node.event_condition != noncreature_hand_return_condition()
                or node.target_schema is not None
                or tuple(node.effects) != ({"op": "draw", "player": "$controller", "count": 1, "private": True},)):
            return None
    if resolution_match is not None:
        if not supported_trigger_limit_subscriptions(node.event, node.event_condition):
            return None
        if supported_countered_combat_optional_result(node):
            limit = TriggerLimitSpec(4, kind=OPTIONAL_RESULT_LIMIT_KIND)
        elif supported_enchantment_entry_copy_limit(node):
            limit = TriggerLimitSpec(ENCHANTMENT_COPY_LIMIT_VERSION, kind=OPTIONAL_RESULT_LIMIT_KIND)
        elif supported_optional_result_limit(node):
            limit = TriggerLimitSpec(3, kind=OPTIONAL_RESULT_LIMIT_KIND)
        else:
            return None
    elif supported_trigger_limit_subscriptions(node.event,node.event_condition):limit=TriggerLimitSpec()
    elif departure_trigger_limit_event(node.event,node.event_condition):limit=TriggerLimitSpec(2,source_scope='event_incarnation')
    else:return None
    gate = dependency_gate(mechanics=node.mechanics, effects=node.effects, target_schema=node.target_schema,
        trusted_mechanics=arguments["trusted_mechanics"], capability_registry=arguments["capability_registry"],
        capability_profile=arguments["capability_profile"], explicit_capabilities=(*node.capability_dependencies,*trigger_limit_capabilities(limit.to_dict())))
    residual_ids = ()
    if gate.blockers:
        residual_ids = (append_residual(arguments["residuals"],kind="dependency_contract",text=line,span=node.span,
            reason="trigger use limit depends on untrusted capability contracts",blockers=gate.blockers),)
    closure = gate.closure
    return replace(node,text=line,trigger_limit=limit.to_dict(),exact=not gate.blockers,
        runtime_coverage=tuple(dict.fromkeys((*node.runtime_coverage,CURRENT_ABILITY_FRAGMENT_COVERAGE))),
        residual_ids=residual_ids,capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)


def _graveyard_entry_copy_trigger(line, body, arguments):
    from ..rules.unpaid_creature_entry import GRAVEYARD_COPY_DEPS, graveyard_copy_condition, graveyard_copy_effect

    material = " ".join(body.casefold().replace("’", "'").split())
    if material != ("whenever one or more other creatures you control enter, if they entered or were cast "
                    "from a graveyard, create a token that's a copy of one of them."):
        return None
    effects = (graveyard_copy_effect(),)
    gate = dependency_gate(mechanics=(), effects=effects, target_schema=None,
        trusted_mechanics=arguments["trusted_mechanics"], capability_registry=arguments["capability_registry"],
        capability_profile=arguments["capability_profile"], explicit_capabilities=GRAVEYARD_COPY_DEPS)
    residual_ids = ()
    if gate.blockers:
        residual_ids = (append_residual(arguments["residuals"], kind="dependency_contract", text=line,
            span=arguments["span"], reason="Grouped entry copying requires its complete typed trigger",
            blockers=gate.blockers),)
    closure = gate.closure
    return OracleNode(node_id=arguments["node_id"], kind="triggered_ability", text=line, span=arguments["span"],
        active_zone="battlefield", event="permanent.enter", lowerable=True, exact=not gate.blockers,
        template_id="grouped-graveyard-creature-entry-copy-v1", effects=effects,
        event_condition=graveyard_copy_condition(), trigger_limit=TriggerLimitSpec().to_dict(),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"),
        residual_ids=residual_ids, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)


def _graveyard_departure_draw_node(line, body, arguments):
    from _quorune_rules_native import native_own_turn_graveyard_departure_draw
    from ..rules.event_subscriptions import GRAVEYARD_DEPARTURE_LOOKBACK_EVENT
    from ..rules.grouped_graveyard_departure import DEPARTURE_DRAW_COVERAGE, DEPARTURE_DRAW_DEPENDENCIES, DEPARTURE_DRAW_TEMPLATE
    from .dependency_gate import explicit_capabilities_gate

    parsed = native_own_turn_graveyard_departure_draw(body, re)
    if parsed is None:
        return None
    condition, effect = parsed
    gate = explicit_capabilities_gate(DEPARTURE_DRAW_DEPENDENCIES, capability_registry=arguments["capability_registry"],
                                     capability_profile=arguments["capability_profile"])
    residual_ids = (append_residual(arguments["residuals"], kind="dependency_contract", text=line, span=arguments["span"],
        reason="Own-turn graveyard departure draw requires the public lookback, use-limit and private draw owners",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=arguments["node_id"], kind="triggered_ability", text=line, span=arguments["span"], active_zone="battlefield",
        event=GRAVEYARD_DEPARTURE_LOOKBACK_EVENT, lowerable=True, exact=not gate.blockers,
        template_id=DEPARTURE_DRAW_TEMPLATE, effects=(effect,), event_condition=condition,
        trigger_limit=TriggerLimitSpec().to_dict(),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch", DEPARTURE_DRAW_COVERAGE),
        mechanics=("cr-603-handling-triggered-abilities", "cr-121-drawing-a-card"),
        residual_ids=residual_ids, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
