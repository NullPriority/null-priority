"""Lower the exact printed clockwise or counterclockwise control instruction."""

from . import regex_working_set as re
from ..rules.directional_control import MECHANIC, TEMPLATE, directional_control_choice
from ..rules.source_references import SourceReferenceSpec


_DIRECTION = re.compile(
    r"Choose left or right\. Each player gains control of all nonland permanents other than "
    r"(?P<source>.+?) controlled by the next player in the chosen direction\.",
    re.IGNORECASE,
)


def directional_control_template(text, *, source_name):
    match = _DIRECTION.fullmatch(" ".join(text.split()))
    if match is None or not SourceReferenceSpec(source_name).matches(match["source"]):
        return None
    return TEMPLATE, (directional_control_choice(),), None, (MECHANIC, "cr-611-continuous-effects")


_ROTATION_BODY = (
    "each player gains control of a nonland permanent of your choice "
    "controlled by the player to their right."
)


def flying_attack_rotation_binding(material_line):
    """Bind the printed post-controller qualifier to the entire declaration."""
    from ..attack_batch_model import QUALIFIED_ATTACK_BATCH_CAPABILITY, QUALIFIED_ATTACK_BATCH_VARIANT
    from ..rules.directional_control import flying_declaration_condition
    from .public_event_binding_spec import public_event_binding

    prefix = "whenever three or more creatures you control with flying attack, "
    if " ".join(material_line.split()).casefold() != prefix + _ROTATION_BODY:
        return None
    return public_event_binding(
        "creature.attacks", QUALIFIED_ATTACK_BATCH_VARIANT, _ROTATION_BODY,
        "fixed-counter-public-attack-trigger-v1", "trigger-event-normalized-public-action",
        condition=flying_declaration_condition(), capabilities=(QUALIFIED_ATTACK_BATCH_CAPABILITY,),
    )


def flying_attack_rotation_result(binding, body):
    from ..attack_batch_model import QUALIFIED_ATTACK_BATCH_VARIANT
    from ..replacement.immutable import FrozenMap
    from ..rules.directional_control import DONATION_MECHANIC, donation_choice, flying_declaration_condition

    if (binding.variant != QUALIFIED_ATTACK_BATCH_VARIANT or binding.event.value != "creature.attacks"
            or binding.active_zone != "battlefield" or body != binding.body or body.casefold() != _ROTATION_BODY
            or FrozenMap(binding.event_condition or {}) != FrozenMap(flying_declaration_condition())):
        return None
    return ("directional-donations-v1", (donation_choice(),), None,
            (DONATION_MECHANIC, "cr-611-continuous-effects")), False
