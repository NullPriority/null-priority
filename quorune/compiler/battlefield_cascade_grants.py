from __future__ import annotations

"""Lower closed battlefield Cascade grants without parsing spells at runtime."""

from . import regex_working_set as re
from ..native_rules import native

from ..object_predicate import ObjectQuerySpec
from ..public_history_query_model import PUBLIC_HISTORY_QUERY_CAPABILITY, SPELL_ORIGIN_HISTORY_CAPABILITY
from ..semantic_runtime.battlefield_cascade_grants import (
    BattlefieldCascadeGrantHandler, BattlefieldCascadeGrantSpec, ConditionalStackCascadeHandler,
    ANNOUNCEMENT_CAPABILITY, FIRST_EXILE_CASCADE_CAPABILITY, FIRST_TREASURE_CASCADE_CAPABILITY, FIRST_CAST_CASCADE_CAPABILITY,
)
from .cast_cost_modifier_templates import fixed_spell_predicate


_GRANT = re.compile(
    r'(?P<subject>(?:.+? )?spells you cast)(?P<hand> from your hand)?'
    r'(?: with mana value (?P<minimum>[0-9]+) or greater)? have '
    r'(?P<grant>cascade|"cascade, cascade\.?")\.?', re.IGNORECASE,
)


from quorune.compiler.public_state_queries import fixed_public_state_parts
from quorune.continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateFact


def stack_cascade_condition(text, *, source_name):
    """Recognize one source spell's Cascade behind a closed graveyard condition."""
    if "this spell has cascade" not in text.casefold():
        return None
    parts = fixed_public_state_parts(text, source_name=source_name)
    if parts is None:
        return None
    condition, body = parts
    if body.strip().removesuffix(".").casefold() != "this spell has cascade":
        return None
    if (condition.kind is not FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST
            or condition.fact is not FixedPublicStateFact.CONTROLLER_GRAVEYARD_DISTINCT_CARD_TYPES
            or condition.amount is None or condition.amount < 1):
        return None
    return condition


def conditional_stack_cascade_handler(text: str, *, source_name: str):
    condition = stack_cascade_condition(text, source_name=source_name)
    if condition is None:
        return None
    handler = ConditionalStackCascadeHandler()
    return "conditional-stack-cascade-v1", {
        "handler_id": handler.handler_id, "schema_version": handler.schema_version, "event": handler.event,
        "requires_complete_card_program": True, "source_condition": condition.to_dict(),
    }, handler.capability_dependencies


def _first_cast_cascade_grant(text):
    if native.ordinary_first_cast_cascade_text(text):
        return (
            "first-controller-cast-cascade-grant-v1",
            BattlefieldCascadeGrantSpec(ObjectQuerySpec(), first_cast=True),
            (FIRST_CAST_CASCADE_CAPABILITY, PUBLIC_HISTORY_QUERY_CAPABILITY),
        )
    if text == "the first spell you cast from exile each turn has cascade":
        return (
            "first-exile-cast-cascade-grant-v1",
            BattlefieldCascadeGrantSpec(ObjectQuerySpec(), origin="exile", first_exile_cast=True),
            (FIRST_EXILE_CASCADE_CAPABILITY, SPELL_ORIGIN_HISTORY_CAPABILITY),
        )
    if text == "the first spell you cast each turn that mana from a treasure was spent to cast has cascade":
        return (
            "first-treasure-cast-cascade-grant-v1",
            BattlefieldCascadeGrantSpec(ObjectQuerySpec(), first_treasure_cast=True),
            (FIRST_TREASURE_CASCADE_CAPABILITY,),
        )
    return None


def battlefield_cascade_grant_handler(text: str):
    text = " ".join(text.split())
    if text.removesuffix(".").casefold() == (
        "as you cascade, you may put a land card from among the exiled cards onto the battlefield tapped"
    ):
        from ..cascade import CascadeLandHandler
        from ..semantic_runtime.static_cast_rules import default_static_cast_rule_registry

        land = CascadeLandHandler()
        # Do not consume this clause until its own handler and dependencies
        # have been registered. Ordinary stack Cascade is insufficient.
        registered = default_static_cast_rule_registry().describe(land.handler_id)
        if (registered is None or registered["family"] != land.family
                or registered["schema_version"] != land.schema_version
                or registered["event"] != land.event
                or tuple(registered["capability_dependencies"]) != land.capability_dependencies):
            return None
        return "cascade-land-tapped-v1", land.descriptor(), land.capability_dependencies
    if text.removesuffix(".").casefold() == "as you cast a spell from your hand, it gains cascade":
        # Separate dependency keeps this path unavailable to ordinary live grants.
        handler = BattlefieldCascadeGrantHandler()
        spec = BattlefieldCascadeGrantSpec(ObjectQuerySpec(), origin="hand", as_cast=True)
        return "as-cast-hand-cascade-v1", {
            "handler_id": handler.handler_id, "schema_version": handler.schema_version, "event": handler.event,
            "requires_complete_card_program": True, "grant": spec.to_dict(),
        }, (*handler.capability_dependencies, ANNOUNCEMENT_CAPABILITY)
    first_cast_grant = _first_cast_cascade_grant(text.removesuffix(".").casefold())
    if first_cast_grant is not None:
        template, grant, dependencies = first_cast_grant
        handler = BattlefieldCascadeGrantHandler()
        return template, {
            "handler_id": handler.handler_id, "schema_version": handler.schema_version, "event": handler.event,
            "requires_complete_card_program": True, "grant": grant.to_dict(),
        }, (*handler.capability_dependencies, *dependencies)
    match = _GRANT.fullmatch(text)
    if match is None:
        return None
    subject = match["subject"]
    predicate = (ObjectQuerySpec(commander=True) if subject.casefold() == "commander spells you cast"
                 else fixed_spell_predicate(subject))
    if predicate is None:
        return None
    try:
        spec = BattlefieldCascadeGrantSpec(
            predicate, "hand" if match["hand"] else None,
            int(match["minimum"]) if match["minimum"] is not None else None,
            1 if match["grant"].casefold() == "cascade" else 2,
        )
    except ValueError:
        return None
    handler = BattlefieldCascadeGrantHandler()
    return "battlefield-cascade-grant-v1", {
        "handler_id": handler.handler_id, "schema_version": handler.schema_version, "event": handler.event,
        "requires_complete_card_program": True, "grant": spec.to_dict(),
    }, handler.capability_dependencies
