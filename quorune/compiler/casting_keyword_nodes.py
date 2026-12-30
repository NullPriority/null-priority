from __future__ import annotations

"""Ordered dispatch for closed casting-cost keyword productions."""

from .bestow_nodes import fixed_mana_bestow_keyword_node
from .mutate_nodes import mutate_keyword_node
from .flashback_nodes import ordinary_fixed_mana_flashback_keyword_node
from .cast_lifecycle_nodes import fixed_cast_lifecycle_keyword_node
from .combat_entry_activation_nodes import fixed_ninjutsu_keyword_node, fixed_encore_keyword_node
from .myriad_nodes import fixed_myriad_keyword_node
from .public_alternative_cost_nodes import fixed_public_alternative_cost_keyword_node
from .counter_keyword_activation_nodes import fixed_counter_keyword_activation_node
from .conspire_nodes import conspire_static_node
from .casualty_nodes import casualty_static_node
from .bargain_nodes import bargain_static_node


def casting_keyword_node(*, record, face_id, printed_power, **values):
    if values['mechanics'] == ('reinforce',):
        from .announced_reinforce_nodes import announced_reinforce_activation_node
        node = announced_reinforce_activation_node(record=record, **values)
        if node is not None:return node
    if values['mechanics'] == ('bargain',):
        return bargain_static_node(record=record, **{key: value for key, value in values.items() if key != 'mechanics'})
    if values['mechanics'] == ('casualty',):
        return casualty_static_node(record=record, **{key: value for key, value in values.items() if key != 'mechanics'})
    if values['mechanics'] == ('equip',):
        from .nonmana_equip_nodes import fixed_nonmana_equip_keyword_node
        node = fixed_nonmana_equip_keyword_node(record=record, **values)
        if node is not None:
            return node
    from .undaunted_nodes import undaunted_keyword_node
    undaunted = undaunted_keyword_node(**values)
    if undaunted is not None:
        return undaunted
    if values['mechanics'] == ('morph',):
        from .nonmana_morph_nodes import fixed_nonmana_morph_keyword_node
        node = fixed_nonmana_morph_keyword_node(**values)
        if node is not None:
            return node
    if values['mechanics'] == ('cleave',):
        from .cleave_spell_faces import residual_cleave_keyword_node
        return residual_cleave_keyword_node(**values)
    if values['mechanics'] == ('awaken',):
        from .awaken_spell_faces import residual_awaken_keyword_node
        return residual_awaken_keyword_node(**values)
    if values['mechanics'] == ('overload',):
        from .overload_spell_faces import residual_overload_keyword_node
        return residual_overload_keyword_node(**values)
    if values['mechanics'] == ('conspire',):
        return conspire_static_node(record=record, **{key: value for key, value in values.items() if key != 'mechanics'})
    for lower in (mutate_keyword_node, fixed_mana_bestow_keyword_node, ordinary_fixed_mana_flashback_keyword_node):
        node = lower(**values)
        if node is not None:
            return node
    if values["mechanics"] == ("harmonize",):
        from .harmonize_nodes import harmonize_keyword_node

        return harmonize_keyword_node(record=record, **values)
    lifecycle = fixed_cast_lifecycle_keyword_node(record=record, face_id=face_id, **values)
    if lifecycle is not None:
        return lifecycle
    for lower in (fixed_ninjutsu_keyword_node, fixed_encore_keyword_node, fixed_myriad_keyword_node,
            fixed_public_alternative_cost_keyword_node):
        node = lower(**values)
        if node is not None:
            return node
    if values['mechanics'] == ('scavenge',):
        from .dynamic_scavenge_templates import dynamic_scavenge_keyword_node
        node = dynamic_scavenge_keyword_node(record=record, **values, printed_power=printed_power)
        if node is not None:
            return node
    return fixed_counter_keyword_activation_node(**values, printed_power=printed_power)
