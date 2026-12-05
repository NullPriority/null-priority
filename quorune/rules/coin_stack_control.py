from __future__ import annotations

"""A single committed coin flip controls or counters its original selected spell."""

from ..card_programs.admission import program_has_declared_complete_source_admission
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from ..stack_target_change_model import StackSpellControlSpec
from .random_selection import flip_fixed_coin


FIELD = "original_stack_coin_step"
RECEIPT = "original_stack_coin_receipt"
CAPABILITY = "random.coin.target_spell_control_or_counter"
TEMPLATE = "target-spell-coin-control-retarget-or-counter-v1"
_SPELL = StackSpellControlSpec(False)
DEPENDENCIES = (CAPABILITY, "continuous.control.fixed_resolution", "stack.counter.effect",
                "target.revalidate_resolution", "trigger.event.normalized_target_announcement")


def target_schema():
    return _SPELL.target_schema


def instructions():
    return tuple({**effect, FIELD: index} for index, effect in enumerate(_SPELL.effects, start=1))


def coin_stack_control_dependencies(effects, schema):
    if (len(effects) != 2 or native.coin_stack_control_step(effects[0].get(FIELD)) != 1
            or native.coin_stack_control_step(effects[1].get(FIELD)) != 2
            or tuple(map(FrozenMap, effects)) != tuple(map(FrozenMap, instructions()))
            or FrozenMap(schema or {}) != FrozenMap(target_schema()) or type(schema.get("count")) is not int):
        return ()
    return DEPENDENCIES


def bind_coin_stack_control(host, item, effect):
    step = native.coin_stack_control_step(effect.get(FIELD))
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (not step or program is None or (program.event, program.active_zone) != ("resolve", "stack")
            or program.provenance.get("template_id") != TEMPLATE or CAPABILITY not in program.capability_dependencies
            or not coin_stack_control_dependencies(program.effects, program.target_schema)
            or not program_has_declared_complete_source_admission(program)
            or not host.semantic_program_is_current_trusted(program)
            or item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True
            or FrozenMap(effect) != FrozenMap(program.effects[step - 1])):
        raise ValueError("The coin choice lost its original complete resolving spell")
    target_ref = host._semantic_value("$target.0", item)
    target = next((row for row in host.state.stack if row.ref == target_ref), None) if target_ref else None
    if target is None:
        return None
    if target.kind not in {"spell", "spell_copy"} or target.ref == item.ref:
        raise ValueError("The original coin target is not a different announced spell")
    receipt = {"schema_version": 1, "source": item.ref, "target": target.ref, "target_stack_id": target.stack_id,
               "player": item.controller, "won": flip_fixed_coin(
                   seed=host.state.config.seed, instruction_key=f"{item.ref}|0", seat=item.controller)}
    stored = item.context.get(RECEIPT)
    if stored is not None and FrozenMap(stored) != FrozenMap(receipt) or step == 2 and stored is None:
        raise ValueError("The coin choice changed its original spell, target or outcome")
    if step == 2:
        return _SPELL.effects[1] if receipt["won"] else None
    if stored is None:
        item.context[RECEIPT] = dict(receipt)
        message = "won" if receipt["won"] else "lost"
        host._log(item.controller, "coin.flip", f"{item.controller} {message} the coin flip.", receipt, importance=2)
    return _SPELL.effects[0] if receipt["won"] else {"op": "counter_stack_target", "stack": "$target.0"}
