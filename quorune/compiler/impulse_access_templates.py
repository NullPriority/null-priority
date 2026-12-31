"""Adapt native impulse grammar to the incumbent typed compiler context."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..native_rules import native
from .fixed_numbers import fixed_number


IMPULSE_ACCESS_CAPABILITY_ID = "zone.impulse_access.fixed"
IMPULSE_ACCESS_MECHANIC_ID = "fixed-impulse-access"


@dataclass(frozen=True, slots=True)
class FixedImpulseAccessTemplate:
    count: int
    duration: str
    spawn_settlement: bool = False

    @property
    def template_id(self) -> str:
        return native.impulse_access_template_id(self.duration, self.spawn_settlement)

    def compiled(self) -> tuple[str, tuple[Mapping[str, Any], ...], None, tuple[str, ...]]:
        from ..impulse_access_model import spawn_settlement_impulse_effect

        return native.compile_impulse_access_template(
            self.count, self.duration, self.spawn_settlement, spawn_settlement_impulse_effect,
        )


class GraveyardPriceImpulseTemplate(FixedImpulseAccessTemplate):
    def compiled(self):
        from ..impulse_access_model import graveyard_price_effect

        return ("graveyard-price-impulse-v1", (graveyard_price_effect(),), None, (IMPULSE_ACCESS_MECHANIC_ID,))


class SourcePowerImpulseTemplate:
    count = 1
    duration = "until_end_of_turn"

    def compiled(self):
        from ..impulse_access_model import impulse_exile_source_power_effect

        return (
            "impulse-exile-source-power-v1",
            (impulse_exile_source_power_effect(),),
            None,
            (IMPULSE_ACCESS_MECHANIC_ID,),
        )



class ShuffledSpellImpulseTemplate:
    count = 1
    duration = "until_end_of_turn"

    def compiled(self):
        from ..library_order_model import SHUFFLE_MECHANIC
        from ..rules.impulse_access_capability_shapes import shuffled_top_free_play_effects

        return ("shuffle-top-free-play-spell-v1", shuffled_top_free_play_effects(spell=True),
                None, (SHUFFLE_MECHANIC, IMPULSE_ACCESS_MECHANIC_ID))


def fixed_impulse_access_effect_template(text: str) -> FixedImpulseAccessTemplate | ShuffledSpellImpulseTemplate | SourcePowerImpulseTemplate | None:
    normalized = " ".join(text.casefold().split())
    if normalized == (
        "exile the top card of your library. this creature gets +x/+0 until end of turn, "
        "where x is that card's mana value. you may play that card this turn."
    ):
        return SourcePowerImpulseTemplate()
    if normalized.startswith("shuffle your library. then exile the top card"):
        if native.OutcomeTemplates.shuffled_top_free_spell_text(normalized):
            return ShuffledSpellImpulseTemplate()
    if normalized.startswith("exile the top three cards of your library."):
        if parsed := native.graveyard_price_impulse(normalized):
            return GraveyardPriceImpulseTemplate(*parsed)
    owner = native.parse_impulse_access_template(normalized, fixed_number)
    return None if owner is None else FixedImpulseAccessTemplate(*owner)


UPKEEP_EXILE_TYPE_TOKENS_TEMPLATE = "upkeep-exile-type-tokens-v1"


def optional_latest_cast_node(*, material_line, **source):
    text = " ".join(material_line.split())
    if not text.casefold().endswith("until you exile another card with this creature."):
        return None
    from ..rules.controller_top_exile_activation import (
        CAST_LATEST_REQUIRED, CAST_LATEST_TEMPLATE, cast_latest_condition, cast_latest_offer,
    )
    from .gated_node import build_gated_triggered_node
    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC
    from .spell_cast_predicates import fixed_spell_cast_binding_spec

    cast = fixed_spell_cast_binding_spec(text)
    if (cast is None or cast.subject.event_condition != cast_latest_condition()
            or cast.body.casefold() != (
                "you may exile the top card of your library. if you do, you may play that card "
                "until you exile another card with this creature."
            )):
        return None
    return build_gated_triggered_node(
        **source, event="spell.cast", template_id=CAST_LATEST_TEMPLATE,
        dependencies=CAST_LATEST_REQUIRED, event_condition=cast.subject.event_condition, effects=(cast_latest_offer(),),
        mechanics=("cr-603-handling-triggered-abilities", FIXED_OPTIONAL_EFFECT_MECHANIC),
        reason="Only an actual optional exile replaces the prior permission of this source and controller",
    )


def upkeep_exile_type_tokens_trigger_result(binding, text):
    from ..impulse_access_model import upkeep_exile_type_tokens_effect

    if not native.is_upkeep_exile_type_tokens(binding.event.value, binding.variant, " ".join(text.casefold().split())):
        return None
    return (UPKEEP_EXILE_TYPE_TOKENS_TEMPLATE, (upkeep_exile_type_tokens_effect(),),
            None, (IMPULSE_ACCESS_MECHANIC_ID,))


def shuffled_top_free_play_activation(ability, text, *, public_timing):
    if not native.is_shuffled_top_free_play(ability, " ".join(text.casefold().split())):
        return None

    from ..library_order_model import SHUFFLE_MECHANIC
    from ..rules.impulse_access_capability_shapes import (
        SHUFFLED_TOP_FREE_PLAY_MECHANIC, shuffled_top_free_play_effects, shuffled_top_free_play_price_is_closed,
    )
    from .activated_costs import activated_ability_cost

    if not shuffled_top_free_play_price_is_closed(activated_ability_cost(ability, public_timing=public_timing)):
        return None
    return ("shuffle-top-free-play-activation-v1", shuffled_top_free_play_effects(), None,
            (SHUFFLED_TOP_FREE_PLAY_MECHANIC, SHUFFLE_MECHANIC, IMPULSE_ACCESS_MECHANIC_ID))


def shuffled_top_free_play_activation_gate(**scope):
    from ..rules.impulse_access_capability_shapes import (
        SHUFFLED_TOP_FREE_PLAY_CAPABILITY, SHUFFLED_TOP_FREE_PLAY_MECHANIC,
        shuffled_top_free_play_activation_dependencies,
    )
    from .dependency_gate import DependencyGate, explicit_capabilities_gate

    required = native.impulse_activation_gate_dependency_scope(
        scope, SHUFFLED_TOP_FREE_PLAY_MECHANIC, shuffled_top_free_play_activation_dependencies,
    )
    if required is None:
        return None
    if not required:
        return DependencyGate(blockers=(f"capability:{SHUFFLED_TOP_FREE_PLAY_CAPABILITY}",))
    return explicit_capabilities_gate(
        required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
    )


__all__ = [
    "fixed_impulse_access_effect_template",
    "FixedImpulseAccessTemplate",
    "IMPULSE_ACCESS_CAPABILITY_ID",
    "IMPULSE_ACCESS_MECHANIC_ID",
]


def goblin_death_cast_node(*, material_line, **context):
    if " ".join(material_line.split()) != (
        "Whenever this creature or another Goblin you control dies, exile the top card of your library. "
        "If it's a Goblin creature card, you may cast that card until the end of your next turn."
    ):
        return None
    from ..impulse_access_model import goblin_death_cast_effect
    from ..rules.impulse_access_capability_shapes import (
        GOBLIN_DEATH_CAST_DEPENDENCIES, GOBLIN_DEATH_CAST_TEMPLATE, goblin_death_condition,
    )
    from .gated_node import build_gated_triggered_node

    return build_gated_triggered_node(
        **context, template_id=GOBLIN_DEATH_CAST_TEMPLATE, dependencies=GOBLIN_DEATH_CAST_DEPENDENCIES,
        event="permanent.graveyard", event_condition=goblin_death_condition(),
        effects=(goblin_death_cast_effect(),),
        mechanics=("cr-603-handling-triggered-abilities", "trigger-event-normalized-zone-change",
                   IMPULSE_ACCESS_MECHANIC_ID),
        reason="Requires one last-known death and a paid cast grant for the matching exile arrival",
    )
