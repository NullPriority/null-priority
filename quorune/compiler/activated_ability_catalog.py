from __future__ import annotations

"""Compile complete activated-ability discovery descriptors once."""

from dataclasses import replace
from hashlib import sha256
from . import regex_working_set as re
from typing import Any, Iterable, Mapping

from ..abilities import ActivatedAbility, parse_activated_abilities
from ..activated_ability_descriptor import ABILITY_LOCAL_MANA_REDUCTION_FIELD
from ..carddb import CardRecord
from ..card_programs.admission import CARD_PROGRAM_ADMISSION_FIELD, CompleteCardProgramAdmission
from ..color_set_mana_abilities import (
    compile_color_set_activated_mana_ability,
)
from ..fixed_mana_abilities import (
    compile_fixed_activated_mana_ability,
    FixedManaMode,
    fixed_mana_modes_from_effect,
)
from ..library_search_model import CONDITIONAL_UNTAP_SEARCH_VERSION
from ..replacement.immutable import FrozenMap
from ..rules.capabilities import CapabilityRegistry
from ..semantic_runtime.activated_abilities import (
    ACTIVATED_ABILITY_CATALOG_HANDLER_ID,
    activated_ability_catalog_descriptor,
)
from ..semantic_runtime.color_set_mana_abilities import (
    color_set_mana_specs_from_descriptors,
)
from ..semantic_runtime.crew_abilities import (
    ordinary_crew_specs_from_descriptors,
)
from ..semantic_runtime.station_abilities import (
    ordinary_station_specs_from_descriptors,
)
from ..semantic_runtime.cycling_abilities import (
    cycling_specs_from_descriptors,
)
from ..semantic_runtime.unearth import ordinary_unearth_specs_from_descriptors
from ..semantic_runtime.combat_entry_activations import (
    fixed_encore_specs_from_descriptors,
    fixed_ninjutsu_specs_from_descriptors,
)
from ..semantic_runtime.self_zone_move import self_zone_move_specs_from_descriptors
from ..semantic_runtime.counter_keyword_abilities import (
    fixed_counter_keyword_specs_from_descriptors,
)
from ..semantic_runtime.class_levels import class_level_specs_from_descriptors
from ..semantic_runtime.mana_abilities import (
    fixed_mana_specs_from_descriptors,
)
from ..semantics import SemanticProgram
from ..target_controller_information import TARGET_CONTROLLER_INFORMATION_MECHANIC
from .activated_costs import parse_compiled_activated_abilities
from .activated_zone_change_costs import fixed_activated_zone_change_cost
from .activated_tap_costs import fixed_activated_tap_cost
from .activated_counter_costs import (
    fixed_selected_counter_activation, fixed_any_source_counter_activation,
    fixed_blight_activation, fixed_source_counter_placement_activation,
)
from .activation_mana_costs import fixed_complex_activation_mana_cost
from .power_up_templates import fixed_power_up_ability


def _face_material(
    record: CardRecord,
) -> tuple[tuple[str, str, str, tuple[str, ...]], ...]:
    if not record.faces:
        return (("front", record.name, record.oracle_text, record.keywords),)
    return tuple(
        (
            str(face.get("name") or "front"),
            str(face.get("name") or record.name),
            str(face.get("oracle_text") or ""),
            record.keywords,
        )
        for face in record.faces
    )


def compile_activated_ability_catalog(
    record: CardRecord,
) -> dict[str, tuple[ActivatedAbility, ...]]:
    """Return source-face keyed typed abilities for one pinned record."""

    from .station_context_nodes import station_activation_catalog_source
    station_source = station_activation_catalog_source(record)
    return {
        face_id: tuple(
            _specialize_compiled_ability(
                ability,
                source_name=face_name,
            )
            for ability in parse_compiled_activated_abilities(
                card_name=face_name,
                oracle_text=station_source if not record.faces else oracle_text,
                keywords=keywords,
            )
        )
        for face_id, face_name, oracle_text, keywords in _face_material(record)
    }


def specialize_compiled_activation_costs(abilities,*,source_name):
    """Share canonical specialization with preflight's normalized source view."""
    return tuple(_specialize_compiled_ability(ability,source_name=source_name) for ability in abilities)


def _specialize_compiled_ability(
    ability: ActivatedAbility,
    *,
    source_name: str,
) -> ActivatedAbility:
    from .activation_x_costs import announced_x_activation_cost
    from .activated_mill_costs import fixed_mill_activation_cost

    from .activated_costs import specialize_copy_price
    if (copy_price := specialize_copy_price(ability)) is not None:
        return copy_price
    from ..rules.paid_x_combination_mana import specialize as specialize_paid_x_mana
    if (paid_x_mana := specialize_paid_x_mana(ability)) is not None:
        return paid_x_mana
    ability = announced_x_activation_cost(fixed_power_up_ability(ability))
    ability = fixed_mill_activation_cost(ability)
    ability = fixed_source_counter_placement_activation(fixed_any_source_counter_activation(ability, source_name=source_name))
    ability = fixed_complex_activation_mana_cost(ability)
    ability = fixed_blight_activation(fixed_selected_counter_activation(
        fixed_activated_tap_cost(fixed_activated_zone_change_cost(ability))
    ))
    from .land_play_mana_nodes import compile_land_play_mana

    if land_play := compile_land_play_mana(ability):
        return land_play.to_activated_ability()
    candidates = tuple(
        spec.to_activated_ability()
        for spec in (
            compile_fixed_activated_mana_ability(ability,source_name=source_name),
            compile_color_set_activated_mana_ability(ability),
        )
        if spec is not None
    )
    if len(candidates) > 1:
        raise ValueError(
            f"{ability.ability_id} belongs to competing activation families"
        )
    if candidates:
        return candidates[0]
    fixed_result = _fixed_mana_result(ability, source_name=source_name)
    if fixed_result is not None:
        modes, semantic_key = fixed_result
        return replace(
            ability,
            fixed_mana_outputs=modes,
            builtin_semantic_key=semantic_key,
        )
    if ability.mana_ability and _mana_output_tail_is_typed(ability):
        output_clause = ability.effect_text.split(".", 1)[0].strip() + "."
        modes = fixed_mana_modes_from_effect(output_clause)
        if modes is not None:
            return replace(ability, fixed_mana_outputs=modes)
    return ability


def _fixed_mana_result(
    ability: ActivatedAbility,
    *,
    source_name: str,
) -> tuple[tuple[FixedManaMode, ...], str] | None:
    """Compile the represented fixed-output plus self-damage result family."""

    if not ability.mana_ability:
        return None
    output, separator, result = ability.effect_text.partition(".")
    if not separator:
        return None
    modes = fixed_mana_modes_from_effect(output.strip() + ".")
    if modes is None:
        return None
    source = (
        rf"(?:{re.escape(source_name)}|"
        r"this (?:creature|artifact|land|permanent))"
    )
    match = re.fullmatch(
        rf"\s*{source} deals (?P<amount>[1-9][0-9]*) damage to you\.\s*",
        result,
        re.IGNORECASE,
    )
    if match is None:
        return None
    return (
        modes,
        "builtin:mana-result-damage-controller:"
        f"{int(match.group('amount'))}",
    )


def _mana_output_tail_is_typed(ability: ActivatedAbility) -> bool:
    sentences = tuple(
        sentence.strip().casefold()
        for sentence in ability.effect_text.split(".")[1:]
        if sentence.strip()
    )
    return all(
        sentence.startswith(
            (
                "activate only ",
                "spend this mana ",
                "this mana can't ",
                "that spell can't ",
            )
        )
        for sentence in sentences
    )


def _program_face_id(
    record: CardRecord,
    program: SemanticProgram,
) -> str | None:
    explicit = str(program.provenance.get("face_id") or "").strip()
    face_ids = tuple(face_id for face_id, *_ in _face_material(record))
    if explicit in face_ids:
        return explicit
    if explicit in {"front", "back"} and len(face_ids) == 2:
        return face_ids[0 if explicit == "front" else 1]
    return face_ids[0] if len(face_ids) == 1 else None


def _specialized_ability(
    program: SemanticProgram,
) -> ActivatedAbility | None:
    handlers = tuple(program.handlers)
    candidates = tuple(
        spec.to_activated_ability()
        for specs in (
            fixed_mana_specs_from_descriptors(handlers),
            color_set_mana_specs_from_descriptors(handlers),
            cycling_specs_from_descriptors(handlers),
            ordinary_unearth_specs_from_descriptors(handlers),
            fixed_ninjutsu_specs_from_descriptors(handlers),
            fixed_encore_specs_from_descriptors(handlers),
            self_zone_move_specs_from_descriptors(handlers),
            fixed_counter_keyword_specs_from_descriptors(handlers),
            class_level_specs_from_descriptors(handlers),
            ordinary_crew_specs_from_descriptors(handlers),
            ordinary_station_specs_from_descriptors(handlers),
        )
        for spec in specs
    )
    if len(candidates) > 1:
        raise ValueError(
            f"{program.key} declares competing activated-ability descriptors"
        )
    return candidates[0] if candidates else None


def _is_printed_source_characteristic_activation(program: SemanticProgram) -> bool:
    return (
        program.event == "activate" and program.active_zone == "battlefield"
        and program.provenance.get("template_id") == "fixed-source-characteristics-until-end-of-turn-v1"
    )


def qualify_colliding_activation_faces(programs: list[SemanticProgram], *, layout: str) -> list[SemanticProgram]:
    """Keep distinct resolving programs for a repeated printed activation slot."""
    by_id: dict[str, list[int]] = {}
    for index, program in enumerate(programs):
        if program.event == "activate":
            by_id.setdefault(program.ability_id, []).append(index)
    result = list(programs)
    for ability_id, indices in by_id.items():
        if len(indices) < 2 or not ability_id.startswith("ability:ab") or not ability_id[10:].isdigit():
            continue
        siblings = [programs[index] for index in indices]
        faces = [program.provenance.get("face_id") for program in siblings]
        if (
            any(type(face) is not str or not face for face in faces)
            or len(set(faces)) != len(faces)
            or layout == "transform" and not all(_is_printed_source_characteristic_activation(program) for program in siblings)
        ):
            continue
        for index, program, face in zip(indices[1:], siblings[1:], faces[1:], strict=True):
            scoped_id = f"{ability_id}:face:{face}"
            result[index] = replace(program, ability_id=scoped_id, key=f"{program.oracle_id}:{scoped_id}")
    return result


def _ability_id(record: CardRecord, program: SemanticProgram) -> str | None:
    prefix, separator, value = program.ability_id.partition(":")
    if prefix != "ability" or not separator or not value:
        return None
    if program.provenance.get("template_id") == "loot-graveyard-owner-transform-v1":
        return value.removesuffix(":loot-transform")
    from .source_transform_program_closure import is_closed_source_transform_program

    modal_face_slot = (record.layout == "modal_dfc" and program.key == f"{record.oracle_id}:{program.ability_id}"
                       and _program_face_id(record, program) is not None)
    if modal_face_slot or _is_printed_source_characteristic_activation(program) or is_closed_source_transform_program(program):
        face = program.provenance.get("face_id")
        if type(face) is str and face:
            slot = value.removesuffix(f":face:{face}")
            if slot.startswith("ab") and slot[2:].isdigit():
                return slot
    return value


def _reviewed_channel_catalog(record, program, ability):
    """Keep an existing reviewed Channel price when its result has no typed price."""
    provenance = program.provenance
    if (record.faces or program.active_zone != "hand" or not ability.discard_source
            or program.trust_level != "trusted" or program.requires_arbiter or program.cost_schema is not None
            or provenance.get("review_status") != "reviewed"
            or provenance.get("source_oracle_hash") != sha256(record.oracle_text.encode("utf-8")).hexdigest()
            or not provenance.get("source_rulings_hash")):
        return None
    matches = tuple(
        previous for previous in parse_activated_abilities(
            card_name=record.name, oracle_text=record.oracle_text, keywords=record.keywords,
        )
        if previous.ability_id == ability.ability_id and previous.zones == ("hand",)
        and previous.discard_source and previous.generic_reduction_per_legendary_creature == 1
        and not previous.uncompiled_costs
    )
    if len(matches) != 1:
        return None
    return _specialize_compiled_ability(matches[0], source_name=record.name)


def _catalog_ability_for_program(
    record: CardRecord,
    program: SemanticProgram,
    *,
    catalog: Mapping[str, tuple[ActivatedAbility, ...]],
    reference_programs: Iterable[SemanticProgram],
) -> ActivatedAbility | None:
    references = tuple(reference_programs)
    reference = next(
        (candidate for candidate in references if candidate.key == program.key),
        None,
    )
    if reference is None:
        reference = next(
            (
                candidate
                for candidate in references
                if candidate.ability_id == program.ability_id
                and candidate.active_zone == program.active_zone
                and candidate.event == program.event
            ),
            None,
        )
    specialized = _specialized_ability(reference or program)
    if specialized is not None:
        ability = specialized
    else:
        ability_id = _ability_id(record, program)
        if ability_id is None:
            return None
        face_id = _program_face_id(record, program)
        face_candidates = (
            catalog.get(face_id, ())
            if face_id is not None
            else tuple(
                ability
                for abilities in catalog.values()
                for ability in abilities
            )
        )
        matches = tuple(
            ability
            for ability in face_candidates
            if ability.ability_id == ability_id
            and program.active_zone in ability.zones
        )
        if len(matches) != 1:
            return None
        ability = matches[0]
    if (ability.ability_local_mana_reduction is not None
            and ABILITY_LOCAL_MANA_REDUCTION_FIELD not in (program.cost_schema or {})):
        ability = _reviewed_channel_catalog(record, program, ability)
        if ability is None:
            return None
    target_schema = (
        FrozenMap(program.target_schema)
        if program.target_schema is not None
        else ability.target_schema
    )
    from ..library_search_model import SEARCHED_LAND_UNTAP_VERSION

    uses_versioned_land_search = any(
        effect.get("op") == "search" and effect.get("schema_version") == SEARCHED_LAND_UNTAP_VERSION
        for effect in program.effects
    )
    composed_library_search = (
        len(program.effects) == 1 and program.effects[0].get("op") == "search"
        and program.effects[0].get("schema_version") == CONDITIONAL_UNTAP_SEARCH_VERSION
    )
    return replace(
        ability,
        zones=(
            ability.zones
            if program.active_zone in ability.zones
            else (program.active_zone,)
        ),
        target_schema=target_schema,
        library_search_types=(
            () if uses_versioned_land_search or composed_library_search or TARGET_CONTROLLER_INFORMATION_MECHANIC in program.coverage
            else ability.library_search_types
        ),
        builtin_semantic_key=(
            ability.builtin_semantic_key or program.key
        ),
    )


def with_compiled_activated_ability_catalog(
    record: CardRecord,
    programs: Iterable[SemanticProgram],
    *,
    ir: Any,
    rulings_hash: str,
    authored_by: str,
    capability_registry: CapabilityRegistry | None = None,
    capability_profile: str = "traditional",
) -> tuple[SemanticProgram, ...]:
    """Attach catalogs using the invocation's pinned whole-source boundary."""
    return with_activated_ability_catalog(
        record,
        programs,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        carrier_provenance={
            CARD_PROGRAM_ADMISSION_FIELD: CompleteCardProgramAdmission.from_oracle_ir(ir).to_dict(),
            "source_oracle_hash": ir.oracle_hash,
            "source_rulings_hash": rulings_hash,
            "authored_by": authored_by,
            "review_status": "generated_review_required",
        },
    )


def with_activated_ability_catalog(
    record: CardRecord,
    programs: Iterable[SemanticProgram],
    *,
    reference_programs: Iterable[SemanticProgram] = (),
    carrier_provenance: Mapping[str, Any] | None = None,
    capability_registry: CapabilityRegistry | None = None,
    capability_profile: str = "traditional",
) -> tuple[SemanticProgram, ...]:
    """Attach closed discovery descriptors to represented activations.

    ``carrier_provenance`` is supplied only by the pinned Oracle compiler.  It
    lets a completely typed activation (for example a fetchland built-in)
    retain its catalog even when no separate effect program was generated for
    that Oracle line.  Reviewed-pack augmentation deliberately omits it, so a
    reviewed descriptor can never manufacture an unreviewed companion.
    """

    catalog = compile_activated_ability_catalog(record)
    references = tuple(reference_programs)
    result: list[SemanticProgram] = []
    for program in programs:
        if program.event != "activate" or any(
            handler.get("handler_id")
            == ACTIVATED_ABILITY_CATALOG_HANDLER_ID
            for handler in program.handlers
        ):
            result.append(program)
            continue
        ability = _catalog_ability_for_program(
            record,
            program,
            catalog=catalog,
            reference_programs=references,
        )
        if ability is None:
            result.append(program)
            continue
        result.append(
            replace(
                program,
                provenance=_catalog_provenance(
                    program, ability, references, carrier_provenance
                ),
                handlers=[
                    *program.handlers,
                    activated_ability_catalog_descriptor(ability),
                ],
            )
        )
    if carrier_provenance is not None:
        _append_catalog_carriers(
            record,
            catalog=catalog,
            programs=result,
            provenance=carrier_provenance,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
    return tuple(result)


def _catalog_provenance(
    program: SemanticProgram,
    ability: ActivatedAbility,
    references: tuple[SemanticProgram, ...],
    carrier_provenance: Mapping[str, Any] | None,
) -> Mapping[str, Any]:
    from ..rules.forage import has_forage_cost
    from ..paid_activation_card_types import has_bounded_sacrifice
    from ..granted_activation_model import has_source_equipment_unattach

    from ..rules.selected_untap_price import selected_untap_choice

    from ..rules.linked_vehicle_token import has_vehicle_component_cost

    if (selected_untap_choice(ability) is None and not has_forage_cost(ability) and not has_bounded_sacrifice(ability)
            and not has_vehicle_component_cost(ability)
            and not ability.chooses_activation_x and ability.ability_local_mana_reduction is None
            and not any((ability.source_library_bottom, ability.source_hand_return, ability.exert_source, ability.discard_hand))
            and not has_source_equipment_unattach(ability)):
        return program.provenance
    reference = next((value for value in references if value.key == program.key), None)
    source = reference.provenance if reference is not None else carrier_provenance or {}
    certificate = source.get(CARD_PROGRAM_ADMISSION_FIELD)
    if certificate is None:
        return program.provenance
    return {**program.provenance, CARD_PROGRAM_ADMISSION_FIELD: certificate}


def _append_catalog_carriers(
    record: CardRecord,
    *,
    catalog: Mapping[str, tuple[ActivatedAbility, ...]],
    programs: list[SemanticProgram],
    provenance: Mapping[str, Any],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
) -> None:
    required = {
        "source_oracle_hash",
        "source_rulings_hash",
        "authored_by",
        "review_status",
    }
    if not required.issubset(provenance) or any(
        not str(provenance.get(field) or "").strip() for field in required
    ):
        raise ValueError(
            "Activated-ability catalog carriers require source-pinned provenance"
        )
    represented = {
        _ability_source_slot(record, program, ability)
        for program in programs
        for ability in activated_abilities_from_program(program)
    }
    from ..rules.attachment_actions import EQUIP_SEMANTIC_KEY
    from ..rules.commander_keyword_grants import commander_permanent_query_dependencies
    from ..rules.forage import has_forage_cost
    from ..paid_activation_card_types import has_bounded_sacrifice

    from ..rules.selected_untap_price import selected_untap_choice

    from ..rules.linked_vehicle_token import has_vehicle_component_cost

    for face_id, abilities in catalog.items():
        for ability in abilities:
            if ability.mana_ability and ability.mana_spend_restriction is None:
                effect = " ".join(ability.effect_text.casefold().replace("’", "'").split())
                if any(marker in effect for marker in ("spend this mana only to ", "this mana can't be spent to ")):
                    continue  # A provisional carrier cannot grant unrestricted mana from a partial parse.
            if (selected_untap_choice(ability) is not None or has_forage_cost(ability) or has_bounded_sacrifice(ability)
                    or ability.linked_exile_mana_value
                    or has_vehicle_component_cost(ability) or ability.loyalty_x or ability.ability_local_mana_reduction is not None
                    or ability.variable_colored_reveal_price is not None
                    or ability.source_counter_placement_cost is not None
                    or ability.source_library_bottom or ability.source_hand_return or ability.exert_source or ability.discard_hand):
                continue  # The price requires its exact resolving program.
            if (
                _ability_source_slot(
                    record,
                    None,
                    ability,
                    face_id=face_id,
                )
                in represented
            ):
                continue
            dependencies = ()
            closure = None
            if capability_registry is not None and ability.builtin_semantic_key == EQUIP_SEMANTIC_KEY:
                dependencies = commander_permanent_query_dependencies(ability.target_schema or {})
                if dependencies:
                    closure = capability_registry.closure(dependencies, profile=capability_profile).to_dict()
            programs.append(
                SemanticProgram(
                    key=(
                        f"{record.oracle_id}:catalog:{face_id}:"
                        f"ability:{ability.ability_id}"
                    ),
                    label=f"{record.name} activated ability catalog",
                    oracle_id=record.oracle_id,
                    ability_id=(
                        f"ability:catalog:{face_id}:{ability.ability_id}"
                    ),
                    active_zone=ability.zones[0],
                    event="activate",
                    trust_level="provisional",
                    provenance={
                        **{key: value for key, value in provenance.items()
                           if key != CARD_PROGRAM_ADMISSION_FIELD
                           or ability.announced_x_symbols is not None},
                        "face_id": face_id,
                        "template_id": "activated-ability-catalog-v1",
                    },
                    handlers=[activated_ability_catalog_descriptor(ability)],
                    capability_dependencies=list(dependencies),
                    capability_closure=closure,
                )
            )


def _ability_source_slot(
    record: CardRecord,
    program: SemanticProgram | None,
    ability: ActivatedAbility,
    *,
    face_id: str | None = None,
) -> tuple[str | None, int, str]:
    """Identify the Oracle source slot independently of handler-local IDs."""

    resolved_face = face_id if program is None else _program_face_id(record, program)
    if resolved_face is None:
        normalized_cost = " ".join(ability.cost_text.casefold().split())
        matching_faces = {
            candidate_face
            for candidate_face, candidates in compile_activated_ability_catalog(
                record
            ).items()
            if any(
                candidate.ability_id == ability.ability_id
                and candidate.line_index == ability.line_index
                and " ".join(candidate.cost_text.casefold().split())
                == normalized_cost
                for candidate in candidates
            )
        }
        if len(matching_faces) == 1:
            resolved_face = next(iter(matching_faces))
    return (
        resolved_face,
        ability.line_index,
        " ".join(ability.cost_text.casefold().split()),
    )


def activated_ability_source_slots(
    record: CardRecord,
    programs: Iterable[SemanticProgram],
) -> frozenset[tuple[str | None, int, str]]:
    """Return the source slots represented by pinned catalog descriptors."""

    return frozenset(
        _ability_source_slot(record, program, ability)
        for program in programs
        for ability in activated_abilities_from_program(program)
    )


def catalog_carrier_is_shadowed(
    record: CardRecord,
    carrier: SemanticProgram,
    authoritative_programs: Iterable[SemanticProgram],
) -> bool:
    """Whether a standalone carrier duplicates an authoritative descriptor."""

    if not carrier.ability_id.startswith("ability:catalog:"):
        return False
    carrier_slots = activated_ability_source_slots(record, (carrier,))
    return bool(
        carrier_slots
        and carrier_slots
        <= activated_ability_source_slots(record, authoritative_programs)
    )


def activated_abilities_from_program(
    program: SemanticProgram,
) -> tuple[ActivatedAbility, ...]:
    """Return only the closed catalog entries already carried by a program."""

    from ..semantic_runtime.activated_abilities import (
        activated_abilities_from_descriptors,
    )

    return activated_abilities_from_descriptors(program.handlers)


__all__ = [
    "activated_ability_source_slots",
    "catalog_carrier_is_shadowed",
    "compile_activated_ability_catalog",
    "with_activated_ability_catalog",
    "with_compiled_activated_ability_catalog",
]
