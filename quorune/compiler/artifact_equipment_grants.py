from __future__ import annotations

"""Closed compiler for the 4-card artifact-to-Equipment conversion family."""

from copy import deepcopy
from . import regex_working_set as re

from ..ability_fragments import GrantedActivatedAbilitySpec, ability_fragment_to_dict
from ..object_predicate import ObjectQuerySpec
from ..rules.attachment_actions import fixed_equip_ability_spec
from ..semantic_runtime.artifact_equipment_grants import (
    ARTIFACT_EQUIPMENT_CONVERSION_CAPABILITY,
    ARTIFACT_EQUIPMENT_CONVERSION_HANDLER,
    EQUIPMENT_SUBTYPE_OPERATION,
    ArtifactEquipmentConversionHandler,
)
from .continuous_templates import _attached_modifier
from .oracle_source_text import without_ability_word_label
from .static_runtime_nodes import runtime_handler_node
from .descriptor_template_common import descriptor_envelope


_CLOSED_SUBJECTS = {
    "clues you control": ObjectQuerySpec(
        zones=("battlefield",), types_all=("artifact",), subtypes_all=("clue",)
    ),
    "blood tokens you control": ObjectQuerySpec(
        zones=("battlefield",),
        types_all=("artifact",),
        subtypes_all=("blood",),
        token=True,
    ),
    "treasures you control": ObjectQuerySpec(
        zones=("battlefield",), types_all=("artifact",), subtypes_all=("treasure",)
    ),
    "noncreature, non-equipment artifacts you control": ObjectQuerySpec(
        zones=("battlefield",),
        types_all=("artifact",),
        excluded_types=("creature",),
        excluded_subtypes=("equipment",),
    ),
}
_EQUIPMENT_LINE = re.compile(
    r'(?P<subject>.+?) are Equipment in addition to their other types and have '
    r'"(?P<static>Equipped creature gets \+[1-9][0-9]*/\+[0-9]+),?"'
    r'(?:\s+and\s+|\s*,\s*|\s+)(?P<equips>equip .+?(?:,\s+and\s+equip .+?)?)\.?',
    re.IGNORECASE,
)


def artifact_equipment_conversion_shell(text: str):
    cleaned = without_ability_word_label(" ".join(text.strip().split()))
    if cleaned is None:
        return None
    match = _EQUIPMENT_LINE.fullmatch(cleaned)
    if match is None:
        return None
    predicate = _CLOSED_SUBJECTS.get(match["subject"].casefold())
    if predicate is None:
        return None
    equip_parts = [
        part.strip().rstrip(".,")
        for part in re.split(r",\s+and\s+|\s+and\s+", match["equips"], flags=re.IGNORECASE)
        if part.strip()
    ]
    if not 1 <= len(equip_parts) <= 2:
        return None
    equip_specs = []
    for raw_equip in equip_parts:
        cap = raw_equip[0].upper() + raw_equip[1:]
        spec = fixed_equip_ability_spec(cap)
        if spec is None or spec.nonmana or spec.once_per_turn or spec.planeswalker:
            return None
        equip_specs.append((cap, spec))
    target = {
        "kind": "fixed_query",
        "controller": "source_controller",
        "exclude_source": False,
        "predicate": predicate.to_dict(),
    }
    modifier = _attached_modifier()
    modifier["type_operations"] = [dict(op) for op in EQUIPMENT_SUBTYPE_OPERATION]
    return target, modifier, match["static"].rstrip(".,") + ".", tuple(equip_specs)


def _restricted_equip_fragment(face_id: str, line: int, slot: int, cap: str, spec):
    target_subtypes = spec.target_schema.get("subtypes_any", ())
    subtype = target_subtypes[0].title() if len(target_subtypes) == 1 else "creature"
    mana_match = re.fullmatch(r"\{([1-9][0-9]*)\}", spec.cost_text)
    if mana_match is None:
        return None
    cost_int = int(mana_match.group(1))
    ability_id = f"ability:granted:{face_id}:n{line}:quote:{slot}"
    semantic_key = f"granted:equip:{subtype.casefold()}:{cost_int}:{face_id}:n{line}:s{slot}"
    effect_text = (
        f"Attach this Equipment to target {subtype} you control. "
        "Activate only as a sorcery."
    )
    fragment = GrantedActivatedAbilitySpec(
        ability_id=ability_id,
        semantic_key=semantic_key,
        cost_text=spec.cost_text,
        effect_text=effect_text,
        mana=(("GENERIC", cost_int),),
        sorcery_speed=True,
    )
    return ability_fragment_to_dict(fragment)


def _compile_artifact_equip_slot(
    *, values, base_args, compiled, compile_pair, equip_keyword_catalog_node, offset: int, cap: str, spec,
):
    if spec.restricted:
        frag = _restricted_equip_fragment(values["face_id"], values["line"], offset, cap, spec)
        if frag is None:
            return None
        return frag, ("attachment.equip.fixed_restricted",), None

    inner = (
        f"{spec.cost_text}: Attach this Equipment to target creature you control. "
        "Activate only as a sorcery."
    )
    from dataclasses import replace as dc_replace
    from ..oracle_ir import compile_oracle_card as _compile_card

    def _compile_equip_inner(**inner_vals):
        token = dc_replace(
            values["record"],
            name="Granted Equipment",
            type_line="Artifact — Equipment",
            oracle_text=inner,
            mana_cost="",
            mana_value=0,
            power=None,
            toughness=None,
            loyalty=None,
            defense=None,
            keywords=(),
            layout="normal",
            faces=(),
            raw={},
        )
        inner_ir = _compile_card(
            token,
            capability_registry=values["capability_registry"],
            capability_profile=values["capability_profile"],
        )
        if inner_ir.status != "exact" or len(inner_ir.faces) != 1 or len(inner_ir.faces[0].nodes) != 1:
            return None
        node = dc_replace(
            inner_ir.faces[0].nodes[0],
            node_id=inner_vals["node_id"],
            span=inner_vals["span"],
        )
        return equip_keyword_catalog_node(
            node,
            cost_text=spec.cost_text,
            registry=values["capability_registry"],
            profile=values["capability_profile"],
        )

    equip_args = {**base_args, "compile_inner": _compile_equip_inner}
    equip_pair = compile_pair(
        **equip_args,
        node_id=f"{values['node_id']}:quoted-ability:{offset}",
        quoted=inner,
        compile_shell=compiled,
        runtime_coverage="artifact_equipment_conversion_grant",
        dependency_reason=(
            "Artifact-to-Equipment conversion requires the closed Equipment conversion capability"
        ),
        residuals=[],
    )
    if equip_pair is None or not equip_pair[0].handlers:
        return None
    equip_shell, equip_node = equip_pair
    return (
        equip_shell.handlers[0]["modifier"]["add_ability_fragments"][0],
        equip_shell.capability_dependencies,
        equip_node,
    )


def artifact_equipment_conversion_nodes(**values):
    shell = artifact_equipment_conversion_shell(values["material_line"])
    if shell is None:
        return None
    target, modifier, static_quote, equip_specs = shell
    from .attached_granted_ability_nodes import _compile_granted_ability_pair
    from .granted_keyword_activation_nodes import equip_keyword_catalog_node

    handler = ArtifactEquipmentConversionHandler()
    required = set(handler.capability_dependencies)
    template = "continuous-artifact-equipment-conversion-v1"
    fragments = []
    nodes = []

    def compiled(fragment, dependencies):
        return (
            template,
            descriptor_envelope(
                ARTIFACT_EQUIPMENT_CONVERSION_HANDLER,
                "characteristics.evaluate",
                target=target,
                modifier={**deepcopy(modifier), "add_ability_fragments": [dict(fragment)]},
            ),
            tuple(sorted(required | set(dependencies))),
        )

    base_args = {
        k: values[k]
        for k in (
            "record",
            "face_id",
            "line",
            "material_line",
            "span",
            "trusted_mechanics",
            "capability_registry",
            "capability_profile",
            "compile_inner",
            "effect_template",
            "trigger_effect_template",
            "material_line_for",
        )
    }

    # Slot 1: static "Equipped creature gets +X/+0."
    static_pair = _compile_granted_ability_pair(
        **base_args,
        node_id=f"{values['node_id']}:quoted-ability:1",
        quoted=static_quote,
        compile_shell=compiled,
        runtime_coverage="artifact_equipment_conversion_grant",
        dependency_reason=(
            "Artifact-to-Equipment conversion requires the closed Equipment conversion capability"
        ),
        residuals=[],
    )
    if static_pair is None:
        return None
    static_shell, static_node = static_pair
    if not static_shell.handlers:
        return None
    fragments.append(static_shell.handlers[0]["modifier"]["add_ability_fragments"][0])
    nodes.append(static_node)

    # Slots 2..3: equip {N} and/or equip <Subtype> {N}.
    for offset, (cap, spec) in enumerate(equip_specs, start=2):
        slot = _compile_artifact_equip_slot(
            values=values,
            base_args=base_args,
            compiled=compiled,
            compile_pair=_compile_granted_ability_pair,
            equip_keyword_catalog_node=equip_keyword_catalog_node,
            offset=offset,
            cap=cap,
            spec=spec,
        )
        if slot is None:
            return None
        frag, deps, equip_node = slot
        fragments.append(frag)
        required.update(deps)
        if equip_node is not None:
            nodes.append(equip_node)

    required.update(static_shell.capability_dependencies)

    descriptor = descriptor_envelope(
        ARTIFACT_EQUIPMENT_CONVERSION_HANDLER,
        "characteristics.evaluate",
        target=target,
        modifier={**modifier, "add_ability_fragments": fragments},
    )
    try:
        handler.validate(descriptor)
    except (TypeError, ValueError):
        return None
    outer = runtime_handler_node(
        node_id=values["node_id"],
        line=values["line"],
        span=values["span"],
        compiled=(template, descriptor, tuple(sorted(required))),
        kind="static_ability",
        event="characteristics.evaluate",
        runtime_coverage=("artifact_equipment_conversion_grant",),
        dependency_reason=(
            f"Artifact-to-Equipment conversion requires {ARTIFACT_EQUIPMENT_CONVERSION_CAPABILITY}"
        ),
        capability_registry=values["capability_registry"],
        capability_profile=values["capability_profile"],
        residuals=values["residuals"],
    )
    return (outer, *nodes)
