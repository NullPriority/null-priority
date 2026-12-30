from __future__ import annotations

from typing import Any, Mapping

from ..counter_placement import (
    CounterPlacementError,
    CounterPlacementRequest,
    place_counters,
)
from ..creature_power_damage import (
    CreaturePowerDamageError,
    resolve_creature_power_damage,
)
from ..damage import (
    DamageError,
    damage_proposal,
    recipient_snapshot,
    resolve_damage_batch,
    source_snapshot,
)
from ..damage_source import DamageSourceSnapshot
from ..damage_prevention_permission import TEMPORARY_DAMAGE_PROHIBITION_FIELD
from ..damage_death_exile_model import damage_death_exile_scope
from ..fixed_damage_set_model import DEALT_LIFE_GAIN_FIELD, TARGETED_DEALT_LIFE_GAIN_VERSION
from ..rules.committed_quantity_followups import damage_dealt_life_followup
from ..rules.damage_death_exile import commit_damage_death_exile
from ..destruction import destroy_permanent_refs
from ..errors import GameRuleError
from ..effect_contracts import effect_family_contract
from ..semantic_runtime.intents import PlaceCountersIntent
from ..trigger_processing import schedule_delayed_trigger
from ..zone_trigger_events import ZoneTransitionKind
from .triggered_effects import RESOLUTION_HANDLERS, _strip_runtime_keys


OPERATIONS = effect_family_contract("damage-life-and-turns.v1").operations
_REASON_FIELD = "reason"


def _apply_creature_power_damage(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    if operation != "creature_power_damage":
        raise GameRuleError("Creature-power damage operation is unsupported")
    from ..excess_damage import BITE_EXCESS_ELF_FIELD, bite_excess_elf_followup, bite_excess_elf_target_identity
    from ..rules.fight_excess_mana import FIGHT_EXCESS_MANA_FIELD

    excess_fight = FIGHT_EXCESS_MANA_FIELD in effect
    excess_elf = BITE_EXCESS_ELF_FIELD in effect
    target_identity = None
    if excess_elf:
        try:
            target_identity = bite_excess_elf_target_identity(host, effect, actor)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        effect = {key: value for key, value in effect.items() if key != BITE_EXCESS_ELF_FIELD}
    if excess_fight:
        if type(effect[FIGHT_EXCESS_MANA_FIELD]) is not int or effect[FIGHT_EXCESS_MANA_FIELD] != 1 or effect.get("kind") != "fight":
            raise GameRuleError("Excess mana requires one fixed fight result")
        effect = {key: value for key, value in effect.items() if key != FIGHT_EXCESS_MANA_FIELD}
        target = next((card for card in host.state.cards.values() if card.ref == effect["target"]), None)
        target_identity = target.logical_object_id if target is not None else None
    try:
        result = resolve_creature_power_damage(
            host,
            effect,
            actor=actor,
            reason=reason,
            collect_excess=excess_fight or excess_elf,
        )
    except CreaturePowerDamageError as exc:
        raise GameRuleError(str(exc)) from exc
    dealt, excess = result if (excess_fight or excess_elf) and result else (result, ())
    host._log(
        actor,
        "effect.creature_power_damage",
        f"Resolved {effect.get('kind')} creature-power damage.",
        {
            "kind": effect.get("kind"),
            "source": effect.get("source"),
            "target": effect.get("target"),
            "dealt_amounts": list(dealt),
        },
        importance=2,
    )
    if excess_elf:
        return bite_excess_elf_followup(excess, target_identity)
    if excess_fight:
        from ..replacement.immutable import FrozenMap
        from ..rules.committed_quantity_followups import CommittedQuantityFollowup

        from ..excess_damage import excess_for_incarnation

        amount = excess_for_incarnation(excess, target_identity)
        return CommittedQuantityFollowup((FrozenMap({
            "op": "mana", "player": actor, "color": "R", "amount": amount,
        }),) if amount else ())
    return dealt


def _source_snapshot_override(host, effect):
    raw = effect.get('source_snapshot')
    if raw is not None and not isinstance(raw, Mapping):
        raise GameRuleError('Damage source LKI is malformed')
    snapshot = DamageSourceSnapshot.from_dict(dict(raw)) if isinstance(raw, Mapping) else None
    if snapshot is not None and effect.get('source') != snapshot.ref:
        raise GameRuleError('Damage source LKI does not match the represented source')
    if snapshot is not None:
        from ..rules.stack_damage_sources import refresh_stack_damage_source
        snapshot = refresh_stack_damage_source(host, snapshot, sealed=bool(effect.get('_replacement_event_ids')))
    return snapshot


def _damage_result_options(host, effect, actor, prohibit_gain, grant_dinosaur_power):
    from ..rules.excess_damage_treasure import EXCESS_TREASURE_FIELD, excess_treasure_recipe
    from ..excess_damage import (
        EXCESS_TRAMPLE_FIELD, PERMANENT_EXCESS_TREASURE_FIELD,
        require_permanent_excess_treasure_authority,
    )

    permanent_excess_treasures = PERMANENT_EXCESS_TREASURE_FIELD in effect
    if permanent_excess_treasures:
        try:
            require_permanent_excess_treasure_authority(host, effect, actor)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
    recipe = (excess_treasure_recipe(effect[EXCESS_TREASURE_FIELD], actor=actor)
              if EXCESS_TREASURE_FIELD in effect else None)
    gain_life = DEALT_LIFE_GAIN_FIELD in effect
    from ..rules.door_excess_life import FIELD as DOOR_LIFE_FIELD

    excess_life = DOOR_LIFE_FIELD in effect
    if excess_life and (type(effect[DOOR_LIFE_FIELD]) is not int or effect[DOOR_LIFE_FIELD] != 1
                        or gain_life or prohibit_gain or grant_dinosaur_power or permanent_excess_treasures
                        or recipe is not None or EXCESS_TRAMPLE_FIELD in effect
                        or TEMPORARY_DAMAGE_PROHIBITION_FIELD in effect):
        raise GameRuleError("Excess life requires its separate committed damage instruction")
    if excess_life:
        from ..rules.door_excess_life import require_authority
        try:
            require_authority(host, effect, actor)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
    if gain_life and recipe is not None:
        raise GameRuleError("Damage cannot use two separate committed-result recipes")
    grant_trample = EXCESS_TRAMPLE_FIELD in effect
    if grant_trample and (type(effect[EXCESS_TRAMPLE_FIELD]) is not int or effect[EXCESS_TRAMPLE_FIELD] != 1
                          or gain_life or TEMPORARY_DAMAGE_PROHIBITION_FIELD in effect):
        raise GameRuleError("Committed excess damage requires its exact power and trample result")
    if gain_life and (
        type(effect[DEALT_LIFE_GAIN_FIELD]) is not int
        or effect[DEALT_LIFE_GAIN_FIELD] != TARGETED_DEALT_LIFE_GAIN_VERSION
        or TEMPORARY_DAMAGE_PROHIBITION_FIELD in effect
    ):
        raise GameRuleError("Unsupported targeted damage and life gain instruction")
    return permanent_excess_treasures, recipe, gain_life, excess_life, grant_trample


def _apply_damage(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..life_gain_permission import has_dealt_damage_life_gain_prohibition
    from ..semantic_runtime.life_prohibitions import dealt_damage_life_prohibition_source
    from ..turn_match_outcome_model import TURN_OUTCOME_FIELD
    from ..excess_damage import excess_trample_followup
    from ..rules.referenced_damage_shapes import ENTRY_DINOSAUR_DAMAGE_FIELD

    grant_dinosaur_power = ENTRY_DINOSAUR_DAMAGE_FIELD in effect
    if grant_dinosaur_power and (
        type(effect[ENTRY_DINOSAUR_DAMAGE_FIELD]) is not int or effect[ENTRY_DINOSAUR_DAMAGE_FIELD] != 1
    ):
        raise GameRuleError("The committed Dinosaur damage result has a malformed version")
    try:
        prohibit_gain = has_dealt_damage_life_gain_prohibition(effect)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if prohibit_gain and any(field in effect for field in (
        TURN_OUTCOME_FIELD, DEALT_LIFE_GAIN_FIELD, TEMPORARY_DAMAGE_PROHIBITION_FIELD,
    )):
        raise GameRuleError("Dealt-damage life prohibition requires its separate damage result")

    if TURN_OUTCOME_FIELD in effect:
        from ..semantic_runtime.player_outcomes import apply_turn_match_outcome_protection

        return apply_turn_match_outcome_protection(host, actor, effect)
    from ..rules.excess_damage_treasure import (
        require_excess_creature,
    )
    from ..rules.committed_quantity_followups import CommittedQuantityFollowup

    permanent_excess_treasures, recipe, gain_life, excess_life, grant_trample = _damage_result_options(
        host, effect, actor, prohibit_gain, grant_dinosaur_power,
    )
    if TEMPORARY_DAMAGE_PROHIBITION_FIELD in effect:
        from ..semantic_runtime.damage_permissions import apply_temporary_damage_prevention_prohibition

        return apply_temporary_damage_prevention_prohibition(host, actor, effect)
    from ..rules.announced_x_damage_protection import protects_resolving_damage

    protected_amount = protects_resolving_damage(host, effect, actor)
    target = str(effect["target"])
    from ..rules.spell_cast_events import OFF_TURN_CAST_DAMAGE_FIELD
    from ..rules.target_announcements import TARGET_ANNOUNCING_PLAYER_DAMAGE_FIELD

    if ((TARGET_ANNOUNCING_PLAYER_DAMAGE_FIELD in effect or OFF_TURN_CAST_DAMAGE_FIELD in effect)
            and target in host.state.players and target not in host.active_seats):
        return 0
    if "exact_damage_recipient_v1" in effect:
        if effect.get("exact_damage_recipient_v1") != 1:
            raise GameRuleError("Exact-damage recipient followup has a malformed version")
        kind = effect.get("target_kind")
        if kind == "player":
            if target not in host.active_seats:
                return 0
        elif kind == "permanent":
            expected_id = effect.get("target_logical_object_id")
            if type(expected_id) is not str or not expected_id:
                raise GameRuleError("Exact-damage permanent recipient lost its sealed object identity")
            recipient = next(
                (card for card in host.state.cards.values()
                 if card.ref == target and card.zone == "battlefield" and not card.phased_out),
                None,
            )
            if recipient is None or recipient.logical_object_id != expected_id:
                return 0
        else:
            raise GameRuleError("Exact-damage recipient requires a player or permanent target kind")
    amount = int(effect.get("amount", 0))
    if amount < 0:
        raise GameRuleError("Damage cannot be negative")
    try:
        scope = damage_death_exile_scope(effect)
        if prohibit_gain and scope is not None:
            raise ValueError("Dealt-damage life prohibition has a separate result")
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if amount == 0:
        if scope is not None and scope.original_target_types:
            commit_damage_death_exile(host, scope=scope, source_ref=effect['source'], events=(),
                                     original_target=recipient_snapshot(host, target, actor=actor))
        if recipe is not None:
            return CommittedQuantityFollowup(())
        if grant_trample:
            return excess_trample_followup(actor, 0)
        return damage_dealt_life_followup(0) if gain_life or excess_life else 0
    prohibition_source = dealt_damage_life_prohibition_source(host, actor) if prohibit_gain else None
    try:
        pinned_source = _source_snapshot_override(host, effect)
        effect_source = (
            str(effect["source"])
            if effect.get("source") is not None
            else None
        )
        replacement_event_ids = list(
            effect.get("_replacement_event_ids") or ()
        )
        if replacement_event_ids and len(replacement_event_ids) != 1:
            raise GameRuleError(
                "Damage replacement event identity count is stale"
            )
        proposal = damage_proposal(
            host,
            proposal_id=(
                str(replacement_event_ids[0])
                if replacement_event_ids
                else str(
                    effect.get("damage_event_id")
                    or (
                        f"damage.effect:{host.state.revision}:"
                        f"{host.state.event_sequence + 1}:0"
                    )
                )
            ),
            actor=actor,
            source_ref=effect_source,
            target=target,
            amount=amount,
            combat=False,
            reason=reason,
            unpreventable=protected_amount or bool(effect.get("unpreventable", False)),
            source_override=pinned_source,
        )
        if recipe is not None:
            require_excess_creature(host, proposal)
        result = resolve_damage_batch(
            host,
            (proposal,),
            replacement_selections=tuple(
                effect.get("_replacement_selections") or ()
            ),
            collect_excess=grant_trample or permanent_excess_treasures or excess_life or recipe is not None,
        )
    except DamageError as exc:
        raise GameRuleError(str(exc)) from exc
    return _commit_damage_followups(
        host=host, scope=scope, proposal=proposal, result=result, actor=actor, reason=reason,
        grant_dinosaur_power=grant_dinosaur_power, recipe=recipe,
        prohibition_source=prohibition_source, permanent_excess_treasures=permanent_excess_treasures,
        grant_trample=grant_trample, gain_life=gain_life, excess_life=excess_life,
    )


def _commit_damage_followups(*, host, scope, proposal, result, actor, reason, grant_dinosaur_power, recipe,
        prohibition_source, permanent_excess_treasures, grant_trample, gain_life, excess_life=False):
    from ..rules.referenced_damage_shapes import entry_dinosaur_damage_followup
    from ..excess_damage import excess_trample_followup, permanent_excess_treasure_followup
    from ..rules.excess_damage_treasure import excess_treasure_after_damage
    from ..semantic_runtime.life_prohibitions import commit_dealt_damage_life_gain_prohibition

    if scope is not None:
        commit_damage_death_exile(host, scope=scope, source_ref=proposal.source.ref,
                                 events=result.events, original_target=proposal.recipient)
    for event in result.events:
        _log_damage_effect_event(host, actor, reason, event, result)
    if grant_dinosaur_power:
        return entry_dinosaur_damage_followup(result.events)
    if recipe is not None:
        return excess_treasure_after_damage(recipe, proposal, result)
    if prohibition_source is not None:
        commit_dealt_damage_life_gain_prohibition(host, actor, source=prohibition_source, events=result.events)
    if excess_life:
        from ..rules.door_excess_life import committed_life
        return committed_life(result)
    if permanent_excess_treasures:
        return permanent_excess_treasure_followup(result.excess)
    if grant_trample:
        return excess_trample_followup(actor, sum(row.amount for row in result.excess))
    return damage_dealt_life_followup(result.dealt_amount) if gain_life else result.dealt_amount


def _log_damage_effect_event(host, actor, reason, event, result):
    host._log(
        actor,
        (
            "effect.damage"
            if event.was_dealt
            else "effect.damage.prevented"
        ),
        (
            f"{event.target} took {event.dealt_amount} damage."
            if event.was_dealt
            else f"Damage to {event.target} was prevented."
        ),
        {
            "source": event.source,
            "target": event.target,
            "assigned_amount": event.assigned_amount,
            "amount": event.dealt_amount,
            "prevented_amount": event.prevented_amount,
            "reason": reason,
            "applied_effects": list(event.applied_effects),
            "damage_event": event.semantic_context(),
        },
        importance=2,
        changed_objects=result.changed_objects,
        changed_players=result.changed_players,
    )



def _apply_damage_each_opponent(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..rules.paid_discard_damage import PAID_NONLAND_DAMAGE_FIELD

    if PAID_NONLAND_DAMAGE_FIELD in effect:
        raise GameRuleError("Paid discard damage must be authorized by its resolving spell")
    op = operation
    amount = int(effect.get("amount", 0))
    if amount < 0:
        raise GameRuleError("Damage cannot be negative")
    if amount == 0:
        return 0
    from ..rules.event_damage_sources import BOUND_COMMANDER_DAMAGE_EXCLUSION, COMMANDER_DAMAGE_EXCLUSION

    excluded_player = effect.get(BOUND_COMMANDER_DAMAGE_EXCLUSION)
    if COMMANDER_DAMAGE_EXCLUSION in effect or BOUND_COMMANDER_DAMAGE_EXCLUSION in effect:
        if (effect.get(COMMANDER_DAMAGE_EXCLUSION) is not True
                or type(excluded_player) is not str or excluded_player not in host.state.players):
            raise GameRuleError("Damage requires its original damaged player")
    from ..team import TeamLedger

    teams = TeamLedger.read(host.state)
    opponents = [seat for seat in host.active_seats if seat != excluded_player and teams.are_opponents(actor, seat)]
    if excluded_player is not None and not opponents:
        return 0
    try:
        pinned_source = _source_snapshot_override(host, effect)
        replacement_event_ids = list(
            effect.get("_replacement_event_ids") or ()
        )
        if replacement_event_ids and len(replacement_event_ids) != len(
            opponents
        ):
            raise GameRuleError(
                "Damage replacement event identity count is stale"
            )
        proposals = tuple(
            damage_proposal(
                host,
                proposal_id=(
                    str(replacement_event_ids[index])
                    if replacement_event_ids
                    else (
                        f"damage.effect:{host.state.revision}:"
                        f"{host.state.event_sequence + 1}:{index}"
                    )
                ),
                actor=actor,
                source_ref=(
                    str(effect["source"])
                    if effect.get("source") is not None
                    else None
                ),
                target=opponent,
                amount=amount,
                combat=False,
                reason=reason,
                source_override=pinned_source,
                unpreventable=bool(
                    effect.get("unpreventable", False)
                ),
            )
            for index, opponent in enumerate(opponents)
        )
        result = resolve_damage_batch(
            host,
            proposals,
            replacement_selections=tuple(
                effect.get("_replacement_selections") or ()
            ),
        )
    except DamageError as exc:
        raise GameRuleError(str(exc)) from exc
    host._log(
        actor,
        "effect.damage",
        (f"{actor}'s other opponents were dealt damage." if excluded_player is not None
         else f"Each opponent of {actor} was dealt damage."),
        {
            "opponents": opponents,
            "assigned_amount": amount,
            "dealt_amount": result.dealt_amount,
            "reason": reason,
            "damage_events": [
                event.semantic_context() for event in result.events
            ],
        },
        importance=2,
        changed_players=result.changed_players,
    )
    return result.dealt_amount


def _apply_energy(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    seat = str(effect.get("player") or actor)
    delta = effect.get("delta", 0)
    if type(delta) is not int or delta <= 0:
        raise GameRuleError(
            "Legacy energy effects require a positive exact counter amount"
        )
    if seat not in host.active_seats:
        raise GameRuleError("Energy counter recipient is not active")
    raw_selections = effect.get("_replacement_selections", ())
    if raw_selections is None:
        raw_selections = ()
    if not isinstance(raw_selections, (list, tuple)):
        raise GameRuleError(
            "Energy counter replacement selections must be an array"
        )
    try:
        results = place_counters(
            host,
            (
                CounterPlacementRequest(
                    subject_kind="player",
                    subject_id=seat,
                    counter_name="energy",
                    amount=delta,
                    placing_player=actor,
                    source_ref=(
                        str(effect["source"])
                        if effect.get("source") is not None
                        else None
                    ),
                ),
            ),
            selections=tuple(raw_selections),
            reason=reason,
        )
    except CounterPlacementError as exc:
        raise GameRuleError(str(exc)) from exc
    return results[0].after



def _apply_create_treasure(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..fixed_token_production import treasure_token_identity
    from ..rules.vehicle_crew_attack_tokens import (
        VEHICLE_ATTACK_CREW_TREASURE_FIELD,
        count_creatures_that_crewed_source_this_turn,
    )
    from ..token_copy_value_model import predefined_token_name_mode

    count = 1
    if VEHICLE_ATTACK_CREW_TREASURE_FIELD in effect:
        src_id = effect.get("source_logical_object_id")
        if not src_id:
            src_card = host.state.cards.get(effect.get("source_object_id"))
            src_id = getattr(src_card, "logical_object_id", "")
        count = count_creatures_that_crewed_source_this_turn(
            host.state, source_logical_object_id=str(src_id or ""),
        )
    name, characteristics = treasure_token_identity(legacy_name=predefined_token_name_mode(host) is None)
    controller = str(effect.get("controller") or actor)
    result = None
    for _ in range(count):
        result = host.create_token(
            controller,
            name=name,
            characteristics=characteristics,
            reason=reason,
        )
    return result



def _apply_create_modified_token_copy(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    controller = str(effect.get("controller") or actor)
    created = host.create_token(
        controller,
        name=str(effect.get("name") or ""),
        copy_of=str(effect["card"]),
        characteristics=dict(effect.get("characteristics") or {}),
        temporary_keywords=tuple(effect.get("temporary_keywords") or ()),
        reason=reason,
    )
    if not effect.get("sacrifice_on_controller_end_step"):
        return created
    for ref in created:
        token = host._resolve_object(
            actor, ref, zones={"battlefield"}, controlled_only=True
        )
        schedule_delayed_trigger(
            host,
            controller=controller,
            label=f"Sacrifice {token.ref}",
            event_kind="step.begin",
            condition={
                "phase": "ending",
                "step": "end_step",
                "player": "$controller",
            },
            stack_template={
                "label": f"Sacrifice {token.ref}",
                "semantic_key": "builtin:sacrifice-source",
            },
            source_object_id=token.object_id,
            once=True,
        )
    return created



def _apply_create_token_if_distinct_controlled_names(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    required_type = str(effect.get("required_type") or "land").casefold()
    names = {
        host.display_name(object_id)
        for object_id in host.state.players[actor].zones["battlefield"]
        if host.state.cards[object_id].controller == actor
        and host.card_record(object_id)
        and required_type
        in host._type_parts(
            str(host._effective_card_data(object_id).get("type_line") or "")
        )[0]
    }
    if len(names) < int(effect.get("minimum_distinct_names", 1)):
        return []
    token = dict(effect.get("token") or {})
    return host.create_token(
        str(effect.get("controller") or actor),
        name=str(token.get("name") or ""),
        quantity=int(token.get("quantity", 1)),
        characteristics=dict(token.get("characteristics") or {}),
        reason=reason,
    )



def _apply_create_token_copy_if_controlled_count(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    controller = str(effect.get("controller") or actor)
    required_type = str(effect.get("required_type") or "land").casefold()
    count = sum(
        1
        for object_id in host.state.players[
            controller
        ].zones["battlefield"]
        if host.state.cards[object_id].controller == controller
        and required_type
        in host._type_parts(
            str(
                host._effective_card_data(object_id).get(
                    "type_line"
                )
                or ""
            )
        )[0]
    )
    if count >= int(effect.get("threshold", 1)):
        return host.create_token(
            controller,
            name=str(effect.get("copy_name") or ""),
            copy_of=str(effect["copy_of"]),
            reason=reason,
        )
    fallback = dict(effect.get("fallback_token") or {})
    return host.create_token(
        controller,
        name=str(fallback.get("name") or ""),
        quantity=int(fallback.get("quantity", 1)),
        characteristics=dict(fallback.get("characteristics") or {}),
        reason=reason,
    )



def _apply_counter_or_destroy_blue(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    target = str(effect["target"])
    stack_item = next(
        (
            candidate
            for candidate in host.state.stack
            if candidate.ref == target
        ),
        None,
    )
    if stack_item is not None:
        if not stack_item.card_object_id:
            return None
        record = host.card_record(stack_item.card_object_id)
        if not record or "U" not in record.colors:
            return None
        return host._counter_stack_item(
            target,
            reason="Red/Pyroblast semantic",
            countered_by=actor,
        ).ref
    try:
        card = host._resolve_object(
            actor, target, zones={"battlefield"}
        )
    except GameRuleError:
        return None
    record = host.card_record(card)
    if not record or "U" not in record.colors:
        return None
    result = destroy_permanent_refs(
        host,
        (card.ref,),
        actor=actor,
        reason="Red/Pyroblast semantic",
    )
    return card.ref if result.destroyed_object_ids else None



def _apply_sacrifice_if_present(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    if 'object_identity' in effect or 'current_controller_sacrifices' in effect:
        from ..ring_model import RingObjectIdentity
        from ..ring_delays import resolve_ring_blocker_sacrifice
        try:
            identity = RingObjectIdentity.from_dict(effect.get('object_identity'))
        except (ValueError, TypeError) as exc:
            raise GameRuleError(str(exc)) from exc
        if effect.get('card') != identity.object_ref or effect.get('current_controller_sacrifices') is not True:
            raise GameRuleError('Identity-bound sacrifice requires its exact reference and controller mode')
        from ..semantic_runtime.triggered_token_movement import denies_triggered_token_move, protected_move_cause_from_effect

        blocker = host.state.cards.get(identity.object_id)
        if blocker is not None and blocker.logical_object_id == identity.logical_object_id:
            cause = protected_move_cause_from_effect(host, effect, blocker.controller)
            if denies_triggered_token_move(host, blocker, "graveyard", ZoneTransitionKind.SACRIFICE, cause):
                return None
        selections = effect.get("_replacement_selections", ()) if effect.get("sacrifice_replacement_resume") is True else ()
        return resolve_ring_blocker_sacrifice(
            host, blocker=identity, reason=reason, replacement_selections=selections,
        )
    value = effect.get("card")
    if not value:
        return None
    try:
        card = host._resolve_object(
            actor, str(value), zones={"battlefield"}
        )
    except GameRuleError:
        return None
    from ..semantic_runtime.triggered_token_movement import denies_triggered_token_move, protected_move_cause_from_effect

    cause = protected_move_cause_from_effect(host, effect, actor)
    if denies_triggered_token_move(host, card, "graveyard", ZoneTransitionKind.SACRIFICE, cause):
        return None
    move = host.move_card
    if cause is not None:
        from ..zone_transitions import ZoneTransitionOwner

        move = ZoneTransitionOwner(host).move_card
    move(
        card.object_id,
        "graveyard",
        reason=reason,
        semantic_events=True,
        transition_kind=ZoneTransitionKind.SACRIFICE,
        **({"triggered_movement_cause": cause} if cause is not None else {}),
    )
    return card.ref



def _apply_counter_stack(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    return host._counter_stack_item(
        str(effect["stack"]),
        destination=str(effect.get("destination") or "graveyard"),
        reason=reason,
        countered_by=actor,
    ).ref



def _apply_turn_reversal(host, effect, *, actor, operation, reason):
    from ..compiler.extra_turn_templates import TURN_REVERSAL_OPERATION
    from ..semantic_runtime.turn_direction import commit_turn_reversal
    from ..turn_direction import ReverseTurnOrderIntent

    fields = {"op", "version", "stack_ref", "source_id", "source_logical_id"}
    if (operation != TURN_REVERSAL_OPERATION or set(effect) != fields or effect["op"] != operation
            or type(effect["version"]) is not int or effect["version"] != 1
            or type(actor) is not str or not actor
            or type(effect["stack_ref"]) is not str or not effect["stack_ref"]
            or (effect["source_id"] is None) != (effect["source_logical_id"] is None)
            or any(value is not None and (type(value) is not str or not value)
                   for value in (effect["source_id"], effect["source_logical_id"]))):
        raise GameRuleError("Invalid bound turn reversal")
    intent = ReverseTurnOrderIntent(
        actor, effect["stack_ref"], effect["source_id"], effect["source_logical_id"],
    )
    return commit_turn_reversal(host, intent)


def _apply_extra_turn(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..rules.extra_turn_shapes import (
        EXTRA_TURN_END_STEP_LOSS_FIELD, extra_turn_end_step_loss_condition,
        extra_turn_end_step_loss_template, validate_extra_turn_end_step_loss_effect,
        uses_opponent_color_extra_turn, validate_opponent_color_extra_turn,
    )

    if uses_opponent_color_extra_turn(effect):
        from ..public_history_query_model import current_opponent_spell_colors

        try:
            color = validate_opponent_color_extra_turn(effect, actor=actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
        colors = current_opponent_spell_colors(host.state, actor, include_departed=True)
        if colors is None:
            raise GameRuleError("Current opposing spell-color facts are unavailable")
        if color not in colors:
            return None
        return host.schedule_extra_turn(actor, source=effect["source"]).turn_id
    if EXTRA_TURN_END_STEP_LOSS_FIELD not in effect:
        if "after_turn_id" in effect:
            if (effect.get("op") != "extra_turn" or operation != "extra_turn"
                    or set(effect) - {"op", "player", "source", "reason", "after_turn_id"}
                    or type(effect["after_turn_id"]) is not str
                    or any(type(effect[k]) is not str or not effect[k]
                           for k in ("source", "player", "reason") if k in effect)):
                raise GameRuleError("Expected a named extra turn anchor")
            entry, = host.schedule_extra_turns(
                (effect.get("player", actor),), source=effect.get("source", reason),
                after_turn_id=effect["after_turn_id"],
            )
            return entry.turn_id
        return host.schedule_extra_turn(str(effect.get("player") or actor), source=str(effect.get("source") or reason)).turn_id
    try:
        source = validate_extra_turn_end_step_loss_effect(effect, materialized=True)
        if effect["player"] != actor:
            raise ValueError("The extra turn with end-step loss belongs to the resolving controller")
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    turn = host.schedule_extra_turn(actor, source=effect["source"])
    host.schedule_delayed_trigger(
        controller=actor, label="Lose the game at the extra turn's end step",
        event_kind="step.begin", condition=extra_turn_end_step_loss_condition(turn.turn_id),
        stack_template=extra_turn_end_step_loss_template(actor),
        source_object_id=source.object_id, source_logical_object_id=source.logical_object_id,
    )
    return turn.turn_id



def _apply_control_next_turn(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..turn_priority_model import (
        NEXT_TURN_CONTROL_LIFETIME_VERSION_FIELD, TURN_CONTROL_LIFETIME_VERSION_FIELD,
        read_turn_control_lifetime_version,
    )

    try:
        from ..compensated_turn_control import COMPENSATION_FIELD, PENDING_GRANTS, TurnControlGrant, pending_grants_with_control

        lifetime = read_turn_control_lifetime_version(effect)
        compensated = COMPENSATION_FIELD in effect
        allowed = {"op", "player", "reason", "_runtime_source", TURN_CONTROL_LIFETIME_VERSION_FIELD}
        if compensated:
            allowed.update((COMPENSATION_FIELD, "source"))
            if (lifetime != 1 or type(effect[COMPENSATION_FIELD]) is not int or effect[COMPENSATION_FIELD] != 1
                    or effect.get("player") == actor or type(effect.get("source")) is not str):
                raise ValueError("Compensated turn control requires its live opponent and resolved source")
        if lifetime is not None and (
            set(effect) - allowed
            or actor not in host.active_seats or not isinstance(effect.get("player"), str)
        ):
            raise ValueError("Current turn control requires one live controller and a designated player")
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    target = str(effect.get("player") or "")
    if target not in host.active_seats:
        raise GameRuleError(
            "Turn-control effect requires an active player"
        )
    # Keep the designated player for effect results, but consume all
    # competing grants in resolution order at the shared turn boundary.
    from ..rules.team_combat import TeamCombat
    anchor = TeamCombat.turn_members(host.state, target)[0]
    stats = host.state.players[anchor].stats
    try:
        pending = pending_grants_with_control(stats, TurnControlGrant(actor, effect["source"] if compensated else None))
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if pending:
        stats.pop("next_turn_controlled_by", None)
        stats.pop(NEXT_TURN_CONTROL_LIFETIME_VERSION_FIELD, None)
        stats[PENDING_GRANTS] = [grant.to_dict() for grant in pending]
    else:
        stats["next_turn_controlled_by"] = actor
        if lifetime is None:
            stats.pop(NEXT_TURN_CONTROL_LIFETIME_VERSION_FIELD, None)
        else:
            stats[NEXT_TURN_CONTROL_LIFETIME_VERSION_FIELD] = lifetime
    host._log(
        actor,
        "turn.control.scheduled",
        (
            f"{actor} will control {target} during that "
            "player's next turn."
        ),
        {
            "controller": actor,
            "player": target,
            "reason": reason,
        },
        importance=3,
        changed_players=[actor, target],
    )
    return target



def _lock_life_until_next_turn(host, player, source):
    from ..continuous_effect_model import ContinuousEffectDuration
    from ..life_gain_permission import TEMPORARY_LIFE_GAIN_PROHIBITION_FIELD
    from ..semantic_runtime.life_prohibitions import apply_temporary_life_gain_prohibition

    apply_temporary_life_gain_prohibition(host, player, {
        "op": "life",
        "source": source,
        TEMPORARY_LIFE_GAIN_PROHIBITION_FIELD: {
            "schema_version": 3, "affected_player_relation": "controller",
            "duration": ContinuousEffectDuration.UNTIL_NEXT_TURN.value,
        },
    })


def _apply_protection_from_everything_until_next_turn(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..errors import GameRuleError
    from ..rules.targeted_opponent_protection import PROTECTION_VERSION, validate_resolving_opponent_protection
    from ..semantic_runtime.player_target_protection import (
        PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEY,
        PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_TIMESTAMP,
    )

    seat = str(effect.get("player") or actor)
    host._require_seat(seat, in_game=True)
    if effect.get("schema_version") == 2:
        source = effect.get("source")
        if (type(effect["schema_version"]) is not int or effect.get("preserve_life_total") is not True
                or seat != actor or not any(item.ref == source and item.controller == actor
                                           and item.context.get("currently_resolving") is True for item in host.state.stack)):
            raise GameRuleError("Next-turn protection requires its original resolving controller and stack object")
        _lock_life_until_next_turn(host, seat, source)
    elif effect.get("schema_version") == PROTECTION_VERSION:
        try:
            validate_resolving_opponent_protection(host, effect, actor=actor)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        _lock_life_until_next_turn(host, seat, effect["source"])
    elif "schema_version" in effect:
        from ..rules.next_personal_turn_protection import (
            ACTIVATED_PROTECTION_VERSION, validate_resolving_activated_protection, validate_resolving_cast_entry_protection,
        )

        validate = (validate_resolving_activated_protection
                    if effect["schema_version"] == ACTIVATED_PROTECTION_VERSION
                    else validate_resolving_cast_entry_protection)
        try:
            validate(host, effect, actor=actor)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
    stats = host.state.players[seat].stats
    stats[PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEY] = True
    stats[PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_TIMESTAMP] = host._next_zone_timestamp()
    host._log(
        actor,
        "player.protection",
        (
            f"{seat} gained protection from everything until "
            "their next turn."
        ),
        {
            "player": seat,
            "duration": "until_next_turn",
            "reason": reason,
        },
        importance=2,
        changed_players=[seat],
    )
    return seat



def _apply_heal(host, effect, *, actor, operation, reason):
    from ..damage_results import DamageResultError, HealIntent, heal_permanent

    if (operation != "heal" or effect.get("op") != operation
            or set(effect) - {"_runtime_source"} != {"op", "target", "passive"}
            or type(effect["passive"]) is not bool
            or type(effect["target"]) is not str or not effect["target"]
            or actor not in host.active_seats):
        raise GameRuleError("Expected one bound healing instruction")
    card = host._resolve_object(actor, effect["target"], zones={"battlefield"})
    intent = HealIntent(card.object_id, card.logical_object_id, None if effect["passive"] else actor)
    try:
        with host.transaction():
            return heal_permanent(host, intent)
    except DamageResultError as exc:
        raise GameRuleError(str(exc)) from exc


def _apply_time_travel(host, effect, *, actor, operation, reason):
    from ..semantic_choices.time_travel import SemanticChoiceError, TimeTravelChoice

    selections = effect.get("_replacement_selections", ())
    if (not isinstance(selections, (list, tuple)) or operation != "time_travel" or effect.get("op") != operation
            or set(effect) - {"_replacement_selections"} != {"op", "player", "revision", "event_sequence", "decisions"}
            or any(type(effect[k]) is not int or effect[k] != getattr(host.state, k)
                   for k in ("revision", "event_sequence"))):
        raise GameRuleError("Expected a current time travel decision")
    try:
        choice = TimeTravelChoice.prepare(
            host, actor, {"op": operation, "player": effect["player"]}, source_ref=None,
        )
        choice.commit(host, actor, effect["decisions"], selections=tuple(selections))
    except (SemanticChoiceError, CounterPlacementError) as exc:
        raise GameRuleError(str(exc)) from exc


def _apply_suppress_source_combat_damage(
    host: Any, effect: Mapping[str, Any], *, actor: str, operation: str, reason: str,
) -> None:
    del actor, reason
    raw_source = effect.get("_runtime_source")
    clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
    if operation != "suppress_source_combat_damage" or clean != {
        "op": "suppress_source_combat_damage", "schema_version": 1,
    }:
        raise GameRuleError("Expected closed suppress_source_combat_damage instruction")
    if not isinstance(raw_source, Mapping):
        raise GameRuleError("suppress_source_combat_damage requires authoritative source context")
    object_id = raw_source.get("object_id")
    logical_id = raw_source.get("logical_object_id")
    if type(object_id) is not str or type(logical_id) is not str or not logical_id:
        raise GameRuleError("suppress_source_combat_damage has malformed source identity")
    card = host.state.cards.get(object_id)
    if card is None or card.zone != "battlefield" or card.logical_object_id != logical_id:
        return
    combat = host.state.combat
    if logical_id not in combat.no_combat_damage_attackers:
        combat.no_combat_damage_attackers = sorted({*combat.no_combat_damage_attackers, logical_id})


def _apply_end_combat(host: Any, effect: Mapping[str, Any], *, actor: str,
                      operation: str, reason: str) -> None:
    effect = {k: v for k, v in effect.items() if k != "_runtime_source"}
    if operation != "end_combat" or effect != {"op": "end_combat"}:
        raise GameRuleError("Expected a standalone combat ending")
    host.turn_steps.end_combat_now(actor=actor, reason=reason)


def _apply_end_turn(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..compiler.extra_turn_templates import END_TURN_VERSION_FIELD

    effect = {k: v for k, v in effect.items() if k != "_runtime_source"}
    if operation != "end_turn" or effect.get("op") != "end_turn":
        raise GameRuleError("Expected an end-turn operation")
    if END_TURN_VERSION_FIELD in effect:
        from ..rules.extra_turn_shapes import validate_versioned_end_turn
        try:
            validate_versioned_end_turn(effect)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        if effect[END_TURN_VERSION_FIELD] == 2:
            host.turn_steps.end_combat_now(actor=actor, reason=reason)
        else:
            host.turn_steps.end_turn_now(actor=actor, reason=reason, check_state_actions=True)
    elif set(effect) == {"op"}:
        host._end_turn_now(actor=actor, reason=reason)
    else:
        raise GameRuleError("Invalid legacy turn-ending instruction")
    return None



def _apply_create_emblem(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    controller = str(effect.get("controller") or actor)
    result = host.create_emblem(
        controller,
        abilities=tuple(str(value) for value in effect.get("abilities") or ()),
        display_label=str(effect.get("display_label") or "Emblem"),
        semantic_key=str(effect.get("semantic_key") or ""),
        reason=reason,
    )
    stats_counter = str(effect.get("stats_counter") or "")
    if stats_counter:
        player = host.state.players[controller]
        player.stats[stats_counter] = (
            int(player.stats.get(stats_counter, 0)) + 1
        )
    return result



def _apply_grant_ability_marker(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    if not bool(
        getattr(
            getattr(host, "semantics", None),
            "runtime_handler_compatibility_enabled",
            False,
        )
    ):
        raise GameRuleError(
            "String ability markers are historical Game Record v3 compatibility only"
        )
    source = host._resolve_object(
        actor,
        str(effect.get("source") or ""),
        zones={"battlefield"},
        controlled_only=True,
    )
    marker = str(effect.get("marker") or "").strip()
    if not marker:
        raise GameRuleError("Ability markers require a stable marker")
    source.annotations[marker] = True
    host._log(
        actor,
        "saga.ability.gained",
        f"{source.ref} gained an ability marker.",
        {
            "source": source.ref,
            "marker": marker,
            "reason": reason,
        },
        importance=2,
        changed_objects=[source.object_id],
        changed_players=[actor],
    )
    return marker


def _apply_grant_ability_fragment(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..ability_fragments import (
        GrantedActivatedAbilitySpec, GrantedTriggeredAbilitySpec,
        ability_fragment_from_dict,
        ability_fragment_to_dict,
        canonical_ability_fragments,
    )

    try:
        if "schema_version" in effect:
            from ..rules.saga_chapter_grants import validate_saga_chapter_grant

            # The resolver adds its own source metadata to the already-bound effect.
            body = {key: value for key, value in effect.items() if key != "_runtime_source"}
            fragment = validate_saga_chapter_grant(body, resolved=True)
            if body["source"] is None:
                return None
            source = host._resolve_object(actor, body["source"], zones={"battlefield"})
            if isinstance(fragment, GrantedTriggeredAbilitySpec):
                from ..rules.saga_chapter_grants import require_saga_combat_loss_grant

                require_saga_combat_loss_grant(host, effect, source, fragment, actor)
        else:
            # Existing recorded games contain the unversioned reviewed opcode.
            source = host._resolve_object(
                actor, str(effect.get("source") or ""), zones={"battlefield"}, controlled_only=True,
            )
            raw_fragment = effect.get("fragment")
            if not isinstance(raw_fragment, Mapping):
                raise GameRuleError("Ability grants require one typed fragment")
            fragment = ability_fragment_from_dict(raw_fragment)
            if not isinstance(fragment, GrantedActivatedAbilitySpec):
                raise ValueError("only activated-ability fragments are supported")
        existing = canonical_ability_fragments(
            source.annotations.get("granted_ability_fragments", ())
        )
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    serialized = ability_fragment_to_dict(fragment)
    source.annotations["granted_ability_fragments"] = [
        *(ability_fragment_to_dict(value) for value in existing),
        serialized,
    ]
    host._log(
        actor,
        "ability.fragment.gained",
        (f"{source.printed_name} gained a triggered ability." if isinstance(fragment, GrantedTriggeredAbilitySpec)
         else f"{source.printed_name} gained an activated ability." if "schema_version" in effect
         else f"{source.ref} gained a typed activated ability."),
        {
            "source": source.ref,
            "ability_id": fragment.ability_id,
            _REASON_FIELD: reason,
        },
        importance=2,
        changed_objects=[source.object_id],
        changed_players=[actor],
    )
    return serialized



def _apply_return_transformed(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..linked_exile_return import transformed_return_face
    from ..permanent_transform import _physical_record

    source = host._resolve_object(
        actor,
        str(effect.get("card") or effect.get("source") or ""),
        zones={"exile"},
    )
    face = transformed_return_face(_physical_record(host, source), origin=source.zone)
    if face is None:
        return ""
    moved = host.move_card(
        source.object_id,
        "battlefield",
        controller=source.owner,
        putting_player=actor,
        enter_face=face,
        reason=reason,
        semantic_events=True,
    )
    return moved.ref if moved.zone == "battlefield" else ""



def _apply_destroy_selected_and_reward_source(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    source = host._resolve_object(
        actor,
        str(effect.get("source") or ""),
    )
    candidates: list[str] = []
    controlled_candidates: set[str] = set()
    for raw_ref in effect.get("cards") or []:
        if raw_ref is None:
            continue
        try:
            creature = host._resolve_object(
                actor,
                str(raw_ref),
                zones={"battlefield"},
            )
        except GameRuleError:
            continue
        types, _, _ = host._type_parts(
            str(
                host._effective_card_data(creature).get(
                    "type_line"
                )
                or ""
            )
        )
        if "creature" not in types:
            continue
        candidates.append(creature.ref)
        if creature.controller == actor:
            controlled_candidates.add(creature.object_id)
    result = destroy_permanent_refs(
        host,
        candidates,
        actor=actor,
        reason=reason,
    )
    destroyed_controlled = any(
        object_id in controlled_candidates
        for object_id in result.destroyed_object_ids
    )
    if (
        destroyed_controlled
        and source.zone == "battlefield"
        and source.controller == actor
    ):
        counter_name = str(effect.get("counter") or "+1/+1")
        counter_amount = int(effect.get("counter_amount", 0))
        host.place_counters_intent(
            PlaceCountersIntent(
                actor=actor,
                object_refs=(source.ref,),
                counter_name=counter_name,
                amount=counter_amount,
                reason=reason,
                source_ref=source.ref,
            )
        )
    return [
        host.state.cards[object_id].ref
        for object_id in result.destroyed_object_ids
    ]



def _dispatch_corrupted_opponent_reanimate(host, effect, *, actor, reason):
    from ..rules.corrupted_opponent_check import (
        SNAPSHOT_FIELD,
        CorruptedCastSnapshot,
        CorruptedOpponentReanimateSpec,
        resolve_corrupted_opponent_reanimate,
    )

    stack_item = effect.get('stack_item')
    raw_spec = effect.get('corrupted_opponent_reanimate')
    spec = (
        raw_spec
        if isinstance(raw_spec, CorruptedOpponentReanimateSpec)
        else CorruptedOpponentReanimateSpec.from_dict(raw_spec)
    )
    raw_snapshot = effect.get('cast_snapshot')
    if raw_snapshot is None and stack_item is not None:
        item_ctx = getattr(stack_item, 'context', None) or {}
        override = item_ctx.get('target_schema_override') if isinstance(item_ctx, Mapping) else None
        if isinstance(override, Mapping):
            raw_snapshot = override.get(SNAPSHOT_FIELD)
    if raw_snapshot is None:
        raise GameRuleError('Corrupted opponent reanimate requires a cast-time poison snapshot')
    cast_snapshot = (
        raw_snapshot
        if isinstance(raw_snapshot, CorruptedCastSnapshot)
        else CorruptedCastSnapshot.from_dict(raw_snapshot)
    )
    target_groups = effect.get('target_groups')
    if target_groups is None and stack_item is not None:
        item_ctx = getattr(stack_item, 'context', None)
        if isinstance(item_ctx, Mapping):
            target_groups = item_ctx.get('target_groups')
    return resolve_corrupted_opponent_reanimate(
        host,
        actor=actor,
        spec=spec,
        cast_snapshot=cast_snapshot,
        target_groups={} if target_groups is None else target_groups,
        expected_logical_object_ids=effect.get('expected_logical_object_ids') or {},
        reason=reason,
        replacement_selections=effect.get('replacement_selections') or (),
        stack_item=stack_item,
    )


def _dispatch_graveyard_upkeep_die_roll_return(host, effect, *, actor, reason):
    from ..rules.graveyard_upkeep_die_roll import bind_graveyard_upkeep_die_roll
    from ..self_zone_move import SelfZoneMoveIntent, resolve_self_zone_move

    stack_item = effect.get('stack_item')
    if stack_item is None:
        runtime_src = effect.get('_runtime_source')
        stack_ref = runtime_src.get('stack_ref') if isinstance(runtime_src, Mapping) else None
        if stack_ref:
            stack_item = next((entry for entry in host.state.stack if entry.ref == stack_ref), None)
    if stack_item is None:
        raise GameRuleError('Graveyard upkeep die-roll return requires a resolving stack item')
    move_effect = bind_graveyard_upkeep_die_roll(
        host,
        stack_item,
        _strip_runtime_keys(effect, ('stack_item', 'instruction_pointer', 'replacement_selections', '_runtime_source')),
        instruction_pointer=0 if effect.get('instruction_pointer') is None else effect.get('instruction_pointer'),
    )
    if move_effect is None:
        return None
    card = host.state.cards.get(stack_item.source_object_id)
    if card is None:
        return None
    intent = SelfZoneMoveIntent(
        actor=actor,
        object_id=card.object_id,
        card_ref=card.ref,
        logical_object_id=card.logical_object_id,
        origin=move_effect['origin'],
        destination=move_effect['destination'],
        tapped=bool(move_effect.get('tapped', False)),
        source_form=move_effect.get('source_form', 'card'),
        stack_ref=getattr(stack_item, 'ref', None),
        replacement_selections=tuple(effect.get('replacement_selections') or ()),
    )
    return resolve_self_zone_move(host, intent)



HANDLERS = {
    **RESOLUTION_HANDLERS,
    'control_next_turn': _apply_control_next_turn,
    'counter_or_destroy_blue': _apply_counter_or_destroy_blue,
    'counter_stack': _apply_counter_stack,
    'create_emblem': _apply_create_emblem,
    'create_treasure': _apply_create_treasure,
    'create_modified_token_copy': _apply_create_modified_token_copy,
    'create_token_copy_if_controlled_count': _apply_create_token_copy_if_controlled_count,
    'create_token_if_distinct_controlled_names': _apply_create_token_if_distinct_controlled_names,
    'creature_power_damage': _apply_creature_power_damage,
    'damage': _apply_damage,
    'damage_each_opponent': _apply_damage_each_opponent,
    'destroy_selected_and_reward_source': _apply_destroy_selected_and_reward_source,
    'end_turn': _apply_end_turn,
    'heal': _apply_heal,
    'time_travel': _apply_time_travel,
    'end_combat': _apply_end_combat,
    'suppress_source_combat_damage': _apply_suppress_source_combat_damage,
    'energy': _apply_energy,
    'extra_turn': _apply_extra_turn,
    'reverse_turn_order': _apply_turn_reversal,
    'grant_ability_marker': _apply_grant_ability_marker,
    'grant_ability_fragment': _apply_grant_ability_fragment,
    'protection_from_everything_until_next_turn': _apply_protection_from_everything_until_next_turn,
    'return_transformed': _apply_return_transformed,
    'sacrifice_if_present': _apply_sacrifice_if_present,
    'enchanted_death_lesser_mv_hand_put': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.enchanted_death_lesser_mv_hand', fromlist=('execute_enchanted_death_lesser_mv_hand',),
    ).execute_enchanted_death_lesser_mv_hand(host, effect, actor=actor, operation=operation, reason=reason),
    'enchanted_death_lesser_mv_reattach_aura': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.enchanted_death_lesser_mv_hand', fromlist=('execute_delayed_reattach_aura',),
    ).execute_delayed_reattach_aura(host, effect, actor=actor, operation=operation, reason=reason),
    'unplayed_opponent_land_entry': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.unplayed_opponent_land_entry', fromlist=('resolve_unplayed_opponent_land_entry',),
    ).resolve_unplayed_opponent_land_entry(
        host,
        _strip_runtime_keys(
            effect,
            (
                'source_logical_object_id',
                'program_key',
                'accept',
                'selected_ref',
                'source_ref',
                'replacement_selections',
                'stack_item',
            ),
        ),
        actor=actor,
        source_logical_object_id=effect['source_logical_object_id'],
        program_key=effect['program_key'],
        accept=True if effect.get('accept') is None else effect.get('accept'),
        selected_ref=effect.get('selected_ref'),
        source_ref=effect.get('source_ref'),
        replacement_selections=(
            ()
            if effect.get('replacement_selections') is None
            else effect.get('replacement_selections')
        ),
        stack_item=effect.get('stack_item'),
        reason=reason,
    ),
    'reveal_top_split_hand_graveyard': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.reveal_top_split_hand_graveyard', fromlist=('resolve_reveal_top_split_hand_graveyard',),
    ).resolve_reveal_top_split_hand_graveyard(
        host,
        _strip_runtime_keys(
            effect,
            (
                'selected_hand_ref',
                'source_card',
                'source_ref',
                'stack_item',
                'zone_replacement_selections',
                'life_replacement_selections',
            ),
        ),
        actor=actor,
        selected_hand_ref=effect.get('selected_hand_ref'),
        source_card=effect.get('source_card'),
        source_ref=effect.get('source_ref'),
        reason=reason,
        stack_item=effect.get('stack_item'),
        zone_replacement_selections=effect.get('zone_replacement_selections') or (),
        life_replacement_selections=effect.get('life_replacement_selections') or (),
    ),
    'etb_look_top_keep_one_mill_rest': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_look_top_keep_one_mill_rest', fromlist=('resolve_etb_look_top_keep_one_mill_rest',),
    ).resolve_etb_look_top_keep_one_mill_rest(
        host,
        _strip_runtime_keys(effect, ('kept_ref', 'stack_item', 'zone_replacement_selections', '_runtime_source')),
        actor=actor,
        kept_ref=effect.get('kept_ref'),
        reason=reason,
        stack_item=effect.get('stack_item'),
        zone_replacement_selections=effect.get('zone_replacement_selections'),
    ),
    'etb_mill_return_type_or_counter': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_mill_return_type_or_counter', fromlist=('resolve_etb_mill_return_type_or_counter',),
    ).resolve_etb_mill_return_type_or_counter(
        host,
        _strip_runtime_keys(effect, ('source_ref', 'selected_ref', 'stack_item', 'mill_replacement_selections', 'hand_replacement_selections', 'counter_replacement_selections', '_runtime_source')),
        actor=actor,
        source_ref=effect.get('source_ref') or (effect.get('_runtime_source') or {}).get('card_ref'),
        selected_ref=effect.get('selected_ref'),
        reason=reason,
        stack_item=effect.get('stack_item'),
        mill_replacement_selections=effect.get('mill_replacement_selections') or (),
        hand_replacement_selections=effect.get('hand_replacement_selections') or (),
        counter_replacement_selections=effect.get('counter_replacement_selections') or (),
    ),
    'verse_counter_upkeep_may_put': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.verse_counter_upkeep_enchantment', fromlist=('execute_verse_counter_upkeep',),
    ).execute_verse_counter_upkeep(host, effect, actor=actor, operation=operation, reason=reason),
    'verse_counter_sacrifice_resolve': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.verse_counter_upkeep_enchantment', fromlist=('execute_verse_counter_sacrifice',),
    ).execute_verse_counter_sacrifice(host, effect, actor=actor, operation=operation, reason=reason),
    'etb_or_attack_distinct_powers_double_strike': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_or_attack_triggers', fromlist=('apply_etb_or_attack_distinct_powers_double_strike',),
    ).apply_etb_or_attack_distinct_powers_double_strike(
        host,
        _strip_runtime_keys(effect, ('chosen_refs', 'stack_item', '_runtime_source')),
        actor=actor,
        chosen_refs=effect.get('chosen_refs') or (),
        reason=reason,
    ),
    'etb_or_attack_draw_exile_foretell': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_or_attack_triggers', fromlist=('apply_etb_or_attack_draw_exile_foretell',),
    ).apply_etb_or_attack_draw_exile_foretell(
        host,
        _strip_runtime_keys(effect, ('exile_ref', 'skip_draw', 'stack_item', '_runtime_source')),
        actor=actor,
        exile_ref=effect.get('exile_ref'),
        skip_draw=bool(effect.get('skip_draw')),
        reason=reason,
    ),
    'etb_opponent_sacrifice_unless_pay': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_opponent_sacrifice_unless_pay', fromlist=('resolve_etb_opponent_sacrifice_unless_pay',),
    ).resolve_etb_opponent_sacrifice_unless_pay(
        host,
        _strip_runtime_keys(effect, ('decisions', 'affected_player', 'source_card', 'source_ref', 'stack_item')),
        actor=actor,
        decisions=effect.get('decisions'),
        affected_player=effect.get('affected_player'),
        source_card=effect.get('source_card'),
        source_ref=effect.get('source_ref'),
        stack_item=effect.get('stack_item'),
        reason=reason,
    ),
    'etb_hand_exile_until_ltb': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_hand_exile_until_ltb', fromlist=('resolve_etb_hand_exile',),
    ).resolve_etb_hand_exile(
        host,
        _strip_runtime_keys(effect, ('target_player', 'selected_ref', 'source_object_id', 'source_logical_object_id', 'stack_ref', 'replacement_selections')),
        actor=actor,
        target_player=effect['target_player'],
        source_identity=__import__('quorune.continuous_effect_model', fromlist=('ContinuousObjectIdentity',)).ContinuousObjectIdentity(
            effect['source_object_id'], effect['source_logical_object_id'],
        ),
        selected_ref=effect.get('selected_ref'),
        stack_ref=effect.get('stack_ref'),
        reason=reason,
        replacement_selections=effect.get('replacement_selections') or (),
    ),
    'etb_hand_exile_until_ltb_return': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_hand_exile_until_ltb', fromlist=('resolve_ltb_linked_hand_return',),
    ).resolve_ltb_linked_hand_return(
        host,
        _strip_runtime_keys(effect, ('source_object_id', 'source_logical_object_id', 'replacement_selections', '_runtime_source')),
        actor=actor,
        source_identity=__import__('quorune.continuous_effect_model', fromlist=('ContinuousObjectIdentity',)).ContinuousObjectIdentity(
            effect.get('source_object_id') or (effect.get('_runtime_source') or {})['object_id'],
            effect.get('source_logical_object_id') or (effect.get('_runtime_source') or {})['logical_object_id'],
        ),
        reason=reason,
        replacement_selections=effect.get('replacement_selections') or (),
    ),
    'adjust_each_counter_kind_on_target': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_each_kind_counter_adjust', fromlist=('resolve_etb_each_kind_counter_adjust',),
    ).resolve_etb_each_kind_counter_adjust(
        host,
        actor=actor,
        target=effect['target'],
        source_ref=effect.get('source'),
        reason=reason,
        choices=effect.get('counter_kind_choices'),
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
    ),
    'etb_sacrifice_unless_random_discard': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_sacrifice_unless_random_discard', fromlist=('resolve_etb_sacrifice_unless_random_discard',),
    ).resolve_etb_sacrifice_unless_random_discard(
        host,
        _strip_runtime_keys(
            effect,
            (
                'choose_discard', 'source_card', 'source_object_id', 'source_logical_object_id',
                'randomization_key', 'replacement_selections', '_replacement_selections', 'stack_item', 'reason', '_runtime_source',
            ),
        ),
        actor=actor,
        choose_discard=effect['choose_discard'],
        source_card=effect.get('source_card'),
        source_object_id=effect.get('source_object_id'),
        source_logical_object_id=effect.get('source_logical_object_id'),
        randomization_key=effect.get('randomization_key'),
        reason=reason,
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
        stack_item=effect.get('stack_item'),
    ),
    'reveal_hand_draw_per_match': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.reveal_hand_draw_per_match', fromlist=('resolve_reveal_hand_draw_per_match',),
    ).resolve_reveal_hand_draw_per_match(
        host,
        _strip_runtime_keys(effect, ('target_player', 'source_card', 'source_ref', 'stack_item', 'reason', '_runtime_source')),
        actor=actor,
        target_player=effect.get('target_player'),
        source_card=effect.get('source_card'),
        source_ref=effect.get('source_ref'),
        reason=reason,
        stack_item=effect.get('stack_item'),
    ),
    'remove_ability_fragment': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.prevent_all_damage_loses_ability', fromlist=('apply_remove_self_prevention_until_end_of_turn',),
    ).apply_remove_self_prevention_until_end_of_turn(
        host,
        _strip_runtime_keys(effect, ('reason', '_runtime_source')),
        actor=actor,
        operation=operation,
        reason=reason,
    ),
    'mana_activation_limit_eot_sacrifice': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.mana_activation_limit_eot_sacrifice', fromlist=('resolve_mana_activation_limit_eot_sacrifice',),
    ).resolve_mana_activation_limit_eot_sacrifice(
        host,
        source_object_id=effect.get('source_object_id') or (effect.get('_runtime_source') or {})['object_id'],
        source_logical_object_id=effect.get('source_logical_object_id') or (effect.get('_runtime_source') or {})['logical_object_id'],
        reason=reason,
    ),
    'each_player_draw_up_to_or_gain_life': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.each_player_draw_up_to_or_gain_life', fromlist=('resolve_each_player_draw_up_to_or_gain_life',),
    ).resolve_each_player_draw_up_to_or_gain_life(
        host,
        _strip_runtime_keys(effect, ('draw_counts_by_player', 'source_card', 'source_ref', 'stack_item', 'life_replacement_selections', 'reason', '_runtime_source')),
        actor=actor,
        draw_counts_by_player=effect.get('draw_counts_by_player'),
        source_card=effect.get('source_card'),
        source_ref=effect.get('source_ref'),
        reason=reason,
        stack_item=effect.get('stack_item'),
        life_replacement_selections=effect.get('life_replacement_selections'),
    ),
    'tap_any_number_creatures_gain_life': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.tap_any_number_creatures_gain_life', fromlist=('resolve_tap_any_number_creatures_gain_life',),
    ).resolve_tap_any_number_creatures_gain_life(
        host,
        _strip_runtime_keys(effect, ('selected_refs', 'source_card', 'source_ref', 'stack_item', 'life_replacement_selections', 'reason', '_runtime_source')),
        actor=actor,
        selected_refs=effect.get('selected_refs'),
        source_card=effect.get('source_card'),
        source_ref=effect.get('source_ref'),
        reason=reason,
        stack_item=effect.get('stack_item'),
        life_replacement_selections=effect.get('life_replacement_selections') or (),
    ),
    'modify_pt_per_blocker_beyond_first_eot': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.blocked_shrink_beyond_first', fromlist=('BlockedShrinkSpec', 'resolve_blocked_shrink_beyond_first'),
    ).resolve_blocked_shrink_beyond_first(
        host,
        controller=actor,
        source=effect.get('source') or __import__('quorune.continuous_effect_state', fromlist=('ResolutionEffectSource',)).ResolutionEffectSource(
            stack_ref=effect['_runtime_source']['stack_ref'],
            object_id=effect['_runtime_source'].get('object_id'),
            logical_object_id=effect['_runtime_source'].get('logical_object_id'),
            card_ref=effect['_runtime_source'].get('card_ref'),
        ),
        spec=__import__('quorune.rules.blocked_shrink_beyond_first', fromlist=('BlockedShrinkSpec',)).BlockedShrinkSpec.from_dict(
            effect['blocked_shrink_beyond_first']
        ),
        reason=reason,
    ),
    'etb_any_player_sac_land_top_library': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_any_player_sac_land_top_library', fromlist=('resolve_etb_any_player_sac_land_top_library',),
    ).resolve_etb_any_player_sac_land_top_library(
        host,
        _strip_runtime_keys(effect, ('decisions', 'source_card', 'source_object_id', 'source_logical_object_id', 'source_replacement_selections', 'stack_item', '_runtime_source')),
        actor=actor,
        decisions=effect.get('decisions'),
        source_card=effect.get('source_card'),
        source_object_id=effect.get('source_object_id') or (effect.get('_runtime_source') or {}).get('object_id'),
        source_logical_object_id=effect.get('source_logical_object_id') or (effect.get('_runtime_source') or {}).get('logical_object_id'),
        source_replacement_selections=effect.get('source_replacement_selections') or (),
        reason=reason,
        stack_item=effect.get('stack_item'),
    ),
    'etb_each_may_discard_search_basic': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_each_may_discard_search_basic', fromlist=('resolve_etb_each_may_discard_search_basic',),
    ).resolve_etb_each_may_discard_search_basic(
        host,
        effect,
        actor=actor,
        reason=reason,
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
    ),
    'etb_if_madness_paid_return_gy': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_if_madness_paid_return_gy', fromlist=('resolve_etb_if_madness_paid_return_gy',),
    ).resolve_etb_if_madness_paid_return_gy(
        host,
        effect,
        actor=actor,
        reason=reason,
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
    ),
    'upkeep_destroy_least_power_self_sac': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.upkeep_destroy_least_power_self_sac', fromlist=('resolve_upkeep_destroy_least_power',),
    ).resolve_upkeep_destroy_least_power(
        host,
        controller=actor,
        chosen_ref=effect.get('chosen_ref'),
        reason=reason,
        replacement_selections=effect.get('replacement_selections') or (),
    ),
    'upkeep_counter_set_pt_keyword': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.upkeep_counter_and_mill_copy',
        fromlist=('UpkeepCounterSetPtKeywordSpec', 'resolve_upkeep_counter_set_pt_keyword'),
    ).resolve_upkeep_counter_set_pt_keyword(
        host,
        source_id=effect.get('source_id') or (effect.get('_runtime_source') or {}).get('object_id') or '',
        target_ref=effect.get('target_ref') or effect.get('target') or '',
        actor=actor,
        accept=bool(effect.get('accept', True)),
        reason=reason,
        spec=(
            __import__('quorune.rules.upkeep_counter_and_mill_copy', fromlist=('UpkeepCounterSetPtKeywordSpec',)).UpkeepCounterSetPtKeywordSpec.from_dict(effect['upkeep_counter_set_pt_keyword_spec'])
            if 'upkeep_counter_set_pt_keyword_spec' in effect
            else __import__('quorune.rules.upkeep_counter_and_mill_copy', fromlist=('UpkeepCounterSetPtKeywordSpec',)).UpkeepCounterSetPtKeywordSpec()
        ),
        counter_selections=effect.get('counter_selections') or (),
    ),
    'upkeep_each_mill_exile_copy': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.upkeep_counter_and_mill_copy',
        fromlist=('UpkeepEachMillExileCopySpec', 'resolve_upkeep_each_mill_exile_copy'),
    ).resolve_upkeep_each_mill_exile_copy(
        host,
        source_id=effect.get('source_id') or (effect.get('_runtime_source') or {}).get('object_id') or '',
        source_logical_object_id=effect.get('source_logical_object_id') or (effect.get('_runtime_source') or {}).get('logical_object_id') or '',
        actor=actor,
        semantic_key=effect.get('semantic_key') or (effect.get('_runtime_source') or {}).get('semantic_key') or operation,
        chosen_ref=effect.get('chosen_ref'),
        reason=reason,
        spec=(
            __import__('quorune.rules.upkeep_counter_and_mill_copy', fromlist=('UpkeepEachMillExileCopySpec',)).UpkeepEachMillExileCopySpec.from_dict(effect['upkeep_each_mill_exile_copy_spec'])
            if 'upkeep_each_mill_exile_copy_spec' in effect
            else __import__('quorune.rules.upkeep_counter_and_mill_copy', fromlist=('UpkeepEachMillExileCopySpec',)).UpkeepEachMillExileCopySpec()
        ),
        replacement_selections=effect.get('replacement_selections') or (),
        graveyard_orders=effect.get('graveyard_orders'),
        stage=effect.get('_stage'),
        eligible_cards=effect.get('_eligible_cards'),
    ),
    'exile_self_and_nonflying_attacker': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.exile_self_and_nonflying_attacker', fromlist=('resolve_exile_self_and_nonflying_attacker',),
    ).resolve_exile_self_and_nonflying_attacker(
        host,
        {
            **_strip_runtime_keys(effect, ('target_ref', 'target', 'source_object_id', 'source_ref', 'source_zcc', 'replacement_selections', '_runtime_source')),
            'exile_self_and_nonflying_attacker': {'source': '$source.zone_object', 'target': '$target.0'},
        },
        actor=actor,
        target_ref=effect.get('target_ref') or effect.get('target') or (effect.get('exile_self_and_nonflying_attacker') or {}).get('target'),
        source_object_id=effect.get('source_object_id') or (effect.get('_runtime_source') or {}).get('object_id'),
        source_ref=effect.get('source_ref') or (effect.get('_runtime_source') or {}).get('card_ref') or (effect.get('exile_self_and_nonflying_attacker') or {}).get('source'),
        source_zcc=effect.get('source_zcc'),
        reason=reason,
        replacement_selections=effect.get('replacement_selections') or (),
    ),
    'put_self_counter_if_damaged_opponent_this_turn': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.end_step_damaged_opponent_counter', fromlist=('EndStepDamagedOpponentCounterSpec', 'resolve_end_step_damaged_opponent_counter'),
    ).resolve_end_step_damaged_opponent_counter(
        host,
        source=host.state.cards.get(effect.get('source_object_id') or (effect.get('_runtime_source') or {}).get('object_id')),
        controller=actor,
        spec=__import__('quorune.rules.end_step_damaged_opponent_counter', fromlist=('EndStepDamagedOpponentCounterSpec',)).EndStepDamagedOpponentCounterSpec.from_mapping(
            effect['end_step_damaged_opponent_counter']
        ),
        reason=reason,
    ),
    'each_opponent_damaged_this_game_by_name_loses_life_gained_this_turn': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.end_step_combat_name_life_loss', fromlist=('EndStepCombatNameLifeLossSpec', 'resolve_end_step_combat_name_life_loss'),
    ).resolve_end_step_combat_name_life_loss(
        host,
        controller=actor,
        spec=__import__('quorune.rules.end_step_combat_name_life_loss', fromlist=('EndStepCombatNameLifeLossSpec',)).EndStepCombatNameLifeLossSpec.from_mapping(
            effect['end_step_combat_name_life_loss']
        ),
        reason=reason,
    ),
    'search_opp_lib_onto_bf': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.search_opp_lib_onto_bf', fromlist=('apply_search_opp_lib_onto_bf_host',),
    ).apply_search_opp_lib_onto_bf_host(
        host,
        effect,
        actor=actor,
        target_opponent=effect.get('target_opponent'),
        selected_ref=effect.get('selected_ref'),
        reason=reason,
        replacement_selections=effect.get('replacement_selections') or (),
    ),
    'search_lib_any_number_exile': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.search_lib_any_number_exile', fromlist=('resolve_search_lib_any_number_exile',),
    ).resolve_search_lib_any_number_exile(
        host,
        _strip_runtime_keys(effect, ('selected_refs', 'source_ref', '_runtime_source')),
        actor=actor,
        selected_refs=effect.get('selected_refs'),
        source_ref=effect.get('source_ref') or (effect.get('_runtime_source') or {}).get('card_ref'),
        reason=reason,
    ),
    'exile_dead_creature_and_investigate': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.alone_combat_death_exile', fromlist=('resolve_alone_combat_death_exile',),
    ).resolve_alone_combat_death_exile(
        host,
        _strip_runtime_keys(effect, ('context', 'replacement_selections')),
        actor=actor,
        context=effect.get('context'),
        reason=reason,
        replacement_selections=effect.get('replacement_selections') or (),
    ),
    'move_planeswalker_entry_loyalty_counter': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.planeswalker_entry_loyalty_counter', fromlist=('apply_planeswalker_entry_loyalty_move',),
    ).apply_planeswalker_entry_loyalty_move(
        host,
        actor=actor,
        source_ref=effect['source_ref'],
        source_identity=effect['source_identity'],
        recipient_ref=effect['recipient_ref'],
        recipient_identity=effect['recipient_identity'],
        choice=effect['choice'],
        stack_ref=effect.get('stack_ref'),
        replacement_selections=effect.get('replacement_selections') or (),
    ),
    'corrupted_opponent_reanimate': lambda host, effect, *, actor, operation, reason: (
        _dispatch_corrupted_opponent_reanimate(host, effect, actor=actor, reason=reason)
    ),
    'graveyard_upkeep_die_roll_return': lambda host, effect, *, actor, operation, reason: (
        _dispatch_graveyard_upkeep_die_roll_return(host, effect, actor=actor, reason=reason)
    ),
    'schedule_self_death_next_upkeep_return': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.soulbond_death_return', fromlist=('execute_schedule_self_death_next_upkeep_return',),
    ).execute_schedule_self_death_next_upkeep_return(
        host,
        effect,
        actor=actor,
        operation=operation,
        reason=reason,
    ),
    'resolve_self_death_next_upkeep_return': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.soulbond_death_return', fromlist=('execute_delayed_self_death_next_upkeep_return',),
    ).execute_delayed_self_death_next_upkeep_return(
        host,
        effect,
        actor=actor,
        operation=operation,
        reason=reason,
    ),
    'etb_each_opponent_declaration_token': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_each_opponent_effect', fromlist=('resolve_etb_opponent_declaration_token',),
    ).resolve_etb_opponent_declaration_token(
        host,
        _strip_runtime_keys(
            effect,
            ('stack_ref', 'stack_item', 'replacement_selections', '_replacement_selections', 'reason', '_runtime_source'),
        ),
        actor=actor,
        stack_ref=(
            effect.get('stack_ref')
            or getattr(effect.get('stack_item'), 'ref', None)
            or (effect.get('_runtime_source') or {}).get('stack_ref')
        ),
        reason=reason,
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
    ),
    'etb_each_opponent_party_drain': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_each_opponent_effect', fromlist=('resolve_etb_party_drain',),
    ).resolve_etb_party_drain(
        host,
        _strip_runtime_keys(effect, ('stack_item', 'reason', '_runtime_source')),
        actor=actor,
        stack_item=effect.get('stack_item'),
        reason=reason,
    ),
    'etb_damage_and_tap_matching_permanents': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_damage_and_tap_matching', fromlist=('execute_etb_damage_and_tap_matching_effect',),
    ).execute_etb_damage_and_tap_matching_effect(
        host,
        effect,
        actor=actor,
        operation=operation,
        reason=reason,
    ),
    'schedule_next_loyalty_ability_copy': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.next_loyalty_ability_copy', fromlist=('schedule_next_loyalty_ability_copy',),
    ).schedule_next_loyalty_ability_copy(host, effect, actor=actor, operation=operation, reason=reason),
    'resolve_next_loyalty_ability_copy': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.next_loyalty_ability_copy', fromlist=('resolve_next_loyalty_ability_copy',),
    ).resolve_next_loyalty_ability_copy(host, effect, actor=actor, operation=operation, reason=reason),
    'return_linked_exile_to_owner_hand': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.attack_return_linked_exile', fromlist=('resolve_return_linked_exile_to_owner_hand',),
    ).resolve_return_linked_exile_to_owner_hand(host, effect, actor=actor, operation=operation, reason=reason),
    'put_counters_on_convoke_payers': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_counter_on_convoke_payers', fromlist=('execute_etb_counter_on_convoke_payers_effect',),
    ).execute_etb_counter_on_convoke_payers_effect(host, effect, actor=actor, operation=operation, reason=reason),
    'dies_create_tokens_optional_aura_attach': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.dies_create_token_triggers', fromlist=('execute_dies_multi_token_aura_attach',),
    ).execute_dies_multi_token_aura_attach(host, effect, actor=actor, operation=operation, reason=reason),
    'dies_create_token_with_upkeep_return_named': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.dies_create_token_triggers', fromlist=('execute_dies_token_upkeep_return_named',),
    ).execute_dies_token_upkeep_return_named(host, effect, actor=actor, operation=operation, reason=reason),
    'upkeep_sacrifice_self_return_named_haste': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.dies_create_token_triggers', fromlist=('execute_upkeep_sacrifice_return_named_haste',),
    ).execute_upkeep_sacrifice_return_named_haste(host, effect, actor=actor, operation=operation, reason=reason),
    'variable_kicker_etb_counters': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.variable_kicker_effects', fromlist=('resolve_variable_kicker_etb_counters',),
    ).resolve_variable_kicker_etb_counters(
        host, effect, actor=actor, reason=reason,
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
    ),
    'variable_kicker_etb_tokens': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.variable_kicker_effects', fromlist=('resolve_variable_kicker_etb_tokens',),
    ).resolve_variable_kicker_etb_tokens(
        host, effect, actor=actor, reason=reason,
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
    ),
    'variable_kicker_entry_counters': lambda host, effect, *, actor, operation, reason: (_ for _ in ()).throw(
        __import__('quorune.errors', fromlist=('GameRuleError',)).GameRuleError(
            'variable_kicker_entry_counters applies as a self-replacement during zone entry'
        )
    ),
    'put_counters_on_grouped_targets': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_grouped_target_counters', fromlist=('execute_etb_grouped_target_counters_effect',),
    ).execute_etb_grouped_target_counters_effect(host, effect, actor=actor, operation=operation, reason=reason),
    'adjust_time_counter_choice': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.adjust_time_counter_choice', fromlist=('resolve_adjust_time_counter_choice',),
    ).resolve_adjust_time_counter_choice(
        host,
        actor=actor,
        target=effect['target'],
        source_ref=effect.get('source'),
        target_scope=effect['target_scope'],
        counter_kind=effect.get('counter_kind'),
        optional=effect['optional'],
        counter_kind_choice=effect.get('counter_kind_choice'),
        counter_action=effect.get('counter_action'),
        reason=reason,
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
    ),
    'etb_divided_damage_per_controller_power': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_divided_damage_per_controller_power',
        fromlist=('execute_etb_divided_damage_per_controller_power_effect',),
    ).execute_etb_divided_damage_per_controller_power_effect(host, effect, actor=actor, operation=operation, reason=reason),
    'counter_opponent_spells': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.stack_counter',
        fromlist=('apply_counter_opponent_spells',),
    ).apply_counter_opponent_spells(host, effect, actor=actor, operation=operation, reason=reason),
    'adjust_time_counters': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.adjust_time_counters', fromlist=('resolve_adjust_time_counters',),
    ).resolve_adjust_time_counters(
        host,
        actor=actor,
        direction=effect['direction'],
        scope=effect['scope'],
        amount=effect['amount'],
        card=effect.get('card'),
        source_ref=effect.get('source'),
        reason=reason,
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
    ),
    'equipped_combat_damage_connive_x': lambda host, effect, *, actor, operation, reason: None,
    'choose_per_power_destroy_rest': lambda host, effect, *, actor, operation, reason: None,
    'reanimate_each_player_decayed_zombie': lambda host, effect, *, actor, operation, reason: None,
    'opponent_turn_spell_suspend': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.opponent_turn_spell_suspend',
        fromlist=('mark_resolving_spell_from_effect',),
    ).mark_resolving_spell_from_effect(host, effect, actor=actor),
    'grant_damaged_player_graveyard_creature_cast': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.equipped_combat_damage_effects',
        fromlist=('grant_damaged_player_graveyard_creature_cast',),
    ).grant_damaged_player_graveyard_creature_cast(
        host, effect, actor=actor,
        damaged_player=effect['target_player'],
        source_ref=effect.get('source', ''),
    ),
    'return_nonland_or_suspended': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.return_nonland_or_suspended',
        fromlist=('resolve_return_nonland_or_suspended',),
    ).resolve_return_nonland_or_suspended(
        host,
        actor=actor,
        target=effect.get('target'),
        source_ref=effect.get('source'),
        reason=reason,
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
    ),
    'combat_damage_remove_time_counters': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.combat_damage_remove_time_counters',
        fromlist=('resolve_combat_damage_remove_time_counters',),
    ).resolve_combat_damage_remove_time_counters(
        host,
        actor=actor,
        source_ref=effect.get('source'),
        amount=effect['amount'],
        chosen_suspended_card=effect.get('chosen_suspended_card'),
        reason=reason,
    ),
}
