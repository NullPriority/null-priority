from __future__ import annotations

import copy
import re
from typing import Any, Mapping

from ..continuous_effects import ContinuousOperation, Layer
from ..continuous_effect_state import (
    ContinuousEffectStateError,
    ResolutionContinuousComponent,
    resolution_effect_source,
)
from ..creature_subtypes import canonical_creature_subtype
from ..errors import GameRuleError
from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORDS
from ..util import unique_preserving_order
from .temporary_target_interactions import (
    temporary_keyword_operations,
    temporary_target_condition_matches,
)

_REASON_FIELD = "reason"
_SOURCE_CHARACTERISTIC_ALLOWED_FIELDS = frozenset({
    "op",
    "card",
    "set_card_types",
    "set_subtypes",
    "set_colors",
    "base_power",
    "base_toughness",
    "power",
    "toughness",
    "keywords",
    "_runtime_source",
})
_SOURCE_CHARACTERISTIC_OPTIONAL_FIELDS = (
    _SOURCE_CHARACTERISTIC_ALLOWED_FIELDS - {"_runtime_source"}
)


def _owner_module() -> Any:
    """Resolve objects_stack_and_tokens dynamically to preserve patch seams."""
    from . import objects_stack_and_tokens

    return objects_stack_and_tokens


def _commit_temporary_characteristic_effect(
    host: Any,
    effect: Mapping[str, Any],
    card: Any,
    *,
    layer: Layer,
    sublayer: str,
    operations: tuple[ContinuousOperation, ...],
) -> bool:
    """Return false only for historical annotation-backed checkpoints."""

    if host.state.continuous_effects is None:
        return False
    if not operations:
        return True
    try:
        created = _owner_module().create_resolution_continuous_effect(
            host,
            source=resolution_effect_source(
                host, effect, fallback_card=card
            ),
            targets=(card,),
            layer=layer,
            sublayer=sublayer,
            operations=operations,
        )
        if created is None:
            raise ContinuousEffectStateError(
                "Resolution continuous-effect commit returned no effect"
            )
    except ContinuousEffectStateError as exc:
        raise GameRuleError(str(exc)) from exc
    return True


def _validate_source_characteristic_fields(
    host: Any,
    effect: Mapping[str, Any],
) -> tuple[Any, Any, Any, Any, Any, int, int, list[str]]:
    set_card_types = effect["set_card_types"]
    set_subtypes = effect["set_subtypes"]
    set_colors = effect["set_colors"]
    base_power = effect["base_power"]
    base_toughness = effect["base_toughness"]
    power = effect["power"]
    toughness = effect["toughness"]
    raw_keywords = effect["keywords"]
    if set_card_types is not None and (
        not isinstance(set_card_types, list)
        or set_card_types != ["Artifact", "Creature"]
    ):
        raise GameRuleError("Source characteristic card types are malformed")
    if set_card_types is not None and host._type_parts(
        " ".join(set_card_types)
    )[0] != {value.casefold() for value in set_card_types}:
        raise GameRuleError(
            "Source characteristic card types are not canonical"
        )
    if set_subtypes is not None and (
        not isinstance(set_subtypes, list)
        or any(
            type(subtype) is not str or not subtype
            or canonical_creature_subtype(subtype) is None
            for subtype in set_subtypes
        )
        or len(set(set_subtypes)) != len(set_subtypes)
        or set_card_types is None
    ):
        raise GameRuleError("Source characteristic subtypes are malformed")
    if set_colors is not None and (
        not isinstance(set_colors, list)
        or any(
            type(color) is not str or color not in "WUBRG"
            for color in set_colors
        )
        or len(set(set_colors)) != len(set_colors)
        or set_colors != [color for color in "WUBRG" if color in set_colors]
        or len(set_colors) not in {0, 1, 2, 5}
    ):
        raise GameRuleError("Source characteristic colors are malformed")
    if (base_power is None) is not (base_toughness is None) or any(
        value is not None and type(value) is not int
        for value in (base_power, base_toughness)
    ) or any(
        value is not None and value < 0
        for value in (base_power, base_toughness)
    ):
        raise GameRuleError("Source characteristic base stats are malformed")
    if type(power) is not int or type(toughness) is not int:
        raise GameRuleError("Source characteristic stat changes are malformed")
    if (
        not isinstance(raw_keywords, list)
        or any(
            type(keyword) is not str
            or keyword not in FIXED_CHARACTERISTIC_KEYWORDS
            for keyword in raw_keywords
        )
        or len(set(raw_keywords)) != len(raw_keywords)
        or len(raw_keywords) > 2
    ):
        raise GameRuleError("Source characteristic keywords are malformed")
    if (
        (set_card_types is None) is not (set_subtypes is None)
        or (set_card_types is None) is not (base_power is None)
        or (base_power is not None and (power or toughness))
    ):
        raise GameRuleError(
            "Source animation and modifier fields cannot be mixed"
        )
    return (
        set_card_types,
        set_subtypes,
        set_colors,
        base_power,
        base_toughness,
        power,
        toughness,
        raw_keywords,
    )


def _build_source_characteristic_components(
    *,
    set_card_types: Any,
    set_subtypes: Any,
    set_colors: Any,
    base_power: Any,
    base_toughness: Any,
    power: int,
    toughness: int,
    raw_keywords: list[str],
) -> tuple[ResolutionContinuousComponent, ...]:
    components: list[ResolutionContinuousComponent] = []
    type_operations: list[ContinuousOperation] = []
    if set_card_types is not None:
        type_operations.append(
            ContinuousOperation(
                "set_types",
                set_card_types,
                field="card_types",
            )
        )
    if set_subtypes is not None:
        type_operations.append(
            ContinuousOperation(
                "set_types",
                set_subtypes,
                field="subtypes",
            )
        )
    if type_operations:
        components.append(
            ResolutionContinuousComponent(
                Layer.TYPE,
                "4",
                tuple(type_operations),
            )
        )
    if set_colors is not None:
        color_operation = (
            ContinuousOperation("set_colors", set_colors)
            if set_colors
            else ContinuousOperation("remove_all_colors")
        )
        components.append(
            ResolutionContinuousComponent(
                Layer.COLOR,
                "5",
                (color_operation,),
            )
        )
    if raw_keywords:
        components.append(
            ResolutionContinuousComponent(
                Layer.ABILITY,
                "6",
                tuple(
                    ContinuousOperation("add_ability", keyword)
                    for keyword in raw_keywords
                ),
            )
        )
    if base_power is not None:
        components.append(
            ResolutionContinuousComponent(
                Layer.POWER_TOUGHNESS,
                "7b",
                (
                    ContinuousOperation(
                        "set_power_toughness",
                        [base_power, base_toughness],
                    ),
                ),
            )
        )
    if power or toughness:
        components.append(
            ResolutionContinuousComponent(
                Layer.POWER_TOUGHNESS,
                "7c",
                (
                    ContinuousOperation(
                        "modify_power_toughness",
                        [power, toughness],
                    ),
                ),
            )
        )
    return tuple(components)


def _apply_source_characteristics_until_end_of_turn(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    del operation
    if set(effect) not in (
        _SOURCE_CHARACTERISTIC_ALLOWED_FIELDS,
        _SOURCE_CHARACTERISTIC_OPTIONAL_FIELDS,
    ):
        raise GameRuleError(
            "Source characteristic effect fields are malformed"
        )
    value = effect.get("card")
    if not value:
        return None
    try:
        card = host._resolve_object(
            actor,
            str(value),
            zones={"battlefield"},
        )
    except GameRuleError:
        return None

    (
        set_card_types,
        set_subtypes,
        set_colors,
        base_power,
        base_toughness,
        power,
        toughness,
        raw_keywords,
    ) = _validate_source_characteristic_fields(host, effect)
    components = _build_source_characteristic_components(
        set_card_types=set_card_types,
        set_subtypes=set_subtypes,
        set_colors=set_colors,
        base_power=base_power,
        base_toughness=base_toughness,
        power=power,
        toughness=toughness,
        raw_keywords=raw_keywords,
    )
    if not components:
        return card.ref
    try:
        _owner_module().create_resolution_continuous_effect_components(
            host,
            source=resolution_effect_source(
                host,
                effect,
                fallback_card=card,
            ),
            targets=(card,),
            components=components,
        )
    except ContinuousEffectStateError as exc:
        raise GameRuleError(str(exc)) from exc
    host._log(
        actor,
        "permanent.characteristics",
        f"{card.ref} changed characteristics until end of turn.",
        {
            "object": card.ref,
            "reason": reason,
        },
        importance=1,
        changed_objects=[card.object_id],
    )
    return card.ref


def _apply_add_type_until_end_of_turn(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    card = host._resolve_object(
        actor,
        str(effect["card"]),
        zones={"battlefield"},
    )
    card_type = str(effect.get("type") or "").strip().title()
    if not card_type:
        raise GameRuleError("Temporary type effect requires a type")
    if not _commit_temporary_characteristic_effect(
        host,
        effect,
        card,
        layer=Layer.TYPE,
        sublayer="4",
        operations=(
            ContinuousOperation(
                "add_types", [card_type], field="card_types"
            ),
        ),
    ):
        until_end = card.annotations.setdefault("until_end_of_turn", {})
        until_end["add_types"] = unique_preserving_order(
            [
                *list(until_end.get("add_types") or []),
                card_type,
            ]
        )
    host._log(
        actor,
        "permanent.type",
        f"{card.ref} became a {card_type} in addition to its other types until end of turn.",
        {
            "object": card.ref,
            "type": card_type,
            _REASON_FIELD: reason,
        },
        importance=1,
        changed_objects=[card.object_id],
    )
    return card.ref


def _apply_add_types_until_end_of_turn(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    """Add one closed set of card types in a single layer-4 result."""

    del operation
    card = host._resolve_object(
        actor,
        str(effect["card"]),
        zones={"battlefield"},
    )
    raw_types = effect.get("types")
    if not isinstance(raw_types, (list, tuple)) or not raw_types:
        raise GameRuleError("Temporary add-types effect requires card types")
    if any(type(value) is not str or not value.strip() for value in raw_types):
        raise GameRuleError(
            "Temporary add-types values must be nonempty strings"
        )
    card_types = tuple(value.strip().title() for value in raw_types)
    if len(card_types) != len(set(card_types)):
        raise GameRuleError("Temporary add-types values must be distinct")
    parsed_types = host._type_parts(" ".join(card_types))[0]
    if parsed_types != {value.casefold() for value in card_types}:
        raise GameRuleError(
            "Temporary add-types values must use canonical card types"
        )
    if not _commit_temporary_characteristic_effect(
        host,
        effect,
        card,
        layer=Layer.TYPE,
        sublayer="4",
        operations=(
            ContinuousOperation(
                "add_types", card_types, field="card_types"
            ),
        ),
    ):
        raise GameRuleError(
            "Temporary add-types requires the continuous-effect journal"
        )
    label = " ".join(card_types)
    host._log(
        actor,
        "permanent.types",
        (
            f"{card.ref} became an {label} in addition to its other types "
            "until end of turn."
        ),
        {
            "object": card.ref,
            "types": list(card_types),
            _REASON_FIELD: reason,
        },
        importance=1,
        changed_objects=[card.object_id],
    )
    return card.ref


def _apply_add_subtype_until_end_of_turn(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    card = host._resolve_object(
        actor,
        str(effect["card"]),
        zones={"battlefield"},
    )
    subtype = str(effect.get("subtype") or "").strip().title()
    if not subtype:
        raise GameRuleError(
            "Temporary subtype effect requires a subtype"
        )
    if not _commit_temporary_characteristic_effect(
        host,
        effect,
        card,
        layer=Layer.TYPE,
        sublayer="4",
        operations=(
            ContinuousOperation(
                "add_types", [subtype], field="subtypes"
            ),
        ),
    ):
        until_end = card.annotations.setdefault(
            "until_end_of_turn",
            {},
        )
        until_end["add_subtypes"] = unique_preserving_order(
            [
                *list(until_end.get("add_subtypes") or []),
                subtype,
            ]
        )
    host._log(
        actor,
        "permanent.subtype",
        (
            f"{card.ref} became a {subtype} in addition to "
            "its other types until end of turn."
        ),
        {
            "object": card.ref,
            "subtype": subtype,
            "reason": reason,
        },
        importance=1,
        changed_objects=[card.object_id],
    )
    return card.ref


def _apply_copy_until_end_of_turn(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..rules.temporary_copy_subject import REVEALED_TOP_COPY_COMMIT_VERSION, prepare_revealed_top_copy_commit
    from .persistent_copy import persistent_copy_effect_handler

    if REVEALED_TOP_COPY_COMMIT_VERSION in effect:
        try:
            target_ref, recipients, values = prepare_revealed_top_copy_commit(host, effect, actor)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        if not recipients:
            return []
        return _commit_temporary_creature_copies(host, actor, target_ref, recipients, values, reason)

    handler = persistent_copy_effect_handler(effect)
    if handler is not None:
        return handler(host, effect, actor=actor, reason=reason)
    op = operation
    from ..rules.temporary_self_copy import (
        apply_temporary_artifact_copy_exception, decode_temporary_creature_copy_set,
        is_temporary_creature_copy_set, is_versioned_self_copy, prepare_temporary_creature_copy_set,
        self_copy_model_zone, validate_bound_self_copy,
    )

    from ..rules.temporary_copy_subject import (
        TEMPORARY_COPY_SUBJECT_COMMIT_VERSION, prepare_temporary_copy_subject_commit,
    )

    from ..rules.temporary_occurrence_copy import (
        TEMPORARY_OCCURRENCE_COPY_COMMIT_VERSION, prepare_temporary_occurrence_copy_commit,
    )

    from ..rules.linked_entry_vehicle_copy import prepare_temporary_copy, uses_instruction

    if uses_instruction(effect):
        try:
            target_ref, recipients, values = prepare_temporary_copy(host, effect, actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
        return _commit_temporary_creature_copies(host, actor, target_ref, recipients, values, reason)
    from ..rules.linked_clue_copy import has_linked_clue_copy_version
    if has_linked_clue_copy_version(effect):
        from .linked_clue_copy import prepare_linked_clue_copy_commit

        try:
            target_ref, recipients, values = prepare_linked_clue_copy_commit(host, effect, actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
        return _commit_temporary_creature_copies(host, actor, target_ref, recipients, values, reason)
    if TEMPORARY_OCCURRENCE_COPY_COMMIT_VERSION in effect:
        try:
            target_ref, recipients, values = prepare_temporary_occurrence_copy_commit(host, effect)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
        return _commit_temporary_creature_copies(host, actor, target_ref, recipients, values, reason)
    if TEMPORARY_COPY_SUBJECT_COMMIT_VERSION in effect:
        try:
            target_ref, recipients, values = prepare_temporary_copy_subject_commit(host, effect, actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
        return _commit_temporary_creature_copies(host, actor, target_ref, recipients, values, reason)
    if is_temporary_creature_copy_set(effect):
        try:
            scope = decode_temporary_creature_copy_set(effect, resolved=True)
            recipients, values = prepare_temporary_creature_copy_set(host, effect, actor, scope)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
        return _commit_temporary_creature_copies(host, actor, effect["target"], recipients, values, reason)
    versioned = is_versioned_self_copy(effect)
    if versioned:
        try:
            validate_bound_self_copy(effect)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        if effect["source"] is None:
            return None
    source = host._resolve_object(
        actor,
        str(effect.get("source") or effect.get("card")),
        zones={"battlefield"},
    )
    target = host._resolve_object(
        actor,
        str(effect.get("target")),
        zones={self_copy_model_zone(effect)} if versioned else None,
    )
    from ..defined_token_faces import single_face_copy_values
    characteristics = single_face_copy_values(host._copyable_characteristics(target))
    if versioned:
        characteristics = apply_temporary_artifact_copy_exception(effect, characteristics)
    if effect.get("except_nonlegendary"):
        type_line = str(
            characteristics.get("type_line") or ""
        )
        characteristics["type_line"] = re.sub(
            r"\bLegendary\s+",
            "",
            type_line,
            count=1,
            flags=re.IGNORECASE,
        )
    from ..entry_results import temporary_copy_timestamp
    clock = temporary_copy_timestamp(host, (source,))
    _record_temporary_copy(source, characteristics, timestamp=clock)
    _log_temporary_copy(host, actor, source, target.ref, reason)
    return source.ref


def _commit_temporary_creature_copies(host, actor, target_ref, recipients, values, reason):
    from ..entry_results import temporary_copy_timestamp
    clock = temporary_copy_timestamp(host, recipients)
    for recipient in recipients:
        _record_temporary_copy(recipient, copy.deepcopy(values), timestamp=clock)
    for recipient in recipients:
        _log_temporary_copy(host, actor, recipient, target_ref, reason)
    return [recipient.ref for recipient in recipients]


def _record_temporary_copy(source, characteristics, *, timestamp):
    from ..entry_results import record_temporary_copy
    record_temporary_copy(source, characteristics, timestamp=timestamp)


def _log_temporary_copy(host, actor, source, target_ref, reason):
    host._log(
        actor, "permanent.copy", f"{source.ref} became a copy of {target_ref} until end of turn.",
        {"source": source.ref, "target": target_ref, "duration": "until_end_of_turn", "reason": reason},
        importance=2, changed_objects=[source.object_id],
    )


def _apply_change_control_until_end_of_turn(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    card = host._resolve_object(
        actor,
        str(effect["card"]),
        zones={"battlefield"},
    )
    new_controller = str(
        effect.get("controller") or actor
    )
    from ..control_effects import gain_control_of_refs
    from ..model import CONTROL_HISTORY_VERSION
    if host.state.control_history_version == CONTROL_HISTORY_VERSION:
        from ..continuous_effect_model import ContinuousEffectDuration
        gain_control_of_refs(
            host, actor=actor, object_refs=(card.ref,), controller=new_controller,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            source=resolution_effect_source(host, effect, fallback_card=card),
            reason=reason,
        )
        return card.ref
    until_end = card.annotations.setdefault(
        "until_end_of_turn",
        {},
    )
    restoration_controller = until_end.get("control_previous", card.controller)
    host.change_control(
        card.object_id,
        new_controller,
        reason=reason,
    )
    # Record the explicitly temporary duration after the shared control owner
    # has invalidated any earlier direct-change restoration.
    until_end["control_previous"] = restoration_controller
    return card.ref


def _apply_add_type(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    card = host._resolve_object(
        actor,
        str(effect["card"]),
        zones={"battlefield"},
    )
    card_type = str(effect.get("type") or "").strip().title()
    if not card_type:
        raise GameRuleError("Continuous type effect requires a type")
    card.annotations["continuous_add_types"] = (
        unique_preserving_order(
            [
                *list(
                    card.annotations.get(
                        "continuous_add_types", []
                    )
                ),
                card_type,
            ]
        )
    )
    host._log(
        actor,
        "permanent.type",
        (
            f"{card.ref} became a {card_type} in addition to its "
            "other types."
        ),
        {
            "object": card.ref,
            "type": card_type,
            "reason": reason,
        },
        importance=1,
        changed_objects=[card.object_id],
    )
    return card.ref


def _apply_add_subtype(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..zone_object_subtype_grants import TARGET_CREATURE_SUBTYPE_VERSION, targeted_creature_subtype_from_effect

    if effect.get("schema_version") == TARGET_CREATURE_SUBTYPE_VERSION:
        from ..semantic_runtime.context import SemanticSourceContext
        from ..semantic_runtime.intents import AddSubtypeIntent

        try:
            values = {key: value for key, value in effect.items() if key not in {"_runtime_source", "reason"}}
            subtype = targeted_creature_subtype_from_effect(values, resolved=True)
            intent = AddSubtypeIntent(
                actor=actor, object_ref=values["card"], subtype=subtype,
                source=SemanticSourceContext(**effect["_runtime_source"]), reason=reason,
            )
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        return host.add_subtype_intent(intent)
    if "schema_version" in effect:
        from ..zone_object_subtype_grants import (
            commit_controlled_creature_subtype_addition, locked_creature_subtype_from_effect,
        )

        try:
            values = {key: value for key, value in effect.items() if key not in {"_runtime_source", "reason"}}
            subtype = locked_creature_subtype_from_effect(values, actor=actor)
            refs = commit_controlled_creature_subtype_addition(
                host, controller=actor, source=resolution_effect_source(host, effect), subtype=subtype,
            )
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
        if refs:
            host._log(actor, "permanent.subtype.set", f"Creatures gained the {subtype.title()} subtype.",
                      {"objects": list(refs), "subtype": subtype})
        return refs
    op = operation
    card = host._resolve_object(
        actor,
        str(effect["card"]),
        zones={"battlefield"},
    )
    subtype = str(effect.get("subtype") or "").strip().title()
    if not subtype:
        raise GameRuleError("Continuous subtype effect requires a subtype")
    card.annotations["continuous_add_subtypes"] = (
        unique_preserving_order(
            [
                *list(
                    card.annotations.get(
                        "continuous_add_subtypes", []
                    )
                ),
                subtype,
            ]
        )
    )
    host._log(
        actor,
        "permanent.subtype",
        (
            f"{card.ref} became a {subtype} in addition to its "
            "other types."
        ),
        {
            "object": card.ref,
            "subtype": subtype,
            "reason": reason,
        },
        importance=1,
        changed_objects=[card.object_id],
    )
    return card.ref


def _apply_grant_keyword_until_end_of_turn(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..designation_prevention import SACRIFICED_COLOR_PROTECTION
    from ..rules import tyvar_elf_emblem

    if SACRIFICED_COLOR_PROTECTION in effect:
        from ..rules.floating_shield import bind_sacrificed_color_protection

        try:
            effect = bind_sacrificed_color_protection(host, effect, actor=actor)
        except (TypeError, KeyError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    if tyvar_elf_emblem.FIELD in effect:
        return tyvar_elf_emblem.apply(host, effect, actor=actor, operation=operation, reason=reason)
    from ..rules import query_temporary_keywords

    if query_temporary_keywords.QUERY_TEMP_KEYWORD_FIELD in effect:
        return query_temporary_keywords.apply_query_temporary_keyword(
            host, effect, actor=actor, operation=operation, reason=reason,
        )
    op = operation
    card = host._resolve_object(
        actor,
        str(effect["card"]),
        zones={"battlefield"},
    )
    if not temporary_target_condition_matches(host, effect, card):
        return card.ref
    keyword = str(effect["keyword"])
    if keyword.casefold() in host._effective_card_data(card).get('prohibited_keywords', ()):
        return card.ref
    if not _commit_temporary_characteristic_effect(
        host,
        effect,
        card,
        layer=Layer.ABILITY,
        sublayer="6",
        operations=temporary_keyword_operations(host, effect, keyword),
    ):
        card.temporary_keywords = unique_preserving_order(
            [*card.temporary_keywords, keyword]
        )
    host._log(
        actor,
        "permanent.keyword",
        f"{card.ref} gained {keyword} until end of turn.",
        {
            "object": card.ref,
            "keyword": keyword,
            "reason": reason,
        },
        importance=1,
        changed_objects=[card.object_id],
    )
    return card.ref


def _apply_modify_stats_until_end_of_turn(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    if "cards" in effect:
        if "card" in effect:
            raise GameRuleError("Temporary stat modification requires card or cards, not both")
        refs = effect["cards"]
        if (
            not isinstance(refs, list)
            or len(refs) > 6
            or any(type(ref) is not str or not ref for ref in refs)
            or len(set(refs)) != len(refs)
        ):
            raise GameRuleError("Temporary stat modification target group is malformed")
        return [
            _apply_modify_stats_until_end_of_turn(
                host,
                {**{k: v for k, v in effect.items() if k != "cards"}, "card": ref},
                actor=actor,
                operation=operation,
                reason=reason,
            )
            for ref in refs
        ]
    card = host._resolve_object(
        actor,
        str(effect["card"]),
        zones={"battlefield"},
    )
    if not temporary_target_condition_matches(host, effect, card):
        return card.ref
    power = int(effect.get("power", 0))
    toughness = int(effect.get("toughness", 0))
    from ..rules.current_combat_blocker_count import CURRENT_BLOCKER_COUNT_FIELD, resolve_current_blocker_bonus
    from ..rules.defending_land_power_pump import (
        FIELD as DEFENDING_LAND_PUMP_FIELD,
        resolve_defending_land_power_pump,
    )

    if CURRENT_BLOCKER_COUNT_FIELD in effect:
        try:
            power = toughness = resolve_current_blocker_bonus(host, effect, card, actor=actor)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        if not power:
            return card.ref
    if DEFENDING_LAND_PUMP_FIELD in effect:
        try:
            power = resolve_defending_land_power_pump(host, effect, card, actor=actor)
            toughness = 0
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        if not power:
            return card.ref
    if not _commit_temporary_characteristic_effect(
        host,
        effect,
        card,
        layer=Layer.POWER_TOUGHNESS,
        sublayer="7c",
        operations=(
            (
                ContinuousOperation(
                    "modify_power_toughness", [power, toughness]
                ),
            )
            if power or toughness
            else ()
        ),
    ):
        until_end = card.annotations.setdefault(
            "until_end_of_turn",
            {},
        )
        until_end["power"] = int(until_end.get("power", 0)) + power
        until_end["toughness"] = (
            int(until_end.get("toughness", 0)) + toughness
        )
    host._log(
        actor,
        "permanent.stats",
        (
            f"{card.ref} got {power:+d}/{toughness:+d} until "
            "end of turn."
        ),
        {
            "object": card.ref,
            "power": power,
            "toughness": toughness,
            "reason": reason,
        },
        importance=2,
        changed_objects=[card.object_id],
    )
    return card.ref


__all__ = [
    "_REASON_FIELD",
    "_apply_add_subtype",
    "_apply_add_subtype_until_end_of_turn",
    "_apply_add_type",
    "_apply_add_type_until_end_of_turn",
    "_apply_add_types_until_end_of_turn",
    "_apply_change_control_until_end_of_turn",
    "_apply_copy_until_end_of_turn",
    "_apply_grant_keyword_until_end_of_turn",
    "_apply_modify_stats_until_end_of_turn",
    "_apply_source_characteristics_until_end_of_turn",
    "_commit_temporary_characteristic_effect",
    "_commit_temporary_creature_copies",
    "_log_temporary_copy",
    "_record_temporary_copy",
]
