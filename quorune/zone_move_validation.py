"""Admission checks before a zone change can prepare replacement choices."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Iterable, Mapping, Sequence

from .errors import GameRuleError
from .model import CardInstance
from .zone_object_state import validate_library_face_down_exile_move
from .zone_transition_journal import validate_hidden_search_result_journal
from .zone_transition_model import LIBRARY_ZONE, ZoneTransitionHost, validate_single_move_options, zone_transition_is_prohibited
from .zone_trigger_events import ZoneTransitionKind, validate_zone_transition_request

if TYPE_CHECKING:
    from .continuous_effect_model import ContinuousObjectIdentity
    from .life_change import PreparedLifeChangeBatch
    from .manifest import ManifestExileBatch
    from .private_opponent_library_cast_model import PrivateLibrarySearchPlaySource
    from .rules.private_opponent_top_exile import PrivateTopExileBatch
    from .triggered_token_movement_model import TriggeredTokenMovementCause
    from .zone_transitions import ZoneTransitionOwner


def admit_single_move(
    owner: ZoneTransitionOwner,
    object_id: str,
    destination: str,
    transition_kind: ZoneTransitionKind,
    *,
    defer_control_sync: bool,
    entry_instruction: str | None,
    manifest_exile_batch: ManifestExileBatch | None,
    devour_batch: bool,
    triggered_movement_cause: TriggeredTokenMovementCause | None,
    controller: str | None,
    putting_player: str | None,
    reveal_to: Iterable[str] | None,
    unviewed_library_exile: bool,
    private_library_exile_viewer: str | None,
    private_library_cast_source: str | PrivateLibrarySearchPlaySource | None,
    private_replacement_journal: bool,
    hidden_search_result_viewer: str | None,
) -> tuple[CardInstance, bool]:
    """Return the original object even when the requested move is suppressed."""
    validate_single_move_options(defer_control_sync=defer_control_sync, entry_instruction=entry_instruction)
    card = validate_zone_transition_request(owner.state.cards, object_id, destination, transition_kind)
    if manifest_exile_batch is not None:
        from .manifest import ManifestExileBatch

        if (not isinstance(manifest_exile_batch, ManifestExileBatch) or not devour_batch
                or destination != "exile" or card.zone not in {"battlefield", LIBRARY_ZONE}
                or not manifest_exile_batch.authorizes_departure(card)):
            raise GameRuleError("Face-down pile movement requires its prepared exile batch")
    if owner._command_bound(card, destination):
        return card, False
    if zone_transition_is_prohibited(owner.host, card, destination, transition_kind, triggered_movement_cause):
        return card, False
    validate_library_face_down_exile_move(
        card, destination=destination, reveal_to=reveal_to, unviewed_library_exile=unviewed_library_exile,
        private_library_exile_viewer=private_library_exile_viewer, private_library_cast_source=private_library_cast_source,
        active_seats=owner.host.active_seats, stack=owner.state.stack, private_replacement_journal=private_replacement_journal,
    )
    validate_hidden_search_result_journal(card, destination, reveal_to=reveal_to, controller=controller,
                                          putting_player=putting_player, hidden_search_result_viewer=hidden_search_result_viewer)
    # Staying on the battlefield is not an entry event.
    if card.zone == destination == "battlefield":
        if putting_player is not None and putting_player not in owner.host.active_seats:
            raise GameRuleError("Invalid putting player")
        return card, False
    return card, True


def validate_batch_inputs(
    host: ZoneTransitionHost,
    changes: Sequence[tuple[str, str]],
    simultaneous_life: PreparedLifeChangeBatch | None,
    private_top_exile: PrivateTopExileBatch | ManifestExileBatch | None,
) -> None:
    for object_id, _destination in changes:
        card = host.state.cards.get(object_id)
        if card is not None and getattr(card, "object_kind", "card") == "dungeon":
            raise GameRuleError("A dungeon moves only through its Venture and completion rules")
    if simultaneous_life is not None:
        from .life_change import validate_life_change_batch

        validate_life_change_batch(host, simultaneous_life)
    if private_top_exile is not None:
        from .rules.private_opponent_top_exile import PrivateTopExileBatch

        from .manifest import ManifestExileBatch

        if not isinstance(private_top_exile, (PrivateTopExileBatch, ManifestExileBatch)):
            raise GameRuleError("Private exile requires its typed batch")
        private_top_exile.validate(host, changes)


def validate_combat_entries(
    changes: Sequence[tuple[str, str]],
    blocking_entries: Mapping[str, ContinuousObjectIdentity] | None,
    attacking_entries: Mapping[str, Any] | None,
) -> None:
    if blocking_entries is not None:
        from .continuous_effect_model import ContinuousObjectIdentity

        entering = {oid for oid, destination in changes if destination == "battlefield"}
        if not isinstance(blocking_entries, Mapping) or any(
            oid not in entering or oid in (attacking_entries or {})
            or not isinstance(target, ContinuousObjectIdentity)
            for oid, target in blocking_entries.items()
        ):
            raise GameRuleError("Blocking entry requires distinct entrants and typed attackers")
    if attacking_entries:
        from .rules.attacking_card_entry import AttackingEntryRecipient

        entering = {object_id for object_id, destination in changes if destination == 'battlefield'}
        if any(object_id not in entering or not isinstance(recipient, AttackingEntryRecipient)
            for object_id, recipient in attacking_entries.items()):
            raise GameRuleError('Attacking entry requires typed recipients for the entering cards')
