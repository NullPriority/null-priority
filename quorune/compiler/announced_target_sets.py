from __future__ import annotations

"""Mana-announced X target sets over existing single-target productions."""

from copy import deepcopy
from . import regex_working_set as re
from typing import Any

from ..query_effect_amount_model import CastXAmountSpec
from ..target_cardinality import AnnouncedTargetCardinality, ANNOUNCED_TARGET_SET_CAPABILITY
from .fixed_homogeneous_target_sets import (
    _compiled_singular, _OPERATION_LIFT, _singularize_subject,
)


ANNOUNCED_TARGET_SET_MECHANIC = "mana-announced-target-set"
_PATTERN = re.compile(
    r"(?P<verb>destroy|exile|tap|untap|return) (?P<up_to>up to )?(?P<twice>twice )?X "
    r"(?P<other>other )?target (?P<subject>[^.]+)\.?", re.IGNORECASE,
)


def _announced_characteristic_targets(text):
    from .target_characteristic_sets import target_characteristic_set_template

    match = re.fullmatch(r'(?P<prefix>Until end of turn, )?(?P<up_to>up to )?X '
        r'(?P<body>(?:other )?target .+)', ' '.join(text.strip().split()), re.I)
    if match is None:
        return None
    prototype = (match['prefix'] or '') + ('Up to two ' if match['up_to'] else 'Two ') + match['body']
    compiled = target_characteristic_set_template(prototype)
    if compiled is None or len(compiled[1]) != 1:
        return None
    effect = deepcopy(dict(compiled[1][0])); schema = deepcopy(dict(compiled[2]))
    if schema.pop('up_to' if match['up_to'] else 'count', None) != 2:
        return None
    schema['count_parameter'] = AnnouncedTargetCardinality(selection='up_to' if match['up_to'] else 'exact').to_dict()
    effect.update(maximum_targets=CastXAmountSpec().to_dict(), announced_target_count=True)
    return (compiled[0] + '-mana-x-v1', (effect,), schema,
        tuple(dict.fromkeys((*compiled[3], ANNOUNCED_TARGET_SET_MECHANIC, 'cr-115-targets'))))


def announced_target_set_effect_template(text: str) -> Any:
    """Lower cardinality only; the caller must establish mana-announced X."""

    normalized = " ".join(text.strip().split())
    if re.fullmatch(r"up to X target creatures phase out\.?", normalized, re.IGNORECASE):
        from ..phasing_model import PHASE_OUT_MECHANIC, announced_phase_out_effect

        schema = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
                  "count_parameter": AnnouncedTargetCardinality(selection="up_to").to_dict()}
        return ("announced-creature-set-phase-out-v1", (announced_phase_out_effect(),), schema,
                (PHASE_OUT_MECHANIC, ANNOUNCED_TARGET_SET_MECHANIC, "cr-115-targets"))
    from .linked_exile_return_templates import announced_artifact_creature_return_template

    if linked_return := announced_artifact_creature_return_template(normalized):
        name, effects, schema, mechanics = linked_return
        return name, effects, schema, (*mechanics, ANNOUNCED_TARGET_SET_MECHANIC)
    characteristic = _announced_characteristic_targets(text)
    if characteristic is not None:
        return characteristic
    match = _PATTERN.fullmatch(" ".join(text.strip().split()))
    if match is None:
        return None
    verb = match["verb"].casefold()
    subject = match["subject"]
    singular = (verb + (" another target " if match["other"] else " target ")
        + _singularize_subject(subject) + ".")
    compiled = _compiled_singular(verb, singular)
    if compiled is None or len(compiled[1]) != 1:
        return None
    effect = compiled[1][0]
    reanimation = (
        effect.get("op") == "reanimate"
        and set(effect) == {"op", "card", "controller", "tapped"}
        and effect.get("controller") == "$controller"
        and effect.get("tapped") is False
        and effect.get("card") == "$target.0"
        and compiled[2].get("owner_relation") == "you"
        and compiled[2].get("types_any") == ["creature"]
    )
    if not reanimation and (
        set(effect) != {"op", "card"}
        or effect.get("card") != "$target.0"
        or effect.get("op") not in _OPERATION_LIFT
    ):
        return None
    twice = bool(match["twice"])
    if twice and (effect["op"] != "exile_public_graveyard_card" or not match["up_to"]):
        return None
    schema = deepcopy(dict(compiled[2]))
    if schema.pop("count", None) != 1:
        return None
    coefficient = 2 if twice else 1
    count = AnnouncedTargetCardinality(
        selection="up_to" if match["up_to"] else "exact",
        schema_version=4 if twice else 1,
        coefficient=coefficient,
    )
    schema["count_parameter"] = count.to_dict()
    if "from a single graveyard" in subject.casefold():
        if effect["op"] != "exile_public_graveyard_card":
            return None
        schema["same_owner"] = True
    maximum = CastXAmountSpec(coefficient=coefficient, schema_version=2 if twice else 1)
    lifted = {"op": _OPERATION_LIFT[effect["op"]], "cards": "$targets",
        "maximum_targets": maximum.to_dict(), "announced_target_count": True}
    mechanics = (*compiled[3], ANNOUNCED_TARGET_SET_MECHANIC, "cr-115-targets")
    if reanimation:
        from .reanimation_templates import FIXED_TARGET_REANIMATION_SET_MECHANIC
        lifted.update(schema_version=2, battlefield_controller="actor", battlefield_tapped=False)
        mechanics = (*mechanics, FIXED_TARGET_REANIMATION_SET_MECHANIC)
    return (compiled[0] + "-mana-x-target-set-v1", (lifted,), schema,
        tuple(dict.fromkeys(mechanics)))


def announced_target_clause_compiler(compile_atomic, *, compile_amount=None):
    """Compose the target leaf with independently owned result clauses."""
    def compile_clause(text):
        atomic = compile_atomic(text)
        if atomic[0] is not None:
            return atomic
        return (
            announced_target_set_effect_template(text)
            or (compile_amount(text) if compile_amount is not None else None)
            or atomic
        )
    return compile_clause
