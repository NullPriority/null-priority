from __future__ import annotations

"""A target blocker and the represented permanent source, with distinct roles."""

from dataclasses import dataclass
from . import regex_working_set as re

from ..source_block_pair_model import SourceBlockPairSpec
from .direct_target import direct_permanent_target_spec


@dataclass(frozen=True, slots=True)
class SourceBlockPairTemplate:
    required: bool = False

    def compiled(self):
        target = direct_permanent_target_spec('target creature')
        spec = SourceBlockPairSpec(2, required=True) if self.required else SourceBlockPairSpec()
        return ('temporary-target-must-block-source-eot-v1' if self.required else 'temporary-target-cannot-block-source-eot-v1',
            ({'op': 'grant_declaration_restriction_until_end_of_turn', 'card': '$target.0',
                'restriction': spec.to_dict()},), target.to_target_schema(),
            ('cr-115-targets', 'cr-509-declare-blockers-step', 'cr-611-continuous-effects'))


def source_block_pair_template(text, *, allow_source):
    if allow_source and text.strip().casefold() == "target creature blocks this creature this turn if able.":
        return SourceBlockPairTemplate(required=True)
    if allow_source and re.fullmatch(r"Target creature can't block this creature this turn\.", text.strip(), re.I):
        return SourceBlockPairTemplate()
    return None


def optional_landfall_block_pair_result(binding, body):
    """Announce the blocker now. Only imposing the requirement is optional."""
    if ((binding.event.value, binding.variant, binding.active_zone) != ("land.enter", "controlled_land", "battlefield")
            or binding.event_condition != {"field": "controller", "op": "eq", "value": "$source.controller"}
            or body != binding.body
            or body.casefold() != "you may have target creature block this creature this turn if able."):
        return None
    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, FixedOptionalEffectTemplate

    template, effects, target, mechanics = SourceBlockPairTemplate(required=True).compiled()
    return FixedOptionalEffectTemplate(
        component_template_id=template, _component_effects=effects, _target_schema=target,
        mechanic_ids=(FIXED_OPTIONAL_EFFECT_MECHANIC, *mechanics),
    ).compiled()
