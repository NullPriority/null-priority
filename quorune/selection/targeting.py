from __future__ import annotations

from ..target_source import TargetingSource, stack_targeting_source
from ..characteristic_read_frames import characteristic_read_method, memoized_characteristic_read, read_characteristic_field
from ..continuous_effect_state import fixed_target_color_effects

import copy
from dataclasses import fields, replace
from typing import Any, Mapping, Protocol, Sequence

from ..announced_counter_allocation import announce_target_allocations
from ..entry_control_exchange_model import ENTRY_EXCHANGE_TARGET_FIELD
from ..errors import GameRuleError
from ..model import CardInstance, StackItem
from ..native_rules import native as _quorune_rules_native
from ..object_query import exact_numeric_characteristic
from ..object_predicate import (
    ObjectQueryError,
    permanent_state_predicate_matches,
)
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.modal_selection import canonical_modes
from ..semantics import SemanticProgram
from ..target_characteristics import TargetCharacteristicSnapshot
from ..target_history import (
    target_damage_history_matches, target_graveyard_battlefield_arrival_matches, target_player_history_matches,
)
from ..target_predicates import TargetPredicateError, materialize_greatest_power_target_rows, target_predicate_matches
from ..target_protection import TargetProtectionVerdict
from ..target_protection_engine_adapter import target_protection_verdict_for_row
from ..targets import (
    DEFENDING_CONTROLLER_RELATION,
    OPPOSING_CONTROLLER_RELATION,
    TargetGroup,
    TargetPlan,
    available_modes,
    target_plan,
)
from ..util import unique_preserving_order
from .model import (
    SelectionContract,
    SelectionContinuation,
    SelectionModelError,
    decode_selection_continuation,
)
from .target_query import (
    is_face_down_exile,
    stack_target_owner,
    target_identity_matches_snapshot,
    target_snapshot,
)
from .target_validation import (
    CopyTargetValidation, graveyard_target_mana_value, target_choice_requirement, shared_permanent_type_pair_matches, shared_type_pair_candidates,
    optional_player_controlled_target_groups, shared_type_pair_resolution_rejections,
    public_modal_target_schema, single_choice_required_target_candidates,
    target_assignment_meets_requirement, target_mana_value_matches_snapshot, validate_grouped_target_assignment,
)


TARGET_OPERATION_ID = "selection.target.semantic.v1"


def _target_cost_value(host, card, *, spell=None):
    from ..rules.stack_controller_payment_cost import _ReferencedManaCost

    try:
        return _ReferencedManaCost.read(host, card, spell=spell).mana_value()
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc


def _target_group_requires_characteristics(group: TargetGroup) -> bool:
    """Return whether ``group`` requires object characteristics per CR 406.3a."""

    if (
        group.types_any
        or group.types_all
        or group.subtypes_any
        or group.supertypes_any
        or group.keywords_all
        or group.colors_any
        or group.colors_all
        or group.colorless is False
        or (group.color_count_min is not None and group.color_count_min > 0)
        or (group.color_count_equal is not None and group.color_count_equal > 0)
        or (group.mana_value_min is not None and group.mana_value_min > 0)
        or (group.mana_value_equal is not None and group.mana_value_equal != 0)
        or group.land is True
        or group.creature is True
        or group.artifact is True
        or group.enchantment is True
        or group.characteristic_forms_any
        or group.numeric_characteristic is not None
        or group.entry_exchange_target is not None
    ):
        return True
    if not group.predicate:
        return False
    from ..entry_designations import (
        CHOSEN_COLOR_TARGET_PREDICATE,
        CHOSEN_CREATURE_TYPE_TARGET_PREDICATE,
    )
    from ..linked_ability_exile_model import LINKED_EXILE_COPY_TARGET_PREDICATE
    from ..relative_power_target import RELATIVE_POWER_TARGET_PREDICATES

    return group.predicate in {
        "permanent_card",
        "artifact_or_enchantment_or_nonbasic_land",
        "damageable",
        "damageable_other_than_source",
        "player_or_planeswalker",
        "player_or_creature_or_planeswalker",
        CHOSEN_COLOR_TARGET_PREDICATE,
        CHOSEN_CREATURE_TYPE_TARGET_PREDICATE,
        LINKED_EXILE_COPY_TARGET_PREDICATE,
        *RELATIVE_POWER_TARGET_PREDICATES,
    }


def _target_characteristic_row_values(
    data: Mapping[str, Any],
    *,
    card: CardInstance | None,
) -> dict[str, Any]:
    """Project target characteristics through the exact numeric owner."""

    values = TargetCharacteristicSnapshot.from_effective_data(data).row_values()
    if card is not None:
        values["power"] = exact_numeric_characteristic(card, data, "power")
        values["toughness"] = exact_numeric_characteristic(
            card,
            data,
            "toughness",
        )
    return values


class TargetSelectionHost(Protocol):
    """Narrow authoritative facts/callbacks consumed by target selection."""

    state: Any
    active_seats: Sequence[str]
    semantics: Any

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...
    def _combat_damage_target_exists(self, target: str, *, attacker_id: str | None = None) -> bool: ...
    def _type_parts(self, type_line: str) -> tuple[set[str], set[str], set[str]]: ...
    def _increment_optimization(self, seat: str, key: str, amount: int = 1) -> None: ...

    def _attachment_public_state(self, card: CardInstance, *,
        _enforce_static_component_applicability: bool = True) -> tuple[bool, bool, bool]: ...


def _target_group_public_state_matches(
    group: TargetGroup,
    *,
    card: CardInstance | None,
    turn_sequence: int,
    attachment_state: Mapping[str, bool] | None = None,
    combat: Any = None,
) -> bool:
    """Evaluate one target group's typed current public-state predicate."""

    from ..combat_relationship_state import current_attacker

    if group.state_predicate is None:
        return True
    if card is None:
        return False
    try:
        return permanent_state_predicate_matches(
            group.state_predicate,
            counters=card.counters,
            entered_this_turn=(
                card.zone == "battlefield"
                and card.entered_battlefield_turn_sequence > 0
                and card.entered_battlefield_turn_sequence == turn_sequence
            ),
            tapped=card.tapped,
            attacking=current_attacker(combat, card),
            face_down=card.face_down,
            **dict(attachment_state or {}),
        )
    except ObjectQueryError as exc:
        raise GameRuleError(str(exc)) from exc


def _target_group_attachment_state(host, group, card):
    predicate = group.state_predicate
    if (predicate is None or not isinstance(card, CardInstance)
            or all(getattr(predicate, key) is None for key in ('enchanted', 'equipped', 'modified'))):
        return {}
    enchanted, equipped, modified = host._attachment_public_state(card)
    return {'enchanted': enchanted, 'equipped': equipped, 'modified': modified}


def _current_public_target_state_matches(host, group, card, actor):
    from ..rules.aura_attachment_targets import aura_attachment_target_matches

    if group.aura_attachment is not None and not aura_attachment_target_matches(
        host, group.aura_attachment, card, actor=actor,
    ):
        return False
    return _target_group_public_state_matches(
        group, card=card, turn_sequence=host.state.turn_sequence,
        combat=host.state.combat,
        attachment_state=_target_group_attachment_state(host, group, card),
    )


def _current_combat_target_matches(host, group, card, controller, source_ref):
    if group.combat_state is None and group.attacking is None and group.blocking is None:
        return True
    return _target_group_combat_state_matches(
        group, card=card, actor=controller, source_ref=source_ref,
        cards=host.state.cards, combat=host.state.combat, step=host.state.step,
        host=host,
    )


def _target_group_combat_state_matches(
    group: TargetGroup,
    *,
    card: CardInstance | None,
    actor: str,
    source_ref: str | None,
    cards: Mapping[str, CardInstance],
    combat: Any,
    step: str,
    host: TargetSelectionHost,
) -> bool:
    """Evaluate legacy flags and the closed current combat-state predicate."""

    from ..combat_relationship_state import (
        CombatCounts, current_attacker, current_blocker, is_unblocked_attacker_after_declaration,
    )

    attacking = current_attacker(combat, card)
    blocking = current_blocker(combat, card)
    if group.attacking is not None and attacking != group.attacking:
        return False
    if group.blocking is not None and blocking != group.blocking:
        return False
    if group.combat_state == "attacking":
        return attacking
    if group.combat_state == "nonattacking":
        return card is not None and not attacking
    if group.combat_state == "blocking_alone":
        return blocking and CombatCounts.live(combat).blockers == 1
    if group.combat_state == "attacking_actor_alone":
        return (attacking and CombatCounts.live(combat).attacks_player_alone(combat, card, actor)
                and host._combat_damage_target_exists(actor, attacker_id=card.object_id))
    if group.combat_state == "attacking_alone":
        return attacking and CombatCounts.live(combat).attackers == 1
    if group.combat_state in {"attacking_actor", "attacking_actor_or_planeswalker"}:
        if not attacking or not host._combat_damage_target_exists(card.attacking, attacker_id=card.object_id):
            return False
        context = combat.attack_target_context.get(card.object_id)
        if card.attacking == actor:
            # Legacy snapshots omit context. The engine resolved that seat
            # directly above, without inferring it from a permanent's defender.
            return context is None or (
                context.get("kind") == "player" and CombatCounts.live(combat).direct_count(actor) > 0
            )
        return (
            group.combat_state == "attacking_actor_or_planeswalker"
            and context is not None and context.get("kind") == "planeswalker"
            and context.get("defending_player") == actor and bool(context.get("logical_object_id"))
        )
    if group.combat_state == "attacking_or_tapped":
        return attacking or bool(card and card.tapped)
    if group.combat_state == "blocked_attacking":
        return attacking and card.object_id in combat.blockers
    if group.combat_state == "unblocked_attacking":
        return is_unblocked_attacker_after_declaration(combat, card, step=step)
    if group.combat_state == "blocking":
        return blocking
    if group.combat_state == "blocking_or_tapped":
        return blocking or bool(card and card.tapped)
    if group.combat_state == "attacking_or_blocking":
        return attacking or blocking
    if group.combat_state in {"blocking_source", "blocked_by_source", "blocking_or_blocked_by_source", "blocking_equipped_creature"}:
        source = next(
            (
                candidate
                for candidate in cards.values()
                if candidate.ref == source_ref
                and candidate.zone == "battlefield"
                and not candidate.phased_out
            ),
            None,
        )
        if source is None or card is None:
            return False

        def blocks(blocker, attacker):
            return (
                current_attacker(combat, attacker) and current_blocker(combat, blocker)
                and blocker.object_id in combat.blockers.get(attacker.object_id, ())
            )

        if group.combat_state == "blocking_equipped_creature":
            equipped = cards.get(source.attached_to) if source.attached_to else None
            if equipped is None or equipped.zone != "battlefield" or equipped.phased_out:
                return False
            return blocks(card, equipped)

        return ((group.combat_state != "blocked_by_source" and blocks(card, source))
                or (group.combat_state != "blocking_source" and blocks(source, card)))
    return True


def _target_group_object_facts_match(
    group: TargetGroup,
    *,
    card: CardInstance | None,
    history: Any,
    turn_sequence: int,
    actor: str,
    player: str | None,
    source_incarnation: str | None,
) -> bool:
    """Evaluate typed history and object facts outside the main target matcher."""

    history_matches = group.damage_history is None or bool(
        card is not None
        and target_damage_history_matches(
            group.damage_history,
            history=history,
            turn_sequence=turn_sequence,
            actor=actor,
            object_incarnation=card.logical_object_id,
        )
    )
    if group.player_history is not None:
        history_matches = player is not None and target_player_history_matches(
            group.player_history, history=history, turn_sequence=turn_sequence,
            player=player, source_incarnation=source_incarnation,
        )
    return bool(
        history_matches
        and (not group.graveyard_from_battlefield_this_turn or target_graveyard_battlefield_arrival_matches(
            history=history, turn_sequence=turn_sequence, actor=actor, card=card, owner_seat=group.owner_seat,
        ))
        and (
            group.commander is None
            or bool(card and card.is_commander) == group.commander
        )
        and (
            group.token is None
            or bool(card and card.is_token) == group.token
        )
        and (
            group.face_down is None
            or bool(card and card.face_down) == group.face_down
        )
    )


_CANDIDATE_GROUP_FIELDS = tuple(
    field.name for field in fields(TargetGroup) if field.name not in {"resolution_condition", "graveyard_attachment_entry"}
)


def _target_candidate_key(controller, group, source_ref, acting_source):
    if (type(group) is not TargetGroup or group.resolution_condition or group.graveyard_attachment_entry is not None
            or (acting_source is not None and type(acting_source) is not TargetingSource)):
        return None
    key = ("target-candidate-refs", controller, source_ref, acting_source,
           tuple(getattr(group, name) for name in _CANDIDATE_GROUP_FIELDS))
    try:
        hash(key)
    except TypeError:
        return None
    return key


def _planar_target_source(source):
    from ..rules.influence_snapshot import EffectOrigin

    return (isinstance(source, TargetingSource) and source.kind != "spell"
            and EffectOrigin.from_types(tuple(source.card_types or ())) is EffectOrigin.PLANAR)


class TargetSelectionOwnerMixin:
    """Own target advertisement, submission validation, and revalidation."""

    def _target_selection_continuation(
        self,
        *,
        actor: str,
        item: StackItem,
        public_schema: Mapping[str, Any],
        trigger_creation: bool = False,
    ) -> SelectionContinuation:
        return SelectionContinuation(
            contract=SelectionContract.TARGETING,
            operation_id=TARGET_OPERATION_ID,
            actor=actor,
            state_revision=self.state.revision,
            stack_ref=item.ref,
            source_ref=self._stack_source_ref(item),
            visibility="public",
            payload=FrozenMap(
                {
                    "public_schema": dict(public_schema),
                    "trigger_creation": trigger_creation,
                }
            ),
        )

    def _semantic_target_options(
        self,
        controller: str,
        schema: Mapping[str, Any],
        *,
        modes: Sequence[str] = (),
        source_ref: str | None = None,
        acting_source: TargetingSource | None = None,
    ) -> list[str]:
        """Return the candidate-set union for a declarative target plan.

        Candidate sets are intentionally returned rather than target tuples.
        The submitted grouping/count/distinctness constraints are validated by
        the authoritative engine.
        """

        try:
            selected_modes = canonical_modes(
                schema,
                modes,
                require_modes=bool(available_modes(schema)),
            )
            plan = target_plan(
                schema,
                selected_modes,
                require_modes=bool(available_modes(schema)),
            )
        except ValueError:
            return []
        options: list[str] = []
        for group in plan.groups:
            options.extend(
                self._target_candidates(
                    controller,
                    group,
                    source_ref=source_ref,
                    acting_source=acting_source,
                )
            )
        return unique_preserving_order(options)

    @staticmethod
    def _relation_matches(
        value: str | None,
        controller: str,
        relation: str,
    ) -> bool:
        if relation == "any":
            return True
        if relation == "you":
            return value == controller
        return value is not None and value != controller

    def _player_relation_matches(self, seat, controller, relation):
        if relation == "opponent":
            from ..team import TeamLedger

            return TeamLedger.read(self.state).are_opponents(controller, seat)
        return self._relation_matches(seat, controller, relation)

    @characteristic_read_method
    def _stack_ability_source_predicate_fields(self, item, predicate):
        from ..ability_source_information import (
            ABILITY_SOURCE_FILTERS, complete_ability_source_information,
            DIFFERENT_LEGENDARY_NONCOMMANDER_SOURCE_FILTER, ENCHANTMENT_ABILITY_SOURCE_FILTER,
            retains_ability_source_commander_status,
        )

        if predicate not in ABILITY_SOURCE_FILTERS:
            return {}
        needs_legendary = predicate == DIFFERENT_LEGENDARY_NONCOMMANDER_SOURCE_FILTER
        needs_enchantment = predicate == ENCHANTMENT_ABILITY_SOURCE_FILTER
        facts = None
        if (item.kind in {"activated_ability", "triggered_ability"}
                and complete_ability_source_information(self.state)
                and (not needs_enchantment or retains_ability_source_commander_status(self.state))):
            facts = stack_targeting_source(self, item, phased_out_lki=needs_legendary or needs_enchantment)
        fields = {"ability_source_types": facts.card_types if facts is not None else None}
        if predicate == "colorless_ability_source":
            fields["ability_source_colors"] = facts.colors if facts is not None else None
        if needs_legendary and retains_ability_source_commander_status(self.state):
            fields["ability_source_identity"] = facts
        return fields

    def _target_candidate_rows(
        self,
        controller: str,
        group: TargetGroup,
        *,
        planar=False,
        choice_controller=None,
    ) -> list[dict[str, Any]]:
        from ..rules.influence_snapshot import influence_snapshot, in_scope

        ring = influence_snapshot(self.state)
        from ..rules.influence_snapshot import EffectOrigin

        origin = EffectOrigin.PLANAR if planar else EffectOrigin.ORDINARY
        reached = None if ring is None else ring.scope(controller, origin)

        def available(subject):
            if choice_controller is None or ring is None:
                return in_scope(subject, reached)
            from ..rules.influence import ChoiceKind, InfluenceChoice

            # In a nontarget selection the row actor is the chooser.
            return InfluenceChoice(choice_controller, controller, ChoiceKind.OBJECT).authorize(ring, subject)

        rows: list[dict[str, Any]] = []
        if "player" in group.zones:
            for seat in self.active_seats:
                if reached is not None and seat not in reached:
                    continue
                rows.append(
                    {
                        "ref": seat,
                        "zone": "player",
                        "category": "player",
                        "controller": seat,
                        "owner": seat,
                        **TargetCharacteristicSnapshot().row_values(),
                        "card": None,
                    }
                )
        if "stack" in group.zones:
            from ..stack_counter import PRINTED_X_SPELL_TARGET

            from ..target_source import current_spell_card

            for item in self.state.stack:
                if not available(item):
                    continue
                card = current_spell_card(self, item)
                data = self._effective_card_data(card) if card else {}
                if (group.predicate == PRINTED_X_SPELL_TARGET
                        and not _quorune_rules_native.native_printed_x_spell_target(
                            item.kind, str(data.get("mana_cost") or ""),
                        )):
                    continue
                ability_source = self.state.cards.get(
                    item.source_object_id or ""
                )
                source_data = (
                    self._effective_card_data(ability_source)
                    if ability_source is not None
                    else data
                )
                stack_source_types, _, _ = self._type_parts(
                    str(source_data.get("type_line") or "")
                )
                characteristics = _target_characteristic_row_values(data, card=card)
                if item.kind in {"spell", "spell_copy"} and card is not None:
                    characteristics["mana_value"] = _target_cost_value(self, card, spell=item)
                rows.append(
                    {
                        "ref": item.ref,
                        "zone": "stack",
                        "category": (
                            "spell"
                            if item.kind in {"spell", "spell_copy"}
                            else "ability"
                        ),
                        "controller": item.controller,
                        "owner": stack_target_owner(item, card),
                        **characteristics,
                        "card": card,
                        "stack_item": item,
                        "stack_source_types": stack_source_types,
                        **self._stack_ability_source_predicate_fields(item, group.predicate),
                    }
                )
        for zone in (
            "battlefield",
            "graveyard",
            "exile",
            "command",
        ):
            if zone not in group.zones:
                continue
            for seat in self.active_seats:
                for object_id in self.state.players[seat].zones.get(zone, []):
                    card = self.state.cards[object_id]
                    if not available(card):
                        continue
                    if zone == "battlefield" and card.phased_out:
                        continue
                    concealed_exile = is_face_down_exile(card)
                    concealed_non_battlefield = concealed_exile or (
                        card.face_down
                        and controller not in card.known_to
                        and zone != "battlefield"
                    )
                    if concealed_exile:
                        if _target_group_requires_characteristics(group):
                            continue
                        data = {}
                    elif card.face_down and controller not in card.known_to:
                        # A face-down object in a public zone remains a public,
                        # targetable object.  Candidate generation must use only
                        # its public characteristics and never its hidden front.
                        if zone != "battlefield" and _target_group_requires_characteristics(group):
                            continue
                        data = {
                            "type_line": (
                                "Creature" if zone == "battlefield" else ""
                            ),
                            "colors": [],
                            "mana_value": 0,
                        }
                        if zone == "battlefield" and fixed_target_color_effects(self.state, card):
                            data["colors"] = read_characteristic_field(self, card, "colors", [])
                    else:
                        data = self._effective_card_data(card)
                        if "{X}" in str(data.get("mana_cost") or "").upper():
                            data = {**data, "mana_value": _target_cost_value(self, card)}
                    rows.append(
                        {
                            "ref": card.ref,
                            "zone": zone,
                            "category": (
                                "permanent" if zone == "battlefield" else "card"
                            ),
                            "controller": card.controller,
                            "owner": card.owner,
                            **_target_characteristic_row_values(
                                data,
                                card=None if concealed_non_battlefield else card,
                            ),
                            "card": card,
                        }
                    )
        try:
            return materialize_greatest_power_target_rows(self, controller, group, rows)
        except TargetPredicateError as exc:
            raise GameRuleError(str(exc)) from exc

    def _target_row_player_relations_match(self, controller, group, row, acting_source):
        target_controller = str(row.get("controller"))
        if group.controller_relation == "active_player":
            if target_controller != self.state.active_player or target_controller not in self.active_seats:
                return False
        elif group.controller_relation == DEFENDING_CONTROLLER_RELATION:
            if (self.state.phase != "combat" or target_controller == self.state.active_player
                    or target_controller not in self.active_seats):
                return False
        elif group.controller_relation == OPPOSING_CONTROLLER_RELATION:
            if (target_controller not in self.active_seats
                    or not self._player_relation_matches(target_controller, controller, "opponent")):
                return False
        elif not self._relation_matches(target_controller, controller, group.controller_relation):
            return False
        if group.controller_seat is not None and str(row.get("controller")) != group.controller_seat:
            return False
        if group.owner_seat is not None and row.get("owner") != group.owner_seat:
            return False
        if group.graveyard_from_battlefield_this_turn and group.owner_relation == "opponent":
            if group.owner_seat not in self.active_seats or not self._player_relation_matches(
                group.owner_seat, controller, "opponent",
            ):
                return False
        elif group.owner_relation == "spell_owner":
            from ..rules.spell_owner_targets import target_has_spell_owner
            if not target_has_spell_owner(acting_source, row.get("owner"), row.get("category")):
                return False
        elif not self._relation_matches(str(row.get("owner")), controller, group.owner_relation):
            return False
        if row["category"] != "player":
            return True
        if group.excluded_player_seat is not None:
            if group.excluded_player_seat not in self.state.players:
                raise GameRuleError("The original caster seat for this target is unavailable")
            if str(row["ref"]) == group.excluded_player_seat:
                return False
        return self._player_relation_matches(str(row["ref"]), controller, group.player_relation)

    def _target_row_matches(
        self,
        controller: str,
        group: TargetGroup,
        row: Mapping[str, Any],
        *,
        source_ref: str | None,
        acting_source: TargetingSource | None = None,
        prohibitions=None,
        as_target: bool = True,
    ) -> bool:
        ref = str(row["ref"])
        # CR 115.5 applies to the stack object, not another ability of its source.
        if as_target and row.get("zone") == "stack" and ref == source_ref:
            return False
        if (group.source_exclusion or group.another) and ref == source_ref:
            return False
        card = row.get("card")
        if group.exclude_source_incarnation:
            if acting_source is None or acting_source.logical_object_id is None:
                raise GameRuleError("Other-target legality requires the original source incarnation")
            if isinstance(card, CardInstance) and card.logical_object_id == acting_source.logical_object_id:
                return False
        if (
            row.get("category") == "card"
            and isinstance(card, CardInstance)
            and not card.is_card_object
        ):
            # CR 111.6/707.10: tokens and noncard copies may briefly exist in
            # another zone before the next state check, but are never cards.
            return False
        if as_target and target_protection_verdict_for_row(
            self,
            acting_controller=controller,
            row=row,
            source_ref=source_ref,
            acting_source=acting_source, prohibitions=prohibitions,
        ) is not TargetProtectionVerdict.ALLOWED:
            return False
        if group.categories and str(row["category"]) not in {
            value.casefold() for value in group.categories
        }:
            return False
        if not self._target_row_player_relations_match(controller, group, row, acting_source):
            return False
        characteristics = TargetCharacteristicSnapshot.from_row(row)
        if group.entry_exchange_target is not None and not group.entry_exchange_target.matches(
            controller=row.get("controller"), types=characteristics.types,
        ):
            return False
        if not characteristics.matches(group):
            return False
        types = set(characteristics.types)
        supertypes = set(characteristics.supertypes)
        colors = set(characteristics.colors)
        if group.colors_any and not colors.intersection(group.colors_any):
            return False
        if group.colors_all and not set(group.colors_all).issubset(colors):
            return False
        if group.colors_none and colors.intersection(group.colors_none):
            return False
        if group.colorless is not None and (not colors) != group.colorless:
            return False
        if (
            group.color_count_equal is not None
            and len(colors) != group.color_count_equal
        ):
            return False
        if (
            group.color_count_min is not None
            and len(colors) < group.color_count_min
        ):
            return False
        mana_value = characteristics.mana_value
        if group.mana_value_total_max is not None:
            value = graveyard_target_mana_value(row)
            if group.max_targets == 0 or value is None or value > group.mana_value_total_max:
                return False
        if (
            group.mana_value_equal is not None
            and mana_value != group.mana_value_equal
        ):
            return False
        if (
            group.mana_value_min is not None
            and mana_value < group.mana_value_min
        ):
            return False
        if (
            group.mana_value_max is not None
            and mana_value > group.mana_value_max
        ):
            return False
        card = row.get("card")
        from .attachment_targets import matches_attachment_and_name

        if not matches_attachment_and_name(self, group, card, controller):
            return False
        if not _current_combat_target_matches(self,group,card,controller,source_ref):
            return False
        if group.tapped is not None and (
            bool(card and card.tapped) != group.tapped
        ):
            return False
        if not _current_public_target_state_matches(
            self, group, card if isinstance(card, CardInstance) else None, controller,
        ):
            return False
        if not _target_group_object_facts_match(
            group,
            card=card if isinstance(card, CardInstance) else None,
            history=self.state.turn_history,
            turn_sequence=self.state.turn_sequence,
            actor=controller,
            player=str(row["ref"]) if row["category"] == "player" else None,
            source_incarnation=getattr(acting_source, "logical_object_id", None),
        ):
            return False
        derived = {
            name: name in types
            for name in ("land", "creature", "artifact", "enchantment")
        }
        derived["permanent"] = row["category"] == "permanent"
        try:
            if not target_predicate_matches(
                self, group, row,
                types=types,
                supertypes=supertypes,
                colors=colors,
                derived=derived,
                source_ref=source_ref, controller=controller,
                source_incarnation=getattr(acting_source, "logical_object_id", None),
                source_chosen_creature_type=getattr(acting_source, "chosen_creature_type", None),
                source_chosen_color=getattr(acting_source, "chosen_color", None),
                reserved_graveyard_source_id=getattr(acting_source, "reserved_graveyard_source_id", None),
            ):
                return False
        except TargetPredicateError as exc:
            raise GameRuleError(str(exc)) from exc
        for name in (
            "land",
            "creature",
            "artifact",
            "enchantment",
            "permanent",
        ):
            expected = getattr(group, name)
            if expected is not None and derived[name] != expected:
                return False
        return True

    @characteristic_read_method
    def _target_candidates(
        self,
        controller: str,
        group: TargetGroup,
        *,
        source_ref: str | None = None,
        acting_source: TargetingSource | None = None,
        record_optimization: bool = True,
    ) -> list[str]:
        def read():
            from ..target_restrictions import current_target_prohibitions

            prohibitions = current_target_prohibitions(self)
            return tuple(unique_preserving_order([
                str(row["ref"])
                for row in (self._target_candidate_rows(controller, group, planar=True)
                            if _planar_target_source(acting_source)
                            else self._target_candidate_rows(controller, group))
                if self._target_row_matches(
                    controller, group, row, source_ref=source_ref,
                    acting_source=acting_source, prohibitions=prohibitions,
                )
            ]))

        key = _target_candidate_key(controller, group, source_ref, acting_source)
        refs = read() if key is None else memoized_characteristic_read(self, key, read, immutable=True)
        # Optimization telemetry is part of the v3 checkpoint. Account for each
        # logical target query even when its candidates have already been read.
        if record_optimization:
            self._optimization_stats(controller)["target_candidates_generated"] += len(refs)
        return list(refs)

    def _target_snapshot(self, ref: str) -> dict[str, Any]:
        return target_snapshot(self, ref)

    def _target_identity_matches_snapshot(
        self,
        ref: str,
        snapshot: Mapping[str, Any],
    ) -> bool:
        """Return whether ``ref`` is still the originally selected object."""

        return target_identity_matches_snapshot(self, ref, snapshot)

    def _target_candidate_map(
        self,
        controller: str,
        plan: TargetPlan,
        *,
        source_ref: str | None,
        acting_source: TargetingSource | None = None,
        record_optimization: bool = True,
    ) -> dict[str, list[str]]:
        return {
            group.group_id: self._target_candidates(
                controller,
                group,
                source_ref=source_ref,
                acting_source=acting_source,
                record_optimization=record_optimization,
            )
            for group in plan.groups
        }

    @staticmethod
    def _simple_controller_pair_feasible(plan, candidates, snapshot):
        if (
            type(plan) is not TargetPlan or type(candidates) is not dict
            or len(plan.groups) != 2 or plan.shared_permanent_type_pair is not None
            or len(plan.same_player_groups) != 1
            or not all(type(group) is TargetGroup and group.min_targets == 1 and not (
                group.distinct_controllers or group.distinct_mana_values or group.shared_creature_type or group.same_owner
            ) for group in plan.groups)
        ):
            return None
        first, second = plan.groups
        if first.group_id == second.group_id or set(plan.same_player_groups[0]) != {first.group_id, second.group_id}:
            return None
        left, right = candidates[first.group_id], candidates[second.group_id]
        if type(left) not in (list, tuple) or type(right) not in (list, tuple):
            return None
        distinct = bool(plan.globally_distinct or first.group_id in second.different_from_groups)

        def controller(reference):
            if type(reference) is not str:
                raise TypeError
            value = snapshot(reference).get("controller")
            if value is not None and type(value) is not str:
                raise TypeError
            return value

        try:
            initial_ref = left[0]
            initial_controller = controller(initial_ref)
            right_facts = []
            for reference in right:
                other = controller(reference)
                if other == initial_controller and (not distinct or reference != initial_ref):
                    return True
                right_facts.append((reference, other))
            left_facts = [(reference, controller(reference)) for reference in left[1:]]
            return _quorune_rules_native.same_controller_target_pair(left_facts, right_facts, distinct)
        except (GameRuleError, KeyError, TypeError, UnicodeError):
            return None

    @staticmethod
    def _native_target_assignment(plan, candidates):
        if (
            type(plan) is TargetPlan and plan.globally_distinct is True
            and type(candidates) is dict and not plan.same_player_groups and plan.shared_permanent_type_pair is None
            and len(plan.groups) > 1
            and all(type(group) is TargetGroup and not (
                group.distinct_controllers or group.distinct_mana_values or group.shared_creature_type or group.different_from_groups or group.same_owner
            ) for group in plan.groups)
        ):
            return tuple((group.min_targets, candidates.get(group.group_id, ())) for group in plan.groups)
        return None

    def _target_plan_feasible(
        self,
        plan: TargetPlan,
        candidates: Mapping[str, Sequence[str]],
    ) -> bool:
        for group in plan.groups:
            if len(candidates.get(group.group_id, ())) < group.min_targets:
                return False
        prepared = self._native_target_assignment(plan, candidates)
        if prepared is not None:
            feasible = _quorune_rules_native.target_assignment_feasible(prepared)
            if feasible is not None:
                return feasible
        slots = [
            group
            for group in plan.groups
            for _ in range(group.min_targets)
        ]

        optional_relations = optional_player_controlled_target_groups(plan)
        snapshots = {}

        def snapshot(reference):
            if type(reference) is not str:
                return self._target_snapshot(reference)
            if reference not in snapshots:
                snapshots[reference] = self._target_snapshot(reference)
            return snapshots[reference]

        if plan.same_player_groups:
            linked = TargetSelectionOwnerMixin._simple_controller_pair_feasible(plan, candidates, snapshot)
            if linked is not None:
                return linked

        def choose(
            index: int,
            selected: dict[str, list[str]],
            globally_used: set[str],
        ) -> bool:
            if index >= len(slots):
                for left_group, right_group in plan.same_player_groups:
                    left = selected.get(left_group, [])
                    right = selected.get(right_group, [])
                    if left and not right and (left_group, right_group) in optional_relations:
                        continue
                    if not left or not right:
                        return False
                    if any(
                        snapshot(left_ref).get("controller")
                        != snapshot(right_ref).get(
                            "controller"
                        )
                        for left_ref in left
                        for right_ref in right
                    ):
                        return False
                pair = plan.shared_permanent_type_pair
                return pair is None or shared_permanent_type_pair_matches(
                    self, pair, selected[pair.left][0], selected[pair.right][0],
                )
            group = slots[index]
            for ref in candidates.get(group.group_id, ()):
                own = selected.setdefault(group.group_id, [])
                if group.distinct and not group.allow_reuse and ref in own:
                    continue
                if group.distinct_controllers and any(
                    snapshot(ref).get("controller") == snapshot(other).get("controller") for other in own
                ):
                    continue
                if group.distinct_mana_values:
                    value = graveyard_target_mana_value(snapshot(ref))
                    if value is None or any(
                        value == graveyard_target_mana_value(snapshot(other)) for other in own
                    ):
                        continue
                if group.shared_creature_type and own:
                    from ..shared_creature_type_model import canonical_creature_types

                    def _creature_types(snap):
                        subtypes = snap.get("subtypes")
                        if isinstance(subtypes, (list, tuple, set, frozenset)) and subtypes:
                            return frozenset(canonical_creature_types(subtypes))
                        type_line = str(snap.get("type_line") or "")
                        if "—" in type_line:
                            return frozenset(canonical_creature_types(type_line.split("—", 1)[1].split()))
                        return frozenset()

                    candidate_types = _creature_types(snapshot(ref))
                    if not candidate_types or not all(
                        candidate_types.intersection(_creature_types(snapshot(other))) for other in own
                    ):
                        continue
                if plan.globally_distinct and ref in globally_used:
                    continue
                if any(
                    ref in selected.get(other, ())
                    for other in group.different_from_groups
                ):
                    continue
                if group.same_owner:
                    owner = snapshot(ref).get("owner")
                    if type(owner) is not str or not owner:
                        continue
                    if own and any(
                        snapshot(selected_ref).get("owner")
                        != owner
                        for selected_ref in own
                    ):
                        continue
                own.append(ref)
                added_global = ref not in globally_used
                if added_global:
                    globally_used.add(ref)
                if choose(index + 1, selected, globally_used):
                    return True
                own.pop()
                if added_global:
                    globally_used.remove(ref)
            return False

        return choose(0, {}, set())

    def _public_target_group(self, group: TargetGroup, refs: Sequence[str]) -> dict[str, Any]:
        public = group.public_dict(refs)
        if group.distinct_mana_values:
            values = {ref: graveyard_target_mana_value(self._target_snapshot(ref)) for ref in refs}
            known = {ref: value for ref, value in values.items() if value is not None}
            public.update(legal_refs=list(known), max=min(group.max_targets, len(set(known.values()))))
        if group.mana_value_total_max is not None:
            public["max"] = min(public["max"], len(public["legal_refs"]))
            public["mana_value_budget"] = {
                "maximum": group.mana_value_total_max,
                "values": {ref: graveyard_target_mana_value(self._target_snapshot(ref)) for ref in public["legal_refs"]},
            }
        return public

    def _mode_feasibility_batch(self, options):
        read = getattr(self._target_plan_feasible, "__func__", None)
        if len(options) < 2 or read is not TargetSelectionOwnerMixin._target_plan_feasible:
            return (None,) * len(options)
        inputs = tuple(self._native_target_assignment(plan, candidates) for _, plan, candidates in options)
        if any(row is not None for row in inputs):
            return _quorune_rules_native.target_assignments_feasible(inputs)
        return (None,) * len(options)

    @characteristic_read_method
    def _public_target_schema(
        self,
        controller: str,
        schema: Mapping[str, Any],
        *,
        source_ref: str | None,
        acting_source: TargetingSource | None = None,
        announcing_targets: bool = False,
    ) -> dict[str, Any] | None:
        from ..target_cardinality import bind_any_number_target_schema
        schema = bind_any_number_target_schema(schema,
            len(self.state.cards)+len(self.state.players)+len(self.state.stack))
        flagbearers = frozenset()
        if announcing_targets:
            from ..semantic_runtime.target_requirements import current_flagbearer_target_refs

            flagbearers = current_flagbearer_target_refs(self, controller)
        modes = available_modes(schema)
        if modes:
            maximum_modes = int(schema.get("max_modes", schema.get("mode_count", 1)))
            legal_modes: list[str] = []
            mode_schemas: dict[str, Any] = {}
            options = []
            for mode in modes:
                try:
                    plan = target_plan(schema, [mode], require_modes=False)
                except ValueError:
                    continue
                candidates = self._target_candidate_map(
                    controller,
                    plan,
                    source_ref=source_ref,
                    acting_source=acting_source,
                )
                options.append((mode, plan, candidates))
            native_feasibility = self._mode_feasibility_batch(options)
            for (mode, plan, candidates), feasible in zip(options, native_feasibility, strict=True):
                if feasible is None:
                    feasible = self._target_plan_feasible(plan, candidates)
                if not feasible:
                    continue
                if maximum_modes == 1:
                    candidates = single_choice_required_target_candidates(plan, candidates, flagbearers)
                    requirement = target_choice_requirement(self, plan, candidates, flagbearers)
                else:
                    requirement = None
                legal_modes.append(mode)
                mode_schemas[mode] = {
                    "groups": [
                        self._public_target_group(group, candidates[group.group_id])
                        for group in plan.groups
                    ]
                }
                if requirement is not None:
                    mode_schemas[mode]["target_choice_requirement"] = requirement
            minimum_modes = int(
                schema.get("min_modes", schema.get("mode_count", 1))
            )
            if len(legal_modes) < minimum_modes:
                self._increment_optimization(
                    controller, "illegal_target_actions_prevented"
                )
                self._increment_optimization(
                    controller, "actions_removed_for_mode_target_failure"
                )
                return None
            combined_requirements = []
            if flagbearers and maximum_modes > 1:
                from itertools import combinations

                for size in range(max(1, minimum_modes), min(len(legal_modes), maximum_modes) + 1):
                    for selected_modes in combinations(legal_modes, size):
                        try:
                            plan = target_plan(schema, selected_modes)
                        except ValueError:
                            continue
                        rows = (group for mode in selected_modes for group in mode_schemas[mode]["groups"])
                        candidates = {group.group_id: row["legal_refs"]
                                      for group, row in zip(plan.groups, rows, strict=True)}
                        requirement = target_choice_requirement(self, plan, candidates, flagbearers)
                        if requirement is not None:
                            combined_requirements.append({"modes": list(selected_modes), **requirement})
            return public_modal_target_schema(
                schema, legal_modes, mode_schemas, minimum_modes, maximum_modes, combined_requirements, host=self,
            )
        try:
            plan = target_plan(schema)
        except ValueError:
            return None
        candidates = self._target_candidate_map(
            controller,
            plan,
            source_ref=source_ref,
            acting_source=acting_source,
        )
        if announcing_targets and "activation_opponent_comparison" in schema:
            from ..rules.target_player_sequences import filter_compared_opponents

            filter_compared_opponents(self, controller, schema, candidates)
        if plan.shared_permanent_type_pair is not None:
            candidates = shared_type_pair_candidates(self, plan.shared_permanent_type_pair, candidates)
        if not self._target_plan_feasible(plan, candidates):
            self._increment_optimization(
                controller, "illegal_target_actions_prevented"
            )
            self._increment_optimization(
                controller, "actions_removed_for_no_targets"
            )
            return None
        candidates = single_choice_required_target_candidates(plan, candidates, flagbearers)
        for player_group, permanent_group in optional_player_controlled_target_groups(plan):
            eligible_players = frozenset(candidates[player_group])
            candidates[permanent_group] = [
                ref for ref in candidates[permanent_group]
                if self._target_snapshot(ref).get("controller") in eligible_players
            ]
        result = copy.deepcopy(dict(schema))
        result["groups"] = [
            self._public_target_group(group, candidates[group.group_id])
            for group in plan.groups
        ]
        if len(plan.groups) == 1:
            result["legal_refs"] = list(result["groups"][0]["legal_refs"])
        requirement = target_choice_requirement(self, plan, candidates, flagbearers)
        if requirement is not None:
            result["target_choice_requirement"] = requirement
        return result

    @staticmethod
    def _normalize_target_submission(targets: Any) -> list[Any]:
        """Normalize flat refs or a typed group map for target validation."""

        if targets is None:
            return []
        if isinstance(targets, Mapping):
            normalized: list[dict[str, str]] = []
            for group_id, raw_refs in targets.items():
                if type(group_id) is not str or not group_id:
                    raise GameRuleError("Target group identifiers must be nonempty strings")
                if isinstance(raw_refs, str):
                    refs: Sequence[Any] = [raw_refs]
                elif isinstance(raw_refs, Sequence) and not isinstance(
                    raw_refs,
                    (str, bytes, bytearray),
                ):
                    refs = raw_refs
                else:
                    raise GameRuleError(
                        "Target group values must be a ref or an array of refs"
                    )
                for ref in refs:
                    if type(ref) is not str or not ref:
                        raise GameRuleError(
                            "Target group values must contain only refs"
                        )
                    normalized.append(
                        {
                            "group": group_id,
                            "ref": ref,
                        }
                    )
            return normalized
        if isinstance(targets, Sequence) and not isinstance(
            targets,
            (str, bytes, bytearray),
        ):
            return list(targets)
        raise GameRuleError(
            "Targets must be an array of refs or a group-to-refs object"
        )

    @staticmethod
    def _group_target_submission(
        plan: TargetPlan,
        targets: Sequence[Any],
    ) -> dict[str, list[str]]:
        grouped: dict[str, list[str]] = {
            group.group_id: [] for group in plan.groups
        }
        if not targets and all(group.min_targets == 0 for group in plan.groups):
            return grouped
        if targets and all(isinstance(value, Mapping) for value in targets):
            for value in targets:
                if set(value) not in ({"group", "ref"}, {"group_id", "ref"},
                                      {"group", "target"}, {"group_id", "target"}):
                    raise GameRuleError("Grouped target selection is malformed")
                group_id = value.get("group", value.get("group_id"))
                ref = value.get("ref", value.get("target"))
                if type(group_id) is not str or group_id not in grouped or type(ref) is not str or not ref:
                    raise GameRuleError("Grouped target selection is malformed")
                grouped[group_id].append(ref)
            return grouped
        if any(type(ref) is not str or not ref for ref in targets):
            raise GameRuleError("Flat target selections require nonempty references")
        if len(plan.groups) == 1:
            grouped[plan.groups[0].group_id] = [str(value) for value in targets]
            return grouped
        cursor = 0
        if all(group.min_targets == group.max_targets for group in plan.groups):
            for group in plan.groups:
                grouped[group.group_id] = [
                    str(value)
                    for value in targets[
                        cursor : cursor + group.min_targets
                    ]
                ]
                cursor += group.min_targets
            if cursor == len(targets):
                return grouped
        raise GameRuleError(
            "Multiple variable target groups require "
            "{group, ref} target selections"
        )

    @characteristic_read_method
    def _validate_semantic_targets(
        self,
        controller: str,
        program: SemanticProgram | None,
        targets: Sequence[Any],
        *,
        modes: Sequence[str] = (),
        source_ref: str | None = None,
        acting_source: TargetingSource | None = None,
        target_schema: Mapping[str, Any] | None = None,
        copy_targets: CopyTargetValidation | None = None,
        record_optimization: bool = True,
        announcing_targets: bool = False,
    ) -> tuple[list[str], dict[str, list[str]]]:
        schema = (
            target_schema
            if target_schema is not None
            else program.target_schema
            if program is not None
            else None
        )
        if schema is None:
            if targets or modes:
                if record_optimization:
                    self._increment_optimization(controller, "target_submissions_rejected")
                raise GameRuleError(
                    "This semantic program does not accept targets or modes"
                )
            return [], {}
        from ..target_cardinality import bind_any_number_target_schema
        schema = bind_any_number_target_schema(schema,
            len(self.state.cards)+len(self.state.players)+len(self.state.stack))
        try:
            selected_modes = canonical_modes(
                schema,
                modes,
                require_modes=bool(available_modes(schema)),
            )
            plan = target_plan(
                schema,
                selected_modes,
                require_modes=bool(available_modes(schema)),
            )
            if copy_targets is not None:
                plan = copy_targets.fixed_plan(plan)
            grouped = self._group_target_submission(plan, targets)
            # Only newly elected occurrences need current candidates. Keep
            # the full plan for cardinality, distinctness and relations.
            lookup = plan
            if copy_targets is not None and not announcing_targets:
                lookup = replace(plan, groups=tuple(
                    group for group in plan.groups
                    if len(copy_targets.retained_groups.get(group.group_id, ())) < group.max_targets
                ))
            candidates = self._target_candidate_map(
                controller,
                lookup,
                source_ref=source_ref,
                acting_source=acting_source,
                record_optimization=record_optimization,
            )
            if announcing_targets and "activation_opponent_comparison" in schema:
                from ..rules.target_player_sequences import filter_compared_opponents

                filter_compared_opponents(self, controller, schema, candidates)
            if lookup is not plan:
                for group in plan.groups:
                    if group not in lookup.groups:
                        candidates[group.group_id] = []
            flattened = validate_grouped_target_assignment(
                self, plan, grouped, candidates, copy_targets=copy_targets,
            )
            if announcing_targets and flattened:
                from ..semantic_runtime.target_requirements import current_flagbearer_target_refs

                flagbearers = current_flagbearer_target_refs(self, controller)
                if not target_assignment_meets_requirement(self, plan, candidates, grouped, flagbearers):
                    raise GameRuleError("Choose at least one legal Flagbearer as a target")
            return flattened, grouped
        except (GameRuleError, ValueError) as exc:
            if record_optimization:
                self._increment_optimization(controller, "target_submissions_rejected")
            if isinstance(exc, GameRuleError):
                raise
            raise GameRuleError(str(exc)) from exc

    def _stack_target_schema(
        self,
        item: StackItem,
        program: SemanticProgram | None,
    ) -> Mapping[str, Any] | None:
        if "target_schema_override" in item.context:
            override = item.context["target_schema_override"]
            if not isinstance(override, Mapping):
                raise GameRuleError("Stack target schema override must be a mapping")
            from ..rules.reflexive_triggers import recheck_reflexive_defender

            schema = recheck_reflexive_defender(self, item, dict(override))
        else:
            from ..rules.event_player_targets import bound_event_player_controller_schema
            schema=bound_event_player_controller_schema(program.target_schema,item.context) if program is not None else None
        from ..rules.paid_attack_counter_results import SOURCE_TAP, current_defender_schema
        if program is not None and SOURCE_TAP in program.capability_dependencies:
            try:
                schema = current_defender_schema(self, item, schema)
            except (KeyError, TypeError, ValueError) as exc:
                raise GameRuleError(str(exc)) from exc
        from ..rules.entry_control_exchange import bind_entry_exchange_target_schema
        from ..rules.controlled_destruction_source_counters import bound_creature_role_schema
        from ..rules.announced_x_modal import bind_announced_x_modal_stack_schema

        from ..rules.gift_card_spells import bind_gift_stack_schema

        try:
            schema = bind_gift_stack_schema(program, item, schema)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
        try:
            schema = bind_announced_x_modal_stack_schema(program, item, schema)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        from ..rules.graveyard_attached_return import bind_attached_graveyard_target_schema

        schema = bind_attached_graveyard_target_schema(self, schema, item, program)
        schema = bound_creature_role_schema(schema, item.context, self.seats)
        schema = bind_entry_exchange_target_schema(self, item, program, schema)
        from ..rules.opponent_graveyard_trigger_return import (
            bind_opponent_graveyard_target_schema, validate_opponent_arrival_stack_schema,
        )

        try:
            validate_opponent_arrival_stack_schema(program, item, schema, self.seats)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        schema = bind_opponent_graveyard_target_schema(schema, item.context, self.seats)
        if schema is None:return None
        from ..rules.modal_selection import bind_distinct_turn_trigger_modes
        from ..target_cardinality import bind_any_number_target_schema
        from ..announced_counter_allocation import bind_life_gained_counter_schema

        try:
            schema = bind_life_gained_counter_schema(self, item, program, schema)
        except (TypeError, KeyError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
        schema = bind_distinct_turn_trigger_modes(self.state, item, schema)
        return bind_any_number_target_schema(schema,
            len(self.state.cards)+len(self.state.players)+len(self.state.stack))

    def _stack_source_ref(self, item: StackItem) -> str:
        if (
            item.source_object_id
            and item.source_object_id in self.state.cards
        ):
            return self.state.cards[item.source_object_id].ref
        if (
            item.card_object_id
            and item.card_object_id in self.state.cards
        ):
            return self.state.cards[item.card_object_id].ref
        return item.ref

    def _complete_semantic_target(self, decision: Any) -> None:
        seat = decision.actors[0]
        response = decision.responses[seat]
        raw_continuation = decision.continuation
        legacy = SelectionContinuation(
            contract=SelectionContract.TARGETING,
            operation_id=TARGET_OPERATION_ID,
            actor=seat,
            state_revision=decision.created_revision,
            stack_ref=str(raw_continuation.get("stack_ref") or "") or None,
            visibility="public",
            payload=FrozenMap(
                {
                    "public_schema": {},
                    "trigger_creation": bool(
                        raw_continuation.get("trigger_creation")
                    ),
                }
            ),
        )
        try:
            selection = decode_selection_continuation(
                raw_continuation,
                expected_contract=SelectionContract.TARGETING,
                expected_operation_id=TARGET_OPERATION_ID,
                legacy=legacy,
            )
        except SelectionModelError as exc:
            raise GameRuleError(str(exc)) from exc
        if selection.actor != seat:
            raise GameRuleError("Semantic target actor changed")
        if selection.state_revision != decision.created_revision:
            raise GameRuleError("Semantic target state revision changed")
        if selection.visibility != "public":
            raise GameRuleError("Semantic target visibility changed")
        stack_ref = str(selection.stack_ref or "")
        continuation_payload = thaw_value(selection.payload)
        item = next(
            (candidate for candidate in self.state.stack if candidate.ref == stack_ref),
            None,
        )
        if item is None:
            raise GameRuleError("The targeted semantic object is no longer on the stack")
        program = self.semantics.get(item.semantic_key)
        target_schema = self._stack_target_schema(item, program)
        from ..rules.entry_return_capability_shapes import ARTIFACT_RETURN_VERSION_FIELD

        if (program is not None and any(ARTIFACT_RETURN_VERSION_FIELD in effect for effect in program.effects)
                and set(response) - {"action", "target_schema", "targets", "modes"}):
            raise GameRuleError("The optional return accepts only its announced target selection")
        # A semantic selection is an initial announcement. Explicit changes
        # have separate copy_targets continuations and retained-slot checks.
        if item.targets or item.context.get("targets_chosen_at_creation") or item.context.get("targets_revalidated"):
            raise GameRuleError("Semantic targets have already been announced")
        legality_controller = seat
        from ..attached_defender import is_attacker_choice

        if continuation_payload.get("trigger_creation") and is_attacker_choice(program):
            if seat != item.context.get("player"):
                raise GameRuleError("Only the declaring player chooses this target")
            legality_controller = item.controller
        elif continuation_payload.get("trigger_creation") and target_schema and ENTRY_EXCHANGE_TARGET_FIELD in target_schema:
            from ..trigger_targeting import exchange_choice_actor
            if seat != exchange_choice_actor(self, item, target_schema):
                raise GameRuleError("The entry exchange target belongs to its entrant controller")
            legality_controller = item.controller
        elif seat != item.controller:
            raise GameRuleError("Semantic target controller changed")
        if "selection" in raw_continuation:
            if selection.source_ref != self._stack_source_ref(item):
                raise GameRuleError("Semantic target source identity changed")
            current_public_schema = (
                self._public_target_schema(
                    legality_controller,
                    target_schema,
                    source_ref=(
                        self._stack_source_ref(item)
                        if continuation_payload.get("trigger_creation")
                        else item.ref
                    ),
                    acting_source=stack_targeting_source(self,item),
                )
                if target_schema is not None
                else None
            )
            if current_public_schema != continuation_payload.get(
                "public_schema"
            ):
                raise GameRuleError("Semantic target candidates changed")
        targets = self._normalize_target_submission(
            response.get("targets")
        )
        raw_modes = response.get("modes", [])
        if target_schema and "legal_mode_counts" in target_schema and (
            not isinstance(raw_modes, (list, tuple)) or any(type(mode) is not str for mode in raw_modes)
        ):
            raise GameRuleError("Choose modes using an array of issued mode identifiers")
        modes = [str(value) for value in raw_modes or []]
        validated, grouped = self._validate_semantic_targets(
            legality_controller,
            program,
            targets,
            modes=modes,
            source_ref=self._stack_source_ref(item) if continuation_payload.get('trigger_creation') else item.ref,
            acting_source=stack_targeting_source(self,item),
            target_schema=target_schema,
        )
        if target_schema is None:
            raise GameRuleError("Semantic target schema is no longer available")
        try:
            allocation = announce_target_allocations(
                target_schema, validated, response, trigger_creation=continuation_payload.get("trigger_creation"),
            )
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        item.targets = validated
        item.modes = list(
            canonical_modes(
                target_schema,
                modes,
                require_modes=bool(available_modes(target_schema)),
            )
        )
        item.context["target_groups"] = grouped
        item.context["target_snapshots"] = {
            ref: self._target_snapshot(ref) for ref in validated
        }
        item.context["targets_revalidated"] = False
        item.context.update(allocation)
        if continuation_payload.get("trigger_creation"):
            from ..rules.modal_selection import commit_distinct_turn_trigger_mode
            from ..trigger_targeting import remove_declined_optional_trigger
            commit_distinct_turn_trigger_mode(self, item, target_schema)
            if remove_declined_optional_trigger(self, item, program):
                self._grant_priority(self.state.active_player)
                return
            from ..rules.target_announcements import dispatch_target_announcements
            # This is the initial trigger announcement, with no cast or
            # activation payment phase to collect Ward later (CR 702.21).
            dispatch_target_announcements(self, item, collect_ward=True)
            from ..rules.crime import record_crime_for_stack_placement
            record_crime_for_stack_placement(self,item)
            item.context.pop("trigger_target_selection_pending", None)
            item.context["targets_chosen_at_creation"] = True
            self._grant_priority(self.state.active_player)
        else:
            self._prepare_stack_resolution()

    def _invalidate_changed_target_pair(self, item, plan, announced, grouped, flattened):
        from ..rules.paired_target_controllers import paired_controller_resolution_rejections

        types = shared_type_pair_resolution_rejections(self, plan.shared_permanent_type_pair, grouped)
        controllers = paired_controller_resolution_rejections(
            self, plan, announced, grouped, item.context.get("target_snapshots", {}),
        )
        rejected = dict.fromkeys(types, "shared_permanent_type_changed")
        rejected.update(dict.fromkeys(controllers, "paired_target_controllers_no_longer_distinct"))
        for (group_id, ref), reason in rejected.items():
            group = grouped[group_id]
            group[group.index(ref)] = None
            flattened[flattened.index(ref)] = None
            self._increment_optimization(item.controller, "targets_became_illegal_on_resolution")
            message = (f"{ref} no longer shares the required type for {item.ref}."
                       if reason == "shared_permanent_type_changed"
                       else f"{ref} no longer has a distinct controller for {item.ref}.")
            self._log(
                item.controller, "target.illegal", message,
                {"stack": item.ref, "target": ref, "group": group_id, "reason": reason},
                importance=2,
            )
        return len(rejected)

    @characteristic_read_method
    def _resolution_target_candidates(self, controller, plan, source_ref, acting_source):
        # A closed, single-player domain also supplies the exact historical
        # candidate count. Any wider domain retains general candidate generation.
        if len(plan.groups) == 1:
            group = plan.groups[0]
            if group == TargetGroup(
                group_id=group.group_id, zones=("player",), categories=("player",),
                player_relation=group.player_relation, controller_seat=group.controller_seat,
            ):
                from ..rules.influence_snapshot import EffectOrigin, influence_snapshot

                ring = influence_snapshot(self.state)
                origin = EffectOrigin.PLANAR if _planar_target_source(acting_source) else EffectOrigin.ORDINARY
                reached = None if ring is None else ring.scope(controller, origin)
                eligible = [seat for seat in self.active_seats
                            if (reached is None or seat in reached)
                            and group.controller_seat in (None, seat)
                            and self._player_relation_matches(seat, controller, group.player_relation)]
                if len(eligible) <= 1:
                    from ..target_restrictions import current_target_prohibitions

                    prohibitions = current_target_prohibitions(self)
                    legal = {
                        seat for seat in eligible
                        if self._target_row_matches(
                            controller, group, {
                                "ref": seat, "zone": "player", "category": "player",
                                "controller": seat, "owner": seat, "card": None,
                                **TargetCharacteristicSnapshot().row_values(),
                            },
                            source_ref=source_ref, acting_source=acting_source, prohibitions=prohibitions,
                        )
                    }
                    self._optimization_stats(controller)["target_candidates_generated"] += len(legal)
                    return {group.group_id: legal}
        return self._target_candidate_map(controller, plan, source_ref=source_ref, acting_source=acting_source)

    def _revalidate_resolution_targets(self, item: StackItem) -> bool:
        if item.context.get("targets_revalidated") is True:
            return True
        program = self.semantics.get(item.semantic_key)
        try:
            target_schema = self._stack_target_schema(item, program)
            if target_schema is None:
                if any(item.context.get(key) for key in (
                    "target_groups", "target_groups_current", "target_snapshots",
                )):
                    raise GameRuleError("Announced target history requires a target schema")
                item.context["targets_revalidated"] = True
                return True
            plan = target_plan(
                target_schema,
                item.modes,
                require_modes=bool(available_modes(target_schema)),
            )
            source_ref = self._stack_source_ref(item)
            acting_source = stack_targeting_source(self, item, phased_out_lki=True)
            candidates = self._resolution_target_candidates(item.controller, plan, source_ref, acting_source)
            # The same announcement fixes slots at resolution and on copies.
            from .copy_targets import _groups_for_plan, _announced_snapshot
            grouped, _ = _groups_for_plan(
                self, plan, item.targets, item.context.get("target_groups", {}),
                fix_counts=False,
            )
            history = item.context.get("target_snapshots", {})
            snapshots = {ref: _announced_snapshot(self, history, ref) for ref in item.targets}
        except (ValueError, GameRuleError):
            self._counter_stack_item(
                item.ref,
                reason="target schema invalid at resolution",
                as_rule=True,
                countered_by=item.controller,
            )
            self._grant_priority(self.state.active_player)
            return False
        updated: list[Any] = []
        valid_count = 0
        selected_count = 0
        current_groups: dict[str, list[Any]] = {}
        related_players = {
            permanent_group: next(iter(grouped.get(player_group, ())), None)
            for player_group, permanent_group in optional_player_controlled_target_groups(plan)
        }
        for group in plan.groups:
            # The source ref can be a physical card or the ability's source.
            # Only the resolving item's own stack ref is unconditionally illegal.
            legal = set(candidates[group.group_id]) - {item.ref}
            current: list[Any] = []
            for raw_ref in grouped.get(group.group_id, []):
                selected_count += 1
                ref = raw_ref
                original_snapshot = snapshots[ref]
                identity_matches = ref in legal and self._target_identity_matches_snapshot(ref, original_snapshot)
                from .target_validation import target_controller_matches_snapshot
                # Never inspect current characteristics of a departed or replaced subject.
                matches = identity_matches and target_controller_matches_snapshot(self, group, ref, original_snapshot)
                if matches and group.group_id in related_players:
                    relation_field = "owner" if group.predicate == "target_player_graveyard_cards_v1" else "controller"
                    matches = self._target_snapshot(ref).get(relation_field) == related_players[group.group_id]
                if matches and target_mana_value_matches_snapshot(self, group, ref, original_snapshot):
                    current.append(ref)
                    updated.append(ref)
                    valid_count += 1
                    continue
                current.append(None)
                updated.append(None)
                self._increment_optimization(
                    item.controller,
                    "targets_became_illegal_on_resolution",
                )
                self._log(
                    item.controller,
                    "target.illegal",
                    f"{ref} is no longer a legal target for {item.ref}.",
                    {
                        "stack": item.ref,
                        "target": ref,
                        "group": group.group_id,
                        "reason": (
                            "object_identity_changed"
                            if ref in legal and not identity_matches
                            else "candidate_no_longer_matches"
                        ),
                    },
                    importance=2,
                )
            current_groups[group.group_id] = current
        valid_count -= self._invalidate_changed_target_pair(item, plan, grouped, current_groups, updated)
        item.targets = updated
        item.context["target_groups_current"] = current_groups
        if "target_0" in current_groups and program and program.effects:
            last = program.effects[-1]
            if last.get("op") == "apply_if_public_condition" and last.get("schema_version") == 10:
                from ..kicked_target_model import PREFIX_MANA
                if last["effects"][0].get("amount") == PREFIX_MANA:
                    refs = current_groups["target_0"]
                    ref = refs[0] if refs else None
                    mana = self._target_snapshot(ref)["mana_value"] if ref else 0
                    if mana < 0 or int(mana) != mana:
                        raise ValueError("Invalid revalidated mana value")
                    item.context["kicked_prefix_mana_value"] = int(mana)
        item.context["targets_revalidated"] = True
        if selected_count and valid_count == 0:
            from ..rules.mutate_resolution import mutating_spell_spec
            if mutating_spell_spec(item) is not None:
                self._log(item.controller,'mutate.target.illegal',
                    f'{item.ref} lost its Mutate target and will resolve as a creature.',
                    {'stack':item.ref},importance=2)
                return True
            from ..bestow import BESTOW_CAST_OPTION_ID
            if (
                item.kind in {"spell", "spell_copy"}
                and len(updated) == 1
                and item.context.get("cost_option") == BESTOW_CAST_OPTION_ID
                and item.context.get("cast_option_effects") == [
                    {"op": "bestow_prepare", "aura": "$card", "card": "$target.0"}
                ]
            ):
                self._log(
                    item.controller,
                    "bestow.target.illegal",
                    (
                        f"{item.ref} lost its bestow target and will "
                        "resolve as a creature."
                    ),
                    {"stack": item.ref},
                    importance=2,
                )
                return True
            self._counter_stack_item(
                item.ref,
                reason="all targets illegal on resolution",
                as_rule=True,
                countered_by=item.controller,
            )
            self._grant_priority(self.state.active_player)
            return False
        return True
