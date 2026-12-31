from __future__ import annotations

import copy
from dataclasses import dataclass, replace
from functools import lru_cache
import json
import re
from typing import Any, Callable, Iterable, Mapping, Sequence

from .continuous_effects import (
    CharacteristicState,
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
    evaluate_continuous_effects,
)
from .continuous_effect_model import (
    CONTINUOUS_DEPENDENCY_ORDER_FIELD, CONTINUOUS_DEPENDENCY_ORDER_VERSION, ContinuousEffectError,
)
from .model import CardInstance
from .morph import MORPH_FACE_DOWN_ANNOTATION
from .keyword_counters import keyword_counter_abilities
from .declaration_fragments import DeclarationRestrictionTemplate
from .util import rules_descriptor_cache_key, unique_preserving_order
from .ability_fragments import (
    ability_fragment_from_dict,
    ability_fragment_to_dict,
    canonical_ability_fragment_dicts,
    canonical_ability_fragments,
)
from .abilities import compiled_activation_models, read_compiled_activated_ability, snapshot_activation_models
from .characteristic_read_frames import (
    DetachedLibraryEvaluation, _copy_root_read, copy_characteristic_base, copy_detached_library_base,
)
from .defined_token_faces import DEFINED_TOKEN_FACES_FIELD, defined_token_current_characteristics
from .characteristic_fragments import (
    AllCreatureTypesCharacteristicDefinitionSpec,
    ColorlessCharacteristicDefinitionSpec,
    DEFINING_LIFE_SCOPES,
    FixedCreatureSubtypeDefinitionSpec,
    PowerToughnessCalculation,
    CharacteristicQuantityScope,
    QueryCharacteristicModifierSpec,
    QueryPowerToughnessDefinitionSpec,
    CharacteristicQuantitySpec,
)
from .creature_subtypes import CREATURE_SUBTYPES, canonical_creature_subtype
from .type_subtype_vocabulary import CARD_SUPERTYPES, CARD_TYPES, subtype_terms
from .all_colors import AllColorsCharacteristicDefinitionSpec,ALL_COLORS
from .basic_land_types import AllNonbasicLandTypesDefinitionSpec, NONBASIC_LAND_SUBTYPES
from .off_battlefield_creatures import OffBattlefieldSelfCreatureSpec


# The legacy hand-cast schema imports this narrower set. Parsing a plane,
# for example, must not grant a new shared-type casting permission.
_CARD_TYPES = frozenset(CARD_TYPES).difference({"conspiracy", "phenomenon", "plane", "scheme", "vanguard"})


def type_parts(type_line: str) -> tuple[set[str], set[str], set[str]]:
    """Parse the public type-line vocabulary used by characteristic layers."""

    if type(type_line) is not str:
        return _parse_type_parts(type_line)
    types, subtypes, supertypes = _cached_type_parts(type_line)
    return set(types), set(subtypes), set(supertypes)


@lru_cache(maxsize=512)
def _cached_type_parts(type_line: str) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    types, subtypes, supertypes = _parse_type_parts(type_line)
    return frozenset(types), frozenset(subtypes), frozenset(supertypes)


def _parse_type_parts(type_line: str) -> tuple[set[str], set[str], set[str]]:
    # Combined split-card values can include two Oracle type lines. Parse
    # each suffix with its own types, never treat the separator as a subtype.
    if "//" in type_line:
        types, subtypes, supertypes = set(), set(), set()
        for line in type_line.split("//"):
            current, terms, supers = _parse_type_parts(line)
            types.update(current)
            subtypes.update(terms)
            supertypes.update(supers)
        return types, subtypes, supertypes
    normalized = type_line.replace("–", "—")
    left, separator, right = normalized.partition("—")
    if not separator:
        left, _, right = normalized.partition("-")
    words = set(left.casefold().split())
    types = words.intersection(CARD_TYPES)
    return types, subtype_terms(right, types), words.intersection(CARD_SUPERTYPES)


def render_layered_type_line(values: Mapping[str, Any]) -> str:
    left = [
        *_ordered_words(values["supertypes"], "Basic Legendary Snow World".split()),
        *_ordered_words(values["card_types"],
                        "Artifact Battle Creature Enchantment Instant Kindred Land Planeswalker Sorcery".split()),
    ]
    right = [str(value).title() for value in values["subtypes"]]
    return " ".join(left) + (f" — {' '.join(right)}" if right else "")


def _numeric(value: Any) -> int | None:
    if value is None or type(value) is int:
        return value
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True, slots=True)
class LiveCharacteristics:
    """CR 306.5c, 310.4c. Type changes gate the value, not the counters."""

    loyalty: int | None
    defense: int | None

    @classmethod
    def battlefield(cls, card: CardInstance, types: set[str]) -> LiveCharacteristics:
        return cls(
            max(0, int(card.counters.get("loyalty", 0))) if "planeswalker" in types else None,
            max(0, int(card.counters.get("defense", 0))) if "battle" in types else None,
        )

    @classmethod
    def project(cls, card: CardInstance, result: dict[str, Any]) -> None:
        """Apply only to current characteristics after type changes, never to copy seeds."""
        if card.zone != "battlefield" and result.get("loyalty") is None and result.get("defense") is None:
            return
        types = type_parts(str(result.get("type_line") or ""))[0]
        if card.zone == "battlefield":
            live = cls.battlefield(card, types)
            for field, value in (("loyalty", live.loyalty), ("defense", live.defense)):
                if value is not None or field in result:
                    result[field] = None if value is None else str(value)
            return
        # Off the battlefield the copiable values remain printed, including X.
        if "planeswalker" not in types and "loyalty" in result:
            result["loyalty"] = None
        if "battle" not in types and "defense" in result:
            result["defense"] = None


def _printed_stat(value: Any) -> int | None:
    if value is None:
        return None
    number=_numeric(value)
    if number is not None:return number
    text=str(value).replace(' ','')
    star=re.fullmatch(r'(?:(?P<left>[+-]?\d+)\+)?\*(?:(?P<sign>[+-])(?P<right>\d+))?',text)
    if star is None:return None
    return int(star['left'] or 0)+(int(star['right'] or 0)*(-1 if star['sign']=='-' else 1))


def _annotation_terms(
    card: CardInstance,
) -> tuple[dict[str, Any], list[str], list[str]]:
    annotations = card.annotations
    if not annotations:
        return {}, [], []
    temporary = dict(annotations.get("until_end_of_turn") or {})
    overrides = dict(annotations.get("copy_overrides") or {})
    from .rules.copied_flip_faces import current_flip_copy_values
    overrides = current_flip_copy_values(card, overrides)
    if DEFINED_TOKEN_FACES_FIELD in overrides:
        overrides = defined_token_current_characteristics(card, overrides)
    from .shared_type_doors import SHARED_TYPE_COPY_FIELD
    if SHARED_TYPE_COPY_FIELD in overrides:
        from .rules.room_copy_values import room_copy_characteristics
        overrides = room_copy_characteristics(card, overrides)
    added_types = [
        str(value).strip()
        for value in card.annotations.get("continuous_add_types", [])
        if str(value).strip()
    ] + [
        str(value).strip()
        for value in temporary.get("add_types", [])
        if str(value).strip()
    ]
    chosen_subtype: list[str] = []
    if card.annotations.get("chosen_creature_type_adds_subtype"):
        chosen = canonical_creature_subtype(card.annotations.get("chosen_creature_type"))
        if chosen is None:
            raise ContinuousEffectError("A chosen creature type must be one current creature subtype")
        chosen_subtype.append(chosen.title())
    added_subtypes = chosen_subtype + [
        str(value).strip()
        for value in card.annotations.get("continuous_add_subtypes", [])
        if str(value).strip()
    ] + [
        str(value).strip()
        for value in temporary.get("add_subtypes", [])
        if str(value).strip()
    ]
    from .manifest import is_manifest_aura
    if is_manifest_aura(card):
        added_subtypes.append("Aura")
    return overrides, added_types, added_subtypes


def _activation_models(values):
    if type(values) in (tuple, list) and not values:
        return ()
    models = compiled_activation_models(values)
    if models is not None:
        return models
    return (read_compiled_activated_ability(value) for value in values)


def _layer_keywords(data):
    keywords = list(data.get("keywords") or [])
    if "absorb_instances" not in data and not any(
        isinstance(word, str) and word.strip().casefold() == "absorb" for word in keywords
    ):
        return keywords
    from .damage_prevention_scope import AbsorbLimit

    # Compile printed instances before a numbered layer-six grant can
    # obscure the bare keyword. Explicit snapshots (including empty) win.
    amounts = AbsorbLimit.effective_instances(data)
    if not amounts and "absorb_instances" not in data:
        return keywords
    return [
        *(word for word in keywords if AbsorbLimit.number(word) is None
          and not (isinstance(word, str) and word.strip().casefold() == "absorb")),
        *(f"Absorb {number}" for number in amounts),
    ]


def _is_unresolved_stat(value: Any, parsed: int | None) -> bool:
    return parsed is None and isinstance(value, str) and bool(value.strip())


def _base_characteristic_state(
    card: CardInstance, result: Mapping[str, Any], *, resolve_undefined_stats: bool = True,
) -> CharacteristicState:
    card_types, subtypes, supertypes = type_parts(
        str(result.get("type_line") or "")
    )
    text = result.get("oracle_text") or ""
    raw_power = result.get("power")
    raw_toughness = result.get("toughness")
    power = (_printed_stat if resolve_undefined_stats else _numeric)(raw_power)
    toughness = (_printed_stat if resolve_undefined_stats else _numeric)(raw_toughness)
    state = CharacteristicState(
        name=str(result.get("name", "") if card.shared_type_doors is not None else result["name"] if isinstance(result.get("name"), str) else card.printed_name),
        controller=card.controller,
        mana_cost=str(result.get("mana_cost") or ""),
        mana_value=float(result.get("mana_value") or 0),
        text=str(text),
        _display_only="executable_oracle_text" in result and not result["executable_oracle_text"],
        color_indicator=tuple(result.get("color_indicator") or ()),
        additional_rules_names=tuple(result.get("additional_rules_names") or ()),
        executable_text=str(result.get("executable_oracle_text", text) or ""),
        supertypes=supertypes,
        card_types=card_types,
        subtypes=subtypes,
        colors={str(value).upper() for value in result.get("colors", [])},
        abilities=[str(value) for value in _layer_keywords(result)],
        ability_fragments=list(
            canonical_ability_fragments(
                result.get("ability_fragments", ())
            )
        ),
        activated_abilities=list(_activation_models(result.get("activated_abilities", ()))),
        power=power,
        toughness=toughness,
        loyalty=_numeric(result.get("loyalty")),
        defense=_numeric(result.get("defense")),
    )
    state._unresolved_power = _is_unresolved_stat(raw_power, power)
    state._unresolved_toughness = _is_unresolved_stat(raw_toughness, toughness)
    return state


def _copy_effect(card: CardInstance, overrides: Mapping[str, Any]) -> ContinuousEffect | None:
    if type(overrides) is not dict or type(card.object_id) is not str:
        return _build_copy_effect(card.object_id, overrides)
    if not overrides:
        return None
    key = rules_descriptor_cache_key(overrides, characteristic_copy=True)
    if key is not None:
        return _cached_copy_effect(card.object_id, key)
    return _build_copy_effect(card.object_id, overrides)


@lru_cache(maxsize=4096)
def _cached_copy_effect(object_id: str, encoded: str) -> ContinuousEffect | None:
    # Decoding creates a private graph. The operation freezes the selected
    # fields before this result can escape or enter the cache.
    return _build_copy_effect(object_id, json.loads(encoded), owned=True)


def _build_copy_effect(
    object_id: str,
    overrides: Mapping[str, Any],
    *,
    owned: bool = False,
) -> ContinuousEffect | None:
    copy_values: dict[str, Any] = {}
    field_map = {
        "name": "name",
        "mana_cost": "mana_cost",
        "mana_value": "mana_value",
        "oracle_text": "text",
        "display_text": "text",
        "executable_oracle_text": "executable_text",
        "power": "power",
        "toughness": "toughness",
        "loyalty": "loyalty",
        "defense": "defense",
        "colors": "colors",
        "keywords": "abilities",
        "ability_fragments": "ability_fragments",
        "activated_abilities": "activated_abilities",
    }
    numeric_fields = {"power", "toughness", "loyalty", "defense"}
    for source_field, target_field in field_map.items():
        if source_field not in overrides:
            continue
        value = overrides[source_field]
        if not owned:
            value = copy.deepcopy(value)
        if target_field in numeric_fields:
            value = _numeric(value)
            if value is None:
                continue
        copy_values[target_field] = value
    if "absorb_instances" in overrides or "keywords" in overrides:
        copy_values["abilities"] = _layer_keywords(overrides)
    if (
        "display_text" in overrides
        and "oracle_text" not in overrides
        and "executable_oracle_text" not in overrides
    ):
        # Display-only prose is still a copiable visible characteristic, but
        # it is not an executable Oracle program.  Supplying the empty value
        # explicitly also prevents the layer-1 compatibility rule from
        # mirroring copied display text into executable_text.
        copy_values["executable_text"] = ""
    if (
        "oracle_text" in overrides
        and "activated_abilities" not in overrides
    ):
        copy_values["activated_abilities"] = []
    if overrides.get("type_line") is not None:
        copied_types, copied_subtypes, copied_supertypes = type_parts(
            str(overrides["type_line"])
        )
        copy_values.update(
            {
                "card_types": sorted(copied_types),
                "subtypes": sorted(copied_subtypes),
                "supertypes": sorted(copied_supertypes),
            }
        )
    if not copy_values:
        return None
    return ContinuousEffect(
        effect_id=f"{object_id}:copy",
        source_id=object_id,
        layer=Layer.COPY,
        sublayer="1a",
        timestamp=0,
        operations=(ContinuousOperation("copy_values", copy_values),),
        duration=ContinuousEffectDuration.ZONE_OBJECT,
    )


def _definition_fragments(base, overrides):
    """Only the current face's intrinsic program can supply CR 604.3a definitions.

    A copy can explicitly clear a printed program. Layer-six grants never
    supply a definition, even if their payload equals a printed fragment.
    """
    return canonical_ability_fragments(overrides.get(
        "ability_fragments", base.get("ability_fragments", ())
    ))


def defines_all_creature_types(fragments):
    """Intrinsic program shared by pregame deck checks and both type views."""
    return any(isinstance(fragment, AllCreatureTypesCharacteristicDefinitionSpec)
               for fragment in fragments)


def _has_all_colors_definition(fragments):
    return any(isinstance(fragment, AllColorsCharacteristicDefinitionSpec) for fragment in fragments)


def _fixed_creature_subtypes(fragments):
    return tuple(sorted({
        subtype
        for fragment in fragments
        if isinstance(fragment, FixedCreatureSubtypeDefinitionSpec)
        for subtype in fragment.subtypes
    }))


def _subtype_definition_effect(
    card: CardInstance,
    *,
    enabled: bool,
    name: str,
    subtypes: Iterable[str],
    face_down_values: Any,
    ignore_face_down: bool,
) -> ContinuousEffect | None:
    if not enabled or (
        card.face_down
        and not ignore_face_down
        and face_down_values is not None
    ):
        return None
    return ContinuousEffect(
        effect_id=f"{card.object_id}:{name}",
        source_id=card.object_id,
        layer=Layer.TYPE,
        sublayer="4",
        timestamp=0,
        operations=(
            ContinuousOperation(
                "add_types",
                sorted(subtypes),
                field="subtypes",
            ),
        ),
        characteristic_defining=True,
        duration=ContinuousEffectDuration.ZONE_OBJECT,
    )


def _copy_layer_effects(card,overrides):
    from dataclasses import replace
    from .composition_characteristics import composition_copy_effect
    from .replacement.face_status_copy import COPY_HISTORY_FIELD, ScopedCopyValues

    copy_effect = _copy_effect(card,overrides)
    history = card.annotations.get(COPY_HISTORY_FIELD)
    if copy_effect is not None and history is not None:
        timestamp = ScopedCopyValues.from_dict(history).effective.timestamp
        copy_effect = replace(copy_effect,timestamp=timestamp)
    return [effect for effect in (copy_effect,composition_copy_effect(card)) if effect is not None]


def _suspect_ability_effect(card: CardInstance) -> ContinuousEffect:
    prohibition = DeclarationRestrictionTemplate(
        template_id="intrinsic-block-prohibition-v1", declarations=("block",), scope="self",
    )
    return ContinuousEffect(
        effect_id=f"{card.object_id}:suspected-abilities", source_id=card.object_id,
        layer=Layer.ABILITY, sublayer="6", timestamp=card.suspected_at,
        operations=(
            ContinuousOperation("add_ability", "Menace"),
            ContinuousOperation("add_ability_fragment", ability_fragment_to_dict(prohibition)),
        ),
        duration=ContinuousEffectDuration.ZONE_OBJECT,
    )


def _object_continuous_effects(
    card: CardInstance,
    overrides: Mapping[str, Any],
    added_types: Sequence[str],
    added_subtypes: Sequence[str],
    *,
    has_all_creature_types_definition: bool,
    has_all_nonbasic_land_types_definition: bool,
    has_colorless_definition: bool,
    has_all_colors_definition: bool,
    fixed_creature_subtypes: tuple[str, ...],
    ignore_face_down: bool = False,
) -> list[ContinuousEffect]:
    effects = _copy_layer_effects(card,overrides)
    face_down_values = card.annotations.get(MORPH_FACE_DOWN_ANNOTATION)
    if card.face_down and not ignore_face_down and face_down_values is not None:
        effects.append(
            ContinuousEffect(
                effect_id=f"{card.object_id}:face-down",
                source_id=card.object_id,
                layer=Layer.COPY,
                sublayer="1b",
                timestamp=0,
                operations=(
                    ContinuousOperation("face_down", face_down_values),
                ),
                duration=ContinuousEffectDuration.ZONE_OBJECT,
            )
        )
    concealed = card.face_down and not ignore_face_down and face_down_values is not None
    if (has_colorless_definition or has_all_colors_definition) and not concealed:
        effects.append(
            ContinuousEffect(
                effect_id=f"{card.object_id}:"+('all-colors-definition' if has_all_colors_definition else 'colorless-definition'),
                source_id=card.object_id,
                layer=Layer.COLOR,
                sublayer="5",
                timestamp=0,
                operations=(ContinuousOperation('set_colors',ALL_COLORS) if has_all_colors_definition else ContinuousOperation("remove_all_colors"),),
                characteristic_defining=True,
                duration=ContinuousEffectDuration.ZONE_OBJECT,
            )
        )
    for enabled, name, subtypes in (
        (has_all_creature_types_definition, "all-creature-types-definition", CREATURE_SUBTYPES),
        (bool(fixed_creature_subtypes), "fixed-creature-subtypes-definition", fixed_creature_subtypes),
        (has_all_nonbasic_land_types_definition, "all-nonbasic-land-types-definition", NONBASIC_LAND_SUBTYPES),
    ):
        if effect := _subtype_definition_effect(
            card, enabled=enabled, name=name, subtypes=subtypes,
            face_down_values=face_down_values, ignore_face_down=ignore_face_down,
        ):
            effects.append(effect)
    from .bestow import is_bestowed_aura

    type_operations: list[ContinuousOperation] = []
    if is_bestowed_aura(card):
        type_operations.extend(
            (
                ContinuousOperation(
                    "set_types", ["Enchantment"], field="card_types"
                ),
                ContinuousOperation(
                    "set_types", ["Aura"], field="subtypes"
                ),
            )
        )
    if added_types:
        type_operations.append(
            ContinuousOperation("add_types", added_types, field="card_types")
        )
    if added_subtypes:
        type_operations.append(
            ContinuousOperation(
                "add_types", added_subtypes, field="subtypes"
            )
        )
    if type_operations:
        effects.append(
            ContinuousEffect(
                effect_id=f"{card.object_id}:types",
                source_id=card.object_id,
                layer=Layer.TYPE,
                sublayer="4",
                timestamp=card.zone_timestamp,
                operations=tuple(type_operations),
                duration=ContinuousEffectDuration.ZONE_OBJECT,
            )
        )
    if card.temporary_keywords:
        effects.append(
            ContinuousEffect(
                effect_id=f"{card.object_id}:keywords",
                source_id=card.object_id,
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=card.zone_timestamp,
                operations=tuple(
                    ContinuousOperation("add_ability", keyword)
                    for keyword in card.temporary_keywords
                ),
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            )
        )
    counter_abilities = keyword_counter_abilities(card.counters)
    # CR 613.7c. Preserve historical effect identity for unstamped records.
    groups: dict[int | None, list[str]] = {}
    for ability in counter_abilities:
        stamp = card.keyword_counter_timestamps.get(ability.casefold())
        groups.setdefault(stamp, []).append(ability)
    for stamp, abilities in groups.items():
        suffix = "" if stamp is None else f":{stamp}"
        effects.append(
            ContinuousEffect(
                effect_id=f"{card.object_id}:keyword-counters{suffix}",
                source_id=card.object_id,
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=card.zone_timestamp if stamp is None else stamp,
                operations=tuple(
                    ContinuousOperation("add_ability", keyword)
                    for keyword in abilities
                ),
                duration=ContinuousEffectDuration.ZONE_OBJECT,
            )
        )
    raw_granted_fragments = card.annotations.get(
        "granted_ability_fragments", ()
    )
    if raw_granted_fragments:
        try:
            granted_fragments = canonical_ability_fragments(
                raw_granted_fragments
            )
        except (TypeError, ValueError) as exc:
            raise ContinuousEffectError(
                "granted ability fragments are malformed"
            ) from exc
        if card.annotations.get("granted_ability_original_names") is not None:
            granted_fragments = rewrite_gained_ability_fragments(
                card,
                granted_fragments,
                recipient_name=(
                    overrides["name"]
                    if isinstance(overrides, Mapping)
                    and type(overrides.get("name")) is str
                    and overrides["name"].strip()
                    else card.printed_name
                ),
            )
        effects.append(
            ContinuousEffect(
                effect_id=f"{card.object_id}:granted-ability-fragments",
                source_id=card.object_id,
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=card.zone_timestamp,
                operations=tuple(
                    ContinuousOperation(
                        "add_ability_fragment",
                        ability_fragment_to_dict(fragment),
                    )
                    for fragment in granted_fragments
                ),
                duration=ContinuousEffectDuration.ZONE_OBJECT,
            )
        )
    if card.suspected_at is not None:
        effects.append(_suspect_ability_effect(card))
    return effects


def _validate_granted_original_names(original_names: Any) -> str | Mapping[str, str]:
    if isinstance(original_names, str):
        if not original_names.strip():
            raise ContinuousEffectError(
                "granted_ability_original_names must be a nonempty string or mapping"
            )
        return original_names
    if not isinstance(original_names, Mapping):
        raise ContinuousEffectError(
            "granted_ability_original_names must be a nonempty string or mapping"
        )
    for key, value in original_names.items():
        if type(key) is not str or not key.strip() or type(value) is not str or not value.strip():
            raise ContinuousEffectError(
                "granted_ability_original_names entries must map nonempty strings to nonempty strings"
            )
    return original_names


def _granted_original_name_for_fragment(
    original_names: str | Mapping[str, str],
    *,
    ability_id: str | None,
    semantic_key: str | None,
) -> str | None:
    if isinstance(original_names, str):
        return original_names
    if ability_id is not None and ability_id in original_names:
        return original_names[ability_id]
    if semantic_key is not None and semantic_key in original_names:
        return original_names[semantic_key]
    return None


def rewrite_gained_ability_fragments(
    card: CardInstance,
    fragments: Sequence[Any],
    *,
    recipient_name: str | None = None,
) -> tuple[Any, ...]:
    """CR 201.5b: rewrite self-name text on runtime-gained abilities unless CR 201.5a-bound."""
    from .ability_fragments import GrantedActivatedAbilitySpec, GrantedTriggeredAbilitySpec
    from .rules.source_references import SourceReferenceError, substitute_gained_ability_self_name

    raw_original_names = card.annotations.get("granted_ability_original_names")
    if raw_original_names is None:
        return tuple(fragments)
    original_names = _validate_granted_original_names(raw_original_names)
    granted_source_refs = card.annotations.get("granted_source_references")
    if granted_source_refs is not None and not isinstance(granted_source_refs, Mapping):
        raise ContinuousEffectError("granted_source_references must be a mapping")
    bound_keys = set(granted_source_refs) if isinstance(granted_source_refs, Mapping) else set()
    if recipient_name is None:
        copy_overrides = card.annotations.get("copy_overrides")
        recipient_name = (
            copy_overrides["name"]
            if isinstance(copy_overrides, Mapping)
            and type(copy_overrides.get("name")) is str
            and copy_overrides["name"].strip()
            else card.printed_name
        )
    if type(recipient_name) is not str or not recipient_name.strip():
        return tuple(fragments)
    rewritten: list[Any] = []
    for raw in fragments:
        is_mapping = isinstance(raw, Mapping)
        try:
            fragment = ability_fragment_from_dict(raw) if is_mapping else raw
        except (TypeError, ValueError) as exc:
            raise ContinuousEffectError("granted ability fragments are malformed") from exc
        if not isinstance(fragment, (GrantedTriggeredAbilitySpec, GrantedActivatedAbilitySpec)):
            rewritten.append(raw)
            continue
        ability_id = fragment.ability_id
        semantic_key = fragment.semantic_key
        # CR 201.5a foreign-grantor references must NEVER be rewritten to the recipient's name.
        if ability_id in bound_keys or semantic_key in bound_keys:
            rewritten.append(raw)
            continue
        original_name = _granted_original_name_for_fragment(
            original_names,
            ability_id=ability_id,
            semantic_key=semantic_key,
        )
        if original_name is None:
            rewritten.append(raw)
            continue
        try:
            if isinstance(fragment, GrantedTriggeredAbilitySpec):
                new_label = substitute_gained_ability_self_name(
                    fragment.label,
                    original_name=original_name,
                    recipient_name=recipient_name,
                )
                updated = (
                    replace(fragment, label=new_label)
                    if new_label != fragment.label
                    else fragment
                )
            else:
                new_cost = substitute_gained_ability_self_name(
                    fragment.cost_text,
                    original_name=original_name,
                    recipient_name=recipient_name,
                )
                new_effect = substitute_gained_ability_self_name(
                    fragment.effect_text,
                    original_name=original_name,
                    recipient_name=recipient_name,
                )
                updated = (
                    replace(fragment, cost_text=new_cost, effect_text=new_effect)
                    if (new_cost, new_effect) != (fragment.cost_text, fragment.effect_text)
                    else fragment
                )
        except SourceReferenceError as exc:
            raise ContinuousEffectError(str(exc)) from exc
        if updated is fragment:
            rewritten.append(raw)
        else:
            rewritten.append(ability_fragment_to_dict(updated) if is_mapping else updated)
    return tuple(rewritten)


def _has_query_characteristic_input(
    state: CharacteristicState, effects: Sequence[ContinuousEffect],
) -> bool:
    """Check whether the ability-layer pass could discover a quantity fragment."""
    quantity_fragments = (QueryCharacteristicModifierSpec, QueryPowerToughnessDefinitionSpec)
    if any(isinstance(fragment, quantity_fragments) for fragment in state.ability_fragments):
        return True
    for effect in effects:
        for operation in effect.operations:
            # A captured rules box can introduce a live quantity before layer six.
            if operation.op == "add_ability_fragment":
                inputs = (operation.value,)
            elif operation.op in {"copy_values", "face_down", "set_captured_text_box"}:
                inputs = operation.value.get("ability_fragments", ())
            else:
                continue
            if any(isinstance(ability_fragment_from_dict(value), quantity_fragments) for value in inputs):
                return True
    return False


def _quantity_source_operations(effects):
    """CR 604.3a. Retain ordinary modifiers but exclude granted definitions.

    Keep copy, face and ability loss operations in the normal evaluation.
    In particular a later grant cannot restore an identical lost definition.
    This projection never changes the actual layer-six ability list.
    """
    from dataclasses import replace

    for effect in effects:
        if effect.layer > Layer.ABILITY:
            continue
        operations = tuple(
            op for op in effect.operations
            if not (op.op == "add_ability_fragment" and isinstance(
                ability_fragment_from_dict(op.value), QueryPowerToughnessDefinitionSpec
            ))
        )
        if operations:
            yield effect if operations == effect.operations else replace(effect, operations=operations)


def _intrinsic_quantity_fragments_after_abilities(state, effects, *, context):
    """Separate source ability applicability from the quantity's layer-5 reads."""
    if effects:
        through_abilities = evaluate_continuous_effects(
            copy.deepcopy(state),
            _quantity_source_operations(effects),
            context=context,
        )
        fragments = through_abilities.characteristics.get("ability_fragments", ())
    else:
        fragments = canonical_ability_fragment_dicts(state.ability_fragments)
    active = canonical_ability_fragments(fragments)
    if effects and len(active) > 1:
        return _copied_definition_order(active, effects, through_abilities.applied_effects)
    return active


def _copied_definition_order(active, effects, applied):
    """CR 707.9a, 613.4a. Copy exceptions add abilities after the donor's abilities."""
    slots = [i for i, fragment in enumerate(active)
             if isinstance(fragment, QueryPowerToughnessDefinitionSpec)]
    if len(slots) < 2:
        return active

    copies = {effect.effect_id: effect for effect in effects if effect.layer == Layer.COPY}
    for key in reversed(applied):
        if key not in copies:
            continue
        for operation in reversed(copies[key].operations):
            if operation.op != "copy_values" or "ability_fragments" not in operation.value:
                continue
            # Storage canonicalizes by descriptor bytes. The applied copy still
            # has the original order. Never restore an erased or replaced CDA.
            ordered = tuple(ability_fragment_from_dict(row) for row in operation.value["ability_fragments"]
                            if row.get("kind") == "query_power_toughness_definition")
            if canonical_ability_fragments(ordered) != tuple(active[i] for i in slots):
                return active
            result = list(active)
            # Equal timestamps are ordered by effect ID, whose suffix is the slot.
            for index, fragment in zip(sorted(slots, key=str), ordered, strict=True):
                result[index] = fragment
            return tuple(result)
    return active


def _query_characteristic_effects(
    card: CardInstance,
    state: CharacteristicState,
    effects: Sequence[ContinuousEffect],
    *,
    context: Mapping[str, Any],
    count_resolver: Callable[[CharacteristicQuantitySpec], int],
    maximum_layer: Layer | None = None,
    active_player: str | None = None,
) -> list[ContinuousEffect]:
    """Materialize typed live quantities at their CR 613 layer boundary.

    The source fragment is selected after layer-6 ability applicability. Quantity
    resolution uses the quantity's versioned layer boundary. Keyword-layer
    counts are deferred until their later modifier layer and cannot recurse
    through an earlier view of that modifier.
    """

    if card.zone == "battlefield" and card.phased_out:
        return []
    if not _has_query_characteristic_input(state, effects):
        return []
    fragments = _intrinsic_quantity_fragments_after_abilities(state,effects,context=context)
    materialized: list[ContinuousEffect] = []
    for index, fragment in enumerate(fragments):
        if isinstance(fragment, QueryPowerToughnessDefinitionSpec):
            if (fragment.quantity.scope is CharacteristicQuantityScope.OPPONENT_CHOSEN_COLOR_PERMANENTS
                    and maximum_layer is not None and maximum_layer < Layer.POWER_TOUGHNESS):
                continue
            count = count_resolver(fragment.quantity)
            if type(count) is not int or (count < 0 and fragment.quantity.scope not in DEFINING_LIFE_SCOPES):
                raise ContinuousEffectError(
                    "A characteristic definition requires a permitted integer quantity"
                )
            operations = tuple(
                ContinuousOperation(operation, count + adjustment)
                for enabled, operation, adjustment in (
                    (fragment.define_power, "set_power", fragment.power_adjustment),
                    (fragment.define_toughness, "set_toughness", fragment.toughness_adjustment),
                )
                if enabled
            )
            materialized.append(
                ContinuousEffect(
                    effect_id=(
                        f"{card.object_id}:query-characteristic-definition:{index}"
                    ),
                    source_id=card.object_id,
                    layer=Layer.POWER_TOUGHNESS,
                    sublayer="7a",
                    timestamp=card.zone_timestamp,
                    operations=operations,
                    characteristic_defining=True,
                    duration=ContinuousEffectDuration.ZONE_OBJECT,
                )
            )
            continue
        if (
            not isinstance(fragment, QueryCharacteristicModifierSpec)
            or card.zone != "battlefield"
        ):
            continue
        if maximum_layer is not None and maximum_layer < Layer.POWER_TOUGHNESS and (
            fragment.controller_turn_only or fragment.quantity.schema_version == 6
            or fragment.quantity.scope is CharacteristicQuantityScope.ATTACKING_DEFENDER_ZONE
        ):
            continue
        if fragment.controller_turn_only and card.controller != active_player:
            continue
        count = count_resolver(fragment.quantity)
        if type(count) is not int or count < 0:
            raise ContinuousEffectError(
                "Characteristic quantity resolvers must return a nonnegative integer"
            )
        if count < fragment.minimum_count:
            continue
        multiplier = (
            count
            if fragment.calculation
            is PowerToughnessCalculation.PER_MATCHING_OBJECT
            else 1
        )
        if not multiplier:
            continue
        prefix = f"{card.object_id}:query-characteristic:{index}"
        if fragment.add_abilities:
            materialized.append(
                ContinuousEffect(
                    effect_id=f"{prefix}:abilities",
                    source_id=card.object_id,
                    layer=Layer.ABILITY,
                    sublayer="6",
                    timestamp=card.zone_timestamp,
                    operations=tuple(
                        ContinuousOperation("add_ability", ability)
                        for ability in fragment.add_abilities
                    ),
                    duration=ContinuousEffectDuration.ZONE_OBJECT,
                )
            )
        if fragment.power or fragment.toughness:
            materialized.append(
                ContinuousEffect(
                    effect_id=f"{prefix}:power-toughness",
                    source_id=card.object_id,
                    layer=Layer.POWER_TOUGHNESS,
                    sublayer="7c",
                    timestamp=card.zone_timestamp,
                    operations=(
                        ContinuousOperation(
                            "modify_power_toughness",
                            [
                                fragment.power * multiplier,
                                fragment.toughness * multiplier,
                            ],
                        ),
                    ),
                    duration=ContinuousEffectDuration.ZONE_OBJECT,
                )
            )
    return materialized


def _ordered_words(
    values_to_order: Sequence[str], preferred: Sequence[str]
) -> list[str]:
    by_lower = {
        str(value).casefold(): str(value).title()
        for value in values_to_order
    }
    preferred_lower = {value.casefold() for value in preferred}
    return [
        value for value in preferred if value.casefold() in by_lower
    ] + [
        by_lower[key]
        for key in sorted(by_lower)
        if key not in preferred_lower
    ]


def _render_keywords(result, abilities):
    # Capture multiplicity after ability loss/copy/grants, before display
    # deduplication. Never retain an earlier incarnation's absorb values.
    from .damage_prevention_scope import AbsorbLimit

    amounts = AbsorbLimit.instances({"keywords": abilities})
    if amounts:
        result["absorb_instances"] = list(amounts)
    else:
        result.pop("absorb_instances", None)
    result["keywords"] = unique_preserving_order(abilities)


def _render_characteristics(
    card: CardInstance,
    result: dict[str, Any],
    values: Mapping[str, Any],
    *,
    render_type_line: bool,
) -> dict[str, Any]:
    colors = set(values["colors"])
    _render_keywords(result, values["abilities"])
    if values.get("additional_rules_names"):
        result["additional_rules_names"] = list(values["additional_rules_names"])
    else:
        result.pop("additional_rules_names", None)
    result.update(
        {
            "name": values["name"],
            "mana_cost": values["mana_cost"],
            "mana_value": values["mana_value"],
            "oracle_text": values["text"],
            "executable_oracle_text": values["executable_text"],
            "colors": [
                color for color in "WUBRGC" if color in colors
            ],
            "ability_fragments": canonical_ability_fragment_dicts(values["ability_fragments"]),
            # The layer evaluator supplies a fresh, already validated snapshot.
            "activated_abilities": values["activated_abilities"],
        }
    )
    for field in ("power", "toughness", "loyalty", "defense"):
        if values[field] is not None:
            result[field] = str(values[field])
    if values.get('prohibited_keywords'):
        result['prohibited_keywords'] = list(values['prohibited_keywords'])
    else:
        result.pop('prohibited_keywords', None)
    if render_type_line:
        result["type_line"] = render_layered_type_line(values)
    return result


def _normalized_unlayered_characteristics(result, *, _retain_activated_models=False):
    """Normalize an isolated base snapshot when no layer evaluation is needed."""
    result["executable_oracle_text"] = str(
        result.get("executable_oracle_text",result.get("oracle_text") or "") or ""
    )
    _render_keywords(result, _layer_keywords(result))
    result["ability_fragments"] = canonical_ability_fragment_dicts(result.get("ability_fragments", ()))
    raw = result.get("activated_abilities", ())
    if not (_retain_activated_models and compiled_activation_models(raw) is not None):
        result["activated_abilities"] = snapshot_activation_models(
            _activation_models(raw), retain=_retain_activated_models,
        )
    return result


_STOCK_UNLAYERED_NORMALIZERS = tuple(
    (method, method.__code__) for method in (
        _normalized_unlayered_characteristics, unique_preserving_order,
        canonical_ability_fragments, canonical_ability_fragment_dicts,
    )
)


def _card_characteristic_query_context(card, *, enchanted=False, equipped=False, modified=False, ignore_face_down=False):
    return {
        "object_id": card.object_id,
        "logical_object_id": card.logical_object_id,
        "ref": card.ref,
        "owner": card.owner,
        "controller": card.controller,
        "zone": card.zone,
        "token": card.is_token,
        "commander": card.is_commander,
        "tapped": card.tapped,
        "face_down": card.face_down and not ignore_face_down,
        "phased_out": card.phased_out,
        "known_to_actor": True,
        "counters": card.counters,
        "attacking": card.attacking is not None,
        "blocking": card.blocking is not None,
        "enchanted": enchanted,
        "equipped": equipped,
        "modified": modified,
        "monstrous": card.monstrous_value is not None,
    }


def battlefield_type_dependency_view(
    card, base, *, runtime_effects=(), ignore_face_down=False, linked_exile_resolver=None,
    text_subject_reader=None, oracle_name_index=None,
    dependency_order_version=CONTINUOUS_DEPENDENCY_ORDER_VERSION,
):
    """Prepare the real pre-type state and per-object operations without mutating the game."""
    overrides, added_types, added_subtypes = _annotation_terms(card)
    state = _base_characteristic_state(card, base, resolve_undefined_stats=False)
    fragments = _definition_fragments(base, overrides)
    object_effects = _object_continuous_effects(
        card, overrides, added_types, added_subtypes,
        has_all_creature_types_definition=defines_all_creature_types(fragments),
        has_all_nonbasic_land_types_definition=any(
            isinstance(fragment, AllNonbasicLandTypesDefinitionSpec) for fragment in fragments
        ),
        has_colorless_definition=False, has_all_colors_definition=False,
        fixed_creature_subtypes=_fixed_creature_subtypes(fragments), ignore_face_down=ignore_face_down,
    )
    effects = (*object_effects, *runtime_effects)
    context = _card_characteristic_query_context(card, ignore_face_down=ignore_face_down)
    context[CONTINUOUS_DEPENDENCY_ORDER_FIELD] = dependency_order_version
    if linked_exile_resolver is not None:
        context["linked_exile_characteristics"] = linked_exile_resolver
    if oracle_name_index is not None:
        context["oracle_name_index"] = oracle_name_index
    if text_subject_reader is not None:
        from .characteristic_evaluation_host import text_definition_effects

        context["text_subject_reader"] = text_subject_reader
        effects = text_definition_effects(
            card, state, effects, context, ignore_face_down=ignore_face_down,
        )
    evaluate_continuous_effects(state, (effect for effect in effects if effect.layer < Layer.TYPE),
                                context=context)
    return state, context, tuple(effect for effect in effects if effect.layer is Layer.TYPE)



_NONBATTLEFIELD_GAME_ZONES = ("command", "exile", "graveyard", "hand", "library", "stack")


def _off_battlefield_creature_layers(
    spec: OffBattlefieldSelfCreatureSpec, source: ContinuousObjectIdentity, *, timestamp: int, occurrence: int,
) -> tuple[ContinuousEffect, ContinuousEffect]:
    from .continuous_effect_model import ContinuousEffectOrigin, ContinuousEffectRelation
    from .object_predicate import ObjectQuerySpec

    effects = []
    for layer, sublayer, operations in (
        (
            Layer.TYPE,
            "4",
            (
                ContinuousOperation("add_types", ("Creature",), field="card_types"),
                ContinuousOperation("add_types", (spec.subtype.title(),), field="subtypes"),
            ),
        ),
        (
            Layer.POWER_TOUGHNESS,
            "7b",
            (ContinuousOperation("set_power_toughness", (spec.power, spec.toughness)),),
        ),
    ):
        effects.append(ContinuousEffect(
            effect_id=f"{source.object_id}:off-battlefield-creature:{occurrence}:{sublayer}",
            source_id=source.object_id,
            layer=layer,
            sublayer=sublayer,
            timestamp=timestamp,
            operations=operations,
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
            applies=ObjectQuerySpec(zones=_NONBATTLEFIELD_GAME_ZONES),
            relation=ContinuousEffectRelation.SOURCE_OBJECT,
            related_object=source,
        ))
    return effects[0], effects[1]


def off_battlefield_self_creature_effects(
    card: CardInstance, fragments: Sequence[Any], *, ignore_face_down: bool = False,
) -> tuple[ContinuousEffect, ...]:
    if card.zone == "battlefield" or (card.face_down and not ignore_face_down):
        return ()
    return _off_battlefield_self_creature_effects(
        card, canonical_ability_fragments(fragments), ignore_face_down=ignore_face_down,
    )


def _off_battlefield_self_creature_effects(card, fragments, *, ignore_face_down):
    if card.zone == "battlefield" or (card.face_down and not ignore_face_down):
        return ()
    specs = tuple(fragment for fragment in fragments if isinstance(fragment, OffBattlefieldSelfCreatureSpec))
    if not specs:
        return ()
    source = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    return tuple(effect for index, spec in enumerate(specs)
                 for effect in _off_battlefield_creature_layers(
                     spec, source, timestamp=card.zone_timestamp, occurrence=index,
                 ))


def _render_layered_evaluation(card, result, evaluated, effects, *, include_base_power):
    values = evaluated.characteristics
    applied = set(evaluated.applied_effects)
    render_type_line = any(
        effect.effect_id in applied
        and (
            effect.layer is Layer.TYPE
            or any(
                operation.op == "face_down"
                or (operation.op == "replace_text" and
                    set(values["subtypes"]) != type_parts(str(result.get("type_line") or ""))[1])
                or (operation.op == "transfer_text" and operation.value["mode"] == "full_text")
                or (
                    operation.op == "copy_values"
                    and bool(
                        {"supertypes", "card_types", "subtypes"}.intersection(
                            operation.value
                        )
                    )
                )
                for operation in effect.operations
            )
        )
        for effect in effects
    )
    characteristics = _render_characteristics(
        card,
        result,
        values,
        render_type_line=render_type_line,
    )
    # A blank transferred box must not fall back to printed trigger programs.
    # This flag is an evaluated fact only, never part of the copiable values.
    if any(effect.layer is Layer.TEXT and effect.effect_id in applied
           and any(op.op == "set_captured_text_box" for op in effect.operations)
           for effect in effects):
        characteristics["has_captured_text_box"] = True
    if f"{card.object_id}:types" in applied:
        from .bestow import is_bestowed_aura

        if is_bestowed_aura(card):
            characteristics["oracle_text"] = "Enchant creature\n" + characteristics["oracle_text"]
    from .evoke import is_granted_evoked_annotation

    is_saga = "saga" in values["subtypes"]
    granted_evoke = is_granted_evoked_annotation(card.annotations.get("evoked"))
    if (is_saga or granted_evoke) and any(
        effect.effect_id in applied
        and any(
            operation.op == "remove_all_abilities" or (is_saga and operation.op == "set_basic_land_types")
            for operation in effect.operations
        )
        for effect in effects
    ):
        from .ability_fragment_primitives import INTRINSIC_ABILITIES_REMOVED

        characteristics[INTRINSIC_ABILITIES_REMOVED] = True
    from .object_query import SwitchedStats

    # The host caches ordinary mappings, so preserve parity across copies.
    if isinstance(values, SwitchedStats):
        characteristics["_pt_switched"] = True
    else:
        characteristics.pop("_pt_switched", None)
    if include_base_power:
        characteristics["base_power"] = evaluated.base_power
        characteristics["base_toughness"] = evaluated.base_toughness
    return characteristics


def evaluate_card_characteristics(
    card: CardInstance,
    base: Mapping[str, Any],
    *,
    runtime_effects: Sequence[ContinuousEffect] = (),
    ignore_face_down: bool = False,
    query_count_resolver: Callable[
        [CharacteristicQuantitySpec], int
    ]
    | None = None,
    maximum_layer: Layer | None = None,
    include_base_power: bool = False,
    _defer_live_stats: bool = False,
    text_subject_reader=None,
    oracle_name_index=None,
    enchanted: bool = False,
    equipped: bool = False,
    modified: bool = False,
    active_player: str | None = None,
    type_order=None,
    linked_exile_resolver=None,
    dependency_order_version: int | None = CONTINUOUS_DEPENDENCY_ORDER_VERSION,
    temporary_pt: dict[str, int | None] | None = None,
    display_effects: list[ContinuousEffect] | None = None,
    _retain_unlayered_library: bool = False,
    _retain_activated_models: bool = False,
) -> dict[str, Any] | DetachedLibraryEvaluation:
    """Evaluate one object's declarative CR 613 characteristic state.

    The owner is independent of CommanderEngine so authoritative rules and
    permission-aware projections can render the same committed result. Legacy
    annotation-backed records remain readable while new resolution effects use
    the immutable continuous-effect journal.
    """

    # A physical card outside the game has no live battlefield effects.
    # Do not silently project a stale in-game snapshot as its printed face.
    if (card.zone in {"outside_game", "outside"} and card.object_kind == "card"
            and (runtime_effects or card.permanent_composition is not None
                 or card.annotations.get("granted_ability_fragments")
                 or card.temporary_keywords or card.phased_out)):
        raise ValueError("Outside-game card carries live effect state")

    # CR 315.5b. Build a fresh wire shape so optional display and compiler
    # metadata cannot carry printed information across this boundary.
    if (card.face_down and not ignore_face_down
            and "conspiracy" in type_parts(str(base.get("type_line") or ""))[0]):
        hidden = dict(name="", mana_cost="", mana_value=0, type_line="", oracle_text="",
                      executable_oracle_text="", colors=[], keywords=[], ability_fragments=[],
                      activated_abilities=[], power=None, toughness=None, loyalty=None, defense=None)
        if include_base_power:
            hidden.update(base_power=None, base_toughness=None)
        return hidden

    owned = None
    if (_retain_unlayered_library and type(base) is dict and not runtime_effects
            and all(current is stock and current.__code__ is code for current, (stock, code) in zip(
                (_normalized_unlayered_characteristics, unique_preserving_order,
                 canonical_ability_fragments, canonical_ability_fragment_dicts), _STOCK_UNLAYERED_NORMALIZERS,
            ))
            and card.zone == "library" and type(card.annotations) is dict and not card.annotations
            and type(base.get("ability_fragments")) in (list, tuple) and not base["ability_fragments"]
            and type(base.get("activated_abilities")) in (list, tuple) and not base["activated_abilities"]):
        owned = copy_detached_library_base(base, _copy_root_read)
    result = owned if owned is not None else copy_characteristic_base(base, _copy_root_read, dict)
    overrides, added_types, added_subtypes = _annotation_terms(card)
    fragments = _definition_fragments(result, overrides)
    has_colorless_definition = any(isinstance(fragment, ColorlessCharacteristicDefinitionSpec) for fragment in fragments)
    has_all_colors_definition = _has_all_colors_definition(fragments)
    has_all_land_types = any(isinstance(fragment, AllNonbasicLandTypesDefinitionSpec) for fragment in fragments)
    fixed_creature_subtypes = _fixed_creature_subtypes(fragments)
    has_all_creature_types_definition = defines_all_creature_types(fragments)
    source_zone_effects = ()
    if maximum_layer is None or maximum_layer >= Layer.TYPE:
        source_zone_effects = _off_battlefield_self_creature_effects(card, fragments, ignore_face_down=ignore_face_down)
    from .rules.name_stickers import PLACEMENTS, characteristic_effects

    layered = bool(
        overrides
        or card.annotations.get(PLACEMENTS)
        or card.permanent_composition is not None
        or added_types
        or added_subtypes
        or card.temporary_keywords
        or keyword_counter_abilities(card.counters)
        or card.annotations.get("granted_ability_fragments")
        or card.annotations.get("bestowed")
        # With no world resolver (e.g. outside the game), parse the printed
        # star as zero while preserving offsets. A supplied resolver still
        # must return a validated integer at the 7a boundary.
        or any(isinstance(fragment, QueryPowerToughnessDefinitionSpec) for fragment in fragments)
        or has_colorless_definition
        or has_all_colors_definition
        or has_all_creature_types_definition
        or fixed_creature_subtypes
        or has_all_land_types
        or (
            card.face_down
            and not ignore_face_down
            and card.annotations.get(MORPH_FACE_DOWN_ANNOTATION) is not None
        )
        or runtime_effects
        or source_zone_effects
        or query_count_resolver is not None
    )
    if not layered:
        if include_base_power:
            result["base_power"] = _numeric(result.get("power"))
            result["base_toughness"] = _numeric(result.get("toughness"))
        if _retain_activated_models:
            result = _normalized_unlayered_characteristics(result, _retain_activated_models=True)
        else:
            result = _normalized_unlayered_characteristics(result)
        if maximum_layer is None and not _defer_live_stats:
            from .rules.cross_zone_characteristics import project_live_stats

            project_live_stats(card.zone, result)
        if owned is not None and card.zone == "library" and not card.annotations:
            return DetachedLibraryEvaluation(result)
        return result

    state = _base_characteristic_state(card,result,resolve_undefined_stats=(
        maximum_layer is None or maximum_layer>=Layer.POWER_TOUGHNESS))
    effects = _object_continuous_effects(
        card,
        overrides,
        added_types,
        added_subtypes,
        has_all_creature_types_definition=(
            has_all_creature_types_definition
        ),
        has_colorless_definition=has_colorless_definition,
        has_all_colors_definition=has_all_colors_definition,
        has_all_nonbasic_land_types_definition=has_all_land_types,
        fixed_creature_subtypes=fixed_creature_subtypes,
        ignore_face_down=ignore_face_down,
    )
    if card.annotations.get(PLACEMENTS) and (maximum_layer is None or maximum_layer >= Layer.TEXT):
        effects.extend(characteristic_effects(card))
    effects.extend((*source_zone_effects, *runtime_effects))
    context = _card_characteristic_query_context(
        card, enchanted=enchanted, equipped=equipped, modified=modified, ignore_face_down=ignore_face_down,
    )
    context[CONTINUOUS_DEPENDENCY_ORDER_FIELD] = dependency_order_version
    if linked_exile_resolver is not None:
        context["linked_exile_characteristics"] = linked_exile_resolver
    if text_subject_reader is not None:
        context["text_subject_reader"] = text_subject_reader
    if oracle_name_index is not None:
        context["oracle_name_index"] = oracle_name_index
    if type_order is not None:
        context["type_order"] = type_order
    if text_subject_reader is not None and (maximum_layer is None or maximum_layer >= Layer.TYPE):
        from .characteristic_evaluation_host import text_definition_effects

        effects = list(text_definition_effects(
            card, state, effects, context, ignore_face_down=ignore_face_down,
        ))
    if query_count_resolver is not None and (
        maximum_layer is None or maximum_layer >= Layer.ABILITY
    ):
        effects.extend(
            _query_characteristic_effects(
                card,
                state,
                effects,
                context=context,
                count_resolver=query_count_resolver,
                maximum_layer=maximum_layer,
                active_player=active_player,
            )
        )
    if maximum_layer is not None:
        effects = [
            effect for effect in effects if effect.layer <= maximum_layer
        ]
    evaluated = evaluate_continuous_effects(
        state,
        effects,
        context=context,
        track_temporary_pt=temporary_pt is not None,
        _retain_activated_models=_retain_activated_models,
    )
    # Layer three replaces the printed pair even if the donor lacks it.
    # A rules-box exchange preserves both the pair and the indicator.
    if any(effect.effect_id in evaluated.applied_effects and any(
        op.op == "transfer_text" and op.value["mode"] == "full_text"
        for op in effect.operations
    ) for effect in effects if effect.layer is Layer.TEXT):
        result = dict(result)
        result["color_indicator"] = list(state.color_indicator)
        for key in ("power", "toughness"):
            if evaluated.characteristics[key] is None:
                result.pop(key, None)
    if temporary_pt is not None and evaluated.temporary_pt is not None:
        temporary_pt.update(zip(("p", "q"), evaluated.temporary_pt))
    if display_effects is not None:
        by_id = {effect.effect_id: effect for effect in effects
                 if effect.layer in {Layer.COPY, Layer.TEXT, Layer.ABILITY, Layer.POWER_TOUGHNESS}}
        display_effects.extend(by_id[key] for key in evaluated.applied_effects if key in by_id)
    rendered = _render_layered_evaluation(card, result, evaluated, effects, include_base_power=include_base_power)
    if maximum_layer is None:
        # Layer one supplies the printed pair, including copied faces. A
        # later stat setter cannot confer printed values on an artifact.
        if card.zone != "battlefield" and (rendered.get("power") is not None
                                           or rendered.get("toughness") is not None):
            seed = evaluated.characteristics["copiable_values"] or base
            if (any(seed.get(field) is None for field in ("power", "toughness"))
                    and "creature" not in type_parts(str(rendered.get("type_line") or ""))[0]):
                rendered.update(power=None, toughness=None)
        if not _defer_live_stats:
            from .rules.cross_zone_characteristics import project_live_stats

            has_pt_definition = any(
                effect.characteristic_defining and effect.layer is Layer.POWER_TOUGHNESS
                and effect.effect_id in evaluated.applied_effects
                for effect in effects
            )
            if not has_pt_definition:
                project_live_stats(card.zone, rendered)
    return rendered


def _coerce_type_line(value: Any) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else ""


def _extract_type_line(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, Mapping):
        return _coerce_type_line(value.get("type_line"))
    return _coerce_type_line(getattr(value, "type_line", None))


def _resolve_card_db(host: Any) -> Any:
    for attr in ("card_db", "db"):
        db = getattr(host, attr, None)
        if db is not None:
            return db
    for container_attr in ("engine", "state", "host"):
        container = getattr(host, container_attr, None)
        if container is None:
            continue
        for attr in ("card_db", "db"):
            db = getattr(container, attr, None)
            if db is not None:
                return db
    return None


def printed_type_line(card_db: Any, card: Any) -> str:
    """Return the printed/oracle type line for ``card`` without continuous layers.

    Tokens never resolve unrelated ``card_db`` records by name collision. Only
    ``KeyError`` (explicit missing-record lookup miss) is treated as absent.
    """
    if card is None:
        return ""
    for attr in ("card_record", "record", "printing"):
        if tl := _extract_type_line(getattr(card, attr, None)):
            return tl
    if card_db is None or getattr(card, "is_token", False):
        return ""
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id:
        for method_name in ("by_oracle_id", "lookup_by_oracle_id", "get"):
            lookup = getattr(card_db, method_name, None)
            if callable(lookup):
                try:
                    rec = lookup(str(oracle_id))
                except KeyError:
                    rec = None
                if rec is not None:
                    return _extract_type_line(rec)
    name = getattr(card, "printed_name", None)
    if name:
        lookup = getattr(card_db, "lookup", None)
        if callable(lookup):
            try:
                rec = lookup(str(name))
            except KeyError:
                rec = None
            if tl := _extract_type_line(rec):
                return tl
    return ""


def effective_type_line(host: Any, card: Any) -> str:
    """Return the effective CR 613 type line for ``card``, respecting copy overlays.

    Unexpected errors from ``host._effective_card_data`` or ``card_db`` lookups
    propagate instead of silently falling back to stale printed data. Face-down
    objects never fall back to front-face ``card_db`` records.
    """
    if card is None:
        return ""
    face_down = bool(getattr(card, "face_down", False))
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            if tl := _extract_type_line(data):
                return tl
            if face_down and "type_line" in data:
                return ""
    if isinstance(chars := getattr(card, "characteristics", None), Mapping):
        if tl := _extract_type_line(chars):
            return tl
    if isinstance(ann := getattr(card, "annotations", None), Mapping):
        for subkey in ("copy_overrides", "copy_overlay", "copied_characteristics"):
            sub = ann.get(subkey)
            if isinstance(sub, Mapping) and (tl := _extract_type_line(sub)):
                return tl
        for key in ("effective_type_line", "type_line"):
            if tl := _coerce_type_line(ann.get(key)):
                return tl
    if tl := _coerce_type_line(getattr(card, "type_line", None)):
        return tl
    if face_down:
        return ""
    card_record_fn = getattr(host, "card_record", None)
    if callable(card_record_fn):
        if tl := _extract_type_line(card_record_fn(card)):
            return tl
    return printed_type_line(_resolve_card_db(host), card)


def card_type_parts(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    """Return casefolded ``(types, subtypes, supertypes)`` for ``card``."""
    eff_fn = getattr(host, "_effective_card_data", None)
    if callable(eff_fn):
        try:
            eff = eff_fn(card)
            if isinstance(eff, Mapping):
                raw_tl = str(eff.get("type_line") or "")
                types, subtypes, supertypes = type_parts(raw_tl)
                t_set = {str(t).casefold() for t in types if t}
                s_set = {str(s).casefold() for s in subtypes if s}
                sup_set = {str(p).casefold() for p in supertypes if p}
                if eff.get("types"):
                    t_set |= {str(t).casefold() for t in eff["types"] if t}
                if eff.get("subtypes"):
                    s_set |= {str(s).casefold() for s in eff["subtypes"] if s}
                if eff.get("supertypes"):
                    sup_set |= {str(p).casefold() for p in eff["supertypes"] if p}
                if t_set or s_set:
                    return t_set, s_set, sup_set
        except Exception:
            pass

    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        t_set = {str(t).casefold() for t in (chars.get("types") or ()) if t}
        s_set = {str(s).casefold() for s in (chars.get("subtypes") or ()) if s}
        sup_set = {str(p).casefold() for p in (chars.get("supertypes") or ()) if p}
        tl = str(chars.get("type_line") or "")
        if tl:
            types, subtypes, supertypes = type_parts(tl)
            t_set |= {str(t).casefold() for t in types if t}
            s_set |= {str(s).casefold() for s in subtypes if s}
            sup_set |= {str(p).casefold() for p in supertypes if p}
        if t_set or s_set:
            return t_set, s_set, sup_set

    card_db = getattr(host, "card_db", None)
    if card_db is not None and not getattr(card, "is_token", False):
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name and hasattr(card_db, "lookup"):
            try:
                rec = card_db.lookup(str(name))
                if rec is not None:
                    tl = str(getattr(rec, "type_line", "") or "")
                    if tl:
                        types, subtypes, supertypes = type_parts(tl)
                        return (
                            {str(t).casefold() for t in types if t},
                            {str(s).casefold() for s in subtypes if s},
                            {str(p).casefold() for p in supertypes if p},
                        )
            except Exception:
                pass
    return set(), set(), set()


def shared_is_historic_type_line(
    type_line: str | None,
    *,
    type_parts_fn: Callable[[str], Any] | None = None,
    casefold: bool = True,
    require_strip: bool = False,
) -> bool:
    """Return True iff ``type_line`` is historic (CR 700.6: artifact, legendary, or Saga)."""
    if require_strip:
        if not isinstance(type_line, str) or not type_line.strip():
            return False
    elif not type_line:
        return False
    if type_parts_fn is None:
        type_parts_fn = type_parts
    card_types, subtypes, supertypes = type_parts_fn(str(type_line))
    if casefold:
        return (
            "artifact" in {v.casefold() for v in card_types}
            or "legendary" in {v.casefold() for v in supertypes}
            or "saga" in {v.casefold() for v in subtypes}
        )
    return "artifact" in card_types or "legendary" in supertypes or "saga" in subtypes
