from __future__ import annotations

"""Shared current layer-6 applicability for compiler-authored abilities."""

from collections.abc import Mapping
from typing import Any

from ..ability_fragments import (
    CURRENT_ABILITY_FRAGMENT_COVERAGE,
    GrantedTriggeredAbilitySpec,
    StaticComponentSpec,
    canonical_ability_fragments,
)
from ..card_program_faces import program_matches_face
from ..rules.persistent_self_copy_trigger import (
    PERSISTENT_SELF_COPY_TRIGGER_CAPABILITY, is_closed_persistent_self_copy_trigger,
)
from .ability_fragments import fragments_from_descriptors


def program_has_current_ability_fragments(
    program: Any,
    characteristics: Mapping[str, Any],
    *,
    granted_trigger: GrantedTriggeredAbilitySpec | None = None,
) -> bool:
    """Require every typed component declared by one current ability."""

    if granted_trigger is not None:
        if granted_trigger.semantic_key != program.key or granted_trigger.event != program.event:
            return False
        if not program.provenance.get("granted_only"):
            from ..rules.upkeep_counter_and_mill_copy import (
                is_closed_upkeep_each_mill_exile_copy_program,
            )

            if not (
                granted_trigger.ability_id == program.ability_id
                and (
                    (PERSISTENT_SELF_COPY_TRIGGER_CAPABILITY in program.capability_dependencies
                     and is_closed_persistent_self_copy_trigger(program))
                    or is_closed_upkeep_each_mill_exile_copy_program(program)
                )
            ):
                return False
    required = (granted_trigger or StaticComponentSpec(program.key), *fragments_from_descriptors(program.handlers))
    available = list(
        canonical_ability_fragments(
            characteristics.get("ability_fragments", ())
        )
    )
    for fragment in required:
        try:
            available.remove(fragment)
        except ValueError:
            return False
    return True


__all__ = ["program_has_current_ability_fragments"]


_NONCATALOG_ORACLE_PREFIXES = ("custom-token:", "custom-copy:", "custom-emblem:")


def battlefield_program_sources(
    host, event: str, *, active_controllers_only=False, printed_oracle=False, attachment_subject=None,
):
    """Read ordered program providers and applicable attached sources for one event."""
    from ..entry_copy import copiable_oracle_id

    for source in host._semantic_event_sources(zones={"battlefield"}):
        if (source.zone != "battlefield" or source.phased_out
                or (active_controllers_only and source.controller not in host.active_seats)):
            continue
        oracle_id = copiable_oracle_id(source)
        record = None
        programs = ()
        if not oracle_id.startswith(_NONCATALOG_ORACLE_PREFIXES):
            lookup_oracle = source.oracle_id if printed_oracle else oracle_id
            programs = host.semantics.runtime_handler_programs_for_oracle(
                lookup_oracle, active_zone="battlefield", event=event,
            )
            if programs:
                record = host.card_record(source)
            else:
                host.card_db.require_oracle_id(oracle_id)

        attached = (attachment_subject is not None and attachment_subject.zone == "battlefield"
                    and getattr(source, "attached_to", None) == attachment_subject.object_id)
        if record is not None or attached:
            yield source, record, programs, attached


def program_is_current_on_source(host, source, record, program) -> bool:
    """Check current trust, face and retained ability components in rule order."""
    return bool(
        host.semantic_program_is_current_trusted(program)
        and program_matches_face(record, program, source)
        and (
            CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or program_has_current_ability_fragments(program, host._effective_card_data(source))
        )
    )
