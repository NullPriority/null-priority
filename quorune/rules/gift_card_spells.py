"""Validate and release the closed Gift spell instructions."""

from collections.abc import Mapping

from ..gift_card_model import (
    GIFT_CARD_CAPABILITY, GIFT_CARD_COST_FIELD, GIFT_CARD_PRICE, GIFT_CARD_PROMISE_FIELD,
    GIFT_CARD_TEMPLATE, GIFT_EXTRA_TURN_COST_FIELD, GiftCardPromise, GiftKind, GiftSpell,
    gift_target_matches,
)
from ..replacement.immutable import thaw_value
from .all_player_turn_rules import controller_and_permanents_turn_hexproof_effects as gift_protection_effects
from .gift_counter_spells import gift_counter_effect, gift_counter_runtime_dependencies, gift_counter_target_schema
from .rdup_5_common import is_closed_typed_program


GIFT_DESTRUCTION_COST_FIELD = "gift_a_card_destruction_targets"
GIFT_DESTRUCTION_TEMPLATE = "gift-card-destruction-target-replacement-v1"
GIFT_DESTRUCTION_CAPABILITY = "casting.additional_cost.gift_card_destruction_targets"
GIFT_DESTRUCTION_DEPENDENCIES = (
    GIFT_DESTRUCTION_CAPABILITY, GIFT_CARD_CAPABILITY, "permanent.destroy.effect",
    "resolution.effect.fixed_homogeneous_target_set", "target.revalidate_resolution", "zone.draw.library_to_hand",
)


def gift_destruction_target_schema(promised):
    return {"zones": ["battlefield"], "categories": ["permanent"],
            "types_any": ["artifact", "enchantment"], "count": 2 if promised else 1}


def gift_destruction_cost_schema():
    return {GIFT_DESTRUCTION_COST_FIELD: {
        "schema_version": 1, "unpromised": gift_destruction_target_schema(False),
        "promised": gift_destruction_target_schema(True),
    }}


def gift_destruction_effect(promised):
    if promised:
        return {"op": "destroy_targets", "cards": "$targets", "maximum_targets": 2}
    return {"op": "destroy", "card": "$target.0"}


def _gift_destruction_dependencies(program, cost):
    if (not gift_target_matches(thaw_value(cost), gift_destruction_cost_schema())
            or (program.event, program.active_zone) != ("resolve", "stack")
            or program.event_condition is not None or program.handlers
            or not gift_target_matches(thaw_value(program.target_schema), gift_destruction_target_schema(False))
            or not gift_target_matches(thaw_value(program.effects), [gift_destruction_effect(False)])):
        raise ValueError("Gift destruction requires the original one- or two-target artifact or enchantment branch")
    return GIFT_DESTRUCTION_DEPENDENCIES


def gift_card_runtime_dependencies(program):
    from .gift_extra_turn_spells import gift_extra_turn_runtime_dependencies
    from .casting.gift_card_costs import _permanent_gift_kind

    from ..compiler.gift_card_spells import (
        GIFT_ENTRY_DESTROY_CAPABILITY, GIFT_ENTRY_DESTROY_TEMPLATE, PERMANENT_GIFT_ETB_CONDITION,
    )

    # The promise marker, recipient and delivery must describe the same gift.
    if (kind := _permanent_gift_kind(program)) is not None:
        if kind in (GiftKind.FISH, GiftKind.OCTOPUS):
            return GIFT_CARD_CAPABILITY, "token.creation.fixed_definition"
        if kind is GiftKind.CARD:
            return GIFT_CARD_CAPABILITY, "zone.draw.library_to_hand"
        return (GIFT_CARD_CAPABILITY,)

    if ((program.provenance or {}).get("template_id") == GIFT_ENTRY_DESTROY_TEMPLATE
            or GIFT_ENTRY_DESTROY_CAPABILITY in getattr(program, "capability_dependencies", ())):
        from ..compiler.direct_target import DirectPermanentTargetSpec

        expected = DirectPermanentTargetSpec(
            types_any=("artifact", "enchantment"), controller_relation="opponent",
        ).to_target_schema()
        if ((program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
                or (program.provenance or {}).get("template_id") != GIFT_ENTRY_DESTROY_TEMPLATE
                or program.cost_schema is not None or program.handlers
                or not gift_target_matches(thaw_value(program.event_condition), PERMANENT_GIFT_ETB_CONDITION)
                or not gift_target_matches(thaw_value(program.target_schema), expected)
                or not gift_target_matches(tuple(thaw_value(program.effects)), ({"op": "destroy", "card": "$target.0"},))):
            raise ValueError("Promised entry destruction requires its paid condition and opposing permanent target")
        return (GIFT_ENTRY_DESTROY_CAPABILITY, GIFT_CARD_CAPABILITY, "trigger.event.normalized_zone_change",
                "trigger.placement.apnap", "permanent.destroy.effect", "target.revalidate_resolution",
                "target.permanent.characteristic_predicate")
    if required := gift_extra_turn_runtime_dependencies(program):
        return required
    cost = program.cost_schema
    provenance = program.provenance or {}
    if (isinstance(cost, Mapping) and GIFT_DESTRUCTION_COST_FIELD in cost
            or provenance.get("template_id") == GIFT_DESTRUCTION_TEMPLATE):
        return _gift_destruction_dependencies(program, cost)
    if not (isinstance(cost, Mapping) and GIFT_CARD_COST_FIELD in cost
            or provenance.get("template_id") == GIFT_CARD_TEMPLATE):
        return ()
    price = cost.get(GIFT_CARD_COST_FIELD) if isinstance(cost, Mapping) else None
    if (
        set(cost or {}) != {GIFT_CARD_COST_FIELD}
        or not isinstance(price, Mapping)
        or dict(price) != GIFT_CARD_PRICE
        or type(price["schema_version"]) is not int
        or (program.event, program.active_zone) != ("resolve", "stack")
        or program.event_condition is not None or program.target_schema is not None or program.handlers
        or not gift_target_matches(tuple(thaw_value(program.effects)), gift_protection_effects())
    ):
        raise ValueError("Gift a card requires its exact untargeted spell and protection result")
    return (GIFT_CARD_CAPABILITY,)


def is_closed_gift_card_spell(program):
    return is_closed_typed_program(gift_card_runtime_dependencies, program)


def bind_gift_stack_schema(program, item, schema):
    from .casting.gift_card_costs import _gift_variant, bind_declared_gift_targets

    if program is None:
        return schema
    if getattr(item, "kind", None) == "triggered_ability":
        from .casting.gift_card_costs import _permanent_gift_kind

        if _permanent_gift_kind(program) is not None:
            return schema
    variant = _gift_variant(program)
    if variant is None:
        return schema
    return bind_declared_gift_targets(program, item, variant)


def deliver_gift(host, promise: GiftCardPromise, kind: GiftKind):
    """Prepare only the recipient instruction. Promised bonuses survive departure."""
    from ..fixed_token_production import (
        fixed_creature_token_characteristics, fixed_ordinary_token_name, food_token_effect, treasure_token_effect,
    )

    if type(promise) is not GiftCardPromise or not isinstance(kind, GiftKind):
        raise ValueError("Unknown Gift effect")
    recipient = promise.active_recipient(host)
    if recipient is None:
        return []
    if kind is GiftKind.CARD:
        return [{"op": "draw", "player": recipient, "count": 1, "private": True}]
    if kind is GiftKind.EXTRA_TURN:
        return [{"op": "extra_turn", "player": recipient, "source": "$stack"}]
    if kind in (GiftKind.FOOD, GiftKind.TREASURE):
        token = food_token_effect if kind is GiftKind.FOOD else treasure_token_effect
        return [{**token(1), "controller": recipient}]
    species, size = {GiftKind.FISH: ("Fish", "1"), GiftKind.OCTOPUS: ("Octopus", "8")}[kind]
    name = fixed_ordinary_token_name(species)
    traits = fixed_creature_token_characteristics(("Creature",), species, ["U"], size, size)
    return [{
        "op": "create_token", "controller": recipient, "name": name, "quantity": 1,
        **({"tapped": True} if kind is GiftKind.FISH else {}),
        "characteristics": traits,
    }]


def prepare_gift_card_resolution(host, item, effects):
    """Validate even without a Gift observer. Only closed spells deliver inline."""
    from .casting.gift_card_costs import _gift_variant, _permanent_gift_kind, resolving_spell_gift

    program = host.semantics.get(item.semantic_key)
    if getattr(item, "kind", None) == "triggered_ability" and (kind := _permanent_gift_kind(program)) is not None:
        recipient = item.context.get("gift_recipient")
        if (item.context.get("gift_cost_paid") is not True or not recipient
                or not host.semantic_program_is_current_trusted(program)
                or not gift_target_matches(tuple(thaw_value(program.effects)), tuple(effects))):
            raise ValueError("Permanent Gift must retain its entry promise and recipient effect")
        return deliver_gift(host, GiftCardPromise(recipient), kind)
    if GIFT_CARD_PROMISE_FIELD not in item.context:
        if program is not None and _gift_variant(program) is not None:
            raise ValueError("A Gift spell lost its original declaration")
        return effects
    variant, promise = resolving_spell_gift(host, item)
    remaining = _remaining_gift_effects(program, item, effects, variant, promise.recipient is not None)
    return [*deliver_gift(host, promise, variant.kind), *remaining]


def _remaining_gift_effects(program, item, effects, variant: GiftSpell, promised: bool):
    if variant is GiftSpell.FISH:
        from .gift_fish_spells import gift_fish_remaining_effects

        return gift_fish_remaining_effects(program, effects, promised)
    if variant is GiftSpell.EXTRA_TURN:
        from .gift_extra_turn_spells import gift_extra_turn_remaining_effects

        return gift_extra_turn_remaining_effects(effects, promised)
    if variant is GiftSpell.GRAVEYARD:
        from . import gift_graveyard_spells as graveyard

        if not gift_target_matches(tuple(effects), graveyard.gift_graveyard_resolution(program, False)):
            raise ValueError("Gift reanimation lost its original return instruction")
        if graveyard.SWEEP_RETURN_COST_FIELD in program.cost_schema:
            return [graveyard.prepare_gift_sweep_resolution(item, promised)]
        return graveyard.gift_graveyard_resolution(program, promised)
    if variant is GiftSpell.COUNTER:
        if not gift_target_matches(tuple(effects), (gift_counter_effect(),)):
            raise ValueError("Gift a card resolution lost its original counter instruction")
        return effects
    if variant is GiftSpell.DESTRUCTION:
        if not gift_target_matches(tuple(effects), (gift_destruction_effect(False),)):
            raise ValueError("Gift destruction lost its original spell and destruction instruction")
        return [gift_destruction_effect(promised)]
    if variant is not GiftSpell.PROTECTION or not gift_target_matches(tuple(effects), gift_protection_effects()):
        raise ValueError("Gift a card resolution lost its validated spell instructions")
    if not promised:
        return effects
    player_protection, permanent_protection = effects
    return [player_protection, {**permanent_protection, "keywords": ["Hexproof", "Indestructible"]}]
