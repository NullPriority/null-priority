"""Linked discarded-card exile and conditional graveyard-return token production."""

from __future__ import annotations

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..card_programs.admission import program_has_declared_complete_source_admission
from ..continuous_effect_model import ContinuousObjectIdentity
from ..linked_ability_exile_model import LINKED_ABILITY_EXILE_CAPABILITY
from ..linked_exile_return_model import ExiledObjectIdentity, validate_linked_ability_binding
from ..replacement.immutable import thaw_value
from .discarded_card_exile import (
    DISCARD_EVENT,
    DISCARD_EXILE_DEPENDENCIES,
    DISCARD_EXILE_VERSION,
    controller_discard_condition,
    discarded_card_exile_effect,
    discarded_card_exile_movement,
)

LINKED_DISCARD_EXILE_CAPABILITY = "zone.exile.linked_discard_occurrence"
LINKED_EXILE_TOKEN_CAPABILITY = "zone.move.linked_exile_to_graveyard_token"

EXILE_FIELD = "linked_discard_exile_binding"
SOURCE_FIELD = "_linked_discard_source"
SPEND_OP = "spend_linked_exile_to_graveyard_token"
EXILE_TEMPLATE = "linked-discarded-card-graveyard-exile-v1"
SPEND_TEMPLATE = "spend-linked-exile-land-or-rogue-token-v1"

EXILE_DEPENDENCIES = (
    *DISCARD_EXILE_DEPENDENCIES,
    "effect.choice.optional_fixed",
    LINKED_ABILITY_EXILE_CAPABILITY,
    LINKED_DISCARD_EXILE_CAPABILITY,
)
SPEND_DEPENDENCIES = (
    LINKED_EXILE_TOKEN_CAPABILITY,
    LINKED_ABILITY_EXILE_CAPABILITY,
    "token.creation.fixed_definition",
    "zone.change.destination_replacement",
)


def treasure_token_effect() -> dict:
    return {
        "op": "create_token",
        "controller": "$controller",
        "name": "Treasure Token",
        "quantity": 1,
        "characteristics": {
            "type_line": "Token Artifact \u2014 Treasure",
            "display_text": "{T}, Sacrifice this token: Add one mana of any color.",
            "activated_ability_profile": "tap_sac_any_color_mana_v1",
            "literal_token_name_version": 1,
        },
    }


def rogue_token_effect() -> dict:
    return {
        "op": "create_token",
        "controller": "$controller",
        "name": "Rogue Token",
        "quantity": 1,
        "characteristics": {
            "type_line": "Token Creature \u2014 Rogue",
            "literal_token_name_version": 1,
            "colors": ["B"],
            "power": "2",
            "toughness": "2",
        },
    }


def linked_discard_exile_effect(binding: str) -> dict:
    validate_linked_ability_binding(binding)
    move = discarded_card_exile_effect()
    del move[DISCARD_EXILE_VERSION]
    move[EXILE_FIELD] = binding
    return {"op": "offer_optional_effect", "player": "$controller", "effects": [move]}


def spend_linked_exile_effect(binding: str) -> dict:
    validate_linked_ability_binding(binding)
    return {"op": SPEND_OP, "schema_version": 1, "binding_id": binding, "player": "$controller"}


def uses_linked_discard_exile(effect: object) -> bool:
    if isinstance(effect, Mapping):
        return EXILE_FIELD in effect or any(uses_linked_discard_exile(v) for v in effect.values())
    return isinstance(effect, (list, tuple)) and any(uses_linked_discard_exile(v) for v in effect)


def uses_spend_linked_exile(effect: object) -> bool:
    return isinstance(effect, Mapping) and effect.get("op") == SPEND_OP


def linked_discard_exile_movement(effect: Mapping, *, actor: str):
    binding = effect.get(EXILE_FIELD)
    validate_linked_ability_binding(binding)
    source_raw = effect.get(SOURCE_FIELD)
    source = ContinuousObjectIdentity.from_dict(thaw_value(source_raw))
    stripped = {
        key: value for key, value in effect.items()
        if key not in {EXILE_FIELD, SOURCE_FIELD}
    }
    movement = discarded_card_exile_movement({**stripped, DISCARD_EXILE_VERSION: 1}, actor=actor)
    if movement is None:
        return None
    return movement, source, binding


def linked_discard_exile_choice(effect: Mapping, *, actor: str):
    values = effect.get("effects")
    if (
        set(effect) != {"op", "player", "effects"}
        or effect.get("op") != "offer_optional_effect"
        or effect.get("player") != actor
        or not isinstance(values, (list, tuple))
        or len(values) != 1
        or not isinstance(values[0], Mapping)
    ):
        raise ValueError("Linked discarded-card exile requires the resolving controller's optional effect")
    linked_discard_exile_movement(values[0], actor=actor)
    return values[0]


def linked_discard_exile_available(effect: Mapping, *, actor: str, query) -> bool:
    resolved = linked_discard_exile_movement(effect, actor=actor)
    if resolved is None:
        return False
    movement, _source, _binding = resolved
    card = query.object(movement["card"], zones=("graveyard",))
    return (
        card is not None
        and card.owner == actor
        and card.logical_object_id == f"{card.object_id}@{movement['expected_zone_change_counter']}"
    )


def linked_discard_exile_runtime_dependencies(program) -> tuple[str, ...]:
    has_exile = any(uses_linked_discard_exile(e) for e in program.effects)
    has_spend = any(uses_spend_linked_exile(e) for e in program.effects)
    if not has_exile and not has_spend:
        return ()
    if has_exile and has_spend:
        raise ValueError("Linked discard exile and spend cannot share one ability")
    if has_exile:
        if (
            program.event != DISCARD_EVENT
            or program.active_zone != "battlefield"
            or thaw_value(program.event_condition) != controller_discard_condition()
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or program.handlers
            or program.target_schema is not None
            or program.cost_schema is not None
            or len(program.effects) != 1
            or program.provenance.get("template_id") != EXILE_TEMPLATE
        ):
            raise ValueError("Linked discarded-card exile requires the controller's committed discard trigger")
        inner = program.effects[0].get("effects")
        binding = inner[0].get(EXILE_FIELD) if isinstance(inner, (list, tuple)) and len(inner) == 1 else None
        if thaw_value(program.effects[0]) != linked_discard_exile_effect(binding):
            raise ValueError("Linked discarded-card exile payload mismatch")
        return EXILE_DEPENDENCIES
    if (
        (program.event, program.active_zone) != ("activate", "battlefield")
        or program.event_condition is not None
        or program.target_schema is not None
        or len(program.effects) != 1
        or len(program.handlers) != 1
    ):
        raise ValueError("Linked exile token spend requires one untargeted battlefield activated ability")
    binding = program.effects[0].get("binding_id")
    if thaw_value(program.effects[0]) != spend_linked_exile_effect(binding):
        raise ValueError("Linked exile token spend payload mismatch")
    return SPEND_DEPENDENCIES


def bind_linked_discard_exile_source(host, item, effect: Mapping) -> dict:
    """Attach the exact source permanent incarnation onto the optional discard-exile effect."""
    if item.source_object_id is None:
        raise ValueError("Linked discard exile requires a permanent source")
    logical_id = item.context.get("source_logical_object_id")
    if not isinstance(logical_id, str) or not logical_id:
        raise ValueError("Linked discard exile requires its captured source incarnation")
    source = ContinuousObjectIdentity(item.source_object_id, logical_id)
    if EXILE_FIELD in effect:
        return {**effect, SOURCE_FIELD: source.to_dict()}
    inner = effect.get("effects")
    if not isinstance(inner, (list, tuple)) or len(inner) != 1 or not isinstance(inner[0], Mapping):
        raise ValueError("Linked discard exile requires one inner move effect")
    return {
        **effect,
        "effects": [{**inner[0], SOURCE_FIELD: source.to_dict()}],
    }


def bind_linked_discard_spend(host, item, effect: Mapping) -> dict:
    """Attach exact source identity and currently linked exile cards for choice preparation."""
    from ..linked_ability_exile_state import current_linked_ability_exile

    binding = effect.get("binding_id")
    validate_linked_ability_binding(binding)
    if (
        item.kind != "activated_ability"
        or item.context.get("currently_resolving") is not True
        or item.source_object_id is None
    ):
        raise ValueError("Linked exile spend requires a resolving activated ability")
    logical_id = item.context.get("source_logical_object_id")
    if not isinstance(logical_id, str) or not logical_id:
        raise ValueError("Linked exile spend requires its captured source incarnation")
    source = ContinuousObjectIdentity(item.source_object_id, logical_id)
    eligible = [
        identity.to_dict()
        for identity in current_linked_ability_exile(host, source=source, ability_pair=binding)
        if not host.state.cards[identity.object_id].face_down
    ]
    return {
        "op": SPEND_OP,
        "schema_version": 1,
        "binding_id": binding,
        "player": item.controller,
        "_source": source.to_dict(),
        "_eligible": eligible,
        "_parent": item.ref,
    }


def decode_linked_exile_identities(raw) -> tuple[ExiledObjectIdentity, ...]:
    identities = tuple(ExiledObjectIdentity.from_dict(thaw_value(row)) for row in raw)
    if any(
        len({getattr(v, key) for v in identities}) != len(identities)
        for key in ("ref", "object_id", "logical_object_id")
    ):
        raise ValueError("Linked exile candidates must be distinct")
    return identities
