"""Resolution-created next-spell rules using the shared journal and cost query."""
from __future__ import annotations

from .continuous_effect_model import ContinuousEffectDuration
from .next_spell_cost_model import (
    NEXT_TURN_SPELL_COST_VERSION, NEXT_ELIGIBLE_FREE_VERSION, ResolvedNextSpellCostReduction, validate_next_spell_cost_instruction,
    UNDAUNTED_GRANT_VERSION, UNDAUNTED_SUBJECTS,
)
from .cast_cost_modifiers import CastCostAffectedController,PublicCastCostModifierSpec
from .object_query import object_matches_query,object_query_result


def _undaunted_component():
    from .continuous_effect_model import ContinuousOperation, Layer
    from .continuous_effect_state import ResolutionContinuousComponent

    return ResolutionContinuousComponent(Layer.ABILITY, "6", (ContinuousOperation("add_ability", "Undaunted"),))


def _grant_undaunted(host, actor, source):
    """Give the two next-match windows one resolution identity, not a locked price."""
    from .continuous_effect_state import PendingNextSpellEffect, register_pending_next_spell_effect
    from .errors import GameRuleError
    from .next_spell_cost_model import UNDAUNTED_GRANT_CAPABILITY
    from .rules.temporary_cast_restrictions import temporary_cast_runtime_dependencies

    item = next((entry for entry in host.state.stack if entry.ref == source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item and item.semantic_key else None
    if (source.object_id is None or source.logical_object_id is None or program is None
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor or item.context.get("currently_resolving") is not True
            or item.source_object_id != source.object_id
            or item.context.get("source_logical_object_id") != source.logical_object_id
            or not host.semantic_program_is_current_trusted(program)
            or UNDAUNTED_GRANT_CAPABILITY not in temporary_cast_runtime_dependencies(program)):
        raise GameRuleError("Next-spell Undaunted requires its original resolving trigger")
    stamp = host._next_zone_timestamp()
    group = f"undaunted:{source.stack_ref}:{stamp}"
    for index, query in enumerate(UNDAUNTED_SUBJECTS):
        register_pending_next_spell_effect(host, PendingNextSpellEffect(
            effect_id=f"{group}:{index}", source_id=source.stack_ref, timestamp=stamp, controller=actor,
            spell_query=query, components=(_undaunted_component(),), carry_to_permanent=False,
            created_turn_sequence=host.state.turn_sequence,
        ))
    host._log(actor, "casting.next_undaunted.created",
              "The next artifact creature spell and the next Spacecraft spell gain undaunted this turn.",
              {"source": source.stack_ref}, importance=1)
    return group


def _undaunted_group(entry, seat):
    if not entry.effect_id.startswith("undaunted:"):
        if any(op.op == "add_ability" and op.value == "Undaunted"
               for component in entry.components for op in component.operations):
            raise ValueError("Undaunted has no authenticated next-spell grant")
        return None
    group = f"undaunted:{entry.source_id}:{entry.timestamp}"
    if (entry.controller != seat or entry.duration is not ContinuousEffectDuration.UNTIL_END_OF_TURN
            or entry.carry_to_permanent or not entry.consume_on_match
            or entry.components != (_undaunted_component(),)
            or entry.spell_query not in UNDAUNTED_SUBJECTS
            or entry.effect_id != f"{group}:{UNDAUNTED_SUBJECTS.index(entry.spell_query)}"):
        raise ValueError("Invalid pending Undaunted subject or grant")
    return group


def _unique_spell_grants(entries, seat):
    """One spell can be both subjects of a single resolution (CR 611.2f)."""
    seen = set()
    for entry in entries:
        group = _undaunted_group(entry, seat)
        if group is not None:
            if group in seen:
                continue
            seen.add(group)
        yield entry


def attach_reserved_spell_grants(reservation, host, proposal, card, *, consume):
    """Attach each ability once. Consume every matched window, including overlaps."""
    unique = tuple(_unique_spell_grants(reservation.effects, proposal.seat))
    if len(unique) == len(reservation.effects):
        return reservation.attach(host, proposal, card, consume=consume)
    from .continuous_effect_state import attach_pending_next_spell_effects

    attached = attach_pending_next_spell_effects(host, proposal.seat, card, unique, consume=False)
    if consume:
        reservation.consume(host, proposal)
    return attached


def _undaunted_prices(host, seat, card, cast_type_line, face_down_method):
    from .continuous_effect_state import PENDING_NEXT_SPELL_EFFECTS_WINDOW, pending_next_spell_effects

    if PENDING_NEXT_SPELL_EFFECTS_WINDOW not in host.state.players[seat].stats:
        return ()
    grants = tuple(e for e in pending_next_spell_effects(host.state, seat) if _undaunted_group(e, seat))
    if not grants:
        return ()
    from .rules.casting.source_placement import prospective_cost_spell_row
    from .self_cast_reductions import CastReductionMetric, CastReductionMetricKind, cast_reduction_multiplier

    row = prospective_cost_spell_row(host, seat, card, cast_type_line=cast_type_line,
                                     face_down_method=face_down_method)
    matches = (e for e in grants if object_matches_query(row, e.spell_query))
    count = cast_reduction_multiplier(host, seat, CastReductionMetric(kind=CastReductionMetricKind.OPPONENT_COUNT))
    return tuple(PublicCastCostModifierSpec(CastCostAffectedController.SOURCE_CONTROLLER,
                                            (e.spell_query,), -count)
                 for e in _unique_spell_grants(matches, seat) if count)


def apply_next_spell_cost_reduction(host,effect,*,actor,reason,operation=None):
    from .continuous_effect_state import commit_continuous_effect,resolution_effect_source
    public={key:value for key,value in effect.items() if key!='_runtime_source'}
    query,_=validate_next_spell_cost_instruction(public,resolved=True)
    host._require_seat(actor,in_game=True)
    source=resolution_effect_source(host,effect)
    if public["schema_version"] == UNDAUNTED_GRANT_VERSION:
        return _grant_undaunted(host, actor, source)
    next_turn = public['schema_version'] == NEXT_TURN_SPELL_COST_VERSION
    pending=ResolvedNextSpellCostReduction(host._next_ref('NC'),source.stack_ref,
        host._next_zone_timestamp(),actor,query,public['amount'],schema_version=public['schema_version'],
        face_down_only=public.get('face_down_only',False),
        duration=ContinuousEffectDuration.UNTIL_NEXT_TURN if next_turn else ContinuousEffectDuration.UNTIL_END_OF_TURN,
        expires_on_next_turn_of=actor if next_turn else None)
    commit_continuous_effect(host.state,pending)
    if next_turn:
        host._log(actor, 'casting.next_turn_cost.created', 'A casting cost reduction applies until your next turn.',
            {'effect_id': pending.effect_id, 'amount': pending.amount, 'spell_query': query.to_dict()}, importance=1)
    elif pending.schema_version == NEXT_ELIGIBLE_FREE_VERSION:
        host._log(actor, "casting.next_alternative.created", "The next eligible creature spell has a mana alternative.",
                  {"effect_id": pending.effect_id, "spell_query": query.to_dict()}, importance=1)
    elif pending.schema_version == 2:
        host._log(actor,'casting.turn_cost.created','A casting cost reduction applies this turn.',
            {'effect_id':pending.effect_id,'amount':pending.amount,'spell_query':query.to_dict(),
             'face_down_only':pending.face_down_only},importance=1)
    else:
        host._log(actor,'casting.next_cost.created','A next-spell cost reduction applies.',
            {'effect_id':pending.effect_id,'amount':pending.amount,'spell_query':query.to_dict()},importance=1)
    return pending.effect_id


def matching_next_spell_cost_reductions(host,seat,card,cast_type_line=None,face_down_method=None):
    pending=tuple(effect for effect in host.state.continuous_effects or ()
        if isinstance(effect,ResolvedNextSpellCostReduction) and effect.controller==seat)
    if not pending:return ()
    from .compiled_cast_timing import prospective_conditional_flash_spell_data
    data=dict(prospective_conditional_flash_spell_data(host,card,seat,face_down_method=face_down_method))
    if cast_type_line is not None:data['type_line']=cast_type_line
    row=object_query_result(card,data,type_parts=host._type_parts(str(data.get('type_line') or '')),
        known_to_actor=True,attached_to_ref=None)
    from .morph import FACE_DOWN_CAST_METHODS

    return tuple(effect for effect in pending
        if (not effect.face_down_only or face_down_method in FACE_DOWN_CAST_METHODS)
        and object_matches_query(row,effect.spell_query))


def active_next_spell_cost_reductions(host,seat,card,cast_type_line=None,face_down_method=None):
    ordinary = tuple(PublicCastCostModifierSpec(CastCostAffectedController.SOURCE_CONTROLLER,
        (effect.spell_query,),-effect.amount)
        for effect in matching_next_spell_cost_reductions(host,seat,card,cast_type_line,face_down_method) if effect.amount)
    return ordinary + _undaunted_prices(host, seat, card, cast_type_line, face_down_method)


def next_eligible_free_base_options(host, seat, card, *, cast_type_line, has_mana_x, x_value, commander_tax):
    if has_mana_x and x_value not in (None, 0):
        return []
    matched = tuple(effect for effect in matching_next_spell_cost_reductions(host, seat, card, cast_type_line)
                    if effect.schema_version == NEXT_ELIGIBLE_FREE_VERSION)
    if not matched:
        return []
    source = min(matched, key=lambda effect: (effect.timestamp, effect.effect_id))
    return [{"id": f"next-eligible-free:{source.effect_id}", "kind": "alternate",
             "label": "Cast without paying its mana cost",
             "requirements": host._mana_vector({"GENERIC": commander_tax}),
             **({"x_value_policy": "zero"} if has_mana_x else {})}]


def consume_next_spell_rules(host,proposal,card,*,preparing):
    """Preserve historical next-spell flags and consume only completed casts."""
    stats=host.state.players[proposal.seat].stats
    from .rules.next_spell_payment import capture_next_spell_payments
    used_improvise,next_payments=capture_next_spell_payments(stats,host.state.turn_sequence,preparing=preparing)
    read=stats.get if preparing else stats.pop
    used_uncounterable=bool(read('next_spell_uncounterable',False))
    if not preparing:
        from .continuous_effect_state import consume_continuous_effects
        from .semantic_runtime.mana_casting_obscuring_panoptic_runtime import consume_p2_b2_06_next_face_down_cost_reductions
        matched=matching_next_spell_cost_reductions(host,proposal.seat,card,proposal.type_line)
        consume_continuous_effects(host.state, tuple(
            effect.effect_id for effect in matched if effect.schema_version in {1, NEXT_ELIGIBLE_FREE_VERSION}
        ))
        consume_p2_b2_06_next_face_down_cost_reductions(host, proposal, preparing=preparing)
    return used_improvise,used_uncounterable,next_payments
