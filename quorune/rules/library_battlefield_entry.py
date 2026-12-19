from __future__ import annotations

"""Commit selected entry before the library's remaining instruction."""

import random

from ..continuous_effect_model import ContinuousOperation, Layer
from ..continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect
from ..entry_counter_model import EffectEntryCounter
from ..library_battlefield_model import (
    LAND_COUNT_CREATURE_ENTRY_CAPABILITY, LAND_COUNT_CREATURE_ENTRY_VERSION, LIBRARY_SHUFFLE_REMAINDER,
    PRIVATE_CREATURE_ENTRY_COUNTER_VERSION, RevealedCreatureEntryFollowup,
    PUBLIC_REVEALED_LAND_GRAVEYARD_CAPABILITY, PUBLIC_REVEALED_LAND_GRAVEYARD_VERSION,
    validate_land_count_creature_entry, validate_public_revealed_land_graveyard, validate_random_revealed_creature_entry,
    validate_private_creature_entry_counter_effect,
)
from ..native_rules import native
from ..public_quantity_reductions import public_mana_value
from .effect_shape_walkers import nested_effects
from .library_partition import commit_ordered_library_partition
from .random_selection import sample_identity_rows


def random_revealed_creature_refs(host, *, actor, stack_item, effect):
    count = validate_random_revealed_creature_entry(effect, player=actor)
    if (stack_item is None or stack_item.controller != actor
            or host.state.library_selection_knowledge_version != 1):
        raise ValueError("Random creature entry requires its resolving controller and current library knowledge")
    library = host.state.players[actor].zones["library"]
    candidates = []
    for object_id in library[-count:]:
        card = host.state.cards[object_id]
        if card.zone != "library" or card.owner != actor or not card.is_card_object:
            raise ValueError("Random creature entry requires the controller's physical library prefix")
        type_line = host._effective_card_data(card).get("type_line") or ""
        if "creature" in host._type_parts(type_line)[0]:
            candidates.append({"object_id": object_id, "ref": card.ref})
    chosen = sample_identity_rows(
        candidates, 1, seed=host.state.config.seed, instruction_key=stack_item.ref,
        namespace="random-revealed-library-creature", seat=actor,
    )
    return tuple(row["ref"] for row in chosen)


def _grant_entry_hexproof(host, *, actor, source_stack_ref, moved, looked):
    original = {identity.object_id: identity.logical_object_id for identity in looked}
    entered = tuple(card for card in moved if card.zone == "battlefield"
                    and original[card.object_id] != card.logical_object_id)
    if not entered:
        return
    effect = create_resolution_continuous_effect(
        host, source=ResolutionEffectSource(source_stack_ref), targets=entered, layer=Layer.ABILITY, sublayer="6",
        operations=(ContinuousOperation("add_ability", "Hexproof"),),
        expires_on_next_turn_of=actor,
    )
    if effect is None:
        from .library_selection import LibrarySelectionError

        raise LibrarySelectionError("The revealed entry followup requires the continuous-effect journal")


def _finish_library_remainder(host, owner, *, actor, player, arrangement, cards, moved, source_stack_ref, reason,
                              bounded_entry=False, replacement_selections=()):
    if arrangement.remainder_destination == "graveyard":
        changes = tuple((cards[ref].object_id, "graveyard") for ref in reversed(arrangement.remainder_refs))
        if changes:
            owner.move_cards_simultaneously(changes, reason=reason, log=False,
                                            replacement_selections=replacement_selections)
        return
    if arrangement.remainder_destination == LIBRARY_SHUFFLE_REMAINDER:
        if arrangement.entry_followup.counters is not None:
            _grant_entry_hexproof(host, actor=actor, source_stack_ref=source_stack_ref, moved=moved, looked=arrangement.looked)
        owner.shuffle_library(player, reason=reason, actor=actor)
        return
    bottom = [cards[ref].object_id for ref in arrangement.remainder_refs]
    if bounded_entry:
        rows = sample_identity_rows(
            [{"object_id": object_id} for object_id in bottom], len(bottom), seed=host.state.config.seed,
            instruction_key=source_stack_ref, namespace="private-battlefield-selection-remainder", seat=player,
        )
        bottom = [row["object_id"] for row in rows]
    elif arrangement.remainder_order == "random":
        random.Random(f"{host.state.config.seed}|{player}|library-battlefield-selection|"
                      f"{host.state.event_sequence}|{source_stack_ref}").shuffle(bottom)
    commit_ordered_library_partition(host.state.players[player].zones["library"],
                                     top_top_first=(), bottom_bottom_first=bottom)


def _publish_bounded_entry_reveal(host, *, actor, player, arrangement, cards, stack_ref, selected_are_public, looked_are_public):
    from ..carddb_characteristics import library_reveal_printed_identity
    from .library_selection import LibrarySelectionError

    item = next((item for item in getattr(host.state, "stack", ()) if item.ref == stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if program is None:
        return False
    bounded = [effect for effect in program.effects if effect.get("schema_version") == LAND_COUNT_CREATURE_ENTRY_VERSION
               and effect.get("op") == "fixed_library_selection"]
    if not bounded:
        return False
    if (len(bounded) != 1 or LAND_COUNT_CREATURE_ENTRY_CAPABILITY not in program.capability_dependencies
            or not host.semantic_program_is_current_trusted(program)
            or item.context.get("currently_resolving") is not True or item.controller != actor or player != actor
            or not selected_are_public or looked_are_public or arrangement.remainder_order != "random"
            or arrangement.remainder_destination != "library_bottom"
            or len(arrangement.looked) > 6 or len(arrangement.selected_refs) > 1 or arrangement.entry_tapped):
        raise LibrarySelectionError("The bounded creature selection lost its resolving source or visibility")
    try:
        validate_land_count_creature_entry(bounded[0])
    except ValueError as exc:
        raise LibrarySelectionError(str(exc)) from exc
    if not arrangement.selected_refs:
        return True
    selected, = arrangement.selected_refs
    identity = next(observed for observed in arrangement.looked if observed.ref == selected).to_dict()
    key = "land_count_library_selected_reveal"
    if key in item.context:
        if item.context[key] != identity:
            raise LibrarySelectionError("The public selected card changed during entry")
        return True
    card = cards[selected]
    if not card.is_card_object:
        raise LibrarySelectionError("The selected library identity must be a physical card")
    name, _ = library_reveal_printed_identity(host.card_db.by_oracle_id(card.oracle_id))
    viewers = set(host.seats)
    card.known_to = sorted(set(card.known_to) | viewers)
    card.revealed_to = sorted(set(card.revealed_to) | viewers)
    item.context[key] = identity
    host._log(actor, "library.reveal", f"{player} revealed {name}.",
              {"player": player, "cards": [{"ref": card.ref, "name": name}]},
              changed_objects=[card.object_id], importance=3)
    return True


def _validate_public_land_remainder(host, *, actor, player, arrangement, cards, stack_ref,
                                   looked_are_public, selected_are_public):
    from .library_selection import LibrarySelectionError

    item = next((value for value in host.state.stack if value.ref == stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.controller != actor or actor != player or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or PUBLIC_REVEALED_LAND_GRAVEYARD_CAPABILITY not in program.capability_dependencies
            or not looked_are_public or selected_are_public
            or not arrangement.entry_tapped or arrangement.entry_followup is not None
            or arrangement.remainder_order != "chosen" or len(arrangement.selected_refs) > 1):
        raise LibrarySelectionError("The revealed land entry lost its owning public resolution")
    effects = tuple(effect for effect in program.effects if effect.get("op") == "fixed_library_selection"
                    and effect.get("schema_version") == PUBLIC_REVEALED_LAND_GRAVEYARD_VERSION)
    if len(effects) != 1 or len(arrangement.looked) > effects[0]["look_count"]:
        raise LibrarySelectionError("The public land selection lost its exact reveal window")
    try:
        validate_public_revealed_land_graveyard(effects[0])
    except ValueError as exc:
        raise LibrarySelectionError(str(exc)) from exc
    for ref in arrangement.selected_refs:
        card = cards[ref]
        types = host._type_parts(host._effective_card_data(card).get("type_line") or "")[0]
        if not card.is_card_object or "land" not in types:
            raise LibrarySelectionError("The selected revealed card is not a current land")


def _counter_entry_amount(host, *, actor, player, arrangement, cards, stack_ref, looked_are_public, selected_are_public):
    from .library_selection import LibrarySelectionError

    followup = arrangement.entry_followup
    if followup is None:
        return None
    if actor != player or selected_are_public:
        raise LibrarySelectionError("Creature entry requires the resolving controller and original visibility")
    if followup.mana_value_max is None:
        if not looked_are_public:
            raise LibrarySelectionError("The revealed entry followup requires its controller's public inspection")
        return followup.counters

    item = next((value for value in host.state.stack if value.ref == stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.controller != actor or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or "counter.producer.effect_entry" not in program.capability_dependencies or looked_are_public):
        raise LibrarySelectionError("Conditional creature entry requires the original private resolving selection")
    effects = tuple(effect for effect in nested_effects(program.effects)
                    if effect.get("op") == "fixed_library_selection"
                    and effect.get("schema_version") == PRIVATE_CREATURE_ENTRY_COUNTER_VERSION)
    if len(effects) != 1 or len(arrangement.looked) > effects[0]["look_count"]:
        raise LibrarySelectionError("The conditional entry lost its original library window")
    effect, = effects
    try:
        validate_private_creature_entry_counter_effect(effect)
        if RevealedCreatureEntryFollowup.from_dict(effect["entry_followup"]) != followup:
            raise ValueError("Conditional creature entry changed its original mana value and counter amount")
        if not arrangement.selected_refs:
            return None
        selected, = arrangement.selected_refs
        creature = cards[selected]
        data = host._effective_card_data(creature)
        if not creature.is_card_object or "creature" not in host._type_parts(data.get("type_line") or "")[0]:
            raise ValueError("Conditional creature entry requires a creature card in the original library window")
        return native.native_qualified_library_entry_counter_count(
            public_mana_value(data), followup.mana_value_max, followup.counters,
        )
    except (TypeError, ValueError, OverflowError) as exc:
        raise LibrarySelectionError(str(exc)) from exc


def commit_library_battlefield_selection(host,*,actor,player,arrangement,cards,reason,
        source_stack_ref,looked_are_public,selected_are_public,replacement_selections,entry_aura_target_ref=None,
        attacking_entry_target=None):
    from ..zone_transitions import ZoneTransitionOwner
    from .library_selection import LibrarySelectionError
    if arrangement.remainder_destination == "graveyard":
        _validate_public_land_remainder(
            host, actor=actor, player=player, arrangement=arrangement, cards=cards, stack_ref=source_stack_ref,
            looked_are_public=looked_are_public, selected_are_public=selected_are_public,
        )
    elif arrangement.remainder_destination not in ("library_bottom", LIBRARY_SHUFFLE_REMAINDER):
        raise LibrarySelectionError("Battlefield selection requires an owned remainder instruction")
    counters = _counter_entry_amount(
        host, actor=actor, player=player, arrangement=arrangement, cards=cards, stack_ref=source_stack_ref,
        looked_are_public=looked_are_public, selected_are_public=selected_are_public,
    )
    bounded_entry = _publish_bounded_entry_reveal(
        host, actor=actor, player=player, arrangement=arrangement, cards=cards, stack_ref=source_stack_ref,
        selected_are_public=selected_are_public, looked_are_public=looked_are_public,
    )
    from ..library_battlefield_model import RETURN_ENTRY, validate_entry_trigger

    item = next((row for row in getattr(host.state, "stack", ()) if row.ref == source_stack_ref), None)
    parent = host.semantics.get(item.semantic_key) if item is not None else None
    trigger = None
    if parent is not None and any("entry_trigger" in effect for effect in parent.effects):
        if (len(parent.effects) != 1 or RETURN_ENTRY not in parent.capability_dependencies
                or not host.semantic_program_is_current_trusted(parent) or item.controller != actor
                or item.context.get("currently_resolving") is not True or actor != player
                or not looked_are_public or selected_are_public or len(arrangement.looked) > 4
                or arrangement.entry_tapped or len(arrangement.selected_refs) > 1
                or arrangement.remainder_destination != "library_bottom" or arrangement.remainder_order != "chosen"):
            raise LibrarySelectionError("Invalid revealed trigger entry")
        grant = validate_entry_trigger(parent.effects[0])
        child = host.semantics.get(grant.semantic_key)
        if (child is None or not host.semantic_program_is_current_trusted(child)
                or not child.provenance.get("granted_only") or child.event != grant.event
                or grant.semantic_key != f"{parent.oracle_id}:{grant.ability_id}"):
            raise LibrarySelectionError("The original granted trigger is unavailable")
        trigger = parent.effects[0]["entry_trigger"]
    hand = arrangement.split_hand_ref
    if hand is not None:
        from .revealed_land_hand import valid

        item = next((row for row in host.state.stack if row.ref == source_stack_ref), None)
        program = host.semantics.get(item.semantic_key) if item is not None else None
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or actor != player or item.controller != actor or item.context.get("currently_resolving") is not True
                or not looked_are_public or selected_are_public or entry_aura_target_ref is not None
                or len(program.effects) != 1 or not valid(program.effects[0])):
            raise LibrarySelectionError("The split selection lost its trusted resolving source")
    changes = tuple((cards[ref].object_id, "hand" if ref == hand else "battlefield")
                    for ref in arrangement.selected_refs)
    entrants = {object_id: player for object_id, zone in changes if zone == "battlefield"}
    owner = ZoneTransitionOwner(host)
    entry_counters = ({object_id: (EffectEntryCounter("+1/+1", counters, player, source_stack_ref, "122.6a"),)
                       for object_id, _ in changes} if counters else None)
    attacking_entries = None
    if attacking_entry_target is not None and changes:
        from .winota_attack_trigger import resolve_winota_entry_recipient

        attacking_entries = {
            changes[0][0]: resolve_winota_entry_recipient(host, actor, attacking_entry_target)
        }
    moved=owner.move_cards_simultaneously(changes,reason=reason,log=False,
        tapped=arrangement.entry_tapped if hand is None else None,
        tapped_by_object={object_id: True for object_id in entrants} if hand is not None else None,
        destination_controllers=entrants,
        putting_players={object_id:actor for object_id in entrants},
        effect_entry_counters=entry_counters,
        replacement_selections=replacement_selections,
        aura_target_refs={changes[0][0]: entry_aura_target_ref} if entry_aura_target_ref is not None else None,
        attacking_entries=attacking_entries,
    ) if changes else ()
    if attacking_entry_target is not None and moved:
        from .winota_attack_trigger import grant_winota_indestructible_eot

        grant_winota_indestructible_eot(host, source_stack_ref, moved, arrangement.looked)
    if trigger is not None:
        from ..continuous_effects import ContinuousEffectDuration
        original = {row.object_id: row.logical_object_id for row in arrangement.looked}
        entered = tuple(card for card in moved if card.zone == "battlefield"
                        and card.object_id in entrants and original[card.object_id] != card.logical_object_id)
        if entered and create_resolution_continuous_effect(
                host, source=ResolutionEffectSource(source_stack_ref), targets=entered,
                layer=Layer.ABILITY, sublayer="6", duration=ContinuousEffectDuration.ZONE_OBJECT,
                operations=(ContinuousOperation("add_ability_fragment", trigger),)) is None:
            raise LibrarySelectionError("The entry grant requires a continuous-effect journal")
    _finish_library_remainder(host, owner, actor=actor, player=player, arrangement=arrangement,
                              cards=cards, moved=moved, source_stack_ref=source_stack_ref, reason=reason,
                              bounded_entry=bounded_entry, replacement_selections=replacement_selections)
    public_refs=([identity.ref for identity in arrangement.looked] if looked_are_public else
        list(arrangement.selected_refs) if selected_are_public else
        [card.ref for card in moved if card.zone in {'battlefield','graveyard','exile'}])
    host._log(actor,'library.selection',f'{player} completed a library battlefield selection.',
        {'player':player,'looked_count':len(arrangement.looked),
         'selected_count':len(arrangement.selected_refs),'remainder_count':len(arrangement.remainder_refs),
         **({"hand_ref": hand} if hand is not None else {}),
         'selected_destination':'battlefield','entry_tapped':arrangement.entry_tapped,
         'remainder_destination':arrangement.remainder_destination,'objects':public_refs,'reason':reason},
        importance=1,changed_objects=[identity.object_id for identity in arrangement.looked],changed_players=[player])
    return tuple(identity.ref for identity in arrangement.looked)
