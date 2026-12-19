"""Chef's Kiss: gain control of single-target spell, copy it, randomly retarget excluding you."""

from __future__ import annotations

from collections.abc import Mapping
import hashlib

from ..errors import GameRuleError
from ..model import CardInstance, StackItem
from ..replacement.immutable import thaw_value


CAPABILITY = "stack.gain_control_copy_random_retarget_excluding_self"
MECHANIC = "chefs-kiss-steal-copy-random-retarget"
MARKER_FIELD = "chefs_kiss_version"
DEPENDENCIES = (
    CAPABILITY,
    "target.revalidate_resolution",
    "stack.copy.fixed_qualified_target",
)


def target_schema() -> dict[str, object]:
    return {
        "zones": ["stack"],
        "categories": ["spell"],
        "count": 1,
    }


def effect_spec() -> dict[str, object]:
    return {"op": "move_if_in_zone", MARKER_FIELD: 1}


def _is_single_permanent_or_player_target(host, spell_item: StackItem) -> str | None:
    """Return the sole target ref iff spell targets only a single battlefield permanent or active player."""
    targets = [t for t in spell_item.targets if isinstance(t, str) and t]
    if len(targets) != 1:
        return None
    target = targets[0]
    if target in host.active_seats:
        return target
    card = next((c for c in host.state.cards.values() if c.ref == target and c.zone == "battlefield" and not c.phased_out), None)
    return card.ref if card is not None else None


def eligible_retargets_excluding_controller(host, actor: str, *, include_players: bool = True, include_permanents: bool = True) -> list[str]:
    """Return active players and battlefield permanents excluding actor and permanents actor controls."""
    candidates: list[str] = []
    if include_players:
        for seat in sorted(host.active_seats):
            if seat != actor:
                candidates.append(seat)
    if include_permanents:
        for card in sorted(host.state.cards.values(), key=lambda c: c.ref):
            if card.zone == "battlefield" and not card.phased_out and card.controller != actor:
                candidates.append(card.ref)
    return candidates


def _deterministic_pick(candidates: list[str], *, seed_tag: str) -> str:
    digest = hashlib.sha256(seed_tag.encode("utf-8")).digest()
    idx = int.from_bytes(digest[:8], "big") % len(candidates)
    return candidates[idx]


def execute_chefs_kiss(host, item: StackItem, raw_effect: Mapping[str, object], *, instruction_pointer: int):
    data = thaw_value(raw_effect)
    if data != effect_spec():
        raise GameRuleError("Malformed Chef's Kiss instruction")
    if item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True:
        raise GameRuleError("Chef's Kiss requires its resolving spell")
    actor = item.controller
    if actor not in host.active_seats or len(item.targets) != 1:
        return None
    target_ref = item.targets[0]
    target_spell = next((s for s in host.state.stack if s.ref == target_ref and s.kind in {"spell", "spell_copy"}), None)
    if target_spell is None:
        return None
    sole_target = _is_single_permanent_or_player_target(host, target_spell)
    if sole_target is None:
        return None

    # Step 1: gain control of the target spell.
    target_spell.controller = actor
    if target_spell.card_object_id and target_spell.card_object_id in host.state.cards:
        host.state.cards[target_spell.card_object_id].controller = actor

    # Step 2: copy the spell on the stack under actor's control.
    copy_ref = host._next_ref("SC")
    copy_stack_id = host._stable_runtime_id("stack", copy_ref)
    copy_card_oid: str | None = None
    orig_card = host.state.cards.get(target_spell.card_object_id) if target_spell.card_object_id else None
    if orig_card is not None:
        copy_card_oid = f"copy:{copy_ref}"
        copy_card = CardInstance(
            object_id=copy_card_oid,
            ref=copy_ref,
            oracle_id=orig_card.oracle_id,
            printed_name=orig_card.printed_name,
            owner=actor,
            controller=actor,
            zone="stack",
            object_kind="spell_copy",
            zone_timestamp=host._next_zone_timestamp(),
            known_to=list(host.seats),
            revealed_to=list(host.seats),
        )
        host.state.cards[copy_card_oid] = copy_card
    copy_item = StackItem(
        stack_id=copy_stack_id,
        ref=copy_ref,
        kind="spell_copy",
        controller=actor,
        label=target_spell.label,
        card_object_id=copy_card_oid,
        semantic_key=target_spell.semantic_key,
        targets=list(target_spell.targets),
        modes=list(target_spell.modes),
        x_value=target_spell.x_value,
        context={**dict(target_spell.context), "copy_of_stack_ref": target_spell.ref},
    )
    host.state.stack.append(copy_item)

    # Step 3: reselect targets at random for BOTH spell and copy, excluding actor and permanents actor controls.
    target_is_player = sole_target in host.active_seats
    candidates = eligible_retargets_excluding_controller(
        host,
        actor,
        include_players=target_is_player,
        include_permanents=not target_is_player,
    )
    if candidates:
        base_seed = f"{item.ref}:{target_spell.ref}:{copy_ref}:{host.state.turn_sequence}:{host.state.priority_epoch}"
        chosen_orig = _deterministic_pick(candidates, seed_tag=base_seed + ":orig")
        chosen_copy = _deterministic_pick(candidates, seed_tag=base_seed + ":copy")
        target_spell.targets = [chosen_orig]
        copy_item.targets = [chosen_copy]
    return None
