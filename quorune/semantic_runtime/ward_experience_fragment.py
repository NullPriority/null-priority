"""Typed printed Ward fragment for a controller's live experience count."""

from dataclasses import dataclass

from ..trigger_participation import WARD_EXPERIENCE_CAPABILITY, WARD_EXPERIENCE_HANDLER_ID, WardSpec
from .ability_fragments import WardAbilityFragmentHandler, _fragment
from .context import SemanticNodeError


@dataclass(frozen=True, slots=True)
class WardExperienceAbilityFragmentHandler(WardAbilityFragmentHandler):
    handler_id: str = WARD_EXPERIENCE_HANDLER_ID
    capability_dependencies: tuple[str, ...] = (WARD_EXPERIENCE_CAPABILITY,)

    def validate(self, descriptor) -> WardSpec:
        spec = _fragment(descriptor, handler_id=self.handler_id, event=self.event, expected_type=WardSpec)
        if not spec.experience_cost:
            raise SemanticNodeError("Experience Ward requires its closed controller-experience payment.")
        return spec
