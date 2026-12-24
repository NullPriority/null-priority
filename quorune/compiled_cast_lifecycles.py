from __future__ import annotations

"""Current complete-card lookup for fixed public casting lifecycles."""

from typing import Any, Mapping, Protocol

from .ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from .card_program_faces import program_matches_face
from .card_programs.admission import program_has_complete_card_program_admission
from .cast_lifecycles import (
    FIXED_CAST_LIFECYCLE_CONTEXT_FIELD,
    eligible_zone_designation,
    FixedCastLifecycleKind,
    FixedCastLifecycleSpec,
    FIXED_CAST_LIFECYCLE_RUNTIME_EVENT,
)
from .cast_timing import CastTimingPermission
from .semantic_runtime.cast_lifecycles import (
    default_fixed_cast_lifecycle_registry,
)


class CompiledCastLifecycleHost(Protocol):
    state: Any
    semantics: Any

    def card_record(self, card: Any) -> Any: ...

    def _effective_static_component_keys(
        self, card: Any
    ) -> tuple[str, ...]: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...


def compiled_fixed_cast_lifecycle_specs(
    host: CompiledCastLifecycleHost,
    card: Any,
) -> tuple[FixedCastLifecycleSpec, ...]:
    """Return current selected-face lifecycle declarations in source order."""

    record = host.card_record(card)
    if (
        record is None
        or card.object_kind != "card"
        or card.annotations.get("copy_overrides") is not None
    ):
        return ()
    printed = {str(value).casefold() for value in record.keywords}
    registry = default_fixed_cast_lifecycle_registry()
    result: list[FixedCastLifecycleSpec] = []
    current_component_keys: frozenset[str] | None = None
    for program in host.semantics.runtime_handler_programs_for_oracle(
        record.oracle_id,
        active_zone="all",
        event=FIXED_CAST_LIFECYCLE_RUNTIME_EVENT,
    ):
        if (
            not host.semantic_program_is_current_trusted(program)
            or not program_has_complete_card_program_admission(program)
            or not program_matches_face(record, program, card)
        ):
            continue
        if CURRENT_ABILITY_FRAGMENT_COVERAGE in program.coverage:
            if current_component_keys is None:
                current_component_keys = frozenset(
                    host._effective_static_component_keys(card)
                )
            if program.key not in current_component_keys:
                continue
        for descriptor in program.handlers:
            if registry.describe(str(descriptor.get("handler_id") or "")) is None:
                continue
            for spec in registry.lower(descriptor, None):
                if spec.kind.value in printed:
                    result.append(spec)
    if card.zone == "hand" and not any(spec.kind is FixedCastLifecycleKind.WARP for spec in result):
        from .semantic_runtime.hand_warp_grants import granted_hand_warp_specs

        granted = granted_hand_warp_specs(host, card)
        if granted:
            result.append(granted[0])
    if card.zone == "library":
        from .rules.fblthp_lost_on_the_range import fblthp_top_plot_spec

        fblthp_spec = fblthp_top_plot_spec(host, card.owner, card)
        if fblthp_spec is not None:
            from dataclasses import replace

            printed_plot = [spec for spec in result if spec.kind is FixedCastLifecycleKind.PLOT]
            if not any(spec.mana_cost == fblthp_spec.mana_cost for spec in printed_plot):
                # The granted price and an intrinsic Plot cost are separate choices.
                occupied = {spec.ability_id for spec in printed_plot}
                index = 0
                while f"ab{index + 1}" in occupied:
                    index += 1
                result.append(replace(fblthp_spec, ability_id=f"ab{index + 1}", line_index=index))
    identities = {(spec.kind, spec.ability_id) for spec in result}
    return tuple(result) if len(identities) == len(result) else ()


def compiled_fixed_cast_lifecycle_spec(
    host: CompiledCastLifecycleHost,
    card: Any,
    kind: FixedCastLifecycleKind,
) -> FixedCastLifecycleSpec | None:
    matches = tuple(
        spec
        for spec in compiled_fixed_cast_lifecycle_specs(host, card)
        if spec.kind is kind
    )
    # CR 702.88c. The collector has already rejected duplicate identities.
    # Distinct trusted instances are redundant, so retain a single source
    # line for the stack receipt and its one delayed trigger.
    if kind is FixedCastLifecycleKind.REBOUND and matches:
        return matches[0]
    return matches[0] if len(matches) == 1 else None


def compiled_staged_prices(
    host: CompiledCastLifecycleHost, seat: str, card: Any,
) -> dict[str, FixedCastLifecycleSpec]:
    """Bind each legal staged option to its exact current cost, designation first."""
    designation = eligible_zone_designation(host.state, card, actor=seat)
    if designation is None:
        return {}
    prices = {}
    granted = designation.lifecycle
    if granted is not None:
        prices[granted.kind.value] = granted
    if designation.kind is FixedCastLifecycleKind.FORETELL:
        # CR 702.143d. An effect price coexists with underlying prices.
        # Only inspect the hidden face after owner and turn eligibility.
        from dataclasses import replace

        for spec in compiled_fixed_cast_lifecycle_specs(host, replace(card, face_down=False)):
            if spec.kind is not FixedCastLifecycleKind.FORETELL:
                continue
            if any(old.mana_cost == spec.mana_cost for old in prices.values()):
                continue
            key = "foretell" if not prices else f"foretell:{spec.fingerprint}"
            prices[key] = spec
    return prices


def compiled_staged_price(
    host: CompiledCastLifecycleHost, seat: str, card: Any,
) -> FixedCastLifecycleSpec | None:
    return next(iter(compiled_staged_prices(host, seat, card).values()), None)


def compiled_fixed_zone_cast_permission(
    host: CompiledCastLifecycleHost,
    seat: str,
    card: Any,
) -> bool:
    """Return current intrinsic or designation-based lifecycle authority."""

    if compiled_staged_price(host, seat, card) is not None:
        return True
    if compiled_mayhem_permission(host, seat, card):
        return True
    return bool(
        card.owner == seat
        and card.zone == "graveyard"
        and any(
            compiled_fixed_cast_lifecycle_spec(host, card, kind) is not None
            for kind in (
                FixedCastLifecycleKind.AFTERMATH,
                FixedCastLifecycleKind.ESCAPE,
                FixedCastLifecycleKind.JUMP_START,
                FixedCastLifecycleKind.RETRACE,
            )
        )
    )


def compiled_mayhem_permission(host: Any, seat: str, card: Any) -> bool:
    """Bind Mayhem to the current owner-graveyard incarnation and discard turn."""

    if card.owner != seat or card.zone != "graveyard" or card.zone_change_counter < 1:
        return False
    if compiled_fixed_cast_lifecycle_spec(host, card, FixedCastLifecycleKind.MAYHEM) is None:
        return False
    history = host.state.turn_history
    if history is None or history.schema_version != 1 or history.turn_sequence != host.state.turn_sequence:
        return False
    from .turn_history import current_turn_history_events
    discarded_identity = f"{card.object_id}@{card.zone_change_counter - 1}"
    return any(event.actor == seat and event.object_incarnation == discarded_identity
               for event in current_turn_history_events(history, turn_sequence=host.state.turn_sequence, kind="card_discarded"))


def sneak_window_is_current(state: Any, actor: str) -> bool:
    return (state.active_player == actor and state.phase == "combat"
            and state.step == "declare_blockers" and state.combat is not None
            and state.combat.blockers_declared)


def selected_sneak_cost(option: Mapping[str, Any]) -> bool:
    """Read the engine-selected price, including any optional cost suffixes."""
    raw = option.get(FIXED_CAST_LIFECYCLE_CONTEXT_FIELD)
    if not isinstance(raw, Mapping):
        return False
    try:
        spec = FixedCastLifecycleSpec.from_dict(raw)
    except (KeyError, TypeError, ValueError):
        return False
    return (spec.kind is FixedCastLifecycleKind.SNEAK
            and option.get("fixed_cast_lifecycle_fingerprint") == spec.fingerprint)


def compiled_sneak_timing_permissions(
    host: CompiledCastLifecycleHost,
    card: Any,
    *,
    actor: str | None = None,
) -> tuple[CastTimingPermission, ...]:
    """Grant Sneak's narrow declare-blockers casting window when current."""

    if (
        # The proposal separately checks permission to cast from this zone.
        sneak_window_is_current(host.state, actor if actor is not None else card.owner)
        and compiled_fixed_cast_lifecycle_spec(
            host, card, FixedCastLifecycleKind.SNEAK
        )
        is not None
    ):
        return (CastTimingPermission(),)
    return ()


__all__ = [
    "CompiledCastLifecycleHost",
    "compiled_fixed_cast_lifecycle_spec",
    "compiled_fixed_cast_lifecycle_specs",
    "compiled_fixed_zone_cast_permission",
    "compiled_sneak_timing_permissions",
    "selected_sneak_cost",
]
