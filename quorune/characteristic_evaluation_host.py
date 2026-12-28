from __future__ import annotations
from .characteristic_query_boundary_model import BATTLEFIELD_FRONT_FACE_VERSION, public_zone_front_faces_enabled
from .entry_copy import copiable_oracle_id
from .native_rules import native as _native
from .transaction_snapshot import frozen_snapshot_protocol
from .ring_effects import ring_legendary_effects
from .ring_state import current_ring_rule_views
from weakref import WeakKeyDictionary

from .characteristic_read_frames import (
    CHARACTERISTIC_SELECTION_MISS, CharacteristicReadHost, DetachedLibraryEvaluation,
    _copy_root_read, cached_characteristic_selection, memoized_characteristic_read,
    read_characteristic_field, read_compiled_characteristics, read_frame_cached_snapshot,
    read_object_query_characteristics, seed_characteristic_snapshot, select_owned_characteristics,
)
from .continuous_stat_operations import has_expiring_stat_effect

import copy
from functools import partial
from inspect import getattr_static
from types import MappingProxyType, MethodType
from typing import Any, Mapping, Sequence

from .carddb_characteristics import is_normal_printing, separate_custom_display_text
from .card_programs.runtime import (
    collect_card_program_continuous_effects,
    fixed_public_state_condition_matches,
)
from .composition_characteristics import tracks_copied_static_instances
from .continuous_conditions import (
    GREATEST_CREATURE_POWER_FACTS, FixedPublicStateConditionKind, FixedPublicStateConditionSpec,
)
from .ability_fragments import (
    CURRENT_ABILITY_FRAGMENT_COVERAGE,
    GrantedTriggeredAbilitySpec,
    StaticComponentScopeSpec,
    StaticComponentSpec,
    ability_fragment_from_dict,
    ability_fragment_to_dict,
    canonical_ability_fragments,
    static_component_parts,
    static_component_keys,
    static_component_keys_from_canonical,
)
from .ability_fragment_host import AbilityFragmentHostMixin
from .characteristic_evaluation import LiveCharacteristics, evaluate_card_characteristics
from .abilities import activation_wire, compiled_activation_models
from .compiled_ability_fragments import stock_static_catalog_is_empty
from .continuous_effects import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousEffectRelation,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from .continuous_effect_state import active_resolution_effects, stack_resolution_effects
from .dynamic_characteristics import (
    apply_dynamic_characteristic_fragments,
    query_characteristic_count,
)
from .errors import GameRuleError
from .model import CardInstance
from .rules.object_continuation import STATIC_ABILITY_CONTINUATION_FIELD
from .rules.source_speed_designations import current_source_designations
from .object_query import ObjectQueryResult, object_query_result
from .semantic_runtime.ability_fragments import fragments_from_descriptors
from .semantics import SemanticRegistry, has_stock_slots


def _ring_characteristic_effects(host, maximum_layer: Layer | None = None):
    includes_type = maximum_layer is None or maximum_layer >= Layer.TYPE
    return memoized_characteristic_read(
        host, ("ring-legendary-effects", includes_type),
        lambda: ring_legendary_effects(current_ring_rule_views(host), maximum_layer=maximum_layer),
        immutable=True,
    )


def _registered_static_component(semantics, oracle_id, presence):
    generation = getattr(semantics, "_oracle_lookup_identity", None)
    key = (generation, oracle_id) if generation is not None and type(oracle_id) is str else None
    cached = presence.get(key)
    if cached is not None:
        return cached
    found = _native.static_component_program_present(
        semantics.programs_for_oracle(oracle_id), CURRENT_ABILITY_FRAGMENT_COVERAGE,
    ) or _native.static_component_program_present(
        semantics.runtime_handler_programs_for_oracle(
            oracle_id, active_zone="battlefield", event="characteristics.evaluate",
        ),
        CURRENT_ABILITY_FRAGMENT_COVERAGE,
    )
    if key is not None:
        presence[key] = found
    return found

_STATIC_COMPONENT_PRESENCE_OPERATIONS = frozenset(
    {
        "set_captured_text_box",
        "add_ability_fragment",
        "remove_ability_fragment",
        "remove_all_abilities",
        "set_basic_land_types",
    }
)


def _static_component_presence_effects(
    effects: Sequence[ContinuousEffect],
) -> tuple[ContinuousEffect, ...]:
    changes = tuple(
        effect
        for effect in effects
        if any(
            operation.op in _STATIC_COMPONENT_PRESENCE_OPERATIONS
            for operation in effect.operations
        )
    )
    if not changes:
        return ()
    # Earlier type changes can alter the affected sets of ability changes.
    return tuple(effect for effect in effects if effect in changes or effect.layer<=Layer.TYPE)


def _only_trigger_grants(effects: Sequence[ContinuousEffect]) -> bool:
    """Recognize ambient changes that cannot alter the plain source's static components."""
    for effect in effects:
        if effect.layer is Layer.TYPE and all(operation.op == "add_types" for operation in effect.operations):
            # The preceding type additions may change recipients of a trigger
            # grant, but cannot change which static fragments a plain card has.
            continue
        if not (
            effect.layer is Layer.ABILITY
            and effect.origin is ContinuousEffectOrigin.STATIC_ABILITY
            and effect.duration is ContinuousEffectDuration.WHILE_SOURCE_PRESENT
            and effect.relation is ContinuousEffectRelation.NONE
            and not effect.characteristic_defining
            and not effect.depends_on
            and effect.recipient_scope_anchor is None
            and all(
                operation.op == "add_ability_fragment"
                and isinstance(
                    ability_fragment_from_dict(operation.value), GrantedTriggeredAbilitySpec,
                )
                for operation in effect.operations
            )
        ):
            return False
    return bool(effects)


_STOCK_RUNTIME_HANDLER_READ = SemanticRegistry.runtime_handler_programs_for_oracle
_STOCK_RUNTIME_HANDLER_CODE = _STOCK_RUNTIME_HANDLER_READ.__code__
_STATIC_CATALOG_READERS = frozenset({
    "_read_compiled_base", "_compiled_base_characteristics", "_compiled_ability_fragment_dicts", "card_record",
})


def _uses_stock_static_catalog(host):
    from .engine import _STOCK_LIVE_OBSERVER_READERS, _uses_stock_live_observer_host

    if not _uses_stock_live_observer_host(host):
        return False
    registry = host.semantics
    return (
        type(registry) is SemanticRegistry and registry.runtime_handler_compatibility_enabled is False
        and type(registry._programs) is dict
        and getattr_static(registry, "runtime_handler_programs_for_oracle") is _STOCK_RUNTIME_HANDLER_READ
        and _STOCK_RUNTIME_HANDLER_READ.__code__ is _STOCK_RUNTIME_HANDLER_CODE
        and all(type(read) is MethodType and read.__self__ is host
                and read.__func__ is reader and reader.__code__ is code
                for name, reader, code in _STOCK_LIVE_OBSERVER_READERS if name in _STATIC_CATALOG_READERS
                for read in (getattr(host, name),))
    )


def _stock_printed_fragment_catalog_is_empty(semantics, source, record):
    return is_normal_printing(record, source.oracle_id) and stock_static_catalog_is_empty(
        semantics, source, source.oracle_id,
    )


_PLAIN_TOKEN_COPY_FIELDS = frozenset({
    "name", "mana_cost", "mana_value", "type_line", "oracle_text", "executable_oracle_text",
    "colors", "power", "toughness", "loyalty", "defense", "keywords", "produced_mana",
    "ability_fragments", "activated_abilities",
})


def _plain_copied_token_components(source: CardInstance) -> tuple | None:
    """Get the copied layer-one components when no other layer can change them."""
    annotations = source.annotations
    overrides = annotations.get("copy_overrides")
    if (
        not source.is_token or source.active_face is not None or source.face_down
        or source.permanent_composition is not None or source.shared_type_doors is not None
        or source.attachments or source.attached_to or source.temporary_keywords
        or source.counters or source.suspected_at is not None
        or annotations.get("token_copy_value_version") != 1
        or set(annotations) - {"copied_from", "copy_overrides", "token_copy_value_version"}
        or not isinstance(overrides, Mapping) or set(overrides) - _PLAIN_TOKEN_COPY_FIELDS
        or "ability_fragments" not in overrides
    ):
        return None
    fragments = canonical_ability_fragments(overrides["ability_fragments"])
    return fragments if all(isinstance(fragment, (StaticComponentSpec, StaticComponentScopeSpec))
                            for fragment in fragments) else None


def _carries_query_power_toughness_definition(
    card: CardInstance,
    base: Mapping[str, Any],
) -> bool:
    """Detect the all-zone fragment without forcing every zone object layered."""

    from .characteristic_evaluation import _annotation_terms, _definition_fragments
    from .characteristic_fragments import QueryPowerToughnessDefinitionSpec

    overrides, _, _ = _annotation_terms(card)
    return any(
        isinstance(fragment, QueryPowerToughnessDefinitionSpec)
        for fragment in _definition_fragments(base, overrides)
    )


def text_definition_effects(card, state, effects, context, *, ignore_face_down):
    """Rebuild intrinsic type and color definitions from the visible layer-three face."""
    from . import characteristic_evaluation as rules
    from .continuous_effects import evaluate_continuous_effects

    transfers = {effect.effect_id for effect in effects if effect.layer == Layer.TEXT
                 and any(op.op in {"transfer_text", "set_captured_text_box"} for op in effect.operations)}
    if not transfers:
        return effects
    # Use the same applicability, ordering and two-object visibility checks
    # as the final pass. Layer-six grants have no input to this projection.
    early = evaluate_continuous_effects(
        copy.deepcopy(state), [effect for effect in effects if effect.layer <= Layer.TEXT],
        context={key: value for key, value in context.items() if key != "type_order"},
    )
    if transfers.isdisjoint(early.applied_effects):
        return effects
    fragments = canonical_ability_fragments(early.characteristics["ability_fragments"])
    rebuilt = rules._object_continuous_effects(
        card, {}, (), (),
        has_all_creature_types_definition=rules.defines_all_creature_types(fragments),
        has_all_nonbasic_land_types_definition=any(
            isinstance(fragment, rules.AllNonbasicLandTypesDefinitionSpec) for fragment in fragments
        ),
        has_colorless_definition=any(
            isinstance(fragment, rules.ColorlessCharacteristicDefinitionSpec) for fragment in fragments
        ),
        has_all_colors_definition=rules._has_all_colors_definition(fragments),
        fixed_creature_subtypes=rules._fixed_creature_subtypes(fragments),
        ignore_face_down=ignore_face_down,
    )

    def intrinsic(effect):
        return (effect.source_id == card.object_id and effect.characteristic_defining
                and effect.layer in (Layer.TYPE, Layer.COLOR)
                and effect.duration == ContinuousEffectDuration.ZONE_OBJECT)

    return [*[effect for effect in rebuilt if intrinsic(effect)],
            *[effect for effect in effects if not intrinsic(effect)]]


def _catalog_for_names(host, effects):
    from .continuous_effects import OracleNameIndex

    if any(effect.layer is Layer.TEXT and op.op == "add_oracle_names"
           for effect in effects for op in effect.operations):
        return OracleNameIndex.from_catalog(getattr(host, "card_db", None))
    return None


class CharacteristicEvaluationHostMixin:
    """Keep authoritative effective-characteristic integration out of the kernel."""

    def _fixed_public_state_condition_holds(
        self,
        source: CardInstance,
        condition: FixedPublicStateConditionSpec,
        *,
        require_available: bool = False,
    ) -> bool:
        if (condition.kind is FixedPublicStateConditionKind.CONTROLLER_CREATURE_NUMERIC_EXISTS
                or condition.kind is FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY
                and condition.predicate is not None and condition.predicate.numeric_characteristic is not None):
            from .object_query import object_query_result
            def current_numeric_object(card):
                effective = read_object_query_characteristics(self, card)
                return object_query_result(card, effective,
                    type_parts=self._type_parts(str(effective.get('type_line') or '')), known_to_actor=True,
                    attached_to_ref=None)
            return fixed_public_state_condition_matches(self.state, source, condition,
                public_object_resolver=current_numeric_object, quantity_resolver=None,
                require_available=require_available)
        needs_effective_power = any(
            leaf.kind is FixedPublicStateConditionKind.PUBLIC_POWER_AGGREGATE_AT_LEAST
            or leaf.fact in GREATEST_CREATURE_POWER_FACTS
            for leaf in condition.leaf_conditions()
        )
        return fixed_public_state_condition_matches(
            self.state,
            source,
            condition,
            public_object_resolver=partial(
                self._public_object_query_result,
                _enforce_static_component_applicability=True,
                _maximum_layer=None if needs_effective_power else Layer.COLOR,
            ),
            quantity_resolver=partial(
                query_characteristic_count,
                self,
                _enforce_static_component_applicability=True,
            ),
            require_available=require_available,
        )

    def _type_effect_order_for_recipients(self, card, base, runtime_effects, *, ignore_face_down):
        """Read one battlefield order for a modifier that retains its first-layer recipients."""
        from .characteristic_evaluation import battlefield_type_dependency_view
        from .continuous_type_dependencies import battlefield_type_effect_order

        local_ids = {effect.effect_id for effect in active_resolution_effects(self.state, card)}
        shared = tuple(effect for effect in runtime_effects if effect.layer <= Layer.TYPE
                       and effect.effect_id not in local_ids)
        prospective = self.state.cards.get(card.object_id) is not card
        key = ("type-recipient-board-order", tuple(effect.effect_id for effect in shared),
               id(card) if prospective or ignore_face_down else None, ignore_face_down)

        def prepare():
            members = tuple(value for value in self.state.cards.values()
                            if value.object_id != card.object_id and value.zone == "battlefield")
            views = []
            for member in (card, *members):
                data = base if member is card else self._read_compiled_base(member)
                local = active_resolution_effects(self.state, member)
                views.append(battlefield_type_dependency_view(
                    member, data, runtime_effects=(*local, *shared),
                    text_subject_reader=self._visible_text_subjects,
                    oracle_name_index=_catalog_for_names(self, (*local, *shared)),
                    ignore_face_down=(member is card and ignore_face_down),
                    linked_exile_resolver=self._resolve_linked_exile_characteristics,
                    dependency_order_version=getattr(self.state, 'continuous_dependency_order_version', None),
                ))
            return battlefield_type_effect_order(views)

        return memoized_characteristic_read(self, key, prepare, identity=card if prospective else None)

    def _visible_text_subjects(self, mode, recipient, donor):
        """Resolve both identities before reading either public pre-text face."""
        from .continuous_effect_model import TextTransfer
        from .characteristic_evaluation import _base_characteristic_state, _card_characteristic_query_context
        from .continuous_effects import VisibleTextSubjects

        cards = {}
        for key, is_donor in ((recipient, False), (donor, True)):
            card = self.state.cards.get(key.object_id)
            zones = ("battlefield", "graveyard") if (
                is_donor and mode is TextTransfer.FULL_TEXT
            ) else ("battlefield",)
            if (card is None or card.logical_object_id != key.logical_object_id
                    or card.zone not in zones or card.face_down or card.phased_out):
                return VisibleTextSubjects({}, {})
            cards[key] = card
        def public_context(card):
            # Reading through color here would enter the transfer again.
            enchanted, equipped, modified = (
                self._attachment_public_state(card, _maximum_layer=Layer.CONTROL,
                                              _enforce_static_component_applicability=False)
                if card.zone == "battlefield" else (False, False, False)
            )
            return _card_characteristic_query_context(
                card, enchanted=enchanted, equipped=equipped, modified=modified,
            )

        return VisibleTextSubjects({
            key: _base_characteristic_state(
                card, self._effective_card_evaluation(
                    card, maximum_layer=Layer.CONTROL,
                    _enforce_static_component_applicability=False,
                ), resolve_undefined_stats=False,
            ) for key, card in cards.items()
        }, {key: public_context(card) for key, card in cards.items()})

    def _apply_layered_characteristic_annotations(
        self,
        card: CardInstance,
        base: Mapping[str, Any],
        *,
        runtime_effects: Sequence[ContinuousEffect] = (),
        ignore_face_down: bool = False,
        maximum_layer: Layer | None = None,
        include_base_power: bool = False,
        enchanted: bool = False,
        equipped: bool = False,
        modified: bool = False,
        _enforce_static_component_applicability: bool = True,
        temporary_pt: dict[str, int | None] | None = None,
        display_effects: list[ContinuousEffect] | None = None,
        _retain_unlayered_library: bool = False,
        _retain_activated_models: bool = False,
    ) -> dict[str, Any] | DetachedLibraryEvaluation:
        """Delegate CR 613 evaluation to its rules-owned subsystem."""

        query_layer_reached = (
            maximum_layer is None or maximum_layer >= Layer.ABILITY
        )
        resolver = (
            partial(
                query_characteristic_count,
                self,
                card,
                _enforce_static_component_applicability=(
                    _enforce_static_component_applicability
                ),
            )
            if query_layer_reached
            and (
                card.zone == "battlefield"
                or _carries_query_power_toughness_definition(card, base)
            )
            else None
        )
        type_deps_mod = _get_type_deps_mod()

        type_order = (
            self._type_effect_order_for_recipients(card,base,runtime_effects,ignore_face_down=ignore_face_down)
            if card.zone == "battlefield" and (maximum_layer is None or maximum_layer >= Layer.TYPE)
            and any(type_deps_mod.uses_live_type_dependencies(effect) for effect in runtime_effects)
            else None
        )
        evaluate = evaluate_card_characteristics
        # Use only the sealed physical choice. The union used in deck
        # construction is never a characteristic of either commander.
        if ((maximum_layer is None or maximum_layer >= Layer.COLOR)
                and (getattr(self.state, "_draft_colors", ()) or getattr(self.state, "_registered_reveals", ()))
                and card.zone not in {"outside_game", "outside"}
                and (not card.face_down or ignore_face_down)
                and not card.annotations.get("copy_overrides") and card.permanent_composition is None):
            from .designated_construction import registered_color

            chosen = registered_color(self.state, self.card_db, card.object_id)
            if chosen is not None:
                runtime_effects = (*runtime_effects, ContinuousEffect(
                    effect_id=f"{card.object_id}:registered-color-definition",
                    source_id=card.object_id, layer=Layer.COLOR, sublayer="5", timestamp=0,
                    operations=(ContinuousOperation("set_colors", [chosen]),),
                    characteristic_defining=True, duration=ContinuousEffectDuration.ZONE_OBJECT,
                ))
        if ((maximum_layer is None or maximum_layer >= Layer.COLOR)
                and card.is_commander
                and card.zone not in {"outside_game", "outside"}
                and (not card.face_down or ignore_face_down)
                and not card.is_token and not card.is_spell_copy
                and not card.annotations.get("copy_overrides") and card.permanent_composition is None):
            from .semantic_runtime.mana_casting_07_runtime import clara_chosen_color_for_card

            clara_color = clara_chosen_color_for_card(card)
            if clara_color is not None:
                runtime_effects = (*runtime_effects, ContinuousEffect(
                    effect_id=f"{card.object_id}:clara-pregame-color-definition",
                    source_id=card.object_id, layer=Layer.COLOR, sublayer="5", timestamp=0,
                    operations=(ContinuousOperation("set_colors", [clara_color]),),
                    characteristic_defining=True, duration=ContinuousEffectDuration.ZONE_OBJECT,
                ))
        if (maximum_layer is None or maximum_layer >= Layer.TEXT) and any(
            effect.layer is Layer.TEXT and any(
                op.op in {"transfer_text", "set_captured_text_box", "add_oracle_names"} for op in effect.operations
            ) for effect in runtime_effects
        ):
            evaluate = partial(
                evaluate, text_subject_reader=self._visible_text_subjects,
                oracle_name_index=_catalog_for_names(self, runtime_effects),
            )
        if _retain_unlayered_library or _retain_activated_models:
            evaluate = partial(
                evaluate, _retain_unlayered_library=_retain_unlayered_library,
                _retain_activated_models=_retain_activated_models,
            )
        if display_effects is not None:
            evaluate = partial(evaluate, display_effects=display_effects)
        # The host projects stats after dynamic fragments, except when
        # reading printed entry characteristics or intermediate layers.
        evaluated = evaluate(
            card,
            base,
            _defer_live_stats=True,
            runtime_effects=runtime_effects,
            ignore_face_down=ignore_face_down,
            query_count_resolver=resolver,
            maximum_layer=maximum_layer,
            include_base_power=include_base_power,
            enchanted=enchanted,
            equipped=equipped,
            modified=modified,
            active_player=self.state.active_player,
            type_order=type_order,
            linked_exile_resolver=self._resolve_linked_exile_characteristics,
            dependency_order_version=getattr(self.state, 'continuous_dependency_order_version', None),
            temporary_pt=temporary_pt,
        )
        # The detached result has empty annotations, so the custom-display
        # adapter would only allocate another dictionary.
        if _retain_unlayered_library and type(evaluated) is DetachedLibraryEvaluation:
            return evaluated
        return separate_custom_display_text(card, evaluated)

    def _resolve_linked_exile_characteristics(self, value, *, statistics):
        from .rules.linked_exile_characteristics import resolve_linked_exile_characteristics

        return resolve_linked_exile_characteristics(self, value, statistics=statistics)

    def _attachment_public_state(
        self,
        card: CardInstance,
        *,
        _enforce_static_component_applicability: bool = True,
        counter_effects: list[ContinuousEffect] | None = None,
        _maximum_layer: Layer = Layer.COLOR,
    ) -> tuple[bool, bool, bool]:
        """Resolve live attachment relationships and optional intrinsic counter effects."""

        from .attachments import attached_object_identity

        enchanted = False
        equipped = False
        modified = any(
            type(amount) is int and amount > 0
            for amount in card.counters.values()
        )
        for attachment_id in dict.fromkeys(card.attachments) if len(card.attachments) > 1 else card.attachments:
            attachment = self.state.cards.get(attachment_id)
            if attachment is None:
                continue
            recipient = attached_object_identity(self.state.cards, attachment)
            if (recipient is None or recipient.object_id != card.object_id
                    or recipient.logical_object_id != card.logical_object_id):
                continue
            effective = self._effective_card_data(
                attachment,
                maximum_layer=_maximum_layer,
                _enforce_static_component_applicability=(
                    _enforce_static_component_applicability
                ),
            )
            types, subtypes, _supertypes = self._type_parts(
                str(effective.get("type_line") or "")
            )
            is_aura = "enchantment" in types and "aura" in subtypes
            is_equipment = "artifact" in types and "equipment" in subtypes
            enchanted = enchanted or is_aura
            equipped = equipped or is_equipment
            if is_equipment and counter_effects is not None and "hone" in attachment.counters:
                from .object_predicate import ObjectQuerySpec

                amount = attachment.counters["hone"]
                if type(amount) is not int or amount < 0:
                    raise ValueError("Hone counter quantity must be a nonnegative integer")
                if amount:
                    counter_effects.append(ContinuousEffect(
                        effect_id=f"{attachment.logical_object_id}:hone",
                        source_id=attachment.object_id,
                        layer=Layer.POWER_TOUGHNESS,
                        sublayer="7c",
                        timestamp=attachment.zone_timestamp,
                        operations=(ContinuousOperation("modify_power_toughness", [amount, 0]),),
                        applies=ObjectQuerySpec(types_all=("creature",)),
                        origin=ContinuousEffectOrigin.STATIC_ABILITY,
                        relation=ContinuousEffectRelation.SOURCE_ATTACHED_TO_OBJECT,
                        related_object=recipient,
                    ))
            modified = modified or is_equipment or (
                is_aura and attachment.controller == card.controller
            )
        return enchanted, equipped, modified

    def _effective_type_parts(self, card):
        """Use the shared layer-5 edge for completed layer-4 types."""
        type_line = read_characteristic_field(self, card, 'type_line', maximum_layer=Layer.COLOR)
        return self._type_parts(str(type_line or ''))

    def _public_object_query_result(
        self,
        card: CardInstance,
        *,
        _enforce_static_component_applicability: bool = True,
        _maximum_layer: Layer | None = Layer.COLOR,
    ) -> ObjectQueryResult:
        """Project public facts; default to the cycle-safe layer-5 boundary."""
        from .carddb_characteristics import public_object_rules_names

        effective = read_object_query_characteristics(
            self, card,
            maximum_layer=_maximum_layer,
            _enforce_static_component_applicability=(
                _enforce_static_component_applicability
            ),
        )
        attached = (
            self.state.cards.get(card.attached_to)
            if card.attached_to is not None
            else None
        )
        enchanted, equipped, modified = self._attachment_public_state(
            card,
            _enforce_static_component_applicability=(
                _enforce_static_component_applicability
            ),
        )
        return object_query_result(
            card,
            effective,
            type_parts=self._type_parts(
                str(effective.get("type_line") or "")
            ),
            known_to_actor=True,
            attached_to_ref=attached.ref if attached is not None else None,
            entered_this_turn=(
                self.state.turn_sequence > 0
                and card.entered_battlefield_turn_sequence
                == self.state.turn_sequence
            ),
            enchanted=enchanted,
            equipped=equipped,
            modified=modified,
            public_rules_names=public_object_rules_names(card, effective),
        )

    @staticmethod
    def _declared_component_fragments(
        card: CardInstance,
        base: Mapping[str, Any],
    ) -> tuple[Any, ...]:
        copy_overrides = card.annotations.get("copy_overrides")
        from .shared_type_doors import SHARED_TYPE_COPY_FIELD
        if isinstance(copy_overrides, Mapping) and SHARED_TYPE_COPY_FIELD in copy_overrides:
            from .rules.room_copy_values import room_copy_characteristics
            copy_overrides = room_copy_characteristics(card, copy_overrides)
        fragments = (
            copy_overrides.get("ability_fragments", ())
            if isinstance(copy_overrides, Mapping)
            and "ability_fragments" in copy_overrides
            else base.get("ability_fragments", ())
        )
        raw_granted = card.annotations.get("granted_ability_fragments") or ()
        if raw_granted and card.annotations.get("granted_ability_original_names") is not None:
            from .characteristic_evaluation import rewrite_gained_ability_fragments

            raw_granted = rewrite_gained_ability_fragments(card, raw_granted)
        return (
            *fragments,
            *raw_granted,
        )

    def _effective_static_component_fragment_map(
        self,
    ) -> dict[str, tuple]:
        return memoized_characteristic_read(self, ('static-components',), self._read_static_component_fragments)

    def _copied_token_observer_isolated(self, source: CardInstance) -> bool:
        return (
            _plain_copied_token_components(source) is not None
            and not active_resolution_effects(self.state, source)
            and not self._static_component_candidate_effects()
            and not tracks_copied_static_instances(read_compiled_characteristics(self, source, "ability_fragments", ()))
        )

    def _read_static_component_fragments(self) -> dict[str, tuple]:
        """Resolve component eligibility and copied/granted static instances."""

        candidate_effects = self._static_component_candidate_effects()
        component_effects = _static_component_presence_effects(
            candidate_effects
        )
        trigger_only = (
            not getattr(self.semantics, "runtime_handler_compatibility_enabled", True)
            and _only_trigger_grants(component_effects)
        )
        read_empty_catalog = trigger_only and _uses_stock_static_catalog(self)
        catalog = getattr(self, "card_db", None)
        prepare_rows = getattr(catalog, "prepare_battlefield_rows", None)
        if (prepare_rows is not None
                and has_stock_slots(CardInstance, vars(CardInstance), _CATALOG_CARD_FIELDS)):
            prepare_rows(self.state.cards, CardInstance)
        result = {}
        program_presence = {}
        batched = []
        shared_ability_program = component_effects and all(
            effect.layer is Layer.ABILITY and effect.recipient_scope_anchor is None
            and all(operation.op in {"remove_all_abilities", "remove_ability_fragment"}
                    for operation in effect.operations)
            for effect in component_effects
        )
        for seat in self.state.turn_order:
            for object_id in tuple(
                self.state.players[seat].zones["battlefield"]
            ):
                source = self.state.cards[object_id]
                if (
                    source.controller != seat
                    or source.phased_out
                ):
                    continue
                active_effects = active_resolution_effects(self.state, source)
                resolution_effects = _static_component_presence_effects(active_effects)
                no_presence_effects = not component_effects and not resolution_effects
                if no_presence_effects:
                    copied_components = _plain_copied_token_components(source)
                    if copied_components is not None and not tracks_copied_static_instances(
                        read_compiled_characteristics(self, source, "ability_fragments", ()),
                    ):
                        result[object_id] = copied_components
                        continue
                copy_overrides = source.annotations.get("copy_overrides")
                has_local_component_changes = bool(
                    source.annotations.get("granted_ability_fragments")
                    or source.annotations.get("granted_ability_original_names") is not None
                    or source.annotations.get("granted_source_references")
                    or source.permanent_composition is not None
                    or source.face_down
                    or (
                        isinstance(copy_overrides, Mapping)
                        and "ability_fragments" in copy_overrides
                    )
                )
                if no_presence_effects and not has_local_component_changes:
                    if _registered_static_component(
                        self.semantics, copiable_oracle_id(source), program_presence,
                    ):
                        fragments = read_compiled_characteristics(self, source, "ability_fragments", ())
                        result[object_id] = canonical_ability_fragments(fragments)
                    else:
                        result[object_id] = ()
                    continue
                record = None
                plain_source = (
                    read_empty_catalog and not active_effects and type(source) is CardInstance
                    and source.zone == "battlefield" and _native.plain_static_component_source(source)
                )
                if plain_source:
                    record = self.card_record(source)
                    # No relevant compiled program can supply a printed fragment.
                    # The already-proven trigger-only effects cannot add one.
                    if _stock_printed_fragment_catalog_is_empty(self.semantics, source, record):
                        result[object_id] = ()
                        continue
                read_base = self._read_compiled_base
                typed_base = _stock_bound_read(read_base, _STANDARD_COMPILED_BASE_READER)
                base = (read_base(source, _retain_activated_models=True) if typed_base else read_base(source))
                if (
                    trigger_only
                    and not active_effects
                    and (plain_source or _native.plain_static_component_source(source))
                    and (record := record or self.card_record(source)) is not None
                    and not record.faces
                    and not _has_intrinsic_activation(base["activated_abilities"])
                ):
                    fragments = canonical_ability_fragments(base.get("ability_fragments", ()))
                    # The appended typed trigger has no static key, scope or
                    # occurrence timestamp. Full characteristic reads still add it.
                    if all(
                        isinstance(fragment, (StaticComponentSpec, StaticComponentScopeSpec))
                        for fragment in fragments
                    ):
                        result[object_id] = fragments
                        continue
                if (
                    shared_ability_program and typed_base and type(source) is CardInstance
                    and not active_effects and _stock_layer_reader(self._apply_layered_characteristic_annotations)
                    and _native.plain_static_component_source(source)
                    and not self._attachment_public_state(source, _enforce_static_component_applicability=False)[2]
                    and all(type(fragment) in (StaticComponentSpec, StaticComponentScopeSpec, GrantedTriggeredAbilitySpec)
                            for fragment in canonical_ability_fragments(base.get("ability_fragments", ())))
                ):
                    batched.append((source, base))
                    result[object_id] = ()
                    continue
                result[object_id] = _evaluate_component_fragments(
                    self, source, base, (*resolution_effects, *component_effects), typed_base,
                )
        if batched:
            from .continuous_native import evaluate_battlefield_fragment_batch

            evaluated = evaluate_battlefield_fragment_batch(self, component_effects, batched)
            for source, base in batched:
                value = evaluated.get(source.object_id)
                if value is None:
                    value = _evaluate_component_fragments(self, source, base, component_effects, True)
                result[source.object_id] = value
        return result

    def _static_keys_from_fragment_map(self, fragments):
        return {object_id: static_component_keys_from_canonical(values, source_designations=current_source_designations(
            self.state, self.state.cards[object_id])) for object_id, values in fragments.items()}

    def _effective_static_component_key_map(self) -> Mapping[str, tuple[str, ...]]:
        return memoized_characteristic_read(
            self,
            ("static-component-keys",),
            lambda: MappingProxyType(
                self._static_keys_from_fragment_map(self._effective_static_component_fragment_map()),
            ),
            immutable=True,
        )

    def _granted_characteristic_occurrences(self, source, fragments, keys):
        from .rules.granted_characteristic_shapes import granted_characteristic_occurrences
        return granted_characteristic_occurrences(
            fragments.get(source.object_id, ()), keys.get(source.object_id, ()),
        )

    def _copied_characteristic_occurrences(self,source,fragments,keys):
        from .composition_characteristics import copied_static_component_instances_from_canonical
        return copied_static_component_instances_from_canonical(
            fragments.get(source.object_id, ()), keys.get(source.object_id, ()),
        )

    def _copied_static_source_fragments(self,source):
        # Only a battlefield object participates in this layer-one read.
        if source.zone != "battlefield":
            return None
        from .composition_characteristics import copied_static_source_fragments
        return memoized_characteristic_read(self,('copied-static-source',source.object_id,source.logical_object_id),
            lambda:copied_static_source_fragments(self,source),identity=source)

    def _static_component_candidate_effects(
        self,
    ) -> tuple[ContinuousEffect, ...]:
        """Collect typed effects needed by current or prospective layer 6."""

        return memoized_characteristic_read(self,('eligible-static-candidates',),self._read_eligible_static_candidates)

    def _read_eligible_static_candidates(self):
        effects, participants = self._static_component_candidate_plan()
        return _native.select_eligible_static_effects(
            effects, participants, self, Layer.ABILITY,
        )

    def _static_component_candidate_plan(self):
        return memoized_characteristic_read(self,('static-candidate-plan',),self._read_static_component_candidate_plan)

    def _read_static_component_candidate_plan(self):
        ring_effects = _ring_characteristic_effects(self)

        def collect(presence_only):
            sources = {}
            effects = collect_card_program_continuous_effects(
                self.state, self.semantics, self.semantic_program_is_current_trusted,
                maximum_layer=Layer.ABILITY, static_component_presence_only=presence_only,
                commander_identity_resolver=self._registered_commander_identity,
                public_object_resolver=partial(self._public_object_query_result, _enforce_static_component_applicability=False),
                quantity_resolver=partial(query_characteristic_count, self, _enforce_static_component_applicability=False),
                copied_static_source_resolver=self._copied_static_source_fragments,
                generated_effect_sources=sources,
            )
            return (*ring_effects, *effects), sources

        current = (effect for effect in (self.state.continuous_effects or ()) if isinstance(effect, ContinuousEffect))
        needs_all = _native.effects_remove_static_components
        if needs_all(current, _STATIC_COMPONENT_REMOVALS):
            return collect(False)
        effects, sources = collect(True)
        return collect(False) if needs_all(effects, _STATIC_COMPONENT_REMOVALS) else (effects, sources)

    def _static_component_presence_at_ability_start(self,source,program_key):
        return memoized_characteristic_read(self,('static-ability-start',source.object_id,source.logical_object_id,program_key),
            lambda:self._read_static_component_presence_at_ability_start(source,program_key),identity=source)

    def _read_static_component_presence_at_ability_start(self,source,program_key):
        from .static_component_participation import static_component_presence_at_ability_start
        return static_component_presence_at_ability_start(self,source,program_key)

    def _prospective_static_component_keys(
        self,
        card: CardInstance,
        *,
        prospective_zone: str,
        prospective_controller: str | None,
    ) -> tuple[str, ...]:
        """Resolve one supported future-zone layer-6 snapshot without mutation."""

        if prospective_zone != "battlefield":
            raise GameRuleError(
                "Prospective static components support battlefield entry only"
            )
        prospective = copy.copy(card)
        prospective.zone = prospective_zone
        if prospective_controller is not None:
            prospective.controller = prospective_controller
        base = self._compiled_base_characteristics(
            prospective,
            self.card_record(card),
            error_type=GameRuleError,
        )
        identity_continues = (
            card.zone == "stack" and prospective_zone == "battlefield"
        )
        resolution_effects = (
            active_resolution_effects(self.state, card)
            if identity_continues
            else ()
        )
        effective = self._apply_layered_characteristic_annotations(
            prospective,
            base,
            runtime_effects=(
                *resolution_effects,
                *self._static_component_candidate_effects(),
            ),
            maximum_layer=Layer.ABILITY,
            _enforce_static_component_applicability=False,
        )
        return static_component_keys(
            effective.get("ability_fragments", ()),
            source_designations=current_source_designations(self.state,prospective),
        )

    def _static_component_keys_at_layer(self, source, maximum_layer):
        """Keep earlier-layer ability participation independent of later removal."""
        data = self._effective_card_data(source, maximum_layer=maximum_layer,
            _enforce_static_component_applicability=False)
        return static_component_keys(data.get('ability_fragments', ()),
            source_designations=current_source_designations(self.state, source))

    def _effective_static_component_keys(
        self,
        card: CardInstance,
        *,
        prospective_zone: str | None = None,
        prospective_controller: str | None = None,
    ) -> tuple[str, ...]:
        """Resolve one source through the shared layer-6 batch owner."""

        if prospective_zone is not None:
            return self._prospective_static_component_keys(
                card,
                prospective_zone=prospective_zone,
                prospective_controller=prospective_controller,
            )
        if card.zone != "battlefield":
            if card.face_down or _static_component_presence_effects(
                active_resolution_effects(self.state, card)
            ):
                # The exact layer engine currently evaluates mutable ability
                # components only for battlefield objects.  A relevant
                # off-battlefield modification therefore makes applicability
                # unavailable and must fail closed rather than restoring the
                # printed component by assumption.
                return ()
            base = self._compiled_base_characteristics(
                card,
                self.card_record(card),
                error_type=GameRuleError,
            )
            return static_component_keys(
                self._declared_component_fragments(card, base),
                source_designations=current_source_designations(self.state,card),
            )
        return self._effective_static_component_key_map().get(
            card.object_id, ()
        )

    def _static_component_applicability_effects(
        self,
        card: CardInstance,
        base: Mapping[str, Any],
        applicable_keys: Sequence[str],
    ) -> tuple[ContinuousEffect, ...]:
        """Remove every payload owned only by an inapplicable component."""

        declared, parent_scopes = static_component_parts(self._declared_component_fragments(card, base))
        inactive = sorted(declared - set(applicable_keys))
        operations: list[ContinuousOperation] = []
        for semantic_key in inactive:
            operations.append(
                ContinuousOperation(
                    "remove_ability_fragment",
                    ability_fragment_to_dict(
                        StaticComponentSpec(semantic_key)
                    ),
                )
            )
            program = self.semantics.get(semantic_key)
            if program is None:
                continue
            operations.extend(
                ContinuousOperation(
                    "remove_ability_fragment",
                    ability_fragment_to_dict(fragment),
                )
                for fragment in fragments_from_descriptors(program.handlers)
            )
        applicable = set(applicable_keys)
        scopes = (
            fragment
            for fragment in parent_scopes
            if fragment.applicability is not None
            and fragment.parent_semantic_key in applicable
        )
        for scope in scopes:
            active_children = set(scope.child_semantic_keys).intersection(
                applicable
            )
            for keyword in scope.keywords:
                if any(
                    (
                        program := self.semantics.get(semantic_key)
                    ) is not None
                    and keyword.casefold()
                    in {
                        str(value).casefold()
                        for value in program.coverage
                    }
                    for semantic_key in active_children
                ):
                    operations.append(
                        ContinuousOperation("add_ability", keyword)
                    )
        if not operations:
            return ()
        identity = ContinuousObjectIdentity(
            object_id=card.object_id,
            logical_object_id=card.logical_object_id,
        )
        return (
            ContinuousEffect(
                effect_id=f"{card.object_id}:static-component-applicability",
                source_id=card.object_id,
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=max(0, int(card.zone_timestamp)),
                operations=tuple(operations),
                origin=ContinuousEffectOrigin.STATIC_ABILITY,
                relation=ContinuousEffectRelation.SOURCE_OBJECT,
                related_object=identity,
            ),
        )

    def _read_compiled_base(
        self, card: CardInstance, *, public_zone_front_faces: bool = False, _selection=None,
        _retain_activated_models: bool = False,
    ) -> Any:
        """Share the compiled base across layer-specific reads of this exact object."""
        key = ("compiled-base", id(card), public_zone_front_faces)
        if _selection is not None:
            selection, default = _selection
            cached = cached_characteristic_selection(self, key, selection, default)
            if cached is not CHARACTERISTIC_SELECTION_MISS:
                return _compiled_base_wire(cached, selection)

        cross_state = _plain_compiled_base_cache_slot(self, card, public_zone_front_faces)
        if cross_state is not None:
            entries, cross_key = cross_state
            snapshot = entries.get(cross_key, CHARACTERISTIC_SELECTION_MISS)
            if snapshot is not CHARACTERISTIC_SELECTION_MISS:
                if _selection is not None:
                    selection, default = _selection
                    projected = seed_characteristic_snapshot(
                        self, key, snapshot, identity=card, selection=selection, default=default,
                    )
                    if projected is not CHARACTERISTIC_SELECTION_MISS:
                        return projected if _retain_activated_models else _compiled_base_wire(projected, selection)
                else:
                    value = seed_characteristic_snapshot(self, key, snapshot, identity=card)
                    if _retain_activated_models:
                        return value
                    return _compiled_base_wire(value, None)

        def read():
            method = self._compiled_base_characteristics
            record = self.card_record(card)
            if _stock_bound_read(method, _STANDARD_COMPILED_CHARACTERISTICS):
                return method(
                    card, record, error_type=GameRuleError,
                    public_zone_front_faces=public_zone_front_faces, _retain_activated_models=True,
                )
            return method(
                card, record, error_type=GameRuleError, public_zone_front_faces=public_zone_front_faces,
            )

        result = memoized_characteristic_read(self, key, read, identity=card)
        if cross_state is not None and type(result) is dict:
            entries, cross_key = cross_state
            if not self.semantics.runtime_handler_programs_for_oracle(
                card.oracle_id, active_zone="all", event="characteristics.evaluate",
            ):
                stored = read_frame_cached_snapshot(self, key)
                if stored is not CHARACTERISTIC_SELECTION_MISS and type(stored) is dict:
                    if len(entries) >= _PLAIN_COMPILED_BASE_MAX_ENTRIES:
                        entries.clear()
                    entries[cross_key] = stored
                elif len(entries) < _PLAIN_COMPILED_BASE_MAX_ENTRIES:
                    entries[cross_key] = _copy_root_read(result)
        if _retain_activated_models:
            return result
        if _selection is None:
            return _compiled_base_wire(result, None)
        selection, default = _selection
        return _compiled_base_wire(select_owned_characteristics(result, selection, default), selection)

    def _read_compiled_base_selection(self, card, selection, default):
        read = self._read_compiled_base
        if _stock_bound_read(read, _STANDARD_COMPILED_BASE_READER):
            if (type(selection) is str and selection == "ability_fragments"
                    and type(card) is CardInstance
                    and has_stock_slots(CardInstance, vars(CardInstance), ("permanent_composition",))
                    and card.permanent_composition is None
                    and _stock_bound_read(self._compiled_base_characteristics, _STANDARD_COMPILED_CHARACTERISTICS)):
                key = ("compiled-base", id(card), False)
                cached = cached_characteristic_selection(self, key, selection, default)
                if cached is not CHARACTERISTIC_SELECTION_MISS:
                    return cached
                cross_state = _plain_compiled_base_cache_slot(self, card, False)
                if cross_state is not None:
                    entries, cross_key = cross_state
                    snapshot = entries.get(cross_key, CHARACTERISTIC_SELECTION_MISS)
                    if snapshot is not CHARACTERISTIC_SELECTION_MISS:
                        projected = seed_characteristic_snapshot(
                            self, key, snapshot, identity=card, selection=selection, default=default,
                        )
                        if projected is not CHARACTERISTIC_SELECTION_MISS:
                            return projected
                return memoized_characteristic_read(
                    self, ("compiled-fragments", id(card)),
                    lambda: self._compiled_fragment_fields(card, self.card_record(card), GameRuleError)[0],
                    identity=card,
                )
            return read(card, _selection=(selection, default))
        result = read(card)
        return result if type(selection) is tuple else result.get(selection, default)

    def _effective_card_data(self, value: str | CardInstance, **options: Any) -> dict[str, Any]:
        return self._effective_card_evaluation(value, **options)[0]

    def _effective_card_selection(
        self, value, selection: str | tuple[str, ...], default=None, *,
        _retain_activated_models: bool = False, **options: Any,
    ) -> Any:
        data = self._effective_card_data
        evaluation = self._effective_card_evaluation
        if (getattr(data, "__func__", None) is _STANDARD_EFFECTIVE_CARD_DATA
                and getattr(evaluation, "__func__", None) is _STANDARD_EFFECTIVE_CARD_EVALUATION):
            return evaluation(
                value, _selection=(selection, default), _retain_activated_models=_retain_activated_models, **options,
            )
        result = data(value, **options)
        return result if type(selection) is tuple else result.get(selection, default)

    def _typed_activation_characteristics(self, card, fields, **options):
        select = self._effective_card_selection
        if _stock_bound_read(select, _STANDARD_EFFECTIVE_CARD_SELECTION):
            return select(card, fields, _retain_activated_models=True, **options)
        return select(card, fields, **options)

    def _effective_card_evaluation(
        self,
        value: str | CardInstance,
        *,
        printed_entry_characteristics: bool = False,
        ignore_face_down: bool = False,
        maximum_layer: Layer | None = None,
        include_base_power: bool = False,
        _enforce_static_component_applicability: bool = True,
        _selection: tuple[str | tuple[str, ...], Any] | None = None,
        _library_fields: tuple[str, ...] | None = None,
        _retain_activated_models: bool = False,
        _include_display: bool = False,
    ) -> Any:
        card = value if isinstance(value, CardInstance) else self.state.cards[value]
        key = ('card', id(card), printed_entry_characteristics, ignore_face_down,
            maximum_layer, include_base_power, _enforce_static_component_applicability)
        if _include_display:
            key += ("inspection",)
        if _selection is not None:
            selection, default = _selection
            cached = cached_characteristic_selection(self, key, selection, default)
            if cached is not CHARACTERISTIC_SELECTION_MISS:
                return cached if _retain_activated_models else _compiled_base_wire(cached, selection)

        def read():
            evaluate = self._read_effective_card_data
            if ((_retain_activated_models or _selection is not None or _include_display)
                    and _stock_bound_read(evaluate, _STANDARD_READ_EFFECTIVE_CARD_DATA)):
                evaluate = partial(
                    evaluate, _retain_unlayered_library=_library_fields is not None,
                    _retain_activated_models=True,
                    _include_display=_include_display,
                )
            elif _library_fields is not None:
                evaluate = partial(evaluate, _retain_unlayered_library=True)
            return evaluate(
                card, printed_entry_characteristics=printed_entry_characteristics,
                ignore_face_down=ignore_face_down, maximum_layer=maximum_layer, include_base_power=include_base_power,
                _enforce_static_component_applicability=_enforce_static_component_applicability,
            )

        memoize = (memoized_characteristic_read if _library_fields is None else
                   partial(memoized_characteristic_read, library_fields=_library_fields))
        result = memoize(self, key, read, identity=card)
        if _selection is None:
            return result if _retain_activated_models else (_compiled_base_wire(result[0], None), result[1])
        selection, default = _selection
        selected = select_owned_characteristics(result[0], selection, default)
        return selected if _retain_activated_models else _compiled_base_wire(selected, selection)

    def _battlefield_program_characteristic_effects(
        self, *, maximum_layer: Layer | None, enforce_static_components: bool,
        keys: Mapping[str, Sequence[str]] | None,
    ) -> tuple[ContinuousEffect, ...]:
        """Collect board-wide effects once per layer in the current read frame."""

        def collect() -> tuple[ContinuousEffect, ...]:
            fragments = self._effective_static_component_fragment_map() if keys is not None else None
            return collect_card_program_continuous_effects(
                self.state,
                self.semantics,
                self.semantic_program_is_current_trusted,
                maximum_layer=maximum_layer,
                commander_identity_resolver=self._registered_commander_identity,
                public_object_resolver=(
                    partial(self._public_object_query_result,
                            _enforce_static_component_applicability=enforce_static_components)
                    if maximum_layer is None or maximum_layer >= Layer.ABILITY else None
                ),
                quantity_resolver=(
                    partial(query_characteristic_count, self,
                            _enforce_static_component_applicability=enforce_static_components)
                    if maximum_layer is None or maximum_layer >= Layer.ABILITY else None
                ),
                # The existing owner stops graveyard counts and devotion at copy/control/text.
                setting_quantity_resolver=partial(
                    query_characteristic_count, self,
                    _enforce_static_component_applicability=enforce_static_components,
                ),
                static_component_resolver=(
                    (lambda source: keys.get(source.object_id, ())) if keys is not None else None
                ),
                early_static_component_resolver=self._static_component_keys_at_layer,
                copied_static_source_resolver=self._copied_static_source_fragments,
                ability_source_participation=(
                    self._static_component_presence_at_ability_start if keys is not None else None
                ),
                granted_characteristic_resolver=(
                    (lambda source: self._granted_characteristic_occurrences(source, fragments, keys))
                    if fragments is not None else None
                ),
                copied_characteristic_resolver=(
                    (lambda source: self._copied_characteristic_occurrences(source, fragments, keys))
                    if fragments is not None else None
                ),
            )

        return memoized_characteristic_read(
            self, ("battlefield-program-characteristics", maximum_layer, enforce_static_components), collect,
            immutable=True,
        )

    def _read_live_compiled_base(
        self, card: CardInstance, *, printed_entry_characteristics: bool = False,
        _retain_activated_models: bool = False,
    ):
        boundary = getattr(self.state, "characteristic_query_boundary_version", None)
        default_front = (
            card.zone in {"graveyard", "exile", "command"} and not printed_entry_characteristics
            and public_zone_front_faces_enabled(boundary)
        ) or (boundary == BATTLEFIELD_FRONT_FACE_VERSION and card.zone == "battlefield" and not card.active_face)
        read = self._read_compiled_base
        if _retain_activated_models and _stock_bound_read(read, _STANDARD_COMPILED_BASE_READER):
            return read(card, public_zone_front_faces=default_front, _retain_activated_models=True)
        return read(card, public_zone_front_faces=default_front)

    def _carried_static_ability_effects(
        self,
        card: CardInstance,
        *,
        maximum_layer: Layer | None,
    ) -> tuple[ContinuousEffect, ...]:
        """Collect CR 400.7b static-ability continuations active on this permanent."""
        if card.zone != "battlefield" or (maximum_layer is not None and maximum_layer < Layer.ABILITY):
            return ()
        journal = self.state.continuous_effects
        annotations = card.annotations
        has_annotation = STATIC_ABILITY_CONTINUATION_FIELD in annotations
        if not journal and not has_annotation:
            return ()

        identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
        cards = self.state.cards
        carried: list[ContinuousEffect] = []
        seen_effect_ids: set[str] = set()

        def source_is_live(source_id_or_ref: str, *, allow_ref: bool) -> CardInstance | None:
            source = cards.get(source_id_or_ref)
            if source is None and allow_ref:
                source = next(
                    (candidate for candidate in cards.values() if candidate.ref == source_id_or_ref),
                    None,
                )
            if source is None:
                return None
            if source.object_id == card.object_id:
                return source
            if source.zone != "battlefield" or source.phased_out:
                return None
            return source

        if journal:
            for effect in journal:
                if (
                    isinstance(effect, ContinuousEffect)
                    and effect.origin is ContinuousEffectOrigin.STATIC_ABILITY
                    and effect.relation is ContinuousEffectRelation.SOURCE_OBJECT
                    and effect.layer is Layer.ABILITY
                    and effect.related_object == identity
                ):
                    seen_effect_ids.add(effect.effect_id)
                    if effect.applies.zones and "battlefield" not in effect.applies.zones:
                        continue
                    if effect.duration is ContinuousEffectDuration.WHILE_SOURCE_PRESENT:
                        if not effect.source_present or source_is_live(effect.source_id, allow_ref=False) is None:
                            continue
                    carried.append(effect)

        if has_annotation:
            from .object_predicate import ObjectQuerySpec
            from .rules.object_continuation import (
                ObjectContinuationError,
                StaticAbilityContinuation,
            )

            raw = annotations[STATIC_ABILITY_CONTINUATION_FIELD]
            try:
                continuation = StaticAbilityContinuation.from_dict(raw)
            except ObjectContinuationError as exc:
                raise GameRuleError(str(exc)) from exc
            if continuation.binding.matches_current(
                object_id=card.object_id,
                zone=card.zone,
                logical_object_id=card.logical_object_id,
            ):
                base_timestamp = max(0, int(card.zone_timestamp))
                for ability in continuation.abilities:
                    if ability.effect_id in seen_effect_ids or not ability.functions_on_battlefield():
                        continue
                    source = source_is_live(ability.source_ref, allow_ref=True)
                    if source is None:
                        continue
                    zones = ability.applies_zones or ("battlefield",)
                    carried.append(
                        ContinuousEffect(
                            effect_id=f"{card.object_id}:static-continuation:{ability.effect_id}",
                            source_id=source.object_id,
                            layer=Layer.ABILITY,
                            sublayer="6",
                            timestamp=base_timestamp,
                            operations=(ContinuousOperation("add_ability", ability.ability_key),),
                            origin=ContinuousEffectOrigin.STATIC_ABILITY,
                            duration=ContinuousEffectDuration.WHILE_SOURCE_PRESENT,
                            applies=ObjectQuerySpec(zones=zones),
                            relation=ContinuousEffectRelation.SOURCE_OBJECT,
                            related_object=identity,
                        )
                    )
                    seen_effect_ids.add(ability.effect_id)

        return tuple(carried) if carried else ()

    def _read_effective_card_data(
        self, value: str | CardInstance, *, printed_entry_characteristics: bool = False,
        ignore_face_down: bool = False, maximum_layer: Layer | None = None,
        include_base_power: bool = False, _enforce_static_component_applicability: bool = True,
        _retain_unlayered_library: bool = False, _retain_activated_models: bool = False,
        _include_display: bool = False,
    ) -> tuple[dict[str, Any], dict[str, int | None] | None] | DetachedLibraryEvaluation:
        card = value if isinstance(value, CardInstance) else self.state.cards[value]
        layer_code = (
            -1 if maximum_layer is None
            else (int(maximum_layer) if type(maximum_layer) is Layer else -2)
        )
        zone = card.zone if type(card.zone) is str else ""
        is_off_bf_non_stack = zone != "" and zone != "battlefield" and zone != "stack"
        precomputed_off_bf: tuple[ContinuousEffect, ...] | None = None
        default_front = False
        if is_off_bf_non_stack:
            boundary = getattr(self.state, "characteristic_query_boundary_version", None)
            default_front = (
                zone in {"graveyard", "exile", "command"}
                and not printed_entry_characteristics
                and public_zone_front_faces_enabled(boundary)
            )
            cross_zone_mod, continuous_registry_mod = _get_off_battlefield_mods()
            if not _has_any_off_battlefield_handler(self.semantics, cross_zone_mod, continuous_registry_mod):
                precomputed_off_bf = ()
            else:
                collected = (
                    *cross_zone_mod.cross_zone_type_effects_for_card(self, card, maximum_layer=maximum_layer),
                    *cross_zone_mod.cross_zone_color_effects_for_card(self, card, maximum_layer=maximum_layer),
                )
                if _enforce_static_component_applicability:
                    collected += continuous_registry_mod.off_battlefield_ability_grant_effects(
                        self, card, maximum_layer=maximum_layer,
                    )
                precomputed_off_bf = collected
        # None means no precomputation. Only a known empty collection enables the fast path.
        off_bf_effects_empty = precomputed_off_bf is not None and not precomputed_off_bf
        stock_guards = None
        frozen_slots = None
        if layer_code >= -1 and type(card) is CardInstance and (is_off_bf_non_stack or zone == "battlefield"):
            stock_guards = _effective_card_stock_guards()
            frozen_slots = frozen_snapshot_protocol(copy.deepcopy)
            cached = _EFFECTIVE_CARD_CACHE_LOOKUP(
                self, card, printed_entry_characteristics, ignore_face_down,
                layer_code, include_base_power, _enforce_static_component_applicability,
                _retain_unlayered_library, _retain_activated_models, _include_display,
                default_front, stock_guards, off_bf_effects_empty,
                copy.deepcopy, frozen_slots=frozen_slots,
            )
            if cached is not None:
                return cached
        read = self._read_live_compiled_base
        if _stock_bound_read(read, _STANDARD_LIVE_COMPILED_BASE):
            base = read(card, printed_entry_characteristics=printed_entry_characteristics, _retain_activated_models=True)
        else:
            base = read(card, printed_entry_characteristics=printed_entry_characteristics)
        static_component_key_map = (
            self._effective_static_component_key_map()
            if card.zone == "battlefield" and _enforce_static_component_applicability
            else None
        )
        resolution_effects = active_resolution_effects(self.state, card) if card.zone == "battlefield" else ()
        carried_static_effects = (
            self._carried_static_ability_effects(card, maximum_layer=maximum_layer)
            if card.zone == "battlefield"
            else ()
        )
        temporary_pt = (
            {} if maximum_layer is None and not (card.face_down or card.phased_out)
            and has_expiring_stat_effect(resolution_effects)
            else None
        )
        runtime_effects = (
            (
                *resolution_effects,
                *carried_static_effects,
                *_ring_characteristic_effects(self, maximum_layer),
                *(
                    self._static_component_applicability_effects(
                        card,
                        base,
                        static_component_key_map.get(card.object_id, ()),
                    )
                    if static_component_key_map is not None and card.object_id in self.state.cards
                    else ()
                ),
                *self._battlefield_program_characteristic_effects(
                    maximum_layer=maximum_layer,
                    enforce_static_components=_enforce_static_component_applicability,
                    keys=static_component_key_map,
                ),
            )
            if card.zone == "battlefield"
            else ()
        )
        if card.zone == "stack":
            runtime_effects = stack_resolution_effects(self.state, card)
            if maximum_layer is None or maximum_layer >= Layer.TEXT:
                from .compiler.cleave_spell_faces import cleave_stack_effects

                runtime_effects = (*runtime_effects, *cleave_stack_effects(self.state.stack, card, base))
            if maximum_layer is None or maximum_layer >= Layer.ABILITY:
                from .compiled_cast_timing import compiled_conditional_flash_stack_effects
                from .semantic_runtime.battlefield_cascade_grants import stack_cascade_grant_effects
                from .semantic_runtime.battlefield_ripple_grants import stack_ripple_grant_effects
                from .rules.demonstrate import stack_demonstrate_grant_effects

                runtime_effects = (*runtime_effects, *compiled_conditional_flash_stack_effects(self, card),
                    *stack_cascade_grant_effects(self, card), *stack_ripple_grant_effects(self, card),
                    *stack_demonstrate_grant_effects(self, card))
        if card.zone != "battlefield":
            if precomputed_off_bf is not None:
                runtime_effects = (*runtime_effects, *precomputed_off_bf)
            else:
                cross_zone_mod, continuous_registry_mod = _get_off_battlefield_mods()

                runtime_effects = (
                    *runtime_effects,
                    *cross_zone_mod.cross_zone_type_effects_for_card(self, card, maximum_layer=maximum_layer),
                    *cross_zone_mod.cross_zone_color_effects_for_card(self, card, maximum_layer=maximum_layer),
                )
                if _enforce_static_component_applicability:
                    runtime_effects += continuous_registry_mod.off_battlefield_ability_grant_effects(
                        self, card, maximum_layer=maximum_layer,
                    )
        counter_effects = [] if card.attachments and (
            maximum_layer is None or maximum_layer >= Layer.POWER_TOUGHNESS
        ) else None
        enchanted, equipped, modified = (
            self._attachment_public_state(
                card,
                **({"counter_effects": counter_effects} if counter_effects is not None else {}),
                _enforce_static_component_applicability=(
                    _enforce_static_component_applicability
                ),
            )
            if card.zone == "battlefield"
            and (
                maximum_layer is None
                or maximum_layer >= Layer.ABILITY
            )
            else (False, False, False)
        )
        if counter_effects:
            runtime_effects = (*runtime_effects, *counter_effects)
        apply_layers = self._apply_layered_characteristic_annotations
        display_effects: list[ContinuousEffect] | None = None
        if not _stock_layer_reader(apply_layers):
            base = _compiled_base_wire(base, None)
            _retain_activated_models = False
        elif _include_display:
            display_effects = []
        if _retain_activated_models:
            apply_layers = partial(
                apply_layers, _retain_unlayered_library=_retain_unlayered_library, _retain_activated_models=True,
            )
        elif _retain_unlayered_library:
            apply_layers = partial(apply_layers, _retain_unlayered_library=True)
        if display_effects is not None:
            apply_layers = partial(apply_layers, display_effects=display_effects)
        layer_card = card
        if card.zone == "stack" and (maximum_layer is None or maximum_layer >= Layer.TYPE):
            from dataclasses import replace
            from .bestow import stack_spell_is_bestowed

            # The cast decision belongs to this stack item, including a spell copy.
            # Neither the physical card nor copiable values gain the Aura change.
            bestowed = stack_spell_is_bestowed(card, self.state.stack)
            if bestowed or "bestowed" in card.annotations:
                layer_card = replace(card, annotations={**card.annotations, "bestowed": bestowed})
        base = apply_layers(
            layer_card,
            base,
            runtime_effects=runtime_effects,
            ignore_face_down=ignore_face_down,
            maximum_layer=maximum_layer,
            include_base_power=include_base_power,
            enchanted=enchanted,
            equipped=equipped,
            modified=modified,
            temporary_pt=temporary_pt,
            _enforce_static_component_applicability=(
                _enforce_static_component_applicability
            ),
        )
        # The library result cannot run battlefield dynamic characteristics.
        # Its complete mapping remains available to the ordinary cache owner.
        detached = _retain_unlayered_library and type(base) is DetachedLibraryEvaluation
        if not detached:
            if maximum_layer is None:
                base = apply_dynamic_characteristic_fragments(self, card, base)
            if display_effects:
                base["_display_effects"] = tuple(display_effects)
        # Keep entry replacements and copiable values independent of live counters.
        if not printed_entry_characteristics and (maximum_layer is None or maximum_layer >= Layer.TYPE):
            cross_zone_mod = _get_off_battlefield_mods()[0]

            fields = base.fields if detached else base
            has_cda_pt = (
                (maximum_layer is None or maximum_layer >= Layer.POWER_TOUGHNESS)
                and _carries_query_power_toughness_definition(card, fields)
            )
            if not has_cda_pt:
                cross_zone_mod.project_live_stats(card.zone, fields)
            if not detached:
                LiveCharacteristics.project(card, fields)
        outcome: tuple[dict[str, Any], dict[str, int | None] | None] | DetachedLibraryEvaluation = (
            base if detached else (base, temporary_pt)
        )
        if stock_guards is not None:
            tier_a_unlayered = False
            if is_off_bf_non_stack and off_bf_effects_empty and not runtime_effects:
                fields = base.fields if detached else base
                tier_a_unlayered = _plain_off_battlefield_unlayered(fields)
            _EFFECTIVE_CARD_CACHE_STORE(
                self, card, printed_entry_characteristics, ignore_face_down,
                layer_code, include_base_power, _enforce_static_component_applicability,
                _retain_unlayered_library, _retain_activated_models, _include_display,
                default_front, stock_guards, off_bf_effects_empty, tier_a_unlayered,
                outcome, copy.deepcopy, frozen_slots=frozen_slots,
            )
        return outcome


def _evaluate_component_fragments(host, source, base, effects, typed_base):
    enchanted, equipped, modified = host._attachment_public_state(
        source, _enforce_static_component_applicability=False,
    )
    apply = host._apply_layered_characteristic_annotations
    if typed_base:
        if _stock_layer_reader(apply):
            apply = partial(apply, _retain_activated_models=True)
        else:
            base = _compiled_base_wire(base, None)
    effective = apply(
        source, base, runtime_effects=effects, maximum_layer=Layer.ABILITY,
        enchanted=enchanted, equipped=equipped, modified=modified,
        _enforce_static_component_applicability=False,
    )
    return canonical_ability_fragments(effective.get("ability_fragments", ()))



def _stock_bound_read(read, stock):
    method, code = stock
    return type(read) is MethodType and read.__func__ is method and method.__code__ is code


def _stock_layer_reader(read):
    return (
        _stock_bound_read(read, _STANDARD_LAYER_ANNOTATIONS)
        and evaluate_card_characteristics is _STOCK_LAYER_EVALUATOR
        and evaluate_card_characteristics.__code__ is _STOCK_LAYER_EVALUATOR_CODE
    )


def _has_intrinsic_activation(values):
    typed = compiled_activation_models(values)
    if typed is not None:
        return any(ability.ability_id.startswith("intrinsic_") for ability in typed)
    return any(ability["ability_id"].startswith("intrinsic_") for ability in values)


def _compiled_base_wire(value, selection):
    if selection == "activated_abilities":
        return activation_wire(value)
    if type(value) is dict and (selection is None or type(selection) is tuple):
        abilities = value.get("activated_abilities")
        wire = activation_wire(abilities)
        if wire is not abilities:
            value["activated_abilities"] = wire
    return value


_PLAIN_COMPILED_BASE_CACHE: WeakKeyDictionary[Any, tuple[set[tuple], dict[tuple, Any]]] = WeakKeyDictionary()
_PLAIN_COMPILED_BASE_MAX_ENTRIES = 4096
_PLAIN_BASE_STOCK_CONTEXT: tuple | None = None
_EFFECTIVE_CARD_STOCK_GUARDS: tuple | None = None
_OFF_BF_HANDLER_PRESENCE: WeakKeyDictionary[Any, tuple[Any, bool]] = WeakKeyDictionary()
_ALL_OFF_BF_HANDLER_IDS: frozenset[str] | None = None
_TIER_A_LAYERED_SPEC_TYPES: tuple[type, ...] | None = None
_TYPE_DEPS_MOD = None
_OFF_BATTLEFIELD_MODS: tuple | None = None

_EFFECTIVE_CARD_CACHE_LOOKUP = _native.effective_card_cache_lookup
_EFFECTIVE_CARD_CACHE_STORE = _native.effective_card_cache_store
_EFFECTIVE_CARD_CACHE_INVALIDATE = _native.effective_card_cache_invalidate
_EFFECTIVE_CARD_CACHE_STATS = _native.effective_card_cache_stats


def _has_any_off_battlefield_handler(semantics, cross_zone_mod, continuous_registry_mod) -> bool:
    identity = getattr(semantics, "_oracle_lookup_identity", None)
    if identity is None:
        return True
    try:
        cached = _OFF_BF_HANDLER_PRESENCE.get(semantics)
    except TypeError:
        return True
    if cached is not None and cached[0] is identity:
        return cached[1]
    present = cross_zone_mod._characteristic_eval_handler_ids(semantics)
    if present is None:
        return True
    global _ALL_OFF_BF_HANDLER_IDS
    if _ALL_OFF_BF_HANDLER_IDS is None:
        color_ids, _ = cross_zone_mod._global_colorless_constants()
        _, zone_handlers = continuous_registry_mod._off_battlefield_helpers()
        owned_flash_id, _ = continuous_registry_mod._off_battlefield_flash_helpers()
        _ALL_OFF_BF_HANDLER_IDS = frozenset(
            cross_zone_mod._CROSS_ZONE_HANDLER_IDS
            | color_ids
            | frozenset(zone_handlers.values())
            | {owned_flash_id}
        )
    has_any = not present.isdisjoint(_ALL_OFF_BF_HANDLER_IDS)
    _OFF_BF_HANDLER_PRESENCE[semantics] = (identity, has_any)
    return has_any


def _plain_off_battlefield_unlayered(fields: Mapping[str, Any]) -> bool:
    raw_fragments = fields.get("ability_fragments")
    if raw_fragments:
        global _TIER_A_LAYERED_SPEC_TYPES
        from . import characteristic_evaluation as ce
        if _TIER_A_LAYERED_SPEC_TYPES is None:
            _TIER_A_LAYERED_SPEC_TYPES = (
                ce.ColorlessCharacteristicDefinitionSpec,
                ce.AllNonbasicLandTypesDefinitionSpec,
                ce.QueryPowerToughnessDefinitionSpec,
                ce.OffBattlefieldSelfCreatureSpec,
            )
        fragments = canonical_ability_fragments(raw_fragments)
        if (
            any(isinstance(fragment, _TIER_A_LAYERED_SPEC_TYPES) for fragment in fragments)
            or ce.defines_all_creature_types(fragments)
            or ce._has_all_colors_definition(fragments)
            or ce._fixed_creature_subtypes(fragments)
        ):
            return False
    power = fields.get("power")
    toughness = fields.get("toughness")
    if (power is not None and "*" in str(power)) or (toughness is not None and "*" in str(toughness)):
        return False
    return True


def _effective_card_stock_guards() -> tuple:
    global _EFFECTIVE_CARD_STOCK_GUARDS
    if _EFFECTIVE_CARD_STOCK_GUARDS is None:
        import sys
        from . import characteristic_evaluation as ce_mod
        from .carddb import CardDatabase
        from .engine import CommanderEngine

        ceh_mod = sys.modules[__name__]
        cross_zone_mod, continuous_registry_mod = _get_off_battlefield_mods()
        (
            engine_cls, eng_record, eng_record_code,
            db_cls, db_by_oracle, db_by_oracle_code,
            db_trust_ver, db_trust_ver_code,
            afh_mod, frag_method, frag_code,
            base_fn, base_code,
            caf_fn, caf_code,
            caa_fn, caa_code,
            kw_scope_fn, kw_scope_code,
            helper_checks,
        ) = _plain_base_stock_context()
        engine_names = (
            "card_record",
            "_compiled_base_characteristics",
            "_compiled_ability_fragment_dicts",
            "_read_compiled_base",
            "_read_compiled_base_selection",
            "_read_live_compiled_base",
            "_read_effective_card_data",
            "_apply_layered_characteristic_annotations",
            "_effective_card_data",
            "_effective_card_evaluation",
            "_effective_card_selection",
            "_attachment_public_state",
            "_effective_static_component_key_map",
            "_effective_static_component_fragment_map",
            "_battlefield_program_characteristic_effects",
            "_static_component_applicability_effects",
            "_carried_static_ability_effects",
            "_type_effect_order_for_recipients",
            "_visible_text_subjects",
            "_resolve_linked_exile_characteristics",
            "_registered_commander_identity",
            "semantic_program_is_current_trusted",
        )
        engine_attr_checks = tuple(
            (engine_cls, name, fn, fn.__code__)
            for name in engine_names
            for fn in (getattr(engine_cls, name),)
        )
        live_project_fn = LiveCharacteristics.project.__func__
        module_attr_checks = (
            (ceh_mod, "evaluate_card_characteristics", evaluate_card_characteristics, evaluate_card_characteristics.__code__),
            (ceh_mod, "separate_custom_display_text", separate_custom_display_text, separate_custom_display_text.__code__),
            (ceh_mod, "apply_dynamic_characteristic_fragments", apply_dynamic_characteristic_fragments, apply_dynamic_characteristic_fragments.__code__),
            (ceh_mod, "active_resolution_effects", active_resolution_effects, active_resolution_effects.__code__),
            (ceh_mod, "stack_resolution_effects", stack_resolution_effects, stack_resolution_effects.__code__),
            (ceh_mod, "has_expiring_stat_effect", has_expiring_stat_effect, has_expiring_stat_effect.__code__),
            (ceh_mod, "public_zone_front_faces_enabled", public_zone_front_faces_enabled, public_zone_front_faces_enabled.__code__),
            (ceh_mod, "copiable_oracle_id", copiable_oracle_id, copiable_oracle_id.__code__),
            (ceh_mod, "_ring_characteristic_effects", _ring_characteristic_effects, _ring_characteristic_effects.__code__),
            (LiveCharacteristics, "project", live_project_fn, live_project_fn.__code__),
            (cross_zone_mod, "_characteristic_eval_handler_ids", cross_zone_mod._characteristic_eval_handler_ids, cross_zone_mod._characteristic_eval_handler_ids.__code__),
            (cross_zone_mod, "cross_zone_type_effects_for_card", cross_zone_mod.cross_zone_type_effects_for_card, cross_zone_mod.cross_zone_type_effects_for_card.__code__),
            (cross_zone_mod, "cross_zone_color_effects_for_card", cross_zone_mod.cross_zone_color_effects_for_card, cross_zone_mod.cross_zone_color_effects_for_card.__code__),
            (cross_zone_mod, "project_live_stats", cross_zone_mod.project_live_stats, cross_zone_mod.project_live_stats.__code__),
            (continuous_registry_mod, "off_battlefield_ability_grant_effects", continuous_registry_mod.off_battlefield_ability_grant_effects, continuous_registry_mod.off_battlefield_ability_grant_effects.__code__),
            (ce_mod, "_normalized_unlayered_characteristics", ce_mod._normalized_unlayered_characteristics, ce_mod._normalized_unlayered_characteristics.__code__),
            (ce_mod, "unique_preserving_order", ce_mod.unique_preserving_order, ce_mod.unique_preserving_order.__code__),
            (ce_mod, "canonical_ability_fragments", ce_mod.canonical_ability_fragments, ce_mod.canonical_ability_fragments.__code__),
            (ce_mod, "canonical_ability_fragment_dicts", ce_mod.canonical_ability_fragment_dicts, ce_mod.canonical_ability_fragment_dicts.__code__),
            (afh_mod, "base_card_characteristics", base_fn, base_code),
            (afh_mod, "compiled_ability_fragment_dicts", caf_fn, caf_code),
            (afh_mod, "compiled_activated_ability_dicts", caa_fn, caa_code),
            (afh_mod, "static_keyword_scope_keywords", kw_scope_fn, kw_scope_code),
            *helper_checks,
        )
        db_attr_checks = (
            (db_cls, "by_oracle_id", db_by_oracle, db_by_oracle_code),
            (db_cls, "trust_cache_version", db_trust_ver, db_trust_ver_code),
        )
        semantics_names = (
            "runtime_handler_programs_for_oracle",
            "programs_for_oracle",
            "programs_for_event",
            "get",
        )
        semantics_attr_checks = tuple(
            (SemanticRegistry, name, fn, fn.__code__)
            for name in semantics_names
            for fn in (getattr(SemanticRegistry, name),)
        )
        _EFFECTIVE_CARD_STOCK_GUARDS = (
            CharacteristicReadHost,
            CommanderEngine,
            CardInstance,
            CardDatabase,
            SemanticRegistry,
            object.__getattribute__,
            engine_attr_checks,
            module_attr_checks,
            db_attr_checks,
            semantics_attr_checks,
            ContinuousEffect,
            DetachedLibraryEvaluation,
            engine_names,
            ("by_oracle_id", "trust_cache_version"),
            (
                "runtime_handler_programs_for_oracle",
                "programs_for_oracle",
                "programs_for_event",
                "get",
                "runtime_handler_compatibility_enabled",
                "_oracle_lookup_identity",
            ),
        )
    return _EFFECTIVE_CARD_STOCK_GUARDS


def _get_type_deps_mod():
    global _TYPE_DEPS_MOD
    if _TYPE_DEPS_MOD is None:
        from . import continuous_type_dependencies as _TYPE_DEPS_MOD
    return _TYPE_DEPS_MOD


def _get_off_battlefield_mods():
    global _OFF_BATTLEFIELD_MODS
    if _OFF_BATTLEFIELD_MODS is None:
        from .rules import cross_zone_characteristics
        from .semantic_runtime import continuous_registry
        _OFF_BATTLEFIELD_MODS = (cross_zone_characteristics, continuous_registry)
    return _OFF_BATTLEFIELD_MODS


def _plain_base_stock_context():
    global _PLAIN_BASE_STOCK_CONTEXT
    if _PLAIN_BASE_STOCK_CONTEXT is None:
        from . import ability_fragment_host as afh
        from . import carddb_characteristics as cdbc
        from . import compiled_ability_fragments as caf
        from . import compiled_activated_abilities as caa
        from . import ability_fragments as af
        from .carddb import CardDatabase
        from .engine import CommanderEngine
        helpers = afh._base_char_helpers()
        _PLAIN_BASE_STOCK_CONTEXT = (
            CommanderEngine,
            CommanderEngine.card_record,
            CommanderEngine.card_record.__code__,
            CardDatabase,
            CardDatabase.by_oracle_id,
            CardDatabase.by_oracle_id.__code__,
            CardDatabase.trust_cache_version,
            CardDatabase.trust_cache_version.__code__,
            afh,
            afh.AbilityFragmentHostMixin._compiled_ability_fragment_dicts,
            afh.AbilityFragmentHostMixin._compiled_ability_fragment_dicts.__code__,
            cdbc.base_card_characteristics,
            cdbc.base_card_characteristics.__code__,
            caf.compiled_ability_fragment_dicts,
            caf.compiled_ability_fragment_dicts.__code__,
            caa.compiled_activated_ability_dicts,
            caa.compiled_activated_ability_dicts.__code__,
            af.static_keyword_scope_keywords,
            af.static_keyword_scope_keywords.__code__,
            tuple(
                (mod, name, fn, fn.__code__)
                for mod, name in (
                    (helpers[0], "compiled_station_symbols"),
                    (helpers[1], "compiled_prepare_spell"),
                    (helpers[3], "prototype_characteristic_values"),
                    (helpers[4], "fuse_characteristic_values"),
                    (helpers[5], "current_printed_face_keywords"),
                )
                for fn in (getattr(mod, name),)
            ),
        )
    return _PLAIN_BASE_STOCK_CONTEXT


def _plain_compiled_base_cache_slot(host, card, public_zone_front_faces: bool):
    if (type(card) is not CardInstance
            or card.object_kind != "card"
            or card.is_token is not False
            or card.face_down is not False
            or card.active_face is not None
            or card.shared_type_doors is not None
            or card.permanent_composition is not None
            or type(card.annotations) is not dict
            or card.annotations
            or type(card.oracle_id) is not str):
        return None
    oracle_id = card.oracle_id
    if copiable_oracle_id(card) != oracle_id:
        return None
    (
        engine_cls, eng_record, eng_record_code,
        db_cls, db_by_oracle, db_by_oracle_code,
        db_trust_ver, db_trust_ver_code,
        afh_mod, frag_method, frag_code,
        base_fn, base_code,
        caf_fn, caf_code,
        caa_fn, caa_code,
        kw_scope_fn, kw_scope_code,
        helper_checks,
    ) = _plain_base_stock_context()
    cache_owner = host
    while type(cache_owner) is CharacteristicReadHost:
        cache_owner = cache_owner.original
    if (type(cache_owner) is not engine_cls
            or engine_cls.__getattribute__ is not object.__getattribute__
            or engine_cls.card_record is not eng_record
            or eng_record.__code__ is not eng_record_code
            or "card_record" in cache_owner.__dict__
            or "_compiled_base_characteristics" in cache_owner.__dict__
            or "_compiled_ability_fragment_dicts" in cache_owner.__dict__
            or afh_mod.base_card_characteristics is not base_fn
            or afh_mod.base_card_characteristics.__code__ is not base_code
            or afh_mod.compiled_ability_fragment_dicts is not caf_fn
            or afh_mod.compiled_ability_fragment_dicts.__code__ is not caf_code
            or afh_mod.compiled_activated_ability_dicts is not caa_fn
            or afh_mod.compiled_activated_ability_dicts.__code__ is not caa_code
            or afh_mod.static_keyword_scope_keywords is not kw_scope_fn
            or afh_mod.static_keyword_scope_keywords.__code__ is not kw_scope_code
            or not _stock_bound_read(host._compiled_base_characteristics, _STANDARD_COMPILED_CHARACTERISTICS)
            or not _stock_bound_read(host._compiled_ability_fragment_dicts, (frag_method, frag_code))):
        return None
    for mod, name, fn, code in helper_checks:
        current = getattr(mod, name)
        if current is not fn or current.__code__ is not code:
            return None
    card_db = host.card_db
    if (type(card_db) is not db_cls
            or db_cls.by_oracle_id is not db_by_oracle
            or db_by_oracle.__code__ is not db_by_oracle_code
            or "by_oracle_id" in card_db.__dict__
            or db_cls.trust_cache_version is not db_trust_ver
            or db_trust_ver.__code__ is not db_trust_ver_code
            or "trust_cache_version" in card_db.__dict__):
        return None
    semantics = host.semantics
    if type(semantics) is not SemanticRegistry:
        return None
    compat = getattr(semantics, "runtime_handler_compatibility_enabled", True)
    if type(compat) is not bool:
        return None
    catalog_version = card_db.trust_cache_version()
    if catalog_version is None:
        return None
    state = host.state
    ledger = getattr(state, "spell_resolution_name_ledger", None)
    bucket = _PLAIN_COMPILED_BASE_CACHE.get(cache_owner)
    if bucket is None:
        bucket = (set(), {})
        _PLAIN_COMPILED_BASE_CACHE[cache_owner] = bucket
    versions, entries = bucket
    if catalog_version not in versions:
        if len(versions) >= 8:
            versions.clear()
            entries.clear()
        versions.add(catalog_version)
    key = (
        catalog_version,
        semantics._oracle_lookup_identity,
        compat,
        public_zone_front_faces,
        getattr(state, "cast_face_offers_version", None),
        getattr(state, "split_permanent_face_values_version", None),
        getattr(state, "control_history_version", None),
        ledger is not None,
        ledger is not None and ledger.cast_history is not None,
        card.zone,
        oracle_id,
    )
    return entries, key


_STATIC_COMPONENT_REMOVALS = frozenset({
    "remove_all_abilities", "remove_ability_fragment", "remove_ability",
    "prohibit_ability", "set_basic_land_types",
})
_CATALOG_CARD_FIELDS = ("zone", "oracle_id")
_STANDARD_READ_COMPILED_BASE = CharacteristicEvaluationHostMixin._read_compiled_base
_STANDARD_COMPILED_BASE_READER = (_STANDARD_READ_COMPILED_BASE, _STANDARD_READ_COMPILED_BASE.__code__)
_STANDARD_LIVE_COMPILED_BASE = (
    CharacteristicEvaluationHostMixin._read_live_compiled_base,
    CharacteristicEvaluationHostMixin._read_live_compiled_base.__code__,
)
_STANDARD_COMPILED_CHARACTERISTICS = (
    AbilityFragmentHostMixin._compiled_base_characteristics,
    AbilityFragmentHostMixin._compiled_base_characteristics.__code__,
)
_STANDARD_LAYER_ANNOTATIONS = (
    CharacteristicEvaluationHostMixin._apply_layered_characteristic_annotations,
    CharacteristicEvaluationHostMixin._apply_layered_characteristic_annotations.__code__,
)
_STANDARD_EFFECTIVE_CARD_SELECTION = (
    CharacteristicEvaluationHostMixin._effective_card_selection,
    CharacteristicEvaluationHostMixin._effective_card_selection.__code__,
)
_STANDARD_READ_EFFECTIVE_CARD_DATA = (
    CharacteristicEvaluationHostMixin._read_effective_card_data,
    CharacteristicEvaluationHostMixin._read_effective_card_data.__code__,
)
_STANDARD_EFFECTIVE_CARD_DATA = CharacteristicEvaluationHostMixin._effective_card_data
_STANDARD_EFFECTIVE_CARD_EVALUATION = CharacteristicEvaluationHostMixin._effective_card_evaluation
_LIBRARY_READ_METHODS = tuple(
    (name, method, method.__code__)
    for name in ("_effective_card_data", "_effective_card_evaluation", "_read_effective_card_data",
                 "_apply_layered_characteristic_annotations")
    for method in (getattr(CharacteristicEvaluationHostMixin, name),)
)
_STOCK_LAYER_EVALUATOR = evaluate_card_characteristics
_STOCK_LAYER_EVALUATOR_CODE = evaluate_card_characteristics.__code__
_STOCK_LIBRARY_DISPLAY = separate_custom_display_text
_STOCK_LIBRARY_DISPLAY_CODE = separate_custom_display_text.__code__
_STOCK_LIBRARY_DYNAMIC = apply_dynamic_characteristic_fragments
_STOCK_LIBRARY_DYNAMIC_CODE = apply_dynamic_characteristic_fragments.__code__
_LIBRARY_FACTS_AVAILABLE = (
    getattr(_native, "copy_characteristic_read", None) is not None
    and getattr(_native, "project_cached_characteristic_fields", None) is not None
)


def read_library_choice_facts(host, card, fields):
    """Read selected facts for a library row that its choice owner authorized."""
    from .engine import CommanderEngine

    if (_LIBRARY_FACTS_AVAILABLE and type(host) is CommanderEngine
            and CommanderEngine.__getattribute__ is object.__getattribute__
            and type(card) is CardInstance and type(card.zone) is str and card.zone == "library"
            and type(card.object_kind) is str and card.object_kind == "card"
            and card.is_token is False and card.face_down is False and card.phased_out is False
            and card.active_face is None and card.shared_type_doors is None
            and card.permanent_composition is None and type(card.annotations) is dict and not card.annotations
            and type(card.counters) is dict and not card.counters
            and evaluate_card_characteristics is _STOCK_LAYER_EVALUATOR
            and evaluate_card_characteristics.__code__ is _STOCK_LAYER_EVALUATOR_CODE
            and separate_custom_display_text is _STOCK_LIBRARY_DISPLAY
            and separate_custom_display_text.__code__ is _STOCK_LIBRARY_DISPLAY_CODE
            and apply_dynamic_characteristic_fragments is _STOCK_LIBRARY_DYNAMIC
            and apply_dynamic_characteristic_fragments.__code__ is _STOCK_LIBRARY_DYNAMIC_CODE
            and all(type(read) is MethodType and read.__self__ is host
                    and read.__func__ is method and method.__code__ is code
                    for name, method, code in _LIBRARY_READ_METHODS for read in (getattr(host, name),))):
        return host._effective_card_evaluation(card, _library_fields=fields)[0]
    return host._effective_card_data(card)


__all__ = ["CharacteristicEvaluationHostMixin"]
