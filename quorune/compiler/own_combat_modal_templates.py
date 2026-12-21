"""Keep the printed own-combat restriction with its exact Entwine mode set."""

from ..extra_combat_model import EXTRA_COMBAT_MECHANIC, ExtraCombatUntap, extra_combat_effect
from .continuous_templates import controlled_characteristic_until_end_of_turn_effect
from .self_cast_restriction_nodes import self_cast_restriction_nodes


_OWN_COMBAT = "cast this spell only during combat on your turn."
_DOUBLE_STRIKE = "creatures you control gain double strike until end of turn."
_UNTAP_AND_COMBAT = (
    "untap all creatures you control. after this phase, there is an additional combat phase."
)


def split_own_combat_modal(
    rows, *, face_id, source_name, effect_template, capability_registry, capability_profile,
):
    if tuple(material.casefold() for _, material, _ in rows) != (
        _OWN_COMBAT, "choose one —", "• " + _DOUBLE_STRIKE, "• " + _UNTAP_AND_COMBAT, "entwine {1}{r}",
    ):
        return None
    line, material, span = rows[0]
    restriction = self_cast_restriction_nodes(
        node_id=f"{face_id}:n1", line=line, material_line=material, span=span, source_name=source_name,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=[],
    )
    if not restriction or not restriction[0].exact:
        return None

    def compiled_mode(text, **kwargs):
        if text.casefold() == _UNTAP_AND_COMBAT:
            return (
                "untap-controlled-creatures-extra-combat-v1",
                (extra_combat_effect(ExtraCombatUntap.CONTROLLED_CREATURES),),
                None,
                (EXTRA_COMBAT_MECHANIC,),
            )
        if text.casefold() == _DOUBLE_STRIKE:
            compiled = controlled_characteristic_until_end_of_turn_effect(text)
            if compiled is not None:
                template_id, effects, mechanics = compiled
                return template_id, effects, None, mechanics
        return effect_template(text, **kwargs)

    return rows[1:], restriction, compiled_mode


def conditional_own_combat_untap_template(text):
    normalized = " ".join(text.split()).casefold().replace("’", "'")
    if normalized == "untap all creatures you control. if it's a combat phase, you may end the combat phase.":
        from ..rules.p2_b38 import COMBAT_ENDING_MECHANICS, COMBAT_ENDING_TEMPLATE, optional_combat_ending
        from .public_tap_state_set_templates import fixed_public_tap_state_set_effect_template

        untap = fixed_public_tap_state_set_effect_template("Untap all creatures you control.")
        if untap is None:
            return None
        return COMBAT_ENDING_TEMPLATE, (*untap.effects, optional_combat_ending()), None, COMBAT_ENDING_MECHANICS
    if normalized != ("untap all creatures you control. if it's your combat phase, "
                      "there is an additional combat phase after this phase."):
        return None
    return (
        "untap-controlled-creatures-conditional-extra-combat-v3",
        (extra_combat_effect(ExtraCombatUntap.CONTROLLED_CREATURES_IF_OWN_COMBAT),),
        None, (EXTRA_COMBAT_MECHANIC,),
    )
