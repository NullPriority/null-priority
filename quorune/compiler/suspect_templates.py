"""Closed Suspect actions over existing object references and targets."""

from . import regex_working_set as re

from ..attachment_references import AttachmentReferenceKind, AttachmentReferenceSpec
from ..suspect_model import SUSPECT_MECHANIC, SUSPECT_OPERATION
from .direct_target import direct_permanent_target_spec


def _reanimate_and_suspect_template(text):
    match = re.fullmatch(r"(?P<first>[^.]+)\.\s+Suspect it\.?", " ".join(text.split()), re.I)
    if match is None:
        return None
    from .reanimation_templates import fixed_target_reanimation_effect_template

    parsed = fixed_target_reanimation_effect_template(match["first"] + ".")
    if parsed is None:
        return None
    _, effects, target_schema, mechanics = parsed.compiled()
    if len(effects) != 1 or not isinstance(target_schema, dict):
        return None
    if target_schema.get("types_any") != ["creature"] and "creature" not in target_schema.get("types_all", ()):
        return None
    if type(target_schema.get("count")) is not int or target_schema["count"] != 1:
        return None
    suspect = {"op": SUSPECT_OPERATION, "card": "$target.0"}
    return (
        "reanimate-and-suspect-v1",
        (*effects, suspect),
        target_schema,
        (*mechanics, SUSPECT_MECHANIC),
    )


def suspect_effect_template(text, *, source_is_permanent, source_attachment_relation):
    body = " ".join(text.casefold().split()).removesuffix(".")
    if body == "all suspected creatures are no longer suspected":
        return "clear-suspected-creatures-v1", ({"op": SUSPECT_OPERATION, "clear": "suspected_creatures"},), None, (SUSPECT_MECHANIC,)
    reanimated = _reanimate_and_suspect_template(text)
    if reanimated is not None:
        return reanimated
    if not body.startswith("suspect "):
        return None
    subject = body.removeprefix("suspect ")
    if subject in {"this creature", "this permanent"} and source_is_permanent is True:
        return "suspect-source-v1", ({"op": SUSPECT_OPERATION, "card": "$source.zone_object"},), None, (SUSPECT_MECHANIC,)
    if subject == "enchanted creature" and source_attachment_relation is AttachmentReferenceKind.ENCHANTED:
        reference = AttachmentReferenceSpec(AttachmentReferenceKind.ENCHANTED, "creature")
        return "suspect-enchanted-creature-v1", ({"op": SUSPECT_OPERATION, "card": reference.to_dict()},), None, (SUSPECT_MECHANIC,)
    optional = subject.startswith("up to one ")
    target = direct_permanent_target_spec(subject.removeprefix("up to one "))
    if target is None or (target.types_any != ("creature",) and "creature" not in target.types_all):
        return None
    schema = target.to_target_schema()
    if optional:
        schema.pop("count")
        schema["up_to"] = 1
    effect = {"op": SUSPECT_OPERATION, "cards": "$targets"} if optional else {"op": SUSPECT_OPERATION, "card": "$target.0"}
    return "suspect-target-v1", (effect,), schema, (SUSPECT_MECHANIC, "cr-115-targets")


def normalize_entering_source_suspect(body):
    return re.sub(r"^Suspect it(?=\.|$)", "Suspect this permanent", body, count=1, flags=re.I)


def harness_effect_template(text, *, source_name):
    from ..permanent_designations import HARNESS_MECHANIC, harness_effect
    from ..rules.source_references import SourceReferenceSpec

    match = re.fullmatch(r"Harness (?P<source>.+?)\.", text, re.I)
    if match is None:
        return None
    subject = match["source"]
    if subject.casefold() not in {"this permanent", "this artifact"} and not SourceReferenceSpec(source_name).matches(subject):
        return None
    return "harness-original-source-v1", (harness_effect(),), None, (HARNESS_MECHANIC,)


def infinity_upkeep_reanimation_node(*, node_id, line, material_line, span,
        capability_registry, capability_profile, residuals):
    from ..permanent_designations import INFINITY_UPKEEP_MECHANIC
    from ..rules.suspect_shapes import infinity_upkeep_condition, infinity_upkeep_reanimation_capabilities
    from .reanimation_templates import fixed_target_reanimation_effect_template

    prefix = "∞ — at the beginning of your upkeep, "
    if not material_line.casefold().startswith(prefix):
        return None
    parsed = fixed_target_reanimation_effect_template(material_line[len(prefix):])
    if parsed is None:
        return None
    _, effects, target_schema, mechanics = parsed.compiled()
    required = infinity_upkeep_reanimation_capabilities(effects, target_schema)
    if not required:
        return None
    return _infinity_trigger_node(
        node_id=node_id, line=line, span=span, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals, required=required,
        template="infinity-harnessed-upkeep-reanimate-v1", effects=effects, target_schema=target_schema,
        condition=infinity_upkeep_condition(), mechanics=(*mechanics, INFINITY_UPKEEP_MECHANIC),
    )


def infinity_end_step_blink_node(*, node_id, line, material_line, span, capability_registry,
                                 capability_profile, residuals, card_name):
    from ..native_rules import native
    native_infinity_end_step_blink_matches = native.native_infinity_end_step_blink_matches
    from ..permanent_designations import INFINITY_END_STEP_BLINK_MECHANIC
    from ..rules.suspect_shapes import infinity_end_step_blink_capabilities, infinity_end_step_condition
    from .linked_exile_return_templates import linked_exile_return_effect_template

    normalized = " ".join(material_line.split()).replace("’", "'")
    if not native_infinity_end_step_blink_matches(normalized):
        return None
    _, body = normalized.split(", ", 1)
    parsed = linked_exile_return_effect_template(body, card_name=card_name, source_is_permanent=True)
    if parsed is None:
        return None
    _, effects, target_schema, mechanics = parsed
    required = infinity_end_step_blink_capabilities(effects, target_schema)
    if not required:
        return None
    return _infinity_trigger_node(
        node_id=node_id, line=line, span=span, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals, required=required,
        template="infinity-harnessed-end-step-blink-v1", effects=effects, target_schema=target_schema,
        condition=infinity_end_step_condition(), mechanics=(*mechanics, INFINITY_END_STEP_BLINK_MECHANIC),
    )


def _infinity_trigger_node(*, node_id, line, span, capability_registry, capability_profile,
                           residuals, required, template, effects, target_schema, condition, mechanics):
    from .gated_node import build_gated_triggered_node

    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=required,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="step.begin",
        reason="Infinity requires its trusted designation, trigger, and result owners",
        template_id=template, effects=effects, event_condition=condition,
        target_schema=target_schema, mechanics=mechanics,
    )
