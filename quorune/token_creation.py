from __future__ import annotations

from .created_token_cleanup import CreatedTokenCleanupPlan, capture_created_token_cleanup, schedule_created_token_cleanup
from .entry_copy import copiable_oracle_id
from .rules.attacking_card_entry import (
    AttackingEntryRecipient, commit_attacking_entry, merge_attacking_recipients,
)
from .token_creation_events import (
    CommittedTokenCreation, DistributedTokenChoiceRequired, public_replacement_labels, publish_token_creations,
)

import copy
from dataclasses import dataclass, replace
from typing import Any, Iterable, Mapping, Protocol, Sequence, TYPE_CHECKING

from .aura import (
    AuraEntryChoiceRequired,
    AuraEntryOutcome,
    AuraRuleError,
    commit_aura_entry_attachment,
    is_aura_type_line,
    prepare_aura_entry,
)
from .card_overrides import normalize_game_record_v3_runtime_handler
from .model import CardInstance
from .token_creation_identity import (
    TokenCreationError, token_copy_snapshot, _token_catalog_record, _preview_token_for_preflight, _token_oracle_id,
    _ordinary_token_inputs, _validate_copy_snapshot, _validate_token_projection,
)
from .control_history import record_battlefield_acquisition
from .counter_placement import (
    commit_prepared_counter_placements,
    CounterPlacementError,
    CounterPlacementResult, PreparedCounterPlacements,
)
from .entry_counters import (
    EntryCounterError,
    mark_intrinsic_entry_counters_initialized,
    validate_battle_entry_protector,
)
from .entry_counter_model import EffectEntryCounter
from .entry_keyword_grants import EntryKeywordGrantError, commit_entry_keyword_grants
from .riot import RIOT_ENTRY_HANDLER_ID, RIOT_GRANTED_COMPONENT_PREFIX
from .replacement_effects import (
    ReplacementChoiceRequired,
)
from .semantic_runtime.token_replacements import TokenCreationOrigin
from .replacement.immutable import FrozenMap, thaw_value
from .rules.source_references import GrantedSourceReference, SourceReferenceError
from .semantic_runtime import (
    TokenCreationReplacementContext,
    default_token_creation_replacement_registry,
    resolve_token_creation_replacements,
)
from .defined_token_faces import DEFINED_TOKEN_ACTIVE_FACE_FIELD
from .semantic_runtime.zone_replacements import (
    capture_zone_change_replacement_snapshot,
    prepare_zone_change_replacement_snapshot,
    log_applied_zone_replacements,
)
from .semantic_runtime.zone_replacement_model import PreparedZoneChange


if TYPE_CHECKING:
    from .ability_fragments import GrantedTriggeredAbilitySpec
    from .continuous_effect_state import ResolutionEffectSource
    from .copied_token_aura_entry import CopiedAuraTokenSelection


class TokenCreationHost(Protocol):
    """Narrow mutation port for authoritative token creation."""

    state: Any
    card_db: Any
    semantics: Any

    @property
    def seats(self) -> list[str]: ...

    @property
    def active_seats(self) -> list[str]: ...

    def _semantic_event_sources(
        self, *, zones: set[str] | None = None
    ) -> list[Any]: ...

    def _require_seat(self, seat: str, *, in_game: bool = False) -> Any: ...

    def _resolve_object(
        self, seat: str, ref: str, *, zones: set[str]
    ) -> Any: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def _effective_card_data(
        self,
        card: Any,
        *,
        printed_entry_characteristics: bool = False,
    ) -> Mapping[str, Any]: ...

    def _copyable_characteristics(self, card: Any) -> Mapping[str, Any]: ...

    def card_record(self, card: Any) -> Any: ...

    def _effective_static_component_keys(
        self,
        card: Any,
        *,
        prospective_zone: str | None = None,
        prospective_controller: str | None = None,
    ) -> tuple[str, ...]: ...

    def _compiled_enchant_spec(
        self,
        card: CardInstance,
        *,
        face_name: str | None = None,
    ) -> Any: ...

    def display_name(self, object_id: str) -> str: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def _effective_static_component_key_map(self) -> Mapping[str,Sequence[str]]: ...

    def apnap_order(self, *, start: str | None = None) -> list[str]: ...

    def _next_zone_timestamp(self) -> int: ...

    def _next_ref(self, prefix: str) -> str: ...

    def _stable_runtime_id(self, namespace: str, value: str) -> str: ...

    def _record_turn_history(self, kind: str, **kwargs: Any) -> None: ...

    def _refresh_world_supertype_timestamp(
        self, card: CardInstance, *, gained_at: int
    ) -> None: ...

    def _attack_target_details(
        self, attacker: str, target: str
    ) -> Mapping[str, Any] | None: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        message: str,
        details: Mapping[str, Any] | None = None,
        *,
        visibility: Iterable[str] | None = None,
        importance: int = 1,
        changed_objects: Iterable[str] | None = None,
        changed_players: Iterable[str] | None = None,
    ) -> Any: ...

    def _dispatch_semantic_event(
        self,
        event_kind: str,
        context: Mapping[str, Any],
        *,
        trigger_batch: list[Any],
    ) -> Any: ...


_ATTACKING_FIELD = "attacking"
_ATTACKING_GROUP_FIELD = "_attacking_group"
_REASON_FIELD = "reason"


@dataclass(frozen=True, slots=True)
class GroupedTokenCreation:
    refs: tuple[str, ...]
    grouped_refs: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class PreparedTokenObject:
    """One prospective token identity pinned before counter replacement."""

    ref: str
    object_id: str
    oracle_id: str
    printed_name: str
    annotations: FrozenMap
    zone_timestamp: int
    tapped: bool
    attacking: AttackingEntryRecipient | None
    battle_protector: str | None
    temporary_keywords: tuple[str, ...]
    aura_target_ref: str | None
    replacement_component: FrozenMap | None
    equipment_entry_target: tuple[str, str] | None = None
    aura_target_identity: str | None = None
    effect_entry_counters: tuple[EffectEntryCounter, ...] = ()


@dataclass(frozen=True, slots=True)
class ResolvedTokenSpecs:
    specs: tuple[Mapping[str, Any], ...]
    journal: tuple[Any, ...]
    remaining_selections: tuple[
        str | None | Mapping[str, Any], ...
    ]


def _prohibited_token_types(card_types: set[str], *, spell: bool = False) -> bool:
    # CR 110.4 and 111.5. A secondary type such as Kindred cannot rescue a spell.
    from .external_entry_state_model import PERMANENT_CARD_TYPES

    # Keep unspecified custom models distinct from an explicit nonpermanent type.
    if not card_types:
        return spell
    if not card_types.isdisjoint({"instant", "sorcery"}):
        return True
    # A land can be a token model, but land alone is not a permanent spell.
    eligible = PERMANENT_CARD_TYPES - {"land"} if spell else PERMANENT_CARD_TYPES
    return card_types.isdisjoint(eligible)


def _token_specification_inputs(
    host: TokenCreationHost,
    controller: str,
    *,
    name: str,
    quantity: int,
    tapped: bool,
    attacking: str | Sequence[str] | None,
    attacking_groups: Sequence[str],
    battle_protector: str | None,
    copy_of: str | None,
    copy_source_zone: str,
    copy_snapshot: Mapping[str, Any] | None,
    characteristics: Mapping[str, Any] | None,
    temporary_keywords: Sequence[str],
    aura_target_ref: str | None,
    effect_entry_counters: Sequence[EffectEntryCounter] = (),
) -> tuple[
    tuple[Mapping[str, Any], ...],
    set[str],
    set[str],
    list[Any],
]:
    if copy_of is not None and (type(copy_of) is not str or not copy_of.strip()):
        raise TokenCreationError("Token copy requires a nonempty source reference")
    if copy_source_zone not in {"battlefield", "exile", "graveyard", "stack"}:
        raise TokenCreationError("Token-copy source zone is unsupported")
    if copy_source_zone == "stack" and copy_snapshot is None:
        raise TokenCreationError("Stack token-copy source requires a pinned snapshot")
    if copy_source_zone == "graveyard" and copy_snapshot is None:
        raise TokenCreationError("Graveyard token-copy source requires a pinned snapshot")
    if copy_source_zone != "battlefield" and not copy_of:
        raise TokenCreationError(
            "A nonbattlefield token-copy zone requires a copy source"
        )
    if copy_snapshot is not None and not copy_of:
        raise TokenCreationError("Token copy snapshot requires a source reference")
    if copy_snapshot is not None:
        _validate_copy_snapshot(copy_snapshot)
    if copy_of and characteristics is not None:
        _validate_token_projection(characteristics)
    normalized_characteristics = characteristics
    if not copy_of:
        name, normalized_characteristics = _ordinary_token_inputs(host, name, characteristics)
    groups = tuple(attacking_groups)
    assignments = tuple(attacking) if isinstance(attacking, (list, tuple)) else None
    if groups and (
        len(groups) != quantity or attacking is not None
        or any(type(value) is not str or not value for value in groups)
    ):
        raise TokenCreationError("Attacking token associations must match the base quantity")
    if assignments is not None and (
        len(assignments) != quantity
        or any(type(value) is not str or not value for value in assignments)
    ):
        raise TokenCreationError("Attacking token assignments must match the token quantity")
    model = None
    if copy_of and copy_snapshot is None:
        # CR 111.12. Resolve aliases with the same visibility and precedence
        # as entry. Ambiguity is invalid input, not a nonexistent object.
        from .selection.target_query import MissingObjectError

        try:
            model = host._resolve_object(controller, copy_of, zones={copy_source_zone})
        except MissingObjectError:
            return (), set(), set(), []
        if model.phased_out:
            return (), set(), set(), []
    created_types, created_subtypes, sources = _creation_subject(
        host,
        controller,
        name=name,
        quantity=quantity,
        copy_of=copy_of,
        characteristics=normalized_characteristics,
        copy_source_zone=copy_source_zone,
        copy_snapshot=copy_snapshot, live_model=model,
    )
    # CR 111.5. Do not expand illegal models into per-opponent slots,
    # propagate their images or offer replacements for nonexistent tokens.
    if quantity > 0:
        if _prohibited_token_types(created_types, spell=copy_source_zone == "stack"):
            return (), set(), set(), []
        if copy_of and normalized_characteristics and normalized_characteristics.get("type_line"):
            override, terms, _ = host._type_parts(str(normalized_characteristics["type_line"]))
            if _prohibited_token_types(override):
                return (), set(), set(), []
            # Replacement predicates see the resulting model, after the
            # original source independently passed entry eligibility.
            created_types, created_subtypes = override, terms
    base = {
        "name": name,
        "quantity": 1,
        "tapped": tapped,
        "battle_protector": battle_protector,
        "copy_of": copy_of,
        "copy_source_zone": copy_source_zone,
        **(
            {"copy_snapshot": copy.deepcopy(dict(copy_snapshot))}
            if copy_snapshot is not None
            else {}
        ),
        "characteristics": copy.deepcopy(
            dict(normalized_characteristics or {})
        ),
        "temporary_keywords": list(temporary_keywords),
        "aura_target_ref": aura_target_ref,
        **({'effect_entry_counters':[counter.to_dict() for counter in effect_entry_counters]}
           if effect_entry_counters else {}),
    }
    if groups:
        token_specs = tuple(
            {**base, _ATTACKING_GROUP_FIELD: group}
            for group in groups
        )
    elif assignments is not None:
        token_specs = tuple(
            {**base, _ATTACKING_FIELD: destination}
            for destination in assignments
        )
    else:
        token_specs = (
            {
                **base,
                "quantity": quantity,
                _ATTACKING_FIELD: attacking,
            },
        )
    return token_specs, created_types, created_subtypes, sources


def preview_token_creation(
    host: TokenCreationHost,
    controller: str,
    *,
    name: str,
    quantity: int,
    tapped: bool = False,
    attacking_groups: Sequence[str],
    copy_of: str | None = None,
    copy_source_zone: str = "battlefield",
    copy_snapshot: Mapping[str, Any] | None = None,
    characteristics: Mapping[str, Any] | None = None,
    temporary_keywords: Sequence[str] = (),
    origin: TokenCreationOrigin = TokenCreationOrigin.RESOLUTION,
    replacement_selections: Sequence[
        str | None | Mapping[str, Any]
    ] = (),
) -> ResolvedTokenSpecs:
    """Resolve token replacements without allocating or committing objects."""

    host._require_seat(controller, in_game=True)
    if quantity < 0:
        raise TokenCreationError("Token quantity cannot be negative")
    token_specs, created_types, created_subtypes, sources = (
        _token_specification_inputs(
            host,
            controller,
            name=name,
            quantity=quantity,
            tapped=tapped,
            attacking=None,
            attacking_groups=attacking_groups,
            battle_protector=None,
            copy_of=copy_of,
            copy_source_zone=copy_source_zone,
            copy_snapshot=copy_snapshot,
            characteristics=characteristics,
            temporary_keywords=temporary_keywords,
            aura_target_ref=None,
        )
    )
    if not token_specs:
        return ResolvedTokenSpecs((), (), tuple(replacement_selections))
    effects = _token_replacement_effects(
        host,
        controller,
        created_types,
        created_subtypes,
        sources,
    )
    return _resolved_token_specs(
        host,
        controller,
        quantity=quantity,
        token_specs=token_specs,
        created_types=created_types,
        created_subtypes=created_subtypes,
        replacement_effects=effects,
        origin=origin,
        replacement_selections=replacement_selections,
    )


def _assign_expanded_attacking_destinations(
    token_specs: Sequence[Mapping[str, Any]],
    assignments: Sequence[str],
) -> tuple[Mapping[str, Any], ...]:
    supplied = tuple(assignments)
    if any(type(value) is not str or not value for value in supplied):
        raise TokenCreationError(
            "Expanded attacking assignments must be nonempty strings"
        )
    assigned: list[Mapping[str, Any]] = []
    index = 0
    for raw_spec in token_specs:
        spec = dict(raw_spec)
        group = spec.pop(_ATTACKING_GROUP_FIELD, None)
        quantity = int(spec.get("quantity", 1))
        if group is None:
            assigned.append(spec)
            continue
        for _ in range(quantity):
            if index >= len(supplied):
                raise TokenCreationError(
                    "Expanded attacking assignments are incomplete"
                )
            # Replacement expansion must not overwrite an already fixed
            # recipient, even when a stale continuation supplies a legal foe.
            try:
                target = merge_attacking_recipients(
                    spec.get(_ATTACKING_FIELD), supplied[index], token_refs=True,
                )
            except ValueError as exc:
                raise TokenCreationError(str(exc)) from exc
            assigned.append({**spec, "quantity": 1, _ATTACKING_FIELD: target})
            index += 1
    if index != len(supplied):
        raise TokenCreationError(
            "Expanded attacking assignments exceed the token plan"
        )
    return tuple(assigned)


def _detach_creation_groups(
    token_specs: Sequence[Mapping[str, Any]],
) -> tuple[tuple[Mapping[str, Any], ...], tuple[str | None, ...]]:
    cleaned: list[Mapping[str, Any]] = []
    groups: list[str | None] = []
    for raw_spec in token_specs:
        spec = dict(raw_spec)
        group = spec.pop(_ATTACKING_GROUP_FIELD, None)
        quantity = int(spec.get("quantity", 1))
        if quantity < 0:
            raise TokenCreationError(
                "Replacement token quantity cannot be negative"
            )
        if group is not None and (type(group) is not str or not group):
            raise TokenCreationError(
                "Token creation groups must be nonempty strings"
            )
        cleaned.append(spec)
        groups.extend([group] * quantity)
    return tuple(cleaned), tuple(groups)


def _creation_type_line(
    host, controller, *, name, copy_of, characteristics, copy_source_zone, copy_snapshot,
    honor_copy_type_override=False, live_model=None,
):
    if copy_of:
        if honor_copy_type_override and characteristics:
            if type_line := str(characteristics.get("type_line") or ""):
                return type_line
        if copy_snapshot is not None:
            return str(dict(copy_snapshot.get("characteristics") or {}).get("type_line") or "")
        source = live_model if live_model is not None else host._resolve_object(
            controller, str(copy_of), zones={copy_source_zone},
        )
        return str(host._copyable_characteristics(source).get("type_line") or "")
    if not characteristics:
        name, characteristics = _ordinary_token_inputs(host, name, characteristics)
    if type_line := str(dict(characteristics or {}).get("type_line") or ""):
        return type_line
    record = _token_catalog_record(host, name, characteristics or {})
    return record.type_line if record is not None else ""


def _seal_creation_type_lines(host, controller, token_specs, effects, created_types, created_subtypes):
    from .creature_token_definition_replacement import CREATION_TYPE_LINE
    from .replacement.operations import (
        MultiplyTokenCreation, ReplaceCreatureTokenDefinition, ReplacePredefinedArtifactTokenSet,
    )

    operations = tuple(operation for effect in effects for operation in effect.operations)
    predefined_set = any(isinstance(operation, ReplacePredefinedArtifactTokenSet) for operation in operations)
    # CR 701.7b. Creature multipliers inspect each member, including copies
    # whose prospective entry type can differ from their copiable definition.
    scoped_multiplier = any(
        isinstance(operation, MultiplyTokenCreation) and operation.creature_only
        for operation in operations
    )
    if not (predefined_set or scoped_multiplier or any(isinstance(op, ReplaceCreatureTokenDefinition) for op in operations)):
        return token_specs, created_types, created_subtypes
    sealed = tuple({**spec, CREATION_TYPE_LINE: _creation_type_line(
        host, controller, name=spec.get("name"), copy_of=spec.get("copy_of"),
        characteristics=spec.get("characteristics"), copy_source_zone=spec.get("copy_source_zone", "battlefield"),
        copy_snapshot=spec.get("copy_snapshot"),
        honor_copy_type_override=predefined_set or spec.get("copy_snapshot") is None,
    )} for spec in token_specs)
    if not predefined_set:
        return sealed, created_types, created_subtypes
    # A predefined set may inspect several distinct token types.
    types: set[str] = set()
    subtypes: set[str] = set()
    for spec in sealed:
        member_types, member_subtypes, _ = host._type_parts(spec[CREATION_TYPE_LINE])
        types.update(member_types)
        subtypes.update(member_subtypes)
    return sealed, types, subtypes


def _creation_subject(
    host: TokenCreationHost,
    controller: str,
    *,
    name: str,
    quantity: int,
    copy_of: str | None,
    characteristics: Mapping[str, Any] | None,
    copy_source_zone: str = "battlefield",
    copy_snapshot: Mapping[str, Any] | None = None,
    live_model: CardInstance | None = None,
) -> tuple[set[str], set[str], list[Any]]:
    type_line = _creation_type_line(
        host, controller, name=name, copy_of=copy_of, characteristics=characteristics,
        copy_source_zone=copy_source_zone, copy_snapshot=copy_snapshot, live_model=live_model,
    )
    created_types, created_subtypes, _ = host._type_parts(type_line)
    sources = (
        [
            host.state.cards[object_id]
            for object_id in list(
                host.state.players[controller].zones["battlefield"]
            )
            if host.state.cards[object_id].controller == controller
            and not host.state.cards[object_id].phased_out
        ]
        if quantity > 0
        else []
    )
    return created_types, created_subtypes, sources


def _token_replacement_effects(
    host: TokenCreationHost,
    controller: str,
    created_types: set[str],
    created_subtypes: set[str],
    sources: Sequence[Any],
) -> tuple[Any, ...]:
    from .semantic_runtime.token_replacements import GLOBAL_TOKEN_QUANTITY_HANDLER_ID

    registry = default_token_creation_replacement_registry()
    effects = []
    component_map = None
    foreign_sources = tuple(
        source for source in host._semantic_event_sources(zones={"battlefield"})
        if source.controller != controller
    )
    for source in (*sources, *foreign_sources):
        programs = host.semantics.runtime_handler_programs_for_oracle(
            copiable_oracle_id(source),
            active_zone="battlefield",
            event="token.create",
        )
        for program in programs:
            descriptors = tuple(
                (index, descriptor) for index, descriptor in enumerate(program.handlers)
                if source.controller == controller or descriptor.get("handler_id") == GLOBAL_TOKEN_QUANTITY_HANDLER_ID
            )
            if not descriptors or not host.semantic_program_is_current_trusted(program):
                continue
            from .ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
            if CURRENT_ABILITY_FRAGMENT_COVERAGE in program.coverage:
                if component_map is None:
                    component_map=host._effective_static_component_key_map()
                if program.key not in component_map.get(source.object_id,()):
                    continue
            for descriptor_index, descriptor in descriptors:
                runtime_descriptor = (
                    normalize_game_record_v3_runtime_handler(descriptor)
                    if host.semantics.runtime_handler_compatibility_enabled
                    else descriptor
                )
                compiled = registry.replacement_effect(
                    runtime_descriptor,
                    TokenCreationReplacementContext(
                        source_ref=source.ref,
                        source_controller=source.controller,
                        event_controller=controller,
                        created_types=tuple(sorted(created_types)),
                        created_subtypes=tuple(sorted(created_subtypes)),
                        component_id=f"{program.key}:{descriptor_index}",
                    ),
                )
                effects.extend(compiled if isinstance(compiled, tuple) else (compiled,))
    return tuple(effects)


def _resolved_token_specs(
    host: TokenCreationHost,
    controller: str,
    *,
    quantity: int,
    token_specs: tuple[Mapping[str, Any], ...],
    created_types: set[str],
    created_subtypes: set[str],
    replacement_effects: Sequence[Any],
    origin: TokenCreationOrigin = TokenCreationOrigin.RESOLUTION,
    replacement_selections: Sequence[
        str | None | Mapping[str, Any]
    ],
) -> ResolvedTokenSpecs:
    if quantity > 0 and replacement_effects:
        token_specs, created_types, created_subtypes = _seal_creation_type_lines(
            host, controller, token_specs, replacement_effects, created_types, created_subtypes,
        )
        resolution = resolve_token_creation_replacements(
            origin=origin,
            event_id=(
                f"token.create:{host.state.revision}:"
                f"{host.state.event_sequence + 1}"
            ),
            controller=controller,
            tokens=token_specs,
            created_types=tuple(sorted(created_types)),
            created_subtypes=tuple(sorted(created_subtypes)),
            effects=tuple(replacement_effects),
            apnap_order=host.apnap_order(),
            selections=tuple(replacement_selections),
            require_all_selections=False,
        )
        if resolution.pending is not None:
            raise ReplacementChoiceRequired(
                batch=resolution.batch,
                effects=tuple(replacement_effects),
                pending=resolution.pending,
            )
        return ResolvedTokenSpecs(
            specs=resolution.tokens,
            journal=resolution.journal,
            remaining_selections=tuple(
                replacement_selections[resolution.consumed_selections :]
            ),
        )
    return ResolvedTokenSpecs(
        specs=token_specs,
        journal=(),
        remaining_selections=tuple(replacement_selections),
    )


@dataclass(frozen=True, slots=True)
class _ValidatedTokenIdentity:
    """Internal only. Never serialize preview objects in replacement payloads."""

    oracle_id: str | None
    printed_name: str
    annotations: FrozenMap


def _preflight_aura_token_specs(
    host: TokenCreationHost,
    controller: str,
    token_specs: Sequence[Mapping[str, Any]],
    *,
    copied_aura_selections: Sequence[CopiedAuraTokenSelection] | None = None,
    seal_identity: bool = False,
) -> tuple[Mapping[str, Any], ...]:
    prepared: list[Mapping[str, Any]] = []
    selected = {choice.slot: choice for choice in copied_aura_selections or ()}
    if copied_aura_selections is not None and len(selected) != len(copied_aura_selections):
        raise TokenCreationError("Duplicate copied Aura token attachment slot")
    for spec_index, raw_spec in enumerate(token_specs):
        spec = dict(raw_spec)
        if int(spec.get("quantity", 1)) <= 0:
            prepared.append(spec)
            continue
        preview, sealed_oracle_id = _preview_token_for_preflight(host, controller, spec)
        data = host._effective_card_data(preview)
        card_types, subtypes, _supertypes = host._type_parts(
            str(data.get("type_line") or "")
        )
        # CR 111.5. Inspect the final definition after token replacements
        # and copy exceptions, before assigning any prospective refs.
        if _prohibited_token_types(card_types):
            continue
        if seal_identity:
            spec["_validated_identity"] = _ValidatedTokenIdentity(
                sealed_oracle_id,
                preview.printed_name,
                FrozenMap(preview.annotations),
            )
        try:
            spec["battle_protector"] = validate_battle_entry_protector(
                card_types=tuple(sorted(card_types)),
                subtypes=tuple(sorted(subtypes)),
                controller=controller,
                supplied_protector=(
                    str(spec["battle_protector"])
                    if spec.get("battle_protector") is not None
                    else None
                ),
                state=host.state,
                active_seats=host.active_seats,
            )
        except EntryCounterError as exc:
            raise TokenCreationError(str(exc)) from exc
        spec.pop("_equipment_entry_target", None)
        if not is_aura_type_line(str(data.get("type_line") or "")):
            # A replacement can change an incoming Aura into Equipment.
            # Keep the instruction separate from Aura-only ordering and plans.
            ref = spec.pop("aura_target_ref", None)
            if {"equipment", "fortification"}.intersection(subtypes) and "artifact" in card_types:
                if ref:
                    matches = [card for card in host.state.cards.values()
                               if card.ref == ref and card.zone == "battlefield" and not card.phased_out]
                    if len(matches) == 1:
                        target, = matches
                        spec["_equipment_entry_target"] = (target.object_id, target.logical_object_id)
            prepared.append(spec)
            continue
        try:
            enchant_spec = host._compiled_enchant_spec(preview)
            if enchant_spec is None:
                raise AuraRuleError(
                    "Aura token entry requires one trusted compiled "
                    "Enchant descriptor"
                )
            plan = prepare_aura_entry(
                host,
                preview,
                spec=enchant_spec,
                controller=controller,
                target_ref=(
                    str(spec["aura_target_ref"])
                    if spec.get("aura_target_ref") is not None
                    else None
                ),
                resolving_as_spell=False,
            )
        except AuraEntryChoiceRequired as exc:
            if copied_aura_selections is None:
                raise TokenCreationError(
                    "Aura token creation requires a legal attachment choice "
                    "before any token is committed"
                ) from exc
            from .copied_token_aura_entry import prepare_copied_aura_token_specs

            prepared.extend(prepare_copied_aura_token_specs(host, preview, spec, exc, spec_index, selected))
            continue
        except AuraRuleError as exc:
            raise TokenCreationError(str(exc)) from exc
        if plan.outcome is AuraEntryOutcome.REMAIN_IN_ZONE:
            # Tokens are created directly on the battlefield.  If the Aura
            # cannot enter attached, CR 303.4g says it is not created.
            continue
        if plan.outcome is not AuraEntryOutcome.ENTER_ATTACHED:
            raise TokenCreationError(
                "Aura token entry produced an invalid preflight outcome"
            )
        spec["aura_target_ref"] = plan.target_ref
        prepared.append(spec)
    if selected:
        raise TokenCreationError("Copied Aura token slots changed before entry")
    return tuple(prepared)


GRANTED_SOURCE_REFERENCES_ANNOTATION = "granted_source_references"
_GRANTED_SOURCE_REF_REQUIRED_FIELDS = frozenset({
    "granting_source_object_id",
    "printed_name",
    "current_object_id",
})
_GRANTED_SOURCE_REF_ALLOWED_FIELDS = _GRANTED_SOURCE_REF_REQUIRED_FIELDS | frozenset({
    "granted_to_object_id",
    "schema_version",
})


def _granted_source_reference_from_record(value: Any) -> GrantedSourceReference:
    if isinstance(value, GrantedSourceReference):
        return value
    if not isinstance(value, Mapping):
        raise SourceReferenceError(
            "granted_source_references entry must be a mapping or GrantedSourceReference"
        )
    keys = set(value)
    if not _GRANTED_SOURCE_REF_REQUIRED_FIELDS <= keys or not keys <= _GRANTED_SOURCE_REF_ALLOWED_FIELDS:
        raise SourceReferenceError(
            "granted_source_references entry has missing or unknown fields"
        )
    return GrantedSourceReference(
        granting_source_object_id=value["granting_source_object_id"],
        printed_name=value["printed_name"],
        current_object_id=value["current_object_id"],
        granted_to_object_id=value.get("granted_to_object_id"),
        schema_version=value.get("schema_version", 1),
    )


def _granted_source_reference_to_dict(reference: GrantedSourceReference) -> dict[str, Any]:
    return {
        "granting_source_object_id": reference.granting_source_object_id,
        "printed_name": reference.printed_name,
        "current_object_id": reference.current_object_id,
        "granted_to_object_id": reference.granted_to_object_id,
        "schema_version": reference.schema_version,
    }


def _propagate_granted_source_references_to_copy(
    host: TokenCreationHost,
    plan: PreparedTokenObject,
    card: CardInstance,
) -> None:
    """CR 201.5a: preserve granting-source bindings when copying a granted ability."""
    raw_refs = plan.annotations.get(GRANTED_SOURCE_REFERENCES_ANNOTATION)
    if raw_refs is None:
        copied_from = plan.annotations.get("copied_from")
        source_card = (
            host.state.cards.get(copied_from)
            if isinstance(copied_from, str) and copied_from
            else None
        )
        if source_card is not None:
            raw_refs = source_card.annotations.get(GRANTED_SOURCE_REFERENCES_ANNOTATION)
    if raw_refs is None:
        return
    if not isinstance(raw_refs, Mapping):
        raise TokenCreationError("granted_source_references must be a mapping")
    if not raw_refs:
        return
    propagated: dict[str, dict[str, Any]] = {}
    try:
        for key, value in raw_refs.items():
            if type(key) is not str or not key.strip():
                raise SourceReferenceError(
                    "granted_source_references keys must be nonempty strings"
                )
            copied = _granted_source_reference_from_record(value).copy_to_new_object(
                card.object_id
            )
            propagated[key] = _granted_source_reference_to_dict(copied)
    except SourceReferenceError as exc:
        raise TokenCreationError(str(exc)) from exc
    card.annotations[GRANTED_SOURCE_REFERENCES_ANNOTATION] = propagated


def _card_from_token_plan(
    host: TokenCreationHost,
    controller: str,
    plan: PreparedTokenObject,
) -> CardInstance:
    from .shared_type_doors import SharedTypeDoors, copied_room_door_ids
    copied_doors = copied_room_door_ids(plan.annotations.get("copy_overrides"))
    card = CardInstance(
        object_id=plan.object_id,
        ref=plan.ref,
        oracle_id=plan.oracle_id,
        printed_name=plan.printed_name,
        owner=controller,
        controller=controller,
        zone="battlefield",
        is_token=True,
        active_face=(plan.annotations.get('copy_overrides') or {}).get(DEFINED_TOKEN_ACTIVE_FACE_FIELD),
        shared_type_doors=SharedTypeDoors(copied_doors, printed=False) if copied_doors is not None else None,
        zone_timestamp=plan.zone_timestamp,
        tapped=plan.tapped,
        temporary_keywords=list(plan.temporary_keywords),
        annotations=thaw_value(plan.annotations),
        entered_battlefield_turn_sequence=host.state.turn_sequence,
        known_to=list(host.seats),
        revealed_to=list(host.seats),
        battle_protector=plan.battle_protector,
    )
    _propagate_granted_source_references_to_copy(host, plan, card)
    record_battlefield_acquisition(host.state, card, plan.zone_timestamp)
    return card


def _commit_token_object(
    host: TokenCreationHost,
    controller: str,
    plan: PreparedTokenObject,
) -> str:
    allocated_ref = host._next_ref("T")
    if allocated_ref != plan.ref:
        raise TokenCreationError(
            "Prospective token identity changed before commit"
        )
    card = _card_from_token_plan(host, controller, plan)
    from .game_object_store import GameObjectStore
    GameObjectStore(host).commit(upserts=(card,))
    host.state.players[controller].zones["battlefield"].append(card.object_id)
    host._refresh_world_supertype_timestamp(
        card,
        gained_at=card.zone_timestamp,
    )
    return card.object_id


def _planned_aura_identity(host, ref):
    if ref is None:
        return None
    from .aura.runtime import aura_target_identities

    try:
        return aura_target_identities(host, (str(ref),))[str(ref)]
    except AuraRuleError as exc:
        raise TokenCreationError(str(exc)) from exc


def _prepare_token_objects(
    host: TokenCreationHost,
    controller: str,
    token_specs: Sequence[Mapping[str, Any]],
    *,
    creation_timestamp: int,
    reference_offset: int = 0,
) -> tuple[PreparedTokenObject, ...]:
    plans: list[PreparedTokenObject] = []
    next_token_number = int(host.state.ref_counters.get("T", 0)) + 1 + reference_offset
    for token_spec in token_specs:
        spec = dict(token_spec)
        spec_quantity = int(spec.get("quantity", 1))
        if spec_quantity < 0:
            raise TokenCreationError(
                "Replacement token quantity cannot be negative"
            )
        recipient = None
        if spec_quantity and spec.get(_ATTACKING_FIELD):
            target = host._attack_target_details(controller, str(spec[_ATTACKING_FIELD]))
            if target is not None:
                recipient = AttackingEntryRecipient(target["target"], target.get("logical_object_id"))
        identity = spec.get("_validated_identity")
        if spec_quantity and not isinstance(identity, _ValidatedTokenIdentity):
            raise TokenCreationError("Missing token entry preflight")
        component = spec.get("replacement_component")
        frozen_component = (
            FrozenMap(component) if isinstance(component, Mapping) else None
        )
        for _ in range(spec_quantity):
            ref = f"T{next_token_number}"
            next_token_number += 1
            oracle_id = _token_oracle_id(host, identity.oracle_id, ref)
            plans.append(
                PreparedTokenObject(
                    ref=ref,
                    object_id=host._stable_runtime_id("token-object", ref),
                    oracle_id=oracle_id,
                    printed_name=identity.printed_name,
                    annotations=identity.annotations,
                    zone_timestamp=creation_timestamp,
                    tapped=bool(spec.get("tapped", False)),
                    attacking=recipient,
                    battle_protector=(
                        str(spec["battle_protector"])
                        if spec.get("battle_protector") is not None
                        else None
                    ),
                    temporary_keywords=tuple(
                        str(value)
                        for value in spec.get("temporary_keywords", ())
                    ),
                    equipment_entry_target=spec.get("_equipment_entry_target"),
                    aura_target_identity=_planned_aura_identity(host, spec.get("aura_target_ref")),
                    aura_target_ref=(
                        str(spec["aura_target_ref"])
                        if spec.get("aura_target_ref") is not None
                        else None
                    ),
                    replacement_component=frozen_component,
                    effect_entry_counters=tuple(EffectEntryCounter.from_dict(value)
                        for value in spec.get('effect_entry_counters', ())),
                )
            )
    return tuple(plans)


def _prepare_token_entry_counters(
    host: TokenCreationHost,
    controller: str,
    plans: Sequence[PreparedTokenObject],
    selections: Sequence[str | None | Mapping[str, Any]],
    *,
    controllers: Mapping[str, str] | None = None,
) -> tuple[
    tuple[PreparedTokenObject, ...],
    PreparedCounterPlacements,
    Mapping[str, PreparedZoneChange],
]:
    """Prepare the canonical entry tree without allocating live objects."""
    if not plans:
        return (), PreparedCounterPlacements((), (), ()), {}
    objects: dict[str, CardInstance] = {}
    characteristics: dict[str, Mapping[str, Any]] = {}
    entry_controllers = controllers if controllers is not None else {plan.object_id: controller for plan in plans}
    for plan in plans:
        card = _card_from_token_plan(host, entry_controllers[plan.object_id], plan)
        characteristics[card.object_id] = host._effective_card_data(
            card, printed_entry_characteristics=True,
        )
        card.zone = "outside"
        objects[card.object_id] = card
    snapshot = capture_zone_change_replacement_snapshot(
        host,
        tuple((key, "battlefield") for key in objects),
        destination_controllers=entry_controllers,
        entry_characteristics=characteristics,
        prospective_objects=objects,
        requested_tapped={plan.object_id: plan.tapped for plan in plans},
        effect_entry_counters={plan.object_id:plan.effect_entry_counters for plan in plans},
        error_type=TokenCreationError,
    )
    prepared = prepare_zone_change_replacement_snapshot(
        snapshot,selections=selections,error_type=TokenCreationError,host=host,prospective_objects=objects,
    )
    if any(
        entry.destination != "battlefield"
        or (entry.entry_life_payment and entry.entry_chosen_basic_land_type is None)
        or any(grant.keyword != "haste" or not grant.effect_id.startswith(
            f"{RIOT_ENTRY_HANDLER_ID}:{objects[object_id].ref}:{RIOT_GRANTED_COMPONENT_PREFIX}"
        ) for grant in entry.keyword_grants)
        or entry.read_ahead_chapter is not None
        for object_id, entry in prepared.items()
    ):
        raise TokenCreationError(
            "Token entry replacement requires an unrepresented noncounter result"
        )
    events = tuple(event for entry in prepared.values() for event in entry.counter_events)
    counter_ids = {event.event_id for event in events}
    journal = tuple(
        selection for entry in prepared.values() for selection in entry.journal
        if selection.event_id in counter_ids
    )
    entry_plans = tuple(
        replace(plan, tapped=prepared[plan.object_id].entry_tapped) for plan in plans
    )
    return entry_plans, PreparedCounterPlacements(events, snapshot.effects, journal), prepared


def _committed_replacement_components(plans: Sequence[PreparedTokenObject]) -> list[dict[str, Any]]:
    components: list[dict[str, Any]] = []
    for plan in plans:
        if plan.replacement_component is not None:
            component = thaw_value(plan.replacement_component)
            if component not in components:
                components.append(component)
    return components


def _commit_equipment_token_attachment(host, token, identity: tuple[str, str]) -> None:
    """CR 301.5e. An illegal or vanished recipient leaves the token loose."""
    from .attachments import attach_objects
    from .effect_runtime.zones_and_attachments import (
        _resolved_attachment_kinds, _resolution_attachment_is_legal,
    )

    from .rules.reconfigure import source_has_reconfigure, commit_reconfigure_attachment_effect

    object_id, logical_id = identity
    target = host.state.cards.get(object_id)
    kinds = _resolved_attachment_kinds(host, token, None)
    if "aura" in kinds or not {"equipment", "fortification"}.intersection(kinds):
        return
    if (target is not None and target.logical_object_id == logical_id
            and _resolution_attachment_is_legal(
                host, {}, token, target, actor=token.controller,
                kinds=kinds,
            )):
        reconfigure = "equipment" in kinds and source_has_reconfigure(host, token)
        transition = attach_objects(host.state.cards, token, target, players=host.state.players,
                                    source_timestamp=token.zone_timestamp)
        if transition.changed and reconfigure:
            commit_reconfigure_attachment_effect(host, token, target)


def _commit_token_specs(
    host: TokenCreationHost,
    controller: str,
    plans: Sequence[PreparedTokenObject],
    *,
    creation_timestamp: int,
    prepared_counters: PreparedCounterPlacements,
    prepared_entries: Mapping[str, PreparedZoneChange] | None = None,
    ordered_role_timestamps: bool = False,
    controllers: Mapping[str, str] | None = None,
) -> tuple[list[str], list[dict[str, Any]], tuple[CounterPlacementResult, ...]]:
    if plans:
        allocated_timestamp = host._next_zone_timestamp()
        if allocated_timestamp != creation_timestamp:
            raise TokenCreationError(
                "Prospective token timestamp changed before commit"
            )
        if ordered_role_timestamps:
            for expected in range(creation_timestamp + 1, creation_timestamp + len(plans)):
                if host._next_zone_timestamp() != expected:
                    raise TokenCreationError('Ordered Role timestamps changed before commit')
    created: list[str] = []
    for plan in plans:
        token_controller = controllers[plan.object_id] if controllers is not None else controller
        object_id = _commit_token_object(host, token_controller, plan)
        created.append(object_id)
        if prepared_entries is not None:
            from .entry_results import commit_entry_designations
            entry = prepared_entries[object_id]
            from .entry_results import commit_prepared_entry_identity_results
            commit_prepared_entry_identity_results(entry,host.state.cards[object_id],error_type=TokenCreationError,host=host)
            from .semantic_runtime.entry_designations import commit_linked_entry_life
            commit_linked_entry_life(host, entry, host.state.cards[object_id])
            commit_entry_designations(host, host.state.cards[object_id], color=entry.entry_chosen_color,
                                      creature_type=entry.entry_chosen_creature_type, card_name=entry.entry_chosen_card_name,
                                      basic_land_type=entry.entry_chosen_basic_land_type,
                                      number=entry.entry_chosen_number)
        if plan.equipment_entry_target is not None:
            _commit_equipment_token_attachment(host, host.state.cards[object_id], plan.equipment_entry_target)
        if plan.aura_target_ref is not None:
            token = host.state.cards[object_id]
            data = host._effective_card_data(token)
            try:
                enchant_spec = host._compiled_enchant_spec(token)
                if enchant_spec is None:
                    raise AuraRuleError(
                        "Aura token entry requires one trusted compiled "
                        "Enchant descriptor"
                    )
                aura_plan = prepare_aura_entry(
                    host,
                    token,
                    spec=enchant_spec,
                    controller=token_controller,
                    target_ref=plan.aura_target_ref,
                    resolving_as_spell=False,
                )
                if aura_plan.target_identity != plan.aura_target_identity:
                    raise TokenCreationError("The Aura token recipient changed before entry")
                commit_aura_entry_attachment(host, token, aura_plan,
                    source_timestamp=plan.zone_timestamp if ordered_role_timestamps else None)
            except AuraRuleError as exc:
                raise TokenCreationError(str(exc)) from exc
    counter_results = ()
    try:
        if prepared_counters.events:
            counter_results = commit_prepared_counter_placements(
                host,
                prepared_counters,
                reason="intrinsic token entry counters",
                dispatch_events=False,
            )
        for object_id in created:
            token = host.state.cards[object_id]
            if prepared_entries is not None:
                entry = prepared_entries[object_id]
                log_applied_zone_replacements(
                    host, entry, token,
                    requested_destination="battlefield", error_type=TokenCreationError,
                )
                from .preparation_model import PREPARE_ENTRY_FIELD,PrepareSpellSpec
                if PREPARE_ENTRY_FIELD in entry.event.payload:
                    from .preparation import become_prepared
                    become_prepared(host,token,spell=PrepareSpellSpec.from_dict(entry.event.payload[PREPARE_ENTRY_FIELD]))
                if entry.keyword_grants:
                    commit_entry_keyword_grants(host, token, entry.keyword_grants)
            data = host._effective_card_data(
                token,
                printed_entry_characteristics=True,
            )
            mark_intrinsic_entry_counters_initialized(
                token,
                destination="battlefield",
                destination_type_line=str(data.get("type_line") or ""),
            )
            from .semantic_runtime.modal_spells_death_displaced_runtime import apply_displaced_dinosaurs_entry_effect
            apply_displaced_dinosaurs_entry_effect(host, token)
    except (CounterPlacementError, EntryCounterError, EntryKeywordGrantError) as exc:
        raise TokenCreationError(str(exc)) from exc
    # Determine combat participation from the complete battlefield, including
    # entry replacements and counters, before publishing any entry events.
    for plan in plans:
        if plan.attacking is not None:
            commit_attacking_entry(host, host.state.cards[plan.object_id], plan.attacking)
    return created, _committed_replacement_components(plans), counter_results


def _create_token_specs(
    host: TokenCreationHost,
    controller: str,
    *,
    token_specs: Sequence[Mapping[str, Any]],
    created_types: set[str],
    created_subtypes: set[str],
    replacement_sources: Sequence[Any],
    base_name: str,
    base_quantity: int,
    reason: str,
    origin: TokenCreationOrigin = TokenCreationOrigin.RESOLUTION,
    replacement_selections: Sequence[
        str | None | Mapping[str, Any]
    ],
    copied_aura_selections: Sequence[CopiedAuraTokenSelection] | None = None,
    token_cleanup: CreatedTokenCleanupPlan | None = None,
    post_entry_haste_source: "ResolutionEffectSource | None" = None,
    post_entry_haste_zone_object: bool = False,
) -> list[str]:
    if post_entry_haste_zone_object and (post_entry_haste_source is None or token_cleanup is None):
        raise TokenCreationError("Persistent token haste requires its source and cleanup")
    if token_cleanup is not None:
        token_cleanup = capture_created_token_cleanup(host, token_cleanup, controller=controller)
    if not token_specs:
        return []
    replacement_effects = _token_replacement_effects(
        host,
        controller,
        created_types,
        created_subtypes,
        replacement_sources,
    )
    resolved = _resolved_token_specs(
        host,
        controller,
        quantity=base_quantity,
        token_specs=token_specs,
        created_types=created_types,
        created_subtypes=created_subtypes,
        replacement_effects=replacement_effects,
        origin=origin,
        replacement_selections=replacement_selections,
    )
    return _commit_resolved_token_specs(
        host,
        controller,
        resolved=resolved,
        base_name=base_name,
        base_quantity=base_quantity,
        reason=reason,
        copied_aura_selections=copied_aura_selections, token_cleanup=token_cleanup,
        post_entry_haste_source=post_entry_haste_source,
        post_entry_haste_zone_object=post_entry_haste_zone_object,
    )


def _commit_prepared_token_entries(
    host: TokenCreationHost,
    controller: str,
    plans: Sequence[PreparedTokenObject],
    *,
    creation_timestamp: int,
    prepared_counters: PreparedCounterPlacements,
    prepared_entries: Mapping[str, PreparedZoneChange],
    reason: str,
    ordered_role_timestamps: bool = False,
    controllers: Mapping[str, str] | None = None,
) -> tuple[list[str], list[dict[str, Any]], tuple[CounterPlacementResult, ...]]:
    from .zone_devour import (
        commit_token_devour_sacrifices, prepare_token_devour_sacrifices, publish_token_devour_sacrifices,
    )

    from .counter_removal import commit_entry_counter_transfer
    from .life_state import LifeStateError, pay_life_cost

    for entry in prepared_entries.values():
        if entry.entry_life_payment:
            try:
                pay_life_cost(host, entry.destination_controller, entry.entry_life_payment)
            except LifeStateError as exc:
                raise TokenCreationError(str(exc)) from exc
    devour = prepare_token_devour_sacrifices(host, prepared_entries, reason=reason)
    commit_entry_counter_transfer(host, prepared_entries.values())
    sacrifices = commit_token_devour_sacrifices(devour, timestamp=creation_timestamp, reason=reason)
    result = _commit_token_specs(
        host, controller, plans,
        creation_timestamp=creation_timestamp,
        prepared_counters=prepared_counters,
        prepared_entries=prepared_entries,
        ordered_role_timestamps=ordered_role_timestamps,
        controllers=controllers,
    )
    publish_token_devour_sacrifices(sacrifices, reason=reason)
    return result


def grant_haste_to_created_tokens(
    host, source, targets, *, triggered_grant: GrantedTriggeredAbilitySpec | None = None,
    zone_object: bool = False, keywords: tuple[str, ...] = ("Haste",),
):
    from .continuous_effects import ContinuousEffectDuration, ContinuousOperation, Layer
    from .continuous_effect_state import create_resolution_continuous_effect

    if (keywords not in (("Haste",), ("Haste", "Lifelink"))
            or keywords != ("Haste",) and (zone_object or triggered_grant is not None)):
        raise ValueError("A multiple-keyword token grant requires its current-turn duration")
    if not targets:
        return
    operations = tuple(ContinuousOperation("add_ability", keyword) for keyword in keywords)
    duration = (ContinuousEffectDuration.ZONE_OBJECT if zone_object or triggered_grant is not None
                else ContinuousEffectDuration.UNTIL_END_OF_TURN)
    if triggered_grant is not None:
        from .ability_fragments import ability_fragment_to_dict

        operations += (ContinuousOperation("add_ability_fragment", ability_fragment_to_dict(triggered_grant)),)
    grant = create_resolution_continuous_effect(
        host, source=source, targets=targets, layer=Layer.ABILITY, sublayer="6",
        operations=operations, duration=duration,
    )
    if grant is None:
        raise ValueError("Created-token haste requires the resolution continuous-effect owner")


def _commit_resolved_token_specs(
    host: TokenCreationHost,
    controller: str,
    *,
    resolved: ResolvedTokenSpecs,
    base_name: str,
    base_quantity: int,
    reason: str,
    role_timestamp_order: Sequence[int] | None = None,
    mixed_role_timestamps: bool = False,
    token_cleanup: CreatedTokenCleanupPlan | None = None,
    copied_aura_selections: Sequence[CopiedAuraTokenSelection] | None = None,
    post_entry_haste_source: "ResolutionEffectSource | None" = None,
    post_entry_triggered_grant: GrantedTriggeredAbilitySpec | None = None,
    post_entry_haste_zone_object: bool = False,
    accepted_groups: list[str | None] | None = None,
) -> list[str]:
    resolved_specs = _preflight_aura_token_specs(
        host, controller, resolved.specs, copied_aura_selections=copied_aura_selections,
        seal_identity=True,
    )
    if accepted_groups is not None:
        resolved_specs, groups = _detach_creation_groups(resolved_specs)
        accepted_groups.extend(groups)
    if resolved.specs and not resolved_specs:
        return []
    creation_timestamp = (
        host.state.timestamp_sequence + 1 if resolved_specs else 0
    )
    plans = _prepare_token_objects(
        host,
        controller,
        resolved_specs,
        creation_timestamp=creation_timestamp,
    )
    if role_timestamp_order is not None:
        from .role_token_creation import ordered_role_plans
        plans = ordered_role_plans(plans, role_timestamp_order, creation_timestamp, mixed=mixed_role_timestamps)
    try:
        plans, prepared_counters, prepared_entries = _prepare_token_entry_counters(
            host, controller, plans, resolved.remaining_selections,
        )
    except CounterPlacementError as exc:
        raise TokenCreationError(str(exc)) from exc
    created, applied_components, counter_results = _commit_prepared_token_entries(
        host, controller, plans,
        creation_timestamp=creation_timestamp,
        prepared_counters=prepared_counters,
        prepared_entries=prepared_entries,
        ordered_role_timestamps=role_timestamp_order is not None,
        reason=reason,
    )
    from .token_copy_runtime import finish_copy_aftercare
    publish_token_creations(
        host,
        (CommittedTokenCreation(
            controller, tuple(created), base_name, base_quantity, tuple(applied_components), resolved.journal,
        ),),
        reason=reason,
        prepared_counters=prepared_counters, counter_results=counter_results,
    )
    # A separate subsequent grant is not an entry modification. Discovery
    # remains deferred; this does not introduce priority or an SBA checkpoint.
    finish_copy_aftercare(host, controller, created)
    if post_entry_haste_source is not None:
        grant_haste_to_created_tokens(host, post_entry_haste_source,
            tuple(host.state.cards[oid] for oid in created), triggered_grant=post_entry_triggered_grant,
            zone_object=post_entry_haste_zone_object)
    if token_cleanup is not None and (created or not post_entry_haste_zone_object):
        schedule_created_token_cleanup(host, controller, (host.state.cards[oid] for oid in created), token_cleanup.spec,
            label='Token cleanup', source=token_cleanup.source, source_binding=token_cleanup.source_binding)
    return [host.state.cards[object_id].ref for object_id in created]


def _departed_creator(host: TokenCreationHost, seat: str) -> bool:
    """CR 800.4b,d. Unknown seats remain errors in the producer."""
    return seat in host.state.players and host.state.players[seat].in_game is False


def create_tokens(
    host: TokenCreationHost,
    controller: str,
    *,
    name: str,
    quantity: int = 1,
    tapped: bool = False,
    attacking: str | Sequence[str] | None = None,
    attacking_groups: Sequence[str] = (),
    battle_protector: str | None = None,
    copy_of: str | None = None,
    copy_source_zone: str = "battlefield",
    copy_snapshot: Mapping[str, Any] | None = None,
    characteristics: Mapping[str, Any] | None = None,
    temporary_keywords: Sequence[str] = (),
    aura_target_ref: str | None = None,
    reason: str = "token effect",
    origin: TokenCreationOrigin = TokenCreationOrigin.RESOLUTION,
    replacement_selections: Sequence[
        str | None | Mapping[str, Any]
    ] = (),
    effect_entry_counters: Sequence[EffectEntryCounter] = (),
    token_cleanup: CreatedTokenCleanupPlan | None = None,
    copied_aura_selections: Sequence[CopiedAuraTokenSelection] | None = None,
    post_entry_haste_source: "ResolutionEffectSource | None" = None,
    post_entry_triggered_grant: GrantedTriggeredAbilitySpec | None = None,
    post_entry_haste_zone_object: bool = False,
) -> list[str]:
    """Resolve creation replacements, commit tokens, and emit enter events."""

    if not isinstance(effect_entry_counters,(list,tuple)) or any(
            not isinstance(value,EffectEntryCounter) for value in effect_entry_counters):
        raise TokenCreationError('Token entry counters require typed effect instructions')
    if _departed_creator(host, controller):
        return []
    host._require_seat(controller, in_game=True)
    if post_entry_haste_zone_object and (post_entry_haste_source is None or token_cleanup is None):
        raise TokenCreationError("A persistent haste grant requires the resolving source and its cleanup plan")
    if post_entry_triggered_grant is not None:
        from .ability_fragments import GrantedTriggeredAbilitySpec

        if (post_entry_haste_source is None or token_cleanup is None
                or not isinstance(post_entry_triggered_grant, GrantedTriggeredAbilitySpec)):
            raise TokenCreationError("A created-token trigger requires its typed post-entry grant and cleanup")
    if token_cleanup is not None:
        try:token_cleanup = capture_created_token_cleanup(host, token_cleanup, controller=controller)
        except (ValueError,TypeError) as exc:raise TokenCreationError(str(exc)) from exc
    if quantity < 0:
        raise TokenCreationError("Token quantity cannot be negative")
    expanded_assignments = (
        tuple(attacking)
        if attacking_groups and isinstance(attacking, (list, tuple))
        else ()
    )
    token_specs, created_types, created_subtypes, sources = (
        _token_specification_inputs(
            host,
            controller,
            name=name,
            quantity=quantity,
            tapped=tapped,
            attacking=(None if attacking_groups else attacking),
            attacking_groups=attacking_groups,
            battle_protector=battle_protector,
            copy_of=copy_of,
            copy_source_zone=copy_source_zone,
            copy_snapshot=copy_snapshot,
            characteristics=characteristics,
            temporary_keywords=temporary_keywords,
            aura_target_ref=aura_target_ref,
            effect_entry_counters=effect_entry_counters,
        )
    )
    if not token_specs:
        return []
    replacement_effects = _token_replacement_effects(
        host,
        controller,
        created_types,
        created_subtypes,
        sources,
    )
    resolved = _resolved_token_specs(
        host,
        controller,
        quantity=quantity,
        token_specs=token_specs,
        created_types=created_types,
        created_subtypes=created_subtypes,
        replacement_effects=replacement_effects,
        origin=origin,
        replacement_selections=replacement_selections,
    )
    resolved_specs = (
        _assign_expanded_attacking_destinations(
            resolved.specs,
            expanded_assignments,
        )
        if attacking_groups
        else resolved.specs
    )
    return _commit_resolved_token_specs(
        host,
        controller,
        resolved=ResolvedTokenSpecs(
            specs=resolved_specs,
            journal=resolved.journal,
            remaining_selections=resolved.remaining_selections,
        ),
        base_name=name,
        base_quantity=quantity,
        reason=reason,
        token_cleanup=token_cleanup,
        copied_aura_selections=copied_aura_selections,
        post_entry_haste_source=post_entry_haste_source,
        post_entry_triggered_grant=post_entry_triggered_grant,
        post_entry_haste_zone_object=post_entry_haste_zone_object,
    )


def create_grouped_tokens(
    host: TokenCreationHost,
    controller: str,
    *,
    groups: Sequence[str],
    name: str = "",
    copy_of: str | None = None,
    copy_source_zone: str = "battlefield",
    copy_snapshot: Mapping[str, Any] | None = None,
    characteristics: Mapping[str, Any] | None = None,
    temporary_keywords: Sequence[str] = (),
    reason: str = "grouped token effect",
    origin: TokenCreationOrigin = TokenCreationOrigin.RESOLUTION,
    replacement_selections: Sequence[
        str | None | Mapping[str, Any]
    ] = (),
) -> GroupedTokenCreation:
    """Create one replacement-aware token event while retaining group identity."""

    normalized_groups = tuple(groups)
    if not normalized_groups or any(
        type(value) is not str or not value for value in normalized_groups
    ):
        raise TokenCreationError(
            "Grouped token creation requires nonempty string groups"
        )
    if len(normalized_groups) != len(set(normalized_groups)):
        raise TokenCreationError("Grouped token creation groups must be unique")
    if _departed_creator(host, controller):
        return GroupedTokenCreation(refs=(), grouped_refs=())
    host._require_seat(controller, in_game=True)
    token_specs, created_types, created_subtypes, sources = (
        _token_specification_inputs(
            host,
            controller,
            name=name,
            quantity=len(normalized_groups),
            tapped=False,
            attacking=None,
            attacking_groups=normalized_groups,
            battle_protector=None,
            copy_of=copy_of,
            copy_source_zone=copy_source_zone,
            copy_snapshot=copy_snapshot,
            characteristics=characteristics,
            temporary_keywords=temporary_keywords,
            aura_target_ref=None,
        )
    )
    if not token_specs:
        return GroupedTokenCreation(refs=(), grouped_refs=())
    replacement_effects = _token_replacement_effects(
        host,
        controller,
        created_types,
        created_subtypes,
        sources,
    )
    resolved = _resolved_token_specs(
        host,
        controller,
        quantity=len(normalized_groups),
        token_specs=token_specs,
        created_types=created_types,
        created_subtypes=created_subtypes,
        replacement_effects=replacement_effects,
        origin=origin,
        replacement_selections=replacement_selections,
    )
    expanded_groups: list[str | None] = []
    refs = tuple(
        _commit_resolved_token_specs(
            host,
            controller,
            resolved=resolved,
            accepted_groups=expanded_groups,
            base_name=name,
            base_quantity=len(normalized_groups),
            reason=reason,
        )
    )
    if len(refs) != len(expanded_groups):
        raise TokenCreationError(
            "Grouped token identities changed before commit"
        )
    return GroupedTokenCreation(
        refs=refs,
        grouped_refs=tuple(
            (ref, group)
            for ref, group in zip(refs, expanded_groups)
            if group is not None
        ),
    )


def create_distributed_tokens(
    host: TokenCreationHost,
    creators: Sequence[str],
    *,
    token: Mapping[str, Any],
    stack_ref: str,
    reason: str,
    creator_quantities: Sequence[int] = (),
    copy_of: str | None = None,
    copy_snapshot: Mapping[str, Any] | None = None,
    origin: TokenCreationOrigin = TokenCreationOrigin.RESOLUTION,
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
) -> list[str]:
    """Prepare all creators' replacements and commit one simultaneous entry."""
    from .replacement_effects import ReplacementEventBatch, advance_replacement_batch
    from .semantic_runtime.token_replacements import token_creation_replacement_event
    from .token_copy_runtime import finish_copy_aftercare

    if (copy_of is None) != (copy_snapshot is None) or copy_of is not None and (
            type(copy_of) is not str or not copy_of or not isinstance(copy_snapshot, Mapping)):
        raise TokenCreationError('Distributed copies need one sealed model and snapshot')
    if not creators:
        return []
    if len(set(creators)) != len(creators):
        raise TokenCreationError("Token creators must be distinct")
    name = token["name"]
    quantities = (dict(zip(creators, creator_quantities, strict=True)) if creator_quantities
                  else dict.fromkeys(creators, token["quantity"]))
    # Bind quantities before removing recipients so a survivor never
    # inherits the quantity of an absent member of the original batch.
    creators = tuple(seat for seat in creators if not _departed_creator(host, seat))
    if not creators:
        return []
    apnap = tuple(host.apnap_order())
    if tuple(creators) != tuple(seat for seat in apnap if seat in creators):
        raise TokenCreationError("Token creators must be distinct and in current APNAP order")
    events = []
    effects = {}
    for creator in creators:
        host._require_seat(creator, in_game=True)
        specs, types, subtypes, sources = _token_specification_inputs(
            host, creator, name=name, quantity=quantities[creator], tapped=token.get("tapped", False),
            characteristics=token["characteristics"], attacking=None, attacking_groups=(),
            battle_protector=None, copy_of=copy_of, copy_source_zone="battlefield",
            copy_snapshot=copy_snapshot, temporary_keywords=(), aura_target_ref=None,
        )
        if not specs:
            continue
        creator_effects = _token_replacement_effects(host, creator, types, subtypes, sources)
        specs, types, subtypes = _seal_creation_type_lines(host, creator, specs, creator_effects, types, subtypes)
        events.append(token_creation_replacement_event(
            origin=origin,
            event_id=f"token.create:distributed:{stack_ref}:{creator}",
            controller=creator, tokens=specs, created_types=types, created_subtypes=subtypes,
        ))
        for effect in creator_effects:
            if effects.setdefault(effect.effect_id, effect) != effect:
                raise TokenCreationError("Distributed token replacement authority disagrees")
    if not events:
        return []
    available_effects = tuple(effects.values())
    progress = advance_replacement_batch(
        ReplacementEventBatch(f"replacement:token.create:distributed:{stack_ref}", tuple(events), apnap),
        available_effects, selections=tuple(replacement_selections), require_all_selections=False,
    )
    if progress.pending is not None:
        raise DistributedTokenChoiceRequired(batch=progress.batch, effects=available_effects, pending=progress.pending)

    creation_timestamp = host.state.timestamp_sequence + 1
    plans: list[PreparedTokenObject] = []
    controllers: dict[str, str] = {}
    creations: list[CommittedTokenCreation] = []
    for event in progress.batch.events:
        creator = event.affected_player
        resolved = _preflight_aura_token_specs(host, creator, event.payload["tokens"], seal_identity=True)
        if event.payload["tokens"] and not resolved:
            continue
        group = _prepare_token_objects(
            host, creator, resolved,
            creation_timestamp=creation_timestamp, reference_offset=len(plans),
        )
        objects = tuple(plan.object_id for plan in group)
        plans.extend(group)
        controllers.update({object_id: creator for object_id in objects})
        creations.append(CommittedTokenCreation(
            creator, objects, name, quantities[creator], tuple(_committed_replacement_components(group)),
            tuple(selection for selection in progress.batch.journal if selection.event_id == event.event_id),
        ))
    if not creations:
        return []
    remaining = replacement_selections[progress.consumed_selections:]
    try:
        entry_plans, prepared_counters, prepared_entries = _prepare_token_entry_counters(
            host, creators[0], plans, remaining, controllers=controllers,
        )
    except ReplacementChoiceRequired as required:
        raise DistributedTokenChoiceRequired(
            batch=required.batch, effects=required.effects, pending=required.pending,
            earlier=public_replacement_labels(progress.batch, available_effects),
        ) from required
    except CounterPlacementError as exc:
        raise TokenCreationError(str(exc)) from exc
    created, _components, counter_results = _commit_prepared_token_entries(
        host, creators[0], entry_plans, creation_timestamp=creation_timestamp,
        prepared_counters=prepared_counters, prepared_entries=prepared_entries,
        reason=reason, controllers=controllers,
    )
    publish_token_creations(host, creations, reason=reason, prepared_counters=prepared_counters, counter_results=counter_results)
    for creation in creations:
        finish_copy_aftercare(host, creation.controller, creation.objects)
    return [host.state.cards[object_id].ref for object_id in created]


def create_token_batch(
    host: TokenCreationHost,
    controller: str,
    *,
    tokens: Sequence[Mapping[str, Any]],
    reason: str = "token effect",
    origin: TokenCreationOrigin = TokenCreationOrigin.RESOLUTION,
    replacement_selections: Sequence[
        str | None | Mapping[str, Any]
    ] = (),
) -> list[str]:
    """Create two or three fixed token definitions as one event."""

    if _departed_creator(host, controller):
        return []
    host._require_seat(controller, in_game=True)
    if not isinstance(tokens, (list, tuple)) or not 2 <= len(tokens) <= 3:
        raise TokenCreationError(
            "Fixed token batches require two or three definitions"
        )
    normalized_specs: list[Mapping[str, Any]] = []
    created_types: set[str] = set()
    created_subtypes: set[str] = set()
    replacement_sources: dict[str, Any] = {}
    base_quantity = 0
    for index, supplied in enumerate(tokens):
        if not isinstance(supplied, Mapping):
            raise TokenCreationError(
                f"Token batch definition {index} must be an object"
            )
        allowed = {"name", "quantity", "characteristics", "tapped"}
        unknown = sorted(set(supplied) - allowed)
        if unknown:
            raise TokenCreationError(
                "Token batch definition has unknown fields: "
                + ", ".join(unknown)
            )
        name = supplied.get("name")
        quantity = supplied.get("quantity")
        characteristics = supplied.get("characteristics")
        tapped = supplied.get("tapped", False)
        if type(name) is not str or not name.strip():
            raise TokenCreationError(
                "Token batch definition requires a nonempty name"
            )
        if type(quantity) is not int or quantity < 1:
            raise TokenCreationError(
                "Token batch definition quantity must be positive"
            )
        if not isinstance(characteristics, Mapping):
            raise TokenCreationError(
                "Token batch definition requires characteristics"
            )
        if type(tapped) is not bool:
            raise TokenCreationError(
                "Token batch tapped state must be boolean"
            )
        members, types, subtypes, sources = _token_specification_inputs(
            host, controller, name=name.strip(), quantity=quantity, tapped=tapped,
            attacking=None, attacking_groups=(), battle_protector=None,
            copy_of=None, copy_source_zone="battlefield", copy_snapshot=None,
            characteristics=characteristics, temporary_keywords=(), aura_target_ref=None,
        )
        if not members:
            continue
        created_types.update(types)
        created_subtypes.update(subtypes)
        replacement_sources.update({source.object_id: source for source in sources})
        base_quantity += quantity
        normalized_specs.extend(members)
    return _create_token_specs(
        host,
        controller,
        token_specs=tuple(normalized_specs),
        created_types=created_types,
        created_subtypes=created_subtypes,
        replacement_sources=tuple(replacement_sources.values()),
        base_name="fixed token batch",
        base_quantity=base_quantity,
        reason=reason,
        origin=origin,
        replacement_selections=replacement_selections,
    )
