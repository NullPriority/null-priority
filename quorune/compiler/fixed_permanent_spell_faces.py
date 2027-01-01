"""Whole-face templates over registered permanent target and sweep operations."""
from __future__ import annotations

from . import regex_working_set as re
from .gated_node import build_gated_spell_face
from ..object_predicate import ObjectQuerySpec


_REVALIDATE = "target.revalidate_resolution"
_COUNTERS = "counter.producer.fixed_effect"
_MODIFY = "continuous.resolution.fixed_characteristics_until_end_of_turn"


def _battlefield_target(types: list[str], *, controller: str | None = None,
                        excluded: list[str] | None = None) -> dict:
    target = {"count": 1, "categories": ["permanent"], "zones": ["battlefield"], "types_any": types}
    if controller is not None:
        target["controller_relation"] = controller
    if excluded is not None:
        target["types_none"] = excluded
    return target


def _counters(amount: int) -> dict:
    return {"op": "place_counters", "card": "$target.0", "counter": "+1/+1",
            "amount": amount, "source": "$source"}


def _fortify_and_untap(_: object) -> tuple[dict, ...]:
    return (_counters(2), {"op": "untap", "card": "$target.0"}, {
        "op": "grant_keyword_until_end_of_turn", "card": "$target.0", "keyword": "Hexproof",
    })


def _animate_artifact(_: object) -> tuple[dict, ...]:
    return ({"op": "apply_source_characteristics_until_end_of_turn", "card": "$target.0",
             "target_artifact_animation": "indefinite_zero"}, _counters(4))


def _sweep_equal_mana_value(_: object) -> tuple[dict, ...]:
    query = ObjectQuerySpec(zones=("battlefield",),
                            types_any=("artifact", "creature", "enchantment")).to_dict()
    return ({"op": "destroy_all", "source": "$source", "set": {
        "controller_relation": "any", "target_controller": None, "exclude_source": False, "query": query,
        "mana_value_filter": {
            "comparison": "equal", "schema_version": 1,
            "value": {"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 1},
        },
    }},)


def compile_fixed_permanent_spell_face(*, face_id, face_name, oracle_text, material_rows,
                                      capability_registry, capability_profile, residuals):
    templates = (
        (
            r"Put two [+]1/[+]1 counters on target creature and untap it[.] "
            r"It gains hexproof until end of turn[.]",
            "fortify-untap-and-protect-creature-v1", _fortify_and_untap,
            _battlefield_target(["creature"]),
            (_REVALIDATE, _COUNTERS, "permanent.untap.effect", _MODIFY, "target.protection.hexproof_permanent"),
            ("cr-122-counters", "tap-and-untap", "hexproof", "cr-611-continuous-effects", "cr-115-targets"),
        ),
        (
            r"Target noncreature artifact you control becomes a 0/0 artifact creature[.] "
            r"Put four [+]1/[+]1 counters on it[.]",
            "animate-controlled-artifact-and-fortify-v1", _animate_artifact,
            _battlefield_target(["artifact"], controller="you", excluded=["creature"]),
            (_REVALIDATE, _COUNTERS, _MODIFY, "target.permanent.characteristic_predicate",
             "continuous.resolution.target_artifact_animation"),
            ("fixed-target-artifact-animation", "cr-611-continuous-effects", "cr-122-counters", "cr-115-targets"),
        ),
        (
            r"Destroy each artifact, creature, and enchantment with mana value X[.]",
            "destroy-permanent-type-union-equal-announced-mana-value-v1", _sweep_equal_mana_value,
            None,
            ("permanent.destroy.fixed_set", "state_query.permanent.mana_value_filter",
             "quantity_expression.declared_effect_amount"),
            ("destroy", "declared-effect-amount"),
        ),
    )
    for pattern, template, effects, targets, dependencies, mechanics in templates:
        face = build_gated_spell_face(
            face_id=face_id, face_name=face_name, oracle_text=oracle_text, material_rows=material_rows,
            pattern=re.compile(pattern, re.IGNORECASE), template_id=template,
            dependencies=dependencies, capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals,
            effects_fn=effects, target_schema=targets, mechanics=mechanics,
            reason="The complete printed face needs its ordered permanent effects.",
        )
        if face is not None:
            return face
    return None
