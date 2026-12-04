from __future__ import annotations

"""Read-only exclusion of direct damage replacements for closed nonlethal loops."""

from typing import Any

from .damage_prevention import damage_modifier_snapshot
from .emblem_programs import command_emblem_programs
from .entry_copy import copiable_oracle_id
from .linked_card_type import ANNOTATION as LINKED_CARD_TYPE_ANNOTATION


def require_unmodified_noncombat_player_damage(host: Any, target: str) -> None:
    """Reject a source that could replace or prevent one noncombat player hit.

    Counts, incarnation IDs, and changes to the current ability mask cannot
    introduce a handler in this closed source inventory. The loop program
    must separately guarantee no new sources, copied values, damage modifiers,
    protected-player annotations, or changes of control within the segment.
    Combat-only effects and permanent shield counters cannot apply to this
    occurrence.
    """
    modifiers = damage_modifier_snapshot(host)
    if modifiers.shields or modifiers.redirections:
        raise ValueError("A damage modifier could affect the approved damage.")
    if host.state.players[target].stats.get("protection_from_everything_until_next_turn"):
        raise ValueError("The target has protection from the approved damage.")

    seats = set(host.active_seats)
    for source in host.state.cards.values():
        if source.controller not in seats:
            continue
        if source.zone == "command" and source.object_kind == "emblem":
            programs = command_emblem_programs(
                host.semantics, source, program_is_trusted=host.semantic_program_is_current_trusted,
            )
            if any(program.event == "damage" for program in programs):
                raise ValueError("A command-zone source could replace the approved damage.")
        if source.zone != "battlefield":
            continue
        if source.controller == target and LINKED_CARD_TYPE_ANNOTATION in source.annotations:
            raise ValueError("A linked source could protect the target from the approved damage.")
        for oracle in dict.fromkeys((source.oracle_id, copiable_oracle_id(source))):
            if host.semantics.runtime_handler_programs_for_oracle(
                oracle, active_zone="battlefield", event="damage",
            ):
                raise ValueError("A battlefield source could replace the approved damage.")
