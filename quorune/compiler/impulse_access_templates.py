from __future__ import annotations

from dataclasses import dataclass
from . import regex_working_set as re
from typing import Any, Mapping

from ..impulse_access_model import ImpulseAccessDuration
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number


IMPULSE_ACCESS_CAPABILITY_ID = "zone.impulse_access.fixed"
IMPULSE_ACCESS_MECHANIC_ID = "fixed-impulse-access"
_FIXED_IMPULSE_ACCESS = re.compile(
    rf"^Exile the top (?:(?P<single>card)|(?P<count>{FIXED_COUNT_PATTERN}) cards) "
    rf"of your library\. "
    rf"(?:(?P<prefix>Until (?:(?:the )?end of (?:(?:this|your next) turn|turn)|your next end step)), "
    rf"you may play (?P<prefix_ref>that card|those cards|it|them)|"
    rf"You may play (?P<suffix_ref>that card|those cards|it|them) "
    rf"(?P<suffix>this turn|until (?:the )?end of your next turn|until your next end step))\.?$",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class FixedImpulseAccessTemplate:
    count: int
    duration: str
    spawn_settlement: bool = False

    @property
    def template_id(self) -> str:
        if self.spawn_settlement:
            return "fixed-impulse-spawn-settlement-v13"
        suffix = {ImpulseAccessDuration.END_OF_NEXT_TURN.value: "next-turn",
                  ImpulseAccessDuration.NEXT_END_STEP.value: "next-end-step"}.get(self.duration, "turn")
        return f"fixed-impulse-access-{suffix}-v1"

    def compiled(
        self,
    ) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        None,
        tuple[str, ...],
    ]:
        if self.spawn_settlement:
            from ..impulse_access_model import spawn_settlement_impulse_effect

            return self.template_id, (spawn_settlement_impulse_effect(),), None, (IMPULSE_ACCESS_MECHANIC_ID,)
        return (
            self.template_id,
            (
                {
                    "op": "fixed_impulse_access",
                    "player": "$controller",
                    "count": self.count,
                    "duration": self.duration,
                },
            ),
            None,
            (IMPULSE_ACCESS_MECHANIC_ID,),
        )


def fixed_impulse_access_effect_template(
    text: str,
) -> FixedImpulseAccessTemplate | None:
    """Lower only fixed own-library exile with unrestricted play access."""

    material = " ".join(text.strip().split())
    if material.casefold() == (
        "exile the top three cards of your library. you may play those cards this turn. "
        "at the beginning of the next end step, if any of those cards remain exiled, put them into your graveyard, "
        "then create a 0/1 colorless eldrazi spawn creature token for each card put into your graveyard this way. "
        'those tokens have "sacrifice this token: add {c}."'
    ):
        return FixedImpulseAccessTemplate(3, ImpulseAccessDuration.END_OF_TURN.value, spawn_settlement=True)
    match = _FIXED_IMPULSE_ACCESS.fullmatch(material)
    if match is None:
        return None
    count = 1 if match.group("single") else fixed_number(match.group("count"))
    reference = str(match.group("prefix_ref") or match.group("suffix_ref")).casefold()
    if (count == 1) != (reference in {"that card", "it"}):
        return None
    duration_text = str(match.group("prefix") or match.group("suffix")).casefold()
    if "next end step" in duration_text:
        duration = ImpulseAccessDuration.NEXT_END_STEP
    elif "next turn" in duration_text:
        duration = ImpulseAccessDuration.END_OF_NEXT_TURN
    else:
        duration = ImpulseAccessDuration.END_OF_TURN
    return FixedImpulseAccessTemplate(count=count, duration=duration.value)


_CONTROLLED_NONCOMBAT_IMPULSE_RESULT = re.compile(
    r"You may exile (?:that many cards from the top of|the top that many cards of) your library\. "
    r"(?:(?:If you do, )?you may play (?:those cards|them) this turn|"
    r"Until (?:the )?end of (?:this )?turn, you may play (?:those cards|them))\.",
    re.IGNORECASE,
)


def controlled_noncombat_impulse_result(body):
    if _CONTROLLED_NONCOMBAT_IMPULSE_RESULT.fullmatch(" ".join(body.split())) is None:
        return None
    from ..rules.noncombat_damage_impulse import TEMPLATE, optional_effect
    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC

    return TEMPLATE, (optional_effect(),), None, (IMPULSE_ACCESS_MECHANIC_ID, FIXED_OPTIONAL_EFFECT_MECHANIC)


UPKEEP_EXILE_TYPE_TOKENS_TEMPLATE = "upkeep-exile-type-tokens-v1"


def upkeep_exile_type_tokens_trigger_result(binding, text):
    from ..impulse_access_model import upkeep_exile_type_tokens_effect

    if (binding.event.value, binding.variant) != ("step.begin", "your upkeep"):
        return None
    if " ".join(text.casefold().split()) != (
        "exile the top two cards of your library. you may play them this turn. "
        "if you exiled a land card this way, create a 3/1 red dinosaur creature token. "
        "if you exiled a nonland card this way, create a treasure token."
    ):
        return None
    return (UPKEEP_EXILE_TYPE_TOKENS_TEMPLATE, (upkeep_exile_type_tokens_effect(),),
            None, (IMPULSE_ACCESS_MECHANIC_ID,))


def shuffled_top_free_play_spell_template(text):
    if re.fullmatch(
        r"Shuffle your library(?:, then |\. Then )exile the top card of your library\. "
        r"Until end of turn, you may play (?:that|the exiled) card without paying its mana cost\.",
        " ".join(text.split()), re.I,
    ) is None:
        return None
    from ..library_order_model import SHUFFLE_MECHANIC
    from ..rules.impulse_access_capability_shapes import (
        SHUFFLED_TOP_FREE_PLAY_SPELL_TEMPLATE, shuffled_top_free_play_effects,
    )

    return (SHUFFLED_TOP_FREE_PLAY_SPELL_TEMPLATE, shuffled_top_free_play_effects(), None,
            (SHUFFLE_MECHANIC, IMPULSE_ACCESS_MECHANIC_ID))


def shuffled_top_free_play_activation(ability, text, *, public_timing):
    if " ".join(text.casefold().split()) != (
        "shuffle your library, then exile the top card. until end of turn, "
        "you may play that card without paying its mana cost."
    ):
        return None
    if ability.zones != ("battlefield",) or ability.mana_ability or ability.sorcery_speed or ability.activation_conditions:
        return None

    from ..library_order_model import SHUFFLE_MECHANIC
    from ..rules.impulse_access_capability_shapes import (
        SHUFFLED_TOP_FREE_PLAY_MECHANIC, shuffled_top_free_play_effects, shuffled_top_free_play_price_is_closed,
    )
    from .activated_costs import activated_ability_cost

    if not shuffled_top_free_play_price_is_closed(activated_ability_cost(ability, public_timing=public_timing)):
        return None
    return (
        "shuffle-top-free-play-activation-v1", shuffled_top_free_play_effects(), None,
        (SHUFFLED_TOP_FREE_PLAY_MECHANIC, SHUFFLE_MECHANIC, IMPULSE_ACCESS_MECHANIC_ID),
    )


def shuffled_top_free_play_activation_gate(**scope):
    from ..rules.impulse_access_capability_shapes import (
        SHUFFLED_TOP_FREE_PLAY_CAPABILITY, SHUFFLED_TOP_FREE_PLAY_MECHANIC,
        shuffled_top_free_play_activation_dependencies,
    )
    from .dependency_gate import DependencyGate, explicit_capabilities_gate

    if SHUFFLED_TOP_FREE_PLAY_MECHANIC not in scope["mechanics"]:
        return None
    required = shuffled_top_free_play_activation_dependencies(
        scope["effects"], scope["target_schema"], scope["active_zone"], scope["cost_schema"],
    )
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


_SOURCE_SUPERSEDING_EXILE = re.compile(
    r"Exile the top card of your library\. You may play it until you exile another card with (?P<source>[^.]+)\.",
    re.IGNORECASE,
)


def source_superseding_exile_play_activation(ability, text, *, source_name, public_timing):
    from ..replacement.immutable import thaw_value
    from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
    from ..rules.source_superseding_exile_play import INSTRUCTION, MECHANIC, TEMPLATE, activation_price_is_exact
    from .activated_costs import activated_ability_cost

    if public_timing is not None or ability.mana_ability or ability.sorcery_speed or ability.zones != ("battlefield",):
        return None
    matched = _SOURCE_SUPERSEDING_EXILE.fullmatch(" ".join(text.split()))
    if matched is None or not activation_price_is_exact(activated_ability_cost(ability)):
        return None
    source = matched["source"]
    if source_self_permanent_type(source) is None and not SourceReferenceSpec(source_name).matches(source):
        return None
    return TEMPLATE, (thaw_value(INSTRUCTION),), None, (MECHANIC,)


def top_library_play_activation(ability, text, *, source_name, public_timing):
    return (
        shuffled_top_free_play_activation(ability, text, public_timing=public_timing)
        or source_superseding_exile_play_activation(
            ability, text, source_name=source_name, public_timing=public_timing,
        )
    )


def source_superseding_exile_play_gate(**scope):
    from ..rules.source_superseding_exile_play import CAPABILITY, MECHANIC, node_capabilities
    from .dependency_gate import DependencyGate, explicit_capabilities_gate

    if MECHANIC not in scope["mechanics"]:
        return None
    owned = node_capabilities(**{
        key: scope[key] for key in ("effects", "target_schema", "mechanics", "active_zone", "cost_schema")
    })
    if not owned:
        return DependencyGate(blockers=(f"capability:{CAPABILITY}",))
    return explicit_capabilities_gate(
        owned, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
    )
