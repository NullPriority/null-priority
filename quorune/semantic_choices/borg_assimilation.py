"""Choose a current linked creature. Only the original Cube has an exile fallback."""
from dataclasses import dataclass
from ..native_rules import native
from ..continuous_effect_model import ContinuousObjectIdentity
from ..linked_exile_return_model import LINKED_EXILE_RETURN_OPERATION,LINKED_ABILITY_TIMING,LinkedExileReturnSpec,ExiledObjectIdentity
from ..replacement.immutable import FrozenMap,thaw_value
from ..rules.borg_assimilation import (
    ATTACK_VERSION, CAPABILITY, OPERATION, AssimilationLink, AssimilationSubject, incarnation_counter,
)
from ..semantic_runtime.borg_return_intent import BorgReturnIntent, assimilation_counter
from .model import ObjectChoice, SemanticChoiceError
from .model import automatic_preparation, intent_completion, requested_preparation

def _row(query, identity, subject):
    row = query.object(identity.ref, zones=('exile',))
    if (row is None or row.ref != identity.ref or row.object_id != identity.object_id
            or row.logical_object_id != identity.logical_object_id
            or not _eligible(row, subject)):
        return None
    return row


def _eligible(row, subject):
    return (row.zone == 'exile' and row.physical_card and not row.token and not row.face_down
            and row.known_to_actor and not row.phased_out and subject.accepts(row.types))


def assimilation_return(actor: str, row, link: AssimilationLink, source_ref: str, *,
                        subject: AssimilationSubject) -> BorgReturnIntent:
    """Construct only the linked-exile variant supported by BorgReturnIntent."""
    if (not isinstance(link, AssimilationLink) or not isinstance(subject, AssimilationSubject)
            or not _eligible(row, subject)):
        raise SemanticChoiceError('Choose a current eligible permanent card in exile')
    try:
        incarnation = incarnation_counter(row.object_id, row.logical_object_id)
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    counter = assimilation_counter(actor, source_ref)
    return BorgReturnIntent(
        actor=actor, object_ref=row.ref, expected_zones=('exile',), destination='battlefield',
        reason='Assimilation', required_types=subject.value, new_controller=actor,
        tapped_policy='preserve', semantic_events=True, optional_if_missing=True,
        expected_zone_change_counter=incarnation, effect_entry_counters=(counter,),
        linked_source=link.source, linked_pair=link.ability_pair, entry_source_ref=source_ref,
    )


def _parse(effect,actor):
    fields={'op','schema_version','binding_id','cards','player','_source','_eligible','_parent'}
    if (set(effect) != fields or effect.get('op') != OPERATION or type(effect.get('schema_version')) is not int
            or effect['schema_version'] not in (1, ATTACK_VERSION) or effect.get('player') != actor):
        raise SemanticChoiceError('Assimilation lost its bound resolving context')
    targets = effect['cards']
    if (not isinstance(targets, (list, tuple))
            or effect['schema_version'] == ATTACK_VERSION and targets
            or any(type(ref) is not str or not ref for ref in targets)
            or not isinstance(effect['_eligible'], (list, tuple))):
        raise SemanticChoiceError('Assimilation requires bound target and exile lists')
    try:
        source = ContinuousObjectIdentity.from_dict(thaw_value(effect['_source']))
        link = AssimilationLink(source, effect['binding_id'])
        identities = tuple(ExiledObjectIdentity.from_dict(thaw_value(v)) for v in effect['_eligible'])
        for identity in identities:
            incarnation_counter(identity.object_id, identity.logical_object_id)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError('Assimilation linked cards or source are malformed') from exc
    if any(len({getattr(v, key) for v in identities}) != len(identities)
           for key in ('ref', 'object_id', 'logical_object_id')):
        raise SemanticChoiceError('Assimilation linked cards must be distinct')
    return link, identities, AssimilationSubject.for_operation(effect['op'])


@dataclass(frozen=True,slots=True)
class BorgAssimilationChoiceHandler:
    operation:str=OPERATION
    handler_id:str='choice.exile.linked-borg-assimilation.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('400.7','603.2','607.2','608.2','614.12')
    capability_dependencies:tuple[str,...]=(CAPABILITY,)
    continuation_fields:tuple[str,...]=('schema_version','binding_id','cards','player','_source','_eligible','_parent')
    private_data:tuple[str,...]=()
    projected_fields:tuple[str,...]=('prompt','objects','legal_actions.choice_schema.legal_refs')
    mutation_path:tuple[str,...]=('BorgReturnIntent','linked exile move')
    replay_fixture:str='linked-borg-assimilation'
    test_modules:tuple[str,...]=('tests.test_borg_cube',)
    def prepare(self,effect,context):
        link, identities, subject = _parse(effect, context.actor)
        if (context.actor not in context.query.active_seats or context.actor != context.stack_controller or effect['_parent'] != context.stack_ref
                or link.source.logical_object_id != context.source_logical_object_id
                or (context.source_object_id is not None and link.source.object_id != context.source_object_id)):
            raise SemanticChoiceError('Assimilation source, controller or stack changed')
        offered = tuple(
            (identity, row) for identity in identities
            if (row := _row(context.query, identity, subject)) is not None
        )
        rows = tuple(row for _, row in offered)
        targets = effect['cards']
        route = native.native_borg_choice_route(len(rows), len(targets))
        if route is None:raise SemanticChoiceError('Assimilation target set changed')
        if route==0:
            if effect["schema_version"] == ATTACK_VERSION:
                return automatic_preparation(continuation_effect=FrozenMap(effect),
                                             reason="No linked creature card can be assimilated.")
            fallback={'op':LINKED_EXILE_RETURN_OPERATION,'phase':'exile','binding_id':effect['binding_id'],
                'cards':list(targets),'spec':LinkedExileReturnSpec(schema_version=3,timing=LINKED_ABILITY_TIMING).to_dict()}
            return automatic_preparation(continuation_effect=FrozenMap(effect), reason='No linked creature card can be assimilated.', prepend_effects=(FrozenMap(fallback),))
        if route==1:
            intent = assimilation_return(context.actor, rows[0], link, context.stack_ref,
                                         subject=subject)
            return automatic_preparation(continuation_effect=FrozenMap(effect), intent=intent, reason='Assimilate the linked creature card.')
        # Never add a newly revealed or newly eligible row while resuming.
        sealed = FrozenMap({**effect, '_eligible': [identity.to_dict() for identity, _ in offered]})
        refs=tuple(row.ref for row in rows)
        return requested_preparation(
            prompt='Choose a creature card exiled with this ability to assimilate.',
            choice=ObjectChoice('card',refs,('exile',),minimum=1,maximum=1,optional=False,visibility='public'),
            public_context=FrozenMap({'stack':context.stack_ref,'operation':OPERATION,'objects':[{'id':r.ref,'name':r.printed_name} for r in rows]}),
            continuation_effect=sealed,
        )
    def complete(self,continuation,response,query):
        effect = continuation.effect
        actor = continuation.semantic_frame.controller
        link, identities, subject = _parse(effect, actor)
        origin = query.resolution_source
        if (actor not in query.active_seats or origin is not None and (
                origin.stack_ref != continuation.stack_ref
                or origin.object_id != link.source.object_id
                or origin.logical_object_id != link.source.logical_object_id)):
            raise SemanticChoiceError('Assimilation lost its original source incarnation')
        if (continuation.handler_id != self.handler_id or continuation.handler_version != self.schema_version
                or native.native_borg_choice_route(len(identities), len(effect['cards'])) != 2
                or effect['_parent'] != continuation.stack_ref
                or continuation.semantic_frame.stack_object != continuation.stack_ref):
            raise SemanticChoiceError('Assimilation stack changed')
        if effect["schema_version"] == ATTACK_VERSION and (
            set(response) - {"action", "action_id", "choice_schema", "card"}
            or type(response.get("card")) is not str
        ):
            raise SemanticChoiceError("Choose exactly one linked creature card")
        ref=response.get('card');identity=next((v for v in identities if v.ref==ref),None)
        row = _row(query, identity, subject) if identity is not None else None
        if row is None:raise SemanticChoiceError('Choose one current original linked creature card')
        source_ref=continuation.stack_ref
        intent = assimilation_return(actor, row, link, source_ref, subject=subject)
        return intent_completion(intent=intent)
