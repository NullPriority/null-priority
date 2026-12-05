"""Current command-or-battlefield typed other-Sphinx casting reduction."""
from dataclasses import dataclass
from collections.abc import Mapping
from _quorune_rules_native import native_eminence_sphinx_cost_body, native_eminence_sphinx_applies
from ..ability_fragments import StaticComponentSpec
from ..cast_cost_modifiers import CastCostAffectedController, PublicCastCostModifierSpec
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..rules.source_references import SourceReferenceSpec
from ..semantic_runtime.context import SemanticNodeError

HANDLER='modification.cast-cost.command-or-battlefield-sphinx.v1'
CAPABILITY='casting.cost.command_or_battlefield_other_subtype_reduction'
TEMPLATE='command-or-battlefield-other-sphinx-cost-v1'
EVENT='cast.cost.modify'


def descriptor():return {'handler_id':HANDLER,'schema_version':1,'event':EVENT,'subtype':'sphinx','amount':1}


def compiler_component(text,*,card_name):
    subject=native_eminence_sphinx_cost_body(' '.join(text.split()))
    if subject is None or not SourceReferenceSpec(card_name).matches(subject):return None
    return TEMPLATE,descriptor(),(CAPABILITY,)


@dataclass(frozen=True,slots=True)
class EminenceSphinxCostHandler:
    handler_id: str=HANDLER
    schema_version: int=1
    family: str='casting.cost.command_or_battlefield_other_subtype'
    event: str=EVENT
    rule_references: tuple[str,...]=('601.2f','601.2g','611.3a','702.129')
    capability_dependencies: tuple[str,...]=(CAPABILITY,)
    def validate(self,value):
        if (not isinstance(value,Mapping) or type(value.get('schema_version')) is not int
                or type(value.get('amount')) is not int or FrozenMap(value)!=FrozenMap(descriptor())):
            raise SemanticNodeError('Command-or-battlefield cost modifier requires its exact typed descriptor')
        return PublicCastCostModifierSpec(CastCostAffectedController.SOURCE_CONTROLLER,
            (ObjectQuerySpec(subtypes_any=('sphinx',)),),-1)
    def lower(self,value,context):return (self.validate(value),)


def runtime_dependencies(program):
    markers=[value for value in program.handlers if value.get('handler_id')==HANDLER]
    if (not markers and CAPABILITY not in getattr(program,'capability_dependencies',())
            and getattr(program,'provenance',{}).get('template_id')!=TEMPLATE):return ()
    if ((program.event,program.active_zone)!=(EVENT,'all') or len(program.handlers)!=1 or program.effects
            or program.event_condition is not None or program.target_schema is not None or program.cost_schema is not None):
        raise ValueError('Eminence subtype reduction requires its exact command-or-battlefield static component')
    EminenceSphinxCostHandler().validate(markers[0] if len(markers)==1 else {})
    return (CAPABILITY,)


def active_reductions(host,seat,card,row,*,face_down_method):
    if seat not in host.active_seats:return ()
    handler=EminenceSphinxCostHandler(); found=[]
    for zone in ('command','battlefield'):
        for object_id in host.state.players[seat].zones[zone]:
            source=host.state.cards[object_id]
            if source.zone!=zone or source.controller!=seat or source.phased_out:continue
            if not native_eminence_sphinx_applies(source.object_id,card.object_id,list(row.subtypes),face_down_method is not None):continue
            if zone=='battlefield':
                programs=(host.semantics.get(fragment.semantic_key) for fragment in host._effective_ability_fragments(source)
                          if isinstance(fragment,StaticComponentSpec))
            else:
                programs=host.semantics.runtime_handler_programs_for_oracle(source.oracle_id,active_zone='all',event=EVENT)
            for program in programs:
                if program is None or not host.semantic_program_is_current_trusted(program):continue
                try:required=runtime_dependencies(program)
                except (TypeError,ValueError,KeyError):continue
                if not required or not set(required)<=set(program.capability_dependencies):continue
                for marker in program.handlers:
                    if marker.get('handler_id')==HANDLER:
                        found.append(handler.validate(marker))
    return tuple(found)
