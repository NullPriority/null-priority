"""Temporary opponent blocking requirement and delegated chooser identity."""
from collections.abc import Mapping
from ..native_rules import native
native_opponent_block_control = native.native_opponent_block_control
native_latest_block_controller = native.native_latest_block_controller
from ..combat_constraints import DeclarationRequirement
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, immutable_fingerprint

CAPABILITY='combat.block.opponent_requirement_controller_choice'
MECHANIC='opponent-block-requirement-and-choice'
OPERATION='grant_opponent_block_control_this_turn'
RULES='opponent_block_control_rules_v1'
BLOCK_PAYMENT_EVENTS = "_delegated_blocker_mana_events"
DEPENDENCIES=(CAPABILITY,'activation.mana_cost.fixed_complex')


def effect():return {'op':OPERATION,'schema_version':1,'player':'$controller'}


def template(text):
    if not native_opponent_block_control(' '.join(text.split())):return None
    return 'opponent-forced-block-controller-choice-v1',(effect(),),None,(MECHANIC,)


def node_capabilities(effects,target_schema,mechanics):
    if target_schema is not None or len(effects)!=1 or MECHANIC not in mechanics or FrozenMap(effects[0])!=FrozenMap(effect()):return ()
    return DEPENDENCIES


def runtime_dependencies(program):
    if CAPABILITY not in getattr(program,'capability_dependencies',()) and not any(e.get('op')==OPERATION for e in program.effects):return ()
    if ((program.event,program.active_zone)!=('activate','battlefield') or not program.ability_id.startswith('ability:')
            or len(program.effects)!=1 or FrozenMap(program.effects[0])!=FrozenMap(effect())
            or program.target_schema is not None or program.cost_schema is None or len(program.handlers)!=1
            or program.event_condition is not None or program.trigger_limit is not None or MECHANIC not in program.coverage):
        raise ValueError('Opponent block control requires its original untargeted battlefield activation')
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    ability=ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    from ..compiler.activated_costs import activated_ability_cost
    if FrozenMap(activated_ability_cost(ability))!=FrozenMap(program.cost_schema):
        raise ValueError('Opponent block control activation schema differs from its catalog')
    if (ability.cost_text.casefold()!='{3}{r/w}{r/w}' or not native_opponent_block_control(' '.join(ability.effect_text.split()))
            or ability.builtin_semantic_key!=program.key or not ability.compiled_cost or ability.mana_ability
            or ability.zones!=('battlefield',) or ability.target_schema is not None
            or ability.tap_source or ability.untap_source or ability.sacrifice_source or ability.discard_source
            or ability.exile_source or ability.life_payment or ability.energy_payment or ability.choices or ability.uncompiled_costs):
        raise ValueError('Opponent block control changed its original hybrid activation price')
    return DEPENDENCIES


def apply(host,effect,*,actor,reason):
    source=effect.get('_runtime_source')
    stack=source.get('stack_ref') if isinstance(source,Mapping) else None
    item=next((i for i in host.state.stack if i.ref==stack),None)
    program=host.semantics.get(item.semantic_key) if item is not None else None
    fields={key:value for key,value in effect.items() if key not in {'_runtime_source','reason'}}
    if (FrozenMap(fields)!=FrozenMap({**effect_template_resolved(actor)}) or item is None
            or item.kind!='activated_ability' or item.controller!=actor or item.context.get('currently_resolving') is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not runtime_dependencies(program) or not set(DEPENDENCIES)<=set(program.capability_dependencies)):
        raise GameRuleError('Opponent block control requires its original resolving activation')
    timestamp=host._next_zone_timestamp()
    for seat in host.active_seats:
        if seat==actor:continue
        stats=host.state.players[seat].stats;rows=list(stats.get(RULES) or ())
        rows.append({'schema_version':1,'turn_sequence':host.state.turn_sequence,'chooser':actor,'timestamp':timestamp})
        stats[RULES]=rows
    host._log(actor,'combat.block_control',f'{actor} controls opponents’ blocker assignments this turn.',
              {'player':actor,'reason':reason},changed_players=list(host.active_seats))


def effect_template_resolved(actor):return {'op':OPERATION,'schema_version':1,'player':actor}


def current_rules(state,defender):
    player=state.players.get(defender)
    if player is None or not player.in_game:return ()
    raw=player.stats.get(RULES,())
    if not isinstance(raw,(list,tuple)):raise GameRuleError('Opponent block rule history is malformed')
    result=[]
    for value in raw:
        if (not isinstance(value,Mapping) or set(value)!={'schema_version','turn_sequence','chooser','timestamp'}
                or type(value['schema_version']) is not int or value['schema_version']!=1
                or type(value['turn_sequence']) is not int or value['turn_sequence']<0
                or type(value['timestamp']) is not int or value['timestamp']<0
                or type(value['chooser']) is not str or not value['chooser']):
            raise GameRuleError('Opponent block rule identity is malformed')
        if value['turn_sequence']==state.turn_sequence:result.append(value)
    return tuple(result)


def chooser(state,defender):
    rows=current_rules(state,defender)
    index=native_latest_block_controller([(row['timestamp'],row['chooser'] in state.active_seats()) for row in rows])
    return rows[index]['chooser'] if index is not None else defender


def required_blockers(host,blockers_by_ref,domains):
    result=[]
    for ref,card in blockers_by_ref.items():
        if not domains.get(ref):continue
        for rule in current_rules(host.state,card.controller):
            if rule['chooser'] not in host.active_seats:continue
            result.append(DeclarationRequirement(requirement_id=f"block:{ref}:opponent-control:{rule['timestamp']}",
                kind='choose',variable=ref,label='This creature blocks this combat if able.'))
    return result


def issue_block_payment(host,*,defender,chooser,blocks,requirements,selected_costs):
    costs = tuple(selected_costs)
    if (defender == chooser or any(cost.payer != defender for cost in costs)
            or any(type(value) is not int or value < 0 for value in requirements.values())):
        raise GameRuleError('Delegated block payment requires a distinct payer and positive cost')
    quote = {"costs": [cost.to_dict() for cost in costs],
             "requirements": {key: value for key, value in requirements.items() if value}}
    # The issued selection must be resumable before suspending declaration.
    _restore_payment(defender, {"blocks": blocks}, quote)
    host.permissions.issue(kind='combat.block_payment',role='pilot',actors=[defender],allowed_actions=['choose'],
        payload_by_actor={defender:{'chooser':chooser,'defender':defender,'blocks':blocks,
            **quote,
            'payable':host._cost_is_affordable(defender,requirements,spend_context='combat_declaration'),
            'payment':{'default':'auto','manual_fields':['mana','payment'],'spend_context':'combat_declaration'}}},
        continuation={'schema_version':1,'defender':defender,'chooser':chooser,'blocks':blocks,
                      'turn_sequence':host.state.turn_sequence,'blocker_cursor':host.state.combat.blocker_cursor})


def _restore_payment(seat, frame, quote):
    """Rebuild only the server-issued selection, never a client cost vector."""
    from ..declaration_costs import DeclarationCost
    from .protected_attack_payments import LockedDeclarationPayment

    try:
        if not isinstance(quote, Mapping) or set(quote) != {"costs", "requirements"}:
            raise ValueError
        rows = quote["costs"]
        costs = []
        for row in rows:
            if any(type(row[key]) is not str or not row[key] for key in ("id", "variable", "option")):
                raise ValueError
            mana = tuple(row["mana"].items())
            if not mana or any(type(amount) is not int for _, amount in mana):
                raise ValueError
            cost = DeclarationCost(row["id"], row["variable"], row["option"], seat,
                                   mana, row["source"], row["label"])
            if cost.to_dict() != dict(row):
                raise ValueError
            costs.append(cost)
        mapping = {key: tuple(value) if isinstance(value, list) else value
                   for key, value in frame["blocks"].items()}
        plan = LockedDeclarationPayment.capture(seat, costs, mapping, {})
        due = {key: amount for key, amount in plan.mana if amount}
        if (len({cost.cost_id for cost in costs}) != len(costs)
                or not due or tuple(costs) != plan.selected or quote["requirements"] != due
                or any(type(value) is not int for value in quote["requirements"].values())):
            raise ValueError
        return plan
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise GameRuleError("Delegated block payment lost its locked selection") from exc


def _validate_payment_frame(host, frame, actors):
    from .master_warcraft import effective_block_chooser

    combat = host.state.combat
    required = {'schema_version', 'defender', 'chooser', 'blocks', 'turn_sequence', 'blocker_cursor'}
    if (combat is None or not isinstance(frame, Mapping) or set(frame) != required
            or type(frame['schema_version']) is not int or frame['schema_version'] != 1
            or type(frame['turn_sequence']) is not int or frame['turn_sequence'] != host.state.turn_sequence
            or type(frame['blocker_cursor']) is not int or frame['blocker_cursor'] != combat.blocker_cursor
            or actors != [frame['defender']] or frame['defender'] == frame['chooser']
            or effective_block_chooser(host.state, frame['defender']) != frame['chooser']
            or not isinstance(frame['blocks'], Mapping)):
        raise GameRuleError('Delegated block payment lost its exact original defender and assignment')


def complete_block_payment(host,decision):
    frame=decision.continuation
    _validate_payment_frame(host, frame, decision.actors)
    response=decision.responses[frame['defender']]
    if type(response.get('pay')) is not bool:raise GameRuleError('Choose whether to pay the blocker costs')
    if response['pay'] is False:
        if set(response)-{'action','action_id','choice_schema','pay'}:
            raise GameRuleError('Declining block payment cannot spend mana')
        host._issue_next_blocker();return
    from ..mana_payment_continuations import execute_mana_choice_capable_priority_action
    payload={**{key:value for key,value in response.items() if key not in {'action','action_id','choice_schema','pay'}},
             '_delegated_blocker_frame':dict(frame)}
    quote = decision.payload_by_actor[frame["defender"]]
    if not isinstance(quote, Mapping) or any(
        quote.get(key) != frame[key] for key in ("blocks", "defender", "chooser")
    ):
        raise GameRuleError("Block payment quote no longer matches the delegated assignment")
    payload["_block_cost_lock"] = {key: quote.get(key) for key in ("costs", "requirements")}
    execute_mana_choice_capable_priority_action(host,seat=frame['defender'],action='combat_block_payment',
        response=payload,payment_id=f"combat-block:{frame['turn_sequence']}:{frame['blocker_cursor']}:{frame['defender']}",
        trusted_resume=True)


def _current_block_cost_events(batch, seat):
    from ..semantic_runtime.zone_life_followup import zone_life_is_pending

    if zone_life_is_pending(batch):
        return batch.events
    result = []
    for event in batch.events:
        payload = event.payload
        if event.kind == "counter.place" and payload.get("placing_player") == seat:
            result.append(event)
        elif event.kind == "zone.change" and event.affected_object is not None:
            ref = payload.get("object_ref")
            if (event.affected_object.controller == seat and payload.get("origin") == "battlefield"
                    and payload.get("destination") in {"graveyard", "exile"}
                    and type(ref) is str and ref and event.event_id.startswith("zone.change:")
                    and event.event_id.endswith(":" + ref)):
                result.append(event)
    if not result or len(result) != len(batch.events):
        raise ValueError("Delegated block payment needs its actual mana-source replacements")
    return tuple(result)


def block_payment_mana_event_id(event, response):
    from ..mana_mode_effects import mana_sacrifice_payment_event_id

    if event.kind != "zone.change":
        return event.event_id
    payment_id = response.get("_mana_payment_id")
    ref = event.payload.get("object_ref")
    if type(payment_id) is not str or not payment_id or type(ref) is not str or not ref:
        raise ValueError("Delegated block sacrifice lost its mana payment or source")
    return mana_sacrifice_payment_event_id(payment_id, ref)


def _block_payment_receipts(batch, response, seat):
    from ..semantic_runtime.graveyard_exile import direct_token_event_id, direct_token_is_pending

    if direct_token_is_pending(batch):
        return {direct_token_event_id(batch): immutable_fingerprint(batch.to_dict())}
    return {
        block_payment_mana_event_id(event, response): immutable_fingerprint(event.to_dict())
        for event in _current_block_cost_events(batch, seat)
    }


def seal_block_payment_events(batch, response, seat):
    """Retain only immutable events produced by the actual defender's payment."""
    existing = response.get(BLOCK_PAYMENT_EVENTS, {})
    if not isinstance(existing, Mapping):
        raise ValueError("Delegated block mana replacement receipts are malformed")
    return {**existing, **_block_payment_receipts(batch, response, seat)}


def block_payment_prior_event_ids(response):
    from ..replacement.model import ReplacementEffectError

    receipts = response.get(BLOCK_PAYMENT_EVENTS, {})
    journal = response.get("_mana_replacement_selections") or {}
    if (not isinstance(receipts, Mapping) or not isinstance(journal, Mapping)
            or any(type(key) is not str or not key or type(value) is not str or len(value) != 64
                   or any(char not in "0123456789abcdef" for char in value) for key, value in receipts.items())):
        raise ReplacementEffectError("Delegated block mana replacement receipts are malformed")
    return set(receipts).intersection(journal)


def block_payment_cost_event_ids(batch, response, seat):
    from ..replacement.model import ReplacementEffectError

    try:
        receipts = response.get(BLOCK_PAYMENT_EVENTS)
        journal = response.get("_mana_replacement_selections") or {}
        if not isinstance(receipts, Mapping) or not isinstance(journal, Mapping):
            raise ValueError("Delegated block mana replacement receipts are malformed")
        current = _block_payment_receipts(batch, response, seat)
        if (any(receipts.get(key) != proof for key, proof in current.items())
                or set(receipts) - set(current) - set(journal)
                or any(type(value) is not str or len(value) != 64
                       or any(char not in "0123456789abcdef" for char in value) for value in receipts.values())):
            raise ValueError("Delegated block payment lost a committed mana-source replacement")
    except ValueError as exc:
        raise ReplacementEffectError(str(exc)) from exc
    return set(receipts)


def commit_accepted_block_payment(host,seat,response):
    from types import SimpleNamespace
    frame=response.get('_delegated_blocker_frame')
    _validate_payment_frame(host, frame, [seat])
    payment = {key: value for key, value in response.items()
               if key not in {"_delegated_blocker_frame", "_block_cost_lock", BLOCK_PAYMENT_EVENTS}}
    synthetic=SimpleNamespace(actors=[seat],responses={seat:{**payment,'blocks':dict(frame['blocks'])}},continuation={})
    plan = _restore_payment(seat, frame, response.get("_block_cost_lock"))
    host._complete_blockers(synthetic, accepted_plan=plan)
