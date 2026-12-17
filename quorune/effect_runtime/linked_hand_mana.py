from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..rules.linked_hand_copy_cast import (
    IMPRINT_CHOICE, PAIR_FIELD, effect_pair, instant_imprint_eligible, linked_hand_copy_requirements,
)
from ..linked_ability_exile_state import exile_for_linked_ability
from ..rules.linked_hand_mana_model import PAIR, imprint_pair, imprintable_types
from ..linked_library_imprint_model import library_imprint_source
from ..rules.linked_hand_mana import linked_hand_mana_program_dependencies
from ..rules.nonland_imprint_cost import (
    PAIR as NONLAND_PAIR, nonland_imprint_eligible, nonland_imprint_pair, nonland_imprint_cost_program_dependencies,
)


def apply_linked_hand_imprint(host, effect, *, actor, reason):
    from ..rules import imprint_tokens as tokens
    present = {PAIR, PAIR_FIELD, NONLAND_PAIR, tokens.FIELD}.intersection(effect)
    if len(present) != 1:
        raise GameRuleError("A linked hand imprint requires one ability pair")
    pair_field, = present
    fields = {"op", pair_field, "card", "incarnation", "imprint_stack"}
    if set(effect) - {"reason", "_runtime_source", "_replacement_selections"} != fields:
        raise GameRuleError("Linked hand imprint commit has closed fields")
    item = next((item for item in host.state.stack if item.ref == effect["imprint_stack"]), None)
    try:
        if pair_field == tokens.FIELD:
            source, pair = _hand_imprint_trigger_source(host, item, actor, tokens.requirements, tokens.pair_of)
        elif pair_field == PAIR_FIELD:
            source, pair = _hand_imprint_trigger_source(host, item, actor, linked_hand_copy_requirements,
                lambda imprint: effect_pair(imprint, IMPRINT_CHOICE))
        elif pair_field == NONLAND_PAIR:
            source, pair = _hand_imprint_trigger_source(host, item, actor, nonland_imprint_cost_program_dependencies,
                                                      nonland_imprint_pair)
        else:
            source = library_imprint_source(item, actor=actor)
            program = host.semantics.get(item.semantic_key)
            if program is None or not linked_hand_mana_program_dependencies(program):
                raise ValueError("Linked hand imprint lost its original program")
            pair = imprint_pair(program.effects[0])
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if effect[pair_field] != pair:
        raise GameRuleError("Linked hand imprint changed its ability pair")
    card = host._resolve_object(actor, effect["card"], zones={"hand"}, owned_only=True)
    data = host._effective_card_data(card)
    types, _, _ = host._type_parts(data.get("type_line", ""))
    if pair_field == tokens.FIELD:
        op = host.semantics.get(item.semantic_key).effects[0]["op"]
        eligible = card.is_card_object and tokens.KINDS.get(op) in types
    elif pair_field == PAIR_FIELD:
        eligible = instant_imprint_eligible(types, data.get("mana_value"), physical=card.is_card_object)
    elif pair_field == NONLAND_PAIR:
        eligible = nonland_imprint_eligible(types, physical=card.is_card_object)
    else:
        eligible = imprintable_types(types)
    if card.logical_object_id != effect["incarnation"] or not eligible:
        raise GameRuleError("Linked hand imprint lost its selected hand card")
    return exile_for_linked_ability(host, card=card, source=source, ability_pair=pair, reason=reason,
        replacement_selections=tuple(effect.get("_replacement_selections") or ()))


def _hand_imprint_trigger_source(host, item, actor, requirements, read_pair):
    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor or not item.context.get("currently_resolving")):
        raise ValueError("Linked instant imprint requires its original resolving trigger")
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not requirements(program)):
        raise ValueError("Linked hand imprint lost its original program")
    return (ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id")),
            read_pair(program.effects[0]))
