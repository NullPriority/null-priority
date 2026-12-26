from __future__ import annotations

from typing import Any, Callable, Mapping

from ..continuous_effect_state import ResolutionEffectSource
from ..damage_modifier_state import CreateTokensPreventionAftermath
from ..damage import DamageError, recipient_snapshot
from ..damage_modifier_state import (
    DamageModifierDuration,
    DamagePreventionScope,
    DamageRedirectionEffect,
    DamageSubject,
    PreventionDamageKind,
    PreventionMode,
    PreventionRecipientKind,
)
from ..damage_prevention_creation import (
    DealDamageAftermathRequest,
    DealDamageTriggerRequest,
    DamagePreventionCreationError,
    DrawCardsTriggerRequest,
    GainLifeAftermathRequest,
    PlaceCountersAftermathRequest,
    PlaceCountersTriggerRequest,
    PreventionShieldCreationRequest,
    PreventionSubjectAllocation,
    PreventionTriggeredAbilityRequest,
    commit_prevention_shield_creation,
    pin_chosen_damage_source,
    plan_prevention_shield_creation,
)
from ..damage_source import REPRESENTED_DAMAGE_SOURCE_ZONES
from ..effect_contracts import effect_family_contract
from ..errors import GameRuleError
from ..object_query import ObjectQueryError, ObjectQuerySpec


OPERATIONS = effect_family_contract("damage-modifiers.v1").operations
_REASON_FIELD = "".join(("rea", "son"))
_LEGACY_SOURCE_PREDICATE_FIELDS = frozenset(
    {
        "source_colors",
        "source_colors_any",
        "source_types",
        "source_subtypes",
        "source_supertypes",
        "source_keywords",
    }
)


def _source_predicate(effect: Mapping[str, Any]) -> ObjectQuerySpec:
    raw = effect.get("source_predicate")
    legacy = _LEGACY_SOURCE_PREDICATE_FIELDS.intersection(effect)
    if raw is not None and legacy:
        raise GameRuleError(
            "Damage modifiers cannot mix canonical and legacy source predicates"
        )
    try:
        if raw is not None:
            return ObjectQuerySpec.from_dict(raw)
        if not legacy:
            return ObjectQuerySpec()
        return ObjectQuerySpec(
            zones=REPRESENTED_DAMAGE_SOURCE_ZONES,
            colors_all=tuple(effect.get("source_colors") or ()),
            colors_any=tuple(effect.get("source_colors_any") or ()),
            types_all=tuple(effect.get("source_types") or ()),
            subtypes_all=tuple(effect.get("source_subtypes") or ()),
            supertypes_all=tuple(effect.get("source_supertypes") or ()),
            keywords_all=tuple(effect.get("source_keywords") or ()),
            known_to_actor=True,
        )
    except ObjectQueryError as exc:
        raise GameRuleError(str(exc)) from exc


_REDIRECTION_METADATA_FIELDS = frozenset(
    {"_runtime_source", "_replacement_selections", "reason"}
)


def _damage_subject(snapshot: Any) -> DamageSubject:
    return DamageSubject(
        ref=snapshot.ref,
        kind=snapshot.kind,
        controller=snapshot.controller,
        object_id=snapshot.object_id,
        logical_object_id=snapshot.logical_object_id,
        owner=snapshot.owner,
    )


def _permanent_damage_subject(card: Any) -> DamageSubject:
    return DamageSubject(
        ref=card.ref,
        kind="permanent",
        controller=card.controller,
        object_id=card.object_id,
        logical_object_id=card.logical_object_id,
        owner=card.owner,
    )


def _redirection_instruction_fields(effect: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in effect.items()
        if key not in _REDIRECTION_METADATA_FIELDS
    }


def _stack_item_by_ref(host: Any, stack_ref: str) -> Any:
    return next((row for row in host.state.stack if row.ref == stack_ref), None)


def _validated_redirection_stack_item(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    allowed_kinds: set[str] | frozenset[str],
    error_message: str,
    require_active_seat: bool = False,
    require_targets_revalidated: bool = False,
    require_source_identity: bool = False,
    required_grantor: str | None = None,
) -> tuple[ResolutionEffectSource, Any]:
    source = ResolutionEffectSource.from_effect(effect)
    item = _stack_item_by_ref(host, source.stack_ref)
    if (
        item is None
        or item.kind not in allowed_kinds
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
        or (require_active_seat and actor not in host.active_seats)
        or (
            require_targets_revalidated
            and item.context.get("targets_revalidated") is not True
        )
        or (
            require_source_identity
            and (
                item.source_object_id != source.object_id
                or item.context.get("source_logical_object_id")
                != source.logical_object_id
            )
        )
        or (
            required_grantor is not None
            and item.context.get("activation_grantor") != required_grantor
        )
    ):
        raise GameRuleError(error_message)
    return source, item


def _trusted_redirection_program(
    host: Any,
    item: Any,
    *,
    dependency_check: Callable[[Any], Any],
    error_message: str,
) -> Any:
    program = host.semantics.get(item.semantic_key)
    if (
        program is None
        or not host.semantic_program_is_current_trusted(program)
        or not dependency_check(program)
    ):
        raise GameRuleError(error_message)
    return program


def _battlefield_source_card(
    host: Any,
    source: ResolutionEffectSource,
) -> Any | None:
    card = host.state.cards.get(source.object_id)
    if (
        card is None
        or card.zone != "battlefield"
        or card.logical_object_id != source.logical_object_id
    ):
        return None
    return card


def _prevention_scope(effect: Mapping[str, Any]) -> DamagePreventionScope:
    from ..rules.target_controller_prevention import VERSION_FIELD,TARGET_FIELD,targeted_prevention_scope
    if {VERSION_FIELD,TARGET_FIELD}.intersection(effect):return targeted_prevention_scope(effect)
    raw = effect.get("scope")
    if raw is None:
        return DamagePreventionScope()
    if not isinstance(raw, Mapping):
        raise GameRuleError("Damage prevention scope must be an object")
    try:
        return DamagePreventionScope.from_dict(raw)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc


def _positive_amount(value: Any, *, field: str) -> int:
    if type(value) is not int or value < 1:
        raise GameRuleError(f"{field} must be a positive integer")
    return value


def _selected_prevention_subjects(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    mode: PreventionMode,
) -> tuple[PreventionSubjectAllocation, ...]:
    amount = effect.get("amount") if mode == PreventionMode.AMOUNT else None
    if mode == PreventionMode.AMOUNT:
        amount = _positive_amount(amount, field="Prevention amount")
    raw_allocations = effect.get("allocations")
    if raw_allocations is not None:
        if mode != PreventionMode.AMOUNT or not isinstance(
            raw_allocations, Mapping
        ):
            raise GameRuleError(
                "Divided prevention requires an amount-shield allocation object"
            )
        if effect.get("subjects") is not None or effect.get("selector") is not None:
            raise GameRuleError(
                "Divided prevention cannot also declare subjects or a selector"
            )
        allocations = tuple(
            PreventionSubjectAllocation(
                str(ref), _positive_amount(value, field="Prevention allocation")
            )
            for ref, value in sorted(raw_allocations.items())
        )
        if not allocations or sum(value.amount or 0 for value in allocations) != amount:
            raise GameRuleError(
                "Divided prevention allocations must equal the resolved amount"
            )
        return allocations

    raw_subjects = effect.get("subjects")
    if raw_subjects is not None:
        if not isinstance(raw_subjects, (list, tuple)) or not raw_subjects:
            raise GameRuleError("Prevention subjects must be a nonempty array")
        refs = tuple(str(ref) for ref in raw_subjects)
        if any(not ref for ref in refs) or len(refs) != len(set(refs)):
            raise GameRuleError(
                "Prevention subjects must be unique nonempty references"
            )
        return tuple(PreventionSubjectAllocation(ref, amount) for ref in refs)

    selector = effect.get("selector")
    if selector is not None:
        from ..prevention_recipient_sets import RECIPIENT_SET_KIND, validate_prevention_recipient_set
        if isinstance(selector, Mapping) and selector.get('kind') == RECIPIENT_SET_KIND:
            validate_prevention_recipient_set(selector)
            if mode is not PreventionMode.AMOUNT:
                raise GameRuleError('Finite recipient selectors require amount shields')
            refs = [seat for seat, player in host.state.players.items() if player.in_game]
            for card in host.state.cards.values():
                if card.zone != 'battlefield' or card.phased_out:
                    continue
                data = host._effective_card_data(card)
                types, _, _ = host._type_parts(str(data.get('type_line') or ''))
                if 'creature' in types:
                    refs.append(card.ref)
            return tuple(PreventionSubjectAllocation(ref, amount) for ref in sorted(set(refs)))
        if not isinstance(selector, Mapping) or set(selector) != {
            "kind",
            "anchor",
            "types_all",
        }:
            raise GameRuleError("The prevention subject selector is malformed")
        if selector["kind"] != "shares_color_with":
            raise GameRuleError("The prevention subject selector is unsupported")
        raw_types = selector["types_all"]
        if not isinstance(raw_types, (list, tuple)) or any(
            not isinstance(value, str) or not value for value in raw_types
        ):
            raise GameRuleError("The prevention subject selector types are malformed")
        anchor = host._resolve_object(
            actor,
            str(selector["anchor"]),
            zones={"battlefield"},
        )
        anchor_data = host._effective_card_data(anchor)
        anchor_colors = {
            str(value).upper() for value in anchor_data.get("colors", ())
        }
        if not anchor_colors:
            return ()
        required_types = {str(value).casefold() for value in raw_types}
        refs: list[str] = []
        for card in host.state.cards.values():
            if card.zone != "battlefield" or card.phased_out:
                continue
            data = host._effective_card_data(card)
            types, _subtypes, _supertypes = host._type_parts(
                str(data.get("type_line") or "")
            )
            colors = {str(value).upper() for value in data.get("colors", ())}
            if required_types.issubset(types) and anchor_colors.intersection(colors):
                refs.append(card.ref)
        return tuple(
            PreventionSubjectAllocation(ref, amount)
            for ref in sorted(set(refs))
        )

    subject_ref = str(effect.get("subject") or actor)
    return (PreventionSubjectAllocation(subject_ref, amount),)


def _prevention_aftermath_requests(
    effect: Mapping[str, Any],
    *,
    actor: str,
) -> tuple[
    GainLifeAftermathRequest
    | PlaceCountersAftermathRequest
    | DealDamageAftermathRequest
    | CreateTokensPreventionAftermath,
    ...,
]:
    raw = effect.get("aftermath")
    if raw is None:
        return ()
    values = raw if isinstance(raw, (list, tuple)) else (raw,)
    result: list[
        GainLifeAftermathRequest
        | PlaceCountersAftermathRequest
        | DealDamageAftermathRequest
        | CreateTokensPreventionAftermath
    ] = []
    for value in values:
        if not isinstance(value, Mapping):
            raise GameRuleError("Prevention aftermath entries must be objects")
        kind = value.get("kind")
        common = {"kind", "per_prevented", "fixed_amount"}
        if kind == "create_tokens":
            from ..rules.prevention_component_shapes import decode_combat_token_aftermath

            result.append(decode_combat_token_aftermath(value))
            continue
        if kind == "gain_life":
            if set(value) != common | {"player"}:
                raise GameRuleError("Prevention life aftermath is malformed")
            result.append(
                GainLifeAftermathRequest(
                    player=str(value["player"]),
                    per_prevented=value["per_prevented"],
                    fixed_amount=value["fixed_amount"],
                )
            )
            continue
        if kind == "place_counters":
            expected = common | {
                "counter_name",
                "placing_player",
                "subject",
            }
            version = value.get("schema_version", 1)
            if type(version) is int and version == 2:
                expected |= {"schema_version"}
            if set(value) != expected:
                raise GameRuleError("Prevention counter aftermath is malformed")
            result.append(
                PlaceCountersAftermathRequest(
                    subject_ref=(
                        str(value["subject"])
                        if value["subject"] is not None
                        else None
                    ),
                    counter_name=str(value["counter_name"]),
                    placing_player=str(value.get("placing_player") or actor),
                    per_prevented=value["per_prevented"],
                    fixed_amount=value["fixed_amount"],
                    schema_version=version,
                )
            )
            continue
        if kind == "deal_damage":
            expected = common | {
                "source",
                "recipient",
                "recipient_kind",
            }
            if set(value) != expected:
                raise GameRuleError("Prevention damage aftermath is malformed")
            recipient = value["recipient"]
            result.append(
                DealDamageAftermathRequest(
                    source_ref=str(value["source"]),
                    recipient_ref=(
                        str(recipient) if recipient is not None else None
                    ),
                    recipient_kind=str(value["recipient_kind"]),
                    per_prevented=value["per_prevented"],
                    fixed_amount=value["fixed_amount"],
                )
            )
            continue
        raise GameRuleError("The prevention aftermath kind is unsupported")
    return tuple(result)


def _prevention_trigger_request(
    effect: Mapping[str, Any],
    *,
    actor: str,
) -> PreventionTriggeredAbilityRequest | None:
    raw = effect.get("triggered_ability")
    if raw is None:
        return None
    if not isinstance(raw, Mapping) or set(raw) != {
        "source",
        "label",
        "results",
        "target_schema",
    }:
        raise GameRuleError("Prevention triggered ability is malformed")
    raw_results = raw["results"]
    target_schema = raw["target_schema"]
    if (
        not isinstance(raw_results, (list, tuple))
        or not raw_results
        or not isinstance(target_schema, Mapping)
    ):
        raise GameRuleError(
            "Prevention triggered-ability results or target schema are malformed"
        )
    results = []
    common = {"kind", "per_prevented", "fixed_amount"}
    for value in raw_results:
        if not isinstance(value, Mapping):
            raise GameRuleError(
                "Prevention triggered-ability results must be objects"
            )
        kind = value.get("kind")
        if kind == "draw_cards":
            if set(value) != common | {"player", "private"}:
                raise GameRuleError(
                    "Prevention triggered-ability draw is malformed"
                )
            results.append(
                DrawCardsTriggerRequest(
                    player=str(value["player"]),
                    per_prevented=value["per_prevented"],
                    fixed_amount=value["fixed_amount"],
                    private=value["private"],
                )
            )
            continue
        if kind == "deal_damage":
            if set(value) != common | {"source", "recipient_kind"}:
                raise GameRuleError(
                    "Prevention triggered-ability damage is malformed"
                )
            results.append(
                DealDamageTriggerRequest(
                    source_ref=str(value["source"]),
                    recipient_kind=str(value["recipient_kind"]),
                    per_prevented=value["per_prevented"],
                    fixed_amount=value["fixed_amount"],
                )
            )
            continue
        if kind == "place_counters":
            if set(value) != common | {
                "subject",
                "counter_name",
                "placing_player",
            }:
                raise GameRuleError(
                    "Prevention triggered-ability counter result is malformed"
                )
            results.append(
                PlaceCountersTriggerRequest(
                    subject_ref=str(value["subject"]),
                    counter_name=str(value["counter_name"]),
                    placing_player=str(value.get("placing_player") or actor),
                    per_prevented=value["per_prevented"],
                    fixed_amount=value["fixed_amount"],
                )
            )
            continue
        raise GameRuleError(
            "The prevention triggered-ability result kind is unsupported"
        )
    return PreventionTriggeredAbilityRequest(
        source_ref=str(raw["source"]),
        label=str(raw["label"]),
        results=tuple(results),
        target_schema=target_schema,
    )


def _bound_prevention_subject_is_unavailable(host, effect, *, actor):
    from ..attached_prevention_model import BOUND_SUBJECT_VERSION, validate_bound_prevention_version
    if BOUND_SUBJECT_VERSION not in effect:return False
    validate_bound_prevention_version(effect[BOUND_SUBJECT_VERSION])
    subject=effect.get('subject')
    if subject is None:return True
    if type(subject) is not str or not subject:
        raise GameRuleError('A bound prevention subject must be an object reference')
    try:bound_subject=recipient_snapshot(host,subject,actor=actor)
    except DamageError:return True
    if bound_subject.kind!='permanent':
        raise GameRuleError('An attached prevention subject must be a permanent')
    return False


def _apply_create_damage_prevention_shield(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> str | list[str]:
    del operation
    try:
        from ..source_prevention import source_prevention_subject_unavailable
        from ..rules.target_controller_prevention import VERSION_FIELD,TARGET_FIELD,targeted_prevention_player_unavailable
        if {VERSION_FIELD,TARGET_FIELD}.intersection(effect) and targeted_prevention_player_unavailable(host,effect):return []
        if source_prevention_subject_unavailable(host, effect, actor=actor):return []
        from ..source_prevention import materialize_source_combat_prevention
        effect=materialize_source_combat_prevention(effect)
        from ..source_prevention import materialize_targeted_source_exclusion
        effect = materialize_targeted_source_exclusion(host, effect, actor=actor)
        from ..designation_prevention import unavailable_designation
        if unavailable_designation(effect.get('scope')):return []
        if _bound_prevention_subject_is_unavailable(host,effect,actor=actor):return []
        from ..damage_modifier_state import SOURCE_NEXT_INSTANCE_BATCH_FIELD, validate_source_next_instance_batch_version

        batch_version = (
            validate_source_next_instance_batch_version(effect[SOURCE_NEXT_INSTANCE_BATCH_FIELD])
            if SOURCE_NEXT_INSTANCE_BATCH_FIELD in effect else None
        )
        mode = PreventionMode(str(effect.get("mode") or "amount"))
        duration = DamageModifierDuration(
            str(effect.get("duration") or "until_end_of_turn")
        )
        if mode == PreventionMode.AMOUNT and effect.get("amount") == 0:
            return []
        request = PreventionShieldCreationRequest(
            source_id=str(effect.get("source") or reason),
            controller=actor,
            mode=mode,
            duration=duration,
            subjects=_selected_prevention_subjects(
                host, effect, actor=actor, mode=mode
            ),
            damage_kind=PreventionDamageKind(
                str(effect.get("damage_kind") or "any")
            ),
            recipient_kind=PreventionRecipientKind(
                str(effect.get("recipient_kind") or "any")
            ),
            scope=_prevention_scope(effect),
            chosen_source_ref=(
                str(effect["chosen_source"])
                if effect.get("chosen_source") is not None
                else None
            ),
            source_predicate=_source_predicate(effect),
            label=str(effect.get("label") or reason),
            application_group_id=(
                str(effect["application_group_id"])
                if effect.get("application_group_id") is not None
                else None
            ),
            aftermath=_prevention_aftermath_requests(effect, actor=actor),
            source_next_instance_batch_version=batch_version,
            triggered_ability=_prevention_trigger_request(
                effect, actor=actor
            ),
        )
        plan = plan_prevention_shield_creation(host, request)
        shields = commit_prevention_shield_creation(host, plan)
    except (DamageError, DamagePreventionCreationError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    for shield in shields:
        host._log(
            actor,
            "damage.prevention.created",
            f"{shield.source_id} created a damage-prevention shield.",
            {
                "shield_id": shield.shield_id,
                "subject": shield.subject.ref,
                "mode": shield.mode.value,
                "remaining": shield.remaining,
                "duration": shield.duration.value,
                _REASON_FIELD: reason,
            },
            importance=2,
            changed_players=[shield.subject.controller],
            changed_objects=(
                [shield.subject.object_id]
                if shield.subject.object_id is not None
                else []
            ),
        )
    ids = [shield.shield_id for shield in shields]
    return ids[0] if len(ids) == 1 else ids


def _apply_create_damage_redirection(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> str | None:
    from ..rules.controller_damage_redirection import REDIRECTION_FIELD, TARGETED
    from ..rules.chosen_damage_redirection import VERSION_FIELD, chosen_damage_redirection_subjects

    del operation
    scope = effect.get(REDIRECTION_FIELD)
    consume = effect.get("consume_on_application", True)
    if type(consume) is not bool:
        raise GameRuleError("Damage redirection consumption must be boolean")
    try:
        from ..rules.ascent_of_the_worthy import (
            CONTROLLED_CREATURES_REDIRECTION_SCOPE,
            REDIRECTION_CREATE_FIELD,
            ascent_redirection_subjects,
        )

        if REDIRECTION_CREATE_FIELD in effect:
            subjects = ascent_redirection_subjects(host, effect, actor=actor)
            if subjects is None:
                return None
            subject, destination, source = subjects
            scope = CONTROLLED_CREATURES_REDIRECTION_SCOPE
        elif REDIRECTION_FIELD in effect:
            from .controller_damage_redirection import controller_damage_redirection_subjects

            subjects = controller_damage_redirection_subjects(host, effect, actor=actor)
            if subjects is None:
                return None
            subject, destination, source = subjects
        elif "grantor_owned_redirect" in effect:
            from .grantor_damage_redirection import grantor_damage_redirection_subjects

            subjects = grantor_damage_redirection_subjects(host, effect, actor=actor)
            if subjects is None:
                return None
            subject, destination = subjects
        elif VERSION_FIELD in effect:
            subjects = chosen_damage_redirection_subjects(host, effect, actor=actor)
            if subjects is None:
                return None
            subject, destination = subjects
        elif "maximum_damage" in effect:
            from .finite_damage_redirection import finite_damage_redirection_subjects

            subjects = finite_damage_redirection_subjects(host, effect, actor=actor)
            if subjects is None:
                return None
            subject, destination = subjects
        else:
            subject = _damage_subject(recipient_snapshot(host, str(effect.get("subject") or actor), actor=actor))
            destination = _damage_subject(recipient_snapshot(host, str(effect.get("destination") or ""), actor=actor))
        redirection = DamageRedirectionEffect(
            redirection_id=host._next_ref("DR"),
            source_id=str(effect.get("source") or reason),
            controller=actor,
            subject=subject,
            destination=destination,
            duration=DamageModifierDuration(
                str(effect.get("duration") or "until_end_of_turn")
            ),
            created_turn_sequence=host.state.turn_sequence,
            chosen_source=pin_chosen_damage_source(
                host,
                source_ref=(
                    str(effect["chosen_source"])
                    if effect.get("chosen_source") is not None
                    else None
                ),
                controller=actor,
                predicate=_source_predicate(effect),
            ),
            consume_on_application=consume,
            label=(f"{reason}: redirect damage to {destination.ref}" if scope is not None
                   else str(effect.get("label") or reason)),
            maximum_damage=effect.get("maximum_damage"),
            controller_scope=scope,
            creature_destination_only="grantor_owned_redirect" in effect,
            chosen_source_scope_version=effect.get(VERSION_FIELD),
        )
        if scope == TARGETED:
            from ..rules.watched_death_counter_draw import schedule_watched_death

            schedule_watched_death(host, source, destination, actor=actor)
    except (DamageError, DamagePreventionCreationError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    host.state.damage_redirections.append(redirection)
    host._log(
        actor,
        "damage.redirection.created",
        f"{redirection.source_id} created a damage-redirection effect.",
        {
            "redirection_id": redirection.redirection_id,
            "subject": redirection.subject.ref,
            "destination": redirection.destination.ref,
            "duration": redirection.duration.value,
            _REASON_FIELD: reason,
        },
        importance=2,
        changed_players=[
            redirection.subject.controller,
            redirection.destination.controller,
        ],
        changed_objects=[
            value
            for value in (
                redirection.subject.object_id,
                redirection.destination.object_id,
            )
            if value is not None
        ],
    )
    return redirection.redirection_id


HANDLERS = {
    "create_damage_prevention_shield": _apply_create_damage_prevention_shield,
    "create_damage_redirection": _apply_create_damage_redirection,
}



__all__ = ["HANDLERS", "OPERATIONS", "apply_effect"]
