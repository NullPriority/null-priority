from __future__ import annotations

from types import MethodType
from typing import Any, Iterator, Protocol

from .ability_fragments import (
    AbilityFragmentError,
    CURRENT_ABILITY_FRAGMENT_COVERAGE,
    StaticComponentScopeSpec,
    StaticComponentSpec,
    StaticAbilityFragment,
    SpellCastKeywordTriggerKind,
    SpellCastKeywordTriggerSpec,
    _compiled_fragment_wire_hint,
    canonical_ability_fragment_dicts,
    canonical_ability_fragments,
)
from .enchant_spec import (
    EnchantSpec,
    LinkedGraveyardCreatureEnchantSpec,
    SimpleEnchantSpec,
    TypedEnchantSpec,
)
from .card_programs.admission import program_has_complete_card_program_admission
from .characteristic_read_frames import _ORACLE_SCOPE_READERS, read_oracle_program_candidates
from .discard_effect_origin import PUBLIC_DISCARD_DESTINATION_SCOPE
from .event_card_return import GRAVEYARD_SOURCE_ARRIVAL_EVENT
from .zone_transition_model import PUBLIC_ZONES
from .card_program_faces import current_shared_type_doors, printed_face_id, room_program_face_is_active
from .native_rules import native
from .off_battlefield_creatures import OFF_BATTLEFIELD_SELF_CREATURE_HANDLER
from .semantic_runtime.ability_fragments import fragments_from_descriptors
from .semantics import SemanticProgram, SemanticRegistry, _STANDARD_ORACLE_READ


_STANDARD_ORACLE_READ_CODE = _STANDARD_ORACLE_READ.__code__
_STANDARD_NATIVE_ORACLE_SELECT = getattr(native, "select_oracle_programs", None)
_STANDARD_NATIVE_STATIC_MERGE = getattr(native, "merge_compiled_fragment_programs", None)
_NATIVE_STATIC_ORACLE_MERGE = getattr(native, "merge_current_static_oracle_programs", None)
_STATIC_ORACLE_READER = (
    SemanticRegistry, MethodType, _STANDARD_ORACLE_READ, _STANDARD_ORACLE_READ_CODE,
    native, _STANDARD_NATIVE_ORACLE_SELECT,
    (read_oracle_program_candidates, read_oracle_program_candidates.__code__, _ORACLE_SCOPE_READERS),
    SemanticProgram,
)


class CompiledAbilityFragmentHost(Protocol):
    semantics: Any

    def card_record(self, card: Any) -> Any: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...


def _custom_fragments(card: Any) -> list[Any] | tuple[Any, ...]:
    characteristics = dict(
        card.annotations.get("object_characteristics")
        or card.annotations.get("token_characteristics")
        or card.annotations.get("copy_overrides")
        or {}
    )
    raw = characteristics.get("ability_fragments", ())
    if not isinstance(raw, (list, tuple)):
        raise AbilityFragmentError(
            "Custom ability_fragments must be an array"
        )
    return raw


def trusted_printed_stack_programs(
    host: CompiledAbilityFragmentHost, record: Any, card: Any,
) -> Iterator[SemanticProgram]:
    """Select current trusted stack programs for one physical spell face."""
    expected = printed_face_id(record, card)
    for program in host.semantics.programs_for_oracle(record.oracle_id, active_zone="stack"):
        if (host.semantic_program_is_current_trusted(program)
                and str(program.provenance.get("face_id") or "") == expected):
            yield program


def compiled_stack_keyword_specs(
    host: CompiledAbilityFragmentHost, card: Any, kind: SpellCastKeywordTriggerKind,
) -> tuple[SpellCastKeywordTriggerSpec, ...]:
    """Read trusted printed instances on the cast face in declaration order."""
    record = host.card_record(card)
    if record is None:
        return ()
    return tuple(
        fragment
        for program in trusted_printed_stack_programs(host, record, card)
        for fragment in fragments_from_descriptors(program.handlers)
        if isinstance(fragment, SpellCastKeywordTriggerSpec) and fragment.kind is kind
    )


def compiled_static_ability_fragments(
    host: CompiledAbilityFragmentHost,
    card: Any,
    *,
    face_name: str | None = None,
    record: Any = None,
) -> tuple[StaticAbilityFragment, ...]:
    """Return canonically ordered, trusted static fragments for the selected face."""
    return canonical_ability_fragments(_collect_static_fragments(host, card, face_name=face_name, record=record))


def _merge_current_static_programs(
    semantics, oracle_id, card, programs_by_key, handler_zones, ability_zones, arrival_event,
):
    read = semantics.programs_for_oracle
    # Borrow the stock Oracle candidates without changing overridden reader
    # calls or bypassing the standard Oracle matcher for live program fields.
    borrowed = (
        type(semantics) is SemanticRegistry and native is not None
        and type(read) is MethodType and read.__self__ is semantics
        and read.__func__ is _STANDARD_ORACLE_READ
        and read.__func__.__code__ is _STANDARD_ORACLE_READ_CODE
        and read.__func__.__globals__.get("_native") is native
        and native.select_oracle_programs is _STANDARD_NATIVE_ORACLE_SELECT
    )
    candidates = semantics._oracle_candidates(oracle_id) if borrowed else read(oracle_id)
    if (type(candidates) is tuple or type(candidates) is list) and not candidates:
        return
    if native is None:
        raise RuntimeError("Build the native rules extension to select compiled ability fragments")
    native.merge_compiled_fragment_programs(
        candidates, programs_by_key, card, handler_zones, ability_zones,
        CURRENT_ABILITY_FRAGMENT_COVERAGE, arrival_event,
        oracle_id if borrowed else None,
    )


def _fragment_program_scopes(card):

    handler_zones, ability_zones = native.compiled_fragment_scopes(
        card, PUBLIC_ZONES, PUBLIC_DISCARD_DESTINATION_SCOPE,
    )
    return handler_zones, ability_zones, CURRENT_ABILITY_FRAGMENT_COVERAGE, GRAVEYARD_SOURCE_ARRIVAL_EVENT


def stock_static_catalog_is_empty(semantics, card, oracle_id):
    """Prove there are no relevant compiled programs for this plain source."""
    return native.stock_static_catalog_is_empty(
        semantics, oracle_id, card, *_fragment_program_scopes(card), _STATIC_ORACLE_READER,
    )


def _collect_static_fragments(
    host: CompiledAbilityFragmentHost,
    card: Any,
    *,
    face_name: str | None,
    record: Any,
) -> list[Any] | tuple[Any, ...]:
    """Collect trusted, face-pinned executable static ability fragments.

    Oracle grammar is compiled before game execution. Runtime consumers only
    lower exact handler descriptors already pinned into SemanticPrograms.
    Battlefield programs provide the current layer-6 ability snapshot, while
    all-zone programs provide characteristic-defining fragments such as
    Devoid. A fragment-owning program may observe an event other than
    ``continuous``; the fragment still describes a typed static ability.
    """

    if record is None:
        record = host.card_record(card)
    if record is None:
        return _custom_fragments(card)
    expected_face = printed_face_id(record, card, face_name=face_name)
    doors = current_shared_type_doors(card)
    fragments: list[StaticAbilityFragment] = []
    semantics = host.semantics
    programs_by_key = None
    if getattr(semantics, "runtime_handler_compatibility_enabled", True):
        programs_by_key = {
            program.key: program
            for program in semantics.runtime_handler_programs_for_oracle(
                record.oracle_id,
                active_zone="battlefield",
                event="continuous",
            )
        }
        programs_by_key.update(
            {
                program.key: program
                for program in semantics.runtime_handler_programs_for_oracle(
                    record.oracle_id,
                    active_zone="battlefield",
                    event="characteristics.evaluate",
                )
                if program.handlers
            }
        )
    handler_zones, ability_zones, coverage, arrival_event = _fragment_program_scopes(card)
    oracle_id = record.oracle_id

    if (
        _NATIVE_STATIC_ORACLE_MERGE is not None
        and native is _STATIC_ORACLE_READER[4]
        and getattr(native, "merge_compiled_fragment_programs", None) is _STANDARD_NATIVE_STATIC_MERGE
    ):
        programs_by_key = _NATIVE_STATIC_ORACLE_MERGE(
            semantics, oracle_id, card, handler_zones, ability_zones,
            coverage, arrival_event,
            _STATIC_ORACLE_READER, programs_by_key,
        )
    else:
        if programs_by_key is None:
            programs_by_key = {}
        _merge_current_static_programs(
            semantics, oracle_id, card, programs_by_key, handler_zones, ability_zones,
            arrival_event,
        )
    if not programs_by_key:
        return fragments
    for program in (
        programs_by_key[key] for key in sorted(programs_by_key)
    ):
        if program.provenance.get('granted_only'):
            continue
        if not host.semantic_program_is_current_trusted(program):
            continue
        program_face = str(program.provenance.get("face_id") or "")
        if doors is not None:
            if not room_program_face_is_active(card, program):
                continue
        elif (program_face or "front") != expected_face:
            continue
        if (
            program.active_zone == "battlefield"
            and program.event == "characteristics.evaluate"
            and program.ability_id.startswith("static:")
        ):
            fragments.append(StaticComponentSpec(program.key))
        if CURRENT_ABILITY_FRAGMENT_COVERAGE in program.coverage:
            fragments.append(StaticComponentSpec(program.key))
        handlers = tuple(d for d in program.handlers
                         if d.get("handler_id") != OFF_BATTLEFIELD_SELF_CREATURE_HANDLER
                         or program_has_complete_card_program_admission(program))
        descriptor_fragments = fragments_from_descriptors(handlers)
        if any(
            isinstance(fragment, StaticComponentScopeSpec)
            and fragment.parent_semantic_key != program.key
            for fragment in descriptor_fragments
        ):
            raise AbilityFragmentError(
                "Static component scope parent disagrees with its program"
            )
        fragments.extend(descriptor_fragments)
    return fragments


def compiled_enchant_spec(
    host: CompiledAbilityFragmentHost,
    card: Any,
    *,
    face_name: str | None = None,
) -> EnchantSpec | None:
    """Return the trusted compiled or resolution-created Enchant descriptor."""
    from .rules.linked_enchantment_entry import linked_enchantment_current_spec
    from .manifest import is_manifest_aura
    if face_name is None and is_manifest_aura(card):
        return SimpleEnchantSpec("creature")

    current = linked_enchantment_current_spec(host, card) if face_name is None else None
    if current is not None:
        return current
    fragments = compiled_static_ability_fragments(
        host,
        card,
        face_name=face_name,
    )
    record = host.card_record(card)
    if record is not None and not (face_name and face_name != record.name):
        program = host.semantics.get(f"{record.oracle_id}:spell:front")
        if program is not None and host.semantic_program_is_current_trusted(
            program
        ):
            linked_specs = tuple(
                fragment
                for fragment in fragments_from_descriptors(program.handlers)
                if isinstance(fragment, LinkedGraveyardCreatureEnchantSpec)
            )
            if len(linked_specs) == 1:
                # A reviewed linked transition owns the changing legal domain
                # after reanimation; the printed graveyard-card restriction
                # remains the ordinary cast target but cannot replace it.
                return linked_specs[0]
            if linked_specs:
                return None
    specs: tuple[EnchantSpec, ...] = tuple(
        fragment
        for fragment in fragments
        if isinstance(
            fragment,
            (
                SimpleEnchantSpec,
                TypedEnchantSpec,
                LinkedGraveyardCreatureEnchantSpec,
            ),
        )
    )
    if len(specs) == 1:
        return specs[0]
    if specs:
        return None
    return None


def compiled_ability_fragment_dicts(
    host: CompiledAbilityFragmentHost,
    card: Any,
    *,
    face_name: str | None = None,
    error_type: type[Exception] | None = None,
    record: Any = None,
    _keyword_hint: bool = False,
) -> list[dict[str, Any]] | tuple[list[dict[str, Any]], bool]:
    """Serialize the exact trusted fragments for characteristic evaluation."""

    try:
        fragments = _collect_static_fragments(host, card, face_name=face_name, record=record)
        if not _keyword_hint:
            return canonical_ability_fragment_dicts(fragments)
        if (record is not None and canonical_ability_fragment_dicts is _STOCK_FRAGMENT_WIRE
                and canonical_ability_fragment_dicts.__code__ is _STOCK_FRAGMENT_WIRE_CODE):
            return _compiled_fragment_wire_hint(fragments)
        return canonical_ability_fragment_dicts(fragments), False
    except AbilityFragmentError as exc:
        if error_type is None:
            raise
        raise error_type(str(exc)) from exc


_STOCK_FRAGMENT_WIRE = canonical_ability_fragment_dicts
_STOCK_FRAGMENT_WIRE_CODE = canonical_ability_fragment_dicts.__code__


__all__ = [
    "trusted_printed_stack_programs",
    "compiled_stack_keyword_specs",
    "CompiledAbilityFragmentHost",
    "compiled_ability_fragment_dicts",
    "compiled_enchant_spec",
    "compiled_static_ability_fragments",
]
