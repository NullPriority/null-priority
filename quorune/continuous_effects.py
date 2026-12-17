from __future__ import annotations

from .banding_model import LEGENDARY_BANDING
from .native_rules import native as _quorune_rules_native
from .qualified_hexproof import keyword_is_removed as ordinary_keyword_is_removed, keyword_type_terms
from .landwalk_vocabulary import LANDWALK_KEYWORDS

from dataclasses import dataclass, field, replace
from typing import Any, Iterable, Mapping, Sequence

from .continuous_effect_model import (
    CONTINUOUS_DEPENDENCY_ORDER_FIELD,
    CONTINUOUS_DEPENDENCY_ORDER_VERSION,
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectError,
    ContinuousEffectOrigin,
    ContinuousEffectRelation,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from .object_predicate import ObjectQuerySpec
from .object_query import ObjectQueryResult, object_matches_query
from .ability_fragments import (
    ProtectionQualityKind,
    ProtectionSpec,
    StaticComponentSpec,
    StaticAbilityFragment,
    ability_fragment_from_dict,
    canonical_ability_fragment_dicts,
    canonical_ability_fragments,
    toxic_specs,
)
from .abilities import ActivatedAbility, snapshot_activation_models
from .replacement.immutable import thaw_value
from .creature_subtypes import CREATURE_SUBTYPES, canonical_creature_subtype
from .intrinsic_land_abilities import intrinsic_land_mana_abilities
from .basic_land_types import LAND_SUBTYPES
from .continuous_stat_operations import PowerToughness, advance_stat_baseline, is_expiring_resolution


_SUBLAYER_ORDER = {
    (Layer.COPY, "1a"): 0,
    (Layer.COPY, "1b"): 1,
    (Layer.POWER_TOUGHNESS, "7a"): 0,
    (Layer.POWER_TOUGHNESS, "7b"): 1,
    (Layer.POWER_TOUGHNESS, "7c"): 2,
    (Layer.POWER_TOUGHNESS, "7d"): 3,
}


@dataclass(slots=True)
class CharacteristicState:
    name: str
    controller: str | None = None
    mana_cost: str = ""
    mana_value: float = 0.0
    text: str = ""
    executable_text: str = ""
    supertypes: set[str] = field(default_factory=set)
    card_types: set[str] = field(default_factory=set)
    subtypes: set[str] = field(default_factory=set)
    colors: set[str] = field(default_factory=set)
    abilities: list[str] = field(default_factory=list)
    ability_fragments: list[StaticAbilityFragment] = field(
        default_factory=list
    )
    activated_abilities: list[ActivatedAbility] = field(
        default_factory=list
    )
    power: int | None = None
    toughness: int | None = None
    loyalty: int | None = None
    defense: int | None = None
    copiable_values: dict[str, Any] = field(default_factory=dict)
    prohibited_keywords: set[str] = field(default_factory=set)
    # Ephemeral provenance, excluded from public snapshots and constructor data.
    _intrinsic_mana_abilities: tuple[ActivatedAbility, ...] = field(
        default=(), init=False, repr=False, compare=False
    )
    _copied_static_tracking: bool = field(default=False,init=False,repr=False,compare=False)

    def snapshot(
        self, *, _ordered_categories=None, _ordered_prohibited=None, _retain_activated_models=False,
    ) -> dict[str, Any]:
        if _ordered_categories is None:
            card_types, subtypes, supertypes, colors = map(
                sorted, (self.card_types, self.subtypes, self.supertypes, self.colors),
            )
        else:
            card_types, subtypes, supertypes, colors = map(list, _ordered_categories)
        result = {
            "name": self.name,
            "controller": self.controller,
            "mana_cost": self.mana_cost,
            "mana_value": self.mana_value,
            "text": self.text,
            "executable_text": self.executable_text,
            "supertypes": supertypes,
            "card_types": card_types,
            "subtypes": subtypes,
            "colors": colors,
            "abilities": list(self.abilities),
            "ability_fragments": canonical_ability_fragment_dicts(self.ability_fragments),
            "activated_abilities": snapshot_activation_models(
                self.activated_abilities, retain=_retain_activated_models,
            ),
            "power": self.power,
            "toughness": self.toughness,
            "loyalty": self.loyalty,
            "defense": self.defense,
            "copiable_values": dict(self.copiable_values),
        }
        if self.prohibited_keywords:
            result['prohibited_keywords'] = (
                sorted(self.prohibited_keywords) if _ordered_prohibited is None else list(_ordered_prohibited)
            )
        return result


@dataclass(frozen=True, slots=True)
class ContinuousEvaluation:
    characteristics: Mapping[str, Any]
    applied_effects: tuple[str, ...]
    dependency_cycles: tuple[tuple[str, ...], ...]
    inapplicable_effects: tuple[str, ...]
    base_power: int | None
    temporary_pt: PowerToughness | None = None


def _live_query_keywords(condition: ObjectQuerySpec, state: CharacteristicState) -> tuple[str, ...]:
    keywords = tuple(sorted(value.casefold() for value in state.abilities))
    if "toxic" not in condition.keywords_all and "toxic" not in condition.keywords_none:
        return keywords
    ordinary = tuple(value for value in keywords if value != "toxic")
    return (*ordinary, "toxic") if toxic_specs(state.ability_fragments) else ordinary


def _matches(
    condition: ObjectQuerySpec,
    state: CharacteristicState,
    context: Mapping[str, Any],
) -> bool:
    if condition.numeric_characteristic is not None:
        raise ContinuousEffectError("Live numeric characteristic queries require a represented layer boundary")
    row = ObjectQueryResult(
        object_id=str(context.get("object_id") or "unrepresented"),
        ref=str(context.get("ref") or "unrepresented"),
        printed_name=state.name,
        owner=str(context.get("owner") or state.controller or "unrepresented"),
        controller=str(state.controller or context.get("controller") or ""),
        zone=str(context.get("zone") or "battlefield"),
        types=tuple(sorted(value.casefold() for value in state.card_types)),
        subtypes=tuple(sorted(value.casefold() for value in state.subtypes)),
        supertypes=tuple(
            sorted(value.casefold() for value in state.supertypes)
        ),
        colors=tuple(sorted(value.upper() for value in state.colors)),
        keywords=_live_query_keywords(condition, state),
        mana_value=int(state.mana_value),
        token=bool(context.get("token", False)),
        commander=bool(context.get("commander",False)),
        tapped=bool(context.get("tapped", False)),
        face_down=context.get("face_down") is True,
        phased_out=bool(context.get("phased_out", False)),
        known_to_actor=bool(context.get("known_to_actor", True)),
        counters=context.get("counters", {}),
        attacking=bool(context.get("attacking", False)),
        blocking=bool(context.get("blocking", False)),
        enchanted=bool(context.get("enchanted", False)),
        equipped=bool(context.get("equipped", False)),
        modified=bool(context.get("modified", False)),
        monstrous_value=(0 if context.get("monstrous", False) else None),
    )
    return object_matches_query(row, condition)


def _ability_presence_dependency_ids(
    effect: ContinuousEffect,
    candidates: Sequence[ContinuousEffect],
) -> frozenset[str]:
    """Order one ability-qualified component after same-layer ability changes."""

    if not (effect.applies.keywords_all or effect.applies.keywords_none):
        return frozenset()
    required = {value.casefold() for value in (*effect.applies.keywords_all,*effect.applies.keywords_none)}
    from .rules.opponent_defensive_removal import removes_any

    def changes_required_ability(candidate: ContinuousEffect) -> bool:
        return any(
            operation.op == "remove_all_abilities"
            or (operation.op == "remove_defensive_keyword_families" and removes_any(required))
            or (operation.op == "remove_landwalk_abilities"
                and (required.intersection(LANDWALK_KEYWORDS) or "landwalk" in required))
            or (
                operation.op in {"add_ability", "remove_ability", "prohibit_ability"}
                and bool(keyword_type_terms((operation.value,))&required
                    or operation.op!='add_ability' and any(keyword_is_removed(wanted,operation.value) for wanted in required))
            )
            for operation in candidate.operations
        )

    return frozenset(
        candidate.effect_id
        for candidate in candidates
        if candidate.effect_id != effect.effect_id
        and changes_required_ability(candidate)
    )


def order_continuous_effects(
    effects: Iterable[ContinuousEffect],
    *,
    dependency_order_version: int | None = CONTINUOUS_DEPENDENCY_ORDER_VERSION,
) -> tuple[list[ContinuousEffect], list[tuple[str, ...]]]:
    """Bind live ability dependencies and order them in the shared layer owner."""
    values = tuple(effects)
    effect_ids = tuple(effect.effect_id for effect in values)
    if len(set(effect_ids)) != len(effect_ids):
        raise ContinuousEffectError(
            "Continuous effect IDs must be unique during evaluation"
        )
    if not values:
        return [], []
    native_order = getattr(_quorune_rules_native, "order_layer_effects", None)
    if native_order is None:
        raise RuntimeError("Build the native rules extension to order continuous effects")
    groups: dict[tuple[int, int], list[ContinuousEffect]] = {}
    for effect in values:
        position = int(effect.layer), _SUBLAYER_ORDER.get((effect.layer, effect.sublayer), 0)
        groups.setdefault(position, []).append(effect)
    grouped_effects = []
    rows = []
    for position, group in sorted(groups.items()):
        grouped_effects.extend(group)
        rows.extend(
            (*position, effect.characteristic_defining, effect.timestamp, effect.effect_id,
             (*effect.depends_on, *_ability_presence_dependency_ids(effect, group)))
            for effect in group
        )
    legacy = dependency_order_version is None
    try:
        result = native_order(rows, legacy)
    except (OverflowError, UnicodeEncodeError):
        # Rank fields that exceed the native row's range in their original order.
        timestamps = {stamp: i for i, stamp in enumerate(sorted({row[3] for row in rows}))}
        identifiers = {key: f"{i:016x}" for i, key in enumerate(sorted(effect_ids))}
        result = native_order([
            (layer, sublayer, defining, timestamps[stamp], identifiers[key],
             tuple(identifiers[item] for item in depends if item in identifiers))
            for layer, sublayer, defining, stamp, key, depends in rows
        ], legacy)
    if result is None:
        raise ContinuousEffectError("Continuous effect IDs must be unique during evaluation")
    ordered, cycles = result
    return [grouped_effects[index] for index in ordered], [
        tuple(grouped_effects[index].effect_id for index in cycle) for cycle in cycles
    ]


def _as_words(value: Any) -> set[str]:
    if value is None:
        return set()
    if isinstance(value, str):
        return {value}
    return {str(item) for item in value}


def _apply_copy_values(
    state: CharacteristicState,
    value: Any,
    *, effect_timestamp: int | None=None,
) -> None:
    if not isinstance(value, Mapping):
        raise ContinuousEffectError("copy_values requires an object")
    from .composition_characteristics import tracks_copied_static_instances
    state._copied_static_tracking=(state._copied_static_tracking
        or tracks_copied_static_instances(state.ability_fragments)
        or tracks_copied_static_instances(value.get('ability_fragments',())))
    has_explicit_executable_text = "executable_text" in value
    for key, replacement in value.items():
        if key == "text":
            state.text = str(replacement)
            if not has_explicit_executable_text:
                state.executable_text = state.text
        elif key in {"supertypes", "card_types", "subtypes", "colors"}:
            setattr(state, key, _as_words(replacement))
        elif key == "abilities":
            state.abilities = [str(item) for item in replacement]
        elif key == "ability_fragments":
            from .composition_characteristics import copied_static_fragments
            state.ability_fragments = list(copied_static_fragments(replacement,effect_timestamp,
                participating=state._copied_static_tracking))
        elif key == "activated_abilities":
            if not isinstance(replacement, (list, tuple)):
                raise ContinuousEffectError(
                    "copy_values.activated_abilities must be an array"
                )
            state.activated_abilities = [
                value
                if isinstance(value, ActivatedAbility)
                else ActivatedAbility.from_dict(thaw_value(value))
                for value in replacement
            ]
        elif hasattr(state, key):
            setattr(state, key, replacement)
        else:
            raise ContinuousEffectError(
                f"Unknown copiable field {key!r}"
            )


def _apply_face_down(
    state: CharacteristicState,
    value: Any,
) -> None:
    values = dict(value or {})
    state.name = str(values.get("name") or "")
    state.mana_cost = str(values.get("mana_cost") or "")
    state.mana_value = float(values.get("mana_value") or 0)
    state.text = str(values.get("text") or "")
    state.executable_text = state.text
    state.supertypes = _as_words(values.get("supertypes"))
    state.card_types = _as_words(
        values.get("card_types", ["Creature"])
    )
    state.subtypes = _as_words(values.get("subtypes"))
    state.colors = _as_words(values.get("colors"))
    state.abilities = [
        str(item) for item in values.get("abilities", [])
    ]
    state.ability_fragments = list(
        canonical_ability_fragments(
            ability_fragment_from_dict(item)
            for item in values.get("ability_fragments", [])
        )
    )
    state.activated_abilities = []
    state.power = int(values.get("power", 2))
    state.toughness = int(values.get("toughness", 2))
    state.loyalty = None
    state.defense = None


def keyword_is_removed(actual, requested):
    return (ordinary_keyword_is_removed(actual, requested)
            or str(requested).casefold() == "banding" and str(actual).casefold() == LEGENDARY_BANDING)


def _apply_ability_operation(
    state: CharacteristicState,
    operation: ContinuousOperation,
    *, effect_timestamp: int | None = None,
) -> bool:
    op = operation.op
    value = operation.value
    if op == "add_ability":
        ability = str(value)
        if not any(keyword_is_removed(ability,term) for term in state.prohibited_keywords) and ability.casefold() not in {
            item.casefold() for item in state.abilities
        }:
            state.abilities.append(ability)
    elif op == 'prohibit_ability':
        state.prohibited_keywords.add(str(value).casefold())
        state.abilities = [ability for ability in state.abilities if not keyword_is_removed(ability,value)]
    elif op in {"remove_ability", "remove_landwalk_abilities"}:
        prior = state.abilities
        if op == "remove_landwalk_abilities":
            state.abilities = [ability for ability in prior if ability.casefold() not in LANDWALK_KEYWORDS]
            removes_landwalk = True
        else:
            state.abilities = [ability for ability in prior if not keyword_is_removed(ability, value)]
            removes_landwalk = str(value).casefold() in LANDWALK_KEYWORDS
        # A printed Landwalk category label describes the named variants. It
        # cannot remain as an unsupported standalone ability after the last one leaves.
        if (removes_landwalk and len(state.abilities) < len(prior)
                and not any(ability.casefold().endswith("walk") and ability.casefold() != "landwalk"
                            for ability in state.abilities)):
            state.abilities = [ability for ability in state.abilities if ability.casefold() != "landwalk"]
    elif op == "remove_defensive_keyword_families":
        from .rules.opponent_defensive_removal import apply_layer
        apply_layer(state)
    elif op == "remove_color_protection":
        prior_fragments = state.ability_fragments
        state.ability_fragments = [fragment for fragment in prior_fragments if not (
            isinstance(fragment, ProtectionSpec) and fragment.quality_kind is ProtectionQualityKind.COLOR
            and fragment.quality == value
        )]
        if (len(state.ability_fragments) < len(prior_fragments)
                and not any(isinstance(fragment, ProtectionSpec) for fragment in state.ability_fragments)):
            state.abilities = [ability for ability in state.abilities if ability.casefold() != "protection"]
    elif op == "add_rules_text":
        line = str(value).strip()
        existing = [item.strip() for item in state.text.splitlines()]
        if line not in existing:
            state.text = "\n".join(
                item for item in (state.text.strip(), line) if item
            )
    elif op == "add_ability_fragment":
        fragment = ability_fragment_from_dict(value)
        if isinstance(fragment, StaticComponentSpec) and fragment.schema_version == 3:
            if effect_timestamp is None:
                raise ContinuousEffectError('A granted characteristic requires its owning continuous effect timestamp')
            fragment = replace(fragment, grant_timestamp=effect_timestamp)
        state.ability_fragments = list(
            canonical_ability_fragments(
                (*state.ability_fragments, fragment)
            )
        )
    elif op == "remove_ability_fragment":
        fragment = ability_fragment_from_dict(value)
        state.ability_fragments = [
            candidate
            for candidate in state.ability_fragments
            if candidate != fragment
        ]
        if isinstance(fragment, StaticComponentSpec):
            # Static components are the shared layer-6 applicability identity
            # for every typed consumer.  Removing one also removes the
            # activation materialized from that same program; trigger and
            # continuous discovery consult the surviving fragment directly.
            state.activated_abilities = [
                ability
                for ability in state.activated_abilities
                if ability.builtin_semantic_key != fragment.semantic_key
            ]
    elif op == "remove_all_abilities":
        state.abilities = []
        state.ability_fragments = []
        state.activated_abilities = []
    else:
        return False
    if op in {'remove_ability', 'prohibit_ability'} and str(value).casefold() == 'reconfigure':
        state.activated_abilities = [ability for ability in state.activated_abilities if not ability.reconfigure]
    return True


def _apply_creature_subtype_change(state, operation, value):
    if not any(kind.casefold() in {"creature", "kindred"} for kind in state.card_types):
        return
    if operation == 'set_creature_subtypes' and tuple(value) == ('borg',):
        from .type_subtype_vocabulary import correlated_subtypes
        noncreature = tuple(kind for kind in state.card_types if kind.casefold() not in {'creature','kindred'})
        state.subtypes = correlated_subtypes(state.subtypes, noncreature)
    else:
        state.subtypes = {word for word in state.subtypes if canonical_creature_subtype(word) is None}
    if operation == "set_creature_subtype":
        state.subtypes.add(value.title())
    elif operation == "set_creature_subtypes":
        state.subtypes.update(word.title() for word in value)
    elif value == "all":
        state.subtypes.update(word.title() for word in CREATURE_SUBTYPES)


def _remove_planeswalker_card_type(state: CharacteristicState) -> None:
    from .type_subtype_vocabulary import PLANESWALKER_SUBTYPES, correlated_subtypes

    state.card_types = {kind for kind in state.card_types if kind.casefold() != "planeswalker"}
    planeswalker_subtypes = {
        subtype for subtype in state.subtypes if subtype.casefold() in PLANESWALKER_SUBTYPES
    }
    state.subtypes.difference_update(planeswalker_subtypes - correlated_subtypes(planeswalker_subtypes, state.card_types))


def _apply_operation(
    state: CharacteristicState,
    operation: ContinuousOperation,
    context: Mapping[str, Any],
    *, effect_timestamp: int | None = None,
) -> None:
    op = operation.op
    value = operation.value
    if op == "copy_values":
        _apply_copy_values(state,value,effect_timestamp=effect_timestamp)
        return
    if op == "face_down":
        _apply_face_down(state, value)
        return
    if op == "set_controller":
        state.controller = str(value)
        return
    if op == "set_name":
        state.name = value
        return
    if op == "insert_name_sticker":
        from .rules.name_stickers import name_with_sticker

        state.name = name_with_sticker(state.name, value["text"], value["position"])
        return
    if op == "replace_text":
        if not isinstance(value, Mapping):
            raise ContinuousEffectError(
                "replace_text requires from/to"
            )
        state.text = state.text.replace(
            str(value.get("from") or ""),
            str(value.get("to") or ""),
        )
        state.executable_text = state.executable_text.replace(
            str(value.get("from") or ""),
            str(value.get("to") or ""),
        )
        # Text-changing effects can alter costs, activation restrictions, and
        # output. Until that grammar is compiled, do not retain a descriptor
        # for the pre-change text.
        state.activated_abilities = []
        return
    if op == "remove_planeswalker_card_type":
        _remove_planeswalker_card_type(state)
        return
    if op == "remove_creature_card_type":
        state.card_types.difference_update(
            kind for kind in tuple(state.card_types) if kind.casefold() == "creature"
        )
        if not any(kind.casefold() == "kindred" for kind in state.card_types):
            state.subtypes.difference_update(
                subtype for subtype in tuple(state.subtypes)
                if canonical_creature_subtype(subtype) is not None
            )
        return
    if op == 'set_basic_land_types':
        if not any(kind.casefold()=='land' for kind in state.card_types):
            return
        state.subtypes={subtype for subtype in state.subtypes
            if subtype.casefold().replace('’',"'") not in LAND_SUBTYPES}|set(value)
        state.abilities=[]
        state.ability_fragments=[]
        state.activated_abilities=[]
        return
    if op in {"set_linked_exile_creature_subtypes", "set_linked_exile_creature_stats"}:
        resolver = context.get("linked_exile_characteristics")
        if not callable(resolver):
            raise ContinuousEffectError("Linked exile characteristics require a public-state resolver")
        statistics = op == "set_linked_exile_creature_stats"
        values = resolver(value, statistics=statistics)
        if values is not None and statistics:
            from .continuous_stat_operations import apply_stat_operation

            apply_stat_operation(state, ContinuousOperation("set_power_toughness", values), context)
        elif values is not None:
            _apply_creature_subtype_change(state, "set_creature_subtypes", values)
        return
    if op == "add_creature_for_enchantment_threshold":
        state.card_types.add("Creature")
        return
    if op in {"set_creature_subtype", "set_creature_subtypes", "set_creature_subtype_set"}:
        _apply_creature_subtype_change(state, op, value)
        return
    if op in {"set_types", "add_types", "remove_types"}:
        target = (
            "card_types"
            if operation.field in {None, "card_types"}
            else str(operation.field)
        )
        if target not in {"supertypes", "card_types", "subtypes"}:
            raise ContinuousEffectError(
                f"Invalid type field {target!r}"
            )
        values = _as_words(value)
        current = getattr(state, target)
        if op == "set_types":
            if target=='card_types':
                from .type_subtype_vocabulary import correlated_subtypes
                values.update(kind for kind in current if kind.casefold() in {'instant','sorcery'})
                state.subtypes=correlated_subtypes(state.subtypes,values)
            setattr(state, target, values)
        elif op == "add_types":
            current.update(values)
        elif target == "subtypes":
            removed = {word.casefold().replace("’", "'") for word in values}
            current.difference_update({
                word for word in current
                if word.casefold().replace("’", "'") in removed
            })
        else:
            current.difference_update(values)
        return
    if op in {"set_colors", "add_colors", "remove_colors"}:
        values = {item.upper() for item in _as_words(value)}
        if op == "set_colors":
            state.colors = values
        elif op == "add_colors":
            state.colors.update(values)
        else:
            state.colors.difference_update(values)
        return
    if op == "remove_all_colors":
        state.colors.clear()
        return
    if _apply_ability_operation(state, operation, effect_timestamp=effect_timestamp):
        return
    from .continuous_stat_operations import apply_stat_operation
    if apply_stat_operation(state,operation,context):return
    raise ContinuousEffectError(
        f"Unsupported continuous operation {op!r}"
    )


def _materialize_intrinsic_mana(state: CharacteristicState) -> None:
    state._intrinsic_mana_abilities = intrinsic_land_mana_abilities(
        state.card_types, state.subtypes,
        existing_abilities=state.activated_abilities,
    )
    state.activated_abilities.extend(state._intrinsic_mana_abilities)


def _validate_recipient_scope_plan(effects: Sequence[ContinuousEffect]) -> None:
    members = [effect for effect in effects if effect.recipient_scope_anchor is not None]
    if not members:
        return
    anchors = {effect.effect_id: effect for effect in members
               if effect.effect_id == effect.recipient_scope_anchor}
    for effect in members:
        anchor = anchors.get(effect.recipient_scope_anchor)
        if (anchor is None or effect.source_id != anchor.source_id or effect.timestamp != anchor.timestamp
                or effect.applies != anchor.applies):
            raise ContinuousEffectError("A later effect must share its earlier recipient scope")


def _matches_effect_recipient(effect, state, context, memberships):
    anchor = effect.recipient_scope_anchor
    if anchor is not None and anchor != effect.effect_id:
        return memberships[anchor]
    matched = _matches(effect.applies, state, context)
    if anchor is not None:
        memberships[anchor] = matched
    return matched


_STANDARD_LAYER_OWNERS = (
    _matches, _matches_effect_recipient, _apply_operation, order_continuous_effects, object_matches_query,
)


def evaluate_continuous_effects(
    base: CharacteristicState,
    effects: Iterable[ContinuousEffect],
    *,
    context: Mapping[str, Any] | None = None,
    type_order=None,
    track_temporary_pt: bool = False,
    _retain_activated_models: bool = False,
) -> ContinuousEvaluation:
    # Reusing a state must rebuild derived abilities at the layer boundary.
    # Remove only descriptors this evaluator actually created, preserving the
    # factory's rejection of caller-supplied reserved IDs.
    previous_intrinsic = base._intrinsic_mana_abilities
    base.activated_abilities[:] = [
        ability for ability in base.activated_abilities
        if not any(ability is previous for previous in previous_intrinsic)
    ]
    base._intrinsic_mana_abilities = ()
    base.prohibited_keywords.clear()
    context = dict(context or {})
    present: list[ContinuousEffect] = []
    inapplicable: list[str] = []
    for effect in effects:
        if (
            effect.duration
            is ContinuousEffectDuration.WHILE_SOURCE_PRESENT
            and not effect.source_present
        ):
            inapplicable.append(effect.effect_id)
            continue
        present.append(effect)
    # Empty, unordered evaluations always fall through the native evaluator.
    if ((present or type_order is not None or context.get("type_order") is not None)
            and _quorune_rules_native is not None and all(owner is standard for owner, standard in zip(
                (_matches, _matches_effect_recipient, _apply_operation, order_continuous_effects, object_matches_query),
                _STANDARD_LAYER_OWNERS,
            ))):
        from .continuous_native import evaluate_static_layers

        native_result = evaluate_static_layers(
            base, present, context, inapplicable, track_temporary_pt=track_temporary_pt,
            type_order=type_order if type_order is not None else context.get("type_order"),
            _retain_activated_models=_retain_activated_models,
        )
        if native_result is not None:
            return native_result
    from .continuous_type_dependencies import (
        bind_type_applicability_dependencies, effects_with_live_type_recipient_scopes,
        retain_active_type_recipient_scopes,
    )
    order = type_order if type_order is not None else context.get("type_order")
    present = list(retain_active_type_recipient_scopes(present, order))
    ordered, cycles = order_continuous_effects(
        bind_type_applicability_dependencies(present, base, context),
        dependency_order_version=context.get(CONTINUOUS_DEPENDENCY_ORDER_FIELD, CONTINUOUS_DEPENDENCY_ORDER_VERSION),
    )
    _validate_recipient_scope_plan(present)
    memberships: dict[str, bool] = {}
    applied: list[str] = []
    intrinsic_ready=False
    before_power_modifiers = True
    base_power = None
    stat_baseline = None
    uncertain_stat_baseline = False
    for effect in effects_with_live_type_recipient_scopes(ordered, present, base, context, cycles, order):
        if not intrinsic_ready and effect.layer>Layer.TYPE:
            _materialize_intrinsic_mana(base)
            intrinsic_ready=True
        if effect.relation in {
            ContinuousEffectRelation.SOURCE_OBJECT,
            ContinuousEffectRelation.SOURCE_ATTACHED_TO_OBJECT,
            ContinuousEffectRelation.SOURCE_PAIRED_WITH_OBJECT,
            ContinuousEffectRelation.SOURCE_RING_BEARER_OBJECT,
            ContinuousEffectRelation.SOURCE_CONTROLLED_AURA_RECIPIENT,
            ContinuousEffectRelation.SOURCE_BLOCK_COUNTERPART_OBJECT,
            ContinuousEffectRelation.SOURCE_COUNTER_PLACEMENT_RECIPIENT,
            ContinuousEffectRelation.SOURCE_ATTACK_HISTORY_RECIPIENT,
            ContinuousEffectRelation.SOURCE_NAMED_LAND_RECIPIENT,
        }:
            object_id = str(context.get("object_id") or "")
            logical_object_id = str(
                context.get("logical_object_id") or ""
            )
            if (
                effect.related_object is None
                or object_id != effect.related_object.object_id
                or logical_object_id
                != effect.related_object.logical_object_id
            ):
                inapplicable.append(effect.effect_id)
                continue
        if effect.locked_objects:
            object_id = str(context.get("object_id") or "")
            logical_object_id = str(
                context.get("logical_object_id") or ""
            )
            if not object_id or not logical_object_id:
                inapplicable.append(effect.effect_id)
                continue
            identity = ContinuousObjectIdentity(
                object_id=object_id,
                logical_object_id=logical_object_id,
            )
            if identity not in effect.locked_objects:
                inapplicable.append(effect.effect_id)
                continue
        if before_power_modifiers and effect.sublayer in {"7c", "7d"}:
            base_power = base.power
            before_power_modifiers = False
        # Applicability is evaluated against the characteristics produced by
        # earlier layers, not the object's unmodified starting values.
        if not _matches_effect_recipient(effect, base, context, memberships):
            inapplicable.append(effect.effect_id)
            continue
        advance_baseline = False
        if track_temporary_pt:
            expiring = is_expiring_resolution(effect)
            if effect.layer is Layer.POWER_TOUGHNESS:
                if expiring and stat_baseline is None:
                    stat_baseline = (base.power, base.toughness)
                advance_baseline = stat_baseline is not None and not expiring
            elif expiring and (
                effect.layer is not Layer.ABILITY
                or any(operation.op != "add_ability" for operation in effect.operations)
            ):
                # An earlier transformation can change the available static
                # stat abilities as well as the selected scalar operations.
                uncertain_stat_baseline = True
        for operation in effect.operations:
            if operation.op == 'add_ability' and (
                str(context.get('object_id') or ''), str(context.get('logical_object_id') or ''),
                str(operation.value).casefold(),
            ) in effect.denied_keyword_grants:
                continue
            if advance_baseline:
                before_stats = (base.power, base.toughness)
            _apply_operation(base, operation, context, effect_timestamp=effect.timestamp)
            if advance_baseline:
                stat_baseline = advance_stat_baseline(stat_baseline, operation, before_stats, (base.power, base.toughness))
        if effect.layer == Layer.COPY:
            # 613.2c includes face-down changes. Never retain a nested
            # snapshot of an overwritten or concealed identity.
            base.copiable_values = {}
            base.copiable_values = base.snapshot()
        applied.append(effect.effect_id)
    if not intrinsic_ready:
        _materialize_intrinsic_mana(base)
    temporary_pt = None
    if stat_baseline is not None:
        temporary_pt = (None, None) if uncertain_stat_baseline else (
            base.power - stat_baseline[0] if base.power is not None and stat_baseline[0] is not None else None,
            base.toughness - stat_baseline[1] if base.toughness is not None and stat_baseline[1] is not None else None,
        )
    return ContinuousEvaluation(
        characteristics=base.snapshot(_retain_activated_models=_retain_activated_models),
        applied_effects=tuple(applied),
        dependency_cycles=tuple(cycles),
        inapplicable_effects=tuple(inapplicable),
        base_power=base.power if before_power_modifiers else base_power,
        temporary_pt=temporary_pt,
    )
