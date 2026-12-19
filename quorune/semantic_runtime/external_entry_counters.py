from __future__ import annotations

"""Pure replacement lowering from immutable external entry-counter source data."""

from dataclasses import dataclass, replace
from ..entry_designations import ENTRY_DESIGNATION_CAPABILITY
from ..external_entry_counter_model import (
    EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_CAPABILITY, EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_HANDLER,
    EXTERNAL_ENTRY_COUNTER_CAPABILITY, EXTERNAL_ENTRY_COUNTER_HANDLER,
    ExternalEntryCounterSpec, ExternalEntryCounterSourceSnapshot,
    EXTERNAL_NONTOKEN_ENTRY_COUNTER_CAPABILITY, EXTERNAL_NONTOKEN_ENTRY_COUNTER_HANDLER,
    EXTERNAL_DEATH_COUNT_AMOUNT, EXTERNAL_DEATH_COUNT_ENTRY_COUNTER_CAPABILITY, EXTERNAL_DEATH_COUNT_ENTRY_COUNTER_HANDLER,
    EXTERNAL_SUBTYPE_COUNT_AMOUNT, EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_CAPABILITY, EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_HANDLER,
    EXTERNAL_COLORLESS_COLORS, EXTERNAL_COLORLESS_FIXED_TWO_VERSION,
    EXTERNAL_PLANESWALKER_LOYALTY_VERSION, EXTERNAL_SUBTYPE_ONLY_ENTRY_COUNTER_VERSION,
)
from ..replacement import ReplacementClass,ReplacementEffect
from ..replacement.operations import AddAffectedObjectCounter,GrantAffectedObjectSubtype
from .component_registry import exact_fields
from .context import SemanticNodeError


@dataclass(frozen=True,slots=True)
class ExternalEntryCounterHandler:
    handler_id: str=EXTERNAL_ENTRY_COUNTER_HANDLER
    schema_version: int=1
    family: str='replacement.zone.external_entry_counter'
    event: str='zone.change'
    rule_references: tuple[str,...]=('122.6','122.6a','614.1c','614.5','614.12','616.1')
    capability_dependencies: tuple[str,...]=(EXTERNAL_ENTRY_COUNTER_CAPABILITY,'counter.placement.quantity_replacement')

    def validate(self,descriptor):
        exact_fields(descriptor,{'handler_id','schema_version','event','entry_counter'},field='external entry counter')
        if (descriptor['handler_id']!=self.handler_id or type(descriptor['schema_version']) is not int
                or descriptor['schema_version']!=self.schema_version or descriptor['event']!=self.event):
            raise SemanticNodeError('External entry-counter handler identity, version or event changed')
        try:
            spec = ExternalEntryCounterSpec.from_dict(descriptor['entry_counter'])
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if (spec.amount_source == EXTERNAL_DEATH_COUNT_AMOUNT) != (self.handler_id == EXTERNAL_DEATH_COUNT_ENTRY_COUNTER_HANDLER):
            raise SemanticNodeError("Turn death-count entry counters require their exact amount handler")
        if (spec.amount_source == EXTERNAL_SUBTYPE_COUNT_AMOUNT) != (self.handler_id == EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_HANDLER):
            raise SemanticNodeError("Controlled subtype-count entry counters require their exact amount handler")
        if spec.schema_version == EXTERNAL_SUBTYPE_ONLY_ENTRY_COUNTER_VERSION and self.handler_id != EXTERNAL_ENTRY_COUNTER_HANDLER:
            raise SemanticNodeError("Subtype-only entry counters require the base entry-counter handler")
        if spec.schema_version == EXTERNAL_COLORLESS_FIXED_TWO_VERSION and self.handler_id != EXTERNAL_ENTRY_COUNTER_HANDLER:
            raise SemanticNodeError("Colorless entry counters require the base entry-counter handler")
        if spec.schema_version == EXTERNAL_PLANESWALKER_LOYALTY_VERSION and self.handler_id != EXTERNAL_ENTRY_COUNTER_HANDLER:
            raise SemanticNodeError("Planeswalker loyalty entry counters require the base entry-counter handler")
        return spec

    def _spec_with_source(self, spec, source_context):
        return spec

    def source_replacement_effect(self,descriptor,*,source_ref,source_controller,component_id,source_context):
        spec=self.validate(descriptor)
        if not isinstance(source_context,ExternalEntryCounterSourceSnapshot) or source_context.controller!=source_controller:
            raise SemanticNodeError('External entry counters require the current typed source snapshot')
        if any(type(v) is not str or not v for v in (source_ref,source_controller,component_id)):
            raise SemanticNodeError('External entry counters require current source and component identities')
        if spec.amount_source=='fixed_one' and source_context.amount!=1:
            raise SemanticNodeError('Fixed-one entry counter source snapshot has an inconsistent amount')
        if spec.amount_source=='fixed_two' and source_context.amount!=2:
            raise SemanticNodeError('Fixed-two entry counter source snapshot has an inconsistent amount')
        if spec.amount_source=='fixed_one_loyalty' and source_context.amount!=1:
            raise SemanticNodeError('Fixed-one loyalty entry counter source snapshot has an inconsistent amount')
        spec = self._spec_with_source(spec, source_context)
        if spec is None:
            return None
        amount=source_context.nonnegative_amount
        if amount==0 and not spec.add_mutant:return None
        subtype_only = (spec.schema_version == EXTERNAL_SUBTYPE_ONLY_ENTRY_COUNTER_VERSION
                        or spec.amount_source == EXTERNAL_SUBTYPE_COUNT_AMOUNT)
        planeswalker_loyalty = spec.schema_version == EXTERNAL_PLANESWALKER_LOYALTY_VERSION
        types = ["planeswalker"] if planeswalker_loyalty else ([] if subtype_only else ["creature"])
        counter_kind = "loyalty" if planeswalker_loyalty else "+1/+1"
        if spec.required_subtype:
            types.append(spec.required_subtype)
        predicate = {"contains_all": types}
        if spec.excluded_subtype:predicate['contains_none']=[spec.excluded_subtype]
        conditions={'destination':{'eq':'battlefield'},'destination_controller':{'eq':source_controller},
            'object_ref':{'not_in':[source_ref]},'object_types':predicate}
        if spec.schema_version == EXTERNAL_COLORLESS_FIXED_TWO_VERSION:
            conditions['object_colors'] = {'contains_none': list(EXTERNAL_COLORLESS_COLORS)}
        return ReplacementEffect(effect_id=f'{self.handler_id}:{source_ref}:{component_id}',source_id=source_ref,
            event_kind='zone.change',replacement_class=ReplacementClass.OTHER,
            conditions=conditions,
            operations=((*((GrantAffectedObjectSubtype('mutant'),) if spec.add_mutant else ()),
                *((AddAffectedObjectCounter(counter_kind,amount,source_controller,source_ref),) if amount>0 else ()))),
            label=f'{source_ref}: enter with additional +1/+1 counters')



@dataclass(frozen=True, slots=True)
class ExternalChosenSubtypeEntryCounterHandler(ExternalEntryCounterHandler):
    handler_id: str = EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_HANDLER
    schema_version: int = 2
    rule_references: tuple[str, ...] = ("122.6", "122.6a", "607.2d", "614.1c", "614.5", "614.12", "616.1")
    capability_dependencies: tuple[str, ...] = (
        EXTERNAL_ENTRY_COUNTER_CAPABILITY, "counter.placement.quantity_replacement",
        ENTRY_DESIGNATION_CAPABILITY, EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_CAPABILITY,
    )

    def validate(self, descriptor):
        spec = ExternalEntryCounterHandler.validate(self, descriptor)
        if spec != ExternalEntryCounterSpec():
            raise SemanticNodeError("Chosen subtype entry counters require the exact fixed additional counter")
        return spec

    def _spec_with_source(self, spec, source_context):
        subtype = source_context.chosen_creature_type
        return replace(spec, required_subtype=subtype) if subtype is not None else None


@dataclass(frozen=True, slots=True)
class ExternalNontokenEntryCounterHandler(ExternalEntryCounterHandler):
    handler_id: str = EXTERNAL_NONTOKEN_ENTRY_COUNTER_HANDLER
    schema_version: int = 3
    capability_dependencies: tuple[str, ...] = (
        EXTERNAL_ENTRY_COUNTER_CAPABILITY, "counter.placement.quantity_replacement",
        EXTERNAL_NONTOKEN_ENTRY_COUNTER_CAPABILITY,
    )

    def validate(self, descriptor):
        spec = ExternalEntryCounterHandler.validate(self, descriptor)
        if spec != ExternalEntryCounterSpec():
            raise SemanticNodeError("Nontoken entry counters require the exact fixed additional counter")
        return spec

    def source_replacement_effect(self, descriptor, *, source_ref, source_controller, component_id, source_context):
        effect = ExternalEntryCounterHandler.source_replacement_effect(
            self, descriptor, source_ref=source_ref, source_controller=source_controller,
            component_id=component_id, source_context=source_context,
        )
        return replace(effect, conditions={**effect.conditions, "object_kind": {"eq": "card"}})


@dataclass(frozen=True, slots=True)
class ExternalDeathCountEntryCounterHandler(ExternalEntryCounterHandler):
    handler_id: str = EXTERNAL_DEATH_COUNT_ENTRY_COUNTER_HANDLER
    schema_version: int = 4
    capability_dependencies: tuple[str, ...] = (
        EXTERNAL_ENTRY_COUNTER_CAPABILITY, "counter.placement.quantity_replacement",
        EXTERNAL_NONTOKEN_ENTRY_COUNTER_CAPABILITY, EXTERNAL_DEATH_COUNT_ENTRY_COUNTER_CAPABILITY,
    )

    def source_replacement_effect(self, descriptor, *, source_ref, source_controller, component_id, source_context):
        effect = ExternalEntryCounterHandler.source_replacement_effect(
            self, descriptor, source_ref=source_ref, source_controller=source_controller,
            component_id=component_id, source_context=source_context,
        )
        if effect is None:
            return None
        return replace(effect, conditions={**effect.conditions, "object_kind": {"eq": "card"}})


@dataclass(frozen=True, slots=True)
class ExternalSubtypeCountEntryCounterHandler(ExternalEntryCounterHandler):
    handler_id: str = EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_HANDLER
    schema_version: int = 5
    capability_dependencies: tuple[str, ...] = (
        EXTERNAL_ENTRY_COUNTER_CAPABILITY, "counter.placement.quantity_replacement",
        EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_CAPABILITY, "state_query.permanent.public_state_predicate",
    )
