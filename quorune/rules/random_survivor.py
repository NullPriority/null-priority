"""Choose an untargeted creature from the current battlefield at resolution."""

from ..affected_permanents import AffectedPermanentSetSpec, select_affected_permanents
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from .random_selection import sample_identity_rows


def random_set():
    return AffectedPermanentSetSpec(ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
                                   random_survivor="$random")


def bind_random_survivor(host, item, effect):
    if effect.get("op") != "destroy_all" or "random_survivor" not in effect.get("set", {}):
        return effect
    program = host.semantics.get(item.semantic_key)
    expected = {"op": "destroy_all", "source": "$source", "set": random_set().to_dict()}
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True
            or program.target_schema is not None or len(program.effects) != 1
            or FrozenMap(effect) != FrozenMap(expected) or FrozenMap(program.effects[0]) != FrozenMap(expected)):
        raise ValueError("Random exemption requires the complete resolving destruction spell")
    rows = select_affected_permanents(host.affected_permanent_object_rows(item.controller),
        AffectedPermanentSetSpec(random_set().query), actor=item.controller, active_seats=host.active_seats,
        apnap_order=host.apnap_order())
    chosen = sample_identity_rows([{"object_id": r.object_id, "ref": r.ref} for r in rows], 1,
        seed=host.state.config.seed, instruction_key=item.ref, namespace="random-survivor", seat=item.controller)
    if chosen:
        host._log(item.controller, "permanent.random_choice", "Chose a creature at random.",
                  {"object": chosen[0]["ref"], "stack": item.ref}, importance=2)
    return {**effect, "set": {**effect["set"], "random_survivor": chosen[0]["object_id"] if chosen else "$empty"}}
