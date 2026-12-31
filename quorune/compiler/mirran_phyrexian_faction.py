"""Compile source-spanned branches of a complete Mirran or Phyrexian entry choice."""

from ..rules import mirran_phyrexian_faction as rules
from .gated_node import build_gated_triggered_node


def mirran_phyrexian_face_compiler(fallback, source):
    if len(source) != 3:
        return fallback
    from ..native_rules import native
    native_mirran_phyrexian_branch = native.native_mirran_phyrexian_branch
    native_mirran_phyrexian_family = native.native_mirran_phyrexian_family

    if not native_mirran_phyrexian_family(*source):
        return fallback

    def compile_ability(**fields):
        line = fields["line"]
        choice = native_mirran_phyrexian_branch(" ".join(line.casefold().split()))
        if choice is None:
            return fallback(**fields)
        return build_gated_triggered_node(
            node_id=fields["node_id"], line=line, span=fields["span"],
            dependencies=rules.dependencies(choice), capability_registry=fields["capability_registry"],
            capability_profile=fields["capability_profile"], residuals=fields["residuals"],
            event=rules.event(choice), event_condition=rules.condition(choice),
            effects=rules.effects(choice), target_schema=rules.target(choice),
            reason="Faction trigger requires its original choice, occurrence, and result",
            template_id=f"entry-faction-{choice.casefold()}-v1",
            mechanics=("cr-603-handling-triggered-abilities",),
        )

    return compile_ability
