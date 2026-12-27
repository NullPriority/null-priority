from __future__ import annotations

"""Exact static subjects; no card identity participates in this production."""

from ..graveyard_exile_model import GraveyardExileSpec,GraveyardExileScope,GRAVEYARD_EXILE_DEPENDENCIES


def graveyard_exile_template(text):
    normalized = " ".join(text.strip().replace("’", "'").split())
    material = normalized.casefold()
    from ..native_rules import native
    native_graveyard_exile_scope = native.native_graveyard_exile_scope
    beginning, divider, _tail = material.partition(" when you do, ")
    kind = native_graveyard_exile_scope(beginning)
    if kind is None:
        return None
    scope = GraveyardExileScope(kind)
    if scope is GraveyardExileScope.OPPONENT_CONTROLLED_NONTOKEN_CREATURE:
        from ..graveyard_exile_model import DIRECT_TOKEN_DEPENDENCIES, direct_token_descriptor
        from .token_templates import fixed_token_creation_effect_template

        if divider:
            return None
        tail = normalized[material.index("create "):]
        creation = fixed_token_creation_effect_template(tail)
        descriptor = direct_token_descriptor()
        if creation is None or creation.target_schema is not None or creation.effect != descriptor["creation"]:
            return None
        return "qualified-graveyard-exile-create-token-v1", descriptor, DIRECT_TOKEN_DEPENDENCIES
    if divider:
        return _token_trigger_template(scope, normalized[len(beginning + divider):])
    spec=GraveyardExileSpec(scope)
    return ('qualified-graveyard-exile-v1',spec.descriptor(),GRAVEYARD_EXILE_DEPENDENCIES)


def _token_trigger_template(scope, text):
    from ..reflexive_trigger_model import ReflexiveTriggerProgram
    from ..rules.zone_replacement_token_trigger import DEPENDENCIES, descriptor
    from .token_templates import fixed_token_creation_effect_template

    if scope is not GraveyardExileScope.OPPONENT_CONTROLLED_CREATURE:
        return None
    creation = fixed_token_creation_effect_template(text)
    if creation is None:
        return None
    try:
        program = ReflexiveTriggerProgram((creation.effect,), creation.target_schema, creation.mechanics)
        return "qualified-graveyard-exile-token-trigger-v1", descriptor(GraveyardExileSpec(scope), program), DEPENDENCIES
    except (TypeError, ValueError):
        return None
