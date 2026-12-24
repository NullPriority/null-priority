"""Exact public names and attachment-entry predicates for targeted objects."""

from ..model import CardInstance


def matches_attachment_and_name(host, group, card, controller):
    if group.required_rules_name is not None:
        from ..carddb_characteristics import public_object_rules_names

        if not isinstance(card, CardInstance) or group.required_rules_name not in public_object_rules_names(
            card, host._effective_card_data(card), host.card_record(card),
        ):
            return False
    if group.unique_controlled_rules_name:
        from ..rules.unique_enchantment_copy import unique_controlled_public_name

        if not unique_controlled_public_name(host, card, controller):
            return False
    if group.graveyard_attachment_entry is not None:
        from ..rules.graveyard_attached_return import attached_graveyard_target_matches

        if not attached_graveyard_target_matches(host, group.graveyard_attachment_entry, card, controller):
            return False
    return True
