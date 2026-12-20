from __future__ import annotations

"""Current source permission, price decoration and canonical usage coordination."""

from copy import deepcopy
import hashlib

from ...ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ...activation_usage import cast_grant_usage_available, commit_cast_grant_usage
from ...card_program_faces import program_matches_face
from ...card_programs.admission import program_has_complete_card_program_admission
from ...cast_lifecycles import retrace_land_discard_cost_descriptor
from ...object_query import object_matches_query, object_query_result
from ...util import stable_json
from ..turn_cast_grant_model import (
    COMMAND_GRAVEYARD_CAST_HANDLER, TURN_CAST_GRANT_EVENT, TURN_CAST_GRANT_FIELD,
    GRAVEYARD_SPELL_PERMANENT_TYPES, TURN_CAST_GRANT_HANDLERS, TURN_CAST_RETRACE_HANDLER,
    TURN_CAST_SUBTYPE_RETRACE_HANDLER,
    TurnCastGrantScope, TurnCastGrantSpec,
    cast_grant_usage_key, validate_turn_cast_grant_use,
)
from .face_queries import current_printed_cast_mana_cost


def _battlefield_turn_cast_sources(host, seat):
    on_own_turn = host.state.active_player == seat
    candidates = []
    for source in host._semantic_event_sources(zones={'battlefield'}):
        if source.zone != 'battlefield' or source.phased_out or source.controller != seat:
            continue
        record = host.card_record(source)
        if record is None:
            continue
        for program in host.semantics.runtime_handler_programs_for_oracle(
            record.oracle_id, active_zone='battlefield', event=TURN_CAST_GRANT_EVENT,
        ):
            handlers = {d.get('handler_id') for d in program.handlers}
            if not handlers & TURN_CAST_GRANT_HANDLERS:
                continue
            if not on_own_turn and TURN_CAST_SUBTYPE_RETRACE_HANDLER not in handlers:
                continue
            if (
                host.semantic_program_is_current_trusted(program)
                and program_has_complete_card_program_admission(program)
                and program_matches_face(record, program, source)
                and (
                    TURN_CAST_RETRACE_HANDLER in handlers
                    or TURN_CAST_SUBTYPE_RETRACE_HANDLER in handlers
                    or cast_grant_usage_available(
                        source, ability_id=program.key, turn_sequence=host.state.turn_sequence)
                )
            ):
                candidates.append((source, program))
    return tuple(candidates)


def _command_graveyard_cast_sources(host, seat):
    from ...emblem_programs import command_emblem_programs

    player = host.state.players.get(seat)
    if player is None or not player.in_game:
        return ()
    candidates = []
    for object_id in player.zones['command']:
        source = host.state.cards.get(object_id)
        if (
            source is None or source.zone != 'command' or source.object_kind != 'emblem'
            or source.owner != seat or source.controller != seat or source.phased_out
        ):
            continue
        for program in command_emblem_programs(
            host.semantics, source, program_is_trusted=host.semantic_program_is_current_trusted,
        ):
            if (
                program.event == TURN_CAST_GRANT_EVENT
                and any(d.get('handler_id') == COMMAND_GRAVEYARD_CAST_HANDLER for d in program.handlers)
                and program_has_complete_card_program_admission(program)
            ):
                candidates.append((source, program))
    return tuple(candidates)


def _available_grant_uses(host, source, program, spec, *, row, for_land):
    base = {
        "source": source.object_id, "logical": source.logical_object_id, "program": program.key,
        "source_ref": source.ref, "source_label": source.printed_name, "turn": host.state.turn_sequence,
        "grant": spec.to_dict(), "original_cost_id": "normal",
    }
    if not spec.per_permanent_type:
        return (base,)
    types = ("land",) if for_land else tuple(kind for kind in GRAVEYARD_SPELL_PERMANENT_TYPES if kind in row.types)
    return tuple({**base, "permanent_type": kind} for kind in types
                 if cast_grant_usage_available(source, ability_id=cast_grant_usage_key(program.key, kind),
                                               turn_sequence=host.state.turn_sequence))


def _retrace_use_fields(host, seat, card, spec, *, selected_types):
    physical = host.state.cards.get(card.object_id)
    if (physical is None or physical.zone != 'graveyard' or card.zone != 'graveyard'
            or physical.owner != seat or physical.object_kind != 'card'
            or physical.logical_object_id != card.logical_object_id
            or physical.face_down or card.face_down or 'land' in selected_types):
        return None
    effective = host._effective_card_data(physical)
    physical_row = object_query_result(physical, effective,
        type_parts=host._type_parts(str(effective.get('type_line') or '')),
        known_to_actor=True, attached_to_ref=None)
    if not object_matches_query(physical_row, spec.predicates_any[0]):
        return None
    record = host.card_record(physical)
    if record is None:
        return None
    face = card.active_face
    if face is None and record.faces:
        face = str(record.faces[0]['name'])
    return {'controller': seat, 'graveyard_logical_object_id': physical.logical_object_id,
            'cast_face': face, 'printed_mana_cost': current_printed_cast_mana_cost(host, card, record)}


def _battlefield_subtype_retrace_effect_sources(host, seat):
    candidates = []
    for source in host._semantic_event_sources(zones={'battlefield'}):
        if source.zone != 'battlefield' or source.phased_out or source.controller != seat:
            continue
        record = host.card_record(source)
        if record is None:
            continue
        for program in host.semantics.programs_for_oracle(
            record.oracle_id, active_zone='battlefield', event=TURN_CAST_GRANT_EVENT,
        ):
            if not host.semantic_program_is_current_trusted(program):
                continue
            if not program_matches_face(record, program, source):
                continue
            if (getattr(program, 'provenance', {}) or {}).get('template_id') == 'p2-b2-08-deeproot-historian-retrace-v1':
                candidates.append((source, program, ('druid', 'merfolk')))
    return tuple(candidates)


def current_turn_cast_grants(host, seat, card, *, cast_type_line=None, for_land=False):
    if card.zone == "exile" and not for_land:
        from ..linked_death_cast import permits
        from ..resolved_graveyard_creature_cast import creature_cast_use, current_creature_cast_receipts

        receipts = current_creature_cast_receipts(host, seat, linked=True)
        if not receipts:
            return ()
        line = cast_type_line or host._effective_card_data(card).get("type_line")
        types = host._type_parts(str(line or ""))[0]
        return tuple(creature_cast_use(receipt, label, linked=True) for receipt, label in receipts
                     if permits(host, card, receipt, types))
    if card.owner != seat or card.object_kind != 'card':
        return ()
    battlefield = _battlefield_turn_cast_sources(host, seat)
    subtype_retrace = _battlefield_subtype_retrace_effect_sources(host, seat) if card.zone == 'graveyard' and not for_land else ()
    command = _command_graveyard_cast_sources(host, seat) if card.zone == 'graveyard' and not for_land else ()
    from ..resolved_graveyard_creature_cast import creature_cast_use, current_creature_cast_receipts

    resolved = current_creature_cast_receipts(host, seat) if card.zone == "graveyard" and not for_land else ()
    if not battlefield and not subtype_retrace and not command and not resolved:
        return ()
    from ...semantic_runtime.cast_costs import default_cast_cost_component_registry

    registry = default_cast_cost_component_registry()
    current = host._effective_static_component_key_map() if battlefield else {}
    effective = dict(host._effective_card_data(card))
    if cast_type_line is not None:
        effective['type_line'] = cast_type_line
    row = object_query_result(card, effective, type_parts=host._type_parts(str(effective.get('type_line') or '')),
        known_to_actor=True, attached_to_ref=None)
    result = []
    for source, program in (*battlefield, *command):
        emblem = source.zone == 'command'
        if not emblem and (
            CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or program.key not in current.get(source.object_id, ())
        ):
            continue
        for descriptor in program.handlers:
            handler = descriptor.get('handler_id')
            if handler not in TURN_CAST_GRANT_HANDLERS or (handler == COMMAND_GRAVEYARD_CAST_HANDLER) != emblem:
                continue
            for spec in registry.lower(descriptor, None):
                if spec.grants_retrace:
                    if not for_land:
                        quote = _retrace_use_fields(host, seat, card, spec, selected_types=row.types)
                        if quote is not None:
                            use, = _available_grant_uses(host, source, program, spec, row=row, for_land=False)
                            result.append({**use, **quote})
                    continue
                from ...turn_history import current_graveyard_incarnation_qualifies

                if (for_land and not spec.allow_land_play) or not current_graveyard_incarnation_qualifies(
                        host.state.turn_history, turn_sequence=host.state.turn_sequence,
                        card=card, qualification=spec.qualification):
                    continue
                if card.zone == 'library':
                    library = host.state.players[seat].zones['library']
                    eligible_origin = 'library_top' in spec.origins and bool(library) and library[-1] == card.object_id
                else:
                    eligible_origin = card.zone in spec.origins
                if eligible_origin and (for_land or any(object_matches_query(row, predicate) for predicate in spec.predicates_any)):
                    result.extend(_available_grant_uses(host, source, program, spec, row=row, for_land=for_land))
    if resolved and "creature" in row.types:
        result.extend(creature_cast_use(receipt, label) for receipt, label in resolved)
    if subtype_retrace and not for_land:
        from ..turn_cast_grant_model import subtype_graveyard_retrace_grant
        for source, program, subtypes in subtype_retrace:
            spec = subtype_graveyard_retrace_grant(subtypes)
            quote = _retrace_use_fields(host, seat, card, spec, selected_types=row.types)
            if quote is not None:
                use, = _available_grant_uses(host, source, program, spec, row=row, for_land=False)
                result.append({**use, **quote})
    return tuple(sorted(result, key=lambda r: (r['source'], r['program'], r.get("grant_id", ""))))


def _per_type_use(use):
    return "permanent_type" in use


def _bestow_graveyard_grant_permission(host, seat, card):
    if card.zone != "graveyard":
        return False
    from ...compiled_bestow import compiled_fixed_mana_bestow_spec

    bestow = compiled_fixed_mana_bestow_spec(host, card)
    return bestow is not None and bool(_bestow_providers(host, seat, card, bestow.cast_cost_option()["cast_type_line"]))


def _bestow_type(host, seat, card, line):
    from ..cross_zone_characteristics import prospective_cross_zone_spell_type_line

    return prospective_cross_zone_spell_type_line(host, card, seat, line) or line


def _bestow_providers(host, seat, card, line):
    prospective = _bestow_type(host, seat, card, line)
    result = []
    for use in current_turn_cast_grants(host, seat, card, cast_type_line=prospective):
        grant = TurnCastGrantSpec.from_dict(use["grant"])
        if not (grant.without_mana_cost or grant.grants_retrace):
            result.append(use)
    return tuple(result)


def _matches_provider(use, candidates):
    return any(use == {**candidate, "original_cost_id": use["original_cost_id"]}
               for candidate in candidates)


def revalidate_spell_grant(host, proposal, card, option):
    """Bind the chosen price to the same live source before reserving payments."""
    from ...death_cast_permission_model import DEATH_CAST_CHOICE_FIELD
    from ..action_proposals import thaw_json

    seat = proposal.seat
    use = option.get(TURN_CAST_GRANT_FIELD)
    if use is not None:
        underlying_cast_cost_option_id(option)
    if "bestow_fingerprint" in option:
        from ...compiled_bestow import compiled_fixed_mana_bestow_spec

        spec = compiled_fixed_mana_bestow_spec(host, card)
        if spec is None or spec.fingerprint != option["bestow_fingerprint"]:
            raise ValueError("Bestow price changed")
        line = spec.cast_cost_option()["cast_type_line"]
        if proposal.type_line != _bestow_type(host, seat, card, line) or proposal.type_line != option.get("cast_type_line"):
            raise ValueError("The bestowed spell type changed")
        if use is not None:
            if not _matches_provider(use, _bestow_providers(host, seat, card, line)):
                raise ValueError("The grant no longer authorizes the bestowed Aura")
        elif (card.zone == "graveyard" and DEATH_CAST_CHOICE_FIELD not in option
              and not thaw_json(proposal.details).get("during_resolution")):
            from ...compiled_flashback import compiled_ordinary_zone_cast_permission

            if not compiled_ordinary_zone_cast_permission(
                host, seat, card, include_source_grants=False, include_qualified_death=False,
            ):
                raise ValueError("Bestow requires independent graveyard permission")
        return
    if use is None:
        return
    grant = validate_turn_cast_grant_use(use)
    if grant.grants_retrace or grant.grants_three_other_exile:
        # The dedicated validators additionally bind discard/exile identities.
        return
    from ..cross_zone_characteristics import prospective_cross_zone_spell_type_line
    from ...morph import FACE_DOWN_CAST_METHODS

    face_down = thaw_json(proposal.details).get("cast_method") in FACE_DOWN_CAST_METHODS
    line = proposal.type_line if face_down else None
    line = prospective_cross_zone_spell_type_line(
        host, card, seat, line, include_self_characteristics=not face_down,
    ) or line
    if option.get("cast_type_line") and _uses_proposed_spell_type(use):
        line = proposal.type_line
    if not _matches_provider(use, current_turn_cast_grants(host, seat, card, cast_type_line=line)):
        raise ValueError("The chosen turn casting permission is no longer available")


def normal_turn_grant_permission(host, seat, card):
    return (any(not TurnCastGrantSpec.from_dict(use['grant']).without_mana_cost
                for use in current_turn_cast_grants(host, seat, card))
            or _bestow_graveyard_grant_permission(host, seat, card))


def free_turn_grant_base_options(host, seat, card, *, cast_type_line, enabled, has_mana_x, x_value, commander_tax):
    if not enabled or has_mana_x and x_value not in (None, 0):
        return []
    result = []
    for use in current_turn_cast_grants(host, seat, card, cast_type_line=cast_type_line):
        if not TurnCastGrantSpec.from_dict(use['grant']).without_mana_cost:
            continue
        result.append({'id': 'normal', 'kind': 'mana', 'requirements': host._mana_vector({'GENERIC': commander_tax}),
            **({'x_value_policy': 'zero'} if has_mana_x else {}), TURN_CAST_GRANT_FIELD: deepcopy(use)})
    return result


def _uses_proposed_spell_type(use):
    return (_per_type_use(use) or "grant_id" in use
            or TurnCastGrantSpec.from_dict(use["grant"]).grants_three_other_exile)


def _prospective_type_option_providers(host, seat, card, options):
    if card.zone not in {"graveyard", "library", "exile", "hand"}:
        return {}
    from ..cross_zone_characteristics import prospective_cross_zone_spell_type_line

    lines = dict.fromkeys((str(option["cast_type_line"]), bool(option.get("bestow_fingerprint")))
                          for option in options if option.get("cast_type_line"))
    projected = {}
    for line, bestow in lines:
        if bestow:
            projected[line, True] = _bestow_providers(host, seat, card, line)
            continue
        if card.zone != "graveyard":
            continue
        prospective = prospective_cross_zone_spell_type_line(host, card, seat, line) or line
        projected[line, False] = tuple(use for use in current_turn_cast_grants(
            host, seat, card, cast_type_line=prospective,
        ) if _uses_proposed_spell_type(use) and not TurnCastGrantSpec.from_dict(use["grant"]).without_mana_cost)
    return projected


def retrace_discard_sacrifice_schema(option, base_costs):
    """Only the exact printed sacrifice and the granted Retrace land discard compose here."""
    from ...additional_cost_vocabulary import SACRIFICE_ONE_COST
    from ..casting_additional_costs import (
        AdditionalCostError, FixedZoneChangeAdditionalCost, fixed_sacrifice_additional_cost,
    )
    from ..fixed_payment_groups import FIXED_DISCARD_SACRIFICE_FIELD, fixed_discard_sacrifice_costs

    use = option.get(TURN_CAST_GRANT_FIELD)
    if use is None or not validate_turn_cast_grant_use(use).grants_retrace or len(base_costs) != 1:
        return None
    sacrifice = base_costs[0]
    try:
        typed = fixed_sacrifice_additional_cost(sacrifice)
        if typed is not None:
            sacrifice = FixedZoneChangeAdditionalCost(SACRIFICE_ONE_COST,
                typed.choice_field, typed.predicate).to_descriptor()
    except AdditionalCostError:
        return None
    costs = [sacrifice, retrace_land_discard_cost_descriptor()]
    if not fixed_discard_sacrifice_costs(costs):
        return None
    return {FIXED_DISCARD_SACRIFICE_FIELD: 1, 'additional_costs': costs}


def _retrace_cost_choices(option, mandatory_costs):
    from .additional_zone_costs import expand_discard_sacrifice_orders

    extra = option.get('_additional_option_costs', ())
    option['_additional_option_costs'] = [*extra, retrace_land_discard_cost_descriptor()]
    if extra or option.get('_selected_additional_costs') is not None:
        return [option]
    schema = retrace_discard_sacrifice_schema(option, mandatory_costs)
    if schema is None:
        return [option]
    option['_selected_additional_costs'] = schema['additional_costs'][:-1]
    return [deepcopy(price) for price in expand_discard_sacrifice_orders([option], schema)]


def with_turn_cast_grant_choices(host, seat, card, options, *, cast_type_line, mandatory_costs,
                                 force_without_mana_cost=False):
    if force_without_mana_cost:
        return [option for option in options if TURN_CAST_GRANT_FIELD not in option]
    providers = current_turn_cast_grants(host, seat, card, cast_type_line=cast_type_line)
    by_type_line = _prospective_type_option_providers(host, seat, card, options)
    from ..zone_action_permissions import compiled_zone_cast_permission
    from ...preparation import preparation_cast_permission
    from .disturb_costs import disturb_back_cast_permission
    independent = (force_without_mana_cost or card.zone in {'hand', 'command'}
        or compiled_zone_cast_permission(host, seat, card, include_source_grants=False,include_qualified_death=False)
        or preparation_cast_permission(host,seat,card) or disturb_back_cast_permission(host,seat,card))
    if not providers and not any(by_type_line.values()):
        if not independent and _bestow_graveyard_grant_permission(host, seat, card):
            return [option for option in options if _has_own_graveyard_cast_method(option, card.zone)]
        printed = current_turn_cast_grants(host, seat, card) if cast_type_line is not None else ()
        if independent or not printed:
            return [option for option in options if TURN_CAST_GRANT_FIELD not in option]
        return []
    normal = tuple(use for use in providers if not TurnCastGrantSpec.from_dict(use['grant']).without_mana_cost)
    legacy = tuple(use for use in normal if not _uses_proposed_spell_type(use))
    result = []
    for option in options:
        selected = option.get(TURN_CAST_GRANT_FIELD)
        if selected is not None:
            if selected in providers:
                result.append(option)
            continue
        own_zone_method = _has_own_graveyard_cast_method(option, card.zone)
        if independent or own_zone_method:
            result.append(option)
        if own_zone_method:
            continue
        line = option.get("cast_type_line")
        bestow = bool(option.get("bestow_fingerprint"))
        projected = by_type_line.get((str(line), bestow))
        methods = normal
        if projected is not None:
            methods = projected if bestow else (*legacy, *projected)
        for use in methods:
            granted = {**deepcopy(option), TURN_CAST_GRANT_FIELD: deepcopy(use)}
            if TurnCastGrantSpec.from_dict(use['grant']).grants_three_other_exile:
                from ..graveyard_three_cast import decorate
                result.append(decorate(granted))
            elif TurnCastGrantSpec.from_dict(use['grant']).grants_retrace:
                result.extend(_retrace_cost_choices(granted, mandatory_costs))
            else:
                result.append(granted)
    return result


def _has_own_graveyard_cast_method(option, origin):
    """A zone-bearing method supplies its own permission, unlike a mana base."""
    if origin != 'graveyard':
        return False
    if option.get('source_zone') == 'graveyard' or option.get('disturb') is not None or option.get('flashback_fingerprint') is not None:
        return True
    from ...cast_lifecycles import FIXED_CAST_LIFECYCLE_CONTEXT_FIELD, FixedCastLifecycleSpec, FixedCastLifecycleKind
    value = option.get(FIXED_CAST_LIFECYCLE_CONTEXT_FIELD)
    if value is None:
        return False
    return FixedCastLifecycleSpec.from_dict(value).kind in {
        FixedCastLifecycleKind.AFTERMATH, FixedCastLifecycleKind.ESCAPE, FixedCastLifecycleKind.JUMP_START,
        FixedCastLifecycleKind.MAYHEM, FixedCastLifecycleKind.RETRACE,
    }


def _price_id(use):
    return 'turn-cast-grant:' + hashlib.sha256(stable_json(use).encode('utf-8')).hexdigest()[:24]


def finalize_turn_cast_grant_option(option):
    use = option.get(TURN_CAST_GRANT_FIELD)
    if use is None:
        return
    from ..optional_life_cost_model import OPTIONAL_LIFE_COST_FIELD, optional_life_cost_amount
    life = option.get(OPTIONAL_LIFE_COST_FIELD)
    if life is not None:
        optional_life_cost_amount(option)
    use['original_cost_id'] = life['base_option'] if life is not None else option['id']
    spec = validate_turn_cast_grant_use(use)
    option['id'] = _price_id(use)
    if life is not None:
        life['base_option'] = option['id']
        option['id'] += '+life-reduction:' + hashlib.sha256(stable_json(life).encode('utf-8')).hexdigest()[:24]
    usage = ' once' if (
        spec.is_resolved_creature
        or spec.source_scope in {TurnCastGrantScope.ONCE_ON_OWN_TURN, TurnCastGrantScope.ONCE_GRAVEYARD_MV3_DEATH_EXILE_LIFE}
    ) else ''
    if spec.per_permanent_type:
        usage = f" for {use['permanent_type']}"
    prefix = 'Retrace' if spec.grants_retrace else 'Use'
    option['label'] = f"{prefix} {use['source_label']}{usage}: {option.get('label') or 'Cast'}"
    option['permission_source'] = use['source_ref']


def underlying_cast_cost_option_id(option):
    from ..optional_life_cost_model import optional_life_base_option_id
    current = optional_life_base_option_id(option)
    from ..death_cast_permissions import underlying_qualified_death_option
    current = underlying_qualified_death_option(option,current)
    use = option.get(TURN_CAST_GRANT_FIELD)
    if use is None:
        return current
    validate_turn_cast_grant_use(use)
    if current != _price_id(use):
        raise ValueError('Turn casting price does not match its source identity')
    return use['original_cost_id']


def is_turn_grant_optional_cost_option(option, optional_id):
    if TURN_CAST_GRANT_FIELD not in option:
        return False
    original = underlying_cast_cost_option_id(option)
    return original == optional_id or original == 'normal+' + optional_id


def revalidate_retrace_grant_use(host, seat, card, option, *, origin):
    use = option.get(TURN_CAST_GRANT_FIELD)
    if use is None or not validate_turn_cast_grant_use(use).grants_retrace:
        return
    underlying_cast_cost_option_id(option)
    discard = retrace_land_discard_cost_descriptor()
    if origin != 'graveyard' or list(option.get('additional_costs', ())).count(discard) != 1:
        raise ValueError('Granted Retrace requires the exact graveyard origin and land discard')
    if not _matches_provider(use, current_turn_cast_grants(host, seat, card)):
        raise ValueError('The source, graveyard incarnation, or chosen Retrace price changed')


def commit_turn_cast_grant_use(host, option, *, spell=None, caster=None, permanent=None):
    use = option.get(TURN_CAST_GRANT_FIELD)
    if use is None:
        return
    underlying_cast_cost_option_id(option)
    spec = validate_turn_cast_grant_use(use)
    if use['turn'] != host.state.turn_sequence:
        raise ValueError('Turn casting permission epoch changed')
    if spec.is_resolved_creature:
        from ..resolved_graveyard_creature_cast import commit_graveyard_creature_cast_grant

        commit_graveyard_creature_cast_grant(host, use, caster=caster, spell=spell, linked=spec.is_linked_creature)
        return
    source = host.state.cards.get(use['source'])
    if not spec.grants_retrace and spec.source_scope is not TurnCastGrantScope.COMMAND_UNLIMITED and (
        source is not None and source.logical_object_id == use['logical']
    ):
        commit_cast_grant_usage(
            source, ability_id=cast_grant_usage_key(use['program'], use.get("permanent_type")), turn_sequence=use['turn'],
        )
    if spec.grants_death_exile_life:
        from ..death_exile_life_grant import (
            grant_death_exile_life_on_permanent,
            stage_death_exile_life_on_spell,
        )
        if spell is not None:
            stage_death_exile_life_on_spell(spell, source_ref=use['source_ref'], program_key=use['program'])
        elif permanent is not None:
            grant_death_exile_life_on_permanent(
                host, permanent, source_ref=use['source_ref'], program_key=use['program'],
            )
        else:
            raise ValueError('Granted death trigger requires the actual spell or entered land')
    if spec.cast_rider != 'none':
        from ...zone_object_state import mark_cast_grant_rider
        from ..cast_grant_riders import CastGrantRiderBinding
        if spell is None:
            raise ValueError('Granted casting follow-up needs the actual stack incarnation')
        mark_cast_grant_rider(spell, CastGrantRiderBinding(spec.cast_rider, spell.logical_object_id, caster, use['source_ref']))
