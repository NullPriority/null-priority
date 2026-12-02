from __future__ import annotations

"""Shared current layer-6 applicability for compiler-authored abilities."""

from collections.abc import Mapping
from typing import Any

from ..ability_fragments import (
    GrantedTriggeredAbilitySpec,
    StaticComponentSpec,
    canonical_ability_fragments,
)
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
        if not program.provenance.get("granted_only") and not (
            granted_trigger.ability_id == program.ability_id
            and PERSISTENT_SELF_COPY_TRIGGER_CAPABILITY in program.capability_dependencies
            and is_closed_persistent_self_copy_trigger(program)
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
