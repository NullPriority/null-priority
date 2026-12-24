"""CR 702.27a paid Buyback on the final move of a resolving spell."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from ..cast_lifecycles import (
    FIXED_CAST_LIFECYCLE_CONTEXT_FIELD,
    FixedCastLifecycleKind,
    FixedCastLifecycleSpec,
)
from ..model import CardInstance, StackItem
from ..replacement.applicability import replacement_choice
from ..replacement.model import ReplacementClass, ReplacementEffect
from ..replacement.operations import SetField
from ..semantic_runtime.zone_replacement_inputs import zone_change_snapshot_event
from ..semantic_runtime.zone_replacements import (
    PreparedZoneChange,
    ZoneReplacementHost,
    capture_zone_change_replacement_snapshot,
    prepare_zone_change_replacement_snapshot,
)


def buyback_replacement(
    item: StackItem, card: CardInstance, destination: str,
) -> ReplacementEffect | None:
    """Interpret the committed cast receipt only at the resolving exit.

    The existing wire format records hand as the paid default. Recover the
    underlying graveyard proposal only for that legacy default. A distinct
    terminal move, a copy, or an exit before resolution never gains this rule.
    """
    raw = item.context.get(FIXED_CAST_LIFECYCLE_CONTEXT_FIELD)
    if not isinstance(raw, Mapping) or raw.get("kind") != FixedCastLifecycleKind.BUYBACK.value:
        return None
    if (
        item.kind != "spell"
        or item.context.get("currently_resolving") is not True
        or item.card_object_id != card.object_id
        or card.zone != "stack"
        or card.object_kind != "card"
        or (destination != "graveyard" and not (destination == item.default_destination == "hand"))
    ):
        return None
    spec = FixedCastLifecycleSpec.from_dict(raw)
    return ReplacementEffect(
        effect_id=f"rule:{spec.kind.value}:{card.logical_object_id}",
        source_id=card.ref,
        event_kind="zone.change",
        replacement_class=ReplacementClass.OTHER,
        conditions={
            "origin": {"eq": "stack"},
            "destination": {"eq": "graveyard"},
            "owner": {"eq": card.owner},
            "object_ref": {"eq": card.ref},
            "logical_object_id": {"eq": card.logical_object_id},
        },
        operations=(SetField("destination", "hand"),),
        label=f"{card.ref}: return the resolving spell to its owner's hand with Buyback",
    )


def prepare_buyback_exit(
    host: ZoneReplacementHost,
    *,
    item: StackItem,
    card: CardInstance,
    destination: str,
    selections: Sequence[str | Mapping[str, Any]],
    error_type: type[Exception],
) -> PreparedZoneChange | None:
    """Use the same immutable zone event and chooser as Flashback and Rebound."""
    effect = buyback_replacement(item, card, destination)
    if effect is None:
        return None
    snapshot = capture_zone_change_replacement_snapshot(
        host, ((card.object_id, "graveyard"),),
        destination_controllers={card.object_id: item.controller},
        mana_colors_spent={card.object_id: item.mana_colors_spent},
        error_type=error_type,
    )
    # Keep the historical hand-move journal for uncontested casts. A later
    # hand replacement will still see that move through the ordinary path.
    proposed = zone_change_snapshot_event(snapshot, snapshot.subjects[0])
    if destination == "hand" and replacement_choice(proposed, snapshot.effects) is None:
        return None
    effects = tuple(sorted((*snapshot.effects, effect), key=lambda row: row.effect_id))
    # Preserve the paid receipt through retries and completion. The prepared
    # move owns the original proposal even if a competing replacement wins.
    return prepare_zone_change_replacement_snapshot(
        replace(snapshot, effects=effects), host=host, selections=selections, error_type=error_type,
    )[card.object_id]
