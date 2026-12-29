from __future__ import annotations
from .value_codec import record_to_dict as _value_record_to_dict

from contextvars import ContextVar
from .damage_death_exile_model import ResolvedDamageDeathExile
from .replacement_shield_model import (
    ResolvedNextSourceDamageReflect,
    ResolvedNoncastCreatureEntryExile,
    ResolvedTurnControlledGraveyardExileReturn,
    ResolvedUnblockedAttackerRedirect,
)
from .linked_departure_exile_model import ResolvedLinkedDepartureExile
from .life_gain_permission import ResolvedLifeGainProhibition
from .damage_prevention_permission import ResolvedDamagePreventionProhibition
from .game_hand_size_model import ResolvedNoMaximumHandSize
from .turn_match_outcome_model import ResolvedTurnMatchOutcomeProtection
from .all_player_turn_rule_model import ResolvedAllPlayerTurnRule, ResolvedTurnLandManaTrigger

from dataclasses import dataclass, replace
from threading import local
from types import MemberDescriptorType, MethodDescriptorType
from typing import Any, Mapping, Protocol, Sequence

from .continuous_effects import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from .declaration_rule_effects import (
    ContinuousJournalEffect,
    ResolutionDeclarationRuleEffect,
    ResolvedActivationProhibition,
)
from .as_unblocked_rule import AsUnblockedAssignmentRule
from .toughness_assignment_rule import ResolvedToughnessAssignmentRule
from .block_capacity_rule_model import ResolvedBlockCapacityRule
from .temporary_cast_rule_model import ResolvedCastRestriction, ResolvedNextTurnSorceryTiming
from .draw_redirect_model import ResolvedDrawRedirect
from .target_combat_damage_multiplier_model import ResolvedTargetCombatDamageMultiplier
from .next_draw_replacement_model import ResolvedNextDrawReplacement
from .next_spell_cost_model import ResolvedNextSpellCostReduction
from .protected_attack_payment_model import ResolvedProtectedAttackPayment
from .chosen_attack_turn_model import ResolvedChosenAttackTurn
from .next_turn_attack_restriction_model import ResolvedDirectionalAttackRestriction, ResolvedNextTurnAttackRestriction
from .counter_bound_attack_model import ResolvedCounterBoundAttackRestriction
from .source_block_pair_model import ResolvedSourceBlockPair
from .library_search_model import ResolvedLibrarySearchProhibition
from .declaration_fragments import DeclarationRequirementTemplate, DeclarationRestrictionTemplate
from .defender_permission import DefenderAttackPermission
from .object_predicate import ObjectQuerySpec
from .resolution_characteristic_model import FIXED_TARGET_COLOR_ZONES, decode_fixed_target_color
from .next_turn_effect import NEXT_TURN_EFFECT_FIELD
from .object_query import ObjectQueryResult, object_matches_query, object_query_result
from .keyword_prohibition import prepare_resolution_keyword_exclusions
from .source_continuity import SourceContinuitySnapshot
from .source_tap_effect import RUNTIME_SOURCE_CONTINUITY_FIELD, SOURCE_TAP_EFFECT_FIELD
from .source_untap_rule_model import ResolvedSourceUntapRestraint
from .sacrifice_prohibition_model import ResolvedSacrificeProhibition

from .native_rules import native as _quorune_rules_native
from .native_rules import same_ordered_objects

_locked_effect_reads = local()
_LOCKED_EFFECT_INDEX = getattr(_quorune_rules_native, "LockedEffects", None)
_LOCKED_EFFECT_METHODS = vars(_LOCKED_EFFECT_INDEX) if type(_LOCKED_EFFECT_INDEX) is type else {}
_LOCKED_EFFECT_LOOKUP = _LOCKED_EFFECT_METHODS.get("lookup")
_LOCKED_EFFECT_STOCK_LOOKUP = _LOCKED_EFFECT_METHODS.get("lookup_with_stock_duration_slots")
_LOCKED_EFFECT_STOCK_READ = (type(_LOCKED_EFFECT_LOOKUP) is MethodDescriptorType
                             and type(_LOCKED_EFFECT_STOCK_LOOKUP) is MethodDescriptorType)


def _effect_duration_slots():
    model = ContinuousEffect
    if type(model) is not type:
        return None
    fields = vars(model)
    names = ("duration_source", "attachment_duration")
    members = tuple(fields.get(name) for name in names)
    if all(type(member) is MemberDescriptorType
           and member.__objclass__ is model and member.__name__ == name
           for name, member in zip(names, members)):
        return members
    return None


_EFFECT_DURATION_SLOTS = _effect_duration_slots()


class ContinuousEffectStateError(ValueError):
    """Persistent CR 611 state could not be constructed safely."""


@dataclass(frozen=True, slots=True)
class ResolutionContinuousComponent:
    """One layer component of a single resolution-created effect."""

    layer: Layer
    sublayer: str
    operations: tuple[ContinuousOperation, ...]
    applies: ObjectQuerySpec | None = None

    def __post_init__(self) -> None:
        try:
            object.__setattr__(self, "layer", Layer(self.layer))
            operations = tuple(self.operations)
        except (TypeError, ValueError) as exc:
            raise ContinuousEffectStateError(
                "Resolution continuous components require typed layers"
            ) from exc
        if not operations or any(
            not isinstance(operation, ContinuousOperation)
            for operation in operations
        ):
            raise ContinuousEffectStateError(
                "Resolution continuous components require typed operations"
            )
        if self.applies is not None:
            from .continuous_type_dependencies import CREATURE_SUBTYPE_BATTLEFIELD_QUERY
            from .creature_subtypes import canonical_creature_subtype

            if (
                self.applies != CREATURE_SUBTYPE_BATTLEFIELD_QUERY
                or self.layer is not Layer.TYPE or self.sublayer != "4" or len(operations) != 1
                or operations[0].op != "add_types" or operations[0].field != "subtypes"
                or not isinstance(operations[0].value, tuple)
                or any(canonical_creature_subtype(word) is None for word in operations[0].value)
            ):
                raise ContinuousEffectStateError("A scoped resolution component requires fixed additive creature subtypes")
        object.__setattr__(self, "operations", operations)


@dataclass(frozen=True, slots=True)
class ResolutionEffectSource:
    stack_ref: str
    object_id: str | None = None
    logical_object_id: str | None = None
    card_ref: str | None = None

    def __post_init__(self) -> None:
        if type(self.stack_ref) is not str or not self.stack_ref:
            raise ContinuousEffectStateError(
                "A resolution-created effect requires its stack identity"
            )
        if (self.object_id is None) != (self.logical_object_id is None):
            raise ContinuousEffectStateError(
                "A resolution source requires both physical and logical IDs"
            )
        for value in (
            self.object_id,
            self.logical_object_id,
            self.card_ref,
        ):
            if value is not None and (type(value) is not str or not value):
                raise ContinuousEffectStateError(
                    "Resolution source identities must be nonempty strings or null"
                )

    def to_dict(self) -> dict[str, str | None]:
        return _value_record_to_dict(self, __class__)

    @classmethod
    def from_effect(
        cls, effect: Mapping[str, Any]
    ) -> "ResolutionEffectSource":
        raw = effect.get("_runtime_source")
        if not isinstance(raw, Mapping) or set(raw) != {
            "stack_ref",
            "object_id",
            "logical_object_id",
            "card_ref",
        }:
            raise ContinuousEffectStateError(
                "A resolving continuous effect requires typed source context"
            )
        for field_name in (
            "stack_ref",
            "object_id",
            "logical_object_id",
            "card_ref",
        ):
            value = raw[field_name]
            if value is not None and (type(value) is not str or not value):
                raise ContinuousEffectStateError(
                    f"Resolution source {field_name} must be a nonempty string or null"
                )
        return cls(
            stack_ref=raw["stack_ref"],
            object_id=raw["object_id"],
            logical_object_id=raw["logical_object_id"],
            card_ref=raw["card_ref"],
        )


def resolution_effect_source(
    host: ContinuousEffectStateHost,
    effect: Mapping[str, Any],
    *,
    fallback_card: Any | None = None,
) -> ResolutionEffectSource:
    """Use typed stack context, with an explicit arbiter/direct-call fallback."""

    if "_runtime_source" in effect:
        return ResolutionEffectSource.from_effect(effect)
    if fallback_card is not None:
        return ResolutionEffectSource(
            stack_ref=f"direct:{fallback_card.ref}",
            object_id=fallback_card.object_id,
            logical_object_id=fallback_card.logical_object_id,
            card_ref=fallback_card.ref,
        )
    return ResolutionEffectSource(
        stack_ref=(
            f"direct:{host.state.turn_sequence}:"
            f"{host.state.event_sequence}:{effect.get('op') or 'effect'}"
        )
    )


class ContinuousEffectStateHost(Protocol):
    state: Any

    @property
    def active_seats(self) -> Sequence[str]: ...

    def _next_ref(self, prefix: str) -> str: ...

    def _next_zone_timestamp(self) -> int: ...

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _attachment_public_state(self, card: Any) -> tuple[bool, bool, bool]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...


def commit_resolved_activation_prohibition(host, *, source_id, subject):
    return commit_continuous_effect(host.state, ResolvedActivationProhibition(
        effect_id=host._next_ref("CE"), source_id=source_id,
        timestamp=host._next_zone_timestamp(), subject=subject,
    ))


def commit_continuous_effect(
    state: Any,
    effect: ContinuousJournalEffect,
) -> ContinuousJournalEffect:
    """Append one validated effect through the canonical journal owner."""

    if not isinstance(
        effect,
        (ContinuousEffect, ResolutionDeclarationRuleEffect, AsUnblockedAssignmentRule, ResolvedToughnessAssignmentRule, ResolvedBlockCapacityRule, ResolvedCastRestriction, ResolvedSourceBlockPair, ResolvedLibrarySearchProhibition, ResolvedDamageDeathExile, ResolvedSourceUntapRestraint,
         ResolvedLinkedDepartureExile, ResolvedNextSpellCostReduction,
         ResolvedLifeGainProhibition, ResolvedDamagePreventionProhibition, ResolvedProtectedAttackPayment, ResolvedDrawRedirect,
         ResolvedActivationProhibition, ResolvedNextDrawReplacement, ResolvedTurnMatchOutcomeProtection,
         ResolvedAllPlayerTurnRule, ResolvedTurnLandManaTrigger, ResolvedSacrificeProhibition, ResolvedNoMaximumHandSize,
         ResolvedNextTurnSorceryTiming, ResolvedNextTurnAttackRestriction, ResolvedTargetCombatDamageMultiplier,
         ResolvedCounterBoundAttackRestriction, ResolvedChosenAttackTurn, ResolvedDirectionalAttackRestriction,
         ResolvedNoncastCreatureEntryExile,
         ResolvedTurnControlledGraveyardExileReturn,
         ResolvedNextSourceDamageReflect,
         ResolvedUnblockedAttackerRedirect),
    ):
        raise ContinuousEffectStateError(
            "Continuous-effect commits require a typed effect"
        )
    journal = state.continuous_effects
    if journal is None:
        raise ContinuousEffectStateError(
            "Continuous-effect state is unavailable"
        )
    _require_expiry_player(state, getattr(effect, "expires_on_next_turn_of", None))
    if isinstance(effect, ContinuousEffect) and effect.controller_cleanup_turn is not None:
        _require_expiry_player(state, effect.operations[0].value)
    if (isinstance(effect, ResolutionDeclarationRuleEffect) and effect.block_opponents_of is not None
            and effect.block_opponents_of not in state.players):
        raise ContinuousEffectStateError("Opponent blocking rule lost its original controller")
    if isinstance(effect, (ResolvedNextTurnAttackRestriction, ResolvedCounterBoundAttackRestriction)):
        effect.validate_players(state.players, live=True)
    if isinstance(effect, ResolvedCounterBoundAttackRestriction):
        card = state.cards.get(effect.subject.object_id)
        if card is None or not effect.applies(card):
            raise ContinuousEffectStateError("A counter-bound rule must begin on its original marked creature")
    if isinstance(effect, ResolvedChosenAttackTurn) and (
        effect.turn.player not in state.players or not state.players[effect.turn.player].in_game
    ):
        raise ContinuousEffectStateError("A chosen attack turn requires its live targeted player")
    if any(current.effect_id == effect.effect_id for current in journal):
        raise ContinuousEffectStateError(
            "Continuous-effect identity is already committed"
        )
    if isinstance(effect, ResolvedDirectionalAttackRestriction):
        # Existing effects from this self-linked ability keep their own
        # durations while reading the latest choice for the source incarnation.
        journal[:] = [
            replace(current, direction=effect.direction)
            if (isinstance(current, ResolvedDirectionalAttackRestriction)
                and (current.source_id, current.source_logical_object_id)
                    == (effect.source_id, effect.source_logical_object_id))
            else current
            for current in journal
        ]
    journal.append(effect)
    return effect


def consume_continuous_effects(state: Any, effect_ids: Sequence[str]) -> int:
    """Consume a validated exact subset through the canonical journal owner."""
    if (not isinstance(effect_ids,(tuple,list)) or any(type(v) is not str or not v for v in effect_ids)
            or len(effect_ids)!=len(set(effect_ids))):
        raise ContinuousEffectStateError('Consumed effect identities must be unique nonempty strings')
    if not effect_ids:return 0
    journal=state.continuous_effects
    if journal is None or not set(effect_ids)<={effect.effect_id for effect in journal}:
        raise ContinuousEffectStateError('Consumed effect identity is unavailable')
    journal[:]=[effect for effect in journal if effect.effect_id not in effect_ids]
    return len(effect_ids)


def _require_expiry_player(state: Any, player: str | None) -> None:
    if player is not None and (player not in state.players or not state.players[player].in_game):
        raise ContinuousEffectStateError("A new next-turn effect requires its live resolving controller")


def _resolution_duration(state: Any, duration: ContinuousEffectDuration, expiry_player: str | None) -> ContinuousEffectDuration:
    if expiry_player is None:
        return duration
    if duration is not ContinuousEffectDuration.UNTIL_END_OF_TURN or state.continuous_effects is None:
        raise ContinuousEffectStateError("Next-turn expiry requires the resolution effect journal")
    _require_expiry_player(state, expiry_player)
    return ContinuousEffectDuration.UNTIL_NEXT_TURN


def matching_battlefield_objects(
    host: ContinuousEffectStateHost,
    predicate: ObjectQuerySpec,
) -> tuple[Any, ...]:
    """Snapshot the current CR 611.2c affected set using effective facts."""

    if not isinstance(predicate, ObjectQuerySpec):
        raise ContinuousEffectStateError(
            "Continuous-effect selection requires ObjectQuerySpec"
        )
    if predicate.zones and predicate.zones != ("battlefield",):
        raise ContinuousEffectStateError(
            "Represented resolution-created characteristic effects use the battlefield"
        )
    state = predicate.state_predicate
    needs_modified = state is not None and state.modified is not None
    matches: list[Any] = []
    for seat in host.active_seats:
        for object_id in tuple(
            host.state.players[seat].zones["battlefield"]
        ):
            card = host.state.cards[object_id]
            if card.phased_out and not predicate.include_phased_out:
                continue
            effective = host._effective_card_data(card)
            types, subtypes, supertypes = host._type_parts(
                str(effective.get("type_line") or "")
            )
            row = object_query_result(
                card,
                effective,
                type_parts=(types, subtypes, supertypes),
                known_to_actor=True,
                attached_to_ref=(
                    host.state.cards[card.attached_to].ref
                    if card.attached_to in host.state.cards
                    else None
                ),
                # CR 700.9. Resolve equipment and controller-relative Auras
                # through the same live attachment owner as targeting.
                modified=host._attachment_public_state(card)[2] if needs_modified else None,
                entered_this_turn=(
                    predicate.state_predicate is not None and predicate.state_predicate.entered_this_turn
                    and host.state.turn_sequence > 0
                    and card.entered_battlefield_turn_sequence == host.state.turn_sequence
                ),
            )
            if object_matches_query(row, predicate):
                matches.append(card)
    return tuple(matches)


def _characteristic_effect_timing(host, effect, *, actor, source):
    from .resolution_characteristic_model import (
        INDEFINITE_SOURCE_CHARACTERISTIC_VERSIONS, INDEFINITE_TARGET_CREATURE_OVERWRITE_VERSION,
        INDEFINITE_TARGET_SUBTYPE_KEYWORD_VERSION, NEXT_TURN_TARGET_LAND_ANIMATION_VERSION,
    )

    if effect.get("schema_version") in INDEFINITE_SOURCE_CHARACTERISTIC_VERSIONS | {
        INDEFINITE_TARGET_CREATURE_OVERWRITE_VERSION, INDEFINITE_TARGET_SUBTYPE_KEYWORD_VERSION,
    }:
        return ContinuousEffectDuration.ZONE_OBJECT, None, None
    if effect.get("schema_version") == NEXT_TURN_TARGET_LAND_ANIMATION_VERSION:
        return ContinuousEffectDuration.UNTIL_END_OF_TURN, actor, None
    if SOURCE_TAP_EFFECT_FIELD not in effect:
        expiry = actor if NEXT_TURN_EFFECT_FIELD in effect else None
        return ContinuousEffectDuration.UNTIL_END_OF_TURN, expiry, None
    from .control_effects import prepare_tapped_source_duration

    facts = effect.get(RUNTIME_SOURCE_CONTINUITY_FIELD)
    if not isinstance(facts, Mapping) or set(facts) != {"history", "resolution_timestamp"}:
        raise ContinuousEffectStateError("Tapped-source effect requires authoritative resolution facts")
    timestamp = facts["resolution_timestamp"]
    if type(timestamp) is not int or timestamp < 0:
        raise ContinuousEffectStateError("Tapped-source resolution timestamp is malformed")
    raw_history = facts["history"]
    history = SourceContinuitySnapshot.from_dict(raw_history) if raw_history is not None else None
    active = prepare_tapped_source_duration(host.state, source, history, timestamp)
    if active is None:
        return None
    return ContinuousEffectDuration.UNTIL_SOURCE_LEAVES_OR_UNTAPS, None, active


def apply_fixed_resolution_characteristics(
    host: Any, effect: Mapping[str, Any], *, actor: str, reason: str,
) -> list[str]:
    """Commit a versioned fixed result through the existing multi-layer owner."""
    from .resolution_characteristic_model import (
        DerivedResolutionCharacteristicsSpec, RECIPIENT_MANA_VALUE, fixed_resolution_characteristic_instruction,
        FixedResolutionCardTypeAdditionSpec,
        ColoredLandAnimationSpec, IndefiniteTargetArtifactAnimationSpec, IndefiniteTargetLandAnimationSpec,
        NEXT_TURN_TARGET_LAND_ANIMATION_VERSION, LOYALTY_TARGET_LAND_ANIMATION_VERSION,
        CountedTargetLandAnimationSpec, INDEFINITE_TARGET_CREATURE_OVERWRITE_VERSION,
        INDEFINITE_TARGET_SUBTYPE_KEYWORD_VERSION,
    )
    from .target_land_type_model import FixedTargetLandTypeSpec
    from .errors import GameRuleError
    from .rules.granted_land_animation import GrantedLandAnimation, validate_animation_grant
    from .rules.granted_match_protection import GrantedMatchProtection, validate_granted_match_protection

    instruction = {key: value for key, value in effect.items()
                   if key not in {'_runtime_source', RUNTIME_SOURCE_CONTINUITY_FIELD}}
    if instruction.get('card',True) is None:
        # The canonical semantic source/target resolver pins incarnations and
        # clears a stale reference before this instruction reaches its owner.
        instruction['card']='stale-resolved-reference'
        try:
            fixed_resolution_characteristic_instruction(instruction, resolved=True)
        except (TypeError,ValueError,KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        return []
    try:
        spec, selection = fixed_resolution_characteristic_instruction(instruction, resolved=True)
        if isinstance(selection, ObjectQuerySpec):
            from .rules.resolution_characteristic_shapes import fixed_resolution_characteristic_set_is_closed
            if not fixed_resolution_characteristic_set_is_closed(selection):
                raise GameRuleError('Fixed characteristic set query is unavailable')
            affected = matching_battlefield_objects(host,selection)
        else:
            try:
                affected = (host._resolve_object(actor,selection,zones={'battlefield'}),)
            except GameRuleError:
                return []
            if affected[0].phased_out:
                return []
        if isinstance(spec, IndefiniteTargetArtifactAnimationSpec):
            artifact, = affected
            if "creature" in host._effective_type_parts(artifact)[0]:
                return []
        version = effect.get("schema_version")
        if version == INDEFINITE_TARGET_CREATURE_OVERWRITE_VERSION:
            target, = affected
            if not {"artifact", "creature"}.intersection(host._effective_type_parts(target)[0]):
                return []
        if isinstance(spec, ColoredLandAnimationSpec):
            land, = affected
            types, subtypes, supertypes = host._effective_type_parts(land)
            if ("land" not in types
                    or (spec.form == "blue_snow_land" and "snow" not in supertypes)
                    or (spec.form == "black_green_forest" and "forest" not in subtypes)):
                return []
        if (isinstance(spec, (IndefiniteTargetLandAnimationSpec, CountedTargetLandAnimationSpec, GrantedLandAnimation))
                and version != LOYALTY_TARGET_LAND_ANIMATION_VERSION):
            land=affected[0]
            if (land.controller!=actor
                    or 'land' not in host._type_parts(str(host._effective_card_data(land).get('type_line') or ''))[0]):
                raise GameRuleError('Indefinite target land animation requires a current controlled land')
        if effect.get("schema_version") == NEXT_TURN_TARGET_LAND_ANIMATION_VERSION:
            land, = affected
            if land.controller != actor or "land" not in host._effective_type_parts(land)[0]:
                return []
        source = resolution_effect_source(host, effect, fallback_card=affected[0] if affected else None)
        timing = ((spec.duration, None, None) if isinstance(
            spec, (FixedResolutionCardTypeAdditionSpec, IndefiniteTargetArtifactAnimationSpec,
                   ColoredLandAnimationSpec, IndefiniteTargetLandAnimationSpec, GrantedLandAnimation, GrantedMatchProtection),
        ) else _characteristic_effect_timing(host, effect, actor=actor, source=source))
        if isinstance(spec, GrantedLandAnimation):
            validate_animation_grant(host, spec)
        if isinstance(spec, GrantedMatchProtection):
            validate_granted_match_protection(host, spec, source, affected[0], actor)
        if isinstance(spec, FixedTargetLandTypeSpec):
            land, = affected
            if "land" not in host._effective_type_parts(land)[0]:
                return []
            if spec.controller_relation == "you" and land.controller != actor:
                return []
            if spec.controller_relation == "opponent" and (
                land.controller == actor or land.controller not in host.active_seats
            ):
                return []
            duration = ContinuousEffectDuration(spec.duration)
            history = None
            if duration is ContinuousEffectDuration.UNTIL_SOURCE_LEAVES:
                from .control_effects import prepare_source_presence_duration

                source = ResolutionEffectSource.from_effect(effect)
                history = prepare_source_presence_duration(host.state, source)
                if history is None:
                    return []
            elif duration is ContinuousEffectDuration.UNTIL_SOURCE_BATTLEFIELD_EXIT:
                from .control_effects import source_battlefield_exit_pending

                source = ResolutionEffectSource.from_effect(effect)
                identity = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
                if not source_battlefield_exit_pending(host.state, identity):
                    duration = ContinuousEffectDuration.ZONE_OBJECT
            timing = duration, None, history
        if timing is None:
            return []
        duration, expiry_player, history = timing
        if isinstance(spec, DerivedResolutionCharacteristicsSpec):
            from .public_quantity_reductions import public_mana_value

            amount = (public_mana_value(host._effective_card_data(affected[0], maximum_layer=Layer.COPY))
                      if spec.quantity == RECIPIENT_MANA_VALUE else spec.quantity)
            if spec.quantity == "greatest_owned_commander_mana_value":
                from .dynamic_characteristics import greatest_owned_commander_mana_value

                amount = greatest_owned_commander_mana_value(host, actor)
            spec = spec.materialize(amount)
        if isinstance(spec, CountedTargetLandAnimationSpec):
            from .live_battlefield_quantities import current_live_battlefield_count

            spec = spec.materialize(current_live_battlefield_count(host, actor, spec.quantity))
        components = tuple(ResolutionContinuousComponent(*value) for value in spec.layer_operations())
        if version == INDEFINITE_TARGET_SUBTYPE_KEYWORD_VERSION:
            from .continuous_type_dependencies import CREATURE_SUBTYPE_BATTLEFIELD_QUERY

            type_change, ability_grant = components
            components = (replace(type_change, applies=CREATURE_SUBTYPE_BATTLEFIELD_QUERY), ability_grant)
        create_resolution_continuous_effect_components(
            host, source=source, targets=affected, components=components, duration=duration,
            recipient_query=selection if isinstance(selection, ObjectQuerySpec) else None,
            expires_on_next_turn_of=expiry_player, duration_history=history,
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    refs = [card.ref for card in affected]
    if duration is ContinuousEffectDuration.ZONE_OBJECT:
        duration_label = "for this battlefield incarnation"
    elif duration is ContinuousEffectDuration.UNTIL_SOURCE_LEAVES:
        duration_label = "while the source remains on the battlefield"
    elif duration is ContinuousEffectDuration.UNTIL_SOURCE_BATTLEFIELD_EXIT:
        duration_label = "until the source leaves the battlefield"
    elif duration is ContinuousEffectDuration.UNTIL_RECIPIENT_CONTROLLER_UNTAP:
        duration_label = "until the recipient controller's next untap step"
    elif history is not None:
        duration_label = "until the source untaps or leaves the battlefield"
    else:
        duration_label = "until your next turn" if expiry_player is not None else "until end of turn"
    host._log(actor,'permanent.characteristics',f'Fixed characteristics changed {duration_label}.',
              {'objects':refs,'reason':reason},importance=1,changed_objects=[card.object_id for card in affected])
    return refs


def apply_power_toughness_switch(host, effect, *, actor, reason):
    from .errors import GameRuleError
    from .rules.power_toughness_switch import decode_switch_recipient

    try:
        selection = decode_switch_recipient({key: value for key, value in effect.items()
            if key != "_runtime_source"}, resolved=True)
        if isinstance(selection, ObjectQuerySpec):
            cards = matching_battlefield_objects(host, selection)
        else:
            refs = selection if isinstance(selection, tuple) else (selection,)
            present = []
            for ref in refs:
                try:
                    card = host._resolve_object(actor, ref, zones={"battlefield"})
                except GameRuleError:
                    continue
                if not card.phased_out:
                    present.append(card)
            cards = tuple(present)
        if not cards:
            return []
        create_resolution_continuous_effect_components(
            host, source=resolution_effect_source(host, effect, fallback_card=cards[0]), targets=cards,
            recipient_query=selection if isinstance(selection, ObjectQuerySpec) else None,
            components=(ResolutionContinuousComponent(Layer.POWER_TOUGHNESS, "7d",
                (ContinuousOperation("switch_power_toughness"),)),),
        )
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    refs = [card.ref for card in cards]
    host._log(actor, "permanent.characteristics", "Switched power and toughness until end of turn.",
        {"objects": refs, "reason": reason}, importance=1, changed_objects=[card.object_id for card in cards])
    return refs


def apply_target_characteristics(host,effect,*,actor,reason):
    from .rules.target_characteristic_sets import decode_target_characteristics
    from .errors import GameRuleError
    instruction={k:v for k,v in effect.items() if k not in {'_runtime_source', RUNTIME_SOURCE_CONTINUITY_FIELD}}
    try:keywords=decode_target_characteristics(instruction,allow_zero_result=True)
    except (ValueError,TypeError,KeyError) as exc:raise GameRuleError(str(exc)) from exc
    refs=instruction['cards']
    if not isinstance(refs,(list,tuple)) or any(type(r) is not str or not r for r in refs) or len(set(refs))!=len(refs) or len(refs)>instruction['maximum_targets']:
        raise GameRuleError('Target characteristic references are malformed')
    selected = {ref: host._resolve_object(actor, ref, zones={"battlefield"}) for ref in refs}
    refs = tuple(ref for ref, card in selected.items() if not card.phased_out)
    if selected and not refs:
        return ()
    cards = tuple(selected[ref] for ref in refs)
    try:
        source = resolution_effect_source(host, effect, fallback_card=cards[0] if cards else None)
        timing = _characteristic_effect_timing(host, effect, actor=actor, source=source)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if timing is None:
        return ()
    duration, expiry_player, history = timing
    components=[]
    if keywords:components.append(ResolutionContinuousComponent(Layer.ABILITY,'6',tuple(ContinuousOperation('add_ability',k) for k in keywords)))
    if instruction['power'] or instruction['toughness'] or not keywords:
        components.append(ResolutionContinuousComponent(Layer.POWER_TOUGHNESS,'7c',(ContinuousOperation('modify_power_toughness',(instruction['power'],instruction['toughness'])),)))
    create_resolution_continuous_effect_components(host, source=source,
        targets=cards, components=tuple(components), duration=duration,
        expires_on_next_turn_of=expiry_player, duration_history=history)
    host._log(actor,'permanent.target_characteristics',reason,{'objects':list(refs),'reason':reason},importance=1,changed_objects=[c.object_id for c in cards])
    return tuple(refs)


def apply_fixed_target_color(host, effect, *, actor, reason):
    from .errors import GameRuleError

    try:
        reference, colors, duration = decode_fixed_target_color(effect, materialized=True)
        source = ResolutionEffectSource.from_effect(effect)
    except (ValueError, TypeError) as exc:
        raise GameRuleError(str(exc)) from exc
    item = next((candidate for candidate in host.state.stack if candidate.ref == reference), None)
    if item is None:
        card = host._resolve_object(actor, reference, zones={"battlefield"})
        if card.phased_out:
            return None
    else:
        card = host.state.cards.get(item.card_object_id or "")
        if item.kind not in {"spell", "spell_copy"} or card is None or card.zone != "stack":
            raise GameRuleError("Fixed target color requires a current spell or permanent")
    operation = ContinuousOperation("set_colors", colors) if colors else ContinuousOperation("remove_all_colors")
    applied = create_resolution_continuous_effect(host, source=source, targets=(card,),
        layer=Layer.COLOR, sublayer="5", operations=(operation,), duration=duration,
        zones=FIXED_TARGET_COLOR_ZONES)
    if applied is None:
        raise GameRuleError("Fixed target color requires the continuous-effect journal")
    host._log(actor, "effect.color", f"The color of {reference} changed.",
        {"target": reference, "colors": list(colors), "duration": duration.value},
        changed_objects=[card.object_id], importance=1)
    return applied


@dataclass(frozen=True, slots=True)
class _RecipientSnapshot:
    cards: tuple[Any, ...]
    identities: tuple[ContinuousObjectIdentity, ...]


def _snapshot_recipients(
    host: ContinuousEffectStateHost, targets: Sequence[Any], query: ObjectQuerySpec | None,
) -> _RecipientSnapshot:
    """Lock only present incarnations, including explicit CR 702.26e references.

    A directly supplied target may be a snapshot from before phasing or a
    zone change. Resolve its current incarnation before reading visibility
    or calculating keyword exclusions. A selection query is never a live
    condition on the resulting continuous effect.
    """
    if query is not None and not isinstance(query, ObjectQuerySpec):
        raise ContinuousEffectStateError("Recipient selection requires an object query")
    explicit = None
    if query is not None and query.include_phased_out:
        explicit = set(_locked_recipients(matching_battlefield_objects(host, query)))
    recipients = []
    identities = []
    for identity in _locked_recipients(targets):
        current = host.state.cards.get(identity.object_id)
        if current is None or current.logical_object_id != identity.logical_object_id:
            continue
        if explicit is not None:
            if identity not in explicit:
                continue
        elif current.phased_out:
            continue
        recipients.append(current)
        identities.append(identity)
    return _RecipientSnapshot(tuple(recipients), tuple(identities))


def _locked_recipients(targets: Sequence[Any]) -> tuple[ContinuousObjectIdentity, ...]:
    return tuple(
        ContinuousObjectIdentity(card.object_id, card.logical_object_id)
        for card in targets
    )


@dataclass(frozen=True, slots=True)
class LiveDeclarationComponent:
    restriction: DeclarationRestrictionTemplate
    query: ObjectQuerySpec

    def __post_init__(self) -> None:
        if not isinstance(self.restriction, DeclarationRestrictionTemplate) or not isinstance(self.query, ObjectQuerySpec):
            raise ContinuousEffectStateError("A live restriction requires a typed declaration and query")


def create_resolution_continuous_effect(
    host: ContinuousEffectStateHost,
    *,
    source: ResolutionEffectSource,
    targets: Sequence[Any],
    layer: Layer,
    sublayer: str,
    operations: Sequence[ContinuousOperation],
    duration: ContinuousEffectDuration = (
        ContinuousEffectDuration.UNTIL_END_OF_TURN
    ),
    expires_on_next_turn_of: str | None = None,
    zones: tuple[str, ...] = ("battlefield",),
    required_types: tuple[str, ...] = (),
    recipient_query: ObjectQuerySpec | None = None,
) -> ContinuousEffect | None:
    """Commit one immutable effect whose current affected set is locked."""

    duration = _resolution_duration(host.state, duration, expires_on_next_turn_of)
    journal = host.state.continuous_effects
    if journal is None:
        return None
    snapshot = _snapshot_recipients(host, targets, recipient_query)
    targets, identities = snapshot.cards, snapshot.identities
    if not identities:
        return None
    clock = getattr(host.state, "timestamp_sequence", None)
    if type(clock) is not int or clock < 0:
        raise ContinuousEffectStateError("Continuous-effect timestamp clock is invalid")
    prototype = ContinuousEffect(
        effect_id="resolution-effect:pending",
        source_id=source.object_id or source.stack_ref,
        layer=layer,
        sublayer=sublayer,
        timestamp=clock + 1,
        operations=tuple(operations),
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=duration,
        applies=ObjectQuerySpec(zones=zones, types_all=required_types),
        locked_objects=identities,
        expires_on_next_turn_of=expires_on_next_turn_of,
    )
    prepared, = prepare_resolution_keyword_exclusions(host, targets, (prototype,))
    effect_id = host._next_ref("CE")
    if any(existing.effect_id == effect_id for existing in journal):
        raise ContinuousEffectStateError("Continuous-effect identity is already committed")
    timestamp = host._next_zone_timestamp()
    effect = replace(prepared, effect_id=effect_id, timestamp=timestamp)
    return commit_continuous_effect(host.state, effect)


_ENTRY_TIMESTAMPS = ContextVar("entry_component_timestamps", default=None)


def commit_entry_components(host, additions, reserved):
    """Limit reserved timestamps to the synchronous native entry grouping call."""
    from .entry_results import commit_entry_characteristic_additions

    if not reserved:
        commit_entry_characteristic_additions(host, additions)
        return
    token = _ENTRY_TIMESTAMPS.set((host, reserved))
    try:
        commit_entry_characteristic_additions(host, additions)
        if reserved:
            raise ContinuousEffectStateError("Reserved entry effects lost their intended recipients")
    finally:
        _ENTRY_TIMESTAMPS.reset(token)


def _component_timestamp(host, source, targets, duration):
    active = _ENTRY_TIMESTAMPS.get()
    if active is None or active[0] is not host or duration is not ContinuousEffectDuration.ZONE_OBJECT:
        return host._next_zone_timestamp()
    key = (source, frozenset((card.object_id, card.zone_change_counter) for card in targets))
    stamp = active[1].pop(key, None)
    if stamp is None:
        raise ContinuousEffectStateError("Entry source or recipient incarnation changed during commitment")
    return stamp


def create_resolution_continuous_effect_components(
    host: ContinuousEffectStateHost,
    *,
    source: ResolutionEffectSource,
    targets: Sequence[Any],
    components: Sequence[ResolutionContinuousComponent],
    duration: ContinuousEffectDuration = (
        ContinuousEffectDuration.UNTIL_END_OF_TURN
    ),
    expires_on_next_turn_of: str | None = None,
    duration_history: SourceContinuitySnapshot | None = None,
    live_declaration: LiveDeclarationComponent | None = None,
    recipient_query: ObjectQuerySpec | None = None,
) -> tuple[ContinuousEffect | ResolutionDeclarationRuleEffect, ...]:
    """Commit independently scoped CR 611.2c parts at one timestamp."""

    duration = _resolution_duration(host.state, duration, expires_on_next_turn_of)
    if not isinstance(source, ResolutionEffectSource):
        raise ContinuousEffectStateError(
            "Resolution continuous components require a typed source"
        )
    values = tuple(components)
    if not values or any(
        not isinstance(value, ResolutionContinuousComponent)
        for value in values
    ):
        raise ContinuousEffectStateError(
            "Resolution continuous component sets must be typed and nonempty"
        )
    if len({(value.layer, value.sublayer) for value in values}) != len(values):
        raise ContinuousEffectStateError(
            "Resolution continuous components require unique layer positions"
        )
    if duration is not ContinuousEffectDuration.ZONE_OBJECT and any(value.applies is not None for value in values):
        raise ContinuousEffectStateError("Scoped resolution components require a locked battlefield incarnation")
    snapshot = _snapshot_recipients(host, targets, recipient_query)
    targets, identities = snapshot.cards, snapshot.identities
    source_id = source.object_id or source.stack_ref
    declaration = None
    if live_declaration is not None:
        if (not isinstance(live_declaration, LiveDeclarationComponent)
                or duration_history is not None
                or duration not in (ContinuousEffectDuration.UNTIL_END_OF_TURN, ContinuousEffectDuration.UNTIL_NEXT_TURN)):
            raise ContinuousEffectStateError("Mixed declarations require a shared turn boundary")
        declaration = ResolutionDeclarationRuleEffect(
            effect_id="resolution-component:live", source_id=source_id, timestamp=0,
            restriction=live_declaration.restriction, live_query=live_declaration.query,
            locked_objects=(), duration=duration, expires_on_next_turn_of=expires_on_next_turn_of,
        )
    elif not identities:
        return ()
    duration_source = (
        ContinuousObjectIdentity(source.object_id, source.logical_object_id)
        if duration_history is not None or duration is ContinuousEffectDuration.UNTIL_SOURCE_BATTLEFIELD_EXIT
        else None
    )
    prototypes = tuple(
        ContinuousEffect(
            effect_id=f"resolution-component:{index}",
            source_id=source_id,
            layer=component.layer,
            sublayer=component.sublayer,
            timestamp=0,
            operations=component.operations,
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=duration,
            applies=component.applies or ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=identities,
            expires_on_next_turn_of=expires_on_next_turn_of,
            duration_source=duration_source,
            duration_history=duration_history,
        )
        for index, component in enumerate(values, start=1) if identities
    )
    journal = host.state.continuous_effects
    if journal is None:
        raise ContinuousEffectStateError(
            "Continuous-effect state is unavailable"
        )
    clock = getattr(host.state, "timestamp_sequence", None)
    if type(clock) is not int or clock < 0:
        raise ContinuousEffectStateError("Continuous-effect timestamp clock is invalid")
    active = _ENTRY_TIMESTAMPS.get()
    if active is not None and active[0] is host and duration is ContinuousEffectDuration.ZONE_OBJECT:
        key = (source, frozenset((card.object_id, card.zone_change_counter) for card in targets))
        preview_stamp = active[1].get(key)
        if preview_stamp is None:
            raise ContinuousEffectStateError("Entry source or recipient incarnation changed during commitment")
    else:
        preview_stamp = clock + 1
    preview_effects = tuple(
        replace(prototype, timestamp=preview_stamp)
        for prototype in prototypes
    )
    prepared = prepare_resolution_keyword_exclusions(host, targets, preview_effects)
    base_ref = host._next_ref("CE")
    effects = tuple(
        replace(
            prototype,
            effect_id=f"{base_ref}:{index}",
        )
        for index, prototype in enumerate(prepared, start=1)
    )
    live = () if declaration is None else (
        replace(declaration, effect_id=f"{base_ref}:live"),
    )
    effect_ids = {effect.effect_id for effect in (*effects, *live)}
    if any(current.effect_id in effect_ids for current in journal):
        raise ContinuousEffectStateError(
            "Continuous-effect identity is already committed"
        )
    timestamp = _component_timestamp(host, source, targets, duration)
    committed = tuple(replace(effect, timestamp=timestamp) for effect in (*effects, *live))
    journal.extend(committed)
    return committed


def create_resolution_declaration_rule_effect(
    host: ContinuousEffectStateHost,
    *,
    source: ResolutionEffectSource,
    targets: Sequence[Any],
    restriction: DeclarationRestrictionTemplate | DeclarationRequirementTemplate | DefenderAttackPermission,
    duration: ContinuousEffectDuration = (
        ContinuousEffectDuration.UNTIL_END_OF_TURN
    ),
    live_query: ObjectQuerySpec | None = None,
    expires_on_next_turn_of: str | None = None,
    forbid_activations: bool = False,
    block_opponents_of: str | None = None,
    controlled_source=None,
) -> ResolutionDeclarationRuleEffect | None:
    """Commit a declaration rule with locked recipients or one live query."""

    duration = _resolution_duration(host.state, duration, expires_on_next_turn_of)
    journal = host.state.continuous_effects
    if journal is None:
        return None
    identities = _locked_recipients(targets)
    if not identities and live_query is None:
        return None
    effect = ResolutionDeclarationRuleEffect(
        effect_id=host._next_ref("DR"),
        source_id=source.object_id or source.stack_ref,
        timestamp=host._next_zone_timestamp(),
        restriction=restriction,
        duration=duration,
        locked_objects=identities,
        live_query=live_query,
        expires_on_next_turn_of=expires_on_next_turn_of,
        forbid_activations=forbid_activations,
        block_opponents_of=block_opponents_of, controlled_source=controlled_source,
    )
    committed = commit_continuous_effect(host.state, effect)
    if not isinstance(committed, ResolutionDeclarationRuleEffect):
        raise ContinuousEffectStateError(
            "Declaration-rule commit returned the wrong effect type"
        )
    return committed


def _native_locked_effects(journal, identity, *, copy_only=False):
    if type(journal) not in (list, tuple):
        return None
    cache = getattr(_locked_effect_reads, "cache", None)
    if cache is None or not same_ordered_objects(journal, cache[0]):
        effects = tuple(journal)
        if any(isinstance(effect, ContinuousEffect) and type(effect) is not ContinuousEffect for effect in effects):
            return None
        try:
            index = _quorune_rules_native.LockedEffects([
                [(lock.object_id, lock.logical_object_id) for lock in effect.locked_objects]
                if type(effect) is ContinuousEffect else []
                for effect in effects
            ])
        except (TypeError, UnicodeError):
            return None
        cache = (effects, index)
        _locked_effect_reads.cache = cache
    effects, index = cache
    if (type(index) is _LOCKED_EFFECT_INDEX
            and _LOCKED_EFFECT_STOCK_READ and _EFFECT_DURATION_SLOTS is not None
            and _LOCKED_EFFECT_METHODS.get("lookup") is _LOCKED_EFFECT_LOOKUP
            and _LOCKED_EFFECT_METHODS.get("lookup_with_stock_duration_slots") is _LOCKED_EFFECT_STOCK_LOOKUP
            and "__getattribute__" not in _LOCKED_EFFECT_METHODS
            and "__getattr__" not in _LOCKED_EFFECT_METHODS):
        projected = _LOCKED_EFFECT_STOCK_LOOKUP(
            index, effects, identity.object_id, identity.logical_object_id,
            ContinuousEffect, _EFFECT_DURATION_SLOTS, Layer.COPY if copy_only else None,
        )
        if projected is not None:
            return projected
    try:
        return (effects[position] for position in index.lookup(identity.object_id, identity.logical_object_id))
    except (TypeError, UnicodeError):
        return None


def active_resolution_effects(
    state: Any, card: Any, *, copy_only: bool = False,
) -> tuple[ContinuousEffect, ...]:
    """Read this incarnation's active effects, optionally projecting the copy layer."""
    journal = state.continuous_effects
    if not journal:
        return ()
    identity = ContinuousObjectIdentity(
        object_id=card.object_id,
        logical_object_id=card.logical_object_id,
    )
    candidates = _native_locked_effects(journal, identity, copy_only=copy_only)
    if type(candidates) is tuple:
        return candidates
    if candidates is None:
        candidates = (
            effect for effect in journal
            if isinstance(effect, ContinuousEffect) and identity in effect.locked_objects
        )
    from .control_effects import characteristic_source_duration_is_current
    active = tuple(
        effect
        for effect in candidates
        if (effect.duration_source is None or effect.layer is Layer.CONTROL
             or characteristic_source_duration_is_current(
                 state, effect.duration_source, effect.duration_history, effect.duration,
             ))
        and (effect.attachment_duration is None
            or effect.attachment_duration.is_current(state.cards))
    )
    if copy_only:
        # A duration callback on any layer can affect this read or raise.
        return tuple(effect for effect in active if effect.layer == Layer.COPY)
    return active


_PAID_HASTE_ZONES = ("battlefield", "stack")
_PAID_HASTE_OPERATIONS = (ContinuousOperation("add_ability", "Haste"),)
PENDING_NEXT_SPELL_EFFECTS_WINDOW = "pending_next_spell_effects"
PENDING_NEXT_SPELL_EFFECT_KIND = "pending_next_spell_characteristic"
_PENDING_NEXT_SPELL_DURATIONS = frozenset({
    ContinuousEffectDuration.UNTIL_END_OF_TURN,
    ContinuousEffectDuration.UNTIL_NEXT_TURN,
    ContinuousEffectDuration.UNTIL_END_OF_NEXT_TURN,
    ContinuousEffectDuration.ZONE_OBJECT,
})


@dataclass(frozen=True, slots=True)
class PendingNextSpellEffect:
    """Typed CR 611.2f pending continuous modification for a player's next matching spell."""

    effect_id: str
    source_id: str
    timestamp: int
    controller: str
    spell_query: ObjectQuerySpec
    components: tuple[ResolutionContinuousComponent, ...]
    duration: ContinuousEffectDuration = ContinuousEffectDuration.UNTIL_END_OF_TURN
    created_turn_sequence: int = 0
    consume_on_match: bool = True
    carry_to_permanent: bool = True
    expires_on_next_turn_of: str | None = None
    schema_version: int = 1

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.effect_id, self.source_id, self.controller)):
            raise ContinuousEffectStateError("Pending next-spell effects require nonempty string identities")
        if type(self.timestamp) is not int or self.timestamp < 0:
            raise ContinuousEffectStateError("Pending next-spell timestamp must be a nonnegative integer")
        if type(self.created_turn_sequence) is not int or self.created_turn_sequence < 0:
            raise ContinuousEffectStateError("Pending next-spell turn sequence must be a nonnegative integer")
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ContinuousEffectStateError("Unsupported pending next-spell schema version")
        if not isinstance(self.spell_query, ObjectQuerySpec):
            raise ContinuousEffectStateError("Pending next-spell effect requires an ObjectQuerySpec")
        try:
            components = tuple(self.components)
            duration = ContinuousEffectDuration(self.duration)
        except (TypeError, ValueError) as exc:
            raise ContinuousEffectStateError("Pending next-spell effect requires typed components and duration") from exc
        if not components or any(not isinstance(c, ResolutionContinuousComponent) for c in components):
            raise ContinuousEffectStateError("Pending next-spell effect requires nonempty ResolutionContinuousComponents")
        if len({(c.layer, c.sublayer) for c in components}) != len(components):
            raise ContinuousEffectStateError("Pending next-spell components require unique layer positions")
        if duration not in _PENDING_NEXT_SPELL_DURATIONS:
            raise ContinuousEffectStateError(f"Unsupported pending next-spell duration: {duration.value}")
        if type(self.consume_on_match) is not bool or type(self.carry_to_permanent) is not bool:
            raise ContinuousEffectStateError("Pending next-spell flags must be booleans")
        if self.expires_on_next_turn_of is not None and (
            type(self.expires_on_next_turn_of) is not str or not self.expires_on_next_turn_of
        ):
            raise ContinuousEffectStateError("Pending next-spell expiry player must be a nonempty string or null")
        if duration in {ContinuousEffectDuration.UNTIL_NEXT_TURN, ContinuousEffectDuration.UNTIL_END_OF_NEXT_TURN}:
            if self.expires_on_next_turn_of is None:
                raise ContinuousEffectStateError("Next-turn pending spell effect requires expires_on_next_turn_of")
        elif self.expires_on_next_turn_of is not None:
            raise ContinuousEffectStateError("Only next-turn pending spell effects may set expires_on_next_turn_of")
        object.__setattr__(self, "components", components)
        object.__setattr__(self, "duration", duration)

    def is_active_at(self, turn_sequence: int) -> bool:
        if type(turn_sequence) is not int or turn_sequence < self.created_turn_sequence:
            return False
        if self.duration is ContinuousEffectDuration.UNTIL_END_OF_TURN:
            return self.created_turn_sequence == turn_sequence
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "effect_kind": PENDING_NEXT_SPELL_EFFECT_KIND,
            "schema_version": self.schema_version,
            "effect_id": self.effect_id,
            "source_id": self.source_id,
            "timestamp": self.timestamp,
            "controller": self.controller,
            "spell_query": self.spell_query.to_dict(),
            "components": [
                {
                    "layer": int(c.layer),
                    "sublayer": c.sublayer,
                    "operations": [op.to_dict() for op in c.operations],
                    **({"applies": c.applies.to_dict()} if c.applies is not None else {}),
                }
                for c in self.components
            ],
            "duration": self.duration.value,
            "created_turn_sequence": self.created_turn_sequence,
            "consume_on_match": self.consume_on_match,
            "carry_to_permanent": self.carry_to_permanent,
            "expires_on_next_turn_of": self.expires_on_next_turn_of,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "PendingNextSpellEffect":
        expected = {
            "effect_kind", "schema_version", "effect_id", "source_id", "timestamp", "controller",
            "spell_query", "components", "duration", "created_turn_sequence",
            "consume_on_match", "carry_to_permanent", "expires_on_next_turn_of",
        }
        if not isinstance(raw, Mapping) or set(raw) != expected or raw["effect_kind"] != PENDING_NEXT_SPELL_EFFECT_KIND:
            raise ContinuousEffectStateError("Pending next-spell effect record is malformed")
        raw_components = raw["components"]
        if not isinstance(raw_components, (list, tuple)) or not raw_components:
            raise ContinuousEffectStateError("Pending next-spell components must be a nonempty sequence")
        components = []
        for entry in raw_components:
            if not isinstance(entry, Mapping) or not {"layer", "sublayer", "operations"} <= set(entry):
                raise ContinuousEffectStateError("Pending next-spell component is malformed")
            if set(entry) - {"layer", "sublayer", "operations", "applies"}:
                raise ContinuousEffectStateError("Pending next-spell component has unexpected fields")
            raw_ops = entry["operations"]
            if not isinstance(raw_ops, (list, tuple)) or not raw_ops:
                raise ContinuousEffectStateError("Pending next-spell operations must be nonempty")
            try:
                ops = tuple(ContinuousOperation.from_dict(op) for op in raw_ops)
                applies = ObjectQuerySpec.from_dict(entry["applies"]) if "applies" in entry else None
                components.append(ResolutionContinuousComponent(Layer(entry["layer"]), entry["sublayer"], ops, applies=applies))
            except (TypeError, ValueError, KeyError) as exc:
                raise ContinuousEffectStateError("Pending next-spell component is invalid") from exc
        try:
            query = ObjectQuerySpec.from_dict(raw["spell_query"])
        except (TypeError, ValueError, KeyError) as exc:
            raise ContinuousEffectStateError("Pending next-spell query is invalid") from exc
        return cls(
            effect_id=raw["effect_id"],
            source_id=raw["source_id"],
            timestamp=raw["timestamp"],
            controller=raw["controller"],
            spell_query=query,
            components=tuple(components),
            duration=raw["duration"],
            created_turn_sequence=raw["created_turn_sequence"],
            consume_on_match=raw["consume_on_match"],
            carry_to_permanent=raw["carry_to_permanent"],
            expires_on_next_turn_of=raw["expires_on_next_turn_of"],
            schema_version=raw["schema_version"],
        )


def _read_pending_next_spell_entries(stats: Mapping[str, Any]) -> tuple[PendingNextSpellEffect, ...]:
    if PENDING_NEXT_SPELL_EFFECTS_WINDOW not in stats:
        return ()
    raw = stats[PENDING_NEXT_SPELL_EFFECTS_WINDOW]
    if not isinstance(raw, (list, tuple)):
        raise ContinuousEffectStateError("Pending next-spell window is malformed")
    entries = tuple(PendingNextSpellEffect.from_dict(entry) for entry in raw)
    if len({e.effect_id for e in entries}) != len(entries):
        raise ContinuousEffectStateError("Pending next-spell window contains duplicate effect IDs")
    return entries


def _write_pending_next_spell_entries(stats: dict[str, Any], entries: Sequence[PendingNextSpellEffect]) -> None:
    if entries:
        stats[PENDING_NEXT_SPELL_EFFECTS_WINDOW] = [entry.to_dict() for entry in entries]
    else:
        stats.pop(PENDING_NEXT_SPELL_EFFECTS_WINDOW, None)


def register_pending_next_spell_effect(
    host: ContinuousEffectStateHost,
    effect: PendingNextSpellEffect,
) -> PendingNextSpellEffect:
    """Register one typed CR 611.2f pending modification on its controller."""
    if not isinstance(effect, PendingNextSpellEffect):
        raise ContinuousEffectStateError("Pending next-spell registration requires PendingNextSpellEffect")
    if effect.controller not in host.state.players or not host.state.players[effect.controller].in_game:
        raise ContinuousEffectStateError("Pending next-spell effect requires a live controller")
    _require_expiry_player(host.state, effect.expires_on_next_turn_of)
    stats = host.state.players[effect.controller].stats
    existing = _read_pending_next_spell_entries(stats)
    if any(current.effect_id == effect.effect_id for current in existing):
        raise ContinuousEffectStateError("Pending next-spell effect identity is already registered")
    _write_pending_next_spell_entries(stats, (*existing, effect))
    return effect


def pending_next_spell_effects(state: Any, seat: str) -> tuple[PendingNextSpellEffect, ...]:
    """Return active CR 611.2f pending effects for ``seat`` at the current turn."""
    player = state.players.get(seat)
    if player is None:
        return ()
    entries = _read_pending_next_spell_entries(player.stats)
    turn_sequence = state.turn_sequence
    return tuple(entry for entry in entries if entry.is_active_at(turn_sequence))


def reserve_pending_next_spell_effects(
    host: ContinuousEffectStateHost,
    seat: str,
    card: Any,
    *,
    type_line: str | None = None,
) -> tuple[PendingNextSpellEffect, ...]:
    """Match active CR 611.2f effects against a spell being put on the stack (CR 601.2a)."""
    active = pending_next_spell_effects(host.state, seat)
    if not active:
        return ()
    data = dict(host._effective_card_data(card))
    if type_line is not None:
        data["type_line"] = type_line
    row = object_query_result(
        card,
        data,
        type_parts=host._type_parts(str(data.get("type_line") or "")),
        known_to_actor=True,
        attached_to_ref=None,
    )
    return tuple(
        sorted(
            (effect for effect in active if object_matches_query(row, effect.spell_query)),
            key=lambda effect: (effect.timestamp, effect.effect_id),
        )
    )


def consume_pending_next_spell_effects(
    state: Any,
    seat: str,
    effect_ids: Sequence[str],
) -> int:
    """Consume an exact validated subset of pending CR 611.2f effect IDs."""
    if (
        not isinstance(effect_ids, (tuple, list))
        or any(type(v) is not str or not v for v in effect_ids)
        or len(effect_ids) != len(set(effect_ids))
    ):
        raise ContinuousEffectStateError("Consumed pending spell IDs must be unique nonempty strings")
    if not effect_ids:
        return 0
    stats = state.players[seat].stats
    existing = _read_pending_next_spell_entries(stats)
    available = {entry.effect_id for entry in existing}
    if not set(effect_ids) <= available:
        raise ContinuousEffectStateError("A reserved pending next-spell effect changed before cast completion")
    retained = tuple(entry for entry in existing if entry.effect_id not in effect_ids)
    _write_pending_next_spell_entries(stats, retained)
    return len(effect_ids)


def attach_pending_next_spell_effects(
    host: ContinuousEffectStateHost,
    seat: str,
    card: Any,
    reserved: Sequence[PendingNextSpellEffect],
    *,
    consume: bool = True,
) -> tuple[ContinuousEffect, ...]:
    """Attach reserved CR 611.2f modifications to a spell incarnation on the stack."""
    if not reserved:
        return ()
    if card.zone != "stack":
        raise ContinuousEffectStateError("Pending next-spell effects attach only when the spell is on the stack")
    journal = host.state.continuous_effects
    if journal is None:
        raise ContinuousEffectStateError("Continuous-effect state is unavailable for pending next-spell effects")
    identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    committed: list[ContinuousEffect] = []
    for pending in sorted(reserved, key=lambda effect: (effect.timestamp, effect.effect_id)):
        zones = ("battlefield", "stack") if pending.carry_to_permanent else ("stack",)
        timestamp = host._next_zone_timestamp()
        for index, component in enumerate(pending.components, start=1):
            effect_id = f"{host._next_ref('CE')}:{pending.effect_id}:{index}"
            effect = ContinuousEffect(
                effect_id=effect_id,
                source_id=pending.source_id,
                layer=component.layer,
                sublayer=component.sublayer,
                timestamp=timestamp,
                operations=component.operations,
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=pending.duration,
                applies=ObjectQuerySpec(zones=zones),
                locked_objects=(identity,),
                expires_on_next_turn_of=pending.expires_on_next_turn_of,
            )
            commit_continuous_effect(host.state, effect)
            committed.append(effect)
    if consume:
        to_consume = tuple(pending.effect_id for pending in reserved if pending.consume_on_match)
        consume_pending_next_spell_effects(host.state, seat, to_consume)
    return tuple(committed)


def expire_pending_next_spell_effects(
    state: Any,
    *,
    player: str | None = None,
    departed_turn: bool = False,
) -> int:
    """Prune expired CR 611.2f pending effects from player stats."""
    expired = 0
    for seat_state in state.players.values():
        stats = seat_state.stats
        if PENDING_NEXT_SPELL_EFFECTS_WINDOW not in stats:
            continue
        entries = _read_pending_next_spell_entries(stats)
        if player is None:
            retained = tuple(
                entry for entry in entries
                if entry.duration is not ContinuousEffectDuration.UNTIL_END_OF_TURN
            )
        else:
            retained = tuple(
                entry for entry in entries
                if entry.expires_on_next_turn_of != player
                or (not departed_turn and entry.duration is ContinuousEffectDuration.UNTIL_END_OF_NEXT_TURN)
            )
        if len(retained) != len(entries):
            expired += len(entries) - len(retained)
            _write_pending_next_spell_entries(stats, retained)
    return expired


def commit_paid_mana_haste(host, item, card):
    from .errors import GameRuleError
    from .mana_spend_rules import consume_paid_mana_haste

    try:
        lifetime = consume_paid_mana_haste(host.state.players[item.controller].stats)
    except ValueError as exc:
        raise GameRuleError("Paid haste lifetime is malformed") from exc
    if lifetime is None:
        return
    if item.kind != "spell" or item.card_object_id != card.object_id or card.zone != "stack":
        raise GameRuleError("Paid haste requires its cast spell incarnation")
    source = ResolutionEffectSource(item.ref, card.object_id, card.logical_object_id, card.ref)
    effect = create_resolution_continuous_effect(host, source=source, targets=(card,),
        layer=Layer.ABILITY, sublayer="6", operations=_PAID_HASTE_OPERATIONS,
        duration=ContinuousEffectDuration(lifetime.value), zones=_PAID_HASTE_ZONES)
    if effect is None:
        raise GameRuleError("Paid haste requires the continuous-effect journal")


def _is_paid_mana_haste_effect(effect: ContinuousJournalEffect) -> bool:
    return (isinstance(effect, ContinuousEffect) and effect.origin is ContinuousEffectOrigin.RESOLUTION
            and effect.layer is Layer.ABILITY and effect.operations == _PAID_HASTE_OPERATIONS
            and effect.applies.zones == _PAID_HASTE_ZONES)


def is_fixed_target_color_effect(effect: ContinuousJournalEffect) -> bool:
    return (isinstance(effect, ContinuousEffect) and effect.layer is Layer.COLOR
            and effect.applies is not None and effect.applies.zones == FIXED_TARGET_COLOR_ZONES)


def fixed_target_color_effects(state: Any, card: Any) -> tuple[ContinuousEffect, ...]:
    return tuple(effect for effect in active_resolution_effects(state, card) if is_fixed_target_color_effect(effect))


def _is_stack_resolution_characteristic_effect(effect: ContinuousJournalEffect) -> bool:
    return (
        isinstance(effect, ContinuousEffect)
        and effect.origin is ContinuousEffectOrigin.RESOLUTION
        and effect.layer in {Layer.TYPE, Layer.ABILITY}
        and (
            not effect.applies.zones
            or "battlefield" in effect.applies.zones
        )
        and any(
            op.op in {"add_types", "set_types", "remove_types", "remove_all_abilities"}
            for op in effect.operations
        )
    )


def _is_explicit_stack_resolution_effect(effect: ContinuousJournalEffect) -> bool:
    return (
        isinstance(effect, ContinuousEffect)
        and effect.origin is ContinuousEffectOrigin.RESOLUTION
        and "stack" in effect.applies.zones
    )


def stack_resolution_effects(state: Any, card: Any) -> tuple[ContinuousEffect, ...]:
    from .rules.exile_spell_copy_grant import exile_spell_copy_grant_effect

    return tuple(effect for effect in active_resolution_effects(state, card)
                 if is_fixed_target_color_effect(effect) or _is_paid_mana_haste_effect(effect)
                 or exile_spell_copy_grant_effect(effect)
                 or _is_explicit_stack_resolution_effect(effect)
                 or _is_stack_resolution_characteristic_effect(effect))


def active_resolution_declaration_rule_effects(
    state: Any,
    card: Any,
    *,
    query_row: ObjectQueryResult | None = None,
    entries: Any = None,
) -> tuple[ResolutionDeclarationRuleEffect, ...]:
    """Return rules matching this incarnation or its current public query row."""
    from .control_effects import controlled_declaration_source_is_current

    journal = state.continuous_effects
    if not journal and entries is None:
        return ()
    identity = ContinuousObjectIdentity(
        object_id=card.object_id,
        logical_object_id=card.logical_object_id,
    )
    if entries is None:
        from .maximum_hand_size import collect_game_rule_effects
        entries = collect_game_rule_effects(journal)

    return tuple(
        entry.spec
        for entry in entries
        if entry.kind == "resolution_declaration_rule"
        and controlled_declaration_source_is_current(state, entry.spec.controlled_source)
        and (
            identity in entry.spec.locked_objects
            or entry.spec.live_query is not None
            and query_row is not None
            and object_matches_query(query_row, entry.spec.live_query)
        )
    )


def expire_zone_departure_effects(state: Any, card: Any) -> None:
    from .rules.bounty_counter_death_reward import expire_card_death_reward_grants
    from .rules.exile_spell_copy_grant import exile_spell_copy_grant_effect

    expire_card_death_reward_grants(card)
    journal = state.continuous_effects
    if not journal:
        return
    identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    journal[:] = [effect for effect in journal if not (
        isinstance(effect, (ResolvedLinkedDepartureExile, ResolvedCounterBoundAttackRestriction))
        and effect.subject == identity
        or isinstance(effect, ResolutionDeclarationRuleEffect) and effect.controlled_source is not None
        and (effect.controlled_source.identity == identity or identity in effect.locked_objects)
        or isinstance(effect, ContinuousEffect)
        and effect.duration is ContinuousEffectDuration.UNTIL_SOURCE_BATTLEFIELD_EXIT
        and (effect.duration_source == identity or identity in effect.locked_objects)
        or isinstance(effect, ContinuousEffect)
        and effect.duration is ContinuousEffectDuration.ZONE_OBJECT
        and effect.locked_objects == (identity,)
        or (
            is_fixed_target_color_effect(effect)
            or _is_paid_mana_haste_effect(effect)
            or exile_spell_copy_grant_effect(effect)
            or _is_explicit_stack_resolution_effect(effect)
            or isinstance(effect, ContinuousEffect)
            and effect.duration is ContinuousEffectDuration.UNTIL_RECIPIENT_CONTROLLER_UNTAP
        ) and identity in effect.locked_objects
    )]


def expire_counter_bound_attack_restrictions(state: Any, card: Any, counter_name: str | None = None) -> None:
    """End a duration when its counter or the tracked incarnation ceases to be visible."""
    journal = getattr(state, "continuous_effects", None)
    if not journal:
        return
    identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    retained = [effect for effect in journal if not (
        isinstance(effect, ResolvedCounterBoundAttackRestriction)
        and effect.subject == identity and (counter_name is None or effect.counter_name == counter_name)
    )]
    if len(retained) != len(journal):
        state.continuous_effects = retained
    from .semantic_runtime.combat_triggers_02_runtime import expire_immortal_obligation_on_counter_loss
    expire_immortal_obligation_on_counter_loss(state, card, counter_name)


def expire_end_of_turn_continuous_effects(state: Any) -> int:
    journal = state.continuous_effects
    if journal is None:
        return 0
    retained = [
        effect
        for effect in journal
        if (not effect.expires_at_cleanup(state) if isinstance(effect, (
            ContinuousEffect, ResolvedNextTurnAttackRestriction, ResolvedChosenAttackTurn, ResolvedCastRestriction,
        ))
            else effect.duration is not ContinuousEffectDuration.UNTIL_END_OF_TURN)
    ]
    expired = len(journal) - len(retained)
    journal[:] = retained
    expired += expire_pending_next_spell_effects(state)
    return expired


def next_turn_expiry_players(state: Any) -> frozenset[str]:
    players = {
        player for effect in state.continuous_effects or ()
        if (player := getattr(effect, "expires_on_next_turn_of", None)) is not None
    }
    for seat_state in state.players.values():
        if PENDING_NEXT_SPELL_EFFECTS_WINDOW in seat_state.stats:
            for entry in _read_pending_next_spell_entries(seat_state.stats):
                if entry.expires_on_next_turn_of is not None:
                    players.add(entry.expires_on_next_turn_of)
    return frozenset(players)


def expire_next_turn_continuous_effects(state: Any, player: str, *, departed_turn: bool = False) -> None:
    """End the effects anchored to the first eligible turn of this player."""
    journal = state.continuous_effects
    if journal:
        retained = [
            effect for effect in journal
            if getattr(effect, "expires_on_next_turn_of", None) != player
            or not departed_turn and effect.duration is ContinuousEffectDuration.UNTIL_END_OF_NEXT_TURN
        ]
        if len(retained) != len(journal):
            journal[:] = retained
    expire_pending_next_spell_effects(state, player=player, departed_turn=departed_turn)


def expire_recipient_controller_untap_effects(state: Any, player: str) -> None:
    """End locked effects as the recipient's current controller enters untap."""
    journal = state.continuous_effects
    if not journal:
        return
    retained = []
    for effect in journal:
        if (
            isinstance(effect, ContinuousEffect)
            and effect.duration is ContinuousEffectDuration.UNTIL_RECIPIENT_CONTROLLER_UNTAP
        ):
            identity, = effect.locked_objects
            card = state.cards.get(identity.object_id)
            if (
                card is None
                or card.logical_object_id != identity.logical_object_id
                or card.zone != "battlefield"
                or card.controller == player
            ):
                continue
        retained.append(effect)
    if len(retained) != len(journal):
        journal[:] = retained


def expire_control_change_continuous_effects(state: Any, card: Any) -> int:
    """End identity-pinned effects at the first control-change boundary."""

    journal = state.continuous_effects
    if journal is None:
        return 0
    identity = ContinuousObjectIdentity(
        object_id=card.object_id,
        logical_object_id=card.logical_object_id,
    )
    retained = [
        effect
        for effect in journal
        if not (
            isinstance(effect, ContinuousEffect)
            and effect.duration
            is ContinuousEffectDuration.UNTIL_CONTROL_CHANGE
            and identity in effect.locked_objects
        )
    ]
    expired = len(journal) - len(retained)
    journal[:] = retained
    return expired


__all__ = [
    "ContinuousEffectStateError",
    "PENDING_NEXT_SPELL_EFFECTS_WINDOW",
    "PENDING_NEXT_SPELL_EFFECT_KIND",
    "PendingNextSpellEffect",
    "ResolutionEffectSource",
    "LiveDeclarationComponent",
    "ResolutionContinuousComponent",
    "active_resolution_declaration_rule_effects",
    "active_resolution_effects",
    "attach_pending_next_spell_effects",
    "consume_pending_next_spell_effects",
    "create_resolution_declaration_rule_effect",
    "create_resolution_continuous_effect",
    "create_resolution_continuous_effect_components",
    "expire_control_change_continuous_effects",
    "expire_end_of_turn_continuous_effects",
    "expire_pending_next_spell_effects",
    "matching_battlefield_objects",
    "pending_next_spell_effects",
    "register_pending_next_spell_effect",
    "reserve_pending_next_spell_effects",
    "resolution_effect_source",
]
