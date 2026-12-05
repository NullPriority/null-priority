"""An exact linked exile incarnation returning with its assimilated entry form."""
from dataclasses import dataclass
from ..continuous_effect_model import ContinuousObjectIdentity
from ..linked_exile_return_model import validate_linked_ability_binding
from .zone_move_intent import ZoneMoveIntent

@dataclass(frozen=True,slots=True,kw_only=True)
class BorgReturnIntent(ZoneMoveIntent):
    linked_source:ContinuousObjectIdentity
    linked_pair:str
    entry_source_ref:str
    def __post_init__(self):
        ZoneMoveIntent.__post_init__(self)
        validate_linked_ability_binding(self.linked_pair)
        if (not isinstance(self.linked_source,ContinuousObjectIdentity) or type(self.entry_source_ref) is not str
            or not self.entry_source_ref or self.entry_source_ref.startswith('$') or self.expected_zones!=('exile',)
            or self.destination!='battlefield' or self.expected_zone_change_counter is None or self.new_controller!=self.actor
            or not self.optional_if_missing or len(self.effect_entry_counters)!=1):
            raise ValueError('Assimilation requires one linked exile incarnation, one entry counter, and its original source')
        counter=self.effect_entry_counters[0]
        if (counter.counter_name,counter.amount,counter.placing_player,counter.source_ref,counter.rule_id)!=('+1/+1',1,self.actor,self.entry_source_ref,'assimilation'):
            raise ValueError('Assimilation requires its own single +1/+1 entry counter')


def validate_borg_return_identity(value, validate_zone_move):
    from collections.abc import Mapping
    from ..entry_counter_model import EffectEntryCounter
    from ..semantic_choices.model import SemanticChoiceError
    from ..continuous_effect_model import ContinuousObjectIdentity
    from ..linked_exile_return_model import validate_linked_ability_binding
    from ..rules.borg_entry_setting import BorgEntrySetting

    extras = {"linked_source", "linked_pair", "entry_source_ref"}
    if not isinstance(value, Mapping) or not extras.issubset(value):
        raise SemanticChoiceError("Assimilation identity is incomplete")
    base = validate_zone_move({key: child for key, child in value.items() if key not in extras})
    try:
        source = ContinuousObjectIdentity.from_dict(value["linked_source"])
        setting = BorgEntrySetting(value["entry_source_ref"])
        validate_linked_ability_binding(value["linked_pair"])
        counter = EffectEntryCounter("+1/+1", 1, base["actor"], setting.source_ref, "assimilation")
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if (base["expected_zones"] != ["exile"] or base["destination"] != "battlefield"
            or base["new_controller"] != base["actor"] or not base["optional_if_missing"]
            or type(base.get("expected_zone_change_counter")) is not int
            or base.get("effect_entry_counters") != [counter.to_dict()]):
        raise SemanticChoiceError("Assimilation lost its exact exile incarnation or entry counter")
    return {**base, "linked_source": source.to_dict(), "linked_pair": value["linked_pair"],
            "entry_source_ref": setting.source_ref}
