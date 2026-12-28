from __future__ import annotations

"""Current resolving-cast permission over canonical exile casting and zones."""

from .characteristic_read_frames import characteristic_read_method
from .discover_model import (DISCOVER_FINISH_OPERATION, DISCOVER_TREASURE_DIFFERENCE_CAPABILITY, ExileCastProgress,
    discover_spell_qualifies, discover_options_fingerprint,
    QUALIFIED_SCAN_OPERATION, QUALIFIED_SCAN_STEP_OPERATION, validate_qualified_scan_effect)
from .errors import GameRuleError,StateInvariantError
from .fixed_top_exile import (CHOSEN_IMPULSE_SCOPES, OPPONENT_CHOSEN_IMPULSE_SCOPE,
    FIXED_TOP_EXILE_OPERATION, FIXED_TOP_EXILE_OFFER_OPERATION,
    ANNOUNCED_OPPONENT_FREE_PLAY_SCOPE, DAMAGE_WINDOW_CAST_SCOPE, RESOLVING_TOP_PLAY_SCOPE,
    RESOLVING_TOP_PLAY_SCOPES, fixed_top_exile_result_rows, validate_fixed_top_exile)
from .fixed_top_exile import (
    FREE_SUBSET_TO_HAND, ANNOUNCED_SUBSET, DISTINCT_LANDS_CAPABILITY, DISTINCT_LANDS_PREFIX, announced_spell_subset, distinct_lands_prefix,
)
from .land_exile_source_return_model import LAND_EXILE_RETURN_SCOPE
from .rules.bargain_search import was_search_spell_bargained
from .targeted_exile_land_entry import TARGETED_EXILE_LAND_ENTRY_SCOPE, uses_targeted_exile_land_entry
from .rules.land_play_permissions import resolving_exile_land_play_options
from .replacement.immutable import thaw_value
from .rules.casting.face_queries import offered_cast_methods, prospective_cast_card
from .rules.casting.proposal import _static_cast_rule_state, build_cast_offer
from .rules.resolving_cast_payments import commit_resolving_exile_cast
from .rules.linked_exile_copy_cast import (
    LINKED_EXILE_COPY_AUTHORITY, require_linked_copy_cast, require_linked_copy_program,
)


def _require_prefix_activation(host, item, actor, supplier):
    from .rules.discover_capability_shapes import validate_distinct_land_activation
    from .team import TeamLedger

    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (program is None or item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.x_value is not None
            or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True
            or item.controller != actor or tuple(item.targets) != (supplier,)
            or actor not in host.active_seats or supplier not in host.active_seats
            or not TeamLedger.read(host.state).are_opponents(actor, supplier)
            or not host.semantic_program_is_current_trusted(program)):
        raise GameRuleError("The fixed opponent prefix lost its original resolving activation")
    validate_distinct_land_activation(program)


def _prefix_member(identity):
    return discover_options_fingerprint((identity.to_dict(),))


def require_subset_trigger(host, item, actor):
    from .counter_transition_model import COUNTER_TRANSITION_EVENT
    from .rules.counter_threshold_reset import require_sacrifice_subset

    program = host.semantics.get(item.semantic_key) if item and item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor or item.context.get("currently_resolving") is not True
            or item.context.get("event") != COUNTER_TRANSITION_EVENT
            or item.context.get("counter") != "plan" or not item.context.get("card_object_identity")
            or type(item.context.get("before")) is not int or type(item.context.get("after")) is not int
            or not 0 <= item.context["before"] < 6 <= item.context["after"]):
        raise GameRuleError("The resolving subset requires the original plan counter crossing")
    required = require_sacrifice_subset(program)
    if not set(required) <= set(program.capability_dependencies):
        raise GameRuleError("The resolving subset lost a required authority")


def bind_sacrificed_subset(host, item, actor):
    from .fixed_top_exile import free_subset_to_hand

    require_subset_trigger(host, item, actor)
    if FREE_SUBSET_TO_HAND in item.context:
        raise GameRuleError("The resolving trigger already paid its source sacrifice")
    instruction = free_subset_to_hand(actor)
    members = _library_arrivals(host, actor, instruction["count"])
    item.context[FREE_SUBSET_TO_HAND] = {"stack": item.ref, "remaining": members}
    return instruction


def _subset_members(host, item, actor):
    require_subset_trigger(host, item, actor)
    receipt = item.context.get(FREE_SUBSET_TO_HAND)
    if (not isinstance(receipt, dict) or set(receipt) != {"stack", "remaining"} or receipt["stack"] != item.ref
            or not isinstance(receipt["remaining"], list) or len(receipt["remaining"]) > 4
            or not all(isinstance(member, str) for member in receipt["remaining"])
            or len(set(receipt["remaining"])) != len(receipt["remaining"])):
        raise GameRuleError("A resolving spell subset lost its original captured library tops")
    return receipt["remaining"]


def _library_arrivals(host, supplier, count):
    from .discover_model import discover_zone_counter
    from .rules.library_selection import LibrarySelectionObjectIdentity

    library = host.state.players[supplier].zones["library"]
    members = []
    for key in reversed(library[-count:] if count else ()):
        card = host.state.cards[key]
        if card.owner != supplier or not card.is_card_object or card.zone != "library":
            raise GameRuleError("The supplying library contains an invalid prefix object")
        arrival = LibrarySelectionObjectIdentity(card.object_id,
            f"{card.object_id}@{discover_zone_counter(card) + 1}", card.ref)
        members.append(_prefix_member(arrival))
    return members


def bind_distinct_land_prefix(host, item, instruction):
    """Lock one resolution-time count and the expected arrivals, without publishing library refs."""
    from .dynamic_characteristics import query_characteristic_count
    from .rules.distinct_land_entry import controlled_distinct_lands_at_least

    if (validate_fixed_top_exile(instruction) != DISTINCT_LANDS_PREFIX
            or len(item.targets) != 1 or DISTINCT_LANDS_PREFIX in item.context):
        raise GameRuleError("The fixed opponent prefix requires a fresh activation")
    supplier, = item.targets
    _require_prefix_activation(host, item, item.controller, supplier)
    count = query_characteristic_count(host, item, controlled_distinct_lands_at_least(1).quantity)
    bound = distinct_lands_prefix(player=item.controller, supplier=supplier, count=count)
    members = _library_arrivals(host, supplier, count)
    item.context[DISTINCT_LANDS_PREFIX] = {
        "stack": item.ref, "instruction": dict(bound), "members": members, "cast": None,
    }
    return bound


def require_prefix_receipt(host, item, actor, supplier, *, instruction=None, identities=None):
    _require_prefix_activation(host, item, actor, supplier)
    receipt = item.context.get(DISTINCT_LANDS_PREFIX)
    if (not isinstance(receipt, dict) or set(receipt) != {"stack", "instruction", "members", "cast"}
            or receipt["stack"] != item.ref or not isinstance(receipt["members"], list)
            or validate_fixed_top_exile(receipt["instruction"], resolved=True) != DISTINCT_LANDS_PREFIX
            or receipt["instruction"]["supplier"] != supplier or receipt["instruction"]["player"] != actor
            or len(receipt["members"]) > receipt["instruction"]["count"]
            or instruction is not None and receipt["instruction"] != dict(instruction)
            or identities is not None and receipt["members"] != [_prefix_member(card) for card in identities]
            or receipt["cast"] is not None and receipt["cast"] not in receipt["members"]):
        raise GameRuleError("The fixed opponent prefix changed its supplier, count or captured cards")
    return receipt


def resolving_exile_library_refs(host, *, actor, effect):
    """Expose the bounded supplied identities solely to the server's scan snapshot."""
    from .rules.elected_nonland_exile import NONLAND_BATCH_SCOPES, SCAN_FIELD
    from .rules import opponent_nonland_permission as targeted_nonland

    from .rules.opponent_total_free_cast import SCAN_SCOPES as OPPONENT_TOTAL_SCOPES, scan_library_refs
    if effect.get('scope') in OPPONENT_TOTAL_SCOPES:
        return scan_library_refs(host,actor=actor,value=effect)
    operation = effect.get('op')
    if operation == FIXED_TOP_EXILE_OPERATION:
        scope = validate_fixed_top_exile(effect, resolved=True)
        if effect["player"] != actor:
            raise StateInvariantError("The fixed top exile controller changed")
        if scope == FREE_SUBSET_TO_HAND:
            item = host.state.stack[-1] if host.state.stack else None
            if _subset_members(host, item, actor) != _library_arrivals(host, actor, effect["count"]):
                raise GameRuleError("The paid trigger lost its captured library prefix")
        if scope == DISTINCT_LANDS_PREFIX:
            item = host.state.stack[-1] if host.state.stack else None
            require_prefix_receipt(host, item, actor, effect["supplier"], instruction=effect)
        supplied = {"cast_event_library", LAND_EXILE_RETURN_SCOPE, TARGETED_EXILE_LAND_ENTRY_SCOPE,
                    OPPONENT_CHOSEN_IMPULSE_SCOPE, ANNOUNCED_OPPONENT_FREE_PLAY_SCOPE, DISTINCT_LANDS_PREFIX}
        if scope == targeted_nonland.SCOPE:
            instruction = effect["instruction"] if SCAN_FIELD in effect else effect
            targeted_nonland.require_scan_source(host, instruction)
            owners = (instruction["supplier"],)
        else:
            owners = host.active_seats if scope in ("each_library", *NONLAND_BATCH_SCOPES) else (
                (effect["supplier"],) if scope in supplied else ())
        count = effect["count"] if scope in {
            DISTINCT_LANDS_PREFIX,
            TARGETED_EXILE_LAND_ENTRY_SCOPE, OPPONENT_CHOSEN_IMPULSE_SCOPE, ANNOUNCED_OPPONENT_FREE_PLAY_SCOPE,
        } else 1
        if count == 0:
            return {}
        if any(owner not in host.state.players for owner in owners):
            raise StateInvariantError("Fixed top exile names an unknown supplying player")
        return {owner: [host.state.cards[key].ref for key in host.state.players[owner].zones["library"][-count:]]
                for owner in owners if owner != actor and owner in host.active_seats}
    return qualified_scan_library_refs(host, actor=actor, effect=effect)


def qualified_scan_library_refs(host, *, actor, effect):
    """Expose the one current supplier top to the qualified-scan snapshot."""
    operation = effect.get('op')
    if operation not in {QUALIFIED_SCAN_OPERATION, QUALIFIED_SCAN_STEP_OPERATION}:
        return {}
    if effect.get('player') != actor:
        raise StateInvariantError('The supplied scan controller changed')
    if operation == QUALIFIED_SCAN_OPERATION:
        validate_qualified_scan_effect(effect, resolved=True)
        supplier = effect['supplier']
        exclusive_mana_value = effect.get("exclusive_mana_value")
    else:
        if (set(effect) != {'op', 'schema_version', 'player', 'progress', 'pending'}
                or type(effect['schema_version']) is not int or effect['schema_version'] != 1):
            raise StateInvariantError('The supplied scan step changed')
        progress = ExileCastProgress.from_dict(effect['progress'])
        if progress.step_operation != operation:
            raise StateInvariantError('The supplied scan progress changed its search rule')
        supplier = progress.supplier
        exclusive_mana_value = progress.exclusive_mana_value
    if exclusive_mana_value is not None:
        from .rules.next_cast_library_access import require_next_cast_library_resolution

        if supplier != actor:
            raise StateInvariantError("Next-cast access requires the caster's own library")
        item = next((item for item in reversed(host.state.stack) if item.context.get("currently_resolving")), None)
        require_next_cast_library_resolution(item, actor, exclusive_mana_value)
    if supplier not in host.state.players:
        raise StateInvariantError('The supplied scan names an unknown player')
    if supplier not in host.active_seats:
        return {}
    library = host.state.players[supplier].zones['library']
    return {supplier: [host.state.cards[library[-1]].ref] if library else []}


def require_discover_resolution(host, *, actor, stack_ref, progress=None):
    item = next((item for item in host.state.stack if item.ref == stack_ref), None)
    if item is None or not item.context.get('currently_resolving'):
        raise GameRuleError('The current Discover resolution changed')
    if item.kind in {"activated_ability", "activated_ability_copy"}:
        program = host.semantics.get(item.semantic_key)
        bound = program is not None and DISTINCT_LANDS_CAPABILITY in program.capability_dependencies
        if bound != (DISTINCT_LANDS_PREFIX in item.context):
            raise GameRuleError("The opponent prefix lost its resolution receipt")
        if bound and progress is not None and not progress.fixed_prefix_cleanup and (
                progress.fixed_top_payment != "free" or progress.copy_parent_ref is not None):
            raise GameRuleError("The opponent prefix cannot be used as another resolving cast permission")
    scan = progress.name_scan if progress is not None else None
    if scan is None:
        from .rules.zoyowas_justice import admitted_owner_discover

        scope = admitted_owner_discover(host, item)
        if scope is not None:
            if (progress is None or progress.finish_operation != DISCOVER_FINISH_OPERATION
                    or scope != (actor, progress.amount)):
                raise GameRuleError("Owner Discover requires its original player and value")
        elif item.controller != actor:
            raise GameRuleError('The current Discover resolution changed')
        if progress is not None:
            _require_discover_treasure_source(host, item, progress)
            _require_capped_nonland_source(host, item, progress)
        if progress is not None and progress.exclusive_mana_value is not None:
            from .rules.next_cast_library_access import require_next_cast_library_resolution

            require_next_cast_library_resolution(item, actor, progress.exclusive_mana_value)
        return item
    from .rules.stack_counter_name_scan import counter_name_scan_node_capabilities

    program = host.semantics.get(item.semantic_key)
    if (item.kind not in {'spell', 'spell_copy'} or program is None
            or not host.semantic_program_is_current_trusted(program)
            or not counter_name_scan_node_capabilities(program.effects, program.target_schema, program.coverage)):
        raise GameRuleError('The different-name permission has no trusted original spell')
    try:
        scan.require_resolution(actor=actor, stack_ref=stack_ref, targets=item.targets)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    return item


def _require_discover_treasure_source(host, item, progress):
    from .rules.discover_capability_shapes import validate_discover_treasure_program

    program = host.semantics.get(item.semantic_key)
    requires_result = program is not None and DISCOVER_TREASURE_DIFFERENCE_CAPABILITY in program.capability_dependencies
    if requires_result != (progress.recorded_card is not None):
        raise GameRuleError('The Discover continuation changed its recorded-result scope')
    if not requires_result:
        return
    if item.kind not in {'spell', 'spell_copy'} or not host.semantic_program_is_current_trusted(program):
        raise GameRuleError('The recorded Discover result lost its original trusted spell')
    try:
        if validate_discover_treasure_program(program) != progress.amount:
            raise ValueError('The recorded Discover result changed its printed threshold')
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc


def _require_capped_nonland_source(host, item, progress):
    from .discover_model import uses_capped_nonland_scan, uses_source_power_nonland_scan
    from .rules.discover_capability_shapes import (
        validate_capped_nonland_entry_program, validate_source_power_nonland_attack_program,
    )

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    source_power = program is not None and any(uses_source_power_nonland_scan(effect) for effect in program.effects)
    if source_power:
        if (not progress.bottom_random or progress.nonland_cast_limit is None
                or item.kind not in {"triggered_ability", "triggered_ability_copy"}
                or not host.semantic_program_is_current_trusted(program)):
            raise GameRuleError("The source-power first-nonland scan lost its trusted original attack trigger")
        try:
            validate_source_power_nonland_attack_program(program)
        except (ValueError, TypeError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        return
    if progress.bottom_random:
        raise GameRuleError("The first-nonland continuation changed its bottom-random rule")
    capped = program is not None and any(uses_capped_nonland_scan(effect) for effect in program.effects)
    if capped != (progress.nonland_cast_limit is not None):
        raise GameRuleError("The first-nonland continuation changed its printed cast limit")
    if capped:
        if item.kind not in {"triggered_ability", "triggered_ability_copy"} or not host.semantic_program_is_current_trusted(program):
            raise GameRuleError("The capped first-nonland scan lost its trusted original entry trigger")
        try:
            if progress.nonland_cast_limit != validate_capped_nonland_entry_program(program):
                raise ValueError("The first-nonland continuation changed its printed cast limit")
        except (ValueError, TypeError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc


def require_discover_exile(host,progress,*,actor,include_candidate=True):
    from .rules.graveyard_copy_cast_model import GRAVEYARD_COPY_PARENT_FIELD

    cards=[]
    owner = progress.supplier or actor
    for identity in progress.exiled if include_candidate else progress.cleanup_cards:
        card=host.state.cards.get(identity.object_id)
        if (card is None or card.ref!=identity.ref or card.logical_object_id!=identity.logical_object_id
                or card.owner!=owner or card.zone!='exile'):
            raise GameRuleError('A Discover exile incarnation changed')
        if progress.copy_parent_ref is None:
            if not card.is_card_object:
                raise GameRuleError('A Discover exile incarnation must remain a physical card')
        elif LINKED_EXILE_COPY_AUTHORITY in card.annotations:
            item = next((row for row in host.state.stack if row.ref == progress.copy_parent_ref), None)
            receipt = require_linked_copy_cast(host, item, card, actor=actor)
            require_linked_copy_program(host, item, receipt.resolution.pair)
        elif (owner != actor or not card.is_card_copy
                or card.annotations.get(GRAVEYARD_COPY_PARENT_FIELD) != progress.copy_parent_ref):
            raise GameRuleError('The resolving copy lost its parent or exact incarnation')
        cards.append(card)
    return tuple(cards)


def _discover_cast_option_pairs(host,*,item,actor,effect):
    if item is None:return ()
    progress = ExileCastProgress.from_dict(effect['progress'])
    require_discover_resolution(host, actor=actor, stack_ref=item.ref, progress=progress)
    if FREE_SUBSET_TO_HAND in item.context:
        members = _subset_members(host, item, actor)
        if (progress.fixed_top_payment != "free" or progress.candidate is None
                or progress.copy_parent_ref is not None or tuple(progress.exiled) != (progress.candidate,)
                or progress.supplier != actor or _prefix_member(progress.candidate) not in members):
            raise GameRuleError("The chosen spell was not among the remaining exiled cards")
    prefix_bound = DISTINCT_LANDS_PREFIX in item.context
    if prefix_bound:
        receipt = require_prefix_receipt(host, item, actor, progress.supplier)
        if (receipt["cast"] is not None or progress.fixed_top_payment != "free"
                or progress.copy_parent_ref is not None or progress.candidate is None
                or _prefix_member(progress.candidate) not in receipt["members"]):
            raise GameRuleError("The selected card is outside this one-shot opponent prefix")
    if progress.copy_parent_ref is not None and progress.copy_parent_ref != item.ref:
        raise GameRuleError("An exiled copy is authorized only during its original resolution")
    require_discover_exile(host,progress,actor=actor)
    if progress.candidate is None:return ()
    card=host.state.cards[progress.candidate.object_id];record=host.card_record(card)
    if progress.private_search_parent is not None:
        if (progress.private_search_parent != item.ref or item.kind not in {"spell", "spell_copy"}
                or not card.face_down or card.known_to != [actor]):
            raise GameRuleError("A private search cast requires its original face-down exile result")
        if not was_search_spell_bargained(item.context):
            return ()
    if progress.fixed_top_payment is not None:
        from .rules.hideaway_play import authorized_hideaway_exile
        from .rules.wand_of_wonder import checked_offer

        rolled = "wand_of_wonder_result" in item.context
        if rolled:
            _, rows = checked_offer(host, item, actor)
            if (progress.fixed_top_payment != "free" or not any(
                    row["owner"] == progress.supplier and row["identity"] == progress.candidate.to_dict()
                    for row in rows)):
                raise GameRuleError("The selected spell is outside the remaining d20 exile set")

        from .rules.concealed_linked_cast import CAPABILITY, authorized

        program = host.semantics.get(item.semantic_key) if item.semantic_key else None
        if program is not None and CAPABILITY in program.capability_dependencies:
            if (progress.fixed_top_payment != "free" or not authorized(host, item, actor, card)):
                raise GameRuleError("The selected card is outside this private link")
            return _fixed_top_cast_option_pairs(
                host, actor=actor, card=card, progress=progress, authorized_face_down=True, concealed=True,
            )
        hideaway = progress.fixed_top_payment == "free" and authorized_hideaway_exile(
            host, item=item, actor=actor, card=card,
        )
        return _fixed_top_cast_option_pairs(host, actor=actor, card=card, progress=progress,
                                            authorized_face_down=hideaway, limit=_subset_limit(host, item),
                                            spells_only=rolled or prefix_bound)
    options=host._one_shot_exile_cast_options(actor=actor,card=card,maximum_mana_value=None)
    result=[]
    if progress.private_search_parent is not None:
        prefix = 'bargain-search:'
    elif progress.name_scan is not None:
        prefix = 'countered-spell-different-name:'
    elif progress.supplier is not None:
        prefix = 'exile-until-instant-or-sorcery:'
    else:
        prefix = 'exile-until-nonland:' if progress.amount is None else 'discover:'
    from .semantic_choices.energy_entry import scan_price, SCAN
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if program is not None and SCAN in program.capability_dependencies:
        prefix = "energy-nonland:"
    limit = progress.amount if progress.nonland_cast_limit is None else progress.nonland_cast_limit
    if progress.bottom_random and limit < 0:
        return ()
    for option in options:
        if prefix == "energy-nonland:":
            try:
                scan_price(host, item, actor, option)
            except ValueError:
                continue
        if limit is not None and not discover_spell_qualifies(limit, mana_value=option['mana_value']):
            continue
        face_name=option.get('face')
        face=next((face for face in host._cast_faces(record,required_face=face_name)
                   if face_name is not None and face.get('name')==face_name),None)
        prohibition,_timing=_static_cast_rule_state(host,actor,prospective_cast_card(host,card,face_name),
            face=face,face_name=face_name,face_down=False)
        if prohibition is None:
            public={**option,'id':prefix+discover_options_fingerprint((option,))}
            result.append((public,option))
    return tuple(result)


def discover_cast_options(host,*,item,actor,effect):
    return tuple(public for public,_canonical in _discover_cast_option_pairs(host,item=item,actor=actor,effect=effect))


@characteristic_read_method
def fixed_top_exile_cast_options(host, *, item, actor, effect):
    if item is None:
        return ()
    from .rules.elected_nonland_exile import EACH_NONLAND_EXILE_CAST_SCOPE, ELECTION_FIELD, is_nonland_election_offer, validate_nonland_election_offer

    election = is_nonland_election_offer(effect)
    if election:
        offered = {key: value for key, value in effect.items() if key not in {"_stack_ref", "_options_fingerprint"}}
        if validate_nonland_election_offer(offered)[0] != "cast":
            return ()
    require_discover_resolution(host, actor=actor, stack_ref=item.ref)
    from .fixed_top_exile import uses_type_grant
    if uses_targeted_exile_land_entry(effect.get("instruction")) or uses_type_grant(effect.get("instruction")):
        return ()
    fields = {"op", "instruction", "results"}
    if election:
        fields.add(ELECTION_FIELD)
    if (set(effect) not in (fields, fields | {"_stack_ref", "_options_fingerprint"})
            or effect.get("_stack_ref", item.ref) != item.ref
            or effect.get("op") != FIXED_TOP_EXILE_OFFER_OPERATION):
        raise GameRuleError("Fixed top exile casting has a malformed resolving offer")
    offer = {key: effect[key] for key in fields}
    rows = fixed_top_exile_result_rows(offer)
    instruction = offer["instruction"]
    if instruction["player"] != actor:
        raise GameRuleError("Fixed top exile casting controller changed")
    scope = instruction["scope"]
    if scope == FREE_SUBSET_TO_HAND or FREE_SUBSET_TO_HAND in item.context:
        if (scope != FREE_SUBSET_TO_HAND
                or _subset_members(host, item, actor) != [_prefix_member(identity) for _, identity in rows]):
            raise GameRuleError("The free cast offer changed its linked exile group")
    if scope == DISTINCT_LANDS_PREFIX or DISTINCT_LANDS_PREFIX in item.context:
        if scope != DISTINCT_LANDS_PREFIX:
            raise GameRuleError("The opponent prefix cannot use a different casting permission")
        receipt = require_prefix_receipt(host, item, actor, instruction["supplier"], instruction=instruction,
                                         identities=tuple(identity for _, identity in rows))
        if receipt["cast"] is not None:
            raise GameRuleError("The resolving prefix has already granted its one spell")
    from .rules.random_graveyard_returns import EXILE_CAST_SCOPE, is_closed_random_exile_cast_program

    from .rules.wand_of_wonder import CAST_SCOPE, checked_offer

    if scope == CAST_SCOPE:
        slots, captured = checked_offer(host, item, actor)
        if slots != instruction["remaining"] or thaw_value(offer["results"]) != captured:
            raise GameRuleError("The d20 exile choice lost its original cards or remaining count")
    if scope == EXILE_CAST_SCOPE:
        program = host.semantics.get(item.semantic_key)
        if (item.kind not in {"spell", "spell_copy"} or program is None
                or not host.semantic_program_is_current_trusted(program)
                or not is_closed_random_exile_cast_program(program)):
            raise GameRuleError("The random exile cast requires its original resolving spell")
    if scope == DAMAGE_WINDOW_CAST_SCOPE:
        from .rules.blocked_damage_cast import resolving_window

        try:
            resolving_window(host, stack_ref=item.ref, actor=actor)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
    if scope in CHOSEN_IMPULSE_SCOPES or scope == LAND_EXILE_RETURN_SCOPE:
        return ()
    limit = None
    if scope == ANNOUNCED_SUBSET:
        limit = _subset_limit(host, item)
        if limit is None or limit != instruction["count"]:
            raise GameRuleError("Exile subset lost its announced X")
    foreign = scope == ANNOUNCED_OPPONENT_FREE_PLAY_SCOPE
    if foreign:
        require_announced_opponent_resolution(host, item, supplier=instruction["supplier"], count=instruction["count"])
    payment = "paid" if scope in {"controller_library", RESOLVING_TOP_PLAY_SCOPE} else "free"
    options = []
    for owner, identity in rows:
        card = host.state.cards.get(identity.object_id)
        if (card is None or card.zone != "exile" or card.logical_object_id != identity.logical_object_id
                or card.ref != identity.ref or card.owner != owner or not card.is_card_object or card.face_down):
            continue
        if scope == EACH_NONLAND_EXILE_CAST_SCOPE and "land" in host._type_parts(
                str(host._effective_card_data(card).get("type_line") or ""))[0]:
            continue
        if scope == "cast_event_library":
            record = host.card_record(card)
            if record is None:
                continue
            front_type = record.faces[0].get("type_line", "") if record.faces else record.type_line
            if "land" in host._type_parts(front_type)[0]:
                continue
        progress = ExileCastProgress(None, (identity,), identity.ref, owner, payment)
        options.extend(public for public, _ in _fixed_top_cast_option_pairs(
            host, actor=actor, card=card, progress=progress, limit=limit,
            spells_only=scope in {CAST_SCOPE, DISTINCT_LANDS_PREFIX}))
        if scope in RESOLVING_TOP_PLAY_SCOPES:
            options.extend(resolving_exile_land_play_options(host, actor, card, supplier=owner if foreign else None))
    return tuple(options)


def require_announced_opponent_resolution(host, item, *, supplier, count):
    from .rules.announced_hand_discard import announced_hand_discard_activation_dependencies

    program = host.semantics.get(item.semantic_key)
    if (item.kind not in {"activated_ability", "activated_ability_copy"}
            or type(item.x_value) is not int or item.x_value != count
            or tuple(item.targets) != (supplier,)
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not announced_hand_discard_activation_dependencies(program)):
        raise GameRuleError("Announced opponent exile lost its original resolution")


def _subset_limit(host, item):
    program = host.semantics.get(item.semantic_key)
    if program is None or tuple(program.effects) != (announced_spell_subset(),):
        return None
    if (item.kind not in {"spell", "spell_copy"} or type(item.x_value) is not int or item.x_value < 0
            or not host.semantic_program_is_current_trusted(program)):
        raise GameRuleError("Announced exile requires a trusted resolving spell")
    return item.x_value


def copy_producer(card):
    from .rules.named_card_copy import exile_copy_origin

    return exile_copy_origin(card).prefix


@characteristic_read_method
def _fixed_top_cast_option_pairs(host, *, actor, card, progress, authorized_face_down=False, limit=None, spells_only=False, concealed=False):
    if card.face_down and not authorized_face_down:
        return ()
    prefix = (f"{copy_producer(card)}:{card.ref}:" if progress.copy_parent_ref is not None
              else f"fixed-top:{progress.fixed_top_payment}:{card.ref}:")
    pairs = []
    for method, face in offered_cast_methods(host, card):
        if concealed:
            from .rules.concealed_linked_cast import eligible_face

            if method is not None or not eligible_face(host, card, face, actor=actor):
                continue
        if limit is not None or spells_only:
            from .public_quantity_reductions import public_mana_value

            if method is not None:
                continue
            effective = host._effective_card_data(prospective_cast_card(host, card, face))
            if (host._type_parts(effective["type_line"])[0].isdisjoint({"instant", "sorcery"})
                    or (limit is not None and not discover_spell_qualifies(limit, mana_value=public_mana_value(effective)))):
                continue
        if progress.copy_parent_ref is not None and method is not None:
            continue
        result = build_cast_offer(host, actor, card, cast_method=method, face_name=face,
                                  resolving_payment=progress.fixed_top_payment)
        if result.offer is None:
            continue
        offer = result.offer.to_dict(include_fingerprint=False)
        required = {}
        if progress.copy_parent_ref is not None:
            from .rules.resolving_cast_payments import resolving_price_requires_cast
            required = {option.option_id: resolving_price_requires_cast(option.to_dict()) for option in result.cost_options}
        for price in offer["cost_options"]:
            option = {**price, "face": offer.get("face"), "cast_method": method}
            label = price.get("label", offer["label"])
            if method == "prototype":
                label = f"{label} (prototype)"
            public = {**option, "id": prefix + discover_options_fingerprint((option,)), "card": card.ref,
                      "label": f"{card.printed_name} — {label}"}
            if progress.copy_parent_ref is not None:
                public["required_cast"] = required[price["id"]]
            pairs.append((public, option))
    return tuple(pairs)


def execute_discover_cast(host,intent):
    if intent.progress.copy_parent_ref is not None:
        from .rules.named_card_copy import execute_settlement

        return execute_settlement(host, intent)
    item = require_discover_resolution(host, actor=intent.actor, stack_ref=intent.stack_ref, progress=intent.progress)
    pairs=_discover_cast_option_pairs(host,item=item,actor=intent.actor,effect={'progress':intent.progress.to_dict()})
    options=tuple(public for public,_canonical in pairs)
    if discover_options_fingerprint(options)!=intent.options_fingerprint:
        raise GameRuleError('Discover cast options changed')
    response=dict(thaw_value(intent.response));face=response.get('face');selected=response.get('cost_option')
    matches=[(public,canonical) for public,canonical in pairs if (selected is None or selected==public['id'])
             and (face is None or face==public.get('face'))]
    if len(matches)!=1:raise GameRuleError('Select one current Discover casting option')
    _public,option=matches[0];card=host.state.cards[intent.progress.candidate.object_id]
    response.update({'card':card.ref,'from':'exile','auto_pay':True,'cost_option':option['id']})
    if option.get('face') is not None:response['face']=option['face']
    before={stack.ref for stack in host.state.stack}
    if intent.progress.fixed_top_payment is not None:
        method = option["cast_method"]
        if response.get("cast_method") not in (None, method):
            raise GameRuleError("The casting method changed from the selected option")
        if method is not None:
            response["cast_method"] = method
        producer = "fixed-top-exile"
    elif intent.progress.private_search_parent is not None:
        if response.get("cast_method") is not None:
            raise GameRuleError("The private search cast uses its offered free price and face")
        producer = "bargain-search"
    elif intent.progress.name_scan is not None:
        producer = 'countered-spell-different-name'
    elif intent.progress.supplier is not None:
        producer = 'exile-until-instant-or-sorcery'
    else:
        producer = 'exile-until-nonland' if intent.progress.amount is None else 'discover'
    from contextlib import nullcontext
    from .rules.hideaway_play import authorized_hideaway_exile

    from .rules.concealed_linked_cast import authorized

    reveal = (card.face_down and intent.progress.fixed_top_payment == "free"
              and (authorized_hideaway_exile(host, item=item, actor=intent.actor, card=card)
                   or authorized(host, item, intent.actor, card)))
    from .semantic_choices.energy_entry import scan_price
    from .energy_payment import execute_energy_payment
    price = scan_price(host, item, intent.actor, option) if producer == "exile-until-nonland" else ()
    with host.transaction() if reveal or price else nullcontext():
        for payment in price:
            execute_energy_payment(host, payment)
        if reveal:
            from .zone_object_state import reveal_exiled_card

            reveal_exiled_card(card, viewers=host.seats)
        commit_resolving_exile_cast(host,actor=intent.actor,response=response,
            payment_id=f'{intent.stack_ref}:{producer}:{intent.progress.candidate.logical_object_id}',
            replacement_selections=intent.replacement_selections,
            force_without_mana_cost=intent.progress.fixed_top_payment != "paid")
    spell = next((stack for stack in host.state.stack if stack.ref not in before
                  and stack.kind == "spell" and stack.card_object_id == card.object_id), None)
    if spell is None:
        raise StateInvariantError('The Discover choice created no spell')
    if intent.progress.fixed_top_payment == "free":
        if FREE_SUBSET_TO_HAND in item.context:
            _subset_members(host, item, intent.actor).remove(_prefix_member(intent.progress.candidate))
        if DISTINCT_LANDS_PREFIX in item.context:
            item.context[DISTINCT_LANDS_PREFIX]["cast"] = _prefix_member(intent.progress.candidate)
        if "wand_of_wonder_result" in item.context:
            item.context["wand_of_wonder_result"]["cast"].append(intent.progress.candidate.ref)
        from .rules.random_graveyard_returns import is_closed_random_exile_cast_program

        program = host.semantics.get(item.semantic_key)
        if program is not None and host.semantic_program_is_current_trusted(program) and is_closed_random_exile_cast_program(program):
            from .rules.cast_grant_riders import CastGrantRiderBinding
            from .zone_object_state import mark_cast_grant_rider

            cast_card = host.state.cards[card.object_id]
            mark_cast_grant_rider(cast_card, CastGrantRiderBinding(
                "graveyard_exile", cast_card.logical_object_id, intent.actor, item.ref, owner=cast_card.owner,
            ))
