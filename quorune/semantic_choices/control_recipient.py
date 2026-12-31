"""Untargeted control choices made by the resolving controller."""
from collections.abc import Mapping
from dataclasses import dataclass
from ..recipient_control_model import RECIPIENT_CONTROL_CAPABILITY,CHOOSE_CONTROL_RECIPIENT_OPERATION,recipient_control_effect
from ..replacement.immutable import FrozenMap
from ..rules.directional_control import DONATION_CAPABILITY, DONATION_FIELD, DONATION_OPERATION, donation_choice
from .model import (
    DecisionMapChoice, ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
)
from .model import automatic_preparation, requested_preparation

_FIELDS={'op','schema_version','player','card','opponent_only'}
_LOCAL={'_legal_recipients','_subject_incarnation'}
_RESPONSE={'recipient','action','action_id','a','cap','reason','plan','next','choice_schema'}


def _validate(effect):
    if (not isinstance(effect,Mapping) or set(effect)!=_FIELDS or effect['op']!=CHOOSE_CONTROL_RECIPIENT_OPERATION
            or type(effect['schema_version']) is not int or effect['schema_version'] not in {1,2,3}
            or effect['opponent_only'] is not (effect['schema_version']!=3) or type(effect['player']) is not str or not effect['player']
            or effect['card'] is not None and (type(effect['card']) is not str or not effect['card'])):
        raise SemanticChoiceError('Opponent control choice requires its closed versioned subject fields')


@dataclass(frozen=True,slots=True)
class ControlRecipientChoiceHandler:
    operation: str=CHOOSE_CONTROL_RECIPIENT_OPERATION
    handler_id: str='choice.control.opponent-recipient.v1'
    schema_version: int=1
    rule_references: tuple[str,...]=('CR 110.2','CR 115.1d','CR 608.2d','CR 611.2a','CR 613.1b')
    capability_dependencies: tuple[str,...]=(RECIPIENT_CONTROL_CAPABILITY,)
    continuation_fields: tuple[str,...]=tuple(sorted(_FIELDS|_LOCAL))
    private_data: tuple[str,...]=()
    projected_fields: tuple[str,...]=('prompt','legal_actions.choice_schema.legal_values')
    mutation_path: tuple[str,...]=('GiveControlIntent','control_effects.gain_control_of_refs')
    replay_fixture: str='untargeted-opponent-control-recipient'
    test_modules: tuple[str,...]=('tests.test_recipient_control',)

    def prepare(self,effect,context):
        _validate(effect)
        if effect['player']!=context.actor or context.actor!=context.stack_controller:
            raise SemanticChoiceError('Control recipient is chosen by the resolving controller')
        legal=tuple(p for p in context.query.active_seats if p!=context.actor)
        subject=context.query.object(effect['card'],zones=('battlefield',)) if effect['card'] is not None else None
        local={**dict(effect),'_legal_recipients':list(legal),'_subject_incarnation':subject.logical_object_id if subject else None}
        if subject is None or not legal:
            return automatic_preparation(
                continuation_effect=FrozenMap(local),
                reason='No original permanent or opponent remains',
            )
        return requested_preparation(
            prompt='Choose another player to gain control.' if effect['schema_version']==3 else 'Choose an opponent to gain control.',
            choice=ScalarChoice(field_name='recipient',legal_values=legal),
            public_context=FrozenMap({'stack':context.stack_ref,'operation':self.operation}),
            continuation_effect=FrozenMap(local),
        )

    def complete(self,continuation,response,query):
        effect=continuation.effect
        if set(effect)!=_FIELDS|_LOCAL:raise SemanticChoiceError('Control recipient continuation fields changed')
        _validate({k:v for k,v in effect.items() if k in _FIELDS})
        if effect['player']!=continuation.semantic_frame.controller:
            raise SemanticChoiceError('Control recipient chooser changed')
        legal=effect['_legal_recipients'];actor=effect['player']
        if (not isinstance(legal,(list,tuple)) or any(type(p) is not str or p not in query.seats or p==actor for p in legal)
                or len(set(legal))!=len(legal) or set(response)-_RESPONSE):
            raise SemanticChoiceError('Control recipient participant identities changed')
        if effect['_subject_incarnation'] is None or not legal:return SemanticChoiceCompletion()
        chosen=response.get('recipient')
        if type(chosen) is not str or chosen not in legal or chosen not in query.active_seats:
            raise SemanticChoiceError('Choose a current opponent from the offered recipients')
        subject=query.object(effect['card'],zones=('battlefield',))
        if subject is None or subject.logical_object_id!=effect['_subject_incarnation']:
            raise SemanticChoiceError('Control recipient subject incarnation changed')
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap(recipient_control_effect(card=effect['card'],controller=chosen)),))


def _donation_snapshot(query, actor, stack):
    item = query.stack_object(stack)
    origin = query.resolution_source
    if (item is None or item.controller != actor or actor not in query.active_seats
            or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
            or origin is None or origin.stack_ref != stack):
        raise SemanticChoiceError("Donations require the current resolving trigger controller")
    groups = {}
    for row in query.objects(zones=("battlefield",)):
        if row.controller in query.active_seats and "land" not in row.types and not row.phased_out:
            groups.setdefault(row.controller, {})[row.ref] = row.logical_object_id
    return FrozenMap({**donation_choice(actor), "_stack": stack, "_eligible": groups})


@dataclass(frozen=True, slots=True)
class DirectionalDonationChoiceHandler:
    operation: str = DONATION_OPERATION
    handler_id: str = "choice.control.directional-donations.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 110.2", "CR 115.10", "CR 608.2d", "CR 613.1b")
    capability_dependencies: tuple[str, ...] = (DONATION_CAPABILITY, "continuous.control.fixed_resolution")
    continuation_fields: tuple[str, ...] = (*donation_choice(), "_stack", "_eligible")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("DirectionalControlIntent", "control_effects.gain_control_of_assignments")
    replay_fixture: str = "directional-nonland-donations"
    test_modules: tuple[str, ...] = ("tests.test_permanent_control_exchange",)

    def prepare(self, effect, context):
        if (context.actor != context.stack_controller or type(effect.get(DONATION_FIELD)) is not int
                or FrozenMap(effect) != FrozenMap(donation_choice(context.actor))):
            raise SemanticChoiceError("Expected the printed resolving controller's right-hand choice")
        local = _donation_snapshot(context.query, context.actor, context.stack_ref)
        eligible = local["_eligible"]
        if not eligible or len(context.query.active_seats) < 2:
            return automatic_preparation(continuation_effect=local, reason="No transferable permanents")
        options = {seat: sorted(eligible[seat]) for seat in sorted(eligible)}
        return requested_preparation(
            prompt="Choose one nonland permanent from each listed player to pass to their left.",
            choice=DecisionMapChoice(
                "decisions", tuple(options), len(options),
                tuple(ref for refs in options.values() for ref in refs),
                companion_schema=FrozenMap({"legal_by_donor": options}),
            ),
            public_context=FrozenMap({"stack": context.stack_ref, "operation": self.operation}),
            continuation_effect=local,
        )

    def complete(self, continuation, response, query):
        frame = continuation.semantic_frame
        snapshot = _donation_snapshot(query, frame.controller, frame.stack_object)
        if (continuation.stack_ref != frame.stack_object or continuation.effect != snapshot
                or type(continuation.effect.get(DONATION_FIELD)) is not int):
            raise SemanticChoiceError("Donation participants or resolving stack object changed")
        eligible = snapshot["_eligible"]
        if not eligible or len(query.active_seats) < 2:
            return SemanticChoiceCompletion()
        decisions = response.get("decisions")
        if (set(response) - ((_RESPONSE - {"recipient"}) | {"decisions"})
                or not isinstance(decisions, Mapping) or set(decisions) != set(eligible)
                or any(type(ref) is not str or ref not in eligible[seat] for seat, ref in decisions.items())):
            raise SemanticChoiceError("Choose exactly one current nonland permanent per eligible donor")
        rows = tuple((seat, decisions[seat], eligible[seat][decisions[seat]]) for seat in sorted(eligible))
        result = {"op": "gain_control_set", DONATION_FIELD: 1, "stack": frame.stack_object, "donations": rows}
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap(result),))
