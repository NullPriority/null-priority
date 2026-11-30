"""Lower one unnamed counter removal without choosing its kind at announcement."""
from dataclasses import dataclass
from . import regex_working_set as re
from .direct_target import DirectPermanentTargetSpec, direct_permanent_target_spec
from ..chosen_counter_removal_model import (
    ChosenCounterRemovalSpec, CHOSEN_COUNTER_REMOVAL_MECHANIC, CHOSEN_COUNTER_REMOVAL_TEMPLATE,
    CHOSEN_COUNTER_QUANTITIES_TEMPLATE, CHOSEN_COUNTER_QUANTITIES_VERSION,
)


@dataclass(frozen=True, slots=True)
class ChosenCounterRemovalTemplate:
    target_spec: DirectPermanentTargetSpec
    schema_version: int = 1

    @property
    def target_schema(self):
        return self.target_spec.to_target_schema()

    def compiled(self):
        template = (CHOSEN_COUNTER_QUANTITIES_TEMPLATE if self.schema_version == CHOSEN_COUNTER_QUANTITIES_VERSION
                    else CHOSEN_COUNTER_REMOVAL_TEMPLATE)
        return (template, (ChosenCounterRemovalSpec(self.schema_version).instruction(),),
                self.target_schema, ('cr-122-counters', 'cr-115-targets', CHOSEN_COUNTER_REMOVAL_MECHANIC))


def chosen_counter_removal_effect_template(text):
    if type(text) is not str:return None
    material = ' '.join(text.strip().split())
    if re.fullmatch(r"Remove up to three counters from target permanent\.", material, re.I):
        return ChosenCounterRemovalTemplate(direct_permanent_target_spec("target permanent"), CHOSEN_COUNTER_QUANTITIES_VERSION)
    match = re.fullmatch(r'Remove a counter from (?P<target>target (?:nonland )?permanent)\.?',
                        material, re.I)
    if match is None:return None
    target = direct_permanent_target_spec(match['target'])
    return ChosenCounterRemovalTemplate(target) if target is not None else None
