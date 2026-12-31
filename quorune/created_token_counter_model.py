from __future__ import annotations

"""Closed follow-ups bound to the actual results of a token instruction."""

from typing import Any,Mapping

CREATED_TOKEN_COUNTER_CAPABILITY='token.creation.post_creation_counter'
CREATED_TOKEN_COUNTER_MECHANIC='created-token-counter-followup'
ATTACHMENT_COUNT_COUNTER_CAPABILITY = "ability.grant.attacking_creature_attachment_count"
ATTACHMENT_COUNT_COUNTER_VERSION = 2
DISTINCT_ARTIFACT_TOKEN_COUNTER_VERSION = 3
CREATE_THEN_COUNTER='create_token_then_counters'
COUNTER_CREATED='place_created_token_counters'
ANNOUNCED_X_CREATE_AND_WIPE = 'announced_x_create_and_destroy_other_creatures'
DESTROY_EXCEPT_CREATED = 'destroy_other_than_created_tokens'
CREATED_TOKEN_WIPE_CAPABILITY = 'token.creation.announced_x_other_creature_destruction'
CREATED_TOKEN_WIPE_MECHANIC = 'announced-x-created-token-destruction'
DEPENDENCIES=(CREATED_TOKEN_COUNTER_CAPABILITY,'token.creation.fixed_definition',
    'counter.producer.fixed_effect','counter.placement.quantity_replacement')


def validate_single_created_token(effect: Mapping[str, Any]) -> tuple[str, ...]:
    """Validate the fixed creature definition used by a committed-result follow-up."""
    from .replacement.immutable import thaw_value
    from .rules.token_creation_capability_shapes import fixed_token_creation_node_capabilities

    token = effect["token"]
    mechanics = effect["token_mechanics"]
    if (
        not isinstance(token, Mapping)
        or token.get("op") != "create_token"
        or type(token.get("quantity")) is not int
        or token["quantity"] != 1
        or token.get("controller") != effect["controller"]
        or not isinstance(mechanics, (list, tuple))
        or any(type(mechanic) is not str for mechanic in mechanics)
    ):
        raise ValueError("Creation subject must be one complete ordinary token definition")
    normalized = {**thaw_value(token), "controller": "$controller"}
    capabilities = fixed_token_creation_node_capabilities(
        effects=(normalized,), target_schema=None, mechanic_ids=set(mechanics),
    )
    if "token.creation.fixed_definition" not in capabilities:
        raise ValueError("Creation subject is not a closed fixed definition")
    return capabilities


def validate_created_token_counter(effect:Mapping[str,Any],*,resolved:bool=False):
    if not isinstance(effect,Mapping):raise ValueError('Created-token counter instruction must be an object')
    fields={'op','schema_version','controller','source','amount'}
    fields|={'token','token_mechanics'} if effect.get('op')==CREATE_THEN_COUNTER else {'cards'}
    if (not isinstance(effect,Mapping) or set(effect)!=fields or effect.get('op') not in {CREATE_THEN_COUNTER,COUNTER_CREATED}
            or type(effect.get('schema_version')) is not int
            or effect['schema_version'] not in {1, ATTACHMENT_COUNT_COUNTER_VERSION, DISTINCT_ARTIFACT_TOKEN_COUNTER_VERSION}
            or any(type(effect[k]) is not str or not effect[k] for k in ('controller','source'))):
        raise ValueError('Created-token counter instruction has a closed schema')
    amount=effect['amount']
    if effect['schema_version'] == DISTINCT_ARTIFACT_TOKEN_COUNTER_VERSION:
        if type(amount) is not int or amount != 0:
            raise ValueError("Distinct artifact token names are counted only after creation")
    if uses_attachment_count_counters(effect):
        if type(amount) is not int or (not resolved and amount != 0) or (effect['op'] == CREATE_THEN_COUNTER and amount != 0):
            raise ValueError("Attachment counters are quantified only after token creation")
    if type(amount) is int:
        if amount<0:raise ValueError('Counter amount must be nonnegative')
    elif not resolved and isinstance(amount,Mapping):
        from .query_effect_amount_model import CastXAmountSpec,PublicQueryAmountSpec,CAST_X_AMOUNT_KIND,PUBLIC_QUERY_AMOUNT_KIND
        from .scalar_effect_amount_model import ScalarEffectAmountSpec,SCALAR_AMOUNT_KIND
        constructors={CAST_X_AMOUNT_KIND:CastXAmountSpec,PUBLIC_QUERY_AMOUNT_KIND:PublicQueryAmountSpec,SCALAR_AMOUNT_KIND:ScalarEffectAmountSpec}
        constructor=constructors.get(amount.get('kind'))
        if constructor is None:raise ValueError('Counter amount producer is not represented')
        spec=constructor.from_dict(amount)
        if spec.coefficient<0:raise ValueError('Counter amount producer must be nonnegative')
    else:raise ValueError('Counter amount must use a closed numeric producer')
    if effect['op']==CREATE_THEN_COUNTER:
        validate_single_created_token(effect)
    else:
        refs=effect['cards']
        if not isinstance(refs,(list,tuple)) or any(type(ref) is not str or not ref for ref in refs) or len(set(refs))!=len(refs):
            raise ValueError('Created object results must be distinct references')
    return effect


def uses_attachment_count_counters(effect):
    return (isinstance(effect, Mapping) and effect.get('op') in {CREATE_THEN_COUNTER, COUNTER_CREATED}
            and type(effect.get('schema_version')) is int
            and effect['schema_version'] == ATTACHMENT_COUNT_COUNTER_VERSION)


def validate_announced_x_token_wipe(effect, *, resolved=False):
    from .query_effect_amount_model import CastXAmountSpec
    from .replacement.immutable import FrozenMap

    fields = {'op', 'schema_version', 'controller', 'source', 'amount', 'minimum', 'token', 'token_mechanics'}
    if (not isinstance(effect, Mapping) or set(effect) != fields
            or effect['op'] != ANNOUNCED_X_CREATE_AND_WIPE
            or type(effect['schema_version']) is not int or effect['schema_version'] != 1
            or type(effect['minimum']) is not int or effect['minimum'] <= 0):
        raise ValueError('Announced-X token destruction requires its complete printed threshold and token definition')
    if resolved:
        if (type(effect['amount']) is not int or effect['amount'] < 0
                or any(type(effect[key]) is not str or not effect[key] for key in ('controller', 'source'))):
            raise ValueError('Announced-X token destruction requires its current controller, source and X value')
    elif (effect['controller'] != '$controller' or effect['source'] != '$source'
            or effect['amount'] != FrozenMap(CastXAmountSpec().to_dict())):
        raise ValueError('Announced-X token destruction requires its original spell and announced cost X')
    token_capabilities = validate_single_created_token(effect)
    type_line = str(effect['token']['characteristics'].get('type_line') or '').split(' — ', 1)[0]
    if 'Creature' not in type_line.split():
        raise ValueError('The token instruction must create creatures')
    return (CREATED_TOKEN_WIPE_CAPABILITY, *token_capabilities)


def created_token_counter_payload_dependencies(value):
    if not isinstance(value, Mapping):
        return ()
    operation = value.get('op')
    from .rules.exiled_power import OP, validate
    if 'committed_exiled_power' in value:
        raise ValueError('Exile totals cannot be authored')
    if operation == OP:
        return validate(value)
    if operation == ANNOUNCED_X_CREATE_AND_WIPE:
        return validate_announced_x_token_wipe(value)
    if operation == DESTROY_EXCEPT_CREATED:
        raise ValueError('Created-token destruction results exist only inside their committed continuation')
    if operation not in {CREATE_THEN_COUNTER, COUNTER_CREATED}:
        return ()
    validate_created_token_counter(value)
    if value['schema_version'] == DISTINCT_ARTIFACT_TOKEN_COUNTER_VERSION:
        from .characteristic_fragment_models import DISTINCT_PUBLIC_NAMES_CAPABILITY

        if operation != CREATE_THEN_COUNTER:
            raise ValueError("Artifact token counts require the original creation instruction")
        return (*DEPENDENCIES, DISTINCT_PUBLIC_NAMES_CAPABILITY)
    if uses_attachment_count_counters(value):
        if operation != CREATE_THEN_COUNTER:
            raise ValueError("Attachment counts may be evaluated only within their creation continuation")
        return (*DEPENDENCIES, ATTACHMENT_COUNT_COUNTER_CAPABILITY)
    return DEPENDENCIES
