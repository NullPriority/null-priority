"""Closed per-opponent total-mana exile and turn-limited cast authority."""
from collections.abc import Mapping
from _quorune_rules_native import native_opponent_total_exile_only_body, native_opponent_total_free_cast_body
from ..replacement.immutable import FrozenMap

SCOPE='opponents_total_mana_free_cast'
EXILE_SCOPE = "opponents_total_mana_exile_only"
SCAN_SCOPES = (SCOPE, EXILE_SCOPE)
VERSION=20
STEP_VERSION=21
GRANT_FIELD='opponent_total_mana_free_cast_receipt'
CAPABILITY='library.exile.opponents_total_mana_value_turn_free_cast'
MECHANIC='opponents-total-mana-value-free-cast'
EXILE_CAPABILITY = "library.exile.opponents_total_mana_value"
EXILE_MECHANIC = "opponents-total-mana-value-exile"
EXILE_OPERATION = "opponent_total_mana_exile_only_scan"
DEPENDENCIES=(CAPABILITY,'zone.change.destination_replacement','trigger.placement.apnap')
EXILE_DEPENDENCIES = (EXILE_CAPABILITY, *DEPENDENCIES[1:])


def instruction(player='$controller', *, scope=SCOPE):
    if scope == EXILE_SCOPE:
        return {"op": EXILE_OPERATION, "schema_version": VERSION, "player": player, "scope": EXILE_SCOPE, "minimum_total": 20}
    return {'op':'opponent_total_mana_exile_scan','schema_version':VERSION,'player':player,'scope':SCOPE,'minimum_total':5}


def template(text):
    material = " ".join(text.split())
    if native_opponent_total_exile_only_body(material):
        return ("opponents-total-twenty-exile-v1", (instruction(scope=EXILE_SCOPE),), None, (EXILE_MECHANIC,))
    if not native_opponent_total_free_cast_body(material):return None
    return ('opponents-total-five-turn-free-cast-v1',(instruction(),),None,(MECHANIC,))


def node_capabilities(effects,schema,mechanics):
    if len(effects) == 1 and effects[0].get("scope") == EXILE_SCOPE:
        if (EXILE_MECHANIC not in mechanics or schema is not None
                or any(type(effects[0].get(key)) is not int for key in ("schema_version", "minimum_total"))
                or FrozenMap(effects[0]) != FrozenMap(instruction(scope=EXILE_SCOPE))):
            return ()
        return EXILE_DEPENDENCIES
    if (MECHANIC not in mechanics or schema is not None or len(effects)!=1
            or type(effects[0].get('schema_version')) is not int or FrozenMap(effects[0])!=FrozenMap(instruction())):
        return ()
    return DEPENDENCIES


def runtime_dependencies(program):
    marked=any(effect.get('scope') in SCAN_SCOPES for effect in program.effects)
    if not marked and not {CAPABILITY, EXILE_CAPABILITY}.intersection(getattr(program, "capability_dependencies", ())):return ()
    required=node_capabilities(program.effects,program.target_schema,program.coverage)
    if (not required or (program.event,program.active_zone)!=('resolve','stack')
            or not program.ability_id.startswith('spell:') or program.handlers or program.cost_schema is not None
            or program.event_condition is not None):
        raise ValueError('Opponent total-mana exile requires its complete original resolving spell')
    return required


def validate_instruction(value, *, actor=None):
    player='$controller' if actor is None else actor
    scope = value.get("scope") if isinstance(value, Mapping) else None
    if (not isinstance(value,Mapping) or type(value.get('schema_version')) is not int
            or scope not in SCAN_SCOPES or type(value.get('minimum_total')) is not int
            or FrozenMap(value)!=FrozenMap(instruction(player, scope=scope))):
        raise ValueError('Opponent total-mana scan requires the original fixed threshold and controller')
    return scope


def validate_scan_effect(value, *, actor):
    from ..mana_value_exile_model import ManaValueExileProgress
    from ..rules.library_selection import LibrarySelectionObjectIdentity
    if value.get('schema_version') == VERSION:
        return validate_instruction(value,actor=actor)
    fields={'op','schema_version','player','scope','instruction','owners','index','progress','results','pending'}
    if (not isinstance(value,Mapping) or set(value)!=fields or type(value.get('schema_version')) is not int
            or value['schema_version']!=STEP_VERSION or value['player']!=actor
            or value['scope'] not in SCAN_SCOPES or not isinstance(value['owners'],(list,tuple))
            or not value['owners'] or any(type(seat) is not str or not seat or seat==actor for seat in value['owners'])
            or len(set(value['owners']))!=len(value['owners']) or type(value['index']) is not int
            or not 0<=value['index']<len(value['owners']) or not isinstance(value['results'],(list,tuple))):
        raise ValueError('Opponent scan continuation is malformed')
    original = value['instruction']
    scope = validate_instruction(original,actor=actor)
    progress=ManaValueExileProgress.from_dict(value['progress'])
    if (value['scope'] != scope or value['op'] != original['op'] or progress.minimum_total != original['minimum_total']
            or progress.complete or scope == EXILE_SCOPE and value['results']):
        raise ValueError('Opponent scan cannot continue a completed or changed threshold')
    LibrarySelectionObjectIdentity.from_dict(value['pending'])
    return scope


def resolving_scan_program(host, *, actor, source_ref):
    from ..errors import GameRuleError
    item=next((value for value in host.state.stack if value.ref==source_ref),None)
    program=host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (item is None or item.kind not in {'spell','spell_copy'} or item.controller!=actor
            or item.context.get('currently_resolving') is not True or item.targets or program is None
            or not host.semantic_program_is_current_trusted(program)):
        raise GameRuleError('Opponent scan requires its original trusted resolving spell')
    try:required=runtime_dependencies(program)
    except (ValueError,TypeError,KeyError) as exc:raise GameRuleError(str(exc)) from exc
    if not required or not set(required)<=set(program.capability_dependencies):
        raise GameRuleError('Opponent scan lost its independent source authority')
    return item


def scan_library_refs(host, *, actor, value):
    from ..errors import GameRuleError
    validate_scan_effect(value,actor=actor)
    item=next((row for row in reversed(host.state.stack) if row.context.get('currently_resolving')),None)
    if item is None:raise GameRuleError('Opponent scan has no resolving source')
    resolving_scan_program(host,actor=actor,source_ref=item.ref)
    program = host.semantics.get(item.semantic_key)
    submitted = value if value['schema_version'] == VERSION else value['instruction']
    if FrozenMap(submitted) != FrozenMap({**program.effects[0], "player": actor}):
        raise GameRuleError("Opponent scan cannot change its resolving spell's scan authority")
    owners=tuple(seat for seat in host.apnap_order() if seat!=actor)
    if value['schema_version']==STEP_VERSION and tuple(value['owners'])!=owners:
        raise GameRuleError('Opponent scan changed its original owner order')
    return {owner:([host.state.cards[library[-1]].ref] if library else [])
            for owner in owners for library in (host.state.players[owner].zones['library'],)}


def grant_scan_permissions(host, effect, *, actor, reason):
    from ..errors import GameRuleError
    from ..impulse_access import grant_temporary_cast_permission
    from ..impulse_access_model import ImpulseAccessDuration, TemporaryCastPermissionGrant
    from ..rules.library_selection import LibrarySelectionObjectIdentity
    fields={'op','player',GRANT_FIELD}
    clean={key:value for key,value in effect.items() if key not in {'reason','_runtime_source'}}
    receipt=clean.get(GRANT_FIELD); source=effect.get('_runtime_source')
    if (set(clean)!=fields or clean['op']!='grant_cast_permission' or clean['player']!=actor
            or not isinstance(receipt,Mapping) or set(receipt)!={'schema_version','results'}
            or type(receipt['schema_version']) is not int or receipt['schema_version']!=1
            or not isinstance(receipt['results'],(tuple,list)) or not isinstance(source,Mapping)
            or type(source.get('stack_ref')) is not str):
        raise GameRuleError('Opponent scan grant requires its closed resolving receipt')
    item=resolving_scan_program(host,actor=actor,source_ref=source['stack_ref'])
    if host.semantics.get(item.semantic_key).effects[0].get("scope") != SCOPE:
        raise GameRuleError("This opponent scan grants no cast permission")
    seen=set(); granted=[]
    for raw in receipt['results']:
        if (not isinstance(raw,Mapping) or set(raw)!={'owner','identity','mana_value'}
                or type(raw['owner']) is not str or raw['owner']==actor or raw['owner'] not in host.state.players
                or type(raw['mana_value']) is not int or raw['mana_value']<0):
            raise GameRuleError('Opponent scan grant has malformed committed entries')
        identity=LibrarySelectionObjectIdentity.from_dict(raw['identity'])
        if identity.object_id in seen:raise GameRuleError('Opponent scan grant repeats an object')
        seen.add(identity.object_id)
        card=host.state.cards.get(identity.object_id)
        if (card is None or card.ref!=identity.ref or card.logical_object_id!=identity.logical_object_id
                or card.owner!=raw['owner'] or card.zone!='exile' or card.face_down or not card.is_card_object):
            continue
        grant=TemporaryCastPermissionGrant(actor,ImpulseAccessDuration.END_OF_TURN,None,True,item.ref)
        grant_temporary_cast_permission(host,card=card,grant=grant,reason=reason,
            exclusive_free_cast=True,exile_incarnation=identity.logical_object_id)
        granted.append(card.ref)
    return tuple(granted)
