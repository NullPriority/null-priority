"""Source-bound public damage triggers."""
from . import regex_working_set as re
from ..rules import cast_random_damage
from ..rules.source_references import SourceReferenceSpec
from .gated_node import build_gated_triggered_node


def linked_damage_node(*, node_id, line, material_line, span, card_name,
                       capability_registry, capability_profile, residuals):
    match = re.fullmatch(
        r"Whenever you cast your first spell each turn, choose an opponent at random\. "
        r"(.+?) deals damage equal to that spell's mana value to that player or a planeswalker that player controls\.?",
        material_line, re.IGNORECASE)
    from ..rules.combat_damage_zones import FAMILIES
    body = material_line.casefold().removesuffix(".").replace("’", "'")
    if card_name and " deals combat damage to a player, " in body:
        from .source_self_effect_templates import normalized_source_event_line

        normalized = normalized_source_event_line(material_line, source_name=card_name, named_only=True)
        if normalized:
            body = normalized.casefold().removesuffix(".").replace("’", "'")
    family = next((f for f in FAMILIES if body == f.text), None)
    if family:
        owner, event = family, family.event
    elif match and SourceReferenceSpec(card_name).matches(match[1]):
        owner, event = cast_random_damage, "spell.cast"
    elif material_line.casefold().rstrip(".") == (
        "whenever damage is dealt to one of the chosen players, the other chosen player also loses that much life"
    ):
        from ..rules import paired_damage_loss
        owner, event = paired_damage_loss, "damage.dealt"
    else:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=owner.DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event=event, reason='Damage requires its complete occurrence and result capabilities',
        template_id=owner.TEMPLATE, effects=owner.effects(),
        active_zone=family.zone if family else 'battlefield', event_condition=owner.condition(),
        target_schema=family.targets if family else None, mechanics=('cr-603-handling-triggered-abilities',),
    )
