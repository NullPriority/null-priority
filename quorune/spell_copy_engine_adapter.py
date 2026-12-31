from __future__ import annotations

"""Normalized public spell-copy occurrence adapter."""

from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence

from .errors import StateInvariantError
from .model import CardInstance, StackItem
from .replacement.immutable import FrozenMap
from .rules.spell_cast_events import SpellCopyEvent


class SpellCopyEventHost(Protocol):
    state: Any

    def _effective_card_data(
        self, card: str | CardInstance
    ) -> Mapping[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def _semantic_event_sources(
        self, *, zones: set[str] | None = None
    ) -> list[CardInstance]: ...

    def _dispatch_semantic_event(
        self,
        event: str,
        context: Mapping[str, Any],
        *,
        sources: Sequence[CardInstance] | None = None,
        trigger_batch: list[StackItem] | None = None,
    ) -> list[str]: ...


@dataclass(frozen=True, slots=True)
class CopyTargetAnnouncement:
    """Preserve original slots independently of the continued presence of the source spell."""

    source: str
    targets: tuple[str, ...]
    snapshots: FrozenMap

    @classmethod
    def capture(cls, ref, targets, snapshots):
        return cls(ref, tuple(targets), FrozenMap(snapshots or {}))

    def includes_new_choice(self, host, copied):
        from .selection.target_query import target_identity_matches_snapshot

        if not copied.targets:
            return False
        if self.targets != tuple(copied.targets):
            return True
        snapshots = copied.context.get("target_snapshots") or {}
        return any(
            ref in self.snapshots and ref in snapshots
            and not target_identity_matches_snapshot(host, ref, self.snapshots[ref])
            and target_identity_matches_snapshot(host, ref, snapshots[ref])
            for ref in self.targets
        )


def dispatch_normalized_spell_copy_event(
    host: SpellCopyEventHost,
    copied: StackItem,
    copied_from_stack_ref: str,
    *, announcement: CopyTargetAnnouncement | None = None,
) -> list[str]:
    """Dispatch one typed occurrence after the canonical copy commit."""

    from .rules.target_announcements import dispatch_target_announcements
    if copied.targets:
        if announcement is None:
            source = next((item for item in host.state.stack if item.ref == copied_from_stack_ref), None)
            if source is not None:
                announcement = CopyTargetAnnouncement.capture(
                    source.ref, source.targets, source.context.get("target_snapshots"),
                )
        if announcement is not None and announcement.source != copied_from_stack_ref:
            raise StateInvariantError("Wrong target announcement for this copy")
    dispatch_target_announcements(
        host, copied, chooser=copied.controller,
        chose_targets=announcement is not None and announcement.includes_new_choice(host, copied),
    )
    if copied.kind=='triggered_ability':
        from .rules.crime import record_crime_for_stack_placement
        record_crime_for_stack_placement(host,copied)
    if copied.kind != "spell_copy":
        return []
    if not copied.card_object_id:
        raise StateInvariantError(
            "A normalized spell-copy occurrence requires a spell-copy object"
        )
    copy_object = host.state.cards.get(copied.card_object_id)
    if copy_object is None or not copy_object.is_spell_copy:
        raise StateInvariantError(
            "A normalized spell-copy occurrence lost its stack object"
        )
    from .rules.exile_spell_copy_grant import apply_exile_spell_copy_grant

    apply_exile_spell_copy_grant(host, copied, copy_object, copied_from_stack_ref)
    types, _, _ = host._type_parts(
        str(host._effective_card_data(copy_object).get("type_line") or "")
    )
    context = SpellCopyEvent(
        card_ref=copy_object.ref,
        object_id=copy_object.object_id,
        logical_object_id=copy_object.logical_object_id,
        controller=copied.controller,
        stack_ref=copied.ref,
        copied_from_stack_ref=copied_from_stack_ref,
        types=tuple(types),
        targets=tuple(copied.targets),
    ).to_context()
    return host._dispatch_semantic_event(
        "spell.cast_or_copy",
        context,
        sources=host._semantic_event_sources(zones={"battlefield"}),
    )


__all__ = ["CopyTargetAnnouncement", "dispatch_normalized_spell_copy_event"]
