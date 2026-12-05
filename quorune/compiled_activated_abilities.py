from __future__ import annotations

"""Runtime access to compiler-pinned activated-ability descriptors."""

from operator import attrgetter
from typing import Any, Mapping, Protocol

from .abilities import ActivatedAbility
from .defined_token_faces import DEFINED_TOKEN_FACES_FIELD, defined_token_characteristic_values, defined_token_current_characteristics
from .card_programs.admission import (
    descriptor_requires_complete_card_program,
    program_has_complete_card_program_admission,
)
from .card_programs.validation import program_source_is_current
from .native_rules import native
from .replacement.immutable import thaw_value
from .rules.scoped_activated_abilities import scoped_program_is_applicable
from .semantic_runtime.activated_abilities import (
    activated_abilities_from_descriptors,
)


_SORT_KEYS = (attrgetter("key"), attrgetter("line_index", "ability_id"))
_COMPILED_ACTIVATION_MODELS = getattr(native, "CompiledActivationModels", None)



class CompiledActivatedAbilityHost(Protocol):
    card_db: Any
    semantics: Any

    def card_record(self, card: Any) -> Any: ...


def _face_id(record: Any, card: Any) -> str:
    if getattr(card, "active_face", None):
        return str(card.active_face)
    if getattr(record, "faces", ()):
        return str(record.faces[0].get("name") or "front")
    return "front"


def _custom_activated_abilities(
    card: Any,
) -> tuple[ActivatedAbility, ...] | None:
    characteristics = dict(defined_token_characteristic_values(card))
    if DEFINED_TOKEN_FACES_FIELD in characteristics:
        characteristics = defined_token_current_characteristics(card, characteristics)
    from .shared_type_doors import SHARED_TYPE_COPY_FIELD
    if SHARED_TYPE_COPY_FIELD in characteristics:
        from .rules.room_copy_values import room_copy_characteristics
        characteristics = room_copy_characteristics(card, characteristics)
    if "activated_abilities" not in characteristics:
        return None
    raw = characteristics.get("activated_abilities", ())
    if not isinstance(raw, (list, tuple)) or any(
        not isinstance(value, Mapping) for value in raw
    ):
        raise ValueError("Custom activated_abilities must be an array")
    return tuple(
        ActivatedAbility.from_dict(thaw_value(value)) for value in raw
    )


def _lower_current_activation(host, card, program) -> tuple[ActivatedAbility, ...]:
    if not program_source_is_current(host.card_db, program):
        return ()
    if not scoped_program_is_applicable(host, card, program):
        return ()
    if any(descriptor_requires_complete_card_program(descriptor) for descriptor in program.handlers):
        if not program_has_complete_card_program_admission(program):
            return ()
    return activated_abilities_from_descriptors(program.handlers)


def compiled_activated_abilities(
    host: CompiledActivatedAbilityHost,
    card: Any,
    *,
    record: Any = None,
) -> tuple[ActivatedAbility, ...]:
    """Return the current face's source-pinned activation catalog."""

    custom = _custom_activated_abilities(card)
    if custom is not None:
        return custom
    if record is None:
        record = host.card_record(card)
    if record is None:
        return ()
    expected_face = _face_id(record, card)
    from .card_program_faces import current_shared_type_doors, room_program_face_is_active
    doors = current_shared_type_doors(card)
    face_ids = tuple(
        str(face.get("name") or "front") for face in getattr(record, "faces", ())
    )
    programs = host.semantics.programs_for_oracle(record.oracle_id, event="activate")
    if (type(programs) is list or type(programs) is tuple) and not programs:
        return ()
    collect = getattr(native, "collect_compiled_activated_abilities", None)
    if collect is None:
        raise RuntimeError("Build the native rules extension to read compiled activated abilities")
    return collect(
        programs, expected_face, face_ids, host, card, _lower_current_activation, _SORT_KEYS,
        room_program_face_is_active if doors is not None else None,
    )


def compiled_activated_ability_dicts(
    host: CompiledActivatedAbilityHost,
    card: Any,
    *,
    error_type: type[Exception] | None = None,
    record: Any = None,
    _retain_models: bool = False,
) -> Any:
    try:
        abilities = compiled_activated_abilities(host, card, record=record)
        if (_retain_models and abilities and _COMPILED_ACTIVATION_MODELS is not None
                and type(abilities) is tuple and all(type(ability) is ActivatedAbility for ability in abilities)):
            return _COMPILED_ACTIVATION_MODELS(abilities)
        return [ability.to_dict() for ability in abilities]
    except ValueError as exc:
        if error_type is None:
            raise
        raise error_type(str(exc)) from exc


__all__ = [
    "CompiledActivatedAbilityHost",
    "compiled_activated_abilities",
    "compiled_activated_ability_dicts",
]
